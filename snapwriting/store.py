"""토픽을 파일로 저장한다. 토픽 하나가 data 폴더의 JSON 파일 하나다.

데이터베이스를 쓰지 않는 까닭: 혼자 쓰는 프로그램이고, 파일 하나면 무엇이 저장됐는지 눈으로 볼 수 있고, 복사만 하면 백업이 된다.
토픽 안의 모양은 화면(web/static/app.js)이 정한다. 여기서는 이름과 크기만 확인하고 그대로 적는다.
"""
from __future__ import annotations

import json
import os
import re
import secrets
from pathlib import Path

from . import config

MAX_SIZE = 1_000_000  # 글자 수


def new_id() -> str:
    """새 토픽의 id(16진수 8자리)를 만든다."""
    return secrets.token_hex(4)


def _path(topic_id: str) -> Path | None:
    """파일 자리. 정해진 모양의 이름만 받으므로 '../../' 같은 것으로 다른 폴더를 건드릴 수 없다."""
    return config.DATA_DIR / f"{topic_id}.json" if re.fullmatch(r"[0-9a-f]{8}", topic_id) else None


def load(topic_id: str) -> dict | None:
    """토픽 하나를 읽는다. id가 이상하거나 파일이 없으면 None."""
    path = _path(topic_id)
    if path is None or not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def load_all() -> list[dict]:
    """모든 토픽. 최근에 고친 것부터. 깨진 파일이 하나 있어도 나머지는 보여 준다."""
    found = []
    for path in sorted(config.DATA_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            topic = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(topic, dict) and topic.get("id") == path.stem:
            found.append(topic)
    return found


def save(topic: dict) -> bool:
    """저장한다. 이름이나 크기가 잘못됐으면 저장하지 않고 False."""
    path = _path(str(topic.get("id", "")))
    body = json.dumps(topic, ensure_ascii=False, indent=1)
    if path is None or len(body) > MAX_SIZE:
        return False
    config.DATA_DIR.mkdir(exist_ok=True)
    # 쓰다가 컴퓨터가 꺼져도 원래 파일이 망가지지 않게, 다른 이름으로 다 쓴 뒤에 바꿔 놓는다
    temp = path.with_suffix(f".{secrets.token_hex(2)}.tmp")
    temp.write_text(body, encoding="utf-8")
    os.replace(temp, path)
    return True


def remove(topic_id: str) -> bool:
    """토픽 파일을 지운다. 지웠으면 True."""
    path = _path(topic_id)
    if path is None or not path.exists():
        return False
    path.unlink()
    return True
