// Layout shift and element movement while the app loads (cold cache): what a person sees when the window opens.
// Usage: node testkit/load_shift.js PORT [OUT_DIR]   THEME=light|dark  SIZE=1280x800
const {chromium} = require("playwright");
const [port, out] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch();
  const [w, h] = (process.env.SIZE || "1280x800").split("x").map(Number);
  const ctx = await b.newContext({viewport: {width: w, height: h}, colorScheme: process.env.THEME || "light"});
  const p = await ctx.newPage();
  const theme = process.env.THEME || "light";
  await p.addInitScript(t => {
    try { localStorage.setItem("mp_permsAsked", "1"); if (window.top === window && !sessionStorage.getItem("seeded")) { sessionStorage.setItem("seeded", "1"); } } catch (e) {}
    window.__shifts = []; window.__frames = [];
    new PerformanceObserver(l => { for (const e of l.getEntries()) window.__shifts.push({v: e.value, t: Math.round(e.startTime), src: (e.sources || []).map(s => (s.node && (s.node.id || s.node.className || s.node.nodeName)) + "").slice(0, 3)}); }).observe({type: "layout-shift", buffered: true});
  }, theme);
  if (process.env.THROTTLE) { const c = await ctx.newCDPSession(p); await c.send("Network.enable"); await c.send("Network.emulateNetworkConditions", {offline: false, latency: 60, downloadThroughput: 1.5e6 / 8, uploadThroughput: 1e6 / 8}); }
  const t0 = Date.now(); let i = 0;
  const loader = p.goto(`http://127.0.0.1:${port}/`);
  while (Date.now() - t0 < 4500) { if (out) await p.screenshot({path: `${out}/load-${String(i++).padStart(2, "0")}.png`}).catch(() => {}); await p.waitForTimeout(150); }
  await loader.catch(() => {});
  const r = await p.evaluate(() => ({shifts: window.__shifts, cls: window.__shifts.reduce((a, s) => a + s.v, 0), fonts: [...document.fonts].map(f => f.family + f.weight + ":" + f.status)}));
  console.log(JSON.stringify(r, null, 1));
  await b.close();
})();
