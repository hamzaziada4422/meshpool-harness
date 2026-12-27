"""Figures typed into a workbook against the figures the app's own reader saw in the attached pictures.

A model with eyes and the reader (ocr.py) misread different digits of a photographed page. The message already asks for
the comparison, and a depreciation of 24,875 still went into a sheet under a text that said 34,875,000 (27 Dec 2026).
Counting digits is work for code: near() names each figure of the file that no picture shows, while a picture shows one
that is the same but for one digit and that the file doesn't have. Neither is called the mistake: a
printed total settles it, else a closer look, and in doubt the reader's figure stands and is named as one to confirm. In
the runs of that case each figure the reader had wrong was settled by a total; both that no total settled were the reader's."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

_GROUPED = re.compile(r"(?<![\d.,])\d{1,3}(?:[.,]\d{3})+(?![\d.,]*\d)")
_COMMAS = dict.fromkeys((0x60C, 0x66B, 0x66C), ",")           # the Arabic comma, decimal sign and thousands sign
_MOST = 6
# the pair most often taken for each other, in both directions
_TEETH = " In Arabic digits ٢ (2) has one dip at the top and ٣ (3) has two: put the digit beside a sure ٢ and a sure ٣ of the same page."


def _western(text: str) -> str:
    out = "".join(str(unicodedata.digit(ch)) if ch.isdigit() else ch for ch in text)
    return out.translate(_COMMAS)


def seen(messages) -> dict[str, str]:
    """{digits: as printed} of every whole figure in the texts the app read from this chat's pictures."""
    out: dict[str, str] = {}
    for m in messages or []:
        c = m.get("content") if m.get("role") == "user" else ""
        text = c if isinstance(c, str) else "\n".join(str(p.get("text") or "") for p in c or [] if isinstance(p, dict))
        for part in text.split("[Text in the attached image ")[1:]:
            part = part.split("\n[meshpool]")[0]
            for x in _GROUPED.finditer(_western(part)):                # _western keeps every character in its place
                out.setdefault("".join(c for c in x.group() if c.isdigit()), part[x.start():x.end()])
    return out


def _shown(p: str, printed: str) -> str:
    """33,905, or with the digits the page has: ٣٣،٩٠٥ (33,905)."""
    plain = f"{int(p):,}"
    return plain if printed.isascii() else f"{printed} ({plain})"


def _typed(path) -> list[tuple[str, float]]:
    """(cell, number) of every number typed in the workbook, also inside a formula: "=34875+1180" holds two."""
    from openpyxl import load_workbook
    from openpyxl.formula import Tokenizer
    out = []
    wb = load_workbook(path)
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    out.append((f"{ws.title}!{c.coordinate}", abs(float(v))))
                elif c.data_type == "f" and isinstance(v, str):
                    for t in Tokenizer(v).items:
                        if t.type == "OPERAND" and t.subtype == "NUMBER":
                            out.append((f"{ws.title}!{c.coordinate}", abs(float(t.value))))
    return out


def _digits(n: float) -> set[str]:
    """The figure as a picture may print it: in the file's unit, or in units a thousand or a million times smaller."""
    return {str(round(n * k)) for k in (1, 1000, 1_000_000) if abs(n * k - round(n * k)) < 1e-6}


def _one_off(a: str, b: str) -> bool:
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1


def look_again(report: dict, root, printed: dict[str, str]) -> str:
    """The part of the finish check's message that sends the model back to the picture, or ""."""
    lines = []
    for f in report.get("files") or [] if printed else []:
        try:
            lines += [f"{Path(f['file']).name}, {x}" for x in near(Path(root) / f["file"], printed)]
        except Exception as e:  # noqa: BLE001 - a workbook that does not open is the other checks' to report
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "photo_figures.look_again")
    if not lines:
        return ""
    return ("\nEach figure below is one digit away from what the app's reader saw in the attached picture, so one of the two was "
            "misread. A total printed on the page that fits only one of them settles it. Where no total can tell (another line of that "
            "sum is unreadable, or there is none), cut the place out of the picture, enlarge it four times and look. If that leaves any "
            "doubt, use the reader's figure and name it among those to confirm. When the file had it wrong, correct it, and what follows "
            "from it in the other files and in your answer. A figure you worked out yourself stays."
            + (_TEETH if any(not x.isascii() for x in lines) else "") + "\n" + "\n".join(f"- {x}" for x in lines[:_MOST]))


def near(path, printed: dict[str, str]) -> list[str]:
    """A line for each typed figure that is one digit from what a picture shows, [] when there is nothing to look up."""
    if not printed or Path(path).suffix.lower() not in (".xlsx", ".xlsm"):
        return []
    typed = [(at, n, _digits(n)) for at, n in _typed(path) if n >= 1000]
    used = set().union(*(d for _, _, d in typed)) if typed else set()
    free = {p: s for p, s in printed.items() if p not in used and len(p.rstrip("0")) >= 3}
    out, done = [], set()
    for at, n, forms in typed:
        if n in done or forms & printed.keys():
            continue
        hits = [_shown(p, s) for p, s in free.items() if any(_one_off(p, f) for f in forms)]
        if len(hits) == 1:
            done.add(n)
            out.append(f"{at} uses {n:,.10g}; the text read from the picture has {hits[0]}.")
    return out[:_MOST]
