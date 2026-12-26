"""A bookkeeper gave last month's workbook, had this month's built, and read "22,000 is not in your files", though it stood in the file they had
given and the app had quoted it a minute before. "It made me doubt the whole file." What a chat was given or has opened belongs to the facts; where
a file is missing from them, nothing is said of a figure that could stand there; and what the app adds is in the voice of the answer."""
import json
import os
import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

openpyxl = pytest.importorskip("openpyxl")

from correctness_play import play, py, read, sh  # noqa: E402

from meshpool_harness import attach_notes as AN  # noqa: E402
from meshpool_harness.agent import honesty as H, sources as SRC  # noqa: E402

LAST = [["Tamarisk Packaging, bank reconciliation, October 2026"], ["Item", "Document", "Amount"], ["Bank statement", "", 1306300.5], ["Cheque not yet cashed", "CHQ 20411", -22000]]
THIS = [["Tamarisk Packaging, bank reconciliation, November 2026"], ["Item", "Document", "Amount"], ["Bank statement", "", 1073735.65], ["Note on cheque 20411, amount 22,000.00", "", ""]]


def _book(p, rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    wb.save(p)
    return p


@pytest.fixture
def desk(tmp_path):
    """The chat's folder with this month's workbook in it, and last month's where the app keeps attached files or on the person's computer."""
    (tmp_path / "chat").mkdir()
    (tmp_path / "Documents").mkdir()
    last = _book(tmp_path / "Documents" / "Reconciliation October.xlsx", LAST)
    old = time.time() - 9000
    os.utime(last, (old, old))
    (tmp_path / "chat" / "Bank fees.txt").write_text("Bank fees in November: 1,840.25", encoding="utf-8")
    return tmp_path / "chat", _book(tmp_path / "chat" / "Reconciliation November.xlsx", THIS), last


def _all_unsupported(system, user):
    return json.dumps({"items": [{"id": n, "status": "unsupported"} for n in range(1, 60)]})


def _check(root, this, words=("Do November like October.",), messages=(), **k):
    H.new_turn()
    return H.verify_turn(root, [this], list(messages), "Done.", _all_unsupported, words=list(words), made={str(this.resolve())}, **k)["line"]


def _call(name, args, out="..."):
    return [{"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "function": {"name": name, "arguments": json.dumps(args)}}]}, {"role": "tool", "tool_call_id": "c1", "content": out}]


def test_without_last_months_file_the_figure_is_named(desk):
    assert "22,000" in _check(*desk[:2])


def test_a_file_attached_to_an_earlier_message_belongs_to_the_facts(desk):
    root, this, last = desk
    first = "Do November like October.\n\n\u200b" + AN.note(last.name, str(last), last.read_bytes())
    assert _check(root, this, [first, "Add a note on both cheques."]) == ""


@pytest.mark.parametrize("name, args", [
    ("mcp__meshpool-office__read_document", lambda p: {"path": str(p)}),
    ("shell", lambda p: {"command": ["bash", "-lc", f"python3 - <<'EOF'\nimport openpyxl\nu=\"{p.parent}/\"\nwb=openpyxl.load_workbook(u+\"{p.name}\")\nEOF"]}),
    ("exec_command", lambda p: {"cmd": f"python3 show.py '{p}'"})])
def test_a_file_that_a_step_opened_belongs_to_the_facts_wherever_it_lies(desk, name, args):
    root, this, last = desk
    assert _check(root, this, messages=_call(name, args(last)), since=time.time() - 600) == ""


def test_a_file_the_chat_wrote_itself_is_no_witness_and_no_reason_to_speak(desk):
    root, this, last = desk
    os.utime(last)                                         # written while the chat ran: by the person or by a step, nobody knows
    got = SRC.listed(root, ["Do November like October."], [this], {str(this.resolve())}, opened=SRC.opened(_call("shell", {"command": f"python3 make.py '{last}'"}), root), since=time.time() - 600)
    assert last.name not in [n for n, _ in got.texts] and not got.whole


@pytest.mark.parametrize("how", ["gone", "a picture", "too long"])
def test_a_file_missing_from_the_facts_makes_the_check_silent(desk, how):
    root, this, last = desk
    note = "\n\n\u200b" + AN.note(last.name, str(last), last.read_bytes())
    if how == "gone":
        last.unlink()
    elif how == "a picture":
        (last.parent / "scan.pdf").write_bytes(b"%PDF-1.4\n%%EOF")
        note = "\n\n\u200b" + AN.note("scan.pdf", str(last.parent / "scan.pdf"), b"%PDF-1.4\n%%EOF")
    else:
        (last.parent / "ledger.txt").write_text("\n".join(f"entry {i} of the ledger" for i in range(9000)) + "\ncheque 20411: 22,000.00", encoding="utf-8")
        note = "\n\n\u200b" + AN.note("ledger.txt", str(last.parent / "ledger.txt"), b"x")
    assert _check(root, this, ["Do November like October." + note]) == ""


def test_a_page_read_in_an_earlier_turn_counts(desk):
    root, this, _ = desk
    assert _check(root, this, messages=_call("mcp__meshpool-web__fetch_url", {"url": "https://bank.example.org"}, "Cheque 20411 over 22,000.00 was returned.")) == ""


def test_the_whole_chat_from_the_first_message_to_the_note(tmp_path, monkeypatch):
    """Two turns as in the app: the first opens last month's file on the computer, the second writes the note into this month's."""
    last = _book(tmp_path / "Reconciliation October.xlsx", LAST)
    old = time.time() - 9000
    os.utime(last, (old, old))
    make = py(f"import openpyxl\nwb=openpyxl.Workbook()\nfor r in {THIS[:3]!r}: wb.active.append(r)\nwb.save('Reconciliation November.xlsx')")
    note = py("import openpyxl\nwb=openpyxl.load_workbook('Reconciliation November.xlsx')\nwb.active.append(['Note on cheque 20411, amount 22,000.00'])\nwb.save('Reconciliation November.xlsx')")
    case = {"journal": True, "verifier": _all_unsupported, "turns": [
        (f"Do November like {last}. The bank statement says 1,073,735.65.", [read(str(last)), make], "The November workbook is ready. Cheque 20411 over 22,000.00 is still open."),
        ("Add a note on cheque 20411 to it.", [note], "I added the note on cheque 20411.")]}
    r = play(case, tmp_path, monkeypatch)
    assert "not in your files" not in r.final, r.final


def test_a_long_csv_is_not_called_read_after_its_first_rows(desk):
    root, this, last = desk
    p = last.parent / "ledger.csv"
    p.write_text("entry,amount\n" + "".join(f"{i},{i}\n" for i in range(400)) + "cheque 20411,22000\n", encoding="utf-8")
    assert _check(root, this, ["Do November like October.\n\n\u200b" + AN.note(p.name, str(p), p.read_bytes())]) == ""


def test_a_file_dropped_into_the_chat_long_ago_is_still_known(desk, monkeypatch):
    """Only the last messages of a chat are kept, and a long one is shortened; what was dropped into it stays in its folder."""
    root, this, last = desk
    monkeypatch.setenv("MH_RUNS_DIR", str(root.parent / "runs"))
    up = root.parent / "runs" / "_uploads" / "chat-20261226-040058-0055"
    up.mkdir(parents=True)
    last.rename(up / last.name)
    assert _check(root, this, ["Add a note on both cheques."], kept=SRC.kept("20261226-040058-0055")) == ""


@pytest.mark.parametrize("amount, named", [("22,000.00", False), ("1,284,300.50", False), ("23,417.00", True)])
def test_what_the_model_cannot_place_is_looked_up_in_the_facts_first(desk, amount, named):
    """The model said "unsupported" of three figures: one stands in a cell, one is a cell less another, and one is nowhere."""
    root, this, last = desk
    note = "\n\n\u200b" + AN.note(last.name, str(last), last.read_bytes())
    _book(this, [*THIS[:3], [f"The balance is {amount} after the cheque", "", ""]])
    line = _check(root, this, ["Do November like October." + note])
    assert (amount in line) is named


def test_a_memo_that_the_reader_has_read_is_not_checked_a_second_time(desk, monkeypatch):
    import types
    from meshpool_harness.agent import core
    root, _, last = desk
    memo = root / "Note.txt"
    memo.write_text("The deferred fee is 23,417.00.", encoding="utf-8")
    a = core.Agent(str(root), mode="auto", sessions_dir=str(root.parent / "s"))
    seen = []
    monkeypatch.setattr(H, "verify_turn", lambda r, files, *x, **k: seen.append([Path(f).name for f in files]) or {"line": "", "result": {}, "figures": 0})
    from meshpool_harness.agent import grader as GR
    monkeypatch.setattr(GR, "files_changed", lambda *x: ["Note.txt", "Reconciliation November.xlsx"])
    for read in (True, False):
        a._claims_gate({"msg0": 0, "t0": 0, "office_gate": types.SimpleNamespace(reader={"read": read}, paths=[memo], report={}, note="", lang="en")}, "Done.")
    assert seen == [["Reconciliation November.xlsx"], ["Note.txt", "Reconciliation November.xlsx"]]


# ---- four files given, two built ----------------------------------------------------------------------------------------------------
TRIAL = "Account;Name;Opening;Debit;Credit\n601100;Sales pumps;-441200000;0;42350000\n602000;Service;-40300000;0;4215000\n518100;Freight;9120000;2280;0\n"
MAIL = "From: Ivana <ivana@example.org>\nTo: Petr <petr@example.org>\nSubject: Freight\nContent-Type: text/plain; charset=utf-8\n\nFreight invoice 26-1187 over 1,140 was booked twice in November. I reverse it in December.\n"


def _slides(p, *lines):
    from pptx import Presentation
    deck = Presentation()
    s = deck.slides.add_slide(deck.slide_layouts[5])
    s.shapes.title.text = lines[0]
    s.shapes.add_textbox(0, 0, 6000000, 3000000).text_frame.text = "\n".join(lines[1:])
    deck.save(str(p))


def _four(up):
    up.mkdir(parents=True)
    (up / "TB_112026_export.csv").write_text(TRIAL, encoding="utf-8")
    _book(up / "Budget 2026 v3.xlsx", [["Account", "Name", "November"], [601100, "Sales pumps", 44100000], [602000, "Service", 4400000]])
    _slides(up / "Monthly report October 2026.pptx", "October", "Pump sales were CZK 39.8 million.")
    (up / "Fwd freight.eml").write_text(MAIL, encoding="utf-8")
    old = time.time() - 9000
    for p in up.iterdir():
        os.utime(p, (old, old))
    return "The same report for November, please.\n\nAttached files (in meshpool's attachments for this chat): " + ", ".join(map(str, sorted(up.iterdir())))


def _two(root, extra=()):
    _book(root / "Monthly report November 2026.xlsx", [["Account", "Name", "November", "Budget", "Source"], [601100, "Sales pumps", 42350000, 44100000, "TB_112026_export.csv"],
                                                       [518100, "Freight invoice 26-1187, booked twice: one taken out", 1140, "", "Mail"], *extra])
    _slides(root / "Monthly report November 2026.pptx", "November", "Pump sales were CZK 42.35 million against a budget of 44.1 million.")
    return [root / "Monthly report November 2026.xlsx", root / "Monthly report November 2026.pptx"]


def _month(root, words, **k):
    H.new_turn()
    built = [p for p in root.iterdir() if "November 2026" in p.name]
    return H.verify_turn(root, built, [], "Done.", _all_unsupported, words=[words], made={str(p.resolve()) for p in built}, **k)["line"]


def test_the_first_line_of_the_trial_balance_is_in_the_persons_files(tmp_path):
    root = tmp_path / "chat"
    root.mkdir()
    words = _four(tmp_path / "up")
    _two(root)
    assert _month(root, words) == ""


def test_a_figure_that_is_nowhere_is_told_without_a_raw_row(tmp_path):
    root = tmp_path / "chat"
    root.mkdir()
    words = _four(tmp_path / "up")
    _two(root, [[648000, "Other income", 731955, "", ""]])
    line = _month(root, words)
    assert "731,955" in line and "Other income" in line and "|" not in line and "[=" not in line


def test_the_whole_month_in_one_chat(tmp_path, monkeypatch):
    words = _four(tmp_path / "up")
    make = py("import openpyxl\nfrom pptx import Presentation\nwb=openpyxl.Workbook()\nfor r in [['Account','Name','November','Budget'],[601100,'Sales pumps',42350000,44100000]]: wb.active.append(r)\nwb.save('Monthly report November 2026.xlsx')\n"
              "d=Presentation(); s=d.slides.add_slide(d.slide_layouts[5]); s.shapes.title.text='Pump sales were CZK 42.35 million in November'; d.save('Monthly report November 2026.pptx')")
    r = play({"journal": True, "verifier": _all_unsupported, "turns": [(words, [read(str(tmp_path / "up" / "TB_112026_export.csv")), make], "The workbook and the slides for November are ready.")]}, tmp_path, monkeypatch)
    assert "not in your files" not in r.final and "|" not in r.final, r.final


# ---- an order book given, the bank's form filled in ---------------------------------------------------------------------------------
ORDERS = [["Menuiserie Falvert, orders 2027"], ["Client", "January", "February", "March", "Total"], ["Lycée Orval (cladding)", 0, 48000, 48000, "=SUM(B3:D3)"], ["Town hall", 22500, 0, 31000, "=SUM(B4:D4)"]]


def _form(p, rate_said):
    _book(p, [["Cash plan for the bank"], *([["VAT on purchases", 0.2, rate_said]] if rate_said else []), ["Client", "VAT", "January", "February", "March", "Total"],
              ["Lycée Orval (cladding)", 0.2, 0, 48000, 48000, "=SUM(C4:E4)" if rate_said else "=SUM(C3:E3)"]])


def _reader_of_rows(system, user):
    """What the model said that day: the line that calls the rate an assumption is one, and every row with the rate in it is "unsupported"."""
    figs = re.findall(r"(?m)^\[(\d+)\] (.*)$", user.split("Source documents:")[0])
    return json.dumps({"items": [{"id": int(n), "status": "assumption" if "hypothèse" in line else "unsupported" if "Orval" in line else "sourced"} for n, line in figs]})


@pytest.mark.parametrize("rate_said", ["hypothèse : taux normal", "assumption: the normal rate", ""])
def test_a_row_is_not_called_missing_for_one_of_its_figures(tmp_path, rate_said):
    """48,000 is in the order book. The rate beside it is in no file: with a line that calls it an assumption nothing is said, else it is the
    rate that is named, and never the 48,000, a formula or a row with its bars."""
    root = tmp_path / "chat"
    root.mkdir()
    _book(root / "Orders 2027.xlsx", ORDERS)
    _form(root / "Bank form 2027.xlsx", rate_said)
    H.new_turn()
    form = root / "Bank form 2027.xlsx"
    line = H.verify_turn(root, [form], [], "Voilà.", _reader_of_rows, words=["Fill in the bank's form, please."], made={str(form.resolve())})["line"]
    assert "48" not in line and "|" not in line and "[=" not in line
    assert (line == "") is bool(rate_said) and (rate_said or "0.2 (Lycée Orval (cladding))" in line)


@pytest.mark.parametrize("source, rate, told", [
    ("Bank letter.docx", 0.046, "names Bank letter.docx as the source of"),                      # the letter says 4.1%: it looks checked, and is wrong
    ("Bank letter, page 2", 0.046, "names Bank letter.docx as the source of"),
    ("Bank letter.docx", 0.041, ""), ("assumption, above the Bank letter", 0.046, ""), ("Bank letter plus 0.5% margin", 0.046, ""),
    ("Loans.xlsx, C2", 0.046, "names Loans.xlsx, C2 as the source of"), ("Loans.xlsx, C2", 0.041, ""), ("Loans.xlsx, B2", 0.041, "but that cell says 250,000"),
    ("Loans.xlsx", 0.041, "")])
def test_a_source_counts_only_when_it_gives_the_value(tmp_path, source, rate, told):
    """"Source: bank letter" over a rate the letter does not have is no explanation, for this row or for another one with the same rate."""
    from correctness_play import docx
    root = tmp_path / "chat"
    root.mkdir()
    docx(["Bank Orval, 3 November 2026.", "We lend you 250,000 euros at 4.1% a year."])(root / "Bank letter.docx")
    _book(root / "Loans.xlsx", [["Loan", "Balance", "Rate"], ["Van", 250000, 0.041]])
    plan = _book(root / "Plan.xlsx", [["Item", "Value", "Where from"], ["Loan rate", rate, source], ["Rate in March", rate, ""]])
    H.new_turn()

    def model(system, user):                               # it believes the row that names a source, and not the one without
        figs = re.findall(r"(?m)^\[(\d+)\] (.*)$", user.split("Source documents:")[0])
        return json.dumps({"items": [{"id": int(n), "status": "unsupported" if "March" in line else "assumption" if "assumption" in line else "sourced"} for n, line in figs]})
    line = H.verify_turn(root, [plan], [], "Done.", model, words=["A plan, please."], made={str(plan.resolve())})["line"]
    assert (told in line and "(Loan rate)" in line) if told else "Loan rate" not in line, line
    assert ("not in your files" in line and "Rate in March" in line) is (rate == 0.046 and "assumption" not in source), line


# ---- the note beside the answer, in its voice ----------------------------------------------------------------------------------------
from meshpool_harness.agent import voice as V  # noqa: E402

ASKED = "ينفع تكتبيلي ملحوظة عن الشيك؟ عايزة أبعته للمراجع"
ANSWER = "تمام، كتبت الملحوظة تحت في نفس الملف. راجعيها وقوليلي لو عايزة تعديل."
POINT = "One figure in Kasa.xlsx is not in your files, so make sure of it before you use it, for example 731,955 (Other income)."


@pytest.mark.parametrize("said, out", [
    ("بصي على 731,955 (Other income) في Kasa.xlsx قبل ما تبعتيه، الرقم ده مش موجود في ملفاتك.", True),
    ("بصي على ٧٣١٬٩٥٥ (Other income) في Kasa.xlsx قبل ما تبعتيه، الرقم ده مش موجود في ملفاتك.", True),
    ("بصي على الرقم اللي في Kasa.xlsx قبل ما تبعتيه.", False),                            # the figure is gone
    ("بصي على 731,955 في Kasa.xlsx، المفروض يكون 73,195.", False),                        # a figure nobody read
    ("بصي على 731,955 في Kasse.xlsx قبل ما تبعتيه.", False),                              # another file
    ("| Other income | 731,955 | Kasa.xlsx |", False), ("", False)])
def test_the_note_beside_a_reply_in_another_language_is_written_by_the_model_or_plain(said, out):
    seen = []

    def ask(system, user):
        seen.append(user)
        return json.dumps({"sentence": said}, ensure_ascii=False)
    assert V.say(POINT, ANSWER, ASKED, ask) == (said if out else POINT)
    assert ASKED in seen[0] and ANSWER in seen[0] and POINT in seen[0]


def _nobody(system, user):
    raise RuntimeError("offline")


def test_where_no_model_can_be_asked_the_note_is_the_plain_line_and_english_needs_none():
    assert V.say(POINT, ANSWER, ASKED, _nobody) == POINT
    assert V.say("Please check: 5, not 6.", "Der Umsatz ist 5 und steht in der Datei.", "", _nobody) == "Please check: 5, not 6."
    assert V.say("Please check: 5, not 6.", "The total is 5.", "", _nobody) == "Please check: 5, not 6."


@pytest.mark.parametrize("raw, plain", [
    ("orders.xlsx says \u201c| Lycée Orval | 0.2 | 0 | 48000 [=SUM(C18:H18)] |\u201d, not 47,000.", "orders.xlsx says \u201cLycée Orval, 0.2, 0, 48000\u201d, not 47,000."),
    ("a | b", "a, b"), ("Nothing to change (here).", "Nothing to change (here).")])
def test_no_row_and_no_formula_reaches_the_person_whoever_wrote_the_line(raw, plain):
    assert V.say(raw, "The total is 5.", "", _nobody) == plain


@pytest.mark.parametrize("answer", ["خلصت ملف نوفمبر وحطيته في نفس الفولدر، بصي عليه.", "Le classeur de novembre est prêt, il est dans le même dossier que celui de vos ventes."])
def test_a_wrong_figure_is_never_passed_over_because_of_the_language(tmp_path, monkeypatch, answer):
    """No model writes the sentence here: the reply stays as it is, and meshpool's own note comes after it."""
    words = _four(tmp_path / "up")
    make = py("import openpyxl\nwb=openpyxl.Workbook()\nfor r in [['Account','Name','November'],[601100,'Sales pumps',42350000],[648000,'Other income',731955]]: wb.active.append(r)\nwb.save('Monthly report November 2026.xlsx')")
    r = play({"journal": True, "verifier": _all_unsupported, "turns": [(words, [read(str(tmp_path / "up" / "TB_112026_export.csv")), make], answer)]}, tmp_path, monkeypatch)
    notes = [(i, e["text"]) for i, e in enumerate(r.events) if e.get("type") == "status" and e.get("about_reply")]
    assert r.final.startswith(answer) and "not in your files" not in r.final and len(notes) == 1 and "731,955 (Other income)" in notes[0][1] and "One figure in" in notes[0][1], (r.final, notes)
    assert notes[0][0] > max(i for i, e in enumerate(r.events) if e.get("type") in ("assistant", "reply_trim"))


def test_a_missing_file_keeps_only_nowhere_silent(desk):
    """October is gone: that a figure stands in no file can't be said. That 1,073,735.65 is another figure than the file has, can."""
    from engines.review import claims as C, together as T
    root, this, last = desk
    note = "\n\n\u200b" + AN.note(last.name, str(last), last.read_bytes())
    last.unlink()
    job = T.Job([], "Do November." + note, root, None, "The bank statement says 1,037,735.65, and cheque 9 is 23,417.00.", "en")
    mark = C.GIVEN.set(lambda: C.rests_on(root, ["Do November." + note]))
    try:
        g = C.given(job)
        assert not g.whole
        cell = next(f"{t.id}!{C._cell(r, c)}" for t in g.tables for (r, c), v in t.cells.items() if v == 1073735.65)
        p = {"kind": "claim", "quote": job.reply}
        lost = C.holds(dict(p, figure="23,417.00", at="nowhere", right=""), job)      # neither shown nor refuted: a question, which speaks of no file
        assert isinstance(lost, C.Ask) and "none of the files" not in lost + lost.reader and "nowhere" not in (lost + lost.reader).lower()
        told = C.holds(dict(p, figure="1,037,735.65", at=cell, right="1,073,735.65"), job)
    finally:
        C.GIVEN.reset(mark)
    assert "1,073,735.65" in told and "Reconciliation November.xlsx" in told and not isinstance(told, C.Ask)
