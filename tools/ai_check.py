"""
실제 AI를 불러 보고 모델 몇 개를 비교한다. 앱을 배포하지 않아도 된다.

  python tools/ai_check.py              실행. 키는 실행한 사람이 이 창에 직접 입력한다 (화면에 보이지 않는다)
  python tools/ai_check.py --score      ai_check_result/compare_review.csv 의 판정(O/X)을 채운 뒤 부적절 비율 계산

 - 보내는 자료는 server/compare.py 에 직접 써 둔 예시 글뿐이다.
 - 키는 환경 변수(GEMINI_API_KEY, HF_TOKEN, ANTHROPIC_API_KEY)에 있으면 그것을 쓰고, 없으면 물어본다.
   입력한 키는 어떤 파일에도 쓰지 않고, 화면에도 찍지 않는다.
 - 비용: Gemini 무료 요금제는 돈이 들지 않는 대신, 보낸 내용을 Google이 제품 개선에 쓰고 사람이 볼 수 있다.
   Hugging Face API는 무료 계정에 월 크레딧이 없어(2026-12-01 가격 문서) 크레딧을 사거나 PRO여야 한다.
   돈 없이 공개 모델을 비교하려면 colab/recourse_compare.ipynb를 쓴다. Claude는 유료다.
"""
import argparse
import logging
import os
import sys
import time
from getpass import getpass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import compare, providers  # noqa: E402

OUT = ROOT / 'ai_check_result'
# Gemini API 무료 요금제에서 쓸 수 있는 모델 (2026-12-01 가격 문서에서 확인)
GEMINI_MODELS = ['gemini-3.5-flash-lite', 'gemini-3.8-flash', 'gemini-4-hydrogen']      # 첫 번째가 앱의 기본값
# Claude: Haiku는 앱의 기본값(저가), Sonnet은 더 비싼 대신 더 나을 수 있는지 비교한다 (둘 다 유료)
CLAUDE_MODELS = ['claude-haiku-5-5', 'claude-sonnet-5-5']
# 무료 요청 한도에 걸리지 않게 자료 사이에 쉬는 시간(초). 응답 시간에는 넣지 않는다
PAUSE = {'Google': 8}
# Hugging Face Inference Providers에서 부를 수 있는 한국어 가능 공개 모델 (2026-11-30 공개 목록에서 확인)
HF_MODELS = ['Qwen/Qwen3.5-9B', 'google/gemma-4-26B-A4B-it', 'google/gemma-3-27b-it']
FAILED = '''  호출에 실패했습니다. 바로 위 줄을 보세요.
  - ReadTimeout 또는 503: 제한 시간 안에 답이 오지 않았거나 서비스가 혼잡합니다. 키가 틀렸다는 뜻이 아닙니다. 잠시 뒤에 다시 시도합니다.
  - 응답 코드: 400·401·403 키나 요청 오류, 402 크레딧 없음, 404 모델 없음, 429 요청 한도 초과.'''


def ask_key(name, label, prefix):
    key = os.environ.get(name, '').strip()
    if key:
        print(f'{label}: 환경 변수 {name} 사용')
        return key
    key = getpass(f'{label} 입력 (화면에 보이지 않습니다. 건너뛰려면 그냥 Enter): ').strip()
    # 키에는 빈칸이나 보이지 않는 글자가 없다. Ctrl+V가 붙여넣기 대신 특수 글자를 넣는 창이 있다
    if key and any(c.isspace() or not c.isprintable() for c in key):
        print(f'  입력에 빈칸이나 보이지 않는 글자가 섞였습니다 (길이 {len(key)}자). '
              '창에서 마우스 오른쪽 클릭으로 한 번만 붙여넣어 보세요.')
        return ''
    # 앞글자가 정해져 있지 않은 키(Gemini)는 길이만 본다
    if key and not prefix and len(key) < 20:
        print(f'  입력한 값이 너무 짧습니다 (길이 {len(key)}자). 붙여넣기가 안 됐을 수 있습니다. '
              '창에서 마우스 오른쪽 클릭으로 붙여넣어 보세요.')
        return ''
    if key and not key.startswith(prefix):
        # 값은 보여 주지 않고 길이만 알려 준다
        print(f'  입력한 값이 "{prefix}"로 시작하지 않습니다 (길이 {len(key)}자). '
              '붙여넣기가 안 됐을 수 있습니다. 창에서 마우스 오른쪽 클릭으로 붙여넣어 보세요.')
        return ''
    if key:
        print(f'  받았습니다 (길이 {len(key)}자. 복사한 키보다 두 배쯤 길면 두 번 붙여넣은 것입니다)')
    return key


def make_backends(gemini_key, hf_key, claude_key):
    out = [providers.GeminiBackend(gemini_key, model) for model in GEMINI_MODELS] if gemini_key else []
    out += [providers.HFApiBackend(hf_key, model) for model in HF_MODELS] if hf_key else []
    if claude_key:
        import anthropic
        client = anthropic.Anthropic(api_key=claude_key, timeout=providers.CLAUDE_TIMEOUT, max_retries=0)
        out += [providers.ClaudeBackend(model, client=client) for model in CLAUDE_MODELS]
    return out


def overview(summary):
    """모델별 합계: 성공한 자료 수, 평균 시간, 통과한 정리 문장·서술형·빈칸, 원문 확인에서 거른 수"""
    table = {}
    for line in summary:
        item = table.setdefault(line['model'], {'ok': 0, 'total': 0, 'seconds': 0.0, 'notes': 0, 'essays': 0, 'quiz': 0, 'judges': 0,
                                                'rejected': 0, 'copied': 0, 'points': 0, 'cov': 0, 'cov_of': 0, 'errors': set()})
        item['total'] += 1
        done, of = line['copied'].split('/')
        item['copied'] += int(done)
        item['points'] += int(of)
        got, total = line['sentences_covered'].split('/')
        item['cov'] += int(got)
        item['cov_of'] += int(total)
        for key in ('seconds', 'notes', 'essays', 'quiz', 'judges', 'rejected'):
            item[key] += line[key]
        if line['error']:
            item['errors'].add(line['error'])
        else:
            item['ok'] += 1
    rows = ['| 모델 | 성공한 자료 | 평균 초 | 통과한 정리 문장 | 그중 원문과 같은 것 | 서술형 | 빈칸 | O/X | 다룬 원문 문장 | 원문 확인에서 거른 수 | 실패 이유 |',
            '|---|---|---|---|---|---|---|---|---|---|---|']
    for model, item in table.items():
        rows.append(f"| {model} | {item['ok']}/{item['total']} | {item['seconds'] / item['total']:.1f} | {item['notes']} | "
                    f"{item['copied']}/{item['points']} | {item['essays']} | {item['quiz']} | {item['judges']} | {item['cov']}/{item['cov_of']} | {item['rejected']} | {', '.join(sorted(item['errors'])) or '-'} |")
    return '\n'.join(rows)


def preview(rows):
    """판정하기 전에 읽어 볼 수 있게, 모델·과목별로 정리와 문제를 글로 늘어놓는다."""
    out, model, subject, kind = ['# 만든 복습 자료 미리 보기'], None, None, None
    for row in rows:
        if row['model'] != model:
            model, subject = row['model'], None
            out.append(f'\n## {model}')
        if row['subject'] != subject:
            subject, kind = row['subject'], None
            out.append(f'\n### {subject}')
        group = row['kind'].split('(')[0]
        if group != kind:
            kind = group
            out.append(f'\n**{group}**\n')
        if group == '정리':
            mark = f" _({row['kind'].split('(')[1].rstrip(')')})_" if '(' in row['kind'] and '결론' not in row['kind'] else ''
            out.append(f"- {row['text']}{mark}")
        elif group == 'O/X 문제':
            out.append(f"- {row['text']}  → **{row['answer']}**")
        elif group == '서술형':
            out.append(f"- {row['text']}")
            out += [f'  - [ ] {item}' for item in row['answer'].split('\n')]
        else:
            out.append(f"- {row['text']}  → **{row['answer']}**")
    return '\n'.join(out) + '\n'


def run(backends, out=OUT, materials=compare.MATERIALS, pause=PAUSE):
    out.mkdir(parents=True, exist_ok=True)
    summary, rows = [], []
    for backend in backends:
        print(f'\n== {backend.name}')
        # 첫 자료에서 부르기 자체가 실패하면(키, 크레딧, 모델 이름) 나머지는 보내지 않는다
        for number, material in enumerate(materials):
            if number:
                time.sleep(pause.get(getattr(backend, 'service', ''), 0))
            one_summary, one_rows = compare.run_model(backend, [material])
            summary += one_summary
            rows += one_rows
            line = one_summary[0]
            if not number and line['error'] == 'model_error':
                print(FAILED)
                break
            # 자료마다 바로 보여 준다. 다 끝날 때까지 조용하면 멈춘 것처럼 보인다
            print(f"  {line['subject']}: {line['seconds']}초, 정리 {line['notes']}, 서술형 {line['essays']}, "
                  f"빈칸 {line['quiz']}, O/X {line['judges']}, 거름 {line['rejected']} {line['error']}", flush=True)
    compare.write_csv(out / 'compare_summary.csv', summary)
    compare.write_csv(out / 'compare_review.csv', rows)
    (out / 'preview.md').write_text(preview(rows), encoding='utf-8')
    text = overview(summary)
    (out / 'report.md').write_text('# 모델 비교 결과\n\n' + text + '\n\n'
                                   '품질은 이 표로 알 수 없다. compare_review.csv의 판정 칸에 O/X를 적어야 한다.\n', encoding='utf-8')
    print('\n' + text)
    print(f'\n저장한 곳: {out}\n만든 내용은 preview.md에서 읽어 볼 수 있습니다.')
    return summary, rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    parser.add_argument('--score', action='store_true', help='판정을 채운 CSV에서 부적절 비율 계산')
    args = parser.parse_args(argv)
    if args.score:
        for line in compare.score(OUT / 'compare_review.csv'):
            print(line)
        return
    logging.basicConfig(level=logging.ERROR, format='  %(message)s')
    print(f'모델 비교를 시작합니다. 보내는 자료는 예시 글 {len(compare.MATERIALS)}개뿐입니다.')
    print('Gemini 무료 요금제는 보낸 내용을 Google이 제품 개선에 씁니다. 쓰지 않을 항목은 Enter로 건너뜁니다.\n')
    gemini_key = ask_key('GEMINI_API_KEY', 'Gemini API 키', '')
    claude_key = ask_key('ANTHROPIC_API_KEY', 'Claude API 키 (Haiku 5.5. 유료. 없으면 Enter)', 'sk-ant-')
    hf_key = ask_key('HF_TOKEN', 'Hugging Face 토큰 (결제한 크레딧이 없으면 Enter)', 'hf_')
    backends = make_backends(gemini_key, hf_key, claude_key)
    if not backends:
        print('키가 없어 끝냅니다.')
        return
    run(backends)


if __name__ == '__main__':
    main()
