"""선생님 에이전트: 영작을 채점하고, 왜 틀렸는지 설명한다.

채점: 고쳐 쓰게 하기(모델) ─▶ 그대로면 맞음
                          └▶ 달라졌으면 다시 묻기(모델) ─▶ 둘 다 맞음 ─▶ 맞음
                                                      └▶ 틀림 ─▶ 낱말끼리 견주어 빨강·초록 칠하기(코드)
해설: 문법 용어 떠올리기(모델) ─▶ 문법 카드 검색(코드) ─▶ 카드를 읽고 설명하기(모델)
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, create_model

from . import checks, prompts
from .claude import Claude
from .config import AppError
from .gemma import Gemma
from .grammar import Card, GrammarBook
from .schemas import ExplainRequest, Explanation, Fixed, GradeRequest, Query


SHORT = 700  # 문장 하나를 다루는 답의 최대 길이(토큰)


# 한 번 더 보기의 답: 받은 문장이 틀렸는지 맞는지, 셋 가운데 하나
class SecondLook(BaseModel):
    verdict: Literal["문장1은 문법이 틀렸다", "문장1은 원문과 뜻이 다르다", "문장1도 맞는 문장이다"]


class Teacher:
    """선생님 에이전트: 영어 문장을 채점하고, 틀린 곳을 문법 카드에 기대어 설명한다."""
    def __init__(self, book: GrammarBook, gemma: Gemma, claude: Claude):
        """book은 문법 카드, gemma는 채점과 해설에 쓰는 로컬 AI, claude는 해설을 Claude에게 맡길 때 쓴다."""
        self.book = book
        self.gemma = gemma
        self.claude = claude

    # ------------------------------------------------------------ 채점
    def grade(self, req: GradeRequest) -> dict:
        """채점: 규칙 검사 → 원본과 같은지 → Gemma가 고치기 → 한 번 더 보기 → 바뀐 낱말 표시."""
        refusal = checks.refuse_to_grade(req.text, req.en)
        if refusal:
            return {"result": "invalid", "message": refusal}
        if checks.same_sentence(req.text, req.en):
            return correct()  # 원본과 똑같으면 모델을 부르지 않는다
        fixed = self.gemma.ask(prompts.FIX, prompts.fix_prompt(req.ko, req.text), Fixed, limit=SHORT).fixed.strip()
        if not fixed or checks.same_sentence(fixed, req.text):
            return correct()
        # 표현만 바꿔 놓고 '고쳤다'고 할 때가 있다. 그래서 정말 틀렸는지 한 번 더 묻는다.
        look = self.gemma.ask(prompts.SECOND_LOOK, prompts.second_look_prompt(req.ko, req.text, fixed), SecondLook, limit=SHORT)
        return correct() if look.verdict == prompts.BOTH_FINE else wrong(req.text, fixed)

    # ------------------------------------------------------------ 해설
    def explain(self, req: ExplainRequest) -> dict:
        """해설: Gemma나 Claude가 문법 카드를 찾아 근거로 삼고, 고칠 점을 설명한다."""
        answer = self._ask_claude(req) if req.by == "claude" else self._ask_gemma(req)
        explanation: Explanation = answer.pop("explanation")
        return {"by": req.by, **present(explanation, req.text, self.book), **answer}

    def _ask_gemma(self, req: ExplainRequest) -> dict:
        """찾을 말을 정하고 → 카드를 찾고 → 카드를 읽으며 설명한다."""
        prompt = prompts.explain_prompt(req.ko, req.text, req.fixed)
        query = self.gemma.ask(prompts.QUERY, prompt, Query, limit=SHORT).query
        cards = self.book.search(query)
        # 찾은 카드의 id만 고를 수 있게 모양을 좁힌다. 없는 카드를 지어낼 수 없다.
        choice = Literal[tuple([""] + [c.id for c in cards])]
        shape = create_model("Explain", __base__=Explanation, card=(choice, Field(description="근거로 삼은 문법 카드의 id. 없으면 빈 문자열")))
        explanation = self.gemma.ask(prompts.EXPLAIN, f"{prompt}\n\n<문법카드>\n{prompts.cards_text(cards)}\n</문법카드>", shape, limit=SHORT)
        return {"explanation": explanation, "query": query}

    def _ask_claude(self, req: ExplainRequest) -> dict:
        """Claude가 스스로 카드를 찾아 가며 설명한다(도구 사용)."""
        explanation, queries, cost = self.claude.ask(
            system=prompts.EXPLAIN_CLAUDE,
            prompt=prompts.explain_prompt(req.ko, req.text, req.fixed),
            tool=prompts.SEARCH_TOOL,
            run=lambda args: prompts.cards_text(self.book.search(str(args.get("query", "")))),
            schema=Explanation,
        )
        return {"explanation": explanation, "query": ", ".join(str(q.get("query", "")) for q in queries), "cost": cost}


def correct() -> dict:
    """맞았다는 채점 결과."""
    return {"result": "correct"}


def wrong(text: str, fixed: str) -> dict:
    """틀렸다는 채점 결과와, 두 문장에서 바뀐 낱말 표시."""
    return {"result": "wrong", "fixed": fixed, "marks": checks.compare(text, fixed)}


def present(explanation: Explanation, text: str, book: GrammarBook) -> dict:
    """설명을 화면에 보낼 모양으로. 학생이 쓰지 않은 말을 틀렸다고 짚었으면 그 부분은 지운다."""
    points: dict[tuple, dict] = {}  # 같은 곳을 두 번 설명하면 처음 것만 남긴다
    for p in explanation.points:
        why = checks.drop_card_ids(p.why)
        if why:
            wrong = p.wrong if p.wrong.strip().lower() in text.lower() else ""
            points.setdefault((p.wrong, p.right), {"wrong": wrong, "right": p.right, "why": why})
    if not points:
        raise AppError("설명을 만들지 못했습니다. 다시 시도해 주세요.")
    card: Card | None = book.get(explanation.card)
    return {"points": list(points.values()), "card": {"title": card.title, "text": card.text} if card else None}


# ================================================================ 체험하기
def sample_answer(sample: dict, index: int, text: str) -> dict | None:
    """체험하기에 미리 적어 둔 답 가운데 같은 것. 없으면 None."""
    answers = sample["answers"][index] if index < len(sample["answers"]) else []
    return next((a for a in answers if checks.same_sentence(a["text"], text)), None)


def grade_sample(sample: dict, index: int, text: str) -> dict | None:
    """모델 없이 하는 채점. 미리 적어 둔 답이 아니면 None."""
    en = sample["review"]["lines"][index]["en"]
    refusal = checks.refuse_to_grade(text, en)
    if refusal:
        return {"result": "invalid", "message": refusal}
    if checks.same_sentence(text, en):
        return correct()
    saved = sample_answer(sample, index, text)
    if saved is None:
        return None
    return wrong(text, saved["fixed"]) if saved.get("fixed") else correct()


def explain_sample(sample: dict, index: int, text: str, book: GrammarBook) -> dict | None:
    """체험하기 예시에 저장된 해설을 꺼낸다. 없으면 None."""
    saved = sample_answer(sample, index, text)
    if not saved or not saved.get("points"):
        return None
    explanation = Explanation(points=saved["points"], card=saved.get("card", ""))
    return {"by": "saved", **present(explanation, text, book), "query": saved.get("query", "")}
