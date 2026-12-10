"""테스트 공통 준비물.

테스트는 실제 AI 모델을 부르지 않는다. Gemma와 Claude 자리에 가짜를 세워 정해 둔 답을 차례로 내놓게 하고,
나머지 코드(규칙 검사, 되돌려 보내기, 채점 순서, 저장, 주소)가 올바로 움직이는지만 본다.
그래서 Ollama가 없는 컴퓨터에서도, 요금 없이, 몇 초 만에 돈다.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from snapwriting import config  # noqa: E402
from snapwriting.grammar import GrammarBook  # noqa: E402


@pytest.fixture(autouse=True)
def private_data(tmp_path, monkeypatch):
    """테스트마다 빈 data 폴더를 쓴다. 진짜 토픽과 Claude 사용액 기록(claude_spend.json)을 건드리지 않는다."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")


class FakeGemma:
    """Gemma 대신. answers를 차례로 하나씩 돌려준다. 함수를 넣으면 (system, prompt, schema)를 받아 답을 만든다."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked: list[dict] = []  # 무엇을 물었는지 기록해 둔다

    def ask(self, system, prompt, schema, *, temperature=0.0, limit=4000):
        self.asked.append({"system": system, "prompt": prompt, "schema": schema, "limit": limit})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            answer = answer(system, prompt, schema)
        return schema.model_validate(answer)

    def warm_up(self):
        pass

    def status(self):
        return (False, "체험판") if config.is_public() else (True, "")


# ---------------------------------------------------------------- Claude SDK의 답 조각
USAGE = NS(input_tokens=1000, output_tokens=200, cache_creation_input_tokens=0, cache_read_input_tokens=0)


def text_block(data) -> NS:
    return NS(type="text", text=data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))


def call_block(query: str, id: str = "call1") -> NS:
    return NS(type="tool_use", id=id, name="search_grammar", input={"query": query})


def message(*blocks, stop: str | None = None) -> NS:
    has_call = any(b.type == "tool_use" for b in blocks)
    return NS(content=list(blocks), usage=USAGE, stop_reason=stop or ("tool_use" if has_call else "end_turn"))


class FakeClaudeClient:
    """anthropic.Anthropic() 대신. client.messages.stream(...)만 흉내 낸다."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests: list[dict] = []
        self.messages = self

    def stream(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})
        answer = self.answers.pop(0)

        class Stream:
            def __enter__(self):
                if isinstance(answer, Exception):
                    raise answer
                return self

            def __exit__(self, *exc):
                return False

            def get_final_message(self):
                return answer

        return Stream()


# ---------------------------------------------------------------- 자료
def review(*sentences: str, title: str = "작은 천국") -> dict:
    return {"title": title, "parts": [{"heading": "", "sentences": list(sentences)}]}


# 저자가 말하듯 쓴 요약 세 문장과, 끝에 따로 모은 내 생각 한 문장
GOOD = {"title": "작은 천국", "parts": [
    {"heading": "", "sentences": ["낙엽 타는 냄새는 갓 볶은 커피 냄새 같다.", "그 냄새를 맡으면 생활의 의욕이 솟는다.", "그래서 가을이 오면 낙엽을 긁어모아 태운다."]},
    {"heading": config.MY_PART, "sentences": ["나는 빨래를 갤 때 그런 기분이 든다."]},
]}
GOOD_N = 4  # GOOD의 문장 수


def passed(n: int, thoughts: int = 0) -> dict:
    """사실 확인 단계의 '모두 근거가 있다'는 답. 생각은 모두 마지막 문장에 담겼다고 답한다."""
    return {**{f"s{i}": {"basis": "근거", "ok": True} for i in range(1, n + 1)}, **{f"t{i}": n for i in range(1, thoughts + 1)}}


@pytest.fixture(scope="session")
def book() -> GrammarBook:
    return GrammarBook.load(config.GRAMMAR_DIR)
