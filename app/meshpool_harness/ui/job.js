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
  if (!f || f.length == null) return null;
  const len = JOB_LEN(f.unit, f.length), over = jobOver(f);
  return over ? [T("job.len_over", {len, n: jobNum(over)}), "over"] : f.limit ? [T("job.len_limit", {len, n: jobNum(f.limit)}), ""] : [len, ""];
}
const jobKey = cur => { const j = jobOf(cur); return j ? JSON.stringify(j.files.map(f => [f.path, f.length, f.limit, f.unit, f.state, f.why])) : ""; };
const jobRank = (cur, p) => { const f = jobFile(cur, p); return f ? jobOf(cur).files.indexOf(f) : 1e6; };
// A file that was asked for and is not there has a card too, in its place.
const jobMissing = cur => (jobOf(cur)?.files || []).filter(f => f.state === "failed");
const jobNoCard = f => `<span class="pvwrap"><span class="pvcard none"><span class="pvth"><span class="pvi">${jobIcon(f.kind, 28)}</span></span><span class="pvcm"><b>${esc(f.what)}</b><small class="not">${T("job.not_made")}</small></span></span></span>`;
// Over the cards: what is longer than its limit and what was not made, each with what to do about it.
function jobAbove(cur, row, last) {
  while (row.previousElementSibling?.matches(".jobover, .jobfail")) row.previousElementSibling.remove();
  const j = jobOf(cur); if (!j || !last || JOB_BUSY.has(cur.view.state)) return;
  const line = (cls, html) => { const d = document.createElement("div"); d.className = "upd " + cls; d.setAttribute("role", "status"); d.innerHTML = html; row.before(d); return $$("button", d); };
  for (const f of j.files.filter(jobOver)) {
    const [cut, allow] = line("jobover", `<p>${esc(T("job.over", {file: f.what, over: JOB_LEN(f.unit, jobOver(f))}))}</p><button class="btn primary">${esc(T("job.cut", {len: JOB_LEN(f.unit, f.limit)}))}</button><button class="btn">${esc(T("job.allow", {len: JOB_LEN(f.unit, f.length)}))}</button>`);
    cut.onclick = () => jobAsk(T("job.cut_ask", {file: ltr(f.path.split("/").pop() || f.what), len: JOB_LEN(f.unit, f.limit)}));
    allow.onclick = () => jobChange(cur, {op: "file", id: f.id, limit: f.length}, allow);
  }
  const gone = jobMissing(cur); if (!gone.length) return;
  const kept = j.files.filter(f => f.state === "made").length;
  const why = f => T("job.why_" + (JOB_WHY.includes(f.why) ? f.why : "other"));
  const [make] = line("jobfail", `<p>${gone.map(f => esc(T("job.fail", {file: f.what, why: why(f)}))).join("<br>")}${kept ? `<small>${esc(SAY([["job.kept", {n: kept}]]))}</small>` : ""}</p><button class="btn primary">${T(gone.length > 1 ? "job.make_them" : "job.make_it")}</button>`);
  make.onclick = () => jobAsk(T("job.make_ask", {files: gone.map(f => f.what).join(", ")}));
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
  const k = jobKey(cur) + (cur.view?.state || ""), had = cur.jobK; if (had === k) return;
  cur.jobK = k;
  if (had === undefined && !jobOf(cur)) return;
  for (const row of $$("#col .pvcards")) row._redraw?.();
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
  const mine = j && j.files.length > 1 && cur.jobTurn === cur.turn && !cur.stage, on = mine && JOB_BUSY.has(st) && !cur.overAt;
  const kept = mine && !JOB_BUSY.has(st) && cur.stopped && j.files.some(jobOpen);
  if (!on && !kept) { if (!(mine && cur.overAt && JOB_BUSY.has(st))) el?.remove(); return false; }
  if (!el) {
    el = document.createElement("section"); el.id = "jobNow"; el.className = "job"; el.setAttribute("aria-label", T("job.progress"));
    el.innerHTML = `<header><b></b><small></small></header><p class="say"><span class="dot run"></span><span></span></p><ul></ul><footer><span class="ft"></span><button class="btn sm" type="button"></button></footer>`;
    $("button", el).onclick = () => { if (!el.classList.contains("off")) return stopNow(); jobAsk(RESUME_NEXT); };
  }
  const mu = [...col.querySelectorAll(":scope > .msg-user")].pop(), line = mu?.nextElementSibling?.matches(".jobat") ? mu.nextElementSibling : mu;
  if (on && line && el.previousElementSibling !== line) line.after(el);
  if (kept && el !== col.lastElementChild) col.append(el);
  const secs = Math.max(0, Math.round((Date.now() - (cur.since || Date.now())) / 1000)), any = on && j.files.some(f => f.state === "making");
  el.classList.toggle("off", !on);
  setTxt($("header b", el), on ? SAY([["job.working_on", {n: j.files.length}]]) : T(cur.stopped === "closed" ? "job.stopped_closed" : "job.stopped"));
  setTxt($("header small", el), on ? jobMins(secs) : cur.stopTook ? T("job.after_time", {time: jobMins(cur.stopTook)}) : "");
  const say = $(".say", el); say.hidden = !on || any; if (!say.hidden) setTxt($("span:last-child", say), jobNow(cur));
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
