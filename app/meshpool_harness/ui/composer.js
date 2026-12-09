/* The composer's controls and the home screens: the plus menu, the project, environment and repository selectors, the
   model and permission buttons under the box, and the Chat and Code home views. Loaded before app.js; every function
   runs on a click or a render, never at load. */
"use strict";

// The three things a chat may do without asking. The keys are what the server stores; the words are for people.
const MODE_NAME = {ask: "Asks before changes", edits: "Edits files freely", auto: "Works on its own"};
// U5: one line on what each level lets the agent do without asking (MODES in app.js has the full sentences)
const MODE_TIP = {ask: "Asks before changes: checks with you before it deletes, installs or leaves the folder", edits: "Edits files freely: changes files here without asking; other risky steps still ask", auto: "Works on its own: keeps going until done. Asks before a delete it can't undo or if a rule says to."};

/* ---------- product profile: MH_PROFILE=teams (server product.py, /api/settings "profile"). The developer profile
   changes nothing here. Teams: no Code tab, no agent picker (Auto), Fast or Best, plain permission words. ---------- */
const prof = () => S.settings?.profile || {name: "developer"};
const teamsModels = () => prof().models || null;
function applyProfile() {
  const p = prof();
  $("#app")?.classList.toggle("profile-teams", p.name === "teams");
  if (p.hide_code_mode) {
    const b = $("#modeCode"); if (b) b.style.display = "none";
    if (S.mode === "code") { S.mode = "chat"; store("appmode", "chat"); syncMode(); }
  }
  if (p.plain_permission_labels) {
    for (const k of ["ask", "edits", "auto"]) {
      const name = T("composer.teams_mode_" + k), tip = T("composer.teams_mode_" + k + "_tip");
      MODE_NAME[k] = name; MODE_TIP[k] = `${name}: ${tip}`;
      if (typeof MODES === "object" && MODES[k]) MODES[k] = [name, tip];
    }
  }
  if (p.hide_agent_picker && !S.cur && S.draft) S.draft.harness = "meshpool-auto";
}
// the Code tab stays shut in a profile without it, whatever asks for it (a shortcut, an old saved mode)
if (typeof setAppMode3 === "function") { const _sam3 = setAppMode3; setAppMode3 = function (m) { return _sam3(m === "code" && prof().hide_code_mode ? "chat" : m); }; }
// Fast and Best: the model each names (empty: the default model; one the endpoint does not serve: the default model)
function teamsModelId(tier) {
  const M = S.models || {}, want = (teamsModels() || {})[tier] || "";
  if (want && (!(M.models || []).length || M.models.some(m => m.id === want))) return want;
  return M.default || want;
}
function teamsTier(c = cfg()) {
  const mid = c.model || (S.models || {}).default || "", st = store("teams_tier");
  if (st && teamsModelId(st) === mid) return st;
  return ["best", "fast"].find(t => teamsModelId(t) === mid) || "";
}
async function pickTier(t) {
  store("teams_tier", t);
  await pickModel(teamsModelId(t));
  if (!effortAuto(cfg())) await setEffort("auto");
  renderBar();
}

/* ---------- a searchable list in a popover: project, environment and repository selectors ---------- */
// groups: [{label, items: [{id, label, desc, icon, check, note, fn}]}], footer: same item shape. Arrow keys, Enter, Esc.
function listPop({anchor, groups, footer = [], placeholder = T('composer.search'), search = true, width = 300, tools = "", empty = T('composer.nothing_matches'), note = ""}) {
  closeCtx();
  const p = openPop(anchor, `<div class="lp">${search ? `<div class="lp-s">${ICON.search}<input class="lp-q" placeholder="${esc(placeholder)}" aria-label="${esc(placeholder)}" autocomplete="off" spellcheck="false">${tools}</div>` : ""}<div class="lp-l" role="listbox"></div>${note ? `<div class="lp-n">${note}</div>` : ""}<div class="lp-f"></div></div>`, {width});
  p.classList.add("listpop");
  let act = 0, flat = [];
  const row = (it, i) => `<button class="lp-i ${i === act ? "act" : ""}" role="option" data-i="${i}" ${it.disabled ? "disabled" : ""}>${it.icon ? `<span class="lp-ic">${it.icon}</span>` : ""}<span class="lp-t">${esc(it.label)}${it.desc ? `<small>${esc(it.desc)}</small>` : ""}</span>${it.note ? `<span class="mnote">${esc(it.note)}</span>` : ""}${it.check ? `<span class="lp-ck">${ICON.check}</span>` : ""}</button>`;
  const draw = () => {
    const q = ($(".lp-q", p)?.value || "").trim().toLowerCase();
    flat = [];
    const gs = (typeof groups === "function" ? groups(q) : groups).map(g => ({...g, items: g.items.filter(it => !q || (it.label + " " + (it.desc || "")).toLowerCase().includes(q))})).filter(g => g.items.length);
    $(".lp-l", p).innerHTML = gs.map(g => `<div class="grp">${esc(g.label)}</div>` + g.items.map(it => row(it, flat.push(it) - 1)).join("")).join("") || `<div class="pe">${esc(empty)}</div>`;
    const f = footer.filter(it => !q || it.always); $(".lp-f", p).innerHTML = f.map(it => { const i = flat.push(it) - 1; return row(it, i); }).join("");
    p._place?.();
  };
  const pick = i => { const it = flat[i]; if (!it || it.disabled) return; if (!it.keep) closePop(); it.fn?.(); };
  p.addEventListener("click", e => { const b = e.target.closest(".lp-i"); if (b) pick(+b.dataset.i); });
  const mark = (n, quiet) => { const rows = $$(".lp-i", p); if (!rows.length) return; act = (n + rows.length) % rows.length; rows.forEach((r, i) => r.classList.toggle("act", i === act)); if (!quiet) rows[act].scrollIntoView({block: "nearest"}); };
  // the pointer moves the one highlight the arrow keys move: a hovered row and a keyboard row are never shaded together
  p.addEventListener("mousemove", e => { const b = e.target.closest(".lp-i"); if (!b || b.disabled) return; const i = $$(".lp-i", p).indexOf(b); if (i >= 0 && i !== act) mark(i, true); });
  p.addEventListener("keydown", e => {
    if (e.key === "ArrowDown") { e.preventDefault(); mark(act + 1); } else if (e.key === "ArrowUp") { e.preventDefault(); mark(act - 1); }
    else if (e.key === "Enter") { e.preventDefault(); pick(act); }
    else if (e.key === "Escape") { e.stopPropagation(); closePop(); anchor.focus?.({preventScroll: true}); }
  });
  $(".lp-q", p)?.addEventListener("input", () => { act = 0; draw(); });
  draw(); $(".lp-q", p)?.focus();
  p.redraw = draw;
  return p;
}

/* ---------- the plus menu ---------- */
async function loadCaps() { try { S.caps = (await api("/api/capabilities")).features; } catch (e) { S.caps = S.caps || []; } if (!S.cur) S.draft.plan = !!capOn("plan_first"); }   // Settings, Plan first: the next new chat starts with a plan
async function loadConnectors() { try { S.connCache = (await api("/api/connectors")).connectors; } catch (e) { S.connCache = S.connCache || []; } }
const capOn = id => (S.caps || []).find(f => f.id === id)?.on;
const noNetNow = () => !!(S.cur ? S.cur.view?.no_internet : S.draft.noNet);
async function toggleNoNet() {
  const on = !noNetNow();
  if (S.cur) { try { const v = await post(`/api/agent/${S.cur.id}/internet`, {off: on, since: 1e9}); S.cur.view.no_internet = on; S.cur.view.internet_off = v?.internet_off ?? on; } catch (e) { return toast(e.message); } }
  else S.draft.noNet = on;
  renderBar(); renderTop(); renderHero?.();
  toast(on ? "No internet for this chat." : "The internet is on for this chat.");
}
function plusMenu(anchor) {
  const c = cfg(), h = harness(c.harness);
  const skills = (S.skills || []).filter(s => s.enabled).slice(0, 14).map(s => ({label: "$" + s.name, desc: clip(s.description || "", 60), fn: () => { const inp = $("#input"); inp.value = `$${s.name} ` + inp.value; inp.focus(); inp.dispatchEvent(new Event("input")); }}));
  const conns = (S.connCache || []).filter(x => x.connected && x.enabled).map(x => ({label: x.name, checked: true, fn: () => goPage("plugins")}));
  ctxMenu({type: "click", currentTarget: anchor}, [
    {label: T('composer.upload_or_add_files'), icon: ICON.clip, kbd: `${MOD}U`, fn: () => $("#fileIn").click()},
    {label: T('composer.plan_first'), icon: ICON.list, checked: !!c.plan, desc: T('composer.write_a_plan_and_wait'), fn: () => setPlan(!cfg().plan)},
    {label: "Style", icon: ICON.pencil, note: styleOf(styleId()).name, sub: styleMenuItems()},
    {label: "Memory", icon: ICON.brain, note: capOn("memory") ? "On" : "Off", sub: [
      {label: "Use memory in new chats", checked: capOn("memory") ? true : undefined, fn: async () => { try { await post("/api/capabilities", {id: "memory", on: !capOn("memory")}); await loadCaps(); toast(capOn("memory") ? T('composer.memory_is_on_for_new') : T('composer.memory_is_off_for_new')); } catch (e) { toast(e.message); } }},
      {label: "What meshpool remembers", icon: ICON.eye, desc: "What it knows and will use in this chat", fn: () => xray010(anchor)}]},
    {label: "Privacy", icon: ICON.lock, note: S.draft.incognito && !S.cur ? "Incognito" : noNetNow() ? "No internet" : "", sub: [
      ...(!S.cur ? [{label: "Incognito", kbd: `${MOD}⇧N`, checked: S.draft.incognito ? true : undefined, desc: "meshpool will not remember anything from this chat", fn: () => setIncognito010(!S.draft.incognito)}] : []),
      {label: "No internet for this chat", checked: noNetNow() ? true : undefined, desc: "No web search, web pages or online apps", fn: toggleNoNet}]},
    {sep: true},
    {label: "Skills", icon: ICON.skill, sub: skills.length ? skills : [{label: T('composer.no_skills_yet'), fn: () => openSettings("skills")}]},
    {label: "Plugins", icon: ICON.plug, sub: [...conns, ...(conns.length ? [{sep: true}] : []), {label: T('composer.manage_plugins'), icon: ICON.gear, fn: () => goPage("plugins")}]},
    ...(typeof wtMenuItem === "function" ? wtMenuItem() : []),
    ...(!S.cur && S.view !== "project" ? [{sep: true}, ...(S.view === "chat" && S.mode !== "code" ? [{label: "Put in a project", icon: ICON.stack, note: (S.pj.find(p => p.id === S.draft.pid) || {}).name || "", fn: () => projectSelector(anchor)}] : []), {label: S.draft.project ? T('composer.change_folder') : T('composer.work_in_a_folder'), icon: ICON.folder, desc: S.draft.project ? projName(S.draft.project) : "", fn: chooseDraftFolder}, ...(S.draft.project ? [{label: T('composer.dont_use_a_folder'), icon: ICON.x, fn: () => { S.draft.project = ""; renderTop(); renderBar(); renderHero(); }}] : [])] : []),
  ], {cls: "plusmenu", up: true});
}

/* ---------- writing styles: how Meshpool words its replies; per chat, new chats start with the default ---------- */
async function loadStyles() { try { S.styles = await api("/api/styles"); } catch (e) { S.styles = S.styles || {styles: [], default: "normal"}; } }
const styleOf = id => (S.styles?.styles || []).find(x => x.id === id) || {id: "normal", name: "Normal"};
const styleId = () => cfg().style || S.styles?.default || "normal";
async function setStyle(id) {
  if (S.cur) { try { await post(`/api/agent/${S.cur.id}/style`, {style: id, since: 1e9}); S.cur.view.style = id; } catch (e) { return toast(e.message); } }
  else S.draft.style = id;
  renderBar();
}
function styleMenuItems() {
  const cur = styleId();
  return [...(S.styles?.styles || [{id: "normal", name: "Normal"}]).map(x => ({label: x.name, desc: x.desc || clip(x.instruction || "", 60), checked: x.id === cur ? true : undefined, fn: () => setStyle(x.id)})),
    {sep: true}, {label: T('composer.manage_styles'), icon: ICON.gear, fn: () => openSettings("styles")}];
}
function styleMenu(anchor) {
  ctxMenu({type: "click", currentTarget: anchor}, [{head: S.cur ? T('composer.style_this_chat') : T('composer.style_new_chats')}, ...styleMenuItems()], {cls: "stylemenu", up: true});
}

/* ---------- harness: Auto (recommended) or one of the available agents ---------- */
// The default for new chats is kept on this computer; a chat keeps the harness it started with.
const modeHarness = () => (prof().hide_agent_picker ? "" : store("harness_default")) || "meshpool-auto";
const harnessChoices = () => S.harnesses.filter(h => !h.error && !h.hidden && h.available !== false && h.id !== "meshpool-auto");
function harnessShort() { const c = cfg().harness; return c === "meshpool-auto" || !c ? "Auto" : (c.startsWith("meshpool") ? "meshpool" : harness(c).name); }
function pickHarness(id) {
  if (S.cur) { if (id === S.cur.view.harness?.id || (id === "meshpool-auto" && S.cur.auto)) return; toast("An agent can’t change mid-chat, so this started a new chat with " + (id === "meshpool-auto" ? "Auto" : harness(id).name) + "."); newThread(); }
  S.draft.harness = id; renderBar(); renderHero();
}
function harnessMenuItems() {
  const c = cfg().harness, auto = !S.cur ? c === "meshpool-auto" : !!S.cur.auto;
  return [{label: "Auto (recommended)", desc: "meshpool picks the agent that suits each request", checked: auto ? true : undefined, fn: () => pickHarness("meshpool-auto")},
    ...harnessChoices().map(h => ({label: h.name, desc: h.ready === false ? T('composer.needs_setup') : (h.tagline || h.description || ""), checked: !auto && h.id === c ? true : undefined, fn: () => {
      if (h.ready === false) return openSettings(h.login ? "harnesses" : "general");
      pickHarness(h.id); }}))];
}

/* ---------- permission mode and model ---------- */
function permMenu(anchor) {
  const c = cfg();
  ctxMenu({type: "click", currentTarget: anchor}, [
    {head: T('composer.how_much_meshpool_does_without')},
    ...Object.entries(MODES).map(([k, [lb, d]]) => ({label: lb, desc: d, checked: k === c.mode ? true : undefined, fn: () => setMode(k)})),
  ], {cls: "permmenu", up: true});
}
function modelsForMenu() {
  const M = S.models || {models: [], favorites: [], default: ""}, c = cfg(), seen = new Set(), names = new Set(), out = [];
  // One row per name: "deepseek-v4.1-flash" and "deepseek/deepseek-v4.1-flash" both read "DeepSeek V4.1 Flash" (UI audit, Dec 2026)
  const add = id => { if (!id || seen.has(id) || names.has(modelName(id))) return; const m = M.models.find(x => x.id === id) || (id === c.model ? {id} : null); if (m) { seen.add(id); names.add(modelName(id)); out.push(m); } };
  add(c.model); add(M.default); (M.favorites || []).forEach(add); M.models.forEach(m => out.length < 4 && add(m.id));
  return out.slice(0, 4);
}
const EFFORT_NAME = {auto: "Auto", low: "Low", medium: "Medium", high: "High"};
function effortMenuItems(c) {
  if (S.cur && c.effort == null) return [{head: "Effort"}, {label: "Set by this agent", desc: "This agent chooses its own effort.", checked: true, fn: () => {}}];
  const cur = c.effort || "auto";
  const rows = [["auto", "Quick questions get a short answer in fewer steps. Everything else uses the model's own default."],
    ["low", "Least thinking: fastest and cheapest. For simple, clear asks."], ["medium", "More thinking before it acts."],
    ["high", "The most thinking the model offers. Slower and uses more tokens. Models without effort levels ignore it."]];
  return [{head: "Effort"}, ...rows.map(([id, desc]) => ({label: EFFORT_NAME[id], desc, checked: id === cur ? true : undefined, fn: () => setEffort(id)}))];
}
/* Auto: the default model, effort sized to each request and, for a new chat, the agent that suits it. One idea at the
   top for a first-time user; a model of their own is one list below it (CXO U-M1). */
const effortAuto = c => (S.cur && c.effort == null) || (c.effort || "auto") === "auto";
function modelIsAuto(c = cfg()) {
  const M = S.models || {};
  return !!M.default && (c.model || M.default) === M.default && effortAuto(c) && (S.cur ? true : (c.harness || "meshpool-auto") === "meshpool-auto");
}
async function pickAuto() {
  const c = cfg(), M = S.models || {};
  if (M.default && c.model !== M.default) await pickModel(M.default);
  if (!effortAuto(cfg())) await setEffort("auto");
  if (!S.cur && cfg().harness !== "meshpool-auto") pickHarness("meshpool-auto");     // an open chat keeps its agent
  renderBar();
}
function modelMenu(anchor) {
  const c = cfg(), M = S.models || {models: [], groups: []}, auto = modelIsAuto(c);
  if (teamsModels()) {                               // teams profile: two choices, no agent and no model list
    const tier = teamsTier(c);
    return ctxMenu({type: "click", currentTarget: anchor}, [
      {head: S.cur ? T('composer.model_this_chat') : T('composer.model_new_chats')},
      ...["fast", "best"].map((t, i) => ({label: T("composer.teams_" + t), desc: T("composer.teams_" + t + "_desc"), checked: tier === t ? true : undefined, key: String(i + 1), fn: () => pickTier(t)})),
    ], {cls: "modelmenu teamsmenu", up: true});
  }
  const rows = modelsForMenu().map((m, i) => ({label: modelName(m.id) + (provOf(m.id) === "chatgpt" ? " · ChatGPT" : ""), desc: provOf(m.id) === "chatgpt" ? T('composer.through_your_chatgpt_signin') : m.good_for || (m.caps || []).join(", ") || (m.id === M.default ? T('composer.your_default_model') : ""), checked: !auto && m.id === c.model ? true : undefined, key: String(i + 1), fn: () => pickModel(m.id)}));
  // The agent and the effort are for the few who want them: both under one T('composer.advanced') entry. Chat mode calls the agent
  // choice T('composer.other_agents') (no "Harness").
  const chatUi = S.cur ? chatMode() : S.mode !== "code";
  const agent = {label: chatUi ? "Other agents" : "Harness", note: S.cur && !S.cur.auto ? harness(c.harness).name.replace(/^meshpool .*/i, "meshpool") : harnessShort(), sub: harnessMenuItems()};
  ctxMenu({type: "click", currentTarget: anchor}, [
    {head: S.cur ? T('composer.model_this_chat') : T('composer.model_new_chats')},
    ...(M.default ? [{label: S.mode !== "code" && !devOn() ? "Automatic" : "Auto (recommended)", desc: "meshpool picks the model for each request", checked: auto ? true : undefined, key: "a", fn: pickAuto}] : []),
    {head: T('composer.choose_a_model')},
    ...(rows.length ? rows : [{label: T('composer.no_models_yet'), desc: T('composer.add_a_key_in_settings'), fn: () => openSettings("general")}]),
    {label: T('composer.all_models'), more: true, fn: () => modelPop(anchor)},
    {sep: true},
    ...(chatUi ? [{label: "Access", note: MODE_NAME[c.mode] || MODE_NAME.ask, sub: [{head: "How much meshpool does without asking"}, ...Object.entries(MODES).map(([k, [lb, d]]) => ({label: lb, desc: d, checked: k === c.mode ? true : undefined, fn: () => setMode(k)}))]}] : []),
    {label: "Advanced", sub: [{label: "Effort", note: EFFORT_NAME[c.effort || ""] || "Auto", sub: effortMenuItems(c)}, ...(devOn() ? [agent] : [])]},
  ], {cls: "modelmenu", up: true});
}

/* ---------- the running total: what this chat and today cost (U-C3) ----------
   From the costs the app already has: the open chat's own usage (view.usage, kept up to date by turn_end) and today's
   calls in the ledger (/api/spend/today). Only priced calls are added; when some calls had no price the total reads
   "at least", and a part with no priced call at all is left out. No "saved vs list" figure: nothing here knows it. */
function spendPart(label, u) {
  if (!u || u.cost == null || !(Number(u.calls) > 0) || Number(u.unpriced_calls || 0) >= Number(u.calls)) return "";
  return `${label} ${Number(u.unpriced_calls) > 0 ? "at least " : ""}${fmtCost(u.cost || 0)}`;
}
function spendLine() {
  const parts = [S.cur ? spendPart("This chat", S.cur.view?.usage) : "", spendPart(S.cur ? "today" : "Today", S.today)].filter(Boolean);
  if (!parts.length) return "";
  const tip = "What meshpool's own model calls cost, where the model's price is known. Settings, Usage has the details.";
  return `<span class="spendt" id="spendTxt" title="${esc(tip)}">${esc(parts.join(" · "))}</span>`;
}
async function loadToday() {
  try { S.today = await api("/api/spend/today"); renderBar(); } catch (e) { /* the line just stays as it was */ }
}

/* ---------- the row under the composer ---------- */
// The home title names the context: the project the next chat goes into, else T('composer.new_chat'). No greeting.
const heroTitle = () => (S.pj || []).find(p => p.id === S.draft?.pid)?.name || T("shell.new_chat");
function renderSel() {
  const c = cfg(), code = S.mode === "code", home = !S.cur && S.view === "chat";
  // the model's own name in every mode, never the word "Model" when a model is known (user report, 0.0.24)
  let mid = c.model || (S.models || {}).default || "";
  if (mid) store("lastModel", mid); else mid = store("lastModel") || "";   // models not loaded (yet, or the service is down): the last model shown, never the word "Recommended"
  const auto = modelIsAuto(c);                       // Auto chosen: the chip says "Auto"; the model is in the tooltip
  const plainChat = !code && !devOn();             // chat for non-developers: "Recommended", never "Auto" next to model and effort words
  const tier = teamsModels() ? teamsTier(c) : "";
  const label = tier ? T("composer.teams_" + tier) : auto && mid && plainChat ? modelName(mid) + (provOf(mid) === "chatgpt" ? " · ChatGPT" : "") : auto ? (plainChat ? "Recommended" : "Auto") : mid ? modelName(mid) + (provOf(mid) === "chatgpt" ? " · ChatGPT" : "") : "Model";
  const mtip = tier ? T("composer.teams_" + tier + "_desc") : auto && !code && !devOn() ? `${modelName(mid)} (recommended). Click to change the model.` : auto ? `Auto: meshpool uses ${modelName(mid)} and picks the agent that suits each request. Click to change.` : `${label}. Click to change the model or how hard it thinks.`;
  const eff = EFFORT_NAME[c.effort || ""] || "Auto", perm = MODE_NAME[c.mode] || MODE_NAME.ask;   // the muted word is the effort
  const pj = S.pj.find(p => p.id === S.draft.pid);
  const root = S.draft.project, mg = isMgd(root);
  let left = "";
  if (home && !code && pj) left = `<button class="sel" id="projSel" aria-haspopup="listbox" data-tip="${T('composer.the_project_the_next_chat')}" data-tip-pos="above">${pj ? esc(clip(pj.name, 28)) : "Project"}${ICON.chev}</button>`;
  else if (home && code) left = `<button class="sel" id="envSel" aria-haspopup="listbox" data-tip="${T('composer.the_folder_it_works_in')}" data-tip-pos="above">${mg ? ICON.cloud : ICON.monitor}<span>${root ? esc(clip(projName(root), 24)) : "meshpool folder"}</span>${ICON.chev}</button><button class="sel" id="repoSel" aria-haspopup="listbox" data-tip="${T('composer.the_repository_it_works_on')}" data-tip-pos="above">${ICON.pr}<span>${mg ? esc(clip(projName(root), 22)) : "Repo"}</span>${ICON.chev}</button>`;
  else if (!home) left = `<span class="disc">${T('composer.answers_can_be_wrong_check')}</span>`;
  // Work keeps one chip, the model: the access level is in its menu, and its own chip shows only when it is not the
  // default, so a riskier setting is always in sight (polish brief, Phase 3). Code keeps the access chip.
  const showPerm = code || !!teamsModels() || (c.mode || defaultMode()) !== defaultMode() || c.mode === "auto";   // the teams profile keeps its access chip
  const html = `<span class="sl">${left}</span><span class="sr2"><button class="sel mdl" id="mPill" aria-haspopup="menu" aria-label="Model: ${esc(mtip)}" data-tip="${esc(mtip)}" data-tip-pos="above"><span class="lbl">${esc(label)}</span>${tier ? "" : auto && mid && plainChat ? `<em class="rectag">${T("composer.recommended_tag")}</em>` : auto || plainChat ? "" : `<em>${esc(eff)}</em>`}${ICON.chev}</button>${showPerm ? `<button class="sel ${c.mode === "auto" ? "hot" : ""}" id="aPill" aria-haspopup="menu" aria-label="How much meshpool does without asking: ${esc(MODE_TIP[c.mode] || MODE_TIP.ask)}" data-tip="${esc(MODE_TIP[c.mode] || MODE_TIP.ask)}" data-tip-pos="above"><span>${esc(perm)}</span>${ICON.chev}</button>` : ""}</span>`;
  const rn = $("#riskNote");                       // S4: the home folder with Full access says so, with a way back to Ask
  if (rn) {
    const risk = homeFullRisk(); rn.hidden = !risk;
    setHTML(rn, risk ? `${ICON.warn}<span>${esc(HOME_FULL_WARN)}</span><button class="linkbtn" id="riskAsk">${T('composer.ask_me_first_instead')}</button>` : "", true);
    const ra = $("#riskAsk"); if (ra) ra.onclick = () => setMode("ask");
  }
  if (setHTML($("#selrow"), html, true)) {
    $("#mPill").onclick = e => modelMenu(e.currentTarget);
    const ap = $("#aPill"); if (ap) ap.onclick = e => permMenu(e.currentTarget);
    for (const [id, fn] of [["projSel", projectSelector], ["envSel", envSelector], ["repoSel", repoSelector]]) { const b = $("#" + id); if (b) b.onclick = e => fn(e.currentTarget); }
  }
}
function renderBar() {
  const c = cfg();
  $("#app").classList.toggle("planning", !!c.plan);
  const barHTML = `
    <button class="pill icon" id="attBtn" aria-haspopup="menu" data-tip="${T('composer.add_files_turn_on_plan')}" data-kbd="${MOD}U" data-tip-pos="above" aria-label="${T('composer.add_files_turn_on_plan')}">${ICON.plus}</button>
    ${c.plan ? `<button class="pill planchip" id="planChip" data-tip="${T('composer.plan_first_is_on_click')}" aria-label="${T('composer.plan_first_is_on')}">${ICON.list}<span>${T('composer.plan_first')}</span></button>` : ""}
    ${styleId() !== "normal" ? `<button class="pill stylechip" id="styleChip" aria-haspopup="menu" data-tip="Writing style: ${esc(styleOf(styleId()).name)}. Click to change." data-tip-pos="above" aria-label="Writing style: ${esc(styleOf(styleId()).name)}">${ICON.pencil}<span class="lbl">${esc(clip(styleOf(styleId()).name, 24))}</span></button>` : ""}
    ${window.cbar010 ? cbar010() : ""}
    <span class="sp"></span>
    ${c.busy ? `<button class="send stop ${S.stopping ? "stopping" : ""}" id="stopBtn" data-tip="Stop" data-kbd="Esc" aria-label="Stop">${S.stopping ? `<span class="spbody"></span>` : ICON.stop}</button><button class="intr" id="intrBtn" data-tip="${T('composer.stop_what_it_is_doing')}" data-kbd="${MOD}Enter" ${S.stopping || !$("#input")?.value.trim() ? "disabled" : ""}>${T('composer.send_now')}</button>` : ""}
    <button class="send ${c.busy ? "add" : ""}" id="sendBtn" data-tip="${c.busy ? T('composer.add_to_the_task') : "Send"}" data-kbd="Enter" aria-label="${c.busy ? T('composer.add_to_the_task') : "Send"}">${ICON.send}</button>`;
  if (setHTML($("#cbar"), barHTML, true)) {       // rebuilt only when something in it changed; focus and hover survive a run
    $("#attBtn").onclick = e => plusMenu(e.currentTarget);
    const on = (id, fn) => { const b = $("#" + id); if (b) b.onclick = fn; };    // onclick: a kept button is bound once
    on("planChip", () => setPlan(false));
    window.cbar010bind?.();
    on("styleChip", e => styleMenu(e.currentTarget));
    on("sendBtn", () => sendNow(false));
    on("stopBtn", stopNow);
    on("intrBtn", () => { if ($("#input").value.trim() || S.attachments.length) sendNow(true); else { $("#input").focus(); toast(T('composer.type_what_to_do_instead')); } });
  }
  renderSel();
  const goal = S.cur?.view?.goal;
  const touch = matchMedia("(pointer: coarse)").matches;
  const spent = spendLine(), keys = c.busy && !touch ? `Enter adds to the task${store("escstop") === "off" ? "" : " · Esc stops"}` : "";
  const hintHTML = (goal ? `<span class="goalh" title="${esc(goal)}">${T('composer.goal')}<b>${esc(clip(goal, 70))}</b> <button class="linkbtn" id="goalClr">${T('composer.clear')}</button></span>${keys || spent ? " · " : ""}` : "")
    + (keys || spent);           // while a task runs the keys, then the cost again: one short line, never cut off (F16)
  if (setHTML($("#hintTxt"), hintHTML)) { const g = $("#goalClr"); if (g) g.onclick = () => setGoal(""); }
  const inp = $("#input"), pj = S.view === "project" ? S.pj.find(p => p.id === S.pjId) : null;
  const code = S.mode === "code" && !S.cur;
  const ph = c.busy ? T("shell.reply") : S.cur ? T("shell.reply") : pj ? `Start a chat in ${pj.name}` : code ? T('composer.describe_a_task_or_ask') : T('composer.what_would_you_like_to');
  if (inp.placeholder !== ph && !inp.disabled) inp.placeholder = ph;
}

/* ---------- selectors ---------- */
function projectSelector(anchor) {
  const draw = () => {
    const pins = S.pj.filter(p => p.pinned), rest = S.pj.filter(p => !p.pinned).slice(0, 30);
    // the page's heading names the project too: T('composer.no_project') left "Q4work" over a chat with no project (first-hour run)
    const it = p => ({label: p.name, icon: ICON.stack, check: p.id === S.draft.pid, fn: () => { S.draft.pid = p.id; renderBar(); renderTop(); renderHero(); }});
    return [...(S.draft.pid ? [{label: "", items: [{label: "No project", icon: ICON.x, fn: () => { S.draft.pid = ""; renderBar(); renderTop(); renderHero(); }}]}] : []), ...(pins.length ? [{label: "Pinned", items: pins.map(it)}] : []), ...(rest.length ? [{label: pins.length ? "Recent" : "Projects", items: rest.map(it)}] : [])];
  };
  listPop({anchor, groups: draw, placeholder: T('composer.search_projects'), width: 300, empty: T('composer.no_projects_yet'),
    tools: `<button class="iconbtn" id="lpPjAll" data-tip="${T('composer.all_projects')}" aria-label="${T('composer.all_projects')}">${ICON.grid}</button>`,
    footer: [{label: T('composer.new_project'), icon: ICON.plus, always: true, fn: async () => { const pid = await newProjectFlow({stay: true}); if (pid) { S.draft.pid = pid; renderBar(); } }}]});
  $("#lpPjAll")?.addEventListener("click", () => { closePop(); goPage("projects"); });
}
function envSelector(anchor) {
  const local = S.projects.filter(p => !p.managed && p.exists !== false), gh = S.projects.filter(p => p.managed);
  const use = p => () => { S.draft.project = p.path; renderBar(); renderTop(); renderHero(); };
  listPop({anchor, placeholder: T('composer.search_folders'), width: 320,
    groups: () => [
      {label: T('composer.local_folder'), items: [{label: "meshpool folder", icon: ICON.monitor, desc: shortPath(S.settings?.default_project || ""), check: !S.draft.project, fn: () => { S.draft.project = ""; renderBar(); renderTop(); renderHero(); }}, {label: T('composer.choose_a_folder_2'), icon: ICON.folderopen, desc: T('composer.a_folder_on_this_computer'), fn: chooseDraftFolder}, ...local.filter(p => p.path !== S.settings?.default_project).slice(0, 8).map(p => ({label: p.name, icon: ICON.monitor, desc: shortPath(p.path), check: p.path === S.draft.project, fn: use(p)}))]},
      {label: T('composer.github_workspace'), items: [{label: T('composer.work_on_a_github_repository'), icon: ICON.pr, desc: "meshpool keeps its own copy", fn: () => openGithubPicker({title: T('composer.work_on_a_github_repository_2'), cta: T('composer.use_repository'), onReady: r => { S.draft.project = r.path; renderBar(); renderTop(); renderHero(); toast(`${r.name} on ${r.branch} is ready`); }})}, ...gh.map(p => ({label: p.name, icon: ICON.cloud, check: p.path === S.draft.project, fn: use(p)}))]},
    ],
    footer: [{label: T('composer.manage_folders'), icon: ICON.gear, always: true, fn: () => openSettings("permissions")}]});
}
function repoSelector(anchor) {
  let repos = null, qT = null, p;
  const load = async q => {
    try { repos = (await api("/api/github/repos?q=" + encodeURIComponent(q || ""))).repos; } catch (e) { repos = []; p.note = e.message; $(".lp-n", p) && ($(".lp-n", p).innerHTML = `${esc(e.message)} ${/Connect GitHub/.test(e.message) ? `<button class="linkbtn" id="lpConn">${T('composer.connect_github')}</button>` : ""}`); $("#lpConn", p)?.addEventListener("click", () => { closePop(); openSettings("connectors"); }); }
    p.redraw();
  };
  p = listPop({anchor, placeholder: T('composer.search_repositories'), width: 340, empty: T('composer.no_repositories_found'),
    note: `Don’t see yours? <button class="linkbtn" id="lpGh">Connect GitHub</button>`,
    tools: `<button class="iconbtn" id="lpRef" data-tip="${T('composer.refresh')}" aria-label="${T('composer.refresh')}">${ICON.refresh}</button><button class="iconbtn" id="lpSet" data-tip="${T('composer.connector_settings')}" aria-label="${T('composer.connector_settings')}">${ICON.gear}</button>`,
    groups: () => [{label: "", items: [{label: T('composer.no_repository'), icon: ICON.x, check: !isMgd(S.draft.project), fn: () => { if (isMgd(S.draft.project)) S.draft.project = ""; renderBar(); renderTop(); renderHero(); }}]}, {label: T('composer.repositories'), items: (repos === null ? [{label: T('composer.loading_repositories'), disabled: true}] : repos.length ? [] : [{label: T('composer.no_repositories_found_2'), disabled: true}]).concat((repos || []).map(r => ({label: r.full_name, desc: r.description || "", note: r.private ? "private" : "", fn: async () => {
      try { toast(`Getting ${r.full_name} ready…`); const b = await api("/api/github/branches?repo=" + encodeURIComponent(r.full_name)); const w = await post("/api/github/workspace", {repo: r.full_name, branch: b.default, create: false, base: b.default}); await loadProjects(); S.draft.project = w.path; renderBar(); renderTop(); renderHero(); toast(`${w.name} on ${w.branch} is ready`); } catch (e) { toast(e.message, 5000); }
    }})))}]});
  $("#lpRef", p)?.addEventListener("click", () => load($(".lp-q", p).value));
  $("#lpSet", p)?.addEventListener("click", () => { closePop(); openSettings("connectors"); });
  $("#lpGh", p)?.addEventListener("click", () => { closePop(); openSettings("connectors"); });
  $(".lp-q", p).addEventListener("input", () => { clearTimeout(qT); qT = setTimeout(() => load($(".lp-q", p).value), 250); });
  load("");
}

/* ================================== home ================================== */
// Chats the user started here (terminal sessions do not count). The projects card waits for three (CXO U-H5): on a
// first home screen it competed with the suggestions for a person with nothing to group yet.
const chatCount = () => (S.threads || []).filter(t => !t.terminal).length;
const CARDS = () => [
  {id: "key", show: S.settings && !S.settings.has_key && !S.settings.ready, title: "Add your " + lowBrand(S.settings?.key_name || "meshpool") + " key", text: "meshpool needs a key to talk to a model. It takes a minute.", cta: "Add key", fn: () => openSettings("general")},
  {id: "github", show: draftIsRepo() && (S.connCache || []).some(c => /github/i.test(c.id || c.name) && !c.connected), title: T('composer.connect_github'), text: T('composer.let_meshpool_work_on_your'), cta: T('onb.connect'), fn: () => openSettings("connectors")},
  {id: "project", show: !!S.settings?.ready && !(S.pj || []).length && chatCount() >= 3, title: T('composer.keep_related_work_together'), text: T('composer.a_project_gives_its_chats'), cta: "New project", fn: () => newProjectFlow()},
  // phase 2: no slide library yet. Shown in Chat (not the Code tab) after the first chat, until dismissed or opened
  {id: "slidelib", show: S.mode !== "code" && chatCount() >= 1 && slideLibEmpty(),   title: T('composer.use_your_own_slide_templates'), text: S.libBuiltin ? "meshpool comes with a slide library. Add your own templates in Settings, Slide library, and new decks use them too." : "Add your slide templates in Settings, Slide library. New decks then use your layouts where they fit.", cta: T('composer.open_slide_library'), fn: () => { store("cards_off", [...(store("cards_off") || []), "slidelib"]); openSettings("library"); }},
];
// Whether the slide library is empty (asked once per page; the hero is drawn again when the answer comes)
function slideLibEmpty() {
  if (S.libEmpty === undefined) {
    S.libEmpty = false;
    S.libP = api("/api/slide-library").then(v => { const l = v?.library || {}; S.libBuiltin = !!(l.builtin && l.builtin.slides); S.libEmpty = !(l.exists && (l.slides || l.templates || l.files)); if (S.libEmpty && !S.cur) renderHero(); }, () => {});
  }
  return !!S.libEmpty;
}
// The chat's folder is a Git repository: the GitHub card is for those only. First-hour run, 0.0.18: it showed on a
// plain folder of documents. Asked once per folder (the answer is kept), and the page is drawn again when it comes.
function draftIsRepo() {
  const f = S.draft?.project; if (!f) return false;
  S.repoOf = S.repoOf || {};
  if (!(f in S.repoOf)) {
    S.repoOf[f] = false;
    api("/api/git?root=" + encodeURIComponent(f)).then(g => { S.repoOf[f] = !!(g && g.repo); if (S.repoOf[f] && S.draft?.project === f && !S.cur) renderHero(); }, () => {});
  }
  return S.repoOf[f];
}
function waitingList() { return chatList().filter(t => isCodeThread(t) && t.state === "waiting").slice(0, 3); }
function renderHero() {
  const col = $("#col"); if (!col || S.view !== "chat" || S.cur) return;
  const dismissed = store("cards_off") || [];
  const card = CARDS().find(c => c.show && !dismissed.includes(c.id));
  const cardHTML = card ? `<div class="setupcard" data-card="${card.id}"><span class="sci">${ICON.spark || ICON.bolt}</span><div class="sct"><b>${esc(card.title)}</b><span>${esc(card.text)}</span></div><button class="btn" id="cardGo">${esc(card.cta)}</button><button class="iconbtn" id="cardX" aria-label="${T('composer.dismiss')}">${ICON.x}</button></div>` : "";
  const f = S.draft.project;
  if (S.mode === "code") {
    const w = waitingList();   // no tip on a fresh page: the Plan tip comes after the first reply (chat.js)
    col.innerHTML = `<div class="hero code"><div class="chome"><img class="mlogo-mark" src="/brand/mark.png" alt="" width="40" height="40">
      ${w.length ? `<div class="waitcard" role="list">${w.map(t => `<button class="wrow" role="listitem" data-open="${esc(t.id)}"><span class="wl">${T('composer.waiting')}</span><span class="wt">${esc(t.title)}</span></button>`).join("")}</div>` : `<h1>${T('composer.start_a_coding_session')}</h1><p class="sub">${f ? `Working in <b>${esc(projName(f))}</b>.` : T('composer.choose_a_folder_or_a')}</p>`}</div>
    </div>`;
    $$(".wrow", col).forEach(b => b.onclick = () => openThread(b.dataset.open));
    return;
  }
  col.innerHTML = `<div class="hero"><h1><img class="mlogo-mark" src="/brand/mark.png" alt="" width="28" height="28">${esc(heroTitle())}</h1>${f ? `<p class="sub">${T('composer.working_in')}<button class="linkbtn" id="heroProj" data-tip="Change folder">${esc(projName(f))}</button>. <button class="linkbtn" id="heroNoProj">${T('composer.dont_use_a_folder')}</button></p>` : ""}
    ${cardHTML}${dropZoneHTML()}<div class="starters">${STARTERS.map(([a, b]) => `<button data-s="${esc(b)}">${esc(a)}</button>`).join("")}</div></div>`;
  $("#heroProj")?.addEventListener("click", chooseDraftFolder);
  $("#heroNoProj")?.addEventListener("click", () => { S.draft.project = ""; renderTop(); renderBar(); renderHero(); });
  $("#cardGo")?.addEventListener("click", () => card.fn());
  $("#cardX")?.addEventListener("click", () => { store("cards_off", [...dismissed, card.id]); renderHero(); });
  bindDropZone();
  $$(".starters button").forEach(b => b.onclick = () => { const inp = $("#input"); S.suggSkip = b.dataset.s; inp.value = b.dataset.s; inp.focus(); inp.dispatchEvent(new Event("input")); deckStarterHint(b.dataset.s); if (missingFile(b.dataset.s)) fileHint(b.dataset.s); else clearFileHint(); });
}
/* The home drop zone: files or a company name start the right build with sensible defaults and no form. Dropping is the
   user's own explicit act, so it runs at once; with files we cannot place, one short question and nothing is sent. */
function dropZoneHTML() {
  if (S.mode === "code") return "";
  return `<div class="dropzone" id="homeDrop" role="button" tabindex="0" aria-label="${esc(T("drop.title"))}"><b>${T("drop.title")}</b><span>${T("drop.sub")}</span>
    <input type="file" id="dzFile" multiple hidden><label class="dzname"><span class="sr">${T("drop.name_label")}</span><input id="dzName" placeholder="${esc(T("drop.name_ph"))}" autocomplete="off"></label></div>`;
}
function dropPrompt(files) {
  const ext = f => (f.name.split(".").pop() || "").toLowerCase();
  const has = (...x) => files.some(f => x.includes(ext(f)));
  if (has("pptx", "potx", "ppt")) return T("drop.prompt_deck");
  if (has("pdf", "xlsx", "xlsm", "xls", "csv")) return T("starter.dcf_prompt");
  if (has("docx", "doc", "txt", "md")) return T("starter.summary_prompt");
  return "";
}
function bindDropZone() {
  const z = $("#homeDrop"); if (!z) return;
  const go = async files => {
    files = [...files]; if (!files.length) return;
    const p = dropPrompt(files);
    await addAttachments(files);
    const inp = $("#input");
    if (!p) { toast(T("drop.what_to_do"), 6000); inp.focus(); return; }       // the one short question
    inp.value = p; inp.dispatchEvent(new Event("input")); clearFileHint?.();
    await sendNow(false);
  };
  z.addEventListener("dragover", e => { e.preventDefault(); e.stopPropagation(); z.classList.add("over"); });
  z.addEventListener("dragleave", () => z.classList.remove("over"));
  z.addEventListener("drop", e => { e.preventDefault(); e.stopPropagation(); z.classList.remove("over"); go(e.dataTransfer.files); });
  const dz = $("#dzFile"), pick = () => dz.click();
  dz.addEventListener("change", () => { const fs = [...dz.files]; dz.value = ""; go(fs); });
  z.addEventListener("click", e => { if (e.target.closest(".dzname") || e.target.id === "dzFile") return; pick(); });
  z.addEventListener("keydown", e => { if (e.target.id === "dzName") return; if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
  const nm = $("#dzName", z);
  nm.addEventListener("keydown", e => {
    if (e.key !== "Enter") return;
    const v = nm.value.trim(); if (!v) return;
    e.preventDefault(); const inp = $("#input");
    inp.value = T("drop.prompt_company").replace("{company}", v); inp.dispatchEvent(new Event("input")); sendNow(false);
  });
}
/* M31: a starter that says "I attach" must not go out with nothing attached. A chosen folder counts as the files. */
function needsFile(text) { return /\b(I attach|I have attached|I've attached|attached (file|report|statements?))\b/i.test(text || ""); }
function missingFile(text) { return needsFile(text) && !S.attachments.length && !S.draft.project; }
function fileHint(text) {
  const row = $("#attachRow"); if (!row) return;
  const what = /annual report/i.test(text) ? T("composer.need_file_report") : /financial statements/i.test(text) ? T("composer.need_file_statements") : /report/i.test(text) ? T("composer.need_file_report") : T("composer.need_file_files");
  let h = $("#attachHint");
  if (!h) { h = document.createElement("div"); h.id = "attachHint"; h.className = "attach-hint"; h.setAttribute("role", "status"); row.before(h); }
  h.innerHTML = `<span>${esc(what)}</span> <button class="linkbtn" id="attachHintBtn">${T("composer.need_file_add")}</button>`;
  $("#attachHintBtn", h).onclick = () => $("#fileIn").click();
}
function clearFileHint() { $("#attachHint")?.remove(); }
// The deck starter with no slide library: one hint, once (phase 2)
function deckStarterHint(text) {
  if (!/\b(deck|slides?|presentation)\b/i.test(text || "") || !slideLibEmpty() || store("slidelib_hint")) return;
  store("slidelib_hint", 1);        // the home card already says it; a toast over the first message hid it (qa1-014)
}
