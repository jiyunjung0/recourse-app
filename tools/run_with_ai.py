"""
실제 AI를 붙인 앱을 이 컴퓨터에서 켠다. 배포하지 않고 만든 복습 자료를 앱 화면에서 확인할 때 쓴다.

  python tools/run_with_ai.py            http://localhost:8790

 - 키는 실행한 사람이 이 창에 직접 입력한다(화면에 보이지 않는다). 파일에 쓰지 않고, 이 서버가 꺼지면 사라진다.
 - 이 컴퓨터에서만 접속할 수 있다(127.0.0.1). 끄려면 Ctrl+C.
 - 앱에서 코스를 만들면 넣은 과목명과 자료가 AI 서비스로 전송된다. Gemini 무료 요금제는 보낸 내용을
   Google이 제품 개선에 쓰고 사람이 볼 수 있다. 밖으로 보내면 안 되는 자료는 넣지 않는다.
 - 순서는 Claude(유료), 실패하면 Gemini(무료)다. 무료 Gemini를 먼저 쓰려면 --gemini-first.
"""
import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai_check import ask_key      # noqa: E402  (여기서 앱 폴더를 모듈 경로에 넣는다)
from server.app import create_app_from_env  # noqa: E402

PORT = 8790


def environment(gemini_key, claude_key, gemini_first=False, claude_model=''):
    """서버에 넘길 설정. 이 프로세스 안에서만 쓰고 환경 변수에는 넣지 않는다."""
    env = {'OPEN_ACCESS': '1'}
    if gemini_key:
        env['GEMINI_API_KEY'] = gemini_key
    if claude_key:
        env['ANTHROPIC_API_KEY'] = claude_key
    if gemini_first:
        env['LLM_ORDER'] = 'gemini,claude'
    if claude_model:
        env['CLAUDE_MODEL'] = claude_model
    return env


def main(argv=None):
    parser = argparse.ArgumentParser(description='실제 AI를 붙인 앱을 이 컴퓨터에서 켠다')
    parser.add_argument('--gemini-first', action='store_true', help='무료 Gemini를 먼저 쓴다 (기본은 Claude 먼저)')
    parser.add_argument('--claude-model', default='', help='예: claude-sonnet-5-5 (기본은 claude-haiku-5-5)')
    parser.add_argument('--port', type=int, default=PORT)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.ERROR, format='  %(message)s')
    gemini_key = ask_key('GEMINI_API_KEY', 'Gemini API 키 (없으면 Enter)', '')
    claude_key = ask_key('ANTHROPIC_API_KEY', 'Claude API 키 (유료. 없으면 Enter)', 'sk-ant-')
    if not gemini_key and not claude_key:
        print('키가 없어 끝냅니다.')
        return
    import uvicorn
    app = create_app_from_env(environment(gemini_key, claude_key, args.gemini_first, args.claude_model))
    print(f'\n켰습니다. 브라우저에서 http://localhost:{args.port} 을 여세요. 끄려면 Ctrl+C 를 누릅니다.')
    uvicorn.run(app, host='127.0.0.1', port=args.port, log_level='warning')


if __name__ == '__main__':
    main()
