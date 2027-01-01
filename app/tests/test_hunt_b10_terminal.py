"""Found in use, 1 January 2027, tenth round, in the terminal. Stand-ins, no network."""
from __future__ import annotations

import io
import os
from types import SimpleNamespace

import pytest

from meshpool_harness.agent import tui as TUI


@pytest.fixture
def export(tmp_path):
    root = tmp_path / "Bakery orders"
    root.mkdir()
    t = TUI.Terminal(out=io.StringIO(), width=300, interactive=False)
    agent = SimpleNamespace(root=str(root), title="Orders", messages=[{"role": "system", "content": "s"}, {"role": "user", "content": "كم صينية؟"}])

    def run(arg):
        t.out.seek(0)
        t.out.truncate()
        before = set(root.rglob("*"))
        TUI.Session.cmd_export(SimpleNamespace(term=t, agent=agent), arg)
        return sorted(str(p.relative_to(root)) for p in set(root.rglob("*")) - before), t.out.getvalue()
    return root, run


def test_export_never_writes_over_a_file(export):
    """Found in use 10.2-h8: `/export returns.csv` wrote the chat over the list of returned trays, and nothing brought it back."""
    root, run = export
    (root / "returns.csv").write_text("tray,day\n")
    new, said = run("returns.csv")
    assert new == ["returns (2).csv"] and (root / "returns.csv").read_text() == "tray,day\n"
    assert "returns.csv is there already" in said and "returns (2).csv" in said and "كم صينية؟" in (root / new[0]).read_text("utf-8")
    assert run(str(root / "returns.csv"))[0] == ["returns (3).csv"]                                           # by its full path too
    (root / "real.md").write_text("mine")
    if os.name != "nt":                                       # a link needs rights of its own there
        os.symlink(root / "real.md", root / "link.md")
        os.symlink(root / "nowhere.md", root / "dead.md")
        assert run("link.md")[0] == ["link (2).md"] and (root / "real.md").read_text() == "mine"
        assert run("dead.md")[0] == ["dead (2).md"]
    (root / "notes").write_text("a file without an ending")
    assert run("notes")[0] == ["notes.md"] and run("notes")[0] == ["notes (2).md"]
    new, said = run("fresh.md")
    assert new == ["fresh.md"] and "already" not in said


@pytest.mark.parametrize("arg, name", [('"Marjan pays.md"', "Marjan pays.md"), ("Marjan pays.md", "Marjan pays.md"), ("'a b.txt'", "a b.txt"), ("\u201cc d.md\u201d", "c d.md"),
                                       ("طلبات", "طلبات.md"), ("week 1.5", "week 1.5.md"), ("Stan's list", "Stan's list.md"), ("sub/x.md", "sub/x.md"), ("v2.7z", "v2.7z")])
def test_export_takes_the_name_as_it_is_meant(export, arg, name):
    root, run = export
    (root / "sub").mkdir()
    assert run(arg)[0] == [name]


def test_export_into_a_folder_and_into_none(export, monkeypatch):
    root, run = export
    (root / "sub").mkdir()
    for arg in ("sub", "sub/", ""):
        new, _said = run(arg)
        assert len(new) == 1 and new[0].startswith("sub/meshpool-session-" if arg else "meshpool-session-") and new[0].endswith(".md")
    monkeypatch.setenv("HOME", str(root / "sub"))
    monkeypatch.setenv("USERPROFILE", str(root / "sub"))
    assert run("~/mine.md")[0] == ["sub/mine.md"]
    for arg in ("gone/x.md", "gone/"):
        new, said = run(arg)
        assert new == [] and "Not saved. There is no folder" in said and "gone." in said and "Errno" not in said

    def shut(*a, **k):
        raise PermissionError(13, "Permission denied", str(root / "x.md"))
    monkeypatch.setattr("builtins.open", shut)
    new, said = run("x.md")
    assert new == [] and "Not saved. Permission denied" in said and "x.md" in said and "Errno" not in said


def test_project_delete_asks_first(monkeypatch, tmp_path):
    """Found in use 10.2-h13 (b): one wrong id, and the instructions, files and memory of a project were gone."""
    from meshpool_harness import project_store as PS
    t = TUI.Terminal(out=io.StringIO(), width=300, interactive=False)
    me = SimpleNamespace(term=t)
    me._cli = lambda argv: TUI.Session._cli(me, argv)
    pid = PS.create("Wholesale / مخبز", instructions="Answer in French")["id"]
    PS.memory_add(pid, "Mill Hansen delivers on Mondays")

    def run(arg, *answers):
        left = list(answers)

        def typed(*_a):
            if not left:
                raise EOFError                                   # piped, and nothing more comes
            return left.pop(0)
        monkeypatch.setattr("builtins.input", typed)
        t.out.seek(0)
        t.out.truncate()
        TUI.Session.cmd_project(me, arg)
        assert not left, "nobody was asked"
        return t.out.getvalue(), [p["id"] for p in PS.list_projects()]
    for arg in (f"delete {pid}", f'delete "{pid}"', f"--json delete {pid}", f"delete --folder x {pid}"):
        for answers in ((), ("",), ("1",), ("yes",)):
            said, there = run(arg, *answers)
            assert pid in there and "Kept." in said and "Wholesale / مخبز" in said, (arg, answers)
    for answers in ((), ("1",)):
        assert "Kept." in run(f"memory {pid} clear", *answers)[0] and "Mill Hansen" in PS.memory(pid)
    assert "Mill Hansen" in run(f"memory {pid}")[0]                                                          # only looked at: no question
    run(f"memory {pid} clear", "2")
    assert "Mill" not in PS.memory(pid)
    assert "Answer in French" in run(f"show {pid}")[0] and "no longer" not in run("delete p_nobody")[0]       # an id that isn't there asks nothing
    said, there = run(f"delete {pid}", "2")
    assert pid not in there and "deleted" in said
    assert "(no projects)" in run("list")[0] and "(no projects)" in run("")[0]
