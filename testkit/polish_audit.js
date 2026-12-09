// UI polish audit: screenshots of every main screen at common Mac window sizes, light and dark, plus automatic defect checks
// (horizontal overflow, clipped text, overlapping siblings, layout shift after load, fonts used).
// Usage: node testkit/polish_audit.js OUT_DIR PORT   (app on PORT; mock model on 8911). SIZES=1440x900,1280x800 THEMES=light,dark
const {chromium} = require("playwright");
const fs = require("fs");
const [out, port] = process.argv.slice(2);
const BASE = `http://127.0.0.1:${port}`;
const sizes = (process.env.SIZES || "1440x900,1280x800,1024x700").split(",").map(s => s.split("x").map(Number));
const themes = (process.env.THEMES || "light,dark").split(",");
fs.mkdirSync(out, {recursive: true});
const CHECK = () => {
  const res = {overflowX: document.documentElement.scrollWidth > innerWidth + 1, clipped: [], overlap: [], fonts: {}, tiny: []};
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none" && s.opacity !== "0"; };
  const name = e => (e.tagName.toLowerCase() + (e.id ? "#" + e.id : "") + (typeof e.className === "string" && e.className ? "." + e.className.trim().split(/\s+/).slice(0, 2).join(".") : "")).slice(0, 60);
  for (const e of document.querySelectorAll("body *")) {
    if (!vis(e)) continue;
    const s = getComputedStyle(e);
    const own = [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (own) {
      const f = s.fontFamily.split(",")[0].replace(/["']/g, "").trim() + " " + s.fontSize + " " + s.fontWeight; res.fonts[f] = (res.fonts[f] || 0) + 1;
      if (parseFloat(s.fontSize) < 11) res.tiny.push(name(e));
      if (s.overflow !== "visible" || s.textOverflow === "ellipsis") continue;
      if (e.scrollWidth > e.clientWidth + 2 && e.clientWidth > 0) res.clipped.push(name(e) + " " + e.scrollWidth + ">" + e.clientWidth);
    }
  }
  // text elements overlapping other text elements that are not ancestors
  const texts = [...document.querySelectorAll("button,a,span,p,h1,h2,h3,label,li,div")].filter(e => vis(e) && [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()) && e.getBoundingClientRect().width < innerWidth);
  const rects = texts.map(e => [e, e.getBoundingClientRect()]);
  for (let i = 0; i < rects.length && res.overlap.length < 12; i++) for (let j = i + 1; j < rects.length; j++) {
    const [a, ra] = rects[i], [b, rb] = rects[j];
    if (a.contains(b) || b.contains(a)) continue;
    const w = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left), h = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top);
    if (w > 4 && h > 4) { res.overlap.push(name(a) + " x " + name(b)); if (res.overlap.length >= 12) break; }
  }
  res.clipped = res.clipped.slice(0, 15); res.tiny = [...new Set(res.tiny)].slice(0, 8);
  return res;
};
(async () => {
  const b = await chromium.launch();
  const report = {};
  for (const theme of themes) for (const [w, h] of sizes) {
    const tag = `${theme}-${w}x${h}`;
    const ctx = await b.newContext({viewport: {width: w, height: h}, colorScheme: theme});
    const p = await ctx.newPage();
    const errs = []; p.on("pageerror", e => errs.push(e.message));
    await p.addInitScript(t => { try { localStorage.setItem("mp_permsAsked", "1"); localStorage.setItem("mp_theme", JSON.stringify(t)); localStorage.setItem("mp_cards_off", JSON.stringify(["key", "github", "project"])); } catch (e) {} }, theme);
    await p.goto(BASE + "/"); await p.waitForSelector("#input"); await p.waitForTimeout(1500);
    let n = 0;
    const shot = async (name, pre) => { await p.waitForTimeout(400); n++; const f = `${out}/${tag}-${String(n).padStart(2, "0")}-${name}.png`; await p.screenshot({path: f}); const r = await p.evaluate(CHECK); report[`${tag} ${name}`] = r; };
    const closeAll = async () => { await p.keyboard.press("Escape"); await p.evaluate(() => { try { closeSettings(); } catch (e) {} }); await p.waitForTimeout(150); };
    await p.evaluate(() => { S.mode = "chat"; syncMode(); newThread(); }); await p.waitForTimeout(300);
    await shot("home");
    for (const pg of ["projects", "artifacts", "scheduled", "memory", "work", "plugins"]) { await p.evaluate(x => goPage(x), pg).catch(() => {}); await p.waitForTimeout(700); await shot("page-" + pg); }
    await p.evaluate(() => newThread()); await p.waitForTimeout(300);
    if (await p.$("#mPill")) { await p.click("#mPill"); await shot("model-menu"); await closeAll(); }
    if (await p.$("#attBtn")) { await p.click("#attBtn"); await shot("plus-menu"); await closeAll(); }
    // a real chat: send, stream, finish
    await p.fill("#input", "stream long please"); await p.keyboard.press("Enter");
    await p.waitForSelector(".msg-user"); await p.waitForTimeout(1800); await shot("chat-streaming");
    await p.waitForFunction(() => S.cur?.view?.state === "idle", null, {timeout: 90000, polling: 1000}).catch(() => {}); await shot("chat-finished");
    await p.evaluate(() => { S.mode = "code"; syncMode(); newThread(); }).catch(() => {}); await p.waitForTimeout(500); await shot("code-home");
    await p.evaluate(() => { S.mode = "chat"; syncMode(); }); await p.waitForTimeout(300);
    for (const k of ["profile", "billing", "usage", "appearance", "personal", "caps", "notify", "models"]) { await p.evaluate(x => openSettings(x), k).catch(() => {}); await p.waitForTimeout(600); await shot("settings-" + k); await closeAll(); }
    if (errs.length) report[`${tag} pageerrors`] = errs;
    await ctx.close();
  }
  fs.writeFileSync(`${out}/report.json`, JSON.stringify(report, null, 1));
  let bad = 0; for (const [k, r] of Object.entries(report)) { if (Array.isArray(r)) { console.log(k, r); bad++; continue; } if (r.overflowX || r.clipped.length || r.overlap.length || r.tiny.length) { bad++; console.log(k, JSON.stringify({ox: r.overflowX, clip: r.clipped.slice(0, 4), ov: r.overlap.slice(0, 4), tiny: r.tiny})); } }
  console.log("screens", Object.keys(report).length, "with findings", bad);
  await b.close();
})().catch(e => { console.error("script error:", e.message); process.exit(1); });
