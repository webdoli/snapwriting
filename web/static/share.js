/* 빨간 첨삭본을 그림 한 장으로 만들어 카카오톡 같은 곳에 보낸다. 휴대폰에서 읽기 좋은 크기로 그린다. */
"use strict";

const Share = (() => {
  const WIDTH = 1080, PAD = 64, MOST = 8; // 너무 길면 휴대폰에서 글씨가 작아지므로 여덟 문장까지
  const SANS = '"IBM Plex Sans KR", "Malgun Gothic", sans-serif', SERIF = '"Noto Serif KR", Batang, serif';
  const INK = "#161c26", MUTED = "#566070", RED = "#c81e35", GREEN = "#0a7a49";

  /* 틀렸던 문장들: 문장마다 마지막으로 틀린 것 하나 */
  function items() {
    return topic.work.map((w, i) => ({ no: i + 1, ko: topic.review.lines[i].ko, last: w.tries.at(-1), count: w.tries.length })).filter((x) => x.last).slice(-MOST);
  }

  /* 글을 폭에 맞춰 줄바꿈하며 그린다. pieces: [글, 색, 취소선?]. dry이면 그리지 않고 높이만 잰다. 다음 줄의 y를 돌려준다. */
  function write(ctx, pieces, y, { font, height, dry }) {
    ctx.font = font;
    let x = PAD;
    const space = ctx.measureText(" ").width;
    for (const [chunk, color, strike] of pieces) {
      for (const word of chunk.split(/\s+/).filter(Boolean)) {
        const w = ctx.measureText(word).width;
        if (x > PAD && x + w > WIDTH - PAD) { x = PAD; y += height; }
        if (!dry) {
          ctx.fillStyle = color;
          ctx.fillText(word, x, y);
          if (strike) ctx.fillRect(x, y - height * 0.24, w, 4);
        }
        x += w + space;
      }
    }
    return y + height;
  }

  function paint(ctx, list, dry) {
    let y = 120;
    const line = (pieces, font, height) => (y = write(ctx, pieces, y, { font, height, dry }));
    if (!dry) {
      ctx.fillStyle = "#fffdf6";
      ctx.fillRect(0, 0, WIDTH, ctx.canvas.height);
      ctx.fillStyle = "#ffe98a"; // 접힌 귀퉁이
      ctx.beginPath();
      ctx.moveTo(WIDTH - 110, 0);
      ctx.lineTo(WIDTH, 110);
      ctx.lineTo(WIDTH - 110, 110);
      ctx.fill();
      ctx.fillStyle = "#dfe4ea";
      ctx.beginPath();
      ctx.moveTo(WIDTH - 110, 0);
      ctx.lineTo(WIDTH, 0);
      ctx.lineTo(WIDTH, 110);
      ctx.fill();
    }
    line([["오늘의 첨삭", INK]], `800 60px ${SERIF}`, 64);
    line([[`${topic.name}${topic.by ? ` · ${topic.by}` : ""} · ${today().replaceAll("-", ".")}`, MUTED]], `400 32px ${SANS}`, 70);
    for (const { no, ko, last, count } of list) {
      if (!dry) { ctx.fillStyle = "#e3dcc6"; ctx.fillRect(PAD, y - 34, WIDTH - PAD * 2, 3); }
      y += 34;
      line([[`${no}. ${ko}`, MUTED]], `400 36px ${SANS}`, 52);
      y += 8;
      line(last.marks.mine.map(([t, m]) => (m === "gap" ? ["∧", RED] : [t, m ? RED : INK, m === "bad"])), `500 42px ${SANS}`, 60);
      line(last.marks.fixed.map(([t, m]) => [t, m ? GREEN : INK]), `700 42px ${SANS}`, 60);
      for (const p of last.explain?.points || []) {
        y += 4;
        line([[`${p.why}`, INK]], `400 33px ${SANS}`, 48);
      }
      if (count > 1) line([[`${count}번 틀렸어요`, MUTED]], `400 30px ${SANS}`, 46);
      y += 40;
    }
    return y + 10;
  }

  async function open() {
    const list = items();
    if (!list.length) return;
    await Promise.all([document.fonts.load(`800 60px ${SERIF}`, "첨"), document.fonts.load(`500 42px ${SANS}`, "첨a"), document.fonts.load(`700 42px ${SANS}`, "a")]).catch(() => {});
    const canvas = $("share-canvas"), ctx = canvas.getContext("2d");
    canvas.width = WIDTH;
    canvas.height = paint(ctx, list, true);
    paint(ctx, list, false);
    $("share-note").textContent = "그림을 복사한 다음 카카오톡 채팅창(나와의 채팅)에서 Ctrl+V를 누르세요.";
    $("share-send").hidden = !navigator.canShare?.({ files: [await toFile()] });
    $("share").showModal();
  }

  const toBlob = () => new Promise((r) => $("share-canvas").toBlob(r, "image/png"));
  const toFile = async () => new File([await toBlob()], `첨삭_${topic.name.replace(/[\\/:*?"<>|]/g, " ").trim()}_${today()}.png`, { type: "image/png" });
  const note = (text) => ($("share-note").textContent = text);

  $("share-copy").onclick = async () => {
    try {
      await navigator.clipboard.write([new ClipboardItem({ "image/png": toBlob() })]);
      note("복사했습니다. 카카오톡 채팅창에서 Ctrl+V를 누르세요.");
    } catch {
      note("브라우저가 복사를 막았습니다. ‘그림 저장’으로 받아서 보내 주세요.");
    }
  };
  $("share-save").onclick = async () => {
    const file = await toFile(), link = el("a", { href: URL.createObjectURL(file), download: file.name });
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    note("그림을 저장했습니다.");
  };
  $("share-send").onclick = async () => {
    try { await navigator.share({ files: [await toFile()], title: "오늘의 첨삭" }); } catch { /* 공유 창을 그냥 닫은 것 */ }
  };
  $("share-close").onclick = () => $("share").close();

  return { open };
})();
