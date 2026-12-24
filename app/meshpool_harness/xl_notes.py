"""What a person sees in a sheet beside the stored values (hunt X4): the comments on its cells, and the form a number is
shown in where that says more than the number (00123, 15.5%, EGP 5,000, 03/05/2026)."""
from __future__ import annotations

import datetime
import re
import zipfile

MAX_COMMENTS = 200
_THREADED = re.compile(r"^\[Threaded comment\].*?Comment:\s*", re.S)
_PLAIN = re.compile(r'"[^"]*"|\\.|\[[^\]]*\]')


def comments(path) -> dict:
    """{sheet: [(cell, author, text)]} of a workbook, in the order of the file. Newer threaded comments come with
    their real author and their replies."""
    from openpyxl.comments.comment_sheet import CommentSheet
    from openpyxl.packaging.relationship import get_dependents, get_rels_path
    from openpyxl.reader.excel import ExcelReader
    from openpyxl.xml.functions import fromstring
    out: dict = {}
    with zipfile.ZipFile(path) as z:
        parts = [n for n in z.namelist() if re.search(r"comments?\d*\.xml$|persons?/", n, re.I)]
    if not parts:
        return out
    book = ExcelReader(path, read_only=True, keep_links=False)
    with book.archive as z:
        book.read_manifest()
        book.read_workbook()
        names = {p.get("id"): p.get("displayName") for n in parts if "/persons/" in n for p in fromstring(z.read(n))}
        for sheet, rel in book.parser.find_sheets():
            rels = get_rels_path(rel.target)
            if rels not in book.valid_files:
                continue
            rows: list = []
            for r in get_dependents(z, rels):
                if r.target not in book.valid_files:
                    continue
                if r.Type.endswith("/threadedComment"):
                    for c in fromstring(z.read(r.target)):
                        text = "".join(t.text or "" for t in c if t.tag.endswith("}text"))
                        rows.append((c.get("ref"), names.get(c.get("personId")) or "", text))
                elif r.Type.endswith("/comments"):
                    for ref, c in CommentSheet.from_tree(fromstring(z.read(r.target))).comments:
                        if not _THREADED.match(c.text or ""):        # the copy of a threaded one for older Excel
                            rows.append((ref, c.author or "", c.text or ""))
            if rows:
                out[sheet.name] = rows
    return out


def comment_lines(rows: list, within: tuple | None = None) -> str:
    """The comments of a sheet, one a line; within: only those in (first column, first row, last column, last row)."""
    from openpyxl.utils import range_boundaries
    if within:
        rows = [r for r in rows if within[0] <= range_boundaries(r[0])[0] <= within[2]
                and within[1] <= range_boundaries(r[0])[1] <= within[3]]
    if not rows:
        return ""
    def line(ref, who, text):
        text = " ".join(text.split())
        if who and text.startswith(f"{who}: "):                      # Excel writes the author into the note as well
            text = text[len(who) + 2:]
        return f"- {ref}{f' ({who})' if who else ''}: {text}"
    more = f"\n... and {len(rows) - MAX_COMMENTS} more" if len(rows) > MAX_COMMENTS else ""
    return "Comments on cells:\n" + "\n".join(line(*r) for r in rows[:MAX_COMMENTS]) + more


def _date(v, fmt: str) -> str:
    """A date in a plain day, month, year format; "" for one this does not cover."""
    f = _PLAIN.sub(lambda m: m[0][1:] if m[0][0] == "\\" else m[0].strip('"') if m[0][0] == '"' else "", fmt.split(";")[0])
    if not re.fullmatch(r"(?i)[dmy /.,-]+", f):
        return ""
    names = {"d": str(v.day), "dd": f"{v.day:02}", "ddd": f"{v:%a}", "dddd": f"{v:%A}", "m": str(v.month), "mm": f"{v.month:02}",
             "mmm": f"{v:%b}", "mmmm": f"{v:%B}", "yy": f"{v.year % 100:02}", "yyyy": f"{v.year:04}"}
    return re.sub(r"(?i)d+|m+|y+", lambda m: names.get(m[0].lower(), m[0]), f)


def shown(v, fmt) -> tuple[str, str]:
    """(kind, what Excel shows) for a value whose shown form says more: "zeros", "percent", "currency" or "date"; ("", "")
    for every other cell."""
    fmt = str(fmt or "General")
    if fmt in ("General", "@") or isinstance(v, (bool, str)) or v is None:
        return "", ""
    if isinstance(v, (datetime.date, datetime.datetime)):
        text = _date(v, fmt)
        return ("date", text) if text and text != f"{v:%Y-%m-%d}" else ("", "")
    if not isinstance(v, (int, float)):
        return "", ""
    from meshpool_harness.ui.previews import _number
    text = _number(v, fmt)
    bare = _PLAIN.sub("", fmt.split(";")[0])
    if re.fullmatch(r"[0 \-()/]*0{2,}[0 \-()/]*", bare) and text.lstrip("-").startswith("0") and v:
        return "zeros", text
    if "%" in bare:
        return "percent", text
    if re.search(r"\[\$[^\]-]|[$€£¥₹﷼]", fmt) or re.search(r'"[^"]*[^\W\d_]{2,}[^"]*"', fmt):
        return "currency", text
    return "", ""


class Shown:
    """Collects the shown forms of a sheet while its rows are read, for one line under the table."""

    def __init__(self):
        self.groups: dict = {}

    def text(self, cell, plain: str) -> str:
        """The cell's text for the table: a code with leading zeros as Excel shows it, else `plain`."""
        fmt = getattr(cell, "number_format", None)
        if not fmt or fmt == "General":
            return plain
        kind, text = shown(cell.value, fmt)
        if kind:
            self.groups.setdefault((cell.column, kind, fmt), [text, plain, []])[2].append(cell.coordinate)
        return text if kind == "zeros" else plain

    def line(self, cap: int = 12) -> str:
        from meshpool_harness.xl_cells import cell_list
        if not self.groups:
            return ""
        said = [f"{cell_list(cells, 4)} like {text} (stored {plain})" for text, plain, cells in self.groups.values()]
        return "[Shown in Excel: " + "; ".join(said[:cap]) + (f"; and {len(said) - cap} more" if len(said) > cap else "") + "]"
