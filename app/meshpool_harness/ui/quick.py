"""What the quick window's shortcut does: a small window over the other apps that opens and shuts with one key.

The window shows the app's own page at /#quick (ui/quick.js); quick_window.py makes it, quick_system.py talks to the
system, quick_api.py is how the page asks. The person's choices are in quick.json in the data folder.

Nothing but the person shows the window: the key, or the end of a picture they asked for. It opens in the middle of the
screen the pointer is on and comes back where it was left."""
from __future__ import annotations

import threading
from pathlib import Path

from meshpool_harness import fsio
from meshpool_harness.core.swallowed import swallowed
from meshpool_harness.ui import quick_system as SYS

# Not Alt+Space (the window menu, and other assistants), nor Ctrl+Space, Ctrl+Shift or Alt+Shift (the keyboard language).
KEYS = "Ctrl+Alt+M"
SIZE = (640, 480)
CURRENT: list = [None]                     # the app's one Quick, None while there is no window it could open


def place(screens, pointer, size) -> tuple[int, int, int, int]:
    """(x, y, width, height) in the middle of the screen the pointer is on, never over its edge."""
    px, py = pointer
    x, y, w, h = next((s for s in screens if s[0] <= px < s[0] + s[2] and s[1] <= py < s[1] + s[3]), screens[0])
    ww, wh = min(size[0], w), min(size[1], h)
    return int(x + (w - ww) // 2), int(y + (h - wh) // 2), int(ww), int(wh)


def _read(home) -> dict:
    try:
        d = fsio.read_json(Path(home) / "quick.json", {})
    except Exception as e:  # noqa: BLE001 - a damaged file is the same as none
        swallowed(e, "ui.quick._read")
        d = {}
    d = d if isinstance(d, dict) else {}
    keys = d.get("keys")
    return {"keys": keys if SYS.parse(keys) else KEYS, "on": d.get("on") is not False, "told": d.get("told") is True}


def wanted(home) -> bool:
    return _read(home)["on"]


class Quick:
    def __init__(self, system, window, home):
        self.system, self.window, self.home = system, window, Path(home)
        self.kept = _read(home)
        self.taken, self.busy, self.at, self.size = False, False, None, SIZE
        self.lock = threading.RLock()

    # ---------- the key and the person's choices
    def _save(self, **new) -> None:
        self.kept.update(new)
        try:
            fsio.atomic_write_json(self.home / "quick.json", self.kept)
        except OSError as e:               # a full or locked disk: it holds until the app is closed
            swallowed(e, "ui.quick._save")

    def _bind(self) -> None:
        self.taken = bool(self.system.can and self.kept["on"] and self.system.bind(self.kept["keys"], self.press))

    def start(self) -> None:
        with self.lock:
            self._bind()

    def stop(self) -> None:
        self.system.unbind()

    def state(self) -> dict:
        return {"can": self.system.can, "reason": self.system.reason, "on": self.system.can and self.kept["on"],
                "keys": self.kept["keys"], "taken": self.taken, "told": self.kept["told"],
                "shown": self.window is not None and bool(self.window.visible())}

    def set(self, keys) -> dict:
        """Other keys. When they cannot be had the ones before stay, and "error" says why."""
        with self.lock:
            p = SYS.parse(keys)
            if p is None:
                return {**self.state(), "error": SYS.refuse(keys, self.system.platform if hasattr(self.system, "platform") else None)}
            keys = "+".join([m for m in SYS.MODS if m in p[0]] + [p[1]])
            if not (self.kept["on"] and not self.taken and keys == self.kept["keys"]):
                why = self.system.bind(keys, self.press)
                if why:
                    return {**self.state(), "error": why}
                if not self.kept["on"]:
                    self.system.unbind()
                self.taken = False
                self._save(keys=keys)
            return self.state()

    def turn(self, on) -> dict:
        with self.lock:
            on = bool(on)
            if on != self.kept["on"] or on and self.taken:
                self._save(on=on)
                if on:
                    self._bind()
                else:
                    self.taken = False
                    self.system.unbind()
                    if self.window is not None and self.window.visible():
                        self.hide()
            return self.state()

    def told(self) -> None:
        if not self.kept["told"]:
            self._save(told=True)

    # ---------- the window
    def _learn(self) -> None:              # where the person moved it to and how large they made it
        rect = getattr(self.window, "rect", None)
        r = rect() if rect else None
        if r:
            self.at, self.size = r, (r[2], r[3])

    def press(self) -> None:
        with self.lock:
            if self.busy:                  # a picture is being taken: the window comes back by itself
                return
            w = self.window
            if not w.visible():
                self.at = place(w.screens(), w.pointer(), self.size)
            elif w.focused():
                return self.hide()
            else:
                self._learn()              # it lies behind another app's window: brought back, not moved
            w.show(*self.at)
            self.told()

    def hide(self, back: bool = True) -> None:
        self._learn()
        self.window.give_back = back       # the app the person came from gets the keyboard again
        self.window.hide()

    def open(self) -> None:
        self.hide(back=False)
        self.window.raise_main()

    def _take(self, what: str):
        with self.lock:
            if self.busy:
                return None
            missing = getattr(self.system, "missing", None)
            need = missing(what) if missing else ""
            if need:                       # said without the window going away and coming back
                raise SYS.Need(need)
            self.busy = True
        try:
            self.hide()
            return getattr(self.system, what)()
        finally:
            self.busy = False
            self.window.show(*(self.at or place(self.window.screens(), self.window.pointer(), self.size)))

    def picture(self) -> bytes | None:
        """A PNG of what the person chose on the screen, None when they changed their mind."""
        return self._take("picture")

    def selection(self) -> str:
        return self._take("selection") or ""
