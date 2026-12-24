"""Item QR, second review: what a reply tells the person is never lost to the cleaning step. A sentence goes only when it speaks
of a check and every other word in it is one a file is checked with; an earlier reply never speaks for a file that changed."""
from __future__ import annotations

import pytest

import test_file_replies_0052 as T
from meshpool_harness import filereply as FR
from meshpool_harness.agent import core

MEMO, BUDGET = "Write a one page memo about the office move", "make a budget for the move"


def _settle(ask, reply, name="Memo.docx", drafts=()):
    return FR.settle(reply, drafts, [name] if name else [], "/home/sara/Work", ask)


KEPT = [
    # what is in the file, said with "opens", "valid", "loads"
    (MEMO, "The memo opens with the decision: Harlow & Reed moves to Aldgate on 19 March 2027.\n\nIt is one page."),
    (MEMO, "The deck opens with the ask for £12m, then shows the savings by site."),
    (BUDGET, "The workbook opens on the Summary tab, where the total is £64,986."),
    (MEMO, "The quote is £8,400. The document is valid for 30 days."),
    (MEMO, "The document checks out at 850 words, so it fits one page."),
    ("shop guide", "The guide covers both shops.\n\n- It opens at 9:00 on weekdays\n- The deck opens in May\n- Entry is free"),
    (MEMO, "المذكرة صفحة واحدة. الملف يُفتح على الملخص، والمجموع 64,986."),
    # the person's own checks, reviewers and codes, with no word of it in what they asked
    ("make a covenant tab for the bank", "All 6 checks pass in every quarter; the tightest is interest cover at 2.1x in Q3 2027."),
    ("reply to referee comments on my paper", "The reviewer asked for more data on page 3, so I added a paragraph. The reviewer also said the title is long."),
    ("inventory room list", "Each room has its code: [W1] Finance, [W2] Legal, [X10] storage. [W3] is empty until May."),
    ("border customs note", "The note says all containers cleared. 11 of 12 checks passed, and container 7 is held."),
    (BUDGET, "The checks flag any month over budget in red."),
    (BUDGET, "Its checks fail if you delete row 3, so keep that row."),
    (BUDGET, "My check found that two suppliers were counted twice, so I removed one of each."),
    (BUDGET, "The check found £4,200 of duplicate invoices, which I left out of the total."),
    (MEMO, "All checks passed at the border, so the goods arrive on 4 March."),
    (MEMO, "Last check: 17:00, when the movers leave."),
    (MEMO, "Office checks: every Friday, Omar opens the server room."),
    (MEMO, "Final checks:\n\n- The lift works\n- The door opens"),
    (MEMO, "The invitation is one page. The MD review is on Friday at 10:00 in room 4, so I put that in the first line."),
    (MEMO, "Remaining points:\n\n- The check still fails for Aldgate\n- Nobody has booked the lift\n- The deposit of £4,000 is due on Friday"),
    (MEMO, "المذكرة تذكر أن الفحص يبقى قبل الانتقال بيوم."),
    (MEMO, "المذكرة صفحة واحدة. الفحص يبقى مفتوحًا لبند العهدة."),
    # a fault said with "opens"
    (MEMO, "The file opens with a repair message in Word, so save it again from Word."),
    (BUDGET, "The file opens as a blank page in Excel."),
    (BUDGET, "The workbook opens with an error message."),
    (BUDGET, "13 of 15 checks pass; the two that fail mean the balance sheet is £3m out."),
]


@pytest.mark.parametrize("ask,reply", KEPT)
def test_a_sentence_that_tells_the_person_something_stays_letter_for_letter(ask, reply):
    assert _settle(ask, reply) == reply


@pytest.mark.parametrize("reply,want", [
    ("The checker found that row 12 is counted twice, so the total is £4,000 too high.", "Row 12 is counted twice, so the total is £4,000 too high."),
    ("The check found the VAT is left out of the total.", "The VAT is left out of the total."),
    ("meshpool's check says the total in D8 is off by £500.", "The total in D8 is off by £500."),
    ("Last check: the total is £500 too low because row 9 is outside the sum.", "The total is £500 too low because row 9 is outside the sum."),
    ("Last check: 13 of 15 checks pass; the total leaves out row 9.", "The total leaves out row 9."),
    ("check_document says Word cannot open the file.", "Word cannot open the file."),
    ("The checker still flags slide 4: the text runs off the page.", "Slide 4: the text runs off the page."),
    ("The checker still flags that the signature block is empty.", "The signature block is empty."),
    ("I could not recalculate the figures because check_workbook did not run.", "I could not recalculate the figures."),
    ("الفحص لا يزال يظهر أن المجموع أقل بمقدار 500 ريال.", "المجموع أقل بمقدار 500 ريال."),
    ("فحص meshpool وجد أن الصف 12 محسوب مرتين.", "الصف 12 محسوب مرتين."),
    ("check_workbook يقول إن الخلية D8 فيها خطأ.", "الخلية D8 فيها خطأ."),
])
def test_a_fault_loses_who_found_it_and_nothing_else(reply, want):
    lead = "الملف جاهز. " if want[0] > "z" else "The budget is ready.\n\n"
    assert _settle(BUDGET, lead + reply, "Budget.xlsx") == lead + want


@pytest.mark.parametrize("reply", ["13 of 15 meshpool checks passed.", "I ran `check_document` and it came back clean.", "Two checks still fail (X2 and X10).",
                                   "The memo passed validation.", "It scores 9/10 on the MD rubric.", "Rule W2 still fails.", "The file opens and reads correctly, with no errors.",
                                   "The last check: X12 fails.", "اجتاز 13 من أصل 15 فحصًا.", "نجحت جميع الفحوص."])
def test_talk_of_our_checks_alone_still_goes(reply):
    assert _settle(MEMO, "The move is on 19 March. " + reply) == "The move is on 19 March."


def test_each_line_of_a_list_is_judged_by_itself():
    got = _settle(BUDGET, "The workbook is ready.\n\nRemaining issues:\n\n- [X4] The total leaves out row 9\n- The deposit date is not in your notes, so tell me the day\n"
                          "- [X5] D8 shows #REF!\n- [X10] The inputs are not styled", "Budget.xlsx")
    assert got == ("The workbook is ready.\n\nRemaining issues:\n\n- The total leaves out row 9.\n- The deposit date is not in your notes, so tell me the day\n- D8 shows #REF!")


@pytest.mark.parametrize("reply,want", [
    ("The budget is £65,000, all checks pass, and the movers are the largest line.", "The budget is £65,000, and the movers are the largest line."),
    ("المذكرة صفحة واحدة، ونجحت جميع الفحوص، وفيها ثلاث نقاط.", "المذكرة صفحة واحدة، وفيها ثلاث نقاط."),
    ("Ready.\n\n### Check results\n\n- The file opens and reads correctly\n- No errors\n\n### To fill in\n\n- The deposit", "Ready.\n\n### To fill in\n\n- The deposit"),
])
def test_only_the_part_about_our_checks_goes(reply, want):
    assert _settle(BUDGET, reply) == want


@pytest.mark.parametrize("ask", ["did you check it?", "Did you check the numbers", "did you check it?\nThanks, Sara", "tell me what you checked", "how many checks passed",
                                 "list everything you verified", "are you sure it opens? my boss had trouble. let me know", "is it valid? I need to send it today",
                                 "write the memo\nand run your checks again, tell me the result", "هل فحصته؟", "ماذا فحصت", "شغّل الفحص مرة أخرى"])
def test_who_asks_about_the_checks_gets_the_whole_answer(ask):
    reply = "I ran them again. The file opens, no cell shows an error and 13 of 15 checks pass. All checks pass now."
    assert _settle(ask, reply) == reply
    assert _settle(["make a memo", ask], reply) == reply and _settle([ask, "make a memo about parking"], reply) != reply       # this turn's ask, not an old one


def test_an_ordinary_ask_is_not_a_question_about_the_checks():
    for ask in ("Can you write a memo about the move?", "is it possible to get a one page memo?", "هل يمكنك كتابة مذكرة؟", "Write the report and list the owners"):
        assert not FR._asked_for(ask), ask


# ------------------------------------------------------------------------------------------- an earlier reply and a changed file
D = "The memo announces the move to Aldgate on 19 March and lists what each person must pack and when."


@pytest.mark.parametrize("draft,then,now,last,want", [
    (D, "The office moves to Aldgate on 19 March", "The office moves to Aldgate on 12 March", "Corrected the date in the memo to 12 March.", "Corrected the date in the memo to 12 March."),
    (D, "The office moves to Aldgate on 19 March", "The office moves to Aldgate on 12 March", "I put the opening line first.", "I put the opening line first."),
    ("The memo says Sara Haddad runs the move, and that 24 desks go to the new office in one trip.", "Contact Sara Haddad. 24 desks.", "Contact Omar Aziz. 40 desks.",
     "I fixed the name: Omar Aziz runs the move, with 40 desks.", "I fixed the name: Omar Aziz runs the move, with 40 desks."),
    ("The memo announces the move and lists what each person must pack. Replace the [address] placeholder before you send it.", "Address: [address]", "Address: 12 Leman Street",
     "I filled in the address from your notes, 12 Leman Street.",
     "The memo announces the move and lists what each person must pack.\n\nI filled in the address from your notes, 12 Leman Street."),
    ("The memo recommends staying in Farringdon and gives the three reasons with the cost of each option.", "", "", "I changed the recommended option to Aldgate because Farringdon was over budget.",
     "I changed the recommended option to Aldgate because Farringdon was over budget."),
    (D + " Replace the names in brackets before you send it.", "", "", "Corrected the date to 12 March.", "Corrected the date to 12 March.\n\nReplace the names in brackets before you send it."),
    ("The deck has 9 slides: the case for the move, three options with costs, and the ask on slide 9.", "", "", "I shortened it to 6 slides and moved the ask to the front.",
     "I shortened it to 6 slides and moved the ask to the front."),
    ("المذكرة تقول إن سارة حداد تدير الانتقال، وفيها قائمة بما يجهزه كل موظف.", "تدير سارة حداد الانتقال", "يدير عمر عزيز الانتقال", "صحّحت الاسم في المذكرة: عمر عزيز.", "صحّحت الاسم في المذكرة: عمر عزيز."),
    ("The offer letter gives the pay, a start date of 1 March and the notice period, on one page.", "", "", "The start date is now 1 April.", "The start date is now 1 April."),
    ("The budget comes to £64,986. The largest line is the movers. Fill in the yellow cells before you send it.", "", "", "I corrected the total to £71,200.",
     "I corrected the total to £71,200.\n\nFill in the yellow cells before you send it."),
    # only the layout was put right: the reply of the good round stands
    (D, "The office moves to Aldgate on 19 March", "To Aldgate on 19 March the office moves", "Fixed the internal paragraph-border ordering.", D),
    (D, "The office moves to Aldgate on 19 March", "The office moves to Aldgate on 19 March", "I moved the decision to the front.", D),
])
def test_an_earlier_reply_never_says_what_the_file_no_longer_says(draft, then, now, last, want):
    assert FR.settle(last, [(draft, FR.facts(then) if then else set())], ["Memo.docx"], "/w/Work", MEMO, now=FR.facts(now) if now else set()) == want


# --------------------------------------------------------------------------------------------------------------- real turns
@pytest.mark.parametrize("name,ask,reply,want", [
    ("Memo.docx", MEMO, KEPT[0][1], KEPT[0][1]),
    ("Budget.docx", "make a budget note", "The budget note is ready.\n\nThe checker found that row 12 is counted twice, so the total is £4,000 too high.",
     "The budget note is ready.\n\nRow 12 is counted twice, so the total is £4,000 too high."),
    ("مذكرة.docx", "اكتب مذكرة عن انتقال المكتب", "المذكرة جاهزة. الفحص لا يزال يظهر أن المجموع أقل بمقدار 500 ريال.", "المذكرة جاهزة. المجموع أقل بمقدار 500 ريال."),
    ("Memo.docx", "write the memo\nand run your checks again, tell me the result", "I ran them again. 13 of 15 checks pass; the page is a bit long and there is no date.",
     "I ran them again. 13 of 15 checks pass; the page is a bit long and there is no date."),
])
def test_through_a_real_turn_live_and_opened_again(tmp_path, monkeypatch, name, ask, reply, want):
    _, final, live, disk, _ = T._turn(tmp_path, monkeypatch, ask, name, [reply] * 5, [])
    assert final == want and T._shown(live) == T._shown(disk) == [want]


@pytest.mark.parametrize("first,last", [
    (D, "Fixed the date: the move is on 12 March, not 19 March."),
    ("The memo recommends staying in Farringdon and gives the three reasons with the cost of each option.", "I changed the recommended option to Aldgate because Farringdon was over budget."),
])
def test_a_correction_stands_in_a_real_turn(tmp_path, monkeypatch, first, last):
    _, final, live, disk, _ = T._turn(tmp_path, monkeypatch, MEMO, "Memo.docx", [first] + [last] * 5, [("md:W2", "The answer does not come first.")])
    assert final == last and T._shown(live) == T._shown(disk) == [last]


@pytest.mark.parametrize("ask,reply", [
    ("write an email to the team about Friday", "Hi all,\n\nThe MD review is on Friday at 10:00 in room 4. Bring your numbers.\n\nThanks, Sara"),
    ("plan my week", "Monday: client call.\n\n- Tuesday: MD review of the deck\n- Wednesday: send it"),
    ("clinic rota", "The MD check is at 9:00 for new patients. Bring the chart."),
    ("write the rota", "Office checks: Anna on Monday, Omar on Tuesday."),
    ("run the checks again on the budget", "meshpool's checks pass: no errors in the workbook."),
    ("and now?", "meshpool's checks pass: no errors in the workbook."),
])
def test_a_reply_with_no_file_keeps_its_text_and_is_never_empty(tmp_path, monkeypatch, ask, reply):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    a = core.Agent(str(tmp_path), mode="auto", profile="work")
    a._post = lambda *x, **k: ({"choices": [{"message": {"role": "assistant", "content": reply}, "finish_reason": "stop"}], "usage": {}}, False)
    assert a.send(ask) == reply


def test_a_file_of_the_same_name_in_another_folder_keeps_its_path():
    said = "Your old file is at /home/sara/Archive/Memo.docx and the new one is in /home/sara/Work."
    assert _settle(MEMO, said) == said


def test_all_checks_pass_about_the_persons_own_quarters_is_not_our_claim():
    from meshpool_harness.agent import review_loop as RL
    bad = {"tool": "check_workbook", "file": "Covenants.xlsx", "failed": 2}
    said = "All 6 checks pass in every quarter; the tightest is interest cover at 2.1x."
    assert RL.correct_claims(said, bad) == said
    assert RL.correct_claims("The model is ready. All checks pass.", bad) == "The model is ready."
