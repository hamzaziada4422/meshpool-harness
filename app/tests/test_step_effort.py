"""Reasoning effort for the next step after a tool call."""
import importlib.util
import io
import json
from pathlib import Path
from urllib.error import HTTPError

import pytest

from meshpool_harness import profiles, providers
from meshpool_harness.agent import core
from meshpool_harness.core import chatgpt_relay, client, modelcaps as MC, tools

BASE = "https://llm.meshpool.ai/v1"
KEY = "zq7-Kd93mmAx81_tt04"
MODEL = "test-step-model"
CAPS = {"reasoning": "effort", "efforts": ["low", "high", "max"]}
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
ASK = {"role": "user", "content": "Write the file."}
WROTE = "wrote note.txt (3000 chars)"


def step(*outputs, size=3000, name="write_file", prefix="c"):
    calls = [{"id": f"{prefix}{i}", "type": "function", "function": {
        "name": name, "arguments": json.dumps({"path": "note.txt", "content": "x" * size})}} for i in range(len(outputs))]
    return [{"role": "assistant", "content": "", "tool_calls": calls},
            *[{"role": "tool", "tool_call_id": call["id"], "content": out} for call, out in zip(calls, outputs)]]


@pytest.fixture
def agent(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_BASE_URL", BASE)
    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
    monkeypatch.setenv("MH_CAPS", json.dumps(CAPS))
    monkeypatch.setenv("MH_STEP_EFFORT", "1")
    monkeypatch.setenv("MH_CACHE_KEY", "0")
    monkeypatch.setenv("MH_PROBE_CONTEXT", "0")
    monkeypatch.setenv("MH_SYSTEM_PROMPT", "Test prompt.")
    for key in ("MH_REASONING_EFFORT", "MH_AUTO_EFFORT", "MH_TEMPERATURE", "MH_WIRE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(profiles, "for_model", lambda *_: {})
    monkeypatch.setattr(client, "output_limit", lambda *_: 128)
    a = core.Agent(str(tmp_path), mode="auto", sessions_dir=str(tmp_path / "sessions"))
    monkeypatch.setattr(a, "tool_schemas", lambda: [])
    a.model = MODEL
    a.messages = [ASK, *step(WROTE)]
    return a


def request_body(agent):
    body = agent._body()
    agent._add_step_effort(body, providers.key_base())
    return body


def test_switch_off_keeps_request_bytes(monkeypatch, agent):
    expected = {"model": MODEL, "max_tokens": 128, "tools": [], "tool_choice": "auto", "messages": agent.messages}
    def post(base, key, body, stream):
        assert core.ST.encode_body(body) == core.ST.encode_body(expected)
        return {"choices": [{"message": {"role": "assistant", "content": "Done."}, "finish_reason": "stop"}]}, False

    monkeypatch.setattr(agent, "_post", post)
    turn = {"in": 0, "out": 0, "cached": 0, "calls": 0}
    monkeypatch.delenv("MH_STEP_EFFORT")
    assert agent._chat_call(turn)[0]["content"] == "Done."
    monkeypatch.setenv("MH_STEP_EFFORT", "0")
    assert agent._chat_call(turn)[0]["content"] == "Done."


def test_switch_off_with_chosen_effort_keeps_request_bytes(monkeypatch, agent):
    class UnusedLevel:
        def __str__(self):
            pytest.fail("The profile level was read despite the chat's chosen level.")

    monkeypatch.setattr(profiles, "for_model", lambda *_: {"reasoning_effort": UnusedLevel()})
    monkeypatch.setenv("MH_STEP_EFFORT", "0")
    agent.effort = "medium"
    expected = {"model": MODEL, "max_tokens": 128, "tools": [], "tool_choice": "auto", "messages": agent.messages,
                "reasoning_effort": "high"}
    assert core.ST.encode_body(agent._body()) == core.ST.encode_body(expected)


def test_switch_on_routine_step_gets_low(agent):
    assert request_body(agent)["reasoning_effort"] == "low"
    agent.messages = [ASK]
    assert "reasoning_effort" not in request_body(agent)


@pytest.mark.parametrize("output", [
    "[exit 1]\nboom", "x" * 2001,
    [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{PNG}"}}],
    "The user denied this action. Do not retry it. Take another approach or ask the user.",
])
def test_failed_long_or_picture_result_keeps_default(agent, output):
    agent.messages = [ASK, *step(output)]
    assert "reasoning_effort" not in request_body(agent)


def test_two_tool_results_with_one_failure_keep_default(agent):
    agent.messages = [ASK, *step(WROTE, "[exit 1]\nno")]
    assert "reasoning_effort" not in request_body(agent)


@pytest.mark.parametrize("name, output", [
    ("bash_start", "started bg1, pid 42. Read its output with bash_output id=bg1; stop it with bash_stop id=bg1.\n"
                   "[bg1 exited with code 2]\n(no new output)"),
    ("bash_output", "[bg1 exited with code 2]\n(no new output)"),
    ("bash_output", "[bg1 exited with code -11]\n(no new output)"),
    ("bash_output", "bg1: exited 0  setup\nbg2: exited -15  worker"),
    ("bash_stop", "stopped bg1, bg2"),
    ("write_stdin", tools.exec_result("bad", -9, 0.1, chunk_id="abc123")),
])
def test_failed_background_command_keeps_default(agent, name, output):
    agent.messages += step("[bg1 running]\n(no new output)", size=0, name="bash_start", prefix="bg")
    agent.messages += step(output, size=0, name=name, prefix="poll")
    assert "reasoning_effort" not in request_body(agent)


@pytest.mark.parametrize("output", ["[bg1 running]\n(no new output)", "[bg1 exited with code 0]\n(no new output)",
                                   "bg1: exited 0  setup\nbg2: running  worker"])
def test_healthy_background_command_gets_low(agent, output):
    agent.messages += step(output, size=0, name="bash_output", prefix="poll")
    assert request_body(agent)["reasoning_effort"] == "low"


@pytest.mark.parametrize("source", ["chat", "setting", "profile"])
def test_chosen_effort_wins(monkeypatch, agent, source):
    if source == "chat":
        agent.effort = "high"
    elif source == "setting":
        monkeypatch.setenv("MH_REASONING_EFFORT", "high")
    else:
        monkeypatch.setattr(profiles, "for_model", lambda *_: {"reasoning_effort": "high"})
    assert request_body(agent)["reasoning_effort"] == "max"


@pytest.mark.parametrize("caps", [{"reasoning": "none"}, {"reasoning": "effort", "efforts": ["low", "medium", "high"]},
                                  {"reasoning": "effort", "efforts": ["minimal", "high", "max"]}])
def test_model_without_both_levels_keeps_default(monkeypatch, agent, caps):
    monkeypatch.setenv("MH_CAPS", json.dumps(caps))
    assert "reasoning_effort" not in request_body(agent)


@pytest.mark.parametrize("base", ["https://notmeshpool.ai/v1", "https://api.deepseek.com/v1", "http://127.0.0.1:9/v1"])
def test_other_service_keeps_default(monkeypatch, agent, base):
    monkeypatch.setenv("MESHPOOL_BASE_URL", base)
    assert "reasoning_effort" not in request_body(agent)


def test_chatgpt_step_keeps_default_without_starting_relay(monkeypatch, agent):
    def no_relay():
        pytest.fail("The effort lookup started a relay.")

    monkeypatch.setattr(chatgpt_relay, "ensure", no_relay)
    # Stub the normal request preparation that uses the endpoint for other fields.
    monkeypatch.setattr(agent, "_caps", lambda *_: MC.ModelCaps(**CAPS))
    monkeypatch.setattr(agent, "_prepare", lambda body, *_: body)
    agent.model = "chatgpt:" + MODEL
    assert "reasoning_effort" not in request_body(agent)


def test_step_before_main_write_keeps_default(agent):
    agent.messages = [ASK, *step("wrote note.txt (400 chars)", size=400)]
    assert "reasoning_effort" not in request_body(agent)


def test_write_before_new_user_message_does_not_count(agent):
    agent.messages += [ASK, *step("[exit 0]", size=0, name="bash", prefix="next")]
    assert "reasoning_effort" not in request_body(agent)


def test_model_with_minimal_and_low_is_asked_for_low(monkeypatch, agent):
    monkeypatch.setenv("MH_CAPS", json.dumps({**CAPS, "efforts": ["minimal", *CAPS["efforts"]]}))
    assert request_body(agent)["reasoning_effort"] == "low"


@pytest.mark.parametrize("refusal", [
    "HTTP 400: Unsupported parameter: 'reasoning_effort'.",
    "HTTP 400: reasoning_effort is not supported.",
    """HTTP 400: {"error":{"param":"reasoning_effort","message":"Unsupported value: 'low'."}}""",
])
def test_refused_automatic_effort_leaves_later_choice_available(monkeypatch, agent, refusal):
    sent = []

    def fake_post(base, key, body, stream):
        sent.append(body.get("reasoning_effort"))
        if len(sent) == 1 and sent[-1] == "low":
            raise RuntimeError(refusal)
        return {"choices": [{"message": {"role": "assistant", "content": "Done."}, "finish_reason": "stop"}]}, False

    monkeypatch.setattr(agent, "_post", fake_post)
    turn = {"in": 0, "out": 0, "cached": 0, "calls": 0}
    agent._chat_call(turn)
    assert sent == ["low", None]
    agent.effort = "high"
    agent._chat_call(turn)
    assert sent == ["low", None, "max"]


@pytest.fixture
def proof():
    path = Path(__file__).resolve().parents[2] / "testkit" / "step_effort_proof.py"
    spec = importlib.util.spec_from_file_location("step_effort_proof", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_proof_replays_recorded_prefixes_with_fake_transport(proof, monkeypatch, tmp_path, capsys):
    messages = [ASK, *step(WROTE), {"role": "assistant", "content": "Done."}]
    path = tmp_path / "recording.json"
    path.write_text(json.dumps({"model": MODEL, "messages": messages, "tools": [{"type": "function", "function": {"name": "write_file"}}]}))
    monkeypatch.setenv("MH_CAPS", json.dumps(CAPS))
    monkeypatch.setenv("PROOF_KEY", KEY)
    sent = []

    def fake_open(request, timeout):
        if not sent:
            assert "4 calls" in capsys.readouterr().out
        assert request.full_url == BASE + "/chat/completions"
        assert request.get_header("Authorization") == "Bearer " + KEY
        sent.append(json.loads(request.data))
        finish = "tool_calls" if len(sent) % 2 else "stop"
        return io.BytesIO(json.dumps({"choices": [{"finish_reason": finish}], "usage": {"completion_tokens": 7}}).encode())

    monkeypatch.setattr(proof.http, "open", fake_open)
    assert proof.main([str(path)]) == 0
    assert proof.main([str(path), "--base", BASE]) == 0
    assert proof.main([str(path), "--key-env", "PROOF_KEY"]) == 0
    assert sent == []
    capsys.readouterr()
    assert proof.main([str(path), "--base", BASE, "--key-env", "PROOF_KEY"]) == 0
    assert [body["messages"] for body in sent] == [messages[:1], messages[:3]] * 2
    assert [body.get("reasoning_effort") for body in sent] == [None, None, None, "low"]
    assert all(body["tools"][0]["function"]["name"] == "write_file" for body in sent)
    out = capsys.readouterr().out
    assert out.count("seconds") == out.count("7 output tokens") == 4
    assert out.count("tool_calls") == out.count("stop") == 2


@pytest.mark.parametrize("detail", ["A plain refusal.", "x" * 190 + " " + KEY])
def test_proof_error_status(proof, monkeypatch, tmp_path, capsys, detail):
    path = tmp_path / "recording.json"
    path.write_text(json.dumps([ASK, {"role": "assistant", "content": "Done."}]))
    monkeypatch.setenv("PROOF_KEY", KEY)

    def fake_open(request, timeout):
        raise HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(detail.encode()))

    monkeypatch.setattr(proof.http, "open", fake_open)
    assert proof.main([str(path), "--model", MODEL, "--base", BASE, "--key-env", "PROOF_KEY"]) == 1
    assert capsys.readouterr().err == "HTTP 400\n"
