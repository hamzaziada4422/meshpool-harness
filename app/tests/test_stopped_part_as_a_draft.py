"""A stopped build that had finished a part: the chat offers it as a draft. Nothing is put in the folder before the person
presses that, once is once, and a deck that was only being changed is said to be unchanged."""
import json
import time

import pytest

from meshpool_harness.agent import office_jobs as OJ
from meshpool_harness.agent import office_mcp_server as O
from test_stop_ends_office_runs import _answers
from test_stop_hangs_up import serve  # noqa: F401
from test_stop_now import READY, SLIDES, _pids, _running, _said, build, chat, hung, posix  # noqa: F401
from test_ws09_turns import A, idle, wait_for  # noqa: F401

pytestmark = posix


def _offered(s, build, hung, jobs=1):  # noqa: F811
    jid = [build(s.id, SLIDES, request=f"A deck on the water cycle, part {i}")[0] for i in range(jobs)]
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    s.stop(now=True)
    idle(s, READY)
    wait_for(lambda: len(_said(s, "stopped_part")) == jobs, 15, "the offer")
    return jid


def _decks(A):  # noqa: F811
    return list(A.PROJ.rglob("*.pptx"))


def test_the_draft_is_saved_once_and_only_when_asked(chat, hung, build, A, monkeypatch):  # noqa: F811
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    A.LIVE[s.id] = s
    jid, = _offered(s, build, hung)
    assert _decks(A) == []
    A.session_action(s.id, "stop", {"keep": jid})
    assert len(_decks(A)) == 1
    files = _said(s, "files")[-1]["files"]
    assert [f["name"] for f in files] == [_decks(A)[0].name] and _said(s, "stopped_part")[-1]["kept"]
    monkeypatch.setattr(A, "_notify", lambda *a: pytest.fail(f"told of what they just pressed: {a}"))
    real = time.time
    with monkeypatch.context() as m:
        m.setattr(time, "time", lambda: real() + 60)
        A._notice_pass()
    A.session_action(s.id, "stop", {"keep": jid})                                  # pressed twice
    O.office_job_status(jid)                                                       # and asked for in words as well
    assert len(_decks(A)) == 1
    with pytest.raises(ValueError):
        A.session_action(s.id, "stop", {"keep": "no-such-build"})
    _answers(s)
    assert "kept its finished part as a draft" in json.dumps(s.srv.asked[-1])


@pytest.mark.parametrize("when", ["before the second build", "while it runs"])
def test_a_second_draft_never_replaces_the_first(chat, hung, build, A, when, monkeypatch):  # noqa: F811
    """Both builds got the name "The water cycle (draft, 2 of 12 slides).pptx", and two hours of the person's work on the first were gone."""
    s = chat(*[("read_file", {"path": "network/ledger.csv"})] * 2)
    A.LIVE[s.id] = s

    def stopped(n):
        hung.inside.clear()
        jid, _ = build(s.id, SLIDES, request="A deck on the water cycle" + ", with more blue" * (n - 1))
        s.send("Read the ledger")
        assert hung.inside.wait(20)
        if n == 2 and when == "while it runs":
            first.write_bytes(b"two hours of work")
        s.stop(now=True)
        idle(s, READY)
        wait_for(lambda: len([e for e in _said(s, "stopped_part") if not e.get("kept")]) == n, 15, "the offer")
        A.session_action(s.id, "stop", {"keep": jid})
    stopped(1)
    first, = _decks(A)
    if when != "while it runs":
        first.write_bytes(b"two hours of work")
    stopped(2)
    assert first.read_bytes() == b"two hours of work"
    assert sorted(p.name for p in _decks(A)) == ["The water cycle (draft, 2 of 12 slides) v2.pptx", "The water cycle (draft, 2 of 12 slides).pptx"]
    monkeypatch.setattr(O, "_scope", lambda: s.id)
    monkeypatch.setattr(O, "_project", lambda: A.PROJ)
    for jobs in (OJ.JOBS, {}):                                                      # nor does a whole deck that is built later under its name,
        with monkeypatch.context() as m:                                            # also after the app was closed
            m.setattr(OJ, "JOBS", jobs)
            assert OJ.engine_made(first, s.id) and not OJ._own_earlier(first, s.id) and O._own_target(str(first), ".pptx") is None
    assert [f["name"] for f in _said(s, "stopped_part")[-1]["files"]] == ["The water cycle (draft, 2 of 12 slides) v2.pptx"]


def test_drafts_made_at_once_each_get_a_name(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(12) as ex:
        got = list(ex.map(lambda _: OJ._take(tmp_path / "Plan (draft).pptx"), range(60)))
    assert len(set(got)) == 60 and (tmp_path / "Plan (draft) v60.pptx").exists()


@pytest.mark.parametrize("asked, name", [
    ("Make a 12-slide board deck on Q3 results of Falcon Foods", "Q3 results of Falcon Foods (draft, 2 of 12 slides).pptx"),
    ("A deck on the water cycle", "The water cycle (draft, 2 of 12 slides).pptx"),
    ("اعمل عرض من 12 شريحة عن نتائج الربع الثالث", "نتائج الربع الثالث (مسودة، 2 من 12 شريحة).pptx")])
def test_a_draft_is_named_after_what_it_is_not_what_was_asked_for(chat, hung, build, A, asked, name):  # noqa: F811
    """It was called "12-slide board deck on Q3 results of Falcon.pptx" and had two slides."""
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    A.LIVE[s.id] = s
    jid, _ = build(s.id, SLIDES, request=asked)
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    s.stop()
    s.stop(now=True)
    idle(s, READY)
    wait_for(lambda: _said(s, "stopped_part"), 15, "the offer")
    A.session_action(s.id, "stop", {"keep": jid})
    assert [p.name for p in _decks(A)] == [name]
    assert _said(s, "stopped_part")[-1]["files"][0]["name"] == name


def test_the_offer_still_works_after_a_restart(chat, hung, build, A):  # noqa: F811
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    jid, = _offered(s, build, hung)
    wait_for(lambda: OJ.JOBS[jid].get("done"), 10, "the build")
    jobs = dict(OJ.JOBS)
    s._persist()
    OJ.JOBS.clear()
    try:
        again = A.Session(resume_id=s.id, no_mcp=True)
        A.LIVE[s.id] = again
        assert [e["job"] for e in _said(again, "stopped_part")] == [jid]
        A.session_action(s.id, "stop", {"keep": jid})
        assert len(_decks(A)) == 1
        OJ.JOBS.update(jobs)                                                       # the office server, which never restarted
        assert jobs[jid].get("stopped") and "draft" in O.office_job_status(jid)[0]
        assert len(_decks(A)) == 1
    finally:
        OJ.JOBS.update(jobs)


def test_two_builds_of_one_chat_each_have_their_own_offer(chat, hung, build):  # noqa: F811
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    jids = _offered(s, build, hung, jobs=2)
    assert sorted(e["job"] for e in _said(s, "stopped_part")) == sorted(jids)


def test_another_chats_draft_is_not_given_away(chat, hung, build, A):  # noqa: F811
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    A.LIVE[s.id] = s
    jid, pids = build("another-chat", SLIDES)
    with pytest.raises(ValueError):
        A.session_action(s.id, "stop", {"keep": jid})
    assert all(map(_running, pids)) and _decks(A) == []


def test_a_deck_that_was_being_changed_is_said_to_be_unchanged(chat, hung, build, A):  # noqa: F811
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    old = A.PROJ / "Pitch" / "plan 2027.pptx"
    old.parent.mkdir()
    old.write_bytes(b"the deck as it was")
    jid, _ = build(s.id, SLIDES, request="[revise deck: Pitch/plan 2027.pptx] A shorter title on slide 3")
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    s.stop(now=True)
    idle(s, READY)
    wait_for(lambda: _said(s, "stopped_part"), 15, "the line")
    assert [(e.get("unchanged"), e.get("job")) for e in _said(s, "stopped_part")] == [("plan 2027.pptx", None)]
    O.office_job_status(jid)                                                        # "give me what you have"
    with pytest.raises(ValueError):
        A.LIVE[s.id] = s
        A.session_action(s.id, "stop", {"keep": jid})
    assert _decks(A) == [old] and old.read_bytes() == b"the deck as it was"         # whole, and no second deck beside it
