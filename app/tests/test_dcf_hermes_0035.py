"""DCF requests go to Hermes (dcf_agent.py): the detector, the hidden checklist, and the office tools Hermes gets."""
import os

from meshpool_harness import dcf_agent as DCFA


def test_asks():
    assert DCFA.asks("Build a DCF of Acme Foods in Excel")
    assert DCFA.asks("make a discounted cash flow model for them")
    assert DCFA.asks("I need a valuation model")
    assert not DCFA.asks("fix slide 3 of the deck")
    assert not DCFA.asks("what does cash flow mean")


def test_wants_excel_work():
    assert DCFA.wants("Build a DCF of Acme", [])
    assert DCFA.wants("make me a budget tracker", ["spreadsheet"])
    assert DCFA.wants("In inventory.xlsx add a Value column", ["edit"])
    assert not DCFA.wants("In proposal.docx fix the title", ["edit"])
    assert not DCFA.wants("make a deck about water", ["presentation"])
    n = DCFA.excel_note("make me a budget")
    assert "recalc_and_read" in n and "excel-model" in n and "\u2014" not in n


def test_agent_switch(monkeypatch):
    monkeypatch.delenv("MH_DCF_AGENT", raising=False)
    assert DCFA.agent() == "hermes"
    for off in ("", "off", "meshpool"):
        monkeypatch.setenv("MH_DCF_AGENT", off)
        assert DCFA.agent() == ""


def test_note_asks_for_line_items_and_no_engine():
    n = DCFA.note("Build a DCF")
    assert "income statement and balance sheet line item" in n
    assert "recalc_and_read" in n and "research_pack" in n and "fetch_financials" in n
    assert "Do not call dcf_from_scanned" in n
    assert "—" not in n


def test_office_server_without_engine(monkeypatch):
    from meshpool_harness.harnesses.acp import office_server
    env = {e["name"]: e["value"] for e in office_server(["."], dcf_engine=False)["env"]}
    assert env[DCFA.ENGINE_ENV] == "off"
    env = {e["name"]: e["value"] for e in office_server(["."])["env"]}
    assert DCFA.ENGINE_ENV not in env or os.environ.get(DCFA.ENGINE_ENV)


def test_tools_drop_engine(monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv(DCFA.ENGINE_ENV, "off")
    names = set(O.tools())
    assert not names & {"dcf_from_scanned", "ask_md", "make_spreadsheet"}
    assert {"research_pack", "fetch_financials", "recalc_and_read", "make_pdf", "edit_office_file",
            "read_document"} <= names
    msg, ok = O.make_spreadsheet("Build a DCF of Acme in Excel")
    assert ok is False and "dcf-model" in msg
    monkeypatch.delenv(DCFA.ENGINE_ENV)
    assert "dcf_from_scanned" in set(O.tools())


def test_skill_is_built_in():
    from pathlib import Path
    p = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "dcf-model" / "SKILL.md"
    t = p.read_text(encoding="utf-8")
    assert "name: dcf-model" in t and "line by line" in t and "—" not in t


def test_year_columns_skip_the_opening_balance():
    from engines.sheets.scanned import year_columns as Y
    # Edita FY2021 report: a restated comparative and its opening balance both say 2020
    assert Y(["Notes", "December 31, 2021", "Restated December 31, 2020", "Restated January 1, 2020"]) == \
        {0: None, 1: 2021, 2: 2020, 3: None}
    assert Y(["1 January 2020", "31 December 2020"]) == {0: None, 1: 2020}
    assert Y(["2025", "2024"]) == {0: 2025, 1: 2024}
    assert Y(["2025", "2025"]) == {0: 2025, 1: None}


def test_fetch_financials_writes_every_report(monkeypatch, tmp_path):
    from openpyxl import load_workbook
    from meshpool_harness.agent import office_mcp_server as O
    from engines.sheets import scanned as SN
    calls = []
    monkeypatch.setattr(O, "_project", lambda: tmp_path)

    class Fin:
        def __init__(self, years):
            self.years = years
    newest, older = Fin([2024, 2025]), [Fin([2022, 2023]), Fin([2020, 2021])]
    newest.older_reports = older
    monkeypatch.setattr(O, "_audited_statements", lambda *a: (newest, ["https://example.com/fy25.pdf"]))

    def build(fin, dest, company=""):
        from openpyxl import Workbook
        wb = Workbook()
        wb.active.title = "Cover"
        wb.create_sheet("Spread")
        wb.create_sheet("Historicals")
        wb.save(dest)
        return {"path": str(dest), "note": ""}
    monkeypatch.setattr(SN, "build_spread", build)
    monkeypatch.setattr(SN, "write_spread", lambda ws, fin, row: calls.append((ws.title, tuple(fin.years))))
    msg, err = O._fetch_financials_now("", company="Acme Foods", ticker="ACME.CA", country="Egypt")
    assert err is False and "every line as printed" in msg
    assert calls == [("Spread FY2023", (2022, 2023)), ("Spread FY2021", (2020, 2021))]
    wb = load_workbook(tmp_path / "Acme Foods financials.xlsx")
    assert wb.sheetnames == ["Cover", "Spread", "Spread FY2023", "Spread FY2021", "Historicals"]
