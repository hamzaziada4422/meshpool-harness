// What opening a long chat costs the page's own processor time, two versions side by side and in turn.
// Usage: node open_cost.js "NAME=PORT NAME=PORT" CHAT OTHER_CHAT OUT.json     (TIMES=10; SPEED=1,4 the page slowed down so many times)
// From the click on the chat in the list to the page at rest: the thread's own time (not the clock) that Chromium reports for the
// page's tasks, its scripts, styles and layout; and from one more round with the profiler the functions that took it.
const {chromium} = require("playwright"), fs = require("fs");
const apps = process.argv[2].trim().split(/\s+/).map(x => x.split("=")), [chat, other, out] = process.argv.slice(3), TIMES = +(process.env.TIMES || 10), SPEED = (process.env.SPEED || "1,4").split(",").map(Number);
const med = a => { const s = [...a].sort((x, y) => x - y), n = s.length; return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2; };
(async () => {
  let req = 0;
  const b = await chromium.launch(), res = [], prof = {};
  const round = async (name, port, speed, profile) => {
    const c = await b.newContext({viewport: {width: 1440, height: 900}}), p = await c.newPage(), d = await c.newCDPSession(p);
    await p.addInitScript(() => { try { localStorage.setItem("mp_permsAsked", "1"); } catch (e) {} }); await p.goto(`http://127.0.0.1:${port}/`); await p.waitForTimeout(1500);
    await p.evaluate(id => openThread(id), other); await p.waitForFunction(id => S.cur?.id === id && !S.cur.stage && !S.settling, other, {timeout: 90000}); await p.waitForTimeout(1200);
    await d.send("Performance.enable", {timeDomain: "threadTicks"}); if (speed > 1) await d.send("Emulation.setCPUThrottlingRate", {rate: speed});
    if (profile) { await d.send("Profiler.enable"); await d.send("Profiler.setSamplingInterval", {interval: 500}); await d.send("Profiler.start"); }
    const title = await p.evaluate(id => S.threads.find(t => t.id === id)?.title || "", chat); req = 0; p.on("request", r => { if (/\/api\//.test(r.url())) req++; });
    const get = async () => Object.fromEntries((await d.send("Performance.getMetrics")).metrics.map(m => [m.name, m.value])), a = await get(), t0 = Date.now();
    const row = p.locator("#sideList").getByText(title || "no such chat").first(), clicked = await row.click({timeout: 4000}).then(() => true, () => false);
    if (!clicked) await p.evaluate(id => { openThread(id); }, chat);
    // at rest: the chat stands, and its length and place are the same for 40 frames
    await p.evaluate(id => new Promise(done => { let last = "", same = 0; const tick = () => { const e = document.querySelector("#conv"), now = S.cur?.id === id && !S.cur.stage && !S.settling && S.cur.view && document.querySelector("#col .msg-ai, #col .msg-user") ? `${e.scrollTop}|${e.scrollHeight}|${document.querySelectorAll("#col *").length}` : ""; same = now && now === last ? same + 1 : 0; last = now; same > 40 ? done() : requestAnimationFrame(tick); }; tick(); }), chat);
    const z = await get(), v = k => Math.round((z[k] - a[k]) * 1000), r = {name, speed, clicked, task: v("TaskDuration"), script: v("ScriptDuration"), style: v("RecalcStyleDuration"), layout: v("LayoutDuration"), layouts: z.LayoutCount - a.LayoutCount, requests: req, clock: Date.now() - t0};
    if (profile) { const {profile: f} = await d.send("Profiler.stop"), self = {}, by = {}; f.nodes.forEach(n => { by[n.id] = `${n.callFrame.functionName || "(no name)"} ${n.callFrame.url.split("/").pop().split("?")[0]}:${n.callFrame.lineNumber + 1}`; });
      f.samples.forEach((id, i) => { self[by[id]] = (self[by[id]] || 0) + f.timeDeltas[i] / 1000; }); prof[`${name} ${speed}`] = Object.entries(self).filter(e => !/^\((idle|program)/.test(e[0])).sort((x, y) => y[1] - x[1]).slice(0, 14).map(([k, v]) => [k, Math.round(v)]); }
    await c.close(); return r;
  };
  if (!process.env.WARM) for (const [n, port] of apps) await round(n, port, 1);          // the first one warms the server up and is not counted
  for (const speed of SPEED) { for (let i = 0; i < TIMES; i++) for (const [n, port] of i % 2 ? [...apps].reverse() : apps) { res.push(await round(n, port, speed)); if (out) fs.writeFileSync(out, JSON.stringify({rounds: res, functions: prof}, null, 1)); } if (!process.env.NOPROF) for (const [n, port] of apps) await round(n, port, speed, true); }
  await b.close(); if (out) fs.writeFileSync(out, JSON.stringify({rounds: res, functions: prof}, null, 1));
  for (const speed of SPEED) { const m = {}; for (const [n] of apps) { const r = res.filter(x => x.name === n && x.speed === speed); m[n] = med(r.map(x => x.task));
      console.log(`${n}, ${speed === 1 ? "normal speed" : `1/${speed} speed`}: ${m[n]} ms of processor time (${Math.min(...r.map(x => x.task))} to ${Math.max(...r.map(x => x.task))}), scripts ${med(r.map(x => x.script))}, style ${med(r.map(x => x.style))}, layout ${med(r.map(x => x.layout))} in ${med(r.map(x => x.layouts))} layouts; ${med(r.map(x => x.requests))} requests; by the clock ${med(r.map(x => x.clock))} ms; ${r.filter(x => x.clicked).length} of ${r.length} by a real click`); }
    const [x, y] = apps; if (y) console.log(`  ${y[0]} to ${x[0]}: ${(m[y[0]] / m[x[0]]).toFixed(2)}`); for (const [n] of apps) console.log(`  ${n}: ${(prof[`${n} ${speed}`] || []).slice(0, 6).map(e => `${e[0]} ${e[1]}`).join("; ")}`); }
})().catch(e => { console.log("stopped", e.message.split("\n")[0]); process.exit(1); });
