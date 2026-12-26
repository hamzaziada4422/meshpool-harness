// A day of work in one window: N rounds of sending a message, reading further up, another chat, a page, a preview.
// Every tenth round: the page's memory after a clean-up, its parts, and how long a typed letter takes to show.
//   node long_window.js APP_PORT MODEL_PORT SETUP.json N          prints one JSON line a measurement
const {chromium} = require("playwright"), fs = require("fs"), http = require("http");
const [port, mport, setup, n] = process.argv.slice(2), SET = JSON.parse(fs.readFileSync(setup, "utf8"));
const lab = (path, body) => new Promise((ok, bad) => { const q = http.request({host: "127.0.0.1", port: mport, path, method: "POST"}, r => { r.resume(); r.on("end", ok); }); q.on("error", bad); q.end(JSON.stringify(body)); });
(async () => {
  const b = await chromium.launch(), ctx = await b.newContext({viewport: {width: 1440, height: 900}}), p = await ctx.newPage(), cdp = await ctx.newCDPSession(p), errs = [];
  p.on("pageerror", e => errs.push(e.message)); await p.addInitScript(() => { try { localStorage.setItem("mp_permsAsked", "1"); localStorage.setItem("mp_onbDone", "1"); } catch (e) {} });
  await p.goto(`http://127.0.0.1:${port}/`); await p.waitForFunction(() => typeof S !== "undefined" && S.booted, null, {timeout: 120000}); await p.waitForTimeout(1500);
  const open = async id => { await p.evaluate(id => openThread(id), id); await p.waitForFunction(id => S.cur && S.cur.id === id && S.cur.view && !S.cur.stage, id, {timeout: 60000}); };
  await open(SET.reader); const run = `${Date.now()}`.slice(-7).replace(/\d/g, d => "bcdfghjklm"[+d]);
  for (let i = 1; i <= +n; i++) {
    const g = `(ref q${run}${String(i).replace(/\d/g, d => "bcdfghjklm"[+d])}z)`;
    await lab("/lab/case", {tag: g, steps: [{text: "I look at it.", calls: [["shell", {command: "ls; head -c 3000 notes.md"}]]}, {text: `Round ${i} is done.\n\n${"The rent rose in June and the margin fell a little. ".repeat(12)}\n\n| a | b |\n|---|---|\n| ${i} | 2 |`, wps: 400}]});
    await p.fill("#input", `Go on with it, please ${g}`); await p.keyboard.press("Enter");
    await p.waitForFunction(i => document.querySelector("#col").textContent.includes(`Round ${i} is done.`) && !S.cur.busy && S.cur.view.state === "idle", i, {timeout: 90000}).catch(() => errs.push(`round ${i} did not end`));
    if (i % 3 === 0) { await open(SET.other); await p.waitForTimeout(150); await open(SET.reader); }
    if (i % 5 === 0) { await p.evaluate(() => goPage("plugins")); await p.waitForTimeout(300); await open(SET.reader); await p.evaluate(() => openPreview(curRoot(), "memo.docx")); await p.waitForTimeout(1200); await p.evaluate(() => closePreview()); }
    if (i % 10 === 0 || i === 1) {
      await p.waitForTimeout(500); await cdp.send("HeapProfiler.collectGarbage"); const h = await cdp.send("Runtime.getHeapUsage");
      await p.evaluate(() => { const w = window.__k = []; const i = document.querySelector("#input"); if (!i.__m) { i.__m = 1; let t = 0; i.addEventListener("keydown", () => { t = performance.now(); }, true); i.addEventListener("input", () => { const c = t; requestAnimationFrame(() => { const m = new MessageChannel(); m.port1.onmessage = () => window.__k.push(performance.now() - c); m.port2.postMessage(0); }); }); } i.focus(); });
      await p.keyboard.type("the rent of june is higher than the plan", {delay: 25}); await p.waitForTimeout(300); const k = (await p.evaluate(() => window.__k)).sort((a, b) => a - b); await p.fill("#input", "");
      console.log(JSON.stringify({round: i, "page MB": Math.round(h.usedSize / 1e5) / 10, parts: await p.evaluate(() => document.querySelectorAll("*").length), "a letter ms": Math.round(k[Math.floor(k.length / 2)]), "slowest letter ms": Math.round(k[k.length - 1]), errors: errs.length}));
    }
  }
  if (errs.length) console.log(JSON.stringify({errors: [...new Set(errs)].slice(0, 5)})); await b.close();
})().catch(e => { console.log(JSON.stringify({error: e.message.split("\n")[0]})); process.exit(1); });
