"""Audit of 0.0.23, the parts below the page: meshpool's own models priced and named (N3), saved vs list (U6), the
key's own spend per day (N3), meshpool's notes lowercase, sent as system messages where the wire takes them and never
shown when a model quotes them (N5), lowercase leftovers (U1), the Mac menus (N7), broken skills named (N8), the
balance after the key check (U4). Local servers only; nothing reaches a real model."""
from __future__ import annotations

import json
import re
import sys
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from meshpool_harness.core import compat as CP
from meshpool_harness.core import modelcaps as MC
from meshpool_harness.core import usage as U

GW_BASE = "https://llm.meshpool.ai/v1"
REPO = Path(__file__).resolve().parents[2]


def _n(i, o, cached=0):
    return U.normalize({"prompt_tokens": i, "completion_tokens": o, "prompt_tokens_details": {"cached_tokens": cached}})


# ================================================================================================================ N3
@pytest.mark.parametrize("model,pin,pout", [("meshpool-fast", 0.056, 0.28), ("meshpool-balanced", 0.616, 1.96),
                                            ("meshpool-max", 0.644, 2.00), ("gpt-6.1-terra", 0.90, 4.50),
                                            ("claude-sonnet-5.5", 1.80, 9.00), ("deepseek-v4.1-flash", 0.27, 1.08)])
def test_meshpool_models_are_priced_from_the_rate_card(model, pin, pout):
    """N3: a chat on meshpool-fast had cost None and "cost not known (unpriced model)": the routers had no price."""
    p = U.price_for(model, GW_BASE)
    assert (p["in"], p["out"]) == (pytest.approx(pin), pytest.approx(pout)), p
    cost, _src = U.cost_of(model, _n(3227, 25), GW_BASE)
    assert cost == pytest.approx((3227 * pin + 25 * pout) / 1e6)


def test_the_routers_are_priced_even_without_the_gateway_address():
    """An outside agent (Pi, Hermes) records the call without the address: meshpool-fast is still priced."""
    assert U.cost_of("meshpool-fast", _n(1000, 100))[0] == pytest.approx((1000 * 0.056 + 100 * 0.28) / 1e6)


def test_a_chat_on_meshpool_fast_has_a_cost_in_the_receipt_and_the_day():
    rec = U.record("meshpool-fast", {"prompt_tokens": 3227, "completion_tokens": 25}, base=GW_BASE, source="chat")
    assert rec["cost"] is not None and rec["cost"] > 0
    U.flush()
    from meshpool_harness.ui import account_api as SV
    today = SV.today_spend()
    assert today["calls"] == 1 and today["unpriced_calls"] == 0 and today["cost"] > 0, today


def test_display_names_for_the_gateway_catalog():
    """N3: all 17 gateway models came back with name == id."""
    assert MC.display_name("meshpool-fast") == "meshpool fast"
    assert MC.display_name("meshpool-max") == "meshpool max"
    assert MC.display_name("deepseek-v4.1-flash") == "DeepSeek V4.1 Flash"
    assert MC.display_name("claude-sonnet-5.5") == "Claude Sonnet 5.5"
    assert MC.display_name("gpt-6.1-terra") == "GPT 6.1 Terra"
    assert MC.display_name("some-new-model") == ""
    gateway = ["meshpool-fast", "meshpool-balanced", "meshpool-max", "kimi-k3", "gpt-5.6-terra", "gpt-5.6-luna",
               "gpt-oss-120b", "glm-5.3", "glm-4.7", "deepseek-v4-flash", "gpt-image-2", "deepseek-v4.1-flash",
               "gpt-6.1-terra", "gpt-6-luna", "claude-sonnet-5.5", "claude-haiku-5.5", "grok-4.7"]
    assert all(MC.display_name(m) and "—" not in MC.display_name(m) for m in gateway)
    rate = json.loads((REPO / "app" / "defaults" / "prices.json").read_text())["hosts"]["llm.meshpool.ai"]
    assert all(m in rate for m in gateway if m != "gpt-image-2")          # every chat model of the catalog is priced


class _Models(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        data = json.dumps({"object": "list", "data": [
            {"id": m, "object": "model", "created": 1, "owned_by": "meshpool", "max_input_tokens": 128000}
            for m in ("meshpool-fast", "gpt-6.1-terra", "mystery-1")]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def test_the_model_list_carries_the_names(monkeypatch, tmp_path):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Models)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "none.config"))
        monkeypatch.setenv("MESHPOOL_API_KEY", "sk-test-1234567890")
        monkeypatch.setenv("MESHPOOL_BASE_URL", f"http://127.0.0.1:{srv.server_address[1]}/v1")
        from meshpool_harness.ui import workbench as W
        W._MODELS.update(t=0, key="", rows=[])
        rows = {r["id"]: r for r in W.models(refresh=True)["models"]}
    finally:
        srv.shutdown()
        srv.server_close()
    assert rows["meshpool-fast"]["name"] == rows["meshpool-fast"]["display"] == "meshpool fast"
    assert rows["gpt-6.1-terra"]["display"] == "GPT 6.1 Terra" and rows["gpt-6.1-terra"]["context"] == 128000
    assert rows["mystery-1"]["name"] == "mystery-1" and "display" not in rows["mystery-1"]


# ---------------------------------------------------------------------------------------------- key spend per day
def test_key_spend_header_is_read_and_kept_on_the_record():
    assert U.key_spend_of({"x-litellm-key-spend": "88.66032164820007"}) == pytest.approx(88.66032164820007)
    assert U.key_spend_of({}) is None and U.key_spend_of(None) is None and U.key_spend_of({"x-litellm-key-spend": "None"}) is None
    resp = {"choices": [], "_key_spend": 12.5}
    extra = U.key_spend_extra(resp, "sk-secret-key-123")
    assert "_key_spend" not in resp and extra["key_spend"] == 12.5
    assert extra["key_id"] and "secret" not in extra["key_id"] and len(extra["key_id"]) == 10
    assert U.key_spend_extra({"choices": []}, "k") is None


def test_the_days_key_cost_is_the_growth_of_the_keys_total_and_ignores_a_stale_replica():
    """The gateway's total lags and two replicas can disagree (measured: a later call carried a lower total). A day's
    key cost is how far the highest total grew; a lower reading never subtracts."""
    day1 = time.mktime((2026, 11, 29, 12, 0, 0, 0, 0, -1))
    day2 = time.mktime((2026, 11, 30, 12, 0, 0, 0, 0, -1))
    recs = [{"ts": day1, "key_id": "a", "key_spend": 10.0}, {"ts": day1 + 60, "key_id": "a", "key_spend": 10.5},
            {"ts": day2, "key_id": "a", "key_spend": 10.4},          # a stale replica: lower than the day before
            {"ts": day2 + 60, "key_id": "a", "key_spend": 11.25},
            {"ts": day2 + 90, "key_id": "b", "key_spend": 3.0}, {"ts": day2 + 99, "key_id": "b", "key_spend": 3.5}]
    got = U.key_cost_by_day(recs)
    assert got["2026-11-29"] == pytest.approx(0.5)
    assert got["2026-11-30"] == pytest.approx(0.75 + 0.5)            # key a from 10.5 to 11.25, key b 3.0 to 3.5


class _Chat(BaseHTTPRequestHandler):
    spend = [5.0]

    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        data = json.dumps({"id": "x", "choices": [{"index": 0, "finish_reason": "stop",
                                                   "message": {"role": "assistant", "content": "Done."}}],
                           "usage": {"prompt_tokens": 100, "completion_tokens": 10}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Litellm-Key-Spend", str(self.spend[0]))
        self.end_headers()
        self.wfile.write(data)
        self.spend[0] += 0.01


def test_an_agent_call_records_the_keys_spend_and_the_day_shows_it(monkeypatch, tmp_path):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Chat)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "none.config"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-test-secret-12345678")
    monkeypatch.setenv("MESHPOOL_BASE_URL", f"http://127.0.0.1:{srv.server_address[1]}/v1")
    monkeypatch.setenv("MH_STREAM", "0")
    monkeypatch.setenv("MH_ENDPOINT_PRICES", "0")
    from meshpool_harness.agent.core import Agent
    try:
        a = Agent(str(tmp_path), mode="auto", profile="work")
        a.model = "meshpool-fast"
        a.send("hello")
        a.send("again")
    finally:
        srv.shutdown()
        srv.server_close()
    U.flush()
    recs = [r for r in U.read_records() if r.get("source") == "chat"]
    assert len(recs) >= 2 and all(r.get("key_spend") is not None and r.get("key_id") for r in recs), recs
    assert all(r["cost"] is not None for r in recs)                  # priced from the table, not from the header
    from meshpool_harness.ui import account_api as SV
    day = SV.usage_by_day(3)[0]
    assert day["key_cost"] == pytest.approx(0.01 * (len(recs) - 1), abs=1e-9), day
    assert day["cost"] > 0 and day["unpriced_calls"] == 0


# ================================================================================================================ U6
def test_saved_vs_list_only_where_the_list_price_is_known():
    """U6: what a call would have cost more at the lab's list price. None for meshpool's own routers (no lab list
    price) and for a model with no list price; negative when the gateway's price is above the list price."""
    sv = U.saved_vs_list("claude-sonnet-5.5", _n(1_000_000, 100_000), GW_BASE)
    assert sv == pytest.approx((2.0 - 1.8) + 0.1 * (10 - 9))
    assert U.saved_vs_list("meshpool-fast", _n(1000, 10), GW_BASE) is None
    assert U.saved_vs_list("gpt-6.1-terra", _n(1000, 10), GW_BASE) is None   # no published list price: none guessed
    assert U.saved_vs_list("deepseek-v4.1-flash", _n(1000, 10), GW_BASE) < 0
    # M11: the same buckets on both sides. List: 1000 cached at $0.10 + 10 out at $10 = 2e-4. Gateway: its card has no
    # cache price, so the 1000 cached tokens count at its $1.80 input rate: 1.8e-3 + 10 out at $9 = 1.89e-3.
    assert U.saved_vs_list("claude-sonnet-5.5", _n(1000, 10, cached=1000), GW_BASE) == pytest.approx(2e-4 - 1.89e-3)
    assert U.saved_vs_list("claude-sonnet-5.5", _n(1000, 10)) == 0              # billed at list: nothing saved


def test_saved_adds_up_in_the_usage_totals():
    U.record("claude-sonnet-5.5", {"prompt_tokens": 1_000_000, "completion_tokens": 0}, base=GW_BASE, source="chat")
    U.record("meshpool-fast", {"prompt_tokens": 1000, "completion_tokens": 10}, base=GW_BASE, source="chat")
    U.flush()
    from meshpool_harness.ui import workbench as W
    t = W.usage()["total"]
    assert t["saved"] == pytest.approx(0.2) and t["list_calls"] == 1, t


# ================================================================================================================ N5
def test_meshpool_notes_are_lowercase():
    from meshpool_harness.agent import core as K
    from meshpool_harness.agent import mcp_assist as MA
    from meshpool_harness.core import textcalls as TC
    for note in (K.ACT_NUDGE, K.FAILED_STEPS_NUDGE, K.UNCHECKED_NUDGE, K.FILE_NUDGE, TC.MALFORMED_NUDGE,
                 MA.FAIL_HINT.strip(), K.RESUME_NOTE.strip("\n​")):
        assert note.startswith("[meshpool] "), note[:40]
    src = "\n".join(p.read_text(encoding="utf-8") for p in (REPO / "app" / "meshpool_harness").rglob("*.py"))
    made = [m.group(0) for m in re.finditer(r'(?<![(, ])"[^"\n]{0,4}\[Meshpool\] [A-Z]', src)]
    assert made == [], made[:5]                      # only readers of older chats still name the capitalized form


def test_notes_go_as_system_messages_to_models_that_take_them():
    """N5: the notes were user messages, so a model could answer them as if the user had said them."""
    msgs = [{"role": "system", "content": "You are meshpool."}, {"role": "user", "content": "make it"},
            {"role": "assistant", "content": "Done."},
            {"role": "user", "content": "[meshpool] Every tool call in this turn failed."}]
    gpt = MC.resolve(GW_BASE, "gpt-6.1-terra")
    assert gpt.late_system
    out = CP.prepare({"model": "gpt-6.1-terra", "messages": msgs}, gpt, GW_BASE)["messages"]
    assert [m["role"] for m in out] == ["system", "user", "assistant", "system"]
    assert out[-1]["content"].startswith("[meshpool] Every tool call")
    for model, base in (("deepseek-v4.1-flash", GW_BASE), ("claude-sonnet-5.5", GW_BASE), ("gpt-oss-120b", GW_BASE),
                        ("gpt-6.1-terra", "http://127.0.0.1:11434/v1")):
        caps = MC.resolve(base, model)
        out = CP.prepare({"model": model, "messages": msgs}, caps, base)["messages"]
        assert [m["role"] for m in out] == ["system", "user", "assistant", "user"], (model, base)
    assert msgs[-1]["role"] == "user"                                   # the chat's own history is untouched


def test_a_note_mid_conversation_is_a_developer_item_on_the_chatgpt_wire():
    from meshpool_harness.core import chatgpt as CG
    req = CG.to_request({"messages": [{"role": "system", "content": "rules"}, {"role": "user", "content": "hi"},
                                      {"role": "assistant", "content": "ok"},
                                      {"role": "system", "content": "[meshpool] note"}]}, "gpt-6.1-sol")
    assert req["instructions"] == "rules"
    assert req["input"][-1] == {"type": "message", "role": "developer", "content": "[meshpool] note"}


def test_an_anthropic_wire_keeps_a_late_note_in_place():
    from meshpool_harness.core import anthropic_wire as AW
    out = AW.to_request({"model": "m", "messages": [{"role": "system", "content": "rules"},
                                                    {"role": "user", "content": "hi"},
                                                    {"role": "assistant", "content": "ok"},
                                                    {"role": "system", "content": "[meshpool] note"}]})
    assert out["system"][0]["text"] == "rules"
    assert out["messages"][-1]["role"] == "user" and "[meshpool] note" in json.dumps(out["messages"][-1])


def test_an_echoed_note_is_stripped_from_the_reply():
    from meshpool_harness import assistant as AS
    reply = ("Here is the fix.\n\n[Meshpool] Every tool call in this turn failed (see the errors above), but your "
             "reply says\nthe work is done.\n\nAll done.\n\n```\n[meshpool] a log line\n```")
    assert AS.strip_notes(reply) == "Here is the fix.\n\nAll done.\n\n```\n[meshpool] a log line\n```"
    assert AS.strip_notes("No notes here.") == "No notes here."
    assert AS.strip_notes("> [meshpool] Your last message was a command\n\nOk.") == "Ok."


def test_the_chat_never_shows_or_saves_an_echoed_note(monkeypatch):
    from meshpool_harness.ui import agent_api as A
    got = []

    class S(A.Session):
        def __init__(self):
            self.listeners, self.events, self.lock = [got.append], [], threading.RLock()
    s = S()
    try:
        s.emit({"type": "assistant", "text": "Done.\n\n[meshpool] Every tool call in this turn failed."})
    except Exception:  # noqa: BLE001 - later bookkeeping a bare session lacks
        pass
    shown = [e for e in got + s.events if e.get("type") == "assistant"]
    assert shown and all(e["text"] == "Done." for e in shown), shown


def test_older_capitalized_notes_are_still_recognised():
    from meshpool_harness.agent.core import _image_in_newest_ask
    assert CP.is_note({"role": "user", "content": "​[Meshpool] old note"})
    assert _image_in_newest_ask([{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "x"}}]},
                                 {"role": "user", "content": "[Meshpool] old note"}]) is True


# ================================================================================================================ U1
def test_lowercase_leftovers():
    notes = (REPO / "packaging" / "release-notes.md").read_text(encoding="utf-8")
    assert "Meshpool API key" not in notes and "meshpool account" in notes
    assert "Meshpool.dmg" in notes                                     # the download names stay: the updater finds them
    rel = (REPO / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert '--title "Meshpool' not in rel and '--title "meshpool $VER beta"' in rel
    third = (REPO / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "Meshpool desktop bundles" not in third and "meshpool desktop bundles" in third


def test_the_outputs_folder_of_older_versions_is_still_recognised():
    from meshpool_harness.ui import workbench as W
    assert W.is_build_file("Meshpool outputs/job/qa.json") and W.is_build_file("meshpool outputs/job/qa.json")
    assert not W.is_build_file("meshpool outputs/job/deck.pptx")


# ================================================================================================================ N7
def test_the_mac_menu_bar_gets_window_and_help_menus(monkeypatch):
    """N7: the menu bar had only meshpool, Edit and View."""
    calls = []

    class Menu:
        def __init__(self, title, items):
            self.title, self.items = title, items

    class MenuAction:
        def __init__(self, title, function):
            self.title, self.function = title, function

    class MenuSeparator:
        pass
    menu_mod = types.SimpleNamespace(Menu=Menu, MenuAction=MenuAction, MenuSeparator=MenuSeparator)
    fake = types.SimpleNamespace(settings={}, screens=[], menu=menu_mod,
                                 create_window=lambda *a, **k: types.SimpleNamespace(minimize=lambda: calls.append("min"),
                                                                                    run_js=calls.append),
                                 start=lambda **kw: calls.append(("start", kw)))
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setitem(sys.modules, "webview.menu", menu_mod)
    monkeypatch.setattr(sys, "platform", "darwin")
    from meshpool_harness.ui import desktop as D
    monkeypatch.setattr(D, "_prefers_dark", lambda: False)
    assert D._native_window("http://127.0.0.1:1/")
    kw = next(c[1] for c in calls if isinstance(c, tuple))
    menus = {m.title: [None if isinstance(i, MenuSeparator) else i.title for i in m.items] for m in kw["menu"]}
    assert menus == {"Window": ["Minimize", "Zoom", None, "Bring All to Front"],
                     "Help": ["Copy diagnostics", "Setup guide"]}
    act = {i.title: i.function for m in kw["menu"] for i in m.items if isinstance(i, MenuAction)}
    act["Minimize"]()
    act["Copy diagnostics"]()
    assert calls[-2:] == ["min", "typeof showDiagnostics === 'function' && void showDiagnostics()"]
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    act["Setup guide"]()
    assert opened == [D.SETUP_GUIDE]


# ================================================================================================================ N8
def test_a_skill_whose_yaml_is_broken_is_named_even_when_it_is_used():
    """N8: a SKILL.md whose front matter is not valid YAML but has a description line was used and never mentioned."""
    from meshpool_harness import config as C
    from meshpool_harness import skills as SK
    for name, text in (("good", "---\nname: good\ndescription: Works.\n---\nbody\n"),
                       ("half", "---\nname: half\ndescription: [unclosed\n---\nbody\n"),
                       ("broken", "---\nname: broken\n  bad: : x\n---\nbody\n")):
        (C.home() / "skills" / name).mkdir(parents=True, exist_ok=True)
        (C.home() / "skills" / name / "SKILL.md").write_text(text)
    v = SK.view()
    pb = {p["name"]: p for p in v["problems"]}
    assert set(pb) == {"half", "broken"} and pb["half"]["loaded"] and not pb["broken"]["loaded"], v["problems"]
    assert "half" in {s["id"] for s in v["skills"]} and "yaml_error" not in json.dumps(v["skills"])
    (C.home() / "skills" / "half" / "SKILL.md").write_text("---\nname: half\ndescription: Fixed.\n---\nbody\n")
    assert {p["name"] for p in SK.view()["problems"]} == {"broken"}


# ================================================================================================================ U4
def test_the_key_check_reports_what_the_key_has_spent(monkeypatch):
    from meshpool_harness import provider_setup as PS
    from meshpool_harness.ui import server as SV

    def fake_test(vals, fresh=False):
        PS._note_spend({"x-litellm-key-spend": "33.6471", "x-litellm-key-max-budget": "None"})
        return {"ok": True, "detail": "connected", "wire": "openai", "kind": "generic"}
    monkeypatch.setattr(SV, "_meshpool_key_list", lambda base, key: None)     # no free list here: the chat check decides
    monkeypatch.setattr(SV, "test_connection", fake_test)
    r = SV.onboard({"provider": "meshpool", "key": "sk-mp-1234567890"})
    assert r["ok"] and r["spend"] == {"spent": 33.6471, "budget": None}, r


def test_a_key_with_no_credit_is_told_where_to_add_it(monkeypatch):
    from meshpool_harness.core import endpoint as EP
    from meshpool_harness.ui import server as SV
    monkeypatch.setattr(SV, "_meshpool_key_list", lambda base, key: None)     # no free list here: the chat check decides
    monkeypatch.setattr(SV, "test_connection", lambda vals, fresh=False: {"ok": False, "status": 402, "detail": "x"})
    assert SV.onboard({"provider": "meshpool", "key": "sk-mp-1"})["no_credit"] is True
    monkeypatch.setattr(SV, "test_connection", lambda vals, fresh=False: {
        "ok": False, "status": 400, "detail": "Budget has been exceeded! Current cost: 5, Max budget: 5"})
    assert SV.onboard({"provider": "meshpool", "key": "sk-mp-1"})["no_credit"] is True
    monkeypatch.setattr(SV, "test_connection", lambda vals, fresh=False: {"ok": False, "status": 429, "detail": "Busy"})
    assert SV.onboard({"provider": "meshpool", "key": "sk-mp-1"})["no_credit"] is False
    msg = EP.explain(402, {"error": {"message": "insufficient credit"}}, kind="generic", host="llm.meshpool.ai")
    assert "meshpool.ai/auth/signin" in msg
    assert "meshpool.ai" not in EP.explain(402, {}, kind="generic", host="api.example.com")
