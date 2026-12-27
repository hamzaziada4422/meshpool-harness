"""From a figure on the screen to its cell: what the page asks about the figure book of a chat (book.json, docs/plan/finance/shape.md section 2).

    view(session) -> {"k"} | None            the book as the page's poll carries it: k changes when the book does; None without a book
    answer(session, body) -> dict            POST /api/agent/<id>/figures, op:
        find  {said: [{text, near}]}         -> {ids: [id or None]}   the figures a reply names
        card  {id}                           -> the figure: value, case, cell, where it comes from, where it is used
        page  {root, path}                   -> {pages: {"0": [{id, text, x, y, w, h, top, bottom}]}}   where the figures of a file stand on its pages,
                                                in parts of the page; top and bottom are of the whole sentence. Worked out when a preview asks, never before.

The book is the work of engines/sheets/book.py, and its own reading is used where it is there. A figure that could be one of two is not marked."""
from __future__ import annotations

import re
import threading
import time
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed
from meshpool_harness.ui import job_api as J

_rows = J._rows

MOST_FIND, MOST_PAGES, MOST_ROWS = 80, 60, 60
LOOK_EVERY = 4                          # seconds between two looks at the workbooks of an open chat
_END = re.compile(r"[.!?\u061f]['\")\u201d]?\s|\n\s*\n")
_SEEN: dict = {}                       # (file key, book stamp) -> pages


def _engine():
    try:
        from engines.sheets import book
        return book
    except ImportError:                # the book is written by a later part of the app: its record alone is enough
        return None


def view(s) -> dict | None:
    """The book for the page of a chat: read again only when it changed, because the page asks every few seconds."""
    try:
        stamp = J._stamp(s.id)[1]
        if not stamp:
            return None
        _look(s)
        kept = s.__dict__.get("_book_view")
        if not kept or kept[0] != stamp:
            book = _load(s.id)
            inputs = [{k: str(r.get(k) or "") for k in ("name", "new")} for r in _change(book)["inputs"]]
            kept = s.__dict__["_book_view"] = (stamp, {"k": f"{stamp[0]}-{stamp[1]}", "stale": stale(s.id, book), "inputs": inputs})
        return kept[1]
    except Exception as e:  # noqa: BLE001 - a record that cannot be read never keeps a chat from opening
        swallowed(e, "ui.figure_api.view")
        return None


def _load(chat) -> dict:
    return J._load(chat, "book.json") or {}


def stale(chat, book: dict) -> list[dict]:
    """The files that still say a figure the workbook no longer has: [{"path", "name", "figures": [{"text", "now", "name"}]}]."""
    eng = _engine()
    if eng and hasattr(eng, "marks"):
        return eng.marks(chat)
    gone = {(r["id"], _flat(r["old"])): r for r in [*_change(book)["inputs"], *_change(book)["moved"]] if r.get("id") and r.get("old") and r.get("old") != r.get("new")}
    out: dict = {}
    for u in _rows(book, "used"):
        if r := gone.get((u.get("id"), _flat(u.get("text")))):
            rows = out.setdefault(str(u.get("file")), [])
            one = {"text": str(u.get("text")), "now": str(r.get("new") or ""), "name": str(r.get("name") or "")}
            if one not in rows:
                rows.append(one)
    return [{"path": k, "name": Path(k).name, "figures": v[:20]} for k, v in out.items()]


def _look(s) -> None:
    """A workbook saved outside the app, in Excel, while nothing runs here: the book is brought up to it, so the files that use it can say so."""
    eng, now = _engine(), time.monotonic()
    if not eng or not hasattr(eng, "refresh") or s.__dict__.get("_turn_open") or now < s.__dict__.get("_book_look", 0):
        return
    s.__dict__["_book_look"] = now + LOOK_EVERY
    root, seen = Path(s.workdir), {}
    for k in _load(s.id).get("files") or {}:
        try:
            seen[k] = (root / k).stat().st_mtime_ns
        except OSError:
            continue
    if seen != s.__dict__.get("_book_files"):
        s.__dict__["_book_files"] = seen
        threading.Thread(target=_refresh, args=(eng, s.id, root), daemon=True).start()


def _refresh(eng, chat, root) -> None:
    try:
        eng.refresh(chat, root)
    except Exception as e:  # noqa: BLE001 - a workbook that is half saved is read again at its next change
        swallowed(e, "ui.figure_api.refresh")


def _by(book: dict) -> dict:
    out: dict = {}
    for f in _rows(book, "figures"):
        out.setdefault(str(f.get("id")), f)
    return out


def written(f: dict) -> str:
    """The value as a reader writes it, when no file says it already."""
    v, unit, fmt = f.get("value"), str(f.get("unit") or ""), str(f.get("format") or "")
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return str(v if v is not None else "")
    share = unit == "%" or "%" in fmt
    m = re.search(r"0\.(0+)", fmt)
    n = v * 100 if share else v
    t = f"{abs(n):,.{len(m.group(1)) if m else 2}f}"
    t = t if m else t.rstrip("0").rstrip(".")
    head = re.match(r"[$\u20ac\u00a3\u00a5]|[A-Z]{3}\b", unit)
    tail = "%" if share else unit[head.end():].strip() if head else unit
    lead = (head.group(0) + (" " if len(head.group(0)) > 1 else "")) if head else ""
    return f"{'-' if n < 0 else ''}{lead}{t}{tail if len(tail) <= 2 else ' ' + tail}"


def _shown(f: dict, uses: list[dict], change: dict) -> str:
    eng = _engine()
    if eng and hasattr(eng, "show"):
        try:
            return eng.show(f)
        except Exception as e:  # noqa: BLE001 - the record is enough
            swallowed(e, "ui.figure_api.show")
    new = next((str(r["new"]) for r in [*change["inputs"], *change["moved"]] if r.get("id") == f.get("id") and r.get("new")), "")      # a file may still say the old one
    return new or next((str(u["text"]) for u in reversed(uses) if u.get("id") == f.get("id") and u.get("text")), "") or written(f)


def _flat(t) -> str:
    return re.sub(r"\s+", " ", str(t).replace("\u2212", "-").replace("\u00a0", " ")).strip()


def find(book: dict, said: list) -> list:
    """For each written figure its id, or None when it is in no workbook or could be one of several."""
    eng, uses = _engine(), _rows(book, "used")
    texts: dict = {}
    for u in uses:
        texts.setdefault(_flat(u.get("text")), set()).add(u.get("id"))
    for f in _rows(book, "figures"):
        texts.setdefault(_flat(written(f)), set()).add(f.get("id"))
    out, until = [], time.monotonic() + 3
    for x in said[:MOST_FIND]:
        text, near = str((x or {}).get("text") or "")[:60], str((x or {}).get("near") or "")[:400]
        got = None
        if eng and hasattr(eng, "find") and time.monotonic() < until:
            try:
                got = (eng.find(text, near, book) or {}).get("id")
            except Exception as e:  # noqa: BLE001
                swallowed(e, "ui.figure_api.find")
        elif not eng:
            ids = texts.get(_flat(text)) or set()
            got = next(iter(ids)) if len(ids) == 1 else None
        out.append(got)
    return out


def card(book: dict, fid: str) -> dict:
    f = _by(book).get(str(fid))
    if not f:
        raise ValueError("This figure is no longer in the workbook.")
    uses = [u for u in _rows(book, "used") if u.get("id") == f.get("id")]
    made = [m if isinstance(m, dict) else {"name": str(m)} for m in f.get("made_from") or []][:4]
    return {"id": f["id"], "text": _shown(f, uses, _change(book)), **{k: str(f.get(k) or "") for k in ("name", "case", "date", "file", "sheet", "cell", "source")},
            "from": str(f.get("from") or ""), "made_from": [{"name": str(m.get("name") or ""), "value": str(m.get("text") or m.get("value") or "")} for m in made],
            "used": list(dict.fromkeys(Path(str(u.get("file") or "")).name for u in uses if u.get("file")))[:4]}


# ---- what a turn changed ---------------------------------------------------------------------------------------------------------
def _change(book: dict | None) -> dict:
    c = (book or {}).get("change")
    c = c if isinstance(c, dict) else {}
    keep = {"inputs": ("id", "name", "old", "new"), "moved": ("id", "name", "case", "old", "new", "files"), "words": ("id", "file", "place", "old", "new")}
    return {k: [{x: r[x] for x in names if r.get(x) not in (None, "")} for r in _rows(c, k)][:MOST_ROWS] for k, names in keep.items()}


def ended(s) -> None:
    """At the end of a turn that changed the figures: one "changed" event with what the person changed, what moved with it and the words that changed."""
    try:
        turn, stamp = s.__dict__.get("_turn_t0"), J._stamp(s.id)[1]
        if not turn or not stamp or stamp[0] < turn * 1e9:
            return
        now = _change(_load(s.id))
        last = next((e for e in reversed(s.events) if e.get("type") == "changed"), {})
        if any(now.values()) and any(now[k] != last.get(k) for k in now):
            s.emit({"type": "changed", **now})
    except Exception as e:  # noqa: BLE001 - a record that cannot be read never keeps a turn from ending
        swallowed(e, "ui.figure_api.ended")


# ---- where the figures of a file stand on its pages ------------------------------------------------------------------------------
def _same(a, b) -> bool:
    """One file, said from its folder or from a folder over it."""
    a, b = (str(x or "").replace("\\", "/") for x in (a, b))
    return bool(a and b) and (a == b or a.endswith("/" + b) or b.endswith("/" + a))


def _pdf(root: str, rel: str) -> tuple[Path, str] | None:
    """The pages the preview shows of a file, when they are drawn already."""
    from meshpool_harness.ui import previews as PV
    p = PV.resolve(root, rel)
    if PV.kind_of(p) == "pdf":
        return p, PV._key(p)
    st = PV._office_state(p) if PV.kind_of(p) == "office" else {}
    return (PV._dir() / st["key"] / "doc.pdf", st["key"]) if st.get("state") == "ready" else None


def _hits(page: str, text: str) -> list[tuple[int, int]]:
    """Where a written figure stands in a page's text, whole: 1.31x is not found in 11.31x, nor 8% in 8%-9%."""
    rx = r"\s*".join(re.escape(c) if c != "-" else r"[-\u2212\u2013]" for c in re.sub(r"\s+", "", text))
    return [m.span() for m in re.finditer(rf"(?<![\w.,]){rx}(?![\w%]|[.,]\d)", page)] if rx else []


def _sentence(page: str, a: int, b: int) -> tuple[int, int]:
    lo = max((m.end() for m in _END.finditer(page, max(0, a - 400), a)), default=max(0, a - 400) if a > 400 else 0)
    m = _END.search(page, b, min(len(page), b + 400))
    return lo, m.start() + 1 if m else min(len(page), b + 400)


def _rects(tp, a: int, b: int) -> list[tuple]:
    return [tp.get_rect(i) for i in range(tp.count_rects(a, b - a))] if b > a else []


def pages(book: dict, root: str, rel: str) -> dict:
    from meshpool_harness import pdfium_lock as PL
    uses = [u for u in _rows(book, "used") if u.get("text") and _same(u.get("file"), rel)]
    got = _pdf(root, rel) if uses else None
    if not got:
        return {}
    texts: dict = {}
    for u in uses:
        texts.setdefault(_flat(u["text"]), []).append(str(u.get("id")))
    out: dict = {}
    with PL.document(got[0]) as doc:
        found: dict = {t: [] for t in texts}
        kept = []
        try:
            for n in range(min(len(doc), MOST_PAGES)):
                pg = doc[n]
                tp = pg.get_textpage()
                kept.append((pg, tp, tp.get_text_range()))
                for t, hits in found.items():
                    hits += [(n, a, b) for a, b in _hits(kept[-1][2], t)]
            for t, hits in found.items():
                ids = texts[t]
                one = len(set(ids)) == 1
                if not one and len(ids) != len(hits):
                    continue                              # the same words for two figures, and no telling which is which
                for i, (n, a, b) in enumerate(hits):
                    if spot := _spot(kept[n], a, b):
                        out.setdefault(str(n), []).append({"id": ids[0 if one else i], "text": t, **spot})
        finally:
            for pg, tp, _ in kept:
                tp.close()
                pg.close()
    return out


def _spot(page: tuple, a: int, b: int) -> dict | None:
    """The box of the characters a..b, and the top and bottom of their sentence, in parts of the page from its top left."""
    pg, tp, text = page
    w, h = max(1.0, pg.get_width()), max(1.0, pg.get_height())
    box = _rects(tp, a, b)                                # left, bottom, right, top
    if not box:
        return None
    x0, y1, x1, y0 = min(r[0] for r in box), min(r[1] for r in box), max(r[2] for r in box), max(r[3] for r in box)
    near = [r for r in _rects(tp, *_sentence(text, a, b)) if abs(r[3] - y0) < h / 3]
    return {k: round(v, 4) for k, v in {"x": x0 / w, "y": 1 - y0 / h, "w": (x1 - x0) / w, "h": (y0 - y1) / h,
                                        "top": 1 - max([y0, *[r[3] for r in near]]) / h, "bottom": 1 - min([y1, *[r[1] for r in near]]) / h}.items()}


def answer(s, b: dict) -> dict:
    book, op = _load(s.id), str(b.get("op") or "")
    if op == "find":
        return {"ids": find(book, b.get("said") if isinstance(b.get("said"), list) else [])}
    if op == "card":
        return card(book, str(b.get("id") or ""))
    if op == "page":
        root, rel = str(b.get("root") or ""), str(b.get("path") or "")
        try:
            key = (str(root), rel, (_pdf(root, rel) or ("", ""))[1], J._stamp(s.id)[1])
            if key not in _SEEN:
                if len(_SEEN) > 32:
                    _SEEN.clear()
                got = pages(book, root, rel)
                old = {_flat(x["text"]): x["now"] for f in stale(s.id, book) if _same(f["path"], rel) for x in f["figures"]}
                for spot in [x for page in got.values() for x in page if x["text"] in old]:
                    spot["now"] = old[spot["text"]]          # what the workbook says today
                if not key[2]:
                    return {"pages": {}, "wait": bool(_rows(book, "used"))}
                _SEEN[key] = got
            return {"pages": _SEEN[key]}
        except Exception as e:  # noqa: BLE001 - a page without marks is still a page
            swallowed(e, "ui.figure_api.page")
            return {"pages": {}}
    raise ValueError("Unknown request.")
