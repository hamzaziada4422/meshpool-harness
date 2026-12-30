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


@pytest.mark.parametrize("book, slips, hidden, says", [
    (A.small, list(A.SLIPS.values()), "Inputs!B2", "2,719"),                                              # its year is typed over, the next one skipped by the total
    (A.average_interest, [("Inputs", "B4", 7), ("Loan", "D2", "=B4")], "", ""),
    (A.lender_case, [("Model", "D7", 80), ("Model", "E3", "=C3*(1+Inputs!$B$2)")], "", "")])
def test_slips_that_hide_each_other_are_weighed_by_what_each_would_leave_wrong(book, slips, hidden, says, tmp_path):
    """30 Dec 2026: with the six slips of Appendix B in one workbook, 10 typed for 10% came last with "changes nothing"."""
    wb = book()
    sound = _values(tmp_path, wb, "sound.xlsx")
    before = {(s, c): wb[s][c].value for s, c, *_ in slips}
    A.plant(wb, *slips).save(tmp_path / "m.xlsx")
    found = [f for f in shake.check(str(tmp_path / "m.xlsx"))[0] if f["level"] == "fault" and f["fix"]]
    assert len(found) >= 2, found
    for f in found:                                    # left alone in the sound workbook, as LibreOffice works it out
        sheet, _, cell = f["where"].replace("'", "").rpartition("!")
        one = book()
        one[sheet][cell] = next((s[2] for s in slips if (s[0], s[1]) == (sheet, cell)), before.get((sheet, cell)))
        left = _values(tmp_path, one, "one.xlsx")
        off = [abs(_val(left, e["cell"]) - _val(sound, e["cell"])) / abs(_val(sound, e["cell"])) for e in f["effect"]]
        assert _close(f["weight"], max(off)) or f["weight"] > max(off), (f["where"], f["weight"], off)
        if f["where"] == hidden:
            assert "hides it today" in f["effect_why"] and says in f["effect_why"], f["effect_why"]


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


# ---------------------------------------------------------------------------------------------------- the same with the repair given (no rule needed)
def _calc(folder, books: dict) -> dict:
    """{name: its recalculated values}: LibreOffice started once for all of them."""
    import subprocess
    (folder / "calc").mkdir(parents=True, exist_ok=True)
    for name, wb in books.items():
        wb.save(folder / f"{name}.xlsx")
    subprocess.run([find_soffice(), f"-env:UserInstallation=file://{folder}/profile", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(folder / "calc"),
                    *(str(folder / f"{n}.xlsx") for n in books)], capture_output=True, check=True, timeout=240)
    return {n: load_workbook(folder / "calc" / f"{n}.xlsx", data_only=True) for n in books}


def _book(path):
    from engines.sheets.graph import Book
    return Book(load_workbook(path), A.recalculated(path))


def _fix(sheet, cell, value) -> dict:
    return {"where": f"{sheet}!{cell}", "level": "fault", "fix": {"cell": f"{sheet}!{cell}", ("formula" if str(value).startswith("=") else "value"): value}}


def _effect(wb, vals, *fixes, **kw):
    """The finding for one repair, or the combined effect of several, and the workbook's graph."""
    from engines.sheets import effect
    from engines.sheets.graph import Book
    b = Book(wb, vals)
    m = shake.Machine(b)
    before = dict(m.v), dict(b.cells)
    fs = [_fix(*x) for x in fixes]
    if len(fs) == 1:
        effect.attach(b, fs, m, **kw)
        got = fs[0]
    else:
        got = effect.combined(b, fs, m, **kw)
        got["effect_why"] = got.pop("why")
    assert (dict(m.v), dict(b.cells)) == before, "a repair that was tried stays in the workbook"
    return got, b


def test_the_effect_of_every_slip_is_what_the_repair_does(tmp_path):
    """One fault for each finance model, the slips of Appendix B small and large, and all six at once: against LibreOffice, not against ourselves."""
    F = A.kit("finance_models")
    jobs = {f"{n:02d}": (F.plant(f), m, [(s, c, F.MODELS[m]()[s][c].value) for s, c, _ in cells]) for n, f in enumerate(ONE_EACH) for m, cells, _ in [F.FAULTS[f]]}
    jobs |= {f"small{n}": (A.plant(A.small(), x), "small", [(x[0], x[1], x[3])]) for n, x in enumerate(A.SLIPS.values())}
    jobs |= {f"big{n}": (A.plant(A.big(), xs[0]), "big", [(xs[0][0], xs[0][1], xs[0][3])]) for n, xs in enumerate(A.BIG_SLIPS.values())}
    jobs["six"] = A.plant(A.small(), *A.SLIPS.values()), "small", [(x[0], x[1], x[3]) for x in A.SLIPS.values()]
    vals = _calc(tmp_path, {**{f"m_{m}": f() for m, f in {**F.MODELS, "small": A.small, "big": A.big}.items()}, **{n: wb for n, (wb, _, _) in jobs.items()}})
    known = 0
    for n, (wb, m, fixes) in jobs.items():
        got, _ = _effect(wb, vals[n], *fixes)
        assert got["effect"], (n, m, got)
        known += len(got["effect"])
        for e in got["effect"]:
            assert _close(e["now"], _val(vals[n], e["cell"]) or 0) and _close(e["fixed"], _val(vals[f"m_{m}"], e["cell"]) or 0), (n, m, e)
        assert got["weight"] > 0 or n == "small0" or all(_close(e["now"], e["fixed"]) for e in got["effect"]), (n, got)
    assert known > 150


# What a reader opens each model for, read by eye: these must be among the results, and those must not be.
READ_BY_EYE = {
    "lbo_fr": ({"Rendement!B7", "Rendement!B6", "Rendement!B4"}, {"Projections!G4", "Projections!G12"}), "cash13": ({"Summary!B2", "Summary!B3", "Summary!B4", "Summary!B5", "Summary!B6"}, {"Cash flow!N5"}),
    "budget_rows": ({"Forecast!B8", "Forecast!B6", "Months!E9"}, {"Months!H3", "Months!H8"}), "group": ({"Group!G7", "Group!G8", "Group!G9", "Group!G10"}, {"Group!F9", "Gulf!C2"}),
    "dcf_june": ({"Value!B8", "Value!B7", "Value!B5"}, {"Cash flows!J6"}), "bonds": ({"Bond!B6", "Portfolio!D6", "Stress!B2", "Stress!B3"}, {"Bond flows!E6"}),
    "statements": ({"Statements!E12", "Statements!E31", "Statements!E18", "Statements!E14"}, {"Statements!E7"}), "loan_ar": ({"السيناريوهات!B6", "الجدول!I10", "الجدول!I11"}, {"الجدول!I5"}),
    "captable": ({"Round!B8", "Round!B13", "Exit!B8"}, {"Users!B6"}), "pricing": ({"Options!B9", "Options!B10"}, {"Peers!D2"}), "lending": ({"Book!I8", "Book!F8", "Recovery!B6"}, {"Book!I2"}),
    "realestate": ({"Returns!B2", "Returns!B3", "Returns!B4", "Returns!B5"}, {"Assumptions!D3"}), "solar": ({"Results!B2", "Results!B3", "Results!B4", "Results!B5"}, {"Results!C2"}),
    "merger": ({"Accretion!B11", "Accretion!B9"}, {"Accretion!B2"}), "bank": ({"Bank!E11", "Bank!E15", "Bank!E16", "Bank!E17"}, {"Bank!E4"}), "mine": ({"Value!B2", "Value!B3", "Value!B4", "Value!B5"}, {"Mine plan!H12"}),
    "fund": ({"Returns!B2", "Returns!B3", "Returns!B5"}, {"Flows!E2"}), "wacc": ({"WACC!B11", "WACC!B6"}, {"Peers!G2"}), "budget_fr": ({"Budget!E10", "Budget!E5", "Budget!E9", "Trésorerie!E5"}, {"Budget!E2"}),
    "hotel_ar": ({"العائد!B6", "العائد!F5"}, {"النموذج!E3"})}


def test_the_main_results_of_twenty_models_of_other_trades(tmp_path):
    from engines.sheets import effect
    from engines.sheets.graph import Book
    F = A.kit("finance_models")
    assert set(READ_BY_EYE) == set(F.MODELS)
    vals = _calc(tmp_path, {m: f() for m, f in F.MODELS.items()})
    for m, (want, never) in READ_BY_EYE.items():
        got = {x.where for x in effect.outputs(Book(F.MODELS[m](), vals[m]))}
        assert got >= want and not got & never and len(got) <= 8, (m, got)


def test_a_cell_written_again_as_it_is_changes_nothing(tmp_path):
    """Right files: the formula that stands there, put in as the repair, moves no result by the smallest amount."""
    from engines.sheets import effect
    from engines.sheets.graph import Book
    vals = _calc(tmp_path, {n: f() for n, f in A.SOUND.items()})
    for n, make in A.SOUND.items():
        b = Book(make(), vals[n])
        fs = [_fix(x.sheet, x.at, x.f) for x in b.formulas][:60]
        effect.attach(b, fs, shake.Machine(b))
        assert not [f for f in fs if f["weight"] or f["effect"] is not None and any(e["now"] != e["fixed"] for e in f["effect"])], n
        assert n == "loop_on_purpose" or not [f["effect_why"] for f in fs if f["effect_why"]], n


ODD = {
    # the repair fills an empty cell that a total already reads
    "an empty cell": (("Model", "C4", None), ("Model", "C4", -5)),
    # the row starts to read another row than it did
    "a new reference": (("Model", "D6", "=-D3*Inputs!$B$4"), ("Model", "D6", "=-D5*Inputs!$B$4")),
    # a word where the margin belongs: every result is an error today
    "a word for a number": (("Inputs", "B3", "30 pct"), ("Inputs", "B3", 0.3)),
    # a formula where a figure belongs
    "a formula for a value": (("Model", "B2", "=50*3"), ("Model", "B2", 100)),
    # the middle year of a row, which the last year doesn't read
    "one year of a row": (("Model", "C6", "=C5*Inputs!$B$4"), ("Model", "C6", "=-C5*Inputs!$B$4"))}


def test_repairs_of_another_kind(tmp_path):
    sound = {"sound": A.small()}
    vals = _calc(tmp_path, {**sound, **{f"k{n}": A.plant(A.small(), slip) for n, (slip, _) in enumerate(ODD.values())}})
    for n, (name, (slip, fix)) in enumerate(ODD.items()):
        got, _ = _effect(A.plant(A.small(), slip), vals[f"k{n}"], fix)
        assert got["effect"] or "#VALUE!" in got["effect_why"], (name, got)
        for e in got["effect"] or ():
            assert _close(e["now"], _val(vals[f"k{n}"], e["cell"])) and _close(e["fixed"], _val(vals["sound"], e["cell"])), (name, e)
        assert got["weight"] > 0, (name, got)


def test_a_number_kept_as_text_that_still_counts_changes_nothing(tmp_path):
    """A spreadsheet reads "0.3 " as 0.3 in a product, so the repair is right and moves no result."""
    wb = A.plant(A.small(), ("Inputs", "B3", "0.3 "))
    got, _ = _effect(wb, _calc(tmp_path, {"a": wb})["a"], ("Inputs", "B3", 0.3))
    assert got["effect"] and got["weight"] == 0 and not got["effect_why"], got


@pytest.mark.parametrize("cell, formula, word", [("B4", "=-B7*0.1", "circle|differently"), ("B4", '=-CUBEVALUE("x","y")', "CUBEVALUE"), ("B4", '=-LEN(CELL("filename",A1))', "CELL")])
def test_a_result_that_rests_on_a_cell_nobody_can_work_out(cell, formula, word, tmp_path):
    """The only result reads the cell: None with the reason, never a guess and never "changes nothing"."""
    wb = A.plant(A.small(), ("Summary", "B1", f"=Model!D7+0*Model!{cell}"), ("Summary", "A2", None), ("Summary", "B2", None), ("Model", "D5", "=SUM(D4:D4)"), ("Model", cell, formula))
    wb.calculation.iterate = True
    got, _ = _effect(wb, _calc(tmp_path, {"a": wb})["a"], ("Model", "D5", "=SUM(D3:D4)"))
    assert got["effect"] is None and got["weight"] == 0 and any(w in got["effect_why"] for w in word.split("|")), got


def test_a_circle_is_never_promised_and_its_repair_is(tmp_path):
    """The figure of a circle depends on how many rounds were made. Here it has settled to the last digit, which no reader can know, so the evaluator
    agrees with every cell of it: a result behind it still isn't promised. The repair that takes the circle out is known."""
    from engines.sheets import effect
    from engines.sheets.graph import Book
    wb = A.plant(A.small(), ("Summary", "B1", "=Model!D7+0*Model!B4"), ("Summary", "A2", None), ("Summary", "B2", None), ("Model", "D5", "=SUM(D4:D4)"), ("Model", "B4", "=-B7*0.1"))
    wb.calculation.iterate = True
    vals = _calc(tmp_path, {"a": wb})["a"]
    net = 30 * .75 / (1 + .75 * .1)
    for at, v in (("B4", -net * .1), ("B5", 30 - net * .1), ("B6", -(30 - net * .1) * .25), ("B7", net)):
        vals["Model"][at].value = v
    b = Book(wb, vals)
    m = shake.Machine(b)
    assert not m.lost and m.loops
    fs = [_fix("Model", "D5", "=SUM(D3:D4)"), _fix("Model", "B4", -5)]
    effect.attach(b, fs, m)
    assert fs[0]["effect"] is None and "circle" in fs[0]["effect_why"], fs[0]
    both = effect.combined(b, fs, m)
    assert [round(e["fixed"], 6) for e in both["effect"] if e["cell"] == "Summary!B1"] == [23.475], both
    assert fs[1]["effect"] and all(e["now"] == e["fixed"] or e["cell"].startswith("Model!B") for e in fs[1]["effect"]), fs[1]


def test_a_circle_somewhere_else_takes_nothing_from_the_others(tmp_path):
    slip = A.SLIPS["total skips a line"]
    wb = A.plant(A.small(), slip, ("Inputs", "D1", "=E1*0.5+1"), ("Inputs", "E1", "=D1*0.5"))
    wb.calculation.iterate = True
    got, _ = _effect(wb, _calc(tmp_path, {"a": wb})["a"], (slip[0], slip[1], slip[3]))
    assert {e["cell"] for e in got["effect"]} >= {"Summary!B1", "Summary!B2"} and got["weight"] > 0, got


@pytest.mark.parametrize("formula", ['=-CUBEVALUE("x","y")', '=-LEN(CELL("filename",A1))'])
def test_the_repair_of_the_cell_nobody_can_work_out_is_known(formula, tmp_path):
    """The other way round: the cell that isn't trusted is the one that is repaired, so nothing that is left rests on it."""
    wb = A.plant(A.small(), ("Model", "D4", formula))
    vals = _calc(tmp_path, {"a": wb, "b": A.small()})
    got, _ = _effect(wb, vals["a"], ("Model", "D4", -5))
    fixed = {e["cell"]: e["fixed"] for e in got["effect"] or ()}
    assert got["weight"] > 0 and all(_close(v, _val(vals["b"], k)) for k, v in fixed.items()) and (fixed or "23.4" in got["effect_why"]), got


def test_a_cell_nobody_trusts_elsewhere_takes_nothing_from_the_others(tmp_path):
    """The untrusted cell stands beside the model and no result reads it: every effect stays known."""
    slip = A.SLIPS["total skips a line"]
    wb = A.plant(A.small(), slip, ("Inputs", "D1", '=LEN(CELL("filename",A1))'))
    got, _ = _effect(wb, _calc(tmp_path, {"a": wb})["a"], (slip[0], slip[1], slip[3]))
    assert got["effect"] and got["weight"] > 0 and {e["cell"] for e in got["effect"]} >= {"Summary!B1", "Summary!B2"}, got


def test_questions_come_back_with_what_is_proved(tmp_path):
    """shake.check gives both; the reader of its list tells them apart by the level."""
    from engines.sheets import logic
    wb = A.small()
    wb.save(tmp_path / "m.xlsx")
    b = _book(tmp_path / "m.xlsx")
    one = logic.Logic(b)
    one.run()
    found, note = shake.check(str(tmp_path / "m.xlsx"))
    assert isinstance(found, list) and isinstance(note, str)
    assert {(f["rule"], f["where"]) for f in one.asked} <= {(f["rule"], f["where"]) for f in found}


def test_a_year_that_moves_alone_is_the_one_that_is_shown(tmp_path):
    """No summary: the last year stands for the row, and a repair of the year before moves only that year."""
    wb = A.small()
    del wb["Summary"]
    slip = ("Model", "C6", "=C5*Inputs!$B$4", "=-C5*Inputs!$B$4")
    vals = _calc(tmp_path, {"a": A.plant(wb, slip), "b": A.small()})
    got, _ = _effect(A.plant(wb, slip), vals["a"], (slip[0], slip[1], slip[3]))
    e = next(e for e in got["effect"] if e["cell"] == "Model!C7")
    assert e["label"] == "Net, 2026" and _close(e["fixed"], _val(vals["b"], "Model!C7")) and got["weight"] > 0


def test_an_answer_that_turns_is_said(tmp_path):
    """The figures stay, the verdict on the covenant doesn't."""
    wb = A.kit("finance_models").plant("solar: limit compared the wrong way")
    got, _ = _effect(wb, _calc(tmp_path, {"a": wb})["a"], ("Results", "D2", '=IF(B2>=C2,"Pass","Breach")'))
    assert got["weight"] == 0 and all(e["now"] == e["fixed"] for e in got["effect"])
    assert "Results!D2" in got["effect_why"] and "Breach today and Pass" in got["effect_why"]


def test_a_result_that_is_an_error_today_is_named_and_weighs(tmp_path):
    wb = A.plant(A.small(), ("Inputs", "B3", "n/a"))
    got, _ = _effect(wb, _calc(tmp_path, {"a": wb})["a"], ("Inputs", "B3", 0.3))
    assert got["effect"] is None and "#VALUE!" in got["effect_why"] and "23.4" in got["effect_why"] and got["weight"] >= 1, got


@pytest.mark.parametrize("fix, word", [
    (("Model", "C2", "=D7"), "circle"), (("Model", "C2", "=Budget!C2"), "Budget"), (("Model", "C2", "=CUBEVALUE(\"a\",\"b\")"), "CUBEVALUE"), (("Model", "C2", "=B2*("), "can't be worked out"),
    (("Budget", "C2", 1), "not in the workbook")])
def test_a_repair_that_can_not_be_tried_says_why(fix, word, tmp_path):
    got, _ = _effect(A.small(), _calc(tmp_path, {"a": A.small()})["a"], fix)
    assert got["effect"] is None and got["weight"] == 0 and word in got["effect_why"], got


def test_one_result_nobody_can_work_out_leaves_the_others_known(tmp_path):
    slip = A.SLIPS["total skips a line"]
    wb = A.plant(A.small(), slip, ("Summary", "A3", "From the cube"), ("Summary", "B3", '=Model!D7+N(CELL("row",A1))'))
    got, b = _effect(wb, _calc(tmp_path, {"a": wb})["a"], (slip[0], slip[1], slip[3]))
    assert {e["cell"] for e in got["effect"]} >= {"Summary!B1", "Summary!B2"} and "Summary!B3" not in {e["cell"] for e in got["effect"]}
    assert "Summary!B3" in got["effect_why"] and "CELL" in got["effect_why"] and got["weight"] > 0


def test_a_workbook_too_large_or_a_time_too_short_says_so(tmp_path, monkeypatch):
    slip = A.SLIPS["total skips a line"]
    vals = _calc(tmp_path, {"a": A.plant(A.small(), slip)})["a"]
    got, _ = _effect(A.plant(A.small(), slip), vals, (slip[0], slip[1], slip[3]), seconds=-1)
    assert got["effect"] is None and "time" in got["effect_why"]
    monkeypatch.setattr(shake, "MAX_FORMULAS", 10)
    got, _ = _effect(A.plant(A.small(), slip), vals, (slip[0], slip[1], slip[3]))
    assert got["effect"] is None and "formulas" in got["effect_why"]


def test_the_time_goes_to_what_is_proved_first(tmp_path, monkeypatch):
    from engines.sheets import effect
    from engines.sheets.graph import Book
    b = Book(A.small(), _calc(tmp_path, {"a": A.small()})["a"])
    m, order = shake.Machine(b), []
    monkeypatch.setattr(m, "repair", lambda new, wanted: order.append(next(iter(new))) or ({}, dict.fromkeys(wanted, "x")))
    fs = [{**_fix("Model", "C3", 1), "level": "question"}, _fix("Model", "D3", 2)]
    effect.attach(b, fs, m)
    assert order == [("Model", 3, 4), ("Model", 3, 3)]


def test_what_the_time_left_out_is_said_in_the_note(tmp_path, monkeypatch):
    """The workbook was read and the time ran out: what is found stays, and the note says what was not tried. In time, there is no note."""
    from engines.sheets import effect
    A.kit("finance_models").MODELS["statements"]().save(tmp_path / "m.xlsx")
    found, note = shake.check(str(tmp_path / "m.xlsx"))
    assert "time" not in note
    whole = shake.Machine.alone

    def late(self, *a, **kw):
        self.end = 0
        return whole(self, *a, **kw)
    monkeypatch.setattr(shake.Machine, "alone", late)
    _, note = shake.check(str(tmp_path / "m.xlsx"))
    assert "ran out before every check" in note
    keep = effect.attach
    monkeypatch.setattr(effect, "attach", lambda b, fs, m, why="": keep(b, [f.update(fix={"cell": "Summary!B1", "value": 2}) or f for f in fs], m, why, seconds=-1))
    A.plant(A.small(), A.SLIPS["total skips a line"]).save(tmp_path / "n.xlsx")
    found, note = shake.check(str(tmp_path / "n.xlsx"))
    assert found and f"for {len(found)} of {len(found)} findings" in note, note


def test_a_repair_that_stumbles_costs_its_effect_and_no_finding(tmp_path, monkeypatch):
    from engines.sheets import effect
    A.plant(A.small(), A.SLIPS["total skips a line"]).save(tmp_path / "m.xlsx")
    whole = shake.check(str(tmp_path / "m.xlsx"))[0]
    monkeypatch.setattr(effect, "outputs", lambda b, m=None: 1 / 0)
    found = shake.check(str(tmp_path / "m.xlsx"))[0]
    assert whole and [f["message"] for f in found] == [f["message"] for f in whole]
    assert all(f["effect"] is None and "ZeroDivisionError" in f["effect_why"] for f in found)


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
