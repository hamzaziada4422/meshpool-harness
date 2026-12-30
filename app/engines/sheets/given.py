"""Lines of a builder's inputs that the builder takes up nowhere.

30 Dec 2026: an earn-out of 250 and a senior note rate of 21% went into the buyout recipe, no formula read them, and
nothing said so. A recipe compares what it was given with the names it reads: not_used() gives one sentence for each line
left over, and tell() writes them on the Cover. A name that is near a known one is suggested and never applied.

The functions between the two lines are the same, letter for letter, as in the DCF kit
(defaults/skills/dcf-model/kit/dcf_kit.py), which also runs where this package can't be imported.
"""
from __future__ import annotations

import difflib
import re

ITEM = {"value": None, "source": None, "rationale": None}              # a figure with where it comes from


def names(*keys, **groups) -> dict:
    """The names a builder reads, as not_used() takes them: plain lines, and groups of lines under their name."""
    return {**dict.fromkeys(keys), **groups}


# ----------------------------------------------------------------------------------------------- as in dcf_kit.py
_NOTE = {"note", "notes", "comment", "comments", "source", "sources", "rationale", "reason", "why", "remark", "remarks",
         "description", "url", "link", "quote", "explanation"}          # the last word of a name that explains a figure
_BESIDE = {"date", "as_of", "page", "pages", "file", "cell", "unit", "units", "label", "name", "currency", "country",
           "sector", "industry", "exchange", "basis", "confidence", "status", "retrieved", "accessed", "document",
           "period", "id", "type", "method", "ticker"}                  # beside one figure, or in a row of a list
_ABOUT = {"ticker", "country", "exchange", "sector", "industry", "isin", "author", "analyst", "prepared_by", "client",
          "website", "language", "version"}                             # text about the company, at the top


def _norm(name) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def _is_note(name, v, tree, where, row) -> bool:
    n = _norm(name)
    if str(name).startswith("_") or n.rpartition("_")[2] in _NOTE:
        return True
    if "value" in tree or row:
        return n in _BESIDE
    return isinstance(v, str) and n in (_ABOUT if not where else {"date", "as_of"})


def _left(given, tree, where=(), who="", row=False):
    """(where, name, value, whose) of every line of `given` that `tree` has no place for."""
    if isinstance(tree, list):
        for i, r in enumerate(given if isinstance(given, list) else [], 1):
            if isinstance(r, dict):
                whose = next((str(r[k]) for k in ("name", "label", "target") if r.get(k)), f"no. {i}")
                yield from _left(r, tree[0], where, whose, True)
    elif isinstance(given, dict) and isinstance(tree, dict):
        for k, v in given.items():
            if k in tree:
                yield from _left(v, tree[k], (*where, k), who)
            elif not (_empty(v) or _is_note(k, v, tree, where, row)):
                yield where, str(k), v, who


def _empty(v) -> bool:
    if isinstance(v, dict):
        return _empty(v["value"]) if "value" in v else all(_empty(x) for x in v.values())
    return all(_empty(x) for x in v) if isinstance(v, (list, tuple)) else v is None or v is False or v == ""


def _shown(v) -> str:
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int, float)):
        return f"{v:,.15g}"
    if isinstance(v, dict):
        return _shown(v["value"]) if "value" in v else ", ".join(f"{k} {_shown(x)}" for k, x in v.items()
                                                                 if not _empty(x))[:200]
    if isinstance(v, (list, tuple)):
        return ", ".join(_shown(x) for x in v[:12]) + (f" and {len(v) - 12} more" if len(v) > 12 else "")
    return "none" if v is None else str(v)[:80]


def _places(tree, where=()):
    tree = tree[0] if isinstance(tree, list) else tree
    if isinstance(tree, dict) and "value" not in tree:
        for k, t in tree.items():
            yield where, k
            yield from _places(t, (*where, k))


def _meant(name, where, tree, labels, aliases) -> str:
    """The line that was probably meant: the same place first, then the others. "" when none is near."""
    n, every = _norm(name), list(_places(tree))
    if not n:                                                   # a name in another script: nothing to compare
        return ""
    also = aliases.get(n) or next((k for a, k in aliases.items() if "_" in a and n.startswith(a + "_")), ())
    also = (also,) if isinstance(also, str) else also
    at = tree
    for k in where:
        at = at[0] if isinstance(at, list) else at
        at = at[k]
    if isinstance(at, dict) and "value" in at:                  # beside one figure: "amount" for its value, nothing else
        return "value" if n in ("amount", "val", "figure", "number") else ""
    tests = ((lambda k: n in (_norm(k), _norm(labels.get(k, ""))), 2, 2), (lambda k: k in also, 3, 3),
             (lambda k: set(n.split("_")) <= set(k.split("_")), 2, 1))
    for test, most_here, most_there in tests:
        for here, most in ((True, most_here), (False, most_there)):
            hits = [(w, k) for w, k in every if (w == where) is here and test(k)]
            if 0 < len(hits) <= most:
                said = [k + (f" in {w[-1]}" if w and not here else "") for w, k in hits]
                return ", ".join(said[:-1]) + (" or " if len(said) > 1 else "") + said[-1]
    return next(iter(difflib.get_close_matches(n, [k for w, k in every if w == where], 1, 0.8)), "")


def not_used(given, tree, labels, aliases) -> list:
    """One sentence for every line of `given` that `tree` has no place for: its name, where it stood, its value (one line
    for the same name in every row of a list) and the name that was probably meant, which is never applied."""
    lines, out = {}, []
    for where, name, v, who in _left(given, tree):
        lines.setdefault((where, name), []).append(_shown(v) + (f" for {who}" if who else ""))
    for (where, name), vals in lines.items():
        near = _meant(name, where, tree, labels, aliases)
        name = name if re.fullmatch(r"[\w.-]+", name) else f'"{name}"'
        out.append(f"Not used: {name}{' in ' + ', '.join(where) if where else ''} ({'; '.join(vals)}). The model has no "
                   "line of that name." + (f" Did you mean {near}?" if near else ""))
    return out


# ----------------------------------------------------------------------------------------------------------------------
def span_left(spec: dict, first: int, years: int, num) -> list:
    """The open points for a first year and a number of years a recipe can't take as given. num: its reader of numbers."""
    out, y0, n = [], num(spec.get("first_year")), num(spec.get("years"))
    if y0 not in (None, 0.0, float(first)):
        out.append(f"Not used: first_year ({spec['first_year']}) is no calendar year. The forecast starts in {first}.")
    if n and int(n) != years:
        out.append(f"Not used: years ({spec['years']}). The model runs 3 to 10 years and is built with {years}.")
    return out


def told(points: list) -> list:
    """The open points as the reply says them: one sentence, or none."""
    return ["Open points, also on the Cover. No result includes these: " + " ".join(points)] if points else []


def tell(wb, points: list) -> None:
    """The open points on the Cover, under what is there already. Points that stand there are not written twice."""
    from openpyxl.styles import Font
    if not points or "Cover" not in wb.sheetnames:
        return
    ws = wb["Cover"]
    there = {ws.cell(row=r, column=2).value: r for r in range(1, ws.max_row + 1)}
    new = [p for p in dict.fromkeys(points) if p not in there]
    head = "نقاط مفتوحة" if getattr(wb, "_mp_arabic", False) else "Open points"
    r = max(c.row for row in ws.iter_rows() for c in row if c.value is not None) + 1      # not max_row: rows can be bare
    font = ws["B3"].font.name or "Arial"
    if new and head not in there:
        ws.cell(row=r + 1, column=2, value=head).font = Font(name=font, bold=True)
        r += 2
    for i, p in enumerate(new):
        ws.cell(row=r + i, column=2, value=p).font = Font(name=font, color="C00000")
