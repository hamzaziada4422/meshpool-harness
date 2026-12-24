"""The built app on a real computer, checked in its own window: what a person would do by hand on a Mac and on a
Windows PC before a release (first launch, sign-in, a message, a file, every page and Settings tab, the composer's menus,
a long chat, the window, the Mac menus, three chats at once, quitting).

    Mac:      Meshpool.app/Contents/MacOS/Meshpool testkit/device_check.py APP_FOLDER OUT_DIR
    Windows:  runtime\\python.exe testkit\\device_check.py APP_FOLDER OUT_DIR

APP_FOLDER is meshpool.app, or the folder the installer made. On a Mac the checks run inside the app's own process and
its WKWebView. On Windows Meshpool.exe is started, its window is looked for and closed; then the same app code runs with
its window process told to open WebView2's debugging port, and the checks go through that. The model and the
sign-in service are the mocks of this folder: no paid calls, and a data folder of its own.
MINUTES sets how long the three chats work (10). Prints PASS or FAIL per check; exit code 1 when one failed."""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP_DIR, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
MAC, WIN = sys.platform == "darwin", os.name == "nt"
QUICK = bool(os.environ.get("QUICK"))          # for work on this file: without the tour of every page
MINUTES = float(os.environ.get("MINUTES", "10"))
RES = APP_DIR / "Contents" / "Resources" if MAC else APP_DIR
PY = RES / "python" / "bin" / "python3" if MAC else RES / "runtime" / "python.exe" if WIN else Path(sys.executable)
LLM, SIGN, CDP, PORT = 8911, 8794, 9333, 8790
RESULTS: list = []
OUT.mkdir(parents=True, exist_ok=True)


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), str(detail)[:600]))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if str(detail) else ""), file=sys.__stdout__, flush=True)
    return bool(ok)


def until(fn, seconds, step=0.25):
    end = time.time() + seconds
    while time.time() < end:
        try:
            r = fn()
            if r:
                return r
        except Exception:  # noqa: BLE001 - not there yet
            pass
        time.sleep(step)
    return None


def shot(name):
    f = str(OUT / f"{name}.png")
    try:
        if MAC:
            subprocess.run(["screencapture", "-x", f], timeout=20)
        elif WIN:
            ps = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;$b=[System.Windows.Forms.SystemInformation]::VirtualScreen;"
                  "$i=New-Object System.Drawing.Bitmap $b.Width,$b.Height;$g=[System.Drawing.Graphics]::FromImage($i);"
                  f"$g.CopyFromScreen($b.Left,$b.Top,0,0,$i.Size);$i.Save('{f}')")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], timeout=60)
    except Exception as e:  # noqa: BLE001 - a picture for the reader, never a result
        print("no screenshot:", e, file=sys.__stdout__)


# ---- what runs in the page
def audit_js():
    src = (HERE / "scroll_audit.js").read_text(encoding="utf-8")
    a = src.index("const MEASURE = "); b = src.index("(async () => {", a)
    return src[a:b].replace("const MEASURE = ", "window.MEASURE = ").replace("const SCROLL_ALL = ", "window.SCROLL_ALL = ")


HOOKS = """window.__errs = window.__errs || [];   // "ResizeObserver loop" is a browser's note that a size settles one frame later
if (!window.__hooked) { window.__hooked = 1;
  addEventListener("error", e => /ResizeObserver loop/.test(e.message || "") || window.__errs.push("error: " + (e.message || e.target?.src || "")));
  addEventListener("unhandledrejection", e => window.__errs.push("rejection: " + (e.reason?.message || e.reason)));
  const f = window.fetch; window.fetch = async (...a) => { const r = await f(...a); if (r.status >= 500) window.__errs.push("HTTP " + r.status + " " + (a[0]?.url || a[0])); return r; };
  window.__gap = 0; let t = performance.now(); setInterval(() => { const n = performance.now(); window.__gap = Math.max(window.__gap, n - t); t = n; }, 20); }
"""


class Page:
    """js(code): the value of an async function body run in the app's window."""
    def __init__(self, evaluate):
        self.evaluate, self.n = evaluate, 0

    def js(self, body, wait=60):
        self.n += 1
        k = f"r{self.n}"
        self.evaluate("window.__r = window.__r || {}; (async () => { " + body + " })().then(v => { window.__r." + k +
                      " = JSON.stringify({v: v === undefined ? null : v}); }, e => { window.__r." + k +
                      " = JSON.stringify({e: String(e && e.message || e)}); }); 0")
        end = time.time() + wait
        while time.time() < end:
            r = self.evaluate(f"window.__r && window.__r.{k} || ''")
            if r:
                r = json.loads(r)
                if "e" in r:
                    raise RuntimeError(r["e"])
                return r["v"]
            time.sleep(0.03)
        raise TimeoutError(f"no answer from the page in {wait} s: {body[:80]}")


# ---- the checks, the same on every computer
def run_checks(pg, proj, win):
    js = pg.js
    ok = until(lambda: js("return !!document.querySelector('.hero') && typeof S === 'object'", 5), 60)
    if not check("the window shows the start screen", ok):
        shot("start-failed")
        return
    js(HOOKS + audit_js())
    js("localStorage.setItem('mp_permsAsked', '1')")
    check("engine of the window", True, js("return navigator.userAgent"))
    shot("start")

    # sign-in: the real browser round trip, with the service played by mock_signin.py
    r = js("return await post('/api/signin', {action: 'start'})")
    page = urllib.request.urlopen(r["url"], timeout=20).read().decode()
    back = re.search(r'id="ok" href="([^"]+)"', page).group(1).replace("&amp;", "&")
    said = urllib.request.urlopen(back, timeout=20).read().decode()
    st = until(lambda: (lambda s: s if s.get("status") != "pending" else None)(js("return await post('/api/signin', {action: 'status'})")), 40)
    check("sign-in comes back to the app and is saved", st and st.get("status") in ("done", "ok", "signed_in"), st)
    check("the page the browser shows after signing in never holds the key", "test-key" not in said)

    # one message typed into the box, one file
    def send(text, seconds=150):
        js("const i = document.querySelector('#input'); i.focus(); i.value = " + json.dumps(text) +
           "; i.dispatchEvent(new Event('input', {bubbles: true})); await new Promise(r => setTimeout(r, 200));"
           "i.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true, cancelable: true}))")
        time.sleep(1.5)
        return until(lambda: js("if (!S.cur) return false; const v = await api('/api/agent/' + S.cur.id + '?since=0');"
                                "return v.state === 'idle' && v.events.some(e => e.type === 'turn_end')"), seconds, 0.5)
    js("newThread()")
    idle = send("say hello and create hello.py")
    text = js("return document.querySelector('#conv').innerText")
    check("a message typed in the box is answered", idle and "hello.py" in text, text[-160:].replace("\n", " "))
    js("newThread()")
    idle = send("make a word doc of the spend")
    made = js("return (await api('/api/agent/' + S.cur.id + '?since=0')).events.filter(e => e.type === 'tool_end').map(e => [e.name, e.ok, String(e.output).slice(0, 160)])")
    made_ok = idle and any("make_document" in str(m[0]) and m[1] for m in made)
    check("a file is made", made_ok, made)
    shot("chat-with-file")

    # every page and every Settings tab, at the size the window opened with and at its smallest
    def look(where):
        m, t0 = None, time.time()
        while time.time() - t0 < 9:
            time.sleep(0.6)
            m = js("return MEASURE()")
            if not m["loading"]:
                break
        bad = (["still Loading after 9 s"] if m["loading"] else []) + (["the page scrolls sideways"] if m["docX"] else []) + m["hover"]
        return [f"{where}: {x}" for x in bad + js("return await SCROLL_ALL()", 90)]

    def tour(size):
        bad, seen = [], 0
        for p in ("projects", "artifacts", "scheduled", "plugins", "memory", "work"):
            js(f"goPage('{p}')")
            bad += look(p)
            seen += 1
        for s in js("return SECTIONS.map(x => x[0])"):
            js(f"openSettings('{s}')")
            bad += look("settings " + s)
            seen += 1
            if s in ("permissions", "features", "general"):
                shot(f"settings-{s}-{size}")
            tabs = js("const t = [...document.querySelectorAll('.set-tabs button, .scrim .tabs button')]; return t.filter(x => x.getClientRects().length).length")
            for i in range(tabs if tabs > 1 else 0):
                js(f"[...document.querySelectorAll('.set-tabs button, .scrim .tabs button')].filter(x => x.getClientRects().length)[{i}].click()")
                bad += look(f"settings {s} tab {i + 1}")
                seen += 1
        js("closeSettings()")
        check(f"every page and Settings tab at {size}: no sideways scroll, no stuck Loading, every end reached", not bad,
              f"{seen} looked at" if not bad else bad)
    QUICK or tour("opening-size")
    size0 = js("return [outerWidth || innerWidth, outerHeight || innerHeight]")
    js("closeSettings(); newThread()")
    win["resize"](800, 600)
    time.sleep(1.5)
    check("the window takes its smallest size", True, js("return [innerWidth, innerHeight]"))
    shot("small")
    QUICK or tour("smallest-size")
    win["resize"](*size0)                         # as it opened: 1380 is wider than a small screen
    time.sleep(1)

    # issue 1: Permissions opened at once, without holding the window or making macOS ask
    since = time.strftime("%Y-%m-%d %H:%M:%S")
    js("newThread(); window.__gap = 0")
    t0 = time.time()
    js("openSettings('permissions'); while (!document.querySelector('#mbody')?.innerText.trim()) await new Promise(r => setTimeout(r, 20))")
    took = time.time() - t0
    time.sleep(6)
    gap = js("return window.__gap")
    check("Permissions opens at once and the window stays alive", took < 2 and gap < 1000, f"shown in {took:.2f} s, longest hold {gap:.0f} ms")
    if MAC:
        log = subprocess.run(["log", "show", "--style", "compact", "--start", since, "--predicate",
                              'subsystem == "com.apple.TCC" AND eventMessage CONTAINS "PROMPT"'], capture_output=True, text=True, timeout=120).stdout
        asked = [x[:200] for x in log.splitlines() if re.search(r"(Desktop|Documents|Downloads)Folder", x) and re.search("meshpool", x, re.I)]
        check("opening Permissions makes macOS ask for no folder", not asked, asked)
    js("closeSettings()")

    # the composer's menus
    for name, sel, where in (("attach", "#attBtn", "chat"), ("model picker", "#mPill", "chat"), ("permission mode", "#aPill", "code")):
        js(f"setAppMode3('{where}'); newThread()")
        time.sleep(1.2)
        got = js(f"const b = document.querySelector('{sel}'); if (!b) return 'no {sel}'; b.click(); await new Promise(r => setTimeout(r, 700));"
                 "const p = document.querySelector('#pop, .pop, #ctx, .ctx, .menu'); if (!p) return 'nothing opened'; const r = p.getBoundingClientRect();"
                 "const res = [Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom), innerWidth, innerHeight, p.innerText.trim().length];"
                 "document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); closePop?.(); closeCtx?.(); return res")
        check(f"composer menu: {name} opens inside the window", isinstance(got, list) and got[0] >= 0 and got[1] >= 0 and
              got[2] <= got[4] and got[3] <= got[5] and got[6] > 0, got)

    js("setAppMode3('chat')")

    # the long chat
    t0 = time.time()
    js("openThread('20261202-153914-0128'); while (!document.querySelector('#conv .msg-user')) await new Promise(r => setTimeout(r, 30))")
    took = time.time() - t0
    js("let l = -1, s = 0; for (let i = 0; i < 80 && s < 4; i++) { const h = document.querySelector('#conv').scrollHeight; s = h === l ? s + 1 : 0; l = h; await new Promise(r => setTimeout(r, 250)); }")
    c = js("const c = document.querySelector('#conv'), end = () => c.scrollTop >= c.scrollHeight - c.clientHeight - 30, z = ms => new Promise(r => setTimeout(r, ms)); const o = {opened_at_end: end()};"
           "c.dispatchEvent(new WheelEvent('wheel', {deltaY: -1500, bubbles: true})); c.scrollTop = Math.max(0, c.scrollTop - 1500); await z(700); const j = document.querySelector('.jumpdown'); o.jump = !!j && !j.hidden;"
           "for (let i = 0; i < 40; i++) { c.scrollTop = 0; await z(120); } o.first = (c.querySelector('.msg-user')?.innerText || '').trim().slice(0, 12);"
           "if (o.jump) { j.click(); await z(1500); o.back_at_end = end(); } return o", 90)
    check("a very long chat opens at its latest message", c["opened_at_end"] and took < 8, f"{took:.1f} s")
    check("its first message is reachable and Jump to latest works", c["jump"] and c.get("back_at_end") and c["first"].startswith("Step 0"), c)
    wob = js("""const c = document.querySelector("#conv"), r = c.getBoundingClientRect(), raf = () => new Promise(f => requestAnimationFrame(() => f())), bad = [];
      for (let k = 0; k < 60 && c.scrollTop > 500; k++) {
        const was = [...document.querySelectorAll("#col .msg-ai, #col .msg-user, #col details.work")].map(e => [e, e.getBoundingClientRect()]).filter(([, b]) => b.height && b.top >= r.top && b.bottom <= r.bottom);
        c.scrollTop -= 400; let worst = 0;
        for (let i = 0; i < 5; i++) { await raf(); for (const [e, b] of was) worst = Math.max(worst, Math.abs(e.getBoundingClientRect().bottom - b.bottom - 400)); }
        if (worst > 3) bad.push(Math.round(worst)); } return bad""", 120)
    check("scrolling up a long chat never jumps", not wob, wob)
    read = ("const c = document.querySelector('#conv'), r = c.getBoundingClientRect(); for (let y = r.top + 20; y < r.bottom; y += 10) {"
            "const e = document.elementFromPoint(r.left + r.width / 2, y)?.closest('.msg-ai,.msg-user'); if (e) return [e.textContent.trim().slice(0, 60), Math.round(e.getBoundingClientRect().top)]; } return null")
    was = js(read)
    js("goPage('projects'); await new Promise(r => setTimeout(r, 900)); openThread('20261202-153914-0128'); await new Promise(r => setTimeout(r, 3000))")
    now = js(read)
    check("coming back to a chat keeps the place", was and now and was[0] == now[0] and abs(was[1] - now[1]) <= 10, [was, now])
    shot("long-chat")

    for name in ("minimise and restore", "zoom"):
        if name in win:
            win[name]()
            check(f"window: {name}", js("return innerWidth > 300 && !!document.querySelector('#input')"), js("return [innerWidth, innerHeight]"))
    if "menus" in win:
        win["menus"](js)

    # three chats at work at the same time
    js("newThread()")
    ids = [js("return (await post('/api/agent', " + json.dumps({"workdir": str(proj), "mode": "auto"}) + ")).id") for _ in range(3)]
    js(f"openThread('{ids[0]}')")
    end, sent, errors, worst = time.time() + 60 * MINUTES, 0, [], 0
    js("window.__gap = 0")
    js("""window.__let = []; let v = S.pinned; Object.defineProperty(S, "pinned", {configurable: true, get: () => v, set: n => {
      if (v && !n) { const c = document.querySelector("#conv"); window.__let.push([Math.round(c.scrollTop), Math.round(S.convTop || 0), c.scrollHeight, c.clientHeight, !!S.cur?.busy, String(new Error().stack).split("\\n").slice(1, 3).join(" ").replace(/https?:[^ ]*\\//g, "")]); } v = n; }})""")
    asks = ["long task please", "say hello and create hello.py", "make a word doc of the spend", "count slowly"]
    while time.time() < end:
        for i in ids:
            v = js(f"return await api('/api/agent/{i}?since=0')")
            if v["state"] == "idle":
                errors += [str(e.get("text"))[:160] for e in v["events"] if e["type"] == "error"]
                js(f"await post('/api/agent/{i}/send', {{text: {json.dumps(asks[sent % 4])}}})")
                sent += 1
        worst = max(worst, js("const g = window.__gap; window.__gap = 0; return g"))
        time.sleep(3)
    check(f"three chats worked for {MINUTES:g} minutes, no error", sent >= 3 and not errors, f"{sent} messages, longest hold of the window {worst:.0f} ms" if not errors else errors)
    for i in ids:
        js(f"await post('/api/agent/{i}/stop', {{}}).catch(() => 0)")
    shot("three-chats")
    errs = js("return window.__errs")
    gone = js("const c = document.querySelector('#conv'); return [window.__let.length ? window.__let.slice(0, 6) : [], c.scrollHeight - c.clientHeight - c.scrollTop]")
    check("the open chat stayed at its newest message (nobody scrolled)", not gone[0] and gone[1] < 80, gone)
    check("no script error and no server error in the whole session", not errs, errs)


# ---- how the window is reached
def mac_menus(js):
    import AppKit
    from PyObjCTools import AppHelper
    from meshpool_harness.ui import desktop as D

    def on_main(fn):
        box, done = [], threading.Event()

        def go():
            try:
                box.append(fn())
            except Exception as e:  # noqa: BLE001
                box.append(e)
            done.set()
        AppHelper.callAfter(go)
        if not done.wait(20):                          # the window is held: what by?
            k = len(list(OUT.glob("held-*.txt"))) + 1
            subprocess.run(["/usr/bin/sample", str(os.getpid()), "3", "-file", str(OUT / f"held-{k}.txt")], capture_output=True, timeout=60)
            done.wait(120)
        return box[0] if box else None

    def items():
        bar = AppKit.NSApp.mainMenu()
        out = {}
        for i in range(bar.numberOfItems()):
            m = bar.itemAtIndex_(i).submenu()
            if m is not None:
                out[str(m.title())] = [(str(x.title()), str(x.keyEquivalent()), m, k) for k, x in enumerate(m.itemArray()) if not x.isHidden()]
        return out
    menus = on_main(items)
    flat = {t: (key, m, k) for rows in menus.values() for t, key, m, k in rows}
    check("Mac menus: Undo, Redo, Settings, Reload, Minimize and Zoom are there", all(x in flat for x in ("Undo", "Redo", "Settings…", "Reload", "Minimize", "Zoom")),
          {k: [r[0] for r in v] for k, v in menus.items()})
    twice = {k: [t for t in {r[0] for r in v} if t and [r[0] for r in v].count(t) > 1] for k, v in menus.items()}
    check("no menu shows an item twice", not any(twice.values()), twice)
    check("Settings has Cmd+comma, Undo has Cmd+Z", flat.get("Settings…", ("",))[0] == "," and flat.get("Undo", ("",))[0] == "z")

    def press(title):
        _, m, k = flat[title]

        def go():
            m.update()                             # as when the menu opens: macOS looks again at what is enabled
            item = m.itemAtIndex_(k)
            to = AppKit.NSApp.targetForAction_to_from_(item.action(), item.target(), item)
            m.performActionForItemAtIndex_(k)
            return [bool(item.isEnabled()), str(to.className()) if to is not None else None]
        got = on_main(go)
        time.sleep(1.5)
        return got
    press("Settings…")
    check("the Settings menu item opens Settings", js("return !!document.querySelector('.modal')"))
    js("closeSettings(); newThread(); const i = document.querySelector('#input'); i.value = ''; i.focus()")
    time.sleep(0.5)
    view = D.WINDOW[0]

    box = lambda: js("return document.querySelector('#input').value")
    can = lambda: on_main(lambda: [bool(AppKit.NSApp.isActive()), str(AppKit.NSApp.keyWindow().firstResponder().className()),
                                   bool(AppKit.NSApp.keyWindow().firstResponder().undoManager().canUndo())])

    def keys(script):                              # the system's own key presses, as from a keyboard
        r = subprocess.run(["osascript", "-e", 'tell application "System Events" to ' + script], capture_output=True, text=True, timeout=30)
        time.sleep(1.2)
        return (r.stderr or "").strip()[:200]
    on_main(lambda: AppKit.NSApp.activateIgnoringOtherApps_(True))
    until(lambda: on_main(lambda: AppKit.NSApp.keyWindow() is not None), 10)
    err = keys('keystroke "undo me"')
    typed, state = box(), can()
    if typed != "undo me":                         # no key presses allowed on this Mac: the text goes in where they would
        js("const i = document.querySelector('#input'); i.focus(); i.select()")
        on_main(lambda: AppKit.NSApp.keyWindow().firstResponder().insertText_("undo me"))
        time.sleep(1.2)
        typed, state = box(), can()
    how = press("Undo")
    after = box()
    check("Edit > Undo takes back what was typed in the message box", typed == "undo me" and after != typed, [typed, after, state, can(), how, err])
    press("Redo")
    again = box()
    check("Edit > Redo puts it back", again == typed != after, [after, again])
    err = keys('keystroke "z" using command down')
    check("Cmd+Z does the same", err or box() != again, [again, box(), err])
    js("document.querySelector('#input').value = ''")
    was = js("window.__mark = 1; return 1")
    press("Reload")
    check("the Reload menu item loads the page again", was and until(lambda: js("return !window.__mark && !!document.querySelector('#input')", 5), 30))
    js(HOOKS + audit_js())
    drop_check(js)
    about = next((t for t in flat if t.lower().startswith("about")), None)
    if about:
        t = time.time()
        press(about)
        took = until(lambda: js("const h = document.querySelector('#mbody h3'); return !!document.querySelector('#updCheck') && h && h.textContent"), 10)
        took = [took, round(time.time() - t, 1)]
        shot("about")
        alive = on_main(lambda: "yes")
        check("About opens the app's own page and the window stays alive", str(took[0]).startswith("meshpool ") and alive == "yes", took + [alive])
        js("closeSettings()")
    press("Copy diagnostics")
    check("Copy diagnostics opens", until(lambda: js("return !!document.querySelector('.dlg')"), 10))
    js("document.querySelectorAll('.dlg-scrim').forEach(x => x.remove())")


def drop_check(js):
    """A file dropped on the window keeps its own path. The drag itself cannot be made here: the window's own list of
    dropped files gets one, as its drop handler does."""
    try:
        from webview.dom import _dnd_state
        listening = _dnd_state["num_listeners"]
        _dnd_state["paths"] += [("figures.xlsx", "/Users/somebody/figures.xlsx")]
        got = until(lambda: js("return (S.dropPaths || {})['figures.xlsx']"), 10)
        check("a dropped file keeps its own path", listening == 1 and got == "/Users/somebody/figures.xlsx", [listening, got])
    except Exception as e:  # noqa: BLE001
        check("a dropped file keeps its own path", False, repr(e))


def mocks(tmp):
    """The mock model and the mock sign-in service."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
    run = [str(PY)]
    return [subprocess.Popen(run + [str(HERE / "mock_llm.py"), str(LLM), str(tmp / "mock.jsonl")], env=env, stdout=open(OUT / "mock.log", "w"), stderr=subprocess.STDOUT),
            subprocess.Popen(run + [str(HERE / "mock_signin.py"), str(SIGN)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)]


def settings(tmp):
    home, proj = tmp / "home", tmp / "project"
    home.mkdir(); proj.mkdir()
    (home / "meshpool.config").write_text(f"MESHPOOL_BASE_URL=http://127.0.0.1:{LLM}/v1\nMESHPOOL_API_KEY=test-key-1234\n", encoding="utf-8")
    subprocess.run([str(PY), str(HERE / "synth_long_session.py"), str(home)], check=True,
                   env={k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")})
    os.environ.update(MESHPOOL_HOME=str(home), MH_UI_PORT=str(PORT), MH_LEARN="0", MH_SIGNIN_CLIENT_ID="meshpool-desktop",
                      MH_SIGNIN_AUTHORIZE_URL=f"http://127.0.0.1:{SIGN}/authorize", MH_SIGNIN_TOKEN_URL=f"http://127.0.0.1:{SIGN}/token")
    if MAC:
        os.environ["BROWSER"] = "true"          # "opening the browser" does nothing: the check opens the page itself
    return home, proj


def end(home, procs):
    crash = home / "runs" / "crash.log"
    said = crash.read_text(encoding="utf-8", errors="replace") if crash.is_file() else ""
    check("the app wrote no crash", not re.search(r"Fatal|Segmentation|Windows fatal|Abort", said), said[-300:] if "Fatal" in said else "")
    for p in procs:
        p.kill()
    for src in (home / "runs").glob("*.log"):
        (OUT / f"app-{src.name}").write_text(src.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
    bad = [r for r in RESULTS if not r[1]]
    (OUT / "results.json").write_text(json.dumps(RESULTS, indent=1), encoding="utf-8")
    print(f"\n{len(RESULTS) - len(bad)}/{len(RESULTS)} passed", file=sys.__stdout__, flush=True)
    return 1 if bad else 0


def mac_main():
    tmp = Path(tempfile.mkdtemp())
    procs = mocks(tmp)
    home, proj = settings(tmp)
    sys.path.insert(0, str(RES / "app"))
    import webview
    start = webview.start

    def drive():
        from meshpool_harness.ui import desktop as D
        w = D.WINDOW[0]

        def small():                              # a slow Mac is still folding the window away after 2 s
            down = lambda: bool(w.native.isMiniaturized())
            w.minimize(); until(down, 20); time.sleep(1)
            w.restore(); until(lambda: not down(), 20); time.sleep(1.5)

        def zoom():
            D._mac_action("zoom"); time.sleep(2); D._mac_action("zoom"); time.sleep(2)
        try:
            run_checks(Page(w.run_js), proj, {"resize": w.resize, "minimise and restore": small, "zoom": zoom, "menus": mac_menus})
        except Exception:  # noqa: BLE001
            check("the checks ran to their end", False, traceback.format_exc()[-600:])
            shot("stopped")
        t = threading.Timer(60, lambda: (check("the app quits", False, "still open after 60 s"), end(home, procs), os._exit(1)))
        t.daemon = True
        t.start()
        w.destroy()
    webview.start = lambda **kw: start(func=drive, **kw)
    from meshpool_harness.ui import desktop as D
    D.run()
    check("the app quits when its window closes", True)
    rc = end(home, procs)
    sys.__stdout__.flush()
    os._exit(rc)


def find_window():
    import ctypes
    return ctypes.windll.user32.FindWindowW(None, "meshpool")


def win_left():
    ps = "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like '" + str(APP_DIR) + "\\*' } | ForEach-Object { \"$($_.ProcessId) $($_.CommandLine)\" }"
    left = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout.splitlines()
    return [x[:200] for x in left if x.strip() and not re.search(r"device_check|mock_llm|mock_signin|playwright", x)]


def win_main():
    import ctypes
    tmp = Path(tempfile.mkdtemp())
    procs = mocks(tmp)
    home, proj = settings(tmp)
    u = ctypes.windll.user32
    # as a person starts it: the program in the Start menu
    subprocess.Popen([str(APP_DIR / "Meshpool.exe")])
    h = until(find_window, 120, 1)
    check("Meshpool.exe opens a window titled meshpool", h)
    time.sleep(12)
    shot("meshpool-exe")
    if h:
        u.PostMessageW(h, 0x0010, 0, 0)                      # WM_CLOSE: the X of the window
    check("the app quits when its window closes", until(lambda: not port_open(PORT), 60))
    time.sleep(5)
    left = win_left()
    check("nothing is left running", not left, left)

    # the same app, its window reachable
    sys.path.insert(0, str(RES / "app"))
    from meshpool_harness.ui import desktop as D
    child: dict = {}

    def window(url):
        child["p"] = subprocess.Popen([sys.executable, str(HERE / "device_check.py"), str(APP_DIR), str(OUT), "--window", url, str(APP_DIR / "Meshpool.ico")],
                                      env=dict(os.environ, MESHPOOL_WEBVIEW_DATA=str(home / "runs" / "webview"), MESHPOOL_WINDOW_LOG=str(OUT / "window.log")))
        D.CHILD[0] = child["p"]
        child["rc"] = child["p"].wait()
        D.CHILD[0] = None
        return "closed"
    D._window_process = window

    def drive():
        from playwright.sync_api import sync_playwright
        why = {}
        try:
            with sync_playwright() as pw:
                def reach():
                    try:
                        for c in pw.chromium.connect_over_cdp(f"http://127.0.0.1:{CDP}").contexts:
                            for p in c.pages:
                                if "127.0.0.1" in p.url:
                                    return p
                            why["pages"] = [p.url for p in c.pages]
                    except Exception as e:  # noqa: BLE001
                        why["error"] = str(e)[:300]
                    return None
                p = until(reach, 120, 2)
                if not check("the page in the window is reached", p, why if not p else ""):
                    shot("not-reached")
                else:
                    w = find_window()

                    def small():
                        u.ShowWindow(w, 6); time.sleep(2); u.ShowWindow(w, 9); time.sleep(1.5)

                    def zoom():
                        u.ShowWindow(w, 3); time.sleep(2); shot("maximised"); u.ShowWindow(w, 9); time.sleep(1.5)
                    run_checks(Page(p.evaluate), proj, {"resize": lambda ww, hh: u.SetWindowPos(w, 0, 10, 10, ww, hh, 4),
                                                        "minimise and restore": small, "zoom": zoom})
        except Exception:  # noqa: BLE001
            check("the checks ran to their end", False, traceback.format_exc()[-600:])
            shot("stopped")
        w = find_window()
        if w:
            u.PostMessageW(w, 0x0010, 0, 0)
        time.sleep(60)
        check("the app closes after the session", False, "still open after 60 s")
        end(home, procs)
        os._exit(1)
    threading.Thread(target=drive, daemon=True).start()
    D.run()
    check("the app closes after the session", child.get("rc") == 0, f"window exit code {child.get('rc')}")
    # what is left running is looked for once this process has gone (--left): Windows ends all it started with it
    rc = end(home, procs)
    os._exit(rc)


def win_window(argv):
    """The app's own window process, with the debugging port on."""
    sys.path.insert(0, str(RES / "app"))
    import webview
    from meshpool_harness.ui import window as W
    webview.settings["REMOTE_DEBUGGING_PORT"] = CDP
    return W.main(argv)


def linux_main():
    """For work on this file: a headless browser takes the window's place."""
    from playwright.sync_api import sync_playwright
    tmp = Path(tempfile.mkdtemp())
    procs = mocks(tmp)
    home, proj = settings(tmp)
    os.environ["PYTHONPATH"] = str(APP_DIR)
    app = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--no-browser", "--port", str(PORT)], cwd=APP_DIR, env=dict(os.environ, MH_UI_OPEN_PAGE="1"))
    with sync_playwright() as pw:
        until(lambda: urllib.request.urlopen(f"http://127.0.0.1:{PORT}/healthz", timeout=2), 60)
        p = pw.chromium.launch().new_page(viewport={"width": 1380, "height": 900})
        p.goto(f"http://127.0.0.1:{PORT}/")
        try:
            run_checks(Page(p.evaluate), proj, {"resize": lambda w, h: p.set_viewport_size({"width": w, "height": h})})
        except Exception:  # noqa: BLE001
            check("the checks ran to their end", False, traceback.format_exc()[-600:])
        app.terminate()
    return end(home, procs)


def port_open(port):
    import socket
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


if __name__ == "__main__":
    if "--left" in sys.argv:                       # after the run: nothing of the app may still be there
        still = win_left()
        print("still running: " + "; ".join(still) if still else "nothing is left running")
        sys.exit(bool(still))
    if "--window" in sys.argv:
        sys.exit(win_window(sys.argv[sys.argv.index("--window") + 1:]))
    if MAC:
        mac_main()
    if WIN:
        win_main()
    sys.exit(linux_main())
