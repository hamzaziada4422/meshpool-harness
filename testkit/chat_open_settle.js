// Does a long chat settle when it opens? Opens the chat of a dev app and samples the chat's scroll position and height
// every 250 ms for 25 s with nobody touching it. A chat that keeps scrolling shows a scrollTop that never stops.
// Usage: NODE_PATH=$(npm root -g) node testkit/chat_open_settle.js PORT SESSION_ID
const {chromium} = require("playwright");
const [port, sid] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch(); const p = await (await b.newContext({viewport: {width: 1280, height: 860}})).newPage();
  await p.goto(`http://127.0.0.1:${port}/`); await p.waitForSelector("#input");
  await p.evaluate(async () => { await loadThreads(); }); await p.waitForTimeout(1000); await p.evaluate(id => openThread(id), sid);
  const s = [];
  for (let i = 0; i < 100; i++) { await p.waitForTimeout(250); s.push(await p.evaluate(() => { const c = document.querySelector("#conv"); return c ? [Math.round(c.scrollTop), c.scrollHeight] : [0, 0]; })); }
  const moves = s.filter((x, i) => i && (x[0] !== s[i - 1][0] || x[1] !== s[i - 1][1])).length;
  const last = s.slice(-20), still = last.every(x => x[0] === last[0][0] && x[1] === last[0][1]);
  console.log(JSON.stringify({first: s[0], at5s: s[19], at12s: s[47], end: s[99], samples_that_changed: moves, still_in_last_5s: still}));
  await b.close();
})();
