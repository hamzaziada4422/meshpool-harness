"""What the window on the X display really shows. Reads one JSON line at a time: {"png": the page as the engine would draw
it, base64, "page": [x, y] of the page in the display, "part": [x, y, w, h] in the page}. Answers with the share of the
part's points that look different in the window. python window_eye.py DISPLAY   (webkit_gtk.js starts it)"""
import base64
import io
import json
import sys

from PIL import Image, ImageChops, ImageGrab

for line in sys.stdin:
    q = json.loads(line)
    x, y, w, h = map(round, q["part"])
    px, py = map(round, q["page"])
    try:
        want = Image.open(io.BytesIO(base64.b64decode(q["png"]))).convert("L").crop((x, y, x + w, y + h))
        got = ImageGrab.grab(bbox=(px + x, py + y, px + x + w, py + y + h), xdisplay=sys.argv[1]).convert("L")
        if q.get("save"):
            want.save(q["save"] + "-engine.png")
            got.save(q["save"] + "-window.png")
        n = ImageChops.difference(want, got).point(lambda v: 255 if v > 48 else 0).histogram()[255]
        print(json.dumps({"off": n / max(1, w * h)}), flush=True)
    except Exception as e:  # noqa: BLE001  the caller says that it could not look
        print(json.dumps({"error": f"{type(e).__name__}: {e}"}), flush=True)
