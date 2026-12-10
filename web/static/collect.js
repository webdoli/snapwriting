/* 1단계. 사진을 올려 글자를 읽는다. 마음에 든 문장을 고르고 내 생각을 적을 수 있다(안 해도 된다).

   토픽의 pages에 쌓인다.  { id, no(쪽), text, sentences: [{ t, on }], changes: [{ now, was, by }], thought, note }
   changes: AI가 고친 낱말(by가 "claude"면 Claude가 사진과 맞춰 고친 것)   note: Claude 교정을 하지 못한 까닭 */
"use strict";

const Collect = (() => {
  const photos = new Map(); // 쪽 id → 사진을 그린 캔버스. 사진은 저장하지 않으므로 새로고침하면 사라진다
  let shown = ""; // 오른쪽에 펼쳐 둔 사진의 쪽 id
  let editing = ""; // 글을 고치고 있는 쪽 id
  let queue = Promise.resolve(); // 사진은 한 장씩 차례로 읽는다

  // ---------------------------------------------------------------- 사진 올리기
  function addFiles(files) {
    const mine = topic;
    for (const file of files) {
      if (!/^image\//.test(file.type) && !/\.(jpe?g|png|webp|heic|heif|bmp)$/i.test(file.name)) continue;
      const page = { id: crypto.randomUUID().slice(0, 8), no: "", text: "", sentences: [], changes: [], thought: "", busy: "차례를 기다리고 있어요." };
      mine.pages.push(page);
      queue = queue.then(async () => {
        if (topic !== mine) return;
        try {
          photos.set(page.id, await toCanvas(file));
          show(page.id);
        } catch { /* 브라우저가 못 여는 사진(아이폰 HEIC 등)이라도 Windows는 열 수 있다 */ }
        await read(mine, page, photos.has(page.id) ? await toBlob(photos.get(page.id)) : file);
      });
    }
    draw();
  }

  async function read(mine, page, blob) {
    const say = (text) => { page.busy = text; if (topic === mine) draw(); };
    try {
      say(status.proofread ? "글자를 읽고, Claude가 사진과 맞춰 보고 있어요." : "글자를 읽고 있어요.");
      const got = await ask("/api/photo", blob);
      addCost(got.cost);
      say("끊긴 줄을 잇고 있어요.");
      const tidied = await ask("/api/tidy", { text: got.text, proofread: got.proofread });
      setText(page, { text: tidied.text, changes: [...(got.changes || []), ...tidied.changes] });
      page.note = got.note || "";
      page.busy = "";
    } catch (err) {
      page.busy = "";
      page.error = err.message;
    }
    if (topic === mine) { draw(); save(); }
  }

  /* 사진을 캔버스에 그린다. 너무 크면 줄이고, 휴대폰이 적어 둔 방향대로 세운다. */
  async function toCanvas(file) {
    const image = await createImageBitmap(file, { imageOrientation: "from-image" });
    const scale = Math.min(1, 3000 / Math.max(image.width, image.height));
    const canvas = el("canvas", { width: Math.round(image.width * scale), height: Math.round(image.height * scale) });
    canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas;
  }

  const toBlob = (canvas) => new Promise((r) => canvas.toBlob(r, "image/jpeg", 0.92));

  // ---------------------------------------------------------------- 글
  /* 글을 문장으로 나눈다. 이미 고른 문장은 그대로 고른 채로 둔다. */
  function setText(page, { text, changes = [] }) {
    const picked = new Set(page.sentences.filter((s) => s.on).map((s) => s.t));
    page.text = text.trim();
    page.changes = changes.filter((c) => c.now);
    page.sentences = split(page.text).map((t) => ({ t, on: picked.has(t) }));
    page.error = "";
  }

  const split = (text) => text.split(/(?<=[.!?…]["”’』」)]*)\s+|\n+/).map((s) => s.trim()).filter(Boolean);

  function addText(text) {
    const page = { id: crypto.randomUUID().slice(0, 8), no: "", text: "", sentences: [], changes: [], thought: "" };
    setText(page, { text });
    topic.pages.push(page);
    draw();
    save();
  }

  // ---------------------------------------------------------------- 그리기
  function draw() {
    const pages = topic.pages;
    $("pages").replaceChildren(...pages.map(drawPage));
    $("collect-tip").hidden = !pages.some((p) => p.sentences.length);
    $("changed-tip").hidden = !pages.some((p) => p.changes?.length);
    drawFoot();
    drawViewer();
  }

  function drawFoot() {
    const picked = topic.pages.flatMap((p) => p.sentences.filter((s) => s.on)).length;
    const written = topic.pages.some((p) => p.sentences.length);
    const used = excerpts(topic), thoughts = used.filter((e) => e.thought).length;
    const cut = !picked && topic.pages.reduce((n, p) => n + p.sentences.reduce((m, s) => m + s.t.length + 1, 0), 0) > WHOLE;
    $("make").disabled = !written || !status.ready || topic.pages.some((p) => p.busy);
    $("picked").textContent = !written ? "사진을 올리거나 글을 붙여 넣으세요."
      : !status.ready ? status.reason
      : picked ? `고른 문장 ${picked}개${thoughts ? `와 내 생각 ${thoughts}개` : ""}로 씁니다.`
      : `찍은 글 전체로 씁니다${thoughts ? `(내 생각 ${thoughts}개)` : ""}.${cut ? ` 글이 길어 앞의 ${WHOLE.toLocaleString()}자만 씁니다.` : ""}`;
  }

  function drawPage(page) {
    const li = el("li", { className: shown === page.id && !$("viewer").hidden ? "page shown" : "page" });
    const no = el("input", { value: page.no, maxLength: 20, inputMode: "numeric", ariaLabel: "쪽", oninput: () => { page.no = no.value; save(); } });
    const head = el("div", { className: "page-head" }, el("label", {}, no, "쪽"));
    if (photos.has(page.id)) head.append(button("link", "사진 보기", () => { show(page.id); draw(); }));
    if (page.sentences.length && editing !== page.id) head.append(button("link", "글 고치기", () => { editing = page.id; draw(); }));
    head.append(button("link", "빼기", () => {
      if (page.sentences.some((s) => s.on) && !confirm("이 쪽을 뺄까요? 고른 문장과 내 생각도 함께 사라집니다.")) return;
      topic.pages = topic.pages.filter((p) => p !== page);
      photos.delete(page.id);
      if (shown === page.id) shown = "";
      draw();
      save();
    }));
    li.append(head);

    if (page.busy) return li.append(el("p", { className: "note busy", textContent: page.busy })), li;
    if (page.error) return li.append(el("p", { className: "note warn", textContent: page.error })), li;
    if (editing === page.id) return li.append(drawEditor(page)), li;

    li.append(el("p", { className: "page-text" }, ...page.sentences.flatMap((s) => [drawSentence(page, s), " "])));
    if (page.note) li.append(el("p", { className: "note warn", textContent: page.note }));
    const thought = el("textarea", { value: page.thought, rows: 1, maxLength: 600, placeholder: "읽고 떠오른 생각 한 줄 (안 적어도 돼요)" });
    thought.oninput = () => { page.thought = thought.value; fit(thought); drawFoot(); save(); };
    li.append(el("label", { className: "thought" }, "내 생각", thought));
    requestAnimationFrame(() => fit(thought));
    return li;
  }

  /* 문장 하나. 누르면 형광펜이 칠해진다. AI가 고친 낱말에는 점선을 긋는다. */
  function drawSentence(page, s) {
    const span = el("span", { role: "button", tabIndex: 0, className: s.on ? "s on" : "s", ariaPressed: s.on }); // button은 글 속에서 줄이 나뉘지 않는다
    let rest = s.t;
    for (const c of page.changes || []) {
      const at = rest.indexOf(c.now);
      if (at < 0) continue;
      const tip = c.by === "claude"
        ? (c.was ? `Claude가 사진을 보고 고쳤어요. Windows는 ‘${c.was}’(으)로 읽었어요` : "Windows가 빠뜨린 글자를 Claude가 사진을 보고 넣었어요")
        : (c.was ? `사진에서는 ‘${c.was}’(으)로 읽혔어요` : "사진에 없던 글자예요");
      span.append(rest.slice(0, at), el("u", { textContent: c.now, title: tip }));
      rest = rest.slice(at + c.now.length);
    }
    span.append(rest);
    span.onclick = () => {
      s.on = !s.on;
      span.className = s.on ? "s on" : "s";
      span.ariaPressed = s.on;
      drawFoot();
      save();
    };
    span.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); span.click(); } };
    return span;
  }

  function drawEditor(page) {
    const area = el("textarea", { className: "page-edit", value: page.text, maxLength: 8000 });
    area.oninput = () => fit(area);
    requestAnimationFrame(() => { fit(area); area.focus(); });
    return el("div", {}, area, button("plain-button", "다 고쳤어요", () => {
      editing = "";
      page.note = "";
      setText(page, { text: area.value, changes: [] });
      draw();
      save();
    }));
  }

  // ---------------------------------------------------------------- 오른쪽의 사진
  let box = null; // 사진에 그린 네모 (사진 크기를 1로 본 비율)

  function show(id) {
    shown = id;
    box = null;
  }

  function drawViewer() {
    const photo = photos.get(shown);
    const on = Boolean(photo) && topic.stage === "collect";
    $("viewer").hidden = !on;
    $("studio").hidden = on;
    if (!on) return;
    const canvas = $("photo");
    canvas.width = photo.width;
    canvas.height = photo.height;
    canvas.getContext("2d").drawImage(photo, 0, 0);
    drawBox();
  }

  function drawBox() {
    const canvas = $("photo").getBoundingClientRect(), area = $("photo-area").getBoundingClientRect();
    $("crop").hidden = $("reread").hidden = !box;
    if (box) Object.assign($("crop").style, {
      left: `${canvas.left - area.left + box.x * canvas.width}px`, top: `${canvas.top - area.top + box.y * canvas.height}px`,
      width: `${box.w * canvas.width}px`, height: `${box.h * canvas.height}px`,
    });
  }

  $("photo").onpointerdown = (e) => {
    const r = $("photo").getBoundingClientRect();
    const at = (ev) => ({ x: Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (ev.clientY - r.top) / r.height)) });
    const from = at(e);
    $("photo").setPointerCapture(e.pointerId);
    $("photo").onpointermove = (ev) => {
      const to = at(ev);
      box = { x: Math.min(from.x, to.x), y: Math.min(from.y, to.y), w: Math.abs(to.x - from.x), h: Math.abs(to.y - from.y) };
      drawBox();
    };
    $("photo").onpointerup = $("photo").onpointercancel = () => {
      $("photo").onpointermove = null;
      if (box && (box.w < 0.03 || box.h < 0.02)) { box = null; drawBox(); } // 그냥 누른 것
    };
  };
  addEventListener("resize", () => { if (!$("viewer").hidden) drawBox(); });

  const shownPage = () => topic.pages.find((p) => p.id === shown);

  $("reread").onclick = async () => {
    const photo = photos.get(shown), page = shownPage();
    if (!box || !page || page.busy) return;
    const part = el("canvas", { width: Math.round(box.w * photo.width), height: Math.round(box.h * photo.height) });
    part.getContext("2d").drawImage(photo, -box.x * photo.width, -box.y * photo.height);
    await read(topic, page, await toBlob(part));
  };

  $("rotate").onclick = async () => {
    const photo = photos.get(shown), page = shownPage();
    if (!page || page.busy) return;
    const turned = el("canvas", { width: photo.height, height: photo.width }), ctx = turned.getContext("2d");
    ctx.translate(turned.width, 0);
    ctx.rotate(Math.PI / 2);
    ctx.drawImage(photo, 0, 0);
    photos.set(shown, turned);
    box = null;
    await read(topic, page, await toBlob(turned));
  };

  // ---------------------------------------------------------------- 올리는 여러 방법
  $("files").onchange = () => { addFiles([...$("files").files]); $("files").value = ""; };
  for (const type of ["dragover", "drop"]) {
    $("paper").addEventListener(type, (e) => {
      if (!topic || topic.stage !== "collect" || topic.sample) return;
      e.preventDefault();
      $("drop").classList.toggle("over", type === "dragover");
      if (type === "drop") addFiles([...e.dataTransfer.files]);
    });
  }
  $("paper").addEventListener("dragleave", () => $("drop").classList.remove("over"));
  $("paste-open").onclick = () => { $("paste").hidden = !$("paste").hidden; $("paste-text").focus(); };
  $("paste").onsubmit = (e) => {
    e.preventDefault();
    if (!$("paste-text").value.trim()) return;
    addText($("paste-text").value);
    $("paste-text").value = "";
    $("paste").hidden = true;
  };

  /* 리뷰를 만들 때 서버에 보내는 글. 고른 문장이 있으면 그것만, 하나도 없으면 찍은 글 전체.
     전체를 보낼 때는 앞에서부터 WHOLE자까지만 보낸다. AI가 한 번에 읽을 수 있는 양에 한계가 있다. */
  const WHOLE = 3000;
  function excerpts(t) {
    const picked = t.pages.some((p) => p.sentences.some((s) => s.on));
    let room = WHOLE;
    return t.pages.map((p) => {
      const chosen = [];
      for (const s of p.sentences) {
        if (picked) { if (s.on) chosen.push(s.t); continue; }
        if (s.t.length > room) { room = 0; break; } // 중간을 건너뛰지 않게 여기서 끊는다
        room -= s.t.length + 1;
        chosen.push(s.t);
      }
      return { page: p.no, text: chosen.join(" "), thought: p.thought.trim() };
    }).filter((e) => e.text);
  }

  function open() {
    editing = "";
    $("drop").hidden = !status.photos && status.public;
    draw();
    if (!topic.pages.length) caption("Show me a page you love.");
  }

  return { open, excerpts };
})();
