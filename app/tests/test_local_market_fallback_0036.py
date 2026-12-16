"""An Egypt or Gulf company whose results page cannot be read is sent to its audited report's PDF, not asked which
exchange it is on by the SEC fallback (0.0.36 release gate, Juhayna JUFO.CA)."""
from meshpool_harness.agent import office_mcp_server as O


def test_a_cairo_ticker_that_cannot_be_fetched_points_to_the_report_link(tmp_path, monkeypatch):
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    monkeypatch.setattr(O, "_audited_statements", lambda *a, **k: (None, []))
    import engines.sheets.sec_financials as SF
    called = []
    monkeypatch.setattr(SF, "sec_spread", lambda *a, **k: called.append(1) or (None, "which exchange?"))
    import meshpool_harness.offline as OFF
    monkeypatch.setattr(OFF, "blocked", lambda *a, **k: False)
    msg, failed = O._fetch_financials_now("", company="Juhayna Food Industries", ticker="JUFO.CA")
    assert failed and not called
    assert "path" in msg and "audited" in msg and "exchange" not in msg
