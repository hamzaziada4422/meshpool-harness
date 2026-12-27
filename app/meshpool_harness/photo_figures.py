"""Figures typed into a workbook against the figures the app's own reader saw in the attached pictures.

A model with eyes and the reader (ocr.py) misread different digits of a photographed page. The message already asks for
the comparison, and a depreciation of 24,875 still went into a sheet under a text that said 34,875,000 (27 Dec 2026).
Counting digits is work for code: near() names each figure of the file that no picture shows, while a picture shows one
that is the same but for one digit and that the file doesn't have. The reader's figure goes in and is named as one to confirm,
unless a printed total fits only the other: an enlarged second look kept the wrong digit three times of six. A total does not settle it where another line of the sum could have the same slip the other
way: 143,560 and 32,650 add up like the 142,560 and 33,650 on the page, and a file went out so. near() says that too."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from meshpool_harness.ocr import BY_TOTAL

_GROUPED = re.compile(r"(?<![\d.,])\d{1,3}(?:[.,]\d{3})+(?![\d.,]*\d)")
_COMMAS = dict.fromkeys((0x60C, 0x66B, 0x66C), ",")           # the Arabic comma, decimal sign and thousands sign
_MOST = 6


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
            first, *rest = part.split("\n[meshpool]")[0].split(f" [{BY_TOTAL}")
            part = first + "".join(x.partition("]")[2] for x in rest)     # a reading that a total overruled is not one a picture shows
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


def _sums(path) -> dict[str, list[list[tuple[str, float]]]]:
    """{cell: the typed figures added up with it, once for each formula that adds it}."""
    from openpyxl import load_workbook
    from openpyxl.formula import Tokenizer
    from openpyxl.utils.cell import range_boundaries
    out: dict[str, list] = {}
    for ws in load_workbook(path).worksheets:
        for c in [c for row in ws.iter_rows() for c in row if c.data_type == "f" and isinstance(c.value, str)]:
            typed = []
            for t in Tokenizer(c.value).items:
                if t.type == "OPERAND" and t.subtype == "RANGE" and "!" not in t.value and ":" in t.value + ":" and any(ch.isdigit() for ch in t.value):
                    c0, r0, c1, r1 = range_boundaries(t.value.replace("$", ""))
                    if None in (c0, r0, c1, r1) or (r1 - r0 + 1) * (c1 - c0 + 1) > 200:
                        continue
                    for row in ws.iter_rows(r0, r1, c0, c1):
                        typed += [(x.coordinate, abs(float(x.value))) for x in row if isinstance(x.value, (int, float)) and not isinstance(x.value, bool)]
            for at, _ in typed if len(typed) > 1 else ():
                out.setdefault(f"{ws.title}!{at}", []).append(typed)
    return out


def _same_slip(at: str, n: float, p: str, sums: dict) -> str:
    """The other line of the sum that would be misread instead: the same two digits, at the same place, the other way round."""
    a, b = f"{int(n)}", p[:len(f"{int(n)}")]
    k = next((i for i in range(1, len(a) + 1) if a[-i] != b[-i]), 0) if len(a) == len(b) else 0
    for typed in sums.get(at, []) if k else ():
        for cell, o in typed:
            s = f"{int(o)}"
            if cell != at.rpartition("!")[2] and len(s) >= k and s[-k] == b[-k]:
                other = int(s[:len(s) - k] + a[-k] + s[len(s) - k + 1:])
                return (f" The total can't tell: {int(b):,} here with {other:,} in {cell}, where the file has {int(o):,}, adds up to the same. "
                        "Enlarge both places, compare the two digits in them, and name both figures to confirm.")
    return ""


def _digits(n: float) -> set[str]:
    """The figure as a picture may print it: in the file's unit, or in units a thousand or a million times smaller."""
    return {str(round(n * k)) for k in (1, 1000, 1_000_000) if abs(n * k - round(n * k)) < 1e-6}


def _one_off(a: str, b: str) -> bool:
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1


def look_again(report: dict, root, printed: dict[str, str]) -> str:
    """The part of the finish check's message that sends the model back to those figures, or ""."""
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
            "misread. Put the reader's figure in the file now, and correct what follows from it in the other files and in your answer. "
            "The one exception: a total printed on the page that fits only the figure the file has, with every other line of it read from the "
            "page. A total from which you worked out one of its lines fits any figure and proves nothing. A second look at the picture is no "
            "such proof, it brings back the first reading as often as not. Name among those to confirm each figure that no total proves. "
            "A figure you worked out yourself stays.\n" + "\n".join(f"- {x}" for x in lines[:_MOST]))


def _pairs(path, printed: dict[str, str]) -> list[tuple[str, float, str]]:
    """(cell, its figure, the digits a picture shows) for each typed figure that is one digit from what a picture shows."""
    if not printed or Path(path).suffix.lower() not in (".xlsx", ".xlsm"):
        return []
    typed = [(at, n, _digits(n)) for at, n in _typed(path) if n >= 1000]
    used = set().union(*(d for _, _, d in typed)) if typed else set()
    free = {p: s for p, s in printed.items() if p not in used and len(p.rstrip("0")) >= 3}
    out, done = [], set()
    for at, n, forms in typed:
        if n in done or forms & printed.keys():
            continue
        hits = [p for p in free if any(_one_off(p, f) for f in forms)]
        if len(hits) == 1:
            done.add(n)
            out.append((at, n, hits[0]))
    return out[:_MOST]


def near(path, printed: dict[str, str]) -> list[str]:
    """A line for each of those figures, [] when there is nothing to look up."""
    pairs = _pairs(path, printed)
    sums = _sums(path) if pairs else {}
    return [f"{at} uses {n:,.10g}; the text read from the picture has {_shown(p, printed[p])}." + _same_slip(at, n, p, sums) for at, n, p in pairs]


def unsaid(report: dict, root, printed: dict[str, str], reply: str, lang: str = "en") -> str:
    """What the person is told when the file keeps such a figure and the reply doesn't give the other reading: sent back to
    them, a model kept 32,905 for the 33,905 on the page and named only the stock as one to confirm (27 Dec 2026)."""
    from openpyxl import load_workbook
    said, out = _western(reply or ""), []
    for f in report.get("files") or [] if printed else []:
        path = Path(root) / f["file"]
        pairs = _pairs(path, printed) if path.is_file() else []
        wb = load_workbook(path, read_only=False) if pairs else None
        for at, n, p in pairs:
            v = int(p)
            if any(x in said for x in (f"{v:,}", p, f"{v / 1000:.1f}", f"{v / 1_000_000:.1f}")):
                continue
            sheet, _, cell = at.rpartition("!")
            row = wb[sheet][int("".join(ch for ch in cell if ch.isdigit()))]
            name = next((c.value.strip() for c in row if isinstance(c.value, str) and c.value.strip() and not c.value.startswith("=")), "")
            out.append((f"{name} ({cell})" if name else cell, path.name, f"{n:,.10g}", f"{v:,}"))
    if not out:
        return ""
    ar = lang == "ar"
    head = "راجع في الصورة قبل استخدام الملف:" if ar else "Please check in the picture before you use the file:"
    line = "- {} في «{}»: في الملف {}، وقراءة التطبيق للصورة {}." if ar else "- {} in {}: the file has {}, and the app's own reading of the picture is {}."
    return "\n\n" + head + "\n" + "\n".join(line.format(*x) for x in out[:_MOST])
