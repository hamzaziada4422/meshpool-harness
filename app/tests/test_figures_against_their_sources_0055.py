"""A plan in thousands of pounds, a memo and a slide in pounds, and a brief and a costs file attached to the chat. The checks called the right
figures of the documents wrong, never saw the attachments, and took the app's own earlier version for "as the user gave it". The company is invented."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import figures_match as FM  # noqa: E402
from meshpool_harness.agent import honesty as H  # noqa: E402
from meshpool_harness.agent import sources as SRC  # noqa: E402

COSTS = [["Tarn Tiles, costs of a second kiln"], ["Item", "Unit", "Amount"], ["Price of the kiln", "£ thousand", 3180], ["Crew", "£ thousand a year", 246], ["Clay and gas", "pounds per case", 1.18],
         ["Orders", "thousand cases a year", 415]]
PLAN = [["Second kiln. Thousands of pounds unless stated."], ["Item", "Unit", "2027"], ["Price of the kiln", "£ thousand", 3180], ["Crew", "£ thousand", 246], ["Clay and gas", "pounds per case", 1.18],
        ["Orders", "thousand cases", 415], ["Cost of making", "£ thousand", 735.7], ["Gain over five years", "£ thousand", 274.318], ["Gain without the grant", "£ thousand", -163.4]]
MEMO = ["The kiln leaves Tarn Tiles £274,000 better off over five years. It costs £3.18 million.", "We expect 415,000 cases. Clay and gas cost £1.18 a case and the crew £246,000 a year, so making them costs £736,000.",
        "The gain falls to a loss of £163,400 without the grant of £437,700.", "The bank asks for a cover of £500,000 in cash."]
BRIEF = ["Tell the board whether to buy a second kiln.", "The bank wants us to keep £500,000 in cash. The grant is worth £437.7 thousand."]


def book(path, rows):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    for r in rows:
        ws.append(r)
    for row in ws.iter_rows(min_row=3, min_col=3, max_col=3):
        row[0].number_format = "0.00" if row[0].value and abs(row[0].value) < 10 else "#,##0"
    wb.save(path)
    return path


def doc(path, paras):
    import docx
    d = docx.Document()
    for p in paras:
        d.add_paragraph(p)
    d.save(path)
    return path


def deck(path, title="Buy the kiln: £274,000 better off over five years", bars=(274.3, -163.4)):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = title
    data = CategoryChartData()
    data.categories = ["With the grant", "Without the grant"]
    data.add_series("Gain, £ thousand", bars)
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(6), Inches(4), data)
    p.save(path)
    return path


@pytest.fixture
def chat(tmp_path):
    """(the chat's folder, the message with two files that are kept outside it)"""
    from meshpool_harness import attach_notes as AN
    root, kept = tmp_path / "work", tmp_path / "_uploads" / "chat-1"
    root.mkdir()
    kept.mkdir(parents=True)
    text = "Write a memo and a slide for the board from these."
    for p in (doc(kept / "Kiln brief.docx", BRIEF), book(kept / "Kiln costs.xlsx", COSTS)):
        text += "\n\n\u200b" + AN.note(p.name, str(p), p.read_bytes())
    H.new_turn()
    return root, text


def off(root, text, paths):
    got = SRC.listed(root, [text], skip=paths)
    return {r["doc"]: r["off"] for r in FM.compare([p for p in paths if p.suffix == ".xlsx"], [p for p in paths if p.suffix != ".xlsx"], got)}


# ---- the documents against the workbook --------------------------------------------------------------------------------------
def test_right_figures_in_pounds_agree_with_a_workbook_in_thousands(chat):
    root, text = chat
    got = off(root, text, [book(root / "Plan.xlsx", PLAN), doc(root / "Memo.docx", MEMO), deck(root / "Slide.pptx")])
    assert got == {"Memo.docx": [], "Slide.pptx": []}


@pytest.mark.parametrize("right,wrong", [("£274,000", "£284,000"), ("£274,000", "£275,000"), ("£274,000", "£27,400"), ("£3.18 million", "£3.81 million"), ("415,000", "451,000"), ("£1.18", "£1.81"), ("£246,000", "£264,000"),
                                         ("£736,000", "£763,000"), ("£163,400", "£136,400"), ("£500,000", "£600,000"), ("£437,700", "£473,700")])
def test_a_wrong_figure_in_the_memo_is_named(chat, right, wrong):
    root, text = chat
    paras = [p.replace(right, wrong) for p in MEMO]
    assert paras != MEMO
    got = off(root, text, [book(root / "Plan.xlsx", PLAN), doc(root / "Memo.docx", paras)])
    assert [x.strip() for x in got["Memo.docx"]] == [wrong]


@pytest.mark.parametrize("share,bad", [("9%", []), ("8%", ["8%"]), ("6%", ["6%"])])
def test_a_percent_behind_an_amount_is_its_share_of_a_named_figure(chat, share, bad):
    root, text = chat                                                    # 274.318 of the kiln's 3,180
    got = off(root, text, [book(root / "Plan.xlsx", PLAN), doc(root / "Memo.docx", [f"The price of the kiln can go up by \u00a3274,000, or {share}, before the gain is gone."])])
    assert got["Memo.docx"] == bad


def test_a_wrong_figure_on_the_slide_or_in_its_chart_is_named(chat):
    root, text = chat
    b = book(root / "Plan.xlsx", PLAN)
    assert off(root, text, [b, deck(root / "A.pptx", title="Buy the kiln: £247,000 better off")])["A.pptx"] == ["£247,000"]
    assert off(root, text, [b, deck(root / "B.pptx", bars=(274.3, -136.4))])["B.pptx"] == ["-136.40"]


# ---- the workbook against what the person gave --------------------------------------------------------------------------------
def told(root, text, files, before=None, made=()):
    """(what the blind check was asked about, the line under the reply) with a model that finds a source for nothing."""
    asked = []

    def model(system, user):
        asked.append(user.split("\n\nSource documents:")[0])
        return json.dumps({"items": [{"id": i, "status": "unsupported"} for i in range(1, 61)]})
    H.new_turn()
    got = H.verify_turn(root, files, [], "Done.", chat=model, before=before, words=[text], made=made)
    return "\n".join(asked), got["line"]


def test_figures_from_the_brief_the_costs_file_and_the_workbook_are_traced(chat):
    root, text = chat
    book(root / "Plan.xlsx", PLAN[:7]), doc(root / "Memo.docx", [MEMO[1], MEMO[3]])
    asked, line = told(root, text, ["Plan.xlsx", "Memo.docx"])
    assert "735.7" in asked and "Memo" not in line and asked.count("\n") == 1, asked            # typed in, and in no file: the only one


@pytest.mark.parametrize("row,wrong", [(2, 3810), (3, 264), (4, 1.81), (5, 451)])
def test_a_wrong_input_in_the_workbook_is_named(chat, row, wrong):
    root, text = chat
    rows = [list(r) for r in PLAN[:6]]
    book(root / "Plan.xlsx", rows)
    assert told(root, text, ["Plan.xlsx"]) == ("", "")
    rows[row][2] = wrong
    book(root / "Plan.xlsx", rows)
    asked, line = told(root, text, ["Plan.xlsx"])
    assert str(wrong) in asked and asked.count("\n") == 1 and "Plan.xlsx" in line, asked


def test_an_input_in_another_unit_is_the_same_figure(chat):
    root, _ = chat
    (root / "Notes.txt").write_text("Two chambers.")
    book(root / "Plan.xlsx", PLAN[:4])
    assert told(root, "The kiln costs £3.18 million and the crew £246,000 a year.", ["Plan.xlsx"]) == ("", "")


def test_a_file_that_undo_did_not_see_is_no_witness_for_itself(chat):
    root, text = chat
    b, m = book(root / "Plan.xlsx", PLAN), doc(root / "Memo.docx", [MEMO[0].replace("274", "247")])
    assert FM.compare([b], [m], SRC.listed(root, [text]))[0]["off"] == ["\u00a3247,000"]


# ---- one list of sources ------------------------------------------------------------------------------------------------------
def test_the_list_holds_the_messages_the_attachments_and_the_persons_files_only(chat):
    root, text = chat
    (root / "Rates.txt").write_text("The gas price is 0.071 pounds.")
    doc(root / "Old memo.docx", ["The gain is £999,000."])
    got = SRC.listed(root, ["The kiln has 12 chambers.", text], made={str((root / "Old memo.docx").resolve())})
    names = [n for n, _ in got.texts]
    assert names == ["your messages", "Kiln brief.docx", "Kiln costs.xlsx", "Rates.txt"]
    assert "12 chambers" in got.texts[0][1] and "saved at" not in got.texts[0][1] and "£500,000" in got.texts[1][1]
    assert [p.name for p in got.files] == ["Kiln brief.docx", "Kiln costs.xlsx", "Rates.txt"]


def test_the_apps_own_earlier_version_is_not_what_the_person_gave(chat):
    root, text = chat
    p = doc(root / "Memo.docx", ["The kiln pays back in 6.4 years."])
    old = p.read_bytes()
    doc(p, ["The kiln pays back in 6.4 years.", "The roof costs £81,300."])
    asked, line = told(root, text, ["Memo.docx"], before=lambda q: old, made={str(p.resolve())})
    assert "6.4" in asked and "81,300" in asked and line
    asked, _ = told(root, text, ["Memo.docx"], before=lambda q: old)                       # the person's own file, edited
    assert "6.4" not in asked and "81,300" in asked


def test_a_chat_with_no_files_is_not_asked_for_them(chat):
    root, _ = chat
    book(root / "Plan.xlsx", PLAN[:6])
    assert told(root, "Make up a small plan for a kiln.", ["Plan.xlsx"]) == ("", "")


def test_which_files_the_app_made_comes_from_the_undo_record(tmp_path):
    from meshpool_harness.checkpoints import Checkpoints
    root = tmp_path / "w"
    root.mkdir()
    (root / "Theirs.txt").write_text("1")
    cp = Checkpoints(str(root), str(tmp_path / "j"), mode="journal")
    for turn in ("first", "second"):
        cp.begin_turn(turn)
        for name in ("Theirs.txt", "Ours.txt"):
            with cp.own_write([root / name]):
                (root / name).write_text(turn)
        cp.end_turn()
    cp.begin_turn("third")
    assert SRC.made_here(cp) == {str((root / "Ours.txt").resolve())}
    assert SRC.made_here(None) == set() and SRC.by_hand(None) == []


def test_what_the_person_wrote_into_the_apps_file_is_theirs(tmp_path):
    from meshpool_harness.checkpoints import Checkpoints
    root = tmp_path / "w"
    root.mkdir()
    cp, p = Checkpoints(str(root), str(tmp_path / "j"), mode="journal"), root / "Notes.txt"
    for n, text in enumerate(("The gain is 274.3.\n", "The gain is 274.3.\nThe roof costs 81.4.\nIt lasts 30.5 years.\n")):
        cp.begin_turn(str(n))
        with cp.own_write([p]):
            p.write_text(text)
        cp.end_turn()
        if not n:
            p.write_text(text + "The roof costs 81.4.\n")             # by hand, between the turns
    assert SRC.by_hand(cp) == [("Notes.txt", "The roof costs 81.4.")]


def test_the_turn_hands_the_list_to_both_checks(chat, tmp_path, monkeypatch):
    from meshpool_harness.agent import core
    root, text = chat
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    a = core.Agent(str(root), mode="bypass", profile="work", sessions_dir=str(tmp_path / "s"))
    a._user_said = [text]
    got = a._sources()
    assert [n for n, _ in got.texts] == ["your messages", "Kiln brief.docx", "Kiln costs.xlsx"]
    book(root / "Plan.xlsx", PLAN), doc(root / "Memo.docx", MEMO)
    res = core._check_figures(root, 0, None, got)
    assert [r["off"] for r in res if r["doc"] == "Memo.docx"] == [[]]
