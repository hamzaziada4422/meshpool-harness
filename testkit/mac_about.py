"""Temporary: opens About in the installed app, with macOS's icon service running or frozen. argv: the .app, a picture's
name, "frozen" or "running". Prints a line per step; its caller ends it and thaws the service."""
import os, subprocess, sys, threading, time  # noqa: E401
from pathlib import Path
T0 = time.time()


def say(*a):
    print(f"{time.time() - T0:6.1f}", *a, flush=True)


sys.path.insert(0, str(Path(sys.argv[1]) / "Contents/Resources/app"))
import AppKit, webview  # noqa: E401,E402
from PyObjCTools import AppHelper  # noqa: E402
from meshpool_harness.ui import desktop as D  # noqa: E402
say("loaded")
def on_main(what, fn, limit=30):
    box, done = [], threading.Event()

    def go():
        try:
            box.append(fn())
        except Exception as e:  # noqa: BLE001
            box.append(repr(e))
        done.set()
    t = time.time()
    AppHelper.callAfter(go)
    ok = done.wait(5)
    if not ok:
        subprocess.run(["/usr/bin/sample", str(os.getpid()), "1", "-file", f"{sys.argv[2]}.sample"], capture_output=True, timeout=40)
        ok = done.wait(limit - 5)
    say(what, "->", box[0] if ok else "WINDOW HELD", f"({time.time() - t:.2f} s)")
    return ok


def images(view):
    got = [view.image()] if isinstance(view, AppKit.NSImageView) and view.image() else []
    return got + [i for v in view.subviews() for i in images(v)]


def press():
    m = AppKit.NSApp.mainMenu().itemAtIndex_(0).submenu()
    m.update()
    k = next(k for k, x in enumerate(m.itemArray()) if str(x.title()).lower().startswith("about"))
    m.performActionForItemAtIndex_(k)
    return str(m.itemAtIndex_(k).action())


def look():
    return [[str(w.className()), [sorted({str(r.className()) for r in i.representations()}) for i in images(w.contentView())]]
            for w in AppKit.NSApp.windows() if w.isVisible()]


def run():
    time.sleep(3)
    on_main("window is there", lambda: "yes")
    if sys.argv[3] == "frozen":
        for n in ("iconservicesd", "iconservicesagent"):
            r = subprocess.run(["sudo", "-n", "pkill", "-STOP", "-x", n], capture_output=True, text=True, timeout=10)
            say("freeze", n, r.returncode, r.stderr.strip())
        say(subprocess.run("ps -axo stat,comm | grep -i iconserv | grep -v grep", shell=True, capture_output=True, text=True, timeout=10).stdout.split("\n"))
    ok = on_main("press About", press)
    time.sleep(1.5)
    if ok and on_main("window answers", lambda: "yes"):
        on_main("windows", look)
        say("the page was asked for:", D.WINDOW[0].evaluate_js("document.title"))
        if sys.argv[3] == "running":
            subprocess.run(["screencapture", "-x", sys.argv[2]], timeout=20)
    say("end")
    os._exit(0)


D.WINDOW[0] = webview.create_window("meshpool", html="<title>-</title><p>hello<script>function openSettings(p) { document.title = p }</script>")
D._mac_default_menus()
threading.Thread(target=run, daemon=True).start()
webview.start()
