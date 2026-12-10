"""이 컴퓨터가 혼자 블로거에 올리는 길: 로그인, 출입증 갱신, 글 올리기와 고치기.

구글 대신 httpx의 가짜 연결(MockTransport)이 답한다. 진짜 구글에는 아무것도 보내지 않는다.
"""
from __future__ import annotations

import base64
import hashlib
import json
import threading
import urllib.request
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from snapwriting import blogger as blogger_module
from snapwriting.blogger import Blogger
from snapwriting.config import AppError


def keys(folder, kind: str = "installed") -> None:
    """구글 클라이언트 열쇠 파일을 흉내 내어 만든다. kind가 installed면 데스크톱 앱용."""
    (folder / "client_secret_test.json").write_text(json.dumps({kind: {"client_id": "cid", "client_secret": "secret"}}), encoding="utf-8")


def google(answer):
    """answer(request)이 답을 만든다. 받은 요청은 모아 둔다."""
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        """토큰 요청에는 가짜 토큰을 주고(refresh 토큰이 bad면 거절), 나머지는 answer에 맡긴다."""
        seen.append(request)
        if str(request.url) == blogger_module.TOKEN_URL:
            form = parse_qs(request.content.decode())
            if form.get("refresh_token") == ["bad"]:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "access", "expires_in": 3600, "refresh_token": "refresh"})
        return answer(request)

    return httpx.Client(transport=httpx.MockTransport(handle)), seen


def signed_in(tmp_path, answer, refresh: str = "refresh"):
    """이미 로그인해 블로그를 고른 상태를 만든다."""
    keys(tmp_path)
    (tmp_path / "token.json").write_text(json.dumps({"refresh_token": refresh, "blog_id": "B"}), encoding="utf-8")
    client, seen = google(answer)
    return Blogger(client, tmp_path), seen


def api(seen):
    """블로거 API에 보낸 요청만 (메서드, 경로, 쿼리)로 추린다."""
    return [(r.method, r.url.path, dict(r.url.params)) for r in seen if r.url.host == "www.googleapis.com"]


# ---------------------------------------------------------------- 열쇠
def test_without_the_client_file(tmp_path):
    """클라이언트 열쇠 파일이 없으면 데스크톱 앱 파일을 넣으라고 알린다."""
    with pytest.raises(AppError, match="데스크톱 앱"):
        Blogger(httpx.Client(), tmp_path).app_keys()


def test_a_web_client_file_is_not_enough(tmp_path):
    """웹용 클라이언트 파일은 받지 않는다."""
    keys(tmp_path, "web")  # 브라우저용 클라이언트 파일을 잘못 넣었다
    with pytest.raises(AppError, match="데스크톱 앱"):
        Blogger(httpx.Client(), tmp_path).app_keys()


def test_a_lost_login_asks_to_sign_in_again(tmp_path):
    """로그인이 풀렸으면 drive_setup.bat을 다시 실행하라고 알린다."""
    blogger, _ = signed_in(tmp_path, lambda r: httpx.Response(200, json={}), refresh="bad")
    with pytest.raises(AppError, match="drive_setup.bat을 다시"):
        blogger.blogs()


# ---------------------------------------------------------------- 글
def test_new_draft(tmp_path):
    """새 글은 임시글로 올리고, 접근 토큰을 붙여 보낸다."""
    blogger, seen = signed_in(tmp_path, lambda r: httpx.Response(200, json={"id": "P1", "status": "DRAFT", "updated": "t1"}))
    posted = blogger.post("제목", "<p>글</p>", ["독서리뷰"], draft=True)
    assert api(seen) == [("POST", "/blogger/v3/blogs/B/posts", {"isDraft": "true"})]
    assert seen[-1].headers["Authorization"] == "Bearer access"
    assert json.loads(seen[-1].content) == {"kind": "blogger#post", "title": "제목", "content": "<p>글</p>", "labels": ["독서리뷰"]}
    assert posted["edit"] == "https://www.blogger.com/blog/post/edit/B/P1" and posted["fresh"] and not posted["kept"]


def test_our_draft_is_updated_in_place(tmp_path):
    """지난번에 올린 임시글을 사람이 건드리지 않았으면 그 글을 고친다."""
    def answer(request):
        """글을 읽으면 지난번과 같은 임시글을, 고치면 새로 고친 시각을 준다."""
        if request.method == "GET":
            return httpx.Response(200, json={"id": "P1", "status": "DRAFT", "updated": "t1"})
        return httpx.Response(200, json={"id": "P1", "status": "DRAFT", "updated": "t2"})

    blogger, seen = signed_in(tmp_path, answer)
    posted = blogger.post("제목", "<p>더 긴 글</p>", [], draft=True, before={"id": "P1", "status": "DRAFT", "updated": "t1"})
    assert [m for m, _, _ in api(seen)] == ["GET", "PUT"]
    assert posted["updated"] == "t2" and not posted["fresh"]


def test_a_post_touched_by_a_person_is_left_alone(tmp_path):
    """블로거에서 고쳤거나 게시한 글은 덮어쓰지 않고 새 글을 만든다."""
    def answer(request):
        """글을 읽으면 사람이 게시한 글을, 올리면 새 임시글을 준다."""
        if request.method == "GET":
            return httpx.Response(200, json={"id": "P1", "status": "LIVE", "updated": "t9"})
        return httpx.Response(200, json={"id": "P2", "status": "DRAFT", "updated": "t10"})

    blogger, seen = signed_in(tmp_path, answer)
    posted = blogger.post("제목", "<p>글</p>", [], draft=True, before={"id": "P1", "status": "DRAFT", "updated": "t1"})
    assert [m for m, _, _ in api(seen)] == ["GET", "POST"]
    assert posted["id"] == "P2" and posted["kept"]


def test_a_deleted_post_is_made_again(tmp_path):
    """지난번 글이 지워졌으면 새로 만든다."""
    def answer(request):
        """글을 읽으면 없다(404)고, 올리면 새 임시글을 준다."""
        if request.method == "GET":
            return httpx.Response(404, json={"error": {"code": 404}})
        return httpx.Response(200, json={"id": "P2", "status": "DRAFT", "updated": "t10"})

    blogger, _ = signed_in(tmp_path, answer)
    posted = blogger.post("제목", "<p>글</p>", [], draft=True, before={"id": "P1", "status": "DRAFT", "updated": "t1"})
    assert posted["id"] == "P2" and not posted["kept"]


def test_blocked_by_google(tmp_path):
    """구글이 거절하면(403) Blogger API를 확인하라고 알린다."""
    blogger, _ = signed_in(tmp_path, lambda r: httpx.Response(403, json={}))
    with pytest.raises(AppError, match="Blogger API"):
        blogger.post("제목", "<p>글</p>", [], draft=True)


def test_a_disabled_api_comes_with_the_link_to_turn_it_on(tmp_path):
    """Blogger API가 꺼져 있으면 켜는 주소를 함께 알린다."""
    link = "https://console.developers.google.com/apis/api/blogger.googleapis.com/overview?project=123"
    answer = {"error": {"code": 403, "message": f"Blogger API has not been used in project 123 before or it is disabled. Enable it by visiting {link} then retry.", "status": "PERMISSION_DENIED"}}
    blogger, _ = signed_in(tmp_path, lambda r: httpx.Response(403, json=answer))
    with pytest.raises(AppError) as caught:
        blogger.blogs()
    assert "꺼져 있습니다" in str(caught.value) and str(caught.value).endswith(link)


def test_a_missing_permission_asks_to_sign_in_again(tmp_path):
    """블로거 권한 없이 로그인했으면 Blogger 항목에 체크하고 다시 로그인하라고 알린다."""
    answer = {"error": {"code": 403, "message": "Request had insufficient authentication scopes.", "status": "PERMISSION_DENIED"}}
    blogger, _ = signed_in(tmp_path, lambda r: httpx.Response(403, json=answer))
    with pytest.raises(AppError, match="Blogger 항목에 체크"):
        blogger.blogs()


# ---------------------------------------------------------------- 로그인
def browser(query: dict | None = None):
    """로그인 창 대신: 구글이 허용한 것처럼 이 컴퓨터의 작은 서버로 돌아온다. 받은 주소를 기록해 둔다."""
    opened: list[str] = []

    def open_page(url: str) -> None:
        """브라우저 대신 주소를 받아, 로그인을 마친 것처럼 돌아오는 주소를 부른다."""
        opened.append(url)
        sent = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        back = query or {"code": "one-time-code", "state": sent["state"]}
        target = sent["redirect_uri"] + "?" + "&".join(f"{k}={v}" for k, v in back.items())
        threading.Thread(target=lambda: urllib.request.urlopen(target, timeout=5).read(), daemon=True).start()

    return open_page, opened


def test_login_keeps_the_refresh_token(tmp_path):
    """로그인하면 일회용 코드를 토큰으로 바꾸고 refresh 토큰을 저장한다."""
    keys(tmp_path)
    client, seen = google(lambda r: httpx.Response(200, json={}))
    open_page, opened = browser()
    Blogger(client, tmp_path).login(open_page, wait=10)

    sent = {k: v[0] for k, v in parse_qs(urlparse(opened[0]).query).items()}
    assert sent["scope"] == blogger_module.SCOPE and sent["access_type"] == "offline" and sent["redirect_uri"].startswith("http://127.0.0.1:")
    form = {k: v[0] for k, v in parse_qs(seen[0].content.decode()).items()}
    assert form["code"] == "one-time-code" and form["grant_type"] == "authorization_code"
    challenge = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
    assert challenge == sent["code_challenge"]  # 로그인을 시작한 이 프로그램만 코드를 토큰으로 바꿀 수 있다
    assert json.loads((tmp_path / "token.json").read_text(encoding="utf-8")) == {"refresh_token": "refresh"}


def test_login_without_the_blog_permission(tmp_path):
    """로그인 창에서 블로그 권한의 체크를 풀고 허용하면, 토큰을 저장하지 않고 알려 준다."""
    keys(tmp_path)

    def handle(request):
        """블로거 권한이 빠진 토큰을 준다."""
        return httpx.Response(200, json={"access_token": "access", "expires_in": 3600, "refresh_token": "refresh", "scope": "openid"})

    with pytest.raises(AppError, match="Blogger 항목에 체크"):
        Blogger(httpx.Client(transport=httpx.MockTransport(handle)), tmp_path).login(browser()[0], wait=10)
    assert not (tmp_path / "token.json").exists()


def test_login_refused(tmp_path):
    """사용자가 로그인을 허용하지 않으면 오류로 알리고 아무것도 저장하지 않는다."""
    keys(tmp_path)
    client, seen = google(lambda r: httpx.Response(200, json={}))
    holder: dict = {}

    def open_page(url: str) -> None:
        """로그인 주소의 state를 기억하고, 거절했다는 답으로 돌아온다."""
        holder["state"] = parse_qs(urlparse(url).query)["state"][0]
        browser({"error": "access_denied", "state": holder["state"]})[0](url)

    with pytest.raises(AppError, match="허용하지 않으셨습니다"):
        Blogger(client, tmp_path).login(open_page, wait=10)
    assert seen == [] and not (tmp_path / "token.json").exists()


def test_an_answer_for_another_login_is_refused(tmp_path):
    """다른 로그인의 답(state가 다른 것)은 받지 않는다."""
    keys(tmp_path)
    client, seen = google(lambda r: httpx.Response(200, json={}))
    with pytest.raises(AppError, match="마치지 못했습니다"):
        Blogger(client, tmp_path).login(browser({"code": "stolen", "state": "someone-else"})[0], wait=10)
    assert seen == []
