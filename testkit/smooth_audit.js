// Smoothness audit for meshpool: how long each common action takes to show something, how long the page is blocked, how
// many frames are lost and whether anything jumps. On the heavy test data, with the processor slowed down 4 times.
// Usage: node smooth_audit.js PORT OUT.json          (SLOW=1 for the computer's own speed)
// The app must hold the heavy test data (see scroll_audit.js). Prints one line per action and "N/M passed"; exits 1 when
// an action is over a limit: first response 200 ms, longest block 200 ms, longest frame gap 250 ms, layout shift 0.1
// (the usual bound for a steady page). Opening the 3,000-item chat may block for 1000 ms: its first layout is one piece.
const {chromium} = require("playwright");
const fs = require("fs");
const [port, outFile] = process.argv.slice(2);
const SLOW = Number(process.env.SLOW || 4);
const LIMIT = {first: 200, block: 200, gap: 250, shift: 0.1};

(async () => {
  const b = await chromium.launch(), page = await b.newPage({viewport: {width: 1440, height: 900}});
  const errors = []; page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(() => {
    try { localStorage.setItem("mp_onbDone", "1"); } catch (e) { /* no storage */ }
    window.__m = {long: [], shift: [], ev: []};
    new PerformanceObserver(l => l.getEntries().forEach(e => __m.long.push([e.startTime, e.duration]))).observe({type: "longtask", buffered: true});
    new PerformanceObserver(l => l.getEntries().forEach(e => { if (!e.hadRecentInput) __m.shift.push([e.startTime, e.value, (e.sources || []).map(s => s.node && (s.node.id || s.node.className || s.node.nodeName)).join(" ")]); })).observe({type: "layout-shift", buffered: true});
    new PerformanceObserver(l => l.getEntries().forEach(e => __m.ev.push([e.startTime, e.duration, e.name]))).observe({type: "event", durationThreshold: 16, buffered: true});
  });
  await page.goto(`http://127.0.0.1:${port}/`);
  await page.waitForFunction(() => typeof S !== "undefined" && S.booted, null, {timeout: 60000});
  await page.waitForTimeout(2500);
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Emulation.setCPUThrottlingRate", {rate: SLOW});
  const rows = [];
  // act: the action, as a person does it. The measurement runs until `settle` ms after it.
  const measure = async (name, act, settle = 900, scrolls = false, block = LIMIT.block) => {
    await page.waitForTimeout(500);
    await page.evaluate(() => { const m = __m; m.long = []; m.shift = []; m.ev = []; m.t0 = performance.now(); m.gaps = []; let last = m.t0; m.on = true;
      const f = t => { m.gaps.push(t - last); last = t; if (m.on) requestAnimationFrame(f); }; requestAnimationFrame(f); });
    let failed = "";
    try { await act(); } catch (e) { failed = e.message.split("\n")[0]; }
    await page.waitForTimeout(settle);
    await page.evaluate(() => new Promise(r => requestAnimationFrame(() => setTimeout(r, 60))));      // a block that has not ended yet counts too
    const r = await page.evaluate(() => { const m = __m; m.on = false; const g = m.gaps.slice(1);
      return {first: Math.max(0, ...m.ev.map(e => e[1])), block: Math.max(0, ...m.long.map(e => e[1])), gap: Math.max(0, ...g), lost: g.filter(x => x > 34).length, frames: g.length,
        shift: m.shift.reduce((a, s) => a + s[1], 0), what: m.shift.filter(s => s[1] > 0.005).map(s => s[2]).join(" | ").slice(0, 160)}; });
    const over = failed ? [failed] : Object.keys(LIMIT).filter(k => r[k] > (k === "block" || k === "gap" ? Math.max(LIMIT[k], block) : LIMIT[k]) && !(scrolls && k === "shift"));
    rows.push({name, ...r, over});
    console.log(`${over.length ? "FIND" : "ok  "} ${name.padEnd(34)} first ${String(Math.round(r.first)).padStart(4)} ms  block ${String(Math.round(r.block)).padStart(4)}  gap ${String(Math.round(r.gap)).padStart(4)}  lost ${r.lost}/${r.frames}  shift ${r.shift.toFixed(3)}${over.length ? "  over: " + over.join(", ") : ""}${r.what && !scrolls ? "  moved: " + r.what : ""}`);
  };
  const K = k => page.keyboard.press(k);
  const side = n => page.locator("#sideList .th").nth(n);
  await measure("open a chat", () => side(3).click());
  await measure("open another chat", () => side(8).click());
  await measure("back to the first chat", () => side(3).click());
  const long = await page.evaluate(() => (S.threads.find(t => t.title === "HANDOFF") || S.threads[0]).id);
  // until it is on screen: on a slow run its last step fell into the scroll measured next, which then moved the chat before it
  await measure("open the long chat", async () => { await page.evaluate(id => openThread(id), long); await page.waitForFunction(id => S.cur && S.cur.id === id && S.cur.view && !S.cur.stage && !S.cur.slicing, long, {timeout: 60000}); }, 2500, false, 1000);
  // While the wheel turns, what is on screen must only move with it: a line that goes back by more than 3 px between two
  // painted frames is a jump. (Layout shift is no measure here: it also counts the moves that keep the reader's place.)
  const steady = (dir, act) => async () => {
    await page.evaluate(dir => { const c = $("#conv"), J = window.__j = {on: true, back: [], far: 0}; let last = new Map();
      const read = () => { const now = new Map(), r = c.getBoundingClientRect();
        for (let y = r.top + 60; y < r.bottom - 60; y += 120) { const e = document.elementFromPoint(r.left + r.width / 2, y), m = e && e.closest(".msg-ai,.msg-user,details.work"); if (m) now.set(m, m.getBoundingClientRect()); }
        // an item that got its real height grows upwards on the way up: its lower edge is the one that has to be steady
        for (const [m, b] of now) if (last.has(m)) { const a = last.get(m), d = (Math.abs(a.height - b.height) > 1 && dir > 0 ? b.bottom - a.bottom : b.top - a.top) * dir; if (d < -3) { J.back.push(Math.round(-d)); break; } J.far = Math.max(J.far, d); }
        last = now; };
      const f = () => { if (!J.on) return; const ch = new MessageChannel(); ch.port1.onmessage = read; ch.port2.postMessage(0); requestAnimationFrame(f); }; requestAnimationFrame(f); }, dir);
    await act(); await page.waitForTimeout(500);
    const j = await page.evaluate(() => { __j.on = false; return __j; });
    if (j.back.length) throw new Error(`text went back ${j.back.length} times, by up to ${Math.max(...j.back)} px`);
  };
  const wheel = async (dy, n) => { await page.mouse.move(850, 450); for (let i = 0; i < n; i++) { await page.mouse.wheel(0, dy); await page.waitForTimeout(30); } };
  await measure("scroll the long chat up", steady(1, () => wheel(-400, 30)), 900, true);
  await measure("scroll the long chat down", steady(-1, () => wheel(400, 30)), 900, true);
  await measure("type in the long chat", async () => { await page.click("#input"); await page.keyboard.type("Compare the two quarters and say what changed.", {delay: 35}); });
  await page.fill("#input", "");
  await measure("new chat", () => K("Control+n"));
  await measure("type in a new chat", async () => { await page.click("#input"); await page.keyboard.type("Compare the two quarters and say what changed.", {delay: 35}); });
  await page.fill("#input", "");
  for (const [name, sel] of [["attach menu", "#attBtn"], ["model menu", "#mPill"], ["access menu", "#aPill"]]) {
    if (!await page.locator(sel).count()) { rows.push({name, over: ["no " + sel]}); console.log(`FIND ${name}: no ${sel}`); continue; }
    await measure("open the " + name, () => page.click(sel)); await measure("close the " + name, () => K("Escape"));
  }
  await measure("fold the sidebar", () => K("Control+b"));
  await measure("unfold the sidebar", () => K("Control+b"));
  await measure("open search", () => K("Control+k"));
  await measure("type in search", () => page.keyboard.type("report", {delay: 60}));
  await measure("close search", () => K("Escape"));
  for (const p of ["projects", "artifacts", "scheduled", "plugins", "memory", "recap"]) await measure("page " + p, () => page.evaluate(x => goPage(x), p), 1500);
  await measure("open Settings", () => K("Control+,"), 1200);
  for (const s of ["appearance", "models", "usage", "permissions", "features"]) await measure("Settings " + s, () => page.evaluate(x => openSettings(x), s), 1200);
  await measure("close Settings", () => K("Escape"));
  await page.evaluate(() => newThread()); await page.waitForTimeout(800); await page.fill("#input", "Tell me about the water cycle");
  await measure("send, first words on screen", () => K("Enter"), 5000);
  if (errors.length) console.log("FIND page errors: " + errors.join(" | ").slice(0, 400));
  const bad = rows.filter(r => r.over.length).length;
  if (outFile) fs.writeFileSync(outFile, JSON.stringify({slow: SLOW, rows, errors}, null, 1));
  console.log(`${rows.length - bad}/${rows.length} passed`);
  await b.close(); process.exit(bad || errors.length ? 1 : 0);
})().catch(e => { console.log("smooth_audit crashed: " + e.message); process.exit(1); });
