/* What a reply changed, in the words of each file (review_api.py on the server): keep it, put it all back, or put back
   one change. Opened from "2 files changed" under a reply, in a chat and in a code session alike. The changes are in the
   files already, so nothing here asks for an answer, and the conversation is never touched: Undo is for that.

   rvDraw(host, turn) draws the whole view into any element: the side panel here, another page's own place elsewhere.
   #rv holds one .rv-file for each file and one .rv-change for each change. A put back can be taken back in place, so
   none of them asks first. What moved because of a change has no button: a result can't be put back alone. */
const RV_SHOWN = 12;                                            // changes shown for one file before "Show the others"
const rvLast = () => (S.cur?.view?.turns || []).filter(t => (t.changed || []).length).at(-1)?.n ?? null;
function rvOpen(n) {
  S.rv = {cid: S.cur?.id, prev: S.panel === "diff" ? S.rv?.prev : S.panel, focus: true, all: new Set()};
  S.diffTurn = n ?? (chatMode() ? rvLast() : null); S.diffUndone = null;
  togglePanel("diff", true);
}
function rvClose() {
  const prev = S.rv?.prev; if (S.rv) S.rv.prev = null;
  if (prev && prev !== "diff" && panelSet().includes(prev)) togglePanel(prev, true); else togglePanel("diff");
  const b = S.panelFrom?.isConnected ? S.panelFrom : $(`#col [data-diff="${+S.diffTurn}"]`) || $("#input"); b?.focus({preventScroll: true});
}
// Files a reply made and the person put back: gone from the folder, so no card and no entry under Artifacts leads there.
function rvGone(cur) {
  const out = new Set();
  for (const t of cur?.view?.turns || []) for (const c of t.changed || []) { if (c.back && c.status === "added") out.add(c.path); else out.delete(c.path); }
  return out;
}
// The Changes tab. A code session keeps its own tab (which reply, the raw patch) and can switch to the plain words.
function rvPanel(body) {
  if (!S.cur) return panelDiff(body);
  const code = !chatMode(), turn = S.diffTurn ?? (code ? null : rvLast());
  if (!code && turn == null) { body.innerHTML = `<div class="pnote">${T("rv.none_chat")}</div>`; return; }
  const patch = code && (store("diffView") || (turn == null ? "patch" : "plain")) === "patch";
  const swap = () => { store("diffView", patch ? "plain" : "patch"); renderPanel(); $("#dview")?.focus(); };
  const btn = `<button class="btn" id="dview">${T(patch ? "rv.view_plain" : "rv.view_patch")}</button>`;
  if (patch) { panelDiff(body); $(".pbar", body)?.insertAdjacentHTML("beforeend", btn); }
  else { body.innerHTML = (code ? `<div class="pbar">${btn}</div>` : "") + `<div class="pbody" id="rvHost"></div>`; rvDraw($("#rvHost"), turn); }
  const b = $("#dview"); if (b) b.onclick = swap;
}

/* ---------- words ---------- */
const rvJoin = (...xs) => xs.filter(Boolean).join(T("rv.sep"));
function rvWhere(w) {
  const n = w.n, sheet = ltr(w.sheet || ""), k = w.type, cell = () => [w.row && T("rv.row", {n: w.row}), w.col && T("rv.column", {n: w.col})];
  if (k === "slide") return rvJoin(T("rv.slide", {n}), w.part && T("rv.part_" + w.part), ...cell());
  if (k === "table") return rvJoin(T("rv.table", {n}), ...cell());
  if (k === "paragraph") return w.in ? T("rv.in_" + w.in) : w.what === "picture" ? T("rv.part_picture") : T("rv.paragraph", {n});
  if (k === "cell") return rvJoin(sheet, ltr(w.ref));
  if (k === "row") return rvJoin(sheet, T("rv.row", {n}));
  if (k === "column") return rvJoin(sheet, T("rv.column", {n: ltr(w.ref)}));
  if (k === "rows" || k === "columns") return rvJoin(sheet, T("rv." + k));
  if (k === "sheet") return w.was ? T("rv.sheet_name") : T("rv.sheet", {name: sheet});
  if (k === "chart" || k === "picture") return rvJoin(sheet, T("rv.part_" + k));
  if (k === "comment") return sheet ? rvJoin(sheet, ltr(w.ref), T("rv.comment_on")) : T("rv.comment");
  if (k === "setting") return rvJoin(sheet, T((sheet ? "rv.set_" : "rv.all_") + w.what));
  if (k === "lines") return w.to > w.from ? T("rv.lines", {a: w.from, b: w.to}) : T("rv.line", {n: w.from});
  return T("rv.look");
}
// [what it is, where it is]: "Rent growth, 2027" and "Inputs, C4" when the file has words for the place.
function rvTitle(c) {
  const w = c.where, spots = w.slides || w.sheets, at = rvWhere(w);
  if (c.name) return [c.name, at];
  return [at, w.under || c.title || (w.slides ? T(spots.length > 1 ? "rv.on_slides" : "rv.on_slide", {n: spots.join(T("rv.sep"))}) : spots ? spots.join(T("rv.sep")) : "")];
}
// The words that differ, marked in both texts; nothing is marked when most of it is new.
function rvMarks(a, b) {
  const cut = s => s.match(/\p{N}+(?:[.,]\p{N}+)+|[\p{L}\p{N}_]+|\s+|[^\p{L}\p{N}_\s]/gu) || [], x = cut(a), y = cut(b), n = x.length, m = y.length;
  if (!n || !m || n * m > 160000) return [esc(a), esc(b)];
  const t = Array.from({length: n + 1}, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) t[i][j] = x[i] === y[j] ? t[i + 1][j + 1] + 1 : Math.max(t[i + 1][j], t[i][j + 1]);
  if (t[0][0] < Math.min(n, m) * 0.4 || Math.min(n, m) < 3) return [esc(a), esc(b)];
  const run = {a: [], b: []}, put = (k, s, on) => { const l = run[k].at(-1); if (l && (l[1] === on || (!l[1] && !on))) l[0] += s; else run[k].push([s, on]); };
  let i = 0, j = 0;
  while (i < n || j < m) {
    if (i < n && j < m && x[i] === y[j]) { put("a", x[i++], false); put("b", y[j++], false); }
    else if (j >= m || (i < n && t[i + 1][j] >= t[i][j + 1])) put("a", x[i++], true);
    else put("b", y[j++], true);
  }
  return ["a", "b"].map(k => run[k].map(([s, on]) => on ? `<mark>${esc(s)}</mark>` : esc(s)).join(""));
}
const rvArrow = `<span class="rv-arrow" aria-hidden="true">→</span>`;
const rvPair = (a, b) => `<div class="rv-t short"><del dir="auto">${a ? esc(a) : T("rv.empty")}</del>${rvArrow}<span class="sr">${T("rv.after")}: </span><ins dir="auto">${b ? esc(b) : T("rv.empty")}</ins></div>`;
function rvText(c, code) {
  const w = c.where, sums = [c.before, c.after].some(x => String(x || "").startsWith("=")), [a, b] = c.shown && !sums ? c.shown : [c.before || "", c.after || ""];
  const cls = code ? " code" : "", dir = code || sums ? "ltr" : "auto", short = !code && a.length + b.length < 44 && !/\n/.test(a + b);
  const one = (k, html) => `<div class="rv-t ${k}${cls}"><span class="rv-l">${T(k === "old" ? "rv.before" : "rv.after")}</span><span class="rv-w" dir="${dir}">${html}</span></div>`;
  if (c.state === "put_back") return w.how && w.was ? `<div class="rv-t same">${T("rv.is_" + w.was)}</div>` : a && w.type !== "look" ? `<div class="rv-t same${cls}"><span class="rv-w" dir="${dir}">${esc(a)}</span></div>` : "";
  if (w.type === "look") return `<div class="rv-n">${T("rv.look_note")}</div>`;
  if (w.how && w.was && w.now) return rvPair(T("rv.is_" + w.was), T("rv.is_" + w.now)) + (a || b ? rvText({...c, where: {type: w.type}}, code) : "");
  if (w.how && !a && !b) return `<div class="rv-n">${T("rv.how_" + w.how)}</div>`;
  if (w.was && w.type === "slide") return `<div class="rv-n">${T("rv.moved_to", {a: w.was, b: w.n})}</div>`;
  if (!a && !b) return `<div class="rv-n">${T("rv.no_words")}</div>`;
  const result = sums && c.shown && c.shown[0] !== c.shown[1] && (c.shown[0] || c.shown[1]) ? `<div class="rv-res"><span class="rv-l">${T("rv.result")}</span>${rvPair(...c.shown)}</div>` : "";
  if (w.type === "cell" && short) return rvPair(a, b) + result;
  if (a && b) { if (short) return rvPair(a, b); const [x, y] = rvMarks(a, b); return one("old", x) + one("new", y) + result; }
  const k = a ? "old" : "new", tag = a ? "del" : "ins", label = `<span class="rv-l">${T(a ? "rv.removed" : "rv.added")}</span>`;
  return (short ? `<div class="rv-t short">${label}<${tag} dir="auto">${esc(a || b)}</${tag}></div>` : `<div class="rv-t ${k}${cls}">${label}<span class="rv-w" dir="${dir}">${esc(a || b)}</span></div>`) + result;
}

/* ---------- drawing ---------- */
const rvBtn = (act, label, name) => `<button type="button" class="btn sm rv-b" data-rv="${act}" aria-label="${esc(name)}">${esc(label)}</button>`;
function rvChange(f, c, fixed) {
  const [what, under] = rvTitle(c), back = c.state === "put_back", file = ltr(f.path.split("/").pop());
  return `<li class="rv-change${back ? " back" : ""}" data-change="${esc(c.id)}"><div class="rv-h"><span class="rv-at"><bdi class="rv-where">${esc(what)}</bdi>${under ? `<bdi class="rv-under">${esc(under)}</bdi>` : ""}</span>${back ? `<span class="rv-done">${T("rv.is_back")}</span>` : ""}${fixed ? "" : back ? rvBtn("again", T("rv.undo"), T("rv.undo_named", {what, file})) : rvBtn("back", T("rv.put_back"), T("rv.put_back_named", {what, file}))}</div>${rvText(c, f.kind === "text")}<div class="rv-err"></div></li>`;
}
function rvMoved(f) {
  if (!f.moved?.length) return "";
  const v = x => x ? `<bdi>${esc(x)}</bdi>` : `<span aria-label="${T("rv.working")}">…</span>`;
  return `<table class="rv-moved"><thead><tr><th scope="col">${T("rv.moved")}</th><th scope="col">${T("rv.before")}</th><th scope="col">${T("rv.after")}</th></tr></thead><tbody>${f.moved.map(m => `<tr><th scope="row"><bdi>${esc(m.name || rvJoin(ltr(m.sheet), ltr(m.ref)))}</bdi><small>${esc(rvJoin(m.name && ltr(m.sheet), m.name && ltr(m.ref), m.more && T("rv.row_more", {n: m.more})))}</small></th><td>${v(m.before)}</td><td class="w">${v(m.after)}</td></tr>`).join("")}</tbody></table>${f.moved_more ? `<div class="rv-n">${T("rv.moved_more", {n: f.moved_more})}</div>` : ""}`;
}
function rvFile(f, fixed) {
  const nm = f.path.split("/").pop(), dir = f.path.slice(0, -nm.length - 1), back = f.state === "put_back", n = f.changes.length + (f.more || 0);
  const all = S.rv?.all?.has(f.path), shown = all || n <= RV_SHOWN + 2 ? f.changes : f.changes.slice(0, RV_SHOWN), rest = f.changes.length - shown.length;
  const word = back ? T(f.status === "added" ? "rv.is_removed" : "rv.is_back") : f.status === "added" ? T("rv.file_new") : f.status === "deleted" ? T("rv.file_deleted") : n > 1 ? T("rv.changes", {n}) : n ? T("rv.change") : T("rv.file_changed");
  const whole = !fixed && !f.shared && (n !== 1 || f.more), open = !(back && f.status === "added") && !(f.status === "deleted" && !back), file = ltr(nm);
  const label = T(f.status === "added" ? "rv.remove_file" : f.status === "deleted" ? "rv.restore_file" : n ? "rv.put_back_file" : "rv.put_back");
  return `<section class="rv-file${back ? " back" : ""}" data-path="${esc(f.path)}"><div class="rv-fh"><span class="rv-i" aria-hidden="true">${{workbook: ICON.fsheet, deck: ICON.fdeck, document: ICON.fdoc}[f.kind] || ICON.files}</span><span class="rv-fn"><h3 title="${esc(f.path)}">${open ? `<button type="button" class="rv-open"><bdi>${esc(nm)}</bdi></button>` : `<bdi>${esc(nm)}</bdi>`}</h3><small>${dir ? `<bdi>${esc(dir)}</bdi> · ` : ""}<span class="${back ? "rv-done" : ""}">${word}</span></small></span>${whole ? back ? rvBtn("again", T("rv.undo"), T("rv.undo_file_named", {file})) : rvBtn("back", label, T(f.status === "added" ? "rv.remove_named" : "rv.put_back_file_named", {file})) : ""}</div><div class="rv-err">${f.shared ? T("rv.why_shared") : ""}</div>${shown.length ? `<ul class="rv-list">${shown.map(c => rvChange(f, c, fixed || f.shared)).join("")}</ul>` : ""}${rest ? `<button type="button" class="linkbtn rv-more">${T("rv.show_more", {n: rest})}</button>` : f.more ? `<div class="rv-n">${T("rv.more", {n: f.more})}</div>` : ""}${rvMoved(f)}</section>`;
}
function rvHead(d, fixed) {
  const files = d.files, n = files.length, back = files.every(f => f.state === "put_back" || f.shared);
  return `<div class="rv-top"><h2>${T(n === 1 ? "chat.file_changed" : "chat.files_changed", {n})}</h2><p>${T(d.note === "old" ? "rv.old" : fixed ? "rv.lead_all" : back ? "rv.all_back" : "rv.lead")}</p>${fixed ? "" : `<div class="rv-acts"><button type="button" class="btn primary" data-rv="keep_all">${T(back ? "panel.done" : "rv.keep_all")}</button>${back ? `<button type="button" class="btn" data-rv="again_all">${T("rv.undo")}</button>` : `<button type="button" class="btn" data-rv="back_all">${T("rv.back_all")}</button>`}</div>`}<div class="rv-err"></div></div>`;
}
async function rvDraw(host, turn) {
  const cid = S.cur.id, key = cid + " " + turn, focus = S.rv?.focus, gone = () => !host.isConnected || S.cur?.id !== cid;
  if (S.rv) S.rv.focus = false;
  host.innerHTML = `<div id="rv" tabindex="-1" role="region" aria-label="${esc(T("panel.diff"))}"${turn != null ? ` data-turn="${turn}"` : ""}><div class="pnote" role="status">${T("rv.loading")}</div></div>`;
  const rv = $("#rv", host), ask = () => api(`/api/changes?chat=${cid}${turn != null ? "&turn=" + turn : ""}`); if (focus) rv.focus({preventScroll: true});
  rv.addEventListener("keydown", e => { if (e.key === "Escape" && !$("#pop, #ctx, .scrim")) { e.preventDefault(); e.stopPropagation(); rvClose(); } });
  let d;
  try { d = await ask(); }
  catch (e) {
    if (gone()) return;
    if (turn != null && /No such turn/.test(e.message)) { diffTurnGone(null); renderPanel(); return; }   // undone elsewhere (the terminal)
    rv.innerHTML = `<div class="pnote">${esc(e.message)}</div>`; return;
  }
  if (gone()) return;
  if (d.files.some(f => !pvBuildFile(f.path))) d.files = d.files.filter(f => !pvBuildFile(f.path));
  if (!d.files.length) { rv.innerHTML = `<div class="pnote">${esc(S.cur.view?.checkpoints_note || T(turn != null ? "rv.none_reply" : "rv.none_chat"))}</div>`; return; }
  const fixed = turn == null || d.note === "old", root = curRoot(), at = p => $(`.rv-file[data-path="${CSS.escape(p)}"]`, rv);
  rv.innerHTML = rvHead(d, fixed) + d.files.map(f => rvFile(f, fixed)).join("");
  const redraw = (p, sel) => {                                 // one file and the head, in place: the rest does not move
    const had = at(p).contains(document.activeElement); at(p).outerHTML = rvFile(d.files.find(x => x.path === p), fixed);
    if (had || sel) ((sel && $(sel, at(p))) || $("button", at(p)) || rv).focus({preventScroll: true});
  };
  const head = () => { const had = $(".rv-top", rv).contains(document.activeElement); $(".rv-top", rv).outerHTML = rvHead(d, fixed); if (had) $('.rv-top [data-rv="keep_all"]', rv).focus({preventScroll: true}); };
  const take = fresh => { for (const f of d.files) { const x = fresh.files.find(y => y.path === f.path); if (x) { delete f.moved; Object.assign(f, x); } } };
  const settle = async () => {                                 // results still being worked out: they are filled in when they are there
    for (let i = 0; i < 20 && d.files.some(f => f.moved?.some(m => !m.after)); i++) {
      await new Promise(r => setTimeout(r, 1500)); if (gone() || !rv.isConnected) return;
      const fresh = await ask().catch(() => null); if (!fresh || busy) continue;
      take(fresh); for (const f of d.files) { const t = $(".rv-moved", at(f.path)); if (t) { const x = document.createElement("div"); x.innerHTML = rvMoved(f); t.replaceWith(...x.querySelectorAll("table")); } }
    }
  };
  let busy = false;
  const go = async (path, change, again) => {
    if (busy) return;
    busy = true; rv.setAttribute("aria-busy", "true");
    $$(".rv-err", rv).forEach(e => { const f = d.files.find(x => x.path === e.closest(".rv-file")?.dataset.path); if (!f?.shared) e.textContent = ""; });
    try {
      const r = await post("/api/changes/put_back", {chat: cid, turn, ...(path ? {path} : {}), ...(change ? {change} : {}), again}), fresh = await ask();
      if (S.cur?.id !== cid) return;
      rvAfter(turn, r, again); if (!rv.isConnected) return;
      take(fresh);
      const said = p => T("rv.why_" + (r.why?.[p] || "edited")), tell = p => { const e = (change && $(`[data-change="${CSS.escape(change)}"] .rv-err`, at(p))) || $(".rv-err", at(p)); e.textContent = said(p); };
      if (path) redraw(path, change ? `[data-change="${CSS.escape(change)}"] .rv-b` : ".rv-fh .rv-b"); else d.files.forEach(f => redraw(f.path));
      head(); (r.kept || []).filter(p => at(p)).forEach(tell);
      announce(r.kept?.length ? r.kept.map(p => `${ltr(p.split("/").pop())}: ${said(p)}`).join(" ") : T(again ? "rv.said_again" : "rv.said_back"));
    } catch (e) { if (rv.isConnected) $(".rv-top .rv-err", rv).textContent = T("rv.failed") + " " + e.message; }
    finally { busy = false; rv.removeAttribute("aria-busy"); settle(); }
  };
  rv.onclick = e => {
    const b = e.target.closest("button"); if (!b) return;
    const p = b.closest(".rv-file")?.dataset.path, c = b.closest(".rv-change")?.dataset.change, a = b.dataset.rv;
    if (b.classList.contains("rv-open")) openPreview(root, p);
    else if (b.classList.contains("rv-more")) { const k = $$(".rv-change", at(p)).length; S.rv ||= {cid}; (S.rv.all ||= new Set()).add(p); redraw(p); $$(".rv-change", at(p))[k]?.querySelector("button")?.focus(); }
    else if (a === "keep_all") rvClose();
    else if (a === "back_all" || a === "again_all") go(null, null, a === "again_all");
    else if (a) go(p, c, a === "again");
  };
  settle();
}
// The rest of the page after a put back: cards and Artifacts follow the files.
function rvAfter(turn, r, again) {
  const cur = S.cur, t = (cur.view?.turns || []).find(x => x.n === turn);
  for (const c of t?.changed || []) if (r.put_back.includes(c.path)) { if ((r.deleted || []).includes(c.path)) c.back = true; else if (again) delete c.back; }
  const foot = $(`#col [data-diff="${+turn}"]`)?.closest(".turnfoot"); if (foot) safe(() => pvTurnCards(cur, foot, turn));
  safe(() => pvRefresh(curRoot(), r.put_back));
}

/* ---------- after Undo ---------- */
const rvUndoing = u => T("rv.undoing", {done: u.done.toLocaleString("en-US"), total: u.total.toLocaleString("en-US")});
// Under the line that says what Undo did: the versions from before it, each to open under another name or to put back.
function rvWayBack(note, w) {
  const row = (p, old) => `<li data-path="${esc(p)}"${old ? ` data-old="1"` : ""}><span class="rv-wn" title="${esc(p)}">${esc(ltr(p.split("/").pop()))}</span>`
    + `<button class="linkbtn" data-w="copy" type="button">${T(old ? "rv.way_older" : "rv.way_copy")}</button>${old ? "" : `<button class="linkbtn" data-w="back" type="button">${T("rv.put_back")}</button>`}</li>`;
  const part = (xs, n, old) => !n ? "" : `<div class="rv-wh">${T(old ? "rv.way_older_head" : "rv.way_head")}${!old && n > 1 ? ` <button class="linkbtn" data-w="all" type="button">${T("rv.back_all")}</button>` : ""}</div>`
    + `<ul>${xs.map(p => row(p, old)).join("")}</ul>${n > xs.length ? `<div>${T("rv.way_more", {n: (n - xs.length).toLocaleString("en-US")})}</div>` : ""}`;
  const d = document.createElement("details"); d.className = "notedet rv-way"; d.open = w.n.replaced + w.n.older <= 3;
  d.innerHTML = `<summary>${T("rv.way_sum")}</summary>${part(w.replaced, w.n.replaced, false)}${part(w.older, w.n.older, true)}<div class="rv-err" role="alert"></div>`;
  d.onclick = async e => {
    const b = e.target.closest("[data-w]"); if (!b || d.getAttribute("aria-busy")) return;
    const cid = S.cur.id, root = curRoot(), path = b.closest("li")?.dataset.path, copy = b.dataset.w === "copy", err = $(".rv-err", d);
    d.setAttribute("aria-busy", "true"); err.textContent = "";
    try {
      const r = await post("/api/changes/after_undo", {chat: cid, id: w.id, ...(path ? {path} : {}), copy});
      if (S.cur?.id !== cid) return;
      announce(r.said); if (!r.restored.length && !Object.keys(r.beside).length) err.textContent = r.said;
      if (copy && r.beside[path]) openPreview(root, [...path.split("/").slice(0, -1), r.beside[path]].join("/"));
      else safe(() => pvRefresh(root, r.restored));
      clearTimeout(S.cur.pollT); poll();
    } catch (x) { err.textContent = T("rv.failed") + " " + x.message; }
    finally { d.removeAttribute("aria-busy"); }
  };
  note.append(d);
}
