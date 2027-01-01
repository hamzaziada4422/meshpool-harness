"""Meshpool Browser: browser use for any harness, as an MCP server. Built in; nothing to install.

The agent drives a real browser that stays out of the way: hidden, and shown inside the app's Browser panel
(agent/browser_live.py), where the user can click and type too. MH_BROWSER_HEADLESS=0 gives it a window of its own.
Which browser is the MH_BROWSER_USE setting (browser_use.py):
meshpool (default: the app's bundled Chromium; in a source checkout a Chromium fetched once; a system Chrome or Edge
only as a last resort, when no Chromium can be found or installed), installed (the Chrome, Edge or Brave program on this computer, with a Meshpool-owned profile) or attach
(connect to a browser started with --remote-debugging-port). Meshpool's profile lives in the Meshpool data folder, so
sign-ins persist between sessions and never touch your everyday browser profile.

Pages are described as text: title, address, the visible text, and numbered interactive elements ([e12] button
"Sign in"). The agent acts on those numbers, so it works with any model, including ones that cannot see images.
"""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

from meshpool_harness import browser_use as BU
from meshpool_harness.agent.mcp_stdio import Tool, ToolFailed, image_png, private_args, serve, text


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


SNAPSHOT_JS = r"""() => {
  const sel = 'a[href],button,input:not([type=hidden]),textarea,select,summary,[role=button],[role=link],[role=tab],' +
              '[role=menuitem],[role=checkbox],[role=radio],[role=option],[role=switch],[role=combobox],' +
              '[role=textbox],[contenteditable=""],[contenteditable=true],[onclick]';
  document.querySelectorAll('[data-mp-ref]').forEach(e => e.removeAttribute('data-mp-ref'));
  const out = []; let i = 0;
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect(), st = getComputedStyle(el);
    if (r.width < 2 || r.height < 2 || st.visibility === 'hidden' || st.display === 'none' || st.opacity === '0') continue;
    if (r.bottom < -innerHeight || r.top > innerHeight * 2.5) continue;
    const ref = 'e' + (++i); el.setAttribute('data-mp-ref', ref);
    const tag = el.tagName.toLowerCase(), type = (el.getAttribute('type') || '').toLowerCase();
    const lab = (el.labels && el.labels.length) ? el.labels[0].innerText : '';
    let name = el.getAttribute('aria-label') || lab || el.getAttribute('title') || (tag === 'select' ? '' : el.innerText) || el.getAttribute('placeholder')
      || el.getAttribute('alt') || el.getAttribute('name') || (tag === 'input' && ['submit','button'].includes(type) ? el.value : '') || '';
    name = String(name).trim().replace(/\s+/g, ' ').slice(0, 90);
    let line = `[${ref}] ${el.getAttribute('role') || tag}${type ? ':' + type : ''} "${name}"`;
    if (tag === 'a' && el.getAttribute('href')) line += ' -> ' + el.getAttribute('href').slice(0, 90);
    if ((tag === 'input' || tag === 'textarea') && !['checkbox','radio','submit','button','password'].includes(type) && el.value)
      line += ` value="${String(el.value).slice(0, 60)}"`;
    if (type === 'checkbox' || type === 'radio') line += el.checked ? ' (checked)' : ' (unchecked)';
    if (tag === 'select') line += ` selected="${(el.options[el.selectedIndex] || {}).text || ''}" options=[${[...el.options].slice(0, 15).map(o => o.text.trim()).join(' | ')}]`;
    if (window.__mpStates) line += __STATES__(el).replace(' (disabled)', '');   // MH_BROWSER_STATES
    if (el.disabled) line += ' (disabled)';
    if (r.top > innerHeight || r.bottom < 0) line += ' (scroll to see)';
    out.push(line);
    if (out.length >= 300) break;
  }
  const body = document.body ? document.body.innerText : '';
  return {title: document.title, url: location.href, elements: out, text: body.replace(/\n{3,}/g, '\n\n').slice(0, 7000),
          scroll: Math.round(scrollY), height: document.documentElement.scrollHeight, vh: innerHeight};
}"""
from meshpool_harness.core.webfix import STATES_JS  # noqa: E402
# The app's browser runs with the fixes measured on MiniWoB++: read-only picker fields,
# late menus, invalid/disabled/read-only markers, key-driven widgets. An explicit "0" in the environment turns one off.
for _flag in ("MH_BROWSER_READONLY", "MH_BROWSER_SETTLE", "MH_BROWSER_STATES", "MH_BROWSER_KEYTYPE"):
    os.environ.setdefault(_flag, "1")
SNAPSHOT_JS = SNAPSHOT_JS.replace("__STATES__", STATES_JS)


def load_playwright():
    """The Playwright API. When the package is missing (a source or terminal install from before it was a dependency),
    it is installed once, here, instead of failing: browser use works the first time it is asked for."""
    import importlib
    try:
        from playwright.sync_api import sync_playwright
        return sync_playwright
    except ImportError:
        pass
    from meshpool_harness import bundled
    if bundled.packaged():
        raise ToolFailed("Browser use is missing from this install. Reinstall meshpool.")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q", "playwright>=1.40"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    importlib.invalidate_caches()
    try:
        from playwright.sync_api import sync_playwright
        return sync_playwright
    except ImportError:
        raise ToolFailed("Browser use needs the playwright package and it could not be installed "
                         f"({(r.stderr or r.stdout or 'no output')[-200:].strip()}). Run: meshpool install-browser")


def _home() -> Path:
    return Path(os.environ.get("MESHPOOL_HOME") or Path.home() / ".meshpool")


RENDER_IDLE_S = float(os.environ.get("MH_RENDER_IDLE_S", "120") or 120)   # the shared renderer's idle close


def _ago(sec: float) -> str:
    return f"{int(sec // 60)} min" if sec >= 120 else f"{int(sec)} s"


def browser_idle_s() -> float:
    """MH_BROWSER_IDLE_S (default 300, less on a low-memory computer; 0 = never): how long meshpool's own hidden browser
    may sit unused before it is closed to give back its 400+ MB (Chromium and Playwright's driver). Sign-ins stay in
    the profile folder; the next call reopens it on the page it was on."""
    from meshpool_harness import lowmem
    return lowmem.idle("MH_BROWSER_IDLE_S", 300.0, floor=60.0)


HAND_OVER_S = 20.0        # a chat that has not used the browser for this long gives it to one that waits for it
WAIT_FOR_IT_S = 60.0      # how long a chat waits for the browser of another before it says who has it


class ProfileLock:
    """An exclusive, OS-level lock on a file next to the profile folder: gone when its holder dies, so never stale."""

    def __init__(self, path: Path):
        self.path, self.f = path, None

    def acquire(self, who: str = "") -> str:
        """"" when held now, else a message for the person: who has the browser, and what to do."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        f = open(self.path, "a+", encoding="utf-8")
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(1 << 30)          # a byte far past the text: Windows refuses even a read of a locked byte
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.seek(0)
            holder = f.read().strip()
            f.close()
            return ("The browser is in use by another chat" + (f" ({holder})" if holder else "")
                    + ": meshpool's browser keeps your sign-ins in one profile, which only one chat can use at a time. "
                      "Wait for that chat to finish with the browser (or call browser_close there), then try again.")
        f.seek(0)
        f.truncate()
        f.write(f"chat {who or 'unknown'}, pid {os.getpid()}")
        f.flush()
        self.f = f
        return ""

    def release(self):
        f, self.f = self.f, None
        if f is not None:
            try:
                f.close()
            except OSError:
                pass

    # A second chat that needs the browser asks for it here: the holder looks while its own browser is unused.
    def _want(self) -> Path:
        return self.path.with_name(self.path.name + ".want")

    def ask(self):
        try:
            self._want().touch()
        except OSError as _e:
            swallowed(_e, "agent.browser_mcp_server.ProfileLock.ask")

    def wanted(self) -> bool:
        try:
            return -5 < time.time() - self._want().stat().st_mtime < 5
        except OSError:
            return False


class Browser:
    """One Playwright session on a dedicated thread (Playwright's sync API is bound to the thread that started it)."""

    def __init__(self, profile: str = ""):
        self.q: queue.Queue = queue.Queue()
        self.pw = self.ctx = self.page = self.cdp = None
        self.mode = ""
        self.channel = ""
        self.profile = profile              # a profile folder name of its own (the in-app sign-in browser)
        self.notice = ""                    # said once, in the next page description (a last-resort browser was used)
        self.popup_note = ""                # said once: the page opened a new tab and the agent followed it
        self.lock = None                    # the profile folder's lock (one browser per profile)
        self.render = None                  # the headless renderer that view_output, ui_audit and ui_smoke share
        self.render_shut = False            # it reaches this computer only (page_gate.py)
        self.last_used = time.time()
        self.resume_url = ""                # the page the browser was on when it was closed for being idle
        self.parked_after = 0.0
        threading.Thread(target=self._loop, daemon=True).start()

    def render_browser(self, launch, shut: bool = False):
        """The headless renderer, started on first use and kept for the next call: each view_output, ui_audit and
        ui_smoke started and closed a Chromium of its own before (about a second of CPU and a dozen processes)."""
        b = self.render
        if b is not None and shut != self.render_shut:      # Full access draws with the network, Ask without
            self._close_render()
            b = None
        self.render_shut = shut
        try:
            if b is not None and b.is_connected():
                return b
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "agent.browser_mcp_server.Browser.render_browser")
        self.render = launch()
        return self.render

    def _close_render(self):
        b, self.render = self.render, None
        if b is not None:
            try:
                b.close()
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "agent.browser_mcp_server.Browser._close_render")

    def _parkable(self) -> bool:
        """Only meshpool's own hidden browser is closed for being idle: not a window the user asked to see, not the
        user's own browser (attach, installed), not the in-app sign-in browser."""
        return self._own() and self.render is None

    def _own(self) -> bool:
        return (self.ctx is not None and self.cdp is None and not self.profile and self.mode == "meshpool"
                and BU.headless())

    def _waited_for(self) -> bool:
        """Another chat waits for this browser and this one has stopped using it."""
        return (self.lock is not None and self._own() and time.time() - self.last_used >= HAND_OVER_S
                and self.lock.wanted())

    def park(self):
        """Close the idle browser (the profile keeps cookies and sign-ins) and remember the page it was on."""
        url = ""
        try:
            url = self.page.url if self.page is not None and not self.page.is_closed() else ""
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "agent.browser_mcp_server.Browser.park")
        self.resume_url = url if url.lower().startswith(("http:", "https:")) else ""
        self.parked_after = time.time() - self.last_used
        self.shutdown()

    def _next_wait(self):
        """Seconds until something here has been idle long enough to close (None: nothing to close)."""
        now, due = time.time(), []
        if self.render is not None:
            due.append(self.last_used + RENDER_IDLE_S)
        lim = browser_idle_s()
        if self._parkable() and lim > 0:
            due.append(self.last_used + lim)
        if self.lock is not None and self._own():     # another chat may ask for it from then on
            due.append(max(self.last_used + HAND_OVER_S, now + 1.0))
        return max(0.5, min(due) - now) if due else None

    def _loop(self):
        while True:
            try:                                    # an unused renderer or browser is closed when idle, on this thread
                fn, box, done, skip = self.q.get(timeout=self._next_wait())
            except queue.Empty:
                now, lim = time.time(), browser_idle_s()
                give = self._waited_for()
                if self.render is not None and (give or now - self.last_used >= RENDER_IDLE_S):
                    self._close_render()
                if self._parkable() and (give or lim > 0 and now - self.last_used >= lim):
                    self.park()
                continue
            if skip.is_set():                       # the client gave up (Stop, timeout) before its turn: never run it
                box["e"] = ToolFailed("cancelled before it ran")
                done.set()
                continue
            try:
                box["r"] = fn()
            except BaseException as e:  # noqa: BLE001
                box["e"] = e
            self.last_used = time.time()
            done.set()

    def run(self, fn, timeout: float = 240):
        """Run fn on the browser thread. A call the client cancelled (notifications/cancelled) or that timed out is
        dropped if it is still queued, so it cannot run later, on a different page, and act twice."""
        from meshpool_harness.agent.mcp_stdio import cancel_check
        cancelled = cancel_check()
        box, done, skip = {}, threading.Event(), threading.Event()
        self.q.put((fn, box, done, skip))
        end = time.time() + timeout
        while not done.wait(0.1):
            if cancelled():
                skip.set()
                raise ToolFailed("Cancelled. The browser may already have started this step: check the page before "
                                 "repeating it.")
            if time.time() > end:
                skip.set()
                raise ToolFailed("The browser did not respond in time.")
        if "e" in box:
            raise box["e"]
        return box["r"]

    # ---------- start ----------------------------------------------------------------------------------------------
    def _install_chromium(self):
        # Installs where the Playwright driver looks (the process's PLAYWRIGHT_BROWSERS_PATH, else its default
        # cache): the driver reads that variable once, at start.
        cmd = [sys.executable, "-m", "playwright", "install", "chromium"]
        if sys.platform == "linux" and hasattr(os, "geteuid") and os.geteuid() == 0:
            cmd.insert(4, "--with-deps")                    # a server or container: the system libraries too
        from meshpool_harness import proctree     # a stalled download is ended with the driver it started
        try:
            r = proctree.run(cmd, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", env=dict(os.environ), timeout=900,
                             stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise ToolFailed("Could not download the browser engine: it took longer than 15 minutes.") from None
        if r.returncode != 0:
            raise ToolFailed("Could not download the browser engine: " + BU.plain_error((r.stderr or r.stdout)[-400:]))

    def _alive(self) -> bool:
        """Whether the browser we started (or attached to) is still there; resets state when the user closed it."""
        try:
            if self.cdp is not None and not self.cdp.is_connected():
                raise RuntimeError("detached")
            if self.page is None or self.page.is_closed():
                self.page = (self.ctx.pages[-1] if self.ctx.pages and self.cdp is None else self.ctx.new_page())
            return True
        except Exception:  # noqa: BLE001  the window was closed by the user, or the browser crashed: start again
            ctx, own = self.ctx, self.cdp is None     # attached to the user's own browser: never close it
            self.ctx = self.page = self.cdp = None
            try:                                   # a crashed browser's context still holds its processes
                if ctx is not None and own:
                    ctx.close()
            except Exception as e:  # noqa: BLE001 - already gone
                swallowed(e, "browser_mcp_server.alive.close")
            try:                                   # and its orphaned helpers (0.0.36: one kept a CPU core busy)
                BU.reap_orphans()
            except Exception as e:  # noqa: BLE001 - nothing to reap
                swallowed(e, "browser_mcp_server.alive.reap")
            return False

    def ensure(self):
        from meshpool_harness import bundled
        mode = "meshpool" if self.profile == "signin" else BU.mode()   # the sign-in browser is never the user's own
        if mode == "meshpool":
            why = bundled.browser_needs_newer_macos()   # the app opens on macOS 11, its Chromium needs 13
            if why:
                raise ToolFailed(why)
        if self.ctx is not None and self._alive():
            self._guard_sites()
            return
        own = mode == "meshpool" and bundled.packaged()     # the app's own Chromium (app/vendor/browsers)
        if own:
            # before the driver starts: it reads this once, so setting it later would never reach it
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(bundled.browsers_dir())
        sync_playwright = load_playwright()
        if self.pw is None:
            self.pw = sync_playwright().start()
        if mode == "meshpool":
            headless = BU.headless()                        # the default: hidden, shown in the app's Browser panel
        else:
            headless = os.environ.get("MH_BROWSER_HEADLESS") == "1"   # installed: opt-in, its window as before
        if mode == "attach":
            self._attach()
        elif mode == "installed":
            self._launch_installed(headless)
        else:
            self._launch_meshpool(headless, own)
        self.mode = mode
        self.ctx.set_default_timeout(20000)
        self._watch_popups()
        if self.page is None or self.page.is_closed():
            self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
        self._guard_sites()
        if self.resume_url:                         # closed for being idle: back on the page it was on
            url, self.resume_url = self.resume_url, ""
            try:
                self.page.goto(url, wait_until="domcontentloaded", timeout=15000)
                self.notice = (f"Note: the browser was closed after {_ago(self.parked_after)} idle to free "
                               f"memory and reopened on {url}. Sign-ins are kept; what was typed into a form and the "
                               "other tabs are not.")
            except Exception as _e:  # noqa: BLE001 - the page is gone or slow: the agent starts from a blank page
                swallowed(_e, "agent.browser_mcp_server.Browser.ensure.resume")

    def _guard_sites(self):
        """The user's site lists (Settings) for every page the browser goes to: links, redirects, scripts, Back."""
        if not (os.environ.get("MH_FETCH_ALLOW") or os.environ.get("MH_FETCH_DENY")) or getattr(self, "_guarded", None) is self.ctx:
            return
        from meshpool_harness import web as WEB

        def check(route, request):
            u = request.url
            if request.is_navigation_request() and u.lower().startswith(("http:", "https:")):
                try:
                    WEB.check_domain(u)
                except WEB.WebError:
                    return route.abort("blockedbyclient")
            return route.continue_()
        try:
            self.ctx.route("**/*", check)
            self._guarded = self.ctx
        except Exception as _e:  # noqa: BLE001 - a browser that cannot route keeps the first-page check only
            swallowed(_e, "agent.browser_mcp_server.Browser._guard_sites")

    def _check_where(self):
        """Where the page ended up (a server redirect is not seen by the route check) must be on the user's site
        lists too; if not, the page is closed before anything of it reaches the agent."""
        if not (os.environ.get("MH_FETCH_ALLOW") or os.environ.get("MH_FETCH_DENY")) or self.page is None:
            return
        u = self.page.url or ""
        if not u.lower().startswith(("http:", "https:")):
            return
        from meshpool_harness import web as WEB
        try:
            WEB.check_domain(u)
        except WEB.WebError as e:
            try:
                self.page.goto("about:blank")
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "agent.browser_mcp_server.Browser._check_where")
            raise ToolFailed(f"The page went to a site your lists do not allow, so it was closed: {e}")

    def _watch_popups(self):
        """A link with target=_blank, window.open, a form that posts to a new tab: carry on in the tab the current page
        opened (the agent otherwise kept reading the old page). browser_tabs switches back."""
        ctx = self.ctx
        if getattr(ctx, "_mp_popups", False):
            return
        ctx._mp_popups = True

        def follow(p):
            try:
                if self.page is not None and p.opener() is self.page:
                    self.page = p
                    self.popup_note = "A new tab opened from the page; now on that tab (browser_tabs switches back)."
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "agent.browser_mcp_server.Browser._watch_popups.follow")
        ctx.on("page", follow)

    def _lock_profile(self, prof: Path):
        """One browser per profile folder: Chromium cannot share it, and a second chat that tried got a confusing
        launch error. Say who has it, in plain words. The lock goes when this process ends."""
        if self.cdp is not None:
            return
        who = os.environ.get("MH_CHAT_ID", "")
        lk = ProfileLock(prof.with_name(prof.name + ".lock"))
        end = time.time() + WAIT_FOR_IT_S
        err = lk.acquire(who)
        while err and time.time() < end:              # two chats at once: the second waits for its turn
            lk.ask()
            time.sleep(0.5)
            err = lk.acquire(who)
        if err:
            raise ToolFailed(err)
        self.lock = lk

    def _launch(self, prof: Path, **kw):
        """A persistent context in the profile folder prof. With a channel or executable_path, exactly that browser;
        without, meshpool's own Chromium found the way every launch in the app finds it (browser_use.launch_chromium:
        the full browser, also when hidden, since the app ships no headless shell)."""
        prof.mkdir(parents=True, exist_ok=True)
        if getattr(self, "lock", None) is None or self.lock.path != prof.with_name(prof.name + ".lock"):
            if getattr(self, "lock", None) is not None:
                self.lock.release()
                self.lock = None
            self._lock_profile(prof)
        headless = kw.pop("headless")
        args = ["--no-first-run", "--no-default-browser-check", "--window-size=1280,900"]
        if kw.get("channel") or kw.get("executable_path"):
            ctx = self.pw.chromium.launch_persistent_context(str(prof), headless=headless, no_viewport=True,
                                                             args=args, **kw)
            BU.guard_browsers()                     # ends with this server, however it ends (N4)
            return ctx
        return BU.launch_chromium(self.pw, headless=headless, user_data_dir=prof, no_viewport=True, args=args)

    def _launch_meshpool(self, headless: bool, own: bool):
        explicit = (os.environ.get("MH_BROWSER_CHANNEL") or "") if not own else ""   # e.g. "chrome": exactly that one
        last = None
        for attempt in range(2):
            try:
                self.ctx = self._launch(_home() / "browser-profile" / (self.profile or explicit or "chromium"),
                                        headless=headless, channel=explicit or None)
                self.channel = explicit or "chromium"
                return
            except Exception as e:  # noqa: BLE001
                last = e
            # Download Chromium only when none is on this computer (never when the profile is merely in use), and
            # never in the packaged app: Chromium ships inside it.
            if attempt == 0 and not own and "xecutable doesn't exist" in str(last):
                try:
                    self._install_chromium()
                except ToolFailed as e:
                    last = ToolFailed(f"{last}\nThe download did not work either: {e}")
                    break
                explicit = ""
            else:
                break
        chosen = "MH_BROWSER_CHANNEL" in os.environ     # a channel chosen on purpose ("" too) never falls back
        if not own and not chosen and self._launch_system_fallback(headless):
            return
        if isinstance(last, (BU.ChromiumNotStarted, ToolFailed)):
            raise ToolFailed(str(last))                 # it names every program tried and what to do
        if explicit:
            raise ToolFailed(f"Could not start the browser chosen with MH_BROWSER_CHANNEL={explicit}: {BU._why(last)}. "
                             "Install that browser, or remove MH_BROWSER_CHANNEL to use meshpool's own browser.")
        raise ToolFailed(f"Could not start meshpool's browser: {BU._why(last)}. Close any other window that uses its "
                         "profile folder and try again; if it still fails, run `meshpool check`.")

    def _launch_system_fallback(self, headless: bool) -> bool:
        """The last resort, source and terminal installs only: no Chromium could be found or installed, so a Chrome or
        Edge that is already on this computer runs hidden, and the agent is told."""
        names = {"chrome": "Google Chrome", "msedge": "Microsoft Edge"}
        for ch in (["chrome"] if sys.platform == "linux" else ["chrome", "msedge"]):
            try:
                self.ctx = self._launch(_home() / "browser-profile" / (self.profile or ch), headless=headless, channel=ch)
            except Exception:  # noqa: BLE001
                continue
            self.channel = ch
            self.notice = (f"Note: meshpool's own browser could not be found or installed, so this page runs in "
                           f"{names[ch]} from this computer instead.")
            return True
        return False

    def _launch_installed(self, headless: bool):
        found = BU.pick_installed()
        if not found:
            raise ToolFailed(BU.installed_missing_message())
        try:
            self.ctx = self._launch(_home() / "browser-profile" / f"installed-{found['key']}", headless=headless,
                                    executable_path=found["path"])
        except Exception as e:  # noqa: BLE001
            raise ToolFailed(f"Could not start {found['name']} ({found['path']}): {BU.plain_error(e)}. Close any window that is "
                             "using meshpool's profile folder, or choose meshpool's browser in Settings, Features, Browser for browser use.")
        self.channel = "installed:" + found["key"]

    def _attach(self):
        url = BU.cdp_url()
        err = BU.probe_cdp(url)
        if err:
            raise ToolFailed(err)
        try:
            self.cdp = self.pw.chromium.connect_over_cdp(url, timeout=15000)
        except Exception as e:  # noqa: BLE001
            raise ToolFailed(f"Could not connect to the browser at {url}: {e}. " + BU.attach_hint(url))
        self.ctx = self.cdp.contexts[0] if self.cdp.contexts else self.cdp.new_context()
        self.page = self.ctx.new_page()             # a tab of our own: the user's open tab is never navigated away
        self.channel = "attached"

    def shutdown(self):
        """Close the browser cleanly (so cookies and local storage reach the profile folder) or, when attached, only
        disconnect. Called when the agent closes the server."""
        try:
            if self.cdp is not None:
                self.cdp.close()                    # a CDP connection: leaves the user's browser running
            elif self.ctx is not None:
                self.ctx.close()
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "agent.browser_mcp_server.Browser.shutdown")
        self.ctx = self.page = self.cdp = None
        if self.lock is not None:
            self.lock.release()
            self.lock = None
        try:
            if self.pw is not None:
                self.pw.stop()
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "agent.browser_mcp_server.Browser.shutdown")
        self.pw = None

    # ---------- helpers ------------------------------------------------------------------------------------------
    def settle(self):
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=15000)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "agent.browser_mcp_server.Browser.settle")
        try:
            self.page.wait_for_load_state("networkidle", timeout=2500)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "agent.browser_mcp_server.Browser.settle")
        from meshpool_harness.core.webfix import settle as _settle   # MH_BROWSER_SETTLE: late menus and pop-ups
        _settle(self.page)

    def snapshot(self, note: str = "") -> str:
        self.settle()
        self._check_where()
        if os.environ.get("MH_BROWSER_STATES") == "1":
            self.page.evaluate("() => { window.__mpStates = true; }")
        s = self.page.evaluate(SNAPSHOT_JS)
        tabs = len(self.ctx.pages)
        head = [note] if note else []
        if self.popup_note and self.popup_note not in " ".join(head):
            head.append(self.popup_note)
        self.popup_note = ""
        if self.notice:
            head.append(self.notice)
            self.notice = ""
        head += [f"Page: {s['title'] or '(no title)'}", f"Address: {s['url']}",
                 f"Scroll: {s['scroll']} of {max(0, s['height'] - s['vh'])} px" + (f" | Tabs open: {tabs}" if tabs > 1 else "")]
        body = s["text"].strip()
        return ("\n".join(head) + "\n\nInteractive elements (use the [eN] number):\n" + ("\n".join(s["elements"]) or "(none)")
                + "\n\nVisible text:\n" + (body or "(empty)"))

    def el(self, ref: str):
        ref = str(ref).strip().strip("[]")
        loc = self.page.locator(f'[data-mp-ref="{ref}"]')
        if loc.count() == 0:
            raise ToolFailed(f"No element {ref} on the page now. Call browser_snapshot to get fresh numbers.")
        return loc.first


B = Browser()


def _refuse_url(u: str) -> str:
    """Why the agent's browser may not open `u`, or "". A file outside the project (security review: browser_open
    file:///home/u/.ssh/id_rsa read it into a snapshot without any approval), or Meshpool's own window (its local
    server's port, MESHPOOL_UI_PORT), whose controls could change the chat's own permissions."""
    from urllib.parse import urlparse
    from urllib.request import url2pathname
    pu = urlparse(u)
    if pu.scheme == "file":
        proj = Path(os.environ.get("MESHPOOL_PROJECT") or os.getcwd()).resolve()
        try:
            target = Path(url2pathname(pu.path)).resolve()     # file:///C:/x is C:\x on Windows
        except (OSError, ValueError):
            return "that file path cannot be read"
        if target != proj and proj not in target.parents:
            return "a file outside the project folder (open files in the project, or read them with the file tools)"
        return ""
    port = os.environ.get("MESHPOOL_UI_PORT", "")
    if pu.scheme in ("http", "https") and (pu.hostname or "") in ("127.0.0.1", "localhost", "::1", "0.0.0.0") \
            and port and str(pu.port or (443 if pu.scheme == "https" else 80)) == port:
        return "meshpool's own window"
    return ""


def browser_open(url: str) -> str:
    u = url.strip()
    if "://" not in u and not u.startswith(("about:", "file:", "//")):
        u = "https://" + u
    if u.lower().startswith(("http:", "https:")):          # the user's site lists (Settings) apply here too
        from meshpool_harness import web as WEB
        WEB.check_domain(u)

    def go():
        B.ensure()
        why = _refuse_url(u)
        if why:
            raise ToolFailed(f"Not opened: {why}.")
        B.page.goto(u, wait_until="domcontentloaded", timeout=45000)
        return B.snapshot()
    return B.run(go)


def browser_snapshot() -> str:
    def go():
        B.ensure()
        return B.snapshot()
    return B.run(go)


def browser_click(ref: str, double: bool = False) -> str:
    def go():
        B.ensure()
        pages = len(B.ctx.pages)
        e = B.el(ref)
        e.scroll_into_view_if_needed(timeout=5000)
        e.dblclick() if double else e.click()
        note = ""
        for _ in range(8):                                  # a click that opens a new tab does so a moment later
            B.page.wait_for_timeout(250)
            if len(B.ctx.pages) > pages:
                break
        if len(B.ctx.pages) > pages:                        # the click opened a new tab: follow it
            B.page = B.ctx.pages[-1]
            note = "The click opened a new tab; now on that tab."
        return B.snapshot(note)
    return B.run(go)


def browser_type(ref: str, text_: str = "", submit: bool = False, **kw) -> str:
    value = text_ or kw.get("text", "")

    def go():
        B.ensure()
        e = B.el(ref)
        note = ""
        try:
            from meshpool_harness.core.webfix import smart_fill   # read-only and key-driven fields (MH_BROWSER_*)
            note = smart_fill(e, value, 30000) or ""
        except Exception:  # noqa: BLE001  not a plain field (rich editors): type key by key
            e.click()
            B.page.keyboard.type(value, delay=15)
        if submit:
            e.press("Enter")
            B.page.wait_for_timeout(500)
        return B.snapshot(note)
    return B.run(go)


def browser_select(ref: str, option: str) -> str:
    def go():
        B.ensure()
        e = B.el(ref)
        try:
            e.select_option(label=option)
        except Exception:  # noqa: BLE001
            e.select_option(option)
        return B.snapshot()
    return B.run(go)


def browser_press(key: str) -> str:
    def go():
        B.ensure()
        B.page.keyboard.press(key)
        B.page.wait_for_timeout(400)
        return B.snapshot()
    return B.run(go)


def browser_scroll(direction: str = "down", pages: float = 1) -> str:
    def go():
        B.ensure()
        h = B.page.evaluate("innerHeight")
        dy = int(h * 0.85 * float(pages or 1)) * (-1 if str(direction).lower() in ("up", "top") else 1)
        B.page.mouse.wheel(0, dy)
        B.page.wait_for_timeout(400)
        return B.snapshot()
    return B.run(go)


def browser_back() -> str:
    def go():
        B.ensure()
        B.page.go_back(wait_until="domcontentloaded")
        return B.snapshot()
    return B.run(go)


def browser_tabs(switch_to: int | None = None, close: int | None = None) -> str:
    def go():
        B.ensure()
        pages = B.ctx.pages
        if close is not None and 0 <= int(close) < len(pages) and len(pages) > 1:
            was_current = pages[int(close)] is B.page
            pages[int(close)].close()
            pages = B.ctx.pages
            if was_current or B.page not in pages:
                B.page = pages[-1]
        if switch_to is not None and 0 <= int(switch_to) < len(pages):
            B.page = pages[int(switch_to)]
            B.page.bring_to_front()
            return B.snapshot(f"Switched to tab {int(switch_to)}.")
        return "Tabs:\n" + "\n".join(f"{i}: {p.title() or '(no title)'} - {p.url}" + (" (current)" if p == B.page else "")
                                    for i, p in enumerate(pages))
    return B.run(go)


def browser_screenshot(full_page: bool = False) -> list:
    def go():
        B.ensure()
        B.settle()
        B._check_where()                                  # never a picture of a site the lists do not allow
        png = B.page.screenshot(full_page=bool(full_page), type="png")
        try:                        # outside the user's folder: a working picture is not a file they asked for
            f = _outputs_dir("screenshots") / f"browser-{time.strftime('%Y%m%d-%H%M%S')}.png"
            f.write_bytes(png)
            where = f"Saved to {f} (outside the project; copy it there only if the user asked for the picture)."
        except OSError:
            where = ""
        return [text(f"Screenshot of {B.page.url}. {where}"), image_png(png)]
    return B.run(go)


def browser_wait(seconds: float = 2) -> str:
    def go():
        B.ensure()
        B.page.wait_for_timeout(1000 * min(30.0, max(0.0, float(seconds))))
        return B.snapshot()
    return B.run(go, timeout=60)


def browser_close() -> str:
    def go():
        was = B.cdp is not None
        B.shutdown()
        return "Disconnected from your browser; it stays open." if was else "Browser closed."
    return B.run(go)


_SHOTS_KEEP_SECONDS = 24 * 3600
_pruned = False


def _outputs_dir(sub: str) -> Path:
    """Where the audit and view pictures go: a temp folder outside the user's project (one per project and server
    process), never "Meshpool outputs", so no ui-audit or views folder is left behind in their work. Folders older than
    a day are removed. MH_SHOTS_DIR overrides the base folder. The tools print the path they used."""
    global _pruned
    import hashlib
    import shutil
    import tempfile
    import time
    project = str(Path(os.environ.get("MESHPOOL_PROJECT") or os.getcwd()).resolve())
    base = Path(os.environ.get("MH_SHOTS_DIR") or Path(tempfile.gettempdir()) / (
        "meshpool-shots" + (f"-{os.getuid()}" if hasattr(os, "getuid") else "")))      # per user, as gateway slots
    if not _pruned:
        _pruned = True
        try:
            for d in base.glob("*/*"):
                if d.is_dir() and time.time() - d.stat().st_mtime > _SHOTS_KEEP_SECONDS:
                    shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass
    out = base / hashlib.sha1(project.encode()).hexdigest()[:10] / str(os.getpid()) / sub
    out.mkdir(parents=True, exist_ok=True)
    return out


class _Kept:
    """The shared renderer as view, ui_audit and ui_smoke see it: their close() closes the contexts they opened and
    leaves the browser running for the next call (Browser.render_browser)."""

    def __init__(self, browser):
        self._b = browser

    def __getattr__(self, name):
        return getattr(self._b, name)

    def close(self):
        for c in list(self._b.contexts):
            try:
                c.close()
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "agent.browser_mcp_server._Kept.close")


def _launcher(gate=None):
    """A separate headless Chromium for audits and renders (fresh viewports, never the user's window), shared by
    every call on the browser thread and closed after RENDER_IDLE_S unused."""
    from meshpool_harness import ui_audit as UA
    from meshpool_harness import page_gate as PG
    launch = UA.launcher(B.pw, PG.launch_args() if gate else None)
    return PG.wrap(lambda: _Kept(B.render_browser(launch, bool(gate))), gate)


def _stopped(gate) -> str:
    """What the page tried to send that meshpool stopped, after the tool's own words."""
    from meshpool_harness import page_gate as PG
    n = PG.notes(gate)
    return "\n" + n if n else ""


def _images(shots, limit: int = 4) -> list:
    out = []
    for s in list(shots)[:limit]:
        try:
            out.append(image_png(Path(s).read_bytes()))
        except OSError:
            pass
    return out


def ui_audit(url: str, views: str = "") -> list:
    from meshpool_harness import ui_audit as UA
    gate = private_args().get("_gate")

    def go():
        B.ensure()
        v = tuple(x.strip() for x in views.split(",") if x.strip() in UA.VIEWS) or tuple(UA.VIEWS)
        res = UA.audit(B.pw, url, views=v, shots_dir=_outputs_dir("ui-audit"), launch=_launcher(gate))
        where = ("\nPictures saved (temporary, outside your project): " + ", ".join(str(x) for x in list(res["shots"])[:6])
                 if res["shots"] else "")
        return [text(res["text"] + where + _stopped(gate))] + _images(res["shots"])
    return B.run(go, timeout=300)


def ui_smoke(url: str) -> list:
    from meshpool_harness import ui_smoke as US
    gate = private_args().get("_gate")

    def go():
        B.ensure()
        res = US.smoke(B.pw, url, launch=_launcher(gate))
        return [text(res["text"] + _stopped(gate))]
    return B.run(go, timeout=300)


def view_output(path: str, pages: str = "") -> list:
    from meshpool_harness import view as V
    gate, made = private_args().get("_gate"), private_args().get("_made") or ()
    theirs, unknown = (private_args().get(k) or [] for k in ("_theirs", "_unknown"))

    def go():
        k = V.kind(path)
        if k in ("web", "table"):
            B.ensure()
        try:
            res = V.render(path, pages or None, _outputs_dir("views"), launch=_launcher(gate) if k in ("web", "table") else None, made=made)
        except (FileNotFoundError, ValueError) as e:
            raise ToolFailed(str(e))
        except RuntimeError as e:               # the drawing itself failed (LibreOffice, the browser): not checked
            from meshpool_harness import office_runtime as OR
            if OR.is_unavailable(e):
                raise ToolFailed("The pages can't be drawn on this install; do not look for a program or install one; "
                                 "what d.save() checked stands; tell the person in one sentence that the pages were "
                                 "not looked at.")
            raise ToolFailed(f"{e}\nThe pages were not drawn, so they were not checked. Run view_output once more. If "
                             "it fails again, say in your answer that the pages were not checked visually, and why.")
        files = [str(f) for _, f in res["shots"]]
        head = f"{Path(res['file']).name}: " + " ".join(res["notes"]) + "\nPictures saved: " + ", ".join(files)
        ask = ("\n" + V.LOOK_QUESTIONS) if Path(res["file"]).suffix.lower() in V.DECK else ""
        for what, names in (("From a file that was there before this turn", theirs), ("It isn't known who made", unknown)):
            if names:
                head += f"\n{what}: {', '.join(names[:8])}{' and others' if len(names) > 8 else ''}."
        if theirs or unknown:
            head += " Their page setup stays, also where the picture cuts them, unless the person asked for another."
        ocr_text = V.reading(res["shots"])
        return [text(head + _stopped(gate) + ask + ("\n" + ocr_text if ocr_text else ""))] + _images(files, V.MAX_PAGES)
    return B.run(go, timeout=300)


S = {"type": "string"}
TOOLS = {
    "browser_open": Tool(browser_open, "Open a web address in the browser window and describe the page.", {"url": S}, ["url"]),
    "browser_snapshot": Tool(browser_snapshot, "Describe the current page: address, visible text and numbered "
                             "interactive elements. Call it again after the page changes."),
    "browser_click": Tool(browser_click, "Click an element by its number from the latest snapshot, for example e12.",
                          {"ref": S, "double": {"type": "boolean"}}, ["ref"]),
    "browser_type": Tool(browser_type, "Type into a field by its number. Replaces what is there. submit=true presses Enter.",
                         {"ref": S, "text": S, "submit": {"type": "boolean"}}, ["ref", "text"]),
    "browser_select": Tool(browser_select, "Choose an option in a drop-down by its number and the option's text.",
                           {"ref": S, "option": S}, ["ref", "option"]),
    "browser_press": Tool(browser_press, "Press a key or shortcut on the page, such as Enter, Escape, Tab, "
                          "ArrowDown or Control+A.", {"key": S}, ["key"]),
    "browser_scroll": Tool(browser_scroll, "Scroll the page up or down by screens.",
                           {"direction": {"type": "string", "enum": ["down", "up"]}, "pages": {"type": "number"}}),
    "browser_back": Tool(browser_back, "Go back to the previous page."),
    "browser_tabs": Tool(browser_tabs, "List open tabs, switch to one by index, or close one by index.",
                         {"switch_to": {"type": "integer"}, "close": {"type": "integer"}}),
    "browser_screenshot": Tool(browser_screenshot, "Take a screenshot of the page (saved in the project's "
                               "meshpool outputs folder). Useful to check layout or for models that can see images.",
                               {"full_page": {"type": "boolean"}}),
    "browser_wait": Tool(browser_wait, "Wait a few seconds for the page to finish something, then describe it.",
                         {"seconds": {"type": "number"}}),
    "browser_close": Tool(browser_close, "Close the browser window."),
    "ui_audit": Tool(ui_audit, "Check a web page you built (a file path or address) on a wide screen, a tablet and a "
                     "phone, in light and dark. Lists what is broken in plain words (sideways scroll, text too faint, "
                     "tiny buttons, unnamed controls, broken images, console errors), prints the layout, saves "
                     "screenshots and returns them. Run it after every change to a page; it is done at 'No problems found'.",
                     {"url": S, "views": S}, ["url"]),
    "ui_smoke": Tool(ui_smoke, "Use a page you built the way a person would: clicks every button, follows the links, "
                     "submits each form empty and with nonsense, presses keys in a game, tabs through the controls and "
                     "reloads to see if typed data is kept. Lists buttons that do nothing, forms that accept bad input, "
                     "console errors and lost data in plain words. Run it after ui_audit; it is done at 'No problems found'.",
                     {"url": S}, ["url"]),
    "view_output": Tool(view_output, "Look at any visual file you made: a web page, SVG, image, PDF, slides, document, "
                        "workbook or CSV. Returns pictures of the pages, plus the text read from them for models "
                        "that cannot see images. Use pages to pick some, like \"1,3\" or \"2-4\".",
                        {"path": S, "pages": S}, ["path"]),
}


def _fix_type_args():
    # MCP clients send {"ref":..,"text":..}; the function's parameter is text_ to avoid shadowing text()
    t = TOOLS["browser_type"]
    t.fn = lambda ref, text="", submit=False: browser_type(ref, text_=text, submit=submit)


LIVE = None


def _start_live():
    """The control channel the app's Browser panel uses (agent/browser_live.py). Failing to start it costs the live
    view only, never the browser tools."""
    global LIVE
    try:
        from meshpool_harness.agent import browser_live
        LIVE = browser_live.LiveServer(B, os.environ.get("MH_CHAT_ID", "")).start()
    except Exception:  # noqa: BLE001
        LIVE = None


def _close_for_exit(timeout: float = 8):
    """Close the browser on the way out: Chromium writes cookies to disk in batches, so a process that is simply
    killed can lose a sign-in made seconds before."""
    if LIVE is not None:
        LIVE.stop()
    try:
        B.run(B.shutdown, timeout=timeout)
    except BaseException as _e:  # noqa: BLE001
        swallowed(_e, "agent.browser_mcp_server._close_for_exit")


def _exit_cleanly():
    import signal

    def bye(*_):
        _close_for_exit(5)
        os._exit(0)
    for sig in (getattr(signal, "SIGTERM", None), getattr(signal, "SIGINT", None)):
        if sig is not None:
            try:
                signal.signal(sig, bye)
            except (ValueError, OSError):
                pass


def _prewarm():
    """Source and terminal installs: fetch Chromium in the background as the server starts, so the first page the agent
    opens does not wait on a download (which would run past the call's time limit on a slow connection). First, end
    browsers an earlier crash left with no parent (N4)."""
    try:
        BU.reap_orphans()
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.browser_mcp_server._prewarm")
    try:
        from meshpool_harness import bundled
        if bundled.packaged() or BU.mode() != "meshpool" or BU.find_playwright_chromium():
            return
        load_playwright()
        B._install_chromium()
    except Exception as _e:  # noqa: BLE001 - the first real call reports a failure in plain words
        swallowed(_e, "agent.browser_mcp_server._prewarm")


def _watch_parent(every: float = 2.0):
    """The app that started this server is gone (this process was handed to launchd or init) but stdin did not close,
    for example because a helper of the app still holds it: close the browser and exit, instead of running on."""
    first = os.getppid()
    while True:
        time.sleep(every)
        if os.getppid() != first:
            _close_for_exit(5)
            os._exit(0)


def main():
    _fix_type_args()
    _exit_cleanly()
    if os.name != "nt":
        threading.Thread(target=_watch_parent, daemon=True, name="parent-watch").start()
    _start_live()
    threading.Thread(target=_prewarm, daemon=True).start()
    serve("meshpool-browser", TOOLS, instructions="Use browser_open, then act on the [eN] numbers from the snapshot.")
    _close_for_exit()                       # stdin closed: the agent is done with us


if __name__ == "__main__":
    main()
