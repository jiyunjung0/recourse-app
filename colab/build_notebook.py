"""
Colab 노트북 두 개를 만든다. 서버 코드와 웹앱을 노트북 안에 압축해 넣으므로, 노트북 파일 하나만 올리면 된다.
  실행: python colab/build_notebook.py   (server/ 나 public/ 을 고친 뒤에는 다시 실행해야 한다)
"""
import base64
import io
import textwrap
import zipfile
from pathlib import Path

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent


def bundle():
    """server/*.py (시험 파일 제외)와 public/ 을 압축해 base64 글자로 만든다."""
    files = [p for p in sorted((ROOT / 'server').glob('*.py')) if not p.name.startswith('test_')]
    files += [p for p in sorted((ROOT / 'public').rglob('*')) if p.is_file() and not p.name.startswith('_')]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            info = zipfile.ZipInfo(path.relative_to(ROOT).as_posix(), date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, path.read_bytes())
    return base64.b64encode(buffer.getvalue()).decode()


def md(text):
    return new_markdown_cell(textwrap.dedent(text).strip())


def code(text):
    return new_code_cell(textwrap.dedent(text).strip())


INSTALL = """
# torch와 transformers는 Colab에 이미 있다
!pip install -q fastapi uvicorn kiwipiepy pyngrok accelerate bitsandbytes
"""


def unpack_cell():
    lines = '\n'.join(textwrap.wrap(bundle(), 100))
    return new_code_cell(
        '# 서버 코드와 웹앱 풀기 (이 셀은 고치지 않는다)\n'
        'import base64, io, sys, zipfile\n'
        'BUNDLE = """\n' + lines + '\n"""\n'
        "zipfile.ZipFile(io.BytesIO(base64.b64decode(BUNDLE))).extractall('recourse_app')\n"
        "sys.path.insert(0, 'recourse_app')\n"
        "print('풀기 완료')")


def gpu_cell():
    return code("""
    import torch
    assert torch.cuda.is_available(), "GPU가 없습니다. 메뉴의 '런타임 > 런타임 유형 변경'에서 T4 GPU를 고른 뒤 다시 실행하세요."
    print(torch.cuda.get_device_name(0))
    """)


def server_notebook():
    cells = [
        md("""
        # 리코스 AI 서버 (FastAPI + ngrok + Hugging Face)

        1. 메뉴 **런타임 > 런타임 유형 변경**에서 **T4 GPU**를 고릅니다.
        2. 왼쪽 열쇠 모양 **보안 비밀**에 `NGROK_AUTHTOKEN`을 추가하고 노트북 액세스를 켭니다.
           (없으면 실행 중에 입력창이 뜹니다. **토큰을 셀에 직접 적지 마세요.** 노트북을 공유하면 같이 공개됩니다.)
        3. **런타임 > 모두 실행**. 모델을 처음 받을 때는 시간이 걸립니다.
        4. 마지막 셀에 나온 **주소**를 휴대폰이나 컴퓨터 브라우저에서 열고, **새 코스** 화면에 **접근 코드**를 입력합니다.

        **중요:** 복습 코스는 연 주소에 저장됩니다. 주소가 바뀌면 코스가 보이지 않습니다.
        ngrok 대시보드의 Domains에서 고정 주소를 확인해 `NGROK_DOMAIN`에 적고, 두 번 실행해 같은 주소가 나오는지 확인합니다.
        복습만 할 때는 서버가 꺼져 있어도 이미 연 앱의 일정과 자료는 남지만, 앱을 새로 불러오려면 주소가 열려 있어야 합니다.
        2주 동안 계속 쓰려면 `public` 폴더를 고정 주소(예: 새 Netlify 사이트)에 올리고, 자료를 추가할 때만 이 서버를 켜서 연결합니다.

        Colab은 시간이 지나거나 창을 닫으면 끊깁니다. 시연과 시험에 쓰는 서버입니다.
        기본 모델들은 승인 없이 받을 수 있어 Hugging Face 토큰이 없어도 됩니다.
        """),
        gpu_cell(),
        code(INSTALL),
        unpack_cell(),
        code("""
        # 모델 선택. 비교 결과를 보고 바꾼다.
        MODEL_ID = 'kakaocorp/kanana-1.5-8b-instruct-2505'   # Apache-2.0
        # MODEL_ID = 'skt/A.X-4.0-Light'                     # Apache-2.0
        # MODEL_ID = 'Qwen/Qwen3-8B'                         # Apache-2.0
        # MODEL_ID = 'K-intelligence/Midm-2.0-Mini-Instruct' # MIT, 작고 빠름

        from server.generator import HFBackend
        backend = HFBackend(MODEL_ID)
        print('모델 준비 완료:', backend.name)
        """),
        code("""
        # FastAPI 서버 켜기
        import secrets, threading, time, urllib.request, uvicorn
        from server.app import create_app

        ACCESS_CODE = secrets.token_urlsafe(6)   # 앱에서 입력할 코드 (실행할 때마다 새로 만든다)
        USAGE_URL = ''   # 이용 기록을 모으려면 Apps Script 웹 앱의 /exec 주소를 넣는다 (usage_log/Code.gs)
        if USAGE_URL:
            import json, pathlib
            pathlib.Path('recourse_app/public/config.js').write_text(
                'window.READD_CONFIG = ' + json.dumps({'SERVER_URL': '', 'APPS_SCRIPT_URL': USAGE_URL}) + ';', encoding='utf-8')
        app = create_app(backend=backend, access_code=ACCESS_CODE)
        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=8000, log_level='warning'))
        threading.Thread(target=server.run, daemon=True).start()
        for _ in range(50):
            try:
                print(urllib.request.urlopen('http://127.0.0.1:8000/api/health').read().decode())
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError('서버가 켜지지 않았습니다.')
        """),
        code("""
        # ngrok으로 외부 주소 만들기
        from getpass import getpass
        from pyngrok import ngrok
        try:
            from google.colab import userdata
            token = userdata.get('NGROK_AUTHTOKEN')
        except Exception:
            token = ''
        ngrok.set_auth_token(token or getpass('ngrok authtoken: '))
        for old in ngrok.get_tunnels():
            ngrok.disconnect(old.public_url)
        # 앱의 자료는 주소마다 따로 저장된다. ngrok 대시보드의 Domains에 있는 내 고정 주소(dev domain)를 적으면 항상 같은 주소를 쓴다.
        NGROK_DOMAIN = ''     # 예: 'abc-xyz.ngrok-free.dev' (https:// 없이)
        tunnel = ngrok.connect(8000, 'http', domain=NGROK_DOMAIN) if NGROK_DOMAIN else ngrok.connect(8000, 'http')
        print('앱 주소  :', tunnel.public_url)
        print('접근 코드:', ACCESS_CODE)
        """),
        md("""
        ## 끝낼 때
        아래 셀을 실행하면 외부 주소와 서버를 닫습니다.
        """),
        code("""
        STOP = False   # True로 바꾸고 실행
        if STOP:
            ngrok.kill()
            server.should_exit = True
            print('닫았습니다.')
        """),
    ]
    return new_notebook(cells=cells, metadata={'accelerator': 'GPU', 'colab': {'gpuType': 'T4'},
                                               'kernelspec': {'name': 'python3', 'display_name': 'Python 3'}})


def compare_notebook():
    cells = [
        md("""
        # 리코스 모델 비교

        같은 예시 자료를 모델마다 넣고 **걸린 시간, 원문 확인 통과 수**를 비교합니다.
        품질은 자동으로 알 수 없으므로, 만들어진 CSV의 **판정** 칸에 직접 **O(적절) / X(틀림·어색)** 를 적습니다.
        런타임은 **T4 GPU**로 설정합니다.
        """),
        gpu_cell(),
        code(INSTALL),
        unpack_cell(),
        code("""
        import gc, torch
        from server import compare
        from server.generator import HFBackend

        MODELS = [
            'kakaocorp/kanana-1.5-8b-instruct-2505',
            'skt/A.X-4.0-Light',
            'Qwen/Qwen3-8B',
            'K-intelligence/Midm-2.0-Mini-Instruct',
        ]
        summary, rows = [], []
        for model_id in MODELS:
            print('=' * 20, model_id)
            try:
                backend = HFBackend(model_id)
                s, r = compare.run_model(backend)
                summary += s
                rows += r
                for line in s:
                    print(line)
            except Exception as error:
                print('실패:', type(error).__name__, str(error)[:300])
            backend = None
            gc.collect()
            torch.cuda.empty_cache()
        compare.write_csv('compare_summary.csv', summary)
        compare.write_csv('compare_review.csv', rows)
        """),
        code("""
        import pandas as pd
        table = pd.DataFrame(summary)
        display(table.groupby('model')[['seconds', 'notes', 'essays', 'quiz', 'rejected']].mean().round(1))
        from google.colab import files
        files.download('compare_review.csv')
        files.download('compare_summary.csv')
        """),
        md("""
        ## 판정한 뒤
        `compare_review.csv`의 **판정** 칸을 채워 저장하고, 아래 셀로 올리면 모델별 부적절 비율이 나옵니다.
        """),
        code("""
        from google.colab import files
        uploaded = files.upload()
        name = next(iter(uploaded))
        display(pd.DataFrame(compare.score(name)))
        """),
    ]
    return new_notebook(cells=cells, metadata={'accelerator': 'GPU', 'colab': {'gpuType': 'T4'},
                                               'kernelspec': {'name': 'python3', 'display_name': 'Python 3'}})


if __name__ == '__main__':
    for name, notebook in [('recourse_server.ipynb', server_notebook()), ('recourse_compare.ipynb', compare_notebook())]:
        nbformat.validate(notebook)
        nbformat.write(notebook, OUT / name)
        print('만들었습니다:', name, f'{(OUT / name).stat().st_size / 1024:.0f}KB')
