"""문법 카드를 읽고 검색한다. RAG(검색 증강 생성)의 '검색'을 맡는 곳이다.

벡터 DB나 임베딩 모델을 쓰지 않고, 검색 엔진이 널리 쓰는 BM25 점수를 직접 구현했다.
- 카드가 수십 장뿐이라 메모리에서 전부 비교해도 금방 끝난다. 채점을 기다리는 시간이 늘지 않는다.
- 외부 서비스가 없으니 서버리스(Vercel)에 올리기 쉽고, 검색에는 요금이 들지 않는다.

한국어는 조사와 어미 때문에 낱말 모양이 자꾸 바뀐다('관사를', '관사가'). 그래서 낱말이 아니라 글자 조각으로 비교한다.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Card:
    """문법 카드 한 장: id, 제목, 본문."""
    id: str
    title: str
    text: str


def grams(text: str) -> list[str]:
    """한글은 한 글자와 두 글자 조각으로, 영어는 낱말 그대로. '관사 the' → ['관사', '관', '사', 'the']"""
    out: list[str] = []
    for word in re.findall(r"[가-힣]+|[a-z0-9]+", text.lower()):
        if word[0] >= "가":
            out += [word[i : i + 2] for i in range(len(word) - 1)] + list(word)
        else:
            out.append(word)
    return out


class GrammarBook:
    """문법 카드 묶음. BM25로 질문에 맞는 카드를 찾는다."""
    # BM25의 손잡이 두 개. K1: 같은 말이 여러 번 나올 때 점수를 얼마나 더 줄지. B: 긴 카드를 얼마나 깎을지.
    K1, B = 1.2, 0.5

    def __init__(self, cards: list[Card]):
        """카드마다 낱말 조각을 세어 검색 색인을 만든다."""
        self.cards = cards
        # 제목에 나온 말이 본문에 나온 말보다 중요하므로 세 번 센다
        self._bags = [Counter(grams(f"{c.title} {c.title} {c.title} {c.text}")) for c in cards]
        self._lengths = [sum(bag.values()) for bag in self._bags]
        self._average = sum(self._lengths) / max(1, len(cards))
        self._df = Counter(g for bag in self._bags for g in bag)  # 조각마다 몇 장의 카드에 나오는지

    def search(self, query: str, k: int = 3) -> list[Card]:
        """질문과 비슷한 카드를 비슷한 순서로 k장까지."""
        wanted = set(grams(query))
        scored = []
        for card, bag, length in zip(self.cards, self._bags, self._lengths):
            score = sum(self._score(g, bag[g], length) for g in wanted if g in bag)
            if score > 0:
                scored.append((-score, card.id, card))
        return [card for _, _, card in sorted(scored)[:k]]

    def _score(self, gram: str, count: int, length: int) -> float:
        """조각 하나의 BM25 점수: 드문 조각일수록, 자주 나올수록, 카드가 짧을수록 높다."""
        n, df = len(self.cards), self._df[gram]
        rarity = math.log(1 + (n - df + 0.5) / (df + 0.5))
        return rarity * count * (self.K1 + 1) / (count + self.K1 * (1 - self.B + self.B * length / self._average))

    def get(self, card_id: str) -> Card | None:
        """id로 카드 한 장을 찾는다. '[g2-1]'처럼 괄호가 붙어 와도 된다."""
        return next((c for c in self.cards if c.id == card_id.strip().strip("[]")), None)

    @classmethod
    def load(cls, folder: Path) -> "GrammarBook":
        """'## 제목' 하나가 카드 한 장이다. 파일 g1_noun.md 의 둘째 카드는 id가 g1-2 가 된다."""
        cards = []
        for path in sorted(folder.glob("*.md")):
            prefix = path.stem.split("_")[0]
            parts = re.split(r"^##\s+(.+)$", path.read_text(encoding="utf-8"), flags=re.M)[1:]  # [제목, 본문, 제목, 본문, ...]
            cards += [Card(f"{prefix}-{i // 2 + 1}", parts[i].strip(), parts[i + 1].strip()) for i in range(0, len(parts), 2)]
        return cls(cards)
