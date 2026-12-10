"""Gemma를 부르는 길: 조각으로 받은 답을 잇고, 멈추거나 너무 오래 걸리면 모델을 내려 다음에 새로 띄우게 한다.

실제 Ollama 대신 httpx의 가짜 연결(MockTransport)에 정해 둔 답을 돌려주게 한다.
"""
from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel

from snapwriting import config
from snapwriting import gemma as gemma_module
from snapwriting.config import AppError
from snapwriting.gemma import Gemma


class Answer(BaseModel):
    text: str


def ollama(chat):
    """chat(request)이 /api/chat의 답을 만든다. 모델을 내리라는 요청은 따로 모아 둔다."""
    unloads: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if request.url.path == "/api/generate" and body.get("keep_alive") == 0:
            unloads.append(body["model"])
            return httpx.Response(200, json={"done": True})
        return chat(request)

    return Gemma(httpx.Client(base_url="http://ollama", transport=httpx.MockTransport(handle))), unloads


def pieces(*chunks: dict) -> bytes:
    """Ollama가 조각마다 한 줄씩 보내는 JSON."""
    return "\n".join(json.dumps(c, ensure_ascii=False) for c in chunks).encode()


def test_pieces_are_joined():
    def chat(request):
        assert json.loads(request.content)["stream"] is True
        return httpx.Response(200, content=pieces(
            {"message": {"content": '{"text": "낙엽'}, "done": False},
            {"message": {"content": ' 냄새"}'}, "done": False},
            {"message": {"content": ""}, "done": True, "done_reason": "stop"},
        ))

    gemma, unloads = ollama(chat)
    assert gemma.ask("system", "prompt", Answer).text == "낙엽 냄새" and unloads == []


@pytest.mark.parametrize("layers", [0, 44])
def test_gpu_layers_are_sent_the_same_way_every_time(monkeypatch, layers):
    """띄우는 방식이 묻기와 미리 띄우기에서 다르면 Ollama가 모델을 다시 띄운다."""
    monkeypatch.setattr(config, "GEMMA_GPU_LAYERS", layers)
    sent: list[dict] = []

    def chat(request):
        sent.append(json.loads(request.content)["options"])
        return httpx.Response(200, content=pieces({"message": {"content": '{"text": "낙엽"}'}, "done": True, "done_reason": "stop"}))

    gemma, _ = ollama(chat)
    gemma.ask("system", "prompt", Answer)
    gemma.warm_up()
    asked, warmed = sent
    assert asked.get("num_gpu") == warmed.get("num_gpu") == (layers or None)
    assert asked["num_ctx"] == warmed["num_ctx"]


def test_silence_unloads_the_model():
    """조각이 한동안 오지 않으면 멈춘 것으로 보고, 모델을 내려 다음 시도는 새로 띄운 모델로 하게 한다."""
    def chat(request):
        raise httpx.ReadTimeout("조각이 오지 않음", request=request)

    gemma, unloads = ollama(chat)
    with pytest.raises(AppError, match="새로 띄우도록"):
        gemma.ask("system", "prompt", Answer)
    assert unloads == [config.GEMMA_MODEL]


def test_taking_too_long_unloads_the_model(monkeypatch):
    monkeypatch.setattr(gemma_module, "TOTAL", -1)  # 첫 조각부터 시간이 다 된 것으로
    gemma, unloads = ollama(lambda request: httpx.Response(200, content=pieces({"message": {"content": "{"}, "done": False})))
    with pytest.raises(AppError, match="새로 띄우도록"):
        gemma.ask("system", "prompt", Answer)
    assert unloads == [config.GEMMA_MODEL]


def test_error_in_the_middle_of_the_answer():
    gemma, unloads = ollama(lambda request: httpx.Response(200, content=pieces({"error": "out of memory"})))
    with pytest.raises(AppError, match="오류가 났습니다"):
        gemma.ask("system", "prompt", Answer)
    assert unloads == []


def test_missing_model():
    gemma, _ = ollama(lambda request: httpx.Response(404, json={"error": "model not found"}))
    with pytest.raises(AppError, match="ollama pull"):
        gemma.ask("system", "prompt", Answer)
