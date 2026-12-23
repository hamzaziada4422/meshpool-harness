"""core/unsandboxed.py, the two checks used where there is no command sandbox (swarm item T3), on their own: what a
plain step is, that Undo really takes each one back, Windows path forms with a faked os module, and which commands
count as leaving the folder. The questions in a chat are tested in test_unasked_folder_commands.py."""
import ntpath
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshpool_harness import checkpoints as CK  # noqa: E402
from meshpool_harness.checkpoints import Checkpoints  # noqa: E402
from meshpool_harness.core import outside as OUT  # noqa: E402
from meshpool_harness.core import permrules as PR  # noqa: E402
from meshpool_harness.core import unsandboxed as UNS  # noqa: E402

posix = pytest.mark.skipif(os.name == "nt", reason="a POSIX shell")


@pytest.fixture()
def proj(tmp_path, monkeypatch):
    home = tmp_path / "home"
    p = home / "work"
    for d in ("sub/deep", "full", "empty", "dist"):
        (p / d).mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for n in ("a.txt", "b.txt", "report.docx", "my file.docx", "ملخص.docx", "sub/c.txt", "sub/deep/d.txt", "full/a.txt",
              "a[1].txt", "Q3 (final).docx", "client's.docx"):
        (p / n).write_text("the user's " + n, encoding="utf-8")
    (p / "run.sh").write_text("#!/bin/sh\n")
    (p / "run.sh").chmod(0o755)
    return p


def _undo(proj, tmp_path):
    return Checkpoints(str(proj), tmp_path / "store", mode="journal", shared=tmp_path / "shared")


def _state(p):
    return {q.relative_to(p).as_posix(): (q.read_bytes(), q.stat().st_mode) for q in p.rglob("*") if q.is_file()}


STEPS = ["zip -r all.zip .", "zip -r9q out.zip sub *.txt", "zip pack a.txt", "zip -j flat.zip sub/c.txt",
         "tar -czf all.tgz .", "tar cvf x.tar sub", "tar -cJf x.tar.xz a.txt", "mv report.docx final.docx",
         "mv 'ملخص.docx' 'نسخة.docx'", "mv \"client's.docx\" 'Q3 (final).docx' sub", "mv 'a[1].txt' b1.txt",
         "mv *.docx sub/", "mv run.sh go.sh", "mv sub full/", "mv sub moved", "mv sub/c.txt .", "cp -a sub copy",
         "cp -rv sub full", "cp a.txt b.txt full/../sub", "cp sub/deep/../c.txt here.txt", "mkdir -pv x/y/z",
         "cd sub && mv c.txt ../c.txt", "mkdir -p sub"]


@posix
@pytest.mark.parametrize("cmd", STEPS)
def test_each_plain_step_runs_and_undo_takes_it_back(proj, tmp_path, cmd):
    cp, before = _undo(proj, tmp_path), _state(proj)
    dirs = {d for d in proj.rglob("*") if d.is_dir()}
    assert UNS.plain_step(cmd, proj, None, cp)
    cp.begin_turn("t", 0, 0)
    with cp.tool("bash", {"command": cmd}):
        r = subprocess.run(["bash", "-c", cmd], cwd=proj, capture_output=True, text=True)
    cp.end_turn()
    # tar -czf all.tgz . sometimes notes that the folder changed: its own archive is made in it
    assert r.returncode == 0 or r.stderr == "tar: .: file changed as we read it\n", r.stderr
    after = _state(proj)
    assert set(before) - set(after) == set() or cmd.startswith(("mv", "cd"))
    assert all(after[k] == before[k] for k in before if k in after)          # nothing of the user's was written over
    res = cp.revert_to_before(1)
    assert _state(proj) == before and not res["kept"]
    assert {d for d in proj.rglob("*") if d.is_dir()} == dirs


@pytest.mark.parametrize("cmd", [
    "", "mv", "mv a.txt", "zip x.zip", "tar -cf x.tar", "mkdir", "mkdir -p", "ln a.txt x", "rm a.txt", "cp a.txt b?c",
    "mv a.txt sub/c.txt", "mv a.txt b.txt sub/c.txt", "mv a.txt b.txt nowhere", "mv a.txt full/a.txt sub",
    "mv sub sub/x", "cp -r sub sub/copy", "mv . x", "cp -r . x", "mv empty e2", "mv dist d2", "cp a.txt dist/a.txt",
    "mkdir dist/x", "cp a.txt .hidden", "cp a.txt sub/.env", "mv a.txt .gitignore", "mv a.txt 'x.'", "mv a.txt 'x '",
    "mv a.txt con.txt", "mv a.txt com1", "mv missing.txt x", "mv a.txt x#y", "mv a.txt x;y", "mv a.txt 'x'y",
    "mv a.txt 'x''y'", "mv a.txt x\\ y", "mv a.txt 'x\\y'", "mv a.txt \"x\\y\"", "mv a.txt '-n'", "mv -- a.txt x",
    "mv -b a.txt x", "mv --backup a.txt x", "mv -S.b a.txt x", "cp -l a.txt x", "cp -s a.txt x", "cp --parents a.txt sub",
    "cp -L a.txt x", "zip -u x.zip a.txt", "zip -d x.zip a.txt", "zip -FS x.zip a.txt", "zip -b /opt x.zip a.txt",
    "zip -rm x.zip a.txt", "zip -TT sh x.zip a.txt", "zip -lf /opt/l x.zip a.txt", "zip x.zip 'a*'", "tar -xf x.tar",
    "tar -tf x.tar", "tar -cPf x.tar a.txt", "tar -c a.txt", "tar -cfz x.tar a.txt", "tar -cf x.tar a.txt -C /",
    "tar -cf x.tar -v a.txt", "tar 'cf' x.tar a.txt", "tar -cf . a.txt", "MV a.txt x", "/bin/mv a.txt x", "'mv' a.txt x",
    "mv.exe a.txt x", "mv a.txt ~x", "mv a.txt '~/x'", "mv a.txt a,b", "mv a.txt @x", "mv a.txt x\ty z", "mv a.txt x\r",
    "mv a.txt x\u00a0y", "mv a.txt x\x00", "mv */c.txt full", "mv a.txt x{1,2}", "mv a.txt [x]", "mv a.txt !x",
    "time mv a.txt x", "cd /opt && mv a.txt x", "cd sub && cd deep && mkdir x", "cd ~ && mkdir x"])
def test_what_is_not_a_plain_step(proj, tmp_path, cmd):
    assert not UNS.plain_step(cmd, proj, None, _undo(proj, tmp_path))


def test_names_that_differ_only_in_case_or_accents_never_meet(proj, tmp_path):
    (proj / "one").mkdir()
    (proj / "two").mkdir()
    for a, b in (("one/X.txt", "two/x.txt"), ("one/caf\u00e9", "two/cafe\u0301")):
        (proj / a).write_text("1")
        (proj / b).write_text("2")
        assert not UNS.plain_step(f"mv '{a}' '{b}' sub", proj, None, _undo(proj, tmp_path))     # one file on a Mac


def test_a_program_in_the_folder_or_options_in_the_environment_ask(proj, tmp_path, monkeypatch):
    cp, path = _undo(proj, tmp_path), os.environ["PATH"]
    (proj / "bin").mkdir()
    (proj / "bin" / "zip").write_text("#!/bin/sh\n")
    assert UNS.plain_step("zip x.zip a.txt", proj, None, cp)
    monkeypatch.setenv("PATH", str(proj / "bin") + os.pathsep + path)
    assert not UNS.plain_step("zip x.zip a.txt", proj, None, cp)
    assert UNS.plain_step("mv a.txt x.txt", proj, None, cp)
    monkeypatch.setenv("PATH", path)
    monkeypatch.setenv("ZIPOPT", "-m")
    assert not UNS.plain_step("zip x.zip a.txt", proj, None, cp)


def test_undo_must_follow_this_folder_with_room_for_what_is_made(proj, tmp_path, monkeypatch):
    other = tmp_path / "other"
    other.mkdir()
    assert not UNS.plain_step("mv a.txt x", proj, None, _undo(other, tmp_path))
    monkeypatch.setattr(CK, "MAX_FILES", 12)
    assert UNS.plain_step("mv a.txt x", proj, None, _undo(proj, tmp_path))
    assert not UNS.plain_step("cp -r sub s2", proj, None, _undo(proj, tmp_path))   # past the limit Undo turns itself off
    monkeypatch.setattr(CK, "MAX_FILES", 5)
    cp = _undo(proj, tmp_path)
    assert not UNS.plain_step("mv a.txt x", proj, None, cp) and cp.disabled        # known before the command, not after


def test_a_copy_that_is_gone_from_the_store_asks(proj, tmp_path):
    cp = _undo(proj, tmp_path)
    os.utime(proj / "a.txt", (1, 1))                           # old enough that Undo trusts its list of files
    assert UNS.plain_step("mv a.txt x", proj, None, cp)
    for f in (tmp_path / "shared" / "objects").rglob("*"):
        if f.is_file():
            f.unlink()
    assert not UNS.plain_step("mv a.txt x", proj, None, cp)


def test_a_big_file_counts_only_while_undo_has_its_copy(proj, tmp_path, monkeypatch):
    """Undo keeps copies past 2 MB: a change to such a file no longer says it does not, and asks when it really has none."""
    big, cp = proj / "deck.pptx", _undo(proj, tmp_path)
    big.write_bytes(b"d" * (CK.MAX_FILE + 1))
    assert "too large" in PR.undo_covers(big, proj)
    assert PR.undo_covers(big, proj, cp) == "" and cp.holds(big)
    assert not PR.irreversible("rm deck.pptx", proj, undo=cp)
    monkeypatch.setattr(CK, "BIG_BUDGET", 10)
    assert cp.holds(big)                                       # no room for more, but this one is there
    big.write_bytes(b"e" * (CK.MAX_FILE + 1))
    assert not cp.holds(big) and PR.irreversible("rm deck.pptx", proj, undo=cp)
    assert "too large" in PR.undo_covers(big, proj, cp)


# ---------- Windows path forms: os replaced by one that is Windows ---------------------------------------------------
@pytest.fixture()
def nt(monkeypatch):
    fake = types.SimpleNamespace(**{k: getattr(os, k) for k in ("environ", "lstat", "listdir", "walk", "pathsep")},
                                 name="nt", sep="\\", path=ntpath)
    monkeypatch.setattr(ntpath, "realpath", lambda p, **k: ntpath.normpath(p))
    monkeypatch.setattr(UNS, "os", fake)
    monkeypatch.setattr(PR, "os", fake)
    monkeypatch.setattr(OUT, "os", fake)
    monkeypatch.setattr("meshpool_harness.config.find_bash", lambda: "bash.exe")
    f = UNS._Folder.__new__(UNS._Folder)
    f.ck, f.root, f.given, f.base, f.rules = CK, r"C:\Users\me\work", r"C:\Users\me\work", r"C:\Users\me\work", []
    return f


@pytest.mark.parametrize("word,rel", [
    ("a.txt", "a.txt"), (r"sub\a.txt", "sub/a.txt"), ("./sub//a.txt", "sub/a.txt"), (r"C:\Users\me\work\a.txt", "a.txt"),
    ("c:/users/ME/work/sub/a.txt", "sub/a.txt"), ("/c/Users/me/work/a.txt", "a.txt"),
    ("/cygdrive/c/Users/me/work/a.txt", "a.txt"), (r"sub\..\a.txt", "a.txt"), (".", ""), ("C:/Users/me/work", ""),
    ("تقرير.docx", "تقرير.docx")])
def test_windows_paths_in_the_folder(nt, word, rel):
    p = nt.place(word)
    assert p and nt.rel(p) == rel


@pytest.mark.parametrize("word", [
    r"D:\a.txt", "D:/a.txt", "D:a.txt", "C:a.txt", r"C:\Users\me\a.txt", r"C:\Users\me\work2\a.txt", r"\a.txt", "/a.txt",
    r"\\srv\share\a.txt", "//srv/share/a.txt", r"\\?\C:\Users\me\work\a.txt", r"\\.\NUL", "/d/a.txt", "/c/Users/me/a.txt",
    r"..\a.txt", r"sub\..\..\a.txt", r"sub\..\..\work\a.txt", "NUL", "nul.txt", r"sub\con", "LPT1.docx", "a.txt:x", "a.txt::$DATA",
    "a.txt.", "a.txt ", "REPORT~1.DOC\\..\\.git\\x", ".git", r".meshpool\permissions.json", "a|b", "a*b"])
def test_windows_paths_that_ask(nt, word):
    assert nt.place(word) is None


def test_windows_without_git_bash_reads_a_drive_folder_as_powershell_does(nt, monkeypatch):
    monkeypatch.setattr("meshpool_harness.config.find_bash", lambda: None)
    assert nt.place("/c/Users/me/work/a.txt") is None          # C:\c\Users\... there


def test_words_powershell_reads_differently_ask(monkeypatch):
    for w in ("mv a.txt \u2018x\u2019", "mv a.txt 'x\u2019y'", "mv a.txt \u2013Force", "mv 'a[1].txt' x", "mv 'a*' x"):
        monkeypatch.setattr(sys, "platform", "win32")
        assert UNS._words(w) is None, w
    monkeypatch.setattr(sys, "platform", "linux")
    assert UNS._words("mv 'client\u2019s [1].docx' x")


# ---------- leaves_folder ---------------------------------------------------------------------------------------------
STAYS = ["cp a.txt b.txt", "cat /etc/hosts", "cp /usr/share/dict/words .", "ls /opt && head -3 a.txt", "cd /usr/share && ls",
         "python3 a.py 2>&1 | tail -5", "python3 a.py > /dev/null 2>&1", "/usr/bin/python3 a.py", "cp a.txt /tmp/a.txt",
         "unzip -o d.pptx -d /tmp/d", "sed -i '/^x/d' a.txt", "sed -n '/a/,/b/p' a.txt", "grep -rn '/opt/x' .",
         "echo 'see /opt/x > y'", "python3 -c \"s = '</p>' + '/ppt/slides/slide1.xml'; print(1/2)\"",
         "python3 - <<'EOF'\nx = '</div>'\nprint(open('/etc/hosts').read())\nEOF", "cat > n.md <<'EOF'\nit's in /opt/x\nEOF",
         "PATH=/opt/tools/bin:$PATH make", "git commit -m \"$(cat <<'EOF'\nmove to /opt/x\nEOF\n)\"",
         "find . -name '*.py' -exec wc -l {} +", "awk -F/ '{print $2}' a.txt", "for f in *.txt; do cp $f $f.bak; done"]
LEAVES = ["echo x >> /opt/x", "echo x >/opt/x", "python3 a.py &> /opt/x", "cd /opt && cp a.txt b.txt", "cd /opt && echo x > y",
          "D=/opt; cp a.txt $D/x", "bash -c 'cp a.txt /opt/x'", "bash -lc 'echo x > /opt/x'", "env cp a.txt /opt/x",
          "if cp a.txt /opt/x; then echo ok; fi", "for f in *; do cp $f /opt/; done", "find . -exec cp {} /opt/ ;",
          "ls | xargs -I {} cp {} /opt", "cp -t /opt a.txt", "cp --target-directory=/opt a.txt", "tar -xf x.tar -C /opt",
          "unzip x.zip -d /opt", "sed -n 'w /opt/x' a.txt", "sort a.txt -o /opt/x", "ln -s /opt o && cp a.txt o/x",
          "python3 -c \"open('/opt/x','w')\"", "python3 - <<'EOF'\nopen('/opt/x','w')\nEOF", "bash <<'EOF'\ncp a.txt /opt/x\nEOF",
          "cat <<< x\ncp a.txt /opt/x\n", "echo '<<EOF'\ncp a.txt /opt/x\nEOF", "node -e \"fs.writeFileSync('/opt/x','')\"",
          "(cp a.txt /opt/x)", "cat a.txt > >(tee /opt/x)", "python3 a.py --out=/opt/x", "echo x > '/opt/my file"]


@posix
@pytest.mark.parametrize("cmd", STAYS)
def test_what_does_not_leave_the_folder(proj, cmd):
    assert not UNS.leaves_folder(cmd, proj)


@posix
@pytest.mark.parametrize("cmd", LEAVES)
def test_what_leaves_the_folder(proj, cmd):
    assert UNS.leaves_folder(cmd, proj)


@posix
def test_a_link_out_of_the_folder_leaves_it(proj, tmp_path):
    (proj / "out").symlink_to("/opt")
    (proj / "o.txt").symlink_to("/opt/not_there")
    (tmp_path / "home" / "tax.txt").write_text("private")
    (proj / "tax").symlink_to(tmp_path / "home" / "tax.txt")
    for c in ("cp a.txt out/x", "cp a.txt out", "cp a.txt o.txt", "echo x > o.txt", "cat tax", "cp tax t.txt",
              "D=out; cp a.txt $D/x", "for d in out; do cp a.txt $d/x; done", "touch {out,sub}/x", "echo out | xargs cp a.txt"):
        assert UNS.leaves_folder(c, proj), c
    assert not UNS.leaves_folder("ls out", proj)


@pytest.mark.parametrize("cmd,leaves", [
    (r"cp a.txt 'D:\b\a.txt'", True), (r"cp a.txt D:\b\a.txt", True), (r"python -c \"open(r'\\srv\share\x','w')\"", True),
    (r"python -c \"open(r'C:\ProgramData\x','w')\"", True), (r"type C:\Windows\win.ini", False),
    ("echo x > NUL", False), (r"python -c \"print('\\n\\t')\"", False), (r"Set-Content D:\x.txt hi", True)])
def test_windows_places_outside(proj, monkeypatch, cmd, leaves):
    monkeypatch.setattr(sys, "platform", "win32")
    assert UNS.leaves_folder(cmd.replace('\\"', '"'), proj) is leaves


@pytest.mark.parametrize("code,net", [
    ("import socket as s; s.socket()", True), ("from socket import create_connection", True), ("import requests as r", True),
    ("from urllib import request", True), ("from urllib.parse import quote", False), ("import socketserver_notes", False),
    ("from urllib import parse", False)])
def test_a_network_library_under_another_name_is_network_use(code, net):
    assert bool(PR.NETWORK.search(f'python3 -c "{code}"')) is net
