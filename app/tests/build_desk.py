"""What the tests of the building part share: files as a person has them (PDF, Word), a stand-in for the model, a call of an office tool as a
chat makes it, and a workbook read after a recalculation. All companies are invented. No model is called."""
from __future__ import annotations

import dataclasses
import json
import re
import threading
import urllib.parse
from pathlib import Path


DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
FILLER = "The parties keep the premises in good repair and tell each other of any damage. Clause {n} says nothing else about the matter at hand."


# ------------------------------------------------------------------------------------------------------------ files
def pdf(path, pages) -> str:
    """A text PDF. pages: a list; each page is a list of lines of text and tables (a table is a list of rows)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=A4)
    for page in pages:
        y = 800
        for part in [page] if isinstance(page, str) else page:
            if isinstance(part, str):
                words, line = part.split(" "), ""
                for w in [*words, None]:
                    if w is None or len(line) + len(w) > 90:
                        c.setFont("Helvetica", 10)
                        c.drawString(50, y, line)
                        y, line = y - 14, ""
                    line = f"{line} {w}".strip() if w else line
                y -= 6
                continue
            for r, row in enumerate(part):
                c.setFont("Helvetica-Bold" if r == 0 else "Helvetica", 10)
                c.drawString(50, y, str(row[0]))
                for k, v in enumerate(row[1:]):
                    c.drawRightString(320 + 90 * k, y, str(v))
                y -= 16
            y -= 10
        c.showPage()
    c.save()
    return str(path)


def long_pdf(path, pages: int, special: dict) -> str:
    """`pages` pages of clauses that answer nothing; special: {page number: its text}."""
    return pdf(path, [special.get(n) or " ".join(FILLER.format(n=f"{n}.{k}") for k in range(4)) for n in range(1, pages + 1)])


def word(path, *parts, rtl: bool = False) -> str:
    """A Word document of paragraphs and tables."""
    from docx import Document
    d = Document()
    for p in parts:
        if isinstance(p, str):
            d.add_paragraph(p)
            continue
        t = d.add_table(rows=len(p), cols=len(p[0]))
        for r, row in enumerate(p):
            for c, v in enumerate(row):
                t.cell(r, c).text = str(v)
    d.save(str(path))
    return str(path)


# --------------------------------------------------------------------------------------------------------- the model
class Reader:
    """A stand-in for the model that reads what it is given. book: {words of the question: (words that hold the answer, the answer, the words
    quoted)}. Without those words in front of it, it says that there is no answer. boom(text) may raise."""

    def __init__(self, book: dict, boom=None):
        self.book, self.boom, self.asked, self._lock = book, boom, [], threading.Lock()

    def chat(self, *, messages, **kw):
        said = "\n".join(m["content"] if isinstance(m["content"], str) else json.dumps(m["content"]) for m in messages if m["role"] != "system")
        with self._lock:
            self.asked.append(said)
        if self.boom:
            self.boom(said)
        out = {"answer": "", "citations": [], "quote": ""}
        for q, (words, answer, quote) in self.book.items():
            if q in said:
                bits = re.split(r"(?=\[[^\]\s]+\.p\d+\])", said)
                hit = [re.match(r"\[([^\]]+)\]", b)[1] for b in bits if b.startswith("[") and _flat(words) in _flat(b)]
                if hit:
                    out = {"answer": answer, "citations": hit[:1], "quote": quote}
                break
        return {"choices": [{"message": {"role": "assistant", "content": json.dumps(out, ensure_ascii=False)}, "finish_reason": "stop"}], "usage": {}}


def _flat(s: str) -> str:
    return re.sub(r"\s+", " ", s)


def stand_in(monkeypatch, reader: Reader) -> Reader:
    """Every engine's client answers with this reader."""
    from meshpool_harness.core.client import LiveClient
    monkeypatch.setattr(LiveClient, "chat", lambda self, **kw: reader.chat(**kw))
    return reader


def no_client(monkeypatch) -> list:
    """No engine may make a client: the list says how often one tried."""
    from meshpool_harness.core.client import LiveClient
    made = []

    def refuse(self, *a, **k):
        made.append(a)
        raise AssertionError("a client was made although the call names no model")
    monkeypatch.setattr(LiveClient, "__init__", refuse)
    return made


def whole(corpus, path, **kw):
    """The file added as a source of its own, read to its end. Without the two arguments it is added the way it was before them, so that a test
    shows the fault itself and not a missing argument."""
    try:
        return corpus.add_file(path, whole=True, own=True, **kw)
    except TypeError:
        return corpus.add_file(path, **kw)


def office(name: str, project, model: str | None = "stand-in", **kw) -> tuple:
    """(text, failed) of an office tool, called as a chat calls it."""
    from meshpool_harness.agent import office_mcp_server as S
    from meshpool_harness.agent.mcp_stdio import ToolFailed
    there = S.tools()
    assert name in there, f"no chat can call {name}: it is not among the office tools"
    try:
        return str(there[name].fn(_project=str(project), **({"_model": model} if model else {}), **kw)), False
    except ToolFailed as e:
        return str(e), True


# ----------------------------------------------------------------------------------------------------- workbooks read
def cells(wb):
    return [c for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None]


def words_of(ws) -> str:
    return "\n".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)


def find(ws, text, exact: bool = False):
    """The first cell whose text holds (or is) `text`."""
    return next((c for row in ws.iter_rows() for c in row if isinstance(c.value, str) and (c.value == text if exact else text.lower() in c.value.lower())), None)


def worked(path):
    """The workbook with the values LibreOffice gives it."""
    from engines.sheets.qa import recalc_values
    return recalc_values(str(path))


def leads_to(cell) -> str:
    """Where a click on this cell goes: "Sources!A2" inside the workbook, else a file or an address; "" for nowhere."""
    h = cell.hyperlink
    if h is not None:
        to = h.location if h.location and not h.target else h.target or ""
        return urllib.parse.unquote(str(to)).lstrip("#").replace("'", "").replace("$", "")
    m = re.search(r'HYPERLINK\(\s*"([^"]+)"', str(cell.value or ""), re.I)
    return urllib.parse.unquote(m[1]).lstrip("#").replace("'", "").replace("$", "") if m else ""


def file_behind(link: str, workbook) -> Path | None:
    """The file a link opens from this workbook, as Excel finds it: beside the workbook, without the part after #."""
    if not link or re.match(r"[a-z]{2,}://", link) and not link.startswith("file:"):
        return None
    whole, cut = (Path(workbook).parent / x.removeprefix("file:///").removeprefix("file:") for x in (link, link.split("#")[0]))
    return whole if whole.exists() else cut                 # a # that was %23 is part of the file's name


def said(x) -> str:
    """A result of any shape as text, so that a test reads what is in it and not how it is kept."""
    def plain(v):
        if dataclasses.is_dataclass(v) and not isinstance(v, type):
            return {f.name: getattr(v, f.name) for f in dataclasses.fields(v)}
        if isinstance(v, (set, tuple, frozenset)):
            return list(v)
        return getattr(v, "__dict__", None) or str(v)
    if isinstance(x, str):
        return x
    if isinstance(x, dict):
        x = {str(k): v for k, v in x.items()}
    return json.dumps(x, default=plain, ensure_ascii=False)


def record(x, cell: str):
    """The innermost part of a result that names this cell ("Plan!C4"), or None."""
    if dataclasses.is_dataclass(x) and not isinstance(x, type) or hasattr(x, "__dict__") and not callable(x):
        x = vars(x)
    if isinstance(x, dict):
        for k, v in x.items():
            if str(k).replace("$", "").replace("'", "") == cell and not isinstance(v, str):
                return {"cell": k, "is": v}
        parts = list(x.values())
    elif isinstance(x, (list, tuple, set)):
        parts = list(x)
    else:
        return None
    for v in parts:
        got = record(v, cell)
        if got is not None:
            return got
    return x if any(isinstance(v, str) and v.replace("$", "").replace("'", "") == cell for v in parts) else None
