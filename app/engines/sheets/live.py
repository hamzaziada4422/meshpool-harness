"""Sentences on a workbook's first tab whose figures are cells: change an input and the sentence says the new figure.

A figure is written as {{Model!C9}}, or typed as it reads today where one cell of the workbook shows it. One that no cell shows cannot
follow the model, so a sentence the decision rests on is sent back with it."""
from __future__ import annotations

import re

from . import said as S

_REFERENCE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
_DIGITS = re.compile(r"\d(?:[\d.,'\u00a0\u202f\u066b\u066c]*\d)?")
_LITERAL = re.compile(r'"[^"]*"|\\.|\[[^\]]*\]')


class Live(str):
    """The formula that writes a sentence; `plain` is how it reads today."""
    plain = ""


def values(wb, cells) -> dict:
    """{(sheet, "C9"): number} of the cells this app can work out; the others (IRR, a lookup it does not know) are left out."""
    from meshpool_harness import xl_eval
    out = {}

    def go():
        calc = xl_eval.Calc(wb, None, fresh=True)
        for sheet, a in cells:
            try:
                v = calc.cell(sheet, a)
            except Exception:  # noqa: BLE001, S112 - this one cell is not worked out here
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out[(sheet, a)] = v
    xl_eval.deep(go)
    return out


def _cell(at) -> str:
    return "'" + at[0].replace("'", "''") + "'!" + at[1]


def _shown(at, k: float, places: int, grouped: bool, size_only: bool) -> str:
    """The figure of a cell in the reader's own number format (FIXED follows it; a format given to TEXT does not)."""
    x = f"ABS({_cell(at)})" if size_only else _cell(at)
    x += f"*{int(k)}" if k > 1 else f"/{round(1 / k)}" if k < 1 else ""
    return f"FIXED({x},{places},{'FALSE' if grouped else 'TRUE'})"


def _root(wb, at, link) -> tuple:
    """The cell a plain link comes from in the end."""
    for _ in range(8):
        v = wb[at[0]][at[1]].value
        m = link.match(v) if isinstance(v, str) and v.startswith("=") else None
        if not m or m.group(5) or (sheet := (m.group(1) or "").replace("''", "'") or m.group(2)) not in wb.sheetnames:
            break
        at = (sheet, f"{m.group(3)}{m.group(4)}")
    return at


def _where(wb, m, pools: list[dict], link) -> list[tuple]:
    """[(cell, what its value is multiplied by to read as this figure)]: of the cells the page shows, else of the whole workbook."""
    tries = (100,) if m.kind == "%" else (10000,) if m.kind == "bps" else (1, 1e-3, 1e-6, 1e-9) if m.scale > 1 else (1,)
    want = round(m.n, m.places)
    for exact in (True, False):                            # 10 is the draw of 10.0 anywhere before it is the cash of 9.6 beside it
        for pool in pools:
            for k in tries:
                fits = (lambda v, k=k: abs(abs(v * k) - m.n) <= 1e-9 * max(1, m.n)) if exact else (lambda v, k=k: round(abs(v * k), m.places) == want)
                hits = {_root(wb, c, link): c for c, v in pool.items() if want and fits(v)}
                hits = {r: c for r, c in hits.items() if (pool[c] < 0) == m.neg} or hits      # the draw, not its repayment
                if hits:
                    return [(c, k) for c in hits.values()]
    return []


def sentence(wb, text: str, what: str, pools: list[dict], one, fmt, link, strict: bool, blind: str = "") -> str:
    """The text with its figures as cells. pools: {(sheet, "C9"): value}, those on the page first; blind: a cell on the page nobody could work out here; one(ref) reads a reference, fmt(cell) its format."""
    if not text or text.startswith("="):
        return text
    bits, wrong = [], []                                   # ("", words) or (formula, how it reads today)
    def words(t):
        at = 0
        for m in S.mentions(t):
            d = _DIGITS.search(m.text)
            if not d or m.kind == "num" and not m.places and not m.cur and m.scale <= 1:
                continue                                   # a count or a number in a name: no figure of the model
            got = _where(wb, m, pools, link)
            if len(got) != 1:
                if got and strict:
                    wrong.append(f"{m.text.strip()} stands in {' and '.join(s + '!' + a for (s, a), _k in got[:3])}: write which one is meant, as {{{{{got[0][0][0]}!{got[0][0][1]}}}}}")
                elif strict:
                    wrong.append(f"{m.text.strip()} stands in no cell of this workbook, so it would not follow the model: " + (
                        f"write the cell it comes from, such as {{{{{blind}}}}}, which could not be worked out here" if blind else "put it in an input with its source, or say the figure a cell holds"))
                continue
            (cell, k), a = got[0], m.start + d.start()
            bits.append(("", t[at:a]))
            bits.append((_shown(cell, k, m.places, m.sep, any(p.get(cell, 0) < 0 for p in pools)), d.group(0)))
            at = m.start + d.end()
        bits.append(("", t[at:]))
    at = 0
    for r in _REFERENCE.finditer(text):
        words(text[at:r.start()])
        cell = one(r.group(1))
        f = fmt(cell).split(";")[0]
        bare, tail = _LITERAL.sub("", f), re.search(r'(?:"([^"]*)"|\\(.))\s*$', f)
        k, places = 100 if "%" in bare else 1, len(re.search(r"\.([0#]*)", bare + ".").group(1))
        now = next((p[cell] for p in pools if cell in p), None)
        bits.append((_shown(cell, k, places, "," in bare, False), "" if now is None else f"{now * k:,.{places}f}"))
        bits.append(("", "%" if k == 100 else (tail.group(1) or tail.group(2)) if tail else ""))
        at = r.end()
    words(text[at:])
    if wrong:
        raise ValueError(f"{what}: {'; '.join(dict.fromkeys(wrong))}")
    if not any(f for f, _t in bits):
        return text
    quoted = lambda t: "&".join('"' + t[i:i + 200].replace('"', '""') + '"' for i in range(0, len(t), 200))           # noqa: E731
    out = Live("=" + "&".join(f or quoted(t) for f, t in bits if f or t))
    out.plain = "".join(t for _f, t in bits)
    return out
