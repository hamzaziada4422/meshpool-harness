// The design pictures of every screen (docs/plan/look, section 5.4) on Sara's home (testkit/look_profile.py home).
// Usage: node testkit/look_shots.js [--area home,reply] [--mode light,dark] [--size 1440,760] [--lang en,ar] [--only NAME]
//        [--out /tmp/mp-look/before] [--home /tmp/mp-look/home] [--port 9760] [--list]
// Writes OUT/<area>/<name>-<mode>-<size>-<lang>.png. Nothing given: everything, about 15 minutes; one area in one mode,
// size and language takes 10 to 40 seconds. Run parts side by side with a different --port each (each uses PORT and PORT+1),
// through testkit/heavy.sh, after `. testkit/swarm_env.sh`. Every run works on its own copy of the home; Sara's files are shared.
const {chromium} = require("playwright");
const {spawn, spawnSync} = require("child_process");
const fs = require("fs"), path = require("path"), http = require("http");
const ROOT = path.resolve(__dirname, "..");
const arg = (k, d) => { const i = process.argv.indexOf("--" + k); return i < 0 ? d : process.argv[i + 1]; };
const list = (k, d) => arg(k, d).split(",").filter(Boolean);
const OUT = arg("out", "/tmp/mp-look/before"), HOME = arg("home", "/tmp/mp-look/home"), PORT = +arg("port", 9760), ONLY = arg("only", "");
const sleep = ms => new Promise(r => setTimeout(r, ms));

/* ---------- the screens: area -> [name, what to do]. h has the page and the helpers below ---------- */
const chat = (title, at = "end") => async h => { await h.chat(title); await h.at(at); };
const page = (name, tab, also) => async h => { await h.page(name, tab); if (also) await also(h); };
const setting = k => async h => { await h.page$(k => openSettings(k), k); await h.wait(1500); };
const AREAS = {
  home: [
    ["home", async h => { await h.fresh(); }],
    ["home-writing", async h => { await h.fresh(); await h.p.fill("#input", "Turn the Harbourline savings tracker into two slides for Gillian. Lead with what is at risk."); await h.wait(2500); }],
    ["home-in-project", async h => { await h.fresh(); await h.page$(() => { S.draft.pid = S.pj.find(p => /Najd/.test(p.name)).id; renderTop(); renderBar(); renderHero(); }); }]],
  first: [                                             // on a home where nothing was set up
    ["first-1-sign-in", async h => { await h.p.waitForSelector("#onb .onb-card"); }],
    ["first-2-where-to-work", async h => {              // the sign-in itself happens in the browser; from here on the app has a key
      await h.page$(() => post("/api/settings", {values: {MESHPOOL_API_KEY: "test-key-1234", MESHPOOL_BASE_URL: "http://127.0.0.1:" + window.LOOK_PORT + "/v1"}})); await h.reload();
      await h.page$(() => { document.querySelector("#onb")?.remove(); store("onbFull", 1); permStep(null, {keyOk: true}); }); await h.wait(1200); }],
    ["first-3-home", async h => { await h.click("#oDone"); await h.wait(2500); }]],
  empty: [                                             // set up, but nothing done yet
    ["empty-home", async h => { await h.fresh(); }],
    ["empty-projects", page("projects")], ["empty-artifacts", page("artifacts")], ["empty-scheduled", page("scheduled")],
    ["empty-memory", page("memory")], ["empty-recap", page("work")],
    ["empty-code", async h => { await h.mode("code"); }]],
  box: [
    ["box-plus-menu", async h => { await h.fresh(); await h.p.click("#attBtn"); }],
    ["box-model-menu", async h => { await h.fresh(); await h.p.click("#mPill"); }],
    ["box-permission-menu", async h => { await h.chat("Savings tracker"); await h.p.click("#aPill"); }],
    ["box-slash-menu", async h => { await h.fresh(); await h.p.click("#input"); await h.p.keyboard.type("/"); }],
    ["box-attachments", async h => { await h.fresh(); await h.p.setInputFiles("#fileIn", ["Najd Grocers growth plan/Site map.png", "Najd Grocers growth plan/Board paper on store openings.docx", "Harbourline cost review/Savings tracker.xlsx", "Harbourline cost review/Cost review interim report.pdf"].map(f => path.join(h.docs, f)));
      await h.p.fill("#input", "Compare these and tell me where the numbers do not match."); await h.wait(1500); }],
    ["box-in-chat", async h => { await h.chat("Growth plan for the board"); await h.p.setInputFiles("#fileIn", [path.join(h.docs, "Najd Grocers growth plan/Openings by year.png")]); await h.p.fill("#input", "Use this chart on slide 3 in place of the table."); await h.wait(1200); }]],
  reply: [
    ["reply-table", chat("Board paper on store openings", "top")],
    ["reply-steps-open", async h => { await h.chat("Interim report for Harbourline"); await h.page$(() => { const w = document.querySelector("#col .work"); w.open = true; }); await h.at("top"); }],
    ["reply-maths-quote", chat("Store economics model", "How is the return")],
    ["reply-code", chat("Store economics model", "Can I get it in Excel")],
    ["reply-short-answer", chat("Train times to Eastmouth", "top")],
    ["reply-arabic", chat("Reply to Khalid about Al Narjis", "top")],
    ["reply-running", async h => { await h.live("Final report for Harbourline"); }],
    ["reply-running-progress", async h => { await h.live("Final report for Harbourline"); await h.page$(() => { if (!S.panel) document.querySelector("#panelBtn").click(); }); await h.wait(900); }]],
  files: [
    ["file-word", chat("Office move memo")], ["file-deck", chat("Growth plan for the board")], ["file-workbook", chat("Move budget", "Set up a budget")],
    ["file-pdf", chat("Floor plans for Aldgate")], ["file-web-page", chat("Savings dashboard")], ["file-picture", chat("Site map from the shortlist")],
    ["files-several", chat("Proposal for Westgate Hospitals")], ["file-arabic", chat("ملخص خطة النمو")]],
  preview: [
    ["preview-word", async h => { await h.chat("Board paper on store openings"); await h.preview("Najd Grocers growth plan", "Board paper on store openings.docx"); }],
    ["preview-workbook", async h => { await h.chat("Savings tracker"); await h.preview("Harbourline cost review", "Savings tracker.xlsx"); }],
    ["preview-deck", async h => { await h.chat("Growth plan for the board"); await h.preview("Najd Grocers growth plan", "Growth plan for the board.pptx"); }],
    ["preview-web-page", async h => { await h.chat("Savings dashboard"); await h.preview("Harbourline cost review", "Savings dashboard.html"); }],
    ["preview-pdf", async h => { await h.chat("Interim report for Harbourline"); await h.preview("Harbourline cost review", "Cost review interim report.pdf"); }],
    ["preview-table", async h => { await h.chat("Supplier spend by category"); await h.preview("Harbourline cost review", "Supplier spend by category.csv"); }],
    ["preview-none", async h => { await h.chat("Board pack for 14 January"); await h.preview("Najd Grocers growth plan", "Board pack for 14 January.zip"); }]],
  ask: [
    ["ask-delete", async h => { await h.live("Clear out old files"); await h.p.waitForSelector(".appr .acts"); }],
    ["ask-outside-folder", async h => { await h.live("Papers for the steering group"); await h.p.waitForSelector(".appr .acts"); }],
    // today's normal chats have no question tool (agent/core.py, _tool_names_base), so the card is drawn from its event
    ["ask-question", async h => { await h.chat("Board paper on store openings"); await h.page$(() => { S.cur.view.open = {approvals: [], question: "q1", office_ops: []}; applyEv({type: "user", text: "Now make the deck for the meeting.", images: []});
      applyEv({type: "question", id: "q1", timeout_s: 900, questions: [
        {question: "Who will see this deck?", header: "Audience", options: [{label: "The full board", description: "Seven slides, the decision first", recommended: true}, {label: "Noura and her team", description: "All the numbers, twelve slides"}, {label: "The bank", description: "Payback, risk and the facility"}]},
        {question: "Which language?", header: "Language", options: [{label: "English", recommended: true}, {label: "Arabic"}, {label: "Both, two files"}]}]}); }); await h.at("end"); }]],
  artifacts: [
    ["artifacts", page("artifacts")], ["artifacts-more", page("artifacts", "", h => h.scroll(760))],
    ["artifacts-sheets", page("artifacts", "Sheets")],
    ["recap", page("work")], ["recap-more", page("work", "", h => h.scroll(1400))]],
  sidebar: [
    ["sidebar", async h => { await h.start(); await h.fresh(); await h.page$(() => { S.pj.slice(0, 2).forEach(p => S.pjOpen.add(p.id)); renderSide(); }); await h.side(); }],
    ["sidebar-more-menu", async h => { await h.fresh(); await h.side(); await h.p.click('.nv[data-nv="more"]'); }],
    ["search", async h => { await h.fresh(); await h.page$(() => openSearch()); await h.p.waitForSelector("#srchList .sres"); }],
    ["search-results", async h => { await h.fresh(); await h.page$(() => openSearch()); await h.p.fill("#srchIn", "crane"); await h.wait(1200); }],
    ["search-nothing", async h => { await h.fresh(); await h.page$(() => openSearch()); await h.p.fill("#srchIn", "insurance claim"); await h.wait(1200); }],
    ["projects", page("projects")],
    ["project", async h => { await h.project("Najd"); }], ["project-more", async h => { await h.project("Harbourline"); await h.scroll(620); }]],
  settings: ["profile", "general", "billing", "usage", "appearance", "notify", "company", "personal", "connectors", "skills", "permissions", "data", "office", "harnesses", "about"].map(k => ["settings-" + k, setting(k)]),
  plugins: [
    ["plugins", page("plugins")], ["connect", page("plugins", "connectors")], ["connect-more", page("plugins", "connectors", h => h.scroll(900))], ["skills", page("plugins", "skills")]],
  memory: [
    ["memory", page("memory")], ["memory-facts", page("memory", "", h => h.scroll(640))],
    ["scheduled", page("scheduled")], ["scheduled-templates", page("scheduled", "templates")],
    ["scheduled-new", page("scheduled", "", async h => { await h.page$(() => { taskDialog({name: "Weekly savings summary", prompt: "Read the savings tracker and write a one page summary.", when: "weekly", day: "fri", time: "16:00"}); }); })]],
  errors: [
    ["error-failed-job", chat("Reference letters for Westgate", "top")],
    ["error-chat-not-found", async h => { await h.fresh(); await h.page$(() => openThread("20261201-000000-0000")); }],
    ["error-server-gone", async h => { await h.chat("Move budget"); await h.p.route("**/api/**", r => r.abort()); await h.p.fill("#input", "Add the crates to the budget."); await h.p.keyboard.press("Enter"); await h.wait(6000); }]],
  code: [
    ["code-home", async h => { await h.mode("code"); }],
    ["code-chat", chat("Desk booking page", "top")], ["code-list", chat("Rename the client files by date", "top")],
    ["code-changes", async h => { await h.chat("Desk booking page"); await h.page$(() => { if (!S.panel) document.querySelector("#panelBtn").click(); }); await h.wait(900); }]],
};
const LIVE = {                                          // chats that only exist while the app runs: [project, mode, what Sara wrote]
  "Final report for Harbourline": ["Harbourline", "auto", "Write the first draft of the final report for Harbourline from the tracker, the interviews and the interim report. Ten pages, the three decisions first."],
  "Clear out old files": ["Harbourline", "ask", "Clear out the old zip files and last week's summary in this folder. We do not need them any more."],
  "Papers for the steering group": ["Harbourline", "ask", "Put a copy of the steering group papers in my Downloads folder, I want to send them from my phone."]};

/* ---------- one app with its test model on a home of its own ---------- */
const kids = [], homes = [];
const up = url => new Promise(r => http.get(url, x => { x.resume(); r(x.statusCode < 500); }).on("error", () => r(false)));
async function boot(kind, lang) {
  const home = fs.mkdtempSync("/tmp/mp-look-home-"), docs = path.join(HOME, "user/Documents");
  homes.push(home);
  if (kind === "sara") {
    const today = Math.floor(Date.now() / 864e5), mark = path.join(HOME, ".look-day");
    while (true) { try { fs.mkdirSync(HOME + ".lock"); break; } catch (e) { if (e.code !== "EEXIST" || Date.now() - fs.statSync(HOME + ".lock", {throwIfNoEntry: false})?.mtimeMs > 120000) { fs.rmSync(HOME + ".lock", {recursive: true, force: true}); fs.mkdirSync(path.dirname(HOME), {recursive: true}); } await sleep(500); } }    // runs side by side make it once
    try { if (!fs.existsSync(docs) || !fs.existsSync(mark) || fs.readFileSync(mark, "utf8") !== String(today)) {       // "today" in the story is today: a home from another day is made again
      run(["testkit/look_profile.py", "home", HOME]); fs.writeFileSync(mark, String(today));
    } } finally { fs.rmSync(HOME + ".lock", {recursive: true, force: true}); }
    fs.cpSync(path.join(HOME, "previews"), path.join(home, "previews"), {recursive: true});
    run(["testkit/look_profile.py", "home", home, "--docs", docs, "--port", String(PORT + 1), "--lang", lang]);
  } else fs.writeFileSync(path.join(home, "meshpool.config"), `MH_UI_LANG=${lang}\n` + (kind === "empty" ? `MESHPOOL_BASE_URL=http://127.0.0.1:${PORT + 1}/v1\nMESHPOOL_API_KEY=test-key-1234\nMH_ONBOARDED=1\n` : ""));
  const go = (args, cwd, env, log) => { const k = spawn("python3", args, {cwd, env: {...process.env, ...env}, stdio: ["ignore", fs.openSync(path.join(home, log), "a"), fs.openSync(path.join(home, log), "a")]}); kids.push(k); return k; };
  go(["testkit/look_profile/model.py", String(PORT + 1), path.join(home, "model.jsonl")], ROOT, {}, "model.log");
  fs.mkdirSync(path.join(home, "user"), {recursive: true});
  go(["-m", "meshpool_harness", "ui", "--port", String(PORT), "--no-browser"], path.join(ROOT, "app"),
     {MESHPOOL_HOME: home, HOME: kind === "sara" ? path.join(HOME, "user") : path.join(home, "user"), MH_UI_OPEN_PAGE: "1", MH_BROWSER_HEADLESS: "1", MH_LEARN: "0", MH_APPROVAL_TIMEOUT_S: "0"}, "app.log");
  for (let i = 0; i < 80 && !(await up(`http://127.0.0.1:${PORT}/`)); i++) await sleep(250);
  const said = fs.readFileSync(path.join(home, "app.log"), "utf8");
  if (!said.includes(`127.0.0.1:${PORT}/`)) throw new Error(`port ${PORT} is taken, or the app did not start:\n${said.slice(-600)}`);
  return docs;
}
function run(args) { const r = spawnSync("python3", args, {cwd: ROOT, encoding: "utf8"}); if (r.status) throw new Error(r.stderr.slice(-800)); }
async function stop() { for (const k of kids.splice(0)) if (k.exitCode === null) { k.kill("SIGTERM"); await Promise.race([new Promise(r => k.once("exit", r)), sleep(6000).then(() => k.kill("SIGKILL"))]); } for (const h of homes.splice(0)) fs.rmSync(h, {recursive: true, force: true, maxRetries: 5}); }

/* ---------- what the screens above use ---------- */
function helpers(p, docs, size) {
  const h = {p, docs, wait: ms => p.waitForTimeout(ms), page$: (f, a) => p.evaluate(f, a)};
  h.ready = async () => { await p.waitForFunction(() => typeof S !== "undefined" && S.booted || document.querySelector("#onb"), null, {timeout: 20000}); await h.wait(700); };
  h.reload = async () => { await p.reload(); await h.ready(); };
  h.click = async sel => { await p.locator(sel).first().click({timeout: 4000}); await h.wait(500); };
  h.mode = async m => { await h.page$(m => { document.querySelector(m === "code" ? "#modeCode" : "#modeChat").click(); }, m); await h.wait(400); await h.page$(() => newThread()); await h.wait(900); };
  h.fresh = async () => { await h.mode("chat"); };
  h.settle = async () => { for (let i = 0; i < 40; i++) { if (!(await h.page$(() => !!document.querySelector(".pvth.wait, .pvbig.wait, .pv-note.busy, .wait .pvi, .skel, #col.loading, .deck-loading") || [...document.images].some(i => i.src && !i.complete && i.getBoundingClientRect().top < innerHeight)))) return; await h.wait(250); } };
  h.open = async id => { await h.page$(id => openThread(id), id); await p.waitForFunction(id => S.cur?.id === id && S.cur.view && document.querySelector("#col .msg-user"), id, {timeout: 15000}); await h.wait(1200); };
  h.chat = async title => { const id = await h.page$(t => S.threads.find(x => x.title === t)?.id, title); if (!id) throw new Error("no chat " + title); await h.open(id); };
  h.at = async where => {                              // "top", "end", or the start of one of Sara's messages
    await h.settle();
    if (where !== "end") { await p.mouse.move(size / 2 + 100, 300); await p.mouse.wheel(0, -200); await h.wait(300); }     // a person who scrolls up is not pulled back to the end
    await h.page$(w => { const c = document.querySelector("#conv"); if (w === "end") c.scrollTop = 1e6; else if (w === "top") c.scrollTop = 0; else { const m = [...document.querySelectorAll("#col .msg-user")].find(x => x.innerText.includes(w)); c.scrollTop += m.getBoundingClientRect().top - c.getBoundingClientRect().top - 24; } }, where);
    await h.wait(500); };
  h.scroll = async y => { await h.page$(y => { document.querySelector("#conv").scrollTop = y; }, y); await h.wait(600); };
  h.page = async (name, tab) => {
    if (await h.page$(() => S.mode === "code")) await h.fresh();
    await h.page$(([n, t]) => { if (typeof G !== "undefined") G.tab[n] = t || undefined; goPage(n); }, [name, tab]); await h.wait(1800); };
  h.project = async word => { await h.page$(w => openProject(S.pj.find(x => x.name.includes(w)).id), word); await h.wait(1800); };
  h.preview = async (project, file) => { await h.page$(([r, f]) => openPreview(r, f), [path.join(docs, project), file]); await h.wait(1200); await h.settle(); await h.wait(900); };
  h.side = async () => { if (size < 900) { await p.click("#showSide"); await h.wait(500); } };
  h.start = async (name = "Final report for Harbourline") => {        // start a live chat once and let it reach its waiting point
    const [word, mode, text] = LIVE[name];
    const had = await h.page$(t => S.threads.find(x => x.title === t)?.id, name);
    if (had) return had;
    const id = await h.page$(async ([word, mode, text, name]) => {
      const pj = S.pj.find(x => x.name.includes(word)), v = await post("/api/agent", {workdir: pj.link.path, project_id: pj.id, kind: "cowork", mode, task: text});
      await post("/api/threads/" + v.id, {action: "rename", title: name}).catch(() => {}); await post(`/api/agent/${v.id}/send`, {text}); return v.id; }, [word, mode, text, name]);
    await p.waitForFunction(async ([id, ask]) => { const v = await api(`/api/agent/${id}?since=0`); return ask ? v.state === "waiting" : v.events.filter(e => e.type === "tool_end").length >= 2; }, [id, mode === "ask"], {timeout: 45000, polling: 700});
    await h.page$(() => loadThreads()); return id; };
  h.live = async name => {
    await h.open(await h.start(name));
    await h.page$(() => document.querySelectorAll("#col .note").forEach(n => /Hermes agent/.test(n.textContent) && n.remove()));      // said on this computer only: the installed app has that agent
    await h.at("end"); };
  return h;
}

(async () => {
  if (process.argv.includes("--list")) { for (const [a, s] of Object.entries(AREAS)) console.log(a + ": " + s.map(x => x[0]).join(" ")); return; }
  const areas = list("area", Object.keys(AREAS).join(",")), bad = [], t0 = Date.now(); let n = 0;
  for (const a of areas) if (!AREAS[a]) throw new Error(`no area ${a}: ${Object.keys(AREAS).join(", ")}`);
  const b = await chromium.launch();
  try {
    for (const lang of list("lang", "en,ar")) for (const kind of ["first", "empty", "sara"]) {
      const mine = areas.filter(a => (["first", "empty"].includes(a) ? a : "sara") === kind);
      if (!mine.length) continue;
      const modes = list("mode", "light,dark"), sizes = list("size", "1440,760").map(Number);
      let docs = kind === "first" ? "" : await boot(kind, lang);
      for (const mode of modes) for (const size of sizes) {
        if (kind === "first") { await stop(); docs = await boot(kind, lang); }                // the first run happens once per home
        const ctx = await b.newContext({viewport: {width: size, height: 900}, colorScheme: mode, reducedMotion: "reduce", locale: lang === "ar" ? "ar" : "en-GB", timezoneId: "Europe/London"});
        await ctx.addInitScript(([m, port, first]) => { try { window.LOOK_PORT = port; if (!first) localStorage.setItem("mp_permsAsked", "1"); localStorage.setItem("mp_theme", JSON.stringify(m)); } catch (e) { /* a frame without storage */ } }, [mode, PORT + 1, kind === "first"]);
        const p = await ctx.newPage(), h = helpers(p, docs, size);
        p.on("pageerror", e => bad.push(`page error, ${mode} ${size} ${lang}: ${e.message}`));
        await p.goto(`http://127.0.0.1:${PORT}/`); await h.ready();
        for (const a of mine) for (const [name, act] of AREAS[a]) {
          if (ONLY && !ONLY.split(",").includes(name)) continue;
          try {
            await act(h); await h.settle(); await h.wait(300);
            await p.mouse.move(size - 3, 3);
            fs.mkdirSync(path.join(OUT, a), {recursive: true});
            await p.screenshot({path: path.join(OUT, a, `${name}-${mode}-${size}-${lang}.png`)}); n++;
          } catch (e) { bad.push(`${name} ${mode} ${size} ${lang}: ${e.message.split("\n")[0]}`); }
          await p.unrouteAll({behavior: "ignoreErrors"});
          if (kind !== "first") { await h.page$(() => { localStorage.clear(); sessionStorage.clear(); }).catch(() => {}); await p.goto("about:blank"); await p.goto(`http://127.0.0.1:${PORT}/`); await h.ready(); }    // each picture starts from a clean page
        }
        await ctx.close();
      }
      await stop();
    }
  } finally { await b.close(); await stop(); }
  console.log(`${n} pictures in ${OUT}, ${Math.round((Date.now() - t0) / 1000)} s` + (bad.length ? `\n${bad.length} PROBLEMS\n  ` + bad.join("\n  ") : ""));
  process.exit(bad.length ? 1 : 0);
})().catch(async e => { console.error(e.message); await stop(); process.exit(1); });
