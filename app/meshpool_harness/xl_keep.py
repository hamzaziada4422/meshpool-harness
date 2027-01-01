"""Results LibreOffice cannot calculate keep the value the workbook had (hunt X3).

meshpool stores formula results with LibreOffice after a workbook was written (xl_values.fill). LibreOffice does not
know add-in functions (BDP), a company's own functions, STOCKHISTORY or CUBEVALUE, so an edit of one cell put #NAME?
over results elsewhere that were right. With the file as it was before the change, the two cases can be told apart:

- the same formula also fails when the file from before is recalculated: LibreOffice cannot do it, and the stored value
  stays; the cells that use it are calculated again from that value;
- it worked before and fails now: the change broke it, and the error is shown."""
from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from meshpool_harness import xl_cells as XC
from meshpool_harness.core.swallowed import swallowed

_CATCH = re.compile(r"\b(?:IFERROR|IFNA|ISERROR|ISERR|ISNA|AGGREGATE|COUNT)\s*\(", re.I)   # an error in it does not show


def _same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))
    return a == b


def _refs(formula: str, sheet: str, names: dict) -> list[tuple]:
    """[(sheet, first column, first row, last column, last row)] of the cells a formula reads itself."""
    from openpyxl.formula import Tokenizer
    from openpyxl.utils import range_boundaries
    out = []
    for t in Tokenizer(formula).items:
        if t.type != "OPERAND" or t.subtype != "RANGE":
            continue
        ref = names.get(t.value.upper(), t.value)
        sh, _, rng = ref.rpartition("!")
        try:
            c1, r1, c2, r2 = range_boundaries(rng)
        except (ValueError, TypeError):
            continue                                     # a table column, another workbook: not looked into
        out.append((sh.strip("'").replace("''", "'") or sheet, c1 or 1, r1 or 1, c2 or 16384, r2 or 1048576))
    return out


def _read(path, areas: list[tuple], values: bool) -> dict:
    """{(sheet, "B2"): value or formula} of the cells in areas, read row by row."""
    from meshpool_harness import xl_open
    out: dict = {}
    wb = xl_open.open_rows(path, data_only=values, sized=False)
    try:
        for ws in wb.worksheets:
            mine = [a[1:] for a in areas if a[0] == ws.title]
            if not mine:
                continue
            for row in ws.iter_rows(min_row=min(a[1] for a in mine), max_row=max(a[3] for a in mine)):
                for c in row:
                    if c.value is not None and any(a[0] <= c.column <= a[2] and a[1] <= c.row <= a[3] for a in mine):
                        out[(ws.title, c.coordinate)] = getattr(c.value, "text", c.value)
    finally:
        wb.close()
    return out


def _at(key) -> tuple:
    from openpyxl.utils import range_boundaries
    return (key[0], *range_boundaries(key[1]))


def _in(key, areas) -> bool:
    s, c, r, _, _ = _at(key)
    return any(a[0] == s and a[1] <= c <= a[3] and a[2] <= r <= a[4] for a in areas)


def _calculated(path, timeout: float):
    """The workbook with the results LibreOffice gives, or None when it could not calculate it."""
    from meshpool_harness import xl_values as XV
    got = XV._recalculated(path, timeout)
    if got is None:
        return None
    shutil.rmtree(got[1], ignore_errors=True)
    return got[0]


def _val(wb, key):
    return wb[key[0]][key[1]].value if key[0] in wb.sheetnames else None


def _pairs(look: list, need: dict, forms: dict) -> dict:
    """{cell now: the cell that held the same formula before}: the same place, or, after rows or columns were put in or
    taken out, the same formula in the same order, when both files have as many of it."""
    from openpyxl.formula.translate import Translator

    def shape(k, f):
        try:
            return k[0], Translator(f, origin=k[1]).translate_formula("ZZ500000")
        except Exception:  # noqa: BLE001 - a formula it cannot move stays as it is
            return k[0], f
    out = {k: k for k in look if forms.get(k) == need[k]}
    if {k for k in need if k[0] in {x[0] for x in look}} != set(forms):        # formulas moved, came or went
        sheets = {k[0] for k in look}
        was: dict = {}
        now: dict = {}
        for table, src in ((was, forms), (now, need)):
            for k in sorted((k for k in src if k[0] in sheets), key=_at):
                table.setdefault(shape(k, src[k]), []).append(k)
        for key, cells in now.items():
            if len(cells) == len(was.get(key, ())):
                out.update({k: o for k, o in zip(cells, was[key]) if k in look})
    return out


def keep(path, need: dict, vals: dict, before: bytes, timeout: float, at: dict | None = None) -> tuple[dict, str]:
    """(vals, sentence): vals with the results LibreOffice cannot calculate as they were in `before`, the workbook's
    bytes from before the change, and the cells that use them calculated from those; the sentence says which, or "".
    at: {cell now: the cell that held the same formula before}, where that is known."""
    look = [k for k in need if XC.is_error(vals.get(k)) or _CATCH.search(need[k]) or XC.unknown_functions(need[k])]
    if not look or not before:
        return vals, ""
    tmp = Path(tempfile.mkdtemp(prefix="meshpool-keep-"))
    try:
        return _keep(Path(path), need, dict(vals), before, look, tmp, timeout, at)
    except Exception as e:  # noqa: BLE001 - the plain results stand
        swallowed(e, "xl_keep.keep")
        return vals, ""
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _keep(path: Path, need: dict, vals: dict, before: bytes, look: list, tmp: Path, timeout: float, at: dict | None) -> tuple[dict, str]:
    import openpyxl
    old = tmp / "before.xlsx"
    old.write_bytes(before)
    sheets = [(sh, 1, 1, 16384, 1048576) for sh in ({k[0] for k in look} if at is None else {o[0] for o in at.values()})]
    forms = {k: f for k, f in _read(old, sheets, False).items() if isinstance(f, str) and f.startswith("=")}
    at = _pairs(look, need, forms) if at is None else {k: at[k] for k in look if at.get(k) in forms}
    had = _read(old, [_at(o) for o in at.values()], True)
    stored = {k: had[o] for k, o in at.items() if o in had and not XC.is_error(had[o])}
    cand = [k for k in stored if not _same(stored[k], vals.get(k))]
    if not cand:
        return vals, ""
    was = _calculated(old, timeout)
    lost = set()
    for k in cand:
        then = _val(was, at[k]) if was is not None else None
        if was is None:
            hit = str(vals.get(k)) == "#NAME?"
        else:
            hit = not _same(then, stored[k]) and (XC.is_error(then) or bool(_CATCH.search(need[k])))
        if hit:
            lost.add(k)
    if not lost:
        return vals, ""
    wb = openpyxl.load_workbook(path)
    names = {n.upper(): str(getattr(d, "attr_text", "") or "") for n, d in wb.defined_names.items()}
    reads = {k: _refs(need[k], k[0], names) for k in lost}
    uses = {k: {x for x in lost if x != k and _in(x, reads[k])} for k in lost}
    held: dict = {}
    now = None
    for _ in range(4):
        # held at their value from before: the cells that fail by themselves, not those that only read one that fails
        roots = {k for k in lost - set(held) if XC.unknown_functions(need[k])
                 or uses[k] <= set(held) and (not uses[k] or XC.is_error(vals.get(k)))}
        if not roots:
            break
        for k in roots:
            held[k] = wb[k[0]][k[1]].value = stored[k]
        wb.save(tmp / "held.xlsx")
        now = _calculated(tmp / "held.xlsx", timeout)
        if now is None:
            held.update({k: stored[k] for k in lost})
            break
        vals.update({k: v for k in need if (v := _val(now, k)) is not None})
    held.update({k: stored[k] for k in lost - set(held) if XC.is_error(vals.get(k))})
    vals.update(held)
    changed = _changed(held, {k: _refs(forms[at[k]], at[k][0], names) for k in held}, reads, old, now) if now else set()
    return vals, _sentence(path.name, need, held, changed)


def _changed(held: dict, then: dict, reads: dict, old: Path, now) -> set:
    """The held cells whose inputs are not what they were: directly, or through another held cell."""
    had = _read(old, [a for r in then.values() for a in r], True)

    def inside(cells, areas):
        return [[v for (c, r), v in cells.get(a[0], ()) if a[1] <= c <= a[3] and a[2] <= r <= a[4]] for a in areas]
    before: dict = {}
    for k in sorted(had, key=_at):
        before.setdefault(k[0], []).append((_at(k)[1:3], had[k]))
    after = {ws.title: [((c.column, c.row), c.value) for row in ws.iter_rows() for c in row if c.value is not None]
             for ws in now.worksheets if ws.title in {a[0] for r in reads.values() for a in r}}
    after = {s: sorted(cells, key=lambda x: x[0]) for s, cells in after.items()}
    out = set()
    for k in held:
        a, b = inside(before, then[k]), inside(after, reads[k])
        if len(a) != len(b) or any(len(x) != len(y) or not all(map(_same, x, y)) for x, y in zip(a, b)):
            out.add(k)
    while more := {k for k in held if k not in out and any(_in(x, reads[k]) for x in out)}:
        out |= more
    return out


def _sentence(name: str, need: dict, held: dict, changed: set) -> str:
    fns = sorted({f for k in held for f in XC.unknown_functions(need[k])})
    many = len(held) != 1
    text = (f"{len(held)} formula result{'s' if many else ''} in {name} ({XC.cells_text(held)}) "
            f"{'were' if many else 'was'} not recalculated, because meshpool cannot calculate "
            f"{', '.join(fns[:6]) if fns else 'such a formula'} here: {'they keep their values' if many else 'it keeps its value'} "
            "from before")
    if changed:
        which = "" if len(changed) == len(held) else f" ({XC.cells_text(changed)})"
        text += (f" although this change altered what {'they use' if len(changed) > 1 else 'it uses'}{which}, until the "
                 "file is opened in Excel")
    return text + "."


def made_this_turn(cp, path) -> bool:
    """Whether the chat's open turn made this file: its checkpoint says there was none before. False when it is not known."""
    try:
        from meshpool_harness import checkpoints as CP
        turn = cp._open_turn() if cp is not None else None
        rel = CP._rel_in_root(cp.root, path) if turn else None
        pre = cp._pre_post(turn, live=True)[0] if rel else {}
        return rel in pre and not pre[rel]
    except Exception as e:  # noqa: BLE001
        swallowed(e, "xl_keep.made_this_turn")
        return False


def link_ours(cp, path, **chat) -> list[str]:
    """The references typed as text that came in with this turn become formulas (xl_values.link_text_refs), before anything is said of the workbook.
    chat: the files of the chat (xl_origin.of_agent). What stood in one of them is the person's in a new file, too."""
    try:
        from meshpool_harness import xl_origin
        from meshpool_harness.xl_values import link_text_refs
        return link_text_refs(path, (lambda: xl_origin.words_before(cp, path, **chat)) if made_this_turn(cp, path) else before_turn(cp, path))
    except Exception as e:  # noqa: BLE001 - the results are still filled in
        swallowed(e, "xl_keep.link_ours")
        return []


def before_turn(cp, path) -> bytes | None:
    """The bytes `path` had before the chat's open turn, from its checkpoints (what Undo would put back); None for a
    new file, or when they are not kept."""
    try:
        from meshpool_harness import checkpoints as CP
        turn = cp._open_turn() if cp is not None else None
        rel = CP._rel_in_root(cp.root, path) if turn else None
        v = cp._pre_post(turn, live=True)[0].get(rel) if rel else None
        return cp._get(CP._sha(v)) if v and CP._stored(v) else None
    except Exception as e:  # noqa: BLE001 - no earlier version: every result is calculated
        swallowed(e, "xl_keep.before_turn")
        return None
