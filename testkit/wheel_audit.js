// Turns the wheel over every scrolling part of every page, Settings section and tab, as a person does: down, to the end,
// back up, a little down, small trackpad steps, then a rest. Each step must move the page by that step and nothing else.
// Usage: node wheel_audit.js PORT OUT.json       (PART=1/2 for the first half; ENGINE=webkit for the engine of the Mac app's window; JOBS=12 at once, one for webkit;
// CHATS=ID:FILE|FILE,ID to look at chats of the home, with their files beside them; SIZE=1000x560 of the window; ZOOM=1.25 as a person zooms the page)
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
      if (a === e) { e.dataset.wheel = String(out.length); out.push({name: name(e), x, y}); return; }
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
const settle = i => new Promise(done => { const e = document.querySelector(`[data-wheel="${i}"]`); if (!e) return done(null);
  let last = -1, same = 0, n = 0;
  const tick = () => { const v = e.scrollTop; same = v === last ? same + 1 : 0; last = v; if (same >= 4 || ++n > 90) done({top: v, max: e.scrollHeight - e.clientHeight, y: window._wm && window._wm.isConnected ? window._wm.getBoundingClientRect().top : null}); else requestAnimationFrame(tick); };
  requestAnimationFrame(tick); });

async function turn(p, where) {
  const list = await p.evaluate(SCROLLERS);
  for (const [i, s] of list.entries()) {
    const w = `${where} ${s.name}`; if (seen.has(w)) continue; seen.add(w);
    await p.mouse.move(s.x, s.y);
    const bad = [];
    for (const [k, d] of STEPS.entries()) {
      const a = await p.evaluate(mark, i); if (!a) { bad.push("the part was drawn again from nothing"); break; }
      await p.mouse.wheel(0, d);
      const b = await p.evaluate(settle, i); if (!b) { bad.push(`step ${k + 1}: the part was drawn again from nothing`); break; }
      const want = Math.max(0, Math.min(a.max, a.top + d)) - a.top, got = b.top - a.top;
      if (Math.abs(got - want) > 1.5 && Math.abs(b.max - a.max) < 1.5) bad.push(`step ${k + 1} (${d}): moved ${Math.round(got)}, not ${Math.round(want)}`);
      else if (Math.abs(b.max - a.max) >= 1.5) bad.push(`step ${k + 1} (${d}): the page changed length by ${Math.round(b.max - a.max)}, moved ${Math.round(got)} for ${Math.round(want)}`);
      else if (a.y !== null && b.y !== null && Math.abs(a.y - b.y - got) > 1.5 && Math.abs(a.y - b.y) > 1.5) bad.push(`step ${k + 1} (${d}): the text moved ${Math.round(a.y - b.y)} for a scroll of ${Math.round(got)}`);
    }
    const a = await p.evaluate(mark, i); await p.waitForTimeout(1500); const b = await p.evaluate(mark, i);
    if (a && (!b || Math.abs(a.top - b.top) > 1.5)) bad.push(`moved ${b ? Math.round(b.top - a.top) : "away"} by itself in 1.5 s`);
    if (bad.length) add(w, `${bad.length} of ${STEPS.length}: ${bad.slice(0, 4).join("; ")}`);
  }
  if (!list.length) seen.add(where + " (nothing to scroll)");
}

(async () => {
  const b = await launch(), ctx0 = await b.newContext(VIEW);
  const open = async ctx => { const p = await ctx.newPage(); p.on("dialog", d => d.dismiss()); await p.addInitScript(() => { try { localStorage.setItem("mp_permsAsked", "1"); } catch (e) {} }); await p.goto(BASE + "/"); await p.waitForTimeout(1200); return p; };
  const p0 = await open(ctx0);
  const secs = await p0.evaluate(() => SECTIONS.map(x => x[0]));
  const work = [["home", null], ["code home", "() => setMode('code')"]];
  for (const g of ["projects", "artifacts", "scheduled", "plugins", "memory", "work"]) work.push(["page " + g, `() => goPage('${g}')`, "[data-gtab], .set-tabs button, [role=tab]"]);
  for (const s of secs) work.push(["settings " + s, `() => openSettings('${s}')`, ".scrim [role=tab], .scrim .tabs button, .set-tabs button"]);
  work.push(["long chat", "() => openThread('20261202-153914-0128')", null, 6000]);
  // chats of the home by their ids, each alone and with its files open beside it: the cards of a job, a figure and what changed (CHATS="ID:memo.docx|model.xlsx,ID")
  for (const c of (process.env.CHATS || "").split(",").filter(Boolean)) {
    const [id, files = ""] = c.split(":");
    work.push([`chat ${id}`, `() => openThread('${id}')`, null, 5000]);
    for (const f of files.split("|").filter(Boolean)) work.push([`chat ${id} and ${f}`, `async () => { openThread('${id}'); await new Promise(r => setTimeout(r, 3000)); await openPreview(curRoot(), ${JSON.stringify(f)}); }`, null, 5000]);
  }
  // beside the long chat: a file of each kind (FILES: a folder inside that chat's project), search, the menus
  const chat = "openThread('20261202-153914-0128')", wait = ms => `await new Promise(r => setTimeout(r, ${ms}))`;
  const files = process.env.FILES; if (files) for (const f of fs.readdirSync(files).sort()) work.push(["preview " + f, `async () => { ${chat}; ${wait(3000)}; const r = curRoot(), d = ${JSON.stringify(fs.realpathSync(files))}; await openPreview(r, d.slice(r.length + 1) + "/${f}"); }`, null, 9000]);
  work.push(["search", `async () => { openSearch(); ${wait(800)}; const i = document.querySelector(".scrim input, #srch input, .search-dlg input"); if (i) { i.value = "a"; i.dispatchEvent(new Event("input", {bubbles: true})); } }`, null, 2500]);
  for (const n of ["session", "files", "diff", "git"]) work.push(["panel " + n, `async () => { ${chat}; ${wait(3000)}; togglePanel("${n}", true); }`, null, 2500]);
  await ctx0.close();
  const todo = work.filter(w => !ONLY || ONLY.test(w[0])).filter((_, i) => i % PART[1] === PART[0] - 1);
  await Promise.all(Array.from({length: Math.min(JOBS, todo.length)}, async () => {
    for (let w; (w = todo.shift());) {
      const ctx = await b.newContext(VIEW);
      try {
        const p = await open(ctx), [name, go, tabs, wait] = w;
        if (go) await p.evaluate(new Function(`return (${go})()`)).catch(e => add(name, "did not open: " + e.message.split("\n")[0]));
        await p.waitForTimeout(wait || 1200); await turn(p, name);
        const n = tabs ? await p.evaluate(s => [...document.querySelectorAll(s)].filter(e => e.getClientRects().length && !e.closest("#side")).length, tabs) : 0;
        for (let i = 0; i < n; i++) {
          const t = await p.evaluate(([s, i]) => { const e = [...document.querySelectorAll(s)].filter(e => e.getClientRects().length && !e.closest("#side"))[i]; e?.click(); return e ? e.textContent.trim().slice(0, 20) : ""; }, [tabs, i]);
          await p.waitForTimeout(600); await turn(p, `${name}, ${t}`);
        }
      } catch (e) { add(w[0], "stopped: " + e.message.split("\n")[0]); }
      await ctx.close();
    }
  }));
  await b.close();
  if (outFile) fs.writeFileSync(outFile, JSON.stringify({finds, seen: [...seen]}, null, 1));
  const bad = new Set(finds.map(f => f.where)).size;
  console.log(`\n${seen.size - bad}/${seen.size} passed`); process.exit(finds.length ? 1 : 0);
})();
