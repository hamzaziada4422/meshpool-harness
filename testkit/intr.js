// Interrupt a running task with a new message: the new one is answered, the old one does not go on.
// Usage: node intr.js OUT_DIR
const {chromium} = require("playwright");
const {checks, init, agents} = require("./checks.js");
(async () => {
  const {check, done} = checks();
  const out = process.argv[2]; const b = await chromium.launch(); const p = await b.newPage({viewport: {width: 1440, height: 900}});
  const errs = []; p.on("pageerror", e => errs.push(e.message));
  await init(p);
  await p.goto("http://127.0.0.1:8799/"); await p.waitForSelector(".hero");
  for (const [h, kind] of await agents(p)) {
    const id = await p.evaluate(async ([h, kind]) => (await post("/api/agent", {workdir: "/tmp/proj1", harness: h, mode: "auto", kind})).id, [h, kind]);
    await p.evaluate(id => openThread(id, true), id); await p.waitForTimeout(3000);
    await p.fill("#input", "long task please"); await p.keyboard.press("Enter");
    await p.waitForFunction(() => S.cur.view && S.cur.view.state === "working", null, {timeout: 30000}); await p.waitForTimeout(5000);
    await p.fill("#input", "what is the time"); await p.screenshot({path: `${out}/${h}-busy.png`});
    const t0 = Date.now(); await p.click("#intrBtn");
    const answered = await p.waitForFunction(() => (S.cur.log || []).some(e => e.type === "assistant" && /what is the time/.test(e.text || "")), null, {timeout: 20000}).then(() => true, () => false);
    const log = await p.evaluate(() => (S.cur.log || []).filter(e => ["user", "assistant", "status", "interrupted"].includes(e.type)).map(e => e.type + ":" + (e.text || "").slice(0, 50)));
    check(`[${h}] the new message is answered within 20 s`, answered, log.slice(-5).join(" | ")); console.log(`  ${Date.now() - t0} ms`);
    await p.waitForFunction(() => S.cur.view.state === "idle", null, {timeout: 60000}).catch(() => {});
    const after = await p.evaluate(() => { const l = S.cur.log || []; return l.slice(l.findIndex(e => e.type === "assistant" && /what is the time/.test(e.text || ""))).filter(e => e.type === "tool_start" || e.type === "error").map(e => e.type + ":" + (e.name || e.text || "")); });
    check(`[${h}] the old task does not go on`, answered && !after.length, after.join(" | "));
    await p.screenshot({path: `${out}/${h}-after.png`});
  }
  check("no page errors", !errs.length, errs.join(" | ")); await b.close(); process.exit(done());
})().catch(e => { console.error("CRASH", e.message); process.exit(2); });
