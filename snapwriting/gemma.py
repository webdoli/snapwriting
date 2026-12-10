"""내 컴퓨터에서 도는 AI 모델 Gemma를 부른다.

Ollama(https://ollama.com)가 모델을 띄워 주고, 우리는 HTTP로 묻고 답을 받는다. 글이 컴퓨터 밖으로 나가지 않고 요금도 없다.
답은 항상 정해진 JSON 모양으로 받는다(구조화 출력). 작은 모델일수록 자유롭게 쓰게 두면 형식을 자주 어긴다.
"""
from __future__ import annotations

import json
import time
from typing import Any, Type

import httpx
from pydantic import BaseModel, ValidationError

from . import config
from .config import AppError

# 기억하는 글의 길이(토큰). 호출마다 달라지면 모델을 다시 띄우느라 수십 초가 걸리므로 하나로 고정한다.
CONTEXT = 8192
KEEP = "30m"  # 마지막으로 쓴 뒤 이만큼 모델을 메모리에 남겨 둔다

# 답을 한 번에 받으면 '느리지만 쓰는 중'과 '멈춤'을 가릴 수 없다. 그래서 조각조각 받으면서 둘을 따로 잰다.
IDLE = 90  # 이만큼(초) 한 조각도 오지 않으면 멈춘 것으로 본다. 모델을 처음 띄우는 시간(10~30초)보다 넉넉하게
TOTAL = 600  # 조각이 오고 있어도 한 번 묻는 데 이보다 오래 걸리면 그만둔다
STUCK = (
    "AI가 멈춰서 새로 띄우도록 해 두었습니다. 그래픽카드를 많이 쓰는 프로그램이 켜져 있다면 닫고, 한 번 더 시도해 주세요. "
    "자주 그러면 README의 'AI가 멈추거나 느릴 때'를 보세요."
)
OFFLINE = "AI 프로그램(Ollama)에 연결하지 못했습니다. Ollama가 켜져 있는지 확인해 주세요."
FAILED = "AI 프로그램(Ollama)에서 오류가 났습니다. 잠시 뒤 다시 시도해 주세요."


def load_options() -> dict:
    """모델을 띄우는 방식. 부를 때마다 똑같이 보낸다. 하나라도 다르면 Ollama가 모델을 다시 띄우느라 수십 초가 걸린다."""
    return {"num_ctx": CONTEXT, **({"num_gpu": config.GEMMA_GPU_LAYERS} if config.GEMMA_GPU_LAYERS else {})}


class Gemma:
    """Ollama로 내 컴퓨터에서 돌리는 Gemma에 묻는 창구."""
    def __init__(self, client: httpx.Client | None = None):
        """client는 Ollama 서버에 요청을 보낼 HTTP 클라이언트다(테스트에서는 가짜)."""
        self.client = client or httpx.Client(base_url=config.OLLAMA_URL, timeout=httpx.Timeout(300, connect=3))

    def ask(self, system: str, prompt: str, schema: Type[BaseModel], *, temperature: float = 0.0, limit: int = 4000) -> Any:
        """한 번 묻고, schema 모양의 답을 받는다.

        temperature: 0이면 늘 같은 답, 클수록 다양한 답. 채점은 0, 글쓰기는 조금 높게 둔다.
        limit: 답의 최대 길이(토큰). 작은 모델은 가끔 같은 말을 끝없이 되풀이하므로 여기서 끊고, 조금 다르게 한 번 더 묻는다.
        """
        for heat in (temperature, temperature + 0.4):
            data = self._chat(system, prompt, schema, heat, limit)
            if data.get("done_reason") != "length":
                break
        else:
            raise AppError("AI의 답이 너무 길어 중간에 잘렸습니다. 문장을 줄여 다시 시도해 주세요.")
        try:
            return schema.model_validate_json(data["message"]["content"])
        except (ValidationError, KeyError) as e:
            raise AppError("AI가 약속한 형식과 다른 답을 냈습니다. 다시 시도해 주세요.") from e

    def _chat(self, system: str, prompt: str, schema: Type[BaseModel], temperature: float, limit: int) -> dict:
        """대화 한 번을 보낸다. 답은 schema 모양의 JSON으로, 조각조각 흘려 받는다."""
        body = {
            "model": config.GEMMA_MODEL,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "format": schema.model_json_schema(),
            "think": False,  # 길게 생각하게 하면 답이 수십 배 느려진다. 대신 검토하는 단계를 따로 둔다
            "stream": True,
            "keep_alive": KEEP,
            "options": {"temperature": temperature, "num_predict": limit, **load_options()},
        }
        return self._stream("/api/chat", body)

    def _stream(self, path: str, body: dict) -> dict:
        """답을 조각조각 받아 이어 붙인다. 마지막 조각(done_reason 등)에 이어 붙인 글을 담아 돌려준다."""
        start, pieces, last, stuck = time.monotonic(), [], {}, False
        try:
            # read 시간 제한은 '조각과 조각 사이'에 걸린다. 그래서 IDLE이 곧 '아무것도 오지 않은 시간'이 된다
            with self.client.stream("POST", path, json=body, timeout=httpx.Timeout(IDLE, connect=3)) as res:
                if res.status_code == 404:
                    raise AppError(f"AI 모델이 없습니다. 명령 창에서 ollama pull {config.GEMMA_MODEL} 을 실행해 주세요.")
                if res.status_code != 200:
                    raise AppError(FAILED)
                for line in res.iter_lines():
                    if not line.strip():
                        continue
                    last = json.loads(line)
                    if "error" in last:
                        raise AppError(FAILED)
                    pieces.append(last.get("message", {}).get("content", ""))
                    if time.monotonic() - start > TOTAL:
                        stuck = True
                        break  # with를 빠져나가며 연결을 끊으면 Ollama도 쓰던 답을 그만둔다
        except httpx.TimeoutException:
            stuck = True
        except (httpx.HTTPError, json.JSONDecodeError) as e:
            raise AppError(OFFLINE) from e
        if stuck:
            self.unload()
            raise AppError(STUCK)
        return {**last, "message": {"role": "assistant", "content": "".join(pieces)}}

    def unload(self) -> None:
        """모델을 메모리에서 내린다. 다음에 물으면 Ollama가 새로 띄운다.

        그래픽카드가 다른 프로그램으로 붐빌 때 올라간 모델은, 그 프로그램을 닫은 뒤에도 느리거나 멈춘 채로 남는다.
        내렸다가 다시 띄우는 것 말고는 되살릴 방법이 없다.
        """
        try:
            self.client.post("/api/generate", json={"model": config.GEMMA_MODEL, "keep_alive": 0}, timeout=30)
        except httpx.HTTPError:
            pass  # 내리지 못해도 화면에 보일 안내는 같다

    def warm_up(self) -> None:
        """모델을 미리 메모리에 올려 둔다. 처음 올릴 때 30초 넘게 걸리기도 해서, 사용자가 글을 고르는 동안 해 둔다."""
        self._post("/api/generate", {"model": config.GEMMA_MODEL, "keep_alive": KEEP, "options": load_options()})

    def status(self) -> tuple[bool, str]:
        """쓸 수 있는지와, 못 쓴다면 무엇을 하면 되는지."""
        if config.is_public():
            return False, "인터넷에 올린 체험판입니다. 내 사진으로 해 보려면 컴퓨터에서 실행해 주세요."
        try:
            models = [m["name"] for m in self.client.get("/api/tags", timeout=3).json()["models"]]
        except (httpx.HTTPError, KeyError, ValueError):
            return False, "AI 프로그램(Ollama)이 꺼져 있습니다. 시작 메뉴에서 Ollama를 켜고 새로고침해 주세요."
        if not {config.GEMMA_MODEL, f"{config.GEMMA_MODEL}:latest"} & set(models):
            return False, f"AI 모델이 없습니다. 명령 창에서 ollama pull {config.GEMMA_MODEL} 을 실행해 주세요."
        return True, ""

    def _post(self, path: str, body: dict) -> dict:
        """조각으로 나누지 않고 한 번에 받는다. 모델을 띄우기만 할 때 쓴다."""
        try:
            res = self.client.post(path, json=body)
        except httpx.TimeoutException as e:
            raise AppError("AI를 띄우는 데 5분이 넘게 걸렸습니다. 그래픽카드를 많이 쓰는 프로그램을 닫고 다시 시도해 주세요.") from e
        except httpx.HTTPError as e:
            raise AppError(OFFLINE) from e
        if res.status_code == 404:
            raise AppError(f"AI 모델이 없습니다. 명령 창에서 ollama pull {config.GEMMA_MODEL} 을 실행해 주세요.")
        if res.status_code != 200:
            raise AppError(FAILED)
        return res.json()
