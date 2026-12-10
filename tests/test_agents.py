"""두 에이전트의 순서와 판단: 편집자(리뷰 쓰기, 되돌려 보내기, 번역)와 선생님(채점, 해설), Claude의 도구 사용."""
from __future__ import annotations

import anthropic
import pytest
from conftest import GOOD, GOOD_N, FakeClaudeClient, FakeGemma, call_block, message, passed, review, text_block

from snapwriting import config, prompts
from snapwriting.claude import Claude
from snapwriting.config import AppError
from snapwriting.editor import Editor
from snapwriting.schemas import ExplainRequest, Excerpt, GradeRequest, ReviewRequest, TranslateRequest
from snapwriting.teacher import Teacher

REQ = ReviewRequest(name="낙엽을 태우면서", by="이효석", excerpts=[
    Excerpt(text="낙엽 타는 냄새 같이 좋은 것이 있을까.", thought="나는 빨래를 갤 때 그런 기분이 든다."),
])


def run(editor: Editor, req: ReviewRequest = REQ) -> tuple[list[str], dict]:
    """리뷰 쓰기를 끝까지 돌려, 진행 단계의 글과 마지막 소식을 돌려준다."""
    events = list(editor.write(req))
    return [e["text"] for e in events if e["type"] == "step"], events[-1]


# ================================================================ 편집자: 리뷰 쓰기
def test_first_draft_passes():
    """첫 원고가 규칙 검사와 사실 확인을 통과하면 그대로 끝나고, 내 생각이 프롬프트에 들어간다."""
    gemma = FakeGemma(GOOD, passed(GOOD_N, thoughts=1))
    steps, last = run(Editor(gemma))
    assert last == {"type": "review", "review": GOOD, "doubts": []}
    assert len(gemma.asked) == 2 and "통과" in steps[1] and "통과" in steps[2]
    assert "<내생각>나는 빨래를 갤 때" in gemma.asked[0]["prompt"]


def test_broken_rules_are_sent_back():
    """규칙을 어긴 원고는 고칠 점을 붙여 다시 쓰게 한다."""
    bad = review("Lee read it.", "나는 빨래를 갤 때 그렇다.", "저자는 냄새가 좋다고 말한다.")
    gemma = FakeGemma(bad, passed(3, 1), GOOD, passed(GOOD_N, 1))
    steps, last = run(Editor(gemma))
    assert last["review"] == GOOD
    second = gemma.asked[2]["prompt"]
    assert "<고칠점>" in second and "1번 문장은 한국어" in second and "Lee read it." in second
    assert "3번 문장은 '저자는 ~라고 말한다'" in second  # 남의 말을 전하듯 쓴 요약도 되돌려 보낸다


def test_doubts_and_forgotten_thoughts_are_sent_back():
    """근거 없는 문장과 빠뜨린 내 생각도 고칠 점으로 되돌려 보낸다."""
    check = {**passed(GOOD_N), "s2": {"basis": "", "ok": False}, "t1": 0}
    gemma = FakeGemma(GOOD, check, GOOD, passed(GOOD_N, 1))
    steps, _ = run(Editor(gemma))
    assert "근거가 없는 문장 2번" in steps[2] and "빠뜨린 내 생각이 1개" in steps[3]
    second = gemma.asked[2]["prompt"]
    assert "2번 문장은 <책>, <발췌>, <내생각>에 근거가 없다" in second and "<내생각>을 빠뜨렸다" in second


def test_gives_up_after_three_drafts_and_marks_doubts():
    """끝까지 통과하지 못하면 가장 나은 초안을 주고, 의심스러운 문장은 사람이 보게 표시한다."""
    one_doubt = {**passed(GOOD_N, 1), "s3": {"basis": "", "ok": False}}
    two_doubts = {**one_doubt, "s1": {"basis": "", "ok": False}}
    gemma = FakeGemma(GOOD, two_doubts, GOOD, one_doubt, GOOD, two_doubts)
    _, last = run(Editor(gemma))
    assert len(gemma.asked) == 2 * config.MAX_DRAFTS
    assert last["doubts"] == [3]


def test_small_fixes_without_asking_again():
    """조사를 고치고, 묶음이 하나뿐이면 작은 제목을 지우는 일은 모델에게 다시 시키지 않는다."""
    draft = {"title": "작은 천국", "parts": [{"heading": "냄새", "sentences": ["「낙엽을 태우면서」은 가을 냄새로 시작한다.", *GOOD["parts"][0]["sentences"][1:]]}]}
    _, last = run(Editor(FakeGemma(draft, passed(3, 1))))
    part = last["review"]["parts"][0]
    assert part["heading"] == "" and part["sentences"][0] == "「낙엽을 태우면서」는 가을 냄새로 시작한다."


def test_model_errors_reach_the_screen():
    """AI 연결 오류는 AppError로 화면까지 간다."""
    with pytest.raises(AppError):
        run(Editor(FakeGemma(AppError("AI 프로그램(Ollama)에 연결하지 못했습니다."))))


# ================================================================ 편집자: 다듬기와 번역
def test_tidy_reports_changes():
    """글 다듬기는 바뀐 낱말(전과 후)을 알려 준다."""
    raw = "낙엽 타는 냄새같이\n좋은 것이 있을까. 커피의 냄샤가 난다."
    result = Editor(FakeGemma({"text": "낙엽 타는 냄새같이 좋은 것이 있을까. 커피의 냄새가 난다."})).tidy(raw)
    assert result["changes"] == [{"now": "냄새가", "was": "샤"}]


def test_proofread_text_is_only_joined():
    """Claude가 교정한 글은 줄만 잇고, Gemma가 글자를 바꾸어도 받지 않는다."""
    gemma = FakeGemma({"text": "아침에 쓴 글은 더 솔직했다."})
    result = Editor(gemma).tidy("아침에 쓴 글은 더 솔\n직하다.", fix=False)
    assert gemma.asked[0]["system"] == prompts.JOIN
    assert result == {"text": "아침에 쓴 글은 더 솔직하다.", "changes": []}  # Claude가 사진과 맞춘 글자를 Gemma가 바꾸지 못했다


@pytest.mark.parametrize("answer", [{"text": "완전히 새로 쓴 글이다. 원래 글과 전혀 다르다."}, AppError("꺼짐")])
def test_tidy_falls_back_to_joining_lines(answer):
    """AI가 글을 새로 써 버렸거나 꺼져 있으면 줄만 이은 글을 돌려준다."""
    raw = "낙엽 타는 냄새같이\n좋은 것이 있을까."
    assert Editor(FakeGemma(answer)).tidy(raw) == {"text": "낙엽 타는 냄새같이 좋은 것이 있을까.", "changes": []}


def test_translation_keeps_sentence_pairs():
    """영어로 옮길 때 한국어 문장과 영어 문장의 짝이 밀리지 않는다."""
    two = {"title": "책", "parts": [{"heading": "냄새", "sentences": ["가 문장이다."]}, {"heading": "천국", "sentences": ["나 문장이다.", "다 문장이다."]}]}

    def answer(system, prompt, schema):
        """한국어 칸이 그 문장으로만 묶였는지 확인하고, 짝을 맞춘 답을 낸다."""
        # 한국어 칸은 그 문장 그대로만 적을 수 있다(밀림 방지)
        assert schema.model_fields["s2"].annotation.model_fields["ko"].annotation.__args__ == ("나 문장이다.",)
        assert "작은 제목 h2: 천국" in prompt
        pair = lambda ko, en: {"ko": ko, "en": en, "words": [{"ko": "가", "en": "a"}, {"ko": "나", "en": "b"}]}
        return {"title": "Book", "h1": "Smell", "h2": "Heaven", "s1": pair("가 문장이다.", "A."), "s2": pair("나 문장이다.", "B."), "s3": pair("다 문장이다.", "C.")}

    got = Editor(FakeGemma(answer)).translate(TranslateRequest(name="책", review=two))
    assert got["title"] == "Book" and got["headings"] == ["Smell", "Heaven"]
    assert [s["en"] for s in got["sentences"]] == ["A.", "B.", "C."]
    assert set(got["sentences"][0]) == {"en", "words"}


# ================================================================ 선생님: 채점
KO, EN = "나는 벤저민 프랭클린의 자서전을 읽었다.", "I read Benjamin Franklin's autobiography."


def grade(text: str, *answers) -> tuple[dict, FakeGemma]:
    """가짜 Gemma로 정해 둔 원문과 원본에 대해 채점한다."""
    gemma = FakeGemma(*answers)
    return Teacher(None, gemma, Claude()).grade(GradeRequest(text=text, ko=KO, en=EN)), gemma


def test_same_as_original_needs_no_model():
    """원본과 같은 문장은 AI에게 묻지 않고 맞다고 한다."""
    result, gemma = grade("i read benjamin franklins autobiography")
    assert result == {"result": "correct"} and gemma.asked == []


def test_nothing_to_fix_is_correct():
    """AI가 고칠 것이 없다고 하면 맞다."""
    text = "I read the autobiography of Benjamin Franklin."
    result, gemma = grade(text, {"fixed": text})
    assert result == {"result": "correct"} and len(gemma.asked) == 1


def test_a_different_but_fine_sentence_is_correct():
    """모델이 표현만 바꿔 놓았으면 한 번 더 물어 맞는 문장으로 본다."""
    result, gemma = grade("I have read Benjamin Franklin's autobiography.", {"fixed": EN}, {"verdict": prompts.BOTH_FINE})
    assert result == {"result": "correct"} and "문장2: " + EN in gemma.asked[1]["prompt"]


def test_wrong_sentence_is_painted():
    """틀린 문장은 고친 문장과 함께 틀린 낱말과 고친 낱말을 표시한다."""
    result, _ = grade("I readed Benjamin Franklin's autobiography.", {"fixed": EN}, {"verdict": prompts.GRAMMAR_WRONG})
    assert result["result"] == "wrong" and result["fixed"] == EN
    assert ["readed", "bad"] in result["marks"]["mine"] and ["read", "good"] in result["marks"]["fixed"]


def test_korean_is_refused_without_a_model():
    """한글이 섞인 답은 AI에게 묻지 않고 채점하지 않는다."""
    result, gemma = grade("I read 자서전.")
    assert result["result"] == "invalid" and gemma.asked == []


def test_grading_answers_are_kept_short():
    """채점에서 AI 답의 길이를 짧게 묶는다."""
    _, gemma = grade("I readed Benjamin Franklin's autobiography.", {"fixed": EN}, {"verdict": prompts.GRAMMAR_WRONG})
    assert all(a["limit"] < 1000 for a in gemma.asked)


# ================================================================ 선생님: 해설
WRONG = ExplainRequest(ko=KO, text="I readed Benjamin Franklin's autobiography.", fixed=EN)


def test_explain_searches_cards_and_cites_one(book):
    """해설은 문법 카드를 찾고 찾은 카드 가운데서만 근거를 고르게 하며, 설명 속 카드 id는 지운다."""
    def answer(system, prompt, schema):
        """찾은 카드만 고를 수 있게 되어 있는지 보고, 카드 id가 섞인 해설을 낸다."""
        assert "<문법카드>" in prompt and "[g2-" in prompt
        allowed = schema.model_fields["card"].annotation.__args__
        assert "" in allowed and "g9-9" not in allowed  # 찾은 카드만 고를 수 있다
        return {"card": allowed[1], "points": [{"wrong": "readed", "right": "read", "why": "read의 과거형은 read입니다. (card: [g2-3])"}]}

    got = Teacher(book, FakeGemma({"query": "과거형 불규칙 동사"}, answer), Claude()).explain(WRONG)
    assert got["by"] == "gemma" and got["query"] == "과거형 불규칙 동사" and got["card"]["title"]
    assert got["points"] == [{"wrong": "readed", "right": "read", "why": "read의 과거형은 read입니다."}]


def test_explain_drops_words_the_student_did_not_write(book):
    """학생이 쓰지 않은 말을 틀린 말로 짚으면 지우고, 같은 지적은 하나만 남긴다."""
    points = [{"wrong": "has readed", "right": "read", "why": "과거형을 씁니다."}, {"wrong": "has readed", "right": "read", "why": "같은 말"}]
    got = Teacher(book, FakeGemma({"query": "과거형"}, {"card": "", "points": points}), Claude()).explain(WRONG)
    assert got["points"] == [{"wrong": "", "right": "read", "why": "과거형을 씁니다."}] and got["card"] is None


def test_empty_explanation_is_an_error(book):
    """카드 id를 지우고 나면 빈 해설이면 오류로 알린다."""
    with pytest.raises(AppError):
        Teacher(book, FakeGemma({"query": "과거형"}, {"card": "", "points": [{"wrong": "x", "right": "y", "why": "card: [g1-1]"}]}), Claude()).explain(WRONG)


# ================================================================ Claude에게 한 번 더 묻기 (도구 사용 루프)
ANSWER = {"card": "g2-3", "points": [{"wrong": "readed", "right": "read", "why": "read는 과거형도 read입니다."}]}


def test_claude_searches_then_answers(book):
    """Claude는 문법 카드 검색 도구를 부른 뒤 그 결과로 해설하고, 요금을 알려 준다."""
    client = FakeClaudeClient(message(call_block("불규칙 동사 과거형")), message(text_block(ANSWER)))
    got = Teacher(book, FakeGemma(), Claude(client)).explain(WRONG.model_copy(update={"by": "claude"}))
    assert got["by"] == "claude" and got["query"] == "불규칙 동사 과거형" and got["cost"] > 0
    first, second = client.requests
    assert first["model"] == config.CLAUDE_MODEL and first["tools"][0]["name"] == "search_grammar"
    result = second["messages"][-1]["content"][0]
    assert result["type"] == "tool_result" and result["tool_use_id"] == "call1" and "[g" in result["content"]


def test_claude_must_answer_on_the_last_turn(book):
    """마지막 차례에는 도구를 막아 Claude가 반드시 답하게 한다."""
    calls = [message(call_block(f"검색 {i}", id=f"c{i}")) for i in range(config.MAX_EXPLAIN_TURNS - 1)]
    client = FakeClaudeClient(*calls, message(text_block(ANSWER)))
    Teacher(book, FakeGemma(), Claude(client)).explain(WRONG.model_copy(update={"by": "claude"}))
    assert len(client.requests) == config.MAX_EXPLAIN_TURNS
    assert client.requests[-1]["tool_choice"] == {"type": "none"} and "tool_choice" not in client.requests[0]


@pytest.mark.parametrize("problem, says", [
    (message(text_block("{}"), stop="max_tokens"), "끝까지"),
    (anthropic.APIConnectionError(request=None), "인터넷"),
])
def test_claude_problems_become_korean_messages(book, problem, says):
    """Claude 쪽 문제는 한국어 오류 메시지로 바뀐다."""
    with pytest.raises(AppError, match=says):
        Teacher(book, FakeGemma(), Claude(FakeClaudeClient(problem))).explain(WRONG.model_copy(update={"by": "claude"}))
