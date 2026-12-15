"""The DCF kit and the safety net: a DCF request always ends with a workbook (0.0.35: a 2h45 run ended with "So no
file exists yet"). The company, figures and sources are fictional."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.workbook.defined_name import DefinedName

from meshpool_harness import dcf_agent as DCFA
from meshpool_harness import dcf_net as NET

DATA = Path(__file__).parent / "data" / "dcf_kit"
YEARS = [2021, 2022, 2023, 2024, 2025]
HIST = {"revenue": [800, 900, 1010, 1120, 1250], "cogs": [-500, -560, -625, -690, -765],
        "gross_profit": [300, 340, 385, 430, 485], "sga": [-150, -165, -185, -200, -220],
        "ebitda": [190, 220, 250, 285, 325], "da": [-40, -45, -50, -55, -60],
        "operating_income": [150, 175, 200, 230, 265], "pretax_income": [140, 165, 190, 220, 255],
        "income_tax": [-31, -36, -42, -48, -56], "net_income": [109, 129, 148, 172, 199],
        "capex": [-55, -60, -66, -72, -80], "receivables": [90, 100, 112, 125, 140],
        "inventory": [110, 120, 135, 150, 165], "payables": [120, 130, 145, 160, 178],
        "cash": [100, 120, 150, 170, 210], "total_debt": [300, 290, 280, 270, 260], "lease_liab": [20, 22, 24, 25, 26],
        "nci": [5, 6, 7, 8, 9], "ppe": [600, 615, 631, 648, 668]}
NAMES = ("valuation_date", "dcf_currency", "dcf_wacc", "dcf_g", "dcf_rf", "exit_multiple", "dcf_per_share",
         "dcf_per_share_exit", "dcf_tv_share", "mc_price", "revenue_base", "master_check", "open_point_count")


def statements(path: Path, hist: dict | None = None) -> Path:
    """A statements workbook as fetch_financials saves it: h_<line>_<year> names over a Historicals tab."""
    wb = Workbook()
    c = wb.active
    c.title = "Cover"
    for r, (k, v) in enumerate((("Company", "Harbor Biscuit Co"), ("Currency", "USD"), ("Units", "millions")), 1):
        c.cell(r, 1, k)
        c.cell(r, 2, v)
    h = wb.create_sheet("Historicals")
    for i, (k, vals) in enumerate((hist or HIST).items()):
        h.cell(5 + i, 1, k)
        for j, v in enumerate(vals):
            h.cell(5 + i, 2 + j, v)
            nm = f"h_{k}_{YEARS[j]}"
            wb.defined_names[nm] = DefinedName(nm, attr_text=f"Historicals!${chr(66 + j)}${5 + i}")
    sp = wb.create_sheet("Spread")
    sp["A1"], sp["A3"], sp["B3"], sp["C3"], sp["D3"] = "Statements as printed", "Line", "FY2024A", "FY2025A", "Page"
    for i, (lab, a, b) in enumerate((("Sales of biscuits", 700, 780), ("Sales of crackers", 420, 470))):
        sp.cell(4 + i, 1, lab)
        sp.cell(4 + i, 2, a)
        sp.cell(4 + i, 3, b)
        sp.cell(4 + i, 4, "p.41")
    sp["A6"], sp["B6"], sp["C6"] = "Revenue", "=SUM(B4:B5)", "=SUM(C4:C5)"
    sp["A7"], sp["B7"] = "Revenue on Historicals", "=Historicals!E5"
    wb.save(path)
    return path


def _filled() -> dict:
    return json.loads((DATA / "filled.json").read_text(encoding="utf-8"))


def test_init_reads_the_history_and_marks_market_inputs_to_research(tmp_path):
    K = NET.kit()
    fin = K.read_financials(str(statements(tmp_path / "Harbor Biscuit Co financials.xlsx")))
    assert fin["years"] == YEARS and fin["currency"] == "USD" and fin["company"] == "Harbor Biscuit Co"
    assert fin["history"]["revenue"][-1] == 1250 and not fin["warnings"]
    cfg = K.defaults_from(fin, "2026-12-15")
    assert cfg["unit_multiplier"] == 1_000_000
    assert K.TODO in json.dumps(cfg["wacc"]) and K.TODO in json.dumps(cfg["market"])


def test_a_researched_model_has_every_tab_name_and_no_typed_number_in_a_formula(tmp_path):
    K = NET.kit()
    out = tmp_path / "Harbor Biscuit Co DCF.xlsx"
    res = K.build(_filled(), str(out))
    assert res["open_points"] == []
    wb = load_workbook(out)
    assert wb.sheetnames == ["Cover", "Summary", "Inputs", "Historicals", "Revenue build", "Operating model", "WACC",
                             "DCF", "Sensitivity", "Reverse DCF", "Comps", "Precedents", "Checks", "Sources"]
    assert set(NAMES) <= {n.lower() for n in wb.defined_names.keys()}
    from engines.forge import validate_xlsx as V
    res = V.validate(str(out))
    bad = [f["message"] for f in res["failures"] if f.get("status") == "fail" and f.get("rule") in ("X1", "X2")]
    assert not bad, bad[:5]
    for title in ("Inputs", "Historicals", "Revenue build", "Operating model", "DCF", "Sensitivity"):
        assert wb[title].freeze_panes


def test_an_unresearched_model_is_still_a_file_with_its_open_points_on_the_cover(tmp_path):
    K = NET.kit()
    cfg = K.defaults_from(K.read_financials(str(statements(tmp_path / "f.xlsx"))), "2026-12-15")
    out = tmp_path / "raw.xlsx"
    res = K.build(cfg, str(out))
    assert out.is_file() and len(res["open_points"]) > 5
    cov = load_workbook(out)["Cover"]
    text = [str(c.value) for row in cov.iter_rows() for c in row if c.value is not None]
    assert any("Risk-free rate" in t for t in text)
    import re                                    # the count is a formula over the listed points (not a typed number)
    f = next(c.value for row in cov.iter_rows() for c in row if str(c.value).startswith("=COUNTIF("))
    a, b = map(int, re.findall(r"A(\d+)", f)[:2])
    assert b - a + 1 == len(res["open_points"])


def test_no_statements_still_builds_and_says_the_history_is_missing(tmp_path):
    K = NET.kit()
    out = tmp_path / "blank.xlsx"
    res = K.build(K.defaults_from(K.blank_financials("Harbor Biscuit Co")), str(out))
    assert out.is_file() and any("history" in p for p in res["open_points"])


def test_a_year_read_in_raw_units_is_scaled_and_said(tmp_path):
    hist = dict(HIST, operating_income=[150, 175, 200, 230_000, 265_000])
    fin = NET.kit().read_financials(str(statements(tmp_path / "f.xlsx", hist)))
    assert fin["history"]["operating_income"] == [150, 175, 200, 230, 265]
    assert len(fin["warnings"]) == 2 and "FY2024" in fin["warnings"][0]


@pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="needs LibreOffice")
def test_a_researched_model_passes_the_md_rubric(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    from engines.valuation import dcf_md
    out = tmp_path / "Harbor Biscuit Co DCF.xlsx"
    NET.kit().build(_filled(), str(out))
    g = dcf_md.grade(str(out))
    assert g["applicable"] and g["blocking"] == 0, [it for it in g["items"] if it["status"] == "fail"]


def test_the_net_builds_only_for_a_dcf_turn_that_left_no_model(tmp_path, monkeypatch):
    statements(tmp_path / "Harbor Biscuit Co financials.xlsx")
    assert NET.needed(tmp_path, False, 9999) is False                 # not a DCF request
    assert NET.needed(tmp_path, True, 5) == tmp_path / "Harbor Biscuit Co financials.xlsx"
    empty = tmp_path / "empty"
    empty.mkdir()
    assert NET.needed(empty, True, 30) is False                      # a quick turn that only asked a question
    assert NET.needed(empty, True, NET.LONG_TURN + 1) is True         # a long turn that wrote nothing
    res = NET.build(tmp_path, tmp_path / "Harbor Biscuit Co financials.xlsx", "make a DCF of Harbor Biscuit Co")
    assert Path(res["path"]).name == "Harbor Biscuit Co DCF.xlsx" and Path(res["inputs"]).is_file()
    wb = load_workbook(res["path"])
    assert wb.sheetnames.index("Spread") == wb.sheetnames.index("Historicals") + 1   # every printed line comes along
    assert wb["Spread"]["A4"].value == "Sales of biscuits" and wb["Spread"]["B6"].value == "=SUM(B4:B5)"
    assert not str(wb["Spread"]["B7"].value).startswith("=")                        # a link out keeps its value
    assert NET.needed(tmp_path, True, 9999) is False                  # a model is in the folder now
    msg = NET.message(res)
    assert "Harbor Biscuit Co DCF.xlsx" in msg and "open points" in msg
    monkeypatch.setenv("MH_DCF_NET", "0")
    assert NET.needed(empty, True, 99999) is False


def test_the_session_builds_the_model_when_the_turn_ends_without_one(tmp_path):
    from meshpool_harness.ui import agent_api as AA
    statements(tmp_path / "Harbor Biscuit Co financials.xlsx")

    class Stub:
        _dcf_net = AA.Session._dcf_net

        def __init__(self):
            import threading
            self.lock = threading.Lock()
            self.events = [{"type": "user", "text": "Make a DCF of Harbor Biscuit Co"}]
            self.agent, self._stop_req, self.cp, self.workdir = object(), False, None, str(tmp_path)
            self.t_turn = time.time()
            self.out = []
            self.goal, self.gs = None, None

        def emit(self, ev):
            self.out.append(ev)

    s = Stub()
    nxt = s._dcf_net(0)                                               # built, then one turn to fill the open points
    built = sorted(tmp_path.glob("*DCF.xlsx"))
    assert len(built) == 1 and any("meshpool built" in str(e.get("text")) for e in s.out)
    msg, images = nxt
    assert msg.startswith(NET.FILL_TAG) and images is None
    assert str(NET.KIT) in msg and " build " in msg and str(built[0]) in msg and "inputs.json" in msg
    assert "Never write the workbook by hand" in msg
    assert not s._dcf_net(0)                                          # once a model exists, never again
    built[0].unlink()                                                 # the fill turn itself never asks for another
    s.events = [{"type": "user", "text": msg}]
    assert s._dcf_net(0) is None and len(list(tmp_path.glob("*DCF*.xlsx"))) == 1


def test_the_dcf_note_builds_with_the_kit():
    n = DCFA.note("make a DCF of Harbor Biscuit Co")
    assert str(NET.KIT) in n and " init " in n and " build " in n
    assert "Never end the turn without the workbook" in n
    assert NET.KIT.is_file()


def test_the_unit_and_currency_come_from_the_statements_title(tmp_path):
    p = statements(tmp_path / "Harbor Biscuit Co financials.xlsx")
    wb = load_workbook(p)
    del wb["Cover"]
    wb["Historicals"]["A1"] = "Historical financial statements read from FY2025.pdf (amounts in EGP thousands)"
    wb.save(p)
    fin = NET.kit().read_financials(str(p))
    assert (fin["currency"], fin["unit"], fin["company"]) == ("EGP", "thousands", "Harbor Biscuit Co")
    assert NET.kit().defaults_from(fin)["unit_multiplier"] == 1000
