"""Settings, Usage: what each day was billed, also for days far apart and for two pages open at once."""
import json
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from meshpool_harness import config as C
from meshpool_harness.core import usage as U
from meshpool_harness.ui import account_api as SV

KEY_A = "sk-test-try-key-alpha-1111"
KEY_B = "sk-test-try-key-bravo-2222"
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


class WindowGateway:
    """Loopback stand-in for /v1/usage/daily that filters rows by [start_time, end_time] like the real service."""

    def __init__(self, rows_by_key=None, delay=0.0, redirect_to=None, raw_body=None):
        outer = self
        self.rows_by_key = rows_by_key or {}
        self.delay = delay
        self.redirect_to = redirect_to
        self.raw_body = raw_body
        self.seen = []
        self._lock = threading.Lock()

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                auth = self.headers.get("Authorization") or ""
                with outer._lock:
                    outer.seen.append(("GET", self.path, auth))
                if outer.delay:
                    time.sleep(outer.delay)
                if outer.redirect_to:
                    self.send_response(302)
                    self.send_header("Location", outer.redirect_to)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                u = urlsplit(self.path)
                if not u.path.endswith("/usage/daily"):
                    body = b'{"detail":"Not Found"}'
                    self.send_response(404)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if outer.raw_body is not None:
                    body = outer.raw_body
                else:
                    qs = parse_qs(u.query)
                    start = int(qs["start_time"][0])
                    end = int(qs["end_time"][0])
                    key = auth.removeprefix("Bearer ").strip()
                    rows = outer.rows_by_key.get(key, outer.rows_by_key.get("*", []))
                    kept = []
                    for r in rows:
                        if not isinstance(r, dict) or not isinstance(r.get("date"), str):
                            kept.append(r)
                            continue
                        try:
                            dt = datetime.strptime(r["date"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
                        except ValueError:
                            kept.append(r)
                            continue
                        day_start = int(dt.timestamp())
                        day_end = day_start + 86399
                        if day_end >= start and day_start <= end:
                            kept.append(r)
                    body = json.dumps({
                        "object": "list",
                        "period": {"start_time": start, "end_time": end},
                        "data": kept,
                    }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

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
        g = WindowGateway(**kw)
        made.append(g)
        return g
    yield mk
    for g in made:
        g.close()


def _use(g, monkeypatch, key=KEY_A, reset_cache=True):
    monkeypatch.setenv("MESHPOOL_BASE_URL", g.url + "/v1")
    monkeypatch.setenv("MESHPOOL_API_KEY", key)
    if reset_cache and hasattr(SV, "_DAILY"):
        SV._DAILY.update(t=0.0, v=None, k=None)


def _day_ts(days_ago: int) -> tuple[str, float]:
    lt = time.localtime(time.time() - days_ago * 86400)
    ts = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 12, 0, 0, 0, 0, -1))
    return time.strftime("%Y-%m-%d", time.localtime(ts)), ts


def _write_ledger(home: Path, rows: list[dict], crlf: bool = False) -> list[Path]:
    udir = home / "home" / "usage"
    udir.mkdir(parents=True, exist_ok=True)
    by_month: dict[str, list[dict]] = {}
    for i, r in enumerate(rows):
        ym = time.strftime("%Y-%m", time.localtime(r["ts"]))
        row = {
            "id": f"r{i}", "v": 1, "model": "test-model-a", "in": 1200, "cached": 900, "cache_write": 0,
            "out": 300, "reported": True, "est": False, "cost": 0.45, "budget_cost": 0.45,
            "price_src": "table", "source": "chat",
        }
        row.update(r)
        by_month.setdefault(ym, []).append(row)
    sep = "\r\n" if crlf else "\n"
    written = []
    for ym, items in by_month.items():
        p = udir / f"calls-{ym}.jsonl"
        p.write_bytes((sep.join(json.dumps(x) for x in items) + sep).encode("utf-8"))
        written.append(p)
    return written


def test_wider_days_call_after_default_call_is_not_truncated_by_cache(home, gw, monkeypatch):
    """A 30-day call caches a 31-day server window without keying on days, so a 60-day call right after misses day 45."""
    day_now, ts_now = _day_ts(0)
    day_old, ts_old = _day_ts(45)
    _write_ledger(home, [{"ts": ts_old}, {"ts": ts_now}])
    g = gw(rows_by_key={KEY_A: [
        {"date": day_old, "requests": 3, "cost_usd": "0.1500000000"},
        {"date": day_now, "requests": 2, "cost_usd": "0.0100000000"},
    ]})
    _use(g, monkeypatch)

    SV.usage_by_day(days=30)
    wider = {r["day"]: r for r in SV.usage_by_day(days=60)}
    assert wider[day_now]["key_cost"] == pytest.approx(0.01)
    assert wider[day_old]["key_cost"] == pytest.approx(0.15)


def test_default_usage_by_day_fills_billed_cost_for_sparse_active_day_within_93_days(home, gw, monkeypatch):
    """usage_by_day(30) returns the 30 most recent active days (not 30 calendar days); a day 45 days ago is shown on
    Settings, Usage and is inside the 93-day API window, so it must get its billed key_cost."""
    day_now, ts_now = _day_ts(0)
    day_old, ts_old = _day_ts(45)
    _write_ledger(home, [{"ts": ts_old}, {"ts": ts_now}])
    g = gw(rows_by_key={KEY_A: [
        {"date": day_old, "requests": 3, "cost_usd": "0.0400000000"},
        {"date": day_now, "requests": 2, "cost_usd": "0.0200000000"},
    ]})
    _use(g, monkeypatch)

    rows = {r["day"]: r for r in SV.usage_by_day()}
    assert day_old in rows
    assert rows[day_now]["key_cost"] == pytest.approx(0.02)
    assert rows[day_old]["key_cost"] == pytest.approx(0.04)


def test_concurrent_calls_only_hit_daily_endpoint_once(home, gw, monkeypatch):
    """Two simultaneous Usage/Billing page reads while the cache is cold must not send duplicate requests."""
    day_now, ts_now = _day_ts(0)
    _write_ledger(home, [{"ts": ts_now}])
    g = gw(rows_by_key={KEY_A: [{"date": day_now, "cost_usd": "0.03"}]}, delay=0.15)
    _use(g, monkeypatch)

    barrier = threading.Barrier(2)
    out = []

    def worker():
        barrier.wait()
        out.append(SV.usage_by_day())

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    assert len(out) == 2
    assert all(r[0]["key_cost"] == pytest.approx(0.03) for r in out)
    assert len(g.seen) == 1


def test_a_refused_daily_read_never_logs_the_key(home, gw, monkeypatch, capsys):
    from meshpool_harness.core import endpoint as EP
    secret = "mp-plain-words-987654"
    monkeypatch.setenv("MH_DEBUG", "1")
    _use(gw(), monkeypatch, key=secret)

    def refused(*a, **k):
        raise OSError(f"Unauthorized for {secret}")
    monkeypatch.setattr(EP, "urlopen", refused)
    SV.usage_by_day()
    assert secret not in capsys.readouterr().err
