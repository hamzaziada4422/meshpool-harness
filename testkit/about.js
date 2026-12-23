// Settings, About: opens from the gear in the sidebar, shows the version. Usage: node about.js SHOT.png
const {chromium} = require("playwright");
const {checks, init} = require("./checks.js");
(async () => {
  const {check, done} = checks();
  const b = await chromium.launch(); const p = await b.newPage({viewport: {width: 1440, height: 900}}); const errs = []; p.on("pageerror", e => errs.push(e.message));
  await init(p);
  await p.goto("http://127.0.0.1:8799/"); await p.waitForSelector(".hero");
  await p.click("#acctBtn"); await p.waitForSelector(".scrim #mbody");
  check("the gear in the sidebar opens Settings", true);
  await p.evaluate(() => renderSection("about")); await p.waitForTimeout(800);
  const v = await p.evaluate(() => api("/api/about").then(a => a.version)), text = await p.textContent("#mbody");
  check("About shows this version", v && text.includes(v), text.slice(0, 200));
  await p.screenshot({path: process.argv[2]});
  check("no page errors", !errs.length, errs.join(" | "));
  await b.close(); process.exit(done());
})().catch(e => { console.error("CRASH", e.message); process.exit(2); });
