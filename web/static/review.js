/* 2단계. 고른 문장(고르지 않았으면 찍은 글 전체)으로 한글 리뷰를 쓰고, 이어서 영문판까지 한 번에 만든다.
   한글을 고치고 싶으면 '한글 고치기'에서 고친 다음 영문판을 다시 만든다.

   topic.draft  : 한글 리뷰 { title, parts: [{ heading, sentences }], doubts: [의심스러운 문장 번호] }
   topic.review : 영문판까지 만든 리뷰 { title_ko, title_en, parts: [{ ko, en }], lines: [{ ko, en, words, part }] } */
"use strict";

// ================================================================ AI가 일하는 동안의 화면
const Making = {
  timer: null,
  open(title) {
    show("making");
    $("making-title").textContent = title;
    $("making-back").hidden = true;
    $("steps").replaceChildren();
    const began = Date.now();
    clearInterval(this.timer);
    $("making-time").textContent = "";
    this.timer = setInterval(() => ($("making-time").textContent = `${Math.round((Date.now() - began) / 1000)}초`), 1000);
    Anchor.mood("read");
  },
  step(text, kind = "") { $("steps").append(el("li", { textContent: text, className: kind })); },
  fail(message, back) {
    this.close();
    this.step(message, "warn");
    Anchor.mood("sorry");
    $("making-back").hidden = false;
    $("making-back").onclick = () => go(back);
  },
  close() { clearInterval(this.timer); },
};

/* 영작 기록. 문장마다 하나씩. state: todo 아직, red 틀림, green 맞음. text: 지금 칸에 쓴 글(맞았으면 맞힌 문장) */
const newWork = (review) => review.lines.map(() => ({ state: "todo", text: "", tries: [], peeked: false }));

// ================================================================ 한글 리뷰와 영문판
const Review = (() => {
  /* 이미 영작한 것이 있으면 지워도 되는지 묻는다 */
  const mayReset = () => !topic.work?.some((w) => w.state !== "todo") || confirm("리뷰를 새로 만들면 지금까지 쓴 영작과 기록이 사라집니다. 계속할까요?");

  async function make() {
    if (!mayReset()) return;
    const mine = topic, from = topic.stage;
    Making.open("리뷰와 영문판을 만들고 있어요");
    caption("Our editor is reading your pages.");
    let found = null;
    try {
      await readEvents("/api/review", { name: mine.name, by: mine.by, excerpts: Collect.excerpts(mine) }, (ev) => {
        if (topic !== mine) return;
        if (ev.type === "step") Making.step(ev.text);
        if (ev.type === "error") throw new Error(ev.message);
        if (ev.type === "review") found = ev;
      });
      if (!found) throw new Error("리뷰를 받지 못했습니다. 다시 시도해 주세요.");
    } catch (err) {
      if (topic === mine) Making.fail(err.message, from);
      return;
    }
    Object.assign(mine, { draft: { ...found.review, doubts: found.doubts }, review: null, work: null });
    save(mine);
    await english(mine);
  }

  /* 한글 리뷰의 문장들. 빈 문장과 빈 묶음은 뺀다. */
  const cleanParts = (draft) => draft.parts.map((p) => ({ heading: p.heading.trim(), sentences: p.sentences.map((s) => s.trim()).filter(Boolean) })).filter((p) => p.sentences.length);

  /* 한글 리뷰를 영어로 옮겨 영문판을 만들고 리뷰 화면으로 간다. 실패하면 '한글 고치기'로 보내 다시 누를 수 있게 한다. */
  async function english(mine) {
    if (topic === mine) { Making.step("영문판을 만들고 있어요."); caption("Now the English version."); }
    const parts = cleanParts(mine.draft);
    try {
      const title = mine.draft.title.trim() || mine.name;
      const en = await ask("/api/translate", { name: mine.name, by: mine.by, excerpts: Collect.excerpts(mine), review: { title, parts } });
      const ko = parts.flatMap((p, part) => p.sentences.map((s) => ({ ko: s, part })));
      mine.review = {
        title_ko: title,
        title_en: en.title,
        parts: parts.map((p, i) => ({ ko: p.heading, en: en.headings[i] })),
        lines: ko.map((line, i) => ({ ...line, ...en.sentences[i] })),
      };
      // 새 글이므로 영작과 기록을 처음부터 한다
      Object.assign(mine, { work: newWork(mine.review), at: 0, practice: false, view: "ko", clock: { ms: 0 }, streak: 0, records: [] });
      if (topic === mine) { Making.close(); go("read"); } else save(mine);
    } catch (err) {
      if (topic === mine) Making.fail(err.message, "draft");
    }
  }

  // ---------------------------------------------------------------- 한글 고치기
  let before = ""; // 고치기 전의 한글 리뷰. '고치지 않고 돌아가기'를 누르면 되돌린다

  function open() {
    before = JSON.stringify(topic.draft);
    $("draft-back").hidden = !topic.review;
    caption("Does this sound like you?");
    draw();
  }

  function draw() {
    const { draft } = topic;
    $("draft-title").value = draft.title;
    let no = 0;
    $("draft-parts").replaceChildren(...draft.parts.map((part) => {
      const box = el("section", { className: "draft-part" });
      if (draft.parts.length > 1) {
        const heading = el("input", { className: "heading", value: part.heading, maxLength: 60, ariaLabel: "작은 제목" });
        heading.oninput = () => { part.heading = heading.value; save(); };
        box.append(heading);
      }
      part.sentences.forEach((text, i) => {
        no++;
        const doubtful = draft.doubts.includes(no);
        const area = el("textarea", { value: text, rows: 1, maxLength: 300, ariaLabel: `${no}번 문장` });
        area.oninput = () => { part.sentences[i] = area.value; fit(area); save(); };
        const row = el("div", { className: doubtful ? "draft-line doubt" : "draft-line" }, area,
          button("link", "빼기", () => { part.sentences.splice(i, 1); settle(); }));
        if (doubtful) row.append(el("p", { className: "note warn", textContent: "책과 내 생각에 없는 말일 수 있어요. 확인해 주세요." }));
        box.append(row);
        requestAnimationFrame(() => fit(area));
      });
      box.append(button("link add", "문장 더하기", () => { part.sentences.push(""); settle(); [...box.querySelectorAll("textarea")].pop()?.focus(); }));
      return box;
    }));
  }

  /* 문장을 빼거나 더한 뒤 다시 그린다. 번호가 달라졌으므로 의심 표시는 지운다. */
  function settle() {
    topic.draft.doubts = [];
    save();
    draw();
  }

  $("draft-title").oninput = () => { topic.draft.title = $("draft-title").value; save(); };

  async function translate() {
    if (!cleanParts(topic.draft).length) return alert("문장을 하나 이상 남겨 주세요.");
    if (!mayReset()) return;
    Making.open("영문판을 다시 만들고 있어요");
    await english(topic);
  }

  $("make").onclick = $("rewrite").onclick = make;
  $("translate").onclick = translate;
  $("draft-back").onclick = () => {
    if (before) topic.draft = JSON.parse(before);
    go("read");
  };
  return { open };
})();
