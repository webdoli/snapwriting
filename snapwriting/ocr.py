"""사진에서 글자를 읽는다.

Windows에 들어 있는 문자 인식(Windows.Media.Ocr)을 쓴다. 무료이고, 사진이 컴퓨터 밖으로 나가지 않으며, 한 장에 1~2초면 끝난다.
파이썬에서 바로 부를 수 없어 짧은 PowerShell 스크립트(tools/winocr.ps1)에 맡긴다.
"""
from __future__ import annotations

import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import config
from .config import AppError

NO_KOREAN = 2  # 스크립트가 '한국어 문자 인식이 없다'고 알리는 번호


@dataclass
class Reading:
    """Windows가 사진에서 읽은 결과."""
    text: str  # 사진의 한 줄이 글의 한 줄. 빈 줄은 문단이 바뀐다고 본 곳
    small: bytes = b""  # 바로 세우고 줄인 사진(JPEG). 달라고 했고 만들 수 있었을 때만


def read_photo(image: bytes) -> str:
    """사진(JPG, PNG 등의 내용)에서 읽은 글."""
    return read(image).text


def read(image: bytes, *, small_edge: int = 0) -> Reading:
    """사진에서 글을 읽는다. small_edge를 주면 긴 변이 그만한 작은 사진도 함께 만든다(Claude 교정에 쓴다)."""
    if not config.can_read_photos():
        raise AppError("사진 읽기는 Windows 컴퓨터에서 실행할 때만 됩니다. 글을 붙여 넣어 주세요.")
    with tempfile.TemporaryDirectory() as folder:  # 이 안의 사진과 글은 끝나면 저절로 지워진다
        photo, out, small = Path(folder) / "photo", Path(folder) / "out.txt", Path(folder) / "small.jpg"
        photo.write_bytes(image)
        command = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(config.OCR_SCRIPT), str(photo), str(out)]
        if small_edge:
            command += [str(small), str(small_edge)]
        try:
            done = subprocess.run(command, capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired as e:
            raise AppError("사진을 읽는 데 너무 오래 걸립니다. 더 작은 사진으로 시도해 주세요.") from e
        if done.returncode == NO_KOREAN:
            raise AppError("Windows에 한국어 문자 인식이 없습니다. 설정 > 시간 및 언어 > 언어에서 한국어를 추가해 주세요.")
        if done.returncode != 0 or not out.exists():
            raise AppError("사진을 열지 못했습니다. JPG나 PNG 사진으로 시도해 주세요.")
        text = out.read_text(encoding="utf-8").strip()
        shrunk = small.read_bytes() if small_edge and small.exists() else b""
    if not text:
        raise AppError("사진에서 글자를 찾지 못했습니다. 밝은 곳에서 글자가 크게 나오도록 다시 찍어 주세요.")
    return Reading(text, shrunk)
