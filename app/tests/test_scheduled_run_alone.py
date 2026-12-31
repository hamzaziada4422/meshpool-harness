"""A scheduled run on an economy model that makes a deck while every web search rests, and nobody is there: it ends by itself,
the chat says that search rested, and nothing is asked. The models and their prices are made up."""
import json

import pytest
from test_build_model import A, prices  # noqa: F401
from test_web_store import engines  # noqa: F401
from test_ws09_turns import mk, wait_for

from meshpool_harness import config as C
from meshpool_harness.agent.core import Agent


@pytest.mark.parametrize("text,search", [("Make a deck on the coffee market, 6 slides", "coffee market size 2026"),
                                         ("Build a DCF model for Falcon Foods in Excel", "falcon foods annual report"),
                                         ("اعمل عرض تقديمي عن سوق القهوة", "سوق القهوة 2026")])
def test_a_scheduled_run_with_a_cheap_model_and_no_search_ends_and_says_so(A, prices, engines, monkeypatch, text, search):  # noqa: F811
    for n in ("_exa", "_you", "_tavily_keyless", "_context", "_ddgs", "_bing", "_yahoo", "_brave_html", "_ddg", "_mwmbl"):
        engines(n, exc="HTTP 429 too many requests")
    left = [search, search + " figures"]

    def post(self, base, key, body, stream, tok=None):
        m = {"role": "assistant", "content": "The searches gave nothing, so this uses only what you sent."}
        if left and body.get("tools"):
            m = {"role": "assistant", "content": "", "tool_calls": [{"id": f"c{len(left)}", "type": "function", "function": {
                "name": "web_search", "arguments": json.dumps({"query": left.pop(0)})}}]}
        return {"choices": [{"message": m, "finish_reason": "tool_calls" if m.get("tool_calls") else "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 2}}, False
    monkeypatch.setattr(Agent, "_post", post)
    C.write({"MESHPOOL_API_KEY": "mk-123456789", "MESHPOOL_BASE_URL": "http://127.0.0.1:9/v1", "MH_MODEL": "tin-lite", "MH_BUILD_MODEL": ""})
    s = mk(A)
    s.set_mode("bypass")
    s.scheduled, s._system_send = {"id": "t1"}, True
    s.send(text)
    wait_for(lambda: s.state == "idle" and any(e["type"] == "turn_end" for e in s.events), 60, "the turn")
    kinds = [e["type"] for e in s.events]
    assert not left and kinds.count("search_rest") == 1
    assert not {"stronger_model", "question", "approval"} & set(kinds), kinds
    assert "only what you sent" in json.dumps(s.events)
