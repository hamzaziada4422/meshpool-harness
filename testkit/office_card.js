// Office files in the app's chat: the Excel, PowerPoint or Word badge on the file card, "Open in Excel" under it, which
// hands the file to the person's own app, and the line saying meshpool works inside those apps.
// Usage: start the app on the mock model with a stand-in xdg-open on PATH that writes its argument to $OPENED, then
//        MESHPOOL_UI_URL="http://127.0.0.1:PORT/?k=KEY" node testkit/office_card.js PORT PROJECT_DIR OPENED SHOT_DIR
const {chromium} = require("playwright");
const fs = require("fs");
const path = require("path");
const [port, proj, opened, shots] = process.argv.slice(2);
const B = `http://127.0.0.1:${port}`;
const key = ((process.env.MESHPOOL_UI_URL || "").match(/\?k=([\w-]+)/) || [])[1] || "";
let failures = 0;
const ok = (c, what, got) => { console.log((c ? "PASS " : "FAIL ") + what + (!c && got !== undefined ? "  -> " + JSON.stringify(got).slice(0, 400) : "")); if (!c) failures++; };
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  fs.mkdirSync(proj, {recursive: true});
  fs.mkdirSync(shots, {recursive: true});
  const TOK = (await (await fetch(B + "/?k=" + key)).text()).match(/token: "([^"]+)"/)[1];
  const call = async (p, body) => (await fetch(B + p, {method: body ? "POST" : "GET", headers: {"X-Meshpool-Token": TOK, "Content-Type": "application/json"}, body: body ? JSON.stringify(body) : undefined})).json();
  await call("/api/projects", {action: "add", path: proj});
  const v = await call("/api/agent", {workdir: proj, harness: "meshpool-code", kind: "code", mode: "auto"});
  for (let k = 0; k < 40; k++) { if ((await call(`/api/agent/${v.id}?since=0`)).state !== "starting") break; await sleep(250); }
  for (const f of ["budget.xlsx", "plan.docx", "notes.md"]) {
    await call(`/api/agent/${v.id}/send`, {text: `make the file ${f}`});
    for (let k = 0; k < 80; k++) { await sleep(250); if (fs.existsSync(path.join(proj, f)) && (await call(`/api/agent/${v.id}?since=0`)).state !== "working") break; }
  }

  const b = await chromium.launch();
  const page = await (await b.newContext({viewport: {width: 1100, height: 800}})).newPage();
  const errs = [];
  page.on("pageerror", e => errs.push(e.message));
  await page.addInitScript(() => { try { localStorage.setItem("mp_permsAsked", "1"); localStorage.setItem("mp_cards_off", '["key","github","project"]'); } catch (e) {} });
  await page.goto(B + "/?k=" + key);
  await page.waitForSelector("#input");
  for (let i = 0; i < 5; i++) { const c = await page.$('button:has-text("Continue"), button:has-text("Start using Meshpool")'); if (!c) break; await c.click(); await page.waitForTimeout(400); }
  await page.evaluate(id => loadThreads().then(() => openThread(id)), v.id);
  await page.waitForSelector('[data-pvnative="budget.xlsx"]', {timeout: 20000});

  const card = name => page.locator(".pvwrap", {has: page.locator(`[data-pv="${name}"]`)});
  ok(await card("budget.xlsx").locator(".pvlogo[aria-label=Excel]").count() >= 1, "the workbook's card carries the Excel badge");
  ok((await card("budget.xlsx").locator(".pvnative span").innerText()).trim() === "Open in Excel", "and an Open in Excel button");
  ok((await card("plan.docx").locator(".pvnative span").innerText()).trim() === "Open in Word", "a Word document gets Open in Word");
  ok(await card("notes.md").locator(".pvnative").count() === 0, "a Markdown file gets no Office button");
  const st = await call("/api/office"), added = !!(st.manifest && st.certificate && !st.needs_trust);
  const rowNote = name => page.locator(".pvcards", {has: page.locator(`[data-pv="${name}"]`)}).locator(".pvoffice");
  await page.waitForTimeout(800);                     // the Office status comes once; every note drawn before it is redrawn
  const xl = await rowNote("budget.xlsx").innerText(), wd = await rowNote("plan.docx").innerText();
  ok(/meshpool works in Excel too/.test(xl) && /meshpool works in Word too/.test(wd), "each row says meshpool works in that file's app", [xl, wd]);
  const plain = await page.$$eval(".pvcards", rs => rs.filter(r => r.querySelector("[data-pv]") && !r.querySelector(".pvnative")).map(r => !!r.querySelector(".pvoffice")));
  ok(plain.length >= 1 && plain.every(x => !x), "no Office line under a row without Office files", plain);
  ok(added ? /click meshpool on the Home tab/.test(xl) && /click meshpool on the Home tab/.test(wd) : /Add meshpool to Office/.test(xl) && /Add meshpool to Office/.test(wd),
     added ? "added to Office: the line says how to edit the file there" : "not added yet: the line offers to add it", [added, xl, wd]);
  await page.locator(".pvcards", {has: page.locator('[data-pv="budget.xlsx"]')}).screenshot({path: path.join(shots, "office_card.png")});

  if (fs.existsSync(opened)) fs.unlinkSync(opened);
  await card("budget.xlsx").locator(".pvnative").click();
  for (let k = 0; k < 20 && !fs.existsSync(opened); k++) await sleep(200);
  const got = fs.existsSync(opened) ? fs.readFileSync(opened, "utf8").trim() : "";
  ok(got === fs.realpathSync(path.join(proj, "budget.xlsx")), "Open in Excel hands that very file to the system's app", got);
  await page.waitForSelector("text=/Opening budget\\.xlsx in Excel/", {timeout: 5000}).then(() => ok(true, "and says so"), () => ok(false, "and says so"));

  const refuse = await call("/api/fs/open_in_office", {root: proj, path: "notes.md"});
  ok(/Only Excel, PowerPoint and Word files/.test(refuse.error || ""), "the route opens nothing but Office files", refuse);
  const outside = await call("/api/fs/open_in_office", {root: proj, path: "../x.xlsx"});
  ok(!!outside.error, "nor a path outside the chat's folder", outside);

  await page.evaluate(() => { PV_OFFICE_ON = false; $$(".pvcards").forEach(r => { r.dataset.k = ""; r._redraw?.(); }); });
  ok(/Add meshpool to Office/.test(await rowNote("budget.xlsx").innerText()), "not added: the line offers to add meshpool to Office");
  await page.click('.pvoffice [data-pvoffice="add"] >> nth=0');
  await page.waitForSelector("text=Excel, PowerPoint and Word", {timeout: 5000}).then(() => ok(true, "Add meshpool to Office opens its Settings page"), () => ok(false, "Add meshpool to Office opens its Settings page"));
  ok(errs.length === 0, "no page errors", errs);
  await b.close();
  console.log(failures ? `${failures} failed` : "all passed");
  process.exit(failures ? 1 : 0);
})().catch(e => { console.error(e.message.split("\n")[0]); process.exit(1); });
