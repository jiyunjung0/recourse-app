"""
결과 확인: AI가 만든 것을 입력 원문과 대조한다.
 - 정답: 근거 문장에 글자 그대로, 낱말 처음부터, 한 번만 있고, 명사로 된 말이어야 한다. 아니면 버린다.
 - 정리 문장과 채점 항목: 숫자와 수량 단위, 긍정·부정, 늘고 주는 방향이 근거 문장들과 어긋나거나,
   근거에 없는 이름이나 다른 문장의 말이 있으면 AI의 문장 대신 **원문 문장**을 보여 준다. 근거 번호가 없으면 버린다.
 - 빈칸 문제 문장은 AI가 쓴 글이 아니라 원문 문장으로 여기서 만든다.
자세한 규칙과 못 잡는 경우는 meaning.py, 얼마나 잡는지는 evalset.py.
"""
import ast
import math
import re

from . import meaning, nlp

# 자료 길이(글자)별 읽을거리와 문제의 최대 개수: (이 길이까지, 읽을거리, 문제)
# 조각 하나(약 4,500자)에서 처음에 만드는 문제 수: (이 길이까지, 읽을거리 최대 개수, 문제 최대 개수)
# 복습 한 회차가 10문제 안팎이라 처음에는 앞 회차에 쓸 만큼만 만들고, 모자라면 뒤 회차를 시작할 때 새 문제를 만든다 (API 호출을 아낀다)
SIZES = [(4000, 8, 12), (8000, 10, 15), (10 ** 9, 12, 15)]
MAX_HEADLINE_LENGTH = 70
MAX_ANSWER_LENGTH = 30
MIN_HEADLINES = 3       # AI 결과가 이보다 적게 남으면 Kiwi 결과로 채운다 (자료가 짧으면 그 길이까지)
MIN_QUIZ = 0            # AI가 낸 문제가 적어도 규칙 방식 빈칸으로 채우지 않는다 (맥락 없는 빈칸은 복습이 되지 않는다)
QUIZ_PER_SENTENCE = 2   # 한 문장에서 낼 빈칸 수. 한 문장만 여러 번 묻지 않게
# 복습 정리와 서술형의 최대 개수: (이 길이까지, 정리 묶음, 서술형)
REVIEW_SIZES = [(600, 3, 2), (4000, 5, 4), (10 ** 9, 8, 5)]
MIN_POINTS = 3          # 정리 문장이 이보다 적으면 원문 문장 읽을거리를 대신 보여 준다
MAX_POINTS = 5          # 묶음 하나의 문장 수
MIN_ITEMS, MAX_ITEMS = 2, 6     # 서술형 하나의 채점 항목 수
MAX_REFS = 4
MAX_POINT_LENGTH = 130
MAX_ANSWER_LENGTH, MAX_ANSWER_REFS = 300, 6     # 서술형 모범 답안 한 문단
MAX_TITLE_LENGTH = 40
MAX_TITLE_LENGTH_EN = 60      # 영어 질문형 제목("What is usability evaluation and its types?" 42자)이 40자 한도에 걸려 첫 이름표로 바뀌던 것을 막는다
MAX_QUESTION_LENGTH = 160
ESSAY_TYPES = ('explain', 'compare', 'argument', 'process')
# O/X 판단 문제의 최대 개수: (이 길이까지, 개수)
JUDGE_SIZES = [(600, 2), (4000, 4), (10 ** 9, 5)]
MAX_STATEMENT_LENGTH = 130
MIN_SIMILAR, MAX_SIMILAR = 0.5, 0.97     # 틀린 진술은 원문과 꽤 비슷하되 같지는 않아야 한다 (한 곳만 바꾼 것)
# 틀린 진술이 원문과 어긋난다고 코드가 확인할 수 있는 이유들 (meaning.py의 확인 규칙이 찾아낸 것)
DISTORTIONS = ('원문에 없는 숫자', '원문에 없는 수량 표현', '긍정과 부정이 원문과 다름', '늘고 줄기 같은 방향이 원문과 반대',
               '다른 문장의 낱말을 섞음', '원문 낱말에 뜻을 바꾸는 접두사가 붙음')
NOTE_KINDS = ('list', 'compare', 'cause', 'steps')
MAX_LABEL_LENGTH = 24
MAX_SUMMARY_LENGTH = 100
MAX_SUMMARY_LENGTH_EN = 150
COPY_LIMIT = 0.7        # 원문 문장과 이만큼 같으면 옮겨 적은 것으로 센다 (글자 두 개씩 묶어 비교한 값)

_BULLET = re.compile(r'^[\s\-*•·▪▫■□●○◦◆◇▶▷►✓✔※➢➔➤➜‒–—−]+')
_PAGE_MARK = re.compile(r'^\[(\d{1,4})쪽\]$')      # PDF에서 불러온 글의 쪽 구분 (public/pdf-import.js)
_LIST_NUMBER = re.compile(r'^\d{1,2}[.)]\s+')
_NUMBER = re.compile(r'\d+(?:,\d{3})*(?:\.\d+)?')
_WORD_CHAR = re.compile(r'[0-9A-Za-z가-힣]')


# 문제로 내지 않을 줄: 수식과 깨진 기호, 머리말·꼬리말(교수 이름, 학교, 학기, 이메일, 강의 번호 등).
# 웹앱(public/headlines.js의 isNoise)과 같은 규칙이다.
_MATH = re.compile('[\u2200-\u22ff\u2a00-\u2aff\u27c0-\u27ef\u2980-\u29ff\u2070-\u209f\u0300-\u036f\ue000-\uf8ff\U0001d400-\U0001d7ff]')
_STRONG_META = re.compile(r'@|https?://|www\.|©|all rights reserved|저작권|무단\s*전재', re.I)
_FRAGMENT_META = re.compile('|'.join([
    r'^\s*(prof(essor)?|dr|mr|ms|mrs|instructor|lecturer|ta|teaching\s+assistant|presenter|speaker|presented\s+by|author|by)\b[\s.:,]',
    r'^\s*(교수|강사|조교|담당|발표자|작성자|지도\s*교수)(\s|:|：|님)',
    r'\b(department|school|college|faculty|institute)\s+of\b', r'\buniversity\b', r'\bcollege\b', '대학교', '학과', '대학원',
    r'^\s*(lecture|chapter|week|session|unit|slide|page|part)\s*\d+\s*[:.]?\s*$',
    r'^\s*(spring|fall|winter|summer)\s*,?\s*20\d\d', r'20\d\d\s*(학년도|년)?\s*[12]\s*학기',
    r'\bthank\s+you\b', r'^\s*questions?\s*\??\s*$',
    r'^\s*(agenda|outline|references?|contents|table\s+of\s+contents|summary)\s*$', r'^\s*(목차|참고\s*문헌|질문|감사합니다)\s*$',
]), re.I)
_SLIDE_WORD = re.compile(r'^\s*(questions?\s*\??|thank\s+you\s*[!.]?|agenda|outline|references?|contents|summary|목차|참고\s*문헌|질문|감사합니다)\s*$', re.I)
# 슬라이드 아래의 참고문헌 줄: "70 [1] Wettig et al., ... ICML 2024", "[1] Shazeer et al., ... arXiv:17.01" (웹앱 headlines.js의 REFERENCE와 같은 규칙)
_REFERENCE = re.compile(r"(?:^|\s)\d{1,3}\s+\[\d{1,2}\]\s+[A-Z][\w.'-]+(?:\s+et\s+al\.?|,|\s+and\s)|\[\d{1,2}\]\s+[A-Z][\w.'-]+\s+et\s+al\b|^\s*\[\d{1,2}\]\s+[A-Z][\w.'-]+,|\barXiv\s*:?\s*\d{2}\.\d{2}")
_COURSE_CODE = re.compile(r'\b[A-Z]{2,5}[\s-]?\d{3,4}\b')
_WORD = re.compile(r'[가-힣]{2,}|[A-Za-z]{3,}')


def is_metadata(line):
    """교수·학교·학기·이메일·강의 번호 같은 머리말과 꼬리말. 문장처럼 끝나는 긴 줄은 확실한 표시가 있을 때만 뺀다."""
    s = line.strip()
    if _STRONG_META.search(s) or _SLIDE_WORD.search(s) or _REFERENCE.search(s):
        return True
    if len(s) > 60 or re.search(r'[.!?。]$|다$|요$', s):
        return False
    return bool(_FRAGMENT_META.search(s) or _COURSE_CODE.search(s))


def looks_like_formula(line):
    """수식, 깨진 기호, 코드, 숫자만 있는 줄"""
    s = line.strip()
    if _MATH.search(s):
        return True
    compact = re.sub(r'\s', '', s)
    if len(compact) < 3:
        return False
    words = len(_WORD.findall(s))
    hangul = len(re.findall(r'[가-힣]', s))
    symbols = sum(ch in '=+*/^_<>|\\~∑' for ch in s)
    if '=' in s and len(s) <= 90 and hangul <= 6 and words <= 4 and re.search(r'[A-Za-z0-9]', _LIST_NUMBER.sub('', s)):      # "1) 행정 재산(=공물)"처럼 한글 낱말을 풀이하는 등호는 식이 아니다
        return True
    tokens = s.split()
    if len(tokens) >= 4 and sum(len(t) == 1 for t in tokens) / len(tokens) >= 0.6:
        return True
    if words == 0 and len(compact) >= 6:
        return True
    return symbols / len(compact) >= 0.2 and words <= 3


def is_noise(line):
    return is_metadata(line) or looks_like_formula(line)


_MATH_SIGNAL = re.compile(r'\d\s*[=+*^<>]\s*[\dA-Za-z(]|[A-Za-z)\]]\s*[=<>≈]\s*[-+(\d]|[A-Za-z)]\s*[+*^]\s*[\dA-Za-z(]')      # 슬래시는 주소와 날짜에도 있어 뺀다


def has_math_signal(line):
    """식 줄로 센 줄이 실제 수식인가. 주소 조각(\"usp=sharing\")이나 숫자 나열(\"1, 1, 2, 3, 5\")은 수식이 아니다."""
    return bool(_MATH.search(line) or _MATH_SIGNAL.search(line))


# 문제로 낼 수 없는 문장 조각: 수식 줄이 빠지면서 문장이 둘로 쪼개지거나 절반만 남는다.
#   예) "A function f is a threshold function / for some weights wi's and / (식) / threshold t"
_TERMINATED = re.compile(r'[.!?。]["\'”’)\]]*$|(?:다|요)$')
_LEADS_TO_FORMULA = re.compile(r'다음과 같|아래와 같|다음\s*(?:의\s*)?식|as follows|the following|given by|defined as', re.I)
_CONT_START = re.compile(r'^(?:for|and|or|where|which|whose|with|but|of|to|by|as|than|such|because)\b')
_DANGLING_END = re.compile(r'\b(?:and|or|the|of|to|a|an|with|for|by|in|that|which|is|are|as|than)$', re.I)
# 정의 없이 쓰인 수식 기호(wi's, pi's, w_i, x₂). 앞뒤 식이나 그림을 봐야 뜻이 통해서 혼자 읽히는 문제가 되지 못한다
_LOOSE_SYMBOL = re.compile('\\b[A-Za-z]i[\u2019\']s\\b|\\b[A-Za-z]_\\{?[A-Za-z0-9]|[A-Za-z][\u2080-\u209c]')


def has_loose_symbol(text):
    return bool(_LOOSE_SYMBOL.search(str(text)))


# 한국어 문장은 조사나 어미로 시작하지 않는다. 이 말로 시작하는 줄은 쪽이나 줄이 바뀌며 앞 문장에서 떨어져 나온 뒷부분이다 (뒤에 띄어쓰기가 있어야 한다. "에너지는"은 해당하지 않는다)
_KO_CONT_START = re.compile(r'(?:에도|에서도|에서는|에서|에는|에게는|에게|으로는|으로서|으로써|으로|로서|로써|로는|와의|과의|하여|하고|이며|이고|하며|라고|라는|이라는|으며|며)\s')


def is_broken(part, after_formula, before_formula, is_title=False):
    """
    문장 조각인가. 소제목처럼 짧은 줄은 조각으로 보지 않는다.
      - 영어 소문자로 시작하며 식 줄 바로 뒤에 나오거나 for·and·where 같은 이음말로 시작: 앞 문장의 뒷부분
      - 영어로 and·of·the 같은 말에서 끝남: 앞부분만 남음
      - 식 바로 앞에서 "다음과 같이"로 식을 이끄는 줄: 식이 빠져 뜻이 없다
      - 마침표 없이 끝나는 5낱말(한글 12자) 이상의 줄 바로 뒤에 식 줄이 나옴: "다음과 같다"로 식을 이끄는 말인데 식이 빠짐
    """
    english = bool(re.match(r'[A-Za-z]', part))
    terminated = bool(_TERMINATED.search(part))
    if english and part[0].islower() and (after_formula or _CONT_START.match(part)):
        return True
    if not english and _KO_CONT_START.match(part) and (not is_title or len(part) >= 20):      # 쪽의 첫 줄이어도 긴 줄은 제목이 아니라 앞 쪽에서 넘어온 문장 조각이다
        return True
    if english and not terminated and _DANGLING_END.search(part):
        return True
    if before_formula and _LEADS_TO_FORMULA.search(part):
        return True
    if before_formula and not terminated and not is_title and (len(part.split()) >= 5 or len(re.findall('[가-힣]', part)) >= 12):
        return True
    return False


def _strip_broken(text):
    """글꼴이 없어 깨진 글자(□, �)를 지운다. 줄 앞의 □는 글머리 기호라서 이 함수가 오기 전에 이미 걷혔다."""
    return re.sub(r'(\S)\s+□+(?=\s|$)', r'\1', re.sub('�+', '', text))


def _plain(text):
    return re.sub(r'[^0-9a-z가-힣]', '', text.lower())


def is_restated(part, previous):
    """
    앞에서 읽은 줄들을 다시 쓴 문장인가. 슬라이드의 "Idea: (위의 제목과 같은 말)"처럼 머리말을 붙여 되풀이한 줄이다.
    머리말(콜론 앞 24자 이내)을 떼고, 바로 앞 여섯 문장을 이어 붙인 글 안에 들어 있으면 되풀이로 본다.
    """
    body = _plain(re.sub(r'^[^:：]{1,24}[:：]\s*', '', part))
    return len(body) >= 12 and body in ''.join(_plain(p) for p in previous[-6:])


class SentenceList(list):
    """문장 목록. PDF의 쪽 구분이 있었으면 문장마다 몇 쪽인지(pages, 모르면 0)를 함께 가진다. formulas는 문장에서 뺀 식 줄의 수."""
    pages = None
    formulas = None


def _word_length(text):
    """한글 글자 수 ÷ 한글이 든 낱말 수. 평소 글은 3~4, 띄어쓰기가 빠진 글은 10 안팎이다."""
    words = [w for w in text.split() if re.search(r'[가-힣]', w)]
    return len(re.findall(r'[가-힣]', text)) / max(1, len(words))


# 수업 운영 안내(과제 일정, 마감, 공지, 성적 비율, 출석, 오피스 아워)는 학습 내용이 아니라서 문제로 만들면 안 된다
_ADMIN = re.compile(
    r'\b(?:assignment|homework|hw|project|report|exam|quiz|midterm|final)s?\s*#?\d*\s*(?:deadline|due|will be (?:released|announced|posted|given)|is due|submission)'
    r'|\b(?:deadline|due (?:date|on|by)|late (?:submission|days?|penalty)|submission (?:deadline|date)|submit (?:your|the|by|before|via|on)\b'
    r'|assignment\s*#?\d|homework\s*#?\d|final project|term project|course project|project (?:proposal|report|presentation|deadline|schedule)'
    r'|office hours?|syllabus|grading (?:policy|scheme|breakdown)|attendance|announcements?|piazza|teaching assistants?|class schedule|lecture schedule'
    r'|midterm (?:exam|date|schedule)|final exam|exam (?:date|schedule|will cover))\b'
    r'|과제\s*\d*\s*(?:제출|마감|공지|일정|안내|발표)|(?:제출|마감)\s*(?:기한|일|일정)|마감(?:일|기한)?\s*[:：]|(?<![가-힣])출석|(?<![가-힣])성적\s*(?:비율|평가|반영)'
    r'|중간고사\s*(?:일정|범위|날짜)|기말고사\s*(?:일정|범위|날짜)|시험\s*(?:일정|범위)|공지\s*사항|오피스\s*아워|강의\s*계획서|수업\s*(?:일정|운영)|프로젝트\s*(?:제안|일정|발표|제출)',
    re.I)


def is_admin(text):
    return bool(_ADMIN.search(text))


def respace(line, whole=False):
    """
    띄어쓰기가 거의 없는 한글 줄("논리실증주의의의미검증주의로부터…")은 형태소 분석기로 띄어 쓴다.
    PDF에서 글을 꺼낼 때 슬라이드의 띄어쓰기가 빠지는 경우가 있고, 그대로 두면 정리 문장과 문제가 읽기 어렵다.
    평소처럼 띄어 쓴 줄은 건드리지 않는다(분석기가 오히려 붙이는 곳이 있다). whole은 글 전체가 그런 경우라 기준을 낮춘다.
    """
    if len(re.findall(r'[가-힣]', line)) < (6 if whole else 10) or _word_length(line) < (6 if whole else 9):
        return line
    try:
        return nlp.kiwi().space(line)
    except Exception:
        return line


_HANGUL = re.compile(r'[가-힣]')


def mend_splits(line):
    """
    PDF에서 줄이 낱말 중간에서 바뀌면 "안타깝 게"처럼 한 낱말이 띄어져 나온다. 형태소 분석기가 붙여 쓰라고 한 곳 중에서,
    뒤 조각이 한두 글자이고 "하다" 꼴이 아닌 곳만 붙인다(제대로 띄어 쓴 글은 건드리지 않는다). 띄어 쓰기를 더하지는 않는다.
    """
    if ' ' not in line or len(_HANGUL.findall(line)) < 8:
        return line
    try:
        fixed = nlp.kiwi().space(line)
    except Exception:
        return line
    after, index = set(), 0
    for ch in fixed:
        if ch == ' ':
            after.add(index - 1)
        else:
            index += 1
    out, index = [], 0
    for k, ch in enumerate(line):
        if ch != ' ':
            out.append(ch)
            index += 1
            continue
        right = re.match(r'[가-힣]*', line[k + 1:]).group(0)
        if index - 1 not in after and k > 0 and _HANGUL.match(line[k - 1]) and 1 <= len(right) <= 2 and right[0] not in '하한할해':
            continue
        out.append(ch)
    return _join_by_score(''.join(out))


_SHORT_AFTER_SPACE = re.compile(r'(?<=[가-힣]) (?=[가-힣]{1,2}(?![가-힣]))')


def _join_by_score(line):
    """
    위 규칙이 놓친 곳("있다 는", "때마 다")은 형태소 분석 점수로 정한다. 그 띄어쓰기를 지웠을 때 점수가 크게(8 넘게) 오르는 곳만 붙인다.
    제대로 띄어 쓴 곳("할 수", "것 같다")은 점수가 거의 변하지 않아 그대로 남는다.
    """
    try:
        kiwi = nlp.kiwi()
        score = lambda text: kiwi.analyze(text, top_n=1)[0][1]
        spots = [m.start() for m in _SHORT_AFTER_SPACE.finditer(line)][:12]
        base = score(line)
        removed = 0
        for at in spots:
            at -= removed
            trial = line[:at] + line[at + 1:]
            gain = score(trial) - base
            if gain >= 8:
                line, base, removed = trial, score(trial), removed + 1
        return line
    except Exception:
        return line


# PDF에서 줄이 길어서 바뀐 한국어 문장은 줄 끝에서 끊긴 채 나온다("…행동 성향이" / "라고 주장하는 입장."). 끊긴 줄은 문제로 낼 수 없는 조각이 되므로 다시 잇는다.
# 앞 줄이 조사나 이음 어미로 끝나면(문장이 거기서 끝날 수 없다) 잇고, 뒷줄이 조사나 어미로 시작하면 한 낱말이 잘린 것이라 띄어쓰기 없이 붙인다.
# 제목처럼 명사로 끝나는 짧은 줄, 마침표나 "~다"로 끝난 줄, 글머리 기호나 영어로 시작하는 줄은 건드리지 않는다.
_OPEN_END = {'JKS', 'JKC', 'JKG', 'JKO', 'JKB', 'JKV', 'JKQ', 'JX', 'JC', 'EC', 'ETM'}
_BOUND_START = _OPEN_END | {'EF', 'EP', 'ETN', 'XSN', 'XSV', 'XSA'}
_STOP_END = re.compile(r'[.!?。:：;…]["\'”’)\]]*$')
MAX_WRAPPED = 400


def _hangul_share(text):
    letters = re.findall(r'[A-Za-z가-힣]', text)
    return len(_HANGUL.findall(text)) / len(letters) if letters else 0.0


def _tag(token):
    return token.tag.split('-')[0]


def _cuts_a_word(a, b):
    """앞 줄 끝의 글자와 뒷줄 첫 글자가 한 낱말이 잘린 것인가("관찰가"+"능한", "공무"+"원"). 붙였을 때 형태소 분석 점수가 8 넘게 오르는 곳만 센다."""
    left, right = re.search(r'[가-힣]+$', a), re.match(r'[가-힣]+', b)
    if not left or not right:
        return False
    try:
        kiwi = nlp.kiwi()
        score = lambda text: kiwi.analyze(text, top_n=1)[0][1]
        return score(left.group(0) + right.group(0)) - score(left.group(0) + ' ' + right.group(0)) >= 8
    except Exception:
        return False


def wrap_width(lines):
    """
    PDF에서 읽은 글의 줄바꿈 폭(글자 수). 마침표 없이 끝난 한국어 줄 중 30% 넘게 같은 길이 구간에 몰려 있고 그보다 긴 줄이 거의 없을 때만 폭이 있다고 본다.
    그냥 붙여 넣은 글은 줄 길이가 고르지 않아 폭이 없고, 그러면 아래의 길이 규칙은 쓰지 않는다. 없으면 0.
    """
    sizes = []
    for line in lines:
        text = line.strip()
        if text and not _PAGE_MARK.match(text) and _hangul_share(text) >= 0.6 and not _STOP_END.search(text) and not _TERMINATED.search(text):
            sizes.append(len(text))
    if len(sizes) < 20:
        return 0
    bins = {}
    for size in sizes:
        bins[size // 5 * 5] = bins.get(size // 5 * 5, 0) + 1
    peak = max((b for b in bins if b >= 30), key=lambda b: bins[b] + bins.get(b + 5, 0), default=None)
    if peak is None:
        return 0
    near = bins[peak] + bins.get(peak + 5, 0)
    longer = sum(count for b, count in bins.items() if b >= peak + 10)
    return peak if near / len(sizes) >= 0.3 and longer / len(sizes) <= 0.1 else 0


def _wrap_kind(first, second, width=0):
    """두 줄이 한 문장이 줄바꿈으로 나뉜 것이면 'gap'(띄어 쓴다) 또는 'cut'(낱말이 잘려 붙여 쓴다), 아니면 None."""
    a, b = first.strip(), second.strip()
    if not 10 <= len(a) or len(a) + len(b) > MAX_WRAPPED or not _HANGUL.match(b[:1]):
        return None
    if _PAGE_MARK.match(a) or _PAGE_MARK.match(b) or _BULLET_LINE.match(b) or _hangul_share(a) < 0.6:
        return None
    if _STOP_END.search(a) or _TERMINATED.search(a):
        return None
    tail, head = nlp.tokens(a), nlp.tokens(b)
    if _cuts_a_word(a, b) or (head and _tag(head[0]) in _BOUND_START):
        return 'cut'
    if tail and _tag(tail[-1]) in _OPEN_END:
        return 'gap'
    return 'gap' if width and len(a) >= width else None      # 줄바꿈 폭까지 찬 줄은 다음 줄로 이어진 것이다. 잘린 낱말은 뒤의 mend_splits가 붙인다


def join_wrapped(lines):
    """줄 목록에서 줄바꿈으로 끊긴 한국어 문장을 이어 붙인다."""
    out, width = [], wrap_width(lines)
    for line in lines:
        kind = _wrap_kind(out[-1], line, width) if out and line.strip() else None
        if kind:
            out[-1] = out[-1].rstrip() + ('' if kind == 'cut' else ' ') + line.strip()
        else:
            out.append(line)
    return out


# 글자 사이를 벌려 쓴 한글 소제목("(a) 주 관 설", "2. 당 사 자")은 식 줄로 오인되어 버려지므로 붙인다. 소제목만 건드린다:
# 번호 머리를 뗀 나머지에서 한글이 든 낱말이 모두 한 글자이고 둘 이상일 때만이다. 보통 글의 "이 때", "그 후"는 해당하지 않는다.
_ENUM_HEAD = re.compile(r'^\s*[(（\[]?\s*(?:\d{1,2}|[a-zA-Z]|[가-하]|[ivxIVX]{1,4})\s*[)）\].]\s*')
_SECTION_NO = re.compile(r'제\s*(\d{1,2})\s*(절|장|편|관|조|항)')


def join_spaced(line):
    line = _SECTION_NO.sub(r'제\1\2', line)
    head = _ENUM_HEAD.match(line)
    cut = head.end() if head else 0
    tokens = line[cut:].split()
    syllables = [t for t in tokens if _HANGUL.search(t)]
    if len(tokens) > 8 or len(syllables) < 2 or any(len(t) != 1 for t in syllables):
        return line
    words, run = [], ''
    for token in tokens:
        if _HANGUL.search(token):
            run += token
        else:
            if run:
                words.append(run)
                run = ''
            words.append(token)
    if run:
        words.append(run)
    return line[:cut] + ' '.join(words)


# 슬라이드 본문의 인용 번호("LLM performance[1,2]", "Self-RAG[1]"). 문제와 정리에 그대로 옮겨지면 읽기 어렵다
# 강의 슬라이드에 자주 보이는, 뜻이 하나로 정해지는 영어 실수만 고친다 (문제 문장에 오타가 그대로 나오지 않게)
_SLIPS = [(re.compile(r'\b([Ss])traight forward(ly)?\b'), r'\1traightforward\2'),
          (re.compile(r'\b(be|been|being) (even |more |much )?worsen\b'), r'\1 \2worse'),
          (re.compile(r'\bmore better\b'), 'better')]


def fix_slips(line):
    for pattern, repl in _SLIPS:
        line = pattern.sub(repl, line)
    return line


_CITATION = re.compile(r'(?<=[A-Za-z0-9)])\[\d{1,3}(?:\s*[,–-]\s*\d{1,3})*\]')
# "Step 4. Model fine-tuning"이 마침표에서 둘로 쪼개지지 않게 한다
_STEP_DOT = re.compile(r'\b((?:Step|Phase|Stage|Ablation)\s*#?\d{1,2})\.\s+', re.I)
# 앞의 Q./A./Remark. 표시도 마침표에서 쪼개지면 "Motivation." 같은 낱말 하나가 남는다
_LEAD_LABEL = re.compile(r'^(\s*(?:[•·▪‒–—−-]\s*)?)(Q|A|Remark|Motivation|Note|Idea)\.\s+')
_BULLET_LINE = re.compile(r'^\s*(?:[•·▪▫■□●○◦◆◇▶▷►✓✔※➢➔➤➜‒–—−]|\d{1,2}[.)]\s)')


def _trailing_title(lines):
    """쪽의 줄에서 (마지막 글머리표 항목 뒤에 붙은 제목의 위치, 제목 뒤에 남은 짧은 줄의 위치들). 없으면 (None, [])."""
    last = max((i for i, line in enumerate(lines) if _BULLET_LINE.match(line)), default=None)
    if last is None:
        return None, []
    k = last + 1
    while k < len(lines) and re.match(r'\s*[a-z(]', lines[k]):      # 앞 항목에 이어지는 줄("or (2) Top-K …")
        k += 1
    if k >= len(lines):
        return None, []
    head = lines[k].strip()
    if len(head) > 60 or _TERMINATED.search(head) or not re.match(r'[A-Z0-9가-힣]', head):
        return None, []
    return k, [i for i in range(k + 1, len(lines)) if len(lines[i].strip()) <= 40 and not lines[i].strip().endswith('.')]


def reorder_slides(text):
    """
    PDF에서 꺼낸 슬라이드 글은 쪽의 제목이 글머리표 항목 뒤에 붙어 나오는 경우가 있다("…항목 / Motivation: Noisy-robust RAG").
    그러면 AI가 항목을 엉뚱한 제목과 묶으므로 제목을 쪽의 맨 앞으로 옮기고, 제목 뒤에 남은 짧은 줄(그림 속 글자 조각)은 뺀다.
    이런 쪽이 세 쪽 이상이고 같은 제목이 두 쪽 이상에 나올 때만 바꾼다(다른 자료는 그대로 둔다).
    """
    pages, current = [], None
    for line in str(text or '').split('\n'):
        if _PAGE_MARK.match(line.strip()):
            current = [line, []]
            pages.append(current)
        elif current is not None:
            current[1].append(line)
        else:
            pages.append([None, [line]])
    found = []
    for _, body in pages:
        lines = [l for l in body if l.strip()]
        found.append((_trailing_title(lines), lines))
    titles = [lines[k].strip() for (k, _), lines in found if k is not None]
    if len(titles) < 3 or len(set(titles)) == len(titles):
        return str(text or '')
    out = []
    for (mark, _), ((k, extra), lines) in zip(pages, found):
        if mark is not None:
            out.append(mark)
        if k is None:
            out += lines
            continue
        out.append(lines[k])
        out += [l for i, l in enumerate(lines) if i != k and i not in extra]
    return '\n'.join(out)


def split_sentences(text):
    """
    문장 나누기. 웹앱(public/headlines.js)의 sentences와 같은 규칙이다. 수식과 머리말·꼬리말 줄은 뺀다.
    "[3쪽]" 줄이 있으면 문장마다 쪽 번호를 .pages에 남긴다 (AI에게 슬라이드의 쪽 구분을 알려 주려는 것).
    """
    out, pages, page, title, seen = SentenceList(), [], 0, False, set()
    heads = set()      # 글자 사이를 벌려 쓴 소제목이었던 줄 (짧아도 남긴다)
    squeezed = _word_length(str(text or '')) >= 6      # 글 전체가 띄어쓰기가 빠진 PDF인가
    # 줄마다 종류를 먼저 정한다: 쪽 구분, 수식·머리말(뺄 줄), 글. 수식 줄 바로 앞뒤의 글은 문장 조각일 수 있다
    entries = []
    for line in join_wrapped(reorder_slides(text).split('\n')):
        if not line.strip():
            continue
        line = fix_slips(_STEP_DOT.sub(r'\1: ', _CITATION.sub('', mend_splits(respace(line, squeezed)))).replace('v.s. ', 'vs '))
        spaced = join_spaced(line)
        if spaced != line:
            heads.add(len(entries))
            line = spaced
        line = re.sub(r'\?\s+A\.\s+', '? A: ', _LEAD_LABEL.sub(r'\1\2: ', line))      # 강의의 "Q. …? A. …"는 질문과 답을 한 문장으로 둔다
        mark = _PAGE_MARK.match(line.strip())
        entries.append(('mark', int(mark.group(1))) if mark else (('noise' if is_noise(line) else 'text'), line))
    for k, (kind, line) in enumerate(entries):
        if kind == 'mark':
            page, title = line, True
            continue
        if kind == 'noise':
            continue
        after = k > 0 and entries[k - 1][0] == 'noise'
        # 다음 줄이 식이거나, 앞 문장에 이어지는 말(for, and, where…)로 시작하면 이 줄은 뒤가 잘린 문장이다
        before = k + 1 < len(entries) and (entries[k + 1][0] == 'noise' or (
            entries[k + 1][0] == 'text' and bool(_CONT_START.match(_BULLET.sub('', entries[k + 1][1]).strip()))))
        parts = re.sub(r'([.!?。])\s+(?!A: )', r'\1\n', line).split('\n')
        for n, part in enumerate(parts):
            part = _LIST_NUMBER.sub('', _BULLET.sub('', part))
            part = _strip_broken(re.sub(r'\s+', ' ', part).strip()).strip()
            # 쪽의 첫 줄은 슬라이드 제목이라 짧아도 남긴다 (AI가 항목을 제목과 함께 읽게 하려는 것)
            if (len(part) >= 8 or ((title or k in heads) and len(part) >= 3 and re.search(r'[A-Za-z가-힣]', part))) and not is_noise(part):
                if is_broken(part, after and n == 0, before and n == len(parts) - 1, title or k in heads) or is_restated(part, out) or is_admin(part):
                    continue
                # 슬라이드 애니메이션으로 앞 쪽의 항목이 다음 쪽에 되풀이된 줄은 한 번만 둔다 (여러 번 나오면 핵심처럼 보여 문제가 몰린다)
                if _plain(part) in seen:
                    continue
                seen.add(_plain(part))
                out.append(part)
                pages.append(page)
                title = False
    out.pages = pages if any(pages) else None
    out.formulas = sum(1 for kind, line in entries if kind == 'noise' and looks_like_formula(line) and has_math_signal(line))      # 문장에서 뺀 식 줄의 수
    return out


def judge_limit(sentences):
    length = sum(len(s) for s in sentences)
    return next(n for bound, n in JUDGE_SIZES if length <= bound)


def limits(sentences):
    """(읽을거리 최대 개수, 문제 최대 개수)"""
    length = sum(len(s) for s in sentences)
    return next((h, q) for bound, h, q in SIZES if length <= bound)


def spread_pick(sentences, count):
    """
    긴 자료에서 앞부분만 고르지 않게, 자료를 count 구간으로 나누고 구간마다 핵심 문장 하나를 고른다.
    핵심의 기준은 자료 전체에서 되풀이되는 명사를 많이 담은 정도다. 고른 문장은 원래 순서대로 돌려준다.
    """
    if len(sentences) <= count:
        return list(sentences)
    words = [{word for word, _, _ in nlp.noun_chunks(s)} for s in sentences]
    seen = {}
    for found in words:
        for word in found:
            seen[word] = seen.get(word, 0) + 1

    def score(i):
        repeated = sum(seen[w] - 1 for w in words[i])
        return (repeated + len(words[i]) * 0.5) / math.sqrt(len(words[i]) + 1)

    picked = []
    for part in range(count):
        start, end = part * len(sentences) // count, (part + 1) * len(sentences) // count
        picked.append(max(range(start, end), key=lambda i: (score(i), -i)))
    return [sentences[i] for i in picked]


def is_heading(sentence):
    """짧고 문장으로 끝나지 않는 줄은 소제목으로 본다."""
    return len(sentence) < 14 and not re.search(r'([.!?。]|다)$', sentence)


def numbers_in(text):
    """숫자를 통째로 뽑는다. "1,950"과 "1950"은 같고, "5"는 "1950" 속의 5와 다르다."""
    return [n.replace(',', '') for n in _NUMBER.findall(str(text))]


def _word_starts(sentence, answer):
    """정답이 낱말의 처음에서 시작하는 위치. 한글은 조사가 뒤에 붙으므로 뒤는 숫자·영문이 잘리는 경우만 막는다."""
    found = []
    i = sentence.find(answer)
    while i >= 0:
        before = sentence[i - 1] if i > 0 else ''
        rest = sentence[i + len(answer):]
        cut_number = answer[-1].isdigit() and re.match(r'\d|[.,]\d', rest)
        cut_english = re.search(r'[A-Za-z]$', answer) and re.match(r'[A-Za-z]', rest)
        if not (before and _WORD_CHAR.match(before)) and not cut_number and not cut_english:
            found.append(i)
        i = sentence.find(answer, i + 1)
    return found


def _source_of(sentences, number):
    if type(number) is int and 1 <= number <= len(sentences):
        return sentences[number - 1]
    return None


def review_limits(sentences):
    """(정리 묶음 최대 개수, 서술형 최대 개수)"""
    length = sum(len(s) for s in sentences)
    return next((n, e) for bound, n, e in REVIEW_SIZES if length <= bound)


def check_statement(text, sentences, refs, pool=(), lenient=False):
    """
    AI가 쓴 문장이 근거 문장들(refs, 1부터)과 어긋나 보이는가. (버리는 이유 또는 None, 원문에 없는 낱말)
    """
    sources = [sentences[i - 1] for i in refs]
    joined = ' '.join(sources)
    # 영어 원문을 한국어로 풀어 쓰면 숫자 말고는 확인할 수 없어서 원문으로 바꾼다 (반대도 같다)
    if meaning.is_english(joined) != meaning.is_english(text):
        return '원문과 다른 언어', []
    pooled = ' '.join(sentences[n - 1] for n in pool if 1 <= n <= len(sentences))
    known = set(numbers_in(joined + ' ' + pooled))
    if any(n not in known for n in numbers_in(text)):
        return '원문에 없는 숫자', []
    problem = meaning.check_meaning_of(text, sources)
    if problem:
        return problem, []
    # pool: 같은 묶음·같은 서술형이 근거로 든 다른 문장들. 그 안의 낱말을 섞어 쓴 것은 허용한다 (한 주제를 여러 문장으로 엮는 것이 정리와 서술형이다)
    return meaning.check_words(text, sentences, list(dict.fromkeys(list(refs) + [n for n in pool if 1 <= n <= len(sentences)])), lenient)


def check_headline(sentences, item):
    source = _source_of(sentences, item.get('sentence_no'))
    if not source:
        return None, '근거 문장 없음'
    headline = re.sub(r'\s+', ' ', str(item.get('headline') or '')).strip()
    if not headline:
        return None, '빈 읽을거리'
    if len(headline) > MAX_HEADLINE_LENGTH:
        return None, '읽을거리가 너무 김'
    problem, new_words = check_statement(headline, sentences, [item['sentence_no']])
    if problem:
        return None, problem
    return {'headline': headline, 'full': source, 'extra': new_words}, None


def _clean(value):
    return re.sub(r'\s+', ' ', value).strip() if isinstance(value, str) else ''


def _list(value):
    return value if isinstance(value, list) else []


def _bigrams(text):
    flat = re.sub(r'[\W_]+', '', nlp.squash(text))
    return {flat[i:i + 2] for i in range(len(flat) - 1)} or {flat}


def similarity(a, b):
    """두 글이 얼마나 같은지 0~1. 글자 두 개씩 묶어 겹치는 정도(Dice)로 잰다. 띄어쓰기와 기호는 무시한다."""
    x, y = _bigrams(a), _bigrams(b)
    return 2 * len(x & y) / (len(x) + len(y)) if x and y else 0.0


def copy_score(text, sources):
    """AI가 쓴 문장이 근거 원문 중 하나를 얼마나 그대로 옮겼는지"""
    return max((similarity(text, source) for source in sources), default=0.0)


def _label(value, document):
    """항목의 짧은 이름. 길거나 자료에 없는 이름이나 숫자가 있으면 비운다 (이름은 없어도 정리는 된다)."""
    label = _clean(value)
    if not label or len(label) > MAX_LABEL_LENGTH or _outside(label, document, titled=True):
        return ''
    return label


_STEP_HEAD = re.compile(r'^\s*(?:Step|Phase|Stage)\s*#?\d{1,2}\s*[:.)]\s*', re.I)
_ANSWER_ONLY = re.compile(r'^(?:None|Yes|No)\b\s*[,.:;]', re.I)


def bare_fragment(text, label=''):
    """
    혼자 읽어서는 뜻이 통하지 않는 조각인가. 예: "Inference", "Retrieved passage", "Step 5: Inference",
    앞 줄의 질문 없이 답만 남은 "None, as ..." , 낱말 하나뿐인 한국어 줄.
    이름표(label)가 있으면 화면에 "이름표: 항목"으로 함께 보여 뜻이 통하므로("Premise: Retrieved passage"),
    비었거나 이름표를 되풀이한 것만 조각으로 본다.
    """
    text = _STEP_HEAD.sub('', _clean(text))
    label = _clean(label)
    if label:
        return not text or nlp.squash(text).lower() == nlp.squash(label).lower()
    if not text or _ANSWER_ONLY.match(text):
        return True
    if meaning.is_english(text):
        return len(re.findall(r"[A-Za-z0-9][\w'\-]*", text)) <= 2
    return len(text.split()) <= 1 and len(text) < 6


def check_point(sentences, item, pool=(), max_refs=MAX_REFS, max_length=MAX_POINT_LENGTH):
    """
    정리 문장이나 채점 항목 하나. (결과 또는 None, 이유 또는 None)
    근거 번호가 없으면 버린다. 근거는 있는데 문장이 확인을 통과하지 못하면 원문 문장을 대신 쓴다(verbatim).
    원문 문장은 AI가 쓴 문장과 가장 가까운 한 줄만 쓴다(관계없는 두 줄을 이어 붙이지 않는다).
    AI 문장이든 대신 쓴 원문이든 혼자 뜻이 통하지 않는 조각이면 버린다.
    """
    if not isinstance(item, dict):
        return None, '형식이 잘못된 항목'
    refs = [n for n in dict.fromkeys(n for n in _list(item.get('refs')) if type(n) is int)
            if 1 <= n <= len(sentences)][:max_refs]
    if not refs:
        return None, '근거 문장 없음'
    text = _clean(item.get('text'))
    problem, new_words = '빈 문장', []
    if len(text) > max_length:
        problem = '문장이 너무 김'
    elif text:
        problem, new_words = check_statement(text, sentences, refs, pool, lenient=True)
    if problem:
        candidates = [sentences[i - 1] for i in refs[:2]]
        best = max(candidates, key=lambda s: similarity(text, s)) if text else candidates[0]
        if bare_fragment(best):
            return None, problem
        return {'text': best, 'sources': [best], 'extra': [], 'verbatim': True}, problem
    if bare_fragment(text, _clean(item.get('label'))):
        return None, '혼자 뜻이 통하지 않는 조각'
    sources = [sentences[i - 1] for i in refs]
    point = {'text': text, 'sources': sources, 'extra': new_words}
    label = _label(item.get('label'), ' '.join(sentences))
    if label:
        point['label'] = label
    if copy_score(text, sources) >= COPY_LIMIT:
        point['copy'] = True
    return point, None


def _refs_of(*values):
    """항목들(딕셔너리 또는 목록)이 든 근거 문장 번호 모두."""
    out = []
    for value in values:
        for item in (_list(value) if not isinstance(value, dict) else [value]):
            if isinstance(item, dict):
                out.extend(n for n in _list(item.get('refs')) if type(n) is int)
    return list(dict.fromkeys(out))


def _points(sentences, values, limit, rejected, pool=()):
    out, seen = [], set()
    for value in _list(values):
        point, reason = check_point(sentences, value, pool)
        if reason:
            rejected.append(reason)
        if point and point['text'] not in seen and len(out) < limit:
            seen.add(point['text'])
            out.append(point)
    return out


def _outside(text, document, titled=False):
    """제목이나 질문에 자료에 없는 숫자나 이름이 있는가."""
    if any(n not in set(numbers_in(document)) for n in numbers_in(text)):
        return '원문에 없는 숫자'
    if meaning.is_english(document):
        return meaning.outside_en(text, document, titled) if meaning.is_english(text) else None
    flat = nlp.squash(document)
    if any(tag in nlp.NAME_TAGS and nlp.squash(form) not in flat for form, tag in nlp.nouns(text)):
        return '원문에 없는 이름이나 용어'
    return None


def _summary(sentences, value, pool=(), why=None, more_refs=()):
    """
    묶음의 한 문장 결론. 확인을 통과하지 못하면 원문으로 바꾸지 않고 없앤다 (원문 복사는 결론이 아니다).
    결론은 묶음 전체를 말하므로, 묶음의 항목들이 근거로 든 문장(more_refs)에 있는 낱말도 쓸 수 있다.
    """
    if not isinstance(value, dict):
        return None
    own = [n for n in _list(value.get('refs')) if type(n) is int]
    extra = [n for n in dict.fromkeys(more_refs) if type(n) is int and n not in own] if own else []      # 근거를 하나도 대지 않은 결론은 그대로 버린다
    value = dict(value, refs=own[:MAX_REFS] + extra)
    # 영어는 같은 내용도 글자 수가 한국어보다 훨씬 많아(한 문장 20단어 ≈ 130자) 한도를 따로 둔다
    limit = MAX_SUMMARY_LENGTH_EN if meaning.is_english(_clean(value.get('text'))) else MAX_SUMMARY_LENGTH
    point, reason = check_point(sentences, value, pool, MAX_REFS + len(extra), max_length=max(limit, MAX_POINT_LENGTH))
    if reason or not point or len(point['text']) > limit:
        if why is not None:
            why.append(reason or '결론이 너무 김')
        return None
    point.pop('label', None)
    return point


def _kind(value, points):
    """묶음의 틀. 틀에 필요한 것이 모자라면 목록으로 돌린다."""
    kind = value if value in NOTE_KINDS else 'list'
    if kind == 'compare' and sum(bool(p.get('label')) for p in points) < 2:
        return 'list'
    if kind in ('cause', 'steps') and len(points) < 2:
        return 'list'
    if kind == 'steps' and not all(p.get('label') for p in points):
        return 'list'
    return kind


def _compare_title(points):
    """비교 묶음의 제목: 이름표를 "A · B · C"로 잇는다(길이 안에서 최대 4개). 둘 이상 들어가지 않으면 빈 문자열. 상위 개념이 첫 이름표인 묶음도 있어 "vs"처럼 대립으로 읽히는 말은 쓰지 않는다."""
    names = []
    for point in points:
        label = point.get('label')
        if label and label not in names and len(' · '.join(names + [label])) <= MAX_TITLE_LENGTH and len(names) < 4:
            names.append(label)
    return ' · '.join(names) if len(names) >= 2 else ''


def check_notes(sentences, value, limit):
    document = ' '.join(sentences)
    out, rejected, used = [], [], set()
    for block in _list(value):
        if not isinstance(block, dict):
            rejected.append('형식이 잘못된 항목')
            continue
        pool = _refs_of(block.get('points'), block.get('summary'))
        points = [p for p in _points(sentences, block.get('points'), MAX_POINTS, rejected, pool) if p['text'] not in used]
        if not points or len(out) >= limit:
            continue
        used.update(p['text'] for p in points)
        title = _clean(block.get('title'))
        if len(title) > (MAX_TITLE_LENGTH_EN if meaning.is_english(title) else MAX_TITLE_LENGTH) or _outside(title, document, titled=True):
            title = ''
        kind = _kind(block.get('kind'), points)
        # 제목이 걸러져 비면 이름표(자료의 용어로 확인된 것)로 제목을 만든다. 비교 묶음은 첫 이름표 하나만 쓰면 한 가지만 다루는 것처럼 보이므로 비교 대상을 함께 쓴다
        if not title and kind == 'compare':
            title = _compare_title(points)
        if not title and points and points[0].get('label') and block.get('kind') != 'steps':
            title = points[0]['label']
        item = {'title': title, 'kind': kind, 'points': points}
        summary = _summary(sentences, block.get('summary'), pool, more_refs=[n for p in _list(block.get('points')) if isinstance(p, dict) for n in _list(p.get('refs'))])
        if summary:
            item['summary'] = summary
        out.append(item)
    return out, rejected


# 정의 한 문장으로 답이 끝나는 질문은 서술형이 아니다 (이유, 조건, 비교를 묻는 말이 함께 있으면 통과)
_SHALLOW_Q = re.compile(r'무엇(?:인가|입니까|이라고)|정의하(?:라|시오)|란 무엇|뜻은 무엇|what is|what are|define\b', re.I)
_DEEP_Q = re.compile(r'왜|이유|어떻게|어떤 차이|차이|비교|구분|조건|경우|때문|한계|문제가|과정|순서|관계|영향|달라|바뀌|why|how|compare|differ|distinguish|if |what happens|limit|relationship|effect', re.I)


def check_answer(sentences, value, pool=(), why=None):
    """
    서술형 모범 답안 한 문단. 근거 문장과 어긋나면 원문으로 바꾸지 않고 없앤다(없어도 채점 항목은 남는다).
    돌려주는 값: {'text', 'sources'} 또는 None. why(목록)를 주면 버린 이유를 거기에 더한다.
    """
    def drop(reason):
        if why is not None:
            why.append(reason)
        return None

    if not isinstance(value, dict):
        return drop('형식이 잘못된 답안')
    refs = [n for n in dict.fromkeys(n for n in _list(value.get('refs')) if type(n) is int)
            if 1 <= n <= len(sentences)][:MAX_ANSWER_REFS]
    text = _clean(value.get('text')).lstrip(':：;,. ').strip()      # 모델이 답 앞에 붙이는 ":" 같은 기호
    if not refs:
        return drop('근거 문장 없음')
    if not 20 <= len(text) <= MAX_ANSWER_LENGTH:
        return drop('답안 길이가 맞지 않음')
    problem, _words = check_statement(text, sentences, refs, pool, lenient=True)
    if problem:
        return drop(problem)
    return {'text': text, 'sources': [sentences[i - 1] for i in refs]}


RESTATED_ITEM = 0.8     # 원문으로 바뀐 항목이 다른 항목에 이만큼 들어 있으면 같은 내용을 두 번 묻는 것이다 (겹침 0.85 이상이 중복, 다른 내용은 0.65 이하)


def _contained(a, b):
    """짧은 쪽 글이 긴 쪽 글에 얼마나 들어 있는지 0~1 (글자 두 개씩 묶어 잰다)."""
    x, y = _bigrams(a), _bigrams(b)
    return len(x & y) / min(len(x), len(y)) if x and y else 0.0


def drop_restated_items(items):
    """
    AI가 쓴 채점 항목이 원문 확인에서 걸려 원문 문장으로 바뀌었는데 같은 내용의 AI 항목이 따로 있으면, 원문으로 바뀐 쪽을 뺀다.
    (둘이 남으면 같은 말이 두 번 나오고, 이어 붙인 모범 답안에도 되풀이된다.) 항목이 MIN_ITEMS 아래로 줄면 그대로 둔다.
    """
    kept = [item for item in items
            if not item.get('verbatim') or not any(_contained(item['text'], other['text']) >= RESTATED_ITEM
                                                   for other in items if other is not item and not other.get('verbatim'))]
    return kept if len(kept) >= MIN_ITEMS else items


def check_essays(sentences, value, limit):
    document = ' '.join(sentences)
    out, rejected, seen = [], [], set()
    for essay in _list(value):
        if not isinstance(essay, dict):
            rejected.append('형식이 잘못된 항목')
            continue
        question = _clean(essay.get('question'))
        if not 8 <= len(question) <= MAX_QUESTION_LENGTH:
            rejected.append('질문 길이가 맞지 않음')
            continue
        problem = _outside(question, document)
        if problem:
            rejected.append(problem)
            continue
        if _SHALLOW_Q.search(question) and not _DEEP_Q.search(question):
            rejected.append('정의만 묻는 질문')
            continue
        if nlp.squash(question) in seen:
            rejected.append('중복 항목')
            continue
        pool = _refs_of(essay.get('items'), essay.get('answer'))
        items = _points(sentences, essay.get('items'), MAX_ITEMS, rejected, pool)
        # 항목이 모두 원문으로 바뀌었으면 질문과 답이 맞는지 알 수 없어 내지 않는다
        if len(items) < MIN_ITEMS or all(i.get('verbatim') for i in items):
            rejected.append('채점 기준이 모자람')
            continue
        if len(out) < limit:
            seen.add(nlp.squash(question))
            kind = essay.get('type') if essay.get('type') in ESSAY_TYPES else 'explain'
            item = {'type': kind, 'question': question, 'items': items}
            answer = check_answer(sentences, essay.get('answer'), pool)
            if answer:
                item['answer'] = answer
            out.append(item)
    return out, rejected


def written_points(result):
    """AI가 쓴 문장 중 원문으로 바꾸지 않고 남은 수 (정리 문장, 채점 항목)."""
    notes = sum(not p.get('verbatim') for block in result.get('notes', []) for p in block['points'])
    items = sum(not p.get('verbatim') for essay in result.get('essays', []) for p in essay['items'])
    return notes, items


def check_judge(sentences, item, seen_sources):
    """
    O/X 문제 하나. (결과 또는 None, 버리는 이유 또는 None)
    맞는 진술(truth=true)은 정리 문장과 같은 확인을 통과해야 한다.
    틀린 진술(truth=false)은 근거 문장과 비슷하면서, 확인 규칙이 "원문과 어긋남"으로 찾아낸 것만 통과한다.
    그래서 AI가 틀리다고 한 진술이 실제로는 맞는 말인 경우를 코드로 걸러낸다. 정답 설명은 원문 문장이다.
    """
    refs = item.get('ref')
    source = _source_of(sentences, refs)
    statement = _clean(item.get('statement'))
    truth = item.get('truth')
    if not source or type(truth) is not bool:
        return None, '근거 문장이나 정답이 없음'
    if not 8 <= len(statement) <= MAX_STATEMENT_LENGTH:
        return None, '진술 길이가 맞지 않음'
    if has_loose_symbol(statement) or has_loose_symbol(source):
        return None, '정의 없이 쓰인 수식 기호가 있어 혼자서는 뜻이 통하지 않음'
    if refs in seen_sources:
        return None, '한 문장에서 둘 이상'
    problem, _words = check_statement(statement, sentences, [refs])
    if truth:
        if problem:
            return None, problem
        if copy_score(statement, [source]) >= COPY_LIMIT:
            return None, '원문을 그대로 옮긴 맞는 진술'
    else:
        if problem not in DISTORTIONS:
            return None, '틀린 진술이 원문과 어긋나는지 확인할 수 없음'
        if problem == '원문에 없는 숫자' and not numbers_in(source):
            return None, '원문에 없는 숫자를 더했을 뿐 바꾼 것이 아님'
        if not MIN_SIMILAR <= similarity(statement, source) <= MAX_SIMILAR:
            return None, '틀린 진술이 원문과 너무 다르거나 같음'
    seen_sources.add(refs)
    return {'text': statement, 'truth': truth, 'sentence': source}, None


def check_judges(sentences, value, limit):
    out, rejected, seen_sources, seen = [], [], set(), set()
    for item in _list(value):
        if not isinstance(item, dict):
            rejected.append('형식이 잘못된 항목')
            continue
        judge, reason = check_judge(sentences, item, seen_sources)
        if reason:
            rejected.append(reason)
        elif nlp.squash(judge['text']) in seen:
            rejected.append('중복 항목')
        elif len(out) < limit:
            seen.add(nlp.squash(judge['text']))
            out.append(judge)
    return _balanced(out, rejected), rejected


def _balanced(judges, rejected):
    '''맞는 진술이 틀린 진술보다 하나를 넘게 많으면 뒤의 맞는 진술을 뺀다. 전부 O면 찍기만 해도 만점이 된다.'''
    allowed = sum(not j['truth'] for j in judges) + 1
    kept, trues = [], 0
    for judge in judges:
        if judge['truth']:
            trues += 1
            if trues > allowed:
                rejected.append('맞는 진술이 너무 많아 균형을 맞춤')
                continue
        kept.append(judge)
    return kept


def _numbers_of(sentences, texts):
    """원문 문장(글)들의 번호(1부터)."""
    index = {}
    for i, sentence in enumerate(sentences):
        index.setdefault(sentence, i + 1)
    return [index[t] for t in dict.fromkeys(texts) if t in index]


def repair_wants(result, sentences, want_judges):
    """고쳐 쓰기로 채울 것: (더 필요한 O/X 수, 모범 답안이 없는 서술형 번호들, 요약이 없는 정리 번호들). 번호는 1부터."""
    judges = max(0, min(want_judges, judge_limit(sentences)) - len(result.get('judges', [])))
    answers = [n for n, e in enumerate(result.get('essays', []), 1) if 'answer' not in e]
    summaries = [n for n, b in enumerate(result.get('notes', []), 1) if 'summary' not in b]
    return judges, answers, summaries


def repair_result(result, sentences, raw):
    """
    고쳐 쓰기로 받은 답(raw)을 원문 확인(check_judges, check_answer, _summary)에 통과한 것만 결과에 합친다.
    O/X는 이미 쓴 근거 문장을 다시 쓰지 않는다. (결과, {'judges': 수, 'answers': 수, 'summaries': 수})
    """
    raw = raw if isinstance(raw, dict) else {}
    out, added = dict(result), {'judges': 0, 'answers': 0, 'summaries': 0}
    why = ['받은 답: O/X %d, 모범 답안 %d, 요약 %d' % (len(_list(raw.get('judges'))), len(_list(raw.get('answers'))), len(_list(raw.get('summaries'))))]
    judges = list(result.get('judges', []))
    used = {j['sentence'] for j in judges}
    fresh, rej_judges = check_judges(sentences, raw.get('judges'), judge_limit(sentences))
    why.extend(rej_judges)
    for judge in fresh:
        if len(judges) >= judge_limit(sentences):
            break
        if judge['sentence'] not in used:
            used.add(judge['sentence'])
            judges.append(dict(judge, by='repair'))
            added['judges'] += 1
    out['judges'] = _balanced(judges, [])
    essays = list(result.get('essays', []))
    for entry in _list(raw.get('answers')):
        if not isinstance(entry, dict) or type(entry.get('no')) is not int or not 1 <= entry['no'] <= len(essays):
            why.append('모범 답안 번호가 맞지 않음: %r' % (entry.get('no') if isinstance(entry, dict) else entry,))
            continue
        essay = essays[entry['no'] - 1]
        if 'answer' in essay:
            continue
        pool = _numbers_of(sentences, [s for item in essay['items'] for s in item['sources']])
        answer = check_answer(sentences, entry.get('answer'), pool, why)
        if answer:
            essays[entry['no'] - 1] = dict(essay, answer=answer)
            added['answers'] += 1
    out['essays'] = essays
    notes = list(result.get('notes', []))
    for entry in _list(raw.get('summaries')):
        if not isinstance(entry, dict) or type(entry.get('no')) is not int or not 1 <= entry['no'] <= len(notes):
            why.append('요약 번호가 맞지 않음: %r' % (entry.get('no') if isinstance(entry, dict) else entry,))
            continue
        block = notes[entry['no'] - 1]
        if 'summary' in block:
            continue
        pool = _numbers_of(sentences, [s for p in block['points'] for s in p['sources']])
        where = {sentence: i for i, sentence in reversed(list(enumerate(sentences, 1)))}
        summary = _summary(sentences, entry.get('summary'), pool, why, [where[s] for p in block['points'] for s in p['sources'] if s in where])
        if summary:
            notes[entry['no'] - 1] = dict(block, summary=summary)
            added['summaries'] += 1
    out['notes'] = notes
    if why and isinstance(out.get('rejected'), dict):
        out['rejected'] = dict(out['rejected'], repair=why)
    return out, added


def essay_stats(result):
    """서술형 채점 항목 중 원문 문장으로 바뀌었거나 원문을 거의 옮긴 것. (전체 수, 그런 항목 수)"""
    items = [i for essay in result.get('essays', []) for i in essay['items']]
    return len(items), sum(bool(i.get('verbatim') or i.get('copy')) for i in items)


def copy_stats(result):
    """복습 정리 문장 중 원문을 그대로 옮긴 것. (전체 수, 옮긴 수) 원문으로 바뀐 문장도 옮긴 것으로 센다."""
    total = copied = 0
    for block in result.get('notes', []):
        for p in block['points']:
            total += 1
            copied += bool(p.get('verbatim') or p.get('copy'))
    return total, copied


def covered_indexes(result, sentences):
    '''복습 자료(정리·서술형·O/X·빈칸·읽을거리)가 근거로 삼은 문장의 번호(0부터).'''
    index = {}
    for i, sentence in enumerate(sentences):
        index.setdefault(sentence, i)
    seen = set()

    def take(value):
        if value in index:
            seen.add(index[value])

    for block in result.get('notes', []):
        for source in (block.get('summary') or {}).get('sources', []):
            take(source)
        for point in block['points']:
            for source in point['sources']:
                take(source)
    for essay in result.get('essays', []):
        for item in essay['items']:
            for source in item['sources']:
                take(source)
    for key in ('quiz', 'judges'):
        for item in result.get(key, []):
            take(item['sentence'])
    for item in result.get('headlines', []):
        take(item['full'])
    return seen


def coverage(result, sentences):
    '''
    복습 자료가 원문의 어디까지 다루는가. 어느 범위가 빠지는지 보려는 측정이다.
    돌려주는 값: (다룬 문장 수, 전체 문장 수, 다룬 쪽 수, 전체 쪽 수). 쪽 구분이 없는 자료는 쪽 수가 0이다.
    '''
    seen = covered_indexes(result, sentences)
    pages = getattr(sentences, 'pages', None)
    if not pages:
        return len(seen), len(sentences), 0, 0
    every = {p for p in pages if p}
    return len(seen), len(sentences), len({pages[i] for i in seen if pages[i]}), len(every)


GAP_CHUNK = 10          # 쪽 구분이 없는 자료는 문장 10개를 한 범위로 본다
GAP_MIN_REGIONS = 3     # 빠진 범위가 이보다 적으면 다시 묻지 않는다
GAP_RATIO = 0.25        # 전체 범위의 이 비율 이상이 빠졌을 때만 다시 묻는다


def regions(sentences):
    '''자료를 쪽(없으면 문장 10개) 단위의 범위로 나눈다. 범위마다 문장 번호 목록.'''
    pages = getattr(sentences, 'pages', None)
    if pages:
        out = {}
        for i, page in enumerate(pages):
            out.setdefault(page or 0, []).append(i)
        return list(out.values())
    return [list(range(i, min(i + GAP_CHUNK, len(sentences)))) for i in range(0, len(sentences), GAP_CHUNK)]


def gaps(result, sentences):
    '''
    복습 자료가 한 문장도 다루지 않은 범위. 소제목뿐이거나 짧은 범위는 뺀다.
    (빠진 범위들의 문장 번호 목록, 전체 범위 수)
    '''
    seen = covered_indexes(result, sentences)
    every = regions(sentences)
    out = []
    for region in every:
        body = [i for i in region if not is_heading(sentences[i])]
        if (len(body) >= 2 or sum(len(sentences[i]) for i in body) >= 60) and not any(i in seen for i in region):
            out.append(region)
    return out, len(every)


def subset(sentences, indexes):
    '''고른 문장만 모은 문장 목록. 쪽 번호도 함께 가져간다.'''
    out = SentenceList(sentences[i] for i in indexes)
    pages = getattr(sentences, 'pages', None)
    out.pages = [pages[i] for i in indexes] if pages else None
    out.formulas = getattr(sentences, 'formulas', None)
    return out


_LIST_MARK = re.compile(r'\s*[①-⑳⑴-⒇❶-❿]\s*')


def _quiz_from(source, answer):
    if not answer:
        return None, '빈 정답'
    if len(answer) > MAX_ANSWER_LENGTH or len(answer) * 2 > len(source):
        return None, '정답이 너무 김'
    if '____' in source:
        return None, '원문에 빈칸 기호가 있음'
    if has_loose_symbol(source):
        return None, '정의 없이 쓰인 수식 기호가 있어 혼자서는 뜻이 통하지 않음'
    starts = _word_starts(source, answer)
    if not starts:
        return None, '정답이 근거 문장에 없음'
    if source.find(answer) != source.rfind(answer):
        return None, '정답이 문장에 두 번 이상 있어 노출됨'
    at = starts[0]
    problem = meaning.check_answer(source, at, answer)
    if problem:
        return None, problem
    lead = _LIST_MARK.match(source)      # 원문 줄머리의 ③ 같은 번호는 문제 글에서 뺀다 (sentence는 원문 그대로 둔다)
    cut = lead.end() if lead and lead.end() <= at else 0
    return {'text': source[cut:at] + '____' + source[at + len(answer):], 'answer': answer, 'sentence': source}, None


def check_quiz(sentences, item):
    source = _source_of(sentences, item.get('sentence_no'))
    if not source:
        return None, '근거 문장 없음'
    answer = str(item.get('answer') or '').strip()
    if answer:
        answer = nlp.strip_particles(answer.rstrip('.,;:!?'))
    return _quiz_from(source, answer)


def _run(items, check, key_of, limit):
    passed, rejected, seen = [], [], set()
    for item in items if isinstance(items, list) else []:
        value, reason = check(item) if isinstance(item, dict) else (None, '형식이 잘못된 항목')
        if not value:
            rejected.append(reason)
            continue
        key = key_of(item, value)
        if key in seen:
            rejected.append('중복 항목')
            continue
        seen.add(key)
        if len(passed) < limit:
            passed.append(value)
    return passed, rejected


def verify(sentences, generated):
    generated = generated if isinstance(generated, dict) else {}
    _, max_quiz = limits(sentences)
    max_notes, max_essays = review_limits(sentences)
    notes, rejected_n = check_notes(sentences, generated.get('notes'), max_notes)
    essays, rejected_e = check_essays(sentences, generated.get('essays'), max_essays)
    judges, rejected_j = check_judges(sentences, generated.get('judges'), judge_limit(sentences))
    per_sentence = {}

    def check(item):
        value, reason = check_quiz(sentences, item)
        if value and per_sentence.get(value['sentence'], 0) >= QUIZ_PER_SENTENCE:
            return None, '한 문장에서 낸 빈칸이 너무 많음'
        if value:
            per_sentence[value['sentence']] = per_sentence.get(value['sentence'], 0) + 1
        return value, reason

    # 서술형·O/X와 합쳐 단원 하나의 문제 수 상한을 넘지 않는다
    quiz, rejected_q = _run(generated.get('quizzes'), check,
                            lambda x, v: (x.get('sentence_no'), v['answer']), max(0, max_quiz - len(essays) - len(judges)))
    return {
        'headlines': [], 'notes': notes, 'essays': essays, 'judges': judges, 'quiz': quiz,
        'rejected': {'headlines': [], 'quiz': rejected_q, 'notes': rejected_n, 'essays': rejected_e, 'judges': rejected_j},
    }


def _too_common(word, sentences):
    """자료 문장의 3분의 1이 넘게 나오는 낱말은 주제어라서 빈칸으로 내도 답이 뻔하다."""
    count = sum(word in s for s in sentences)
    return count > 3 and count > len(sentences) * 0.35


def kiwi_course(sentences):
    """AI 없이 Kiwi만으로 만든다: 읽을거리는 원문 문장 그대로, 빈칸은 문장마다 대표 명사 하나."""
    body = [s for s in sentences if not is_heading(s)]
    max_headlines, max_quiz = limits(sentences)
    english = meaning.is_english(' '.join(sentences))
    headlines = [{'id': i, 'headline': s, 'full': s, 'extra': []}
                 for i, s in enumerate(spread_pick(body or sentences, max_headlines))]
    quiz = []
    used = {}
    # 영어는 Kiwi가 명사와 동사를 가르지 못해 "scrolled" 같은 동사가 정답이 된다. 비워 두면 앱이 영어 규칙으로 만든다
    for sentence in ([] if english else spread_pick(body, max_quiz)):
        candidates = []
        for word, _, _ in nlp.noun_chunks(sentence):
            item, _reason = _quiz_from(sentence, word)
            if item and not _too_common(word, sentences):
                candidates.append(item)
        if candidates:
            # 같은 낱말만 거듭 묻지 않도록, 덜 쓴 정답을 먼저 고른다 (같으면 점수 순서 유지)
            best = min(candidates, key=lambda c: used.get(c['answer'], 0))
            used[best['answer']] = used.get(best['answer'], 0) + 1
            quiz.append(best)
    return {'headlines': headlines, 'notes': [], 'essays': [], 'judges': [], 'quiz': quiz,
            'rejected': {'headlines': [], 'quiz': [], 'notes': [], 'essays': [], 'judges': []}}


# 틀린 진술을 코드로 만들 때 한 곳만 바꾸는 말들. 방향이나 정도를 뒤집는 것만 둔다
_FLIPS = [('작으면', '크면'), ('크면', '작으면'), ('작은', '큰'), ('큰', '작은'), ('작을수록', '클수록'), ('클수록', '작을수록'),
          ('높으면', '낮으면'), ('낮으면', '높으면'), ('높을수록', '낮을수록'), ('낮을수록', '높을수록'), ('높아', '낮아'), ('낮아', '높아'),
          ('빨라', '느려'), ('느려', '빨라'), ('증가', '감소'), ('감소', '증가'), ('늘어', '줄어'), ('줄어', '늘어'),
          ('줄이', '늘리'), ('늘리', '줄이'), ('줄인', '늘린'), ('늘린', '줄인'), ('줄여', '늘려'), ('늘려', '줄여'), ('줄고', '늘고'), ('늘고', '줄고'),
          ('줄어드', '늘어나'), ('늘어나', '줄어드'), ('줄어들', '늘어날'), ('늘어날', '줄어들'), ('줄어든', '늘어난'), ('늘어난', '줄어든'),
          ('양수', '음수'), ('음수', '양수')]


# 영어 문장용. meaning.py 의 영어 반대말 묶음(_EN_PAIRS)에 있는 쌍만 둬서, 바꾼 글을 확인 규칙이 어긋남으로 알아볼 수 있게 한다
_EN_FLIPS = [('increase', 'decrease'), ('increases', 'decreases'), ('increased', 'decreased'), ('increasing', 'decreasing'),
             ('decrease', 'increase'), ('decreases', 'increases'), ('decreased', 'increased'), ('decreasing', 'increasing'),
             ('higher', 'lower'), ('lower', 'higher'), ('faster', 'slower'), ('slower', 'faster'), ('larger', 'smaller'), ('smaller', 'larger'),
             ('stronger', 'weaker'), ('weaker', 'stronger'), ('maximum', 'minimum'), ('minimum', 'maximum'), ('maximize', 'minimize'), ('minimize', 'maximize'),
             ('before', 'after'), ('after', 'before'), ('high', 'low'), ('low', 'high'), ('fast', 'slow'), ('slow', 'fast'),
             ('large', 'small'), ('small', 'large'), ('strong', 'weak'), ('weak', 'strong'),
             ('internal', 'external'), ('external', 'internal'), ('static', 'dynamic'), ('dynamic', 'static'),
             ('supervised', 'unsupervised'), ('direct', 'indirect')]


def _flipped(sentence):
    """문장의 말 하나를 반대로 바꾼 글들 (바꿀 말이 없으면 빈 목록)"""
    out = []
    for before, after in _FLIPS:
        found = re.search('(?<![가-힣])' + before, sentence)
        if not found:
            continue
        rest = sentence[found.end():]
        if before in ('줄어', '늘어') and rest[:1] in tuple('드들든듦나날난남'):
            continue      # "줄어드는"의 앞부분만 바꾸면 "늘어드는"처럼 어색한 글이 된다 (위의 짝이 따로 있다)
        if '보다' in rest and before[-1] in '이리여려인린고':
            continue      # "잠을 줄이고 외우는 것보다 …"처럼 비교하는 문장은 한 곳만 뒤집으면 틀렸는지 알 수 없다
        out.append(sentence[:found.start()] + after + rest)
    if meaning.is_english(sentence) and not meaning._EN_NEGATION.search(sentence):
        # 반대로 바꿀 말이 하나뿐인 문장만 바꾼다 (둘 이상이면 어느 쪽이 뜻의 중심인지 알 수 없다). "high-level" 같은 붙임말은 건드리지 않는다
        found = [(m, after) for before, after in _EN_FLIPS for m in re.finditer(r'(?<![A-Za-z\-])' + before + r'(?![A-Za-z\-])', sentence, re.I)]
        if len(found) == 1:
            m, after = found[0]
            word = m.group(0)
            after = after.capitalize() if word[0].isupper() else after
            out.append(sentence[:m.start()] + after + sentence[m.end():])
    return out


# 양을 나타내는 숫자만 바꾼다 (뒤에 단위가 붙은 것). 목록 번호, 각주·인용 번호, 쪽 번호를 바꾸면 뜻 없는 문제가 된다
_UNIT = r'(?=\s?(?:%|배|개|번|회|가지|명|단계|차원|층|비트|바이트|분|초|시간|년간|일간|-?bits?\b|-?bytes?\b|x\b|×|times\b|steps\b|layers\b|dimensions\b|ms\b|[KMGT]B\b))'
_NUM_TOKEN = re.compile(r'(?<![A-Za-z_.\-/^\d\[(])(\d+(?:\.\d+)?)' + _UNIT)
_CLAUSE_VERB = re.compile(r'\b(?:is|are|was|were|has|have|had|can|could|will|would|must|should|may|does|do|means?|requires?|uses?|contains?|needs?|allows?|makes?|gives?|takes?|leads?|causes?|increases?|decreases?|reduces?|depends?|computes?|learns?|produces?|stores?|shows?|helps?|provides?|represents?|consists?|include[sd]?|enables?|prevents?|solves?|applies|applied|measures?)\b', re.I)


# 앞 문장이 있어야 뜻이 통하는 글머리 (접속어, 앞을 가리키는 말)
_NEEDS_CONTEXT = re.compile(r'(?:but|so|and|also|however|therefore|thus|hence|then|this|these|that|it|they|those|namely|moreover|furthermore|instead|otherwise|similarly)\b|(?:그러나|그래서|따라서|하지만|또한|그리고|그러므로|그런데|이는|이것|이러한|이런|그는|그것|그러한|이\s|그\s|해당)', re.I)


def claim_like(sentence):
    """O/X의 진술로 쓸 만한, 끝맺은 한 문장인가. 슬라이드 제목, "항목: 설명" 꼴, 끊긴 조각은 아니다."""
    text = sentence.strip()
    if len(text) < 20 or not re.match(r'[A-Za-z0-9가-힣"\'“‘(]', text) or text.startswith('[') or _DANGLING_END.search(text):
        return False
    if _NEEDS_CONTEXT.match(text):
        return False
    if meaning.is_english(text):
        words = re.findall(r"[A-Za-z][A-Za-z\-']*", text)
        return (len(words) >= 6 and not text.endswith((':', ',', ';')) and ':' not in text[:30] and not re.match(r'(?:to|how to)\b', text, re.I)
                and not re.search(r'\b(?:be|being|been)$', text, re.I) and bool(_CLAUSE_VERB.search(' '.join(words[1:]))))
    return bool(_TERMINATED.search(text))


def change_number(sentence):
    """숫자가 하나뿐인 문장의 그 숫자를 다른 값으로 바꾼 글. 연도, 변수 이름 속 숫자, 거듭제곱은 바꾸지 않는다. 없으면 None."""
    if re.search(r'[$\\_^=<>≤≥←→]', sentence):
        return None
    found = list(_NUM_TOKEN.finditer(sentence))
    if len(found) != 1 or len(set(re.findall(r'\d+(?:\.\d+)?', sentence))) != 1:
        return None
    m = found[0]
    text = m.group(1)
    value = float(text)
    if value == 0 or 1900 <= value <= 2100:
        return None
    if '.' in text:
        new = format(value * 2, '.%df' % len(text.split('.')[1]))
    else:
        new = str(int(value) + 1 if value < 10 else int(value) * 2)
    return sentence[:m.start()] + new + sentence[m.end():]


_INEQUALITY = re.compile(r'\\(le|ge)q?(?![A-Za-z])|[≤≥]')


def flip_inequality(sentence):
    """부등호 하나(\\le \\ge ≤ ≥)를 반대로 바꾼 글. 부등호가 없거나 여럿이면 None (한 곳만 바꾼다)."""
    found = list(_INEQUALITY.finditer(sentence))
    if len(found) != 1:
        return None
    match = found[0]
    text = match.group(0)
    if text in ('≤', '≥'):
        swapped = '≥' if text == '≤' else '≤'
    else:
        swapped = text.replace('le', 'ge') if 'le' in text else text.replace('ge', 'le')
    return sentence[:match.start()] + swapped + sentence[match.end():]


def add_code_judges(result, sentences):
    """
    O/X를 코드로 채운다. AI가 쓴 틀린 진술은 코드가 어긋남을 확인하지 못해 많이 버려진다. 틀린 진술이 모자라면 AI가 서술형과
    정리의 근거로 쓴(중요하다고 본) 문장의 말 하나를 반대로 바꿔 만들고, AI의 진술과 같은 확인(check_judge)을 통과한 것만 쓴다.
    틀린 진술이 맞는 진술보다 둘 넘게 많아지면, 같은 근거 문장 가운데 쓰지 않은 것을 원문 그대로 "맞는 진술"로 채운다.
    (결과, 더한 수)를 돌려준다. 더한 항목은 by='code'로 표시한다.
    """
    limit = judge_limit(sentences)
    judges = list(result.get('judges', []))
    index = {}
    for i, sentence in enumerate(sentences):
        index.setdefault(sentence, i + 1)
    seen = {index[j['sentence']] for j in judges if j['sentence'] in index}
    sources = [s for essay in result.get('essays', []) for item in essay['items'] for s in item['sources']]
    sources += [s for block in result.get('notes', []) for point in block['points'] for s in point['sources']]
    sources = list(dict.fromkeys(sources))
    added = 0

    def count(truth):
        return sum(j['truth'] is truth for j in judges)

    # 부등호가 한 번 나오는 수식 문장은 부등호를 뒤집으면 틀린 진술이 된다 (말로 된 방향 확인이 통하지 않는 수식 자료용)
    for source in sentences:
        if len(judges) >= limit or count(False) >= (limit + 1) // 2 or count(False) >= 2:
            break
        ref = index.get(source)
        statement = flip_inequality(source)
        if not statement or not ref or ref in seen or len(source) > MAX_STATEMENT_LENGTH or has_loose_symbol(source):
            continue
        seen.add(ref)
        judges.append({'text': statement, 'truth': False, 'sentence': source, 'by': 'code'})
        added += 1
    for source in sources:
        if len(judges) >= limit or count(False) >= (limit + 1) // 2:
            break
        ref = index.get(source)
        if not ref or ref in seen or not claim_like(source):
            continue
        for statement in _flipped(source):
            judge, _reason = check_judge(sentences, {'ref': ref, 'statement': statement, 'truth': False}, seen)
            if judge:
                judges.append(dict(judge, by='code'))
                added += 1
                break
    # 숫자가 하나뿐인 문장은 숫자를 바꾸면 틀린 진술이 된다 (원문 확인이 "원문에 없는 숫자"로 알아본다)
    for source in sources:
        if len(judges) >= limit or count(False) >= (limit + 1) // 2:
            break
        ref = index.get(source)
        statement = change_number(source) if ref and ref not in seen and claim_like(source) else None
        if statement:
            judge, _reason = check_judge(sentences, {'ref': ref, 'statement': statement, 'truth': False}, seen)
            if judge:
                judges.append(dict(judge, by='code'))
                added += 1
    for source in sources:
        if len(judges) >= limit or count(True) >= count(False) - 1:
            break
        ref = index.get(source)
        if ref and ref not in seen and len(source) <= MAX_STATEMENT_LENGTH and not has_loose_symbol(source) and claim_like(source):
            seen.add(ref)
            judges.append({'text': source, 'truth': True, 'sentence': source, 'by': 'code'})
            added += 1
    quiz = list(result.get('quiz', []))
    excess = len(quiz) + len(result.get('essays', [])) + len(judges) - limits(sentences)[1]
    if added and excess > 0:
        quiz = quiz[:max(0, len(quiz) - excess)]       # 문제 수 상한을 넘기지 않도록 뒤의 빈칸을 줄인다
    return dict(result, judges=judges, quiz=quiz), added


# ---------- 계산 문제: 자료의 수식에 값을 넣어 숫자 하나로 답하는 문제 ----------
# AI는 문제와 계산식(expr)과 답을 쓰고, 여기서 코드가 계산식을 직접 계산해 답과 맞는지 확인한다.
# 확인하는 것은 "식의 계산 결과가 적힌 답과 같은가", "식의 숫자가 문제나 수식에 있는 값인가"까지다.
# 식이 수식을 제대로 적용했는지는 코드가 알 수 없다. 화면에서는 수식과 계산식을 함께 보여 사용자가 확인하게 한다.
MAX_FORMULAS = 8
MATH_LIMIT = 6
MAX_STEPS = 4
MAX_MATH_QUESTION = 200
_FORMULA_LABEL = re.compile(r'^\s*(?:수식|formula)\s*[:：]\s*', re.I)
_MATH_FUNCS = {'sqrt': math.sqrt, 'ln': math.log, 'log10': math.log10, 'log2': math.log2, 'exp': math.exp,
               'sin': math.sin, 'cos': math.cos, 'tan': math.tan, 'abs': abs}
_MATH_CONSTS = {'pi': math.pi, 'e': math.e}
_FREE_NUMBERS = {0.0, 1.0, 2.0, 10.0, 100.0}      # 식에 따로 말하지 않아도 쓸 수 있는 수 (제곱, 퍼센트 등)


def extract_formulas(material):
    """
    자료에서 값을 넣어 계산할 수 있는 수식 줄을 찾는다 (등호가 있는 줄). "수식:"으로 시작하는 줄(그림·수식 읽기로 옮긴 것)은 그대로 인정한다.
    문장 나누기는 수식 줄을 버리므로 따로 모은다. 최대 MAX_FORMULAS개.
    """
    out = []
    for raw in str(material or '').split('\n'):
        line = _BULLET.sub('', raw).strip()
        labeled = bool(_FORMULA_LABEL.match(line))
        line = _FORMULA_LABEL.sub('', line).strip()
        tex = '$' in line or bool(re.search(r'\\[A-Za-z]{2,}', line))
        if not 4 <= len(line) <= (320 if tex else 160) or '=' not in line or line.endswith(';') or is_metadata(line):
            continue
        if not re.search(r'[A-Za-z가-힣α-ωΑ-Ω]', line) or not (labeled or tex or looks_like_formula(line)):
            continue
        if line not in out:
            out.append(line)
    return out[:MAX_FORMULAS]


def safe_eval(expr):
    """
    숫자와 사칙연산, 거듭제곱, 몇 가지 함수만 허용해 계산한다. 그 밖의 것(이름, 속성, 호출)이 있으면 None.
    복소수, 너무 큰 거듭제곱, 0으로 나누기도 None.
    """
    if not isinstance(expr, str) or not 0 < len(expr) <= 200:
        return None
    try:
        tree = ast.parse(expr.strip(), mode='eval')
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None

    def ev(node, depth=0):
        if depth > 40:
            raise ValueError('깊음')
        if isinstance(node, ast.Expression):
            return ev(node.body, depth + 1)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return float(node.value)
        if isinstance(node, ast.Name) and node.id in _MATH_CONSTS:
            return _MATH_CONSTS[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            v = ev(node.operand, depth + 1)
            return v if isinstance(node.op, ast.UAdd) else -v
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)):
            a, b = ev(node.left, depth + 1), ev(node.right, depth + 1)
            if isinstance(node.op, ast.Add):
                return a + b
            if isinstance(node.op, ast.Sub):
                return a - b
            if isinstance(node.op, ast.Mult):
                return a * b
            if isinstance(node.op, ast.Div):
                return a / b
            if abs(b) > 12 or abs(a) > 1e6:
                raise ValueError('거듭제곱이 너무 큼')
            v = a ** b
            if isinstance(v, complex):
                raise ValueError('복소수')
            return v
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _MATH_FUNCS \
                and len(node.args) == 1 and not node.keywords:
            return float(_MATH_FUNCS[node.func.id](ev(node.args[0], depth + 1)))
        raise ValueError('허용하지 않는 식')

    try:
        value = ev(tree)
    except (ValueError, ZeroDivisionError, OverflowError, TypeError, RecursionError):
        return None
    return value if math.isfinite(value) and abs(value) < 1e12 else None


def format_number(value):
    """답을 유효숫자 네 자리로 보여 주는 글 (큰 수는 정수로, 끝의 0은 지운다)"""
    if value == 0:
        return '0'
    digits = max(0, 3 - math.floor(math.log10(abs(value))))
    if digits > 12:
        return f'{value:.4g}'
    text = f'{round(value, digits):.{digits}f}'
    return text.rstrip('0').rstrip('.') if '.' in text else text


def _expr_numbers(expr):
    return [float(n.value) for n in ast.walk(ast.parse(expr.strip(), mode='eval')) if isinstance(n, ast.Constant)]


_SCALES = {'조': 1e12, '억': 1e8, '만': 1e4, '천': 1e3, 'k': 1e3, 'm': 1e6, 'b': 1e9, 'g': 1e9, 't': 1e12}
_SCALED = re.compile(r'(\d+(?:,\d{3})*(?:\.\d+)?)\s*(조|억|만|천|[kKmMbBgGtT](?![A-Za-z]))')
_PERCENT = re.compile(r'(\d+(?:\.\d+)?)\s*%')


def _given_numbers(text):
    """글에 적힌 수. 70억, 7B, 5% 같은 표기는 계산에 쓰는 값(7000000000, 0.05)도 함께 인정한다."""
    out = {float(n.replace(',', '')) for n in numbers_in(text)}
    for number, unit in _SCALED.findall(text):
        out.add(float(number.replace(',', '')) * _SCALES[unit.lower() if unit.isascii() else unit])
    for number in _PERCENT.findall(text):
        out.add(float(number) / 100)
    return out


def check_math(formulas, item, sentences=()):
    """
    풀이형 문제 하나 확인. (정리된 항목 또는 None, 버리는 이유)
    근거는 수식 목록의 식(formula_no)이나 자료 문장(refs)이다. 답과 풀이 단계의 값은 코드가 계산식을 직접 계산해 정한다.
    """
    number = item.get('formula_no')
    refs = [n for n in dict.fromkeys(n for n in _list(item.get('refs')) if type(n) is int) if 1 <= n <= len(sentences)][:2]
    if type(number) is int and 1 <= number <= len(formulas):
        formula = formulas[number - 1]
        basis = [formula]
    elif refs:
        basis = [sentences[n - 1] for n in refs]
        formula = ' / '.join(basis)[:300]
    else:
        return None, '수식 번호가 목록에 없음' if type(number) is int and number > 0 else '근거 식이나 문장이 없음'
    question = _clean(item.get('question'))
    if not 12 <= len(question) <= MAX_MATH_QUESTION:
        return None, '문제 길이가 알맞지 않음'
    given = _given_numbers(question + ' ' + ' '.join(basis))
    if not any(float(n.replace(',', '')) not in _FREE_NUMBERS for n in numbers_in(question)):
        return None, '문제에 값이 없음'
    expr = item.get('expr')
    value = safe_eval(expr)
    if value is None:
        return None, '계산식을 계산할 수 없음'
    try:
        stated = float(item.get('answer'))
    except (TypeError, ValueError):
        return None, '답이 숫자가 아님'
    if not math.isfinite(stated) or abs(value - stated) > max(abs(value) * 0.005, 1e-9):
        return None, '계산식의 결과와 적힌 답이 다름'
    if any(n not in given and n not in _FREE_NUMBERS for n in _expr_numbers(expr)):
        return None, '계산식에 문제나 수식에 없는 숫자가 있음'
    shown = format_number(value)
    if shown.replace('-', '') in [n.replace(',', '') for n in numbers_in(question)]:
        return None, '문제에 답이 드러남'
    steps = []
    for step in _list(item.get('steps'))[:MAX_STEPS]:
        if not isinstance(step, dict):
            continue
        label, step_expr = _clean(step.get('label'))[:40], step.get('expr')
        result = safe_eval(step_expr)
        if not label or result is None or any(n not in given and n not in _FREE_NUMBERS for n in _expr_numbers(step_expr)):
            steps = []          # 하나라도 확인하지 못한 풀이는 통째로 뺀다 (앞뒤가 이어지지 않는다)
            break
        steps.append({'label': label, 'expr': re.sub(r'\s+', ' ', step_expr.strip()), 'value': format_number(result)})
    if steps and abs(float(steps[-1]['value'].replace(',', '')) - value) > max(abs(value) * 0.005, 1e-9):
        steps = []
    unit = _clean(item.get('unit'))[:12]
    return {'question': question, 'formula': formula, 'expr': re.sub(r'\s+', ' ', expr.strip()),
            'value': float(f'{value:.6g}'), 'answer': shown, 'unit': unit, 'steps': steps,
            'basis': basis if formula_no_missing(number, formulas) else []}, None


def formula_no_missing(number, formulas):
    return not (type(number) is int and 1 <= number <= len(formulas))


def check_maths(formulas, value, limit=MATH_LIMIT, sentences=()):
    passed, rejected, seen = [], [], set()
    for item in value if isinstance(value, list) else []:
        done, reason = check_math(formulas, item, sentences) if isinstance(item, dict) else (None, '형식이 잘못된 항목')
        if not done:
            rejected.append(reason)
        elif done['question'] in seen:
            rejected.append('중복 항목')
        elif len(passed) < limit:
            seen.add(done['question'])
            passed.append(done)
    return passed, rejected


MAX_EXPLAINS = 4
MAX_EXPLAIN_TITLE = 60
MAX_SUPPLEMENT_ESSAYS = 3
SUPPLEMENT_REFS = 3


def _ref_list(value, sentences, limit=SUPPLEMENT_REFS):
    return [n for n in dict.fromkeys(n for n in _list(value) if type(n) is int) if 1 <= n <= len(sentences)][:limit]


def check_enrich(sentences, value, existing=(), explain_limit=MAX_EXPLAINS, essay_limit=MAX_SUPPLEMENT_ESSAYS):
    """
    AI 보충: 원문에 없는 이유와 원리를 풀어 쓴 설명(explains)과 심화 서술형(essays).
    원문 밖 지식이므로 원문 낱말 확인은 하지 않고 모양(길이, 근거 번호, 중복, 정의만 묻는 질문)만 본다. 맞는지는 검수 호출(run_enrich)이 따로 본다.
    돌려주는 값: (설명 목록, 서술형 목록, 버린 이유 목록). 항목마다 보충 번호 id(E1.., Q1..)를 붙여 검수 결과와 맞춘다.
    """
    value = value if isinstance(value, dict) else {}
    rejected, explains, essays = [], [], []
    seen = [nlp.squash(q) for q in existing]
    for raw in _list(value.get('explains')):
        if not isinstance(raw, dict):
            rejected.append('형식이 잘못된 설명')
            continue
        title, text, refs = _clean(raw.get('title')), _clean(raw.get('text')), _ref_list(raw.get('refs'), sentences)
        if not title or len(title) > MAX_EXPLAIN_TITLE:
            rejected.append('설명 제목 길이가 맞지 않음')
        elif not 60 <= len(text) <= 520:
            rejected.append('설명 길이가 맞지 않음')
        elif not refs:
            rejected.append('설명의 근거 문장 없음')
        elif any(similarity(text, e['text']) >= 0.6 for e in explains):
            rejected.append('중복 설명')
        elif len(explains) < explain_limit:
            explains.append({'title': title, 'text': text, 'sources': [sentences[i - 1] for i in refs]})
    for raw in _list(value.get('essays')):
        if not isinstance(raw, dict):
            rejected.append('형식이 잘못된 심화 문제')
            continue
        question, refs = _clean(raw.get('question')), _ref_list(raw.get('refs'), sentences)
        answer = _clean(raw.get('answer'))
        items = [t for t in (_clean(i) for i in _list(raw.get('items'))) if 6 <= len(t) <= 100][:MAX_ITEMS]
        if not 8 <= len(question) <= MAX_QUESTION_LENGTH:
            rejected.append('심화 문제 길이가 맞지 않음')
        elif _SHALLOW_Q.search(question) and not _DEEP_Q.search(question):
            rejected.append('정의만 묻는 심화 문제')
        elif len(items) < MIN_ITEMS or not 40 <= len(answer) <= 560:
            rejected.append('심화 문제의 채점 기준이나 답안이 모자람')
        elif not refs:
            rejected.append('심화 문제의 근거 문장 없음')
        elif any(similarity(question, q) >= 0.6 for q in list(existing) + [e['question'] for e in essays]) or nlp.squash(question) in seen:
            rejected.append('중복 심화 문제')
        elif len(essays) < essay_limit:
            sources = [sentences[i - 1] for i in refs]
            kind = raw.get('type') if raw.get('type') in ESSAY_TYPES else 'explain'
            essays.append({'type': kind, 'question': question, 'supplement': True,
                           'items': [{'text': t, 'sources': sources} for t in items],
                           'answer': {'text': answer, 'sources': sources}})
    return explains, essays, rejected


def apply_review(explains, essays, flagged):
    """검수에서 문제가 있다고 한 항목(E1.., Q1..)을 뺀다. (남은 설명, 남은 서술형, 뺀 이유)"""
    bad = {}
    for item in _list(flagged):
        if isinstance(item, dict) and isinstance(item.get('id'), str):
            bad[item['id'].strip().upper()] = _clean(item.get('why'))[:80] or '검수에서 지적됨'
    kept_e = [e for n, e in enumerate(explains, 1) if f'E{n}' not in bad]
    kept_q = [q for n, q in enumerate(essays, 1) if f'Q{n}' not in bad]
    return kept_e, kept_q, [f'{k}: {v}' for k, v in bad.items()]


COMPOSED_LIMIT = 420      # 채점 항목을 이어 쓴 모범 답안의 최대 글자 수


_CITE = re.compile(r'\s?\[\d{1,3}(?:\s*[,–-]\s*\d{1,3})*\](?!쪽)')


def strip_cites(text):
    """논문 인용 번호([1], [2, 3])를 지운다. 슬라이드에서 옮긴 문장에 남아 문제 글을 어지럽힌다. [3쪽] 같은 쪽 표시는 두지 않는다."""
    if not isinstance(text, str) or '[' not in text:
        return text
    return re.sub(r' {2,}', ' ', _CITE.sub('', text)).strip()


def tidy(result):
    """
    화면에 보이는 글(문제, 진술, 질문, 채점 항목, 모범 답안, 정리)에서 인용 번호를 지우고, 같은 말을 되풀이하는 채점 항목(drop_restated_items)을 빼고,
    물음표로 끝나는 채점 항목(슬라이드의 질문을 그대로 옮긴 것)은 뺀다. 답이 아니라 질문이라 채점할 수 없다.
    근거 원문(sentence, sources)은 바꾸지 않는다.
    """
    def item_ok(item):
        return not item['text'].rstrip(' "”’)' + "'").endswith(('?', '？'))
    essays = []
    for essay in result.get('essays', []):
        items = [dict(i, text=strip_cites(i['text'])) for i in essay.get('items', [])]
        kept = [i for i in items if item_ok(i)]
        if len(kept) >= MIN_ITEMS:
            items = kept
        items = drop_restated_items(items)      # 재시도로 고칠 기회가 지난 뒤에만 뺀다 (원문으로 바뀐 항목은 재시도의 신호다)
        out = dict(essay, question=strip_cites(essay['question']), items=items)
        if isinstance(essay.get('answer'), dict):
            out['answer'] = dict(essay['answer'], text=strip_cites(essay['answer'].get('text')))
        essays.append(out)
    notes = []
    for block in result.get('notes', []):
        out = dict(block, title=strip_cites(block.get('title')), points=[dict(p, text=strip_cites(p['text'])) for p in block.get('points', [])])
        if isinstance(block.get('summary'), dict):
            out['summary'] = dict(block['summary'], text=strip_cites(block['summary'].get('text')))
        notes.append(out)
    return dict(result, essays=essays, notes=notes,
                quiz=[dict(q, text=strip_cites(q['text'])) for q in result.get('quiz', [])],
                judges=[dict(j, text=strip_cites(j['text'])) for j in result.get('judges', [])])


def compose_answers(result):
    """
    AI가 쓴 모범 답안이 원문 확인을 통과하지 못한 서술형에는, 이미 원문 확인을 통과한 채점 항목을 차례로 이어 붙여 답안을 대신 만든다.
    새로 쓴 말이 없으므로 틀릴 일이 없고, 화면에 '채점 항목을 이은 것'이라고 표시하게 composed=True 로 둔다. (결과, 만든 수)
    """
    essays, made = [], 0
    for essay in result.get('essays', []):
        if 'answer' in essay or len(essay.get('items', [])) < MIN_ITEMS:
            essays.append(essay)
            continue
        texts, sources = [], []
        for item in essay['items']:
            text = item['text'].strip().rstrip(' :;,')
            if not re.search(r'[.!?。]["\')\]”’]*$', text):
                text += '.'
            if texts and len(' '.join(texts + [text])) > COMPOSED_LIMIT:
                break
            texts.append(text)
            sources.extend(s for s in item['sources'] if s not in sources)
        if len(texts) < MIN_ITEMS:
            essays.append(essay)
            continue
        essays.append(dict(essay, answer={'text': ' '.join(texts), 'sources': sources[:MAX_ANSWER_REFS], 'composed': True}))
        made += 1
    return dict(result, essays=essays), made


def top_up(result, sentences):
    """
    원문 확인 뒤 남은 것이 너무 적으면, AI가 다루지 않은 문장을 Kiwi 결과로 채운다.
    정리가 모자라면 원문 문장 읽을거리(headlines)를 채운다. 문제는 채우지 않는다(MIN_QUIZ가 0이면).
    채운 항목은 by='kiwi' 로 표시한다. (result, 채운 수)를 돌려준다.
    """
    extra = kiwi_course(sentences)
    added = {'headlines': 0, 'quiz': 0}
    points = sum(len(block['points']) for block in result.get('notes', []))
    wanted = [('headlines', 0 if points >= MIN_POINTS else MIN_HEADLINES, lambda x: x['full']),
              ('quiz', MIN_QUIZ - len(result.get('essays', [])) - len(result.get('judges', [])), lambda x: x['sentence'])]
    for key, minimum, source_of in wanted:
        items = list(result[key])
        covered = {source_of(x) for x in items}
        for candidate in extra[key]:
            if len(items) >= minimum:
                break
            if source_of(candidate) not in covered:
                items.append(dict(candidate, by='kiwi'))
                covered.add(source_of(candidate))
                added[key] += 1
        result = dict(result, **{key: items})
    result['headlines'] = [dict(h, id=i) for i, h in enumerate(result['headlines'])]
    return result, added
