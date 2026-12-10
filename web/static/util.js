/* 여러 파일이 함께 쓰는 작은 도구들 */
"use strict";

const $ = (id) => document.getElementById(id);

/* 화면 요소를 만든다. el("p", { className: "note" }, "안녕") */
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
};

/* 누르는 단추를 만든다 */
const button = (className, text, onclick) => el("button", { type: "button", className, textContent: text, onclick });

/* HTML 안에 글을 넣을 때 태그로 읽히지 않게 바꾼다 */
const esc = (s) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

/* 서버에 묻는다. 오류가 나면 사용자에게 보여 줄 한국어 설명을 담아 던진다. */
async function api(method, url, body, options = {}) {
  let res;
  try {
    const raw = body instanceof Blob;
    res = await fetch(url, {
      method,
      body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
      headers: body === undefined ? {} : { "Content-Type": raw ? body.type || "application/octet-stream" : "application/json" },
      ...options,
    });
  } catch (err) {
    if (err.name === "AbortError") throw err;
    throw new Error("서버에 연결하지 못했습니다. 프로그램이 켜져 있는지 확인해 주세요.");
  }
  if (res.ok) return res;
  const detail = (await res.json().catch(() => ({}))).detail;
  throw new Error(typeof detail === "string" ? detail : "서버가 요청을 받아들이지 않았습니다.");
}

const ask = (url, body) => api("POST", url, body).then((r) => r.json());

/* POST로 보내고, 서버가 흘려보내는 소식(SSE)을 하나씩 읽는다 */
async function readEvents(url, body, onEvent) {
  const res = await api("POST", url, body);
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    const parts = buffer.split("\n\n");
    buffer = parts.pop();
    for (const part of parts) if (part.startsWith("data: ")) onEvent(JSON.parse(part.slice(6)));
  }
}

/* 글 칸의 높이를 글의 양에 맞춘다 */
function fit(area) {
  area.style.height = "auto";
  area.style.height = `${area.scrollHeight + 2}px`;
}

const today = () => new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" }); // 2026-12-09
