// The message box while a task runs: add to it, then stop with Esc. Then five Settings pages and the folder step of
// first run. Usage: node v24.js OUT_DIR
const {chromium} = require("playwright");
const {checks, setMode} = require("./checks.js");
(async () => {
  const {check, done} = checks();
  const out = process.argv[2]; const b = await chromium.launch(); const p = await b.newPage({viewport: {width: 1440, height: 900}});
  const errs = []; p.on("pageerror", e => errs.push(e.message)); p.on("console", m => { if (m.type() === "error") errs.push(m.text()); });
  await p.addInitScript(() => { try { localStorage.clear(); localStorage.setItem("mp_permsAsked", "1"); } catch (e) {} });
  await p.goto("http://127.0.0.1:8799/"); await p.waitForSelector(".hero");
  await setMode(p, "code"); await p.evaluate(() => { newThread("/tmp/proj1"); S.draft.mode = "auto"; renderBar(); });
  await p.fill("#input", "long task please"); await p.keyboard.press("Enter");
  await p.waitForFunction(() => S.cur && S.cur.view && S.cur.view.state === "working", null, {timeout: 30000}); await p.waitForTimeout(2500);
  await p.fill("#input", "also mention the color blue"); await p.screenshot({path: out + "/c1-busy-typing.png"});
  await p.keyboard.press("Enter"); await p.waitForTimeout(1500); await p.screenshot({path: out + "/c2-added.png"});
  check("a message sent while it works is shown in the chat", (await p.textContent("#main")).includes("also mention the color blue"));
  await p.focus("#input"); await p.keyboard.press("Escape"); const t0 = Date.now();
  const idle = await p.waitForFunction(() => S.cur.view.state === "idle", null, {timeout: 30000}).then(() => true, () => false);
  check("Esc stops it within 5 s", idle && Date.now() - t0 < 5000, (Date.now() - t0) + " ms");
  await p.waitForTimeout(800); await p.screenshot({path: out + "/c3-stopped.png"});
  for (const s of ["personal", "scheduled", "web", "connectors", "permissions"]) {
    if (!(await p.$(".scrim"))) { await p.click("#acctBtn"); await p.waitForSelector(".scrim #mbody"); }
    await p.evaluate(s => renderSection(s), s); await p.waitForTimeout(900);
    const text = (await p.textContent(s === "scheduled" ? "#main" : "#mbody")).trim();     // Scheduled tasks is a page of its own
    check(`Settings page ${s} has content`, text.length > 60 && !/^Loading/.test(text), text.slice(0, 200)); await p.screenshot({path: out + `/s-${s}.png`});
  }
  await p.evaluate(() => { document.querySelector(".scrim")?.remove(); permStep(); }); await p.waitForTimeout(800);
  check("the folder step offers its three choices", (await p.$$eval("#onbPerm [data-scope]", x => x.map(e => e.dataset.scope).join(","))) === "later,pick,home"); await p.screenshot({path: out + "/p-onboard.png"});
  check("no page errors", !errs.length, errs.join(" | ")); await b.close(); process.exit(done());
})().catch(e => { console.error("CRASH", e.message); process.exit(2); });
