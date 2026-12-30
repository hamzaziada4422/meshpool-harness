"""The trace at the end of a turn (meshpool_harness/deck_trace.py): it reads the finished .pptx, whoever made it, holds each
figure against the files of the chat, keeps the record with the chat's own files and says the honest count under the reply."""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.util import Inches
from trace_fixture import APP, CSV, FACTS, HEAD, ROWS, book, deck_of, saved

sys.path.insert(0, str(APP))

from meshpool_harness import checks as CK  # noqa: E402
from meshpool_harness import figures_match as FM  # noqa: E402
from meshpool_harness import office_finish as OF  # noqa: E402

BAD = [["Revenue", "7.6", "8.8"], *ROWS[1:]]


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")
    monkeypatch.delenv("MH_CHECK_RUN", raising=False)
    (tmp_path / "home").mkdir()
    (tmp_path / "work").mkdir()
    yield tmp_path
    os.environ.pop("MH_CHECK_RUN", None)


def _hand(path, rows=ROWS, words="", head=HEAD):
    """A deck of one table, made with python-pptx and not with deck.py."""
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "The year held up"
    t = s.shapes.add_table(len(rows) + 1, len(head), Inches(1), Inches(1.6), Inches(8), Inches(2.5)).table
    for i, r in enumerate([head, *rows]):
        for j, v in enumerate(r):
            t.cell(i, j).text = v
    if words:
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = "What comes next"
        s.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(1)).text_frame.text = words
    prs.save(str(path))
    return path


def _turn(work, run, sent=("accounts.csv",), session=None, scope=""):
    """look, tell and close as the gate calls them: (report, the told text, the line under the reply)."""
    from meshpool_harness import deck_trace as DT
    CK.begin(run)
    since = time.time() - 60
    report = OF.review(work, since, render=False, sent=[str(work / n) for n in sent])
    DT.look(report, work, since, sent=[str(work / n) for n in sent], scope=scope)
    told = DT.tell(report)
    DT.close(report, session or work.parent / f"session-{run}")
    return report, told, CK.summary(run)["line"]


def _old(path):
    """A file that was in the folder before the turn."""
    os.utime(path, (time.time() - 3600, time.time() - 3600))
    return path


def _csv(work, text=CSV, name="accounts.csv"):
    (work / name).write_text(text, encoding="utf-8")
    return _old(work / name)


def _wrongs(report):
    return [x["message"] for f in report["files"] for x in f["fails"] if x["rule"] == "figure:wrong"]


# ------------------------------------------------------------------------------- what is wrong goes back
def test_a_wrong_figure_in_a_hand_made_deck_is_found(home):
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", BAD)
    report, told, line = _turn(work, "r1")
    wrong = _wrongs(report)
    assert len(wrong) == 1 and all(x in wrong[0] for x in ("lide 1", "8.8", "8.94", "accounts.csv")), report
    assert OF.fixable(report) and "8.94" in OF.fix_message(report)
    assert "All" not in line and "all good" not in " ".join(CK.footer("", CK.summary("r1")))


def test_a_right_hand_made_deck_raises_nothing(home):
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx")
    report, told, line = _turn(work, "r2")
    assert not _wrongs(report) and told == "" and "All 8 figures traced" in line


def test_a_deck_of_the_script_is_judged_the_same(home, monkeypatch):
    work = home / "work"
    monkeypatch.chdir(work)
    saved(deck_of("swapped_rows", work, wrong=True), work / "Year.pptx")
    _old(work / "accounts.csv")
    report, _, _ = _turn(work, "r3")
    assert len(_wrongs(report)) == 2, report


# ------------------------------------------------------------------------------- the line under the reply
def test_some_are_not_traced(home):
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", words="The coast took 37% of all loads")
    report, told, line = _turn(work, "r4")
    assert "8 of 9 figures traced. Look at slide 2." in line and not _wrongs(report)
    assert "slide 2" in told and "37%" in told and "slide 1" not in told


def test_without_a_source_nothing_is_claimed(home):
    work = home / "work"
    _hand(work / "Year.pptx")
    report, _, line = _turn(work, "r5", sent=())
    assert not _wrongs(report) and "source" in line and not re.search(r"All \d+ figures|[1-9]\d* of \d+ figures", line), line
    assert "all good" not in " ".join(CK.footer("", CK.summary("r5")))


def test_a_file_that_cannot_be_read_is_named(home):
    work = home / "work"
    (work / "damaged.xlsx").write_bytes(b"PK\x03\x04 not a workbook")
    _old(work / "damaged.xlsx")
    _hand(work / "Year.pptx")
    report, _, line = _turn(work, "r6", sent=("damaged.xlsx",))
    assert not _wrongs(report) and "damaged.xlsx" in line and "All" not in line


def test_two_decks_are_counted_apart(home):
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx")
    _hand(work / "Next.pptx", words="The coast took 37% of all loads")
    _, _, line = _turn(work, "r7")
    assert "Year.pptx" in line and "Next.pptx" in line and "8 of 9 figures traced" in line and "All 8 figures traced" in line


def test_two_chats_at_once_do_not_mix(home):
    lines, broke = {}, []

    def one(k):
        try:
            work = home / f"chat {k}"
            work.mkdir()
            _csv(work, CSV.replace("8.94", f"{k + 1}.94"))
            _hand(work / "Year.pptx", [["Revenue", "7.6", f"{k + 1}.9"], *ROWS[1:]])
            report, _, line = _turn(work, f"chat{k}", scope=f"c{k}")
            lines[k] = (line, _wrongs(report), len(list((home / f"session-chat{k}" / "figures").glob("*.json"))))
        except Exception as e:  # noqa: BLE001 - a thread's own failure is raised below
            broke.append(e)
    ts = [threading.Thread(target=one, args=(k,)) for k in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not broke, broke
    assert all("All 8 figures traced" in line and not wrong and n == 1 for line, wrong, n in lines.values()), lines


# ------------------------------------------------------------------------------- who may accuse
def test_a_file_that_only_lies_in_the_folder_does_not_accuse(home):
    """Last year's accounts of another shop stand in the same folder: they are no source of this deck."""
    work = home / "work"
    _csv(work)
    _csv(work, "EUR m,2025,2026\nRevenue,3.10,3.30\nEBITDA,0.40,0.50\nNet debt,1.00,0.90\nCapital spending,0.10,0.20\n", "other shop.csv")
    _hand(work / "Year.pptx")
    report, told, line = _turn(work, "r8")
    assert not _wrongs(report) and "All 8 figures traced" in line


def test_a_lock_file_beside_the_workbook_is_no_source(home):
    work = home / "work"
    _csv(work)
    (work / "~$accounts.xlsx").write_bytes(b"\x05Owner")
    _hand(work / "Year.pptx")
    _, _, line = _turn(work, "r9")
    assert "All 8 figures traced" in line and "~$" not in line


# ------------------------------------------------------------------------------- the record
def test_the_record_stays_with_the_chat_and_opens_as_a_workbook(home):
    import openpyxl
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", words="The coast took 37% of all loads")
    before = sorted(x.name for x in work.iterdir())
    _turn(work, "r10", session=home / "session")
    assert sorted(x.name for x in work.iterdir()) == before
    kept = home / "session" / "figures"
    rows = json.loads((kept / "Year.json").read_text(encoding="utf-8"))
    said = json.dumps(rows, ensure_ascii=False)
    assert all(x in said for x in ("Revenue", "8.9", "accounts.csv", "8.94", "37%"))
    ws = openpyxl.load_workbook(kept / "Year.xlsx").active
    table = [[str(c or "") for c in r] for r in ws.iter_rows(values_only=True)]
    assert len(table[0]) >= 7 and len(table) == 1 + 9                     # slide, figure, value, state, source file, place, quoted words
    assert any("accounts.csv" in r and any("8.94" in c for c in r) for r in table[1:]), table[:3]


def test_a_path_with_spaces_and_arabic_letters(home):
    work = home / "ملفات العمل 2026"
    work.mkdir()
    _csv(work, name="حسابات السنة.csv")
    _hand(work / "عرض النتائج.pptx", BAD)
    report, _, _ = _turn(work, "r11", sent=("حسابات السنة.csv",), session=home / "session")
    assert len(_wrongs(report)) == 1 and "حسابات السنة.csv" in _wrongs(report)[0]
    assert (home / "session" / "figures" / "عرض النتائج.json").is_file()


# ------------------------------------------------------------------------------- figures_match and the words people read
THOUSANDS = [["EUR k", "2025", "2026"], ["Revenue", 7620, 8940], ["EBITDA", 1210, 1630], ["Net debt", 3080, 2790]]
SWAPPED = [["Revenue", "1,210", "1,630"], ["EBITDA", "7,620", "8,940"], ["Net debt", "3,080", "2,790"]]


def test_swapped_rows_are_not_called_a_match(home):
    """"Checked that the figures in the documents match the workbook" stood over a table whose two rows were swapped: every
    number of it stands somewhere in the workbook."""
    work = home / "work"
    book(work / "model.xlsx", THOUSANDS)
    _hand(work / "Year.pptx", SWAPPED, head=THOUSANDS[0])
    CK.begin("r12")
    FM.record([work / "model.xlsx"], [work / "Year.pptx"])
    assert "match the workbook" not in CK.summary("r12")["line"]


def test_swapped_rows_are_four_wrong_figures(home):
    work = home / "work"
    book(work / "model.xlsx", THOUSANDS)
    _hand(work / "Year.pptx", SWAPPED, head=THOUSANDS[0])
    report, _, line = _turn(work, "r13", sent=("model.xlsx",))
    assert len(_wrongs(report)) == 4 and "match the workbook" not in line


def _said_in_arabic(line):
    """What the page does with the line (chkSay in ui/app.js)."""
    d = APP / "meshpool_harness" / "ui" / "strings"
    en, ar = (json.loads((d / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    for k in sorted((k for k in en if k.startswith("chk.")), key=lambda k: -len(en[k])):
        line = line.replace(en[k], ar[k])
    return line


def test_the_line_is_said_in_arabic_too(home):
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", words="The coast took 37% of all loads")
    _, _, some = _turn(work, "r14")
    _hand(work / "Year.pptx")
    _, _, every = _turn(work, "r15")
    for line in (some, every):
        assert "figures traced" in line
        assert not re.search(r"[A-Za-z]{3,}", re.sub(r"\S+\.pptx|PowerPoint", "", _said_in_arabic(line))), _said_in_arabic(line)


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_the_person_is_told_which_slides_hold_a_wrong_figure(home, lang):
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", BAD)
    report, _, _ = _turn(work, "r16")
    note = OF.answer_note(report, lang)
    assert "Year.pptx" in note and "1" in note and "figure:wrong" not in note and bool(re.search("[\u0600-\u06ff]", note)) == (lang == "ar")


def test_look_never_raises(home):
    from meshpool_harness import deck_trace as DT
    (home / "work" / "Year.pptx").write_bytes(b"not a deck")
    DT.look({"files": [{"file": "Year.pptx", "fails": [], "unchecked": [], "error": ""}]}, home / "work", 0)
    DT.look({"files": [{"file": "gone.pptx", "fails": [], "unchecked": [], "error": ""}]}, home / "work", 0)
    DT.look({}, home / "work", 0)
