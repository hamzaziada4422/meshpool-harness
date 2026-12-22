// The Chat and Code tabs: a Word document from a chat, the Git panel of a code folder, two Settings pages.
// Usage: node modes.js OUT_DIR
const {chromium} = require("playwright");
const {checks, setMode} = require("./checks.js");
(async () => {
  const {check, done} = checks();
  const out = process.argv[2]; const b = await chromium.launch(); const p = await b.newPage({viewport: {width: 1440, height: 900}});
  const errs = []; p.on("pageerror", e => errs.push(e.message)); p.on("console", m => { if (m.type() === "error") errs.push(m.text()); });
  await p.addInitScript(() => { try { localStorage.clear(); } catch (e) {} });
  await p.goto("http://127.0.0.1:8799/"); await p.waitForSelector(".hero");
  // chat, in a folder, with the default agent for chats
  await setMode(p, "cowork"); await p.evaluate(() => newThread("/tmp/proj2")); await p.waitForTimeout(500);
  check("Chat tab: a new chat in the folder", await p.evaluate(() => S.mode === "chat" && !S.cur && S.draft.project === "/tmp/proj2"));
  await p.screenshot({path: out + "/m1-chat-home.png"});
  await p.fill("#input", "Write a word doc report"); await p.keyboard.press("Enter");
  // it may ask before it writes: answer Allow like a user
  const ended = () => p.evaluate(() => !!(S.cur?.view?.state === "idle" && (S.cur.log || []).some(e => e.type === "turn_end")));
  for (let i = 0; i < 360 && !(await ended()); i++) {
    await p.evaluate(async () => { const ap = (S.cur?.log || []).filter(e => e.type === "approval"); const done = new Set((S.cur?.log || []).filter(e => e.type === "approval_done").map(e => e.id));
      for (const e of ap) if (!done.has(e.id)) await post(`/api/agent/${S.cur.id}/answer`, {id: e.id, decision: "yes"}); }).catch(() => {});
    await p.waitForTimeout(500);
  }
  const log = await p.evaluate(() => (S.cur?.log || []).filter(e => ["assistant", "error", "status"].includes(e.type)).map(e => e.type + ":" + (e.text || "").slice(0, 80)));
  check("the chat finishes without an error", (await ended()) && !log.some(x => x.startsWith("error")), log.slice(-4).join(" | "));
  await p.waitForTimeout(1500); await p.screenshot({path: out + "/m2-chat-done.png"});
  // code
  await setMode(p, "code"); await p.evaluate(() => newThread("/tmp/proj1")); await p.waitForTimeout(500);
  check("Code tab: a new chat in the folder", await p.evaluate(() => S.mode === "code" && !S.cur && S.draft.project === "/tmp/proj1")); await p.screenshot({path: out + "/m3-code-home.png"});
  await p.evaluate(() => togglePanel("git", true)); await p.waitForTimeout(4000);
  check("the Git panel opens with something in it", (await p.isVisible("#panel")) && (await p.textContent("#pbody")).trim().length > 10, await p.textContent("#pbody")); await p.screenshot({path: out + "/m4-code-git.png"});
  await p.click("#acctBtn"); await p.waitForSelector(".scrim #mbody"); await p.evaluate(() => renderSection("harnesses")); await p.waitForTimeout(600);
  check("Settings lists the agents", /meshpool work/i.test(await p.textContent("#mbody")) && /Any task/.test(await p.textContent("#mbody")), await p.textContent("#mbody")); await p.screenshot({path: out + "/m5-agents.png"});
  await p.evaluate(() => renderSection("connectors")); check("Settings lists the connectors", !!(await p.waitForSelector("#cnl", {timeout: 15000}).catch(() => null))); await p.screenshot({path: out + "/m6-connectors.png"});
  check("no page errors", !errs.length, errs.join(" | ")); await b.close(); process.exit(done());
})().catch(e => { console.error("CRASH", e.message); process.exit(2); });
