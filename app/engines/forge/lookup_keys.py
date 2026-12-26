"""A figure that is looked up by a name typed in two places: rename one of them and the figure is gone (#N/A), though an account number stands
beside the name. Seen by changing the name and working the formula out again. A remark for whoever builds the file, never one for the person.

    findings(wb, vals) -> [(sheet, cell, words)]"""
from __future__ import annotations

from openpyxl.formula.tokenizer import Token
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import coordinate_from_string, range_boundaries

from engines.forge.check_words import _Book
from engines.forge.plain_budget import _args, _tokens
from meshpool_harness import xl_cells as XC

LOOKUPS = ("MATCH(", "VLOOKUP(")


def _place(arg: list, host: str) -> tuple[str, str] | None:
    """(sheet, A1) of an argument that is one reference."""
    if len(arg) != 1 or arg[0].type != Token.OPERAND or arg[0].subtype != Token.RANGE:
        return None
    sheet, bang, at = arg[0].value.replace("$", "").rpartition("!")
    try:
        range_boundaries(at)
    except (TypeError, ValueError):
        return None                                            # a defined name
    return (sheet.strip("'").replace("''", "'") if bang else host), at


def _origin(b: _Book, loc) -> tuple:
    """The cell a name is typed in: "=Detail!B5" is followed."""
    for _ in range(9):
        toks = _tokens(f) if (f := b.formula(loc)) else []
        nxt = _place(toks, loc[0]) if toks else None
        if not nxt or ":" in nxt[1] or nxt[0] not in b.wb.sheetnames:
            break
        loc = nxt
    return loc


def _numbered(b: _Book, sheet: str, col: int, rows: list[int]) -> str:
    """The column beside the names that holds a number of its own for each row (an account, an article), as "A5:A16"; "" without one."""
    for c in (col - 1, col + 1):
        got = [b.now((sheet, f"{get_column_letter(c)}{r}")) for r in rows] if c else []
        said = [str(int(x)) if isinstance(x, float) and x.is_integer() else x if isinstance(x, str) else "" for x in got]
        if len(set(said)) == len(rows) and {len(x) for x in said} == {len(said[0])} and len(said[0]) > 2 and all(any(map(str.isdigit, x)) for x in said):
            return f"{get_column_letter(c)}{rows[0]}:{get_column_letter(c)}{rows[-1]}"
    return ""


def findings(wb, vals) -> list[tuple[str, str, str]]:
    b, used, out = _Book(wb, vals), {}, []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if not (isinstance(c.value, str) and c.value.startswith("=") and any(x in c.value.upper() for x in LOOKUPS)):
                    continue
                toks = _tokens(c.value)
                for i, t in enumerate(toks):
                    if t.type == Token.FUNC and t.value.upper() in LOOKUPS and len(args := _args(toks[i:])) > 1:
                        key, table = _place(args[0], ws.title), _place(args[1], ws.title)
                        if key and table and ":" not in key[1] and ":" in table[1] and {key[0], table[0]} <= set(wb.sheetnames):
                            col, r = coordinate_from_string(key[1])
                            used.setdefault((key[0], col, table), {}).setdefault(r, (ws.title, c.coordinate))
    for (sheet, col, (there, at)), rows in used.items():
        c1, r1, _, r2 = range_boundaries(at)
        if len(rows) < 3 or r2 - r1 < 2 or r2 - r1 > 5000:
            continue
        listed = {b.now(x): x for r in range(r1, r2 + 1) if isinstance(b.now(x := (there, f"{get_column_letter(c1)}{r}")), str)}
        apart = [r for r in rows if (n := b.now((sheet, f"{col}{r}"))) in listed and _origin(b, (sheet, f"{col}{r}")) != _origin(b, listed[n])]
        number = _numbered(b, sheet, range_boundaries(col + "1")[0], sorted(rows)) if apart else ""
        if not number:
            continue
        name, user = (sheet, f"{col}{apart[0]}"), rows[apart[0]]
        if b.run(user, {}) is None or b.run(user, {name: "a name nobody has typed"}) is not None:
            continue
        q = XC.quote_sheet
        out.append((*user, f"{q(user[0])}!{user[1]} finds its figure by the name in {q(sheet)}!{name[1]}, which is typed again in {q(there)}!{at}: rename one and the figure "
                    f"is gone. {q(sheet)}!{number} has a number for each row: put it beside the names in {q(there)} and look up by it, or let one list of names read the other."))
    return out
