"""
리코스 FastAPI 서버
  GET  /api/health      서버와 모델 상태
  POST /api/generate    읽을거리와 빈칸 문제 만들기
  POST /api/grade       서술형 답 첨삭
  POST /api/vision      PDF 한 쪽의 그림·표·수식을 글로 옮기기 (쪽 그림 한 장, 사용자가 누를 때만)
  GET  /api/jobs/{id}   작업 상태와 결과 (계속 켜 두는 서버에서만)
  그 밖의 주소            웹앱(public 폴더)

두 가지로 동작한다.
 - 계속 켜 두는 서버(내 컴퓨터, Colab): 생성이 몇 분 걸릴 수 있어 접수 번호를 먼저 돌려주고 앱이 확인한다.
   휴대폰 화면이 꺼지거나 연결이 잠깐 끊겨도 작업은 계속된다.
 - 요청마다 실행되는 서버(Vercel): 다음 확인 요청이 다른 서버에 갈 수 있어 한 번의 요청으로 결과를 돌려준다.

환경 변수 (API 키는 providers.py에 있다)
  OPEN_ACCESS        1이면 접근 코드 없이 AI를 쓴다. 대신 요청 수를 제한한다.
  APP_ACCESS_CODE    앱에서 입력할 접근 코드 (8자 이상). OPEN_ACCESS가 아니면 AI를 쓸 때 반드시 필요하다.
  DAILY_LIMIT        서버 한 대가 하루에 AI로 만드는 코스 수 (접근 코드 없이 열 때). 기본 100
  DAILY_PER_CLIENT   한 사용자(접속 주소)가 하루에 AI로 만드는 코스 수. 기본 10
  RECOURSE_MODEL     Colab에서 직접 돌릴 Hugging Face 모델 이름
  RECOURSE_ORIGINS   다른 주소(Netlify 등)에서 부를 때 허용할 출처. 쉼표로 구분
"""
import hmac
import itertools
import json
import logging
import mimetypes
import re
import os
import secrets
import threading
import time
from collections import deque
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import generator, grader, nlp, providers, verify, vision

MIN_MATERIAL = 20
MAX_MATERIAL = 12_000     # 글자. 웹앱(public/app.js)의 MAX_TEXT와 같다
MAX_BODY = 80_000        # 바이트. 12,000자 한글은 약 36,000바이트
MAX_VISION_BODY = 600_000    # 바이트. 쪽 그림 한 장(JPEG를 base64로 쓴 것)
VISION_PER_MINUTE = 30   # 쪽 그림을 읽는 요청 수 (한 사용자, 코드 없이 열 때)
MIN_CODE = 8
RATE_LIMIT = 20          # 60초 동안 받는 생성 작업 수 (서버 전체)
FAIL_LIMIT = 20          # 60초 동안 틀린 접근 코드가 이만큼이면 잠시 모두 막는다
MAX_WAITING = 5          # 끝나지 않은 작업 수의 상한
JOB_TTL = 900            # 끝난 작업을 지우기까지의 시간(초)
MAX_ATTEMPTS = 2         # 모델 하나에 묻는 횟수 (처음 + 실패했을 때 한 번 더)
COPY_RETRY_AT = 0.5      # 정리 문장 중 원문을 옮긴 것이 이 비율을 넘으면 구조로 다시 정리하게 한다
GAP_EXTRA = {'notes': 3, 'essays': 1, 'quiz': 10, 'judges': 2}      # 빠진 범위를 채우느라 단원의 최대 개수를 넘기는 한도
ESSAY_RETRY_AT = 0.25    # 서술형 채점 항목 중 원문으로 바뀐 것이 이 비율을 넘으면, 항목의 근거를 바로잡아 다시 쓰게 한다
ESSAY_MIN_COUNT = 3      # 문장이 ESSAY_FEW_SENTENCES개 이상인데 서술형이 이보다 적게 남으면 한 번 더 쓰게 한다
ESSAY_FEW_SENTENCES = 8
ESSAY_MIN_ITEMS = 4      # 채점 항목이 이보다 적으면 비율을 따지지 않는다
COPY_MIN_POINTS = 4      # 정리 문장이 이보다 적으면 비율을 따지지 않는다
MATH_MIN_LEFT = 12       # 초. 남은 시간이 이보다 적으면 계산 문제를 따로 묻지 않는다
TIME_BUDGET = 95         # 초. 이만큼 지났으면 AI를 더 부르지 않고 Kiwi로 만든다 (API를 쓸 때). 함수 제한(120초)보다 짧게
OPEN_PER_MINUTE = 15     # 접근 코드 없이 열 때, 한 사용자가 1분에 보낼 수 있는 요청 수
PUBLIC = Path(__file__).resolve().parent.parent / 'public'

log = logging.getLogger('recourse')

# 브라우저는 모듈(.mjs)을 자바스크립트 형식으로 받아야 불러온다 (파이썬 기본값이 text/plain인 환경이 있다)
mimetypes.add_type('text/javascript', '.mjs')


class Window:
    """최근 60초 동안의 횟수"""

    def __init__(self, limit):
        self.limit, self.times, self.lock = limit, deque(), threading.Lock()

    def _trim(self):
        now = time.monotonic()
        while self.times and now - self.times[0] > 60:
            self.times.popleft()
        return now

    def full(self):
        with self.lock:
            self._trim()
            return len(self.times) >= self.limit

    def add(self):
        with self.lock:
            self.times.append(self._trim())


class Quota:
    """
    접근 코드 없이 열 때의 사용량. 서버 메모리에만 있어서 서버가 다시 켜지거나 여러 대가 되면 따로 센다.
    비용의 확실한 상한은 API 서비스에서 정하는 사용 한도다. 이것은 한 사람이 몰아 쓰는 것을 막는 장치다.
    """

    def __init__(self, per_minute, per_client_day, per_day):
        self.per_minute, self.per_client_day, self.per_day = per_minute, per_client_day, per_day
        self.lock, self.recent, self.day, self.used, self.total = threading.Lock(), {}, '', {}, 0

    def too_fast(self, client):
        with self.lock:
            now = time.monotonic()
            if len(self.recent) > 5000:
                self.recent.clear()
            times = self.recent.setdefault(client, deque())
            while times and now - times[0] > 60:
                times.popleft()
            if len(times) >= self.per_minute:
                return True
            times.append(now)
            return False

    def take(self, client):
        """오늘 AI를 한 번 더 쓸 수 있으면 세고 True."""
        with self.lock:
            today = datetime.now(timezone.utc).date().isoformat()
            if today != self.day:
                self.day, self.used, self.total = today, {}, 0
            if self.total >= self.per_day or self.used.get(client, 0) >= self.per_client_day:
                return False
            self.used[client] = self.used.get(client, 0) + 1
            self.total += 1
            return True


def run_model(backend, sentences, material_type, subject, deadline=None):
    """
    모델에 묻고 원문 확인을 한다. 결과가 하나도 남지 않으면 고칠 점을 알려 주고 한 번 더 묻는다.
    정리 문장 대부분이 원문을 옮겨 적은 것이면(COPY_RETRY_AT) 구조로 다시 정리하라고 한 번 더 묻고, 덜 옮긴 쪽을 쓴다.
    (결과 또는 None, 실패 이유, 시도 횟수)
    """
    base = generator.build_messages(sentences, material_type, subject)
    messages, reason, best, tried = base, '', None, 0
    for attempt in range(1, MAX_ATTEMPTS + 1):
        if attempt > 1 and deadline and time.monotonic() > deadline:
            break
        tried = attempt
        try:
            text = backend.complete(messages)
        except Exception as error:  # 원문은 로그에 남기지 않는다
            log.error('모델 실행 실패: %s', type(error).__name__)
            return (best[1], '', tried) if best else (None, 'model_error', tried)
        try:
            result = verify.verify(sentences, generator.parse_json(text))
        except ValueError:
            reason, note = 'bad_output', generator.RETRY_NOTE
        else:
            # 원문으로 바꾼 문장만 남은 것은 AI가 만든 것으로 치지 않는다
            if result['quiz'] or any(verify.written_points(result)):
                total, copied = verify.copy_stats(result)
                ratio = copied / total if total else 0
                items, replaced = verify.essay_stats(result)
                essay_ratio = replaced / items if items else 0
                copy_wrong = total >= COPY_MIN_POINTS and ratio > COPY_RETRY_AT
                essay_wrong = items >= ESSAY_MIN_ITEMS and essay_ratio > ESSAY_RETRY_AT
                need = min(ESSAY_MIN_COUNT, verify.review_limits(sentences)[1])      # 상한이 더 낮으면 상한까지만 바란다
                few = len(sentences) >= ESSAY_FEW_SENTENCES and 0 < len(result['essays']) < need      # 사실만 나열한 자료는 서술형이 없을 수 있다
                score = ((ratio if total >= COPY_MIN_POINTS else 0) + (essay_ratio if items >= ESSAY_MIN_ITEMS else 0)
                         + (0.34 * (need - len(result['essays'])) if few else 0))
                # 덜 옮긴 쪽을 쓴다. 단 서술형 문제가 둘 넘게 줄어든 쪽은 범위가 좁아지므로 쓰지 않는다
                if best is None or (score < best[0] and len(result['essays']) + 2 > len(best[1]['essays'])):
                    best = (score, result)
                if not copy_wrong and not essay_wrong and not few:
                    break
                reason = 'copied'
                note = ' '.join(n for n, wrong in ((generator.COPY_NOTE, copy_wrong), (generator.ESSAY_NOTE, essay_wrong), (generator.ESSAY_FEW_NOTE, few)) if wrong)
            else:
                reason, note = 'nothing_passed', generator.RETRY_NOTE
        messages = generator.retry_messages(base, text, note)
    return (best[1], '', tried) if best else (None, reason, tried)


def _merge_gap(result, extra, sentences):
    '''빠진 범위를 다시 물어 얻은 결과를, 이미 있는 것과 겹치지 않게 덧붙인다. 단원의 최대 개수는 조금만 넘긴다.'''
    max_notes, max_quiz = verify.limits(sentences)
    max_blocks, max_essays = verify.review_limits(sentences)
    caps = {'notes': max_blocks + GAP_EXTRA['notes'], 'essays': max_essays + GAP_EXTRA['essays'],
            'quiz': max_quiz + GAP_EXTRA['quiz'], 'judges': verify.judge_limit(sentences) + GAP_EXTRA['judges']}
    marks = {'notes': lambda x: x['title'].lower(), 'essays': lambda x: x['question'], 'quiz': lambda x: (x['sentence'], x['answer']),
             'judges': lambda x: x['sentence']}
    out, added = dict(result), 0
    for key, mark in marks.items():
        items = list(result.get(key, []))
        have = {mark(x) for x in items}
        for item in extra.get(key, []):
            if len(items) >= caps[key]:
                break
            if mark(item) not in have:
                items.append(dict(item, by='gap'))
                have.add(mark(item))
                added += 1
        out[key] = items
    return out, added


def fill_gaps(backend, result, sentences, material_type, subject, deadline=None):
    '''
    복습 자료가 한 문장도 다루지 않은 쪽(범위)이 많으면, 그 쪽들만 모아 한 번 더 묻는다.
    큰 자료를 한 번에 요약시키면 앞쪽이나 눈에 띄는 쪽만 다뤄 어떤 범위는 복습에서 빠지기 때문이다.
    (결과, 다시 물어 덧붙인 항목 수, 다시 물은 범위 수)
    '''
    missing, total = verify.gaps(result, sentences)
    if len(missing) < verify.GAP_MIN_REGIONS or len(missing) < total * verify.GAP_RATIO:
        return result, 0, 0
    if deadline and time.monotonic() > deadline:
        return result, 0, 0
    picked = verify.subset(sentences, sorted(i for region in missing for i in region))
    extra, _reason, _tried = run_model(backend, picked, material_type, subject, deadline)
    if not extra:
        return result, 0, len(missing)
    merged, added = _merge_gap(result, extra, sentences)
    return merged, added, len(missing)


REPAIR_JUDGES = 3          # 자료가 충분히 길면 O/X가 이보다 적게 남았을 때 한 번 더 쓰게 한다
REPAIR_MIN_SENTENCES = 8
REPAIR_MIN_LEFT = 10       # 초. 남은 시간이 이보다 적으면 고쳐 쓰기를 하지 않는다
REPAIR_ROUNDS = 2          # 확인에서 버려진 모범 답안·요약이 남으면 더 짧게 다시 쓰게 하는 횟수


def run_repair(backend, result, sentences, subject, deadline=None):
    """
    원문 확인에서 빠진 부분(O/X 부족, 서술형 모범 답안, 정리 요약)만 모아 한 번 더 쓰게 한다. 실패해도 이미 만든 결과는 그대로 쓴다.
    확인에서 버려진 것이 남으면 한 번 더 짧게 쓰게 한다 (REPAIR_ROUNDS번까지). (결과, 더한 항목 수)
    """
    if len(sentences) < REPAIR_MIN_SENTENCES:
        return result, 0
    total = 0
    for attempt in range(REPAIR_ROUNDS):
        if deadline and time.monotonic() > deadline - REPAIR_MIN_LEFT:
            break
        want, no_answer, no_summary = verify.repair_wants(result, sentences, REPAIR_JUDGES if attempt == 0 else 0)
        if not want and not no_answer and not no_summary:
            break
        used = sorted(set(verify._numbers_of(sentences, [j['sentence'] for j in result.get('judges', [])])))
        essays = [(n, e['question'], [i['text'] for i in e['items']], verify._numbers_of(sentences, [s for i in e['items'] for s in i['sources']]))
                  for n, e in enumerate(result['essays'], 1) if n in no_answer]
        notes = [(n, b['title'] or '(제목 없음)', [p['text'] for p in b['points']], verify._numbers_of(sentences, [s for p in b['points'] for s in p['sources']]))
                 for n, b in enumerate(result['notes'], 1) if n in no_summary]
        messages = generator.build_repair_messages(sentences, subject, want, used, essays, notes, retry=attempt > 0)
        try:
            if getattr(backend, 'schema_aware', False):
                raw = generator.parse_repair(backend.complete(messages, schema=providers.REPAIR_SCHEMA))
            else:
                raw = generator.parse_repair(backend.complete(messages))
        except Exception as error:      # 원문은 로그에 남기지 않는다
            log.error('고쳐 쓰기 실패: %s', type(error).__name__)
            if isinstance(result.get('rejected'), dict):
                result = dict(result, rejected=dict(result['rejected'], repair=['고쳐 쓰기 실패: ' + type(error).__name__]))
            break
        before = result.get('rejected', {}).get('repair', []) if isinstance(result.get('rejected'), dict) else []
        result, added = verify.repair_result(result, sentences, raw)
        total += sum(added.values())
        if attempt and isinstance(result.get('rejected'), dict):
            result = dict(result, rejected=dict(result['rejected'], repair=list(before) + ['-- 다시 쓰기 --'] + result['rejected'].get('repair', [])))
    return result, total


def run_math(backend, sentences, formulas, subject, deadline=None):
    """
    자료에 수식이 있으면 계산 문제를 따로 한 번 묻는다. 실패해도 코스 만들기는 계속된다(계산 문제만 빠진다).
    계산식은 코드가 직접 계산해 적힌 답과 맞는 것만 남긴다 (verify.check_math). (문제 목록, 버린 이유 목록)
    """
    if not formulas and not generator.has_numbers(sentences):
        return [], []
    if deadline and time.monotonic() > deadline - MATH_MIN_LEFT:
        return [], ['시간이 모자라 계산 문제를 만들지 못함']
    messages = generator.build_math_messages(sentences, formulas, subject, verify.MATH_LIMIT)
    try:
        if getattr(backend, 'schema_aware', False):
            text = backend.complete(messages, schema=providers.MATH_SCHEMA)
        else:
            text = backend.complete(messages)
        return verify.check_maths(formulas, generator.parse_math(text), sentences=sentences)
    except Exception as error:      # 원문은 로그에 남기지 않는다
        log.error('계산 문제 만들기 실패: %s', type(error).__name__)
        return [], ['계산 문제를 만들지 못함']


QUALITY_MIN_LEFT = 8       # 초. 남은 시간이 이보다 적으면 빈칸 검수를 하지 않는다


def run_quality(backend, result, deadline=None):
    """
    빈칸, O/X, 정리, 서술형을 같은 모델이 한 번 더 읽고, 복습이 되지 않거나 원문과 어긋난 것을 뺀다. 호출 한 번에 모두 싣는다.
    빈칸: 정답이 하나로 정해지지 않거나 너무 일반적이거나 글에 그대로 드러나거나 끊긴 조각인 것.
    O/X: 맞고 틀림은 코드가 이미 확인했으므로 묻지 않고(모델에게 맡기니 정답이 맞는 O/X까지 뺐다), 끊긴 조각·어색하게 바뀐 말·사소한 내용만 본다.
    정리 항목, 서술형: 코드는 낱말 단위로만 확인하므로 뜻이 어긋난 것, 그림 위치에 기댄 것을 모델이 본다.
      모델이 지나치게 많이 지적하는 것을 막으려고 정리 항목은 전체의 4분의 1, 서술형은 3분의 1까지만 빼고(1개는 항상 가능), 서술형은 2개 밑으로, 정리는 항목 2개 밑으로 줄이지 않는다.
      서술형은 채점 항목 하나만 빼면 이어 붙인 모범 답안에 남으므로 문제 단위로만 뺀다.
    못 하면 이미 확인을 통과한 결과를 그대로 쓴다. (결과, 뺀 이유 목록)
    """
    quiz = list(result.get('quiz', []))
    judges = list(result.get('judges', []))
    notes = list(result.get('notes', []))
    essays = list(result.get('essays', []))
    if not (quiz or judges or notes or essays):
        return result, []
    if deadline and time.monotonic() > deadline - QUALITY_MIN_LEFT:
        return result, []
    try:
        flagged = _ask(backend, generator.build_quality_messages(quiz, judges, notes, essays), providers.REVIEW_SCHEMA, generator.parse_review)
    except Exception as error:      # 원문은 로그에 남기지 않는다
        log.error('문제 검수 실패: %s', type(error).__name__)
        return result, []
    drop = {}
    for item in flagged.get('flagged') or []:
        key = str(item.get('id', '')).strip().upper() if isinstance(item, dict) else ''
        why = str(item.get('why', ''))[:80] if isinstance(item, dict) else ''
        if key[:1] in ('B', 'J') and key[1:].isdigit():
            drop.setdefault((key[0], int(key[1:])), why)
        elif key[:1] == 'Q' and key[1:].isdigit():
            drop.setdefault(('Q', int(key[1:])), why)
        elif key[:1] == 'N' and re.fullmatch(r'N\d+\.\d+', key):
            a, b = key[1:].split('.')
            drop.setdefault(('N', int(a), int(b)), why)
    reasons = []

    def keep(items, kind, name):
        out = []
        for n, q in enumerate(items, 1):
            if (kind, n) in drop:
                reasons.append(f'{name} 검수에서 뺌: {drop[(kind, n)]}')
            else:
                out.append(q)
        return out

    # 서술형: 문제 단위로, 전체의 3분의 1까지(1개는 항상 가능)이고 2개 밑으로는 줄이지 않는다
    wanted = [n for n in range(1, len(essays) + 1) if ('Q', n) in drop][:max(1, len(essays) // 3)]
    if len(essays) - len(wanted) < min(2, len(essays)):
        wanted = wanted[:max(0, len(essays) - 2)]
    for n in wanted:
        reasons.append(f'서술형 검수에서 뺌: {drop[("Q", n)]}')
    kept_essays = [e for n, e in enumerate(essays, 1) if n not in wanted]

    # 정리: 항목 단위로, 전체 항목의 4분의 1까지(1개는 항상 가능). 항목이 2개 밑이 되면 그 묶음은 두지 않는다
    total = sum(len(b.get('points', [])) for b in notes)
    budget = max(1, total // 4)
    kept_notes = []
    for i, block in enumerate(notes, 1):
        points = []
        for j, p in enumerate(block.get('points', []), 1):
            if ('N', i, j) in drop and budget > 0:
                budget -= 1
                reasons.append(f'정리 검수에서 뺌: {drop[("N", i, j)]}')
            else:
                points.append(p)
        if len(points) == len(block.get('points', [])):
            kept_notes.append(block)
        elif len(points) >= 2:
            kept_notes.append(dict(block, points=points, kind=verify._kind(block.get('kind'), points)))
    return dict(result, quiz=keep(quiz, 'B', '빈칸'), judges=keep(judges, 'J', 'O/X'), notes=kept_notes, essays=kept_essays), reasons


ENRICH_MIN_SENTENCES = 6
ENRICH_MIN_LEFT = 12       # 초. 남은 시간이 이보다 적으면 AI 보충을 하지 않는다


def _ask(backend, messages, schema, parse):
    if getattr(backend, 'schema_aware', False):
        return parse(backend.complete(messages, schema=schema))
    return parse(backend.complete(messages))


def run_enrich(backend, sentences, subject, deadline=None, existing=()):
    """
    AI 보충: 자료에 없는 이유·원리를 풀어 쓴 설명과 심화 서술형을 만들고, 같은 모델이 한 번 더 검수해 지적된 것을 뺀다.
    원문 밖 지식이므로 화면에 '원문 밖 설명'이라고 따로 표시한다. 실패해도 코스 만들기는 계속된다.
    (설명 목록, 심화 서술형 목록, 버린 이유 목록)
    """
    if len(sentences) < ENRICH_MIN_SENTENCES:
        return [], [], []
    if deadline and time.monotonic() > deadline - ENRICH_MIN_LEFT:
        return [], [], ['시간이 모자라 AI 보충을 하지 못함']
    try:
        messages = generator.build_enrich_messages(sentences, subject, verify.MAX_EXPLAINS, verify.MAX_SUPPLEMENT_ESSAYS)
        raw = _ask(backend, messages, providers.ENRICH_SCHEMA, generator.parse_enrich)
    except Exception as error:      # 원문은 로그에 남기지 않는다
        log.error('AI 보충 만들기 실패: %s', type(error).__name__)
        return [], [], ['AI 보충을 만들지 못함']
    explains, essays, rejected = verify.check_enrich(sentences, raw, existing)
    if not explains and not essays:
        return [], [], rejected
    if deadline and time.monotonic() > deadline - 3:
        return [], [], rejected + ['시간이 모자라 검수하지 못해 보충을 내지 않음']
    try:
        flagged = _ask(backend, generator.build_review_messages(sentences, explains, essays), providers.REVIEW_SCHEMA, generator.parse_review)
    except Exception as error:      # 검수를 못 하면 틀린 설명이 나갈 수 있으므로 내지 않는다
        log.error('AI 보충 검수 실패: %s', type(error).__name__)
        return [], [], rejected + ['검수하지 못해 보충을 내지 않음']
    explains, essays, dropped = verify.apply_review(explains, essays, flagged.get('flagged'))
    return explains, essays, rejected + ['검수에서 뺌 ' + d for d in dropped]


def as_list(backend):
    if backend is None:
        return []
    return list(backend) if isinstance(backend, (list, tuple)) else [backend]


MORE_MIN_SENTENCES = 8     # 새 문제를 만들 때 아직 문제로 쓰지 않은 문장이 이보다 적으면 자료 전체를 보낸다
MAX_AVOID = 200            # 이미 낸 문제의 근거 문장을 받는 최대 개수
MAX_AVOID_LENGTH = 400


def unused_sentences(sentences, avoid):
    """이미 문제로 쓴 문장(avoid)을 뺀 문장 목록. 남는 것이 너무 적으면 전체를 그대로 쓴다."""
    taken = {' '.join(str(a).split()) for a in avoid}
    keep = [i for i, s in enumerate(sentences) if ' '.join(s.split()) not in taken]
    if len(keep) < MORE_MIN_SENTENCES:
        return sentences
    return verify.subset(sentences, keep)


def only_new(result, avoid, asked):
    """새 문제 만들기의 결과에서 이미 있는 문제(같은 근거 문장, 비슷한 서술형 질문)를 빼고 문제만 남긴다."""
    taken = {' '.join(str(a).split()) for a in avoid}
    fresh = lambda x: ' '.join(x['sentence'].split()) not in taken
    essays = [e for e in result.get('essays', []) if all(verify.similarity(e['question'], q) < 0.6 for q in asked)]
    return dict(result, notes=[], headlines=[], essays=essays,
                quiz=[q for q in result.get('quiz', []) if fresh(q)], judges=[j for j in result.get('judges', []) if fresh(j)])


def build_course(backends, sentences, material_type, subject, time_budget=None, formulas=(), enrich=False, maths=False, gaps=True,
                 avoid=(), asked=()):
    """
    backends를 앞에서부터 쓰고, 하나도 쓸 만한 결과를 주지 못하면 Kiwi로 만든다.
    기본은 제출한 기술 범위(복습 정리, 빈칸, O/X, 서술형과 원문 확인)만 만들되, 질을 위해 빠진 범위 다시 묻기(gaps),
    고쳐 쓰기, 빈칸 검수는 한다. 계산 문제(maths)와 AI 보충(enrich)은 제출 범위 밖이라 기본으로 끈다.
    avoid(이미 낸 문제의 근거 문장)가 있으면 뒤 복습 회차에 쓸 새 문제를 만든다: 아직 문제로 쓰지 않은 문장 위주로 묻고,
    이미 있는 문제와 겹치는 것은 빼고 문제만 돌려준다.
    """
    started = time.monotonic()
    deadline = started + time_budget if time_budget else None
    more = bool(avoid)
    asked = [str(q) for q in asked][:MAX_AVOID]
    material = unused_sentences(sentences, avoid) if more else sentences
    reason, attempts = '', 0
    # 계산 문제와 AI 보충은 정리·문제 만들기와 겹치지 않으므로 동시에 시작해 기다리는 시간을 줄인다
    pool, math_job, enrich_job = None, None, None
    first = as_list(backends)[:1]
    want_math = maths and (formulas or generator.has_numbers(sentences))
    if first and (want_math or enrich):
        pool = ThreadPoolExecutor(max_workers=2)
        if want_math:
            math_job = pool.submit(run_math, first[0], sentences, list(formulas or ()), subject, deadline)
        if enrich:
            enrich_job = pool.submit(run_enrich, first[0], sentences, subject, deadline)
    for backend in as_list(backends):
        if attempts and deadline and time.monotonic() > deadline:
            break
        result, reason, tried = run_model(backend, material, material_type, subject, deadline)
        attempts += tried
        if result:
            gap_added = gap_regions = 0
            if gaps and not more:
                result, gap_added, gap_regions = fill_gaps(backend, result, material, material_type, subject, deadline)
            result, repaired = run_repair(backend, result, material, subject, deadline)
            result = verify.tidy(result)
            result, composed = verify.compose_answers(result)
            result, code_judges = verify.add_code_judges(result, material)
            result, dropped_quality = run_quality(backend, result, deadline)
            if more:
                result, added = only_new(result, avoid, asked), {'headlines': 0, 'quiz': 0}
            else:
                result, added = verify.top_up(result, sentences)
            total, copied = verify.copy_stats(result)
            maths_out, rejected_m, explains, extra, rejected_x = [], [], [], [], []
            if math_job is not None and backend is first[0]:
                maths_out, rejected_m = math_job.result()
            elif want_math:
                maths_out, rejected_m = run_math(backend, sentences, list(formulas or ()), subject, deadline)
            if enrich_job is not None and backend is first[0]:
                explains, extra, rejected_x = enrich_job.result()
            elif enrich:
                explains, extra, rejected_x = run_enrich(backend, sentences, subject, deadline)
            questions = [e['question'] for e in result.get('essays', [])] + asked
            extra = [e for e in extra if all(verify.similarity(e['question'], q) < 0.6 for q in questions)]
            if pool:
                pool.shutdown(wait=False)
            result = dict(result, rejected=dict(result['rejected'], maths=rejected_m, enrich=rejected_x, quality=dropped_quality))
            return {'ok': True, 'mode': 'ai', 'model': backend.name, 'attempts': attempts, 'topped_up': added, 'code_judges': code_judges, 'repaired': repaired, 'composed_answers': composed, 'gap_regions': gap_regions, 'gap_added': gap_added,
                    'note_points': total, 'note_copied': copied, 'maths': maths_out, 'explains': explains, 'extra_essays': extra, 'more': more,
                    'ms': int((time.monotonic() - started) * 1000), **result}
    if pool:
        pool.shutdown(wait=False)
    if more:
        # 새 문제를 AI로 만들지 못했으면 아무것도 더하지 않는다 (규칙 방식 빈칸은 맥락이 없어 뒤 회차에 넣지 않는다)
        return {'ok': True, 'mode': 'kiwi', 'model': '', 'fallback': reason or 'model_error', 'attempts': attempts, 'more': True,
                'maths': [], 'explains': [], 'extra_essays': [], 'headlines': [], 'notes': [], 'quiz': [], 'essays': [], 'judges': [],
                'rejected': {}, 'ms': int((time.monotonic() - started) * 1000)}
    return {'ok': True, 'mode': 'kiwi', 'model': '', 'fallback': reason, 'attempts': attempts, 'maths': [], 'explains': [], 'extra_essays': [],
            'ms': int((time.monotonic() - started) * 1000), **verify.kiwi_course(sentences)}


class FreshFiles(StaticFiles):
    """웹앱 파일은 쓸 때마다 바뀌었는지 확인하게 한다. 예전 스크립트가 새 화면과 섞이지 않게."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers['Cache-Control'] = 'no-cache'
        return response


def create_app(backend=None, access_code=None, origins=None, serve_web=True,
               open_access=False, serverless=False, daily_limit=400, daily_per_client=40, trust_proxy=False,
               vision_limit=300, vision_per_client=40):
    """
    backend: complete(messages)->str 를 가진 객체나 그 목록. 없으면 Kiwi만 쓴다.
    open_access: 접근 코드 없이 AI를 쓴다. serverless: 한 번의 요청으로 결과를 돌려준다.
    trust_proxy: 앞단(Vercel)이 알려 주는 접속 주소를 쓴다. 앞단이 없으면 누구나 꾸밀 수 있어 쓰지 않는다.
    """
    app = FastAPI(title='ReCourse', docs_url=None, redoc_url=None, openapi_url=None)
    # 계속 켜 두는 서버는 어디서든 부를 수 있게 하고, 코드 없이 여는 서버는 같은 주소에서만 부르게 한다
    allowed = list(origins) if origins else ([] if open_access or serverless else ['*'])
    app.add_middleware(
        CORSMiddleware, allow_origins=allowed, allow_methods=['GET', 'POST'],
        allow_headers=['Content-Type', 'ngrok-skip-browser-warning'])

    nlp.kiwi()    # 첫 요청이 느리지 않게 Kiwi를 미리 불러온다

    if access_code and len(access_code) < MIN_CODE:
        raise ValueError(f'접근 코드는 {MIN_CODE}자 이상이어야 합니다.')
    if open_access:
        access_code = None
    # AI 모델은 접근 코드가 있거나, 코드 없이 열겠다고 정한 경우에만 쓴다
    models = as_list(backend) if access_code or open_access else []
    # API는 대기 시간이 정해져 있다. Colab에서 직접 돌리는 모델은 몇 분이 걸려도 기다린다
    budget = TIME_BUDGET if models and all(getattr(m, 'service', None) for m in models) else None
    quota = Quota(OPEN_PER_MINUTE, daily_per_client, daily_limit) if open_access else None
    # 쪽 그림은 한 쪽마다 한 번 부르므로 코스 만들기와 따로 센다 (그림 입력이 글보다 비싸다)
    seeing_quota = Quota(VISION_PER_MINUTE, vision_per_client, vision_limit) if open_access else None

    accepted, failed, grading = Window(RATE_LIMIT), Window(FAIL_LIMIT), Window(RATE_LIMIT)
    seeing = Window(VISION_PER_MINUTE)
    jobs, jobs_lock = {}, threading.Lock()
    running = threading.BoundedSemaphore(MAX_WAITING)
    sequence = itertools.count()      # 접수 순번 (Windows에서는 시각이 같게 찍힐 수 있다)
    worker = ThreadPoolExecutor(max_workers=1)    # GPU는 한 번에 한 작업만
    app.state.jobs, app.state.worker = jobs, worker

    def reply(status, body):
        return JSONResponse(body, status_code=status, headers={'Cache-Control': 'no-store'})

    def client_of(request):
        if trust_proxy:
            address = request.headers.get('x-real-ip') or request.headers.get('x-forwarded-for', '').split(',')[0].strip()
            if address:
                return address
        return request.client.host if request.client else ''

    def other_site(request):
        """다른 웹사이트의 화면이 보낸 요청인가 (브라우저가 붙이는 Origin으로 확인)."""
        origin = request.headers.get('origin')
        if not origin or origin in allowed:
            return False
        return urlsplit(origin).netloc != request.headers.get('host')

    def create(sentences, material_type, subject, use_ai, formulas=(), avoid=(), asked=()):
        result = build_course(models if use_ai else [], sentences, material_type, subject, budget, formulas, avoid=avoid, asked=asked)
        if models and not use_ai:
            result['fallback'] = 'quota'
        return result

    def drop_old():
        now = time.monotonic()
        for key in [k for k, j in jobs.items() if j['finished'] and now - j['finished'] > JOB_TTL]:
            del jobs[key]

    def work(job_id, sentences, material_type, subject, use_ai, formulas=(), avoid=(), asked=()):
        with jobs_lock:
            jobs[job_id]['status'] = 'running'
        try:
            result = create(sentences, material_type, subject, use_ai, formulas, avoid, asked)
        except Exception as error:
            log.error('생성 작업 실패: %s', type(error).__name__)
            result = {'ok': False, 'error': 'server_error'}
        with jobs_lock:
            jobs[job_id].update(status='done', result=result, finished=time.monotonic())

    @app.get('/api/health')
    def health():
        return reply(200, {'ok': True, 'backend': 'ai' if models else 'kiwi',
                           'model': ' → '.join(m.name for m in models),
                           'services': [m.service for m in models if getattr(m, 'service', None)],
                           'needs_code': bool(access_code)})

    async def read_limited(request, limit):
        """길이 정보가 없거나 틀려도, 정한 크기를 넘으면 읽기를 멈춘다."""
        chunks, size = [], 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                return None
            chunks.append(chunk)
        return b''.join(chunks)

    async def read_body(request, limit=MAX_BODY):
        """요청 본문 확인(출처, 크기, JSON, 접근 코드). (본문, None) 또는 (None, 거절 응답)"""
        if quota and other_site(request):
            return None, reply(403, {'ok': False, 'error': 'bad_origin'})
        raw = await read_limited(request, limit)
        if raw is None:
            return None, reply(413, {'ok': False, 'error': 'too_large'})
        try:
            body = json.loads(raw.decode('utf-8'))
        except (ValueError, RecursionError):
            return None, reply(400, {'ok': False, 'error': 'bad_json'})
        if not isinstance(body, dict):
            return None, reply(400, {'ok': False, 'error': 'bad_json'})
        if access_code:
            if failed.full():
                return None, reply(429, {'ok': False, 'error': 'locked'})
            if not hmac.compare_digest(str(body.get('code') or '').encode(), access_code.encode()):
                failed.add()
                return None, reply(401, {'ok': False, 'error': 'bad_code'})
        return body, None

    @app.post('/api/generate')
    async def generate(request: Request):
        body, refused = await read_body(request)
        if refused:
            return refused

        subject = ' '.join(str(body.get('subject') or '').split())[:40]
        material_type = body.get('type')
        material = body.get('material')
        material = material.strip() if isinstance(material, str) else ''
        if not isinstance(material_type, str) or material_type not in generator.TYPE_GUIDE \
                or not MIN_MATERIAL <= len(material) <= MAX_MATERIAL:
            return reply(400, {'ok': False, 'error': 'bad_input'})
        sentences = verify.split_sentences(material)
        if not sentences:
            return reply(400, {'ok': False, 'error': 'bad_input'})
        formulas = verify.extract_formulas(material)
        # 뒤 복습 회차의 새 문제: 이미 낸 문제의 근거 문장(avoid)과 서술형 질문(asked)
        def texts(name):
            value = body.get(name)
            if not isinstance(value, list):
                return []
            return [' '.join(str(v).split())[:MAX_AVOID_LENGTH] for v in value[:MAX_AVOID] if isinstance(v, str) and v.strip()]
        avoid, asked = texts('avoid'), texts('asked')

        client = client_of(request)
        if quota:
            if quota.too_fast(client):
                return reply(429, {'ok': False, 'error': 'rate_limited'})
        elif accepted.full():
            return reply(429, {'ok': False, 'error': 'rate_limited'})
        # 오늘 한도를 넘으면 거절하지 않고, 비용이 들지 않는 Kiwi로 만든다 (새 문제 만들기는 아무것도 더하지 않는다)
        use_ai = bool(models) and (not quota or quota.take(client))

        if serverless:
            if not running.acquire(blocking=False):
                return reply(429, {'ok': False, 'error': 'busy'})
            try:
                result = await run_in_threadpool(create, sentences, material_type, subject, use_ai, formulas, avoid, asked)
            except Exception as error:
                log.error('생성 실패: %s', type(error).__name__)
                return reply(500, {'ok': False, 'error': 'server_error'})
            finally:
                running.release()
            return reply(200, result)

        with jobs_lock:
            drop_old()
            if sum(1 for j in jobs.values() if j['status'] != 'done') >= MAX_WAITING:
                return reply(429, {'ok': False, 'error': 'busy'})
            job_id = secrets.token_urlsafe(16)      # 추측할 수 없는 번호라 결과 확인에는 코드가 필요 없다
            jobs[job_id] = {'status': 'queued', 'result': None, 'finished': 0, 'order': next(sequence)}
        accepted.add()
        worker.submit(work, job_id, sentences, material_type, subject, use_ai, formulas, avoid, asked)
        return reply(202, {'ok': True, 'job': job_id})

    @app.post('/api/grade')
    async def grade(request: Request):
        """서술형 첨삭. 내 답을 AI에게 보내 채점 항목별로 확인한다 (grader.py). 답은 저장하지 않는다."""
        body, refused = await read_body(request)
        if refused:
            return refused
        given = grader.clean_input(body.get('question'), body.get('items'), body.get('answer'))
        if not given:
            return reply(400, {'ok': False, 'error': 'bad_input'})
        if not models:
            return reply(200, {'ok': False, 'error': 'no_ai'})
        client = client_of(request)
        if quota:
            if quota.too_fast(client):
                return reply(429, {'ok': False, 'error': 'rate_limited'})
        elif grading.full():
            return reply(429, {'ok': False, 'error': 'rate_limited'})
        # 오늘 한도를 넘으면 첨삭을 받을 수 없다. 이때도 직접 표시해 채점할 수 있다
        if quota and not quota.take(client):
            return reply(200, {'ok': False, 'error': 'quota'})
        grading.add()
        if not running.acquire(blocking=False):
            return reply(429, {'ok': False, 'error': 'busy'})
        try:
            result = await run_in_threadpool(grader.grade, models, *given)
        except Exception as error:
            log.error('첨삭 실패: %s', type(error).__name__)
            return reply(500, {'ok': False, 'error': 'server_error'})
        finally:
            running.release()
        if not result:
            return reply(200, {'ok': False, 'error': 'model_error'})
        return reply(200, {'ok': True, **result})

    @app.post('/api/vision')
    async def see(request: Request):
        """PDF 한 쪽의 그림·그래프·표·수식을 글로 옮긴다 (vision.py). 그림은 저장하지 않는다. 쓰인 토큰 수를 알려 준다."""
        body, refused = await read_body(request, MAX_VISION_BODY)
        if refused:
            return refused
        given = vision.clean_input(body.get('page'), body.get('image'))
        if not given:
            return reply(400, {'ok': False, 'error': 'bad_input'})
        if not any(hasattr(m, 'see') for m in models):
            return reply(200, {'ok': False, 'error': 'no_vision'})
        client = client_of(request)
        if seeing_quota:
            if seeing_quota.too_fast(client):
                return reply(429, {'ok': False, 'error': 'rate_limited'})
        elif seeing.full():
            return reply(429, {'ok': False, 'error': 'rate_limited'})
        if seeing_quota and not seeing_quota.take(client):
            return reply(200, {'ok': False, 'error': 'quota'})
        seeing.add()
        if not running.acquire(blocking=False):
            return reply(429, {'ok': False, 'error': 'busy'})
        try:
            result, why = await run_in_threadpool(vision.read_page, models, *given)
        except Exception as error:
            log.error('그림 읽기 실패: %s', type(error).__name__)
            return reply(500, {'ok': False, 'error': 'server_error'})
        finally:
            running.release()
        if not result:
            return reply(200, {'ok': False, 'error': why})
        return reply(200, {'ok': True, **result})

    @app.get('/api/jobs/{job_id}')
    def job_status(job_id: str):
        with jobs_lock:
            drop_old()
            job = jobs.get(job_id)
            if not job:
                return reply(404, {'ok': False, 'error': 'no_job'})
            ahead = sum(1 for j in jobs.values() if j['status'] != 'done' and j['order'] < job['order'])
            return reply(200, {'ok': True, 'status': job['status'], 'ahead': ahead, 'result': job['result']})

    if serve_web and PUBLIC.is_dir():
        app.mount('/', FreshFiles(directory=PUBLIC, html=True), name='web')
    elif serverless and PUBLIC.is_dir():
        # 화면 파일은 Vercel이 직접 내보낸다. 첫 주소만 함수에 올 수 있어 index.html을 돌려준다
        @app.get('/')
        def home():
            return FileResponse(PUBLIC / 'index.html', headers={'Cache-Control': 'no-cache'})
    return app


def create_app_from_env(env=None):
    """uvicorn server.app:create_app_from_env --factory"""
    env = os.environ if env is None else env

    def value(name):
        return (env.get(name) or '').strip()

    def number(name, default):
        try:
            return max(0, int(value(name) or default))
        except ValueError:
            return default

    on_vercel = bool(value('VERCEL'))
    backends = providers.from_env(env)
    if value('RECOURSE_MODEL'):
        backends.insert(0, generator.HFBackend(value('RECOURSE_MODEL')))
    return create_app(
        backend=backends, access_code=value('APP_ACCESS_CODE') or None,
        origins=[o.strip() for o in value('RECOURSE_ORIGINS').split(',') if o.strip()],
        open_access=value('OPEN_ACCESS') == '1', serverless=on_vercel or value('RECOURSE_SERVERLESS') == '1',
        serve_web=not on_vercel, trust_proxy=on_vercel,
        daily_limit=number('DAILY_LIMIT', 400), daily_per_client=number('DAILY_PER_CLIENT', 40))
