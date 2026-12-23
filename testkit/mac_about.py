"""Temporary: opens About in the installed app while macOS's icon service is frozen. argv: the .app. Prints one JSON line."""
import json, os, subprocess, sys, threading, time
from pathlib import Path
res = Path(sys.argv[1]) / "Contents/Resources"
sys.path.insert(0, str(res / "app"))
import AppKit, webview  # noqa: E401,E402
from PyObjCTools import AppHelper  # noqa: E402
from meshpool_harness.ui import desktop as D  # noqa: E402
out = {}


def on_main(fn, limit):
    box, done = [], threading.Event()
    def go():
        try: box.append(fn())
        except Exception as e: box.append(repr(e))
        done.set()
    t = time.time(); AppHelper.callAfter(go)
    return (box[0] if done.wait(limit) else "HELD"), round(time.time() - t, 2)


def images(view):
    got = [view.image()] if isinstance(view, AppKit.NSImageView) else []
    return got + [i for v in view.subviews() for i in images(v)]


def service(sig):
    for n in ("iconservicesd", "iconservicesagent"):
        subprocess.run(["sudo", "pkill", sig, "-x", n])


def press():
    m = AppKit.NSApp.mainMenu().itemAtIndex_(0).submenu()
    m.update()
    k = next(k for k, x in enumerate(m.itemArray()) if str(x.title()).lower().startswith("about"))
    m.performActionForItemAtIndex_(k)
    return str(m.itemAtIndex_(k).action())


def look():
    wins = [w for w in AppKit.NSApp.windows() if w.isVisible() and "Panel" in str(w.className())]
    return [[str(w.className()), [[str(r.className()) for r in i.representations()][:3] for i in images(w.contentView()) if i]] for w in wins]


def run():
    time.sleep(3)
    service("-STOP")
    out["service"] = subprocess.run("ps -axo stat,comm | grep -i iconserv", shell=True, capture_output=True, text=True).stdout.split("\n")
    out["press"] = on_main(press, 40)
    time.sleep(1.5)
    out["window answers"] = on_main(lambda: "yes", 40)
    if "HELD" not in (out["press"][0], out["window answers"][0]):
        out["about"] = on_main(look, 40)
        subprocess.run(["screencapture", "-x", sys.argv[2]])
    service("-CONT")
    print(json.dumps(out), flush=True)
    os._exit(0)


w = D.WINDOW[0] = webview.create_window("meshpool", html="<p>hello")
D._mac_default_menus()
threading.Thread(target=run, daemon=True).start()
threading.Timer(200, lambda: os._exit(3)).start()
webview.start()
