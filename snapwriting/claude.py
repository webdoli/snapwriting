"""Claude API를 부른다. 요금이 드는 일은 둘뿐이다.

- 교정(proofread.py): 사진에서 읽은 글을 사진과 견주어 잘못 읽은 곳을 찾는다. 사진 한 장에 2센트쯤.
- 해설: 사용자가 '한 번 더 물어보기'를 눌렀을 때. 모델이 도구를 쓰고 싶다고 하면 도구를 대신 실행해 결과를 돌려주고,
  답이 나올 때까지 되풀이한다(에이전트 루프).

달마다 쓴 돈을 data/claude_spend.json에 적고, config.CLAUDE_MONTH_LIMIT에 이르면 그달에는 더 부르지 않는다.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import threading
from datetime import datetime
from typing import Any, Callable, Type

import anthropic
from pydantic import BaseModel, ValidationError

from . import config
from .config import AppError


class OverLimit(AppError):
    """이번 달 한도를 다 썼다."""


class Claude:
    """Claude API에 묻는 창구. 쓴 돈을 적어 두고 달마다 한도를 지킨다."""
    def __init__(self, client: Any = None):
        """client는 Anthropic 클라이언트다. 테스트에서는 가짜를 넣고, 없으면 처음 쓸 때 만든다."""
        self._client = client

    @property
    def client(self) -> Any:
        """Anthropic 클라이언트를 처음 쓸 때 만든다."""
        if self._client is None:
            self._client = anthropic.Anthropic()  # 키는 환경변수 ANTHROPIC_API_KEY 에서 SDK가 직접 읽는다
        return self._client

    def ask(self, *, system: str, prompt: str, tool: dict, run: Callable[[dict], str], schema: Type[BaseModel]) -> tuple[Any, list[dict], float]:
        """묻고, 도구를 실행해 주고, schema 모양의 답을 받는다. (답, 도구에 넣은 값들, 비용)"""
        messages: list[dict] = [{"role": "user", "content": prompt}]
        used: list[dict] = []
        cost = 0.0
        for turn in range(1, config.MAX_EXPLAIN_TURNS + 1):
            last = turn == config.MAX_EXPLAIN_TURNS  # 마지막 차례에는 도구를 못 쓰게 해 답을 내게 한다
            message = self._call(system, messages, schema, tool=tool, allow_tools=not last)
            cost += cost_of(message)
            calls = [b for b in message.content if b.type == "tool_use"]
            if not calls:
                break
            messages.append({"role": "assistant", "content": message.content})
            used += [c.input for c in calls]
            messages.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": c.id, "content": run(c.input)} for c in calls]})
        return parse(message, schema), used, cost

    def look(self, *, system: str, image: bytes, text: str, schema: Type[BaseModel]) -> tuple[Any, float]:
        """사진(JPEG) 한 장과 글을 함께 보여 주고 schema 모양의 답을 한 번에 받는다. (답, 비용)"""
        content = [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.standard_b64encode(image).decode()}},
            {"type": "text", "text": text},
        ]
        message = self._call(system, [{"role": "user", "content": content}], schema)
        return parse(message, schema), cost_of(message)

    def _call(self, system: str, messages: list[dict], schema: Type[BaseModel], *, tool: dict | None = None, allow_tools: bool = True) -> Any:
        """한 번 요청한다. 이번 달 한도를 넘었으면 묻지 않고, 받은 답의 요금을 기록한다."""
        if spent_this_month() >= config.CLAUDE_MONTH_LIMIT:
            raise OverLimit(
                f"이번 달 Claude 한도(${config.CLAUDE_MONTH_LIMIT:g})를 다 썼습니다. 다음 달 1일부터 다시 씁니다. "
                "한도는 .env의 CLAUDE_MONTH_LIMIT로 바꿀 수 있습니다."
            )
        request: dict[str, Any] = {
            "model": config.CLAUDE_MODEL,
            "max_tokens": 4_000,
            "system": system,
            "messages": messages,
            "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": anthropic.transform_schema(schema)}},
        }
        if tool:
            request["tools"] = [tool]
            request["cache_control"] = {"type": "ephemeral"}  # 주고받는 동안 앞부분이 똑같으므로, 두 번째부터는 1/20 값으로 읽는다
            if not allow_tools:
                request["tool_choice"] = {"type": "none"}
        try:
            with self.client.messages.stream(**request) as stream:
                message = stream.get_final_message()
        except anthropic.APIError as e:
            raise AppError(_explain(e)) from e
        record(cost_of(message))  # 답이 잘렸어도 요금은 나간다
        if message.stop_reason in ("refusal", "max_tokens"):
            raise AppError("Claude가 답을 끝까지 내지 못했습니다. 다시 시도해 주세요.")
        return message


def parse(message: Any, schema: Type[BaseModel]) -> Any:
    """Claude가 낸 글을 schema 모양으로 읽는다. 모양이 다르면 AppError."""
    answer = "".join(b.text for b in message.content if b.type == "text")
    try:
        return schema.model_validate_json(answer)
    except ValidationError as e:
        raise AppError("Claude가 약속한 형식과 다른 답을 냈습니다. 다시 시도해 주세요.") from e


def _explain(e: anthropic.APIError) -> str:
    """SDK의 영어 오류를 사용자가 무엇을 하면 되는지 아는 말로 바꾼다."""
    if "credit balance" in str(e).lower():
        return "Claude API 크레딧이 부족합니다. Claude Console에서 충전해 주세요."
    if isinstance(e, anthropic.AuthenticationError):
        return "Claude API 키가 올바르지 않습니다. .env 파일을 확인해 주세요."
    if isinstance(e, anthropic.RateLimitError):
        return "요청이 몰려 잠시 막혔습니다. 1~2분 뒤에 다시 시도해 주세요."
    if isinstance(e, anthropic.APIConnectionError):
        return "Claude 서버에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요."
    return "Claude 서버가 바쁘거나 오류가 났습니다. 잠시 뒤 다시 시도해 주세요."


def cost_of(message: Any) -> float:
    """이번 호출의 비용 추정치(USD)."""
    u, price = message.usage, config.CLAUDE_PRICE
    tokens = (
        (u.input_tokens or 0) * price["input"]
        + (u.output_tokens or 0) * price["output"]
        + (u.cache_creation_input_tokens or 0) * price["cache_write"]
        + (u.cache_read_input_tokens or 0) * price["cache_read"]
    )
    return tokens / 1_000_000


# ---------------------------------------------------------------- 달마다 쓴 돈
_lock = threading.Lock()


def _month() -> str:
    """요금을 달별로 적는 열쇠(예: 2026-12)."""
    return f"{datetime.now():%Y-%m}"


def _spending() -> dict:
    """달별로 쓴 돈을 적은 파일을 읽는다. 없거나 깨졌으면 빈 dict."""
    try:
        data = json.loads((config.DATA_DIR / config.SPEND_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def spent_this_month() -> float:
    """이번 달에 Claude에 쓴 돈(USD, 추정치)."""
    try:
        return float(_spending().get(_month(), 0))
    except (TypeError, ValueError):
        return 0.0


def record(cost: float) -> None:
    """이번 달에 쓴 돈에 더한다. 쓰다가 꺼져도 파일이 깨지지 않게 다른 이름으로 다 쓴 뒤 바꿔 놓는다."""
    if cost <= 0:
        return
    with _lock:
        data = _spending()
        data[_month()] = round(spent_this_month() + cost, 6)
        path = config.DATA_DIR / config.SPEND_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(f".{secrets.token_hex(2)}.tmp")
        temp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        os.replace(temp, path)
