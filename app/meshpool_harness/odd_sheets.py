"""Workbooks that are not what their name says (hunt X7, X8): banks and ERP systems send HTML tables, tab text and Excel
2003 XML with an .xls name, which Excel opens after a question; and Excel can save .xlsx as "Strict Open XML", in which
openpyxl finds no sheet at all, so the file was shown as empty."""
from __future__ import annotations

import contextlib
import io
import csv
import tempfile
from pathlib import Path

NAMES = {".xls", ".xlsx", ".xlsm"}
WORDS = {"html": "a web page (an HTML table)", "text": "plain text", "xml": "Excel 2003 XML", "zip": "a newer workbook (.xlsx)"}


def kind(p: Path) -> str:
    """"html", "text", "xml" (Excel 2003) or "zip" for a file with a workbook's name that is something else; "" for a
    workbook, and for a file that is none of these."""
    ext = p.suffix.lower()
    if ext not in NAMES:
        return ""
    try:
        with open(p, "rb") as fh:
            raw = fh.read(65536)
    except OSError:
        return ""
    if raw.startswith(b"PK\x03\x04"):
        return "zip" if ext == ".xls" else ""
    if raw.startswith(b"\xd0\xcf\x11\xe0") or raw[:2] in (b"\x09\x08", b"\x09\x04", b"\x09\x02", b"\x09\x00"):
        return ""                                            # an old binary workbook
    from meshpool_harness.docread import decode_text
    text = decode_text(raw, cut=len(raw) == 65536)
    low = text.lstrip("\ufeff \t\r\n").lower()
    if "urn:schemas-microsoft-com:office:spreadsheet" in low[:4000] and low.startswith("<"):
        return "xml"
    if low.startswith("<") and any(t in low for t in ("<html", "<table", "<!doctype html", "<tr")):
        return "html"
    odd = sum(ord(c) < 32 and c not in "\t\r\n\f" for c in text)
    return "text" if low and not odd and "\ufffd" not in text else ""


def _tables(text: str) -> list[list[list[str]]]:
    """The rows of each table in a page of HTML."""
    from html.parser import HTMLParser
    out: list = [[]]

    class Page(HTMLParser):
        cell: list | None = None

        def handle_starttag(self, tag, attrs):
            if tag == "table":
                out.append([])
            elif tag == "tr":
                self.close_cell()
                out[-1].append([])
            elif tag in ("td", "th"):
                self.close_cell()
                self.cell = []
            elif tag == "br" and self.cell is not None:
                self.cell.append(" ")

        def handle_endtag(self, tag):
            if tag in ("td", "th", "tr", "table"):
                self.close_cell()

        def handle_data(self, data):
            if self.cell is not None:
                self.cell.append(data)

        def close_cell(self):
            if self.cell is not None:
                if not out[-1]:
                    out[-1].append([])
                out[-1][-1].append(" ".join("".join(self.cell).split()))
                self.cell = None
    page = Page()
    page.feed(text)
    page.close()
    return [t for t in out if any(any(r) for r in t)]


def _xml_sheets(raw: bytes) -> list[tuple[str, list[list[str]]]]:
    """[(sheet, rows)] of an Excel 2003 XML workbook."""
    import xml.etree.ElementTree as ET
    ns = "{urn:schemas-microsoft-com:office:spreadsheet}"
    out = []
    for ws in ET.fromstring(raw).iter(ns + "Worksheet"):
        rows: list = []
        for row in ws.iter(ns + "Row"):
            rows += [[]] * min(100, max(0, int(row.get(ns + "Index") or 0) - 1 - len(rows)))
            cells: list = []
            for c in row.iter(ns + "Cell"):
                cells += [""] * min(1000, max(0, int(c.get(ns + "Index") or 0) - 1 - len(cells)))
                data = c.find(ns + "Data")
                cells.append("" if data is None else "".join(data.itertext()))
            rows.append(cells)
        out.append((ws.get(ns + "Name") or "Sheet", rows))
    return out


def read(p: Path, what: str, rows: int = 200) -> str:
    """The text of such a file, read as what it is, with a line that says so."""
    from meshpool_harness import csv_shape
    from meshpool_harness.docread import _md_table, decode_text
    raw = p.read_bytes()
    if what == "xml":
        sheets = _xml_sheets(raw)
    elif what == "html":
        text = decode_text(raw)
        sheets = [(f"Table {i}", t) for i, t in enumerate(_tables(text), start=1)]
        if not sheets:
            from meshpool_harness.docread import _strip_html
            return f"# {p.name}\n[This {p.suffix} file is really {WORDS[what]}.]\n\n{_strip_html(text)}"
    else:
        text = decode_text(raw)
        sep = csv_shape.separator(text)[0]
        sheets = [("Text", list(csv.reader(io.StringIO(csv_shape.without_sep_line(text), newline=""), delimiter=sep)))]
    out = [f"# {p.name}\n[This {p.suffix} file is really {WORDS[what]}; it was read as that.]"]
    if what != "xml":                                        # texts, as in a CSV: "125.000,00" is said, not left to a guess
        from meshpool_harness.docread import _table_lines
        out += dict.fromkeys(line for _, table in sheets for line in _table_lines(table, sep if what == "text" else ""))
    for name, table in sheets:
        out.append(f"\n## {name} ({len(table)} rows x {max(map(len, table), default=0)} columns)\n"
                   + (_md_table(table[:rows]) or "(empty)"))
        if len(table) > rows:
            out.append(f"[first {rows} of {len(table)} rows; use analyze_data for the rest]")
    return "\n".join(out)


@contextlib.contextmanager
def through_libreoffice(p: Path):
    """A copy of a workbook openpyxl finds no sheets in, as LibreOffice writes it; ValueError when that is not
    possible, so that it is never taken for an empty workbook."""
    from meshpool_harness import lo_run, lo_session, office_runtime
    why = office_runtime.missing_reason() if not (exe := office_runtime.find_soffice()) else ""
    if exe:
        with tempfile.TemporaryDirectory(prefix="meshpool-sheets-") as tmp:
            made = lo_session.convert(exe, str(p), "xlsx", tmp, 120)
            if made is None:
                r = lo_run.run_soffice([exe, f"-env:UserInstallation={(Path(tmp) / 'lo').as_uri()}", "--headless", "--calc",
                                        "--convert-to", "xlsx", "--outdir", tmp, str(p)], 120)
                made = Path(tmp) / (p.stem + ".xlsx")
                why = lo_run.failure_reason(r.returncode, r.stderr or r.stdout or "", exe) if not made.is_file() else ""
            if Path(made).is_file():
                yield Path(made)
                return
    from meshpool_harness.docread_more import Plain
    raise Plain(f"no sheet could be read from it ({why.rstrip('.') or 'an unusual workbook format'}). It is not empty: "
                     "ask the user to save it again as an Excel Workbook (.xlsx)")
