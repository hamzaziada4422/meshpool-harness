"""What a finding changes in the answer: the main results of the workbook with the slip and without it, the same as if a person repaired the cell and
recalculated the file (30 Dec 2026). An effect that isn't known is said as not known, with the reason."""
import pytest
from openpyxl import load_workbook

import audit_books as A
from engines.forge.common import find_soffice
from engines.sheets import shake

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _close(a, b) -> bool:
    return abs(float(a) - float(b)) <= 1e-6 * max(1.0, abs(float(a)), abs(float(b)))


def _values(tmp_path, wb, name):
    wb.save(tmp_path / name)
    return A.recalculated(tmp_path / name)


def _val(vals, where):
    sheet, _, cell = str(where).replace("'", "").rpartition("!")
    return vals[sheet][cell].value


def _holds(f, before, after) -> None:
    """The effect of the finding is the difference between the two workbooks as LibreOffice works them out."""
    assert f["effect"] is not None, (f["message"], f.get("effect_why"))
    for e in f["effect"]:
        assert e["label"], e
        assert _close(e["now"], _val(before, e["cell"])) and _close(e["fixed"], _val(after, e["cell"])), (f["where"], e, _val(before, e["cell"]), _val(after, e["cell"]))
    moved = [abs(e["fixed"] - e["now"]) / max(abs(e["now"]), 1e-9) for e in f["effect"] if e["now"]]
    if moved:
        assert abs(f["weight"] - max(moved)) <= 1e-6 * max(1, max(moved)) or f["weight"] >= 0 and max(moved) > 1e6, (f["weight"], moved)


@pytest.mark.parametrize("name", ["total skips a line", "label says 2027, cell takes 2026"])
def test_the_effect_of_a_slip_in_the_small_model(name, tmp_path):
    slip = A.SLIPS[name]
    found = A.check(tmp_path, A.plant(A.small(), slip))
    f = A.at(found, *slip[:2])[0]
    _holds(f, _values(tmp_path, A.plant(A.small(), slip), "a.xlsx"), _values(tmp_path, A.small(), "b.xlsx"))
    assert {e["cell"].replace("'", "") for e in f["effect"]} >= {"Summary!B1"}


@pytest.mark.parametrize("name", ["total skips a line", "growth from the wrong year", "sign flipped in one year", "label says 2043, cell takes 2042"])
def test_the_effect_of_a_slip_in_a_large_model(name, tmp_path):
    slip = A.BIG_SLIPS[name][0]
    found = A.check(tmp_path, A.plant(A.big(), slip))
    f = A.at(found, *slip[:2])[0]
    _holds(f, _values(tmp_path, A.plant(A.big(), slip), "a.xlsx"), _values(tmp_path, A.big(), "b.xlsx"))


# One fault for each model of testkit/finance_models.py, of those the logic check finds on its own (30 Dec 2026). Others, such as "13w: total stops at
# week 12", are found by the rules for workbooks and have no finding of this kind.
ONE_EACH = ("fr: exit year is not the last", "13w: week 7 opens on the wrong week", "budget: one variance turned round", "group: total leaves out America", "dcf: terminal growth forgotten",
            "bond: weights do not sum to one", "3s: days of another line", "ar: interest on the first balance", "cap: probabilities 110%", "price: volume rises with the price",
            "book: total misses the last loan", "re: rate typed as 6", "solar: lowest cover misses two periods", "merger: shares divided by the wrong price", "bank: one year on another growth",
            "mine: price in one year in cents", "fund: IRR stops a year early", "wacc: one peer unlevered twice", "fr budget: spending total misses a line", "ar hotel: occupancy typed as 68")


def test_every_finance_model_has_its_fault_here():
    F = A.kit("finance_models")
    assert {F.FAULTS[n][0] for n in ONE_EACH} == set(F.MODELS)


@pytest.mark.parametrize("name", ONE_EACH)
def test_applying_the_fix_gives_the_figures_the_finding_promised(name, tmp_path):
    F = A.kit("finance_models")
    found = A.check(tmp_path, F.plant(name))
    assert found, name
    before = _values(tmp_path, F.plant(name), "before.xlsx")
    ready = [f for f in found if f["fix"]]
    for k, f in enumerate(ready[:2]):
        wb = F.plant(name)
        sheet, _, cell = f["fix"]["cell"].replace("'", "").rpartition("!")
        wb[sheet][cell] = A.repaired(f)
        if f["effect"] is None:
            assert f["effect_why"], f
            continue
        _holds(f, before, _values(tmp_path, wb, f"after{k}.xlsx"))
    assert all(f["effect_why"] for f in found if not f["fix"]), [f["message"] for f in found if not f["fix"]]


def test_an_effect_of_nothing_is_said_as_nothing(tmp_path):
    """33 typed over a formula that gives 33: today no figure moves, and the period no longer follows the inputs."""
    f = A.at(A.check(tmp_path, A.plant(A.small(), A.SLIPS["typed over a formula"])), "Model", "C3")
    assert f, "nothing is said of Model!C3"
    assert f[0]["effect"] is not None and all(_close(e["now"], e["fixed"]) for e in f[0]["effect"]) and f[0]["weight"] == 0


def test_several_slips_have_an_effect_together(tmp_path):
    """The sum of the effects is not the effect of the sum."""
    from engines.sheets import effect
    from engines.sheets.graph import Book
    slips = [A.SLIPS[n] for n in ("total skips a line", "label says 2027, cell takes 2026")]
    p = tmp_path / "m.xlsx"
    A.plant(A.small(), *slips).save(p)
    found, _ = shake.check(str(p))
    both = effect.together(Book(load_workbook(p), A.recalculated(p)), found)
    after = _values(tmp_path, A.small(), "sound.xlsx")
    assert both and all(_close(e["fixed"], _val(after, e["cell"])) for e in both), both


# ---------------------------------------------------------------------------------------------------- the main results of any workbook
@pytest.mark.parametrize("make, want", [
    (A.small, {"Summary!B1", "Summary!B2"}), (A.lender_case, {"Summary!B1", "Summary!B2", "Summary!B3"}), (lambda: A.clinic().wb, {"الملخص!B1", "الملخص!B2"}), (A.monthly_actuals, {"Result!B1"}),
    (A.average_interest, {"Summary!B1", "Summary!B2"})])
def test_the_main_results_are_the_ones_on_the_summary(make, want, tmp_path):
    from engines.sheets import effect
    from engines.sheets.graph import Book
    wb = make()
    vals = _values(tmp_path, wb, "m.xlsx")
    got = [x.where.replace("'", "") for x in effect.outputs(Book(load_workbook(tmp_path / "m.xlsx"), vals))]
    assert set(got) >= want and len(got) <= 8, got


# ---------------------------------------------------------------------------------------------------- an effect that isn't known
def test_without_libreoffice_the_effect_is_not_known_and_the_reason_is_given(tmp_path, monkeypatch):
    slip = A.SLIPS["total skips a line"]
    raw = tmp_path / "raw.xlsx"
    A.plant(A.small(), slip).save(raw)
    p = A.stored(raw, tmp_path / "m.xlsx")                       # what the file remembers is all there is
    from engines.sheets import qa
    monkeypatch.setattr(qa, "values_or_why", lambda path: (None, "LibreOffice is not installed"))
    found, _ = shake.check(str(p))
    f = A.at(found, *slip[:2])
    assert f, A.told(found)
    assert f[0]["effect"] is None and f[0]["effect_why"], f[0]


@pytest.mark.parametrize("extra", [[("Model", "B4", "=-B7*0.1")], [("Model", "B4", "=-CUBEVALUE(\"x\",\"y\")")]], ids=["a circle", "a function nobody knows"])
def test_a_figure_that_can_not_be_worked_out_has_no_effect_but_a_reason(extra, tmp_path):
    """The only result of the workbook rests on the cell that can't be worked out."""
    wb = A.plant(A.small(), ("Summary", "B1", "=Model!D7+0*Model!B4"), ("Summary", "A2", None), ("Summary", "B2", None), ("Model", "D5", "=SUM(D4:D4)"), *extra)
    wb.calculation.iterate = True
    f = A.at(A.check(tmp_path, wb), "Model", "D5")
    assert f, "nothing is said of Model!D5"
    assert f[0]["effect"] is None and f[0]["effect_why"], f[0]


def test_every_finding_has_all_its_keys(tmp_path):
    for name, slip in A.SLIPS.items():
        for f in A.check(tmp_path, A.plant(A.small(), slip)):
            assert {"rule", "kind", "level", "where", "said", "why", "should", "message", "fix", "effect", "effect_why", "weight"} <= set(f), (name, set(f))


# ---------------------------------------------------------------------------------------------------- the evaluator at size
def test_a_range_is_read_the_same_the_fast_way():
    """The columns in order give the cells of every reference that the graph gives, and the evaluator sees them in their places, blanks too."""
    from engines.sheets.graph import Book
    F = A.kit("finance_models")
    seen = 0
    for make in [*F.MODELS.values(), *A.SOUND.values(), A.big]:
        b = Book(make(), None)
        cols = shake._Columns(b, {k: k for k in b.cells})
        for n in {n for x in b.formulas for n in x.refs}:
            f, typed = cols.read(n)
            assert set(f) == {y.key for y in b.inside(n) if y.f} and set(typed) == {y.key for y in b.inside(n) if not y.f}, n
            _, sh, r1, c1, r2, c2 = n[:6]
            if (r2 - r1 + 1) * (c2 - c1 + 1) <= 5000:
                assert cols.span(sh, r1, c1, r2, c2) == [(sh, r, c) if (sh, r, c) in b.cells else None for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)], n
            seen += 1
    assert seen > 2000


def test_a_long_running_total_is_within_the_limits():
    """3,000 rows of =SUM($B$2:B3000) read 4.5 million cells: more than the limit was, and worked out."""
    from openpyxl import Workbook

    from engines.sheets.graph import Book
    wb, vals = Workbook(), Workbook()
    s = 0
    for w in (wb, vals):
        w.active.append(["Item", "Amount", "Running"])
    for r in range(2, 3002):
        s += r % 17
        wb.active.append([f"i{r}", r % 17, f"=SUM($B$2:B{r})"])
        vals.active.append([f"i{r}", r % 17, s])
    m = shake.Machine(Book(wb, vals), seconds=300)
    assert not m.why and not m.lost
    small = shake.Machine(Book(wb, vals), seconds=-1)
    assert "time" in small.why


def test_a_hundred_thousand_formulas_are_within_the_limits():
    assert shake.MAX_FORMULAS >= 100_000 and shake.MAX_READS >= 4_000_000
