"""The pages new in the regrouped Settings: profile, capability switches, key spend (never the key), data export."""
import io
import json
import shutil
import zipfile

import pytest

from meshpool_harness import assistant as AS
from meshpool_harness import config as C
from meshpool_harness.agent import mcp as M
from meshpool_harness.ui import account_api as SV


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_MCP", str(tmp_path / "mcp.json"))
    C.ensure_home()
    (tmp_path / "mcp.json").write_text(json.dumps({"mcpServers": {"meshpool-web": {"command": "x"}, "browser": {"command": "y", "disabled": True}}}))
    from meshpool_harness.agent.core import SESSIONS             # one folder for all tests of a run: what a test here puts in goes again
    before = set(SESSIONS.iterdir()) if SESSIONS.is_dir() else set()
    yield tmp_path
    for d in set(SESSIONS.iterdir()) - before if SESSIONS.is_dir() else ():
        shutil.rmtree(d)


def test_profile_goes_into_the_first_message(home):
    assert SV.profile()["name"] == ""
    SV.save_profile(name="Sam  Rivera", address="Sam", language="Spanish")
    note = SV.profile_note()
    assert "Sam Rivera" in note and "address them as Sam" in note and "Spanish" in note
    assert "address them as Sam" in AS.context_block("hi")
    SV.save_profile(name="", address="", language="")
    assert SV.profile_note() == ""


def test_capabilities_are_real_switches(home):
    caps = {c["id"]: c for c in SV.capabilities()}
    assert caps["memory"]["on"] and caps["web"]["on"] and not caps["browser"]["on"]
    SV.set_capability("memory", False)
    assert AS.settings()["memory_on"] is False
    SV.set_capability("web", False)
    assert M.load_config()["meshpool-web"]["disabled"] is True
    SV.set_capability("browser", True)
    assert "disabled" not in M.load_config()["browser"]
    SV.set_capability("plan_first", True)
    assert SV.profile()["plan_first"] is True
    with pytest.raises(ValueError):
        SV.set_capability("nope", True)
    with pytest.raises(ValueError):
        SV.set_capability("computer", True)              # not set up in this config: said plainly, not faked


def test_spend_never_returns_the_key(home, monkeypatch):
    class R:
        headers = {"x-litellm-key-spend": "3.5", "x-litellm-key-max-budget": "20"}
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b"{}"
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-secret-secret-secret")
    monkeypatch.setattr("meshpool_harness.core.endpoint.urlopen", lambda *a, **k: R())
    SV._SPEND.update(t=0.0, v=None)
    r = SV.key_spend(force=True)
    assert r == {"available": True, "spent": 3.5, "budget": 20.0} and "secret" not in json.dumps(r)
    monkeypatch.setattr("meshpool_harness.core.endpoint.urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    assert SV.key_spend(force=True)["available"] is False


def test_export_has_chats_memory_and_projects(home):
    from meshpool_harness import project_store as PS
    AS.remember("The user likes tea")
    pid = PS.create("P", instructions="x")["id"]
    z = zipfile.ZipFile(io.BytesIO(SV.export_zip()))
    names = z.namelist()
    assert "memory/memory.md" in names and f"projects/{pid}/project.json" in names
    assert SV.data_info()["folder"] == str(C.home())


def test_export_has_all_that_was_said_and_the_scheduled_tasks(home):
    """Found in use 10.2-h6 (b): what was said before a long chat was shortened stands in transcript.jsonl only, and the
    newest messages in the journal. Neither was in the zip, nor were the scheduled tasks."""
    import os

    from meshpool_harness import session_store as SS
    from meshpool_harness.agent.core import SESSIONS
    d = SESSIONS / "20270101-090000-aaaa"
    SS.write_snapshot(d, {"id": d.name, "title": "خبز", "messages": [{"role": "user", "content": "summary only"}]})
    SS.append_journal(d, 1, [{"role": "user", "content": "the newest line"}], {})
    log = SS.TranscriptLog(d)
    log.append([{"type": "user", "text": "the first line, أول سطر"}])
    with open(log.path, "ab") as f:
        f.write(b'{"type": "assistant", "text": "half a l')                       # a save on its way
    os.utime(log.path, (0, 0))                                                    # a clock that was wrong: 1970
    old = SESSIONS / "20260101-090000-old0"
    old.mkdir()
    (old / "session.json").write_text("{}")
    (old / "transcript.json").write_text('{"events": []}')
    for skip in ("sub-1", "20270101-090001-only-meta"):
        (SESSIONS / skip).mkdir()
        (SESSIONS / skip / "meta.json").write_text("{}")
    AS.add_task("Monday report", "Check returns.csv", "daily", "07:00")
    z = zipfile.ZipFile(io.BytesIO(SV.export_zip()))
    names = z.namelist()
    assert z.testzip() is None and len(names) == len(set(names))
    assert "the first line, أول سطر" in z.read(f"chats/{d.name}/transcript.jsonl").decode()
    assert b"the newest line" in z.read(f"chats/{d.name}/session.journal") and f"chats/{d.name}/session.json" in names
    assert f"chats/{old.name}/transcript.json" in names and not [n for n in names if "sub-1" in n or "only-meta" in n]
    assert json.loads(z.read("schedules.json"))[0]["name"] == "Monday report"


def test_a_message_taken_back_before_it_was_read_is_not_in_the_export(home):
    from meshpool_harness import session_store as SS
    from meshpool_harness.agent.core import SESSIONS
    d = SESSIONS / "20270101-090000-bbbb"
    SS.write_snapshot(d, {"id": d.name, "title": "T", "messages": []})
    SS.TranscriptLog(d).append([{"type": "user", "text": "Write the letter"}, {"type": "user", "text": "to Dana, please", "steer": True},
                                {"type": "user", "text": "make it short", "steer": True}, {"type": "assistant", "text": "Working"},
                                {"type": "unsteer", "text": "to Dana, please"}, {"type": "assistant", "text": "Done"}])
    got = zipfile.ZipFile(io.BytesIO(SV.export_zip())).read(f"chats/{d.name}/transcript.jsonl").decode()
    assert "Dana" not in got and [json.loads(x)["text"] for x in got.splitlines()] == ["Write the letter", "make it short", "Working", "Done"]


def test_a_chat_without_a_time_does_not_empty_the_list_of_chats(home):
    """One saved chat whose record holds no time of its last change: the whole list failed, and with it the page of your data."""
    from meshpool_harness import session_store as SS
    from meshpool_harness.agent.core import SESSIONS
    from meshpool_harness.ui import agent_api as A
    for name, when in (("20270101-090000-cccc", None), ("20270101-090000-dddd", 5.0)):
        SS.write_snapshot(SESSIONS / name, {"id": name, "title": name, "messages": [{"role": "user", "content": "marmalade"}], **({"updated": when} if when else {})})
    A._LIST_CACHE[:] = [0.0, None, ""]
    assert [r["id"][-4:] for r in A.listing() if r["id"][-4:] in ("cccc", "dddd")] == ["dddd", "cccc"]
    assert SV.data_info()["folder"] == str(C.home())
    assert [r["id"][-4:] for r in A.search("marmalade") if r["id"][-4:] in ("cccc", "dddd")] == ["dddd", "cccc"]
    A._LIST_CACHE[:] = [0.0, None, ""]
