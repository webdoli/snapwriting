"""설정값 모음.

비밀 값(Claude API 키)은 코드에 적지 않고 프로젝트 폴더의 .env 파일에서 읽는다. (.env.example 을 복사해 만든다)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")  # 파일이 없으면 아무 일도 하지 않는다

GRAMMAR_DIR = ROOT / "knowledge" / "grammar"  # 검색 대상: 문법 카드
SAMPLE_DIR = ROOT / "samples"  # 체험하기에서 쓰는 저장된 글
WEB_DIR = ROOT / "web"  # 화면(HTML, CSS, JavaScript)
DATA_DIR = Path(os.environ.get("DATA_DIR", ROOT / "data"))  # 내 토픽이 저장되는 곳
OCR_SCRIPT = ROOT / "tools" / "winocr.ps1"

# ---- 모델 ----
# Gemma: 내 컴퓨터의 Ollama에서 돈다. 요금이 없으므로 거의 모든 일을 맡긴다.
OLLAMA_URL = os.environ.get("OLLAMA_URL") or "http://127.0.0.1:11434"
GEMMA_MODEL = os.environ.get("GEMMA_MODEL") or "gemma4:12b"  # .env에 비워 두어도 기본값


def _whole(name: str) -> int:
    """환경변수를 0 이상의 정수로 읽는다. 비었거나 잘못 적었으면 0."""
    try:
        return max(0, int(os.environ.get(name, "").strip() or 0))
    except ValueError:
        return 0


# 그래픽카드에 올릴 모델의 층 수(Ollama의 num_gpu). 0이면 Ollama가 정한다.
# 다른 프로그램이 그래픽 메모리를 쓰고 있으면 모델 일부가 PC 메모리로 밀려나 10배쯤 느려진다. Ollama는 이를 모르고
# 다 올렸다고 여긴다. 그럴 때 몇 층을 일부러 CPU에 맡기면 오히려 빠르다.
# 2026-12-10 RTX 4070 Ti 12GB, gemma4:12b: 다 올리면 초당 2.6토큰(멈춤으로 보임), 44층이면 29토큰
GEMMA_GPU_LAYERS = _whole("GEMMA_GPU_LAYERS")
# Claude: 사진의 글자 교정(proofread.py)과, 사용자가 '한 번 더 물어보기'를 눌렀을 때만 부른다.
CLAUDE_MODEL = "claude-opus-5-5"
# 100만 토큰당 요금(USD). 화면에 보이는 비용은 이 표로 계산한 추정치다.
CLAUDE_PRICE = {"input": 4.0, "output": 20.0, "cache_write": 5.0, "cache_read": 0.20}


def _money(name: str, default: float) -> float:
    """환경변수를 0 이상의 금액으로 읽는다. 비었거나 잘못 적었으면 default."""
    try:
        return max(0.0, float(os.environ.get(name, "").strip() or default))
    except ValueError:
        return default


# 한 달에 Claude에 쓰는 돈의 한도(USD). 이만큼 쓰면 그달에는 Claude를 부르지 않는다(교정 없이 읽고, '한 번 더 묻기'는 막는다)
CLAUDE_MONTH_LIMIT = _money("CLAUDE_MONTH_LIMIT", 5.0)
SPEND_FILE = "claude_spend.json"  # DATA_DIR 안. 달마다 Claude에 쓴 돈(추정치)
# 교정: Windows가 읽은 글을 Claude가 사진과 견주어 잘못 읽은 곳만 고친다. 사진 한 장에 2센트쯤 든다. .env에 PROOFREAD=no로 끈다
PROOFREAD = os.environ.get("PROOFREAD", "").strip().lower() not in ("0", "no", "false", "n", "off")
PROOF_EDGE = 1600  # Claude에게 보내는 사진의 긴 변(픽셀). 사용자 사진(긴 변 1280)으로 시험했을 때 잘못 읽은 곳을 다 찾았다

# ---- 에이전트의 한계선: 모델의 판단에만 맡기면 끝없이 일할 수 있다 ----
MAX_DRAFTS = 3  # 편집자가 리뷰를 고쳐 쓰는 횟수
MAX_EXPLAIN_TURNS = 3  # Claude가 문법 카드를 찾아보며 주고받는 횟수

# ---- 리뷰의 모양과 크기 ----
# 리뷰는 저자가 말하듯 쓴 요약이고, 사용자가 적은 생각은 맨 끝의 이 묶음에만 '나'의 말로 모은다
MY_PART = "내 생각"
MIN_SENTENCES, MAX_SENTENCES = 3, 12  # 요약의 문장 수('내 생각' 묶음은 세지 않는다)
MAX_KO = 55  # 한국어 한 문장의 글자 수. 더 길면 영어로 옮길 때 내용이 빠진다
MAX_COPY = 30  # 책의 글을 따옴표 없이 이만큼 이어서 똑같이 쓰면 되돌려 보낸다(띄어쓰기는 빼고 센다)

MAX_PHOTO = 25 * 1024 * 1024  # 사진 한 장의 크기(바이트)

# ---- 구글 드라이브 → 블로거 (drive_check.py가 하루 한 번) ----
DRIVE_FOLDER = "독서리뷰"  # 구글 드라이브의 이 폴더 안에 책 이름으로 폴더를 만들어 사진을 올린다
DRIVE_DIR = os.environ.get("DRIVE_DIR", "").strip()  # 비워 두면 'G:\내 드라이브\독서리뷰'처럼 저절로 찾는다
GOOGLE_DIR = ROOT / "google"  # 구글 클라이언트 파일과 로그인 토큰. 블로그에 글을 쓰는 열쇠이므로 어디에도 올리지 않는다
PUBLISH_NOW = os.environ.get("BLOG_PUBLISH_NOW", "").strip().lower() in ("1", "yes", "true", "y")  # 아니면 임시글로 둔다
POST_TITLE = "『{name}』 독서 노트"
POST_LABELS = ["독서리뷰"]
PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".bmp"}
RESULT_FILE = "스냅라이팅 결과.txt"  # 책 폴더에 남기는 결과. 드라이브를 거쳐 휴대폰에서도 보인다


def is_public() -> bool:
    """인터넷에 올린 서버(Vercel)인가. 거기에는 Gemma도 문자 인식도 없고, 남이 내 요금을 쓸 수 있으므로 체험하기만 연다."""
    return bool(os.environ.get("VERCEL"))


def can_read_photos() -> bool:
    """사진 글자 읽기(Windows OCR)를 쓸 수 있는지. Windows에서 내 컴퓨터로 돌릴 때만 된다."""
    return sys.platform == "win32" and not is_public()


def can_ask_claude() -> bool:
    """Claude를 쓸 수 있는지. API 키가 있고 내 컴퓨터에서 돌릴 때만 된다."""
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip()) and not is_public()


def can_proofread() -> bool:
    """사진을 읽은 뒤 Claude에게 교정을 맡길 수 있는가(한도는 부르기 직전에 따로 본다)."""
    return PROOFREAD and can_ask_claude() and can_read_photos()


def google_client_id() -> str:
    """블로거에 글을 올릴 때 쓰는 구글 클라이언트 ID. 비밀 값이 아니라 화면에 드러나도 되는 이름표다."""
    return os.environ.get("GOOGLE_CLIENT_ID", "").strip()


class AppError(Exception):
    """화면에 그대로 보여 줄 수 있는 한국어 오류."""
