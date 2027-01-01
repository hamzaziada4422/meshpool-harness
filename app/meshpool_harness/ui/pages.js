/* Gallery pages: Projects, Artifacts, Scheduled tasks and Plugins. One pattern: a title, tabs, toolbar icons, an
   optional banner, then a grid of cards. Loaded before app.js; each page draws into #col when it is opened. */
"use strict";

const PAGE_TITLE = {projects: T("shell.projects"), artifacts: T("pages.artifacts"), scheduled: T("pages.scheduled"), plugins: T("shell.plugins"), memory: T("pages.memory"), work: T("shell.recap")};
function relDate(t) {
  t = Number(t) > 1e12 ? Number(t) / 1000 : Number(t); if (!t) return "";
  const d = Math.floor((Date.now() / 1000 - t) / 86400);
  if (d < 1) return "Today"; if (d === 1) return "Yesterday"; if (d < 7) return `${d} days ago`;
  return new Date(t * 1000).toLocaleDateString("en", {month: "short", day: "numeric", ...(new Date(t * 1000).getFullYear() !== new Date().getFullYear() ? {year: "numeric"} : {})});
}
const G = {tab: {}, q: {}, sort: {projects: "recent"}, view: "", find: {}};
function gHead(name, {tabs, tools = "", extra = ""}) {
  return `<header class="gh"><h1>${PAGE_TITLE[name]}</h1>${extra}${tools}</header>
    ${tabs && tabs.length > 1 ? `<div class="gbar"><div class="gtabs" role="tablist">${tabs.map(([k, l]) => `<button role="tab" data-gtab="${k}" aria-selected="${(G.tab[name] || tabs[0][0]) === k}">${esc(l)}</button>`).join("")}</div></div>` : ""}
    <div class="gfind" id="gfind" ${G.find[name] ? "" : "hidden"}><input id="gq" placeholder="${T("pages.search_in", {page: PAGE_TITLE[name].toLowerCase()})}" value="${esc(G.q[name] || "")}" aria-label="${T("pages.search_in", {page: PAGE_TITLE[name].toLowerCase()})}" autocomplete="off"></div>`;
}
const gBtn = (id, ic, tip, on) => `<button class="iconbtn gbtn ${on ? "on" : ""}" id="${id}" data-tip="${tip}" data-tip-pos="below" aria-label="${tip}">${ICON[ic]}</button>`;
function bindHead(name, redraw) {
  $$("[data-gtab]").forEach(b => b.onclick = () => { G.tab[name] = b.dataset.gtab; redraw(); });
  $("#gSearch")?.addEventListener("click", () => { G.find[name] = !G.find[name]; $("#gfind").hidden = !G.find[name]; if (G.find[name]) $("#gq").focus(); else { G.q[name] = ""; redraw(); } });
  $("#gq")?.addEventListener("input", e => { G.q[name] = e.target.value; const inp = e.target; clearTimeout(G.qT); G.qT = setTimeout(() => { const pos = inp.selectionStart; redraw(true); const nq = $("#gq"); if (nq && pos != null) { nq.focus({preventScroll: true}); try { nq.setSelectionRange(pos, pos); } catch {} } }, 120); });
  if (G.find[name]) { const q = $("#gq"); if (q && document.activeElement !== q && !G.noFocus) q.focus({preventScroll: true}); }
}
function drawPage(name) {
  if (S.view !== "page" || S.page !== name) return;
  ({projects: pageProjects, artifacts: pageArtifacts, scheduled: pageScheduled, plugins: pagePlugins,
    memory: window.pageMemory, work: window.pageYourWork})[name]?.();
}
const shell0 = html => { const c = $("#col"); if (c) c.innerHTML = `<div class="gal">${html}</div>`; };
const gcard = (id, inner, cls = "") => `<div class="gcard ${cls}" tabindex="0" data-id="${esc(id)}">${inner}</div>`;

/* ---------- Projects ---------- */
function pageProjects() {
  const q = (G.q.projects || "").toLowerCase();
  let list = S.pj.filter(p => !q || p.name.toLowerCase().includes(q) || (p.description || "").toLowerCase().includes(q));
  list = [...list].sort(G.sort.projects === "name" ? (a, z) => a.name.localeCompare(z.name) : (a, z) => (z.updated || 0) - (a.updated || 0));
  list = [...list.filter(p => p.pinned), ...list.filter(p => !p.pinned)];
  const cards = list.map(p => gcard(p.id, `<span class="gico">${ICON.stack}</span><span class="gt"><b>${esc(p.name)}</b><small>${esc(relDate(p.updated))}${p.link ? " · " + (p.link.type === "github" ? "GitHub" : "Folder") : ""}</small></span>${p.pinned ? `<span class="gpin" title="Pinned">${ICON.pin}</span>` : ""}<button class="iconbtn more" data-pmenu="${esc(p.id)}" aria-label="Options for ${esc(p.name)}">${ICON.more}</button>`, "proj")).join("");
  const body = cards ? `<div class="ggrid c2">${cards}</div>` : `<div class="gempty"><b>${q ? "No projects match." : "No projects yet."}</b><span>${q ? "Try fewer words." : "A project keeps related chats together, with its own instructions, files and memory."}</span></div>`;
  const keep = $("#gq") && document.activeElement === $("#gq");
  if (!$(".gal .gcards")) {
    shell0(gHead("projects", {tabs: [["all", "All projects"]], tools: `${S.pj.length ? gBtn("gSearch", "search", "Search", G.find.projects) + gBtn("gSort", "sort", "Sort") : ""}<button class="btn primary" id="gNew">${T("pages.new_project")}</button>`}) + `<div class="gcards" id="gcards"></div>`);
    $("#gNew").onclick = () => newProjectFlow();
    if ($("#gSort")) $("#gSort").onclick = e => ctxMenu({type: "click", currentTarget: e.currentTarget}, [["recent", "Recent activity"], ["name", "Name"]].map(([k, l]) => ({label: l, checked: G.sort.projects === k ? true : undefined, fn: () => { G.sort.projects = k; pageProjects(); }})));
    bindHead("projects", pageProjects);
  }
  $("#gcards").innerHTML = body;
  if (keep) $("#gq")?.focus();
  const grid = $("#gcards");
  grid.onclick = e => { const m = e.target.closest("[data-pmenu]"); if (m) { e.stopPropagation(); return projMenu({type: "click", currentTarget: m}, m.dataset.pmenu); } const c = e.target.closest(".gcard"); if (c) openProject(c.dataset.id); };
  grid.onkeydown = e => { if (e.key === "Enter" && e.target.classList.contains("gcard")) openProject(e.target.dataset.id); };
  grid.oncontextmenu = e => { const c = e.target.closest(".gcard"); if (c) { e.preventDefault(); projMenu(e, c.dataset.id); } };
}

/* ---------- Artifacts ---------- */
const MAKE = [
  ["Docs", "blue", "docx", "Write a Word document: "], ["Slides", "orange", "pptx", "Make a slide deck about "], ["Sheets", "green", "xlsx", "Build an Excel spreadsheet that "],
  ["PDF", "red", "pdf", "Make a PDF report on "], ["Data", "purple", "json", "Analyse the data I attach and "], ["Web page", "pink", "html", "Build a single web page that "],
];
const TYPE_IC = {Docs: "fdoc", Slides: "fdeck", Sheets: "fsheet", PDF: "pdf", Data: "data", Web: "webpage", "Web page": "webpage", Images: "fimg"};
async function pageArtifacts() {
  G.view = G.view || store("art_view") || "grid";
  if (!G.art) { shell0(`<header class="gh"><h1>${T('pages.artifacts')}</h1></header><div class="gskel">${Array(6).fill(`<div class="gcard sk"><div class="gth"></div><div class="gm"></div></div>`).join("")}</div>`); }
  let d;
  try { d = G.art = await api("/api/hub/artifacts"); } catch (e) { return shell0(`<header class="gh"><h1>${T('pages.artifacts')}</h1></header><div class="gempty"><b>Could not load artifacts.</b><span>${esc(e.message)}</span></div>`); }
  if (S.view !== "page" || S.page !== "artifacts") return;
  const draw = () => {
    const tab = G.tab.artifacts || "all", q = (G.q.artifacts || "").toLowerCase();
    const types = Object.keys(d.types);
    const list = d.artifacts.filter(a => (tab === "all" || a.type === tab) && (!q || a.name.toLowerCase().includes(q) || String(a.session_title || "").toLowerCase().includes(q)));
    const banner = store("art_banner_off") || !d.artifacts.length ? "" : `<div class="gbanner"><div><b>Everything meshpool makes lands here</b><span>Documents, sheets, decks and images from all your chats are collected on this page.</span></div><button class="iconbtn" id="gbX" aria-label="${T('composer.dismiss')}">${ICON.x}</button></div>`;
    const tiles = MAKE.map(([n, tint, ext, prompt]) => `<button class="mk ${tint}" data-mk="${esc(prompt)}"><span class="mkt">${ICON[TYPE_IC[n] || "file"]}</span><span class="mkl">${n}</span></button>`).join("");
    // the folder it is in (none for a chat with no folder: that one is named by an id), then the chat that made it
    const where = a => { const sub = a.path.includes("/") ? a.path.slice(0, a.path.lastIndexOf("/")) : OWN_DIR.test(a.root) ? "" : projName(a.root); return sub ? `<small class="gwhere" title="${esc(fileAt(a.root, a.path))}">in ${esc(sub)}</small>` : ""; };
    const from = a => { const t = String(a.session_title || "").trim(), gone = S.pendingDelete?.has(a.session_id);
      return `<small class="gfrom">${gone ? T('pages.from_deleted_chat') : T('pages.from_chat', {chat: `<button type="button" class="linkbtn gchat" data-chat="${esc(a.session_id)}" title="${esc(t && t !== "New chat" ? t : T('pages.open_the_chat'))}">${esc(t && t !== "New chat" ? t : T('pages.untitled_chat'))}</button>`})}</small>`; };
    const card = a => `<div class="gcard art ${G.view}" tabindex="0" data-open="${esc(a.id)}"><div class="gth ${a.tint}">${/^(png|jpe?g|gif|svg)$/.test(a.ext) ? `<img alt="" loading="lazy" src="/raw?t=${encodeURIComponent(MP.token)}&root=${encodeURIComponent(a.root)}&path=${encodeURIComponent(a.path)}">` : `<span class="gx">${ICON[TYPE_IC[a.type] || "file"]}<b>.${esc(a.ext)}</b></span>`}</div><div class="gm"><b title="${esc(a.name)}">${esc(a.name)}</b><small>${esc(a.type)} · ${esc(relDate(a.updated))}</small>${where(a)}${from(a)}</div></div>`;
    const body = list.length ? `<div class="ggrid ${G.view === "list" ? "c1" : "c3"}">${list.map(card).join("")}</div>` : `<div class="gempty"><b>${d.artifacts.length ? "No artifacts match." : "Nothing made yet."}</b><span>${d.artifacts.length ? "Try another type or fewer words." : "Ask meshpool for a document, a sheet or a deck. Files it makes show up here."}</span></div>`;
    shell0(gHead("artifacts", {tabs: [["all", "All"], ...types.map(t => [t, t])], tools: `${d.artifacts.length ? gBtn("gSearch", "search", T('composer.search'), G.find.artifacts) + gBtn("gView", G.view === "list" ? "grid" : "list", G.view === "list" ? "Grid view" : "List view") : ""}${d.artifacts.length ? gBtn("gPlus", "plus", "New artifact") : ""}`}) + banner + (d.artifacts.length ? "" : `<h2 class="gsub">Make something new</h2><div class="mkrow">${tiles}</div>`) + `<div id="gart">${body}</div>`);
    bindHead("artifacts", () => draw());
    $("#gbX")?.addEventListener("click", () => { store("art_banner_off", true); draw(); });
    if ($("#gView")) $("#gView").onclick = () => { G.view = G.view === "list" ? "grid" : "list"; store("art_view", G.view); draw(); };
    if ($("#gPlus")) $("#gPlus").onclick = e => newArtifact(e.currentTarget);
    $$("[data-mk]").forEach(b => b.onclick = () => { newThread(); const i = $("#input"); i.value = b.dataset.mk; i.focus(); i.dispatchEvent(new Event("input")); });
    const open = id => { const a = d.artifacts.find(x => x.id === id); if (a) openPreview(a.root, a.path); };
    // the file's own first page, not a generic icon (documents, decks, PDFs); so three versions can be told apart
    $$(".gcard.art[data-open]").forEach(c => { const a = d.artifacts.find(x => x.id === c.dataset.open); if (a && PV_THUMB_RX.test(a.path)) pvThumb(a.root, a.path, $(".gth", c)); });
    $$(".gchat").forEach(b => { b.onclick = e => { e.stopPropagation(); openThread(b.dataset.chat); }; b.onkeydown = e => e.stopPropagation(); });     // the chat, not the file its card opens
    $$("[data-open]").forEach(c => { c.onclick = () => open(c.dataset.open); c.onkeydown = e => { if (e.key === "Enter") open(c.dataset.open); }; c.oncontextmenu = e => { e.preventDefault(); const a = d.artifacts.find(x => x.id === c.dataset.open); ctxMenu(e, [{label: "Open", icon: ICON.files, fn: () => open(a.id)}, {label: T('pages.open_the_chat'), icon: ICON.chat, fn: () => openThread(a.session_id)}]); }; });
  };
  draw();
}
function newArtifact(anchor) {
  ctxMenu({type: "click", currentTarget: anchor || $("#gPlus") || $("#sideList")}, MAKE.map(([n, , , prompt]) => ({label: n, icon: ICON[TYPE_IC[n] || "file"], fn: () => { newThread(); const i = $("#input"); i.value = prompt; i.focus(); i.dispatchEvent(new Event("input")); }})));
}

/* ---------- Scheduled tasks ---------- */
const WHENS = [["daily", "Every day"], ["weekdays", "Every weekday"], ["weekly", "Every week"], ["hourly", "Every hour"], ["every", "Every few minutes"], ["once", "Once"], ["cron", "Custom (cron)"]];
const DAYS = [["mon", "Monday"], ["tue", "Tuesday"], ["wed", "Wednesday"], ["thu", "Thursday"], ["fri", "Friday"], ["sat", "Saturday"], ["sun", "Sunday"]];
// save(task) asks the server: the window stays, with all that was typed, until the task is taken, and says why one is not.
function taskDialog(t = {}, save = null) {
  // The task's own folder is always in the list, also when it is gone: an edit is how such a task gets its new place.
  let at = t.folder || "", picking = false;
  const folders = () => { const ps = S.projects || [], own = [...new Set([t.folder, at])].filter(f => f && !ps.some(p => p.path === f)).map(f => ({path: f, name: projName(f)}));
    return `<option value="">Default folder</option>${[...own, ...ps].map(p => `<option value="${esc(p.path)}">${esc(p.name)}${p.exists === false || t.folder_gone && p.path === t.folder ? ` (${esc(T("onb.not_found"))})` : ""}</option>`).join("")}<option value="?">${esc(T("composer.choose_a_folder_2"))}</option>`; };
  const folder = `<label class="field"><span>Folder</span><select id="tkFolder">${folders()}</select>${t.folder_gone ? `<small class="res bad">${esc(T("folder.gone"))}</small>` : ""}</label>`;
  return new Promise(res => {
    const sc = document.createElement("div"); sc.className = "scrim dlg-scrim";
    sc.innerHTML = `<div class="dlg wide" role="dialog" aria-modal="true" aria-label="${t.id ? "Edit task" : "New task"}"><h3>${t.id ? "Edit task" : "New task"}</h3>
      <label class="field"><span>Name</span><input id="tkName" value="${esc(t.name || "")}" placeholder="Morning briefing" maxlength="80"></label>
      <label class="field"><span>What should meshpool do?</span><textarea id="tkPrompt" rows="4" placeholder="Describe the task as you would to a colleague.">${esc(t.prompt || "")}</textarea></label>
      <div class="tkrow"><label class="field"><span>Repeat</span><select id="tkWhen">${WHENS.map(([k, l]) => `<option value="${k}" ${k === (t.when || "daily") ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      <label class="field" id="tkDayF"><span>Day</span><select id="tkDay">${DAYS.map(([k, l]) => `<option value="${k}" ${k === (t.day || "mon") ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      <label class="field" id="tkTimeF"><span>Time</span><input id="tkTime" type="time" value="${esc(t.time || "09:00")}"></label>
      <label class="field" id="tkMinF"><span>Minutes</span><input id="tkMin" type="number" min="15" value="${t.minutes || 60}"></label>
      <label class="field" id="tkAtF"><span>Date and time</span><input id="tkAt" type="datetime-local" value="${esc(t.at || "")}"></label>
      <label class="field" id="tkCronF"><span>Cron schedule</span><input id="tkCron" value="${esc(t.cron || "")}" placeholder="30 8 * * 1-5" spellcheck="false"></label></div>
      ${t.id ? folder : `<div class="tkrow"><label class="field"><span>Mode</span><select id="tkKind"><option value="cowork" ${t.kind === "code" ? "" : "selected"}>Work</option><option value="code" ${t.kind === "code" ? "selected" : ""}>Code</option></select></label>
      ${folder}</div>`}
      <label class="field" id="tkSkipF"><span>Skip a run that is missed by more than (hours)</span><input id="tkSkip" type="number" min="0" step="1" value="${t.skip_if_missed_h || ""}" placeholder="Never skip: run it late"></label>
      <label class="switchrow"><input type="checkbox" id="tkChange" ${t.only_on_change ? "checked" : ""}> Only tell me when something changed</label>
      <p class="res bad" id="tkErr" role="alert" hidden></p>
      <div class="row"><button class="btn" data-a="0">Cancel</button><button class="btn primary" data-a="1">${t.id ? "Save task" : "Create task"}</button></div></div>`;
    document.body.appendChild(sc);
    const touched = new Set();
    for (const [k, id] of [["time", "tkTime"], ["day", "tkDay"], ["minutes", "tkMin"], ["at", "tkAt"], ["cron", "tkCron"], ["only_on_change", "tkChange"], ["skip_if_missed_h", "tkSkip"]]) $("#" + id, sc).addEventListener("change", () => touched.add(k));
    const show = () => { const w = $("#tkWhen", sc).value; $("#tkDayF", sc).hidden = w !== "weekly"; $("#tkTimeF", sc).hidden = !["daily", "weekdays", "weekly"].includes(w); $("#tkMinF", sc).hidden = w !== "every"; $("#tkAtF", sc).hidden = w !== "once"; $("#tkCronF", sc).hidden = w !== "cron"; };
    $("#tkWhen", sc).onchange = show; show();
    const fo = $("#tkFolder", sc); fo.value = at;
    fo.onchange = async () => {
      if (fo.value !== "?") { at = fo.value; return; }
      fo.value = at; picking = true;
      const r = await pickProject({noHome: true}); picking = false;
      if (r?.picked) at = r.picked;
      fo.innerHTML = folders(); fo.value = at;
    };
    let asking = false;                            // closed while the server is asked: what came of it is said all the same
    const shut = () => { sc.remove(); document.removeEventListener("keydown", key, true); };
    const done = v => { shut(); if (!asking) res(v); };
    const wrong = (text, at) => { const e = $("#tkErr", sc); e.textContent = text; e.hidden = !text; if (text) e.scrollIntoView({block: "nearest"}); at?.focus(); };
    const key = e => { if (e.key === "Escape" && !picking) { e.stopPropagation(); done(null); } };
    document.addEventListener("keydown", key, true);
    sc.addEventListener("mousedown", e => { if (e.target === sc) done(null); });
    $("[data-a='0']", sc).onclick = () => done(null);
    $("[data-a='1']", sc).onclick = async () => {
      if (asking) return;
      wrong("");
      const v = {name: $("#tkName", sc).value.trim(), prompt: $("#tkPrompt", sc).value.trim(), when: $("#tkWhen", sc).value, time: $("#tkTime", sc).value, day: $("#tkDay", sc).value, minutes: +$("#tkMin", sc).value || 60, at: $("#tkAt", sc).value, cron: $("#tkCron", sc).value.trim(), only_on_change: $("#tkChange", sc).checked, skip_if_missed_h: +$("#tkSkip", sc).value || 0};
      if (t.id) {                                  // editing: send only what the person changed, never the dialog's defaults
        const init = {when: t.when || "daily", time: t.time || "09:00", day: t.day || "mon", minutes: t.minutes || 60, at: t.at || "", only_on_change: !!t.only_on_change, skip_if_missed_h: t.skip_if_missed_h || 0};
        init.cron = t.cron || "";
        if (v.when === init.when) for (const k of ["time", "day", "minutes", "at", "cron"]) if (v[k] === init[k] && !touched.has(k)) delete v[k];
        if (v.only_on_change === init.only_on_change && !touched.has("only_on_change")) delete v.only_on_change;
        if (v.skip_if_missed_h === init.skip_if_missed_h && !touched.has("skip_if_missed_h")) delete v.skip_if_missed_h;
        if (v.when === init.when && t.when === undefined) delete v.when;
        if (at !== (t.folder || "")) v.folder = at;
      } else {
        v.kind = $("#tkKind", sc)?.value || t.kind || "cowork";
        if (at) v.folder = at;
        if (v.when !== "cron") delete v.cron;
      }
      if (!v.prompt) { $("#tkPrompt", sc).focus(); return; }
      if (v.when === "cron" && !$("#tkCron", sc).value.trim()) { $("#tkCron", sc).focus(); return; }
      const min = $("#tkMin", sc), time = $("#tkTime", sc), skip = $("#tkSkip", sc);
      if (!$("#tkMinF", sc).hidden && !(min.value && min.checkValidity())) return wrong(T("tasks.minutes"), min);
      if (!$("#tkTimeF", sc).hidden && !time.value) return wrong(T("tasks.time"), time);
      if (skip.validity.badInput || +skip.value < 0) return wrong(T("tasks.skip"), skip);
      if (!save) return done(v);
      asking = true; let why = "";
      try { await save(v); } catch (e) { why = errWords(e.message); }
      asking = false;
      if (!why) return done(v);
      if (sc.isConnected) return wrong(why);
      toast(why, 5000); res(null);
    };
    $("#tkName", sc).focus();
  });
}
async function taskSave(v, id) {
  await post("/api/assistant", id ? {action: "task_update", id, ...v} : {action: "task_add", ...v}); toast(id ? "Task saved" : "Task created");
}
// The page follows the tasks while it is open: every 4 s while one runs, every 20 s otherwise. `tkDraw` draws it anew with what was
// read, `tkSeen` is what it shows. Nothing is read or drawn under a dialog or a menu; the search, its focus and its text stay.
let tkTimer = 0, tkAsked = 0, tkSeen = "", tkDraw = null;
const tkOpen = () => S.view === "page" && S.page === "scheduled";
const tkBusy = () => document.hidden || $(".scrim:not([hidden]), #ctx");
function tkNext() { clearTimeout(tkTimer); tkTimer = setTimeout(tkLook, tkBusy() || tkSeen.includes('"running":true') ? 4000 : 20000); }
async function tkLook() {
  clearTimeout(tkTimer);
  if (!tkOpen() || !tkDraw) return;
  if (!tkBusy()) {
    const n = tkAsked, d = await api("/api/hub/scheduled").catch(() => null);
    if (!tkOpen() || n !== tkAsked) return;                // left, or drawn anew meanwhile: that one goes on
    if (d && JSON.stringify(d) !== tkSeen && !tkBusy()) tkDraw(d);
  }
  tkNext();
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) tkLook(); });
async function pageScheduled() {
  let d;
  const asked = ++tkAsked;
  try { d = await api("/api/hub/scheduled"); } catch (e) { return shell0(`<header class="gh"><h1>${PAGE_TITLE.scheduled}</h1></header><div class="gempty"><b>Could not load tasks.</b><span>${esc(e.message)}</span></div>`); }
  if (!tkOpen() || asked !== tkAsked) return;
  const body = () => {
    const tab = G.tab.scheduled || "yours", q = (G.q.scheduled || "").toLowerCase();
    const tasks = d.tasks.filter(t => !q || t.name.toLowerCase().includes(q) || t.prompt.toLowerCase().includes(q));
    const card = t => gcard(t.id, `<div class="gt"><b>${esc(t.name)}</b>${t.unread ? `<i class="bdot" aria-label="Unread result"></i>` : ""}<p class="clip2">${esc(t.prompt)}</p><small class="st ${t.enabled ? "on" : ""}">${esc(t.status)} · ${esc(t.schedule)}</small>${t.error ? `<small class="st bad">Could not start: ${esc(t.error)}</small>` : ""}${t.invalid ? `<small class="st bad">${esc(t.invalid)}</small>` : ""}${t.skipped ? `<small>Skipped a run: ${esc(t.skipped)}</small>` : ""}${t.running ? `<small>Running now</small>` : ""}${t.project ? `<span class="gchip" title="${esc(t.project)}">${ICON.stack}<span>${esc(t.project)}</span></span>` : ""}</div><button class="iconbtn more" data-tk="${esc(t.id)}" aria-label="Options for ${esc(t.name)}">${ICON.more}</button>`, "task");
    const tpl = (t, i) => gcard("t" + i, `<div class="gt"><b>${esc(t.name)}</b><p class="clip2">${esc(t.prompt)}</p><small>${esc(WHENS.find(w => w[0] === t.when)?.[1] || "")}${t.time ? " at " + t.time : ""}</small></div>`, "task tpl");
    return tab === "templates" ? `<div class="ggrid c2">${d.templates.map(tpl).join("")}</div>` : tasks.length ? `<div class="ggrid c2">${tasks.map(card).join("")}</div>` : `<div class="gempty"><b>${q ? "No tasks match." : "No scheduled tasks yet."}</b><span>${q ? "Try fewer words." : "Have meshpool do something for you on a schedule: a daily briefing, a weekly recap, a repository check."}</span></div>`;
  };
  const draw = () => {
    shell0(gHead("scheduled", {tabs: [["yours", "Yours"], ["templates", "Templates"]], tools: `${d.tasks.length ? gBtn("gSearch", "search", "Search", G.find.scheduled) : ""}<button class="btn primary split" id="tkNew">${T("pages.new_task")}<span class="sd">${ICON.chev}</span></button>`}) + (d.problem ? `<div class="gempty"><b>Your scheduled tasks could not be read.</b><span>${esc(d.problem)}</span><button class="btn" id="tkReset">Start fresh</button></div>` : "") + `<div id="gtk">${body()}</div>`);
    $("#tkReset")?.addEventListener("click", async () => { try { await post("/api/assistant", {action: "tasks_reset"}); pageScheduled(); } catch (err) { toast(err.message); } });
    bindHead("scheduled", () => draw());
    $("#tkNew").onclick = () => add();
    if ((G.tab.scheduled || "yours") === "yours") closedApp011();
    bind();
  };
  const add = async preset => { if (await taskDialog(preset, taskSave)) { await loadAccount(); pageScheduled(); } };
  const bind = () => {
    $$(".gcard.tpl").forEach(c => c.onclick = () => add(d.templates[+c.dataset.id.slice(1)]));
    $$(".gcard.task:not(.tpl)").forEach(c => {
      const t = d.tasks.find(x => x.id === c.dataset.id);
      const open = () => t.last_thread ? openThread(t.last_thread) : add2(t);
      const add2 = async t0 => { if (await taskDialog(t0, v => taskSave(v, t0.id))) pageScheduled(); };
      c.onclick = e => { if (e.target.closest("[data-tk]")) return; open(); };
      c.querySelector("[data-tk]").onclick = e => ctxMenu({type: "click", currentTarget: e.currentTarget}, [
        ...(t.last_thread ? [{label: "Open the last run", icon: ICON.chat, fn: () => openThread(t.last_thread)}] : []),
        {label: "Run now", icon: ICON.bolt, fn: async () => { try { const r = await post("/api/assistant", {action: "task_run", id: t.id}); toast("Started"); loadThreads(); if (r.thread) openThread(r.thread); } catch (err) { toast(err.message); } }},
        {label: "Edit", icon: ICON.pencil, fn: () => add2(t)},
        {label: t.enabled ? "Pause" : t.status === "Done" ? "Run again at a new time" : "Resume", icon: ICON.clock, fn: async () => { if (t.status === "Done") return add2(t); try { await post("/api/assistant", {action: "task_update", id: t.id, enabled: !t.enabled}); pageScheduled(); } catch (err) { toast(err.message); } }},
        {sep: true},
        {label: "Delete", icon: ICON.trash, danger: true, fn: async () => { if (await ask({title: `Delete “${clip(t.name, 40)}”?`, text: "It stops running. Chats it already made stay.", ok: "Delete task", cancel: "Keep task", danger: true})) { await post("/api/assistant", {action: "task_delete", id: t.id}); pageScheduled(); } }},
      ]);
    });
  };
  // Only the cards, so the place on the page, the tab and the search stay; the whole page when the first task came or the last went.
  tkDraw = now => {
    const grid = $("#gtk > .ggrid, #gtk > .gempty"), whole = !grid || !now.tasks.length !== !d.tasks.length || (now.problem || "") !== (d.problem || "");
    const f = document.activeElement, id = grid?.contains(f) && f.closest(".gcard")?.dataset.id;
    d = now; tkSeen = JSON.stringify(d);
    if (whole) return draw();
    grid.outerHTML = body(); bind();
    if (id) $(`#gtk .gcard[data-id="${CSS.escape(id)}"]${f.dataset.tk ? " [data-tk]" : ""}`)?.focus({preventScroll: true});
  };
  tkSeen = JSON.stringify(d); draw(); tkNext();
}

/* ---------- Plugins ---------- */
const PLUGIN_SUB = {connector: "Connector", skill: "Skill", plugin: "Plugin"};
// A skill's folder name as a title for the Plugins page: "analyse-data" reads "Analyse data" (UI audit, Dec 2026).
// Names with capitals or spaces are the author's own and stay as written.
const skillTitle = n => /^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(n || "") ? (n.charAt(0).toUpperCase() + n.slice(1)).replace(/[-_]+/g, " ") : (n || "");
// Connect goes straight to that service on the Connectors page: its sign-in starts when one click does it (Connect,
// Turn on), its set-up guide opens when it needs one, otherwise the row is brought into view with its first field ready (a token).
function connectApp(id) {
  openSettings("connectors"); let n = 0;
  const t = setInterval(() => {
    const li = document.querySelector(`.modal #cnl > li[data-id="${CSS.escape(id)}"]`);
    if (!li && ++n < 40) return;
    clearInterval(t); if (!li) return;
    li.scrollIntoView({block: "center"}); li.classList.add("flash"); setTimeout(() => li.classList.remove("flash"), 1600);
    const go = li.querySelector("[data-go], [data-turnon], [data-msdev], [data-terminal], [data-ghdev], [data-main][aria-expanded=false]");
    if (go) { go.focus({preventScroll: true}); go.click(); } else li.querySelector("input:not([type=checkbox])")?.focus({preventScroll: true});
  }, 100);
}
async function pagePlugins() {
  const kept = !!G.plg;                              // seen before: drawn at once, then brought up to date
  if (!kept) shell0(`<header class="gh"><h1>${T('shell.plugins')}</h1></header><div class="gskel">${Array(4).fill(`<div class="gcard sk"><div class="gm"></div></div>`).join("")}</div>`);
  else plgDraw();
  const had = kept ? JSON.stringify(G.plg) : "";
  try { const [c, sk, pl] = await Promise.all([api("/api/connectors"), api("/api/skills"), api("/api/plugins").catch(() => ({plugins: [], catalog: []})),
    S.officeSt || api("/api/office").then(r => { S.officeSt = r; }, () => {}), loadMarks()]); S.connCache = c.connectors; S.skills = sk.skills; S.skillProblems = sk.problems || []; G.plg = {conns: c.connectors, skills: sk.skills, problems: sk.problems || [], plugins: pl.plugins || [], catalog: pl.catalog || []}; }
  catch (e) { if (kept || S.view !== "page" || S.page !== "plugins") return; return shell0(`<header class="gh"><h1>${T('shell.plugins')}</h1></header><div class="gempty"><b>Could not load plugins.</b><span>${esc(e.message)}</span></div>`); }
  if (S.view !== "page" || S.page !== "plugins") return;
  if (!kept || JSON.stringify(G.plg) !== had) plgDraw();
}
/* The title, the search and the tabs are drawn once and stay; only the list below them is drawn again. Before, every
   switch, tab and letter typed drew the whole page: the focus was lost, and a new tab opened at the old tab's place,
   often far below its first row (0.0.52). plgDraw(true) shows another list, so it starts at its top. */
function plgDraw(top) {
  /* 0.0.43: the page leads with bundles (what a non-technical user turns on: "Finance kit"), each switched on or off
     right here; connected services next, with their switch; then services to connect, which start the sign-in at
     once. Single skills (more than a hundred ship) are one summary line on the first view and a list with switches
     under Skills, instead of the first six of them filling "Your plugins" with the same grey letter. */
  const hue = s => { let h = 0; for (const ch of String(s)) h = (h * 31 + ch.charCodeAt(0)) % 360; return h; };
  const logo = (name, icon) => `<span class="plogo" style="--hue:${hue(name)}">${icon || esc(String(name).slice(0, 1).toUpperCase())}</span>`;
  const sw = (attr, on, label) => `<label class="switch" title="${on ? "On" : "Off"}"><input type="checkbox" ${attr} ${on ? "checked" : ""} aria-label="${esc(label)}"><span></span></label>`;
  const clogo = c => connLogo(c, "plogo");
  const host = c => c.custom ? (() => { try { return new URL(c.url || "https://custom.local").host; } catch { return c.name || "Custom"; } })() : "meshpool directory";
  const draw = plgDraw, conv = $("#conv");
  {
    const {conns, skills, plugins, catalog} = G.plg, tab = G.tab.plugins || "all", q = (G.q.plugins || "").toLowerCase();
    const hit = (...xs) => !q || xs.join(" ").toLowerCase().includes(q);
    const bundles = [
      ...catalog.map(g => ({kind: "pb", id: g.id, name: g.name, desc: g.description, on: g.enabled, partly: g.partly, n: g.agents ? `${g.agents.length} sub-agents` : `${g.skills.length} skills`})),
      ...plugins.map(p => ({kind: "pi", id: p.name, name: p.name, desc: p.description || "", on: p.enabled, n: `${(p.skills || []).length} skills${p.version ? " · v" + p.version : ""}`})),
    ].filter(x => hit(x.name, x.desc));
    const connected = conns.filter(c => c.connected && hit(c.name, c.description));
    // M39: the first view leads with what a finance user knows: market data, then mail, calendar and files; the rest,
    // developer tools included, are one click or one search away. The server sends the list in that order.
    const moreAll = conns.filter(c => !c.connected && hit(c.name, c.description, c.keywords));
    const of = (n, ...g) => moreAll.filter(c => g.includes(c.category)).slice(0, n);
    const more = q || G.plgMoreAll || tab === "connectors" ? moreAll : [...of(6, "Market data and research"), ...of(6, "Email and calendar", "Files and documents")];
    const hiddenMore = moreAll.length - more.length;
    const sks = skills.filter(s => hit(skillTitle(s.name), s.description, s.name)), skOn = skills.filter(s => s.enabled).length;
    const card = x => `<li class="pbcard${x.on ? " on" : ""}" data-k="${x.kind}:${esc(x.id)}">${logo(x.name, ICON.bundles)}<span class="pt"><b>${esc(x.name)}</b><small class="pdesc">${esc(clip(x.desc, 120))}</small><small>${esc(x.n)}${x.partly ? " · some on" : ""}</small></span>${sw(`data-${x.kind}="${esc(x.id)}"`, x.on, "Use " + x.name)}</li>`;
    const crow = c => `<li class="prow" data-k="connector:${esc(c.id)}">${clogo(c)}<span class="pt"><b>${esc(c.name)}</b><small>${PLUGIN_SUB.connector} · ${esc(host(c))}</small></span>${sw(`data-con="${esc(c.id)}"`, c.enabled, "Use " + c.name)}<button class="iconbtn more" data-pm="connector:${esc(c.id)}" aria-label="Options for ${esc(c.name)}">${ICON.more}</button></li>`;
    const srow = s => `<li class="prow" data-k="skill:${esc(s.id)}">${logo(s.name, ICON.skill)}<span class="pt"><b>${esc(skillTitle(s.name))}</b><small>${esc(clip(s.description || "", 110))}</small></span>${sw(`data-sk="${esc(s.id)}"`, s.enabled, "Use " + skillTitle(s.name))}</li>`;
    const head = (t, extra = "") => `<div class="gline"><h2 class="gsub">${t}</h2>${extra}</div>`;
    const SK_FIRST = 30, skShown = q || G.plgAll ? sks : sks.slice(0, SK_FIRST);
    const parts = [];
    if (tab === "all" || tab === "bundles")
      parts.push(head("Bundles", `<button class="linkbtn" id="plInstall">Install a bundle ${ICON.chevR}</button>`) + (bundles.length ? `<ul class="pbgrid">${bundles.map(card).join("")}</ul>` : `<div class="gempty"><b>No bundles match.</b></div>`));
    if (tab === "all" && S.officeSt && hit("PowerPoint Excel Word Office add-in")) parts.push(head(T("plugins.in_office")) + `<ul class="plist"><li class="prow sum" id="plOffice" data-k="office" tabindex="0" role="button">${logo("office", ICON.office)}<span class="pt"><b>PowerPoint, Excel and Word</b><small>${T(S.officeSt.manifest ? "plugins.office_added" : "plugins.add_office")}</small></span>${ICON.chevR}</li></ul>`);
    if (tab === "all" || tab === "connectors") {
      parts.push(head("Connected") + (connected.length ? `<ul class="plist">${connected.map(crow).join("")}</ul>` : `<div class="gempty"><b>Nothing connected yet.</b><span>Pick a service below to sign in. It takes a few clicks.</span></div>`));
      if (more.length) parts.push(head("Available to connect") + `<ul class="pcols">${more.slice(0, tab === "connectors" ? 200 : 24).map(c => `<li class="pcard" data-conn="${esc(c.id)}" tabindex="0" role="button">${clogo(c)}<span class="pt"><b>${esc(c.name)}</b><small>${esc(clip(c.description || "", 90))}</small></span><span class="pgo">Connect</span></li>`).join("")}</ul>${hiddenMore > 0 ? `<button class="linkbtn" id="plMoreAll">${T("plugins.show_more").replace("{n}", hiddenMore)}</button>` : ""}`);
    }
    if (tab === "all") parts.push(head("Skills") + `<ul class="plist"><li class="prow sum" id="plSkills" tabindex="0" role="button">${logo("skills", ICON.skill)}<span class="pt"><b>${skOn} of ${skills.length} skills on</b><small>Instructions for one kind of task. Bundles turn them on in groups.</small></span>${ICON.chevR}</li></ul>`);
    if (tab === "skills") {
      if ((G.plg.problems || []).length) parts.push(`<div class="res bad" id="plSkBad" role="status">${skillProblemsHtml(G.plg.problems)}</div>`);
      parts.push(head(`Skills <span class="gcount">${skOn} on</span>`, `<button class="linkbtn" id="plNewSkill">Create or import ${ICON.chevR}</button>`) + (sks.length ? `<ul class="plist">${skShown.map(srow).join("")}</ul>${sks.length > skShown.length ? `<button class="linkbtn" id="plAll">Show all ${sks.length}</button>` : ""}` : `<div class="gempty"><b>No skills match.</b></div>`));
    }
    if (!$("#plBody")) shell0(`<header class="gh"><h1>${T('shell.plugins')}</h1><button class="iconbtn gbtn" id="plMore" aria-label="More" aria-haspopup="menu">${ICON.more}</button><button class="btn primary split" id="plAdd">Add<span class="sd">${ICON.chev}</span></button></header>
      <div class="gbar stick"><label class="gsearch">${ICON.search}<input id="gq" placeholder="Search plugins" value="${esc(G.q.plugins || "")}" aria-label="Search plugins" autocomplete="off"></label><div class="gtabs pills" role="tablist">${[["all", "All"], ["bundles", "Bundles"], ["connectors", "Connectors"], ["skills", "Skills"]].map(([k, l]) => `<button role="tab" data-gtab="${k}" aria-selected="${tab === k}">${l}</button>`).join("")}</div></div>
      <div id="plBody"></div>`);
    const body = $("#plBody"), act = body.contains(document.activeElement) ? document.activeElement : null, row = act?.closest("[data-k]")?.dataset.k;
    body.innerHTML = parts.join("");
    $$("[data-gtab]").forEach(b => b.setAttribute("aria-selected", String(b.dataset.gtab === tab)));
    if (top) conv.scrollTop = 0;
    if (row) $(`[data-k="${CSS.escape(row)}"] ${act.tagName.toLowerCase()}`, body)?.focus({preventScroll: true});
    else if (act) conv.focus({preventScroll: true});   // what was pressed is gone (Show more): the keys keep scrolling the page
    const refresh = () => { G.plg = null; return pagePlugins(); };
    $("#plMoreAll")?.addEventListener("click", () => { G.plgMoreAll = true; draw(); });
    $$("[data-gtab]").forEach(b => b.onclick = () => { G.tab.plugins = b.dataset.gtab; draw(true); });
    $("#gq").oninput = e => { G.q.plugins = e.target.value; clearTimeout(G.qT); G.qT = setTimeout(() => { if ($("#plBody")) draw(true); }, 150); };
    $("#plAll")?.addEventListener("click", () => { G.plgAll = true; draw(); });
    { const o = $("#plOffice"), go = () => openSettings("office"); if (o) { o.onclick = go; o.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } }; } }
    { const s = $("#plSkills"), go = () => { G.tab.plugins = "skills"; draw(true); }; if (s) { s.onclick = go; s.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } }; } }
    $("#plInstall")?.addEventListener("click", () => openSettings("plugins"));
    $("#plNewSkill")?.addEventListener("click", () => openSettings("skills"));
    $("#plMore").onclick = e => ctxMenu({type: "click", currentTarget: e.currentTarget}, [{label: "Plugin settings", icon: ICON.gear, fn: () => openSettings("plugins")}, {label: "Refresh", icon: ICON.refresh, fn: refresh}]);
    $("#plAdd").onclick = e => ctxMenu({type: "click", currentTarget: e.currentTarget}, [
      {label: "Connect a service", icon: ICON.plug, fn: () => openSettings("connectors")}, {label: "Add a custom connector", icon: ICON.link, fn: () => openSettings("mcp")},
      {label: "Install a plugin", icon: ICON.dl, fn: () => openSettings("plugins")}, {label: "Create or import a skill", icon: ICON.skill, fn: () => openSettings("skills")}]);
    // A switch acts at once; a failure puts it back and says why.
    const flip = (sel, call, after) => $$(sel).forEach(i => i.onchange = async () => {
      const key = i.closest("[data-k]").dataset.k, mine = i === document.activeElement; i.disabled = true;   // a disabled switch drops the focus: it gets it back below
      try { const r = await call(i); if (after) after(r, i); } catch (err) { i.checked = !i.checked; toast(err.message); }
      i.disabled = false; i.closest("label").title = i.checked ? "On" : "Off"; i.closest(".pbcard")?.classList.toggle("on", i.checked);
      if (mine && document.activeElement === document.body) $(`#plBody [data-k="${CSS.escape(key)}"] input`)?.focus({preventScroll: true});
    });
    const bundle = async (kind, i) => { const r = await post("/api/plugins", {action: "enable", name: i.dataset[kind], on: i.checked}); G.plg.plugins = r.plugins || G.plg.plugins; G.plg.catalog = r.catalog || G.plg.catalog; await loadSkills(); G.plg.skills = S.skills; return r; };
    flip("[data-pb]", i => bundle("pb", i), r => { toast(r?.note || "Saved. New chats use it."); draw(); });
    flip("[data-pi]", i => bundle("pi", i), () => { toast("Saved. New chats use it."); draw(); });
    flip("[data-con]", i => post("/api/connectors", {action: "enable", id: i.dataset.con, on: i.checked}), (r, i) => { const c = G.plg.conns.find(x => x.id === i.dataset.con); if (c) c.enabled = i.checked; });
    flip("[data-sk]", async i => { const r = await post("/api/skills", {action: "toggle", id: i.dataset.sk, on: i.checked}); S.skills = G.plg.skills = r.skills; const n = $(".gcount"); if (n) n.textContent = `${r.skills.filter(s => s.enabled).length} on`; return r; });
    $$("[data-conn]").forEach(c => { c.onclick = () => connectApp(c.dataset.conn); c.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); connectApp(c.dataset.conn); } }; });
    $$("[data-pm]").forEach(b => b.onclick = () => {
      ctxMenu({type: "click", currentTarget: b}, [{label: "Manage", icon: ICON.gear, fn: () => openSettings("connectors")}]);
    });
  }
}

/* "Also run when Meshpool is closed": registers the system job (cron, launchd or Task Scheduler) */
async function closedApp011() {
  let st; try { st = await api("/api/scheduler"); } catch (e) { return; }
  if (!st.available || $("#closedApp")) return;
  const host = $(".ggrid, .gempty")?.parentElement;
  if (!host) return;
  const row = document.createElement("div"); row.id = "closedApp"; row.className = "closedapp";
  row.innerHTML = `<label class="switchrow"><input type="checkbox" ${st.installed ? "checked" : ""}> Also run tasks when meshpool is closed</label><small>${st.installed ? "On. Your computer checks every 10 minutes." : "Off. Tasks run only while meshpool is open."}</small>`;
  host.appendChild(row);
  $("input", row).onchange = async e => { try { const r = await post("/api/scheduler", {on: e.target.checked}); toast(r.message || "Saved"); $("small", row).textContent = r.installed ? "On. Your computer checks every 10 minutes." : "Off. Tasks run only while meshpool is open."; } catch (err) { toast(err.message); e.target.checked = !e.target.checked; } };
}
