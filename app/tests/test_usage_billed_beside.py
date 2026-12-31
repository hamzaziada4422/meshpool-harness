"""Settings Usage shows account days beside days on this computer."""
import io
import json
import os
import re
import shutil
import subprocess
import threading
from concurrent.futures import Future, TimeoutError
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from meshpool_harness import providers as PV
from meshpool_harness import usage_view
from meshpool_harness.core import endpoint as EP
from meshpool_harness.ui import account_api as SV

KEY = "zq7-Kd93mmAx81_tt04"
UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
ROWS = [{"day": "2026-12-28", "cost": 1.25}]
NO_FIGURES = {"available": False, "spent": None, "budget": None}


def billed_days():
    read = SV.start_billed_days()
    return read.result(timeout=5) if read is not None else []


def daily(data):
    return io.BytesIO(json.dumps({"object": "list", "data": data}).encode())


def quota(spent):
    return io.BytesIO(json.dumps({"object": "meshpool.quota", "seat_month_to_date_usd": spent}).encode())


@pytest.fixture
def account(tmp_path, monkeypatch):
    monkeypatch.setattr(SV, "_SPEND", {"t": 0.0, "v": None})
    monkeypatch.setattr(SV, "_DAILY", {})                         # a read the test before left running holds no other back
    pair = [f"https://{tmp_path.name}.meshpool.ai/v1", KEY, "settings"]
    monkeypatch.setattr(PV, "endpoint_pair", lambda: tuple(pair))
    return pair


def test_daily_request_returns_the_newest_seven_paid_days(account, monkeypatch):
    def open_daily(req, timeout):
        url = urlsplit(req.full_url)
        query = parse_qs(url.query)
        window = int(query["end_time"][0]) - int(query["start_time"][0])
        assert url.path == "/v1/usage/daily" and 0 < window <= 93 * 86400
        assert int(query["start_time"][0]) % 86400 == 0, "the first day is a whole one"
        assert req.get_method() == "GET" and req.get_header("Authorization") == "Bearer " + KEY
        assert KEY not in req.full_url and timeout > 0
        return daily([{"date": f"2026-12-{d:02}", "cost_usd": str(d / 4), "message": KEY} for d in range(20, 29)]
                     + [{"date": "2026-12-29", "cost_usd": 0}])

    monkeypatch.setattr(EP, "urlopen", open_daily)
    assert billed_days() == [{"day": f"2026-12-{d:02}", "cost": d / 4} for d in range(28, 21, -1)]


def test_daily_cache_uses_the_key_and_address_for_one_minute(account, monkeypatch):
    calls, now = [], [100.0]

    def open_daily(req, timeout):
        calls.append(req.full_url)
        return daily([{"date": "2026-12-28", "cost_usd": len(calls)}])

    monkeypatch.setattr(EP, "urlopen", open_daily)
    monkeypatch.setattr(SV.time, "monotonic", lambda: now[0])
    original = account[:]
    assert billed_days()[0]["cost"] == 1
    now[0] += 59
    assert billed_days()[0]["cost"] == 1
    account[1] = "hm9-Jv10yyCb73_bb22"
    assert billed_days()[0]["cost"] == 2
    account[0] = "http://127.0.0.1:9/v1"
    assert billed_days()[0]["cost"] == 3
    account[:] = original
    assert billed_days()[0]["cost"] == 1
    now[0] += 1
    assert billed_days()[0]["cost"] == 4


def test_daily_request_stays_on_the_service(account, monkeypatch):
    calls = []
    monkeypatch.setattr(EP, "urlopen", lambda req, timeout: calls.append(req))
    account[0] = "https://meshpool.ai.example.com/v1"
    assert billed_days() == []
    account[:] = ["https://meshpool.ai/v1", "", "none"]
    assert billed_days() == []
    assert calls == []


@pytest.mark.parametrize("body", [b"not JSON", b'{"object":"quota","data":[]}', b'{"object":"list","data":{}}'])
def test_daily_request_ignores_other_answers(account, monkeypatch, body):
    calls = []

    def open_daily(req, timeout):
        calls.append(req)
        return io.BytesIO(body)

    monkeypatch.setattr(EP, "urlopen", open_daily)
    assert billed_days() == billed_days() == []
    assert len(calls) == 1


def test_daily_error_hides_the_key_before_the_log_is_shortened(account, monkeypatch, capsys):
    monkeypatch.setenv("MH_DEBUG", "1")

    def refused(req, timeout):
        raise OSError("Gateway refused the read. " + "x" * 245 + " " + KEY)

    monkeypatch.setattr(EP, "urlopen", refused)
    assert billed_days() == []
    log = capsys.readouterr().err
    assert "Gateway refused the read." in log and "***" in log and KEY[:7] not in log


def test_a_row_with_a_wrong_date_leaves_the_other_days(account, monkeypatch):
    monkeypatch.setattr(EP, "urlopen", lambda req, timeout: daily([{"date": d, "cost_usd": 1.25} for d in ("2026-12-28", "2026-12-xx", "20261227", 5)]))
    assert billed_days() == ROWS


def test_key_answer_without_billed_days_is_the_same(account, monkeypatch):
    monkeypatch.setattr(EP, "urlopen", lambda req, timeout: daily([]) if "/usage/daily" in req.full_url else quota(3.5))
    answer = usage_view.summary(parts=("key",))
    assert answer["key"] is SV.key_spend() and answer["key"]["spent"] == 3.5 and "billed" not in answer["key"]


def test_late_daily_read_is_kept_for_the_next_page(account, monkeypatch):
    started, release = threading.Event(), threading.Event()
    calls, waits, key_reads = [], [], []
    days = [{"day": "2026-12-28", "key_cost": 0.30}]
    result = Future.result

    def reply(req, timeout):
        if "/usage/daily" not in req.full_url:
            assert not started.is_set(), "the daily read should start after key spend"
            key_reads.append(req)
            return quota(3.5)
        calls.append(req.full_url)
        started.set()
        assert release.wait(5)
        return daily([{"date": "2026-12-28", "cost_usd": 1.25}])

    def finish(future, timeout=None):
        assert key_reads, "the page should wait for daily usage after key spend"
        waits.append(timeout)
        return result(future, timeout if release.is_set() else 0)

    monkeypatch.setattr(EP, "urlopen", reply)
    monkeypatch.setattr(SV, "usage_by_day", lambda days_back: days)
    monkeypatch.setattr(Future, "result", finish)
    try:
        first = usage_view.summary(parts=("days", "key"))
        spend = SV.key_spend()
        assert first == {"days": days, "key": spend} and "billed" not in spend
        assert usage_view.summary(parts=("key",)) == {"key": spend}
        assert len(waits) == 2 and all(1 < w <= 2 for w in waits) and len(calls) == 1
        account[1] = "hm9-Jv10yyCb73_bb22"
        assert SV.start_billed_days() is None and len(calls) == 1, "one read at a time, also after a switch of account"
        account[1] = KEY
    finally:
        release.set()
    answer = usage_view.summary(parts=("days", "key"))
    assert answer == {"days": [{"day": "2026-12-28", "key_cost": 0.30}], "key": {**spend, "billed": ROWS}}
    assert answer["key"] is not spend and "billed" not in spend and len(calls) == 1


def test_a_slow_key_answer_leaves_no_further_wait_for_the_days(account, monkeypatch):
    now, waits, release = [100.0], [], threading.Event()
    monkeypatch.setattr(usage_view, "monotonic", lambda: now[0], raising=False)

    def reply(req, timeout):
        if "/usage/daily" in req.full_url:
            release.wait(5)
            return daily([])
        now[0] += 4
        return quota(1)

    def finish(future, timeout=None):
        waits.append(timeout)
        raise TimeoutError

    monkeypatch.setattr(EP, "urlopen", reply)
    monkeypatch.setattr(Future, "result", finish)
    try:
        key = usage_view.summary(parts=("key",))["key"]
    finally:
        release.set()
    assert key["spent"] == 1 and "billed" not in key and waits == [0]


def test_days_of_another_account_are_left_out_when_the_key_changes_meanwhile(account, monkeypatch):
    seen = []

    def reply(req, timeout):
        seen.append(req.get_header("Authorization"))
        if "/usage/daily" in req.full_url:
            return daily([{"date": "2026-12-28", "cost_usd": 1.25}])
        account[1] = "hm9-Jv10yyCb73_bb22"
        return quota(1)

    monkeypatch.setattr(EP, "urlopen", reply)
    assert billed_days() == ROWS
    assert usage_view.summary(parts=("key",))["key"] == NO_FIGURES
    assert set(seen) == {"Bearer " + KEY}, "nothing is asked for an account nobody opened the page for"


def test_a_switch_while_the_days_of_this_computer_are_read_asks_nobody(account, monkeypatch):
    seen = []
    monkeypatch.setattr(EP, "urlopen", lambda req, timeout: seen.append(req.full_url) or quota(1))
    monkeypatch.setattr(SV, "usage_by_day", lambda days: account.__setitem__(1, "hm9-Jv10yyCb73_bb22") or [])
    assert usage_view.summary(parts=("days", "key")) == {"days": [], "key": NO_FIGURES} and not seen


def test_nothing_is_paid_for_an_account_that_was_left(account, monkeypatch):
    seen = []

    def reply(req, timeout):
        seen.append(req.get_method())
        account[1] = "hm9-Jv10yyCb73_bb22"
        raise OSError("no answer")

    monkeypatch.setattr(EP, "urlopen", reply)
    monkeypatch.setattr(SV, "start_billed_days", lambda pair: None)
    assert usage_view.summary(parts=("key",))["key"] == NO_FIGURES
    assert set(seen) == {"GET"}


def test_figures_are_left_out_after_a_switch_also_when_no_days_are_read(account, monkeypatch):
    def reply(req, timeout):
        account[1] = "hm9-Jv10yyCb73_bb22"
        return quota(1)

    monkeypatch.setattr(EP, "urlopen", reply)
    monkeypatch.setattr(SV, "start_billed_days", lambda pair: None)
    assert usage_view.summary(parts=("key",))["key"] == NO_FIGURES


def test_days_are_left_out_when_the_key_changes_while_they_are_read(account, monkeypatch):
    monkeypatch.setattr(EP, "urlopen", lambda req, timeout: daily([{"date": "2026-12-28", "cost_usd": 1.25}]) if "/usage/daily" in req.full_url
                        else quota(1 if req.get_header("Authorization") == "Bearer " + KEY else 30))
    assert usage_view.summary(fresh=True, parts=("key",))["key"]["billed"] == ROWS
    result = Future.result

    def finish(future, timeout=None):
        account[1] = "hm9-Jv10yyCb73_bb22"                                # the person switches during the wait
        return result(future, timeout)

    monkeypatch.setattr(Future, "result", finish)
    assert usage_view.summary(fresh=True, parts=("key",))["key"] == NO_FIGURES


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_usage_shows_account_days_below_the_local_days():
    settings = (UI / "settings.js").read_text(encoding="utf-8")
    card = settings.split('} else if (sec === "usage") {', 1)[1].split("const box = b.closest", 1)[0]
    app = (UI / "app.js").read_text(encoding="utf-8")
    money = re.search(r"function fmtCost\(x\) \{.*?\n\}", app, re.S).group(0)
    en = (UI / "strings" / "en.json").read_text(encoding="utf-8")
    script = f"""
      {money}
      const strings = {en}, T = k => strings[k];
      const esc = String, fmt = String, ICON = {{person:""}}, store = () => 0;
      const creditLeft = () => ({{unknown: true}}), base = () => {{}}, b = {{querySelector: () => null}}, $ = () => true;
      const days = [{{day: "2026-12-28", in: 2, out: 3, calls: 1, cost: 0.45, key_cost: 0.30}}];
      async function render(key) {{
        const api = () => Promise.resolve({{key, days}}), sec = "usage";
        {card}
        return card;
        }} catch (e) {{ throw e; }}
      }}
      Promise.all([render({{}}), render({{billed: {json.dumps(ROWS)}}})]).then(x => console.log(JSON.stringify(x)));
    """
    plain, billed = json.loads(subprocess.check_output(["node", "-"], input=script, text=True, env={**os.environ, "TZ": "Pacific/Honolulu"}))
    heading = "Billed on your account, all devices (days in UTC)"
    assert heading not in plain and "5 tokens · 1 call · $0.45 · $0.30 on your account that day" in plain
    assert billed.index("By day, on this computer") < billed.index(heading)
    section = r'<div class="spsub"[^>]*>' + re.escape(heading) + r'</div><ul[^>]*>.*?</ul>'
    assert re.search(section, billed).group().endswith(
        '<span class="cn">2026-12-28</span><span class="cs">$1.25</span></li></ul>')
    assert re.sub(section, "", billed) == plain


def test_figures_shown_together_are_of_one_account(account, monkeypatch):
    asked = []

    def reply(req, timeout):
        asked.append(req.get_header("Authorization"))
        if "/usage/daily" in req.full_url:
            return daily([{"date": "2026-12-28", "cost_usd": 1.25}])
        account[1] = "hm9-Jv10yyCb73_bb22"                                        # a switch, and back before the page is done
        account[1] = KEY
        return quota(1)

    monkeypatch.setattr(EP, "urlopen", reply)
    key = usage_view.summary(fresh=True, parts=("key",))["key"]
    assert key["spent"] == 1 and key["billed"] == ROWS and set(asked) == {"Bearer " + KEY}


def test_a_day_without_a_date_does_not_hide_the_others(account, monkeypatch):
    monkeypatch.setattr(EP, "urlopen", lambda req, timeout: daily([{"cost_usd": 2}, None, {"date": "2026-12-28", "cost_usd": 1.25}]))
    assert billed_days() == ROWS


def test_an_address_with_a_query_keeps_it(account, monkeypatch):
    seen = []
    account[0] += "?region=eu"
    monkeypatch.setattr(EP, "urlopen", lambda req, timeout: seen.append(urlsplit(req.full_url)) or daily([]))
    billed_days()
    SV._read_quota(*account[:2])
    assert [u.path for u in seen] == ["/v1/usage/daily", "/v1/usage/quota"]
    assert all(parse_qs(u.query)["region"] == ["eu"] for u in seen) and "start_time" in parse_qs(seen[0].query)
