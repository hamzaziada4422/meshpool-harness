// The new-user journeys of docs/plan/POLISH_AUDIT.md, screenshotted in light and dark at 1440x900 and 1280x720.
// Usage: node testkit/polish_shots.js OUT_DIR PORT_NOKEY PORT_KEY
//   PORT_NOKEY: an app on an empty data folder (no meshpool.config): first launch with no key.
//   PORT_KEY:   an app on a data folder whose meshpool.config points at testkit/mock_llm.py.
// Writes OUT_DIR/<NN>-<step>-<theme>-<WxH>.png and OUT_DIR/timings.json (clicks and seconds per journey).
// SIZES=1440x900 and THEMES=light narrow the run. JOURNEYS=onboarding,home,... runs only those.
const {chromium} = require("playwright");
const fs = require("fs");
const path = require("path");
const [out, portNoKey, portKey, portOffline] = process.argv.slice(2);
const SIZES = (process.env.SIZES || "1440x900,1280x720").split(",").map(s => s.split("x").map(Number));
const THEMES = (process.env.THEMES || "light,dark").split(",");
const ONLY = process.env.JOURNEYS ? process.env.JOURNEYS.split(",") : null;
fs.mkdirSync(out, {recursive: true});
const timings = {};

async function page(b, port, [w, h], theme) {
  const ctx = await b.newContext({viewport: {width: w, height: h}, colorScheme: theme, deviceScaleFactor: 1});
  const p = await ctx.newPage();
  p.on("pageerror", e => console.log(`  page error (${port}): ${e.message}`));
  return p;
}
const shot = (p, n, name, theme, [w, h]) => p.screenshot({path: path.join(out, `${n}-${name}-${theme}-${w}x${h}.png`)});
const goto = async (p, port) => {
  await p.goto(`http://127.0.0.1:${port}/`); await p.waitForTimeout(1500);
  const go = p.locator("text=Start using meshpool");          // the folder step, shown once per data folder
  if (await go.count()) { await go.click(); await p.waitForTimeout(1200); }
};
async function send(p, text) {
  await p.fill("#input", text);
  await p.keyboard.press("Enter");
}
async function waitIdle(p, ms = 20000) {
  const t0 = Date.now();
  await p.waitForTimeout(600);
  while (Date.now() - t0 < ms) {
    if (!(await p.locator("#stopBtn:visible").count())) return Date.now() - t0;
    await p.waitForTimeout(250);
  }
  return Date.now() - t0;
}

const J = {
  // 1. First launch with no key: what a new user sees, a wrong key, then a working key.
  async onboarding(b, size, theme) {
    const p = await page(b, portNoKey, size, theme);
    const t0 = Date.now();
    await goto(p, portNoKey);
    await shot(p, "01", "first-launch", theme, size);
    if (await p.locator("#oKey").count()) {
      await p.fill("#oKey", "sk-wrong-key");
      await p.click("#oGo");
      await p.waitForTimeout(2500);
      await shot(p, "02", "wrong-key", theme, size);
    }
    timings.onboarding_seen_ms = Date.now() - t0;
    await p.context().close();
  },
  // 2. First launch with a key: the home screen, the composer and its pickers.
  async home(b, size, theme) {
    const p = await page(b, portKey, size, theme);
    await goto(p, portKey);
    await shot(p, "03", "home-work", theme, size);
    const m = p.locator("#mPill");
    if (await m.count()) { await m.first().click(); await p.waitForTimeout(500); await shot(p, "04", "model-picker", theme, size); await p.keyboard.press("Escape"); }
    const a = p.locator("#aPill");
    if (await a.count()) { await a.first().click(); await p.waitForTimeout(500); await shot(p, "05", "agent-picker", theme, size); await p.keyboard.press("Escape"); }
    if (await p.locator("#modeCode").count()) { await p.click("#modeCode"); await p.waitForTimeout(800); await shot(p, "06", "home-code", theme, size); }
    await p.context().close();
  },
  // 3. First chat in Work, a reply in markdown mid-stream and finished, and a model error mid-reply.
  async chat(b, size, theme) {
    const p = await page(b, portKey, size, theme);
    await goto(p, portKey);
    const t0 = Date.now();
    await send(p, "What can you do for me?");
    timings.first_reply_ms = await waitIdle(p);
    await shot(p, "07", "first-reply", theme, size);
    await send(p, "markdown demo");
    await p.waitForTimeout(4500);
    await shot(p, "08", "markdown-streaming", theme, size);
    await waitIdle(p, 40000);
    await shot(p, "09", "markdown-done", theme, size);
    await send(p, "error demo");
    await waitIdle(p, 60000);
    await p.waitForTimeout(500);
    await shot(p, "10", "model-error", theme, size);
    timings.chat_total_ms = Date.now() - t0;
    await p.context().close();
  },
  // 3b. A task that needs approval in Work's default access level.
  async approval(b, size, theme) {
    const p = await page(b, portKey, size, theme);
    await goto(p, portKey);
    await send(p, "hello, make a small script");
    await p.waitForTimeout(3000);
    await shot(p, "10b", "approval-card", theme, size);
    await p.context().close();
  },
  // 3c. No internet: the model address does not answer.
  async offline(b, size, theme) {
    if (!portOffline) return;
    const p = await page(b, portOffline, size, theme);
    await goto(p, portOffline);
    const t0 = Date.now();
    await send(p, "What can you do for me?");
    timings.offline_until_idle_ms = await waitIdle(p, 120000);
    await shot(p, "10c", "no-internet", theme, size);
    await p.context().close();
  },
  // 4. Settings: how it opens, and how many sections a new user faces.
  async settings(b, size, theme) {
    const p = await page(b, portKey, size, theme);
    await goto(p, portKey);
    await p.evaluate(() => openSettings());
    await p.waitForTimeout(1000);
    await shot(p, "11", "settings", theme, size);
    timings.settings_sections = await p.locator(".mnav button, .mnav a, .mnav [data-sec]").count();
    await p.evaluate(() => openSettings("models")).catch(() => {});
    await p.waitForTimeout(1200);
    await shot(p, "12", "settings-models", theme, size);
    await p.context().close();
  },
};

(async () => {
  const b = await chromium.launch();
  for (const [name, fn] of Object.entries(J)) {
    if (ONLY && !ONLY.includes(name)) continue;
    for (const size of SIZES) for (const theme of THEMES) {
      try { await fn(b, size, theme); } catch (e) { console.log(`${name} ${theme} ${size}: ${e.message.split("\n")[0]}`); }
    }
    console.log("done:", name);
  }
  fs.writeFileSync(path.join(out, "timings.json"), JSON.stringify(timings, null, 1));
  await b.close();
})();
