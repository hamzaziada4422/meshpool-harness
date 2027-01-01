"""Faults the standing hunt found, round 7: the model, the price and the last words of an agent of the person's own. Made-up
agents only; no model is called."""
from __future__ import annotations

import sys

import pytest
from test_reply_cost import GATEWAY, TOKENS, _turn, on_the_gateway  # noqa: F401
from test_ws17_acp import home  # noqa: F401

from meshpool_harness.core import usage as U

BUDDY = r'''
import json, os, sys
how = sys.argv[1]                                   # what it says about models: silent, refuses, takes, own, ends
for line in sys.stdin:
    m = json.loads(line)
    if "method" not in m:
        continue
    out = {"protocolVersion": 1, "agentInfo": {"name": "buddy"}, "agentCapabilities": {}}
    if m["method"] == "session/new":
        out = {"sessionId": "s1", **({"models": {"currentModelId": "buddy-large"}} if how == "own" else {})}
    elif m["method"] == "session/prompt":
        if how == "ends":
            print("starting\nError: quota used up for this month, key " + os.environ.get("BUDDY_KEY", ""), file=sys.stderr, flush=True)
            sys.exit(1)
        if how == "babbles":
            print("x" * 900, file=sys.stderr, flush=True)
            sys.exit(1)
        print(json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "s1", "update": {
            "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Hello."}}}}), flush=True)
        out = {"stopReason": "end_turn", "usage": {"inputTokens": 100, "outputTokens": 20, "cachedReadTokens": 40}}
    elif m["method"] == "session/set_model" and how != "takes":
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "Method not found"}}), flush=True)
        continue
    if "id" in m:
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": out}), flush=True)
'''


@pytest.fixture()
def buddy(home, on_the_gateway):  # noqa: F811
    from meshpool_harness.harnesses.acp import ACPAgent
    (home / "buddy.py").write_text(BUDDY)
    (home / "shop").mkdir()
    made = []

    def make(how, model="deepseek-v4.1-flash", events=None, **manifest):
        a = ACPAgent({"id": "buddy", "name": "Buddy", "mode": "code", "type": "acp", "command": sys.executable, "office": False,
                      "share_mcp": False, "args": [str(home / "buddy.py"), how], **manifest}, str(home / "shop"), mode="auto",
                     emit=(events.append if events is not None else None))
        a.model = model
        made.append(a)
        return a
    yield make
    for a in made:
        a.close()


@pytest.mark.parametrize("how,name", [("silent", "buddy"), ("own", "buddy-large")])
def test_an_agent_that_did_not_take_the_model_gets_neither_its_name_nor_its_price(buddy, how, name):
    a = buddy(how)
    r = _turn(a, "hello there")
    assert r["cost"] is None and r["unpriced_calls"] == 1 and "$" not in r["text"] and "deepseek" not in r["text"].lower()
    assert a.current_model() == r["model"] == name and a.model == "deepseek-v4.1-flash"     # the choice itself stays
    U.flush()
    assert [x["model"] for x in U.read_records()] == [name]


def test_an_agent_that_took_the_model_keeps_its_name_and_price(buddy):
    a = buddy("takes")
    r = _turn(a, "hello there")
    assert r["cost"] == pytest.approx(U._formula(U.price_for("deepseek-v4.1-flash"), TOKENS), abs=1e-6)
    assert a.current_model() == r["model"] == "deepseek-v4.1-flash"


@pytest.mark.parametrize("extra", [{"id": "codex"}, {"id": "opencode"}, {"id": "hermes"}, {"id": "openhands", "model_in_config": True}])
@pytest.mark.parametrize("how", ["silent", "takes"])
def test_an_agent_whose_settings_meshpool_wrote_keeps_name_and_price(buddy, extra, how):
    """Codex, OpenCode, Hermes and OpenHands are started on the chat's model, so a refused session/set_model changes nothing."""
    a = buddy(how, models="meshpool", **extra)
    r = _turn(a, "hello there")
    assert r["cost"] == pytest.approx(U._formula(U.price_for("deepseek-v4.1-flash", GATEWAY), TOKENS), abs=1e-6)
    assert a.current_model() == r["model"] == "deepseek-v4.1-flash"


@pytest.mark.parametrize("now,shown", [("meshpool/deepseek-v4.1-flash", "deepseek-v4.1-flash"), ("glm-5.3[high]", "glm-5.3"),
                                       ("deepseek-v4.1-flash[medium]", "deepseek-v4.1-flash"),
                                       ("custom:deepseek-v4.1-flash", "deepseek-v4.1-flash")])
def test_the_agents_own_spelling_of_the_model_is_not_shown(buddy, now, shown):
    a = buddy("takes")
    assert a.current_model() == "deepseek-v4.1-flash"                    # not started yet: the one it will be asked to take
    a.acp_session, a.model_now = "s1", now
    assert a.current_model() == shown
    a.model, a.model_now = "default", "opus"                             # the agent's account picks: the picker shows Default
    assert a.current_model() == "default"


def test_the_total_says_which_calls_were_estimated(home):  # noqa: F811
    from meshpool_harness.ui import workbench as W
    U.record("deepseek-v4.1-flash", None, base="https://api.deepseek.com", source="external:buddy", request_chars=400, reply_chars=80)
    U.flush()
    t = W.usage()["total"]
    assert t["est_calls"] == 1 and t["est_cost"] == pytest.approx(t["cost"]) and t["cost"] > 0
    assert "1 call" in " ".join(U.basis_lines(t)) and "estimate" in " ".join(U.basis_lines(t))
    assert {"unpublished_cache_calls", "peak_calls"} <= set(t)


def test_an_agent_that_ends_says_its_last_words_and_where_its_log_is(buddy, monkeypatch):
    from meshpool_harness import config as C
    secret = "sk-test-not-real-0123456789abcdef"
    monkeypatch.setenv("BUDDY_KEY", secret)
    events = []
    buddy("ends", events=events).send("hello there")
    said = " ".join(e["text"] for e in events if e["type"] == "error")
    log = C.runs_dir() / "harness-logs" / "buddy.log"
    assert "Error: quota used up for this month" in said and str(log) in said and log.is_file() and secret not in said, said
    events.clear()
    buddy("babbles", events=events).send("hello there")                                    # a long line stays in the log
    said = " ".join(e["text"] for e in events if e["type"] == "error")
    assert "Buddy exited. Its log is " in said and "xxx" not in said, said
