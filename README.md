# 리코스 (ReCourse)

시험일과 강의 자료(PDF나 글)를 넣으면 시험날까지의 복습 일정, 복습 정리, 문제(O/X·빈칸·서술형)를 만들어 주는 복습 웹앱이다. 앱이 정해 준 날에 문제부터 풀고, 틀린 부분의 정리만 다시 본다.

| | 주소 |
|---|---|
| 서비스 (화면, Netlify) | https://recourse-review.netlify.app |
| 서버 (FastAPI, Vercel) | https://recourse-app.vercel.app (같은 화면도 열린다. 홍보 게시물에 건 주소. 상태 확인: `/api/health`) |
| 이용 기록 (Google Sheets) | https://docs.google.com/spreadsheets/d/1tw862CgvsLN_NASdnmKxftPfzxA8FXnK3u8BcOVJhRQ/edit |

## 1. 바로 써 보기 (설치와 키가 필요 없다)
1. 서비스 주소를 연다. 처음 열면 사용법 4장이 나온다. 넘기거나 `건너뛰기`를 누르고, 나중에 오늘 화면의 `사용법 보기`로 다시 볼 수 있다.
2. **샘플로 먼저 보기:** `샘플 단원으로 먼저 풀어 보기`를 누르면 과목 2개·단원 6개가 들어간 예시가 생긴다. `복습 시작`으로 문제를 풀고, 틀린 부분 다시 보기와 `일정` 탭의 달력까지 볼 수 있다. 다 보면 `샘플 지우기`.
3. **내 자료로 만들기**
   1. `과목 만들기` → 과목명과 목표일(시험일)을 넣는다. 목표일을 고르면 복습 날짜가 바로 보인다.
   2. 이번에 공부한 단원의 PDF를 불러오거나 글을 붙여넣는다. 긴 자료는 자동으로 나눠서 만든다(한 번에 100,000자까지).
   3. `단원 만들기`를 누르면 30~60초 뒤 코스 지도, 복습 날짜, 만든 정리와 문제가 나온다.
4. **복습하는 날:** 오늘 화면 맨 위의 `복습 시작` → (첫 회차는 정리를 먼저 훑어볼 수 있다) → 문제 10개(O/X·빈칸·서술형) → 틀린 부분의 정리만 다시 보기 → 틀린 문제 다시 풀기. 서술형은 답을 떠올리거나 적은 뒤 `채점 기준 보기`에서 내 답에 있는 항목에 표시한다.
5. **그 밖의 기능**
   - 과목 화면의 `+ 단원 추가`로 다음 단원을 붙인다.
   - 단원을 누르면 `정리 보기`와 `문제 다시 보기`(정답과 근거 원문)가 있다.
   - 복습을 놓치면 `남은 일정 다시 짜기`.
   - 정리와 문제 없이 일정만 저장됐으면(연결이 끊긴 경우) 단원에서 `문제 만들기`로 다시 만든다.
   - 휴대폰에서는 브라우저 메뉴의 `홈 화면에 추가`로 앱처럼 설치한다(PWA).

알아 둘 점
- 로그인이 없고, 코스와 기록은 **그 브라우저에만** 저장된다. 다른 기기로 옮기려면 설정의 `백업 파일 저장`과 불러오기를 쓴다. 카카오톡·인스타그램 안의 브라우저는 저장 공간이 따로다.
- AI는 코스를 만들 때만 부른다. 한 접속 주소는 하루 40번까지 쓸 수 있다(자료 조각 하나에 1번).
- 넣은 자료는 서버를 거쳐 AI(Claude)로 보내진다. 밖으로 보내면 안 되는 자료는 넣지 않는다.

## 2. 내 컴퓨터에서 실행하기
필요: Python 3.11 또는 3.12(확인한 버전). 웹 시험을 돌릴 때만 Node.js 18 이상. 아래 명령은 모두 저장소를 받은 폴더에서 실행한다.

Python이 없으면 https://www.python.org/downloads/ 에서 설치한다(Windows는 설치 첫 화면에서 `Add python.exe to PATH`를 체크). git이 없으면 GitHub 저장소 화면의 `Code → Download ZIP`으로 받아 압축을 풀고, 아래 `git clone` 줄 대신 그 폴더에서 PowerShell(또는 터미널)을 연다.

**Windows (PowerShell)**
1. 받기와 설치
```powershell
git clone https://github.com/jiyunjung0/recourse-app.git
```
```powershell
cd recourse-app
```
```powershell
python -m pip install -r requirements.txt
```
2. 환경변수를 넣고 서버를 켠다 (`키` 자리에 Claude API 키)
```powershell
$env:OPEN_ACCESS = '1'; $env:ANTHROPIC_API_KEY = '키'; $env:CLAUDE_MODEL = 'claude-sonnet-5-5'
```
```powershell
python -m uvicorn server.app:create_app_from_env --factory --port 8788
```

**macOS·Linux (터미널)**
```bash
git clone https://github.com/jiyunjung0/recourse-app.git && cd recourse-app
python3 -m venv .venv && source .venv/bin/activate
python3 -m pip install -r requirements.txt
export OPEN_ACCESS=1 ANTHROPIC_API_KEY='키' CLAUDE_MODEL=claude-sonnet-5-5
python3 -m uvicorn server.app:create_app_from_env --factory --port 8788
```

3. 브라우저에서 http://localhost:8788 을 연다. 화면과 서버가 같은 주소에서 열린다. 1번 "바로 써 보기"와 똑같이 쓰면 된다.
4. 잘 켜졌는지: http://localhost:8788/api/health 에서 `"backend":"ai"`가 나오면 AI가 연결된 것이다(키 없이 켜면 `"kiwi"`). 단원을 만들었는데 "문제는 아직 만들지 못했지만 복습 일정은 먼저 잡았습니다"가 나오면 키가 틀린 것이다(서버 창에 `AuthenticationError`가 찍힌다).
5. 끌 때는 서버 창에서 `Ctrl+C`. 다시 켤 때 새 창이면 2번 환경변수부터 다시 넣는다.

- 키 없이 켜도 샘플 체험과 화면은 그대로 쓸 수 있다. 다만 새 자료로 정리와 문제는 만들지 않고 복습 일정만 잡는다(AI 없이 만든 낮은 품질의 문제는 내지 않기로 했다).
- 이 컴퓨터(localhost)에서 연 접속은 이용 기록 시트에 남기지 않는다.

### 환경변수
| 이름 | 값 | 설명 |
|---|---|---|
| `OPEN_ACCESS` | `1` | 접근 코드 없이 누구나 AI를 쓴다. 한 접속 주소는 1분 15번, 하루 40번 |
| `ANTHROPIC_API_KEY` | 본인 키 | Claude API 키. 없으면 AI를 부르지 않는다 |
| `CLAUDE_MODEL` | `claude-sonnet-5-5` | 이 서비스가 쓰는 모델(Sonnet 5.5). 꼭 이 값으로 넣는다. 비워 두면 코드 기본값인 더 싼 모델(Haiku 5.5)로 돌아간다 |
| `GEMINI_API_KEY` | (선택) | Claude 호출이 실패할 때 쓰는 Gemini 3.5 Flash-Lite |
| `RECOURSE_ORIGINS` | (선택) | 화면을 다른 주소(Netlify)에 둘 때 서버가 받아 줄 화면 주소. 쉼표로 구분 |
| `DAILY_LIMIT`, `DAILY_PER_CLIENT` | (선택) | 서버 하루 총 횟수(기본 400), 접속 주소별 횟수(기본 40) |

키는 코드와 저장소에 넣지 않는다. 키에는 Claude Console에서 사용 한도를 걸어 둔다.

### 시험
```powershell
python -m unittest server.test_server
```
```powershell
npm test
```
2026-12-08 기준 서버 275개, 웹 161개 통과(GitHub에서 새로 받아 `requirements.txt`만 설치한 상태에서 확인). macOS·Linux는 `python` 대신 `python3`.

## 3. 구성
```
[화면] Netlify ─ public/ (HTML·CSS·JavaScript, PWA, pdf.js, SVG 코스 지도)
   │  자료 글을 보냄 (/api/generate)
   ▼
[서버] Vercel ─ FastAPI (server/)
   ├─ Claude Sonnet 5.5가 정리·O/X·빈칸·서술형을 만든다 (실패하면 Gemini Flash-Lite)
   └─ 원문 대조 (verify.py, meaning.py, Kiwi): 원문과 어긋난 문장은 원문으로 바꾸거나 뺀다
   │  결과를 돌려줌
   ▼
[화면] 복습 일정 계산 (course.js) · 문제 순서 ts-fsrs (recall.js) · localStorage에 저장
   └─ 이용 기록 → Google Apps Script (usage_log/Code.gs) → Google Sheets
```

**코어 기술**
- **원문 대조:** AI 결과를 그대로 쓰지 않는다. 빈칸 정답이 원문에 글자 그대로 있는지 보고, AI가 쓴 문장에 원문에 없는 부정·반대말·숫자·이름이 생겼으면 원문 문장으로 바꾸거나 뺀다. 같은 모델이 한 번 더 읽어 답이 하나로 정해지지 않거나 너무 뻔한 빈칸·O/X도 뺀다.
- **복습 일정:** 남은 기간의 약 7%·20%·43% 지점과 시험 직전을 기준으로 잡고, 이미 복습이 많은 날을 피해 앞뒤로 조금 옮긴다. 같은 날 단원을 여러 개 넣어도 복습이 한 날에 몰리지 않는다.
- **문제 순서:** 틀린 문제 → 새 문제 → 잊었을 가능성이 높은 문제 순서(ts-fsrs). 틀린 문제는 다음 복습에 먼저 나온다.

| 폴더·파일 | 역할 |
|---|---|
| `public/app.js` | 화면 전체 |
| `public/course.js` | 복습 일정 만들기·다시 짜기, 회차별 문제 |
| `public/server.js` | 서버 연결 |
| `public/recall.js` | ts-fsrs 문제 순서 |
| `public/pdf-import.js` | PDF 글자 읽기 |
| `public/config.js` | 서버 주소, 이용 기록 주소 |
| `server/app.py` | FastAPI: 요청 처리, 사용량 제한 |
| `server/providers.py`, `generator.py` | Claude·Gemini 연결, 모델에 보내는 지시 |
| `server/verify.py`, `meaning.py` | 원문 대조 |
| `app.py`, `vercel.json` | Vercel 배포 |
| `tools/build_netlify.py` | Netlify에 올릴 화면 묶음 만들기 |
| `colab/recourse_server.ipynb` | Colab+ngrok으로 서버 켜기 |
| `usage_log/Code.gs` | 이용 기록 (Apps Script) |

## 4. 직접 배포하기
### 서버 (Vercel)
```powershell
npx vercel@latest login
```
```powershell
npx vercel@latest --prod
```
Vercel 프로젝트의 Settings → Environment Variables에 위 환경변수(`OPEN_ACCESS`, `ANTHROPIC_API_KEY`, `CLAUDE_MODEL`)를 넣고 `npx vercel@latest --prod`로 한 번 더 배포한다. `https://<프로젝트 주소>/api/health`에서 `"backend":"ai"`가 나오면 된다.

### 화면 (Netlify)
```powershell
python tools/build_netlify.py
```
```powershell
npx netlify-cli deploy --prod --dir netlify_dist
```
`build_netlify.py`가 `public/`을 `netlify_dist/`로 묶으면서 서버 주소를 Vercel 주소로 넣는다. Netlify 주소를 Vercel 환경변수 `RECOURSE_ORIGINS`에 넣고 Vercel을 다시 배포해야 서버가 그 화면의 요청을 받는다.

### 이용 기록 (Google Sheets)
`usage_log/Code.gs`를 새 구글 시트의 Apps Script에 붙이고 `setup`을 한 번 실행한 뒤 웹 앱으로 배포한다(실행: 나, 액세스: 모든 사용자). 나온 `/exec` 주소를 `public/config.js`의 `APPS_SCRIPT_URL`에 넣는다. 시트에는 무작위 기기 번호와 동작 이름(방문, 샘플 체험, 과목 만들기, 자료 등록 등)만 남고, 자료 내용은 보내지 않는다.

### Colab + ngrok (선택)
`colab/recourse_server.ipynb`를 Colab에 올리고 보안 비밀에 `NGROK_AUTHTOKEN`을 넣은 뒤 모두 실행하면, 마지막에 나온 ngrok 주소에서 앱과 서버가 열린다. 무료 Colab은 세션이 끊기고 주소가 바뀌어 시연·비교용으로만 썼다.

## 5. 제출한 계획과 달라진 점
- **서버:** Colab+ngrok 대신 Vercel에 두었다. 서비스는 항상 켜져 있어야 하는데, 무료 Colab은 세션이 끊기고 ngrok 주소가 바뀐다. Colab+ngrok 실행은 확인해 두었다.
- **모델:** Hugging Face 공개 LLM 대신 Claude를 본체로 썼고, 서비스는 **Claude Sonnet 5.5**로 돌린다. 아래 두 비교로 정했다(각 한 번 실행).
  - 공개 LLM과 Claude (12/6, 경사하강법 8문장): 공개 8B 모델은 시간이 14배 걸리고 문제 수가 적었다.
  - Claude 두 모델 (12/7, 실제 영어 강의 78쪽): Haiku는 정리 항목 54개 중 15개가 원문 줄을 그대로 옮긴 것이었고, Sonnet은 58개 중 2개였다. 그래서 Sonnet으로 정했다.

| 모델 | 실행 위치 | 걸린 시간 | 정리 묶음 | 서술형 | O/X | 빈칸 |
|---|---|---|---|---|---|---|
| kakaocorp/kanana-1.5-8b-instruct (공개) | Colab T4 | 278초 | 2 | 1 | 1 | 1 |
| Claude Haiku 5.5 (12/6 비교 당시 기본 모델) | API | 20초 | 3 | 1 | 2 | 5 |

- **더한 것:** Claude가 실패할 때 쓰는 Gemini, 빈칸·O/X 검수, 처음 여는 사람을 위한 사용법 4장.
