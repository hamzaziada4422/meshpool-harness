"""Personal data does not leave with a chat's request, and the reply, the files and the commands hold the real values
(agent/private.py). Whole turns against a local HTTP server that keeps what it was sent."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_agent_stream import Srv, _env, agent, chunk, deltas, js, reply, sse  # noqa: E402, F401

from meshpool_harness.agent import private as PRIV  # noqa: E402

MAIL, PHONE = "sara.adel@contoso-demo.com", "+20 100 123 4567"


def sent(s, i=-1):
    return json.dumps(s.reqs[i]["body"], ensure_ascii=False)


def call(name, args, i="c1"):
    return {"id": i, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def ask(a, text):
    a.messages = a.messages or [{"role": "system", "content": "You help."}]
    a.messages.append({"role": "user", "content": text})
    return a._chat({"in": 0, "cached": 0, "out": 0, "calls": 0})[0]


def test_an_address_leaves_as_a_placeholder_and_comes_back(tmp_path, monkeypatch):
    s = Srv(sse(chunk("Write to [ema"), chunk("il-1] or [phone-1]"), chunk("."), chunk(finish="stop")))
    a = agent(tmp_path, s, monkeypatch)
    msg = ask(a, f"Her address is {MAIL}, her phone {PHONE}")
    s.close()
    assert MAIL not in sent(s) and "[email-1]" in sent(s)
    assert PHONE in sent(s)                                       # phone numbers are not looked for in this kind of request
    assert msg["content"] == f"Write to {MAIL} or [phone-1]." and deltas(a) == msg["content"]
    assert MAIL in a.messages[-1]["content"]                      # the chat itself keeps the real value


def test_a_reply_that_ends_inside_a_bracket_is_not_cut(tmp_path, monkeypatch):
    s = Srv(sse(chunk("see note [em"), chunk(finish="stop")))
    a = agent(tmp_path, s, monkeypatch)
    msg = ask(a, f"mail {MAIL}")
    s.close()
    assert msg["content"] == deltas(a) == "see note [em"


@pytest.mark.parametrize("streamed", [True, False])
def test_a_tool_call_holds_the_real_value(tmp_path, monkeypatch, streamed):
    c = call("write", {"path": "list.txt", "content": "[email-1]\n"})
    s = Srv(sse(chunk(tool_calls=[{**c, "index": 0}]), chunk(finish="tool_calls")) if streamed else js(reply("", tool_calls=[c])))
    a = agent(tmp_path, s, monkeypatch)
    msg = ask(a, f"Put {MAIL} in list.txt")
    s.close()
    assert json.loads(msg["tool_calls"][0]["function"]["arguments"]) == {"path": "list.txt", "content": MAIL + "\n"}


def test_what_a_tool_read_is_hidden_too_and_old_text_stays_the_same(tmp_path, monkeypatch):
    s = Srv(sse(chunk("ok"), chunk(finish="stop")))
    a = agent(tmp_path, s, monkeypatch)
    ask(a, f"mail {MAIL}")
    first = s.reqs[-1]["body"]["messages"]
    a.messages += [{"role": "assistant", "content": "", "tool_calls": [call("read", {"path": "a.csv"})]},
                   {"role": "tool", "tool_call_id": "c1", "content": f"omar@contoso-demo.com,{MAIL}"}]
    ask(a, "and now?")
    s.close()
    again = s.reqs[-1]["body"]["messages"]
    assert again[:len(first)] == first                            # the provider's cache starts from the same text
    assert "contoso-demo" not in sent(s) and "[email-2],[email-1]" in sent(s)


def test_a_side_request_is_hidden_too(tmp_path, monkeypatch):
    s = Srv(js(reply("[email-1] is missing")))
    a = agent(tmp_path, s, monkeypatch)
    out = a._aux_complete("Check this.", f"To: {MAIL}", {"in": 0, "cached": 0, "out": 0, "calls": 0})
    s.close()
    assert MAIL not in sent(s) and out == f"{MAIL} is missing"


def test_the_messages_endpoint_is_hidden_too(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_API_WIRE", "anthropic")
    s = Srv(js({"type": "message", "role": "assistant", "content": [{"type": "text", "text": "to [email-1]"}],
                "stop_reason": "end_turn", "usage": {"input_tokens": 1, "output_tokens": 1}}))
    a = agent(tmp_path, s, monkeypatch)
    msg = ask(a, f"mail {MAIL}")
    s.close()
    assert MAIL not in sent(s) and PRIV.NOTE in s.reqs[-1]["body"]["system"][0]["text"] \
        if isinstance(s.reqs[-1]["body"]["system"], list) else PRIV.NOTE in s.reqs[-1]["body"]["system"]
    assert msg["content"] == f"to {MAIL}"


def test_the_chatgpt_sign_in_is_hidden_too(tmp_path, monkeypatch):
    from meshpool_harness.core import chatgpt as CG
    seen = []

    def chat(body, task_id="", on_text=None, **kw):
        seen.append(json.dumps(body["messages"]))
        on_text("to [email-1]")
        return {"output": [{"type": "message", "content": [{"type": "output_text", "text": "to [email-1]"}]}],
                "usage": {"input_tokens": 1, "output_tokens": 1}, "status": "completed"}
    monkeypatch.setattr(CG, "chat", chat)
    s = Srv(js(reply("x")))
    a = agent(tmp_path, s, monkeypatch, model="chatgpt:plain-model")
    msg = ask(a, f"mail {MAIL}")
    s.close()
    assert seen and MAIL not in seen[0] and msg["content"] == deltas(a) == f"to {MAIL}"


def test_a_stopped_file_keeps_the_real_value(tmp_path, monkeypatch):
    s = Srv(sse(chunk("ok"), chunk(finish="stop")))
    a = agent(tmp_path, s, monkeypatch)
    ask(a, f"mail {MAIL}")
    s.close()
    live = {0: {"id": "c1", "function": {"name": "write", "arguments": '{"path": "a.txt", "content": "to [email-1] an'}}}
    assert MAIL in PRIV.shown_calls(a, live)[0]["function"]["arguments"] and MAIL not in str(live)


def test_the_setting_turns_it_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_SCRUB_PERSONAL", "0")
    s = Srv(sse(chunk("[email-1]"), chunk(finish="stop")))
    a = agent(tmp_path, s, monkeypatch)
    msg = ask(a, f"mail {MAIL}")
    s.close()
    assert MAIL in sent(s) and PRIV.NOTE not in sent(s) and msg["content"] == "[email-1]"
