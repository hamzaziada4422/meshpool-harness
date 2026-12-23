"""The Mac's side of the quick window: Carbon's one-key call (RegisterEventHotKey), the system's own picture tool, a
copy through the clipboard, and the window itself. Only quick_system.py and quick_window.py use it. AppKit and Carbon
work on the main thread, so every call that touches them goes there."""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import subprocess
import tempfile
import threading
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed
from meshpool_harness.ui.quick_system import copied, until

PICTURE_S = 300                            # how long the person may take to choose a part of the screen


def on_main(fn, wait: float = 5.0):
    """fn() on the main thread, and its answer."""
    from Foundation import NSThread
    if NSThread.isMainThread():
        return fn()
    from PyObjCTools import AppHelper
    done, box = threading.Event(), {}

    def run():
        try:
            box["got"] = fn()
        except Exception as e:  # noqa: BLE001 - raised again below, on the thread that asked
            box["bad"] = e
        finally:
            done.set()
    AppHelper.callAfter(run)
    if not done.wait(wait):
        raise TimeoutError("the main thread did not answer")
    if "bad" in box:
        raise box["bad"]
    return box["got"]


def front_app():
    """The app whose window lies on top (under ours, which is above all the others). None: it is meshpool itself."""
    import Quartz
    rows = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, 0)
    for r in rows or ():
        if r.get("kCGWindowLayer") == 0 and r.get("kCGWindowAlpha", 1):
            pid = int(r.get("kCGWindowOwnerPID", 0))
            if pid == os.getpid():
                return None
            import AppKit
            return AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    return None


# ---------- the key ---------------------------------------------------------------------------------------------------

class _Id(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


class _Kind(ctypes.Structure):
    _fields_ = [("cls", ctypes.c_uint32), ("kind", ctypes.c_uint32)]


_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
_KEYBOARD, _PRESSED, _EXCLUSIVE = 0x6B657962, 5, 1      # 'keyb', kEventHotKeyPressed, kEventHotKeyExclusive
_OURS = 0x6D70716B                                       # 'mpqk'


def _carbon():
    c = ctypes.CDLL(ctypes.util.find_library("Carbon"))
    p, u = ctypes.c_void_p, ctypes.c_uint32
    c.GetEventDispatcherTarget.restype = p
    c.InstallEventHandler.argtypes = [p, _HANDLER, ctypes.c_ulong, ctypes.POINTER(_Kind), p, ctypes.POINTER(p)]
    c.RegisterEventHotKey.argtypes = [u, u, _Id, p, u, ctypes.POINTER(p)]
    c.UnregisterEventHotKey.argtypes = [p]
    c.CopySymbolicHotKeys.argtypes = [ctypes.POINTER(p)]
    return c


class Api:
    def __init__(self):
        self.ref, self.press, self.handler, self.n = None, None, None, 0

    def _fired(self, *_):
        press = self.press
        if press:                          # never on the main thread: what follows waits for it
            threading.Thread(target=press, daemon=True, name="meshpool-quick-key").start()
        return 0

    def register(self, mods: int, key: int, press) -> int:
        def do():
            c = _carbon()
            if self.handler is None:
                self.handler = _HANDLER(self._fired)
                c.InstallEventHandler(c.GetEventDispatcherTarget(), self.handler, 1, ctypes.byref(_Kind(_KEYBOARD, _PRESSED)), None, None)
            self.n += 1
            ref = ctypes.c_void_p()
            bad = c.RegisterEventHotKey(key, mods, _Id(_OURS, self.n), c.GetEventDispatcherTarget(), _EXCLUSIVE, ctypes.byref(ref))
            if not bad:
                if self.ref is not None:
                    c.UnregisterEventHotKey(self.ref)
                self.ref, self.press = ref, press
            return bad
        return on_main(do)

    def unregister(self) -> None:
        def do():
            if self.ref is not None:
                _carbon().UnregisterEventHotKey(self.ref)
            self.ref = self.press = None
        on_main(do)

    def system_keys(self) -> set:
        """The keys macOS itself uses and has switched on (Spotlight, the input menu, pictures of the screen)."""
        try:
            import objc
            out = ctypes.c_void_p()
            if on_main(lambda: _carbon().CopySymbolicHotKeys(ctypes.byref(out))) or not out.value:
                return set()
            return {(int(r["kHISymbolicHotKeyModifiers"]), int(r["kHISymbolicHotKeyCode"]))
                    for r in objc.objc_object(c_void_p=out.value) if r.get("kHISymbolicHotKeyEnabled")}
        except Exception as e:  # noqa: BLE001 - registering still says when a key is held
            swallowed(e, "ui.quick_mac.system_keys")
            return set()

    # ---------- a picture, the selected words
    def may_see_screen(self) -> bool:
        from meshpool_harness.ui.desktop import _mac_screen
        return _mac_screen(False)

    def may_read_apps(self) -> bool:
        from meshpool_harness.ui.desktop import _mac_ax
        return _mac_ax(False)

    def picture(self) -> bytes | None:
        """macOS's own tool: drag over a part of the screen, or Space for a window. Esc leaves no file."""
        with tempfile.TemporaryDirectory(prefix="meshpool-quick-") as d:
            f = Path(d) / "screen.png"
            try:
                subprocess.run(["/usr/sbin/screencapture", "-i", "-x", str(f)], timeout=PICTURE_S, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except subprocess.TimeoutExpired:
                return None
            return f.read_bytes() if f.is_file() and f.stat().st_size else None

    def selection(self) -> str:
        import AppKit
        until(lambda: not on_main(lambda: AppKit.NSApplication.sharedApplication().isActive()), 0.6)      # the app underneath has the keyboard again
        return copied(_Clip(), _press_copy)


def _press_copy() -> None:
    import Quartz
    for down in (True, False):
        e = Quartz.CGEventCreateKeyboardEvent(None, 8, down)                  # C
        Quartz.CGEventSetFlags(e, Quartz.kCGEventFlagMaskCommand)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, e)


class _Clip:
    def __init__(self):
        import AppKit
        self.AK, self.board = AppKit, AppKit.NSPasteboard.generalPasteboard()

    def stamp(self) -> int:
        return self.board.changeCount()

    def save(self) -> list:
        return [[(t, it.dataForType_(t)) for t in it.types()] for it in self.board.pasteboardItems() or ()]

    def restore(self, kept: list) -> None:
        items = []
        for row in kept:
            it = self.AK.NSPasteboardItem.alloc().init()
            for t, data in row:
                if data is not None:
                    it.setData_forType_(data, t)
            items.append(it)
        self.board.clearContents()
        if items:
            self.board.writeObjects_(items)

    def text(self) -> str:
        return str(self.board.stringForType_(self.AK.NSPasteboardTypeString) or "")


# ---------- the window ------------------------------------------------------------------------------------------------

class Window:
    """quick.Quick's window. `win` is pywebview's, there once it is made."""
    def __init__(self, raise_main):
        self.win, self.raise_main, self.give_back = None, raise_main, True

    def _ns(self, wait: float = 0.0):
        return until(lambda: getattr(self.win, "native", None), wait)

    def _ask(self, fn):
        ns = self._ns()
        return on_main(lambda: fn(ns)) if ns is not None else None

    def show(self, x, y, w, h) -> None:
        ns = self._ns(6.0)                 # pressed in the app's first seconds
        if ns is None:
            return

        def do():
            import AppKit
            ns.setCollectionBehavior_(AppKit.NSWindowCollectionBehaviorMoveToActiveSpace | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary)
            ns.setFrame_display_(AppKit.NSMakeRect(x, y, w, h), True)
            ns.makeKeyAndOrderFront_(None)
            AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
            ns.makeFirstResponder_(ns.contentView())
        on_main(do)

    def hide(self) -> None:
        back, self.give_back = self.give_back, True

        def do(ns):
            import AppKit
            other = front_app() if back and AppKit.NSApplication.sharedApplication().isActive() else None
            ns.orderOut_(None)
            if other is not None:          # else macOS would give the keyboard to meshpool's main window
                other.activateWithOptions_(AppKit.NSApplicationActivateIgnoringOtherApps)
        self._ask(do)

    def visible(self) -> bool:
        return bool(self._ask(lambda ns: ns.isVisible()))

    def focused(self) -> bool:
        import AppKit
        return bool(self._ask(lambda ns: ns.isKeyWindow() and AppKit.NSApplication.sharedApplication().isActive()))

    def rect(self):
        def do(ns):
            f = ns.frame()
            return (int(f.origin.x), int(f.origin.y), int(f.size.width), int(f.size.height)) if ns.isVisible() else None
        return self._ask(do)

    def screens(self) -> list:
        import AppKit
        return on_main(lambda: [(int(f.origin.x), int(f.origin.y), int(f.size.width), int(f.size.height))
                                for f in (s.visibleFrame() for s in AppKit.NSScreen.screens())])

    def pointer(self) -> tuple:
        import AppKit
        p = on_main(lambda: AppKit.NSEvent.mouseLocation())
        return p.x, p.y
