"""
샘플 단원 5개를 더 만든다 (과목 2개, 단원 6개를 채우는 데 쓴다. 첫 단원은 build_sample.py 가 만든다).

원문은 이 도구에서 직접 쓴 글이며 강의 자료가 아니다. 정리·서술형·O/X·빈칸은 앱이 쓰는 AI 서버에서 받았고,
서버가 원문 확인(server/verify.py)을 이미 통과시킨 것만 담는다. 받은 결과는 JSON 파일(--from 폴더)로 두고 이 도구가 한 파일로 묶는다.

  python tools/build_sample_more.py --from <out_0.json ... out_4.json 이 있는 폴더>
  python tools/build_sample_more.py --trim             이미 만든 sample-more.js 를 앱이 지금 만드는 개수와 종류에 맞게 자른다
  python tools/build_sample_more.py --add <단원.json>     이미 만든 sample-more.js 에 단원 하나를 더하거나(같은 단원이면 바꾼다) 한다
                                                      단원.json 은 {subject, unit, material, result} 꼴. AI 보충 설명과 심화 서술형(supplement)도 함께 담는다
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / 'public' / 'sample-more.js'
KEYS = ['headlines', 'notes', 'essays', 'judges', 'quiz', 'maths', 'explains']
# 사람이 읽고 뺀 약한 빈칸. 정답이 문장 속 말로 짐작되거나("주의를 기울인"), 뜻이 분명하지 않거나("최소한"), 같은 문장에서 두 번 묻는 것
DROP_QUIZ = {('기억의 종류', '인출'), ('기억의 종류', '주의'), ('탄력성과 소비자 잉여', '최소한'),
             ('경사하강법과 학습률', '학습률'),      # "여기서 η는 ____" 앞 글 없이는 무엇을 묻는지 모른다
             ('기억의 종류', '점화')}               # 절차기억 빈칸과 같은 문장
# 사람이 읽고 뺀 O/X. 바로 옆 진술과 거의 같은 것
DROP_JUDGE = {('경사하강법과 학습률', '학습률이 너무 작으면 손실이 안정적으로 줄지 못하고 발산한다.'),
              ('경사하강법과 학습률', '같은 손실에서 η = 1 이면 w는 부호만 바뀌어 최솟값 주변을 오가고, η가 1보다 작으면 w의 크기가 계속 커져 발산한다.')}  # "같은 손실" 앞 예시에 기댄다


def unit_of(d):
    r = d['result']
    if not r.get('ok'):
        raise SystemExit('만들지 못했다')
    gen = {k: r.get(k, []) for k in KEYS}
    gen['essays'] = list(gen['essays']) + list(r.get('extra_essays', []))      # AI 보충 심화 문제(supplement)도 서술형으로 함께 담는다
    gen['headlines'] = []
    gen['quiz'] = [q for q in gen['quiz'] if (d['unit'], q['answer']) not in DROP_QUIZ]
    if not gen['explains']:
        del gen['explains']
    return {'subject': d['subject'], 'unit': d['unit'], 'material': d['material'], 'generated': gen}


def write(units):
    head = '/* 샘플 단원(나머지). tools/build_sample_more.py 가 만든다. 직접 고치지 않는다. */' + chr(10)
    body = 'window.RecourseSamples = ' + json.dumps(units, ensure_ascii=False, indent=1) + ';' + chr(10)
    TARGET.write_text(head + body, encoding='utf-8', newline=chr(10))
    print('만들었다:', TARGET, len(units), '개 단원')


def trim(unit):
    """앱이 지금 처음에 만드는 것과 같게 자른다: 계산 문제·AI 보충 설명·심화 서술형은 빼고, 서술형·O/X·빈칸은 상한까지만 둔다."""
    sys.path.insert(0, str(ROOT))
    from server import verify
    sentences = verify.split_sentences(unit['material'])
    g = dict(unit['generated'])
    g['maths'] = []
    g.pop('explains', None)
    g['quiz'] = [q for q in g['quiz'] if (unit['unit'], q['answer']) not in DROP_QUIZ]
    g['judges'] = [j for j in g['judges'] if (unit['unit'], j['text']) not in DROP_JUDGE]
    g['essays'] = [e for e in g['essays'] if not e.get('supplement')][:verify.review_limits(sentences)[1]]
    g['judges'] = g['judges'][:verify.judge_limit(sentences)]
    room = verify.limits(sentences)[1] - len(g['essays']) - len(g['judges'])
    g['quiz'] = g['quiz'][:max(room, 0)]
    return dict(unit, generated=g)


def main():
    if '--trim' in sys.argv:
        text = TARGET.read_text(encoding='utf-8')
        units = json.loads(text[text.index('[', text.index('window.RecourseSamples')):text.rindex(']') + 1])
        return write([trim(u) for u in units])
    if '--add' in sys.argv:
        new = unit_of(json.loads(Path(sys.argv[sys.argv.index('--add') + 1]).read_text(encoding='utf-8')))
        text = TARGET.read_text(encoding='utf-8')
        units = json.loads(text[text.index('[', text.index('window.RecourseSamples')):text.rindex(']') + 1])
        units = [u for u in units if (u['subject'], u['unit']) != (new['subject'], new['unit'])] + [new]
        return write(units)
    src = Path(sys.argv[sys.argv.index('--from') + 1])
    units = []
    for f in sorted(src.glob('out_*.json')):
        d = json.loads(f.read_text(encoding='utf-8'))
        r = d['result']
        if not r.get('ok'):
            raise SystemExit(f'{f.name}: 만들지 못했다')
        gen = {k: r.get(k, []) for k in KEYS}
        gen['headlines'] = []
        gen['quiz'] = [q for q in gen['quiz'] if (d['unit'], q['answer']) not in DROP_QUIZ]
        units.append({'subject': d['subject'], 'unit': d['unit'], 'material': d['material'], 'generated': gen})
    write(units)


if __name__ == '__main__':
    main()
