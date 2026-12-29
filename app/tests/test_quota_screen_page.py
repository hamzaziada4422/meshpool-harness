"""Plan and billing in a real browser: the spending bar and the service's message fit in the card."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
APP_JS = UI / "app.js"
SETTINGS_JS = UI / "settings.js"
TOKENS_CSS = UI / "brand" / "tokens.css"
APP_CSS = UI / "app.css"


def _fn(src: str, head: str) -> str:
    i = src.index(head)
    if head.startswith("const "):
        return src[i:src.index("\n", i) + 1]
    return src[i:src.index("\n}\n", i) + 3]


def _render_in_browser(section: str, spend_answer: dict, base_url: str = "") -> dict:
    """Load the real settings.js and app.css in Chromium and invoke renderSection(section)."""
    pw_mod = pytest.importorskip("playwright.sync_api")
    app = APP_JS.read_text(encoding="utf-8")
    settings = SETTINGS_JS.read_text(encoding="utf-8")
    css = TOKENS_CSS.read_text(encoding="utf-8") + "\n" + APP_CSS.read_text(encoding="utf-8")
    helpers = _fn(app, "const esc = ") + _fn(app, "function fmtCost(x)")
    stub = f"""
window.MP = {{token: "", desktop: false}};
window.MP_STRINGS = {{en: {{}}}};
const T = k => k;
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const fmt = n => Number(n || 0).toLocaleString("en-US");
const ACCOUNT_URL = "https://example.com/signin";
const ICON = new Proxy({{}}, {{get: () => ""}});
const MOD = "Ctrl+";
const _st = {{}};
const store = (k, v) => (v === undefined ? (_st[k] ?? "") : (_st[k] = v));
const S = {{
  settings: {{
    fields: [
      {{key: "MESHPOOL_API_KEY", set: true, value: "sk-test"}},
      {{key: "MESHPOOL_BASE_URL", set: !!{json.dumps(base_url)}, value: {json.dumps(base_url)}}},
      {{key: "MH_BUDGET_USD", value: "0", default: "0"}},
    ],
  }},
}};
const settingsPage = () => document.getElementById("mbody");
const openExternal = () => {{}};
const goPage = () => {{}};
const loadSettings = async () => {{}};
const api = async path => {{
  if (path === "/api/spend") return {json.dumps(spend_answer)};
  return {{}};
}};
let renderSection = async () => {{
  document.getElementById("mbody").innerHTML = '<p class="lead">Usage summary.</p>';
}};
{helpers}
"""
    with pw_mod.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.set_content(
                '<!doctype html><html><head><meta charset="utf-8"></head>'
                '<body><div class="mbody" id="mbody"></div></body></html>'
            )
            page.add_style_tag(content=css)
            page.add_script_tag(content=stub)
            page.add_script_tag(content=settings)
            page.evaluate(f"async () => {{ await renderSection({json.dumps(section)}); }}")
            info = page.evaluate(
                """() => {
  const b = document.getElementById("mbody");
  const bar = b.querySelector(".spbar");
  const barI = b.querySelector(".spbar i");
  const row = b.querySelector(".card .row");
  const card = b.querySelector(".card");
  const ps = [...b.querySelectorAll(".card p.muted")].map(p => ({
    text: p.textContent,
    scrollW: p.scrollWidth,
    clientW: p.clientWidth,
  }));
  return {
    html: b.innerHTML,
    bars: b.querySelectorAll(".spbar").length,
    bar_rect: bar ? bar.getBoundingClientRect().toJSON() : null,
    bar_i_rect: barI ? barI.getBoundingClientRect().toJSON() : null,
    row_rect: row ? row.getBoundingClientRect().toJSON() : null,
    card_rect: card ? card.getBoundingClientRect().toJSON() : null,
    muted_ps: ps,
  };
}"""
            )
            info["errors"] = errors
            return info
        finally:
            browser.close()


def test_a_refund_never_draws_a_full_bar():
    sp = {"key": {"available": True, "spent": -2.0, "budget": 20.0, "source": "quota", "message": "", "models": []}}
    rendered = _render_in_browser("billing", sp)
    assert rendered["errors"] == []
    assert 'aria-valuenow="0"' in rendered["html"]
    assert rendered["bar_i_rect"]["width"] <= rendered["bar_rect"]["width"] * 0.01


def test_billing_quota_bar_has_space_before_buttons_when_no_message():
    """In Plan and billing with no message/models, the spending bar must not touch the action buttons."""
    sp = {"key": {"available": True, "spent": 3.5, "budget": 20.0, "source": "quota",
                  "message": "", "wallet": None, "models": []}}
    rendered = _render_in_browser("billing", sp)
    assert rendered["errors"] == []
    gap = rendered["row_rect"]["top"] - rendered["bar_rect"]["bottom"]
    assert gap >= 8, f"spending bar touches action buttons in Billing (gap={gap}px)"


def test_long_unspaced_message_wraps_inside_card():
    """A long unspaced token (like a URL) in message must wrap instead of overflowing the Billing card."""
    long_url = "https://example.com/" + "a" * 120
    sp = {"key": {"available": False, "spent": None, "budget": None, "source": "quota",
                  "message": long_url, "wallet": None, "models": []}}
    rendered = _render_in_browser("billing", sp)
    assert rendered["errors"] == []
    msg = next(p for p in rendered["muted_ps"] if long_url in p["text"])
    assert msg["scrollW"] <= msg["clientW"] + 1, (
        f"long message overflows card ({msg['scrollW']}px > {msg['clientW']}px)"
    )
