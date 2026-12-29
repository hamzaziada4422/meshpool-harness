"""What Undo costs around each tool call. A command that may write is wrapped in two walks of the whole folder: in a folder of
5,000 files that was half a second for each call, most of it spent on building path objects and on forcing a note that only
says "this chat is working here now" to disk four times."""
import os
import random
import stat
import sys
from pathlib import Path

import pytest

from meshpool_harness import checkpoints as ck
from meshpool_harness import fsio
from meshpool_harness.checkpoints import Checkpoints


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))


def _cp(tmp_path, root):
    cp = Checkpoints(str(root), tmp_path / "chat1", mode="journal", shared=tmp_path / "shared")
    cp.begin_turn("work")
    return cp


def _tree(tmp_path, n=60):
    root = tmp_path / "proj"
    for i in range(n):
        p = root / f"d{i % 6}" / f"f{i}.txt"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x%d" % i)
        os.utime(p, (1e9, 1e9))
    return root


def test_a_command_that_changes_nothing_forces_nothing_to_disk(tmp_path, monkeypatch):
    cp = _cp(tmp_path, _tree(tmp_path))
    with cp.tool("shell", {"command": "make"}):
        pass
    forced = []
    monkeypatch.setattr(fsio.os, "fsync", lambda fd: forced.append(fd))
    with cp.tool("shell", {"command": "make"}):
        assert len(fsio.read_json(tmp_path / "shared" / "windows.json", {})) == 1      # other chats still see this one
    assert fsio.read_json(tmp_path / "shared" / "windows.json", {}) == {}
    assert not forced


def test_what_a_command_wrote_is_still_forced_to_disk(tmp_path, monkeypatch):
    root = _tree(tmp_path)
    cp = _cp(tmp_path, root)
    forced, real = [], os.fsync
    monkeypatch.setattr(fsio.os, "fsync", lambda fd: (forced.append(fd), real(fd)))
    with cp.tool("shell", {"command": "make"}):
        (root / "new.txt").write_bytes(b"made")
    assert forced and [c["path"] for c in cp.turns()[0]["changed"]] == ["new.txt"]


def test_a_walk_makes_no_path_object_for_each_file(tmp_path, monkeypatch):
    cp = _cp(tmp_path, _tree(tmp_path))
    cp._scan()
    made, real = [], Path.__truediv__
    monkeypatch.setattr(Path, "__truediv__", lambda self, k: (made.append(k), real(self, k))[1])
    assert len(cp._scan()) == 60
    assert len(made) < 30, len(made)                          # some for each folder, none for each file


RULES = ["*.log", "/out", "tmp/", "docs/*.pdf", "a/b", "[Bb]in/", "*.tmp.*", "x?z", "data/raw/", "!keep.log", "# note", "", "**/gen", "we[ird", "CAPS", "(a|b).txt"]


def test_the_ignore_rules_mean_what_they_meant(tmp_path):
    (tmp_path / ".gitignore").write_text("\n".join(RULES), encoding="utf-8")
    rules = ck._ignore_rules(tmp_path)
    parts = ["a", "b", "out", "tmp", "docs", "x.pdf", "e.log", "keep.log", "Bin", "bin", "q.tmp.1", "xyz", "data", "raw", "gen",
             "we[ird", "caps", "CAPS", "(a|b).txt", "a.txt", "new\nline.log", "\u0645\u0644\u0641.log"]
    rnd, hits, skip = random.Random(4), 0, ck._ignorer(rules)
    for _ in range(4000):
        rel = "/".join(rnd.choices(parts, k=rnd.randint(1, 3)))
        for is_dir in (True, False):
            assert skip(rel, is_dir) == ck._ignored(rel, is_dir, rules), (rel, is_dir)
            hits += skip(rel, is_dir)
    assert 1000 < hits < 7000
    assert not ck._ignorer([])("a/b", False)


@pytest.mark.skipif(sys.platform == "win32", reason="links and permission bits")
def test_a_walk_sees_every_kind_of_entry(tmp_path):
    root = _tree(tmp_path, 3)
    (root / ".gitignore").write_text("secret/\n*.log\n")
    for d in ("secret", "node_modules", "target"):
        (root / d).mkdir()
        (root / d / "in.txt").write_text("in")
    (root / "e.log").write_text("log")
    (root / "run.sh").write_text("#!/bin/sh\n")
    os.chmod(root / "run.sh", 0o755)
    os.symlink("run.sh", root / "link.sh")
    os.symlink("secret", root / "linkdir")
    os.mkfifo(root / "pipe")
    dirs = set()
    got = _cp(tmp_path, root)._scan(dirs=dirs)
    assert {k: v for k, v in got.items() if v.startswith("!")} == {
        "secret/": "!ignored", "e.log": "!ignored", "link.sh": "!link", "linkdir/": "!link", "pipe": "!special"}
    assert set(got) - {k for k, v in got.items() if v.startswith("!")} == {
        ".gitignore", "run.sh", "target/in.txt", "d0/f0.txt", "d1/f1.txt", "d2/f2.txt"}
    assert got["run.sh"].endswith(":755") and dirs == {"target", "d0", "d1", "d2"}
    assert stat.S_IMODE((root / "run.sh").stat().st_mode) == 0o755


def test_ignore_rules_are_made_ready_once_while_they_stay_the_same(monkeypatch):
    """A list of 5,000 generated paths took 0.1 s to make ready, twice for each command."""
    made, real = [], ck.fnmatch.translate
    monkeypatch.setattr(ck.fnmatch, "translate", lambda p: (made.append(p), real(p))[1])
    rules = [("*.once", False), ("gen/once", True)]
    assert ck._ignorer(rules)("a.once", False) and made
    made.clear()
    assert ck._ignorer(list(rules))("a.once", False) and not made
    assert not ck._ignorer(rules[1:])("a.once", False) and made
