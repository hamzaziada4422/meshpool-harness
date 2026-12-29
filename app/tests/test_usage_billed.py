"""Settings, Usage fills each day's billed key_cost from GET /v1/usage/daily when the service has it,
falling back to the header figures where it does not. Cached for 60 seconds (failures too); key never leaks."""
import json
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from meshpool_harness import config as C
from meshpool_harness.core import usage as U
from meshpool_harness.ui import account_api as SV

KEY = "sk-test-daily-key-9876"
UI_DIR = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_ENDPOINT_PRICES", "0")
    C.ensure_home()
    from meshpool_harness.agent import core as AC
    monkeypatch.setattr(AC, "SESSIONS", tmp_path / "home" / "sessions")
    U._CFG.update(key=None, val={}, at=0.0)
    U.flush()
    yield tmp_path
    U.flush()


class Gateway:
    """A loopback stand-in for meshpool: records every path and answers /usage/daily as the test asks."""

    def __init__(self, daily=None, daily_code=200):
        outer = self
        self.daily, self.daily_code = daily, daily_code
        self.seen = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj, headers=None):
                b = json.dumps(obj).encode() if not isinstance(obj, (bytes, bytearray)) else obj
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                outer.seen.append(("GET", self.path, self.headers.get("Authorization") or ""))
                path = self.path.split("?")[0]
                if path.endswith("/usage/daily"):
                    if outer.daily is None:
                        return self._send(outer.daily_code, {"detail": "Not Found"})
                    return self._send(outer.daily_code, outer.daily)
                self._send(404, {"detail": "Not Found"})

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def gw():
    made = []

    def mk(**kw):
        g = Gateway(**kw)
        made.append(g)
        return g
    yield mk
    for g in made:
        g.close()


def _use(g, monkeypatch, key=KEY):
    monkeypatch.setenv("MESHPOOL_BASE_URL", g.url + "/v1")
    monkeypatch.setenv("MESHPOOL_API_KEY", key)
    if hasattr(SV, "_DAILY"):
        SV._DAILY.update(t=0.0, v=None)


def _day_ts(days_ago: int) -> tuple[str, float]:
    lt = time.localtime(time.time() - days_ago * 86400)
    ts = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 12, 0, 0, 0, 0, -1))
    return time.strftime("%Y-%m-%d", time.localtime(ts)), ts


def _write_ledger(home: Path, rows: list[dict]) -> None:
    udir = home / "home" / "usage"
    udir.mkdir(parents=True, exist_ok=True)
    by_month: dict[str, list[dict]] = {}
    for i, r in enumerate(rows):
        ym = time.strftime("%Y-%m", time.localtime(r["ts"]))
        row = {"id": f"r{i}", "v": 1, "model": "claude-sonnet-5-5", "in": 1200, "cached": 900, "cache_write": 0,
               "out": 300, "reported": True, "est": False, "cost": 0.045, "budget_cost": 0.045,
               "price_src": "table", "source": "chat"}
        row.update(r)
        by_month.setdefault(ym, []).append(row)
    for ym, items in by_month.items():
        (udir / f"calls-{ym}.jsonl").write_text("\n".join(json.dumps(x) for x in items) + "\n", encoding="utf-8")


def _daily_body(rows: list[dict]) -> dict:
    return {"object": "list", "period": {"start_time": 0, "end_time": int(time.time())}, "data": rows}


def test_usage_by_day_reads_billed_cost_and_falls_back_per_day(home, gw, monkeypatch):
    day_a, ts_a = _day_ts(0)
    day_b, ts_b = _day_ts(1)
    kid = U.key_id(KEY)
    _write_ledger(home, [
        {"ts": ts_b, "key_id": kid, "key_spend": 1.00},
        {"ts": ts_b + 60, "key_id": kid, "key_spend": 1.08},
        {"ts": ts_a, "key_id": kid, "key_spend": 1.10},
        {"ts": ts_a + 60, "key_id": kid, "key_spend": 1.15},
    ])
    g = gw(daily=_daily_body([
        {"date": day_a, "requests": 4, "input_tokens": 1200, "output_tokens": 300,
         "cost_usd": "0.0123000000", "unpriced_requests": 0},
    ]))
    _use(g, monkeypatch)

    rows = {r["day"]: r for r in SV.usage_by_day()}
    assert rows[day_a]["key_cost"] == pytest.approx(0.0123)
    assert rows[day_b]["key_cost"] == pytest.approx(0.08)
    assert KEY not in json.dumps(rows)
    assert len(g.seen) == 1
    method, path, auth = g.seen[0]
    assert method == "GET" and auth == "Bearer " + KEY
    u = urlsplit(path)
    assert u.path == "/v1/usage/daily"
    qs = parse_qs(u.query)
    start, end = int(qs["start_time"][0]), int(qs["end_time"][0])
    assert 0 < end - start <= 93 * 86400


def test_usage_by_day_zero_billed_cost_is_a_real_figure(home, gw, monkeypatch):
    day_a, ts_a = _day_ts(0)
    kid = U.key_id(KEY)
    _write_ledger(home, [
        {"ts": ts_a, "key_id": kid, "key_spend": 2.00},
        {"ts": ts_a + 60, "key_id": kid, "key_spend": 2.05},
    ])
    g = gw(daily=_daily_body([{"date": day_a, "requests": 2, "cost_usd": "0.0000000000"}]))
    _use(g, monkeypatch)
    rows = {r["day"]: r for r in SV.usage_by_day()}
    assert rows[day_a]["key_cost"] == 0.0


def test_usage_by_day_matches_same_date_only_and_keeps_page_cost_otherwise(home, gw, monkeypatch):
    day_a, ts_a = _day_ts(0)
    day_other, _ = _day_ts(3)
    _write_ledger(home, [{"ts": ts_a, "cost": 0.045}])
    g = gw(daily=_daily_body([{"date": day_other, "requests": 1, "cost_usd": "0.50"}]))
    _use(g, monkeypatch)
    rows = SV.usage_by_day()
    assert [r["day"] for r in rows] == [day_a]
    assert rows[0]["cost"] == pytest.approx(0.045)
    assert rows[0]["key_cost"] is None


def test_usage_by_day_caps_window_at_93_days(home, gw, monkeypatch):
    day_a, ts_a = _day_ts(0)
    _write_ledger(home, [{"ts": ts_a}])
    g = gw(daily=_daily_body([{"date": day_a, "cost_usd": "0.01"}]))
    _use(g, monkeypatch)
    SV.usage_by_day(days=365)
    assert len(g.seen) == 1
    qs = parse_qs(urlsplit(g.seen[0][1]).query)
    start, end = int(qs["start_time"][0]), int(qs["end_time"][0])
    assert 0 < end - start <= 93 * 86400


def test_usage_by_day_caches_success_and_failure_for_a_minute(home, gw, monkeypatch):
    day_a, ts_a = _day_ts(0)
    kid = U.key_id(KEY)
    _write_ledger(home, [
        {"ts": ts_a, "key_id": kid, "key_spend": 1.00},
        {"ts": ts_a + 60, "key_id": kid, "key_spend": 1.04},
    ])
    g_ok = gw(daily=_daily_body([{"date": day_a, "cost_usd": "0.01"}]))
    _use(g_ok, monkeypatch)
    first = SV.usage_by_day()
    second = SV.usage_by_day()
    assert first[0]["key_cost"] == pytest.approx(0.01)
    assert second == first and len(g_ok.seen) == 1

    g_err = gw(daily=None, daily_code=404)
    _use(g_err, monkeypatch)
    a = SV.usage_by_day()
    b = SV.usage_by_day()
    assert a[0]["key_cost"] == pytest.approx(0.04)
    assert b == a and len(g_err.seen) == 1


@pytest.mark.parametrize("code,body", [
    (401, {"detail": "unauthorized"}),
    (403, {"detail": "forbidden"}),
    (404, None),
    (200, {"object": "something.else", "data": [{"date": "2026-12-28", "cost_usd": "0.01"}]}),
    (200, {"object": "list", "data": "not-a-list"}),
    (200, b"{not json"),
])
def test_usage_by_day_falls_back_quietly_on_errors_and_other_shapes(home, gw, monkeypatch, capsys, code, body):
    day_a, ts_a = _day_ts(0)
    kid = U.key_id(KEY)
    _write_ledger(home, [
        {"ts": ts_a, "key_id": kid, "key_spend": 3.00},
        {"ts": ts_a + 60, "key_id": kid, "key_spend": 3.07},
    ])
    monkeypatch.setenv("MH_DEBUG", "1")
    g = gw(daily=body, daily_code=code)
    _use(g, monkeypatch)
    rows = SV.usage_by_day()
    assert len(g.seen) == 1
    assert rows[0]["day"] == day_a
    assert rows[0]["key_cost"] == pytest.approx(0.07)
    assert KEY not in json.dumps(rows)
    assert KEY not in capsys.readouterr().err


def test_usage_by_day_timeout_is_10s_and_cached(home, monkeypatch, capsys):
    day_a, ts_a = _day_ts(0)
    kid = U.key_id(KEY)
    _write_ledger(home, [
        {"ts": ts_a, "key_id": kid, "key_spend": 4.00},
        {"ts": ts_a + 60, "key_id": kid, "key_spend": 4.06},
    ])
    calls = []

    def boom(req, timeout=30, *a, **k):
        calls.append((req.full_url, timeout))
        raise TimeoutError("timed out")

    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
    monkeypatch.setenv("MESHPOOL_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("MH_DEBUG", "1")
    monkeypatch.setattr("meshpool_harness.core.endpoint.urlopen", boom)
    if hasattr(SV, "_DAILY"):
        SV._DAILY.update(t=0.0, v=None)

    first = SV.usage_by_day()
    second = SV.usage_by_day()
    assert first[0]["key_cost"] == pytest.approx(0.06)
    assert second == first
    assert len(calls) == 1 and calls[0][1] == 10 and "/usage/daily?" in calls[0][0]
    assert KEY not in calls[0][0] and KEY not in capsys.readouterr().err


def test_custom_provider_is_not_asked_for_daily_usage(home, monkeypatch):
    day_a, ts_a = _day_ts(0)
    _write_ledger(home, [{"ts": ts_a}])
    seen = []

    def fake(req, *a, **k):
        seen.append(req.full_url)
        raise AssertionError("custom provider must not be called")

    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
    monkeypatch.setenv("MESHPOOL_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setattr("meshpool_harness.core.endpoint.urlopen", fake)
    if hasattr(SV, "_DAILY"):
        SV._DAILY.update(t=0.0, v=None)
    rows = SV.usage_by_day()
    assert not seen and rows[0]["day"] == day_a and KEY not in json.dumps(rows)


def test_day_line_shows_billed_key_cost_without_contradicting_price_table():
    app_js = (UI_DIR / "app.js").read_text(encoding="utf-8")
    set_js = (UI_DIR / "settings.js").read_text(encoding="utf-8")
    fmt_cost = re.search(r"function fmtCost\(x\)\s*\{.*?\n\}", app_js, re.S).group(0)
    day_line = re.search(r"const dayLine = d => .*?\.join\(\" · \"\);", set_js, re.S).group(0)
    script = "\n".join([
        fmt_cost,
        "const fmt = n => Number(n).toLocaleString('en');",
        "const money = fmtCost;",
        day_line,
        "console.log(JSON.stringify({",
        "  billed: dayLine({in: 1200, out: 300, calls: 4, cost: 0.45, unpriced_calls: 0, key_cost: 0.0123, key_cost_utc: true}),",
        "  zero: dayLine({in: 1200, out: 300, calls: 4, cost: 0.45, unpriced_calls: 0, key_cost: 0, key_cost_utc: true}),",
        "  header: dayLine({in: 1200, out: 300, calls: 4, cost: 0.45, unpriced_calls: 0, key_cost: 0}),",
        "  fallback: dayLine({in: 1200, out: 300, calls: 4, cost: 0.45, unpriced_calls: 0, key_cost: null}),",
        "  unpriced: dayLine({in: 1200, out: 300, calls: 4, cost: 0.45, unpriced_calls: 1, key_cost: null}),",
        "}));",
    ])
    out = json.loads(subprocess.check_output(["node", "-e", script], text=True))
    assert "$0.01" in out["billed"] and "billed on your account that day" in out["billed"]
    assert "$0.45" not in out["billed"]
    assert "$0.00" in out["zero"] and "$0.45" not in out["zero"]
    assert "$0.45" in out["header"] and "$0.00 on your account that day" in out["header"] and "billed" not in out["header"]
    assert "$0.45" in out["fallback"] and "on your account" not in out["fallback"]
    assert "$0.45 + 1 unpriced" in out["unpriced"]
