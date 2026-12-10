"""드라이브 정리: 책 폴더의 사진 → 글자 읽기와 교정 → 다듬기 → 챕터와 제목 → 블로거 → 결과 남기기.

문자 인식은 사진 파일의 내용을 그대로 '읽은 글'로 돌려주는 가짜, Claude 교정과 Gemma와 블로거도 가짜다.
"""
from __future__ import annotations

import pytest

from snapwriting import config, drive, prompts, store
from snapwriting.config import AppError
from snapwriting.drive import Shelf
from snapwriting.editor import Editor
from snapwriting.proofread import Checked

PHOTOS = {
    "IMG_1.jpg": "아침에 쓴 글은 더 솔직하다.\n잠이 덜 깬 머리는 꾸밀 줄을 모른다.\n12",
    "IMG_2.jpg": "산책은 생각을 정리하는 가장 쉬운 방법이다.\n걸음이 일정하면 생각도\n40",
    "IMG_3.jpg": "- 41 -\n차례를 찾는다.\n그래서 막힐 때마다 밖으로 나간다.",
}


class Gemma:
    """다듬기는 받은 글을 그대로 돌려주고, 제목은 차례로 짓는다. 멈추게 할 수도 있다."""

    def __init__(self):
        """미리 정한 제목을 차례대로 준다. stuck이면 멈춘 것처럼 오류를 낸다."""
        self.titles = iter(["아침 글은 솔직하다", "걸으면 생각이 정리된다", "새로 찍은 쪽의 제목"])
        self.asked: list[str] = []
        self.systems: list[str] = []
        self.stuck = False

    def ask(self, system, prompt, schema, **options):
        """글 다듬기에는 받은 글을 그대로, 제목 짓기에는 준비된 제목을 준다."""
        self.asked.append(schema.__name__)
        self.systems.append(system)
        if self.stuck:
            raise AppError("AI가 멈춰서 새로 띄우도록 해 두었습니다.")
        if schema.__name__ == "Tidied":
            return schema(text=prompt)
        return schema(key="중심 문장", title=next(self.titles))


class Blogger:
    """글을 실제로 올리지 않고 기록만 하는 가짜 블로거."""
    def __init__(self):
        """올린 글을 모아 둔다. broken이면 연결 오류를 낸다."""
        self.posts: list[dict] = []
        self.broken = False

    def post(self, title, content, labels, *, draft, before=None):
        """올린 글을 기록하고 임시글로 올린 것처럼 답한다."""
        if self.broken:
            raise AppError("구글에 연결하지 못했습니다.")
        self.posts.append({"title": title, "content": content, "labels": labels, "draft": draft, "before": before})
        return {"id": "P1", "url": "", "status": "DRAFT", "updated": f"t{len(self.posts)}", "edit": "https://www.blogger.com/blog/post/edit/B/P1", "fresh": True, "kept": False}


@pytest.fixture()
def shelf(tmp_path, monkeypatch):
    """가짜 사진이 든 책 폴더와 가짜 Gemma, 블로거로 드라이브 정리를 준비한다."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    root = tmp_path / "독서리뷰"
    folder = root / "걷기와 쓰기 - 김작가"
    folder.mkdir(parents=True)
    for name, text in PHOTOS.items():
        (folder / name).write_text(text, encoding="utf-8")
    reads: list[int] = []

    def read(image: bytes) -> Checked:
        """교정이 꺼져 있을 때처럼 읽은 글을 그대로 준다. 테스트가 me.claude에 함수를 넣으면 그 결과를 준다."""
        reads.append(1)
        text = image.decode("utf-8")
        if not text.strip():
            raise AppError("사진에서 글자를 찾지 못했습니다.")
        return claude[0](text) if claude else Checked(text)

    claude: list = []
    gemma, blogger = Gemma(), Blogger()
    me = Shelf(Editor(gemma), blogger, read=read, say=lambda text: None)
    me.claude = claude  # 테스트에서 교정의 결과를 바꾸는 손잡이
    return me, root, folder, gemma, blogger, reads


def result(folder) -> str:
    """책 폴더에 남은 결과 파일을 읽는다."""
    return (folder / config.RESULT_FILE).read_text(encoding="utf-8-sig")


def test_a_book_folder_becomes_a_draft(shelf):
    """책 폴더가 챕터, 제목, 출처가 든 블로거 임시글이 되고, 화면에서 열 토픽과 결과 파일도 남는다."""
    me, root, folder, gemma, blogger, reads = shelf
    assert me.run(root)

    post = blogger.posts[0]
    assert post["title"] == "『걷기와 쓰기』 독서 노트" and post["draft"] and post["before"] is None
    assert "<h3>1. 아침 글은 솔직하다 <small>(12쪽)</small></h3>" in post["content"]
    assert "<h3>2. 걸으면 생각이 정리된다 <small>(40~41쪽)</small></h3>" in post["content"]
    assert "<p>걸음이 일정하면 생각도 차례를 찾는다.</p>" in post["content"]  # 쪽에서 끊긴 문장을 이었다
    assert "출처: 『걷기와 쓰기』, 김작가" in post["content"]

    topic = store.load_all()[0]
    assert (topic["name"], topic["by"]) == ("걷기와 쓰기", "김작가")
    assert [p["no"] for p in topic["pages"]] == ["12", "40", "41"]
    assert topic["pages"][0]["sentences"][0] == {"t": "아침에 쓴 글은 더 솔직하다.", "on": False}  # 화면에서 그대로 열린다
    assert topic["drive"]["post"]["id"] == "P1"

    text = result(folder)
    assert "임시글로 올렸습니다" in text and "https://www.blogger.com/blog/post/edit/B/P1" in text
    assert " 1. 아침 글은 솔직하다 (12쪽)" in text and " 2. 걸으면 생각이 정리된다 (40~41쪽)" in text


def test_nothing_new_means_nothing_to_do(shelf):
    """바뀐 사진이 없으면 다시 읽지도, 묻지도, 올리지도 않는다."""
    me, root, folder, gemma, blogger, reads = shelf
    me.run(root)
    before = (len(reads), len(gemma.asked), len(blogger.posts))
    assert me.run(root)
    assert (len(reads), len(gemma.asked), len(blogger.posts)) == before


def test_a_new_photo_updates_the_same_post(shelf):
    """새 사진이 생기면 그 사진만 읽고 같은 글을 고친다."""
    me, root, folder, gemma, blogger, reads = shelf
    me.run(root)
    (folder / "IMG_4.jpg").write_text("서른 쪽의 새 글이다.\n30", encoding="utf-8")
    reads.clear()
    gemma.asked.clear()
    assert me.run(root)

    assert len(reads) == 1  # 새 사진만 읽었다
    assert gemma.asked == ["Tidied", "Titled"]  # 글이 그대로인 챕터는 제목을 다시 짓지 않았다
    assert blogger.posts[1]["before"]["updated"] == "t1"  # 지난번 글을 고치게 했다
    assert "<h3>2. 새로 찍은 쪽의 제목 <small>(30쪽)</small></h3>" in blogger.posts[1]["content"]


def test_an_unreadable_photo_is_reported(shelf):
    """읽지 못한 사진은 그 까닭과 함께 결과 파일에 적는다."""
    me, root, folder, gemma, blogger, reads = shelf
    (folder / "IMG_5.jpg").write_text(" ", encoding="utf-8")
    assert me.run(root)
    text = result(folder)
    assert "읽지 못한 사진" in text and "IMG_5.jpg: 사진에서 글자를 찾지 못했습니다." in text


def test_when_the_ai_is_stuck_the_book_waits_for_the_next_check(shelf):
    """AI가 멈추면 올리지 않고 다음 확인 때 다시 한다."""
    me, root, folder, gemma, blogger, reads = shelf
    gemma.stuck = True
    assert not me.run(root)
    assert "정리하지 못했습니다" in result(folder) and blogger.posts == []

    gemma.stuck = False
    assert me.run(root)
    assert len(blogger.posts) == 1


def test_when_blogger_fails_only_the_posting_is_tried_again(shelf):
    """블로거에 올리지 못했으면 다음에는 읽기와 제목 짓기 없이 올리기만 다시 한다."""
    me, root, folder, gemma, blogger, reads = shelf
    blogger.broken = True
    assert not me.run(root)
    reads.clear()
    gemma.asked.clear()

    blogger.broken = False
    assert me.run(root)
    assert reads == [] and gemma.asked == []  # 읽은 글과 제목은 남아 있었다
    assert len(blogger.posts) == 1


# ================================================================ Claude 교정
def test_proofread_pages_are_only_joined(shelf):
    """Claude가 교정한 쪽은 줄만 잇고, 고친 낱말과 든 돈을 남긴다."""
    me, root, folder, gemma, blogger, reads = shelf
    fix = [{"now": "솔직하다.", "was": "솔직하마.", "by": "claude"}]
    me.claude.append(lambda text: Checked(text, fix if "솔직" in text else [], proofread=True, cost=0.02))
    assert me.run(root)

    assert [s for s, name in zip(gemma.systems, gemma.asked) if name == "Tidied"] == [prompts.JOIN] * 3  # 글자는 두고 줄만 잇게 했다
    topic = store.load_all()[0]
    assert topic["pages"][0]["changes"] == fix and topic["pages"][0]["proofread"]  # 화면에서 Claude가 고친 낱말이 보인다
    assert topic["drive"]["cost"] == 0.06 and topic["drive"]["proofed"] == {}
    text = result(folder)
    assert "Claude 교정: 사진 3장에서 잘못 읽은 곳 1곳을 고쳤습니다." in text and "이 책에 든 돈 약 $0.06" in text


def test_when_claude_does_not_answer_the_book_waits(shelf):
    """Claude가 답하지 않으면 올리지 않고 다음 확인을 기다린다."""
    me, root, folder, gemma, blogger, reads = shelf
    me.claude.append(lambda text: Checked(text, note="Claude 교정을 하지 못했습니다. Claude 서버에 연결하지 못했습니다.", retry=True))
    assert not me.run(root)
    assert blogger.posts == [] and "Claude 서버에 연결하지 못했습니다" in result(folder)

    me.claude.clear()
    assert me.run(root)
    assert len(blogger.posts) == 1


def test_paid_proofreading_is_kept_when_gemma_stops(shelf):
    """Gemma가 멈춰도 돈을 내고 교정한 글은 저장해 두어 다시 교정하지 않는다."""
    me, root, folder, gemma, blogger, reads = shelf
    me.claude.append(lambda text: Checked(text, proofread=True, cost=0.02))
    gemma.stuck = True
    assert not me.run(root)
    assert len(reads) == 3

    gemma.stuck = False
    assert me.run(root)
    assert len(reads) == 3  # 교정한 글을 저장해 두었으므로 다시 읽고 교정하지(돈을 내지) 않았다
    assert len(blogger.posts) == 1 and store.load_all()[0]["drive"]["cost"] == 0.06


def test_pages_left_unproofread_are_listed(shelf):
    """교정 없이 둔 사진은 그 까닭과 함께 결과 파일에 적는다."""
    me, root, folder, gemma, blogger, reads = shelf
    me.claude.append(lambda text: Checked(text, note="이번 달 Claude 한도($5)를 다 썼습니다."))
    assert me.run(root)
    text = result(folder)
    assert "Claude 교정 없이 Windows가 읽은 그대로 둔 사진" in text and " - IMG_1.jpg: 이번 달 Claude 한도($5)를 다 썼습니다." in text
    assert len(blogger.posts) == 1


def test_book_names():
    """폴더 이름 '책 이름 - 지은이'를 둘로 나눈다."""
    assert drive.book_name("걷기와 쓰기 - 김작가") == ("걷기와 쓰기", "김작가")
    assert drive.book_name("걷기와 쓰기") == ("걷기와 쓰기", "")


def test_the_drive_folder_can_be_set(tmp_path, monkeypatch):
    """드라이브 폴더를 설정으로 정할 수 있고, 없는 폴더면 None."""
    monkeypatch.setattr(config, "DRIVE_DIR", str(tmp_path))
    assert drive.find_root() == tmp_path
    monkeypatch.setattr(config, "DRIVE_DIR", str(tmp_path / "없는 폴더"))
    assert drive.find_root() is None
