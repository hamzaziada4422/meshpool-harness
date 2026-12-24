/* Set up a service that needs something made on its own page first: a sign-in client (Slack, HubSpot, Google while
   meshpool has none of its own) or an address and a key (Odoo, Shopify). A short guide opens on the service's card in
   Settings, Directory: numbered steps with drawn pictures, a link to the page, the redirect address ready to copy and
   the fields to fill in. The steps come from connector_clients.py (GUIDES), the words from strings/. */

// One small picture per kind of step. `label` is the name on the service's own page, so it is not translated.
function cgPic(kind, label) {
  const t = (x, y, s, o = "") => `<text x="${x}" y="${y}" ${o}>${esc(s)}</text>`;
  const line = (x, y, w) => `<rect class="l" x="${x}" y="${y}" width="${w}" height="5" rx="2.5"/>`;
  const w = Math.min(148, 22 + label.length * 6.1);
  const body = {
    button: line(16, 34, 70) + line(16, 46, 108) + `<rect class="h" x="16" y="60" width="${w}" height="24" rx="6"/>` + t(16 + w / 2, 76, label, 'class="on" text-anchor="middle"'),
    field: t(16, 42, label) + `<rect class="f" x="16" y="50" width="144" height="26" rx="6"/>` + line(26, 60, 86) + `<rect class="c" x="117" y="56" width="1.5" height="14"/>`,
    switch: t(16, 52, clip(label, 19)) + line(16, 62, 84) + `<rect class="h" x="132" y="42" width="28" height="16" rx="8"/><circle class="k" cx="152" cy="50" r="6"/>`,
    keys: [["ID", 30], ["Secret", 64]].map(([n, y]) => t(16, y + 4, n) + `<rect class="f" x="16" y="${y + 8}" width="144" height="14" rx="4"/>` + [0, 1, 2, 3, 4, 5, 6].map(i => `<circle class="d" cx="${26 + i * 8}" cy="${y + 15}" r="1.8"/>`).join("") + `<rect class="p" x="142" y="${y + 11}" width="7" height="7" rx="1.5"/><rect class="p" x="145" y="${y + 13}" width="7" height="7" rx="1.5"/>`).join(""),
  }[kind];
  return `<svg class="cgpic" viewBox="0 0 176 96" width="176" height="96" direction="ltr" aria-hidden="true"><rect class="w" x=".5" y=".5" width="175" height="95" rx="8"/><path class="b" d="M.5 20.5h175"/>${[10, 18, 26].map(x => `<circle class="d" cx="${x}" cy="10.5" r="2"/>`).join("")}${body}</svg>`;
}

const cgAsks = c => !c.connected && (c.auth === "site" || (c.needs_client && !c.own_client));   // nothing works before the set-up

function cgButton(c) {
  const open = S.cgOpen === c.id;
  return `<button class="btn${open ? "" : " primary"}" data-main data-setup="${esc(c.id)}" data-name="${esc(c.name)}" aria-label="${esc(T(open ? "cn.hide_name" : "cn.setup_name", {name: c.name}))}" aria-expanded="${open}" aria-controls="cg-${esc(c.id)}">${T(open ? "cg.hide" : "cg.setup")}</button>`;
}

function cgPanel(c) {
  if (c.connected || !c.guide || (c.custom && c.auth !== "oauth")) return "";
  const g = c.guide, site = c.auth === "site", first = cgAsks(c), id = esc(c.id), open = S.cgOpen === c.id;
  if (c.custom && !open && !c.own_client) return "";
  const field = (name, label, o = {}) => `<label><span>${esc(label)}</span><input data-f="${name}" ${o.secret ? 'type="password"' : 'dir="ltr"'} ${o.optional ? "" : "required"} value="${esc(o.value || "")}" placeholder="${esc(o.eg || "")}" autocomplete="off" autocapitalize="none" spellcheck="false"></label>`;
  const fields = site
    ? field("address", T("cg.f.address"), {eg: c.site_example, value: c.url}) + c.site_fields.map(f => field(f.name, T(f.label), f)).join("")
    : field("client_id", T("cg.f.client_id")) + field("client_secret", T("cg.f.client_secret"), {secret: true, optional: true, eg: T("settings.client_secret")});
  return `${first ? "" : `<button class="linkbtn" data-setup="${id}" aria-expanded="${open}" aria-controls="cg-${id}">${T(c.own_client ? "cg.other" : "cg.yours")}</button>`}
    <form class="cguide" id="cg-${id}" data-cg="${id}" ${open ? "" : "hidden"} novalidate>
      <p>${esc(T(site ? "cg.why_site" : "cg.why", {name: c.name}))}</p>
      <ol>${g.steps.map(s => `<li>${cgPic(s.pic, s.label)}<span>${esc(T(s.key, s.values))}</span></li>`).join("")}</ol>
      ${g.note ? `<p>${esc(T(g.note))}</p>` : ""}
      ${g.console ? `<a class="btn" href="${esc(g.console)}" target="_blank" rel="noopener">${esc(T(g.link, {name: c.name}))}</a>` : ""}
      ${g.redirect ? `<div class="cgaddr"><span>${T("cg.address")}</span><code dir="ltr">${esc(location.origin)}/oauth/callback</code><button type="button" class="btn" data-copy aria-label="${T("cg.copy_address")}">${T("chat.copy")}</button><button type="button" class="linkbtn" data-lh>${T("cg.use_localhost")}</button></div>` : ""}
      <div class="cgfields">${fields}<button class="btn primary">${T("cg.connect")}</button></div>
      ${c.own_client ? `<button type="button" class="linkbtn" data-forget>${T("cg.forget")}</button>` : ""}
      <p class="res" role="status"></p>
    </form>`;
}

// h: {act(body) -> reply, or throws; signIn(reply, id); draw(rows, id); say(id, step, text)} from the Directory page.
function cgBind(b, h) {
  const show = (id, on) => {
    S.cgOpen = on ? id : "";
    $$("form.cguide", b).forEach(f => f.hidden = f.dataset.cg !== S.cgOpen);
    $$("[data-setup]", b).forEach(x => {
      const o = x.dataset.setup === S.cgOpen; x.setAttribute("aria-expanded", o);
      if ("main" in x.dataset) { x.textContent = T(o ? "cg.hide" : "cg.setup"); x.setAttribute("aria-label", T(o ? "cn.hide_name" : "cn.setup_name", {name: x.dataset.name})); x.classList.toggle("primary", !o); }
    });
  };
  $$("[data-setup]", b).forEach(x => x.onclick = () => show(x.dataset.setup, S.cgOpen !== x.dataset.setup));
  $$("form.cguide", b).forEach(f => {
    const id = f.dataset.cg, res = $(".res", f), site = !!$("[data-f=address]", f);
    const say = (t, cls = "") => { res.className = "res " + cls; res.textContent = t; };
    const code = $(".cgaddr code", f), lh = $("[data-lh]", f), copy = $("[data-copy]", f);
    if (copy) copy.onclick = () => navigator.clipboard.writeText(code.textContent).then(() => { copy.textContent = T("cg.copied"); setTimeout(() => { copy.textContent = T("chat.copy"); }, 1500); }, () => say(T("cg.no_copy"), "bad"));
    if (lh) lh.onclick = () => {                     // some services take only one spelling of this computer's address
      const to = !code.textContent.includes("//localhost:");
      code.textContent = to ? code.textContent.replace("//127.0.0.1:", "//localhost:") : `${location.origin}/oauth/callback`;
      lh.textContent = T(to ? "cg.use_number" : "cg.use_localhost");
    };
    $("[data-forget]", f)?.addEventListener("click", async () => {
      try { const r = await h.act({action: "forget_client", id}); S.cgOpen = ""; h.draw(r.connectors, id); h.say(id, "ok", T("cg.forgotten")); } catch (e) { say(cgSaid(e.message), "bad"); }
    });
    f.onsubmit = async e => {
      e.preventDefault();
      const val = {}; let empty = null;
      $$("[data-f]", f).forEach(i => { val[i.dataset.f] = i.value.trim(); const no = i.required && !i.value.trim(); i.toggleAttribute("aria-invalid", no); if (no) empty ||= i; });
      if (empty) { say(T("cg.fill", {field: $("span", empty.closest("label")).textContent}), "bad"); empty.focus(); return; }
      const go = $("button.primary", f); if (go.getAttribute("aria-disabled") === "true") return;      // not disabled: that drops the keyboard's place
      go.setAttribute("aria-disabled", "true"); say(T("cg.checking"));
      const {address, ...fields} = val;
      try {
        const r = await h.act(site ? {action: "site", id, address, fields} : {action: "client", id, ...fields, localhost: !!code && code.textContent.includes("//localhost:")});
        if (!site) { say(""); h.signIn(r, id); return; }
        S.cgOpen = ""; h.draw(r.connectors, id);
        h.say(id, "ok", T("cg.connected", {name: r.connectors.find(c => c.id === id).name}));
      } catch (err) { say(cgSaid(err.message), "bad"); }
      finally { go.setAttribute("aria-disabled", "false"); }
    };
  });
}

const cgSaid = t => TW("cg.srv.", t) ?? t;       // what the server said, in the language of the interface

/* ---------- Settings, Directory: every app meshpool can connect to ----------
   What an app has to say (starting, the code to type, connected, what went wrong) is on its own row, never at the top of
   a list of 64. CN_SIGN holds it, so it is still there when Settings closes for the sign-in page and opens again. */
const CN_SIGN = {};          // id -> {step: start | code | browser | ok | bad, text, code, url, again}
const cnBusy = id => ["start", "code", "browser"].includes(CN_SIGN[id]?.step);
const cnName = (c, short) => c.id === "microsoft-365" ? (short ? "Outlook" : "Outlook (Microsoft 365)") : c.name;   // what people look for
const cnDesc = c => TW("cn.d.", c.description) ?? c.description;
const cnNeedsIT = c => !c.connected && !!c.needs_client && !c.own_client;      // the service signs in only apps that were registered with it
const cnRank = c => c.connected ? 0 : cnNeedsIT(c) ? 3 : c.auth === "site" || (c.auth === "token" && !c.can_sign_in) ? 2 : 1;    // the ones that sign in directly come first
const cnFirst = rows => [...rows].sort((x, z) => cnRank(x) - cnRank(z));
const cnLogo = c => c.id === "microsoft-365" ? `<span class="clogo mono outlook" aria-hidden="true">O</span>` : connLogo(c);
const cnRow = id => $(`.modal #cnl > li[data-id="${CSS.escape(id)}"]`);

// Opens the Directory at one app. only: that app alone, with its name in the search box. go: its sign-in starts, or its
// guide opens, or its first field is ready.
function cnOpen(id, only, go) { S.cnAt = {id, only, go}; openSettings("connectors"); }

function cnStatus(id) {
  const st = CN_SIGN[id]; if (!st) return "";
  const x = st.step;
  if (x === "code") return `<p>${esc(T("cn.code", {app: st.app}))}</p><div class="cncode"><b class="ucode" dir="ltr">${esc(st.code)}</b><button class="btn" data-cncopy="${esc(st.code)}">${T("chat.copy")}</button><button class="btn primary" data-cnpage="${esc(st.url)}">${T("cn.open_page")}</button></div><small>${T("cn.waiting")}</small>`;
  if (x === "browser") return `<p>${esc(T(st.inapp ? "cn.finish_panel" : "cn.finish_browser"))} <button class="linkbtn" data-cnpage="${esc(st.url)}">${T("cn.page_again")}</button></p>`;
  return `<p class="res ${x === "start" ? "" : x}">${esc(st.text)}</p>${st.again ? `<button class="btn" data-cnagain>${T("cn.try_again")}</button>` : ""}`;
}
// The code, above the sign-in page in the Browser panel.
const cnCode = () => { const st = Object.values(CN_SIGN).find(x => x.step === "code"); return st ? `<span>${esc(T("cn.code", {app: st.app}))}</span> <b class="ucode" dir="ltr">${esc(st.code)}</b> <button class="btn" data-cncopy="${esc(st.code)}">${T("chat.copy")}</button>` : ""; };
function cnCodeBar() {
  const el = $("#bCode"); if (!el) return;
  const h = BRW.src === "signin" ? cnCode() : ""; if (el._h !== h) { el._h = h; el.innerHTML = h; el.hidden = !h; cnCopy(el); }
}
function cnCopy(el) {
  $$("[data-cncopy]", el).forEach(x => x.onclick = () => navigator.clipboard.writeText(x.dataset.cncopy).then(() => { x.textContent = T("cg.copied"); setTimeout(() => { x.textContent = T("chat.copy"); }, 1500); }, () => { const s = getSelection(), code = $(".ucode", el); s.selectAllChildren(code); toast(T("cn.no_copy")); }));
}
// Draws what an app has to say on its row, in place. The keyboard goes with it only when it was on that row.
function cnPaint(id) {
  cnCodeBar();
  const li = cnRow(id); if (!li) return;
  const had = li.contains(document.activeElement), st = CN_SIGN[id], box = $(".cnst", li), main = $("[data-main], [data-go]", li);
  box.innerHTML = cnStatus(id); cnCopy(box);
  $$("[data-cnpage]", box).forEach(x => x.onclick = () => cnPage(id, x.dataset.cnpage));
  const again = $("[data-cnagain]", box); if (again) again.onclick = () => cnStart(id);
  if (main?.dataset.go) {                         // one thing to press at a time: while the row says what to do, that is it
    main.hidden = !!st && (st.step === "code" || st.step === "browser" || !!st.again);
    main.setAttribute("aria-disabled", String(st?.step === "start")); main.classList.toggle("primary", st?.step !== "start");
  }
  if (had && (main?.hidden || !li.contains(document.activeElement))) $(".btn.primary, .btn, .linkbtn", box)?.focus({preventScroll: true});
  li.scrollIntoView({block: "nearest"});
}
function cnSay(id, step, text, o = {}) { CN_SIGN[id] = {step, text, ...o}; cnPaint(id); }
// Opens the sign-in page: in the person's own browser, or in the Browser panel where there is none (api() shows it).
async function cnPage(id, url) {
  BRW.at = {id, only: S.cnOnly === id};
  try { const r = await post("/api/open-url", {url}); if (CN_SIGN[id]?.step === "browser") cnSay(id, "browser", "", {...CN_SIGN[id], inapp: r.inapp}); } catch (e) { toast(e.message); }
}
// The sign-in of an app is over. Said on its row, or in a short message when Settings is not open.
function cnEnd(id, ok, text, rows) {
  if (rows) S.connCache = rows;
  if (ok) S.cnJust = id;
  cnSay(id, ok ? "ok" : "bad", text, {again: !ok});
  if (BRW.src === "signin" && S.panel === "browser") return endSignIn();      // its page is done: back to the row that says so
  if (cnRow(id)) S.cnDraw?.(rows, id); else toast(text, 6000);
  if (ok && $(".setup2")) renderHero();
}
async function cnPoll(id, first, ask) {             // ask() -> {state: "wait" | "ok" | "bad", text, rows, next}
  const t0 = Date.now();
  const tick = async () => {
    if (!cnBusy(id)) return;
    let r; try { r = await ask(); } catch (e) { r = {state: "wait"}; }        // the app is busy or starting again: ask once more
    if (!cnBusy(id)) return;
    if (r.state === "wait" && Date.now() - t0 < 960000) return setTimeout(tick, (r.next || first) * 1000);
    cnEnd(id, r.state === "ok", r.text || T("cg.too_long", {name: r.name || ""}), r.rows);
  };
  setTimeout(tick, first * 1000);
}
// Starts the sign-in of an app, the way that app signs in.
async function cnStart(id) {
  if (cnBusy(id)) return cnPaint(id);
  const c = (S.connCache || []).find(x => x.id === id), name = cnName(c, true), call = b => post("/api/connectors", {id, ...b});
  const code = async (action, poll, app, done) => {
    cnSay(id, "start", T("cn.starting", {app}));
    const r = await call({action});
    cnSay(id, "code", "", {app, code: r.user_code, url: r.url});
    cnPoll(id, r.interval || 5, async () => { const q = await call({action: poll}); return {state: q.status === "done" ? "ok" : q.status === "waiting" ? "wait" : "bad", text: q.status === "done" ? done(q) : cgSaid(q.error || T("cn.stopped", {name})), rows: q.connectors, next: q.interval}; });
  };
  try {
    if (id === "github") return await code("github_device", "github_poll", "GitHub", q => q.login ? T("cn.github_as", {login: q.login}) : T("cg.connected", {name}));
    if (c.auth === "device") return await code("ms365_device", "ms365_poll", "Microsoft", () => T("cn.outlook_ok"));
    if (c.auth === "terminal") {
      cnSay(id, "start", T("cn.bb_look"));
      let r = await call({action: "terminal_connect"});
      if (!r.ok && r.problem === "library") { cnSay(id, "start", T("cn.bb_install")); r = await call({action: "terminal_connect", install: true}); }
      return cnEnd(id, r.ok, r.ok ? T("cn.bb_ok") : cgSaid(r.message), r.connectors);
    }
    if (c.auth === "none") {
      cnSay(id, "start", T("cg.checking"));
      const r = await call({action: "enable", on: true}), t = await call({action: "check"});
      return t.ok ? cnEnd(id, true, T("cn.on", {num: t.tools.length}), t.connectors || r.connectors) : cnEnd(id, false, cgSaid(t.error), t.connectors || r.connectors);
    }
    cnSay(id, "start", T("cn.starting", {app: name}));
    cnWait(await call({action: "connect"}), id);
  } catch (e) { cnEnd(id, false, cgSaid(e.message)); }
}
// The sign-in page is open: wait until the person finished there.
function cnWait(r, id) {
  if (r.needs_client) { delete CN_SIGN[r.needs_client]; S.cgOpen = r.needs_client; S.connCache = r.connectors; S.cnDraw?.(r.connectors, r.needs_client); return; }
  BRW.at = {id, only: S.cnOnly === id};              // where Done comes back to, when the page opened in meshpool
  cnSay(id, "browser", "", {url: r.url, inapp: r.inapp});
  cnPoll(id, 2, async () => {
    const rows = (await api("/api/connectors")).connectors, c = rows.find(x => x.id === id);
    if (!c) return {state: "bad", text: T("cn.stopped", {name: id})};
    return c.connected ? {state: "ok", text: T("cg.connected", {name: cnName(c, true)}), rows} : c.signin_error ? {state: "bad", text: cgSaid(c.signin_error), rows} : {state: "wait", name: cnName(c, true)};
  });
}

const CN_CATS = ["Connected", "Email and calendar", "Files and documents", "Projects and tasks", "Chat and meetings",
  "CRM and sales", "Marketing and web", "Design and content", "Finance and payments", "Market data and research",
  "Automation", "Developer tools", "Cloud and databases", "Yours"];
const cnCat = c => c.connected ? "Connected" : c.custom ? "Yours" : c.category || "Yours";

function cnItem(c) {
  const id = esc(c.id), name = cnName(c, true), none = c.auth === "none", N = {name};
  const go = (label, key) => `<button class="btn primary" data-go="${id}" aria-label="${esc(T(key, N))}">${T(label)}</button>`;
  const btn = c.connected ? `<label class="chk" title="${esc(T("cn.read_only_tip"))}"><input type="checkbox" data-ro="${id}" ${c.read_only ? "checked" : ""} aria-label="${esc(T("cn.read_only_name", N))}"> ${T("cn.read_only")}</label><label class="switch" title="${esc(T("cn.use_tip"))}"><input type="checkbox" data-on="${id}" ${c.enabled ? "checked" : ""} aria-label="${esc(T("cn.use", N))}"><span></span></label><button class="btn" data-test="${id}" aria-label="${esc(T("cn.test_name", N))}">${T("cn.test")}</button><button class="btn" data-off="${id}" aria-label="${esc(T(none ? "cn.turn_off_name" : "cn.disconnect_name", N))}">${T(none ? "cn.turn_off" : "cn.disconnect")}</button>`
    : none ? go("cn.turn_on", "cn.turn_on_name")
    : cgAsks(c) ? cgButton(c)
    : c.auth === "token" && !c.can_sign_in ? ""
    : c.expired ? go("cn.again", "cn.again_name") : go("cg.connect", "cn.connect_name");
  const badge = c.connected ? `<span class="badge added">${T(none ? "cn.is_on" : "cn.cat.connected")}</span>` : c.expired ? `<span class="badge deleted">${T("cn.again")}</span>` : none ? `<span class="badge">${T("cn.no_signin")}</span>` : cnNeedsIT(c) ? `<span class="badge">${T("cn.needs_it")}</span>` : "";
  const more = c.connected ? "" : (c.id === "github" ? `<div class="cnacts"><button class="btn${c.can_sign_in ? "" : " primary"}" data-ghfound>${T("cn.gh_found")}</button><a class="btn" href="https://github.com/settings/tokens/new?scopes=repo,workflow,read:org&amp;description=meshpool" target="_blank" rel="noopener">${T("cn.gh_make")}</a></div>` : "")
    + (c.auth === "token" ? `<div class="keyrow"><input type="password" data-tok="${id}" placeholder="${T("cn.token")}" aria-label="${esc(T("cn.token_name", N))}" autocomplete="off" spellcheck="false"><button class="btn" data-save="${id}" aria-label="${esc(T("cn.save_name", N))}">${T("cn.save")}</button></div><small>${esc(TW("cn.t.", c.token_help) ?? c.token_help)}</small>` : "");
  const words = [cnName(c), c.name, c.description, cnDesc(c), c.category, c.keywords].join(" ").toLowerCase();
  // the guide and the key's field come after the button, in the page and for the Tab key
  return `<li data-id="${id}" data-cat="${esc(cnCat(c))}" data-text="${esc(words)}" data-name="${esc(cnName(c).toLowerCase())}">${cnLogo(c)}<span class="tg"><b>${esc(S.cnOnly === c.id ? name : cnName(c))}</b> ${badge}<small>${esc(cnDesc(c))}</small></span>${btn}
    <div class="cnmore">${more}${cgPanel(c)}</div><div class="cnst" role="status"></div></li>`;
}

async function renderConnectors(b, close, done) {
  const at = S.cnAt; S.cnAt = null; S.cnOnly = at?.only ? at.id : "";
  if (at) { S.cnCat = ""; S.cnQ = ""; }
  if (!S.brandIcons) fetch("/brand/connectors.json").then(r => r.ok ? r.json() : {icons: {}}).then(j => {
    S.brandIcons = j.icons || {};
    $$("#cnl > li").forEach(li => { const t = $(".clogo", li), c = (S.connCache || []).find(x => x.id === li.dataset.id); if (t && c) t.outerHTML = cnLogo(c); });
  }).catch(() => { S.brandIcons = {}; });
  const say = (t, cls = "") => { RES("cnRes").className = "res " + cls; RES("cnRes").textContent = t; };    // about the form that adds an app
  const act = body => post("/api/connectors", body);
  const filter = () => {
    const box = $("#cnq", b), q = box.value.trim().toLowerCase(), cat = S.cnCat || "", lis = $$("#cnl > li", b);
    b.classList.toggle("cnone", !!S.cnOnly);
    if (S.cnOnly) return lis.forEach(li => li.hidden = li.dataset.id !== S.cnOnly);
    lis.forEach(li => {
      const sc = q ? fuzzyScore(q, li.dataset.name || "", li.dataset.text) : 1;
      li.dataset.score = sc;
      li.hidden = sc <= 0 || (cat && li.dataset.cat !== cat);
    });
    if (q) lis.sort((x, z) => z.dataset.score - x.dataset.score).forEach(li => li.parentNode.appendChild(li));   // best match first
    $$("[data-cncat]", b).forEach(x => { const on = x.dataset.cncat === cat; x.classList.toggle("primary", on); x.setAttribute("aria-pressed", String(on)); });
  };
  // id: the app that just changed. Its row stays in view and keeps the keyboard.
  const draw = (rows, id) => {
    if (!b.isConnected) return;
    rows ||= S.connCache; S.connCache = rows;
    const a = document.activeElement, inRow = b.contains(a) && a.closest("#cnl > li"), had = inRow || a === document.body || !a, lost = id || inRow?.dataset.id;
    const only = S.cnOnly && rows.find(c => c.id === S.cnOnly), cats = CN_CATS.filter(k => rows.some(c => cnCat(c) === k)), was = b.scrollTop;
    const typing = b.contains(a) && a.matches("input[id]") ? $$("input[id]", b).map(i => [i.id, i.value]) : [];      // a sign-in ended while something was being written
    b.innerHTML = `${close}<h3>${T("set.connectors")}</h3><p class="lead">${T("cn.lead")}</p>
      <div class="cnbar"><input id="cnq" placeholder="${esc(T("cn.search", {num: rows.length}))}" aria-label="${esc(T("cn.search", {num: rows.length}))}" spellcheck="false" autocomplete="off" value="${esc(only ? cnName(only, true) : S.cnQ || "")}"><button class="linkbtn cnall" id="cnAll">${T("cn.show_all")}</button><span class="cnchips">${["", ...cats].map(k => `<button class="btn" data-cncat="${esc(k)}">${esc(k ? TW("cn.cat.", k) ?? k : T("cn.all"))}</button>`).join("")}</span></div>
      <ul class="rows2" id="cnl">${cnFirst(rows).map(cnItem).join("")}</ul>
      <section class="cnadd"><h3>${T("cn.add")}</h3><p class="lead">${T("cn.add_text")}</p>
      <div class="cform"><input id="cxName" placeholder="${T("cn.f_name")}" aria-label="${T("cn.f_name")}" spellcheck="false"><input id="cxUrl" placeholder="https://mcp.example.com/mcp" aria-label="${T("cn.f_url")}" dir="ltr" spellcheck="false"><input id="cxTok" type="password" placeholder="${T('settings.token_optional')}" title="${T('settings.token_or_api_key')}" aria-label="${T('settings.token_or_api_key')}" autocomplete="off"><button class="btn primary" id="cxAdd">${T("cn.f_add")}</button></div>
      <div class="res" id="cnRes" role="status"></div>
      <details><summary class="linkbtn">${T("cn.f_more")}</summary><span class="keyrow"><input id="cxCid" placeholder="${T("cg.f.client_id")}" aria-label="${T("cg.f.client_id")}" autocomplete="off" spellcheck="false"><input id="cxSec" type="password" placeholder="${T("cg.f.client_secret")}" aria-label="${T("cg.f.client_secret")}" autocomplete="off" spellcheck="false"></span><small class="muted">${T("cn.f_more_text")} <code dir="ltr">${esc(location.origin)}/oauth/callback</code></small></details></section>`;
    done();
    bind(rows); filter(); b.scrollTop = was;
    Object.keys(CN_SIGN).forEach(k => { const li = cnRow(k); if (li) { const top = b.scrollTop; cnPaint(k); b.scrollTop = top; } });
    if (typing.length) { typing.forEach(([k, v]) => { const i = $("#" + k, b); if (i) i.value = v; }); $("#" + a.id, b)?.focus({preventScroll: true}); return; }
    const li = lost && cnRow(lost); if (!li) return;
    if (had) ($("[data-on]", li) || $("[data-main]", li) || $(".cnst .btn, [data-go]:not([hidden])", li) || $("button, input", li))?.focus({preventScroll: true});
    li.scrollIntoView({block: "nearest"});
  };
  const bind = rows => {
    $("#cnq", b).oninput = e => { const v = e.target; if (S.cnOnly) { S.cnOnly = ""; S.cnCat = ""; } S.cnQ = v.value; filter(); };
    $("#cnAll", b).onclick = () => { const id = S.cnOnly; S.cnOnly = S.cnQ = ""; draw(rows, id); };
    $$("[data-cncat]", b).forEach(x => x.onclick = () => { S.cnCat = x.dataset.cncat; filter(); });
    $("#cxAdd", b).onclick = async () => {
      const url = $("#cxUrl", b), add = $("#cxAdd", b), v = id => $(id, b).value.trim();
      if (!url.value.trim()) { say(T("cn.f_no_url"), "bad"); url.setAttribute("aria-invalid", "true"); url.focus(); return; }
      if (add.getAttribute("aria-disabled") === "true") return;
      add.setAttribute("aria-disabled", "true"); say(T("cg.checking"));
      try {
        const r = await act({action: "custom", name: v("#cxName"), url: v("#cxUrl"), token: v("#cxTok"), client_id: v("#cxCid"), client_secret: v("#cxSec")});
        S.cnCat = S.cnQ = ""; draw(r.connectors, r.id);
        if (r.url || r.needs_client) cnWait(r, r.id); else cnSay(r.id, "ok", T("cn.on", {num: r.tools}));
      } catch (e) { say(cgSaid(e.message), "bad"); }
      finally { add.setAttribute("aria-disabled", "false"); }
    };
    cgBind(b, {act, signIn: cnWait, draw, say: cnSay});
    // one row at a time: what it does is said on it, and so is what went wrong
    const on = (sel, fn) => $$(sel, b).forEach(x => x[x.type === "checkbox" ? "onchange" : "onclick"] = async () => {
      const id = x.closest("li").dataset.id;
      try { await fn(x, id, rows.find(c => c.id === id)); } catch (e) { if (x.type === "checkbox") x.checked = !x.checked; cnSay(id, "bad", cgSaid(e.message)); }
    });
    on("[data-go]", (x, id) => { if (x.getAttribute("aria-disabled") !== "true") return cnStart(id); });
    on("[data-test]", async (x, id) => {
      cnSay(id, "start", T("cn.testing"));
      const t = await act({action: "check", id}), list = (t.tools || []).slice(0, 6).join(", ") + ((t.tools || []).length > 6 ? ", ..." : "");
      cnSay(id, t.ok ? "ok" : "bad", t.ok ? T("cn.works", {num: t.tools.length, list: ltr(list)}) : cgSaid(t.error));
    });
    on("[data-ghfound]", async (x, id) => { cnSay(id, "start", T("cn.gh_look")); const r = await act({action: "github_found", id}); cnEnd(id, true, T("cg.connected", {name: "GitHub"}), r.connectors); });
    on("[data-save]", async (x, id, c) => {
      const f = $("[data-tok]", x.closest("li")), token = f.value.trim(); if (!token) { f.focus(); return; }
      cnSay(id, "start", T("cg.checking"));
      const r = await act({action: "token", id, token}), t = await act({action: "check", id});
      if (t.ok) return cnEnd(id, true, T("cg.connected", {name: c.name}), r.connectors);
      cnSay(id, "bad", cgSaid(t.error)); draw(r.connectors, id);
    });
    $$("[data-tok]", b).forEach(f => f.onkeydown = e => { if (e.key === "Enter") $("[data-save]", f.closest("li")).click(); });
    on("[data-on]", async (x, id) => { draw((await act({action: "enable", id, on: x.checked})).connectors, id); });
    on("[data-ro]", async (x, id) => { const to = x.checked, r = await act({action: "read_only", id, on: to}); cnSay(id, "ok", T(to ? "cn.ro_on" : "cn.ro_off")); S.connCache = r.connectors; });
    on("[data-off]", async (x, id, c) => {
      if (!await ask({title: T("cn.off_title", {name: cnName(c, true)}), text: T(c.own_client ? "cg.keeps_client" : "cn.off_text"), ok: T(c.auth === "none" ? "cn.turn_off" : "cn.disconnect"), danger: true})) return;
      const r = await act({action: "disconnect", id}); delete CN_SIGN[id]; if (S.cnJust === id) S.cnJust = ""; draw(r.connectors, id);
    });
  };
  const rows = (await api("/api/connectors")).connectors;
  Object.keys(CN_SIGN).forEach(k => { if (!cnBusy(k) && k !== at?.id) delete CN_SIGN[k]; });      // said once
  S.cnDraw = draw; draw(rows);
  const li = at && cnRow(at.id); if (!li) return;
  const show = () => { li.scrollIntoView({block: at.only ? "nearest" : "center"}); };
  requestAnimationFrame(show); show();
  if (!at.only) { li.classList.add("flash"); setTimeout(() => li.classList.remove("flash"), 1600); }
  const go = $("[data-go]", li), setup = $("[data-main][aria-expanded=false]", li);
  if (at.go && go && !cnBusy(at.id)) { go.focus({preventScroll: true}); cnStart(at.id); }
  else if (at.go && setup) { setup.focus({preventScroll: true}); setup.click(); }
  else $(".cnst .btn, [data-on], [data-go]:not([hidden]), .cnmore input, button", li)?.focus({preventScroll: true});
}
