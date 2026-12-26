"""The figure book in the app: the office tools take references, a changed workbook reaches every file that used it in the same turn, a file made
without references is marked, and the person reads one line. Invented company; scripted model; no network."""
import copy
import json
import re
import sys
from pathlib import Path

import openpyxl
import pytest
from docx import Document
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.sheets import book as B  # noqa: E402
from meshpool_harness.agent import office_mcp_server as OS  # noqa: E402

CHAT = "20261225-120000-harrow"


def model(path, rate=.08):
    """Harrow Quay, a logistics park: a loan, two cases, everything worked out from the inputs."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Inputs"
    for r in (["Harrow Quay loan, $m"], ["Item", "Value", "Unit", "Source"], ["Loan amount", 150, "$m", "Term sheet"], ["Interest rate", rate, "%", "Term sheet"],
              ["Yearly repayment", 6, "$m", "Term sheet"], ["Cash flow for debt service", 23.6, "$m", "Assumed"], ["Fall in rents", .3, "%", "Assumed"]):
        ws.append(r)
    for c in ("B4", "B7"):
        ws[c].number_format = "0.0%"
    ws = wb.create_sheet("Scenarios")
    for r in (["Harrow Quay, 2029, $m"], ["Measure", "Base", "Rents fall 30%"], ["Cash flow", "=Inputs!B6", "=Inputs!B6*(1-Inputs!B7)"],
              ["Interest", "=Inputs!B3*Inputs!B4", "=Inputs!B3*Inputs!B4"], ["Debt service", "=B4+Inputs!B5", "=C4+Inputs!B5"], ["DSCR", "=B3/B5", "=C3/C5"]):
        ws.append(r)
    for row in ws["B3:C5"]:
        for c in row:
            c.number_format = "0.0"
    for c in ("B6", "C6"):
        ws[c].number_format = '0.00"x"'
    wb.save(path)
    return path


@pytest.fixture()
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    proj = tmp_path / "proj"
    proj.mkdir()
    tools = OS.tools()

    def call(name, _asked="Write the memo", **args):
        return tools[name].fn(**args, _project=str(proj), _chat=CHAT, _asked=_asked)
    call.proj = proj
    return call


def text(p):
    return "\n".join(x.text for x in Document(str(p)).paragraphs)


NINE = [{"op": "set_cell", "sheet": "Inputs", "cell": "B4", "value": .09}]
MEMO = ("# Lend, with a rent reserve\n\nInterest is {{Interest rate}} on a loan of ${{Inputs!B3}}m. Cash flow covers debt service {{DSCR | Base}} in the base case and "
        "{{DSCR | Rents fall 30%}} if rents fall 30%.\n\nThe park has 12 units and opened in 2019.")


def test_a_memo_takes_its_figures_by_name_and_follows_the_workbook(desk):
    model(desk.proj / "Model.xlsx")
    said = desk("make_document", markdown=MEMO, filename="Memo.docx")
    memo = desk.proj / "Memo.docx"
    assert memo.is_file(), said
    assert "Interest is 8.0% on a loan of $150m. Cash flow covers debt service 1.31x in the base case and 0.92x if rents fall 30%." in text(memo)
    before = [p.text for p in Document(str(memo)).paragraphs]
    out = desk("edit_office_file", path="Model.xlsx", operations=NINE, _asked="Use 9% interest")
    after = [p.text for p in Document(str(memo)).paragraphs]
    assert "Interest is 9.0% on a loan of $150m. Cash flow covers debt service 1.21x in the base case and 0.85x if rents fall 30%." in after
    assert [a for a, b in zip(after, before) if a == b] == [b for b in before if "Interest is" not in b], "nothing else moved"
    assert "Model.xlsx changed: Interest rate" in out and "8.0% to 9.0%" in out and "Updated to match: Memo.docx" in out
    assert out.count("changed:") == 1 and "do not repeat it" in out


def test_an_unknown_name_goes_back_with_the_near_ones_and_nothing_is_made(desk):
    from meshpool_harness.agent.mcp_stdio import ToolFailed
    model(desk.proj / "Model.xlsx")
    with pytest.raises(ToolFailed) as e:
        desk("make_document", markdown="# A\n\nCover is {{DSCR | Rents fall 50%}} and debt is {{Inputs!B99}}.", filename="Memo.docx")
    assert "DSCR" in str(e.value) and "Rents fall 30%" in str(e.value) and "Nothing was made" in str(e.value)
    assert not (desk.proj / "Memo.docx").exists()


def test_a_template_with_its_own_fields_is_left_alone(desk):
    model(desk.proj / "Model.xlsx")
    desk("make_document", markdown="# Letter\n\nDear {{Client contact person}}, thank you.", filename="Letter.docx")
    assert "{{Client contact person}}" in text(desk.proj / "Letter.docx")
    out = desk("edit_office_file", path="Letter.docx", operations=[{"op": "replace_text", "find": "{{Client contact person}}", "replace": "Ms Okafor"}])
    assert "Ms Okafor" in text(desk.proj / "Letter.docx"), out


def test_an_edit_takes_references_and_keeps_the_ones_the_memo_had(desk):
    model(desk.proj / "Model.xlsx")
    desk("make_document", markdown=MEMO, filename="Memo.docx")
    desk("edit_office_file", path="Memo.docx", operations=[{"op": "replace_text", "find": "The park has 12 units", "replace": "Yearly interest is ${{Scenarios!B4}}m. The park has 12 units"}])
    memo = desk.proj / "Memo.docx"
    assert "Yearly interest is $12.0m." in text(memo)
    desk("edit_office_file", path="Model.xlsx", operations=NINE)
    assert "Yearly interest is $13.5m." in text(memo) and "Interest is 9.0%" in text(memo) and "1.21x" in text(memo)
    assert B.stale(CHAT) == []


def test_a_memo_made_without_references_is_marked_and_not_written_into(desk):
    model(desk.proj / "Model.xlsx")
    desk("make_document", markdown=MEMO, filename="Memo.docx")
    desk("make_document", markdown="# Note\n\nInterest is 8.0% and base case DSCR is 1.31x.", filename="Note.docx", _asked="A note too")
    was = (desk.proj / "Note.docx").read_bytes()
    out = desk("edit_office_file", path="Model.xlsx", operations=NINE)
    assert (desk.proj / "Note.docx").read_bytes() == was
    assert [p.name for p in B.stale(CHAT)] == ["Note.docx"] and "Out of date" in out
    from meshpool_harness.ui import files_api as FA
    from urllib.parse import urlparse
    code, got = FA.handle("GET", urlparse(f"/api/fs/figures?chat={CHAT}"))
    assert code == 200 and [f["name"] for f in got["stale"]] == ["Note.docx"]
    assert {(r["text"], r["now"]) for r in got["stale"][0]["figures"]} == {("8.0%", "9.0%"), ("1.31x", "1.21x")}
    for bad in ("../../etc", "a/b", ""):
        assert FA.handle("GET", urlparse(f"/api/fs/figures?chat={bad}"))[1] == {"stale": []}


def test_a_pdf_is_laid_out_again_from_its_references(desk):
    from pypdf import PdfReader
    model(desk.proj / "Model.xlsx")
    desk("make_pdf", markdown=MEMO, filename="Memo.pdf")
    desk("edit_office_file", path="Model.xlsx", operations=NINE)
    t = " ".join(PdfReader(str(desk.proj / "Memo.pdf")).pages[0].extract_text().split())
    assert "Interest is 9.0%" in t and "1.21x" in t and "1.31x" not in t and B.stale(CHAT) == []


def test_a_difference_told_beside_its_two_figures_follows_too(desk):
    model(desk.proj / "Model.xlsx")
    desk("make_document", markdown="# Cover\n\nDSCR falls from {{DSCR | Base}} to {{DSCR | Rents fall 30%}}, 0.39x lower, if rents fall 30%. The gap is \u22120.39x.", filename="Memo.docx")
    desk("edit_office_file", path="Model.xlsx", operations=NINE)
    assert "DSCR falls from 1.21x to 0.85x, 0.36x lower, if rents fall 30%. The gap is \u22120.36x." in text(desk.proj / "Memo.docx")
    assert B.stale(CHAT) == []


def test_a_minus_sign_is_written_once_and_a_loss_that_becomes_a_gain_goes_back_to_the_writer(desk):
    from openpyxl import Workbook, load_workbook
    p = desk.proj / "Cash.xlsx"
    wb = Workbook()
    for r in (("$m", "Base"), ("Free cash flow", -12), ("Working capital", -4)):
        wb.active.append(r)
    wb.save(p)
    desk("make_document", markdown="# Cash\n\nFree cash flow is ${{Free cash flow}}m.\n\nWorking capital takes ${{Working capital}}m.", filename="Memo.docx")
    was = text(desk.proj / "Memo.docx")
    wb = load_workbook(p)
    wb.active["B2"], wb.active["B3"] = -13, 5
    wb.save(p)
    got = B.sync(CHAT, desk.proj)
    now = text(desk.proj / "Memo.docx")
    assert "--" not in was + now and "13" in now and "takes -$4" in now, (was, now)
    assert [m["text"] for x in B.marks(CHAT) for m in x["figures"]] and "Out of date: Memo.docx" in got["line"]
