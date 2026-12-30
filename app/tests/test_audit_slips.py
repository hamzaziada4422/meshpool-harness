"""The classic slips of a finance model, in a small workbook and in a large one: each is found, with its cell, how sure the app is, its kind and the
repair (Appendix B of the brief for part (a) of the Excel work, 30 Dec 2026). On main four of the six were lost where a row holds two or three
formulas, and a growth of 250% was called a mistake for 2.5%."""
import pytest

import audit_books as A
from engines.forge.common import find_soffice
from engines.sheets import logic

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _one(found, slip):
    """The finding that names the cell of this slip, and brings the repair."""
    sheet, cell, _, repair = slip
    here = A.at(found, sheet, cell)
    assert here, f"nothing is said of {sheet}!{cell}: {A.told(found)}"
    fixed = [f for f in here if A.same_formula(A.repaired(f), repair)]
    assert fixed, ("found, but without the repair", [(f["message"], f.get("fix")) for f in here])
    f = fixed[0]
    assert f["level"] == "fault", f
    assert f["kind"] in set(logic.KINDS.values()), f
    assert str((f["fix"] or {})["cell"]).replace("'", "") == f"{sheet}!{cell}", f["fix"]
    return f


@pytest.mark.parametrize("name", A.SLIPS)
def test_each_slip_in_the_small_model_is_found_with_its_repair(name, tmp_path):
    _one(A.check(tmp_path, A.plant(A.small(), A.SLIPS[name])), A.SLIPS[name])


@pytest.mark.parametrize("name", A.BIG_SLIPS)
def test_each_slip_in_a_large_model_is_found_wherever_it_stands(name, tmp_path):
    """8 units, 24 years: in the middle, in the last year and in the first forecast year."""
    found = A.check(tmp_path, A.plant(A.big(), *A.BIG_SLIPS[name]))
    for slip in A.BIG_SLIPS[name]:
        _one(found, slip)


@pytest.mark.parametrize("trade", A.TRADES)
@pytest.mark.parametrize("what", ["typed", "year", "sign", "skip", "percent", "label"])
def test_the_same_slips_in_other_trades_languages_and_layouts(what, trade, tmp_path):
    p = A.TRADES[trade]()
    slip = p.slip(what)
    _one(A.check(tmp_path, A.plant(p.wb, slip)), slip)


@pytest.mark.parametrize("trade", ["subscriptions", "clinic"])
def test_a_number_typed_over_a_formula_in_the_middle_of_a_row(trade, tmp_path):
    p = A.TRADES[trade]()
    slip = p.slip("typed", 1)
    _one(A.check(tmp_path, A.plant(p.wb, slip)), slip)


def test_a_flipped_sign_in_the_last_quarter_of_a_french_plan_without_percent_formats(tmp_path):
    p = A.Plan({**A.FR, "item": "k€ par trimestre"}, years=4, first=1, start=420, growth=.02, margin=.3, fixed=-60)
    for k in range(4):
        p.m[p._at(0, k)] = f"T{k + 1} 2027"
    p.s["A1"] = "Résultat net T4 2027"
    slip = p.slip("sign")
    _one(A.check(tmp_path, A.plant(p.wb, slip)), slip)


def test_all_six_slips_at_once_give_six_findings(tmp_path):
    found = A.check(tmp_path, A.plant(A.small(), *A.SLIPS.values()))
    lost = [n for n, s in A.SLIPS.items() if not A.at(found, *s[:2])]
    assert not lost, (lost, A.told(found))


@pytest.mark.parametrize("name", A.SOUND)
def test_a_right_workbook_raises_nothing(name, tmp_path):
    assert A.told(A.check(tmp_path, A.SOUND[name]())) == []


def test_the_large_right_model_raises_nothing(tmp_path):
    assert A.told(A.check(tmp_path, A.big())) == []


@pytest.mark.parametrize("name", A.NOTED)
def test_an_override_that_is_written_down_and_a_row_that_could_go_either_way_are_no_fault(name, tmp_path):
    assert [f for f in A.check(tmp_path, A.NOTED[name]()) if f.get("level", "fault") == "fault"] == []


def test_an_override_with_a_note_that_is_a_hundred_times_too_large_is_asked_about(tmp_path):
    wb = A.override_with_a_comment()
    wb["Model"]["E6"] = -70000
    found = A.at(A.check(tmp_path, wb), "Model", "E6")
    assert found and {f.get("level") for f in found} == {"question"}, A.told(found)


def test_what_rests_on_a_label_is_a_question_and_is_returned(tmp_path):
    """These rules (logic.ASKED) went to a list that no person and no agent ever saw."""
    F = A.kit("finance_models")
    name = next(n for n in F.FAULTS if n in A.kit_asked())
    found = A.check(tmp_path, F.plant(name))
    asked = [f for f in found if f["rule"] in logic.ASKED]
    assert asked and {f.get("level") for f in asked} == {"question"}, (name, A.told(found))


def test_every_rule_has_a_level_and_a_kind():
    import inspect
    import re

    from engines.sheets import logic_parts, shake
    rules = set(re.findall(r'\.say\("(\w+)"', "".join(inspect.getsource(m) for m in (logic, logic_parts, shake))))
    assert rules, "no rule was read from the source"
    assert {r for r in rules if logic.LEVELS.get(r, "fault") not in ("fault", "question")} == set()
    assert rules - set(logic.KINDS) == set()
    assert {r for r in logic.ASKED if logic.LEVELS.get(r) != "question"} == set()
