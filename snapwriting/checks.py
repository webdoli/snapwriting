"""모델 없이 규칙으로 하는 검사와 비교.

모델은 시키지 않은 것을 고치거나 책을 길게 베낄 수 있다. 코드로 확인할 수 있는 것은 코드로 확인한다.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from . import config
from .schemas import Review


# ================================================================ 영어 문장 비교
def normalize(text: str) -> str:
    """대소문자·문장부호·띄어쓰기 차이를 없앤다. 'It's  2026!' → 'its 2026'"""
    text = re.sub(r"[’'`]", "", text.lower())
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)  # 100,000 → 100000
    return " ".join(re.findall(r"[a-z0-9%$.]+(?<!\.)", text))


def same_sentence(a: str, b: str) -> bool:
    """대소문자, 문장부호, 빈칸을 따지지 않고 같은 문장인지 본다. 빈 문장은 같다고 하지 않는다."""
    return bool(normalize(a)) and normalize(a) == normalize(b)


def refuse_to_grade(text: str, answer: str) -> str:
    """채점할 필요도 없는 글이면 그 까닭을, 괜찮으면 빈 문자열을 돌려준다. 모델을 부르지 않으니 바로 답할 수 있다."""
    if re.search(r"[가-힣ㄱ-ㅎㅏ-ㅣ]", text):
        return "한글이 섞여 있어요. 영어로만 써 주세요."
    if not normalize(text):
        return "영어로 문장을 써 주세요."
    if len(text.split()) < max(2, len(answer.split()) * 0.3):
        return "아직 문장이 너무 짧아요. 조금 더 써 보세요."
    return ""


def compare(mine: str, fixed: str) -> dict:
    """내 문장과 고친 문장을 낱말끼리 견주어 빨간색과 초록색으로 칠할 곳을 정한다.

    돌려주는 값은 [글, 표시] 조각들이다. 표시: "" 같음, "bad" 틀린 낱말(빨강), "gap" 낱말이 빠진 자리(빨강), "good" 고친 낱말(초록)
    예) 'She bought car.' / 'She bought a car.' → mine: [['She bought', ''], ['', 'gap'], ['car.', '']]
    """
    a, b = mine.split(), fixed.split()
    matcher = SequenceMatcher(None, [normalize(w) or w for w in a], [normalize(w) or w for w in b], autojunk=False)
    out: dict[str, list] = {"mine": [], "fixed": []}
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        same = tag == "equal"
        out["mine"].append([" ".join(a[i1:i2]), "" if same else "bad" if i2 > i1 else "gap"])
        if j2 > j1:
            out["fixed"].append([" ".join(b[j1:j2]), "" if same else "good"])
    return out


def drop_card_ids(text: str) -> str:
    """설명에 섞여 나온 문법 카드 번호('card: [g2-1]')를 지운다. 사용자에게는 뜻 없는 글자다."""
    text = re.sub(r"\([^()]*(?:\bg\d+-\d+\b|\bcard)[^()]*\)", " ", text)  # 괄호 안에 있으면 괄호째
    text = re.sub(r"(?:card|카드)?\s*:?\s*\[?\bg\d+-\d+\b\]?|\bcard\s*:\s*(?:\[[^\]]*\])?", " ", text)
    return re.sub(" (?=[.,!?])", "", " ".join(text.split()))


# ================================================================ 사진에서 읽은 글
def join_lines(raw: str) -> str:
    """사진의 줄을 잇는다. 빈 줄(문자 인식이 문단이 바뀐다고 본 곳)에서만 줄을 바꾼다. AI 없이 하는 가장 단순한 방법."""
    paragraphs = (re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", raw))
    return "\n".join(p for p in paragraphs if p)


def changes(raw: str, tidied: str) -> list[dict]:
    """AI가 글을 다듬으면서 바꾼 곳. 띄어쓰기와 줄바꿈은 보지 않는다.

    사람이 사진과 견주어 볼 수 있게 화면에 밑줄로 보여 준다. now: 지금의 낱말, was: 사진에서 읽은 글자
    """
    a = re.sub(r"\s", "", raw)
    where = [i for i, c in enumerate(tidied) if not c.isspace()]  # 빈칸을 뺀 글자들이 원래 있던 자리
    b = "".join(tidied[i] for i in where)
    found = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        now = ""
        if j2 > j1 or 0 < j1 < len(where):  # 글자가 빠지기만 했으면 그 자리의 낱말을 짚는다
            start, end = where[min(j1, len(where) - 1)], where[max(j1, j2 - 1) if j1 < len(where) else -1] + 1
            while start > 0 and not tidied[start - 1].isspace():
                start -= 1
            while end < len(tidied) and not tidied[end].isspace():
                end += 1
            now = tidied[start:end]
        found.append({"now": now, "was": a[i1:i2]})
    return found


def too_different(raw: str, tidied: str) -> bool:
    """다듬으랬더니 새로 썼는가."""
    a, b = re.sub(r"\s", "", raw), re.sub(r"\s", "", tidied)
    return SequenceMatcher(None, a, b, autojunk=False).ratio() < 0.85


def _letters(text: str) -> tuple[list[str], list[str]]:
    """빈칸이 아닌 글자들과, 글자마다 그 뒤의 빈칸("", " ", 줄바꿈 "\\n", 빈 줄 "\\n\\n")."""
    letters, gaps = [], []
    for m in re.finditer(r"(\S)(\s*)", text):
        letters.append(m[1])
        gaps.append("\n\n" if m[2].count("\n") > 1 else "\n" if "\n" in m[2] else " " if m[2] else "")
    return letters, gaps


def keep_letters(raw: str, joined: str) -> str:
    """joined(모델이 줄을 이은 글)의 띄어쓰기와 문단은 따르되, 글자는 raw 그대로 둔다.

    Claude가 사진과 맞춰 고친 글을 Gemma가 다시 '고치지' 못하게 한다. 바꾸거나 더한 글자는 raw대로 되돌리고,
    가운데에서 뺀 글자는 되살린다. 맨 앞과 맨 끝에서 뺀 것(쪽 번호, 머리글)만 빼 둔다. 문단은 줄바꿈 하나로 나눈다.
    """
    a, a_gaps = _letters(raw)
    b, b_gaps = _letters(joined)
    out = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            out += [a[i1 + k] + ("\n" if "\n" in b_gaps[j1 + k] else b_gaps[j1 + k]) for k in range(i2 - i1)]
        elif tag == "insert" or (tag == "delete" and (i1 == 0 or i2 == len(a))):
            continue
        else:  # raw의 글자로. 줄이 바뀐 자리는 빈 줄이었으면 문단을 나누고, 아니면 한 칸 띄운다
            out += [a[k] + ("\n" if a_gaps[k] == "\n\n" else " " if a_gaps[k] else "") for k in range(i1, i2)]
    return "\n".join(" ".join(line.split()) for line in "".join(out).split("\n") if line.strip())


# ================================================================ 편집자 에이전트가 쓴 리뷰
PARTICLES = {"을": "을를", "를": "을를", "은": "은는", "는": "은는", "이": "이가", "가": "이가", "과": "과와", "와": "과와"}


def fix_particles(text: str) -> str:
    """닫는 괄호 뒤의 조사를 앞 글자의 받침에 맞춘다. 「낙엽을 태우면서」을 → 「낙엽을 태우면서」를

    모델은 괄호 앞의 글자가 무엇인지 놓치고 조사를 자주 틀린다.
    """

    def fix(m: re.Match) -> str:
        """앞 글자에 받침이 있는지 보고 알맞은 조사로 바꾼다."""
        has_final = (ord(m[1]) - ord("가")) % 28 > 0
        return m[1] + m[2] + PARTICLES[m[3]][0 if has_final else 1]

    return re.sub(r"([가-힣])([」』”’》〉\"'])([을를은는이가과와])(?=[\s,.]|$)", fix, text)


# 요약을 저자가 말하듯 쓰지 않고 남의 말을 전하듯 쓴 문장. 지시문으로 일러도 작은 모델은 가끔 예전 버릇으로 돌아간다
RETOLD = re.compile(r"^(저자|작가|지은이)(는|가|에게|의 )|^나는 .*읽었다|[라다]고 (말|설명|주장|강조)한다\.?$")


def is_mine(heading: str) -> bool:
    """사용자의 생각을 모은 묶음인가."""
    return heading.strip() == config.MY_PART


def check_review(review: Review, excerpts: list[str], known: str) -> list[str]:
    """리뷰가 규칙을 지켰는지. 어긴 것을 모델에게 그대로 돌려줄 말로 적는다.

    excerpts: 책에서 고른 글들   known: 모델에게 준 글 전부(책 이름, 발췌, 내 생각)
    """
    problems: list[str] = []
    lines = [(s, is_mine(p.heading)) for p in review.parts for s in p.sentences]  # (문장, '내 생각' 묶음의 문장인가)
    told = sum(1 for _, mine in lines if not mine)
    if not config.MIN_SENTENCES <= told <= config.MAX_SENTENCES:
        problems.append(f"요약의 문장이 {told}개다. {config.MIN_SENTENCES}~{config.MAX_SENTENCES}개로 쓴다.")
    if not re.search(r"[가-힣]", review.title):
        problems.append("제목은 한국어로 쓴다.")
    for no, (s, mine) in enumerate(lines, 1):
        if not mine and RETOLD.search(s):
            problems.append(f"{no}번 문장은 '저자는 ~라고 말한다'나 '나는 ~을 읽었다'처럼 썼다. 저자가 직접 말하듯 내용만 쓴다.")
        if len(s) > config.MAX_KO:
            problems.append(f"{no}번 문장이 {len(s)}자다. {config.MAX_KO}자 안쪽으로 줄이거나 둘로 나눈다.")
        if not re.search(r"[가-힣]", s):
            problems.append(f"{no}번 문장은 한국어로 쓴다.")
        run = copied_run(s, excerpts)
        if run:
            problems.append(f"{no}번 문장이 책을 길게 그대로 옮겼다: “{run}”. 풀어 쓰거나, 꼭 필요한 한 문장만 따옴표로 묶는다.")
        missing = sorted(numbers(s) - numbers(known))
        if missing:
            problems.append(f"{no}번 문장의 숫자 {', '.join(missing)}은(는) 발췌와 생각에 없다.")
    return problems


def copied_run(sentence: str, excerpts: list[str]) -> str:
    """따옴표 밖에서 책과 똑같이 이어지는 부분이 너무 길면 그 부분을 돌려준다."""
    mine = re.sub(r"[\"“‘'「].*?[\"”’'」]", "|", sentence)
    mine = re.sub(r"\s", "", mine)
    book = "\n".join(re.sub(r"\s", "", e) for e in excerpts)
    for i in range(len(mine) - config.MAX_COPY + 1):
        if mine[i : i + config.MAX_COPY] in book:
            return mine[i : i + config.MAX_COPY]
    return ""


def numbers(text: str) -> set[str]:
    """글 속의 숫자들. 한 자리 숫자는 '하나'처럼 글로 쓰는 일이 많아 보지 않는다."""
    return {n for n in re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d{3})", "", text)) if len(n) > 1}
