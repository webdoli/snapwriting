"""교정: Windows 문자 인식이 잘못 읽은 곳을 Claude가 사진과 견주어 찾아 고친다.

    사진 ─▶ 글자 읽기(Windows, 무료) ─▶ 교정(Claude, 사진 한 장에 2센트쯤) ─▶ 줄 잇기(Gemma, editor.tidy)

Claude에게 글 전체를 다시 쓰게 하지 않고 '틀린 구절 → 맞는 구절'만 받는다. 답이 짧아 싸고, 사진에 없는 문장을 지어 넣을 틈이 없다.
고칠 구절이 글에서 딱 한 곳만 가리킬 때만 바꾼다.

2026-12-10 사용자의 책 사진 3장으로 견주었다. 사진을 키우거나 대비를 높여 다시 읽으면 고친 만큼 새로 틀렸고
(잘못 읽은 곳 26곳 → 20곳 남짓), 이 방법은 22번의 고침으로 26곳을 모두 바로잡고 새로 틀린 곳이 없었다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Callable

from pydantic import BaseModel

from . import config, ocr, prompts
from .claude import Claude, OverLimit
from .config import AppError

LONGEST = 400  # 고칠 구절 하나의 최대 길이(글자). 이보다 길면 고치는 게 아니라 새로 쓰는 것이다


# Claude가 고친 한 곳: 잘못 읽은 구절과 바른 구절
class Fix(BaseModel):
    wrong: str
    right: str


# Claude 교정의 답: 고친 곳들
class Fixes(BaseModel):
    fixes: list[Fix]


@dataclass
class Checked:
    """사진 한 장을 읽고 교정한 결과."""

    text: str
    changes: list[dict] = field(default_factory=list)  # Claude가 고친 낱말 [{now, was, by}]. 화면에 점선으로 보인다
    proofread: bool = False  # Claude가 사진과 맞춰 보았는가(고친 곳이 없어도 True)
    cost: float = 0.0  # 이번 교정에 든 돈(USD, 추정치)
    note: str = ""  # 교정하지 못한 까닭
    retry: bool = False  # 나중에 다시 하면 될 수 있는 실패(인터넷, Claude 서버, 크레딧)


class Proofreader:
    """사진을 Windows로 읽고, Claude가 사진과 맞춰 보며 잘못 읽은 곳을 고친다."""
    def __init__(self, claude: Claude | None = None, read: Callable[..., ocr.Reading] = ocr.read):
        """claude는 교정에 쓸 Claude 창구, read는 사진 글자 읽기(테스트에서 바꿔 끼운다)다."""
        self.claude = claude or Claude()
        self.ocr = read

    def read(self, image: bytes) -> Checked:
        """사진을 읽고 교정한다. 교정을 못 해도 Windows가 읽은 글은 돌려준다(까닭은 note에). 글자를 못 읽으면 AppError."""
        if not config.can_proofread():
            return Checked(self.ocr(image).text)
        reading = self.ocr(image, small_edge=config.PROOF_EDGE)
        if not reading.small:
            return Checked(reading.text, note="사진을 Claude에게 보낼 크기로 줄이지 못해 교정하지 않았습니다.")
        try:
            answer, cost = self.claude.look(
                system=prompts.PROOFREAD, image=reading.small, text=f"<기계가읽은글>\n{reading.text}\n</기계가읽은글>", schema=Fixes
            )
        except OverLimit as e:  # 다음 달까지는 다시 해도 같다
            return Checked(reading.text, note=str(e))
        except AppError as e:
            return Checked(reading.text, note=f"Claude 교정을 하지 못했습니다. {e}", retry=True)
        text, changes = apply(reading.text, answer.fixes)
        return Checked(text, changes, proofread=True, cost=cost)


def apply(text: str, fixes: list[Fix]) -> tuple[str, list[dict]]:
    """고칠 곳을 글에 넣는다. 글에서 딱 한 곳만 가리키는 것만 넣고, 바뀐 낱말들을 돌려준다."""
    changes: list[dict] = []
    for f in fixes:
        if not f.wrong.strip() or f.wrong == f.right or max(len(f.wrong), len(f.right)) > LONGEST:
            continue
        spot = find_once(text, f.wrong)
        if spot is None:
            continue
        start, end = spot
        changes += changed_words(text[start:end], f.right)
        text = text[:start] + f.right + text[end:]
    return text, changes


def find_once(text: str, part: str) -> tuple[int, int] | None:
    """part가 글에 딱 한 번 나오는 자리. 글자 그대로는 없으면 빈칸과 줄바꿈의 차이는 눈감고 찾는다."""
    count = text.count(part)
    if count == 1:
        start = text.index(part)
        return start, start + len(part)
    if count > 1:
        return None
    found = list(re.finditer(r"\s+".join(re.escape(w) for w in part.split()), text))
    return found[0].span() if len(found) == 1 else None


def changed_words(was: str, now: str) -> list[dict]:
    """고친 구절에서 바뀐 낱말만. 화면은 now를 글에서 찾아 점선을 긋고, 마우스를 올리면 was를 보여 준다."""
    a, b = was.split(), now.split()
    out = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal" and j2 > j1:  # 지우기만 한 곳(사진에 없는 글자)은 짚을 낱말이 없다
            out.append({"now": " ".join(b[j1:j2]), "was": " ".join(a[i1:i2]), "by": "claude"})
    return out
