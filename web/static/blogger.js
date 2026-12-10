/* 구글 블로거에 글 올리기.
   로그인도 글쓰기도 브라우저와 구글이 직접 주고받는다. 우리 서버는 구글 비밀번호도 출입증(토큰)도 보지 못한다. */
"use strict";

const Blogger = (() => {
  const API = "https://www.googleapis.com/blogger/v3";
  const SCOPE = "https://www.googleapis.com/auth/blogger";
  let clientId = "", token = "", expires = 0;

  /* 로그인 창을 띄우는 구글 스크립트를 미리 불러 둔다. 버튼을 누른 뒤에 불러오면 브라우저가 팝업을 막는다. */
  function init(id) {
    clientId = id;
    if (id) document.head.append(Object.assign(document.createElement("script"), { src: "https://accounts.google.com/gsi/client", async: true }));
  }

  const ready = () => Boolean(clientId);
  const signedIn = () => Boolean(token) && Date.now() < expires;

  /* 구글 로그인 창을 띄운다. 반드시 버튼을 누른 순간에 불러야 한다. */
  function signIn() {
    if (!window.google?.accounts?.oauth2) return Promise.reject(new Error("구글 로그인을 아직 불러오지 못했습니다. 잠시 뒤 다시 눌러 주세요."));
    return new Promise((resolve, reject) => {
      const REASONS = { popup_closed: "로그인 창이 닫혔습니다. 다시 눌러 주세요.", popup_failed_to_open: "브라우저가 로그인 창을 막았습니다. 팝업을 허용해 주세요." };
      const client = google.accounts.oauth2.initTokenClient({
        client_id: clientId,
        scope: SCOPE,
        callback: (r) => {
          if (r.error || !google.accounts.oauth2.hasGrantedAllScopes(r, SCOPE)) return reject(new Error("블로그에 글을 쓰도록 허용하지 않으셨습니다."));
          token = r.access_token;
          expires = Date.now() + (Number(r.expires_in) - 60) * 1000;
          resolve();
        },
        error_callback: (e) => reject(new Error(REASONS[e.type] || "구글 로그인에 실패했습니다.")),
      });
      client.requestAccessToken();
    });
  }

  async function call(path, options = {}) {
    let res;
    try {
      res = await fetch(API + path, { ...options, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" } });
    } catch {
      throw new Error("구글에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.");
    }
    if (res.ok) return res.json();
    if (res.status === 401) { token = ""; throw new Error("로그인이 풀렸습니다. 다시 눌러 주세요."); }
    if (res.status === 403) throw new Error("구글이 글쓰기를 막았습니다. 구글 클라우드에서 Blogger API를 켰는지, 블로그 주인 계정으로 로그인했는지 확인해 주세요.");
    throw new Error(`구글 블로거가 오류를 돌려주었습니다(${res.status}). 잠시 뒤 다시 시도해 주세요.`);
  }

  /* 로그인한 사람의 블로그 목록 [{id, name, url}] */
  const blogs = async () => (await call("/users/self/blogs")).items || [];

  /* 글 올리기. 올라간 글의 {url, ...}을 돌려준다. */
  const publish = (blogId, { title, content, labels, draft }) =>
    call(`/blogs/${encodeURIComponent(blogId)}/posts?isDraft=${draft}`, { method: "POST", body: JSON.stringify({ kind: "blogger#post", title, content, labels }) });

  return { init, ready, signedIn, signIn, blogs, publish };
})();
