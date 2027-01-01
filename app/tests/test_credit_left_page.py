"""Billing and Usage render spend answers without a local server or browser."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node")

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"


@pytest.fixture(scope="module")
def render():
    app = (UI / "app.js").read_text(encoding="utf-8")
    esc = next(line for line in app.splitlines() if line.startswith("const esc = "))
    start = app.index("function fmtCost(x)")
    cost = app[start:app.index("\n}\n", start) + 3]
    i18n = (UI / "i18n.js").read_text(encoding="utf-8")
    settings = (UI / "settings.js").read_text(encoding="utf-8")
    en, ar = (json.loads((UI / "strings" / f"{lang}.json").read_text(encoding="utf-8")) for lang in ("en", "ar"))
    stub = """
const window = globalThis;
const document = {documentElement: {}};
window.MP_STRINGS = strings;
const addEventListener = () => {};
const ACCOUNT_URL = "https://example.com/signin";
const ICON = new Proxy({}, {get: () => ""});
const S = {settings: {fields: [{key: "MESHPOOL_API_KEY", set: true, value: "zq7-Kd93mmAx81_tt04"}]}};
const api = async path => {
  if (path !== "/api/spend") throw new Error(path);
  return answer;
};
let card = "";
const place = {
  insertAdjacentHTML(_where, html) {
    card = html;
    this.nextElementSibling = {offsetHeight: 170, style: {}};
  },
  remove() {},
};
const body = {
  innerHTML: "",
  querySelector: () => ({insertAdjacentHTML() {}}),
  closest: () => null,
};
const $ = s => s === "#spCard" ? place : ["#bUsage", "#bCapSave"].includes(s) ? {} : null;
const $$ = () => [];
const settingsPage = () => body;
const store = () => "";
let renderSection = async () => {};
"""
    program = "\n".join((stub, esc, cost, i18n, settings,
                         "renderSection(section).then(() => console.log(section === 'usage' ? card : body.innerHTML));"))

    def page(section, key, lang="en"):
        data = {"section": section, "answer": {"key": key}, "strings": {"lang": lang, "en": en, "cur": ar if lang == "ar" else en}}
        source = f"const {{section, answer, strings}} = {json.dumps(data)};\n{program}"
        out = subprocess.run(["node", "-"], input=source, capture_output=True, text=True, timeout=15)
        assert out.returncode == 0, out.stderr
        assert out.stdout.strip(), "The page did not render"
        return out.stdout

    return page


@pytest.fixture(params=["billing", "usage"])
def section(request):
    return request.param


def _credit(html):
    return re.search(r'<p id="(?:b|sp)Credit"[^>]*>(.*?)</p>', html)[1]


def test_credit_uses_the_amount_left_and_shows_monthly_spend(render, section):
    key = {"source": "quota", "available": True, "own": True, "spent": 5, "budget": 20, "left": 2}
    html = render(section, key)
    assert _credit(html) == "Credit left: $2.00"
    assert "$5.00 of $20.00 this month" in re.sub(r"<[^>]+>", "", html)
    assert "your company" not in html
    assert 'role="progressbar" aria-valuenow="25"' in html


def test_company_spend_and_model_lines(render, section):
    key = {"source": "quota", "available": True, "own": False, "spent": 18, "budget": 20, "left": 2,
           "models": [{"label": "<b>Balanced</b>", "spent": 1, "budget": 4}, {"label": "Fast", "spent": 0, "budget": 3}]}
    html = render(section, key)
    assert "$18.00 of $20.00 this month for your company" in re.sub(r"<[^>]+>", "", html)
    assert '<p class="muted">&lt;b&gt;Balanced&lt;/b&gt;: $1.00 of $4.00 this month</p>' in html
    assert '<p class="muted">Fast: $0.00 of $3.00 this month</p>' in html
    assert "<b>Balanced</b>" not in html
    assert 'class="spbar bad"' in html


@pytest.mark.parametrize(("limit", "line"), [
    ("person", "The spending limit set for you is reached. Ask your workspace admin to raise it."),
    ("company", "Your company has used its credit or budget. Ask your workspace admin to add more."),
    ("credit", "Your account has no credit left."),
])
def test_used_limit_takes_precedence_over_the_amount_left(render, section, limit, line):
    key = {"source": "quota", "limit": limit, "available": True, "spent": 4, "budget": 10, "left": 1}
    html = render(section, key)
    assert _credit(html) == line
    assert re.search(r'id="(?:b|sp)Credit" class="bad"', html)


def test_company_limit_uses_the_active_language(render, section):
    html = render(section, {"source": "quota", "limit": "company"}, lang="ar")
    assert _credit(html) == "استخدمت شركتك كل رصيدها أو ميزانيتها. اطلب من مسؤول مساحة العمل أن يضيف المزيد."


def test_a_reported_zero_without_a_limit_has_the_credit_line(render, section):
    html = render(section, {"source": "quota", "own": False, "left": 0, "no_credit": True})
    assert _credit(html) == "Credit left: $0.00"


def test_quota_with_no_spend_figures_omits_the_meter(render, section):
    html = render(section, {"source": "quota", "available": True, "spent": None, "budget": 20, "left": 10})
    assert _credit(html) == "Credit left: $10.00"
    assert "$0.00" not in html and "$20.00" not in html
    assert 'role="progressbar"' not in html
    assert "No spending limit is set on this key." not in html


def test_quota_with_spend_but_no_budget_shows_spend_only(render, section):
    html = render(section, {"source": "quota", "available": True, "own": False, "spent": 4, "no_credit": True})
    assert "$4.00 this month for your company" in re.sub(r"<[^>]+>", "", html)
    assert 'role="progressbar"' not in html
    assert "Your account has no credit left." not in html
    assert "No spending limit is set on this key." not in html


def test_legacy_answer_keeps_its_credit_and_usage_text(render, section):
    html = render(section, {"available": True, "spent": 4.5, "budget": 20})
    assert _credit(html) == "Credit left: $15.50"
    assert "this month" not in html
    if section == "usage":
        assert '<span class="muted" style="font-size:var(--fs-s);font-weight:400">of $20.00</span>' in html
        assert 'role="progressbar" aria-valuenow="23"' in html
        assert ">$4.50 " in html
        unlimited = render(section, {"available": True, "spent": 4.5})
        assert '<p class="muted">No spending limit is set on this key.</p>' in unlimited
    else:
        assert 'role="progressbar"' not in html
