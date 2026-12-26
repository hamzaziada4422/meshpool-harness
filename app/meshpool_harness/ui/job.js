/* The job of a chat on the screen: its files with their lengths and limits. Everything comes from the chat's job sheet and figure book
   (job_api.py; docs/plan/finance/shape.md). A chat without them has none of this and looks as it always did. */
const JOB_LEN = (unit, n) => SAY([["job." + (["page", "slide", "word", "sheet"].includes(unit) ? unit : "page"), {n}]]);
const JOB_WHY = ["connection", "stopped", "limit", "file_open", "file_locked", "file_unreadable", "no_space"];
const JOB_BUSY = new Set(["starting", "working", "waiting"]);
const JOB_APP = {document: "Word", deck: "PowerPoint", workbook: "Excel"};
const jobOf = cur => cur?.view?.job || null;
const jobNum = n => Number(n).toLocaleString("en-US");
const jobOver = f => f.state === "made" && f.limit && f.length > f.limit ? f.length - f.limit : 0;
const jobIcon = (kind, px = 20) => JOB_APP[kind] ? pvOfficeLogo(JOB_APP[kind], px) : ICON.fdoc;
// The line of the sheet a file of this chat belongs to. The sheet's path is inside the chat's folder, or a full one.
function jobFile(cur, path) {
  const p = String(path || "").replace(/\\/g, "/");
  return p && jobOf(cur)?.files.find(f => f.path && (f.path === p || f.path.endsWith("/" + p) || p.endsWith("/" + f.path))) || null;
}
// What the card of a file says under its name: [words, class], or null where the sheet knows nothing of it.
function jobSays(f) {
  if (f?.state === "stale") return [T("job.stale"), "stale"];
  if (!f || f.length == null) return null;
  const len = JOB_LEN(f.unit, f.length), over = jobOver(f);
  return over ? [T("job.len_over", {len, n: jobNum(over)}), "over"] : f.limit ? [T("job.len_limit", {len, n: jobNum(f.limit)}), ""] : [len, ""];
}
const jobKey = cur => { const j = jobOf(cur); return j ? JSON.stringify(j.files.map(f => [f.path, f.length, f.limit, f.unit, f.state, f.why])) : ""; };       // what the cards show
const jobRank = (cur, p) => { const f = jobFile(cur, p); return f ? jobOf(cur).files.indexOf(f) : 1e6; };
// A file that was asked for and is not there has a card too, in its place.
const jobMissing = cur => (jobOf(cur)?.files || []).filter(f => f.state === "failed");
const jobNoCard = f => `<span class="pvwrap"><span class="pvcard none"><span class="pvth"><span class="pvi">${jobIcon(f.kind, 28)}</span></span><span class="pvcm"><b>${esc(f.what)}</b><small class="not">${T("job.not_made")}</small></span></span></span>`;
// What the person has just pressed or is writing in may change its height at once; everything else waits (unseen in app.js).
const HAND = {el: null, t: 0};
document.addEventListener("click", e => { HAND.el = e.target.closest?.(".jobat, .upd") || null; HAND.t = Date.now(); }, true);
const byHand = (...els) => els.some(e => e.contains(document.activeElement) || e === HAND.el && Date.now() - HAND.t < 8000);
// Over the cards: what is longer than its limit and what was not made, each with what to do about it.
function jobAbove(cur, row, last) {
  const now = [], list = last ? jobLines(cur) : [], k = list.map(d => d.outerHTML).join("");
  for (let n = row.previousElementSibling; n?.matches(".jobover, .jobfail, .jobold"); n = n.previousElementSibling) now.push(n);
  clearTimeout(row._later);
  if (now.length === list.length && (row._over || "") === k) return;
  if (row.dataset.k && !unseen(row) && !byHand(...now)) { row._later = setTimeout(() => row._redraw?.(), 1000); return; }      // it comes when no text on the screen moves with it
  row._over = k; holdLine(() => { now.forEach(n => n.remove()); row.before(...list); });
}
function jobLines(cur) {
  const out = [], old = figAbove(cur), j = jobOf(cur); if (old) out.push(old);
  if (!j || JOB_BUSY.has(cur.view.state)) return out;
  const line = (cls, html) => { const d = document.createElement("div"); d.className = "upd " + cls; d.setAttribute("role", "status"); d.innerHTML = html; out.push(d); return $$("button", d); };
  for (const f of j.files.filter(jobOver)) {
    const [cut, allow] = line("jobover", `<p>${esc(T("job.over", {file: f.what, over: JOB_LEN(f.unit, jobOver(f))}))}</p><button class="btn primary">${esc(T("job.cut", {len: JOB_LEN(f.unit, f.limit)}))}</button><button class="btn">${esc(T("job.allow", {len: JOB_LEN(f.unit, f.length)}))}</button>`);
    cut.onclick = () => jobAsk(T("job.cut_ask", {file: ltr(f.path.split("/").pop() || f.what), len: JOB_LEN(f.unit, f.limit)}));
    allow.onclick = () => jobChange(cur, {op: "file", id: f.id, limit: f.length}, allow);
  }
  const gone = jobMissing(cur); if (!gone.length) return out;
  const kept = j.files.filter(f => f.state === "made").length;
  const why = f => T("job.why_" + (JOB_WHY.includes(f.why) ? f.why : "other"));
  const [make] = line("jobfail", `<p>${gone.map(f => esc(T("job.fail", {file: f.what, why: why(f)}))).join("<br>")}${kept ? `<small>${esc(SAY([["job.kept", {n: kept}]]))}</small>` : ""}</p><button class="btn primary">${T(gone.length > 1 ? "job.make_them" : "job.make_it")}</button>`);
  make.onclick = () => jobAsk(T("job.make_ask", {files: gone.map(f => f.what).join(", ")}));
  return out;
}
// A button that asks the agent for something sends it as a message, so the chat shows what was asked. What was typed stays.
async function jobAsk(text) {
  const inp = $("#input"), typed = inp.value; inp.value = text; await sendNow();
  if (typed && !inp.value) { inp.value = typed; inp.dispatchEvent(new Event("input")); }
}
async function jobChange(cur, body, btn) {
  if (btn) btn.disabled = true;
  try { const v = await post(`/api/agent/${cur.id}/job`, {...body, since: cur.total}); if (S.cur === cur) ingest(cur, v); announce(T("job.changed")); return true; }
  catch (e) { toast(e.message, 5000); if (btn) btn.disabled = false; return false; }
}
// Called with every view of the chat (app.js ingest): the cards on the page are drawn again when the sheet says something else.
function jobSync(cur) {
  const k = JSON.stringify(jobOf(cur)) + (cur.view?.state || ""), had = cur.jobK; if (had === k) return;
  cur.jobK = k;
  if (had === undefined && !jobOf(cur)) return;
  for (const row of $$("#col .pvcards")) row._redraw?.();
  jobSheet(cur);
}

// ---- the work, file by file ----
// While a job of several files runs, this card stands where the working line does: each file in the order asked for, what is being done to the
// one in hand, how long jobs like it took here, and Stop. Stopped, it stays with what is kept and Go on. The place in the chat comes with
// the sheet's own event ("job"), so a question asked later in the same chat has the plain working line.
const jobOpen = f => ["asked", "making", "stale"].includes(f.state);
const jobMins = s => fmtDur(s < 60 ? s : s - s % 60);
function jobRow(cur, f, on) {
  const j = jobOf(cur), book = j.files.some(x => x !== f && x.kind === "workbook" && jobOpen(x));
  if (f.state === "made") return [T(on ? f.length != null ? "job.done_len" : "job.done" : "job.done_kept", {len: f.length != null ? JOB_LEN(f.unit, f.length) : ""}), ""];
  if (f.state === "failed") return [T("job.not_made"), "bad"];
  if (!on) return [T(f.state === "making" ? "job.unfinished" : f.state === "stale" ? "job.stale" : "job.not_started"), ""];
  if (f.state === "making") return [jobNow(cur), "run"];
  return [T(f.state === "stale" ? "job.stale" : f.kind !== "workbook" && book ? "job.after_workbook" : "job.not_started"), ""];
}
// The step in hand, in the words of the working line; a lost connection or a busy service says so in its place.
const jobNow = cur => WK((cur.fails || 0) > 1 ? "Reconnecting" : cur.down ? "Waiting for the connection" : cur.view?.rate_wait ? T("busy.footer") : cur.view?.state === "waiting" ? T("job.waiting_you") : statusWords(cur));
function jobProgress(cur) {
  const col = colEl(), j = jobOf(cur), st = cur.view?.state; let el = $("#jobNow");
  const read = jobSheetTick(cur), mine = !read && j && j.files.length > 1 && cur.jobTurn === cur.turn && !cur.stage, on = mine && JOB_BUSY.has(st) && !cur.overAt;
  const kept = mine && !JOB_BUSY.has(st) && cur.stopped && j.files.some(jobOpen);
  if (!on && !kept) {
    if (!el || mine && cur.overAt && JOB_BUSY.has(st)) return false;
    if (unseen(el)) holdLine(() => el.remove());
    else if (!el.classList.contains("over")) {                 // it goes once nobody's text moves with it; until then it says how each file ended
      el.classList.add("over"); for (const n of $$(".dot.run", el)) n.classList.remove("run");
      const fs = j?.files || []; setTxt($("header b", el), SAY([["job.files", {n: fs.length}]]));
      $$("li .rt > span:last-child", el).forEach((n, i) => { if (fs[i]) { const [t, c] = jobRow(cur, fs[i], fs[i].state === "made"); setTxt(n, t); n.parentNode.className = "rt " + c; } });
    }
    return false;
  }
  const mu = [...col.querySelectorAll(":scope > .msg-user")].pop(), line = mu?.nextElementSibling?.matches(".jobat") ? mu.nextElementSibling : mu;
  if (!el && !unseen(kept ? col.lastElementChild : line || col.lastElementChild, true)) return false;      // the plain working line does until then
  if (!el) {
    el = document.createElement("section"); el.id = "jobNow"; el.className = "job"; el.setAttribute("aria-label", T("job.progress"));
    el.innerHTML = `<header><b></b><small></small></header><p class="say"><span class="dot run"></span><span></span></p><ul></ul><footer><span class="ft"></span><button class="btn sm" type="button"></button></footer>`;
    $("button", el).onclick = () => { if (!el.classList.contains("off")) return stopNow(); jobAsk(RESUME_NEXT); };
  }
  const from = on ? line : col.lastElementChild, away = on ? line && el.previousElementSibling !== line : el !== from, calm = unseen(el);
  if (away && (!el.isConnected || calm) && unseen(from, true)) return holdLine(() => { on ? line.after(el) : col.append(el); return jobRows(cur, el, j, on, kept, mu, true); }, el);
  return holdLine(() => jobRows(cur, el, j, on, kept, mu, calm), el);
}
function jobRows(cur, el, j, on, kept, mu, calm) {
  const col = colEl(), secs = Math.max(0, Math.round((Date.now() - (cur.since || Date.now())) / 1000)), any = on && j.files.some(f => f.state === "making");
  el.classList.toggle("off", !on); el.classList.remove("over");
  setTxt($("header b", el), on ? SAY([["job.working_on", {n: j.files.length}]]) : T(cur.stopped === "closed" ? "job.stopped_closed" : "job.stopped"));
  setTxt($("header small", el), on ? jobMins(secs) : cur.stopTook ? T("job.after_time", {time: jobMins(cur.stopTook)}) : "");
  const say = $(".say", el); if (calm) say.hidden = !on || any; if (!say.hidden) setTxt($("span:last-child", say), jobNow(cur));
  const rows = j.files.map(f => [f, ...jobRow(cur, f, on)]), k = rows.map(r => r[0].id + r[0].what + r[2]).join("|"), ul = $("ul", el);
  if (ul.dataset.k !== k) { ul.dataset.k = k; ul.innerHTML = rows.map(([f, , c]) => `<li>${jobIcon(f.kind)}<span class="nm">${esc(f.what)}</span><span class="rt ${c}">${c === "run" ? `<span class="dot run"></span>` : ""}<span></span></span></li>`).join(""); }
  $$("li", ul).forEach((li, i) => setTxt($(".rt > span:last-child", li), rows[i][1]));
  const done = rows.filter(r => r[0].state === "made").map(r => r[0].id).join();
  if (on && cur.jobDone !== undefined && cur.jobDone !== done) for (const f of j.files) if (f.state === "made" && !cur.jobDone.split(",").includes(f.id)) announce(T("job.is_done", {file: f.what}));
  cur.jobDone = done;
  const u = j.usual, m = s => Math.max(1, Math.round(s / 60));
  setTxt($(".ft", el), !on ? T("job.go_on_or") : !u ? T("job.no_usual") : m(u[0]) === m(u[1]) ? T("job.usual_one", {time: T("busy.min", {n: m(u[1])})}) : T("job.usual", {from: m(u[0]), time: T("busy.min", {n: m(u[1])})}));
  const b = $("button", el); setTxt(b, T(on ? "composer.stop" : "job.go_on")); b.classList.toggle("primary", !on);
  if (kept) for (const n of $$(":scope > .note[data-stopped]", col)) if (mu && mu.compareDocumentPosition(n) & 4) n.hidden = true;      // the card says it, with the same button
  return on;
}

// ---- what it will make, before it starts ----
// Under the message that began the job: the files with their lengths, the questions it will answer and what was settled without asking. Any line can
// be changed, before and during the work. It folds into one line by itself once it was there to read, never while it is being used, and one click
// brings it back. A request for one file with nothing to decide has no card.
const JOB_READ = 12000, JOB_KINDS = {document: "page", deck: "slide", workbook: "sheet", email: "word"};
const jobShown = j => j && (j.files.length > 1 || j.decisions.length > 0);
function jobPlace(cur, ev) {                                    // the sheet's own event: where the card goes
  const col = colEl(), mu = [...col.querySelectorAll(":scope > .msg-user:not(.steer)")].pop(), again = cur.jobSeen;
  cur.jobTurn = cur.turn; cur.jobSeen = [ev.files, ev.questions].join();
  let at = mu?.nextElementSibling?.matches(".jobat") ? mu.nextElementSibling : null;
  holdLine(() => col.querySelectorAll(":scope > .jobat").forEach(x => { if (x !== at) x.remove(); }));
  if (!at) { at = document.createElement("div"); at.className = "jobat"; at.hidden = true; mu ? mu.after(at) : col.append(at); }
  const fresh = cur.ready && !cur.stage || ev.t && Date.now() - ev.t * 1000 < JOB_READ;      // just read, not an old chat drawn again
  if (fresh && (!again || again.split(",")[0] !== String(ev.files))) at._until = Date.now() + JOB_READ;
}
const jobLim = f => f.limit ? T("job.at_most", {len: JOB_LEN(f.unit, f.limit)}) : T("job.no_limit");
function jobSheet(cur) {
  const at = colEl()?.querySelector(":scope > .jobat"), j = jobOf(cur); if (!at) return;
  // By itself it comes, goes and changes only where nobody's text moves with it: out of sight, for a reader at the end, or under the person's own hand.
  const show = jobShown(j), calm = at.hidden ? unseen(at.previousElementSibling, true) : unseen(at) || byHand(at);
  if (at.hidden === show) { if (!calm) return; if (!show) return void holdLine(() => { at.hidden = true; at.dataset.k = ""; }); }
  else if (!show) return;
  const open = at._open || at._until > 0, k = JSON.stringify([open, at._more, at._edit, at._said, at._edit ? 0 : [j.files, j.decisions, j.settled]]);
  if (at.dataset.k === k || !calm) return;
  holdLine(() => { at.hidden = false; at.dataset.k = k; jobDraw(cur, at, j, open); }, at);
}
function jobDraw(cur, at, j, open) {
  if (!open) {
    const n = (key, n) => ({say: [["job." + key, {n}]]});
    at.innerHTML = `<button type="button" class="jobline" aria-expanded="false">${ICON.chevR}<span>${esc(SAY([[j.decisions.length ? "job.line" : "job.line_files", {files: n("files", j.files.length), asks: n("asks", j.decisions.length)}]]))}</span></button>`;
    $("button", at).onclick = () => { at._open = true; jobSheet(cur); $("[data-fold]", at)?.focus(); };
    return;
  }
  const line = (key, html, right, name) => at._edit === key ? `<li class="edit">${jobEdit(j, key)}</li>`
    : `<li><button type="button" class="ln" data-line="${esc(key)}" aria-label="${esc(T("job.change_named", {name}))}">${html}${right ? `<span class="rt">${right}</span>` : ""}<i class="pen" aria-hidden="true">${ICON.pencil}</i></button></li>`;
  const set = j.settled.map(s => s.kind === "assumed"
    ? line("a" + s.i, `<span class="nm">${esc(s.what)}: ${esc(s.value)}<small>${esc(T("job.assumed", {why: s.why || T("job.not_in_files")}))}</small></span>`, "", s.what)
    : `<li class="still"><span class="nm">${esc(s.what)}<small>${esc(T("job.not_used", {why: s.why}))}</small></span></li>`);
  const few = set.length > 3 && !at._more && !/^a/.test(at._edit || "") ? set.slice(0, 2) : set;
  at.innerHTML = `<section class="job sheet" aria-label="${T("job.making")}"><header><b>${T("job.making")}</b><small>${at._said || T("job.change_any")}</small><button type="button" class="iconbtn" data-fold aria-expanded="true" aria-label="${T("job.fold")}" data-tip="${T("job.fold")}">${ICON.up}</button></header>
    <ul>${j.files.map(f => line("f" + f.id, `${jobIcon(f.kind)}<span class="nm">${esc(f.what)}</span>`, esc(jobLim(f)), f.what)).join("")}${at._edit === "+f" ? `<li class="edit">${jobEdit(j, "+f")}</li>` : ""}</ul>
    ${j.decisions.length || at._edit === "+d" ? `<h4>${esc(SAY([["job.answers", {n: Math.max(1, j.decisions.length)}]]))}</h4><ul>${j.decisions.map(d => line("d" + d.id, `<span class="nm">${esc(d.question)}</span>`, "", d.question)).join("")}${at._edit === "+d" ? `<li class="edit">${jobEdit(j, "+d")}</li>` : ""}</ul>` : ""}
    ${set.length ? `<h4>${T("job.settled")}${few.length < set.length ? `<button type="button" class="linkbtn" data-more>${esc(SAY([["job.more", {n: set.length - few.length}]]))}</button>` : ""}</h4><ul>${few.join("")}</ul>` : ""}
    <footer><button type="button" class="linkbtn" data-line="+f">${T("job.add_file")}</button><button type="button" class="linkbtn" data-line="+d">${T("job.add_question")}</button></footer></section>`;
  const go = (edit, focus) => { at._edit = edit; jobSheet(cur); (focus ? $(focus, at) : $(".edit input", at))?.focus(); };
  $("[data-fold]", at).onclick = () => { at._open = false; at._until = 0; at._edit = ""; at._said = ""; jobSheet(cur); $(".jobline", at)?.focus(); };
  if ($("[data-more]", at)) $("[data-more]", at).onclick = () => { at._more = true; jobSheet(cur); $$("h4", at).pop()?.nextElementSibling?.querySelector("button")?.focus(); };
  $$("[data-line]", at).forEach(b => b.onclick = () => { go(b.dataset.line); const i = $(".edit [data-e=limit]", at) || $(".edit input", at); i?.focus(); i?.select(); });
  const form = $(".edit form", at); if (!form) return;
  S.pinned = false; requestAnimationFrame(() => bringUp($(".edit", at)));      // the line in hand stays in view, whatever comes in below
  const key = at._edit, back = `[data-line="${CSS.escape(key)}"]`, id = key.slice(1), v = n => $(`[data-e=${n}]`, form)?.value.trim();
  const send = async (body, said) => {
    const ok = await jobChange(cur, body, $("[type=submit]", form)); if (!ok) return;
    at._said = esc(said || T(JOB_BUSY.has(cur.view.state) ? "job.follows" : "job.follows_next")); if (body.op === "drop_file") at._said += ` <button type="button" class="linkbtn" data-undrop="${esc(id)}">${T("job.put_back")}</button>`;
    go("", back); announce(at._said.replace(/<[^>]*>/g, ""));
    const u = $("[data-undrop]", at); if (u) { u.focus(); u.onclick = async () => { if (await jobChange(cur, {op: "back_file", id})) { at._said = ""; at.dataset.k = ""; go("", back); } }; }
  };
  form.onsubmit = e => { e.preventDefault();
    if (key[0] === "f") send({op: "file", id, what: v("what"), limit: v("limit"), unit: v("unit")});
    else if (key === "+f") send({op: "add_file", what: v("what"), kind: v("kind"), limit: v("limit")});
    else if (key[0] === "d") send({op: "ask", id, what: v("what")});
    else if (key === "+d") send({op: "add_ask", what: v("what")});
    else send({op: "assumed", i: +id, was: j.settled.find(s => s.i === +id && s.kind === "assumed")?.what, value: v("what")});
  };
  $("[data-cancel]", form).onclick = () => go("", back);
  form.onkeydown = e => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); go("", back); } };      // Esc leaves the line, it does not stop the work
  const drop = $("[data-drop]", form); if (drop) drop.onclick = () => key[0] === "f" ? send({op: "drop_file", id}, T("job.left_out", {file: j.files.find(f => f.id === id)?.what || ""})) : send({op: "drop_ask", id});
}
// The line being changed: what it is, how long it may be, and the way to leave it out.
function jobEdit(j, key) {
  const f = j.files.find(x => "f" + x.id === key), d = j.decisions.find(x => "d" + x.id === key), a = j.settled.find(s => s.kind === "assumed" && "a" + s.i === key);
  const box = (name, label, value, more = "") => `<label><span>${label}</span><input data-e="${name}" value="${esc(value ?? "")}" autocomplete="off" ${more}></label>`;
  const pick = (name, label, list, on) => `<label><span>${label}</span><select data-e="${name}">${list.map(([v, t]) => `<option value="${v}"${v === on ? " selected" : ""}>${esc(t)}</option>`).join("")}</select></label>`;
  const units = ["page", "slide", "word", "sheet"].map(u => [u, T("job.in_" + u)]), kinds = Object.keys(JOB_KINDS).map(k => [k, T("job.kind_" + k)]);
  const body = f || key === "+f" ? box("what", T("job.file"), f?.what) + box("limit", T("job.most"), f?.limit, `inputmode="numeric" size="4" placeholder="${T("job.none")}"`) + (f ? pick("unit", T("job.counted"), units, f.unit) : pick("kind", T("job.kind"), kinds, "document"))
    : a ? box("what", esc(a.what), a.value) : box("what", T("job.question"), d?.question);
  return `<form class="${f || key === "+f" ? "three" : ""}">${body}<div class="acts"><button type="submit" class="btn primary sm">${T("job.save")}</button><button type="button" class="btn sm" data-cancel>${T("job.cancel")}</button>${f && j.files.length > 1 || d ? `<button type="button" class="btn plain sm" data-drop>${T(f ? "job.leave_out" : "job.do_not_ask")}</button>` : ""}</div></form>`;
}
// Folds by itself after it was there to read, and not under a hand or a cursor.
function jobSheetTick(cur) {
  const at = colEl()?.querySelector(":scope > .jobat"); if (!at) return false;
  if (at._until > 0 && Date.now() > at._until && !at._edit && unseen(at) && !at.matches(":hover") && !at.contains(document.activeElement)) { at._until = 0; at._said = ""; }
  jobSheet(cur);
  return at._until > 0 && !at.hidden;                           // still being read: the plain working line is enough
}
