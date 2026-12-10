"""주고받는 자료의 모양. 모양이 맞지 않는 자료는 Pydantic이 걸러 낸다."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints


def text(limit: int, least: int = 1):
    """앞뒤 빈칸을 뗀 글. 길이가 least~limit 글자여야 한다."""
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=least, max_length=limit)]


# ================================================================ 리뷰
class Part(BaseModel):
    heading: text(60, 0)  # 묶음이 하나뿐이면 비운다
    sentences: list[text(300)] = Field(min_length=1, max_length=20)


class Review(BaseModel):
    """편집자 에이전트가 쓰는 한국어 리뷰."""

    title: text(100)
    parts: list[Part] = Field(min_length=1, max_length=8)

    def sentences(self) -> list[str]:
        return [s for p in self.parts for s in p.sentences]


# ================================================================ 화면 → 서버
class TidyRequest(BaseModel):
    text: text(8000)
    proofread: bool = False  # Claude가 사진과 맞춰 고친 글이면 글자는 두고 줄만 잇는다


class Excerpt(BaseModel):
    """사진 한 장에서 고른 문장들과 내 생각."""

    page: text(20, 0) = ""
    text: text(3000)
    thought: text(600, 0) = ""


class ReviewRequest(BaseModel):
    name: text(80)  # 책 이름이나 주제
    by: text(80, 0) = ""  # 지은이나 출처
    excerpts: list[Excerpt] = Field(min_length=1, max_length=20)


class TranslateRequest(BaseModel):
    name: text(80)
    by: text(80, 0) = ""
    excerpts: list[Excerpt] = Field(default=[], max_length=20)  # 낱말의 뜻을 정확히 알기 위한 참고 자료
    review: Review


class GradeRequest(BaseModel):
    text: text(500, 0)  # 사용자가 쓴 영어
    ko: text(400, 0) = ""
    en: text(500, 0) = ""  # 원본 영문
    sample: str = Field(default="", max_length=60)  # 체험하기라면 저장된 글의 이름
    index: int = Field(default=0, ge=0, le=100)  # 체험하기에서 몇 번째 문장인지


class ExplainRequest(BaseModel):
    ko: text(400)
    text: text(500)
    fixed: text(500)
    by: Literal["gemma", "claude"] = "gemma"
    sample: str = Field(default="", max_length=60)
    index: int = Field(default=0, ge=0, le=100)


# ================================================================ 모델 → 서버
class Tidied(BaseModel):
    text: str


class Fixed(BaseModel):
    fixed: str


class Point(BaseModel):
    """고친 곳 하나의 설명."""

    wrong: str = Field(description="학생 문장에서 틀린 부분을 글자 그대로")
    right: str = Field(description="그 부분을 고친 것")
    why: str = Field(description="왜 고쳤는지 한국어 존댓말 한두 문장")


class Explanation(BaseModel):
    # 카드를 먼저 고르고 설명을 쓰게 한다. 순서를 바꾸면 설명 속에 'card: [g2-1]' 같은 말이 섞인다
    card: str = Field(description="설명의 근거로 삼은 문법 카드의 id. 알맞은 카드가 없으면 빈 문자열")
    points: list[Point]


class Query(BaseModel):
    query: str
