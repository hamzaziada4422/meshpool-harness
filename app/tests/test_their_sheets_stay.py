"""What stood in a file of the person keeps its page, widths, fonts and charts after a turn; only sheets the turn made are tidied.

31 December 2026: a person attached a workbook, the script of the model added a sheet and saved it under the same name into the chat's
folder. The end of the turn took the whole file for its own work: the person's sheets went from portrait to landscape, were fitted to one
page and got wider columns. These tests run the real agent loop with a scripted model. The script keeps a copy of what it wrote, so every
difference is meshpool's own doing."""
from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import sys
import textwrap
import time
import zipfile
from pathlib import Path

import openpyxl
import pytest
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import config as C, office_finish as OF, xl_origin as XO  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.checkpoints import Checkpoints  # noqa: E402
from meshpool_harness.xl_values import _sheet_parts  # noqa: E402

OLD = __import__("datetime").datetime(2026, 3, 2, 9, 30)


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    for k, v in (("MESHPOOL_HOME", tmp_path / "home"), ("MESHPOOL_MCP", tmp_path / "none.json"), ("MESHPOOL_API_KEY", "k"), ("MH_GRADER", "0"),
                 ("MH_LOOK_REVIEW", "0"), ("MH_LEARN", "0"), ("MH_OFFICE_FINISH_GATE", "1"), ("MH_OFFICE_GATE_RENDER", "0")):
        monkeypatch.setenv(k, str(v))
    C.ensure_home()


# ------------------------------------------------------------------------------------------------ the person's workbooks
def _plan(name="Plan", chart=False):
    """A harbour café: a wide plan and a list, no page chosen, and words that the next cell cuts."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = name
    ws.append(["Line", "What it is for", *[f"Month {m}" for m in range(1, 13)]])
    for i, line in enumerate(("Coffee and tea over the counter", "Cakes", "Catering for the sailing club", "Rent of the terrace")):
        ws.append([line, "Takings of the whole week", *[100 * (i + 1) + m for m in range(12)]])
    ws.column_dimensions["A"].width = 9
    if chart:
        ch = BarChart()
        ch.add_data(Reference(ws, min_col=3, min_row=1, max_row=5), titles_from_data=True)
        ws.add_chart(ch, "B2")
    li = wb.create_sheet("Suppliers")
    for r in (["Supplier", "Town", "Terms"], ["Roastery on the quay", "Kingsport", "30 days"], ["Mill and oven", "Ardal", "14 days"], ["Dairy of the valley", "Hest", "7 days"]):
        li.append(r)
    wb.properties.creator, wb.properties.created = "Ines Brandt", OLD
    return wb


def _bytes(wb) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _parts(data: bytes, change=None, drop=()) -> bytes:
    """The same file with change(name, text) for each XML part, and without the parts that start with one of `drop`."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new:
        for n in z.namelist():
            if not n.startswith(tuple(drop) or ("\0",)):
                new.writestr(n, change(n, z.read(n).decode()) if change and n.endswith((".xml", ".rels")) else z.read(n))
    return out.getvalue()


def plain():
    return _bytes(_plan())


def libreoffice():
    """Every sheet with the page LibreOffice writes: full size, no fit."""
    wb = _plan()
    for ws in wb:
        ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.scale, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "portrait", 9, 100, 1, 1
        ws.sheet_properties.pageSetUpPr = openpyxl.worksheet.properties.PageSetupProperties(fitToPage=False)
    return _parts(_bytes(wb), lambda n, x: x.replace("Microsoft Excel", "LibreOffice/24.2"))


def from_the_web():
    """As Google Sheets saves one: nothing says who made it, or when."""
    return _parts(plain(), lambda n, x: re.sub(r"<(?:Override|Relationship)\b[^>]*docProps[^>]*/>", "", x).replace("4F81BD", "4285F4"), ("docProps/",))


def bare_fonts():
    """Cells whose font names no typeface, as an export wrote them."""
    wb = _plan()
    for c in wb["Plan"][1]:
        c.font = Font(bold=True)
    return _bytes(wb)


def in_georgia():
    """A look of its own, which goes with the cells when they are copied."""
    wb = _plan()
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                c.font = Font(name="Georgia", size=9)
    return _bytes(wb)


def charted():
    return _bytes(_plan(chart=True))


def chosen_page():
    wb = _plan()
    ws = wb["Plan"]
    ws.page_setup.orientation, ws.page_setup.scale, ws.freeze_panes, ws.print_area, ws.row_dimensions[2].height = "portrait", 71, "C2", "A1:F5", 31
    wb["Suppliers"].sheet_properties.pageSetUpPr = openpyxl.worksheet.properties.PageSetupProperties(fitToPage=False)
    wb.active = 1
    return _bytes(wb)


def exported_now():
    """Made a moment ago by a program, and in the clock of another country: later than the turn."""
    wb = _plan()
    wb.properties.created = __import__("datetime").datetime(2099, 1, 1)
    return _bytes(wb)


ADD = textwrap.dedent("""
    s = wb.create_sheet("Summary")
    s.append(["Line", "What it says in one sentence", "Takings of the year", *[f"Quarter {q}" for q in range(1, 9)]])
    for r in (["Coffee", "It carries the rest of the house", 1266], ["Cakes", "It grows with the terrace", 2466], ["Catering", "Two clubs", 3666]):
        s.append([*r, *range(8)])
    s["A1"].font, s.column_dimensions["B"].width = Font(bold=True, italic=True), 9
    ch = BarChart(); ch.add_data(Reference(s, min_col=3, min_row=1, max_row=4), titles_from_data=True); s.add_chart(ch, "B2")
""")
OPEN = "wb = load_workbook(SRC)" + ADD
FRESH_COPY = textwrap.dedent("""
    src = load_workbook(SRC)
    wb = Workbook(); wb.remove(wb.active)
    for a in src:
        b = wb.create_sheet(a.title + " 2027")
        for row in a.iter_rows():
            for c in row:
                b[c.coordinate].value, b[c.coordinate].font = c.value, copy(c.font)
""") + ADD


def _post(monkeypatch, replies):
    replies = list(replies)

    def fake(self_, base, key, body, stream):
        nxt = replies.pop(0) if replies else {"role": "assistant", "content": "Done."}
        return {"choices": [{"message": nxt, "finish_reason": "stop"}], "usage": {"prompt_tokens": 100, "completion_tokens": 10}}, False
    monkeypatch.setattr(core.Agent, "_post", fake)


class Chat:
    def __init__(self, tmp_path, monkeypatch):
        self.tmp, self.mp, self.root = tmp_path, monkeypatch, tmp_path / "chat"
        self.root.mkdir()
        self.agent = core.Agent(str(self.root), emit=lambda e: None, mode="full")
        self.agent.checkpoint = self.cp = Checkpoints(str(self.root), tmp_path / "store", mode="journal")
        self.raw = tmp_path / "raw"
        self.raw.mkdir()

    def sent(self, name: str, data: bytes) -> Path:
        p = self.tmp / "home" / "runs" / "_uploads" / "chat-x" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def turn(self, ask: str, script: str, src, out: str):
        """One turn: the model runs the script, which saves `out` and a copy of it in raw/. Returns (the copy, the file after the turn)."""
        code = ("import os\nfrom copy import copy\nfrom openpyxl import Workbook, load_workbook\nfrom openpyxl.chart import BarChart, Reference\n"
                f"from openpyxl.styles import Font\nSRC = {str(src)!r}\n" + script.strip()
                + f"\nwb.save({out!r})\nimport shutil\nshutil.copyfile({out!r}, {str(self.raw / out)!r})\n")
        py = self.raw / "step.py"
        py.write_text(code)
        _post(self.mp, [{"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
            "name": "bash", "arguments": json.dumps({"command": f"{sys.executable} {py}"})}}]},
            {"role": "assistant", "content": f"{out} has a sheet more: Summary."}])
        self.cp.begin_turn(ask, 1, 0)
        self.agent.send(ask)
        self.cp.end_turn()
        assert (self.raw / out).is_file(), self.agent.messages[-4:]
        return self.raw / out, self.root / out


    def typed(self, out: str, *steps, args="") -> dict:
        """One turn whose steps are typed into the shell, as the model does it. Returns what view_output is told of `out` in it."""
        _post(self.mp, [{"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {
            "name": "bash", "arguments": json.dumps({"command": f"{sys.executable} - {args} <<'PY'\n{code}\nPY"})}}]} for i, code in enumerate(steps)] + [
            {"role": "assistant", "content": f"{out} is ready."}])
        self.cp.begin_turn("Write down the takings", 1, 0)
        self.agent.send("Write down the takings")
        assert (self.root / out).is_file(), self.agent.messages[-6:]
        told = self.agent._whose_sheets("x__view_output", out)
        self.cp.end_turn()
        return told


def _sheets(path) -> dict:
    """{sheet: everything that says how it looks}: its XML, its drawing and charts, and the font of each cell."""
    wb, out = openpyxl.load_workbook(path), {}
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        for s, part in _sheet_parts(z).items():
            rels = f"xl/worksheets/_rels/{Path(part).name}.rels"
            drawn = [z.read("xl/drawings/" + x) for x in re.findall(r'drawings/(drawing\d+\.xml)"', z.read(rels).decode())] if rels in names else []
            fonts = {c.coordinate: (c.font.name, c.font.sz, c.font.b, c.font.i) for row in wb[s].iter_rows() for c in row}
            out[s] = (z.read(part), drawn, fonts)
        out["the workbook"] = [z.read(n) for n in ("xl/workbook.xml", "docProps/core.xml")]
    return out


def _same_but(raw, now, made: set):
    a, b = _sheets(raw), _sheets(now)
    assert list(a) == list(b)
    for s in a:
        if s not in made:
            assert a[s] == b[s], f"{s} was changed"


def _tidied(path, sheet: str):
    ws = openpyxl.load_workbook(path)[sheet]
    assert ws.page_setup.orientation == "landscape" and ws.sheet_properties.pageSetUpPr.fitToPage and ws.page_setup.fitToWidth == 1
    assert ws.column_dimensions["B"].width > 20 and (ws["A1"].font.name, ws["A1"].font.sz) == ("Calibri", 11)
    assert ws._charts[0].anchor._from.col > 10 or ws._charts[0].anchor._from.row > 3


RENAMED = "wb = load_workbook(SRC)\nwb['Plan'].title = 'Plan 2027'" + ADD
COPIED = "wb = load_workbook(SRC)\nwb.copy_worksheet(wb['Plan']).title = 'Plan, as it was'" + ADD


@pytest.mark.parametrize("book,name,script,out", [
    (plain, "Plan.xlsx", OPEN, "Plan.xlsx"), (plain, "Plan.xlsx", OPEN, "Plan v2.xlsx"), (plain, "Plan.xlsx", RENAMED, "Plan.xlsx"),
    (plain, "Plan.xlsx", COPIED, "Plan.xlsx"), (plain, "Plan.xlsm", OPEN, "Plan.xlsx"), (libreoffice, "Plan.xlsx", OPEN, "Plan.xlsx"),
    (from_the_web, "Plan.xlsx", OPEN, "Plan.xlsx"), (bare_fonts, "Plan.xlsx", OPEN, "Plan.xlsx"), (charted, "Plan.xlsx", RENAMED, "Plan v2.xlsx"),
    (chosen_page, "Plan.xlsx", OPEN, "Plan.xlsx"), (exported_now, "Plan.xlsx", OPEN, "Plan.xlsx"), (in_georgia, "Plan.xlsx", FRESH_COPY, "Plan 2027.xlsx"),
], ids=["same name", "another name", "renamed", "copied", "xlsm", "LibreOffice", "no date", "bare fonts", "chart", "page chosen", "date ahead", "cells copied"])
def test_the_persons_sheets_stay_and_the_new_one_is_tidied(tmp_path, monkeypatch, book, name, script, out):
    c = Chat(tmp_path, monkeypatch)
    src = c.sent(name, book())
    raw, now = c.turn(f"Add a summary sheet.\n\n[The user sent a file: '{name}' (9 KB). It is saved at: {src}. It is a binary file]", script, src, out)
    _same_but(raw, now, {"Summary"})
    _tidied(now, "Summary")


# ------------------------------------------------------------------------------------------------ the end of a turn by itself
HEAD = """import glob, os, shutil, sys
from io import BytesIO
from pathlib import Path
import openpyxl
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
OUT, SRC, name = sys.argv[1], sys.argv[2], "more"
ROWS = [["Line", "What it is for", *[f"Month {m}" for m in range(1, 13)]]] + [[w, "Takings of the whole week", *range(12)] for w in ("Coffee", "Cakes", "Rent")]
"""


class Turn:
    """An open turn in a folder, and what meshpool does at its end: the tidying, then the fonts (office_finish)."""
    def __init__(self, tmp_path, **had):
        self.root = tmp_path / "chat"
        self.root.mkdir()
        for name, data in had.items():
            (self.root / f"{name}.xlsx").write_bytes(data)
        self.cp = Checkpoints(str(self.root), tmp_path / "store", mode="journal")
        self.cp.begin_turn("x")

    def save(self, name: str, wb) -> Path:
        with self.cp.tool("exec_command", {"cmd": "python step.py"}):
            wb.save(self.root / name)
        return self.root / name

    def run(self, *steps, src="") -> None:
        """Each step as the model writes it: a script, with the name of the workbook and the person's file (src) as its arguments."""
        for n, code in enumerate(steps):
            py = self.root.parent / f"step{n}.py"
            py.write_text(HEAD + code)
            with self.cp.tool("exec_command", {"cmd": f"python {py.name} more.xlsx"}):
                subprocess.run([sys.executable, str(py), "more.xlsx", str(src)], cwd=self.root, check=True, timeout=60)

    def end(self, p: Path, **chat) -> dict:
        """{sheet: was it changed}"""
        was = _sheets(p)
        core._recent_office.__dict__.pop("cache", None)                                    # a walk is kept for two seconds
        core._cache_formula_values(str(self.root), 0, self.cp, [], chat)
        OF.Gate(self.root, 0, render=False, own=self.cp.own_write, made=lambda q: XO.made(self.cp, q, **chat))._mend()
        now = _sheets(p)
        return {s: was[s] != now[s] for s in was if s != "the workbook"}


def _add(wb, title="Summary", font=None):
    ws = wb.create_sheet(title)
    for r in (["Line", "What it says in one sentence", "Takings"], ["Coffee", "It carries the rest of the house", 1266], ["Cakes", "It grows", 2466]):
        ws.append(r)
    ws["A1"].font = font or Font(bold=True, italic=True)
    return wb


def _open(data: bytes):
    return openpyxl.load_workbook(io.BytesIO(data))


def test_a_file_of_an_earlier_turn_or_of_an_added_folder_or_named_by_a_step_is_the_persons(tmp_path):
    t = Turn(tmp_path, old=plain())
    assert t.end(t.save("new.xlsx", _add(_open(plain())))) == {"Plan": False, "Suppliers": False, "Summary": True}
    (tmp_path / "linked" / "2026").mkdir(parents=True)
    (tmp_path / "linked" / "2026" / "a b.xlsx").write_bytes(charted())
    for n, chat in enumerate(({"folders": [tmp_path / "linked"]}, {"named": XO.named([{"role": "assistant", "tool_calls": [{"function": {"arguments": json.dumps(
            {"command": f"python - <<E\nwb = load_workbook('{tmp_path}/linked/2026/a b.xlsx')\nE"})}}]}])})):
        t = Turn(tmp_path / f"t{n}") if (tmp_path / f"t{n}").mkdir() is None else None
        wb = _open(charted())
        wb["Plan"].title = "Forecast"
        assert t.end(t.save("new.xlsx", _add(wb)), **chat) == {"Forecast": False, "Suppliers": False, "Summary": True}


def test_where_a_sheet_comes_from_isnt_known_so_it_stays(tmp_path):
    """Opened from a file outside the chat, or with one sheet of theirs gone: the one that looks new may be that one."""
    t = Turn(tmp_path)
    assert not any(t.end(t.save("new.xlsx", _add(_open(plain())))).values())
    wb = _add(_open(plain()))
    del wb["Suppliers"]
    (tmp_path / "sent.xlsx").write_bytes(plain())
    p = t.save("less.xlsx", wb)
    was = _sheets(p)
    t.end(p, sent=[tmp_path / "sent.xlsx"])                                           # the turn's own font gets its typeface all the same
    assert {n: x[0] for n, x in was.items()} == {n: x[0] for n, x in _sheets(p).items()}


@pytest.mark.parametrize("beside", ["xls", ""])
def test_an_old_xls_that_libreoffice_turned_into_this_file_is_the_persons(tmp_path, beside):
    """The old kind isn't read here, the new file has no day, and openpyxl writes the day of today into it. LibreOffice also saves workbooks that
    the turn made itself, and those are tidied."""
    t = Turn(tmp_path)
    (tmp_path / "Plan.xls").write_bytes(b"\xd0\xcf\x11\xe0 an old workbook")
    data = _parts(plain(), lambda n, x: re.sub(r"<dcterms:created.*?</dcterms:created>", "", x).replace("4F81BD", "18A303").replace('name="Office"', 'name="LibreOffice"'))
    got = t.end(t.save("Plan.xlsx", _add(_open(data))), sent=[tmp_path / "Plan.xls"] if beside else [])
    assert got == dict.fromkeys(("Plan", "Suppliers", "Summary"), not beside)


def test_a_plan_that_libreoffice_itself_saved(tmp_path):
    """Its own file, not one written like it: with and without formulas in the sheet the turn adds."""
    from engines.forge.common import soffice_convert
    from meshpool_harness.office_runtime import unavailable_reason
    if unavailable_reason():
        pytest.skip("no LibreOffice here")
    (tmp_path / "src.xlsx").write_bytes(plain())
    (tmp_path / "up").mkdir()
    sent = Path(soffice_convert(str(tmp_path / "src.xlsx"), "xlsx", str(tmp_path / "up")))
    wb = _add(openpyxl.load_workbook(sent))
    assert wb["Plan"].page_setup.scale == 100 and wb["Plan"].page_setup.fitToWidth == 1
    wb["Summary"]["C5"] = "=SUM(C2:C4)"
    t = Turn(tmp_path)
    p = t.save("Plan.xlsx", wb)
    assert t.end(p, sent=[sent]) == {"Plan": False, "Suppliers": False, "Summary": True}
    ws = openpyxl.load_workbook(p, data_only=True)["Summary"]
    assert ws["C5"].value == 3732 and ws.page_setup.orientation


def _steps(code: str) -> dict:
    """What the chat knows after a step ran this code."""
    return {"named": XO.named([{"role": "assistant", "tool_calls": [{"function": {"name": "bash", "arguments": json.dumps({"command": code})}}]}])}


@pytest.mark.parametrize("book", [plain, from_the_web])
def test_the_persons_figures_in_a_new_workbook_of_the_turn_are_tidied_with_it(tmp_path, book):
    """The sheet Data of a report held the rows of the file that was sent, in no look at all, and stayed cut over three pages."""
    t = Turn(tmp_path)
    (tmp_path / "sent.xlsx").write_bytes(book())
    wb = openpyxl.Workbook()
    wb.active.title = "Data"
    for row in _open(book())["Plan"].iter_rows(values_only=True):
        wb.active.append(row)
    p = t.save("Report.xlsx", _add(wb))
    assert t.end(p, sent=[tmp_path / "sent.xlsx"], **_steps(f"load_workbook('{tmp_path}/sent.xlsx')")) == {"Data": True, "Summary": True}


def _own(sheets=("Report",), first=1):
    """A wide workbook that a step makes from nothing."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name in sheets:
        ws = wb.create_sheet(name)
        ws.append(["Line", "What it is for", *[f"Month {m}" for m in range(1, 13)]])
        for i, line in enumerate(("Coffee and tea over the counter", "Cakes", "Rent of the terrace")):
            ws.append([line, "Takings of the whole week", *[first * (i + 1) + m for m in range(12)]])
    return wb


def _no_page(ws):
    ws.page_setup, ws.sheet_properties.pageSetUpPr = openpyxl.worksheet.page.PrintPageSetup(worksheet=ws), None


def _pages(p) -> dict:
    return {ws.title: ws.page_setup.orientation for ws in openpyxl.load_workbook(p)}


@pytest.mark.parametrize("again", ["made anew", "opened"])
@pytest.mark.parametrize("changed", [False, True], ids=["as it was", "changed by the person"])
def test_the_next_version_of_a_workbook_the_chat_made_is_its_own_unless_the_person_changed_it(tmp_path, changed, again):
    """Turn 2 ran the script once more with one figure changed: the second version stood upright, on two pages, with its words cut."""
    t = Turn(tmp_path)
    first = _own()
    first.properties.created -= __import__("datetime").timedelta(seconds=1)                # no script runs again within the same second
    p = t.save("Report.xlsx", first)
    t.end(p)
    t.cp.end_turn()
    assert _pages(p) == {"Report": "landscape"}
    if changed:
        wb = openpyxl.load_workbook(p)
        wb["Report"]["A9"] = "Ask the harbour master"
        _no_page(wb["Report"])
        wb.save(p)
    t.cp.begin_turn("a second version")
    assert XO.whose(t.cp, p) == (([], ["Report"], []) if changed else (["Report"], [], []))
    wb = _own(("Report", "Outlook"), 2) if again == "made anew" else openpyxl.load_workbook(p)
    if again == "opened":
        ws = wb.copy_worksheet(wb["Report"])
        ws.title = "Outlook"
        for row in ws.iter_rows():
            for c in row:
                c.value = f"{c.coordinate} is quite another thing"
        _no_page(wb["Report"]), _no_page(ws)
    v2 = t.save("Report v2.xlsx", wb)
    t.end(v2)
    theirs = changed and again == "opened"
    assert _pages(v2) == {"Report": None if theirs else "landscape", "Outlook": "landscape"}
    assert XO.whose(t.cp, v2) == ((["Outlook"], ["Report"], []) if theirs else (["Report", "Outlook"], [], []))


def test_what_the_chat_made_is_known_after_the_app_was_closed(tmp_path):
    t = Turn(tmp_path)
    p = t.save("Report.xlsx", _add(openpyxl.Workbook()))
    t.end(p)
    t.cp.end_turn()
    again = Checkpoints(str(t.root), tmp_path / "store", mode="journal")
    again.begin_turn("go on")
    assert XO.whose(again, p) == (["Sheet", "Summary"], [], [])


def _no_date() -> bytes:
    """As a program writes one that says neither who made it nor when, and has no colours: openpyxl gives it all that a new one has."""
    return _parts(plain(), lambda n, x: re.sub(r"<(?:Override|Relationship)\b[^>]*(?:docProps|theme)[^>]*/>", "", x), ("docProps/", "xl/theme/"))


def test_a_file_without_date_from_a_place_nobody_knows_is_known_by_its_colours(tmp_path):
    t = Turn(tmp_path)
    assert not any(t.end(t.save("new.xlsx", _add(_open(from_the_web())))).values())


@pytest.mark.parametrize("where", ["sent", "folders", "named", "chat"])
def test_a_file_without_date_and_colours_is_the_persons_where_the_chat_knows_it(tmp_path, where):
    """From anywhere else it can't be told from a new one, which is the limit that xl_origin names."""
    t = Turn(tmp_path, **({"old": _no_date()} if where == "chat" else {}))
    (tmp_path / "linked").mkdir()
    (tmp_path / "linked" / "old.xlsx").write_bytes(_no_date())
    at = tmp_path / "linked" / "old.xlsx"
    chat = {"sent": {"sent": [at]}, "folders": {"folders": [at.parent]}, "named": _steps(f"load_workbook('{at}')")}.get(where, {})
    assert t.end(t.save("new.xlsx", _add(_open(_no_date()))), **chat) == {"Plan": False, "Suppliers": False, "Summary": True}


SAVED = "\nwb.create_sheet('Summary')\nwb.save('more.xlsx')"


@pytest.mark.parametrize("code", [
    "wb = load_workbook('../share/ledger.xlsx')" + SAVED, "wb = load_workbook(sys.argv[2])" + SAVED, "def make(x): return SRC\nwb = openpyxl.open(make('ledger'))" + SAVED,
    "from openpyxl import load_workbook as lw\nfolder = os.path.dirname(SRC)\nwb = lw(f'{folder}/ledger.xlsx')" + SAVED, "def add(src, out):\n    wb = load_workbook(src)\n    wb.save(out)\nadd(SRC, 'more.xlsx')",
    "def get(p):\n    return load_workbook(p)\nwb = get(SRC)" + SAVED, "if SRC:\n    wb = load_workbook(SRC)\nelse:\n    wb = Workbook()" + SAVED,
    "for f in glob.glob('../share/*'):\n    wb = load_workbook(f)\n    wb.save('more.xlsx')", "def add_summary(wb, out):\n    wb.create_sheet('Summary')\n    wb.save(out)\nwb = load_workbook(SRC)\nadd_summary(wb, 'more.xlsx')",
    "shutil.copyfile(SRC, OUT)\nwb = load_workbook(OUT)" + SAVED, "import runpy\nsys.argv = ['build.py', SRC, OUT]\nrunpy.run_path('build.py')",
    "import subprocess\nsubprocess.run(f'cp ../share/*.xlsx {OUT}', shell=True, check=True)\nwb = Workbook()\nwb = load_workbook(OUT)" + SAVED,
    "class B:\n    def open(self, p):\n        self.wb = load_workbook(p)\n    def done(self):\n        self.wb.save('more.xlsx')\nb = B()\nb.open(SRC)\nb.done()"])
def test_a_persons_file_opened_under_any_name_and_saved_under_a_new_one_stays(tmp_path, code):
    """It keeps its day, whatever the code looks like that opened it."""
    t = Turn(tmp_path)
    (tmp_path / "share").mkdir()
    (tmp_path / "share" / "ledger.xlsx").write_bytes(plain())
    (t.root / "build.py").write_text("import sys\nfrom openpyxl import load_workbook\nwb = load_workbook(sys.argv[1])\nwb.save(sys.argv[2])\n")
    t.run(code, "print(load_workbook(OUT).sheetnames)", src=tmp_path / "share" / "ledger.xlsx")
    p = t.root / "more.xlsx"
    was = {n: x[0] for n, x in _sheets(p).items()}
    assert XO.whose(t.cp, p) == ([], [], openpyxl.load_workbook(p).sheetnames)
    t.end(p)                                                                            # the font of the turn gets its typeface all the same
    assert was == {n: x[0] for n, x in _sheets(p).items()}


NEW = "def book():\n    wb = Workbook()\n    wb.active.title = 'Plan'\n    for r in ROWS: wb.active.append(r)\n    return wb\nbook().save({0})\n"
PANDAS = "import pandas as pd\npd.DataFrame(ROWS[1:], columns=ROWS[0]).to_excel({0}, sheet_name='Plan', index=False)\n"
WRITER = "import pandas as pd\nwith pd.ExcelWriter({0}, engine='xlsxwriter') as w:\n    pd.DataFrame(ROWS[1:], columns=ROWS[0]).to_excel(w, sheet_name='Plan', index=False)\n"
XLSXWRITER = "import xlsxwriter\nb = xlsxwriter.Workbook({0})\ns = b.add_worksheet('Plan')\nfor i, r in enumerate(ROWS): s.write_row(i, 0, r)\nb.close()\n"
STYLE = "wb = load_workbook({0})\nwb.active['A1'].font = Font(bold=True)\nwb.save({0})\n"
IN_A_FUNCTION = "def style(path):\n    wb = load_workbook(path)\n    wb.active['A1'].font = Font(bold=True)\n    wb.save(path)\nstyle('more.xlsx')\n"


@pytest.mark.parametrize("at,style", [("'more.xlsx'", IN_A_FUNCTION), ("sys.argv[1]", STYLE), ("f'{name}.xlsx'", STYLE)], ids=["function", "argv", "f-string"])
@pytest.mark.parametrize("make", [NEW, PANDAS, WRITER, XLSXWRITER], ids=["openpyxl", "pandas", "ExcelWriter", "XlsxWriter"])
def test_a_workbook_the_turn_makes_and_opens_again_to_style_it_is_the_turns(tmp_path, monkeypatch, make, at, style):
    """It was taken for a file from nowhere when the code that opened it again didn't name it: two pages, upright. The file says when it was made."""
    c = Chat(tmp_path, monkeypatch)
    told = c.typed("more.xlsx", HEAD + make.replace("{0}", at) + style.replace("{0}", at), args="more.xlsx none")
    assert (told["_made"], told["_unknown"]) == (["Plan"], [])
    assert _pages(c.root / "more.xlsx") == {"Plan": "landscape"}


def test_a_workbook_the_turn_makes_in_another_font_is_the_turns(tmp_path):
    t = Turn(tmp_path)
    t.run("wb = Workbook()\nwb._fonts[0] = Font(name='Arial', size=10)\nwb.active.title = 'Plan'\nfor r in ROWS: wb.active.append(r)\nwb.save(OUT)")
    assert XO.whose(t.cp, t.root / "more.xlsx") == (["Plan"], [], [])


HERE = "wb = Workbook()\nwb.active.title = 'Plan'\nfor r in ROWS: wb.active.append(r)\nwb.save({0})\n"
READ = HERE.replace("{0}", "'more.xlsx'")
OUTSIDE = "'../draft/Report.xlsx'"
BRING = "shutil.copyfile(glob.glob('../draft/*')[0], 'more.xlsx')"
RESTYLE = "wb = load_workbook(SRC)\nwb.active['A1'].font = Font(bold=True)\nwb.save('more.xlsx')"


def _next_turn(t):
    time.sleep(3)                                                                       # a file keeps whole seconds, and a turn takes two before it for its own
    t.cp.begin_turn("the next one")


@pytest.mark.parametrize("step", [BRING, RESTYLE], ids=["brought in", "styled"])
@pytest.mark.parametrize("make", [NEW, PANDAS, WRITER, XLSXWRITER], ids=["openpyxl", "pandas", "ExcelWriter", "XlsxWriter"])
def test_a_workbook_written_outside_the_folder_in_an_earlier_turn_is_the_chats(tmp_path, make, step):
    """The second turn only brings it in. It was taken for the person's for its date, which lies before that turn."""
    t, src = Turn(tmp_path), tmp_path / "draft" / "Report.xlsx"
    src.parent.mkdir()
    t.run(make.replace("{0}", OUTSIDE))
    t.cp.end_turn()
    _next_turn(t)
    t.run(step, src=src)
    p, chat = t.root / "more.xlsx", _steps(f"load_workbook('{src}')")
    assert XO.whose(t.cp, p, **chat) == (["Plan"], [], [])
    t.end(p, **chat)
    assert _pages(p) == {"Plan": "landscape"}


@pytest.mark.parametrize("closed", [True, False], ids=["stopped", "app killed"])
def test_a_workbook_of_a_turn_that_was_cut_off_is_the_chats(tmp_path, closed):
    """The end of that turn never wrote down whose its sheets are."""
    t = Turn(tmp_path)
    t.run(READ)
    if closed:
        t.cp.end_turn()
    _next_turn(t)
    t.run("wb = load_workbook(OUT)\nwb.create_sheet('Costs').append(['Wages', 'Paid every month without fail', *range(40, 52)])\nwb.save('v2.xlsx')")
    p = t.root / "v2.xlsx"
    assert XO.whose(t.cp, p) == (["Plan", "Costs"], [], [])
    t.end(p)
    assert _pages(p) == {"Plan": "landscape", "Costs": "landscape"}


def _by_ines(p: Path):
    """As if Excel had made it: her name in it, and her page."""
    wb = openpyxl.load_workbook(p)
    wb.properties.creator = wb.properties.lastModifiedBy = "Ines Brandt"
    wb.save(p)


@pytest.mark.parametrize("step", [BRING, RESTYLE], ids=["brought in", "opened"])
@pytest.mark.parametrize("make,by,when", [(NEW, None, "between"), (XLSXWRITER, None, "between"), (NEW, _by_ines, "between"), (NEW, _by_ines, "turn 1")],
                         ids=["openpyxl", "XlsxWriter", "Excel", "Excel, while turn 1 ran"])
def test_a_file_the_person_made_while_the_chat_was_open_is_theirs(tmp_path, make, by, when, step):
    t, src = Turn(tmp_path), tmp_path / "draft" / "Report.xlsx"
    src.parent.mkdir()
    if when == "between":
        t.cp.end_turn()
        time.sleep(1.1)
    (tmp_path / "hers.py").write_text(HEAD + make.replace("{0}", "sys.argv[1]"))
    subprocess.run([sys.executable, str(tmp_path / "hers.py"), str(src), ""], check=True, timeout=60)
    if by:
        by(src)
    if when != "between":
        t.cp.end_turn()
    _next_turn(t)
    t.run(step, src=src)
    for chat in ({}, _steps(f"load_workbook('{src}')")):
        assert XO.whose(t.cp, t.root / "more.xlsx", **chat)[0] == []
        t.end(t.root / "more.xlsx", **chat)
    assert _pages(t.root / "more.xlsx") == {"Plan": None}


def test_a_draft_of_the_chat_that_the_person_changed_outside_the_folder_is_theirs(tmp_path):
    t, src = Turn(tmp_path), tmp_path / "draft" / "Report.xlsx"
    src.parent.mkdir()
    t.run(NEW.replace("{0}", OUTSIDE))
    t.cp.end_turn()
    time.sleep(1.1)
    wb = openpyxl.load_workbook(src)
    wb["Plan"].page_setup.orientation = "portrait"
    wb.save(src)
    _next_turn(t)
    t.run(RESTYLE, src=src)
    t.end(t.root / "more.xlsx", **_steps(f"load_workbook('{src}')"))
    assert _pages(t.root / "more.xlsx") == {"Plan": "portrait"}


@pytest.mark.parametrize("zone", ["Asia/Tokyo", "America/New_York"])
def test_a_date_in_the_local_time_of_the_computer_counts_too(tmp_path, monkeypatch, zone):
    """wb.properties.created = datetime.now() is hours ahead of the turn there, or behind it."""
    monkeypatch.setenv("TZ", zone)
    time.tzset()
    try:
        t = Turn(tmp_path)
        t.run(HERE.replace("wb.save({0})", "import datetime\nwb.properties.created = datetime.datetime.now()\nwb.save(OUT)"))
        p = t.root / "more.xlsx"
        assert XO.whose(t.cp, p) == (["Plan"], [], [])
        t.end(p)
        assert _pages(p) == {"Plan": "landscape"}
        wb = _own(("Plan",))
        wb.properties.created -= __import__("datetime").timedelta(hours=3)                # a file of the person from this morning
        assert XO.whose(t.cp, t.save("hers.xlsx", wb)) == ([], [], ["Plan"])
        wb.properties.created = __import__("datetime").datetime(1, 1, 1)                  # no day at all, as some programs write it
        assert XO.whose(t.cp, t.save("none.xlsx", wb)) == ([], [], ["Plan"])
    finally:
        monkeypatch.undo()
        time.tzset()


@pytest.mark.parametrize("steps", [
    (READ + "def check(path):\n    w = load_workbook(path, data_only=True)\n    print(w.sheetnames)\ncheck('more.xlsx')",),
    (READ + "def check(p):\n    wb = load_workbook(p)\n    print(wb['Plan']['A1'].value)\ncheck(OUT)",),
    (READ, "w = load_workbook(sys.argv[1])\nprint(w.sheetnames)"),
    ("out = Path('.') / f'{name}.xlsx'\n" + HERE.replace("{0}", "out") + "print(load_workbook(out).sheetnames)",),
    ("buf = BytesIO()\n" + HERE.replace("{0}", "buf") + "wb = load_workbook(buf)\nwb.save('more.xlsx')",),
    (HERE.replace("{0}", "'draft.xlsx'") + "wb = load_workbook('draft.xlsx')\nwb.save('more.xlsx')",),
    (READ + "def polish(path):\n    w = load_workbook(path)\n    w.active['A1'].value = 1\n    w.save(path)\npolish(OUT)",),
    (READ, "wb = load_workbook(sys.argv[1])\nwb['Plan']['A1'] = 2\nwb.save(sys.argv[1])"),
    (READ + "src = load_workbook(SRC)\nfor row in src.active.iter_rows(values_only=True):\n    wb.active.append(row)\nwb.save('more.xlsx')",),
    (READ, "import subprocess\nsubprocess.run(['soffice', '--headless', f'-env:UserInstallation=file://{os.getcwd()}/../lo', '--convert-to', 'xlsx', '--outdir', 'calc', OUT], check=True)\nshutil.copyfile('calc/more.xlsx', OUT)"),
    (READ, "wb = load_workbook(SRC)\nwb.save('other.xlsx')"),
], ids=["function", "same name in a function", "script", "f-string", "memory", "draft", "changed in place", "changed later", "their rows", "LibreOffice", "another file"])
def test_a_workbook_that_a_step_reads_back_is_still_the_turns(tmp_path, steps):
    """The name of what is opened isn't in the call. The file was taken for one from nowhere, stood upright on two pages, and the look said so, too."""
    from meshpool_harness.office_runtime import unavailable_reason
    if "soffice" in steps[-1] and unavailable_reason():
        pytest.skip("no LibreOffice here")
    (tmp_path / "ledger.xlsx").write_bytes(plain())
    t = Turn(tmp_path)
    t.run(*steps, src=tmp_path / "ledger.xlsx")
    p = t.root / "more.xlsx"
    assert XO.whose(t.cp, p) == (["Plan"], [], [])
    t.end(p)
    assert _pages(p) == {"Plan": "landscape"}


def test_a_file_that_a_later_step_makes_anew_from_an_unknown_one_is_the_persons(tmp_path):
    (tmp_path / "ledger.xlsx").write_bytes(plain())
    t = Turn(tmp_path)
    t.run(READ, "wb = load_workbook(SRC)" + SAVED, src=tmp_path / "ledger.xlsx")
    assert XO.whose(t.cp, t.root / "more.xlsx") == ([], [], ["Plan", "Suppliers", "Summary"])


def test_a_day_ahead_of_the_turn_is_not_one_within_it(tmp_path):
    t = Turn(tmp_path)
    assert not any(t.end(t.save("new.xlsx", _add(_open(exported_now())))).values())


@pytest.mark.parametrize("look", ["def check(path):\n    w = load_workbook(path, data_only=True)\n    print(w.sheetnames)\ncheck('Takings.xlsx')",
                                  "name = 'Takings'\nout = Path('.') / f'{name}.xlsx'\nprint(load_workbook(out).sheetnames)"], ids=["function", "f-string"])
def test_a_whole_turn_that_reads_its_workbook_back(tmp_path, monkeypatch, look):
    """Typed as the model types it, in one step and in a second one."""
    c = Chat(tmp_path, monkeypatch)
    head = ("from pathlib import Path\nfrom openpyxl import Workbook, load_workbook\nfrom openpyxl.chart import BarChart, Reference\nfrom openpyxl.styles import Font\n")
    steps = [f"{head}wb = Workbook()\n{ADD}\nwb.save('Takings.xlsx')\n{look}", head + look]
    told = c.typed("Takings.xlsx", *steps)
    assert (told["_made"], told["_unknown"]) == (["Sheet", "Summary"], [])
    _tidied(c.root / "Takings.xlsx", "Summary")


_DRAFT = "wb = load_workbook(SRC)" + ADD
_AGAIN = "wb = load_workbook('{0}')\nwb.create_sheet('Costs').append(['Rent of the terrace and of the boat house', 400])\nwb.save('{0}')"


@pytest.mark.parametrize("book", [plain, libreoffice, chosen_page])
@pytest.mark.parametrize("steps", [[_DRAFT + "wb.save('{0}')"], [_DRAFT + "out = '{0}'\nwb.save(out)"], [_DRAFT + "wb.save('{0}')\nwb.save('Plan.xlsx')"], [_DRAFT + "wb.save('{0}')", _AGAIN],
                                   ["shutil.copyfile(SRC, '{0}')\nwith pd.ExcelWriter('{0}', engine='openpyxl', mode='a') as w:\n    pd.DataFrame({'Line': ['Coffee'], 'Takings': [1266]}).to_excel(w, sheet_name='Summary')"]],
                         ids=["saved", "by a name", "both in one go", "opened again", "pandas"])
def test_a_draft_saved_outside_the_folder_and_copied_in(tmp_path, monkeypatch, steps, book):
    """The draft keeps the day of the person's file. What the steps made in it is the turn's all the same, and nothing else is."""
    c = Chat(tmp_path, monkeypatch)
    src = c.sent("Plan.xlsx", book())
    draft = tmp_path / "work" / "Plan.xlsx"
    draft.parent.mkdir()
    head = f"SRC = {str(src)!r}\nimport shutil\nimport pandas as pd\nfrom openpyxl import load_workbook\nfrom openpyxl.chart import BarChart, Reference\nfrom openpyxl.styles import Font\n"
    steps = [head + x.replace("{0}", str(draft)) for x in steps]
    told = c.typed("Plan.xlsx", *steps, f"import shutil\nshutil.copyfile('{draft}', 'Plan.xlsx')")
    assert (told["_made"], told["_theirs"]) == (["Summary", "Costs"] if len(steps) > 1 else ["Summary"], ["Plan", "Suppliers"])
    _same_but(draft, c.root / "Plan.xlsx", {"Summary", "Costs", "the workbook"})
    assert not openpyxl.load_workbook(draft)["Summary"].page_setup.orientation and openpyxl.load_workbook(c.root / "Plan.xlsx")["Summary"].page_setup.orientation


@pytest.mark.parametrize("step", ["wb = load_workbook('{0}')\nwb.create_sheet('Summary')\nwb.save('{1}')", "wb = load_workbook('{1}')\nwb.create_sheet('Summary')\nwb.save('{1}')",
                                  "wb = load_workbook('{0}')\nprint(wb['Summary'])\nwb.save('{1}')"], ids=["another path", "the name was taken", "not made by a step"])
def test_a_sheet_of_theirs_outside_the_folder_is_no_draft(tmp_path, step):
    """Their workbook has a Summary too, and they saved it a moment ago."""
    hers, t = tmp_path / "hers" / "Plan.xlsx", Turn(tmp_path, Plan=plain())
    hers.parent.mkdir()
    wb = _add(_open(plain()))
    if "{0}" not in step:
        wb.create_sheet("Summary").append(["Coffee", 1])
    wb.save(hers)
    chat = [{"role": "user", "content": "Add a summary"}, {"role": "assistant", "tool_calls": [{"function": {"name": "bash", "arguments": json.dumps(
        {"command": step.replace("{0}", str(hers)).replace("{1}", str(tmp_path / "x" / "Plan.xlsx" if "{0}" in step else hers))})}}]}]
    p = t.save("Plan v2.xlsx", wb)
    assert "Summary" in XO.whose(t.cp, p, named=XO.named(chat), drafts=XO.drafts(chat))[1]


def test_a_draft_from_a_file_that_nobody_here_knows_stays_as_it_is(tmp_path):
    """Their workbook may have had a Summary, which the step would have made only where there was none."""
    t, draft = Turn(tmp_path), tmp_path / "work" / "Plan.xlsx"
    draft.parent.mkdir()
    chat = [{"role": "assistant", "tool_calls": [{"function": {"name": "bash", "arguments": json.dumps({"command": f"wb.create_sheet('Summary')\nwb.save('{draft}')"})}}]}]
    p = t.save("Plan.xlsx", _add(_open(plain())))
    shutil.copy(p, draft)
    assert XO.whose(t.cp, p, named=XO.named(chat), drafts=XO.drafts(chat))[0] == []


def test_a_workbook_that_got_another_name_since_is_still_known(tmp_path):
    t = Turn(tmp_path)
    t.run(READ, "wb = load_workbook(sys.argv[1])\nwb.save(sys.argv[1])")
    with t.cp.tool("exec_command", {"cmd": "mv"}):
        (t.root / "more.xlsx").rename(t.root / "Takings.xlsx")
    assert XO.whose(t.cp, t.root / "Takings.xlsx") == (["Plan"], [], [])


@pytest.mark.parametrize("where", ["sent", "folder", "named", "chat", ""])
@pytest.mark.parametrize("ending", ["ods", "xls"])
@pytest.mark.parametrize("colours", ["LibreOffice's", "its own"])
def test_an_old_kind_of_workbook_anywhere_in_the_chat_may_be_where_it_comes_from(tmp_path, where, ending, colours):
    (tmp_path / "linked").mkdir()
    t = Turn(tmp_path)
    old = {"chat": t.root}.get(where, tmp_path / "linked") / f"Plan.{ending}"
    if where:
        old.write_bytes(b"an old workbook")
    data = _parts(plain(), lambda n, x: re.sub(r"<dcterms:created.*?</dcterms:created>", "", x).replace("4F81BD", "18A303").replace('name="Office"', 'name="LibreOffice"')
                  if colours != "its own" else re.sub(r'<dcterms:created.*?</dcterms:created>|<scheme val="minor"/>', "", x))
    chat = {"sent": {"sent": [old]}, "folder": {"folders": [tmp_path / "linked"]}, "named": _steps(f"soffice --convert-to xlsx '{old}'")}.get(where, {})
    assert t.end(t.save("Plan.xlsx", _add(_open(data))), **chat) == dict.fromkeys(("Plan", "Suppliers", "Summary"), not where)


def test_the_time_for_the_comparison_holds_within_one_sheet_and_then_nothing_of_theirs_is_touched(tmp_path):
    from time import monotonic
    t = Turn(tmp_path)
    (tmp_path / "sent.xlsx").write_bytes(plain())
    rows = "".join(f'<row r="{r}">' + "".join(f'<c r="{c}{r}" s="0"/>' for c in "ABCDEFGHIJKLMNOPQRST") + "</row>" for r in range(10, 30_010))
    (tmp_path / "wide.xlsx").write_bytes(_parts(plain(), lambda n, x: x.replace("</sheetData>", rows + "</sheetData>")))
    chat = {"sent": [tmp_path / "wide.xlsx", tmp_path / "sent.xlsx"]}
    p = t.save("new.xlsx", _add(_open(plain())))
    at = monotonic()
    assert XO.made(t.cp, p, **chat).sheets == {"Summary"} and monotonic() - at < 5          # 1,200,000 empty cells
    XO._BOOKS.clear(), XO._MADE.clear()
    got = XO.made(t.cp, p, **chat, seconds=0)
    assert not got.sheets and XO.words_before(t.cp, p, [tmp_path / "sent.xlsx"], seconds=0) is None


def test_at_the_limit_a_workbook_made_from_nothing_is_still_the_turns(tmp_path, monkeypatch):
    """Nothing in it looks like a file of the person, so those needn't be read for it."""
    t = Turn(tmp_path, old=charted())
    p = t.save("Report.xlsx", _add(openpyxl.Workbook()))
    monkeypatch.setattr(XO, "_read", lambda *a: (_ for _ in ()).throw(XO.Late()))
    assert XO.made(t.cp, p).sheets == {"Sheet", "Summary"}


def test_the_likeliest_files_are_compared_first(tmp_path):
    t = Turn(tmp_path)
    (tmp_path / "linked").mkdir()
    for i, n in enumerate(("Rent 2024", "Zoo", "Report draft", "Staff")):
        (tmp_path / "linked" / f"{n}.xlsx").write_bytes(plain())
        __import__("os").utime(tmp_path / "linked" / f"{n}.xlsx", (1_700_000_000 + i, 1_700_000_000 + i))
    (tmp_path / "sent.xlsx").write_bytes(plain())
    p = t.save("Report.xlsx", _add(_open(plain())))
    got = XO._files(t.cp, t.cp._open_turn(), p, XO._start(t.cp._open_turn()), 1e12, [tmp_path / "sent.xlsx"], [], [tmp_path / "linked"])
    assert [f.name for f in got] == ["sent.xlsx", "Report draft.xlsx", "Staff.xlsx", "Zoo.xlsx", "Rent 2024.xlsx"]


def test_a_workbook_the_turn_made_is_tidied_as_a_whole_also_beside_a_file_of_the_person(tmp_path):
    (tmp_path / "sent.xlsx").write_bytes(plain())
    t = Turn(tmp_path, other=from_the_web())
    wb = _add(_add(openpyxl.Workbook(), "Takings", Font(bold=True)), "Plan")          # the name of a sheet of theirs says nothing by itself
    ws = wb["Sheet"]                                                                  # a summary that reads their lines
    for r in (["Supplier", "Orders in the year", "Share"], ["Roastery on the quay", 12, .4], ["Mill and oven", 9, .3], ["Dairy of the valley", 9, .3]):
        ws.append(r)
    got = t.end(t.save("Report.xlsx", wb), sent=[tmp_path / "sent.xlsx"])
    assert got == {"Sheet": True, "Takings": True, "Plan": True}


def test_a_font_that_one_of_their_sheets_uses_stays_and_one_of_the_turn_gets_the_typeface(tmp_path):
    """The fonts of a workbook are one list for all its sheets. In a file changed in place as well."""
    t = Turn(tmp_path, book=bare_fonts())
    wb = _add(_add(openpyxl.load_workbook(t.root / "book.xlsx")), "Same look", Font(bold=True))
    wb["Suppliers"]["A1"].font = Font(bold=True, italic=True, strike=True)               # written by the turn on a sheet of theirs
    p = t.save("book.xlsx", wb)
    t.end(p)
    wb = openpyxl.load_workbook(p)
    look = lambda s: (wb[s]["A1"].font.name, wb[s]["A1"].font.sz, bool(wb[s]["A1"].font.b))  # noqa: E731
    assert look("Plan") == look("Same look") == (None, None, True) and look("Summary") == look("Suppliers") == ("Calibri", 11, True)
    assert wb["Summary"].page_setup.orientation is None                                   # a file that was there is not tidied


@pytest.mark.parametrize("ending,in_place", [("xlsx", None), ("xlsx", False), ("xlsm", None)])
def test_an_edit_saved_under_another_name_leaves_their_sheets_byte_for_byte(tmp_path, monkeypatch, ending, in_place):
    from meshpool_harness.agent import office_mcp_server as O
    t = Turn(tmp_path)
    src = t.root / f"Plan.{ending}" if in_place is None else tmp_path / "home" / f"Plan.{ending}"
    src.write_bytes(charted())
    t.cp.end_turn()
    t.cp.begin_turn("add a line")
    monkeypatch.setattr(O._CALL, "project", str(t.root), raising=False)
    with t.cp.tool("mcp__meshpool-office__edit_office_file", {}):
        said, bad = O.edit_office_file(str(src), [{"op": "set_cell", "sheet": "Suppliers", "cell": "C2", "value": "60 days"}], output=str(t.root / "Plan v2.xlsx"))
    assert not bad, said
    out = t.root / "Plan v2.xlsx"
    assert t.end(out, sent=[src]) == {"Plan": False, "Suppliers": False}
    a, b = _sheets(src), _sheets(out)
    assert a["Plan"][1:] == b["Plan"][1:] and (ending == "xlsm" or a["Plan"] == b["Plan"])


def test_the_look_shows_their_sheets_as_they_stay(tmp_path):
    from meshpool_harness import view as V
    p = tmp_path / "Plan.xlsx"
    p.write_bytes(_bytes(_add(_open(plain()))))
    assert V._as_finished(p, tmp_path) == p
    (tmp_path / "a").mkdir()
    shown = V._as_finished(p, tmp_path / "a", ["Summary"])
    was, now = _sheets(p), _sheets(shown)
    assert [s for s in was if was[s] != now[s]] == ["Summary"]


def test_an_outside_agents_turn_leaves_their_words_and_their_page(tmp_path, monkeypatch):
    """Codex, Pi, Hermes: a reference typed as text becomes a formula only where the turn typed it."""
    from meshpool_harness import xl_values as XV
    from meshpool_harness.ui import agent_api as A
    wb = _plan()
    for r in (["What", "Where"], ["Takings are in", "Plan!$C$2"], ["Costs", 5]):
        wb["Suppliers"].append(r)
    wb["Suppliers"]["E9"], wb["Suppliers"]["F9"] = "Look at", "Plan!$C$3"
    t = Turn(tmp_path)
    (tmp_path / "up").mkdir()
    (tmp_path / "up" / "Plan.xlsx").write_bytes(_bytes(wb))
    now = _add(_open(_bytes(wb)))
    now["Summary"]["C4"], now["Summary"]["B4"] = "Plan!$C$4", "Catering"
    p = t.save("Plan.xlsx", now)
    monkeypatch.setattr(XV, "_compute", lambda *a, **k: None)
    s = A.Session.__new__(A.Session)
    s.cp, s.emit = t.cp, lambda e: None
    monkeypatch.setattr(A.Session, "attachments_dir", lambda self: tmp_path / "up")
    was = _sheets(p)
    s._finish_values()
    got, back = _sheets(p), openpyxl.load_workbook(p)
    assert [x for x in was if was[x] != got[x]] == ["Summary"] and back["Summary"]["C4"].value == "=Plan!$C$4"
    assert back["Suppliers"]["F9"].value == "Plan!$C$3"


def test_the_kits_finish_touches_no_sheet_of_a_workbook_opened_from_a_file(tmp_path, capsys):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "defaults" / "skills" / "excel-model"))
    try:
        import sheet as K
    finally:
        sys.path.pop(0)
    wb = _add(_open(plain()))
    _bytes(wb)                                                                          # openpyxl writes the first save a little differently
    was = _bytes(wb)
    K.finish(wb)
    (tmp_path / "a.xlsx").write_bytes(was)
    wb.save(tmp_path / "b.xlsx")
    assert "finish(ws)" in capsys.readouterr().out
    a, b = _sheets(tmp_path / "a.xlsx"), _sheets(tmp_path / "b.xlsx")
    assert all(a[s] == b[s] for s in ("Plan", "Suppliers", "Summary"))
    K.finish(wb["Summary"])
    assert wb["Summary"].page_setup.orientation and not wb["Plan"].page_setup.orientation


def test_an_empty_sheet_that_somebody_set_up_keeps_its_page(tmp_path):
    from engines.forge import edits as E
    wb = _plan()
    wb.create_sheet("Notes").page_setup.orientation = "portrait"
    wb["Notes"].column_dimensions["A"].width = 44
    wb.create_sheet("Blank")
    wb.save(tmp_path / "b.xlsx")
    for s in ("Notes", "Blank"):
        E.write_cells(str(tmp_path / "b.xlsx"), s, [{"ref": "A1", "value": "Call the roastery"}])
    E.write_cells(str(tmp_path / "b.xlsx"), "New", [{"ref": "A1", "value": "Call the roastery"}])
    wb = openpyxl.load_workbook(tmp_path / "b.xlsx")
    assert (wb["Notes"].page_setup.orientation, wb["Notes"].column_dimensions["A"].width) == ("portrait", 44)
    assert wb["Blank"].page_setup.orientation is None and wb["New"].page_setup.orientation == "landscape"       # an empty sheet may be theirs, too


def test_a_line_written_on_a_sheet_of_theirs_moves_no_width(tmp_path):
    from engines.forge import edits as E
    from meshpool_harness import xl_edit as XE
    wb = _plan()
    for col, w in XE.widths_now(wb["Suppliers"]).items():                                   # as wide as their words need, by their own hand
        wb["Suppliers"].column_dimensions[col].width = w
    wb.save(tmp_path / "b.xlsx")
    line = [{"ref": "A5", "value": "The bakery behind the old customs house"}, {"ref": "D5", "value": "Ask for the early delivery"}]
    E.write_cells(str(tmp_path / "b.xlsx"), "Suppliers", line)
    E.write_cells(str(tmp_path / "b.xlsx"), "Ours", [{"ref": "A1", "value": "Supplier"}])
    E.write_cells(str(tmp_path / "b.xlsx"), "Ours", line, ["Ours"])
    had = {c: d.width for c, d in wb["Suppliers"].column_dimensions.items()}
    wb = openpyxl.load_workbook(tmp_path / "b.xlsx")
    assert {c: d.width for c, d in wb["Suppliers"].column_dimensions.items()} == had
    assert wb["Ours"].column_dimensions["A"].width > 30                                       # a sheet meshpool made grows with its words


# ------------------------------------------------------------------------------------------------ the look of a cell written on a sheet
def _look(c) -> tuple:
    return (c.font.name, c.font.sz, c.font.b, getattr(c.font.color, "rgb", None), c.fill.fill_type and c.fill.fgColor.rgb, c.border.top.style, c.alignment.horizontal, c.number_format)


def _prices(tmp_path, landscape=False) -> Path:
    """A price list in Georgia 9, purple on green."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Prices"
    for r in (["Item", "Price", "Share", "Since", "Pieces"], ["Coffee", 100, .1, OLD, 12], ["Cakes", 200, .2, OLD, 7]):
        ws.append(r)
    for row in ws.iter_rows():
        for c in row:
            c.font = Font(name="Georgia", size=9, color="7030A0", bold=c.row == 1)
            c.fill, c.border = PatternFill("solid", fgColor="E2EFDA" if c.row > 1 else "D9D9D9"), Border(top=Side("thin"))
            c.alignment = Alignment(horizontal="left" if c.column == 1 else "right")
            c.number_format = {2: "£#,##0", 3: "0%", 4: "d mmm yyyy"}.get(c.column, "General") if c.row > 1 else "General"
    if landscape:
        ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
    wb.save(tmp_path / "prices.xlsx")
    return tmp_path / "prices.xlsx"


def _write(p: Path, sheet="Prices", **cells):
    from engines.forge import edits as E
    was = openpyxl.load_workbook(p)[sheet]
    said = E.write_cells(str(p), sheet, [{"ref": r, "value": v} for r, v in cells.items()])
    return said, was, openpyxl.load_workbook(p)[sheet]


@pytest.mark.parametrize("landscape", [False, True])
def test_a_cell_written_on_a_sheet_of_theirs_keeps_its_look(tmp_path, landscape):
    """It turned Calibri, blue on light yellow, beside cells in Georgia 9. Landscape and one page wide is a page that people choose, too."""
    said, was, now = _write(_prices(tmp_path, landscape), B2=110, B3="=B2*2", A3="Cakes and pies", C2=.15)
    assert said["kept"] and all(_look(now[c]) == _look(was[c]) for c in ("A3", "B2", "B3", "C2", "B1")) and now["B2"].value == 110


def test_an_empty_cell_takes_the_look_of_its_neighbour(tmp_path):
    _, was, now = _write(_prices(tmp_path), A4="Pies", B4=300, C4=.3, D4="2026-05-04", E4=9)
    assert all(_look(now[f"{c}4"]) == _look(was[f"{c}3"]) for c in "ABCDE")


def test_an_empty_cell_with_no_neighbour_of_its_kind_stays_plain(tmp_path):
    _, _, now = _write(_prices(tmp_path), H20=5, A20="Checked by", J1="=SUM(B2:B3)")
    plain_look = _look(openpyxl.Workbook().active["A1"])
    assert all(_look(now[c])[1:] == plain_look[1:] and not now[c].fill.fill_type for c in ("H20", "A20", "J1"))


def test_a_line_under_the_heading_or_over_the_total_looks_like_neither(tmp_path):
    p = tmp_path / "b.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Prices"
    ws["A1"], ws["A4"], ws["B4"] = "Item", "Total", "=SUM(B2:B3)"
    for c in ("A1", "A4", "B4"):
        ws[c].font = Font(bold=True)
    wb.save(p)
    _, _, now = _write(p, A2="Coffee", A3="Cakes", B3="=2*4")
    assert not any(now[c].font.b for c in ("A2", "A3", "B3"))


def _years(heads=(2024, 2025, 2026), body=True) -> openpyxl.Workbook:
    """A table over three years: white on navy over black figures, growth in percent."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Prices"
    for r in (["EUR m", *heads], ["Revenue", 100, 110, 121], ["Growth", .08, .1, .1], ["Costs", -60, -65, -70], ["Profit", "=B2+B4", "=C2+C4", "=D2+D4"]):
        ws.append(r if body or r[0] == "EUR m" else r[:1])
    for c in ws[1]:
        c.font, c.fill = Font(name="Calibri", size=11, bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3864")
    for row in ws.iter_rows(min_row=2, min_col=2) if body else ():
        for c in row:
            c.number_format = "0.0%" if c.row == 3 else "#,##0"
    return wb


@pytest.mark.parametrize("heads,new", [((2024, 2025, 2026), 2027), (("FY24", "FY25", "FY26"), "FY27"), (tuple(OLD.replace(year=y) for y in (2024, 2025, 2026)), "2027-03-02"),
                                       ((2024, "=B1+1", "=C1+1"), "=D1+1")], ids=["years", "words", "dates", "formulas"])
@pytest.mark.parametrize("down", [1, -1], ids=["top down", "bottom up"])
def test_a_year_added_to_a_table_looks_like_the_year_before_it(tmp_path, heads, new, down):
    """Under 2024, 2025 and 2026 typed as numbers every new figure was bold and white on navy, and a growth of 0.1 under revenue showed as 0."""
    _years(heads).save(tmp_path / "b.xlsx")
    cells = [("E1", new), ("E2", 133), ("E3", .1), ("E4", -75), ("E5", "=E2+E4")][::down]
    said, _, now = _write(tmp_path / "b.xlsx", **dict(cells))
    assert [_look(now[f"E{r}"])[:7] for r in range(1, 6)] == [_look(now[f"D{r}"])[:7] for r in range(1, 6)] and "notes" not in said
    assert [now[f"E{r}"].number_format for r in (2, 3, 4, 5)] == ["#,##0", "0.0%", "#,##0", "#,##0"]


def test_an_empty_table_under_years_is_filled_in_the_look_of_its_body(tmp_path):
    _years(body=False).save(tmp_path / "b.xlsx")
    _, _, now = _write(tmp_path / "b.xlsx", **{f"{c}{r}": v for r, v in ((2, 2000), (3, .1), (4, -60)) for c in "BCD"})
    assert not any(now[f"{c}{r}"].font.b or now[f"{c}{r}"].fill.fill_type for r in (2, 3, 4) for c in "BCD")


@pytest.mark.parametrize("fmt,value,as_is,shows", [
    ("#,##0", .1, "General", None), ("#,##0", 2000, "#,##0", None), ("#,##0", 1234.567, "#,##0", "1,235 for 1234.567"), ("#,##0;[Red]#,##0", -75, "General", None),
    ("#,##0;(#,##0)", -75, "#,##0;(#,##0)", None), ("#,##0,", 1500, "General", None), ("#,##0,", 1500000, "#,##0,", None), ("0%", .125, "0.0%", None),
    ("0%", 12, "General", None), ("0.0\"x\"", 7.5, "0.0\"x\"", None), ("d mmm yyyy", 45, "General", None), (";;;", 5, "General", None)])
def test_a_format_is_taken_only_where_it_shows_the_figure(tmp_path, fmt, value, as_is, shows):
    wb = openpyxl.Workbook()
    wb.active.title = "Prices"
    for r in (["Item", "Each"], ["Coffee", 3], ["Cakes", 4]):
        wb.active.append(r)
    wb.active["B2"].number_format = wb.active["B3"].number_format = wb.active["B9"].number_format = fmt
    wb.save(tmp_path / "b.xlsx")
    said, _, now = _write(tmp_path / "b.xlsx", B4=value)
    assert now["B4"].number_format == as_is and (shows in said["notes"][0] if shows else "notes" not in said)
    said, _, now = _write(tmp_path / "b.xlsx", B9=value)                                  # the person's own cell keeps its format, and the answer says what it shows
    assert now["B9"].number_format == fmt and ("B9 shows" in str(said.get("notes"))) == (as_is != fmt or bool(shows))


def test_a_typed_figure_takes_no_format_that_shows_it_wrongly(tmp_path):
    said, _, now = _write(_prices(tmp_path), C4=12, D4=45, F2=40, F3=2.5)
    assert [now[c].number_format for c in ("C4", "D4", "F2", "F3")] == ["General"] * 4          # not 1200%, not 14 Feb 1900
    assert all(now[c].font.name == "Georgia" for c in ("C4", "F2"))
    got = _write(_prices(tmp_path), C4="12")[2]["C4"]
    assert (got.value, got.number_format) == (12, "General")
    got = _write(_prices(tmp_path), C4="12%")[2]["C4"]
    assert (got.value, got.number_format) == (.12, "0%")
    said, _, now = _write(_prices(tmp_path), C2=12)
    assert now["C2"].number_format == "0%" and "C2 shows 1,200% for 12" in said["notes"][0]     # the person's own cell: kept, and said


def test_a_sheet_meshpool_made_keeps_its_colours_and_the_answer_says_which_it_was(tmp_path, monkeypatch):
    from engines.forge import edits as E
    from meshpool_harness.agent import office_mcp_server as O
    p = _prices(tmp_path)
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    O.write_cells(str(p), "Ours", [{"ref": "A1", "value": "Rent"}, {"ref": "B1", "value": 5}])
    said, _ = O.write_cells(str(p), "Ours", [{"ref": "B2", "value": 6}, {"ref": "B3", "value": "=B1+B2"}])
    now = openpyxl.load_workbook(p)["Ours"]
    assert "blue" in said and now["B2"].fill.fgColor.rgb.endswith("FFF7D6") and now["B2"].font.color.rgb.endswith("0000FF")
    for sheet, words in (("Prices", "in the look the sheet has"), ("Ours", "1 input (blue on yellow)")):
        out, failed = O.write_cells(str(p), sheet, [{"ref": "B3", "value": 7}])
        assert not failed and words in out and ("blue" in out) == (sheet == "Ours"), out


def test_whose_a_sheet_is_comes_from_the_chat_not_from_its_look(tmp_path, monkeypatch):
    """A sheet of the person in Calibri, blue and landscape was taken for meshpool's and coloured; a plain one of the turn lost its colours."""
    from meshpool_harness.agent import mcp_stdio as M, office_mcp_server as O
    c = Chat(tmp_path, monkeypatch)
    wb = openpyxl.load_workbook(_prices(tmp_path, landscape=True))
    for row in wb["Prices"].iter_rows():
        for x in row:
            x.font, x.fill = Font(name="Calibri", color="0000FF"), PatternFill()
    wb.save(c.root / "b.xlsx")
    monkeypatch.setattr(O._CALL, "project", str(c.root), raising=False)
    c.cp.begin_turn("x")
    with c.cp.tool("bash", {"command": "python step.py"}):
        wb = openpyxl.load_workbook(c.root / "b.xlsx")
        for r in (["Line", "Takings"], ["Coffee", 5], ["Cakes", 6]):
            (wb["Ours"] if "Ours" in wb.sheetnames else wb.create_sheet("Ours")).append(r)
        wb.save(c.root / "b.xlsx")
    for sheet, kept in (("Prices", True), ("Ours", False)):
        priv = c.agent._whose_sheets("mcp__meshpool-office__write_cells", "b.xlsx")
        assert priv == {"_ours": ["Ours"]}
        monkeypatch.setattr(M._CALL, "private", priv, raising=False)
        with c.cp.tool("mcp__meshpool-office__write_cells", {"path": "b.xlsx"}):
            out, failed = O.write_cells(str(c.root / "b.xlsx"), sheet, [{"ref": "B4", "value": 7}])
        assert not failed and ("in the look the sheet has" in out) is kept
    now = openpyxl.load_workbook(c.root / "b.xlsx")
    assert now["Ours"]["B4"].fill.fgColor.rgb.endswith("FFF7D6") and not now["Prices"]["B4"].fill.fill_type
    assert c.agent._whose_sheets("x__view_output", "b.xlsx") == {"_made": [], "_theirs": ["Prices"], "_unknown": []}


@pytest.mark.parametrize("theirs,unknown", [(["Plan", "Suppliers"], []), ([], ["Plan"]), (["Plan"], ["Notes"]), ([], [])])
def test_the_look_names_the_sheets_whose_page_stays(tmp_path, monkeypatch, theirs, unknown):
    from meshpool_harness import view as V
    from meshpool_harness.agent import browser_mcp_server as S, mcp_stdio as M
    monkeypatch.setattr(S.B, "run", lambda fn, timeout=0: fn())
    monkeypatch.setattr(V, "render", lambda *a, **k: {"shots": [], "notes": ["3 pages in all."], "file": str(tmp_path / "a.xlsx")})
    monkeypatch.setattr(S, "_outputs_dir", lambda *a: tmp_path)
    monkeypatch.setattr(M._CALL, "private", {"_made": ["Summary"], "_theirs": theirs, "_unknown": unknown}, raising=False)
    said = str(S.view_output(str(tmp_path / "a.xlsx")))
    assert (f"From a file that was there before this turn: {', '.join(theirs)}." in said) == bool(theirs)
    assert (f"It isn't known who made: {', '.join(unknown)}." in said) == bool(unknown)
    assert ("Their page setup stays" in said) == bool(theirs or unknown) == ("unless the person asked" in said)


def test_the_sheets_named_are_those_the_turn_did_not_make(tmp_path):
    t = Turn(tmp_path)
    (tmp_path / "sent.xlsx").write_bytes(plain())
    p = t.save("Plan.xlsx", _add(_open(plain())))
    assert XO.whose(t.cp, p, sent=[tmp_path / "sent.xlsx"]) == (["Summary"], ["Plan", "Suppliers"], [])
    assert XO.whose(t.cp, p) == ([], [], ["Plan", "Suppliers", "Summary"])
