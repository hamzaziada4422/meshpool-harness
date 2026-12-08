"""Licensed market-data connectors: Capital IQ, FactSet, Bloomberg, LSEG, PitchBook, Daloopa, Morningstar.

No licence is held, so every vendor answer here is a recorded or fake one. What is real: the connector catalog, the
Bloomberg request/response handling against blpapi-shaped dicts, the stdio server over a real pipe, the router's order,
fallback and labelling, and the registry switch. What is NOT proven here: vendor tool names and field mnemonics on a
live account (see docs/market-data-connectors.md).
"""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from meshpool_harness import marketdata, mcp_apps as CN  # noqa: E402
from meshpool_harness.marketdata import bloomberg as B, router as R  # noqa: E402
from meshpool_harness.marketdata.base import NotSupported, VendorError  # noqa: E402
from meshpool_harness.marketdata.vendors import PREFERENCE, VENDORS  # noqa: E402


# ---------- catalog ----------

def test_every_mcp_vendor_has_a_connector_card_except_lseg_which_needs_its_own_address():
    ids = {c["id"] for c in CN._all()}
    for v in VENDORS.values():
        if v.id == "lseg":
            continue                         # LSEG gives each firm its server address: added as a custom connector
        assert v.connector in ids, v.id
    assert set(PREFERENCE) == set(VENDORS)


def test_vendor_cards_are_findable_by_the_names_bankers_use():
    rows = {r["id"]: r for r in CN.listing()}
    assert "capital iq" in rows["sp-global"]["keywords"] and "capiq" in rows["sp-global"]["keywords"]
    assert rows["sp-global"]["category"] == "Market data and research"
    assert rows["bloomberg"]["auth"] == "terminal" and not rows["bloomberg"]["connected"]
    for cid in ("sp-global", "factset", "daloopa", "pitchbook"):
        assert rows[cid]["auth"] == "oauth" and rows[cid]["url"].startswith("https://")


def test_vendor_sources_exist_in_the_valuation_registry_and_stay_disabled_there():
    from engines.valuation import registry
    reg = registry.load()
    for v in VENDORS.values():
        s = reg.sources[v.source]
        assert s.access == "paid" and not s.enabled, v.id
    assert reg.validate() == []


def test_registry_licensed_turns_on_only_what_the_user_connected():
    from engines.valuation import registry
    base = registry.load()
    lic = base.licensed(["factset", "not-a-source", "kroll_erp"])
    assert lic.sources["factset"].enabled and not base.sources["factset"].enabled
    assert lic.order("consensus")[0][0] == "factset"
    assert "factset" not in base.order("consensus")[0]
    assert base.licensed([]) is base


# ---------- Bloomberg client against blpapi-shaped dicts ----------

class FakeTransport:
    def __init__(self, replies):
        self.replies, self.sent = replies, []

    def send(self, name, params):
        self.sent.append((name, params))
        return self.replies[name] if isinstance(self.replies, dict) else self.replies(name, params)


def ref(sec, fields, errs=()):
    return {"securityData": [{"security": sec, "fieldData": fields, "fieldExceptions":
            [{"fieldId": f, "errorInfo": {"message": m}} for f, m in errs]}]}


def test_ticker_normalisation():
    assert B.ticker("adsk") == "ADSK US Equity"
    assert B.ticker("7203 JT") == "7203 JT Equity"
    assert B.ticker("AAPL US Equity") == "AAPL US Equity"
    assert B.ticker("spx index") == "SPX Index"
    with pytest.raises(VendorError):
        B.ticker("  ")


def test_fundamentals_from_yearly_history():
    t = FakeTransport({"HistoricalDataRequest": [{"securityData": {"security": "ADSK US Equity", "fieldData": [
        {"date": "2024-01-31", "SALES_REV_TURN": 5500.0, "EBITDA": 1900.0},
        {"date": "2025-01-31", "SALES_REV_TURN": 6130.0, "EBITDA": None}]}}]})
    rows, note = B.Bloomberg(t).fundamentals("ADSK")
    got = {(d.name, d.period): d.value for d in rows}
    assert got[("Revenue", "FY2025")] == 6130.0 and got[("EBITDA", "FY2024")] == 1900.0
    assert ("EBITDA", "FY2025") not in got                                       # a missing value is not invented
    name, params = t.sent[0]
    assert params["periodicitySelection"] == "YEARLY" and params["securities"] == ["ADSK US Equity"]


def test_estimates_ask_each_fiscal_period_with_the_override():
    seen = []

    def reply(name, params):
        seen.append(params["overrides"]["BEST_FPERIOD_OVERRIDE"])
        return [ref("ADSK US Equity", {"BEST_SALES": 100.0 + len(seen), "BEST_EPS": 5.5})]
    rows, _ = B.Bloomberg(FakeTransport(reply)).estimates("ADSK")
    assert seen == ["1FY", "2FY", "3FY"]
    assert {d.period for d in rows} == {"1FY", "2FY", "3FY"}
    assert next(d for d in rows if d.name == "EPS estimate" and d.period == "2FY").unit == "USD"


def test_a_rejected_field_is_reported_not_dropped_silently():
    t = FakeTransport({"ReferenceDataRequest": [ref("X US Equity", {"BEST_SALES": 1.0}, [("BEST_EBITDA", "Invalid field")])]})
    rows, note = B.Bloomberg(t).estimates("X", ("1FY",))
    assert "BEST_EBITDA: Invalid field" in note and rows[0].value == 1.0


def test_comps_use_bloombergs_peer_list_then_one_multiples_request():
    def reply(name, params):
        if "BLOOMBERG_PEERS" in params["fields"]:
            return [ref("ADSK US Equity", {"BLOOMBERG_PEERS": [{"Peer Ticker": "ADBE US Equity"}, {"Peer Ticker": "PTC US Equity"}]})]
        return [{"securityData": [
            {"security": "ADBE US Equity", "fieldData": {"CUR_MKT_CAP": 200000.0, "EV_TO_T12M_EBITDA": 21.5}},
            {"security": "PTC US Equity", "fieldData": {"PE_RATIO": 40.0}}]}]
    rows, _ = B.Bloomberg(FakeTransport(reply)).comps("ADSK")
    names = {d.name: d.value for d in rows}
    assert names["ADBE US Equity: EV / EBITDA (LTM)"] == 21.5 and names["PTC US Equity: P / E (LTM)"] == 40.0


def test_comps_with_no_peers_says_so():
    t = FakeTransport({"ReferenceDataRequest": [ref("ADSK US Equity", {})]})
    rows, note = B.Bloomberg(t).comps("ADSK")
    assert rows == [] and "no peers" in note


def test_unknown_security_error_is_surfaced():
    t = FakeTransport({"ReferenceDataRequest": [{"securityData": [{"security": "ZZZZ US Equity",
                       "securityError": {"message": "Unknown/Invalid Security"}, "fieldData": {}}]}]})
    r = B.Bloomberg(t).reference(["ZZZZ"], ["PX_LAST"])
    assert r["ZZZZ US Equity"]["errors"] == ["Unknown/Invalid Security"]


def test_transactions_are_not_a_bloomberg_desktop_api_feed():
    with pytest.raises(NotSupported):
        B.Bloomberg(FakeTransport({})).answer("transactions", "ADSK")


def test_diagnose_names_the_first_missing_piece(monkeypatch):
    monkeypatch.setattr(B, "blpapi_module", lambda: None)
    assert B.diagnose()["problem"] == "library"
    monkeypatch.setattr(B, "blpapi_module", lambda: object())
    monkeypatch.setattr(B, "terminal_up", lambda timeout=1.5: False)
    d = B.diagnose()
    assert d["problem"] == "terminal" and "localhost:8194" in d["message"]
    monkeypatch.setattr(B, "terminal_up", lambda timeout=1.5: True)
    assert B.diagnose()["ok"]


# ---------- the Bloomberg connector card and its stdio server ----------

def test_terminal_connect_marks_connected_only_when_everything_is_there(monkeypatch):
    monkeypatch.setattr(B, "diagnose", lambda: {"ok": False, "problem": "terminal", "message": "No Terminal"})
    assert not CN.terminal_connect()["ok"]
    assert not next(r for r in CN.listing() if r["id"] == "bloomberg")["connected"]
    assert CN.spec_for("bloomberg") is None
    monkeypatch.setattr(B, "diagnose", lambda: {"ok": True, "problem": "", "message": "ok"})
    assert CN.terminal_connect()["ok"]
    row = next(r for r in CN.listing() if r["id"] == "bloomberg")
    assert row["connected"] and row["enabled"]
    assert CN.spec_for("bloomberg")["args"][-1] == "meshpool_harness.marketdata.bloomberg_mcp"
    assert "bloomberg" in CN.servers()
    CN.disconnect("bloomberg")
    assert not next(r for r in CN.listing() if r["id"] == "bloomberg")["connected"]


def test_terminal_connect_installs_the_library_when_asked(monkeypatch):
    state = {"lib": False}
    monkeypatch.setattr(B, "blpapi_module", lambda: object() if state["lib"] else None)
    monkeypatch.setattr(B, "terminal_up", lambda timeout=1.5: True)
    monkeypatch.setattr(B, "install_blpapi", lambda timeout=300: state.update(lib=True) or "")
    assert CN.terminal_connect()["problem"] == "library"
    assert CN.terminal_connect(install=True)["ok"]


def test_bloomberg_server_lists_tools_over_a_real_pipe_without_a_terminal():
    spec = {"command": "python", "args": ["-m", "meshpool_harness.marketdata.bloomberg_mcp"]}
    r = CN.test_server(spec, timeout=60)
    assert r["ok"], r
    assert {"bloomberg_fundamentals", "bloomberg_estimates", "bloomberg_prices", "bloomberg_comps",
            "bloomberg_reference", "bloomberg_history"} <= set(r["tools"])


def test_bloomberg_tool_output_carries_the_source_on_every_figure(monkeypatch):
    from meshpool_harness.marketdata import bloomberg_mcp as M
    monkeypatch.setattr(B, "diagnose", lambda: {"ok": True, "problem": "", "message": ""})
    monkeypatch.setattr(B, "Transport", lambda *a, **k: FakeTransport(
        {"ReferenceDataRequest": [ref("ADSK US Equity", {"BEST_SALES": 7000.0})]}))
    out = M._kind("estimates")("ADSK")
    figs = [ln for ln in out.splitlines() if ln.startswith("- ")]
    assert figs and all("Bloomberg Terminal" in ln for ln in figs)


def test_bloomberg_tool_refuses_cleanly_without_a_terminal(monkeypatch):
    from meshpool_harness.agent.mcp_stdio import ToolFailed
    from meshpool_harness.marketdata import bloomberg_mcp as M
    monkeypatch.setattr(B, "diagnose", lambda: {"ok": False, "problem": "terminal", "message": "No Bloomberg Terminal"})
    with pytest.raises(ToolFailed, match="No Bloomberg Terminal"):
        M._kind("prices")("ADSK")


# ---------- router ----------

def connect(monkeypatch, *ids):
    rows = [{"id": VENDORS[i].connector, "name": VENDORS[i].name, "connected": True, "enabled": True, "custom": False}
            for i in ids]
    monkeypatch.setattr(R, "_rows", lambda: {r["id"]: r for r in rows})
    R.clear_cache()
    R._ERRORS.clear()


def test_nothing_connected_means_none_and_no_guidance(monkeypatch):
    connect(monkeypatch)
    assert marketdata.fetch("fundamentals", "ADSK") is None
    assert marketdata.guidance() == "" and marketdata.connected() == []


def test_connected_vendors_are_asked_in_preference_order(monkeypatch):
    connect(monkeypatch, "pitchbook", "factset", "capiq", "bloomberg")
    assert [v.id for v in marketdata.connected()] == ["bloomberg", "capiq", "factset", "pitchbook"]
    assert marketdata.source_ids() == ["bloomberg", "capiq", "factset", "pitchbook"]
    assert "Bloomberg Terminal, S&P Capital IQ, FactSet, PitchBook" in marketdata.guidance()


def test_lseg_added_as_a_custom_connector_is_recognised(monkeypatch):
    monkeypatch.setattr(R, "_rows", lambda: {"x-lseg-workspace": {"id": "x-lseg-workspace", "name": "LSEG Workspace",
                                                                     "connected": True, "enabled": True, "custom": True}})
    assert [v.id for v in marketdata.connected()] == ["lseg"]


def test_bloomberg_result_is_labelled_and_cached_in_memory_only(monkeypatch, tmp_path):
    connect(monkeypatch, "bloomberg")
    calls = []

    def fake(kind, ticker):
        calls.append(kind)
        from meshpool_harness.marketdata.base import Datum, Result
        return Result(kind, ticker, "bloomberg", "", rows=[Datum("Price", 100.0, "price")])
    monkeypatch.setattr(R, "_bloomberg", fake)
    a = marketdata.fetch("prices", "ADSK")
    b = marketdata.fetch("prices", "adsk")
    assert a is b and calls == ["prices"]
    assert a.source.startswith("Bloomberg Terminal (Desktop API, this computer), retrieved 20")
    assert a.rows[0].note.endswith(a.source)
    assert a.to_dict()["rows"][0]["source"] == a.source
    from meshpool_harness import config as C
    assert not any("ADSK" in p.read_text(errors="ignore") for p in C.home().rglob("*.json"))     # never written to disk


def test_a_failing_vendor_is_skipped_with_its_reason_and_the_next_answers(monkeypatch):
    connect(monkeypatch, "bloomberg", "capiq")
    monkeypatch.setattr(R, "_bloomberg", lambda k, t: (_ for _ in ()).throw(VendorError("No Bloomberg Terminal")))
    from meshpool_harness.marketdata.base import Result
    monkeypatch.setattr(R, "_mcp", lambda v, k, t: Result(k, t, v.id, "", text="Revenue FY2025 6,130"))
    r = marketdata.fetch("fundamentals", "ADSK")
    assert r.vendor == "capiq" and r.source.startswith("S&P Capital IQ (Meshpool connector)")
    assert "No Bloomberg Terminal" in marketdata.last_errors()["bloomberg"]


def test_kinds_a_vendor_does_not_answer_are_skipped(monkeypatch):
    connect(monkeypatch, "bloomberg")
    assert marketdata.fetch("transactions", "ADSK") is None          # Bloomberg does not list transactions
    with pytest.raises(ValueError):
        marketdata.fetch("nonsense", "ADSK")


def test_every_vendor_failing_returns_none_so_free_sources_run(monkeypatch):
    connect(monkeypatch, "factset")
    monkeypatch.setattr(R, "_mcp", lambda v, k, t: (_ for _ in ()).throw(RuntimeError("401")))
    assert marketdata.fetch("estimates", "ADSK") is None
    assert marketdata.last_errors()["factset"] == "401"


# ---------- MCP vendors: tool choice and arguments from the schema read at run time ----------

SEARCH = {"name": "search", "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}


def test_a_single_search_tool_gets_a_question_naming_the_ticker():
    v = VENDORS["capiq"]
    assert R.pick_tool(v, "fundamentals", [SEARCH]) is SEARCH
    args = R.build_args("estimates", "ADSK", SEARCH)
    assert "ADSK" in args["query"] and "consensus" in args["query"]


def test_a_tool_named_for_the_kind_wins_and_takes_the_ticker():
    tools = [{"name": "get_company"}, {"name": "get_estimates", "inputSchema": {"properties": {"ticker": {"type": "string"}},
                                                                              "required": ["ticker"]}}]
    t = R.pick_tool(VENDORS["factset"], "estimates", tools)
    assert t["name"] == "get_estimates" and R.build_args("estimates", "ADSK", t) == {"ticker": "ADSK"}


def test_a_tool_needing_arguments_we_cannot_fill_is_refused_not_guessed():
    t = {"name": "x", "inputSchema": {"properties": {"cik": {"type": "string"}}, "required": ["cik"]}}
    with pytest.raises(VendorError, match="cik"):
        R.build_args("fundamentals", "ADSK", t)


def test_mcp_path_end_to_end_with_a_fake_server(monkeypatch):
    connect(monkeypatch, "capiq")
    monkeypatch.setattr(CN, "spec_for", lambda cid: {"url": "https://x"})
    import meshpool_harness.agent.mcp as M

    class FakeServer:
        status, error, tools = "connected", "", [SEARCH]
        asked = []

        def __init__(self, *a, **k):
            pass

        def start(self, t=0):
            pass

        def call(self, name, args):
            FakeServer.asked.append((name, args))
            return "ADSK revenue FY2025: $6,130m", False

        def close(self):
            pass
    monkeypatch.setattr(M, "Server", FakeServer)
    r = marketdata.fetch("fundamentals", "ADSK")
    assert "6,130" in r.text and r.source.startswith("S&P Capital IQ")
    assert FakeServer.asked[0][0] == "search"


def test_offline_means_no_vendor_call(monkeypatch):
    connect(monkeypatch, "capiq")
    from meshpool_harness import offline

    def boom():
        raise RuntimeError("offline")
    monkeypatch.setattr(offline, "require", boom)
    assert marketdata.fetch("prices", "ADSK") is None
    assert "internet is off" in marketdata.last_errors()["capiq"]


def test_status_lists_terms_and_what_the_user_must_supply(monkeypatch):
    connect(monkeypatch, "factset")
    rows = {r["id"]: r for r in marketdata.status()}
    assert rows["factset"]["connected"] and not rows["capiq"]["connected"]
    assert all(r["needs"] and r["terms"] for r in rows.values())


def test_research_prompt_carries_the_vendor_rule_only_when_connected(monkeypatch):
    connect(monkeypatch, "capiq")
    g = marketdata.guidance()
    assert "S&P Capital IQ" in g and "Never write 'user provided'" in g
