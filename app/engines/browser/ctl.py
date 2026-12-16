"""Browser control for text-only models: a persistent Chromium (Playwright) behind a tiny local HTTP daemon.

The page is shown as a numbered list of what you can act on, e.g. `[3] button "Sign in"`, plus visible text,
so any model can drive it without screenshots (and with few tokens).

  python -m engines.browser.ctl start [dir]      # start the browser daemon (headless unless MH_HEADLESS=0);
                                                 # screenshots may only be saved under dir (default: cwd)
  python -m engines.browser.ctl goto <url>       # http(s) only
  python -m engines.browser.ctl snapshot         # numbered elements + page text (short)
  python -m engines.browser.ctl click <n>
  python -m engines.browser.ctl type <n> <text>  # replaces the field's value
  python -m engines.browser.ctl press <key>      # e.g. Enter, Tab
  python -m engines.browser.ctl hover <n>        # menus that open on hover
  python -m engines.browser.ctl click_text <text>  # click the visible element showing exactly this text
  python -m engines.browser.ctl select <n> <option text>
  python -m engines.browser.ctl back | screenshot <file.png> | stop

The file can also be run directly (python path/to/ctl.py ...), without PYTHONPATH.
The daemon listens on 127.0.0.1, on a free port (MH_BROWSER_PORT pins one), and answers only requests that carry
its random token. Port and token are in a state file only this user can read (state_path()).
"""
from __future__ import annotations

import hmac
import json
import os
import secrets
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


if __package__ in (None, ""):                     # run as a file: make the app's packages importable
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    # Importing meshpool_harness puts a Windows process in a "kill on close" job (winjob.adopt_app). This command is
    # short lived and starts the browser daemon: with its own job, the daemon died the moment `start` returned. Without
    # one both stay in the job of the app that ran them, so the browser still ends with the app and not before.
    os.environ.setdefault("MH_NO_JOB", "1")

MARK = "data-mh-ref"
TOKEN_HEADER = "X-MH-Token"


def state_path(port: int | str | None = None) -> Path:
    """The running daemon's port and token: one file per MH_BROWSER_PORT (or one for the default
    free port), in this user's private Meshpool folder."""
    from meshpool_harness.config import user_home_default
    port = port if port is not None else os.environ.get("MH_BROWSER_PORT")
    base = Path(os.environ["MESHPOOL_HOME"]).expanduser() if os.environ.get("MESHPOOL_HOME") else user_home_default()
    return base / "browser" / (f"ctl-{int(port)}.json" if port else "ctl.json")


def _write_state(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    from meshpool_harness.config import replace_file
    replace_file(tmp, path)


def _read_state(port=None) -> dict:
    return json.loads(state_path(port).read_text())


def _inside(path: str, folder: str) -> bool:
    p, d = os.path.realpath(path), os.path.realpath(folder)
    try:
        return os.path.commonpath([p, d]) == d
    except ValueError:                            # different drives on Windows
        return False


SNAP_JS = """(arg) => {
  // arg: the mark attribute, or [mark, the last number used, mode]: "page" (the top document), "frame" (an iframe's
  // document: its elements only, numbered on from the page's) or "clear" (an iframe not shown: drop its old numbers)
  const [mark, start, mode] = Array.isArray(arg) ? arg : [arg, 0, 'page'];
  const sel = 'a,button,input,select,textarea,[role=button],[role=link],[role=checkbox],[role=tab],[role=menuitem],[onclick],summary';
  const out = []; let n = start;
  document.querySelectorAll('[' + mark + ']').forEach(e => e.removeAttribute(mark));
  if (mode === 'clear') return {elements: [], count: n};
  const cand = new Set(document.querySelectorAll(sel));
  // elements made clickable by script (no tag/role hint) usually show a pointer cursor: include the innermost ones
  for (const e of document.querySelectorAll('body *')) {
    if (cand.has(e) || e.children.length > 3) continue;
    const c = getComputedStyle(e).cursor;
    if (c === 'pointer' && !(e.parentElement && getComputedStyle(e.parentElement).cursor === 'pointer')) cand.add(e);
    else if (/(^|[-_ ])(btn|button|icon|star|trash|reply|forward|more|share|like|retweet|close|delete|option|menu-item|tab)([-_ ]|$)/i.test(e.className || '')) cand.add(e);
  }
  for (const e of cand) {
    const r = e.getBoundingClientRect(), st = getComputedStyle(e);
    if (r.width === 0 || r.height === 0 || st.visibility === 'hidden' || st.display === 'none') continue;
    n += 1; e.setAttribute(mark, String(n));
    const tag = e.tagName.toLowerCase(), type = e.getAttribute('type') || '';
    let role = e.getAttribute('role') || (tag === 'a' ? 'link' : tag === 'select' ? 'select' : tag === 'textarea' ? 'textbox'
                 : tag === 'input' ? (['checkbox','radio','submit','button'].includes(type) ? type : 'textbox') : tag);
    if (window.__mhTyped && !e.getAttribute('role')) {   // typed roles: a textarea and an <input type=email> are not the same widget
      if (tag === 'textarea') role = 'textarea';
      else if (role === 'textbox' && type && type !== 'text') role = 'textbox[' + type + ']';
      const fmt = {date: 'YYYY-MM-DD', 'datetime-local': 'YYYY-MM-DDThh:mm', month: 'YYYY-MM', time: 'hh:mm'}[type];
      if (fmt && tag === 'input') role += ' (format ' + fmt + ')';
    }
    let fieldName = '';
    if (tag === 'input' || tag === 'textarea' || tag === 'select') {   // form fields: the label a person reads
      fieldName = (e.labels && e.labels.length ? e.labels[0].innerText : '') || e.getAttribute('aria-label') || e.getAttribute('placeholder') || '';
      if (!fieldName && e.previousElementSibling) fieldName = e.previousElementSibling.innerText || '';
      if (!fieldName && e.parentElement && e.parentElement.children.length <= 3) {   // parent text minus its buttons/links
        let t = e.parentElement.innerText || '';
        for (const b of e.parentElement.querySelectorAll('button,a,[role=button],input[type=submit],input[type=button]')) {
          const bt = (b.innerText || b.value || '').trim(); if (bt) t = t.replace(bt, '');
        }
        fieldName = t;
      }
      fieldName = fieldName.trim().replace(/\\s+/g, ' ').slice(0, 80);
      if (['submit','button'].includes(type)) fieldName = e.value || fieldName;
    }
    let name = fieldName || (e.getAttribute('aria-label') || e.innerText || e.value || e.getAttribute('placeholder') || e.getAttribute('name') || e.getAttribute('title') || e.getAttribute('alt') || '').trim().replace(/\\s+/g, ' ').slice(0, 80);
    if (!name && (tag === 'input' || tag === 'textarea' || tag === 'select')) name = e.getAttribute('name') || e.id || '';
    if (!name && !(tag === 'input' || tag === 'textarea' || tag === 'select')) {   // icons: what they are and which row
      const cls = (typeof e.className === 'string' ? e.className : '').trim().split(/\\s+/).slice(0, 2).join(' ');
      let row = e.parentElement, k = 0;
      while (row && k < 4 && (row.innerText || '').trim().length < 3) { row = row.parentElement; k++; }
      const ctx = row ? (row.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 50) : '';
      name = (cls ? cls + ' icon' : 'icon') + (ctx ? ' in "' + ctx + '"' : '');
    }
    let extra = '';
    if (tag === 'input' && !['checkbox','radio','submit','button'].includes(type) && e.value) extra = ' value="' + e.value.slice(0, 40) + '"';
    if (type === 'checkbox' || type === 'radio') extra = e.checked ? ' (checked)' : ' (unchecked)';
    if (window.__mhStates) {   // what a person sees: a red outline, a greyed-out button, a field only a picker fills
      const cls = typeof e.className === 'string' ? e.className : '';
      if (e.getAttribute('aria-invalid') === 'true' || /(^|[-_ ])(error|invalid|has-error|is-invalid)([-_ ]|$)/i.test(cls)
          || (e.validity && !e.validity.valid && e.value)) extra += ' (invalid)';
      if (e.disabled || e.getAttribute('aria-disabled') === 'true') extra += ' (disabled)';
      if ((tag === 'input' || tag === 'textarea') && e.readOnly) extra += ' (read-only)';
    }
    out.push('[' + n + '] ' + role + ' "' + name + '"' + extra);
  }
  const shown = out.slice(0, 150);
  if (mode === 'frame') return {elements: shown, count: n};
  const text = (document.body ? document.body.innerText : '').replace(/\\n{3,}/g, '\\n\\n').slice(0, 3000);
  return {title: document.title, url: location.href, elements: shown, text, count: n};
}"""


def _frames(page) -> list:
    """The page's own document first, then every iframe in it."""
    main = page.main_frame
    return [main] + [f for f in page.frames if f is not main]


def _snapshot(page) -> dict:
    """SNAP_JS on the page, then on each iframe shown on it, numbering on from the page's: a button or field inside a
    frame is listed and used by its number like any other."""
    snap = page.evaluate(SNAP_JS, [MARK, 0, "page"])
    n, unread = snap.pop("count"), []
    for fr in _frames(page)[1:]:
        try:
            el = fr.frame_element()
            shown = el.is_visible()
            name = (el.get_attribute("title") or el.get_attribute("name") or fr.url or "frame")[:60]
        except Exception:
            continue                              # the frame went away while we looked
        try:
            sub = fr.evaluate(SNAP_JS, [MARK, n, "frame" if shown else "clear"])
        except Exception:
            if shown:
                unread.append(name)
            continue
        n = sub["count"]
        snap["elements"] += [f'{e} (in frame "{name}")' for e in sub["elements"]]
    snap["elements"] = snap["elements"][:150]
    if unread:
        snap["elements"].append(f"(note: {len(unread)} iframe(s) could not be read, so their buttons and fields are not "
                                f"numbered: {'; '.join(unread[:3])}. Try goto the frame URL.)")
    return snap


_DATE_FMT = {"date": "YYYY-MM-DD", "datetime-local": "YYYY-MM-DDThh:mm", "month": "YYYY-MM", "time": "hh:mm",
             "week": "YYYY-Www"}


def _fit_value(loc, text: str) -> str:
    """HTML date/time inputs only accept ISO values; a US-style date such as 04/03/2018 is silently dropped by fill().
    Convert the common forms so typing a date works the way a person would type it (MH_BROWSER_DATE_FIX=0: off)."""
    if os.environ.get("MH_BROWSER_DATE_FIX", "1") != "1":
        return text
    import re
    try:
        kind = (loc.get_attribute("type", timeout=2000) or "").lower()
    except Exception:
        return text
    t = text.strip()
    if kind == "date":
        m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", t)          # MM/DD/YYYY (US order)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a > 12 and b <= 12:                                           # 25/12/2024: only DD/MM can be valid
                a, b = b, a
            elif a > 12 and b > 12:
                return text                                                  # not a date in either order
            return f"{m.group(3)}-{a:02d}-{b:02d}"
        m = re.fullmatch(r"(\d{4})[/.](\d{1,2})[/.](\d{1,2})", t)            # YYYY/MM/DD
        if m:
            return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    if kind == "month":
        m = re.fullmatch(r"(\d{1,2})[/.-](\d{4})", t)
        if m:
            return f"{m.group(2)}-{int(m.group(1)):02d}"
    return text


from meshpool_harness.core.webfix import SETTLE_JS, smart_fill as _smart_fill  # noqa: E402


def _fill(loc, text: str, timeout: int) -> str | None:
    return _smart_fill(loc, _fit_value(loc, text), timeout)

def _serve(outdir: str | None = None):
    outdir = os.path.realpath(outdir or os.getcwd())
    token = secrets.token_urlsafe(32)
    server = HTTPServer(("127.0.0.1", int(os.environ.get("MH_BROWSER_PORT") or 0)), BaseHTTPRequestHandler)
    port = server.server_address[1]
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    # meshpool's own Chromium, found and started the way every launch in the app does (MH_CHROMIUM_PATH first)
    from meshpool_harness import browser_use as BU
    browser = BU.launch_chromium(pw, headless=os.environ.get("MH_HEADLESS", "1") != "0", args=["--no-sandbox"])
    lock = threading.Lock()
    sessions: dict = {}                           # task id -> {"ctx", "page", "state"}: a task's own cookies, page, folder

    def new_session(task: str, folder: str) -> dict:
        """A fresh browser context for a task: nothing of an earlier task (cookies, logins, open page) carries over,
        and two tasks never share a page."""
        old = sessions.pop(task, None)
        if old:
            try:
                old["ctx"].close()
            except Exception as _e:
                swallowed(_e, "engines.browser.ctl._serve.new_session")
        ctx = browser.new_context()
        sess = {"ctx": ctx, "page": ctx.new_page(), "state": {"outdir": os.path.realpath(folder)}}

        def follow(p):                            # target=_blank, window.open: carry on in the tab that opened
            try:
                if p.opener() is sess["page"] or sess["page"].is_closed():
                    sess["page"] = p
            except Exception:
                sess["page"] = p
        ctx.on("page", follow)
        sessions[task] = sess
        return sess

    first = new_session("", outdir)
    page, state = first["page"], first["state"]

    def ref(n):
        sel = f"[{MARK}='{int(n)}']"
        for fr in _frames(page):                  # the snapshot numbers an iframe's elements too
            try:
                if fr.locator(sel).count():
                    return fr.locator(sel).first
            except Exception:
                continue
        return page.locator(sel).first

    def first_visible(make):
        """make(frame) -> Locator. The first visible match, like a person would pick: in the page, then in its iframes.
        None when nothing matches anywhere; the first match when none is visible."""
        hidden = None
        for fr in _frames(page):
            try:
                loc = make(fr)
                k = loc.count()
            except Exception:
                continue
            for i in range(min(k, 20)):
                if loc.nth(i).is_visible():
                    return loc.nth(i)
            if k and hidden is None:
                hidden = loc.first
        return hidden

    def locate(t):
        """A batch step's target: {"n": 3} | {"role": "button", "name": "Save"} | {"label": "Email"} |
        {"placeholder": "Search"} | {"text": "Next"}. Names by role/label/text survive page changes, numbers do not.
        Targets inside iframes are found too."""
        if isinstance(t, (int, str)) and str(t).isdigit():
            return ref(t)
        if not isinstance(t, dict):
            raise ValueError(f"bad target {t!r}")
        if "n" in t:
            return ref(t["n"])
        if "field" in t:                          # a form field by the label text a person sees next to it
            name = str(t["field"])
            for fr in _frames(page):
                for loc in (fr.get_by_label(name, exact=True), fr.get_by_placeholder(name, exact=True),
                            fr.locator(f"xpath=//*[normalize-space(text())={json.dumps(name)}]/following::*[self::input or self::textarea or self::select][1]")):
                    if loc.count() and loc.first.is_visible():
                        return loc.first
            raise LookupError(f"no field labelled {name!r}")
        exact = t.get("exact", True)
        if "role" in t:
            make = (lambda fr: fr.get_by_role(t["role"], name=t["name"], exact=exact)) if t.get("name") else (
                lambda fr: fr.get_by_role(t["role"]))
        elif "label" in t:
            make = lambda fr: fr.get_by_label(t["label"], exact=exact)
        elif "placeholder" in t:
            make = lambda fr: fr.get_by_placeholder(t["placeholder"], exact=exact)
        elif "text" in t:
            make = lambda fr: fr.get_by_text(t["text"], exact=exact)
        else:
            raise ValueError(f"bad target {t!r}")
        loc = first_visible(make)
        if loc is None:
            raise LookupError(f"no element matches {t!r}")
        return loc

    def batch(steps):
        """Code-mode step: run several actions in one command and report each, stopping at the first failure, so
        a multi-field form or a menu path costs one model call instead of one per action."""
        done = []
        for i, s in enumerate(steps):
            op = s.get("do")
            try:
                if op in ("click", "dblclick", "hover", "check", "uncheck"):
                    getattr(locate(s["target"]), op)(timeout=5000)
                elif op == "type":
                    loc = locate(s["target"])
                    _fill(loc, str(s.get("text", "")), 5000)
                elif op == "select":
                    locate(s["target"]).select_option(label=str(s["option"]), timeout=5000)
                elif op == "press":
                    (locate(s["target"]).press if s.get("target") else page.keyboard.press)(s["key"])
                elif op == "wait_text":                # e.g. wait for a result to appear before the next step
                    page.get_by_text(s["text"], exact=s.get("exact", False)).first.wait_for(timeout=int(s.get("ms", 5000)))
                elif op == "expect_text":              # a check: fail the batch if this text is not on the page
                    if s["text"] not in page.evaluate("() => document.body ? document.body.innerText : ''"):
                        raise AssertionError(f"text not on page: {s['text']!r}")
                else:
                    raise ValueError(f"unknown step {op!r}")
                done.append(f"{i + 1}. {op} ok")
            except Exception as e:
                done.append(f"{i + 1}. {op} FAILED: {type(e).__name__}: {str(e).splitlines()[0][:160]}")
                return done, False
        return done, True

    cur_task = [""]

    def act(cmd, args):
        nonlocal page, state
        sess = sessions.get(cur_task[0])
        if sess is None and cmd != "_outdir":
            sess = new_session(cur_task[0], state["outdir"])
        if sess is not None:
            if sess["page"].is_closed():           # the page died (a crash, the user closed it): a new one, same cookies
                sess["page"] = sess["ctx"].new_page()
            page, state = sess["page"], sess["state"]
        if cmd == "batch":
            try:
                steps = json.loads(" ".join(args))
                assert isinstance(steps, list) and all(isinstance(s, dict) for s in steps)
            except Exception:
                return {"error": 'batch takes a JSON list of steps, e.g. [{"do":"type","target":{"label":"Name"},'
                                 '"text":"Ann"},{"do":"click","target":{"role":"button","name":"Submit"}}]'}
            report, ok = batch(steps)
            state["batch"] = {"steps": report, "ok": ok}
            cmd = "batch_done"
        elif cmd == "goto":
            if urllib.parse.urlsplit(args[0]).scheme.lower() not in ("http", "https"):
                return {"error": f"goto takes an http:// or https:// URL, not {args[0][:80]!r}"}
            page.goto(args[0], wait_until="domcontentloaded", timeout=30000)
        elif cmd == "click":
            ref(args[0]).click(timeout=10000)
        elif cmd == "type":
            loc = ref(args[0])
            state["note"] = _fill(loc, " ".join(args[1:]), 10000)
        elif cmd == "hover":
            ref(args[0]).hover(timeout=10000)
        elif cmd == "click_text":                 # smallest visible element whose text is exactly this (iframes too)
            txt = " ".join(args)
            target = first_visible(lambda fr: fr.get_by_text(txt, exact=True))
            if target is None:
                return {"error": f"no visible element with text {txt!r}"}
            target.click(timeout=10000, force=not target.is_visible())
        elif cmd == "press":
            page.keyboard.press(args[0])
        elif cmd == "select":
            ref(args[0]).select_option(label=" ".join(args[1:]), timeout=10000)
        elif cmd == "back":
            page.go_back()
        elif cmd == "_outdir":                    # `start <dir>` on a running daemon: a new task's working folder
            if not browser.is_connected():
                return {"error": "the browser died"}      # the caller starts a new daemon instead of reusing this one
            if os.path.realpath(args[0]) != state["outdir"] or page.is_closed():
                sess = new_session(cur_task[0], args[0])   # another task: clean cookies, its own page and folder
                page, state = sess["page"], sess["state"]
            return {"outdir": state["outdir"]}
        elif cmd == "_lock":                      # grader: lock _eval behind a token only the grader holds
            state["token"] = args[0]
            return {"locked": True}
        elif cmd == "_eval":                      # grader/setup only (not documented for agents)
            if state.get("token") and (len(args) < 2 or args[1] != state["token"]):
                return {"error": "not available"}
            return {"value": page.evaluate(args[0])}
        elif cmd == "screenshot":
            out = os.path.join(state["outdir"], args[0])  # relative paths land in the working folder
            if not _inside(out, state["outdir"]):
                return {"error": f"screenshots can only be saved inside {state['outdir']}"}
            page.screenshot(path=out, full_page=True)
            return {"saved": out}
        elif cmd not in ("snapshot", "batch_done"):
            return {"error": f"unknown command {cmd}"}
        try:
            page.wait_for_load_state("domcontentloaded", timeout=5000)
        except Exception as _e:
            swallowed(_e, "engines.browser.ctl._serve.act")
        if sess is not None and cmd in ("click", "click_text", "press", "batch_done"):
            # a target=_blank link or window.open: the "page" event lands during the next Playwright call, so the tab
            # it opened is picked up here, before the snapshot (M32-05: the snapshot still showed the old tab)
            try:
                page.wait_for_timeout(250)
            except Exception as _e:
                swallowed(_e, "engines.browser.ctl._serve.act")
            if sess["page"] is not page:
                page = sess["page"]
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=5000)
                except Exception as _e:
                    swallowed(_e, "engines.browser.ctl._serve.act")
        if os.environ.get("MH_BROWSER_SETTLE") == "1" and cmd not in ("snapshot", "goto"):
            try:                                  # pop-ups (autocomplete, menus) appear a few hundred ms later
                page.evaluate(SETTLE_JS, 1500)  # same as webfix.settle()
            except Exception as _e:
                swallowed(_e, "engines.browser.ctl._serve.act")
        if os.environ.get("MH_BROWSER_TYPED_ROLES", "1") == "1":
            page.evaluate("() => { window.__mhTyped = true; }")
        if os.environ.get("MH_BROWSER_STATES") == "1":       # (invalid) / (disabled) / (read-only) markers
            page.evaluate("() => { window.__mhStates = true; }")
        snap = _snapshot(page)
        prev = state.get("last")
        state["last"] = snap
        b = state.pop("batch", None) if cmd == "batch_done" else None
        note = state.pop("note", None)
        if note:
            snap = dict(snap, note=note)
        if cmd in ("snapshot", "goto") or os.environ.get("MH_BROWSER_DIFF", "0") != "1" or not prev or prev["url"] != snap["url"]:
            return {**snap, **({"batch": b} if b else {})}
        # after an action on the same page: send only what changed (fewer tokens per step)
        old_lines = set(prev["text"].splitlines())
        new_text = "\n".join(l for l in snap["text"].splitlines() if l.strip() and l not in old_lines)
        out = {"title": snap["title"], "url": snap["url"], "text_changed": new_text[:1500] or "(no visible text change)"}
        out["elements"] = snap["elements"] if snap["elements"] != prev["elements"] else None
        if b:
            out["batch"] = b
        if note:
            out["note"] = note
        return out

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _allowed(self) -> bool:
            """Only this user's own clients: the exact local Host (no DNS rebinding), a JSON body (a web page cannot
            send one cross-site without a preflight, which is never answered) and the daemon's token."""
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            return (self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")
                    and ctype == "application/json"
                    and hmac.compare_digest(self.headers.get(TOKEN_HEADER) or "", token))

        def do_POST(self):
            if not self._allowed():
                self._send({"error": "forbidden"}, 403)
                return
            try:
                req = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                assert isinstance(req, dict) and isinstance(req.get("args", []), list)
            except Exception:
                self._send({"error": "bad request"}, 400)
                return
            if req.get("cmd") == "stop":
                self._send({"stopped": True})
                server._mh_stop = True                # the serving loop ends after this request (see _serve)
                return
            with lock:
                try:
                    cur_task[0] = str(req.get("task") or "")
                    res = act(req.get("cmd"), req.get("args", []))
                except Exception as e:
                    res = {"error": f"{type(e).__name__}: {str(e).splitlines()[0][:200]}"}
            self._send(res)

        def _send(self, obj, status=200):
            b = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

    server.RequestHandlerClass = H
    path = state_path()
    _write_state(path, {"port": port, "token": token, "pid": os.getpid()})
    # The daemon used to serve for ever: after Chromium crashed it stayed up with Playwright's driver and the dead
    # browser's helper processes, one of them keeping a CPU core busy, until the next `start` (owner, 0.0.36). It now
    # serves one request at a time on this thread (Playwright's sync API wants one thread) and, between requests,
    # ends itself when its Chromium is gone or after MH_BROWSER_DAEMON_IDLE_S (default 30 min) with no request; the next
    # `start` brings a new one.
    server.timeout = 5
    idle_s = float(os.environ.get("MH_BROWSER_DAEMON_IDLE_S") or 1800)
    kids = _chromium_kids()
    last = [time.monotonic()]
    _handle = server.finish_request

    def finish(request, client_address):
        last[0] = time.monotonic()
        try:
            _handle(request, client_address)
        finally:
            last[0] = time.monotonic()
    server.finish_request = finish
    try:
        while not _stopping(server):
            server.handle_request()
            if kids and not any(_alive(k) for k in kids):
                break                                 # Chromium died: nothing left to serve
            if time.monotonic() - last[0] > idle_s:
                break
    finally:
        try:
            if _read_state().get("token") == token:
                path.unlink()
        except (OSError, ValueError):
            pass
        for fn in (browser.close, pw.stop):
            try:
                fn()
            except Exception as _e:  # noqa: BLE001 - a dead browser cannot close cleanly; its processes go next
                swallowed(_e, "engines.browser.ctl._serve.close")
        _reap_children()


def _stopping(server) -> bool:
    """`stop` asks the server to shut down (server.shutdown() waits on serve_forever, which this loop does not run)."""
    return bool(getattr(server, "_mh_stop", False))


def _chromium_kids() -> list:
    """This daemon's Chromium processes (psutil), to tell when the browser has died; [] when psutil cannot say."""
    try:
        import psutil
        return [p for p in psutil.Process().children(recursive=True)
                if any(k in (p.name() or "").lower() for k in ("chrom", "headless_shell"))]
    except Exception as e:  # noqa: BLE001 - without psutil the idle limit still ends the daemon
        swallowed(e, "engines.browser.ctl._chromium_kids")
        return []


def _alive(p) -> bool:
    try:
        return p.is_running() and p.status() != "zombie"
    except Exception:  # noqa: BLE001 - gone
        return False


def _reap_children():
    """End every process this daemon started that is still running (Playwright's driver, a crashed Chromium's helpers)."""
    try:
        import psutil
        kids = psutil.Process().children(recursive=True)
        for k in kids:
            try:
                k.terminate()
            except Exception as e:  # noqa: BLE001 - already gone
                swallowed(e, "engines.browser.ctl._reap_children.terminate")
        _gone, left = psutil.wait_procs(kids, timeout=3)
        for k in left:
            try:
                k.kill()
            except Exception as e:  # noqa: BLE001 - already gone
                swallowed(e, "engines.browser.ctl._reap_children.kill")
    except Exception as e:  # noqa: BLE001 - without psutil: nothing more to do
        swallowed(e, "engines.browser.ctl._reap_children")


def call(cmd, *args, port=None):
    """Send one command to the running daemon (port: the MH_BROWSER_PORT it was started with; default: the env)."""
    st = _read_state(port)
    req = urllib.request.Request(f"http://127.0.0.1:{st['port']}",
                                 data=json.dumps({"cmd": cmd, "args": list(args),
                                                  "task": os.environ.get("MH_TASK_ID", "")}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", TOKEN_HEADER: st["token"]})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=60) as r:
        return json.loads(r.read())


def render(res: dict) -> str:
    if "error" in res:
        return "ERROR: " + res["error"]
    if res.get("batch"):                           # code-mode report first, then the page after the batch
        b = res["batch"]
        head = ("batch: all steps ok" if b["ok"] else "batch STOPPED at a failed step") + "\n" + "\n".join(b["steps"])
        return head + "\n" + render({k: v for k, v in res.items() if k != "batch"})
    if res.get("note"):                            # e.g. a read-only field set directly (MH_BROWSER_READONLY)
        return res["note"] + "\n" + render({k: v for k, v in res.items() if k != "note"})
    if "text_changed" in res:                      # diff after an action
        els = ("\n".join(res["elements"]) if res.get("elements") else "(elements unchanged; same numbers)")
        return f"{res['title']} | {res['url']}\n{els}\n--- new text ---\n{res['text_changed']}"
    if "elements" not in res:
        return json.dumps(res)
    return (f"{res['title']} | {res['url']}\n" + "\n".join(res["elements"]) + "\n--- page text ---\n" + res["text"])


def main(argv=None):
    import subprocess
    import time
    a = list(argv if argv is not None else sys.argv[1:])
    if not a:
        print(__doc__)
        return 1
    if a[0] == "start":
        outdir = os.path.abspath(a[1] if len(a) > 1 else os.getcwd())
        try:
            res = call("_outdir", outdir)
            if "error" not in res:                # alive, with a fresh page and cookies when this is another task
                print("browser already running")
                return 0
        except Exception as _e:
            swallowed(_e, "engines.browser.ctl.main")
        try:
            call("stop")                          # a daemon whose Chromium died: end it, then start a new one
        except Exception as _e:
            swallowed(_e, "engines.browser.ctl.main")
        try:
            state_path().unlink()                 # a stale file from a daemon that died
        except OSError:
            pass
        # Its own session (POSIX) or process group with no console (Windows): Ctrl+C or closing the terminal that
        # started a task must not take the browser with it.
        detach = ({"creationflags": 0x00000200 | 0x08000000} if os.name == "nt" else {"start_new_session": True})
        log = state_path().with_name("daemon.log")         # why it failed, when it does
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "w", encoding="utf-8") as errf:
            proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "_serve", outdir],
                                    stdout=subprocess.DEVNULL, stderr=errf, stdin=subprocess.DEVNULL, **detach)
        for _ in range(90):
            try:
                call("snapshot")
                print("browser started")
                return 0
            except Exception:
                if proc.poll() is not None:                  # the daemon exited: no point waiting
                    break
                time.sleep(0.5)
        why = ""
        try:
            lines = [x for x in log.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
            why = next((x.strip() for x in reversed(lines) if "Error" in x or "error" in x), lines[-1].strip() if lines else "")
        except OSError:
            pass
        print("ERROR: browser did not start" + (f": {why[:400]}" if why else "") +
              ("\nRun: meshpool install-browser" if "Executable doesn't exist" in why or "install" in why.lower() else ""))
        return 1
    if a[0] == "_serve":
        _serve(a[1] if len(a) > 1 else None)
        return 0
    if a[0] == "screenshot" and len(a) > 1:
        a[1] = os.path.abspath(a[1])              # relative to where the command runs, not the daemon
    try:
        print(render(call(a[0], *a[1:])))
    except (FileNotFoundError, ConnectionError, urllib.error.URLError):
        print("ERROR: the browser is not running. Start it first: ctl start <folder>")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
