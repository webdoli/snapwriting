/* 3단계. 모두 맞히면 기록을 보여 주고, 내가 쓴 영어를 구글 블로거에 올린다. */
"use strict";

const Publish = (() => {
  let blogList = [];

  /* 이번 기록: 별, 걸린 시간, 최고 기록 */
  function drawResult(fresh) {
    const runs = topic.records || [], last = runs.at(-1);
    $("result").hidden = $("records-box").hidden = !last;
    if (!last) return;
    const record = fresh && last.best && runs.length > 1;
    $("result").replaceChildren(...[
      el("span", { className: "stars", title: "보지 않고 한 번에 맞힌 문장이 모두면 별 셋, 절반이 넘으면 둘", textContent: stars(last.stars) }),
      el("span", {}, "걸린 시간 ", el("b", { textContent: clockText(last.seconds * 1000) })),
      el("span", {}, "최고 기록 ", el("b", { textContent: clockText(bestTime(topic) * 1000) })),
      record ? el("strong", { className: "record", textContent: "새 기록!" }) : null,
    ].filter(Boolean));
    const best = bestTime(topic);
    $("records").replaceChildren(...runs.map((r, n) => el("li", { className: r.seconds === best ? "top" : "" },
      el("span", { textContent: `${n + 1}회 · ${r.date}` }), el("b", { textContent: clockText(r.seconds * 1000) }),
      el("span", { className: "stars", textContent: stars(r.stars) }), el("span", { textContent: `틀린 횟수 ${r.wrongs} · 보고 씀 ${r.peeks}` }))));
    return record;
  }

  async function open() {
    const mine = topic, { work, review } = topic;
    const record = drawResult(Practice.justFinished(topic));
    const once = work.filter((w) => !w.tries.length && !w.peeked).length, peeked = work.filter((w) => w.peeked).length;
    $("tally").replaceChildren(...[["문장", work.length], ["한 번에 맞힘", once], ["틀린 횟수", Practice.wrongs()], ["보고 씀", peeked]].map(([name, n]) => el("span", {}, `${name} `, el("b", { textContent: n }))));
    $("share-box").hidden = !Practice.wrongs();
    $("post-title").value = review.title_en;
    $("with-ko").checked = false;
    drawPost();

    $("publish").hidden = $("draft-row").hidden = !Blogger.ready();
    $("publish").disabled = false;
    $("publish").textContent = "구글 블로거에 발행";
    $("publish-note").replaceChildren();
    if (topic.posted) $("publish-note").append("이미 올린 글입니다. ", el("a", { href: topic.posted, target: "_blank", rel: "noopener", textContent: "올라간 글 보기" }));
    else $("publish-note").textContent = Blogger.ready() ? "처음에는 구글 로그인 창이 뜹니다." : "구글 블로거를 아직 연결하지 않았습니다(README 참고). 지금은 글을 복사해 올릴 수 있습니다.";

    caption(review.title_en);
    setPrompter("idle", "다 맞힌 보상으로 내가 쓴 글 전체를 읽어 드려요.");
    Anchor.mood("happy");
    await broadcast(record ? "A new record! Well done. Here is your review." : "Well done. Here is your review.");
    for (const w of work) { // 긴 글을 한 번에 읽히면 중간에 끊기는 목소리가 있어 한 문장씩 읽는다
      if (topic !== mine || mine.stage !== "done") return;
      await broadcast(w.text);
    }
    if (topic !== mine || mine.stage !== "done") return;
    Anchor.mood("happy");
    setPrompter("idle", "다 읽었습니다.");
  }

  // ---------------------------------------------------------------- 글
  /* 묶음마다 문장을 모은다 */
  const groups = () => topic.review.parts.map((p, i) => ({ ...p, lines: topic.review.lines.map((l, n) => ({ ko: l.ko, en: topic.work[n].text, part: l.part })).filter((l) => l.part === i) }));
  const source = () => `${topic.name}${topic.by ? ` (${topic.by})` : ""}`;

  function html() {
    const many = topic.review.parts.length > 1;
    const body = groups().map((g) => [
      many && g.en ? `<h3>${esc(g.en)}</h3>` : "",
      `<p>${g.lines.map((l) => esc(l.en)).join(" ")}</p>`,
      $("with-ko").checked ? `<blockquote>${g.lines.map((l) => esc(l.ko)).join(" ")}</blockquote>` : "",
    ].filter(Boolean).join("\n"));
    return [...body, `<p><small>Source: ${esc(source())}</small></p>`].join("\n");
  }

  function plain() {
    const many = topic.review.parts.length > 1;
    return [$("post-title").value, ...groups().flatMap((g) => [many ? g.en : "", g.lines.map((l) => l.en).join(" "), $("with-ko").checked ? g.lines.map((l) => l.ko).join(" ") : ""]).filter(Boolean), `Source: ${source()}`].join("\n\n");
  }

  const drawPost = () => ($("post").innerHTML = html()); // html() 안에서 모든 글자를 안전하게 바꿔 넣었다
  $("with-ko").onchange = drawPost;

  // ---------------------------------------------------------------- 올리기
  $("publish").onclick = async () => {
    const mine = topic;
    const note = (...parts) => { if (topic === mine) $("publish-note").replaceChildren(...parts); };
    $("publish").disabled = true;
    try {
      if (!Blogger.signedIn()) {
        note("구글 로그인 창에서 계정을 고르고 허용해 주세요.");
        await Blogger.signIn();
        blogList = [];
      }
      if (!blogList.length) {
        blogList = await Blogger.blogs();
        if (!blogList.length) throw new Error("이 구글 계정에는 블로그가 없습니다. blogger.com에서 먼저 만들어 주세요.");
        $("blogs").replaceChildren(...blogList.map((b) => new Option(b.name, b.id)));
        const before = localStorage.getItem("snapwriting.blog") || "";
        const known = blogList.some((b) => b.id === before);
        if (known) $("blogs").value = before;
        $("blogs").hidden = blogList.length === 1;
        if (!known && blogList.length > 1) { // 블로그가 여러 개면 처음 한 번은 고르게 한다
          $("publish").disabled = false;
          return note("어느 블로그에 올릴지 고르고 다시 눌러 주세요.");
        }
      }
      const blogId = $("blogs").value, draft = $("as-draft").checked;
      note("글을 올리고 있습니다.");
      const posted = await Blogger.publish(blogId, { title: $("post-title").value.trim() || mine.review.title_en, content: html(), labels: ["English writing"], draft });
      localStorage.setItem("snapwriting.blog", blogId);
      const url = (!draft && posted.url) || "https://www.blogger.com/";
      mine.posted = url;
      save(mine);
      if (topic !== mine) return;
      $("publish").textContent = draft ? "저장했습니다" : "발행했습니다"; // 같은 글을 두 번 올리지 않게 버튼을 꺼 둔다
      note(draft ? "임시글로 저장했습니다. " : "블로그에 올렸습니다. ", el("a", { href: url, target: "_blank", rel: "noopener", textContent: draft ? "블로거에서 보기" : "올라간 글 보기" }));
    } catch (err) {
      note(err.message);
      $("publish").disabled = false;
    }
  };

  $("copy").onclick = async () => {
    const rich = `<h2>${esc($("post-title").value)}</h2>\n${html()}`;
    try {
      await navigator.clipboard.write([new ClipboardItem({ "text/html": new Blob([rich], { type: "text/html" }), "text/plain": new Blob([plain()], { type: "text/plain" }) })]);
      $("publish-note").textContent = "글을 복사했습니다. 블로그 글쓰기 창에 붙여 넣으세요.";
    } catch {
      $("publish-note").textContent = "브라우저가 복사를 막았습니다. 위의 글을 마우스로 긁어 복사해 주세요.";
    }
  };

  $("share-done").onclick = () => Share.open();
  return { open };
})();
