"""Shared pieces of the review-edits tests: one file of each kind a person works with (a document, a workbook, a deck, a
script), the edits an agent makes to them, and the real app driven by a scripted model (testkit/mock_llm.py)."""
from __future__ import annotations

import json
import socket
import sys
import time
import zipfile
from pathlib import Path

import f1_support

REPO = Path(__file__).resolve().parents[2]
PARAS = ["Our offer", "The price is 100 pounds a month.", "Delivery takes six weeks.", "Payment is due in 30 days."]
CODE = "def price(n):\n    return n * 10\n\n\ndef tax(n):\n    return n * 0.2\n\n\n# keep\n" + "x = 1\n" * 12 + "\n\ndef total(n):\n    return price(n) + tax(n)\n"


def make_files(d: Path) -> None:
    """What the person has before the agent starts."""
    import docx
    import openpyxl
    from openpyxl.chart import BarChart, Reference
    from pptx import Presentation
    doc = docx.Document()
    doc.add_heading(PARAS[0], 1)
    for p in PARAS[1:]:
        doc.add_paragraph(p)
    doc.save(d / "Proposal.docx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Prices"
    for r in (["Item", "Price"], ["Roses", 10], ["Tulips", 20], ["Lilies", 30]):
        ws.append(r)
    ws["B5"] = "=SUM(B2:B4)"
    ch = BarChart()
    ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=4), titles_from_data=True)
    ws.add_chart(ch, "D2")
    wb.create_sheet("Notes")["A1"] = "Prices are from March"
    wb.save(d / "Budget.xlsx")
    pr = Presentation()
    for title, body in (("Our plan", "Grow in Cairo"), ("Costs", "Rent is 4,000 a month"), ("Next steps", "Hire two people")):
        s = pr.slides.add_slide(pr.slide_layouts[1])
        s.shapes.title.text, s.placeholders[1].text = title, body
    pr.save(d / "Pitch.pptx")
    (d / "shop.py").write_text(CODE)
    (d / "letter.txt").write_text("Dear Sara,\nSee you on Monday.\nBest,\nOmar\n")


def edit_files(d: Path, which=("docx", "xlsx", "pptx", "py", "new")) -> None:
    """What the agent does in one reply: two changes in each file, and one new file."""
    import docx
    import openpyxl
    from pptx import Presentation
    if "docx" in which:
        doc = docx.Document(d / "Proposal.docx")
        doc.paragraphs[1].runs[0].text = "The price is 120 pounds a month."
        doc.paragraphs[3].runs[0].text = "Payment is due in 14 days."
        doc.save(d / "Proposal.docx")
    if "xlsx" in which:
        wb = openpyxl.load_workbook(d / "Budget.xlsx")
        wb["Prices"]["B2"], wb["Prices"]["B3"] = 11, 22
        wb.save(d / "Budget.xlsx")
    if "pptx" in which:
        pr = Presentation(d / "Pitch.pptx")
        pr.slides[1].placeholders[1].text = "Rent is 5,000 a month"
        pr.slides[2].shapes.title.text = "What happens next"
        pr.save(d / "Pitch.pptx")
    if "py" in which:
        (d / "shop.py").write_text(CODE.replace("n * 10", "n * 12").replace("price(n) + tax(n)", "price(n) + tax(price(n))"))
    if "new" in which:
        (d / "Summary.md").write_text("# Summary\n\nPrices went up.\n")


def doc_text(p: Path) -> list:
    """The paragraphs, then the words in tables."""
    import docx
    d = docx.Document(p)
    return [x.text for x in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells]


def own_line(p: Path) -> None:
    """The person adds a line to the document themselves, after the agent."""
    import docx
    d = docx.Document(p)
    d.add_paragraph("My own line.")
    d.save(p)


def cells(p: Path, sheet="Prices") -> dict:
    import openpyxl
    return {c.coordinate: c.value for row in openpyxl.load_workbook(p)[sheet].iter_rows() for c in row if c.value is not None}


def slides(p: Path) -> list:
    from pptx import Presentation
    return [[s.text_frame.text for s in sl.shapes if s.has_text_frame] for sl in Presentation(p).slides]


def parts(p: Path) -> dict:
    with zipfile.ZipFile(p) as z:
        return {n: z.read(n) for n in z.namelist()}


# ---- the real app, with a model that does what the test says ----------------------------------------------------------
_OVER = '''def _asked_tools(messages, names):
    cases = json.load(open(CASES))
    at = calls = None
    for i, m in enumerate(messages):
        if m["role"] == "user":
            c = m.get("content")
            t = c if isinstance(c, str) else " ".join(x.get("text", "") for x in c if isinstance(x, dict))
            for ask, cs in cases.items():
                if ask in t:
                    at, calls = i, cs
    if at is None or str(messages[0].get("content", "")).startswith("You are the INDEPENDENT"):
        return None
    done = [m for m in messages[at + 1:] if m["role"] == "tool"]
    if len(done) < len(calls) and isinstance(calls[len(done)], list):              # [a tool of the app, its arguments]
        name, args = calls[len(done)]
        return ("tool", next((n for n in names if n.endswith("__" + name)), "mcp__meshpool-office__" + name), args)
    return ("text", "Done.") if len(done) >= len(calls) else (_run(names, calls[len(done)]) or ("text", "No tool."))


'''


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class App(f1_support.App):
    """The app on this computer with a scripted model: `ask(chat, text, [a shell command, or [tool, arguments]])`."""

    def __init__(self, tmp: Path, port: int = 0):
        tmp.mkdir(parents=True, exist_ok=True)
        self.cases = tmp / "cases.json"
        self.cases.write_text("{}")
        src = (REPO / "testkit" / "mock_llm.py").read_text()
        a, b = src.index("def _asked_tools"), src.index("def plan(messages, tools)")
        (tmp / "mock.py").write_text(src[:a] + _OVER.replace("CASES", repr(str(self.cases))) + src[b:].replace(
            '"n_msgs":', '"asked": [m.get("content") for m in body.get("messages", []) if m["role"] == "user"][-2:], "n_msgs":', 1))
        super().__init__(tmp, port or free_port(), port + 1 if port else free_port(), mock_script=str(tmp / "mock.py"))

    def call(self, path: str, body=None):
        return self.api(path, body)

    def new_chat(self, folder: Path, kind: str = "cowork") -> str:
        self.call("/api/projects", {"action": "add", "path": str(folder)})
        return self.call("/api/agent", {"workdir": str(folder), "harness": "meshpool-work", "kind": kind, "mode": "bypass"})["id"]

    def send(self, sid: str, text: str, commands: list) -> None:
        cs = json.loads(self.cases.read_text())
        self.cases.write_text(json.dumps(cs | {text: commands}))
        self.call(f"/api/agent/{sid}/send", {"text": text})

    def idle(self, sid: str, secs: int = 120) -> dict:
        time.sleep(0.5)
        end = time.time() + secs
        while time.time() < end:
            v = self.call(f"/api/agent/{sid}?since=0")
            if v["state"] in ("idle", "error"):
                return v
            time.sleep(0.3)
        raise AssertionError("the chat did not finish\n" + (self.tmp / "ui.log").read_text(errors="replace")[-2000:])

    def ask(self, sid: str, text: str, commands: list) -> dict:
        self.send(sid, text, commands)
        return self.idle(sid)


def edit_command(folder: Path, which=("docx", "xlsx", "pptx", "py", "new")) -> str:
    """The shell command with which the scripted agent makes edit_files' changes."""
    code = f"import sys; sys.path.insert(0, {str(Path(__file__).parent)!r}); from pathlib import Path; import review_support as r; r.edit_files(Path({str(folder)!r}), {tuple(which)!r})"
    return f'"{sys.executable}" -c "{code}"'
