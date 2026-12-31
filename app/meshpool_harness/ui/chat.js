/* 0.0.10 in the chat: the memory sources chip under a reply, the "What the agent will see" X-ray, incognito chats,
   visible quality checks, the per-task receipt, next-step chips and the one insight card at turn end. Loaded after
   app.js and composer.js; it wraps applyEv and renderTop and adds two buttons to the composer bar.
   Everything here draws after a turn ends or on a click, never while a turn is running. */
"use strict";

/* ---------- composer: X-ray and incognito ---------- */
const inc010 = () => !!(S.cur ? S.cur.view?.incognito : S.draft.incognito);
window.cbar010 = function () {
  // the memory view and Incognito are in the + menu; a chip shows only while Incognito is on (polish brief, Phase 3)
  const ic = S.cur
    ? (inc010() ? `<span class="pill incog-pill" tabindex="0" role="note" aria-label="Incognito: meshpool does not remember anything from this chat" data-tip="Incognito: meshpool does not remember anything from this chat" data-tip-pos="above">${ICON.lock}<span class="lbl">Incognito</span></span>` : "")
    : !S.draft.incognito ? "" : `<button class="pill icon ${S.draft.incognito ? "on" : ""}" id="incogBtn" data-tip="${S.draft.incognito ? "Incognito is on: meshpool will not remember this chat. Click to turn it off." : "Turn on Incognito: meshpool will not remember anything from this chat"}" data-kbd="${MOD}⇧N" data-tip-pos="above" aria-pressed="${!!S.draft.incognito}" aria-label="${S.draft.incognito ? "Incognito is on: meshpool will not remember this chat. Click to turn it off." : "Turn on Incognito: meshpool will not remember anything from this chat"}">${ICON.lock}${S.draft.incognito ? `<span class="lbl">Incognito</span>` : ""}</button>`;
  return ic;
};
window.cbar010bind = function () {
  const x = $("#xrayBtn"), i = $("#incogBtn");                       // onclick: renderBar keeps these buttons
  if (x) x.onclick = e => xray010(e.currentTarget);
  if (i) i.onclick = () => setIncognito010(!S.draft.incognito);
};
function setIncognito010(on) {
  if (S.cur) return;
  S.draft.incognito = on; renderBar(); renderTop(); renderHero?.();
  toast(on ? "Incognito: nothing is remembered." : "Incognito is off.");
}
document.addEventListener("keydown", e => {
  if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.key.toLowerCase() === "n") { e.preventDefault(); newThread(); setIncognito010(true); }
}, true);
const _renderTop010 = renderTop;
renderTop = function () {
  _renderTop010.apply(this, arguments);
  const tb = $("#topbar"); if (!tb) return;
  tb.querySelector(".incog-tag")?.remove(); tb.querySelector(".nonet-tag")?.remove();
  if ((S.cur ? (S.cur.view?.no_internet || S.cur.view?.internet_off) : S.draft.noNet) && S.view !== "page" && S.view !== "project") { const t = document.createElement("span"); t.className = "nonet-tag"; t.textContent = "No internet"; t.title = "This chat never searches the web, opens web pages or uses online apps. Your messages still go to the AI service."; tb.insertBefore(t, tb.querySelector(".sp")); }
  if (inc010() && S.view !== "page" && S.view !== "project") { const t = document.createElement("span"); t.className = "incog-tag"; t.innerHTML = `${ICON.lock}Incognito`; t.title = "No memory is read or saved, and nothing is logged for suggestions or summaries."; tb.insertBefore(t, tb.querySelector(".sp")); }
};

/* ---------- X-ray ---------- */
function popAt(anchor, html, cls = "") {
  { const old = $(".mem-pop"); if (old) { if (old.close) old.close(); else old.remove(); } }
  const p = document.createElement("div"); p.className = "mem-pop " + cls; p.setAttribute("role", "dialog"); p.innerHTML = html; document.body.appendChild(p);
  const r = anchor.getBoundingClientRect();
  p.style.left = Math.max(8, Math.min(innerWidth - p.offsetWidth - 8, r.left)) + "px";
  const below = r.bottom + p.offsetHeight + 8 < innerHeight;
  p.style.top = (below ? r.bottom + 6 : Math.max(8, r.top - p.offsetHeight - 6)) + "px";
  const off = ev => { if (!p.contains(ev.target) && ev.target !== anchor && !anchor.contains(ev.target)) close(); };
  // Esc closes it from escClose (app.js), with everything else that Esc closes: one press, one thing. back: the keyboard goes to what opened it.
  const close = back => { const o = back && p.contains(document.activeElement) && (anchor.isConnected ? anchor : $("#input")); p.remove(); document.removeEventListener("mousedown", off, true); o?.focus?.({preventScroll: true}); };
  // only while still open: a popover replaced in the same tick is closed before this runs and must add nothing
  setTimeout(() => { if (p.isConnected) document.addEventListener("mousedown", off, true); }, 0);
  p.close = close; return p;
}
async function xray010(anchor) {
  const q = new URLSearchParams({chat: S.cur?.id || "", text: ($("#input").value || "").slice(0, 4000), project: S.cur?.view?.project_id || S.draft.pid || "", workdir: S.cur ? "" : (S.draft.project || ""), incognito: inc010() ? "1" : ""});
  let x; try { x = await api("/api/xray?" + q); } catch (e) { return toast(e.message); }
  const exclude = new Set([...(x.excluded || []).map(f => f.id), ...(S.cur ? [] : (S.draft.exclude || []))]);
  const draw = () => `<h4>What the agent sees</h4><p class="note">${esc(x.note)} ${x.incognito ? "Incognito: no memory." : x.memory_on ? "" : "Memory is off."}</p>
    ${x.sections.map(sec => `<div class="sec2">${esc(sec.title)}</div>${sec.facts.length ? sec.facts.map(f => `<label class="it"><span><input type="checkbox" data-leave="${esc(f.id)}" ${exclude.has(f.id) ? "" : "checked"}> ${esc(f.text)}<small>${esc(f.scope_label)}</small></span></label>`).join("") : `<details><summary class="note">Show</summary><pre>${esc(sec.text.length > 500 ? sec.text.slice(0, 500) + "…" : sec.text)}</pre></details>`}`).join("")}
    ${(x.excluded || []).length ? `<div class="sec2">Left out of this chat</div>${x.excluded.map(f => `<label class="it"><span><input type="checkbox" data-leave="${esc(f.id)}" ${exclude.has(f.id) ? "" : "checked"}> ${esc(f.text)}</span></label>`).join("")}` : ""}
    <p class="note" style="margin-top:8px">Untick to leave a fact out of this chat. <button class="linkbtn" id="xrMem">Open memory</button></p>`;
  const p = popAt(anchor, draw(), "xray");
  const bind = () => {
    $$("[data-leave]", p).forEach(c => c.onchange = async () => {
      c.checked ? exclude.delete(c.dataset.leave) : exclude.add(c.dataset.leave);
      if (S.cur) await post("/api/memory/exclude", {chat: S.cur.id, ids: [...exclude]}); else S.draft.exclude = [...exclude];
    });
    $("#xrMem", p)?.addEventListener("click", () => { p.close(); goPage("memory"); });
  };
  bind();
}

/* ---------- the independent check under a big task's reply: one line, the requirements open on click ---------- */
const revWord = i => T({met: "chat.check_met", not_met: "chat.check_not_met"}[i.status] || "chat.check_unverified");
const revRows = items => items.map(i => `<li class="${esc(i.status)}"><span class="rv-s">${esc(revWord(i))}</span> ${esc(i.requirement)}${i.evidence ? `<small>${esc(i.evidence)}</small>` : ""}</li>`).join("");
window.reviewCard010 = function (ev, add) {
  if (ev.forced) { checkLine010(ev.ask, ev); return null; }
  const v = ev.verdict || "error", items = ev.items || [], open = items.filter(i => i.status !== "met").length;
  const acc = {accept: "The reviewer would accept this as it is.", accept_with_notes: "The reviewer would accept this, with notes.", would_send_back: "The reviewer would send this back."}[ev.acceptance] || "";
  const meta = ev.secs ? `${fmtDur(ev.secs)} · ${(((ev.tokens?.in || 0) + (ev.tokens?.out || 0)) / 1000).toFixed(1)}k tokens` : "";
  const head = esc(String(ev.text || "Independent check").split("\n")[0]);
  const rows = revRows(items);
  const why = (ev.acceptance_reasons || []).map(r => `<p class="rv-why">${esc(r)}</p>`).join("");
  const fixBtn = !ev.rework && v !== "pass" && v !== "error" && open ? `<button class="btn sm" data-rv="fix">Ask the agent to fix these</button>` : "";
  const note = ev.rework ? `<p class="rv-why">Sending these back to the agent to fix.</p>` : v === "error" ? `<p class="rv-why">Nothing was blocked. This work was not independently checked.</p>` : "";
  const el = add(`<details class="rev010 rv-${esc(v)}"><summary>${v === "pass" ? ICON.check2 : ICON.warn}<span class="rv-t">${head}</span>${meta ? `<span class="rv-m">${esc(meta)}</span>` : ""}</summary>
    <div class="rv-body">${acc ? `<p class="rv-acc">${esc(acc)}</p>` : ""}${why}${note}${rows ? `<ul class="rv-list" aria-label="Requirements">${rows}</ul>` : ""}${fixBtn}</div></details>`, "note review");
  const b = el?.querySelector("[data-rv=fix]");
  if (b) b.onclick = () => askFix010(ev, items.filter(i => i.status !== "met"));
  return el;
};
// "Check this": one line under its answer: "Checking...", then the result, or why there is none.
function checkLine010(ask, ev) {
  const cur = S.cur; if (!cur) return;
  const feet = [...colEl().querySelectorAll(":scope > .turnfoot")], f = ask && feet.find(x => x.dataset.ask === String(ask)) || cur.lastFoot; if (!f) return;
  let d = f.parentElement?.querySelector(`:scope > .after010[data-for="${f.dataset.f010 || "-"}"] > .check010`);
  if (!d) { d = under010("", "check010", f); if (!d) return; d.setAttribute("role", "status"); }
  cur.overAt = ev ? Date.now() : Date.now() + 9e5;                  // this line says it: no "Working" line too
  if (!ev) { d.innerHTML = `<span class="ck-l">${esc(T("chat.checking"))}</span>`; d.dataset.state = "running"; return; }
  const items = ev.items || [], bad = ev.verdict === "error" || !ev.verdict, all = !bad && ev.verdict === "pass";
  const open = items.filter(i => i.status !== "met");
  const top = open.find(i => i.status === "not_met") || open[0], first = top ? `. ${revWord(top)}: ${top.requirement}` : "";
  const line = bad ? T("chat.check_failed", {why: ev.why_not ? T("chat.check_why_" + ev.why_not) : String(ev.error || "").replace(/\.$/, "") || T("chat.check_why_model")})
    : all ? T("chat.check_all", {n: ev.total}) : T("chat.check_some", {met: ev.met, n: ev.total}) + first;
  const icon = all ? ICON.check2 : ICON.warn;
  const rows = revRows(items);
  const why = (ev.acceptance_reasons || []).map(r => `<p class="rv-why">${esc(r)}</p>`).join("");
  d.dataset.state = bad ? "error" : all ? "pass" : "open";
  d.innerHTML = rows ? `<details class="chkline"><summary class="ck-l">${icon}<span>${esc(line)}</span></summary><div class="rv-body">${why}<ul class="rv-list" aria-label="${esc(T("chat.check_list"))}">${rows}</ul>${!all && open.length ? `<button class="btn sm" data-rv="fix">${esc(T("chat.check_fix"))}</button>` : ""}</div></details>`
    : `<span class="ck-l">${icon}<span>${esc(line)}</span></span>`;
  const b = $("[data-rv=fix]", d); if (b) b.onclick = () => askFix010(ev, open);
}
window.checkStart010 = ask => checkLine010(ask, null);
function askFix010(ev, open) {
  const list = (k, x) => x.length ? T(k) + "\n- " + x.join("\n- ") + "\n\n" : "";      // the person's own message: in their language, no tag of meshpool's
  $("#input").value = list("chat.check_todo", open.map(i => i.requirement + (i.evidence ? ` (${i.evidence})` : ""))) + list("chat.check_how", ev.fix || []) + T("chat.check_then");
  sendNow(false);
}
async function checkThis010(btn) {
  const cur = S.cur, ask = btn.closest(".turnfoot")?.dataset.ask || "";
  if (!cur || btn.getAttribute("aria-disabled") === "true") return;
  if (cur.busy || cfg().busy) return toast(T("chat.check_wait"));
  btn.setAttribute("aria-disabled", "true"); checkLine010(ask, null);         // not disabled: the keyboard would lose its place
  try { await post(`/api/agent/${cur.id}/grade`, {ask: +ask || 0}); if (S.cur === cur) { clearTimeout(cur.pollT); poll(); } }
  catch (e) { if (S.cur === cur) checkLine010(ask, {verdict: "error", why_not: /busy/.test(e.message) ? "busy" : "", error: e.message}); }
  btn.removeAttribute("aria-disabled");
}

/* ---------- the receipt line: time, cost, model ----------
   Drawn from the receipt's own fields the way receipts.py line() writes it now, so a chat saved by an older version
   reads the same: "3 min 45 s · <$0.01 · DeepSeek V4.1 Flash, chosen for documents". The saved text is the fallback. */
function receiptBits010(ev, withWho = true) {
  if (!("secs" in ev) && !("model" in ev)) return String(ev.text || "").split(" · ").filter(b => withWho || !/chosen for|^(Codex|Claude|Gemini|OpenCode|OpenHands|Pi|meshpool [Cc]ode)\b| on [A-Z]/.test(b));
  const bits = [], unp = Number(ev.unpriced_calls) || 0, tok = (Number(ev.tokens_in) || 0) + (Number(ev.tokens_out) || 0);
  if (ev.secs != null) bits.push(fmtDur(ev.secs));
  if (ev.cost != null) bits.push(fmtCost(ev.cost) + (unp ? ` + ${unp} unpriced call${unp === 1 ? "" : "s"}` : ""));
  else if (unp) bits.push("cost not known (unpriced model)");
  else if (tok) bits.push(`${tok >= 1000 ? (tok / 1000).toFixed(1) + "k" : tok} tokens, cost not measured`);
  const rv = String(ev.text || "").split(" · ").find(b => b.startsWith("checked independently: "));
  if (rv) bits.push(rv);
  const own = /^meshpool/i.test(String(ev.harness || ev.harness_name || ""));
  const who = [own ? "" : lowBrand(ev.harness_name || ""), ev.model ? modelName(ev.model) : ""].filter(Boolean).join(" on ");
  const why = String(ev.text || "").match(/, (chosen for [^·]+|[^,·]+)$/);
  const whyText = why && ev.reason && !/\b(code|chat|work|cowork) mode\b/i.test(why[1]) ? ", " + why[1].trim() : "";   // "code mode" is the router's note, not for people
  if (who && withWho) bits.push(who + whyText);
  return bits;
}

/* ---------- events after a turn ---------- */
const seen010 = new Set();
function foot010() { return S.cur?.lastFoot || null; }
function under010(html, cls, f = foot010()) {
  if (!f) return null;
  let box = f.parentElement?.querySelector(`:scope > .after010[data-for="${f.dataset.f010 || (f.dataset.f010 = String(Math.random()).slice(2))}"]`);
  if (!box) {
    box = document.createElement("div"); box.className = "after010"; box.dataset.for = f.dataset.f010;
    const miss = f.nextElementSibling;           // a chat drawn from its saved events must look as it did when the reply ended
    (miss?.classList.contains("pvmiss") ? miss : f).after(box);
  }
  const d = document.createElement("div"); d.className = cls; d.innerHTML = html; box.appendChild(d); return d;
}
// "1 thing to confirm in plan.xlsx", in the language of the page (a chat in French keeps its French words)
function askLine010(ev) {
  const g = ev.confirm, n = g.reduce((k, x) => k + (x.n || 0), 0);
  if (g[0].lang === "fr" && ev.count) return ev.count;
  return T(g.length > 1 ? "chk.confirm_files" : n === 1 ? "chk.confirm_one" : "chk.confirm", {n, k: g.length, file: ltr(g[0].file)});
}
function askHtml010(g) {
  const say = s => esc(s).replace(/`([^`]+)`/g, '<code dir="ltr">$1</code>');
  const dir = `dir="${g.lang === "ar" ? "rtl" : "ltr"}"`;         // the language of the chat: a sentence starts with a cell, which says nothing of its direction
  const p = s => `<p class="chkq" ${dir}>${say(s)}</p>`;
  return (g.points?.length ? `${p(g.lead)}<ul class="chkq" ${dir}>${g.points.map(x => `<li>${say(x)}</li>`).join("")}</ul>` : "") + (g.lines || []).map(p).join("");
}
function ev010(ev) {
  if (!S.cur) return;
  if (ev.type === "user" && !ev.steer) { $$(".after010 .chips010").forEach(c => c.remove()); return; }   // next-step chips expire on the next message
  if (ev.type === "check") {
    // With the steps of this turn. After its end no group is opened for it: the line under the reply says it, and the group came and went (gate 13).
    let g = S.cur.group?.isConnected || S.cur.stage?.contains(S.cur.group) ? S.cur.group : colEl().lastElementChild;
    while (g && !g.matches(".work")) g = g.matches(".msg-user:not(.steer)") ? null : g.previousElementSibling;
    const r = g && $(".rows", g); if (!r) return;
    const d = document.createElement("div"); d.className = "chk010 " + (ev.ok ? "ok" : "bad"); d.innerHTML = `${ev.ok ? ICON.check : ICON.warn}<span>${esc(ev.text)}</span>`; r.appendChild(d); return;
  }
  if (ev.type === "checks_line") {
    const c = S.cur;
    // U2: a chat saved by 0.0.23 also has "Checked · none of the steps worked": the warning on the answer says it
    if (ev.warn && !ev.confirm && /none of the steps worked/i.test(ev.text || "") && c.lastAi?.previousElementSibling?.classList.contains("stepwarn")) return;
    if (ev.look && c.lastAi && c.lastAi.isConnected && c.lastText && c.lastText.includes(ev.look)) {
      const t = c.lastText.replace(ev.look, "").replace(/\n{3,}/g, "\n\n").trim();
      mdRender(c.lastAi, t); c.lastText = t;
    }
    // a later check found something (MP-04): the line it replaces goes, so the footer never says both
    if (ev.update) { const f = foot010(); const box = f && f.parentElement?.querySelector(`:scope > .after010[data-for="${f.dataset.f010}"]`); box?.querySelectorAll(":scope > .chkwrap").forEach(n => n.remove()); }
    if (ev.warn && S.cur && S.cur.ready && typeof announce === "function") announce(ev.text);   // a warning is said, not only shown
    // "Checked · all good": a short muted line in the footer; what was looked at and found is in the fold
    const asks = ev.confirm || [], head = asks.length ? ev.head : ev.text, mark = ev.warn ? ICON.warn : ICON.check2;
    let openChk = ev.warn || /not checked|to look at/i.test(head || "");   // M37: a warning shows its reason without a click; "all good" stays one quiet line
    if (asks.length && document.body.classList.contains("calm")) openChk = false;      // Chat mode shows the count alone: the reason isn't in view there, so nothing opens by itself
    // What is only unusual in a workbook, and the answer doesn't speak of: a count that opens to the sentences. In every mode, so with no names of checks in Chat mode (.chkrest).
    const top = asks.length ? `${head ? `<span class="chkrest">${mark}${esc(chkSay(head))} ·</span>` : ""}<span class="chkask">${esc(askLine010(ev))}${ICON.chev}</span>` : `<span>${esc(chkSay(head))}</span>`;
    under010(`<details class="chkline${ev.warn ? " warn" : ""}"${openChk ? " open" : ""}><summary>${asks.length ? "" : mark}${top}</summary>${asks.map(askHtml010).join("")}<div class="chkrest">${ev.summary && ev.summary !== head ? `<p class="chksum">${esc(chkSay(ev.summary))}</p>` : ""}<ul>${(ev.items || []).map(i => `<li>${esc(i.text || i.label || i)}</li>`).join("")}</ul>${(ev.details || []).length ? `<p class="chkdet">Did not pass:</p><ul class="chkdet">${ev.details.map(d => `<li>${esc(d)}</li>`).join("")}</ul>` : ""}</div></details>`, asks.length ? "chkwrap keep" : "chkwrap"); return;
  }
  if (ev.type === "deck_preview") { deckResult010(ev); return; }    // the result card (below)
  if (ev.type === "task_receipt") {
    // "cost not known (unpriced model)" on every reply said nothing new: it moves to the line's tooltip.
    const chat = chatMode();      // Chat mode: no engine or router names in the footer; the model is in the fold
    const bits = receiptBits010(ev, !chat), unk = bits.some(b => /^cost not known/.test(b)), unm = bits.some(b => /cost not measured$/.test(b));
    const tip = [unk ? "The cost is not known: this model has no price list." : unm ? T("turn.cost_not_recorded") : Number(ev.unpriced_calls) > 0 ? T("turn.cost_some_unpriced") : "", chat || /scores?\s*[{:]/i.test(ev.reason || "") ? "" : ev.reason || ""].filter(Boolean).join(" ");
    const line = esc(bits.filter(b => !/^cost not known/.test(b)).join(" · ")), mdl = chat && ev.model ? modelName(ev.model) : "";
    under010(mdl ? `<details class="rcfold"><summary title="${esc(tip)}">${line}</summary><div>Model: ${esc(mdl)}</div></details>` : `<span title="${esc(tip)}">${line}</span>`, "rcpt010"); return;
  }
  if (ev.type === "insight" && ev.card) {
    insightUnder010(ev.card);
    const ns = Object.assign({suggest: false}, store("notify") || {});
    if (ev.card.type !== "followup" && ns.suggest && document.hidden) {        // only if the user allowed it, and Meshpool is not in view
      post("/api/insights/os", {}).then(r => { if (r && r.card) post("/api/notify", {title: "meshpool", body: r.card.title}).catch(() => {}); }).catch(() => {});
    }
    return;
  }
  if (ev.type === "turn_end") {
    sources010();
    if (S.cur && S.cur.ready && !ev.synthetic && typeof announce === "function") announce(T("chat.finished"));
    // the Plan tip: once, in a Code chat, after its first reply, and never again once it is dismissed or used
    if (S.mode === "code" && S.cur && S.cur.ready && !ev.synthetic && !(store("tips_off") || []).includes("plan"))
      insightCard010({id: "tip-plan", title: "Tip:", body: "for bigger changes, turn on Plan first in the plus menu. meshpool shows its plan before it edits anything.", action: {label: "Try it"},
        local: () => { setPlan(true); store("tips_off", [...(store("tips_off") || []), "plan"]); }});
  }
}
// Next steps: under the last answer only, never under a stopped or failed turn.
function lastGood010(f) {
  if (f.dataset.turn && +f.dataset.turn !== S.cur.turn || S.cur.failedTurn) return false;
  for (let x = f.previousElementSibling; x && !(x.classList.contains("msg-user") && !x.classList.contains("steer")); x = x.previousElementSibling) if (x.matches(".note.bad, .note[data-stopped]")) return false;
  return true;
}
const NEXT_STEPS = new Set(["notes", "memo", "sens", "chart", "onepager", "cover", "verify", "tests", "pr"]);     // insights.py FOLLOWUPS, in the words of the interface
function insightUnder010(c) {
  if (c.type === "followup") {            // one card per chip: they share one row under the reply
    const f = foot010(); if (!f || !lastGood010(f)) return;
    const box = under010("", "chips010 schips"); if (!box) return;
    const row = box.parentElement.querySelector(".chips010") || box;
    const used = (S.cur.usedChips ||= new Set()), known = NEXT_STEPS.has(c.action?.payload?.chip) && c.action.payload.chip,
      label = known ? T(`nextstep.${known}`) : c.action?.label || c.title;
    if (used.has(label)) { if (!row.children.length) box.parentElement?.remove(); return; }       // already used: it does not come back
    const b = document.createElement("button"); b.className = "schip"; b.textContent = label;
    b.onclick = () => {
      used.add(label); b.remove(); if (!$(".schip", row)) (row.closest(".after010 > .chips010") || row).remove();     // a used chip goes at once
      post("/api/insights/act", {id: c.id, event: "accepted"}).catch(() => {}); $("#input").value = known ? T(`nextstep.${known}_ask`) : c.action?.payload?.text || label; sendNow(false); };
    row.appendChild(b);
    if (S.cur.ready && !S.cur.stage) post("/api/insights/act", {id: c.id, event: "shown"}).catch(() => {});     // not again when a chat is reopened
    return;
  }
  insightCard010(c);
}
/* A suggestion is one quiet line above the composer: what it is, one button, a way to dismiss. One at a time. */
const nudgeQ010 = [];
// Tips are rare: never on a fresh page (before the first message), one at a time, and one that was dismissed is gone for
// good. Dismissing or using one also drops the rest of the queue for this visit.
const nudgeOff010 = () => store("nudge_off") || [];
const isTip010 = c => c.type === "tip" || String(c.id || "").startsWith("tip-");
function insightCard010(c) {
  if (!S.cur || nudgeOff010().includes(String(c.id))) return;
  if (isTip010(c) && capOn("tips") === false) return;          // Settings, "Show tips", is off
  if (nudgeQ010.some(x => x.id === c.id) || $(`.nudge010[data-id="${CSS.escape(String(c.id))}"]`)) return;
  nudgeQ010.push(c); nextNudge010();
}
function nextNudge010() {
  if ($(".nudge010") || !nudgeQ010.length) return;
  if (S.cur && S.cur.busy) { clearTimeout(nextNudge010.t); nextNudge010.t = setTimeout(nextNudge010, 1500); return; }   // never while a turn runs
  const wrap = $(".composer-wrap"); if (!wrap) return;
  const c = nudgeQ010.shift();
  const el = document.createElement("div"); el.className = "nudge010"; el.dataset.id = c.id; el.setAttribute("role", "status");
  el.innerHTML = `<span class="n-t" title="${esc(c.body || "")}"><b>${esc(c.title)}</b> <span class="n-b">${esc(c.body || "")}</span></span><button class="btn primary sm" data-ic="accepted">${esc(c.action?.label || "Do it")}</button>${isTip010(c) ? `<button class="linkbtn n-never" data-ic="never">Never show tips</button>` : ""}<button class="iconbtn" data-ic="more" aria-label="More" aria-haspopup="menu">${ICON.more}</button><button class="iconbtn" data-ic="dismissed" aria-label="Dismiss">${ICON.x}</button>`;
  wrap.insertBefore(el, $("#sugg", wrap) || $("#composer", wrap));   // in the flow above the box: it never covers the chat
  if (!c.local) post("/api/insights/act", {id: c.id, event: "shown"}).catch(() => {});
  const done = () => { el.remove(); nudgeQ010.length = 0; store("nudge_off", [...new Set([...nudgeOff010(), String(c.id)])].slice(-200)); };
  el.addEventListener("click", async e => {
    const b = e.target.closest("[data-ic]"); if (!b) return;
    const event = b.dataset.ic;
    if (event === "never") {                // turns the Settings switch off: no tip card shows again, here or in the terminal
      done();
      // off on this page at once: a tip that arrives while the setting is being saved is not drawn either
      S.caps = (S.caps || []).map(f => f.id === "tips" ? Object.assign({}, f, {on: false}) : f);
      try { const r = await post("/api/capabilities", {id: "tips", on: false}); if (r?.features) S.caps = r.features; } catch (err) { /* the save failed: tips stay off on this page */ }
      toast("Tips are off. You can turn them back on in Settings, under Features.", 7000);
      return;
    }
    if (event === "more") {
      return ctxMenu({type: "click", currentTarget: b}, [
        {label: "Why this?", fn: () => whyPop010(b, c)},
        {label: "Not now", fn: async () => { done(); await post("/api/insights/act", {id: c.id, event: "dismissed"}).catch(() => {}); }},
        {label: "Show me less like this", fn: async () => { done(); const r = await post("/api/insights/act", {id: c.id, event: "muted"}).catch(() => null); toast("Okay, fewer like this.", 7000, {label: "Undo", fn: () => post("/api/insights/settings", {action: "undo_mute", id: r?.mute?.id}).catch(() => {})}); }}]);
    }
    done();
    if (c.local) { if (event === "accepted") c.local(); return; }
    let r = null;
    try { r = await post("/api/insights/act", {id: c.id, event}); } catch (err) { /* the card is gone either way */ }
    if (event === "accepted") runInsightAction(r?.action || c.action, {card: c});
  });
}
function whyPop010(anchor, c) {
  const ev = c.evidence || [];
  const p = popAt(anchor, `<h4>${esc(c.title)}</h4><p class="note">${esc(c.body || "")}</p>${ev.map(x => `<div class="it"><span>${esc(x.text)}</span>${x.chat_id ? `<button class="linkbtn" data-ichat="${esc(x.chat_id)}">Open</button>` : ""}</div>`).join("")}`, "why");
  p.onclick = e => { const b = e.target.closest("[data-ichat]"); if (b) { p.close(); openThread(b.dataset.ichat); } };
}
window.insightCard010 = insightCard010;

/* What clicking a card's action does. Each one opens a prefilled form or a draft first; nothing changes until the
   person confirms, and every result has an Undo or a way back. */
window.runInsightAction = async function (a, ctx) {
  if (!a) return;
  const p = a.payload || {};
  const kind = {draft_skill: "skill", make_project: "project", new_chat: "rerun", set_default: "route", teach_accept: "teach"}[a.kind] || a.kind;
  if (kind === "schedule") {                     // the form opens prefilled; nothing is saved until Create task
    const v = await taskDialog({name: p.name || "", prompt: p.prompt || "", when: p.when || "daily", time: p.time || "09:00", day: p.day || "mon", minutes: p.minutes || 60, only_on_change: p.only_on_change !== false, kind: p.kind, folder: p.folder});
    if (v && await taskSave(v)) { toast("Task created.", 8000, {label: "Open", fn: () => goPage("scheduled")}); }
    return;
  }
  if (kind === "project") {
    const r = await post("/api/pj", {name: p.name || "New project", description: "", instructions: p.instructions || ""}).catch(e => toast(e.message));
    if (r?.id) {
      S.pj = (await api("/api/pj")).projects; renderSide();
      toast(`Project "${r.name}" is ready.${(p.files || []).length ? " Add its files from the project page." : ""}`, 9000, {label: "Open", fn: () => openProject(r.id)});
    }
    return;
  }
  if (kind === "connect") return openSettings("connectors");
  if (kind === "remember") return toast("Added to \"meshpool thinks\" on the memory page. Nothing is remembered until you say yes.", 9000, {label: "Review", fn: () => goPage("memory")});
  if (kind === "rerun") { newThread(); $("#input").value = p.prompt || ""; $("#input").focus(); if ((p.files || []).length) toast("Attach the new file with +."); return; }
  if (kind === "send") { $("#input").value = p.text || ""; return sendNow(false); }
  if (kind === "route") return openSettings("models");
  if (kind === "skill") {
    let d; try { d = await post("/api/insights/draft-skill", p); } catch (e) { return toast(e.message); }
    const sc = document.createElement("div"); sc.className = "scrim dlg-scrim";
    sc.innerHTML = `<div class="dlg" role="dialog" aria-modal="true" aria-label="Review the skill" style="width:min(640px,94vw)"><h3>Review this skill</h3><p>Drafted from ${d.evidence.length} of your chats. Edit it, then save. It is used only when its description matches.</p><input id="skN" value="${esc(d.name)}" aria-label="Skill name"><textarea id="skB" rows="12" style="width:100%;margin-top:8px">${esc(d.body)}</textarea><div class="row"><button class="btn" data-a="0">Cancel</button><button class="btn primary" data-a="1">Save skill</button></div></div>`;
    document.body.appendChild(sc);
    sc.addEventListener("click", async e => { const b = e.target.closest("[data-a]"); if (e.target === sc || b?.dataset.a === "0") return sc.remove(); if (!b) return;
      try { await post("/api/skills", {action: "create", name: $("#skN", sc).value, description: d.description, body: $("#skB", sc).value}); sc.remove(); toast("Skill saved.", 8000, {label: "Open skills", fn: () => openSettings("skills")}); } catch (err) { toast(err.message); } });
    return;
  }
  if (kind === "teach") {
    const r = await post("/api/insights/accept", {action: a, card: ctx?.card}).catch(e => toast(e.message));
    if (r) toast("Saved as your defaults. See them in memory.", 8000, {label: "Open memory", fn: () => goPage("memory")});
    return;
  }
  toast("Done.");
};

/* ---------- the memory sources chip ---------- */
const srcCache010 = {};
async function sources010() {
  const id = S.cur?.id, foot = foot010(); if (!id || !foot || foot.dataset.src010) return;
  foot.dataset.src010 = "1";
  let r = srcCache010[id];
  if (!r || Date.now() - r.t > 5000) { try { r = srcCache010[id] = {t: Date.now(), d: await api("/api/memory/sources?chat=" + encodeURIComponent(id))}; } catch (e) { return; } }
  const n = r.d.facts.length; if (!n) return;
  const b = document.createElement("button"); b.className = "mem-srcchip"; b.innerHTML = `${ICON.brain}${n} memor${n === 1 ? "y" : "ies"}`; b.setAttribute("aria-haspopup", "dialog");
  b.title = r.d.wording; foot.appendChild(b);
  b.onclick = () => srcPop010(b, id);
}
async function srcPop010(anchor, id) {
  let d; try { d = await api("/api/memory/sources?chat=" + encodeURIComponent(id)); } catch (e) { return toast(e.message); }
  const draw = () => `<h4>${d.facts.length} memor${d.facts.length === 1 ? "y" : "ies"} given</h4><p class="note">${esc(d.wording)}</p>${d.facts.map(f => `<div class="it" data-id="${esc(f.id)}"><span>${esc(f.text)}<small>${esc(f.scope_label)} · ${esc(f.source.text)}</small></span><span class="mem-btns"><button class="linkbtn" data-sedit="${esc(f.id)}">Edit</button><button class="linkbtn" data-swrong="${esc(f.id)}">Wrong</button></span></div>`).join("")}<p class="note" style="margin-top:8px"><button class="linkbtn" data-sopen="1">Open memory</button></p>`;
  const p = popAt(anchor, draw(), "src");
  p.onclick = async e => {
    const t = e.target.closest("button"); if (!t) return; const D = t.dataset;
    if (D.sopen) { p.close(); return goPage("memory"); }
    if (D.sedit) { const f = d.facts.find(x => x.id === D.sedit); p.close(); const v = await ask({title: "Edit this memory", value: f.text, ok: "Save"}); if (v) { await post("/api/memory", {action: "edit", id: f.id, text: v}); toast("Saved."); } return; }
    if (D.swrong) { await post("/api/memory", {action: "wrong", id: D.swrong}); toast("Archived.", 7000, {label: "Undo", fn: () => post("/api/memory", {action: "unarchive", id: D.swrong})}); p.close(); delete srcCache010[id]; }
  };
}

/* ---------- wrap the event handler ---------- */
const _applyEv010 = applyEv;
applyEv = function (ev) { const r = _applyEv010.apply(this, arguments); try { ev010(ev); } catch (e) { /* never break the transcript */ } return r; };

/* "Noted for next time" gets an Undo: the status event carries the fact ids. */
const _status010 = new MutationObserver(ms => {
  const seen = new Set();                         // look only at what was just added, not at every note in a long chat
  for (const m of ms) for (const a of m.addedNodes) if (a.nodeType === 1) { if (a.matches?.(".note")) seen.add(a); a.querySelectorAll?.(".note:not([data-u010])").forEach(x => seen.add(x)); }
  seen.forEach(n => {
    if (n.dataset.u010) return;
    if (!n.dataset.undo && !/^Noted for next time/.test(n.textContent)) return;
    n.dataset.u010 = "1";
    const ids = n.dataset.undo ? JSON.parse(n.dataset.undo) : null; if (!ids) return;
    const b = document.createElement("button"); b.className = "linkbtn"; b.textContent = T("chat.undo"); b.style.marginInlineStart = "8px";
    b.onclick = async () => { await post("/api/memory", {action: "undo_noted", ids}); b.remove(); n.textContent += " " + T("note.undone"); };
    n.appendChild(b);
  });
});
window.addEventListener("load", () => { const c = $("#col"); if (c) _status010.observe(c, {childList: true, subtree: true}); });

/* ---------- one-line chat summaries on sidebar hover ---------- */
window.SUMM010 = {};
async function loadSummaries010() {
  try { SUMM010 = (await api("/api/summaries/chats")).summaries || {}; } catch (e) { return; }
  document.querySelectorAll(".th[data-id]").forEach(li => {
    const sm = SUMM010[li.dataset.id];
    if (sm && !li.dataset.sm) { li.dataset.sm = "1"; li.title = (li.title ? li.title + "\n" : "") + sm; }
  });
}
window.addEventListener("load", () => setTimeout(loadSummaries010, 2500));
setInterval(() => { if (document.visibilityState === "visible") loadSummaries010(); }, 60000);

/* ---------- at chat open: at most one quiet suggestion for this chat ---------- */
const _openThread010 = openThread;
openThread = function (id, fresh) {
  const r = _openThread010.apply(this, arguments);
  if (!fresh) setTimeout(async () => {
    try {
      const d = await api("/api/insights?where=chat:" + encodeURIComponent(id));
      const c = (d.cards || []).find(x => x.type !== "followup");
      if (c && S.cur && S.cur.id === id) insightCard010(c);
    } catch (e) { /* no suggestion is fine */ }
  }, 1500);
  return r;
};


/* ---------- under every reply: copy, try again, thumbs. Edit on your own message rewinds to that point. ---------- */
function feedback010(outcome, n) { if (S.cur) post("/api/receipt/feedback", {chat: S.cur.id, outcome, turn: n}).catch(() => {}); }
function acts010(n, text, ei) {
  const f = foot010(); if (!f || f.dataset.acts010) return; f.dataset.acts010 = "1";
  const said = S.cur && answerText(S.cur);
  const w = document.createElement("span"); w.className = "racts010";
  // A turn that ended in an error, with no reply: Try again is the one useful action (nothing to copy, check or rate).
  let bad = false; for (let x = f.previousElementSibling; x && !x.classList.contains("msg-user"); x = x.previousElementSibling) if (x.matches(".note.bad")) bad = true;
  if (bad && !text) w.innerHTML = `<button class="iconbtn" data-ra="retry" data-tip="${T("chat.try_again")}" data-tip-pos="above" aria-label="${T("chat.try_again")}">${ICON.refresh}</button>`;
  else w.innerHTML = `<button class="iconbtn" data-ra="copy" data-tip="${T("chat.copy_reply")}" data-tip-pos="above" aria-label="${T("chat.copy_reply")}">${ICON.copy}</button>${readHTML()}<button class="iconbtn" data-ra="check" data-tip="${T("chat.check_this")}" data-tip-pos="above" aria-label="${T("chat.check_this_label")}">${ICON.check2}</button><button class="iconbtn" data-ra="retry" data-tip="${T("chat.try_again")}" data-tip-pos="above" aria-label="${T("chat.try_again")}">${ICON.refresh}</button><button class="iconbtn" data-ra="up" data-tip="${T("chat.good")}" data-tip-pos="above" aria-label="${T("chat.good")}" aria-pressed="false">${ICON.good}</button><button class="iconbtn" data-ra="down" data-tip="${T("chat.not_good")}" data-tip-pos="above" aria-label="${T("chat.not_good")}" aria-pressed="false">${ICON.poor}</button><button class="iconbtn" data-ra="more" data-tip="${T("shell.more")}" data-tip-pos="above" aria-label="${T("shell.more")}" aria-haspopup="menu">${ICON.more}</button>`;
  f.appendChild(w);
  const older = (S.cur?.view?.versions || {})[String(n)] || [];
  const body = S.cur?.lastAi;
  const parts = body && said && said !== S.cur.lastText;                                  // an answer in several parts is copied whole
  let source = () => (parts ? said : body && S.cur?.lastAi === body && S.cur.lastText) || text || "", old = false;      // the Markdown of the answer that is shown
  const drawn = () => { if (!parts || old) return body; const d = document.createElement("div"); d.className = "msg-ai"; mdRender(d, said); return d; };
  if (older.length && body && text) {                // Try again kept the earlier answers: page through them
    const all = [...older, text]; let at = all.length - 1;
    const v = document.createElement("span"); v.className = "ver010";
    v.innerHTML = `<button class="iconbtn" data-vv="-1" aria-label="${T("chat.answer_before")}">‹</button><span class="vn" title="${T("chat.answers_tip")}"></span><button class="iconbtn" data-vv="1" aria-label="${T("chat.answer_after")}">›</button>`;
    const show = () => { $(".vn", v).textContent = `${at + 1}/${all.length}`; mdRender(body, all[at]); old = at < all.length - 1; body.classList.toggle("oldver", old); };
    v.onclick = e => { const b = e.target.closest("[data-vv]"); if (!b) return; at = Math.max(0, Math.min(all.length - 1, at + +b.dataset.vv)); show(); };
    const newest = source; source = () => at < all.length - 1 ? all[at] : newest();
    w.prepend(v); $(".vn", v).textContent = `${all.length}/${all.length}`;
  }
  w.onclick = async e => {
    const b = e.target.closest("[data-ra]"); if (!b) return;
    if (b.dataset.ra === "copy") return copyReply(drawn(), source());
    if (b.dataset.ra === "read") return readAloud(b, text);
    if (b.dataset.ra === "more") return ctxMenu({type: "click", currentTarget: b}, [
      {label: T("chat.copy_reply"), icon: ICON.copy, fn: () => copyReply(drawn(), source())},
      {label: T("shell.copy_markdown"), icon: ICON.codebr, fn: () => copyMarkdown(source())}]);
    if (b.dataset.ra === "retry") return retry010(ei, n);
    if (b.dataset.ra === "check") return checkThis010(b);
    const on = b.getAttribute("aria-pressed") !== "true";
    $$("[data-ra=up],[data-ra=down]", w).forEach(x => { x.setAttribute("aria-pressed", "false"); x.classList.remove("on"); });
    if (!on) return;
    b.setAttribute("aria-pressed", "true"); b.classList.add("on"); feedback010(b.dataset.ra, n);
    if (b.dataset.ra === "up") return toast(T("chat.thanks"), 2500);
    toast(T("chat.thanks_down"), 3500); $("#input")?.focus({preventScroll: true});       // what to change is typed here; a draft stays
  };
}
// Edit and Try again go back to just before one of your messages, found by its event number (the server maps it to the
// message and to its checkpoint). Never by a count of messages on the page: checkpoint numbers keep growing and are not
// reused after an Undo, and steer messages get turns of their own, so a count names the wrong turn.
async function rewind010(ei) {
  const cur = S.cur;
  const r = await post(`/api/agent/${cur.id}/rewind`, {event_index: ei, files: true, since: 1e9});
  if (r.forked) { await loadThreads(); openThread(r.forked); return r; }
  S.pinned = true;                              // the chat ends here now
  renderBranch(true); clearTimeout(cur.pollT); resetChat(cur); await poll(); panelFresh();
  return r;
}
const userEv010 = ei => typeof ei === "number" && threadLog().find(e => e.type === "user" && !e.steer && e.i === ei) || null;
// The message goes again in place of the old one, with its files and pictures. What is typed or attached in the box
// below stays there. A picture the chat no longer has: nothing is sent, and the message waits in the box.
async function again010(text, files, pics) {
  const inp = $("#input"), gone = pics.filter(p => p.gone).map(p => p.name);
  const mine = [...files, ...pics.filter(p => !p.gone).map(picAtt)];
  const draft = inp.value, atts = S.attachments;
  S.attachments = mine; inp.value = text;
  if (gone.length) { renderAttach(); inp.dispatchEvent(new Event("input")); inp.focus(); toast(T("attach.gone_not_sent", {names: nameList(gone)}), 9000); }
  else await sendNow(false);
  const left = inp.value.trim();                                                       // it was not sent: it waits after the draft
  if (draft.trim()) { inp.value = left && left !== draft.trim() ? `${draft.trimEnd()}\n\n${left}` : draft; inp.dispatchEvent(new Event("input")); }
  if (atts.length) { S.attachments = [...atts, ...S.attachments]; renderAttach(); }
}
// r.note: files a message of an older chat was sent with and never showed. They go again too, and show from then on.
const refs010 = sp => sp.files.map((f, k) => ({name: baseName(f), path: f, ref: true, where: sp.wheres[k]}));
// The pictures of a message by name, each with its place in it. A photo attached as a file (HEIC, TIFF) is also there as
// the picture made of it for the model: that one goes with its file and is not listed twice.
function pics010(names, refs) {
  const list = (names || []).map((name, at) => ({name, at})), stem = s => s.replace(/\.\w+$/, "");
  for (const r of refs) {
    if (!/\.(bmp|tiff?|hei[cf]|avif|ico|jfif|png|jpe?g|gif|webp)$/i.test(r.name)) continue;
    const i = list.map(p => stem(p.name)).lastIndexOf(stem(r.name));
    if (i >= 0) r.pic = list.splice(i, 1)[0];
  }
  return list;
}
// What rewind() read back for them; without an answer the picture is gone, unless its file still goes.
const read010 = (r, pics, refs) => [...pics.map(p => r.images?.[p.at] || {name: p.name, gone: true}),
  ...refs.map(f => f.pic && r.images?.[f.pic.at]).filter(p => p && !p.gone)];
async function retry010(ei, n) {
  if (!S.cur || S.cur.busy) return toast(T("chat.wait_first"));
  const ue = userEv010(ei);
  if (!ue || !(ue.text || ue.images?.length)) return toast(T("chat.no_message"));
  const log = threadLog(), at = log.indexOf(ue), nextU = log.findIndex((e, i) => i > at && e.type === "user" && !e.steer);
  const reply = log.slice(at, nextU < 0 ? log.length : nextU).filter(e => e.type === "assistant" && !e.folded && (e.text || "").trim()).pop()?.text || "";
  if (reply && n) { try { await post(`/api/threads/${S.cur.id}`, {action: "keep_version", turn: n, text: reply}); } catch (e) { /* the retry still runs */ } }
  try {
    const r = await rewind010(ei), sp = splitAtt(ue.text || r.text || ""); feedback010("retry", n);
    const refs = refs010(sp), pics = pics010(ue.images, refs);
    await again010(sp.text, [...refs, ...refs010(splitAtt(r.note))], read010(r, pics, refs));
  } catch (e) { toast(e.message); }
}
/* Your own message is edited where it stands (0.0.52): Cancel or Esc leaves everything as it was, and the old reply and
   its files go only when the new wording is sent. The pencil alone used to take them away, before a word was changed. */
document.addEventListener("click", e => {
  const b = e.target.closest('[data-ma="edit"]'); if (!b || !S.cur) return;
  const msgs = $$(".msg-user").filter(m => $(".macts", m)), mine = b.closest(".msg-user"), idx = msgs.indexOf(mine) + 1;
  const ei = mine && mine.dataset.ei !== undefined && mine.dataset.ei !== "" ? +mine.dataset.ei : NaN;
  e.stopImmediatePropagation();
  if (S.cur.busy || idx < 1 || isNaN(ei)) {
    const pics = userEv010(ei)?.images || []; fillInput(userText(mine));
    return toast(pics.length ? T("attach.again", {names: nameList(pics)}) : T("chat.edit_box"), pics.length ? 7000 : 3500);
  }
  editHere(mine, ei, idx < msgs.length);
}, true);
function editHere(mine, ei, later) {
  $$(".msg-user.editing").forEach(m => m !== mine && m._endEdit?.());
  if (mine.classList.contains("editing")) return $("textarea", mine)?.focus();
  const cur = S.cur, was = splitAtt(userText(mine)), box = document.createElement("div"); box.className = "medit";
  const refs = refs010(was), pics = pics010(userEv010(ei)?.images || [], refs);      // what it was sent with; × takes one off
  box.innerHTML = `<textarea dir="auto" rows="1" aria-label="${T("chat.edit_resend")}"></textarea><div class="mfiles"></div>
    <div class="mrow"><span class="msay">${T(later ? "chat.edit_say_later" : "chat.edit_say")}</span><button class="btn" data-me="no" type="button">${T("common.cancel")}</button><button class="btn primary" data-me="send" type="button">${T("composer.send")}</button></div>`;
  const ta = $("textarea", box), go = $('[data-me="send"]', box), mf = $(".mfiles", box);
  const drawFiles = () => {
    const all = [...pics, ...refs], pic = a => pics.includes(a); mf.hidden = !all.length;
    mf.innerHTML = all.map(a => `<span class="att-chip">${pic(a) ? ICON.fimg : ICON.file}<span title="${esc(a.name)}">${esc(a.name)}</span><button type="button" aria-label="${esc(T("attach.remove", {name: ltr(a.name)}))}">×</button></span>`).join("");
    $$("button", mf).forEach((b, i) => b.onclick = () => {
      const from = pic(all[i]) ? pics : refs; from.splice(from.indexOf(all[i]), 1); drawFiles(); fit();
      ($$("button", mf)[Math.min(i, all.length - 2)] || ta).focus({preventScroll: true});
    });
  };
  const fit = () => {
    const y = c.scrollTop;            // measuring shortens the page
    ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, Math.round(innerHeight * .4)) + "px"; c.scrollTop = y;
    go.disabled = !ta.value.trim() && !refs.length && !pics.length;
  };
  const end = () => { box.remove(); mine.classList.remove("editing"); mine._endEdit = null; };
  // The box is taller than the message: a chat that follows its end would scroll the field away.
  const followed = S.pinned, c = $("#conv"), room = S.roomNow?.(); S.pinned = false;
  mine._endEdit = end; mine.classList.add("editing"); mine.appendChild(box);
  drawFiles(); ta.value = was.text; fit(); ta.focus({preventScroll: true}); ta.setSelectionRange(ta.value.length, ta.value.length);
  bringUp(box); bringUp(ta);                    // all of it, and the field in any case
  const at = c.scrollTop;
  const cancel = () => { const back = followed && Math.abs(c.scrollTop - at) < 2; end(); room?.(); if (back || convLen(c) - c.scrollTop < 8) scrollConv(cur, true); $('[data-ma="edit"]', mine)?.focus({preventScroll: true}); };
  const send = async () => {
    if (go.disabled || S.cur !== cur) return;
    if (cur.busy) return toast(T("chat.wait_first"));
    go.disabled = ta.readOnly = true;
    let r;
    try { r = await rewind010(ei); }
    catch (err) { ta.readOnly = false; fit(); return toast(err.message); }          // nothing was taken away: the words stay
    await again010(ta.value.trim(), [...refs, ...refs010(splitAtt(r.note))], read010(r, pics, refs));
  };
  ta.oninput = fit;
  box.onkeydown = e => {
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancel(); }
    else if (e.key === "Enter" && e.target === ta && !e.shiftKey && !e.isComposing) { e.preventDefault(); e.stopPropagation(); send(); }
  };
  $('[data-me="no"]', box).onclick = cancel; go.onclick = send;
}
const _ev010b = ev010;
ev010 = function (ev) { _ev010b(ev); if (ev.type === "turn_end" && S.cur) acts010(S.cur.turn, S.cur.lastText, S.cur.turnEi);
  if (ev.type === "interrupted" && S.cur && S.cur.ready && typeof announce === "function") announce("Stopped."); };


/* ---------- diagrams and maths in chat: Mermaid and KaTeX are bundled and load only when a reply uses them ---------- */
const _load010 = {};
function script010(src) { return _load010[src] || (_load010[src] = new Promise((ok, no) => { const s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = () => no(new Error("could not load " + src)); document.head.appendChild(s); })); }
const unb64 = b => decodeURIComponent(escape(atob(b)));
async function rich010(node) {
  const boxes = $$(".mermaid-box:not([data-done])", node), maths = $$(".mathsrc:not([data-done])", node);
  if (boxes.length) {
    try {
      await script010("/ui/vendor/mermaid.min.js");
      if (!window._mm010) { window.mermaid.initialize({startOnLoad: false, securityLevel: "strict", theme: (matchMedia("(prefers-color-scheme: dark)").matches || document.documentElement.dataset.theme === "dark") ? "dark" : "default"}); window._mm010 = 1; }
      for (const b of boxes) {
        if (b.dataset.done) continue; b.dataset.done = "1";
        try { const r = await window.mermaid.render("mm" + Math.random().toString(36).slice(2), b.dataset.mermaid); b.innerHTML = r.svg; b.classList.add("rendered"); }
        catch (e) { b.insertAdjacentHTML("beforeend", `<small class="mm-err">This diagram could not be drawn, so its source is shown.</small>`); $$("[id^=dmm]").forEach(x => x.parentNode && x.parentNode.removeChild(x)); }
      }
    } catch (e) { /* the source stays visible */ }
  }
  if (maths.length) {
    try {
      if (!$("link[href*=katex]")) { const l = document.createElement("link"); l.rel = "stylesheet"; l.href = "/ui/vendor/katex.min.css"; document.head.appendChild(l); }
      await script010("/ui/vendor/katex.min.js");
      for (const m of maths) {
        if (m.dataset.done) continue; m.dataset.done = "1";
        const typed = m.textContent;                // stays when it cannot be drawn
        try { window.katex.render(unb64(m.dataset.tex), m, {displayMode: m.dataset.display === "1", throwOnError: true, trust: false}); } catch (e) { m.textContent = typed; }
      }
    } catch (e) { /* the source stays visible */ }
  }
}
const _mdRender010 = mdRender;
mdRender = function (node, text) { const r = _mdRender010.apply(this, arguments); rich010(node); watchPics(node); return r; };


/* ---------- making a deck: one calm progress card, then one result card ----------
   While the slides engine works the person sees what is being made, the plain stage it is in and an honest time hint.
   The engine's own steps and checks stay in the "N steps" fold. The card speaks up again only when something went wrong. */
const DECK_NEW010 = ["Reading your request", "Planning the story", "Drawing the slides", "Checking every slide"];
const DECK_EDIT010 = ["Reading your deck", "Updating the slides", "Checking every slide"];
// no time promise (Dec 2026): a build runs its rounds to the end, so the card says how long it has run, not how long it will
// Each stage's share of the bar, by how long it usually takes: checking every slide is about half of a new deck, so the
// bar no longer reaches 90% at 45 s and then waits four minutes (polish audit F14). Within a stage the bar keeps moving,
// slower and slower, and never reaches the next stage on its own.
const DECK_SHARE010 = {new: [0.05, 0.15, 0.3, 0.5], edit: [0.1, 0.4, 0.5]};
const DECK_SECS010 = {new: 600, edit: 200};
function deckPct010(card) {
  const share = DECK_SHARE010[card._edit ? "edit" : "new"], i = Math.min(card._i, share.length - 1);
  const start = share.slice(0, i).reduce((a, b) => a + b, 0), span = share[i];
  const tau = Math.max(5, DECK_SECS010[card._edit ? "edit" : "new"] * span), t = (Date.now() - (card._stageT || card._t0)) / 1000;
  return Math.round(100 * (start + span * 0.9 * (1 - Math.exp(-t / tau))));
}
const deckTool010 = ev => { const raw = ev.name || "", nm = ev.mcp ? raw.split("__").slice(2).join("__") : raw; return /^(make_deck|revise_slides|add_slides)$/.test(nm) ? nm : ""; };
// The engine's stage line ("Deck: writing 9 slides") as the stage the card shows: its index and, when it says, the slide count.
function deckStage010(text, edit) {
  const t = String(text || "").replace(/^Deck:\s*/i, ""), n = +(t.match(/\b(\d+)\s+(?:flagged\s+)?slides?\b/i) || [])[1] || 0;
  let i = 0;
  if (/storyline|planning/i.test(t)) i = 1;
  else if (/revising/i.test(t)) i = 1;
  else if (/writing|every line reads/i.test(t)) i = edit ? 1 : 2;
  else if (/drawing|fixing|review|partner|checking|check/i.test(t)) i = edit ? 2 : 3;
  return {i, n, known: /storyline|planning|revising|writing|every line|drawing|fixing|review|partner|checking|check|starting/i.test(t)};
}
// What the working line under the composer says for a deck stage: no "Deck:" prefix, no rounds.
function deckPlain010(text) {
  const t = String(text || ""); if (!/^Deck:/i.test(t)) return t;
  const edit = Object.values(S.cur?.deckCards || {}).some(c => !c.dataset.end && c._edit), st = deckStage010(t, edit);
  const names = edit ? ["Reading your deck", "Updating the slides", "Checking every slide"] : ["Getting started", "Planning the story", "Drawing the slides", "Checking every slide"];
  return st.known ? (/starting/i.test(t) ? "Getting started" : names[Math.min(st.i, names.length - 1)]) : t.replace(/^Deck:\s*/i, "");
}
function deckAsked010() {
  const mu = [...$$(".msg-user:not(.steer)", colEl())].pop();                 // this turn's message, as it was drawn
  return +(String((mu && typeof userText === "function" ? userText(mu) : mu?._text) || "").match(/\b(\d{1,2})[\s-]*(?:slides?|pages?)\b/i) || [])[1] || 0;
}
function deckCard010(ev, tool) {
  const edit = tool !== "make_deck", steps = edit ? DECK_EDIT010 : DECK_NEW010;
  const card = document.createElement("div"); card.className = "deckprog010"; card.setAttribute("role", "status"); card.dataset.tool = ev.id;
  card.innerHTML = `<div class="dk-top"><b class="dk-title">${edit ? "Updating your deck" : "Making your deck"}</b><span class="dk-time"></span></div>
    <div class="dk-bar" aria-hidden="true"><i></i></div>
    <ol class="dk-steps">${steps.map(x => `<li class="todo"><span class="dk-dot" aria-hidden="true"></span><span class="dk-lab">${esc(x)}</span></li>`).join("")}</ol>
    <p class="dk-note">${esc(edit ? "Only the slides you asked about are redone." : "meshpool reads your request, plans the story, draws every slide and checks it.")} You can keep using meshpool while it works.</p>`;
  card._t0 = Date.now(); card._edit = edit; card._i = 0; card._n = deckAsked010(); card._steps = steps;
  card._tick = setInterval(() => { if (!card.isConnected) { clearInterval(card._tick); return; } deckDraw010(card); }, 1000);
  deckDraw010(card); return card;
}
function deckDraw010(card) {
  const steps = card._steps, i = card._i, n = card._n, edit = card._edit, end = card.dataset.end;
  const labels = edit ? steps : steps.map((x, k) => k === 2 ? (n ? `Drawing ${n} slide${n === 1 ? "" : "s"}` : x) : x);
  $$("li", card).forEach((li, k) => { li.className = end === "ok" || k < i ? "done" : k === i && !end ? "now" : "todo"; $(".dk-lab", li).textContent = labels[k]; });
  $(".dk-bar i", card).style.width = (end === "ok" ? 100 : deckPct010(card)) + "%";
  const secs = Math.round((Date.now() - card._t0) / 1000), el = secs < 45 ? "just started" : fmtDur(secs - secs % 15) + " so far";
  if (!end && !card.dataset.wait) setTxt($(".dk-time", card), el);
}
// 0.0.37 (owner, Dec 2026): no animated "Making your deck" card. A deck build is a plain step like any other, and the
// working line under the composer says its stage in words ("Drawing the slides", 3:12). The result card is unchanged.
const DECK_CARD010 = false;
function deckEv010(ev) {
  const cur = S.cur; if (!cur || !DECK_CARD010) return;
  if (ev.type === "tool_start") {
    const tool = deckTool010(ev); if (!tool || !cur.ready) return;      // a chat being reopened shows no live card
    const g = cur.group; if (!g || !g.isConnected) return;
    const card = deckCard010(ev, tool); g.before(card); (cur.deckCards ||= {})[ev.id] = card; cur.deckBuilding = (cur.deckBuilding || 0) + 1;
    card._hid = [g]; g.classList.add("deckhid"); return;               // the "1 step" group: under Details, not beside the card
  }
  if (ev.type === "approval_done") {                   // a permission the app gave by itself or the person gave: a done line is noise under the card
    const card = Object.values(cur.deckCards || {}).find(c => !c.dataset.end), a = $("#appr-" + ev.id);
    if (card && a && !/^(no|deny|reject|stopped)/i.test(String(ev.decision || ""))) { a.classList.add("deckhid"); (card._hid ||= []).push(a); }
    return;
  }
  if (ev.type === "approval") {                        // the person must act: the card waits, and says so
    for (const c of Object.values(cur.deckCards || {})) if (!c.dataset.end) { c.dataset.wait = "1"; c._t0 = Date.now(); setTxt($(".dk-time", c), "waiting for your OK"); }
    return;
  }
  if (ev.type === "job_stage") {
    const card = Object.values(cur.deckCards || {}).find(c => !c.dataset.end); if (!card) return;
    delete card.dataset.wait;
    const st = deckStage010(ev.text, card._edit); if (!st.known) return;
    if (st.i > card._i) { card._i = st.i; card._stageT = Date.now(); }   // never goes back: a second review round is still "Checking"
    if (st.n && !card._edit && /writing/i.test(ev.text)) card._n = st.n;
    deckDraw010(card); return;
  }
  if (ev.type === "interrupted") { cur.deckStopped = true; return; }   // Stop ends a background build too
  if (ev.type === "turn_end") {                       // the turn ended with the card still running (a Stop): it says so
    for (const card of Object.values(cur.deckCards || {})) {
      if (card.dataset.end) continue;
      if (card.dataset.bg && !cur.deckStopped) {         // the turn ended while the build runs on in the background
        clearInterval(card._tick); card.dataset.end = "bg"; $(".dk-title", card).textContent = "Still building your deck";
        setTxt($(".dk-time", card), ""); setTxt($(".dk-note", card), "It keeps going in the background and lands in your folder when it is done. Ask meshpool for its status any time.");
        continue;
      }
      clearInterval(card._tick); card.dataset.end = "stopped"; card.classList.add("bad");
      $(".dk-title", card).textContent = "The deck was not finished"; setTxt($(".dk-time", card), ""); setTxt($(".dk-note", card), "The work was stopped. Ask again whenever you like.");
      $$("li", card).forEach(li => { if (li.className === "now") li.className = "todo"; });
    }
    cur.deckBuilding = 0; cur.deckStopped = false; return;
  }
  if (ev.type === "tool_end") {
    const card = cur.deckCards?.[ev.id]; if (!card) return;
    clearInterval(card._tick); cur.deckBuilding = Math.max(0, (cur.deckBuilding || 1) - 1);
    const secs = Math.round((Date.now() - card._t0) / 1000);
    // a call that worked is not a deck: the build may still run in the background ("Still working", or the same
    // request already being built) or wait for an answer. Those said "Deck built" in under a second with no file.
    const out = String(ev.output || "");
    if (ev.ok && /\bStill working:|already being built|^Nothing was built yet/m.test(out)) {
      const ask = /^Nothing was built yet/m.test(out);
      const other = Object.values(cur.deckCards).some(c => c !== card && !c.dataset.end && c.isConnected);
      if (!ask && other) {                             // one card per build: the card already running speaks for it
        (card._hid || []).forEach(x => x.classList.remove("deckhid")); card.remove(); delete cur.deckCards[ev.id]; return;
      }
      if (ask) {
        card.dataset.end = "ask"; $(".dk-title", card).textContent = "No deck yet"; setTxt($(".dk-time", card), "");
        setTxt($(".dk-note", card), "meshpool needs an answer from you before it can build the deck.");
        $$("li", card).forEach(li => { if (li.className === "now") li.className = "todo"; }); return;
      }
      card.dataset.bg = "1"; cur.deckBuilding = (cur.deckBuilding || 0) + 1;   // still building: the card keeps going
      card._tick = setInterval(() => { if (!card.isConnected) { clearInterval(card._tick); return; } deckDraw010(card); }, 1000);
      deckDraw010(card); return;
    }
    if (ev.ok && /^Already built, not built again/m.test(out)) {
      card.dataset.end = "ok"; card.classList.add("done"); deckDraw010(card);
      $(".dk-title", card).textContent = "Deck already made"; setTxt($(".dk-time", card), "");
      setTxt($(".dk-note", card), "This request was built earlier; it was not built again."); return;
    }
    card.dataset.end = ev.ok ? "ok" : "bad";
    if (ev.ok) {
      card.classList.add("done"); deckDraw010(card);
      $(".dk-title", card).textContent = card._edit ? "Deck updated" : "Deck built";
      setTxt($(".dk-time", card), fmtDur(secs));
    } else {
      card.classList.add("bad"); $(".dk-title", card).textContent = card._edit ? "The deck could not be updated" : "The deck could not be finished";
      (card._hid || []).forEach(x => x.classList.remove("deckhid"));    // what went wrong is in the steps: shown
      setTxt($(".dk-time", card), "");
      setTxt($(".dk-note", card), /DRAFT, NOT FINISHED|saved when it stopped/.test(out) ? "A draft was saved. The steps below show what went wrong." : "The steps below show what went wrong.");
      card.querySelector(".dk-note").insertAdjacentHTML("afterend", `<div class="dk-act"><button class="btn" type="button" data-dk="retry">Try again</button></div>`);
    }
  }
}
document.addEventListener("click", e => {
  const b = e.target.closest?.("[data-dk='retry']"); if (!b) return;
  b.closest(".deckprog010")?.querySelector(".dk-act")?.remove(); if (typeof retryLast === "function") retryLast();
});

/* the result: title, slide count, Open and Show, a strip of the slides and one plain line on the checks */
function deckChecks010(ev) {
  const n = Number(ev.slides) || (ev.images || []).length, nc = ev.not_checked || [];
  const bad = [...new Set((ev.details || []).filter(d => /\b(number|figure|source|trace)/i.test(d) && !/without a source line/i.test(d)).map(d => +(String(d).match(/\bslide\s+(\d+)/i) || [])[1]).filter(Boolean))].sort((a, b) => a - b);
  if (bad.length) return {ok: false, text: bad.length === 1 ? T("file.slide_has_a_figure", {n: bad[0]}) : T("file.slides_have_figures", {list: MP_LANG === "ar" ? bad.join("، ") : `${bad.slice(0, -1).join(", ")} and ${bad[bad.length - 1]}`})};
  if (/\bto look at\b/i.test(ev.checks || "")) return {ok: false, text: chkSay(String(ev.checks).split(/(?<=\.)\s+/).filter(x => /to look at/i.test(x)).join(" "))};
  if (!ev.checks && !nc.length) return {ok: false, text: T("file.no_checks_ran")};
  if (nc.length) {                                   // what could not be checked, without the reason's file names and settings
    const plain = nc.map(x => String(x).replace(/\s*\([^)]*\)/g, "").replace(/ in [\w .-]+\.pptx?\b/i, "").replace(/\.$/, "").replace(/^how the slides look when drawn$/i, "how the slides look on screen"));
    return {ok: false, text: `Checked, except ${plain.join("; ")}.`};
  }
  return {ok: true, text: n ? (n === 1 ? T('file.the_slide_was_checked') : T("file.all_slides_checked", {n})) : T('file.the_deck_was_checked')};
}
function deckResult010(ev) {
  const cur = S.cur; if (!cur) return;
  const url = f => `/api/deck-preview?chat=${encodeURIComponent(cur.id)}&f=${encodeURIComponent(f)}&t=${encodeURIComponent(MP.token)}`;
  const imgs = ev.images || [], n = Number(ev.slides) || imgs.length, root = typeof curRoot === "function" ? curRoot() : "", rel = String(ev.rel || "");
  const title = String(ev.deck || "Deck").replace(/\.pptx?$/i, ""), can = !!(root && rel);
  (cur.deckAlts ||= {})[ev.deck] = ev.alternatives || {};
  const ck = deckChecks010(ev);
  const th = (f, i) => can
    ? `<button type="button" class="dr-th" role="listitem" data-slide="${i}" data-tip="${esc(T("file.open_slide_n", {n: i + 1}))}"><img src="${url(f)}" alt="Slide ${i + 1} of ${esc(title)}" loading="lazy"><span>${i + 1}</span></button>`
    : `<a class="dr-th" role="listitem" href="${url(f)}" target="_blank" rel="noopener" data-tip="${esc(T("file.open_slide_n", {n: i + 1}))}"><img src="${url(f)}" alt="Slide ${i + 1} of ${esc(title)}" loading="lazy"><span>${i + 1}</span></a>`;
  const thumbs = imgs.length ? `<div class="dr-strip" role="list">${imgs.map(th).join("")}${n > imgs.length ? `<span class="dr-more">${T("file.n_more", {n: n - imgs.length})}</span>` : ""}</div>`
    : `<p class="dr-note" title="${esc(ev.why || "")}">${T('file.pictures_of_the_slides_could')}</p>`;
  const nm = esc(ev.deck);
  const act = can ? `<div class="dr-act"><button class="btn primary" type="button" data-dr="open">${T("file.open")}</button>${typeof pvOfficeLogo === "function" && pvOfficeApp(rel) ? `<button class="btn dr-native" type="button" data-dr="native" aria-label="Open ${nm} in PowerPoint">${pvOfficeLogo("PowerPoint", 16)}<span>${T("file.open_in_powerpoint")}</span></button>` : ""}<button class="iconbtn" type="button" data-dr="dl" aria-label="Download ${nm}" data-tip="${T('file.download')}" data-tip-pos="above">${ICON.dl}</button><button class="iconbtn" type="button" data-dr="show" aria-label="${esc(typeof edRevealLabel === "function" ? edRevealLabel() : T('file.show_in_folder'))}" data-tip="${esc(typeof edRevealLabel === "function" ? edRevealLabel() : T('file.show_in_folder'))}" data-tip-pos="above">${ICON.ext}</button></div>` : "";
  // the build's own steps and permission lines (hidden under the progress card) are folded here, under T('file.details')
  const cards = Object.entries(cur.deckCards || {}).filter(([, c]) => (c.dataset.end === "ok" || c.dataset.bg) && c.isConnected);
  const hid = cards.flatMap(([, c]) => (c._hid || []).filter(x => x.isConnected));
  const has = hid.length || (ev.checks && ev.checks !== ck.text) || (ev.details || []).length;
  const more = has ? `<details class="dr-det"><summary>${T('file.details')}</summary>${ev.checks && ev.checks !== ck.text ? `<p>${esc(chkSay(ev.checks))}</p>` : ""}${(ev.details || []).length ? `<ul>${ev.details.map(d => `<li>${esc(d)}</li>`).join("")}</ul>` : ""}${hid.length ? `<p class="dr-steps"><button class="linkbtn" type="button" data-dr="steps" aria-expanded="false">${T('file.show_the_steps_meshpool_took')}</button></p>` : ""}</details>` : "";
  const html = `<div class="dr-head"><div class="dr-ttl"><b title="${nm}">${esc(title)}</b><span>${n ? (n === 1 ? T("file.one_slide") : T("file.n_slides", {n})) : T("file.a_deck")}${ev.hidden ? T("file.n_hidden", {n: ev.hidden}) : ""}</span></div>${act}</div>${thumbs}<p class="dr-chk ${ck.ok ? "ok" : "warn"}">${ck.ok ? ICON.check2 : ICON.warn}<span>${esc(ck.text)}</span></p>${more}`;
  const d = under010(html, "deckres010"); if (!d) return;
  d.dataset.root = root; d.dataset.rel = rel; d.dataset.deck = String(ev.deck || ""); d._hid = hid;
  if (can && typeof pvOfficeNote === "function" && pvOfficeApp(rel)) { const note = () => pvOfficeNote(d, [pvOfficeApp(rel)], note); note(); }
  $$(".chkwrap", d.parentElement).forEach(x => x.matches(".keep") ? $$(".chkrest", x).forEach(r => r.remove()) : x.remove());     // its line is said here once, with the slides it is about; what there is to confirm in a workbook stays
  for (const [k, c] of cards) { clearInterval(c._tick); c.remove(); delete cur.deckCards[k]; }   // the progress card has done its job: one card per deck
  deckCovered010(d);
  // a deck just made or changed opens on the right, as slides to scroll through (not on a narrow window, where it would cover the chat)
  if (can && cur.ready && S.cur === cur && innerWidth > 980 && typeof openPreview === "function") {
    const on = typeof PVX !== "undefined" && PVX.open && PVX.root === root && PVX.path === rel;
    if (on) { if (typeof pvRefresh === "function") pvRefresh(root, [rel]); }
    else if (!PVX.open || /\.(pptx?|ppsx|odp)$/i.test(PVX.path || "")) openPreview(root, rel, true);
  }
}
// The file card of a deck that has a result card for the same turn is not drawn: one card per deck.
function deckCovered010(box) {
  const wrap = box.closest(".after010") || box.parentElement; if (!wrap) return;
  let foot = wrap.previousElementSibling; const name = box.dataset.deck;      // the cards may stand between the footer and this: the deck's own card stayed, and went later under the reader
  while (foot && !foot.classList.contains("turnfoot")) foot = foot.previousElementSibling;
  const n = pvRowOf(foot);
  if (n) {
    $$(".pvwrap", n).forEach(w => { const b = $(".pvcard", w); if (b && String(b.dataset.pv || "").split("/").pop() === name) w.remove(); });
    if (!$(".pvwrap", n)) n.hidden = true;
    n.dataset.k = "";                                  // redrawn with the deck left out the next time the row is drawn
  }
  for (const way of ["previousElementSibling", "nextElementSibling"])                       // the deck is here: not "no slide file was made"
    for (let n = wrap[way], nx; n && !n.classList.contains("turnfoot"); n = nx) { nx = n[way]; if (n.classList.contains("pvmiss") && n.dataset.k === "turn.no_slide") n.remove(); }
}
const deckResults010 = foot => {                       // the decks with a result card under this turn
  const out = [];
  for (let n = foot?.nextElementSibling; n && !n.classList.contains("turnfoot"); n = n.nextElementSibling)
    for (const r of n.classList.contains("after010") ? $$(".deckres010", n) : []) out.push(r.dataset.deck);
  return out;
};
const deckHasResult010 = (foot, name) => deckResults010(foot).includes(name);
document.addEventListener("click", async e => {
  const b = e.target.closest?.(".deckres010 [data-dr], .deckres010 [data-slide]"); if (!b) return;
  const box = b.closest(".deckres010"), root = box.dataset.root, rel = box.dataset.rel; if (!root || !rel) return;
  if (b.dataset.dr === "show") { if (typeof edReveal === "function") edReveal(root, rel); return; }
  if (b.dataset.dr === "dl") { if (typeof pvDownload === "function") pvDownload(root, rel); return; }
  if (b.dataset.dr === "native") { if (typeof pvOpenInOffice === "function") pvOpenInOffice(root, rel, b); return; }
  if (b.dataset.dr === "steps") {
    const on = b.getAttribute("aria-expanded") !== "true"; b.setAttribute("aria-expanded", String(on));
    b.textContent = on ? T('file.hide_the_steps_meshpool_took') : T('file.show_the_steps_meshpool_took');
    (box._hid || []).forEach(x => x.classList.toggle("deckshow", on)); if (on) bringUp(box._hid?.[0]);
    return;
  }
  await openPreview(root, rel, false, b.dataset.slide != null ? +b.dataset.slide : undefined);
});
// T('file.other_ways_to_show_this'): the choice goes to the agent as a request to change that slide (revise_slides)
function deckReshow010(slide, label) {
  const inp = $("#input"); if (!inp || !S.cur) return;
  inp.value = `On slide ${slide}, show this as ${String(label).toLowerCase()} instead.`; inp.dispatchEvent(new Event("input"));
  toast(`Asked for slide ${slide} to be redone.`, 3000); sendNow(false);
}
const _ev010d = ev010;
ev010 = function (ev) { _ev010d(ev); try { deckEv010(ev); } catch (e) { /* the card is a nicety: the steps still show */ } };
