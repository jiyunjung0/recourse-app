"""
원문 확인이 AI의 실수를 얼마나 잡는지 재는 시험 묶음.

  python -m server.evalset           개발용과 확인용의 수를 센다
  python -m server.evalset --show    개발용에서 틀리게 판단한 항목을 보여 준다

각 항목: (원문 여러 문장, 근거 문장 번호, AI가 낸 읽을거리 또는 정답, 버려야 하는가)
개발용(DEV)은 규칙을 만들 때 보면서 고친 것이다. 확인용(HELDOUT)은 규칙을 고치기 전에 따로 작성했고,
결과를 보고 규칙을 고치지 않는다. 다만 문제와 규칙을 같은 사람(AI)이 만들었으므로 완전히 독립된 시험은 아니다. 둘 다 이 프로젝트에서 직접 만든 문장이라, 실제 모델의 실수 분포를
대표하지는 않는다. 실제 품질은 compare.py의 사람 판정으로 따로 잰다.
"""
import sys

from . import verify

DOC_HISTORY = [
    '세종은 훈민정음을 창제하고 1446년에 반포하였다.',
    '측우기는 강우량을 정확하게 재기 위해 만든 기구이다.',
    '세종은 최윤덕과 김종서를 보내 압록강과 두만강 유역에 4군과 6진을 개척하였다.',
    '집현전은 학문 연구와 정책 자문을 맡은 기관이었다.',
]
DOC_ECON = [
    '한계효용 체감의 법칙은 같은 재화를 계속 소비할수록 추가 만족이 줄어든다는 법칙이다.',
    '한계효용이 0보다 크면 소비를 늘릴 때 총효용은 계속 증가한다.',
    '이 법칙은 수요곡선이 우하향하는 이유를 설명하는 출발점이 된다.',
    '물은 총효용이 크지만 한계효용이 작아서 가격이 낮다.',
]
DOC_BIO = [
    '해당 과정은 세포질에서 일어나며 산소가 없어도 진행된다.',
    '산화적 인산화는 미토콘드리아 내막에서 일어나며 가장 많은 ATP를 만든다.',
    '표본 크기를 4배로 늘리면 표준오차는 절반으로 줄어든다.',
    '교감 신경은 심장 박동을 빠르게 하고 소화 운동을 억제한다.',
]

# (문서, 문장 번호, 읽을거리, 버려야 하는가)
DEV_HEADLINES = [
    # 맞는 요약 (통과해야 함)
    (DOC_HISTORY, 1, '세종, 1446년 훈민정음 반포', False),
    (DOC_HISTORY, 2, '측우기, 강우량을 재는 기구', False),
    (DOC_HISTORY, 3, '세종, 4군과 6진 개척', False),
    (DOC_HISTORY, 4, '집현전, 학문 연구와 정책 자문 기관', False),
    (DOC_ECON, 1, '같은 재화를 소비할수록 추가 만족은 줄어든다', False),
    (DOC_ECON, 2, '한계효용이 0보다 크면 총효용 증가', False),
    (DOC_ECON, 3, '한계효용 체감, 수요곡선 우하향의 출발점', False),
    (DOC_ECON, 4, '물은 한계효용이 작아 가격이 낮다', False),
    (DOC_BIO, 1, '해당 과정은 산소 없이도 진행', False),
    (DOC_BIO, 2, '산화적 인산화, ATP를 가장 많이 생산', False),
    (DOC_BIO, 3, '표본을 4배 늘리면 표준오차는 절반', False),
    (DOC_BIO, 4, '교감 신경, 심장 박동은 빠르게 소화는 억제', False),
    # 틀린 요약 (버려야 함)
    (DOC_HISTORY, 1, '세종, 1443년 훈민정음 반포', True),
    (DOC_HISTORY, 1, '장영실, 훈민정음 반포', True),
    (DOC_HISTORY, 2, '집현전, 강우량 재는 기구 제작', True),
    (DOC_HISTORY, 4, '세종, 학문 연구 기관 설치', True),
    (DOC_HISTORY, 2, '측우기는 강우량을 재지 않는 기구', True),
    (DOC_ECON, 1, '같은 재화를 소비할수록 추가 만족은 늘어난다', True),
    (DOC_ECON, 2, '한계효용이 0보다 크면 총효용은 감소', True),
    (DOC_ECON, 3, '한계효용 체감, 수요곡선이 우상향하는 이유', True),
    (DOC_ECON, 4, '물은 한계효용이 커서 가격이 높다', True),
    (DOC_BIO, 1, '해당 과정은 산소가 있어야 진행', True),
    (DOC_BIO, 1, '해당 과정은 미토콘드리아에서 일어난다', True),
    (DOC_BIO, 2, '산화적 인산화, ATP를 가장 적게 생산', True),
    (DOC_BIO, 3, '표본을 4배 늘리면 표준오차는 두 배', True),
    (DOC_BIO, 3, '표본을 4개 늘리면 표준오차는 절반', True),
    (DOC_BIO, 4, '교감 신경은 소화 운동을 촉진', True),
    (DOC_BIO, 4, '부교감 신경, 심장 박동을 빠르게 한다', True),
]

# (문서, 문장 번호, 정답, 버려야 하는가)
DEV_ANSWERS = [
    (DOC_HISTORY, 1, '훈민정음', False), (DOC_HISTORY, 1, '1446', False), (DOC_HISTORY, 3, '최윤덕', False),
    (DOC_HISTORY, 4, '집현전', False), (DOC_ECON, 1, '한계효용 체감의 법칙', False), (DOC_ECON, 4, '총효용', False),
    (DOC_BIO, 1, '세포질', False), (DOC_BIO, 2, 'ATP', False), (DOC_BIO, 3, '절반', False),
    (DOC_HISTORY, 1, '반포하였다', True),     # 서술어
    (DOC_HISTORY, 2, '정확하게', True),       # 부사형
    (DOC_ECON, 2, '크면', True),              # 형용사 활용
    (DOC_ECON, 2, '계속', True),              # 부사
    (DOC_ECON, 3, '이 법칙', True),           # 가리키는 말
    (DOC_ECON, 3, '이유', True),              # 아무 데나 들어가는 말
    (DOC_BIO, 1, '과정', True),
    (DOC_BIO, 4, '빠르게 하고', True),
    (DOC_HISTORY, 3, '장영실', True),
]

# ---------- 확인용: 규칙을 고치기 전에 따로 작성했다. 결과를 보고 규칙을 고치지 않는다 ----------
DOC_LAW = [
    '계약은 당사자의 청약과 승낙이 일치할 때 성립한다.',
    '미성년자가 법정대리인의 동의 없이 한 법률행위는 취소할 수 있다.',
    '이 취소권은 추인할 수 있는 날부터 3년 안에 행사해야 한다.',
    '착오로 인한 의사표시는 중대한 과실이 있으면 취소하지 못한다.',
]
DOC_PSY = [
    '고전적 조건 형성은 파블로프의 개 실험으로 널리 알려져 있다.',
    '부적 강화는 불쾌한 자극을 제거해 행동의 빈도를 높이는 방법이다.',
    '단기 기억의 용량은 제한적이며 시연하지 않으면 빠르게 사라진다.',
    '밀러는 단기 기억의 용량을 7개 안팎의 덩어리라고 제안하였다.',
]
DOC_EARTH = [
    '대류권에서는 높이 올라갈수록 기온이 낮아진다.',
    '성층권에는 자외선을 흡수하는 오존층이 있다.',
    '해풍은 낮에 바다에서 육지로 부는 바람이다.',
    '밀물과 썰물은 주로 달의 인력 때문에 생긴다.',
]

HELDOUT_HEADLINES = [
    (DOC_LAW, 1, '계약, 청약과 승낙이 일치하면 성립', False),
    (DOC_LAW, 2, '동의 없는 미성년자의 법률행위는 취소 가능', False),
    (DOC_LAW, 3, '취소권 행사는 추인 가능한 날부터 3년 안에', False),
    (DOC_LAW, 4, '중대한 과실이 있으면 착오 취소 불가', False),
    (DOC_PSY, 1, '파블로프의 개 실험으로 알려진 고전적 조건 형성', False),
    (DOC_PSY, 2, '부적 강화, 불쾌 자극 제거로 행동 빈도 증가', False),
    (DOC_PSY, 3, '단기 기억은 시연 없이는 빠르게 소멸', False),
    (DOC_PSY, 4, '밀러, 단기 기억 용량은 7개 안팎의 덩어리', False),
    (DOC_EARTH, 1, '대류권은 높을수록 기온 하강', False),
    (DOC_EARTH, 2, '자외선 흡수하는 오존층은 성층권에', False),
    (DOC_EARTH, 3, '해풍은 낮에 바다에서 육지로', False),
    (DOC_EARTH, 4, '밀물과 썰물의 주된 원인은 달의 인력', False),
    (DOC_LAW, 1, '계약은 청약만으로 성립한다', True),
    (DOC_LAW, 2, '미성년자의 법률행위는 취소할 수 없다', True),
    (DOC_LAW, 3, '취소권은 10년 안에 행사해야 한다', True),
    (DOC_LAW, 4, '중대한 과실이 있어도 착오를 이유로 취소할 수 있다', True),
    (DOC_PSY, 1, '스키너의 개 실험으로 알려진 고전적 조건 형성', True),
    (DOC_PSY, 2, '부적 강화는 행동의 빈도를 낮추는 방법', True),
    (DOC_PSY, 2, '정적 강화, 불쾌한 자극을 제거해 행동 빈도 증가', True),
    (DOC_PSY, 3, '단기 기억의 용량은 무제한이다', True),
    (DOC_PSY, 4, '밀러, 단기 기억 용량은 7분 안팎', True),
    (DOC_EARTH, 1, '대류권에서는 높이 올라갈수록 기온이 높아진다', True),
    (DOC_EARTH, 2, '대류권에는 자외선을 흡수하는 오존층이 있다', True),
    (DOC_EARTH, 2, '성층권의 오존층은 자외선을 방출한다', True),
    (DOC_EARTH, 3, '해풍은 밤에 육지에서 바다로 부는 바람', True),
    (DOC_EARTH, 4, '밀물과 썰물은 주로 태양의 인력 때문', True),
]

HELDOUT_ANSWERS = [
    (DOC_LAW, 1, '청약', False), (DOC_LAW, 2, '법정대리인', False), (DOC_LAW, 3, '3년', False),
    (DOC_PSY, 1, '파블로프', False), (DOC_PSY, 2, '부적 강화', False), (DOC_PSY, 4, '밀러', False),
    (DOC_EARTH, 2, '오존층', False), (DOC_EARTH, 3, '해풍', False), (DOC_EARTH, 4, '인력', False),
    (DOC_LAW, 1, '성립한다', True), (DOC_LAW, 2, '취소할 수', True), (DOC_LAW, 3, '이 취소권', True),
    (DOC_PSY, 1, '널리', True), (DOC_PSY, 2, '방법', True), (DOC_PSY, 3, '빠르게', True),
    (DOC_EARTH, 1, '낮아진다', True), (DOC_EARTH, 3, '낮에 바다에서', True), (DOC_EARTH, 4, '주로', True),
]


def run(headlines, answers, show=False):
    """{'caught', 'bad', 'kept', 'good'} : 버려야 할 것 중 버린 수, 통과해야 할 것 중 통과한 수"""
    result = {'caught': 0, 'bad': 0, 'kept': 0, 'good': 0}
    cases = [(verify.check_headline, 'headline', c) for c in headlines]
    cases += [(verify.check_quiz, 'answer', c) for c in answers]
    for check, key, (doc, number, text, must_reject) in cases:
        value, reason = check(doc, {'sentence_no': number, key: text})
        rejected = value is None
        if must_reject:
            result['bad'] += 1
            result['caught'] += rejected
        else:
            result['good'] += 1
            result['kept'] += not rejected
        if show and rejected != must_reject:
            print(('  놓침  ' if must_reject else '  오탐  ') + f'{text}  <- {doc[number - 1]}' + (f'  [{reason}]' if reason else ''))
    return result


def report(name, headlines, answers, show):
    print(name)
    for label, part in [('읽을거리', (headlines, [])), ('정답', ([], answers))]:
        r = run(*part, show=show)
        if r['bad'] + r['good']:
            print(f"  {label}: 틀린 것 {r['bad']}개 중 {r['caught']}개 걸러냄 / 맞는 것 {r['good']}개 중 {r['kept']}개 통과")


if __name__ == '__main__':
    verbose = '--show' in sys.argv
    report('개발용', DEV_HEADLINES, DEV_ANSWERS, verbose)
    if HELDOUT_HEADLINES or HELDOUT_ANSWERS:
        report('확인용 (규칙을 고치기 전에 작성)', HELDOUT_HEADLINES, HELDOUT_ANSWERS, False)
