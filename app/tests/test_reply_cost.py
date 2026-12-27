"""What a reply cost, one number everywhere (stress test of 0.0.47): an 8-minute, 510k-token reply said "cost not
measured", the Usage tile read "$1.58 + 15 unpriced calls" on three lines, and the composer said "$1.57".

An outside agent (OpenCode, Codex, Pi) counts its own tokens but not their cost; its calls are priced in the ledger, and
now its replies say so. Fake agents and invented tokens only; no model is called."""
from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest

from meshpool_harness.core import usage as U
from test_ws17_acp import fake_acp, fake_pi, home  # noqa: F401  (the fake outside agents)

GATEWAY = "https://llm.meshpool.ai/v1"
TOKENS = {"in": 140, "cached": 40, "out": 20}


@pytest.fixture()
def on_the_gateway(monkeypatch):
    monkeypatch.setenv("MESHPOOL_BASE_URL", GATEWAY)
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-test-not-real")
    monkeypatch.setenv("MH_ENDPOINT_PRICES", "0")            # no network: the price table alone
    for k in ("MH_PRICES", "MH_PRICE_IN", "MH_PRICE_OUT", "MH_PROVIDER", "MH_MODEL"):
        monkeypatch.delenv(k, raising=False)


def _receipt(agent, before):
    from meshpool_harness import receipts as RC
    from meshpool_harness.hrouter import outcomes as OUT
    OUT.log_turn(SimpleNamespace(agent=agent, id="c1", events=[], harness=agent.manifest, t_turn=time.time() - 480,
                                 auto_reason=""), None, before)
    return RC.receipt_for("c1")


def _on(make, model, models="meshpool"):
    a = make(mode="auto", events=[], manifest={"models": models})
    a.model = model
    return a


def _turn(a, text):
    a.usage_task = U.start_task(chat="c1", label="task")
    before = dict(a.usage)
    a.send(text)
    return _receipt(a, before)


@pytest.mark.parametrize("model,said", [("deepseek-v4.1-flash", None), ("glm-5.3", None),
                                        ("deepseek-v4.1-flash", "meshpool/deepseek-v4.1-flash"),
                                        ("deepseek-v4.1-flash", "deepseek-v4.1-flash[medium]")])
def test_an_outside_agents_reply_shows_what_it_cost(fake_acp, on_the_gateway, model, said):  # noqa: F811
    """`said`: the id the agent itself uses for the model (OpenCode's and Codex's spelling)."""
    make, _, _ = fake_acp
    a = _on(make, model)
    a._apply_model = lambda: setattr(a, "model_now", said)
    p = U.price_for(model, GATEWAY)
    one = U._formula(p, TOKENS)
    assert one > 0
    r = _turn(a, "USAGE please")
    assert r["cost"] == pytest.approx(one, abs=1e-6) and "not measured" not in r["text"] and "$" in r["text"], r["text"]
    r = _turn(a, "USAGE again")                                       # the second reply says its own cost, not the chat's
    assert r["cost"] == pytest.approx(one, abs=1e-6)
    assert a.usage["cost"] == pytest.approx(2 * one) and a.usage["unpriced_calls"] == 0     # "This chat" in the composer


def test_calls_meshpools_tools_made_for_the_agent_are_in_the_cost(fake_acp, on_the_gateway):  # noqa: F811
    make, _, _ = fake_acp
    a = _on(make, "glm-5.3")
    a.usage_task = U.start_task(chat="c1", label="task")
    U.record("glm-5.3", {"prompt_tokens": 1_000_000, "completion_tokens": 0}, base=GATEWAY, source="engine:slides", task=a.usage_task)
    a.send("USAGE please")
    assert _receipt(a, {})["cost"] == pytest.approx(1.26 + U._formula(U.price_for("glm-5.3", GATEWAY), TOKENS), abs=1e-6)
    assert a.usage["calls"] == 2


def test_an_agent_on_its_own_account_gets_no_made_up_price(fake_acp, on_the_gateway):  # noqa: F811
    make, _, _ = fake_acp
    a = _on(make, "house-model", models="harness")
    r = _turn(a, "USAGE please")
    assert r["cost"] is None and r["unpriced_calls"] == 1 and "$" not in r["text"]


def test_pi_replies_show_what_they_cost(fake_pi, on_the_gateway):  # noqa: F811
    make, _ = fake_pi
    a = make([])
    a.set_model("glm-5.3")
    one = U._formula(U.price_for("glm-5.3", GATEWAY), {"in": 12, "cached": 2, "out": 5})
    assert _turn(a, "hello")["cost"] == pytest.approx(one, abs=1e-6)
    assert _turn(a, "again")["cost"] == pytest.approx(one, abs=1e-6)  # was a KeyError once the chat had a cost
    assert a.usage["calls"] == 2


def test_usage_and_the_composer_count_today_the_same_way(home, monkeypatch):  # noqa: F811
    from meshpool_harness.ui import account_api, workbench as W
    U.record("deepseek-v4.1-flash", {"prompt_tokens": 1_000_000, "completion_tokens": 0}, source="chat")
    U.record("mystery-model-x", {"prompt_tokens": 10, "completion_tokens": 1}, source="chat")
    U.record_failed("deepseek-v4.1-flash", source="chat", why="timed out")
    U.flush()
    u, t = W.usage(), account_api.today_spend()
    assert u["today"] == t and (t["calls"], t["unpriced_calls"], t["failed_calls"]) == (3, 2, 1)
    assert t["cost"] == pytest.approx(u["total"]["cost"]) and u["total"]["failed_calls"] == 1


pytest.importorskip("playwright.sync_api")
from test_ui_bugs018 import app, page  # noqa: E402,F401  (the real app and a page on it)
from test_ux018 import _fake_chat  # noqa: E402


def _b(calls, cost, unpriced=0, failed=0):
    return {"in": 1000, "cached": 0, "out": 100, "calls": calls, "cost": cost, "unpriced_calls": unpriced,
            "failed_calls": failed, "threads": 1, "unreported_calls": 0, "saved": 0, "list_calls": 0}


def test_the_usage_tile_is_short_and_says_why_calls_are_not_priced(page):  # noqa: F811
    body = {"total": {**_b(40, 1.58, 15, 3), "in": 12_345_678}, "today": {"day": "x", **_b(20, 1.57, 1, 1)},
            "by_model": {"deepseek-v4.1-flash": _b(28, 1.58, 3, 3), "mystery-model-x": _b(12, 0, 12)},
            "by_source": {"chat": _b(40, 1.58, 15, 3)}, "threads": [], "gateway": []}
    page.route("**/api/usage", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(body)))
    page.evaluate("() => openSettings('usage')")
    page.wait_for_selector("#usCost")
    assert page.inner_text("#usCost").split("\n") == ["$1.58", "Cost", "15 calls not priced"]
    assert page.inner_text("#usToday").split("\n") == ["$1.57", "Cost today", "1 call not priced"]
    tip = page.get_attribute("#usCost", "title")
    assert "got no answer: 3." in tip and "does not know the price of: Mystery Model X." in tip and "DeepSeek" not in tip, tip
    for w in (1440, 800):                                               # every number stays on one line, inside its tile
        page.set_viewport_size({"width": w, "height": 700})
        assert page.evaluate("() => [...document.querySelectorAll('.statgrid b')].every(b => b.offsetHeight < 40 && b.scrollWidth <= b.clientWidth)")
    page.unroute("**/api/usage")
    page.evaluate("() => { closeSettings(); newThread(); S.mode = 'code'; renderBar(); }")      # the total stands under the box in Code only
    page.wait_for_function("() => document.querySelector('#spendTxt')?.textContent === 'Today at least $1.57'")
    assert "no known price" in page.get_attribute("#spendTxt", "title")
    assert page.errors == [], page.errors


def test_a_reply_without_a_cost_says_why_in_its_tooltip(page):  # noqa: F811
    _fake_chat(page)
    got = page.evaluate("""() => { let i = 0; const out = [];
        for (const ev of [{cost: null, unpriced_calls: 0}, {cost: 0.5, unpriced_calls: 2}, {cost: 0.5, unpriced_calls: 0}]) {
          applyEv({type: 'user', text: 'go', i: i++}); applyEv({type: 'assistant', text: 'Done.', i: i++}); applyEv({type: 'turn_end', i: i++});
          applyEv({type: 'task_receipt', secs: 480, tokens_in: 500000, tokens_out: 10000, model: '', text: '', reason: '', ...ev});
          const r = [...document.querySelectorAll('#col .rcpt010 span')].pop(); out.push([r.textContent, r.title]); }
        return out; }""")
    assert "510.0k tokens, cost not measured" in got[0][0] and got[0][1].startswith("The cost is not known:"), got
    assert "$0.50 + 2 unpriced calls" in got[1][0] and got[1][1].startswith("Some calls have no price"), got
    assert got[2][1] == "", got


def test_the_total_of_a_chat_from_before_prices_says_at_least(fake_acp, on_the_gateway):  # noqa: F811
    """A chat 0.0.51 saved has 40 calls and no cost: one priced reply more is not what the whole chat cost."""
    make, _, _ = fake_acp
    a = _on(make, "glm-5.3")
    a.usage = {k: v for k, v in a.usage.items() if k not in ("cost", "unpriced_calls")} | {"calls": 40}
    _turn(a, "USAGE please")
    assert a.usage["calls"] == 41 and a.usage["unpriced_calls"] == 40 and a.usage["cost"] > 0, a.usage
    _turn(a, "USAGE again")
    assert a.usage["calls"] == 42 and a.usage["unpriced_calls"] == 40, a.usage
