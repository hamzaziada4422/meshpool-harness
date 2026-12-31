"""PR 6, breaker, round 6: what the turn only moved, renamed, turned or copied is still the person's own file. Its figures count, or
it is named as one that could not be read, and it is no work of the turn that was left unchecked. And a file nobody looked at does not
hide what meshpool's own check found in it. Scripted model, stand-in drawing, no OCR. Invented companies."""
import shutil
import time

import pytest

from meshpool_harness import ocr
from meshpool_harness.agent import look as L
from tests.test_found_a1 import accused, check, memo, photo
from tests.test_found_a5 import Drawn, word
from tests.test_found_break5 import away, pdf, turn  # noqa: F401
from tests.test_look_review import _env, agent, journal, proj  # noqa: F401

SLIP = ["Start of year £2,318.40", "Hall hire £1,275.50"]
TSV = "item\tamount\nStart of year\t2,318.40\nHall hire\t1,275.50\n"
MAIL = "From: hall@orchard.example\nTo: club@harbour.example\nSubject: Accounts\n\nStart of year £2,318.40, hall hire £1,275.50\n"


@pytest.fixture()
def club(tmp_path, monkeypatch):
    """A club's folder with a note that has none of the figures, on a computer that cannot read pictures."""
    monkeypatch.setattr(ocr, "available", lambda: False)
    d = tmp_path / "club"
    d.mkdir()
    (d / "notes.txt").write_text("Club notes. Budget £9,999.00 for next year.\n", encoding="utf-8")
    return d


def _renamed(d):
    photo(d / "IMG_0412.jpg", SLIP)
    return (d / "IMG_0412.jpg").rename(d / "2026-01 bank slip.jpg")


def _sorted(d):
    (d / "Hall").mkdir()
    photo(d / "IMG_0412.jpg", SLIP)
    return (d / "IMG_0412.jpg").rename(d / "Hall" / "IMG_0412.jpg")


def _backed_up(d):
    (d / "backup").mkdir()
    return shutil.copy(photo(d / "IMG_0412.jpg", SLIP), d / "backup" / "IMG_0412.jpg")


def _turned(d):
    from PIL import Image
    p = photo(d / "IMG_0412.jpg", SLIP)
    Image.open(p).rotate(90, expand=True).save(p)
    return p


@pytest.mark.parametrize("what", [_renamed, _sorted, _backed_up, _turned])
def test_the_figures_of_a_photo_the_turn_put_in_order_are_not_called_missing(club, what):
    touched = what(club)
    line = check(club, [touched, memo(club / "Club accounts.docx", SLIP)])
    assert not accused(line), line


def test_an_invented_figure_beside_the_turns_own_chart_is_still_named(club):
    """The other side of it: a picture the turn drew itself excuses nothing."""
    chart = photo(club / "chart.png", ["Costs by month"])
    assert accused(check(club, [chart, memo(club / "Club accounts.docx", SLIP)]))


@pytest.mark.parametrize("name,text", [("bank.tsv", TSV), ("bank.eml", MAIL)], ids=["table", "mail"])
@pytest.mark.parametrize("keep", [False, True], ids=["moved", "backed up"])
def test_a_table_or_a_mail_the_turn_moved_is_still_a_source(club, name, text, keep):
    (club / "in").mkdir()
    (club / "in" / name).write_text(text, encoding="utf-8")
    if keep:
        (club / name).write_text(text, encoding="utf-8")
    line = check(club, [club / "in" / name, memo(club / "Club accounts.docx", SLIP)])
    assert not line, line


def test_invoices_put_in_a_folder_are_not_work_left_unchecked(proj, away, tmp_path, monkeypatch):  # noqa: F811
    for i in range(12):
        pdf(proj / f"invoice {i}.pdf", [f"Invoice {i}", "Total 120.00"])
    _, back, line = turn(proj, tmp_path, monkeypatch, "Sort these invoices into a folder called 2026", "mkdir 2026 && mv invoice*.pdf 2026/")
    assert not back
    assert "not looked at" not in line, line


def test_the_copy_kept_of_the_old_memo_is_not_work_left_unchecked(proj, away, tmp_path, monkeypatch):  # noqa: F811
    word(proj / "Memo.docx")
    drawn, _, line = turn(proj, tmp_path, monkeypatch, "Change the memo, keep a copy of the old one",
                          "cp Memo.docx 'Memo old.docx'", f"sleep 1.1; cp '{away}/_memo.docx' Memo.docx")
    assert set(drawn) == {"Memo.docx"}
    assert "not looked at" not in line, line


def test_a_file_nobody_looked_at_keeps_the_fault_the_check_found_in_it(proj, tmp_path):  # noqa: F811
    """A coding chat's receipt. The agent looked at its report; the workbook beside it divides by zero."""
    import openpyxl
    a, _ = agent(proj, profile="code")
    journal(a, proj)
    wb = openpyxl.Workbook()
    for row in (["Line", "EGP"], ["Rent", "=1/0"], ["Total", "=B2"]):
        wb.active.append(row)
    wb.save(proj / "Rent model 2026.xlsx")
    word(proj / "Rent report 2026.docx")
    a.ws.turn_files = {str(proj / n) for n in ("Rent model 2026.xlsx", "Rent report 2026.docx")}
    a.ws.turn_new = set(a.ws.turn_files)
    a.trace = [{"tool": "bash", "ok": True}, {"tool": "mcp__meshpool_browser__view_output", "ok": True, "path": "Rent report 2026.docx"}]
    L.gate(a, {"t0": time.time() - 300, "cmd0": 0, "trace0": 0, "req": "Build the rent model and a report"}, "Both are ready.",
           render_doc_fn=Drawn(tmp_path))
    rec = a.receipt()
    assert "found problems: Rent model 2026.xlsx" in rec, rec
