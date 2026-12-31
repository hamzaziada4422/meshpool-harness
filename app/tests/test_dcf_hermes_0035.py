"""Excel, Word and deck work go to Hermes (dcf_agent.py): the detector, the hidden checklists, and the office tools."""
from meshpool_harness import dcf_agent as DCFA


def test_asks():
    assert DCFA.asks("Build a DCF of Acme Foods in Excel")
    assert DCFA.asks("make a discounted cash flow model for them")
    assert DCFA.asks("I need a valuation model")
    assert not DCFA.asks("fix slide 3 of the deck")
    assert not DCFA.asks("what does cash flow mean")


def test_wants_excel_and_word_work(monkeypatch):
    assert DCFA.wants("Build a DCF of Acme", [])
    assert DCFA.wants("make me a budget tracker", ["spreadsheet"])
    assert DCFA.wants("In inventory.xlsx add a Value column", ["edit"])
    assert DCFA.wants("what does this workbook do? /x/a.xlsx", [])
    assert DCFA.kind("In proposal.docx fix the title", ["edit"]) == "word"
    assert DCFA.kind("write a memo on the merger", ["document"]) == "word"
    assert DCFA.kind("build an LBO", []) == "excel"
    assert DCFA.kind("Build a DCF of Acme and a PDF", ["spreadsheet", "pdf"]) == "dcf"
    assert DCFA.kind("make a deck about water", ["presentation"]) == "deck"
    assert DCFA.kind("make a deck from the attached sales.xlsx", ["presentation", "spreadsheet"]) == "deck"
    assert DCFA.kind("turn this report.docx into slides", []) == "deck"
    assert not DCFA.wants("what is the capital of Peru", [])
    n = DCFA.excel_note("make me a budget")
    assert "recalc_and_read" in n and "excel-model" in n and "\u2014" not in n
    named = {"document_grid", "excel_template", "excel_cases", "excel_audit", "fetch_financials"}         # the building tools (31 Dec 2026)
    from meshpool_harness.agent import office_mcp_server as O
    assert all(x in n for x in named) and named <= set(O.tools()) and "`into`" in n
    w = DCFA.hidden_note("write a memo on the merger", ["document"])
    assert "word-document" in w and "check_document" in w and "\u2014" not in w
    d = DCFA.hidden_note("make a deck about water", ["presentation"])
    assert "from deck import Deck" in d and "make_deck" not in d and "\u2014" not in d
    monkeypatch.setattr("meshpool_harness.chat_text.company_look", lambda: True)     # a look set in Settings: the engine draws
    d = DCFA.hidden_note("make a deck about water", ["presentation"])
    assert "deck-library" in d and "make_deck" in d and "check_deck" in d and "find_icon" in d
    assert "python-pptx" in d and "\u2014" not in d


def test_decks_reach_the_slides_engine_on_hermes():
    """Hermes builds decks through the slides engine, so the slide and icon libraries and the deck checks apply."""
    from meshpool_harness.agent import office_mcp_server as O
    assert {"make_deck", "add_slides", "revise_slides", "find_icon", "check_deck"} <= set(O.tools())


def test_agent_switch(monkeypatch):
    monkeypatch.delenv("MH_DCF_AGENT", raising=False)
    assert DCFA.agent() == "hermes"
    for off in ("", "off", "meshpool"):
        monkeypatch.setenv("MH_DCF_AGENT", off)
        assert DCFA.agent() == ""


def test_note_asks_for_line_items_and_no_engine():
    n = DCFA.note("Build a DCF")
    assert "every income statement and balance sheet line as printed" in n
    assert "recalc_and_read" in n and "research_pack" in n and "fetch_financials" in n
    assert "Do not call dcf_from_scanned" in n and "never at the cost of equity alone" in n
    assert "Never a flat debt line" in n and "Valuation date is today" in n
    assert "—" not in n


def test_the_workbook_builders_are_gone():
    """Meshpool's own workbook builders were removed: Excel is Hermes's work, with the readers and checkers."""
    from engines.office_kits import tools as KT
    from meshpool_harness.agent import office_mcp_server as O
    names = set(O.tools())
    gone = {"dcf_from_scanned", "ask_md", "make_spreadsheet", "spread_from_scanned", "excel_build", "excel_verify"}
    assert not names & gone and not set(KT.TOOLS) & gone
    assert {"research_pack", "fetch_financials", "recalc_and_read", "make_pdf", "edit_office_file", "read_document",
            "excel_map", "excel_audit", "check_document", "make_document"} <= names


def test_office_task_has_no_spreadsheet_engine(tmp_path):
    from meshpool_harness.agent.core import Agent
    a = Agent.__new__(Agent)
    a.root = tmp_path
    msg, ok = a._office({"engine": "sheets", "request": "a budget"})
    assert ok is False and "Hermes" in msg


def test_skill_is_built_in():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "defaults" / "skills"
    t = (root / "dcf-model" / "SKILL.md").read_text(encoding="utf-8")
    assert "name: dcf-model" in t and "every printed line" in t and "Never one flat debt line" in t
    for name in ("dcf-model", "excel-model", "word-document"):
        t = (root / name / "SKILL.md").read_text(encoding="utf-8")
        assert f"name: {name}" in t and "\u2014" not in t and "No em dashes" in t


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


def test_a_deck_moves_to_hermes_and_stays_when_hermes_cannot_run(monkeypatch):
    """A deck goes to Hermes like Excel and Word; with no Hermes it stays on the chat's agent, and so does Excel. No
    line about Hermes is shown: test users met it above every letter and memo and had never heard of it."""
    from meshpool_harness import harness_router as HRT
    from meshpool_harness.ui import agent_api as AA
    monkeypatch.setenv("MH_DCF_AGENT", "hermes")

    class S:
        kind = "cowork"
        harness = {"id": "meshpool-work"}

        def __init__(self):
            self.moved, self.said = [], []

        def internet_off(self):
            return False

        def handoff(self, to, why):
            self.moved.append((to, why))

        def emit(self, ev):
            self.said.append(ev.get("text"))

    monkeypatch.setattr(HRT, "_ready", lambda kind: {"hermes": {"id": "hermes", "name": "Hermes"}})
    s = S()
    assert AA.Session._excel_to_agent(s, "make a deck about water", ["presentation"]) is True
    assert s.moved and s.moved[0][0] == "hermes" and "deck" in s.moved[0][1]
    monkeypatch.setattr(HRT, "_ready", lambda kind: {})
    s = S()
    assert AA.Session._excel_to_agent(s, "make a deck about water", ["presentation"]) is False
    assert not s.moved and not s.said
    assert AA.Session._excel_to_agent(s, "build an LBO", ["spreadsheet"]) is False
    assert not s.moved and not s.said


def test_an_office_panel_chat_stays_on_meshpool_to_edit_the_open_file(monkeypatch):
    """The Office panel's chat edits the document open in Excel, Word or PowerPoint with the live document tools, which
    only meshpool's own agent has: "I am in Excel" must not move it to Hermes, on its first message or any later one."""
    from meshpool_harness import harness_router as HRT
    from meshpool_harness.ui import agent_api as AA
    monkeypatch.setenv("MH_DCF_AGENT", "hermes")
    monkeypatch.setattr(HRT, "_ready", lambda kind: {"hermes": {"id": "hermes", "name": "Hermes"}})

    class Agent:
        def __init__(self, host):
            self.host = host

        def _office_live_host(self):
            return self.host

    class S:
        kind = "cowork"
        harness = {"id": "meshpool-work"}

        def __init__(self, host=""):
            self.agent, self.moved = Agent(host), []

        def internet_off(self):
            return False

        def handoff(self, to, why):
            self.moved.append(to)

        def emit(self, ev):
            pass

    first = "[I am in Excel, using the meshpool panel. Answer in this chat.]\n\nbuild a DCF for this workbook"
    s = S()
    assert AA.Session._excel_to_agent(s, first, ["spreadsheet"]) is False and not s.moved
    s = S("Excel")                                    # a later message: the chat is the panel's
    assert AA.Session._excel_to_agent(s, "add a sensitivity table to the workbook", ["spreadsheet"]) is False
    assert not s.moved
    s = S()                                           # an ordinary chat still moves
    assert AA.Session._excel_to_agent(s, "add a sensitivity table to the workbook", ["spreadsheet"]) is True
    assert s.moved == ["hermes"]
