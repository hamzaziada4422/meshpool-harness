"""Files that antivirus, OneDrive, Excel or Word hold on Windows. Simulated: no Windows here; a held file is an
os.replace or os.open that raises PermissionError, as Windows' do."""
import os
import pathlib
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
    assert not winlock.held(tmp_path / "gone", "nt", opener(set())) and not winlock.held(tmp_path, "nt")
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
    from meshpool_harness.core import tools as T
    monkeypatch.setattr(T, "_WINDOWS", True)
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


def _project(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    for f in ("Budget.xlsx", "notes.md"):
        (root / f).write_text("old")
    cp = CK.Checkpoints(str(root), tmp_path / "store")
    cp.begin_turn("edit both")
    for f in ("Budget.xlsx", "notes.md", "new.md"):
        (root / f).write_text("agent")
    cp.end_turn()
    return root, cp


def _refuse(monkeypatch, name):
    """Replacing or deleting `name` is refused, as when a program shares writing but not deleting."""
    real, unlink, on = fsio._replace, os.unlink, [True]

    def replace(s, d):
        if on[0] and os.path.basename(d) == name:
            raise PermissionError(13, "Permission denied", d)
        return real(s, d)

    def gone(p, *a, **k):
        if on[0] and os.path.basename(p) == name:
            raise PermissionError(13, "Permission denied", str(p))
        return unlink(p, *a, **k)
    monkeypatch.setattr(fsio, "_replace", replace)
    monkeypatch.setattr(os, "unlink", gone)
    if hasattr(pathlib, "_NormalAccessor"):                                       # Python 3.10: Path.unlink kept its own copy
        monkeypatch.setattr(pathlib._NormalAccessor, "unlink", staticmethod(gone))
    return on


def test_an_undo_the_system_stops_half_way_says_what_is_left_and_a_second_one_finishes(tmp_path, monkeypatch):
    root, cp = _project(tmp_path)
    on = _refuse(monkeypatch, "Budget.xlsx")
    with pytest.raises(ValueError) as e:
        cp.revert_to_before(1)
    assert "not finished" in str(e.value) and "Put back: notes.md." in str(e.value) and "Removed: new.md." in str(e.value)
    assert "Not undone: Budget.xlsx." in str(e.value)
    assert [t["n"] for t in cp.turns()] == [1]
    on[0] = False
    r = cp.revert_to_before(1)
    assert r["restored"] == ["Budget.xlsx"] and r["kept"] == [] and cp.turns() == []
    assert (root / "Budget.xlsx").read_text() == "old" == (root / "notes.md").read_text() and not (root / "new.md").exists()


def test_a_file_that_cannot_be_deleted_keeps_the_turn_too(tmp_path, monkeypatch):
    root, cp = _project(tmp_path)
    on = _refuse(monkeypatch, "new.md")
    with pytest.raises(ValueError, match="Not undone: new.md"):
        cp.revert_to_before(1)
    on[0] = False
    assert cp.revert_to_before(1)["deleted"] == ["new.md"] and not (root / "new.md").exists()


def test_a_second_undo_still_spares_what_the_user_changed_in_between(tmp_path, monkeypatch):
    root, cp = _project(tmp_path)
    on = _refuse(monkeypatch, "Budget.xlsx")
    with pytest.raises(ValueError):
        cp.revert_to_before(1)
    (root / "notes.md").write_text("mine")
    on[0] = False
    r = cp.revert_to_before(1)
    assert r["restored"] == ["Budget.xlsx"] and r["kept"] == ["notes.md"] and (root / "notes.md").read_text() == "mine"


def test_held_asks_windows_for_the_right_to_delete(tmp_path, monkeypatch):
    """A program that shares writing but not deleting, or a read-only file that is open: opening it to write says nothing.
    Simulated: a fake CreateFileW result."""
    (tmp_path / "a.xlsx").write_text("x")
    said = []

    def ask(p, flags):
        said.append(p)
        e = PermissionError(13, "in use")
        e.winerror = 32
        raise e
    monkeypatch.setattr(winlock, "_open_to_delete", ask)
    assert winlock.held(tmp_path / "a.xlsx", "nt", tries=2) and len(said) == 2
    monkeypatch.setattr(winlock, "_open_to_delete", lambda p, f: -1)
    assert not winlock.held(tmp_path / "a.xlsx", "nt")
    src = open(winlock.__file__, encoding="utf-8").read()
    assert "CreateFileW(path, 0x00010000, 7," in src                              # DELETE, sharing everything


@pytest.mark.skipif(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() != 0, reason="needs root to change user")
def test_a_patch_on_linux_and_mac_writes_in_place_as_an_ordinary_user(tmp_path):
    """Read-only stays refused, a folder that takes no new files is no trouble, and another owner's file keeps its owner."""
    import subprocess
    import sys
    import tempfile
    from pathlib import Path
    app = Path(CK.__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(dir="/tmp") as top:
        t = Path(top)
        (t / "rd").mkdir()
        for n, m in (("ro", 0o444), ("rd/f", 0o666), ("other", 0o666), ("first", 0o666)):
            (t / n).write_bytes(b"one\ntwo\n")
            os.chmod(t / n, m)
        os.chown(t / "ro", 65534, 65534)
        os.chown(t, 65534, 65534)
        code = f"""
import os, sys, importlib
sys.path.insert(0, {str(app)!r})
from meshpool_harness.core.tools import Workspace
import meshpool_harness.core.applypatch
ws = Workspace({top!r}, {top + "/out"!r})
ws.apply_patch("*** Begin Patch\\n*** Update File: first\\n@@\\n-one\\n+ONE\\n*** End Patch")     # every module is read while
os.setgroups([]); os.setgid(65534); os.setuid(65534)                                        # still root: the checkout may be private
for f in ("ro", "rd/f", "other"):
    try:
        ws.apply_patch(f"*** Begin Patch\\n*** Update File: {{f}}\\n@@\\n-one\\n+ONE\\n*** End Patch"); print(f, "ok")
    except Exception as e:
        print(f, "refused")
"""
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        assert r.stdout.split("\n")[:3] == ["ro refused", "rd/f ok", "other ok"], r.stdout + r.stderr[-800:]
        assert (t / "other").stat().st_uid == 0 and (t / "ro").read_bytes() == b"one\ntwo\n"


def _two_turns(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    for f in ("Budget.xlsx", "notes.md"):
        (root / f).write_text("orig")
    cp = CK.Checkpoints(str(root), tmp_path / "store")
    cp.begin_turn("1")
    (root / "notes.md").write_text("turn one")
    cp.end_turn()
    cp.begin_turn("2")
    for f in ("Budget.xlsx", "notes.md"):
        (root / f).write_text("turn two")
    cp.end_turn()
    return root, cp


def test_after_an_undo_cut_short_an_older_turn_undoes_everything(tmp_path, monkeypatch):
    """What the first Undo put back was taken for the user's own edit: notes.md stayed at turn one's text."""
    root, cp = _two_turns(tmp_path)
    on = _refuse(monkeypatch, "Budget.xlsx")
    with pytest.raises(ValueError):
        cp.revert_to_before(2)
    assert (root / "notes.md").read_text() == "turn one"
    on[0] = False
    cp = CK.Checkpoints(str(root), tmp_path / "store")                            # the app was restarted
    r = cp.revert_to_before(1)
    assert sorted(r["restored"]) == ["Budget.xlsx", "notes.md"] and r["kept"] == []
    assert {(root / f).read_text() for f in ("Budget.xlsx", "notes.md")} == {"orig"}


@pytest.mark.parametrize("how", ["refused", "held"])
def test_a_file_that_can_never_be_replaced_does_not_hold_up_the_rest(tmp_path, monkeypatch, how):
    root, cp = _two_turns(tmp_path)
    on = [True]
    if how == "refused":
        on = _refuse(monkeypatch, "Budget.xlsx")
    else:
        monkeypatch.setattr(winlock, "held", lambda p: on[0] and os.path.basename(p) == "Budget.xlsx")
    with pytest.raises(ValueError):
        cp.revert_to_before(2)
    r = cp.revert_to_before(2)                                                    # the second time it goes on
    assert r["kept"] == ["Budget.xlsx"] and any("Budget.xlsx" in n for n in r["notes"])
    assert [t["n"] for t in cp.turns()] == [1] and (root / "notes.md").read_text() == "turn one"
    assert (__import__("pathlib").Path(r["backup"]) / "not put back" / "Budget.xlsx").read_text() == "orig"
    on[0] = False
    assert sorted(cp.revert_to_before(1)["restored"]) == ["Budget.xlsx", "notes.md"]          # and is tried once more
    assert (root / "Budget.xlsx").read_text() == "orig" == (root / "notes.md").read_text()


def test_a_new_message_makes_the_next_undo_say_it_again(tmp_path, monkeypatch):
    root, cp = _two_turns(tmp_path)
    _refuse(monkeypatch, "Budget.xlsx")
    with pytest.raises(ValueError):
        cp.revert_to_before(2)
    cp.begin_turn("3")
    (root / "new.md").write_text("three")
    cp.end_turn()
    with pytest.raises(ValueError, match="Not undone: Budget.xlsx"):
        cp.revert_to_before(2)


def _undo_twice_without_budget(cp, monkeypatch):
    on = _refuse(monkeypatch, "Budget.xlsx")
    with pytest.raises(ValueError):
        cp.revert_to_before(2)
    assert cp.revert_to_before(2)["kept"] == ["Budget.xlsx"]
    on[0] = False


def _agent_changes_budget(root, cp):
    cp.begin_turn("3")
    (root / "Budget.xlsx").write_text("turn three")
    cp.end_turn()


def test_undo_gives_back_the_persons_own_edit_made_after_an_undo_that_went_on_without_the_file(tmp_path, monkeypatch):
    root, cp = _two_turns(tmp_path)
    _undo_twice_without_budget(cp, monkeypatch)
    (root / "Budget.xlsx").write_text("mine")
    _agent_changes_budget(root, cp)
    cp.revert_to_before(1)
    assert (root / "Budget.xlsx").read_text() == "mine" and (root / "notes.md").read_text() == "orig"


def test_with_no_edit_in_between_the_same_undo_goes_back_to_the_start(tmp_path, monkeypatch):
    root, cp = _two_turns(tmp_path)
    _undo_twice_without_budget(cp, monkeypatch)
    _agent_changes_budget(root, cp)
    cp.revert_to_before(1)
    assert (root / "Budget.xlsx").read_text() == "orig" == (root / "notes.md").read_text()
