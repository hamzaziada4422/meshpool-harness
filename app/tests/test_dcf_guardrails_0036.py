"""DCF guardrails after a 0.0.36 run that took hours: the agent hand-built a DCF workbook, recalculated it 31 times
and claimed things that were not true. Each test is one fix: the hand-built DCF is refused, plug rows are flagged, the
units check compares like with like, repeated checks get the stop note, a recalculation that could not run is not
called the workbook's fault, the market is inferred before the SEC, extensionless report links are read, research
gets the industry, the kit reports its hard checks and never writes a workbook that opens on #NAME?, and the chat's
downloads and build folders are not rule files. Companies and figures are fictional."""
from __future__ import annotations

import json
import sys
from argparse import Namespace
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.workbook.defined_name import DefinedName

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from meshpool_harness import dcf_net as NET  # noqa: E402
from meshpool_harness.agent import check_guard as CG  # noqa: E402

DATA = Path(__file__).parent / "data" / "dcf_kit"
ASK = "Build a DCF of Acme in Excel"


def _filled() -> dict:
    return json.loads((DATA / "filled.json").read_text(encoding="utf-8"))


# ---- 1. a DCF workbook is built with the kit, never by hand ---------------------------------------------------------

HAND = ("python3 - <<'EOF'\nfrom openpyxl import Workbook\nwb = Workbook()\nws = wb.active\nws['A1'] = 'WACC'\n"
        "ws['B1'] = 0.09\nwb.save('Acme DCF.xlsx')\nEOF")


def test_a_hand_built_dcf_workbook_is_refused_and_sent_to_the_kit():
    out = CG.dcf_by_hand("bash", {"command": HAND}, ASK)
    assert out.startswith("Not run:") and "dcf_kit.py build" in out
    edit = ("python3 -c \"from openpyxl import load_workbook; wb = load_workbook('Acme DCF.xlsx'); "
            "wb['DCF']['B5'] = 1; wb.save('Acme DCF.xlsx')\"")
    assert CG.dcf_by_hand("bash", {"command": edit}, ASK)
    script = {"path": ".meshpool/build/make_model.py",
              "content": "import xlsxwriter\nwb = xlsxwriter.Workbook('Acme valuation.xlsx')\n# terminal value\n"}
    assert CG.dcf_by_hand("write_file", script, ASK)


@pytest.mark.parametrize("name,args,asked", [
    ("bash", {"command": "python3 -c \"from openpyxl import load_workbook; "
                         "print(load_workbook('Acme DCF.xlsx', data_only=True)['DCF']['B5'].value)\""}, ASK),
    ("bash", {"command": "python3 dcf_kit.py build .meshpool/build/inputs.json 'Acme DCF.xlsx'"}, ASK),
    ("bash", {"command": "python3 -c \"from openpyxl import Workbook; wb = Workbook(); wb.active['A1'] = 'Budget'; "
                         "wb.save('Acme budget.xlsx')\""}, ASK),
    ("bash", {"command": HAND}, "Make a budget workbook for Acme"),
    ("bash", {"command": HAND}, "Build a DCF of Acme with an openpyxl script"),
])
def test_reading_the_kit_other_workbooks_and_other_asks_pass(name, args, asked):
    assert CG.dcf_by_hand(name, args, asked) == ""


def test_the_outside_agent_route_refuses_a_hand_built_dcf_too():
    from meshpool_harness.harnesses import acp as ACP
    a = ACP.ACPAgent.__new__(ACP.ACPAgent)
    a.mode, a.plan, a.root, a.approve, a._stop, a.manifest = "auto", False, "/tmp", None, False, {}
    a._asked_text, said = ASK, []
    a._emit = said.append
    opts = [{"optionId": "y", "kind": "allow_once"}, {"optionId": "n", "kind": "reject_once"}]
    out = a._permission_for(opts, {"kind": "execute", "rawInput": {"command": HAND}, "title": "python3"})
    assert out == {"outcome": "selected", "optionId": "n"} and "dcf_kit.py build" in said[0]["text"]
    out = a._permission_for(opts, {"kind": "execute", "rawInput": {"command": "ls"}, "title": "ls"})
    assert out["optionId"] == "y"


# ---- 2. plug rows -----------------------------------------------------------------------------------------------------

def _modelaudit():
    sys.path.insert(0, str(ROOT / "engines" / "office_kits" / "excel" / "tools"))
    import modelaudit as M
    return M


def test_plug_rows_with_a_typed_number_or_a_balancing_difference_are_flagged(tmp_path):
    M = _modelaudit()
    wb = Workbook()
    ws = wb.active
    ws.title = "Model"
    rows = [("Revenue", 100), ("Other adjustment (plug)", 12.5), ("Balancing figure", "=B5-B6"),
            ("Rounding difference", 0), ("Total assets", 500), ("Total liabilities and equity", 488)]
    for i, (lab, v) in enumerate(rows, 1):
        ws.cell(i, 1, lab)
        ws.cell(i, 2, v)
    sp = wb.create_sheet("Spread")
    sp["A1"], sp["B1"] = "Other adjustments", 5                  # a line the filed cash flow prints
    inp = wb.create_sheet("Inputs")
    inp["A1"], inp["B1"] = "Unclassified", 7
    inp["B1"].comment = Comment("Annual report 2025, page 41", "meshpool")
    p = tmp_path / "Acme model.xlsx"
    wb.save(p)
    got = M.audit(str(p), Namespace(no_recalc=True, sheets=None, recalc=None))["PLUG"]
    assert any("Model!B2" in g for g in got) and any("Model!B3" in g and "forces a check" in g for g in got)
    assert not any("B4" in g or "Spread" in g or "Inputs" in g or "B1" in g for g in got), got


# ---- 3. M23 units: like with like ---------------------------------------------------------------------------------------

def _units_book(tmp_path, dcf_unit="USD millions", hist_unit="USD thousands", ev=1200.0, rev=400_000.0):
    wb = Workbook()
    d = wb.active
    d.title = "DCF"
    d["A1"], d["A2"] = "Acme DCF", dcf_unit
    d["A5"], d["B5"] = "Enterprise value", ev
    d["A6"], d["B6"] = "Equity value", ev - 200
    d["A7"], d["C7"] = "Value per share (USD)", 24.0
    i = wb.create_sheet("Inputs")
    i["A3"], i["B3"] = "Share price", 20.0
    h = wb.create_sheet("Historicals")
    h["A1"], h["A2"] = "Historicals", hist_unit
    h["A5"], h["F5"] = "Revenue", rev
    for n, ref in (("dcf_per_share", "DCF!$C$7"), ("mc_price", "Inputs!$B$3"), ("revenue_base", "Historicals!$F$5")):
        wb.defined_names[n] = DefinedName(n, attr_text=ref)
    p = tmp_path / "Acme DCF.xlsx"
    wb.save(p)
    return p


def _units(p):
    from engines.valuation import dcf_md
    return dcf_md._units(dcf_md._Book(str(p), values=load_workbook(p, data_only=True)))


def test_a_correct_dcf_in_millions_over_statements_in_thousands_is_not_a_scale_error(tmp_path):
    it = _units(_units_book(tmp_path))
    assert it["status"] == "pass", it
    it = _units(_units_book(tmp_path, hist_unit="USD millions", rev=400.0))      # all in millions
    assert it["status"] == "pass", it


def test_a_real_scale_error_still_fails_m23(tmp_path):
    it = _units(_units_book(tmp_path, hist_unit="USD millions", ev=1.2, rev=400.0))   # EV a thousand times too small
    assert it["status"] == "fail" and "scale factor" in it["detail"]


# ---- 4. repeated checks of one file -----------------------------------------------------------------------------------

def test_the_third_recalc_and_audit_of_one_file_says_stop_checking(tmp_path, monkeypatch):
    from engines.forge import tools as FT
    from engines.office_kits import tools as KT
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(FT, "_CHECKS", {})
    p = tmp_path / "Acme DCF.xlsx"
    Workbook().save(p)
    monkeypatch.setattr(O, "_recalc_and_read", lambda *a, **k: ("Recalculated", False))
    monkeypatch.setattr(O, "_resolve", lambda x: Path(x))
    outs = [O.recalc_and_read(str(p))[0] for _ in range(3)]
    assert "often enough" not in outs[1] and "often enough. Stop now and deliver it" in outs[2]
    p.write_bytes(p.read_bytes() + b" ")                        # changed since: reading it again is the work
    assert "often enough" not in O.recalc_and_read(str(p))[0]
    monkeypatch.setattr(KT, "_run", lambda *a, **k: ("ERRORS       0\nAUDIT CLEAN", 0))
    outs = [KT.excel_audit(str(p)) for _ in range(3)]
    assert all(not bad for _t, bad in outs)                     # never refused
    assert "often enough" not in outs[1][0] and "often enough" in outs[2][0]
    assert FT._count_check(p) == 1                              # check_workbook keeps its own count


# ---- 5. a recalculation that could not run ----------------------------------------------------------------------------

def test_an_audit_whose_recalculation_did_not_run_does_not_blame_the_workbook(tmp_path, monkeypatch):
    from engines.forge import tools as FT
    from engines.office_kits import tools as KT
    monkeypatch.setattr(FT, "_CHECKS", {})
    p = tmp_path / "Acme DCF.xlsx"
    Workbook().save(p)
    raw = ("ERRORS       1\n   recalculation did not run: soffice not found\nCHECKS       0\nHARDCODE     1\n"
           "   DCF!C9: number(s) 1.05 typed inside =B9*1.05\nAUDIT FOUND 2 issue(s) to fix")
    monkeypatch.setattr(KT, "_run", lambda *a, **k: (raw, 1))
    text, bad = KT.excel_audit(str(p))
    assert not bad and "could not run on this machine" in text and "not a problem with the workbook" in text
    assert "ran fine" not in text and "soffice not found" not in text and "DCF!C9" in text


# ---- 6. the market before the SEC ---------------------------------------------------------------------------------------

@pytest.fixture
def fetch(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    import engines.sheets.sec_financials as SF
    import meshpool_harness.offline as OFF
    seen = {"local": [], "sec": []}
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    monkeypatch.setattr(OFF, "blocked", lambda *a, **k: False)
    monkeypatch.setattr(O, "_audited_statements", lambda c, t, k: seen["local"].append(k) or (None, []))
    monkeypatch.setattr(SF, "sec_spread", lambda *a, **k: seen["sec"].append(a) or (None, "not found."))

    def run(company, asked="", ticker=""):
        O._CALL.asked = asked
        try:
            return O._fetch_financials_now("", company=company, ticker=ticker)
        finally:
            O._CALL.asked = None
    return run, seen


def test_a_blank_country_is_inferred_from_the_request_and_not_sent_to_the_sec(fetch):
    run, seen = fetch
    run("Harbor Biscuit Co", "Build a DCF of Harbor Biscuit Co, listed on the EGX in Cairo")
    assert seen["local"] == ["EG"] and not seen["sec"]
    run("Bayview Mills PJSC")                                  # a UAE legal form in the name
    run("Acme", ticker="TADAWUL:1234")
    assert seen["local"][1:] == ["AE", "SA"] and not seen["sec"]


def test_the_sec_only_for_the_us_or_a_us_looking_name(fetch):
    run, seen = fetch
    run("Acme Inc", "DCF of Acme Inc (NASDAQ: ACME)")
    run("Acme Corp")
    assert len(seen["sec"]) == 2 and not seen["local"]
    msg, failed = run("Bayview Mills Ltd", "Build a DCF of Bayview Mills")
    assert failed and "market" in msg and "ticker" in msg and len(seen["sec"]) == 2


# ---- 7. report links with no .pdf ---------------------------------------------------------------------------------------

def test_an_ir_link_without_an_extension_is_downloaded_and_kept_only_when_it_is_a_pdf(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O

    def fake(url, name):                         # as filings.download: %PDF- or refused
        if "documents" not in url:
            raise RuntimeError(f"{url} is not a PDF")
        p = tmp_path / name
        p.write_bytes(b"%PDF-1.7")
        return p
    monkeypatch.setattr(O, "_download", fake)
    path, why = O._fetched("https://ir.example.com/documents/48213")
    assert why is None and Path(path).name == "48213.pdf"
    path, why = O._fetched("https://ir.example.com/en/investors")
    assert path is None and "not a report" in why


# ---- 8. research gets the industry ------------------------------------------------------------------------------------

def test_research_pack_takes_the_industry_from_the_request(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    from engines.valuation import research_pack as RPK
    got = {}
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    monkeypatch.setattr(RPK, "run", lambda company, **k: got.update(k) or
                        {"gate": "g", "brief": "b", "dcf_args": {}, "paths": {}})
    O._CALL.asked = "Build a DCF of Harbor Biscuit Co, an Egyptian biscuit maker"
    try:
        text, bad = O.research_pack("Harbor Biscuit Co")
        assert not bad and got["industry"] == "Egyptian biscuit" and "Industry researched: Egyptian biscuit" in text
        O.research_pack("Harbor Biscuit Co", industry="Packaged food")
        assert got["industry"] == "Packaged food"
        O._CALL.asked = "Build a DCF of Harbor Biscuit Co"
        text, _ = O.research_pack("Harbor Biscuit Co")
        assert got["industry"] == "" and "No industry was given" in text
    finally:
        O._CALL.asked = None


# ---- 9. the kit's hard checks -----------------------------------------------------------------------------------------

def test_a_negative_terminal_value_is_an_error_in_the_workbook_and_the_build_output(tmp_path, capsys):
    K = NET.kit()
    cfg = _filled()
    cfg["terminal"]["growth"]["value"] = 0.09              # above the WACC: never capped, reported
    inp = tmp_path / "inputs.json"
    inp.write_text(json.dumps(cfg))
    out = tmp_path / "Acme DCF.xlsx"
    assert K.main(["build", str(inp), str(out)]) == 0      # written: the error is in the file and the output
    said = capsys.readouterr().out
    assert "ERRORS" in said and "Terminal value" in said and out.is_file()
    assert said.strip().splitlines()[-1].startswith("Built ") and "error(s)" in said.strip().splitlines()[-1]
    wb = load_workbook(out)
    names = {k.lower(): v.attr_text for k, v in wb.defined_names.items()}
    sh, _, cell = names["dcf_g"].rpartition("!")
    assert wb[sh.strip("'")][cell.replace("$", "")].value == 0.09
    checks = [str(c.value) for row in wb["Checks"].iter_rows() for c in row if c.value is not None]
    assert "Terminal value (Gordon growth) is not negative" in checks
    cover = [str(c.value) for row in wb["Cover"].iter_rows() for c in row if c.value is not None]
    assert any(t.startswith("Error: Terminal value") for t in cover)
    assert "Sensitivity" in wb.sheetnames


def test_a_wacc_and_a_value_far_from_the_price_are_warnings_not_errors(tmp_path, capsys):
    K = NET.kit()
    cfg = _filled()
    cfg["market"]["price"]["value"] = 5.0                  # the model says about 87 a share
    inp = tmp_path / "inputs.json"
    inp.write_text(json.dumps(cfg))
    out = tmp_path / "Acme DCF.xlsx"
    assert K.main(["build", str(inp), str(out)]) == 0
    said = capsys.readouterr().out
    assert "WARNINGS" in said and "WACC 7.7%" in said and "x the market price" in said and "ERRORS" not in said
    res = K.build(cfg, str(tmp_path / "again.xlsx"))
    assert res["open_points"] == [] and not res["errors"] and len(res["warnings"]) == 2
    wb = load_workbook(tmp_path / "again.xlsx")
    checks = [str(c.value) for row in wb["Checks"].iter_rows() for c in row if c.value is not None]
    assert "WACC is within the usual range" in checks
    cover = [str(c.value) for row in wb["Cover"].iter_rows() for c in row if c.value is not None]
    assert "Judgements to explain (not errors)" in cover


def test_the_estimate_matches_the_workbook_formulas():
    e = NET.kit().estimate(_filled())
    assert e["wacc"] == pytest.approx(0.07675, abs=1e-5) and e["per_share"] == pytest.approx(87.015, abs=0.01)


# ---- 10. no workbook that opens on #NAME? -------------------------------------------------------------------------------

def test_a_cover_that_reads_a_missing_sheet_is_not_written(tmp_path, monkeypatch, capsys):
    K = NET.kit()

    def no_checks_tab(self):                     # the master check's name, but no Checks tab behind it
        self.wb.defined_names["master_check"] = DefinedName("master_check", attr_text="'Checks'!$B$14")
        self.names["master_check"] = "'Checks'!$B$14"
    monkeypatch.setattr(K.Model, "checks", no_checks_tab)
    out = tmp_path / "Acme DCF.xlsx"
    with pytest.raises(ValueError, match="#NAME"):
        K.build(_filled(), str(out))
    assert not out.exists()
    inp = tmp_path / "inputs.json"
    inp.write_text(json.dumps(_filled()))
    assert K.main(["build", str(inp), str(out)]) == 1 and "Checks" in capsys.readouterr().out
    assert not out.exists()


def test_missing_refs_names_sheets_and_names():
    K = NET.kit()
    wb = Workbook()
    c = wb.active
    c.title = "Cover"
    c["B1"], c["B2"], c["B3"] = "=Gone!B4", "=unknown_name", "=SUM(B1:B2)+$C$4+C$5"
    got = K.missing_refs(wb)
    assert len(got) == 2 and "Gone" in got[0] and "unknown_name" in got[1]


# ---- 11. the chat's downloads and build folders are not rule files --------------------------------------------------------

def test_downloads_and_build_folders_are_not_power_files():
    from meshpool_harness.agent.core import Agent

    class _A:
        pass
    pf = Agent._power_file
    for cmd in ("cat .meshpool/downloads/Acme_report.pdf", "python3 dcf_kit.py build .meshpool/build/inputs.json x.xlsx",
                "ls '/x/chats/abc/.meshpool/build/Acme DCF inputs.json'"):
        assert pf(_A(), "bash", {"command": cmd}) == "", cmd
    for cmd in ("cp x .meshpool/permissions.json", "cp x .meshpool/build/../hooks.json",
                "cp x .meshpool/build/permissions.json", "cat .meshpool/downloads/a.pdf > .meshpool/mcp.json"):
        assert pf(_A(), "bash", {"command": cmd}), cmd
