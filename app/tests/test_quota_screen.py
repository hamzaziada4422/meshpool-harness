"""Billing and Usage read the extra fields on /api/spend: quota bar, wallet credit, a plain message, per-model lines.
Old answers without those fields keep today's credit line. The page functions run in node, as other UI tests do."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
APP_JS = UI / "app.js"
SETTINGS_JS = UI / "settings.js"


def _fn(src: str, head: str) -> str:
    i = src.index(head)
    if head.startswith("const "):
        return src[i:src.index("\n", i) + 1]
    return src[i:src.index("\n}\n", i) + 3]


def _page():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    app, settings = APP_JS.read_text(encoding="utf-8"), SETTINGS_JS.read_text(encoding="utf-8")
    bits = _fn(settings, "function spendBits(") if "function spendBits(" in settings else "function spendBits() { return ''; }"
    pick = _fn(settings, "function spendKey(") if "function spendKey(" in settings else "function spendKey(sp) { return (sp && sp.key) || {}; }"
    prog = (
        _fn(app, "const esc = ")
        + _fn(app, "function fmtCost(x)")
        + _fn(settings, "function creditLeft(k)")
        + pick
        + bits
        + """
const show = sp => { const k = spendKey(sp); return {left: creditLeft(k), bits: spendBits(k)}; };
const cases = JSON.parse(process.argv[1]);
console.log(JSON.stringify(cases.map(show)));
"""
    )
    return node, prog


def _show(answers):
    node, prog = _page()
    r = subprocess.run([node, "-e", prog, json.dumps(answers)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr[-800:]
    return json.loads(r.stdout)


def test_old_spend_answer_keeps_todays_credit_line():
    old = {"key": {"available": True, "spent": 4.5, "budget": 20.0}, "days": [], "billing_url": "https://example.com"}
    unknown = {"key": {"available": False, "spent": None, "budget": None}, "days": []}
    got = _show([old, unknown])
    assert got[0]["left"]["line"] == "Credit left: $15.50" and not got[0]["left"].get("unknown")
    assert got[0]["bits"] == ""
    assert got[1]["left"] == {"line": "meshpool.ai shows your credit.", "unknown": True}
    assert got[1]["bits"] == ""


def test_quota_source_shows_spent_this_month_and_the_limit_bar():
    sp = {"key": {"available": True, "spent": 3.5, "budget": 20.0, "source": "quota", "state": "ok",
                  "message": "", "wallet": None, "models": []}}
    bits = _show([sp])[0]["bits"]
    assert "$3.50" in bits and "$20.00" in bits and "this month" in bits
    assert "spbar" in bits and "progressbar" in bits


def test_wallet_without_a_limit_says_the_credit_left():
    sp = {"key": {"available": True, "spent": 1.0, "budget": None, "source": "quota",
                  "wallet": 12.5, "message": "", "models": []}}
    left = _show([sp])[0]["left"]
    assert left["line"] == "$12.50 of credit left" and not left.get("unknown")


def test_message_is_plain_text_never_html():
    sp = {"key": {"available": False, "spent": None, "budget": None, "source": "quota",
                  "message": "<b>Add credit</b> at meshpool.ai.", "wallet": None, "models": []}}
    bits = _show([sp])[0]["bits"]
    assert "<b>Add credit</b>" not in bits
    assert "&lt;b&gt;Add credit&lt;/b&gt; at meshpool.ai." in bits


def test_each_model_gets_one_quiet_line():
    sp = {"key": {"available": True, "spent": 1.0, "budget": 5.0, "source": "quota", "message": "",
                  "wallet": None, "models": [{"label": "Balanced", "spent": 1.0, "budget": 5.0}]}}
    bits = _show([sp])[0]["bits"]
    assert "Balanced: $1.00 of $5.00 this month" in bits
    assert "muted" in bits


def test_billing_and_usage_draw_the_same_spend_bits():
    src = SETTINGS_JS.read_text(encoding="utf-8")
    billing = src.split('sec === "billing"', 1)[1].split('sec === "data"', 1)[0]
    usage = src.split('sec === "usage"', 1)[1]
    assert "spendBits(" in billing and "creditLeft(" in billing
    assert "spendBits(" in usage and "creditLeft(" in usage


def test_no_figure_is_not_shown_as_nothing_spent():
    sp = {"key": {"available": False, "spent": None, "budget": None, "source": "quota", "wallet": None, "models": [],
                  "message": "Ask your admin for a seat."}}
    bits = _show([sp])[0]["bits"]
    assert "$0.00" not in bits and "Ask your admin for a seat." in bits


def test_allowance_left_is_not_credit_left_when_the_company_has_none():
    sp = {"key": {"available": True, "spent": 1.25, "budget": 20.0, "source": "quota", "wallet": 0.0, "no_credit": True,
                  "state": "EXHAUSTED_TENANT", "message": "Your company has run out of credit.", "models": []}}
    got = _show([sp])[0]
    assert got["left"] == {"line": "Your account has no credit left.", "empty": True}
    assert "Your company has run out of credit." in got["bits"]


def test_a_persons_used_up_month_is_not_called_an_account_without_credit():
    """The company still has credit: only this person's limit is used up, and an admin can raise it."""
    key = {"available": True, "spent": 20.0, "budget": 20.0, "source": "quota", "wallet": 86.5, "models": [], "message": "",
           "no_credit": True}
    seat = {"key": {**key, "state": "EXHAUSTED_SEAT"}}
    no_word = {"key": {**key, "state": ""}}
    company = {"key": {**key, "spent": 3.0, "state": "EXHAUSTED_TENANT", "wallet": 0.0}}
    got = [x["left"] for x in _show([seat, no_word, company])]
    assert got[0] == got[1] == {"line": "You have used your limit for this month.", "empty": True}
    assert got[2] == {"line": "Your account has no credit left.", "empty": True}


def test_prepaid_credit_smaller_than_the_limit_is_what_is_left():
    key = {"available": True, "spent": 5.0, "budget": 20.0, "source": "quota", "models": [], "message": "", "state": "OK"}
    got = [x["left"]["line"] for x in _show([{"key": {**key, "wallet": 2.0}}, {"key": {**key, "wallet": 80.0}}])]
    assert got == ["Credit left: $2.00", "Credit left: $15.00"]
