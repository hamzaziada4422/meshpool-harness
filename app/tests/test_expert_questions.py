"""What a senior reviewer would ask before signing is asked, once, with what hangs on it (30 Dec 2026: inputs without a source and an exit multiple
that names no peers were found and written to qa.json only). A list, a tracker, a budget and a layout of the person's own get no such question."""
import json
import re
import time
from pathlib import Path

import pytest
from openpyxl.styles import Font

import audit_books as A
from engines.forge.common import find_soffice
from meshpool_harness import dcf_net as NET
from meshpool_harness import office_finish as OF

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
BLUE = Font(color="FF0000FF")


@pytest.fixture(autouse=True)
def _on(monkeypatch, tmp_path):
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))


def _turn(root, save, request="Build me a valuation model of the company in Excel", reply="The model is in model.xlsx.", before=None):
    root.mkdir(exist_ok=True)
    since = time.time() - 2
    save(root / "model.xlsx")
    g = OF.Gate(root, since, request=request, before=before)
    sent = []
    while len(sent) < 6 and (msg := g.step(reply)):
        sent.append(msg)
    return sent, g.note


def _sourced(gaps=("Growth", "Margin", "Tax rate")):
    """A model with a Source column, empty beside some inputs. Growth moves the answer most."""
    rows = [("Sales in 2026 (USD m)", 200), ("Growth", 0.2), ("Margin", 0.3), ("Tax rate", 0.02), ("Discount rate", 0.09)]
    wb = A.book(Inputs=[("Item", "Value", "Source"), *[(n, v, None if n in gaps else "Annual report 2025, page 41") for n, v in rows]],
                DCF=[("USD m", 2026, 2027, 2028, 2029), ("Sales", "=Inputs!$B$2", *[f"={c}2*(1+Inputs!$B$3)" for c in "BCD"]), ("Profit", *[f"={c}2*Inputs!$B$4" for c in "BCDE"]),
                     ("Tax", *[f"=-{c}3*Inputs!$B$5" for c in "BCDE"]), ("Cash flow", *[f"={c}3+{c}4" for c in "BCDE"])], Summary=[("Value today (USD m)", "=NPV(Inputs!$B$6,DCF!B5:E5)")])
    for r in range(2, 7):
        wb["Inputs"][f"B{r}"].font = BLUE
    return wb


def _count(text, word) -> int:
    return len(re.findall(word, text))


def test_inputs_without_a_source_are_one_question_with_the_one_that_matters_most(tmp_path):
    sent, note = _turn(tmp_path / "w", _sourced().save)
    assert not [m for m in sent if "are not right yet" in m], sent
    assert re.search(r"(?i)\bsource", note), note
    assert re.search(r"\b3\b|\bthree\b", note) and "Growth" in note and "Value today" in note, note
    assert _count(note.lower(), "source") == 1 and "Margin" not in note, note


def test_a_model_with_all_its_sources_gets_no_question(tmp_path):
    assert _turn(tmp_path / "w", _sourced(gaps=()).save) == ([], "")


# ------------------------------------------------------------------------------------------------ an exit multiple and its peers
def _dcf(multiple, source, tmp_path):
    cfg = json.loads((Path(__file__).parent / "data" / "dcf_kit" / "filled.json").read_text(encoding="utf-8"))
    cfg["terminal"]["exit_multiple"] = {"value": multiple, "source": source, "rationale": ""}
    return lambda p: NET.kit().build(cfg, str(p))


def test_an_exit_multiple_without_peers_is_asked_about_with_what_a_turn_is_worth(tmp_path):
    sent, note = _turn(tmp_path / "w", _dcf(9.0, "Our own view, December 2026", tmp_path), "Build a DCF of Harbor Biscuit Co in Excel")
    assert not [m for m in sent if "names no peer set" in m], sent
    assert re.search(r"(?i)exit multiple|EV/EBITDA", note) and re.search(r"(?i)\bpeers?\b", note), note
    assert _count(note, r"(?i)\bpeers?\b") <= 2 and re.search(r"\b9(?:\.0)?x?\b", note), note
    assert re.search(r"(?i)one turn|1x|one more|a turn", note), note


def test_an_exit_multiple_from_named_peers_gets_no_question(tmp_path):
    _, note = _turn(tmp_path / "w", _dcf(10.5, "Median of Alpha Foods 10.5x, Beta Snacks 9.8x and Gamma Bakers 11.2x, 14 Dec 2026", tmp_path), "Build a DCF of Harbor Biscuit Co in Excel")
    assert not re.search(r"(?i)exit multiple|names no peer", note), note


# ------------------------------------------------------------------------------------------------ no question at all
def _list():
    wb = A.book(Guests=[("Name", "Table", "Seats"), ("Lena", 4, 2), ("Omar", 4, 1), ("Ines", 7, 3)])
    for r in (2, 3, 4):
        wb["Guests"][f"C{r}"].font = BLUE
    return wb


def _budget():
    wb = A.book(Budget=[("Line", "January", "February"), ("Rent", 900, 900), ("Food", 410, 380), ("Total", "=SUM(B2:B3)", "=SUM(C2:C3)")])
    for c in ("B2", "C2", "B3", "C3"):
        wb["Budget"][c].font = BLUE
    return wb


def _own_layout():
    """The person's model: blue inputs, no Source column anywhere."""
    wb = A.lender_case()
    for r in range(2, 9):
        wb["Inputs"][f"B{r}"].font = BLUE
    return wb


@pytest.mark.parametrize("make, request_, before", [
    (_list, "Make a guest list in Excel", None), (A.tracker, "Make me a tracker in Excel", None), (_budget, "Make a budget for January and February in Excel", None),
    (_own_layout, "Set the tax rate to 25% in model.xlsx", {"model.xlsx"})], ids=["a list", "a tracker", "a budget", "their own layout"])
def test_a_list_a_tracker_a_budget_and_their_own_layout_get_no_question(make, request_, before, tmp_path):
    sent, note = _turn(tmp_path / "w", make().save, request_, before=before)
    assert not [m for m in [*sent, note] if re.search(r"(?i)\bsources?\b|\bpeers?\b", m)], (sent, note)
