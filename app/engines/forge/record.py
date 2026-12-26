"""What was asked and what the workbooks hold, for whoever plans pages: the one door from the planners to the job sheet
(engines/review/job.py) and the figure book (engines/sheets/book.py). Their shapes are settled in docs/plan/finance/shape.md.

    sheet(folder)             the chat's job sheet, or None
    book(folder)              the chat's figure book, or None
    limit(sheet, kind)        (number, unit, hard) or None
    decisions(sheet)          the decisions that still stand
    fill(text, book)          (text with its {{figures}} put in, what was used, what is not in the book)
    fill_all(anything, book)  the same for every text of a page
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

try:
    from engines.review import job as JOB
except ImportError:                                        # not joined yet: the file itself, read as its shape says
    JOB = None
try:
    from engines.sheets import book as BOOK
except ImportError:
    BOOK = None

REF = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")


def _places(folder) -> list:
    """Where a chat keeps its records: under its id, then in the folder a build was given and those above it."""
    out: list = [os.environ["MH_CHAT_ID"]] if os.environ.get("MH_CHAT_ID") else []
    if folder:
        p = Path(folder).resolve()
        for d in (p, *list(p.parents)[:3]):
            out += [d / ".meshpool", d]
    return out


def _read(folder, name: str, module) -> dict | None:
    for at in _places(folder):
        try:
            if module is not None and hasattr(module, "load"):
                got = module.load(at)
            else:
                got = json.loads((Path(at) / name).read_text(encoding="utf-8")) if isinstance(at, Path) and (at / name).is_file() else None
        except (OSError, ValueError):
            got = None
        if isinstance(got, dict) and got:
            return got
    return None


def sheet(folder=None, chat: str | None = None) -> dict | None:
    if chat and JOB is not None and (got := JOB.load(chat)):
        return got
    return _read(folder, "job.json", JOB)


def book(folder=None) -> dict | None:
    return _read(folder, "book.json", BOOK)


def limit(sh: dict | None, kind: str) -> tuple[float, str, bool] | None:
    """The length asked for: (2, "slide", True)."""
    if not sh:
        return None
    if JOB is not None and hasattr(JOB, "limit"):
        got = JOB.limit(sh, kind)
        return (got.n, got.unit, bool(got.hard)) if got else None
    for f in reversed(sh.get("files") or []):
        if f.get("kind") == kind and f.get("limit") and f.get("state") != "dropped":
            return f["limit"], f.get("unit") or "", f.get("hard") is not False
    return None


def fewest(sh: dict | None, kind: str, n: int) -> int:
    """The fewest pages when n is the limit: "at most three" may be two, "three slides" is three."""
    f = next((f for f in reversed((sh or {}).get("files") or []) if f.get("kind") == kind and f.get("limit") and f.get("state") != "dropped"), {})
    least = f.get("least")
    return min(n, max(1, int(least))) if isinstance(least, (int, float)) and least else 1 if f.get("most") else n


def decisions(sh: dict | None) -> list[dict]:
    gone = {str(d.get("id")) for d in (sh or {}).get("dropped") or [] if isinstance(d, dict) and d.get("id")}
    return [d for d in (sh or {}).get("decisions") or [] if isinstance(d, dict) and str(d.get("question") or d.get("answer") or "").strip()
            and str(d.get("id")) not in gone and d.get("state") != "dropped"]


def _named(ref: str, figures: list[dict]) -> list[dict]:
    hit = [f for f in figures if f.get("id") == ref]
    if hit:
        return hit
    parts = [p.strip().lower() for p in ref.split("|")]
    out = [f for f in figures if str(f.get("name") or "").strip().lower() == parts[0]]
    for p in parts[1:]:
        out = [f for f in out if p in (str(f.get("case") or "").strip().lower(), str(f.get("date") or "").strip().lower())]
    return out


def written(f: dict) -> str:
    """A figure of the book as it is written on a page."""
    if f.get("text"):
        return str(f["text"])
    v, unit = f.get("value"), str(f.get("unit") or "")
    if not isinstance(v, (int, float)):
        return str(v)
    dec = len(m.group(1)) if (m := re.search(r"\.(0+)", str(f.get("format") or ""))) else 0
    if unit == "%":
        return f"{v * 100:,.{dec}f}%"
    m = re.match(r"([^\w\s%]{0,3})(.*)", unit)
    sign = "-" if v < 0 else ""
    return f"{sign}{m.group(1)}{abs(v):,.{dec}f}{m.group(2)}"


def figure(ref: str, bk: dict | None) -> dict | None:
    """A figure of the book as a number: {"id", "n", "unit", "places"}. A percentage is stored as a fraction there and is 8.9 here."""
    if BOOK is not None:
        f = BOOK.resolve(ref, bk)[0] if (bk or {}).get("figures") else None
    else:
        hit = _named(ref, (bk or {}).get("figures") or [])
        f = hit[0] if len(hit) == 1 else None
    if not f or not isinstance(f.get("value"), (int, float)):
        return None
    unit = str(f.get("unit") or "")
    return {**f, "n": round(f["value"] * (100 if unit == "%" else 1), 10), "unit": unit, "places": len(re.sub(r"[^0#]", "", str(f.get("format") or "0").split(";")[0].partition(".")[2]))}


def _in_the_pages_words(text: str, used: list[dict]) -> str:
    """The book writes a figure in English. A page in another language writes it its own way: 8,9 %, 1 200 M€."""
    from . import amount as A
    tongue = A.lang()
    if tongue in ("", "en"):
        return text
    was = A.LANG.set("en")
    try:
        for u in sorted(used, key=lambda u: -u.get("at", 0)):
            a, at = A.read(u["text"]), u.get("at", -1)
            if a.n is not None and at >= 0 and text[at:at + len(u["text"])] == u["text"]:
                own = A.say(a.n, a.places, a.unit, tongue)
                text, u["text"] = text[:at] + own + text[at + len(u["text"]):], own
    finally:
        A.LANG.reset(was)
    return text


def fill(text: str, bk: dict | None) -> tuple[str, list[dict], list[str]]:
    """unknown: for each name that is no single figure of the book, what its writer is told."""
    if "{{" not in str(text):
        return text, [], []
    if BOOK is not None and hasattr(BOOK, "fill"):
        text, used, lost = BOOK.fill(text, bk, "en")       # one way for all of the page: the next lines write it in the page's own
        near = {u["said"]: u.get("near") or [] for u in lost}
        names = dict.fromkeys([*near, *(m.group(1) for m in REF.finditer(text))])
        return _in_the_pages_words(text, used), used, [n + (f" (near it: {'; '.join(near[n][:4])})" if near.get(n) else "") for n in names]
    used, unknown = [], []
    figures = (bk or {}).get("figures") or []

    def put(m):
        hit = _named(m.group(1), figures)
        if len(hit) != 1:
            unknown.append(m.group(1))
            return m.group(0)
        used.append({"id": hit[0].get("id"), "text": written(hit[0])})
        return written(hit[0])
    return REF.sub(put, str(text)), used, unknown


def fill_all(x, bk: dict | None) -> tuple[object, list, list]:
    if isinstance(x, str):
        return fill(x, bk)
    if isinstance(x, (list, dict)):
        used, unknown = [], []
        items = list(x.items()) if isinstance(x, dict) else list(enumerate(x))
        out = {} if isinstance(x, dict) else [None] * len(x)
        for k, v in items:
            out[k], u, n = fill_all(v, bk)
            used += u
            unknown += n
        return out, used, unknown
    return x, [], []


def figures_txt(bk: dict | None, most: int = 260) -> str:
    """The book for a writer: one line a figure, with the name to refer to it by."""
    out = []
    for f in ((bk or {}).get("figures") or [])[:most]:
        about = " | ".join(str(f.get(k)) for k in ("name", "case", "date") if str(f.get(k) or "").strip())
        out.append(f"{{{{{f.get('id')}}}}} {about}: {written(f)}" + (" (assumed)" if f.get("from") == "assumed" else ""))
    return "\n".join(out)
