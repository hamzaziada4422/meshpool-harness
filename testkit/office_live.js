// Live editing in Excel, PowerPoint and Word, end to end: the app's agent calls the document tools, the panel runs them
// on a stateful stand-in Office (testkit/office_fakes.js), and this script checks the document after every flow.
// Usage: node testkit/office_live.js https://localhost:44399 "http://127.0.0.1:8790/?k=<launch key>"
// Needs: the mock model (testkit/mock_llm.py) on 8911 and an app started with MH_OFFICE_PORT and a certificate.
// Screenshots go to SHOT_DIR (default /tmp).
const fs = require("fs");
const path = require("path");
const {chromium} = require("playwright");
const BASE = process.argv[2] || "https://localhost:44399";
const APP = process.argv[3] || "";
const T0 = Date.now() / 1000 - 1;                 // chats made from here on are this run's
const SHOTS = process.env.SHOT_DIR || "/tmp";
const FAKE = fs.readFileSync(path.join(__dirname, "office_fakes.js"), "utf8");

let failures = 0, PAGE = null;
const ok = (cond, what, more) => { console.log((cond ? "PASS " : "FAIL ") + what + (!cond && more !== undefined ? "\n     got: " + JSON.stringify(more).slice(0, 600) : "")); if (!cond) failures++; };
const canon = v => (Array.isArray(v) ? v.map(canon) : v && typeof v === "object" ? Object.fromEntries(Object.keys(v).sort().map(k => [k, canon(v[k])])) : v);
const same = (a, b) => JSON.stringify(canon(a)) === JSON.stringify(canon(b));   // key order is not part of a document

async function allowPanel(page) {
  await page.waitForFunction(() => /^\d{3} \d{3}$/.test(document.getElementById("pairCode").textContent), null, {timeout: 15000});
  const code = (await page.textContent("#pairCode")).trim();
  const app = await page.context().newPage();
  await app.goto(APP);
  await app.click(`#opDlg [data-c="${code}"][data-a=allow]`, {timeout: 15000});
  await app.close();
  await page.waitForSelector("#pair", {state: "hidden", timeout: 15000});
}

/** Send a request and answer each confirm card in turn ("allow" or "deny"), until the reply matching `until` shows. */
async function turn(page, text, until, answers) {
  await page.click("#newChat");
  await page.fill("#inp", text);
  await page.press("#inp", "Enter");
  const plan = (answers || []).slice();
  const seen = [];
  const t0 = Date.now();
  for (;;) {
    if (until.test(await page.innerText("#log"))) break;
    const open = page.locator("[data-op] button:not([disabled])", {hasText: /^Allow$/});
    if (await open.count()) {
      const card = open.first().locator("xpath=ancestor::*[@data-op][1]");
      seen.push((await card.locator(".t").innerText()).trim());
      const a = plan.shift() || "allow";
      await card.locator("button", {hasText: a === "allow" ? /^Allow$/ : /^Don't allow$/}).click();
    }
    if (Date.now() - t0 > 90000) throw new Error(`no reply matching ${until} for "${text}"`);
    await page.waitForTimeout(150);
  }
  return seen;
}

const changeLabels = page => page.$$eval("#changeList li", ls => ls.map(l => l.firstChild.textContent));
// the changes list is one line above the message box until it is opened
const openChanges = page => page.evaluate(() => { const t = document.getElementById("chgToggle"); if (t.getAttribute("aria-expanded") !== "true") t.click(); });
const fake = (page, fn) => page.evaluate(fn);

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ignoreHTTPSErrors: true, viewport: {width: 380, height: 760}});
  await ctx.route("https://appsforoffice.microsoft.com/**", r => r.fulfill({contentType: "text/javascript", body: FAKE}));
  const page = PAGE = await ctx.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(String(e)));
  page.on("dialog", d => d.accept());                  // "later changes touch the document": the test means it

  // ============================================================================ Excel
  await page.goto(BASE + "/office/taskpane.html?host=Excel");
  await allowPanel(page);
  await page.waitForFunction(() => /Sales!A1:C5/.test(document.getElementById("ctxText").textContent), null, {timeout: 15000});
  const asked = await turn(page, "live xl demo", /Grand total on Summary/, ["allow", "deny"]);
  const reply = await page.innerText("#log");
  ok(/Grand total on Summary: 630\b/.test(reply), "Excel: the final answer quotes the total the workbook computed (630)", reply.slice(-300));
  ok(/Picture: 1 seen \(Excel, A1:E4 on sheet Sales\)/.test(reply) && await fake(page, () => __fake.pictures === 1),
     "Excel: screenshot_range drew the range in Excel and the model was shown it as a PNG", reply.slice(-400));
  ok(/Context: Q1 sales\.xlsx; Sales=A1:C5; active Sales; selection A1:C5\./.test(reply),
     "Excel: the message carried the workbook context (file, sheets with used ranges, active sheet, selection)", reply.slice(-400));
  ok(!/doc_context/.test(reply), "Excel: the panel shows what the user typed, not the context block");
  ok(asked.length === 2 && /delete rows 5/i.test(asked[0]) && /code|office\.js|javascript/i.test(asked[1]),
     "Excel: the panel asked before deleting a row and before running code, and nothing else", asked);
  let x = await fake(page, () => ({
    a1: __fake.value("Sales", "A1"), d1: __fake.sheets.Sales.fmt["0,3"], totals: ["D2", "D3", "D4"].map(a => __fake.value("Sales", a)),
    d3f: __fake.sheets.Sales.cells["2,3"], e2f: __fake.sheets.Sales.cells["1,4"], e2nf: (__fake.sheets.Sales.fmt["1,4"] || {}).nf,
    e2: __fake.value("Sales", "E2"), e4f: __fake.sheets.Sales.cells["3,4"], row5: Object.keys(__fake.sheets.Sales.cells).filter(k => k.startsWith("4,")),
    frozen: __fake.sheets.Sales.frozen, order: __fake.order, sum: __fake.value("Summary", "B1"), sumf: __fake.sheets.Summary && __fake.sheets.Summary.cells["0,1"],
    charts: __fake.sheets.Sales.charts.map(c => [c.title, c.source]), b2: __fake.value("Sales", "B2")}));
  ok(x.a1 === "Area", "Excel: A1 renamed only after the overwrite refusal and a retry with allow_overwrite", x.a1);
  ok(x.d1 && x.d1.bold === true && x.d1.fill === "#DDEBF7", "Excel: the Total header is bold with a fill", x.d1);
  ok(same(x.totals, [260, 200, 170]) && x.d3f === "=B3+C3", "Excel: the Total formula was filled down with relative references", [x.totals, x.d3f]);
  ok(x.e2f === "=D2/SUM(D$2:D$4)" && x.e4f === "=D4/SUM(D$2:D$4)" && x.e2nf === "0.0%" && Math.abs(x.e2 - 260 / 630) < 1e-9,
     "Excel: the #DIV/0! share formulas were fixed, formatted as %, and follow the row delete", [x.e2f, x.e4f, x.e2nf, x.e2]);
  ok(x.row5.length === 0 && x.b2 === 120, "Excel: row 5 (West) is gone and the rows above it are untouched", x.row5);
  ok(x.frozen === 1, "Excel: the header row is frozen");
  ok(same(x.order, ["Sales", "Summary"]) && x.sumf === "=SUM(Sales!D2:D4)" && x.sum === 630, "Excel: a Summary sheet with a cross-sheet total", [x.order, x.sumf, x.sum]);
  ok(same(x.charts, [["Q1 by region", "Sales!A1:B4"]]), "Excel: one chart of A1:B4 with its title", x.charts);
  ok(await fake(page, () => __fake.sheets.Sales.cells["0,0"] === "Area"), "Excel: code that deletes, which the user did not allow, did not run");
  let labels = await changeLabels(page);
  ok(labels.length === 10 && labels[0] === "New chart Chart 1" && labels.includes("Deleted row 5 on Sales") && labels.includes("Froze 1 row on Sales") && /Sales!D1$/.test(labels[9]), "Excel: the panel lists the 10 changes, newest first", labels);
  await page.screenshot({path: SHOTS + "/office_live_excel.png"});
  await openChanges(page);
  await page.click("#changeList li:first-child button");
  await page.waitForFunction(() => __fake.sheets.Sales.charts.length === 0, null, {timeout: 10000});
  ok(/\(undone\)/.test(await page.innerText("#changeList li:first-child")), "Excel: Undo on one change removes just the chart and marks it undone");
  await page.click("#undoAll");
  await page.waitForFunction(() => /Undid meshpool's changes|Could not undo/.test(document.body.innerText), null, {timeout: 15000});
  x = await fake(page, () => ({now: __fake.state(), was: __fake.original}));
  ok(same(x.now, x.was), "Excel: Undo all puts the workbook back exactly (cells, formats, rows, freeze, sheets)", x.now);
  ok(await page.locator("#undoAll").isHidden(), "Excel: nothing left to undo");
  // a picture file on a sheet: meshpool reads it, the panel fetches it and Excel places it at a cell
  await turn(page, "live xl image demo", /\(end\)/);
  const replyXi = await page.innerText("#log");
  ok(/Picture placed: Logo at E2 160x80\./.test(replyXi), "Excel: insert_image put the PNG at E2, 160 points wide with its own shape", replyXi.slice(-300));
  x = await fake(page, () => (__fake.sheets.Sales.shapes || []).map(p => ({name: p.name, left: p.left, top: p.top, width: p.width, height: p.height, bytes: p.bytes})));
  ok(x.length === 1 && x[0].name === "Logo" && x[0].left === 4 * 48 && x[0].top === 15 && x[0].width === 160 && x[0].height === 80 && x[0].bytes > 1000,
     "Excel: the picture is in the sheet with its bytes, at the cell, sized", x);
  await openChanges(page);
  await page.click("#changeList li:first-child button");
  await page.waitForFunction(() => (__fake.sheets.Sales.shapes || []).length === 0, null, {timeout: 10000});
  ok(true, "Excel: Undo removes the picture");

  // ============================================================================ PowerPoint
  await page.goto(BASE + "/office/taskpane.html?host=PowerPoint");
  await page.waitForSelector("#composer", {timeout: 15000});
  const askedP = await turn(page, "live ppt demo", /The deck is updated/, ["allow"]);
  ok(askedP.length === 1 && /delete/i.test(askedP[0]), "PowerPoint: the panel asked before deleting a slide, and only then", askedP);
  const replyP = await page.innerText("#log");
  ok(/"ok":true/.test(replyP), "PowerPoint: verify_slides found no layout problems", replyP.slice(-300));
  ok(/Picture: 1 seen \(PowerPoint, slide 2\)/.test(replyP) && await fake(page, () => __fake.pictures === 1),
     "PowerPoint: screenshot_slide drew the slide and the model was shown it", replyP.slice(-400));
  ok(/Context: 3 slides/.test(replyP), "PowerPoint: the message carried the deck context (slide count)", replyP.slice(-400));
  let d = await fake(page, () => __fake.read().map(s => ({layout: s.layout, shapes: s.shapes.map(sh => [sh.ph, sh.paras, sh.bold])})));
  ok(d.length === 4, "PowerPoint: four slides (one added, one copied, one deleted)", d.length);
  ok(same(d[0] && d[0].shapes, [["ctrTitle", ["Q3 Review"], 0], ["subTitle", ["Final"], 0]]), "PowerPoint: the subtitle was changed through the slide XML after a failed first find", d[0]);
  ok(d[1] && d[1].layout === "Title and Content" && same(d[1].shapes, [["title", ["Risks"], 0], ["body", ["Supply delays", "FX swings"], 0]]),
     "PowerPoint: the new Risks slide uses the layout's placeholders and was moved to position 2", d[1]);
  const hl = [["title", ["Highlights"], 0], ["body", ["Revenue up 12%", "Costs flat & stable"], 1]];
  ok(d[2] && same(d[2].shapes, hl), "PowerPoint: the body text was rewritten with a bold first line, and a bare & did not break it", d[2]);
  ok(d[3] && same(d[3].shapes, hl), "PowerPoint: the duplicate matches the original slide", d[3]);
  ok(!d.some(s => s.shapes.some(sh => sh[1].includes("Next steps"))), "PowerPoint: the Next steps slide is gone");
  labels = await changeLabels(page);
  ok(labels.length === 6 && /^Move slide 4 to 2/.test(labels[0]), "PowerPoint: six changes listed, newest first", labels);
  await page.screenshot({path: SHOTS + "/office_live_powerpoint.png"});
  await openChanges(page);
  await page.click("#changeList li:first-child button");
  await page.waitForFunction(() => __fake.read()[1].shapes[0].paras[0] === "Highlights", null, {timeout: 10000});
  ok(true, "PowerPoint: Undo on the move alone puts Risks back after the copies");
  await page.click("#undoAll");
  await page.waitForFunction(() => /Undid meshpool's changes|Could not undo/.test(document.body.innerText), null, {timeout: 20000});
  d = await fake(page, () => ({now: __fake.state(), was: __fake.original}));
  ok(same(d.now, d.was), "PowerPoint: Undo all puts the deck back exactly", d.now);
  // native charts: create, read back, update (data kept where not given), a picture file, and a delete it asks about
  const askedC = await turn(page, "live ppt chart demo", /\(end\)|the new chart did not read back|no chart tools/, ["allow"]);
  const replyC = await page.innerText("#log");
  ok(/Chart column 'Revenue and cost' over Q1,Q2,Q3,Q4: Revenue=120,135,150,170 #1F4E79; Cost=80,85,90,95 #C00000; legend bottom, labels true\./.test(replyC),
     "PowerPoint: read_slide_charts reads the updated chart back: type, title, categories kept, both series with colours, legend, labels", replyC.slice(-500));
  ok(askedC.length === 1 && /delete chart/i.test(askedC[0]), "PowerPoint: the panel asked before deleting a chart, and only then", askedC);
  let o = await fake(page, () => __fake.objects());
  const ch = o[1] && o[1].charts[0];
  ok(o[1] && o[1].charts.length === 1 && ch.type === "column" && ch.title === "Revenue and cost" && ch.legend === "b" && ch.labels &&
     same(ch.series.map(z => [z.name, z.values, z.color]), [["Revenue", [120, 135, 150, 170], "1F4E79"], ["Cost", [80, 85, 90, 95], "C00000"]]) && ch.workbook > 500,
     "PowerPoint: slide 2 holds one native chart part with its data and an embedded workbook, and the package went back in whole", o[1]);
  ok(o[2] && o[2].charts.length === 0, "PowerPoint: the doughnut chart on slide 3 was deleted", o[2]);
  const pc = o[0] && o[0].pics[0];
  ok(o[0] && o[0].pics.length === 1 && /\.png$/.test(pc.media) && pc.bytes > 500 && pc.width === 120 && pc.height === 60 && pc.left === 800 && pc.top === 20,
     "PowerPoint: the BMP went in as a PNG picture on slide 1, 120 x 60 points where asked", pc);
  ok(/Picture 120x60 at 800,20\. Slide 3 charts after delete: 0\./.test(replyC), "PowerPoint: the model got the picture's place and saw the chart gone", replyC.slice(-200));
  await page.click("#undoAll");
  await page.waitForFunction(() => __fake.objects().every(z => !z.charts.length && !z.pics.length), null, {timeout: 20000});
  d = await fake(page, () => ({now: __fake.state(), was: __fake.original}));
  ok(same(d.now, d.was), "PowerPoint: Undo all removes the chart and the picture and leaves the deck as it was", d.now);
  // the slide master and a layout: what every slide shares changes once
  const mastersWere = await fake(page, () => __fake.masterState());
  const askedM = await turn(page, "live ppt master demo", /\(end\)/, ["allow"]);
  const replyM = await page.innerText("#log");
  ok(/Masters done\. Title #1F4E79 Georgia bold true\. Band #1F4E79 960x12 line none on Title and Content\. Footer after delete: 0\./.test(replyM),
     "PowerPoint: read_slide_masters reads back the master title's new font, the layout's band and the footer gone", replyM.slice(-400));
  ok(askedM.length === 1 && /delet/i.test(askedM[0]) && /master/i.test(askedM[0]), "PowerPoint: the panel asked before deleting a master shape, and only then", askedM);
  let ms = await fake(page, () => __fake.masterState());
  const mt = ms[0].shapes.find(z => z.ph === "Title"), band = ms[0].layouts.find(l => l.name === "Title and Content").shapes.find(z => z.name === "Top band");
  ok(mt.font.color === "#1F4E79" && mt.font.name === "Georgia" && mt.font.bold === true && mt.text === mastersWere[0].shapes[0].text,
     "PowerPoint: the master's title placeholder has the new font and colour, its prompt text kept", mt);
  ok(band && band.fill === "#1F4E79" && band.line === "none" && band.width === 960 && band.height === 12 && band.top === 0,
     "PowerPoint: the Title and Content layout has a 960 x 12 band in the deck colour, no outline", band);
  ok(ms[0].shapes.length === 3 && ms[0].layouts.filter(l => l.name !== "Title and Content").every((l, i) => same(l, mastersWere[0].layouts.filter(z => z.name !== "Title and Content")[i])),
     "PowerPoint: the footer text box is gone again and the other layouts are untouched", ms[0].shapes.map(z => z.name));
  await page.click("#undoAll");
  await page.waitForFunction(was => JSON.stringify(__fake.masterState()) === was, JSON.stringify(mastersWere), {timeout: 20000}).catch(() => null);
  ms = await fake(page, () => __fake.masterState());
  ok(same(ms, mastersWere), "PowerPoint: Undo all puts the master and the layout back exactly", ms);
  // An older PowerPoint (no PowerPointApi 1.8): the slide edit says what it needs, and the deck is not touched.
  await page.evaluate(() => { sessionStorage.fakeApi = JSON.stringify({PowerPointApi: "1.4"}); });
  await page.reload();
  await page.waitForSelector("#composer", {timeout: 15000});
  await turn(page, "live ppt demo old office", /needs PowerPointApi 1\.8|too old/);
  ok(/too old to edit slides/.test(await page.innerText("#log")), "PowerPoint: an old PowerPoint gets a plain reason, not a crash");
  d = await fake(page, () => ({now: __fake.state(), was: __fake.original}));
  ok(same(d.now, d.was), "PowerPoint: and the deck is unchanged", d.now);
  await page.evaluate(() => { delete sessionStorage.fakeApi; });

  // ============================================================================ Word
  await page.goto(BASE + "/office/taskpane.html?host=Word");
  await page.waitForSelector("#composer", {timeout: 15000});
  const askedW = await turn(page, "live word demo", /tracking \w+\. \(end\)/);
  ok(askedW.length === 0, "Word: no confirm cards for ordinary edits", askedW);
  const replyW = await page.innerText("#log");
  ok(/Picture: 1 seen \(Word, page 1 of 1\)/.test(replyW) && await fake(page, () => __fake.exports === 1),
     "Word: screenshot_document exported a PDF, meshpool drew page 1 and the model was shown it", replyW.slice(-400));
  ok(/Context: 6 paragraphs, tracking Off/.test(replyW), "Word: the message carried the document context", replyW.slice(-400));
  let w = await fake(page, () => __fake.state());
  ok(same(w.paras, [["Title", "Project Plan", false], ["Heading 1", "Goals", false], ["Normal", "Launch a reliable app for field teams.", false],
                    ["Normal", "We will ship the app in Q3.", false], ["Normal", "Budget is $40,000.", false], ["Heading 1", "Timeline", false],
                    ["Normal", "Design in July, build in August.", false], ["Heading 1", "Risks", false],
                    ["List Paragraph", "Hiring may slip", true], ["List Paragraph", "Vendor costs may rise", true]]),
     "Word: four edits in one call land at the right paragraphs (text after a heading is Normal, OOXML heading, markdown list)", w.paras);
  ok(w.tracking === "TrackAll", "Word: tracked changes were turned on before editing");
  ok(same(w.comments, [["Confirm with finance", "$40,000"]]), "Word: the comment is on the amount, found after the paragraphs moved", w.comments);
  labels = await changeLabels(page);
  ok(labels.length === 4 && /^Comment on paragraph 4/.test(labels[0]) && /Tracked changes on/.test(labels[3]), "Word: four changes listed, newest first", labels);
  await page.screenshot({path: SHOTS + "/office_live_word.png"});
  await openChanges(page);
  await page.click("#changeList li:first-child button");
  await page.waitForFunction(() => __fake.comments.length === 0, null, {timeout: 10000});
  ok(true, "Word: Undo on the comment removes just the comment");
  await page.click("#undoAll");
  await page.waitForFunction(() => /Undid meshpool's changes|Could not undo/.test(document.body.innerText), null, {timeout: 15000});
  w = await fake(page, () => ({now: __fake.state(), was: __fake.original}));
  ok(same(w.now, w.was), "Word: Undo all puts the text, styles and tracking back exactly", w.now);
  await turn(page, "live word image demo", /\(end\)/);
  const replyWi = await page.innerText("#log");
  ok(/Picture in: paragraph 2 200x100\./.test(replyWi), "Word: insert_image put the picture after paragraph 1, 200 points wide", replyWi.slice(-300));
  ok(/Missing file:.*no file/i.test(replyWi), "Word: a picture path that is not there gets a plain reason", replyWi.slice(-200));
  w = await fake(page, () => __fake.paras.map(p => [p.style, p.text, p.pic ? [p.pic.width, p.pic.height, p.pic.alt, p.pic.bytes > 1000] : null]));
  ok(w.length === 7 && same(w[2], ["Normal", "", [200, 100, "Team logo", true]]) && w[1][1] === "Goals",
     "Word: the picture is its own Normal paragraph after the Goals heading, with its alt text", w);
  await openChanges(page);
  await page.click("#changeList li:first-child button");
  await page.waitForFunction(() => __fake.paras.every(p => !p.pic), null, {timeout: 10000});
  w = await fake(page, () => ({now: __fake.state(), was: __fake.original}));
  ok(same(w.now, w.was), "Word: Undo removes the picture paragraph", w.now);

  if (APP) {                                         // the panel's chats live in the panel, not in the app's chat list
    const B = new URL(APP).origin, key = new URL(APP).searchParams.get("k") || "";
    const TOK = (await (await fetch(B + "/?k=" + key)).text()).match(/token: "([^"]+)"/)[1];
    const rows = (await (await fetch(B + "/api/agent", {headers: {"X-Meshpool-Token": TOK}})).json()).sessions || [];
    const mine = rows.filter(r => (r.created || 0) >= T0 && /live (xl|ppt|word)( \w+)? demo/.test(r.title || ""));
    ok(rows.length > 0 && mine.length === 0, "the panel's chats are not listed in the app", mine.map(r => r.title));
  }
  ok(errors.length === 0, "no page errors" + (errors.length ? ": " + errors.join(" | ") : ""));
  await browser.close();
  console.log(failures ? `${failures} failed` : "all passed");
  process.exit(failures ? 1 : 0);
})().catch(async e => {
  console.error(e.message.split("\n")[0]);
  try { console.error("Panel text: " + (await PAGE.innerText("body")).slice(-1200)); } catch (x) { /* no page */ }
  process.exit(1);
});
