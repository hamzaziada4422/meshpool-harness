"""Cloud folders (iCloud Drive, OneDrive), folders macOS keeps closed, and a laptop that sleeps in the middle of a step.
All simulated: errors raised by a patched call, files declared "only in the cloud", a clock that jumps."""
import errno
import os
import sys
import threading
import time
import types
from pathlib import Path

import pytest

from meshpool_harness import checkpoints as CP
from meshpool_harness import cloudfile, docread, errors, fsnames
from meshpool_harness import config as C
from meshpool_harness.agent import core
from meshpool_harness.agent import tidy as TD
from meshpool_harness.core import toolerr
from meshpool_harness.core.tools import ToolError, Workspace
from meshpool_harness.ui import files_api as F
from meshpool_harness.ui import previews as P
from meshpool_harness.ui import workbench as W


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setattr(W, "check_root", lambda r: Path(r).resolve())
    p = tmp_path / "proj"
    p.mkdir()
    (p / "a.txt").write_text("alpha\n")
    return p


@pytest.fixture
def closed(monkeypatch):
    """Folders in this set cannot be listed, as macOS answers for Documents before the person allows it."""
    real, shut = os.scandir, set()

    def scandir(p="."):
        if str(p) in shut:
            raise PermissionError(errno.EPERM, "Operation not permitted", str(p))
        return real(p)
    monkeypatch.setattr(os, "scandir", scandir)
    return shut


@pytest.fixture
def cloud(monkeypatch):
    """Paths in this set are only in the cloud; reading one is counted."""
    away, inodes = set(), {}

    def add(p):
        away.add(os.stat(p).st_ino)
        inodes[os.stat(p).st_ino] = str(p)
    monkeypatch.setattr(fsnames, "online_only", lambda st: st.st_ino in away)
    return types.SimpleNamespace(add=add, away=away)


def _old(p, days=3):
    os.utime(p, (time.time() - days * 86400,) * 2)


def test_what_online_only_reads():
    ns = types.SimpleNamespace
    assert fsnames.online_only(ns(st_flags=0x40000000)) and fsnames.online_only(ns(st_file_attributes=0x400020))
    assert not fsnames.online_only(ns(st_flags=0x20)) and not fsnames.online_only(os.stat("."))
    assert fsnames.placeholder_of(".Plan.pages.icloud") == "Plan.pages" and not fsnames.placeholder_of("a.icloud")


# ---------------------------------------------------------------- Undo
def test_undo_never_deletes_files_of_a_folder_that_was_closed_when_the_turn_began(proj, tmp_path, closed):
    """macOS asks about Documents while the reply runs. Every file in it then looked new, so Undo deleted them all."""
    d = proj / "Private"
    (d / "empty").mkdir(parents=True)
    (d / "will.txt").write_text("mine")
    _old(d / "will.txt")
    closed.add(str(d))
    c = CP.Checkpoints(str(proj), tmp_path / "cp", shared=tmp_path / "sh")
    c.begin_turn("t")
    closed.clear()
    (proj / "a.txt").write_text("agent\n")
    c.end_turn()
    assert [x["path"] for x in c.turns()[-1]["changed"]] == ["a.txt"]
    assert c.revert_to_before(1)["deleted"] == []
    assert (d / "will.txt").read_text() == "mine" and (d / "empty").is_dir() and (proj / "a.txt").read_text() == "alpha\n"


def test_a_turn_in_a_folder_that_cannot_be_read_at_all_is_not_tracked(proj, tmp_path, closed):
    closed.add(str(proj))
    c = CP.Checkpoints(str(proj), tmp_path / "cp", shared=tmp_path / "sh")
    assert c.begin_turn("t") is None
    closed.clear()
    c.end_turn()
    assert not c.turns()


def test_undo_never_deletes_a_file_that_icloud_brought_during_the_turn(proj, tmp_path):
    ph = proj / ".Plan.txt.icloud"
    ph.write_text("placeholder")
    (proj / "Old.txt").write_text("old")
    _old(proj / "Old.txt")
    c = CP.Checkpoints(str(proj), tmp_path / "cp", shared=tmp_path / "sh")
    c.begin_turn("t")
    ph.unlink()                                                  # downloaded
    (proj / "Plan.txt").write_text("the plan")
    _old(proj / "Plan.txt")
    os.rename(proj / "Old.txt", proj / ".Old.txt.icloud")        # and another one sent away to save space
    (proj / "a.txt").write_text("agent\n")
    c.end_turn()
    assert [x["path"] for x in c.turns()[-1]["changed"]] == ["a.txt"]
    c.revert_to_before(1)
    assert (proj / "Plan.txt").read_text() == "the plan" and not (proj / "Old.txt").exists()


def test_undos_scan_does_not_download_a_cloud_folder(proj, tmp_path, cloud, monkeypatch):
    (proj / "big.txt").write_text("in the cloud")
    _old(proj / "big.txt")
    cloud.add(proj / "big.txt")
    read, real = [], CP.Checkpoints._file_sha
    monkeypatch.setattr(CP.Checkpoints, "_file_sha", lambda self, p, *a, **k: (read.append(p.name), real(self, p, *a, **k))[1])
    c = CP.Checkpoints(str(proj), tmp_path / "cp", shared=tmp_path / "sh")
    c.begin_turn("t")
    assert "big.txt" not in read
    cloud.away.clear()                                           # opened by someone: downloaded, not changed
    c.end_turn()
    assert not c.turns()[-1]["changed"]


# ---------------------------------------------------------------- searches
def test_a_closed_folder_is_said_not_shown_as_empty(proj, tmp_path, closed, monkeypatch):
    w = Workspace(str(proj), str(tmp_path / "run"))
    closed.add(str(proj))
    monkeypatch.setattr(sys, "platform", "darwin")
    for out in (w.glob("**/*"), w.grep("alpha")):
        assert "Not a full answer" in out and "Files and Folders" in out and str(proj) in out
    for content in (False, True):
        with pytest.raises(ValueError, match="did not let meshpool read"):
            F.search(str(proj), "a", content)
    closed.clear()
    assert w.glob("**/*") == "a.txt" and F.search(str(proj), "a")["results"]


def test_search_leaves_cloud_files_in_the_cloud_and_says_so(proj, tmp_path, cloud):
    (proj / "b.txt").write_text("alpha too\n")
    cloud.add(proj / "b.txt")
    out = Workspace(str(proj), str(tmp_path / "run")).grep("alpha")
    assert "a.txt:1" in out and "b.txt" not in out and "1 file here is only in the cloud" in out
    assert [x["name"] for x in F._search_lines(proj, "alpha")] == ["a.txt"]


# ---------------------------------------------------------------- reading one
def test_a_cloud_file_that_does_not_arrive_is_a_plain_sentence_and_stop_ends_the_wait(proj, tmp_path, cloud, monkeypatch):
    f = proj / "slow.txt"
    f.write_text("x")
    cloud.add(f)
    go = threading.Event()
    monkeypatch.setattr(cloudfile, "_read", lambda p, job: (go.wait(20), cloudfile._BUSY.pop(str(p), None), job["done"].set()))
    w = Workspace(str(proj), str(tmp_path / "run"))
    w.should_stop = lambda: True
    t0 = time.monotonic()
    for call in (lambda: w.read_file("slow.txt"), lambda: w.edit("slow.txt", "x", "y"), lambda: w.write_file("slow.txt", "y")):
        with pytest.raises(ToolError, match="cloud folder and is not fully on this computer"):
            call()
    monkeypatch.setattr(cloudfile, "WAIT_S", 0.3)
    assert "cloud folder" in docread.extract(f) and "damaged" not in errors.tool_card(docread.extract(f))
    assert time.monotonic() - t0 < 8
    go.set()


def test_a_hanging_download_does_not_hold_the_places_other_chats_read_with(proj, cloud, monkeypatch):
    slow, fast = proj / "slow.csv", proj / "fast.csv"
    slow.write_text("a,b\n1,2\n")
    fast.write_text("c,d\n3,4\n")
    cloud.add(slow)
    go = threading.Event()
    monkeypatch.setattr(cloudfile, "_read", lambda p, job: (go.wait(20), job["done"].set()))
    ts = [threading.Thread(target=docread.extract, args=(slow,), daemon=True) for _ in range(8)]
    [t.start() for t in ts]
    time.sleep(0.3)
    got = []
    t = threading.Thread(target=lambda: got.append(docread.extract(fast)), daemon=True)
    t.start()
    t.join(5)
    go.set()
    assert got and "3" in got[0]


def test_a_read_that_is_refused_while_downloading_is_tried_again(proj, cloud, monkeypatch):
    f = proj / "x.txt"
    f.write_text("here")
    cloud.add(f)
    real, n = open, []

    def flaky(p, *a, **k):
        if str(p) == str(f) and len(n) < 2:
            n.append(1)
            raise OSError(errno.EDEADLK, "Resource deadlock avoided", str(p))
        return real(p, *a, **k)
    monkeypatch.setattr("builtins.open", flaky)
    cloudfile.fetch(f)
    assert len(n) == 2 and str(f) not in cloudfile._BUSY


def test_a_placeholder_is_called_what_it_is(proj, monkeypatch):
    (proj / ".Plan.txt.icloud").write_text("x")
    assert cloudfile.missing(proj / "Plan.txt") and not cloudfile.missing(proj / "a.txt") and not cloudfile.missing(proj / "no")
    with pytest.raises(ValueError, match="cloud folder"):
        monkeypatch.setattr(F.cloudfile, "fetch", lambda p, wait_s=None, _f=cloudfile.fetch: _f(p, 0.2))
        F.read(str(proj), "Plan.txt")


# ---------------------------------------------------------------- the words
def test_the_words_for_a_cloud_file_and_for_macos_saying_no(monkeypatch):
    dead = OSError(errno.EDEADLK, "Resource deadlock avoided")
    assert "cloud folder" in errors.os_error(dead) and "cloud folder" in toolerr.describe(dead, "read_file")
    assert "cloud folder" in P.friendly_error(Path("a.docx"), dead)
    for p in ("/Users/o/Library/Mobile Documents/com~apple~CloudDocs/a.docx", "/Users/o/OneDrive - Acme/a.docx"):
        assert "cloud folder" in errors.os_error(OSError(errno.ETIMEDOUT, "Operation timed out", p))
    nas = errors.os_error(OSError(errno.ETIMEDOUT, "Operation timed out", "/Volumes/nas/q3.xlsx"))
    assert "network drive" in nas and "cloud" not in nas
    assert "server" in errors.os_error(OSError(errno.ETIMEDOUT, "Operation timed out"))        # a connection, as before
    no = PermissionError(errno.EPERM, "Operation not permitted", "/Users/o/Desktop/a.docx")
    assert "Files and Folders" not in errors.os_error(no)
    monkeypatch.setattr(sys, "platform", "darwin")
    for said in (errors.os_error(no), toolerr.describe(no, "read_file"),
                 errors.tool_card("ERROR: PermissionError: [Errno 1] Operation not permitted: '/Users/o/Desktop/a.docx'")):
        assert "macOS did not let meshpool open a.docx" in said and "Files and Folders" in said
    assert "Check its permissions" in errors.os_error(PermissionError(errno.EACCES, "Permission denied", "/x/a"))


def test_a_mac_command_that_macos_refused_says_what_to_do(proj, tmp_path, monkeypatch):
    w = Workspace(str(proj), str(tmp_path / "run"))
    out = "ls: /Users/o/Desktop: Operation not permitted"
    assert "Files and Folders" not in w._where(out, 1, "ls")
    monkeypatch.setattr(sys, "platform", "darwin")
    assert "Files and Folders" in w._where(out, 1, "ls") and not w._where(out, 0, "ls")


# ---------------------------------------------------------------- Finder's environment, and sleep
def test_a_mac_app_from_finder_gives_its_commands_a_utf8_locale(monkeypatch):
    for k in ("LANG", "LC_ALL", "LC_CTYPE"):
        monkeypatch.delenv(k, raising=False)
    assert "LANG" not in C.user_env()
    monkeypatch.setattr(sys, "platform", "darwin")
    assert C.user_env()["LANG"] == "en_US.UTF-8"
    monkeypatch.setenv("LC_ALL", "fr_FR.UTF-8")
    assert "LANG" not in C.user_env()


def test_the_model_is_told_a_macs_own_tools(monkeypatch):
    assert "BSD" not in core._os_name()
    monkeypatch.setattr(core.platform, "system", lambda: "Darwin")
    assert "BSD sed" in core._os_name() and "BSD sed" in core._env_snapshot(Path("."))


@pytest.mark.skipif(os.name == "nt", reason="uses sleep")
def test_a_laptop_that_sleeps_does_not_end_the_running_command(proj, tmp_path, monkeypatch):
    """The lid closes for an hour while a command with a 30-second limit runs: it was killed at wake-up."""
    w = Workspace(str(proj), str(tmp_path / "run"))
    real = time.time
    t0 = real()
    monkeypatch.setattr(time, "time", lambda: real() + (3600 if real() - t0 > 0.8 else 0))
    out = w.bash("sleep 2; echo finished", 30)
    assert "finished" in out and "timed out" not in out
    out = w.bash("sleep 9", 1)
    assert "timed out" in out                                     # an ordinary limit still holds


# ---------------------------------------------------------------- a Mac's own files, and a read-only disk
def test_a_macs_metadata_files_are_not_shown_as_documents(proj, tmp_path):
    import zipfile
    for n in ("Q3.docx", "._Q3.docx", ".DS_Store"):
        (proj / n).write_bytes(b"\0\x05\x16\x07 Q3")
    w = Workspace(str(proj), str(tmp_path / "run"))
    assert w.glob("**/*.docx") == "Q3.docx" and "DS_Store" not in w.glob("**/*") and w.glob("._*") == "._Q3.docx"
    assert [e["name"] for e in F.list_dir(str(proj))["entries"]] == ["a.txt", "Q3.docx"]
    assert [e["name"] for e in W.list_dir(str(proj))["entries"]] == ["a.txt", "Q3.docx"]
    assert [e["name"] for e in F.search(str(proj), "q3")["results"]] == ["Q3.docx"]
    with zipfile.ZipFile(proj / "m.zip", "w") as z:
        for n in ("Q3.docx", "__MACOSX/._Q3.docx", ".DS_Store"):
            z.writestr(n, "x")
    assert "1 file," in docread.extract(proj / "m.zip")


def test_documents_that_are_folders_and_apples_own_formats(proj, tmp_path):
    from meshpool_harness.core import deliver as DL
    (proj / "Notes.pages" / "Data").mkdir(parents=True)
    (proj / "Notes.pages" / "Data" / "img.png").write_text("x")
    (proj / "Notes.pages" / "Index.zip").write_text("x")
    (proj / "Letter.rtfd").mkdir()
    (proj / "Letter.rtfd" / "TXT.rtf").write_text(r"{\rtf1\ansi Dear Sara}")
    import zipfile
    with zipfile.ZipFile(proj / "Plan.key", "w") as z:
        z.writestr("Index/Document.iwa", b"\0\1")
    (proj / "server.key").write_text("-----BEGIN KEY-----\n")
    w = Workspace(str(proj), str(tmp_path / "run"))
    said = w.read_file("Notes.pages")                            # a folder, read like the file (iwork_read.py)
    assert "Pages document" in said and "PDF or Word" in said
    assert "Dear Sara" in w.read_file("Letter.rtfd")
    assert "PDF or PowerPoint" in w.read_file("Plan.key") and "BEGIN KEY" in w.read_file("server.key")
    with pytest.raises(ValueError, match="keeps as a folder"):
        F.read(str(proj), "Notes.pages")
    assert not any("Notes.pages" in p for p in DL.snapshot(proj))
    before, listed = DL.snapshot(proj), TD.snapshot(proj)
    for d in ("shop.app", "site.pages", "x.key"):                 # a person's folders that only have such a name
        (proj / d).mkdir()
        (proj / d / "report.pdf").write_text("x")
    want = {"shop.app/report.pdf", "site.pages/report.pdf", "x.key/report.pdf"}
    assert set(DL.changed_since(before, proj)) == want and TD.snapshot(proj) - listed == want
    with pytest.raises(ToolError, match="use glob"):
        w.read_file("shop.app")


def test_a_write_that_fails_names_the_file_not_a_temporary_one(proj, tmp_path, monkeypatch):
    import tempfile

    def no(*a, **k):
        raise OSError(errno.EROFS, "Read-only file system", str(proj / ".a.txt.x7.tmp"))
    monkeypatch.setattr(tempfile, "mkstemp", no)
    with pytest.raises(OSError) as e:
        Workspace(str(proj), str(tmp_path / "run")).write_file("b.txt", "x")
    assert "b.txt" in str(e.value) and "tmp" not in Path(e.value.filename).name
    assert errors.tool_card("ERROR: " + toolerr.describe(e.value)) == "ERROR: b.txt is on a read-only disk. Save it somewhere else."


@pytest.mark.skipif(os.name == "nt", reason="a login shell")
def test_a_scheduled_task_with_the_app_closed_has_the_terminals_path_and_survives_sleep(tmp_path, monkeypatch):
    """launchd starts it with /usr/bin:/bin: a task that used Homebrew's pandoc worked only while the app was open."""
    from meshpool_harness import assistant as AS
    from meshpool_harness import scheduler_os as SO
    from meshpool_harness.ui import agent_api as A
    from meshpool_harness.ui import desktop as DT
    brew = tmp_path / "brew"
    brew.mkdir()
    (tmp_path / ".profile").write_text(f"export PATH={brew}:$PATH\n")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SHELL", "/bin/sh")
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setattr(DT, "_bundled_tools", lambda: None)
    monkeypatch.setattr(C, "load_into_env", lambda *a, **k: None)
    monkeypatch.setattr(AS, "due", lambda: [{"id": "1", "name": "t"}])
    jump, seen, s = [0], [], types.SimpleNamespace(state="working", polls=0)

    def start(t):
        seen.append(os.environ["PATH"].split(":"))
        return "sid"

    def nap(_s):
        jump[0] += 2 * 3600                       # the Mac sleeps two hours, twice
        s.polls += 1
        if s.polls == 2:
            s.state = "idle"
    real = time.time
    monkeypatch.setattr(A, "run_scheduled", start)
    monkeypatch.setattr(A, "get", lambda sid: s)
    monkeypatch.setattr(time, "time", lambda: real() + jump[0])
    monkeypatch.setattr(time, "sleep", nap)
    monkeypatch.setenv("MESHPOOL_HEADLESS", "")
    assert SO.run_due() == 1 and s.state == "idle"
    assert str(brew) in seen[0] and "/opt/homebrew/bin" in seen[0]
