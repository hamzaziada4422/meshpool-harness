// Dead-end check: model service down, then Stop. The outage line must not keep live Retry now / Stop buttons, and the chat must work after the service is back.
// Usage: node stop_outage.js PORT   (needs mock_llm.py on 8911, as testkit/dev_app.sh starts it)
const {chromium} = require("playwright"); const {execSync, spawn} = require("child_process");
const port = process.argv[2]; const res = []; const ck = (n, ok, d = "") => { res.push(!!ok); console.log((ok ? "PASS " : "FAIL ") + n + (ok ? "" : " -> " + String(d).slice(0, 200))); };
(async () => {
  const b = await chromium.launch(); const p = await (await b.newContext({viewport: {width: 1280, height: 860}})).newPage();
  const errs = []; p.on("pageerror", e => errs.push(e.message));
  await p.goto(`http://127.0.0.1:${port}/`); await p.waitForTimeout(1500);
  for (let i = 0; i < 5; i++) { const c = await p.$('button:has-text("Continue"), button:has-text("Start using Meshpool")'); if (!c) break; await c.click(); await p.waitForTimeout(500); }
  const send = async t => { await p.fill("#input", t); await p.keyboard.press("Enter"); };
  execSync("pkill -f '[m]ock_llm.py 8911' || true"); await p.waitForTimeout(500);
  await p.evaluate(() => newThread()); await send("one with the model down");
  await p.waitForSelector("[data-dstop]", {timeout: 20000});
  await p.click("[data-dstop]"); await p.waitForTimeout(2500);
  ck("outage actions are hidden after Stop", await p.$$eval(".dacts", e => e.length > 0 && e.every(x => x.hidden || x.offsetParent === null)));
  ck("outage line no longer says it is trying again", !/Trying again in/.test(await p.innerText("main")));
  spawn("python3", ["testkit/mock_llm.py", "8911", "/tmp/mock.jsonl"], {cwd: __dirname + "/..", detached: true, stdio: "ignore"}).unref(); await p.waitForTimeout(1500);
  await send("two, service back"); await p.waitForFunction(() => document.querySelectorAll(".msg-ai").length >= 1, null, {timeout: 30000});
  ck("a message works after the service is back", true);
  ck("no page errors", errs.length === 0, errs.join("|"));
  await b.close(); process.exit(res.every(Boolean) ? 0 : 1);
})();
