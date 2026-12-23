// Scroll and layout audit for meshpool: every page and Settings tab at several window sizes, the sidebar and a long chat.
// Usage: node scroll_audit.js PORT OUT.json          (ENGINE=webkit for the engine of the Mac app's window)
// The app must hold the heavy test data: seed_heavy.py, synth_long_session.py and seed_memory.py (run_all.sh does it).
// Prints a FIND line per finding and "N/M passed" (M views looked at, N without a finding); exits 1 on any finding.
const pw = require("playwright");
const ENGINE = process.env.ENGINE || "chromium";   // ENGINE=webkit approximates the Mac app's WKWebView
// Playwright's WebKit when it is installed, else WebKitGTK (webkit_gtk.js), else stop: an engine that is not there is
// a failure, never a skipped audit.
let standIn = false;
const launch = async () => {
  if (ENGINE !== "webkit" || fs.existsSync(pw.webkit.executablePath())) return pw[ENGINE].launch();
  console.log("Playwright's WebKit is not installed here; using WebKitGTK");
  standIn = true;
  return require("./webkit_gtk.js").launch();
};
const fs = require("fs");
const [port, outFile] = process.argv.slice(2);
const BASE = `http://127.0.0.1:${port}`;
const SIZES = [[1440, 900], [1323, 860], [1024, 700], [800, 600]];
const findings = [];
const views = new Set();
const add = (where, size, rule, msg) => { views.add(`[${size}] ${where}`); findings.push({where, size, rule, msg}); console.log(`FIND [${size}] ${where} :: ${rule} :: ${msg}`); };

const MEASURE = () => {
  const out = {hover: [], vert: [], loading: false, docX: document.documentElement.scrollWidth > innerWidth + 1};
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 2 && r.height > 2 && s.display !== "none" && s.visibility !== "hidden"; };
  const name = e => (e.id ? "#" + e.id : e.tagName.toLowerCase() + (e.className && typeof e.className === "string" ? "." + e.className.trim().split(/\s+/).slice(0, 2).join(".") : ""));
  for (const e of document.querySelectorAll("body *")) {
    if (!vis(e)) continue;
    const s = getComputedStyle(e);
    if (/(auto|scroll)/.test(s.overflowX) && e.scrollWidth > e.clientWidth + 2) {
      let widest = null, w = 0;
      for (const c of e.querySelectorAll("*")) { const r = c.getBoundingClientRect(); if (r.width > w && vis(c)) { w = r.width; widest = c; } }
      const er = e.getBoundingClientRect();
      const culprit = [...e.querySelectorAll("*")].filter(vis).find(c => c.getBoundingClientRect().right > er.right + 2);
      out.hover.push(`${name(e)} scrolls sideways (${e.scrollWidth}px content in ${e.clientWidth}px)` + (culprit ? `; sticks out: ${name(culprit)} "${(culprit.textContent || "").trim().slice(0, 40)}"` : ""));
    }
    if (/(auto|scroll)/.test(s.overflowY) && e.scrollHeight > e.clientHeight + 2) out.vert.push(name(e));
  }
  const txt = document.body.innerText || "";
  out.loading = /(^|\n)\s*Loading(\.\.\.|…)\s*(\n|$)/.test(txt);
  return out;
};

const SCROLL_ALL = async () => {   // every vertical scroller: scroll to the bottom, check it got there and its last item shows
  const res = [];
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 2 && r.height > 2 && s.display !== "none" && s.visibility !== "hidden"; };
  const name = e => (e.id ? "#" + e.id : e.tagName.toLowerCase() + (e.className && typeof e.className === "string" ? "." + e.className.trim().split(/\s+/).slice(0, 2).join(".") : ""));
  for (const e of document.querySelectorAll("body *")) {
    const s = getComputedStyle(e);
    if (!vis(e) || !/(auto|scroll)/.test(s.overflowY) || e.scrollHeight <= e.clientHeight + 2) continue;
    e.scrollTop = e.scrollHeight;
    await new Promise(r => setTimeout(r, 250));
    const max = e.scrollHeight - e.clientHeight;
    if (e.scrollTop < max - 3) res.push(`${name(e)} stops ${Math.round(max - e.scrollTop)}px short of its end`);
    // only items this scroller itself scrolls: not inside a closed <details>, a hidden ancestor or an inner scroller
    const own = c => { if (c.closest("details:not([open])") && !c.matches("summary")) return false;
      for (let a = c.parentElement; a && a !== e; a = a.parentElement) { const s2 = getComputedStyle(a);
        if (/(auto|scroll|hidden|clip)/.test(s2.overflowY) || s2.display === "none" || s2.visibility === "hidden") return false; }
      return true; };
    const kids = [...e.querySelectorAll("*")].filter(c => vis(c) && own(c));
    const er = e.getBoundingClientRect();
    const last = kids.reduce((a, c) => (c.getBoundingClientRect().bottom > (a ? a.getBoundingClientRect().bottom : -1e9) ? c : a), null);
    if (last && last.getBoundingClientRect().bottom > er.bottom + 4 && getComputedStyle(last).position !== "fixed")
      res.push(`${name(e)}: at the bottom, its last item ${name(last)} "${(last.textContent || "").trim().slice(0, 30)}" is still ${Math.round(last.getBoundingClientRect().bottom - er.bottom)}px below the visible area`);
    e.scrollTop = 0;
  }
  return res;
};

(async () => {
  const b = await launch();
  for (const [w, h] of SIZES) {
    const size = `${w}x${h}`;
    const ctx = await b.newContext({viewport: {width: w, height: h}});
    const p = await ctx.newPage();
    const errs = [];
    p.on("pageerror", e => errs.push("pageerror: " + e.message));
    p.on("console", m => { if (m.type() === "error" && !/favicon/.test(m.text())) errs.push("console: " + m.text().slice(0, 200)); });
    p.on("response", r => { if (r.url().includes("/api/") && r.status() >= 400) errs.push(`HTTP ${r.status()} ${r.request().method()} ${r.url().replace(BASE, "").split("?")[0]}`); });
    p.on("dialog", d => d.dismiss());
    await p.addInitScript(() => { try { localStorage.setItem("mp_permsAsked", "1"); } catch (e) {} });
    await p.goto(BASE + "/");
    await p.waitForTimeout(2500);
    const flush = where => { const e = errs.splice(0); for (const x of [...new Set(e)]) add(where, size, "error", x); };
    const audit = async where => {
      views.add(`[${size}] ${where}`);
      await p.waitForTimeout(1500);
      let m = await p.evaluate(MEASURE);
      if (m.loading) { await p.waitForTimeout(6000); m = await p.evaluate(MEASURE); if (m.loading) add(where, size, "stuck-loading", "still shows Loading after 7 s"); }
      if (m.docX) add(where, size, "page-sideways", "the whole page scrolls sideways");
      for (const x of m.hover) add(where, size, "sideways-scroll", x);
      for (const x of await p.evaluate(SCROLL_ALL)) add(where, size, "scroll", x);
      flush(where);
    };
    await audit("home");
    for (const pg of ["projects", "artifacts", "scheduled", "plugins", "memory", "work"]) {
      try { await p.evaluate(n => goPage(n), pg); } catch (e) { add("page " + pg, size, "error", e.message); continue; }
      await audit("page " + pg);
    }
    const secs = await p.evaluate(() => SECTIONS.map(x => x[0]));
    for (const s of secs) {
      try { await p.evaluate(k => openSettings(k), s); } catch (e) { add("settings " + s, size, "error", e.message); continue; }
      await audit("settings " + s);
      // every tab inside the section
      // a section with one tab does not show it; with more, every one of them must be there to click
      const tabs = await p.$$eval(".scrim [role=tab], .scrim .tabs button, .set-tabs button", els => els.length === 1 && !els[0].getClientRects().length ? [] : els.map((e, i) => i));
      for (const i of tabs) {
        try { await p.locator(".scrim [role=tab], .scrim .tabs button, .set-tabs button").nth(i).click({timeout: 2000}); } catch (e) { add(`settings ${s} tab ${i + 1}`, size, "tab-did-not-open", String(e.message).split("\n")[0]); continue; }
        await audit(`settings ${s} tab ${i + 1}`);
      }
    }
    await p.evaluate(() => closeSettings?.()).catch(() => {});
    await ctx.close();
  }

  // ---- chat and sidebar scrolling at 1280x800
  const ctx = await b.newContext({viewport: {width: 1280, height: 800}});
  const p = await ctx.newPage();
  await p.addInitScript(() => { try { localStorage.setItem("mp_permsAsked", "1"); } catch (e) {} });
  await p.goto(BASE + "/"); await p.waitForTimeout(2500);
  const side = await p.evaluate(async () => {
    const sc = [...document.querySelectorAll("#side *")].find(e => /(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 2);
    if (!sc) return {err: "sidebar has no scroller"};
    const before = sc.querySelectorAll(".th, [data-sid], .side-item, li").length;
    for (let i = 0; i < 30; i++) { sc.scrollTop = sc.scrollHeight; await new Promise(r => setTimeout(r, 120)); }
    const after = sc.querySelectorAll(".th, [data-sid], .side-item, li").length;
    return {before, after, atEnd: sc.scrollTop >= sc.scrollHeight - sc.clientHeight - 3, h: sc.scrollHeight};
  });
  console.log("SIDEBAR", JSON.stringify(side));
  if (side.err) add("sidebar", "1280x800", "scroll", side.err);
  else if (!side.atEnd) add("sidebar", "1280x800", "scroll", "sidebar does not reach its end with 256 chats");

  // the long chat
  views.add("[1280x800] sidebar"); views.add("[1280x800] long chat");
  const sid = "20261202-153914-0128";
  const t0 = Date.now();
  await p.evaluate(id => openThread(id), sid).catch(async () => { await p.goto(BASE + "/#chat/" + sid); });
  await p.waitForTimeout(500);
  await p.waitForFunction(() => document.querySelectorAll("#conv .msg-user, #conv .msg").length > 0, null, {timeout: 30000}).catch(() => {});
  const openMs = Date.now() - t0;
  // measured once the chat has stopped growing: it loads in parts and holds the last message in view until then, so
  // scrolling up earlier is undone (seen in WebKitGTK on a busy computer; the same view opened by hand was right)
  for (let last = -1, same = 0, i = 0; same < 4 && i < 60; i++) { const h = await p.evaluate(() => document.querySelector("#conv")?.scrollHeight || 0); same = h === last ? same + 1 : 0; last = h; await p.waitForTimeout(250); }
  const st = await p.evaluate(async () => {
    const c = document.querySelector("#conv"); if (!c) return {err: "no #conv"};
    const res = {atBottom0: c.scrollTop >= c.scrollHeight - c.clientHeight - 30, nodes0: c.querySelectorAll("*").length, users0: c.querySelectorAll(".msg-user").length};
    c.scrollTop = Math.max(0, c.scrollTop - 1500); await new Promise(r => setTimeout(r, 600));
    const j = document.querySelector(".jumpdown"); res.jumpShown = !!j && !j.hidden && getComputedStyle(j).display !== "none";
    for (let i = 0; i < 60; i++) { c.scrollTop = 0; await new Promise(r => setTimeout(r, 200)); }
    res.users1 = c.querySelectorAll(".msg-user").length; res.top = c.scrollTop;
    res.firstText = (c.querySelector(".msg-user")?.innerText || "").trim().slice(0, 40);
    if (j && res.jumpShown) { j.click(); await new Promise(r => setTimeout(r, 1500)); res.backAtBottom = c.scrollTop >= c.scrollHeight - c.clientHeight - 30; }
    const keep = c.scrollTop = Math.round(c.scrollHeight / 2); await new Promise(r => setTimeout(r, 400));
    res.midHeld = Math.abs(c.scrollTop - keep) < 5;
    return res;
  });
  console.log("LONGCHAT open ms", openMs, JSON.stringify(st));
  // WebKitGTK here draws without a graphics card through a proxy, 2 to 3 times slower than Chromium on the same chat
  // (checked by hand: 5.7 s against 3.1 s on a busy computer), so its time says little about the Mac: only a hang counts
  if (openMs > (standIn ? 30000 : 5000)) add("long chat", "1280x800", "slow", `opening a 2,800-event chat took ${openMs} ms`);
  if (st.err) add("long chat", "1280x800", "scroll", st.err);
  else {
    if (!st.atBottom0) add("long chat", "1280x800", "scroll", "the chat did not open scrolled to the latest message");
    if (!st.jumpShown) add("long chat", "1280x800", "scroll", "no Jump to latest button after scrolling up 1,500 px");
    if (st.jumpShown && !st.backAtBottom) add("long chat", "1280x800", "scroll", "Jump to latest did not return to the bottom");
    if (!/^Step 0\b/.test(st.firstText || "")) add("long chat", "1280x800", "scroll", `scrolling to the very top does not reach the first message (top shows "${st.firstText}")`);
    if (!st.midHeld) add("long chat", "1280x800", "scroll", "scroll position jumped while idle in the middle of the chat");
  }
  // Up in steps, as a wheel does: what was on screen must have moved by exactly the step, in every frame. In WebKit, the
  // engine of the Mac window, 37 of 60 steps wobbled and 14 ended up to 480 px off before 0.0.52.
  const wobble = await p.evaluate(async () => {
    const c = document.querySelector("#conv"), r = c.getBoundingClientRect(), raf = () => new Promise(f => requestAnimationFrame(() => f())), bad = [];
    for (let k = 0; k < 60 && c.scrollTop > 500; k++) {
      const was = [...document.querySelectorAll("#col .msg-ai, #col .msg-user, #col details.work")].map(e => [e, e.getBoundingClientRect()]).filter(([, b]) => b.height && b.top >= r.top && b.bottom <= r.bottom);
      c.scrollTop -= 400; let worst = 0;
      for (let i = 0; i < 5; i++) { await raf(); for (const [e, b] of was) worst = Math.max(worst, Math.abs(e.getBoundingClientRect().bottom - b.bottom - 400)); }
      if (worst > 3) bad.push(Math.round(worst));
    }
    return bad; });
  console.log("STEPS off", JSON.stringify(wobble));
  if (wobble.length) add("long chat", "1280x800", "scroll", `${wobble.length} of 60 steps up moved the text by another amount than the step, by up to ${Math.max(...wobble)} px`);
  // switch away and back: is the position kept?
  // Kept means: the same message at the same height on screen. The scroll number itself changes when items above it, until
  // then a guess, get their real height, so it says nothing about what the reader sees.
  const reading = () => p.evaluate(() => { const c = document.querySelector("#conv"); if (!c) return null; const r = c.getBoundingClientRect();
    for (let y = r.top + 20; y < r.bottom; y += 10) { const e = document.elementFromPoint(r.left + r.width / 2, y)?.closest(".msg-ai,.msg-user"); if (e) return {text: e.textContent.trim().slice(0, 60), y: Math.round(e.getBoundingClientRect().top)}; }
    return null; });
  const pos = await reading();
  await p.evaluate(() => goPage("projects")); await p.waitForTimeout(800);
  await p.goBack().catch(() => {}); await p.waitForTimeout(2500);
  const pos2 = await reading();
  console.log("BACK pos", JSON.stringify(pos), JSON.stringify(pos2));
  if (!pos || !pos2 || pos2.text !== pos.text || Math.abs(pos2.y - pos.y) > 10) add("long chat", "1280x800", "scroll", `leaving the chat and pressing Back does not keep the reading position (${JSON.stringify(pos)} before, ${JSON.stringify(pos2)} after)`);
  await b.close();
  fs.writeFileSync(outFile, JSON.stringify({findings, side, longchat: st, openMs, back: [pos, pos2]}, null, 1));
  console.log("DONE", findings.length, "findings");
  const bad = new Set(findings.map(f => `[${f.size}] ${f.where}`)).size;
  console.log(`\n${views.size - bad}/${views.size} passed`);
  process.exit(findings.length ? 1 : 0);
})().catch(e => { console.log("CRASH", e.message); fs.writeFileSync(outFile, JSON.stringify({findings, crash: e.message}, null, 1)); process.exit(1); });
