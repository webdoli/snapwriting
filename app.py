"""'스냅라이팅' 웹 서버 (FastAPI).

실행: run_local.bat 을 더블클릭하거나, uvicorn app:app --reload
배포: Vercel에 올리면 이 파일의 `app`을 자동으로 찾아 띄운다(체험하기만 열린다).

주소 목록
- GET  /                        화면
- GET  /api/status              무엇을 할 수 있는지
- POST /api/warm                AI 모델을 미리 띄워 둔다
- GET  /api/topics              내 토픽 모두
- POST /api/topics              새 토픽
- PUT  /api/topics/{id}         토픽 저장
- DELETE /api/topics/{id}       토픽 지우기
- POST /api/photo               사진에서 글자 읽기(Windows) + 잘못 읽은 곳 교정(Claude, 키가 있을 때)
- POST /api/tidy                편집자 에이전트: 읽은 글 다듬기(교정한 글이면 줄만 잇기)
- POST /api/review              편집자 에이전트: 한국어 리뷰 쓰기 (진행 상황을 실시간으로 흘려보낸다)
- POST /api/translate           편집자 에이전트: 영어로 옮기기
- POST /api/grade               선생님 에이전트: 영작 한 문장 채점
- POST /api/explain             선생님 에이전트: 문법 해설
- GET  /api/samples             체험하기 목록
- GET  /api/samples/{id}        체험하기 하나

블로그 글은 서버를 거치지 않고 브라우저가 구글에 직접 보낸다(web/static/blogger.js).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from functools import lru_cache
from typing import Iterator

from fastapi import BackgroundTasks, Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from snapwriting import config, store
from snapwriting.claude import Claude
from snapwriting.config import AppError
from snapwriting.editor import Editor
from snapwriting.gemma import Gemma
from snapwriting.grammar import GrammarBook
from snapwriting.proofread import Proofreader
from snapwriting.schemas import ExplainRequest, GradeRequest, ReviewRequest, TidyRequest, TranslateRequest
from snapwriting.teacher import Teacher, explain_sample, grade_sample

log = logging.getLogger("snapwriting")
app = FastAPI(title="스냅라이팅", version="2.0")
app.mount("/static", StaticFiles(directory=config.WEB_DIR / "static"), name="static")


# 처음 쓸 때 한 번만 만든다(문법 카드를 읽고 검색 색인을 만드는 시간을 아낀다)
@lru_cache(maxsize=1)
def get_gemma() -> Gemma:
    """Ollama로 돌리는 Gemma에 묻는 창구를 돌려준다."""
    return Gemma()


@lru_cache(maxsize=1)
def get_editor() -> Editor:
    """편집자 에이전트(사진 글 다듬기, 리뷰 쓰기, 영어로 옮기기)를 돌려준다."""
    return Editor(get_gemma())


@lru_cache(maxsize=1)
def get_book() -> GrammarBook:
    """문법 카드 묶음을 읽고 검색 색인을 만들어 돌려준다."""
    return GrammarBook.load(config.GRAMMAR_DIR)


@lru_cache(maxsize=1)
def get_teacher() -> Teacher:
    """선생님 에이전트(채점과 해설)를 돌려준다."""
    return Teacher(get_book(), get_gemma(), Claude())


@lru_cache(maxsize=1)
def get_proofreader() -> Proofreader:
    """사진을 읽고 Claude로 교정하는 객체를 돌려준다."""
    return Proofreader(Claude())


@lru_cache(maxsize=1)
def load_samples() -> dict[str, dict]:
    """체험하기용 예시 글을 모두 읽어 이름별로 돌려준다."""
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(config.SAMPLE_DIR.glob("*.json"))}


def find_sample(sample_id: str, index: int = 0) -> dict:
    """이름과 문장 번호에 맞는 예시 글을 찾는다. 없으면 404."""
    found = load_samples().get(sample_id)  # 파일 경로를 만들지 않고 미리 읽어 둔 것 중에서만 찾는다
    if found is None or index >= len(found["review"]["lines"]):
        raise HTTPException(404, "그런 글이 없습니다.")
    return found


def only_at_home() -> None:
    """내 컴퓨터에서만 되는 일. 인터넷에 올린 서버에서는 막는다."""
    if config.is_public():
        raise HTTPException(503, "인터넷에 올린 체험판에서는 할 수 없습니다. 컴퓨터에서 실행해 주세요.")


@app.exception_handler(AppError)
def show_error(request: Request, error: AppError) -> JSONResponse:
    """우리가 예상한 오류는 그 말을 그대로 화면에 보여 준다."""
    return JSONResponse({"detail": str(error)}, status_code=502)


# ---------------------------------------------------------------- 화면과 정보
@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    """첫 화면(index.html)을 보낸다."""
    return FileResponse(config.WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/status")
def status() -> dict:
    """AI가 준비되었는지, 어떤 기능을 쓸 수 있는지 화면에 알려 준다."""
    ready, reason = get_gemma().status()
    return {
        "ready": ready,
        "reason": reason,
        "public": config.is_public(),
        "photos": config.can_read_photos(),
        "claude": config.can_ask_claude(),
        "proofread": config.can_proofread(),
        "model": config.GEMMA_MODEL,
        "google_client_id": config.google_client_id(),
    }


@app.post("/api/warm", status_code=202)
def warm(tasks: BackgroundTasks) -> dict:
    """답은 바로 주고, 모델을 띄우는 일은 뒤에서 한다."""
    only_at_home()

    def run() -> None:
        """모델을 미리 띄운다. 실패해도 여기서는 조용히 넘어간다."""
        try:
            get_gemma().warm_up()
        except AppError:
            pass  # 정말 쓸 때 다시 시도하고, 그때 오류를 알린다

    tasks.add_task(run)
    return {}


# ---------------------------------------------------------------- 내 토픽
@app.get("/api/topics")
def topics() -> list[dict]:
    """저장된 토픽을 모두 돌려준다. 인터넷에 올린 체험판에서는 빈 목록."""
    return [] if config.is_public() else store.load_all()


@app.post("/api/topics", status_code=201)
def new_topic(name: str = Body(min_length=1, max_length=80), by: str = Body(default="", max_length=80)) -> dict:
    """새 토픽(책 한 권)을 만든다."""
    only_at_home()
    topic = {"id": store.new_id(), "name": name.strip(), "by": by.strip(), "created": datetime.now().isoformat(timespec="seconds"), "stage": "collect", "pages": []}
    if not topic["name"]:
        raise HTTPException(422, "토픽 이름을 적어 주세요.")
    store.save(topic)
    return topic


@app.put("/api/topics/{topic_id}")
def save_topic(topic_id: str, topic: dict = Body()) -> dict:
    """화면에서 고친 토픽을 저장한다."""
    only_at_home()
    if store.load(topic_id) is None:  # 지운 토픽이 뒤늦게 온 저장 요청으로 되살아나지 않게
        raise HTTPException(404, "그런 토픽이 없습니다.")
    if topic.get("id") != topic_id or not store.save(topic):
        raise HTTPException(422, "토픽을 저장하지 못했습니다.")
    return {}


@app.delete("/api/topics/{topic_id}")
def remove_topic(topic_id: str) -> dict:
    """토픽을 지운다."""
    only_at_home()
    if not store.remove(topic_id):
        raise HTTPException(404, "그런 토픽이 없습니다.")
    return {}


# ---------------------------------------------------------------- 편집자 에이전트
@app.post("/api/photo")
async def photo(request: Request) -> dict:
    """사진을 요청 본문에 그대로 담아 보낸다. 교정을 못 했으면 Windows가 읽은 글과 그 까닭(note)을 준다."""
    only_at_home()
    if int(request.headers.get("content-length") or 0) > config.MAX_PHOTO:
        raise HTTPException(413, "사진이 너무 큽니다.")
    got = await run_in_threadpool(get_proofreader().read, await request.body())
    return {"text": got.text, "changes": got.changes, "proofread": got.proofread, "cost": got.cost, "note": got.note}


@app.post("/api/tidy")
def tidy(req: TidyRequest) -> dict:
    """사진에서 읽은 글의 줄을 잇고 잘못 읽은 글자를 고친다. Claude가 교정한 글이면 줄만 잇는다."""
    only_at_home()
    return get_editor().tidy(req.text, fix=not req.proofread)


@app.post("/api/review")
def review(req: ReviewRequest) -> StreamingResponse:
    """리뷰를 쓴다. 결과는 SSE(Server-Sent Events)로 한 줄씩 흘려보낸다."""
    only_at_home()
    return StreamingResponse(
        to_sse(get_editor().write(req)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},  # 중간에서 모았다 보내지 말라는 표시
    )


def to_sse(events: Iterator[dict]) -> Iterator[str]:
    """에이전트의 소식을 SSE 형식('data: ...' 한 줄과 빈 줄)으로 바꾼다."""

    def pack(event: dict) -> str:
        """소식 하나를 SSE 한 덩이('data: ...'와 빈 줄)로 만든다."""
        return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    try:
        yield from map(pack, events)
    except AppError as e:
        yield pack({"type": "error", "message": str(e)})
    except Exception:  # 예상하지 못한 오류: 자세한 내용은 서버 기록에만 남기고, 화면에는 알리기만 한다
        log.exception("리뷰를 쓰다가 오류")
        yield pack({"type": "error", "message": "서버에서 예상하지 못한 오류가 났습니다."})


@app.post("/api/translate")
def translate(req: TranslateRequest) -> dict:
    """리뷰를 한국어와 영어 문장의 짝을 지켜 영어로 옮긴다."""
    only_at_home()
    return get_editor().translate(req)


# ---------------------------------------------------------------- 선생님 에이전트
@app.post("/api/grade")
def grade(req: GradeRequest) -> dict:
    """영어 문장을 채점한다. 체험하기 예시면 저장된 답으로 먼저 채점한다."""
    if req.sample:
        sample = find_sample(req.sample, req.index)
        saved = grade_sample(sample, req.index, req.text)
        if saved:
            return saved
        if not get_gemma().status()[0]:
            return {"result": "invalid", "message": "이 컴퓨터에는 AI가 없어 준비된 답만 채점할 수 있어요. 아래의 ‘예시 답’을 눌러 보세요."}
        line = sample["review"]["lines"][req.index]
        req = req.model_copy(update={"ko": line["ko"], "en": line["en"]})
    only_at_home()
    if not req.ko or not req.en:
        raise HTTPException(422, "채점할 문장이 없습니다.")
    return get_teacher().grade(req)


@app.post("/api/explain")
def explain(req: ExplainRequest) -> dict:
    """틀린 문장을 문법 카드에 기대어 설명한다. 체험하기 예시면 저장된 해설을 먼저 쓴다."""
    if req.sample and req.by == "gemma":
        saved = explain_sample(find_sample(req.sample, req.index), req.index, req.text, get_book())
        if saved:
            return saved
    only_at_home()
    if req.by == "claude" and not config.can_ask_claude():
        raise HTTPException(503, "Claude API 키가 없습니다.")
    return get_teacher().explain(req)


# ---------------------------------------------------------------- 체험하기
@app.get("/api/samples")
def samples() -> list[dict]:
    """체험하기 예시 글의 목록(이름, 지은이, 문장 수)을 돌려준다."""
    return [{"id": i, "name": s["name"], "by": s["by"], "count": len(s["review"]["lines"])} for i, s in load_samples().items()]


@app.get("/api/samples/{sample_id}")
def sample(sample_id: str) -> dict:
    """예시 글 하나를 돌려준다. 채점과 해설은 빼고 화면에서 눌러 넣을 예시 답만 담는다."""
    found = find_sample(sample_id)
    # 채점과 해설은 빼고, 화면에서 눌러 넣을 예시 답만 보낸다
    tries = [[{"text": a["text"], "ok": not a.get("fixed")} for a in answers if a.get("show")] for answers in found["answers"]]
    return {**{k: found[k] for k in ("name", "by", "origin", "pages", "review")}, "tries": tries}
