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
             ('기억의 종류', '점화'),               # 절차기억 빈칸과 같은 문장
             ('경사하강법과 학습률', '40번')}        # 예시 속 숫자를 계산하게 하는 빈칸. 원리를 묻지 않는다
# 사람이 읽고 뺀 O/X. 바로 옆 진술과 거의 같은 것
DROP_JUDGE = {('경사하강법과 학습률', '학습률이 너무 작으면 손실이 안정적으로 줄지 못하고 발산한다.'),
              ('경사하강법과 학습률', '같은 손실에서 η = 1 이면 w는 부호만 바뀌어 최솟값 주변을 오가고, η가 1보다 작으면 w의 크기가 계속 커져 발산한다.'),  # "같은 손실" 앞 예시에 기댄다
              ('시장 균형과 가격', '균형가격보다 가격이 낮으면 공급량이 수요량보다 많아져 초과공급이 생긴다.'),  # 초과수요 빈칸 문장이 답을 보여 준다
              ('시장 균형과 가격', '원재료 가격이 오르면 생산비가 늘어 공급이 감소하고, 공급곡선이 왼쪽으로 이동해 균형가격은 오르고 균형거래량은 줄어든다.'),  # 서술형 문제와 같은 내용을 그대로 옮김
              ('기억의 종류', '유지 시연이 정교화 시연보다 장기기억에 더 잘 저장된다.')}  # 바로 앞 유지 시연 O/X가 답을 보여 준다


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


# 사람이 읽고 고친 정리 항목: 원문 문장을 그대로 옮겨 다른 항목(이름표 + 짧은 말)과 모양이 다른 것, 앞 항목과 겹치는 것
POINT_FIX = {
    ('경사하강법과 학습률', '미니배치가 클수록 기울기 추정의 분산은 작아지지만 한 번 갱신의 계산량은 커진다.'): ('미니배치 크기', '클수록 기울기 분산은 작고 갱신당 계산은 큼'),
    ('시장 균형과 가격', '수요의 변화는 가격이 아닌 요인으로 곡선 자체가 이동하는 것이고, 수요량의 변화는 가격 변화로 곡선 위에서 움직이는 것이다.'): ('수요량의 변화', '가격 변화로 곡선 위에서 움직임'),
    ('시장 균형과 가격', '수요와 공급이 동시에 증가하면 균형거래량은 분명히 늘지만, 균형가격이 오를지 내릴지는 어느 쪽이 더 크게 변하는지에 달려 있다.'): ('동시 증가', '거래량은 늘고, 가격은 어느 쪽이 더 크게 변하는지에 달림'),
    ('탄력성과 소비자 잉여', '가격탄력성은 수요량의 변화율을 가격의 변화율로 나눈 값의 절댓값으로 계산한다.'): ('계산', '수요량 변화율 ÷ 가격 변화율의 절댓값'),
    ('망각과 인출', '무의미 철자를 쓴 것은 이미 아는 뜻이 기억에 끼어드는 것을 막기 위해서였다.'): ('무의미 철자', '이미 아는 뜻이 끼어드는 것을 막으려고 씀'),
    ('조건형성과 학습', '피로나 약물 때문에 잠깐 달라진 행동은 학습이 아니다.'): ('학습이 아닌 것', '피로나 약물로 잠깐 달라진 행동'),
    ('조건형성과 학습', '부분강화는 행동할 때마다 보상하지 않고 가끔 보상하는 방식이라 소거에 더 오래 저항한다.'): ('부분강화', '가끔 보상해서 소거에 더 오래 저항'),
}
# 사람이 고친 서술형 채점 항목: 원문 문장을 통째로 옮겨 옆 항목과 겹치는 것. None 이면 뺀다
ITEM_FIX = {
    ('경사하강법과 학습률', '신경망의 손실은 볼록이 아니어서 지역 최솟값이나 안장점에서 기울기가 0에 가까워질 수 있다.'): '지역 최솟값이나 안장점에서도 기울기가 0에 가까워진다',
    ('시장 균형과 가격', '수요와 공급이 동시에 증가하면 균형거래량은 분명히 늘지만, 균형가격이 오를지 내릴지는 어느 쪽이 더 크게 변하는지에 달려 있다.'): None,
    ('시장 균형과 가격', '어느 쪽이 더 크게 변하는지에 달려 있다'): '균형가격은 어느 쪽이 더 크게 변하는지에 달려 있다',
    ('시장 균형과 가격', '정부가 균형가격보다 높은 가격 하한을 정하면 초과공급이 생겨 팔리지 않는 물건이 남는다.'): '높은 가격 하한은 초과공급을 낳는다',
    ('조건형성과 학습', '부분강화는 행동할 때마다 보상하지 않고 가끔 보상하는 방식이라 소거에 더 오래 저항한다.'): '부분강화는 가끔 보상해서 소거에 더 오래 저항한다',
}
# 사람이 고친 서술형 모범 답안: 같은 말을 되풀이하거나 앞 예시("같은 손실")에 기대는 것
ANSWER_FIX = {
    ('시장 균형과 가격', '수요와 공급이 동시에 증가할 때'): '수요가 증가하면 균형가격과 균형거래량이 함께 늘고, 공급이 증가하면 균형거래량은 늘지만 균형가격은 내린다. 그래서 둘이 동시에 증가하면 균형거래량은 분명히 늘지만, 균형가격이 오를지 내릴지는 어느 쪽이 더 크게 변하는지에 달려 있다.',
    ('경사하강법과 학습률', '이차 함수에서 학습률 η에 상한이 있는 이유'): '학습률이 너무 크면 최솟값을 지나쳐 손실이 오히려 커질 수 있다. 이차 함수 손실에서 η = 1이면 w는 부호만 바뀌어 최솟값 주변을 오가고, 1보다 크면 w의 크기가 계속 커져 발산한다. 일반적으로 곡률이 h인 이차 함수에서는 η < 2/h여야 손실이 줄어든다.',
}


def tidy_texts(unit, g):
    name = unit['unit']
    notes = []
    for block in g['notes']:
        points = []
        for pt in block['points']:
            fix = POINT_FIX.get((name, pt['text']))
            if fix:
                pt = dict(pt, label=fix[0], text=fix[1])
                pt.pop('verbatim', None)
            points.append(dict(pt, extra=[]))      # 사람이 읽은 샘플이라 바꿔 쓴 말 표시는 지운다
        notes.append(dict(block, points=points))
    g['notes'] = notes
    essays = []
    for e in g['essays']:
        items = []
        for it in e.get('items', []):
            key = (name, it['text'])
            if key in ITEM_FIX:
                if ITEM_FIX[key] is None:
                    continue
                it = dict(it, text=ITEM_FIX[key])
                it.pop('verbatim', None)
            items.append(it)
        e = dict(e, items=items)
        ans = e.get('answer')
        if ans and ans.get('text'):
            text = ans['text'].lstrip(':： ')      # 모델 출력에 섞인 앞 쌍점
            for (u, start), new in ANSWER_FIX.items():
                if u == name and e['question'].startswith(start):
                    text = new
            e = dict(e, answer=dict(ans, text=text))
        essays.append(e)
    g['essays'] = essays


def trim(unit):
    """앱이 지금 처음에 만드는 것과 같게 자른다: 계산 문제·AI 보충 설명·심화 서술형은 빼고, 서술형·O/X·빈칸은 상한까지만 둔다."""
    sys.path.insert(0, str(ROOT))
    from server import verify
    sentences = verify.split_sentences(unit['material'])
    g = dict(unit['generated'])
    g['maths'] = []
    g.pop('explains', None)
    tidy_texts(unit, g)
    g['quiz'] = [q for q in g['quiz'] if (unit['unit'], q['answer']) not in DROP_QUIZ]
    g['judges'] = [j for j in g['judges'] if (unit['unit'], j['text']) not in DROP_JUDGE]
    g['essays'] = [e for e in g['essays'] if not e.get('supplement')][:verify.review_limits(sentences)[1]]
    g['judges'] = g['judges'][:verify.judge_limit(sentences)]
    judged = {j['sentence'] for j in g['judges']}
    g['quiz'] = [q for q in g['quiz'] if q['sentence'] not in judged]      # O/X로 묻는 문장을 빈칸으로 또 묻지 않는다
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
