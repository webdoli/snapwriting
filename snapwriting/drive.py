"""구글 드라이브 '독서리뷰' 폴더의 책 사진을 정리해 블로거에 올린다. 하루 한 번 drive_check.py가 부른다.

    독서리뷰/
      책 제목/                   ← 폴더 이름이 책 이름. '책 제목 - 지은이'로 지으면 지은이도 적는다
        IMG_….jpg …              ← 도서관에서 찍은 사진
        스냅라이팅 결과.txt        ← 이 프로그램이 남기는 결과. 드라이브를 거쳐 휴대폰에서도 보인다

새 사진이 있는 책만: 글자 읽기(Windows) → 교정(Claude, proofread.py) → 줄 잇기(Gemma) → 챕터와 제목(notebook.py) → 블로거(임시글) → 결과 남기기
책마다 '내 토픽'이 하나씩 생겨, 스냅라이팅 화면에서 그 책으로 리뷰와 영작도 할 수 있다.
구글 드라이브 데스크톱 앱이 드라이브를 이 컴퓨터의 폴더(G:\\내 드라이브)로 보여 주므로, 여기서는 폴더만 읽는다.
"""
from __future__ import annotations

import os
import secrets
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import config, notebook, store
from .blogger import Blogger
from .claude import spent_this_month
from .config import AppError
from .editor import Editor
from .proofread import Checked, Proofreader


def find_root() -> Path | None:
    """드라이브의 '독서리뷰' 폴더. .env의 DRIVE_DIR가 있으면 그것, 없으면 드라이브마다 '내 드라이브\\독서리뷰'를 찾아본다."""
    if config.DRIVE_DIR:
        root = Path(config.DRIVE_DIR)
        return root if root.is_dir() else None
    drives = os.listdrives() if hasattr(os, "listdrives") else [f"{c}:\\" for c in "DEFGHIJKLMNOPQRSTUVWXYZ"]
    for drive in drives:
        for mine in ("내 드라이브", "My Drive"):
            root = Path(drive) / mine / config.DRIVE_FOLDER
            try:
                if root.is_dir():
                    return root
            except OSError:
                continue
    return None


def book_name(folder: str) -> tuple[str, str]:
    """'책 제목 - 지은이' → ('책 제목', '지은이'). 지은이가 없으면 빈 문자열."""
    name, _, by = folder.rpartition(" - ")
    return (name.strip()[:80], by.strip()[:80]) if name.strip() else (folder.strip()[:80], "")


def photos_in(folder: Path) -> list[Path]:
    """폴더 안의 사진 파일을 모은다. 숨김 파일(.으로 시작하는 것)은 뺀다."""
    return [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in config.PHOTO_TYPES and not p.name.startswith(".")]


def fingerprint(files: list[Path]) -> dict[str, int]:
    """사진 이름 → 크기. 사진이 더해지거나 빠지거나 바뀌었는지 알아보는 데 쓴다."""
    return {f.name: f.stat().st_size for f in files}


def find_topic(folder: str) -> dict | None:
    """이 드라이브 폴더에서 만든 토픽을 찾는다. 없으면 None."""
    return next((t for t in store.load_all() if t.get("drive", {}).get("folder") == folder), None)


class Shelf:
    """'독서리뷰' 폴더의 책들을 하나씩 정리한다."""

    def __init__(self, editor: Editor, blogger: Blogger, read: Callable[[bytes], Checked] | None = None, say: Callable[[str], object] = print):
        """read는 사진을 읽는 함수(테스트에서 바꿔 끼운다), say는 진행 소식을 알릴 곳이다."""
        self.editor, self.blogger, self.say = editor, blogger, say
        self.read = read or Proofreader().read  # 사진 → 읽은 글(키가 있으면 Claude가 교정한 글)

    def run(self, root: Path) -> bool:
        """모든 책 폴더를 본다. 나중에 다시 해 볼 일(AI가 멈춤, 인터넷 끊김 등)이 남았으면 False."""
        done = True
        for folder in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
            try:
                self.book(folder)
            except AppError as e:
                done = False
                self.say(f"[{folder.name}] 정리하지 못했습니다: {e}")
                write_result(folder, [f"정리하지 못했습니다: {e}", "", "다음 확인 때 다시 해 봅니다."])
        return done

    def book(self, folder: Path) -> None:
        """책 폴더 하나를 정리한다: 새 사진 읽기 → 장 나누기 → 제목 짓기 → 블로거에 임시글로 올리기 → 결과 파일 남기기. 바뀐 사진이 없으면 아무것도 하지 않는다."""
        files = photos_in(folder)
        if not files:
            return
        topic = find_topic(folder.name) or new_topic(folder.name)
        drive = topic["drive"]
        prints = fingerprint(files)
        if drive.get("photos") == prints:
            return  # 지난번에 다 끝냈고, 그 뒤로 바뀐 사진이 없다
        self.say(f"[{folder.name}] 사진 {len(files)}장을 정리합니다.")

        # 1. 글자 읽기와 교정. 지난번에 읽은 사진은 다시 읽지 않는다(사람이 화면에서 고친 글과 쪽 번호도 그대로 둔다)
        known = {p["photo"]: p for p in topic["pages"] if p.get("photo") and p.get("size") == prints.get(p["photo"])}
        manual = [p for p in topic["pages"] if not p.get("photo")]  # 화면에서 직접 올린 쪽은 건드리지 않는다
        names = sorted(prints, key=notebook.natural)
        unread = {name: why for name, why in drive.get("unread", {}).items() if name in prints}
        # 교정까지 마친 글. 돈을 들인 것이므로 바로 저장하고, 쪽이 될 때까지 두어 다듬다가 멈춰도 다시 교정하지 않는다
        proofed = drive["proofed"] = {n: r for n, r in drive.get("proofed", {}).items() if r.get("size") == prints.get(n) and n not in known}
        for file in files:
            if file.name in known or file.name in proofed:
                continue
            unread.pop(file.name, None)
            try:
                got = self.read(read_bytes(file))
            except AppError as e:  # 글자가 없거나 열 수 없는 사진은 다시 해도 같으므로 적어 두고 넘어간다
                unread[file.name] = str(e)
                continue
            if got.retry:  # Claude가 답하지 않았다(인터넷, 서버, 크레딧). 이 책은 다음 확인 때 다시 한다
                raise AppError(got.note)
            proofed[file.name] = {"size": prints[file.name], "text": got.text, "changes": got.changes, "proofread": got.proofread, "note": got.note}
            drive["cost"] = round(drive.get("cost", 0) + got.cost, 6)
            store.save(topic)
        drive["unread"] = unread
        # 쪽마다 되풀이되는 머리글은 사진을 다 읽어야 알 수 있다
        heads = notebook.running_heads([proofed[n]["text"] for n in names if n in proofed], topic["name"])
        pages = []
        for name in names:
            if name in proofed:
                known[name] = self._page(name, proofed[name], heads)
                del proofed[name]
                topic["pages"] = [known[n] for n in names if n in known] + manual
                store.save(topic)  # 중간에 멈춰도 다듬은 쪽은 남는다
            if name in known:
                pages.append(known[name])
        topic["pages"] = pages + manual

        # 2. 챕터와 제목
        found = notebook.chapters([notebook.Page(p["photo"], p["text"], notebook.label_numbers(p.get("no", ""))) for p in pages])
        if not found:
            drive["photos"] = prints  # 사진이 바뀌기 전에는 다시 해도 같다
            store.save(topic)
            write_result(folder, ["사진에서 글자를 읽지 못했습니다. 밝은 곳에서 글자가 크게 나오도록 다시 찍어 올려 주세요.", "", *unread_lines(drive["unread"])])
            return
        notebook.name_chapters(self.editor.gemma, found, topic["name"], drive.get("titles", {}))
        drive["titles"] = {c.key(): c.title for c in found if c.title}
        drive["chapters"] = [{"label": c.label(), "title": c.title, "photos": [p.photo for p in c.parts]} for c in found]
        store.save(topic)

        # 3. 블로거. 실패하면 사진 목록을 적지 않으므로 다음 확인 때 올리기만 다시 한다(읽은 글과 제목은 남아 있다)
        posted = self.blogger.post(
            config.POST_TITLE.format(name=topic["name"]), notebook.to_html(found, topic["name"], topic["by"]), config.POST_LABELS,
            draft=not config.PUBLISH_NOW, before=drive.get("post"),
        )
        drive.update(photos=prints, post=posted, checked=datetime.now().isoformat(timespec="seconds"))
        store.save(topic)
        write_result(folder, report(found, posted, drive["unread"], [p["photo"] for p in pages if not p.get("no")], proof_lines(pages, drive)))
        self.say(f"[{folder.name}] 챕터 {len(found)}개를 블로거에 {'임시글로 ' if posted['status'] == 'DRAFT' else ''}올렸습니다.")

    def _page(self, photo: str, got: dict, heads: set[str]) -> dict:
        """사진 한 장의 쪽. 화면(web/static/collect.js)의 쪽과 같은 모양에 사진 이름과 크기, 교정 여부를 더했다."""
        raw = got["text"]
        numbers = notebook.page_numbers(raw)
        # AI가 멈추면 이 책은 다음에 다시 한다. Claude가 사진과 맞춰 고친 글이면 글자는 두고 줄만 잇는다
        tidied = self.editor.tidy(notebook.body(raw, heads), strict=True, fix=not got.get("proofread"))
        no = "" if not numbers else str(numbers[0]) if len(numbers) == 1 else f"{numbers[0]}-{numbers[-1]}"
        return {
            "id": secrets.token_hex(4), "no": no, "text": tidied["text"], "changes": got.get("changes", []) + tidied["changes"], "thought": "",
            "sentences": [{"t": s, "on": False} for s in notebook.sentences(tidied["text"])], "photo": photo, "size": got["size"],
            "proofread": bool(got.get("proofread")), "note": got.get("note", ""),
        }


def read_bytes(file: Path) -> bytes:
    """사진 파일을 읽는다. 드라이브에서 받아 오지 못하면 AppError."""
    try:
        return file.read_bytes()  # 드라이브 앱이 아직 내려받지 않은 사진이면 이때 받아 온다
    except OSError as e:
        raise AppError("구글 드라이브에서 사진을 받아 오지 못했습니다. 드라이브 앱이 켜져 있는지 확인해 주세요.") from e


def new_topic(folder: str) -> dict:
    """폴더 이름에서 책 이름과 지은이를 뽑아 새 토픽을 만든다."""
    name, by = book_name(folder)
    return {"id": store.new_id(), "name": name, "by": by, "created": datetime.now().isoformat(timespec="seconds"), "stage": "collect", "pages": [], "drive": {"folder": folder}}


# ---------------------------------------------------------------- 결과
def unread_lines(unread: dict[str, str]) -> list[str]:
    """읽지 못한 사진과 그 까닭을 결과 파일에 넣을 줄로 만든다."""
    return ["읽지 못한 사진", *[f" - {name}: {why}" for name, why in unread.items()], ""] if unread else []


def proof_lines(pages: list[dict], drive: dict) -> list[str]:
    """Claude 교정을 몇 장 했고 돈이 얼마 들었는지, 교정하지 못한 사진은 무엇인지."""
    lines = []
    checked = [p for p in pages if p.get("proofread")]
    if checked:
        fixed = sum(1 for p in checked for c in p.get("changes", []) if c.get("by") == "claude")
        lines += [
            f"Claude 교정: 사진 {len(checked)}장에서 잘못 읽은 곳 {fixed}곳을 고쳤습니다.",
            f" 이 책에 든 돈 약 ${drive.get('cost', 0):.2f} · 이번 달 ${spent_this_month():.2f} / 한도 ${config.CLAUDE_MONTH_LIMIT:g}",
        ]
    skipped = [p for p in pages if p.get("note")]
    if skipped:
        lines += ["Claude 교정 없이 Windows가 읽은 그대로 둔 사진", *[f" - {p['photo']}: {p['note']}" for p in skipped]]
    return lines + [""] if lines else []


def report(found: list[notebook.Chapter], posted: dict, unread: dict[str, str], no_number: list[str], proof: list[str] = ()) -> list[str]:
    """결과 파일에 적을 내용: 블로거 주소, 챕터 목록, 교정 결과, 읽지 못했거나 쪽 번호를 못 찾은 사진."""
    lines = []
    if posted.get("kept"):
        lines += ["블로거에서 고쳤거나 게시한 글은 덮어쓰지 않고, 새 사진까지 넣은 글을 따로 만들었습니다.", ""]
    if posted["status"] == "DRAFT":
        lines += ["블로거에 임시글로 올렸습니다. 읽어 보고 '게시'를 누르면 공개됩니다.", posted["edit"], ""]
    else:
        lines += ["블로거에 올렸습니다.", posted.get("url") or posted["edit"], ""]
    lines += [f"챕터 {len(found)}개"]
    lines += [f" {i}. {c.title or '(제목을 짓지 못했습니다)'}" + (f" ({c.label()})" if c.label() else "") for i, c in enumerate(found, 1)]
    lines += ["", *proof] + unread_lines(unread)
    if no_number:
        lines += ["쪽 번호를 찾지 못해 찍은 순서대로 넣은 사진", *[f" - {name}" for name in no_number], ""]
    return lines


def write_result(folder: Path, lines: list[str]) -> None:
    """책 폴더에 결과 파일을 남긴다. 사람이 드라이브에서 바로 열어 볼 수 있다."""
    head = f"스냅라이팅이 {datetime.now():%Y-%m-%d %H:%M}에 정리했습니다."
    try:  # 메모장과 휴대폰에서 한글이 깨지지 않게 BOM을 붙인다
        (folder / config.RESULT_FILE).write_text("\n".join([head, "", *lines]).rstrip() + "\n", encoding="utf-8-sig")
    except OSError:
        pass  # 결과를 못 남겨도 정리한 것은 그대로다
