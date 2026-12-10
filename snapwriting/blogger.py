"""이 컴퓨터가 혼자 구글 블로거에 글을 올린다(드라이브 정리에서 쓴다).

화면의 '발행' 단추는 브라우저가 그때그때 로그인해서 올린다(web/static/blogger.js).
드라이브 정리는 아무도 없을 때 돌므로, 처음 한 번 브라우저로 로그인해서 받은 '갱신 토큰'을 이 컴퓨터에 두고 쓴다.

    google/client_secret_….json  구글 클라우드에서 내려받은 '데스크톱 앱' 클라이언트 (사람이 넣는다)
    google/token.json             로그인하면 생기는 갱신 토큰과 고른 블로그

두 파일 모두 블로그에 글을 쓸 수 있는 열쇠다. 화면에 찍거나 어디에 올리지 않는다(.gitignore, .vercelignore).
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from . import config
from .config import AppError

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/blogger/v3"
SCOPE = "https://www.googleapis.com/auth/blogger"
TOKEN_FILE = "token.json"
LOGIN_WAIT = 300  # 브라우저에서 로그인을 기다리는 시간(초)

SIGN_IN = "블로거에 로그인하지 않았습니다. drive_setup.bat을 실행해 로그인해 주세요."
SIGN_IN_AGAIN = "구글 로그인이 풀렸습니다. drive_setup.bat을 다시 실행해 로그인해 주세요."
OFFLINE = "구글에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요."
BLOCKED = "구글이 글쓰기를 막았습니다. 구글 클라우드에서 Blogger API를 켰는지, 블로그 주인 계정으로 로그인했는지 확인해 주세요."


class Gone(Exception):
    """찾는 글이 블로그에 없다(지웠다)."""


ENABLE_LINK = re.compile(r"https://console\.(?:developers|cloud)\.google\.com/apis/api/blogger\.googleapis\.com/overview\?project=[\w-]+")


def refusal(answer: str) -> str:
    """구글이 403으로 막은 까닭을 사람이 할 일로 바꿔 적는다. 구글의 답에는 까닭과, API를 켜는 주소가 들어 있다."""
    low = answer.lower()
    if any(word in low for word in ("service_disabled", "accessnotconfigured", "has not been used", "it is disabled")):
        link = ENABLE_LINK.search(answer)
        how = f"아래 주소를 열어 '사용'을 누르고, 2~3분 뒤 다시 실행해 주세요.\n{link[0]}" if link else "구글 클라우드의 API 라이브러리에서 Blogger API를 찾아 '사용'을 눌러 주세요."
        return "데스크톱 앱 클라이언트를 만든 구글 클라우드 프로젝트에서 Blogger API가 꺼져 있습니다. " + how
    if "insufficient" in low:
        return SCOPE_MISSING
    return BLOCKED


SCOPE_MISSING = "로그인할 때 블로그 권한을 허용하지 않았습니다. drive_setup.bat을 다시 실행해 다시 로그인하고, 로그인 창에서 Blogger 항목에 체크한 뒤 허용해 주세요."


class Blogger:
    """구글 블로거 API로 글을 올리고 고친다. 구글 로그인(OAuth) 토큰도 여기서 다룬다."""
    def __init__(self, client: httpx.Client | None = None, folder: Path | None = None):
        """client는 구글에 요청을 보낼 HTTP 클라이언트(테스트에서는 가짜), folder는 열쇠 파일과 토큰을 두는 폴더다."""
        self.client = client or httpx.Client(timeout=30)
        self.folder = folder or config.GOOGLE_DIR
        self.access, self.expires = "", 0.0

    # ------------------------------------------------------------ 열쇠
    def app_keys(self) -> tuple[str, str]:
        """구글 클라우드에서 내려받은 '데스크톱 앱' 클라이언트 파일의 (클라이언트 ID, 클라이언트 보안 비밀번호)."""
        for path in sorted(self.folder.glob("client_secret*.json")):
            try:
                app = json.loads(path.read_text(encoding="utf-8"))["installed"]
                return app["client_id"], app["client_secret"]
            except (OSError, ValueError, KeyError, TypeError):
                continue
        raise AppError(
            f"구글 클라이언트 파일이 없습니다. 구글 클라우드에서 '데스크톱 앱' 클라이언트를 만들고, "
            f"내려받은 JSON 파일(client_secret_….json)을 {self.folder} 폴더에 넣어 주세요."
        )

    def saved(self) -> dict:
        """저장해 둔 토큰과 고른 블로그 정보를 읽는다. 없거나 깨졌으면 빈 dict."""
        try:
            return json.loads((self.folder / TOKEN_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save(self, **values) -> None:
        """주어진 값을 저장된 정보에 덧붙여 토큰 파일에 쓴다."""
        self.folder.mkdir(exist_ok=True)
        (self.folder / TOKEN_FILE).write_text(json.dumps({**self.saved(), **values}, ensure_ascii=False, indent=1), encoding="utf-8")

    def ready(self) -> bool:
        """로그인했고 올릴 블로그도 골랐는가."""
        mine = self.saved()
        return bool(mine.get("refresh_token") and mine.get("blog_id"))

    # ------------------------------------------------------------ 로그인 (처음 한 번)
    def login(self, open_page: Callable[[str], object] = webbrowser.open, wait: int = LOGIN_WAIT) -> None:
        """브라우저로 구글 로그인 창을 열고, 허용하면 이 컴퓨터로 돌아오는 답에서 갱신 토큰을 받아 둔다.

        구글이 권하는 '설치한 앱' 방식이다. 이 컴퓨터 안에서만 열리는 작은 서버(127.0.0.1)가 구글의 답을 받는다.
        PKCE: 로그인을 시작한 프로그램만 그 답을 토큰으로 바꿀 수 있게 하는 확인 장치.
        """
        client_id, secret = self.app_keys()
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(16)
        answer: dict[str, str] = {}

        class Reply(BaseHTTPRequestHandler):
            """구글 로그인을 마친 브라우저가 돌아오는 주소를 받는 작은 웹 서버의 처리기."""
            def do_GET(self):  # noqa: N802 (http.server가 정한 이름)
                """돌아온 주소에서 일회용 코드를 꺼내고, 브라우저 창에 결과를 보여 준다."""
                query = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                if "state" in query:
                    answer.update(query)
                ok = query.get("state") == state and "code" in query
                page = "<h1>로그인되었습니다</h1><p>이 창을 닫고 검은 창으로 돌아가세요.</p>" if ok else "<h1>로그인하지 못했습니다</h1><p>검은 창의 안내를 봐 주세요.</p>"
                body = f"<!DOCTYPE html><meta charset='utf-8'><title>스냅라이팅</title>{page}".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                """요청 기록을 화면에 찍지 않는다."""
                pass  # 주소에 담긴 일회용 코드를 화면에 찍지 않는다

        server = HTTPServer(("127.0.0.1", 0), Reply)
        server.timeout = 1
        redirect = f"http://127.0.0.1:{server.server_port}/"
        url = AUTH_URL + "?" + urlencode({
            "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
            "access_type": "offline", "prompt": "consent",  # 갱신 토큰을 받으려면 둘 다 필요하다
            "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
        })
        try:
            open_page(url)
            deadline = time.monotonic() + wait
            while not answer and time.monotonic() < deadline:
                server.handle_request()
        finally:
            server.server_close()

        if answer.get("error") == "access_denied":
            raise AppError("블로그에 글을 쓰도록 허용하지 않으셨습니다. 다시 실행해 '허용'을 눌러 주세요.")
        if answer.get("state") != state or "code" not in answer:
            raise AppError("구글 로그인을 마치지 못했습니다. 다시 실행해 주세요.")
        body = self._token_request({
            "code": answer["code"], "client_id": client_id, "client_secret": secret,
            "code_verifier": verifier, "grant_type": "authorization_code", "redirect_uri": redirect,
        }, "구글 로그인을 마치지 못했습니다. 다시 실행해 주세요.")
        if SCOPE not in body.get("scope", SCOPE).split():  # 로그인 창에서 권한 항목의 체크를 풀고 허용할 수도 있다
            raise AppError(SCOPE_MISSING)
        if not body.get("refresh_token"):
            raise AppError("구글이 갱신 토큰을 주지 않았습니다. 다시 실행해 주세요.")
        self._save(refresh_token=body["refresh_token"])
        self._keep(body)

    def choose(self, blog: dict) -> None:
        """글을 올릴 블로그를 정해 저장한다."""
        self._save(blog_id=blog["id"], blog_name=blog.get("name", ""))

    # ------------------------------------------------------------ 출입증(액세스 토큰)
    def _token_request(self, form: dict, refused: str) -> dict:
        """구글 토큰 서버에 요청을 보내고 답을 돌려준다. 거절되면 refused를 오류 메시지로 쓴다."""
        try:
            res = self.client.post(TOKEN_URL, data=form)
        except httpx.HTTPError as e:
            raise AppError(OFFLINE) from e
        if res.status_code in (400, 401):
            raise AppError(refused)
        if res.status_code != 200:
            raise AppError(f"구글 로그인 서버가 오류를 돌려주었습니다({res.status_code}). 잠시 뒤 다시 시도해 주세요.")
        return res.json()

    def _keep(self, body: dict) -> None:
        """받은 접근 토큰과 만료 시각을 기억한다. 만료 1분 전부터는 새로 받는다."""
        self.access = body["access_token"]
        self.expires = time.time() + int(body.get("expires_in", 3600)) - 60

    def _token(self) -> str:
        """한 시간쯤 쓸 수 있는 출입증. 다 되면 갱신 토큰으로 새로 받는다."""
        if self.access and time.time() < self.expires:
            return self.access
        refresh = self.saved().get("refresh_token")
        if not refresh:
            raise AppError(SIGN_IN)
        client_id, secret = self.app_keys()
        self._keep(self._token_request({"client_id": client_id, "client_secret": secret, "refresh_token": refresh, "grant_type": "refresh_token"}, SIGN_IN_AGAIN))
        return self.access

    def _call(self, method: str, path: str, **options) -> dict:
        """블로거 API를 부르고, 구글이 돌려준 오류를 알아듣기 쉬운 한국어 메시지로 바꾼다. 글이 지워졌으면(404) Gone."""
        try:
            res = self.client.request(method, API + path, headers={"Authorization": f"Bearer {self._token()}"}, **options)
        except httpx.HTTPError as e:
            raise AppError(OFFLINE) from e
        if res.status_code == 404:
            raise Gone()
        if res.status_code == 401:
            self.access = ""
            raise AppError(SIGN_IN_AGAIN)
        if res.status_code == 403:
            raise AppError(refusal(res.text))
        if res.status_code >= 300:
            raise AppError(f"구글 블로거가 오류를 돌려주었습니다({res.status_code}). 잠시 뒤 다시 시도해 주세요.")
        return res.json() if res.content else {}

    # ------------------------------------------------------------ 블로그와 글
    def blogs(self) -> list[dict]:
        """로그인한 사람의 블로그 목록 [{id, name, url}]"""
        try:
            return self._call("GET", "/users/self/blogs").get("items", [])
        except Gone:
            return []

    def post(self, title: str, content: str, labels: list[str], *, draft: bool, before: dict | None = None) -> dict:
        """글을 올린다. before(지난번에 이 프로그램이 올린 글)가 그때 모습 그대로면 그 글을 고친다.

        사람이 블로거에서 고쳤거나 게시했거나 지운 글은 덮어쓰지 않고 새 글을 만든다.
        돌려주는 값: {id, url, status, updated, edit, fresh(새로 만들었나), kept(사람이 손댄 글이 있어 그대로 두었나)}
        """
        blog = self.saved().get("blog_id")
        if not blog:
            raise AppError(SIGN_IN)
        body = {"kind": "blogger#post", "title": title, "content": content, "labels": labels}
        kept = False
        if before and before.get("id"):
            try:
                now = self._call("GET", f"/blogs/{blog}/posts/{before['id']}", params={"view": "AUTHOR"})
            except Gone:
                now = None
            if now and now.get("updated") == before.get("updated") and now.get("status") == before.get("status"):
                whole = {**body, "id": before["id"], "blog": {"id": blog}}  # PUT은 글 전체를 바꾸므로 글과 블로그의 번호도 담는다
                return self._pack(blog, self._call("PUT", f"/blogs/{blog}/posts/{before['id']}", json=whole), before["status"], fresh=False)
            kept = now is not None
        done = self._call("POST", f"/blogs/{blog}/posts", params={"isDraft": "true" if draft else "false"}, json=body)
        return {**self._pack(blog, done, "DRAFT" if draft else "LIVE", fresh=True), "kept": kept}

    @staticmethod
    def _pack(blog: str, post: dict, status: str, *, fresh: bool) -> dict:
        """블로거의 답에서 필요한 것(글 id, 주소, 상태, 고친 시각, 편집 주소)만 추린다."""
        return {
            "id": post["id"], "url": post.get("url", ""), "status": post.get("status", status), "updated": post.get("updated", ""),
            "edit": f"https://www.blogger.com/blog/post/edit/{blog}/{post['id']}", "fresh": fresh, "kept": False,
        }
