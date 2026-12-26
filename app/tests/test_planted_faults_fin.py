"""Does the end-of-turn check see a fault in the logic of a finance model, and keep quiet about a good one? (brief of the finance run, D1 and D2)

The twelve faults of testkit/planted_faults.py, then models built in other ways: other trades, languages, periods in rows, years that end in March or June."""
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[2] / "testkit"


def _kit(name):
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, KIT / f"{name}.py")
        sys.modules[name] = mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    return sys.modules[name]


def _said(tmp_path, wb, request="Build the model"):
    from meshpool_harness import office_finish as O
    wb.save(tmp_path / "Model.xlsx")
    r = O.check_file(tmp_path, "Model.xlsx", render=False, request=request)
    assert not r["error"], r["error"]
    return [x["message"] for x in r["fails"] if x["scope"] == "content"], r


def _noticed(folder):
    """What code hands to the reader as a fact, and to nobody else."""
    from openpyxl import load_workbook

    from engines.sheets import logic, qa
    from engines.sheets.graph import Book
    vals, why = qa.values_or_why(str(folder / "Model.xlsx"))
    assert vals is not None, why
    return [x["message"] for x in logic.noticed(Book(load_workbook(folder / "Model.xlsx"), vals))]


def test_a_tolerance_and_a_count_belong_in_a_check():
    from engines.forge.plain_budget import literals
    assert literals("=ABS(Model!E7-(Inputs!C5-3*Inputs!C7))<0.01", check=True) == []
    assert literals("=ABS(SUM(Scenarios!B5:C5)-1)<0.0001", check=True) == [1.0]
    assert literals('=IF(COUNTIF(B2:B9,"OK")=8,"OK","ERROR")', check=True) == []
    assert literals("=ABS(Model!E7-1250)<5000", check=True) == [1250.0, 5000.0]      # a typed target and a wide margin are still typed
    assert literals("=Inputs!C5*3") == [3.0]


def test_the_twelve_planted_faults(tmp_path):
    P = _kit("planted_faults")
    missed = []
    for n, (name, (plant, words)) in enumerate(P.FAULTS.items()):
        wb = P.base()
        plant(wb)
        d = tmp_path / str(n)
        d.mkdir()
        said, _ = _said(d, wb, "Build a three-year model with a downside case for Northfield Cold Storage")
        seen = _noticed(d)
        if not n:
            assert said + seen == []
            continue
        if not any(w in x for x in said + seen for w in words):
            missed.append(name)
    assert missed == [] or len(missed) <= 1, missed


MODELS = list(_kit("finance_models").MODELS)


@pytest.mark.parametrize("group", range(4))
def test_other_kinds_of_model_good_and_with_one_fault(group, tmp_path):
    """The models of testkit/finance_models.py: no word about a good one and nothing noticed in it; the fault of the others said, noticed for the reader, or his alone to find."""
    from meshpool_harness import office_finish as O
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        pytest.skip("LibreOffice is not installed")
    F, mine = _kit("finance_models"), MODELS[group::4]
    jobs = [(m, "", F.MODELS[m]()) for m in mine] + [(m, f, F.plant(f)) for f, (m, _, _) in F.FAULTS.items() if m in mine]
    for n, (_, _, wb) in enumerate(jobs):
        wb.save(tmp_path / f"Model_{n:03d}.xlsx")
    subprocess.run([exe, f"-env:UserInstallation=file://{tmp_path}/profile", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(tmp_path / "calc"),
                    *map(str, sorted(tmp_path.glob("*.xlsx")))], capture_output=True, check=True, timeout=240)
    from openpyxl import load_workbook

    from engines.sheets import logic
    from engines.sheets.graph import Book
    out, seen = {}, {}
    for n, (m, f, _) in enumerate(jobs):
        p = tmp_path / "calc" / f"Model_{n:03d}.xlsx"
        r = O.check_file(p.parent, p.name, render=False, request="Build the model")
        assert not r["error"], (m, f, r["error"])
        out[m, f] = [x["message"] for x in r["fails"] if x["scope"] == "content"]
        seen[m, f] = [x["message"] for x in logic.noticed(Book(load_workbook(p), load_workbook(p, data_only=True)))]
    assert {m: out[m, ""] + seen[m, ""] for m in mine if out[m, ""] or seen[m, ""]} == {}
    assert all(any(w in x for x in out[m, f] for w in F.FAULTS[f][2]) for m, f in out if f in SAID)
    missed = [f for m, f in out if f and f not in NOT_BY_CODE and not any(w in x for x in out[m, f] + seen[m, f] for w in F.FAULTS[f][2])]
    assert missed == []


# what nobody can have meant is said without asking a reader
SAID = ("budget: a figure stored as text", "3s: balance checked against itself")
# what needs somebody who knows finance: a cost that is added, a cover on interest alone, a factor turned round. The second reader finds it or nobody does
NOT_BY_CODE = (
    "fr: tax added to profit", "fr: exit equity adds the debt", "fr: cover upside down", "13w: a yearly rate in a week",
    "13w: rent left out of payments", "budget: variance on the actual", "group: net debt adds the cash", "dcf: capex added back",
    "dcf: per share from the enterprise value", "3s: receivables growth added", "3s: interest left out", "ar: a yearly rate in a quarter",
    "ar: cover on interest alone", "ar: the limit the wrong way round", "cap: share of the value before", "price: margin on cost",
    "book: longer delay recovers more", "book: breach read as a pass", "re: vacancy adds rent", "re: downside better than base",
    "solar: a year's interest each half-year", "solar: cover ignores the repayment", "solar: limit compared the wrong way",
    "merger: interest raises the profit", "merger: synergies left out of the sum", "mine: royalty adds money", "fr cash: payments added",
    "group: Europe at the closing rate", "dcf: tax on EBITDA", "bond: factor turned round", "cap: the round counted as cash",
    "cap: proceeds paid twice", "cap: churn added", "bank: deposit cost added to income", "bank: dividends never leave the equity",
    "bank: loan losses left out", "mine: discount factor rises", "fund: DPI adds what was paid in", "fund: profit adds what was paid in",
    "wacc: debt and equity shares swapped", "wacc: tax raises the cost of debt", "wacc: grid adds the growth", "fr budget: result adds the spending",
    "ar hotel: total counts the rooms alone",
)


def test_a_finding_names_the_cell_the_values_and_the_reason(tmp_path):
    F = _kit("finance_models")
    said, r = _said(tmp_path, F.plant("3s: balance checked against itself"))
    x = next(x for x in r["fails"] if x["rule"].startswith("logic:"))
    assert x["scope"] == "content" and x["where"].startswith("Checks!") and x["said"] and x["should"] and x["why"] and x["where"] in x["message"]


def test_a_fault_in_the_logic_reaches_the_maker_whoever_built_the_file():
    from meshpool_harness import office_finish as O
    logic = {"rule": "logic:text_number", "message": "Model!C6: '411' is text", "scope": "content"}
    look = {"rule": "X5", "message": "a column is narrow", "scope": "content"}
    kept = O.fixable({"files": [{"file": "Model.xlsx", "tool": "excel", "error": "", "fails": [logic, look], "unchecked": [], "engine_built": True}]})
    assert [x["rule"] for r in kept for x in r["fails"]] == ["logic:text_number"], kept


def test_a_workbook_that_cannot_be_moved_says_so(tmp_path):
    from openpyxl import load_workbook
    F = _kit("finance_models")
    wb = F.MODELS["bank"]()
    ws = wb["Bank"]
    for c in "CDE":
        ws[f"{c}20"] = "=WEBSERVICE(\"x\")+Assumptions!B2"
    _, r = _said(tmp_path, wb)
    assert any("could not be worked out" in x for x in r["unchecked"]), r["unchecked"]
    assert load_workbook(tmp_path / "Model.xlsx")


HABITS = list(_kit("finance_habits").MODELS)


@pytest.mark.parametrize("group", range(3))
def test_a_harmless_habit_is_no_fault(group, tmp_path):
    """The good models of testkit/finance_habits.py, plain and dressed as a bank does it: not a word about any of them."""
    from meshpool_harness import office_finish as O
    H = _kit("finance_habits")
    said = {}
    for m in HABITS[group::3]:
        for how in (lambda wb: wb, H.dressed):
            how(H.MODELS[m]()).save(tmp_path / "Model.xlsx")
            r = O.check_file(tmp_path, "Model.xlsx", render=False, request="Build the model")
            assert not r["error"], (m, r["error"])
            said.setdefault(m, []).extend(f"[{x['rule']}] {x['message']}" for x in r["fails"] if x["scope"] == "content")
    assert {m: v for m, v in said.items() if v} == {}


def _habit(tmp_path, model, *cells):
    wb = _kit("finance_habits").MODELS[model]()
    for sheet, ref, value in cells:
        wb[sheet][ref] = value
    return _said(tmp_path, wb)


def test_the_fault_that_looks_like_the_habit_is_still_found(tmp_path):
    # cash worked out as what is missing from the other side: the balance sheet closes whatever the model does
    said, r = _habit(tmp_path, "net_assets", *[("Model", f"{k}12", f"={k}15+{k}18+{k}21-{k}10-{k}11") for k in "CDE"])
    assert any(x["rule"] in ("X3", "sheets:plug_line") and "Cash" in x["message"] for x in r["fails"]), said
    # a result typed beside the axis it belongs to
    said, _ = _habit(tmp_path, "exit_table", ("Returns", "B5", 295))
    assert any(x.startswith("Returns: 1 typed-in") and "(B5)" in x for x in said), said


def test_a_fault_is_told_once_for_the_formula_and_its_copies(tmp_path):
    said, r = _habit(tmp_path, "net_assets", *[("Model", f"{k}2", f"={p}2*1.05") for p, k in zip("BCD", "CDE")])
    told = [x for x in said if "1.05" in x]
    assert len(told) == 1 and "Model!C2" in told[0] and "D2" in told[0] and "E2" in told[0], said


def test_a_block_without_a_source_line_still_needs_one(tmp_path):
    wb = _kit("finance_habits").dressed(_kit("finance_habits").MODELS["source_below"]())
    for row in wb["Model"].iter_rows():
        for c in row:
            if str(c.value).startswith("Source:"):
                c.value = None
    said, _ = _said(tmp_path, wb)
    assert any("no Source" in x for x in said), said


def test_repaying_more_and_waiting_longer_are_no_faults(tmp_path):
    _habit(tmp_path, "longer_terms")
    assert _noticed(tmp_path) == []


def test_a_row_of_inputs_that_drives_nothing_is_marked_once_for_the_reader(tmp_path):
    from engines.sheets.read_model import Model
    units = ("North", "South", "East", "West", "Export")
    wb = _kit("finance_habits").book(
        Inputs=[("Assumption", *units, "Source"), ("Revenue growth", 0.04, 0.05, 0.05, 0.04, 0.03, "Plan"), ("EBITDA margin", 0.2, 0.21, 0.22, 0.22, 0.23, "Plan"), ("Cost ratio", 0.79, 0.78, 0.77, 0.77, 0.76, "Plan"),
                ("Capex / revenue", 0.04, 0.04, 0.05, 0.05, 0.05, "Plan"), ("Revenue 2026 ($m)", 640, 210, 95, 130, 77, "Accounts")],
        Model=[("$m, 2027", *units), ("Revenue", *[f"=Inputs!{k}6*(1+Inputs!{k}2)" for k in "BCDEF"]), ("EBITDA", *[f"={k}2*(1-Inputs!{k}4)" for k in "BCDEF"]),
               ("Capex", *[f"=-{k}2*Inputs!{k}5" for k in "BCDEF"]), ("Free cash flow", *[f"={k}3+{k}4" for k in "BCDEF"])])
    said, _ = _said(tmp_path, wb)
    told = [x for x in Model(tmp_path / "Model.xlsx").page().splitlines() if "no formula reads" in x]
    assert len(told) == 1 and told[0].startswith("B3:F3: EBITDA margin") and not any("no formula reads" in x for x in said)


@pytest.mark.parametrize("model, cell, formula", [("budget_rows", "Months!B9", "=SUM(B3:B7)"), ("fund", "Flows!E5", "=B5-D5")])
def test_one_fault_of_a_cell_is_noticed_once_and_said_to_nobody(tmp_path, model, cell, formula):
    from openpyxl import load_workbook

    from engines.sheets import logic, qa, shake
    from engines.sheets.graph import Book
    wb = _kit("finance_models").MODELS[model]()
    sheet, _, at = cell.rpartition("!")
    wb[sheet][at] = formula
    p = str(tmp_path / "m.xlsx")
    wb.save(p)
    assert [f["where"] for f in logic.noticed(Book(load_workbook(p), qa.values_or_why(p)[0]))] == [cell] and shake.check(p) == ([], "")
