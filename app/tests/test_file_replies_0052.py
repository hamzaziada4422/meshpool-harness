"""What a reply about a file says (item QR, 23 December 2026): what the file is and what the person must know or do, never
meshpool's own checks. The bank is the 29 real runs of that day (three models, English and Arabic) with what each should
have said; three of them have a second turn. Beside it, replies in which "check", "test" or a code is the person's own
subject: those stay letter for letter."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from meshpool_harness import filereply as FR
from turn_step import step

BANK = json.loads((Path(__file__).parent / "fixtures" / "file_replies_bank.json").read_text(encoding="utf-8"))
OURS = re.compile(r"(?i)check_\w+|\bmeshpool'?s?\b.{0,20}\bcheck|\bchecks? pass|\bcheck result|\blast check|\bMD (?:check|style|standard)|\[W\d|"
                  r"\bX1[02]\b|\bW2\b|polishing|/Work\b|/Harbourline|\breviewer\b|نتيجة (?:آخر |ل)?(?:لل)?فحص|الفحوصات")


@pytest.mark.parametrize("b", BANK, ids=[b["id"] for b in BANK])
def test_each_real_reply_becomes_what_it_should_have_been(b):
    got = FR.settle(b["reply"], b["drafts"], b["files"], b["root"], b["ask"])
    assert got == b["want"]
    assert not re.sub(r"the integrity checks pass\*?\*?\.", "", got) or not OURS.search(got.replace("showing whether the integrity checks pass", ""))
    assert FR.settle(got, (), b["files"], b["root"], b["ask"]) == got                     # done once, it is done


def test_the_bank_holds_every_run():
    assert len({b["id"].split("#")[0] for b in BANK}) == 29
    assert sum(b["want"] != b["reply"] for b in BANK if b["files"]) >= 14
    assert all(b["want"] == b["reply"] for b in BANK if not b["files"])            # questions, rewrites, zip: not touched


# (what was asked, the files of the turn, the reply)
HARMLESS = [
    ("make a check register for the office account", ["Check register.xlsx"], "The register has 14 checks. Check 1042 to the landlord has not cleared; the last check is 1055, dated 18 December."),
    ("list the bank checks we wrote in March", ["March checks.xlsx"], "All 12 checks passed through the bank by 31 March. The total is $48,210."),
    ("QA checklist for the website launch", ["QA checklist.xlsx"], "The checklist has 24 checks in four groups.\n\n- [P1] Payment page\n- [P2] Contact form\n\n13 of 24 checks pass today; the owner column is empty for you to fill in."),
    ("write a fire safety inspection report", ["Fire inspection.docx"], "The report covers three floors. Check result: 9 of 11 checks pass; the door on floor 2 does not close."),
    ("a spelling test for year 4", ["Spelling test.docx"], "The test has 20 words and an answer sheet. Pass mark: 14 of 20."),
    ("summarise the audit findings in a memo", ["Audit memo.docx"], "The memo opens with the main point: 3 of 40 checks failed, all in petty cash. The reviewer flagged missing receipts in May."),
    ("results of the lab tests as a sheet", ["Lab results.xlsx"], "Sample X12 fails the lead test and W2 passes. 13 of 15 tests pass."),
    ("letter to the bank about a returned cheque", ["Letter.docx"], "The letter asks why cheque 2207 was returned. Last check: please confirm the account number before you send it."),
    ("vehicle inspection sheet", ["Vehicle inspection.xlsx"], "Each van has its own tab. All checks pass for van 3; van 5 needs new tyres."),
    ("background checks policy for new staff", ["Policy.docx"], "The policy says which checks each role needs. All checks pass through HR before the start date."),
    ("write the code review guide for our team", ["Review guide.docx"], "The guide asks the reviewer to say what they found and to run the tests first."),
    ("job description for a quality inspector", ["Job description.docx"], "The inspector signs off the final check and reports what the checker found."),
    ("قائمة فحص السلامة للمستودع", ["قائمة فحص السلامة.docx"], "القائمة فيها 18 بندًا. نتيجة آخر فحص: 16 من 18 بندًا سليمة، والمخرج الخلفي مغلق."),
    ("اختبار لغة عربية للصف الخامس", ["اختبار.docx"], "الاختبار فيه 20 سؤالًا، ودرجة النجاح 10 من 20. جميع الفحوصات اللغوية في السؤال الثالث."),
    ("كشف بالشيكات الصادرة في مارس", ["شيكات مارس.xlsx"], "في الكشف 12 شيكًا، والمجموع 48,210 ريالًا. الشيك رقم 1042 لم يُصرف بعد."),
    ("تقرير تدقيق داخلي", ["تقرير التدقيق.docx"], "التقرير من أربع صفحات. الفحص يبقى مفتوحًا لبند العهدة النقدية."),
    ("Write a one page memo about the office move", ["Memo.docx"], "The memo is one page. Check the date on line 3 before you send it."),
    ("Write a one page memo about the office move", ["Memo.docx"], "I wrote the memo and checked the dates against your calendar: 19 March 2027 is a Friday."),
    ("make a budget for the move", ["Budget.xlsx"], "The budget comes to £64,986. A Checks sheet compares the total with the target, and its flag shows TRUE while they agree."),
    ("make a budget for the move", ["Budget.xlsx"], "Change the yellow cells and the summary and checks update. Cell X12 holds the contingency and W2 the headcount."),
    ("make a budget for the move", ["Budget.xlsx"], "The total in cell D8 is £65,000. I could not recalculate the figures on this computer, so open it in Excel once before you send it."),
    ("make a budget for the move", ["Budget.xlsx"], "The file opens in Excel, but macros must be turned on for the buttons to work."),
    ("turn these notes into a letter", ["Letter.docx"], "The letter is ready. Your notes say \"final check: Tuesday\", so I put Tuesday as the handover day."),
    ("turn these notes into a letter", ["Letter.docx"], "The address is still missing. Tell me the street and I will add it."),
    ("deck for the board", ["Board.pptx"], "The deck has 8 slides. Slide 4 needs the December sales, which are not in your files."),
    ("proposal for Westgate Hospitals", ["Proposal.pptx"], "Six slides. Phase P1 is discovery, P2 is design and P3 is the pilot; P5 is optional."),
    ("translate this contract", ["العقد.docx"], "ترجمت العقد كاملًا. المادة 7 فيها إحالة إلى ملحق غير موجود في الملف الأصلي، فراجعها قبل التوقيع."),
    ("اكتب مذكرة عن الانتقال", ["مذكرة.docx"], "المذكرة صفحة واحدة. تحققت من أن 19 مارس 2027 يوافق يوم جمعة."),
    ("اكتب خطابًا للمالك", ["خطاب.docx"], "الخطاب جاهز، وتركت مكان الاسم والعنوان فارغًا لتملأه أنت."),
    ("Write the report", ["Report.docx"], "The report is 6 pages.\n\n| Part | Pages |\n|---|---|\n| Checks and controls | 2 |\n| Findings | 4 |\n\nThe review of suppliers starts on page 3."),
    ("Write the report", ["Report.docx"], "Two things are open:\n\n- The figure for May is an estimate.\n- Nobody has signed page 2."),
    ("make a training plan", ["Plan.docx"], "The plan has 3 parts. Remaining issues: the room for week 2 and who teaches part 3."),
    ("where is the file?", ["Budget.xlsx"], "It is at /home/sara/Work/Budget.xlsx."),
    ("what did you check in it?", ["Budget.xlsx"], "I checked that the file opens, that the total adds up and that no cell shows an error. All checks pass."),
    ("does the file open properly?", ["Budget.xlsx"], "Yes. The file opens correctly in Excel, and the last check found no problems. Did the check miss something?") ,
    ("memo on the new supplier rules", ["Memo.docx"], "The memo explains that the check failed in May. It says the review found three gaps and the reviewer asked for a new supplier."),
    ("a site plan for the opening", ["Plan.docx"], "Final checks: call the movers, open the shutters and read the meter. Last check: open the file on your phone."),
    ("a site plan for the opening", ["Plan.docx"], "The plan says 9 of 11 checks pass before the doors open, and that all staff read it."),
    ("a site plan for the opening", ["Plan.docx"], "The same plan is at https://example.com/plans/Plan.docx and here: [Plan](/home/sara/Work/Plan.docx)."),
    ("run the tests", [], "13 of 15 tests pass. The two failures are in test_dates.py; check_dates() returns None for a leap day."),
    ("why does the check fail?", [], "The check fails because `total` is compared with a string. All checks pass once line 14 casts it."),
    ("what is a health check endpoint", [], "A health check says whether a service answers. Check result: 200 means healthy."),
    ("review my code", [], "The reviewer's notes say [P2] fix the null case. The check still flags line 40."),
    ("how do I write a check to my landlord", [], "Write the date, the name and the amount. Last check: sign it."),
    ("ما هو الشيك المصدق؟", [], "هو شيك يضمن البنك صرفه. نتيجة الفحص عند البنك تظهر في اليوم نفسه."),
    ("draft a post about our launch", [], "Our launch passed every check on the list, and all 40 checks passed on day one."),
]


@pytest.mark.parametrize("ask,files,reply", HARMLESS)
def test_a_reply_about_the_persons_own_checks_stays_letter_for_letter(ask, files, reply):
    assert FR.settle(reply, (), files, "/home/sara/Work", ask) == reply


def test_there_are_enough_harmless_ones():
    assert len(HARMLESS) >= 40


# --------------------------------------------------------------------------------------------- a real problem is still said
@pytest.mark.parametrize("reply,want", [
    ("The budget is £65,000.\n\nLast check: the total in D8 is wrong.", "The budget is £65,000.\n\nThe total in D8 is wrong."),
    ("The budget is £65,000. [X5] Cells D8 and D9 show an error value.", "The budget is £65,000. Cells D8 and D9 show an error value."),
    ("The memo is one page.\n\nmeshpool's check found that the delivery address is still missing.", "The memo is one page.\n\nThe delivery address is still missing."),
    ("The memo is one page. MD check: a placeholder is left on line 4.", "The memo is one page. A placeholder is left on line 4."),
    ("Remaining check failures:\n\n- **X12 – No checks sheet** – add one.\n- **X5 – Error values** – D8 shows an error.", "- **Error values** – D8 shows an error."),
    ("الميزانية 65 ألفًا. نتيجة آخر فحص للملف: المجموع في D8 غير صحيح.", "الميزانية 65 ألفًا. المجموع في D8 غير صحيح."),
])
def test_a_real_problem_keeps_its_meaning_and_loses_the_label(reply, want):
    assert FR.settle(reply, (), ["Budget.xlsx"], "/x/Work", "make it") == want


def test_a_finished_file_is_never_replaced_by_a_complaint():
    good = "The memo announces the move on 19 March 2027 and lists what staff must pack and when."
    bad = "Remaining issue: MD check still flags \"the answer does not come first\"."
    assert FR.settle(bad, [good], ["Memo.docx"], "/x/Work", "write a memo") == good
    assert FR.settle(bad, [], ["Memo.docx"], "/x/Work", "write a memo") == "Memo.docx is ready."
    assert FR.settle("[W2] لا تبدأ بالقرار.", [], ["مذكرة.docx"], "/x/Work", "اكتب مذكرة عن الانتقال") == "الملف «مذكرة.docx» جاهز."
    assert FR.settle(bad, [bad], ["Memo.docx"], "/x/Work", "write a memo") == "Memo.docx is ready."
    new = "The memo now covers the parking rules too: 12 spaces, first come first served, from Monday 22 March at the new building."
    assert FR.settle(new, [good], ["Memo.docx"], "/x/Work", "write a memo") == new              # a reply of its own stands
    assert FR.settle("", [good], ["Memo.docx"], "/x/Work", "write a memo") == ""


# --------------------------------------------------------------------------------------------- what the app adds itself
def _rep(*fails, file="Budget.xlsx", unchecked=(), error=""):
    return {"files": [{"file": file, "tool": "", "fails": [{"rule": r, "message": m, "scope": "content"} for r, m in fails],
                       "unchecked": list(unchecked), "error": error}]}


def test_only_a_real_problem_is_said_and_in_the_persons_language():
    small = _rep(("X12", "No checks sheet."), ("md:W1", "No title or headings"), ("md:W2", "The answer does not come first"), ("X1", "typed"),
                 ("md:source_missing", "6 inputs"), ("md:review", "Page 1: the tone is stiff. Fix: soften it"))
    assert FR.problems(small) == "" == FR.problems(small, "ar")
    for rule, msg in (("opens", "the file is not a readable Office file"), ("X5", "#REF!"), ("md:W7", "Total does not add up"), ("md:W14", "A letter needs a date")):
        en, ar = FR.problems(_rep((rule, msg))), FR.problems(_rep((rule, msg)), "ar")
        assert "Budget.xlsx" in en and "Budget.xlsx" in ar and not OURS.search(en + ar) and "check" not in en.lower()
        assert re.search(r"[ء-ي]", ar) and not re.search(r"[a-z]{4,}(?<!xlsx)", re.sub(r"Budget.xlsx|Office|Excel", "", ar))
    calc = _rep(unchecked=["formula values: LibreOffice is not installed, so they were not recalculated"])
    assert FR.problems(calc).startswith("I could not recalculate the figures in Budget.xlsx")
    assert FR.problems(calc, "ar", "تعذّر حساب الأرقام على هذا الجهاز.") == ""                           # said already
    assert "LibreOffice" not in FR.problems(calc)
    assert FR.problems(_rep(error="the check could not run (TypeError: x)")) == ""     # a check of ours that broke says nothing about the file (0.0.55)


def test_the_language_is_the_one_the_person_writes_in():
    assert FR.language(["Write a memo about ألدغيت"]) == "en" and FR.language(["اكتب مذكرة Memo.docx"]) == "ar" and FR.language([]) == "en"


# ------------------------------------------------------------------------------- what the model reads: no codes, no reporting
CODES = re.compile(r"\[(?:md:)?[A-Z]{1,3}\d|\b[XPW]\d{1,2}=|\((?:[XPW]\d{1,2})\)|/content|/renderer|\d+ of \d+ checks|\bMD's?\b|\brubric\b|"
                   r"(?i:report (?:the|its|that) last|check result|which check|last check)")


def _book(path, broken=False):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Budget"
    for row in (["Item", "Cost (£)"], ["Movers", 9600], ["Desks", 12000], ["Total", "=B2+B3+500"], ["Share", "=B2/0" if broken else "=B2/B4"]):
        ws.append(row)
    wb.create_sheet("Inputs")["A1"] = "Rate"
    wb.create_sheet("DCF")["A1"] = "WACC"
    wb.save(str(path))
    return path


def test_the_checkers_say_what_is_wrong_and_where_without_codes(tmp_path):
    from engines.forge import findings, tools
    _book(tmp_path / "b.xlsx", broken=True)
    text, bad = tools.check_workbook(str(tmp_path / "b.xlsx"))
    assert not bad and not CODES.search(text), CODES.search(text)
    n = findings.counts(text)
    # still enough to repair it; the 500 typed into the total is an opinion since 0.0.55 and not in the text
    assert n["failed"] >= 1 and "Budget!B5" in text and "#DIV/0!" in text and "contains the number(s)" not in text
    assert "In your reply say what the file is" in text
    from pptx import Presentation
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text, s.placeholders[1].text = "Overview", "word " * 300
    prs.save(str(tmp_path / "d.pptx"))
    text, _ = tools.check_deck(str(tmp_path / "d.pptx"), render=False)
    assert not CODES.search(text) and findings.counts(text)["failed"] >= 1 and "Slide 1" in text and \
        "text overflows" in text                     # what is wrong whoever made it; the 300 words are style (26 Dec 2026)
    from docx import Document
    Document().save(str(tmp_path / "m.docx"))
    text, _ = tools.check_document(str(tmp_path / "m.docx"))
    assert text.startswith("m.docx opens and reads correctly.") and not CODES.search(text) and "check" not in text


def test_the_first_line_of_a_report_is_read_back():
    from engines.forge.findings import counts, plain, report
    fail = lambda **k: dict({"rule": "X5", "status": "fail", "severity": "error", "fix_scope": "content", "message": "Budget!D2: #REF! (X5)"}, **k)  # noqa: E731
    fs = [fail(), fail(rule="P1", fix_scope="renderer", message="Slide 2: two texts lie over each other"), fail(rule="X0", severity="warning", message="a part is missing"),
          fail(rule="X10", message="no unit")]                      # an opinion: not in the report (0.0.55)
    res = {"rules": {"X5": "fail", "P1": "fail", "X0": "warn", "X10": "fail"}, "failures": fs + [fail(status="not_run", unchecked={"what": "x"}, message="Not checked: no program")]}
    text = report(res, fs)
    assert text.splitlines()[0] == "1 thing to put right. 1 from the layout. 1 smaller. 1 not looked at."
    assert counts(text) == {"failed": 2, "smaller": 1, "unseen": 1} and counts("X1=fail") is None and "no unit" not in text
    assert counts(report({"rules": {}, "failures": []}, []))["failed"] == 0
    assert "- Budget!D2: #REF!\n" in text and plain("a.xlsx: [X5] D8 (P20) is wrong", "") == "a.xlsx: D8 (P20) is wrong"


def test_the_note_that_sends_a_file_back_asks_for_the_whole_answer_again():
    from meshpool_harness import office_finish as OF
    rep = _rep(("md:W2", "The answer does not come first. Open with it."), ("md:W1", "No title or headings. Add a title."), file="Memo.docx")
    rep["files"][0]["tool"] = "check_document"
    msg = OF.fix_message(rep)
    assert "- The answer does not come first. Open with it." in msg and "\nMemo.docx:\n" in msg
    assert "write your whole answer again" in msg and "in their language" in msg and not CODES.search(msg)
    from meshpool_harness import capabilities as CAP
    from meshpool_harness.agent import look, review_loop as RL
    for text in (CAP.WORK_RULES, look.TAIL, RL.STALL_NOTE):
        assert not CODES.search(text), text[:80]


def test_an_engines_notes_reach_the_model_without_codes():
    from meshpool_harness.agent.office_jobs import _plain_notes
    notes = ("Built model.xlsx.\nForge workbook rules: X1=pass X2=fail\nRemaining warnings (2):\n- D4 has no unit\n"
             "Built deck.pptx: 5 slides, Checks that did not fully pass: Text fits its box (3 items; the details are in qa.json next to the deck). All checks passed.")
    got = _plain_notes(notes)
    assert "D4 has no unit" in got and "Could still be better: Text fits its box" in got
    assert not CODES.search(got) and "checks" not in got.lower() and "qa.json" not in got


# --------------------------------------------------------------------------------------- a whole turn, live and opened again
WORST = {b["id"]: b for b in BANK}


def _turn(tmp_path, monkeypatch, ask, name, replies, fails):
    """One real turn of the Work agent on written replies: the file is made at the first call, each reply but the last is sent
    back by the office gate, and the points in `fails` are left at the end. Its events go through a real Session."""
    import threading
    import types

    from docx import Document
    from meshpool_harness import office_finish as OF
    from meshpool_harness.agent import core
    from meshpool_harness.ui import agent_api as A
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setattr(A, "SESSIONS", tmp_path / "chats")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_LOOK_REVIEW", "0")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    proj = tmp_path / "Work"
    proj.mkdir()
    seen = []
    monkeypatch.setattr(OF, "check_file", lambda root, rel, *a, **k: {"file": rel, "tool": "check_document", "unchecked": [], "error": "", "light": False,
                                                                      "fails": [OF._fail(r, m) for r, m in fails]})
    a = core.Agent(str(proj), mode="auto", profile="work")
    seq = list(replies)

    def fake(base, key, body, stream):
        seen.append(body)
        if len(seen) == 1:
            d = Document()
            d.add_paragraph("The office moves on 19 March 2027.")
            with step(a):
                d.save(str(proj / name))
        return {"choices": [{"message": {"role": "assistant", "content": seq.pop(0)}, "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    s = A.Session.__new__(A.Session)
    s.workdir, s.id, s.lock = str(proj), "20261223-000000-file", threading.RLock()
    s.changed, s.listeners, s.events, s.queue = threading.Condition(s.lock), [], [], []
    s.agent, s.harness, s.state = a, {"type": "builtin"}, "idle"
    for k, v in dict(_open_deltas=False, _open_thoughts=False, _retry_open=False, _interrupting=None, _turn_id=0, _turn_open=False, _stop_req=False).items():
        setattr(s, k, v)
    monkeypatch.setattr(A.Session, "_deliver_files", lambda self: None)
    monkeypatch.setattr(A.Session, "_persist_soon", lambda self: None)
    s.agent.emit = s.emit
    s.emit({"type": "user", "text": ask})
    final = a.send(ask)
    s._persist()
    disk = [json.loads(x) for x in (A.SESSIONS / s.id / "transcript.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    return a, final, s.events, disk, types.SimpleNamespace(left=seq, bodies=seen)


def _shown(evs):
    """The answer that stands in the chat after these events: the last one, as the page plays them."""
    out = []
    for e in evs:
        if e["type"] == "reply_superseded" and e.get("kind") != "more":
            out = []
        elif e["type"] == "assistant" and not e.get("has_tools") and e.get("text"):
            out.append(e["text"])
        elif e["type"] == "reply_trim" and out:
            out[-1] = e["text"]
    return out


@pytest.mark.parametrize("bid", ["meshpool-fast/ar-memo/1", "meshpool-max/ar-memo/1", "deepseek-v4.1-flash/ar-memo/1", "meshpool-fast/move-memo/1#1",
                                 "deepseek-v4.1-flash/landlord-letter/1", "deepseek-v4.1-flash/move-memo/1#1", "meshpool-max/move-memo/1#1"])
def test_the_worst_replies_through_a_real_turn(tmp_path, monkeypatch, bid):
    b = WORST[bid]
    replies = b["drafts"][:1] + [b["reply"]]
    a, final, live, disk, run = _turn(tmp_path, monkeypatch, b["ask"], b["files"][0], replies + [b["reply"]] * 4,
                                      [("md:W2", "The answer does not come first: the opening neither states the conclusion nor the ask.")])
    sent = [m["content"] for m in a.messages if m.get("role") == "user" and str(m.get("content")).startswith("[meshpool] Before you finish")]
    assert len(sent) == 1 and not CODES.search("".join(sent))         # sent back once
    assert _shown(live) == _shown(disk) == [final]                    # one answer, the same live and opened again
    assert a.messages[-1]["content"] == final                         # and in what the model reads in the next turn
    assert not OURS.search(final) and "does not come first" not in final
    if len(b["drafts"]) < 3:
        assert final == b["want"]


def test_a_real_problem_left_in_the_file_is_said_in_arabic(tmp_path, monkeypatch):
    reply = "المذكرة صفحة واحدة وتعلن الانتقال يوم 19 مارس 2027.\n\nنتيجة آخر فحص للملف: 1 من 1 فحوص تنجح."
    _, final, live, disk, _ = _turn(tmp_path, monkeypatch, "اكتب مذكرة عن انتقال المكتب", "مذكرة.docx", [reply] * 3, [("md:W14", "A memo needs a date and this has none.")])
    assert final == "المذكرة صفحة واحدة وتعلن الانتقال يوم 19 مارس 2027.\n\nما زال جزء من «مذكرة.docx» ناقصًا أو فارغًا."
    assert _shown(live) == _shown(disk) == [final]


def test_a_figure_the_repair_changed_is_not_said_again(tmp_path):
    from meshpool_harness.agent import core
    a = core.Agent(str(tmp_path), mode="auto", profile="work")
    book = {"text": "Total 64,986"}
    import types

    from meshpool_harness import docread, office_finish as OF
    gate = OF.Gate(tmp_path, 0)
    gate.report = {"files": [{"file": "Budget.xlsx", "tool": "", "fails": [], "unchecked": [], "error": ""}]}
    g, mp = {"office_gate": gate}, pytest.MonkeyPatch()
    mp.setattr(docread, "extract", lambda *x, **k: book["text"])
    try:
        a._keep_draft(g, "The budget covers 40 people and comes to £64,986 with the movers as the largest line.")
        assert a._review_closing(g, "Fixed the header row.").startswith("The budget covers 40 people")
        book["text"] = "Total 71,200"
        assert a._review_closing(g, "Fixed the total.") == "Fixed the total."
    finally:
        mp.undo()
    assert types
