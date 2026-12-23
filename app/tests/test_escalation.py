import subprocess
from meshpool_harness.core.client import MockClient, tool_call
from engines.code.engine import restore, snapshot, solve

T = "python -m pytest -q tests"
BIN = bytes(range(256)) * 4                                   # not valid UTF-8, has NUL bytes


def _repo(tmp_path, monkeypatch):
    (tmp_path / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (tmp_path / "util.py").write_text("X = 1\n")
    (tmp_path / "logo.bin").write_bytes(b"\x89PNG\x00old")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_calc.py").write_text("from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n")
    subprocess.run("git init -q && git add -A && git -c user.email=x@y -c user.name=x commit -qm init", shell=True, cwd=tmp_path)
    # the user's own work, not committed: an edit, a staged edit, an untracked module, binary files
    (tmp_path / "util.py").write_text("X = 2  # mine\n")
    (tmp_path / "logo.bin").write_bytes(BIN)
    subprocess.run(["git", "add", "logo.bin"], cwd=tmp_path)
    (tmp_path / "notes.py").write_text("TODO = 'keep me'\n")
    (tmp_path / "data.bin").write_bytes(BIN[::-1])
    monkeypatch.setenv("MH_TESTCMD", "0"); monkeypatch.setenv("MH_MAX_SECONDS", "3600")
    monkeypatch.setenv("MH_ESCALATE", "1")                          # off by default; this tests the escalation itself
    return tmp_path


def _user_state_kept(d):
    assert (d / "util.py").read_text() == "X = 2  # mine\n"
    assert (d / "logo.bin").read_bytes() == BIN and (d / "data.bin").read_bytes() == BIN[::-1]
    assert (d / "notes.py").read_text() == "TODO = 'keep me'\n"
    staged = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=d, capture_output=True, text=True).stdout
    assert staged.split() == ["logo.bin"]


# attempt 1 never finishes, and on the way damages the user's files (edit, delete, binary write, new file)
FIRST = [tool_call("read_file", {"path": "calc.py"}, cid="a1"),
         tool_call("edit", {"path": "calc.py", "old": "a - b", "new": "a * b"}, cid="a2"),
         tool_call("bash", {"command": "rm notes.py; printf 'x' >> logo.bin; echo 'X = 3' > util.py; "
                                       "printf 'junk' > data.bin; echo 'y = 1' > scratch.py"}, cid="a3"),
         tool_call("glob", {"pattern": "*"}, cid="a4")]


def test_escalation_resets_to_the_users_state_and_retries(tmp_path, monkeypatch):
    d = _repo(tmp_path, monkeypatch)
    second = [tool_call("read_file", {"path": "calc.py"}, cid="b1"),
              tool_call("edit", {"path": "calc.py", "old": "a - b", "new": "a + b"}, cid="b2"),
              tool_call("run_tests", {"command": T}, cid="b3"),
              tool_call("finish", {"answer": "fixed", "evidence": [T]}, cid="b4")]
    out = solve("fix add", workdir=str(d), task_id="t", max_turns=4, client=MockClient(FIRST + second))
    assert out["attempts"] == 2 and out["ok"]
    assert "a + b" in (d / "calc.py").read_text()             # second attempt started from the user's state
    assert not (d / "scratch.py").exists()                     # attempt 1's new file is gone
    _user_state_kept(d)
    assert (d / ".run" / "attempt1.patch").read_bytes().count(b"GIT binary patch") >= 1


def test_empty_second_attempt_restores_attempt_one(tmp_path, monkeypatch):
    d = _repo(tmp_path, monkeypatch)
    idle = [tool_call("glob", {"pattern": "*.py"}, cid=f"b{i}") for i in range(4)]
    out = solve("fix add", workdir=str(d), task_id="t", max_turns=4, client=MockClient(FIRST + idle))
    assert out["attempts"] == 2 and not out["ok"]
    assert "a * b" in (d / "calc.py").read_text() and (d / "scratch.py").exists()
    assert not (d / "notes.py").exists() and (d / "data.bin").read_bytes() == b"junk"


def test_snapshot_restore_round_trip(tmp_path, monkeypatch):
    d = _repo(tmp_path, monkeypatch)
    snap = snapshot(str(d))
    (d / "notes.py").unlink()
    (d / "logo.bin").write_bytes(b"changed")
    (d / "new_dir").mkdir()
    (d / "new_dir" / "n.py").write_text("n = 1\n")
    subprocess.run(["git", "add", "-A"], cwd=d)
    assert restore(str(d), snap)
    assert not (d / "new_dir" / "n.py").exists()
    _user_state_kept(d)


def test_a_snapshot_does_not_write_the_projects_index(tmp_path):
    """git 2.53 writes the index again when asked for its tree; the snapshot then missed an edit (see below)."""
    import os
    import subprocess
    from engines.code.engine import snapshot
    for a in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=tmp_path, check=True, capture_output=True)
        (tmp_path / "a.txt").write_text("one\n") if a[0] == "init" else None
    ix = tmp_path / ".git" / "index"
    os.utime(ix, (1_700_000_000, 1_700_000_000))
    was = ix.read_bytes()
    assert snapshot(str(tmp_path))
    assert ix.stat().st_mtime == 1_700_000_000 and ix.read_bytes() == was


def test_snapshot_sees_a_same_size_edit_made_in_the_same_second(tmp_path):
    """The snapshot copies git's index for its stat cache. A fresh timestamp on the copy made git trust every cached
    entry, so "a - b" changed to "a * b" with the same size and mtime looked unchanged (the CI flake behind
    test_empty_second_attempt_restores_attempt_one). Deterministic: the edit keeps the file's exact mtime."""
    import os
    import subprocess
    from engines.code.engine import snapshot
    d = tmp_path / "r"
    d.mkdir()
    g = lambda *a: subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=d, check=True,  # noqa: E731
                                  capture_output=True)
    g("init", "-q")
    f = d / "calc.py"
    f.write_text("def add(a, b):\n    return a - b\n")
    g("add", "-A")
    g("commit", "-qm", "base")
    t = 1_700_000_000
    os.utime(f, (t, t))
    g("update-index", "--refresh")
    os.utime(d / ".git" / "index", (t, t))             # file and index stamped in the same second
    before = snapshot(str(d))
    f.write_text("def add(a, b):\n    return a * b\n")   # same size
    os.utime(f, (t, t))
    after = snapshot(str(d))
    assert before and after and before[0] != after[0]
