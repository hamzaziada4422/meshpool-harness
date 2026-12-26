"""When Undo can't keep a copy of a file (no room on the disk, not allowed, too large), the file is not written over before
the person said yes; what a program wrote before anyone could know is named in the reply; and Undo names every file it
can't bring back, with the true reason. Invented names."""
from __future__ import annotations

import errno
import json
import os
import re

import pytest

from meshpool_harness import checkpoints as C
from meshpool_harness import fsio
from meshpool_harness.agent.core import Agent
from meshpool_harness.ui.agent_api import undo_message

SCANS = [f"Scan {i}.bin" for i in (1, 2, 3)]


@pytest.fixture
def folder(tmp_path, monkeypatch):
    C._LAST_GC.clear()
    d = tmp_path / "Larkfield"
    d.mkdir()
    for i, n in enumerate(SCANS):
        (d / n).write_bytes(bytes([65 + i]) * 4000)
    (d / "notes.md").write_text("small\n")
    for p in d.iterdir():
        os.utime(p, (1_700_000_000, 1_700_000_000))
    return d


def no_room(monkeypatch, room=0, code=errno.ENOSPC):
    """The disk with meshpool's data takes `room` more of the scans' copies."""
    left, real = [room], fsio.atomic_write_bytes

    def write(path, data, **k):
        if "objects" in str(path) and len(data) > 14:            # not the small notes
            if left[0] <= 0:
                raise OSError(code, os.strerror(code), str(path))
            left[0] -= 1
        return real(path, data, **k)
    monkeypatch.setattr(fsio, "atomic_write_bytes", write)
    return left


def agent(folder, tmp_path, answer=("no", ""), mode="auto"):
    asked = []

    def approve(kind, title, detail, scope=""):
        asked.append(title + "\n" + str(detail))
        return answer
    a = Agent(str(folder), mode=mode, approve=approve if answer else None)
    a.checkpoint = C.Checkpoints(str(folder), tmp_path / "chat", mode="journal", shared=tmp_path / "shared")
    said = []
    a.emit = lambda e: said.append(e)
    a.checkpoint.begin_turn("Bring it up to date")
    return a, asked, said


def run(a, name, **args):
    c = {"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
    out = a._run_tool(c)
    return out if isinstance(out, str) else json.dumps(out, ensure_ascii=False, default=str)


CUT = "for i in 1 2 3; do head -c 100 \"Scan $i.bin\" > x && cat x > \"Scan $i.bin\"; done"
STATE = lambda d: {p.name: p.read_bytes() for p in sorted(d.iterdir()) if p.is_file()}  # noqa: E731


@pytest.mark.parametrize("name,args", [("bash", {"command": CUT}), ("write_file", {"path": "Scan 2.bin", "content": "new"})])
def test_the_person_is_asked_before_a_file_without_a_copy_is_written_over(folder, tmp_path, monkeypatch, name, args):
    start = STATE(folder)
    no_room(monkeypatch)
    a, asked, _ = agent(folder, tmp_path)
    run(a, name, **args)
    a.checkpoint.end_turn()
    assert STATE(folder) == start
    assert len(asked) == 1 and asked[0].startswith("There is no room to keep a copy of Scan ")
    assert "so this change couldn't be undone. Go ahead?" in asked[0] and "Scan 2.bin" in asked[0]
    assert not a.checkpoint.turns()[-1]["changed"]


def test_a_yes_goes_ahead_and_is_not_asked_again_for_the_same_files(folder, tmp_path, monkeypatch):
    no_room(monkeypatch)
    a, asked, said = agent(folder, tmp_path, answer=("yes", ""))
    run(a, "bash", command=CUT)
    run(a, "bash", command="echo x >> 'Scan 1.bin'")
    a.checkpoint.end_turn()
    assert len(asked) == 1 and (folder / "Scan 2.bin").stat().st_size < 200
    r = a.checkpoint.revert_to_before(1)
    assert set(SCANS) <= set(r["kept"])


@pytest.mark.parametrize("how", ["nobody there", "never asks"])
def test_where_nobody_is_asked_the_step_stops_and_says_so(folder, tmp_path, monkeypatch, how):
    start = STATE(folder)
    no_room(monkeypatch, room=1)
    a, asked, said = agent(folder, tmp_path, answer=None if how == "nobody there" else ("yes", ""), mode="auto" if how == "nobody there" else "bypass")
    out = run(a, "bash", command=CUT)
    assert STATE(folder) == start and not asked
    assert re.search(r"There is no room to keep a copy of Scan \d\.bin and Scan \d\.bin, so", out) and "couldn't be undone" in out and "nothing was changed" in out.lower()
    told = [e["text"] for e in said if e.get("type") == "status"]
    assert len(told) == 1 and "no room" in told[0] and "nothing was changed" in told[0]      # the person, not only the model


def test_what_only_reads_is_not_asked_about(folder, tmp_path, monkeypatch):
    no_room(monkeypatch)
    a, asked, _ = agent(folder, tmp_path)
    run(a, "bash", command="ls -la")
    run(a, "read_file", path="notes.md")
    run(a, "write_file", path="notes.md", content="new\n")       # its own copy fits
    run(a, "write_file", path="new.md", content="new\n")
    assert asked == [] and (folder / "notes.md").read_text() == "new\n"


def test_a_file_too_large_for_a_copy_is_asked_about_when_the_step_names_it(folder, tmp_path, monkeypatch):
    start = STATE(folder)
    monkeypatch.setattr(C, "MAX_FILE", 1000)
    monkeypatch.setattr(C, "MAX_BIG", 1000)
    a, asked, _ = agent(folder, tmp_path)
    run(a, "write_file", path="Scan 2.bin", content="new")
    run(a, "bash", command="echo x > 'Scan 1.bin'")
    assert STATE(folder) == start and len(asked) == 2 and all("too large to keep a copy of" in x for x in asked)
    run(a, "bash", command="echo x > other.txt")
    assert len(asked) == 2 and (folder / "other.txt").exists()


def test_the_question_is_not_a_time_in_which_the_persons_work_is_booked(folder, tmp_path, monkeypatch):
    no_room(monkeypatch)
    a, asked, _ = agent(folder, tmp_path, answer=("yes", ""))

    def approve(kind, title, detail, scope=""):
        (folder / "notes.md").write_text("the person's own words\n")
        return "yes", ""
    a.approve = approve
    run(a, "bash", command="echo hello > made.txt")
    a.checkpoint.end_turn()
    a.checkpoint.revert_to_before(1)
    assert (folder / "notes.md").read_text() == "the person's own words\n" and not (folder / "made.txt").exists()


@pytest.mark.parametrize("mode", ["scan", "journal"])
@pytest.mark.parametrize("code,why", [(errno.ENOSPC, "there was no room to keep a copy of it"),
                                      (errno.EACCES, "meshpool wasn't allowed to save a copy of it"),
                                      (errno.EIO, "a copy of it couldn't be saved")])
def test_undo_names_every_file_it_cannot_bring_back_with_the_true_reason(folder, tmp_path, monkeypatch, mode, code, why):
    start = STATE(folder)
    left = no_room(monkeypatch, room=1, code=code)
    cp = C.Checkpoints(str(folder), tmp_path / "chat", mode=mode, shared=tmp_path / "shared")
    cp.begin_turn("t")
    with cp.tool("bash", {}):
        for n in SCANS:
            (folder / n).write_bytes((folder / n).read_bytes()[:2000])
    lost = cp.lost() if mode == "journal" else None
    cp.end_turn()
    lost = lost or cp.lost()
    assert len(lost) == 2 and all(why in x for x in lost.values())     # the copy that fitted is of whichever came first
    kept_one = next(n for n in SCANS if n not in lost)
    left[0] = 99                                                  # there is room again
    cp = C.Checkpoints(str(folder), tmp_path / "chat", mode=mode, shared=tmp_path / "shared")
    r = cp.revert_to_before(1)
    assert STATE(folder)[kept_one] == start[kept_one] and sorted(r["kept"]) == sorted(lost)
    e = undo_message(r)
    said = json.dumps(e, ensure_ascii=False)
    for n in lost:
        assert any(x.startswith(n + ": ") and why in x for x in r["notes"]) and n in e[0], said
    assert "after the agent's edit" not in said


def test_room_that_comes_back_changes_nothing_by_itself(folder, tmp_path, monkeypatch):
    left = no_room(monkeypatch)
    cp = C.Checkpoints(str(folder), tmp_path / "chat", mode="journal", shared=tmp_path / "shared")
    cp.begin_turn("t")
    with cp.tool("bash", {}):
        left[0] = 99
        (folder / "notes.md").write_text("x")
    cp.end_turn()
    assert [c["path"] for c in cp.turns()[-1]["changed"]] == ["notes.md"]
    start = STATE(folder)
    cp.begin_turn("t")
    with cp.tool("bash", {}):
        (folder / "Scan 1.bin").unlink()
    cp.end_turn()
    assert cp.revert_to_before(2)["kept"] == [] and STATE(folder) == start


@pytest.mark.parametrize("half", [b"", b"half a co"])
def test_half_a_copy_is_no_copy(folder, tmp_path, monkeypatch, half):
    """The disk took part of it and said nothing (a full network disk, a power cut)."""
    start, real = STATE(folder), fsio.atomic_write_bytes

    def write(path, data, **k):
        return real(path, half if "objects" in str(path) and len(data) > 14 else data, **k)
    monkeypatch.setattr(fsio, "atomic_write_bytes", write)
    a, asked, _ = agent(folder, tmp_path)
    run(a, "write_file", path="Scan 2.bin", content="new")
    assert STATE(folder) == start and len(asked) == 1
    monkeypatch.setattr(fsio, "atomic_write_bytes", real)
    a.checkpoint.end_turn()
    a.checkpoint.begin_turn("again")
    run(a, "write_file", path="Scan 2.bin", content="new")
    assert len(asked) == 1 and (folder / "Scan 2.bin").read_text() == "new"
    a.checkpoint.end_turn()
    a.checkpoint.revert_to_before(2)
    assert STATE(folder) == start


def test_a_half_copy_from_before_is_made_again_before_its_file_is_written_over(folder, tmp_path):
    a, asked, _ = agent(folder, tmp_path)
    run(a, "bash", command="true > x.txt")
    a.checkpoint.end_turn()
    start = STATE(folder)
    for p in (tmp_path / "shared" / "objects").rglob("*"):
        if p.is_file():
            p.write_bytes(p.read_bytes()[:9])
    a.checkpoint.begin_turn("again")
    run(a, "write_file", path="Scan 2.bin", content="new")
    a.checkpoint.end_turn()
    r = a.checkpoint.revert_to_before(2)
    assert r["kept"] == [] and STATE(folder) == start


def test_what_a_program_wrote_is_told_in_the_same_step(folder, tmp_path, monkeypatch):
    """A file nobody could know it would touch: too large for a copy, and not named by the command."""
    monkeypatch.setattr(C, "MAX_FILE", 1000)
    monkeypatch.setattr(C, "MAX_BIG", 1000)
    a, asked, said = agent(folder, tmp_path)
    out = run(a, "bash", command="for f in *.bin; do echo x > \"$f\"; done")
    told = [e["text"] for e in said if e.get("type") == "status"]
    assert asked == [] and len(told) == 1
    for n in SCANS:
        assert n in out and n in told[0]
    assert "can't be undone" in told[0] and "too large" in told[0]


def test_the_same_length_and_date_do_not_hide_a_change(folder, tmp_path):
    start = STATE(folder)
    for mode in ("scan", "journal"):
        cp = C.Checkpoints(str(folder), tmp_path / mode, mode=mode, shared=tmp_path / "shared")
        cp.begin_turn("t")
        with cp.tool("bash", {}):
            st = (folder / "Scan 1.bin").stat()
            (folder / "Scan 1.bin").write_bytes(b"z" * 4000)
            os.utime(folder / "Scan 1.bin", ns=(st.st_atime_ns, st.st_mtime_ns))
        cp.end_turn()
        cp.revert_to_before(1)
        assert STATE(folder) == start
