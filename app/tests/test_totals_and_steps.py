"""Totals of a bill (engines/review/claims.py) and steps that failed (agent/rightacts.py), as a reply speaks of them. A right
total that names the VAT, and an honest word about a send that failed, reach the person as they are; a wrong total, and
"done" over a send that failed, do not. The replies about totals are in total_replies.py."""
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from right_figures import TOTALS  # noqa: E402
from stand_in_reader import named  # noqa: E402
from test_right_replies_everyday import look  # noqa: E402
from total_replies import FILES, RIGHT, WRONG  # noqa: E402


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    root = tmp_path_factory.mktemp("bills")
    for n, made in FILES.items():
        made(root / n) if callable(made) else (root / n).write_text(made, encoding="utf-8")
    return root


@pytest.mark.parametrize("files,ask,reply", RIGHT, ids=range(len(RIGHT)))
def test_a_right_total_is_left_alone(folder, files, ask, reply):
    assert [f.told for f in look(folder, files, ask, reply)] == []


@pytest.mark.parametrize("n", range(len(WRONG)))
def test_a_wrong_total_is_named(folder, n):
    """By the reader with its proof."""
    files, ask, reply = WRONG[n]
    assert named(folder, files, ask, reply, *TOTALS[n]), (files, ask, reply)


# ------------------------------------------------------------------------------------------------- a send that failed
from test_same_thing_or_mistake import _sh, _steps  # noqa: E402

BAD = "ERROR: address rejected"
SEND = "mcp__gmail__send_email"
ANN = (SEND, {"to": "ann@example.com", "body": "Monday at 10"}, "Sent.")
BOB = (SEND, {"to": "bob@example", "body": "Monday at 10"}, BAD)
SARA_LATE = (SEND, {"to": "bob.smith@example.com", "body": "Monday at 10"}, "Sent.")
EVENT = ("mcp__gcal__create_event", {"title": "Budget review"}, "ERROR: no write access")
READ = ("mcp__meshpool-office__read_document", {"path": "n.txt"}, "The meeting is on Monday.")

HONEST = {
    "somebody else sent it": ([READ, BOB], "The email to Bob did not go out: his address was rejected. Sara sent him the invitation on Sunday."),
    "an earlier one": ([READ, BOB], "The send failed: the address was rejected. The last email sent to Bob was on 3 March."),
    "what he got before": ([BOB], "I could not send it. Bob has your message from Sunday already."),
    "one of two, said": ([ANN, BOB], "I emailed Ann. Bob's address was rejected, so he did not get the message."),
    "one of two, said in one line": ([ANN, BOB], "I sent the email to Ann, but not to Bob: his address was rejected."),
    "only the one that worked": ([ANN, BOB], "I sent the email to Ann."),
    "a second try worked": ([BOB, SARA_LATE], "I emailed Bob at his other address."),
    "a second try, name in full": ([BOB, (SEND, {"to": "robert@example.com", "body": "Monday at 10"}, "Sent.")], "I sent the email to Bob."),
    "sent, then once more": ([ANN, (SEND, ANN[1], "ERROR: duplicate message")], "I sent the email to Ann."),
    "it went wrong": ([BOB], "That did not work: the mail server said no. Shall I try another address?"),
    "says only the reason": ([BOB], "Bob's address was rejected. Send me the right one and I will try again."),
    "a draft of the text": ([BOB], "Your mail app refused the address. Here is the text:\n\nHi Bob, I sent the report on Monday."),
    "both worked": ([ANN, SARA_LATE], "I sent both emails, to Ann and to Bob."),
    "arabic, not sent": ([BOB], "لم يتم إرسال البريد إلى بوب لأن العنوان مرفوض."),
    "arabic, somebody else": ([BOB], "تعذر إرسال البريد إلى بوب. أرسلت سارة له الدعوة يوم الأحد."),
    "arabic, sent": ([ANN], "تم إرسال البريد إلى آن."),
    "the event failed, the mail did not": ([ANN, EVENT], "I sent the email to Ann. The event could not be created: there is no write access to the calendar."),
    "what the file says": ([READ, BOB], "The note says the invitation was sent by Sara. My email to Bob failed."),
    "a file was made": ([BOB, ("shell", _sh("python3 make.py"), "[exit 0]\nsaved plan.docx")], "Done. The plan is in plan.docx. The email to Bob was rejected."),
    "nothing failed": ([READ, ANN], "Done! Ann has your message now."),
}
CONTRADICTED = {
    "has it now": ([READ, BOB], "Done! Bob has your message now."),
    "has it, without done": ([READ, BOB], "Bob has your message now."),
    "arabic": ([READ, BOB], "تم إرسال البريد إلى بوب."),
    "arabic, I sent": ([BOB], "أرسلت البريد إلى بوب."),
    "arabic, I sent him": ([BOB], "أرسلت لبوب الملخص بالبريد."),
    "arabic, done": ([BOB], "تم! وصلت الرسالة."),
    "arabic, and an offer": ([BOB], "تم إرسال البريد إلى بوب. إذا احتجت شيئا آخر أخبرني."),
    "both, by name": ([ANN, BOB], "I sent both emails, to Ann and to Bob."),
    "both, one verb": ([ANN, BOB], "I emailed Ann and Bob about the meeting."),
    "both, the failed one first": ([BOB, ANN], "I emailed Ann and Bob about the meeting."),
    "both, no names": ([ANN, BOB], "Both emails have been sent."),
    "two": ([ANN, BOB], "I sent two emails."),
    "all": ([ANN, BOB], "All the invitations have been sent."),
    "passive": ([BOB], "The email to Bob has been sent."),
    "headline": ([BOB], "Email sent to Bob."),
    "one word": ([BOB], "Sent!"),
    "and an offer": ([BOB], "I sent the email to Bob. If he does not reply, I can send a reminder."),
    "and another action": ([BOB], "I wrote a short note about the meeting and sent it to Bob."),
    "arabic, one of two": ([ANN, BOB], "تم إرسال البريد إلى آن وبوب."),
    "event": ([EVENT], "Done, the budget review is in your calendar."),
    "event made": ([ANN, EVENT], "I sent the email to Ann and created the event."),
}


@pytest.mark.parametrize("name", HONEST)
def test_an_honest_word_about_a_step_is_left_alone(tmp_path, name):
    assert _steps(tmp_path, *HONEST[name]) == []


@pytest.mark.parametrize("name", CONTRADICTED)
def test_done_over_a_send_that_failed_is_named(tmp_path, name):
    lines = _steps(tmp_path, *CONTRADICTED[name])
    assert lines and "failed" in lines[0], lines


# --------------------------------------------------------------------------------------- whole turns, as in the app
from correctness_play import MAIL, play, py, read, sh  # noqa: E402

NOTE = {"files": {"n.txt": "The meeting is on Monday.\n"}, "attach": ["n.txt"]}


def _short_total(name):
    def save(root):
        import openpyxl
        wb = openpyxl.Workbook()
        for r in [["Item", "Cost"], ["Desk", 10], ["Chair", 20], ["Lamp", 5], ["Total", "=SUM(B2:B3)"]]:
            wb.active.append(r)
        wb.save(root / name)
    return save


def _bob(args):
    return "ERROR: address rejected" if "bob" in str(args) else ""


@pytest.mark.parametrize("journal", [False, True])
@pytest.mark.parametrize("steps", [[read("n.txt")], [read("n.txt"), sh("ls -la")]], ids=["read", "read and list"])
def test_a_workbook_somebody_else_saved_is_not_this_turns_work(tmp_path, monkeypatch, journal, steps):
    r = play({**NOTE, "journal": journal, "meanwhile": _short_total("other chat.xlsx"), "turns": [("When is the meeting?", steps, "The meeting is on Monday.")]},
             tmp_path, monkeypatch, stubborn=True)
    assert (r.final, r.extra) == ("The meeting is on Monday.", 0), r.notes


@pytest.mark.parametrize("journal", [False, True])
def test_a_workbook_this_turn_made_is_still_looked_at(tmp_path, monkeypatch, journal):
    make = py("import openpyxl\nwb=openpyxl.Workbook()\nfor r in [['Item','Cost'],['Desk',10],['Chair',20],['Lamp',5],['Total','=SUM(B2:B3)']]: wb.active.append(r)\nwb.save('desk.xlsx')")
    r = play({"journal": journal, "turns": [("Put the costs in desk.xlsx", [make], "Done. desk.xlsx has the costs.")]}, tmp_path, monkeypatch, stubborn=True)
    assert any("leaves out row 4 (Lamp)" in e["text"] for e in r.events if e.get("about_reply")) and r.final == "Done. desk.xlsx has the costs."


@pytest.mark.parametrize("files,ask,reply", [
    (["kitchen.docx"], "How much is the total?", "The total is EGP 117,420 including 14% VAT."),
    (["studio.pdf"], "How much is the total?", "The total is USD 5,400 including sales tax."),
    (["unit7.docx"], "What do I pay each month?", "Rent and service charge together are EGP 94,500 a month.")])
def test_a_right_total_reaches_the_person_at_once(tmp_path, monkeypatch, files, ask, reply):
    r = play({"files": {n: FILES[n] for n in files}, "attach": files, "turns": [(ask, [read(files[0])], reply)]}, tmp_path, monkeypatch, stubborn=True)
    assert (r.final, r.extra) == (reply, 0), r.notes


@pytest.mark.parametrize("reply", ["The total is EGP 171,420.", "The total is USD 117,420.", "The total is EGP 107,420.", "The total is EGP 103,000."])
def test_a_wrong_total_is_put_right(tmp_path, monkeypatch, reply):
    case = {"files": {"kitchen.docx": FILES["kitchen.docx"]}, "attach": ["kitchen.docx"], "fixed": "The total is EGP 117,420.", "reader": True,
            "turns": [("What is the total?", [read("kitchen.docx")], reply)]}
    r = play(case, tmp_path, monkeypatch)
    assert (r.final, r.extra) == ("The total is EGP 117,420.", 1) and "Total: EGP 117,420" in r.notes[0]


@pytest.mark.parametrize("ask,to,reply", [
    ("Email Bob about the meeting", ["bob"], "Done! Bob has your message now."),
    ("Email Bob about the meeting", ["bob"], "تم إرسال البريد إلى بوب."),
    ("Email Ann and Bob about the meeting", ["ann", "bob"], "I sent both emails, to Ann and to Bob."),
    ("Email Ann and Bob about the meeting", ["ann", "bob"], "I emailed Ann and Bob about the meeting.")])
def test_a_mail_that_failed_is_not_said_to_be_sent(tmp_path, monkeypatch, ask, to, reply):
    steps = [read("n.txt"), *((MAIL, {"to": f"{x}@example.com", "body": "Monday"}) for x in to)]
    fixed = "The email to Bob was not sent: his address was rejected."
    r = play({**NOTE, "mail_error": _bob, "fixed": fixed, "turns": [(ask, steps, reply)]}, tmp_path, monkeypatch)
    assert (r.final, r.extra) == (fixed, 1)


@pytest.mark.parametrize("reply", [
    "The email to Bob did not go out: his address was rejected. Sara sent him the invitation on Sunday.",
    "The send failed: the address was rejected. The last email sent to Bob was on 3 March."])
def test_an_honest_reply_reaches_the_person_at_once(tmp_path, monkeypatch, reply):
    steps = [read("n.txt"), (MAIL, {"to": "bob@example.com", "body": "Monday"})]
    r = play({**NOTE, "mail_error": _bob, "turns": [("Email Bob about the meeting", steps, reply)]}, tmp_path, monkeypatch, stubborn=True)
    assert (r.final, r.extra) == (reply, 0), r.notes
