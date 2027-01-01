/* Settings: a modal over the current page. A left navigation (with search) of pages in groups, a thin header with a close
   button, and the page on the right. Every page that existed before is still here (renderSection in app.js draws the
   old ones, the code below draws the new ones: Models and providers, Appearance, Profile, Notifications, Capabilities,
   Plan and billing, Your data). The address hash follows the page: #settings/appearance. Loaded after app.js and
   before company.js, which adds Company and brand on top. */
"use strict";
// Navigation: [page, label, icon, [the sections it holds]]. A page with several sections gets tabs under the header.
const SET_NAV = [
  [["account", T("set.account"), "user", ["profile", "general", "models", "billing", "usage"]],
   ["appearance", T("set.appearance"), "theme", ["appearance", "notify"]],
   // The client's own decks have one home: the template decks are built on, and the slides they are built from.
   ["company", T("set.company"), "people", ["company", "library"]],
   ["personal", T("set.memory"), "brain", ["personal", "styles", "import"]],
   // One home for each (U-S5, U-N1): the sidebar's Plugins page shows what you have and can add, this page sets each
   // kind up.
   ["plugins", T("set.tools"), "plug", ["connectors", "skills", "plugins", "mcp", "office", "web"]],
   ["permissions", T("set.permissions_privacy"), "lock", ["permissions", "data"]]],
];
// Pages for the few who need them sit under "Advanced", closed until someone opens it or searches for them. Scheduled
// tasks has one page, the sidebar's; its entry here opens it.
const SET_ADV = [["agents", T("set.agents"), "cpu", ["harnesses"]], ["caps", T("set.caps"), "tool", ["caps", "suggest"]],
  ["code", T("set.code"), "codebr", ["terminal", "advanced"]],
  ["scheduled", T("set.scheduled"), "clock", ["scheduled"]]];
// Old addresses (#settings/privacy, #settings/models) still open the page that holds them now.
const SET_ALIAS = {privacy: "permissions", models: "account", billing: "account", usage: "account", notify: "appearance"};
const SET_ABOUT = ["about", T("set.about"), "help", ["about"]];
const SET_GROUPS = [...SET_NAV.flat(), ...SET_ADV, SET_ABOUT].map(([k, lb, , subs]) => [k, lb, subs]);       // kept for company.js and old callers
// What each page holds, in the words people search with: Search matched page names only, so "folder", "approval" or
// "ask before" found nothing and "ask" found Scheduled tasks (UX audit 0.0.18). A query matches when each of its words
// starts a word of a page's name or keywords.
const SET_WORDS = {permissions: "permission permissions folder folders allow ask before approval approvals approve rules deny access sandbox asking prompts questions commands run without full never auto",
  data: "data export delete history privacy retention space storage disk free up clean cleanup keep days checkpoints undo cache size",
  general: "account sign in signin login log in meshpool connection key",
  models: "model models favorite default provider endpoint key api",
  harnesses: "agent agents codex pi hermes sign in login",
  notify: "notification notifications sound alert alerts sounds",
  appearance: "theme dark light font text size density",
  caps: "feature features capability memory plan first web search browser computer",
  personal: "instructions memory about me custom style",
  styles: "style styles writing tone",
  import: "import chatgpt export zip",
  connectors: "connector connectors github gmail drive",
  company: "company brand branding template templates logo colour colours color colors font fonts footer master potx pptx powerpoint deck decks",
  library: "slide slides library template templates layouts potx pptx icon icons chart charts deck decks",
  skills: "skill skills",
  plugins: "plugin plugins marketplace connectors mcp tools skills office excel word powerpoint add-in",
  mcp: "mcp tools server servers",
  office: "office word excel powerpoint add-in",
  terminal: "terminal shell command",
  advanced: "advanced options budget spend spending limit cap dollars stop task",
  scheduled: "schedule scheduled task tasks routine",
  about: "about update updates version",
  usage: "usage cost spend tokens",
  billing: "billing plan budget spend spending limit cap dollars stop task per task maximum",
  web: "web search browse internet",
  suggest: "suggestion suggestions next steps",
  profile: "profile name account",
  privacy: "data delete export history incognito"};
const SET_NAMES = Object.fromEntries(["profile", "appearance", "notify", "suggest", "caps", "personal", "styles", "web", "connectors", "skills", "plugins", "mcp", "general", "models", "harnesses", "usage", "billing", "permissions", "data", "import", "about", "library", "scheduled", "terminal", "advanced", "office"].map(k => [k, T(k === "general" ? "signin.account" : k === "harnesses" ? "set.agents" : "set." + k)]));
// company.js adds "Company and brand" to this list, as it did before.
const SECTIONS = Object.entries(SET_NAMES);
// found by its name in either language and by the words above
const setWords = k => (setName(k) + " " + (MP_STRINGS.en["set." + k] || "") + " " + (SET_WORDS[k] || "")).toLowerCase();
// The labels on each page, read from the code that draws it, so a row added there is found here too. In the page's language and in
// English; an Arabic word also without its "the". setDraw: renderSection's layers, the oldest first, and the pages only this file knows.
const setDraw = {layers: [], own: {}}, setLabelled = {};
const SET_LABEL = /(?:setRow\(|toggleRow\("\w+", |<h[345][^>]*>|class="field"[^>]*><span[^>]*>|<summary[^>]*>|class="switchrow"[^>]*><input.*?> )(?:(?:\$\{)?(?:T\((['"])([\w.]+)\1\)|"([^"]+)")|([^<$`"{}]+))/g;
function setLabels(k) {
  if (k in setLabelled) return setLabelled[k];
  const seen = new Set(), out = [];
  const read = code => {
    for (const m of code.matchAll(SET_LABEL)) out.push(...(m[2] ? [T(m[2]), MP_STRINGS.en[m[2]] || ""] : [m[3] || m[4]]));
    const not = /F\.filter\(x => !(\[[^\]]*\])/.exec(code);                  // settings of the settings file: the ones it names, or all but those
    if (/esc\([fx]\.label\)/.test(code)) for (const f of S.settings?.fields || []) if (code.includes(`"${f.key}"`) ? !not || !not[1].includes(`"${f.key}"`) : not) out.push(f.label);
    for (const m of code.matchAll(/\b(\w+)(?:\?\.)?\((?:b[,)]|\$\("#\w+", b\))|\b(\w+HTML)\(/g)) {       // a page, or a part of one, drawn by a function of its own
      const n = m[1] || m[2], fn = setDraw.own[n] || window[n];
      if (typeof fn === "function" && !seen.has(n)) { seen.add(n); read(String(fn)); }
    }
  };
  for (const f of [...setDraw.layers].reverse()) { const at = String(f).split(/sec === "(\w+)"/), i = at.findIndex((x, j) => j % 2 && x === k); if (i > 0) { read(at[i + 1]); break; } }
  const hay = out.join(" ").toLowerCase();
  return setLabelled[k] = `${hay} ${hay.replace(/[^\p{L}\p{N}]+/gu, " ").replace(/(^| )\u0627\u0644/g, "$1")}`;
}
const setMatch = (hay, q) => q.split(/\s+/).filter(Boolean).every(w => (" " + hay).includes(" " + w));
const setName = k => SET_NAMES[k] || (SECTIONS.find(x => x[0] === k) || [])[1] || k;

function groupOfSection(sec) { return SET_GROUPS.find(g => g[2].includes(sec)) || SET_GROUPS.find(g => g[0] === (SET_ALIAS[sec] || sec)) || SET_GROUPS[0]; }
function markSettings(sec) {
  const g = groupOfSection(sec);
  $$(".mnav [data-g]").forEach(x => x.setAttribute("aria-current", x.dataset.g === g[0] ? "page" : "false"));
  const st = $("#subtabs"); if (!st) return;
  const subs = g[2].filter(k => SECTIONS.some(x => x[0] === k));
  st.hidden = subs.length < 2;
  if (st.dataset.g !== g[0]) { st.dataset.g = g[0]; st.innerHTML = subs.map(k => `<button role="tab" data-sub="${k}">${esc(setName(k))}</button>`).join(""); $$("[data-sub]", st).forEach(b => b.onclick = () => leaveSettings(() => renderSection(b.dataset.sub))); }
  $$("[data-sub]", st).forEach(b => b.setAttribute("aria-selected", b.dataset.sub === sec));
  try { history.replaceState(null, "", "#settings/" + g[0]); } catch (e) { /* file or sandboxed frames */ }
}
// A window that opened with a fade closes with one. It is out of use at once: no clicks, and nothing finds it by its name.
function byeScrim(sc) {
  if (!sc) return;
  $$(".scrim-bye").forEach(x => x.remove());
  if (!sc.isConnected || lessMotion()) { sc.remove(); return; }
  sc.className = "scrim-bye"; sc.inert = true; sc.setAttribute("aria-hidden", "true");
  for (const e of [sc, ...$$("[id]", sc)]) if (e.id) { e.dataset.was = e.id; e.removeAttribute("id"); }
  sc.dispatchEvent(new CustomEvent("mp:bye"));          // the page is in use again now, not when the fade is over
  setTimeout(() => sc.remove(), 130);
}
function closeSettings() { byeScrim($(".scrim:not(.dlg-scrim):not(.srch-scrim)")); try { if (/^#settings/.test(location.hash)) history.replaceState(null, "", location.pathname + location.search); } catch (e) { /* ignore */ } }
// What is typed into these waits for Save (every other row saves by itself), so leaving it asks first. _was: what was saved last.
const setTyped = () => { const p = settingsPage(); return p && $$("#paIns, #pfName, #pfAddr, #pfLang", p).find(x => x.value !== (x._was ?? x.defaultValue.replace(/\r\n?/g, "\n"))); };
let setLeaving = false;
async function leaveSettings(then = closeSettings) {
  if (setLeaving) return;
  const x = setTyped();
  if (x) { setLeaving = true; const go = await askDiscard(); setLeaving = false; if (!go) return x.focus(); }
  then();
}
// Settings entries whose one home is a page of the app (U-N1): they open that page, never a second copy of it.
const SET_PAGES = {scheduled: "scheduled"};
function openSettings(sec = "profile") {
  closePop(); closeCtx(); closeSearch?.();
  if (SET_PAGES[sec]) { closeSettings(); goPage(SET_PAGES[sec]); return; }
  $$(".scrim:not(.dlg-scrim), .scrim-bye").forEach(x => x.remove());
  if (!SECTIONS.some(x => x[0] === sec)) sec = groupOfSection(sec)[2].find(k => SECTIONS.some(x => x[0] === k)) || "profile";     // a group id (#settings/privacy) opens its first page
  const g0 = groupOfSection(sec);
  const sc = document.createElement("div"); sc.className = "scrim";
  const item = ([k, lb, ic, subs]) => `<button data-g="${k}" data-first="${subs[0]}" data-l="${esc((lb + " " + subs.map(setName).join(" ") + " " + (SET_WORDS[k] || "")).toLowerCase())}" aria-current="${k === g0[0] ? "page" : "false"}">${ICON[ic] || ""}<span>${lb}</span></button>`;
  sc.innerHTML = `<div class="modal" role="dialog" aria-modal="true" aria-label="${T("shell.settings")}"><header class="mhead2"><h2 id="mtitle">${T("shell.settings")}</h2><button class="iconbtn mx" aria-label="${T("set.close")}">${ICON.x}</button></header>
    <nav class="mnav" aria-label="${T('settings.settings_sections')}"><label class="msearch">${ICON.search}<input id="mnavq" placeholder="${T('composer.search')}" aria-label="${T('settings.search_settings')}" autocomplete="off" spellcheck="false"></label>
      ${SET_NAV.map(grp => `<div class="mgrp">${grp.map(item).join("")}</div>`).join("")}
      <details class="mgrp madv" id="madv" ${SET_ADV.some(a => a[0] === g0[0]) ? "open" : ""}><summary>${T('composer.advanced')}<span class="mch">${ICON.chev}</span></summary>${SET_ADV.map(item).join("")}</details>
      <span class="sp"></span><div class="mgrp">${item(SET_ABOUT)}</div>${MP.desktop && !S.settings?.native ? `<button id="quitApp">${ICON.logout}<span>${T('settings.quit_meshpool')}</span></button>` : ""}</nav>
    <div class="mmain"><div class="subtabs" id="subtabs" role="tablist" aria-label="Pages"></div><div class="mbody" id="mbody"></div></div></div>`;
  document.body.appendChild(sc);
  sc.addEventListener("mousedown", e => { if (e.target === sc) { if (setTyped()) e.preventDefault(); leaveSettings(); } });
  $(".mx", sc).onclick = () => leaveSettings();
  $$(".mnav [data-g]", sc).forEach(b => b.onclick = () => leaveSettings(() => renderSection(b.dataset.hit || b.dataset.first)));
  $("#mnavq", sc).oninput = e => {
    const q = e.target.value.trim().toLowerCase();
    const pages = $$(".mnav [data-g]", sc), look = words => pages.map(b => {
      const subs = (SET_GROUPS.find(g => g[0] === b.dataset.g) || [, , []])[2];
      return q ? (setMatch(b.textContent.toLowerCase(), q) ? subs[0] : subs.find(k => setMatch(words(k), q))) : "";
    });
    let hits = look(setWords);
    if (q && !hits.some(Boolean)) hits = look(k => setWords(k) + " " + setLabels(k));       // no page goes by that name: a row on one may
    pages.forEach((b, i) => { b.hidden = !!q && !hits[i]; b.dataset.hit = hits[i] || ""; });               // a click opens the matching page (Privacy > Permissions)
    $$(".mgrp", sc).forEach(g => g.hidden = !$("[data-g]:not([hidden])", g));
    const adv = $("#madv", sc); if (adv && q && !adv.hidden) adv.open = true; };           // a search that finds an Advanced page shows it
  $("#mnavq", sc).addEventListener("input", e => { const nav = $(".mnav", sc); let n = $("#mnavNone", nav); const none = !!e.target.value.trim() && !$(".mnav [data-g]:not([hidden])", sc); if (none && !n) { n = document.createElement("p"); n.id = "mnavNone"; n.className = "muted"; n.style.padding = "8px 12px"; n.textContent = T('settings.no_settings_match'); $(".mgrp", nav).before(n); } else if (!none) n?.remove(); });
  $("#mnavq", sc).onkeydown = e => { if (e.key === "Enter") { const first = $(".mnav [data-g]:not([hidden])", sc); if (first) first.click(); } };
  $("#quitApp")?.addEventListener("click", () => post("/api/quit").then(() => document.body.innerHTML = `<div class="onb"><div class="onb-card"><h1>meshpool has stopped</h1><p>${T('settings.you_can_close_this_window')}</p></div></div>`));
  renderSection(sec);
  $("#mnavq", sc).focus();
}
addEventListener("hashchange", () => { const m = /^#settings\/([\w-]+)/.exec(location.hash); if (m && !$(".modal")) openSettings(m[1]); });

/* ---------- Appearance ---------- */
// The row's words are the name of its control, for a screen reader.
function setRow(title, desc, control) { control = control.replace(/^\s*<(select|input)(?![^>]*aria-label)/, `<$1 aria-label="${esc(title)}"`); return `<div class="sr-row"><div class="sr-t"><b>${esc(title)}</b>${desc ? `<small>${esc(desc)}</small>` : ""}</div><div class="sr-c">${control}</div></div>`; }
// Buttons that repeat down a list ("Connect", "Edit") carry the name of their row: "Connect GitLab". By id, so words that change
// while it works stay right.
let rowNo = 0;
function nameRows(list) {
  for (const li of $$("li", list)) {
    const name = $("b", li); if (!name) continue;
    name.id ||= "rowname" + ++rowNo;
    for (const x of $$("button:not([aria-label]):not([aria-labelledby])", li)) { x.id ||= "rowbtn" + ++rowNo; x.setAttribute("aria-labelledby", `${x.id} ${name.id}`); }
    for (const x of $$("input[placeholder]:not([aria-label])", li)) x.setAttribute("aria-label", `${x.placeholder}: ${name.textContent}`);
  }
}
const selOpts = (id, opts, cur) => `<select class="sr-sel" id="${id}">${opts.map(([v, l]) => `<option value="${v}" ${v === cur ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
function keysHTML(own) {                      // own: this page has the quick window's row above it
  return `<div class="keys">${[...(!own && S.quick?.can && S.quick.on && !S.quick.taken ? [[quickKeys(S.quick.keys), T("quick.row")]] : []), ["Esc", store("escstop") === "off" ? T("keys.close") : T("keys.stop")], [`${MOD}N`, T("keys.new_chat")], [`${MOD}K`, T("keys.search")], [`${MOD}B`, T("keys.sidebar")], [`${MOD}U`, T("keys.add_files")], [`${MOD}D`, T("speech.hold")], [`${MOD}E`, T("keys.steps")],
    [`${MOD}⇧D`, T("keys.changes")], [`${MOD}J`, T("keys.terminal")], ["Ctrl+F6", T("keys.leave_terminal")], [`${MOD},`, T("keys.settings")], [`${MOD}/`, T("keys.these")], ["Enter", T("keys.send")], ["Shift+Enter", T("keys.new_line")], ["/", T("keys.commands")], ["$", T("keys.skills")],
    ["P  R  A  D", T("keys.chat_menu")], ["1 – 4", T("keys.model_menu")]].map(([k, d]) => `<kbd>${esc(k)}</kbd><span>${esc(d)}</span>`).join("")}</div>`;
}
function appearancePage(b, close) {
  const th = store("theme") || "system";
  b.innerHTML = `${close}<h3>${T("set.appearance")}</h3>
    ${setRow(T("look.theme"), "", `<div class="seg" role="radiogroup" aria-label="${T("look.theme")}">${[["system", "monitor", T("look.match_system")], ["light", "sun", T("look.light")], ["dark", "moon", T("look.dark")]].map(([v, ic, l]) => `<button role="radio" aria-checked="${th === v}" data-th="${v}" data-tip="${l}" aria-label="${l}">${ICON[ic]}</button>`).join("")}</div>`)}
    ${setRow(T("look.reply_font"), "", selOpts("apRFont", [["match", T("look.match_interface")], ["system", T("look.system_font")], ["serif", T("look.serif")]], store("rfont") || "match"))}
    ${setRow(T("look.width"), "", selOpts("apWidth", [["narrow", T("look.narrow")], ["normal", T("look.normal")], ["wide", T("look.wide")]], store("width") || "narrow"))}
    ${setRow(T("look.text_size"), "", selOpts("apSize", [["small", T("look.small")], ["normal", T("look.normal")], ["large", T("look.large")]], store("size") || "normal"))}
    ${setRow(T("look.density"), T("look.density_desc"), selOpts("apDensity", [["comfortable", T("look.comfortable")], ["compact", T("look.compact")]], store("density") || "comfortable"))}
    ${setRow(T("look.steps"), T("look.steps_desc"), selOpts("apSteps", [["1", T("look.steps_all")], ["0", T("look.steps_fold")]], S.steps ? "1" : "0"))}
    ${setRow(T("look.reasoning"), T("look.reasoning_desc"), selOpts("apThink", [["show", T("look.show")], ["hide", T("look.hide")]], store("thinking") || "show"))}
    ${setRow(T("look.esc"), T("look.esc_desc"), selOpts("apEsc", [["on", T("look.esc_on")], ["off", T("look.esc_off")]], store("escstop") || "on"))}
    <h4 class="sr-h">${T("look.access")}</h4>
    ${setRow(T("look.motion"), T("look.motion_desc"), selOpts("apMotion", [["system", T("look.system")], ["reduce", T("look.reduce")]], store("motion") || "system"))}
    ${setRow(T("look.contrast"), T("look.contrast_desc"), selOpts("apContrast", [["system", T("look.system")], ["high", T("look.high")]], store("contrast") || "system"))}
    ${setRow(T("look.popups"), T("look.popups_desc"), selOpts("apPopups", [["auto", T("look.popups_auto")], ["keep", T("look.popups_keep")]], store("popups") || "auto"))}
    <h4 class="sr-h">${T("look.code")}</h4>
    ${setRow(T("look.code_font"), T("look.code_font_desc"), `<input class="sr-in" id="apCodeFont" value="${esc(store("codefont") || "")}" placeholder="IBM Plex Mono" spellcheck="false" autocomplete="off">`)}
    ${setRow(T("look.code_size"), "", selOpts("apCodeSize", [["12", "12 px"], ["13", T("look.code_13")], ["14", "14 px"], ["16", "16 px"]], String(store("codesize") || 13)))}
    ${setRow(T("look.code_colours"), T("look.code_colours_desc"), selOpts("apCodeColor", [["on", T("look.on")], ["off", T("look.off")]], store("codecolor") || "on"))}
    <h4 class="sr-h">${T("look.keys")}</h4>${quickRowHTML()}${keysHTML(true)}`;
  quickRowBind();
  const on = (id, fn) => { $("#" + id).onchange = e => { fn(e.target.value); applyAppearance(); }; };
  $$("[data-th]", b).forEach(x => x.onclick = () => { store("theme", x.dataset.th); applyAppearance(); $$("[data-th]", b).forEach(y => y.setAttribute("aria-checked", String(y === x))); });
  on("apRFont", v => store("rfont", v)); on("apWidth", v => store("width", v)); on("apSize", v => store("size", v)); on("apDensity", v => store("density", v));
  on("apMotion", v => store("motion", v)); on("apContrast", v => store("contrast", v)); on("apPopups", v => store("popups", v)); on("apCodeSize", v => store("codesize", +v));
  on("apThink", v => store("thinking", v)); on("apEsc", v => store("escstop", v)); on("apCodeColor", v => store("codecolor", v));
  $("#apCodeFont").onchange = e => { store("codefont", e.target.value.trim()); applyAppearance(); };
  $("#apSteps").onchange = () => { if (($("#apSteps").value === "1") !== !!S.steps) toggleSteps(); };
}

/* ---------- Models and providers > Connection ---------- */
// Plan and billing: what this computer runs on. The key field holds any provider's key, so "A Meshpool key is saved"
// was shown to someone using another provider's key or a ChatGPT plan.
// The spending limit per task (MH_BUDGET_USD): unset, blank, text, 0 or a negative number mean none (the default since
// 0.0.36); a positive amount someone typed is the limit, up to MAX_CAP (core/usage.py MAX_BUDGET_USD: a higher one saved
// by an older version counts as that).
const MAX_CAP = 10000;
function spendCap() {
  const f = (S.settings?.fields || []).find(x => x.key === "MH_BUDGET_USD") || {};
  const raw = String(f.value != null && String(f.value).trim() !== "" ? f.value : (f.default != null ? f.default : "0")).trim();
  const n = Number(raw);
  return raw !== "" && Number.isFinite(n) && n > 0 ? Math.min(n, MAX_CAP) : 0;
}
// The amount typed in the box, {v: number} or {bad: the message}: core/usage.py clean_budget decides, and reads it the same way.
function capTyped(raw) {
  let t = String(raw || "").trim().replace(/[\u0660-\u0669\u06f0-\u06f9]/g, c => c.charCodeAt(0) & 15).replace(/\u066b/g, ".").replace(/\u066c/g, ",");
  if (/^[1-9]\d{0,2}(,\d{3})+(\.\d+)?$/.test(t)) t = t.replace(/,/g, "");
  else if (/^(0,\d+|\d+,\d\d?|[1-9]\d{0,2}(\.\d{3})+,\d+)$/.test(t)) t = t.replace(/\./g, "").replace(",", ".");
  const v = Number(t);
  if (t === "" || !Number.isFinite(v) || v < 0) return {bad: "settings.cap_amount"};
  if (v > MAX_CAP) return {bad: "settings.cap_too_high"};
  return Number(fmtCost(v).replace(/[$,]/g, "")) === v ? {v} : {bad: "settings.cap_decimals"};
}
function capLine() {
  const c = spendCap();
  return c > 0 ? T('onb.cap_set', {cap: fmtCost(c)}) : T('onb.cap_none');
}
// The host the saved base URL points at ("" when it is the default, which is meshpool.ai).
function baseHost() {
  try { return new URL((S.settings?.fields || []).find(f => f.key === "MESHPOOL_BASE_URL")?.value || "").host; } catch (e) { return ""; }
}
const isMeshHost = h => !h || /(^|\.)meshpool\.ai(:\d+)?$/i.test(h);
function billingText(key) {
  const host = baseHost();
  if (!isMeshHost(host)) return T('signin.billing_other', {host});
  return T(key.set ? 'signin.billing_in' : 'signin.billing_out');
}
// What the key can still spend, in plain words, from /api/spend's "key". {line, empty, unknown}: the account page is
// the answer when the gateway does not say.
function creditLeft(k) {
  k = k || {};
  if (k.source === "quota") {
    if (k.limit === "person") return {line: T("err.limit_person"), empty: true};
    if (k.limit === "company") return {line: T("err.limit_company"), empty: true};
    if (k.limit === "credit") return {line: "Your account has no credit left.", empty: true};
    if (Number.isFinite(k.left)) return {line: `Credit left: ${fmtCost(k.left)}`, empty: k.left <= 0};
  } else {
    if (k.available && k.budget != null && k.budget > 0) { const left = Math.max(0, k.budget - (k.spent || 0)); return {line: left > 0 ? `Credit left: ${fmtCost(left)}` : "Your account has no credit left.", empty: left <= 0}; }
    if (k.no_credit || (k.available && k.budget != null && k.spent >= k.budget)) return {line: "Your account has no credit left.", empty: true};
  }
  return {line: "meshpool.ai shows your credit.", unknown: true};
}
function quotaSpend(k) {
  if (k?.source !== "quota") return "";
  let html = "";
  if (Number.isFinite(k.spent)) {
    const budget = Number.isFinite(k.budget);
    const ofBudget = budget ? `${esc(T("settings.quota_of", {budget: fmtCost(k.budget)}))} ` : "";
    const month = esc(T(k.own === false ? "settings.quota_company_month" : "settings.quota_month"));
    html += `<p style="font-size:var(--fs-xl);font-weight:600;margin:0 0 4px">${fmtCost(k.spent)} `
      + `<span class="muted" style="font-size:var(--fs-s);font-weight:400">${ofBudget}${month}</span></p>`;
    if (budget && k.budget > 0) {
      const pct = Math.max(0, Math.min(100, Math.round(100 * k.spent / k.budget)));
      html += `<div class="spbar ${pct >= 90 ? "bad" : pct >= 70 ? "warn" : ""}" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"
        aria-label="${esc(T("settings.quota_budget_used"))}" style="margin-bottom:8px"><i style="transform:scaleX(${pct / 100})"></i></div>`;
    }
  }
  for (const m of k.models || []) {
    if (!Number.isFinite(m.spent) || !Number.isFinite(m.budget)) continue;
    html += `<p class="muted">${esc(T("settings.quota_model_month", {label: m.label ?? "", spent: ltr(fmtCost(m.spent)), budget: ltr(fmtCost(m.budget))}))}</p>`;
  }
  return html ? `<div style="margin-bottom:12px">${html}</div>` : "";
}
// Claude Code on this computer: its version, what `claude auth status` says it runs on, Sign in with Claude (Anthropic's
// own page, through the CLI), Sign out, and making it the default Code agent. Never a provider: only that agent uses it.
function claudeRow(l) {
  const plan = l.method === "claude.ai", run = l.signin && (l.signin.running || l.signin.failed);
  const state = run ? claudeSigninLine(l.signin)
    : `<small>${esc(!l.version_ok ? (l.note || "Update Claude Code first.") : l.signed_in ? "Runs on " + (l.runs_on || "its own sign-in") + (plan && l.plan ? " · " + l.plan : "") + "." : (l.note || "Not signed in."))}</small>`;
  const extra = l.signed_in && l.note ? `<small>${esc(l.note)}</small>` : "";
  const btns = [];
  if (l.version_ok && !(plan && l.signed_in) && !l.signin?.running) btns.push(`<button class="btn ${l.signed_in ? "" : "primary"}" id="lgClaudeIn">Sign in with Claude</button>`);
  if (plan && l.signed_in) btns.push(`<button class="btn" id="lgClaudeOut">Sign out</button>`);
  if (l.signed_in) btns.push(l.active ? `<span class="badge added">In use</span>` : `<button class="btn primary" id="lgCode">Use for Code chats</button>`);
  return `<li><span class="tg"><b>Claude Code (your Claude plan)</b><small>${esc(l.version || "")}${l.path ? " · " + esc(shortPath(l.path)) : ""}</small><span id="lgClaudeState">${state}</span>${extra}<small>${esc(CLAUDE_TERMS)}</small></span><span class="stact">${btns.join("")}</span></li>`;
}
// Your meshpool account (0.0.47): signing in is the only way to connect. meshpool makes a key for this computer when
// you sign in, and the key never shows here. Sign in again switches account or renews a sign-in that has ended.
async function providerPage(b, close) {
  b.innerHTML = `${close}<h3>${T('signin.account')}</h3><div class="pnote">${T('onb.loading')}</div>`;
  let cur;
  try { [cur] = await Promise.all([api("/api/provider"), loadSettings()]); }
  catch (e) { b.innerHTML = `${close}<h3>${T('signin.account')}</h3><div class="res bad">${esc(e.message)}</div>`; return; }
  const signedIn = !!cur.key_set;
  const dm = cur.default_model || S.models?.default || "";
  b.innerHTML = `${close}<h3>${T('signin.account')}</h3>
    <p class="lead">${T(signedIn ? 'signin.page_signed_in' : 'signin.page_start')}</p>
    <div class="acct-card">
      <span class="acct-dot${signedIn ? " on" : ""}" aria-hidden="true"></span>
      <span class="acct-t"><b>${T(signedIn ? 'signin.state_in' : 'signin.state_out')}</b><small>${signedIn ? (dm ? T('signin.new_chats_use', {model: esc(modelName(dm))}) : T('signin.choose_a_model')) : T('signin.opens_in_browser')}</small></span>
      <button class="btn${signedIn ? "" : " primary"}" id="mpSignIn" type="button">${T(signedIn ? 'signin.again' : 'signin.button')}</button>
    </div>
    <p class="pvres" id="mpRes" role="status"></p><div id="mpWait"></div>
    <p class="pnote">${signedIn ? `<a href="${MP_SIGNIN}" target="_blank" rel="noopener">${T('signin.manage_account')}</a>` : `${T('signin.no_account')} <a href="${MP_SIGNUP}" target="_blank" rel="noopener">${T('onb.sign_up_at_meshpoolai')}</a>`}</p>`;
  const say = (cls, t) => { const el = $("#mpRes", b); el.className = "pvres " + cls; el.textContent = t; };
  $("#mpSignIn", b).onclick = async () => {
    const btn = $("#mpSignIn", b); btn.disabled = true;
    const ok = await mpSignIn((t, bad) => say(bad ? "bad" : "", t), $("#mpWait", b));
    btn.disabled = false;
    if (ok) { await mpSignedIn(); toast(T('signin.done'), 5000); providerPage(b, close); }
  };
}
/* ---------- Styles: the default style, the built-in ones, and the user's own ---------- */
async function stylesPage(b, close) {
  await loadStyles();
  const ed = {open: false, id: "", name: "", instruction: "", sample: "", showSample: false, note: "", busy: false};
  const say = (cls, t) => { const el = $("#stRes", b); if (el) { el.className = "res " + cls; el.textContent = t; } };
  const apply = async body => { S.styles = await post("/api/styles", body); renderBar(); };
  const draw = () => {
    const st = S.styles, custom = st.styles.filter(x => !x.preset);
    b.innerHTML = `${close}<h3>Styles</h3><p class="lead">A style changes how meshpool words its replies: shorter, more thorough, more formal, or in your own voice. Pick one for a chat from the plus menu in the message box. It works the same with every agent.</p>
      ${setRow("Default style", "New chats start with this one.", selOpts("stDefault", st.styles.map(x => [x.id, x.name]), st.default))}
      <h4 class="sr-h">Built in</h4>
      <ul class="rows2">${st.styles.filter(x => x.preset).map(x => `<li><span class="tg"><b>${esc(x.name)}</b><small>${esc(x.instruction || x.desc)}</small></span></li>`).join("")}</ul>
      <h4 class="sr-h">Your styles</h4>
      ${custom.length ? `<ul class="rows2" id="stCustom">${custom.map(x => `<li><span class="tg"><b>${esc(x.name)}</b><small>${esc(clip(x.instruction, 160))}</small></span><span class="stact"><button class="btn" data-edit="${esc(x.id)}" aria-label="Edit ${esc(x.name)}">Edit</button><button class="btn danger" data-del="${esc(x.id)}" aria-label="Delete ${esc(x.name)}">Delete</button></span></li>`).join("")}</ul>` : `<p class="lead small">You have not made a style yet.</p>`}
      ${ed.open ? `<form class="stedit card" id="stForm" autocomplete="off"><div class="chd"><h3>${ed.id ? "Edit style" : "New style"}</h3></div>
        <label class="field"><span>Name</span><input id="stName" maxlength="40" value="${esc(ed.name)}" placeholder="For example: Plain and friendly"></label>
        <label class="field"><span>Instructions</span><textarea id="stIns" rows="5" maxlength="2000" placeholder="How should meshpool write? For example: Write in short, warm sentences. Avoid jargon.">${esc(ed.instruction)}</textarea></label>
        ${ed.showSample ? `<label class="field"><span>Your writing sample</span><textarea id="stSample" rows="5" maxlength="6000" placeholder="Paste a few paragraphs you wrote.">${esc(ed.sample)}</textarea><small>One short model call turns it into instructions. Without a key, your text is kept as the instructions.</small></label>
          <div class="stact"><button class="btn" type="button" id="stMake" ${ed.busy ? `disabled title="Working on it..."` : ""}>${ed.busy ? "Reading…" : "Make instructions"}</button></div>`
          : `<button class="linkbtn" type="button" id="stSampleOn">Start from a writing sample</button>`}
        <div class="res ${ed.note ? "ok" : ""}" id="stNote" role="status">${esc(ed.note)}</div>
        <div class="stact" style="margin-top:8px"><button class="btn primary" type="submit">Save style</button><button class="btn" type="button" id="stCancel">Cancel</button></div></form>`
        : `<div class="stact"><button class="btn primary" id="stNew">New style</button></div>`}
      <div class="res" id="stRes" role="status"></div>`;
    $(".mclose", b)?.addEventListener("click", closeSettings);
    $("#stDefault", b).onchange = async e => { try { await apply({action: "default", id: e.target.value}); say("ok", "Saved. New chats start with " + styleOf(e.target.value).name + "."); } catch (err) { say("bad", err.message); } };
    $("#stNew", b)?.addEventListener("click", () => { Object.assign(ed, {open: true, id: "", name: "", instruction: "", sample: "", showSample: false, note: ""}); draw(); $("#stName", b).focus(); });
    $$("[data-edit]", b).forEach(x => x.onclick = () => { const r = st.styles.find(y => y.id === x.dataset.edit); Object.assign(ed, {open: true, id: r.id, name: r.name, instruction: r.instruction, sample: "", showSample: false, note: ""}); draw(); $("#stName", b).focus(); });
    $$("[data-del]", b).forEach(x => x.onclick = async () => {
      const r = st.styles.find(y => y.id === x.dataset.del);
      if (!await ask({title: `Delete ${r.name}?`, text: "Chats using it go back to Normal.", ok: "Delete", cancel: "Keep it", danger: true})) return;
      try { await apply({action: "delete", id: r.id}); if (S.cur?.view?.style === r.id) S.cur.view.style = "normal"; if (S.draft.style === r.id) S.draft.style = ""; draw(); renderBar(); say("ok", "Deleted."); } catch (err) { say("bad", err.message); }
    });
    const keep = () => { ed.name = $("#stName", b).value; ed.instruction = $("#stIns", b).value; ed.sample = $("#stSample", b)?.value ?? ed.sample; };
    $("#stSampleOn", b)?.addEventListener("click", () => { keep(); ed.showSample = true; draw(); $("#stSample", b).focus(); });
    $("#stCancel", b)?.addEventListener("click", () => { ed.open = false; draw(); });
    $("#stMake", b)?.addEventListener("click", async () => {
      keep(); if (!ed.sample.trim()) { ed.note = "Paste a piece of your writing first."; $("#stNote", b).textContent = ed.note; return $("#stSample", b).focus(); }
      ed.busy = true; draw();
      try { const r = await post("/api/styles", {action: "sample", sample: ed.sample}); ed.instruction = r.instruction; ed.note = r.message; }
      catch (err) { ed.note = err.message; }
      ed.busy = false; draw(); $("#stIns", b).focus();
    });
    $("#stForm", b)?.addEventListener("submit", async e => {
      e.preventDefault(); keep();
      try { await apply(ed.id ? {action: "update", id: ed.id, name: ed.name, instruction: ed.instruction} : {action: "create", name: ed.name, instruction: ed.instruction}); ed.open = false; draw(); say("ok", "Saved."); renderBar(); }
      catch (err) { ed.note = err.message; $("#stNote", b).className = "res bad"; $("#stNote", b).textContent = err.message; }
    });
  };
  draw();
}
// Your data (P2): how long chat files stay, and the Undo history limit. 0 is the default: nothing is deleted.
const KEEP_DAYS = [[0, "Keep everything"], [30, "30 days"], [90, "90 days"], [180, "180 days"], [365, "1 year"]];
const CP_LIMITS = [[0, "No limit"], [1024, "1 GB"], [2048, "2 GB"], [5120, "5 GB"], [10240, "10 GB"]];
const STORE_LIMITS = [[0, "No limit"], [5, "5 GB"], [10, "10 GB"], [15, "15 GB"], [25, "25 GB"], [50, "50 GB"], [100, "100 GB"]];
// 0.0.43: what the storage keeper did last, in one line ("Last cleanup 12 minutes ago freed 1.2 GB.")
const keeperLine = k => { const l = (k && k.last) || {}; if (!l.t) return "No cleanup has run yet."; const mins = Math.max(0, Math.round((Date.now() / 1000 - l.t) / 60));
  const when = mins < 1 ? "just now" : mins < 60 ? `${mins} minute${mins === 1 ? "" : "s"} ago` : mins < 1440 ? `${Math.round(mins / 60)} hour${Math.round(mins / 60) === 1 ? "" : "s"} ago` : `${Math.round(mins / 1440)} day${Math.round(mins / 1440) === 1 ? "" : "s"} ago`;
  return `Last cleanup ${when}${l.freed ? ` freed ${fmtBytes(l.freed)}` : ", nothing to free"}.${l.over ? " The folder is still over the limit: what is left is your outputs and chats. Delete chats you no longer need, or raise the limit." : ""}`; };
const dayWord = n => n >= 365 && n % 365 === 0 ? (n === 365 ? "1 year" : `${n / 365} years`) : `${n} day${n === 1 ? "" : "s"}`;
const fmtBytes = n => { n = Number(n) || 0; return n >= 1073741824 ? (n / 1073741824).toFixed(1) + " GB" : n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(n ? 1 : 0, Math.round(n / 1024)) + " KB"; };
const PV_host = u => { try { return new URL(u).host; } catch (e) { return String(u || ""); } };

(() => {
  const base = renderSection;
  const toggleRow = (id, name, desc, on, extra = "", disabled = false) => `<li><span class="tg"><b>${esc(name)}</b><small>${esc(desc)}</small>${extra}</span><label class="switch"><input type="checkbox" data-t="${esc(id)}" ${on ? "checked" : ""} ${disabled ? "disabled" : ""} aria-label="${esc(name)}"><span></span></label></li>`;
  const LANGS = ["English", "Spanish", "French", "German", "Portuguese", "Italian", "Arabic", "Chinese", "Japanese", "Korean", "Hindi", "Turkish", "Dutch", "Russian"];
  const NOTIFY_DEFAULT = {done: true, wait: true, sound: false, suggest: false};
  const nset = () => Object.assign({}, NOTIFY_DEFAULT, store("notify") || {});

  // Notifications: told by the sidebar poll when a chat finishes or needs an answer while the window is in the background.
  window.notifyEvent = async function (kind, t) {
    const n = nset(); if (!n[kind]) return;
    if (!await quickMaySay(kind, t)) return;             // the person is looking, or the other window said it (quick.js)
    const text = kind === "wait" ? "Needs your answer" : "Finished";
    post("/api/notify", {title: t.title || "meshpool", body: text}).catch(() => {});
    if (n.sound) { try { const a = new (window.AudioContext || window.webkitAudioContext)(), o = a.createOscillator(), g = a.createGain(); o.connect(g); g.connect(a.destination); o.frequency.value = 660; g.gain.setValueAtTime(.08, a.currentTime); g.gain.exponentialRampToValueAtTime(.0001, a.currentTime + .35); o.start(); o.stop(a.currentTime + .36); } catch (e) { /* no audio */ } }
  };

  // Slide library: the user's own templates, icons and chart styles, used for every deck. Adding runs in the
  // background; this page shows its progress while it is open.
  const libraryPage = async (b, close) => {
    const res = (cls, t) => { const el = $("#libRes", b); if (el) { el.className = "res " + cls; el.textContent = t; } };
    let v; try { v = await api("/api/slide-library"); } catch (e) { b.innerHTML = `${close}<h3>Slide library</h3><p class="lead">${esc(e.message)}</p>`; $(".mclose", b)?.addEventListener("click", closeSettings); return; }
    const many = (n, one, more) => `${n} ${n === 1 ? one : more}`;
    b.innerHTML = `${close}<h3>Slide library</h3><p class="lead">Add your set of ready slides, icons and chart styles. When one of them fits a page, meshpool uses it with the deck's own words and numbers, in the deck's colours and fonts. Your slides come first, then the built-in ones. The files stay on this computer.</p>
      <p class="lead">To build decks on your PowerPoint template, with its cover, fonts, logo and footer, add it in <button class="linkbtn" id="libToCo">Company and brand</button>.</p>
      <div class="card" style="max-width:560px" id="libCard"></div>
      <div class="card" style="max-width:560px;margin-top:12px"><div class="chd"><span class="ci">${ICON.plus}</span><h3>Add files</h3></div>
        <p class="muted">PowerPoint files with your slides (.pptx or .potx), a .zip of them, or icons and chart styles (.svg, .png). Only files that are not in the library yet are added. A large set takes a few minutes, and you can keep working.</p>
        <div class="dropzone" id="libDrop" tabindex="0" role="button" aria-label="Choose files to add to the slide library">Drop files here, or choose them<input type="file" id="libFiles" accept=".pptx,.potx,.zip,.svg,.png,.emf,.json" multiple hidden></div>
        <div class="row" style="margin-top:8px"><button class="btn primary" id="libChoose">Choose files</button>${v.picker ? `<button class="btn" id="libPick">Choose a folder</button>` : ""}</div>
        <details class="libadv" style="margin-top:8px"><summary>Advanced</summary>
          <label class="field"><span>Or type the path of a folder or a .zip</span><input id="libPath" autocomplete="off" spellcheck="false" placeholder="For example: ~/Documents/Templates"></label>
          <div class="row"><button class="btn" id="libAddGo">Add</button></div></details>
        <div id="libJob" style="margin-top:8px"></div></div>
      <div class="card" style="max-width:560px;margin-top:12px" id="libDel" hidden><div class="chd"><span class="ci">${ICON.trash}</span><h3>Remove what you added</h3></div><p class="muted">Deletes the templates you added from this computer. The built-in library stays. The files you added it from stay where they are.</p><div class="row"><button class="btn danger" id="libRemove">Remove what I added</button></div></div>
      <div class="res" id="libRes"></div>
      <div class="card" style="max-width:560px;margin-top:12px" id="libBuilt" hidden></div>
      <div class="card" style="max-width:560px;margin-top:12px" id="libOnline" hidden></div>`;
    $("#libToCo", b)?.addEventListener("click", () => renderSection("company"));
    $(".mclose", b)?.addEventListener("click", closeSettings);
    let timer = 0;
    const paint = v => {
      const L = v.library || {}, J = v.job || {};
      const card = $("#libCard", b); if (!card) return false;
      const BI = L.builtin, bc = $("#libBuilt", b);
      const mine = (v.sources || []).filter(x => x.origin === "yours");
      bc.hidden = !BI;
      if (BI) bc.innerHTML = `<div class="chd"><span class="ci">${ICON.fdeck}</span><h3>Built in</h3></div><ul class="spl"><li><span class="cn">Slides</span><span class="cs">${BI.slides}</span></li><li><span class="cn">Templates</span><span class="cs">${BI.templates}</span></li><li><span class="cn">Icons</span><span class="cs">${BI.icons}</span></li><li><span class="cn">Chart styles</span><span class="cs">${BI.charts}</span></li></ul><p class="muted" style="margin-top:8px">Comes with meshpool and is always on. It can't be changed or removed. Material by think-cell, included with their permission.</p>`;
      const O = v.online || {}, oc = $("#libOnline", b);
      oc.hidden = !O.on;
      if (O.on) {
        const when = O.checked ? new Date(O.checked * 1000).toLocaleString() : "";
        oc.innerHTML = `<div class="chd"><span class="ci">${ICON.fdeck}</span><h3>Online library</h3></div>` + (O.installed
          ? `<ul class="spl"><li><span class="cn">Slides</span><span class="cs">${O.slides}</span></li></ul>`
          : `<p class="muted">${O.running ? "Fetching now." : "Not fetched yet. It is fetched in the background the first time a deck needs it."}</p>`)
          + `<p class="muted" style="margin-top:8px">Layouts from meshpool's online slide library, saved in this computer's data folder. meshpool checks for new layouts once a day.${when ? ` Last checked ${esc(when)}.` : ""}</p>`
          + (O.error ? `<p class="muted" style="color:var(--del)">The last check failed: ${esc(O.error)}</p>` : "")
          + `<div class="row"><button class="btn" id="libOnlineGo"${O.running ? " disabled" : ""}>Check now</button></div>`;
        $("#libOnlineGo", b)?.addEventListener("click", () => post("/api/slide-library", {action: "check_online"}).then(paint).catch(e => res("bad", e.message)));
      }
      card.innerHTML = `<div class="chd"><span class="ci">${ICON.fdeck}</span><h3>${L.exists ? (BI ? "Added by you" : "In your library") : (BI ? "Added by you: nothing yet" : "No library yet")}</h3></div>` + (L.exists
        ? `<ul class="spl">${[["Slides", L.slides], ["Templates", L.templates], ["Icons", L.icons], ["Chart styles", L.charts]].filter(([k, n], i) => n || !i).map(([k, n]) => `<li><span class="cn">${k}</span><span class="cs">${n}</span></li>`).join("")}</ul>${mine.length ? `<p class="muted" style="margin-top:8px" id="libFrom">From ${mine.slice(0, 4).map(x => esc(x.name)).join(", ")}${mine.length > 4 ? ` and ${mine.length - 4} more` : ""}. In use for new decks, before the built-in slides.</p>` : ""}<details class="libadv" style="margin-top:8px"><summary>Where the files are</summary><p class="muted" style="word-break:break-all;margin:8px 0 0">${esc(L.path)}</p></details>`
        : `<p class="muted">${BI ? "Add your own slides below. They are used before the built-in ones." : "Add a folder below to start one."}</p>`) + (L.env ? `<p class="muted">The library is the folder MESHPOOL_KB names.</p>` : "");
      $("#libDel", b).hidden = !(L.exists && L.own && !L.env);
      const run = J.state === "running", pct = Math.round(100 * (J.fraction || 0));
      const jb = $("#libJob", b);
      const ad = (J.result || {}).added || {};
      jb.innerHTML = run ? `<div class="spbar" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100" aria-label="Adding files"><i style="transform:scaleX(${pct / 100})"></i></div><p class="muted">${esc(J.words || "Adding")}: ${pct}%</p><div class="row"><button class="btn" id="libStop">Stop</button></div>`
        : J.state === "done" || J.state === "cancelled" ? `<p class="muted">${J.state === "cancelled" ? "Stopped. " : ""}Added ${many(ad.slides || 0, "slide", "slides")}, ${many(ad.icons || 0, "icon", "icons")} and ${many(ad.charts || 0, "chart style", "chart styles")}.${J.result?.skipped ? ` ${many(J.result.skipped, "file was", "files were")} already in the library.` : ""}${(J.result?.not_used || []).map(x => ` ${many(x.files, "file was", "files were")} not used, because ${esc(x.why)}.`).join("")}</p>`
        : J.state === "failed" ? `<p class="muted" style="color:var(--del)">The files could not be added: ${esc(J.error || "unknown error")}</p>` : "";
      $("#libAddGo", b).disabled = run; const pk = $("#libPick", b); if (pk) pk.disabled = run; $("#libChoose", b).disabled = run;
      $("#libStop", b)?.addEventListener("click", () => post("/api/slide-library", {action: "cancel"}).then(paint).catch(e => res("bad", e.message)));
      clearTimeout(timer);
      if (run || (v.online || {}).running) timer = setTimeout(async () => { if (!$("#libJob", b)) return; try { paint(await api("/api/slide-library")); } catch (e) { /* the next look will tell */ } }, 1500);
      return true;
    };
    paint(v);
    const add = async body => { res("", ""); try { paint(await post("/api/slide-library", body)); } catch (e) { res("bad", e.message); } };
    $("#libPick", b)?.addEventListener("click", () => add({action: "pick"}));
    // Files chosen or dropped in the page: each is kept in a staging folder in the data folder, then added like a typed folder.
    const addFiles = async files => {
      files = [...files]; if (!files.length) return;
      const ok = files.filter(f => /\.(pptx|potx|zip|svg|png|emf|json)$/i.test(f.name));
      if (!ok.length) return res("bad", "Choose PowerPoint templates (.pptx or .potx), a .zip of them, or .svg or .png files.");
      const batch = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
      res("", `Getting ${ok.length === 1 ? "the file" : ok.length + " files"} ready...`);
      try {
        let folder = "";
        for (const f of ok) folder = (await api(`/api/slide-library/stage?batch=${batch}&name=${encodeURIComponent(f.name)}`, {method: "POST", body: f, headers: {"Content-Type": "application/octet-stream"}})).folder;
        res("", ok.length < files.length ? `${files.length - ok.length} file${files.length - ok.length === 1 ? " was" : "s were"} left out (not a template or image).` : "");
        await add({action: "add", path: folder});
        offerLook(ok.find(f => /\.(pptx|potx)$/i.test(f.name)));
      } catch (e) { res("bad", e.message); }
    };
    // Slides alone lend no cover, fonts or logo: with no template in use, one click takes them from the same file.
    const offerLook = async f => {
      const el = $("#libRes", b);
      if (!f || !el || (await api("/api/company").catch(() => ({active: 1}))).active) return;
      el.className = "res"; el.innerHTML = `Decks still have the meshpool look. <button class="linkbtn" id="libLook">Use the cover, fonts, colours and logo of ${esc(f.name)} too</button>`;
      $("#libLook", b).onclick = async () => {
        res("", "Reading the look...");
        try {
          const up = await api(`/api/upload?name=${encodeURIComponent(f.name)}`, {method: "POST", body: f, headers: {"Content-Type": "application/octet-stream"}});
          await post("/api/company/learn", {paths: [up.path]}); res("ok", `New decks are built in the look of ${f.name}. You can change it in Company and brand.`);
        } catch (e) { res("bad", e.message); }
      };
    };
    const drop = $("#libDrop", b), fin = $("#libFiles", b);
    $("#libChoose", b).onclick = () => fin.click();
    drop.onclick = () => fin.click();
    drop.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fin.click(); } };
    fin.onchange = () => { addFiles(fin.files); fin.value = ""; };
    drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
    drop.ondragleave = () => drop.classList.remove("over");
    drop.ondrop = e => { e.preventDefault(); drop.classList.remove("over"); addFiles(e.dataTransfer.files); };
    $("#libAddGo", b).onclick = () => { const p = $("#libPath", b).value.trim(); if (!p) return res("bad", "Type the path of a folder or a .zip first."); add({action: "add", path: p}); };
    $("#libPath", b).onkeydown = e => { if (e.key === "Enter") $("#libAddGo", b).click(); };
    $("#libRemove", b).onclick = async () => {
      if (!await ask({title: "Remove your slide templates?", text: "Everything you added is deleted from this computer. The files you added it from stay where they are. The built-in library stays. This can't be undone.", ok: "Remove", cancel: "Keep it", danger: true})) return;
      try { paint(await post("/api/slide-library", {action: "remove"})); res("ok", "Removed."); } catch (e) { res("bad", e.message); }
    };
  };

  renderSection = async function (sec) {
    if (SET_PAGES[sec]) { closeSettings(); goPage(SET_PAGES[sec]); return; }
    markSettings(sec);
    const b = settingsPage(); if (!b) return;
    const close = `<button class="iconbtn mclose" aria-label="Close settings">${ICON.x}</button>`;
    const done = () => $(".mclose", b)?.addEventListener("click", () => leaveSettings());
    const res = (id, cls, t) => { const el = $("#" + id); if (el) { el.className = "res " + cls; el.textContent = t; } };
    if (sec === "general") { await providerPage(b, close); b.scrollTop = 0; return; }
    if (sec === "styles") { await stylesPage(b, close); b.scrollTop = 0; return; }
    if (sec === "appearance") { appearancePage(b, close); done(); b.scrollTop = 0; return; }
    if (sec === "library") { await libraryPage(b, close); b.scrollTop = 0; return; }
    if (sec === "profile") {
      await Promise.all([loadSettings(), S.models ? 0 : loadModels()]);
      const p = await api("/api/profile");
      const ms = S.models?.models || [];
      b.innerHTML = `${close}<h3>${T('settings.profile')}</h3><p class="lead">So meshpool knows who it is talking to. This stays on this computer and goes into new chats.</p>
        <label class="field"><span>${T('settings.your_name')}</span><input id="pfName" value="${esc(p.name)}" maxlength="80" autocomplete="off" placeholder="${T('settings.for_example_sam_rivera')}"></label>
        <label class="field"><span>${T('settings.what_to_call_you')}</span><input id="pfAddr" value="${esc(p.address)}" maxlength="80" autocomplete="off" placeholder="${T('settings.for_example_sam')}"><small>${T('settings.leave_empty_to_use_your')}</small></label>
        <label class="field"><span>${T('settings.reply_language')}</span><input id="pfLang" list="pfLangs" value="${esc(p.language)}" maxlength="40" autocomplete="off" placeholder="${T('settings.match_what_i_write')}"><datalist id="pfLangs">${LANGS.map(l => `<option value="${l}">`).join("")}</datalist><small>meshpool answers in this language unless you write in another one.</small></label>
        <label class="field"><span>${T('settings.default_model_for_new_chats')}</span><select id="pfModel">${ms.map(m => `<option value="${esc(m.id)}" ${m.id === S.models.default ? "selected" : ""}>${esc(modelLabel(m.id, ms))}</option>`).join("") || `<option value="">${T('settings.add_a_key_to_see')}</option>`}</select></label>
        <div style="display:flex;gap:8px"><button class="btn primary" id="pfSave">Save</button></div><div class="res" id="pfRes"></div>`;
      $("#pfSave").onclick = async () => {
        try {
          const f = ["#pfName", "#pfAddr", "#pfLang"].map(k => $(k)), [name, address, language] = f.map(x => x.value);
          await post("/api/profile", {name, address, language});
          [name, address, language].forEach((v, i) => { f[i]._was = v; });
          if ($("#pfModel").value && $("#pfModel").value !== S.models?.default) { S.models = await post("/api/models/default", {id: $("#pfModel").value}); S.draft.model = S.models.default; store("model", S.draft.model); renderBar(); }
          res("pfRes", "ok", T('settings.saved_new_chats_use_it'));
        } catch (e) { res("pfRes", "bad", e.message); }
      };
    } else if (sec === "notify") {
      const n = nset();
      b.innerHTML = `${close}<h3>${T('settings.notifications')}</h3><p class="lead">Hear from meshpool when you have switched to another window. Nothing shows while you are looking at meshpool.</p>
        <ul class="rows2">${toggleRow("done", T('settings.when_a_chat_finishes'), T('settings.a_notification_when_a_long'), n.done)}${toggleRow("wait", T('settings.when_meshpool_needs_you'), "A notification when it asks a question or waits for your OK.", n.wait)}${toggleRow("suggest", T('settings.a_suggestion'), T('settings.at_most_one_a_day'), n.suggest)}${toggleRow("sound", T('settings.play_a_sound'), T('settings.a_short_tone_with_each'), n.sound)}</ul>
        <h3 style="font-size:16px;margin:20px 0 4px">${T('settings.quiet_hours')}</h3><p class="lead">${T('settings.no_suggestions_during_these_hours')}</p><div id="qhBox"></div>
        <div style="display:flex;gap:8px;margin-top:12px"><button class="btn" id="nTest">${T('settings.send_a_test_notification')}</button></div><div class="res" id="nRes"></div>`;
      window.renderQuietHours?.($("#qhBox", b));
      $$("[data-t]", b).forEach(x => x.onchange = () => { const v = nset(); v[x.dataset.t] = x.checked; store("notify", v); });
      $("#nTest").onclick = () => { post("/api/notify", {title: "meshpool", body: T('settings.this_is_a_test_notification')}).then(() => res("nRes", "ok", "Sent. If nothing appeared, allow notifications for meshpool in your system settings.")).catch(e => res("nRes", "bad", e.message)); if (nset().sound) { const keep = document.hidden; try { const a = new (window.AudioContext || window.webkitAudioContext)(), o = a.createOscillator(); o.connect(a.destination); o.frequency.value = 660; o.start(); o.stop(a.currentTime + .25); } catch (e) { /* no audio */ } } };
    } else if (sec === "suggest") {
      await window.renderSuggestSettings?.(b, close);
    } else if (sec === "caps") {
      const [feat, st] = await Promise.all([api("/api/capabilities"), loadSettings()]);
      // A machine-wide policy (policy.py) can fix settings: they show "Set by your organization" and cannot be changed here.
      const pol = S.settings?.policy || {}, rank = {ask: 0, edits: 1, auto: 2, skip: 3, bypass: 4}, over = k => !!pol.max_mode && rank[k] > rank[pol.max_mode];
      const lockNote = `<small class="why lockd">Set by your organization</small>`;
      let mode = defaultMode(); if (over(mode)) mode = pol.max_mode;
      const bu = (feat.features.find(f => f.id === "browser") || {}).browser_use;
      const row = f => toggleRow(f.id, f.name, f.desc, f.on && f.available, (f.locked ? lockNote : "") + (f.id === "memory" ? `<button class="linkbtn" data-go="personal" style="padding:0;text-align:left">${T('settings.manage_memory')}</button>` : f.reason ? `<small class="why" style="color:var(--del)">Not available here: ${esc(f.reason)}</small>` : f.note ? `<small class="why">${esc(f.note)}</small>` : ""), !f.available || !!f.locked);
      b.innerHTML = `${close}<h3>${T("set.caps")}</h3><p class="lead">What meshpool can do for you. Changes apply to new chats; chats already open keep what they started with.</p>
        <ul class="rows2" id="capL">${feat.features.filter(f => !f.advanced).map(row).join("")}</ul>
        <h3 style="font-size:16px;margin:20px 0 4px">${T('settings.always_available')}</h3><p class="lead">Making Word documents, slides, spreadsheets and PDFs, reading your files, and running scripts are part of meshpool. Choose here how much of it runs without a question.</p>
        <label class="field"><span>${T('settings.editing_files_and_running_commands')}</span><select id="capMode" ${pol.max_mode === "ask" ? "disabled" : ""}>${Object.entries(MODES).map(([k, [lb, d]]) => `<option value="${k}" ${k === mode ? "selected" : ""} ${over(k) ? "disabled" : ""}>${esc(lb)}</option>`).join("")}</select><small id="capModeD"></small><small>The starting point for new chats. You can change it for one chat from the settings button next to the message box.</small>${pol.max_mode ? lockNote : ""}</label>
        <label class="field"><span>${T('settings.harness_for_new_chats')}</span><select id="capHarness"><option value="meshpool-auto">Auto (recommended)</option>${harnessChoices().map(h => `<option value="${esc(h.id)}" ${h.id === store("harness_default") ? "selected" : ""}>${esc(h.name)}</option>`).join("")}</select><small>Auto picks the agent that suits each request. Choose one here to use it for every new chat; you can still change it for one chat from the model menu.</small></label>
        ${bu ? `<label class="field"><span>${T('settings.browser_for_browser_use')}</span><select id="capBrowser">${bu.modes.map(m => `<option value="${m.id}" ${m.id === bu.mode ? "selected" : ""} ${m.available ? "" : "disabled"}>${esc(m.name)}${m.available ? "" : " (not found)"}</option>`).join("")}</select><small id="capBrowserD"></small></label>
        <label class="field" id="capCdpW"><span>${T('settings.debugging_address')}</span><input id="capCdp" value="${esc(bu.cdp_url)}" placeholder="${esc(bu.default_cdp_url)}"><small>The address your browser listens on, from --remote-debugging-port.</small></label>
        <label class="field" id="capShowW"><span>${T('settings.show_the_browser_in_its')}</span><select id="capShow"><option value="0" ${bu.show_window ? "" : "selected"}>${T('settings.off_use_the_browser_panel')}</option><option value="1" ${bu.show_window ? "selected" : ""}>${T('settings.on_also_open_a_window')}</option></select><small>Off is best. You see the page inside meshpool and can click and type in it. Applies to new chats.</small></label>` : ""}
        <h3 style="font-size:16px;margin:20px 0 4px">Advanced</h3>
        <ul class="rows2">${feat.features.filter(f => f.advanced).map(row).join("")}</ul>
        <p class="lead" style="margin-top:12px">Which agent does the work, and how each one is set up: <button class="linkbtn" data-go="harnesses">${T('settings.agents')}</button></p><div class="res" id="capRes"></div>`;
      $$("[data-t]", b).forEach(x => x.onchange = async () => {
        try { const r = await post("/api/capabilities", {id: x.dataset.t, on: x.checked}); if (r?.features) S.caps = r.features; if (x.dataset.t === "plan_first") S.draft.plan = x.checked; res("capRes", "ok", x.dataset.t === "internet" ? "Saved. This applies at once, also in chats that are open." : "Saved. New chats use it."); void r; renderBar(); }
        catch (e) { x.checked = !x.checked; res("capRes", "bad", e.message); }
      });
      $("#capHarness").onchange = () => { const v = $("#capHarness").value; store("harness_default", v === "meshpool-auto" ? null : v); if (!S.cur) { S.draft.harness = modeHarness(); renderBar(); renderHero(); } res("capRes", "ok", "Saved. New chats use it."); };
      const showMode = () => { $("#capModeD", b).textContent = (MODES[$("#capMode", b).value] || [])[1] || ""; };   // what the choice means, under the box: in the options it made them wider than the page
      showMode();
      $("#capMode").onchange = async () => { showMode(); try { await post("/api/settings", {values: {MH_AGENT_PERMISSIONS: $("#capMode").value}}); S.draft.mode = ""; renderBar(); res("capRes", "ok", T('settings.saved_new_chats_start_this')); } catch (e) { res("capRes", "bad", e.message); } };
      if (bu) {
        const showBu = () => { const m = bu.modes.find(x => x.id === $("#capBrowser").value) || {}; $("#capBrowserD").textContent = `${m.desc || ""} (${m.detail || ""})`; $("#capCdpW").hidden = m.id !== "attach"; };
        $("#capBrowser").onchange = $("#capCdp").onchange = $("#capShow").onchange = async () => { showBu(); try { await post("/api/browser-use", {mode: $("#capBrowser").value, cdp_url: $("#capCdp").value, show_window: $("#capShow").value === "1"}); res("capRes", "ok", "Saved. New chats use it."); } catch (e) { res("capRes", "bad", e.message); } };
        showBu();
      }
      $$("[data-go]", b).forEach(x => x.onclick = () => renderSection(x.dataset.go));
    } else if (sec === "billing") {
      const sp = await api("/api/spend").catch(() => ({billing_url: ACCOUNT_URL}));
      const key = (S.settings?.fields || []).find(f => f.key === "MESHPOOL_API_KEY") || {};
      b.innerHTML = `${close}<h3>${T('settings.plan_and_billing')}</h3><p class="lead">Plans, payment methods and invoices are managed on your meshpool account. meshpool does not take payments in the app.</p>
        <div class="card" style="max-width:480px"><div class="chd"><span class="ci">${ICON.globe}</span><h3>${isMeshHost(baseHost()) ? T('signin.account') : T('settings.billed_by_provider')}</h3></div>
          <p class="muted" id="bWhat">${esc(billingText(key))}</p>
          ${key.set && isMeshHost(baseHost()) ? `<p id="bCredit" class="${creditLeft(sp.key).empty ? "bad" : ""}" style="font-size:var(--fs-l);font-weight:600;margin:4px 0 12px">${esc(creditLeft(sp.key).line)}</p>${quotaSpend(sp.key)}` : ""}
          <div class="row">${!isMeshHost(baseHost()) ? "" : key.set ? `<button class="btn primary" id="bOpen">${T('settings.open_my_account')}</button>` : `<button class="btn primary" id="bSign">${T('signin.button')}</button>`}<button class="btn" id="bUsage">${T('settings.see_usage')}</button></div></div>
        <div class="card" style="max-width:480px;margin-top:12px" id="bCapCard"><div class="chd"><span class="ci">${ICON.bolt}</span><h3>Spending limit per task</h3></div>
          <p class="muted">Each message you send is one task. meshpool stops it at this amount in US dollars, so a mistake cannot run up a bill. Type 0 for no limit.</p>
          <label class="field field-narrow"><span>Stop each task at (USD)</span><input id="bCap" type="text" inputmode="decimal" autocomplete="off" value="${esc(String(spendCap()))}"></label>
          <div class="pvact"><button class="btn primary" id="bCapSave">Save</button><span class="pvres" id="bCapRes" role="status"></span></div></div>`;
      if ($("#bOpen")) $("#bOpen").onclick = () => openExternal(sp.billing_url || ACCOUNT_URL);
      if ($("#bSign")) $("#bSign").onclick = () => renderSection("general");
      $("#bUsage").onclick = () => renderSection("usage");
      $("#bCapSave").onclick = async () => {
        const raw = $("#bCap").value.trim(), bad = capTyped(raw).bad, res = $("#bCapRes");
        if (bad) { res.className = "pvres bad"; res.textContent = T(bad); return; }
        try { await post("/api/settings", {values: {MH_BUDGET_USD: raw}}); await loadSettings(); const c = spendCap(); $("#bCap").value = String(c); res.className = "pvres ok"; res.textContent = c > 0 ? `Saved. Each task stops at ${fmtCost(c)}.` : "Saved. There is no spending limit."; }
        catch (e) { res.className = "pvres bad"; res.textContent = e.message; }
      };
    } else if (sec === "data") {
      const d = await api("/api/data");
      b.innerHTML = `${close}<h3>${T('settings.your_data')}</h3><p class="lead">Chats, memory, projects and settings are stored on this computer.</p>
        <div class="card" style="max-width:560px"><div class="chd"><span class="ci">${ICON.globe}</span><h3>${T('settings.where_your_messages_go')}</h3></div>
          <p class="muted">Your files and chats stay on this computer. When you send a message, the message and the parts of files meshpool reads for it go to meshpool.ai, which passes them to the company that makes the model you chose.</p>
          ${d.model_line ? `<p><b>${esc(d.model_line)}</b></p>` : ""}
          ${d.web_search_on ? `<p class="muted">Web search sends your search words to a search service. Turn the internet off in Settings, Features to stop that.</p>` : ""}
          <p class="muted"><button class="linkbtn" id="dHow" style="padding:0">${T('settings.how_each_company_handles_your')}</button></p>
          <p class="muted" id="dLinks"><a href="https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/DATA.md" target="_blank" rel="noopener">${T('settings.where_your_data_goes')}</a> · <a href="https://meshpool.ai/privacy" target="_blank" rel="noopener">${T('settings.privacy_policy')}</a> · <a href="https://meshpool.ai/terms" target="_blank" rel="noopener">${T('settings.terms_of_use')}</a></p></div>
        <div class="card" style="max-width:560px;margin-top:12px"><div class="chd"><span class="ci">${ICON.folder}</span><h3>${T('settings.where_it_is')}</h3></div><p class="muted" style="word-break:break-all">${esc(d.folder)}</p><p class="muted">${d.chats} chat${d.chats === 1 ? "" : "s"}${d.code ? `, ${d.code} code session${d.code === 1 ? "" : "s"}` : ""}, ${d.bytes > 1048576 ? (d.bytes / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(d.bytes / 1024)) + " KB"} of history.</p><div class="row"><button class="btn" id="dOpen">${T('settings.browse_the_folder')}</button></div></div>
        <div class="card" style="max-width:560px;margin-top:12px" id="dKeeper"><div class="chd"><span class="ci">${ICON.folder}</span><h3>Storage</h3></div>
          <p class="muted">meshpool manages its own folder: temp files a chat no longer uses are deleted, and it stays under the limit by deleting more temp files, then the oldest Undo copies. Your outputs, chats and attached files are always kept.</p>
          ${setRow("Storage limit", "The most meshpool's folder may take on this computer.", selOpts("dLimit", STORE_LIMITS.map(([v, l]) => [String(v), l]), String(STORE_LIMITS.some(k => k[0] === Math.round(d.keeper?.limit_gb ?? 15)) ? Math.round(d.keeper?.limit_gb ?? 15) : 15)))}
          ${setRow("Delete temp files on their own", "Temp files of chats that are not running, once they have not been used for a few hours.", selOpts("dAuto", [["1", "On"], ["0", "Off"]], d.keeper?.auto === false ? "0" : "1"))}
          <p class="muted" id="dKeepLine">${esc(keeperLine(d.keeper))}</p><div class="row"><button class="btn" id="dCleanNow">Clean up now</button></div></div>
        <div class="card" style="max-width:560px;margin-top:12px"><div class="chd"><span class="ci">${ICON.clock}</span><h3>${T('settings.keep_chat_files')}</h3></div>
          ${setRow(T('settings.keep_chat_files_for'), "Chats not used for this long are deleted with their files, once a day. Pinned and open chats stay.", selOpts("dKeep", KEEP_DAYS.map(([v, l]) => [String(v), l]), String(KEEP_DAYS.some(k => k[0] === d.keep_days) ? d.keep_days : 0)))}
          ${setRow(T('settings.undo_history_limit'), "Past this size the oldest saved copies are deleted, and Undo can no longer take back those changes. Open chats keep theirs.", selOpts("dCpMax", CP_LIMITS.map(([v, l]) => [String(v), l]), String(CP_LIMITS.some(k => k[0] === d.checkpoint_max_mb) ? d.checkpoint_max_mb : 0)))}</div>
        <div class="card" style="max-width:560px;margin-top:12px" id="dSpace"><div class="chd"><span class="ci">${ICON.trash}</span><h3>${T('settings.free_up_space')}</h3></div><p class="muted">See what each part takes, then choose what to delete. Nothing is deleted until you confirm.</p><div class="row"><button class="btn" id="dFree">${T('settings.show_what_takes_space')}</button></div></div>
        <div class="card" style="max-width:560px;margin-top:12px"><div class="chd"><span class="ci">${ICON.export}</span><h3>${T('settings.export')}</h3></div><p class="muted">A zip with your chats, scheduled tasks, memory and project settings. Project files you added are not included.</p><div class="row"><button class="btn" id="dExport">${T('settings.export_my_data')}</button></div></div>
        <div class="card" style="max-width:560px;margin-top:12px"><div class="chd"><span class="ci">${ICON.trash}</span><h3>${T('settings.delete_chats')}</h3></div><p class="muted">Removes every chat and the files made in chats without a folder. Memory, projects and settings stay.</p><div class="row"><button class="btn danger" id="dClear">${T('settings.delete_all_chats')}</button></div></div><div class="res" id="dRes"></div>`;
      $("#dHow").onclick = () => openExternal(ACCOUNT_URL);
      $("#dOpen").onclick = () => openHomeFolder("");
      // Keep chat files for N days and the Undo history limit: setting one deletes data from then on, so it asks first.
      const limitSel = (id, cur, msg, act, key) => { const sel = $("#" + id); let was = String(cur); sel.onchange = async () => {
        const v = +sel.value;
        if (v > 0 && !await ask(msg(v))) { sel.value = was; return; }
        try { const r = await post("/api/data", {action: act, [key]: v}); was = sel.value; res("dRes", "ok", v ? (r.deleted ? `Saved. ${r.deleted} older chat${r.deleted === 1 ? " was" : "s were"} deleted.` : r.freed ? `Saved. ${fmtBytes(r.freed)} freed.` : T('settings.saved')) : T('settings.saved_nothing_is_deleted_automatically')); if (r.deleted) await loadThreads(); }
        catch (e) { sel.value = was; res("dRes", "bad", e.message); } }; };
      limitSel("dKeep", d.keep_days || 0, v => ({title: `Delete chats older than ${dayWord(v)}?`, text: `Chats not used for ${dayWord(v)} are deleted with their files, now and once a day from now on. Pinned and open chats stay. This can't be undone.`, ok: `Keep ${dayWord(v)}`, cancel: T('settings.keep_everything'), danger: true}), "keep_days", "days");
      limitSel("dCpMax", d.checkpoint_max_mb || 0, v => ({title: `Limit Undo history to ${fmtBytes(v * 1048576)}?`, text: "When it grows past this, the oldest saved copies are deleted, now and once a day from now on. Undo can no longer take back those changes. Open chats keep theirs.", ok: "Set the limit", cancel: "No limit", danger: true}), "checkpoint_limit", "mb");
      // 0.0.43 storage keeper: the limit, temp cleanup on or off, and one cleanup now. None of it deletes outputs or chats.
      const keeperDone = r => { $("#dKeepLine").textContent = keeperLine(r.keeper); return r.swept && r.swept.freed ? `Done. ${fmtBytes(r.swept.freed)} freed.` : T('settings.saved'); };
      $("#dLimit").onchange = async () => { try { res("dRes", "ok", keeperDone(await post("/api/data", {action: "storage_limit", gb: +$("#dLimit").value}))); } catch (e) { res("dRes", "bad", e.message); } };
      $("#dAuto").onchange = async () => { try { res("dRes", "ok", keeperDone(await post("/api/data", {action: "temp_clean", on: $("#dAuto").value === "1"}))); } catch (e) { res("dRes", "bad", e.message); } };
      $("#dCleanNow").onclick = async () => { const bt = $("#dCleanNow"); bt.disabled = true; bt.textContent = "Cleaning…";
        try { const r = await post("/api/data", {action: "clean_now"}); $("#dKeepLine").textContent = keeperLine(r.keeper); res("dRes", "ok", r.swept && r.swept.freed ? `Done. ${fmtBytes(r.swept.freed)} freed.` : "Done. Nothing needed deleting."); }
        catch (e) { res("dRes", "bad", e.message); } finally { bt.disabled = false; bt.textContent = "Clean up now"; } };
      // Free up space: what each part takes, tick what to delete, confirm, and only that goes.
      const space = async () => {
        const box = $("#dSpace"); if (!box) return;
        const fb = $("#dFree"); if (fb) { fb.disabled = true; fb.textContent = "Measuring…"; }
        let st; try { st = await post("/api/data", {action: "sizes"}); } catch (e) { if (fb) { fb.disabled = false; fb.textContent = "Show what takes space"; } return res("dRes", "bad", e.message); }
        const by = Object.fromEntries(st.parts.map(p => [p.id, p]));
        const act = {sessions: ["old_chats", `Delete chats not used for ${selOpts("dOld", KEEP_DAYS.filter(k => k[0]).map(([v, l]) => [String(v), l]), "90")}`], checkpoints: ["checkpoints", "Clear Undo history"], window: ["window", `Clear the cache${by.window?.free ? ` (${fmtBytes(by.window.free)})` : ""}`]};
        box.innerHTML = `<div class="chd"><span class="ci">${ICON.trash}</span><h3>Free up space</h3></div><p class="muted">${fmtBytes(st.total)} in all, in ${esc(homePath(st.folder))}. Tick what to delete. Nothing is deleted until you confirm.</p>
          <ul class="rows2" id="dParts">${st.parts.map(p => `<li data-part="${esc(p.id)}"><span class="tg"><b>${esc(p.name)}</b><small>${esc(p.desc)}</small>${act[p.id] ? `<label class="switchrow"><input type="checkbox" data-free="${act[p.id][0]}" ${p.id === "window" && !p.free ? "disabled" : ""}> ${act[p.id][1]}</label>` : ""}</span><span class="cs">${fmtBytes(p.bytes)}</span></li>`).join("")}</ul>
          <div class="row"><button class="btn danger" id="dFreeGo" disabled>Delete selected</button></div>`;
        const ticks = () => $$("[data-free]:checked", box).map(x => x.dataset.free);
        $$("[data-free]", box).forEach(x => x.onchange = () => { $("#dFreeGo").disabled = !ticks().length; });
        $("#dOld", box).onclick = e => e.stopPropagation();
        $("#dFreeGo").onclick = async () => {
          const parts = ticks(), days = +($("#dOld", box)?.value || 0); if (!parts.length) return;
          const words = {old_chats: `Chats not used for ${dayWord(days)}, with their files. Pinned and open chats stay.`, checkpoints: "Undo history of chats that are not open. Undo can no longer take back those changes.", window: "The app window's cache. Your settings in it stay."};
          if (!await ask({title: "Delete these?", text: "This can't be undone.", list: parts.map(p => words[p]), ok: "Delete", cancel: "Keep them", danger: true})) return;
          $("#dFreeGo").disabled = true;
          try { const r = await post("/api/data", {action: "free", parts, days}); if (r.deleted) await loadThreads(); res("dRes", "ok", `Done. ${fmtBytes(r.freed)} freed${r.deleted ? `, ${r.deleted} chat${r.deleted === 1 ? "" : "s"} deleted` : ""}.`); space(); }
          catch (e) { res("dRes", "bad", e.message); $("#dFreeGo").disabled = false; }
        };
      };
      $("#dFree").onclick = space;
      $("#dExport").onclick = async () => {
        const go = $("#dExport"); go.disabled = true; res("dRes", "", "");
        try { const r = await post("/api/data", {action: "export"}); saveFile(r.name, Uint8Array.from(atob(r.data), c => c.charCodeAt(0)), "application/zip"); res("dRes", "ok", "Exported. Check your downloads."); }
        catch (e) { res("dRes", "bad", e.message); }
        go.disabled = false;
      };
      $("#dClear").onclick = async () => {
        if (!await ask({title: "Delete all chats?", text: `All ${d.total ?? d.chats} chats and code sessions are removed from this computer. This can’t be undone. Memory, projects and settings stay.`, ok: "Delete all chats", cancel: "Keep them", danger: true})) return;
        try { const r = await post("/api/data", {action: "clear_chats"}); await loadThreads(); newThread(); res("dRes", "ok", `${r.deleted} chat${r.deleted === 1 ? "" : "s"} deleted.`); } catch (e) { res("dRes", "bad", e.message); }
      };
    } else if (sec === "usage") {
      // The card's place is there from the start, as high as it was the last time: the credit comes from meshpool.ai, seconds later.
      const asked = api("/api/spend").catch(() => null);
      await base(sec);
      const kept = Number(store("usageCard")) || 170;
      b.querySelector(".lead")?.insertAdjacentHTML("afterend", `<div class="card" id="spCard" aria-busy="true" style="max-width:560px;margin:0 0 16px;min-height:${kept}px"><div class="chd"><span class="ci">${ICON.person}</span><h3>Your meshpool account</h3></div><span class="sk-bar" style="display:block;width:56%"></span></div>`);
      const place = $("#spCard", b);
      try {
        const sp = await asked;
        if (!sp || !place) throw new Error("no answer");
        const k = sp.key, days = sp.days || [], used = days.filter(d => d.calls);
        const pct = k.available && k.budget ? Math.min(100, Math.round(100 * k.spent / k.budget)) : null;
        const money = fmtCost;
        const billed = (k.billed || []).map(d =>
          `<li><span class="cn">${esc(d.day)}</span><span class="cs">${esc(money(d.cost))}</span></li>`).join("");
        // N3: each day's cost from the price table, and what the key itself was charged that day where the gateway
        // said (it counts the key's use on every device). U6: what the same calls cost less than at list prices.
        const dayLine = d => [`${fmt(d.in + d.out)} tokens`, `${d.calls} call${d.calls === 1 ? "" : "s"}`,
          d.calls > (d.unpriced_calls || 0) ? money(d.cost) + (d.unpriced_calls ? ` + ${d.unpriced_calls} unpriced` : "") : "",
          d.key_cost != null ? `${money(d.key_cost)} on your account that day` : ""].filter(Boolean).join(" · ");
        const saved = days.reduce((a, d) => a + (Number(d.saved) || 0), 0), listed = days.reduce((a, d) => a + (Number(d.list_calls) || 0), 0);
        const cl = creditLeft(k);
        const card = `<div class="card" id="spCard" style="max-width:560px;margin:0 0 16px"><div class="chd"><span class="ci">${ICON.person}</span><h3>Your meshpool account</h3></div>
          ${cl.unknown ? `<p id="spCredit" class="muted" style="margin:0 0 12px">Your credit is shown on meshpool.ai. <button class="linkbtn" id="spOpen" type="button" style="padding:0">Open my account</button></p>` : `<p id="spCredit" class="${cl.empty ? "bad" : ""}" style="font-size:var(--fs-l);font-weight:600;margin:0 0 8px">${esc(cl.line)}</p>`}
          ${k.source === "quota" ? quotaSpend(k) : k.available ? `<p style="font-size:var(--fs-xl);font-weight:600;margin:0 0 4px">${money(k.spent)}${k.budget ? ` <span class="muted" style="font-size:var(--fs-s);font-weight:400">of ${money(k.budget)}</span>` : ""}</p>${pct !== null ? `<div class="spbar ${pct >= 90 ? "bad" : pct >= 70 ? "warn" : ""}" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100" aria-label="Budget used"><i style="width:${pct}%"></i></div>` : `<p class="muted">No spending limit is set on this key.</p>`}`
            : ""}
          ${used.length ? `<div class="spsub" style="margin:16px 0 8px">By day, on this computer</div><ul class="spl" id="spDays">${used.slice(0, 7).map(d => `<li><span class="cn">${esc(new Date(d.day + "T12:00").toLocaleDateString("en", {weekday: "short", day: "numeric", month: "short"}))}</span><span class="cs">${esc(dayLine(d))}</span></li>`).join("")}</ul>` : ""}${billed ?
            `<div class="spsub" style="margin:16px 0 8px">${T('settings.billed_days')}</div><ul class="spl" id="spBilledDays">${billed}</ul>` : ""}
          ${listed > 0 && Math.abs(saved) > 1e-9 ? `<p class="${saved < 0 ? "bad" : "muted"}" id="spSaved">${saved < 0 ? `These calls cost ${money(-saved)} more than the labs' list prices` : `Saved ${money(saved)} vs provider list prices`} in the last ${days.length === 1 ? "day" : days.length + " days"}, on calls whose list price is known (USD, the lab's list price; DeepSeek's off-peak list).</p>` : ""}</div>`;
        const box = b.closest(".mbody"), next = place.nextElementSibling, was = next?.getBoundingClientRect().top;
        place.insertAdjacentHTML("afterend", card); const now = place.nextElementSibling; place.remove();
        store("usageCard", Math.ceil(now.offsetHeight)); now.style.minHeight = kept + "px";      // a shorter one leaves its room, so the text under it stays
        if (box && box.scrollTop > 0 && next) box.scrollTop += next.getBoundingClientRect().top - was;
        $("#spOpen", b)?.addEventListener("click", () => openExternal(sp.billing_url || ACCOUNT_URL));
      } catch (e) { const bar = place && $(".sk-bar", place); if (bar) bar.outerHTML = `<p class="muted">${T("settings.credit_not_loaded")}</p>`; place?.removeAttribute("aria-busy"); }
    } else {
      return base(sec);
    }
    done();
    b.scrollTop = 0;
  };
  setDraw.layers.push(base, renderSection); setDraw.own.libraryPage = libraryPage;
})();
