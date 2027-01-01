"""Desktop mode: what the Mac app and the Windows app run (`python -m meshpool_harness app`).

- The interface opens in a native window (WKWebView on macOS, WebView2 on Windows). Closing the window quits.
- Settings and runs live in the user's app-data folder (MESHPOOL_HOME).
- One instance: opening the app again brings the running window to the front.
- If the native window cannot start, the page opens as a Chrome or Edge app window instead.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from meshpool_harness import config as C
from meshpool_harness.said import say


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


NO_WINDOW = 0x08000000


def _hide_child_consoles():
    """Under pythonw.exe every console child (bash, git, npx) would flash a window. Stop that."""
    if os.name != "nt":
        return
    orig = subprocess.Popen.__init__
    if getattr(orig, "_meshpool", False):
        return

    def init(self, *a, **kw):
        kw["creationflags"] = (kw.get("creationflags") or 0) | NO_WINDOW
        orig(self, *a, **kw)
    init._meshpool = True
    subprocess.Popen.__init__ = init


def _bundled_chromium() -> list[list[str]]:
    """The app's own Chromium (app/vendor/browsers) as an app window command, [] when it is not there or cannot run on
    this computer (its Chromium needs macOS 13; the app itself opens on macOS 11)."""
    try:
        from meshpool_harness import bundled
        root = bundled.browsers_dir()
        if bundled.browser_needs_newer_macos() or not root.is_dir():
            return []
        from meshpool_harness import browser_use as BU
        flags = _APP_FLAGS
        exe = BU.find_chromium_in(str(root))     # the same lookup as browser use: Chromium or Chrome for Testing names
        if not exe:
            return []
        if sys.platform == "darwin":
            app = next((p for p in Path(exe).parents if p.suffix == ".app"), None)
            return [["open", "-na", str(app), "--args", *flags]] if app else []
        return [[exe, *flags]]
    except Exception:  # noqa: BLE001  the installed browsers below still work
        return []


_APP_FLAGS = ["--app={url}", "--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
              "--window-size=1380,900"]


def _app_candidates() -> list[list[str]]:
    """Commands that open a URL as a chromeless app window, best first: the app's own Chromium on every platform, then,
    only as a last resort, a Chrome, Edge or Brave the user already has. {url} and {profile} get filled in."""
    flags = _APP_FLAGS
    out = _bundled_chromium()
    if sys.platform == "darwin":
        for name in ("Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium"):
            for base in (Path("/Applications"), Path.home() / "Applications"):
                app = base / f"{name}.app"
                if app.exists():
                    out.append(["open", "-na", str(app), "--args", *flags])
    elif os.name == "nt":
        roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        rels = [r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe",
                r"BraveSoftware\Brave-Browser\Application\brave.exe"]
        for rel in rels:
            for r in roots:
                if r and (Path(r) / rel).exists():
                    out.append([str(Path(r) / rel), *flags])
    else:
        for b in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            p = shutil.which(b)
            if p:
                out.append([p, *flags])
    return out


def open_window(url: str) -> None:
    profile = str(C.runs_dir() / "window-profile")
    for cmd in _app_candidates():
        try:
            subprocess.Popen([c.format(url=url, profile=profile) for c in cmd], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            return
        except OSError:
            continue
    if sys.platform == "darwin":
        subprocess.Popen(["open", url])
    elif os.name == "nt":
        os.startfile(url)  # noqa: S606
    else:
        webbrowser.open(url)


def _running_instance() -> str | None:
    p = C.runs_dir() / ".app.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        url = f"http://127.0.0.1:{int(d['port'])}/"
        with urllib.request.urlopen(url + "healthz", timeout=2) as r:
            if json.loads(r.read()).get("app") == "meshpool":
                return url
    except Exception:
        return None
    return None


def _wait_for_other(wait_s: float = 60.0) -> str | None:
    """Take the lock (ui/instance.py). None: it is ours, start. Else the address of the copy that runs. One that was
    started a moment ago cannot answer yet, so a second click on the icon used to start a second app on the same
    chats: wait for it, or for its end. TimeoutError: it neither answered nor ended."""
    from meshpool_harness.ui import instance as INST
    end, serves = time.monotonic() + wait_s, 0.0
    while True:
        held = INST.claim(wait_s=0)
        if held is None:
            return None
        url = _running_instance()
        if url:
            return url
        if held.get("port") and INST._answers(held["port"]):   # a server with no .app.json: one run from a terminal
            serves = serves or time.monotonic()
            if time.monotonic() - serves > 3:
                return f"http://127.0.0.1:{int(held['port'])}/"
        if time.monotonic() > end:
            raise TimeoutError("another copy of meshpool is starting or closing and does not answer")
        time.sleep(0.3)


def _background_launch() -> bool:
    """True when something other than the person started this copy: a script, a bench run, a tool. A terminal has a tty
    and a click in Finder or the Dock comes from launchd (parent 1); anything else must not pull the running app to the
    front (on another Space that switches the person away from what they are doing)."""
    if os.environ.get("MH_BACKGROUND_LAUNCH") == "1":
        return True
    if os.name == "nt":
        return False
    try:
        return not sys.stdin.isatty() and os.getppid() != 1
    except (OSError, ValueError, AttributeError):
        return False


def _show_running(url: str) -> bool:
    try:
        req = urllib.request.Request(url + "show", data=json.dumps({"background": _background_launch()}).encode(),
                                     method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return bool(json.loads(r.read()).get("native"))
    except Exception:
        return False


def scrub_app_log(log: Path) -> None:
    """Once per install: older builds wrote the one-time access link (http://127.0.0.1:PORT/?k=...) into app.log,
    which any local process may read (audit 0.0.21, B8). Those lines go before anything new is written."""
    from meshpool_harness.logfiles import scrub_lines
    mark = log.with_name(".app-log-keys-removed")
    try:
        if not mark.exists() and scrub_lines(log) >= 0:
            mark.write_text("1\n", encoding="utf-8")
    except OSError:
        pass


_CRASH: list = []


def _crash_log() -> None:
    """A native crash (a segfault, or an AppKit exception that aborts) ends the app with no Python error, so the app
    just closed and the log said nothing. faulthandler writes every thread's Python stack to crash.log in the data
    folder at that moment, so the next report names the line."""
    try:
        import faulthandler
        log = C.runs_dir() / "crash.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        if log.is_file() and log.stat().st_size > 1_000_000:          # a start line per launch: kept small
            log.write_text(log.read_text(encoding="utf-8", errors="replace")[-200_000:], encoding="utf-8")
        f = open(log, "a", encoding="utf-8")   # noqa: SIM115 - open until the process ends
        import time as _t
        f.write(f"\n--- app started {_t.strftime('%Y-%m-%d %H:%M:%S')} pid {os.getpid()}\n")
        f.flush()
        faulthandler.enable(file=f, all_threads=True)
        _CRASH.append(f)
    except Exception as _e:  # noqa: BLE001 - never the reason the app does not open
        swallowed(_e, "ui.desktop._crash_log")


def _log_to_file() -> None:
    """An app started from Finder or the Start menu has no console. Keep a log in the data folder, each line with
    its time."""
    log = C.runs_dir() / "app.log"
    scrub_app_log(log)
    try:
        if sys.stdout is not None and sys.stdout.isatty():
            return
    except (AttributeError, ValueError):
        pass
    log.parent.mkdir(parents=True, exist_ok=True)
    try:
        from meshpool_harness.logfiles import PipedLog, RotatingFile   # H-23: the app log rotates by size while it runs
        if os.name != "nt":
            f = PipedLog(log, stamp=True)      # native output (fd 1 and 2) goes through the same rotating file
            sys.stdout = sys.stderr = f.sink
            try:
                os.dup2(f.fileno(), 1)
                os.dup2(f.fileno(), 2)
            except OSError:
                pass
            f.release()
        else:
            sys.stdout = sys.stderr = RotatingFile(log, stamp=True)
    except OSError:
        return


def _mac_environment() -> None:
    """Apps opened from Finder get a bare PATH and run as the launcher binary. Fix both for child processes."""
    py = os.environ.get("MESHPOOL_PYTHON")
    if py and Path(py).exists():
        sys.executable = py                    # helpers (Hermes, MCP servers, engines) run on the bundled python3
    # A script the agent runs that draws a chart with matplotlib's default macOS backend starts a GUI app of its own
    # (a "Python" Dock icon that bounces). Charts here are saved to files, so every child gets the file-only backend.
    os.environ.setdefault("MPLBACKEND", "Agg")
    path = os.environ.get("PATH", "")
    try:
        shell = os.environ.get("SHELL") or "/bin/zsh"
        from meshpool_harness import proctree   # its own session (never the terminal's, mcp.py); a timeout ends it whole
        r = proctree.run([shell, "-ilc", 'printf "__MP__%s" "$PATH"'], capture_output=True, text=True,
                         encoding="utf-8", errors="replace",
                         timeout=6, stdin=subprocess.DEVNULL, start_new_session=True)
        login = r.stdout.rsplit("__MP__", 1)[-1].strip() if "__MP__" in r.stdout else ""
    except (OSError, subprocess.TimeoutExpired):
        login = ""
    parts = []
    for chunk in (str(Path(sys.executable).parent), login, path,
                  "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"):
        for x in chunk.split(":"):
            if x and x not in parts:
                parts.append(x)
    os.environ["PATH"] = ":".join(parts)


def _bundled_tools() -> None:
    """Point agents at the tools that ship inside the app (Git and Bash on Windows, the browser engine)."""
    root = C.APP.parent
    if os.name == "nt":
        git = root / "git"
        bash = git / "usr" / "bin" / "bash.exe"
        if bash.exists():
            os.environ.setdefault("MH_BASH", str(bash))
            os.environ.setdefault("HERMES_GIT_BASH_PATH", str(bash))
            extra = [str(git / "cmd"), str(git / "usr" / "bin")]
            os.environ["PATH"] = os.pathsep.join(extra + [os.environ.get("PATH", "")])
    # Node.js, Git and LibreOffice's folder ship with the app and go FIRST on PATH: the app uses its own copies, never a
    # Node or Git the customer installed (meshpool_harness/bundled.py).
    from meshpool_harness import bundled
    bundled.use_bundled_tools()
    bundled.keep_bytecode_out_of_the_app()            # helpers on the app's Python never write into it (B1)
    bundled.keep_libreoffice_off_screen()             # no LibreOffice a child starts ever opens on screen
    try:                                              # every PDFium call holds one lock (two threads in it crashed
        from meshpool_harness import pdfium_lock      # the app); before anything opens a PDF
        pdfium_lock.guard_every_call()
    except Exception:  # noqa: BLE001, S110 - no pypdfium2: no PDF is opened in-process
        pass
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(bundled.browsers_dir() if bundled.packaged() else C.home() / "browsers"))


WINDOW: list = [None]
QUICK_URL: list = [""]                     # the address of the quick window's page (ui/quick_window.py), "": no such window


def _native_window(url: str) -> bool:
    """Show the app in a native window and block until it closes. False if no native window could open."""
    if sys.platform.startswith("linux"):
        import importlib.util
        if not any(importlib.util.find_spec(m) for m in ("gi", "qtpy")):
            # Linux needs GTK or Qt bindings for a native window, and the download carries neither. Say so in one line
            # and use the app's own Chromium window (titled meshpool); the server keeps running while it is open.
            print("This Linux download has no GTK or Qt window library, so meshpool opens in its own browser window.")
            return False
    try:
        import webview
    except Exception as e:  # noqa: BLE001
        print(f"Native window unavailable ({e}); using a browser window.")
        return False
    gui = "cocoa" if sys.platform == "darwin" else "edgechromium" if os.name == "nt" else None
    try:
        logging.getLogger("pywebview").setLevel(logging.WARNING)
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
        dark = _prefers_dark()
        from meshpool_harness.ui.window import window_size
        win = webview.create_window("meshpool", url, background_color="#1C1D20" if dark else "#FFFFFF",
                                    text_select=True, **window_size(webview))
        WINDOW[0] = win
        _drop_paths(win)
        kw = {"gui": gui, "private_mode": False, "storage_path": str(C.runs_dir() / "webview")}
        ico = C.APP.parent / "Meshpool.ico"
        if os.name == "nt" and ico.exists():
            kw["icon"] = str(ico)
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(WIN_AUMID)
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.desktop._native_window")
        menu = mac_menus(webview) if sys.platform == "darwin" else None
        if sys.platform == "darwin":
            _mac_default_menus()
        if QUICK_URL[0]:
            _quick_window(webview, win, dark)
        try:
            webview.start(**kw, **({"menu": menu} if menu else {}))
        except TypeError:                          # a pywebview without menus: the window still opens
            webview.start(**kw)
        return True
    except Exception as e:  # noqa: BLE001
        WINDOW[0] = None
        print(f"Native window failed ({type(e).__name__}: {e}); using a browser window.")
        return False


def _quick_window(webview, main, dark: bool) -> None:
    """The small window a shortcut opens over other apps. It is made once the main window has loaded, and never the
    reason the app does not open."""
    from meshpool_harness.ui import quick_window as QW

    def later():
        try:
            while not main.events.loaded.wait(5):
                if WINDOW[0] is not main:      # it could not open: a browser window took its place
                    return
            q = QW.begin(C.home(), show_window)
            if q is None:
                return
            q.start()

            def ready(w):
                _drop_paths(w)
                q.window.win = w
            QW.attach_when_wanted(webview, QUICK_URL[0], main, C.home(), ready, dark=dark,
                                  hide=lambda: threading.Thread(target=q.hide, daemon=True).start())
        except Exception as e:  # noqa: BLE001
            print(f"No quick window ({type(e).__name__}: {e}).")
            QW.end()
    threading.Thread(target=later, daemon=True, name="meshpool-quick-start").start()


def run_in_page(win, script: str):
    """Run a script in the window's page. Never pywebview's evaluate_js: it wraps the script in eval(), which the page's
    content security policy refuses, so the Mac's Settings and Reload did nothing and a dropped file
    lost its path (found on a real Mac window, Dec 2026). run_js hands the script over as it is; its last value comes back."""
    return win.run_js(script)


class _Dropped(list):
    """Stands where pywebview keeps the files dropped on the window: each drop is told on at once, and nothing is kept."""
    def __init__(self, tell):
        super().__init__()
        self.tell = tell

    def __iadd__(self, files):
        try:
            paths = [str(p) for _, p in files]
            if paths:                          # on the window's own thread, which has to stay free for the page to answer
                threading.Thread(target=self.tell, args=(paths,), daemon=True, name="meshpool-drop").start()
        except Exception as _e:  # noqa: BLE001 - the drop itself goes on without the path
            swallowed(_e, "ui.desktop._Dropped")
        return self


def _drop_paths(win) -> None:
    """A file dropped on the window: the page gets its real path, so the message names the user's own file, not only
    meshpool's copy. The owner, 15 Dec 2026: "the file should come with its path when dragged and dropped". pywebview's
    own way (a drop event of its document) needs eval(), which the page refuses, and sends the whole page along with every
    drop; so the paths are taken where the window puts them. Another pywebview: the drop works as before, with the copy only."""
    try:
        from webview.dom import _dnd_state
        if not {"paths", "num_listeners"} <= set(_dnd_state):
            return
    except Exception:  # noqa: BLE001
        return

    before = getattr(_dnd_state["paths"], "wins", [])      # every window of ours: which one took the drop is not said,
    wins = [*before, win]                                  # and a page only uses the path of a file it was given

    def tell(paths):
        for w in wins:
            try:
                run_in_page(w, "window.mhDropPaths && window.mhDropPaths(" + json.dumps(paths) + ")")
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "ui.desktop._drop_paths")
    _dnd_state["paths"] = _Dropped(tell)
    _dnd_state["paths"].wins = wins
    _dnd_state["num_listeners"] = 1            # the window only looks for paths when somebody wants them


SETUP_GUIDE = "https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/SETUP.md"
# N7 (0.0.23 audit): the Mac menu bar had only meshpool, Edit and View. A Mac app also has a Window menu and a Help menu.
MAC_MENUS = (("Window", (("Minimize", "minimize"), ("Zoom", "zoom"), None, ("Bring All to Front", "front"))),
             ("Help", (("Copy diagnostics", "diagnostics"), ("Setup guide", "guide"))))
# What a Mac app has in the menus pywebview makes itself, and pywebview does not (stress test of 0.0.47): (the menu,
# known by an item it has, because titles are translated; where; title; Cmd+ this key; Shift too; what it does).
# "undo:" and "redo:" go to whatever has the cursor, as Cut and Copy do; the other two are _mac_action's.
MAC_ITEMS = (("orderFrontStandardAboutPanel:", 1, None, "", False, ""),
             ("orderFrontStandardAboutPanel:", 2, "Settings…", ",", False, "settings"),
             ("copy:", 0, "Undo", "z", False, "undo:"), ("copy:", 1, "Redo", "z", True, "redo:"),
             ("copy:", 2, None, "", False, ""),
             ("toggleFullScreen:", 0, "Reload", "r", False, "reload"), ("toggleFullScreen:", 1, None, "", False, ""))


# unsaved changes in the file editor are asked about first; a typed message is kept by the page
MAC_RELOAD = "void (typeof edGuard === 'function' ? edGuard() : Promise.resolve(true)).then(ok => ok && location.reload())"


def _mac_action(what: str) -> None:
    """One item of MAC_MENUS or MAC_ITEMS. Runs on pywebview's menu thread; AppKit work is sent to the main thread."""
    win = WINDOW[0]
    try:
        if what == "minimize" and win is not None:
            win.minimize()
        elif what in ("zoom", "front"):
            import AppKit
            app = AppKit.NSApplication.sharedApplication()
            target = app if what == "front" else (app.keyWindow() or app.mainWindow())
            if target is not None:                 # AppKit acts on the main thread
                target.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "arrangeInFront:" if what == "front" else "performZoom:", None, False)
        elif what == "diagnostics" and win is not None:
            run_in_page(win, "typeof showDiagnostics === 'function' && void showDiagnostics()")
        elif what == "settings" and win is not None:
            run_in_page(win, "typeof openSettings === 'function' && openSettings()")
        elif what == "reload" and win is not None:
            run_in_page(win, MAC_RELOAD)
        elif what == "about" and win is not None:
            run_in_page(win, "typeof openSettings === 'function' && openSettings('about')")
        elif what == "guide":
            import webbrowser
            webbrowser.open(SETUP_GUIDE)
    except Exception as e:  # noqa: BLE001 - a menu item never takes the app down
        print(f"Menu item {what} failed: {type(e).__name__}: {e}")


def mac_menus(webview) -> list | None:
    """The Window and Help menus for pywebview's menu bar (after meshpool, Edit and View), or None when this
    pywebview has no menus."""
    try:
        from webview.menu import Menu, MenuAction, MenuSeparator
    except Exception:  # noqa: BLE001
        return None
    import functools
    return [Menu(title, [MenuSeparator() if it is None else MenuAction(it[0], functools.partial(_mac_action, it[1]))
                         for it in items]) for title, items in MAC_MENUS]


def _mac_default_menus() -> None:
    """Add MAC_ITEMS to pywebview's own menus, and take away "Show Tab Bar" and "Show All Tabs" (macOS adds them to View
    for windows that can be tabs; meshpool has one window). pywebview has no shortcuts and no way into its Edit and View
    menus, and it builds the menu bar more than once, so its builder is wrapped. A pywebview that changed inside: the
    menus stay as it makes them."""
    try:
        import AppKit
        AppKit.NSWindow.setAllowsAutomaticWindowTabbing_(False)
        from webview.platforms.cocoa import BrowserView
        build = BrowserView._recreate_menus
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.desktop._mac_default_menus")
        return

    def built(self, *a, **k):
        bar = build(self, *a, **k)
        try:
            _add_mac_items(self, bar, AppKit)
        except Exception as _e:  # noqa: BLE001 - never a window without its menu bar
            swallowed(_e, "ui.desktop._mac_default_menus.built")
        return bar
    BrowserView._recreate_menus = built


def _add_mac_items(view, bar, AppKit) -> None:
    import functools
    from webview.menu import MenuAction
    menus = [m for m in (bar.itemAtIndex_(i).submenu() for i in range(bar.numberOfItems())) if m is not None]
    add = []
    cmd, shift = 1 << 20, 1 << 17                      # NSEventModifierFlagCommand, NSEventModifierFlagShift
    for has, at, title, key, with_shift, what in MAC_ITEMS:
        menu = next((m for m in menus if m.indexOfItemWithTarget_andAction_(None, has) >= 0), None)
        if menu is None:
            continue
        if title is None:
            item = AppKit.NSMenuItem.separatorItem()
        elif what.endswith(":"):
            item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, what, key)
        else:                                          # pywebview makes the item, so a click reaches _mac_action
            made = AppKit.NSMenu.alloc().init()
            view._process_menu_items([MenuAction(title, functools.partial(_mac_action, what))], made)
            item = made.itemAtIndex_(0)
            made.removeItemAtIndex_(0)
            item.setKeyEquivalent_(key)
        if key:
            item.setKeyEquivalentModifierMask_(cmd | shift if with_shift else cmd)
        add.append((menu, item, at))
    # About opens the app's own About page. macOS's About box loads the app's icon from the system's icon service on the
    # main thread, whatever icon it is given: a service that did not answer held the whole window for minutes (an Intel
    # Mac, 23 Dec 2026).
    about = []
    for menu in menus:
        at = menu.indexOfItemWithTarget_andAction_(None, "orderFrontStandardAboutPanel:")
        if at >= 0:
            made = AppKit.NSMenu.alloc().init()
            view._process_menu_items([MenuAction(menu.itemAtIndex_(at).title(), functools.partial(_mac_action, "about"))], made)
            item = made.itemAtIndex_(0)
            made.removeItemAtIndex_(0)
            about.append((menu, item, at))
    for menu, item, at in about:
        menu.removeItemAtIndex_(at)
        menu.insertItem_atIndex_(item, at)
    for menu, item, at in add:                         # all of them, or none when this pywebview cannot make one
        menu.insertItem_atIndex_(item, at)


def _prefers_dark() -> bool:
    try:
        if sys.platform == "darwin":
            r = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace",
                               timeout=3)
            return "Dark" in r.stdout
        if os.name == "nt":
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
                return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except Exception:  # noqa: BLE001
        return False
    return False


CHILD: list = [None]                       # Windows: the window process
QUITTING = [False]                         # the app is quitting (Quit button or idle): a closed window is expected


def _quick_key() -> None:
    """Windows: the quick window's key is held here, where the page's requests come in; the window is in the other
    process (window.py) and is found by its title."""
    from meshpool_harness.ui import quick_window as QW
    try:
        q = QW.begin(C.home(), show_window) if QUICK_URL[0] else None
        if q is not None:
            q.start()
    except Exception as e:  # noqa: BLE001 - never the reason the app does not open
        print(f"No quick window ({type(e).__name__}: {e}).")
        QW.end()


def _window_process(url: str) -> str:
    """Windows: show the window in a child process. Returns 'closed' when the user closed it, 'failed' when it could
    not open (no working WebView2), so the caller can fall back to an Edge app window."""
    import time
    env = dict(os.environ, MESHPOOL_DARK="1" if _prefers_dark() else "0",
               MESHPOOL_WEBVIEW_DATA=str(C.runs_dir() / "webview"),
               MESHPOOL_WINDOW_LOG=str(C.runs_dir() / "window.log"), MESHPOOL_QUICK_URL=QUICK_URL[0])
    exe = sys.executable
    pw = Path(exe).with_name("pythonw.exe")
    if pw.exists():
        exe = str(pw)
    t0 = time.time()
    try:
        p = subprocess.Popen([exe, "-m", "meshpool_harness.ui.window", url, str(C.APP.parent / "Meshpool.ico")],
                             env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
    except OSError as e:
        print(f"Native window failed to start: {e}")
        return "failed"
    CHILD[0] = p
    _quick_key()
    rc = p.wait()
    CHILD[0] = None
    from meshpool_harness.ui import quick_window as QW
    QW.end()                                   # an Edge window opened in its place has no quick window
    if QUITTING[0] or (rc == 0 and time.time() - t0 > 2):
        return "closed"
    print(f"Native window exited with code {rc}; using a browser window.")
    return "failed"


def _focus_windows() -> bool:
    try:
        import ctypes
        u = ctypes.windll.user32
        h = u.FindWindowW(None, "meshpool")
        if not h:
            return False
        u.ShowWindow(h, 9)                             # SW_RESTORE
        u.SetForegroundWindow(h)
        return True
    except Exception:  # noqa: BLE001
        return False


def show_window() -> bool:
    if CHILD[0] is not None:
        return _focus_windows()
    w = WINDOW[0]
    if not w:
        return False
    try:
        w.restore()
        w.show()
        w.on_top = True
        w.on_top = False
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.desktop.show_window")
    return True


def close_window() -> None:
    QUITTING[0] = True
    p = CHILD[0]
    if p is not None:
        try:
            p.terminate()
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.desktop.close_window")
    w = WINDOW[0]
    if w:
        try:
            w.destroy()
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.desktop.close_window")


_CHECK_BUDGET_S = 35.0


def _fetch_whole(opener, url: str, timeout: float) -> bytes | None:
    """Read one loopback response and confirm it returned 200 with its full Content-Length."""
    import http.client
    try:
        with opener.open(url, timeout=max(1.0, timeout)) as r:
            if getattr(r, "status", 200) != 200:
                return None
            data = r.read()
            cl = r.headers.get("Content-Length")
            if cl is not None and len(data) != int(cl):
                return None
            return data
    except (OSError, http.client.HTTPException, ValueError):
        return None


def _check_server(port: int, url: str, deadline: float) -> bool:
    """Prove the local server returns its startup page and every script it loads whole over loopback HTTP."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    page = _fetch_whole(opener, url, deadline - time.monotonic())
    if not page:
        return False
    low = page.lower()
    from meshpool_harness.ui.server import page_scripts
    scripts = page_scripts(page.decode("utf-8", "replace"))
    if b"<html" not in low or b"</html>" not in low or "app.js" not in scripts:
        return False
    return all((_fetch_whole(opener, f"http://127.0.0.1:{int(port)}/ui/{s}", deadline - time.monotonic()) or b"").strip()
               for s in scripts)


def run(check: bool = False) -> int:
    check = bool(check or os.environ.get("MESHPOOL_START_CHECK") == "1")
    if check:
        if not (os.environ.get("MESHPOOL_HOME") or "").strip():
            print("MESHPOOL_HOME must be set for start-up check.", file=sys.stderr)
            return 1
    elif not os.environ.get("MESHPOOL_HOME"):
        os.environ["MESHPOOL_HOME"] = str(C.user_home_default())
    deadline = 0.0
    if check:
        from meshpool_harness.updater import START_CHECK_TIMEOUT
        # Let the caller time out first so a slow start does not discard the update.
        deadline = time.monotonic() + max(_CHECK_BUDGET_S, START_CHECK_TIMEOUT + 5)
    _hide_child_consoles()
    C.ensure_home()
    if not check:
        _log_to_file()
        _crash_log()
        from meshpool_harness.logfiles import install_crash_handlers
        install_crash_handlers(C.runs_dir())      # a native crash leaves every thread's stack in runs/crash.log
        if sys.platform == "darwin":
            _mac_environment()
    C.load_into_env()
    if not check:
        _bundled_tools()
        ensure_cli()
        url = _running_instance()
        restarted = os.environ.pop("MESHPOOL_RESTARTED", None)
        if url and restarted:                                      # started by an update restart: the old app is closing
            end = time.time() + 90
            while url and time.time() < end:
                time.sleep(0.5)
                url = _running_instance()
        from meshpool_harness.ui import instance as INST
        try:
            url = url or _wait_for_other()                         # two clicks on the icon: the first copy is still starting
        except OSError as e:                                       # TimeoutError too: never a second app on the same chats
            text = INST.cannot_start_text(e)
            print(text)
            notify("meshpool could not start", text)
            return 1
        if url:
            if not _show_running(url) and not _background_launch():
                open_window(url)
            return 0
    from meshpool_harness.ui import server as SV

    ready = threading.Event()
    box: dict = {}

    def on_ready(port: int):
        if not check:
            try:
                (C.runs_dir() / ".app.json").write_text(json.dumps({"port": port, "pid": os.getpid()}), encoding="utf-8")
            except OSError as e:                      # a full disk: the window opens all the same
                swallowed(e, "ui.desktop.run")
            INST.set_port(port)
        box["port"] = port
        box["httpd"] = SV.HTTPD[0]
        ready.set()

    if not check:
        SV.NATIVE[0] = True
        SV.ON_SHOW.append(show_window)
        SV.ON_QUIT.append(close_window)

    def _serve_target():
        try:
            port = 0 if check else int(os.environ.get("MH_UI_PORT", "8765"))
            box["rc"] = SV.serve(port, open_browser=False, desktop=True, on_ready=on_ready, check=check)
        except BaseException as exc:  # noqa: BLE001
            box["exc"] = exc
            if not check:
                raise
        finally:
            ready.set()

    t = threading.Thread(target=_serve_target, daemon=True)
    t.start()
    try:
        wait_s = max(1.0, deadline - time.monotonic()) if check else 60
        if not ready.wait(wait_s):
            print("The meshpool server did not start. See the lines above.")
            return 1
        if "exc" in box:
            raise box["exc"]
        if "port" not in box:
            print("The meshpool server did not start. See the lines above.")
            return 1
        url = SV.open_url(box["port"])                 # a one-time key: only this window gets the API token
        if check:
            return 0 if _check_server(box["port"], url, deadline) else 1
        QUICK_URL[0] = SV.open_url(box["port"]) + "#quick"
        if os.name == "nt":
            shown = _window_process(url) == "closed"    # blocks until the window closes
        else:
            shown = _native_window(url)                # blocks until the window closes
        if shown:
            SV._shutdown()
            t.join(10)
        else:
            SV.NATIVE[0] = False
            open_window(SV.open_url(box["port"]))       # the first key may be used up by the window that failed
            t.join()
        return 0
    finally:
        if check:
            srv = box.get("httpd")
            if srv is not None and t.is_alive():
                threading.Thread(target=srv.shutdown, daemon=True).start()
            t.join(max(0.5, min(5.0, deadline - time.monotonic())))
        else:
            try:                                      # only its own: a copy started by an update may have written it since
                p = C.runs_dir() / ".app.json"
                if json.loads(p.read_text(encoding="utf-8")).get("pid") == os.getpid():
                    p.unlink()
            except (OSError, ValueError, AttributeError):
                pass
            INST.release()


# ---------- helpers the page calls ------------------------------------------------------------------------------

def has_folder_picker() -> bool:
    """False on a machine with no native folder dialog (e.g. Linux without zenity, browser mode)."""
    return WINDOW[0] is not None or sys.platform == "darwin" or os.name == "nt" or bool(shutil.which("zenity"))


class PickerUnavailable(Exception):
    """The native folder dialog could not open at all (no display, no helper): not the same as the user cancelling."""


def choose_folder(start: str = "") -> str:
    """Native folder picker. Returns '' when cancelled; raises PickerUnavailable when the dialog cannot open (F-05)."""
    start = start if start and Path(start).is_dir() else str(Path.home())
    w = WINDOW[0]
    if w is not None:                          # the app's own window: a native sheet attached to it
        try:
            r = w.create_file_dialog(20, directory=start)
            return str(r[0]) if r else ""
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.desktop.choose_folder")
    try:
        if sys.platform == "darwin":
            q = str(start).replace("\\", "\\\\").replace('"', '\\"')
            script = (f'POSIX path of (choose folder with prompt "Choose a project folder for meshpool" '
                      f'default location (POSIX file "{q}"))')
            r = subprocess.run(["osascript", "-e", "activate", "-e", script], capture_output=True, text=True,
                               encoding="utf-8", errors="replace",
                               timeout=600)
            return r.stdout.strip().rstrip("/") if r.returncode == 0 else ""
        if os.name == "nt":
            # its output is the console's old code page otherwise: a folder with an Arabic name came back as "?????"
            ps = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;Add-Type -AssemblyName System.Windows.Forms;"
                  "$f = New-Object System.Windows.Forms.FolderBrowserDialog;"
                  "$f.Description = 'Choose a project folder for meshpool';"
                  "$f.SelectedPath = $env:MESHPOOL_PICK_START;"
                  "$owner = New-Object System.Windows.Forms.Form -Property @{TopMost = $true};"
                  "if ($f.ShowDialog($owner) -eq 'OK') { Write-Output $f.SelectedPath }")
            r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps], capture_output=True, text=True,
                               encoding="utf-8", errors="replace",
                               timeout=600, creationflags=NO_WINDOW, env=dict(os.environ, MESHPOOL_PICK_START=str(start)))
            return r.stdout.strip()
        if shutil.which("zenity"):
            r = subprocess.run(["zenity", "--file-selection", "--directory", f"--filename={start}/"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
            if r.returncode != 0 and r.stderr.strip() and not r.stdout.strip():     # a cancel prints nothing
                raise PickerUnavailable(r.stderr.strip()[:200])
            return r.stdout.strip()
    except subprocess.TimeoutExpired:
        return ""
    except OSError as e:
        raise PickerUnavailable(str(e)) from None
    return ""


def default_project() -> Path:
    return C.default_projects()       # ~/meshpool projects, or the ~/Meshpool Projects an older install made


def show_in_folder(path: Path) -> None:
    """Show a file or folder in the system file manager (Finder, File Explorer). Only the explicit "Show in ..."
    context-menu item calls this. It selects a file where the system can and never opens the file itself."""
    path = Path(path)
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)] if path.is_file() else ["open", str(path)])
    elif os.name == "nt":
        if path.is_file():
            subprocess.Popen(["explorer", f"/select,{path}"])
        else:
            os.startfile(str(path))  # noqa: S606  a folder: File Explorer
    else:
        subprocess.Popen(["xdg-open", str(path if path.is_dir() else path.parent)], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)


# The Office files "Open in Excel / PowerPoint / Word" may hand to the system, and the app each one belongs to. Nothing
# else is opened this way: an executable, a script or a web page never reaches the system's default app from a card.
OFFICE_APPS = {**dict.fromkeys(("xlsx", "xlsm", "xls", "xlsb", "csv"), "Excel"),
               **dict.fromkeys(("docx", "docm", "doc", "dotx", "rtf"), "Word"),
               **dict.fromkeys(("pptx", "pptm", "ppt", "ppsx", "pps", "potx"), "PowerPoint")}
_MAC_APPS = {"Excel": "Microsoft Excel", "Word": "Microsoft Word", "PowerPoint": "Microsoft PowerPoint"}


def office_app(name: str) -> str:
    """Excel, Word or PowerPoint for a file name, "" for anything else."""
    return OFFICE_APPS.get(Path(str(name)).suffix.lower().lstrip("."), "")


def open_in_office(path: Path) -> str:
    """Open an Office file in the person's own app, on their click. On a Mac it asks for Microsoft's app by name when
    it is installed (a .xlsx would otherwise go to Numbers); elsewhere the system's app for the file type opens it.
    Returns the app's name; ValueError for any other kind of file, or when no app can open it here."""
    path = Path(path)
    app = office_app(path.name)
    if not app:
        raise ValueError("Only Excel, PowerPoint and Word files open in Office from here.")
    if not path.is_file():
        raise ValueError(say("read.gone", f"{path.name} was moved, renamed or deleted.", name=path.name))
    try:
        if sys.platform == "darwin":
            have = any(Path(d, _MAC_APPS[app] + ".app").exists() for d in ("/Applications", str(Path.home() / "Applications")))
            subprocess.Popen(["open", "-a", _MAC_APPS[app], str(path)] if have else ["open", str(path)])
        elif os.name == "nt":
            os.startfile(str(path))  # noqa: S606  the app Windows has for .xlsx, .docx, .pptx
        else:
            subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        why = e.strerror or e
        raise ValueError(say("read.no_app", f"No app here opens {path.suffix} files ({why}). The file is at: {path}", ext=path.suffix,
                             why=why, path=path)) from None
    return app


def reveal(path: Path) -> None:
    """Hand a path to the operating system. Nothing in the app calls this on a normal click any more: files and
    folders open inside Meshpool (ui/files_api.py). Kept for callers that explicitly want the system's own app."""
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    elif os.name == "nt":
        os.startfile(str(path))  # noqa: S606
    else:
        try:
            subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            raise ValueError(f"No file manager is installed here. The folder is {path}") from None


def _cli_path() -> str:
    """The meshpool terminal command shipped with the app. The launcher names it; on Windows it is bin\\meshpool.cmd
    next to the app folder, which also covers a launcher built before the command moved there."""
    cli = os.environ.get("MESHPOOL_CLI", "")
    if os.name == "nt" and not (cli and Path(cli).exists()):
        alt = C.APP.parent / "bin" / "meshpool.cmd"
        if alt.exists():
            return str(alt)
    return cli


def cli_status() -> dict:
    cli = _cli_path()
    if not cli or not Path(cli).exists():
        return {"available": False}
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                cur = winreg.QueryValueEx(k, "Path")[0]
        except OSError:
            cur = ""
        from meshpool_harness import winpath as WP
        d = str(Path(cli).parent)
        # installed only when nothing before bin answers `meshpool` (an install folder with Meshpool.exe would)
        installed = not WP.clashes(cur, d, os.path.isfile)
    else:
        want = os.path.realpath(cli)
        cands = [Path("/usr/local/bin/meshpool"), Path("/opt/homebrew/bin/meshpool"),
                 Path.home() / ".local" / "bin" / "meshpool"]
        hit = next((c for c in cands if c.exists() and os.path.realpath(c) == want), None)
        installed = hit is not None
        # In ~/.local/bin it works only in terminal windows opened after the PATH line was added.
        return {"available": True, "installed": installed, "path": cli,
                "new_window": bool(hit and hit.parent == Path.home() / ".local" / "bin")}
    return {"available": True, "installed": installed, "path": cli}


def ensure_cli() -> None:
    """Make the meshpool terminal command available without asking (the installer usually did it already)."""
    try:
        st = cli_status()
        if sys.platform == "darwin" and not st.get("path", "").startswith(
                ("/Applications/", str(Path.home() / "Applications") + "/")):
            return                             # a copy outside Applications (a download, a build): leave PATH alone
        if st.get("available") and not st.get("installed"):
            install_cli()
    except Exception as _e:  # noqa: BLE001  best effort; Settings shows the button if this did not work
        swallowed(_e, "ui.desktop.ensure_cli")


def install_cli(admin: bool = False) -> dict:
    cli = _cli_path()
    if not cli or not Path(cli).exists():
        raise ValueError("The terminal command is only available in the installed app.")
    if sys.platform == "darwin" and (cli.startswith("/Volumes/") or "/AppTranslocation/" in cli):
        raise ValueError("Drag meshpool to your Applications folder first, open it from there, then try again.")
    if os.name == "nt":
        import ctypes
        import winreg
        from meshpool_harness import winpath as WP
        d = str(Path(cli).parent)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_WRITE) as k:
            try:
                cur, kind = winreg.QueryValueEx(k, "Path")
            except OSError:
                cur, kind = "", winreg.REG_EXPAND_SZ
            # bin first, and no folder before it that answers `meshpool` with Meshpool.exe (winpath.py)
            new = WP.fix(cur, d, os.path.isfile, remove=[str(Path(d).parent)])
            if new != cur:
                winreg.SetValueEx(k, "Path", 0, kind if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ)
                                  else winreg.REG_EXPAND_SZ, new)
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 5000, None)
        return {"ok": True, "message": "Done. Open a new terminal, go to a project folder and type: meshpool"}
    # 1. A folder every terminal already has on its PATH (macOS lists /usr/local/bin in /etc/paths), so the command
    #    works at once, in windows that are already open too.
    for d in (Path("/usr/local/bin"), Path("/opt/homebrew/bin")):
        if d.is_dir() and os.access(d, os.W_OK) and (d != Path("/opt/homebrew/bin") or
                                                     (Path.home() / ".zprofile").exists()):
            _link(d / "meshpool", cli)
            return {"ok": True, "message": "Done. In any terminal window, go to a project folder and type: meshpool"}
    # 2. From the Settings button on a Mac: /usr/local/bin with the administrator password, like other apps do.
    if admin and sys.platform == "darwin":
        q = cli.replace("'", "'\\''")                                  # quoted for the shell...
        sh = f"mkdir -p /usr/local/bin && ln -sf '{q}' /usr/local/bin/meshpool"
        sh = sh.replace("\\", "\\\\").replace('"', '\\"')          # ...then for the AppleScript string
        r = subprocess.run(["osascript", "-e", f'do shell script "{sh}" with administrator privileges'],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0:
            return {"ok": True, "message": "Done. In any terminal window, go to a project folder and type: meshpool"}
    # 3. ~/.local/bin, added to PATH in the shell start-up files; new terminal windows pick it up.
    bindir = Path.home() / ".local" / "bin"
    bindir.mkdir(parents=True, exist_ok=True)
    _link(bindir / "meshpool", cli)
    added = []
    line = 'export PATH="$HOME/.local/bin:$PATH"  # added by meshpool'
    shell = Path(os.environ.get("SHELL") or ("/bin/zsh" if sys.platform == "darwin" else "")).name
    mine = {"zsh": (".zshrc",), "bash": (".bashrc",)}.get(shell, ())       # only the user's own shell's start-up file
    for rc in (Path.home() / n for n in mine):
        txt = rc.read_text(encoding="utf-8", errors="replace") if rc.exists() else ""
        if ".local/bin" not in txt:
            with open(rc, "a", encoding="utf-8") as f:
                f.write(("\n" if txt and not txt.endswith("\n") else "") + line + "\n")
            added.append(rc.name)
    return {"ok": True, "message": "Done. Open a new terminal window, go to a project folder and type: meshpool"
            + (f" (PATH added to {', '.join(added)})" if added else "")}


def _link(link: Path, target: str) -> None:
    if link.exists() or link.is_symlink():
        link.unlink()
    link.symlink_to(target)


# ---------- OS permissions ----------------------------------------------------------------------------------------
# macOS asks per app for screen and input control. The app requests them from inside Meshpool.app, so they are
# granted to "Meshpool" in System Settings and apply to everything the agents run (computer use, browser use, shell).

_PANES = {
    "accessibility": "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
    "screen": "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
    "disk": "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles",
    "automation": "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation",
    "folders": "x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders",
}


def _mac_ax(prompt: bool) -> bool:
    import ctypes
    import ctypes.util
    ax = ctypes.cdll.LoadLibrary(ctypes.util.find_library("ApplicationServices"))
    if not prompt:
        ax.AXIsProcessTrusted.restype = ctypes.c_bool
        return bool(ax.AXIsProcessTrusted())
    cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))
    key = ctypes.c_void_p.in_dll(ax, "kAXTrustedCheckOptionPrompt")
    true = ctypes.c_void_p.in_dll(cf, "kCFBooleanTrue")
    cf.CFDictionaryCreate.restype = ctypes.c_void_p
    cf.CFDictionaryCreate.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p),
                                      ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p]
    keys = (ctypes.c_void_p * 1)(key.value)
    vals = (ctypes.c_void_p * 1)(true.value)
    d = cf.CFDictionaryCreate(None, keys, vals, 1, None, None)
    ax.AXIsProcessTrustedWithOptions.restype = ctypes.c_bool
    ax.AXIsProcessTrustedWithOptions.argtypes = [ctypes.c_void_p]
    return bool(ax.AXIsProcessTrustedWithOptions(d))


def _mac_screen(request: bool) -> bool:
    import ctypes
    import ctypes.util
    cg = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreGraphics"))
    fn = cg.CGRequestScreenCaptureAccess if request else cg.CGPreflightScreenCaptureAccess
    fn.restype = ctypes.c_bool
    return bool(fn())


def _mac_disk() -> bool | None:
    for p in (Path.home() / "Library/Safari/Bookmarks.plist", Path.home() / "Library/Mail",
              Path("/Library/Application Support/com.apple.TCC/TCC.db")):
        if p.exists():
            try:
                if p.is_dir():
                    next(iter(p.iterdir()), None)
                else:
                    with open(p, "rb") as f:
                        f.read(1)
                return True
            except PermissionError:
                return False
            except OSError:
                continue
    return None


def _mac_folders() -> bool | None:
    """List Desktop, Documents and Downloads, which macOS protects: that is what makes macOS ask, once for each, and it
    waits until the person answers. So this runs only when they press Allow, never to read the status (0.0.47: opening
    Settings > Permissions asked for all three and the page said "Loading" for minutes). None: no such folder here."""
    seen = []
    for name in ("Desktop", "Documents", "Downloads"):
        p = Path.home() / name
        if not p.exists():
            continue
        try:
            next(iter(p.iterdir()), None)
            seen.append(True)
        except PermissionError:
            seen.append(False)
    return all(seen) if seen else None


def _folders_file() -> Path:
    return C.home() / "os-permissions.json"


def _folders_known() -> bool | None:
    """The answer from the last time macOS was asked about those folders. None: not asked yet."""
    from meshpool_harness import fsio
    try:
        ok = (fsio.read_json(_folders_file(), {}) or {}).get("folders")
    except Exception as _e:  # noqa: BLE001 - a damaged file: ask again
        swallowed(_e, "ui.desktop._folders_known")
        return None
    return ok if isinstance(ok, bool) else None


def _ask_folders() -> None:
    from meshpool_harness import fsio
    before, ok = _folders_known(), _mac_folders()
    if ok is not None:
        fsio.atomic_write_json(_folders_file(), {"folders": ok})
    if ok is False and before is False:        # macOS asks once: after a no, only System Settings can change it
        subprocess.Popen(["open", _PANES["folders"]])


# Every check runs on a thread of its own and the page waits a moment for it, never longer: a check can hang (macOS
# waiting for an answer, a stuck system service). A check still running is waited for again, not started twice, so
# opening the page many times never piles up threads.
_PROBE_WAIT = 1.0
_ASK_WAIT = 0.5
_PROBES: dict = {}
_PROBE_LOCK = threading.Lock()


def _probe(key: str, fn) -> dict:
    with _PROBE_LOCK:
        p = _PROBES.get(key)
        if p is not None and not p["done"].is_set():
            return p
        p = _PROBES[key] = {"done": threading.Event(), "ok": None, "failed": False}

    def work():
        try:
            p["ok"] = fn()
        except Exception as _e:  # noqa: BLE001 - the row says it could not check
            p["failed"] = True
            swallowed(_e, "ui.desktop._probe." + key)
        finally:
            p["done"].set()
    try:
        threading.Thread(target=work, name="permission-" + key, daemon=True).start()
    except RuntimeError as _e:                 # no thread left to start
        p["failed"] = True
        p["done"].set()
        swallowed(_e, "ui.desktop._probe." + key)
    return p


def _busy(key: str) -> bool:
    p = _PROBES.get(key)
    return p is not None and not p["done"].is_set()


def _check(fns: dict) -> dict:
    """{id: {"ok", "state"}} for each check. They run side by side, so a slow one takes nothing from the others."""
    import time
    probes, out = {k: _probe(k, fn) for k, fn in fns.items()}, {}
    end = time.monotonic() + _PROBE_WAIT
    for k, p in probes.items():
        if not p["done"].wait(max(0.0, end - time.monotonic())) or p["failed"]:
            out[k] = {"ok": None, "state": "failed"}
        else:
            out[k] = {"ok": p["ok"], "state": {True: "allowed", False: "denied"}.get(p["ok"], "unknown")}
    return out


def _folders_status() -> dict:
    """Read from what is remembered. Never touches the folders themselves."""
    ok = _folders_known()
    if _busy("ask-folders"):
        return {"ok": ok, "state": "asking"}
    if (_PROBES.get("ask-folders") or {}).get("failed"):
        return {"ok": None, "state": "failed"}
    return {"ok": ok, "state": {True: "allowed_before", False: "denied"}.get(ok, "not_asked")}


def _mac_notify(title: str, body: str) -> bool:
    """Post a macOS notification in Meshpool's own name: from Meshpool.app's process (the launcher runs Python inside
    the app, so the main bundle is Meshpool.app) through Foundation's notification centre. False when this process is
    not Meshpool.app (a source checkout, the terminal app, a helper process): nothing is shown then.

    It used to run `osascript -e 'display notification ...'`. macOS files those under the scripting app, not Meshpool,
    so every "Done: ..." with the reply text arrived as another app's notification (users saw TextEdit or Script
    Editor), clicking it opened that app, and Meshpool's own notification setting could not turn them off."""
    try:
        from Foundation import NSBundle, NSUserNotification, NSUserNotificationCenter
    except Exception:  # noqa: BLE001 - no PyObjC: not the packaged app
        return False
    from meshpool_harness.autoupdate import MAC_BUNDLE_ID
    bundle = NSBundle.mainBundle()
    if not bundle or str(bundle.bundleIdentifier() or "") != MAC_BUNDLE_ID:
        return False

    def post():
        # Each chat calls this from its own thread when a long turn ends, an approval or a question comes up. The
        # notification centre is AppKit-side and not safe off the main thread: with two or more chats, two threads
        # posted at once and the app died with no Python error (a native crash). It now runs on the main thread,
        # one at a time, in its own autorelease pool.
        with _MAC_NOTE_LOCK:
            try:
                import objc
                pool = objc.autorelease_pool()
            except Exception:  # noqa: BLE001
                import contextlib
                pool = contextlib.nullcontext()
            with pool:
                try:                               # an exception here must never reach the run loop
                    center = NSUserNotificationCenter.defaultUserNotificationCenter()
                    if center is None:
                        return
                    n = NSUserNotification.alloc().init()
                    n.setTitle_(title)
                    if body:
                        n.setInformativeText_(body)
                    center.deliverNotification_(n)
                except Exception as e:  # noqa: BLE001
                    print(f"Notification failed: {type(e).__name__}: {e}")

    return _on_main_thread(post)


def _on_main_thread(fn) -> bool:
    """Run fn on the Cocoa main thread: at once when this is it, else queued on its run loop and returned from
    straight away. notify() is called from agent threads (an approval, a question, a finished task), and touching
    Foundation's notification centre or AppKit off the main thread can crash the app natively. False when nothing
    could take it."""
    main = threading.current_thread() is threading.main_thread()   # pywebview runs Cocoa's loop on Python's main thread
    try:
        from Foundation import NSThread
        main = main and bool(NSThread.isMainThread())
    except Exception:  # noqa: BLE001, S110 - no NSThread: Python's answer stands
        pass
    if main:
        fn()
        return True
    try:
        from PyObjCTools import AppHelper           # pyobjc-framework-Cocoa, which pywebview needs on macOS
        AppHelper.callAfter(fn)
        return True
    except Exception:  # noqa: BLE001, S110 - best effort: cleanup or a log that must never raise
        pass
    try:
        from Foundation import NSOperationQueue
        NSOperationQueue.mainQueue().addOperationWithBlock_(fn)
        return True
    except Exception:  # noqa: BLE001
        return False


_MAC_NOTE_LOCK = threading.Lock()


WIN_AUMID = "Meshpool.Desktop"          # the app window's AppUserModelID (SetCurrentProcessExplicitAppUserModelID)
WIN_AUMID_KEY = "Software\\Classes\\AppUserModelId\\" + WIN_AUMID   # HKCU; also in installer.nsi
_POWERSHELL_AUMID = "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe"


def _win_register_aumid() -> bool:
    """Register Meshpool's AppUserModelID for the current user, so a toast sent with it shows as "Meshpool" with its
    icon and has its own switch in Settings > Notifications. Toasts used to be sent with PowerShell's ID, so every
    "Done: ..." showed as "Windows PowerShell" and clicking it opened PowerShell. An unregistered ID makes Windows drop
    the toast without an error, so this returns False on any failure and the caller keeps PowerShell's ID then.
    HKCU only (no admin); the installer writes the same key and the uninstaller removes it."""
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, WIN_AUMID_KEY) as k:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "meshpool")
            ico = C.APP.parent / "Meshpool.ico"
            if ico.is_file():
                winreg.SetValueEx(k, "IconUri", 0, winreg.REG_SZ, str(ico))
        return True
    except Exception:  # noqa: BLE001
        return False


def notify(title: str, body: str = "") -> None:
    """A desktop notification (best effort; never raises). macOS: only in Meshpool.app's own name (_mac_notify)."""
    title, body = (title or "meshpool")[:120], (body or "")[:240]
    try:
        if sys.platform == "darwin":
            _mac_notify(title, body)
        elif os.name == "nt":
            sender = WIN_AUMID if _win_register_aumid() else _POWERSHELL_AUMID
            ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
                  "$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
                  "$x = $t.GetElementsByTagName('text'); $x.Item(0).AppendChild($t.CreateTextNode($env:MP_T)) > $null;"
                  "$x.Item(1).AppendChild($t.CreateTextNode($env:MP_B)) > $null;"
                  "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:MP_ID).Show("
                  "[Windows.UI.Notifications.ToastNotification]::new($t))")
            subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                             env=dict(os.environ, MP_T=title, MP_B=body, MP_ID=sender), stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, creationflags=0x08000000)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.desktop.notify")


def permissions() -> dict:
    """What the system lets meshpool do, one row each. Only reads: it never makes the system ask, and always answers
    within about a second. "asking" is true while a question from Allow still waits for an answer."""
    rows = []
    asking = any(_busy(k) for k in list(_PROBES) if k.startswith("ask-"))     # before the rows, which may be newer
    if sys.platform == "darwin":
        got = _check({"accessibility": lambda: _mac_ax(False), "screen": lambda: _mac_screen(False), "disk": _mac_disk})
        rows = [
            {"id": "folders", "name": "Desktop, Documents and Downloads", **_folders_status(),
             "why": "Lets agents read and save files in these folders. macOS asks once for each."},
            {"id": "notifications", "name": "Notifications", "ok": None,
             "why": "Tells you when a long task or a scheduled task finishes, or needs your approval."},
            {"id": "accessibility", "name": "Accessibility", **got["accessibility"],
             "why": "Lets computer use click, type and use the keyboard in other apps."},
            {"id": "screen", "name": "Screen Recording", **got["screen"],
             "why": "Lets computer use see the screen. macOS asks you to reopen meshpool after you allow it."},
            {"id": "disk", "name": "Full Disk Access", **got["disk"],
             "why": "Optional. Lets agents read files in protected places such as Mail, Messages and other apps' data."},
            {"id": "automation", "name": "Automation", "ok": None,
             "why": "macOS asks the first time an agent controls another app (for example Finder or Chrome). Allow it then."},
        ]
        note = "meshpool asks macOS for these in its own name, so they appear as meshpool in System Settings."
    elif os.name == "nt":
        from meshpool_harness.config import find_bash
        rows = [{"id": "shell", "name": "Bash shell", **_check({"shell": lambda: bool(find_bash())})["shell"],
                 "why": "Agents run commands with Git Bash. Install Git for Windows (git-scm.com) if this is off; "
                        "without it they use the Windows command prompt."}]
        note = ("Windows does not need extra permissions: agents run commands and control apps as you. "
                "Windows may ask to allow network access the first time a tool listens on a port.")
    else:
        note = ""
    return {"platform": sys.platform, "rows": rows, "note": note, "asking": asking}


def request_permission(pid: str) -> dict:
    """Allow was pressed. macOS may wait for an answer as long as it likes, so the question runs on its own and this
    returns the rows as they are now; the page asks again until "asking" is false."""
    if sys.platform != "darwin":
        if pid in ("notifications", "all"):
            notify("meshpool notifications are on", "You will hear from meshpool when long tasks finish.")
        return permissions()
    if pid == "all":                                  # ask for everything macOS lets an app request in one go
        def ask_all():
            for one in ("folders", "notifications", "accessibility", "screen"):
                _probe("ask-" + one, lambda one=one: _ask(one))["done"].wait()
        p = _probe("ask-all", ask_all)
    elif pid in _PANES or pid == "notifications":
        p = _probe("ask-" + pid, lambda: _ask(pid))
    else:
        return permissions()
    p["done"].wait(_ASK_WAIT)
    return permissions()


def _ask(pid: str) -> None:
    try:
        if pid == "folders":
            _ask_folders()
        elif pid == "notifications":
            notify("meshpool notifications are on", "You will hear from meshpool when long tasks finish.")
        elif pid == "accessibility":
            if not _mac_ax(True):
                subprocess.Popen(["open", _PANES["accessibility"]])
        elif pid == "screen":
            if not _mac_screen(True):
                subprocess.Popen(["open", _PANES["screen"]])
        elif pid in _PANES:
            subprocess.Popen(["open", _PANES[pid]])
    except Exception:
        if pid in _PANES:
            subprocess.Popen(["open", _PANES[pid]])
        raise
