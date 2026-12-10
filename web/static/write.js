/* 리뷰 화면. 한글판과 영문판을 읽고, 한글판에서 영작을 연습한다.

   영작: '영작 연습'을 누르면 한글 문장마다 아래에 칸이 열린다. 영어로 쓰고 Enter를 누르면 채점한다.
         맞으면 초록이 되고 아나운서가 그 문장을 읽어 준다(보상). 아나운서는 맞힌 문장만 읽는다.
         틀리면 소리 없이 틀린 낱말만 빨갛게 짚는다. 고친 문장과 해설은 눌러야 보인다. 먼저 스스로 생각해 보라는 뜻이다.
   기록: 연습하는 동안 시계가 돈다(채점을 기다리는 동안은 멈춘다). 다 맞히면 걸린 시간과 별이 기록에 남는다.

   topic.practice 연습 중인지   topic.view 'ko' 한글판, 'en' 영문판   topic.at 지금 쓰는 문장
   topic.streak 한 번에 맞힌 문장이 몇 개 이어졌는지   topic.clock { ms } 지금까지 연습한 시간
   topic.records [{ date, seconds, stars, wrongs, peeks, best }] 다 맞힐 때마다 하나씩 */
"use strict";

// ================================================================ 아나운서의 원고 칸
/* idle 쉬는 중(안내 글이 보인다), read 아나운서가 읽는 중 */
function setPrompter(state, message) {
  $("prompter").dataset.state = state;
  $("reading").hidden = state !== "read";
  $("cue").hidden = state === "read";
  $("prompter-label").textContent = state === "read" ? "방송 중" : "아나운서의 원고";
  if (message !== undefined) $("cue").textContent = message;
}

/* 아나운서가 읽는다. 읽는 낱말이 밝아진다. */
let airing = 0; // 새로 읽을 때마다 하나씩 올린다. 앞의 읽기가 끝났을 때 원고 칸을 엉뚱하게 닫지 않게 한다
async function broadcast(text, { rate = 0.92 } = {}) {
  const mine = ++airing;
  setPrompter("read");
  const spans = text.split(/\s+/).filter(Boolean).map((word) => el("span", { textContent: word }));
  $("reading").replaceChildren(...spans.flatMap((s) => [s, " "]));
  $("reading").scrollTop = 0;
  await Anchor.say(text, {
    rate,
    onWord: (i) => {
      spans.forEach((s, n) => { s.classList.toggle("read", n < i); s.classList.toggle("word", n === i); });
      spans[i]?.scrollIntoView({ block: "nearest" });
    },
  });
  if (mine === airing) setPrompter("idle");
}

const caption = (text) => ($("caption").textContent = text);

/* 1분 5초 → '1:05' */
const clockText = (ms) => { const s = Math.floor(ms / 1000); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
const bestTime = (t) => { const all = (t.records || []).map((r) => r.seconds); return all.length ? Math.min(...all) : 0; }; // 기록이 없으면 0
const stars = (n) => "★".repeat(n) + "☆".repeat(3 - n);

/* 대소문자와 문장부호를 빼고 같은 문장인지 */
const plain = (t) => (t.toLowerCase().replace(/[’'`]/g, "").match(/[a-z0-9%$]+/g) || []).join(" ");
const sameSentence = (a, b) => plain(a) !== "" && plain(a) === plain(b);

// ================================================================ 연습 시계
const Clock = (() => {
  let since = 0, owner = null, holds = 0, tick = null;

  const ms = (t = topic) => (t?.clock?.ms || 0) + (since && owner === t ? Date.now() - since : 0);
  const want = () => Boolean(topic?.practice && topic.stage === "read" && !Practice.allGreen() && !holds && document.visibilityState === "visible");

  /* 돌아야 하면 돌리고, 멈춰야 하면 멈춘다 */
  function sync() {
    if (want() && !since) {
      since = Date.now();
      owner = topic;
      tick = setInterval(draw, 250);
    } else if (!want() && since) {
      stop();
    }
    draw();
  }

  /* 멈추고, 흐른 시간을 토픽에 더해 둔다 */
  function stop() {
    if (since && owner) {
      owner.clock = { ms: ms(owner) };
      save(owner);
    }
    since = 0;
    owner = null;
    clearInterval(tick);
  }

  function draw() {
    if (!topic) return;
    $("clock").textContent = clockText(ms());
    const best = bestTime(topic);
    $("best").textContent = best ? ` (최고 ${clockText(best * 1000)})` : "";
  }

  document.addEventListener("visibilitychange", () => sync()); // 다른 창을 보는 동안은 멈춘다

  return {
    sync, stop, draw,
    hold: () => { holds++; sync(); }, // 채점을 기다리는 동안 멈춘다
    release: () => { holds = Math.max(0, holds - 1); sync(); },
    leave: () => { holds = 0; stop(); },
  };
})();

// ================================================================ 리뷰와 영작
const Practice = (() => {
  let turn = 0; // 화면을 떠날 때마다 하나씩 올린다. 늦게 온 채점 결과가 다른 화면에 나타나지 않게 한다
  const pending = new Set(); // 채점 중인 문장 번호
  const notes = new Map(); // 문장 번호 → 채점 대신 돌아온 안내(예: '한글이 섞여 있어요')
  let finished = null; // 방금 다 맞힌 토픽. 발행 화면에서 축하할 때 쓴다

  const greens = () => topic.work.filter((w) => w.state === "green").length;
  const wrongs = () => topic.work.reduce((n, w) => n + w.tries.length, 0);
  const allGreen = () => Boolean(topic?.work?.length) && topic.work.every((w) => w.state === "green");
  const once = (w) => w.state === "green" && !w.tries.length && !w.peeked; // 보지 않고 한 번에 맞혔는지

  function open() {
    topic.view ||= "ko";
    if (topic.practice && allGreen()) topic.practice = false;
    draw();
    $("made-from").replaceChildren(...Collect.excerpts(topic).flatMap((e) => [
      el("blockquote", { textContent: e.text }), e.thought ? el("p", { className: "note", textContent: `내 생각: ${e.thought}` }) : null].filter(Boolean)));
    if (topic.origin) $("made-from").append(el("p", { className: "note", textContent: topic.origin }));
    caption(topic.review.title_en);
    greet();
    Clock.sync();
    if (topic.practice) focusNext((topic.at ?? 0) - 1);
  }

  /* 오른쪽 아래의 안내 */
  function greet() {
    if (allGreen()) {
      setPrompter("idle", "모두 맞혔어요. 초록 문장을 누르면 다시 들을 수 있어요.");
      return $("coach").replaceChildren();
    }
    if (!topic.practice) {
      setPrompter("idle", "‘영작 연습’을 누르고 맞히면 아나운서가 읽어 드려요.");
      return $("coach").replaceChildren();
    }
    setPrompter("idle", "맞힌 문장만 읽어 드립니다.");
    $("coach").replaceChildren(el("div", { className: "hint" }, el("b", { textContent: "영작 연습" }),
      el("p", { textContent: "한글 문장 아래 칸에 영어로 쓰고 Enter를 누르세요. 맞히면 아나운서가 그 문장을 읽어 드립니다." }),
      el("p", { className: "note", textContent: "한 번에 맞히면 연속 기록이 오르고, 다 맞히면 걸린 시간과 별이 남아요. 채점을 기다리는 동안은 시계가 멈춥니다." })));
  }

  // ---------------------------------------------------------------- 그리기
  function draw() {
    const practicing = Boolean(topic.practice), view = practicing ? "ko" : topic.view;
    $("tab-ko").ariaSelected = String(view === "ko");
    $("tab-en").ariaSelected = String(view === "en");
    $("tab-en").disabled = practicing;
    $("tab-note").textContent = practicing ? "연습하는 동안은 영문판을 가려 둡니다." : "";
    $("read").classList.toggle("practicing", practicing);
    const { parts, lines } = topic.review;
    $("read-lines").replaceChildren(...lines.flatMap((line, i) => {
      // 묶음이 바뀌는 곳에 작은 제목을 단다. 제목 없는 묶음(요약 뒤에 '내 생각'만 따로 있을 때의 요약)은 건너뛴다
      const first = parts.length > 1 && (i === 0 || lines[i - 1].part !== line.part) && parts[line.part][view];
      const row = view === "en" ? el("li", {}, el("p", { className: "en-text", lang: "en", textContent: line.en })) : koRow(i);
      return first ? [el("li", { className: "part", textContent: parts[line.part][view] }), row] : [row];
    }));
    drawFoot();
    drawBoard();
  }

  function drawFoot() {
    const done = allGreen(), started = topic.work.some((w) => w.state !== "todo" || w.text);
    $("practice").hidden = done;
    $("practice").textContent = topic.practice ? "연습 멈추기" : started ? "영작 이어 하기" : "영작 연습";
    $("practice").className = topic.practice ? "plain-button" : "main-button";
    $("to-done").hidden = $("retry-read").hidden = !done;
    $("edit-ko").hidden = Boolean(topic.practice || topic.sample);
    const count = topic.work.filter((w) => w.tries.length).length;
    $("share-now").hidden = !count;
    $("share-now").textContent = `첨삭본 보내기 (${count}문장)`;
  }

  function drawBoard() {
    if (!topic?.work) return;
    $("greens").textContent = `${greens()}/${topic.work.length}`;
    $("wrongs").textContent = wrongs();
    $("streak").textContent = topic.streak || 0;
    Clock.draw();
  }

  /* 한글판의 문장 하나. 맞힌 문장은 내 영어가, 연습 중이면 쓰는 칸이 아래에 붙는다. */
  function koRow(i) {
    const w = topic.work[i], line = topic.review.lines[i];
    const li = el("li", { className: `${w.state}${topic.practice && i === topic.at ? " now" : ""}` }, el("p", { className: "ko", textContent: line.ko }));
    li.dataset.i = i;
    if (w.state === "green") li.append(...greenParts(line, w));
    else if (topic.practice) li.append(...answerParts(i));
    else if (topic.draft?.doubts?.includes(i + 1)) li.append(el("p", { className: "note warn", textContent: "책과 내 생각에 없는 말일 수 있어요. ‘한글 고치기’에서 확인해 주세요." }));
    return li;
  }

  /* 한 문장만 다시 그린다. 다른 칸에 쓰던 글과 커서는 그대로 둔다. */
  function redraw(i) {
    $("read-lines").querySelector(`li[data-i="${i}"]`)?.replaceWith(koRow(i));
  }

  function greenParts(line, w) {
    const badge = once(w) ? "한 번에" : w.peeked ? "보고 씀" : `${w.tries.length}번 고쳐서`;
    const mine = el("button", { type: "button", className: "mine", lang: "en", title: "눌러서 다시 듣기", textContent: w.text, onclick: () => broadcast(w.text) });
    const parts = [el("p", {}, mine, " ", el("b", { className: once(w) ? "got first" : "got", textContent: badge }))];
    if (!sameSentence(w.text, line.en)) parts.push(el("p", { className: "original" }, "영문판: ", el("span", { lang: "en", textContent: line.en })));
    return parts;
  }

  /* 쓰는 칸, 도움 단추, 채점 결과 */
  function answerParts(i) {
    const w = topic.work[i], busy = pending.has(i);
    const area = el("textarea", {
      rows: 1, maxLength: 500, value: w.text, lang: "en", spellcheck: false, autocomplete: "off", autocapitalize: "sentences",
      placeholder: busy ? "확인하는 중…" : "영어로 쓰고 Enter", ariaLabel: `${i + 1}번 문장을 영어로`, readOnly: busy,
    });
    area.oninput = () => { w.text = area.value; fit(area); save(); };
    area.onfocus = () => setNow(i);
    area.onkeydown = (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); check(i); } };
    requestAnimationFrame(() => fit(area));
    const ok = button("small-button", busy ? "확인하는 중…" : "확인", () => check(i));
    ok.disabled = busy;

    const aside = el("div", { className: "aside" }); // 단어 힌트, 영문 보기
    const helps = el("div", { className: "row-helps" });
    for (const t of examples(i)) helps.append(button("link", t.ok ? "맞는 예시 답" : "틀린 예시 답", () => typeIn(area, t.text)));
    helps.append(button("link", "단어 힌트", () => showWords(i, aside, area)), button("link", "영문 보기", () => peek(i, aside, area)));

    const result = el("div", { className: "result-box" });
    const last = w.tries.at(-1);
    if (notes.has(i)) result.append(el("p", { className: "note warn", textContent: notes.get(i) }));
    else if (w.state === "red" && last) drawWrong(result, last);
    return [el("div", { className: "answer" }, area, ok), helps, aside, result];
  }

  /* 지금 쓰는 문장을 표시한다(형광펜, 도움 단추) */
  function setNow(i) {
    topic.at = i;
    for (const li of $("read-lines").querySelectorAll("li[data-i]")) li.classList.toggle("now", Number(li.dataset.i) === i);
  }

  function focus(i) {
    setNow(i);
    const li = $("read-lines").querySelector(`li[data-i="${i}"]`);
    li?.querySelector("textarea")?.focus({ preventScroll: true });
    li?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  /* after 다음의 아직 맞히지 않은 문장으로 간다. 끝까지 가면 처음부터 찾는다. */
  function focusNext(after = -1) {
    const n = topic.work.length;
    for (let k = 1; k <= n; k++) {
      const i = (((after + k) % n) + n) % n;
      if (topic.work[i].state !== "green") return focus(i);
    }
  }

  // ---------------------------------------------------------------- 도움
  /* 체험하기: 눌러서 넣을 수 있는 예시 답. 아직 안 쓴 것 가운데 틀린 것 하나, 맞는 것 하나. */
  function examples(i) {
    const used = topic.work[i].tries.map((t) => t.text);
    const left = (topic.tries?.[i] || []).filter((t) => !used.includes(t.text));
    return [left.find((t) => !t.ok), left.find((t) => t.ok)].filter(Boolean);
  }

  let typing = null;
  function typeIn(area, text) {
    clearInterval(typing);
    const i = Number(area.closest("li").dataset.i);
    let n = 0;
    typing = setInterval(() => {
      if (!area.isConnected || area.readOnly) return clearInterval(typing);
      area.value = text.slice(0, ++n);
      topic.work[i].text = area.value;
      fit(area);
      if (n >= text.length) { clearInterval(typing); area.focus({ preventScroll: true }); }
    }, 25);
  }

  function showWords(i, aside, area) {
    aside.replaceChildren(el("p", { className: "words" }, el("b", { textContent: "단어 힌트" }),
      ...topic.review.lines[i].words.map((w) => el("span", {}, `${w.ko} `, el("em", { lang: "en", textContent: w.en })))));
    area.focus({ preventScroll: true });
  }

  /* 모르겠을 때: 영문판의 그 문장을 보고 쓴다. 소리는 내지 않고, '보고 씀'으로 남는다. */
  function peek(i, aside, area) {
    topic.work[i].peeked = true;
    save();
    aside.replaceChildren(el("p", { className: "peek" }, el("b", { textContent: "영문판" }), " ", el("span", { lang: "en", textContent: topic.review.lines[i].en })));
    area.focus({ preventScroll: true });
  }

  // ---------------------------------------------------------------- 채점
  async function check(i) {
    const mine = topic, myTurn = turn, w = topic.work[i], line = topic.review.lines[i];
    if (pending.has(i) || w.state === "green") return;
    clearInterval(typing);
    const text = w.text.trim().replace(/\s+/g, " ");
    notes.delete(i);
    if (!text) { notes.set(i, "영어로 문장을 써 주세요."); redraw(i); return focus(i); }
    pending.add(i);
    redraw(i);
    Clock.hold();
    Anchor.mood("read");
    let answer;
    try {
      answer = await ask("/api/grade", { text, ko: line.ko, en: line.en, ...(mine.sample ? { sample: mine.sample, index: i } : {}) });
    } catch (err) {
      answer = { result: "invalid", message: err.message };
    }
    pending.delete(i);
    if (mine !== topic || myTurn !== turn) return; // 채점하는 사이에 다른 화면으로 갔다
    Clock.release();
    if (answer.result === "correct") return right(i, text);
    if (answer.result === "wrong") return wrong(i, text, answer);
    Anchor.mood("idle");
    notes.set(i, answer.message);
    redraw(i);
    focus(i);
  }

  const tidy = (t) => t.charAt(0).toUpperCase() + t.slice(1) + (/[.!?]["”’]?$/.test(t) ? "" : ".");

  /* 맞았다: 초록으로 바꾸고, 축하하고, 아나운서가 읽는다 */
  async function right(i, text) {
    const myTurn = turn, w = topic.work[i], line = topic.review.lines[i];
    const first = !w.tries.length && !w.peeked;
    Object.assign(w, { state: "green", text: tidy(text) });
    topic.streak = first ? (topic.streak || 0) + 1 : 0;
    save();
    Clock.sync(); // 마지막 문장이면 시계가 멈춘다
    redraw(i);
    drawFoot();
    drawBoard();
    Anchor.mood("happy");
    cheer(first, sameSentence(text, line.en));
    const done = allGreen();
    if (!done && topic.practice) focusNext(i);
    await broadcast(w.text); // 보상: 맞힌 문장을 아나운서가 읽어 준다
    if (done && myTurn === turn && topic.stage === "read") finish();
  }

  function cheer(first, exact) {
    const streak = topic.streak || 0;
    const box = el("div", { className: "hint good" }, el("b", { textContent: first ? "한 번에 맞혔어요" : "맞혔어요" }));
    if (exact) box.append(el("p", { textContent: "영문판과 똑같이 썼어요." }));
    if (streak >= 2) box.append(el("p", { className: "streak", textContent: `연속 ${streak}문장을 한 번에 맞혔어요!` }));
    box.append(el("p", { className: "note", textContent: "아나운서가 내 문장을 읽어 드립니다." }));
    $("coach").replaceChildren(box);
  }

  /* 틀렸다: 소리 없이 빨간 곳만 짚는다 */
  function wrong(i, text, answer) {
    const w = topic.work[i];
    const attempt = { text, fixed: answer.fixed, marks: answer.marks, at: today() };
    w.tries.push(attempt);
    Object.assign(w, { state: "red", text });
    topic.streak = 0;
    save();
    Anchor.mood("sorry");
    redraw(i);
    focus(i);
    drawFoot();
    drawBoard();
    explain(attempt); // 고쳐 쓰는 동안 해설을 미리 받아 둔다
    $("coach").replaceChildren(el("div", { className: "hint" }, el("b", { textContent: "다시 써 보세요" }),
      el("p", { textContent: "빨간 곳을 고쳐 쓰고 다시 Enter를 누르세요. 맞히면 아나운서가 읽어 드립니다." })));
  }

  /* [글, 표시] 조각들을 색칠한 요소로 바꾼다 */
  const paint = (marks) => marks.flatMap(([chunk, mark]) => [
    mark === "gap" ? el("mark", { className: "gap", textContent: "∧", title: "여기에 낱말이 빠졌어요" }) : mark ? el("mark", { className: mark, textContent: chunk }) : chunk, " "]);

  /* 빨간 첨삭. 고친 문장과 해설은 눌러야 보인다. */
  function drawWrong(box, attempt) {
    const mine = el("p", { className: "marked", lang: "en" }, ...paint(attempt.marks.mine));
    const fixed = el("p", { className: "marked", lang: "en", hidden: true }, ...paint(attempt.marks.fixed));
    const lesson = el("div", { className: "lesson", hidden: true });
    const row = el("div", { className: "row" },
      button("small-button", "고친 문장 보기", (e) => { fixed.hidden = false; e.target.remove(); }),
      button("small-button", "해설 보기", (e) => { lesson.hidden = false; e.target.remove(); drawLesson(lesson, attempt); }));
    box.replaceChildren(mine, fixed, row, lesson);
  }

  /* 해설을 받아 온다. 같은 것을 두 번 묻지 않게 약속(Promise)을 담아 둔다. */
  const asked = new WeakMap();
  function explain(attempt, by = "gemma") {
    if (by === "gemma" && attempt.explain) return Promise.resolve(attempt.explain);
    if (by === "gemma" && asked.has(attempt)) return asked.get(attempt);
    const mine = topic, i = mine.work.findIndex((w) => w.tries.includes(attempt));
    const body = { ko: mine.review.lines[i].ko, text: attempt.text, fixed: attempt.fixed, by, ...(mine.sample ? { sample: mine.sample, index: i } : {}) };
    const job = ask("/api/explain", body).then((answer) => {
      attempt.explain = answer;
      addCost(answer.cost);
      if (topic === mine) save();
      return answer;
    });
    asked.set(attempt, job);
    job.catch(() => asked.delete(attempt)); // 실패했으면 다음에 다시 묻는다
    return job;
  }

  async function drawLesson(node, attempt, by) {
    node.replaceChildren(el("p", { className: "busy", textContent: by === "claude" ? "Claude에게 물어보고 있어요." : "해설을 쓰고 있어요." }));
    let a;
    try {
      a = await explain(attempt, by);
    } catch (err) {
      return node.replaceChildren(el("p", { textContent: err.message }));
    }
    node.replaceChildren(...a.points.map((p) => el("p", {},
      p.wrong && p.wrong !== p.right ? el("span", { className: "change", lang: "en" }, el("s", { textContent: p.wrong }), " → ", el("b", { textContent: p.right })) : null, p.why)));
    if (a.card) node.append(el("details", { className: "card" }, el("summary", { textContent: `문법 카드: ${a.card.title}` }), el("p", { textContent: a.card.text })));
    if (a.by === "claude") node.append(el("small", { textContent: "Claude가 설명했습니다." }));
    else if (status.claude) node.append(button("link", "미심쩍으면 Claude에게 한 번 더 묻기 (약 2센트)", () => drawLesson(node, attempt, "claude")));
  }

  // ---------------------------------------------------------------- 다 맞혔을 때
  /* 걸린 시간과 별을 기록에 남기고 발행 화면으로 간다 */
  function finish() {
    Clock.stop();
    const t = topic, n = t.work.length, firsts = t.work.filter(once).length;
    const before = bestTime(t);
    const run = {
      date: today(),
      seconds: Math.max(1, Math.round((t.clock?.ms || 0) / 1000)),
      stars: firsts === n ? 3 : firsts >= n / 2 ? 2 : 1, // 보지 않고 한 번에 맞힌 문장이 모두면 셋, 절반이 넘으면 둘
      wrongs: wrongs(),
      peeks: t.work.filter((w) => w.peeked).length,
    };
    run.best = !before || run.seconds < before;
    t.records = [...(t.records || []), run];
    t.practice = false;
    finished = t;
    save();
    go("done");
  }

  /* 방금 다 맞힌 것인지. 한 번 묻고 나면 지운다. */
  const justFinished = (t) => { const yes = finished === t; finished = null; return yes; };

  /* 같은 글을 처음부터 다시 써서 기록을 깬다 */
  function retry() {
    if (!confirm("내가 쓴 영어를 지우고 처음부터 다시 쓸까요? 지금까지의 기록은 남습니다.")) return;
    Object.assign(topic, { work: newWork(topic.review), at: 0, practice: true, view: "ko", clock: { ms: 0 }, streak: 0 });
    save();
    go("read");
  }

  // ---------------------------------------------------------------- 단추
  $("tab-ko").onclick = () => { topic.view = "ko"; save(); draw(); };
  $("tab-en").onclick = () => { if (topic.practice) return; topic.view = "en"; save(); draw(); };
  $("practice").onclick = () => {
    topic.practice = !topic.practice;
    if (topic.practice) topic.view = "ko";
    save();
    draw();
    greet();
    Clock.sync();
    if (topic.practice) focusNext((topic.at ?? 0) - 1);
  };
  $("edit-ko").onclick = () => go("draft");
  addEventListener("resize", () => $("read-lines").querySelectorAll("textarea").forEach(fit)); // 폭이 바뀌면 칸 높이도 다시 맞춘다
  $("share-now").onclick = () => Share.open();
  $("to-done").onclick = () => go("done");
  $("retry-read").onclick = $("retry").onclick = retry;

  return {
    open, drawBoard, wrongs, allGreen, justFinished,
    leave: () => { turn++; pending.clear(); notes.clear(); clearInterval(typing); Clock.leave(); },
  };
})();
