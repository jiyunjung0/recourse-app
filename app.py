"""
Vercel이 실행하는 서버의 시작점. 화면 파일(public/)은 Vercel이 직접 내보내고, 이 서버는 /api 를 맡는다.
설정은 Vercel의 환경 변수로 한다 (server/app.py, server/providers.py 위쪽 설명).
"""
from server.app import create_app_from_env

app = create_app_from_env()
