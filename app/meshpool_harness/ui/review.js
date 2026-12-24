/* What a reply changed, in the words of each file (review_edits.py on the server): keep it all, put it all back, or put
   back one change. Opened from "5 files changed" under a reply, in a chat and in a code session alike. The edits are in
   the files already, so nothing here asks for an answer, and the conversation is never touched: Undo is for that.

   #rv holds one .rv-file for each file and one .rv-change for each change. Every put back can be undone in place, so
   none of them asks first. A code session keeps its own bar on top (which reply, the raw patch). */
const RV_SHOWN = 12;                                            // changes shown for one file before "Show the others"
const rvLast = () => (S.cur?.view?.turns || []).filter(t => (t.changed || []).length).at(-1)?.n ?? null;
function rvOpen(n, opener) {
  const was = S.rv?.cid === S.cur?.id && S.panel === "diff" ? S.rv.prev : S.panel;
  S.rv = {cid: S.cur?.id, prev: was === "diff" && chatMode() ? null : was, opener, focus: true, all: new Set()};
  S.diffTurn = n ?? (chatMode() ? rvLast() : null); S.diffUndone = null;
  togglePanel("diff", true);
}
function rvClose() {
  const r = S.rv || {}, n = S.diffTurn; S.rv = null;
  S.panel = r.prev && r.prev !== "diff" && panelSet().includes(r.prev) ? r.prev : null; store("panel", S.panel);
  flipLayout(() => { renderPanel(); renderTop(); });
  const back = r.opener?.isConnected ? r.opener : $(`#col [data-diff="${+n}"]`) || $("#input");
  back?.focus({preventScroll: true});
}
// Files a reply made and the person put back: gone from the folder, so no card and no entry under Artifacts leads there.
function rvGone() {
  const out = new Set();
  for (const t of S.cur?.view?.turns || []) for (const c of t.changed || []) { if (c.back && c.status === "added") out.add(c.path); else out.delete(c.path); }
  return out;
}

/* ---------- words ---------- */
function rvWhere(w) {
  const n = w.n, sheet = ltr(w.sheet || ""), k = w.type;
  if (k === "slide") return T("rv.slide", {n}) + (w.part ? T("rv.sep") + T("rv.part_" + w.part) : "") + (w.row ? T("rv.sep") + T("rv.row", {n: w.row}) : "") + (w.col ? T("rv.sep") + T("rv.column", {n: w.col}) : "");
  if (k === "table") return T("rv.table", {n}) + (w.row ? T("rv.sep") + T("rv.row", {n: w.row}) : "") + (w.col ? T("rv.sep") + T("rv.column", {n: w.col}) : "");
  if (k === "paragraph") return w.in ? T("rv.in_" + w.in) : w.what === "picture" ? T("rv.part_picture") : T("rv.paragraph", {n});
  if (k === "cell") return sheet + T("rv.sep") + ltr(w.ref);
  if (k === "row") return sheet + T("rv.sep") + T("rv.row", {n});
  if (k === "column") return sheet + T("rv.sep") + T("rv.column", {n: ltr(w.ref)});
  if (k === "rows" || k === "columns") return sheet + T("rv.sep") + T("rv." + k);
  if (k === "sheet") return w.was ? T("rv.sheet_name") : T("rv.sheet", {name: sheet});
  if (k === "chart" || k === "picture") return sheet + T("rv.sep") + T("rv.part_" + k);
  if (k === "comment") return (sheet ? sheet + T("rv.sep") + ltr(w.ref) + T("rv.sep") : "") + T(sheet ? "rv.comment_on" : "rv.comment");
  if (k === "setting") return (sheet ? sheet + T("rv.sep") : "") + T((sheet ? "rv.set_" : "rv.all_") + w.what);
  if (k === "lines") return w.to > w.from ? T("rv.lines", {a: w.from, b: w.to}) : T("rv.line", {n: w.from});
  return T("rv.look");
}
// The words that differ, marked in both texts; nothing is marked when most of it is new.
function rvMarks(a, b) {
  const cut = s => s.match(/[\p{L}\p{N}_]+|\s+|[^\p{L}\p{N}_\s]/gu) || [], x = cut(a), y = cut(b), n = x.length, m = y.length;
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
function rvText(c, code) {
  const w = c.where, a = c.before || "", b = c.after || "", cls = code ? " code" : "", dir = code ? "ltr" : "auto";
  const one = (k, html) => `<div class="rv-t ${k}${cls}"><span class="rv-l">${T(k === "old" ? "rv.before" : "rv.now")}</span><span class="rv-w" dir="${dir}">${html}</span></div>`;
  if (c.state === "put_back" && w.how && w.was) return `<div class="rv-t same">${T("rv.is_" + w.was)}</div>`;
  if (c.state === "put_back") return a && w.type !== "look" ? `<div class="rv-t same${cls}"><span class="rv-w" dir="${dir}">${esc(a)}</span></div>` : "";
  if (w.type === "look") return `<div class="rv-n">${T("rv.look_note")}</div>`;
  if (w.how && w.was && w.now) return `<div class="rv-t short"><del>${T("rv.is_" + w.was)}</del><span class="rv-arrow" aria-hidden="true">→</span><span class="sr">${T("rv.now")}: </span><ins>${T("rv.is_" + w.now)}</ins></div>` + (a || b ? rvText({...c, where: {type: w.type}}, code) : "");
  if (w.how && !a && !b) return `<div class="rv-n">${T("rv.how_" + w.how)}</div>`;
  if (w.was && w.type === "slide") return `<div class="rv-n">${T("rv.moved", {a: w.was, b: w.n})}</div>`;
  if (!a && !b) return `<div class="rv-n">${T("rv.no_words")}</div>`;
  if (a && b) {
    if (!code && a.length + b.length < 44 && !/\n/.test(a + b)) return `<div class="rv-t short"><del dir="auto">${esc(a)}</del><span class="rv-arrow" aria-hidden="true">→</span><span class="sr">${T("rv.now")}: </span><ins dir="auto">${esc(b)}</ins></div>`;
    const [x, y] = rvMarks(a, b);
    return one("old", x) + one("new", y);
  }
  if (!code && (a || b).length < 44 && !/\n/.test(a || b)) return `<div class="rv-t short"><span class="rv-l">${T(a ? "rv.removed" : "rv.added")}</span>${a ? `<del dir="auto">${esc(a)}</del>` : `<ins dir="auto">${esc(b)}</ins>`}</div>`;
  return `<div class="rv-t ${a ? "old" : "new"}${cls}"><span class="rv-l">${T(a ? "rv.removed" : "rv.added")}</span><span class="rv-w" dir="${dir}">${esc(a || b)}</span></div>`;
}

/* ---------- drawing ---------- */
const rvBtn = (act, label, name) => `<button class="btn rv-b" data-rv="${act}" aria-label="${esc(name)}">${esc(label)}</button>`;
function rvChange(f, c, fixed) {
  const at = rvWhere(c.where), back = c.state === "put_back", nm = ltr(f.path.split("/").pop());
  const spots = c.where.slides || c.where.sheets, under = c.where.under || c.title || (spots ? c.where.slides ? T(spots.length > 1 ? "rv.on_slides" : "rv.on_slide", {n: spots.join(T("rv.sep"))}) : spots.join(T("rv.sep")) : "");
  return `<li class="rv-change${back ? " back" : ""}" data-change="${esc(c.id)}"><div class="rv-h"><span class="rv-at"><span class="rv-where">${esc(at)}</span>${under ? `<span class="rv-under" dir="auto">${esc(under)}</span>` : ""}</span>${back ? `<span class="rv-done">${T("rv.is_back")}</span>` : ""}${fixed ? "" : back ? rvBtn("again", T("rv.undo"), T("rv.undo_named", {what: at, file: nm})) : rvBtn("back", T("rv.put_back"), T("rv.put_back_named", {what: at, file: nm}))}</div>${rvText(c, f.kind === "text")}<div class="rv-err"></div></li>`;
}
function rvFile(f, fixed) {
  const nm = f.path.split("/").pop(), dir = f.path.slice(0, -nm.length - 1), back = f.state === "put_back", n = f.changes.length + (f.more || 0);
  const all = S.rv?.all?.has(f.path), shown = all || n <= RV_SHOWN + 2 ? f.changes : f.changes.slice(0, RV_SHOWN), rest = f.changes.length - shown.length;
  const word = back ? T(f.status === "added" ? "rv.is_removed" : "rv.is_back") : f.status === "added" ? T("rv.file_new") : f.status === "deleted" ? T("rv.file_deleted") : n > 1 ? T("rv.changes", {n}) : n ? T("rv.change") : T("rv.file_changed");
  const whole = !fixed && !f.shared && (n !== 1 || f.more);
  const label = T(f.status === "added" ? "rv.remove_file" : f.status === "deleted" ? "rv.restore_file" : n ? "rv.put_back_file" : "rv.put_back");
  const open = !(back && f.status === "added") && !(f.status === "deleted" && !back);
  return `<section class="rv-file${back ? " back" : ""}" data-path="${esc(f.path)}"><div class="rv-fh"><span class="rv-i" aria-hidden="true">${{workbook: ICON.fsheet, deck: ICON.fdeck, document: ICON.fdoc}[f.kind] || ICON.files}</span><span class="rv-fn"><h3 title="${esc(f.path)}">${open ? `<button class="rv-open"><bdi>${esc(nm)}</bdi></button>` : `<bdi>${esc(nm)}</bdi>`}</h3><small>${dir ? `<bdi>${esc(dir)}</bdi> · ` : ""}<span class="${back ? "rv-done" : ""}">${word}</span></small></span>${whole ? back ? rvBtn("again", T("rv.undo"), T("rv.undo_file_named", {file: ltr(nm)})) : rvBtn("back", label, T(f.status === "added" ? "rv.remove_named" : "rv.put_back_file_named", {file: ltr(nm)})) : ""}</div><div class="rv-err">${f.shared ? T("rv.why_shared") : ""}</div>${shown.length ? `<ul class="rv-list">${shown.map(c => rvChange(f, c, fixed || f.shared)).join("")}</ul>` : ""}${rest ? `<button class="linkbtn rv-more">${T("rv.show_more", {n: rest})}</button>` : f.more ? `<div class="rv-n">${T("rv.more", {n: f.more})}</div>` : ""}</section>`;
}
function rvHead(d, fixed) {
  const files = d.files, n = files.length, back = files.every(f => f.state === "put_back" || f.shared);
  return `<div class="rv-top"><h2>${T(n === 1 ? "chat.file_changed" : "chat.files_changed", {n})}</h2><p>${T(d.note === "old" ? "rv.old" : fixed ? "rv.lead_all" : back ? "rv.all_back" : "rv.lead")}</p>${fixed ? "" : `<div class="rv-acts"><button class="btn primary" data-rv="keep_all">${T(back ? "panel.done" : "rv.keep_all")}</button>${back ? `<button class="btn" data-rv="again_all">${T("rv.undo")}</button>` : `<button class="btn" data-rv="back_all">${T("rv.back_all")}</button>`}</div>`}<div class="rv-err"></div></div>`;
}
async function rvDraw(host, turn) {
  const cid = S.cur.id, gen = panelGen($("#pbody")), focus = S.rv?.focus;
  if (S.rv) S.rv.focus = false;
  host.innerHTML = `<div id="rv" tabindex="-1" role="region" aria-label="${esc(T("panel.diff"))}"${turn != null ? ` data-turn="${turn}"` : ""}><div class="pnote" role="status">${T("rv.loading")}</div></div>`;
  const rv = $("#rv", host); if (focus) rv.focus({preventScroll: true});
  rv.addEventListener("keydown", e => { if (e.key === "Escape" && !$("#pop, #ctx, .scrim")) { e.preventDefault(); e.stopPropagation(); rvClose(); } });
  let d;
  try { d = await api(`/api/agent/${cid}/changes${turn != null ? "?turn=" + turn : ""}`); }
  catch (e) {
    if (panelStale($("#pbody"), gen)) return;
    if (turn != null && /No such turn/.test(e.message)) { diffTurnGone(null); renderPanel(); return; }   // undone elsewhere (the terminal)
    rv.innerHTML = `<div class="pnote">${esc(e.message)}</div>`; return;
  }
  if (panelStale($("#pbody"), gen)) return;
  d.files = d.files.filter(f => !pvBuildFile(f.path)).concat(d.files.every(f => pvBuildFile(f.path)) ? d.files : []);
  if (!d.files.length) { rv.innerHTML = `<div class="pnote">${esc(S.cur.view?.checkpoints_note || T(turn != null ? "rv.none_reply" : "rv.none_chat"))}</div>`; return; }
  const fixed = turn == null || d.note === "old", root = curRoot();
  rv.innerHTML = rvHead(d, fixed) + d.files.map(f => rvFile(f, fixed)).join("");
  const redraw = (p, sel) => {                                 // one file and the head, in place: the rest does not move
    const f = d.files.find(x => x.path === p), el = $(`.rv-file[data-path="${CSS.escape(p)}"]`, rv), had = el.contains(document.activeElement);
    el.outerHTML = rvFile(f, fixed);
    if (had || sel) { const now = $(`.rv-file[data-path="${CSS.escape(p)}"]`, rv); ((sel && $(sel, now)) || $("button", now) || rv).focus({preventScroll: true}); }
  };
  const head = () => { const had = $(".rv-top", rv).contains(document.activeElement); $(".rv-top", rv).outerHTML = rvHead(d, fixed); if (had) $('.rv-top [data-rv="keep_all"]', rv).focus({preventScroll: true}); };
  let busy = false;
  const go = async (path, change, again) => {
    if (busy) return;
    busy = true; rv.setAttribute("aria-busy", "true"); $$(".rv-err", rv).forEach(e => { if (!e.closest(".rv-file")?.querySelector(".rv-list li") || e.closest("li") || e.closest(".rv-top")) e.textContent = ""; });
    try {
      const r = await post(`/api/agent/${cid}/put_back`, {turn, ...(path ? {path} : {}), ...(change ? {change} : {}), again});
      const fresh = await api(`/api/agent/${cid}/changes?turn=${turn}`);
      if (S.cur?.id !== cid) return;
      rvAfter(turn, r, again);
      if (!rv.isConnected) return;
      for (const f of d.files) { const x = fresh.files.find(y => y.path === f.path); if (x) Object.assign(f, x); }
      const said = p => T("rv.why_" + (r.why?.[p] || "edited"));
      if (path) {
        redraw(path, change ? `[data-change="${CSS.escape(change)}"] .rv-b` : ".rv-fh .rv-b"); head();
        if (r.why?.[path]) { const at = $(`.rv-file[data-path="${CSS.escape(path)}"]`, rv), e = (change && $(`[data-change="${CSS.escape(change)}"] .rv-err`, at)) || $(".rv-err", at); e.textContent = said(path); }
      } else {
        d.files.forEach(f => redraw(f.path)); head();
        for (const p of r.kept || []) { const e = $(`.rv-file[data-path="${CSS.escape(p)}"] .rv-err`, rv); if (e) e.textContent = said(p); }
      }
      announce(r.kept?.length ? r.kept.map(p => `${ltr(p.split("/").pop())}: ${said(p)}`).join(" ") : T(again ? "rv.said_again" : "rv.said_back"));
    } catch (e) { if (rv.isConnected) $(".rv-top .rv-err", rv).textContent = T("rv.failed") + " " + errWords(e.message); }
    finally { busy = false; rv.removeAttribute("aria-busy"); }
  };
  rv.onclick = e => {
    const b = e.target.closest("button"); if (!b) return;
    const p = b.closest(".rv-file")?.dataset.path, c = b.closest(".rv-change")?.dataset.change, a = b.dataset.rv;
    if (b.classList.contains("rv-open")) openPreview(root, p);
    else if (b.classList.contains("rv-more")) { const k = $$(".rv-change", b.closest(".rv-file")).length; S.rv ||= {cid}; (S.rv.all ||= new Set()).add(p); redraw(p); $$(`.rv-file[data-path="${CSS.escape(p)}"] .rv-change`, rv)[k]?.querySelector("button")?.focus(); }
    else if (a === "keep_all") rvClose();
    else if (a === "back_all" || a === "again_all") go(null, null, a === "again_all");
    else if (a) go(p, c, a === "again");
  };
}
// The rest of the page after a put back: cards and Artifacts follow the files.
function rvAfter(turn, r, again) {
  const cur = S.cur, t = (cur.view?.turns || []).find(x => x.n === turn);
  for (const c of t?.changed || []) if (r.put_back.includes(c.path)) { if ((r.deleted || []).includes(c.path)) c.back = true; else if (again) { delete c.back; cur.gone?.delete(c.path); } }
  const foot = $(`#col [data-diff="${+turn}"]`)?.closest(".turnfoot"); if (foot) safe(() => pvTurnCards(cur, foot, turn));
  safe(() => pvRefresh(curRoot(), r.put_back));
}

/* ---------- the Changes tab ---------- */
async function panelDiff(body) {
  const turns = S.cur?.view?.turns || [], sel = S.diffTurn ?? (S.cur && chatMode() ? rvLast() : null), code = !chatMode();
  if (!S.cur || (!code && sel == null)) { body.innerHTML = `<div class="pnote">${T("rv.none_chat")}</div>`; return; }
  const patch = code && (store("diffView") || (sel == null ? "patch" : "plain")) === "patch", split = store("diffSplit") === "1";
  const gone = S.diffUndone && S.diffUndone.cid === S.cur.id && sel == null ? `<div class="pnote" id="dgone">${T("rv.undone")}</div>` : "";
  const bar = code ? `<div class="pbar"><select id="dturn" aria-label="${T("rv.which")}"><option value="">${T("rv.all")}</option>${turns.slice().reverse().map(t => `<option value="${t.n}" ${sel === t.n ? "selected" : ""}>${T("rv.reply", {n: t.n})}${t.title ? ": " + esc(clip(t.title, 50)) : ""}</option>`).join("")}</select>
    <button class="btn" id="dref" title="${T("composer.refresh")}" aria-label="${T("composer.refresh")}">${ICON.refresh}</button><button class="btn" id="dview" title="${T(patch ? "rv.view_plain_tip" : "rv.view_patch_tip")}">${T(patch ? "rv.view_plain" : "rv.view_patch")}</button>${patch ? `<button class="btn" id="dsplit" aria-pressed="${split}" title="${T("rv.split_tip")}">${T(split ? "rv.unified" : "rv.split")}</button>` : ""}${sel != null && (turns.find(t => t.n === sel)?.changed || []).length ? `<button class="btn danger" id="dundo">${ICON.undo} ${T("chat.undo")}</button>` : ""}</div>` : "";
  body.innerHTML = `${bar}${gone}<div id="dbody" class="pbody"><div class="pnote">${T("rv.loading")}</div></div>`;
  if (code) {
    const dt = $("#dturn"), dtTitle = () => { dt.title = dt.options[dt.selectedIndex]?.text || ""; }; dtTitle();   // a long reply title is cut by the narrow bar: the full text is in the tooltip
    dt.onchange = () => { S.diffTurn = dt.value ? +dt.value : null; S.diffUndone = null; renderPanel(); };
    $("#dref").onclick = renderPanel;
    $("#dview").onclick = () => { store("diffView", patch ? "plain" : "patch"); renderPanel(); $("#dview")?.focus(); };
    $("#dsplit")?.addEventListener("click", () => { store("diffSplit", split ? "0" : "1"); renderPanel(); });
    $("#dundo")?.addEventListener("click", () => undoTurn(sel));
  }
  if (!patch) return rvDraw($("#dbody"), sel);
  const gen = panelGen(body);
  try {
    const d = await api(`/api/agent/${S.cur.id}/diff${sel != null ? "?turn=" + sel : ""}`);
    if (panelStale(body, gen)) return;
    if (!d.files.length) { $("#dbody").innerHTML = `<div class="pnote">${esc(d.note || S.cur.view?.checkpoints_note || T(sel != null ? "rv.none_reply" : "rv.none_code"))}</div>`; return; }
    const add = d.files.reduce((a, f) => a + (f.add || 0), 0), del = d.files.reduce((a, f) => a + (f.del || 0), 0), n = d.files.length;
    $("#dbody").innerHTML = `<div class="pnote" style="padding:8px 12px">${T(n === 1 ? "chat.file_changed" : "chat.files_changed", {n})} · <span style="color:var(--add)">+${add}</span> <span style="color:var(--del)">−${del}</span></div>
      <ul class="flist">${d.files.map((f, i) => `<li data-i="${i}"><span class="badge ${esc(f.status)}">${esc(String(f.status)[0].toUpperCase())}</span><span class="p">${esc(String(f.path).replace(/^"|"$/g, ""))}</span><span class="a">+${f.add || 0}</span><span class="r">−${f.del || 0}</span></li>`).join("")}</ul>
      ${split ? `<div class="sbs-wrap" id="patch">${splitHTML(d.patch)}</div>` : `<pre class="patch" id="patch">${patchHTML(d.patch)}</pre>`}`;
    $$("#dbody .flist li").forEach(li => li.onclick = () => { const f = d.files[+li.dataset.i]; $(`#patch [data-file="${CSS.escape(f.path)}"]`)?.scrollIntoView({block: "start"}); });
  } catch (e) {
    if (panelStale(body, gen)) return;
    if (sel != null && /No such turn/.test(e.message)) { diffTurnGone(null); renderPanel(); return; }   // undone elsewhere (the terminal)
    $("#dbody").innerHTML = `<div class="pnote">${esc(e.message)}</div>`;
  }
}
