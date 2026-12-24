"""What the quick window needs from the operating system (quick.py): one key that works in every app, a picture of the
screen and the words selected in another app. This is the only place that asks a system for them. The calls themselves are
in quick_mac.py and quick_win.py (ctypes and pyobjc, both bundled), so everything here is tested on any computer.

Only the systems' own calls for one key are used: no key is watched, nothing runs in the background. A picture or a
selection is taken when the person asks for it, and at no other time."""
from __future__ import annotations

import sys
import time

MODS = ("Ctrl", "Alt", "Shift", "Cmd")                  # the order keys are written in; Alt is Option on a Mac
_WIN_MODS = {"Alt": 1, "Ctrl": 2, "Shift": 4, "Cmd": 8}
_NO_REPEAT = 0x4000                                     # a held key counts once
_MAC_MODS = {"Cmd": 0x100, "Shift": 0x200, "Alt": 0x800, "Ctrl": 0x1000}
_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
_MAC_KEYS = dict(zip("ASDFHGZXCV", range(10)), B=11, Q=12, W=13, E=14, R=15, Y=16, T=17, O=31, U=32, I=34, P=35, L=37,
                 J=38, K=40, N=45, M=46, Space=49, F1=122, F2=120, F3=99, F4=118, F5=96, F6=97, F7=98, F8=100, F9=101,
                 F10=109, F11=103, F12=111)
_MAC_KEYS.update(zip("1234567890", (18, 19, 20, 21, 23, 22, 26, 28, 25, 29)))
_WIN_KEYS = {**{c: ord(c) for c in _LETTERS}, "Space": 0x20, **{f"F{n}": 0x6F + n for n in range(1, 13)}}
# Two modifiers and a letter that nearly every app has: undo, reopen a tab, paste plain, save as, a private window.
_COMMON = {"Z", "T", "V", "S", "N", "Q"}
_MAC_OWN = {"3", "4", "5"}                              # macOS takes pictures of the screen with these


class Need(Exception):
    """macOS has not allowed this yet: `what` is the id of the permission (desktop.request_permission)."""
    def __init__(self, what: str):
        super().__init__(what)
        self.what = what


def parse(keys) -> tuple[frozenset, str] | None:
    """({"Ctrl", "Alt"}, "M") from "Ctrl+Alt+M"; None when it is not one key with modifiers."""
    parts = str(keys or "").split("+") if isinstance(keys, str) else []
    mods, key = parts[:-1], parts[-1] if parts else ""
    if key not in _WIN_KEYS or len(set(mods)) != len(mods) or not set(mods) <= set(MODS):
        return None
    return frozenset(mods), key


def codes(keys: str, platform: str | None = None) -> tuple[int, int]:
    """(modifiers, key) as RegisterHotKey (Windows) and RegisterEventHotKey (Mac) want them."""
    mods, key = parse(keys) or (frozenset(), "")
    if (platform or sys.platform) == "darwin":
        return sum(_MAC_MODS[m] for m in mods), _MAC_KEYS[key]
    return _NO_REPEAT | sum(_WIN_MODS[m] for m in mods), _WIN_KEYS[key]


def refuse(keys: str, platform: str | None = None) -> str:
    """"" when these keys may be taken from every other app; "bare" when that takes a letter away from all of them;
    "system" when the system or nearly every app uses them (Alt+Tab, Cmd+Q, Ctrl+C)."""
    mac, p = (platform or sys.platform) == "darwin", parse(keys)
    if p is None:                                        # Tab, Esc and the like are nobody's to take
        return "system" if set(str(keys or "").split("+")[:-1]) - {"Shift"} else "bare"
    if not p[0] - {"Shift"}:
        return "bare"
    mods, key = p
    if key.startswith("F") and len(key) > 1:
        return "system" if key == "F4" and "Alt" in mods or not mac and "Cmd" in mods else ""
    if len(mods) == 1:                                   # Ctrl+C, Cmd+Space; Option and a letter writes a character
        return "bare" if mac and mods == {"Alt"} else "system"
    if not mac and "Cmd" in mods:                        # Windows keeps its own key for itself
        return "system"
    main = "Cmd" if mac else "Ctrl"
    if mods == {main, "Shift"} and key in _COMMON | (_MAC_OWN if mac else set()):
        return "system"
    return ""


def until(fn, seconds: float, step: float = 0.02):
    """What fn() says as soon as it is true, or its last answer when the time is up."""
    stop = time.monotonic() + seconds
    while not (got := fn()) and time.monotonic() < stop:
        time.sleep(step)
    return got


def copied(clip, press_copy, wait: float = 0.8) -> str:
    """The words selected in the app in front, by way of the clipboard. What was on it before is put back whatever
    happens. Nothing selected is "", never what was there before."""
    kept, was, words = clip.save(), clip.stamp(), ""
    try:
        press_copy()
        end = time.monotonic() + wait
        while time.monotonic() < end and not words:      # an app may empty the clipboard first and fill it a moment later
            if clip.stamp() != was:
                words = clip.text() or ""
            if not words:
                time.sleep(0.02)
        return words
    finally:
        if clip.stamp() != was:
            clip.restore(kept)


class NoSystem:
    """A computer that cannot give an app such a key. Linux: Wayland has none, and the download has no window library."""
    can = False

    def __init__(self, reason: str = "linux"):
        self.reason = reason

    def bind(self, keys, press) -> str:
        return ""

    def unbind(self) -> None:
        pass

    def missing(self, what) -> str:
        return ""

    def picture(self):
        return None

    def selection(self) -> str:
        return ""


class _System:
    can, reason, platform = True, "", ""

    def __init__(self, api):
        self.api = api

    def bind(self, keys: str, press) -> str:
        """"" when the key now works everywhere, else why not. The key held before stays until the new one works."""
        why = refuse(keys, self.platform)
        if why:
            return why
        return "" if self._register(*codes(keys, self.platform), press) else "taken"

    def unbind(self) -> None:
        self.api.unregister()

    def missing(self, what: str) -> str:
        """The permission that is not there for "picture" or "selection", or ""."""
        return ""

    def _do(self, what: str):
        need = self.missing(what)
        if need:
            raise Need(need)
        return getattr(self.api, what)()

    def picture(self):
        return self._do("picture")

    def selection(self) -> str:
        return self._do("selection")


class Win(_System):
    platform = "win32"

    def _register(self, mods, key, press) -> bool:
        return bool(self.api.register(mods, key, press))


class Mac(_System):
    platform = "darwin"

    def _register(self, mods, key, press) -> bool:
        if (mods, key) in self.api.system_keys():        # macOS lets an app take these without a word
            return False
        return self.api.register(mods, key, press) == 0

    def missing(self, what: str) -> str:
        if what == "picture":
            return "" if self.api.may_see_screen() else "screen"
        return "" if self.api.may_read_apps() else "accessibility"


def pick(platform: str | None = None):
    platform = platform or sys.platform
    if platform == "darwin":
        from meshpool_harness.ui.quick_mac import Api
        return Mac(Api())
    if platform == "win32":
        from meshpool_harness.ui.quick_win import Api
        return Win(Api())
    return NoSystem()
