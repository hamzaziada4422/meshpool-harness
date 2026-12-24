"""Makes the quick window (quick.py): a second, hidden window of the app, over the others when it is shown.

On a Mac it lives in the app's own process. On Windows the windows live in a process of their own (window.py), which
makes it; the app finds it by its title and shows it (quick_win.py). It is made at the start, so the first press is quick."""
from __future__ import annotations

import threading

from meshpool_harness.ui import quick as Q

TITLE = "meshpool quick window"            # not "meshpool": desktop._focus_windows finds the main window by that


def attach(webview, url: str, main=None, *, dark: bool = False, hide=None):
    """The hidden window. Closing it hides it, so what was typed stays; closing the main window ends it, or the app would
    run on with nothing to see."""
    w = webview.create_window(TITLE, url, width=Q.SIZE[0], height=Q.SIZE[1], min_size=(420, 320), hidden=True, on_top=True,
                              background_color="#141415" if dark else "#FBFBFB", text_select=True)
    ending = threading.Event()

    def closing():
        if ending.is_set():
            return True
        (hide or w.hide)()
        return False

    def ended():
        ending.set()
        w.destroy()
    w.events.closing += closing
    if main is not None:
        main.events.closing += ending.set  # Cmd+Q asks both windows, this one last: it must not say no
        main.events.closed += ended
    return w


def attach_when_wanted(webview, url: str, main, home, ready=lambda w: None, **kw) -> None:
    """Makes it on a thread of its own; when the shortcut is switched off, once it is switched on: a second window costs
    memory nobody should pay for nothing."""
    def work():
        while not Q.wanted(home):
            if main.events.closed.wait(2):
                return
        if not main.events.closed.is_set():
            ready(attach(webview, url, main, **kw))
    threading.Thread(target=work, daemon=True, name="meshpool-quick").start()


def begin(home, raise_main):
    """The app's Quick, or None on a computer that has no such key. Its window may still be on its way."""
    from meshpool_harness.ui import quick_system as SYS
    system = SYS.pick()
    if not system.can:
        return None
    if system.platform == "darwin":
        from meshpool_harness.ui.quick_mac import Window
    else:
        from meshpool_harness.ui.quick_win import Window
    Q.CURRENT[0] = Q.Quick(system, Window(raise_main), home)
    return Q.CURRENT[0]


def end() -> None:
    q, Q.CURRENT[0] = Q.CURRENT[0], None
    if q is not None:
        q.stop()
