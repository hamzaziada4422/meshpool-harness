"""Every figure typed into a workbook that a chat writes has its source or its reason (31 Dec 2026: an input with an empty source left without a
word, and a source was loose text that led nowhere).

Doors: sheet.py of the skill excel-model.
  b.source(name, file=, page=, cell=, quote=, date=, url=, read=, other=(value, source, why))   what stands behind an input
  b.assumption(why)                                                                             a figure the writer chose, with the reason
  s.inputs([(name, value, format, one of these or plain text)], info=[names])                   info: shown to be read, no formula takes it up
  b.save(path)                                                                                  writes the sheet Sources and returns what it has to say"""
import datetime as dt
import hashlib
import importlib.util
import re
from pathlib import Path

import pytest
from openpyxl import load_workbook

import build_desk as D

SKILLS = Path(__file__).resolve().parents[1] / "defaults" / "skills"
spec = importlib.util.spec_from_file_location("sheet", SKILLS / "excel-model" / "sheet.py")
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)


def _made(tmp_path, items, use=None, **kw):
    """(what save() said, the workbook): a sheet of inputs built by items(book), and a sheet that takes up those named in `use` (all of them)."""
    b = K.Book()
    x = b.sheet("Inputs", "Inputs of the plan").inputs(items(b), **kw)
    b.sheet("Plan", "What the plan gives").table(["Line", "2027"], [[n, "=" + x[n] + "*2"] for n in (x if use is None else use)])
    said = "\n".join(map(str, b.save(tmp_path / "Plan.xlsx") or []))
    return said, load_workbook(tmp_path / "Plan.xlsx")


def _input(wb, name):
    ws = wb["Inputs"]
    return ws[D.find(ws, name, exact=True).row]


# ------------------------------------------------------------------------------------------------ what has no source
@pytest.mark.parametrize("source", ["", None], ids=["an empty text", "nothing"])
def test_an_input_without_a_source_is_named(source, tmp_path):
    said, _ = _made(tmp_path, lambda b: [("Rent", 1200, "#,##0", source), ("Wages", 900, "#,##0", "Payroll list, page 3")])
    assert "Rent" in said and "source" in said.lower() and "Wages" not in said, said


def test_an_input_that_no_formula_reads_is_named(tmp_path):
    said, _ = _made(tmp_path, lambda b: [("Rent", 1200, "#,##0", "Lease"), ("Provision", 517, "#,##0", "Note 20")], use=["Rent"])
    assert "Provision" in said and "Rent" not in said, said


def test_an_input_shown_only_to_be_read_gets_no_word(tmp_path):
    said, _ = _made(tmp_path, lambda b: [("Rent", 1200, "#,##0", "Lease"), ("Shops today", 12, "0", "Annual report")], use=["Rent"], info=["Shops today"])
    assert said == ""


def test_an_input_read_through_a_range_or_from_a_sheet_written_by_hand_is_taken_up(tmp_path):
    b = K.Book()
    b.sheet("Inputs", "Inputs of the plan").inputs([("Rent", 1200, "#,##0", "Lease"), ("Wages", 900, "#,##0", "Payroll"), ("Price", 5, "0", "Offer")])
    ws = b.wb.create_sheet("Model")
    ws["A1"], ws["B1"], ws["A2"], ws["B2"] = "Costs", "=SUM(Inputs!B4:B5)", "Sales", "=Inputs!$B$6*100"
    at = D.find(b.sheets[0].ws, "Rent").row
    ws["B1"], ws["B2"] = f"=SUM(Inputs!B{at}:B{at + 1})", f"=Inputs!$B${at + 2}*100"
    assert not b.save(tmp_path / "a.xlsx")


# ----------------------------------------------------------------------------------------- from the input to the file
def test_an_input_leads_to_its_source_and_the_source_to_the_file(tmp_path):
    D.word(tmp_path / "Lease of Maadi.docx", "A monthly rent of EGP 1,200.")
    said, wb = _made(tmp_path, lambda b: [("Rent", 1200, "#,##0", b.source("Lease of Maadi", file=tmp_path / "Lease of Maadi.docx", page=7, quote="a monthly rent of EGP 1,200", date=dt.date(2026, 12, 4)))])
    assert said == ""
    to = {D.leads_to(c) for c in _input(wb, "Rent")} - {""}
    assert len(to) == 1 and (to := to.pop()).startswith("Sources!"), to
    row = wb["Sources"][re.search(r"\d+", to.split("!")[1])[0]]
    text = " | ".join(str(c.value) for c in row if c.value is not None)
    for word in ("Lease of Maadi", "7", "a monthly rent of EGP 1,200", "2026"):
        assert word in text, text
    link = next(D.leads_to(c) for c in row if D.leads_to(c))
    assert not Path(link).is_absolute() and D.file_behind(link, tmp_path / "Plan.xlsx").is_file(), link


def test_a_figure_from_the_web_has_its_address_and_the_day_it_was_read(tmp_path):
    _, wb = _made(tmp_path, lambda b: [("Share price", 41.2, "0.00", b.source("Exchange, closing price", url="https://exchange.example/abcd", read=dt.date(2026, 12, 29)))])
    row = next(r for r in wb["Sources"].iter_rows() if any("Exchange" in str(c.value) for c in r))
    assert "https://exchange.example/abcd" in [D.leads_to(c) for c in row]
    assert any(getattr(c.value, "day", None) == 29 or "29 Dec" in str(c.value) or "2026-12-29" in str(c.value) for c in row), [c.value for c in row]


def test_an_assumption_is_called_one_with_its_reason(tmp_path):
    said, wb = _made(tmp_path, lambda b: [("Growth", 0.05, "0.0%", b.assumption("half of last year's, two shops close"))])
    text = " | ".join(str(c.value) for c in _input(wb, "Growth"))
    assert said == "" and "ssumption" in text and "half of last year's, two shops close" in text, (said, text)


def test_an_assumption_without_a_reason_is_named(tmp_path):
    try:
        said, _ = _made(tmp_path, lambda b: [("Growth", 0.05, "0.0%", b.assumption(""))])
    except ValueError as e:
        said = str(e) + " Growth"
    assert "Growth" in said and "reason" in said.lower(), said


def test_two_sources_that_disagree_are_both_shown_with_the_choice(tmp_path):
    _, wb = _made(tmp_path, lambda b: [("Shops", 210, "0", b.source("Annual report", file="report.pdf", page=4, other=(198, "Company website", "the report is audited")))])
    text = "\n".join(D.words_of(ws) for ws in wb.worksheets)
    for word in ("198", "Company website", "the report is audited", "Annual report"):
        assert word in text, text


# ------------------------------------------------------------------------------------------ right files: nothing changes
def test_a_script_with_plain_words_gives_the_same_workbook(tmp_path):
    said, wb = _made(tmp_path, lambda b: [("Rent", 1200, "#,##0", "Offer of 4 December"), ("Growth", 0.05, "0.0%", "Plan of the board, page 2")])
    assert said == "" and wb.sheetnames == ["Inputs", "Plan"]
    assert [c.value for c in _input(wb, "Rent")][:3] == ["Rent", 1200, "Offer of 4 December"]
    assert wb["Inputs"]["B4"].font.color.rgb[-6:] == "0000FF" or wb["Inputs"]["B5"].font.color.rgb[-6:] == "0000FF"


def test_a_figure_worked_out_among_the_inputs_needs_no_source(tmp_path):
    said, _ = _made(tmp_path, lambda b: [("Loan", 560, "#,##0", "Term sheet"), ("Fee", "=B4*2%", "0.0")], use=["Loan", "Fee"])
    assert said == ""


SHIPPED = {"excel-model": "db6e7b01e0e9a87942f015edbac80a186a24e9496b838ed2692a5b12404207bc", "statements-to-excel": "746cbc7172686a7c4c4844fef9f818fe17bb5ab785b3eeca89a65c5d5f37ff24",
           "finance-work": "2719ceb1cb3a0a92af3f0c18a9b990ac433880913e9c95d596983ada750e1e3c"}


@pytest.mark.parametrize("name, print_", [*SHIPPED.items(), ("excel-model", "e351918a2b2da0df73bf55b3c8d516906e6dd26e9f917649ec98cee22bfcd146")])
def test_an_install_with_the_old_guide_gets_the_new_one(name, print_):
    """The text as it was before this part: when the guide changes, its old print is on the list, or an install keeps the old one."""
    from meshpool_harness import skills as SK
    now = hashlib.sha256((SKILLS / name / "SKILL.md").read_bytes()).hexdigest()
    assert now == print_ or print_ in SK.REFRESHED_DEFAULTS[name]


# ------------------------------------------------------------------------------------ what a script does beside the plain way
def test_the_figure_that_is_used_is_read_from_its_input(tmp_path):
    """Beside the figure of the other source stands the input itself, so a changed input is not shown with its old figure."""
    _, wb = _made(tmp_path, lambda b: [("Churn", 0.31, "0.0%", b.source("Billing", other=(0.285, "Investor deck", "billing counts who pays")))])
    row = next(r for r in wb["Sources"].iter_rows() if r[0].value == "Churn")
    assert [c.value for c in row[1:4]] == ["='Inputs'!$B$4", "Billing", 0.285] and row[1].number_format == row[3].number_format == "0.0%"


def test_the_input_that_only_a_second_source_speaks_of_is_still_named_as_unread(tmp_path):
    said, _ = _made(tmp_path, lambda b: [("Rent", 1200, "#,##0", "Lease"), ("Shops", 210, "0", b.source("Annual report", other=(198, "Website", "it is audited")))], use=["Rent"])
    assert "no formula reads Shops" in said, said


def test_a_source_stands_in_any_table_and_on_a_sheet_written_by_hand(tmp_path):
    b = K.Book()
    src = b.source("Annual report 2025", page=41, quote="Revenue 11,500")
    b.sheet("History", "Sales").table(["Line", "2025", "Source"], [["Sales", 11500, src]])
    ws = b.wb.create_sheet("Notes")
    ws["A1"], ws["B1"] = "Debt", 410
    b.cite(ws["C1"], src)
    b.save(tmp_path / "a.xlsx")
    wb = load_workbook(tmp_path / "a.xlsx")
    assert D.leads_to(wb["History"]["C4"]) == D.leads_to(wb["Notes"]["C1"]) == "Sources!A4" and wb["Notes"]["C1"].value == "Annual report 2025, page 41"
    assert sum("Annual report" in str(c.value) for c in wb["Sources"]["A"]) == 1                        # one row, however often it is named


def test_a_copy_saved_elsewhere_leads_to_the_same_file(tmp_path):
    (tmp_path / "أوراق 1").mkdir()
    (tmp_path / "out").mkdir()
    (tmp_path / "أوراق 1" / "عقد #2.txt").write_text("x")
    b = K.Book()
    b.sheet("Inputs", "Inputs").inputs([("Rent", 1200, "#,##0", b.source("Lease", file=tmp_path / "أوراق 1" / "عقد #2.txt"))])
    for p in (tmp_path / "a.xlsx", tmp_path / "out" / "b.xlsx"):
        b.save(p)
        wb = load_workbook(p)
        cell = next(c for r in wb["Sources"].iter_rows() for c in r if D.leads_to(c))
        assert (p.parent / D.leads_to(cell)).is_file() and "%23" in cell.hyperlink.target and "أوراق" in cell.hyperlink.target
        assert wb.sheetnames == ["Inputs", "Sources"] and wb["Sources"].max_row == 5


@pytest.mark.parametrize("use, said", [("=SUM('In & out'!4:4)", ""), ("='IN & OUT'!b4*2", ""), ("=Rent_*2", ""), ('=INDIRECT("\'In & out\'!B"&4)', "used?"), ("=B4", "no formula reads"), ("='In & out'!B40", "no formula reads"),
                                       ('="\'In & out\'!B4"', "no formula reads")])
def test_what_reads_an_input_is_found_however_it_is_written(use, said, tmp_path):
    from openpyxl.workbook.defined_name import DefinedName
    b = K.Book()
    b.sheet("In & out", "Inputs").inputs([("Rent", 1200, "#,##0", "Lease")])
    b.wb.defined_names.add(DefinedName("Rent_", attr_text="'In & out'!$B$4"))
    b.wb.create_sheet("Plan")["A1"] = use
    got = "\n".join(b.save(tmp_path / "a.xlsx"))
    assert said in got if said else got == "", got


def test_an_arabic_book_has_its_sources_in_arabic(tmp_path):
    b = K.Book(rtl=True)
    b.sheet("المدخلات", "المدخلات").inputs([("الإيجار", 1200, "#,##0", b.source("عقد الإيجار", page=7)), ("النمو", 0.05, "0.0%", b.assumption("متوسط سنتين"))])
    b.save(tmp_path / "a.xlsx")
    wb = load_workbook(tmp_path / "a.xlsx")
    assert wb.sheetnames[1] == "المصادر" and wb["المدخلات"]["C4"].value == "عقد الإيجار, صفحة 7" and wb["المدخلات"]["C5"].value == "افتراض: متوسط سنتين"


# --------------------------------------------------------------------------------------------- words from a document
LIVE = '=HYPERLINK("http://example.invalid","Net sales")'


def _live(wb) -> list:
    return [c.coordinate for c in D.cells(wb) if c.data_type == "f" and "HYPERLINK" in str(c.value)]


def test_words_taken_from_a_document_are_never_a_formula(tmp_path):
    """31 Dec 2026: a quote that starts with "=" was written as a live formula, and so was the name of a source or a reason."""
    said, wb = _made(tmp_path, lambda b: [
        ("Rent", 1200, "#,##0", b.source("Lease", page=2, quote=LIVE, other=(1300, LIVE, LIVE))),
        ("Wages", 900, "#,##0", b.source(LIVE)), ("Power", 80, "#,##0", b.source("Bill", cell="=A1+[Page]", quote="plain"))], info=["Wages"])
    assert not _live(wb), _live(wb)
    quoted = [c for c in D.cells(wb) if c.value == LIVE]
    assert len(quoted) >= 4 and all(c.data_type == "s" and c.quotePrefix for c in quoted)
    assert D.find(wb["Sources"], "=A1+[Page]", exact=True), "the words were changed"
    b = K.Book()
    ws = b.wb.create_sheet("By hand")
    b.cite(ws["A1"], b.source(LIVE))
    b.save(tmp_path / "h.xlsx")
    assert not _live(load_workbook(tmp_path / "h.xlsx"))


def test_a_long_quote_that_starts_with_an_equals_sign_is_shown_whole(tmp_path):
    long = "= " + "the rent of the shop rises with the index of the statistics office every January " * 6
    _, wb = _made(tmp_path, lambda b: [("Rent", 1200, "#,##0", b.source("Lease", quote=long)), ("Wages", 900, "#,##0", b.source("Payroll", quote=long[2:]))])
    c, plain = (D.find(wb["Sources"], x, exact=True) for x in (long, long[2:]))
    high = wb["Sources"].row_dimensions
    assert abs(high[c.row].height - high[plain.row].height) <= 15 and high[c.row].height > 40


def test_a_quoted_formula_does_not_count_as_a_reader_of_an_input(tmp_path):
    said, _ = _made(tmp_path, lambda b: [("Rent", 1200, "#,##0", b.source("Old model", quote="=Inputs!B5*12")), ("Wages", 900, "#,##0", "Payroll")], use=["Rent"])
    assert "no formula reads Wages" in said, said


def test_formulas_the_script_writes_stay_formulas(tmp_path):
    b = K.Book()
    x = b.sheet("Inputs", "Inputs").inputs([("Rent", 1200, "#,##0", b.source("Lease", quote="1,200 a month")), ("A year", "=B4*12", "#,##0", "Rent times twelve")])
    b.sheet("Plan", "Plan").table(["Line", "2027"], [["=Inputs!A4", "=" + x["A year"]]], total="Total")
    b.save(tmp_path / "p.xlsx")
    wb = load_workbook(tmp_path / "p.xlsx")
    assert sum(c.data_type == "f" for c in D.cells(wb)) == 4


# ------------------------------------------------------------------------------------------------- a file that is there
def _book(rent=1200):
    b = K.Book()
    x = b.sheet("Inputs", "Inputs").inputs([("Rent", rent, "#,##0", "Lease")])
    b.sheet("Plan", "Plan").table(["Line", "2027"], [["Rent", "=" + x["Rent"] + "*12"]])
    return b


def _rent(path):
    return D.find(load_workbook(path)["Inputs"], "Rent", exact=True).offset(0, 1).value


def test_saving_never_replaces_a_workbook_of_the_person(tmp_path, capsys):
    from openpyxl import Workbook
    theirs = Workbook()
    theirs.active["A1"] = "my own work"
    theirs.save(tmp_path / "Plan.xlsx")
    was = (tmp_path / "Plan.xlsx").read_bytes()
    for rent in (1200, 1300):                                                  # the script is mended and run again
        b = _book(rent)
        assert not b.save(tmp_path / "Plan.xlsx")
        assert "Plan (2).xlsx" in capsys.readouterr().out
    assert (tmp_path / "Plan.xlsx").read_bytes() == was and _rent(tmp_path / "Plan (2).xlsx") == 1300
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Plan (2).xlsx", "Plan.xlsx"]


def test_running_the_script_again_writes_the_same_file(tmp_path):
    for rent in (1200, 1300):
        _book(rent).save(str(tmp_path / "Plan.xlsx"))
        wb = load_workbook(tmp_path / "Plan.xlsx")                             # a script goes over it once more, as the app's own tools do
        wb["Plan"]["A1"] = "Rent by year"
        wb.save(tmp_path / "Plan.xlsx")
    assert _rent(tmp_path / "Plan.xlsx") == 1300 and len(list(tmp_path.iterdir())) == 1


def test_a_workbook_made_here_that_someone_worked_on_since_is_theirs(tmp_path):
    _book().save(tmp_path / "Plan.xlsx")
    wb = load_workbook(tmp_path / "Plan.xlsx")
    wb["Plan"]["D9"], wb.properties.lastModifiedBy = "agreed with Mona", "Karim"                  # what Excel writes when a person saves
    wb.save(tmp_path / "Plan.xlsx")
    _book(1300).save(tmp_path / "Plan.xlsx")
    assert _rent(tmp_path / "Plan.xlsx") == 1200 and _rent(tmp_path / "Plan (2).xlsx") == 1300


def test_a_change_made_with_the_edit_tool_is_not_written_over_by_the_script(tmp_path, monkeypatch, capsys):
    """Review of 1 Jan 2027: plan.xlsx saved, a cell written with edit_office_file, the script run again: the cell was empty and nothing was said."""
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.chdir(tmp_path)
    _book().save(tmp_path / "Plan.xlsx")
    for note in ("agreed with the landlord", "and with the bank"):             # a second change doesn't take the mark away
        said, bad = S.edit_office_file(str(tmp_path / "Plan.xlsx"), [{"op": "set_cell", "sheet": "Plan", "cell": "F31", "value": note}], in_place=True)
        assert not bad, said
    capsys.readouterr()
    for rent in (1300, 1400):
        _book(rent).save(tmp_path / "Plan.xlsx")
        said = capsys.readouterr().out
        assert "Plan.xlsx was changed after this script wrote it" in said and "Plan (2).xlsx" in said, said
    assert load_workbook(tmp_path / "Plan.xlsx")["Plan"]["F31"].value == "and with the bank" and _rent(tmp_path / "Plan.xlsx") == 1200
    assert _rent(tmp_path / "Plan (2).xlsx") == 1400 and len(list(tmp_path.glob("*.xlsx"))) == 2


def test_cells_written_with_write_cells_stay_too(tmp_path, monkeypatch, capsys):
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.chdir(tmp_path)
    _book().save(tmp_path / "Plan.xlsx")
    said, bad = S.write_cells(str(tmp_path / "Plan.xlsx"), "Plan", [{"ref": "F31", "value": "HELLO"}])
    assert not bad, said
    _book(1300).save(tmp_path / "Plan.xlsx")
    assert load_workbook(tmp_path / "Plan.xlsx")["Plan"]["F31"].value == "HELLO" and _rent(tmp_path / "Plan (2).xlsx") == 1300


def test_an_edited_copy_keeps_its_change_too(tmp_path, monkeypatch, capsys):
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.chdir(tmp_path)
    _book().save(tmp_path / "Plan.xlsx")
    said, bad = S.edit_office_file(str(tmp_path / "Plan.xlsx"), [{"op": "set_cell", "sheet": "Plan", "cell": "F31", "value": "agreed"}], output="Final.xlsx")
    assert not bad, said
    _book(1300).save(tmp_path / "Final.xlsx")
    assert load_workbook(tmp_path / "Final.xlsx")["Plan"]["F31"].value == "agreed" and (tmp_path / "Final (2).xlsx").exists() and "Final.xlsx was changed" in capsys.readouterr().out


def test_a_title_with_the_words_of_the_mark_is_no_mark(tmp_path, monkeypatch):
    from openpyxl import Workbook

    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.chdir(tmp_path)
    wb = Workbook()
    wb.properties.title = "meshpool sheet.py"
    wb.save(tmp_path / "Plan.xlsx")
    S.edit_office_file(str(tmp_path / "Plan.xlsx"), [{"op": "set_cell", "sheet": "Sheet", "cell": "A1", "value": 1}], in_place=True)
    assert load_workbook(tmp_path / "Plan.xlsx").properties.title == "meshpool sheet.py"
    _book().save(tmp_path / "Plan.xlsx")
    assert load_workbook(tmp_path / "Plan.xlsx")["Sheet"]["A1"].value == 1


@pytest.mark.parametrize("ours", [True, False])
def test_the_edit_tool_writes_its_mark_only_beside_that_of_sheet_py(ours, tmp_path, monkeypatch):
    """A file of the person gets no property, and what they wrote into the properties stays."""
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.chdir(tmp_path)
    _book().save(tmp_path / "Plan.xlsx")
    wb = load_workbook(tmp_path / "Plan.xlsx")
    wb.properties.title, wb.properties.keywords, wb.properties.creator = "Plan of the shops", "rent", "Mona"
    wb.properties.identifier = wb.properties.identifier if ours else None
    wb.save(tmp_path / "Plan.xlsx")
    said, bad = S.edit_office_file(str(tmp_path / "Plan.xlsx"), [{"op": "set_cell", "sheet": "Plan", "cell": "F31", "value": 1}], in_place=True)
    p = load_workbook(tmp_path / "Plan.xlsx").properties
    assert not bad and (p.title, p.keywords, p.creator) == ("Plan of the shops", "rent", "Mona"), said
    assert p.identifier == ("meshpool sheet.py, changed since" if ours else None)


def test_the_sheet_of_sources_promises_only_what_holds(tmp_path):
    """31 Dec 2026: a link into another folder stood under the words that a file opens while it stays beside the workbook."""
    away, home = tmp_path / "uploads", tmp_path / "work"
    for d in (away, home):
        d.mkdir()
        (d / "Lease.pdf").write_bytes(b"%PDF-1.4")
    for k, (file, rtl) in enumerate([(home, False), (away, False), (home, True), (away, True)]):
        b = K.Book(rtl=rtl)
        x = b.sheet("Inputs", "Inputs").inputs([("Rent", 1200, "#,##0", b.source("Lease", file=file / "Lease.pdf"))])
        b.sheet("Plan", "Plan").table(["Line", "2027"], [["Rent", "=" + x["Rent"]]])
        b.save(home / f"{k}.xlsx")
    said = [D.words_of(load_workbook(home / f"{k}.xlsx").worksheets[-1]) for k in range(4)]
    beside, moved = K.BESIDE, K.STAYS
    assert beside in said[0] and moved not in said[0] and moved in said[1] and beside not in said[1]
    assert K.AR[beside] in said[2] and K.AR[moved] in said[3]


# ----------------------------------------------------------------------------- a source for a cell that holds something already
def _by_hand(small, *rows, **kw):
    b = K.Book(small=small, **kw)
    ws = b.wb.create_sheet("Model")
    for row in rows:
        ws.append(row)
    return b, ws


@pytest.mark.parametrize("small", [True, False], ids=["small", "large"])
@pytest.mark.parametrize("held", [100, 0, 0.05, "=60+40", dt.date(2027, 1, 31), True, "Yes"], ids=str)
def test_what_stands_in_a_cell_stays_when_it_gets_a_source(held, small, tmp_path):
    """The words of the source replaced the figure, and every formula that read it gave #VALUE! (31 Dec 2026)."""
    b, ws = _by_hand(small, ["Sales", held], ["Costs", 60], ["Profit", "=B1-B2"])
    b.cite(ws["B1"], b.source("Sales list", page=2, url="list.example/sales", read=dt.date(2026, 12, 1)))
    assert b.save(tmp_path / "a.xlsx") == []
    ws = load_workbook(tmp_path / "a.xlsx")["Model"]
    got = ws["B1"].value
    assert (got.date() if isinstance(got, dt.datetime) else got) == held and ws["B3"].value == "=B1-B2"
    assert "Sales list, page 2" in ws["C1"].value and D.leads_to(ws["C1"]) == ("https://list.example/sales" if small else "Sources!A4") and not ws["B1"].hyperlink


@pytest.mark.parametrize("small", [True, False], ids=["small", "large"])
@pytest.mark.parametrize("rows, more", [([["Sales", 100, 110], ["Costs", 60, 70]], ""), ([["Sales", 100, None, 120], ["Costs", 60, 70, 80]], ""), ([["Sales", 100, None], ["Both", None, None, "=B1+C1"]], ""),
                                        ([["Sales", 100]], "B1:C1")], ids=["a figure is there", "a gap among figures", "a formula reads it", "joined cells"])
def test_a_source_goes_into_a_comment_when_the_next_cell_is_taken(rows, more, small, tmp_path):
    b, ws = _by_hand(small, *rows)
    if more:
        ws.merge_cells(more)
    ws["B1"].font = K.Font(color="0000FF")
    b.cite(ws["B1"], b.source("Sales list", page=2, other=(90, "Bank", "the list is newer")))
    assert b.save(tmp_path / "a.xlsx") == []
    wb = load_workbook(tmp_path / "a.xlsx")
    ws = wb["Model"]
    assert [[c.value for c in r][:len(q)] for r, q in zip(ws.iter_rows(), rows)] == rows and "Sales list, page 2" in ws["B1"].comment.text
    assert ws["B1"].font.color.rgb[-6:] == "0000FF" and ("the list is newer" in ws["B1"].comment.text) == small
    if not small:
        assert D.leads_to(ws["B1"]) == "Sources!A4" and ["Sales", "='Model'!$B$1"] in [[c.value for c in r[:2]] for r in wb["Sources"].iter_rows()]


def test_a_row_of_figures_filled_and_cited_cell_by_cell_keeps_them_all(tmp_path):
    b, ws = _by_hand(True)
    src = b.source("Sales list", page=2)
    for c, v in enumerate((10, 20, 30), 2):
        b.cite(ws.cell(1, c), src) if c == 3 else None                         # one of them before its figure is there
        ws.cell(1, c, v)
        b.cite(ws.cell(1, c), src)
    b.save(tmp_path / "a.xlsx")
    b.save(tmp_path / "b.xlsx")
    ws = load_workbook(tmp_path / "b.xlsx")["Model"]
    assert [ws.cell(1, c).value for c in range(2, 6)] == [10, 20, 30, "Sales list, page 2"] and "page 2" in ws["B1"].comment.text and ws["C1"].comment.text.count("page 2") == 1


def test_a_figure_with_a_source_of_its_own_is_compared_with_the_file(tmp_path):
    from openpyxl import Workbook
    w = Workbook()
    w.active.append(["Sales", 100, 200])
    w.save(tmp_path / "Books.xlsx")
    for typed, wrong in ((200, False), (210, True)):
        b, ws = _by_hand(True, ["Sales", 100, typed])
        b.cite(ws["C1"], b.source("Books", file=tmp_path / "Books.xlsx", cell="C1"))
        assert bool([f for f in b.save(tmp_path / "a.xlsx") if "210" in f]) == wrong


def test_a_source_for_a_figure_of_a_table_stands_in_its_empty_source_column(tmp_path):
    b = K.Book(small=True)
    s = b.sheet("Plan", "Plan")
    t = s.table(["Line", "2027", "Source"], [["Rent", 1200, None], ["Wages", 900, None]])
    u = s.table(["Line", "2027"], [["Tax", 5]])
    for r in (t.first, u.first):
        b.cite(s.ws.cell(r, 2), b.source("Lease", page=7))
    assert b.save(tmp_path / "a.xlsx") == []
    ws = load_workbook(tmp_path / "a.xlsx")["Plan"]
    assert [ws.cell(t.first, c).value for c in (2, 3)] == [1200, "Lease, page 7"]
    assert ws.cell(u.first, 2).value == 5 and ws.cell(u.first, 3).value is None and ws.cell(u.first, 2).comment.text == "Lease, page 7"
