"""독서 노트: 찍은 쪽들을 챕터로 묶고, 챕터마다 제목을 붙여 블로그 글로 만든다.

    쪽 번호 찾기(코드) → 쪽 순서로 세우기(코드) → 이어지는 쪽은 한 챕터로(코드) → 챕터 제목(Gemma) → 블로그 글(HTML)

본문은 사진에서 읽은 글 그대로 쓴다. AI가 새로 쓰는 것은 제목뿐이다.
"""
from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from pydantic import BaseModel

from . import checks, prompts

EDGE = 2  # 쪽 번호를 찾아보는 맨 위와 맨 아래의 줄 수
SAME_PAGE = 0.8  # 같은 쪽을 두 번 찍었다고 볼 만큼 글이 비슷한 정도
TITLE_MAX = 30  # 챕터 제목의 글자 수
TITLE_READ = 2500  # 제목을 지을 때 모델에게 보여 주는 앞부분의 글자 수


@dataclass
class Page:
    """사진 한 장에서 읽은 쪽."""
    photo: str  # 사진 파일 이름
    text: str  # 다듬은 글. 문단 사이는 줄바꿈
    pages: list[int] = field(default_factory=list)  # 사진 속 쪽 번호. 펼친 두 쪽을 찍었으면 둘, 못 찾았으면 비어 있다


@dataclass
class Chapter:
    """쪽 번호가 이어지는 쪽들을 묶은 챕터."""
    parts: list[Page]
    title: str = ""

    @property
    def pages(self) -> list[int]:
        """챕터에 든 쪽 번호를 겹치지 않게 차례대로 돌려준다."""
        return sorted({n for p in self.parts for n in p.pages})

    @property
    def text(self) -> str:
        """챕터의 글. 쪽에서 끊긴 문장은 이어 붙인다."""
        return join_pages([p.text for p in self.parts])

    def label(self) -> str:
        """'21쪽', '89~91쪽'. 쪽 번호를 모르면 빈 문자열."""
        if not self.pages:
            return ""
        lo, hi = self.pages[0], self.pages[-1]
        return f"{lo}쪽" if lo == hi else f"{lo}~{hi}쪽"

    def key(self) -> str:
        """글이 같으면 같은 값. 글이 그대로인 챕터는 제목을 다시 짓지 않으려고 쓴다."""
        return hashlib.sha1(self.text.encode()).hexdigest()[:12]


# ================================================================ 쪽 번호
ALONE = re.compile(r"[-–—|·•()\[\]\s]*(\d{1,4})[-–—|·•()\[\]\s]*")  # '21', '- 21 -', '| 21'
HEADER = re.compile(r"(\d{1,4})\s+.*[^\d\s].*|.*[^\d\s].*\s(\d{1,4})")  # '41 2장 걷기와 쓰기', '2장 걷기와 쓰기 41'


def find_page_numbers(raw: str) -> tuple[list[int], set[int]]:
    """사진에서 읽은 글(사진의 줄 그대로)의 맨 위나 맨 아래 줄에서 쪽 번호를 찾는다. (쪽 번호들, 그 번호가 적힌 줄의 자리들)

    숫자만 있는 줄을 먼저 보고, 없으면 맨 첫 줄이나 맨 끝 줄이 짧은 머리글이면 그 맨 앞이나 맨 끝의 숫자를 본다.
    펼친 두 쪽을 찍어 이어지는 번호가 둘 나오면 둘 다 돌려준다.
    """
    lines = raw.splitlines()
    filled = [i for i, line in enumerate(lines) if line.strip()]
    edges = list(dict.fromkeys(filled[-EDGE:][::-1] + filled[:EDGE]))  # 쪽 번호는 아래에 많으므로 아래부터 본다
    found = [(int(m[1]), i) for i in edges if (m := ALONE.fullmatch(lines[i].strip()))]
    if not found and filled:  # 머리글은 문장이 아니므로 마침표로 끝나지 않는다. 본문을 머리글로 잘못 보지 않게 맨 끝 줄과 맨 첫 줄만 본다
        found = [
            (int(m[1] or m[2]), i) for i in dict.fromkeys([filled[-1], filled[0]])
            if len(lines[i].strip()) <= 25 and not re.search(r"[.!?]$", lines[i].strip()) and (m := HEADER.fullmatch(lines[i].strip()))
        ]
    numbers = list(dict.fromkeys(n for n, _ in found if n > 0))
    numbers = sorted(numbers[:2]) if len(numbers) >= 2 and abs(numbers[0] - numbers[1]) == 1 else numbers[:1]
    return numbers, {i for n, i in found if n in numbers}


def page_numbers(raw: str) -> list[int]:
    """읽은 글에서 쪽 번호만 찾아 돌려준다."""
    return find_page_numbers(raw)[0]


def label_numbers(label: str) -> list[int]:
    """'21', '54-55', '89~91' 같은 쪽 표시에서 번호들. 사람이 고쳐 적은 쪽 번호를 그대로 따르려고 쓴다."""
    found = [int(n) for n in re.findall(r"\d+", label)][:2]
    if len(found) == 2 and 0 < found[1] - found[0] <= 3:
        return list(range(found[0], found[1] + 1))
    return found[:1]


def bare(line: str) -> str:
    """머리글끼리 견줄 때 쓰는 모양. 쪽마다 다른 번호와 띄어쓰기를 뺀다."""
    return re.sub(r"[\d\s]", "", line)


def running_heads(raws: list[str], book: str = "") -> set[str]:
    """쪽마다 되풀이되는 머리글·꼬리글(맨 첫 줄이나 맨 끝 줄)의 bare 모양들.

    서로 다른 쪽 두 장 넘게 같은 줄이 나오거나, 책 이름과 같은 줄이다. 같은 쪽을 두 번 찍은 사진은 한 번만 센다.
    한 쪽만 보는 모델은 그 줄이 쪽마다 되풀이되는지 알 수 없어 본문으로 남기기 쉽다.
    """
    seen: dict[str, set] = {}
    for n, raw in enumerate(raws):
        lines = [line for line in raw.splitlines() if line.strip()]
        page = tuple(page_numbers(raw)) or n  # 쪽 번호를 모르면 사진마다 다른 쪽으로 본다
        for line in {bare(x) for x in lines[:1] + lines[-1:]}:
            if 0 < len(line) <= 20:
                seen.setdefault(line, set()).add(page)
    heads = {line for line, pages in seen.items() if len(pages) >= 2}
    return heads | ({bare(book)} if bare(book) else set())


def body(raw: str, heads: set[str] = frozenset()) -> str:
    """사진에서 읽은 글에서 쪽 번호 줄과 머리글·꼬리글 줄을 뺀다. 문단을 가르는 빈 줄은 그대로 둔다."""
    lines = raw.splitlines()
    _, numbered = find_page_numbers(raw)
    filled = [i for i, line in enumerate(lines) if line.strip()]
    edges = {filled[0], filled[-1]} if filled else set()
    drop = numbered | {i for i in edges if bare(lines[i]) in heads}
    return "\n".join(line for i, line in enumerate(lines) if i not in drop).strip()


# ================================================================ 순서와 챕터
def natural(name: str) -> list:
    """'IMG_9.jpg'가 'IMG_10.jpg'보다 앞에 오게 숫자는 숫자로 견준다. 휴대폰은 찍은 순서대로 이름을 붙인다."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.lower()) for t in re.split(r"(\d+)", name)]


def in_order(pages: list[Page]) -> list[Page]:
    """쪽 번호 순서로 세운다. 쪽 번호가 없는 사진은 찍은 순서에서 바로 앞 사진의 뒤에 둔다."""
    shot = sorted(pages, key=lambda p: natural(p.photo))
    keys = []
    for i, p in enumerate(shot):
        if p.pages:
            keys.append((p.pages[0], 0, i))
            continue
        before = next((q.pages[0] for q in reversed(shot[:i]) if q.pages), None)
        after = next((q.pages[0] for q in shot[i + 1 :] if q.pages), None)
        keys.append((before, 1, i) if before is not None else (after, -1, i) if after is not None else (0, 0, i))
    return [p for _, p in sorted(zip(keys, shot), key=lambda pair: pair[0])]


def similar(a: str, b: str) -> float:
    """빈칸을 빼고 두 글이 얼마나 비슷한지 0~1로 잰다."""
    a, b = re.sub(r"\s", "", a), re.sub(r"\s", "", b)
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def chapters(pages: list[Page]) -> list[Chapter]:
    """이어지는 쪽은 한 챕터로 묶고, 떨어진 쪽은 새 챕터로 시작한다.

    같은 쪽을 두 번 찍었으면 글이 더 긴 사진만 남긴다. 쪽 번호가 하나도 없으면 사진 한 장이 한 챕터다.
    """
    numbered = any(p.pages for p in pages)
    found: list[Chapter] = []
    for p in in_order([p for p in pages if p.text.strip()]):
        last = found[-1] if found else None
        joins = last is not None and numbered and (not p.pages or not last.pages or p.pages[0] <= last.pages[-1] + 1)
        if not joins:
            found.append(Chapter([p]))
            continue
        twin = next((q for q in last.parts if p.pages and q.pages == p.pages and similar(q.text, p.text) >= SAME_PAGE), None)
        if twin is None:
            last.parts.append(p)
        elif len(p.text) > len(twin.text):
            last.parts[last.parts.index(twin)] = p
    return found


def join_pages(texts: list[str]) -> str:
    """쪽의 글을 잇는다. 앞 쪽이 문장 중간에서 끝났으면 다음 쪽의 첫 문단과 한 문단으로 붙인다."""
    out = ""
    for text in (t.strip() for t in texts):
        if not text:
            continue
        if not out:
            out = text
        elif re.search(r"[.!?…\"”’』」)]$", out):
            out += "\n" + text
        else:
            out += " " + text
    return out


def sentences(text: str) -> list[str]:
    """글을 문장으로 나눈다. 화면(web/static/collect.js의 split)과 같은 규칙이다."""
    text = re.sub(r"([.!?…][\"”’』」)]*)\s+", "\\1\n", text)
    return [s.strip() for s in re.split(r"\n+", text) if s.strip()]


# ================================================================ 챕터 제목 (Gemma)
# 챕터 제목 짓기의 답: 중심 문장과 제목
class Titled(BaseModel):
    key: str  # 이 대목의 중심 문장. 먼저 글에서 그대로 옮겨 적게 해서 제목이 글에 기대게 한다
    title: str


def clean_title(title: str) -> str:
    """제목 앞뒤의 따옴표와 괄호, 끝의 마침표를 뗀다."""
    return title.strip().strip("\"'“”‘’「」『』《》<>").strip().rstrip(".")


def check_title(title: str, text: str, used: list[str], book: str) -> list[str]:
    """제목이 규칙을 지켰는지. 어긴 것을 모델에게 그대로 돌려줄 말로 적는다."""
    problems = []
    if not 4 <= len(title) <= TITLE_MAX:
        problems.append(f"제목이 {len(title)}자다. {TITLE_MAX}자 안쪽의 짧은 한 문장으로 쓴다.")
    if not re.search(r"[가-힣]", title):
        problems.append("제목은 한국어로 쓴다.")
    if re.search(r"\d+\s*(쪽|p\b|페이지)", title):
        problems.append("제목에 쪽 번호를 넣지 않는다.")
    if title in used:
        problems.append("앞 챕터의 제목과 같다. 이 대목만의 내용으로 짓는다.")
    if book and re.sub(r"\s", "", title) == re.sub(r"\s", "", book):
        problems.append("책 이름을 그대로 쓰지 않는다. 이 대목의 내용으로 짓는다.")
    missing = sorted(checks.numbers(title) - checks.numbers(text))
    if missing:
        problems.append(f"제목의 숫자 {', '.join(missing)}은(는) 글에 없다.")
    return problems


def name_chapters(gemma, found: list[Chapter], book: str, known: dict[str, str] | None = None) -> None:
    """챕터마다 제목을 붙인다. known(글의 key → 제목)에 있는 챕터는 다시 짓지 않는다.

    한 번 어기면 무엇을 어겼는지 알려 주고 한 번 더 짓게 한다. 그래도 어기면 제목 없이 둔다(쪽 번호만 나온다).
    """
    known = known or {}
    used: list[str] = []
    for chapter in found:
        if chapter.key() in known:
            chapter.title = known[chapter.key()]
            used.append(chapter.title)
            continue
        prompt = prompts.title_prompt(book, chapter.text[:TITLE_READ], used)
        title, problems = "", ["처음"]
        for _ in range(2):
            title = clean_title(gemma.ask(prompts.TITLE, prompt, Titled, temperature=0.3, limit=400).title)
            problems = check_title(title, chapter.text, used, book)
            if not problems:
                break
            prompt += f"\n\n<먼저지은제목>{title}</먼저지은제목>\n<고칠점>\n" + "\n".join(problems) + "\n</고칠점>"
        chapter.title = "" if problems else title
        used.append(chapter.title)


# ================================================================ 블로그 글
def source(name: str, by: str) -> str:
    """출처 표기: 『책 이름』, 지은이"""
    return f"『{name}』" + (f", {by}" if by else "")


def to_html(found: list[Chapter], name: str, by: str) -> str:
    """1. 제목 (21쪽) → 본문 문단들 → … → 출처"""
    out = []
    for i, chapter in enumerate(found, 1):
        head = f"{i}. {html.escape(chapter.title)}" if chapter.title else f"{i}."
        label = f" <small>({chapter.label()})</small>" if chapter.label() else ""
        out.append(f"<h3>{head}{label}</h3>")
        out += [f"<p>{html.escape(p.strip())}</p>" for p in chapter.text.split("\n") if p.strip()]
    out.append(f"<p><small>출처: {html.escape(source(name, by))}</small></p>")
    return "\n".join(out)
