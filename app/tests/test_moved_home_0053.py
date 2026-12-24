"""X6: a chat without a folder goes on when the data folder is at another path. X11: a note names only offered tools."""
import json
import shutil

import pytest

from meshpool_harness import attach_notes as AN, chats, project_store as PS
from meshpool_harness.ui import agent_api as A

from test_om_bugs018 import _idle, home, proj, script  # noqa: F401


@pytest.mark.parametrize("old", ["/Users/omar/.meshpool/chats/{}", "C:\\Users\\Omar\\AppData\\Local\\meshpool\\chats\\{}",
                                 "/home/sara/meshpool/chats/{}/"])
def test_the_path_of_another_user_leads_to_the_folder_here(home, old):  # noqa: F811
    d = PS.new_scratch()
    name = d.replace("\\", "/").rsplit("/", 1)[1]
    assert PS.moved_home(old.format(name)) == d
    assert PS.moved_home(d) == d


def test_other_folders_are_left_alone(home, tmp_path):  # noqa: F811
    name = PS.new_scratch().replace("\\", "/").rsplit("/", 1)[1]
    for p in (f"/x/work/{name}", "/x/chats/..", "/x/chats/Budget", "/x/chats/0123456789ab", "", str(tmp_path)):
        assert PS.moved_home(p) == p
    assert PS.moved_home(None) == ""


def test_a_chat_without_a_folder_goes_on_after_a_move(home, monkeypatch):  # noqa: F811
    script(monkeypatch, "Hello.")
    d = PS.new_scratch()
    v = chats.create({"workdir": d, "no_mcp": True})
    chats.get(v["id"]).send("hi")
    _idle(chats.get(v["id"]))
    A.LIVE.pop(v["id"], None)
    f = A.SESSIONS / v["id"]
    n = 0
    for p in f.glob("*.json*"):
        raw = p.read_text(encoding="utf-8")
        if json.dumps(d)[1:-1] in raw:
            p.write_text(raw.replace(json.dumps(d)[1:-1], "/Users/someone/meshpool/chats/" + d.rsplit("/", 1)[1]), encoding="utf-8")
            n += 1
    assert n and "/Users/someone" in str(A.SS.read(f)["workdir"])
    got = A.view(v["id"], 0)
    assert not got.get("readonly") and got["workdir"] == d
    A.LIVE.pop(v["id"], None)
    shutil.rmtree(d)
    assert A.view(v["id"], 0)["readonly"]                                    # really gone: still said


def test_the_note_names_the_reader_only_where_it_is_offered(home, proj, monkeypatch):  # noqa: F811
    notes = "\n".join(AN.note(n, "/x/" + n, b"\0\1" * 9) for n in ("a.xlsx", "b.mp3", "c.png", "d.bin"))
    assert notes.count("read_document") == 4 and "read_document" not in AN.without_reader(notes)
    seen = script(monkeypatch, "Got it.")
    v = chats.create({"workdir": str(proj), "no_mcp": True})
    s = chats.get(v["id"])
    s.send("how many clients", files=[{"name": "orders.xlsx", "data": "UEsDBA=="}])
    _idle(s)
    text = str([m for m in seen[0] if m["role"] == "user"][-1]["content"])
    assert "orders.xlsx" in text and "read_document" not in text and "openpyxl" in text
    monkeypatch.setattr(type(s.agent), "_offered_tool", lambda self, x: "mcp__meshpool_office__read_document")
    assert s.agent.fit_notes(notes) == notes
