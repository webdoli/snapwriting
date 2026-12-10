"""독서 노트: 쪽 번호 찾기, 쪽 순서와 챕터 나누기, 챕터 제목, 블로그 글."""
from __future__ import annotations

from conftest import FakeGemma

from snapwriting import notebook
from snapwriting.notebook import Chapter, Page


# ---------------------------------------------------------------- 쪽 번호
def test_page_number_at_the_bottom():
    """맨 아래 줄의 숫자를 쪽 번호로 찾는다."""
    assert notebook.page_numbers("아침에 쓴 글은 더 솔직하다.\n잠이 덜 깬 머리는 꾸밀 줄을 모른다.\n12") == [12]


def test_page_number_with_dashes_at_the_top():
    """맨 위 '- 41 -' 꼴의 쪽 번호를 찾는다."""
    assert notebook.page_numbers("- 41 -\n그래서 막힐 때마다 밖으로 나간다.\n돌아오면 첫 문장이 떠오른다.") == [41]


def test_page_number_in_a_running_header():
    """머리글의 앞이나 뒤에 붙은 쪽 번호를 찾는다."""
    assert notebook.page_numbers("41 2장 걷기와 쓰기\n그래서 막힐 때마다 밖으로 나간다.\n돌아오면 첫 문장이 떠오른다.") == [41]
    assert notebook.page_numbers("2장 걷기와 쓰기 41\n그래서 막힐 때마다 밖으로 나간다.\n돌아오면 첫 문장이 떠오른다.") == [41]


def test_two_pages_in_one_photo():
    """펼친 두 쪽을 찍은 사진에서 쪽 번호 두 개를 찾는다."""
    assert notebook.page_numbers("왼쪽 쪽의 글이다.\n오른쪽 쪽의 글이다.\n54\n55") == [54, 55]


def test_a_sentence_that_starts_with_a_number_is_not_a_page_number():
    """숫자로 시작하는 문장은 쪽 번호로 보지 않는다."""
    assert notebook.page_numbers("3 시간이 지나서야 돌아왔다.\n그날은 비가 왔다.\n그래도 걸었다.") == []


def test_numbers_in_the_middle_are_not_page_numbers():
    """글 가운데에 있는 숫자는 쪽 번호로 보지 않는다."""
    assert notebook.page_numbers("첫 줄이다.\n둘째 줄이다.\n2026\n넷째 줄이다.\n다섯째 줄이다.\n여섯째 줄이다.") == []


def test_page_labels_written_by_a_person():
    """사람이 적은 쪽 표시(21, 54-55, 89~91)를 쪽 번호 목록으로 바꾼다."""
    assert notebook.label_numbers("21") == [21]
    assert notebook.label_numbers("54-55") == [54, 55]
    assert notebook.label_numbers("89~91") == [89, 90, 91]
    assert notebook.label_numbers("") == []


def test_page_number_lines_are_dropped_and_paragraphs_kept():
    """쪽 번호 줄은 빼고 문단 사이 빈 줄은 남긴다."""
    assert notebook.body("- 41 -\n본문 첫 줄\n\n둘째 문단\n") == "본문 첫 줄\n\n둘째 문단"


def test_a_header_with_the_page_number_is_dropped():
    """쪽 번호가 붙은 머리글 줄은 뺀다."""
    assert notebook.body("걷기와 쓰기   13\n본문 첫 줄\n본문 둘째 줄") == "본문 첫 줄\n본문 둘째 줄"


def test_running_heads_repeated_on_pages_are_dropped():
    """여러 쪽에 되풀이되는 머리글과 책 이름만 적힌 머리글을 뺀다."""
    raws = ["2장 걷는 사람\n본문 가\n본문 나\n40", "2장 걷는 사람\n본문 다\n본문 라\n41", "2장 걷는 사람\n본문 마\n42"]
    heads = notebook.running_heads(raws, "걷기와 쓰기")
    assert notebook.body(raws[0], heads) == "본문 가\n본문 나"
    assert notebook.body("걷기와 쓰기\n본문 바\n43", heads) == "본문 바"  # 책 이름만 적힌 머리글


def test_the_same_page_taken_twice_does_not_make_a_running_head():
    """같은 쪽을 두 번 찍은 것은 머리글로 보지 않는다."""
    raws = ["산책은 쉽다.\n본문 가\n40", "산책은 쉽다.\n본문 가\n40"]
    assert notebook.running_heads(raws) == set()


# ---------------------------------------------------------------- 순서와 챕터
def page(photo: str, text: str, *numbers: int) -> Page:
    """테스트용 쪽 하나를 만든다."""
    return Page(photo, text, list(numbers))


def test_pages_in_a_row_become_one_chapter():
    """쪽 번호가 이어지는 사진들을 한 챕터로 묶고 쪽 차례대로 늘어놓는다."""
    found = notebook.chapters([
        page("IMG_3.jpg", "아흔 쪽의 글이다.", 90),
        page("IMG_1.jpg", "스물한 쪽의 글이다.", 21),
        page("IMG_2.jpg", "여든아홉 쪽의 글이다.", 89),
        page("IMG_4.jpg", "아흔한 쪽의 글이다.", 91),
        page("IMG_5.jpg", "서른 쪽의 글이다.", 30),
    ])
    assert [c.label() for c in found] == ["21쪽", "30쪽", "89~91쪽"]
    assert found[2].text == "여든아홉 쪽의 글이다.\n아흔 쪽의 글이다.\n아흔한 쪽의 글이다."


def test_a_photo_without_a_page_number_follows_the_photo_taken_before_it():
    """쪽 번호를 못 찾은 사진은 바로 앞에 찍은 사진 뒤에 붙는다."""
    found = notebook.chapters([
        page("IMG_10.jpg", "아흔 쪽의 아랫부분이다.", 90),
        page("IMG_8.jpg", "여든아홉 쪽의 글이다.", 89),
        page("IMG_9.jpg", "아흔 쪽의 윗부분이다."),  # 쪽 번호가 아래에만 있어 못 찾았다
    ])
    assert len(found) == 1
    assert [p.photo for p in found[0].parts] == ["IMG_8.jpg", "IMG_9.jpg", "IMG_10.jpg"]


def test_the_same_page_taken_twice_is_kept_once():
    """같은 쪽을 두 번 찍었으면 더 많이 읽힌 사진 하나만 남긴다."""
    text = "산책은 생각을 정리하는 가장 쉬운 방법이다. 걸음이 일정하면 생각도 차례를 찾는다."
    found = notebook.chapters([page("IMG_1.jpg", text[:-10], 40), page("IMG_2.jpg", text, 40)])
    assert [p.photo for p in found[0].parts] == ["IMG_2.jpg"]  # 더 많이 읽힌 사진


def test_without_any_page_number_each_photo_is_a_chapter():
    """쪽 번호가 하나도 없으면 사진마다 한 챕터가 되고, 찍은 차례를 따른다."""
    found = notebook.chapters([page("IMG_2.jpg", "둘째 사진의 글이다."), page("IMG_1.jpg", "첫째 사진의 글이다.")])
    assert [c.text for c in found] == ["첫째 사진의 글이다.", "둘째 사진의 글이다."]
    assert found[0].label() == ""


def test_a_sentence_cut_by_the_page_is_joined():
    """쪽에서 끊긴 문장은 이어 붙이고, 끝난 문장 뒤에서는 줄을 바꾼다."""
    assert notebook.join_pages(["걸음이 일정하면 생각도", "차례를 찾는다."]) == "걸음이 일정하면 생각도 차례를 찾는다."
    assert notebook.join_pages(["차례를 찾는다.", "그래서 걷는다."]) == "차례를 찾는다.\n그래서 걷는다."


def test_sentences_are_split_like_the_screen():
    """문장은 화면에서 나누는 것과 똑같이 나눈다."""
    assert notebook.sentences('그가 말했다. "가자." 그리고 걸었다\n다음 문단이다!') == ["그가 말했다.", '"가자."', "그리고 걸었다", "다음 문단이다!"]


# ---------------------------------------------------------------- 챕터 제목
def chapter(text: str, *numbers: int) -> Chapter:
    """테스트용 쪽 하나로 된 챕터를 만든다."""
    return Chapter([Page("IMG_1.jpg", text, list(numbers))])


def titled(title: str) -> dict:
    """제목 짓기의 답을 만든다."""
    return {"key": "중심 문장", "title": title}


def test_titles_are_made_from_each_chapter():
    """챕터마다 제목을 짓고, 따옴표와 마침표는 떼며, 앞 제목을 알려 주어 겹치지 않게 한다."""
    found = [chapter("아침에 쓴 글은 더 솔직하다.", 12), chapter("산책은 생각을 정리한다.", 40)]
    gemma = FakeGemma(titled("“아침에 쓴 글은 솔직하다.”"), titled("걸으면 생각이 정리된다"))
    notebook.name_chapters(gemma, found, "걷기와 쓰기")
    assert [c.title for c in found] == ["아침에 쓴 글은 솔직하다", "걸으면 생각이 정리된다"]  # 따옴표와 마침표는 뗀다
    assert "아침에 쓴 글은 솔직하다" in gemma.asked[1]["prompt"]  # 앞 제목을 알려 주어 겹치지 않게 한다


def test_a_broken_title_is_sent_back_once():
    """규칙을 어긴 제목은 한 번 되돌려 보낸다."""
    found = [chapter("아침에 쓴 글은 더 솔직하다.", 12)]
    gemma = FakeGemma(titled("12쪽 아침 글"), titled("아침 글은 솔직하다"))
    notebook.name_chapters(gemma, found, "걷기와 쓰기")
    assert found[0].title == "아침 글은 솔직하다"
    assert "쪽 번호를 넣지 않는다" in gemma.asked[1]["prompt"]


def test_no_title_when_it_breaks_the_rules_twice():
    """두 번 다 규칙을 어기면 제목을 비워 둔다."""
    found = [chapter("아침에 쓴 글은 더 솔직하다.", 12)]
    notebook.name_chapters(FakeGemma(titled("걷기와 쓰기"), titled("걷기와 쓰기")), found, "걷기와 쓰기")
    assert found[0].title == ""


def test_a_title_with_a_number_that_is_not_in_the_text_is_sent_back():
    """글에 없는 숫자가 든 제목은 되돌려 보낸다."""
    assert notebook.check_title("하루 30분 걷기", "매일 걷는다.", [], "") == ["제목의 숫자 30은(는) 글에 없다."]


def test_unchanged_chapters_keep_their_titles():
    """글이 그대로인 챕터는 AI에게 묻지 않고 지난번 제목을 쓴다."""
    found = [chapter("아침에 쓴 글은 더 솔직하다.", 12)]
    gemma = FakeGemma()
    notebook.name_chapters(gemma, found, "걷기와 쓰기", {found[0].key(): "지난번 제목"})
    assert found[0].title == "지난번 제목" and gemma.asked == []


# ---------------------------------------------------------------- 블로그 글
def test_blog_post():
    """챕터들을 블로그 글(HTML)로 만든다. 제목, 쪽, 출처를 넣고 특수 문자는 바꾼다."""
    first, second = chapter("아침에 쓴 글은\n더 <솔직>하다.", 12), chapter("산책은 생각을 정리한다.", 40, 41)
    first.title = "아침 글은 <솔직>하다"
    html = notebook.to_html([first, second], "걷기와 쓰기", "김작가")
    assert html.splitlines() == [
        "<h3>1. 아침 글은 &lt;솔직&gt;하다 <small>(12쪽)</small></h3>",
        "<p>아침에 쓴 글은</p>",
        "<p>더 &lt;솔직&gt;하다.</p>",
        "<h3>2. <small>(40~41쪽)</small></h3>",
        "<p>산책은 생각을 정리한다.</p>",
        "<p><small>출처: 『걷기와 쓰기』, 김작가</small></p>",
    ]
