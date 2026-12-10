"""편집자 에이전트: 찍은 책의 글을 저자가 말하듯 한 편의 글로 요약하고(내 생각은 끝에 따로), 영어로 옮긴다.

    초안 쓰기 ─▶ 규칙 검사(코드) ─▶ 사실 확인(모델) ─▶ 통과하면 화면으로
        ▲                                        │
        └──── 무엇이 잘못됐는지 알려 주고 다시 쓰게 한다 ◀──┘

쓰는 모델과 확인하는 모델은 같지만, 확인할 때는 자기가 쓴 글인 줄 모르게 따로 묻는다. 쓸 때 놓친 것을 남의 글 보듯 찾아낸다.
"""
from __future__ import annotations

from typing import Iterator, Literal

from pydantic import BaseModel, Field, create_model

from . import checks, config, prompts
from .config import AppError
from .gemma import Gemma
from .schemas import Review, ReviewRequest, Tidied, TranslateRequest


# 리뷰 문장 하나를 사실 확인한 답: 근거가 되는 말과 판정
class FactCheck(BaseModel):
    basis: str  # 근거가 되는 말을 먼저 찾아 적게 한 다음 판정하게 한다. 순서를 바꾸면 대충 맞다고 해 버린다
    ok: bool


# 영어로 옮길 때 함께 익힐 낱말 하나(한국어와 영어)
class Word(BaseModel):
    ko: str
    en: str


def per_sentence(items: list[type[BaseModel]], **extra) -> type[BaseModel]:
    """문장마다 답을 하나씩 받는 모양을 만든다(s1, s2, ...). 목록으로 받으면 작은 모델은 개수를 자주 틀린다."""
    return create_model("PerSentence", **extra, **{f"s{i}": (item, ...) for i, item in enumerate(items, 1)})


def pair(i: int, sentence: str) -> type[BaseModel]:
    """'이 한국어 문장을 글자 그대로 적은 다음, 그 영어를 적어라'라는 모양.

    영어만 적게 했더니 긴 문장을 둘로 나누다가 그 뒤의 짝이 모두 밀렸다. 한국어를 먼저 적게 강제하니 밀리지 않는다.
    """
    return create_model(f"Pair{i}", ko=(Literal[sentence], ...), en=(str, ...), words=(list[Word], Field(min_length=2, max_length=3)))


def polish(review: Review) -> Review:
    """모델에게 다시 시킬 것도 없는 잔손질."""
    parts = [p.model_copy(update={"sentences": [checks.fix_particles(s) for s in p.sentences]}) for p in review.parts]
    if len(parts) == 1:  # 묶음이 하나뿐이면 작은 제목은 필요 없다
        parts[0].heading = ""
    return review.model_copy(update={"parts": parts})


class Editor:
    """편집자 에이전트: 사진 글 다듬기, 리뷰 쓰기(쓰고 검사하고 고치기), 영어로 옮기기."""
    def __init__(self, gemma: Gemma):
        """gemma는 글을 쓰고 검사하는 로컬 AI다."""
        self.gemma = gemma

    # ------------------------------------------------------------ 사진에서 읽은 글 다듬기
    def tidy(self, raw: str, *, strict: bool = False, fix: bool = True) -> dict:
        """끊긴 줄을 잇고 잘못 읽은 글자를 고친다. 무엇을 고쳤는지도 알려 주어 사람이 확인할 수 있게 한다.

        strict: AI가 멈추거나 꺼져 있으면 줄만 잇지 않고 오류를 낸다. 드라이브 정리처럼 나중에 다시 해도 되는 일에 쓴다.
        fix: False면 글자는 그대로 두고 줄만 잇는다. Claude가 사진과 맞춰 이미 고친 글에 쓴다.
        """
        try:
            text = self.gemma.ask(prompts.TIDY if fix else prompts.JOIN, raw, Tidied).text.strip()
        except AppError:
            if strict:
                raise
            text = ""
        if not text or checks.too_different(raw, text):  # AI가 없거나 엉뚱하게 고쳤으면 줄만 잇는다
            return {"text": checks.join_lines(raw), "changes": []}
        if not fix:
            text = checks.keep_letters(raw, text)
        return {"text": text, "changes": checks.changes(raw, text)}

    # ------------------------------------------------------------ 한국어 리뷰
    def write(self, req: ReviewRequest) -> Iterator[dict]:
        """리뷰를 쓴다. 무엇을 하고 있는지 알리는 소식(step)을 내보내다가 마지막에 리뷰(review)를 내보낸다."""
        notes = prompts.notes(req.name, req.by, req.excerpts)
        prompt, best = notes, None
        for turn in range(1, config.MAX_DRAFTS + 1):
            yield {"type": "step", "text": "초안을 쓰고 있어요." if turn == 1 else "지적받은 곳을 고쳐 쓰고 있어요."}
            review = self.gemma.ask(prompts.EDITOR, prompt, Review, temperature=0.3)
            review = polish(review)
            rules = checks.check_review(review, [e.text for e in req.excerpts], notes)
            yield {"type": "step", "text": f"규칙 검사: {'통과' if not rules else f'{len(rules)}곳을 고쳐야 해요.'}"}
            doubts, forgotten = self._fact_check(notes, review.sentences(), req)
            yield {"type": "step", "text": f"사실 확인: {'통과' if not doubts else '근거가 없는 문장 ' + ', '.join(f'{n}번' for n in doubts)}"}
            if forgotten:
                yield {"type": "step", "text": f"빠뜨린 내 생각이 {len(forgotten)}개 있어요."}

            faults = len(rules) + len(doubts) + len(forgotten)
            if best is None or faults < best[0]:
                best = (faults, review, doubts)
            if not faults:
                break
            complaints = rules + [f"{n}번 문장은 <책>, <발췌>, <내생각>에 근거가 없다. 빼거나 근거에 맞게 고친다." for n in doubts]
            complaints += [f"<내생각>을 빠뜨렸다: “{t}”. 알맞은 자리에 넣는다." for t in forgotten]
            prompt = f"{notes}\n\n<먼저쓴글>\n{review.model_dump_json()}\n</먼저쓴글>\n<고칠점>\n" + "\n".join(complaints) + "\n</고칠점>\n\n먼저 쓴 글에서 고칠 점만 고쳐 다시 쓴다."
        _, review, doubts = best  # 끝까지 통과하지 못했으면 가장 나은 것을 주고, 의심스러운 문장은 화면에 표시해 사람이 고치게 한다
        yield {"type": "review", "review": review.model_dump(), "doubts": doubts}

    def _fact_check(self, notes: str, sentences: list[str], req: ReviewRequest) -> tuple[list[int], list[str]]:
        """(근거가 없는 문장의 번호들, 리뷰에 들어가지 않은 내 생각들)"""
        thoughts = [e.thought for e in req.excerpts if e.thought]
        shape = per_sentence([FactCheck] * len(sentences), **{f"t{i}": (int, ...) for i in range(1, len(thoughts) + 1)})
        result = self.gemma.ask(prompts.FACT_CHECK, prompts.fact_check_prompt(notes, sentences, thoughts), shape)
        doubts = [i for i in range(1, len(sentences) + 1) if not getattr(result, f"s{i}").ok]
        return doubts, [t for i, t in enumerate(thoughts, 1) if getattr(result, f"t{i}") == 0]

    # ------------------------------------------------------------ 영어로 옮기기
    def translate(self, req: TranslateRequest) -> dict:
        """한국어 리뷰를 영어로 옮긴다. 화면은 리뷰를 받자마자, 그리고 사용자가 한글을 고쳤을 때 부른다. 이것이 영작의 '영문판'이 된다."""
        sentences, headings = req.review.sentences(), [p.heading for p in req.review.parts]
        extra = {"title": (str, ...), **{f"h{i}": (str, ...) for i, h in enumerate(headings, 1) if h}}
        prompt = (
            f"<참고>\n{prompts.notes(req.name, req.by, req.excerpts)}\n</참고>\n\n제목: {req.review.title}\n"
            + "".join(f"작은 제목 h{i}: {h}\n" for i, h in enumerate(headings, 1) if h)
            + prompts.numbered(sentences)
        )
        result = self.gemma.ask(prompts.TRANSLATOR, prompt, per_sentence([pair(i, s) for i, s in enumerate(sentences, 1)], **extra), temperature=0.2)
        return {
            "title": result.title,
            "headings": [getattr(result, f"h{i}", "") for i in range(1, len(headings) + 1)],
            "sentences": [getattr(result, f"s{i}").model_dump(include={"en", "words"}) for i in range(1, len(sentences) + 1)],
        }
