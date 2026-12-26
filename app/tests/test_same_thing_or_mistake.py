"""A number in the reply that is not the number in the file is a mistake only if it is about the same thing and looks
like a slip. What it is about is read by a model, and code proves it (engines/review/claims.py). A raise, a price list with 5% on it, what is left to pay, a date a week later and a
fact about somebody else are answers, and none of them may be sent back. No model and no turn here; the whole turns are
in test_being_correct.py. The replies are in more_replies.py."""

import json
import sys
import time
import types
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from more_replies import FILES, RIGHT, SUMS_RIGHT, WRONG  # noqa: E402
from right_figures import MORE  # noqa: E402
from stand_in_reader import named  # noqa: E402
from test_right_replies_everyday import F, look  # noqa: E402

from meshpool_harness.agent import evidence as E, rightcheck as R, rightsteps as RS  # noqa: E402
from meshpool_harness.agent.core import says_failed  # noqa: E402
from meshpool_harness.core import deliver  # noqa: E402


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    root = tmp_path_factory.mktemp("files")
    for n, made in {**F, **FILES}.items():
        made(root / n) if callable(made) else (root / n).write_text(made, encoding="utf-8")
    return root


@pytest.mark.parametrize("files,ask,reply", RIGHT, ids=range(len(RIGHT)))
def test_a_right_answer_is_left_alone(folder, files, ask, reply):
    assert [f.told for f in look(folder, files, ask, reply)] == []


@pytest.mark.parametrize("n", range(len(WRONG)))
def test_a_wrong_answer_is_named(folder, n):
    """By the reader with its proof."""
    files, ask, reply = WRONG[n]
    assert named(folder, files, ask, reply, *MORE[n]), reply


def test_an_answer_about_one_file_is_not_held_against_another(folder):
    """Two files in the chat: every fifth right answer, with a file beside it that has nothing to do with it."""
    names, wrong = sorted(FILES), []
    for i, (files, ask, reply) in enumerate(RIGHT):
        if i % 5 or len(files) != 1:
            continue
        other = next(n for n in names[i % len(names):] + names if n not in files)
        wrong += [(other, reply, f.told) for f in look(folder, [*files, other], ask, reply)]
    assert wrong == []


# ------------------------------------------------------------------------------------------------------------ sums
@pytest.mark.parametrize("line", SUMS_RIGHT.splitlines())
def test_a_right_sum_is_left_alone(line):
    assert [f.told for f in R.sums_check(line)] == []


@pytest.mark.parametrize("line", [
    "(100 + 50) - 30 = 180",                                  # the minus was read as a plus
    "(100 + 50) - 30 = 130.",
    "2 × (3 + 4) - 5 = 10",
    "20,000 × (1 - 0.11) - 1,500 = 16,800",
    "5 kg - 2 kg = 7 kg",
    "100 EGP - 20 EGP = 120 EGP",
    "2.500,00 € − 500,00 € = 2.100,00 €",
    "8 + 7 × 10 = 150",                                       # from left to right
    "1,250 + 340 = 1,509",
])
def test_a_wrong_sum_is_named(line):
    assert R.sums_check(line), line


# ----------------------------------------------------------------------------------------------- the rows of a total
TABLES_RIGHT = {
    "payslip": [["Item", "EGP"], ["Salary", 20000], ["Insurance", 1100], ["Tax", 2300], ["Total net pay", 16600]],
    "profit and loss": [["Line", "EGP"], ["Sales", 1000], ["Cost of sales", 600], ["Gross profit", 400], ["Rent", 100],
                        ["Total profit", 300]],
    "what is left": [["Item", "EGP"], ["Income", 9000], ["Rent", 4000], ["Food", 1500], ["Total left", 3500]],
    "loan": [["Year", "Opening", "Interest", "Closing"], [1, 1000, 50, 1050], [2, 1050, 52.5, 1102.5],
             [3, 1102.5, 55.13, 1157.63], ["Total", "", 157.63, 1157.63]],
    "grades": [["Course", "Credits", "Grade"], ["Math", 3, 3.7], ["Physics", 4, 3.3], ["Art", 2, 4.0], ["Total", 9, 3.6]],
    "side by side": [["Task", "Days"], ["Design", 5], ["Build", 10], ["Test (parallel)", 5], ["Total", 15]],
    "plain": [["Item", "EGP"], ["Pens", 120], ["Paper", 80], ["Ink", 300], ["Total", 500]],
}
TABLES_WRONG = {
    "digits swapped": [["Item", "EGP"], ["Pens", 1200], ["Paper", 830], ["Ink", 300], ["Total", 2230 + 90]],
    "a row left out": [["Item", "EGP"], ["Pens", 120], ["Paper", 80], ["Ink", 300], ["Total", 420]],
    "payslip": [["Item", "EGP"], ["Salary", 20000], ["Insurance", 1100], ["Tax", 2300], ["Total deductions", 33400]],
}


def _table(rows):
    lines = ["| " + " | ".join(f"{c:,}" if isinstance(c, (int, float)) and c > 99 else str(c) for c in r) + " |" for r in rows]
    return "\n".join([lines[0], "|" + "---|" * len(rows[0]), *lines[1:]])


def _book(rows, root, ask="Put this in a workbook"):
    from openpyxl import Workbook

    wb = Workbook()
    for r in rows:
        wb.active.append([None if c == "" else c for c in r])
    wb.save(root / "made.xlsx")
    return RS.books_check(types.SimpleNamespace(asked=ask), "Here it is.", ["made.xlsx"], root)


@pytest.mark.parametrize("name", TABLES_RIGHT)
def test_a_total_that_is_no_plain_sum_is_left_alone(folder, tmp_path, name):
    assert [f.told for f in look(folder, [], "Show it as a table", _table(TABLES_RIGHT[name]))] == []
    assert [f.told for f in _book(TABLES_RIGHT[name], tmp_path)] == []


@pytest.mark.parametrize("name", TABLES_WRONG)
def test_a_total_that_does_not_add_up_is_named(folder, tmp_path, name):
    assert look(folder, [], "Show it as a table", _table(TABLES_WRONG[name]))
    assert _book(TABLES_WRONG[name], tmp_path)


def test_a_question_about_a_formula_does_not_ask_for_one(tmp_path):
    rows = TABLES_RIGHT["plain"]
    assert _book(rows, tmp_path, "What formula did they use? Copy this table to Excel") == []
    assert _book(rows, tmp_path, "Copy this table to Excel with a formula for the total")


# ------------------------------------------------------------------------------------------------------------- steps
def _steps(root, calls, reply):
    msgs = [{"role": "user", "content": "do it"}]
    for i, (name, args, out) in enumerate(calls):
        msgs += [{"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "function": {"name": name, "arguments": json.dumps(args)}}]},
                 {"role": "tool", "tool_call_id": f"c{i}", "content": out}]
    agent = types.SimpleNamespace(root=root, messages=[*msgs, {"role": "assistant", "content": reply}], ws=types.SimpleNamespace(turn_files=set()))
    return [f.line for f in R.findings(agent, {"msg0": 0, "t0": time.time() + 5}, reply)]


def _sh(cmd):
    return {"command": ["bash", "-lc", cmd]}


STEPS_RIGHT = {
    "another action of the app did it": (
        [("mcp__gcal__create_event", {}, "ERROR: attendees not allowed"), ("mcp__gcal__quick_add_event", {"text": "x"}, "Created event 123")],
        "I created the event for Monday at 10:00."),
    "it says which part failed": (
        [("mcp__gmail__send_email", {}, "Sent"), ("mcp__gmail__add_label", {}, "ERROR: label missing")],
        "I sent the email to Ann. The label was not added, because it does not exist."),
    "a draft instead": (
        [("mcp__gmail__send_email", {}, "ERROR: no permission"), ("mcp__gmail__create_draft", {}, "Draft saved")],
        "I made a draft in Gmail. You can send it yourself, since sending is off for this account."),
    "the app did it, a last check failed": (
        [("mcp__notion__update_page", {}, "Updated"), ("shell", _sh("python3 -c 'import foo'"), "[exit 1]\nModuleNotFoundError: foo")],
        "Done. I updated the page in Notion."),
    "a look after the work failed": (
        [("shell", _sh("git push"), "[exit 0]\nok"), ("shell", _sh("curl -s localhost:3000"), "[exit 7]\n")], "Done. I pushed the branch."),
}
STEPS_WRONG = {
    "never sent": ([("mcp__gmail__send_email", {}, "ERROR: no permission")], "I sent the email."),
    "a draft is not sent": (
        [("mcp__gmail__send_email", {}, "ERROR: no permission"), ("mcp__gmail__create_draft", {}, "Draft saved")], "I sent the email to Ann."),
    "another app did something": (
        [("mcp__gcal__create_event", {}, "ERROR: no access"), ("mcp__gmail__create_draft", {}, "Draft saved")], "I created the event for Monday."),
}


@pytest.mark.parametrize("name", STEPS_RIGHT)
def test_a_step_that_was_done_another_way_is_left_alone(tmp_path, name):
    assert _steps(tmp_path, *STEPS_RIGHT[name]) == []


@pytest.mark.parametrize("name", STEPS_WRONG)
def test_a_step_that_failed_and_is_said_done_is_named(tmp_path, name):
    assert _steps(tmp_path, *STEPS_WRONG[name])


# ------------------------------------------------------------------------------------- a file said to be there
@pytest.mark.parametrize("text", [
    "Open sales.xlsx, which I created with one sheet.",
    "Export saved as regions.csv.",
    "Copy saved to report-copy.docx.",
    "Download: report.pdf is ready.",
    "Open report.pdf to see the chart I made.",
    "Open sales.xlsx, just created for you.",
    "Export done: regions.csv.",
    "Open deck.pptx, it is ready.",
])
def test_a_sentence_that_starts_like_advice_can_claim_a_file(text):
    assert list(deliver._claims(text)), text


@pytest.mark.parametrize("text", [
    "Open budget.xlsx in Excel and save it as budget.csv.",
    "Click Save as, choose CSV and name it data.csv.",
    "1. Open sales.xlsx. 2. Choose File, Export. 3. Save it as sales.pdf.",
    "Open sales.xlsx when it is ready.",
    "Run build.py, then open the finished report.pdf.",
    "Export the sheet as PDF: report.pdf is made in the same folder.",
    "Save your work first, then open final.docx.",
    "Create a file called notes.txt and paste this in.",
    "Create a file named notes.txt, saved as UTF-8.",
    "Use the template saved in brand.pptx.",
])
def test_advice_claims_no_file(text):
    assert not list(deliver._claims(text)), text


@pytest.mark.parametrize("text,said", [
    ("The file was not created: the disk is full.", True), ("It hasn't been sent yet.", True), ("Slides 3 and 4 were not made.", True),
    ("The report is not yet done.", True), ("Two invoices are not yet paid.", False), ("The original isn't changed.", False),
    ("It isn't in the list, and the others aren't either.", False)])
def test_only_this_turns_own_work_can_be_said_to_have_failed(text, said):
    assert says_failed(text) is said


# -------------------------------------------------------------------------------------------------------- the slip
@pytest.mark.parametrize("said,true,look", [
    (102500, 120500, R.SWAP), (120050, 120500, R.SWAP), (15, 150, R.SWAP), (1500, 15000, R.SWAP), (24, 21, R.ONE), (33600, 32000, 0), (99000, 32000, 0),
    (84.5, 85, 0), (1824, 1284, R.SWAP), (120500, 120500, 0)])
def test_what_a_slip_of_the_pen_looks_like(said, true, look):
    assert R._slip(said, true) == look


def test_a_reading_that_takes_long_lets_the_reply_go(folder, monkeypatch):
    """A long file and a long reply: the turn waits its seconds for the reading (code compares no figure any more), and not for its end."""
    import time

    from meshpool_harness import office_finish as OF
    from stand_in_reader import Reader
    reader = Reader(monkeypatch, "USD 15", "USD 25")
    monkeypatch.setattr(OF, "ANSWER_READ_WAIT_S", 0.3)
    monkeypatch.setattr(reader, "chat", lambda **k: time.sleep(20))
    t = time.monotonic()
    g = OF.Gate(folder, time.time() + 60, session_dir=None, request="What is the late fee? loan.pdf", words="What is the late fee? loan.pdf")
    assert g.step("The late fee is USD 15.") == "" and time.monotonic() - t < 15 and not g.answer_line and g.answer is not None
