"""MH_LLM_TRACE writes every model call as one JSON line (local tracing of a run)."""
import json

from meshpool_harness.core import llm_trace as LT


def test_off_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("MH_LLM_TRACE", raising=False)
    LT.record(task_id="t", role="worker", model="m", messages=[], reply={}, started=0.0)
    assert list(tmp_path.iterdir()) == []


def test_one_line_per_call(tmp_path, monkeypatch):
    p = tmp_path / "trace.jsonl"
    monkeypatch.setenv("MH_LLM_TRACE", str(p))
    reply = {"choices": [{"message": {"content": "{\"a\": 1}"}, "finish_reason": "stop"}], "usage": {"total_tokens": 9}}
    for i in range(2):
        LT.record(task_id=f"forge-synthesis-{i}", role="worker", model="m",
                  messages=[{"role": "user", "content": "hi"}], reply=reply, started=1.0,
                  extra={"response_format": {"type": "json_object"}, "tools": ["x"]})
    rows = [json.loads(x) for x in p.read_text().splitlines()]
    assert [r["name"] for r in rows] == ["forge-synthesis-0", "forge-synthesis-1"]
    assert rows[0]["output"]["content"] == "{\"a\": 1}" and rows[0]["usage"] == {"total_tokens": 9}
    assert rows[0]["params"] == {"response_format": {"type": "json_object"}}


def test_a_broken_trace_never_raises(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LLM_TRACE", str(tmp_path))          # a folder, not a file: cannot be opened
    LT.record(task_id="t", role="worker", model="m", messages=[], reply=None, started=0.0)
