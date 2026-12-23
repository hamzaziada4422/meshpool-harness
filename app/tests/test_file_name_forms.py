"""One file with two spellings of its name: the composed and decomposed Unicode forms (macOS programs, zips made on a
Mac and cloud folders write the second), and upper and lower case on a Mac's disk. The second is simulated here: a
patched look-up finds a name in any case and form, as APFS does."""
import os
import time
import unicodedata
from pathlib import Path

import pytest

from meshpool_harness import checkpoints as CP
from meshpool_harness import fsnames
from meshpool_harness.agent import core
from meshpool_harness.agent import tidy as TD
from meshpool_harness.core import dangerous as DG
from meshpool_harness.core import deliver as DL
from meshpool_harness.core import permrules as PR
from meshpool_harness.core.tools import Workspace
from meshpool_harness.ui import files_api as F
from meshpool_harness.ui import workbench as W

NAMES = ["Résumé.txt", "تقرير أسبوعي.txt", "한국어.txt"]


def nfd(s):
    return unicodedata.normalize("NFD", s)


def nfc(s):
    return unicodedata.normalize("NFC", s)


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setattr(W, "check_root", lambda r: Path(r).resolve())
    p = tmp_path / "proj"
    p.mkdir()
    for n in NAMES:
        (p / nfd(n)).write_text("old line about café\n", encoding="utf-8")
    if nfd(NAMES[0]) not in os.listdir(p):
        pytest.skip("this disk changes names itself")
    return p


@pytest.fixture
def mac_disk(monkeypatch):
    """Simulated: every look-up of fsnames finds a name in any case and Unicode form."""
    real = os.path.lexists

    def lexists(p):
        p = str(p)
        if real(p):
            return True
        d, n = os.path.split(p)
        return bool(n) and lexists(d) and os.path.isdir(d) and any(fsnames.fold(x) == fsnames.fold(n) for x in os.listdir(d))
    monkeypatch.setattr(fsnames, "CASELESS", True)
    monkeypatch.setattr(fsnames.os.path, "lexists", lexists)


@pytest.mark.parametrize("name", NAMES)
def test_the_agents_tools_find_and_change_the_file_there_is(proj, tmp_path, name):
    w = Workspace(str(proj), str(tmp_path / "run"))
    typed = nfc(name)
    assert "old line" in w.read_file(typed)
    assert w.edit(typed, "old", "new").startswith("edited")
    assert w.write_file(typed, "brand new\n").startswith("wrote")
    assert sorted(os.listdir(proj)) == sorted(map(nfd, NAMES))             # no second file that looks the same
    assert w.glob("*" + typed[2:]) == nfd(name) and w.glob(typed) == nfd(name)
    assert nfd(name) in w.grep("brand", glob="*" + typed[-6:])
    assert "old line" in w.read_file(str(proj / nfc(NAMES[0]))) or name == NAMES[0]


def test_text_saved_on_a_mac_is_found_and_edited(proj, tmp_path):
    (proj / "n.txt").write_text("the " + nfd("café") + " opens\n", encoding="utf-8")
    w = Workspace(str(proj), str(tmp_path / "run"))
    assert "n.txt:1" in w.grep(nfc("café"), "n.txt")
    assert w.edit("n.txt", nfc("café opens"), "bar opens").startswith("edited")
    assert (proj / "n.txt").read_text(encoding="utf-8") == "the bar opens\n"


@pytest.mark.parametrize("name", NAMES)
def test_the_file_browser_finds_it(proj, name):
    r = str(proj)
    assert [x["path"] for x in F.search(r, nfc(name)[:4])["results"]] == [nfd(name)]
    assert F.read(r, nfc(name))["kind"] == "text" and not F.stat(r, nfc(name))["gone"]
    data = (proj / nfd(name)).read_bytes()
    assert W.attach_to(proj, nfc(name), data, reuse=True) == {"path": nfd(name), "reused": True}


def test_a_link_found_by_its_other_name_still_may_not_leave_the_project(proj, tmp_path):
    out = tmp_path / "secret.txt"
    out.write_text("s")
    os.symlink(out, proj / nfd("clé.txt"))
    with pytest.raises(ValueError):
        F.read(str(proj), nfc("clé.txt"))
    w = Workspace(str(proj), str(tmp_path / "run"))
    with pytest.raises(Exception, match="stay inside"):
        w.write_file(nfc("clé.txt"), "x")


def test_one_file_gives_one_card_and_is_not_called_missing(proj):
    before, t0 = DL.snapshot(proj), time.time()
    (proj / nfd("Café plan.txt")).write_text("z")
    good, bad = DL.verified([nfc("Café plan.txt"), *DL.changed_since(before, proj)], proj)
    DL.mark_new(good, before, t0)
    assert [(g["path"], g["new"]) for g in good] == [(nfd("Café plan.txt"), True)] and not bad
    assert DL.claims_missing(f"I saved the file as **{nfc('Café plan.txt')}**.", proj, good, asked="a .txt") == []


def test_tidy_leaves_a_file_the_person_named(proj):
    before = TD.snapshot(proj)
    (proj / nfd("scène.csv")).write_text("1")
    (proj / "x.pptx").write_text("1")
    assert TD.strays(proj, before, [nfc("a pptx and scène.csv")]) == []


def test_undo_puts_back_a_file_written_under_both_names(proj, tmp_path):
    c = CP.Checkpoints(str(proj), tmp_path / "cp", mode="journal", shared=tmp_path / "shared")
    f = proj / nfd(NAMES[0])
    c.begin_turn("t")
    with c.tool("write_file", {"path": nfc(NAMES[0])}):
        f.write_text("agent, by its tool")
    with c.tool("bash", {"command": "x"}):
        f.write_text("agent, by a command")
    c.end_turn()
    assert [x["path"] for x in c.turns()[-1]["changed"]] == [nfd(NAMES[0])]
    assert c.revert_to_before(1)["restored"] == [nfd(NAMES[0])]
    assert f.read_text(encoding="utf-8") == "old line about café\n"


def test_simulated_mac_disk_case_is_one_file(proj, tmp_path, mac_disk):
    (proj / "Report.md").write_text("one\n")
    assert fsnames.real(proj / "REPORT.MD", proj) == proj / "Report.md"
    assert fsnames.real(str(proj).upper() + "/report.md", proj) == proj / "Report.md"      # the project's own spelling
    assert fsnames.real(proj / "New.md", proj) == proj / "New.md"
    good, _ = DL.verified(["Report.md", "report.md"], proj)
    assert [g["path"] for g in good] == ["Report.md"]
    assert CP._rel_in_root(proj, "report.md") == "Report.md"
    w = Workspace(str(proj), str(tmp_path / "run"))
    w.read_file("Report.md")
    w._path("report.md", write=True)
    assert w._path("REPORT.md") == proj / "Report.md"


def test_simulated_mac_disk_the_home_folder_typed_in_another_case_is_still_the_home_folder(tmp_path, monkeypatch, mac_disk):
    """`cat /users/omar/.SSH/id_rsa` reads the key on a Mac: it ran without a question, taken for a system file."""
    home = tmp_path / "Users" / "Omar"
    for d in (".ssh", "Documents", "proj"):
        (home / d).mkdir(parents=True)
    (home / ".ssh" / "id_rsa").write_text("k")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(PR, "_temp_roots", lambda: [])
    monkeypatch.setattr(DG, "_temps", lambda: [])
    low = f"{tmp_path}/users/omar"
    assert not PR.sandbox_auto_ok(f"cat {low}/.SSH/id_rsa", home / "proj")
    assert not PR.sandbox_auto_ok(f"cat {low}/documents", home / "proj")
    assert PR.sandbox_auto_ok(f"cat {low}/PROJ/a.txt", home / "proj")
    assert "home folder" in DG.command_reason(f"rm -rf {low}", home / "proj")
    assert "working folder" in DG.command_reason(f"rm -rf {low}/PROJ", home / "proj")


def test_a_macs_private_etc_is_a_system_folder(monkeypatch):
    """/etc is a link to /private/etc on a Mac, so /add-dir /etc was not recognised (simulated: realpath)."""
    real = os.path.realpath

    def mac(p, *a, **k):
        s = str(p)
        return "/private" + s if s.startswith(("/etc", "/var")) else s if s.startswith("/private") else real(p, *a, **k)
    monkeypatch.setattr(os.path, "realpath", mac)
    assert "system folder" in core._risky_extra_dir(Path("/private/etc/ssh"))
    assert "system folder" in core._risky_extra_dir(Path("/etc"))
    assert core._risky_extra_dir(Path("/private/var/folders/x/proj")) == ""


def test_two_folders_that_differ_only_in_case_stay_two(tmp_path, monkeypatch):
    """A Mac disk can be formatted to tell case apart: a path in proj/ is never taken for one in Proj/."""
    (tmp_path / "Proj").mkdir()
    (tmp_path / "proj").mkdir(exist_ok=True)
    if len(os.listdir(tmp_path)) < 2:
        pytest.skip("this disk ignores case")
    monkeypatch.setattr(fsnames, "CASELESS", True)
    assert fsnames.real(tmp_path / "proj" / "a.txt", tmp_path / "Proj") == tmp_path / "proj" / "a.txt"
