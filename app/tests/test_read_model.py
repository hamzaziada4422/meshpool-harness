"""The second reading of a model (engines/sheets/read_model.py): the page a reader gets, the proof of what it objects to, and when it is asked.
Invented companies; the reader's words are written here, so nothing in this file says how good a reader is."""
import functools
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from engines.sheets import read_model as R

KIT = Path(__file__).resolve().parents[2] / "testkit"


def _kit(name):
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, KIT / f"{name}.py")
        sys.modules[name] = mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    return sys.modules[name]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """model(name, (sheet, cell, value)...) -> the path of one of the good models, with cells changed."""
    root, n = tmp_path_factory.mktemp("models"), [0]

    @functools.lru_cache(None)
    def make(name, *cells):
        n[0] += 1
        wb = _kit("finance_models").MODELS[name]()
        for sheet, at, value in cells:
            wb[sheet][at] = value
        p = root / f"m{n[0]}.xlsx"
        wb.save(p)
        return p
    return make


def _says(*problems):
    return lambda system, user: json.dumps({"problems": list(problems)})


# ---------------------------------------------------------------- the page
def test_a_formula_is_written_once_in_words_with_its_cells_periods_and_values(built):
    page = R.Model(built("lbo_fr")).page()
    line = next(x for x in page.splitlines() if x.startswith("C15:G15"))
    assert "Dette / EBITDA = Dette à la clôture / EBITDA" in line and "[=C14/C3]" in line
    assert "31/03/2027: 2.88" in line and "31/03/2031: 1.177" in line and "31/03/2029" not in line
    assert "Dette à la clôture (31/03/2027)" in next(x for x in page.splitlines() if x.startswith("D12:G12"))      # the year before is named
    assert page.count("=C14/C3") == 1 and "=D14/D3" not in page


def test_inputs_come_with_unit_note_and_source_and_say_when_nothing_reads_them(built):
    page = R.Model(built("dcf_june", ("Drivers", "A14", "Minority interest"), ("Drivers", "B14", "$m"), ("Drivers", "C14", 18), ("Drivers", "D14", "Annual report FY2026"))).page()
    assert "C12: Net debt = 310 $m (Annual report FY2026)" in page
    assert "no formula reads it" in next(x for x in page.splitlines() if x.startswith("C14: Minority interest"))


def test_the_headline_figures_are_those_nothing_else_is_worked_out_from(built):
    m = R.Model(built("dcf_june"))
    assert {b.first.where for b in m.headlines} == {"Value!B8", "Value!B9"}
    assert [x.where for x in m.checks] == ["Checks!B2", "Checks!B3"]
    head = m.page().split("## ")[0]
    assert "Value per share ($)" in head and "Growth is below the WACC" in head


def test_a_formula_that_breaks_the_pattern_of_its_row_is_marked(built):
    page = R.Model(built("lbo_fr", ("Projections", "E8", "=E5*Hypotheses!$B$7"))).page()
    assert "differs from the rest of its row" in next(x for x in page.splitlines() if x.startswith("E8"))
    assert "differs" not in next(x for x in page.splitlines() if x.startswith("C8"))
    typed = R.Model(built("lbo_fr", ("Projections", "E4", 1250))).page()
    assert "typed among formulas" in next(x for x in typed.splitlines() if x.startswith("E4"))


def test_notes_and_comments_are_on_the_page(built):
    p = built("dcf_june", ("Value", "A11", "Cash flows are discounted at the end of each year by house convention."))
    from openpyxl import load_workbook
    from openpyxl.comments import Comment
    wb = load_workbook(p)
    wb["Value"]["B3"].comment = Comment("Growth from the last year of the plan", "x")
    wb.save(p)
    page = R.Model(p).page()
    assert "house convention" in page and "Growth from the last year of the plan" in page


@pytest.mark.parametrize("name", ["loan_ar", "budget_rows", "bonds", "group", "cash13", "hotel_ar"])
def test_every_formula_of_any_layout_and_language_is_on_the_page(built, name):
    m = R.Model(built(name))
    page = m.page()
    told = {x.key for b in m.blocks for x in b.cells}
    assert told == {x.key for x in m.b.formulas}
    for b in m.blocks:
        assert b.first.f in page or b.first.sheet in m.same


def test_a_model_of_2500_formulas_stays_below_12000_tokens(tmp_path):
    big = _kit("second_reading").big_model()
    big.save(tmp_path / "big.xlsx")
    m = R.Model(tmp_path / "big.xlsx")
    assert len(m.b.formulas) >= 2500
    whole = R.SYSTEM + R.question(m)
    assert R.tokens(whole) < 12000 and "left out" not in whole


# ---------------------------------------------------------------- what the reader says, and what code proves
GROSS = ("Rendement", "B3", "=Projections!G14")                       # net debt at the exit without the cash
OBJECTION = {"cell": "Rendement!B3", "formula": "=Projections!G14", "wrong": "Net debt is debt less cash, and the formula leaves the closing cash out.",
             "right": "=Projections!G14-Projections!G19", "written": ""}


_MODELS: dict = {}


def _model(path):
    """The model of a file, opened (and recalculated) once: nothing here writes to it."""
    return _MODELS.setdefault(path, None) or _MODELS.update({path: R.Model(path)}) or _MODELS[path]


def _read(path, *problems, **kw):
    return R.read(_says(*problems), _model(path), **kw)


def test_an_objection_that_holds_says_which_figure_goes_from_what_to_what(built):
    p = built("lbo_fr", GROSS)
    was = hashlib.sha1(p.read_bytes()).hexdigest()
    (f,) = _read(p, OBJECTION)
    assert f["rule"] == "model:read" and f["where"] == "Rendement!B3" and f["said"] == "=Projections!G14" and f["scope"] == "content"
    assert "'TRI' (Rendement!B7) goes from 0.1368 to 0.164" in f["message"]       # (65,407 - 11,000) / 28,660 over five years; 61,242 with the cash
    assert "closing cash" in f["message"] and f["should"] == "=Projections!G14-Projections!G19"
    assert hashlib.sha1(p.read_bytes()).hexdigest() == was                    # the check changes nothing in the workbook


def test_the_right_formula_is_copied_along_the_line(built):
    line = [("Projections", f"{c}6", "=Hypotheses!$B$10*Hypotheses!$B$11") for c in "CDEFG"]
    (f,) = _read(built("lbo_fr", *line), {"cell": "Projections!C6", "formula": line[0][2], "wrong": "Interest runs on the balance of the year.", "right": "=C12*Hypotheses!$B$11"})
    assert f["where"] == "Projections!C6:G6"
    assert "goes from 6.534 to 12.13" in f["message"]                         # the cover of the last year: only right when the last column was copied


def test_a_check_that_starts_to_fail_is_told(built):
    p = built("dcf_june")
    (f,) = _read(p, {"cell": "Value!B5", "formula": "=B2+B4", "wrong": "The value of the firm is the terminal value.", "right": "=B4"})
    assert "EV rebuilt with NPV" in f["message"] and "goes from TRUE to FALSE" in f["message"]


@pytest.mark.parametrize("bad", [
    {"cell": "Rendement!B33"}, {"cell": "Nowhere!B3"}, {"cell": ""},
    {"formula": "=Projections!G14-Projections!G12"},                            # not what stands there
    {"right": "=Projections!G14-Projections!"}, {"right": "=NOSUCH(Projections!G14)"}, {"right": "=Projections!G14/0"}, {"right": ""},
    {"right": "=Projections!G14-Projections!K40"},                             # an empty cell
    {"right": "=Projections!G14-4831"},                                        # a figure nobody gave
    {"right": "=B3-Projections!G19"}, {"right": "=B4-Projections!G19"},          # a circle
    {"right": "=Projections!$G$14"}, {"right": "=Projections!G14+Projections!C17"},          # the same, and one that changes nothing
    {"wrong": ""},
])
def test_what_does_not_hold_is_dropped(built, bad):
    assert _read(built("lbo_fr", GROSS), dict(OBJECTION, **bad)) == []


def test_a_model_stands_as_before_after_a_proof(built):
    m = R.Model(built("lbo_fr", GROSS))
    first = R.prove(m, [dict(OBJECTION, right="=B4-Projections!G19"), OBJECTION])
    assert len(first) == 1 and R.prove(m, [OBJECTION])[0]["message"] == first[0]["message"]


def test_a_convention_that_is_written_in_the_model_is_not_asked(built):
    note = "Net debt is shown before cash, as the loan agreement defines it."
    p = built("lbo_fr", GROSS, ("Rendement", "C3", note))
    assert _read(p, dict(OBJECTION, written="shown before cash, as the loan agreement defines it")) == []
    assert len(_read(p, dict(OBJECTION, written="Dette nette à la sortie"))) == 1               # the name of the line is no reason
    assert len(_read(p, dict(OBJECTION, written="Cash is left out on purpose here"))) == 1       # words that are not there


def test_what_was_asked_once_is_not_asked_again(built):
    p = built("lbo_fr", GROSS)
    (f,) = _read(p, OBJECTION)
    assert _read(p, OBJECTION, known={f["key"]}) == [] and len(_read(p, OBJECTION, OBJECTION)) == 1


def test_an_answer_nobody_can_read_is_no_reading(built):
    m = R.Model(built("lbo_fr"))
    assert R.read(lambda s, u: "I could not", m) is None and R.read(lambda s, u: '{"problems": "none"}', m) is None
    assert R.read(lambda s, u: 'Here it is: {"headlines": [], "problems": []}', m) == []


def test_a_point_is_closed_by_a_correction_or_by_a_reason_beside_the_figure(built):
    (f,) = _read(built("lbo_fr", GROSS), OBJECTION)
    assert R.still(R.Model(built("lbo_fr", GROSS)), [f]) == [f]
    assert R.still(R.Model(built("lbo_fr")), [f]) == []
    assert R.still(R.Model(built("lbo_fr", GROSS, ("Rendement", "C3", "Before cash, as in the loan agreement"))), [f]) == []


def test_a_list_or_a_small_table_is_no_model(tmp_path, built):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["Item", "Quantity", "Price", "Amount"])
    for k in range(2, 60):
        ws.append([f"Item {k}", k, 3.5, f"=B{k}*C{k}"])
    ws.append(["Total", None, None, "=SUM(D2:D59)"])
    wb.save(tmp_path / "list.xlsx")
    assert not R.Model(tmp_path / "list.xlsx").wants() and R.Model(built("dcf_june")).wants()


def test_the_version_is_the_formulas_alone(built):
    one = R.Model(built("dcf_june"))
    assert one.version == R.Model(built("dcf_june", ("Drivers", "C4", 0.07), ("Drivers", "D4", "New plan"))).version
    assert one.version != R.Model(built("dcf_june", ("Value", "B7", "=B5"))).version


def test_a_change_that_cancels_out_in_a_total_is_told_by_its_parts(built):
    p = built("statements", *[("Statements", f"{c}15", f"={c}3*Inputs!$B$8/365") for c in "CDE"])
    (f,) = _read(p, {"cell": "Statements!C15", "formula": "=C3*Inputs!$B$8/365", "wrong": "Receivable days run on revenue, and the formula takes the cost of sales.", "right": "=C2*Inputs!$B$8/365"})
    assert "'Receivables'" in f["message"] and "goes from" in f["message"]




def test_the_formula_of_the_good_model_is_proved_right_in_each_practice_fault(tmp_path):
    """The proof, not the reading: the objection is made from the good model."""
    P = _kit("practice_readings")
    for name in ("ar yearly cover on one quarter of debt service", "fr forward the wrong way round", "claims on written premium", "carry on what was paid out"):
        model, cells, at = P.FAULTS[name]
        sheet, _, cell = at.rpartition("!")
        P.built(model, cells).save(tmp_path / "m.xlsx")
        old = next(v for s, c, v in cells if (s, c) == (sheet, cell))
        found = R.prove(R.Model(tmp_path / "m.xlsx"), [{"cell": at, "formula": old, "wrong": "The wrong basis.", "right": P.ALL[model]()[sheet][cell].value}])
        assert len(found) == 1 and "goes from" in found[0]["message"], name


def test_the_usual_formula_is_no_objection_where_the_model_names_its_own(tmp_path):
    P = _kit("practice_readings")
    for name, at in {"return on opening equity, said": ("Bank", "C16"), "ar loan to value on the opening loan, said": ("الجدول", "B11"), "synergies before tax, said": ("Accretion", "C4")}.items():
        model, cells = P.RIGHT[name]
        P.built(model, cells).save(tmp_path / "m.xlsx")
        old = next(v for s, c, v in cells if (s, c) == at)
        note = [v for s, c, v in cells if s == at[0] and not str(v).startswith("=")][-1]
        p = {"cell": f"{at[0]}!{at[1]}", "formula": old, "wrong": "The usual basis is another one.", "right": P.ALL[model]()[at[0]][at[1]].value}
        m = R.Model(tmp_path / "m.xlsx")
        assert note in m.page() and R.prove(m, [dict(p, written=note)]) == [] and len(R.prove(m, [p])) == 1, name


@pytest.mark.parametrize("cell, formula", [("'Rendement'!B3", "[=Projections!G14]"), ("rendement!$B$3", "= Projections!G14"), ("Rendement!B3:B3", "Projections!G14")])
def test_the_way_a_reader_quotes_a_formula_does_not_matter(built, cell, formula):
    assert len(_read(built("lbo_fr", GROSS), dict(OBJECTION, cell=cell, formula=formula, right="[=SUM(Projections!G14;-Projections!G19)]"))) == 1


def test_a_power_that_goes_on_by_one_is_one_line_and_is_copied_so(built, tmp_path):
    late = [("Cash flows", f"J{k + 2}", f"=1/(1+Drivers!$C$10)^{k + 2}") for k in range(5)]
    m = _model(built("dcf_june", *late))
    line = [x for x in m.page().splitlines() if "Discount factor = " in x]
    assert len(line) == 1 and line[0].startswith("J2:J6") and "to ^6 in the last cell" in line[0]
    (f,) = R.prove(m, [{"cell": "Cash flows!J2", "formula": late[0][2], "wrong": "The first cash flow is a year away.", "right": "=1/(1+Drivers!$C$10)^1"}])
    good = _model(built("dcf_june")).b.cells["Value", 8, 2].v
    assert f"to {good:.4g}" in f["message"] or f"to {good:.2f}" in f["message"]             # every year was moved, each by its own power
    broken = _model(built("dcf_june", late[1]))                                            # one year of five has the wrong power: each stands by itself
    assert len([x for x in broken.page().splitlines() if "Discount factor = " in x]) >= 3


def test_an_input_that_a_formula_reads_is_never_left_out(tmp_path):
    from openpyxl import Workbook
    wb = Workbook()
    a, b = wb.active, wb.create_sheet("Plan")
    a.title = "Inputs"
    a.append(["Driver", "Value"])
    for k in range(30):
        a.append([f"Driver {k}", 10 + k])
        b.append([f"Line {k}", f"=Inputs!B{k + 2}*{k + 2}+Inputs!B2"])
    b.append(["Total", "=SUM(B1:B30)"])
    wb.save(tmp_path / "m.xlsx")
    page = R.Model(tmp_path / "m.xlsx").page()
    assert all(f"B{k + 2}: Driver {k} = {10 + k}" in page for k in range(30))


def test_a_row_is_named_by_its_own_words_and_its_year(tmp_path):
    from openpyxl import Workbook
    wb = Workbook()
    a = wb.active
    a.title = "Plan"
    for row in (["Rio Claro Roasters", None, None, None, None], [None, None, 2025, 2026, 2027], [None, None, "audited", "audited", "budget"],
                ["Selling price", "USD/kg", 9.2, 9.4, 9.6], ["Green coffee", "USD/kg", 4.1, 4.2, 4.3], ["Volume", "tonnes", 100, 110, 120],
                ["Margin", "USD 000", "=(C4-C5)*C6", "=(D4-D5)*D6", "=(E4-E5)*E6"]):
        a.append(row)
    wb.save(tmp_path / "m.xlsx")
    page = R.Model(tmp_path / "m.xlsx").page()
    assert "= (Selling price - Green coffee) * Volume [=(C4-C5)*C6]" in page
    assert "Selling price = 2025: 9.2, 2027: 9.6 USD/kg" in page
