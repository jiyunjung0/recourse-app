"""
공개 LLM 비교: 같은 자료를 모델마다 넣고, 걸린 시간과 원문 확인 통과 결과를 모은다.
자동 수치만으로는 품질을 알 수 없어, 통과한 항목을 CSV로 뽑아 사람이 "판정" 칸을 채운다.
  판정 칸에는 적절하면 O, 틀리거나 어색하면 X 를 적는다.
"""
import csv
import time
from collections import Counter

from . import verify
from .app import fill_gaps, run_model as ask_model

# 비교용 예시 자료 (직접 쓴 짧은 글). 본인 강의 노트로 바꿔 넣어도 된다. (과목, 유형, 내용)
MATERIALS = [
    ('한국사', 'fact', """세종은 백성이 쉽게 익힐 수 있는 글자인 훈민정음을 창제하고 1446년에 반포하였다.
집현전은 학문 연구와 정책 자문을 맡은 기관이었다.
측우기는 강우량을 같은 기준으로 재기 위해 만든 기구이다.
앙부일구는 그림자의 위치로 시간과 절기를 알 수 있게 만든 해시계이다.
세종은 최윤덕과 김종서를 보내 압록강과 두만강 유역에 4군과 6진을 개척하였다."""),
    ('미시경제학', 'concept', """한계효용은 재화를 한 단위 더 소비할 때 추가로 얻는 만족이다.
한계효용 체감의 법칙은 같은 재화를 계속 소비할수록 한계효용이 점점 줄어든다는 법칙이다.
한계효용이 0보다 크면 소비를 늘릴 때 총효용은 계속 증가한다.
소비자는 가격 대비 한계효용이 같아지도록 예산을 나눌 때 효용이 가장 커진다."""),
    ('통계학', 'formula', """표준오차는 표본평균이 표본마다 얼마나 달라지는지를 나타내는 값이다.
모표준편차를 아는 경우 표준오차는 모표준편차를 표본 크기의 제곱근으로 나눈 값이다.
표본 크기를 4배로 늘리면 표준오차는 절반으로 줄어든다.
95퍼센트 신뢰구간은 표본평균에서 표준오차의 약 1.96배를 더하고 빼서 구한다."""),
    ('생명과학', 'concept', """세포 호흡은 포도당을 분해해 ATP를 만드는 과정이다.
해당 과정은 세포질에서 일어나며 산소가 없어도 진행된다.
TCA 회로는 미토콘드리아의 기질에서 일어난다.
산화적 인산화는 미토콘드리아 내막에서 일어나며 가장 많은 ATP를 만든다."""),
    ('Interaction Design', 'concept', """Interaction design is about designing interactive products to support the way people communicate and interact in their everyday and working lives.
The process of interaction design involves four basic activities: establishing requirements, designing alternatives, prototyping, and evaluating.
Usability goals include being effective to use, efficient to use, safe to use, having good utility, easy to learn and easy to remember.
A conceptual model is a high-level description of how a system is organized and operates.
Affordance refers to an attribute of an object that allows people to know how to use it.
Feedback means sending back information about what action has been done and what has been accomplished.
Prototypes can be low-fidelity, such as paper sketches, or high-fidelity, such as working software.
Low-fidelity prototypes are cheap and quick to produce, so designers can explore many ideas early."""),
    ('Cognitive Psychology (slides)', 'concept', """[1쪽]
Memory systems
Sensory memory
- holds raw input for less than a second
Working memory
- holds a few items at a time, usually about four
- information fades within seconds unless it is rehearsed
[2쪽]
Forgetting
Decay
- memory traces weaken as time passes without use
Interference
- similar memories compete, so new learning can disrupt old learning
[3쪽]
Retrieval practice
- Testing yourself strengthens long-term memory more than rereading does
- Spacing study sessions apart improves retention compared with massing them
- The benefit shows up mainly on delayed tests"""),
    ('논리학', 'argument', """어떤 추론이 타당하다는 것은 전제가 모두 참일 때 결론이 거짓일 수 없다는 뜻이다.
건전한 추론은 타당하면서 전제가 모두 실제로 참인 추론이다.
따라서 타당한 추론이라도 전제 가운데 하나가 거짓이면 건전하지 않다.
모든 새는 날 수 있고 펭귄은 새이므로 펭귄은 날 수 있다는 추론은 타당하다.
그러나 모든 새가 날 수 있다는 전제가 거짓이기 때문에 이 추론은 건전하지 않다.
추론을 비판할 때는 형식이 타당하지 않다고 주장하거나 전제가 거짓이라고 주장할 수 있다."""),
    ('심리학', 'argument', """간격을 두고 복습하면 한 번에 몰아서 공부할 때보다 오래 기억하는 경향이 있다.
시험을 치르듯 기억에서 꺼내 보는 연습은 다시 읽기보다 장기 기억에 유리하다는 연구가 있다.
다만 바로 치르는 시험에서는 몰아서 공부한 쪽의 점수가 더 높게 나오기도 한다.
따라서 공부 방법의 효과는 언제 평가하는지에 따라 다르게 보일 수 있다."""),
]


def run_model(backend, materials=MATERIALS):
    """
    한 모델의 결과. (자료별 요약 목록, 사람이 판정할 행 목록)
    서버와 같은 과정(실패하면 한 번 더 묻기, 원문 확인)을 거친다. Kiwi로 채우기 전의 AI 결과만 센다.
    """
    summary, rows = [], []
    for subject, material_type, text in materials:
        sentences = verify.split_sentences(text)
        started = time.monotonic()
        result, reason, attempts = ask_model(backend, sentences, material_type, subject)
        result = result or {'notes': [], 'essays': [], 'quiz': [], 'judges': [], 'rejected': {}}
        seconds = round(time.monotonic() - started, 1)
        before = verify.coverage(result, sentences)
        if result['notes'] or result['quiz']:
            result, gap_added, gap_regions = fill_gaps(backend, result, sentences, material_type, subject)
        else:
            gap_added = gap_regions = 0
        why = Counter(reason_ for found in result['rejected'].values() for reason_ in found)
        asked = {q['sentence'] for q in result['quiz']}
        notes, _items = verify.written_points(result)
        note_total, note_copied = verify.copy_stats(result)
        done_s, all_s, done_p, all_p = verify.coverage(result, sentences)
        summary.append({
            'model': backend.name, 'subject': subject, 'seconds': seconds, 'attempts': attempts,
            'notes': notes, 'copied': f'{note_copied}/{note_total}', 'essays': len(result['essays']), 'quiz': len(result['quiz']), 'judges': len(result.get('judges', [])),
            'sentences_covered': f'{done_s}/{all_s}', 'pages_covered': f'{done_p}/{all_p}' if all_p else '-',
            'pages_before_refill': f'{before[2]}/{before[3]}' if before[3] else '-', 'refilled': f'{gap_added} items from {gap_regions} pages',
            'rejected': sum(why.values()), 'sentences_asked': f'{len(asked)}/{len(sentences)}',
            'why_rejected': ', '.join(f'{k} {v}' for k, v in why.most_common()), 'error': reason,
        })

        def row(kind, body, answer, source):
            rows.append({'model': backend.name, 'subject': subject, 'kind': kind, 'text': body,
                         'answer': answer, 'source': source, '판정': ''})

        for block in result['notes']:
            head = f"[{block['title']}·{block.get('kind', 'list')}]"
            if block.get('summary'):
                row('정리(결론)', f"{head} 결론: {block['summary']['text']}", '', ' / '.join(block['summary']['sources']))
            for point in block['points']:
                mark = '정리(원문으로 바뀜)' if point.get('verbatim') else '정리(원문과 거의 같음)' if point.get('copy') else '정리'
                label = f"{point['label']}: " if point.get('label') else ''
                row(mark, f"{head} {label}{point['text']}", '', ' / '.join(point['sources']))
        for essay in result['essays']:
            row('서술형', essay['question'],
                '\n'.join(('(원문) ' if i.get('verbatim') else '') + i['text'] for i in essay['items']),
                ' / '.join(dict.fromkeys(s for i in essay['items'] for s in i['sources'])))
        for q in result['quiz']:
            row('빈칸 문제', q['text'], q['answer'], q['sentence'])
        for j in result.get('judges', []):
            row('O/X 문제', j['text'], 'O' if j['truth'] else 'X', j['sentence'])
    return summary, rows


def write_csv(path, rows):
    if not rows:
        return
    # 엑셀에서 한글이 깨지지 않도록 BOM을 붙인다
    with open(path, 'w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def score(path):
    """판정을 채운 CSV에서 모델·종류별 부적절(X) 비율을 센다. 판정하지 않은 행은 따로 센다."""
    table = {}
    with open(path, encoding='utf-8-sig', newline='') as handle:
        for row in csv.DictReader(handle):
            key = (row['model'], row['kind'])
            item = table.setdefault(key, {'judged': 0, 'bad': 0, 'blank': 0})
            mark = row.get('판정', '').strip().upper()
            if mark in ('O', 'X'):
                item['judged'] += 1
                item['bad'] += mark == 'X'
            else:
                item['blank'] += 1
    return [{'model': m, 'kind': k, **v, 'bad_ratio': round(v['bad'] / v['judged'], 3) if v['judged'] else None}
            for (m, k), v in sorted(table.items())]
