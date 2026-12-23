"""core/outside.py: with no command sandbox, a command that names a place outside the chat's folder where it may write
asks, however the place is written (swarm item T3, second review). In the chat's own folder and after the one "always".
What only reads there, and programs in Program Files, run as before."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshpool_harness.core import outside as OUT  # noqa: E402
from meshpool_harness.core import permrules as PR  # noqa: E402
from tests.test_unasked_folder_commands import _agent, _asks, _env, _own, _windows, proj  # noqa: E402,F401 - fixtures
from tests.test_unasked_folder_turns import _turn  # noqa: E402
from tests.test_unsandboxed_rules import nt  # noqa: E402,F401 - fixture

posix = pytest.mark.skipif(os.name == "nt", reason="a POSIX shell")

# {O} is a folder outside. Every one of these really writes there (the test runs them).
WRITES = [
    # options: a target option in a group, cut short, or after the names
    "cp -rt {O} sub", "cp -vt {O} a.txt", "cp -t{O} a.txt", "cp --targ={O} a.txt", "install a.txt {O}/x -m 644",
    "sort -uo {O}/x a.txt", "tree -o {O}/x", "xxd a.txt {O}/x", "sed 'w{O}/x' a.txt", "sed -n 'p;w {O}/x' a.txt",
    # lists in braces, and other ways to write one word
    "mkdir -p {{O}/a,{O}/b}", "cp a.txt {{O},{O}}", "touch {{O}/a,b}", "{touch,{O}/x}", "touch $'{O}/x'", 'touch $"{O}/x"',
    # names passed on: loops, variables, output, positions
    "for d in {O}; do cp a.txt $d/x; done", "for f in {O}/x; do echo hi > $f; done", "echo hi > $(echo {O}/x)",
    'cp a.txt "$(echo {O})"', "cp a.txt `echo {O}`", "echo {O}/x | xargs touch", "echo {O} | xargs -I % cp a.txt %",
    "echo {O} | while read d; do cp a.txt $d; done", "read d <<< {O}; touch $d/x", "D=({O}); cp a.txt ${D[0]}",
    "set -- {O}; cp a.txt $1", "cp a.txt ${D:-{O}}", "MYPATH={O}; cp a.txt $MYPATH", "ls {O}; cp a.txt $_",
    "bash -c 'cp a.txt $0' {O}", "f() { cp a.txt $1; }; f {O}", "find {O} -maxdepth 0 -exec touch {}/x \\;",
    # a command inside another one's text
    'echo "$(cp a.txt {O}/x)"', "echo 'cp a.txt {O}/x' | sh", "eval 'cp a.txt {O}/x'",
    "cat > r.sh <<'EOF'\ncp a.txt {O}/x\nEOF\nsh r.sh", "cat <<EOF\n$(cp a.txt {O}/x)\nEOF", "xargs touch <<EOF\n{O}/x\nEOF",
    "X=$((cd {O}; touch x)\n)", "X=$(cp a.txt {O}/x # it's done\n)", "env -C {O} touch x", "cd -- {O} && touch x",
    "cp a.txt \\\n  {O}/x", "cp a.txt {O}/x # it's a copy", "python3 -c \"import os; os.chdir('..'); open('x','w')\""]


@pytest.fixture()
def away(tmp_path, monkeypatch):
    """A folder outside: the temp folder the tests live in counts as outside too."""
    monkeypatch.setattr(PR, "_temp_roots", lambda: [])
    d = tmp_path / "away"
    d.mkdir()
    return d


@posix
@pytest.mark.parametrize("cmd", WRITES)
def test_a_place_outside_asks_and_the_command_really_writes_there(tmp_path, away, cmd):
    root = _own()
    cmd = cmd.replace("{O}", str(away))
    a, ask = _agent(root, tmp_path)
    assert _asks(a, ask, "bash", {"command": cmd})
    prog = next((p for p in ("tree", "xxd") if cmd.startswith(p)), "bash")
    if shutil.which(prog):
        subprocess.run(["bash", "-c", cmd], cwd=root, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        assert list(away.iterdir()) or (root.parent / "x").exists()


@posix
def test_in_a_whole_turn_nothing_is_written_when_the_answer_is_no(tmp_path, away, monkeypatch):
    a, ask = _agent(_own(), tmp_path)
    _turn(a, monkeypatch, [c.replace("{O}", str(away)) for c in WRITES[:1] + WRITES[10:12] + WRITES[16:19]])
    assert len(ask.titles) == 6 and not list(away.iterdir())


@posix
def test_the_one_yes_for_the_folder_does_not_cover_them(proj, tmp_path, away):  # noqa: F811
    a, ask = _agent(proj, tmp_path, answer="always")
    assert a._permit("bash", {"command": "python3 analyze.py"})[0]
    ask.answer = "no"
    assert not _asks(a, ask, "bash", {"command": "python3 analyze.py --chart"})
    assert [c for c in WRITES if not _asks(a, ask, "bash", {"command": c.replace("{O}", str(away))})] == []


# The same places when they are only read, and ordinary work with the same shell forms.
READS = [
    "ls /opt && touch a.txt", "cat /opt/a.csv > a.csv", "cp /opt/x.png . && mkdir -p out", "head -2 /opt/a.csv | sort > s.txt",
    "for f in /opt/*.csv; do head -2 \"$f\"; done", "if [ -d /opt/x ]; then cp -r /opt/x .; fi", "D=/opt; ls $D",
    "unzip -l /opt/x.zip", "unzip -o /opt/x.zip -d out", "tar -xzf /opt/x.tgz", "sort -t, -k2 /opt/x.csv > s.csv",
    "xxd /opt/x | head", "sed -n '1,5p' /opt/x", "awk -F, '$3 > 10 {print $1}' /opt/x.csv", "find /opt -name '*.csv' | head",
    "sed 's/new/opt/' a.txt > z.txt", "git commit -m 'move /opt to /srv'", "# copy to /opt later\ncp a.txt c.txt",
    "node -e \"// opt\nconsole.log(1)\"", "echo 'see /opt/x' >> notes.md && mkdir out", "cp a.txt out/$(basename a.txt)",
    "mkdir backup-$(date +%Y/%m)", "for i in $(seq 3); do echo $i > f$i.txt; done", "seq 3 | xargs -I{} touch f{}.txt",
    "ls | while read f; do cp \"$f\" \"sub/$f\"; done", "mkdir -p out/{a,b}", "cp a.txt \\\n  c.txt",
    "python3 - <<'EOF'\nopen('i.html','w').write('<p><a class=\"x\" href=\"/home\">it</a></p>')\nEOF",
    "python3 - <<'EOF'\nfrom flask import Flask\napp = Flask('x')\n@app.route('/home')\ndef h(): return ''\nEOF", "/opt/venv/bin/python x.py"]


@posix
@pytest.mark.parametrize("cmd", READS)
def test_reading_outside_and_ordinary_shell_work_do_not_ask(tmp_path, cmd):
    a, ask = _agent(_own(), tmp_path)
    assert not _asks(a, ask, "bash", {"command": cmd})


WIN_READS = [
    r'"C:\Program Files\nodejs\node.exe" x.js', r'& "C:\Program Files\nodejs\node.exe" x.js', r"ls 'C:\Program Files'",
    '"C:/Program Files/Git/bin/git.exe" status', '"/c/Program Files/nodejs/node.exe" x.js', r'dir "C:\Program Files (x86)"',
    r'grep -c x "C:\Program Files\app\notes.txt"', r'python x.py --font "C:\Windows\Fonts\arial.ttf"',
    "python - <<'EOF'\nfont = r'C:\\Program Files\\App\\x.ttf'\nEOF", "type D:\\data\\a.csv", 'cat "D:\\My Files\\a.csv"',
    r"Get-Content D:\a.csv | Where-Object { $_.Length -gt 1 }", r"Copy-Item D:\share\a.png .", r"copy D:\a.txt . /Y",
    r'cp "D:\My Files\a.png" .', "dir D:\\", r"if (Test-Path D:\x) { mkdir y }", r"cp a.txt sub\c2.txt", "echo x > NUL"]
WIN_WRITES = [
    "cp -rt /d/backup sub", "mkdir -p {/d/backup,/e/backup}", "for d in /d/backup; do cp a.txt $d; done", "mkdir D:\\a,D:\\b",
    r"cp a.txt D:\b\a.txt", r'Copy-Item "C:\Program Files\a.txt" "D:\My Files\x"', r"Copy-Item a.txt -Destination D:\x",
    r"Copy-Item a.txt D:\x -Force", r"copy a.txt D:\x /Y", r"Move-Item a.txt D:\x", r"$d = 'D:\a'; cp a.txt $d",
    r"foreach ($d in 'D:\a','E:\b') { cp a.txt $d }", "cp a.txt (Join-Path D:\\ x)", r"cp a.txt $(echo D:\x)",
    r"cd /d D:\ && mkdir x", "Set-Location D:\\; mkdir x", "D:; mkdir x", r"[IO.File]::WriteAllText('D:\x.txt', 'hi')",
    r"Get-ChildItem | ForEach-Object { Copy-Item $_ D:\x }", r'cp a.txt "C:\Program Files\x"', "cp a.txt /d/my\\ dir/x",
    r"cp a.txt \\srv\share\x", r"cp a.txt %PUBLIC%\x", "cp a.txt `\n  D:\\x", r'powershell -Command "Copy-Item a.txt D:\x"']


def test_on_windows_program_files_and_reads_from_another_drive_do_not_ask(tmp_path, monkeypatch):
    _windows(monkeypatch)
    a, ask = _agent(_own(), tmp_path)
    assert [c for c in WIN_READS if _asks(a, ask, "bash", {"command": c})] == []


def test_on_windows_another_drive_asks_however_it_is_written(proj, tmp_path, monkeypatch):  # noqa: F811
    _windows(monkeypatch)
    monkeypatch.setenv("PUBLIC", r"C:\Users\Public")
    a, ask = _agent(_own(), tmp_path)
    assert [c for c in WIN_WRITES if not _asks(a, ask, "bash", {"command": c})] == []
    a, ask = _agent(proj, tmp_path / "2", answer="always")
    a._permit("bash", {"command": "python3 analyze.py"})
    ask.answer = "no"
    assert [c for c in WIN_WRITES if not _asks(a, ask, "bash", {"command": c})] == []


def test_a_windows_path_in_code_is_read_up_to_its_end(nt):  # noqa: F811
    assert OUT._WINPATH.findall(r'& "C:\Program Files\nodejs\node.exe" x.js') == [r"C:\Program Files\nodejs\node.exe"]
    assert OUT._WINPATH.findall(r"open('C:\\Program Files (x86)\\a\\b.txt')") == [r"C:\\Program Files (x86)\\a\\b.txt"]
    assert OUT._SYSTEM.match(r"C:\Program Files\nodejs") and not OUT._SYSTEM.match(r"C:\ProgramData\x")
    assert OUT._outside(r"D:\x", nt.root, nt.base) and OUT._outside("/d/x", nt.root, nt.base)
    assert not OUT._real_place("/p")                           # "</p>": not drive P


def test_long_texts_are_read_quickly(tmp_path):
    t = time.time()
    OUT.leaves_folder("cat > a.html <<EOF\n" + "<p>it is / $x {a,b}</p>\n" * 8000 + "EOF\n", tmp_path)
    OUT.leaves_folder("echo " + "$(echo " * 300 + ")" * 300, tmp_path)
    assert time.time() - t < 20
