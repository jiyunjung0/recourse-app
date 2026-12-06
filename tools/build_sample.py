"""
앱의 샘플 단원(public/sample-data.js)을 만든다.

샘플은 처음 온 사람이 가장 먼저 보는 화면이라, 정리·서술형(모범 답안 포함)·O/X·빈칸이 모두 들어 있어야 한다.
아래 RAW는 사람이 쓴 것이고, 앱이 AI 결과에 하는 것과 똑같은 원문 확인(server/verify.py)을 통과한 것만 파일에 담는다.
확인에서 하나라도 떨어지면 이 도구가 멈춘다. (원문은 이 도구에서 직접 쓴 글이며 강의 자료가 아니다.)

  python tools/build_sample.py           public/sample-data.js 를 다시 만든다
  python tools/build_sample.py --check   파일이 최신인지 확인만 한다 (시험에서 쓴다)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from server import verify  # noqa: E402

TARGET = ROOT / 'public' / 'sample-data.js'
SUBJECT, UNIT = '미시경제학', '한계효용과 수요'

SENTENCES = [
    '한계효용은 어떤 재화를 한 단위 더 소비할 때 추가로 얻는 만족의 크기이다.',
    '같은 재화를 계속 소비할수록 한계효용은 점점 줄어드는데, 이를 한계효용 체감의 법칙이라고 한다.',
    '한계효용이 0보다 크면 총효용은 계속 늘어나지만 늘어나는 폭은 작아진다.',
    '한계효용이 0이 되는 지점에서 총효용은 최대가 된다.',
    '한계효용이 음수가 되면 총효용은 오히려 줄어든다.',
    '소비자가 기꺼이 내려는 가격은 그 재화의 한계효용이 클수록 높다.',
    '소비량이 늘수록 한계효용이 줄어들기 때문에, 소비자는 가격이 낮아져야 더 많이 사려고 한다.',
    '이 때문에 수요곡선은 오른쪽 아래로 향한다.',
    '물은 생존에 꼭 필요해서 총효용이 매우 크지만, 흔해서 한계효용이 낮기 때문에 가격이 낮다.',
    '다이아몬드는 총효용은 작지만 희소해서 한계효용이 높기 때문에 가격이 높다.',
    '이것이 물과 다이아몬드의 역설이며, 가격은 총효용이 아니라 한계효용에 따라 정해진다고 보면 풀린다.',
    '소비자는 예산이 한정되어 있으므로 각 재화의 가격 한 단위당 한계효용이 같아지도록 소비를 나눈다.',
    '어떤 재화의 가격 한 단위당 한계효용이 다른 재화보다 높으면, 소비자는 그 재화를 더 사고 다른 재화를 덜 산다.',
    '이렇게 소비를 옮기면 더 산 재화의 한계효용이 줄어서, 결국 가격 한 단위당 한계효용이 같아진다.',
    '수요의 가격탄력성 E는 가격이 1% 변할 때 수요량이 몇 % 변하는지를 나타내며, 수요량 변화율을 가격 변화율로 나눈 값이다.',
]
# 수식 줄은 문장 나누기에서 빠지고, 계산 문제를 만들 때 따로 모은다
FORMULA = 'E = %ΔQ ÷ %ΔP'
MATERIAL = '\n'.join(SENTENCES) + '\n' + FORMULA


def point(label, text, *refs):
    return {'label': label, 'text': text, 'refs': list(refs)}


RAW = {
    'notes': [
        {'title': '한계효용이 변하면 총효용은 어떻게 되나', 'kind': 'cause',
         'summary': {'text': '한계효용이 줄어도 0보다 큰 동안 총효용은 늘고, 0에서 최대가 된다', 'refs': [3, 4]},
         'points': [point('', '한계효용이 0보다 크면 총효용 증가, 증가 폭은 작아짐', 3),
                    point('', '한계효용이 0이 되는 지점에서 총효용 최대', 4),
                    point('', '한계효용이 음수가 되면 총효용 감소', 5)]},
        {'title': '수요곡선은 왜 오른쪽 아래로 향하나', 'kind': 'cause',
         'summary': {'text': '소비가 늘수록 한계효용이 줄어 가격이 낮아져야 더 산다', 'refs': [7]},
         'points': [point('', '계속 소비 → 한계효용 감소', 2),
                    point('', '한계효용 감소 → 가격이 낮아져야 더 구매', 7),
                    point('', '그래서 수요곡선은 오른쪽 아래로', 8)]},
        {'title': '물과 다이아몬드의 가격', 'kind': 'compare',
         'summary': {'text': '가격은 총효용이 아니라 한계효용이 정한다', 'refs': [11]},
         'points': [point('물', '총효용은 크지만 흔해서 한계효용이 낮고 가격도 낮다', 9),
                    point('다이아몬드', '총효용은 작지만 희소해서 한계효용이 높고 가격도 높다', 10)]},
        {'title': '예산이 한정될 때의 소비 배분', 'kind': 'cause',
         'summary': {'text': '가격 한 단위당 한계효용이 같아지도록 소비를 나눈다', 'refs': [12]},
         'points': [point('', '가격 한 단위당 한계효용이 더 높은 재화를 더 구매', 13),
                    point('', '더 산 재화의 한계효용이 줄어 값이 같아짐', 14)]},
    ],
    'essays': [
        {'type': 'explain',
         'question': '같은 재화를 계속 소비하면 총효용은 어떻게 달라지는가? 한계효용이 0보다 클 때, 0이 될 때, 음수가 될 때를 나누어 이유와 함께 설명하라.',
         'items': [{'text': '같은 재화를 계속 소비하면 한계효용이 점점 줄어든다', 'refs': [2]},
                   {'text': '한계효용이 0보다 크면 총효용은 늘지만 늘어나는 폭은 작아진다', 'refs': [3]},
                   {'text': '한계효용이 0이 되는 지점에서 총효용이 최대가 된다', 'refs': [4]},
                   {'text': '한계효용이 음수가 되면 총효용이 오히려 줄어든다', 'refs': [5]}],
         'answer': {'text': '같은 재화를 계속 소비하면 한계효용이 점점 줄어든다. 한계효용이 0보다 큰 동안에는 총효용이 늘어나지만 늘어나는 폭은 작아지고, 한계효용이 0이 되는 지점에서 총효용이 최대가 된다. 그 뒤 한계효용이 음수가 되면 총효용은 오히려 줄어든다.',
                    'refs': [2, 3, 4, 5]}},
        {'type': 'explain',
         'question': '한 소비자가 같은 간식을 계속 먹다 보니 처음 한 개만큼 만족스럽지 않게 되었다. 이 경험이 수요곡선이 오른쪽 아래로 향하는 이유와 어떻게 이어지는지 설명하라.',
         'items': [{'text': '같은 재화를 소비할수록 한계효용이 줄어든다', 'refs': [2]},
                   {'text': '한계효용이 줄어서 소비자는 가격이 낮아져야 더 많이 사려고 한다', 'refs': [7]},
                   {'text': '그래서 수요곡선은 오른쪽 아래로 향한다', 'refs': [8]}],
         'answer': {'text': '같은 재화를 소비량을 늘려 갈수록 한계효용이 줄어든다. 한계효용이 줄어들기 때문에 소비자는 가격이 낮아져야 더 많이 사려고 하고, 이 때문에 수요곡선은 오른쪽 아래로 향한다.',
                    'refs': [2, 7, 8]}},
        {'type': 'compare',
         'question': '물은 꼭 필요한데도 가격이 낮고 다이아몬드는 없어도 되는데 가격이 높다. 총효용과 한계효용을 구분해서 이 역설이 어떻게 풀리는지 설명하라.',
         'items': [{'text': '물은 총효용이 크지만 흔해서 한계효용이 낮다', 'refs': [9]},
                   {'text': '다이아몬드는 총효용이 작지만 희소해서 한계효용이 높다', 'refs': [10]},
                   {'text': '가격은 총효용이 아니라 한계효용에 따라 정해진다', 'refs': [11]}],
         'answer': {'text': '물은 총효용이 매우 크지만 흔해서 한계효용이 낮기 때문에 가격이 낮고, 다이아몬드는 총효용은 작지만 희소해서 한계효용이 높기 때문에 가격이 높다. 가격은 총효용이 아니라 한계효용에 따라 정해진다고 보면 역설이 풀린다.',
                    'refs': [9, 10, 11]}},
        {'type': 'process',
         'question': '예산이 한정된 소비자는 소비를 어떻게 나누는가? 어떤 재화의 가격 한 단위당 한계효용이 더 높을 때 소비가 어떻게 바뀌고, 그 끝에 무엇이 같아지는지 순서대로 설명하라.',
         'items': [{'text': '예산이 한정되어 있어 가격 한 단위당 한계효용이 같아지도록 소비를 나눈다', 'refs': [12]},
                   {'text': '가격 한 단위당 한계효용이 더 높은 재화를 더 사고 다른 재화를 덜 산다', 'refs': [13]},
                   {'text': '더 산 재화의 한계효용이 줄어 결국 가격 한 단위당 한계효용이 같아진다', 'refs': [14]}],
         'answer': {'text': '예산이 한정되어 있으므로 소비자는 가격 한 단위당 한계효용이 같아지도록 소비를 나눈다. 어떤 재화의 가격 한 단위당 한계효용이 더 높으면 그 재화를 더 사고 다른 재화를 덜 산다. 이렇게 소비를 옮기면 더 산 재화의 한계효용이 줄어서 결국 가격 한 단위당 한계효용이 같아진다.',
                    'refs': [12, 13, 14]}},
    ],
    'judges': [
        {'ref': 4, 'statement': '한계효용이 0이 될 때 총효용이 가장 커진다.', 'truth': True},
        {'ref': 5, 'statement': '한계효용이 음수가 되면 총효용은 오히려 늘어난다.', 'truth': False},
        {'ref': 9, 'statement': '물은 흔해서 한계효용이 높기 때문에 가격이 높다.', 'truth': False},
        {'ref': 12, 'statement': '한정된 예산으로 소비하는 사람은 가격 한 단위당 한계효용을 같게 맞추려 소비를 나눈다.', 'truth': True},
        {'ref': 3, 'statement': '한계효용이 0보다 크면 총효용은 줄어들지만 줄어드는 폭은 작아진다.', 'truth': False},
        {'ref': 10, 'statement': '다이아몬드의 가격이 높은 것은 희소해서 한계효용이 높기 때문이다.', 'truth': True},
    ],
    'quizzes': [
        {'sentence_no': 2, 'answer': '한계효용 체감의 법칙'},
        {'sentence_no': 4, 'answer': '최대'},
        {'sentence_no': 5, 'answer': '음수'},
        {'sentence_no': 7, 'answer': '한계효용'},
        {'sentence_no': 9, 'answer': '생존'},
        {'sentence_no': 10, 'answer': '총효용'},
        {'sentence_no': 12, 'answer': '예산'},
        {'sentence_no': 14, 'answer': '한 단위당 한계효용'},
    ],
}


# 계산 문제: 계산식은 코드가 직접 계산해 답과 맞는 것만 담긴다
RAW_MATHS = [
    {'formula_no': 1, 'question': '가격이 10% 오르자 수요량이 5% 줄었다. 수요의 가격탄력성 E의 값은 얼마인가? (부호도 구하시오)',
     'expr': '-5 / 10', 'answer': -0.5, 'unit': ''},
    {'formula_no': 1, 'question': '가격이 20% 내리자 수요량이 30% 늘었다. 수요의 가격탄력성 E의 값은 얼마인가? (부호도 구하시오)',
     'expr': '30 / -20', 'answer': -1.5, 'unit': ''},
]


def build():
    sentences = verify.split_sentences(MATERIAL)
    assert list(sentences) == SENTENCES, '문장 나누기가 달라졌다'
    formulas = verify.extract_formulas(MATERIAL)
    assert formulas == [FORMULA], '수식 줄을 찾지 못했다'
    # 앱이 처음에 만드는 개수와 같게 자른다 (O/X와 빈칸의 상한). 계산 문제는 지금 앱이 만들지 않으므로 넣지 않는다
    judges = RAW['judges'][:verify.judge_limit(sentences)]
    room = verify.limits(sentences)[1] - len(RAW['essays']) - len(judges)
    # O/X로 묻는 문장을 빈칸으로 또 묻지 않는다 (O/X가 빈칸의 답을 보여 준다)
    judged = {j['ref'] for j in judges}
    quizzes = [q for q in RAW['quizzes'] if q['sentence_no'] not in judged]
    raw = dict(RAW, judges=judges, quizzes=quizzes[:room])
    result = verify.verify(sentences, raw)
    rejected = {k: v for k, v in result.pop('rejected').items() if v}
    if rejected or len(result['judges']) != len(raw['judges']) or len(result['quiz']) != len(raw['quizzes']):
        raise SystemExit('원문 확인에서 떨어진 항목이 있다: ' + json.dumps(rejected, ensure_ascii=False)
                         + f" (O/X {len(result['judges'])}/{len(raw['judges'])}, 빈칸 {len(result['quiz'])}/{len(raw['quizzes'])}, "
                         f"서술형 {len(result['essays'])}/{len(RAW['essays'])}, 정리 {len(result['notes'])}/{len(RAW['notes'])})")
    if len(result['essays']) != len(RAW['essays']) or any('answer' not in e for e in result['essays']):
        raise SystemExit('서술형이나 모범 답안이 확인에서 떨어졌다')
    result['headlines'] = []
    # 샘플은 사람이 원문과 맞춰 읽었다. 바꿔 쓴 말("늘어난다"→"증가")까지 "원문에 없는 낱말"로 띄우면 오류처럼 보여 지운다
    for block in result['notes']:
        for point in block['points']:
            point['extra'] = []
    data = {'subject': SUBJECT, 'unit': UNIT, 'material': MATERIAL, 'generated': result}
    return ('/* 샘플 단원. tools/build_sample.py 가 만든다. 직접 고치지 않는다. */\n'
            'window.RecourseSample = ' + json.dumps(data, ensure_ascii=False, indent=1) + ';\n')


if __name__ == '__main__':
    text = build()
    if '--check' in sys.argv:
        current = TARGET.read_text(encoding='utf-8') if TARGET.exists() else ''
        sys.exit(0 if current.replace('\r\n', '\n') == text else 1)
    TARGET.write_text(text, encoding='utf-8', newline='\n')
    print('만들었다:', TARGET, len(text), '글자')
