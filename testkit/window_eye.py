"""What the window on the X display really shows; the engine can be ahead of it. Reads one JSON line at a time, answers with
one. Every part is [x, y, w, h] in the page, "page" is the place of the page on the display.
{"do": "keep"}                              keeps the window as it is now, before the click
{"do": "change", "part", "page", "ms"}      waits until the part looks different from that: {"ms", "off"}, or {"ms", "never": true}
{"do": "shift", "part", "page", "by"}       the share of the part's points that are not where the picture of "change" had them, "by" points further up
python window_eye.py DISPLAY   (webkit_gtk.js starts it)"""
import json
import sys
import time

from PIL import ImageChops, ImageGrab


def grab():
    return ImageGrab.grab(xdisplay=sys.argv[1]).convert("L")


def off(a, b):
    return ImageChops.difference(a, b).point(lambda v: 255 if v > 48 else 0).histogram()[255] / max(1, a.width * a.height)


kept = seen = None
for line in sys.stdin:
    q = json.loads(line)
    try:
        if q["do"] == "keep":
            kept, r = grab(), {}
        else:
            (x, y, w, h), (px, py) = map(round, q["part"]), map(round, q["page"])
            box = (px + x, py + y, px + x + w, py + y + h)
            if q["do"] == "change":
                t, was = time.time(), kept.crop(box)
                while True:
                    seen = grab()
                    n, ms = off(was, seen.crop(box)), round((time.time() - t) * 1000)
                    if n > 0.004 or ms > q["ms"]:
                        break
                    time.sleep(0.008)
                r = {"ms": ms, "off": n, **({} if n > 0.004 else {"never": True})}
            else:
                by = round(q["by"])
                a, b = seen.crop(box), grab().crop(box)
                r = {"off": off(a.crop((0, max(0, by), w, h + min(0, by))), b.crop((0, max(0, -by), w, h - max(0, by))))}
                if q.get("save"):
                    a.save(q["save"] + "-turned.png")
                    b.save(q["save"] + "-after.png")
        print(json.dumps(r), flush=True)
    except Exception as e:  # noqa: BLE001  the caller says that it could not look
        print(json.dumps({"error": f"{type(e).__name__}: {e}"}), flush=True)
