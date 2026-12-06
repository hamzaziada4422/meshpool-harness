// Motion audit: how the app looks and behaves while things move. For each interaction it records
//   - layout shift (CLS sum and the elements that moved), long tasks, frame gaps (rAF deltas over 50 ms),
//   - DOM churn (nodes added and removed), scroll jumps in the chat, and time until the screen settles,
//   - a video of the whole run, from which tools/motion_strips.sh cuts a frame strip per interaction.
// Usage: node testkit/motion_audit.js OUT_DIR PORT [light|dark] [WxH]
// Writes OUT_DIR/motion.json, OUT_DIR/video/*.webm and OUT_DIR/marks.json (interaction start and end, in seconds
// from the start of the video). Headless Chromium renders in software, so frame gaps are pessimistic; layout shift,
// DOM churn and scroll jumps do not depend on the GPU.
const {chromium} = require("playwright");
const fs = require("fs");
const path = require("path");
const [out, port, theme = "light", sz = "1440x900"] = process.argv.slice(2);
const [W, H] = sz.split("x").map(Number);
fs.mkdirSync(path.join(out, "video"), {recursive: true});

const INSTRUMENT = () => {
  const M = window.__motion = {shifts: [], long: [], frames: [], added: 0, removed: 0, text: 0, scroll: [], t0: performance.now()};
  try { new PerformanceObserver(l => l.getEntries().forEach(e => { if (!e.hadRecentInput) M.shifts.push({t: e.startTime, v: e.value, src: (e.sources || []).map(s => s.node ? (s.node.id ? "#" + s.node.id : (s.node.className && typeof s.node.className === "string" ? "." + s.node.className.split(" ")[0] : s.node.nodeName)) : "?").slice(0, 4)}); })).observe({type: "layout-shift", buffered: true}); } catch (e) {}
  try { new PerformanceObserver(l => l.getEntries().forEach(e => M.long.push({t: e.startTime, d: e.duration}))).observe({type: "longtask", buffered: true}); } catch (e) {}
  let last = performance.now();
  const tick = now => { M.frames.push(now - last); last = now; requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
  const watch = () => new MutationObserver(ms => ms.forEach(m => { M.added += m.addedNodes.length; M.removed += m.removedNodes.length; if (m.type === "characterData") M.text++; }))
    .observe(document.documentElement, {childList: true, subtree: true, characterData: true});
  if (document.documentElement) watch(); else document.addEventListener("readystatechange", watch, {once: true});
  // the chat's scroller: whichever element scrolls inside #main (its id has changed between versions)
  document.addEventListener("scroll", e => { const el = e.target; if (el && el.nodeType === 1 && el.closest && el.closest("#main")) M.scroll.push([performance.now(), el.scrollTop, el.scrollHeight - el.clientHeight]); }, true);
};
const reset = p => p.evaluate(() => { const M = window.__motion; M.shifts = []; M.long = []; M.frames = []; M.added = M.removed = M.text = 0; M.scroll = []; });
const collect = p => p.evaluate(() => {
  const M = window.__motion; const f = M.frames.slice(1);
  const back = []; for (let i = 1; i < M.scroll.length; i++) { const [, y0, max0] = M.scroll[i - 1], [, y1] = M.scroll[i]; if (y1 < y0 - 40 && y0 >= max0 - 60) back.push(Math.round(y0 - y1)); }
  return {cls: +M.shifts.reduce((a, s) => a + s.v, 0).toFixed(4), shifted: [...new Set(M.shifts.flatMap(s => s.src))].slice(0, 8),
    long_tasks: M.long.length, long_ms: Math.round(M.long.reduce((a, l) => a + l.d, 0)), frames: f.length,
    frame_gaps_50ms: f.filter(d => d > 50).length, worst_frame_ms: Math.round(Math.max(0, ...f)),
    nodes_added: M.added, nodes_removed: M.removed, text_edits: M.text, scroll_events: M.scroll.length, scroll_jumps_back: back};
});

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({viewport: {width: W, height: H}, colorScheme: theme, recordVideo: {dir: path.join(out, "video"), size: {width: W, height: H}}});
  const vt0 = Date.now();
  await ctx.addInitScript(INSTRUMENT);
  const p = await ctx.newPage();
  p.on("pageerror", e => console.log("page error:", e.message));
  const marks = [], results = {};
  const step = async (name, fn, settle = 1200) => {
    await reset(p);
    const a = (Date.now() - vt0) / 1000;
    const t = Date.now();
    try { await fn(); } catch (e) { results[name] = {error: e.message.split("\n")[0]}; console.log(name, "failed:", e.message.split("\n")[0]); return; }
    const acted = Date.now() - t;
    await p.waitForTimeout(settle);
    results[name] = {action_ms: acted, ...(await collect(p))};
    marks.push({name, start: a, end: (Date.now() - vt0) / 1000});
    console.log(name, JSON.stringify(results[name]));
  };

  await step("01-cold-load", async () => { await p.goto(`http://127.0.0.1:${port}/`); await p.waitForSelector("#input, #oKey, .onb", {timeout: 20000}); }, 2500);
  if (await p.locator("text=Start using meshpool").count()) await step("02-finish-onboarding", () => p.click("text=Start using meshpool"), 2000);
  await step("03-type-in-composer", () => p.type("#input", "Summarise the quarterly numbers for the board", {delay: 35}), 600);
  await p.fill("#input", "");
  await step("04-open-model-menu", () => p.click("#mPill"), 900);
  await step("05-close-menu-esc", () => p.keyboard.press("Escape"), 700);
  if (await p.locator("#aPill").isVisible().catch(() => false)) await step("06-open-agent-menu", () => p.click("#aPill"), 900);   // Code only since polish 2026-12
  await p.keyboard.press("Escape");
  await step("07-open-settings", () => p.evaluate(() => openSettings()), 1200);
  await step("08-settings-switch-section", () => p.evaluate(() => openSettings("models")), 1500);
  await step("09-close-settings", () => p.keyboard.press("Escape"), 900);
  await step("10-switch-to-code", () => p.click("#modeCode"), 1200);
  await step("11-switch-to-work", () => p.click("#modeChat"), 1200);
  if (await p.locator("#hideSide").isVisible().catch(() => false)) {
    await step("12-hide-sidebar", () => p.click("#hideSide"), 900);
    await step("13-show-sidebar", () => p.click("#showSide"), 900);
  }
  await step("14-send-first-message", async () => { await p.fill("#input", "What can you do for me?"); await p.keyboard.press("Enter"); }, 5000);
  await step("15-stream-markdown-reply", async () => { await p.fill("#input", "markdown demo"); await p.keyboard.press("Enter"); }, 16000);
  await step("16-model-error-mid-reply", async () => { await p.fill("#input", "error demo"); await p.keyboard.press("Enter"); }, 12000);
  await step("16b-task-that-needs-approval", async () => { await p.fill("#input", "hello, make a small script"); await p.keyboard.press("Enter"); }, 5000);
  await step("16c-allow-the-step", () => p.click("text=Allow just this"), 6000);
  await step("17-new-chat", () => p.click("#newThread, #topNew"), 1500);
  await step("18-open-previous-chat", async () => { const t = p.locator("#sideList [data-id], #sideList .thr, #sideList a").first(); await t.click(); }, 2000);
  await step("19-scroll-chat-up", () => p.evaluate(() => { const c = document.getElementById("conv"); if (c) c.scrollBy({top: -600, behavior: "smooth"}); }), 1200);

  fs.writeFileSync(path.join(out, "motion.json"), JSON.stringify(results, null, 1));
  fs.writeFileSync(path.join(out, "marks.json"), JSON.stringify(marks, null, 1));
  await ctx.close();
  await b.close();
})();
