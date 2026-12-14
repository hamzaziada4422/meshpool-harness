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
    assert "recalc_and_read" in n and "research_pack" in n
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
    assert {"research_pack", "recalc_and_read", "make_pdf", "edit_office_file", "read_document"} <= names
    msg, ok = O.make_spreadsheet("Build a DCF of Acme in Excel")
    assert ok is False and "dcf-model" in msg
    monkeypatch.delenv(DCFA.ENGINE_ENV)
    assert "dcf_from_scanned" in set(O.tools())


def test_skill_is_built_in():
    from pathlib import Path
    p = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "dcf-model" / "SKILL.md"
    t = p.read_text(encoding="utf-8")
    assert "name: dcf-model" in t and "line by line" in t and "—" not in t
