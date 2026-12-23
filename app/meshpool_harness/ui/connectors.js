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
    keys: [["Client ID", 34], ["Client secret", 62]].map(([n, y]) => t(16, y + 4, n) + `<rect class="f" x="16" y="${y + 8}" width="144" height="14" rx="4"/>` + [0, 1, 2, 3, 4, 5, 6].map(i => `<circle class="d" cx="${26 + i * 8}" cy="${y + 15}" r="1.8"/>`).join("") + `<rect class="p" x="142" y="${y + 11}" width="7" height="7" rx="1.5"/><rect class="p" x="145" y="${y + 13}" width="7" height="7" rx="1.5"/>`).join("").replaceAll("Client ID", "ID").replaceAll("Client secret", "Secret"),
  }[kind];
  return `<svg class="cgpic" viewBox="0 0 176 96" width="176" height="96" direction="ltr" aria-hidden="true"><rect class="w" x=".5" y=".5" width="175" height="95" rx="8"/><path class="b" d="M.5 20.5h175"/>${[10, 18, 26].map(x => `<circle class="d" cx="${x}" cy="10.5" r="2"/>`).join("")}${body}</svg>`;
}

const cgAsks = c => !c.connected && (c.auth === "site" || (c.needs_client && !c.own_client));   // nothing works before the set-up

function cgButton(c) {
  const open = S.cgOpen === c.id;
  return `<button class="btn primary" data-setup="${esc(c.id)}" aria-expanded="${open}" aria-controls="cg-${esc(c.id)}">${T(open ? "cg.hide" : "cg.setup")}</button>`;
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
      if (x.classList.contains("primary")) x.textContent = T(o ? "cg.hide" : "cg.setup");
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
