// Gate 13, all rows but the wheel's: does the line being read stay where it is? A real app, a model that is a script
// (tech/lab.py), and a reader who has scrolled up, stands at the end, leaves and comes back, or uses the keyboard.
// What is measured is the line itself: its place in the window at every painted frame, not the scroll position.
// Started by tech/scrolling.py, which makes the chats and files it reads:
//   node scroll_rows.js APP_PORT MODEL_PORT SETUP.json OUT.json     (ENGINE=webkit, SIZE=1440x900, ZOOM=1.25, ONLY=regex)
// Prints one line a check, FIND for a fault, and "N/M passed"; exits 1 on a finding, 2 when it could not look.
const pw = require("playwright"), fs = require("fs"), http = require("http");
const [port, mport, setupFile, outFile] = process.argv.slice(2), SET = JSON.parse(fs.readFileSync(setupFile, "utf8"));
const ENGINE = process.env.ENGINE || "chromium", ONLY = process.env.ONLY ? new RegExp(process.env.ONLY) : null;
const [W, H] = (process.env.SIZE || "1440x900").split("x").map(Number), ZOOM = +(process.env.ZOOM || 1);
const VIEW = {viewport: {width: Math.round(W / ZOOM), height: Math.round(H / ZOOM)}, ...(ZOOM !== 1 ? {deviceScaleFactor: ZOOM} : {})};
const BASE = `http://127.0.0.1:${port}`, sleep = ms => new Promise(r => setTimeout(r, ms));
const rows = [];
const say = (row, where, ok, said) => { rows.push({row, where, ok, said}); console.log(`${ok ? "ok  " : "FIND"} ${row} :: ${where} :: ${said}`); };
const lab = (path, body) => new Promise((ok, bad) => { const q = http.request({host: "127.0.0.1", port: mport, path, method: "POST", headers: {"Content-Type": "application/json"}}, r => { r.resume(); r.on("end", ok); }); q.on("error", bad); q.end(JSON.stringify(body)); });
let nTag = 0; const run = `${Date.now()}`.slice(-6).replace(/\d/g, d => "bcdfghjklm"[+d]);
const newTag = () => `(ref q${run}${String(nTag++).replace(/\d/g, d => "bcdfghjklm"[+d])}z)`;

// ---- in the page
const INIT = () => {
  try { localStorage.setItem("mp_permsAsked", "1"); localStorage.setItem("mp_onbDone", "1"); } catch (e) {}
  const L = window.__L = {};
  const box = sel => typeof sel === "string" ? document.querySelector(sel) : sel;
  const nodes = b => { const w = document.createTreeWalker(b, NodeFilter.SHOW_TEXT, {acceptNode: n => n.data.trim().length > 7 && (!n.parentElement.checkVisibility || n.parentElement.checkVisibility()) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT}), out = []; while (w.nextNode()) out.push(w.currentNode); return out; };
  const at = n => { const r = document.createRange(); r.selectNodeContents(n); const c = r.getClientRects()[0]; return c && c.height ? c : null; };
  // the line of text nearest to `frac` of the way down that a person can see: its words, which one of equal lines it is
  L.line = (sel, frac = .4, rx = "") => {
    const b = box(sel); if (!b) return null; const br = b.getBoundingClientRect(), want = br.top + br.height * frac, re = rx ? new RegExp(rx) : null;
    let best = null; const all = nodes(b);
    all.forEach(n => { if (re && !re.test(n.data)) return; const r = at(n); if (!r || r.top < br.top + 4 || r.bottom > br.bottom - 4 || r.left >= br.right) return;
      const d = Math.abs(r.top - want); if (best && d >= best.d) return; const hit = document.elementFromPoint(Math.min(r.left + Math.min(r.width / 2, 60), br.right - 2), r.top + r.height / 2); if (!hit || !(hit === n.parentElement || hit.contains(n) || n.parentElement.contains(hit))) return; best = {d, n, top: r.top}; });
    if (!best) return null; const same = all.filter(n => n.data === best.n.data);
    return L.key = {sel, text: best.n.data, i: same.indexOf(best.n), node: best.n, top: best.top - br.top};
  };
  L.where = key => { const b = box(key.sel); if (!b) return null; if (!key.node?.isConnected) { const same = nodes(b).filter(n => n.data === key.text); key.node = same[key.i] || same[0]; }
    if (!key.node) return null; const r = at(key.node); return r ? r.top - b.getBoundingClientRect().top : null; };
  // from here on, in every frame as it is painted (inside the painting step, after the page's own corrections: a ResizeObserver made anew
  // for each frame is the last to be called; a look between two paintings sees what no person sees): where is the line, how far is the end
  L.all = sel => { const b = box(sel), br = b.getBoundingClientRect(); return nodes(b).map(n => [n.data, at(n)]).filter(x => x[1] && x[1].top >= br.top - 2 && x[1].bottom <= br.bottom).map(x => [x[0], x[1].top - br.top]); };
  L.watch = (sel, key) => { const w = L.w = {on: true, key, from: key ? L.where(key) : null, f: [], gone: 0, end: 0, back: 0, backs: [], t0: performance.now()}; let tail = null, tailTop = 0;
    const read = () => { if (!w.on) return; const b = box(sel); if (!b) { w.gone++; return; } const t = Math.round(performance.now() - w.t0);
      if (key) { const y = L.where(key); if (y === null) w.gone++; else { const last = w.f[w.f.length - 1]; if (!last || Math.abs(last[1] - y) > .4) w.f.push([t, y, b.scrollTop, b.scrollHeight]); } }
      const gap = b.scrollHeight - b.scrollTop - b.clientHeight; w.end = gap; w.ends = w.ends || []; if (gap > 2) w.ends.push([t, Math.round(gap)]);
      // for a reader at the end: a line that was on screen never goes down again
      if (!key) { if (tail && tail.isConnected) { const r = at(tail); if (r) { const d = r.top - tailTop; if (d > 2) w.backs.push([t, Math.round(d), tail.data.slice(0, 30)]); } }
        const br = b.getBoundingClientRect(); const c = nodes(b); tail = null; for (let i = c.length - 1; i >= 0 && i > c.length - 60; i--) { const r = at(c[i]); if (r && r.bottom < br.bottom - 40 && r.top > br.top && !c[i].parentElement.closest("#working,.waitnote,.run,.work,.appr,.qcard")) { tail = c[i]; tailTop = r.top; break; } } }
    };
    const pr = document.createElement("div"); pr.style.cssText = "position:fixed;left:-99px;top:0;width:1px;height:1px"; document.body.append(pr); w.looks = 0; let ro = null;
    const f = () => { ro?.disconnect(); if (!w.on) return pr.remove(); ro = new ResizeObserver(() => { if (w.on) { w.looks++; read(); } }); ro.observe(pr); requestAnimationFrame(f); }; requestAnimationFrame(f); };
  L.stop = () => { const w = L.w; w.on = false; const now = w.key ? L.where(w.key) : null, off = w.f.map(x => [x[0], Math.round(x[1] - w.from)]), far = off.reduce((a, x) => Math.abs(x[1]) > Math.abs(a[1]) ? x : a, [0, 0]);
    return {from: w.from, looks: w.looks, now, moved: now === null || w.from === null ? null : Math.round((now - w.from) * 10) / 10, far: far[1], farAt: far[0], jumps: off.filter((x, i) => i && Math.abs(x[1] - off[i - 1][1]) > 1).length, gone: w.gone, text: w.key?.text.slice(0, 40), endGap: Math.round(w.end), ends: (w.ends || []), backs: w.backs}; };
  L.still = (sel, ms = 350) => new Promise(done => { let last = NaN, since = performance.now(); const t0 = since; const f = () => { const b = box(sel), v = b ? b.scrollTop + b.scrollHeight * 1e-7 : -1, n = performance.now(); if (v !== last) { last = v; since = n; } if (n - since > ms || n - t0 > 8000) done(b ? b.scrollTop : null); else requestAnimationFrame(f); }; f(); });
};
let p, ctx, br, errs = [];
const ev = (f, a) => p.evaluate(f, a);
const still = (sel = "#conv", ms = 350) => ev(([s, m]) => __L.still(s, m), [sel, ms]);
const line = async (frac = .4, sel = "#conv", rx = "") => ev(([s, f, r]) => { const k = __L.line(s, f, r); return k && {text: k.text, top: k.top}; }, [sel, frac, rx]);
const watch = (sel = "#conv", keyed = true) => ev(([s, k]) => __L.watch(s, k ? __L.key : null), [sel, keyed]);
const stop = () => ev(() => __L.stop());
async function wheelAt(sel, dy, n = 1, pause = 60, fx = .5, fy = .5) {
  const r = await ev(s => { const b = document.querySelector(s).getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; }, sel);
  await p.mouse.move(r[0] + r[2] * fx, r[1] + r[3] * fy);
  for (let i = 0; i < n; i++) { await p.mouse.wheel(0, dy); await sleep(pause); }
  await still(sel);
}
const openChat = async id => { await ev(id => openThread(id), id); await p.waitForFunction(id => S.cur && S.cur.id === id && S.cur.view && !S.cur.stage && !S.cur.slicing && !S.settling && document.querySelector("#col .msg-ai, #col .msg-user"), id, {timeout: 60000}); await sleep(500); await still(); };
const idle = (id, ms = 90000) => p.waitForFunction(id => { const t = S.threads.find(t => t.id === id); return S.cur && S.cur.id === id ? S.cur.view && ["idle", "error"].includes(S.cur.view.state) && !S.cur.busy : t && ["idle", "error"].includes(t.state); }, id, {timeout: ms});
// what a person types and sends, with what the model will do for it
const send = async (id, text, steps) => { const tag = newTag(); await lab("/lab/case", {tag, steps}); if (await ev(id => !(S.cur && S.cur.id === id && S.view === "chat"), id)) throw new Error("the chat to write in is not open");
  await p.click("#input"); await ev(t => { const i = document.querySelector("#input"); i.value = t; i.dispatchEvent(new Event("input", {bubbles: true})); }, `${text} ${tag}`); await p.keyboard.press("Enter"); await p.waitForFunction(t => document.querySelector("#col").textContent.includes(t), tag, {timeout: 20000}); };
// the turn is over, whatever page is open
const done = async (id, ms = 60000) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { const s = await ev(id => api(`/api/agent/${id}?since=1000000000`).then(v => v.state, () => ""), id); if (["idle", "error"].includes(s)) return true; await sleep(150); } return false; };
const go = name => lab("/lab/go", {name});
const text = (part, n, long = false) => Array.from({length: n}, (_, i) => `Line ${i + 1} of part ${part}: rent, margin and cash for the month${long ? ", with a remark that is long enough to need a second row on a narrow window and says nothing new about the case" : ""}.`).join("\n\n");
const TABLE = (part, n) => `| Month of ${part} | Rent | Margin | Cash |\n|---|---|---|---|\n` + Array.from({length: n}, (_, i) => `| ${part} month ${i + 1} | ${1000 + i * 7} | ${20 + i} | ${3000 - i * 11} |`).join("\n");
const rx = "^(Line \\d+ of part|\\w+ month \\d+)";
const why = sel => ev(s => { const b = document.querySelector(s), r = b.getBoundingClientRect(), h = document.elementFromPoint(r.left + r.width / 2, r.top + r.height * .4); const k = [...document.querySelectorAll("#col p")].find(e => { const q = e.getBoundingClientRect(); return q.top > r.top + 200; }), q = k?.getBoundingClientRect(), t = q && document.elementFromPoint(q.left + 3, q.top + 8); return `${q && [q.left, q.top, q.width, q.height].map(Math.round)} hit ${t?.tagName}#${t?.id}.${t?.className}; ${s} at ${Math.round(b.scrollTop)} of ${b.scrollHeight - b.clientHeight}, in the middle ${h?.tagName}.${h?.className} "${(h?.textContent || "").slice(0, 40)}", view ${S.view}`; }, sel);
const unseen = r => r.looks < 5 ? `NOT MEASURED: only ${r.looks} painted frames were read` : "";
const verdict = (row, where, r, px = 1) => { if (unseen(r)) return say(row, where, false, unseen(r)); const bad = r.moved === null || Math.abs(r.moved) > px || Math.abs(r.far) > px;
  say(row, where, !bad, bad ? `"${r.text}" ${r.moved === null ? "is no longer there" : `ended ${r.moved} px away`}, at most ${r.far} px away after ${r.farAt} ms, ${r.jumps} jumps` : `"${r.text}" stayed (${r.far} px)`); };
const atEnd = (row, where, r) => { if (unseen(r)) return say(row, where, false, unseen(r)); const late = r.ends.filter(x => x[1] > 40), bad = r.endGap > 8 || late.length > 6 || r.backs.length;
  say(row, where, !bad, bad ? [r.endGap > 8 ? `left ${r.endGap} px above the newest line` : "", late.length > 6 ? `behind the newest line in ${late.length} frames, by up to ${Math.max(...late.map(x => x[1]))} px` : "", r.backs.length ? `the text went back ${r.backs.length} times, by up to ${Math.max(...r.backs.map(x => x[1]))} px ("${r.backs[0][2]}" after ${r.backs[0][0]} ms)` : ""].filter(Boolean).join("; ") : "the newest line stayed in view"); };

// ---- what can happen in a chat while somebody reads. Each: the steps of the model; g(name) is a point the test lets go.
let G = 0; const K = () => `${run}${G}`;                 // the words of this run only: the chat keeps those of the runs before
const happen = {
  "a reply is written": g => [{wait: g, text: `${text("reply" + K(), 12, true)}\n\n${TABLE("reply" + K(), 9)}\n\n\`\`\`python\n${Array.from({length: 14}, (_, i) => `rent_${i} = ${i} * margin`).join("\n")}\n\`\`\`\n\n${text("tail" + K(), 10)}`, wps: 45}],
  "a long reply is written to its end": g => [{wait: g, text: text("reply" + K(), 40, true), wps: 90, hold: g + "end"}],
  "steps open and close": g => [{wait: g, text: `Line 1 of part work${K()}: I look at the files first.`, calls: [["shell", {command: "ls; sleep 1"}]]}, {text: `Line 2 of part work${K()}: now the figures.`, calls: [["shell", {command: "cat notes.md; sleep 1"}], ["shell", {command: "wc -l notes.md; sleep 1"}]]}, {text: text("work" + K(), 4)}],
  "a file card appears": g => [{wait: g, calls: [["shell", {command: `python3 -c "import docx; d=docx.Document(); d.add_paragraph('Rent rose.'); d.save('memo-${G}.docx')"`}]]}, {text: `Line 1 of part card${K()}: the memo is ready, memo-${G}.docx.`}],
  "a question appears": g => [{wait: g, calls: [["ask_user", {questions: [{question: "Which months do you want?", header: "Months", options: [{label: "All twelve", recommended: true}, {label: "The last six"}]}]}]]}, {text: `Line 1 of part asked${K()}: all twelve it is.`}],
  "a plan changes": g => [{wait: g, calls: [["update_plan", {plan: [{step: "Read the rents", status: "in_progress"}, {step: "Write the memo", status: "pending"}, {step: "Check it", status: "pending"}]}]]}, {calls: [["update_plan", {plan: [{step: "Read the rents", status: "completed"}, {step: "Write the memo", status: "in_progress"}, {step: "Check it", status: "pending"}]}]]}, {calls: [["update_plan", {plan: [{step: "Read the rents", status: "completed"}, {step: "Write the memo", status: "completed"}, {step: "Check it", status: "completed"}]}]]}, {text: `Line 1 of part plan${K()}: all done.`}],
  "the model breaks off and writes the reply again": g => [{wait: g, fault: "half", text: text("again" + K(), 14, true), wps: 90}, {text: text("again" + K(), 14, true), wps: 90}],
};
happen["an approval appears and is given"] = g => [{wait: g, text: `Line 1 of part appr${K()}: I write the note now.`, calls: [["shell", {command: "echo hello > note.txt; rm -f old.txt"}]]}, {text: text("appr" + K(), 6), wps: 60}];
const events = () => Array.from({length: +(process.env.REPEAT || 1)}, () => Object.entries(happen).filter(x => !process.env.EVENT || new RegExp(process.env.EVENT).test(x[0]))).flat();
const chatFor = name => /question/.test(name) ? SET.asker : /approval/.test(name) ? SET.asks : SET.reader;
const answer = async () => { await p.waitForFunction(() => document.querySelector("#col .qcard:not(.done), #col .appr:not(.done), .qcard:not(.done), .appr:not(.done)"), null, {timeout: 45000}); await sleep(700);
  await ev(() => { const q = document.querySelector(".qcard:not(.done) .qsend"), a = document.querySelector(".appr:not(.done) .btn.primary, .appr:not(.done) .btn"); if (!(q || a)) throw new Error("no button on the card"); (q || a).click(); }); };

const ROWS = {
  // rows 2 and 3 of the table
  "reading further up": async () => {
    for (const [name, steps] of events()) for (const spot of ["an earlier reply", "the reply being written"]) { const id = chatFor(name); await openChat(id);
      if (spot === "the reply being written" && !/written|again/.test(name)) continue; if (spot === "an earlier reply" && /to its end/.test(name)) continue;
      G++; const g = `g${run}${G}`; let sc;
      await ev(() => { S.pinned = true; const c = document.querySelector("#conv"); c.scrollTop = c.scrollHeight; }); await still();
      if (spot === "an earlier reply") { await send(id, `Row ${"abcdefghijklmnop"[G % 16]}, please`, steps(g)); await sleep(900); await wheelAt("#conv", -300, 4); await still(); if (!await line(.4, "#conv", rx)) { say("reading further up", name, false, "no line to read"); continue; } await watch(); await go(g); }
      else { await send(id, `Row ${"abcdefghijklmnop"[G % 16]}, please`, steps(g)); await go(g); const far = /to its end/.test(name); await p.waitForFunction(k => document.querySelector("#conv").textContent.includes(k), `Line ${far ? 40 : 9} of part ${(name.includes("again") ? "again" : "reply") + K()}`, {timeout: 60000}); if (far) { await wheelAt("#conv", -250, 1, 30); await wheelAt("#conv", 120, 1, 30); } else await wheelAt("#conv", -120, 4, 30); await still("#conv", 60); if (!await line(.4, "#conv", rx)) { say("reading further up", name + ", " + spot, false, "no line to read"); continue; } await watch(); }
      const wk = await ev(() => { const w = document.querySelector("#working"), c = document.querySelector("#conv").getBoundingClientRect(); if (!w) return "is not there"; const r = w.getBoundingClientRect(); return `${Math.round(r.height)} px high, ${r.bottom < c.top ? "above the view" : "in view"}`; });
      if (/to its end/.test(name)) { await sleep(400); await go(g + "end"); }
      if (/question|approval/.test(name)) await answer().catch(e => say("reading further up", name, false, "the card could not be answered: " + e.message.split("\n")[0]));
      await idle(id).catch(() => say("reading further up", name, false, "the turn did not end")); await sleep(1800);
      if (/to its end/.test(name) && !/above/.test(wk)) { await stop(); say("reading further up", name, false, `not looked at: the working line ${wk}`); continue; } const r = await stop(); r.text += wk ? ` (the working line ${wk})` : ""; verdict("reading further up", `${name}, reading ${spot}`, r);
    }
    if (process.env.EVENT && !/picture|step above/.test(process.env.EVENT)) return; const id = SET.reader;
    // a picture that comes late, above the line being read
    await p.delay(/\/raw\?.*late\.png/, 2500); await openChat(SET.other); await ev(id => openThread(id), SET.picture); await sleep(700); await wheelAt("#conv", -250, 2, 40); await line(.6, "#conv", rx); await watch(); await sleep(4500); verdict("reading further up", "a picture above arrives 2.5 s late", await stop()); await p.delay(null, 0);
    // a step above the reader is opened (the page does it by itself for a step that failed; here by the same element)
    await openChat(id); await wheelAt("#conv", -200, 3); await line(.5, "#conv", rx); await watch();
    const n = await ev(() => { const top = document.querySelector("#conv").getBoundingClientRect().top; const d = [...document.querySelectorAll("#col details.work")].filter(e => e.getBoundingClientRect().bottom < top).pop(); if (!d) return 0; d.open = !d.open; return 1; });
    await sleep(900); if (n) verdict("reading further up", "a step above the reader opens", await stop()); else { await stop(); say("reading further up", "a step above the reader opens", false, "no step above the reader to open"); }
  },
  "at the end": async () => {
    for (const [name, steps] of events()) { const id = chatFor(name); await openChat(id); G++; const g = `g${run}${G}`;
      await ev(() => scrollConv.length > 1 ? scrollConv(S.cur, true) : scrollConv(true)); await still(); await send(id, `End ${"abcdefghijklmnop"[G % 16]}, please`, steps(g)); await sleep(900); await watch("#conv", false); await go(g); if (/to its end/.test(name)) { await p.waitForFunction(k => document.querySelector("#conv").textContent.includes(k), `Line 40 of part reply${K()}`, {timeout: 60000}); await sleep(600); await go(g + "end"); }
      if (/question|approval/.test(name)) await answer().catch(e => say("at the end", name, false, "the card could not be answered: " + e.message.split("\n")[0]));
      await idle(id).catch(() => say("at the end", name, false, "the turn did not end")); await sleep(1500); atEnd("at the end", name, await stop());
    }
  },
  // the lead's first suspicion: a chat that works out of sight moves the page that is open
  "a page while a chat works": async () => {
    const id = SET.reader, pages = ["projects", "artifacts", "scheduled", "plugins", "memory", "work"].map(x => [x, `goPage('${x}')`, "#conv"]);
    for (const s of ["appearance", "permissions", "memory", "models", "features"]) pages.push(["settings " + s, `openSettings('${s}')`, ""]);
    for (const [name, how, sel0] of pages) { if (process.env.PAGE && !new RegExp(process.env.PAGE).test(name)) continue; G++; const g = `g${run}${G}`;
      await openChat(id); await ev(() => scrollConv.length > 1 ? scrollConv(S.cur, true) : scrollConv(true)); await send(id, `Page ${"abcdefghijklmnop"[G % 16]}, please`, [{wait: g, calls: [["shell", {command: "ls; sleep 1"}]]}, {text: text("page" + G, 14, true), wps: 90}]); await sleep(500);
      await ev(new Function(`return ${how}`)); await sleep(1500);
      const sel = sel0 || await ev(() => { const e = [...document.querySelectorAll(".scrim *")].filter(e => /(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.clientHeight > 200).sort((a, b) => b.clientHeight * b.clientWidth - a.clientHeight * a.clientWidth)[0]; if (!e) return ""; e.id = e.id || "scr-under-test"; return "#" + e.id; });
      if (!sel) { say("a page while a chat works", name, false, "its scrolling part was not found"); await go(g); await idle(id).catch(() => {}); continue; }
      // a page that is short in this home is made long, as with many entries
      await ev(s => { const b = document.querySelector(s), c = s === "#conv" ? document.querySelector("#col") : b; if (b.scrollHeight < b.clientHeight * 2) { const e = document.createElement("div"); e.innerHTML = Array.from({length: 60}, (_, i) => `<p style="height:40px;margin:0">Line ${i + 1} of part filler: one more entry</p>`).join(""); c.append(e); } }, sel);
      await ev(s => { const b = document.querySelector(s); b.scrollTop = (b.scrollHeight - b.clientHeight) / 2; }, sel); await still(sel);
      if (!await line(.4, sel)) { say("a page while a chat works", name, false, "no line to read: " + await why(sel)); await go(g); await idle(id).catch(() => {}); continue; }
      await watch(sel); await go(g); const ended = await done(id); await sleep(1500);      // the server is asked: the list in the window may lag
      const r = await stop(); if (!ended) say("a page while a chat works", name, false, "the turn behind it did not end"); else verdict("a page while a chat works", name, r); await ev(() => { document.querySelectorAll(".scrim").forEach(s => s.querySelector("[data-close], .x, .close")?.click()); }); await p.keyboard.press("Escape"); await sleep(300);
    }
  },
  // a page opened in the first frames after a chat was drawn (a quick click, a slow computer): what still runs for the chat leaves the page alone
  "a page right after a chat": async () => { const k = "a page right after a chat";
    await ev(() => { if (window.__race) return; window.__race = 1; const was = scrollConv; scrollConv = function (...f) { const r = was(...f), a = window.__at; if (a && f.includes(true) && S.settling && S.cur && S.cur.id === a.id) { window.__at = null; let n = a.frames; const step = () => { if (n-- > 0) return requestAnimationFrame(step); goPage(a.pg); let far = 0; const c = () => document.querySelector("#conv"), t = setInterval(() => { far = Math.max(far, c().scrollTop); }, 15); setTimeout(() => { clearInterval(t); a.done({top: Math.round(c().scrollTop), most: Math.round(far), end: c().scrollHeight - c().clientHeight}); }, 1500); }; setTimeout(step, 0); } return r; }; });
    for (const panel of [false, true]) for (const frames of [0, 1, 2]) for (const pg of ["plugins", "memory"]) { await openChat(SET.other); if (panel) { await ev(() => togglePanel("files", true)); await sleep(900); }
      const r = await ev(([id, pg, frames]) => new Promise(done => { window.__at = {id, pg, frames, done}; openThread(id); setTimeout(() => done(null), 9000); }), [SET.reader, pg, frames]), where = `${pg}, ${frames} frames after the chat${panel ? ", side panel open" : ""}`;
      say(k, where, !!r && r.end > 100 && r.most <= 1, !r ? "the moment did not come" : r.end <= 100 ? "the page is too short to say" : r.most > 1 ? `the page was thrown to ${r.most} of ${r.end} px` : `stays at its top (${r.end} px to scroll)`);
      if (panel) { await openChat(SET.other); await ev(() => { if (S.panel) togglePanel("files", false); }); await sleep(300); } } },
  "leaving and coming back": async () => {
    const id = SET.reader, k = "leaving and coming back"; const put = async () => { await openChat(id); await wheelAt("#conv", -350, 5); await sleep(300); const l = await line(.4, "#conv", rx); if (!l) throw new Error("no line to read"); return l; };
    const back = async (where, l, px = 1) => { await still("#conv", 600); const now = await ev(() => { const k = __L.key || window.__K; return __L.where({...k, node: null}); }); const d = now === null ? null : Math.round((now - l.top) * 10) / 10; say(k, where, d !== null && Math.abs(d) <= px, d === null ? `"${l.text.slice(0, 40)}" is not drawn` : `"${l.text.slice(0, 40)}" is ${d} px from where it was`); };
    let l = await put(); await openChat(SET.other); await openChat(id); await back("another chat", l);
    l = await put(); await ev(() => { openThread(window.__o); }, 0).catch(() => {}); await ev(([a, b]) => { openThread(a); openThread(b); }, [SET.other, id]); await sleep(1500); await back("another chat and back at once", l);
    for (const pg of ["plugins", "memory"]) { l = await put(); await ev(x => goPage(x), pg); await sleep(1200); await openChat(id); await back("the page " + pg, l); }
    l = await put(); await ev(() => openSettings("appearance")); await sleep(900); await p.keyboard.press("Escape"); await sleep(600); await back("Settings", l);
    const held = async (where, was) => { await still("#conv", 600); const now = new Map(await ev(() => __L.all("#conv"))), d = was.filter(x => now.has(x[0])).map(x => [x[0], Math.round((now.get(x[0]) - x[1]) * 10) / 10]).sort((a, b) => Math.abs(a[1]) - Math.abs(b[1])); say(k, where, d.length > 0 && Math.abs(d[0][1]) <= 2, d.length ? `"${d[0][0].slice(0, 40)}" is ${d[0][1]} px from where it was; the one furthest off ${d[d.length - 1][1]} px (the lines wrap)` : "none of the lines that were in view is in view"); };
    l = await put(); let was = await ev(() => __L.all("#conv")); await ev(f => openPreview(curRoot(), f), "notes.docx"); await sleep(2500); await held("a preview is opened", was); await ev(() => closePreview()); await sleep(1000); await back("the preview is closed again", l, 2);
    l = await put(); was = await ev(() => __L.all("#conv")); await p.setViewportSize({width: Math.round(VIEW.viewport.width * .7), height: VIEW.viewport.height}); await sleep(900); await held("the window is made narrower", was);
    await p.setViewportSize(VIEW.viewport); await sleep(900); await back("the window is made wide again", l, 2);
    l = await put(); await sleep(1500); await p.reload(); await p.waitForFunction(() => typeof S !== "undefined" && S.booted, null, {timeout: 60000}); await sleep(1500); await openChat(id); await ev(t => { window.__K = {sel: "#conv", text: t, i: 0}; }, l.text); await still("#conv", 600);
    { const now = await ev(() => __L.where({...window.__K, node: null})); say(k, "the app is opened again", now !== null && Math.abs(now - l.top) <= 1, now === null ? "the line is not drawn" : `"${l.text.slice(0, 40)}" is ${Math.round(now - l.top)} px from where it was`); }
  },
  "a preview made again": async () => {
    const id = SET.reader, k = "a preview made again"; await openChat(id);
    const pick = new RegExp(process.env.EVENT || ".");      // EVENT=deck, memo, sheet or clicked
    for (const [name, file, cmd] of SET.previews) { if (!pick.test(name)) continue;
      await ev(f => openPreview(curRoot(), f), file);
      const sel = await p.waitForFunction(() => { const e = [...document.querySelectorAll("#pvStage *")].filter(e => /(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 60 && e.clientHeight > 150).sort((a, b) => b.clientWidth - a.clientWidth)[0]; return !!e; }, null, {timeout: 90000}).then(() => ev(() => { const e = [...document.querySelectorAll("#pvStage *")].filter(e => /(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 60 && e.clientHeight > 150).sort((a, b) => b.clientWidth - a.clientWidth)[0]; return "." + e.className.trim().split(/\s+/)[0]; })).catch(() => "");
      if (!sel) { say(k, name, false, "the preview did not open"); continue; }
      await sleep(1500);
      if (name === "sheet") { await ev(() => { const t = [...document.querySelectorAll("#pvTabs button")]; t[24]?.click(); }); await sleep(1200); }
      await wheelAt("#pvStage " + sel, 260, 5); await sleep(900);
      const look = () => ev(s => { const b = document.querySelector("#pvStage " + s); if (!b) return null; return {top: Math.round(b.scrollTop), max: b.scrollHeight - b.clientHeight, count: document.querySelector(".dv-count")?.textContent || "", tab: document.querySelector("#pvTabs .on, #pvTabs [aria-selected=true]")?.textContent || ""}; }, sel);
      const a = await look(); await send(id, "Make it again, please", [{calls: [["shell", {command: cmd}]]}, {text: `Line 1 of part made${++G}: it is made again.`}]);
      let worst = 0, gone = 0; const t0 = Date.now(); let b = a, mid = "";
      while (Date.now() - t0 < 14000) { b = await look(); if (!b) gone++; else { if (Math.abs(b.top - a.top) > worst) worst = Math.abs(b.top - a.top); if (b.tab !== a.tab || b.count !== a.count) mid = `${b.tab || b.count}`; } await sleep(60); }
      const bad = !b || Math.abs(b.top - a.top) > 1 || worst > 1 || b.tab !== a.tab || b.count !== a.count || a.top === 0;
      say(k, name, !bad, bad ? `was at ${a.top} of ${a.max} ${a.count || a.tab}, is at ${b ? `${b.top} of ${b.max} ${b.count || b.tab}` : "nothing"}, at most ${worst} px away${mid ? `, for a moment on ${mid}` : ""}${gone ? `, empty in ${gone} looks` : ""}` : `stayed at ${a.top} of ${a.max} ${a.count || a.tab}`);
      await idle(id).catch(() => {});
    }
    await ev(() => closePreview()); await sleep(500);
    // a file clicked while its chat is still being drawn: once the preview was made and cleared again
    for (const wait of pick.test("clicked") ? [0, 40, 150, 400] : []) { await openChat(SET.other); await ev(([id, f, w, root]) => { openThread(id); setTimeout(() => openPreview(root, f), w); }, [SET.long, "notes.docx", wait, SET.root]); const seen = await ev(() => new Promise(done => { const t0 = performance.now(); let drawn = 0, cleared = 0, last = false; const f = () => { const t = performance.now() - t0, st = document.querySelector("#pvStage"), now = !!(PVX.open && st && (st.querySelector("img, canvas, table") || (st.textContent || "").trim().length > 60)); if (now && !drawn) drawn = t; if (last && !now) cleared++; last = now; if (drawn && t - drawn > 3000 || t > 30000) done({drawn: Math.round(drawn), cleared, now, open: !!PVX.open}); else setTimeout(f, 15); }; f(); }));
      const ok = seen.now && !seen.cleared;
      say(k, `a file clicked ${wait} ms after its long chat`, ok, ok ? `drawn after ${seen.drawn} ms and stays` : seen.drawn ? `drawn after ${seen.drawn} ms, then empty again ${seen.cleared} times, ${seen.now ? "and back" : "and not back"}` : `not drawn in 30 s: ${JSON.stringify(seen)}`); await ev(() => closePreview()); await sleep(300); }
  },
  "a part inside reaches its end": async () => {
    const k = "a part inside reaches its end"; await openChat(SET.wide);
    // in the chat: a wide table and a long code box. A wheel over them goes to the part first, and after a rest to the chat.
    const inner = await ev(() => { const c = document.querySelector("#conv"), out = []; c.scrollTop = 0; [...document.querySelectorAll("#col .tblw, #col pre")].forEach((e, i) => { const s = getComputedStyle(e); e.id = e.id || "inner" + i; out.push({sel: "#" + e.id, what: e.matches("pre") ? "code box" : "wide table", tall: e.scrollHeight > e.clientHeight + 4 && /(auto|scroll)/.test(s.overflowY), wide: e.scrollWidth > e.clientWidth + 4}); }); return out; });
    for (const x of inner.slice(0, 6)) { await ev(s => { const e = document.querySelector(s); e.scrollIntoView({block: "center"}); S.pinned = false; }, x.sel); await sleep(300); const t = () => ev(s => [document.querySelector("#conv").scrollTop, document.querySelector(s).scrollTop], x.sel);
      const r = await ev(s => { const b = document.querySelector(s).getBoundingClientRect(), c = document.querySelector("#conv").getBoundingClientRect(); return [b.left + Math.min(b.width, c.width) / 2, (Math.max(b.top, c.top) + Math.min(b.bottom, c.bottom)) / 2]; }, x.sel); await p.mouse.move(r[0], r[1]);
      if (x.tall) { for (let i = 0; i < 40; i++) { await p.mouse.wheel(0, 120); await sleep(16); } await still(); }
      await sleep(900); const a = await t(); await p.mouse.wheel(0, 80); await still(); await sleep(200); await p.mouse.wheel(0, -160); await still(); await sleep(200); const b = await t(); await p.mouse.move(r[0], r[1]);
      const went = Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]); say(k, `${x.what}${x.tall ? ", tall" : ""}${x.wide ? ", wide" : ""} in a chat`, went > 40, went > 40 ? "the wheel goes on over it" : `the wheel does nothing over it (chat ${a[0]} to ${b[0]})`); }
    if (!inner.length) say(k, "wide table or code box in a chat", false, "none found");
    // over the page: menus, dialogs, the side panel, the preview. At their end the page under them stays where it is.
    const over = [["search", "openSearch()"], ["settings", "openSettings('appearance')"], ["model menu", "click #mPill"], ["attach menu", "click #attBtn"], ["side panel", "togglePanel('files', true)"], ["preview", "openPreview(curRoot(), 'notes.docx')"], ["message box", "(() => { const i = document.querySelector('#input'); i.value = Array.from({length: 60}, (_, k) => 'row ' + k).join('\\n'); i.dispatchEvent(new Event('input', {bubbles: true})); })()"], ["sidebar", "0"]];
    for (const [name, how] of over) { await ev(() => { const c = document.querySelector("#conv"); S.pinned = false; c.scrollTop = c.scrollHeight / 2; }); if (how.startsWith("click ")) await p.click(how.slice(6)).catch(() => {}); else await ev(new Function(`return ${how}`)); await sleep(name === "preview" ? 4000 : 1000);
      const spot = await ev(n => { const root = {search: ".scrim", settings: ".scrim", "model menu": "#pop, .menu, [role=menu]", "attach menu": "#pop, .menu, [role=menu]", "side panel": "#panel", preview: "#pvp", "message box": "#input", sidebar: "#sideList"}[n], r = document.querySelector(root); if (!r) return null;
        const c = [r, ...r.querySelectorAll("*")].filter(e => /(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 4 && e.clientHeight > 30).sort((a, b) => b.clientHeight - a.clientHeight)[0] || r; const b = c.getBoundingClientRect(); return {x: b.left + b.width / 2, y: b.top + Math.min(b.height, innerHeight - b.top) / 2, scrolls: c !== r || c.scrollHeight > c.clientHeight + 4, w: b.width}; }, name);
      if (!spot || !spot.w) { say(k, name, false, "not found"); continue; }
      const was = await ev(() => document.querySelector("#conv").scrollTop); await p.mouse.move(spot.x, spot.y); for (let i = 0; i < 45; i++) { await p.mouse.wheel(0, 200); await sleep(14); } await sleep(700); for (let i = 0; i < 3; i++) { await p.mouse.wheel(0, 120); await sleep(200); }
      await still(); const now = await ev(() => document.querySelector("#conv").scrollTop), d = Math.round(now - was);
      say(k, `${name} over the chat`, Math.abs(d) <= 1, Math.abs(d) <= 1 ? "the chat under it stays" : `the chat under it ran on by ${d} px`);
      await ev(n => { if (n === "preview") closePreview(); if (n === "side panel") togglePanel("files", false); if (n === "message box") { const i = document.querySelector("#input"); i.value = ""; i.dispatchEvent(new Event("input", {bubbles: true})); } document.querySelectorAll(".scrim").forEach(s => s.remove()); if (typeof closePop === "function") closePop(); }, name); await p.keyboard.press("Escape"); await sleep(400); }
  },
  keyboard: async () => {
    const k = "keyboard"; const T = s => ev(s => document.querySelector(s).scrollTop, s);
    const views = [["a chat, as it opens", () => openChat(SET.wide), "#conv", ["PageUp", "PageDown"]], ["a chat, the message box left", async () => { await openChat(SET.wide); await ev(() => document.activeElement.blur()); }, "#conv", null]];
    for (const pg of ["plugins", "memory"]) views.push(["the page " + pg, async () => { await ev(x => goPage(x), pg); await sleep(1300); await ev(() => { const c = document.querySelector("#col"); if (document.querySelector("#conv").scrollHeight < 2400) { const e = document.createElement("div"); e.innerHTML = "<p style='height:40px;margin:0'>one more entry</p>".repeat(60); c.append(e); } }); }, "#conv", null]);
    views.push(["settings", async () => { await ev(() => openSettings("permissions")); await sleep(1200); }, "SET", null]);
    views.push(["a preview", async () => { await openChat(SET.reader); await ev(() => openPreview(curRoot(), "notes.docx")); await sleep(5000); }, "PV", null]);
    for (const [name, open, sel0, keys] of views) { await open(); let sel = sel0;
      if (sel === "SET" || sel === "PV") sel = await ev(r => { const e = [...document.querySelectorAll(r + " *")].filter(e => /(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 40 && e.clientHeight > 150).sort((a, b) => b.clientWidth * b.clientHeight - a.clientWidth * a.clientHeight)[0]; if (!e) return ""; e.id = e.id || "kb-under-test"; return "#" + e.id; }, sel === "SET" ? ".scrim" : "#pvStage");
      if (!sel) { say(k, name, false, "its scrolling part was not found"); continue; }
      await ev(s => { const c = document.querySelector(s); if (s === "#conv") S.pinned = false; c.scrollTop = (c.scrollHeight - c.clientHeight) / 2; }, sel); await still(sel); const dead = [];
      const typing = await ev(() => !!document.activeElement?.matches("input, textarea, [contenteditable=true]"));      // there the other keys belong to the text
      for (const key of keys || typing && ["PageDown", "PageUp"] || ["PageDown", "PageUp", "Space", "ArrowDown", "ArrowUp", "End", "Home"]) { const a = await T(sel); await p.keyboard.press(key); await sleep(150); await still(sel); const b = await T(sel), up = /Up|Home/.test(key); if (up ? b >= a - 5 : b <= a + 5) dead.push(`${key} (${Math.round(b - a)} px)`); if (/End|Home/.test(key)) { await ev(s => { const c = document.querySelector(s); if (s === "#conv") S.pinned = false; c.scrollTop = (c.scrollHeight - c.clientHeight) / 2; }, sel); await still(sel); } }
      const focus = await ev(() => { const a = document.activeElement; return a ? (a.id ? "#" + a.id : a.tagName.toLowerCase() + "." + String(a.className).split(" ")[0]) : ""; });
      say(k, name, !dead.length, dead.length ? `without a click first, nothing moves for ${dead.join(", ")} (the focus is on ${focus})` : "every key moves it");
      // Tab: what gets the focus is on the screen
      const hidden = []; for (let i = 0; i < 40; i++) { await p.keyboard.press("Tab"); await sleep(25); const r = await ev(() => { const a = document.activeElement; if (!a || a === document.body) return null; const b = a.getBoundingClientRect(); if (!b.width) return null; const x = Math.min(Math.max(b.left + b.width / 2, 1), innerWidth - 2), y = Math.min(Math.max(b.top + b.height / 2, 1), innerHeight - 2); return b.bottom < 1 || b.top > innerHeight - 1 || b.right < 1 || b.left > innerWidth - 1 ? `${a.tagName.toLowerCase()} "${(a.getAttribute("aria-label") || a.textContent || "").trim().slice(0, 25)}" at ${Math.round(b.left)},${Math.round(b.top)}` : null; }); if (r) hidden.push(r); }
      say(k, name + ", Tab", !hidden.length, hidden.length ? `${hidden.length} of 40 have the focus out of view: ${hidden.slice(0, 3).join("; ")}` : "what has the focus is in view");
      await ev(() => { document.querySelectorAll(".scrim").forEach(s => s.remove()); if (PVX.open) closePreview(); }); await sleep(300); }
  },
  "headings under the top bar": async () => {       // a test agent, 25 December: cut off when scrolled
    const k = "headings under the top bar";
    for (const s of ["appearance", "permissions", "memory", "models", "usage", "features"]) { await ev(x => openSettings(x), s); await sleep(1300);
      const r = await ev(async () => { const e = [...document.querySelectorAll(".scrim *")].filter(e => /(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.clientHeight > 200 && e.clientWidth > 300).sort((a, b) => b.clientHeight * b.clientWidth - a.clientHeight * a.clientWidth)[0]; if (!e) return {none: true}; const out = {long: e.scrollHeight - e.clientHeight, cut: []};
        for (const y of [0, 40, 90, 150, e.scrollHeight]) { e.scrollTop = y; await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); const top = e.getBoundingClientRect().top;
          // something that stays at the top (a tab bar) and lies over a heading, or text above the scrolling part's own edge that shows through
          for (const h of e.querySelectorAll("h1,h2,h3,h4,b,label")) { const b = h.getBoundingClientRect(); if (!b.height || b.top < top - 2 || b.top > top + 160) continue; const over = document.elementFromPoint(b.left + 4, b.top + 3), under = document.elementFromPoint(b.left + 4, b.bottom - 3); const mine = x => x && (h.contains(x) || x.contains(h) && getComputedStyle(x).position !== "sticky"); if (!mine(over) && mine(under)) out.cut.push(`"${h.textContent.trim().slice(0, 30)}" at ${y} px under ${over ? over.tagName.toLowerCase() + "." + String(over.className).split(" ")[0] : "?"}`); } }
        return out; });
      say(k, "settings " + s, !r.none && !r.cut.length, r.none ? "no scrolling part" : r.cut.length ? r.cut.slice(0, 3).join("; ") : `nothing is cut (${r.long} px to scroll)`); await ev(() => document.querySelectorAll(".scrim").forEach(s => s.remove())); }
    for (const pg of ["memory", "plugins", "projects", "scheduled"]) { await openChat(SET.wide); await ev(x => goPage(x), pg); await sleep(1500); const r = await ev(() => { const h = document.querySelector("#col h1, #col h2, #conv h1"), c = document.querySelector("#conv"); if (!h) return null; const b = h.getBoundingClientRect(), t = c.getBoundingClientRect(); return {text: h.textContent.trim().slice(0, 30), off: Math.round(b.top - t.top), top: c.scrollTop}; });
      say(k, "the title of " + pg + " as it opens", !!r && r.off >= 0 && r.top === 0, r ? `"${r.text}" is ${r.off} px below the edge, scrolled by ${r.top}` : "no title"); }
  },
  "500 messages": async () => {
    const k = "500 messages"; await openChat(SET.long500); const bad = []; let steps = 0; await p.mouse.move(W / ZOOM * .6, H / ZOOM * .5);
    const cdp = ENGINE === "chromium" ? await ctx.newCDPSession(p) : null; if (cdp) await cdp.send("Emulation.setCPUThrottlingRate", {rate: 4});
    await ev(() => { const m = window.__g = {on: true, max: 0, n: 0, over: 0}; let last = performance.now(); const f = t => { const d = t - last; last = t; if (d > m.max) m.max = d; if (d > 250) m.over++; m.n++; if (m.on) requestAnimationFrame(f); }; requestAnimationFrame(f); });
    for (let i = 0; i < 70; i++) { const a = await line(.45, "#conv"); if (!a) { await p.mouse.wheel(0, -400); await still("#conv", 120); continue; } const t0 = await ev(() => document.querySelector("#conv").scrollTop); await p.mouse.wheel(0, -160); await still("#conv", 120); const b = await ev(() => [__L.where(__L.key), document.querySelector("#conv").scrollTop]); if (b[0] === null) continue; steps++; const want = Math.min(160, t0 + 0), d = b[0] - a.top; if (Math.abs(d - want) > 2 && b[1] > 0) bad.push(`step ${i + 1}: ${Math.round(d)} px for ${Math.round(want)}`); if (b[1] <= 0) break; if (i % 6 === 5) { await p.mouse.wheel(0, -5000); await still("#conv", 200); } }
    const g = await ev(() => { __g.on = false; return __g; }); if (cdp) await cdp.send("Emulation.setCPUThrottlingRate", {rate: 1});
    say(k, "no jump on the way up", steps > 20 && !bad.length, bad.length ? `${bad.length} of ${steps}: ${bad.slice(0, 4).join("; ")}` : `${steps} steps, each moved the text by the step`);
    if (cdp) say(k, "no frame gap over 250 ms at a quarter of the speed", g.max <= 250, `longest ${Math.round(g.max)} ms, ${g.over} over`);
  },
  "new in this run": async () => {                      // the job card, the figure card and the change review, when the app has them
    const k = "new in this run"; await openChat(SET.reader); const has = await ev(() => ({job: typeof window.JB !== "undefined" || !!document.querySelector("script[src*='job.js']"), fig: !!document.querySelector("script[src*='figure.js']")}));
    rows.push({row: k, where: "job.js, figure.js", ok: null, said: JSON.stringify(has)}); console.log(`note ${k} :: ${JSON.stringify(has)}`);
  },
};

(async () => {
  const launch = async () => { if (ENGINE !== "webkit" || fs.existsSync(pw.webkit.executablePath())) return pw[ENGINE].launch(); return require("./webkit_gtk.js").launch(); };
  br = await launch(); ctx = await br.newContext(VIEW); p = await ctx.newPage(); p.on("pageerror", e => errs.push(e.message)); p.on("dialog", d => d.dismiss?.());
  if (!p.delay) p.delay = async (re, ms) => { await p.unroute("**/raw?**").catch(() => {}); if (ms) await p.route("**/raw?**", async r => { if (re.test(r.request().url())) await sleep(ms); await r.continue().catch(() => {}); }); };
  await p.addInitScript(INIT); await p.goto(BASE + "/"); await p.waitForFunction(() => typeof S !== "undefined" && S.booted, null, {timeout: 60000}); await sleep(1500);
  for (const [name, f] of Object.entries(ROWS)) { if (ONLY && !ONLY.test(name)) continue; const t = Date.now(); try { await f(); } catch (e) { say(name, "stopped", false, e.message.split("\n")[0]); if (process.env.SHOT) await p.screenshot({path: `${process.env.SHOT}-${name.replace(/\W+/g, "-")}.png`}).catch(() => {}); } console.log(`     ${name}: ${Math.round((Date.now() - t) / 1000)} s`); }
  if (errs.length) say("page errors", "", false, [...new Set(errs)].slice(0, 3).join(" | "));
  const judged = rows.filter(r => r.ok !== null), bad = judged.filter(r => !r.ok); if (outFile) fs.writeFileSync(outFile, JSON.stringify({engine: ENGINE, size: `${W}x${H}`, zoom: ZOOM, rows}, null, 1));
  console.log(`\n${judged.length - bad.length}/${judged.length} passed`); await ctx.close(); await br.close(); process.exit(bad.length ? 1 : 0);
})().catch(e => { console.log("scroll_rows stopped: " + e.stack); process.exit(2); });
