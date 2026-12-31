"""excel_map, excel_whatif and excel_diff on workbooks that are not laid out like ours: periods down, French and Arabic, dates, text, rows put in
(30 Dec 2026: the map of a workbook with 53,022 formulas took 54 seconds)."""
import datetime as dt
import importlib.util
import re
import subprocess
import sys
import time
import zipfile

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula
from openpyxl.worksheet.table import Table

import audit_books as A
from engines.forge.common import find_soffice
from engines.office_kits import tools as KT

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _save(tmp_path, wb, name="m.xlsx") -> str:
    wb.save(tmp_path / name)
    return str(tmp_path / name)


def _nums(text) -> list:
    return [float(x.replace(",", "")) for x in re.findall(r"-?\d[\d,]*(?:\.\d+)?", text)]


def _near(text, value) -> bool:
    return any(abs(x - value) <= 0.006 * max(1, abs(value)) for x in _nums(text))


# ------------------------------------------------------------------------------------------------ map
@pytest.mark.parametrize("make, out", [(A.small, "Summary!B1"), (A.lender_case, "Summary!B3"), (lambda: A.bakery().wb, "Synthèse!B1"), (lambda: A.clinic().wb, "الملخص!B1"),
                                       (lambda: A.subscriptions().wb, "Results!B1"), (A.monthly_actuals, "Result!B1")])
def test_the_map_names_the_main_result(make, out, tmp_path):
    text, bad = KT.excel_map(_save(tmp_path, make()))
    assert not bad, text
    keys = text.split("## Key outputs")[1].split("\n## ")[0].replace("'", "")
    assert out in keys, keys
    assert len(re.findall(r"^\| [^|]+![A-Z]+\d+ \|", keys, re.M)) <= 8, keys


def test_the_map_of_a_large_workbook_does_not_cost_more_for_each_formula(tmp_path, monkeypatch):
    """Processor time of the map itself; LibreOffice runs in a process of its own and isn't counted."""
    from argparse import Namespace
    monkeypatch.syspath_prepend(str(KT.MODELMAP.parent))
    spec = importlib.util.spec_from_file_location("modelmap_timed", KT.MODELMAP)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def cost(*size):
        wb = A.big(*size)
        p = _save(tmp_path, wb, f"{size[0]}.xlsx")
        n = sum(1 for ws in wb for row in ws.iter_rows() for c in row if c.data_type == "f")
        t = time.process_time()
        mod.cmd_map(Namespace(model=p, o=str(tmp_path / "map.md"), top=25, recalc=None))
        return (time.process_time() - t) / n
    a, b = min(cost(3, 12, 20) for _ in range(3)), cost(12, 60, 20)
    assert b < 2 * a, f"{1e6 * a:.0f} microseconds a formula in the small workbook, {1e6 * b:.0f} in the large one"


# ------------------------------------------------------------------------------------------------ whatif
@pytest.mark.parametrize("make, sets, out, change", [
    (A.small, ["Inputs!B2=0.2"], "Summary!B1", ("Inputs", "B2", 0.2)), (A.lender_case, ["Inputs!B7=0"], "Summary!B3", ("Inputs", "B7", 0)),
    (lambda: A.bakery().wb, ["Hypothèses!B3=0.5"], "Synthèse!B1", ("Hypothèses", "B3", 0.5)), (lambda: A.clinic().wb, ["المدخلات!B2=0.2"], "الملخص!B1", ("المدخلات", "B2", 0.2))])
def test_a_changed_input_moves_the_result_to_what_a_recalculation_gives(make, sets, out, change, tmp_path):
    text, bad = KT.excel_whatif(_save(tmp_path, make()), sets, output=str(tmp_path / "w.xlsx"))
    assert not bad, text
    sheet, cell = out.split("!")
    want = A.recalculated(_save(tmp_path, A.plant(make(), change), "want.xlsx"))[sheet][cell].value
    line = next((x for x in text.replace("'", "").splitlines() if out in x), "")
    assert line and _near(line, want), (want, text)
    got = A.recalculated(tmp_path / "w.xlsx")[sheet][cell].value
    assert abs(got - want) <= 1e-9 * max(1, abs(want))


def test_an_input_that_is_text_or_a_date_can_be_changed(tmp_path):
    wb = A.book(Inputs=[("Input", "Value"), ("Case", "Base"), ("Opening date", dt.date(2026, 3, 1)), ("Sales a month, base", 40), ("Sales a month, low", 25)],
                Plan=[("USD 000", 2026), ("Months open", "=13-MONTH(Inputs!B3)"), ("Sales", '=B2*IF(Inputs!B2="Base",Inputs!B4,Inputs!B5)')], Result=[("Sales 2026", "=Plan!B3")])
    p = _save(tmp_path, wb)
    assert A.recalculated(p)["Result"]["B1"].value == 400
    for sets, want in ((["Inputs!B2=Low"], 250), (["Inputs!B3=2026-07-01"], 240)):
        text, bad = KT.excel_whatif(p, sets, output=str(tmp_path / "w.xlsx"))
        assert not bad, text
        assert A.recalculated(tmp_path / "w.xlsx")["Result"]["B1"].value == want, (sets, text)
        (tmp_path / "w.xlsx").unlink()                                         # a second copy would take the name "w (2).xlsx"


def test_a_change_of_a_formula_cell_is_said_to_be_one(tmp_path):
    """Setting Model!C2 types a number over its formula in the copy: the person must hear that."""
    text, _ = KT.excel_whatif(_save(tmp_path, A.small()), ["Model!C2=150"], output=str(tmp_path / "w.xlsx"))
    assert re.search(r"(?i)Model!C2[^\n]*formula|formula[^\n]*Model!C2", text), text


# ------------------------------------------------------------------------------------------------ diff
def test_a_row_put_in_is_named(tmp_path):
    """The rows below it are listed as changed too: that noise is part (b)'s to take away (30 Dec 2026)."""
    a = _save(tmp_path, A.lender_case(), "a.xlsx")
    wb = A.lender_case()
    wb["Inputs"].insert_rows(3)
    wb["Inputs"]["A3"], wb["Inputs"]["B3"] = "Price rise", 0.02
    for row in wb["Model"].iter_rows():
        for c in row:
            if isinstance(c.value, str) and c.value.startswith("="):
                c.value = re.sub(r"Inputs!\$B\$(\d+)", lambda m: f"Inputs!$B${int(m[1]) + (int(m[1]) >= 3)}", c.value)
    text, bad = KT.excel_diff(a, _save(tmp_path, wb, "b.xlsx"))
    assert not bad and "Price rise" in text, text


def test_changed_text_dates_formulas_and_values_are_all_named(tmp_path):
    def make(day, name, rate):
        wb = A.lender_case()
        wb["Inputs"]["A9"], wb["Inputs"]["B9"], wb["Inputs"]["A10"], wb["Inputs"]["B10"], wb["Inputs"]["B4"] = "Closing date", day, "Lender", name, rate
        return wb
    a = _save(tmp_path, make(dt.date(2026, 5, 1), "North Bank", 0.25), "a.xlsx")
    b = make(dt.date(2026, 6, 1), "South Bank", 0.3)
    b["Model"]["D9"] = "=-D8*0.3"
    text, bad = KT.excel_diff(a, _save(tmp_path, b, "b.xlsx"))
    assert not bad, text
    for cell in ("B9", "B10", "B4", "D9"):
        assert re.search(rf"(?<![A-Z]){cell}(?!\d)", text), (cell, text)
    assert "South Bank" in text and re.search(r"2026-06-01", text), text


def test_the_same_workbook_has_no_difference(tmp_path):
    a, b = _save(tmp_path, A.clinic().wb, "a.xlsx"), _save(tmp_path, A.clinic().wb, "b.xlsx")
    text, bad = KT.excel_diff(a, b)
    assert not bad and not re.search(r"[A-Z]+\d+[^\n]*(?:->|→)", text), text


def test_a_workbook_that_the_tools_wrote_opens_and_keeps_its_formulas(tmp_path):
    p = _save(tmp_path, A.small())
    KT.excel_whatif(p, ["Inputs!B2=0.2"], output=str(tmp_path / "w.xlsx"))
    was, now = load_workbook(p), load_workbook(tmp_path / "w.xlsx")
    assert [c.value for c in was["Model"][3]] == [c.value for c in now["Model"][3]] and now["Inputs"]["B2"].value == 0.2


# ------------------------------------------------------------------------------------------------ map: the lines to start from (B4)
def _map(tmp_path, wb, name="m.xlsx") -> str:
    text, bad = KT.excel_map(_save(tmp_path, wb, name))
    assert not bad, text
    return text


def _short(text) -> str:
    return text.split("## In short")[1].split("\n## ")[0]


def _section(text, head) -> str:
    return text.split(f"## {head}")[1].split("\n## ")[0]


def _rows(text, head) -> list:
    return [[c.strip().replace("'", "") for c in ln.strip("|").split(" | ")] for ln in _section(text, head).splitlines() if re.match(r"\| [^|]+![A-Z]+\d+", ln)]


def cases():
    """Three cases side by side, a switch, a price and a volume."""
    return A.book(Settings=[("Case (1 low, 2 base, 3 high)", 2), (), ("", "In use", "Low", "Base", "High"), ("Price", "=CHOOSE($B$1,C4,D4,E4)", 8, 10, 11), ("Volume", "=CHOOSE($B$1,C5,D5,E5)", 90, 100, 120)],
                  Plan=[("USD", 2026, 2027, 2028), ("Sales", *["=Settings!$B$4*Settings!$B$5"] * 3), ("Costs", -600, -600, -600), ("Profit", "=B2+B3", "=C2+C3", "=D2+D3")], Answer=[("Total profit", "=SUM(Plan!B4:D4)")])


@pytest.mark.parametrize("make, answer, driver, sheet, cell, tried", [
    (A.small, "Summary!B2", "Model!B2", "Model", "B2", 110), (lambda: A.bakery().wb, "Synthèse!B2", "Hypothèses!B3", "Hypothèses", "B3", 0.396),
    (lambda: A.clinic().wb, "الملخص!B2", "النموذج!B2", "النموذج", "B2", 104.5), (A.lender_case, "Summary!B2", "Inputs!B3", "Inputs", "B3", 0.66), (cases, "Answer!B1", "Settings!D4", "Settings", "D4", 11)])
def test_the_first_lines_name_the_answer_and_what_moves_it_most(make, answer, driver, sheet, cell, tried, tmp_path):
    """The first input is the one that moves the answer most, by as much as a full recalculation says."""
    text = _map(tmp_path, make())
    short = _short(text)
    assert re.search(rf"The answer: {re.escape(answer)}\b", short) and re.search(rf"most: {re.escape(driver)}\b", short), short
    row = next(r for r in _rows(text, "Inputs that drive the most") if r[0] == driver)
    was = A.recalculated(tmp_path / "m.xlsx")
    now = A.recalculated(_save(tmp_path, A.plant(make(), (sheet, cell, tried)), "moved.xlsx"))
    s, c = answer.split("!")
    assert row[4] == answer and _near(row[5], now[s][c].value), (row, now[s][c].value)
    want = (now[s][c].value - was[s][c].value) / abs(was[s][c].value)
    assert abs(float(row[6].rstrip("%")) / 100 - want) < 0.001, (row, want)


def test_a_switch_is_told_with_what_its_other_options_give(tmp_path):
    text = _map(tmp_path, cases())
    line = next(ln for ln in _short(text).splitlines() if "A choice" in ln)
    assert "Settings!B1" in line and "with 1, Answer!B1 is 360 instead of 1200" in line and "with 3, Answer!B1 is 2160" in line, line
    assert "Settings!B1" not in [r[0] for r in _rows(text, "Inputs that drive the most")]
    assert "Settings!C4" in text.split("Move none of the main results")[1].split("\n")[0]


@pytest.mark.parametrize("word, options, now", [("text", ("Low", "Base", "High"), "Base"), ("a list", ("Paris", "Lyon"), "Paris"), ("yes or no", (True, False), True)])
def test_other_kinds_of_switch_are_found(word, options, now, tmp_path):
    wb = cases()
    s = wb["Settings"]
    s["B1"] = now
    pick = {"text": '=INDEX(C{r}:E{r},MATCH($B$1,$C$3:$E$3,0))', "a list": '=IF($B$1="Lyon",E{r},D{r})', "yes or no": "=IF($B$1,D{r},E{r})"}[word]
    s["B4"], s["B5"] = pick.format(r=4), pick.format(r=5)
    line = next((ln for ln in _short(_map(tmp_path, wb)).splitlines() if "A choice" in ln), "")
    assert "Settings!B1" in line and all(str(o).lower() in line.lower() for o in options), line


def test_a_list_without_formulas_is_said_to_be_one(tmp_path):
    wb = A.book(Clients=[("Client", "Country", "Amount"), *[(f"Client {k}", "Egypt", 10 * k) for k in range(40)]])
    text = _map(tmp_path, wb)
    assert "without formulas" in _short(text) and "40 rows under Client, Country, Amount" in _short(text), text
    assert "The answer" not in _short(text) and "Formula errors after recalculation: 0" in text


def test_what_is_wrong_is_among_the_first_lines(tmp_path):
    wb = A.loop_on_purpose()
    wb.create_sheet("Old").sheet_state = "hidden"
    wb["Summary"]["D9"] = "=1/0"
    text = _map(tmp_path, wb)
    look = next(ln for ln in _short(text).splitlines() if "Look first at" in ln)
    assert "circular reference" in look and "Old" in look and "Summary!D9" in look, look


@pytest.mark.parametrize("make", [A.small, A.lender_case, lambda: A.bakery().wb, lambda: A.clinic().wb, cases, A.monthly_actuals])
def test_a_right_workbook_has_nothing_to_look_at_first(make, tmp_path):
    text = _map(tmp_path, make())
    assert "Look first at" not in text and "Circular references: 0" in text and "Formula errors after recalculation: 0" in text and "No value here" not in text, text


def test_a_function_this_program_does_not_know_is_no_error_of_the_workbook(tmp_path):
    """LibreOffice 24.2.7 has no XLOOKUP: its #NAME? and the error of the cell that reads it are said apart from real ones."""
    wb = A.small()
    wb["Summary"]["B3"], wb["Summary"]["B4"], wb["Summary"]["B5"] = "=_xlfn.XLOOKUP(2027,Model!B1:D1,Model!B7:D7)", "=B3*2", "=Model!B2/Model!Z9"
    text = _map(tmp_path, wb)
    if A.recalculated(tmp_path / "m.xlsx")["Summary"]["B3"].value != "#NAME?":
        pytest.skip("this LibreOffice knows XLOOKUP")
    assert "Formula errors after recalculation: 1 (Summary!B5 #DIV/0!)" in text, text
    known = next(ln for ln in text.splitlines() if "No value here" in ln)
    assert "Summary!B3" in known and "Summary!B4" in known and "XLOOKUP" in known, known


def test_sheets_that_are_alike_share_a_line_and_the_whole_map_fits(tmp_path):
    text = _map(tmp_path, A.big(12, 12, 20))
    assert "Unit 1 to Unit 12 (12 sheets alike)" in text and "characters cut" not in text and "## Named ranges" in text, text[-300:]


def test_a_recalculation_that_failed_is_not_passed_off_as_one(tmp_path):
    """A recalc.py that answers with an error was taken for one that had worked (30 Dec 2026)."""
    broken = tmp_path / "recalc.py"
    broken.write_text('print(\'{"error": "LibreOffice crashed"}\')')
    p = _save(tmp_path, A.small())

    def run(*args):
        got = subprocess.run([sys.executable, str(KT.MODELMAP), "--recalc", str(broken), *args], capture_output=True, text=True, env=KT._soffice_env())
        return got.returncode, got.stdout + got.stderr
    code, text = run("map", p)
    assert code == 0 and "LibreOffice crashed" in _short(text) and "after recalculation" not in text, text
    code, text = run("whatif", p, "--set", "Inputs!B2=0.2", "-o", str(tmp_path / "w.xlsx"))
    assert code and "Nothing was changed" in text and "LibreOffice crashed" in text and not (tmp_path / "w.xlsx").exists(), text
    b = _save(tmp_path, A.plant(A.small(), ("Inputs", "B2", 0.2)), "b.xlsx")
    code, text = run("diff", p, b, "--values")
    assert code == 0 and "Inputs!B2: 0.1  ->  0.2" in text and "results were not compared" in text and "moved after" not in text, text


# ------------------------------------------------------------------------------------------------ whatif: what a person writes, and what follows (B4)
def dated():
    """A date, a covenant that answers in words, and a figure that hangs on the date."""
    wb = A.small()
    wb["Inputs"]["A6"], wb["Inputs"]["B6"], wb["Inputs"]["A7"], wb["Inputs"]["B7"] = "Start", dt.date(2026, 3, 1), "Lender", "North Bank"
    s = wb["Summary"]
    for r, (label, f) in enumerate((("Covenant", '=IF(B1>20,"Pass","Breach")'), ("End", "=EDATE(Inputs!B6,12)"), ("Late", "=IF(Inputs!B6>DATE(2026,6,1),1,0)"), ("Paid by", "=Inputs!B7")), 3):
        s[f"A{r}"], s[f"B{r}"] = label, f
    s["B4"].number_format = "yyyy-mm-dd"
    return wb


def _whatif(tmp_path, wb, sets, **kw) -> str:
    text, bad = KT.excel_whatif(_save(tmp_path, wb), sets, output=str(tmp_path / "w.xlsx"), **kw)
    assert not bad, text
    return text


@pytest.mark.parametrize("said, meant", [("8%", 0.08), ("12.5 %", 0.125), ("1,200", 1200), ("1,234,567.5", 1234567.5), ("0,2", 0.2), ("1.234,5", 1234.5), ("1 200", 1200), ("$1,200", 1200), ("(5)", -5), ("٨٪", 0.08),
                                         ("١٢٫٥", 12.5), ("2e-1", 0.2), (".2", 0.2), ("-3", -3)])
def test_a_number_as_a_person_writes_it_goes_in_as_a_number(said, meant, tmp_path):
    text = _whatif(tmp_path, dated(), [f"Inputs!B2={said}"])
    got = load_workbook(tmp_path / "w.xlsx")["Inputs"]["B2"].value
    assert not isinstance(got, str) and abs(got - meant) < 1e-12, (got, text)
    want = A.recalculated(_save(tmp_path, A.plant(dated(), ("Inputs", "B2", meant)), "want.xlsx"))["Summary"]["B1"].value
    assert _near(next(ln for ln in text.splitlines() if "Summary!B1" in ln).split("->")[1], want), text


@pytest.mark.parametrize("said", ["2026-07-01", "31/07/2026", "7/31/2026"])
def test_a_date_goes_in_as_a_date(said, tmp_path):
    text = _whatif(tmp_path, dated(), [f"Inputs!B6={said}"])
    assert isinstance(load_workbook(tmp_path / "w.xlsx")["Inputs"]["B6"].value, dt.datetime)
    assert re.search(r"Summary!B4\s+End\s+2027-03-01 -> 2027-07-", text) and re.search(r"Summary!B5\s+Late\s+0 -> 1", text), text


def test_a_date_that_can_be_read_two_ways_is_asked_about(tmp_path):
    text, bad = KT.excel_whatif(_save(tmp_path, dated()), ["Inputs!B6=05/07/2026"], output=str(tmp_path / "w.xlsx"))
    assert bad and "2026-07-05" in text and "2026-05-07" in text and not (tmp_path / "w.xlsx").exists(), text


def test_a_text_stays_a_text_and_one_put_in_for_a_number_is_told(tmp_path):
    text = _whatif(tmp_path, dated(), ["Inputs!B7=8% Bank", "Inputs!B2=high"])
    now = load_workbook(tmp_path / "w.xlsx")["Inputs"]
    assert now["B7"].value == "8% Bank" and now["B2"].value == "high"
    assert re.search(r"WARNING Inputs!B2 held a number and now holds a text", text) and "WARNING Inputs!B7" not in text, text
    assert re.search(r'Summary!B6\s+Paid by\s+"North Bank" -> "8% Bank"', text) and "NEW ERRORS" in text, text


def test_an_answer_in_words_that_flips_is_told(tmp_path):
    text = _whatif(tmp_path, dated(), ["Inputs!B2=-0.4"], watch="Summary!B3, Summary!B5")
    assert re.search(r'Covenant\s+"Pass" -> "Breach"', text.split("Watched")[0]), text
    assert re.search(r'Covenant\s+"Pass" -> "Breach"', text.split("Watched")[1]) and "not moved" in text.split("Watched")[1], text


@pytest.mark.parametrize("f", ["=RAND()", "=NOW()", "=RANDBETWEEN(1,1000000)+Model!B2"])
def test_what_moves_by_chance_is_not_put_down_to_the_change(f, tmp_path):
    wb = A.small()
    wb["Summary"]["B3"], wb["Summary"]["B4"] = f, "=B3*2"
    text = _whatif(tmp_path, wb, ["Inputs!B2=0.2"])
    listed = text.split("cells changed")[1].split("Not because")[0]
    assert "Summary!B3" not in listed and "Summary!B4" not in listed and "12 cells changed" in text, text


def test_only_errors_that_are_new_are_called_new(tmp_path):
    wb = A.small()
    wb["Summary"]["B3"], wb["Summary"]["B4"] = "=1/0", "=1/(Inputs!B2-0.2)"
    text = _whatif(tmp_path, wb, ["Inputs!B2=0.2"])
    assert "NEW ERRORS: Summary!B4 #DIV/0!" in text and "Summary!B3" not in text.split("NEW ERRORS")[1].splitlines()[0], text
    text = _whatif(tmp_path, A.plant(wb, ("Inputs", "B2", 0.2)), ["Inputs!B2=0.1"])
    assert "No longer an error: Summary!B4" in text and "NEW ERRORS" not in text, text


def test_a_cell_that_holds_no_value_of_its_own_is_refused_in_a_sentence(tmp_path):
    wb = A.small()
    wb["Model"].merge_cells("B9:D9")
    wb["Model"]["B9"] = 5
    text, bad = KT.excel_whatif(_save(tmp_path, wb), ["Model!C9=7"], output=str(tmp_path / "w.xlsx"))
    assert bad and "Model!B9" in text and "Error" not in text, text
    wb["Model"]["B11"] = ArrayFormula("B11:D11", "=B2:D2*2")
    text, bad = KT.excel_whatif(_save(tmp_path, wb), ["Model!C11=7"], output=str(tmp_path / "w.xlsx"))
    assert bad and "array formula" in text and "Model!B11" in text, text


def test_a_sheet_name_with_a_comma_can_be_watched(tmp_path):
    wb = A.small()
    wb["Summary"].title = "Out, all"
    text = _whatif(tmp_path, wb, ["Inputs!B2=0.2"], watch="'Out, all'!B1,Model!D2")
    watched = text.split("Watched:")[1]
    assert "'Out, all'!B1" in watched and "Model!D2" in watched and _near(watched.splitlines()[1].split("->")[1], 28.65), text


def test_checks_that_fail_because_of_the_change_are_named_in_any_language(tmp_path):
    for sheet, label, yes, no in (("Checks", "Growth in range", "OK", "ERROR"), ("Contrôles", "Croissance plausible", "OK", "ERREUR"), ("تحقق", "النمو معقول", "سليم", "خطأ")):
        wb = A.small()
        wb.create_sheet(sheet)
        wb[sheet]["A1"], wb[sheet]["B1"] = label, f'=IF(Inputs!B2<0.5,"{yes}","{no}")'
        assert "CHECKS THAT NOW FAIL" in (text := _whatif(tmp_path, wb, ["Inputs!B2=0.9"])) and f"{sheet}!B1" in text, text
        assert "FAIL" not in (text := _whatif(tmp_path, wb, ["Inputs!B2=0.2"])), text


def awkward():
    """What makes a workbook hard to follow, in one: an apostrophe and "!" in sheet names, a hidden sheet, names, a table, an array formula, a
    data table, whole columns, text and dates."""
    wb = dated()
    wb["Model"].title = "Q1's P&L!"
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    c.value = c.value.replace("Model!", "'Q1''s P&L!'!")
    m, s = wb["Q1's P&L!"], wb["Summary"]
    m.sheet_state = "hidden"
    wb.defined_names["growth"] = DefinedName("growth", attr_text="Inputs!$B$2")
    s["A8"], s["B8"] = "By name", "=growth*1000"
    s["A9"], s["B9"] = "Array", ArrayFormula("B9", "=SUM('Q1''s P&L!'!B2:D2*'Q1''s P&L!'!B3:D3)")
    s["A10"], s["B10"] = "Column", "=SUM('Q1''s P&L!'!D:D)"
    lst = wb.create_sheet("Lists")
    for r in (("Site", "Rent"), ("Cairo", "=Inputs!B2*50"), ("Giza", 7)):
        lst.append(r)
    lst.add_table(Table(displayName="Sites", ref="A1:B3"))
    s["A11"], s["B11"] = "Table", "=SUM(Sites[Rent])"
    return wb


@pytest.mark.parametrize("change", ["Inputs!B2=0.2", "Inputs!B3=45%", "Inputs!B6=2026-09-30", "'Q1''s P&L!'!B2=140"])
def test_every_figure_told_on_an_awkward_workbook_is_what_a_recalculation_gives(change, tmp_path):
    text = _whatif(tmp_path, awkward(), [change])
    was, now = A.recalculated(tmp_path / "m.xlsx"), A.recalculated(tmp_path / "w.xlsx")
    formulas = [(ws.title, c.coordinate) for ws in load_workbook(tmp_path / "m.xlsx") for row in ws.iter_rows() for c in row if c.data_type == "f"]
    off = {k for k in formulas if was[k[0]][k[1]].value != now[k[0]][k[1]].value and not _close(was[k[0]][k[1]].value, now[k[0]][k[1]].value)}
    assert off and f"{len(off)} cells changed" in text, (len(off), text)
    moves = text.split("Largest relative moves:")[1].split("\n\n")[0]
    for sheet, cell in off:
        line = next(ln for ln in moves.splitlines() if ln and ln.split("  ")[1].replace("''", "\0").replace("'", "").replace("\0", "'") == f"{sheet}!{cell}")
        v = now[sheet][cell].value
        end = line.split(" -> ")[1]
        assert (v.date().isoformat() in end) if isinstance(v, dt.datetime) else v in end if isinstance(v, str) else _near(end, v), (line, v)


def _close(x, y) -> bool:
    return isinstance(x, (int, float)) and isinstance(y, (int, float)) and abs(x - y) <= 1e-9 * max(1, abs(x))


def test_parts_the_copy_loses_are_named_and_the_file_is_untouched(tmp_path):
    p = _save(tmp_path, A.small())
    with zipfile.ZipFile(p, "a") as z:
        z.writestr("xl/slicers/slicer1.xml", "<slicers/>")
        z.writestr("xl/threadedComments/threadedComment1.xml", "<ThreadedComments/>")
    before = open(p, "rb").read()
    text, bad = KT.excel_whatif(p, ["Inputs!B2=0.2"], output=str(tmp_path / "w.xlsx"))                  # a changed value: the copy keeps every part
    with zipfile.ZipFile(tmp_path / "w.xlsx") as z:
        assert not bad and "lost" not in text and {"xl/slicers/slicer1.xml", "xl/threadedComments/threadedComment1.xml"} <= set(z.namelist()), text
    text, bad = KT.excel_whatif(p, ["Inputs!B2==0.1+0.1"], output=str(tmp_path / "w.xlsx"))              # a formula written in: openpyxl saves the copy
    assert not bad and "slicers" in text and "threaded comments" in text and "was not touched" in text, text
    assert open(p, "rb").read() == before
    assert "lost" not in _whatif(tmp_path, A.small(), ["Inputs!B2=0.2"])


def test_macros_stay_in_the_copy(tmp_path):
    """Without them the copy keeps the ending .xlsm and Excel refuses to open it."""
    src = _save(tmp_path, A.small())
    p = str(tmp_path / "m.xlsm")
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        for n in a.namelist():
            data = a.read(n)
            if n == "[Content_Types].xml":
                data = data.replace(b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml", b"application/vnd.ms-excel.sheet.macroEnabled.main+xml").replace(
                    b"</Types>", b'<Default Extension="bin" ContentType="application/vnd.ms-office.vbaProject"/></Types>')
            z.writestr(n, data)
        z.writestr("xl/vbaProject.bin", b"made up")
    text, bad = KT.excel_whatif(p, ["Inputs!B2=0.2"], output=str(tmp_path / "out.xlsx"))
    assert not bad and re.search(r"Summary!B1 .*23\.475 -> 28\.65", text), text
    with zipfile.ZipFile(tmp_path / "out.xlsm") as z:
        assert z.read("xl/vbaProject.bin") == b"made up" and b"macroEnabled" in z.read("[Content_Types].xml")


# ------------------------------------------------------------------------------------------------ diff: true about what changed, silent about the rest (B4)
def _diff(tmp_path, a, b, **kw) -> str:
    text, bad = KT.excel_diff(_save(tmp_path, a, "a.xlsx"), _save(tmp_path, b, "b.xlsx"), **kw)
    assert not bad, text
    return text


def _table():
    wb = A.small()
    s = wb["Summary"]
    s["D1"], s["E1"], s["E2"], s["E3"] = "Tax", "=B1", ArrayFormula("E2:E3", "=Model!B2:B3*2"), None
    s["D6"], s["D7"], s["E6"] = 0.2, 0.3, DataTableFormula("E6:E7", dt2D=False, r1="B4")
    return wb


@pytest.mark.parametrize("make", [_table, awkward, lambda: A.plant(A.small(), ("Summary", "B3", "=RAND()"), ("Summary", "B4", "=B3+NOW()")), A.lender_case,
                                  lambda: A.plant(A.small(), ("Summary", "B3", "=_xlfn.XLOOKUP(2027,Model!B1:D1,Model!B7:D7)"))])
def test_two_copies_of_one_workbook_have_no_difference(make, tmp_path):
    text = _diff(tmp_path, make(), make())
    assert "Formulas changed (0)" in text and "Typed values changed (0)" in text and "moved after recalculation: 0" in text and "->" not in text, text


@pytest.mark.parametrize("old, new, want", [
    (10, "10", r'Inputs!B9: 10  ->  "10" \(a number that is now a text\)'), (1, True, r"Inputs!B9: 1  ->  TRUE"), (0, False, r"Inputs!B9: 0  ->  FALSE"), ("a", "A", r'Inputs!B9: "a"  ->  "A"'),
    (0, None, r"Inputs!B9: 0  ->  nothing"), (None, 0, r"Inputs!B9: nothing  ->  0")])
def test_values_that_only_look_alike_are_told_apart(old, new, want, tmp_path):
    text = _diff(tmp_path, A.plant(A.small(), ("Inputs", "B9", old)), A.plant(A.small(), ("Inputs", "B9", new)))
    assert re.search(want, text) and "Typed values changed (1)" in text, text


@pytest.mark.parametrize("old, new", [(10, 10.0), (0.3, 0.1 + 0.2), ("=SUM(B2:B3)", "=sum( B2:B3 )"), ("=Model!B2", "='Model'!B2"), ("=IF(B2>1,\"a b\",0)", "=IF(B2 > 1, \"a b\", 0)")])
def test_values_and_formulas_that_say_the_same_are_not_listed(old, new, tmp_path):
    text = _diff(tmp_path, A.plant(A.small(), ("Inputs", "B9", old)), A.plant(A.small(), ("Inputs", "B9", new)))
    assert "Formulas changed (0)" in text and "Typed values changed (0)" in text and "Inputs!B9" not in text, text


@pytest.mark.parametrize("old, new", [('=IF(B2>1,"a b",0)', '=IF(B2>1,"a  b",0)'), ("=B2+B3", "=B2-B3"), ("=$B$2", "=B2"), ("=SUM(B2:B3)", "=SUM(B2,B3)")])
def test_formulas_that_differ_are_listed(old, new, tmp_path):
    text = _diff(tmp_path, A.plant(A.small(), ("Inputs", "B9", old)), A.plant(A.small(), ("Inputs", "B9", new)))
    assert "Formulas changed (1)" in text and "Inputs!B9" in text, text


def test_a_cleared_formula_is_not_called_a_typed_value(tmp_path):
    b = A.small()
    b["Model"]["C7"], b["Model"]["D7"] = None, 99
    text = _diff(tmp_path, A.small(), b)
    assert "FORMULAS REPLACED BY TYPED VALUES (1)" in text and "Model!D7: =D5+D6  ->  99" in text and "FORMULAS CLEARED (1)" in text and "Model!C7: =C5+C6  ->  nothing" in text, text


def test_a_name_or_a_table_that_points_elsewhere_is_told(tmp_path):
    def make(at, ref):
        wb = awkward()
        wb.defined_names["growth"] = DefinedName("growth", attr_text=at)
        wb["Lists"].tables["Sites"].ref = ref
        return wb
    text = _diff(tmp_path, make("Inputs!$B$2", "A1:B3"), make("Inputs!$B$3", "A1:B2"))
    assert re.search(r"GROWTH: Inputs!\$B\$2  ->  Inputs!\$B\$3", text) and "Lists!A1:B3  ->  Lists!A1:B2" in text and re.search(r"Summary!B8\s+By name\s+100 -> 300", text), text


def test_an_answer_in_words_that_moved_is_told(tmp_path):
    text = _diff(tmp_path, dated(), A.plant(dated(), ("Inputs", "B2", -0.4)))
    assert re.search(r'Summary!B3\s+Covenant\s+"Pass" -> "Breach"', text), text


def test_a_cell_far_away_does_not_hold_the_comparison_up(tmp_path):
    """Every cell of the filled rectangle was visited: one stray note in the last row made that 17 billion."""
    a, b = A.small(), A.small()
    a["Inputs"]["XFD1048576"], b["Inputs"]["XFD1048576"] = "note", "other note"
    t = time.time()
    text = _diff(tmp_path, a, b, values=False)
    assert "Inputs!XFD1048576" in text and time.time() - t < 30, text


def test_long_lists_say_how_many_are_left_out(tmp_path):
    a, b = Workbook(), Workbook()
    for k in range(1, 101):
        a.active[f"A{k}"], b.active[f"A{k}"] = k, k + 1
    text = _diff(tmp_path, a, b)
    assert "Typed values changed (100)" in text and "and 40 more" in text, text


def test_a_renamed_sheet_is_not_called_a_removed_one(tmp_path):
    b = A.small()
    b["Inputs"].title = "Drivers"
    for row in b["Model"].iter_rows():
        for c in row:
            if isinstance(c.value, str):
                c.value = c.value.replace("Inputs!", "Drivers!")
    text = _diff(tmp_path, A.small(), b)
    assert "Inputs is now Drivers" in text and "removed" not in text and "none of them moved" in text, text


@pytest.mark.parametrize("at, n", [(3, 1), (4, 2)])
def test_rows_put_in_are_told_before_the_cells_they_pushed_down(at, n, tmp_path):
    b = A.small()
    b["Inputs"].insert_rows(at, n)
    for k in range(n):
        b["Inputs"][f"A{at + k}"] = f"New {k}"
    text = _diff(tmp_path, A.small(), b, values=False)
    assert re.search(rf"{n} rows? put into Inputs at row {at}\b", text), text
    back = _diff(tmp_path, b, A.small(), values=False)
    assert re.search(rf"{n} rows? taken out of Inputs at row {at}\b", back), back
    assert "put into" not in _diff(tmp_path, A.small(), A.plant(A.small(), ("Inputs", "A12", "A note at the end")), values=False)


def _results(rows, tmp_path, model=None):
    """A model of twelve steps on one sheet and a results sheet with these rows, as the outputs are told."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Work"
    ws["A1"], ws["B1"] = "Sales", 100
    for r in range(2, 14):
        ws.cell(r, 1, f"Step {r}")
        ws.cell(r, 2, f"=B{r - 1}*1.0{r % 7 + 1}+{r}")
    for r in range(20, 26):
        ws.cell(r, 1, f"Try {r}")
        ws.cell(r, 2, f"=B1*{r}/100")
    out = wb.create_sheet("Summary")
    for r, row in enumerate(rows, 1):
        for c, v in enumerate(row, 1):
            out.cell(r, c, v)
    return _firsts(wb, tmp_path)


def _firsts(wb, tmp_path):
    from engines.sheets import effect
    from engines.sheets.graph import Book
    from engines.sheets.qa import values_or_why
    wb.save(tmp_path / "r.xlsx")
    b = Book(load_workbook(tmp_path / "r.xlsx"), values_or_why(tmp_path / "r.xlsx")[0])
    return [(x.where, effect._label(b, x)) for x in effect.outputs(b)]


TRIES = [["Driver", "Range", "{0}, input low", "{0}, input high"]] + [[f"Driver {i}", f"+/- {i} points", f"=Work!B{19 + i}", f"=Work!B{20 + i}"] for i in range(1, 5)]


@pytest.mark.parametrize("name", ["Value per share", "Net income", "IRR", "NPV"])
def test_a_row_of_a_sensitivity_table_is_not_the_answer(name, tmp_path):
    rows = [[name, "=Work!B13"], ["Price today", 90], ["Upside to the price", "=B1/B2-1"], []] + [[str(c).replace("{0}", name) for c in r] for r in TRIES]
    assert _results(rows, tmp_path)[0][0] == "Summary!B1"


@pytest.mark.parametrize("label", ["Value per share, Gordon growth", "Net income (after tax rate change)", "NPV: base growth", "Equity value, tax rate as today"])
def test_what_stands_before_the_comma_says_what_a_result_is(label, tmp_path):
    rows = [["Days in stock", "=Work!B20"], ["Payout (dividends / net income)", "=Work!B21/Work!B22"], [label, "=Work!B13"], ["Difference to 100", "=B3-100"]]
    assert _results(rows, tmp_path)[0][0] == "Summary!B3"


def test_a_sentence_above_a_column_names_nothing(tmp_path):
    prose = "The terminal value is Gordon growth on normalised cash; the exit multiple is used only when somebody asks for it."
    got = _results([["Why", prose], ["Enterprise value", "=Work!B13"], ["Days in stock", "=Work!B20"]], tmp_path)
    assert got[0] == ("Summary!B2", "Enterprise value") and not any("terminal" in lab for _, lab in got), got


def test_a_table_whose_columns_are_the_results_keeps_them(tmp_path):
    """The right ones: two results in the columns of one line, a list with its total, and rows that name their own figure."""
    got = _results([["", "NPV", "IRR"], ["Plant", "=Work!B13", "=Work!B12/1000"]], tmp_path)
    assert [w for w, _ in got[:2]] == ["Summary!B2", "Summary!C2"], got
    got = _results([["Shop", "Net income"], ["North", "=Work!B20"], ["South", "=Work!B21"], ["Total", "=SUM(B2:B3)"]], tmp_path)
    assert got[0][0] == "Summary!B4", got
    got = _results([["Result", "Value"], ["Net income", "=Work!B20"], ["NPV", "=Work!B13"]], tmp_path)
    assert {w for w, _ in got[:2]} == {"Summary!B2", "Summary!B3"}, got


@pytest.mark.parametrize("book, want", [("Example_DCF.xlsx", "Value per share"), ("Example_LBO.xlsx", "MOIC")])
def test_the_answer_of_the_models_the_kit_ships(book, want, tmp_path):
    out, failed = KT.excel_map(str(KT.EXCEL / "examples" / book))
    first = next(ln for ln in out.splitlines() if ln.startswith("- The answer:"))
    assert not failed and want in first.split(" = ")[0], first


def _keyed(across: bool, formula: str, keys, table) -> Workbook:
    """A list whose rows (or columns) each name the entry of a table they take: formula is written for row 2."""
    wb = Workbook()
    ws, t = wb.active, wb.create_sheet("Table")
    ws.title = "List"
    for r, (k, v) in enumerate(table, 1):
        t.cell(r, 1, k)
        t.cell(r, 2, v)
    put = lambda r, c, v: ws.cell(*((c, r) if across else (r, c)), v)
    for c, h in enumerate(("Name", "Key", "Amount", "Result"), 1):
        put(1, c, h)
    for r, k in enumerate(keys, 2):
        put(r, 1, f"Unit {r}")
        put(r, 2, k)
        put(r, 3, 100 * r)
        put(r, 4, formula.replace("KEY", ws.cell(*((2, r) if across else (r, 2))).coordinate).replace("AMOUNT", ws.cell(*((3, r) if across else (r, 3))).coordinate))
    end = len(keys) + 2
    put(end, 1, "Total")
    first, last = (ws.cell(*((4, r) if across else (r, 4))).coordinate for r in (2, end - 1))
    put(end, 4, f"=SUM({first}:{last})")
    return wb


RATES = [("USD", 1), ("EUR", 1.1), ("PEN", 0.27)]


@pytest.mark.parametrize("across, formula, keys, table", [
    (False, "=AMOUNT*VLOOKUP(KEY,Table!$A$1:$B$3,2,FALSE)", ["PEN", "EUR", "USD"], RATES),
    (False, "=AMOUNT*INDEX(Table!$B$1:$B$3,MATCH(KEY,Table!$A$1:$A$3,0))", ["A", "B", "B", "C"], [("A", 0.01), ("B", 0.02), ("C", 0.05)]),
    (True, "=AMOUNT*INDEX(Table!$B$1:$B$3,MATCH(KEY,Table!$A$1:$A$3,0))", ["PEN", "EUR", "USD"], RATES),
    (False, '=IF(KEY="yes",AMOUNT,0)', ["yes", "no", "yes"], RATES)])
def test_the_key_of_a_row_is_no_switch(across, formula, keys, table, tmp_path):
    text, bad = KT.excel_map(_save(tmp_path, _keyed(across, formula, keys, table)))
    assert not bad and "A choice" not in text, text[:1800]


def test_switches_that_stand_below_each_other_stay_switches(tmp_path):
    wb = Workbook()
    ws, m = wb.active, wb.create_sheet("Model")
    ws.title = "Inputs"
    for r, row in enumerate([("Demand case (1 low, 2 base, 3 high)", 2), ("Cost case (1 low, 2 base, 3 high)", 2), ("Currency shown", "EUR"), ("Sales", 500), ("Costs", 300)], 1):
        for c, v in enumerate(row, 1):
            ws.cell(r, c, v)
    for r, row in enumerate([("Sales", "=Inputs!B4*CHOOSE(Inputs!$B$1,0.9,1,1.1)"), ("Costs", "=Inputs!B5*CHOOSE(Inputs!$B$2,0.9,1,1.1)"),
                             ("Rate", '=IF(Inputs!$B$3="EUR",1,1.1)'), ("Net income", "=(B1-B2)*B3")], 1):
        for c, v in enumerate(row, 1):
            m.cell(r, c, v)
    text, bad = KT.excel_map(_save(tmp_path, wb))
    told = " ".join(ln for ln in text.splitlines() if ln.startswith("- A choice"))
    assert not bad and all(f"Inputs!B{r}" in told for r in (1, 2)), text[:1800]


def test_a_file_without_results_is_not_said_to_have_none(tmp_path, monkeypatch):
    """Written by a program, never opened in Excel, and no LibreOffice here: the answer isn't known. With its results saved the map uses those."""
    broken = tmp_path / "recalc.py"
    broken.write_text('print(\'{"error": "LibreOffice is not here"}\')')
    bare = _save(tmp_path, A.small())
    A.recalculated(bare)
    from engines.sheets.qa import recalc
    monkeypatch.setenv("XLSX_RECALC", str(broken))
    text, bad = KT.excel_map(bare)
    assert not bad and "The answer: not known" in text and "Formula errors: not known" in text and "saved with:" not in text and "stands out" not in text, text[:1500]
    monkeypatch.delenv("XLSX_RECALC")
    (tmp_path / "out").mkdir()
    full = str(recalc(bare, tmp_path / "out"))
    monkeypatch.setenv("XLSX_RECALC", str(broken))
    text, bad = KT.excel_map(full)
    assert not bad and "The answer: Summary!B" in text and "The values are those the file was saved with" in text, text[:1500]


def test_a_whole_number_put_in_a_cell_that_holds_a_share_is_named(tmp_path):
    """8 where 0.1 stands is 800%, and the results came back 77 times as large without a word."""
    assert "8 means 800% in this cell" in _whatif(tmp_path, A.small(), ["Inputs!B2=8"])
    for sets in (["Inputs!B2=8%"], ["Inputs!B2=0.08"], ["Model!B2=8"]):
        assert "means" not in _whatif(tmp_path, A.small(), sets), sets


def test_a_result_in_percent_moves_by_points(tmp_path):
    wb = A.small()
    wb["Summary"]["A9"], wb["Summary"]["B9"] = "Margin 2027", "=Model!D7/Model!D2+Inputs!B2"
    wb["Summary"]["B9"].number_format = "0.0%"
    text = _whatif(tmp_path, wb, ["Inputs!B2=0.08"], watch="Summary!B9, Summary!B1")
    line = {c: next(x for x in text[text.index("Watched"):].splitlines() if c in x) for c in ("Summary!B9", "Summary!B1")}
    assert "-2.1 points" in line["Summary!B9"] and "%" in line["Summary!B1"] and "point" not in line["Summary!B1"], text


def test_the_results_of_a_renamed_sheet_are_compared_and_those_of_a_new_one_named(tmp_path):
    """The ten figures that moved on the renamed sheet were left out without a word."""
    def renamed(growth):
        wb = A.small()
        wb["Model"].title = "P&L"
        for r in wb["Summary"].iter_rows():
            for c in r:
                c.value = c.value.replace("Model!", "'P&L'!") if isinstance(c.value, str) else c.value
        wb["Inputs"]["B2"] = growth
        return wb
    old = _save(tmp_path, A.small(), "a.xlsx")
    same = A.small()
    same["Inputs"]["B2"] = 0.12
    count = lambda t: re.search(r"moved after recalculation: (\d+)", t)[1]  # noqa: E731
    plain, _ = KT.excel_diff(old, _save(tmp_path, same, "b.xlsx"))
    text, _ = KT.excel_diff(old, _save(tmp_path, renamed(0.12), "c.xlsx"))
    assert "Model is now P&L" in text and count(text) == count(plain) and "'P&L'!D7" in text, text
    more = A.small()
    more.create_sheet("Extra")["A1"] = "=Model!D7*2"
    assert "Not compared: the results on Extra" in KT.excel_diff(old, _save(tmp_path, more, "d.xlsx"))[0]


def test_a_target_that_comes_back_is_no_answer_and_a_count_of_years_needs_no_source(tmp_path):
    """Debt sized to a DSCR of 1.3x gives a DSCR of 1.3x: the map called that the answer, and the return on the equity a side figure."""
    from engines.sheets import expert
    Y = range(2026, 2032)
    cs = "BCDEFG"
    wb = A.book(Inputs=[["Input", "Value"], ["Target DSCR", 1.3], ["Cash flow in the first year (USD m)", 26], ["Growth", 0.02], ["Equity paid in (USD m)", 30], ["Years of construction", 2]],
                Model=[["USD m", *Y], ["Cash flow for debt service", "=Inputs!B3", *[f"={p}2*(1+Inputs!$B$4)" for p in cs[:-1]]], ["Debt service", *[f"=-{c}2/Inputs!$B$2" for c in cs]],
                       ["DSCR", *[f"=-{c}2/{c}3" for c in cs]], ["Cash flow to equity", "=B2+B3-Inputs!B5", *[f"={c}2+{c}3" for c in cs[1:]]], ["Lowest DSCR", "=MIN(B4:G4)"], ["Equity IRR", "=IRR(B5:G5)"]])
    for c in ("B6", "B2"):
        wb["Inputs"][c].font = Font(color="0000FF")
    path = _save(tmp_path, wb)
    text, _ = KT.excel_map(path)
    assert "- The answer: Model!B7, Equity IRR" in text, text[:900]
    said = " ".join(f["said"] for f in expert.questions(path, "", None) if f["asks"] == "source")
    assert "Target DSCR" in said and "Years of construction" not in said, said


# --------------------------------------------------------------------------- diff: a line is compared with itself, wherever it stands now
def _lines(names, values, total=False):
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    for r, (n, v) in enumerate(zip(names, values), 1):
        ws.append([n, v, f"=B{r}*2"])
    if total:
        ws.append(["Total", None, f"=SUM(C1:C{len(names)})"])
    return wb


EIGHT = [f"Line {k}" for k in range(1, 9)]
TENS = [10 * k for k in range(1, 9)]


@pytest.mark.parametrize("names, values", [
    (EIGHT[:3] + ["New"] + EIGHT[3:], TENS[:3] + [7] + TENS[3:]),
    (EIGHT[:1] + ["New"] + EIGHT[1:5] + ["Newer"] + EIGHT[5:], TENS[:1] + [7] + TENS[1:5] + [9] + TENS[5:]),
    (EIGHT[:2] + EIGHT[3:], TENS[:2] + TENS[3:]),
    (EIGHT[:2] + ["New"] + EIGHT[2:6] + EIGHT[7:], TENS[:2] + [7] + TENS[2:6] + TENS[7:]),          # one in, one out: the sheet is as long as before
    (EIGHT[::-1], TENS[::-1])])
def test_a_line_that_only_moved_has_no_move_of_its_result(names, values, tmp_path):
    text = _diff(tmp_path, _lines(EIGHT, TENS), _lines(names, values))
    moved = text.split("Main results")[1]
    assert "moved after recalculation: 0" in moved and "%" not in moved, moved


def test_a_real_move_beside_a_new_row_is_told_with_its_own_figures(tmp_path):
    values = TENS[:3] + [7] + TENS[3:]
    values[5] = 55
    text = _diff(tmp_path, _lines(EIGHT, TENS, total=True), _lines(EIGHT[:3] + ["New"] + EIGHT[3:], values, total=True))
    assert re.search(r"Plan!C6\s+Line 5\s+100 -> 110", text) and re.search(r"Plan!C10\s+Total\s+720 -> 744", text) and "moved after recalculation: 2" in text, text
    assert "Not compared: 1 result in rows or columns that only one of the two files has" in text, text


def test_a_column_put_in_leaves_the_others_as_they_were(tmp_path):
    def make(months):
        wb = Workbook()
        ws = wb.active
        ws.append(["Line", *months])
        ws.append(["Sales", *[100 * len(m) + ord(m[0]) for m in months]])
        ws.append(["Twice", *[f"={chr(66 + k)}2*2" for k in range(len(months))]])
        return wb
    text = _diff(tmp_path, make(["Jan", "March", "April"]), make(["Jan", "February", "March", "April"]))
    assert "moved after recalculation: 0" in text, text


def test_a_line_with_a_new_name_is_still_compared(tmp_path):
    text = _diff(tmp_path, _lines(EIGHT, TENS), _lines(EIGHT[:3] + ["Another name"] + EIGHT[4:], TENS[:3] + [45] + TENS[4:]))
    assert re.search(r"Plan!C4\s+Another name\s+80 -> 90", text) and "moved after recalculation: 1" in text and "Not compared: 1" not in text, text


# --------------------------------------------------------------------------- a circle that the file has settled and this computer can't
def _loan(path, saved=True, iterate=None, more=()):
    """Interest on the average of the opening and the closing balance. The closing is 789.47, and the file holds it."""
    wb = Workbook()
    w = wb.active
    w.title = "Loan"
    for r in (("Opening", 1000), ("Cash", 300), ("Interest", "=(B1+B4)/2*0.1"), ("Closing", "=B1-B2+B3"), ("Multiple", "=B4/100"), *more):
        w.append(r)
    wb.calculation.iterate = iterate
    wb.save(path)
    if saved:
        c = 750 / 0.95
        with zipfile.ZipFile(path) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        xml = parts["xl/worksheets/sheet1.xml"].decode()
        for at, v in {"B3": (1000 + c) / 20, "B4": c, "B5": c / 100}.items():
            xml, n = re.subn(rf'(<c r="{at}"[^>]*><f>[^<]*</f>)<v\s*/?>(?:</v>)?', rf"\g<1><v>{v}</v>", xml)
            assert n == 1, xml
        parts["xl/worksheets/sheet1.xml"] = xml.encode()
        with zipfile.ZipFile(path, "w") as z:
            for n, data in parts.items():
                z.writestr(n, data)
    return str(path)


def test_the_result_of_a_circle_is_shown_as_the_file_holds_it(tmp_path):
    p = _loan(tmp_path / "l.xlsx")
    text, bad = KT.excel_map(p)
    first = _short(text)
    assert not bad and "Loan!B5, Multiple = 7.89474 (as saved)" in first and "#VALUE!" not in text, text
    assert "3 results could not be worked out again here (Loan!B3, Loan!B4, Loan!B5)" in first and "iteration is switched off" in first and "1 circular reference" in first, first
    text, bad = KT.excel_trace(p, "Loan!B5")
    assert not bad and "7.89" in text and "could not be worked out again" in text, text


def test_a_circle_without_a_saved_result_and_an_error_outside_it_stay_errors(tmp_path):
    text, _ = KT.excel_map(_loan(tmp_path / "l.xlsx", saved=False))
    assert "as saved" not in text and "could not be worked out again" not in text and "with an error value" in text, text
    text, _ = KT.excel_map(_loan(tmp_path / "m.xlsx", more=[("Wrong", "=B1/0")]))
    assert "Loan!B6 #DIV/0!" in text and "3 results could not be worked out again" in text, text


def test_a_workbook_that_works_out_says_nothing_of_saved_results(tmp_path):
    text, _ = KT.excel_map(_loan(tmp_path / "l.xlsx", iterate=True))
    assert "as saved" not in text and "could not be worked out again" not in text and "Loan!B5, Multiple = 7.89" in text, text
    assert "as saved" not in _map(tmp_path, A.small())
