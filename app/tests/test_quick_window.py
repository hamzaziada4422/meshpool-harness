"""The quick window (swarm item G3), the part outside the page. The page's half is test_quick_ui.py.

A global shortcut opens a small window over other apps. The design these tests hold to:

THE PAGE is the app's own page at /#quick (the hash survives a reload, a query would not: server.BOOT_PAGE), so replies,
approvals, files, Arabic and the microphone of G2 are the same code. Nothing here builds a second chat.

ui/quick_system.py  the only place that talks to the operating system. Everything else is tested without one.
  pick(platform=None) -> Mac(api) | Win(api) | NoSystem(); .can says whether a shortcut that works in other apps is possible,
                         .reason ("linux") why not. Linux: no (Wayland gives no app such a key, the download has no window kit).
  codes(keys, platform) -> (modifiers, key) as RegisterHotKey and RegisterEventHotKey want them. keys is "Ctrl+Alt+M", the same
                         text on every system (Ctrl, Alt, Shift, Cmd; Alt is Option on a Mac).
  refuse(keys, platform) -> "" | "bare" (would take a letter away from every app) | "system" (the system's own, Alt+Tab, Cmd+Q)
  .bind(keys, press) -> "" | "taken" | "bare" | "system"; .unbind(); .picture() -> PNG bytes, or None when cancelled;
  .selection() -> str; both raise Need("screen" | "accessibility") when macOS has not allowed it. No polling, no key logging:
  only the systems' own calls for one key.
  copied(clip, press_copy, wait) -> the selected text by way of the clipboard, which is put back whatever happens. Nothing
                         selected is "", never what the person had copied before (a password, for one).
  api is the thin layer over ctypes and pyobjc (both bundled): register(mods, key, press), unregister(), picture(),
  selection(), and on a Mac also system_keys(), may_see_screen(), may_read_apps().

ui/quick.py  what the shortcut does. Quick(system, window, home), kept in CURRENT[0]:
  start(), press(), hide(), open(), picture(), selection(), set(keys), turn(on), told(), state(), stop()
  place(screens, pointer, size) -> (x, y, w, h) on the screen the pointer is on, inside it.
  window: show(x, y, w, h), hide(), visible(), focused(), screens(), pointer(), raise_main().
  state() = {"can", "reason", "on", "keys", "taken", "told"}. Kept in home/quick.json, not a setting of MH_.
  On from the start with Ctrl+Alt+M, if it is free. Not Alt+Space, Ctrl+Space, Ctrl+Shift or Alt+Shift: they change the
  keyboard language or open the window's menu, and other assistants hold the first.

ui/quick_window.py  attach(webview, url, main=None) makes the hidden window. Closing it hides it (what was typed stays);
  closing the main window ends it, or the app would run on with nothing to see. Its title is not "meshpool": desktop.py finds
  the main window on Windows by that title.

ui/quick_api.py  GET /api/quick -> state(). POST {"action": ...} -> hide | open | told -> {"ok": true}; set (keys) and turn (on)
  -> state(), with "error": "taken" | "bare" | "system" when the old key was kept; picture -> {"name", "mime", "data"} |
  {"cancelled": true} | {"need": "screen"}; selection -> {"text"} | {"need": "accessibility"}. A failure is {"error": "failed"}.

No Mac and no Windows here: the systems are fakes. What must be tried on real ones is in the item's result."""
from __future__ import annotations

import base64
import importlib
import json
import re
import sys
import types
from pathlib import Path
from urllib.parse import urlparse

import pytest

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40
ONE = [(0, 0, 1440, 900)]
KEYS = "Ctrl+Alt+M"


def _mod(name: str):
    try:
        return importlib.import_module("meshpool_harness.ui." + name)
    except ModuleNotFoundError as e:
        pytest.fail(f"no quick window: {e}")


class System:
    """A computer whose other apps hold `held`."""
    can, reason = True, ""

    def __init__(self, held=()):
        self.held, self.bound, self.press, self.log = set(held), "", None, []
        self.shot, self.text, self.need = PNG, "the selected words", ""

    def bind(self, keys, press):
        self.log.append(("bind", keys))
        if keys in self.held:
            return "taken"
        self.bound, self.press = keys, press
        return ""

    def unbind(self):
        self.bound, self.press = "", None

    def _do(self, what, answer):
        self.log.append((what,))
        if self.need:
            raise _mod("quick_system").Need(self.need)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def picture(self):
        return self._do("picture", self.shot)

    def selection(self):
        return self._do("selection", self.text)


class Window:
    def __init__(self, log, screens=ONE, pointer=(100, 100)):
        self.log, self.at, self.seen, self.front, self.scr, self.ptr = log, None, False, False, screens, pointer

    def show(self, x, y, w, h):
        self.log.append(("show",))
        self.at, self.seen, self.front = (x, y, w, h), True, True

    def hide(self):
        self.log.append(("hide",))
        self.seen = self.front = False

    def visible(self):
        return self.seen

    def focused(self):
        return self.front

    def screens(self):
        return self.scr

    def pointer(self):
        return self.ptr

    def raise_main(self):
        self.log.append(("main",))


def _make(tmp_path, held=(), **kw):
    Q = _mod("quick")
    s = System(held)
    w = Window(s.log, **kw)
    q = Q.Quick(s, w, tmp_path)
    q.start()
    return q, s, w


@pytest.fixture
def quick(tmp_path):
    return _make(tmp_path)


@pytest.fixture
def api(quick, monkeypatch):
    monkeypatch.setattr(_mod("quick"), "CURRENT", [quick[0]])
    from meshpool_harness.ui import routes_extra as RX

    def call(body=None):
        return RX.handle("GET" if body is None else "POST", urlparse("/api/quick"), json.dumps(body or {}).encode())[:2]
    return call


# ---------- the shortcut ------------------------------------------------------------------------------------------

def test_it_is_on_from_the_start_and_the_shortcut_opens_and_shuts_it(quick):
    q, s, w = quick
    assert s.bound == KEYS and not w.seen
    s.press()
    assert w.seen
    s.press()
    assert not w.seen


def test_the_shortcut_brings_back_a_window_that_lies_behind_the_cursor_and_does_not_move_it(quick):
    q, s, w = quick
    s.press()
    at, w.front, w.ptr = w.at, False, (1400, 850)          # the person clicked in another app
    s.press()
    assert w.seen and w.front and w.at == at


def test_nothing_but_the_person_shows_the_window(quick):
    q, s, w = quick
    s.press()
    q.hide()
    s.log.clear()
    q.state(), q.told(), q.turn(True)
    assert ("show",) not in s.log and not w.seen


def test_a_key_of_another_app_is_left_alone_and_said(tmp_path):
    q, s, w = _make(tmp_path, held={KEYS})
    assert s.bound == "" and q.state()["taken"] is True and q.state()["keys"] == KEYS


def test_a_new_key_that_is_taken_keeps_the_old_one(quick, tmp_path):
    q, s, w = quick
    s.held.add("Ctrl+Alt+K")
    st = q.set("Ctrl+Alt+K")
    assert st["error"] == "taken" and st["keys"] == KEYS and s.bound == KEYS
    assert "error" not in q.state()
    st = q.set("Ctrl+Alt+J")
    assert "error" not in st and st["keys"] == "Ctrl+Alt+J" == s.bound
    again, s2, _ = _make(tmp_path)
    assert s2.bound == "Ctrl+Alt+J"


def test_switched_off_stays_off_after_a_restart(quick, tmp_path):
    q, s, w = quick
    assert q.turn(False)["on"] is False and s.bound == ""
    again, s2, _ = _make(tmp_path)
    assert s2.bound == "" and again.state()["on"] is False and ("bind", KEYS) not in s2.log
    assert again.turn(True)["on"] is True and s2.bound == KEYS


def test_a_damaged_file_is_the_same_as_none(tmp_path):
    (tmp_path / "quick.json").write_text('{"keys": 5, "on"', encoding="utf-8")
    q, s, w = _make(tmp_path)
    assert s.bound == KEYS


def test_it_is_explained_once(quick, tmp_path):
    q, s, w = quick
    assert q.state()["told"] is False
    q.told()
    assert _make(tmp_path)[0].state()["told"] is True


def test_using_the_shortcut_counts_as_knowing_it(quick):
    q, s, w = quick
    s.press()
    assert q.state()["told"] is True


@pytest.mark.parametrize("platform,want", [("win32", (0x4000 | 0x2 | 0x1, 0x4D)), ("darwin", (0x1000 | 0x800, 46))])
def test_the_codes_each_system_wants(platform, want):
    assert _mod("quick_system").codes(KEYS, platform) == want


@pytest.mark.parametrize("platform,keys,why", [
    ("win32", "M", "bare"), ("win32", "Shift+M", "bare"), ("darwin", "Shift+M", "bare"),
    ("win32", "Alt+Tab", "system"), ("win32", "Alt+F4", "system"), ("win32", "Alt+Space", "system"), ("win32", "Ctrl+C", "system"),
    ("darwin", "Cmd+Q", "system"), ("darwin", "Cmd+C", "system"), ("darwin", "Cmd+Space", "system"),
    ("win32", KEYS, ""), ("darwin", KEYS, ""), ("darwin", "Cmd+Shift+J", ""), ("win32", "Ctrl+Shift+F9", "")])
def test_keys_every_app_needs_are_refused(platform, keys, why):
    assert _mod("quick_system").refuse(keys, platform) == why


class Api:
    """The thin layer over the system, for both: `status` is what registering answers."""
    def __init__(self, status, **kw):
        self.status, self.calls = status, []
        self.see, self.read, self.own = kw.get("see", True), kw.get("read", True), kw.get("own", set())

    def register(self, mods, key, press):
        self.calls.append((mods, key))
        return self.status

    def unregister(self):
        self.calls.append("off")

    def system_keys(self):
        return self.own

    def may_see_screen(self):
        return self.see

    def may_read_apps(self):
        return self.read

    def picture(self):
        self.calls.append("picture")
        return PNG

    def selection(self):
        self.calls.append("selection")
        return "words"


def test_windows_says_taken_when_registering_fails():
    S = _mod("quick_system")
    assert S.Win(Api(True)).bind(KEYS, lambda: None) == ""
    assert S.Win(Api(False)).bind(KEYS, lambda: None) == "taken"
    assert S.Win(Api(True)).picture() == PNG and S.Win(Api(True)).selection() == "words"


def test_a_mac_says_taken_for_a_held_key_and_for_its_own():
    S = _mod("quick_system")
    assert S.Mac(Api(0)).bind(KEYS, lambda: None) == ""
    assert S.Mac(Api(-9878)).bind(KEYS, lambda: None) == "taken"          # eventHotKeyExistsErr
    held = Api(0, own={S.codes(KEYS, "darwin")})
    assert S.Mac(held).bind(KEYS, lambda: None) == "taken" and not held.calls


def test_a_mac_without_permission_takes_nothing():
    S = _mod("quick_system")
    a = Api(0, see=False, read=False)
    for what, need in (("picture", "screen"), ("selection", "accessibility")):
        with pytest.raises(S.Need) as e:
            getattr(S.Mac(a), what)()
        assert e.value.what == need
    assert a.calls == []


def test_linux_says_it_cannot(tmp_path):
    S, Q = _mod("quick_system"), _mod("quick")
    s = S.pick("linux")
    assert s.can is False and s.reason == "linux"
    q = Q.Quick(s, None, tmp_path)
    q.start()
    assert q.state()["can"] is False and q.state()["reason"] == "linux"


# ---------- where it opens ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("screens,pointer,on", [
    (ONE, (10, 10), 0), ([(0, 0, 1440, 900), (1440, 0, 1920, 1080)], (2000, 500), 1),
    ([(0, 0, 1440, 900), (-1920, -200, 1920, 1080)], (-5, -100), 1),       # a second screen to the left and higher
    ([(0, 0, 1440, 900), (0, -1080, 1920, 1080)], (700, -1), 1), (ONE, (9999, 9999), 0), ([(0, 0, 500, 350)], (5, 5), 0)])
def test_it_opens_inside_the_screen_the_pointer_is_on(screens, pointer, on):
    Q = _mod("quick")
    x, y, w, h = Q.place(screens, pointer, Q.SIZE)
    sx, sy, sw, sh = screens[on]
    assert sx <= x and sy <= y and x + w <= sx + sw and y + h <= sy + sh and w > 0 and h > 0


# ---------- a picture, the selected text --------------------------------------------------------------------------

def test_nothing_is_taken_until_it_is_asked_for(quick):
    q, s, w = quick
    s.press(), s.press(), s.press()
    assert not {("picture",), ("selection",)} & set(s.log)


@pytest.mark.parametrize("what", ["picture", "selection"])
def test_the_window_is_out_of_the_way_and_comes_back_where_it_was(quick, what):
    q, s, w = quick
    s.press()
    at = w.at
    s.log.clear()
    assert getattr(q, what)()
    assert s.log == [("hide",), (what,), ("show",)] and w.at == at


@pytest.mark.parametrize("answer", [None, OSError("no screen")])
def test_it_comes_back_after_a_cancel_and_after_a_failure(quick, answer):
    q, s, w = quick
    s.press()
    s.shot = answer
    try:
        assert q.picture() is None
    except OSError:
        pass
    assert w.seen


class Clip:
    def __init__(self, text, gives=None):
        self.text_, self.gives, self.n, self.back = text, gives, 0, []

    def stamp(self):
        return self.n

    def save(self):
        return ("kept", self.text_)

    def restore(self, kept):
        self.back.append(kept)
        self.text_ = kept[1]

    def text(self):
        return self.text_

    def copy(self):
        if isinstance(self.gives, Exception):
            raise self.gives
        if self.gives is not None:
            self.text_, self.n = self.gives, self.n + 1


def test_the_clipboard_is_as_it_was():
    S = _mod("quick_system")
    c = Clip("my password", "النص المحدد")
    assert S.copied(c, c.copy, wait=0.2) == "النص المحدد" and c.text() == "my password"
    c = Clip("my password", OSError("no"))
    with pytest.raises(OSError):
        S.copied(c, c.copy, wait=0.2)
    assert c.text() == "my password"


def test_nothing_selected_is_never_what_was_copied_before():
    S = _mod("quick_system")
    c = Clip("my password")
    assert S.copied(c, c.copy, wait=0.2) == ""


# ---------- what the page asks ------------------------------------------------------------------------------------

def test_the_page_can_ask_for_everything(api, quick):
    q, s, w = quick
    code, st = api()
    assert code == 200 and {k: st[k] for k in ("can", "on", "keys", "taken", "told")} == {"can": True, "on": True, "keys": KEYS, "taken": False, "told": False}
    s.press()
    code, r = api({"action": "picture"})
    assert code == 200 and base64.b64decode(r["data"]) == PNG and r["mime"] == "image/png" and r["name"].endswith(".png")
    assert api({"action": "selection"}) == (200, {"text": "the selected words"})
    assert api({"action": "hide"}) == (200, {"ok": True}) and not w.seen
    s.press()
    s.log.clear()
    assert api({"action": "open"}) == (200, {"ok": True}) and s.log == [("hide",), ("main",)]
    assert api({"action": "set", "keys": "Ctrl+Alt+J"})[1]["keys"] == "Ctrl+Alt+J"
    assert api({"action": "turn", "on": False})[1]["on"] is False
    assert api({"action": "told"}) == (200, {"ok": True})


def test_the_page_hears_what_is_missing(api, quick):
    q, s, w = quick
    s.press()
    s.need = "screen"
    assert api({"action": "picture"}) == (200, {"need": "screen"}) and w.seen
    s.need = "accessibility"
    assert api({"action": "selection"}) == (200, {"need": "accessibility"}) and w.seen
    s.need, s.shot = "", None
    assert api({"action": "picture"}) == (200, {"cancelled": True})
    s.shot = OSError("/secret/path")
    code, r = api({"action": "picture"})
    assert r == {"error": "failed"} and w.seen
    assert api({"action": "nonsense"})[0] == 400


def test_the_app_in_a_browser_has_no_quick_window_and_says_so(monkeypatch):
    monkeypatch.setattr(_mod("quick"), "CURRENT", [None])
    from meshpool_harness.ui import routes_extra as RX, server as SV
    code, st = RX.handle("GET", urlparse("/api/quick"), b"")[:2]
    assert code == 200 and st["can"] is False and st["reason"]
    assert "/api/quick" in SV.EXTRA_PREFIXES


# ---------- the native window -------------------------------------------------------------------------------------

class Event:
    def __init__(self):
        self.fns = []

    def __iadd__(self, fn):
        self.fns.append(fn)
        return self

    def set(self):
        return any([fn() is False for fn in self.fns])          # pywebview: a False answer keeps the window open


class View:
    def __init__(self, title, url, **kw):
        self.title, self.url, self.kw, self.did, self.ran = title, url, kw, [], []
        self.events = types.SimpleNamespace(closing=Event(), closed=Event(), loaded=Event(), shown=Event())

    def __getattr__(self, name):
        if name not in ("show", "hide", "destroy", "move", "resize", "restore"):
            raise AttributeError(name)
        return lambda *a: self.did.append(name)

    def run_js(self, script):
        self.ran.append(script)


def test_closing_the_small_window_hides_it_and_closing_the_app_ends_it():
    QW = _mod("quick_window")
    main = View("meshpool", "http://x/")
    w = QW.attach(types.SimpleNamespace(create_window=lambda t, u, **k: View(t, u, **k)), "http://x/?k=1#quick", main)
    assert w.kw["hidden"] is True and w.kw["on_top"] is True and w.url.endswith("#quick")
    assert w.title != "meshpool", "desktop._focus_windows finds the main window by this title"
    assert w.events.closing.set() is True and w.did == ["hide"]
    main.events.closed.set()
    assert w.did[-1] == "destroy" and w.events.closing.set() is False


def test_a_file_dropped_on_either_window_brings_its_path(monkeypatch):
    """The paths of dropped files are kept in one place for all windows: with two of them both pages hear the path."""
    import time
    from meshpool_harness.ui import desktop as D
    state = {"paths": [], "num_listeners": 0}
    monkeypatch.setitem(sys.modules, "webview", types.ModuleType("webview"))
    monkeypatch.setitem(sys.modules, "webview.dom", types.SimpleNamespace(_dnd_state=state))
    a, b = View("meshpool", ""), View("quick", "")
    D._drop_paths(a)
    D._drop_paths(b)
    state["paths"] += [("report.pdf", "/home/me/report.pdf")]
    end = time.time() + 3
    while time.time() < end and not (a.ran and b.ran):
        time.sleep(0.02)
    assert a.ran and b.ran, f"main window heard {len(a.ran)}, quick window heard {len(b.ran)}"


# ---------- the window on Windows and on a Mac, with a computer made of a list ----------------------------------------------

class User32:
    """The windows of a computer, the one on top first: {"h", "title", "ex"}. Hiding the active one makes Windows choose
    meshpool's own main window, which is what must not happen."""
    def __init__(self, rows, front):
        self.rows, self.front, self.shown, self.pos = rows, front, {r["h"] for r in rows if not r.get("hidden")}, None

    def FindWindowW(self, _, title):
        return next((r["h"] for r in self.rows if r["title"] == title), None)

    def GetTopWindow(self, _):
        return self.rows[0]["h"]

    def GetWindow(self, h, _):
        i = [r["h"] for r in self.rows].index(h) + 1
        return self.rows[i]["h"] if i < len(self.rows) else None

    def _row(self, h):
        return next(r for r in self.rows if r["h"] == h)

    def GetWindowLongW(self, h, _):
        return self._row(h).get("ex", 0)

    def GetWindowTextLengthW(self, h):
        return len(self._row(h)["title"])

    def IsWindowVisible(self, h):
        return h in self.shown

    def IsIconic(self, h):
        return False

    def GetForegroundWindow(self):
        return self.front

    def SetForegroundWindow(self, h):
        self.front = h

    def SetWindowPos(self, h, after, x, y, w, hh, flags):
        assert flags & 0x10, "it must not take the keyboard before it is shown"
        self.pos = (x, y, w, hh)

    def ShowWindow(self, h, how):
        if how:
            self.shown.add(h)
        else:
            self.shown.discard(h)
            self.front = 1 if self.front == h else self.front


@pytest.fixture
def windows(monkeypatch):
    import contextlib
    W, TITLE = _mod("quick_win"), _mod("quick_window").TITLE
    u = User32([{"h": 9, "title": TITLE, "ex": 8, "hidden": True}, {"h": 8, "title": "Taskbar", "ex": 8}, {"h": 7, "title": ""},
                {"h": 5, "title": "Report - Word"}, {"h": 1, "title": "meshpool"}], front=5)
    monkeypatch.setattr(W, "_user", lambda: u)
    monkeypatch.setattr(W, "_pixels", lambda how: contextlib.nullcontext())
    monkeypatch.setattr(W, "_cloaked", lambda h: False)
    return W.Window(lambda: u.SetForegroundWindow(1)), u


def test_windows_gives_the_keyboard_back_to_the_app_the_person_was_in(windows):
    w, u = windows
    assert not w.visible()
    w.show(10, 20, 640, 480)
    assert w.visible() and w.focused() and u.pos == (10, 20, 640, 480)
    w.hide()
    assert not w.visible() and u.front == 5
    w.show(10, 20, 640, 480)
    u.front = 5                                          # the person went on in Word: hiding it later changes nothing there
    w.hide()
    assert u.front == 5


def test_windows_open_in_meshpool_brings_the_main_window(windows, tmp_path):
    w, u = windows
    q = _mod("quick").Quick(System(), w, tmp_path)
    w.screens, w.pointer, w.rect = lambda: ONE, lambda: (1, 1), lambda: None
    q.start()
    q.press()
    q.open()
    assert u.front == 1 and not w.visible()


def test_a_mac_gives_the_keyboard_back_to_the_app_the_person_was_in(monkeypatch):
    M, log = _mod("quick_mac"), []
    app = types.SimpleNamespace(isActive=lambda: app.active, activateIgnoringOtherApps_=lambda v: log.append("meshpool"), active=True)
    kit = types.SimpleNamespace(NSApplication=types.SimpleNamespace(sharedApplication=lambda: app), NSMakeRect=lambda *a: a,
                                NSWindowCollectionBehaviorMoveToActiveSpace=2, NSWindowCollectionBehaviorFullScreenAuxiliary=256,
                                NSApplicationActivateIgnoringOtherApps=2)
    monkeypatch.setitem(sys.modules, "AppKit", kit)
    monkeypatch.setattr(M, "on_main", lambda fn, wait=5: fn())
    monkeypatch.setattr(M, "front_app", lambda: types.SimpleNamespace(activateWithOptions_=lambda o: log.append("Pages")))
    ns = types.SimpleNamespace(setCollectionBehavior_=lambda b: None, setFrame_display_=lambda f, d: log.append(f), contentView=lambda: None,
                               makeKeyAndOrderFront_=lambda s: log.append("front"), makeFirstResponder_=lambda v: None, orderOut_=lambda s: log.append("out"))
    w = M.Window(lambda: log.append("main"))
    w.win = types.SimpleNamespace(native=ns)
    w.show(1, 2, 3, 4)
    assert log == [(1, 2, 3, 4), "front", "meshpool"]
    log.clear()
    w.hide()
    assert log == ["out", "Pages"]
    log.clear()
    w.give_back = False                                  # Open in meshpool: no other app comes up in between
    w.hide()
    app.active = False                                   # the person is in another app already
    w.hide()
    assert log == ["out", "out"]


def test_the_quick_window_ends_with_the_app_when_macos_asks_both():
    """Cmd+Q asks every window. The small one hides when it is closed, which must not be a no to quitting."""
    QW = _mod("quick_window")
    main = View("meshpool", "")
    w = QW.attach(types.SimpleNamespace(create_window=lambda t, u, **k: View(t, u, **k)), "x#quick", main)
    assert main.events.closing.set() is False and w.events.closing.set() is False


class Webview(types.ModuleType):
    """pywebview's part in it: windows, and a loop that ends when the person closes the main one."""
    def __init__(self, until):
        super().__init__("webview")
        self.settings, self.made, self.until = {}, [], until

    def create_window(self, title, url, **kw):
        import threading
        w = View(title, url, **kw)
        for name in ("loaded", "shown", "closed"):
            e = getattr(w.events, name)
            e.flag = threading.Event()
            e.wait, e.is_set = e.flag.wait, e.flag.is_set
        w.events.shown.flag.set(), w.events.loaded.flag.set()
        self.made.append(w)
        return w

    def start(self, **kw):
        import time
        end = time.time() + 5
        while time.time() < end and not self.until(self):
            time.sleep(0.02)
        self.made[0].events.closed.flag.set()


def test_the_window_process_of_windows_makes_both(monkeypatch, tmp_path):
    from meshpool_harness.ui import window as WN
    web = Webview(lambda w: len(w.made) == 2)
    monkeypatch.setitem(sys.modules, "webview", web)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.setenv("MESHPOOL_QUICK_URL", "http://127.0.0.1:1/?k=once#quick")
    assert WN.main(["http://127.0.0.1:1/"]) == 0
    assert [w.title for w in web.made] == ["meshpool", _mod("quick_window").TITLE] and web.made[1].url.endswith("#quick")
    import os
    assert "MESHPOOL_QUICK_URL" not in os.environ, "its one-time key would reach every process started from here"


def test_the_mac_app_makes_it_and_takes_the_key(monkeypatch, tmp_path):
    from meshpool_harness.ui import desktop as D
    s, QS = System(), _mod("quick_system")
    s.platform = "darwin"
    monkeypatch.setattr(QS, "pick", lambda platform=None: s)
    monkeypatch.setattr(D.C, "home", lambda: tmp_path)
    monkeypatch.setattr(D, "QUICK_URL", ["http://x/#quick"])
    monkeypatch.setattr(_mod("quick"), "CURRENT", [None])
    web = Webview(None)
    main = web.create_window("meshpool", "http://x/")
    D._quick_window(web, main, True)
    q = QS.until(lambda: _mod("quick").CURRENT[0], 3)
    assert QS.until(lambda: q.window.win, 3) is web.made[1] and s.bound == KEYS and web.made[1].kw["background_color"] == "#141415"
    main.events.closed.flag.set()


def test_switched_off_it_costs_no_window(tmp_path):
    import threading
    QW, made = _mod("quick_window"), []
    (tmp_path / "quick.json").write_text('{"on": false}', encoding="utf-8")
    closed = threading.Event()
    main = types.SimpleNamespace(events=types.SimpleNamespace(closed=closed))
    QW.attach_when_wanted(types.SimpleNamespace(create_window=lambda *a, **k: made.append(a)), "x", main, tmp_path)
    closed.wait(0.3)
    closed.set()
    assert made == []


# ---------- the words ---------------------------------------------------------------------------------------------

WORDS = ("title", "open", "new", "close", "picture", "selection", "selection_name", "need_screen", "need_accessibility",
         "open_settings", "nothing_selected", "failed", "setup_first", "row", "row_desc", "change", "press_keys", "taken", "bare",
         "system", "not_linux", "not_browser", "tip", "tip_text")


def test_every_sentence_is_there_in_both_languages():
    d = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui" / "strings"
    en, ar = (json.loads((d / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    missing = [k for k in WORDS if not en.get("quick." + k) or not ar.get("quick." + k)]
    assert not missing, f"no words for {missing}"
    for k in WORDS:
        a, b = en["quick." + k], ar["quick." + k]
        assert "\u2014" not in a + b and "Meshpool" not in a and a != b
        assert set(re.findall(r"\{\w+\}", a)) == set(re.findall(r"\{\w+\}", b))
