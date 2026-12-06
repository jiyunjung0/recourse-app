"""
서버(Vercel)를 거치지 않고, 이 컴퓨터에서 문제 만들기 전체 과정(AI 호출 → 원문 확인 → 고쳐 쓰기 → 계산 문제)을 그대로 돌려 결과를 본다.
서버의 하루 호출 한도를 쓰지 않으므로 지시문이나 확인 규칙을 고치고 바로 다시 돌려 볼 수 있다. 좋아지면 그 코드를 배포한다.

  python tools/eval_local.py 자료1.txt 자료2_pages.json            실행
  python tools/eval_local.py 폴더 --type formula --subject 기계학습  폴더 안의 .txt와 *_pages.json을 모두 돌린다
  python tools/eval_local.py 자료.txt --order gemini                 무료 Gemini만 쓴다 (기본은 환경 변수의 LLM_ORDER)
  python tools/eval_local.py 폴더 --watch                            한 번 돌린 뒤 ai_check_result/rerun 파일이 생기면 코드를 다시 불러와 또 돌린다 (키를 다시 넣지 않는다)

 - 자료: .txt(그대로 붙여 넣는 글) 또는 *_pages.json(PDF의 쪽별 글 목록). 쪽별 글은 앱처럼 약 4,500자씩 나눠 한 단원씩 돌린다.
 - 키는 환경 변수나 프로젝트 폴더의 .env.local(한 줄에 GEMINI_API_KEY=키)에 있으면 쓰고, 없으면 물어본다. 입력한 키는 화면에 보이지 않고 파일에도 쓰지 않는다.
 - 결과: ai_check_result/eval_<자료이름>.json 과 같은 이름의 .txt(읽기 쉬운 보고). 자료 원문은 json에 담기므로 공개 저장소에 올리지 않는다(.gitignore 대상).
"""
import argparse
import importlib
import json
import logging
import os
import sys
import time
from getpass import getpass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import app as server_app, providers, verify  # noqa: E402

OUT = ROOT / 'ai_check_result'
TARGET = 4500        # 앱의 자료 나누기와 같은 크기 (public/course.js PART_TARGET)
TYPES = ('concept', 'argument', 'formula', 'fact')
NL = chr(10)


def chunks(pages, target=TARGET):
    out, cur, size = [], [], 0
    for i, text in enumerate(pages, 1):
        text = text.strip()
        if not text:
            continue
        block = f'[{i}쪽]{NL}{text}'
        if cur and size + len(block) > target:
            out.append(NL.join(cur))
            cur, size = [], 0
        cur.append(block)
        size += len(block)
    if cur:
        out.append(NL.join(cur))
    return out


def load(path):
    """자료 하나 → [(이름, 글)]"""
    if path.suffix == '.json':
        pages = json.loads(path.read_text(encoding='utf-8'))
        return [(f'{path.stem}_{i}', chunk) for i, chunk in enumerate(chunks(pages))]
    return [(path.stem, path.read_text(encoding='utf-8').strip())]


def order_wants(order, label):
    return not order or label.lower().split()[0] in order.lower()


def load_env_file():
    """프로젝트 폴더의 .env.local(KEY=값 줄)에 있는 키를 환경 변수로 읽는다. .env.* 는 깃에 올라가지 않는다."""
    path = ROOT / '.env.local'
    if not path.exists():
        return
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            if key.strip() in ('GEMINI_API_KEY', 'ANTHROPIC_API_KEY', 'HF_TOKEN', 'CLAUDE_MODEL', 'GEMINI_MODEL') and value.strip():
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def backends(order):
    load_env_file()
    for name, label in (('GEMINI_API_KEY', 'Gemini'), ('ANTHROPIC_API_KEY', 'Claude'), ('HF_TOKEN', 'Hugging Face')):
        if not os.environ.get(name) and order_wants(order, label):
            key = getpass(f'{label} 키 (없으면 그냥 Enter, 화면에 보이지 않습니다): ').strip()
            if key:
                os.environ[name] = key
    if order:
        os.environ['LLM_ORDER'] = order
    return providers.from_env()


def report(name, result):
    lines = [f'##### {name}  ok={result.get("ok")} mode={result.get("mode")} model={result.get("model")} 시간={result.get("ms", 0) / 1000:.0f}초 고쳐쓰기={result.get("repaired")}']
    counts = {k: len(result.get(k, [])) for k in ('notes', 'essays', 'judges', 'quiz', 'maths', 'explains', 'extra_essays')}
    no_answer = sum('answer' not in e for e in result.get('essays', []))
    composed = sum(bool((e.get('answer') or {}).get('composed')) for e in result.get('essays', []))
    no_summary = sum('summary' not in n for n in result.get('notes', []))
    lines.append(f'개수 {counts} | 모범답안 없는 서술형 {no_answer} (항목을 이어 만든 것 {composed}) | 요약 없는 정리 {no_summary} | 정리 문장 중 원문 복사 {result.get("note_copied")}/{result.get("note_points")}')
    rejected = {k: len(v) for k, v in (result.get('rejected') or {}).items()}
    lines.append(f'버려진 것 {rejected}')
    for key, reasons in (result.get('rejected') or {}).items():
        if reasons:
            lines.append(f'  - {key}: ' + ' / '.join(dict.fromkeys(reasons)))
    for n in result.get('notes', []):
        lines.append(f'[정리] {n["title"]} ({n.get("kind")}) 요약: {(n.get("summary") or {}).get("text")}')
        for p in n['points']:
            lines.append(f'    - {p.get("label")}: {p["text"][:120]}' + (' [원문]' if p.get('verbatim') else ' [복사]' if p.get('copy') else ''))
    for e in result.get('essays', []):
        lines.append(f'[서술형·{e["type"]}] {e["question"]}')
        lines.append(f'    모범답안: {(e.get("answer") or {}).get("text")}')
        for item in e['items']:
            lines.append(f'      * {item["text"][:100]}')
    for j in result.get('judges', []):
        lines.append(f'[O/X {"O" if j["truth"] else "X"}{"·코드" if j.get("by") == "code" else ""}] {j["text"]}')
    for q in result.get('quiz', []):
        lines.append(f'[빈칸] {q["text"][:120]} -> {q["answer"]}')
    for m in result.get('maths', []):
        lines.append(f'[풀이형] {m["question"]} -> {m["answer"]} {m.get("unit", "")}')
        for step in m.get('steps', []):
            lines.append(f'      {step["label"]}: {step["expr"]} = {step["value"]}')
    for x in result.get('explains', []):
        lines.append(f'[AI 보충 설명] {x["title"]}: {x["text"]}')
    for e in result.get('extra_essays', []):
        lines.append(f'[AI 보충 심화·{e["type"]}] {e["question"]}')
        lines.append(f'    모범답안: {e["answer"]["text"]}')
        for item in e['items']:
            lines.append(f'      * {item["text"][:100]}')
    return NL.join(lines)


def run_all(args, files):
    # 코드를 고쳤을 수 있으므로 서버 모듈을 다시 불러온다
    global server_app, providers, verify
    for name in ('server.nlp', 'server.meaning', 'server.verify', 'server.generator', 'server.providers', 'server.app'):
        if name in sys.modules:
            importlib.reload(sys.modules[name])
    server_app, providers, verify = sys.modules['server.app'], sys.modules['server.providers'], sys.modules['server.verify']
    os.environ['CLAUDE_EFFORT'] = args.effort      # 컴퓨터에 높게 잡힌 값이 있으면 생각에 토큰을 다 써서 글이 비므로 서버 기본(low)으로 맞춘다
    models = backends(args.order)
    if not models:
        sys.exit('쓸 수 있는 AI 키가 없습니다. 키를 넣거나 환경 변수를 설정하세요.')
    print('쓰는 모델:', ', '.join(getattr(m, 'name', type(m).__name__) for m in models))
    OUT.mkdir(exist_ok=True)
    summary = []
    for path in files:
        parts = load(path)
        if args.limit:
            parts = parts[:args.limit]
        for name, material in parts:
            sentences = verify.split_sentences(material)
            if not sentences:
                print(f'{name}: 문장을 찾지 못해 건너뜁니다')
                continue
            started = time.monotonic()
            kind = name.split('__')[0] if name.split('__')[0] in TYPES else args.type      # 파일 이름이 formula__자료.txt 꼴이면 그 유형으로
            result = server_app.build_course(models, sentences, kind, args.subject, time_budget=server_app.TIME_BUDGET, formulas=verify.extract_formulas(material))
            result['ms'] = int((time.monotonic() - started) * 1000)
            text = report(name, result)
            print(text + NL)
            (OUT / f'eval_{name}.txt').write_text(text, encoding='utf-8')
            (OUT / f'eval_{name}.json').write_text(json.dumps({'subject': args.subject, 'type': args.type, 'result': result}, ensure_ascii=False, indent=1), encoding='utf-8')
            summary.append(f'{name}: ' + ' '.join(f'{k}={len(result.get(k, []))}' for k in ('notes', 'essays', 'judges', 'quiz', 'maths')) +
                           f' 답없음={sum("answer" not in e for e in result.get("essays", []))} 요약없음={sum("summary" not in n for n in result.get("notes", []))}')
    (OUT / 'eval_summary.txt').write_text(NL.join(summary), encoding='utf-8')
    print('===== 요약 =====' + NL + NL.join(summary))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('paths', nargs='+', help='자료 파일이나 폴더')
    parser.add_argument('--type', default='concept', choices=TYPES, help='자료 유형 (기본 concept)')
    parser.add_argument('--subject', default='시험 과목', help='과목 이름')
    parser.add_argument('--order', default='', help='쓸 모델 순서. 예: gemini 또는 claude,gemini')
    parser.add_argument('--effort', default='low', help='Claude가 들이는 생각의 정도 (기본 low, 서버와 같음)')
    parser.add_argument('--limit', type=int, default=0, help='쪽별 자료에서 앞의 단원 몇 개만 (0이면 모두)')
    parser.add_argument('--watch', action='store_true', help='끝난 뒤 ai_check_result/rerun 파일이 생기면 다시 돌린다')
    args = parser.parse_args()

    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding='utf-8')      # 파일로 돌릴 때 cp949로 못 쓰는 글자(—)에서 죽지 않게
    logging.basicConfig(level=logging.WARNING)
    files = []
    for raw in args.paths:
        path = Path(raw)
        files += sorted(p for p in path.iterdir() if p.name.endswith(('.txt', '_pages.json'))) if path.is_dir() else [path]
    run_all(args, files)
    if not args.watch:
        return
    flag = OUT / 'rerun'
    print(NL + '다시 돌리려면 ai_check_result/rerun 파일을 만드세요. 끝내려면 Ctrl-C.')
    while True:
        if flag.exists():
            flag.unlink()
            run_all(args, files)
            print(NL + '(다음 실행을 기다립니다)')
        time.sleep(2)


if __name__ == '__main__':
    main()
