"""모델 없이 코드로 하는 검사: 문장 비교, 빨강·초록 칠하기, 사진 글 다듬기, 리뷰 규칙, 문법 카드 검색, 저장."""
from __future__ import annotations

import json

import pytest
from conftest import GOOD, ROOT, review

from snapwriting import checks, config, store
from snapwriting.schemas import Review


# ================================================================ 영어 문장 비교
def test_same_sentence_ignores_case_marks_and_spaces():
    assert checks.same_sentence("It's  a GOOD day!", "its a good day")
    assert checks.same_sentence("We sold 100,000 cars.", "We sold 100000 cars")
    assert not checks.same_sentence("I read a book.", "I read the book.")
    assert not checks.same_sentence("", "")


@pytest.mark.parametrize("text, why", [
    ("나는 책을 읽었다", "한글"),
    ("...", "영어로"),
    ("Read", "짧아요"),
])
def test_refuse_to_grade(text, why):
    assert why in checks.refuse_to_grade(text, "I read Benjamin Franklin's autobiography.")


def test_a_real_try_is_graded():
    assert checks.refuse_to_grade("I readed his autobiography.", "I read Benjamin Franklin's autobiography.") == ""


def test_compare_marks_wrong_missing_and_fixed_words():
    marks = checks.compare("She bought car yesterday.", "She bought a car yesterday.")
    assert marks["mine"] == [["She bought", ""], ["", "gap"], ["car yesterday.", ""]]
    assert ["a", "good"] in marks["fixed"]
    marks = checks.compare("The author say so.", "The author says so.")
    assert ["say", "bad"] in marks["mine"] and ["says", "good"] in marks["fixed"]


# ================================================================ 사진에서 읽은 글
def test_changes_show_what_the_ai_changed():
    raw = "낙엽 타는 냄새같이 좋은 것이\n있을까. 커피의 냄샤가 난다."
    tidied = "낙엽 타는 냄새같이 좋은 것이 있을까. 커피의 냄새가 난다."
    assert checks.changes(raw, tidied) == [{"now": "냄새가", "was": "샤"}]
    assert checks.changes(raw, raw.replace("\n", " ")) == []  # 줄만 이었으면 바뀐 것이 없다


def test_rewriting_is_too_different():
    raw = "지상 천국은 별다른 곳이 아니다. 늘 들어가는 집안의 목욕실이 바로 그것인 것이다."
    assert not checks.too_different(raw, raw.replace("목욕실이", "목욕실 이"))
    assert checks.too_different(raw, "천국은 우리 집 욕실에 있다고 저자는 말한다.")


def test_join_lines():
    assert checks.join_lines("낙엽 타는\n 냄새\n\n같이") == "낙엽 타는 냄새\n같이"  # 빈 줄은 문단이 바뀌는 곳


def test_keep_letters_takes_only_the_joining_from_the_model():
    raw = "12\n아침에 쓴 글은 더 솔\n직하다. 잠이 덜 깬 머리는\n\n꾸밀 줄을 모른다.\n13"
    good = "아침에 쓴 글은 더 솔직하다. 잠이 덜 깬 머리는\n꾸밀 줄을 모른다."
    assert checks.keep_letters(raw, good) == good  # 줄을 잇고 맨 앞뒤의 쪽 번호를 뺀 것은 받는다
    assert checks.keep_letters(raw, "아침에 쓴 글은 더 솔직했다. 잠이 깬 머리는\n꾸밀 줄을 잘 모른다.") == good  # 바꾸고, 빼고, 더한 글자는 되돌린다


# ================================================================ 리뷰의 규칙
def test_good_review_passes():
    assert checks.check_review(Review(**GOOD), ["낙엽 타는 냄새 같이 좋은 것이 있을까."], "낙엽 냄새") == []


def test_summary_speaks_in_the_authors_voice():
    """요약에서 남의 말을 전하듯 쓴 문장은 되돌려 보낸다. '내 생각' 묶음은 사용자의 말이니 보지 않는다."""
    r = Review(title="작은 천국", parts=[
        {"heading": "", "sentences": ["나는 이효석의 수필을 읽었다.", "저자는 낙엽 냄새가 좋다고 말한다.", "낙엽 냄새는 커피 냄새 같다고 설명한다.", "낙엽 냄새는 커피 냄새 같다."]},
        {"heading": config.MY_PART, "sentences": ["저자의 말처럼 나도 빨래를 갤 때 그렇다."]},
    ])
    assert [p.split("번")[0] for p in checks.check_review(r, [], "")] == ["1", "2", "3"]


def test_my_thoughts_do_not_count_toward_the_length():
    r = Review(title="작은 천국", parts=[
        {"heading": "", "sentences": ["낙엽 냄새는 커피 냄새 같다."] * config.MAX_SENTENCES},
        {"heading": config.MY_PART, "sentences": ["나는 빨래를 갤 때 그렇다."] * 3},
    ])
    assert checks.check_review(r, [], "") == []


def test_review_rules():
    book = "향기로운 냄새를 맡고 있노라면 별안간 맹렬한 생활의 의욕을 느끼게 된다."
    long = "가" * (config.MAX_KO + 1)
    r = Review(**review("Lee read it.", long, "향기로운 냄새를 맡고 있노라면 별안간 맹렬한 생활의 의욕을 느끼게 된다고 한다.", "1938년에 쓴 글이다.", title="Burning"))
    problems = "\n".join(checks.check_review(r, [book], book))
    for expected in ("제목은 한국어", "1번 문장은 한국어", f"2번 문장이 {config.MAX_KO + 1}자", "3번 문장이 책을 길게", "4번 문장의 숫자 1938"):
        assert expected in problems


def test_quoting_one_sentence_is_allowed():
    book = "지상 천국은 별다른 곳이 아니다. 늘 들어가는 집안의 목욕실이 바로 그것인 것이다."
    assert checks.copied_run("저자는 “늘 들어가는 집안의 목욕실이 바로 그것인 것이다”라고 말한다.", [book]) == ""


def test_too_few_sentences():
    assert "문장이 1개다" in checks.check_review(Review(**review("나는 읽었다.")), [], "")[0]


@pytest.mark.parametrize("before, after", [
    ("나는 「낙엽을 태우면서」을 읽었다.", "나는 「낙엽을 태우면서」를 읽었다."),
    ("나는 「자서전」를 읽었다.", "나는 「자서전」을 읽었다."),
    ("‘용기’은 크다.", "‘용기’는 크다."),
    ("「책」은 좋다", "「책」은 좋다"),
])
def test_particles_after_quotes(before, after):
    assert checks.fix_particles(before) == after


@pytest.mark.parametrize("before, after", [
    ("동사에 -s를 붙입니다. (card: [g2-1])", "동사에 -s를 붙입니다."),
    ("for가 필요합니다.\n\n card: [g4-3]", "for가 필요합니다."),
    ("과거분사를 씁니다 [g1-4].", "과거분사를 씁니다."),
    ("too를 씁니다. (card: )", "too를 씁니다."),
    ("뜻이 다릅니다. (wait for: 기다리다)", "뜻이 다릅니다. (wait for: 기다리다)"),
])
def test_card_ids_are_removed_from_explanations(before, after):
    assert checks.drop_card_ids(before) == after


# ================================================================ 문법 카드 검색 (RAG의 검색)
def test_every_card_has_text(book):
    assert len(book.cards) >= 30
    assert all(c.title and len(c.text) > 30 for c in book.cards)
    assert len({c.id for c in book.cards}) == len(book.cards)


def test_search_finds_the_right_card(book):
    """흔히 쓰는 문법 용어로 찾으면 맞는 카드가 첫째로 나와야 한다."""
    questions = json.loads((ROOT / "tests" / "search_questions.json").read_text(encoding="utf-8"))
    first = sum(book.search(q)[0].id == want for q, want in questions.items())
    assert first / len(questions) >= 0.9


def test_search_handles_particles(book):
    assert book.search("관사를 빠뜨렸어요")[0].id == "g1-1"
    assert book.search("zzz") == []
    assert book.get("[g2-1]").title.startswith("주어와 동사")


# ================================================================ 저장
@pytest.fixture()
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    return tmp_path


def test_save_load_remove(data):
    topic = {"id": store.new_id(), "name": "낙엽을 태우면서", "pages": []}
    assert store.save(topic) and store.load(topic["id"]) == topic
    assert [t["id"] for t in store.load_all()] == [topic["id"]]
    assert not list(data.glob("*.tmp"))  # 임시 파일이 남지 않는다
    assert store.remove(topic["id"]) and store.load(topic["id"]) is None


@pytest.mark.parametrize("bad", ["../../etc", "ABCDEFGH", "1234", "12345678.json"])
def test_strange_names_are_refused(data, bad):
    assert not store.save({"id": bad})
    assert store.load(bad) is None and not store.remove(bad)


def test_broken_file_does_not_hide_the_others(data):
    store.save({"id": "0000aaaa", "name": "좋은 것"})
    (data / "1111bbbb.json").write_text("{깨짐", encoding="utf-8")
    assert [t["id"] for t in store.load_all()] == ["0000aaaa"]


def test_huge_topic_is_refused(data):
    assert not store.save({"id": "0000aaaa", "text": "가" * (store.MAX_SIZE + 1)})
