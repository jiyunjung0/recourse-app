"""
Netlify에 올릴 화면 묶음(netlify_dist/)을 만든다. 화면(public/)을 복사하고, 서버 주소만 Vercel 주소로 바꾼다.
서버(FastAPI)는 Vercel에 그대로 두고, 화면만 Netlify에서 보여 주는 구성이다 (제출 양식의 "front는 Netlify, backend는 따로").

  python tools/build_netlify.py                         서버 주소는 https://recourse-app.vercel.app
  python tools/build_netlify.py --server https://다른-서버

올린 뒤에는 Vercel의 환경변수 RECOURSE_ORIGINS 에 Netlify 주소(https://....netlify.app)를 넣고 다시 배포해야 서버가 요청을 받는다.
"""
import argparse
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'netlify_dist'


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--server', default='https://recourse-app.vercel.app')
    args = parser.parse_args()
    if not re.fullmatch(r'https://[A-Za-z0-9.-]+(?::\d+)?', args.server):
        raise SystemExit('서버 주소는 https://로 시작하고 경로가 없어야 합니다')
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(ROOT / 'public', OUT)
    config = OUT / 'config.js'
    text = config.read_text(encoding='utf-8')
    usage = re.search(r"APPS_SCRIPT_URL:\s*'([^']*)'", text)
    config.write_text('// tools/build_netlify.py 가 만든 파일이다.' + chr(10) + 'window.READD_CONFIG = ' + json.dumps(
        {'SERVER_URL': args.server, 'APPS_SCRIPT_URL': usage.group(1) if usage else ''}) + ';' + chr(10), encoding='utf-8', newline=chr(10))
    # 서비스 워커의 캐시가 서버 주소 요청을 가로채지 않는지는 sw.js 가 /api 를 건너뛰는 것으로 확인한다
    print('만들었다:', OUT, '| 서버 주소:', args.server)


if __name__ == '__main__':
    main()
