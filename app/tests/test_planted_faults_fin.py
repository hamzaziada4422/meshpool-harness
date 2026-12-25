"""Does the end-of-turn check see a fault in the logic of a finance model, and keep quiet about a good one? (brief of the finance run, D1 and D2)

The twelve faults of testkit/planted_faults.py, then models built in other ways: other trades, languages, periods in rows, years that end in March or June."""
import importlib.util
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
