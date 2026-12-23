"""Undo, rewind, fork and Try again in a chat that was compacted: the messages the page shows are more than the
conversation still holds, and their numbers no longer match. Real Sessions, no model."""
from __future__ import annotations

import base64
import json
import time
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


# ---------- chats made by sending, with the ids the app gives ----------------------------------------------------------
PNG = base64.b64encode(base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPj/HwADBwIAMCbHYQAAAABJRU5ErkJggg==")).decode()


class _Live:
    """A real Session with a scripted model that answers "reply N" and can be asked to add a message while it works."""

    def __init__(self, proj):
        self.n, self.add = 0, None
        self.s = A.Session(str(proj), kind="code", no_mcp=True)
        A.LIVE[self.s.id] = self.s
        self.wire()

    def wire(self):
        self.s.set_mode("bypass")
        self.s.agent._post = self.post

    def post(self, base, key, body, stream):
        assert not [m for m in body["messages"] if "uid" in m]             # the id never leaves
        add, self.add = self.add, None
        if add:
            self.s.send(add)
            names = {t["function"]["name"] for t in body["tools"]}
            name, args = ("exec_command", {"cmd": "echo a"}) if "exec_command" in names else ("bash", {"command": "echo a"})
            m = {"content": "", "tool_calls": [{"id": uuid.uuid4().hex, "type": "function",
                                                "function": {"name": name, "arguments": json.dumps(args)}}]}
        else:
            m = {"content": f"reply {self.n}"}
        return {"choices": [{"message": m, "finish_reason": "stop"}], "usage": {}}, False

    def send(self, text, add=None, **kw):
        self.n, self.add = self.n + 1, add
        self.s.send(text, **kw)
        self.idle()

    def idle(self):
        end = time.time() + 30
        while self.s.state != "idle" and time.time() < end:
            time.sleep(0.01)
        assert self.s.state == "idle"

    def reopen(self, old=False):
        """Closed and opened again; old: the files as 0.0.51 wrote them, without ids."""
        s = self.s
        s._persist(running=False)
        s.close()
        A.LIVE.pop(s.id)
        if old:
            d = A.SESSIONS / s.id
            data, log = SS.read(d), SS.TranscriptLog(d)
            strip = lambda xs: [{k: v for k, v in x.items() if k not in ("uid", "sent")} for x in xs]    # noqa: E731
            SS.write_snapshot(d, dict(data, messages=strip(data["messages"])))
            log.rewrite(strip(log.read()["events"]), False)
        self.s = A.get(s.id)
        self.s._mcp_ready.wait(30)
        self.wire()

    def words(self, sid=None):
        ms = SS.read(A.SESSIONS / sid)["messages"] if sid else self.s.agent.messages[1:]
        return [CR._text(m["content"]).strip() for m in ms if m["role"] in ("user", "assistant") and m.get("content")]


@pytest.mark.parametrize("old", [False, True])
@pytest.mark.parametrize("how", ["undo", "rewind", "fork", "retry"])
def test_a_picture_message_is_found_after_the_chat_was_opened_again(proj, how, old):
    c = _Live(proj)
    c.send("the first job")
    c.send("look at this", images=[{"name": "a.png", "mime": "image/png", "data": PNG}])
    if how != "retry":
        c.send("the third job")
    c.reopen(old)
    s = c.s
    if how == "fork":
        assert c.words(s.fork(_pos(s, 0))) == ["the first job", "reply 1"]
        return
    if how == "retry":
        c.n += 1
        s._last_images = None
        s.retry()
        c.idle()
        assert c.words() == ["the first job", "reply 1", "look at this", "reply 3"]
        assert sum(p["type"] == "image_url" for m in s.agent.messages if isinstance(m["content"], list) for p in m["content"]) == 1
        return
    s.rewind(_pos(s, 1)) if how == "rewind" else s.revert(2)
    assert c.words() == ["the first job", "reply 1"]


def test_undo_of_a_repeated_word_takes_the_turn_of_its_own_checkpoint():
    """After a compaction two "continue" can carry the same number: the first one was taken, far too early."""
    evs, turns = [], []
    for n, mi in enumerate([1, 5, 9, 13, 5, 9], 1):
        evs += [{"type": "user", "text": "continue", "mi": mi}, {"type": "user", "text": "continue", "steer": True},
                {"type": "checkpoint", "turns": [{"n": n}]}]
        turns.append({"n": n, "title": "continue", "message_index": mi, "event_index": 0})
    assert [CR.turn_event_pos(evs, t) for t in turns] == [0, 3, 6, 9, 12, 15]
    assert CR.turn_event_pos(evs[:-1], turns[-1]) == 15         # still running: the last one with its number


def test_a_message_added_while_it_worked_does_not_shift_a_second_rewind(proj):
    c = _Live(proj)
    c.send("make the list")
    c.send("ok")
    c.send("add the totals", add="ok")
    for k in range(9):
        c.send(f"job number {k}")
    c.s.agent.compact_now()
    s = c.s
    at = lambda k: [i for i, e in enumerate(s.events) if e.get("type") == "user" and not e.get("steer")][k]   # noqa: E731
    s.rewind(at(3))
    assert c.words()[-3:] == ["add the totals", CR.STEER + " ok", "reply 3"]
    s.rewind(at(2))
    assert c.words() == ["make the list", "reply 1", "ok", "reply 2"]


@pytest.mark.parametrize("old", [False, True])
def test_going_back_past_a_compaction_keeps_the_task_and_where_pictures_are(proj, old):
    c = _Live(proj)
    c.send("make the list")
    c.send("this is my logo", images=[{"name": "logo.png", "mime": "image/png", "data": PNG}])
    for k in range(9):
        c.send(f"job number {k}")
    if old:
        c.reopen(old=True)
    c.s.agent.compact_now()
    c.s.rewind(_pos(c.s, 4))
    words = c.words()
    assert words[0] == "make the list" and len(words) == 8
    path = words[2].split("logo.png is at ")[1].rstrip("]")
    assert path.endswith("logo.png") and (proj / path).is_file()
    c.s.rewind(_pos(c.s, 2))                                    # and again: found by its id
    assert c.words()[-1] == "reply 2" and len(c.words()) == 4


def test_a_very_long_chat_is_rebuilt_from_its_whole_transcript_or_not_at_all(proj, monkeypatch):
    monkeypatch.setattr(SS, "TRANSCRIPT_MAX_LINES", 60)
    monkeypatch.setattr(SS, "TRANSCRIPT_KEEP_LINES", 40)
    sid = _chat(proj, ["build the report", *[f"job number {k}" for k in range(29)]])
    s = A.get(sid)
    assert s.events[0]["older"] and _pos(s, 0) == 1
    whole = lambda: [json.loads(x) for x in SS.TranscriptLog(A.SESSIONS / sid).path.read_text().splitlines()]   # noqa: E731
    k = 2 * 30 - 2 * sum(e["type"] == "user" for e in s.events[_pos(s, 2):])
    s.rewind(_pos(s, 2), files=False)
    assert _words(s)[:2] == ["build the report", "part 0 done"] and len(_words(s)) == k
    assert [e["text"] for e in whole() if e["type"] in ("user", "assistant")] == _words(s)     # nothing undone, nothing twice
    assert A.search("job number 2") and not A.search("job number 28")
    # an older version deleted the start of the transcript: the task and what followed cannot be had back
    sid2 = _chat(proj, ["build the report", *[f"job number {k}" for k in range(19)]])
    log = SS.TranscriptLog(A.SESSIONS / sid2)
    log.hidden = 0
    log.rewrite(log.parse(log.path.read_bytes())[20:], False)
    s2 = A.get(sid2)
    before = (_words(s2), len(s2.events))
    for go in (lambda: s2.rewind(_pos(s2, 3)), lambda: s2.revert(9), lambda: s2.fork(_pos(s2, 2))):
        with pytest.raises(ValueError, match="Pick a later message"):
            go()
    assert (_words(s2), len(s2.events)) == before and (proj / "f18.txt").exists()


@pytest.mark.parametrize("compact", [False, True])
def test_undo_of_the_turn_that_answered_a_late_addition_takes_only_that_turn(proj, compact):
    c = _Live(proj)
    for k in range(7):
        c.send(f"job number {k}")
    c.s.agent.steer("and one more thing")                       # it came as the turn ended: a turn of its own
    c.n += 1
    c.s._resume_steers()
    if compact:
        c.s.agent.compact_now()
    c.s.revert(8)
    assert c.words()[-1] == "reply 7" and "and one more thing" not in " ".join(c.words())
    assert [e["type"] for e in c.s.events if e["type"] in ("user", "checkpoint")] == ["user", "checkpoint"] * 7


@pytest.mark.parametrize("turn", [15, 10, 3])
def test_undo_of_a_turn_above_what_the_thread_shows_goes_back_to_that_turn(proj, monkeypatch, turn):
    """From the Changes panel. After two compactions many "continue" share a number: title and number are no guide."""
    monkeypatch.setattr(SS, "TRANSCRIPT_MAX_LINES", 40)
    monkeypatch.setattr(SS, "TRANSCRIPT_KEEP_LINES", 10)
    c = _Live(proj)
    for n in (9, 6, 3):
        for _ in range(n):
            c.send("continue")
        if n > 3:
            c.s.agent.compact_now()
    c.reopen()
    s = c.s
    assert s.events[0]["older"] and turn < min(t["n"] for e in s.events if e["type"] == "checkpoint" for t in e["turns"])
    s.revert(turn)
    s._persist(running=False)
    said = SS.said(A.SESSIONS / s.id)
    assert said == [w for k in range(1, turn) for w in ("continue", f"reply {k}")] and c.words()[-1] == f"reply {turn - 1}"


def test_undo_of_a_turn_whose_record_is_gone_is_refused(proj, monkeypatch):
    monkeypatch.setattr(SS, "TRANSCRIPT_MAX_LINES", 40)
    monkeypatch.setattr(SS, "TRANSCRIPT_KEEP_LINES", 10)
    c = _Live(proj)
    for _ in range(12):
        c.send("continue")
    d = A.SESSIONS / c.s.id
    c.s._persist(running=False)
    log = SS.TranscriptLog(d)
    whole = [e for e in log.parse(log.path.read_bytes())
             if not (e["type"] == "checkpoint" and e["turns"][0]["n"] == 3)]
    log.hidden = 0
    log.rewrite(whole, False)
    c.s._tlog_n = len(c.s.events)
    c.reopen()
    was = log.path.read_bytes()
    with pytest.raises(ValueError, match="Pick a later message"):
        c.s.revert(3)
    c.s._persist(running=False)
    assert log.path.read_bytes() == was and len([m for m in c.s.agent.messages if m["role"] == "assistant"]) == 12


def test_a_chat_that_an_older_version_saved_meanwhile_still_finds_its_messages(proj):
    """0.0.51 writes the messages without the ids; the page's lines keep them."""
    c = _Live(proj)
    c.send("make the list")
    for _ in range(4):
        c.send("continue")
    d = A.SESSIONS / c.s.id
    raw = json.loads((d / "session.json").read_text())
    raw.pop(SS.IDS)
    (d / "session.json").write_text(json.dumps(raw))
    c.reopen()
    c.send("continue")
    c.s.rewind(_pos(c.s, 3))
    assert c.words()[-1] == "reply 3" and len(c.words()) == 6
