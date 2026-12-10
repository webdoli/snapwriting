"""구글 드라이브 '독서리뷰' 폴더의 책 사진을 정리해 블로거에 올린다.

    drive_setup.bat   처음 한 번: 구글 로그인 → 올릴 블로그 고르기 → 매일 확인할 시각 등록(Windows 작업 스케줄러)
    drive_check.bat   지금 바로 한 번 확인한다

명령 창에서는:
    python drive_check.py            지금 한 번
    python drive_check.py --setup    처음 설정
    python drive_check.py --daily    작업 스케줄러가 부르는 것. 창 없이 돌고, AI나 인터넷 때문에 못 했으면 1시간 뒤에 두 번 더 해 본다
    python drive_check.py --unschedule  매일 확인을 그만둔다
"""
from __future__ import annotations

import logging
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from snapwriting import config  # noqa: E402
from snapwriting.blogger import Blogger  # noqa: E402
from snapwriting.claude import spent_this_month  # noqa: E402
from snapwriting.config import AppError  # noqa: E402
from snapwriting.drive import Shelf, find_root  # noqa: E402
from snapwriting.editor import Editor  # noqa: E402
from snapwriting.gemma import Gemma  # noqa: E402

TASK = "SnapWriting Drive"  # 작업 스케줄러에 등록하는 이름
TRIES, PAUSE = 3, 3600  # --daily: 못 했을 때 다시 해 보는 횟수와 그 사이(초)
LOG = config.DATA_DIR / "drive.log"


def say_to_log() -> logging.Logger:
    """data/drive.log에 기록하는 로거를 만든다."""
    config.DATA_DIR.mkdir(exist_ok=True)
    logging.basicConfig(filename=LOG, encoding="utf-8", level=logging.INFO, format="%(asctime)s %(message)s")
    return logging.getLogger("drive")


def check_once(say) -> bool:
    """한 번 확인한다. 나중에 다시 해 볼 일이 남았으면 False."""
    root = find_root()
    if root is None:
        say(f"구글 드라이브의 '{config.DRIVE_FOLDER}' 폴더를 찾지 못했습니다. 구글 드라이브 앱이 켜져 있는지 확인해 주세요.")
        return False
    blogger = Blogger()
    if not blogger.ready():
        say("블로거에 로그인하지 않았습니다. drive_setup.bat을 먼저 실행해 주세요.")
        return True  # 사람이 해야 하는 일이라 다시 해 봐도 같다
    gemma = Gemma()
    ready, reason = gemma.status()
    if not ready:
        say(reason)
        return False
    say(f"'{root}' 폴더를 확인합니다.")
    say(f"Claude 교정: {'켬' if config.can_proofread() else '끔'} · 이번 달 ${spent_this_month():.2f} / 한도 ${config.CLAUDE_MONTH_LIMIT:g}")
    done = Shelf(Editor(gemma), blogger, say=say).run(root)
    say("다 확인했습니다." if done else "못 한 일은 다음에 다시 해 봅니다.")
    return done


def daily() -> None:
    """작업 스케줄러가 부르는 매일 확인. 못 끝냈으면 한 시간 뒤에 다시, 모두 세 번까지 해 본다."""
    log = say_to_log()
    for turn in range(1, TRIES + 1):
        try:
            if check_once(log.info):
                return
        except Exception:  # 예상하지 못한 오류도 기록만 하고 다음 기회를 기다린다
            log.exception("예상하지 못한 오류")
        if turn < TRIES:
            time.sleep(PAUSE)


# ---------------------------------------------------------------- 처음 설정
def setup() -> None:
    """처음 설정: 구글 로그인, 올릴 블로그 고르기, 매일 확인할 시각 등록."""
    root = find_root()
    print(f"드라이브 폴더: {root}" if root else f"구글 드라이브의 '{config.DRIVE_FOLDER}' 폴더를 아직 찾지 못했습니다. 드라이브 앱에서 만들어 두면 됩니다.")
    blogger = Blogger()
    try:
        if not blogger.saved().get("refresh_token") or ask("이미 로그인되어 있습니다. 다시 로그인할까요? (y/N) ").lower() == "y":
            print("브라우저에서 구글 로그인 창이 열립니다. 블로그 주인 계정을 고르고 '허용'을 눌러 주세요.")
            print("('확인되지 않은 앱'이라는 경고가 나오면, 직접 만든 앱이므로 '고급' → '이동'을 누르면 됩니다.)")
            blogger.login(open_page=open_and_show)
            print("로그인했습니다.")
        blogs = blogger.blogs()
        if not blogs:
            sys.exit("이 구글 계정에는 블로그가 없습니다. blogger.com에서 먼저 만들어 주세요.")
        pick = 0
        if len(blogs) > 1:
            for i, b in enumerate(blogs, 1):
                print(f"  {i}. {b.get('name', '')}  {b.get('url', '')}")
            answer = ask(f"어느 블로그에 올릴까요? 번호 (1~{len(blogs)}): ")
            pick = int(answer) - 1 if answer.isdigit() and 1 <= int(answer) <= len(blogs) else 0
        blogger.choose(blogs[pick])
        print(f"올릴 블로그: {blogs[pick].get('name', '')}")
    except AppError as e:
        sys.exit(str(e))

    at = ask("매일 몇 시에 확인할까요? (예: 04:00, 그냥 Enter는 04:00) ") or "04:00"
    if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", at):
        sys.exit("시각은 04:00처럼 적어 주세요. 다시 실행하면 됩니다.")
    schedule(at)
    mode = "바로 공개" if config.PUBLISH_NOW else "임시글(블로거에서 읽어 보고 직접 게시)"
    print(f"매일 {at}에 확인하도록 등록했습니다. 그 시각에 컴퓨터가 꺼져 있었으면 켜진 뒤에 확인합니다.")
    print(f"올리는 방식: {mode}")
    print("지금 바로 확인하려면 drive_check.bat을 실행하세요.")


def ask(question: str) -> str:
    """질문을 보여 주고 답을 받는다. 입력할 수 없는 창이면 빈 답."""
    try:
        return input(question).strip()
    except EOFError:
        return ""


def open_and_show(url: str) -> None:
    """로그인 주소를 브라우저로 연다. 열리지 않으면 주소를 화면에 보여 준다."""
    import webbrowser

    if not webbrowser.open(url):
        print(f"브라우저가 열리지 않으면 이 주소를 브라우저에 붙여 넣으세요:\n{url}")


def schedule(at: str) -> None:
    """Windows 작업 스케줄러에 '매일 at에, 로그인해 있을 때, 놓쳤으면 켜진 뒤에' 돌도록 등록한다. 관리자 권한은 필요 없다."""
    pythonw = ROOT / ".venv" / "Scripts" / "pythonw.exe"  # 창이 뜨지 않는 파이썬
    quote = lambda s: str(s).replace("'", "''")  # noqa: E731  PowerShell의 작은따옴표 글
    script = (
        f"$a = New-ScheduledTaskAction -Execute '{quote(pythonw)}' -Argument '\"{quote(ROOT / 'drive_check.py')}\" --daily' -WorkingDirectory '{quote(ROOT)}';"
        f"$t = New-ScheduledTaskTrigger -Daily -At '{at}';"
        "$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 6);"
        f"Register-ScheduledTask -TaskName '{TASK}' -Action $a -Trigger $t -Settings $s -Description 'SnapWriting: Google Drive book photos to Blogger' -Force | Out-Null"
    )
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True)
    if done.returncode != 0:
        sys.exit(f"작업 스케줄러에 등록하지 못했습니다.\n{done.stderr.strip()}")


def unschedule() -> None:
    """작업 스케줄러에서 매일 확인을 지운다."""
    done = subprocess.run(["schtasks", "/Delete", "/TN", TASK, "/F"], capture_output=True, text=True)
    print("매일 확인을 그만두었습니다." if done.returncode == 0 else "등록된 매일 확인이 없습니다.")


if __name__ == "__main__":
    if "--daily" in sys.argv:
        daily()
    elif "--setup" in sys.argv:
        setup()
    elif "--unschedule" in sys.argv:
        unschedule()
    else:
        sys.exit(0 if check_once(print) else 1)
