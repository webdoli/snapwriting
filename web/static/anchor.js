/* 아나운서: 그림(SVG)과 목소리.
   목소리는 브라우저에 들어 있는 읽기 기능(Web Speech API)을 쓴다. 서버도 요금도 필요 없다. */
"use strict";

const Anchor = (() => {
  const SCENE = `
<svg viewBox="0 0 640 360" preserveAspectRatio="xMidYMid slice" role="img" aria-label="아나운서">
  <defs>
    <linearGradient id="wall" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#12305a"/><stop offset="1" stop-color="#0b1c36"/></linearGradient>
    <linearGradient id="desk-top" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#dfe8f3"/><stop offset="1" stop-color="#9fb2cb"/></linearGradient>
  </defs>
  <!-- 스튜디오 -->
  <rect width="640" height="360" fill="url(#wall)"/>
  <path d="M-40 360 90 0h70L30 360z M470 360 600 0h90L560 360z" fill="#173d70" opacity=".55"/>
  <g fill="none" stroke="#3f77b8" stroke-width="1.5" opacity=".6">
    <circle cx="120" cy="140" r="86"/><ellipse cx="120" cy="140" rx="38" ry="86"/><path d="M120 54v172M34 140h172M47 96h146M47 184h146"/>
  </g>
  <g><rect x="452" y="62" width="160" height="104" rx="4" fill="#081428" stroke="#4c86c8" stroke-width="2"/>
    <g id="bars" fill="#4c86c8"><rect x="472" y="112" width="14" height="36"/><rect x="494" y="96" width="14" height="52"/><rect x="516" y="122" width="14" height="26"/><rect x="538" y="88" width="14" height="60"/><rect x="560" y="104" width="14" height="44"/></g></g>

  <g id="body">
    <path d="M250 150c-8-74 26-108 71-108s80 34 71 108c6 34 2 54-8 66H258c-11-12-14-32-8-66z" fill="#2c211e"/>
    <path d="M301 186h40v48l-20 18-20-18z" fill="#e2ae88"/>
    <path d="M176 360c2-78 34-104 118-128l27 34 27-34c84 24 116 50 118 128z" fill="#a3223a"/>
    <path d="M295 231l26 46 26-46-6-10-20 24-20-24z" fill="#fbfbfd"/>
    <path d="M294 230l-22 12 8 26-14 8 48 70 7-70z M348 230l22 12-8 26 14 8-48 70-7-70z" fill="#861b2f"/>
    <rect x="300" y="290" width="9" height="13" rx="3" fill="#1b1b22"/>
  </g>
  <g id="head">
    <path d="M273 130c0-42 20-60 48-60s48 18 48 60c0 48-22 80-48 80s-48-32-48-80z" fill="#f4cba8"/>
    <ellipse cx="290" cy="166" rx="11" ry="7" fill="#eb9f8c" opacity=".35"/><ellipse cx="352" cy="166" rx="11" ry="7" fill="#eb9f8c" opacity=".35"/>
    <g class="brow left"><path d="M287 126q12-8 24-2" /></g>
    <g class="brow right"><path d="M331 124q12-6 24 2" /></g>
    <g class="eyes">
      <ellipse cx="300" cy="143" rx="9" ry="6.5" fill="#fff"/><circle class="iris" cx="300" cy="143.5" r="5" fill="#35241d"/><circle cx="302" cy="141.5" r="1.6" fill="#fff"/>
      <ellipse cx="342" cy="143" rx="9" ry="6.5" fill="#fff"/><circle class="iris" cx="342" cy="143.5" r="5" fill="#35241d"/><circle cx="344" cy="141.5" r="1.6" fill="#fff"/>
      <path d="M290 141q10-9 20-1M332 140q10-8 20 1" fill="none" stroke="#2c211e" stroke-width="2.6" stroke-linecap="round"/>
    </g>
    <path d="M322 148q-5 14 2 17" fill="none" stroke="#d99d76" stroke-width="2.2" stroke-linecap="round"/>
    <g id="mouth">
      <path data-m="rest" d="M306 183q15 10 30 0" fill="none" stroke="#b23f4d" stroke-width="3.2" stroke-linecap="round"/>
      <path data-m="sorry" d="M309 189q12-7 24 0" fill="none" stroke="#b23f4d" stroke-width="3.2" stroke-linecap="round"/>
      <g data-m="a"><path d="M305 181q16 4 32 0q-2 17-16 17t-16-17z" fill="#75202e"/><path d="M308 182q13 3 26 0l-2 5q-11 2-22 0z" fill="#fff"/></g>
      <g data-m="e"><path d="M304 181q17 5 34 0q-4 11-17 11t-17-11z" fill="#75202e"/><path d="M306 182q15 4 30 0l-3 5q-12 2-24 0z" fill="#fff"/></g>
      <g data-m="o"><ellipse cx="321" cy="187" rx="8" ry="9" fill="#75202e" stroke="#b23f4d" stroke-width="2.5"/></g>
      <g data-m="m"><path d="M309 186h24" stroke="#b23f4d" stroke-width="3.6" stroke-linecap="round"/></g>
    </g>
    <path d="M266 150c-12-66 20-92 58-90 40 2 60 34 50 92 0-28-12-44-30-52-20 14-52 18-68 16-6 10-10 20-10 34z" fill="#2c211e"/>
    <path d="M284 100c-34 20-30 86-9 110-5-30-4-66 4-86zM358 100c34 20 30 86 9 110 5-30 4-66-4-86z" fill="#2c211e"/>
  </g>
  <!-- 책상과 원고 -->
  <path d="M0 322q320-30 640 0v38H0z" fill="#0a1730"/><path d="M0 322q320-30 640 0v7q-320-30-640 0z" fill="url(#desk-top)"/>
  <g id="sheets"><path d="M268 312l10-30h86l10 30z" fill="#fff"/><path d="M286 290h68M284 297h72M281 304h78" stroke="#b9c4d2" stroke-width="2"/>
    <path d="M262 316q2-18 16-20 8 4 4 20zM380 316q-2-18-16-20-8 4-4 20z" fill="#f4cba8"/></g>
</svg>`;

  const synth = window.speechSynthesis;
  let box, mouths, flap = null, current = null, stopCurrent = null;
  let voices = [], chosen = localStorage.getItem("snapwriting.voice") || "";

  // ---------------------------------------------------------------- 그림
  function mount(element) {
    box = element;
    box.innerHTML = SCENE;
    mouths = [...box.querySelectorAll("[data-m]")];
    shape("rest");
    box.dataset.mood = "idle";
  }

  function shape(name) {
    for (const m of mouths) m.style.display = m.dataset.m === name ? "" : "none";
  }

  /* 표정: idle 보통, read 원고 읽는 중, happy 맞음, sorry 틀림 */
  function mood(name) {
    box.dataset.mood = name;
    if (!flap) shape(name === "sorry" ? "sorry" : "rest");
  }

  function talking(on) {
    clearInterval(flap);
    flap = null;
    box.closest(".screen").classList.toggle("on-air", on);
    if (on) {
      const order = ["a", "e", "m", "o", "e", "a", "rest"];
      let last = "";
      flap = setInterval(() => {
        const next = order.filter((s) => s !== last)[Math.floor(Math.random() * (order.length - 1))];
        shape((last = next));
      }, 110);
    } else {
      mood(box.dataset.mood);
    }
  }

  // ---------------------------------------------------------------- 목소리
  // 앞에 있을수록 먼저 고른다. 엣지에는 Aria·Jenny, 크롬에는 Google, 맥에는 Samantha가 있다.
  const FAVORITES = [/Aria Online/, /Jenny Online/, /Ava Online/, /Emma Online/, /Michelle Online/, /Google US English/, /Samantha/, /Zira/, /Online.*United States/, /Google UK English/];

  function loadVoices(select) {
    const fill = () => {
      voices = (synth ? synth.getVoices() : []).filter((v) => /^en[-_](US|GB)/i.test(v.lang));
      const rank = (v) => { const i = FAVORITES.findIndex((f) => f.test(v.name)); return i < 0 ? 99 : i; };
      voices = voices.sort((a, b) => rank(a) - rank(b)).slice(0, 12);
      select.replaceChildren(
        ...voices.map((v) => new Option(v.name.replace(/^Microsoft /, "").replace(/ Online.*| - English.*/, ""), v.name)),
        new Option(voices.length ? "소리 끄기" : "영어 목소리 없음", "off"),
      );
      select.value = voices.some((v) => v.name === chosen) || chosen === "off" ? chosen : select.options[0].value;
    };
    fill();
    synth?.addEventListener?.("voiceschanged", fill);
    select.addEventListener("change", () => localStorage.setItem("snapwriting.voice", (chosen = select.value)));
    Anchor.select = select;
  }

  /* 영어 문장을 읽는다. 다 읽으면 끝나는 Promise를 돌려준다. onWord(i): i번째 낱말을 읽기 시작할 때 부른다. */
  function say(text, { rate = 0.95, onWord } = {}) {
    stop();
    return new Promise((resolve) => {
      const words = [...text.matchAll(/\S+/g)];
      const pace = 360 / rate; // 낱말 하나를 읽는 데 걸리는 시간 어림(밀리초)
      let heard = false, guess = null, limit = null, over = false;

      const finish = () => {
        if (over) return;
        over = true;
        clearInterval(guess);
        clearTimeout(limit);
        stopCurrent = current = null;
        talking(false);
        resolve();
      };
      // 어느 낱말을 읽는지 알려 주지 않는 목소리도 있다. 그럴 때는 시간으로 어림한다.
      const guessWords = () => {
        let i = 0;
        clearInterval(guess);
        guess = setInterval(() => (heard || i >= words.length ? clearInterval(guess) : onWord?.(i++)), pace);
      };
      const silently = () => { // 소리 없이 입만 움직인다
        guessWords();
        clearTimeout(limit);
        limit = setTimeout(finish, words.length * pace + 700);
      };

      stopCurrent = finish;
      talking(true);
      const voice = voices.find((v) => v.name === Anchor.select?.value);
      if (!synth || !voice) return silently();

      current = new SpeechSynthesisUtterance(text); // 변수에 담아 두지 않으면 읽다가 끊기는 브라우저가 있다
      current.voice = voice;
      current.lang = voice.lang;
      current.rate = rate;
      current.onstart = guessWords;
      current.onboundary = (e) => {
        if (e.name && e.name !== "word") return;
        heard = true;
        onWord?.(Math.max(0, words.findLastIndex((w) => w.index <= e.charIndex)));
      };
      current.onend = finish;
      current.onerror = (e) => (over || e.error === "interrupted" || e.error === "canceled" ? finish() : silently());
      limit = setTimeout(finish, words.length * 1000 + 5000); // 끝났다는 신호가 안 와도 멈춰 있지 않게
      synth.speak(current);
    });
  }

  function stop() {
    stopCurrent?.();
    synth?.cancel();
  }

  return { mount, mood, say, stop, loadVoices };
})();
