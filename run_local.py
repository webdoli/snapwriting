"""내 컴퓨터에서 실행하기. run_local.bat 이 이 파일을 부른다. (python run_local.py 로 직접 실행해도 된다)

1. 이 프로젝트만 쓰는 파이썬 환경(.venv)이 없으면 만들고 필요한 것을 설치한다.
2. 포트가 비어 있는지 확인한다. 예전에 켜 둔 서버가 남아 있으면 켜지 않고 알린다.
3. 서버를 켜고, 준비되면 브라우저를 연다.
"""
from __future__ import annotations

import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
PORT = next((a for a in sys.argv[1:] if a.isdigit()), "8000")  # 다른 포트를 쓰려면: python run_local.py 8080
URL = f"http://127.0.0.1:{PORT}/"


def prepare() -> None:
    """필요한 것이 다 설치되어 있는지 확인하고, 아니면 설치한다."""
    ready = PYTHON.exists() and subprocess.run([PYTHON, "-c", "import anthropic, dotenv, fastapi, httpx, uvicorn"], capture_output=True).returncode == 0
    if ready:
        return
    print("처음 실행이라 필요한 것을 설치합니다. 1~2분 걸립니다.", flush=True)
    venv.create(VENV, with_pip=True)
    subprocess.run([PYTHON, "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", ROOT / "requirements.txt"], check=True)


def port_taken(port: int) -> bool:
    """이 포트에서 이미 무언가가 대답하는지.

    이걸 먼저 보지 않으면, 예전에 켜 둔 서버가 남아 있을 때 새 서버는 켜지지 못하는데
    아래의 '켜졌나?' 확인에는 예전 서버가 대신 대답해서, 브라우저가 예전 서버로 열린다.
    """
    for host in ("127.0.0.1", "::1"):  # 브라우저는 localhost를 둘 중 아무 쪽으로나 찾아간다
        try:
            socket.create_connection((host, port), timeout=0.5).close()
            return True
        except OSError:
            pass
    return False


def main() -> None:
    """필요한 패키지를 설치하고 서버를 켠 뒤, 서버가 대답하면 브라우저로 화면을 연다."""
    if sys.version_info < (3, 12):
        sys.exit("Python 3.12 이상이 필요합니다. https://www.python.org 에서 새 버전을 설치해 주세요.")
    try:
        prepare()
    except subprocess.CalledProcessError:
        sys.exit("설치에 실패했습니다. 인터넷 연결을 확인하고 다시 실행해 주세요.")
    if port_taken(int(PORT)):
        sys.exit(
            f"{PORT}번 포트에 이미 다른 서버가 켜져 있습니다. 예전에 이 프로그램을 켠 창이 남아 있다면 그 창을 닫고 다시 실행해 주세요.\n"
            f"그 창을 찾을 수 없으면 python run_local.py 8080 처럼 번호를 바꿔 실행해 주세요."
        )

    server = subprocess.Popen([PYTHON, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", PORT, "--log-level", "warning"], cwd=ROOT)
    try:
        while server.poll() is None:  # 서버가 대답할 때까지 기다린다
            try:
                urllib.request.urlopen(URL, timeout=1).close()
                break
            except (urllib.error.URLError, OSError):
                time.sleep(0.3)
        if server.poll() is not None:
            sys.exit(f"서버를 켜지 못했습니다. {PORT}번 포트를 다른 프로그램이 쓰고 있다면 python run_local.py 8080 처럼 번호를 바꿔 주세요.")
        print(f"켜졌습니다: {URL}\n끄려면 이 창을 닫으세요.", flush=True)
        if "--no-browser" not in sys.argv:
            webbrowser.open(URL)
        server.wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
