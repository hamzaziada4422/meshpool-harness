/* Gallery pages: Projects, Artifacts, Scheduled tasks and Plugins. One pattern: a title, tabs, toolbar icons, an
   optional banner, then a grid of cards. Loaded before app.js; each page draws into #col when it is opened. */
"use strict";

const PAGE_TITLE = {projects: T("shell.projects"), artifacts: T("pages.artifacts"), scheduled: T("pages.scheduled"), plugins: T("shell.plugins"), memory: T("pages.memory"), work: T("shell.recap")};
const LOCALE = MP_LANG === "ar" ? "ar-u-nu-latn" : "en";
function relDate(t) {
  t = Number(t) > 1e12 ? Number(t) / 1000 : Number(t); if (!t) return "";
  const d = Math.floor((Date.now() / 1000 - t) / 86400);
  if (d < 1) return T("pages.today"); if (d === 1) return T("pages.yesterday"); if (d < 7) return T("pages.days_ago", {num: d});
  return new Date(t * 1000).toLocaleDateString(LOCALE, {month: "short", day: "numeric", ...(new Date(t * 1000).getFullYear() !== new Date().getFullYear() ? {year: "numeric"} : {})});
}
// "today 19:01", "tomorrow 09:00", "Thu 25 Dec 09:00": for a sentence.
function dayTime(t) {
  const d = new Date(t * 1000), day = x => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime(), n = Math.round((day(d) - day(new Date())) / 86400000);
  const word = {"-1": "pages.w_yesterday", 0: "pages.w_today", 1: "pages.w_tomorrow"}[n];
  return `${word ? T(word) : d.toLocaleDateString(LOCALE, {weekday: "short", day: "numeric", month: "short"})} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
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
const gcard = (id, inner, cls = "") => `<div class="gcard ${cls}" data-id="${esc(id)}">${inner}</div>`;
// The name on a card is its button: the keyboard and a screen reader open the card with it, the mouse anywhere on the card.
const gName = (name, label) => `<b title="${esc(name)}"><button type="button" class="gname" aria-label="${esc(label)}">${esc(name)}</button></b>`;

/* ---------- Projects ---------- */
function pageProjects() {
  const q = (G.q.projects || "").toLowerCase();
  let list = S.pj.filter(p => !q || p.name.toLowerCase().includes(q) || (p.description || "").toLowerCase().includes(q));
  list = [...list].sort(G.sort.projects === "name" ? (a, z) => a.name.localeCompare(z.name) : (a, z) => (z.updated || 0) - (a.updated || 0));
  list = [...list.filter(p => p.pinned), ...list.filter(p => !p.pinned)];
  const cards = list.map(p => gcard(p.id, `<span class="gico">${ICON.stack}</span><span class="gt">${gName(p.name, T("pages.open_name", {name: p.name}))}<small>${esc(relDate(p.updated))}${p.link ? " · " + (p.link.type === "github" ? "GitHub" : T("pages.folder")) : ""}</small></span>${p.pinned ? `<span class="gpin" title="${T("pages.pinned")}">${ICON.pin}</span>` : ""}<button class="iconbtn more" data-pmenu="${esc(p.id)}" aria-label="${esc(T("pages.options", {name: p.name}))}">${ICON.more}</button>`, "proj")).join("");
  const body = cards ? `<div class="ggrid c2">${cards}</div>` : `<div class="gempty"><b>${T(q ? "pages.no_project_match" : "pages.no_projects")}</b><span>${T(q ? "pages.fewer" : "pages.project_is")}</span></div>`;
  const keep = $("#gq") && document.activeElement === $("#gq");
  if (!$(".gal .gcards")) {
    shell0(gHead("projects", {tabs: [["all", T("pages.all_projects")]], tools: `${S.pj.length ? gBtn("gSearch", "search", T("composer.search"), G.find.projects) + gBtn("gSort", "sort", T("pages.sort")) : ""}<button class="btn primary" id="gNew">${T("pages.new_project")}</button>`}) + `<div class="gcards" id="gcards"></div>`);
    $("#gNew").onclick = () => newProjectFlow();
    if ($("#gSort")) $("#gSort").onclick = e => ctxMenu({type: "click", currentTarget: e.currentTarget}, [["recent", T("pages.recent")], ["name", T("pages.name")]].map(([k, l]) => ({label: l, checked: G.sort.projects === k ? true : undefined, fn: () => { G.sort.projects = k; pageProjects(); }})));
    bindHead("projects", pageProjects);
  }
  $("#gcards").innerHTML = body;
  if (keep) $("#gq")?.focus();
  const grid = $("#gcards");
  grid.onclick = e => { const m = e.target.closest("[data-pmenu]"); if (m) { e.stopPropagation(); return projMenu({type: "click", currentTarget: m}, m.dataset.pmenu); } const c = e.target.closest(".gcard"); if (c) openProject(c.dataset.id); };
  grid.oncontextmenu = e => { const c = e.target.closest(".gcard"); if (c) { e.preventDefault(); projMenu(e, c.dataset.id); } };
}

/* ---------- Artifacts ---------- */
const MAKE = [["Docs", "blue"], ["Slides", "orange"], ["Sheets", "green"], ["PDF", "red"], ["Data", "purple"], ["Web page", "pink"]].map(([n, tint]) => [n, tint, T("pages.make." + n.slice(0, 3).toLowerCase())]);
const typeName = t => TW("pages.type.", t) ?? t;        // the kind of a file, as the server calls it
const TYPE_IC = {Docs: "fdoc", Slides: "fdeck", Sheets: "fsheet", PDF: "file", Data: "stack", Web: "globe2", "Web page": "globe2", Images: "fimg"};
async function pageArtifacts() {
  G.view = G.view || store("art_view") || "grid";
  if (!G.art) { shell0(`<header class="gh"><h1>${T('pages.artifacts')}</h1></header><div class="gskel">${Array(6).fill(`<div class="gcard sk"><div class="gth"></div><div class="gm"></div></div>`).join("")}</div>`); }
  let d;
  try { d = G.art = await api("/api/hub/artifacts"); } catch (e) { return shell0(`<header class="gh"><h1>${T('pages.artifacts')}</h1></header><div class="gempty"><b>${T("pages.artifacts_failed")}</b><span>${esc(e.message)}</span></div>`); }
  if (S.view !== "page" || S.page !== "artifacts") return;
  const draw = () => {
    const tab = G.tab.artifacts || "all", q = (G.q.artifacts || "").toLowerCase();
    const types = Object.keys(d.types);
    const list = d.artifacts.filter(a => (tab === "all" || a.type === tab) && (!q || a.name.toLowerCase().includes(q) || String(a.session_title || "").toLowerCase().includes(q)));
    const banner = store("art_banner_off") || !d.artifacts.length ? "" : `<div class="gbanner"><div><b>${T("pages.banner")}</b><span>${T("pages.banner_text")}</span></div><button class="iconbtn" id="gbX" aria-label="${T('composer.dismiss')}">${ICON.x}</button></div>`;
    const tiles = MAKE.map(([n, tint, prompt]) => `<button class="mk ${tint}" data-mk="${esc(prompt)}"><span class="mkt">${ICON[TYPE_IC[n] || "file"]}</span><span class="mkl">${typeName(n)}</span></button>`).join("");
    // the folder it is in (none for a chat with no folder: that one is named by an id), then the chat that made it
    const where = a => { const sub = a.path.includes("/") ? a.path.slice(0, a.path.lastIndexOf("/")) : OWN_DIR.test(a.root) ? "" : projName(a.root); return sub ? `<small class="gwhere" title="${esc(fileAt(a.root, a.path))}">${esc(T("pages.in", {folder: sub}))}</small>` : ""; };
    const from = a => { const t = String(a.session_title || "").trim(), gone = S.pendingDelete?.has(a.session_id);
      return `<small class="gfrom">${gone ? T('pages.from_deleted_chat') : T('pages.from_chat', {chat: `<button type="button" class="linkbtn gchat" data-chat="${esc(a.session_id)}" title="${esc(t && t !== "New chat" ? t : T('pages.open_the_chat'))}">${esc(t && t !== "New chat" ? t : T('pages.untitled_chat'))}</button>`})}</small>`; };
    const card = a => `<div class="gcard art ${G.view}" data-open="${esc(a.id)}"><div class="gth ${a.tint}">${/^(png|jpe?g|gif|svg)$/.test(a.ext) ? `<img alt="" loading="lazy" src="/raw?t=${encodeURIComponent(MP.token)}&root=${encodeURIComponent(a.root)}&path=${encodeURIComponent(a.path)}">` : `<span class="gx">${ICON[TYPE_IC[a.type] || "file"]}<b>.${esc(a.ext)}</b></span>`}</div><div class="gm">${gName(a.name, T("pages.open_name", {name: a.name}))}<small>${esc(typeName(a.type))} · ${esc(relDate(a.updated))}</small>${where(a)}${from(a)}</div></div>`;
    const body = list.length ? `<div class="ggrid ${G.view === "list" ? "c1" : "c3"}">${list.map(card).join("")}</div>` : `<div class="gempty"><b>${T(d.artifacts.length ? "pages.no_artifact_match" : "pages.no_artifacts")}</b><span>${T(d.artifacts.length ? "pages.other_type" : "pages.artifacts_are")}</span></div>`;
    shell0(gHead("artifacts", {tabs: [["all", T("cn.all")], ...types.map(t => [t, typeName(t)])], tools: `${d.artifacts.length ? gBtn("gSearch", "search", T('composer.search'), G.find.artifacts) + gBtn("gView", G.view === "list" ? "grid" : "lines", T(G.view === "list" ? "pages.grid" : "pages.list")) : ""}${d.artifacts.length ? gBtn("gPlus", "plus", T("pages.new_artifact")) : ""}`}) + banner + `<h2 class="gsub">${T("pages.make_new")}</h2><div class="mkrow">${tiles}</div><div id="gart">${body}</div>`);
    bindHead("artifacts", () => draw());
    $("#gbX")?.addEventListener("click", () => { store("art_banner_off", true); draw(); });
    if ($("#gView")) $("#gView").onclick = () => { G.view = G.view === "list" ? "grid" : "list"; store("art_view", G.view); draw(); };
    if ($("#gPlus")) $("#gPlus").onclick = e => newArtifact(e.currentTarget);
    $$("[data-mk]").forEach(b => b.onclick = () => { newThread(); const i = $("#input"); i.value = b.dataset.mk; i.focus(); i.dispatchEvent(new Event("input")); });
    const open = id => { const a = d.artifacts.find(x => x.id === id); if (a) openPreview(a.root, a.path); };
    // the file's own first page, not a generic icon (documents, decks, PDFs); so three versions can be told apart
    $$(".gcard.art[data-open]").forEach(c => { const a = d.artifacts.find(x => x.id === c.dataset.open); if (a && PV_THUMB_RX.test(a.path)) pvThumb(a.root, a.path, $(".gth", c)); });
    $$(".gchat").forEach(b => { b.onclick = e => { e.stopPropagation(); openThread(b.dataset.chat); };});     // the chat, not the file its card opens
    $$("[data-open]").forEach(c => { c.onclick = () => open(c.dataset.open); c.oncontextmenu = e => { e.preventDefault(); const a = d.artifacts.find(x => x.id === c.dataset.open); ctxMenu(e, [{label: T("pages.open"), icon: ICON.files, fn: () => open(a.id)}, {label: T('pages.open_the_chat'), icon: ICON.chat, fn: () => openThread(a.session_id)}]); }; });
  };
  draw();
}
function newArtifact(anchor) {
  ctxMenu({type: "click", currentTarget: anchor || $("#gPlus") || $("#sideList")}, MAKE.map(([n, , prompt]) => ({label: typeName(n), icon: ICON[TYPE_IC[n] || "file"], fn: () => { newThread(); const i = $("#input"); i.value = prompt; i.focus(); i.dispatchEvent(new Event("input")); }})));
}

/* ---------- Scheduled tasks ---------- */
const WHENS = ["daily", "weekdays", "weekly", "hourly", "every", "once", "cron"].map(w => [w, T("pages.when." + w)]);
const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].map(d => [d, T("pages.day." + d)]);
// "every Friday at 16:00, next Fri 25 Dec 16:00"
function taskWhen(t) {
  const at = t.at ? new Date(t.at) : null;
  const w = T("pages.sch." + t.when, {time: t.time, day: DAYS.find(d => d[0] === t.day)?.[1] || "", num: t.minutes, cron: ltr(t.cron || ""), at: at && !isNaN(at) ? dayTime(at / 1000) : String(t.at || "")});
  return t.enabled && t.next_run && t.when !== "once" ? T("pages.sch.next", {what: w, when: dayTime(t.next_run)}) : w;
}
function taskDialog(t = {}) {
  return new Promise(res => {
    const sc = document.createElement("div"); sc.className = "scrim dlg-scrim";
    sc.innerHTML = `<div class="dlg wide" role="dialog" aria-modal="true" aria-label="${T(t.id ? "pages.edit_task" : "pages.new_task")}"><h3>${T(t.id ? "pages.edit_task" : "pages.new_task")}</h3>
      <label class="field"><span>${T("pages.name")}</span><input id="tkName" value="${esc(t.name || "")}" placeholder="${T("pages.tpl.morning")}" maxlength="80"></label>
      <label class="field"><span>${T("pages.f_prompt")}</span><textarea id="tkPrompt" rows="4" placeholder="${T("pages.f_prompt_ph")}">${esc(t.prompt || "")}</textarea></label>
      <div class="tkrow"><label class="field"><span>${T("pages.f_repeat")}</span><select id="tkWhen">${WHENS.map(([k, l]) => `<option value="${k}" ${k === (t.when || "daily") ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      <label class="field" id="tkDayF"><span>${T("pages.f_day")}</span><select id="tkDay">${DAYS.map(([k, l]) => `<option value="${k}" ${k === (t.day || "mon") ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      <label class="field" id="tkTimeF"><span>${T("pages.f_time")}</span><input id="tkTime" type="time" value="${esc(t.time || "09:00")}"></label>
      <label class="field" id="tkMinF"><span>${T("pages.f_minutes")}</span><input id="tkMin" type="number" min="15" value="${t.minutes || 60}"></label>
      <label class="field" id="tkAtF"><span>${T("pages.f_at")}</span><input id="tkAt" type="datetime-local" value="${esc(t.at || "")}"></label>
      <label class="field" id="tkCronF"><span>${T("pages.f_cron")}</span><input id="tkCron" value="${esc(t.cron || "")}" placeholder="30 8 * * 1-5" spellcheck="false"></label></div>
      ${t.id ? "" : `<div class="tkrow"><label class="field"><span>${T("pages.f_mode")}</span><select id="tkKind"><option value="cowork" ${t.kind === "code" ? "" : "selected"}>${T("pages.m_work")}</option><option value="code" ${t.kind === "code" ? "selected" : ""}>${T("pages.m_code")}</option></select></label>
      <label class="field"><span>${T("pages.folder")}</span><select id="tkFolder"><option value="">${T("pages.default_folder")}</option>${t.folder && !(S.projects || []).some(p => p.path === t.folder) ? `<option value="${esc(t.folder)}" selected>${esc(projName(t.folder))}</option>` : ""}${(S.projects || []).map(p => `<option value="${esc(p.path)}" ${p.path === t.folder ? "selected" : ""}>${esc(p.name)}</option>`).join("")}</select></label></div>`}
      <label class="field" id="tkSkipF"><span>${T("pages.f_skip")}</span><input id="tkSkip" type="number" min="0" step="1" value="${t.skip_if_missed_h || ""}" placeholder="${T("pages.f_skip_ph")}"></label>
      <label class="switchrow"><input type="checkbox" id="tkChange" ${t.only_on_change ? "checked" : ""}> ${T("pages.f_change")}</label>
      <div class="row"><button class="btn" data-a="0">${T("pages.cancel")}</button><button class="btn primary" data-a="1">${T(t.id ? "pages.save_task" : "pages.create_task")}</button></div></div>`;
    document.body.appendChild(sc);
    const touched = new Set();
    for (const [k, id] of [["time", "tkTime"], ["day", "tkDay"], ["minutes", "tkMin"], ["at", "tkAt"], ["cron", "tkCron"], ["only_on_change", "tkChange"], ["skip_if_missed_h", "tkSkip"]]) $("#" + id, sc).addEventListener("change", () => touched.add(k));
    const show = () => { const w = $("#tkWhen", sc).value; $("#tkDayF", sc).hidden = w !== "weekly"; $("#tkTimeF", sc).hidden = !["daily", "weekdays", "weekly"].includes(w); $("#tkMinF", sc).hidden = w !== "every"; $("#tkAtF", sc).hidden = w !== "once"; $("#tkCronF", sc).hidden = w !== "cron"; };
    $("#tkWhen", sc).onchange = show; show();
    const done = v => { sc.remove(); document.removeEventListener("keydown", key, true); res(v); };
    const key = e => { if (e.key === "Escape") { e.stopPropagation(); done(null); } };
    document.addEventListener("keydown", key, true);
    sc.addEventListener("mousedown", e => { if (e.target === sc) done(null); });
    $("[data-a='0']", sc).onclick = () => done(null);
    $("[data-a='1']", sc).onclick = () => {
      const v = {name: $("#tkName", sc).value.trim(), prompt: $("#tkPrompt", sc).value.trim(), when: $("#tkWhen", sc).value, time: $("#tkTime", sc).value, day: $("#tkDay", sc).value, minutes: +$("#tkMin", sc).value || 60, at: $("#tkAt", sc).value, cron: $("#tkCron", sc).value.trim(), only_on_change: $("#tkChange", sc).checked, skip_if_missed_h: +$("#tkSkip", sc).value || 0};
      if (t.id) {                                  // editing: send only what the person changed, never the dialog's defaults
        const init = {when: t.when || "daily", time: t.time || "09:00", day: t.day || "mon", minutes: t.minutes || 60, at: t.at || "", only_on_change: !!t.only_on_change, skip_if_missed_h: t.skip_if_missed_h || 0};
        init.cron = t.cron || "";
        if (v.when === init.when) for (const k of ["time", "day", "minutes", "at", "cron"]) if (v[k] === init[k] && !touched.has(k)) delete v[k];
        if (v.only_on_change === init.only_on_change && !touched.has("only_on_change")) delete v.only_on_change;
        if (v.skip_if_missed_h === init.skip_if_missed_h && !touched.has("skip_if_missed_h")) delete v.skip_if_missed_h;
        if (v.when === init.when && t.when === undefined) delete v.when;
      } else {
        v.kind = $("#tkKind", sc)?.value || t.kind || "cowork";
        const f = $("#tkFolder", sc)?.value ?? t.folder ?? ""; if (f) v.folder = f;
        if (v.when !== "cron") delete v.cron;
      }
      if (!v.prompt) { $("#tkPrompt", sc).focus(); return; }
      if (v.when === "cron" && !$("#tkCron", sc).value.trim()) { $("#tkCron", sc).focus(); return; }
      done(v);
    };
    $("#tkName", sc).focus();
  });
}
async function taskSave(v, id) {
  try { await post("/api/assistant", id ? {action: "task_update", id, ...v} : {action: "task_add", ...v}); toast(T(id ? "pages.task_saved" : "pages.task_created")); return true; } catch (e) { toast(e.message, 5000); return false; }
}
// The state words of the server, in the language of the interface.
const taskState = t => TW("pages.st.", t.status) ?? t.status;
function taskCard(t) {
  const last = t.last, bad = (key, text) => `<small class="st bad">${esc(key ? T(key, {why: text}) : text)}</small>`;
  const ran = !last ? "" : `<button type="button" class="linkbtn lastrun${last.state === "could not finish" ? " bad" : ""}" data-run="${esc(last.chat)}">${esc(last.state === "running" ? T("pages.running") : T("pages.last_run", {when: dayTime(last.at), how: T({done: "pages.r_done", "needs you": "pages.r_needs"}[last.state] || "pages.r_failed")}))}</button>`;
  return gcard(t.id, `<div class="gt">${gName(t.name, T(t.last_thread ? "pages.open_run_of" : "pages.edit_name", {name: t.name}))}${t.unread ? `<i class="bdot" role="img" aria-label="${T("pages.unread")}"></i>` : ""}<p class="clip2">${esc(t.prompt)}</p><small class="st ${t.enabled ? "on" : ""}">${esc(taskState(t))} · ${esc(taskWhen(t))}</small>${t.error ? bad("pages.not_started", t.error) : ""}${t.invalid ? bad("", t.invalid) : ""}${t.skipped ? `<small>${esc(T("pages.skipped", {why: t.skipped}))}</small>` : ""}${ran}${t.running && last?.state !== "running" ? `<small>${T("pages.running")}</small>` : ""}</div>${t.project ? `<span class="gchip">${ICON.stack}${esc(t.project)}</span>` : ""}<button class="iconbtn more" data-tk="${esc(t.id)}" aria-label="${esc(T("pages.options", {name: t.name}))}">${ICON.more}</button>`, "task");
}
async function pageScheduled() {
  clearTimeout(G.schedT);
  let d;
  const get = () => api("/api/hub/scheduled"), here = () => S.view === "page" && S.page === "scheduled";
  try { d = await get(); } catch (e) { return shell0(`<header class="gh"><h1>${PAGE_TITLE.scheduled}</h1></header><div class="gempty"><b>${T("pages.tasks_failed")}</b><span>${esc(e.message)}</span></div>`); }
  if (!here()) return;
  // While a task runs, its line changes by itself. Drawn again only when something is different, and never under a menu,
  // a dialog or the search box; the keyboard stays where it was.
  const watch = () => { clearTimeout(G.schedT); if (d.tasks.some(t => t.running || ["running", "needs you"].includes(t.last?.state))) G.schedT = setTimeout(async () => {
    if (!here()) return;
    try { const n = await get(); if (here() && JSON.stringify(n.tasks) !== JSON.stringify(d.tasks) && !$(".ctx, .dlg-scrim") && document.activeElement !== $("#gq")) { d = n; draw(); } } catch (e) { /* asked again in a moment */ }
    watch();
  }, 4000); };
  const draw = () => {
    const tab = G.tab.scheduled || "yours", q = (G.q.scheduled || "").toLowerCase(), closed = $("#closedApp"), act = document.activeElement, on = act?.closest?.(".gcard.task")?.dataset.id;
    const what = on && ["data-tk", "data-run", "class"].find(a => act.hasAttribute(a));
    const tasks = d.tasks.filter(t => !q || t.name.toLowerCase().includes(q) || t.prompt.toLowerCase().includes(q));
    const said = x => TW("pages.tpl.", x) ?? x, tpls = d.templates.map(t => ({...t, name: said(t.name), prompt: said(t.prompt)}));
    const tpl = (t, i) => gcard("t" + i, `<div class="gt">${gName(t.name, T("pages.use_tpl", {name: t.name}))}<p class="clip2">${esc(t.prompt)}</p><small>${esc(taskWhen(t))}</small></div>`, "task tpl");
    const body = tab === "templates" ? `<div class="ggrid c2">${tpls.map(tpl).join("")}</div>` : tasks.length ? `<div class="ggrid c2">${tasks.map(taskCard).join("")}</div>` : `<div class="gempty"><b>${T(q ? "pages.no_task_match" : "pages.no_tasks")}</b><span>${T(q ? "pages.fewer" : "pages.tasks_are")}</span></div>`;
    shell0(gHead("scheduled", {tabs: [["yours", T("pages.yours")], ["templates", T("pages.templates")]], tools: `${d.tasks.length ? gBtn("gSearch", "search", T("composer.search"), G.find.scheduled) : ""}<button class="btn primary split" id="tkNew">${T("pages.new_task")}<span class="sd">${ICON.chev}</span></button>`}) + (d.problem ? `<div class="gempty"><b>${T("pages.tasks_damaged")}</b><span>${esc(d.problem)}</span><button class="btn" id="tkReset">${T("pages.start_fresh")}</button></div>` : "") + `<div id="gtk">${body}</div>`);
    if (closed && tab === "yours") $("#gtk").appendChild(closed);
    if (on) $(`.gcard.task[data-id="${CSS.escape(on)}"] ${what === "class" ? ".gname" : `[${what}]`}`)?.focus({preventScroll: true});
    $("#tkReset")?.addEventListener("click", async () => { try { await post("/api/assistant", {action: "tasks_reset"}); pageScheduled(); } catch (err) { toast(err.message); } });
    bindHead("scheduled", () => draw());
    const add = async preset => { const v = await taskDialog(preset); if (v && await taskSave(v)) { await loadAccount(); pageScheduled(); } };
    $("#tkNew").onclick = () => add();
    if (tab === "yours") closedApp011();
    $$(".gcard.tpl").forEach(c => c.onclick = () => add(tpls[+c.dataset.id.slice(1)]));
    $$(".gcard.task:not(.tpl)").forEach(c => {
      const t = d.tasks.find(x => x.id === c.dataset.id);
      const open = () => t.last_thread ? openThread(t.last_thread) : add2(t);
      const add2 = async t0 => { const v = await taskDialog(t0); if (v && await taskSave(v, t0.id)) pageScheduled(); };
      c.onclick = e => { if (e.target.closest("[data-tk]")) return; open(); };
      c.querySelector("[data-tk]").onclick = e => ctxMenu({type: "click", currentTarget: e.currentTarget}, [
        ...(t.last_thread ? [{label: T("pages.open_run"), icon: ICON.chat, fn: () => openThread(t.last_thread)}] : []),
        {label: T("pages.run_now"), icon: ICON.bolt, fn: async () => { try { const r = await post("/api/assistant", {action: "task_run", id: t.id}); toast(T("pages.started")); loadThreads(); if (r.thread) openThread(r.thread); } catch (err) { toast(err.message); } }},
        {label: T("pages.edit"), icon: ICON.pencil, fn: () => add2(t)},
        {label: T(t.enabled ? "pages.pause" : t.status === "Done" ? "pages.run_again" : "pages.resume"), icon: ICON.clock, fn: async () => { if (t.status === "Done") return add2(t); try { await post("/api/assistant", {action: "task_update", id: t.id, enabled: !t.enabled}); pageScheduled(); } catch (err) { toast(err.message); } }},
        {sep: true},
        {label: T("pages.delete"), icon: ICON.trash, danger: true, fn: async () => { if (await ask({title: T("pages.delete_title", {name: clip(t.name, 40)}), text: T("pages.delete_text"), ok: T("pages.delete_task"), cancel: T("pages.keep_task"), danger: true})) { await post("/api/assistant", {action: "task_delete", id: t.id}); pageScheduled(); } }},
      ]);
    });
  };
  draw(); watch();
}

/* ---------- Plugins ---------- */
// A skill's folder name as a title for the Plugins page: "analyse-data" reads "Analyse data" (UI audit, Dec 2026).
// Names with capitals or spaces are the author's own and stay as written.
const skillTitle = n => /^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(n || "") ? (n.charAt(0).toUpperCase() + n.slice(1)).replace(/[-_]+/g, " ") : (n || "");
// Connect goes straight to that service in the Directory, alone on the page: its sign-in starts when one click does it,
// its set-up guide opens when it needs one, otherwise its first field is ready (a token). connectors.js draws it.
const connectApp = id => cnOpen(id, true, true);
async function pagePlugins() {
  const kept = !!G.plg;                              // seen before: drawn at once, then brought up to date
  if (!kept) shell0(`<header class="gh"><h1>${T('shell.plugins')}</h1></header><div class="gskel">${Array(4).fill(`<div class="gcard sk"><div class="gm"></div></div>`).join("")}</div>`);
  else plgDraw();
  const had = kept ? JSON.stringify(G.plg) : "";
  try { const [c, sk, pl] = await Promise.all([api("/api/connectors"), api("/api/skills"), api("/api/plugins").catch(() => ({plugins: [], catalog: []})),
    S.officeSt || api("/api/office").then(r => { S.officeSt = r; }, () => {}), S.brandIcons || fetch("/brand/connectors.json").then(r => r.ok ? r.json() : {}).then(j => { S.brandIcons = j.icons || {}; }).catch(() => { S.brandIcons = {}; })]); S.connCache = c.connectors; S.skills = sk.skills; S.skillProblems = sk.problems || []; G.plg = {conns: c.connectors, skills: sk.skills, problems: sk.problems || [], plugins: pl.plugins || [], catalog: pl.catalog || []}; }
  catch (e) { if (kept || S.view !== "page" || S.page !== "plugins") return; return shell0(`<header class="gh"><h1>${T('shell.plugins')}</h1></header><div class="gempty"><b>${T("plugins.failed")}</b><span>${esc(e.message)}</span></div>`); }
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
  const sw = (attr, on, label) => `<label class="switch" title="${T(on ? "plugins.on" : "plugins.off")}"><input type="checkbox" ${attr} ${on ? "checked" : ""} aria-label="${esc(label)}"><span></span></label>`;
  const clogo = c => c.id === "microsoft-365" || (S.brandIcons && S.brandIcons[c.id]) ? cnLogo(c).replace('class="clogo', 'class="plogo clogo') : logo(c.name);
  const host = c => c.custom ? (() => { try { return new URL(c.url || "https://custom.local").host; } catch { return c.name || T("plugins.custom"); } })() : T("plugins.directory");
  const draw = plgDraw, conv = $("#conv");
  {
    const {conns, skills, plugins, catalog} = G.plg, tab = G.tab.plugins || "all", q = (G.q.plugins || "").toLowerCase();
    const hit = (...xs) => !q || xs.join(" ").toLowerCase().includes(q);
    const bundles = [
      ...catalog.map(g => ({kind: "pb", id: g.id, name: g.name, desc: g.description, on: g.enabled, partly: g.partly, n: g.agents ? T("plugins.n_agents", {num: g.agents.length}) : T("plugins.n_skills", {num: g.skills.length})})),
      ...plugins.map(p => ({kind: "pi", id: p.name, name: p.name, desc: p.description || "", on: p.enabled, n: T("plugins.n_skills", {num: (p.skills || []).length}) + (p.version ? " · v" + p.version : "")})),
    ].filter(x => hit(x.name, x.desc));
    const connected = conns.filter(c => c.connected && hit(cnName(c), c.name, cnDesc(c), c.description));
    // M39: the first view leads with the tools a finance user knows (files, sheets, mail, calendar); the rest, developer
    // tools included, are one click or one search away.
    const FIRST = /drive|gmail|outlook|calendar|sheets?|excel|onedrive|sharepoint|dropbox|notion|slack/i, lead = c => FIRST.test(cnName(c));
    const moreAll = conns.filter(c => !c.connected && hit(cnName(c), c.name, cnDesc(c), c.description)).sort((a, b) => cnRank(a) - cnRank(b) || lead(b) - lead(a));      // the ones a person can connect alone come first
    const more = q || G.plgMoreAll || tab === "connectors" ? moreAll : moreAll.filter(lead).slice(0, 8);
    const hiddenMore = moreAll.length - more.length;
    const sks = skills.filter(s => hit(skillTitle(s.name), s.description, s.name)), skOn = skills.filter(s => s.enabled).length;
    const card = x => `<li class="pbcard${x.on ? " on" : ""}" data-k="${x.kind}:${esc(x.id)}">${logo(x.name, ICON.stack)}<span class="pt"><b>${esc(x.name)}</b><small class="pdesc">${esc(clip(x.desc, 120))}</small><small>${esc(x.n)}${x.partly ? T("plugins.some_on") : ""}</small></span>${sw(`data-${x.kind}="${esc(x.id)}"`, x.on, T("cn.use", {name: x.name}))}</li>`;
    const crow = c => `<li class="prow" data-k="connector:${esc(c.id)}">${clogo(c)}<span class="pt"><b>${esc(cnName(c))}</b><small>${T("plugins.connector")} · ${esc(host(c))}</small></span>${sw(`data-con="${esc(c.id)}"`, c.enabled, T("cn.use", {name: cnName(c)}))}<button class="iconbtn more" data-pm="connector:${esc(c.id)}" aria-label="${esc(T("pages.options", {name: cnName(c)}))}">${ICON.more}</button></li>`;
    const srow = s => `<li class="prow" data-k="skill:${esc(s.id)}">${logo(s.name, ICON.skill)}<span class="pt"><b>${esc(skillTitle(s.name))}</b><small>${esc(clip(s.description || "", 110))}</small></span>${sw(`data-sk="${esc(s.id)}"`, s.enabled, T("cn.use", {name: skillTitle(s.name)}))}</li>`;
    const head = (t, extra = "") => `<div class="gline"><h2 class="gsub">${t}</h2>${extra}</div>`;
    const SK_FIRST = 30, skShown = q || G.plgAll ? sks : sks.slice(0, SK_FIRST);
    const parts = [];
    if (tab === "all" || tab === "bundles")
      parts.push(head(T("plugins.bundles"), `<button class="linkbtn" id="plInstall">${T("plugins.install_bundle")} ${ICON.chevR}</button>`) + (bundles.length ? `<ul class="pbgrid">${bundles.map(card).join("")}</ul>` : `<div class="gempty"><b>${T("plugins.no_bundle")}</b></div>`));
    if (tab === "all" && S.officeSt && hit("PowerPoint Excel Word Office add-in")) parts.push(head(T("plugins.in_office")) + `<ul class="plist"><li class="prow sum" id="plOffice" data-k="office" tabindex="0" role="button">${logo("office", ICON.deck || ICON.stack)}<span class="pt"><b>${T("plugins.office")}</b><small>${T(S.officeSt.manifest ? "plugins.office_added" : "home.add_office_text")}</small></span>${ICON.chevR}</li></ul>`);
    if (tab === "all" || tab === "connectors") {
      parts.push(head(T("cn.cat.connected")) + (connected.length ? `<ul class="plist">${connected.map(crow).join("")}</ul>` : `<div class="gempty"><b>${T("plugins.none")}</b><span>${T("plugins.pick")}</span></div>`));
      if (more.length) parts.push(head(T("plugins.available")) + `<ul class="pcols">${more.slice(0, tab === "connectors" ? 200 : 24).map(c => `<li class="pcard" data-conn="${esc(c.id)}" tabindex="0" role="button" aria-label="${esc(T(cnNeedsIT(c) ? "cn.setup_name" : "cn.connect_name", {name: cnName(c, true)}) + (cnNeedsIT(c) ? ". " + T("cn.needs_it") : ""))}">${clogo(c)}<span class="pt"><b>${esc(cnName(c))}</b><small>${esc(clip(cnDesc(c) || "", 90))}</small>${cnNeedsIT(c) ? `<small class="pit">${T("cn.needs_it")}</small>` : ""}</span><span class="pgo">${T(cnNeedsIT(c) ? "cg.setup" : "cg.connect")}</span></li>`).join("")}</ul>${hiddenMore > 0 ? `<button class="linkbtn" id="plMoreAll">${T("plugins.show_more", {n: hiddenMore})}</button>` : ""}`);
    }
    if (tab === "all") parts.push(head(T("plugins.skills")) + `<ul class="plist"><li class="prow sum" id="plSkills" tabindex="0" role="button">${logo("skills", ICON.skill)}<span class="pt"><b>${T("plugins.skills_on", {num: skOn, all: skills.length})}</b><small>${T("plugins.skills_are")}</small></span>${ICON.chevR}</li></ul>`);
    if (tab === "skills") {
      if ((G.plg.problems || []).length) parts.push(`<div class="res bad" id="plSkBad" role="status">${skillProblemsHtml(G.plg.problems)}</div>`);
      parts.push(head(`${T("plugins.skills")} <span class="gcount">${T("plugins.n_on", {num: skOn})}</span>`, `<button class="linkbtn" id="plNewSkill">${T("plugins.create")} ${ICON.chevR}</button>`) + (sks.length ? `<ul class="plist">${skShown.map(srow).join("")}</ul>${sks.length > skShown.length ? `<button class="linkbtn" id="plAll">${T("plugins.show_all", {num: sks.length})}</button>` : ""}` : `<div class="gempty"><b>${T("plugins.no_skill")}</b></div>`));
    }
    if (!$("#plBody")) shell0(`<header class="gh"><h1>${T('shell.plugins')}</h1><button class="iconbtn gbtn" id="plMore" aria-label="${T("plugins.more")}" aria-haspopup="menu">${ICON.more}</button><button class="btn primary split" id="plAdd">${T("cn.f_add")}<span class="sd">${ICON.chev}</span></button></header>
      <div class="gbar stick"><label class="gsearch">${ICON.search}<input id="gq" placeholder="${T("plugins.search")}" value="${esc(G.q.plugins || "")}" aria-label="${T("plugins.search")}" autocomplete="off"></label><div class="gtabs pills" role="tablist">${[["all", T("cn.all")], ["bundles", T("plugins.bundles")], ["connectors", T("plugins.connectors")], ["skills", T("plugins.skills")]].map(([k, l]) => `<button role="tab" data-gtab="${k}" aria-selected="${tab === k}">${l}</button>`).join("")}</div></div>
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
    $("#plMore").onclick = e => ctxMenu({type: "click", currentTarget: e.currentTarget}, [{label: T("plugins.settings"), icon: ICON.gear, fn: () => openSettings("plugins")}, {label: T("plugins.refresh"), icon: ICON.refresh, fn: refresh}]);
    $("#plAdd").onclick = e => ctxMenu({type: "click", currentTarget: e.currentTarget}, [
      {label: T("plugins.a_service"), icon: ICON.plug, fn: () => openSettings("connectors")}, {label: T("plugins.a_custom"), icon: ICON.link, fn: () => openSettings("mcp")},
      {label: T("plugins.a_plugin"), icon: ICON.dl, fn: () => openSettings("plugins")}, {label: T("plugins.a_skill"), icon: ICON.skill, fn: () => openSettings("skills")}]);
    // A switch acts at once; a failure puts it back and says why.
    const flip = (sel, call, after) => $$(sel).forEach(i => i.onchange = async () => {
      const key = i.closest("[data-k]").dataset.k, mine = i === document.activeElement; i.disabled = true;   // a disabled switch drops the focus: it gets it back below
      try { const r = await call(i); if (after) after(r, i); } catch (err) { i.checked = !i.checked; toast(err.message); }
      i.disabled = false; i.closest("label").title = T(i.checked ? "plugins.on" : "plugins.off"); i.closest(".pbcard")?.classList.toggle("on", i.checked);
      if (mine && document.activeElement === document.body) $(`#plBody [data-k="${CSS.escape(key)}"] input`)?.focus({preventScroll: true});
    });
    const bundle = async (kind, i) => { const r = await post("/api/plugins", {action: "enable", name: i.dataset[kind], on: i.checked}); G.plg.plugins = r.plugins || G.plg.plugins; G.plg.catalog = r.catalog || G.plg.catalog; await loadSkills(); G.plg.skills = S.skills; return r; };
    flip("[data-pb]", i => bundle("pb", i), r => { toast(r?.note || T("plugins.saved")); draw(); });
    flip("[data-pi]", i => bundle("pi", i), () => { toast(T("plugins.saved")); draw(); });
    flip("[data-con]", i => post("/api/connectors", {action: "enable", id: i.dataset.con, on: i.checked}), (r, i) => { const c = G.plg.conns.find(x => x.id === i.dataset.con); if (c) c.enabled = i.checked; });
    flip("[data-sk]", async i => { const r = await post("/api/skills", {action: "toggle", id: i.dataset.sk, on: i.checked}); S.skills = G.plg.skills = r.skills; const n = $(".gcount"); if (n) n.textContent = T("plugins.n_on", {num: r.skills.filter(s => s.enabled).length}); return r; });
    $$("[data-conn]").forEach(c => { c.onclick = () => connectApp(c.dataset.conn); c.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); connectApp(c.dataset.conn); } }; });
    $$("[data-pm]").forEach(b => b.onclick = () => {
      ctxMenu({type: "click", currentTarget: b}, [{label: T("plugins.manage"), icon: ICON.gear, fn: () => openSettings("connectors")}]);
    });
  }
}

/* "Also run when Meshpool is closed": registers the system job (cron, launchd or Task Scheduler) */
async function closedApp011() {
  let st; try { st = await api("/api/scheduler"); } catch (e) { return; }
  const host = $("#gtk"); if (!host || $("#closedApp") || (G.tab.scheduled || "yours") !== "yours") return;
  const row = document.createElement("div"); row.id = "closedApp"; row.className = "closedapp";
  const said = on => T(on ? "pages.closed_on" : "pages.closed_off");
  row.innerHTML = st.available ? `<label class="switchrow"><input type="checkbox" ${st.installed ? "checked" : ""}> ${T("pages.closed_run")}</label><small>${said(st.installed)}</small>` : `<small>${T("pages.closed_no")}</small>`;
  host.appendChild(row);
  if (st.available) $("input", row).onchange = async e => { try { const r = await post("/api/scheduler", {on: e.target.checked}); toast(r.message || T("pages.saved")); $("small", row).textContent = said(r.installed); } catch (err) { toast(err.message); e.target.checked = !e.target.checked; } };
}
