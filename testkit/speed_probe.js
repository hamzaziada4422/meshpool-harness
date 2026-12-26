// One round of the speed area: how long a person waits, measured on the page. Started by tech/speed.py and tech/longday.py:
//   node speed_probe.js APP_PORT MODEL_PORT SETUP.json         prints one JSON line {name: milliseconds}
const {chromium} = require("playwright"), fs = require("fs"), http = require("http");
const [port, mport, setup] = process.argv.slice(2), SET = JSON.parse(fs.readFileSync(setup, "utf8")), out = {};
const lab = (path, body) => new Promise((ok, bad) => { const q = http.request({host: "127.0.0.1", port: mport, path, method: "POST"}, r => { r.resume(); r.on("end", ok); }); q.on("error", bad); q.end(JSON.stringify(body)); });
const tag = () => `(ref qs${Array.from({length: 9}, () => "abcdefghijklmnop"[Math.floor(Math.random() * 16)]).join("")}z)`;
(async () => {
  const b = await chromium.launch(), p = await (await b.newContext({viewport: {width: 1440, height: 900}})).newPage();
  await p.addInitScript(() => { try { localStorage.setItem("mp_permsAsked", "1"); localStorage.setItem("mp_onbDone", "1"); } catch (e) {} });
  let t = Date.now();
  await p.goto(`http://127.0.0.1:${port}/`); await p.waitForFunction(() => typeof S !== "undefined" && S.booted && document.querySelector("#input")?.offsetHeight, null, {timeout: 120000}); out["window drawn"] = Date.now() - t;
  await p.waitForTimeout(1500);
  const open = async (id, name) => { out[name] = await p.evaluate(async id => { const t = performance.now(); openThread(id); while (!(S.cur && S.cur.id === id && S.cur.view && !S.cur.stage && document.querySelector("#col .msg-ai, #col .msg-user"))) { await new Promise(r => requestAnimationFrame(r)); if (performance.now() - t > 60000) return null; } await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); return Math.round(performance.now() - t); }, id); await p.waitForTimeout(700); };
  await open(SET.reader, "open a chat"); await open(SET.long500, "open a chat of 500 messages"); await open(SET.reader, "open a chat again");
  const g = tag(); await lab("/lab/case", {tag: g, steps: [{text: "Firstword and the rest of the reply."}]});
  await p.fill("#input", `Say it, please ${g}`);
  const seen = p.evaluate(async () => { const t = performance.now(); while (!document.querySelector("#col").textContent.includes("Firstword")) { await new Promise(r => requestAnimationFrame(r)); if (performance.now() - t > 60000) return null; } return performance.now(); });
  const from = await p.evaluate(() => performance.now()); await p.keyboard.press("Enter"); const at = await seen; out["first word"] = at === null ? null : Math.round(at - from); await p.waitForTimeout(2500);
  // typing an answer: from the key to the picture, 60 letters
  await p.evaluate(() => { const w = window.__k = []; const i = document.querySelector("#input"); let t = 0; i.addEventListener("keydown", () => { t = performance.now(); }, true); i.addEventListener("input", () => { const c = t; requestAnimationFrame(() => { const m = new MessageChannel(); m.port1.onmessage = () => w.push(performance.now() - c); m.port2.postMessage(0); }); }); i.focus(); });
  await p.keyboard.type("the rent of june is higher than the plan and we should say so", {delay: 25}); await p.waitForTimeout(300);
  const k = (await p.evaluate(() => window.__k)).sort((a, b) => a - b); out["a letter typed"] = Math.round(k[Math.floor(k.length / 2)]); out["a letter typed, slowest of 20"] = Math.round(k[Math.floor(k.length * .95)]); await p.fill("#input", "");
  for (const f of ["board.pptx", "memo.docx", "plan.xlsx"]) { const v = await p.evaluate(async f => { const t = performance.now(); openPreview(curRoot(), f); const ok = () => { const s = document.querySelector("#pvStage"); if (!s) return false; const im = [...s.querySelectorAll("img")]; return s.querySelector("table, .pv-pagewrap img, .dv-s img, canvas, .docx, svg") && (!im.length || im.some(i => i.complete && i.naturalWidth)); }; while (!ok()) { await new Promise(r => requestAnimationFrame(r)); if (performance.now() - t > 60000) return null; } return Math.round(performance.now() - t); }, f); out["preview " + f] = v; await p.evaluate(() => closePreview()); await p.waitForTimeout(500); }
  console.log(JSON.stringify(out)); await b.close();
})().catch(e => { console.log(JSON.stringify({...out, error: e.message.split("\n")[0]})); process.exit(1); });
