// Turns the wheel over every scrolling part of every page, Settings section and tab, as a person does: down, to the end,
// back up, a little down, small trackpad steps, then a rest. Each step must move the page by that step and nothing else.
// Usage: node wheel_audit.js PORT OUT.json       (PART=1/2 for the first half; ENGINE=webkit for the engine of the Mac app's window; JOBS=12 at once, one for webkit;
// SIZE=1000x560 of the window; ZOOM=1.25 as a person zooms the page; LIKE=out.json of another window: a place whose parts stand
// there as they stand here is opened, given its first turn and not gone through again)
// The app must hold the heavy test data (seed_heavy.py, synth_long_session.py, seed_memory.py). Prints a FIND line per
// finding and "N/M passed"; exits 1 on any finding.
const pw = require("playwright"), fs = require("fs");
const [port, outFile] = process.argv.slice(2), BASE = `http://127.0.0.1:${port}`, ENGINE = process.env.ENGINE || "chromium";
const PART = (process.env.PART || "1/1").split("/").map(Number), JOBS = +(process.env.JOBS || (ENGINE === "webkit" ? 1 : 12)), ONLY = process.env.ONLY ? new RegExp(process.env.ONLY) : null;
const [W, H] = (process.env.SIZE || "1000x560").split("x").map(Number), ZOOM = +(process.env.ZOOM || 1);
const VIEW = {viewport: {width: Math.round(W / ZOOM), height: Math.round(H / ZOOM)}, ...(ZOOM !== 1 ? {deviceScaleFactor: ZOOM} : {})};   // what zooming in does to a page: fewer, larger points
const launch = async () => ENGINE !== "webkit" || fs.existsSync(pw.webkit.executablePath()) ? pw[ENGINE].launch() : require("./webkit_gtk.js").launch();
const finds = [], seen = new Set();
const add = (where, msg) => { finds.push({where, msg}); console.log(`FIND ${where} :: ${msg}`); };

// In the page: the scrollers a person can turn the wheel over, and a point in each that no scroller inside it covers.
const SCROLLERS = () => {
  const out = [];
  const name = e => (e.id ? "#" + e.id : e.tagName.toLowerCase() + (typeof e.className === "string" && e.className ? "." + e.className.trim().split(/\s+/).slice(0, 2).join(".") : ""));
  const scrolls = e => /(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 40;
  document.querySelectorAll("body *").forEach(e => {
    if (!scrolls(e)) return;
    const r = e.getBoundingClientRect(); if (r.width < 40 || r.height < 60) return;
    for (const fy of [.5, .3, .7, .85, .15]) for (const fx of [.5, .25, .8]) {
      const x = r.left + r.width * fx, y = r.top + r.height * fy, at = document.elementFromPoint(x, y);
      let a = at; while (a && a !== e && !scrolls(a)) a = a.parentElement;
      if (a === e) { e.dataset.wheel = String(out.length); out.push({name: name(e), x, y, x0: Math.max(0, r.left), y0: Math.max(0, r.top), w: Math.min(innerWidth, r.right) - Math.max(0, r.left), h: Math.min(innerHeight, r.bottom) - Math.max(0, r.top)}); return; }
    }
  });
  return out;
};
const STEPS = [60, 60, 60, 60, 1e5, -40, -40, -40, 20, 20, -40, -3, -3, -3, 3, 3, 3, -60, -60, 60, -1e5, 60, 60, 1, 1];
// One step: the scroll when it has settled, and how far a line that was on screen moved on the page beyond the scroll.
const mark = i => { const e = document.querySelector(`[data-wheel="${i}"]`); if (!e) return null;
  const r = e.getBoundingClientRect(); let m = null;
  for (let y = r.top + r.height * .6; y < r.bottom && !m; y += 9) { const n = document.elementFromPoint(r.left + r.width / 2, y); if (n && n !== e && e.contains(n) && !n.children.length) m = n; }
  window._wm = m; return {top: e.scrollTop, max: e.scrollHeight - e.clientHeight, y: m ? m.getBoundingClientRect().top : null}; };
// how the parts of the open page stand: for each part that lays its children out, how many stand side by side
const LAYOUT = () => { const root = document.querySelector(".scrim") || document.body, out = [];
  for (const e of root.querySelectorAll("*")) { const d = getComputedStyle(e).display; if (!/flex|grid/.test(d) || e.closest("#sideList, button, svg") || !e.getClientRects().length) continue;
    const k = [...e.children].filter(c => c.getClientRects().length).map(c => c.getBoundingClientRect()); if (k.length < 2) continue;
    const side = k.filter(c => c.top < k[0].bottom && c.bottom > k[0].top).length, n = (e.id ? "#" + e.id : "") + "." + String(e.className?.baseVal ?? e.className).split(/\s+/)[0] + ":" + (side === k.length ? "row" : side); if (!out.includes(n)) out.push(n); }
  return out.sort().join(" "); };
const like = process.env.LIKE && fs.existsSync(process.env.LIKE) ? JSON.parse(fs.readFileSync(process.env.LIKE)).layout || {} : {}, layout = {}, same = [], cost = {};
// it answers with the next mark, too: one question to the page less for every step (one function, so that it can be sent whole)
const settleOnly = i => new Promise(done => { const e = document.querySelector(`[data-wheel="${i}"]`); if (!e) return done(null);
  let last = -1, same = 0, n = 0;
  const tick = () => { const v = e.scrollTop; same = v === last ? same + 1 : 0; last = v; if (same >= 4 || ++n > 90) done({top: v, max: e.scrollHeight - e.clientHeight, y: window._wm && window._wm.isConnected ? window._wm.getBoundingClientRect().top : null, next: _mark(i)}); else requestAnimationFrame(tick); };
  requestAnimationFrame(tick); });
const settle = eval(`(i => { const _mark = ${mark}; return (${settleOnly})(i); })`);

// The first turn on a page that was just opened: given as soon as the window shows the page drawn, with no fixed wait. It counts at
// the first try. (WebKitGTK holds a turn that comes before the drawing and pays it with the next one, 0 and then 120, also on a page
// without the app's code: early() measures that apart, bare() is the control.) Beside each: the time from the click to the drawn page.
const first = [], EARLY = [], BARE = [];
const two = p => p.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
const shown = async (p, s) => { if (!p.eye) { await two(p); return {off: 1}; } const v = await p.eye.change([s.x0, s.y0, s.w, s.h]); return v.never ? null : v; };
async function firstTurn(p, where, t0) {
  let list = [], s = null, d = null; const until = Date.now() + 9000;
  while (Date.now() < until) { list = await p.evaluate(SCROLLERS); s = list.filter(e => !/#side/.test(e.name)).sort((a, b) => b.w * b.h - a.w * a.h)[0]; if (s) break; await p.waitForTimeout(30); }
  if (!s) { first.push({where, said: "nothing to scroll"}); return; }
  d = await shown(p, s); const ms = Date.now() - t0, i = list.indexOf(s);
  if (!d) { first.push({where, ms, said: `NOT MEASURED: the window showed no change in 8 s`}); console.log(`NOT MEASURED first turn, ${where}`); return; }
  const a = await p.evaluate(mark, i); if (!a) { first.push({where, ms, said: "NOT MEASURED: drawn again from nothing"}); console.log(`NOT MEASURED first turn, ${where}`); return; }
  await p.mouse.move(s.x, s.y); const went = Date.now() - t0; await p.mouse.wheel(0, 60); const b = await p.evaluate(settle, i);
  const want = Math.max(0, Math.min(a.max, a.top + 60)) - a.top, got = b ? b.top - a.top : null, text = b && a.y !== null && b.y !== null ? a.y - b.y : null;
  // was the picture that let the turn go the page? What it showed has to be there now, moved by the scroll; a small part that is drawn later
  // (a picture on a card) is noted by itself, and the text may not move for it: looked at once more, 1.2 s after
  const rest = p.eye && b ? (await p.eye.shift([s.x0, s.y0, s.w, s.h], got, process.env.SHOT && `${process.env.SHOT}-${where.replace(/\W+/g, "-")}`)).off : 0, whole = rest < .15;
  first.push({where, part: s.name, drawn: ms, turned: went, want, got, text, longer: b ? b.max - a.max : null, whole, rest: +rest.toFixed(3)});
  if (!whole && b) { console.log(`NOT MEASURED first turn, ${where}: the page was still being drawn (${Math.round(rest * 100)}% changed afterwards); it moved ${Math.round(got)} of ${Math.round(want)}`); return; }
  if (whole && rest >= .03) console.log(`LATE ${where}: ${Math.round(rest * 100)}% of the part was drawn after the first turn`);
  if (b && b.next && b.next.y !== null) { await p.waitForTimeout(1200); const c = await p.evaluate(settle, i), was = b.next ? b.next.y : null, by = c && c.y !== null && was !== null ? c.y - was : null; first[first.length - 1].later = by;
    if (by !== null && Math.abs(by) > 1.5) add(`${where} ${s.name}`, `the text moved ${Math.round(by)} px by itself in the 1.2 s after the first turn (the scroll ${Math.round(c.top - b.top)}, the page ${Math.round(c.max - b.max)} longer)`); }
  if (!b) add(`${where} ${s.name}`, "first turn: the part was drawn again from nothing");
  else if (Math.abs(got - want) > 1.5) add(`${where} ${s.name}`, `first turn, ${went} ms after the click (drawn after ${ms} ms): moved ${Math.round(got)}, not ${Math.round(want)}`);
  else if (text !== null && Math.abs(text - got) > 1.5) add(`${where} ${s.name}`, `first turn, ${went} ms after the click (drawn after ${ms} ms): the text moved ${Math.round(text)} for a scroll of ${Math.round(got)}`);
}
// apart: a turn at once, before the drawing; what it moved, and what the next one then moved. Not a finding.
async function early(p, where) {
  const s = (await p.evaluate(SCROLLERS)).map((s, i) => ({...s, i})).filter(e => !/#side/.test(e.name)).sort((a, b) => b.w * b.h - a.w * a.h)[0]; if (!s) return;
  const at = () => p.evaluate(i => document.querySelector(`[data-wheel="${i}"]`)?.scrollTop, s.i), t0 = await at(); await p.mouse.move(s.x, s.y);
  await p.mouse.wheel(0, 60); await p.evaluate(settle, s.i); const one = await at(); await p.mouse.wheel(0, 60); await p.evaluate(settle, s.i); EARLY.push({where, moved: [one - t0, await at() - one]});
}

async function turn(p, where) {
  layout[where] = await p.evaluate(LAYOUT); if (like[where] !== undefined && like[where] === layout[where]) { same.push(where); return; }
  const t0 = Date.now();
  const list = await p.evaluate(SCROLLERS);
  for (const [i, s] of list.entries()) {
    const w = `${where} ${s.name}`; if (seen.has(w)) continue;
    if (s.name === "#sideList" && !/^(home|code home)$/.test(where)) continue;             // the list of chats is one place: gone through beside the two starts only
    seen.add(w);
    await p.mouse.move(s.x, s.y);
    const bad = [];
    let a = await p.evaluate(mark, i); if (!a) { add(w, "the part was drawn again from nothing"); continue; }
    for (const [k, d] of STEPS.entries()) {
      await p.mouse.wheel(0, d);
      const b = await p.evaluate(settle, i); if (!b) { bad.push(`step ${k + 1}: the part was drawn again from nothing`); break; }
      const want = Math.max(0, Math.min(a.max, a.top + d)) - a.top, got = b.top - a.top;
      if (Math.abs(got - want) > 1.5 && Math.abs(b.max - a.max) < 1.5) bad.push(`step ${k + 1} (${d}): moved ${Math.round(got)}, not ${Math.round(want)}`);
      else if (Math.abs(b.max - a.max) >= 1.5) bad.push(`step ${k + 1} (${d}): the page changed length by ${Math.round(b.max - a.max)}, moved ${Math.round(got)} for ${Math.round(want)}`);
      else if (a.y !== null && b.y !== null && Math.abs(a.y - b.y - got) > 1.5 && Math.abs(a.y - b.y) > 1.5) bad.push(`step ${k + 1} (${d}): the text moved ${Math.round(a.y - b.y)} for a scroll of ${Math.round(got)}`);
      a = b.next;
    }
    await p.waitForTimeout(1500); const b = await p.evaluate(mark, i);
    if (a && (!b || Math.abs(a.top - b.top) > 1.5)) bad.push(`moved ${b ? Math.round(b.top - a.top) : "away"} by itself in 1.5 s`);
    if (bad.length) add(w, `${bad.length} of ${STEPS.length}: ${bad.slice(0, 4).join("; ")}`);
  }
  if (!list.length) seen.add(where + " (nothing to scroll)");
  cost[where] = Date.now() - t0;
}

(async () => {
  const b = await launch(), ctx0 = await b.newContext(VIEW);
  const open = async ctx => { const p = await ctx.newPage(); p.on("dialog", d => d.dismiss()); await p.addInitScript(() => { try { localStorage.setItem("mp_permsAsked", "1"); } catch (e) {} }); await p.goto(BASE + "/"); await p.waitForTimeout(1200); return p; };
  const p0 = await open(ctx0);
  const secs = await p0.evaluate(() => SECTIONS.map(x => x[0]));
  const work = [["home", null], ["code home", "() => setMode('code')"]];
  for (const g of ["projects", "artifacts", "scheduled", "plugins", "memory", "work"]) work.push(["page " + g, `() => goPage('${g}')`, "[data-gtab], .set-tabs button, [role=tab]"]);
  // sections that stand behind the same tabs are one place: each tab is looked at once, not once for every section
  const tabset = await p0.evaluate(async secs => { const out = {}; for (const s of secs) { openSettings(s); await new Promise(r => setTimeout(r, 250)); out[s] = [...document.querySelectorAll(".scrim [role=tab], .scrim .tabs button, .set-tabs button")].filter(e => e.getClientRects().length).map(e => e.textContent.trim()).join("|") || s; } return out; }, secs);
  const firsts = secs.filter((s, i) => secs.findIndex(x => tabset[x] === tabset[s]) === i); if (firsts.length < secs.length) console.log(`Settings: ${secs.length} sections behind ${firsts.length} sets of tabs: ${firsts.map(s => `${s} (${secs.filter(x => tabset[x] === tabset[s]).join(", ")})`).join("; ")}`);
  for (const s of firsts) work.push(["settings " + s, `() => openSettings('${s}')`, ".scrim [role=tab], .scrim .tabs button, .set-tabs button"]);
  const LONG = process.env.CHAT || "20261202-153914-0128";
  work.push(["long chat", null, null, 1200, LONG]);
  // beside the long chat: a file of each kind (FILES: a folder inside that chat's project), search, the menus
  const wait = ms => `await new Promise(r => setTimeout(r, ${ms}))`;
  const files = process.env.FILES; if (files) for (const f of fs.readdirSync(files).sort()) work.push(["preview " + f, `async () => { ${wait(300)}; const r = curRoot(), d = ${JSON.stringify(fs.realpathSync(files))}; await openPreview(r, d.slice(r.length + 1) + "/${f}"); }`, null, 9000, LONG]);
  work.push(["search", `async () => { openSearch(); ${wait(800)}; const i = document.querySelector(".scrim input, #srch input, .search-dlg input"); if (i) { i.value = "a"; i.dispatchEvent(new Event("input", {bubbles: true})); } }`, null, 2500]);
  for (const n of ["session", "files", "diff", "git"]) work.push(["panel " + n, `async () => { ${wait(300)}; togglePanel("${n}", true); }`, null, 2500, LONG]);
  await ctx0.close();
  const save = () => { if (outFile) fs.writeFileSync(outFile, JSON.stringify({finds, seen: [...seen], first, early: EARLY, bare: BARE, layout, same, cost}, null, 1)); };
  const todo = work.filter(w => !ONLY || ONLY.test(w[0])).filter((_, i) => i % PART[1] === PART[0] - 1), nothing = () => [...seen].filter(s => /nothing to scroll|NOT MEASURED/.test(s)).length;
  await Promise.all(Array.from({length: Math.min(JOBS, todo.length)}, async () => {
    for (let w; (w = todo.shift());) {
      const ctx = await b.newContext(VIEW);
      try {
        const p = await open(ctx), [name, go, tabs, wait, chat] = w;
        // a long chat takes a while to be drawn, more so on a busy machine: nothing is looked at before it stands
        if (chat) { await p.evaluate(id => { openThread(id); }, chat); const t = Date.now(); let up = false; while (!up && Date.now() - t < 90000) { await p.waitForTimeout(400); up = await p.evaluate(id => S.cur?.id === id && !S.cur.stage && !S.cur.slicing && !S.settling && document.querySelector("#conv").scrollHeight > document.querySelector("#conv").clientHeight + 400, chat); }
          if (!up) { console.log(`NOT MEASURED ${name}: the chat did not stand in 90 s`); seen.add(`${name} (NOT MEASURED: the chat did not stand)`); await ctx.close(); continue; } await p.waitForTimeout(600); }
        const goes = async () => { await p.eye?.keep(); const t0 = Date.now(); if (go) await p.evaluate(new Function(`return (${go})()`)).catch(e => add(name, "did not open: " + e.message.split("\n")[0])); return t0; };
        const t0 = await goes(); if (go && !/setTimeout/.test(go)) await firstTurn(p, name, t0);      // what opens in steps of its own has no single click to count from
        await p.waitForTimeout(wait || 1200); 
        // a place whose first tab is open already is gone through as that tab, not twice
        const open1 = tabs ? await p.evaluate(s => [...document.querySelectorAll(s)].some(e => e.getClientRects().length && !e.closest("#side") && (e.getAttribute("aria-selected") === "true" || /(^| )(on|active|sel)( |$)/.test(e.className))), tabs) : false;
        if (!open1) await turn(p, name);
        const n = tabs ? await p.evaluate(s => [...document.querySelectorAll(s)].filter(e => e.getClientRects().length && !e.closest("#side")).length, tabs) : 0;
        for (let i = 0; i < n; i++) {
          await p.eye?.keep(); const t = await p.evaluate(([s, i]) => { const e = [...document.querySelectorAll(s)].filter(e => e.getClientRects().length && !e.closest("#side"))[i]; e?.click(); return e ? e.textContent.trim().slice(0, 20) : ""; }, [tabs, i]), at = Date.now();
          if (!seen.has(`first ${name}, ${t}`)) await firstTurn(p, `${name}, ${t}`, at); await p.waitForTimeout(600); await turn(p, `${name}, ${t}`);
        }
        if (go && /^(page|settings)/.test(name)) { await p.evaluate(() => { try { document.querySelector(".scrim")?.remove(); goPage("home"); } catch (e) { /* the next line opens it anyway */ } }); await p.waitForTimeout(500); await goes(); await early(p, name); }
      } catch (e) { add(w[0], "stopped: " + e.message.split("\n")[0]); }
      await ctx.close(); save();
    }
  }));
  // the control: a page without the app's code, the same way
  if (ENGINE === "webkit") { const c = await b.newContext(VIEW), p = await c.newPage(); try { await p.goto(BASE + "/__bare"); await p.waitForTimeout(500);
    const part = {x: Math.round(VIEW.viewport.width * .6), y: Math.round(VIEW.viewport.height / 2), x0: 240, y0: 0, w: VIEW.viewport.width - 240, h: VIEW.viewport.height}, top = () => p.evaluate(() => document.querySelector("#box").scrollTop);
    for (let n = 1; n <= +(process.env.BARE || 6); n++) for (const wait of [true, false]) { await p.eye.keep(); const t = Date.now(); await p.evaluate(n => go(n), n * 2 + wait); const d = wait ? await shown(p, part) : true, ms = Date.now() - t; await p.mouse.move(part.x, part.y); await p.mouse.wheel(0, 60); await p.waitForTimeout(350); const one = await top(); await p.mouse.wheel(0, 60); await p.waitForTimeout(350); BARE.push({after: wait ? "drawn" : "at once", ms, seen: !!d, moved: [one, await top() - one]}); }
  } catch (e) { console.log("the control stopped: " + e.message); } await c.close(); }
  await b.close();
  const rate = (l, f = () => true) => { const x = l.filter(f); return `${x.filter(e => Math.abs(e.moved[0] - 60) > 1.5).length} of ${x.length}`; }, m = first.filter(f => f.part && f.whole);
  console.log(`first turns: ${m.length} measured, ${m.filter(f => Math.abs(f.got - f.want) > 1.5).length} moved wrongly; ${first.filter(f => /NOT MEASURED/.test(f.said || "") || f.whole === false).length} NOT MEASURED; ${first.filter(f => f.said === "nothing to scroll").length} with nothing to scroll; drawn after ${m.map(f => f.drawn).sort((a, b) => a - b).join(", ")} ms`);
  console.log(`apart, a turn before the drawing: ${rate(EARLY)} held back` + (BARE.length ? `; the bare page: ${rate(BARE, b => b.after === "drawn" && b.seen)} held back once drawn, ${rate(BARE, b => b.after === "at once")} at once` : ""));
  if (outFile) fs.writeFileSync(outFile, JSON.stringify({finds, seen: [...seen], first, early: EARLY, bare: BARE, layout, same, cost}, null, 1));
  const bad = new Set(finds.map(f => f.where)).size;
  console.log(`\n${nothing()} had nothing to scroll in this window; ${same.length} stand as in the other window and were not gone through again: ${same.join(", ")}\n${seen.size - nothing() - bad}/${seen.size - nothing()} passed`); process.exit(finds.length ? 1 : 0);
})();
