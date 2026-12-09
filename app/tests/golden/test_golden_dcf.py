"""Golden flow: a DCF through the engine tool. The model researches the statements (given inline here), calls
dcf_from_scanned, is sent back once for a revenue build from drivers, calls again, and the chat ends with a workbook
that opens, recalculates with no errors and passes the MD rubric and the finish gate.

The valuation engine's own live research and review steps are off (they call a model and the internet): the point is the
agent, the tool boundary and the file."""
import json
from pathlib import Path

import pytest

from tests.golden import verify as V
from tests.golden.harness import errors, run_flow, transcript
from tests.golden.replay import Drop, HttpError, Say, Truncated, office

SPEC = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "dcf_spec_example.json").read_text())
BUILD = {"volume_label": "Units shipped (index)", "volume": 100, "volume_growth": 0.03,
         "price_label": "Price per unit (index)", "price_growth": 0.025, "source": "Annual report FY2025 p.40",
         "rationale": "Shipments and pricing as reported"}
ANSWERS = {"beta_unlevered": 0.85, "beta_unlevered_source": "Damodaran Jan 2026, Machinery industry unlevered beta 0.85; "
           "peers Deere, Caterpillar, CNH", "cost_of_debt": 0.055, "cost_of_debt_source": "Example Industrial 5.5% senior notes due 2031, FY2025 annual report note 14",
           "debt_weight": 0.12, "debt_weight_source": "Peer median net debt / (net debt + market cap), Deere Caterpillar CNH, Nov 2026",
           "exit_multiple": 10.6, "exit_multiple_source": "Peer median EV/EBITDA, Deere 12.1x Caterpillar 11.8x CNH 9.4x, "
           "Nov 2026, median 11.8x less a 10% haircut"}
ASK = "Build a DCF valuation of Example Industrial Co in Excel. Research what you need and cite it."
OFFLINE = {"MH_NO_INTERNET": "1", "MH_VALUATION_LIVE": "0", "MH_VALUATION_ANALYST": "0", "MH_VALUATION_AUTOPILOT": "0",
           "MH_VALUATION_REVIEW": "0", "MH_VALUATION_GUIDANCE": "0", "MH_VALUATION_TARGETS": "0"}


@pytest.fixture(autouse=True)
def _offline_engine(monkeypatch):
    for k, v in OFFLINE.items():
        monkeypatch.setenv(k, v)


def _dcf(**kw):
    return office("dcf_from_scanned", {"company": "Example Industrial Co", "country": "United States",
                                       "industry": "Machinery", "filename": "Example_DCF.xlsx", "financials": SPEC, **kw})


def _check(out):
    f = out.proj / "Example_DCF.xlsx"
    assert f.exists(), f"no DCF was written; the chat ended {out.state}:\n{transcript(out)}"
    assert V.xlsx(f, require_sources=False, min_formulas=40) == []
    from engines.forge import integrity
    from engines.valuation import dcf_md
    g = dcf_md.grade(str(f))
    assert g["passed"] and not g["blocking"], dcf_md.report(g)
    assert integrity.final_gate(str(f))["status"] == "pass"


def test_a_dcf_is_built_and_passes_the_md_rubric(proj, model):
    r = model(_dcf(), _dcf(revenue_build=BUILD, answers=ANSWERS), Say("Built Example_DCF.xlsx."))
    out = run_flow(proj, r, ASK, timeout=150)
    assert not errors(out), errors(out)
    assert "revenue" in out.sent_to_model().lower() and "drivers" in out.sent_to_model().lower()   # sent back once
    _check(out)


def test_a_dcf_call_cut_off_at_the_limit_is_not_run_and_the_retry_builds_it(proj, model):
    cut = json.dumps({"company": "Example Industrial Co", "financials": SPEC})[:700]
    r = model(Truncated("mcp__meshpool-office__dcf_from_scanned", cut), _dcf(revenue_build=BUILD, answers=ANSWERS), Say("Built."))
    out = run_flow(proj, r, ASK, timeout=150)
    assert "cut off" in out.sent_to_model().lower()
    _check(out)


def _call_office(project, **args):
    """tools/call dcf_from_scanned through the real MCP server loop, in this process (so a fault can be injected)."""
    from meshpool_harness.agent import office_mcp_server as O
    r = O.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                  "params": {"name": "dcf_from_scanned", "arguments": {"_project": str(project), **args}}})
    return r["result"]["content"][0]["text"], r["result"]["isError"]


def _inject(monkeypatch, fail_times):
    from engines.sheets import scanned
    real, n = scanned.build_dcf, {"n": 0}

    def boom(*a, **k):
        n["n"] += 1
        if n["n"] <= fail_times:
            return [][3]                                   # IndexError: "list index out of range", the Edita message
        return real(*a, **k)
    monkeypatch.setattr(scanned, "build_dcf", boom)


def test_a_crash_inside_the_engine_names_its_place_and_is_logged(proj, incident_log, monkeypatch):
    """Edita: the model was told "list index out of range" and nothing else. The text now says where it was raised, and the
    incident log holds the traceback."""
    _inject(monkeypatch, fail_times=99)
    monkeypatch.setenv("MH_DCF_RETRY_OFFLINE", "0")
    text, failed = _call_office(proj, company="Example Industrial Co", country="United States", industry="Machinery",
                                filename="x.xlsx", financials=SPEC, revenue_build=BUILD, answers=ANSWERS)
    assert failed and "IndexError" in text and "list index out of range" in text and "(at " in text, text
    rows = [x for x in incident_log.rows() if x.get("exc") == "IndexError"]
    assert rows and rows[-1].get("trace") and rows[-1].get("where"), incident_log.rows()


def test_a_crash_in_the_optional_research_step_still_ends_with_a_workbook(proj, incident_log, monkeypatch):
    _inject(monkeypatch, fail_times=1)
    text, failed = _call_office(proj, company="Example Industrial Co", country="United States", industry="Machinery",
                                filename="Example_DCF.xlsx", financials=SPEC, revenue_build=BUILD, answers=ANSWERS)
    assert not failed, text
    assert (proj / "Example_DCF.xlsx").exists() and V.xlsx(proj / "Example_DCF.xlsx", require_sources=False, min_formulas=40) == []
    assert any(x.get("exc") == "IndexError" for x in incident_log.rows())
