"""
뜻이 바뀐 요약과 문제로 낼 수 없는 정답을 거르는 규칙. AI 모델 없이 Kiwi 형태소 분석으로 한다.

의심스러우면 버리는 쪽으로 정했다. 그래서 맞는 요약도 버려질 수 있다 (그때는 원문 문장이 대신 쓰인다).
뜻을 "이해"하는 것이 아니므로 다음은 잡지 못한다: 주어와 목적어가 뒤바뀐 문장, 목록에 없는 반대말,
원인과 결과를 뒤집은 문장, 조건을 빼 버린 요약.
"""
import re

from . import nlp

# ---------- 부정 ----------
_NEGATIONS = {
    ('안', 'MAG'), ('못', 'MAG'), ('않', 'VX'), ('못하', 'VX'), ('없', 'VA'), ('없이', 'MAG'),
    ('아니', 'VCN'), ('말', 'VX'), ('불가', 'NNG'), ('불가능', 'NNG'), ('불능', 'NNG'),
}


def has_negation(text):
    return any((t.form, t.tag.split('-')[0]) in _NEGATIONS for t in nlp.tokens(text))


# ---------- 반대말 ----------
# 용언(동사·형용사)은 Kiwi가 찾은 기본형으로 비교한다
_PREDICATE_PAIRS = [
    ({'늘', '늘리', '늘어나'}, {'줄', '줄이', '줄어들'}),
    ({'크'}, {'작'}),
    ({'높'}, {'낮'}),
    ({'많'}, {'적'}),
    ({'길'}, {'짧'}),
    ({'빠르'}, {'느리'}),
    ({'강하'}, {'약하'}),
    ({'오르'}, {'내리'}),
]
# 한자어는 글자가 들어 있는지로 비교한다 (Kiwi가 "우상향"을 나눠서 분석하기 때문)
_WORD_PAIRS = [
    ('증가', '감소'), ('상승', '하락'), ('상승', '하강'), ('우상향', '우하향'), ('촉진', '억제'),
    ('흡수', '방출'), ('팽창', '수축'), ('확대', '축소'), ('최대', '최소'), ('이상', '이하'), ('초과', '미만'),
    ('유리', '불리'), ('찬성', '반대'), ('허용', '금지'), ('이전', '이후'), ('내부', '외부'),
]
# "늘다"와 "증가"처럼 같은 방향을 나타내는 말은 서로 바꿔 쓸 수 있게 함께 센다
_SAME_DIRECTION = {'증가': ('늘', '늘리', '늘어나'), '감소': ('줄', '줄이', '줄어들')}


def _predicates(text):
    return {t.form for t in nlp.tokens(text) if t.tag.split('-')[0] in ('VV', 'VA', 'XR', 'VX')}


def _directions(text):
    """글에 나타난 방향들. {(묶음 번호, 0 또는 1)}"""
    found = set()
    verbs = _predicates(text)
    flat = nlp.squash(text)
    for i, sides in enumerate(_PREDICATE_PAIRS):
        for side in (0, 1):
            if verbs & sides[side]:
                found.add((('p', i), side))
    for i, sides in enumerate(_WORD_PAIRS):
        for side in (0, 1):
            if sides[side] in flat:
                found.add((('w', i), side))
    # 증가/감소 <-> 늘다/줄다 를 같은 축으로 맞춘다
    amount_p, amount_w = ('p', 0), ('w', 0)
    for side in (0, 1):
        if (amount_p, side) in found or (amount_w, side) in found:
            found.update({(amount_p, side), (amount_w, side)})
    return found


def reversed_direction(headline, source):
    """
    글에는 있고 원문에는 없는 방향이, 원문에서는 반대쪽으로만 나올 때 True.
    글에 두 방향이 함께 있어도("늘릴 때 ... 감소한다") 원문에 없는 쪽을 말하면 걸러낸다.
    """
    claimed, stated = _directions(headline), _directions(source)
    for axis, side in claimed:
        if (axis, side) not in stated and (axis, 1 - side) in stated:
            return True
    return False


# ---------- 수량 ----------
_NUMBER_WORDS = {'한': '1', '두': '2', '세': '3', '네': '4', '다섯': '5', '여섯': '6', '일곱': '7', '여덟': '8',
                 '아홉': '9', '열': '10', '수십': '수십', '수백': '수백'}
_UNITS = {'배', '개', '년', '분', '초', '시간', '일', '주', '개월', '달', '명', '회', '번', '원', '점', '살', '세', '도', '가지', '단계', '퍼센트'}


def quantities(text):
    """{(수, 단위)} 와 '절반'. 예: "4배" -> ('4','배'), "두 배" -> ('2','배')"""
    out = set()
    toks = nlp.tokens(text)
    for current, following in zip(toks, toks[1:]):
        tag = current.tag.split('-')[0]
        number = None
        if tag == 'SN':
            number = current.form.replace(',', '')
        elif tag in ('MM', 'NR') and current.form in _NUMBER_WORDS:
            number = _NUMBER_WORDS[current.form]
        if number is not None and following.form in _UNITS:
            out.add((number, following.form))
    if '절반' in nlp.squash(text):
        out.add(('절반', ''))
    return out


def new_quantity(headline, source):
    return bool(quantities(headline) - quantities(source))


# ---------- 낱말의 출처 ----------
_FLIPPING_PREFIXES = ('부', '비', '불', '무', '미', '반', '역', '탈')
_REFERENCE = re.compile(r'^(이|그|이러한|이런|그러한|그런|해당|이는|이를|이때|이것|그것|이와|이로|이후|따라서|또한|즉|다만|하지만|그러나)(\s|는|은|을|를|의|에|로|,)')


def context_of(sentences, number):
    """근거 문장. 앞 문장을 가리키며 시작하면("이 법칙", "해당 과정") 앞의 두 문장까지 함께 본다."""
    index = number - 1
    start = max(0, index - 2) if _REFERENCE.match(sentences[index]) else index
    return ' '.join(sentences[start:index + 1])


NEAR = 3      # 근거 문장 앞뒤로 이만큼 떨어진 문장의 낱말은 같은 대목의 말로 보고 섞은 것으로 치지 않는다


def near_of(sentences, numbers):
    """근거 문장들의 앞뒤 NEAR개 문장."""
    picked = set()
    for n in numbers:
        picked.update(range(max(0, n - 1 - NEAR), min(len(sentences), n + NEAR)))
    return ' '.join(sentences[i] for i in sorted(picked))


def check_words(headline, sentences, number, lenient=False):
    """(버리는 이유 또는 None, 원문 어디에도 없는 낱말 목록). number는 근거 문장 번호 하나 또는 여러 개.
    lenient: 정리·서술형처럼 여러 문장을 엮어 쓰는 글이면 근거 앞뒤 대목의 낱말은 섞은 것으로 치지 않는다 (O/X의 틀린 진술은 섞음이 오류 신호라 쓰지 않는다)."""
    numbers = number if isinstance(number, list) else [number]
    if is_english(' '.join(sentences[n - 1] for n in numbers)):
        return _check_words_en(headline, sentences, numbers, lenient)
    context = nlp.squash(' '.join(context_of(sentences, n) for n in numbers))
    document = nlp.squash(' '.join(sentences))
    near = nlp.squash(near_of(sentences, numbers)) if lenient else ''
    found = nlp.nouns(headline)
    actions = nlp.action_nouns(headline)
    new_words = []
    for form, tag in found:
        word = nlp.squash(form)
        if word in context:
            continue
        # "교감" -> "부교감"처럼 원문 낱말 앞에 뜻을 바꾸는 글자를 붙인 경우
        if len(word) >= 3 and word[0] in _FLIPPING_PREFIXES and word[1:] in context:
            return '원문 낱말에 뜻을 바꾸는 접두사가 붙음', new_words
        if tag in nlp.NAME_TAGS:
            return '근거 문장에 없는 이름이나 용어', new_words
        # 동작을 나타내는 말("진행", "설치")은 풀어 쓰면 달라지므로, 다른 문장에 있어도 섞은 것으로 보지 않는다
        if word in document and word not in near and form not in actions:
            return '다른 문장의 낱말을 섞음', new_words
        new_words.append(form)
    if found and len(new_words) * 2 > len(found):
        return '원문에 없는 낱말이 너무 많음', new_words
    return None, new_words



# ---------- 영어 자료 ----------
# 영어 원문은 Kiwi(한국어 분석기)로 부정과 낱말을 가려낼 수 없다. 숫자, 부정, 늘고 주는 방향, 이름, 낱말의 출처를 따로 본다.
_HANGUL = re.compile(r'[가-힣]')
_LETTER = re.compile(r'[A-Za-z가-힣]')


_TEX = re.compile(r'\$\$.*?\$\$|\$[^$\n]*\$|\\[A-Za-z]+', re.S)


def is_english(text):
    """글자 가운데 한글이 10% 미만이면 영어 글로 본다. LaTeX 수식($...$)과 \\명령은 글자로 세지 않는다."""
    text = _TEX.sub(' ', str(text))
    letters = _LETTER.findall(text)
    return len(letters) >= 8 and len(_HANGUL.findall(text)) / len(letters) < 0.1


_EN_NEGATION = re.compile(r"\b(not|no|never|cannot|without|neither|nor|none|nothing|hardly|unable)\b|n't\b", re.I)
_EN_PAIRS = [
    ({'increase', 'increases', 'increased', 'increasing', 'rise', 'rises', 'rising', 'grow', 'grows', 'growing', 'higher', 'greater',
      'more', 'larger', 'bigger', 'faster', 'maximize', 'maximise', 'maximum', 'maximal', 'positive', 'upward', 'before', 'earlier'},
     {'decrease', 'decreases', 'decreased', 'decreasing', 'fall', 'falls', 'falling', 'drop', 'drops', 'shrink', 'lower', 'fewer', 'less',
      'smaller', 'slower', 'minimize', 'minimise', 'minimum', 'minimal', 'negative', 'downward', 'after', 'later'}),
    ({'high', 'strong', 'stronger', 'fast', 'large', 'many', 'long', 'open', 'direct', 'internal', 'static', 'simple', 'supervised'},
     {'low', 'weak', 'weaker', 'slow', 'small', 'few', 'short', 'closed', 'indirect', 'external', 'dynamic', 'complex', 'unsupervised'}),
]
_EN_QUANT = {'twice', 'double', 'doubled', 'half', 'triple', 'tripled', 'thrice', 'two', 'three', 'four', 'five', 'six', 'seven',
             'eight', 'nine', 'ten', 'hundred', 'thousand', 'million', 'billion', 'percent'}
_EN_STOP = set('the a an of to in on at for and or but is are was were be been being it its this that these those with by as from into '
               'than then so such can may might will would should could also which who whom whose what when where how why have has had '
               'their there they them each other any all some more most very about over under between within using used uses use'.split())
_EN_SUFFIXES = ('ization', 'isation', 'ational', 'ations', 'ation', 'ness', 'ments', 'ment', 'ities', 'ity', 'ing', 'ied', 'ies',
                'ed', 'es', 'ly', 'al', 's')


def _en_words(text):
    return re.findall(r"[A-Za-z][A-Za-z\-']*", str(text))


def _en_stem(word):
    word = word.lower().strip("-'")
    for suffix in _EN_SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[:-len(suffix)]
    return word


def _same_stem(a, b):
    return a == b or (min(len(a), len(b)) >= 5 and (a.startswith(b) or b.startswith(a)))


def _en_sides(text):
    words = {w.lower() for w in re.findall(r'[A-Za-z]+', str(text))}      # "high-level"은 high와 level로 나눠 본다
    return {(i, side) for i, pair in enumerate(_EN_PAIRS) for side in (0, 1) if words & pair[side]}


def outside_en(text, document, titled=False):
    """
    영어 제목이나 질문에, 자료에 없는 이름(문장 첫 낱말이 아닌 대문자 낱말, 약어)이 있는가.
    titled: 제목은 낱말마다 대문자로 쓰기도 해서 대문자 여부를 보지 않는다. 대신 약어가 자료에 있어야 하고,
            핵심 낱말(4글자 이상)의 절반 이상이 자료에 있어야 한다.
    """
    known = {w.lower() for w in _en_words(document)}
    stems = {_en_stem(w) for w in _en_words(document)}

    def in_document(word):
        return word.lower() in known or any(_same_stem(_en_stem(word), s) for s in stems)

    words = _en_words(text)
    if titled:
        if any(len(w) >= 2 and w.isupper() and not in_document(w) for w in words):
            return '원문에 없는 이름이나 용어'
        content = [w for w in words if len(w) >= 4 and w.lower() not in _EN_STOP]
        if content and sum(in_document(w) for w in content) * 2 < len(content):
            return '원문에 없는 이름이나 용어'
        return None
    for word in words[1:]:
        if (word[0].isupper() or (len(word) >= 2 and word.isupper())) and not in_document(word):
            return '원문에 없는 이름이나 용어'
    return None


def _check_meaning_en(text, sources):
    negated = bool(_EN_NEGATION.search(text))
    stated = [bool(_EN_NEGATION.search(s)) for s in sources]
    if (negated and not any(stated)) or (not negated and all(stated)):
        return '긍정과 부정이 원문과 다름'
    claimed, known = _en_sides(text), _en_sides(' '.join(sources))
    if any((axis, side) not in known and (axis, 1 - side) in known for axis, side in claimed):
        return '늘고 줄기 같은 방향이 원문과 반대'
    words = {w.lower() for w in _en_words(text)} & _EN_QUANT
    if words - {w.lower() for w in _en_words(' '.join(sources))}:
        return '원문에 없는 수량 표현'
    return None


def _check_words_en(text, sentences, numbers, lenient=False):
    context = ' '.join(context_of(sentences, n) for n in numbers)
    document = ' '.join(sentences)
    context_words = {w.lower() for w in _en_words(context)}
    context_stems = {_en_stem(w) for w in _en_words(context)}
    document_stems = {_en_stem(w) for w in _en_words(document)}
    near_stems = {_en_stem(w) for w in _en_words(near_of(sentences, numbers))} if lenient else set()

    def in_context(word):
        return word.lower() in context_words or any(_same_stem(_en_stem(word), s) for s in context_stems)

    words = _en_words(text)
    # 문장 첫 낱말을 뺀 대문자 낱말(이름, 약어)이 근거에 없으면 지어낸 이름일 위험이 크다
    for word in words[1:]:
        if (word[0].isupper() or (len(word) >= 2 and word.isupper())) and not in_context(word):
            return '근거 문장에 없는 이름이나 용어', []
    content = [w for w in words if len(w) >= 4 and w.lower() not in _EN_STOP]
    new = [w for w in content if not in_context(w)]
    for word in new:
        stem = _en_stem(word)
        if len(stem) >= 5 and any(_same_stem(stem, s) for s in document_stems) and not any(_same_stem(stem, s) for s in near_stems):
            return '다른 문장의 낱말을 섞음', []
    if content and len(new) * 2 > len(content):
        return '원문에 없는 낱말이 너무 많음', new
    return None, new


def check_meaning_of(headline, sources):
    """AI가 쓴 문장이 근거 문장들과 어긋나 보이면 이유를 돌려준다."""
    if is_english(' '.join(sources)):
        return _check_meaning_en(headline, sources)
    negated = has_negation(headline)
    stated = [has_negation(s) for s in sources]
    # 근거에 없는 부정이 생겼거나, 근거가 모두 부정인데 부정이 사라진 경우
    if (negated and not any(stated)) or (not negated and all(stated)):
        return '긍정과 부정이 원문과 다름'
    source = ' '.join(sources)
    if reversed_direction(headline, source):
        return '늘고 줄기 같은 방향이 원문과 반대'
    if new_quantity(headline, source):
        return '원문에 없는 수량 표현'
    return None


# ---------- 빈칸 정답 ----------
_NOUNISH = {'NNG', 'NNP', 'NNB', 'NR', 'SN', 'SL', 'SH', 'XSN', 'XR', 'SW'}
_INSIDE = _NOUNISH | {'XPN', 'JKG', 'JC', 'SP', 'SS', 'SO', 'SSO', 'SSC', 'MM'}
_CONTENT = {'NNG', 'NNP', 'NR', 'SN', 'SL', 'SH', 'XR'}      # XR: "타당", "건전"처럼 -하다가 붙는 어근도 용어다
# 어느 문장에나 들어가서 빈칸으로 내면 답이 하나로 떠오르지 않는 말
_GENERIC = {
    '과정', '방법', '이유', '내용', '결과', '특징', '역할', '기능', '종류', '부분', '상태', '현상', '문제', '경우',
    '사실', '정도', '의미', '관계', '영향', '대상', '목적', '설명', '때문', '바탕', '기준',
    '아이디어', '동기', '목표', '직관', '관찰', '해결', '한계', '요약', '개요', '배경', '정의', '질문', '핵심'
}


_EN_GENERIC = set('example examples following different important called known given based often usually people way ways thing things '
                  'used using uses figure table chapter section slide item items part parts type types kind kinds case cases '
                  'idea ideas goal goals aim aims note notes point points problem problems issue issues solution solutions summary overview '
                  'background definition description detail details step steps answer answers question questions reason reasons result results '
                  'method methods approach conclusion motivation purpose insight observation'.split())


def check_answer_en(answer):
    """영어 정답: Kiwi는 영어의 품사를 모른다. 불용어, 어디에나 쓰는 말, -ly 꾸밈말, 한 글자는 빈칸으로 내지 않는다."""
    words = [w.lower().strip("-'") for w in _en_words(answer)]
    if not words or len(''.join(words)) < 3:
        return '정답이 명사가 아님'
    if all(w in _EN_STOP or w in _EN_GENERIC for w in words):
        return '어디에나 들어가는 말'
    if len(words) == 1 and words[0].endswith('ly') and len(words[0]) > 4:
        return '정답이 명사가 아님'
    if words[0] in _EN_STOP or words[-1] in _EN_STOP:
        return '정답이 낱말 중간에서 잘림'
    return None


def check_answer(sentence, start, answer):
    """문제의 정답으로 낼 수 없으면 이유를 돌려준다. (answer는 sentence의 start 위치에 있다)"""
    if is_english(sentence):
        return check_answer_en(answer)
    end = start + len(answer)
    inside = [t for t in nlp.tokens(sentence) if t.start < end and t.start + t.len > start and t.len > 0]
    tags = [t.tag.split('-')[0] for t in inside]
    if not inside:
        return '정답을 분석할 수 없음'
    if inside[0].form in ('이', '그', '저', '해당', '이러한', '그러한') and tags[0] in ('MM', 'NP', 'NNG'):
        return '앞의 말을 가리키는 정답'
    # "건전한 추론", "타당한 추론"처럼 용어에 -한이 붙어 꾸미는 말은 명사구로 본다 (어근/명사 + 하 + 관형어미 + 명사)
    shown = list(tags)
    for i in range(len(shown) - 3):
        if shown[i] in ('NNG', 'XR') and shown[i + 1:i + 3] == ['XSA', 'ETM']:
            shown[i:i + 3] = ['XR', 'XR', 'XR']
    tags = shown
    if tags[-1] not in _NOUNISH or any(tag not in _INSIDE for tag in tags):
        return '정답이 명사가 아님'
    if not any(tag in _CONTENT for tag in tags):
        return '정답이 명사가 아님'
    squashed = nlp.squash(answer)
    if squashed in _GENERIC or squashed in nlp.COMMON_WORDS:
        return '어디에나 들어가는 말'
    return None
