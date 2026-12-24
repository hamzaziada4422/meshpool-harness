// Reply actions: copy, try again, thumbs, and edit-and-resend that rewinds. Usage: node chat_actions.js PORT
const {chromium} = require("playwright");
const port = process.argv[2];
const res = []; const ck = (n, ok, d = "") => { res.push(!!ok); console.log((ok ? "PASS " : "FAIL ") + n + (ok ? "" : " -> " + String(d).slice(0, 200))); };
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext({viewport: {width: 1280, height: 860}, permissions: ["clipboard-read", "clipboard-write"]});
  const p = await ctx.newPage(); const errs = []; const posts = [];
  p.on("pageerror", e => errs.push(e.message));
  p.on("request", r => { if (r.url().includes("/api/receipt/feedback")) posts.push(r.postData()); });
  await p.goto(`http://127.0.0.1:${port}/`); await p.waitForTimeout(1200);
  for (let i = 0; i < 5; i++) { const c = await p.$('button:has-text("Continue"), button:has-text("Start using Meshpool")'); if (!c) break; await c.click(); await p.waitForTimeout(500); }
  await p.evaluate(() => newThread());
  const send = async t => { await p.fill("#input", t); await p.keyboard.press("Enter"); await p.waitForFunction(() => S.cur && !S.cur.busy && document.querySelectorAll(".turnfoot").length >= 1, null, {timeout: 40000}); await p.waitForTimeout(1500); };
  await send("Make a one slide summary of our Q3 results");
  ck("copy, check, retry, thumbs and more appear under the reply", (await p.$$eval(".racts010 [data-ra]", bs => bs.map(b => b.dataset.ra).join(" "))) === "copy check retry up down more");
  await p.hover(".turnfoot"); await p.click('[data-ra="copy"]'); await p.waitForTimeout(300);
  ck("copy puts the reply on the clipboard", /mock model/i.test(await p.evaluate(() => navigator.clipboard.readText())));
  await p.click('[data-ra="up"]'); await p.waitForTimeout(300);
  ck("thumbs up is recorded", posts.some(x => /"up"/.test(x)) && (await p.getAttribute('[data-ra="up"]', "aria-pressed")) === "true");
  await p.click('[data-ra="down"]'); await p.waitForTimeout(300);
  ck("thumbs down replaces it", posts.some(x => /"down"/.test(x)) && (await p.getAttribute('[data-ra="up"]', "aria-pressed")) === "false");
  const before = await p.$$eval(".msg-ai", e => e.length);
  await p.click('[data-ra="retry"]');
  await p.waitForFunction(() => S.cur && !S.cur.busy, null, {timeout: 40000}); await p.waitForTimeout(2500);
  ck("try again replaces the reply (one question, one reply)", (await p.$$eval(".msg-user", e => e.length)) === 1 && (await p.$$eval(".msg-ai", e => e.length)) === before, `${await p.$$eval(".msg-user", e => e.length)} asks, ${await p.$$eval(".msg-ai", e => e.length)} replies`);
  ck("try again was recorded", posts.some(x => /"retry"/.test(x)));
  await send("And a second question about the margins");
  await p.hover(".msg-user >> nth=1"); await p.click('.msg-user >> nth=1 >> [data-ma="edit"]'); await p.waitForTimeout(600);
  ck("edit opens the message in place and removes nothing", (await p.$$eval(".msg-user", e => e.length)) === 2 && /second question/.test(await p.inputValue(".medit textarea")));
  await p.fill(".medit textarea", "And a third question instead"); await p.keyboard.press("Enter");
  await p.waitForFunction(() => S.cur && !S.cur.busy && /third question/.test($$(".msg-user").pop()?.textContent || "") && $(".turnfoot"), null, {timeout: 40000}); await p.waitForTimeout(800);
  ck("the new words replace the message", (await p.$$eval(".msg-user", e => e.length)) === 2 && !/second question/.test(await p.$eval("#col", e => e.textContent)));
  ck("no page errors", errs.length === 0, errs.join("|"));
  await b.close();
  process.exit(res.every(Boolean) ? 0 : 1);
})();
