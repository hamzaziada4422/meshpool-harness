"""Files that antivirus, OneDrive, Excel or Word hold on Windows. Simulated: no Windows here; a held file is an
os.replace or os.open that raises PermissionError, as Windows' do."""
import os
import types

import pytest

from meshpool_harness import checkpoints as CK
from meshpool_harness import fsio, winlock
from meshpool_harness.core import deliver
from meshpool_harness.core.tools import ToolError, Workspace


def busy(times, winerror=5):
    """An os.replace that a scanner blocks `times` times, then lets through."""
    left = [times]

    def replace(src, dst, **kw):
        if left[0]:
            left[0] -= 1
            e = PermissionError(13, "Access is denied")
            e.winerror = winerror
            raise e
        return os.replace(src, dst, **kw)
    return replace, left


def test_every_rename_waits_for_a_scan_to_let_go(tmp_path):
    (tmp_path / "a.tmp").write_text("new")
    (tmp_path / "a").write_text("old")
    fn, left = busy(4)
    mod = types.SimpleNamespace(replace=fn, rename=fn)
    assert winlock.install("nt", mod) and winlock.install("nt", mod)              # a second time wraps nothing more
    assert mod.replace._mh_raw is fn
    mod.replace(tmp_path / "a.tmp", tmp_path / "a")
    assert (tmp_path / "a").read_text() == "new" and left == [0]
    assert winlock.install("posix", types.SimpleNamespace(replace=fn, rename=fn)) is False


def test_a_file_really_open_in_excel_is_still_refused_soon(tmp_path, monkeypatch):
    monkeypatch.setattr(winlock, "WAIT_S", 0.2)
    fn, left = busy(10 ** 6)
    mod = types.SimpleNamespace(replace=fn, rename=fn)
    winlock.install("nt", mod)
    with pytest.raises(PermissionError):
        mod.replace(tmp_path / "a.tmp", tmp_path / "a")
    assert 10 ** 6 - left[0] < 10
    (tmp_path / "dir").mkdir()
    n = left[0]
    with pytest.raises(PermissionError):
        mod.replace(tmp_path / "a.tmp", tmp_path / "dir")
    assert n - left[0] == 1                                                       # a folder in the way: no wait


def test_the_loops_that_already_wait_do_not_wait_twice(tmp_path, monkeypatch):
    fn, left = busy(0)
    calls = []
    slow = winlock._patient(lambda *a, **k: calls.append(1) or fn(*a, **k))
    monkeypatch.setattr(fsio.os, "replace", slow)
    monkeypatch.setattr(slow, "_mh_raw", lambda s, d: calls.append("raw") or os.rename(s, d))
    fsio.atomic_write_text(tmp_path / "x", "1")
    assert calls == ["raw"]


def opener(held):
    def open_(p, flags, *a):
        if os.path.basename(p) in held:
            raise PermissionError(13, "Permission denied", p)
        return os.open(p, flags & ~0o100000 if flags & 0o100000 else flags)
    return open_


def test_held_tells_a_locked_file_from_a_free_one(tmp_path):
    (tmp_path / "a.xlsx").write_text("x")
    assert winlock.held(tmp_path / "a.xlsx", "nt", opener({"a.xlsx"}), tries=2)
    assert not winlock.held(tmp_path / "a.xlsx", "nt", opener(set()))
    assert not winlock.held(tmp_path / "gone", "nt") and not winlock.held(tmp_path, "nt")
    assert not winlock.held(tmp_path / "a.xlsx", "posix", opener({"a.xlsx"}))


def test_undo_with_a_file_open_in_excel_changes_nothing_and_can_be_done_again(tmp_path, monkeypatch):
    """Before: the free file went back, the locked one stayed, and the turn left the list, so it could never be undone."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "Budget.xlsx").write_text("old")
    (root / "notes.md").write_text("old")
    cp = CK.Checkpoints(str(root), tmp_path / "store")
    cp.begin_turn("edit both")
    (root / "Budget.xlsx").write_text("agent")
    (root / "notes.md").write_text("agent")
    (root / "new.md").write_text("agent")
    cp.end_turn()
    open_in_excel = {"Budget.xlsx"}
    monkeypatch.setattr(winlock, "held", lambda p: os.path.basename(p) in open_in_excel)
    with pytest.raises(ValueError, match="Budget.xlsx is open in another program.*Nothing was changed"):
        cp.revert_to_before(1)
    assert (root / "notes.md").read_text() == "agent" and (root / "new.md").exists()
    assert cp.revert_to_before(1, dry=True)["restore"] == ["Budget.xlsx", "notes.md"]
    open_in_excel.clear()                                                         # the user closes Excel
    r = cp.revert_to_before(1)
    assert sorted(r["restored"]) == ["Budget.xlsx", "notes.md"] and r["deleted"] == ["new.md"]
    assert (root / "Budget.xlsx").read_text() == "old"


def test_a_patch_waits_for_a_scan_and_keeps_line_endings(tmp_path, monkeypatch):
    (tmp_path / "a.txt").write_bytes(b"one\r\ntwo\r\n")
    ws = Workspace(str(tmp_path), str(tmp_path / "out"))
    n = []
    real = fsio._replace
    monkeypatch.setattr(fsio, "_replace", lambda s, d: n.append(d) or real(s, d))
    ws.apply_patch("*** Begin Patch\n*** Update File: a.txt\n@@\n-one\n+ONE\n*** End Patch")
    assert (tmp_path / "a.txt").read_bytes() == b"ONE\r\ntwo\r\n" and len(n) == 1

    def locked(s, d):
        raise PermissionError(13, "Permission denied", d)
    monkeypatch.setattr(fsio, "_replace", locked)
    with pytest.raises(ToolError, match="a.txt"):
        ws.apply_patch("*** Begin Patch\n*** Update File: a.txt\n@@\n-two\n+TWO\n*** End Patch")
    assert (tmp_path / "a.txt").read_bytes() == b"ONE\r\ntwo\r\n"


def test_a_file_that_cannot_be_saved_to_downloads_does_not_talk_about_macos(tmp_path, monkeypatch):
    f = tmp_path / "deck.csv"
    f.write_text("a,b\n1,2\n")
    monkeypatch.setattr(deliver.os, "replace", lambda s, d: (_ for _ in ()).throw(PermissionError(13, "denied")))
    monkeypatch.setattr(deliver.sys, "platform", "win32")
    with pytest.raises(deliver.SaveError) as e:
        deliver.save_to_downloads(f, tmp_path / "Downloads")
    assert "macOS" not in str(e.value) and "deck.csv" in str(e.value)


def test_a_deck_open_in_powerpoint_is_not_called_a_folder_problem():
    """Windows gives a sharing violation the errno of "not allowed", so the report blamed the folder."""
    from meshpool_harness.agent import office_jobs as OJ
    e = PermissionError(13, "The process cannot access the file")
    assert OJ._why_not_saved(e) == "the folder does not allow saving there"
    e.winerror = 32
    assert OJ._why_not_saved(e) == "another program is using the file"
