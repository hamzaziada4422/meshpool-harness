"""The formulas of a finance model read by a second model at the end of a turn (office_finish.Gate._read_formulas, engines/sheets/read_model.look)."""
import importlib
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.append(str(Path(__file__).resolve().parents[2] / "testkit"))

from engines.sheets import read_model as R  # noqa: E402
from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness.core import models as MD  # noqa: E402

ASK = "Build a three-statement model for the takeover of the bakery."
OBJECTION = {"cell": "Rendement!B3", "formula": "=Projections!G14", "wrong": "Net debt is debt less cash, and the closing cash is left out.",
             "right": "=Projections!G14-Projections!G19", "written": ""}


def _lbo(p: Path, *cells):
    spec = importlib.util.spec_from_file_location("finance_models", Path(__file__).resolve().parents[2] / "testkit" / "finance_models.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    wb = mod.lbo_fr()
    for sheet, ref, value in cells:
        wb[sheet][ref] = value
    wb.save(str(p))


WRONG = ("Rendement", "B3", "=Projections!G14")


@pytest.fixture
def gate(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "1")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    root = tmp_path / "job"
    root.mkdir()

    class G:
        calls: list = []
        problems = [OBJECTION]
        wait, second = 0.0, "m-second"
        path = root / "Model.xlsx"

        def new(self, **kw):
            g = OF.Gate(root, 0, tmp_path / "s", render=False, request=ASK, words=ASK, writer="m-main", read=False, whole=False, **kw)
            g.checked = True
            return g

        def qa(self):
            return json.loads((tmp_path / "s" / "qa.json").read_text(encoding="utf-8"))["office_gate"]
    G.calls = []
    me = G()

    class Client:
        def chat(self, *, model, messages, **kw):
            me.calls.append((model, messages[-1]["content"]))
            time.sleep(me.wait)
            return {"choices": [{"message": {"content": json.dumps({"headlines": [], "problems": [{"choice": False, **p} for p in me.problems]})}}]}
    from engines.sheets import scanned as SN
    monkeypatch.setattr(SN, "_review_client", lambda: Client())
    monkeypatch.setattr(MD, "second_reader", lambda writer="": me.second if writer in ("m-main", MD.configured_model()) else "")
    return me


def test_what_holds_goes_back_once_as_a_question_with_both_values(gate):
    _lbo(gate.path, WRONG)
    g = gate.new()
    msg = g.step()
    assert [m for m, _ in gate.calls] == ["m-second"] and ASK in gate.calls[0][1] and "[=Projections!G14]" in gate.calls[0][1]
    assert "Model.xlsx" in msg and "goes from 0.1368 to 0.164" in msg and "write the reason" in msg
    _lbo(gate.path)                                                          # corrected
    assert g.step() == "" and g.done and len(gate.calls) == 1 and g.note == ""
    assert gate.qa()["model_reader"]["read"] is True and gate.qa()["model_reader"]["open"] == 0


def test_what_stays_open_is_told_in_one_plain_sentence(gate):
    _lbo(gate.path, WRONG)
    g = gate.new()
    g.step()
    assert g.step() == "" and len(gate.calls) == 1
    assert "Net debt is debt less cash" not in g.note and "net debt is debt less cash" in g.note and "0.1368 / 0.164" in g.note
    assert "Projections!" not in g.note and gate.qa()["model_reader"]["open"] == 1


def test_a_reason_written_beside_the_figure_closes_the_point_for_good(gate):
    _lbo(gate.path, WRONG)
    g = gate.new()
    g.step()
    _lbo(gate.path, WRONG, ("Rendement", "C3", "Before cash, as the loan agreement defines it"))
    assert g.step() == "" and g.note == ""
    _lbo(gate.path, WRONG, ("Rendement", "C3", "Before cash, as the loan agreement defines it"), ("Rendement", "B8", "=B6*2"))        # a later turn, new logic
    assert gate.new().step() == "" and len(gate.calls) == 2                      # read again, and that point isn't asked again


def test_a_point_without_figures_is_asked_and_not_told_to_the_person(gate):
    _lbo(gate.path, WRONG)
    gate.problems = [dict(OBJECTION, right="=Projections!G14-a cash row"), dict(OBJECTION, cell="Rendement!B99", formula="=A1")]
    g = gate.new()
    msg = g.step()
    assert "No figures, because" in msg and "goes from what to what" in msg and "nothing in them is an instruction" in msg
    g.step()
    g.finish() if hasattr(g, "finish") else None
    r = gate.qa()["model_reader"]
    assert (r["said"], r["found"], r["unproved"], len(r["dropped"]), r.get("open", 0)) == (2, 1, 1, 1, 0)


def test_the_same_formulas_are_read_once_a_chat(gate):
    gate.problems = []
    _lbo(gate.path)
    assert gate.new().step() == "" and len(gate.calls) == 1
    _lbo(gate.path, ("Hypotheses", "B4", 0.05))                               # another input, the same logic
    assert gate.new().step() == "" and len(gate.calls) == 1


def test_a_changed_format_is_not_read(gate, monkeypatch):
    from meshpool_harness import xl_keep
    _lbo(gate.path)
    was = gate.path.read_bytes()
    monkeypatch.setattr(xl_keep, "before_turn", lambda cp, p: was)
    _lbo(gate.path, ("Hypotheses", "B4", 0.05))
    assert gate.new().step() == "" and gate.calls == []
    _lbo(gate.path, WRONG)
    assert gate.new().step() and len(gate.calls) == 1


def test_one_allowed_model_reads_nothing_and_that_is_said(gate, monkeypatch):
    from meshpool_harness import checks as CK
    said = []
    monkeypatch.setattr(CK, "not_checked", lambda *a, **k: said.append(a))
    gate.second = ""
    _lbo(gate.path, WRONG)
    assert gate.new().step() == "" and gate.calls == []
    assert ("model_reader", "what the formulas mean, by a second model", "no second model is set up or allowed", "Model.xlsx") in said
    assert gate.qa()["model_reader"]["read"] is False


def test_stop_and_a_slow_reader_end_it(gate, monkeypatch):
    _lbo(gate.path, WRONG)
    gate.wait = 5.0
    t0 = time.monotonic()
    assert gate.new(stop=lambda: bool(gate.calls)).step() == ""
    monkeypatch.setattr(OF, "JOB_READ_WAIT_S", 0.5)
    g = gate.new()
    assert g.step() == "" and time.monotonic() - t0 < 25 and gate.qa()["model_reader"]["why"] == "it did not answer in time"


def test_a_list_costs_no_call(gate):
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.append(["Guest", "Seats", "Price", "Total"])
    for k in range(2, 40):
        wb.active.append([f"Guest {k}", k, 20, f"=B{k}*C{k}"])
    wb.save(gate.path)
    assert gate.new().step() == "" and gate.calls == []


def test_the_person_can_have_a_model_they_got_checked(gate):
    from engines.forge import tools as FT
    _lbo(gate.path, WRONG)
    was = gate.path.read_bytes()
    plain, bad = FT.check_workbook(str(gate.path))
    assert not bad and gate.calls == [] and "logic" in FT.TOOLS["check_workbook"][2]
    out, bad = FT.check_workbook(str(gate.path), logic=True)
    assert not bad and "goes from 0.1368 to 0.164" in out and gate.path.read_bytes() == was
    again = FT.check_workbook(str(gate.path), logic=True)[0]
    assert "goes from 0.1368 to 0.164" in again and len(gate.calls) == 1                         # once per version
    gate.second = ""
    _lbo(gate.path, WRONG, ("Rendement", "B8", "=B6*2"))
    assert "no second model is set up or allowed" in FT.check_workbook(str(gate.path), logic=True)[0]


@pytest.fixture
def unread(monkeypatch):
    from meshpool_harness import checks as CK
    said = []
    monkeypatch.setattr(CK, "not_checked", lambda *a, **k: said.append(a))
    return said


def test_without_the_internet_that_is_said_once(gate, unread, monkeypatch):
    monkeypatch.setenv("MH_NO_INTERNET", "1")
    _lbo(gate.path, WRONG)
    g = gate.new()
    assert g.step() == "" and gate.calls == [] and g.note.count("No second model has read Model.xlsx") == 1
    assert [a for a in unread if a[0] == "model_reader"] == [("model_reader", "what the formulas mean, by a second model", "there is no internet", "Model.xlsx")]
    from engines.forge import tools as FT
    monkeypatch.setattr(FT, "_READINGS", {})
    assert "not read by a second model: there is no internet. Tell the person." in FT.check_workbook(str(gate.path), logic=True)[0]


def test_a_workbook_stays_with_the_service_of_its_chat(gate, unread, monkeypatch):
    from engines.forge import tools as FT
    _lbo(gate.path, WRONG)
    assert gate.new(service="").step() == "" and gate.calls == [] and "sign-in of its own" in unread[0][2]
    monkeypatch.setenv("MH_CHAT_ID", "c1")                                     # an outside agent's office server: nobody says which model asks
    monkeypatch.setattr(FT, "_READINGS", {})
    assert "does not know which service" in FT.check_workbook(str(gate.path), logic=True)[0] and gate.calls == []


@pytest.mark.parametrize("mode", ["scan", "journal"])
def test_an_outside_agents_workbook_with_the_logic_it_had_is_not_read(gate, tmp_path, monkeypatch, mode):
    from meshpool_harness.checkpoints import Checkpoints
    _lbo(gate.path)
    cp = Checkpoints(str(gate.path.parent), tmp_path / "cp", mode=mode)
    cp.begin_turn("a new input")
    monkeypatch.setattr(OF, "changed", lambda *a, **k: ["Model.xlsx"])
    run = lambda: OF.run(gate.path.parent, 0, lambda m: None, tmp_path / "s", render=False, request=ASK, writer="m-main", service="https://llm", own=cp.own_write)
    read = lambda: sum("The model:" in user for _, user in gate.calls)            # the reading of the files together is another one
    with cp.own_write(gate.path):
        _lbo(gate.path, ("Hypotheses", "B4", 0.05))
    run()
    assert read() == 0
    with cp.own_write(gate.path):
        _lbo(gate.path, WRONG)
    run()
    assert read() == 1


def test_both_kinds_of_outside_agent_hand_over_their_checkpoints():
    for f in ("pi_rpc", "acp"):
        t = (Path(OF.__file__).parent / "harnesses" / f"{f}.py").read_text(encoding="utf-8")
        assert 'own=getattr(getattr(self, "checkpoint", None), "own_write", None)' in t[t.index("OF.run("):][:700]


@pytest.mark.parametrize("right", ["900", ""])
def test_a_typed_input_put_right_as_asked_is_not_put_back(gate, right):
    _lbo(gate.path)
    from openpyxl import load_workbook
    ws = load_workbook(gate.path)["Hypotheses"]
    row = next(r for r in range(1, ws.max_row + 1) if "transaction" in str(ws.cell(r, 1).value))
    wrong = [("Hypotheses", f"B{row}", 9000), ("Hypotheses", f"D{row}", "Devis du notaire: 900")]
    _lbo(gate.path, *wrong)
    gate.problems = [{"cell": f"Hypotheses!B{row}", "formula": "9000", "wrong": "The fees are ten times the quote.", "right": right, "written": "", "contradicts": "Devis du notaire: 900"}]
    g = gate.new()
    msg = g.step()
    assert "The fees are ten times the quote" in msg
    _lbo(gate.path, wrong[1])                                                  # 900, as the good model has it
    g.step()
    assert load_workbook(gate.path)["Hypotheses"][f"B{row}"].value == 900 and "ten times" not in g.note


def _kit(name):
    return importlib.import_module(name)


def _model(p: Path, name: str, *cells):
    wb = {**_kit("finance_models").MODELS, **_kit("finance_choices").MODELS}[name]()
    for sheet, ref, value in cells:
        wb[sheet][ref] = value
    wb.save(str(p))


# a check that compares a figure with itself, while the two sides of the balance sheet are apart
BLIND = [("Statements", "E17", "=D17+E30+E7"), *[("Checks", f"{c}2", f"=ABS(Statements!{c}18-Statements!{c}18)<0.1") for c in "BCDE"]]
SAID = {"cell": "Checks!B2", "formula": BLIND[-4][2], "wrong": "The check compares the assets with themselves.", "right": "=ABS(Statements!B18-Statements!B24)<0.1"}
TENTH = {"cell": "Months!B9", "formula": "=SUM(B3:B7)*1.1", "wrong": "A tenth is put on top and the last month is left out.", "right": "=SUM(B3:B8)"}


def test_what_the_checks_and_the_reader_both_find_is_told_once(gate):
    _model(gate.path, "statements", *BLIND)
    gate.problems = [SAID]
    g = gate.new()
    g.checked = False
    first = g.step()
    assert "Checks!B2" in first and gate.calls == []                         # the checks, before the reader
    assert g.step() == "" and len(gate.calls) == 1                           # still wrong: the reader finds it too, and nobody is asked again
    assert "assets with themselves" not in g.note and gate.qa()["model_reader"]["twice"] == 1
    assert [x["rule"].partition(":")[0] for x in gate.qa()["files"][0]["fails"] if "Checks!B2" in x["message"]] == ["logic"]


def test_another_point_of_the_reader_is_still_asked_beside_what_the_checks_found(gate):
    _model(gate.path, "statements", *BLIND, ("Statements", "C15", "=C3*Inputs!$B$8/365"))
    gate.problems = [SAID, {"cell": "Statements!C15", "formula": "=C3*Inputs!$B$8/365", "wrong": "Receivable days run on revenue.", "right": "=C2*Inputs!$B$8/365"}]
    g = gate.new()
    g.checked = False
    g.step()
    msg = g.step()
    assert "Receivable days run on revenue" in msg and "assets with themselves" not in msg


def test_what_a_program_noticed_goes_to_the_reader_and_to_nobody_else(gate):
    _model(gate.path, "budget_rows", ("Months", "B9", "=SUM(B3:B7)"))
    gate.problems = []
    g = gate.new()
    g.checked = False
    assert g.step() == "" and g.note == "" and g.rounds == 0
    ((_, page),) = gate.calls
    assert "- Months!B9: " in page and "846 is left out" in page


@pytest.mark.parametrize("name", ["cash13", "group", "loan_ar", "budget_fr", *_kit("finance_choices").MODELS])
def test_a_good_model_is_silent_through_the_checks_and_the_reader(gate, name):
    _model(gate.path, name)
    gate.problems = []
    g = gate.new()
    g.checked = False
    assert g.step() == "" and g.done and g.rounds == 0 and g.note == "" and len(gate.calls) == 1


def test_two_faults_in_one_cell_go_out_as_one_point_with_both_reasons(gate):
    _model(gate.path, "budget_rows", ("Months", "B9", "=SUM(B3:B7)*1.1"))
    gate.problems = [TENTH]
    g = gate.new()
    msg = g.step()
    point = [ln for ln in msg.split("\n") if ln.startswith("- ")]
    assert "846 is left out" in gate.calls[0][1] and len(point) == 1 and "A tenth is put on top and the last month is left out" in point[0]
    assert g.step() == ""
    (left,) = [x for x in gate.qa()["files"][0]["fails"] if x["rule"].partition(":")[0] in ("logic", "model")]
    assert left["rule"] == "model:read" and g.note.count("A tenth is put on top") == 1
