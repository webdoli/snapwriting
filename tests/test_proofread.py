"""Claude 교정: 고칠 곳 넣기, Claude에게 보내는 요청, 한 달 한도, 오류.

Windows 문자 인식과 Claude 자리에 가짜를 세운다. 요금이 들지 않는다.
"""
from __future__ import annotations

import base64
import json
from datetime import datetime

import anthropic
import pytest
from conftest import FakeClaudeClient, FakeGemma, message, text_block

from snapwriting import config, prompts, store
from snapwriting.claude import Claude, OverLimit, record, spent_this_month
from snapwriting.ocr import Reading
from snapwriting.proofread import Fix, Proofreader, apply, changed_words
from snapwriting.schemas import ExplainRequest
from snapwriting.teacher import Teacher

# Windows가 읽은 글: '솔직하다'를 '솔직하마'로 잘못 읽었고, 문단이 아닌 곳에 빈 줄을 넣었다
READ = "아침에 쓴 글은 더 솔직하마. 잠이 덜 깬\n\n머리는 꾸밀 줄을 모른다.\n산책은 생각을 정리하는\n가장 쉬운 방법이다."


def fixes(*pairs: tuple[str, str]) -> list[Fix]:
    """(잘못 읽은 구절, 바른 구절) 짝들로 Claude가 고친 곳의 목록을 만든다."""
    return [Fix(wrong=w, right=r) for w, r in pairs]


# ================================================================ 고칠 곳 넣기
def test_a_fix_goes_in_and_the_changed_word_is_reported():
    """고친 곳을 글에 넣고 바뀐 낱말을 알려 준다."""
    text, changes = apply(READ, fixes(("더 솔직하마. 잠이", "더 솔직하다. 잠이")))
    assert "더 솔직하다. 잠이" in text
    assert changes == [{"now": "솔직하다.", "was": "솔직하마.", "by": "claude"}]


def test_a_wrong_blank_line_goes_even_if_quoted_without_it():
    """Claude가 빈 줄을 빼고 옮겨 적어도 같은 곳을 찾아, 잘못 들어간 빈 줄을 없앤다."""
    # Claude가 빈 줄을 빼고 옮겨 적어도, 빈칸과 줄바꿈만 다르면 같은 곳으로 찾는다
    text, changes = apply(READ, fixes(("덜 깬\n머리는", "덜 깬 머리는")))
    assert "덜 깬 머리는" in text and "\n\n" not in text and changes == []


def test_unclear_or_too_long_fixes_are_skipped():
    """어디인지 모호하거나 글에 없는 구절, 고치기보다 새로 쓰는 것은 넣지 않는다."""
    twice = "아침 글. 아침 글."
    assert apply(twice, fixes(("아침 글", "저녁 글")))[0] == twice  # 두 곳 중 어디인지 모른다
    assert apply(READ, fixes(("없는 구절", "새 구절")))[0] == READ
    assert apply(READ, fixes((READ[:30], "새로 쓴 글 " * 60)))[0] == READ  # 고치는 게 아니라 새로 쓰는 것


def test_a_missing_word_shows_as_added():
    """빠진 낱말을 채우면 더한 낱말로 알린다."""
    assert changed_words("생각도\n찾는다", "생각도 차례를\n찾는다") == [{"now": "차례를", "was": "", "by": "claude"}]


# ================================================================ Claude에게 묻기
def proofreader(client, monkeypatch, *, small: bytes = b"jpeg", on: bool = True) -> tuple[Proofreader, list[int]]:
    """Windows 문자 인식 대신 READ를 주는 가짜를 쓴다. seen: 작은 사진을 몇 픽셀로 달라고 했는지."""
    monkeypatch.setattr(config, "can_proofread", lambda: on)
    seen: list[int] = []

    def ocr(image: bytes, *, small_edge: int = 0) -> Reading:
        """줄인 사진을 달라고 했는지 기록하고, 정해 둔 글을 읽은 것처럼 준다."""
        seen.append(small_edge)
        return Reading(READ, small if small_edge else b"")

    return Proofreader(Claude(client), read=ocr), seen


def test_claude_sees_the_photo_and_the_text(monkeypatch):
    """Claude에게 줄인 사진과 Windows가 읽은 글을 함께 보내고, 고친 곳과 든 돈을 기록한다."""
    client = FakeClaudeClient(message(text_block({"fixes": [{"wrong": "더 솔직하마.", "right": "더 솔직하다."}]})))
    me, seen = proofreader(client, monkeypatch)
    got = me.read(b"photo")

    assert got.proofread and got.cost > 0 and got.note == "" and not got.retry
    assert "더 솔직하다." in got.text and got.changes == [{"now": "솔직하다.", "was": "솔직하마.", "by": "claude"}]
    assert seen == [config.PROOF_EDGE]
    request = client.requests[0]
    image, text = request["messages"][0]["content"]
    assert image["source"] == {"type": "base64", "media_type": "image/jpeg", "data": base64.standard_b64encode(b"jpeg").decode()}
    assert READ in text["text"] and request["system"] == prompts.PROOFREAD and request["model"] == config.CLAUDE_MODEL
    assert "tools" not in request
    assert spent_this_month() == pytest.approx(got.cost)  # 쓴 돈을 적어 두었다


def test_without_a_key_only_windows_reads(monkeypatch):
    """교정을 쓸 수 없으면 Windows가 읽은 글만 쓰고 Claude를 부르지 않는다."""
    client = FakeClaudeClient()
    me, seen = proofreader(client, monkeypatch, on=False)
    got = me.read(b"photo")
    assert got.text == READ and not got.proofread and got.note == "" and client.requests == [] and seen == [0]


def test_over_the_monthly_limit_claude_is_not_called(monkeypatch):
    """이번 달 한도를 다 썼으면 Claude를 부르지 않고 그 까닭을 남긴다."""
    monkeypatch.setattr(config, "CLAUDE_MONTH_LIMIT", 5.0)
    record(5.0)
    client = FakeClaudeClient()
    me, _ = proofreader(client, monkeypatch)
    got = me.read(b"photo")
    assert got.text == READ and not got.proofread and not got.retry and "한도($5)" in got.note and client.requests == []


def test_when_claude_fails_the_windows_text_is_kept_and_marked_for_retry(monkeypatch):
    """Claude가 실패하면 Windows가 읽은 글을 쓰고, 다음에 다시 하도록 표시한다."""
    me, _ = proofreader(FakeClaudeClient(anthropic.APIConnectionError(request=None)), monkeypatch)
    got = me.read(b"photo")
    assert got.text == READ and not got.proofread and got.retry and "인터넷" in got.note


def test_without_a_small_copy_there_is_no_proofreading(monkeypatch):
    """사진을 줄이지 못하면 교정하지 않고 그 까닭을 남긴다."""
    client = FakeClaudeClient()
    me, _ = proofreader(client, monkeypatch, small=b"")
    got = me.read(b"photo")
    assert got.text == READ and not got.proofread and not got.retry and "줄이지 못해" in got.note and client.requests == []


# ================================================================ 한 달 한도
def test_spending_adds_up_by_month():
    """쓴 돈은 달별로 더해지고, 요금 파일은 토픽으로 읽히지 않는다."""
    record(0.5)
    record(0.25)
    assert spent_this_month() == pytest.approx(0.75)
    data = json.loads((config.DATA_DIR / config.SPEND_FILE).read_text(encoding="utf-8"))
    assert list(data) == [f"{datetime.now():%Y-%m}"]
    assert store.load_all() == []  # 같은 폴더에 있어도 토픽으로 읽히지 않는다


def test_the_limit_also_stops_explanations(book, monkeypatch):
    """한도를 다 썼으면 Claude 해설도 막는다."""
    monkeypatch.setattr(config, "CLAUDE_MONTH_LIMIT", 1.0)
    record(1.0)
    client = FakeClaudeClient()
    req = ExplainRequest(ko="나는 아침에 글을 썼다.", text="I writed in the morning.", fixed="I wrote in the morning.", by="claude")
    with pytest.raises(OverLimit, match="한도"):
        Teacher(book, FakeGemma(), Claude(client)).explain(req)
    assert client.requests == []
