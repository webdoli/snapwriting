"""웹 서버의 주소들, 체험하기 자료, 인터넷에 올렸을 때 막히는 것."""
from __future__ import annotations

import json
from types import SimpleNamespace as NS

import pytest
from conftest import GOOD, GOOD_N, FakeGemma, passed
from fastapi.testclient import TestClient

import app as web
from snapwriting import config, prompts
from snapwriting.claude import Claude
from snapwriting.editor import Editor
from snapwriting.proofread import Checked
from snapwriting.teacher import Teacher

REVIEW = {"name": "낙엽을 태우면서", "by": "이효석", "excerpts": [{"text": "낙엽 타는 냄새 같이 좋은 것이 있을까.", "thought": "나는 빨래를 갤 때 그런 기분이 든다."}]}


@pytest.fixture()
def gemma():
    """테스트마다 새 가짜 Gemma를 쓴다."""
    return FakeGemma()


@pytest.fixture()
def client(monkeypatch, tmp_path, book, gemma):
    """깨끗한 서버. 토픽은 임시 폴더에 저장하고, 모델 자리에는 가짜를 세운다."""
    for name in ("ANTHROPIC_API_KEY", "VERCEL", "GOOGLE_CLIENT_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(web, "get_gemma", lambda: gemma)
    monkeypatch.setattr(web, "get_editor", lambda: Editor(gemma))
    monkeypatch.setattr(web, "get_teacher", lambda: Teacher(book, gemma, Claude()))
    return TestClient(web.app)


def events(res) -> list[dict]:
    """SSE 응답을 소식 목록으로 읽는다."""
    return [json.loads(part[6:]) for part in res.text.split("\n\n") if part.startswith("data: ")]


# ================================================================ 화면과 상태
def test_pages(client):
    """첫 화면과 정적 파일이 열리고, static 밖의 파일은 열리지 않는다."""
    assert "스냅라이팅" in client.get("/").text
    for name in ("util.js", "app.js", "collect.js", "review.js", "write.js", "share.js", "publish.js", "anchor.js", "blogger.js", "style.css"):
        assert client.get(f"/static/{name}").status_code == 200, name
    assert client.get("/static/../app.py").status_code == 404


def test_status(client, monkeypatch):
    """상태 정보가 AI 준비 여부와 쓸 수 있는 기능을 알려 준다."""
    got = client.get("/api/status").json()
    assert got["ready"] and not got["public"] and not got["claude"] and not got["proofread"] and got["model"] == config.GEMMA_MODEL
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "abc.apps.googleusercontent.com")
    got = client.get("/api/status").json()
    assert got["claude"] and got["google_client_id"] == "abc.apps.googleusercontent.com"


# ================================================================ 토픽
def test_topic_life(client):
    """토픽을 만들고 저장하고 지우며, 지운 토픽은 되살아나지 않는다."""
    made = client.post("/api/topics", json={"name": " 낙엽을 태우면서 ", "by": "이효석"}).json()
    assert made["name"] == "낙엽을 태우면서" and made["stage"] == "collect" and made["pages"] == []
    made["pages"].append({"id": "p1", "text": "낙엽 타는 냄새", "sentences": [{"t": "낙엽 타는 냄새", "on": True}], "thought": ""})
    assert client.put(f"/api/topics/{made['id']}", json=made).status_code == 200
    assert client.get("/api/topics").json() == [made]
    assert client.delete(f"/api/topics/{made['id']}").status_code == 200
    assert client.put(f"/api/topics/{made['id']}", json=made).status_code == 404  # 지운 것이 되살아나지 않는다
    assert client.get("/api/topics").json() == []


def test_topic_needs_a_name(client):
    """이름이 비어 있는 토픽은 만들지 않는다."""
    assert client.post("/api/topics", json={"name": "   "}).status_code == 422
    assert client.post("/api/topics", json={"name": ""}).status_code == 422


def test_topic_id_must_match(client):
    """주소의 토픽 id와 본문의 id가 다르면 저장하지 않는다."""
    made = client.post("/api/topics", json={"name": "책"}).json()
    assert client.put(f"/api/topics/{made['id']}", json={**made, "id": "0000aaaa"}).status_code == 422


# ================================================================ 편집자
def test_review_streams_steps_then_the_review(client, gemma):
    """리뷰 쓰기는 진행 단계를 흘려보낸 뒤 리뷰를 보낸다."""
    gemma.answers += [GOOD, passed(GOOD_N, 1)]
    res = client.post("/api/review", json=REVIEW)
    assert res.headers["content-type"].startswith("text/event-stream")
    got = events(res)
    assert got[0] == {"type": "step", "text": "초안을 쓰고 있어요."} and got[-1]["type"] == "review"


def test_review_error_is_sent_as_an_event(client, gemma):
    """리뷰를 쓰다 난 오류는 오류 소식으로 보내고, 자세한 내용은 숨긴다."""
    gemma.answers.append(RuntimeError("뜻밖의 오류"))
    assert events(client.post("/api/review", json=REVIEW))[-1] == {"type": "error", "message": "서버에서 예상하지 못한 오류가 났습니다."}


def test_review_needs_an_excerpt(client):
    """발췌 없이는 리뷰를 쓰지 않는다."""
    assert client.post("/api/review", json={**REVIEW, "excerpts": []}).status_code == 422


def test_tidy(client, gemma):
    """글 다듬기 요청이 바뀐 곳 목록을 돌려준다."""
    gemma.answers.append({"text": "낙엽 타는 냄새 같이 좋은 것이 있을까."})
    assert client.post("/api/tidy", json={"text": "낙엽 타는 냄새 같이\n좋은 것이 있을까."}).json()["changes"] == []


def test_photo_is_read_and_proofread(client, monkeypatch):
    """사진을 보내면 읽고 교정한 글과 고친 곳, 든 돈을 돌려준다."""
    got = Checked("아침에 쓴 글은 더 솔직하다.", [{"now": "솔직하다.", "was": "솔직하마.", "by": "claude"}], proofread=True, cost=0.02)
    monkeypatch.setattr(web, "get_proofreader", lambda: NS(read=lambda image: got))
    res = client.post("/api/photo", content=b"jpeg", headers={"content-type": "image/jpeg"}).json()
    assert res == {"text": got.text, "changes": got.changes, "proofread": True, "cost": 0.02, "note": ""}


def test_tidy_after_proofreading_only_joins(client, gemma):
    """교정한 글을 다듬을 때는 줄만 잇는다."""
    gemma.answers.append({"text": "아침에 쓴 글은 더 솔직했다."})
    got = client.post("/api/tidy", json={"text": "아침에 쓴 글은 더 솔\n직하다.", "proofread": True}).json()
    assert got["text"] == "아침에 쓴 글은 더 솔직하다." and gemma.asked[-1]["system"] == prompts.JOIN


def test_photo_size_limit(client):
    """너무 큰 사진은 받지 않는다(413)."""
    res = client.post("/api/photo", content=b"x", headers={"content-length": str(config.MAX_PHOTO + 1), "content-type": "image/jpeg"})
    assert res.status_code == 413


# ================================================================ 선생님
TRY = {"text": "I readed Benjamin Franklin's autobiography.", "ko": "나는 벤저민 프랭클린의 자서전을 읽었다.", "en": "I read Benjamin Franklin's autobiography."}


def test_grade(client, gemma):
    """채점 요청이 틀렸다는 결과와 고친 문장을 돌려준다."""
    gemma.answers += [{"fixed": TRY["en"]}, {"verdict": prompts.GRAMMAR_WRONG}]
    got = client.post("/api/grade", json=TRY).json()
    assert got["result"] == "wrong" and got["fixed"] == TRY["en"]


def test_explain_with_claude_needs_a_key(client):
    """API 키가 없으면 Claude 해설을 할 수 없다고 알린다(503)."""
    assert client.post("/api/explain", json={**TRY, "fixed": TRY["en"], "by": "claude"}).status_code == 503


# ================================================================ 체험하기
def test_samples_are_complete(client):
    """체험하기 예시마다 문장, 영어, 낱말, 틀린 예와 맞는 예, 해설이 다 갖추어져 있다."""
    listed = client.get("/api/samples").json()
    assert len(listed) >= 2
    for item in listed:
        s = web.load_samples()[item["id"]]
        lines = s["review"]["lines"]
        assert len(s["answers"]) == len(lines) == item["count"]
        assert s["origin"] and all(p["sentences"] for p in s["pages"])
        for line, answers in zip(lines, s["answers"]):
            assert line["ko"] and line["en"] and 2 <= len(line["words"]) <= 3
            assert any(a["fixed"] for a in answers) and any(not a["fixed"] for a in answers)  # 틀린 예와 맞는 예가 하나씩은 있다
            for a in answers:
                if a["fixed"]:
                    assert a["points"] and all(p["why"] for p in a["points"])


def test_sample_hides_the_grades(client):
    """예시 글을 보낼 때 채점과 해설은 빼고, 이상한 이름은 찾지 않는다."""
    item = client.get("/api/samples").json()[0]
    got = client.get(f"/api/samples/{item['id']}").json()
    assert "answers" not in got and "fixed" not in json.dumps(got["tries"])
    assert client.get("/api/samples/../app").status_code == 404


def test_sample_grading_needs_no_model(client, gemma, monkeypatch):
    """체험하기 예시는 AI 없이 저장된 답으로 채점하고 해설한다."""
    monkeypatch.setenv("VERCEL", "1")  # 인터넷에 올린 서버라고 치자
    sample_id = client.get("/api/samples").json()[0]["id"]
    s = web.load_samples()[sample_id]
    wrong = next(a for a in s["answers"][0] if a["fixed"])
    base = {"sample": sample_id, "index": 0}
    got = client.post("/api/grade", json={**base, "text": wrong["text"]}).json()
    assert got["result"] == "wrong" and got["fixed"] == wrong["fixed"]
    assert client.post("/api/grade", json={**base, "text": s["review"]["lines"][0]["en"]}).json() == {"result": "correct"}
    lesson = client.post("/api/explain", json={**base, "ko": "가", "text": wrong["text"], "fixed": wrong["fixed"]}).json()
    assert lesson["by"] == "saved" and lesson["points"]
    assert gemma.asked == []


def test_public_server_only_opens_the_samples(client, monkeypatch):
    """인터넷에 올린 서버에서는 체험하기만 열고 나머지는 막는다."""
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    got = client.get("/api/status").json()
    assert got["public"] and not got["ready"] and not got["claude"] and not got["photos"]
    assert client.get("/api/topics").json() == []
    assert client.post("/api/topics", json={"name": "책"}).status_code == 503
    assert client.post("/api/review", json=REVIEW).status_code == 503
    assert client.post("/api/grade", json=TRY).status_code == 503
    assert client.post("/api/photo", content=b"x").status_code == 503
    sample_id = client.get("/api/samples").json()[0]["id"]
    other = client.post("/api/grade", json={"sample": sample_id, "index": 0, "text": "I read a very different sentence now."}).json()
    assert other["result"] == "invalid" and "예시 답" in other["message"]
