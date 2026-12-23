/* Send a chat, one reply or a page to someone else (/api/share, share_api.py): one small dialog for the first two, two
   lines in the preview's menu for the third. The page draws the formulas and diagrams of what is exported with the KaTeX
   and Mermaid that come with it, on the screen or not, and sends them along; the server writes the file. */
"use strict";
(() => {
  const FORMATS = ["pdf", "docx", "html"];
  const goesOn = e => /^Continue (working toward the goal|where you left off)\.$/.test(String(e.text || "").trim());
  // The answers that go in: all of them, or those to the question with event number `reply`.
  function answersOf(reply) {
    const out = []; let on = reply === null;
    for (const e of S.cur?.log || []) {
      if (e.type === "user" && !e.steer && !goesOn(e) && reply !== null) on = e.i === reply;
      else if (e.type === "assistant" && on && e.text) out.push(e.text);
    }
    return out;
  }

  /* ---------- formulas and diagrams ---------- */
  const xml = el => new XMLSerializer().serializeToString(el);
  async function drawMath(tex) {
    try {
      await script010("/ui/vendor/katex.min.js");
      const t = document.createElement("template");
      t.innerHTML = window.katex.renderToString(tex, {throwOnError: true, trust: false, output: "mathml"});
      const m = t.content.querySelector("math"); return m ? xml(m) : "";
    } catch (e) { return ""; }                       // not a formula KaTeX knows: its source is shown, as in the chat
  }
  // The words of a diagram are drawn as text, not as a web page inside it: a Word file and other browsers keep them.
  async function drawDiagrams(list, out) {
    if (!list.length) return;
    try { await script010("/ui/vendor/mermaid.min.js"); } catch (e) { return; }
    const plain = {htmlLabels: false};
    try {
      window.mermaid.initialize({startOnLoad: false, securityLevel: "strict", theme: "default", fontFamily: "Arial, sans-serif", htmlLabels: false, flowchart: plain, class: plain, state: plain});
      for (const src of list) {
        const id = "shd" + Math.random().toString(36).slice(2);
        try {
          const r = await window.mermaid.render(id, src), t = document.createElement("template"); t.innerHTML = r.svg;
          const svg = t.content.querySelector("svg"); if (!svg) continue;
          const text = xml(svg), png = await picture(svg);
          out[src] = {svg: svg.querySelector("foreignObject") ? "" : text, png};
        } catch (e) { document.getElementById("d" + id)?.remove(); }
      }
    } finally { window._mm010 = 0; }                 // the chat sets its own look again before its next diagram
  }
  async function picture(svg) {
    const box = (svg.getAttribute("viewBox") || "").split(/[\s,]+/).map(Number), [w, h] = [box[2], box[3]];
    if (!(w > 0 && h > 0)) return "";
    const k = Math.min(2, 5000 / w, 5000 / h), c = svg.cloneNode(true), im = new Image();
    c.setAttribute("width", w); c.setAttribute("height", h); c.style.maxWidth = "";
    try {
      im.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(xml(c)); await im.decode();
      const cv = Object.assign(document.createElement("canvas"), {width: Math.ceil(w * k), height: Math.ceil(h * k)}), g = cv.getContext("2d");
      g.fillStyle = "#fff"; g.fillRect(0, 0, cv.width, cv.height); g.drawImage(im, 0, 0, cv.width, cv.height);
      return cv.toDataURL("image/png");
    } catch (e) { return ""; }
  }
  async function draw(texts) {
    const maths = new Set(), dias = new Set(), rich = {math: {}, diagrams: {}};
    for (const t of texts) {
      if (!/\$\$|\\\(|\\\[|```\s*mermaid/i.test(t)) continue;
      const box = document.createElement("template"); box.innerHTML = md(stripGoal(t));      // read only: nothing in it loads or runs
      box.content.querySelectorAll(".mathsrc").forEach(m => maths.add(unb64(m.dataset.tex).trim()));
      box.content.querySelectorAll(".mermaid-box").forEach(m => dias.add(m.dataset.mermaid.trim()));
    }
    for (const t of maths) { const m = await drawMath(t); if (m) rich.math[t] = m; }
    await drawDiagrams([...dias].filter(Boolean), rich.diagrams);
    return rich;
  }

  /* ---------- the dialog ---------- */
  const saved = (r, more) => toast(T("share.saved", {name: ltr(r.name)}) + (more ? " " + more : ""), 6000,
    {label: T("share.show"), fn: () => post("/api/fs/reveal", {abs: r.path}).catch(e => toast(e.message))});
  window.shareOpen = function (opener, reply = null) {
    if (!S.cur || $("#shareDlg")) return;
    closeCtx(); const chat = S.cur.id, sc = document.createElement("div"); sc.className = "scrim dlg-scrim";
    const opt = (name, v, on, words) => `<label class="shopt"><input type="radio" name="${name}" value="${v}"${on ? " checked" : ""}><span>${T("share." + v)}${words ? `<small>${T("share." + v + "_for")}</small>` : ""}</span></label>`;
    sc.innerHTML = `<form class="dlg" id="shareDlg" role="dialog" aria-modal="true" aria-labelledby="shH"><h3 id="shH">${T("shell.export")}</h3>
      ${reply === null ? "" : `<fieldset class="shset two"><legend>${T("share.what")}</legend>${opt("sh_what", "reply", true)}${opt("sh_what", "chat", false)}</fieldset>`}
      <fieldset class="shset"><legend>${T("share.kind")}</legend>${FORMATS.map((f, i) => opt("sh_fmt", f, !i, true)).join("")}</fieldset>
      <label class="dlgck"><input type="checkbox" id="shSteps"> ${T("share.steps")}</label>
      <p class="shnote">${T("share.left_out")}</p><p class="dlgerr" role="alert"></p>
      <div class="row"><button class="btn" type="button" id="shNo">${T("common.cancel")}</button><button class="btn primary" id="shGo">${T("share.save")}</button></div></form>`;
    document.body.appendChild(sc);
    const form = $("#shareDlg", sc), go = $("#shGo", sc), err = $(".dlgerr", sc); let open = true;
    const close = () => { if (!open) return; open = false; byeScrim(sc); if (opener?.isConnected) opener.focus({preventScroll: true}); };
    sc.addEventListener("mousedown", e => { if (e.target === sc) close(); });
    sc.addEventListener("keydown", e => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); } });
    $("#shNo", sc).onclick = close;
    form.onsubmit = async e => {
      e.preventDefault(); if (go.getAttribute("aria-busy")) return;
      const f = new FormData(form), one = f.get("sh_what") === "reply", body = {chat, format: f.get("sh_fmt")};
      if (one) body.reply = reply;
      if ($("#shSteps", sc).checked) body.steps = true;
      err.textContent = ""; go.setAttribute("aria-busy", "true"); go.textContent = T("share.making");
      try {
        body.rich = await draw(answersOf(one ? reply : null));
        const r = await post("/api/share/save", body); close(); saved(r);
      } catch (x) {
        if (!open) toast(x.message, 8000); else err.textContent = x.message;       // closed meanwhile: it is said all the same
      } finally { go.removeAttribute("aria-busy"); go.textContent = T("share.save"); }
    };
    $("[name=sh_fmt]", sc).focus({preventScroll: true});
  };

  /* ---------- a page the person made: the lines of its preview's menu ---------- */
  async function page(root, path, format) {
    try {
      const r = await post("/api/share/page", {root, path, format}), out = r.missing || [];
      if (!out.length) return saved(r);
      const names = out.slice(0, 3).map(x => ltr(x.length > 48 ? x.slice(0, 47) + "\u2026" : x)).join(MP_LANG === "ar" ? "\u060c " : ", ") + (out.length > 3 ? " " + T("share.more", {n: out.length - 3}) : "");
      if (format === "html" && out.some(x => !/^(https?:)?\/\//i.test(x)))
        toast(T("share.saved", {name: ltr(r.name)}) + " " + T("share.page_missing", {names}), 12000, {label: T("share.as_zip"), fn: () => page(root, path, "zip")});
      else saved(r, T("share.page_missing", {names}));
    } catch (e) { toast(e.message, 8000); }
  }
  window.sharePageItems = (root, path) => /\.html?$/i.test(path || "") ? [
    {label: T("share.one_file"), icon: ICON.globe, fn: () => page(root, path, "html")},
    {label: T("share.zip"), icon: ICON.stack, fn: () => page(root, path, "zip")}] : [];
  window.shareButton = () => `<button class="iconbtn" data-ra="export" data-tip="${T("share.this_reply")}" data-tip-pos="above" aria-label="${T("share.this_reply")}" aria-haspopup="dialog">${ICON.share}</button>`;
})();
