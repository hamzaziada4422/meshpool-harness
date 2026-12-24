"""A task asked for in the Chat tab: its runs are chats too, listed under Chat, without Terminal and Changes, while the
same agent does the work (six people, December 2026: "I asked in Chat and it turned into a code session"). And the
Scheduled page says how the last run of a task ended."""
import json
import time

import pytest

from meshpool_harness import assistant as A
from meshpool_harness.agent import assistant_mcp_server as S
from meshpool_harness.agent import core
from meshpool_harness.ui import agent_api as API
from meshpool_harness.ui import hub as HUB


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.setattr(API, "SESSIONS", tmp_path / "sessions")
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "sessions")
    (tmp_path / "sessions").mkdir()
    return tmp_path


def _chat(home, sid, code_mode, messages=()):
    d = home / "sessions" / sid
    d.mkdir()
    API.write_meta(sid, kind="code", code_mode=code_mode)
    (d / "session.json").write_text(json.dumps({"id": sid, "kind": "code", "messages": list(messages)}), encoding="utf-8")


def _call(prompt):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function", "function": {
        "name": "mcp__meshpool-assistant__schedule_task", "arguments": json.dumps({"prompt": prompt, "when": "daily"})}}]}


def _run(monkeypatch, t):
    """What run_scheduled asks create() for."""
    got = {}

    def create(body):
        got.update(body)
        raise ValueError("stop here")
    monkeypatch.setattr(API, "create", create)
    with pytest.raises(ValueError, match="stop here"):
        API.run_scheduled(t)
    return got


def test_a_task_from_the_chat_tab_runs_as_a_chat_with_the_same_agent(home, monkeypatch):
    for sid, mode in (("chat-c", False), ("code-c", True)):
        _chat(home, sid, mode)
        monkeypatch.setenv("MH_CHAT_ID", sid)
        S.schedule_task("from " + sid, "daily")
    tasks = {t["prompt"]: t for t in A.tasks()}
    assert {t["kind"] for t in tasks.values()} == {"code"}               # which agent works is unchanged
    chat, code = _run(monkeypatch, tasks["from chat-c"]), _run(monkeypatch, tasks["from code-c"])
    assert (chat["kind"], chat["from_chat"]) == ("code", True)
    assert (code["kind"], code["from_chat"]) == ("code", False)


def test_a_saved_task_is_corrected_when_it_runs_next(home, monkeypatch):
    _chat(home, "chat-c", False, [{"role": "user", "content": "daily"}, _call("check the numbers")])
    _chat(home, "code-c", True, [_call("run the tests")])
    for p in ("check the numbers", "run the tests"):
        A.add_task("", p, "daily", kind="code")
    A._mutate(lambda rows: [t.pop("from_chat") for t in rows])           # as 0.0.52 saved them
    old = {t["prompt"]: t for t in A.tasks()}
    assert _run(monkeypatch, old["check the numbers"])["from_chat"] is True
    assert _run(monkeypatch, old["run the tests"])["from_chat"] is False
    assert {t["prompt"]: t["from_chat"] for t in A.tasks()} == {"check the numbers": True, "run the tests": False}


def test_the_run_is_listed_under_chat(home, tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    ids = {}
    for from_chat in (True, False):
        v = API.create({"workdir": str(work), "kind": "code", "harness": "meshpool-code", "no_mcp": True, "from_chat": from_chat})
        ids[from_chat] = v
    try:
        rows = {r["id"]: r for r in API.listing()}
        assert not HUB.is_code_session(rows[ids[True]["id"]]) and HUB.is_code_session(rows[ids[False]["id"]])
        assert ids[True]["harness"]["id"] == ids[False]["harness"]["id"] == "meshpool-code" and ids[True]["code_mode"] is False
    finally:
        for v in ids.values():
            API.get(v["id"]).close()


@pytest.mark.parametrize("state, events, want", [
    ("idle", [{"type": "assistant", "text": "Here it is."}, {"type": "turn_end"}], "done"),
    ("idle", [{"type": "error", "text": "No balance."}, {"type": "turn_end"}], "could not finish"),
    ("idle", [{"type": "interrupted"}, {"type": "turn_end"}], "could not finish"),
    ("idle", [{"type": "assistant", "text": "Done."}, {"type": "turn_end"}, {"type": "user", "text": "and now?"},
              {"type": "error", "text": "No balance."}], "done"),
    ("working", [], "running"), ("waiting", [], "needs you")])
def test_the_page_says_how_the_last_run_ended(home, monkeypatch, state, events, want):
    t = A.add_task("Prices", "check prices", "daily")
    A.set_thread(t["id"], "run-1")
    evs = [{"type": "user", "text": "check prices"}, *events]
    monkeypatch.setattr(API, "_transcript", lambda sid: {"events": evs})
    at = time.time() - 60
    row = HUB.scheduled([{"id": "run-1", "state": state, "created": at, "title": "x"}], runs=True)["tasks"][0]
    assert row["last"] == {"at": at, "state": want, "chat": "run-1"}
    assert HUB.scheduled([], runs=True)["tasks"][0]["last"] is None      # its chat was deleted
