// Long-chat cost: send N "stream long" turns (3 tool rows + a long markdown reply each) to a dev app on the mock model,
// then report DOM nodes, JS heap and frame timing while one more reply streams, and again after a reload of the chat.
// Usage: NODE_PATH=$(npm root -g) node testkit/long_chat_load.js PORT [turns=40]
const {chromium} = require("playwright");
const [port, turns = "40"] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch({args: ["--enable-precise-memory-info"]});
  const p = await (await b.newContext({viewport: {width: 1440, height: 900}})).newPage();
  const cdp = await p.context().newCDPSession(p);
  await cdp.send("Performance.enable");
  const m = async tag => {
    const mm = Object.fromEntries((await cdp.send("Performance.getMetrics")).metrics.map(x => [x.name, x.value]));
    console.log(tag, JSON.stringify({nodes: mm.Nodes, heapMB: Math.round(mm.JSHeapUsedSize / 1e6), layoutCount: mm.LayoutCount}));
  };
  await p.goto(`http://127.0.0.1:${port}/`); await p.waitForSelector("#input");
  const send = async t => { await p.fill("#input", t); await p.keyboard.press("Enter"); };
  const idle = async () => { await p.waitForFunction(() => !document.querySelector("#working"), null, {timeout: 120000}).catch(() => {}); await p.waitForTimeout(400); };
  await m("empty");
  for (let i = 1; i <= +turns; i++) { await send("stream long markdown " + i); await p.waitForTimeout(600); await idle(); if (i % 10 === 0) await m("turns=" + i); }
  await p.evaluate(() => { window.__f = []; let l = performance.now(); const t = n => { window.__f.push(n - l); l = n; requestAnimationFrame(t); }; requestAnimationFrame(t); });
  await send("stream long markdown final"); await p.waitForTimeout(600); await idle();
  const f = await p.evaluate(() => window.__f.slice(1).sort((a, b) => a - b));
  console.log("stream at depth", JSON.stringify({frames: f.length, worst: Math.round(f[f.length - 1]), p95: Math.round(f[Math.floor(f.length * .95)]), over50: f.filter(d => d > 50).length}));
  await m("after final");
  await p.reload(); await p.waitForSelector("#input"); await p.waitForTimeout(4000); await m("after reload");
  await b.close();
})();
