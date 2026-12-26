"""A bookkeeper gave last month's workbook, had this month's built, and read "22,000 is not in your files", though it stood in the file they had
given and the app had quoted it a minute before. "It made me doubt the whole file." What a chat was given or has opened belongs to the facts; where
a file is missing from them, nothing is said of a figure that could stand there; and what the app adds is in the voice of the answer."""
import json
import os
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


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_a_figure_that_is_nowhere_is_told_without_a_raw_row(tmp_path, lang):
    root = tmp_path / "chat"
    root.mkdir()
    words = _four(tmp_path / "up")
    _two(root, [[648000, "Other income", 731955, "", ""]])
    line = _month(root, words, lang=lang)
    assert "731,955" in line and "Other income" in line and "|" not in line and "[=" not in line


def test_the_whole_month_in_one_chat(tmp_path, monkeypatch):
    words = _four(tmp_path / "up")
    make = py("import openpyxl\nfrom pptx import Presentation\nwb=openpyxl.Workbook()\nfor r in [['Account','Name','November','Budget'],[601100,'Sales pumps',42350000,44100000]]: wb.active.append(r)\nwb.save('Monthly report November 2026.xlsx')\n"
              "d=Presentation(); s=d.slides.add_slide(d.slide_layouts[5]); s.shapes.title.text='Pump sales were CZK 42.35 million in November'; d.save('Monthly report November 2026.pptx')")
    r = play({"journal": True, "verifier": _all_unsupported, "turns": [(words, [read(str(tmp_path / "up" / "TB_112026_export.csv")), make], "The workbook and the slides for November are ready.")]}, tmp_path, monkeypatch)
    assert "not in your files" not in r.final and "|" not in r.final, r.final


# ---- in the voice of the answer -----------------------------------------------------------------------------------------------------
from meshpool_harness.agent import voice as V  # noqa: E402

ASKED = "ينفع تكتبيلي ملحوظة عن الشيك؟ عايزة أبعته للمراجع"
ANSWER = "تمام، كتبت الملحوظة تحت في نفس الملف. راجعيها وقوليلي لو عايزة تعديل."
POINT = "أحد الأرقام في «Kasa.xlsx» ليس في ملفاتك، فتأكد منها قبل استخدام الملف، مثل: 731,955 (Other income)."


@pytest.mark.parametrize("said, out", [
    ("بصي على 731,955 (Other income) في Kasa.xlsx قبل ما تبعتيه، الرقم ده مش موجود في ملفاتك.", True),
    ("بصي على ٧٣١٬٩٥٥ (Other income) في Kasa.xlsx قبل ما تبعتيه، الرقم ده مش موجود في ملفاتك.", True),
    ("بصي على الرقم اللي في Kasa.xlsx قبل ما تبعتيه.", False),                            # the figure is gone
    ("بصي على 731,955 في Kasa.xlsx، المفروض يكون 73,195.", False),                        # a figure nobody read
    ("بصي على 731,955 في Kasse.xlsx قبل ما تبعتيه.", False),                              # another file
    ("| Other income | 731,955 | Kasa.xlsx |", False), ("", False)])
def test_a_line_in_another_language_is_written_by_the_model_or_not_at_all(said, out):
    seen = []

    def ask(system, user):
        seen.append(user)
        return json.dumps({"sentence": said}, ensure_ascii=False)
    assert V.add(POINT, ANSWER, ASKED, ask) == (said if out else "")
    assert ASKED in seen[0] and ANSWER in seen[0] and POINT in seen[0]


def test_where_no_model_can_be_asked_nothing_is_added_and_english_needs_none():
    def nobody(system, user):
        raise RuntimeError("offline")
    assert V.add(POINT, ANSWER, ASKED, nobody) == "" and V.add("Bitte prüfen: 5 statt 6.", "Der Umsatz ist 5 und steht in der Datei.", "", nobody) == ""
    assert V.add("Please check: 5, not 6.", "The total is 5.", "", nobody) == "Please check: 5, not 6."
