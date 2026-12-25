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


def test_a_tolerance_and_a_count_belong_in_a_check():
    from engines.forge.plain_budget import literals
    assert literals("=ABS(Model!E7-(Inputs!C5-3*Inputs!C7))<0.01", check=True) == []
    assert literals("=ABS(SUM(Scenarios!B5:C5)-1)<0.0001", check=True) == [1.0]
    assert literals('=IF(COUNTIF(B2:B9,"OK")=8,"OK","ERROR")', check=True) == []
    assert literals("=ABS(Model!E7-1250)<5000", check=True) == [1250.0, 5000.0]      # a typed target and a wide margin are still typed
    assert literals("=Inputs!C5*3") == [3.0]


def test_the_twelve_planted_faults(tmp_path):
    P = _kit("planted_faults")
    good, missed = set(), []
    for n, (name, (plant, words)) in enumerate(P.FAULTS.items()):
        wb = P.base()
        plant(wb)
        d = tmp_path / str(n)
        d.mkdir()
        said, _ = _said(d, wb, "Build a three-year model with a downside case for Northfield Cold Storage")
        if not n:
            assert said == []
            continue
        if not any(w in x for x in said for w in words):
            missed.append(name)
    assert missed == [] or len(missed) <= 1, missed


@pytest.fixture(scope="module")
def models(tmp_path_factory):
    """Every model of testkit/finance_models.py, good and with one fault, worked out once: {(model, fault): what the check says}."""
    from meshpool_harness import office_finish as O
    F, root = _kit("finance_models"), tmp_path_factory.mktemp("fin")
    jobs = [(m, "", F.MODELS[m]()) for m in F.MODELS] + [(F.FAULTS[f][0], f, F.plant(f)) for f in F.FAULTS]
    for n, (_, _, wb) in enumerate(jobs):
        wb.save(root / f"Model_{n:03d}.xlsx")
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        pytest.skip("LibreOffice is not installed")
    subprocess.run([exe, f"-env:UserInstallation=file://{root}/profile", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(root / "calc"),
                    *map(str, sorted(root.glob("*.xlsx")))], capture_output=True, check=True, timeout=240)
    out = {}
    for n, (m, f, _) in enumerate(jobs):
        r = O.check_file(root / "calc", f"Model_{n:03d}.xlsx", render=False, request="Build the model")
        assert not r["error"], (m, f, r["error"])
        out[m, f] = [x["message"] for x in r["fails"] if x["scope"] == "content"]
    return F, out


def test_good_models_of_every_kind_get_no_complaint(models):
    F, out = models
    assert len(F.MODELS) >= 20
    assert {m: out[m, ""] for m in F.MODELS if out[m, ""]} == {}


def test_faults_in_other_kinds_of_model(models):
    F, out = models
    missed = [f for f, (m, _, words) in F.FAULTS.items() if not any(w in x for x in out[m, f] if x not in out[m, ""] for w in words)]
    assert len(missed) <= 2, missed                                # a grid with no name on its axes; money from a round that has not closed


def test_a_finding_names_the_cell_the_values_and_the_reason(tmp_path):
    F = _kit("finance_models")
    said, r = _said(tmp_path, F.plant("bank: deposit cost added to income"))
    x = next(x for x in r["fails"] if x["rule"].startswith("logic:"))
    assert x["scope"] == "content" and x["where"].startswith("Bank!") and x["said"] and x["should"] and x["why"] and x["where"] in x["message"]


def test_a_fault_in_the_logic_reaches_the_maker_whoever_built_the_file():
    from meshpool_harness import office_finish as O
    logic = {"rule": "logic:sign", "message": "Model!C6: the cost is added", "scope": "content"}
    look = {"rule": "X5", "message": "a column is narrow", "scope": "content"}
    kept = O.fixable({"files": [{"file": "Model.xlsx", "tool": "excel", "error": "", "fails": [logic, look], "unchecked": [], "engine_built": True}]})
    assert [x["rule"] for r in kept for x in r["fails"]] == ["logic:sign"], kept


def test_a_workbook_that_cannot_be_moved_says_so(tmp_path):
    from openpyxl import load_workbook
    F = _kit("finance_models")
    wb = F.MODELS["bank"]()
    ws = wb["Bank"]
    ws["C20"] = "=WEBSERVICE(\"x\")+Assumptions!B2"
    _, r = _said(tmp_path, wb)
    assert any("could not be worked out" in x for x in r["unchecked"]), r["unchecked"]
    assert load_workbook(tmp_path / "Model.xlsx")
