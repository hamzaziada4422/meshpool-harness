"""A figure changed in one file of the chat and left as it was in the others.

"Use 9% instead", after a model, a deck and a memo were made: the model was changed, the reply said "done", and the deck
and the memo still said 8%. This reads the files only. A figure counts as changed when the same cell, or the same line
of a document, held another number before this turn, and the old number is nowhere in that file any more. A file is left
behind when this chat made it, this turn did not write it, and it shows the old number and not the new one."""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from meshpool_harness import figures_match as FM
from meshpool_harness.core.swallowed import swallowed

EXT = (".xlsx", ".xlsm", ".docx", ".pptx")
_BOOK = (".xlsx", ".xlsm")
_FIGURE = re.compile(r"(?<![\w.,])\d[\d,.\u00a0\u202f]*\d(?:\s?%)?|(?<![\w.,])\d(?:\s?%)?")
MANY = 12                                     # more figures than this is new data, not a changed assumption


def _shown(text: str) -> list:
    """(as written, value, half of its last digit) for each percentage and amount. A bare whole number is a count."""
    out = []
    for m in _FIGURE.finditer(text or ""):
        raw = m.group().strip()
        num, pct = raw.rstrip("% \u00a0\u202f"), raw.endswith("%")
        num = re.sub(r"[\u00a0\u202f]", "", num)
        if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", num):
            num = num.replace(",", "")
        elif re.fullmatch(r"\d+,\d+", num):
            num = num.replace(",", ".")               # 8,5 % on a French page
        elif not pct:
            continue
        if re.fullmatch(r"\d+(\.\d+)?", num):
            by = 100 if pct else 1
            out.append((raw, float(num) / by, 0.5 * 10 ** -len(num.partition(".")[2]) / by))
    return out


def _is(shown: tuple, v: float) -> bool:
    return abs(shown[1] - v) <= shown[2] * 1.0001


def _cells(path) -> dict:
    from engines.forge.own_layout import raw_cells
    return {k: float(v) for k, v in raw_cells(path).items() if isinstance(v, (int, float)) and not isinstance(v, bool)}


def _figures(path) -> list:
    if Path(path).suffix.lower() in _BOOK:            # a cell is compared as it is, not as it is shown
        return [(f"{v * 100:g}%" if abs(v) < 1 else f"{v:,g}", v, 1e-9) for v in _cells(path).values()]
    return _shown(FM.text_of(Path(path)))


def changed(before, after) -> list:
    """(old, new) for each figure that is another one now, the old one gone from the whole file."""
    pairs = []
    if Path(after).suffix.lower() in _BOOK:
        was, now = _cells(before), _cells(after)
        # a small whole number (a year count, a row number) says nothing about another file
        pairs = [(v, now[k]) for k, v in was.items() if k in now and now[k] != v and (v != int(v) or abs(v) >= 1000)]
    else:
        def lines(p):
            return [(_FIGURE.sub("#", x), _shown(x)) for x in FM.text_of(Path(p)).splitlines() if x.strip()]
        old = dict(lines(before))
        for words, new in lines(after):
            if len(old.get(words) or []) == len(new):
                pairs += [(a[1], b[1]) for a, b in zip(old.get(words) or [], new) if a[1] != b[1]]
    here = _figures(after)
    pairs = [p for p in dict.fromkeys(pairs) if not any(abs(f[1] - p[0]) < 1e-9 for f in here)]
    return pairs if len(pairs) <= MANY else []


def _others(root, cp, wrote: set) -> list:
    """The office files this chat made and this turn did not write."""
    out = []
    for at, dirs, files in os.walk(str(root)):
        dirs[:] = [] if at[len(str(root)):].count(os.sep) > 2 else [d for d in dirs if not d.startswith(".") and d != "node_modules"]
        out += [Path(at) / f for f in files if f.lower().endswith(EXT) and not f.startswith(("~$", "."))]
        if len(out) > 60:
            break
    from meshpool_harness.end_time import others
    return [p for p in others(sorted(out)) if str(p.resolve()) not in wrote and cp.was(p) == b""]


def find(root, cp) -> list:
    """{"file", "shows", "new", "in"} for each file left behind. Nothing where the chat's own record of its files is off."""
    from meshpool_harness.xl_keep import before_turn
    from meshpool_harness.end_time import others
    written = others(Path(root) / r for r in (cp.turn_written() if cp is not None else None) or [] if str(r).lower().endswith(EXT))
    pairs = []
    with tempfile.TemporaryDirectory(prefix="mh-before-") as tmp:
        for i, p in enumerate(written[:8]):
            data = before_turn(cp, p) if p.is_file() else None
            if not data:
                continue
            old = Path(tmp) / f"{i}{p.suffix}"
            old.write_bytes(data)
            try:
                pairs += [(a, b, p.name) for a, b in changed(old, p)]
            except Exception as e:  # noqa: BLE001 - a file that does not open is told by its own check
                swallowed(e, "left_behind.changed")
    out = []
    for p in _others(root, cp, {str(w.resolve()) for w in written}) if pairs else []:
        try:
            has = _figures(p)
        except Exception as e:  # noqa: BLE001
            swallowed(e, "left_behind.figures")
            continue
        for a, b, where in pairs:
            hit = next((f for f in has if _is(f, a) and not _is(f, b)), None)
            if hit and not any(_is(f, b) for f in has):    # both figures: a table of cases
                new = f"{b * 100:g}%" if hit[0].endswith("%") else f"{b:,g}"
                out.append({"file": p.name, "shows": hit[0], "new": new, "in": where})
                break
    return out


def told(reply: str, item: dict) -> bool:
    """The reply names the file and the old figure in one sentence."""
    stem = Path(item["file"]).stem.lower()
    return any(stem in s.lower() and any(f[0].replace(" ", "") == item["shows"].replace(" ", "") for f in _shown(s))
               for s in re.split(r"(?<=[.!?])\s+|\n", reply or ""))
