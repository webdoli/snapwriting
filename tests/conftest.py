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
        """answers는 차례대로 돌려줄 답이다. dict, 예외, 또는 (system, prompt, schema)를 받는 함수."""
        self.answers = list(answers)
        self.asked: list[dict] = []  # 무엇을 물었는지 기록해 둔다

    def ask(self, system, prompt, schema, *, temperature=0.0, limit=4000):
        """물은 내용을 기록하고 준비된 답을 하나 꺼내 schema 모양으로 돌려준다. 예외면 던진다."""
        self.asked.append({"system": system, "prompt": prompt, "schema": schema, "limit": limit})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            answer = answer(system, prompt, schema)
        return schema.model_validate(answer)

    def warm_up(self):
        """가짜라서 띄울 모델이 없다."""
        pass

    def status(self):
        """체험판(인터넷 서버)이면 준비 안 됨, 아니면 준비됨."""
        return (False, "체험판") if config.is_public() else (True, "")


# ---------------------------------------------------------------- Claude SDK의 답 조각
USAGE = NS(input_tokens=1000, output_tokens=200, cache_creation_input_tokens=0, cache_read_input_tokens=0)


def text_block(data) -> NS:
    """Claude 답의 글 덩이를 흉내 낸다. dict는 JSON 글로 바꾼다."""
    return NS(type="text", text=data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))


def call_block(query: str, id: str = "call1") -> NS:
    """Claude가 문법 카드 검색 도구를 부르는 덩이를 흉내 낸다."""
    return NS(type="tool_use", id=id, name="search_grammar", input={"query": query})


def message(*blocks, stop: str | None = None) -> NS:
    """Claude 답 한 통을 흉내 낸다. 도구 부름이 있으면 stop_reason이 tool_use."""
    has_call = any(b.type == "tool_use" for b in blocks)
    return NS(content=list(blocks), usage=USAGE, stop_reason=stop or ("tool_use" if has_call else "end_turn"))


class FakeClaudeClient:
    """anthropic.Anthropic() 대신. client.messages.stream(...)만 흉내 낸다."""

    def __init__(self, *answers):
        """answers는 요청마다 차례대로 돌려줄 답(메시지 또는 예외)이다."""
        self.answers = list(answers)
        self.requests: list[dict] = []
        self.messages = self

    def stream(self, **request):
        """요청을 기록하고, 다음 답을 돌려주는 스트림을 만든다."""
        self.requests.append({**request, "messages": list(request["messages"])})
        answer = self.answers.pop(0)

        class Stream:
            """anthropic SDK의 스트림처럼 with 문에서 쓰는 가짜."""
            def __enter__(self):
                """준비된 답이 예외면 여기서 던진다."""
                if isinstance(answer, Exception):
                    raise answer
                return self

            def __exit__(self, *exc):
                """예외를 삼키지 않는다."""
                return False

            def get_final_message(self):
                """준비된 답을 돌려준다."""
                return answer

        return Stream()


# ---------------------------------------------------------------- 자료
def review(*sentences: str, title: str = "작은 천국") -> dict:
    """문장들로 한 묶음짜리 리뷰를 만든다."""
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
    """실제 문법 카드 묶음을 한 번 읽어 모든 테스트가 함께 쓴다."""
    return GrammarBook.load(config.GRAMMAR_DIR)
