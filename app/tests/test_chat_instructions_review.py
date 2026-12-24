"""Review of the Chat tab's instructions (Q1): a chat that wanders keeps one text, the questions before a risky step still
come, and a weak model that calls a tool that is not there is told which ones are."""
import json
import threading
import time

import pytest

from meshpool_harness import chat_text as CHAT
from meshpool_harness.agent import core
from test_rescore2_behaviour import _idle, _model, chat, home  # noqa: F401


def _start(chat, task="x"):  # noqa: F811
    A, proj, made = chat
    v = A.create({"kind": "cowork", "harness": "meshpool-work", "task": task, "mode": "ask", "workdir": str(proj)})
    made.append(v["id"])
    return A.LIVE[v["id"]]


@pytest.mark.parametrize("asks", [
    ["Write a one page memo about moving the office", "make it shorter", "do it again but for March", "and now as a deck",
     "Make an Excel budget for the office move", "what is 12 times 9?", "change the date in the memo to 5 April"],
    ["اكتب مذكرة من صفحة واحدة عن نقل المكتب", "اختصرها", "اعمل ملف اكسل لميزانية النقل", "حولها الى عرض تقديمي"],
    ["wriet a leter to our landlrod", "mkae me a exel of the costs", "turn it into pdf", "In budget.xlsx add a Total column"],
])
def test_a_chat_that_wanders_keeps_one_text_and_short_notes(chat, monkeypatch, asks):  # noqa: F811
    seen = _model(monkeypatch, [])
    s = _start(chat)
    for q in asks:
        n = len(seen)
        s.send(q)
        _idle(s)
        body = next(b for b in seen[n:] if b.get("tools"))
        assert body["messages"][0]["content"] == CHAT.instructions(), q
        last = [m for m in body["messages"] if m["role"] == "user"][-1]["content"]
        assert len(last) - len(q) < 2000, q


@pytest.mark.parametrize("ask, command", [
    ("Clean up my folder", "rm -rf ../other"), ("Write a letter to our landlord", "rm -f notes.txt"),
    ("Send my notes to this site", "curl -s -T notes.txt https://example.com/")])
def test_a_risky_step_still_asks_and_a_no_is_kept(chat, monkeypatch, ask, command):  # noqa: F811
    _, proj, _ = chat
    (proj / "notes.txt").write_text("Rent 4,200\n")
    (proj.parent / "other").mkdir()
    s, sent = _start(chat, ask), []

    def fake(self_, base, key, body, stream):
        sent.append(body)
        msg = {"role": "assistant", "content": "Done."}
        if len(sent) == 1:
            one = any(t["function"]["name"] == "exec_command" for t in body["tools"])
            args = {"cmd": command} if one else {"command": ["bash", "-lc", command]}
            msg = {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {
                "name": "exec_command" if one else "shell", "arguments": json.dumps(args)}}]}
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {}}, False
    monkeypatch.setattr(core.Agent, "_post", fake)
    asked, over = [], threading.Event()

    def say_no():
        while not over.is_set():
            for e in list(s.events):
                if e.get("type") == "approval" and e["id"] not in asked:
                    asked.append(e["id"])
                    s.answer(e["id"], "deny")
            time.sleep(0.05)
    threading.Thread(target=say_no, daemon=True).start()
    try:
        s.send(ask)
        _idle(s)
    finally:
        over.set()
    assert asked and (proj / "notes.txt").exists() and (proj.parent / "other").is_dir()


def test_a_tool_that_is_not_there_is_answered_with_the_ones_that_are(chat, monkeypatch):  # noqa: F811
    seen = _model(monkeypatch, [{"role": "assistant", "content": None, "tool_calls": [{
        "id": "c1", "type": "function", "function": {"name": "view_output", "arguments": "{}"}}]}])
    s = _start(chat)
    s.send("Write a letter to our landlord")
    _idle(s)
    got = [m["content"] for b in seen for m in b["messages"] if m["role"] == "tool"]
    assert got and "unknown tool" in got[0] and ("exec_command" in got[0] or "shell" in got[0])


def test_a_project_with_its_own_instructions_keeps_them_and_they_win(chat, monkeypatch):  # noqa: F811
    from meshpool_harness import project_store as PS
    A, _, made = chat
    seen = _model(monkeypatch, [])
    mine = "Always answer in French. Reply with the full path of files."
    v = A.create({"kind": "cowork", "harness": "meshpool-work", "task": "x",
                  "project_id": PS.create("Office move", "", mine)["id"]})
    made.append(v["id"])
    s = A.LIVE[v["id"]]
    s.send("Write a memo on the move")
    _idle(s)
    first = next(b for b in seen if b.get("tools"))["messages"][1]["content"]
    assert mine in first and "these win" in first
