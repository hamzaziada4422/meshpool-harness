"""What is wrong with an attached file goes with the message in one sentence: to the page (files_said on the message) and to the
agent, in the same words, by the app. A good file brings nothing."""
from __future__ import annotations

import base64
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness import chats  # noqa: E402
from meshpool_harness import docread_more as MORE  # noqa: E402
from meshpool_harness.ui import agent_api as A  # noqa: E402
from tests import bring_files as BF  # noqa: E402
from test_om_bugs018 import _idle, home, proj, script  # noqa: E402,F401


def _file(p: Path, name: str = "") -> dict:
    return {"name": name or p.name, "data": base64.b64encode(p.read_bytes()).decode()}


def _chat(proj, monkeypatch, *answers):  # noqa: F811
    script(monkeypatch, *(answers or ("Read.",)))
    return chats.get(chats.create({"workdir": str(proj), "no_mcp": True})["id"])


def _users(s) -> list[dict]:
    return [e for e in s.events if e.get("type") == "user"]


def _model(s, k: int = -1) -> str:
    c = [m for m in s.agent.messages if m.get("role") == "user"][k]["content"]
    return c if isinstance(c, str) else "\n".join(str(p.get("text") or "") for p in c)


def _bad(folder: Path) -> list[Path]:
    """The four of the brief, and others that go wrong the same way: a locked Word file, half a PDF, nothing at all."""
    f = list(BF.make(folder, "locked", "cut", "misnamed", "empty_word").values())
    whole = BF.right(folder / "good")
    (folder / "half.pdf").write_bytes(whole["contract"].read_bytes()[:1500])
    (folder / "nothing.xlsx").write_bytes(b"")
    (folder / "Lease, signed v1.2.xlsx").write_bytes(whole["word"].read_bytes())
    return [*f, folder / "half.pdf", folder / "nothing.xlsx", folder / "Lease, signed v1.2.xlsx"]


def test_the_page_and_the_agent_get_the_same_sentence_for_each_file(home, proj, monkeypatch):  # noqa: F811
    bad = _bad(home / "from")
    s = _chat(proj, monkeypatch, "Read.", "Yes.")
    s.send("What is in these?", files=[_file(p) for p in bad])
    _idle(s)
    said = _users(s)[-1]["files_said"]
    assert len(said) == len(bad)
    for p, x in zip(bad, said):
        assert p.name in x["text"] and x["text_say"] and str(home) not in x["text"] and "Error" not in x["text"]
        assert _model(s).count(x["text"]) == 1, _model(s)        # and not a second time beside the text of the other files
    s.send("And the first one?")
    _idle(s)
    assert "files_said" not in _users(s)[-1] and "The chat shows the person this" not in _model(s)


def test_a_locked_file_beside_a_good_one_is_not_called_not_read_yet(home, proj, monkeypatch):  # noqa: F811
    f = [BF.make(home / "from", "locked")["locked"], BF.right(home / "a")["contract"]]
    s = _chat(proj, monkeypatch)
    s.send("What are the payment terms?", files=[_file(p) for p in f])
    _idle(s)
    assert "delivers the goods to the warehouse" in _model(s) and "Not read yet" not in _model(s)


def test_good_files_bring_nothing(home, proj, monkeypatch):  # noqa: F811
    good = [*BF.right(home / "a").values(), *(p for p in BF.more_right(home / "b").values() if p.suffix != ".ai")]
    s = _chat(proj, monkeypatch)
    s.send("What is in these?", files=[_file(p) for p in good])
    _idle(s)
    assert "files_said" not in _users(s)[-1] and "The chat shows the person this" not in _model(s)


def test_a_file_that_is_in_the_project_folder_already_is_said_too(home, proj, monkeypatch):  # noqa: F811
    p = BF.make(home / "from", "locked")["locked"]
    there = proj / "notes.txt, final.pdf"                       # reads as two names: written with its full path
    there.write_bytes(p.read_bytes())
    s = _chat(proj, monkeypatch)
    s.send("Read it", files=[_file(there)])
    _idle(s)
    assert [x["text"].split(" is ")[0] for x in _users(s)[-1]["files_said"]] == [there.name]


def test_the_sentence_is_there_after_a_restart(home, proj, monkeypatch):  # noqa: F811
    s = _chat(proj, monkeypatch)
    s.send("Read it", files=[_file(BF.make(home / "from", "locked")["locked"])])
    _idle(s)
    sid, said = s.id, _users(s)[-1]["files_said"]
    s.close()
    A.LIVE.clear()
    back = A.Session(resume_id=sid)
    try:
        assert _users(back)[-1]["files_said"] == said
    finally:
        back.close()


def test_a_message_that_only_names_a_file_somewhere_else_says_nothing(home, proj, monkeypatch):  # noqa: F811
    p = BF.make(home / "from", "locked")["locked"]
    s = _chat(proj, monkeypatch)
    for t in (f"Attached files (in the project folder): {p}", f"Look at {p}", "Attached files (in the project folder): gone.pdf, " + "x" * 5000):
        assert s._say_about_files(t) == t and s._files_said(t) == []


@pytest.mark.parametrize("agent,ocr_here,scan_model,want", [(True, False, False, []), (False, False, False, ["nothing here can read them"]),
                                                            (False, True, False, ["may be read wrong"]), (False, True, True, []), (None, False, False, [])],
                         ids=["it sees", "blind, no OCR (a Mac)", "blind, with OCR", "blind, another model reads the scans", "an outside agent"])
def test_a_scan_is_said_when_nothing_here_can_look_at_it(home, proj, monkeypatch, agent, ocr_here, scan_model, want):  # noqa: F811
    from meshpool_harness import ocr, visionread
    monkeypatch.setattr(ocr, "installed", lambda: ocr_here)
    monkeypatch.setattr(visionread, "usable", lambda: (scan_model, ""))
    s = _chat(proj, monkeypatch)
    if agent is None:
        s.agent = type("Outside", (), {})()
    else:
        s.agent._sees_pages = lambda: agent
    (proj / "scan.pdf").write_bytes(BF.make(home / "from", "scan")["scan"].read_bytes())
    said = [x["text"] for x in s._files_said("Read\n\nAttached files (in the project folder): scan.pdf")]
    assert len(said) == len(want) and all(w in x for w, x in zip(want, said)), said


def test_a_remark_that_fails_never_stops_the_message(home, proj, monkeypatch):  # noqa: F811
    s = _chat(proj, monkeypatch)
    monkeypatch.setattr(MORE, "for_person", lambda *a: 1 / 0)
    s.send("Read it", files=[_file(BF.make(home / "from", "locked")["locked"])])
    _idle(s)
    assert _users(s)[-1]["text"].startswith("Read it")


def test_a_waiting_message_comes_back_without_the_notes_for_the_agent(home, proj, monkeypatch):  # noqa: F811
    s = _chat(proj, monkeypatch)
    text = s._save_files("And this one", [_file(BF.make(home / "from", "locked")["locked"])])
    s.queue.append((s._say_about_files(text), None))
    back = s.take_back()["text"]
    assert back.startswith("And this one") and "Attached files (in" in back and "The chat shows" not in back and "\u200b" not in back


def test_a_model_that_refuses_the_pages_of_a_scan_is_told_and_so_is_the_person(home, proj, monkeypatch):  # noqa: F811
    from meshpool_harness import ocr, visionread
    monkeypatch.setattr(ocr, "installed", lambda: False)
    monkeypatch.setattr(visionread, "usable", lambda: (False, ""))
    f = [BF.make(home / "from", "scan")["scan"], BF.right(home / "a")["contract"]]
    s = _chat(proj, monkeypatch)
    s.send("What is the total?", files=[_file(p) for p in f])
    _idle(s)
    assert "files_said" not in _users(s)[-1]                    # nobody knew that it is blind
    said = s.agent.messages.pop()                              # the moment before the answer: the request was refused
    s.agent._sees_pages = lambda: False
    for t in ("status", "tool_end", "status"):
        s.emit({"type": t, "text": "This model cannot see images, so screenshots are left out."})
    late = [e for e in s.events if e.get("type") == "files_said"]
    assert len(late) == 1 and [f[0].name in x["text"] for x in late[0]["files_said"]] == [True]
    assert _model(s).count(late[0]["files_said"][0]["text"]) == 1
    s.agent.messages.append(said)
    s.send("And in words?")
    _idle(s)
    s.emit({"type": "status", "text": "This model cannot see images, so screenshots are left out."})
    assert len([e for e in s.events if e.get("type") == "files_said"]) == 1


def test_the_status_of_a_blind_model_says_nothing_about_good_files(home, proj, monkeypatch):  # noqa: F811
    s = _chat(proj, monkeypatch)
    s.send("What is in it?", files=[_file(BF.right(home / "a")["contract"])])
    _idle(s)
    s.agent._sees_pages = lambda: False
    s.emit({"type": "tool_end", "id": "1", "ok": True})
    assert not [e for e in s.events if e.get("type") == "files_said"]
