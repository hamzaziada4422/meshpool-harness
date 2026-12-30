"""Routine effort with recorded tool results and fake model replies."""
import io
import json
from urllib.error import HTTPError

import pytest

from meshpool_harness.agent import compaction
from meshpool_harness.core import client, modelcaps as MC, tools
from test_step_effort import ASK, BASE, MODEL, agent, proof  # noqa: F401

WRITE = {"path": "note.txt", "content": "x" * 3000}
DONE = {"choices": [{"message": {"role": "assistant", "content": "Done."}, "finish_reason": "stop"}]}
TURN = {"in": 0, "out": 0, "cached": 0, "calls": 0}


def call(name, args, result=None, *, cid="write"):
    step = [client.tool_call(name, args, cid)]
    if result is not None:
        step.append({"role": "tool", "tool_call_id": cid, "content": result})
    return step


def capture(monkeypatch, agent, reject=None):
    sent = []

    def post(base, key, body, stream):
        sent.append((base, body.get("reasoning_effort")))
        if len(sent) == 1 and reject:
            reject()
        return DONE, False

    monkeypatch.setattr(agent, "_post", post)
    return sent


def test_proof_http_error_prints_status_only(proof, monkeypatch, tmp_path, capsys):
    path = tmp_path / "recording.json"
    path.write_text(json.dumps([ASK, {"role": "assistant", "content": "Done."}]))
    monkeypatch.setenv("PROOF_KEY", "tiny")

    def open_request(request, timeout):
        echoed = {"message": json.loads(request.data)["messages"][0]["content"],
                  "authorization": request.get_header("Authorization")}
        raise HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(json.dumps(echoed).encode()))

    monkeypatch.setattr(proof.http, "open", open_request)
    assert proof.main([str(path), "--model", MODEL, "--base", BASE, "--key-env", "PROOF_KEY"]) == 1
    out = capsys.readouterr()
    assert out.err == "HTTP 400\n"
    assert "tiny" not in out.out and ASK["content"] not in out.out


@pytest.mark.parametrize("error", [
    'HTTP 422: {"detail":[{"type":"literal_error","loc":["body","reasoning_effort"],"msg":"Input should be high or max"}]}',
    "HTTP 400: For reasoning_effort use 'high' instead of 'low'.",
])
def test_automatic_rejection_retries_before_other_rules(monkeypatch, agent, error):
    def reject():
        raise RuntimeError(error)

    agent.messages = [ASK, *call("write_file", WRITE, "wrote note.txt (3000 chars)")]
    sent = capture(monkeypatch, agent, reject)
    agent._chat_call(TURN.copy())
    agent._chat_call(TURN.copy())
    assert sent == [(BASE, "low"), (BASE, None), (BASE, None)]
    assert not MC.resolve(BASE, "other-model").step_effort_refused
    assert not MC.resolve("https://other.meshpool.ai/v1", MODEL).step_effort_refused
    assert not MC.resolve(BASE.removesuffix("/v1") + "/v2", MODEL).step_effort_refused
    agent.effort = "high"
    agent._chat_call(TURN.copy())
    assert sent[-1] == (BASE, "max")


def test_retry_checks_the_address_receiving_it(monkeypatch, agent):
    other = "https://api.deepseek.com/v1"
    monkeypatch.setenv("MESHPOOL_BASE_URL", other)
    agent.messages = [ASK, *call("write_file", WRITE, "wrote note.txt (3000 chars)")]

    def reject():
        monkeypatch.setenv("MESHPOOL_BASE_URL", BASE)
        raise RuntimeError("HTTP 400: Unsupported parameter: 'tool_choice'.")

    sent = capture(monkeypatch, agent, reject)
    agent._chat_call(TURN.copy())
    assert sent == [(other, None), (other, None)]


@pytest.mark.parametrize("steps", [
    call("grep", {"pattern": "x" * 3000}, "no matches"),
    call("write_file", WRITE, "ERROR: Permission denied") + call("bash", {"command": "true"}, "[exit 0]", cid="check"),
    call("write_file", WRITE, "wrote note.txt (3000 chars)") + call("write_file", {"path": "other.txt", "content": "short"},
                                                                  "wrote other.txt (5 chars)", cid="second"),
])
def test_last_write_must_be_large_and_successful(monkeypatch, agent, steps):
    agent.messages = [ASK, *steps]
    sent = capture(monkeypatch, agent)
    agent._chat_call(TURN.copy())
    assert sent == [(BASE, None)]


@pytest.mark.parametrize("name, args, result", [
    ("mcp__test__check", {}, '{"ok":false,"error":"Permission denied"}'),
    ("bash", {"command": "true"}, None),
    ("exec_command", {"cmd": "print output", "max_output_tokens": 50}, tools.exec_result("x" * 4000, 0, 0.1, 50)),
    ("mcp__test__screen", {}, "[image attached]"),
    ("mcp__test__check", {}, '{"ok":true}'),
])
def test_uncertain_receipt_keeps_default(monkeypatch, agent, name, args, result):
    monkeypatch.setenv("MH_VISION", "0")
    agent.messages = [ASK, *call("write_file", WRITE, "wrote note.txt (3000 chars)"),
                      *call(name, args, result, cid="check")]
    sent = capture(monkeypatch, agent)
    agent._chat_call(TURN.copy())
    assert sent == [(BASE, None)]


def test_large_edit_with_short_check_uses_low(monkeypatch, agent):
    agent.messages = [ASK, *call("edit", {"path": "note.txt", "old": "y", "new": "x" * 2000}, "edited note.txt"),
                      *call("bash", {"command": "true"}, "[exit 0]", cid="check")]
    sent = capture(monkeypatch, agent)
    agent._chat_call(TURN.copy())
    assert sent == [(BASE, "low")]


@pytest.fixture
def summary_client(monkeypatch):
    from meshpool_harness import profiles
    monkeypatch.setattr(profiles, "for_model", lambda *_: {"family": "deepseek"})
    return client.LiveClient("compact")


def test_summary_skips_automatic_level_refused_by_step(monkeypatch, agent, summary_client):
    agent.messages = [ASK, *call("write_file", WRITE, "wrote note.txt (3000 chars)")]

    def reject():
        raise RuntimeError("HTTP 400: Unsupported parameter: 'reasoning_effort'.")

    sent = capture(monkeypatch, agent, reject)
    agent._chat_call(TURN.copy())
    assert sent == [(BASE, "low"), (BASE, None)]
    summary = []

    def chat(*, extra, **kwargs):
        summary.append(extra.get("reasoning_effort"))
        return DONE

    monkeypatch.setattr(summary_client.ledger, "chat", chat)
    assert compaction.summarize(agent.messages, ASK["content"], summary_client, MODEL) == "Done."
    assert summary == [None]


def test_summary_retries_before_recording_a_chosen_level_refusal(monkeypatch, agent, summary_client):
    summary = []

    def chat(*, extra, **kwargs):
        summary.append(extra.get("reasoning_effort"))
        if summary[-1] == "low":
            raise RuntimeError("HTTP 400: Unsupported parameter: 'reasoning_effort'.")
        return DONE

    monkeypatch.setattr(summary_client.ledger, "chat", chat)
    assert compaction.summarize(agent.messages, ASK["content"], summary_client, MODEL) == "Done."
    assert summary == ["low", None]
    assert MC.resolve(BASE, MODEL).step_effort_refused
    assert "reasoning_effort" not in MC.refused(BASE, MODEL)
    agent.effort = "high"
    sent = capture(monkeypatch, agent)
    agent._chat_call(TURN.copy())
    assert sent == [(BASE, "max")]


@pytest.mark.parametrize("error, dropped, kept", [
    ("HTTP 402: insufficient credits", False, False), ("HTTP 429: too many requests", False, False),
    ("HTTP 401: Invalid API key", False, False), ("HTTP 400: the request is over the context window", True, False),
    ("HTTP 400: reasoning_effort is not supported", True, True)])
def test_only_an_answer_about_the_level_is_remembered(error, dropped, kept):
    base, body = "https://llm.example.test/v1", {"reasoning_effort": MC.StepEffort("low")}
    assert MC.drop_step_effort(body, error, base, f"m-{error[5:8]}-{kept}") is dropped
    assert ("reasoning_effort" not in body) is dropped
    assert bool(MC.resolve(base, f"m-{error[5:8]}-{kept}", {}).step_effort_refused) is kept
