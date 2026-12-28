"""0.0.55, task 1: correct work gets no message from the app, and what is provably wrong gets one.

The real agent in a work chat with a scripted model: no network, no paid call. The checks that run at the end of a turn are
on, as they are for a person (conftest turns some of them off for the other tests)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import app_notes as NOTE  # noqa: E402
from engines.forge import read_through  # noqa: E402
from meshpool_harness.agent import core, keyfigures, left_behind  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.checkpoints import Checkpoints  # noqa: E402

DECK = '''
from pptx import Presentation
from pptx.util import Inches, Pt
p = Presentation()
p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
for title, lines in (("Revenue grew 12.5% to EUR 4,200,000 in 2025", ["Two new regions brought EUR 310,000", "Price brought EUR 157,000"]),
                     ("We value the company at a discount rate of RATE", ["The rate is the cost of capital the board approved", "The lender accepts it"])):
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = title
    s.shapes.title.left, s.shapes.title.top, s.shapes.title.width, s.shapes.title.height = Inches(0.7), Inches(0.5), Inches(11.9), Inches(1.1)
    for r in s.shapes.title.text_frame.paragraphs[0].runs:
        r.font.size = Pt(28)
    b = s.shapes.add_textbox(Inches(0.7), Inches(2), Inches(11.9), Inches(3)).text_frame
    b.word_wrap = True
    for i, t in enumerate(lines):
        q = b.paragraphs[0] if i == 0 else b.add_paragraph()
        r = q.add_run(); r.text = t; r.font.size = Pt(20)
p.save("deck.pptx")
'''
BOOK = '''
from openpyxl import Workbook
from openpyxl.styles import Font
w = Workbook(); s = w.active; s.title = "Model"
for r in (["EUR", "2025", "2026"], ["Revenue", 4200000, "=B2*(1+B5)"], ["Costs", 3100000, "=B3*(1+B5)"], ["Profit", "=B2-B3", "=C2-C3"],
          ["Growth", 0.125], ["Discount rate", RATENUM], ["Value today", None, "=C4/(1+B6)"]):
    s.append(r)
for c in ("B5", "B6"):
    s[c].number_format = "0.0%"
for row in s["B2:C4"]:
    for c in row:
        c.number_format = "#,##0"
s["C7"].number_format = "#,##0"
for c in s[1]:
    c.font = Font(bold=True)
s.column_dimensions["A"].width = 22
s.column_dimensions["B"].width = s.column_dimensions["C"].width = 14
w.save("model.xlsx")
'''
MEMO = '''
from docx import Document
d = Document()
d.add_heading("Valuation memo", 0)
d.add_paragraph("Revenue was EUR 4,200,000 in 2025, up 12.5% on the year before.")
d.add_paragraph("We discount next year's profit at RATE, the cost of capital the board approved.")
d.save("memo.docx")
'''


def _script(text, rate):
    return text.replace("RATENUM", str(rate)).replace("RATE", f"{rate * 100:g}%")


@pytest.fixture()
def chat(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    for k, v in {"MESHPOOL_API_KEY": "test-key-1234", "MESHPOOL_HOME": str(tmp_path / "home"), "MH_OFFICE_FINISH_GATE": "1",
                 "MESHPOOL_MCP": str(tmp_path / "none.json")}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_LOOK_REVIEW", raising=False)
    root = tmp_path / "proj"
    root.mkdir()
    a = Agent(str(root), mode="auto", profile="work")
    a.root_path, a.log, a.events = root, [], []
    trace = a._trace_note
    a._trace_note = lambda kind, text, *k, **kw: (a.log.append((kind, text)), trace(kind, text, *k, **kw))[1]
    a.emit = a.events.append
    a.checkpoint = Checkpoints(str(root), tmp_path / "store", mode="scan")     # as the app gives it (ui/agent_api.py)
    return a


def _turn(a, ask, steps, reply, more=()):
    """One turn: each step is a script the model runs, then its reply. (the app's messages in it, how many model calls).
    The one reading of a new deck's slides counts like any call, and is answered with "nothing found"."""
    n = 0
    for i, s in enumerate(steps):
        (a.root_path / f".step{i}.py").write_text(s, encoding="utf-8")
    seq = [f".step{i}.py" for i in range(len(steps))] + [reply, *more]

    def fake(base, key, body, stream):
        nonlocal n
        n += 1
        if any(m.get("content") == read_through.SYSTEM for m in body["messages"]):
            return {"choices": [{"message": {"role": "assistant", "content": '{"pairs": []}'}, "finish_reason": "stop"}], "usage": {}}, False
        x = seq.pop(0) if len(seq) > 1 else seq[0]
        names = {(t.get("function") or {}).get("name") for t in body.get("tools") or []}
        msg = {"role": "assistant", "content": x}
        if x.startswith(".step"):
            cmd = f'"{sys.executable}" {x}'
            name, args = next((k, v) for k, v in (("exec_command", {"cmd": cmd}), ("shell", {"command": ["bash", "-lc", cmd]}),
                                                  ("bash", {"command": cmd})) if k in names)
            msg = {"role": "assistant", "content": "", "tool_calls": [
                {"id": f"c{n}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    n0 = len(a.messages)
    a.checkpoint.begin_turn(ask)
    a.answer = a.send(ask)
    a.checkpoint.end_turn()
    said = [m["content"] if isinstance(m["content"], str) else m["content"][0]["text"] for m in a.messages[n0:]
            if m.get("role") == "user"]
    return [x for x in said if x.startswith("[meshpool]")], n


def _three(a):
    return _turn(a, "Make a small valuation model, a two-slide deck and a memo", [_script(x, 0.08) for x in (BOOK, DECK, MEMO)],
                 "I made model.xlsx, deck.pptx and memo.docx. The discount rate is 8% in all three.")


# ---------------------------------------------------------------- correct work gets no message at all
@pytest.mark.parametrize("ask,script,reply", [
    ("Make a two-slide deck on our revenue and valuation", DECK, "The deck is in deck.pptx: two slides."),
    ("Make a small valuation workbook", BOOK, "The model is in model.xlsx, with the discount rate in B6."),
    ("Write a short memo on the valuation", MEMO, "The memo is in memo.docx."),
])
def test_correct_work_gets_no_message(chat, ask, script, reply):
    got, n = _turn(chat, ask, [_script(script, 0.08)], reply)
    assert got == [] and n == 2 + (script == DECK), (n, got)     # a new deck is read once, a workbook and a memo never
    assert chat.answer.strip() == reply
    assert len([p for p in chat.root_path.iterdir() if p.suffix in (".pptx", ".xlsx", ".docx")]) == 1


def test_a_new_deck_its_writer_never_looked_at_comes_back_once(chat, tmp_path):
    """In the app's own mode the turn knows which files a script wrote (the fixture above scans only at the end)."""
    from engines.forge.common import find_soffice
    if not find_soffice():
        pytest.skip("LibreOffice is not available here")
    chat.checkpoint = Checkpoints(str(chat.root_path), tmp_path / "journal", mode="journal")
    reply = "The deck is in deck.pptx: two slides."
    got, n = _turn(chat, "Make a two-slide deck on our revenue and valuation", [_script(DECK, 0.08)], reply)
    assert len(got) == 1 and n == 4, (n, got)
    assert "Look at each page you wrote" in got[0] and "page 1 of 2, page 2 of 2" in got[0]
    assert chat.answer.startswith(reply)


def test_an_empty_reply_after_the_look_leaves_the_answer_standing(chat, tmp_path):
    from engines.forge.common import find_soffice
    if not find_soffice():
        pytest.skip("LibreOffice is not available here")
    chat.checkpoint = Checkpoints(str(chat.root_path), tmp_path / "journal", mode="journal")
    reply = "The deck is in deck.pptx: two slides."
    got, _ = _turn(chat, "Make a two-slide deck on our revenue and valuation", [_script(DECK, 0.08)], reply, ["", ""])
    assert len(got) == 1 and chat.answer.startswith(reply)
    assert not [e for e in chat.events if e.get("type") == "error"]


def test_an_empty_reply_after_a_repair_is_still_an_error(chat, tmp_path):
    """The file changed after the answer: the old answer may no longer be true, so it does not stand in."""
    from engines.forge.common import find_soffice
    if not find_soffice():
        pytest.skip("LibreOffice is not available here")
    chat.checkpoint = Checkpoints(str(chat.root_path), tmp_path / "journal", mode="journal")
    (chat.root_path / ".step9.py").write_text("open('deck.pptx', 'wb').write(b'corrupt')", encoding="utf-8")
    reply = "The deck is in deck.pptx: two slides."
    _turn(chat, "Make a two-slide deck on our revenue and valuation", [_script(DECK, 0.08)], reply, [".step9.py", "", "", "", ""])
    assert not chat.answer.startswith(reply) and [e for e in chat.events if e.get("type") == "error"]


def test_a_correct_follow_up_gets_no_message(chat):
    assert _three(chat)[0] == []
    got, n = _turn(chat, "use 9% instead", [_script(x, 0.09) for x in (BOOK, DECK, MEMO)], "All three files use 9% now.")
    assert got == [] and n == 4, got


# ---------------------------------------------------------------- trouble 1: "use 9% instead" after three files
def test_files_left_at_the_old_figure_go_back_once_and_the_person_is_told(chat):
    _three(chat)
    got, n = _turn(chat, "use 9% instead", [_script(BOOK, 0.09)],
                   "I changed the discount rate from 8% to 9%.", ["The deck and the memo stay as they are."])
    assert len(got) == 1, got
    assert "deck.pptx shows 8%" in got[0] and "memo.docx shows 8%" in got[0] and "model.xlsx has 9% now" in got[0]
    # the model left them all the same: the person is told which, in one plain sentence each
    assert "deck.pptx still shows 8%, not 9%." in chat.answer and "memo.docx still shows 8%, not 9%." in chat.answer


def test_a_photo_figure_still_in_dispute_reaches_the_screen(chat):
    """The line was put on the answer kept in the log and never sent to the chat: the person saw no warning (27 Dec 2026)."""
    book = ('from openpyxl import Workbook\nw = Workbook(); s = w.active; s.title = "Spread"\n'
            's.append(["EGP thousand", 2025]); s.append(["Cash", 32905]); s["B2"].number_format = "#,##0"\n'
            's.column_dimensions["A"].width = 22\nw.save("spread.xlsx")\n')
    ask = "Put the cash into a workbook\n\n\u200b[Text in the attached image p1.jpg (OCR)]\nCash 33,905"
    got, _ = _turn(chat, ask, [book], "The cash is in spread.xlsx.", ["The cash is in spread.xlsx."])
    assert len(got) == 1 and "proves nothing" in got[0], got
    line = "Cash (B2) in spread.xlsx: the file has 32,905, and the app's own reading of the picture is 33,905."
    [shown] = [e for e in chat.events if e.get("type") == "reply_trim" and line in e.get("note", "")]
    assert shown["text"] == chat.answer and chat.answer.count(line) == 1 and line in chat.messages[-1]["content"]


def test_a_reply_that_names_what_it_left_is_enough(chat):
    _three(chat)
    got, _ = _turn(chat, "use 9% instead, in the model only", [_script(BOOK, 0.09)],
                   "The model uses 9% now.\n\ndeck.pptx and memo.docx still say 8%.")
    assert got == [] and "still shows" not in chat.answer


def test_what_does_not_count_as_a_changed_figure(tmp_path):
    from docx import Document

    def doc(name, *lines):
        d = Document()
        for x in lines:
            d.add_paragraph(x)
        d.save(str(tmp_path / name))
        return tmp_path / name
    a = doc("a.docx", "The rate is 8%.", "Sales were 1,200 in 2025.")
    assert left_behind.changed(a, doc("b.docx", "The rate is 9%.", "Sales were 1,200 in 2025.")) == [(0.08, 0.09)]
    assert left_behind.changed(a, doc("c.docx", "Sales were 1,200 in 2025.")) == []            # a line taken out
    assert left_behind.changed(a, doc("d.docx", "The rate is 9%.", "It was 8% before.")) == []    # the old one still stands
    assert left_behind.changed(doc("e.docx", "Le taux est de 8,5 %."), doc("f.docx", "Le taux est de 9 %.")) == [(0.085, 0.09)]


# ---------------------------------------------------------------- trouble 3: a right answer in French or Arabic figures
@pytest.mark.parametrize("ask,reply", [
    ("Quel est le chiffre d'affaires et le taux d'actualisation ?",
     "Le chiffre d'affaires 2025 est de 4\u202f200\u202f000 €, en hausse de 12,5 %. Le bénéfice est de 1 100 000 €."),
    ("ما هي إيرادات الشركة وما هو معدل الخصم؟",
     "بلغت الإيرادات ٤٬٢٠٠٬٠٠٠ يورو في ٢٠٢٥ بزيادة ١٢٫٥٪، والربح ١٬١٠٠٬٠٠٠ يورو."),
])
def test_a_right_answer_in_another_number_format_is_not_called_wrong(chat, ask, reply):
    _turn(chat, "Make a small valuation workbook", [_script(BOOK, 0.08)], "The model is in model.xlsx.")
    got, n = _turn(chat, ask, [], reply)
    assert got == [] and n == 1, got
    assert chat.answer.strip() == reply


@pytest.mark.parametrize("reply", ["Le WACC est de 8,5 % et le TRI (IRR) de 21,3 %.", "WACC: ٨٫٥٪, IRR ٢١٫٣٪", "The WACC is 8.5% and the IRR is 21.3%."])
def test_a_key_figure_is_read_in_the_persons_own_number_format(reply):
    figs = [{"key": "wacc", "label": "WACC", "sheet": "DCF", "cells": [["B5", 0.085]], "rank": 0},
            {"key": "irr", "label": "IRR", "sheet": "DCF", "cells": [["B6", 0.213]], "rank": 0}]
    bad, _ = keyfigures.check(keyfigures.claims(reply), figs)
    assert bad == [], bad


# ---------------------------------------------------------------- trouble 5: a small question in a chat full of files
def test_a_small_question_gets_its_answer_and_nothing_else(chat):
    _three(chat)
    before = {p.name: p.stat().st_mtime_ns for p in chat.root_path.iterdir()}
    chat.events.clear()
    got, n = _turn(chat, "Which discount rate did we use?", [], "8%, in all three files.")
    assert got == [] and n == 1 and chat.answer.strip() == "8%, in all three files."
    assert {p.name: p.stat().st_mtime_ns for p in chat.root_path.iterdir()} == before
    assert not [e for e in chat.events if e.get("type") in ("review_round", "receipt", "look")], chat.events


# ---------------------------------------------------------------- the one door
def test_the_faults_of_a_turn_go_back_in_one_message(chat):
    broken = _script(BOOK, 0.08).replace('"=C4/(1+B6)"', '"=C4/(B9)"')
    got, n = _turn(chat, "Make a small valuation workbook and a memo", [broken],
                   "I made model.xlsx and saved the memo as memo.docx.", ["I could not make the memo."])
    assert got and "memo.docx" in got[0] and "C7" in got[0], got       # the missing file and the broken cell, together
    assert len(got) <= 2 and all("memo.docx" not in x for x in got[1:])


def test_an_opinion_is_only_in_the_log(chat):
    assert NOTE.note(chat, NOTE.OPINION, "style", "The title could be shorter.") == ""
    assert NOTE.under(chat, NOTE.OPINION, "style", "x") == "" and not NOTE.send(chat, NOTE.OPINION, "style", "x")
    assert ("app_note", "opinion | style | The title could be shorter.") in chat.log
    assert NOTE.note(chat, NOTE.FAULT, "file", "[meshpool] a.docx is not there.") == "[meshpool] a.docx is not there."
    with pytest.raises(ValueError):
        NOTE.note(chat, "maybe", "x", "y")


def test_a_work_chat_never_shows_a_command_under_the_reply(chat):
    """The person read "`python3 -c 'import subprocess...` passed (2 commands after the last change)" under a memo."""
    _turn(chat, "Write a short memo on the valuation", [_script(MEMO, 0.08), "print('looked at it')"], "The memo is in memo.docx.")
    line = chat.receipt()
    assert "memo.docx" in line and "`" not in line and "command" not in line and "python" not in line, line


# ---------- what the person reads under a reply, and what check_workbook says (a buyout and a budget case, 27 Dec 2026)
def _buyout(path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Deal"
    for r in (["Sources and uses (SEK m)", "FY26", "FY27"], ["Price", 2350, 2350], ["Fees", 40, 40], ["Total uses", "=B2+B3", "=C2+C3"],
              ["Senior loan", 700, 700], ["Sponsor equity (plug)", "=B4-B5", "=C4-C5"], ["Total sources", "=B5+B6", "=C5+C6"],
              ["Stated EBITDA (tie-out)", 114.6, 120.1], ["Exit multiple", 14, 14]):
        ws.append(r)
    c = wb.create_sheet("Checks")
    for r in (["Check", "Result"], ["Sources equal uses", '=IF(ABS(Deal!B7-Deal!B4)<0.01,"OK","CHECK")'], ["Price covers the loan", "=Deal!B2>=Deal!B5-0.00001"]):
        c.append(r)
    wb.save(path)


def test_a_right_buyout_model_gets_no_remark(tmp_path):
    from engines.forge import tools
    from meshpool_harness import checks as CK
    _buyout(tmp_path / "model.xlsx")
    CK.begin("buyout")
    try:
        said = tools.check_workbook(str(tmp_path / "model.xlsx"))[0]
        assert said == "Nothing to put right.", said          # no plug, no 1e-05, no tie-out that "is 114.6, not 0", no unit
        sm = CK.summary("buyout")
        assert "look at" not in sm["line"] and not sm["failed"] and not sm["details"], sm
        assert "did not pass" not in " ".join(CK.footer("", sm))
    finally:
        CK.end("buyout")


def test_a_check_of_ours_that_broke_says_nothing_technical(tmp_path):
    from meshpool_harness import checks as CK, filereply, office_finish as OF
    rep = {"files": [{"file": "a.xlsx", "tool": "check_workbook", "fails": [], "unchecked": [],
                      "error": "the check could not run (IndexError: string index out of range)"}]}
    CK.begin("broke")
    try:
        CK.passed("office_structure", "the file opens and reads correctly", None, "a.xlsx")
        OF.to_footer(rep)
        sm = CK.summary("broke")
        short, full = CK.footer("", sm)
        said = " ".join([short, full, sm["line"], *sm["details"], filereply.problems(rep)])
        assert "IndexError" not in said and "could not run" not in said and "all good" not in said, said
        assert "Not checked: some points in a.xlsx." in full
    finally:
        CK.end("broke")


@pytest.mark.parametrize("cell, formula, wrong", [("D3", "=Inputs!B2*Inputs!B3", False), ("D4", "=D3+Inputs!B2", False), ("D4", "=D3+25", True), ("D5", "=D2+Inputs!B2", True)])
def test_a_cost_of_one_year_is_no_slip_in_the_row(tmp_path, cell, formula, wrong):
    """A credit model with a tank inspection in 2029 only was told to use the same formula in every year (27 Dec 2026)."""
    from openpyxl import Workbook

    from engines.sheets import shake
    wb = Workbook()
    i, m = wb.active, wb.create_sheet("Model")
    i.title = "Inputs"
    for r in (("Item", "Value"), ("Wagons", 12), ("Inspection each", 9), ("Rent", 100)):
        i.append(r)
    m.append(["EUR k", "2027", "2028", "2029", "2030", "2031"])
    m.append(["Rent"] + ["=Inputs!$B$4"] * 5)
    m.append(["Tank inspection"] + ["=0"] * 5)
    m.append(["Spending"] + [f"={c}3" for c in "BCDEF"])
    m.append(["Cash after spending"] + [f"={c}2-{c}4" for c in "BCDEF"])
    m[cell] = formula
    wb.save(tmp_path / "m.xlsx")
    odd = [f for f in shake.check(str(tmp_path / "m.xlsx"))[0] if f["rule"] == "odd_one"]
    assert bool(odd) is wrong, odd


@pytest.mark.parametrize("formula, tie", [
    ('=IF(ABS(Model!B2-Model!B3)<0.01,"PASS","FAIL")', True), ("=Model!B2=Model!B3", True), ('=IF(ROUND(Model!B2-Model!B3,0)=0,"OK","CHECK")', True),
    ('=IF(ABS(Model!B4)<0.5,"OK","CHECK")', True), ('=IF(B9,"OK","CHECK")', True),
    ('=IF(Model!B4>=0,"PASS","FAIL")', False), ("=Model!B2<=Model!B3", False), ('=IF(ABS(Model!B2/Model!B3-1)<0.1,"OK","CHECK")', False),
    ('=IF(B8="PASS","OK","FAIL")', False)])
def test_a_limit_that_is_missed_is_a_result_and_a_total_that_does_not_tie_is_a_fault(formula, tie):
    """A merger model that showed its price fails a test of value was told its figures do not tie (27 Dec 2026)."""
    from openpyxl import Workbook

    from engines.sheets.graph import ties
    wb = Workbook()
    m, c = wb.active, wb.create_sheet("Checks")
    m.title = "Model"
    m["B2"], m["B3"], m["B4"], c["B9"] = 100, 90, "=B2-B3", "=Model!B2=Model!B3"
    assert ties(wb, formula, "Checks") is tie


def test_a_growth_rate_on_the_checks_tab_is_no_check_that_checks_nothing(tmp_path):
    """=B4/B5-1 beside figures typed from the files stood under a reply as a thing to look at (27 Dec 2026)."""
    from openpyxl import Workbook

    from meshpool_harness import office_finish as OF
    wb = Workbook()
    wb.active.title = "Model"
    wb["Model"].append(["Revenue (SEK m)", 345])
    c = wb.create_sheet("Checks")
    for r in (["Figures from the files", None], ["ARR, Oct 2026 (SEK m)", 345], ["ARR, Oct 2025 (SEK m)", 303], ["Growth (%)", "=B2/B3-1"]):
        c.append(r)
    wb.save(tmp_path / "m.xlsx")
    got = OF.review(tmp_path, 0, render=False)["files"][0]
    assert not got["fails"] and any("only reads typed values" in x["message"] for x in got["opinions"]), got


def test_a_broken_cell_is_named_by_one_check_only(tmp_path):
    from openpyxl import Workbook

    from meshpool_harness import office_finish as OF
    w = Workbook()
    for r in (["EUR", 2025, 2026], ["Revenue", 420, 430], ["Costs", 300, 310], ["Profit", "=B2-B3", "=C2-C3"], ["Value", "=B4/B9", "=C4/B9"]):
        w.active.append(r)
    w.active.title = "Model"
    w.save(tmp_path / "m.xlsx")
    fails = OF.review(tmp_path, 0, render=False)["files"][0]["fails"]
    assert [x["rule"] for x in fails if "#DIV/0!" in x["message"]] == ["X5"], fails


def test_the_name_of_an_attached_file_asks_for_nothing(tmp_path):
    """27 Dec 2026: a letter dated 3 December and a model were sent back because a price list was called "... 4 Dec.xlsx"."""
    from docx import Document
    from engines.review import asked_for
    d = Document()
    for line in ("Dear chair,", "The draft terms of 3 December offer 0.42 new shares and 1.80 in cash for each share.", "Yours sincerely"):
        d.add_paragraph(line)
    d.save(tmp_path / "Letter.docx")
    ask = "Write the letter to the chair about the draft terms."
    sent = ask + "\n\nAttached files (in meshpool's attachments for this chat): /home/x/up/Market data 4 Dec.xlsx, /home/x/up/Terms.docx"
    assert not asked_for.check(tmp_path / "Letter.docx", sent)
    assert asked_for.check(tmp_path / "Letter.docx", ask + " It must say the terms are of 4 December.")         # their own date still counts
