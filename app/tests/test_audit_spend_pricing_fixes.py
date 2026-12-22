"""Tests for the audit findings M05 to M18 that the audit branches supplied no test for, or only part of one: the spend
cap, pricing and savings math, report labels, money format, the dead-endpoint wait and personal-data scrubbing. Local
mock servers and closed ports only; nothing reaches a real model.
"""
from __future__ import annotations

import json
import re
import shutil
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from meshpool_harness.core import usage as U

GW = "https://llm.meshpool.ai/v1"
APP = Path(__file__).resolve().parents[1]
JS = APP / "meshpool_harness" / "ui"
SAMPLE = ("My name is Jane Doe, email jane.doe@company.com, phone +1 415 555 1212, ssn 123-45-6789, "
          "card 4242424242424242, key sk-abcdefghijklmnopqrstuvwxyz, path /home/jane/secret")


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "none.config"))
    monkeypatch.setenv("MH_ENDPOINT_PRICES", "0")
    monkeypatch.setenv("MH_USAGE_LEDGER", "0")
    for k in ("MH_PRICE_IN", "MH_PRICE_OUT", "MH_PRICE_CACHED", "MH_PRICES", "MH_BUDGET_USD", "MH_BUDGET_PRICES",
              "MH_USAGE_TASK", "MH_USAGE_SOURCE", "MH_CHAT_ID", "MH_SCRUB_PERSONAL", "MH_REDACT"):
        monkeypatch.delenv(k, raising=False)
    U._HOME_CACHE[:] = [None, None]
    U._CFG.update(key=None, val={}, at=0.0)
    yield tmp_path


def _norm(i, o, cached=0, cw=0, **kw):
    return {"in": i, "cached": cached, "cache_write": cw, "out": o, **kw}


# ------------------------------------------------------------------------------------------ M05: the default cap

def test_the_cap_is_five_dollars_unless_a_person_types_zero(monkeypatch):
    """0.0.36 (owner): no USD limit unless a person types an amount."""
    assert U.default_budget() == 0.0 and U.start_task("c").budget == 0.0
    for raw in ("", "   ", "abc", "-1", "nan", "inf", "0"):
        monkeypatch.setenv("MH_BUDGET_USD", raw)
        assert U.default_budget() == 0.0, raw
    monkeypatch.setenv("MH_BUDGET_USD", "2.5")
    assert U.start_task("c").budget == 2.5


def test_the_shipped_config_and_the_field_agree_on_the_default():
    from meshpool_harness import config as C
    row = next(r for r in C.FIELDS if r[0] == "MH_BUDGET_USD")
    shipped = (APP / "defaults" / "meshpool.config").read_text(encoding="utf-8")
    assert row[2] == "0" and re.search(r"^MH_BUDGET_USD=$", shipped, re.M)    # 0.0.36: no limit by default
    assert "no spending limit" in row[3]


# ------------------------------------------------------------------------------------------ M06: the cap holds

def test_reserve_counts_what_is_left_not_only_whether_the_cap_is_reached(monkeypatch):
    t = U.start_task("r", budget_usd=1.0)
    U.record("claude-opus-5.5", {"input_tokens": 0, "output_tokens": 45_000}, task=t)       # 45k out at $20 = $0.90
    assert t.spent() == pytest.approx(0.90)
    with pytest.raises(U.BudgetExceeded) as ei:
        U.reserve("claude-opus-5.5", request_chars=3, max_tokens=4096, task=t)             # est ~ $0.082: fits
        U.reserve("claude-opus-5.5", request_chars=300_000, max_tokens=4096, task=t)       # est ~ $0.48: does not
    assert "next call could cost up to" in str(ei.value) and ei.value.est > 0.1
    assert str(ei.value).startswith("Spending limit reached. Stopped at your $1.00 limit")


def test_reservations_in_flight_count_against_the_cap():
    t = U.start_task("f", budget_usd=0.10)
    held = U.reserve("claude-fable-5-2", request_chars=3, max_tokens=1500, task=t)          # est $0.06
    with pytest.raises(U.BudgetExceeded):
        U.reserve("claude-fable-5-2", request_chars=3, max_tokens=1500, task=t)            # another $0.06: over
    held.close()
    U.reserve("claude-fable-5-2", request_chars=3, max_tokens=1500, task=t).close()        # room again


def test_a_call_nobody_reserved_after_the_cap_is_kept_but_flagged():
    t = U.start_task("o", budget_usd=0.001)
    first = U.record("claude-sonnet-5.5", {"input_tokens": 1_000_000, "output_tokens": 0}, task=t)
    second = U.record("claude-sonnet-5.5", {"input_tokens": 1_000_000, "output_tokens": 0}, task=t)
    assert "over_cap" not in first and second["over_cap"] is True        # it happened, so it is on the books, marked
    assert t.spent() == pytest.approx(4.0)
    assert isinstance(U.over_budget(t), U.BudgetExceeded)


def test_a_grade_check_joins_the_chats_task_and_spends_its_money(monkeypatch):
    monkeypatch.setenv("MH_BUDGET_USD", "1")
    parent = U.start_task(chat="chat-1")
    grade = U.start_task(chat="chat-1", label="grade")
    assert grade.parent == parent.id and grade.budget == 0 and [x.id for x in grade.chain()] == [grade.id, parent.id]
    other = U.start_task(chat="chat-2", label="grade")                   # no task of its own chat to join: a root
    assert other.parent is None and other.budget == 1.0
    U.record("claude-fable-5-2", {"input_tokens": 0, "output_tokens": 25_000}, task=grade)   # $1.00 into the shared money
    assert parent.spent() == pytest.approx(1.0)
    with pytest.raises(U.BudgetExceeded):
        U.reserve("deepseek-v4.1-flash", request_chars=10, max_tokens=16, base=GW, task=parent)


# ------------------------------------------------------------------------------------------ M07: small caps, zero prices

@pytest.mark.parametrize("amount,text", [(0.001, "$0.001"), (0.0020526, "$0.0021"), (0.5, "$0.50"), (5, "$5.00"),
                                           (0.486, "$0.49"), (1234.5, "$1,234.50"), (0.00004, "$0.00004"), (0, "$0.00"),
                                           (-0.216, "-$0.22"), (1e-7, "$0.0000001")])
def test_money_is_printed_so_it_can_be_read_back(amount, text):
    assert U.fmt_usd(amount) == text
    if 0 < amount < 0.01:
        assert float(U.fmt_usd(amount).lstrip("$")) == pytest.approx(amount, rel=0.03)


def test_a_cost_reads_the_same_as_measured_and_as_recorded():
    """One reply of $0.00062475 read $0.00063 on its receipt, which is kept to six decimals (0.000625) and was then
    rounded once more, and $0.00062 in the chat's total, which has the plain sum."""
    for i in range(1, 2000):
        raw = i * 4.95e-6 + 3e-8
        assert U.fmt_usd(raw) == U.fmt_usd(round(raw, 6)), raw
    assert U.fmt_usd(0.00062475) == U.fmt_usd(0.000625) == "$0.00063"


def test_the_same_money_format_in_python_and_in_the_app():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    src = (JS / "app.js").read_text(encoding="utf-8")
    fn = src[src.index("function fmtCost(x)"):]
    fn = fn[:fn.index("\n}\n") + 3]
    values = [0.001, 0.0020526, 0.5, 5, 0.486, 0.00004, 0, -0.216, 12.345, 1e-7, 0.0099, 0.01, 0.0001,
              0.00062475, 0.000625, 0.125, 1000, 1234567.891]
    prog = fn + "\nconsole.log(JSON.stringify(%s.map(fmtCost)));" % json.dumps(values)
    got = json.loads(subprocess.run([node, "-e", prog], capture_output=True, text=True, check=True).stdout)
    want = [U.fmt_usd(v) for v in values]
    assert got == want


def test_a_zero_price_cannot_switch_the_cap_off(monkeypatch):
    monkeypatch.setenv("MH_PRICE_IN", "0")
    monkeypatch.setenv("MH_PRICE_OUT", "0")
    assert U.price_for("claude-sonnet-5.5")["source"] == "table"          # the zero setting is no price: the table is used
    monkeypatch.setenv("MH_PRICES", json.dumps({"mystery": {"in": 0, "out": 0}}))
    assert U.price_for("mystery")["source"] == "unknown"
    assert U.budget_cost("mystery", _norm(1_000_000, 100_000)) > 0         # an unknown model counts at the dearest price
    monkeypatch.setenv("MH_BUDGET_PRICES", "0,0,0")
    assert U.budget_cost("mystery", _norm(1_000_000, 100_000)) > 0
    t = U.start_task("z", budget_usd=0.001)
    with pytest.raises(U.BudgetExceeded):
        U.reserve("mystery", request_chars=3_000, max_tokens=1024, task=t)


# ------------------------------------------------------------------------------------------ M09, M11: cache prices

def test_a_cache_price_the_card_does_not_publish_is_counted_at_the_input_rate():
    for model, rate in (("deepseek-v4.1-flash", 0.27), ("claude-sonnet-5.5", 1.8), ("claude-haiku-4.5", 0.9)):
        p = U.price_for(model, GW)
        assert p["cached"] is None and p["cache_write"] is None
        cost, _ = U.cost_of(model, _norm(1_000_000, 0, cached=600_000, cw=100_000), GW)
        assert cost == pytest.approx(rate), model                      # every input token at the published input rate


def test_a_published_cache_price_is_used_and_nothing_else_is_guessed():
    p = U.price_for("claude-sonnet-5.5")
    assert (p["cached"], p["cache_write"], p["cache_write_1h"]) == (0.1, 2.5, 4)
    cost, _ = U.cost_of("claude-sonnet-5.5", _norm(1_000_000, 0, cached=800_000, cw=50_000), "")
    assert cost == pytest.approx((150_000 * 2 + 800_000 * 0.1 + 50_000 * 2.5) / 1e6)


def test_records_say_when_cache_tokens_were_counted_at_the_input_rate():
    t = U.start_task("l")
    usage = {"prompt_tokens": 1000, "completion_tokens": 10, "prompt_tokens_details": {"cached_tokens": 600}}
    gw = U.record("deepseek-v4.1-flash", usage, base=GW, task=t)
    direct = U.record("deepseek-v4.1-flash", usage, task=t)
    no_cache = U.record("deepseek-v4.1-flash", {"prompt_tokens": 1000, "completion_tokens": 10}, base=GW, task=t)
    assert gw["cache_rate"] == "unpublished" and "cache_rate" not in direct and "cache_rate" not in no_cache
    assert gw["cost"] == pytest.approx((1000 * 0.27 + 10 * 1.08) / 1e6)


def test_savings_are_signed_and_use_the_same_buckets_on_both_sides():
    n = _norm(1_000_000, 100_000)
    assert U.saved_vs_list("claude-sonnet-5.5", n, GW) == pytest.approx(0.3)             # 12.0 list vs 10.8 billed... 1.2 - 0.9
    # a loss is stored as a loss, never clamped to zero (M10)
    assert U.saved_vs_list("deepseek-v4.1-flash", _norm(1_000_000, 200_000), GW) == pytest.approx(-0.216)
    # cache tokens: no positive claim when either side lacks a published cache price
    deep = _norm(1_000_000, 0, cached=1_000_000)
    assert U.saved_vs_list("deepseek-v4.1-flash", deep, GW) <= 0
    t = U.start_task("s")
    rec = U.record("deepseek-v4.1-flash", {"prompt_tokens": 1_000_000, "completion_tokens": 200_000}, base=GW, task=t)
    assert rec["saved"] == pytest.approx(-0.216) and t.totals()["saved"] == pytest.approx(-0.216)


# ------------------------------------------------------------------------------------------ M12, M13, M14

def test_every_dotted_and_hyphenated_model_id_resolves_to_one_price():
    table = U._table()
    seen = 0
    for mid in table:
        if re.search(r"\d[-.]\d", mid):
            other = U._HYPHEN_VER.sub(".", mid) if "-" in mid and re.search(r"\d-\d", mid) else U._DOT_VER.sub("-", mid)
            if other != mid:
                seen += 1
                assert U.price_for(other, GW) == U.price_for(mid, GW), (mid, other)
                assert U.list_price(other) == U.list_price(mid), (mid, other)
    assert seen >= 8
    # the exact spelling keeps its own row when a table lists both
    assert U.price_for("claude-opus-5-5")["in"] == U.price_for("claude-opus-5.5")["in"] == 4


def test_gateway_models_with_a_lab_list_price_have_a_list_row():
    assert U.list_price("claude-fable-5")["cache_write_1h"] == 20
    assert U.list_price("gpt-5.4")["in"] == 2.5 and U.list_price("gpt-5.4")["out"] == 15
    assert U.list_price("meshpool-fast") is None and U.list_price("meshpool-max") is None     # routers: no lab list


def test_one_hour_cache_writes_are_billed_at_the_one_hour_price():
    raw = {"input_tokens": 10, "output_tokens": 0, "cache_creation_input_tokens": 300_000,
           "cache_creation": {"ephemeral_5m_input_tokens": 100_000, "ephemeral_1h_input_tokens": 200_000}}
    n = U.normalize(raw)
    assert n["cache_write"] == 300_000 and n["cache_write_1h"] == 200_000
    cost, _ = U.cost_of("claude-fable-5.2", n)
    assert cost == pytest.approx((10 * 8 + 100_000 * 10 + 200_000 * 16) / 1e6)
    assert "cache_write_1h" not in U.normalize({"input_tokens": 5, "output_tokens": 1})
    # without the split the 5-minute price applies (and nothing is invented)
    n2 = U.normalize({"input_tokens": 10, "output_tokens": 0, "cache_creation_input_tokens": 300_000})
    assert U.cost_of("claude-fable-5.2", n2)[0] == pytest.approx((10 * 8 + 300_000 * 10) / 1e6)


def test_a_long_haiku_5_5_prompt_is_billed_at_the_long_context_price():
    short, _ = U.cost_of("claude-haiku-5.5", _norm(100_000, 1000))
    long_, _ = U.cost_of("claude-haiku-5.5", _norm(200_000, 1000, cached=100_000))
    assert short == pytest.approx((100_000 * 0.1 + 1000 * 0.5) / 1e6)
    assert long_ == pytest.approx((100_000 * 0.5 + 100_000 * 0.05 + 1000 * 2.5) / 1e6)
    assert U.cost_of("claude-haiku-5-5", _norm(200_000, 0))[0] > 0.09


def test_deepseek_peak_hours_are_known_and_the_figure_says_it_is_off_peak():
    import calendar
    ts = lambda s: calendar.timegm(time.strptime(s, "%Y-%m-%d %H:%M"))                               # noqa: E731
    assert U.peak_hour(ts("2026-12-07 02:00")) and U.peak_hour(ts("2026-12-08 09:59"))
    assert not U.peak_hour(ts("2026-12-07 04:00")) and not U.peak_hour(ts("2026-12-07 05:30"))
    assert not U.peak_hour(ts("2026-12-12 02:00")) and not U.peak_hour(None)                       # a Saturday
    note = U.peak_note("deepseek-v4.1-flash")
    assert "Off-peak" in note and "0.3" in note and "1.2" in note and "01:00" in note
    assert U.peak_note("deepseek-v4.1-flash", GW) == ""        # the gateway's own card price is not a DeepSeek list price
    assert U.peak_note("claude-sonnet-5.5") == ""


def test_a_deepseek_direct_call_in_peak_hours_is_marked(monkeypatch):
    monkeypatch.setattr(U, "peak_hour", lambda ts: True)
    t = U.start_task("p")
    assert U.record("deepseek-v4.1-flash", {"prompt_tokens": 10, "completion_tokens": 1}, task=t)["peak_hour"] is True
    assert "peak_hour" not in U.record("deepseek-v4.1-flash", {"prompt_tokens": 10, "completion_tokens": 1}, base=GW, task=t)


# ------------------------------------------------------------------------------------------ M10, M15, M16: the pages

def test_the_pages_show_a_loss_and_name_what_the_numbers_are():
    app, settings = (JS / "app.js").read_text(encoding="utf-8"), (JS / "settings.js").read_text(encoding="utf-8")
    assert "More than provider list" in app and "Saved vs provider list" in app             # both signs are drawn
    assert "than the labs' list prices" in settings and "(USD" in settings
    assert "tokens and their dollars are estimated" in app and "All amounts are in US dollars" in app
    assert "on your account that day" in settings
    assert '["Checks and tools", /^helper:/]' in app and '"Helpers"' not in app
    from meshpool_harness.ui import account_api
    assert '"list_calls": b.get("list_calls", 0)' in Path(account_api.__file__).read_text(encoding="utf-8")


def test_the_cap_can_be_found_and_changed_where_people_look():
    settings, app = (JS / "settings.js").read_text(encoding="utf-8"), (JS / "app.js").read_text(encoding="utf-8")
    block = settings[settings.index("const SET_WORDS"):]
    words = re.search(r'billing:\s*"([^"]*)"', block).group(1)
    assert "spending limit" in words and "cap" in words
    assert 'id="bCap"' in settings and 'MH_BUDGET_USD: raw' in settings         # as typed: the server keeps a decimal, not a float
    assert '"MH_BUDGET_USD"' in app.split("const keys = F.filter", 1)[1].split("\n", 1)[0]   # not in the More options form
    assert "capLine()" in app and "function capLine" in settings              # the first-run card says the number


def test_cli_usage_prints_the_same_money_as_the_app(monkeypatch, capsys):
    from meshpool_harness import cli_app, usage_view
    monkeypatch.setattr(usage_view, "summary", lambda days=30: {"usage": {"total": {"calls": 2, "in": 14852, "cached": 1600,
                                                                               "out": 100, "cost": 0.0020526}, "by_model": {}}})
    cli_app._usage([])
    assert "cost $0.0021 (USD)" in capsys.readouterr().out


# ------------------------------------------------------------------------------------------ M17: the dead endpoint

def _closed_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_a_check_against_a_closed_port_fails_at_once_without_waiting_out_the_recovery(monkeypatch):
    from meshpool_harness import cli
    monkeypatch.delenv("MH_RECOVER_MIN", raising=False)           # the default is 30 minutes: a check must not use it
    monkeypatch.setenv("MH_STREAM", "0")
    base = f"http://127.0.0.1:{_closed_port()}/v1"
    t0 = time.time()
    r = cli.ping(base=base, key="sk-test-not-real-12345678")
    assert time.time() - t0 < 10
    assert r["ok"] is False and "127.0.0.1" in r["detail"] and "reach" in r["detail"].lower()


def test_a_zero_recovery_setting_means_no_wait(monkeypatch):
    from meshpool_harness.core import gateway as GW_
    monkeypatch.setenv("MH_RECOVER_MIN", "0")
    assert GW_._recover_budget_s() == 0.0
    monkeypatch.delenv("MH_RECOVER_MIN")
    assert GW_._recover_budget_s() == 30 * 60.0


# ------------------------------------------------------------------------------------------ M18: personal data

PERSONAL = ["jane.doe@company.com", "415 555 1212", "123-45-6789", "4242424242424242", "/home/jane/secret",
            "sam.rivera@acme.com", "555-0199", "4111 1111 1111 1111", "/home/sam/Documents", "C:\\Users\\Sam\\x",
            "+44 20 7946 0958"]


def test_redact_hides_every_kind_of_personal_data_and_keeps_the_rest():
    from meshpool_harness.redact import redact
    text = (SAMPLE + " Email sam.rivera@acme.com. Call +1 (415) 555-0199. Visa 4111 1111 1111 1111 exp 12/28. "
            "notes in /home/sam/Documents/tax.pdf and C:\\Users\\Sam\\x.txt, UK +44 20 7946 0958.")
    out = redact(text)
    for needle in PERSONAL:
        assert needle not in out, (needle, out)
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in out
    for kept in ("Jane Doe", "exp 12/28", "~/secret", "[email]", "[phone]", "[SSN]", "[card]"):
        assert kept in out, (kept, out)
    safe = "git@github.com:a/b.git v1.2.3 at 2026-12-08T10:11:12 order 1234567890123 noreply@anthropic.com 192.168.1.10"
    assert redact(safe) == safe                                        # nothing that is not personal data is touched
    assert redact("card 4242424242424241") == "card 4242424242424241"  # fails the Luhn check: not a card number


def test_incident_logs_errors_and_support_reports_do_not_carry_personal_data():
    from meshpool_harness import incidents
    from meshpool_harness.core import errtext
    from meshpool_harness.ui import support_api
    for fn in (incidents.scrub, errtext.scrub, support_api.redact):
        out = fn(SAMPLE + " Call +1 (415) 555-0199, Visa 4111 1111 1111 1111.")
        for needle in ("jane.doe@company.com", "415 555 1212", "555-0199", "123-45-6789", "4242424242424242",
                       "4111 1111 1111 1111", "sk-abcdefghijklmnopqrstuvwxyz"):
            assert needle not in out, (fn.__module__, needle, out)


def test_the_chat_view_of_tool_output_hides_personal_data():
    from meshpool_harness.ui import agent_api
    out = agent_api._redact("cat contacts.txt\nsam.rivera@acme.com 415-555-0199 /Users/sam/proj/a.txt")
    assert "sam.rivera" not in out and "415-555-0199" not in out and "/Users/sam" not in out


def test_scrub_messages_covers_text_parts_tool_calls_and_leaves_the_input_alone():
    from meshpool_harness.redact import scrub_messages
    msgs = [{"role": "system", "content": "be brief"},
            {"role": "user", "content": SAMPLE},
            {"role": "user", "content": [{"type": "text", "text": "mail jane.doe@company.com"}, {"type": "image_url", "image_url": {"url": "data:x"}}]},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function", "function": {
                "name": "bash", "arguments": json.dumps({"command": "echo 123-45-6789"})}}]},
            {"role": "tool", "tool_call_id": "1", "content": "ssn 123-45-6789"}]
    before = json.dumps(msgs)
    out = json.dumps(scrub_messages(msgs))
    assert json.dumps(msgs) == before
    for needle in ("jane.doe@company.com", "415 555 1212", "123-45-6789", "4242424242424242", "/home/jane"):
        assert needle not in out, needle
    assert "sk-abcdefghijklmnopqrstuvwxyz" in out                       # secrets are redact()'s job, not this scrub's
    assert "data:x" in out and "be brief" in out


class _Echo:
    """A one-route OpenAI-style server that keeps the body of every request it gets."""

    def __init__(self):
        self.bodies: list[bytes] = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.bodies.append(raw)
                data = json.dumps({"id": "x", "choices": [{"index": 0, "finish_reason": "stop",
                                                           "message": {"role": "assistant", "content": "ok"}}],
                                   "usage": {"prompt_tokens": 5, "completion_tokens": 1}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def _send(base, text):
    from meshpool_harness.core.wire import SimpleLedger
    led = SimpleLedger("check")
    led.base_url, led.api_key = base, "sk-test-not-real-12345678"
    led.chat(model="deepseek-v4.1-flash", messages=[{"role": "user", "content": text}], max_tokens=16, side=True)


def test_the_request_body_has_no_personal_data_when_the_scrub_is_on(monkeypatch):
    monkeypatch.setenv("MH_STREAM", "0")
    monkeypatch.setenv("MH_SCRUB_PERSONAL", "1")
    srv = _Echo()
    try:
        _send(srv.base, SAMPLE)
    finally:
        srv.close()
    body = b"".join(srv.bodies).decode()
    assert srv.bodies and "Jane Doe" in body
    for needle in ("jane.doe@company.com", "415 555 1212", "123-45-6789", "4242424242424242", "/home/jane"):
        assert needle not in body, needle


def test_by_default_requests_have_no_personal_data(monkeypatch):
    monkeypatch.setenv("MH_STREAM", "0")
    srv = _Echo()                                    # MH_SCRUB_PERSONAL is not set: the scrub is on
    try:
        _send(srv.base, SAMPLE)
    finally:
        srv.close()
    body = b"".join(srv.bodies).decode()
    for needle in ("jane.doe@company.com", "415 555 1212", "123-45-6789", "4242424242424242", "/home/jane"):
        assert needle not in body, needle
    for tag in ("[email]", "[phone]", "[SSN]", "[card]"):
        assert tag in body


def test_mode_two_hides_only_ssn_and_card_numbers(monkeypatch):
    monkeypatch.setenv("MH_STREAM", "0")
    monkeypatch.setenv("MH_SCRUB_PERSONAL", "2")
    srv = _Echo()
    try:
        _send(srv.base, "write to jane.doe@company.com, ssn 123-45-6789, card 4242424242424242")
    finally:
        srv.close()
    body = b"".join(srv.bodies).decode()
    assert "jane.doe@company.com" in body and "123-45-6789" not in body and "4242424242424242" not in body


def test_tool_results_and_tool_call_arguments_are_scrubbed_too(monkeypatch):
    from meshpool_harness import redact as R
    msgs = [{"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {
                "name": "write", "arguments": '{"text": "mail jane.doe@company.com ssn 123-45-6789"}'}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "file at /home/jane/notes.txt, card 4242424242424242"}]
    out = json.dumps(R.scrub_messages(msgs))
    for needle in ("jane.doe@company.com", "123-45-6789", "/home/jane", "4242424242424242"):
        assert needle not in out, needle
    assert '"id": "c1"' in out and "tool_call_id" in out and '"name": "write"' in out      # structure is left alone


def test_the_scrub_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("MH_STREAM", "0")
    monkeypatch.setenv("MH_SCRUB_PERSONAL", "0")
    srv = _Echo()
    try:
        _send(srv.base, "ssn 123-45-6789")
    finally:
        srv.close()
    assert "123-45-6789" in b"".join(srv.bodies).decode()


def test_the_scrub_setting_is_a_documented_field():
    from meshpool_harness import config as C
    row = next(r for r in C.FIELDS if r[0] == "MH_SCRUB_PERSONAL")
    assert row[2] == "" and "email" in row[3] and "0: nothing is" in row[3]
