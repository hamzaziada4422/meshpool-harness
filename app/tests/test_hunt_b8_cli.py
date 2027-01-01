"""Commands that said something else than what happened, found by the standing hunt, round 8."""
from __future__ import annotations

import json

import pytest

from meshpool_harness import cli_app as CA


def run(capsys, *argv):
    capsys.readouterr()
    rc = CA.main(list(argv))
    got = capsys.readouterr()
    return rc, got.out, got.err


def test_a_project_is_made_for_a_folder(tmp_path, capsys, monkeypatch):
    """`projects new NAME --folder PATH` answered "A link needs a folder or a repository." for every path."""
    from meshpool_harness import project_store as PS
    (tmp_path / "Kitchen plans").mkdir()
    monkeypatch.chdir(tmp_path)
    for given in ("Kitchen plans", str(tmp_path / "Kitchen plans"), "./Kitchen plans/"):
        rc, out, err = run(capsys, "projects", "new", "Kitchen", "--folder", given)
        assert rc == 0, err
        assert PS.detail(out.split()[0])["link"] == {"type": "folder", "path": str((tmp_path / "Kitchen plans").resolve())}
    rc, out, _ = run(capsys, "projects", "new", "Kitchen", "--folder", ".", "--json")
    assert rc == 0 and json.loads(out)["link"]["path"] == str(tmp_path.resolve())
    rc, out, _ = run(capsys, "projects", "new", "No folder")
    assert rc == 0 and not PS.detail(out.split()[0])["link"]
    n = len(PS.list_projects())
    (tmp_path / "note.txt").write_text("x")
    for given in ("Gone", "note.txt", ""):
        rc, out, err = run(capsys, "projects", "new", "Kitchen", "--folder", given)
        assert rc == 1 and not out and ("There is no folder" in err if given else "--folder needs a value" in err)
    assert len(PS.list_projects()) == n


# ---------- what isn't there is not "removed" ----------

GONE = [("memory", "forget"), ("skills", "remove"), ("skills", "enable"), ("skills", "disable"), ("schedule", "delete"), ("schedule", "enable"),
        ("schedule", "disable"), ("schedule", "run"), ("chats", "show"), ("chats", "receipt"), ("plugins", "remove"), ("mcp", "test")]


@pytest.mark.parametrize("cmd", GONE, ids="_".join)
def test_what_is_not_there_is_said_and_fails(capsys, cmd):
    """"removed", "delete: ok", "forgotten", "enabled: nope" and 0 for a name that is not there."""
    rc, out, err = run(capsys, *cmd, "nope")
    said = (out + err).strip()
    assert rc == 1 and "\n" not in said and " nope" in said and len(said.split()) > 3
    rc, out, _err = run(capsys, *cmd, "nope", "--json")
    assert rc == 1 and " nope" in json.loads(out)["error"]


def test_skills_and_tasks_by_their_name(capsys, tmp_path):
    from meshpool_harness import assistant as AS
    from meshpool_harness import skills as SK
    (tmp_path / "b.md").write_text("Say hello.")
    assert run(capsys, "skills", "new", "Morning Greeter", "--description", "greets", "--body-file", str(tmp_path / "b.md"))[0] == 0
    sid = SK.get("Morning Greeter")["id"]
    assert run(capsys, "skills", "disable", "Morning Greeter")[0] == 0 and not SK.get(sid)["enabled"]
    assert run(capsys, "skills", "remove", "Morning Greeter")[0] == 0 and not SK.get(sid)
    assert run(capsys, "skills", "remove", "Morning Greeter")[0] == 1
    for name in ("Brief", "Twice", "Twice"):
        assert run(capsys, "schedule", "add", "--name", name, "--prompt", "x", "--when", "daily", "--time", "08:00")[0] == 0
    assert run(capsys, "schedule", "disable", "brief")[0] == 0 and not next(t for t in AS.tasks() if t["name"] == "Brief")["enabled"]
    assert run(capsys, "schedule", "delete", "Brief")[0] == 0
    rc, _out, err = run(capsys, "schedule", "delete", "Twice")
    assert rc == 1 and all(t["id"] in err for t in AS.tasks() if t["name"] == "Twice") and "2 tasks" in err


def test_a_copy_that_keeps_the_name_of_the_first_is_not_taken_for_it(capsys):
    """Found by the review: `skills remove memo` deleted house-memo, the person's own copy of memo, and left memo."""
    from meshpool_harness import skills as SK
    SK.ensure_defaults()
    at = SK.folder()

    def put(sid, text):
        (at / sid).mkdir()
        (at / sid / "SKILL.md").write_text(text, encoding="utf-8")
    one = "---\nname: {}\ndescription: d\n---\nbody {}\n"
    for sid, name in (("qq-memo", "qq-memo"), ("a-memo", "qq-memo"), ("qq-report", "QQ Weekly"), ("qq-weekly", "QQ Report"), ("House Style", "House Style")):
        put(sid, one.format(name, sid))
    there = {p.name for p in at.iterdir()}
    assert SK.get("qq-memo")["id"] == "qq-memo" and SK.get("qq weekly")["id"] == "qq-weekly"
    assert run(capsys, "skills", "disable", "qq-memo")[0] == 0 and SK._disabled() == {"qq-memo"}
    assert run(capsys, "skills", "enable", "qq-memo")[0] == 0 and not SK._disabled()
    rc, _out, err = run(capsys, "skills", "remove", "QQ Weekly")       # the name of one, the id of another
    assert rc == 1 and "qq-report, qq-weekly" in err and {p.name for p in at.iterdir()} >= there
    for asked, gone in (("qq-weekly", "qq-weekly"), ("qq-memo", "qq-memo"), ("House Style", "House Style")):
        assert run(capsys, "skills", "remove", asked)[0] == 0
        there -= {gone}
        assert {p.name for p in at.iterdir() if p.is_dir()} == {n for n in there if (at / n).is_dir()} and not (at / gone).exists()
    rc, _out, err = run(capsys, "skills", "remove", "qq-memo")         # once more: the copy stays
    assert rc == 1 and "give its id: a-memo" in err and (at / "a-memo").is_dir()
    assert run(capsys, "skills", "disable", "QQ weekly")[0] == 0 and SK._disabled() == {"qq-report"}


@pytest.mark.parametrize("text", [None, "---\nname: [x\n: {\n---\nbody\n", "no front matter\n"])
def test_a_skill_that_cannot_be_read_can_be_removed(capsys, text):
    from meshpool_harness import skills as SK
    bad = SK.folder() / "bad"
    bad.mkdir(parents=True)
    if text:
        (bad / "SKILL.md").write_text(text)
    assert run(capsys, "skills", "remove", "bad")[0] == 0 and not bad.exists()
    for name in ("bad", "..", ".", "../skills", "", ".disabled.json"):
        assert run(capsys, "skills", "remove", name)[0] == 1
    assert SK.folder().is_dir()


@pytest.mark.parametrize("argv,rc,said", [((), 1, "crm  error  no such command"), (("crm",), 1, "crm  error"), (("files",), 0, "files  connected"),
                                          (("old",), 1, "old  disabled")])
def test_mcp_test_fails_when_a_server_does(capsys, monkeypatch, argv, rc, said):
    from meshpool_harness import chats
    rows = [{"name": "files", "status": "connected", "error": ""}, {"name": "crm", "status": "error", "error": "no such command"},
            {"name": "old", "status": "disabled", "error": ""}]
    monkeypatch.setattr(chats, "mcp_test", lambda body: {"status": list(rows), "error": ""})
    got = run(capsys, "mcp", "test", *argv)
    assert got[0] == rc and said in got[1]
    got = run(capsys, "mcp", "test", *argv, "--json")
    assert got[0] == rc and [r["name"] for r in json.loads(got[1])["status"]] == (list(argv) or ["files", "crm", "old"])
    rows.pop(1)
    assert run(capsys, "mcp", "test")[0] == 0                # one that is switched off is no fault
    monkeypatch.setattr(chats, "mcp_test", lambda body: {"status": [], "error": "mcp.json is not valid JSON"})
    got = run(capsys, "mcp", "test", *argv)
    assert got[0] == 1 and "not valid JSON" in got[1] and "There is no" not in got[1]


def test_a_rule_that_is_not_there(capsys):
    from meshpool_harness import cli
    assert cli._permissions_cmd(["remove", "bash:zzz*"]) == 1
    assert "There is no rule bash:zzz*" in capsys.readouterr().err
    assert cli._permissions_cmd(["ask", "bash:zzz*"]) == cli._permissions_cmd(["remove", "bash:zzz*"]) == 0


@pytest.mark.parametrize("kw,said", [({"session": "nope"}, "There is no chat nope."), ({"agent": "nobody"}, "There is no agent nobody.")])
def test_resume_and_agent_say_what_is_missing(capsys, monkeypatch, tmp_path, kw, said):
    """`--resume nope` and `--agent nobody` answered only "nope" and "nobody"."""
    from meshpool_harness import harnesses as HR
    from meshpool_harness.agent import tui
    monkeypatch.setattr(HR, "ready", lambda *a, **k: True)
    monkeypatch.setenv("MESHPOOL_FRONTEND", "terminal")        # main sets it: put back after the test
    assert tui.main(str(tmp_path), "hello", **kw) == 1
    got = capsys.readouterr()
    assert said in got.out + got.err
    assert tui.main(str(tmp_path), "hello", json_out="json", **kw) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False and said in out["error"]
