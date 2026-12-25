"""Does a deck brief's number series match the workbook it says it comes from?

Edita/Ferrari, 0.0.29: the brief for a Ferrari and Pirelli deck gave Pirelli the revenue row of Ferrari's sheet, Ferrari the
net income of Pirelli's, and an EBITDA series that is in no cell. The workbook was read correctly (a whole-workbook read
was cut at 200k characters, so the model grepped one sheet, and kept the wrong company's label). A deck built on that
brief is wrong on every slide. This reads the workbook's own rows (openpyxl, values) and checks each line of the request
that holds a series of four or more amounts:
  * "not in the workbook": fewer than half of the numbers are in any single row or column, and not all of them are cells;
  * "wrong company": the numbers are one row's, on sheets that name another company than the line does.
A brief may count in pounds what the workbook counts in thousands: a whole series may differ by a thousand or a million.
It returns problems in words; the caller refuses the build and says to read the sheet by name. MH_FIGURE_AUDIT=0 off."""
from __future__ import annotations

import re
from pathlib import Path

_NUM = re.compile(r"(?<![\w.])-?\(?\d[\d,]*(?:\.\d+)?\)?(?![\w])")
MIN_SERIES = 4
MAX_ROWS = 20000
FEW_CELLS = 500                                      # in more cells than this, any figure is near some cell


def _nums(text: str) -> list[float]:
    out = []
    for m in _NUM.finditer(text or ""):
        t = m.group(0).replace(",", "").strip("()")
        try:
            v = float(t)
        except ValueError:
            continue
        if abs(v) >= 100 and not (1900 <= abs(v) <= 2100 and float(v).is_integer()):
            out.append(v)
    return out


def _close(a: float, b: float, scale: float = 1.0) -> bool:
    return abs(a / scale - b) <= max(0.5 / scale, abs(b) * 0.005)


def _hits(series: list[float], nums: list[float]) -> int:
    """How many figures of the series are among nums. In another unit than the brief's, nearly all of them must be."""
    best = 0
    for scale in (1.0, 1e3, 1e6, 1e-3, 1e-6):
        n = sum(1 for v in series if any(_close(v, w, scale) for w in nums if w))
        if n > best and (scale == 1.0 or n >= 0.8 * len(series)):
            best = n
    return best


def rows_of(path: Path) -> list[dict]:
    """The rows of a workbook with 4 or more numbers, and the runs of 4 or more numbers below each other in a column:
    {sheet, label, nums, names} (label: the first words of the row, or the heading over the run; names: the words of the
    sheet's first 40 rows, lowercase, for telling which company a sheet is about)."""
    try:
        from meshpool_harness import xl_open
        wb = xl_open.open_rows(path, data_only=True, sized=False)
    except Exception:  # noqa: BLE001 - an unreadable file is simply not audited
        return []
    out, seen, cells = [], 0, []
    for ws in wb.worksheets:
        words: set = set()
        rows, runs, heads = [], {}, {}

        def close(col):
            nums = runs.pop(col, [])
            if len(nums) >= MIN_SERIES:
                rows.append({"sheet": ws.title, "label": heads.get(col, ""), "nums": nums})
        for r, row in enumerate(ws.iter_rows(values_only=True)):
            seen += 1
            if seen > MAX_ROWS * 4:
                break
            nums = []
            for col, c in enumerate(row):
                if isinstance(c, (int, float)) and not isinstance(c, bool):
                    nums.append(float(c))
                    cells.append(float(c))
                    runs.setdefault(col, []).append(float(c))
                    continue
                close(col)
                if isinstance(c, str) and c.strip():
                    heads[col] = c.strip()
                    if r < 40:
                        words.update(re.findall(r"[a-z]{4,}", c.lower()))
            for col in [k for k in runs if k >= len(row)]:
                close(col)
            label = next((str(c).strip() for c in row if isinstance(c, str) and c.strip()), "")
            if len(nums) >= MIN_SERIES:
                rows.append({"sheet": ws.title, "label": label, "nums": nums})
        for col in list(runs):
            close(col)
        for x in rows:
            x["names"] = words | set(re.findall(r"[a-z]{4,}", ws.title.lower()))
        out += rows
        if len(out) > MAX_ROWS:
            break
    if len(cells) <= FEW_CELLS:                      # figures named one by one, each from its own place
        out.append({"sheet": "", "label": "", "nums": cells, "names": set(), "cells": True})
    return out


def audit(request: str, paths: list, asked: str = "") -> list[str]:
    """Problems with the request's series against the workbooks among paths (empty: fine, or nothing to check)."""
    xl = [Path(p) for p in paths or [] if str(p).lower().endswith((".xlsx", ".xlsm"))]
    if not xl:
        return []
    rows = [r for p in xl for r in rows_of(p)]
    if not rows:
        return []
    caps = {w.lower() for w in re.findall(r"\b[A-Z][a-z]{3,}\b", request or "")}
    problems = _equal_series(request or "", caps)
    for raw in (request or "").splitlines():
        line = raw.strip()
        series = _nums(line)
        if len(series) < MIN_SERIES:
            continue
        best, best_hit = None, 0
        for r in rows:
            hit = _hits(series, r["nums"]) if not r.get("cells") else \
                len(series) * all(any(abs(v - w) <= 0.5 for w in r["nums"]) for v in series)
            if hit > best_hit:
                best, best_hit = r, hit
        share = best_hit / len(series)
        if share < 0.5:
            problems.append(f"\"{line[:110]}\": these figures are not in any row or column of the workbook")
            continue
        if share >= 0.8 and best is not None and not best.get("cells"):
            mentioned = {w for w in caps if w in line.lower()}
            holders = {w for w in mentioned if w in best["names"]}
            if mentioned and not holders:
                other = sorted(w for w in caps if w in best["names"])
                if other:
                    problems.append(f"\"{line[:110]}\": these figures are the row \"{best['label'][:40]}\" on sheet "
                                    f"\"{best['sheet']}\", which is about {', '.join(other)}, not "
                                    f"{', '.join(sorted(mentioned))}")
    return problems[:6]


_ANY = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?%?(?![\w])")


def _equal_series(request: str, caps: set) -> list[str]:
    """Two companies given the same series of three or more numbers of any size, as a margin of 26.3% 26.7% 27.2%
    for both (the Ferrari/Pirelli brief): one of them is copied from the other."""
    seen: dict = {}
    out = []
    for raw in request.splitlines():
        line = raw.strip()
        who = sorted(w for w in caps if w in line.lower())
        vals = tuple(m.group(0).replace(",", "") for m in _ANY.finditer(line))
        vals = tuple(v for v in vals if not re.fullmatch(r"(?:19|20)\d\d", v))
        if len(vals) < 3 or len(who) != 1:
            continue
        prior = seen.get(vals)
        if prior and prior != who[0]:
            out.append(f"\"{line[:110]}\": the same figures as {prior}'s line; one of the two is copied from the other")
        seen.setdefault(vals, who[0])
    return out
