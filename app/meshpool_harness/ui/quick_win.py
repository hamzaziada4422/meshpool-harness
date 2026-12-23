"""Windows' side of the quick window: RegisterHotKey, a picture of the screen, a copy through the clipboard, and the
window itself, which lives in the window process (window.py) and is found by its title. Only quick_system.py and
quick_window.py use it."""
from __future__ import annotations

import contextlib
import ctypes
import io
import queue
import threading
import time

from meshpool_harness.core.swallowed import swallowed
from meshpool_harness.ui.quick_system import copied, until
from meshpool_harness.ui.quick_window import TITLE

_HOTKEY, _QUIT = 0x0312, 0x0012
_LOGICAL, _REAL = -1, -4                                 # how a thread counts pixels: scaled as Windows does, or as they are
_GDI = {2, 3, 9, 14}                                     # clipboard forms that are not plain memory; Windows makes them again


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _Rect(ctypes.Structure):
    _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]

    def box(self) -> tuple:
        return self.l, self.t, self.r - self.l, self.b - self.t


class _Monitor(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("whole", _Rect), ("work", _Rect), ("flags", ctypes.c_ulong)]


class _Msg(ctypes.Structure):
    _fields_ = [("hwnd", ctypes.c_void_p), ("message", ctypes.c_uint), ("wparam", ctypes.c_size_t),
                ("lparam", ctypes.c_ssize_t), ("time", ctypes.c_ulong), ("pt", _Point)]


def _user():
    """user32 with the types of what is used here, on a handle of its own: other code sets other types on the shared one."""
    u, p, i, n = ctypes.WinDLL("user32"), ctypes.c_void_p, ctypes.c_int, ctypes.c_uint
    for name, back, args in (
            ("FindWindowW", p, [ctypes.c_wchar_p, ctypes.c_wchar_p]), ("GetForegroundWindow", p, []), ("GetTopWindow", p, [p]),
            ("GetWindow", p, [p, n]), ("SetForegroundWindow", i, [p]), ("ShowWindow", i, [p, i]), ("IsWindowVisible", i, [p]),
            ("IsIconic", i, [p]), ("BringWindowToTop", i, [p]), ("GetWindowLongW", ctypes.c_long, [p, i]), ("GetWindowTextLengthW", i, [p]),
            ("GetWindowThreadProcessId", ctypes.c_ulong, [p, p]), ("AttachThreadInput", i, [ctypes.c_ulong, ctypes.c_ulong, i]),
            ("SetWindowPos", i, [p, p, i, i, i, i, n]), ("GetWindowRect", i, [p, p]), ("GetCursorPos", i, [p]),
            ("MonitorFromPoint", p, [_Point, ctypes.c_ulong]), ("GetMonitorInfoW", i, [p, p]),
            ("RegisterHotKey", i, [p, i, n, n]), ("UnregisterHotKey", i, [p, i]), ("GetMessageW", i, [p, p, n, n]),
            ("PostThreadMessageW", i, [ctypes.c_ulong, n, ctypes.c_size_t, ctypes.c_ssize_t]),
            ("keybd_event", None, [ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_ulong, ctypes.c_size_t]),
            ("OpenClipboard", i, [p]), ("CloseClipboard", i, []), ("EmptyClipboard", i, []), ("EnumClipboardFormats", n, [n]),
            ("GetClipboardData", p, [n]), ("SetClipboardData", p, [n, p]), ("GetClipboardSequenceNumber", ctypes.c_ulong, [])):
        f = getattr(u, name)
        f.restype, f.argtypes = back, args
    return u


def _kernel():
    k, p = ctypes.WinDLL("kernel32"), ctypes.c_void_p
    for name, back, args in (("GlobalLock", p, [p]), ("GlobalUnlock", ctypes.c_int, [p]), ("GlobalSize", ctypes.c_size_t, [p]),
                             ("GlobalAlloc", p, [ctypes.c_uint, ctypes.c_size_t]), ("GetCurrentThreadId", ctypes.c_ulong, [])):
        f = getattr(k, name)
        f.restype, f.argtypes = back, args
    return k


@contextlib.contextmanager
def _pixels(how: int):
    """Counts pixels in one way while it is used, so the window is as large on every screen as its scale says."""
    try:
        f = ctypes.WinDLL("user32").SetThreadDpiAwarenessContext
        f.restype, f.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
    except AttributeError:                               # Windows before 10 1607
        yield
        return
    was = f(how)
    try:
        yield
    finally:
        if was:
            f(was)


def _monitor(u) -> _Monitor:
    p, m = _Point(), _Monitor()
    u.GetCursorPos(ctypes.byref(p))
    m.size = ctypes.sizeof(m)
    u.GetMonitorInfoW(u.MonitorFromPoint(p, 2), ctypes.byref(m))
    return m


def _to_front(u, h) -> None:
    """Gives a window the keyboard. Only ever right after the person pressed the key or a button of ours; Windows lets a
    process do it that the last key went to, and one that shares the input of the window in front."""
    u.SetForegroundWindow(h)
    if u.GetForegroundWindow() == h:
        return
    me, front = _kernel().GetCurrentThreadId(), u.GetWindowThreadProcessId(u.GetForegroundWindow(), None)
    if front and front != me and u.AttachThreadInput(me, front, 1):
        try:
            u.BringWindowToTop(h)
            u.SetForegroundWindow(h)
        finally:
            u.AttachThreadInput(me, front, 0)


def _cloaked(h) -> bool:
    v = ctypes.c_int(0)
    try:
        ctypes.WinDLL("dwmapi").DwmGetWindowAttribute(ctypes.c_void_p(h), 14, ctypes.byref(v), 4)
    except (OSError, AttributeError) as e:
        swallowed(e, "ui.quick_win._cloaked")
    return bool(v.value)


def _below(u, ours):
    """The app window that lies on top of the others, ours aside: where the person was."""
    h = u.GetTopWindow(None)
    while h:
        if h != ours and u.IsWindowVisible(h) and not u.IsIconic(h) and u.GetWindowTextLengthW(h) \
                and not u.GetWindowLongW(h, -20) & (0x8 | 0x80 | 0x8000000) and not _cloaked(h):      # on top, a tool, never active
            return h
        h = u.GetWindow(h, 2)
    return None


# ---------- the key, a picture, the selected words ----------------------------------------------------------------------

class Api:
    def __init__(self):
        self.thread = 0

    def register(self, mods: int, key: int, press) -> bool:
        """A key belongs to the thread that asked for it, so each has one, which waits for it and does nothing else."""
        said: queue.Queue = queue.Queue()

        def wait():
            u, m = _user(), _Msg()
            ok = bool(u.RegisterHotKey(None, 1, mods, key))
            said.put((ok, _kernel().GetCurrentThreadId()))
            if not ok:
                return
            while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
                if m.message == _HOTKEY:
                    try:
                        press()            # on this thread: Windows lets the one the key went to show a window in front
                    except Exception as e:  # noqa: BLE001 - the key keeps working
                        swallowed(e, "ui.quick_win.press")
            u.UnregisterHotKey(None, 1)
        threading.Thread(target=wait, daemon=True, name="meshpool-quick-key").start()
        ok, thread = said.get(timeout=5)
        if ok:
            self.unregister()
            self.thread = thread
        return ok

    def unregister(self) -> None:
        if self.thread:
            _user().PostThreadMessageW(self.thread, _QUIT, 0, 0)
        self.thread = 0

    def picture(self) -> bytes:
        """The screen the pointer is on, all of it: the person sees it before it is sent."""
        from PIL import ImageGrab
        time.sleep(0.25)                                 # our window has just gone: what was under it is drawn again
        with _pixels(_REAL):
            x, y, w, h = _monitor(_user()).whole.box()
            im = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
        out = io.BytesIO()
        im.save(out, "PNG")
        return out.getvalue()

    def selection(self) -> str:
        u = _user()
        ours = u.FindWindowW(None, TITLE)
        until(lambda: u.GetForegroundWindow() not in (None, ours), 0.6)

        def press_copy():
            for vk, up in ((0x11, 0), (0x43, 0), (0x43, 2), (0x11, 2)):        # Ctrl down, C down, C up, Ctrl up
                u.keybd_event(vk, 0, up, 0)
        return copied(_Clip(u), press_copy)


class _Clip:
    def __init__(self, u):
        self.u, self.k = u, _kernel()

    @contextlib.contextmanager
    def _open(self):
        if not until(lambda: self.u.OpenClipboard(None), 0.5):
            raise OSError("another app is using the clipboard")
        try:
            yield
        finally:
            self.u.CloseClipboard()

    def _bytes(self, form: int) -> bytes | None:
        h = self.u.GetClipboardData(form)
        at = self.k.GlobalLock(h) if h else None
        if not at:
            return None
        try:
            return ctypes.string_at(at, self.k.GlobalSize(h))
        finally:
            self.k.GlobalUnlock(h)

    def stamp(self) -> int:
        return self.u.GetClipboardSequenceNumber()

    def save(self) -> list:
        with self._open():
            out, form = [], self.u.EnumClipboardFormats(0)
            while form:
                if form not in _GDI and not 0x80 <= form <= 0x8E and not 0x300 <= form <= 0x3FF:
                    out.append((form, self._bytes(form)))
                form = self.u.EnumClipboardFormats(form)
            return out

    def restore(self, kept: list) -> None:
        with self._open():
            self.u.EmptyClipboard()
            for form, data in kept:
                h = self.k.GlobalAlloc(2, len(data)) if data else None         # Windows owns it once it is handed over
                at = self.k.GlobalLock(h) if h else None
                if at:
                    ctypes.memmove(at, data, len(data))
                    self.k.GlobalUnlock(h)
                    self.u.SetClipboardData(form, h)

    def text(self) -> str:
        try:
            with self._open():
                return (self._bytes(13) or b"").decode("utf-16-le", "replace").split("\0", 1)[0]
        except OSError:                                  # the app is still writing: asked again a moment later
            return ""


# ---------- the window --------------------------------------------------------------------------------------------------

class Window:
    def __init__(self, raise_main):
        self.main, self.give_back = raise_main, True

    def _h(self, wait: float = 0.0):
        u = _user()
        return u, until(lambda: u.FindWindowW(None, TITLE), wait, 0.1)

    def show(self, x, y, w, h) -> None:
        u, win = self._h(6.0)                            # pressed in the app's first seconds
        if not win:
            return
        with _pixels(_LOGICAL):
            u.SetWindowPos(win, ctypes.c_void_p(-1), x, y, w, h, 0x0010)       # over the others; not active yet
        u.ShowWindow(win, 9 if u.IsIconic(win) else 5)
        _to_front(u, win)

    def hide(self) -> None:
        back, self.give_back = self.give_back, True
        u, win = self._h()
        if not win:
            return
        other = _below(u, win) if back and u.GetForegroundWindow() == win else None
        u.ShowWindow(win, 0)
        if other:                                        # else Windows may choose meshpool's main window
            _to_front(u, other)

    def visible(self) -> bool:
        u, win = self._h()
        return bool(win and u.IsWindowVisible(win) and not u.IsIconic(win))

    def focused(self) -> bool:
        u, win = self._h()
        return bool(win) and u.GetForegroundWindow() == win

    def rect(self):
        u, win = self._h()
        r = _Rect()
        if not win or not u.IsWindowVisible(win) or u.IsIconic(win):
            return None
        with _pixels(_LOGICAL):
            return r.box() if u.GetWindowRect(win, ctypes.byref(r)) else None

    def screens(self) -> list:
        with _pixels(_LOGICAL):
            return [_monitor(_user()).work.box()]

    def pointer(self) -> tuple:
        p = _Point()
        with _pixels(_LOGICAL):
            _user().GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def raise_main(self) -> None:
        self.main()
        u = _user()
        h = u.FindWindowW(None, "meshpool")
        if h and u.GetForegroundWindow() != h:
            _to_front(u, h)
