"""
Kiwi(kiwipiepy) 형태소 분석으로 하는 일
 1) 명사 뽑기: 읽을거리의 명사가 원문에 있는지 확인할 때 쓴다.
 2) 조사 떼기: AI가 "훈민정음을"처럼 조사까지 정답으로 고르면 "훈민정음"으로 다듬는다.
 3) AI를 쓸 수 없을 때의 빈칸 문제: 명사(복합명사 포함)를 가린다.
"""
import re
from functools import lru_cache

from kiwipiepy import Kiwi

# 명사로 보는 품사: 일반명사, 고유명사, 영어 낱말
NOUN_TAGS = {'NNG', 'NNP', 'SL'}
# 원문에 없으면 지어낸 이름일 위험이 큰 품사
NAME_TAGS = {'NNP', 'SL'}
# 빈칸 정답으로 삼기에는 너무 일반적인 말
COMMON_WORDS = {
    '것', '수', '때', '등', '위해', '통해', '대한', '경우', '이유', '내용', '정도', '사람', '문제', '방법', '결과',
    '부분', '가운데', '다음', '처음', '자신', '필요', '사용', '이상', '이하', '중요', '설명', '의미', '관련', '대표', '당시'
}


@lru_cache(maxsize=1)
def kiwi():
    return Kiwi()


def squash(text):
    """띄어쓰기를 없애고 비교하기 위한 형태"""
    return re.sub(r'\s+', '', str(text)).lower()


@lru_cache(maxsize=4096)
def tokens(text):
    """분석 결과를 한 번만 계산한다."""
    return tuple(kiwi().tokenize(str(text)))


def nouns(text):
    """
    [(낱말, 품사)] 한 글자 일반명사는 판단이 불안정해 뺀다.
    "부", "비", "불"처럼 뜻을 뒤집을 수 있는 접두사는 뒤의 명사에 붙이고, 이름처럼 엄격하게 확인한다.
    """
    out = []
    prefix = None
    for token in tokens(text):
        tag = token.tag.split('-')[0]
        if tag == 'XPN':
            prefix = token
            continue
        if tag in NOUN_TAGS:
            if prefix is not None and prefix.start + prefix.len == token.start:
                out.append((prefix.form + token.form, 'NNP'))
            elif len(token.form) >= 2 or tag != 'NNG':
                out.append((token.form, tag))
        prefix = None
    return out


def action_nouns(text):
    """
    "진행되다", "설치하다"처럼 바로 뒤에 동사를 만드는 말(하·되)이 붙은 명사. 풀어 쓸 때 흔히 바뀌는 동작 낱말이다.
    """
    out = set()
    toks = tokens(text)
    for current, following in zip(toks, toks[1:]):
        if (current.tag.split('-')[0] in NOUN_TAGS and following.tag.split('-')[0] in ('XSV', 'XSA')
                and current.start + current.len == following.start):
            out.add(current.form)
    return out


def strip_particles(phrase):
    """끝에 붙은 조사(J...)를 뗀다."""
    text = str(phrase).strip()
    end = len(text)
    for token in reversed(tokens(text)):
        if token.tag.startswith('J') and token.start + token.len == end and token.start > 0:
            end = token.start
        else:
            break
    return text[:end].strip()


def noun_chunks(sentence):
    """붙어 있는 명사들을 하나의 후보로 묶는다. [(낱말, 시작 위치, 점수)]"""
    chunks = []
    current = None
    for token in kiwi().tokenize(sentence):
        tag = token.tag.split('-')[0]
        start, end = token.start, token.start + token.len
        if tag in NOUN_TAGS or tag == 'SN':
            if current and start == current['end']:
                current['end'] = end
                current['tags'].append(tag)
            else:
                if current:
                    chunks.append(current)
                current = {'start': start, 'end': end, 'tags': [tag]}
        else:
            if current:
                chunks.append(current)
            current = None
    if current:
        chunks.append(current)

    out = []
    for chunk in chunks:
        word = sentence[chunk['start']:chunk['end']].rstrip('.,;:!?')      # 영어는 문장 끝 마침표가 낱말에 붙어 분석된다
        tags = chunk['tags']
        if len(word) < 2 or word in COMMON_WORDS:
            continue
        score = len(word)
        if 'NNP' in tags or 'SL' in tags:
            score += 3
        if 'SN' in tags:
            score += 3
        out.append((word, chunk['start'], score))
    return sorted(out, key=lambda c: (-c[2], c[1]))
