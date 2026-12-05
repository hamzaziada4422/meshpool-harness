"""Local table reading for scanned statements: OCR boxes (English model plus the Arabic model) turned into rows and columns.

    read(img)         -> {"columns": ["2024", "2023"], "rows": [{"label": ..., "values": ["1,284,560", ...]}], "units": "", "title": ""}
    quick_score(img)  -> how much readable text a (small) copy of the page holds; used to find the upright direction
    title_text(img)   -> the text in the top of a page, for naming a statement

The result has the same shape as the model's reading so the two can be compared cell by cell (scanread). Numbers are kept as
printed strings; nothing is computed or corrected here.
"""
from __future__ import annotations

import re
import statistics

from meshpool_harness import numnorm as N

_NUM = re.compile(r"^[\(\[\-\u2013\u2014\u2212]?\s*[\d][\d.,٬٫ ]*\s*[\)\]]?%?$")
_DASH = re.compile(r"^[\-\u2013\u2014\u2212]+$")
_YEAR = re.compile(r"^(19|20)\d\d$")
_AR = re.compile(r"[؀-ۿ]")
_EAST = re.compile("[\u0660-\u0669\u06F0-\u06F9]")


class Item:
    __slots__ = ("text", "conf", "x0", "y0", "x1", "y1")

    def __init__(self, text, conf, box):
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        self.text, self.conf = text, float(conf)
        self.x0, self.x1, self.y0, self.y1 = min(xs), max(xs), min(ys), max(ys)

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2

    @property
    def h(self):
        return max(1.0, self.y1 - self.y0)


def _overlap(a: Item, b: Item) -> float:
    w = min(a.x1, b.x1) - max(a.x0, b.x0)
    h = min(a.y1, b.y1) - max(a.y0, b.y0)
    if w <= 0 or h <= 0:
        return 0.0
    return (w * h) / min((a.x1 - a.x0) * a.h, (b.x1 - b.x0) * b.h)


def _run(script: str, img, cls: bool = True) -> list[Item]:
    from meshpool_harness import ocr
    try:
        r = ocr._engine(script, cls)(img)
    except FileNotFoundError:
        return []
    out = []
    boxes = r.boxes if r.boxes is not None else []
    for t, s, b in zip(r.txts or [], r.scores or [], boxes):
        if t and t.strip():
            out.append(Item(t.strip(), s, b))
    return out


def _is_number(t: str) -> bool:
    d = N.digits(t).strip()
    return bool(_DASH.match(d)) or bool(_NUM.match(d))


def _merge(a: list[Item], b: list[Item]) -> list[Item]:
    """Per box, the reading with the higher confidence. A box that holds a number is taken from the model with more
    digits when the confidences are close (the Arabic model is weaker on Latin text and the reverse)."""
    out = list(a)
    for y in b:
        hit = None
        for i, x in enumerate(out):
            if _overlap(x, y) > 0.5:
                hit = i
                break
        if hit is None:
            out.append(y)
            continue
        x = out[hit]
        if _is_number(y.text) and not _is_number(x.text):
            out[hit] = y
        elif _is_number(x.text) and not _is_number(y.text):
            continue
        elif y.conf > x.conf + 0.02:
            out[hit] = y
    return out


def items(img) -> list[Item]:
    """Every text box on the page from both readers."""
    return _merge(_run("multi", img), _run("arabic", img))


def _rows_of(its: list[Item]) -> list[list[Item]]:
    if not its:
        return []
    med = statistics.median(i.h for i in its)
    rows: list[list[Item]] = []
    for it in sorted(its, key=lambda i: i.cy):
        if rows and abs(it.cy - statistics.fmean(j.cy for j in rows[-1])) <= max(0.6 * med, 0.6 * it.h):
            rows[-1].append(it)
        else:
            rows.append([it])
    return rows


def _split_label_number(it: Item):
    """A box like "Revenue 1,284,560" is split into its label and its number."""
    m = re.match(r"^(.*?[^\d\s\(\)\-,.٬٫])\s+([\(\-]?[\d][\d.,٬٫]*\)?)$", N.digits(it.text) if False else it.text)
    return (m.group(1), m.group(2)) if m else None


def table(its: list[Item]) -> dict:
    if not its:
        return {"columns": [], "rows": [], "units": "", "title": ""}
    nums = [i for i in its if _is_number(i.text)]
    words = [i for i in its if not _is_number(i.text)]
    arabic = sum(bool(_AR.search(i.text)) for i in words) > len(words) / 2 if words else False
    rows = _rows_of(its)
    # column anchors: the years of a header row when there are at least two, else clusters of the numbers' centres
    anchors: list[float] = []
    header_idx = None
    for k, r in enumerate(rows):
        ys = [i for i in r if _YEAR.match(N.digits(i.text).strip())]
        if len(ys) >= 2:
            anchors = sorted((i.cx for i in ys), reverse=arabic)
            header_idx = k
            break
    cols = [N.digits(i.text).strip() for i in sorted((i for i in rows[header_idx] if _YEAR.match(N.digits(i.text).strip())),
                                                     key=lambda i: i.cx, reverse=arabic)] if header_idx is not None else []
    if not anchors:
        xs = sorted(i.cx for i in nums)
        med = statistics.median(i.h for i in its)
        groups: list[list[float]] = []
        for x in xs:
            if groups and x - groups[-1][-1] <= 3 * med:
                groups[-1].append(x)
            else:
                groups.append([x])
        # keep the clusters that many rows share
        anchors = [statistics.fmean(g) for g in groups if len(g) >= max(2, len(nums) // (4 * max(1, len(groups))))]
        anchors.sort(reverse=arabic)
        cols = [""] * len(anchors)
    if not anchors:
        return {"columns": [], "rows": [], "units": "", "title": ""}
    slack = 2.5 * statistics.median(i.h for i in its) + 0.4 * (min(abs(a - b) for a, b in zip(anchors, anchors[1:])) if len(anchors) > 1 else 0)
    out_rows = []
    units = ""
    title = ""
    for k, r in enumerate(rows):
        if k == header_idx:
            continue
        cells: list = [None] * len(anchors)
        label_parts = []
        extra: list[Item] = []
        for it in sorted(r, key=lambda i: i.cx):
            if _is_number(it.text):
                if _EAST.search(it.text) and not _YEAR.match(N.digits(it.text).strip()):
                    continue            # the Arabic reader scrambles Eastern digits: it abstains rather than add noise
                j = min(range(len(anchors)), key=lambda c: abs(anchors[c] - it.cx))
                if abs(anchors[j] - it.cx) <= slack + (it.x1 - it.x0) / 2:
                    if cells[j] is None:
                        cells[j] = it.text
                    else:
                        extra.append(it)
                    continue
            sp = _split_label_number(it)
            if sp:
                label_parts.append((it.cx, sp[0]))
                j = min(range(len(anchors)), key=lambda c: abs(anchors[c] - it.x1))
                if cells[j] is None:
                    cells[j] = sp[1]
                continue
            label_parts.append((it.cx, it.text))
        label_parts.sort(key=lambda t: t[0], reverse=arabic)
        label = " ".join(t for _, t in label_parts).strip()
        if not any(cells):
            if not units and re.search(r"(thousand|million|000|آلاف|الاف|ملايين|SAR|USD|ريال|\$)", label, re.I) and k < 6:
                units = label
            elif not title and not out_rows:
                title = label
            if label and not out_rows:
                continue
        out_rows.append({"label": label, "values": cells})
    return {"columns": cols, "rows": out_rows, "units": units, "title": title}


def read(img) -> dict:
    return table(items(img))


def quick_score(img) -> float:
    """Readable text on a reduced copy of the page: confidence-weighted character count of the multilingual reader only."""
    import numpy as np
    a = np.asarray(img)
    h, w = a.shape[:2]
    scale = 900.0 / max(h, w)
    if scale < 1:
        import cv2
        a = cv2.resize(a, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    its = _run("multi", a, False) + _run("arabic", a, False)
    return sum(i.conf ** 2 * len(re.sub(r"[^\w]", "", i.text)) for i in its
               if i.conf >= 0.75 and (i.x1 - i.x0) >= 1.5 * i.h)


def title_text(img) -> str:
    """The text of the top fifth of the page, lines top to bottom."""
    import numpy as np
    a = np.asarray(img)
    top = a[: max(1, a.shape[0] // 5)]
    its = items(top)
    lines = _rows_of(its)
    return "\n".join(" ".join(i.text for i in sorted(r, key=lambda i: i.cx)) for r in lines)
