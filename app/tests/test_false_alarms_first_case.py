"""False alarms and slips of the app's own checks, met while an agent was the model in one whole case (25 December,
docs/plan/finance/found.md, first table). Every test plants a real fault beside the false one: the check may not go blind."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ---- row 3: a decision to buy a machine is not a takeover ------------------------------------------------------------
# No pattern can tell "buy Tarnow Clay plc" from "buy the second kiln" in every language: the model that reads the request for the plan of the
# deck says it in one field, and the demands of a takeover hang on that field. These tests held the pattern before; now they hold the field.
def _plan(brief, **more):
    from engines.forge import intent as IN
    got = {"question": "Should the board say yes to this purchase now?", "must_answer": ["What does it cost?", "What does it bring?"], "kind": "decision", **more}
    return IN.read(lambda system, user, n: got if '"takeover"' in system else {}, brief)


# Whether a slide deals with the price or the seller was looked for in English words, and three good decks of a new set of twenty were stopped.
# That is the reader's question now: code gives it who buys what, and the list.
def _deck_and_run(tmp_path, field, name="Tarnow.pptx", titles=("Buy Tarnow at \u20ac40m", "Four of our rivals buy from Tarnow")):
    """A deck in the person's folder and the run of the slides engine that made it, with its plan."""
    import json

    from pptx import Presentation
    prs = Presentation()
    for t in titles:
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = t
    prs.save(deck := tmp_path / name)
    run = tmp_path / "jobs" / "1-slides-a"
    run.mkdir(parents=True)
    (run / "delivered.json").write_text(json.dumps({"files": [str(deck)]}))
    (run / "intent.json").write_text(json.dumps(_plan("Should Kelda acquire Tarnow?", **field)))
    return deck, tmp_path / "jobs"


def _read_with(answer, deck, jobs):
    import json

    from engines.review import together as T
    seen = []

    def ask(system, user):
        seen.append(system + user)
        return json.dumps({"problems": answer})
    got = T.read(ask, [deck], "Should Kelda acquire Tarnow?", deck.parent, jobs=jobs)
    return got, seen[0]


@pytest.mark.parametrize("field", [{}, {"takeover": None}, {"takeover": {}}, {"takeover": {"buyer": "Kelda", "company": " "}}, {"takeover": "yes"}])
def test_without_a_whole_company_in_the_plan_nothing_of_a_takeover_is_asked(tmp_path, field):
    deck, jobs = _deck_and_run(tmp_path, field)
    got, asked = _read_with([{"kind": "part", "file": deck.name, "quote": "", "against": "5", "fix": "Say who sells."}], deck, jobs)
    assert got == {} and "[takeover]" not in asked


@pytest.mark.parametrize("company", ["Tarnow Clay plc", "\u062a\u0627\u0631\u0646\u0648"])
def test_the_reader_is_asked_what_a_buyers_committee_needs_and_no_slide_deals_with(tmp_path, company):
    from engines.forge import intent as IN
    deck, jobs = _deck_and_run(tmp_path, {"takeover": {"buyer": "", "company": company}})
    deal = IN.takeover({"takeover": {"buyer": "", "company": company}})
    assert deal == {"buyer": "the buyer", "company": company} and company in IN.takeover_block(deal)
    answer = [{"kind": "part", "file": deck.name, "quote": "", "against": "(5) who sells", "fix": "Say who sells and who approves."},
              {"kind": "part", "file": deck.name, "quote": "Buy Tarnow at \u20ac40m", "against": 7, "fix": "Add what similar companies were sold for."},
              {"kind": "part", "file": deck.name, "quote": "", "against": "12", "fix": "Add a page on the weather."},             # not on the list
              {"kind": "part", "file": "Other.pptx", "quote": "", "against": "3", "fix": "Say what it does to earnings."}]
    got, asked = _read_with(answer, deck, jobs)
    assert company in asked and "[takeover]" in asked and deck.name in asked
    assert [x["rule"] for x in got[deck]] == ["together:part"] * 2
    assert "who sells the company" in got[deck][0]["message"] and "similar companies" in got[deck][1]["message"]


def test_a_missing_part_that_was_added_is_no_longer_open(tmp_path):
    from pptx import Presentation

    from engines.review import together as T
    deck, jobs = _deck_and_run(tmp_path, {"takeover": {"buyer": "Kelda", "company": "Tarnow"}})
    got, _ = _read_with([{"kind": "part", "file": deck.name, "quote": "Buy Tarnow at \u20ac40m", "against": "5", "fix": "Say who sells."}], deck, jobs)
    assert T.still([deck], got) == got
    prs = Presentation(deck)
    prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "The Tarnow family sells"
    prs.save(deck)
    assert T.still([deck], got) == {}


# ---- row 4: "some of the workbook's own checks fail" is said only when one does --------------------------------------
@pytest.fixture
def recorder(tmp_path, monkeypatch):
    from meshpool_harness import checks as K
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("MH_CHECK_RUN", raising=False)
    K.begin("r")
    yield K
    os.environ.pop("MH_CHECK_RUN", None)


def _kiln_book(path, answers=("yes", "no"), master='=IF(COUNTIF(C2:C3,"{0}")=ROWS(C2:C3),"{0}","{1}")', cost=300, limit=400):
    from openpyxl import Workbook
    from openpyxl.workbook.defined_name import DefinedName
    good, bad = answers
    wb = Workbook()
    ws = wb.active
    ws.title = "Inputs"
    for r in [["Driver", "Value", "Unit", "Source"], ["Kiln price", cost, "thousand pounds", "Quote"], ["Fitting", 50, "thousand pounds", "Quote"],
              ["Money set aside", limit, "thousand pounds", "Board minutes"], ["Rounding", 0.01, "", "Our choice"]]:
        ws.append(r)
    ws = wb.create_sheet("Plan")
    for r in [["Thousands of pounds", 2027], ["Paid for the kiln, fitted", "=Inputs!B2+Inputs!B3"], ["Left over", "=Inputs!B4-B2"]]:
        ws.append(r)
    ws = wb.create_sheet("Checks")
    for r in [["Check", "Room", "Passes"], ["Within the money set aside", "=Plan!B3", f'=IF(B2>=0,"{good}","{bad}")'],
              ["Parts add up", "=Plan!B2-SUM(Inputs!B2:B3)", f'=IF(ABS(B3)<Inputs!B5,"{good}","{bad}")'],
              ["All", None, master.format(good, bad)]]:
        ws.append(r)
    wb.defined_names["MasterCheck"] = DefinedName("MasterCheck", attr_text="Checks!$C$4")
    wb.save(path)
    return str(path)


SAID = "some of the workbook's own checks fail"


@pytest.mark.parametrize("answers,master", [
    (("yes", "no"), None), (("OK", "FAIL"), None), (("sí", "no"), None),
    (("yes", "no"), '=IF(COUNTIF(C2:C3,"{1}")=0,"ready","stop")'), (("yes", "no"), '=AND(C2="{0}",C3="{0}")')])
def test_the_workbooks_own_checks_are_said_to_fail_only_when_one_does(tmp_path, recorder, answers, master):
    from engines.forge.validate_xlsx import validate
    kw = {"answers": answers, **({"master": master} if master else {})}
    good = validate(_kiln_book(tmp_path / "Kiln.xlsx", **kw))
    assert [f["message"] for f in good["failures"] if f["rule"] == "X12"] == []
    assert SAID not in recorder.summary("r")["line"]
    bad = validate(_kiln_book(tmp_path / "Kiln.xlsx", limit=200, **kw))                 # 350 is paid out of 200
    assert ["Checks!C2" in f["message"] for f in bad["failures"] if f["rule"] == "X12"] == [True], bad["failures"]
    assert SAID in recorder.summary("r")["line"]
    validate(_kiln_book(tmp_path / "Kiln.xlsx", **kw))                                  # put right again: no longer said
    assert SAID not in recorder.summary("r")["line"]


ANY_BAD = '=IF(OR(C2="{1}",C3="{1}"),"stop","ready")'


@pytest.mark.parametrize("master", [ANY_BAD, '=IF(COUNTIF(C2:C3,"{1}")>0,"stop","ready")', '=SUMPRODUCT(--(C2:C3="{1}"))=0'])
@pytest.mark.parametrize("answers", [("yes", "no"), ("oui", "non"), ("نعم", "لا")])
def test_what_a_master_says_is_seen_by_letting_a_row_fail(tmp_path, recorder, answers, master):
    """The words of its formula used to be read, and OR(...="no") came out backwards: a right workbook was told that its checks fail."""
    from engines.forge.validate_xlsx import validate
    x12 = lambda **k: [f["check"] for f in validate(_kiln_book(tmp_path / "Kiln.xlsx", answers=answers, master=master, **k))["failures"] if f["rule"] == "X12"]  # noqa: E731
    assert x12() == [] and SAID not in recorder.summary("r")["line"]
    assert x12(limit=200) and SAID in recorder.summary("r")["line"]


@pytest.mark.parametrize("limit", [400, 200])
def test_a_master_that_is_content_with_one_check_that_holds_is_a_question(tmp_path, recorder, limit):
    """"stop" only when no check says yes: nobody can tell that from a master with yes and no the wrong way round. It used to count as right."""
    from engines.forge.validate_xlsx import validate
    got = [f for f in validate(_kiln_book(tmp_path / "Kiln.xlsx", limit=limit, master='=IF(COUNTIF(C2:C3,"{0}")=0,"stop","ready")'))["failures"] if f["rule"] == "X12"]
    assert [(f["check"], f["severity"]) for f in got] == [("master_unclear", "warning")] and SAID not in recorder.summary("r")["line"]


def _breach_book(path, limit):
    """A sheet that asks the question the other way round: yes is the bad answer, and no row allows for rounding."""
    from openpyxl import load_workbook
    _kiln_book(path, limit=limit, master='=IF(COUNTIF(C2:C3,"yes")>0,"stop","go")')
    wb = load_workbook(path)
    wb["Checks"]["C1"], wb["Checks"]["C2"], wb["Checks"]["C3"] = "Breached?", '=IF(B2<0,"yes","no")', '=IF(Plan!B3<0,"yes","no")'
    wb.save(path)
    return str(path)


@pytest.mark.parametrize("limit", [500, 200])
def test_when_it_cannot_be_told_which_word_is_the_good_one_nothing_is_said_to_pass_or_fail(tmp_path, recorder, limit):
    from engines.forge.validate_xlsx import validate
    got = [f for f in validate(_breach_book(tmp_path / "Kiln.xlsx", limit))["failures"] if f["rule"] == "X12"]
    assert [(f["check"], f["severity"]) for f in got if f["severity"] != "warning"] == [], got                       # nothing that stops the file
    assert not any("FALSE" in f["message"] for f in got) and SAID not in recorder.summary("r")["line"]


def _kiln_checks(path, rows, master, at="C2:C4"):
    """The kiln book with three rows (room -100 or +50, parts add up 0, cost 350) and a master of its own."""
    from openpyxl import load_workbook
    _kiln_book(path, limit=250)
    wb = load_workbook(path)
    ws = wb["Checks"]
    ws["A4"], ws["B4"], ws["C4"], ws["A9"], ws["C9"] = "Cost is there", "=Plan!B2", None, "All", master
    for i, f in enumerate(rows, 2):
        ws[f"C{i}"] = f
    wb.defined_names["MasterCheck"].attr_text = "Checks!$C$9"
    wb.save(path)
    return str(path)


def _three(good, bad, holds, first="good"):
    """Room is short by 100: the first row holds or not, by the way its question is put. first="bad": the fault is tested first."""
    tests = [("B2<0" if holds else "B2>=0", "B2>=0" if holds else "B2<0"), ("ABS(B3)<=Inputs!B5", "ABS(B3)>Inputs!B5"), ("B4>0", "B4<=0")]
    return [f"=IF({t},{good},{bad})" if first == "good" else f"=IF({t2},{bad},{good})" for t, t2 in tests]


@pytest.mark.parametrize("rows,master", [
    (_three('"fine"', '"look again"', True, "bad"), '=IF(COUNTIF(C2:C4,"look again")=0,"fine","look again")'),
    (_three('"سليم"', '"راجع"', True, "bad"), '=IF(COUNTIF(C2:C4,"راجع")=0,"جاهز","راجع")'),
    (_three('"level"', '"out by "&B2', True), '=IF(COUNTIF(C2:C4,"level")=3,"ready","not ready")'),
    (_three("1", "0", True), "=MIN(C2:C4)"), (_three("0", "1", True), "=SUM(C2:C4)"), (_three("0", "1", True), "=MAX(C2:C4)=0"),
    (_three("FALSE", "TRUE", True), "=NOT(OR(C2:C4))"), (_three('"ja"', '"nej"', True), '=IF(C2="nej","stop","ready")'),
    # a change that stands on both sides of the difference takes itself away: it tells nothing of the answer
    (["=ABS(SUM(Plan!B2:B3)-SUM(Plan!B2:B3))<0.01", None, None], "=TRUE")])
def test_a_checks_sheet_that_holds_is_told_nothing_whatever_way_it_answers(tmp_path, recorder, rows, master):
    from engines.forge.validate_xlsx import validate
    got = validate(_kiln_checks(tmp_path / "Kiln.xlsx", rows, master))
    assert [f["message"] for f in got["failures"] if f["rule"] == "X12"] == [] and SAID not in recorder.summary("r")["line"]


@pytest.mark.parametrize("rows,master", [
    (_three('"fine"', '"look again"', False, "bad"), '=IF(COUNTIF(C2:C4,"look again")=0,"fine","look again")'),
    (_three('"level"', '"out by "&B2', False), '=IF(COUNTIF(C2:C4,"level")=3,"ready","not ready")'),
    (_three("1", "0", False), "=MIN(C2:C4)"), (_three("0", "1", False), "=SUM(C2:C4)"),
    # it reads one row alone, and a row beside it that compares two figures tells which answer is the good one
    (_three('"ja"', '"nej"', False), '=IF(C2="nej","stop","ready")'), (_three('"نعم"', '"لا"', False), '=IF(C2="لا","توقف","جاهز")')])
def test_a_row_that_makes_the_master_say_no_is_told_to_the_person(tmp_path, recorder, rows, master):
    from engines.forge.validate_xlsx import validate
    got = validate(_kiln_checks(tmp_path / "Kiln.xlsx", rows, master))
    assert ["Checks!C2" in f["message"] for f in got["failures"] if f["rule"] == "X12"] == [True], got["failures"]
    assert SAID in recorder.summary("r")["line"]


@pytest.mark.parametrize("rows,master", [
    (_three("TRUE", "FALSE", False), "=AND(C3:C4)"), (_three('"OK"', '"ERROR"', False), '=IF(COUNTIF(C3:C4,"ERROR")=0,"OK","ERROR")'),
    (_three('"OK"', '"BREACH"', False), '=IF(COUNTIF(C3:C4,"BREACH")=0,"OK","BREACH")'), (_three("1", "0", False), "=MIN(C3:C4)"),
    (_three('"level"', '"out by "&B2', False), '=IF(COUNTIF(C3:C4,"level")=2,"ready","not ready")'),
    (['=IF(B2>=0,"fine","short")', *_three('"fine"', '"wrong"', True)[1:]], '=IF(COUNTIF(C2:C4,"wrong")=0,"go","stop")')])       # it reads the row and counts another word
def test_a_row_that_the_master_does_not_count_is_a_question_and_told_as_that_while_it_is_open(tmp_path, recorder, rows, master):
    """The master says that all is well, so no check is said to fail; it used to be."""
    from engines.forge.validate_xlsx import validate
    got = [f for f in validate(_kiln_checks(tmp_path / "Kiln.xlsx", rows, master))["failures"] if f["rule"] == "X12"]
    assert [(f["check"], f["severity"], f["cell"]) for f in got] == [("not_counted", "warning", "C2")] and got[0]["message"].endswith("Is that meant?")
    line = recorder.summary("r")["line"]
    assert SAID not in line and "Checks!C2 says '" in line and "the summary in C9 doesn't count it" in line


def test_a_row_with_an_answer_that_the_master_names_is_no_question(tmp_path, recorder):
    from engines.forge.validate_xlsx import validate
    rows = ['=IF(B2>=0,"fine","not used")', *_three('"fine"', '"wrong"', True)[1:]]
    got = validate(_kiln_checks(tmp_path / "Kiln.xlsx", rows, '=IF(COUNTIF(C2:C4,"fine")+COUNTIF(C2:C4,"not used")=3,"go","stop")'))
    assert [f["message"] for f in got["failures"] if f["rule"] == "X12"] == [] and "Checks!" not in recorder.summary("r")["line"]


def test_a_second_total_beside_the_rows_is_no_row_the_master_leaves_out(tmp_path, recorder):
    from openpyxl import load_workbook

    from engines.forge.validate_xlsx import validate
    p = _kiln_checks(tmp_path / "Kiln.xlsx", _three('"fine"', '"look again"', True), '=IF(COUNTIF(C2:C4,"fine")=3,"go","stop")')
    wb = load_workbook(p)
    wb["Checks"]["C5"] = '=IF(COUNTIF(C2:C4,"look again")=3,"fine","look again")'                # reads the rows itself
    wb.save(p)
    assert [f["message"] for f in validate(p)["failures"] if f["rule"] == "X12"] == [] and SAID not in recorder.summary("r")["line"]


def test_a_count_of_the_true_answers_is_worked_out_as_excel_does():
    from openpyxl import Workbook

    from meshpool_harness.xl_eval import Calc
    ws = (wb := Workbook()).active
    ws["A1"], ws["A2"], ws["A3"], ws["A4"] = True, True, False, 1
    calc = Calc(wb, wb)
    assert [calc.run(f, ws.title) for f in ("COUNTIF(A1:A4,TRUE)", "COUNTIF(A1:A4,FALSE)")] == [2, 1]        # it gave 0 and 0


def test_a_text_is_looked_for_as_excel_does():
    from openpyxl import Workbook

    from meshpool_harness.xl_eval import Calc
    ws = (wb := Workbook()).active
    ws["A1"], ws["A2"], ws["A3"], ws["A4"] = "Off by 25", "Right, 900", "what?", 7
    calc = Calc(wb, wb)
    for f, want in {'COUNTIF(A1:A4,"off*")': 1, 'COUNTIF(A1:A4,"?ight*")': 1, 'COUNTIF(A1:A4,"*~?")': 1, 'COUNTIF(A1:A4,"<>*by*")': 3, 'SEARCH("BY",A1)': 5,
                    'ISNUMBER(SEARCH("zz",A1))': False, 'SUMPRODUCT(--ISNUMBER(SEARCH("r?ght",A1:A4)))': 1, "ISNUMBER(A4)": True, 'LEFT(A1,3)&RIGHT(A2,3)': "Off900"}.items():
        assert calc.run(f, ws.title) == want, f


def test_a_missing_check_row_is_not_told_as_a_failing_check(tmp_path, recorder):
    from openpyxl import load_workbook

    from engines.forge.validate_xlsx import validate
    p = _kiln_book(tmp_path / "Kiln.xlsx")
    wb = load_workbook(p)
    for c in ("C2", "C3"):
        wb["Checks"][c] = None
    wb.save(p)
    got = [f["message"] for f in validate(p)["failures"] if f["rule"] == "X12"]
    assert "The checks sheet has no TRUE/FALSE check cells." in got                     # the maker hears it
    assert SAID not in recorder.summary("r")["line"]                                    # the person is told no such thing


# ---- row 7: a brief's figures may stand below each other, in another unit, or each in its own place -------------------
def _kelda_cases(path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Answer"
    for r in [["Kelda: buy the kiln or rent"], ["Thousands of pounds"], [], ["Case", "Gain from buying", "Kiln price at which both cost the same"],
              ["Plan", 412.37, 655.1], ["Orders a fifth lower", 160.82, 402.6], ["Orders a fifth lower, no minimum", -1874.4, -900.3],
              ["Plan, no resale", -233.91, 128.8]]:
        ws.append(r)
    ws = wb.create_sheet("Plan")
    for r in [["Kelda", 2027, 2028, 2029, 2030], ["Rent saved", 811, 902, 963, 1044], ["Paid for the kiln", 2300], ["Cases a year", 1450]]:
        ws.append(r)
    wb.save(path)
    return path


@pytest.mark.parametrize("line", [
    "Bar chart, gain in £ thousand: Plan 412; Orders lower 161; Orders lower and no minimum -1,874; Plan without the resale -234.",
    "Gain in £: Plan 412,000; Orders lower 161,000; Orders lower and no minimum -1,874,000; Plan without the resale -234,000.",
    "Rent saved 811, 902, 963 and 1,044", "Price 2,300, gain 412, rent saved in the first year 811, cases 1,450"])
def test_figures_of_a_column_another_unit_or_several_places_are_right(tmp_path, line):
    from meshpool_harness.agent import series_check as SC
    assert SC.audit(line, [_kelda_cases(tmp_path / "k.xlsx")]) == []


@pytest.mark.parametrize("line", [
    "Gain in £ thousand: Plan 512; Orders lower 261; Orders lower and no minimum -1,274; Plan without the resale -134.",
    "Gain in £: Plan 512,000; Orders lower 261,000; Orders lower and no minimum -1,274,000; Plan without the resale -134,000.",
    "Price 2,300, gain 512, rent saved in the first year 311, cases 1,350"])
def test_figures_that_stand_nowhere_in_the_workbook_are_asked_about(tmp_path, line):
    from meshpool_harness.agent import series_check as SC
    got = SC.audit(line, [_kelda_cases(tmp_path / "k.xlsx")])
    assert len(got) == 1 and "not in any row or column" in got[0]


def _two_companies(path):
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in {"Kelda": [["Revenue", 8110, 9020, 9630, 10440], ["Costs", 6200, 6510, 6900, 7350], ["Debt", 4600, 4100, 3500, 2800], ["Staff", 412, 431, 440, 452]],
                       "Tarnow": [["Revenue", 3110, 3220, 3330, 3440], ["Costs", 2500, 2610, 2720, 2830]]}.items():
        ws = wb.create_sheet(name)
        for r in [[f"{name} accounts"], ["Thousands of pounds"], [], ["Line", 2027, 2028, 2029, 2030], *rows]:
            ws.append(r)
    wb.save(path)
    return path


@pytest.mark.parametrize("line,right", [
    ("Kelda revenue 8,110 9,020 9,630 10,440", True), ("Kelda revenue, £: 8,110,000 9,020,000 9,630,000 10,440,000", True),
    ("Kelda debt: 4,600 in 2027, 4,100 in 2028, 3,500 in 2029 and 2,800 in 2030", True), ("Kelda in 2027: revenue 8,110, costs 6,200, debt 4,600, staff 412", True),
    ("Kelda revenue, £ thousand: 8,110,000 9,020,000 9,630,000 10,440,000", False),                  # a thousand times too large
    ("Kelda debt in pounds: 4,600,000,000 4,100,000,000 3,500,000,000 2,800,000,000", False),
    ("Kelda revenue 8,110 6,510 9,630 7,350", False), ("Kelda dette 4,600 6,510 440 10,440", False),   # pieced together from two rows
    ("Kelda revenue by year: 8,110 6,200 4,600 412", False), ("Tarnow revenue 3,110 9,020 3,330 10,440", False)])   # a column; half of it Kelda's
def test_a_list_of_figures_is_one_line_of_the_workbook_in_its_own_unit(tmp_path, line, right):
    from meshpool_harness.agent import series_check as SC
    assert (SC.audit(line, [_two_companies(tmp_path / "two.xlsx")]) == []) is right


def test_the_wrong_companys_column_is_still_named(tmp_path):
    from openpyxl import Workbook

    from meshpool_harness.agent import series_check as SC
    wb = Workbook()
    for n, (name, nums) in enumerate([("Kelda", [6634, 7202, 7681, 8080]), ("Tarnow", [450, 466, 488, 516])]):
        ws = wb.active if not n else wb.create_sheet()
        ws.title = f"{name} accounts"
        ws.append(["Year", f"{name} sales"])
        for y, v in enumerate(nums, 2023):
            ws.append([y, v])
    wb.save(tmp_path / "two.xlsx")
    assert SC.audit("Kelda sales 6,634 7,202 7,681 8,080", [tmp_path / "two.xlsx"]) == []
    got = SC.audit("Tarnow sales 6,634 7,202 7,681 8,080\nKelda is the buyer", [tmp_path / "two.xlsx"])
    assert len(got) == 1 and "about kelda" in got[0]


def _foundry(path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Marle"
    for r in [["Marle foundry", 2026, 2027, 2028, 2029], ["EUR thousand"], ["Net sales", 7140, 7820, 8350, 9210], ["Metal", 3410, 3720, 3990, 4380],
              ["Wages", 1890, 1940, 2010, 2075], ["Staff", 214, 219, 223, 231]]:
        ws.append(r)
    ws = wb.create_sheet("Orders")
    for r in [["Mois", "Commandes", "Livraisons"], ["janvier", 640, 612], ["f\u00e9vrier", 702, 655], ["mars", 588, 671], ["avril", 731, 690]]:
        ws.append(r)
    wb.save(path)
    return path


@pytest.mark.parametrize("line", [
    "Ventes nettes : 7 140, 7 820, 8 350, 9 210", "Ventes nettes 7 140 7 820 8 350 9 210", "Umsatz: 7.140, 7.820, 8.350, 9.210", "Net sales 7\u2019140 7\u2019820 8\u2019350 9\u2019210",
    "Commandes : 640 en janvier, 702 en f\u00e9vrier, 588 en mars, 731 en avril", "Orders month by month 640 702 588 731",
    "Gross profit (net sales less metal): 3,730 4,100 4,360 4,830", "Gross profit = sales - metal: 7,140-3,410=3,730; 7,820-3,720=4,100; 8,350-3,990=4,360",
    "Left after metal and wages 1,840 2,160 2,350 2,755", "Sales so far 7,140 14,960 23,310 32,520", "Net sales in dollars at 1.10: 7,854 8,602 9,185 10,131",
    "Net sales 7,140 7,820 8,350 9,210 and, if the new furnace comes, 9,900"])
def test_figures_written_another_way_or_worked_out_from_two_rows_raise_no_question(tmp_path, line):
    from meshpool_harness.agent import series_check as SC
    assert SC.audit(line, [_foundry(tmp_path / "f.xlsx")]) == []


@pytest.mark.parametrize("line,theirs,ours", [
    ("Net sales 7,140 7,280 8,350 9,210", "7,280", "7,820"), ("Commandes 640 655 588 690", "655, 690", "702, 731"), ("Ventes nettes 7 140 7 280 8 350 9 210", "7,280", "7,820"),
    ("Net sales, EUR thousand: 7,140,000 7,820,000 8,350,000 9,210,000", "7,140,000", "7,140"), ("Net sales 6,900 7,300 8,800 9,900", "6,900, 7,300, 8,800, 9,900", "7,140, 7,820, 8,350, 9,210")])
def test_a_figure_that_differs_from_the_workbook_is_a_question_with_both_values(tmp_path, line, theirs, ours):
    from meshpool_harness.agent import series_check as SC
    got = SC.audit(line, [_foundry(tmp_path / "f.xlsx")])
    assert len(got) == 1 and f"says {theirs}" in got[0] and f"has {ours}" in got[0] and got[0].rstrip().endswith("?")


def test_a_brief_that_differs_from_its_workbook_is_built_and_the_difference_asked(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    xl = _foundry(tmp_path / "f.xlsx")
    monkeypatch.setattr(O.OJ, "resolve_files", lambda *_a: ([xl], []))
    monkeypatch.setattr(O, "_engine", lambda *_a, **_k: ("Built: deck.pptx", False))
    text, failed = O.make_deck("Slides for the board of Marle on next year's furnace.\nNet sales 7,140 7,280 8,350 9,210", files=[str(xl)], brief_ok=True)
    assert not failed and text.startswith("Built: deck.pptx") and "7,280" in text and "7,820" in text and "Refused" not in text
    text, _ = O.make_deck("Slides for the board of Marle on next year's furnace.\nNet sales 7,140 7,820 8,350 9,210", files=[str(xl)], brief_ok=True)
    assert text == "Built: deck.pptx"


# ---- a slide of the invented company, for the rows below --------------------------------------------------------------
KILN = {"node": "1.1", "archetype": "exhibit_argument", "title": "Buying the kiln beats renting by £412,000 on the plan",
        "title_right": "The answer holds with fewer orders",
        "exhibit": {"title": "Gain from buying instead of renting", "unit": "£ thousand, 2027 to 2031"},
        "chart": {"kind": "bar", "categories": ["Plan", "Orders a fifth lower", "Orders a fifth lower, no minimum", "Plan, no resale"],
                  "series": [{"name": "Gain from buying, £ thousand", "values": [412, 161, -1874, -234]}], "unit": "£ thousand", "decimals": 0},
        "blocks": [{"label": "With fewer orders", "text": "Buying still wins by **£161,000**: Tarnow bills 700,000 pieces a year in any case."},
                   {"label": "What changes the answer", "text": "A rent of **£2.53** a piece or less, or a kiln that costs **£655,000** more."},
                   {"label": "Asked of the board", "text": "Approve **£5.38 million**, paid at the end of 2026."}],
        "source": {"text": "Kiln.xlsx, sheet Answer"}}


def _with(slide, block, text, **kw):
    import copy
    s = dict(copy.deepcopy(slide), **kw)
    s["blocks"][block]["text"] = text
    return s


# ---- row 8: the review of a slide names only faults that are there ---------------------------------------------------
def _facts(tmp_path, sheets, formats=None):
    """The facts a deck gets from a workbook, by the road they take in the app: the file, its text, the facts."""
    from openpyxl import Workbook

    from engines.forge import build as B
    from meshpool_harness import docread, xl_values
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    for (sheet, cell), fmt in (formats or {}).items():
        wb[sheet][cell].number_format = fmt
    path = tmp_path / "Kiln.xlsx"
    wb.save(path)
    if any(str(c).startswith("=") for rows in sheets.values() for r in rows for c in r):
        xl_values.fill(path)
    return B.facts_from_brief("One slide for the board.\n\n--- Kiln.xlsx ---\n" + docread.extract(str(path)))


def _of(facts, *names):
    ids = [f["id"] for n in names for f in facts if n in f["text"]]
    assert len(ids) == len(names), [f["text"] for f in facts]
    return ids


@pytest.fixture(scope="module")
def kiln_facts(tmp_path_factory):
    return _facts(tmp_path_factory.mktemp("kiln"), {
        "Answer": [["Kiln or rent, 2027 to 2031"], ["Thousands of pounds, after tax. Every figure is a link to the sheets behind it."], [],
                   ["Case", "Gain from buying", "Better way", "Break-even rent, £", "Kiln price at which both cost the same", "Paid"],
                   ["Plan", "=Worked!B2", "Buy", 2.5254, 655.0312, 5380], ["Orders a fifth lower", "=Worked!B3", "Buy", 2.5877, 402.6, 5380]],
        "Worked": [["Case", "Gain, £ thousand"], ["Kiln on plan", 412.2268], ["Kiln with fewer orders", 161.4872]],
        "Staff": [["Hall", "Kilns fired in a year"], ["North", 731]]})


def _cited(facts):
    plan, lower = _of(facts, "Case: Plan" if any("Case: Plan" in f["text"] for f in facts) else "Plan;", "Orders a fifth lower")
    return dict(_with(KILN, 0, "Orders a fifth lower: buying still wins by **£161,000**, whether we fire at the weekend or not.", prov=[lower]),
                prov=[plan, lower])


def _review(slide, facts):
    import copy
    from engines.forge import build as B
    from engines.forge.common import load_rules
    s, rules = copy.deepcopy(slide), load_rules()
    B.auto_prov([s], facts, rules)
    return [m for got in (B.number_checks([s], facts, rules), B.fill_checks([s], "read", facts, more=False), B.chart_checks([s]), B.lone_exhibits([s]))
            for m in got.get(1, [])]


def test_a_right_slide_in_pounds_over_a_chart_in_thousands_gets_no_finding(kiln_facts):
    slide = _cited(kiln_facts)
    named = dict(slide, chart=dict(slide["chart"], categories=["Plan", "Orders 20% lower", "Orders 20% lower, no minimum", "Plan, no resale"]))
    assert _review(slide, kiln_facts) == [] and _review(named, kiln_facts) == []


def test_the_faults_the_same_checks_are_for_are_still_found(kiln_facts):
    slide = _cited(kiln_facts)
    wrong = _review(dict(slide, title="Buying the kiln beats renting by £530,000 on the plan"), kiln_facts)
    assert any("title: 530,000 not found" in m for m in wrong) and any("the title states 530,000" in m for m in wrong)
    fired = _with(slide, 1, "We fire £731,000.", prov=_of(kiln_facts, "731"))                 # a count, on a sheet with no unit
    assert any("731,000 not found" in m for m in _review(fired, kiln_facts))
    mixed = dict(slide, chart=dict(KILN["chart"], categories=["Gain, £ thousand", "Margin %", "Rent, £ thousand", "Resale, £ thousand"]))
    assert any("percentage (Margin %)" in m for m in _review(mixed, kiln_facts))
    alone = {k: v for k, v in slide.items() if k not in ("blocks", "callout")}
    assert any("one chart and nothing else" in m for m in _review(alone, kiln_facts))


def _held(facts, said, name):
    from engines.forge import build as B
    from engines.forge.common import load_rules
    return bool(B.number_checks([{"title": said, "title_prov": _of(facts, name)}], facts, load_rules()))


@pytest.mark.parametrize("raw,value,unit,right", [
    ("200,000", 161, "k", False), ("400,000", 350.077, "k", False), ("300,000", 261, "k", False), ("5,000,000", 4600, "k", False),
    ("160,000", 161, "k", False), ("161,500", 161, "k", False), ("4,620,000", 4600, "k", False), ("3,000", 2.6, "k", False),
    ("350,000", 350.077, "k", True), ("161,000", 161, "k", True), ("4,600,000", 4600, "k", True), ("350,077", 350.077, "k", True), ("2,600", 2.6, "k", True),
    ("5,000,000", 4.6, "m", False), ("200,000,000", 161, "m", False), ("160,000,000", 161, "m", False),
    ("4,600,000", 4.6, "m", True), ("161,000,000", 161, "m", True), ("350,000,000", 350.077, "m", True)])
def test_zeros_at_the_end_are_rounding_only_as_far_as_the_sheet_shows(tmp_path, raw, value, unit, right):
    facts = _facts(tmp_path, {"Answer": [["Kiln or rent"], [f"{'Thousands' if unit == 'k' else 'Millions'} of pounds, after tax."], [], ["Line", "Amount"],
                                         ["Gain", value], ["Rent", 3]]})
    assert _held(facts, f"Buying the kiln beats renting by £{raw}", "Gain") is not right


def test_each_figure_has_the_unit_of_its_own_cell(tmp_path):
    """One title over every sheet, two tables in one sheet, head counts and pence on a sheet in thousands: the unit of the first line is not theirs."""
    facts = _facts(tmp_path, {
        "Accounts": [["Kelda"], ["Thousands of pounds"], ["Line", 2026, 2027], ["Revenue", 8200, 9100], ["Average number of staff", 412, 431],
                     ["Earnings per share, pence", 24.5, 27.1], ["Margin, %", 38, 41]],
        "Loans": [["Kelda"], ["Pounds"], ["Line", 2026], ["Loan to a director", 5000]],
        "Debt": [["Kelda"], ["Thousands of euros"], ["Line", 2026], ["Senior loan", 4600], [], ["Millions of euros"], ["Line", 2026], ["Enterprise value", 74]]})
    for said, name in (("Sales reach £8,200,000", "Revenue"), ("Sales reach £8.2 million", "Revenue"), ("412 people work at Kelda", "staff"), ("The margin is 38%", "Margin"),
                       ("A director owes £5,000", "director"), ("Kelda owes €4.6 million", "Senior"), ("Kelda is worth €74 million", "Enterprise")):
        assert not _held(facts, said, name), said
    for said, name in (("Sales reach £8,200", "Revenue"), ("412,000 people work at Kelda", "staff"), ("Staff cost £412,000", "staff"), ("A share earns 24,500 pence", "per share"),
                       ("The margin is £38,000", "Margin"), ("A director owes £5,000,000", "director"), ("Kelda owes €4.6 billion", "Senior"),
                       ("Kelda is worth €74,000", "Enterprise"), ("Sales reach 8,200,000 pieces", "Revenue")):
        assert _held(facts, said, name), said


def _title(title, unit, values, text="", **kw):
    from engines.forge import build as B
    s = dict({"archetype": "exhibit_argument", "title": title, "exhibit": {"title": "Gain", "unit": unit}, "blocks": [{"label": "Point", "text": text}],
              "chart": {"kind": "bar", "categories": ["A", "B", "C", "D"], "series": [{"name": "Amount", "values": values}]}}, **kw)
    return [m for m in B.fill_checks([s], "read", None, more=False).get(1, []) if "title states" in m]


@pytest.mark.parametrize("title,unit,text", [
    ("Buying beats renting by £530,000", "£ thousand", "The hall fires 530 pieces a day."), ("The facility frees £47 million", "£ million", "Debtors pay after 47 days."),
    ("The gain is £412 million", "£ thousand", ""), ("Headroom is £65 million", "£ million", "Loan to value may not pass 65%.")])
def test_a_titles_amount_is_not_shown_by_a_number_of_something_else(title, unit, text):
    assert _title(title, unit, [412, 161, 87, 34], text)


def test_the_checks_of_a_deck_read_a_figure_as_the_figure_book_does():
    from engines.forge.common import numbers
    got = lambda t: [(v, u) for _, v, u in numbers(t)]  # noqa: E731
    assert got("72 000 \u20ac") == [(72000, "")] and got("8,5 %") == [(8.5, "%")] and got("1 250,5 \u20ac") == [(1250.5, "")]
    assert got("3,2 milliards d'euros") == [(3.2, "bn")] and got("\u0665\u0668 \u0645\u0644\u064a\u0648\u0646 \u0631\u064a\u0627\u0644") == [(58, "m")]
    assert got("$412.6m and 40,46,52 in 2027, (7.1%) of 1,200") == [(412.6, "m"), (40, ""), (46, ""), (52, ""), (2027, ""), (7.1, "%"), (1200, "")]
    assert got("81-83% for 3 plants") == [(81, "%"), (83, "%"), (3, "")]


@pytest.mark.parametrize("title,unit,cats,vals,text,shown", [
    ("Chaque atelier co\u00fbte 64 000 \u20ac", "k\u20ac", ["A", "B", "C"], [71, 52, 38], "Le groupe compte 64 ateliers.", False),
    ("Chaque atelier co\u00fbte 71 000 \u20ac", "k\u20ac", ["A", "B", "C"], [71, 52, 38], "Le groupe compte 64 ateliers.", True),
    ("The three yards bring in $161 million", "$ million", ["A", "B", "C"], [71, 52, 38], "", True),
    ("The first yard brings in 44% of the money", "$ million", ["A", "B", "C"], [71, 52, 38], "", True),
    ("The two largest yards bring in 76%", "$ million", ["A", "B", "C"], [71, 52, 38], "", True),
    ("Yard income grows 12% a year", "$ million", ["2024", "2025", "2026", "2027"], [50, 57, 62, 70], "", True),
    ("Yard income grows 19% a year", "$ million", ["2024", "2025", "2026", "2027"], [50, 57, 62, 70], "", False),
    ("The first yard brings in 61% of the money", "$ million", ["A", "B", "C"], [71, 52, 38], "", False),
    ("The three yards bring in $171 million", "$ million", ["A", "B", "C"], [71, 52, 38], "", False)])
def test_a_title_may_say_what_the_bars_add_up_to(title, unit, cats, vals, text, shown):
    from engines.forge import build as B
    s = {"archetype": "exhibit_argument", "title": title, "exhibit": {"title": "x", "unit": unit}, "blocks": [{"label": "y", "text": text}],
         "chart": {"kind": "bar", "categories": cats, "series": [{"name": "z", "values": vals}]}}
    assert ([m for m in B.fill_checks([s], "read", None, more=False).get(1, []) if "title states" in m] == []) is shown


@pytest.mark.parametrize("title,unit", [("Buying wins by £412,000", "£ thousand"), ("Fewer orders cost us £251,000", "£ thousand"), ("Le gain est de 412,000 €", "k€"),
                                        ("Le gain est de 412,000 €", "milliers d'euros"), ("الربح 412,000 ريال", "بآلاف الريالات"), ("Cash reaches SAR 412 million", "SAR mn")])
def test_a_titles_amount_is_shown_by_a_bar_or_the_gap_of_two(title, unit):
    assert _title(title, unit, [412, 161, 87, 34]) == []


def _bars(categories, values, **chart):
    from engines.forge import build as B
    got = B.chart_checks([{"archetype": "exhibit_argument", "title": "t", "chart": dict({"kind": "bar", "categories": categories, "series": [
        {"name": "Value", "values": values}]}, **chart)}])
    return [m for m in got.get(1, []) if "puts a percentage" in m]


@pytest.mark.parametrize("name,value", [("Loan to value 65%", 65), ("Net IRR 14.2%", 14.2), ("Taux de marge 38 %", 38), ("نسبة السيولة ٣٨٪", 38), ("Yield 5%", 0.05), ("Margin %", 38)])
def test_a_percentage_among_amounts_is_held_by_its_value(name, value):
    assert _bars(["Senior loan, £m", "Junior loan, £m", name, "Equity, £m"], [46, 12, value, 22])


@pytest.mark.parametrize("names", [["Orders 20% lower"], ["Rates up 2 pp", "Rates up 1 pp, sales flat"], ["Sales down 20 per cent"], ["Loyers -10 %"], ["انخفاض ٢٠٪"]])
def test_a_case_named_by_a_percentage_is_an_amount_like_the_others(names):
    assert _bars(["Plan", *names, "No resale"], [412, *[161, 187][:len(names)], 234]) == []


def test_a_block_with_no_words_is_no_argument_beside_a_chart():
    from engines.forge import build as B
    s = {"archetype": "exhibit_argument", "title": "t", "chart": KILN["chart"]}
    assert B.lone_exhibits([dict(s, blocks=[{"label": "", "text": " "}])]) and not B.lone_exhibits([dict(s, blocks=[{"label": "", "text": "Buying wins"}])])


def _cut_off(tmp_path, texts, sources=None):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import cutoff
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    for i, t in enumerate(texts):
        sl.shapes.add_textbox(Inches(1), Inches(1 + i / 2), Inches(8), Inches(0.5)).text_frame.text = t
    prs.save(tmp_path / "d.pptx")
    return cutoff.findings(tmp_path / "d.pptx", sources)


def test_no_text_is_called_cut_off_for_the_word_it_ends_on(tmp_path):
    """Whether a phrase is finished is asked of the reader of the files: the lists of last words took "Tranche A" for an article and knew no German."""
    assert _cut_off(tmp_path, ["Repay Tranche A", "Sur trois usines, nous en gardons une", "The case we argued for, and the one we lost to",
                               "Pay for the kiln, whether orders fall or not", "Orsa pays what it has to.", "This is the rent the landlord settled at."]) == []
    from engines.forge.validate_pptx import _cut_text
    page = lambda t: {"slides": [{"n": 1, "shapes": [{"text": t, "role": "body", "name": "Box"}]}]}  # noqa: E731
    assert not _cut_text(page("This is the rent the landlord settled at.")) and _cut_text(page("The lease runs from June to; the rent is fixed"))
    from engines.review import together as T
    assert "stops before its sentence or phrase is finished" in T.FAULTS["cut"]


def test_a_text_that_is_the_front_of_its_own_longer_one_is_cut_off(tmp_path):
    whole = "Buying still wins by \u00a3161,000 on the plan the board has seen, because the maker bills the minimum"
    got = _cut_off(tmp_path, [whole[:-8], whole, "The lease ends in June, and"], [whole + " in every year of the contract"])
    assert [("because the maker bills the' is cut off" in m) for _, m in got] == [True]          # shown where it stops
    assert _cut_off(tmp_path, ["The lease ends in June,", "The rent (see the note"]) and not _cut_off(tmp_path, ["Repay Tranche A"], ["Repay Tranche A, then B"])


# ---- row 9: the answer of a build says one thing, and names the overlap the drawn page shows ---------------------------
def _drawn(tmp_path, categories, **kw):
    from engines.forge.render import render
    from engines.forge.validate_pptx import validate
    out = tmp_path / "deck.pptx"
    render([dict(KILN, chart=dict(KILN["chart"], categories=categories), **kw)], str(out), fix_labels=False)
    return out, [f for f in validate(str(out), render=True)["failures"] if f["status"] == "fail" and f["check"].startswith("render")]


def _answer(tmp_path, monkeypatch, fails):
    """What the agent reads after a build of one slide whose checks found `fails`."""
    import json
    from engines.forge import critics
    from engines.forge.engine import plain_findings
    from meshpool_harness.agent import office_jobs as OJ
    work = tmp_path / "job"
    work.mkdir()
    (work / "qa.json").write_text(json.dumps({"failures": fails}))
    left = {1: [f"[layout] Slide 1 could not be laid out cleanly after 1 automatic attempt ({f['message'][9:].rstrip('.')}). Check it by eye "
                "before it goes out." for f in fails]}
    q = critics.gate_add_content({"ready": True, "slides": [], "summary": ""}, left)
    said = "Built deck.pptx: 1 slide, checked after rendering. " + (
        f"Checks that did not fully pass: {plain_findings(fails)} ({len(fails)} items; the details are in qa.json next to the deck). "
        f"Not ready to send: {q['summary']}" if fails else "All checks passed.")
    deck = tmp_path / "deck.pptx"
    monkeypatch.setitem(OJ.JOBS, "k1", {"engine": "slides", "out": work, "scope": "c", "request": "a slide", "done": 2.0, "started": 1.0,
                                        "returncode": 0, "delivered": [str(deck)], "notified": True,
                                        "result": {"ok": True, "steps": [{"ok": True, "answer": said, "artifacts": [str(deck)]}]}})
    return OJ.report("k1")[0]


def test_a_value_label_on_a_category_name_is_named_and_nothing_else_is_said(tmp_path, monkeypatch):
    out, fails = _drawn(tmp_path, ["Plan", "Orders down by a fifth", "Orders down by a fifth, no Tarnow minimum", "Plan, no resale at the end"])
    assert any("labels inside a chart overlap" in f["message"] for f in fails)
    got = _answer(tmp_path, monkeypatch, fails)
    assert got.count("labels inside a chart overlap each other") == 3                     # the notes, the verdict and the file's own line
    for wrong in ("nothing overlaps", "nothing to put right", "Deliver this file:", "half empty", "built and usable"):
        assert wrong not in got, got
    assert "Put right in this file" in got


def test_a_page_whose_labels_are_clear_is_said_to_be_ready(tmp_path, monkeypatch):
    out, fails = _drawn(tmp_path, ["Plan", "Fewer orders", "No minimum", "No resale"], blocks=[
        {"label": "With fewer orders", "text": "Buying still wins, because Tarnow bills its yearly minimum in any case."},
        {"label": "What changes the answer", "text": "No promise from the maker to take the kiln back at the end."},
        {"label": "Asked of the board", "text": "Approve the purchase, paid when the resale promise is signed."}])
    assert fails == []
    got = _answer(tmp_path, monkeypatch, fails)
    assert "finished and the file is ready" in got and "nothing to put right" in got and "Put right" not in got


FOUND = [("P5", "Slide 3: 'Net debt vs. EBITDA' overlaps 'Source' (0.12in x 0.30in) without a declared overlay."),
         ("P25", "Slide 2: text is cut off or ends mid-sentence: 'Tarnow Clay Ltd. Revenue grew by a'. Give it room, or shorten it to a whole sentence."),
         ("P21", "Slide 4: '412,000. The' text box laid over 'ov_PointCard1'. Write the text into the shape itself so it moves and edits with it."),
         ("P3", "Slide 2, ov_ArgumentPanel: text overflows by 2 lines at 11pt; cut about 14 words to 60."),
         ("P20", "Slide 1: node 1.1.2 is not in the approved outline."),
         ("P18", "Slide 3: archetype 'exhibit_argument' used 4 times in a row; pick the archetype that best proves this title."),
         ("P9", "Slide 2: Marge d'exploitation, art. 12. Écart de 3 points."),
         ("P25", "الشريحة 2: النص مقطوع. اكتبه كاملا."),
         ("P29", "Slide 6: 731 is in neither the brief nor its files.")]


def test_an_answer_gives_every_finding_whole_and_the_invented_figure_first():
    from engines.forge.engine import plain_findings
    from meshpool_harness.agent import office_jobs as OJ
    said = plain_findings([{"rule": r, "message": m} for r, m in FOUND])
    assert said.startswith("numbers the sources do not support: slide 6: 731 is in neither the brief nor its files; ")
    assert OJ.UNSOURCED.search(f"Checks that did not fully pass: {said} (9 items; the details are in qa.json next to the deck).")
    for whole in ("'Net debt vs. EBITDA' overlaps 'Source' (0.12in x 0.30in) without a declared overlay;", "'Tarnow Clay Ltd. Revenue grew by a'. Give it room,",
                  "'412,000. The' text box laid over 'point card'. Write the text into the shape itself so it moves and edits with it;",
                  "slide 2, argument panel: text overflows by 2 lines", "art. 12. Écart de 3 points;", "النص مقطوع. اكتبه كاملا"):
        assert whole in said, said
    for code in ("ov_", "node 1", "exhibit_argument", " more"):
        assert code not in said, said


@pytest.mark.parametrize("seen", ["text in 'Net debt (adj.)' runs past its box", "labels overlap: 'Kelda plc. Revenue'",
                                  "labels inside a chart overlap each other: " + ", ".join(f"'Case {i}' x '-1,{i}74'" for i in range(20))])
def test_the_verdict_on_a_slide_gives_what_was_seen_whole(seen):
    from engines.forge import critics, relayout
    left = {1: [relayout.plain(1, [{"message": f"Slide 1: {seen}."}], ["form"])]}
    assert critics.gate_add_content({"ready": True, "slides": [], "summary": ""}, left)["summary"] == f"1 slide not ready: slide 1 ({seen})."


# ---- row 10: a point keeps its header, and a changed title its colour --------------------------------------------------
FULL = dict(KILN, callout={"bullets": ["**Renting wins** if the maker does not take the kiln back.",
                                       "**Renting wins** if Tarnow drops its minimum and orders fall by a fifth.",
                                       "**Before we order,** Tarnow should be asked once for a price without a yearly minimum."]},
            footnotes=["Resale at the end of 2031: £1.1 million. Tarnow's minimum: 700,000 pieces a year."],
            blocks=[{"label": "With fewer orders", "text": "The gain falls from **£412,000** to **£161,000** and buying still wins, because Tarnow "
                     "bills its yearly minimum however few pieces we fire."},
                    {"label": "What changes the answer", "text": "Both ways cost the same if Tarnow asks **£2.53** a piece and not £2.65, or if "
                     "the kiln costs **£655,000** more."},
                    {"label": "Asked of the board", "text": "Approve the purchase, paid at the end of 2026, on condition that the maker's "
                     "resale promise is in the purchase contract."}])


def test_points_that_do_not_fit_as_cards_keep_their_headers(tmp_path):
    from engines.forge.render import render
    from pptx import Presentation
    render([FULL], str(tmp_path / "d.pptx"), fix_labels=False)
    shapes = {s.name: s for s in Presentation(str(tmp_path / "d.pptx")).slides[0].shapes}
    assert "ov_PointCard1" not in shapes                                                  # written as text: no room for cards
    lines = [p.text for p in shapes["ov_ArgumentPanel"].text_frame.paragraphs if p.text]
    assert lines[0::2] == [b["label"] for b in FULL["blocks"]] and lines[1].startswith("The gain falls")


def _edit(tmp_path, *steps):
    from meshpool_harness.agent import slide_ops
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[5])

    def put(shape, *runs):
        p = shape.text_frame.paragraphs[0]
        for text, blue in runs:
            r = p.add_run()
            r.text, r.font.color.rgb = text, RGBColor(0, 0, 255) if blue else RGBColor(0, 0, 0)
    put(sl.shapes.title, ("Kiln | ", True), ("Buying beats renting by £412,000 on the plan", False))
    put(sl.shapes.add_textbox(Inches(1), Inches(3), Inches(6), Inches(1)),
        ("The gain falls from ", False), ("£412,000", True), (" to ", False), ("£161,000", True), (" with fewer orders.", False))
    prs.save(tmp_path / "a.pptx")
    done, errors, _n = slide_ops.run(str(tmp_path / "a.pptx"), str(tmp_path / "b.pptx"), list(steps), None, None)
    assert done and not errors
    return [[(r.text, str(r.font.color.rgb) == "0000FF") for r in s.text_frame.paragraphs[0].runs if r.text]
            for s in Presentation(str(tmp_path / "b.pptx")).slides[0].shapes]


def test_new_words_take_the_look_of_the_words_they_stand_for(tmp_path):
    title, body = _edit(tmp_path, {"op": "set_title", "slide": 1, "text": "Kiln | Buying beats renting by £220,000 on the plan"},
                        {"op": "replace_text", "find": "The gain falls from £412,000 to £161,000 with fewer orders.",
                         "replace": "The gain falls from £220,000 to £4,000 with fewer orders."})
    assert title == [("Kiln | ", True), ("Buying beats renting by £220,000 on the plan", False)]
    assert body == [("The gain falls from ", False), ("£220,000", True), (" to ", False), ("£4,000", True), (" with fewer orders.", False)]


def test_another_sentence_does_not_take_colours_at_random(tmp_path):
    title, _ = _edit(tmp_path, {"op": "set_title", "slide": 1, "text": "Tarnow must sign the resale promise before we order anything"})
    assert title == [("Tarnow must sign the resale promise before we order anything", False)]


def test_a_charts_series_may_come_as_make_deck_takes_them(tmp_path):
    from engines.forge.render import render
    from meshpool_harness.agent import slide_ops
    from pptx import Presentation
    render([KILN], str(tmp_path / "a.pptx"), fix_labels=False)
    step = {"op": "set_chart_data", "slide": 1, "series": [{"name": "Gain", "values": [220, 4, -1960, -350]}]}
    done, errors, _n = slide_ops.run(str(tmp_path / "a.pptx"), str(tmp_path / "b.pptx"), [step], None, None)
    assert done and not errors
    chart = next(s for s in Presentation(str(tmp_path / "b.pptx")).slides[0].shapes if s.has_chart).chart
    assert list(chart.plots[0].series[0].values) == [220, 4, -1960, -350]
    bad = dict(step, series=[{"name": "Gain", "values": [220, 4]}])
    assert slide_ops.run(str(tmp_path / "a.pptx"), str(tmp_path / "c.pptx"), [bad], None, None)[1]           # two figures for four bars


# ---- row 11: a workbook built again, or another of its sheets, may be looked at ----------------------------------------
def test_only_the_same_look_at_an_unchanged_workbook_is_called_enough(tmp_path, monkeypatch):
    from engines.forge import tools as FT
    from meshpool_harness.agent import office_mcp_server as O
    from openpyxl import Workbook
    monkeypatch.setattr(FT, "_CHECKS", {})
    monkeypatch.setattr(O, "_recalc_and_read", lambda *a, **k: ("Recalculated", False))
    monkeypatch.setattr(O, "_resolve", lambda x: Path(x))
    book = tmp_path / "Kiln.xlsx"

    def build(gain):
        wb = Workbook()
        wb.active["A1"] = gain
        wb.save(book)

    def enough(**what):
        return "often enough" in O.recalc_and_read(str(book), **what)[0]
    build(412)
    assert not any(enough(sheet=s) for s in ("Answer", "Plan", "Down", "Checks"))          # four sheets, each read once
    for gain in (398, 401, 405):
        build(gain)
        assert not enough(sheet="Answer")                                                   # built again: a new file to read
    build(405)                                                                              # saved again as it was
    assert not enough(sheet="Answer") and enough(sheet="Answer")                            # the third look at the same thing
    assert not FT.rounds_note(book) and not FT.rounds_note(book) and FT.rounds_note(book)   # check_workbook the same


@pytest.mark.parametrize("change", ["a dot in a note", "another name", "saved again", "a longer range"])
def test_a_change_of_words_is_no_new_file_to_read(tmp_path, monkeypatch, change):
    from engines.forge import tools as FT
    from openpyxl import Workbook
    monkeypatch.setattr(FT, "_CHECKS", {})
    book, said = tmp_path / "Kiln.xlsx", []
    for i in range(12):
        wb = Workbook()
        wb.active.append(["Gain" + " " * i if change == "another name" else "Gain", 412, "=B1*2", "." * i if change == "a dot in a note" else "note"])
        wb.save(book)
        said.append(bool(FT.rounds_note(book, "recalc_and_read", f"Plan A1:C{i}" if change == "a longer range" else "")))
    assert said.index(True) == (FT.MOST_LOOKS - 1 if change == "a longer range" else 2) and all(said[said.index(True):])


def test_one_file_is_not_looked_at_for_ever_whatever_changes(tmp_path, monkeypatch):
    from engines.forge import tools as FT
    from openpyxl import Workbook
    monkeypatch.setattr(FT, "_CHECKS", {})
    said = []
    for i in range(20):
        wb = Workbook()
        wb.active.append(["Gain", 412 + i])
        wb.save(tmp_path / "Kiln.xlsx")
        said.append(bool(FT.rounds_note(tmp_path / "Kiln.xlsx")))
    assert said == [i >= FT.MOST_LOOKS - 1 for i in range(20)] and FT.MOST_LOOKS <= 10
    assert not FT.rounds_note(tmp_path / "Other.xlsx")


# ---- row 12: a unit said once for the sheet, a source said once for the memo, and a memo is a memo ---------------------
def _units(tmp_path, second_line, notes=("", ""), more=()):
    from openpyxl import Workbook
    from engines.forge.validate_xlsx import validate
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    ws.append(["Kiln or rent, year by year"])
    ws.append([second_line])
    ws.append([])
    ws.append(["", 2027, 2028, 2029, "Notes"])
    ws.append(["Rent saved", 310, 320, 330, notes[0]])
    ws.append(["Running costs of the kiln", 120, 125, 130, notes[1]])
    ws.append(["Gain", "=B5-B6", "=C5-C6", "=D5-D6"])
    for r in more:
        ws.append(r)
    wb.save(tmp_path / "k.xlsx")
    return [f["message"] for f in validate(str(tmp_path / "k.xlsx"))["failures"] if f["check"] == "no_unit"]


def test_a_unit_said_once_for_the_sheet_or_in_the_row_counts(tmp_path):
    assert _units(tmp_path, "Thousands of pounds, at the end of each year.") == []
    assert _units(tmp_path, "Gain from buying, in $m") == []
    assert _units(tmp_path, "Thousands of pounds", more=[[], ["North hall", 2027, 2028, 2029], ["Rent", 700, 710, 720]]) == []        # years over a second table


@pytest.mark.parametrize("line", ["En milliers d'euros", "بآلاف الريالات", "In KWD m"])
def test_the_unit_line_of_a_sheet_may_be_in_any_language_or_currency(tmp_path, line):
    assert _units(tmp_path, line) == []


@pytest.mark.parametrize("line,note", [("Business unit: Leith", ""), ("Holders of units, by class", ""), ("Orsa owes more than it did a million years ago", ""),
                                       ("Every figure is a link.", "(see letter)"), ("Every figure is a link.", "paid 30 days late")])
def test_a_line_or_a_note_that_gives_no_unit_does_not_count_as_one(tmp_path, line, note):
    assert len(_units(tmp_path, line, notes=(note, note))) == 1


def test_labels_with_no_unit_anywhere_are_one_finding_for_the_sheet(tmp_path):
    got = _units(tmp_path, "Every figure is a link to the inputs.")
    assert len(got) == 1 and "'Rent saved'" in got[0] and "rows 5, 6, 7" in got[0]
    got = _units(tmp_path, "Every figure is a link to the inputs.", notes=("thousand pounds", ""))
    assert len(got) == 1 and "rows 6, 7" in got[0]                                          # row 5 says its own


MEMO = """# Buy the kiln, once the maker signs the resale promise

**To:** The board, meeting of 14 January
**From:** Ada Lunt, finance director
**Date:** 9 January 2027
**Subject:** Kiln or rent, 2027 to 2031

## Decisions

**1. Buy the kiln or go on renting? Buy.** On the sales plan, buying leaves Kelda £412,000 better off over 2027 to 2031 than renting. That is cash after tax, discounted at 9%. It costs £5.38 million at the end of 2026.

**2. Does this hold if orders are a fifth lower? Yes, by £161,000, but only because of Tarnow's minimum.** Take the minimum out and renting is £1.87 million better.

## The figures

| Gain from buying, £ thousand | Gain | Better way |
|---|---:|---|
| Sales plan | 412 | Buy |
| Orders a fifth lower | 161 | Buy |
| Orders a fifth lower, no minimum | (1,874) | Rent |
| Sales plan, no resale | (234) | Rent |

The margin is thin for a purchase of this size. At the end of 2030 we are still £0.62 million short, and only the sale to the maker in 2031 turns that around.

## Before we sign

1. Get the resale promise into the purchase contract, with the date and the price.
2. Ask Tarnow once for a price without a minimum. If they offer one, this paper comes back to the board before we order.
"""


def _memo(tmp_path, text, request="Should we buy the kiln or go on renting? I need something for the board on Thursday.", **kw):
    from engines.review import doc_md
    from meshpool_harness.agent import office_mcp_server as O
    path = tmp_path / f"m{len(list(tmp_path.glob('m*')))}" / "memo.docx"       # a second save under one path may put the first one back
    path.parent.mkdir()
    O.make_document(text, _clarity=False, brand="", _path=path)
    got = doc_md.grade(str(path), request=request, **kw)
    return got["kind"], [f["message"] for f in got["fails"]]


SHEET = {"files": [{"id": "f1", "kind": "document", "what": "board memo", "path": ""}, {"id": "f2", "kind": "workbook", "what": "the model"}]}
FROM_IT = MEMO + '\nThe model is in "Kiln or rent.xlsx".\n'


@pytest.fixture
def kiln_model(tmp_path):
    """The workbook the memo takes its figures from, in the chat's folder."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    for r in [["Thousands of pounds", 2027], ["Sales plan", 412], ["Orders a fifth lower", 161], ["Orders a fifth lower, no minimum", -1874], ["Sales plan, no resale", -234],
              ["Paid for the kiln", 5380], ["Short at the end of 2030", -620]]:
        ws.append(r)
    ws = wb.create_sheet("Rates")
    ws.append(["Discount rate", 0.09])
    ws["B1"].number_format = "0%"
    wb.save(tmp_path / "Kiln or rent.xlsx")
    return tmp_path


def _no_source(fails):
    return [m for m in fails if "no source" in m]


def test_a_file_of_the_chat_is_the_source_of_the_figures_that_are_found_in_it(kiln_model):
    from engines.review import doc_md
    files = doc_md.files_of("", kiln_model)
    assert _no_source(_memo(kiln_model, FROM_IT, files=files)[1]) == []
    wrong = FROM_IT.replace("£5.38 million", "£7.15 million").replace("£0.62 million", "£0.94 million")
    assert _no_source(_memo(kiln_model, wrong, files=files)[1])


def test_the_name_of_a_file_alone_is_no_source(kiln_model):
    """The name of any file used to be enough: an agenda, a contract, a file that was not used."""
    from engines.review import doc_md
    files = doc_md.files_of("", kiln_model)
    assert _no_source(_memo(kiln_model, FROM_IT)[1])                                                       # a file that is not in this chat
    assert _no_source(_memo(kiln_model, MEMO, files=files)[1])                                             # one that the memo does not name
    assert _no_source(_memo(kiln_model, MEMO + "\nThe agenda is in Board agenda.pdf.\n", files=files)[1])


def test_the_kind_of_a_document_is_the_one_the_job_sheet_gives(tmp_path):
    """To, From and Subject lines used to make a memo of anything. Now the sheet says it, and without a sheet all is as it was."""
    from engines.review import doc_kinds as K
    ask = "Should we buy the kiln or go on renting? I need something for the board on Thursday."
    assert _memo(tmp_path, MEMO, sheet=SHEET)[0] == "memo" and _memo(tmp_path, MEMO)[0] == K.classify(ask, "word", MEMO)
    two = {"files": [{"kind": "document", "what": "board memo", "path": "memo.docx"}, {"kind": "document", "what": "loan agreement", "path": "Loan.docx"}]}
    assert K.asked_kind(two, "/x/memo.docx") == "memo" and K.asked_kind(two, "/x/Loan.docx") == "contract" and K.asked_kind(two, "/x/other.docx") == ""
    assert K.asked_kind(None, "memo.docx") == "" == K.asked_kind({"files": [{"kind": "deck", "what": "memo slides"}]}, "memo.docx")


def test_a_numbered_list_is_no_next_step_by_itself(tmp_path):
    text = MEMO.replace("## Before we sign", "## What happened").replace("Get the resale promise into the purchase contract, with the date and the price.", "The maker came in March.") \
        .replace("Ask Tarnow once for a price without a minimum. If they offer one, this paper comes back to the board before we order.", "Tarnow wrote in June.")
    assert any("next steps" in m for m in _memo(tmp_path, text, sheet=SHEET)[1])


PLAIN = "# Close the Harwich depot\n\n" + "The board asked for one page on the depot, and this is that page. The drivers and the finance team have read it, and nothing has been signed yet. " * 5
FIGS = "\n\nClosing it saves \u00a31.4 million a year.\n\nSales there fell by 11%."


@pytest.mark.parametrize("source,rest", [
    ("\n\nEvery figure is out of the audited books of 2025.", ""), ("\n\nLes chiffres sont ceux des comptes audit\u00e9s de 2025.", ""),       # told once, before them
    ("", "\n\nQuelle: Angebot der Hausbank vom 12. Dezember 2026."), ("", "\n\nFonte: bilancio 2025.")])
def test_a_source_told_once_is_seen_by_where_it_stands_in_any_language(tmp_path, source, rest):
    assert _no_source(_memo(tmp_path, PLAIN + source + FIGS + rest, sheet=SHEET)[1]) == []


def test_a_line_that_names_the_source_of_a_table_is_seen_by_where_it_stands(tmp_path):
    table = "\n\n| Depot | Sales | Rent |\n|---|---|---|\n| Vigo | 940 | 120 |\n| Lugo | 610 | 95 |\n| Lyme | 580 | 88 |\n\n"
    assert _no_source(_memo(tmp_path, PLAIN + table + "Fuente: cuentas de las tiendas, 2025.\n", sheet=SHEET)[1]) == []
    assert _no_source(_memo(tmp_path, PLAIN + table + "The lease ends in June.\n", sheet=SHEET)[1])


def test_a_memo_that_nowhere_says_where_its_figures_are_from_is_still_told(tmp_path):
    assert _no_source(_memo(tmp_path, PLAIN + FIGS, sheet=SHEET)[1])
    assert _no_source(_memo(tmp_path, PLAIN + FIGS + "\n\n## Next steps\n\nPriya Nair gives notice by 31 January 2027.", sheet=SHEET)[1])       # a date is no source


def test_the_gap_between_two_cells_of_a_row_is_in_the_named_workbook(kiln_model):
    from openpyxl import Workbook
    wb = Workbook()
    for r in [["Cost of the lorries"], ["Thousands of pounds"], [], ["", "Now", "New"], ["Fuel", 1240, 1080], ["Repairs", 412, 265]]:
        wb.active.append(r)
    folder = kiln_model.parent / "fleet"
    folder.mkdir(exist_ok=True)
    wb.save(folder / "Fleet.xlsx")
    say = lambda fuel, repairs: PLAIN + f"\n\nNew lorries save \u00a3{fuel} a year in fuel.\n\nRepairs fall by \u00a3{repairs}.\n\nIt is worked out in Fleet.xlsx.\n"  # noqa: E731
    assert _no_source(_memo(folder, say("160,000", "147,000"), files=[folder / "Fleet.xlsx"], sheet=SHEET)[1]) == []
    assert _no_source(_memo(folder, say("230,000", "390,000"), files=[folder / "Fleet.xlsx"], sheet=SHEET)[1])


def test_a_memo_that_hides_its_answer_and_ends_nowhere_is_still_sent_back(tmp_path):
    text = MEMO.split("## Decisions")[0].replace("Buy the kiln, once the maker signs the resale promise", "Kiln review") + "## Decisions of 2024\n\n" + (
        "The kiln in the north hall was put in by the founders and has been relined twice since. " * 5) + "\n\n## History\n\n" + (
        "Staff have used the rented one for the larger pieces since the fair, and it has been moved once. " * 1) + "\n\nThe rest is in Kiln.xlsx.\n"
    kind, fails = _memo(tmp_path, text, sheet=SHEET)
    assert kind == "memo" and any("answer does not come first" in m for m in fails) and any("next steps" in m for m in fails)


def test_a_procedure_is_still_held_to_its_purpose(tmp_path):
    steps = "# Kiln start-up procedure\n\n## Steps\n\n" + "\n".join(
        f"{i}. The shift lead checks the burner, opens the valve by a quarter, waits ten minutes and writes the reading in the log." for i in range(1, 9))
    kind, fails = _memo(tmp_path, steps, request="write the kiln start-up procedure")
    assert kind == "plan" and any("purpose" in m for m in fails)


def test_the_reader_of_a_decks_figures_gets_only_what_the_page_shows():
    from engines.forge import build as B
    s = dict(KILN, calcs=[{"id": "C1", "value": "£412,000", "formula": "412.2268 * 1000", "from": ["F2"]}])
    text = B._consistency_text([s])
    assert "£5.38 million" in text and "412.2268" not in text and "F2" not in text


def test_looking_for_units_adds_no_rows_to_the_workbook(kiln_model):
    """The look at the units asked for 4,000 rows of every sheet, openpyxl made them, and every later check read them all."""
    from openpyxl import load_workbook
    from engines.forge import validate_xlsx as V
    wb = load_workbook(kiln_model / "Kiln or rent.xlsx")
    before = [(ws.max_row, ws.max_column, len(ws._cells)) for ws in wb.worksheets]
    V._units_known(wb, lambda s, c: None)
    assert [(ws.max_row, ws.max_column, len(ws._cells)) for ws in wb.worksheets] == before


# ---- a planner's monthly report: a check that fails is named, a booking taken back is no sign error, a lookup by a name typed twice ----
def test_the_check_that_fails_is_named_with_its_cell_and_a_missing_master_is_no_failure(tmp_path, recorder):
    from engines.forge.validate_xlsx import validate
    from openpyxl import load_workbook
    validate(_kiln_book(tmp_path / "Kiln.xlsx", limit=200))
    assert SAID + ": Within the money set aside (Checks!C2)" in recorder.summary("r")["line"]
    wb = load_workbook(_kiln_book(tmp_path / "Kiln.xlsx"))
    del wb.defined_names["MasterCheck"]
    wb.save(tmp_path / "Kiln.xlsx")
    validate(tmp_path / "Kiln.xlsx")
    assert SAID not in recorder.summary("r")["line"]


def _yard_book(path, total="=B2+Lines!E4", lines=None, budget_key="name"):
    """A boatyard's costs, held below zero: account, name, ledger, correction, actual, budget."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Lines"
    ws.append(["Account", "Line of costs", "", "Ledger", "Correction", "Actual", "Budget"])
    names = [(4110, "Timber costs"), (4120, "Paint costs"), (4130, "Crane costs"), (4140, "Harbour costs")]
    for r, (no, name) in enumerate(names, 2):
        find = f"MATCH(B{r},Budget!$B$2:$B$5,0)" if budget_key == "name" else f"MATCH(A{r},Budget!$A$2:$A$5,0)"
        ws.append([no, name, "", -700 - r, 90 if r == 4 else 0, f"=D{r}+E{r}", f"=INDEX(Budget!$C$2:$C$5,{find})"])
    for at, value in (lines or {}).items():
        ws[at] = value
    b = wb.create_sheet("Budget")
    b.append(["Account", "Line", "Thousand"])
    for r, (no, name) in enumerate(names, 2):
        b.append([no, f"=Lines!B{r}" if budget_key == "one list" else name, -650 - r])
    s = wb.create_sheet("Forecast")
    s.append(["Thousand euros", "November", "December"])
    s.append(["Crane in the ledger", "=Lines!D4", "=Lines!E4"])
    s.append(["Crane in the report", total])
    wb.save(path)
    return path


def _found(path, rule, check):
    from engines.forge.validate_xlsx import validate
    return [f for f in validate(path)["failures"] if (f["rule"], f["check"]) == (rule, check)]


def _checked(path, rows, master, typed=((900, 300, 600),)):
    """A plan and its checks: the sum, what the bank says, and a line that is not used. rows: [(name, formula)], master: over D2 to the last one."""
    from openpyxl import Workbook
    from openpyxl.workbook.defined_name import DefinedName
    wb = Workbook()
    ws = wb.active
    ws.title = "Budget"
    ws.append(["Thousand euros", 2027])
    for name, x in zip(("Berths let", "Dredging", "The bank says"), typed[0]):
        ws.append([name, x])
    ws.append(["Left", "=B2-B3"])
    ws = wb.create_sheet("Checks")
    ws.append(["Check", "Result"])
    for name, f in rows:
        ws.append([name, f])
    ws.append(["All", master])
    wb.defined_names["MasterCheck"] = DefinedName("MasterCheck", attr_text=f"Checks!$B${ws.max_row}")
    wb.save(path)
    return path


BANK = "ABS(Budget!B5-Budget!B4)"
OK_ROWS = [("Agrees with the bank", f'=IF({BANK}<0.01,"ok","error")'), ("Second berth", '=IF(Budget!B3>1000,"ok","not used")'), ("Berths let", '=IF(Budget!B2>0,"ok","error")')]
MIXED = [("Agrees with the bank", f'=IF({BANK}<0.01,"yes","no")'), ("Any figure below zero", '=IF(MIN(Budget!B2:B4)<0,"yes","no")')]
FLAGS = [("Differs from the bank", f"=--({BANK}>0.01)"), ("Below zero", "=--(MIN(Budget!B2:B4)<0)")]
GAPS = [("Against the bank", "=Budget!B5-Budget!B4"), ("Berths and dredging", "=Budget!B2-Budget!B3-Budget!B5")]


@pytest.mark.parametrize("rows,master", [
    (OK_ROWS, '=IF(COUNTIF(B2:B4,"error")=0,"ok","error")'),               # what the master accepts goes before the words we know
    (MIXED, '=IF(AND(B2="yes",B3="no"),"ready","stop")'),                  # yes is good in one row and no in the next
    (FLAGS, '=IF(SUM(B2:B3)=0,"ok","error")'),                             # faults that are counted
    (GAPS, '=IF(MAX(ABS(B2),ABS(B3))<0.01,"ok","error")')])                # nothing but differences
def test_the_master_of_the_workbook_tells_which_answers_are_good(tmp_path, recorder, rows, master):
    from engines.forge.validate_xlsx import validate
    validate(_checked(tmp_path / "Quay.xlsx", rows, master))
    assert SAID not in recorder.summary("r")["line"]
    recorder.begin("r2")
    validate(_checked(tmp_path / "Quay.xlsx", rows, master, typed=((900, 300, 575),)))          # the bank says 575
    line = recorder.summary("r2")["line"]
    assert SAID in line and rows[0][0] + " (Checks!B2)" in line and "(Checks!B3)" not in line and "(Checks!B4)" not in line


TESTS = [("ABS(Budget!B5-Budget!B4)<0.01", "ABS(Budget!B5-Budget!B4)>=0.01"), ("Budget!B2>0", "Budget!B2<=0"), ("Budget!B3=Budget!B6", "Budget!B3<>Budget!B6")]
FORMS = {"=--({0})": (1, 0), "=--({1})": (0, 1), "=N({0})": (1, 0), "=N({1})": (0, 1), "=({0})*1": (1, 0), "={0}": (True, False), "={1}": (False, True),
         '=IF({0},"zut","kra")': ("zut", "kra"), '=IF({1},"look","")': ("", "look"), '=IF({0},"Right, "&Budget!B2,"Off by "&Budget!B3)': ("Right*", "Off*")}


def _worked_out(rows, master, bank=600, count=300):
    """The checks of a budget with their values, by the app's own calculator: no office program is started."""
    from copy import deepcopy

    from openpyxl import Workbook

    from engines.forge import check_words as CW
    from meshpool_harness.xl_eval import Calc
    wb = Workbook()
    wb.active.title = "Budget"
    for c, x in {"B2": 900, "B3": 300, "B4": bank, "B5": 600, "B6": count}.items():
        wb["Budget"][c] = x
    ws = wb.create_sheet("Checks")
    for i, f in enumerate([*rows, master], 2):
        ws[f"B{i}"] = f
    vals = deepcopy(wb)
    for c in [f"B{i}" for i in range(2, len(rows) + 3)]:
        vals["Checks"][c] = Calc(wb, vals).run(ws[c].value[1:], "Checks") if str(ws[c].value).startswith("=") else ws[c].value
    return CW.read(wb, vals, ("Checks", f"B{len(rows) + 2}"), ["Checks"], set())


@pytest.mark.parametrize("form", FORMS)
def test_what_stands_for_good_is_worked_out_from_the_formula_of_the_master(form):
    good, bad = (f'"{x}"' if isinstance(x, str) else str(x).upper() for x in FORMS[form])
    masters = [f'=IF(COUNTIF(B2:B4,{good})=3,"ready","broken")', f'=IF(COUNTIF(B2:B4,{bad})=0,"ok","look")', f"=COUNTIF(B2:B4,{bad})>0", f"=COUNTIF(B2:B4,{bad})",
               f'=IF(COUNTIF(B2:B4,{bad})>0,COUNTIF(B2:B4,{bad})&" open","none open")']
    if "1" == good:
        masters += ['=IF(SUM(B2:B4)=3,"ok","error")', "=MIN(B2:B4)", "=SUM(B2:B4)"]
    if "1" == bad:
        masters += ['=IF(SUM(B2:B4)=0,"ok","error")', "=MAX(B2:B4)", "=SUM(B2:B4)"]
    rows = [form.format(*t) for t in TESTS]
    for master in masters:
        for kw, cells in (({}, []), ({"bank": 575}, ["B2"]), ({"bank": 575, "count": 310}, ["B2", "B4"])):
            got = _worked_out(rows, master, **kw)
            assert (got.master, [c for _, c in got.bad], got.uncounted, got.ask) == (not cells, cells, [], ""), (master, kw)


@pytest.mark.parametrize("master", ["=AND(ABS(B2)<0.01,ABS(B3)<0.01)", '=IF(MAX(ABS(B2),ABS(B3))<0.01,"fine","broken")', "=SUMPRODUCT(ABS(B2:B3))>0.01"])
def test_rows_that_only_show_a_difference_hold_at_nought(master):
    rows = ["=Budget!B5-Budget!B4", "=Budget!B3-Budget!B6"]
    assert _worked_out(rows, master).bad == [] and _worked_out(rows, master, bank=575).bad == [("Checks", "B2")]


def test_a_master_that_shows_a_figure_like_its_rows_says_neither_well_nor_badly():
    got = _worked_out(["=Budget!B2-Budget!B3", "=Budget!B3-100"], "=MIN(B2:B3)")                # the smallest room under two limits
    assert got.bad == [] and got.master is None


def test_a_sign_off_that_is_still_open_is_no_failing_check():
    got = _worked_out([*("={0}".format(*t) for t in TESTS)], '=IF(Budget!A1="no","draft",IF(AND(B2:B4),"ready","broken"))')
    assert got.bad == [] and got.master is True


def test_a_draft_that_was_put_right_under_another_name_is_not_told(tmp_path, recorder):
    from engines.forge.validate_xlsx import validate
    master = '=IF(SUM(B2:B3)=0,"ok","error")'
    draft = [("Differs from the bank", "=--(ABS(Budget!B2-Budget!B4)>0.01)"), FLAGS[1]]
    validate(_checked(tmp_path / "try.xlsx", draft, master))
    assert SAID in recorder.summary("r")["line"]
    validate(_checked(tmp_path / "Quay.xlsx", FLAGS, master))
    assert SAID not in recorder.summary("r")["line"]


def test_a_fault_in_one_of_two_cases_of_a_plan_is_still_told(tmp_path, recorder):
    from engines.forge.validate_xlsx import validate
    master = '=IF(SUM(B2:B3)=0,"ok","error")'
    validate(_checked(tmp_path / "Base.xlsx", FLAGS, master, typed=((900, 300, 575),)))
    validate(_checked(tmp_path / "Low.xlsx", FLAGS, master, typed=((800, 300, 500),)))
    assert SAID in recorder.summary("r")["line"]


def test_a_size_over_a_table_is_its_unit_and_not_that_of_the_next_table(tmp_path):
    from openpyxl import Workbook

    from engines.forge.validate_xlsx import validate
    for more, found in (([], 0), ([[], ["What it takes"], ["Rent", 410, 420, 430], ["Dredging", 75, 70, 65]], 1)):
        wb = Workbook()
        for r in [["Quays of the port"], ["Floor space in m\u00b2"], [], ["", 2027, 2028, 2029], ["Vigo", 4100, 4100, 4300], ["Lugo", 3900, 3900, 3900], *more]:
            wb.active.append(r)
        wb.active.title = "Plan"
        wb.save(tmp_path / "q.xlsx")
        got = [f["message"] for f in validate(str(tmp_path / "q.xlsx"))["failures"] if f["check"] == "no_unit"]
        assert len(got) == found and "Vigo" not in str(got), got


def test_the_list_for_a_takeover_says_that_the_answer_counts_only_on_the_first_three_slides(tmp_path):
    deck, jobs = _deck_and_run(tmp_path, {"takeover": {"buyer": "Kelda", "company": "Tarnow"}})
    got, asked = _read_with([{"kind": "part", "file": deck.name, "quote": "", "against": "1", "fix": "Say it on slide 1."}], deck, jobs)
    assert "counts only on slide 1, 2 or 3" in asked and "None of the first three slides says whether to buy." in str(got)


def _quarters(path, rows, checks=()):
    from openpyxl import Workbook
    from openpyxl.workbook.defined_name import DefinedName
    wb = Workbook()
    wb.active.title = "Forecast"
    for r in [["Thousand euros", "Q1", "Q2", "Q3", "Q4"], *rows]:
        wb.active.append(r)
    if checks:
        ws = wb.create_sheet("Checks")
        for r in [["Check", "Difference", "Holds"], *checks]:
            ws.append(r)
        wb.defined_names["MasterCheck"] = DefinedName("MasterCheck", attr_text=f"Checks!$C${ws.max_row}")
    wb.save(path)
    return path


def _each(f):
    return [f.replace("#", c) for c in "BCDE"]


def test_a_booking_taken_back_from_a_cost_below_zero_is_no_sign_error(tmp_path):
    assert not any(_found(_yard_book(tmp_path / "Yard.xlsx"), "X14", c) for c in ("sign_convention", "sign_asked"))
    positive = {"D4": 704, "F4": 794, "G4": 654}                                         # the same line held above zero: worth a question
    assert _found(_yard_book(tmp_path / "Yard.xlsx", lines=positive), "X14", "sign_asked")


@pytest.mark.parametrize("rows", [
    [["Mortgage", 800, 800, 800, 800], ["Interest cost", 9, 9, 9, 9], ["To pay back", *_each("=#2+#3")]],
    [["Material cost per boat", 31, 32, 33, 34], ["Margin per boat", 8, 8, 9, 9], ["Price per boat", *_each("=#2+#3")]],
    [["Opening provision", 70, 72, 71, 75], ["Charge for losses", 6, 5, 9, 4], ["Used", -4, -6, -5, -8], ["Closing provision", *_each("=#2+#3+#4")]],
    [["Sales", 900, 910, 920, 930], ["Harbour costs", -300, -310, 320, -330], ["Left", *_each("=#2+#3")]]])
def test_whether_a_cost_is_added_or_taken_away_is_asked_of_the_builder_and_told_to_nobody_else(tmp_path, recorder, rows):
    """Code can't know it from a label. The last one may be a minus lost or a refund."""
    from engines.forge.validate_xlsx import validate
    got = [f for f in validate(_quarters(tmp_path / "Q.xlsx", rows))["failures"] if f["rule"] == "X14"]
    assert [(f["check"], f["severity"]) for f in got] == [("sign_asked", "warning")] and got[0]["message"].count("?") == 1
    assert "line that it should" not in recorder.summary("r")["line"]


def test_a_line_taken_away_in_one_column_and_added_in_the_next_is_a_fault_whatever_it_is_called(tmp_path, recorder):
    from engines.forge.validate_xlsx import validate
    rows = [["Umsatz", 900, 910, 920, 930], ["Hafen", 300, 310, 320, 330], ["Rest", "=B2-B3", "=C2-C3", "=D2+D3", "=E2-E3"]]
    got = [f for f in validate(_quarters(tmp_path / "Q.xlsx", rows))["failures"] if f["rule"] == "X14"]
    assert [(f["check"], f["severity"], f["cell"]) for f in got] == [("sign_convention", "error", "D4")] and "B4:C4, E4" in got[0]["message"]
    assert "a total adds a line that it should take away" in recorder.summary("r")["line"]


@pytest.mark.parametrize("rows", [
    [["Income", 40, 44, 41, 47], ["Plan", 42, 42, 42, 42], ["Better by", "=B2-B3", "=C3-C2", "=D2-D3", "=E2-E3"]],            # a difference the other way round
    [["Income", 40, 44, 41, 47], ["Wages", -20, 21, -20, -22], ["Left", "=B2+B3", "=C2-C3", "=D2+D3", "=E2+E3"]]])            # the line changes its sign, and the formula with it
def test_a_difference_told_the_other_way_round_is_no_sign_error(tmp_path, rows):
    assert _found(_quarters(tmp_path / "Q.xlsx", rows), "X14", "sign_convention") == []


@pytest.mark.parametrize("bank,fault", [(600, True), (1200, False), (555, False)])
def test_the_check_of_the_file_itself_tells_whether_a_cost_should_be_taken_away(tmp_path, bank, fault):
    """900 and 300: the bank says 600, so the sum is wrong; it says 1200, so it is right; it says 555, so the sign is not what is wrong."""
    rows = [["Sales", 900], ["Harbour costs", 300], ["Left", "=B2+B3"], ["The bank says", bank]]
    checks = [["Agrees with the bank", "=Forecast!B4-Forecast!B5", '=IF(ABS(B2)<0.01,"stimmt","nein")'], ["Sales are there", "=Forecast!B2", '=IF(B3>0,"stimmt","nein")'],
              ["All", None, '=IF(COUNTIF(C2:C3,"stimmt")=2,"gut","schlecht")']]
    path = _quarters(tmp_path / "Q.xlsx", rows, checks)
    assert bool(_found(path, "X14", "sign_convention")) == fault and bool(_found(path, "X14", "sign_asked")) == (not fault)
    assert bool(_found(path, "X12", "checks_failing")) == (bank != 1200)


@pytest.mark.parametrize("key,remarks", [("name", 1), ("number", 0), ("one list", 0)])
def test_a_lookup_by_a_name_typed_twice_is_a_remark_for_the_builder_only(tmp_path, recorder, key, remarks):
    from engines.forge import findings
    from engines.forge.validate_xlsx import ranked, validate
    res = validate(_yard_book(tmp_path / "Yard.xlsx", budget_key=key))
    got = [f for f in res["failures"] if f["check"] == "lookup_by_name"]
    assert [f["severity"] for f in got] == ["warning"] * remarks
    if remarks:
        assert "Lines!A2:A5" in got[0]["message"] and got[0]["message"] in findings.report(res, ranked([f for f in res["failures"] if f["status"] == "fail"]))
    said = recorder.summary("r")
    assert "name" not in said["line"] and not any("typed again" in str(d) for d in said["details"])
