/* Settings: a modal over the current page. A left navigation (with search) of pages in groups, a thin header with a close
   button, and the page on the right. Every page that existed before is still here (renderSection in app.js draws the
   old ones, the code below draws the new ones: Models and providers, Appearance, Profile, Notifications, Capabilities,
   Plan and billing, Your data). The address hash follows the page: #settings/appearance. Loaded after app.js and
   before company.js, which adds Company and brand on top. */
"use strict";
// Navigation: [page, label, icon, [the sections it holds]]. A page with several sections gets tabs under the header.
const SET_NAV = [
  [["account", "Account and models", "user", ["profile", "general", "models", "billing", "usage"]],
   ["appearance", "Appearance", "palette", ["appearance", "notify"]],
   ["personal", "Memory and instructions", "brain", ["personal", "styles", "import"]],
   // One home for each (U-S5, U-N1): the sidebar's Plugins page shows what you have and can add, this page sets each
   // kind up.
   ["plugins", "Connectors and tools", "plug", ["connectors", "skills", "plugins", "mcp", "office", "web", "library"]],
   ["permissions", "Permissions and privacy", "lock", ["permissions", "data"]]],
];
// Pages for the few who need them sit under "Advanced", closed until someone opens it or searches for them. Scheduled
// tasks has one page, the sidebar's; its entry here opens it.
const SET_ADV = [["agents", "Agents", "cpu", ["harnesses"]], ["caps", "Features", "tool", ["caps", "suggest"]],
  ["code", "Code", "codebr", ["terminal", "advanced"]], ["company", "Company and brand", "stack", ["company"]],
  ["scheduled", "Scheduled tasks", "clock", ["scheduled"]]];
// Old addresses (#settings/privacy, #settings/models) still open the page that holds them now.
const SET_ALIAS = {privacy: "permissions", models: "account", billing: "account", usage: "account", notify: "appearance"};
const SET_ABOUT = ["about", "About and updates", "help", ["about"]];
const SET_GROUPS = [...SET_NAV.flat(), ...SET_ADV, SET_ABOUT].map(([k, lb, , subs]) => [k, lb, subs]);       // kept for company.js and old callers
// What each page holds, in the words people search with: Search matched page names only, so "folder", "approval" or
// "ask before" found nothing and "ask" found Scheduled tasks (UX audit 0.0.18). A query matches when each of its words
// starts a word of a page's name or keywords.
const SET_WORDS = {permissions: "permission permissions folder folders allow ask before approval approvals approve rules deny access sandbox asking prompts questions commands run without full never auto",
  data: "data export delete history privacy retention space storage disk free up clean cleanup keep days checkpoints undo cache size",
  general: "api key keys connection endpoint base url provider",
  models: "model models favorite default provider endpoint key api",
  harnesses: "agent agents codex pi hermes sign in login",
  notify: "notification notifications sound alert alerts sounds",
  appearance: "theme dark light font text size density language",
  caps: "feature features capability memory plan first web search browser computer",
  personal: "instructions memory about me custom style",
  styles: "style styles writing tone",
  import: "import chatgpt export zip",
  connectors: "connector connectors github gmail drive",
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
const SET_NAMES = {profile: "Profile", appearance: "Appearance", notify: "Notifications", suggest: "Suggestions", caps: "Features", personal: "Instructions and memory", styles: "Styles", web: "Web search",
  connectors: "Directory", skills: "Skills", plugins: "Plugin bundles", mcp: "Custom tools", general: "Key and connection", models: "Models", harnesses: "Agents",
  usage: "Usage", billing: "Plan and billing", permissions: "Permissions", data: "Your data", import: "Import chats",
  about: "About and updates", library: "Slide library", scheduled: "Scheduled tasks", terminal: "Terminal command", advanced: "More options", office: "Office apps"};
// company.js adds "Company and brand" to this list, as it did before.
const SECTIONS = Object.entries(SET_NAMES);
const setWords = k => (setName(k) + " " + (SET_WORDS[k] || "")).toLowerCase();
const setMatch = (hay, q) => q.split(/\s+/).filter(Boolean).every(w => (" " + hay).includes(" " + w));
const setName = k => SET_NAMES[k] || (SECTIONS.find(x => x[0] === k) || [])[1] || k;

function groupOfSection(sec) { return SET_GROUPS.find(g => g[2].includes(sec)) || SET_GROUPS.find(g => g[0] === (SET_ALIAS[sec] || sec)) || SET_GROUPS[0]; }
function markSettings(sec) {
  const g = groupOfSection(sec);
  $$(".mnav [data-g]").forEach(x => x.setAttribute("aria-current", x.dataset.g === g[0] ? "page" : "false"));
  const st = $("#subtabs"); if (!st) return;
  const subs = g[2].filter(k => SECTIONS.some(x => x[0] === k));
  st.hidden = subs.length < 2;
  if (st.dataset.g !== g[0]) { st.dataset.g = g[0]; st.innerHTML = subs.map(k => `<button role="tab" data-sub="${k}">${esc(setName(k))}</button>`).join(""); $$("[data-sub]", st).forEach(b => b.onclick = () => renderSection(b.dataset.sub)); }
  $$("[data-sub]", st).forEach(b => b.setAttribute("aria-selected", b.dataset.sub === sec));
  try { history.replaceState(null, "", "#settings/" + g[0]); } catch (e) { /* file or sandboxed frames */ }
}
function closeSettings() { $(".scrim:not(.dlg-scrim):not(.srch-scrim)")?.remove(); try { if (/^#settings/.test(location.hash)) history.replaceState(null, "", location.pathname + location.search); } catch (e) { /* ignore */ } }
// Settings entries whose one home is a page of the app (U-N1): they open that page, never a second copy of it.
const SET_PAGES = {scheduled: "scheduled"};
function openSettings(sec = "profile") {
  closePop(); closeCtx(); closeSearch?.();
  if (SET_PAGES[sec]) { closeSettings(); goPage(SET_PAGES[sec]); return; }
  $(".scrim:not(.dlg-scrim)")?.remove();
  if (!SECTIONS.some(x => x[0] === sec)) sec = groupOfSection(sec)[2].find(k => SECTIONS.some(x => x[0] === k)) || "profile";     // a group id (#settings/privacy) opens its first page
  const g0 = groupOfSection(sec);
  const sc = document.createElement("div"); sc.className = "scrim";
  const item = ([k, lb, ic, subs]) => `<button data-g="${k}" data-first="${subs[0]}" data-l="${esc((lb + " " + subs.map(setName).join(" ") + " " + (SET_WORDS[k] || "")).toLowerCase())}" aria-current="${k === g0[0] ? "page" : "false"}">${ICON[ic] || ""}<span>${lb}</span></button>`;
  sc.innerHTML = `<div class="modal" role="dialog" aria-modal="true" aria-label="Settings"><header class="mhead2"><h2 id="mtitle">Settings</h2><button class="iconbtn mx" aria-label="Close settings">${ICON.x}</button></header>
    <nav class="mnav" aria-label="${T('settings.settings_sections')}"><label class="msearch">${ICON.search}<input id="mnavq" placeholder="${T('composer.search')}" aria-label="${T('settings.search_settings')}" autocomplete="off" spellcheck="false"></label>
      ${SET_NAV.map(grp => `<div class="mgrp">${grp.map(item).join("")}</div>`).join("")}
      <details class="mgrp madv" id="madv" ${SET_ADV.some(a => a[0] === g0[0]) ? "open" : ""}><summary>${T('composer.advanced')}<span class="mch">${ICON.chev}</span></summary>${SET_ADV.map(item).join("")}
        <button class="mext" id="apiKeys">${T('settings.api_keys')}<span>${ICON.ext}</span></button></details>
      <span class="sp"></span><div class="mgrp">${item(SET_ABOUT)}</div>${MP.desktop && !S.settings?.native ? `<button id="quitApp">${ICON.logout}<span>${T('settings.quit_meshpool')}</span></button>` : ""}</nav>
    <div class="mmain"><div class="subtabs" id="subtabs" role="tablist" aria-label="Pages"></div><div class="mbody" id="mbody"></div></div></div>`;
  document.body.appendChild(sc);
  sc.addEventListener("mousedown", e => { if (e.target === sc) closeSettings(); });
  $(".mx", sc).onclick = closeSettings;
  $$(".mnav [data-g]", sc).forEach(b => b.onclick = () => renderSection(b.dataset.hit || b.dataset.first));
  $("#apiKeys", sc).onclick = () => openExternal(S.acct?.keys_url || ACCOUNT_URL);
  $("#mnavq", sc).oninput = e => {
    const q = e.target.value.trim().toLowerCase();
    $$(".mnav [data-g]", sc).forEach(b => {
      const subs = (SET_GROUPS.find(g => g[0] === b.dataset.g) || [, , []])[2];
      const hit = q ? (setMatch(b.textContent.toLowerCase(), q) ? subs[0] : subs.find(k => setMatch(setWords(k), q))) : "";
      b.hidden = !!q && !hit; b.dataset.hit = hit || "";               // a click opens the matching page (Privacy > Permissions)
    });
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
function setRow(title, desc, control) { return `<div class="sr-row"><div class="sr-t"><b>${esc(title)}</b>${desc ? `<small>${esc(desc)}</small>` : ""}</div><div class="sr-c">${control}</div></div>`; }
const selOpts = (id, opts, cur) => `<select class="sr-sel" id="${id}">${opts.map(([v, l]) => `<option value="${v}" ${v === cur ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
function appearancePage(b, close) {
  const keys = [["Esc", store("escstop") === "off" ? "Close what is open" : "Stop the running task, or close what is open"], [`${MOD}N`, "New chat"], [`${MOD}K`, "Search"], [`${MOD}B`, "Show or hide the sidebar"], [`${MOD}U`, "Add files"], [`${MOD}E`, "Show or fold steps"],
    [`${MOD}⇧D`, "Changes panel"], [`${MOD}J`, "Terminal"], [`${MOD},`, "Settings"], ["Enter", "Send"], ["Shift+Enter", "New line"], ["/", "Commands and skills"], ["$", "Skills"],
    ["P  R  A  D", "In a chat's title menu: pin, rename, archive, delete"], ["1 – 4", "In the model menu: pick that model"]];
  const th = store("theme") || "system";
  b.innerHTML = `${close}<h3>General</h3>
    ${setRow("Theme", "", `<div class="seg" role="radiogroup" aria-label="Theme">${[["system", "monitor", "Match the system"], ["light", "sun", "Light"], ["dark", "moon", "Dark"]].map(([v, ic, l]) => `<button role="radio" aria-checked="${th === v}" data-th="${v}" data-tip="${l}" aria-label="${l}">${ICON[ic]}</button>`).join("")}</div>`)}
    ${setRow("Interface font", "", selOpts("apFont", [["plex", "IBM Plex Sans"], ["system", "System font"]], store("font") || "plex"))}
    ${setRow("Response font", "", selOpts("apRFont", [["match", "Match interface"], ["system", "System font"], ["serif", "Serif"]], store("rfont") || "match"))}
    ${setRow("Transcript width", "", selOpts("apWidth", [["narrow", "Narrow"], ["normal", "Normal"], ["wide", "Wide"]], store("width") || "narrow"))}
    ${setRow("Text size", "", selOpts("apSize", [["small", "Small"], ["normal", "Normal"], ["large", "Large"]], store("size") || "normal"))}
    ${setRow("Density", "Compact fits more chats in the sidebar and tightens the spacing.", selOpts("apDensity", [["comfortable", "Comfortable"], ["compact", "Compact"]], store("density") || "comfortable"))}
    ${setRow("Steps", "Show every step as meshpool works, or fold them into a summary.", selOpts("apSteps", [["1", "Show every step"], ["0", "Fold into a summary"]], S.steps ? "1" : "0"))}
    ${setRow("Reasoning", "Show the model's reasoning, when it sends it, in a Thinking block.", selOpts("apThink", [["show", "Show"], ["hide", "Hide"]], store("thinking") || "show"))}
    ${setRow("Esc while a task runs", "Esc stops the running task. Turn this off to stop only with the Stop button.", selOpts("apEsc", [["on", "Stops the task"], ["off", "Does nothing"]], store("escstop") || "on"))}
    <h4 class="sr-h">Accessibility</h4>
    ${setRow("Motion", "Reduce motion in the app, or follow your system setting.", selOpts("apMotion", [["system", "System"], ["reduce", "Reduce"]], store("motion") || "system"))}
    ${setRow("Contrast", "Increase contrast for text and lines, or follow your system setting.", selOpts("apContrast", [["system", "System"], ["high", "High"]], store("contrast") || "system"))}
    ${setRow("Popups", "Keep popups on screen until you close them. Otherwise they go away after a few seconds.", selOpts("apPopups", [["auto", "Auto-dismiss"], ["keep", "Keep until closed"]], store("popups") || "auto"))}
    <h4 class="sr-h">Code</h4>
    ${setRow("Code font", "A font installed on this computer. Leave empty for the default.", `<input class="sr-in" id="apCodeFont" value="${esc(store("codefont") || "")}" placeholder="IBM Plex Mono" spellcheck="false" autocomplete="off">`)}
    ${setRow("Code font size", "", selOpts("apCodeSize", [["12", "12 px"], ["13", "13 px (default)"], ["14", "14 px"], ["16", "16 px"]], String(store("codesize") || 13)))}
    ${setRow("Code colours", "Colour the code in replies by its syntax.", selOpts("apCodeColor", [["on", "On"], ["off", "Off"]], store("codecolor") || "on"))}
    <h4 class="sr-h">Keyboard shortcuts</h4><div class="keys">${keys.map(([k, d]) => `<kbd>${esc(k)}</kbd><span>${esc(d)}</span>`).join("")}</div>`;
  const on = (id, fn) => { $("#" + id).onchange = e => { fn(e.target.value); applyAppearance(); }; };
  $$("[data-th]", b).forEach(x => x.onclick = () => { store("theme", x.dataset.th); applyAppearance(); $$("[data-th]", b).forEach(y => y.setAttribute("aria-checked", String(y === x))); });
  on("apFont", v => store("font", v)); on("apRFont", v => store("rfont", v)); on("apWidth", v => store("width", v)); on("apSize", v => store("size", v)); on("apDensity", v => store("density", v));
  on("apMotion", v => store("motion", v)); on("apContrast", v => store("contrast", v)); on("apPopups", v => store("popups", v)); on("apCodeSize", v => store("codesize", +v));
  on("apThink", v => store("thinking", v)); on("apEsc", v => store("escstop", v)); on("apCodeColor", v => store("codecolor", v));
  $("#apCodeFont").onchange = e => { store("codefont", e.target.value.trim()); applyAppearance(); };
  $("#apSteps").onchange = () => { if (($("#apSteps").value === "1") !== !!S.steps) toggleSteps(); };
}

/* ---------- Models and providers > Connection ---------- */
// Plan and billing: what this computer runs on. The key field holds any provider's key, so "A Meshpool key is saved"
// was shown to someone using another provider's key or a ChatGPT plan.
// The spending limit per task (MH_BUDGET_USD): unset, blank, text, 0 or a negative number mean none (the default since
// 0.0.36); a positive amount someone typed is the limit.
function spendCap() {
  const f = (S.settings?.fields || []).find(x => x.key === "MH_BUDGET_USD") || {};
  const raw = String(f.value != null && String(f.value).trim() !== "" ? f.value : (f.default != null ? f.default : "0")).trim();
  const n = Number(raw);
  return raw !== "" && Number.isFinite(n) && n > 0 ? n : 0;
}
function capLine() {
  const c = spendCap();
  return c > 0 ? `meshpool stops each task at ${fmtCost(c)}, so a mistake cannot run up a bill. You can change this in Settings, Plan and billing.`
    : "No spending limit is set. You can set one in Settings, Plan and billing.";
}
// The host the saved base URL points at ("" when it is the default, which is meshpool.ai).
function baseHost() {
  try { return new URL((S.settings?.fields || []).find(f => f.key === "MESHPOOL_BASE_URL")?.value || "").host; } catch (e) { return ""; }
}
const isMeshHost = h => !h || /(^|\.)meshpool\.ai(:\d+)?$/i.test(h);
function billingText(key) {
  const prov = S.settings?.provider || "meshpool", host = baseHost();
  if (prov === "chatgpt") return "meshpool runs on your ChatGPT subscription, so its usage is billed on your ChatGPT plan by OpenAI. A meshpool account is only needed for a meshpool key.";
  if (prov === "custom" || !isMeshHost(host)) return `meshpool runs on your own API key${host ? " for " + host : ""}, so its usage is billed by that provider, not by meshpool. A meshpool account is only needed for a meshpool key.`;
  return key.set ? "A meshpool key is saved on this computer. Open your account to add credit, see invoices or create another key." : "No meshpool key is saved yet. Open your account to get one.";
}
// What the key can still spend, in plain words, from /api/spend's "key". {line, empty, unknown}: the account page is
// the answer when the gateway does not say.
function creditLeft(k) {
  k = k || {};
  if (k.available && k.budget != null && k.budget > 0) { const left = Math.max(0, k.budget - (k.spent || 0)); return {line: left > 0 ? `Credit left: ${fmtCost(left)}` : "Your account has no credit left.", empty: left <= 0}; }
  if (k.no_credit || (k.available && k.budget != null && k.spent >= k.budget)) return {line: "Your account has no credit left.", empty: true};
  return {line: "meshpool.ai shows your credit.", unknown: true};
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
// Base URL and key -> Test connection -> the endpoint's models -> pick the default -> Save. Logins already on this
// computer come first. The key is never shown: a saved one reads "•••• 1234" with a Change link.
async function providerPage(b, close) {
  b.innerHTML = `${close}<h3>${T('settings.models_and_providers')}</h3><p class="lead">Connect meshpool to a model endpoint: yours, or a login you already have on this computer.</p><div class="pnote">${T('onb.loading')}</div>`;
  let cur, lg;
  try { [cur, lg] = await Promise.all([api("/api/provider"), api("/api/provider/logins").catch(() => ({logins: []})), loadSettings()]); }
  catch (e) { b.innerHTML = `${close}<h3>Key and connection</h3><div class="res bad">${esc(e.message)}</div>`; return; }
  const cat = cur.catalog || [];
  const isMesh = /(^|\.)meshpool\.ai(:\d+)?$/i.test(String(cur.host || PV_host(cur.base_url) || "")) && cur.provider !== "chatgpt" && cur.provider !== "custom";
  const st = {base: isMesh ? "" : cur.base_url || "", wire: isMesh ? "auto" : cur.wire || "auto", env: "", changeKey: !cur.key_set || isMesh, models: null, picked: "", typed: "", q: "", ok: false,
              kind: "", header: cur.auth_header || "", scheme: cur.auth_scheme || "", version: cur.api_version || "", dep: cur.deployment ? (cur.default_model || "") : "", seen: cur.kind || ""};
  const AZ = /\.(openai|cognitiveservices|services\.ai)\.azure\.(com|us|cn)(\/|$|:)/i;
  const isAz = () => (st.kind || st.seen || "").startsWith("azure") || AZ.test(st.base);
  const catKind = id => cat.find(c => c.id === (st.kind || st.seen));
  const logins = (lg.logins || []);
  const row = (title, text, btn, id, badge) => `<li><span class="tg"><b>${title}</b><small>${text}</small></span>${badge ? `<span class="badge added">${badge}</span>` : ""}${btn ? `<button class="btn ${badge ? "" : "primary"}" id="${id}">${btn}</button>` : ""}</li>`;
  const found = [];
  for (const l of logins) {
    if (l.kind === "chatgpt") {
      if (!l.found) found.push(row("ChatGPT", T('settings.use_your_chatgpt_plan_with'), T('settings.sign_in_with_chatgpt'), "lgChatgptIn"));
      else if (l.usable === false) found.push(row("ChatGPT", esc(l.note || "Signed in, but this sign-in can't be used here."), "", ""));
      else found.push(row("ChatGPT", `Signed in with the Codex CLI${l.account ? " as " + esc(l.account) : ""}${l.plan ? " · " + esc(l.plan) : ""}`, l.active ? "Using" : "Use", "lgChatgpt", l.active ? T('settings.in_use') : ""));
    } else if (l.kind === "claude_code" && l.found) found.push(claudeRow(l));
    else if (l.kind === "env_key" && l.found) found.push(row(`${esc(l.env)} found in your environment`, `${esc(l.key_hint || "")}${l.base_url ? " · " + esc(PV_host(l.base_url)) : ""}`, "Use", "lgEnv-" + l.env));
  }
  const pvHost = String(cur.host || PV_host(cur.base_url) || "");
  const advOpen = cur.provider === "custom" || (cur.key_set && !isMesh && cur.provider !== "chatgpt");   // a meshpool key needs none of it
  const dm = cur.default_model || S.models?.default || "";   // the model new chats use, set here or the endpoint's own default
  const keyHint = cur.key_hint ? "•••• " + String(cur.key_hint).replace(/[^A-Za-z0-9]/g, "").slice(-4) : "••••";
  // Sign in with meshpool on: the meshpool key comes only from signing in (no key box); a key for another service
  // keeps its own row under "Use another model service instead".
  const mpSign = !!S.settings?.meshpool_signin && (isMesh || !cur.key_set) && cur.provider !== "chatgpt" && cur.provider !== "custom";
  const mpIn = mpSign && cur.key_set && isMesh;
  b.innerHTML = `${close}<h3>Key and connection</h3><p class="lead">Connect meshpool to a model endpoint: yours, or a login you already have on this computer.</p>
    ${mpSign ? `<h4 class="sr-h first">meshpool account</h4>
    <p class="muted" id="mpSignState">${mpIn ? "Connected to your meshpool account. Sign in again if chats say your sign-in has ended, or to switch account." : "Not signed in. Sign in with your meshpool account: meshpool makes a key for this computer."}</p>
    <div class="pvact"><button class="btn${mpIn ? "" : " primary"}" id="mpSignIn" type="button">${mpIn ? "Sign in again" : "Sign in with meshpool"}</button><span class="pvres" id="mpRes" role="status"></span></div>`
    : `<h4 class="sr-h first">${cur.key_set && !isMesh ? T('settings.key_saved_heading') : "meshpool API key"}</h4>
    <div class="field"><span>${T('settings.your_key')}</span><span class="keyrow" id="mpKeyRow">${cur.key_set ? `<input id="mpMask" value="${esc(keyHint)}" readonly aria-label="${T('settings.saved_key')}">${isMesh ? `<button class="btn" id="mpChange" type="button">${T('settings.change')}</button>` : ""}` : `<input id="mpKey" type="password" autocomplete="off" spellcheck="false" placeholder="${T('settings.paste_your_meshpool_key')}"><button class="btn" id="mpShow" type="button">Show</button>`}</span></div>
    <div class="pvact"><button class="btn primary" id="mpSave"${cur.key_set ? " hidden" : ""}>Save</button><span class="pvres" id="mpRes" role="status">${cur.key_set ? T('settings.your_key_is_saved') : ""}</span></div>`}
    ${!cur.key_set ? `<p class="pnote">${T('onb.no_key_yet')}<a href="https://meshpool.ai/auth/signup" target="_blank" rel="noopener">${T('onb.sign_up_at_meshpoolai')}</a> · <a href="https://meshpool.ai/auth/signin" target="_blank" rel="noopener">${T('settings.add_credit')}</a></p>` : isMesh ? `<p class="pnote"><a href="https://meshpool.ai/auth/signin" target="_blank" rel="noopener">${T('settings.add_credit')}</a></p>` : `<p class="pnote">${T('settings.key_other_host').replace("{host}", esc(pvHost))}</p>`}
    ${cur.key_env ? `<div class="pnote" id="pvEnvKey" role="status">Using the key from your shell environment (${esc(cur.key_env)}).${cur.key_overrides_saved ? " It is used instead of the key saved here." : ""} To use a key saved in meshpool, remove ${esc(cur.key_env)} from your shell profile, then restart meshpool.</div>` : ""}
    ${found.length ? `<h4 class="sr-h">Use an existing login</h4><ul class="rows2">${found.join("")}</ul>` : ""}
    <h4 class="sr-h">Connection</h4>
    <div class="provnow">${cur.provider === "chatgpt" ? "Using your ChatGPT sign-in." : dm ? `Using <b>${esc(modelName(dm))}</b>${devOn() ? ` on ${esc(cur.host || PV_host(cur.base_url))}` : ""}.` : "No default model chosen yet."}</div>
    <details class="pvadv2"${advOpen ? " open" : ""}><summary>Use another model service instead (advanced)</summary>
    <label class="field"><span>Provider</span><select id="pvKind"><option value="">Detect from the address</option>${cat.map(c => `<option value="${esc(c.id)}">${esc(c.label)}</option>`).join("")}</select><small id="pvKindNote">Pick one to see what to paste, or paste an address and meshpool recognises it.</small></label>
    <label class="field"><span>Base URL</span><input id="pvBase" spellcheck="false" autocomplete="off" value="${esc(st.base)}" placeholder="https://api.example.com/v1"><small>The address of your model service. It usually ends in /v1.</small></label>
    <div id="pvAz" hidden><label class="field"><span id="pvDepLbl">Deployment name</span><input id="pvDep" spellcheck="false" autocomplete="off" placeholder="the name you gave the model in Azure" value="${esc(st.dep)}"><small>Azure runs your own named deployments. Type the deployment name exactly as it appears in Azure AI Foundry, Deployments (not the model's own name).</small></label>
      <label class="field" id="pvVerRow"><span>API version</span><input id="pvVer" spellcheck="false" autocomplete="off" placeholder="2024-10-21" value="${esc(st.version)}"><small>Leave it empty: meshpool then uses Azure's newer route, which needs no version. Fill it only if your resource uses the older deployment route. A version pasted inside the address is picked up too.</small></label></div>
    <div class="field"><span>API key</span><span class="keyrow" id="pvKeyRow">${st.changeKey ? `<input id="pvKey" type="password" autocomplete="off" spellcheck="false" placeholder="Paste your key"><button class="btn" id="pvShow" type="button">Show</button>` : `<input id="pvMask" value="${esc(keyHint)}" readonly aria-label="Saved key"><button class="btn" id="pvChange" type="button">Change</button>`}</span></div>
    <details class="pvadv"${st.header || st.scheme || st.ver ? " open" : ""}><summary>Key header and Azure options</summary>
      <label class="field"><span>Key header</span><input id="pvHeader" spellcheck="false" autocomplete="off" value="${esc(st.header)}" placeholder="automatic (api-key for Azure, otherwise Authorization)"><small>Only if your service wants the key in another header, for example api-key or x-api-key.</small></label>
      <label class="field"><span>Key scheme</span><select id="pvScheme"><option value="">Automatic</option>${["bearer", "basic", "token", "raw"].map(x => `<option value="${x}"${st.scheme === x ? " selected" : ""}>${{bearer: "Bearer key", basic: "Basic user:password", token: "Token key", raw: "The key alone"}[x]}</option>`).join("")}</select></label>
    </details>
    <div class="pvact"><button class="btn primary" id="pvTest">Test connection</button><span class="pvres" id="pvRes" role="status"></span></div>
    <div id="pvModels" hidden></div>
    <div class="pnote" id="pvAgentNote" hidden></div>
    <div class="pvact"><button class="btn primary" id="pvSave" disabled>Save</button><span class="pvres" id="pvSaveRes" role="status"></span></div>
    </details>`;
  const say = (id, cls, t) => { const el = $("#" + id, b); el.className = "pvres " + cls; el.textContent = t; };
  const syncKind = () => {
    const c = catKind(), az = isAz() || !!(c && (c.deployment || c.lists === false));
    $("#pvAz", b).hidden = !az;
    $("#pvVerRow", b).hidden = !((st.kind || st.seen) === "azure-classic" || (st.kind || st.seen) === "azure-foundry" || (!st.kind && !st.seen && AZ.test(st.base)));
    $("#pvDepLbl", b).textContent = c && c.deployment || AZ.test(st.base) ? "Deployment name" : "Model name";
    $("#pvKindNote", b).textContent = c ? `${c.note || ""} ${c.key_hint || ""}`.trim() : "Pick one to see what to paste, or paste an address and meshpool recognises it.";
    const an = $("#pvAgentNote", b), notes = Object.values(cur.agent_notes || {});
    an.hidden = !(notes.length && (st.kind || st.seen).startsWith("azure")); an.textContent = notes.join(" ");
  };
  $("#pvKind", b).value = ""; $("#pvKind", b).onchange = e => { st.kind = e.target.value; st.wire = "auto"; const c = catKind(); if (c && c.base && !st.base) { st.base = c.base; $("#pvBase", b).value = st.base; } if (c && c.base) $("#pvBase", b).placeholder = c.base; touched(); syncKind(); };
  const key = () => ($("#pvKey", b)?.value || "").trim();
  const drawModels = () => {
    const box = $("#pvModels", b); box.hidden = !st.models;
    if (!st.models) return;
    const q = st.q.toLowerCase(), list = st.models.filter(m => !q || (m.id + " " + pvModelName(m)).toLowerCase().includes(q));
    box.innerHTML = st.models.length
      ? `<h4 class="sr-h">Default model</h4><p class="lead small">Pick the model new chats start with. You can change it per chat later.</p><label class="gsearch full">${ICON.search}<input id="pvQ" placeholder="Search ${st.models.length} models" value="${esc(st.q)}" autocomplete="off" aria-label="Search models"></label>
         <div class="pvlist" role="radiogroup" aria-label="Default model">${list.map(m => `<button class="pvm" role="radio" aria-checked="${m.id === st.picked}" data-m="${esc(m.id)}"><span>${esc(pvModelName(m))}${pvTwin(m, st.models) ? ` <small class="mono">${esc(m.id)}</small>` : ""}</span>${m.context ? `<em>${m.context >= 1000 ? Math.round(m.context / 1000) + "K" : m.context}</em>` : ""}${m.id === st.picked ? `<i class="vchk">${ICON.check}</i>` : ""}</button>`).join("") || `<div class="pnote">No models match.</div>`}</div>`
      : `<h4 class="sr-h">Default model</h4><p class="lead small">This endpoint connected but doesn't list its models. Type the name of the one to use.</p><label class="field"><span>Model name</span><input id="pvTyped" spellcheck="false" autocomplete="off" placeholder="for example gpt-4o" value="${esc(st.typed)}"></label>`;
    $("#pvQ", box)?.addEventListener("input", e => { const pos = e.target.selectionStart; st.q = e.target.value; drawModels(); const i = $("#pvQ", box); i.focus(); i.setSelectionRange(pos, pos); });
    $$("[data-m]", box).forEach(x => x.onclick = () => { st.picked = x.dataset.m; drawModels(); gate(); });
    $("#pvTyped", box)?.addEventListener("input", e => { st.typed = e.target.value.trim(); gate(); });
  };
  const gate = () => { $("#pvSave", b).disabled = !(st.ok && (st.models?.length ? st.picked : st.typed)); };
  const touched = () => { st.ok = false; st.models = null; st.picked = ""; $("#pvModels", b).hidden = true; $("#pvRes", b).textContent = ""; gate(); };
  $("#pvBase", b).oninput = e => { st.base = e.target.value.trim(); st.env = ""; st.seen = ""; st.wire = "auto"; touched(); syncKind(); };   // QA: a new address never keeps the old one's protocol (a Messages endpoint then a generic one failed 4/4)
  b.addEventListener("input", e => { if (e.target.id === "pvDep") { st.dep = e.target.value.trim(); touched(); } if (e.target.id === "pvVer") { st.version = e.target.value.trim(); touched(); } });
  syncKind();
  b.addEventListener("input", e => { if (e.target.id === "pvKey") touched(); if (e.target.id === "pvHeader") { st.header = e.target.value.trim(); touched(); } });
  b.addEventListener("change", e => { if (e.target.id === "pvScheme") { st.scheme = e.target.value; touched(); } });
  const adv = () => ({auth_header: st.header, auth_scheme: st.scheme});
  b.addEventListener("click", e => {
    if (e.target.closest("#pvChange")) { st.changeKey = true; $("#pvKeyRow", b).innerHTML = `<input id="pvKey" type="password" autocomplete="off" spellcheck="false" placeholder="Paste the new key"><button class="btn" id="pvShow" type="button">Show</button>`; $("#pvKey", b).focus(); touched(); }
    if (e.target.closest("#pvShow")) { const i = $("#pvKey", b); i.type = i.type === "password" ? "text" : "password"; $("#pvShow", b).textContent = i.type === "password" ? "Show" : "Hide"; }
  });
  $("#pvTest", b).onclick = async () => {
    if (!st.base) { $("#pvBase", b).focus(); return say("pvRes", "bad", "Enter the base URL first."); }
    const btn = $("#pvTest", b); btn.disabled = true; say("pvRes", "", "Testing…");
    try {
      const r = await post("/api/provider/test", {base_url: st.base, ...(key() ? {api_key: key()} : {}), wire: st.wire, ...(st.env ? {env: st.env} : {}),
        model: st.dep, api_version: st.version, kind: st.kind, ...adv()});
      if (r.kind) { st.seen = r.kind; if (r.api_version && !st.version && (r.kind === "azure-classic" || r.kind === "azure-foundry")) { st.version = r.api_version; $("#pvVer", b).value = st.version; } if (r.model && !st.dep) { st.dep = r.model; $("#pvDep", b).value = st.dep; } syncKind(); }
      if (!r.ok) { st.ok = false; st.models = null; drawModels(); say("pvRes", "bad", r.error || "That didn't work."); if (r.needs_model) $("#pvDep", b).focus(); }
      else {
        st.ok = true; st.base = r.base_url || st.base; st.wire = r.wire || st.wire; st.models = r.models || []; $("#pvBase", b).value = st.base;
        if (r.deployment && st.models.length === 1) st.picked = st.models[0].id;
        if (st.picked && !st.models.some(m => m.id === st.picked)) st.picked = "";
        say("pvRes", "ok", `Connected in ${r.latency_ms} ms.${st.models.length ? ` ${st.models.length} model${st.models.length === 1 ? "" : "s"} available.` : ""}${r.error ? " " + r.error : ""}`);
        drawModels();
      }
    } catch (err) { say("pvRes", "bad", err.message); }
    btn.disabled = false; gate();
  };
  $("#pvSave", b).onclick = async () => {
    const model = st.models?.length ? st.picked : st.typed; if (!model) return;
    let confirm_env = false;
    if (st.env) { if (!await ask({title: `Use ${st.env} from your environment?`, text: `meshpool saves this key in its settings on this computer, and sends it only to ${PV_host(st.base)}.`, ok: "Use this key"})) return; confirm_env = true; }
    const btn = $("#pvSave", b); btn.disabled = true; say("pvSaveRes", "", "Saving…");
    try {
      const sv = await post("/api/provider/save", {base_url: st.base, ...(key() ? {api_key: key()} : {}), wire: st.wire, default_model: model, allow_custom: !st.models?.length || st.models.length === 1 && st.models[0].id === st.dep, api_version: st.version, kind: st.kind || st.seen, ...adv(), ...(st.env ? {env: st.env, confirm_env} : {})});
      await loadSettings(); await refreshAccount(); await loadModels(true); await loadHarnesses(); S.draft.model = S.models.default; store("model", S.draft.model); renderBar(); renderHero?.();
      if (sv && sv.refused) { say("pvSaveRes", "bad", "Saved, but the provider refused a test message: " + sv.refused); btn.disabled = false; return; }
      toast(sv && sv.verified ? "Saved. " + modelName(model) + " answered a test message; new chats use it."   // QA: never Connected before a chat went through
            : "Saved. New chats use " + modelName(model) + ". It has not answered a test message yet, so the first chat shows whether it works.", 7000); providerPage(b, close);
    } catch (err) { say("pvSaveRes", "bad", err.message); btn.disabled = false; }
  };
  // The meshpool key: paste it and press Save. One request checks it and, only when it works, saves it with meshpool's
  // address and clears anything a custom endpoint left (key header, scheme, a model meshpool does not serve).
  const mpSave = async () => {
    const k = ($("#mpKey", b)?.value || "").trim();
    if (!k) { $("#mpKey", b)?.focus(); return say("mpRes", "bad", "Paste your meshpool key first."); }
    const btn = $("#mpSave", b); btn.disabled = true; say("mpRes", "", "Checking your key…");
    try {
      const r = await post("/api/onboard", {provider: "meshpool", key: k});
      if (!r.ok) { say("mpRes", "bad", connMsg(r.detail)); btn.disabled = false; return; }
      await loadSettings(); await refreshAccount(); await loadModels(true); await loadHarnesses(); S.draft.model = S.models.default; store("model", S.draft.model); renderBar(); renderHero?.();
      toast(r.no_credit ? "Key saved. It works, but your account has no credit left: add credit at meshpool.ai." : "Key saved. meshpool is connected.", 6000);
      providerPage(b, close);
    } catch (err) { say("mpRes", "bad", err.message); btn.disabled = false; }
  };
  if ($("#mpSave", b)) $("#mpSave", b).onclick = mpSave;
  if ($("#mpSignIn", b)) $("#mpSignIn", b).onclick = async () => {
    const btn = $("#mpSignIn", b); btn.disabled = true;
    const ok = await mpSignIn((t, bad) => say("mpRes", bad ? "bad" : "", t));
    btn.disabled = false;
    if (ok) { await mpSignedIn(); toast("You are signed in. meshpool is connected.", 6000); providerPage(b, close); return; }
    if (mpSignIn.serviceError && !$("#mpKeyAlt", b)) {        // meshpool's side failed: the key box, so no one is locked out
      btn.closest(".pvact").insertAdjacentHTML("afterend", `<p class="pnote" id="mpKeyAlt">Sign-in is not working right now. <button class="linkbtn" id="mpKeyAltGo" type="button">Use your meshpool API key instead</button></p>`);
      $("#mpKeyAltGo", b).onclick = () => { $("#mpKeyAlt", b).outerHTML = `<div class="field"><span>${T('settings.your_key')}</span><span class="keyrow" id="mpKeyRow"><input id="mpKey" type="password" autocomplete="off" spellcheck="false" placeholder="${T('settings.paste_your_meshpool_key')}"><button class="btn" id="mpShow" type="button">Show</button></span></div><div class="pvact"><button class="btn primary" id="mpSave">Save</button></div>`; $("#mpSave", b).onclick = mpSave; $("#mpKey", b).focus(); };
    }
  };
  b.addEventListener("click", e => {
    if (e.target.closest("#mpChange")) { $("#mpKeyRow", b).innerHTML = `<input id="mpKey" type="password" autocomplete="off" spellcheck="false" placeholder="Paste the new key"><button class="btn" id="mpShow" type="button">Show</button>`; $("#mpSave", b).hidden = false; say("mpRes", "", ""); $("#mpKey", b).focus(); }
    if (e.target.closest("#mpShow")) { const i = $("#mpKey", b); i.type = i.type === "password" ? "text" : "password"; $("#mpShow", b).textContent = i.type === "password" ? "Show" : "Hide"; }
  });
  b.addEventListener("keydown", e => { if (e.target.id === "mpKey" && e.key === "Enter") mpSave(); });
  const useLogin = async kind => { try { const r = await post("/api/provider/use", {kind}); await loadSettings(); await refreshAccount(); await loadModels(true); await loadHarnesses(); renderBar(); toast(r.message || "Switched."); providerPage(b, close); } catch (err) { toast(err.message, 6000); } };
  $("#lgChatgpt", b)?.addEventListener("click", () => useLogin("chatgpt"));
  $("#lgCode", b)?.addEventListener("click", () => useLogin("claude_code"));
  $("#lgClaudeIn", b)?.addEventListener("click", async () => {
    let r; try { r = await post("/api/harness-login", {id: "claude-agent"}); } catch (err) { return toast(err.message, 6000); }
    toast(r.message, 8000);
    const t0 = Date.now(), tick = async () => {
      if (!$("#lgClaudeIn", b) && !$("#lgClaudeState", b)) return;          // the page was left
      const now = (await api("/api/provider/logins").catch(() => ({logins: []}))).logins.find(x => x.kind === "claude_code") || {};
      if (now.signed_in || now.signin?.failed || !now.signin?.running || Date.now() - t0 > 600000) { await loadHarnesses(); renderBar(); providerPage(b, close); if (now.signed_in) toast("Claude Code is signed in."); return; }
      const st = $("#lgClaudeState", b); if (st) st.innerHTML = claudeSigninLine(now.signin);
      setTimeout(tick, 3000);
    };
    setTimeout(tick, 1500);
  });
  $("#lgClaudeOut", b)?.addEventListener("click", async () => {
    if (!await ask({title: "Sign out of Claude Code?", text: "This runs `claude auth logout`: Claude Code is signed out on this computer, in your terminal too.", ok: "Sign out"})) return;
    try { const r = await post("/api/harness-logout", {id: "claude-agent"}); toast(r.message, 6000); } catch (err) { toast(err.message, 6000); }
    await loadHarnesses(); renderBar(); providerPage(b, close);
  });
  $("#lgChatgptIn", b)?.addEventListener("click", async () => { try { const r = await post("/api/harness-login", {id: "codex"}); toast(r.message || "Finish signing in in the Browser panel.", 6000); setTimeout(() => { if ($("#pvBase", b)) providerPage(b, close); }, 6000); } catch (err) { toast(err.message, 6000); } });
  for (const l of logins.filter(x => x.kind === "env_key" && x.found)) $("#lgEnv-" + l.env, b)?.addEventListener("click", () => {
    st.env = l.env; st.base = l.base_url || st.base; st.wire = l.wire || "auto"; $("#pvBase", b).value = st.base;
    st.seen = l.provider || ""; if (l.deployment) { st.dep = l.deployment; $("#pvDep", b).value = st.dep; } if (l.api_version) { st.version = l.api_version; $("#pvVer", b).value = st.version; } syncKind();
    $("#pvKeyRow", b).innerHTML = `<input id="pvMask" value="${esc(l.env)}: ${esc(l.key_hint || "••••")}" readonly aria-label="Key from your environment"><span class="pvnote">from your environment</span>`;
    st.ok = false; st.models = null; $("#pvModels", b).hidden = true; $("#pvTest", b).click();
  });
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
// A model as the list shows it: the endpoint's own display name when it gives one that is not an id, else the pretty
// name made from the id. Never the raw provider-prefixed id (U-S4).
// QA report: two models with the same name looked the same in this list; a shared name also shows each one's id
const pvTwin = (m, all) => (all || []).filter(x => pvModelName(x).toLowerCase() === pvModelName(m).toLowerCase()).length > 1;
const pvModelName = m => m.name && m.name !== m.id && !/^[\w.-]+\/[\w.:-]+$/.test(m.name) ? m.name : modelName(m.id);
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
  window.notifyEvent = function (kind, title) {
    const n = nset(); if (!n[kind]) return;
    if (!document.hidden && document.hasFocus()) return;
    const text = kind === "wait" ? "Needs your answer" : "Finished";
    post("/api/notify", {title: title || "meshpool", body: text}).catch(() => {});
    if (n.sound) { try { const a = new (window.AudioContext || window.webkitAudioContext)(), o = a.createOscillator(), g = a.createGain(); o.connect(g); g.connect(a.destination); o.frequency.value = 660; g.gain.setValueAtTime(.08, a.currentTime); g.gain.exponentialRampToValueAtTime(.0001, a.currentTime + .35); o.start(); o.stop(a.currentTime + .36); } catch (e) { /* no audio */ } }
  };

  // Slide library: the user's own templates, icons and chart styles, used for every deck. Adding runs in the
  // background; this page shows its progress while it is open.
  const libraryPage = async (b, close) => {
    const res = (cls, t) => { const el = $("#libRes", b); if (el) { el.className = "res " + cls; el.textContent = t; } };
    let v; try { v = await api("/api/slide-library"); } catch (e) { b.innerHTML = `${close}<h3>Slide library</h3><p class="lead">${esc(e.message)}</p>`; $(".mclose", b)?.addEventListener("click", closeSettings); return; }
    const many = (n, one, more) => `${n} ${n === 1 ? one : more}`;
    b.innerHTML = `${close}<h3>Slide library</h3><p class="lead">meshpool comes with a slide library. Add your own templates, icons and chart styles on top. When meshpool builds slides, a layout from either library that fits a slide is drawn in the deck's colours and fonts, with the deck's own words and numbers. The files stay on this computer.</p>
      <div class="card" style="max-width:560px;margin-bottom:12px" id="libBuilt" hidden></div>
      <div class="card" style="max-width:560px;margin-bottom:12px" id="libOnline" hidden></div>
      <div class="card" style="max-width:560px" id="libCard"></div>
      <div class="card" style="max-width:560px;margin-top:12px"><div class="chd"><span class="ci">${ICON.plus}</span><h3>Add files</h3></div>
        <p class="muted">Your PowerPoint templates (.pptx or .potx), a .zip of them, or icons and chart styles (.svg, .png). Only files that are not in the library yet are added. A large set takes a few minutes, and you can keep working.</p>
        <div class="dropzone" id="libDrop" tabindex="0" role="button" aria-label="Choose files to add to the slide library">Drop files here, or choose them<input type="file" id="libFiles" accept=".pptx,.potx,.zip,.svg,.png,.emf,.json" multiple hidden></div>
        <div class="row" style="margin-top:8px"><button class="btn primary" id="libChoose">Choose files</button>${v.picker ? `<button class="btn" id="libPick">Choose a folder</button>` : ""}</div>
        <details class="libadv" style="margin-top:8px"><summary>Advanced</summary>
          <label class="field"><span>Or type the path of a folder or a .zip</span><input id="libPath" autocomplete="off" spellcheck="false" placeholder="For example: ~/Documents/Templates"></label>
          <div class="row"><button class="btn" id="libAddGo">Add</button></div></details>
        <div id="libJob" style="margin-top:8px"></div></div>
      <div class="card" style="max-width:560px;margin-top:12px" id="libDel" hidden><div class="chd"><span class="ci">${ICON.trash}</span><h3>Remove what you added</h3></div><p class="muted">Deletes the templates you added from this computer. The built-in library stays. The files you added it from stay where they are.</p><div class="row"><button class="btn danger" id="libRemove">Remove what I added</button></div></div>
      <div class="res" id="libRes"></div>`;
    $(".mclose", b)?.addEventListener("click", closeSettings);
    let timer = 0;
    const paint = v => {
      const L = v.library || {}, J = v.job || {};
      const card = $("#libCard", b); if (!card) return false;
      const BI = L.builtin, bc = $("#libBuilt", b);
      bc.hidden = !BI;
      if (BI) bc.innerHTML = `<div class="chd"><span class="ci">${ICON.fdeck}</span><h3>Built in</h3></div><ul class="spl"><li><span class="cn">Slides</span><span class="cs">${BI.slides}</span></li><li><span class="cn">Templates</span><span class="cs">${BI.templates}</span></li><li><span class="cn">Icons</span><span class="cs">${BI.icons}</span></li><li><span class="cn">Chart styles</span><span class="cs">${BI.charts}</span></li></ul><p class="muted" style="margin-top:8px">Comes with meshpool and is always on. It can't be changed or removed. Material by think-cell, included with their permission.</p>`;
      const O = v.online || {}, oc = $("#libOnline", b);
      oc.hidden = !O.on;
      if (O.on) {
        const when = O.checked ? new Date(O.checked * 1000).toLocaleString() : "";
        oc.innerHTML = `<div class="chd"><span class="ci">${ICON.fdeck}</span><h3>Online library</h3></div>` + (O.installed
          ? `<ul class="spl"><li><span class="cn">Slides</span><span class="cs">${O.slides}</span></li></ul>`
          : `<p class="muted">${O.running ? "Fetching now." : "Not fetched yet. It is fetched in the background the first time a deck needs it."}</p>`)
          + `<p class="muted" style="margin-top:8px">Layouts fetched from ${esc(O.repo || "its repository")} into this computer's data folder, never part of the installer. Checked for a newer version once a day.${when ? ` Last checked ${esc(when)}.` : ""}</p>`
          + (O.error ? `<p class="muted" style="color:var(--del)">The last check failed: ${esc(O.error)}</p>` : "")
          + `<div class="row"><button class="btn" id="libOnlineGo"${O.running ? " disabled" : ""}>Check now</button></div>`;
        $("#libOnlineGo", b)?.addEventListener("click", () => post("/api/slide-library", {action: "check_online"}).then(paint).catch(e => res("bad", e.message)));
      }
      card.innerHTML = `<div class="chd"><span class="ci">${ICON.fdeck}</span><h3>${L.exists ? (BI ? "Added by you" : "In your library") : (BI ? "Added by you: nothing yet" : "No library yet")}</h3></div>` + (L.exists
        ? `<ul class="spl"><li><span class="cn">Slides</span><span class="cs">${L.slides}</span></li><li><span class="cn">Templates</span><span class="cs">${L.templates}</span></li><li><span class="cn">Icons</span><span class="cs">${L.icons}</span></li><li><span class="cn">Chart styles</span><span class="cs">${L.charts}</span></li></ul><p class="muted" style="word-break:break-all;margin-top:8px">${esc(L.path)}</p>`
        : `<p class="muted">${BI ? "Add your own templates below. They are used together with the built-in ones." : "Add a folder below to start one."}</p>`) + (L.env ? `<p class="muted">The library is the folder MESHPOOL_KB names.</p>` : "");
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
      } catch (e) { res("bad", e.message); }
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
    const done = () => $(".mclose", b)?.addEventListener("click", closeSettings);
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
          await post("/api/profile", {name: $("#pfName").value, address: $("#pfAddr").value, language: $("#pfLang").value});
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
      let mode = normMode(get0("MH_AGENT_PERMISSIONS")); if (over(mode)) mode = pol.max_mode;
      const bu = (feat.features.find(f => f.id === "browser") || {}).browser_use;
      const row = f => toggleRow(f.id, f.name, f.desc, f.on && f.available, (f.locked ? lockNote : "") + (f.id === "memory" ? `<button class="linkbtn" data-go="personal" style="padding:0;text-align:left">${T('settings.manage_memory')}</button>` : f.reason ? `<small class="why" style="color:var(--del)">Not available here: ${esc(f.reason)}</small>` : f.note ? `<small class="why">${esc(f.note)}</small>` : ""), !f.available || !!f.locked);
      b.innerHTML = `${close}<h3>${T('settings.capabilities')}</h3><p class="lead">What meshpool can do for you. Changes apply to new chats; chats already open keep what they started with.</p>
        <ul class="rows2" id="capL">${feat.features.filter(f => !f.advanced).map(row).join("")}</ul>
        <h3 style="font-size:16px;margin:20px 0 4px">${T('settings.always_available')}</h3><p class="lead">Making Word documents, slides, spreadsheets and PDFs, reading your files, and running scripts are part of meshpool. meshpool asks first, unless you change that here.</p>
        <label class="field"><span>${T('settings.editing_files_and_running_commands')}</span><select id="capMode" ${pol.max_mode === "ask" ? "disabled" : ""}>${Object.entries(MODES).map(([k, [lb, d]]) => `<option value="${k}" ${k === mode ? "selected" : ""} ${over(k) ? "disabled" : ""}>${lb}: ${d.toLowerCase()}</option>`).join("")}</select><small>The starting point for new chats. You can change it for one chat from the settings button next to the message box.</small>${pol.max_mode ? lockNote : ""}</label>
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
      $("#capMode").onchange = async () => { try { await post("/api/settings", {values: {MH_AGENT_PERMISSIONS: $("#capMode").value}}); S.draft.mode = ""; renderBar(); res("capRes", "ok", T('settings.saved_new_chats_start_this')); } catch (e) { res("capRes", "bad", e.message); } };
      if (bu) {
        const showBu = () => { const m = bu.modes.find(x => x.id === $("#capBrowser").value) || {}; $("#capBrowserD").textContent = `${m.desc || ""} (${m.detail || ""})`; $("#capCdpW").hidden = m.id !== "attach"; };
        $("#capBrowser").onchange = $("#capCdp").onchange = $("#capShow").onchange = async () => { showBu(); try { await post("/api/browser-use", {mode: $("#capBrowser").value, cdp_url: $("#capCdp").value, show_window: $("#capShow").value === "1"}); res("capRes", "ok", "Saved. New chats use it."); } catch (e) { res("capRes", "bad", e.message); } };
        showBu();
      }
      $$("[data-go]", b).forEach(x => x.onclick = () => renderSection(x.dataset.go));
    } else if (sec === "billing") {
      const sp = await api("/api/spend").catch(() => ({billing_url: ACCOUNT_URL}));
      const key = (S.settings?.fields || []).find(f => f.key === "MESHPOOL_API_KEY") || {};
      b.innerHTML = `${close}<h3>${T('settings.plan_and_billing')}</h3><p class="lead">Plans, payment methods, invoices and keys are managed on your meshpool account. meshpool does not handle payments in the app.</p>
        <div class="card" style="max-width:480px"><div class="chd"><span class="ci">${ICON.globe}</span><h3>${isMeshHost(baseHost()) && (S.settings?.provider || "meshpool") !== "chatgpt" ? "meshpool account" : T('settings.billed_by_provider')}</h3></div>
          <p class="muted" id="bWhat">${esc(billingText(key))}</p>
          ${key.set && (S.settings?.provider || "meshpool") === "meshpool" && isMeshHost(baseHost()) ? `<p id="bCredit" class="${creditLeft(sp.key).empty ? "bad" : ""}" style="font-size:var(--fs-l);font-weight:600;margin:4px 0 12px">${esc(creditLeft(sp.key).line)}</p>` : ""}
          <div class="row">${isMeshHost(baseHost()) && (S.settings?.provider || "meshpool") === "meshpool" ? `<button class="btn primary" id="bOpen">${T('settings.open_my_account')}</button>` : ""}<button class="btn" id="bUsage">${T('settings.see_usage')}</button></div></div>
        <div class="card" style="max-width:480px;margin-top:12px" id="bCapCard"><div class="chd"><span class="ci">${ICON.bolt}</span><h3>Spending limit per task</h3></div>
          <p class="muted">Each message you send is one task. meshpool stops it at this amount (US dollars), and does not send a call that could take it past the limit. Checks you run with /grade and helpers a task starts share its money. Type 0 only if you want no limit.</p>
          <label class="field"><span>Stop each task at (USD)</span><input id="bCap" type="number" min="0" step="0.5" inputmode="decimal" value="${esc(String(spendCap()))}"></label>
          <div class="pvact"><button class="btn primary" id="bCapSave">Save</button><span class="pvres" id="bCapRes" role="status"></span></div></div>`;
      if ($("#bOpen")) $("#bOpen").onclick = () => openExternal(sp.billing_url || ACCOUNT_URL);
      $("#bUsage").onclick = () => renderSection("usage");
      $("#bCapSave").onclick = async () => {
        const raw = $("#bCap").value.trim(), n = Number(raw), res = $("#bCapRes");
        if (raw === "" || !Number.isFinite(n) || n < 0) { res.className = "pvres bad"; res.textContent = "Type an amount in dollars, like 5. Type 0 for no limit."; return; }
        try { await post("/api/settings", {values: {MH_BUDGET_USD: String(n)}}); await loadSettings(); res.className = "pvres ok"; res.textContent = n > 0 ? `Saved. Each task stops at ${fmtCost(n)}.` : "Saved. There is no spending limit."; }
        catch (e) { res.className = "pvres bad"; res.textContent = e.message; }
      };
    } else if (sec === "data") {
      const d = await api("/api/data");
      b.innerHTML = `${close}<h3>${T('settings.your_data')}</h3><p class="lead">Chats, memory, projects and settings are stored on this computer.</p>
        <div class="card" style="max-width:560px"><div class="chd"><span class="ci">${ICON.globe}</span><h3>${T('settings.where_your_messages_go')}</h3></div>
          <p class="muted">Your files and chats stay on this computer. When you send a message, the message and the parts of files meshpool reads for it go to meshpool.ai, which passes them to the company that makes the model you chose.</p>
          ${d.model_line ? `<p><b>${esc(d.model_line)}</b></p>` : ""}
          ${d.web_search_on ? `<p class="muted">Web search sends your search words to a search service. Turn the internet off under Capabilities to stop that.</p>` : ""}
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
        <div class="card" style="max-width:560px;margin-top:12px"><div class="chd"><span class="ci">${ICON.upload}</span><h3>${T('settings.export')}</h3></div><p class="muted">A zip with your chats, memory and project settings. Project files you added are not included.</p><div class="row"><button class="btn" id="dExport">${T('settings.export_my_data')}</button></div></div>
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
        try { const r = await post("/api/data", {action: "export"}); const a = Object.assign(document.createElement("a"), {href: "data:application/zip;base64," + r.data, download: r.name}); document.body.appendChild(a); a.click(); a.remove(); res("dRes", "ok", "Exported. Check your downloads."); }
        catch (e) { res("dRes", "bad", e.message); }
      };
      $("#dClear").onclick = async () => {
        if (!await ask({title: "Delete all chats?", text: `All ${d.total ?? d.chats} chats and code sessions are removed from this computer. This can’t be undone. Memory, projects and settings stay.`, ok: "Delete all chats", cancel: "Keep them", danger: true})) return;
        try { const r = await post("/api/data", {action: "clear_chats"}); await loadThreads(); newThread(); res("dRes", "ok", `${r.deleted} chat${r.deleted === 1 ? "" : "s"} deleted.`); } catch (e) { res("dRes", "bad", e.message); }
      };
    } else if (sec === "usage") {
      await base(sec);
      try {
        const [sp] = await Promise.all([api("/api/spend")]);
        const k = sp.key, days = sp.days || [];
        const pct = k.available && k.budget ? Math.min(100, Math.round(100 * k.spent / k.budget)) : null;
        const money = fmtCost;
        // N3: each day's cost from the price table, and what the key itself was charged that day where the gateway
        // said (it counts the key's use on every device). U6: what the same calls cost less than at list prices.
        const dayLine = d => [`${fmt(d.in + d.out)} tokens`, `${d.calls} call${d.calls === 1 ? "" : "s"}`,
          d.calls > (d.unpriced_calls || 0) ? money(d.cost) + (d.unpriced_calls ? ` + ${d.unpriced_calls} unpriced` : "") : "",
          d.key_cost != null ? `${money(d.key_cost)} on the key (gateway running total, not this call)` : ""].filter(Boolean).join(" · ");
        const saved = days.reduce((a, d) => a + (Number(d.saved) || 0), 0), listed = days.reduce((a, d) => a + (Number(d.list_calls) || 0), 0);
        const cl = creditLeft(k);
        const card = `<div class="card" style="max-width:560px;margin:0 0 16px"><div class="chd"><span class="ci">${ICON.bolt}</span><h3>Spent on your meshpool key</h3></div>
          <p id="spCredit" class="${cl.empty ? "bad" : ""}" style="font-size:var(--fs-l);font-weight:600;margin:0 0 8px">${esc(cl.line)}${cl.unknown ? ` <button class="btn" id="spOpen" type="button">Open my account</button>` : ""}</p>
          ${k.available ? `<p style="font-size:var(--fs-xl);font-weight:600;margin:0 0 4px">${money(k.spent)}${k.budget ? ` <span class="muted" style="font-size:var(--fs-s);font-weight:400">of ${money(k.budget)}</span>` : ""}</p>${pct !== null ? `<div class="spbar ${pct >= 90 ? "bad" : pct >= 70 ? "warn" : ""}" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100" aria-label="Budget used"><i style="width:${pct}%"></i></div>` : `<p class="muted">No spending limit is set on this key.</p>`}`
            : ""}
          ${days.length ? `<div class="spsub" style="margin-top:12px">By day, on this computer</div><ul class="spl">${days.slice(0, 7).map(d => `<li><span class="cn">${esc(d.day)}</span><span class="cs">${esc(dayLine(d))}</span></li>`).join("")}</ul>` : ""}
          ${listed > 0 && Math.abs(saved) > 1e-9 ? `<p class="${saved < 0 ? "bad" : "muted"}" id="spSaved">${saved < 0 ? `These calls cost ${money(-saved)} more than the labs' list prices` : `Saved ${money(saved)} vs provider list prices`} in the last ${days.length === 1 ? "day" : days.length + " days"}, on calls whose list price is known (USD, the lab's list price; DeepSeek's off-peak list).</p>` : ""}</div>`;
        const h3 = $("h3", b); if (h3) h3.insertAdjacentHTML("afterend", ""); b.querySelector(".lead")?.insertAdjacentHTML("afterend", card); $("#spOpen", b)?.addEventListener("click", () => openExternal(sp.billing_url || ACCOUNT_URL));
      } catch (e) { /* the page below still works */ }
    } else {
      return base(sec);
    }
    done();
    b.scrollTop = 0;
  };
})();
