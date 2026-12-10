/* '스냅라이팅'의 화면을 시작하고, 단계를 옮기고, 토픽을 저장한다.

   처음 화면(home) → 사진 모으기(collect) → 리뷰와 영작(read) → 발행(done)
   리뷰 화면에서 '한글 고치기'(draft)로 가서 한글을 고치고 영문판을 다시 만들 수 있다.
   단계마다 하는 일은 collect.js, review.js, write.js, publish.js에 있다. */
"use strict";

let status = { ready: false, reason: "" };
let topic = null; // 지금 열어 둔 토픽. 체험하기라면 topic.sample에 그 이름이 있고, 저장하지 않는다.

const STAGES = { collect: "사진 모으기", read: "리뷰와 영작", done: "발행" }; // 머리의 단계 단추
const SCREENS = ["home", "making", "collect", "draft", "read", "done"];

// ================================================================ 화면 옮기기
function show(name) {
  for (const id of SCREENS) $(id).hidden = id !== name;
  if (name !== "collect") { $("viewer").hidden = true; $("studio").hidden = false; } // 사진은 모으기 단계에서만 펼친다
  $("board").hidden = !topic?.work || (name !== "read" && name !== "done");
  $("paper").scrollTop = 0;
  drawStages(name);
  if (!topic) return;
  for (const node of document.querySelectorAll(".t-name")) node.textContent = topic.name;
  for (const node of document.querySelectorAll(".t-by")) node.textContent = topic.by;
  for (const node of document.querySelectorAll(".t-ko")) node.textContent = topic.review?.title_ko || "";
  for (const node of document.querySelectorAll(".t-en")) node.textContent = topic.review?.title_en || "";
}

/* 여기까지 왔으므로 갈 수 있는 화면들 */
function reached() {
  if (!topic) return [];
  const can = { collect: !topic.sample, draft: Boolean(topic.draft), read: Boolean(topic.review), done: Boolean(topic.review) && Practice.allGreen() };
  return Object.keys(can).filter((s) => can[s]);
}

function drawStages(now) {
  const open = reached(), here = now === "draft" ? "read" : now; // 한글 고치기는 리뷰 단계 안에 있다
  $("stages").hidden = !topic;
  $("stages").replaceChildren(...Object.entries(STAGES).map(([id, label]) => {
    const target = id === "read" && !open.includes("read") ? "draft" : id; // 영문판을 아직 못 만들었으면 한글 고치기로
    const b = button(id === here ? "now" : "", label, () => go(target));
    b.disabled = id === here || now === "making" || !open.includes(target);
    if (id === here) b.ariaCurrent = "step";
    return b;
  }));
}

function go(stage) {
  Practice.leave();
  Anchor.stop();
  Anchor.mood("idle");
  setPrompter("idle", "");
  $("coach").replaceChildren();
  topic.stage = stage;
  save();
  show(stage);
  if (stage === "read" || stage === "done") Practice.drawBoard();
  ({ collect: Collect.open, draft: Review.open, read: Practice.open, done: Publish.open })[stage]();
}

// ================================================================ 저장
let saveTimer = null;

/* 조금 기다렸다가 저장한다. 글자를 칠 때마다 저장하지 않기 위해서다. */
function save(which = topic) {
  if (!which || which.sample) return;
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => flush(which), 400);
}

async function flush(which, options) {
  clearTimeout(saveTimer);
  saveTimer = null;
  const clean = { ...which, pages: which.pages.filter((p) => !p.busy && !p.error) };
  await api("PUT", `/api/topics/${which.id}`, clean, options).catch((err) => console.warn("저장하지 못함:", err.message));
}

addEventListener("pagehide", () => { if (saveTimer && topic && !topic.sample) flush(topic, { keepalive: true }); });

// ================================================================ 처음 화면
async function home() {
  Practice.leave(); // 시계를 멈추고 흐른 시간을 토픽에 더한 다음 저장한다
  if (saveTimer && topic) await flush(topic);
  Making.close();
  topic = null;
  Anchor.stop();
  Anchor.mood("idle");
  show("home");
  setPrompter("idle", "영작한 문장을 맞히면 아나운서가 읽어 드려요.");
  $("coach").replaceChildren();
  caption("Snap a page. Get a review. Write it in English.");
  const list = await api("GET", "/api/topics").then((r) => r.json()).catch(() => []);
  if (topic) return; // 목록을 받는 사이에 다른 것을 열었다
  $("topics-box").hidden = !list.length;
  $("topics").replaceChildren(...list.map((t) => row(t.name, [t.by, progress(t)].filter(Boolean).join(" · "), () => openTopic(t), async () => {
    if (!confirm(`‘${t.name}’ 토픽을 지울까요? 되돌릴 수 없습니다.`)) return;
    await api("DELETE", `/api/topics/${t.id}`).catch((err) => alert(err.message));
    home();
  })));
}

function progress(t) {
  const best = bestTime(t) ? ` · 최고 ${clockText(bestTime(t) * 1000)}` : "";
  if (t.posted) return `블로그에 올림${best}`;
  if (t.drive?.post && !t.work) return `드라이브에서 정리 · 블로거에 ${t.drive.post.status === "DRAFT" ? "임시글" : "올림"}`;
  if (t.work) return `영작 ${t.work.filter((w) => w.state === "green").length}/${t.work.length}${best}`;
  return t.draft ? "한글 고치는 중" : `${t.pages.length}쪽 모음`;
}

function row(title, detail, onopen, onremove) {
  const open = button("sample", "", onopen);
  open.append(el("strong", { textContent: title }), el("span", { textContent: detail }));
  return el("div", { className: "topic-row" }, open, onremove ? button("link", "지우기", onremove) : null);
}

function openTopic(t) {
  if (t.stage === "write") Object.assign(t, { stage: "read", practice: true }); // 예전 판에서 영작하던 토픽
  topic = t;
  $("made").open = false;
  if (status.ready) api("POST", "/api/warm").catch(() => {}); // AI를 미리 띄워 둔다
  go(reached().includes(t.stage) ? t.stage : reached().at(-1));
}

async function openSample(id) {
  const s = await api("GET", `/api/samples/${id}`).then((r) => r.json());
  openTopic({ ...s, sample: id, stage: "read", work: newWork(s.review), at: 0 });
}

$("new").onsubmit = async (e) => {
  e.preventDefault();
  try {
    const made = await ask("/api/topics", { name: $("new-name").value.trim(), by: $("new-by").value.trim() });
    $("new").reset();
    openTopic(made);
  } catch (err) {
    alert(err.message);
  }
};

// ---------------------------------------------------------------- Claude에게 물었을 때 든 요금
let spent = 0;
function addCost(usd) {
  spent += usd || 0;
  $("cost").hidden = !spent;
  $("cost").textContent = `Claude 요금 약 ${(spent * 100).toFixed(1)}센트`;
}

// ================================================================ 시작
async function start() {
  Anchor.mount($("anchor"));
  Anchor.loadVoices($("voice"));
  $("go-home").onclick = home;
  const [info, samples] = await Promise.all(["/api/status", "/api/samples"].map((u) => api("GET", u).then((r) => r.json())));
  status = info;
  Blogger.init(status.google_client_id);
  $("reason").hidden = status.ready;
  $("reason").textContent = status.reason;
  $("new-box").hidden = status.public;
  $("samples").replaceChildren(...samples.map((s) => row(s.name, `${s.by} · ${s.count}문장`, () => openSample(s.id))));
  home();
}

start();
