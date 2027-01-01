/* The app shell: sidebar (Chat and Code modes), top bar, search dialog, account menu, keyboard shortcuts.
   Loaded before app.js (which boots the app after every script is in); everything here runs from functions, never at
   load. The chat engine, the panels and Settings pages live in app.js, projects.js and settings.js. */
"use strict";

/* ---------- what the shell knows about the account (name, plan, counts for the dots) ---------- */
async function loadAccount() {
  try { S.acct = await api("/api/hub/account"); } catch (e) { S.acct = S.acct || null; }
  paintDots();
}
// After sign-in changes: the sidebar footer must not keep saying "Sign in" (M35).
async function refreshAccount() { await loadAccount(); paintAccount(); }
const firstName = () => S.acct?.first_name || "";
// The product name as people see it: always "meshpool", also in names that come from the server or an older chat
// ("Meshpool Work" and "meshpool Work" read "meshpool work").
const lowBrand = s => typeof s === "string" ? s.replace(/\b[Mm]eshpool (Code|Work|Auto)\b/g, (m, w) => "meshpool " + w.toLowerCase()).replace(/\bMeshpool Projects\b/g, "meshpool projects").replace(/\bMeshpool\b/g, "meshpool") : s;
// The dots that say "something needs you": on the Code button, on Scheduled, and on the toggle of a hidden sidebar.
function paintDots() {
  const a = S.acct || {}, code = $("#modeCode");
  if (code) {
    code.classList.toggle("waits", !!a.code_waiting);
    code.setAttribute("data-tip", T(a.code_waiting ? "shell.mode_code_waiting" : "shell.mode_code"));
    code.setAttribute("aria-label", T(a.code_waiting ? "shell.mode_code_waiting" : "shell.mode_code"));
  }
  const dot = $("#showSide .ndot"); if (dot) dot.hidden = !(a.chat_unread || a.code_waiting || a.code_unread);
}
const attention = () => { const a = S.acct || {}; return !!(a.chat_unread || a.code_waiting || a.code_unread); };

/* ================================== shell ================================== */
function shell() {
  $("#root").innerHTML = `
  <div class="app booting" id="app">
    <aside class="side" id="side" aria-label="${T("shell.sidebar")}">
     <div class="side-in">
      <div class="side-head">
        <button class="iconbtn" id="hideSide" data-tip="${T("shell.hide_sidebar")}" data-kbd="${MOD}B" data-tip-pos="below" aria-label="${T("shell.hide_sidebar")}">${ICON.side}</button>
        <span class="wm" id="wordmark"><img class="mlogo" src="${logoSrc()}" alt="meshpool" width="102" height="20"><span class="wmode" id="wmode"></span></span>

      </div>
      <span class="modesw" role="tablist" aria-label="${T("shell.mode")}">
          <button id="modeChat" role="tab" aria-label="${T("shell.mode_chat")}">${ICON.chat}<span>${T("shell.mode_chat")}</span></button>
          <button id="modeCode" role="tab" aria-label="${T("shell.mode_code")}">${ICON.codebr}<span>${T("shell.mode_code")}</span><i class="odot"></i></button>
        </span>
      <nav class="side-list" id="sideList" aria-label="${T("shell.chats_pages")}"></nav>
      <button class="updbar" id="updBar" hidden></button>
      <div class="side-foot">
        <button class="acct" id="acctBtn" aria-label="${T("shell.settings")}" data-tip="${T("shell.settings")}" data-tip-pos="above">${ICON.gear}<span class="an">${T("shell.settings")}</span><span class="ap" id="acctPlan"></span></button>
        <button class="iconbtn" id="footBtn" aria-label="Get apps and command line tool"></button>
        <span class="kdot" id="kdot" hidden></span>
      </div>
     </div>
    </aside>
    <main class="main" id="main">
      <div class="topbar" id="topbar"></div>
      <div class="conv" id="conv" tabindex="-1"><div class="col" id="col"></div></div>
      <div class="composer-wrap">
        <div class="sugg" id="sugg" hidden></div>
        <div class="composer" id="composer">
          <div class="attach-row" id="attachRow"></div>
          <label class="sr" for="input">${T("shell.message")}</label>
          <textarea id="input" dir="auto" rows="1" placeholder="Message meshpool"></textarea>
          <div class="cbar" id="cbar"></div>
          <input type="file" id="fileIn" multiple hidden>
        </div>
        <div class="selrow" id="selrow"></div>
        <div class="risknote" id="riskNote" role="alert" hidden></div>
        <div class="hintline" id="hintline"><span class="hl-status" id="statusSlot"></span><span class="hl-hint" id="hintTxt"></span></div>
      </div>
      <div class="homebelow" id="homeBelow"></div>
    </main>
    <aside class="panel" id="panel" aria-label="Side panel" ${S.panel ? "" : "hidden"}><div class="ptabs" id="ptabs"></div><div class="pbody" id="pbody"></div></aside>
  </div>`;
  $("#updBar").onclick = e => e.currentTarget.dataset.act === "apply" ? applyUpdate() : openSettings("about");
  $("#hideSide").onclick = toggleSide;
  $("#modeChat").onclick = () => setAppMode3("chat");
  $("#modeCode").onclick = () => setAppMode3("code");
  $("#acctBtn").onclick = () => openSettings(S.acct && !S.acct.key_set ? "general" : "profile");
  $("#footBtn").onclick = e => appsMenu(e);
  bindSide();
  setupComposer();
  setupPanes();
  document.addEventListener("keydown", globalKeys);
  // Keyboard or pointer: a field reached with Tab shows a focus ring that a click into it does not (.kbdnav in shell.css).
  document.addEventListener("keydown", e => { if (e.key === "Tab") document.documentElement.classList.add("kbdnav"); }, true);
  document.addEventListener("pointerdown", () => document.documentElement.classList.remove("kbdnav"), true);
  if (store("sidehidden")) $("#app").classList.add("noside");
  else if (store("sidehidden") === null && innerWidth > 760 && innerWidth <= 900) $("#app").classList.add("noside");   // M38: a tablet-width window starts with the sidebar closed; the sidebar button opens it
  $("#app").classList.toggle("steps", !!S.steps);
  syncMode();
  let wasNarrow = narrow();
  addEventListener("resize", () => { if (narrow() !== wasNarrow) { wasNarrow = narrow(); $("#app").classList.remove("sideopen"); renderTop(); } });
  document.addEventListener("mousedown", e => {                    // a press beside a sidebar or panel that lies over the chat closes it
    if (e.target.closest(".side, #showSide, #ctx, #pop, .mem-pop, .scrim")) return;
    if ($("#app").classList.contains("sideopen")) return toggleSide();
    if (!overChat() || !e.target.closest("#app") || e.target.closest(".panel, .pvp")) return;
    togglePanel(S.panel);
    // The chat was inert, so the press did not find what is under it. What a person sees and presses there still gets it.
    const at = ev => document.elementFromPoint(ev.clientX, ev.clientY)?.closest("textarea, input, button, a[href], summary, [contenteditable=true]"), it = !e.button && at(e);
    if (!it || it.id === "panelBtn") return;      // that button closes the panel: done
    e.preventDefault(); it.focus({preventScroll: true});
    if (it.id !== "input") document.addEventListener("mouseup", ev => { if (at(ev) === it) it.click(); }, {once: true});
  });
  for (const [el, a] of [[$("#app"), "class"], [$("#panel"), "hidden"]]) new MutationObserver(() => syncOver()).observe(el, {attributes: true, attributeFilter: [a]});
}
const narrow = () => innerWidth <= 760;
function setAppMode() { /* kept for old test scripts: the shell has Chat and Code modes now (setAppMode3) */ }
const GIT_WORD = {"??": "New", "A": "Added", "M": "Changed", "D": "Removed", "R": "Renamed", "AM": "Added", "MM": "Changed", "U": "Conflict", "UU": "Conflict"};
function syncMode() {
  const code = S.mode === "code", a = $("#app"); if (!a) return;
  a.classList.toggle("mode-code", code);
  $("#modeChat")?.setAttribute("aria-selected", String(!code)); $("#modeCode")?.setAttribute("aria-selected", String(code));
  const wm = $("#wmode"); if (wm) wm.textContent = code ? T("shell.mode_code") : "";
  const fb = $("#footBtn"); if (fb) { fb.innerHTML = ICON.dl; fb.setAttribute("data-tip", T("shell.apps")); fb.setAttribute("data-tip-pos", "above"); fb.setAttribute("aria-label", T("shell.apps")); }
}
// Chat and Code are two views of the same chats: a code session works in a real folder or GitHub workspace.
function setAppMode3(m) {
  if (S.mode === m) { if (S.view === "page") newThread(); return; }
  S.mode = m; store("appmode", m); syncMode();
  const kind = S.cur && (S.cur.view?.kind === "code" && !S.cur.view?.scratch ? "code" : "chat");
  if (S.view === "page" || !S.cur || kind !== m) newThread(); else { renderSide(); renderBar(); }
}
const isCodeThread = t => t && t.kind === "code" && !t.scratch && t.code_mode !== false;   // code_mode false: a chat in a folder, never started from the Code tab
function toggleSteps() {
  S.steps = !S.steps; store("steps", S.steps);
  $("#app").classList.toggle("steps", S.steps);
  $$("#col .work").forEach(d => d.open = S.steps || !d.dataset.done || !!$(".appr:not(.done)", d));   // never fold away a pending approval
  $$("#col .think details").forEach(d => d.open = S.steps);
  renderTop(); toast(S.steps ? "Showing every step" : "Steps are folded; click one to open it");
}
function toggleSide() {
  const a = $("#app");
  if (a.classList.contains("autoside")) { S.keepSide = true; flipLayout(() => { a.classList.remove("autoside"); paneLayout(); renderTop(); }); return; }
  if (narrow()) { syncOver(!a.classList.toggle("sideopen")); return; }
  flipLayout(() => { a.classList.toggle("noside"); store("sidehidden", a.classList.contains("noside")); paneLayout(); renderTop(); });
}
// The shortcuts, on a sheet of their own: Ctrl or Cmd and / opens and closes it.
function showKeys() {
  const was = $("#keysDlg"); if (was) return byeScrim(was);
  if ($(".scrim") || $("#onb")) return;
  const back = document.activeElement, sc = document.createElement("div"); sc.className = "scrim dlg-scrim"; sc.id = "keysDlg";
  sc.innerHTML = `<div class="dlg" role="dialog" aria-modal="true" aria-labelledby="keysH"><h3 id="keysH">${T("shell.keys")}</h3>${keysHTML()}<div class="row"><button class="btn primary" id="keysOk">${T("panel.done")}</button></div></div>`;
  document.body.appendChild(sc);
  const close = () => { byeScrim(sc); back?.focus?.({preventScroll: true}); };
  sc.addEventListener("mousedown", e => { if (e.target === sc) close(); });
  sc.addEventListener("keydown", e => { if (e.key === "Escape") { e.stopPropagation(); close(); } });
  $("#keysOk", sc).onclick = close; $("#keysOk", sc).focus();
}
function globalKeys(e) {
  const m = isMac ? e.metaKey : e.ctrlKey;
  // Esc: only with nothing open does it stop the running task, and only if the setting says so (escstop). A held key, or
  // one that something used already (the terminal, a field that went away), does neither.
  if (e.key === "Escape" && !e.repeat && !e.isComposing && !e.defaultPrevented && e.target.isConnected && !e.target.closest(".xterm")) {
    const f = e.target.closest("input, textarea, select, [contenteditable=true]"), other = f && f.id !== "input";
    if (other && (f.value || f.isContentEditable) && !$("#ctx, #pop, #srch, .scrim, .mem-pop, .routemenu")) return;      // what is typed there stays
    // the panel beside the chat covers nothing: pressed in the message box, Esc stops the task and leaves the panel open
    const stops = !other && cfg().busy && store("escstop") !== "off", over = $("#ctx, #pop, #srch, .scrim, #onb:not([hidden]), .mem-pop, .routemenu") || narrow();
    if (stops && f && !over) { e.preventDefault(); stopNow(); }
    else if (escClose()) e.preventDefault();
    else if (stops) { e.preventDefault(); stopNow(); }
  }
  // Typing on a button beside the message box (where Esc leaves the keyboard), or in a chat with the keyboard nowhere (a
  // choice redrew its button), is writing: the letter goes into the box.
  if (e.key.length === 1 && e.key !== " " && !m && !e.ctrlKey && !e.metaKey && !e.altKey && !e.defaultPrevented && (e.target.closest?.("#composer button") || (e.target === document.body && S.view === "chat")) && !$("#ctx, #pop, #srch, .scrim, .mem-pop, .routemenu, #onb:not([hidden])")) toBox();
  if (!m) return;
  if (!isMac && e.target?.closest?.(".xterm")) return;      // Ctrl+K, Ctrl+U, Ctrl+E... belong to the shell in the Terminal tab
  const k = keyOf(e);
  if (k === "n" && !e.shiftKey) { e.preventDefault(); if (overChat()) escClose(); newThread(); }
  else if (k === "k") { e.preventDefault(); leaveSettings(() => openSearch()); }
  else if (k === "," || (k === "," && e.shiftKey)) { e.preventDefault(); leaveSettings(() => openSettings()); }
  else if (k === "/") { e.preventDefault(); showKeys(); }
  else if (k === "b") { e.preventDefault(); toggleSide(); }
  else if (k === "u" && !e.shiftKey && $("#fileIn") && !$(".scrim")) { e.preventDefault(); $("#fileIn").click(); }
  else if (k === "d" && e.shiftKey) { e.preventDefault(); togglePanel("diff"); }
  else if (k === "j") { e.preventDefault(); togglePanel("term"); }
  else if (k === "e") { e.preventDefault(); toggleSteps(); }
  else if (k === ".") { e.preventDefault(); if (S.view === "chat") togglePanel(S.panel || panelSet()[0], !S.panel); }
}

/* ================================== data loads ================================== */
async function loadSettings() { S.settings = await api("/api/settings"); accessWords(); const k = $("#kdot"); if (k) k.className = "kdot" + (S.settings.ready ? " ok" : ""); }
async function loadModels(refresh) {
  try { S.models = await api("/api/models" + (refresh ? "?refresh=1" : "")); } catch (e) { S.models = {models: [], favorites: [], default: "", error: e.message}; }
  if (!S.draft.model) S.draft.model = S.models.default;
}
// The Refresh button: a list that could not be read again stays as it was, and says so. (A new key or address reads it with
// loadModels, where the old list would be another service's.)
async function refreshModels() {
  const was = S.models; await loadModels(true);
  if (S.models.error && !S.models.models?.length && was?.models?.length) { S.models = was; toast(T("set.models_kept"), 6000); }
}
async function loadProjects() { const r = await api("/api/projects"); S.projects = r.projects; S.defaultProject = r.default; }
async function loadPj() { try { S.pj = (await api("/api/pj")).projects; } catch (e) { S.pj = S.pj || []; } }
// Settings > Permissions: add a folder to the list Meshpool may open (a project's linked folder does not need this).
// opts.project: the folder also becomes a project (pinned in the sidebar, in the project picker), and new chats start
// in it. opts.noHome: the in-app picker never offers the whole home folder as its default. Returns the answer, or null.
async function pickProject(opts = {}) {
  try {
    const as = opts.project ? {project: true} : {};
    let r = await post("/api/projects", {action: "pick", ...as});
    if (r.no_picker) { const path = await browseFolder("", {noHome: !!opts.noHome}); if (!path) return null; r = await post("/api/projects", {action: "add", path, ...as}); }
    S.projects = r.projects;
    if (r.pid) { await loadPj(); rememberWhere({pid: r.pid}); }
    renderSide();
    if (r.note) toast(r.note, 10000);                    // a folder that can only be read: said now, not after the work
    return r;
  } catch (e) { toast(e.message); return null; }
}
// Where new chats start, kept across reloads: in Work, the project the last new chat was in (a folder picked in
// onboarding or with "Add a folder" is a project); in Code, the folder or repository the last session used. A one-off
// "Work in a folder" chat is not remembered: the next chat gets its own folder again. A deleted project, or a folder
// no longer in the list, is not used.
function rememberWhere(w) { const code = S.mode === "code"; store("where_" + (code ? "code" : "chat"), {project: code ? w.project || "" : "", pid: code ? "" : w.pid || ""}); }
function lastWhere() {
  const w = store("where_" + (S.mode === "code" ? "code" : "chat")) || {};
  if (w.pid && (S.pj || []).some(p => p.id === w.pid && !p.link?.missing)) return {project: "", pid: w.pid};
  if (w.project && (S.projects || []).some(p => p.path === w.project && p.exists !== false)) return {project: w.project, pid: ""};
  return {project: "", pid: ""};
}
// The sidebar's "Add a folder": the folder becomes a project and the next new chat works in it.
async function addFolderProject() {
  const r = await pickProject({project: true, noHome: true});
  if (!r || !r.pid) return;
  const p = S.pj.find(x => x.id === r.pid);
  newThread({last: true});
  toast(`${p ? p.name : "The folder"} is in the sidebar. New chats work in it.`, 4000);
}
async function loadThreads() {
  const pg = await api(`/api/agent?limit=${S.threadLimit || 300}`);        // P-07: the newest chats; "Load more" widens the window
  const was = new Map((S.threads || []).map(t => [t.id, t.state]));        // read after the wait: two lists asked for at once would both say "Finished"
  S.threads = pg.sessions; S.threadsMore = !!pg.more; S.threadsTotal = pg.total || S.threads.length;
  for (const t of S.threads) {
    const w = was.get(t.id);
    if (w === "working" && t.state === "waiting") window.notifyEvent?.("wait", t);
    else if (["working", "waiting"].includes(w) && !["working", "waiting"].includes(t.state)) window.notifyEvent?.("done", t);
    if (t.unread && S.cur?.id === t.id && S.view === "chat") { t.unread = false; post(`/api/threads/${t.id}`, {action: "seen"}).catch(() => {}); }   // the chat in front of you is read
  }
  renderSide();
  if (!S.acctT || Date.now() - S.acctT > 8000) { S.acctT = Date.now(); loadAccount(); }
  const t = S.cur?.view && S.threads.find(x => x.id === S.cur.id);
  if (t && t.title && t.title !== S.cur.view.title && !$("#ttl[contenteditable=true]")) { S.cur.view.title = t.title; renderTop(); }
}
// One agent for people: meshpool. The other engines stay in S.allHarnesses (sign-in rows, chats that already use one) and show
// in the pickers only in developer mode (mp_dev). Anyone who had picked another engine is moved to meshpool.
const userAgent = h => /^meshpool/.test(h.id);
async function loadHarnesses() {
  const r = await api("/api/harnesses");
  S.allHarnesses = (r.harnesses || []).map(h => ({...h, name: h.id === "meshpool-auto" ? "meshpool" : lowBrand(h.name)}));
  S.harnesses = localStorage.getItem("mp_dev") === "1" ? S.allHarnesses : S.allHarnesses.filter(userAgent);
  if (localStorage.getItem("mp_dev") !== "1") {
    const d = store("harness_default"); if (d && !/^meshpool/.test(d)) store("harness_default", null);
    if (S.draft && S.draft.harness && !/^meshpool/.test(S.draft.harness)) S.draft.harness = "meshpool-auto";
  }
  S.defaults = r.defaults; S.hInfo = r;
}
async function loadSkills() { try { const r = await api("/api/skills"); S.skills = r.skills; S.skillProblems = r.problems || []; } catch (e) { S.skills = []; S.skillProblems = []; } }
const harness = id => (S.allHarnesses || S.harnesses).find(h => h.id === id) || S.harnesses[0] || {id: "meshpool-code", name: "meshpool code", models: "meshpool"};
// ChatGPT sign-in runs Codex's login, which the installed app does not carry (server: codex row has `unsupported`)
const chatgptSignInGone = () => { const c = (S.allHarnesses || S.harnesses || []).find(h => h.id === "codex"); return !!(c && c.unsupported) && !S.settings?.signed_in?.chatgpt; };
// A chat with no folder works in a private one named by an id ("4b96a5bcf150", project_store.new_scratch): people see the
// chat's title instead, never the id.
const OWN_DIR = /[\\/]chats[\\/][0-9a-f]{12}[\\/]*$/;
const ownDirName = p => { const v = S.cur?.view, t = v?.workdir === p ? v : (S.threads || []).find(x => x.workdir === p); return t?.title ? clip(t.title, 60) : T('shell.own_folder'); };
const projName = p => (S.projects.find(x => x.path === p) || {}).name || (OWN_DIR.test(p || "") ? ownDirName(p) : (p || "").split(/[\\/]/).filter(Boolean).pop()) || p;
const fileAt = (root, path) => OWN_DIR.test(root || "") ? path : root + "/" + path;      // where a file is, for a tooltip

/* ================================== sidebar ================================== */
const NAV = {
  // Work keeps four pages in sight; the rest are one click away under More (polish brief, Phase 3: F17).
  chat: [["new", T("shell.new"), "compose"], ["search", T("shell.search"), "search"], ["projects", T("shell.projects"), "stack"], ["artifacts", T("shell.artifacts"), "cube"], ["more", T("shell.more"), "more"]],
  code: [["new", T("shell.new"), "compose"], ["search", T("shell.search"), "search"], ["artifacts", T("shell.artifacts"), "cube"], ["plugins", T("shell.plugins"), "plug"], ["more", T("shell.more"), "more"]],
};
// A chat's state as the sidebar draws it: running (a pool blue dot that fades), waiting for you (amber), finished and unread (pool blue).
const stateOf = t => t.state === "working" ? "run" : t.state === "waiting" || t.cut ? "wait" : t.unread && !(S.cur?.id === t.id && S.view === "chat") ? "done" : "";
const pinnedPj = () => S.pj.filter(p => p.pinned).sort((a, z) => (z.updated || 0) - (a.updated || 0));
const chatList = () => S.threads.filter(t => !t.archived && !S.pendingDelete?.has(t.id)).sort((a, z) => (Number(z.updated) || 0) - (Number(a.updated) || 0));
// The fixed rows, and the open page's own row above More when it has none there: whatever opened the page (More, Settings,
// a chat), the sidebar shows its name lit, the same name in Chat and in Code.
function navRows() {
  const rows = NAV[S.mode === "code" ? "code" : "chat"], at = S.view === "page" ? S.page : "";
  if (!at || rows.some(r => r[0] === at)) return rows;
  const own = [...NAV.chat, ...MORE_PAGES.chat, ...NAV.code, ...MORE_PAGES.code].find(r => r[0] === at);
  return own ? [...rows.slice(0, -1), own, rows[rows.length - 1]] : rows;
}
function navHTML() {
  const a = S.acct || {}, rows = navRows();
  return `<div class="nav">${rows.map(([id, label, ic]) => {
    const on = id !== "new" && S.view === "page" && S.page === id;   // "New" is an action, never drawn as the current page
    const dot = (id === "scheduled" || id === "more" && !rows.some(r => r[0] === "scheduled")) && a.scheduled_unread ? `<i class="bdot" aria-label="Unread"></i>` : "";
    return `<button class="nv ${on ? "on" : ""}"${on ? ` aria-current="page"` : ""} data-nv="${id}" ${id === "new" ? `id="newThread"` : ""} ${id === "search" ? `id="navSearch" data-kbd="${MOD}K"` : ""} ${id === "new" ? `data-kbd="${MOD}N"` : ""}>${ICON[ic]}<span>${label}</span>${dot}${id === "artifacts" ? `<span class="nvplus" data-nv-add="artifacts" aria-hidden="true">${ICON.plus}</span>` : ""}</button>`;
  }).join("")}</div>`;
}
// On the home page the message box is in the middle; in a chat it is at the bottom. It glides between the two.
function homeMove(a, home) {
  if (a.classList.contains("homeview") === home) return;
  const w = $(".composer-wrap"), was = w?.offsetHeight ? w.getBoundingClientRect().top : null;
  a.classList.toggle("homeview", home);
  if (home || was == null || !S.booted || lessMotion() || !w.offsetHeight || !w.animate) return;
  const by = was - w.getBoundingClientRect().top;
  if (Math.abs(by) > 4) w.animate([{transform: `translateY(${by}px)`}, {transform: "none"}], {duration: 240, easing: "cubic-bezier(.2,.8,.2,1)"});
}
// The day a chat was last used in, as the chat list groups them. Days are the reader's own, not 24-hour steps.
function dayGroup(t) {
  const at = (Number(t.updated) || 0) * 1000, d = new Date(); d.setHours(0, 0, 0, 0);
  const back = Math.round((d - new Date(at).setHours(0, 0, 0, 0)) / 864e5);
  return back <= 0 ? "today" : back === 1 ? "yesterday" : back <= 7 ? "week" : back <= 30 ? "month" : "older";
}
function recentsHTML(list) {
  let last = "";
  const groups = new Set(list.map(dayGroup));
  return list.map(t => { const g = dayGroup(t), head = groups.size > 1 && g !== last ? `<li class="tday" role="presentation">${T("shell.day_" + g)}</li>` : ""; last = g; return head + thHTML(t, {}); }).join("");
}
const secHead = (k, label, extra = "") => `<div class="sec"><button class="sechd" data-sec="${k}" aria-expanded="${!S.collapsed.has(k)}"><span>${label}</span><span class="chev">${ICON.chev}</span></button><span class="sp"></span>${extra}</div>`;
// A project lists all its chats, Chat or Code: one started on the project's page and routed to Code is still its chat.
function pjRowHTML(p, threads) {
  const open = S.pjOpen.has(p.id), mine = threads.filter(t => t.project_id === p.id);
  const unread = mine.some(t => stateOf(t) === "done");
  const rows = open ? `<ul class="threads sub">${mine.slice(0, 6).map(t => thHTML(t)).join("")}${mine.length > 6 ? `<li class="vall" data-vall="${esc(p.id)}" tabindex="0">View all</li>` : ""}${!mine.length ? `<li class="vall none">No chats yet</li>` : ""}</ul>` : "";
  return `<li class="th pr ${S.view === "project" && S.pjId === p.id ? "on" : ""}" data-pid="${esc(p.id)}" data-nav tabindex="0" title="${esc(p.name)}"><span class="pi" data-ptog="${esc(p.id)}">${ICON.stack}</span><span class="tt" dir="auto">${esc(p.name)}</span><span class="end">${unread ? `<span class="dot done"></span>` : `<span class="dot"></span>`}<button class="iconbtn more" data-pmenu="${esc(p.id)}" aria-label="Options for ${esc(p.name)}" aria-haspopup="menu">${ICON.more}</button></span></li>${rows}`;
}
const PR_LABEL = {open: "Open", draft: "Draft", merged: "Merged", closed: "Closed"};
function thHTML(t, o = {}) {
  const st = stateOf(t), code = isCodeThread(t);
  const pj = t.project_id && S.pj.find(p => p.id === t.project_id);
  const icons = code ? `${t.pr ? `<span class="si pr" data-prtip="${esc(t.id)}" aria-label="Pull request #${t.pr.number}">${ICON.pr}</span>` : ""}${isMgd(t.workdir) ? `<span class="si" title="GitHub workspace">${ICON.cloud}</span>` : ""}` : "";   // waiting shows as the row's one amber dot, not a second warning icon
  return `<li class="th ${S.view === "chat" && S.cur?.id === t.id ? "on" : ""}" data-id="${esc(t.id)}" data-nav role="link" ${S.view === "chat" && S.cur?.id === t.id ? 'aria-current="page" ' : ""}tabindex="0" title="${esc(t.title + (pj ? " · " + pj.name : ""))}">${t.scheduled ? `<span class="pi bolt" title="Started by a scheduled task">${ICON.scheduled}</span>` : ""}<span class="tt" dir="auto">${esc(t.title)}${false && pj ? `<small class="tf">${esc(pj.name)}</small>` : ""}</span><span class="end">${icons}${dotHTML(st, t.cut)}<button class="iconbtn more" data-tmenu="${esc(t.id)}" aria-label="Options for ${esc(t.title)}" aria-haspopup="menu">${ICON.more}</button></span></li>`;
}

/* Code sessions grouped by folder: the folder with the newest activity first, pinned sessions on top, each folder
   collapsible (remembered), with its own "new session" button and a dot when something in it needs you. */
function codeGroupsHTML(list) {
  const pinned = list.filter(t => t.pinned), rest = list.filter(t => !t.pinned);
  const groups = new Map();
  for (const t of rest) { const k = t.workdir || ""; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(t); }
  const rows = [...groups.entries()].map(([k, ts]) => ({k, ts, at: Math.max(...ts.map(t => Number(t.updated) || 0))})).sort((a, z) => z.at - a.at);
  const curDir = S.cur?.view?.workdir || "";
  let out = pinned.length ? `<div class="cgl">Pinned</div><ul class="threads">${pinned.map(t => thHTML(t)).join("")}</ul>` : "";
  S.cgAll = S.cgAll || new Set();
  for (const g of rows) {
    const key = "cg:" + g.k, shut = S.collapsed.has(key) && g.k !== curDir, name = g.k ? projName(g.k) : "No folder";
    const wait = g.ts.some(t => t.state === "waiting"), run = g.ts.some(t => t.state === "working");
    const many = g.ts.length > 6 && !S.cgAll.has(g.k) && !(S.codeQ || "").trim();
    out += `<div class="cg ${shut ? "shut" : ""}"><button class="cghd" data-cgtog="${esc(g.k)}" aria-expanded="${!shut}" title="${esc(g.k || "Sessions without a folder")}"><span class="chev">${ICON.chev}</span><span class="cgn">${esc(name)}</span><span class="cnt">${g.ts.length}</span>${wait ? `<i class="cgdot wait" aria-label="Waiting for you"></i>` : run ? `<i class="cgdot run" aria-label="Running"></i>` : ""}</button>${g.k ? `<button class="iconbtn cgnew" data-cgnew="${esc(g.k)}" data-tip="New session in ${esc(name)}" aria-label="New session in ${esc(name)}">${ICON.plus}</button>` : ""}</div>`
      + (shut ? "" : `<ul class="threads sub cgl2">${(many ? g.ts.slice(0, 6) : g.ts).map(t => thHTML(t)).join("")}${many ? `<li class="vall" data-cgmore="${esc(g.k)}" tabindex="0">Show ${g.ts.length - 6} more</li>` : ""}</ul>`);
  }
  return out;
}
// The row's mark, with its meaning in words. A job that ended because the app closed waits for you like a question does.
const dotHTML = (st, cut) => `<span class="dot ${st}"${st ? ` role="img" aria-label="${T(cut && st === "wait" ? "shell.dot_cut" : "shell.dot_" + st)}" title="${T(cut && st === "wait" ? "shell.dot_cut" : "shell.dot_" + st)}"` : ""}></span>`;
// Chats that wait for an answer, by name of what they need, not only by the colour of a dot: a click opens the first.
const waitRow = (ts, key) => ts.length ? `<button class="cwait" data-waits="${esc(ts[0].id)}" title="${esc(ts.map(t => t.title).join(", "))}"><span class="dot wait"></span>${T(key, {n: ts.length})}</button>` : "";
// The list is one stop for Tab: the open chat, the row with the focus, or the first. The arrow keys move between the
// rows, and Shift+F10 or the menu key opens a row's menu (each of 40 rows was two stops of its own).
function sideStops(el, at) {
  const rows = $$(".th[data-nav]", el); if (!rows.length) return;
  const a = document.activeElement, stop = at || (rows.includes(a) ? a : null) || rows.find(r => r.classList.contains("on")) || rows[0];
  for (const r of rows) { r.tabIndex = r === stop ? 0 : -1; const m = $(".more", r); if (m) m.tabIndex = -1; }
}
function renderSide() {
  const el = $("#sideList"); if (!el) return;
  if (S.renaming) return;                              // never rebuild the list under a name being typed
  S.pjOpen = S.pjOpen || new Set(store("pj_open") || []);
  const code = S.mode === "code";
  const all = chatList();
  const mine = all.filter(t => code ? isCodeThread(t) : !isCodeThread(t));
  const open = k => !S.collapsed.has(k);
  let html = navHTML();
  if (code) {
    const fl = S.codeFilter || "all", by = store("code_group") || "folder", q = (S.codeQ || "").trim().toLowerCase();
    const list = mine.filter(t => (fl === "all" || (fl === "waiting" && t.state === "waiting") || (fl === "unread" && t.unread) || (fl === "pr" && t.pr))
      && (!q || (t.title + " " + projName(t.workdir || "")).toLowerCase().includes(q)));
    const tools = `<button class="iconbtn flt ${S.codeFind || q ? "on" : ""}" id="codeFind" data-tip="Search sessions" aria-label="Search sessions">${ICON.search}</button><button class="iconbtn flt ${fl !== "all" || by !== "folder" ? "on" : ""}" id="codeFilter" data-tip="Group and filter" aria-label="Group and filter sessions">${ICON.filter}</button>`;
    const waiting = mine.filter(t => t.state === "waiting");
    html += (waiting.length && fl !== "waiting" ? `<button class="cwait" data-cfilter="waiting"><span class="dot wait"></span>${T("shell.waiting", {n: waiting.length})}</button>` : "")
      + waitRow(all.filter(t => t.state === "waiting" && !isCodeThread(t)), "shell.waiting_in_chat")
      + secHead("recents", by === "folder" ? T("shell.sessions_by_folder") : T("shell.recents"), tools)
      + (S.codeFind || q ? `<div class="cfind"><input id="codeQ" value="${esc(S.codeQ || "")}" placeholder="Search sessions" aria-label="Search sessions" autocomplete="off" spellcheck="false"></div>` : "");
    if (open("recents")) html += list.length ? (by === "folder" ? codeGroupsHTML(list) : `<ul class="threads">${list.map(t => thHTML(t)).join("")}</ul>`)
      : `<div class="empty-side">${mine.length ? T("shell.nothing_matches") : T("shell.no_sessions")}</div>`;
  } else {
    const pjs = pinnedPj(), inPj = new Set(pjs.map(p => p.id).filter(id => S.pjOpen.has(id) && open("pinned")));
    const underPj = t => !!t.project_id && inPj.has(t.project_id);   // in sight under its open project: not again below. Every other chat is in the list, whatever folder it works in
    const pinnedChats = mine.filter(t => t.pinned && !underPj(t)), rest = mine.filter(t => !t.pinned && !underPj(t));
    if (pjs.length || pinnedChats.length) {
      html += secHead("pinned", T("shell.pinned"));
      // a project's row lists all its chats, Code sessions too: a question Auto turned into a Code session stays under it
      if (open("pinned")) html += `<ul class="threads prj">${pjs.map(p => pjRowHTML(p, all)).join("")}${pinnedChats.map(t => thHTML(t, {})).join("")}</ul>`;
    }
    html += `<button class="linkbtn addfolder" id="sideAddFolder" title="${T("shell.folder_tip")}">${ICON.folder}<span>${T("shell.add_a_folder")}</span></button>`;
    html += waitRow(all.filter(t => t.state === "waiting" && !(S.view === "chat" && S.cur?.id === t.id)), "shell.waiting") + secHead("recents", T("shell.recents"));
    if (open("recents")) html += rest.length ? `<ul class="threads">${recentsHTML(S.allRecents ? rest : rest.slice(0, 40))}</ul>${rest.length > 40 ? `<button class="linkbtn moreproj" id="moreRecents">${S.allRecents ? T("shell.show_fewer") : T("shell.show_all", {n: rest.length})}</button>` : ""}` : `<div class="empty-side">${all.some(t => !isCodeThread(t) || t.project_id) ? T("shell.all_above") : T("shell.no_chats")}</div>`;   // the start-one hint only when there are no chats at all (priya018)
  }
  const arch = S.threads.filter(t => t.archived && (code ? isCodeThread(t) : !isCodeThread(t)));
  if (arch.length) {
    html += `<div class="sec"><button class="sechd" id="togArch" aria-expanded="${!!S.showArchived}"><span>Archived</span><span class="cnt">${arch.length}</span><span class="chev">${ICON.chev}</span></button></div>`;
    if (S.showArchived) html += `<ul class="threads">${arch.map(t => thHTML(t, {})).join("")}</ul>`;
  }
  if (S.threadsMore) html += `<button class="linkbtn moreproj" id="moreThreads">Load more chats (${Math.max(0, (S.threadsTotal || 0) - S.threads.length)} older)</button>`;
  // Rewriting identical HTML drops hover, eats a click that lands mid-rewrite, and flickers: skip it. When only the status
  // dots changed, patch them in place.
  if (el._html === html) return;
  const shape = html.replace(/<span class="dot[^>]*>/g, "").replace(/class="th[^"]*"/g, "").replace(/class="nv[^"]*"( aria-current="page")?/g, "");
  if (el._shape === shape) {
    el._html = html;
    for (const li of $$(".th[data-id]", el)) {
      const t = S.threads.find(x => x.id === li.dataset.id); if (!t) continue;
      li.classList.toggle("on", S.view === "chat" && S.cur?.id === t.id);
      const d = $(".dot", li); const mark = dotHTML(stateOf(t), t.cut); if (d && d.outerHTML !== mark) d.outerHTML = mark;
    }
    for (const li of $$(".th[data-pid]", el)) li.classList.toggle("on", S.view === "project" && S.pjId === li.dataset.pid);
    for (const b of $$(".nv[data-nv]", el)) { const at = S.view === "page" && S.page === b.dataset.nv; b.classList.toggle("on", at); at ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"); }
    return;
  }
  const had = document.activeElement?.closest?.("#sideList") ? (document.activeElement.dataset.id || document.activeElement.dataset.pid) : "";
  const st = el.scrollTop;
  el._html = html; el._shape = shape; morph(el, html); if (el.scrollTop !== st) el.scrollTop = st;   // rows that stay keep hover, focus and their dot
  if (had) { const back = $(`[data-id="${CSS.escape(had)}"], [data-pid="${CSS.escape(had)}"]`, el); back?.focus({preventScroll: true}); }
  sideStops(el); paintAccount();
}
function paintAccount() {
  const a = S.acct; if (!a) return;
  setTxt($("#acctPlan"), a.key_set ? "" : T('onb.sign_in')); $("#acctPlan")?.classList.toggle("warn", !a.key_set);
  const ab = $("#acctBtn"); if (ab) { const t = a.key_set ? T('shell.settings') : T('signin.settings_not_signed_in'); ab.setAttribute("aria-label", t); ab.dataset.tip = t; }
  paintDots();
}
// One set of listeners for the whole list (it is rebuilt often): click, right-click, keyboard.
function bindSide() {
  const el = $("#sideList"), fresh = g => { $("#app").classList.remove("sideopen"); newThread(g); };
  el.addEventListener("input", e => { if (e.target.id === "codeQ") { S.codeQ = e.target.value; clearTimeout(S.codeQT); S.codeQT = setTimeout(() => { renderSide(); const i = $("#codeQ"); if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); } }, 90); } });
  el.addEventListener("keydown", e => { if (e.target.id === "codeQ" && e.key === "Escape") { S.codeQ = ""; S.codeFind = false; renderSide(); } });
  el.addEventListener("click", e => {
    const cgt = e.target.closest("[data-cgtog]"); if (cgt) { const key = "cg:" + cgt.dataset.cgtog; S.collapsed.has(key) ? S.collapsed.delete(key) : S.collapsed.add(key); store("collapsed", [...S.collapsed]); return renderSide(); }
    const cgn = e.target.closest("[data-cgnew]"); if (cgn) { e.stopPropagation(); return fresh(cgn.dataset.cgnew); }
    const cgm = e.target.closest("[data-cgmore]"); if (cgm) { (S.cgAll = S.cgAll || new Set()).add(cgm.dataset.cgmore); return renderSide(); }
    const wt = e.target.closest("[data-waits]"); if (wt) return openThread(wt.dataset.waits);
    const cfl = e.target.closest("[data-cfilter]"); if (cfl) { S.codeFilter = cfl.dataset.cfilter; return renderSide(); }
    if (e.target.closest("#codeFind")) { S.codeFind = !S.codeFind; if (!S.codeFind) S.codeQ = ""; renderSide(); if (S.codeFind) $("#codeQ")?.focus(); return; }
    const more = e.target.closest("[data-tmenu]"); if (more) { e.stopPropagation(); return threadMenu({type: "click", currentTarget: more}, more.dataset.tmenu); }
    const pm = e.target.closest("[data-pmenu]"); if (pm) { e.stopPropagation(); return projMenu({type: "click", currentTarget: pm}, pm.dataset.pmenu); }
    const nvAdd = e.target.closest("[data-nv-add]"); if (nvAdd) { e.stopPropagation(); return newArtifact?.(); }
    const nv = e.target.closest("[data-nv]");
    if (nv) { const id = nv.dataset.nv; return id === "new" ? fresh() : id === "search" ? openSearch() : id === "more" ? moreMenu(nv) : goPage(id); }
    const sec = e.target.closest("[data-sec]"); if (sec) { const k = sec.dataset.sec; S.collapsed.has(k) ? S.collapsed.delete(k) : S.collapsed.add(k); store("collapsed", [...S.collapsed]); return renderSide(); }
    if (e.target.closest("#codeFilter")) return codeFilterMenu(e.target.closest("#codeFilter"));
    if (e.target.closest("#togArch")) { S.showArchived = !S.showArchived; return renderSide(); }
    if (e.target.closest("#sideAddFolder")) return addFolderProject();
    if (e.target.closest("#moreThreads")) { S.threadLimit = (S.threadLimit || 300) + 300; S.allRecents = true; loadThreads(); return; }
    if (e.target.closest("#moreRecents")) { S.allRecents = !S.allRecents; return renderSide(); }
    const va = e.target.closest("[data-vall]"); if (va) return openProject(va.dataset.vall);
    if (e.target.closest(".rn")) return;
    const tog = e.target.closest("[data-ptog]");
    if (tog) { const id = tog.dataset.ptog; S.pjOpen.has(id) ? S.pjOpen.delete(id) : S.pjOpen.add(id); store("pj_open", [...S.pjOpen]); el._html = ""; return renderSide(); }
    const pr = e.target.closest(".th[data-pid]"); if (pr) { S.pjOpen.add(pr.dataset.pid); store("pj_open", [...S.pjOpen]); return openProject(pr.dataset.pid); }
    const th = e.target.closest(".th[data-id]"); if (th) return openThread(th.dataset.id);
  });
  el.addEventListener("dblclick", e => { const th = e.target.closest(".th[data-id]"); if (th && !e.target.closest("button") && !e.target.closest(".rn")) startRename(th.dataset.id); });
  el.addEventListener("contextmenu", e => {
    const th = e.target.closest(".th[data-id]"), pr = e.target.closest(".th[data-pid]");
    if (th) { e.preventDefault(); threadMenu(e, th.dataset.id); } else if (pr) { e.preventDefault(); projMenu(e, pr.dataset.pid); }
  });
  el.addEventListener("focusin", e => { const r = e.target.closest?.(".th[data-nav]"); if (r && r === e.target) sideStops(el, r); });
  el.addEventListener("keydown", e => {
    if (e.target.classList?.contains("rn")) return;
    const row = e.target.closest?.("[data-nav], .nv, .vall"); if (!row || e.target !== row) return;
    if (row.classList.contains("nv") || row.classList.contains("vall")) {
      const all = $$("#sideList .nv, #sideList [data-nav], #sideList .vall"), j = all.indexOf(row);
      if (e.key === "ArrowDown") { e.preventDefault(); all[j + 1]?.focus(); } else if (e.key === "ArrowUp") { e.preventDefault(); all[j - 1]?.focus(); }
      else if ((e.key === "Enter" || e.key === " ") && row.classList.contains("vall")) { e.preventDefault(); row.click(); }
      return;
    }
    const id = row.dataset.id, pid = row.dataset.pid;
    const rows = $$("#sideList .nv, #sideList [data-nav], #sideList .vall"), i = rows.indexOf(row);
    if (e.key === "ArrowDown") { e.preventDefault(); rows[i + 1]?.focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); rows[i - 1]?.focus(); }
    else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); id ? openThread(id) : openProject(pid); }
    else if (e.key === "F2" && id) { e.preventDefault(); startRename(id); }
    else if ((e.key === "Delete" || e.key === "Backspace") && id) { e.preventDefault(); confirmDelete(id); }
    else if (e.key === "ContextMenu" || (e.key === "F10" && e.shiftKey)) { e.preventDefault(); const r = row.getBoundingClientRect(); const ev = {type: "key", currentTarget: $(".more", row) || row, clientX: r.left + 24, clientY: r.bottom}; id ? threadMenu(ev, id) : projMenu(ev, pid); }
  });
  // the pull request card: fetched when the pointer rests on the icon, never while the list is drawn
  let tipT = null;
  el.addEventListener("mouseover", e => {
    const ic = e.target.closest("[data-prtip]"); if (!ic) return;
    clearTimeout(tipT); tipT = setTimeout(() => prCard(ic), 250);
  });
  el.addEventListener("mouseout", e => { if (e.target.closest("[data-prtip]")) { clearTimeout(tipT); closePrCard(); } });
}
const MORE_PAGES = {chat: [["scheduled", T("shell.scheduled"), "clock"], ["memory", T("shell.memory"), "brain"], ["work", T("shell.recap"), "recap"], ["plugins", T("shell.plugins"), "plug"]],
  code: [["scheduled", T("shell.scheduled"), "clock"], ["projects", T("shell.projects"), "stack"]]};
const moreMenu = anchor => ctxMenu({type: "click", currentTarget: anchor},
  MORE_PAGES[S.mode === "code" ? "code" : "chat"].map(([id, label, ic]) => ({label, icon: ICON[ic], note: id === "scheduled" && S.acct?.scheduled_unread ? "New" : undefined, fn: () => goPage(id)})));
function codeFilterMenu(anchor) {
  const cur = S.codeFilter || "all", by = store("code_group") || "folder", pick = v => () => { S.codeFilter = v; renderSide(); };
  const groupBy = v => () => { store("code_group", v); renderSide(); };
  const allFolders = () => { const ks = [...new Set(chatList().filter(isCodeThread).map(t => "cg:" + (t.workdir || "")))]; const shut = ks.every(k => S.collapsed.has(k)); ks.forEach(k => shut ? S.collapsed.delete(k) : S.collapsed.add(k)); store("collapsed", [...S.collapsed]); renderSide(); };
  ctxMenu({type: "click", currentTarget: anchor}, [
    {head: "Group by"}, {label: "Folder", checked: by === "folder" ? true : undefined, fn: groupBy("folder")}, {label: "Date", checked: by === "date" ? true : undefined, fn: groupBy("date")},
    {sep: true}, {head: "Show"},
    ...[["all", "All sessions"], ["waiting", "Waiting for you"], ["unread", "Unread"], ["pr", "With a pull request"]].map(([v, l]) => ({label: l, checked: v === cur ? true : undefined, fn: pick(v)})),
    ...(by === "folder" ? [{sep: true}, {label: "Collapse or expand all folders", fn: allFolders}] : [])]);
}
/* the pull request card on a code session's row: title, state, repository, number and the size of the diff */
function closePrCard() { $("#prcard")?.remove(); }
async function prCard(ic) {
  const id = ic.dataset.prtip, t = S.threads.find(x => x.id === id); if (!t) return;
  let pr = t.pr;
  const c = S.prCache?.[id];
  if (!c || Date.now() - c.t > 60000) { try { const r = await api(`/api/session/${id}/pr`); pr = r.pr || pr; S.prCache = {...(S.prCache || {}), [id]: {t: Date.now(), pr}}; } catch (e) { /* the card still shows what is stored */ } }
  else pr = c.pr;
  if (!ic.isConnected || !ic.matches(":hover") || !pr) return;
  closePrCard();
  const r = ic.getBoundingClientRect(), d = document.createElement("div"); d.id = "prcard"; d.className = "prcard-tip";
  d.innerHTML = `<b>${esc(pr.title || "Pull request")}</b><span class="pst">${pr.draft ? "Draft" : "Open"}</span><small>${esc(pr.repo || t.repo || "")} · #${pr.number}</small><span class="nw"><span class="plus">+${pr.additions || 0}</span> <span class="minus">−${pr.deletions || 0}</span></span>`;
  document.body.appendChild(d);
  d.style.left = Math.min(innerWidth - d.offsetWidth - 8, r.right + 10) + "px"; d.style.top = Math.max(8, Math.min(innerHeight - d.offsetHeight - 8, r.top - 8)) + "px";
}

/* ================================== pages ================================== */
/* The Memory and Project pages bind handlers on the persistent #col; drop them whenever the column is reused. */
function clearColHandlers() { const c = $("#col"); if (c) for (const k of ["onclick", "onkeydown", "ondrop", "ondragover", "ondragleave", "ondragstart"]) c[k] = null; c?.classList.remove("drag"); const i = $("#input"); if (i) i.disabled = false; }
// The side panel is about the open chat. A page or a project has none: it shuts there and comes back with the next chat.
function panelAway() { if (S.panel) { S.panelWas = S.panel; S.panel = null; } }
function goPage(name) {
  clearColHandlers(); window.navPush?.("page:" + name);
  leaveChat(S.cur); S.cur = null; setWorking(null);
  S.view = "page"; S.page = name; S.pjId = "";
  S.attachments = []; renderAttach?.();
  $("#app").classList.remove("sideopen");
  panelAway();
  renderTop(); renderBar(); renderSide(); renderPanel();
  $("#col").classList.remove("loading");
  $("#conv").scrollTop = 0; $(".jumpdown")?.setAttribute("hidden", "");
  drawPage(name);
  if (!$("#col").contains(document.activeElement)) $("#conv").focus({preventScroll: true});   // Page Down, Space and the arrows scroll the page that was opened
}

/* ================================== search dialog ================================== */
// chosen: a result was opened, so the keyboard goes to the message box and not back to what opened Search.
function closeSearch(chosen) { const s = $("#srch"); if (!s) return; s._toBox = chosen === true; s.remove(); document.removeEventListener("keydown", s._key, true); }
function srchIcon(it) {
  const ic = {chat: ICON.chat, code: ICON.codebr, project: ICON.stack, artifact: ICON.cube, scheduled: ICON.clock, action: it.id === "new_session" ? ICON.codebr : it.id === "settings" ? ICON.gear : ICON.plus}[it.kind] || ICON.chat;
  return `<span class="sic">${ic}${it.unread || it.waiting ? `<i class="bdot ${it.waiting ? "wait" : ""}"></i>` : ""}</span>`;
}
// The date of the chat a snippet is from: "Mar 4", with the year when it is not this year.
function srchDate(t) {
  const d = new Date(t * 1000);
  return d.toLocaleDateString(MP_LANG === "ar" ? "ar-EG-u-nu-latn" : "en", {month: "short", day: "numeric", ...(d.getFullYear() !== new Date().getFullYear() ? {year: "numeric"} : {})});
}
// The match in a snippet, marked (the words of the query, in any order). Matched on the text itself and escaped
// piece by piece: matching the escaped HTML marked inside "&amp;" and "&lt;" for a search for "amp" or "lt".
function srchMark(text, q) {
  const t = String(text ?? "");
  const words = String(q || "").toLowerCase().split(/\s+/).filter(w => w.length > 1).map(w => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!words.length) return esc(t);
  return t.split(new RegExp("(" + words.join("|") + ")", "gi")).map((part, i) => i % 2 ? `<mark>${esc(part)}</mark>` : esc(part)).join("");
}
// One field, one list: chats, code, files, projects and tasks together, under quiet headings (owner, 24 December 2026).
function openSearch(tab = "all", q0 = "") {
  closePop(); closeCtx(); closeSearch(); $(".scrim:not(.dlg-scrim)")?.remove();
  const sc = document.createElement("div"); sc.className = "scrim srch-scrim"; sc.id = "srch";
  sc.innerHTML = `<div class="srch" role="dialog" aria-modal="true" aria-label="${T("shell.search")}">
    <div class="srch-top">${ICON.search}<input id="srchIn" placeholder="${T("search.hint")}" aria-label="${T("search.hint")}" autocomplete="off" spellcheck="false" value="${esc(q0)}"><span class="spin" id="srchSpin" hidden></span><button class="iconbtn" id="srchX" aria-label="${T("srch.close_search")}">${ICON.x}</button></div>
    <div class="srch-list" id="srchList"></div></div>`;
  document.body.appendChild(sc);
  const inp = $("#srchIn", sc), list = $("#srchList", sc);
  let items = [], act = 0, seq = 0, timer = null, shown = "";
  // What the rows on screen answer (has), what is being asked (asks), and an Enter that waits for that answer (enter):
  // while the list is still the one for other words, Enter must not open a row of it.
  let has = null, asks = null, enter = null;
  const now = () => tab + " " + inp.value.trim();
  const say = () => comboList(inp, list, $$(".sres[data-i]", list), act, T("srch.results"));
  const mark = n => { const rows = $$(".sres[data-i]", list); if (!rows.length) return; act = (n + rows.length) % rows.length; rows.forEach((r, i) => r.classList.toggle("act", i === act)); rows[act].scrollIntoView({block: "nearest"}); say(); };
  const word = (k, s) => { const w = T(k); return w === k ? s : w; };      // the server names groups and actions in English
  const draw = r => {
    items = []; shown = JSON.stringify([r.groups, r.cut]);      // as it came: the names are changed below
    if (S.mode !== "code") for (const g of r.groups || []) g.items = g.items.filter(it => it.id !== "new_session");     // Chat mode says "New chat" only
    list.innerHTML = (r.groups || []).filter(g => g.items.length).map(g => `<div class="sgrp" role="presentation">${esc(word("srch.group_" + g.key, g.label))}</div>` + g.items.map(it => { const i = items.push(it) - 1; if (it.kind === "action") it.title = word("srch.do_" + it.id, it.title); return `<div class="sres ${i === 0 ? "act" : ""}" data-i="${i}">${srchIcon(it)}${it.snippet ? `<span class="sbody"><span class="stt"><bdi>${esc(it.title)}</bdi>${it.updated || it.where ? `<span class="sdate"><bdi>${esc(it.where || srchDate(it.updated))}</bdi></span>` : ""}</span><span class="ssn" dir="auto">${srchMark(it.snippet, (it.marks || []).join(" ") || inp.value)}</span></span>` : `<span class="stt">${esc(it.title)}</span><span class="ssub">${esc(it.sub || "")}</span>`}${it.kind === "chat" || it.kind === "code" ? `<button class="iconbtn smore" aria-label="${T("srch.actions")}" aria-hidden="true" tabindex="-1">${ICON.more}</button>` : ""}<span class="sret" aria-hidden="true">↵</span></div>`; }).join("")).join("")
      || `<div class="sempty" role="status">${inp.value.trim() ? `<bdi>${esc(T("search.none", {q: inp.value.trim()}))}</bdi>` : T("search.empty")}</div>`;
    if (r.cut?.length) list.insertAdjacentHTML("beforeend", `<p class="sleft">${esc(T("search.cut", {names: r.cut.slice(0, 3).join(", ") + (r.cut.length > 3 ? " …" : "")}))}</p>`);
    if (r.left) list.insertAdjacentHTML("beforeend", `<p class="sleft" role="status">${T("search.left", {num: r.left})}</p>`);
    act = 0; say();
  };
  const skeleton = () => { list.innerHTML = `<div class="sk-wrap" aria-hidden="true">${[62, 48, 71, 40, 55].map(w => `<div class="sres sk"><span class="sic"><i class="sk-dot"></i></span><span class="sk-bar" style="width:${w}%"></span></div>`).join("")}</div>`; };
  const load = async () => {
    clearTimeout(timer);
    const mine = ++seq, q = inp.value.trim(), key = now();
    has = enter = null; asks = key;
    $("#srchSpin", sc).hidden = false; skeleton();
    const ask = () => api(`/api/hub/search?q=${encodeURIComponent(q)}&tab=${tab}`);
    // Older chats are still being read (the first search after an update): look again quietly, and never move a list someone is going through.
    const again = () => setTimeout(async () => {
      if (mine !== seq || !sc.isConnected) return;
      let r = null; try { r = await ask(); } catch (e) { /* the list on screen stays */ }
      if (mine !== seq || !sc.isConnected || !r) return;
      if (key !== now()) return again();                      // other words are being typed: their own search follows
      const n = $(".sleft[role]", list); if (n) { n.hidden = !r.left; n.textContent = T("search.left", {num: r.left || 0}); }
      if (!act && !list.scrollTop && !list.matches(":hover") && JSON.stringify([r.groups, r.cut]) !== shown) draw(r);
      if (r.left) again();
    }, 2500);
    let alt = null;
    try { const r = await ask(); if (mine === seq && sc.isConnected) { draw(r); has = key; alt = enter; enter = null; if (r.left) again(); } }
    catch (e) { if (mine === seq) { asks = enter = null; list.innerHTML = `<div class="sempty">${esc(e.message)}</div>`; } }
    if (mine === seq) $("#srchSpin", sc).hidden = true;
    if (alt !== null) choose(items[0], alt);
  };
  const choose = async (it, alt) => {
    if (!it) return;
    if (alt && (it.kind === "chat" || it.kind === "code")) { const row = $(`.sres[data-i="${items.indexOf(it)}"] .smore`, sc); return threadMenu({type: "click", currentTarget: row}, it.id); }
    closeSearch(true);
    if (it.kind === "chat" || it.kind === "code") { S.mode = it.kind === "code" ? "code" : "chat"; store("appmode", S.mode); syncMode(); openThread(it.id, false, it.find || inp.value.trim()); }
    else if (it.kind === "project") { S.mode = "chat"; syncMode(); openProject(it.id); }
    else if (it.kind === "artifact") openPreview(it.root, it.path);
    else if (it.kind === "scheduled") goPage("scheduled");
    else if (it.id === "new_chat") { S.mode = "chat"; syncMode(); newThread(); }
    else if (it.id === "new_session") { S.mode = "code"; syncMode(); newThread(); }
    else if (it.id === "settings") openSettings();
  };
  // Enter on a list that is not up to date asks at once and opens the first row of the answer. An empty box asked for nothing.
  const go = alt => {
    if (has === now()) return choose(items[act], alt);
    if (!inp.value.trim()) return;
    if (asks !== now()) load(); else clearTimeout(timer);
    enter = alt;
  };
  sc._key = e => {
    if (!$("#srch")) return;
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); if ($("#ctx")) closeCtx(); else closeSearch(); }
    else if (e.target !== inp || e.isComposing) return;      // on a button the keys are its own
    else if (e.key === "ArrowDown") { e.preventDefault(); mark(act + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); mark(act - 1); }
    else if (e.key === "Enter") { e.preventDefault(); go(e.altKey); }
  };
  document.addEventListener("keydown", sc._key, true);
  sc.addEventListener("mousedown", e => { if (e.target === sc) closeSearch(); });
  $("#srchX", sc).onclick = () => closeSearch();
  list.addEventListener("mousemove", e => { const r = e.target.closest(".sres[data-i]"); if (r && +r.dataset.i !== act) mark(+r.dataset.i); });
  list.addEventListener("click", e => { const r = e.target.closest(".sres[data-i]"); if (!r) return; if (e.target.closest(".smore")) return choose(items[+r.dataset.i], true); choose(items[+r.dataset.i]); });
  inp.oninput = () => { enter = null; clearTimeout(timer); timer = setTimeout(load, 180); };
  inp.focus(); load();
}

/* ======================================== apps menu ======================================== */
function appsMenu(e) {
  const a = S.acct || {};
  ctxMenu({type: "click", currentTarget: e.currentTarget}, [
    {head: "meshpool on this computer"},
    {label: "Install the command line tool", icon: ICON.term, fn: async () => { try { const r = await post("/api/install-cli", {}); toast(r.message || "Installed. Open a new terminal and type meshpool.", 5000); } catch (err) { toast(err.message, 5000); } }},
    {label: "Download meshpool apps", icon: ICON.dl, fn: () => openExternal("https://meshpool.ai")},
    {label: "Check for updates", icon: ICON.refresh, fn: () => openSettings("about")},
    ...(MP.desktop && !S.settings?.native ? [{sep: true}, {label: "Quit meshpool", icon: ICON.logout, fn: () => post("/api/quit").then(() => document.body.innerHTML = `<div class="onb"><div class="onb-card"><h1>meshpool has stopped</h1><p>You can close this window.</p></div></div>`)}] : []),
  ], {cls: "acctmenu", up: true});
}

/* ================================== top bar ================================== */
// Set an element's HTML only when it differs from what is there: a header or bar that did not change is not rebuilt,
// so nothing flashes, loses hover or focus, or does layout work during a run.
/* Patch a part of the page to new HTML, keeping every element that is still there. Rewriting innerHTML replaced every
   button and row each time one word changed: hover and focus dropped, running dots restarted their animation, and the
   header, the composer bar and the sidebar flashed while a reply streamed (UX audit 0.0.18). Elements match by id,
   data-id, data-pid or data-nv when they have one, else by tag in order; only what differs is written. Handlers set
   with onclick on a kept element stay, so callers bind with onclick, never addEventListener, after a patch. */
const morphKey = n => n.nodeType === 1 ? (n.id || n.getAttribute("data-id") || n.getAttribute("data-pid") || n.getAttribute("data-nv") || "") : "";
function morphNode(a, b) {
  if (a.nodeType !== 1) {                          // text that only grew is appended: a selection in it stays put
    const x = a.nodeValue, y = b.nodeValue;
    if (x !== y) { if (a.nodeType === 3 && y.startsWith(x)) a.appendData(y.slice(x.length)); else a.nodeValue = y; }
    return;
  }
  if (a.isEqualNode(b)) return;                    // native and quick: most kept elements did not change at all
  const aa = a.attributes, ba = b.attributes;
  for (let i = aa.length - 1; i >= 0; i--) if (!b.hasAttribute(aa[i].name)) a.removeAttribute(aa[i].name);
  for (let i = 0; i < ba.length; i++) { const at = ba[i]; if (a.getAttribute(at.name) !== at.value) a.setAttribute(at.name, at.value); }
  if (a.nodeName === "TEXTAREA" || a.isContentEditable) return;        // what the user is typing is theirs
  morphKids(a, b);
}
function morphKids(to, from) {
  let cur = to.firstChild;
  for (let nw = from.firstChild; nw;) {
    const next = nw.nextSibling, k = morphKey(nw);
    let match = null;
    if (k) { for (let c = cur; c; c = c.nextSibling) if (c.nodeName === nw.nodeName && morphKey(c) === k) { match = c; break; } }
    else if (cur && cur.nodeName === nw.nodeName && !morphKey(cur)) match = cur;
    if (match) { if (match !== cur) to.insertBefore(match, cur); morphNode(match, nw); cur = match.nextSibling; }
    else to.insertBefore(nw, cur);
    nw = next;
  }
  while (cur) { const n = cur.nextSibling; to.removeChild(cur); cur = n; }
}
function morph(el, html) { const t = document.createElement("template"); t.innerHTML = html; morphKids(el, t.content); }
function setHTML(el, html, tight) { if (tight) html = html.replace(/>\s+</g, "><").trim(); if (!el || el._h === html) return false; el._h = html; morph(el, html); return true; }
function stepLabel() { const pd = planData(); return pd ? T("shell.step_of", {i: Math.min(pd.current + 1, pd.total), n: pd.total}) : T("shell.progress"); }
function updateStep() { const el = $("#stepLbl"); if (el) setTxt(el, stepLabel()); }
// Calm mode: for chat-mode people the internal machinery (review rounds, check findings, goal checks, the first draft before a
// check) never shows. It stays in the events and the run trace; developer mode (mp_dev) shows it again.
function applyCalm() { try { document.body.classList.toggle("calm", chatMode() && localStorage.getItem("mp_dev") !== "1"); } catch (e) { /* no storage */ } }
function renderTop() {
  applyCalm();
  const v = S.cur?.view, onProject = S.view === "project", onPage = S.view === "page";
  const hidden = $("#app").classList.contains("noside") || $("#app").classList.contains("autoside") || narrow();
  const root = curRoot();
  const pid = onProject ? S.pjId : v ? (v.project_id || S.threads.find(t => t.id === v.id)?.project_id || "") : (S.draft.pid || "");
  const pj = pid && S.pj.find(p => p.id === pid);
  const folderChat = !onProject && !onPage && !!root && (v ? !v.scratch && !pj : !!S.draft.project);
  const title = onProject ? (pj?.name || "Project") : v ? (v.title || T("shell.new_chat")) : "";
  const open = !!S.panel && !$("#panel")?.hidden && !(typeof PVX !== "undefined" && PVX.open);      // under an open preview the panel is not shown
  const a = $("#app"); a.classList.toggle("pageview", onPage); a.classList.toggle("onproject", onProject); homeMove(a, !v && !onProject && !onPage);
  $("#topbar").classList.toggle("newt", !v);
  const topHTML = `
    ${hidden ? `<button class="tbtn showside" id="showSide" data-tip="${T("shell.show_sidebar")}" data-kbd="${MOD}B" data-tip-pos="below" aria-label="${T("shell.show_sidebar")}">${ICON.side}<i class="ndot" ${attention() ? "" : "hidden"}></i></button>` : ""}
    ${hidden && (v || onProject || onPage) ? `<button class="tbtn topnew" id="topNew" data-tip="${T("shell.new_chat")}" data-kbd="${MOD}N" data-tip-pos="below" aria-label="${T("shell.new_chat")}">${ICON.plus}<span>${T("shell.new_chat")}</span></button>` : ""}
    ${pj && !onProject && v ? `<button class="chip" id="pjChip" data-tip="Open project" data-tip-pos="below">${ICON.stack}<span class="cl">${esc(pj.name)}</span></button><span class="crumb" aria-hidden="true">/</span>` : ""}
    ${!v && !onProject && !onPage && S.mode === "code" ? `<span class="toplabel">${T("shell.new_session")}</span>` : ""}
    ${v || onProject ? `<span class="title" id="ttl" dir="auto" data-id="${esc(v?.id || "")}" ${v ? `role="button" tabindex="0" aria-haspopup="menu" data-tip="${T("shell.chat_options")}" data-tip-pos="below"` : ""}>${esc(title)}</span>${v ? `<button class="tbtn ttlchev" id="ttlChev" aria-label="${T("shell.chat_options")}" aria-haspopup="menu">${ICON.chev}</button>` : ""}` : ""}
    ${v ? `<button class="tbtn devbtn" id="devBtn" data-tip="${T("shell.this_computer")}" data-tip-pos="below" aria-label="${T("shell.this_computer")}" aria-haspopup="menu">${ICON.monitor}</button>` : ""}
    ${folderChat ? `<button class="chip" id="projChip" data-tip="${esc(isMgd(root) ? projName(root) : root)}" data-tip-pos="below">${ICON.dir}<span class="cl">${esc(projName(root))}</span></button>` : ""}
    <span id="branchChip">${v && curMode() !== "cowork" && !v.scratch ? (S.branchHTML || {})[root] || "" : ""}</span>
    <span class="sp"></span>
    ${v ? `<button class="tbtn stepbtn" id="panelBtn" aria-label="${T(open ? "shell.hide_progress" : "shell.show_progress")}" aria-pressed="${open}" data-tip="${T(open ? "shell.hide_progress" : "shell.show_progress")}" data-kbd="${MOD}." data-tip-pos="below">${ICON.list}<span id="stepLbl">${esc(stepLabel())}</span></button><button class="tbtn" id="shareBtn" aria-label="${T("shell.export_chat")}" data-tip="${T("shell.export_tip")}" data-tip-pos="below" aria-haspopup="menu">${ICON.share}<span>${T("shell.export")}</span></button>` : ""}`;
  if (!setHTML($("#topbar"), topHTML, true)) { renderBranch(); return; }      // nothing changed: leave the header alone
  const on = (id, fn) => { const b = $("#" + id); if (b) b.onclick = fn; };      // onclick: a kept button is bound once
  on("showSide", toggleSide);
  on("topNew", () => newThread());
  on("panelBtn", () => togglePanel(S.panel || (panelSet().includes("progress") ? "progress" : panelSet()[0]), !S.panel));
  on("shareBtn", e => exportMenu(e));
  on("devBtn", e => devPop(e));
  on("pjChip", () => openProject(pid));
  on("projChip", () => { if (!v) chooseDraftFolder(); else if (isMgd(root)) togglePanel("session", true); else openFolderInApp(root, ""); });
  const ttl = $("#ttl");
  if (v) {
    ttl.ondblclick = renameTop; ttl.onclick = e => { if (ttl.contentEditable !== "true") chatMenu({type: "click", currentTarget: ttl}); };
    $("#ttlChev").onclick = () => chatMenu({type: "click", currentTarget: ttl});
    ttl.onkeydown = e => { if (e.key === "Enter" || e.key === "ArrowDown") { e.preventDefault(); chatMenu({type: "key", currentTarget: ttl}); } };
  }
  renderBranch(); syncMode();
}
// The menu behind the chat's name: P, R, A and D work while it is open.
function chatMenu(e) {
  const v = S.cur?.view; if (!v) return;
  const t = S.threads.find(x => x.id === v.id) || {id: v.id, title: v.title, pinned: v.pinned};
  const inPj = (v.project_id || t.project_id) && S.pj.find(p => p.id === (v.project_id || t.project_id));
  const projects = [
    ...S.pj.map(p => ({label: p.name, icon: ICON.stack, checked: inPj && p.id === inPj.id ? true : undefined, fn: () => inPj && p.id === inPj.id || moveChat(v.id, p.id)})),
    ...(S.pj.length ? [{sep: true}] : []),
    {label: T("shell.new_project_dots"), icon: ICON.plus, fn: async () => { const pid = await newProjectFlow({stay: true}); if (pid) moveChat(v.id, pid); }},
    ...(inPj ? [{label: T("shell.remove_from_project"), icon: ICON.x, fn: () => moveChat(v.id, "")}] : []),
  ];
  ctxMenu(e, [
    {label: T("shell.rename"), icon: ICON.pencil, key: "r", kbd: "R", fn: renameTop},
    {label: T(t.pinned ? "shell.unpin" : "shell.pin"), icon: ICON.pin, key: "p", kbd: "P", fn: () => threadAct(v.id, t.pinned ? "unpin" : "pin")},
    {label: T(inPj ? "shell.move_to_project" : "shell.add_to_project"), icon: ICON.move, sub: projects},
    {label: T("shell.export_chat"), icon: ICON.share, fn: () => exportMenu({type: "click", currentTarget: $("#shareBtn") || $("#ttl")})},
    {label: T("shell.show_steps"), icon: ICON.list, checked: !!S.steps, kbd: `${MOD}E`, fn: toggleSteps},
    {sep: true},
    {label: T("shell.archive"), icon: ICON.archive, key: "a", kbd: "A", fn: () => threadAct(v.id, "archive")},
    {label: T("shell.delete"), icon: ICON.trash, danger: true, key: "d", kbd: "D", fn: () => confirmDelete(v.id)},
  ]);
}
function renameTop() {
  const v = S.cur?.view, ttl = $("#ttl"); if (!v || !ttl) return;
  closeCtx();
  const old = v.title || "New chat";
  ttl.contentEditable = "true"; ttl.focus(); document.getSelection().selectAllChildren(ttl);
  let finished = false;
  const back = () => { ttl.blur(); $("#input")?.focus({preventScroll: true}); };      // the name kept the focus and its frame: what was typed next went nowhere
  const done = async save => {
    if (finished) return; finished = true;
    ttl.contentEditable = "false"; ttl.scrollLeft = 0; const n = save ? chatName(ttl.textContent) : "";
    if (save && n && n !== old) { try { await post(`/api/threads/${v.id}`, {action: "rename", title: n}); v.title = n; loadThreads(); } catch (e) { toast(e.message); ttl.textContent = old; } }
    else ttl.textContent = old;
    ttl.onkeydown = null; renderTop();
  };
  ttl.onkeydown = e => { e.stopPropagation(); if (e.key === "Enter") { e.preventDefault(); done(true); back(); } if (e.key === "Escape") { e.preventDefault(); done(false); back(); } };
  ttl.onblur = () => done(true);
}
function devPop(e) {
  const a = S.acct || {}, v = S.cur?.view || {}, root = curRoot();
  const own = !!v.scratch;
  ctxMenu({type: "click", currentTarget: e.currentTarget}, [
    {head: `<b>This computer</b><small>${own ? "This chat works in its own private folder on this computer." : `meshpool can read and change files in ${esc(shortPath(root))} on this computer.`}</small>`, html: true},
    {label: own ? "See the chat's files" : "See the files in this folder", icon: ICON.folderopen, fn: () => root && openFolderInApp(root, "")},
  ], {cls: "devmenu"});
}
// What the chat says, as Markdown: copied, or saved as a file. A message added while meshpool worked stands in its place;
// one taken back does not. The app's own next steps are left out: those it marks, and its two sentences to go on.
function chatMarkdown() {
  const out = [`# ${S.cur?.view?.title || "Chat"}`], added = [];
  for (const e of S.cur?.log || []) {
    if (e.type === "user" && !e.own && ![RESUME_NEXT, GOAL_NEXT].includes(String(e.text || "").trim())) { if (e.steer) added.push(out.length); out.push(`**You**\n\n${e.text}`); }
    else if (e.type === "unsteer") { if (added.length) out[added.pop()] = ""; }
    else if (e.type === "assistant" && e.text && !e.folded) out.push(`**meshpool**\n\n${stripGoal(e.text)}`);
  }
  return out.filter(Boolean).join("\n\n---\n\n") + "\n";
}
function exportMenu(e) {
  if (!S.cur) return;
  ctxMenu({type: "click", currentTarget: e.currentTarget}, [
    {label: T("shell.copy_markdown"), icon: ICON.copy, fn: () => navigator.clipboard.writeText(chatMarkdown()).then(() => toast("Chat copied"), () => toast("Could not copy. Save it as a file instead."))},
    {label: T("shell.save_file"), icon: ICON.dl, fn: () => { const a = Object.assign(document.createElement("a"), {href: URL.createObjectURL(new Blob([chatMarkdown()], {type: "text/markdown"})), download: ((S.cur.view.title || "chat").replace(/[\\/:*?"<>|\x00-\x1f]+/g, "").trim().slice(0, 60) || "chat") + ".md"}); document.body.appendChild(a); a.click(); a.remove(); }},
  ]);
}
// The branch chip: every header redraw used to run git status on the server. A fresh answer is reused for 15 s, and
// one request at a time per folder; renderBranch(true) after a turn ends or files are rewound asks again at once.
async function renderBranch(force) {
  const root = curRoot(); const el = $("#branchChip"); if (!el || !root) return;
  if (curMode() === "cowork" || S.cur?.view?.scratch) { el.innerHTML = ""; return; }
  S.branchAt = S.branchAt || {}; S.branchBusy = S.branchBusy || {};
  if (!force && S.branchHTML && root in S.branchHTML && Date.now() - (S.branchAt[root] || 0) < 15000) {
    if (!el.querySelector("#brChip") && S.branchHTML[root]) {
      el.innerHTML = S.branchHTML[root];
      $("#brChip")?.addEventListener("click", () => togglePanel("git", true));
      if (S.git?.repo && S.git?.github) ciChip(root);
    }
    return;
  }
  if (S.branchBusy[root]) return;
  S.branchBusy[root] = true; S.branchAt[root] = Date.now();
  try {
    const g = await api("/api/git?root=" + encodeURIComponent(root));
    S.git = g;
    const html = g.repo ? `<button class="chip" id="brChip" data-tip="Branch. Open the Git panel." data-tip-pos="below">${ICON.branch}<span class="cl">${esc(g.branch)}</span>${g.dirty ? `<span>· ${g.dirty} changed</span>` : ""}</button>` : "";
    S.branchHTML = {...(S.branchHTML || {}), [root]: html};
    if (curRoot() === root && el.innerHTML !== html) el.innerHTML = html;
    $("#brChip")?.addEventListener("click", () => togglePanel("git", true));
    if (g.repo && g.github) ciChip(root);
  } catch (e) { el.innerHTML = ""; S.branchAt[root] = 0; }
  finally { S.branchBusy[root] = false; }
}
const CI_TEXT = {passing: "Checks passing", failing: "Checks failing", running: "Checks running"};
async function ciChip(root, fresh) {
  const c = S.ciCache?.[root];
  let ci = c && !fresh && Date.now() - c.t < 60000 ? c.ci : null;
  if (!ci) { try { ci = await api("/api/git/ci?root=" + encodeURIComponent(root)); } catch (e) { return; } S.ciCache = {...(S.ciCache || {}), [root]: {t: Date.now(), ci}}; }
  const el = $("#branchChip"); if (!el || curRoot() !== root || !CI_TEXT[ci.summary]) return;
  $("#ciChip")?.remove();
  el.insertAdjacentHTML("beforeend", `<button class="chip ci ${esc(ci.summary)}" id="ciChip" title="${esc(ci.pr ? "#" + ci.pr.number + " " + ci.pr.title : ci.branch)}"><span class="cidot"></span>${CI_TEXT[ci.summary]}</button>`);
  $("#ciChip").onclick = () => togglePanel("git", true);
}
const PANELS = {cowork: ["progress", "outputs", "browser"], code: ["session", "diff", "files", "term", "git", "browser", "preview"]};
function curMode() { return S.cur?.view?.kind || "cowork"; }
// A chat with its own private folder has no repository, so it gets the simple tabs; a chat in a real folder gets
// the developer tabs when it is a code chat.
// Chat mode (a chat that was not started from the Code tab, even one in a folder) never gets the developer tabs
// (Changes, Files, Terminal, Git and CI): it gets Progress, Artifacts and Browser, in plain words.
function chatMode() {
  const v = S.cur?.view; if (!v) return S.mode !== "code";
  const row = v.code_mode === undefined ? (S.threads || []).find(t => t.id === v.id) : null;     // an older view lacks the flag: the list has it
  return !isCodeThread(row ? Object.assign({}, v, {code_mode: row.code_mode}) : v);
}
function panelSet() { const v = S.cur?.view; return !v || v.scratch || chatMode() ? chatMode() ? PANELS.cowork : ["session", ...PANELS.cowork] : v.worktree ? ["worktree", ...PANELS[curMode()]] : PANELS[curMode()]; }
function linkOf(pid) { return (S.pj.find(p => p.id === pid) || {}).link || null; }
function curRoot() { return S.cur?.view?.workdir || S.draft.project || linkOf(S.draft.pid)?.path || ""; }

/* ---------- modal focus: Tab stays inside the open dialog, and focus goes back to what opened it ---------- */
(() => {
  const FOC = 'a[href],button:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';
  // The first-run screen (body > .onb) covers the app like a dialog: Tab stays in it too, and the app behind is inert.
  const top = () => { const all = [...document.querySelectorAll("body > .scrim, body > .onb")].filter(e => !e.hidden); return all[all.length - 1] || null; };
  const openers = new WeakMap();
  // B9: while a modal is open the page behind it is inert: no focus, no clicks, hidden from screen readers.
  const syncInert = () => {
    const app = document.getElementById("app"); if (!app) return;
    const modal = top();
    if (modal) {
      app.inert = true;
      if (!modal.contains(document.activeElement) && !document.activeElement?.closest("#ctx,#pop")) { const t = modal.querySelector('[autofocus],.modal,[role=dialog]'); if (t) { if (!t.hasAttribute("tabindex") && !/^(BUTTON|INPUT|A)$/.test(t.tagName)) t.setAttribute("tabindex", "-1"); t.focus?.({preventScroll: true}); } }
    } else app.inert = false;
  };
  // The keyboard goes back to what opened the window, whether it is taken away at once or fades (byeScrim).
  const giveBack = n => { const o = n._toBox ? toBox : openers.get(n); if (o && (n._toBox || o.isConnected) && !top()) setTimeout(() => { const a = document.activeElement; if (!top() && (!a || a === document.body || n.contains(a))) n._toBox ? toBox() : o.focus?.({preventScroll: true}); }, 0); };
  const seen = x => !!x?.isConnected && x.getClientRects().length > 0;
  // Where typing goes: the message box, or the page when there is none.
  const toBox = window.toBox = () => { const i = $("#input"); (seen(i) ? i : $("#conv"))?.focus({preventScroll: true}); };
  // A sidebar or side panel that lies over the chat (a small window) works like a window: the keyboard goes into it, the
  // chat behind is inert, and closing it (back) gives the keyboard to what opened it. A panel counts only where it leaves too
  // little of the chat to work in (300px, which is what the usual panel leaves at 760px); in half a screen the chat beside it stays in use.
  // One that meshpool opened itself (S.panelOver false) never counts.
  let was = null, from = null;
  const beside = p => { const m = $("#main"), l = m.offsetLeft, r = p.offsetLeft; return Math.max(r - l, l + m.offsetWidth - r - p.offsetWidth); };     // how much of the chat it leaves
  window.overChat = () => {
    const a = $("#app"), p = $("#panel"); if (!a || !p) return null;
    if (narrow() && a.classList.contains("sideopen")) return $("#side");
    if (a.classList.contains("pvopen")) return innerWidth <= 980 && seen($("#pvp")) ? $("#pvp") : null;      // it lies over the whole window there (app.css .pvp)
    return S.panelOver !== false && innerWidth <= 980 && !p.hidden && !(beside(p) > 300) ? p : null;
  };
  // Beside a chat still in use the panel can lie over the button that opened it: the keyboard goes on in the panel then.
  window.panelHides = () => {
    const p = $("#panel"), b = document.activeElement?.closest("#main button"); if (!b || innerWidth > 980 || overChat()) return;
    let x = 0; for (let n = b; n; n = n.offsetParent) x += n.offsetLeft;      // where it will stand: the bar may still slide
    const l = p.offsetLeft; if (x + b.offsetWidth > l && x < l + p.offsetWidth) $("[role=tab][aria-selected=true]", p)?.focus({preventScroll: true});
  };
  window.syncOver = back => {
    const el = overChat(), a = document.activeElement, lost = () => { const x = document.activeElement; return !x || x === document.body || !seen(x) || !!x.closest("[inert]"); };
    if (el && el !== was && !was) from = a && a !== document.body && !el.contains(a) ? a : null;
    for (const k of $("#app")?.children || []) { const off = !!el && k !== el && !(k.id === "side" && innerWidth > 760 && el.id !== "pvp"); if (k.inert !== off) k.inert = off; }
    if (el && el !== was) { if (!top() && !el.contains(a)) (el.id === "pvp" ? el : $("[role=tab][aria-selected=true]", el) || $("button", el))?.focus({preventScroll: true}); }
    else if (back || (was && !el)) {
      const to = [was ? from : S.panelFrom, $("#showSide"), $("#panelBtn")];
      setTimeout(() => { if (!top() && lost()) { const t = back && to.find(x => seen(x) && !x.closest("[inert]")); t ? t.focus({preventScroll: true}) : toBox(); } }, 0);
    }
    was = el;
  };
  addEventListener("resize", () => syncOver());
  new MutationObserver(ms => {
    syncInert();
    for (const m of ms) {
      for (const n of m.addedNodes) if (n.nodeType === 1 && n.classList?.contains("scrim")) { openers.set(n, m.target === document.body ? lastFocus : null); n.addEventListener("mp:bye", () => { syncInert(); giveBack(n); }, {once: true}); }
      for (const n of m.removedNodes) if (n.nodeType === 1 && n.classList?.contains("scrim")) giveBack(n);
    }
  }).observe(document.body, {childList: true});
  let lastFocus = null;
  document.addEventListener("focusin", e => { if (!e.target.closest?.(".scrim, .onb")) lastFocus = e.target; }, true);
  document.addEventListener("keydown", e => {
    if (e.key !== "Tab") return;
    if (e.target.closest?.(".xterm")) return;         // the shell's own key there (it completes a name); Ctrl+F6 leaves the terminal
    // Tab in a menu closes it and goes on from what opened it; a list with a search box or buttons is left at its ends.
    const mn = $("#ctx, #pop:not(.inline)");
    if (mn?.contains(e.target)) { const f = [...mn.querySelectorAll(FOC)].filter(x => x.offsetParent !== null); if (mn.id === "ctx" || e.target === f[e.shiftKey ? 0 : f.length - 1]) { closeCtx(); closePop(); } else return; }
    const ov = overChat(), sc = top() || (ov?.contains(document.activeElement) ? ov : null); if (!sc) return;
    const f = [...sc.querySelectorAll(FOC)].filter(x => x.offsetParent !== null || x === document.activeElement);
    if (!f.length) return;
    const first = f[0], last = f[f.length - 1], a = document.activeElement;
    if (!sc.contains(a)) { e.preventDefault(); first.focus(); }
    else if (e.shiftKey && (a === first || a === sc)) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && a === last) { e.preventDefault(); first.focus(); }
  }, true);
})();

/* ---------- Back / Forward move between pages and chats ---------- */
(() => {
  let restoring = false, lastKey = "";
  window.navPush = key => {
    if (restoring || key === lastKey) return; lastKey = key;
    try { history.pushState({mp: key}, "", location.pathname + location.search + (/^#settings/.test(location.hash) ? "" : location.hash)); } catch (e) { /* sandboxed frames */ }
  };
  addEventListener("popstate", e => {
    const k = e.state?.mp; if (!k || typeof k !== "string") return;
    restoring = true; lastKey = k;
    try {
      const [t, id] = [k.slice(0, k.indexOf(":")), k.slice(k.indexOf(":") + 1)];
      if (t === "chat") openThread(id); else if (t === "page") goPage(id); else if (t === "project") openProject(id); else if (t === "new") newThread();
    } finally { setTimeout(() => { restoring = false; }, 0); }
  });
})();
