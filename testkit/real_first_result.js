// Time to a first real result on a real model: the sample-files starter, a deck and a spreadsheet, as a new user
// would ask for them. Paid: a few cents on the cheapest model. Screenshots every 10 s show what the wait looks like.
// Usage: node testkit/real_first_result.js OUT_DIR PORT [ONLY=starter|deck|sheet]
// Writes OUT_DIR/real-<journey>-<seconds>s.png, OUT_DIR/real.json and a video per journey in OUT_DIR/video.
const {chromium} = require("playwright");
const fs = require("fs");
const path = require("path");
const [out, port] = process.argv.slice(2);
const ONLY = process.env.ONLY ? process.env.ONLY.split(",") : null;
fs.mkdirSync(path.join(out, "video"), {recursive: true});
const res = {};

async function run(b, name, start, limit = 360000) {
  const ctx = await b.newContext({viewport: {width: 1440, height: 900}, recordVideo: {dir: path.join(out, "video"), size: {width: 1440, height: 900}}});
  const p = await ctx.newPage();
  await p.goto(`http://127.0.0.1:${port}/`); await p.waitForTimeout(1500);
  const t0 = Date.now();
  await start(p);
  let next = 0, file = 0, idle = 0;
  while (Date.now() - t0 < limit) {
    const s = Math.round((Date.now() - t0) / 1000);
    if (s >= next) { await p.screenshot({path: path.join(out, `real-${name}-${String(s).padStart(3, "0")}s.png`)}); next += 10; }
    if (!file && await p.locator(".filecard, .fcard, [data-file], .deckprog010 .ok, .files010 a").count()) file = Date.now() - t0;
    const busy = await p.locator("#stopBtn:visible").count();
    if (!busy && Date.now() - t0 > 4000) { idle = Date.now() - t0; break; }
    const allow = p.locator("text=Allow just this");
    if (await allow.count()) { res[name + "_approvals"] = (res[name + "_approvals"] || 0) + 1; await allow.first().click(); }
    await p.waitForTimeout(500);
  }
  await p.waitForTimeout(1500);
  await p.screenshot({path: path.join(out, `real-${name}-end.png`)});
  res[name] = {first_file_ms: file, done_ms: idle || null, reply: (await p.locator(".msg-ai").last().textContent().catch(() => "")).slice(0, 300)};
  console.log(name, JSON.stringify(res[name]));
  await ctx.close();
}

(async () => {
  const b = await chromium.launch();
  const send = text => async p => { await p.fill("#input", text); await p.keyboard.press("Enter"); };
  const J = {
    starter: async p => { await p.click("text=Turn sales figures into a slide"); await p.waitForTimeout(800); if (await p.locator("#input").inputValue()) await p.keyboard.press("Enter"); },
    deck: send("Make a 5-slide deck on why our bakery should open a second shop next spring."),
    sheet: send("Make a monthly budget spreadsheet for a small bakery, with formulas for totals and profit."),
  };
  for (const [n, f] of Object.entries(J)) if (!ONLY || ONLY.includes(n)) { try { await run(b, n, f); } catch (e) { console.log(n, "failed:", e.message.split("\n")[0]); } }
  fs.writeFileSync(path.join(out, "real.json"), JSON.stringify(res, null, 1));
  await b.close();
})();
