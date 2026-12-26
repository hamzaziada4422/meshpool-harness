// Drives WebKitGTK (the Linux build of the engine in the Mac app's window) through WebKitWebDriver, with the small part
// of Playwright's API that scroll_audit.js uses. For a computer where Playwright's own WebKit cannot be installed.
// Needs WebKitWebDriver (Debian and Ubuntu: apt install webkit2gtk-driver) and, with no display, Xvfb.
//
// WebDriver has no init scripts and no page events, so the page is loaded through a proxy in this process: it passes
// every byte on, notes the status of each response, and adds one script to the page (with the nonce of the page's own
// security policy) that runs the init scripts first and keeps page errors and console errors for on("pageerror")
// and on("console").
const http = require("http");
const fs = require("fs");
const path = require("path");
const {spawn, execFileSync} = require("child_process");
const sleep = ms => new Promise(r => setTimeout(r, ms));
const which = p => { try { return execFileSync("sh", ["-c", `command -v ${p}`]).toString().trim(); } catch (e) { return ""; } };
const ELEMENT = "element-6066-11e4-a52e-4f735466cecf";

function miniBrowser() {
  const roots = ["/usr/lib", "/usr/lib64", "/usr/libexec"].filter(fs.existsSync);
  for (const v of ["webkit2gtk-4.1", "webkitgtk-6.0", "webkit2gtk-4.0"]) for (const r of roots)
    for (const d of [r, ...fs.readdirSync(r).map(x => path.join(r, x))]) { const p = path.join(d, v, "MiniBrowser"); if (fs.existsSync(p)) return p; }
  return "";
}

// a page without any of the app's code, for a control: go(n) shows another long list in the part that scrolls
const BARE = `<!DOCTYPE html><meta charset="utf-8"><style>body{margin:0;font:15px sans-serif}#box{position:absolute;inset:0 0 0 240px;overflow-y:auto}p{margin:12px 40px}</style><div id="box"></div>
<script>function go(n){const b=document.getElementById("box");b.innerHTML=Array.from({length:120},(_,i)=>"<p>List "+n+", line "+(i+1)+": "+"rent and margin ".repeat(1+(i*n)%5)+"</p>").join("");b.scrollTop=0}go(0)</script>`;

const listen = srv => new Promise((ok, bad) => { srv.on("error", bad); srv.listen(0, "127.0.0.1", () => ok(srv.address().port)); });
const freePort = async () => { const s = http.createServer(); const p = await listen(s); await new Promise(r => s.close(r)); return p; };

async function xvfb(kids) {                       // a display of its own when the computer has none
  if (process.env.DISPLAY) return process.env.DISPLAY;
  if (!which("Xvfb")) throw new Error("no display and no Xvfb (apt install xvfb)");
  const x = spawn("Xvfb", ["-displayfd", "3", "-screen", "0", "1920x1200x24", "-nolisten", "tcp"], {stdio: ["ignore", "ignore", "ignore", "pipe"]});
  kids.push(x);
  const n = await new Promise((ok, bad) => { x.stdio[3].once("data", d => ok(d.toString().trim())); x.once("exit", () => bad(new Error("Xvfb did not start"))); });
  return ":" + n;
}

async function launch() {
  const driver = which("WebKitWebDriver"), binary = miniBrowser();
  if (!driver || !binary) throw new Error("WebKitGTK is not installed: " + (driver ? "no MiniBrowser" : "no WebKitWebDriver") + " (apt install webkit2gtk-driver)");
  const kids = [], port = await freePort();
  const stop = () => kids.reverse().forEach(k => { try { k.kill(); } catch (e) { /* gone already */ } });
  process.on("exit", stop);
  const display = await xvfb(kids);
  kids.push(spawn(driver, [`--port=${port}`], {env: {...process.env, DISPLAY: display}, stdio: "ignore"}));
  // what the window on the display shows, for drawn(): a small program of its own, started when it is first asked
  let eye = null; const asks = [];
  const look = q => new Promise((ok, bad) => {
    if (!eye) { eye = spawn(process.env.PYTHON || "python3", [path.join(__dirname, "window_eye.py"), display], {stdio: ["pipe", "pipe", "ignore"]}); kids.push(eye); let buf = "";
      eye.on("exit", () => asks.splice(0).forEach(a => a[1](new Error("window_eye.py ended"))));
      eye.stdout.on("data", d => { buf += d; for (let i; (i = buf.indexOf("\n")) >= 0;) { const a = asks.shift(), v = JSON.parse(buf.slice(0, i)); buf = buf.slice(i + 1); v.error ? a[1](new Error(v.error)) : a[0](v); } }); }
    asks.push([ok, bad]); eye.stdin.write(JSON.stringify(q) + "\n");
  });
  const agent = new http.Agent({keepAlive: true});
  const wd = (method, url, body) => new Promise((ok, bad) => {
    const data = body === undefined ? null : Buffer.from(JSON.stringify(body));
    const r = http.request({host: "127.0.0.1", port, method, path: url, agent, headers: data ? {"Content-Type": "application/json", "Content-Length": data.length} : {}}, res => {
      const parts = []; res.on("data", d => parts.push(d)); res.on("end", () => {
        let v; try { v = JSON.parse(Buffer.concat(parts).toString()).value; } catch (e) { return bad(new Error("WebKitWebDriver: " + e.message)); }
        if (res.statusCode >= 400) return bad(new Error(`${v?.error}: ${v?.message}`)); ok(v);
      });
    });
    r.on("error", bad); r.end(data);
  });
  for (let i = 0; ; i++) { try { await wd("GET", "/status"); break; } catch (e) { if (i > 80) throw e; await sleep(250); } }
  const version = {v: ""}, open = new Set();

  async function newContext({viewport}) {
    const s = await wd("POST", "/session", {capabilities: {alwaysMatch: {unhandledPromptBehavior: "dismiss", timeouts: {script: 300000, pageLoad: 60000},
      "webkitgtk:browserOptions": {binary, args: ["--automation"]}}}});
    const at = p => `/session/${s.sessionId}${p}`;
    version.v = s.capabilities.browserVersion;
    const inits = [], on = {pageerror: [], console: [], response: [], dialog: []};
    const emit = (ev, x) => on[ev].forEach(f => f(x));
    let origin = "", proxy = null, base = "", late = null;
    const KEYS = {PageUp: "\ue00e", PageDown: "\ue00f", End: "\ue010", Home: "\ue011", ArrowLeft: "\ue012", ArrowUp: "\ue013", ArrowRight: "\ue014", ArrowDown: "\ue015", Tab: "\ue004", Enter: "\ue007", Escape: "\ue00c", Space: " ", Shift: "\ue008", Control: "\ue009"};
    const press = async combo => { const ks = combo.split("+").map(k => KEYS[k] || k);
      await wd("POST", at("/actions"), {actions: [{type: "key", id: "keys", actions: [...ks.map(value => ({type: "keyDown", value})), ...ks.slice().reverse().map(value => ({type: "keyUp", value}))]}]}); };

    const hook = () => `(() => { const k = window.__wkErrs = []; const add = (t, m) => { if (k.length < 200) k.push([t, String(m).slice(0, 500)]); };
      addEventListener("error", e => { if (e.error || e.message) add("pageerror", e.message || e.error); });
      addEventListener("unhandledrejection", e => add("pageerror", e.reason?.message || e.reason));
      const ce = console.error.bind(console); console.error = (...a) => { add("console", a.map(String).join(" ")); ce(...a); };
      ${inits.map(f => `(${f})();`).join("\n")} })();`;
    async function serve(target) {
      const u = new URL(target);
      proxy = http.createServer((q, a) => q.url === "/__bare" ? (a.writeHead(200, {"Content-Type": "text/html"}), a.end(BARE)) : late && late.re.test(q.url) ? sleep(late.ms).then(() => pass(q, a)) : pass(q, a));
      const pass = (q, a) => {
        const h = {...q.headers, host: u.host}; delete h["accept-encoding"];
        if (h.origin) h.origin = u.origin; if (h.referer) h.referer = h.referer.replace(base, u.origin);
        const up = http.request({host: u.hostname, port: u.port, method: q.method, path: q.url, headers: h}, r => {
          emit("response", {url: () => u.origin + q.url, status: () => r.statusCode, request: () => ({method: () => q.method})});
          const nonce = /'nonce-([^']+)'/.exec(r.headers["content-security-policy"] || "");
          if (!/text\/html/.test(r.headers["content-type"] || "") || q.url.split("?")[0] !== "/") { a.writeHead(r.statusCode, r.headers); return r.pipe(a); }
          const parts = []; r.on("data", d => parts.push(d)); r.on("end", () => {
            const page = Buffer.from(Buffer.concat(parts).toString("utf8").replace(/<head[^>]*>/i, m => `${m}<script${nonce ? ` nonce="${nonce[1]}"` : ""}>${hook().replace(/<\/script/gi, "<\\/script")}</script>`));
            const hd = {...r.headers, "content-length": page.length}; delete hd["transfer-encoding"]; a.writeHead(r.statusCode, hd); a.end(page);
          });
        });
        up.on("error", () => { a.statusCode = 502; a.end(); }); a.on("close", () => up.destroy()); q.pipe(up);
      };
      origin = u.origin; base = `http://127.0.0.1:${await listen(proxy)}`;
    }

    // runs a function in the page; the answer keeps undefined apart from null, as Playwright does
    async function run(fn, arg) {
      const r = await wd("POST", at("/execute/async"), {script: `const cb = arguments[1], a = arguments[0]; Promise.resolve().then(() => (${fn})(a)).then(v => cb({v: v === undefined ? null : v, u: v === undefined}), e => cb({e: String(e?.message || e)}));`, args: [arg === undefined ? null : arg]});
      if (r.e !== undefined) throw new Error(r.e);
      return r.u ? undefined : r.v;
    }
    async function drain() {
      const errs = await run("() => (window.__wkErrs || []).splice(0)").catch(() => []);
      for (const [t, m] of errs) emit(t, t === "pageerror" ? {message: m} : {type: () => "error", text: () => m});
    }
    const page = {
      on: (ev, f) => { on[ev].push(f); },
      addInitScript: async f => { inits.push(f.toString()); },
      goto: async url => { const u = new URL(url); if (!proxy) await serve(u.origin); if (u.origin !== origin) throw new Error("one site per context"); await wd("POST", at("/url"), {url: base + url.slice(u.origin.length)}); await drain(); },
      // not WebDriver's Back: it skips every page the app opened without a real click, which a script never makes
      goBack: async () => { await run("() => { history.back(); }"); },
      waitForTimeout: async ms => { await sleep(ms); await drain(); },
      evaluate: async (f, arg) => { try { return await run(f, arg); } finally { await drain(); } },
      $$eval: (sel, f) => run(`s => (${f})([...document.querySelectorAll(s)])`, sel),
      waitForFunction: async (f, arg, {timeout = 30000} = {}) => { const t = Date.now(); while (!(await run(f, arg).catch(() => false))) { if (Date.now() - t > timeout) throw new Error("waitForFunction timed out"); await sleep(100); } },
      locator: sel => ({nth: i => ({click: async ({timeout = 30000} = {}) => {       // a real click: WebDriver refuses one that something covers
        for (const t = Date.now(); ;) {
          try {
            const el = await wd("POST", at("/execute/sync"), {script: "return document.querySelectorAll(arguments[0])[arguments[1]] || null", args: [sel, i]});
            if (!el) throw new Error("no such element");
            return await wd("POST", at(`/element/${el[ELEMENT]}/click`), {});
          } catch (e) { if (Date.now() - t > timeout) throw e; await sleep(150); }
        }
      }})}),
      // a real wheel, as Playwright's: over the last place the mouse was moved to. WebKitWebDriver turns it by the difference from
      // the wheel's last value (60, 60 moves once; 60, -40 moves back 100), so it is given the running total.
      mouse: ((at0, x = 0, y = 0) => ({move: async (a, b) => { at0 = {x: Math.round(a), y: Math.round(b)}; },
        wheel: async (dx, dy) => { x += dx; y += dy; await wd("POST", at("/actions"), {actions: [{type: "wheel", id: "wheel", actions: [{type: "scroll", ...at0, deltaX: x, deltaY: y, duration: 0, origin: "viewport"}]}]}); }}))({x: 0, y: 0}),
      keyboard: {press, type: async t => { for (const c of t) await press(c); }},
      click: async (sel, o) => page.locator(sel).nth(0).click(o),
      reload: async () => { await wd("POST", at("/refresh"), {}); await drain(); },
      setViewportSize: ({width, height}) => sized(width, height),
      delay: async (re, ms) => { late = ms ? {re, ms} : null; },      // answers to these addresses come later: a picture on a slow line
      // Until the window itself shows the page as it stands now, within the part [x, y, w, h]. The engine can be ahead of its window:
      // a wheel turned in between is held and paid with the next one. Gives {ms, off, looks}, or null when the window never got there.
      drawn: async (part, {timeout = 8000, save} = {}) => { const t = Date.now(); let v = {};
        for (let looks = 1; Date.now() - t < timeout; looks++) { const png = await wd("GET", at("/screenshot")), w = await wd("GET", at("/window/rect")), h = await run("() => innerHeight");
          v = await look({png, page: [w.x, w.y + w.height - h], part, save}); if (v.off < 0.01) return {ms: Date.now() - t, looks, off: v.off}; }
        page.lastOff = v.off; return null; },
      screenshot: async ({path: p}) => { fs.writeFileSync(p, Buffer.from(await wd("GET", at("/screenshot")), "base64")); },
    };
    // the window has a toolbar: size it so that the page, not the window, is the size asked for
    const sized = async (width, height) => {
      await wd("POST", at("/window/rect"), {width, height});
      for (let i = 0; i < 20; i++) {
        const [w, h] = await run("() => [innerWidth, innerHeight]");
        if (w === width && h === height) return;
        if (i === 19) throw new Error(`WebKitGTK's page is ${w}x${h}, not ${width}x${height}`);
        const r = await wd("GET", at("/window/rect"));
        await wd("POST", at("/window/rect"), {width: r.width + width - w, height: r.height + height - h}); await sleep(200);
      }
    };
    await sized(viewport.width, viewport.height);
    const ctx = {newPage: async () => page, close: async () => { open.delete(ctx); await wd("DELETE", at("")).catch(() => {}); proxy?.closeAllConnections(); proxy?.close(); }};
    open.add(ctx); return ctx;
  }
  return {newContext, version: () => version.v, close: async () => { for (const c of [...open]) await c.close(); agent.destroy(); process.removeListener("exit", stop); stop(); }};
}

module.exports = {launch};
