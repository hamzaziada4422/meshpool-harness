"""excel_audit gives the same findings as the check at the end of a turn, the largest effect first, and says of a sound model that nothing wrong was
found (30 Dec 2026: it named none of the slips it was given, and told a person whose model was sound of "11 issue(s) to fix", all of them
colours). What it could not check it says, in one plain sentence."""
import json
import re

import pytest
from openpyxl.styles import Font

import audit_books as A
from engines.forge.common import find_soffice
from engines.office_kits import tools as KT

needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
FAULT_WORDS = r"(?i)\bissue\(?s?\)?\b.*\bfix|findings to fix|must fix|AUDIT FOUND"


def _audit(tmp_path, wb, name="Model.xlsx") -> str:
    wb.save(tmp_path / name)
    text, bad = KT.excel_audit(str(tmp_path / name))
    assert not bad, text
    return text


@needs_office
@pytest.mark.parametrize("name", A.SLIPS)
def test_each_slip_is_named_with_its_cell_and_its_repair(name, tmp_path):
    sheet, cell, _, repair = A.SLIPS[name]
    text = _audit(tmp_path, A.plant(A.small(), A.SLIPS[name]))
    text = "\n".join(x for x in text.splitlines() if not re.search(r"General format|in green|in blue", x))      # a list of looks names every cell
    want = str(repair).lstrip("=").replace("$", "")
    after = [text[m.end():m.end() + 400].replace("$", "") for m in re.finditer(rf"{sheet}!{cell}(?!\d)", text)]
    assert after, text
    assert any(want in x for x in after), (want, text)


@needs_office
def test_all_slips_come_with_the_largest_effect_first(tmp_path):
    text = _audit(tmp_path, A.plant(A.small(), *A.SLIPS.values()))
    places = {n: re.search(rf"{s[0]}!{s[1]}(?!\d)", text) for n, s in A.SLIPS.items()}
    assert [n for n, m in places.items() if not m] == [], text
    from engines.sheets import audit
    weights = [f["weight"] for f in audit.report(str(tmp_path / "Model.xlsx"))["findings"]]
    assert len(weights) >= 6 and weights == sorted(weights, reverse=True)
    assert places["10 typed for 10%"].start() < places["label says 2027, cell takes 2026"].start()      # 10 for 10% moves every figure


@needs_office
def test_the_effect_is_in_the_text_with_the_result_it_changes(tmp_path):
    text = _audit(tmp_path, A.plant(A.small(), A.SLIPS["total skips a line"]))
    assert "Net 2027" in text and re.search(r"23\.4\d|23\.5", text) and re.search(r"27\.2", text), text


@needs_office
def test_the_same_findings_as_at_the_end_of_a_turn(tmp_path):
    from engines.sheets import audit, shake
    A.plant(A.small(), *list(A.SLIPS.values())[:3]).save(tmp_path / "m.xlsx")
    found, _ = shake.check(str(tmp_path / "m.xlsx"))
    got = audit.report(str(tmp_path / "m.xlsx"))
    assert found and {(f["rule"], f["where"]) for f in got["findings"]} == {(f["rule"], f["where"]) for f in found}


# ------------------------------------------------------------------------------------------------ sound workbooks
@needs_office
@pytest.mark.parametrize("name", ["small", "lender_case", "average_interest", "two_currencies", "tracker", "plan_bakery", "plan_clinic"])
def test_a_sound_workbook_has_nothing_wrong(name, tmp_path):
    text = _audit(tmp_path, A.SOUND[name]())
    assert "nothing wrong found" in text.lower(), text
    assert not re.search(FAULT_WORDS, text), text


@needs_office
def test_looks_are_said_last_and_never_counted_as_wrong(tmp_path):
    """Blue inputs in one place and black in another is a matter of looks."""
    wb = A.plant(A.lender_case(), ("Model", "D7", 80))
    wb["Inputs"]["B2"].font = Font(color="FF0000FF")
    text = _audit(tmp_path, wb)
    slip, looks = re.search(r"Model!D7(?!\d)", text), re.search(r"(?i)colou?r|looks|layout|blue", text)
    assert slip, text
    assert not looks or slip.start() < looks.start(), text
    count = re.search(r"(?i)\b(\d+)\s+(?:fault|finding|issue|problem|thing)", text)
    assert not count or int(count[1]) == 1, text


# ------------------------------------------------------------------------------------------------ what was not checked
@needs_office
def test_hidden_sheets_are_audited_and_named_as_hidden(tmp_path):
    wb = A.plant(A.small(), A.SLIPS["total skips a line"])
    wb["Model"].sheet_state = "hidden"
    text = _audit(tmp_path, wb)
    assert re.search(r"Model!D5(?!\d)", text) and re.search(r"(?i)hidden[^.\n]*\bModel\b|\bModel\b[^.\n]*hidden", text), text


def _no_office(monkeypatch):
    from engines.sheets import qa
    monkeypatch.setattr(qa, "values_or_why", lambda path: (None, "LibreOffice is not installed"))
    monkeypatch.setattr(KT, "_run", lambda *a, **k: ("  recalculation did not run: LibreOffice is not installed\nERRORS       1", 1))


def test_without_libreoffice_it_says_so_in_one_sentence_and_blames_no_file(tmp_path, monkeypatch):
    A.small().save(tmp_path / "m.xlsx")
    _no_office(monkeypatch)
    text, bad = KT.excel_audit(str(tmp_path / "m.xlsx"))
    assert not bad and re.search(r"(?i)not (?:be )?recalculated|could not recalculate", text), text
    assert "nothing wrong found" not in text.lower() and "Traceback" not in text
    from engines.sheets import audit
    assert audit.report(str(tmp_path / "m.xlsx"))["not_checked"]


@pytest.mark.parametrize("what", ["damaged", "not a workbook"])
def test_a_file_that_does_not_open_gets_one_plain_sentence(what, tmp_path):
    p = tmp_path / "m.xlsx"
    A.small().save(p)
    data = p.read_bytes()
    p.write_bytes(data[: len(data) // 2] if what == "damaged" else b"name;amount\nrent;12\n")
    text, _ = KT.excel_audit(str(p))
    assert "Traceback" not in text and "Error:" not in text and len(text) < 400, text
    assert re.search(r"(?i)(?:not|n't) (?:be )?open|damaged|can(?:no|')t (?:be )?read", text), text


@needs_office
def test_a_workbook_that_is_too_large_says_what_was_left_out(tmp_path, monkeypatch):
    from engines.sheets import audit, graph
    monkeypatch.setattr(graph, "MAX_CELLS", 20)
    A.small().save(tmp_path / "m.xlsx")
    got = audit.report(str(tmp_path / "m.xlsx"))
    assert any(re.search(r"(?i)too (?:many|large)", f"{x['what']} {x['why']}") for x in got["not_checked"]), got["not_checked"]
    assert "nothing wrong found" not in audit.words(got).lower()


@needs_office
def test_the_report_holds_its_parts_and_can_be_kept(tmp_path):
    from engines.sheets import audit, logic
    A.lender_case().save(tmp_path / "m.xlsx")
    got = audit.report(str(tmp_path / "m.xlsx"))
    assert {"findings", "outputs", "checked", "not_checked", "style"} <= set(got)
    assert got["findings"] == [] and set(got["checked"]) <= set(logic.KINDS.values()) and len(got["checked"]) >= 15
    json.dumps(got, default=str)


@needs_office
def test_the_audit_changes_nothing_in_the_file(tmp_path):
    p = tmp_path / "m.xlsx"
    A.plant(A.small(), A.SLIPS["total skips a line"]).save(p)
    before = p.read_bytes()
    assert not KT.excel_audit(str(p))[1]
    assert p.read_bytes() == before


# ------------------------------------------------------------------------------------------------ what the workbook rules prove
def _report(tmp_path, wb):
    from engines.sheets import audit
    wb.save(tmp_path / "m.xlsx")
    got = audit.report(str(tmp_path / "m.xlsx"))
    return got, audit.words(got)


def _with(*slips):
    return A.plant(A.lender_case(), *slips)


@needs_office
@pytest.mark.parametrize("slip, code, cause", [
    (("Model", "D7", "=(D5+D6)/Inputs!B20"), "#DIV/0!", "Inputs!B20, which is empty"),
    (("Model", "E7", "=#REF!*2"), "#REF!", "deleted"),
    (("Inputs", "B4", "n/a"), "#VALUE!", "Inputs!B4, which holds the text 'n/a'"),
    (("Model", "E7", "=E5*margin_x"), "#NAME?", "'margin_x'"),
    (("Model", "E7", "=E5*Budget!B4"), "#", "'Budget'"),                      # #REF! or #NAME?, as the version has it
    (("Model", "E3", "#N/A"), "#N/A", "a value and no formula"),
    (("Summary", "B5", '=VLOOKUP("Rent",Inputs!A2:B8,2,FALSE)'), "#N/A", "does not find it"),
    (("Summary", "B5", "=SUMM(Model!B5:G5)"), "#NAME?", "no function SUMM")])
def test_an_error_is_told_once_at_the_cell_that_causes_it(slip, code, cause, tmp_path):
    got, text = _report(tmp_path, _with(slip))
    found = [f for f in got["findings"] if f["rule"] == "error_value"]
    assert len(found) == 1 and found[0]["level"] == "fault" and code in found[0]["said"] + text, text
    assert cause in found[0]["why"], found[0]["why"]
    assert found[0]["where"] == f"{slip[0]}!{slip[1]}" or slip[0] == "Inputs", found[0]["where"]
    assert "#VALUE!, 20" not in text and f"'{code}" not in text.replace("'n/a'", ""), text              # an error value names nothing


@needs_office
def test_an_error_in_the_result_comes_before_a_slip_that_changes_it_a_little(tmp_path):
    got, _ = _report(tmp_path, _with(("Model", "G7", "=G5/Inputs!B20"), ("Model", "C12", "=-Inputs!$B$7*1.01")))
    assert got["findings"][0]["rule"] == "error_value" and got["findings"][0]["weight"] >= 1


@needs_office
@pytest.mark.parametrize("cell", ["=IF(Model!B7>0,NA(),1)", "=IFERROR(1/0,0)", '="#1 of "&3'])
def test_an_error_that_is_meant_or_caught_is_no_fault(cell, tmp_path):
    got, text = _report(tmp_path, _with(("Summary", "B5", cell)))
    assert got["findings"] == [] and "Nothing wrong found" in text, text


@needs_office
@pytest.mark.parametrize("cell, word", [('=BDP("ACME US Equity","PX_LAST")', "BDP"), ("=_xlfn.NOTYETKNOWN(Model!B5)", "NOTYETKNOWN")])
def test_what_only_this_computer_can_not_work_out_is_no_fault_of_the_file(cell, word, tmp_path):
    got, text = _report(tmp_path, _with(("Summary", "B5", cell)))
    assert got["findings"] == [] and any(word in x["what"] + x["why"] and "Summary!B5" in x["why"] for x in got["not_checked"]), text


@needs_office
def test_a_link_to_another_file_is_asked_about_and_named_as_not_checked(tmp_path):
    """The figure can't be checked and may be missing on another computer: a question, as at the end of a turn, never a fault."""
    got, text = _report(tmp_path, _with(("Summary", "B5", "=[1]Budget!$B$4")))
    assert [(f["where"], f["level"], f["kind"]) for f in got["findings"]] == [("Summary!B5", "question", "link to another file")], text
    assert "Nothing wrong found" in text and "Summary!B5 reads another file, which was not opened" in text, text


@needs_office
def test_the_report_says_what_was_compared_and_what_no_comparison_shows(tmp_path):
    """A list of the slips "looked for" stood under files that had one of them. A figure in another unit than its label says is not seen, and that is said."""
    text = _report(tmp_path, _with(("Summary", "B5", "=Model!B5")))[1]
    line = next(x for x in text.splitlines() if x.startswith("- compared: "))
    done = line.partition(": ")[2].split("; ")
    assert len(set(done)) == len(done) >= 5 and "looked for" not in text, line
    assert "another unit than its label says" in text.partition("Not checked")[2], text


CIRCLE = [("Model", f"{c}8", f"=-AVERAGE({c}11,{c}13)*Inputs!$B$5") for c in "BCDEFG"] + [("Model", f"{c}12", f"=-Inputs!$B$7+{c}10*0.1") for c in "BCDEFG"]


@needs_office
@pytest.mark.parametrize("slips", [CIRCLE, [("Model", "D7", "=D5+D6+D7*0")], [("Inputs", "B2", "=Model!G5/1000"), ("Inputs", "B9", "=B2")]])
def test_a_circle_is_a_fault_when_iteration_is_off_and_told_once(slips, tmp_path):
    got, text = _report(tmp_path, _with(*slips))
    found = [f for f in got["findings"] if f["rule"] in ("circle", "circular")]
    assert len(found) == 1 and found[0]["level"] == "fault" and not [f for f in got["findings"] if f["rule"] == "error_value"], text


@needs_office
def test_a_circle_with_iteration_on_is_a_question_or_nothing(tmp_path):
    wb = _with(*CIRCLE)
    wb.calculation.iterate = True
    got, text = _report(tmp_path, wb)
    assert [f["level"] for f in got["findings"] if f["rule"] in ("circle", "circular")] == ["question"], text
    wb["Inputs"]["A12"] = "Interest on the average balance: iterative calculation is switched on for it"
    got, text = _report(tmp_path, wb)
    assert not [f for f in got["findings"] if f["rule"] in ("circle", "circular")], text


def _balance(gap="", total="Total liabilities and equity"):
    return A.book(Balance=[("USD m", 2025, 2026, 2027), ("Cash", 10, "=B2+5", "=C2+5"), ("Plant", 90, 90, 90), ("Total assets", "=B2+B3", "=C2+C3", "=D2+D3"), ("Debt", 40, 40, 40),
                           ("Total liabilities", "=B5", "=C5", "=D5"), ("Total equity", 60, "=B7+5", f"=C7+5{gap}"), (total, "=B6+B7", "=C6+C7", "=D6+D7")])


@needs_office
def test_a_balance_that_is_off_is_told_once_and_one_that_ties_is_not(tmp_path):
    got, text = _report(tmp_path, _balance("+7"))
    assert len([f for f in got["findings"] if f["level"] == "fault"]) == 1 and "Balance!D" in text and "7 apart" in text, text
    got, text = _report(tmp_path, _balance())
    assert got["findings"] == [], text


@needs_office
def test_a_check_that_fails_is_told_and_follows_from_the_slip_behind_it(tmp_path):
    got, text = _report(tmp_path, _with(("Checks", "B2", '=IF(ABS(Model!G13-(Inputs!B6-5*Inputs!B7))<0.01,"OK","ERROR")')))
    assert [(f["rule"], f["where"]) for f in got["findings"]] == [("check_fails", "Checks!B2")], text
    got, text = _report(tmp_path, _with(("Model", "E12", "=-Inputs!$B$7*1.5")))                          # half as much again paid back in one year may be meant; the check is what fails
    assert [(f["where"], f["level"], f["fix"]) for f in got["findings"]] == [("Checks!B2", "fault", None), ("Model!E12", "question", None)], text
    got, text = _report(tmp_path, _with(("Model", "E12", -70)))                                          # typed over the formula, which breaks the roll of the debt
    assert [f["where"] for f in got["findings"]] == ["Model!E12"] and "Checks!B2" in text and "Gone with these repairs" in text, text


@needs_office
@pytest.mark.parametrize("formula, asked", [('=IF(Model!E13<200,"OK","BREACH")', True), ('=IF(Model!E13<300,"OK","BREACH")', False), ("=IF(OR(Inputs!B6=1,Inputs!B6=400),0,1)", False)])
def test_a_limit_that_is_missed_is_a_result_and_no_fault(formula, asked, tmp_path):
    got, text = _report(tmp_path, _with(("Checks", "A3", "Debt at the end of 2028 below the limit"), ("Checks", "B3", formula)))
    assert not [f for f in got["findings"] if f["level"] == "fault"] and "Nothing wrong found" in text, text
    assert bool([f for f in got["findings"] if f["where"] == "Checks!B3"]) == asked, text


@needs_office
def test_few_formulas_and_none(tmp_path):
    got, text = _report(tmp_path, A.book(Sheet1=[("Price", 1), ("Pieces", 0), ("Each", "=B1/B2"), ("Two", "=B3+1")]))
    assert [f["where"] for f in got["findings"]] == ["Sheet1!B3"] and "make no model" in text, text
    got, text = _report(tmp_path, A.book(Guests=[("Name", "Table"), ("Ada", 1), ("Ben", 2)]))
    assert got["findings"] == [] and "has no formulas" in text, text


@needs_office
def test_a_file_with_figures_is_audited_without_libreoffice_and_says_what_it_rests_on(tmp_path, monkeypatch):
    from engines.sheets import audit, qa
    _with(("Model", "D7", 80), ("Summary", "B5", "=B1/Inputs!B20")).save(tmp_path / "bare.xlsx")
    (tmp_path / "out").mkdir()
    full = qa.recalc(str(tmp_path / "bare.xlsx"), str(tmp_path / "out"))            # as Excel saves it, with its figures
    for why, word in (("LibreOffice is not installed", "could not run on this machine"), ("LibreOffice could not recalculate the workbook: it did not finish in time", "did not finish in time")):
        monkeypatch.setattr(qa, "values_or_why", lambda path, why=why: (None, why))
        got = audit.report(full)
        text = audit.words(got)
        assert {f["where"] for f in got["findings"]} >= {"Model!D7", "Summary!B5"} and word in text and "saved with" in text, text
        assert all(f["effect"] is None and f["effect_why"] for f in got["findings"]) and "not a problem with the workbook" in text
    A.lender_case().save(tmp_path / "bare.xlsx")
    assert "nothing wrong found" not in audit.words(audit.report(str(tmp_path / "bare.xlsx"))).lower()


@needs_office
def test_macros_pivots_and_very_hidden_sheets_are_named(tmp_path):
    import zipfile

    from engines.sheets import audit
    wb = _with(("Model", "D7", 80))
    wb["Model"].sheet_state = "veryHidden"
    wb["Inputs"].protection.sheet = True
    wb.save(tmp_path / "m.xlsx")
    with zipfile.ZipFile(tmp_path / "m.xlsx", "a") as z:
        z.writestr("xl/vbaProject.bin", b"x")
        z.writestr("xl/pivotTables/pivotTable1.xml", b"<x/>")
    got = audit.report(str(tmp_path / "m.xlsx"))
    assert {"macros", "pivot tables"} <= {x["what"] for x in got["not_checked"]} and got["hidden"] == ["Model"], got["not_checked"]
    assert "Model!D7" in [f["where"] for f in got["findings"]], audit.words(got)


# ------------------------------------------------------------------------------------------------ the files it can't read
@pytest.mark.parametrize("data, word", [(b"", "empty"), (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600, ".xls format"),
                                        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + "EncryptedPackage".encode("utf-16-le"), "password"), (b"%PDF-1.7 a report", "not an Excel workbook")])
def test_a_file_of_another_kind_is_named_as_what_it_is(data, word, tmp_path):
    p = tmp_path / "m.xlsx"
    p.write_bytes(data)
    text, bad = KT.excel_audit(str(p))
    assert bad and word in text and len(text) < 300 and text.count(". ") <= 1, text


def test_a_binary_workbook_and_a_zip_of_something_else(tmp_path):
    import zipfile
    for name, word in (("xl/workbook.bin", ".xlsb"), ("word/document.xml", "not an Excel workbook")):
        with zipfile.ZipFile(tmp_path / "m.xlsx", "w") as z:
            z.writestr(name, "x")
        text, bad = KT.excel_audit(str(tmp_path / "m.xlsx"))
        assert bad and word in text, text


# ------------------------------------------------------------------------------------------------ looks
@needs_office
def test_looks_follow_the_habits_of_the_file(tmp_path):
    """Inputs in black are how this file is; one black input among coloured ones, or one coloured formula, is said, and a year never."""
    got, _ = _report(tmp_path, A.lender_case())
    assert not [x for x in got["style"] if "colour" in x], got["style"]
    wb = A.lender_case()
    for r in range(2, 8):
        wb["Inputs"][f"B{r}"].font = Font(color="FFC00000")
    wb["Model"]["D7"].font = Font(color="FFC00000")
    got, text = _report(tmp_path, wb)
    colours = " ".join(x for x in got["style"] if "colour" in x)
    assert "Inputs!B8" in colours and "Model!D7" in colours and "Inputs!B3" not in colours and "Model!B1" not in colours, got["style"]
    assert "Nothing wrong found" in text


def test_many_findings_stay_readable_and_the_rest_is_counted():
    from engines.sheets import audit
    found = [{"rule": "typed", "kind": "typed over a formula", "level": "fault" if n < 150 else "question", "where": f"Unit {n}!D{n + 3}", "said": f"{n} is typed between formulas" + " and more words" * 5, "why": "It is so",
              "should": "Put it back", "message": f"Unit {n}!D{n + 3}: x", "fix": {"cell": f"Unit {n}!D{n + 3}", "formula": "=C4*2"}, "effect": None, "effect_why": "not known", "weight": 0.0} for n in range(200)]
    text = audit.words({"file": "m.xlsx", "findings": found, "outputs": [], "checked": ["wrong sign"], "not_checked": [{"what": "macros", "why": "they were not read"}], "style": ["a look"], "sheets": ["A"], "hidden": ["A"],
                        "formulas": 900, "cells": 999})
    assert len(text) < KT.MAX_TEXT and "150 faults and 50 questions" in text and "hidden sheet read too: A" in text and "macros" in text and text.rstrip().endswith("a look")
    more = re.search(r"and (\d+) more, not listed here", text)
    assert more and int(more[1]) == 200 - len(re.findall(r"(?m)^\d+\. ", text)), text
