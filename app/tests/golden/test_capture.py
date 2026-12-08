"""testkit/golden_capture.py: a real chat becomes steps the replay model plays, with a client's text taken out."""
import importlib.util
import json
from pathlib import Path

from tests.golden.replay import Call, Say, Truncated, from_captured

KIT = Path(__file__).resolve().parents[3] / "testkit" / "golden_capture.py"


def _cap():
    spec = importlib.util.spec_from_file_location("golden_capture_under_test", KIT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _call(name, args, cid):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": cid, "type": "function", "function": {
        "name": name, "arguments": args if isinstance(args, str) else json.dumps(args)}}]}


SESSION = {"messages": [
    {"role": "user", "content": "Build the model for Acme, mail me at ceo@acme.example"},
    _call("write_file", '{"path": "m.py", "content": "' + "Acme revenue 412 " * 40 + '"', "c1"),
    {"role": "tool", "tool_call_id": "c1", "content": "ERROR: this write_file call was cut off at the model's output limit"},
    _call("write_file", {"path": "m.py", "content": "print('Acme secret 412')\n" * 20}, "c2"),
    {"role": "tool", "tool_call_id": "c2", "content": "ok"},
    {"role": "assistant", "content": "Done, see ceo@acme.example."}]}


def test_a_session_becomes_replay_steps_with_the_cut_off_kept_and_the_content_removed(tmp_path):
    cap = _cap()
    steps = cap.steps_from_session(SESSION)
    assert [list(s)[0] for s in steps] == ["cut", "call", "say"]
    text = json.dumps(steps)
    assert "Acme" not in text and "ceo@acme.example" not in text and "<email>" in text
    f = tmp_path / "fx.json"
    f.write_text(json.dumps({"steps": steps}))
    played = from_captured(f)
    assert [type(x) for x in played] == [Truncated, Call, Say]
    assert len(played[0].args_prefix) == len(SESSION["messages"][1]["tool_calls"][0]["function"]["arguments"])   # the size survives


def test_keep_content_leaves_the_text_as_it_was():
    steps = _cap().steps_from_session(SESSION, keep=True)
    assert "Acme secret 412" in json.dumps(steps)
