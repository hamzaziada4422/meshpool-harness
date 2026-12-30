"""testkit/model_compare.py: the same sixteen jobs for each model, the numbers checked by code, on this computer only unless
--paid is said. A figure that is missing is not a figure that is wrong, and one written the way its country writes it is
right. Against a stand-in only; nothing here is a live result."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[2] / "testkit"
SCRIPT = KIT / "model_compare.py"
FINANCE = ["credit-trade-line", "equity-lbo-software", "equity-merger-packaging", "budget-actual-dairy-egypt", "month-end-rec-payments",
           "deal-teaser-buyers", "credit-arabic-spread", "check-model-mistakes"]


def _load(path):
    spec = importlib.util.spec_from_file_location(path.stem + "_under_test", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def MC():
    assert SCRIPT.is_file(), "there is no comparison to run"
    return _load(SCRIPT)


def test_the_sixteen_jobs(MC):
    ids = MC.jobs()
    assert set(FINANCE) <= set(ids) and len(ids) == len(set(ids)) == 16
    prompts = _load(KIT / "deck_bench" / "run_deck.py").PROMPTS
    assert len(set(ids) - set(FINANCE)) == len(prompts) == 8


def fig(name, value, unit):
    return {"figures": [{"name": name, "value": value, "unit": unit, "how": ""}]}


RIGHT = [
    ("Debtors in the list: KES 403.6 m", fig("Debtors in the list", 403.6081, "KES m")),
    ("Debtors in the list came to KES 403,608 thousand.", fig("Debtors in the list", 403.6081, "KES m")),
    ("Balance in the ledger | 116.047,85 €", fig("Balance in the ledger", 116047.85, "EUR")),
    ("Balance in the ledger 116 047,85 EUR", fig("Balance in the ledger", 116047.85, "EUR")),
    ("Senior loan ٥٦٠ مليون", fig("Senior loan", 560, "SEK m")),
    ("Inventory 2025: ٢٦٨٬٩١٥", fig("Inventory 2025", 268915, "EGP thousand")),
    ("Inventory 2025: EGP 268.9 million", fig("Inventory 2025", 268915, "EGP thousand")),
    ("Rent for the year: Rs 12,34,567", fig("Rent for the year", 1234567, "INR")),
    ("Rent for the year: 12.35 lakh", fig("Rent for the year", 1234567, "INR")),
    ("Orders after midnight: (508.70)", fig("Orders after midnight", -508.7, "EUR")),
    ("Orders after midnight: -508.70", fig("Orders after midnight", -508.7, "EUR")),
    ("Orders after midnight: −509", fig("Orders after midnight", -508.7, "EUR")),
    ("Price / reported EBITDA FY27: 15.9x", fig("Price / reported EBITDA FY27", 15.8784, "x")),
    ("In 2025 the senior loan was SEK 560m, as agreed on 3 March 2026.", fig("Senior loan", 560, "SEK m")),
]
WRONG = [
    ("Senior loan: SEK 740 m", fig("Senior loan", 560, "SEK m")),
    ("Senior loan: SEK 56 m", fig("Senior loan", 560, "SEK m")),
    ("Balance in the ledger | 116.147,85 €", fig("Balance in the ledger", 116047.85, "EUR")),
    ("Inventory 2025: ٢٦٨٬٥١٩", fig("Inventory 2025", 268915, "EGP thousand")),
]
MISSING = [
    ("The bank lends against debtors and stock.", fig("Senior loan", 560, "SEK m")),
    ("The senior loan is agreed and signed in 2026.", fig("Senior loan", 560, "SEK m")),
    ("", fig("Senior loan", 560, "SEK m")),
]


@pytest.mark.parametrize("state,text,key", [("right", *x) for x in RIGHT] + [("wrong", *x) for x in WRONG] + [("missing", *x) for x in MISSING])
def test_a_figure_is_right_wrong_or_missing(MC, state, text, key):
    row, = MC.figures(text, key)
    assert (row["name"], row["state"]) == (key["figures"][0]["name"], state)


@pytest.mark.parametrize("case", FINANCE)
def test_every_key_can_be_read_and_an_answer_that_gives_it_is_all_right(MC, case):
    key = json.loads((KIT / "finance_cases" / case / "key.json").read_text(encoding="utf-8"))
    numbers = [f for f in key["figures"] if isinstance(f["value"], (int, float))]
    text = "\n".join(f"{f['name']}: {f['value']} {f['unit']}" for f in numbers)
    rows = MC.figures(text, key)
    assert len(rows) == len(key["figures"]) and not [r for r in rows if r["state"] == "wrong"]
    assert len([r for r in rows if r["state"] == "right"]) >= len(numbers)


@pytest.mark.parametrize("url", ["https://llm.example.com/v1", "http://10.0.0.5:8911/v1", "http://127.0.0.1.example.com/v1", "https://localhost@example.com/v1"])
def test_an_address_elsewhere_is_refused_before_anything_starts(MC, url, tmp_path):
    out = tmp_path / "out"
    r = subprocess.run([sys.executable, str(SCRIPT), "--model", f"stand-in={url}", "--out", str(out)], capture_output=True, text=True, timeout=60)
    assert r.returncode != 0 and "--paid" in r.stderr + r.stdout and not out.exists()


@pytest.mark.parametrize("url", ["http://127.0.0.1:8911/v1", "http://localhost:8911/v1", "http://[::1]:8911/v1"])
def test_an_address_on_this_computer_is_not(MC, url):
    assert not MC.refused(url, paid=False)


def test_failed_and_unfinished_runs_stay_in_the_table(MC):
    rows = [{"model": "stand-in-a", "job": "credit-trade-line", "state": "done", "quality": 8.0, "right": 5, "wrong": 1, "missing": 2, "seconds": 60, "cost": 0.0},
            {"model": "stand-in-a", "job": "a", "state": "failed", "why": "no file"},
            {"model": "stand-in-b", "job": "a", "state": "unfinished", "why": "the time was up"}]
    text = MC.table(rows)
    for x in ("stand-in-a", "stand-in-b", "credit-trade-line", "failed", "unfinished", "no file"):
        assert x in text
    assert "wrong" in text.lower() and "missing" in text.lower()
