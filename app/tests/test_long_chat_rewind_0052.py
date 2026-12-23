"""Undo, rewind, fork and Try again in a chat that was compacted: the messages the page shows are more than the
conversation still holds, and their numbers no longer match. Real Sessions, no model."""
from __future__ import annotations

import uuid

import pytest

from meshpool_harness import chat_rewind as CR
from meshpool_harness import session_store as SS
from meshpool_harness.agent import compaction as K
from meshpool_harness.checkpoints import Checkpoints
from meshpool_harness.ui import agent_api as A


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_COMPACT_MODEL", "0")
    from meshpool_harness.agent import core
    for m in (A, core):
        monkeypatch.setattr(m, "SESSIONS", tmp_path / "home" / "runs" / "sessions")
    A.SESSIONS.mkdir(parents=True)
    monkeypatch.setattr(A, "LIVE", {})
    monkeypatch.setattr(A, "_METAS", {})
    d = tmp_path / "proj"
    d.mkdir()
    yield d
    for s in list(A.LIVE.values()):
        s.close()


def _chat(proj, said, nudge=False, compact=True):
    """One saved chat: each message made a file through a checkpointed call; compacted at the end like a long one."""
    sid = "c-" + uuid.uuid4().hex[:8]                       # its own id: a late save of the last test's chat never lands here
    d = A.SESSIONS / sid
    d.mkdir()
    cp = Checkpoints(str(proj), d / "checkpoints", mode="journal")
    msgs, evs = [{"role": "system", "content": ""}], []
    for k, text in enumerate(said):
        mi, name = len(msgs), f"f{k}.txt"
        msgs.append({"role": "user", "content": text + "\n\n\u200bhidden note"})
        evs.append({"type": "user", "text": text, "mi": mi})
        cp.begin_turn(text, mi, len(evs) - 1)
        with cp.tool("write_file", {"path": name}):
            (proj / name).write_text(f"made {k}\n")
        cp.end_turn()
        if nudge:
            msgs += [{"role": "assistant", "content": "wait"}, {"role": "user", "content": "[meshpool] Look again."}]
        msgs.append({"role": "assistant", "content": f"part {k} done"})
        evs += [{"type": "assistant", "text": f"part {k} done"}, {"type": "turn_end"},
                {"type": "checkpoint", "turns": cp.turns()[-1:]}]
    if compact:
        assert K.compact_history(msgs)
    SS.write_snapshot(d, {"id": sid, "workdir": str(proj), "title": "Report", "created": 1, "updated": 2,
                          "harness": "meshpool-code", "kind": "code", "messages": msgs[1:]})
    SS.TranscriptLog(d).rewrite(evs, False)
    A.write_meta(sid, title="Report", kind="code", mode="auto", turn_seq=cp.seq)
    return sid


def _words(s):
    return [m["content"].split("\n\n\u200b")[0] for m in s.agent.messages[1:]]


def _pos(s, k):
    return [i for i, e in enumerate(s.events) if e.get("type") == "user"][k]


SAID = ["build the report", *["continue"] * 20]


def test_rewind_to_a_repeated_word_goes_to_the_one_that_was_clicked(proj):
    s = A.get(_chat(proj, SAID))
    s.rewind(_pos(s, 18))                                   # still in the conversation
    assert _words(s)[-1] == "part 17 done" and s.events[_pos(s, 17) + 1]["text"] == "part 17 done"
    assert (proj / "f17.txt").exists() and not (proj / "f18.txt").exists()


def test_rewind_to_a_message_before_the_compaction(proj):
    s = A.get(_chat(proj, SAID))
    r = s.rewind(_pos(s, 3))
    assert r["text"] == "continue"
    assert _words(s) == ["build the report", "part 0 done", "continue", "part 1 done", "continue", "part 2 done"]
    assert (proj / "f2.txt").exists() and not (proj / "f3.txt").exists() and not (proj / "f20.txt").exists()
    assert SS.read(A.SESSIONS / s.id)["messages"][-1]["content"] == "part 2 done"      # saved that way


@pytest.mark.parametrize("turn", [4, 12, 21])
def test_undo_after_a_compaction_takes_the_undone_work_out_of_the_conversation(proj, turn):
    s = A.get(_chat(proj, SAID))
    s.revert(turn)
    words = _words(s)
    assert words[-1] == f"part {turn - 2} done"
    assert not [w for w in words if w in {f"part {k} done" for k in range(turn - 1, 21)}]
    assert not (proj / f"f{turn - 1}.txt").exists() and (proj / f"f{turn - 2}.txt").exists()


def test_undo_of_a_turn_that_was_compacted_while_it_ran(proj):
    """One request with a hundred steps: its number is past the end of what is left, and Undo kept all of its work."""
    s = A.get(_chat(proj, ["first job", "the long job"], compact=False))
    s.agent.messages[-1:-1] = [{"role": "assistant", "content": f"step {k}"} for k in range(60)]
    K.compact_history(s.agent.messages)
    assert "the long job" not in _words(s)
    s.revert(2)
    assert _words(s) == ["first job", "part 0 done"]


def test_fork_of_a_compacted_chat_shows_the_whole_chat_and_no_note_as_the_users_words(proj):
    sid = _chat(proj, SAID)
    old = A._transcript(sid)["events"]
    new = A._transcript(CR.fork(sid))["events"]
    said = lambda evs: [e["text"] for e in evs if e["type"] in ("user", "assistant")]          # noqa: E731
    assert said(new) == said(old) and not [e for e in new if e["type"] == "checkpoint"]
    s = A.get(sid)
    got = A.get(s.fork(_pos(s, 4)))                          # up to the end of an exchange that was summarized
    assert _words(got)[-2:] == ["continue", "part 4 done"] and len(_words(got)) == 10
    assert said(got.events) == said(old)[:10]
    first = SS.read(A.SESSIONS / CR.fork(sid, 1))["messages"]
    assert [m["content"].split("\n")[0] for m in first] == ["build the report", "part 0 done"]


def test_a_note_from_meshpool_is_no_message_of_the_user(proj):
    sid = _chat(proj, ["one job here", "two jobs here", "three jobs"], nudge=True, compact=False)
    pts = CR.points(sid)
    assert [p["text"] for p in pts] == ["one job here", "two jobs here", "three jobs"] and [p["turn"] for p in pts] == [1, 2, 3]
    msgs = SS.read(A.SESSIONS / CR.fork(sid, 1))["messages"]
    assert msgs[-1]["content"] == "part 0 done"              # the whole exchange, not cut at the note
    assert not [e for e in A.events_from_messages(msgs) if "[meshpool]" in str(e.get("text"))]


def test_points_name_the_right_turn_after_a_compaction(proj):
    pts = CR.points(_chat(proj, SAID))
    assert pts[0]["turn"] == 1 and [p["turn"] for p in pts[1:]] == [17, 18, 19, 20, 21]


def test_undo_and_rewind_keep_the_steps_when_a_message_never_reached_the_model(proj):
    """No compaction: a message that failed before the model (no key) is in the page only."""
    sid = _chat(proj, ["one job", "go on", "go on"], compact=False)
    log = SS.TranscriptLog(A.SESSIONS / sid)
    evs = log.read()["events"]
    log.rewrite(evs[:8] + [{"type": "user", "text": "go on"}, {"type": "error", "text": "no key"}] + evs[8:], False)
    s = A.get(sid)
    s.agent.messages[3:3] = [{"role": "assistant", "content": "", "tool_calls": [{"id": "t1", "function": {"name": "x"}}]},
                             {"role": "tool", "tool_call_id": "t1", "content": "the output"}]
    assert CR.conversation_before(s, 8) == s.agent.messages[:-2]            # with its steps, not rebuilt from the text
    s.revert(3)
    assert s.agent.messages[-1]["content"] == "part 1 done" and any(m["role"] == "tool" for m in s.agent.messages)
