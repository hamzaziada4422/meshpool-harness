"""OCR for images and scanned PDFs, offline, with open-source models (RapidOCR on ONNX Runtime, PaddleOCR models).

Languages
- Built in through PP-OCRv6 (multilingual): Chinese (simplified and traditional), English, Japanese and about 50
  Latin-script languages (French, German, Spanish, Portuguese, Italian, Dutch, Turkish, Vietnamese, Indonesian, ...).
- Extra PP-OCRv5 models shipped in app/vendor/ocr: Arabic (also Persian and Urdu script), Cyrillic (Russian,
  Ukrainian, ...), Korean, Devanagari (Hindi, Marathi, Nepali, ...), Thai and Greek.

lang="auto" reads with the multilingual model, then also tries Arabic and Cyrillic when the result looks weak, and
keeps the best reading. Engines are cached per process.
"""
from __future__ import annotations

import io
import os
import re
import threading
import unicodedata
from pathlib import Path

from meshpool_harness import config as C
from meshpool_harness import rtl


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


EXTRA = {"arabic": "arabic", "ar": "arabic", "fa": "arabic", "ur": "arabic", "persian": "arabic", "urdu": "arabic",
         "cyrillic": "cyrillic", "ru": "cyrillic", "uk": "cyrillic", "be": "cyrillic", "bg": "cyrillic",
         "russian": "cyrillic", "ukrainian": "cyrillic", "sr": "cyrillic", "kk": "cyrillic", "mn": "cyrillic",
         "korean": "korean", "ko": "korean", "kr": "korean",
         "devanagari": "devanagari", "hi": "devanagari", "mr": "devanagari", "ne": "devanagari", "hindi": "devanagari",
         "thai": "th", "th": "th", "greek": "el", "el": "el", "eslav": "eslav"}
_ENGINES: dict[str, object] = {}
_LOCK = threading.Lock()
_RUN_LOCKS: dict = {}                  # one per engine: a RapidOCR engine (ONNX Runtime sessions) is never run by two threads


def threads() -> int:
    """CPU threads one OCR run may use: the physical cores (those this process may use) minus one, so the rest of
    the laptop keeps running, never fewer than 1 and never more than 4 (more threads stop helping at that point on
    these models and cost memory). MH_OCR_THREADS sets it by hand."""
    try:
        v = int(os.environ.get("MH_OCR_THREADS", "0"))
        if v > 0:
            return v
    except ValueError:
        pass
    try:
        usable = len(os.sched_getaffinity(0))             # honours taskset and containers (Linux)
    except (AttributeError, OSError):
        usable = os.cpu_count() or 2
    try:
        import psutil
        phys = psutil.cpu_count(logical=False) or usable
    except Exception:  # noqa: BLE001
        phys = max(1, usable // 2)
    return max(1, min(4, min(phys, usable) - 1))


# The extra models are checked against these fingerprints before they are loaded, so a swapped file is never run.
MODEL_SHA256 = {"arabic": "c1192e632d0baa9146ae5b756a0e635e3dc63c1733737ebfd1629e87144e9295"}


def _verified(path: Path, script: str) -> bool:
    want = MODEL_SHA256.get(script)
    if not want:
        return True
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest() == want


def models_dir() -> Path:
    env = os.environ.get("MH_OCR_MODELS")
    if env and Path(env).is_dir():
        return Path(env)
    for p in (C.APP / "vendor" / "ocr", C.APP.parent / "ocr-models"):
        if p.is_dir():
            return p
    return C.APP / "vendor" / "ocr"


# The Windows and Linux apps ship OCR (packaging/requirements-ocr.txt and the pinned Arabic model in vendor/ocr). The Mac apps
# do not: OpenCV needs macOS 12 to 13 there, and the apps promise macOS 11 (pyproject.toml extra "ocr" is for a source install). Said plainly wherever a tool would read text in a picture, and the tool descriptions only offer
# OCR when it is installed (installed()).
NO_OCR = "this install has no OCR (the Mac apps do not include it; the Windows and Linux apps do), so text in pictures is not read"
MISSING = f"{NO_OCR}. Look at the picture with view_output instead"


def missing() -> str:
    """MISSING, for the model in use: one that can't look at pictures was told to look at them, and went on with nothing."""
    try:
        from meshpool_harness import providers as PV
        from meshpool_harness import visionread as VR
        from meshpool_harness.core import modelcaps as MC
        if not MC.vision_ok(PV.key_base(), VR.model_name()):
            return (f"{NO_OCR}. The model in use cannot look at pictures either. Tell the user to choose a model that can, or to attach "
                    "a copy with real text in it")
    except Exception as e:  # noqa: BLE001 - nobody knows the model: the usual advice
        swallowed(e, "ocr.missing")
    return MISSING


def installed() -> bool:
    """Whether the OCR packages are installed, without importing them (cheap enough for tool descriptions)."""
    import importlib.util
    try:
        return all(importlib.util.find_spec(m) is not None for m in ("rapidocr", "onnxruntime"))
    except (ImportError, ValueError):
        return False


def available() -> bool:
    try:
        import onnxruntime  # noqa: F401
        import rapidocr  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def _usable_cores() -> int:
    try:
        return len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        return os.cpu_count() or 2


def slots() -> int:
    """Readers of one kind that may run side by side: as many as the cores hold at threads() each, leaving one core
    free, at most 3 (0.0.35: on an 8-core laptop one reader at 4 threads left half the machine idle while 35 statement
    pages waited about 20 seconds each). MH_OCR_SLOTS sets it by hand."""
    try:
        v = int(os.environ.get("MH_OCR_SLOTS", "0"))
        if v > 0:
            return min(v, 6)
    except ValueError:
        pass
    return max(1, min(3, (_usable_cores() - 1) // threads()))


def _engine(script: str, cls: bool = True, slot: int = 0):
    """The reader for a script. cls=False leaves out the upside-down line check (used to tell which way a page is turned).
    `slot`: which of the side-by-side copies (each its own ONNX Runtime sessions)."""
    with _LOCK:
        if (script, cls, slot) in _ENGINES:
            return _ENGINES[(script, cls, slot)]
        import logging
        from rapidocr import RapidOCR
        logging.getLogger("RapidOCR").setLevel(logging.WARNING)
        n = threads()                  # a bounded pool: ONNX Runtime would otherwise take every core of the machine
        params = {"Global.log_level": "warning", "EngineConfig.onnxruntime.intra_op_num_threads": n,
                  "EngineConfig.onnxruntime.inter_op_num_threads": 1}
        if not cls:
            params["Global.use_cls"] = False
        if script != "multi":
            from rapidocr.utils.typings import LangRec, ModelType, OCRVersion
            path = models_dir() / f"{script}_PP-OCRv5_rec_mobile.onnx"
            if not path.is_file():
                raise FileNotFoundError(f"the {script} OCR model is not in this install")
            if not _verified(path, script):
                raise FileNotFoundError(f"the {script} OCR model file is not the expected one, so it was not used")
            params.update({"Rec.lang_type": LangRec(script), "Rec.ocr_version": OCRVersion.PPOCRV5,
                           "Rec.model_type": ModelType.MOBILE, "Rec.model_path": str(path)})
            if script == "arabic":
                params["Global.max_side_len"] = ARABIC_SIDE          # the engine's own 2,000 would undo _enlarged
        e = RapidOCR(params=params)
        _ENGINES[(script, cls, slot)] = e
        return e


def infer(script: str, img, cls: bool = True):
    """Read img with the shared engine for (script, cls), one thread at a time per engine. Pages are read by up to six
    threads at once and the engines are shared: RapidOCR keeps per-call state on the engine object, and running one
    from several threads at once can crash in native code. Different engines still run side by side."""
    n = slots()
    with _LOCK:
        locks = [_RUN_LOCKS.setdefault((script, cls, k), threading.Lock()) for k in range(n)]
    for k, lk in enumerate(locks):                 # a free copy first
        if lk.acquire(blocking=False):
            try:
                return _engine(script, cls, k)(img)
            finally:
                lk.release()
    k = threading.get_ident() % n                  # all busy: wait for one
    with locks[k]:
        return _engine(script, cls, k)(img)


def _run(script: str, img) -> tuple[list[str], float, list]:
    from meshpool_harness import lowpri
    with lowpri.background():                  # below normal priority: the laptop stays usable while a scan is read
        r = infer(script, img)
    txts = list(r.txts or [])
    scores = list(r.scores or [])
    boxes = list(r.boxes) if r.boxes is not None else []
    mean = sum(scores) / len(scores) if scores else 0.0
    return txts, mean, boxes


def _tilt(boxes: list) -> float:
    """How far a line of the page falls for each pixel to the right: the middle slope of its long pieces, the longer ones
    counting more. 0 when fewer than five are long enough to tell."""
    slopes = []
    for b in boxes:
        wide, high = b[1][0] - b[0][0], b[3][1] - b[0][1]
        if len(b) == 4 and high > 0 and wide > 3 * high:
            slopes.append((((b[1][1] - b[0][1]) + (b[2][1] - b[3][1])) / 2 / wide, wide))
    if len(slopes) < 5:
        return 0.0
    half = sum(w for _, w in slopes) / 2
    for s, w in sorted(slopes):
        half -= w
        if half <= 0:
            return s if abs(s) < 0.2 else 0.0             # more than 11 degrees is no page held a little askew
    return 0.0


def _lines(txts: list[str], boxes: list) -> str:
    """Join detected text pieces into reading-order lines (top to bottom, then left to right), along the tilt of the page: on a
    statement photographed 2.5 degrees askew each label stood beside the figures of the row below it (27 Dec 2026)."""
    if not boxes or len(boxes) != len(txts):
        return "\n".join(txts)
    items, tilt = [], _tilt(boxes)
    for t, b in zip(txts, boxes):
        ys = [p[1] - tilt * p[0] for p in b]
        xs = [p[0] for p in b]
        items.append((min(ys), max(ys), min(xs), t))
    items.sort(key=lambda x: (x[0], x[2]))
    lines, cur, cur_bottom = [], [], None
    for top, bottom, left, t in items:
        if cur and top > cur_bottom - (bottom - top) * 0.5:
            lines.append(cur)
            cur = []
        cur.append((left, t))
        cur_bottom = bottom if not cur_bottom or len(cur) == 1 else max(cur_bottom, bottom)
    if cur:
        lines.append(cur)
    return "\n".join("  ".join(t for _, t in sorted(line)) for line in lines)


def _coverage(txts: list[str], boxes: list) -> float:
    """Characters read compared with the characters the text boxes should hold (about one per box height)."""
    if not boxes or len(boxes) != len(txts):
        return 1.0
    expect = 0.0
    for b in boxes:
        xs, ys = [p[0] for p in b], [p[1] for p in b]
        h = max(1.0, max(ys) - min(ys))
        expect += (max(xs) - min(xs)) / h * 1.4
    got = sum(len(t.replace(" ", "")) for t in txts)
    return min(1.0, got / expect) if expect else 1.0


def _weak(txts: list[str], mean: float, boxes: list) -> bool:
    text = "".join(txts)
    letters = sum(ch.isalpha() for ch in text)
    return (not text or mean < 0.9 or _coverage(txts, boxes) < 0.45
            or (len(text) >= 4 and letters / len(text) < 0.35))


def _quality(r: tuple) -> float:
    _, txts, mean, boxes = r
    text = "".join(txts)
    letters = sum(ch.isalpha() for ch in text)
    return mean * (letters + 1) * (0.5 + _coverage(txts, boxes))


ARABIC_SIDE = 4000
USUAL_SIDE = 2000                                 # what the engine brings a larger page down to by itself


def _enlarged(arr):
    """A page for the Arabic reader, up to twice as wide and half as high again. Arabic zeros are dots and its digits thin: at
    the size of a phone photo the reader dropped many of the zeros (three photographed statements of 27 Dec 2026: 49 of 79
    figures right as they came, 67 enlarged, 71 with both sizes)."""
    import numpy as np
    from PIL import Image
    h, w = arr.shape[:2]
    fx, fy = min(2.0, ARABIC_SIDE / w), min(1.5, ARABIC_SIDE / h)
    if fx <= 1.05 and fy <= 1.05:
        return arr
    return np.array(Image.fromarray(arr).resize((int(w * max(1.0, fx)), int(h * max(1.0, fy))), Image.LANCZOS))


def _figure(text: str) -> str:
    """The digits of a piece that is a figure and nothing else, in Western digits, or ""."""
    s = text.strip(" ()-+%")
    if not s or any(ch.isalpha() for ch in s):
        return ""
    return "".join(str(unicodedata.digit(ch)) for ch in s if ch.isdigit())


def _in_words(text: str) -> int:
    """Letters that stand in words of two or more: what is no word falls apart into single letters."""
    return sum(len(w) for w in text.split() if sum(ch.isalpha() for ch in w) > 1)


def _grouped(text: str) -> bool:
    """A figure of four digits or more printed in groups of three, so that no digit of it was dropped inside a group."""
    parts = re.split(r"[,.\u060c\u066b\u066c]", text.strip(" ()-+%"))
    return len(parts) > 1 and 1 <= len(parts[0]) <= 3 and all(len(x) == 3 for x in parts[1:])


def _arabic(arr) -> tuple[list[str], float, list]:
    """The page read enlarged and at the usual size. Each drops other digits (one made 61,500 into 6,500, the other lost many of
    the zeros), so where they differ in a figure that is whole at the usual size, both stand in the text. A label is taken from
    the reading with more of it in whole words."""
    big = _enlarged(arr)
    txts, mean, boxes = _run("arabic", big)
    if big is arr or len(boxes) != len(txts):
        return txts, mean, boxes
    k = min(1.0, USUAL_SIDE / max(arr.shape[:2]))
    if k < 1:
        import numpy as np
        from PIL import Image
        arr = np.array(Image.fromarray(arr).resize((int(arr.shape[1] * k), int(arr.shape[0] * k)), Image.LANCZOS))
    fx, fy = big.shape[1] / arr.shape[1], big.shape[0] / arr.shape[0]
    also, _, at = _run("arabic", arr)
    if len(at) != len(also):
        return txts, mean, boxes

    def frame(b, kx=1.0, ky=1.0):
        xs, ys = [p[0] * kx for p in b], [p[1] * ky for p in b]
        return min(xs), min(ys), max(xs), max(ys)
    first, txts, boxes = [frame(b) for b in boxes], list(txts), list(boxes)
    for t, b in zip(also, at):
        words = _in_words(t) > 0
        if not words and not _grouped(t):
            continue
        x0, y0, x1, y1 = frame(b, fx, fy)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        hit = [i for i, (a0, b0, a1, b1) in enumerate(first) if a0 <= cx <= a1 and b0 <= cy <= b1]
        if not hit:
            txts.append(t)
            boxes.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
        elif words:
            if len(hit) == 1 and not _figure(txts[hit[0]]) and _in_words(t) > _in_words(txts[hit[0]]):
                txts[hit[0]] = t
        elif len(hit) == 1 and _figure(txts[hit[0]]) and _figure(txts[hit[0]]) != _figure(t):
            i = hit[0]
            txts[i] = f"[{txts[i]} or {t}]" if _grouped(txts[i]) else t
        elif len(hit) == 1 and not _figure(txts[hit[0]]) and first[hit[0]][2] - first[hit[0]][0] <= 1.5 * (x1 - x0):
            txts[hit[0]] = t                          # ".LOA3I" where the other size read a whole figure, in the same place
    try:
        txts = _settled(big, txts, boxes)
    except Exception as e:  # noqa: BLE001 - the figures then stand as they were read
        swallowed(e, "ocr._settled")
    return txts, mean, boxes


# ---- figures that a printed total proves --------------------------------------------------------------------------------
BY_TOTAL = "from the total; looks like"
_UNSURE = 3.0                                     # how much less likely (natural log) the second choice for a digit may be


def _choices(img, boxes: list, want: list[int]) -> dict[int, list[tuple[str, float]]]:
    """{box: [(digits, how much less likely than the reader's own reading)]} for the boxes asked for: the reading with one digit
    or separator changed to the reader's second choice. Empty when the engine doesn't give its choices."""
    import numpy as np
    out: dict[int, list[tuple[str, float]]] = {}
    with _LOCK:
        lock = _RUN_LOCKS.setdefault(("arabic", True, 0), threading.Lock())
    with lock:
        rec = _engine("arabic").text_rec
        chars = rec.postprocess_op.character
        kinds: dict[str, list[int]] = {}
        for i, ch in enumerate(chars):
            k = str(unicodedata.digit(ch)) if ch.isdigit() else "," if ch in ",.\u060c\u066b\u066c" else ""
            if k:
                kinds.setdefault(k, []).append(i)
        of = {i: k for k, at in kinds.items() for i in at}
        for n in want:
            xs, ys = [p[0] for p in boxes[n]], [p[1] for p in boxes[n]]
            cut = img[max(0, int(min(ys))):int(max(ys)) + 1, max(0, int(min(xs))):int(max(xs)) + 1]
            if min(cut.shape[:2]) < 8:
                continue
            p = np.asarray(rec.session(rec.resize_norm_img(cut, max(320 / 48, cut.shape[1] / cut.shape[0]))[None].astype(np.float32)))[0]
            seq, last = [], -1
            for step, i in enumerate(p.argmax(1)):
                if i != last and i in of:
                    odds = {k: float(np.log(p[step, at].sum() + 1e-9)) for k, at in kinds.items()}
                    seq.append((of[i], {k: odds[of[i]] - v for k, v in odds.items() if k != of[i] and odds[of[i]] - v < _UNSURE}))
                last = i
            read = [k for k, _ in seq]
            got = [("".join(read).replace(",", ""), 0.0)]
            got += [("".join([*read[:j], k, *read[j + 1:]]).replace(",", ""), c) for j, (_, more) in enumerate(seq) for k, c in more.items()]
            out[n] = got
    return out


def _proved(column: list[dict[int, float]]) -> dict[int, int]:
    """{row: figure} for the rows of a column whose figure a printed total settles. column: for each row, top to bottom, the
    figures it may be (minus for brackets) and how unlikely each is, the reader's own at 0. A total is the sum of the rows just
    above it, or of the row above it and one subtotal further up. Rows of a sum that holds as read are left alone, and a
    figure read alike in two places. In any other sum a figure changes only when that is the one change that closes it: where
    two would, neither is proof, however much likelier one looks (picking the likelier was wrong one time in six on made-up
    columns). Two figures of one sum change together only when no single change closes it."""
    own = [min(c, key=c.get) if c else None for c in column]
    held = {i for i, v in enumerate(own) if v is not None and abs(v) >= 10_000 and own.count(v) > 1}       # read alike in two places
    sums = [(range(i, j), j) for j in range(2, len(own)) for i in range(max(0, j - 14), j - 1)]
    sums += [((k, j - 1), j) for j in range(3, len(own)) for k in range(max(0, j - 14), j - 2)]       # total assets: one subtotal and the last
    sums = [(rows, j) for rows, j in sums if None not in [own[j], *(own[r] for r in rows)]]
    sums = [(rows, j) for rows, j in sums if isinstance(rows, range) or min(abs(own[r]) for r in (*rows, j)) >= 10_000]
    for rows, j in sums:
        if sum(own[r] for r in rows) == own[j]:
            held.update(rows, [j])
    found: list[dict[int, int]] = []
    for rows, j in sums:
        gap = own[j] - sum(own[r] for r in rows)
        moves = [(r, v, (v - own[r]) * (-1 if r == j else 1)) for r in (*rows, j) if r not in held for v in column[r] if v != own[r]]
        ways = [{r: v} for r, v, d in moves if d == gap]
        if not ways and len(rows) >= 4:                       # among figures of four digits two changes fit by chance too often
            long = [m for m in moves if abs(m[1]) >= 10_000]
            ways = [{a[0]: a[1], b[0]: b[1]} for k, a in enumerate(long) for b in long[k + 1:] if a[0] != b[0] and a[2] + b[2] == gap]
        if len(ways) == 1:
            found += ways
    out: dict[int, int] = {}
    for way in found:
        if all(set(o.items()) >= {(r, v) for r, v in way.items() if r in o} and set(way.items()) >= {(r, v) for r, v in o.items() if r in way}
               for o in found):
            out.update(way)
    return out


def _settled(img, txts: list[str], boxes: list) -> list[str]:
    """The pieces with each figure that a total of its column proves put in place of the one that was read, which stays beside it. On a photo the reader
    had 32,650 for the 33,650 on the page and was unsure of just that digit, and the total said which it was (27 Dec 2026)."""
    tilt, at = _tilt(boxes), {}
    for n, (t, b) in enumerate(zip(txts, boxes)):
        both = [x for x in t.strip("[]").split(" or ") if len(_figure(x)) >= 3]
        if both and len(both) == len(t.split(" or ")):
            xs = [p[0] for p in b]
            at[n] = (sum(p[1] - tilt * p[0] for p in b) / len(b), min(xs), max(xs), both)
    if len(at) < 6:
        return txts
    more = _choices(img, boxes, list(at))
    columns: list[list[int]] = []
    for n in sorted(at, key=lambda n: at[n][0]):
        _, x0, x1, _ = at[n]
        for col in columns:
            _, a0, a1, _ = at[col[-1]]
            if min(x1, a1) - max(x0, a0) > 0.5 * min(x1 - x0, a1 - a0):
                col.append(n)
                break
        else:
            columns.append([n])
    out = list(txts)
    for col in columns:
        rows = []
        for n in col:
            both = at[n][3]
            minus = -1 if any(ch in txts[n] for ch in "()") else 1
            row: dict[int, float] = {}
            for k, d in enumerate(both):
                row.setdefault(minus * int(_figure(d)), 0.01 * k)
            for d, c in more.get(n, []):
                if d:
                    row.setdefault(minus * int(d), max(c, 0.1))
            rows.append(row)
        for r, v in _proved(rows).items():
            n = col[r]
            said = f"{abs(v):,}"
            if any("\u0660" <= ch <= "\u0669" for ch in txts[n]):
                said = "".join(chr(0x660 + int(ch)) if ch.isdigit() else "\u060c" for ch in said)
            said = f"({said})" if v < 0 else said
            if str(abs(v)) not in [_figure(x) for x in at[n][3]]:
                said += f" [{BY_TOTAL} {txts[n].strip('[]')}]"         # the page itself may not add up: the reader of this says so then
            out[n] = said
    return out


def read_image(img, lang: str = "auto") -> dict:
    """OCR one image (path, bytes or PIL image). Returns {"text", "script", "confidence"}."""
    if not available():
        raise RuntimeError(missing())
    from PIL import Image
    _heif()
    if isinstance(img, (str, Path)):
        pil = Image.open(img)
    elif isinstance(img, (bytes, bytearray)):
        pil = Image.open(io.BytesIO(img))
    else:
        pil = img
    pil = pil.convert("RGB")
    if max(pil.size) > 4000:                         # keep memory and time in check on huge scans
        pil.thumbnail((4000, 4000))
    import numpy as np
    arr = np.array(pil)[:, :, ::-1]                    # RGB -> BGR for OpenCV
    want = (lang or "auto").strip().lower()
    if want not in ("auto", "multi"):
        script = EXTRA.get(want, "multi")
        txts, mean, boxes = _arabic(arr) if script == "arabic" else _run(script, arr)
        return {"text": _lines(txts, boxes), "script": script, "confidence": round(mean, 3)}
    best = ("multi",) + _run("multi", arr)
    if _weak(best[1], best[2], best[3]):
        for script in ("arabic", "cyrillic"):
            try:
                cand = (script,) + (_arabic(arr) if script == "arabic" else _run(script, arr))
            except FileNotFoundError:
                continue
            if _quality(cand) > _quality(best) * 1.05:
                best = cand
                if script == "arabic" and rtl.is_rtl("".join(cand[1])):
                    break                             # Arabic words were read: not a page in Cyrillic, and a third pass saved
    script, txts, mean, boxes = best
    return {"text": _lines(txts, boxes), "script": script, "confidence": round(mean, 3)}


def describe(img, name: str = "image", lang: str = "auto") -> str:
    """Readable OCR result for an agent."""
    if not available():
        return f"[No text read from {name}: {missing()}.]"
    try:
        r = read_image(img, lang)
    except Exception as e:  # noqa: BLE001
        return f"[OCR of {name} failed: {e}]"
    if not r["text"].strip():
        return f"[No text found in {name}.]"
    return f"Text in {name} (OCR, {r['script']} model, confidence {r['confidence']:.2f}):\n{r['text']}"


def _heif():
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()               # iPhone photos (.heic, .heif)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ocr._heif")


MAX_RENDER_PX = 4000                 # longest side of a rendered page: an A0 poster at 200 dpi would be 9000 x 13000 px


def render_scale(width_pt: float, height_pt: float, dpi: int = 200) -> float:
    """PDFium's scale for a page: `dpi`, but never more than MAX_RENDER_PX on the longest side (the OCR reads at most
    that anyway, so a big plan or poster no longer takes a third of a gigabyte to draw)."""
    return min(dpi / 72, MAX_RENDER_PX / max(1.0, width_pt, height_pt))


def pdf_page_images(path: str | Path, pages: list[int], dpi: int = 200):
    """Each page as an image, one at a time (so a long scan is never held in memory all at once): rendered with PDFium
    (works for any scan, any encoding), else the page's largest embedded image."""
    from meshpool_harness import pdfium_lock as PL
    try:
        doc = PL.checkout(path)           # the app's shared document of this file (opened under the app-wide lock)
    except Exception:  # noqa: BLE001
        doc = None
    if doc is not None:
        try:
            for i in pages:
                img = None
                with PL.LOCK:             # not held across the yield: the reader works on the image unlocked
                    if 0 <= i < len(doc):
                        try:
                            pg = doc[i]
                            try:
                                w_pt, h_pt = pg.get_size()
                                img = PL.page_image(pg, scale=render_scale(w_pt, h_pt, dpi), mode="")
                            finally:
                                pg.close()
                        except Exception:  # noqa: BLE001 - one bad page does not stop the rest
                            img = None
                if img is not None:
                    yield (i, img)
        finally:
            PL.checkin(doc)               # stays open in the shared cache until idle
        return
    from pypdf import PdfReader
    r = PdfReader(str(path))
    for i in pages:
        try:
            imgs = list(r.pages[i].images)
        except Exception:  # noqa: BLE001
            continue
        if imgs:
            big = max(imgs, key=lambda im: len(im.data))
            yield (i, big.image if getattr(big, "image", None) is not None else big.data)


os.environ.setdefault("OMP_NUM_THREADS", str(max(1, min(4, (os.cpu_count() or 2) // 2))))   # half the cores at most
