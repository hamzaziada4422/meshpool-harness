"""PR 6, breaker, round 6: what the turn only moved, renamed, turned or copied is still the person's own file. Its figures count, or
it is named as one that could not be read, and it is no work of the turn that was left unchecked. And a look does not hide what
meshpool's own check found. Scripted model, stand-in drawing, no OCR. Invented companies."""
import os
import shutil
import time
from pathlib import Path

import pytest

from meshpool_harness import ocr
from meshpool_harness.agent import honesty as H, look as L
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


def _turned(d):
    from PIL import Image
    Image.open(d / "IMG_0412.jpg").rotate(90, expand=True).save(d / "IMG_0412.jpg")
    return d / "IMG_0412.jpg"


def put(d, frm, to, keep=False):
    (d / to).parent.mkdir(exist_ok=True)
    return Path(shutil.copy(d / frm, d / to)) if keep else (d / frm).rename(d / to)


def in_a_turn(d, tmp_path, do, scan=False):
    """What the reply says after a turn whose command did this and whose memo has the figures of SLIP. The chat's own Undo record tells
    what was there before, as in the app: the names of the changed files alone cannot."""
    from meshpool_harness.checkpoints import Checkpoints
    cp = Checkpoints(str(d), tmp_path / "cp", mode="scan" if scan else "journal", shared=tmp_path / "shared")
    cp.begin_turn("the accounts")
    with cp.tool("bash", {"command": "sort them"}):
        touched = do(d)
        doc = memo(d / "Club accounts.docx", SLIP)
    line = check(d, [touched, doc], there=cp.was_there)
    cp.end_turn()
    return line


MOVES = {"renamed": lambda d: put(d, "IMG_0412.jpg", "2026-01 bank slip.jpg"), "sorted": lambda d: put(d, "IMG_0412.jpg", "Hall/IMG_0412.jpg"),
         "backed up": lambda d: put(d, "IMG_0412.jpg", "backup/IMG_0412.jpg", True), "turned": _turned}


@pytest.mark.parametrize("scan", [False, True], ids=["journal", "scan"])
@pytest.mark.parametrize("what", MOVES)
def test_the_figures_of_a_photo_the_turn_put_in_order_are_not_called_missing(club, tmp_path, what, scan):
    photo(club / "IMG_0412.jpg", SLIP)
    line = in_a_turn(club, tmp_path, MOVES[what], scan)
    assert "could not compare" in line and not accused(line), line


@pytest.mark.parametrize("draw", [lambda d: photo(d / "chart.png", ["Costs by month"]), lambda d: put(photo(d / "c.png", ["Costs"]).parent, "c.png", "out/chart.png"),
                                  lambda d: photo(d / "IMG_0412.png", ["Costs by month"])], ids=["drawn", "drawn and moved", "a name like a photo"])
def test_an_invented_figure_beside_the_turns_own_chart_is_still_named(club, tmp_path, draw):
    """The other side of it: a picture the turn drew itself excuses nothing."""
    assert accused(in_a_turn(club, tmp_path, draw))


@pytest.mark.parametrize("name,text", [("bank.tsv", TSV), ("bank.eml", MAIL)], ids=["table", "mail"])
@pytest.mark.parametrize("to, keep", [("in/{}", False), ("in/{}", True), ("2026 {}", False), ("2026 {}", True)],
                         ids=["moved", "backed up", "renamed", "copied under another name"])
def test_a_table_or_a_mail_the_turn_moved_is_still_a_source(club, tmp_path, name, text, to, keep):
    (club / name).write_text(text, encoding="utf-8")
    line = in_a_turn(club, tmp_path, lambda d: put(d, name, to.format(name), keep))
    assert not line, line


@pytest.mark.parametrize("cmd, right", [("mv IMG_0412.jpg slip.jpg", True), ("mkdir backup && cp IMG_0412.jpg backup/", True),
                                        ("rm IMG_0412.jpg && cp '{away}/chart.jpg' chart.jpg", False)], ids=["renamed", "backed up", "a chart"])
def test_in_a_whole_turn_the_chats_own_record_is_asked(proj, away, tmp_path, monkeypatch, cmd, right):  # noqa: F811
    from tests.test_found_a1 import honest
    monkeypatch.setattr(ocr, "available", lambda: False)
    monkeypatch.setattr(H, "_chat", honest)
    (proj / "notes.txt").write_text("Club notes. Budget £9,999.00 for next year.\n", encoding="utf-8")
    photo(proj / "IMG_0412.jpg", SLIP)
    photo(away / "chart.jpg", ["Costs by month"])
    memo(away / "_accounts.docx", SLIP)
    said = []
    monkeypatch.setattr(H, "verify_turn", lambda *a, _was=H.verify_turn, **kw: said.append(_was(*a, **kw)) or said[-1])
    turn(proj, tmp_path, monkeypatch, "Put the slip in order and write the club's accounts", cmd.format(away=away),
         f"cp '{away}/_accounts.docx' 'Club accounts.docx'")
    line = said[-1]["line"]
    assert accused(line) is not right and ("could not compare" in line) is right, line


def test_a_mail_the_turn_wrote_itself_is_no_source(club, tmp_path):
    def write(d):
        (d / "out.eml").write_text(MAIL, encoding="utf-8")
        return d / "out.eml"
    assert accused(in_a_turn(club, tmp_path, write))


def test_last_years_file_of_the_same_name_in_another_folder_is_a_source(club):
    (club / "2025").mkdir()
    memo(club / "2025" / "Club accounts.docx", SLIP)
    assert not check(club, memo(club / "Club accounts.docx", SLIP))
    assert accused(check(club, memo(club / "Club accounts.docx", [*SLIP, "Raffle £777.35"]))), "what it does not have is still named"


def test_invoices_put_in_a_folder_are_not_work_left_unchecked(proj, away, tmp_path, monkeypatch):  # noqa: F811
    for i in range(12):
        pdf(proj / f"invoice {i}.pdf", [f"Invoice {i}", "Total 120.00"])
    _, back, line = turn(proj, tmp_path, monkeypatch, "Sort these invoices into a folder called 2026", "mkdir 2026 && mv invoice*.pdf 2026/")
    assert not back
    assert "not looked at" not in line, line


@pytest.mark.parametrize("cmd", ["mv 'lease signed.pdf' 'Lease 2026.pdf'", "mkdir Lease && mv 'lease signed.pdf' Lease/", "cp 'lease signed.pdf' keep.pdf && rm 'lease signed.pdf'"],
                         ids=["renamed", "into a folder", "copied and removed"])
def test_a_signed_lease_that_was_only_moved_is_not_judged_or_sent_back(proj, away, tmp_path, monkeypatch, cmd):  # noqa: F811
    """"TBD" stands in the lease the parties signed. On main the agent is sent to correct it."""
    pdf(proj / "lease signed.pdf")
    names, back, line = turn(proj, tmp_path, monkeypatch, "Put the lease in order", cmd)
    assert (names, back, line) == ([], [], "")


def test_a_file_the_turn_moved_and_changed_is_looked_at(proj, away, tmp_path, monkeypatch):  # noqa: F811
    word(proj / "Memo.docx")
    names, _, line = turn(proj, tmp_path, monkeypatch, "Rename the memo and shorten it", f"mv Memo.docx 'Memo 2026.docx' && cp '{away}/_memo.docx' 'Memo 2026.docx'")
    assert set(names) == {"Memo 2026.docx"} and "looked at Memo 2026.docx" in line


PAPER = ["Rent £4,816.75 a month", "Deposit £9,633.50"]


def paper(path, lines=PAPER):
    if path.suffix == ".docx":
        return memo(path, lines)
    import openpyxl
    wb = openpyxl.Workbook()
    for row in (["Item", "Amount"], *((x.split(" £")[0], float(x.split("£")[1].split()[0].replace(",", ""))) for x in lines)):
        wb.active.append(row)
    wb.save(path)
    return path


def under_the_answer(proj, tmp_path, monkeypatch, cmds, name="Signed lease.docx", old=True):  # noqa: F811
    """What the figure check adds under the answer in a whole turn of these commands, in a folder with that paper and a note that has another figure."""
    from tests.test_found_a1 import honest
    monkeypatch.setattr(H, "_chat", honest)
    (proj / "notes.txt").write_text("Club notes. Budget £9,999.00 for next year.\n", encoding="utf-8")
    paper(proj / name)
    for f in proj.iterdir() if old else ():
        os.utime(f, (time.time() - 9 * 86400,) * 2)
    said = []
    monkeypatch.setattr(H, "verify_turn", lambda *a, _was=H.verify_turn, **kw: said.append(_was(*a, **kw)) or said[-1])
    turn(proj, tmp_path, monkeypatch, "Put the lease in order", *cmds)
    return said[-1]["line"]


@pytest.mark.parametrize("name", ["Signed lease.docx", "Rent agreed.xlsx"])
@pytest.mark.parametrize("cmd, old", [("cp '{n}' '2026 {n}' && rm '{n}'", True), ("mv '{n}' '2026 {n}'", False), ("mkdir Lease && mv '{n}' Lease/", False),
                                      ("mv '{n}' '2026 {n}' && touch '2026 {n}'", True)],
                         ids=["copied and removed", "renamed when just saved", "into a folder when just saved", "renamed and touched"])
def test_the_figures_of_a_paper_that_was_only_moved_are_not_doubted(proj, tmp_path, monkeypatch, name, cmd, old):  # noqa: F811
    """The person's own paper, unchanged. On main: "Some figures in 2026 Signed lease.docx are not in your files"."""
    assert under_the_answer(proj, tmp_path, monkeypatch, [cmd.format(n=name)], name, old) == ""


@pytest.mark.parametrize("to, lines, wrong", [("Signed 2026.docx", [*PAPER, "Service charge £967.85"], True), ("Lease memo.docx", [*PAPER, "Service charge £967.85"], True),
                                              ("Lease memo.docx", PAPER, False)],
                         ids=["a figure added to the moved paper", "a memo with an invented figure", "a memo with the paper's figures"])
def test_what_the_turn_wrote_after_moving_the_paper_is_still_read(proj, tmp_path, monkeypatch, to, lines, wrong):  # noqa: F811
    """The other side of it: only the unchanged paper is left out, and it is a source for what the turn writes."""
    memo(tmp_path / "_new.docx", lines)
    line = under_the_answer(proj, tmp_path, monkeypatch, ["cp 'Signed lease.docx' 'Signed 2026.docx' && rm 'Signed lease.docx'", f"cp '{tmp_path}/_new.docx' '{to}'"])
    assert accused(line) is wrong and (not wrong or to in line), line


@pytest.mark.parametrize("cmd", ["cp 'Rent agreed.xlsx' new.xlsx && rm 'Rent agreed.xlsx'", "mv 'Rent agreed.xlsx' new.xlsx && touch new.xlsx"], ids=["copied and removed", "renamed and touched"])
def test_a_workbook_that_was_only_renamed_keeps_every_byte(proj, tmp_path, monkeypatch, cmd):  # noqa: F811
    """On main the end of the turn takes it for a workbook the agent made, and sets it to print one page wide."""
    was = paper(proj / "Rent agreed.xlsx").read_bytes()
    turn(proj, tmp_path, monkeypatch, "Rename the workbook", cmd)
    assert (proj / "new.xlsx").read_bytes() == was


def test_the_copy_kept_of_the_old_memo_is_not_work_left_unchecked(proj, away, tmp_path, monkeypatch):  # noqa: F811
    word(proj / "Memo.docx")
    drawn, _, line = turn(proj, tmp_path, monkeypatch, "Change the memo, keep a copy of the old one",
                          "cp Memo.docx 'Memo old.docx'", f"sleep 1.1; cp '{away}/_memo.docx' Memo.docx")
    assert set(drawn) == {"Memo.docx"}
    assert "not looked at" not in line, line


@pytest.mark.parametrize("viewed", [True, False], ids=["the agent viewed its report", "the app drew the workbook"])
def test_a_look_does_not_take_the_place_of_a_fault_the_check_found(proj, tmp_path, viewed):  # noqa: F811
    """A coding chat's receipt, nothing run after the last change. The workbook divides by zero."""
    import openpyxl
    a, _ = agent(proj, profile="code")
    journal(a, proj)
    word(proj / "Rent report 2026.docx")
    wb = openpyxl.Workbook()
    for row in (["Line", "EGP"], ["Rent", "=1/0"], ["Total", "=B2"]):
        wb.active.append(row)
    wb.save(proj / "Rent model 2026.xlsx")
    os.utime(proj / "Rent report 2026.docx", (time.time() - 9,) * 2)
    a.ws.turn_files = {str(proj / n) for n in ("Rent model 2026.xlsx", "Rent report 2026.docx")}
    a.ws.turn_new = set(a.ws.turn_files)
    a.trace = [{"tool": "bash", "ok": True}, {"tool": "mcp__meshpool_browser__view_output", "ok": True}][:1 + viewed]
    L.gate(a, {"t0": time.time() - 300, "cmd0": 0, "trace0": 0, "req": "Build the rent model and a report"}, "Both are ready.",
           render_doc_fn=Drawn(tmp_path))
    rec = a.receipt()
    assert "Not verified: meshpool's own check found problems: Rent model 2026.xlsx" in rec, rec
    assert ("looked at Rent model 2026.xlsx" in rec) is not viewed, rec
