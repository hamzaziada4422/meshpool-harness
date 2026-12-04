// The app on older business laptops: 14 inch 1920x1080 at 150% scaling is a 1280x720 page, a cheaper E-series is 1366x768.
// At each size: no horizontal scroll, nothing wider than the page, text of at least 13 px, the chat and the deck viewer
// both usable. Usage:
//   python3 testkit/make_preview_fixtures.py FIXDIR
//   MOCK_PREVIEW_DIR=FIXDIR python3 testkit/mock_llm_long.py MOCKPORT /tmp/mock.jsonl &   (an app on PORT using it)
//   node testkit/ux_laptop.js PORT PROJECT_DIR SHOT_DIR
const {chromium} = require("playwright");
const fs = require("fs");
const [port, projRoot, shots] = process.argv.slice(2);
const BASE = `http://127.0.0.1:${port}`;
fs.mkdirSync(shots, {recursive: true});
let bad = 0;
const check = (name, ok, detail = "") => { if (!ok) bad++; console.log((ok ? "PASS " : "FAIL ") + name + (detail ? "  " + detail : "")); };

// Visible elements that stick out past the right edge of the page, and text smaller than 13 px (icons and the
// tiny counter badges are left out: only elements that carry their own words).
const audit = () => {
  const W = document.documentElement.clientWidth, out = {over: [], small: [], hscroll: document.documentElement.scrollWidth > W + 1};
  const seen = new Set();
  for (const el of document.querySelectorAll("body *")) {
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    if (!r.width || !r.height || cs.visibility === "hidden" || cs.display === "none" || +cs.opacity === 0) continue;
    if (el.closest("[hidden],svg,script,style,.sr-only,#pvStage,.pv-th,.pvth,pre,code")) continue;
    const label = el.tagName.toLowerCase() + (el.id ? "#" + el.id : "") + (el.className && typeof el.className === "string" ? "." + el.className.trim().split(/\s+/).slice(0, 2).join(".") : "");
    let clip = el.parentElement; let clipped = false;
    while (clip && clip !== document.body) { const o = getComputedStyle(clip); if (/(hidden|auto|scroll)/.test(o.overflowX) && clip.getBoundingClientRect().right <= r.left + 1) { clipped = true; break; } clip = clip.parentElement; }
    if (r.right > W + 1 && r.left < W && !clipped && !el.closest("[aria-hidden=true]")) out.over.push(label + " right=" + Math.round(r.right));
    const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim().length > 1);
    if (own && parseFloat(cs.fontSize) < 12.5 && !/mono/i.test(cs.fontFamily) && !seen.has(label)) { seen.add(label); out.small.push(label + " " + cs.fontSize + ' "' + el.textContent.trim().slice(0, 24) + '"'); }
  }
  out.over = out.over.slice(0, 8); out.small = out.small.slice(0, 14);
  return out;
};

(async () => {
  const b = await chromium.launch({executablePath: "/opt/pw-browsers/chromium", args: ["--no-sandbox"]});
  for (const [w, h] of [[1280, 720], [1366, 768]]) {
    const ctx = await b.newContext({viewport: {width: w, height: h}, deviceScaleFactor: 1});
    const p = await ctx.newPage(); const errs = []; p.on("pageerror", e => errs.push(e.message));
    await p.addInitScript(() => { try { localStorage.setItem("mp_permsAsked", "1"); localStorage.setItem("mp_cards_off", '["key","github","project"]'); } catch (e) {} });
    await p.goto(BASE + "/"); await p.waitForSelector("#input"); await p.waitForTimeout(1200);
    for (let i = 0; i < 4; i++) { const c = await p.$('button:has-text("Continue"), button:has-text("Start using Meshpool")'); if (!c) break; await c.click(); await p.waitForTimeout(500); }
    const tag = `${w}x${h}`; const proj = projRoot + "/" + w + "-" + Date.now(); fs.mkdirSync(proj, {recursive: true});
    const seeAudit = async (name) => {
      const a = await p.evaluate(audit);
      check(`${tag} ${name}: no sideways scroll`, !a.hscroll);
      check(`${tag} ${name}: nothing cut off on the right`, a.over.length === 0, a.over.join(" | "));
      check(`${tag} ${name}: text at least 13 px`, a.small.length === 0, a.small.join(" | "));
      await p.screenshot({path: `${shots}/${tag}-${name}.png`});
    };
    await seeAudit("home");
    // a chat that makes a deck and other files
    await p.evaluate(p => { return post("/api/projects", {action: "add", path: p}).then(() => loadProjects()); }, proj);
    await p.evaluate(p => { S.draft.project = p; S.draft.mode = "auto"; renderBar(); }, proj);
    await p.fill("#input", "make previews please"); await p.keyboard.press("Enter");
    await p.waitForSelector(".msg-ai", {timeout: 60000});
    const id = await p.evaluate(() => S.cur.id);
    await p.waitForFunction(id => api("/api/agent/" + id + "?since=0").then(v => v.state === "idle"), id, {timeout: 120000, polling: 1500});
    await p.waitForSelector(".pvcards .pvcard", {timeout: 30000}).catch(() => {});
    await p.waitForTimeout(800);
    await seeAudit("chat");
    // the composer is reachable and the last reply visible
    const comp = await p.evaluate(() => { const i = document.querySelector("#input").getBoundingClientRect(); return {bottom: i.bottom, h: innerHeight}; });
    check(`${tag} chat: the message box is on screen`, comp.bottom <= comp.h + 1, JSON.stringify(comp));
    // the deck viewer beside the chat
    const card = await p.$('.pvcard[data-pv="deck.pptx"]');
    if (card) {
      await card.click(); await p.waitForSelector("#pvp:not([hidden])", {timeout: 20000});
      await p.waitForFunction(() => { const i = document.querySelector("#pvStage img"); return i && i.complete && i.naturalWidth > 0; }, null, {timeout: 120000}).catch(() => {});
      await p.waitForTimeout(500);
      const g = await p.evaluate(() => { const v = document.querySelector("#pvp").getBoundingClientRect(), m = document.querySelector(".main").getBoundingClientRect(), s = [...document.querySelectorAll("#pvStage img")].map(i => i.getBoundingClientRect()).sort((a, b) => b.width - a.width)[0], inp = document.querySelector("#input")?.getBoundingClientRect(); return {viewer: Math.round(v.width), chat: Math.round(m.width), slide: s ? [Math.round(s.width), Math.round(s.height)] : null, inputOn: !!inp && inp.width > 200 && inp.bottom <= innerHeight + 1, vTop: Math.round(v.top), vBottom: Math.round(v.bottom), H: innerHeight}; });
      check(`${tag} deck viewer: opens beside the chat and the slide is big enough`, g.viewer >= 400 && g.chat >= 300 && g.slide && g.slide[0] >= 340, JSON.stringify(g));
      check(`${tag} deck viewer: the message box stays usable`, g.inputOn, JSON.stringify(g));
      check(`${tag} deck viewer: fits the window height`, g.vBottom <= g.H + 1, JSON.stringify(g));
      await seeAudit("deckviewer");
      await p.keyboard.press("Escape"); await p.waitForTimeout(300);
    } else check(`${tag} deck card present`, false);
    for (const pg of ["memory", "projects", "scheduled", "artifacts", "plugins"]) {
      await p.evaluate(n => goPage(n), pg); await p.waitForTimeout(900); await seeAudit(pg);
    }
    await p.evaluate(() => { const s = document.querySelector('[onclick*="openSettings"], #settingsBtn, [data-act="settings"]'); if (s) s.click(); else if (window.openSettings) openSettings(); });
    await p.waitForTimeout(1000); await seeAudit("settings");
    check(`${tag}: no script errors`, errs.length === 0, errs.slice(0, 2).join(" | "));
    await ctx.close();
  }
  await b.close();
  console.log(bad ? `${bad} FAILED` : "ALL PASSED"); process.exit(bad ? 1 : 0);
})();
