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
  return `<button class="btn${open ? "" : " primary"}" data-main data-setup="${esc(c.id)}" aria-expanded="${open}" aria-controls="cg-${esc(c.id)}">${T(open ? "cg.hide" : "cg.setup")}</button>`;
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

// h: {act(body) -> reply, or throws; signIn(reply, id); draw(rows); say(text, class)} from the Directory page.
function cgBind(b, h) {
  const show = (id, on) => {
    S.cgOpen = on ? id : "";
    $$("form.cguide", b).forEach(f => f.hidden = f.dataset.cg !== S.cgOpen);
    $$("[data-setup]", b).forEach(x => {
      const o = x.dataset.setup === S.cgOpen; x.setAttribute("aria-expanded", o);
      if ("main" in x.dataset) { x.textContent = T(o ? "cg.hide" : "cg.setup"); x.classList.toggle("primary", !o); }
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
      try { const r = await h.act({action: "forget_client", id}); S.cgOpen = ""; h.draw(r.connectors); h.say(T("cg.forgotten"), "ok"); } catch (e) { say(cgSaid(e.message), "bad"); }
    });
    f.onsubmit = async e => {
      e.preventDefault();
      const val = {}; let empty = null;
      $$("[data-f]", f).forEach(i => { val[i.dataset.f] = i.value.trim(); const no = i.required && !i.value.trim(); i.toggleAttribute("aria-invalid", no); if (no) empty ||= i; });
      if (empty) { say(T("cg.fill", {field: $("span", empty.closest("label")).textContent}), "bad"); empty.focus(); return; }
      const go = $("button.primary", f); go.disabled = true; say(T("cg.checking"));
      const {address, ...fields} = val;
      try {
        const r = await h.act(site ? {action: "site", id, address, fields} : {action: "client", id, ...fields, localhost: !!code && code.textContent.includes("//localhost:")});
        if (!site) { say(""); h.signIn(r, id); return; }
        S.cgOpen = ""; S.connCache = r.connectors; h.draw(r.connectors);
        h.say(T("cg.connected", {name: r.connectors.find(c => c.id === id).name}), "ok");
      } catch (err) { say(cgSaid(err.message), "bad"); }
      finally { go.disabled = false; }
    };
  });
}

const cgSaid = t => TW("cg.srv.", t) ?? t;       // what the server said, in the language of the interface

/* ---------- Settings, Directory: every app meshpool can connect to ---------- */
async function renderConnectors(b, close, done) {
  if (!S.brandIcons) fetch("/brand/connectors.json").then(r => r.ok ? r.json() : {icons: {}}).then(j => {
    S.brandIcons = j.icons || {};
    document.querySelectorAll("#cnl > li").forEach(li => { const t = li.querySelector(".clogo"); if (t) t.outerHTML = connLogo({id: li.dataset.id, name: li.querySelector("b")?.textContent || ""}); });
  }).catch(() => { S.brandIcons = {}; });
  const cats = ["Connected", "Email and calendar", "Files and documents", "Projects and tasks", "Chat and meetings",
    "CRM and sales", "Marketing and web", "Design and content", "Finance and payments", "Market data and research",
    "Automation", "Developer tools", "Cloud and databases", "Yours"];
  const redirect = `${location.origin}/oauth/callback`;
  const say = (t, cls = "") => { RES("cnRes").className = "res " + cls; RES("cnRes").textContent = t; };
  const row = c => {
    const cat = c.connected ? "Connected" : c.custom ? "Yours" : c.category || "Yours";
    const btn = c.connected ? `<label class="chk" title="Chats can read from it but not change anything: its create, update, delete and send tools are left out"><input type="checkbox" data-ro="${esc(c.id)}" ${c.read_only ? "checked" : ""}> Read only</label><label class="switch" title="Use in new chats"><input type="checkbox" data-on="${esc(c.id)}" ${c.enabled ? "checked" : ""} aria-label="Use ${esc(c.name)}"><span></span></label><button class="btn" data-test="${esc(c.id)}">Test</button><button class="btn" data-off="${esc(c.id)}">${c.auth === "none" ? "Turn off" : "Disconnect"}</button>`
      : c.auth === "none" ? `<button class="btn primary" data-turnon="${esc(c.id)}">Turn on</button>`
      : cgAsks(c) ? cgButton(c)
      : c.auth === "oauth" ? `<button class="btn primary" data-go="${esc(c.id)}">${c.expired ? "Sign in again" : "Connect"}</button>`
      : c.auth === "device" ? `<button class="btn primary" data-msdev="${esc(c.id)}">Connect</button>`
      : c.auth === "terminal" ? `<button class="btn primary" data-terminal="${esc(c.id)}">Connect</button>` : "";
    return `<li data-id="${esc(c.id)}" data-cat="${esc(cat)}" data-text="${esc((c.name + " " + c.description + " " + (c.category || "") + " " + (c.keywords || "")).toLowerCase())}" data-name="${esc(c.name.toLowerCase())}">${connLogo(c)}<span class="tg"><b>${esc(c.name)}</b>${c.connected ? ` <span class="badge added">${c.auth === "none" ? "On" : "Connected"}</span>` : c.expired ? ` <span class="badge deleted">Sign in again</span>` : c.auth === "none" ? ` <span class="badge">No sign-in</span>` : ""}<small>${esc(c.description)}</small>
      ${c.id === "github" && !c.connected ? `<span class="row" style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">${c.can_sign_in ? `<button class="btn primary" data-ghdev="1">Sign in with GitHub</button>` : ""}<button class="btn ${c.can_sign_in ? "" : "primary"}" data-ghfound="1">Use the GitHub login on this computer</button><a class="btn" href="https://github.com/settings/tokens/new?scopes=repo,workflow,read:org&amp;description=meshpool" target="_blank" rel="noopener">Create a token</a></span>` : ""}
      ${c.auth === "token" && !c.connected ? `<span class="keyrow" style="margin-top:4px"><input type="password" data-tok="${esc(c.id)}" placeholder="Paste a token" autocomplete="off" spellcheck="false"><button class="btn" data-save="${esc(c.id)}">Save</button></span><small>${esc(c.token_help)}</small>` : ""}
      ${cgPanel(c)}</span>${btn}</li>`;
  };
  const filter = () => {
    const q = ($("#cnq")?.value || "").trim().toLowerCase(), cat = S.cnCat || "";
    const lis = $$("#cnl > li", b);
    lis.forEach(li => {
      const sc = q ? fuzzyScore(q, li.dataset.name || "", li.dataset.text) : 1;
      li.dataset.score = sc;
      li.hidden = sc <= 0 || (cat && li.dataset.cat !== cat);
    });
    if (q) lis.sort((x, z) => z.dataset.score - x.dataset.score).forEach(li => li.parentNode.appendChild(li));   // best match first
    $$("[data-cncat]", b).forEach(x => x.classList.toggle("primary", x.dataset.cncat === cat));
  };
  const signIn = (r, id) => {                       // poll until the browser sign-in finished
    if (r.needs_client) { S.cgOpen = r.needs_client; draw(r.connectors); $(`#cnl form[data-cg="${CSS.escape(r.needs_client)}"]`)?.scrollIntoView({block: "nearest"}); return; }
    RES("cnRes").className = "res"; RES("cnRes").innerHTML = `Finish signing in in the ${r.inapp ? "Browser panel" : "browser window"}. <a href="${esc(r.url)}" target="_blank" rel="noopener">Open the sign-in page again</a>`;
    const t0 = Date.now(), again = () => { const x = $(`[data-go="${CSS.escape(id)}"]`, b); if (x) { x.disabled = false; x.textContent = "Connect"; } };
    const tick = async () => {
      if (!$("#cnl")) return;
      const l = (await api("/api/connectors")).connectors, c = l.find(x => x.id === id);
      if (!c) return;
      if (c.connected) { S.cgOpen = ""; S.connCache = l; draw(l); say(T("cg.connected", {name: c.name}), "ok"); return; }
      if (c.signin_error) { again(); say(cgSaid(c.signin_error), "bad"); return; }
      if (Date.now() - t0 < 900000) setTimeout(tick, 2000); else { again(); say(T("cg.too_long", {name: c.name}), "bad"); }
    };
    setTimeout(tick, 2000);
  };
  const draw = rows => {
    const order = c => (c.connected ? 0 : 1);
    b.innerHTML = `${close}<h3>${T("set.connectors")}</h3><p class="lead">Connect the apps you work in. Every agent can then use them as tools. Sign-in happens between this computer and the app itself: meshpool keeps the access on this computer only and runs no server in between.</p>
      <div class="cnbar"><input id="cnq" placeholder="Search ${rows.length} apps" spellcheck="false" value="${esc(S.cnQ || "")}"><span class="cnchips"><button class="btn${S.cnCat ? "" : " primary"}" data-cncat="">All</button>${cats.filter(k => rows.some(c => (c.connected ? "Connected" : c.custom ? "Yours" : c.category) === k)).map(k => `<button class="btn" data-cncat="${esc(k)}">${esc(k)}</button>`).join("")}</span></div>
      <div class="res" id="cnRes"></div>
      <ul class="rows2" id="cnl">${[...rows].sort((x, z) => order(x) - order(z)).map(row).join("")}</ul>
      <h3 style="font-size:16px;margin:16px 0 4px">Add another app</h3><p class="lead" style="font-size:13px">Any app with a remote MCP server works. Paste its address; meshpool works out whether it needs nothing, a token or a browser sign-in. For a key that goes in another header, paste it as <code>Header-Name: value</code>.</p>
      <div class="cform"><input id="cxName" placeholder="Name" spellcheck="false"><input id="cxUrl" placeholder="https://mcp.example.com/mcp" spellcheck="false"><input id="cxTok" type="password" placeholder="${T('settings.token_optional')}" title="${T('settings.token_or_api_key')}" aria-label="${T('settings.token_or_api_key')}" autocomplete="off"><button class="btn primary" id="cxAdd">Add</button></div>
      <details style="margin-top:8px"><summary class="linkbtn" style="display:inline;padding-left:0">More options: your own sign-in client</summary><span class="keyrow" style="margin-top:4px"><input id="cxCid" placeholder="Client ID" autocomplete="off" spellcheck="false"><input id="cxSec" type="password" placeholder="Client secret" autocomplete="off" spellcheck="false"></span><small class="muted">For apps that only sign in apps they know. Redirect URL: <code>${esc(redirect)}</code></small></details>`;
    done();
    $("#cnq", b).oninput = () => { S.cnQ = $("#cnq", b).value; filter(); };   // b: drawn late, after another section opened, it is detached
    $$("[data-cncat]", b).forEach(x => x.onclick = () => { S.cnCat = x.dataset.cncat; filter(); });
    filter();
    $("#cxAdd").onclick = async () => {
      const url = $("#cxUrl").value.trim(); if (!url) { say("Paste the address of the app's MCP server first.", "bad"); $("#cxUrl").setAttribute("aria-invalid", "true"); $("#cxUrl").focus(); return; }
      $("#cxAdd").disabled = true; say("Checking the server...");
      const r = await act({action: "custom", name: $("#cxName").value.trim(), url, token: $("#cxTok").value.trim(), client_id: $("#cxCid").value.trim(), client_secret: $("#cxSec").value.trim()}); $("#cxAdd").disabled = false;
      if (!r) return;
      S.connCache = r.connectors; S.cnCat = ""; draw(r.connectors);
      if (r.url || r.needs_client) signIn(r, r.id); else say(r.message || "Added. New chats can use it.", "ok");
    };
    const act = async body => { try { const r = await post("/api/connectors", body); return r; } catch (e) { say(cgSaid(e.message), "bad"); return null; } };
    cgBind(b, {act: body => post("/api/connectors", body), signIn, draw, say});
    $$("[data-go]", b).forEach(x => x.onclick = async () => {
      x.disabled = true; x.textContent = "Opening sign-in...";
      const r = await act({action: "connect", id: x.dataset.go});
      if (!r) { x.disabled = false; x.textContent = "Connect"; return; }
      signIn(r, x.dataset.go);
    });
    $$("[data-turnon]", b).forEach(x => x.onclick = async () => {
      x.disabled = true;
      const r = await act({action: "enable", id: x.dataset.turnon, on: true}); if (!r) { x.disabled = false; return; }
      draw(r.connectors); say("Checking it...");
      const t = await act({action: "check", id: x.dataset.turnon}); if (t) say(t.ok ? `On: ${t.tools.length} tools. New chats can use it.` : t.error, t.ok ? "ok" : "bad");
    });
    $$("[data-test]", b).forEach(x => x.onclick = async () => {
      x.disabled = true; say("Testing...");
      const t = await act({action: "check", id: x.dataset.test}); x.disabled = false;
      if (t) say(t.ok ? `Works: ${t.tools.length} tools (${t.tools.slice(0, 6).join(", ")}${t.tools.length > 6 ? ", ..." : ""}).` : t.error, t.ok ? "ok" : "bad");
    });
    $("[data-ghfound]", b)?.addEventListener("click", async e => {
      e.target.disabled = true; RES("cnRes").className = "res"; RES("cnRes").textContent = "Looking for a GitHub login on this computer...";
      const r = await act({action: "github_found", id: "github"}); e.target.disabled = false;
      if (r) { S.connCache = r.connectors; draw(r.connectors); RES("cnRes").className = "res ok"; RES("cnRes").textContent = r.message; }
    });
    $("[data-ghdev]", b)?.addEventListener("click", async () => {
      const r = await act({action: "github_device", id: "github"}); if (!r) return;
      RES("cnRes").className = "res"; RES("cnRes").innerHTML = `Enter this code on GitHub: <b class="ucode">${esc(r.user_code)}</b> <a href="${esc(r.url)}" target="_blank" rel="noopener">Open github.com/login/device</a>`;
      const tick = async () => {
        if (!$("#cnl")) return;
        let q; try { q = await post("/api/connectors", {action: "github_poll", id: "github"}); } catch (e) { return; }
        if (q.status === "done") { S.connCache = q.connectors; draw(q.connectors); RES("cnRes").className = "res ok"; RES("cnRes").textContent = `Connected to GitHub${q.login ? " as " + q.login : ""}.`; return; }
        if (q.status === "failed") { RES("cnRes").className = "res bad"; RES("cnRes").textContent = q.error; return; }
        setTimeout(tick, (q.interval || r.interval || 5) * 1000);
      };
      setTimeout(tick, (r.interval || 5) * 1000);
    });
    $("[data-terminal]", b)?.addEventListener("click", async e => {
      e.target.disabled = true; say("Looking for the Bloomberg Terminal...");
      let r = await act({action: "terminal_connect", id: "bloomberg"});
      if (r && !r.ok && r.problem === "library") { say("Installing Bloomberg's API library (one time)..."); r = await act({action: "terminal_connect", id: "bloomberg", install: true}); }
      e.target.disabled = false; if (!r) return;
      S.connCache = r.connectors; draw(r.connectors);
      say(r.ok ? "Connected to your Bloomberg Terminal. New chats can read prices, fundamentals and estimates from it." : r.message, r.ok ? "ok" : "bad");
    });
    $("[data-msdev]", b)?.addEventListener("click", async e => {
      e.target.disabled = true; say("Starting the Microsoft sign-in...");
      const r = await act({action: "ms365_device", id: "microsoft-365"}); e.target.disabled = false; if (!r) return;
      RES("cnRes").className = "res"; RES("cnRes").innerHTML = `Enter this code on Microsoft's page: <b class="ucode">${esc(r.user_code)}</b> <a href="${esc(r.url)}" target="_blank" rel="noopener">Open the sign-in page</a>`;
      const tick = async () => {
        if (!$("#cnl")) return;
        let q; try { q = await post("/api/connectors", {action: "ms365_poll", id: "microsoft-365"}); } catch (err) { return; }
        if (q.status === "done") { S.connCache = q.connectors; draw(q.connectors); say("Connected to Microsoft 365. New chats can read your mail, calendar and files.", "ok"); return; }
        if (q.status === "failed") { say(q.error, "bad"); return; }
        setTimeout(tick, (q.interval || 3) * 1000);
      };
      setTimeout(tick, 3000);
    });
    $$("[data-save]", b).forEach(x => x.onclick = async () => { const v = $(`[data-tok="${x.dataset.save}"]`, b).value.trim(); if (!v) return; const r = await act({action: "token", id: x.dataset.save, token: v}); if (r) { S.connCache = r.connectors; draw(r.connectors); const t = await act({action: "check", id: x.dataset.save}); if (t) say(t.ok ? `Connected: ${t.tools.length} tools.` : t.error, t.ok ? "ok" : "bad"); } });
    $$("[data-on]", b).forEach(x => x.onchange = async () => { const r = await act({action: "enable", id: x.dataset.on, on: x.checked}); if (r) draw(r.connectors); });
    $$("[data-ro]", b).forEach(x => x.onchange = async () => { const r = await act({action: "read_only", id: x.dataset.ro, on: x.checked}); if (r) { draw(r.connectors); say(x.checked ? "Read only: new chats get only its read tools." : "New chats get all its tools again.", "ok"); } });
    $$("[data-off]", b).forEach(x => x.onclick = async () => { if (!await ask({title: "Disconnect this app?", text: rows.find(c => c.id === x.dataset.off)?.own_client ? T("cg.keeps_client") : "Chats stop using it. You can connect it again any time.", ok: "Disconnect", danger: true})) return; const r = await act({action: "disconnect", id: x.dataset.off}); if (r) draw(r.connectors); });
  };
  draw((await api("/api/connectors")).connectors);
}
