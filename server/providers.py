"""
API 키로 AI 모델을 부른다. 환경 변수에 키가 있는 것만 만든다.
키는 이 파일이 환경 변수에서 읽기만 하며, 코드·로그·응답에는 넣지 않는다.

  GEMINI_API_KEY      Gemini API (무료 요금제는 보낸 내용을 Google이 제품 개선에 쓴다)
  HF_TOKEN            Hugging Face Inference Providers (공개 LLM)
  ANTHROPIC_API_KEY   Claude API
  LLM_ORDER           시도하는 순서. 기본 "claude,gemini,huggingface" (앞의 것이 실패하면 다음 것)
  GEMINI_MODEL        기본 gemini-3.5-flash-lite
  HF_MODEL            기본 Qwen/Qwen3.5-9B
  CLAUDE_MODEL        기본 claude-haiku-5-5
  CLAUDE_EFFORT       Claude가 들이는 생각의 정도. 기본 low. 비우면 모델 기본값
"""
import logging
import os
import re

import httpx

log = logging.getLogger('recourse')

HF_URL = 'https://router.huggingface.co/v1/chat/completions'
HF_DEFAULT_MODEL = 'Qwen/Qwen3.5-9B'
# Gemini의 OpenAI 호환 주소. 모델과 요청 형식은 2026-12-01 공식 문서(ai.google.dev/gemini-api/docs/openai, /pricing)에서 확인
GEMINI_URL = 'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions'
# 2026-12-01 실제 키 점검: 3.8 Flash는 50초 안에 답이 없었고(자료 1개, 한 번), 3.5 Flash-Lite는 5개 모두 성공(평균 2.6초)
GEMINI_DEFAULT_MODEL = 'gemini-3.5-flash-lite'
# 2026-12-04 사용자 결정(일관성): AI에 따라 결과의 질이 흔들리지 않게 Haiku를 먼저 쓰고, 실패하면 무료 Gemini. 무료를 먼저 쓰려면 LLM_ORDER=gemini,claude
CLAUDE_DEFAULT_MODEL = 'claude-haiku-5-5'
DEFAULT_ORDER = 'claude,gemini,huggingface'
# 서버 함수의 실행 시간 안에 끝나도록 한 번 기다리는 시간(초)을 정한다
HF_TIMEOUT = 40
GEMINI_TIMEOUT = 50
GEMINI_MAX_TOKENS = 12000     # 생각 과정에 쓰는 토큰도 여기에 들어간다 (Gemini 3·4는 생각을 끌 수 없다)
CLAUDE_TIMEOUT = 50
CLAUDE_MAX_TOKENS = 8000      # 생각 과정에 쓰는 토큰도 여기에 들어간다
CLAUDE_SEE_TOKENS = 1500      # 쪽 그림 하나를 글로 옮기는 답의 길이 (항목 6개 x 200자 + 생각)
HF_MAX_TOKENS = 6000

# 거절됐을 때 서버가 다른 모델로 이어서 답하는 설정(fallbacks)을 받는 모델
FALLBACK_BETA = 'server-side-fallback-2026-07-01'
FALLBACK_MODELS = ('claude-opus-5-5', 'claude-opus-5', 'claude-sonnet-5-5', 'claude-fable-5-2', 'claude-fable-5-1')


def _array_of(properties):
    return {'type': 'array', 'items': {
        'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}}


def _object(properties):
    return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}


_TEXT = {'type': 'string'}
_REFS = {'type': 'array', 'items': {'type': 'integer'}}
_POINTS = _array_of({'text': _TEXT, 'refs': _REFS})
_NOTE_POINTS = _array_of({'label': _TEXT, 'text': _TEXT, 'refs': _REFS})

# Claude와 Gemini는 이 모양의 JSON으로만 답하게 정할 수 있다
SCHEMA = _object({
    'notes': _array_of({'title': _TEXT, 'kind': {'type': 'string', 'enum': ['list', 'compare', 'cause', 'steps']},
                        'summary': _object({'text': _TEXT, 'refs': _REFS}), 'points': _NOTE_POINTS}),
    'essays': _array_of({'type': {'type': 'string', 'enum': ['explain', 'compare', 'argument', 'process']},
                         'question': _TEXT, 'items': _POINTS, 'answer': _object({'text': _TEXT, 'refs': _REFS})}),
    'quizzes': _array_of({'sentence_no': {'type': 'integer'}, 'answer': _TEXT}),
    'judges': _array_of({'ref': {'type': 'integer'}, 'statement': _TEXT, 'truth': {'type': 'boolean'}}),
})


# 계산 문제만 따로 쓰게 할 때의 답 모양
MATH_SCHEMA = _object({
    'maths': _array_of({'formula_no': {'type': 'integer'}, 'refs': _REFS, 'question': _TEXT, 'expr': _TEXT,
                        'answer': {'type': 'number'}, 'unit': _TEXT,
                        'steps': _array_of({'label': _TEXT, 'expr': _TEXT})}),
})


# AI 보충(원문에 없는 설명과 심화 서술형)과 그 검수의 답 모양
ENRICH_SCHEMA = _object({
    'explains': _array_of({'title': _TEXT, 'text': _TEXT, 'refs': _REFS}),
    'essays': _array_of({'type': {'type': 'string', 'enum': ['explain', 'compare', 'argument', 'process']},
                         'question': _TEXT, 'items': {'type': 'array', 'items': _TEXT}, 'answer': _TEXT, 'refs': _REFS}),
})
REVIEW_SCHEMA = _object({'flagged': _array_of({'id': _TEXT, 'why': _TEXT})})


# 빠진 O/X, 서술형 모범 답안, 정리 요약만 다시 쓰게 할 때의 답 모양
REPAIR_SCHEMA = _object({
    'judges': _array_of({'ref': {'type': 'integer'}, 'statement': _TEXT, 'truth': {'type': 'boolean'}}),
    'answers': _array_of({'no': {'type': 'integer'}, 'answer': _object({'text': _TEXT, 'refs': _REFS})}),
    'summaries': _array_of({'no': {'type': 'integer'}, 'summary': _object({'text': _TEXT, 'refs': _REFS})}),
})


class ProviderError(Exception):
    """API가 쓸 수 있는 답을 주지 못했다. 이유만 담고 요청 내용은 담지 않는다."""


def error_message(response, secret):
    """
    API가 보낸 오류 설명 한 줄. 원인(키, 한도, 크레딧)을 알 수 있게 기록에 남긴다.
    키가 섞여 있으면 가리고, 길이를 제한한다. 읽을 수 없으면 빈 글자.
    """
    try:
        body = response.json()
        if isinstance(body, list):      # Gemini의 OpenAI 호환 주소는 목록으로 감싸 보낸다
            body = body[0]
        error = body['error']
        text = error if isinstance(error, str) else error['message']
    except Exception:
        return ''
    text = ' '.join(str(text).split())
    if secret:
        text = text.replace(secret, '(키)')
    return re.sub(r'(AIza|AQ\.|hf_|sk-ant-)[A-Za-z0-9_\-.]{8,}', '(키)', text)[:200]


class ClaudeBackend:
    service = 'Anthropic'

    def __init__(self, model=CLAUDE_DEFAULT_MODEL, effort='low', client=None, api_key=None):
        if client is None:
            import anthropic
            # api_key가 없으면 SDK가 환경 변수 ANTHROPIC_API_KEY를 읽는다. 환경 변수 딕셔너리로 키를 넘기는 경우(tools/run_with_ai.py)는 직접 준다
            client = anthropic.Anthropic(api_key=api_key or None, timeout=CLAUDE_TIMEOUT, max_retries=0)
        self.name, self.effort, self.client = model, effort, client

    schema_aware = True      # complete()가 schema를 받는다 (계산 문제를 따로 쓰게 할 때)

    def complete(self, messages, schema=None):
        system = '\n\n'.join(m['content'] for m in messages if m['role'] == 'system')
        output = {'format': {'type': 'json_schema', 'schema': schema or SCHEMA}}
        if self.effort:
            output['effort'] = self.effort
        request = {
            # 같은 지시문을 호출마다 다시 보내므로 캐시해 두면 다음 호출에서 입력 값이 크게 줄어든다 (읽기는 일반 입력의 10분의 1)
            'model': self.name, 'max_tokens': CLAUDE_MAX_TOKENS, 'system': [{'type': 'text', 'text': system, 'cache_control': {'type': 'ephemeral'}}],
            'messages': [m for m in messages if m['role'] != 'system'], 'output_config': output,
        }
        response = self._create(request)
        # 길이 제한에 걸려 끊긴 답은 generator.parse_json이 끝까지 쓰인 항목만 건진다
        text = ''.join(block.text for block in response.content if block.type == 'text')
        if not text.strip() and response.stop_reason == 'max_tokens':
            raise ProviderError('max_tokens')      # 생각(CLAUDE_EFFORT를 높게 둔 경우)에 토큰을 다 써서 글이 비었다
        return text

    def _create(self, request):
        if self.name in FALLBACK_MODELS:
            response = self.client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks='default', **request)
        else:
            response = self.client.messages.create(**request)
        if response.stop_reason == 'refusal':
            raise ProviderError('refusal')
        return response

    def see(self, system, instruction, image, schema):
        """
        그림(base64 JPEG) 한 장을 보고 schema 모양의 JSON 글로 답한다. (글, {'input': 입력 토큰, 'output': 출력 토큰})
        토큰 수는 API가 알려 준 값이다.
        """
        output = {'format': {'type': 'json_schema', 'schema': schema}}
        if self.effort:
            output['effort'] = self.effort
        content = [{'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': image}},
                   {'type': 'text', 'text': instruction}]
        response = self._create({
            'model': self.name, 'max_tokens': CLAUDE_SEE_TOKENS, 'system': system,
            'messages': [{'role': 'user', 'content': content}], 'output_config': output,
        })
        usage = getattr(response, 'usage', None)
        tokens = {'input': int(getattr(usage, 'input_tokens', 0) or 0), 'output': int(getattr(usage, 'output_tokens', 0) or 0)}
        return ''.join(block.text for block in response.content if block.type == 'text'), tokens


class HFApiBackend:
    service = 'Hugging Face'

    def __init__(self, token, model=HF_DEFAULT_MODEL, post=None):
        self.name, self._token, self._post = model, token, post or httpx.post

    def complete(self, messages):
        body = {'model': self.name, 'messages': messages, 'max_tokens': HF_MAX_TOKENS, 'temperature': 0,
                'chat_template_kwargs': {'enable_thinking': False}}     # 생각 과정을 길게 쓰는 모델은 끈다
        response = self._send(body)
        if response.status_code == 400:
            # 이 설정을 받지 않는 제공 업체도 있어 빼고 한 번 더 보낸다
            del body['chat_template_kwargs']
            response = self._send(body)
        if response.status_code != 200:
            log.error('Hugging Face 응답 코드: %s %s', response.status_code, error_message(response, self._token))
            raise ProviderError(f'http_{response.status_code}')
        try:
            text = response.json()['choices'][0]['message']['content'] or ''
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise ProviderError('bad_response') from error
        text = re.sub(r'<think>.*?</think>', '', text, flags=re.S).strip()
        if not text:
            raise ProviderError('empty')
        return text

    def _send(self, body):
        return self._post(HF_URL, json=body, headers={'Authorization': f'Bearer {self._token}'}, timeout=HF_TIMEOUT)


class GeminiBackend:
    service = 'Google'

    def __init__(self, key, model=GEMINI_DEFAULT_MODEL, post=None):
        self.name, self._key, self._post = model, key, post or httpx.post

    schema_aware = True

    def complete(self, messages, schema=None):
        body = {
            'model': self.name, 'messages': messages, 'max_tokens': GEMINI_MAX_TOKENS,
            'reasoning_effort': 'low',
            'response_format': {'type': 'json_schema', 'json_schema': {'name': 'course', 'schema': schema or SCHEMA, 'strict': True}},
        }
        response = self._send(body)
        if response.status_code == 400:
            # 모델이 이 설정들을 받지 않으면 빼고 한 번 더 보낸다. 답의 모양은 generator.parse_json이 확인한다
            del body['reasoning_effort'], body['response_format']
            response = self._send(body)
        if response.status_code != 200:
            log.error('Gemini 응답 코드: %s %s', response.status_code, error_message(response, self._key))
            raise ProviderError(f'http_{response.status_code}')
        try:
            text = response.json()['choices'][0]['message'].get('content') or ''
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
            raise ProviderError('bad_response') from error
        if not text.strip():
            raise ProviderError('empty')
        return text.strip()

    def _send(self, body):
        # 키는 주소가 아니라 머리글에만 넣는다 (주소는 서버 기록에 남을 수 있다)
        return self._post(GEMINI_URL, json=body, headers={'Authorization': f'Bearer {self._key}'}, timeout=GEMINI_TIMEOUT)


def from_env(env=None):
    """환경 변수에 키가 있는 모델들을 LLM_ORDER 순서로 만든다."""
    env = os.environ if env is None else env

    def value(name, default=''):
        return (env.get(name) or '').strip() or default

    makers = {}
    if value('GEMINI_API_KEY'):
        makers['gemini'] = lambda: GeminiBackend(value('GEMINI_API_KEY'), value('GEMINI_MODEL', GEMINI_DEFAULT_MODEL))
    if value('HF_TOKEN'):
        makers['huggingface'] = lambda: HFApiBackend(value('HF_TOKEN'), value('HF_MODEL', HF_DEFAULT_MODEL))
    if value('ANTHROPIC_API_KEY'):
        effort = env.get('CLAUDE_EFFORT', 'low').strip()
        makers['claude'] = lambda: ClaudeBackend(value('CLAUDE_MODEL', CLAUDE_DEFAULT_MODEL), effort, api_key=value('ANTHROPIC_API_KEY'))
    order = [name.strip().lower() for name in value('LLM_ORDER', DEFAULT_ORDER).split(',')]
    out = []
    for name in dict.fromkeys(order):
        if name in makers:
            try:
                out.append(makers[name]())
            except Exception as error:      # 하나가 준비되지 않아도 나머지와 Kiwi로 동작한다
                log.error('모델 준비 실패(%s): %s', name, type(error).__name__)
    return out
