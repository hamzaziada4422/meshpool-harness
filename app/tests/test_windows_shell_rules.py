"""Deletes, disk wipes and settings changes that go through a Windows shell or a .exe name ask like their bash twins.

Simulated: no Windows here. The commands are only judged, never run. Before core/wincmd.py, `cmd /c del notes.md`,
`powershell -c "ri data -r"`, `powershell -EncodedCommand ...` and `rm.exe -rf data` all ran without a question, in
Full access too."""
import base64
import os

import pytest

from meshpool_harness import offline as OFF
from meshpool_harness.agent import cmd_judge as CJ
from meshpool_harness.agent import core
from meshpool_harness.agent.core import Agent
from meshpool_harness.core import dangerous as DG
from meshpool_harness.core import permrules as PR
from meshpool_harness.core import sandbox as SB
from meshpool_harness.core import wincmd as WC


def enc(s):
    return base64.b64encode(s.encode("utf-16-le")).decode()


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setattr(SB, "available", lambda *a, **k: False)          # as on Windows
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MH_SANDBOX_AUTO", "1")
    proj = tmp_path / "home" / "Deals"
    (proj / "data").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    (proj / "notes.md").write_text("the user's notes")
    (proj / "data" / "q.csv").write_text("1")
    return proj


def asks(folder, cmd, mode="ask"):
    asked = []
    a = Agent(str(folder), mode=mode, approve=lambda k, t, d, scope="": (asked.append((t, scope)), ("no", ""))[1])
    a._folder_ok = True                                      # the user already said yes to ordinary work in the folder
    ok = a._permit("bash", {"command": cmd})[0]
    assert ok is not bool(asked)
    return bool(asked)


DELETES = [
    "del notes.md", 'cmd /c del notes.md', 'cmd //c "del notes.md"', 'cmd.exe /c "erase notes.md"', 'cmd /cdel notes.md',
    'cmd /c "rd /s /q data"', 'cmd //c rmdir //s //q data', 'cmd /d /s /c "dir & del notes.md"',
    'cmd /c "if exist notes.md del notes.md"', 'cmd /c "for %f in (*.md) do del %f"', 'cmd /c "cd data & del q.csv"',
    'powershell -c "del notes.md"', 'powershell -Command "ri data -r -fo"', "powershell rm notes.md",
    'powershell -NoProfile -ExecutionPolicy Bypass -Command "Remove-Item -LiteralPath \'notes.md\'"',
    'powershell -c "Get-ChildItem *.md | ri"', 'powershell -c "gci | % { ri $_ }"', "powershell -c \"[IO.File]::Delete('notes.md')\"",
    'powershell -c "(Get-Item notes.md).Delete()"', "powershell -EncodedCommand " + enc("rm -r data"),
    "powershell.exe -NoProfile -ec " + enc("cmd /c del notes.md"), "pwsh -e " + enc("ri notes.md"), "powershell -enc not*base64",
    "powershell -c \"iex 'del notes.md'\"", 'powershell -c "Start-Process cmd -ArgumentList \'/c\',\'del notes.md\'"',
    "echo del notes.md | cmd", "rm.exe -rf data", "/usr/bin/rm -rf data", "RM notes.md", 'bash.exe -c "rm notes.md"',
    'find . -name "*.md" -exec cmd /c del {} \\;', "robocopy empty data /MIR", "wsl rm -rf data",
    "python -c \"import os; os.system('del notes.md')\"",
    # a redirect or a switch glued to a word
    'cmd //c "del notes.md>nul"', "rm.exe notes.md>/dev/null", 'cmd //c "rd /s /q data>nul"', 'cmd //c "del notes.md 2>nul>nul"',
    'cmd //c "del/q notes.md"', 'cmd //c "del/f/q notes.md"', 'cmd //c "rd/s/q data"', 'cmd //c "rmdir/s/q data"',
    'cmd //c "del,notes.md"', 'cmd //c "del;notes.md"', "powershell -c 'ri notes.md>$null'",
    # start and Start-Process
    'start cmd //c "rd /s /q data"', 'start "" cmd //c "del notes.md"', 'start "Clean up" /wait cmd //c "del notes.md"',
    'cmd //c "start /wait cmd /c rd /s /q data"', 'cmd //c "start /d data cmd /c del q.csv"',
    "powershell -c \"Start-Process cmd.exe -ArgumentList '/c','rd /s /q data'\"",
    "powershell -c \"Start-Process -FilePath cmd -Wait -ArgumentList '/c del notes.md'\"",
    "powershell -c \"saps powershell -ArgumentList '-c ri notes.md'\"", "powershell -c \"saps rm.exe '-rf data'\"",
    # bash groups and functions
    "{ rm.exe notes.md; }", "{ cmd //c del notes.md; }", "f(){ rm.exe notes.md; }; f", "if true; then rm.exe notes.md; fi",
    "function f { rm.exe notes.md; }; f", "while read x; do cmd //c del notes.md; done < list", "x=$(rm.exe notes.md)", 'echo "`cmd //c del notes.md`"',
    # xargs and find
    "ls *.md | xargs -n1 cmd //c del", "ls *.md | xargs -I{} cmd //c del {}", "ls *.md | xargs -I % cmd //c del %",
    "xargs -a list rm.exe", "ls *.md | xargs rm.exe -f", "find . -name '*.md' -exec cmd //c \"del {}\" \\;",
    "find . -type f -exec rm.exe {} +", "find . -name x -exec echo {} \\; -exec rm.exe {} \\;",
    # PowerShell
    "powershell -c '$r=ri notes.md'", "powershell -c '$x = del notes.md'", "powershell -c '$null=ri data -r'",
    "powershell -c '$r = Remove-Item notes.md'", "powershell -c 'echo \"a # b\"; ri notes.md'", "powershell -c '<# x #> ri notes.md'",
    "powershell -c 'gci *.md | % Delete'", "powershell -c '[IO.FileInfo]::new(\"notes.md\").Delete()'", "powershell -c 'gci *.md | % { $_.Delete() }'", "powershell -c '$f = gi notes.md; $f.Delete()'",
    "powershell -c \"Invoke-Expression -Command 'del notes.md'\"", "powershell -c \"iex -Command:'del notes.md'\"",
    'powershell -c \'(New-Object -ComObject Scripting.FileSystemObject).DeleteFile("notes.md")\'',
    'powershell -c \'(New-Object -ComObject Scripting.FileSystemObject).DeleteFolder("data")\'',
    "powershell -c '& (\"r\"+\"i\") notes.md'", "powershell -c 'Set-Alias zz ri; zz notes.md'",
    "powershell -c \"[scriptblock]::Create('del notes.md').Invoke()\"",
    "powershell -c '(gci *.md)[0].Delete()'", "powershell -c '$files = gci; $files[0].Delete()'",
    "powershell -c '$files = gci *.md; foreach($f in $files){$f.Delete()}'",
    "powershell -c '$fs = New-Object -ComObject Scripting.FileSystemObject; $fs.GetFile(\"notes.md\").Delete()'",
    "powershell -c '$fs.GetFolder(\"data\").Delete($true)'", "powershell -c '$a,$b = ri notes.md'", "powershell -c '[string] $x = ri notes.md'",
    "powershell -c 'Start-Process cmd -ArgumentList @(\"/c\",\"del notes.md\")'", 'cmd /s/c "del notes.md"', 'cmd //c "del notes.md/q"',
    'cmd //c \'del ^"notes.md^"\'', "cmd //c \"bash -c 'rm notes.md'\"", "bash -c -- 'rm.exe notes.md'",
    "python -Bc \"import os; os.system('del notes.md')\"", "python -ic \"import os; os.system('del notes.md')\"",
    "cat <<EOF\n$(rm.exe notes.md)\nEOF", "watch rm.exe notes.md", "ls *.md | parallel cmd //c del {}",
    # the folder after pushd and popd
    'cmd //c "pushd data & popd & del notes.md"', "powershell -c 'pushd data; popd; ri notes.md'",
    "powershell -c 'Push-Location data; Pop-Location; ri notes.md'", 'cmd //c "cd nothere & del notes.md"',
    # work handed on that cannot be read
    'cmd /c "set X=del&& %X% notes.md"', 'cmd //c "$LINE"', 'powershell -c "$LINE"', "cmd < clean.txt", "echo $LINE | cmd",
    '"$COMSPEC" //c "del notes.md"', "cmd <<< 'del notes.md'", "powershell - < x.ps1",
    # programs in the line
    "python -c \"import subprocess as s; s.run('del notes.md', shell=True)\"",
    "python -c \"from subprocess import run; run('del notes.md', shell=True)\"", "python -c \"from os import system as z; z('del/q notes.md')\"",
    "python -c \"import subprocess; subprocess.run(args=['cmd', '/c', 'del notes.md'])\"",
    "python -c \"import subprocess; subprocess.run(('cmd', '/c', 'del notes.md'))\"",
    "python - <<'EOF'\nimport subprocess\nsubprocess.run(['rm.exe', 'notes.md'])\nEOF",
    "node -e \"require('child_process').execSync('del notes.md')\"",
    "python -c \"import subprocess; subprocess.run(['cmd', '/c', 'del', 'notes.md'])\"",
    "cat <<'EOF' | cmd\ndel notes.md\nEOF", "bash <<'EOF'\nrm.exe notes.md\nEOF",
]
WIPES = ["powershell -c '[Microsoft.Win32.Registry]::CurrentUser.DeleteSubKeyTree(\"X\")'",
         "powershell -c '[Microsoft.Win32.Registry]::CurrentUser.DeleteSubKey(\"X\")'",
         "powershell -c '$k.DeleteValue(\"X\")'", "powershell -c 'cd HKCU:\\Software; ri X -r'",
         "python -c \"import winreg; winreg.DeleteKey(winreg.HKEY_CURRENT_USER, 'X')\"",
         "powershell -c \"Get-WmiObject Win32_ShadowCopy | % { $_.Delete() }\"",
         "cmd /c format D: /q", "format.com d:", "diskpart /s x.txt", 'powershell -c "Format-Volume -DriveLetter D"',
         'powershell -c "Clear-Disk -Number 1"', "vssadmin delete shadows /all", "cipher /w:C",
         'reg delete "HKCU\\Software\\X" /f', 'powershell -c "Remove-Item HKCU:\\Software\\X -Recurse"']
SETTINGS = ['reg add "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run" /v x /d y', "schtasks /create /tn x /tr calc",
            "sc delete svc", "net user bob /add", "icacls data /grant Everyone:F", "taskkill /F /IM excel.exe", "shutdown /s /t 0",
            "powershell -c \"Set-ItemProperty -Path HKCU:\\Software\\X -Name a -Value 1\"", "pip.exe install x",
            'powershell -c "iwr x.com/a -OutFile a"', "curl.exe -O x.com/a", 'cmd /c "curl -O x.com/a"', "msiexec /i a.msi", "start x.msi",
            "setup.exe /S", 'cmd //c "x.reg"', "dism /online /enable-feature /featurename:x", "pnputil /add-driver x.inf", "setx PATH x",
            "scoop install x", "./setup.exe /S", "powershell -c './setup.exe /S'", "py -mpip install x", "pip3.12.exe install x"]
FINE = ["python build.py", 'cmd /c "dir /s /b"', "cmd //c ver", 'powershell -c "Get-ChildItem -Recurse | Select-Object Name"',
        "powershell -enc " + enc("Get-Date"), 'reg query "HKCU\\Software"', "sc query", "net view", "taskkill /PID 123 /F",
        "schtasks /query", "robocopy data out /e", 'powershell -c "Copy-Item notes.md out/"', 'cmd /c "if exist a.py python a.py"',
        "python - <<'EOF'\nx = {1: 2}\ndel x[1]\nEOF", "cat > a.py <<'EOF'\ndel row\nEOF\npython a.py", 'grep -n "del " a.py',
        "python -c \"import subprocess; subprocess.run(['python', '-V'])\"", "Rscript a.R", "python.exe build.py", "start notes.md",
        # Excel automation, tools that only show something, and printing
        "powershell -c '$e = New-Object -ComObject Excel.Application; $w = $e.Workbooks.Open(\"a.xlsx\"); $w.Sheets(1).Rows(3).Delete(); $w.Save()'",
        "powershell -c '$list.Delete(\"x\")'", "powershell -c '$s = $w.Sheets(1); $s.Delete()'", "dism /online /get-features",
        "pnputil /enum-drivers", "setx", "powershell -c '$PSVersionTable'", "powershell -c 'echo \"ri notes.md\"'", 'cmd //c "echo del notes.md"',
        "powershell -c '# ri notes.md'", "cat > x.ps1 <<'EOF'\nri notes.md\nEOF", 'cmd //c "type notes.md>out.txt"']
# written to a file or only talked about: never a command. The names are real programs on Linux and Mac
NOT_RUN = ["cat > c.py <<'EOF'\nimport subprocess\nsubprocess.run([\"git\", \"push\"])\nEOF",
           "cat > c.py <<'EOF'\nimport subprocess\nsubprocess.run([\"curl\", \"-s\", url])\nEOF",
           "cat > c.py <<'EOF'\nimport subprocess\nsubprocess.run([\"pip\", \"install\", \"x\"])\nEOF",
           "cat > c.py <<'EOF'\nimport subprocess\nsubprocess.run([\"rm\", \"-rf\", \"data\"])\nEOF",
           "cat > c.py <<'EOF'\nimport os\nos.system(\"rm notes.md\")\nEOF",
           "sed -i \"s/os.system('rm notes.md')/pass/\" build.py", "grep -n \"os.system('rm notes.md')\" build.py",
           "git commit -m 'Read `iex` output'", "git commit -m 'Explain `ri notes.md` on Windows'",
           'git commit -m "docs: \\`cmd /c del notes.md\\`"', "echo 'run `del notes.md` first'", "grep -rn '`del notes.md`' .",
           "if (*p == '/')", "bash -c 'which rm'", "bash -c 'type rm'", 'a=("rm" "x"); echo "${a[@]}"', "python -c \"import subprocess; subprocess.run(['echo','rm'])\"",
           "python -c \"import subprocess; subprocess.run(['grep','rm','notes.md'])\"", "./setup.exe",
           "python - <<'EOF'\nprint \"py2 os.system('rm notes.md')\"\nEOF", "pushd data && ls && popd",
           "iex", "ri --version", "rp list", "clc a", "scoop", "shutdown --help", "node -e \"re.exec('rm notes.md')\"",
           "/usr/bin/curl --version", "python -c \"import subprocess; subprocess.run(['git', 'push'])\""]


@pytest.mark.parametrize("cmd", DELETES)
@pytest.mark.parametrize("mode", ["ask", "edits", "auto"])
def test_a_delete_through_a_windows_shell_asks(cmd, mode, folder):
    assert asks(folder, cmd, mode), WC.forms(cmd)


@pytest.mark.parametrize("cmd", WIPES)
@pytest.mark.parametrize("mode", ["ask", "edits", "auto", "skip"])
def test_a_disk_wipe_or_a_registry_delete_asks_in_every_mode(cmd, mode, folder):
    assert asks(folder, cmd, mode), WC.forms(cmd)


@pytest.mark.parametrize("cmd", SETTINGS)
@pytest.mark.parametrize("mode", ["ask", "edits"])
def test_settings_installs_and_downloads_ask(cmd, mode, folder):
    assert asks(folder, cmd, mode), WC.forms(cmd)


@pytest.mark.parametrize("cmd", FINE)
def test_ordinary_windows_commands_get_no_new_question(cmd, folder):
    assert not asks(folder, cmd), WC.forms(cmd)


@pytest.mark.parametrize("cmd", NOT_RUN)
@pytest.mark.parametrize("mode", ["ask", "auto", "skip"])
def test_text_that_is_not_run_gets_no_question_on_linux_and_mac(cmd, mode, folder, monkeypatch):
    monkeypatch.setattr(SB, "available", lambda *a, **k: True)
    git = cmd.startswith("git ")                       # a commit has its own rules: only what this module adds is judged
    assert WC.forms(cmd) == () if git else not asks(folder, cmd, mode), WC.forms(cmd)


def test_naming_a_program_is_let_through_only_when_that_is_the_whole_line(folder, monkeypatch):
    monkeypatch.setattr(SB, "available", lambda *a, **k: True)
    for cmd in ("$(which rm) notes.md", "`which rm` notes.md", "$(bash -c 'which rm') notes.md", "which rm; rm notes.md",
                "bash -c 'which rm && rm notes.md'", "which rm | xargs -I{} {} notes.md", "ri --version; ri notes.md",
                "powershell -c 'ls'; bash -c 'rm notes.md'", "powershell -enc " + enc("Get-Date; ri notes.md"),
                'powershell -c "$(echo ri) notes.md"', "powershell -enc notbase64!!"):
        assert asks(folder, cmd), cmd
    for cmd in ("npx tsc", 'bash -c "npx tsc"'):          # npx fetches what is not there: the same question either way
        assert asks(folder, cmd), cmd


def test_skip_permissions_stops_for_a_folder_delete_outside_the_working_folder(folder, tmp_path, monkeypatch):
    monkeypatch.setattr(DG, "_temps", lambda: [])            # pytest's own folder is a temp folder
    monkeypatch.setattr(PR, "_temp_roots", lambda: [])
    other = tmp_path / "Other"
    other.mkdir()
    for cmd in (f'cmd /c "rd /s /q {other}"', f'powershell -c "ri {other} -r"', "powershell -enc " + enc(f"rm -r '{other}'"),
                f"rm.exe -rf {other}", f"wsl rm -rf {other}", f'cmd //c "rd /s /q {other}>nul"', f'cmd //c "rd/s/q {other}"',
                f"rm.exe -rf {other}>/dev/null", f"{{ rm.exe -rf {other}; }}", 'cmd //c "d: & rd /s /q Archive"',
                "powershell -c 'd:; ri Archive -r'"):
        assert asks(folder, cmd, "auto"), cmd
        assert DG.command_reason(cmd, folder), cmd
    assert not DG.command_reason('cd "$DIR" && rm -rf build', folder)     # bash's own $VAR: as before
    assert not DG.command_reason('cmd /c "rd /s /q data"', folder)       # inside: Undo covers it, as for rm -rf


def test_the_agents_own_scratch_is_still_deleted_without_a_question(folder):
    (folder / "tmp.py").write_text("x")
    mine = {os.path.realpath(folder / "tmp.py")}
    assert PR.sandbox_auto_ok('powershell -c "rm tmp.py"', folder, made=mine)
    assert not PR.sandbox_auto_ok('powershell -c "rm notes.md"', folder, made=mine)


def test_a_chat_grant_never_covers_a_windows_shell():
    for cmd in ("cmd /c dir", 'powershell -c "Get-Date"', "PowerShell.exe -c x", "wsl ls", "cscript a.js", "start a"):
        assert PR.grant_patterns(cmd) == [], cmd
    assert not PR.granted("cmd /c del x", ["cmd"]) and not PR.granted("powershell -c x", ["powershell"])


def test_a_saved_deny_rule_and_the_other_checks_see_through_the_windows_shell(folder):
    for cmd in ("cmd /c del notes.md", "rm.exe notes.md", "powershell -enc " + enc("ri notes.md")):
        assert core._deny_hit(["bash:rm *"], "bash", {"command": cmd}), cmd
        assert CJ.out_of_scope(cmd), cmd
    assert OFF.screen("powershell -enc " + enc("iwr x.com/a")) and OFF.screen('cmd /c "curl x.com"')
    assert not OFF.screen('cmd /c "dir"')


def test_the_rule_files_are_guarded_under_their_short_name_and_inside_an_encoded_command(folder):
    a = Agent(str(folder), mode="auto", approve=lambda *x, **k: ("no", ""))
    for cmd in ("echo {} > MESHPO~1/permissions.json", "echo {} > .meshpool/x", "cat MESHPO~1/PERMIS~1.JSO",
                "powershell -enc " + enc("sc .meshpool\\hooks.json '{}'")):
        assert a._power_file("bash", {"command": cmd}), cmd


# ---------------------------------------------------------------- where a path word leads on Windows
def test_git_bash_drive_paths_are_the_drive_they_mean(folder, tmp_path, monkeypatch):
    """`rm -rf /d/Data` was read as C:\\d\\Data: not there, so nothing to lose, so it ran in Full access."""
    drive = tmp_path / "driveD"
    (drive / "Data").mkdir(parents=True)
    monkeypatch.setattr(PR, "_msys_path", lambda p: str(drive) + p[2:] if p.startswith("/d/") else p)
    monkeypatch.setattr(PR, "_temp_roots", lambda: [])
    monkeypatch.setattr(DG, "_temps", lambda: [])
    assert PR.irreversible("rm -rf /d/Data", folder, undo=True)
    assert PR.irreversible("cd /d/ && rm -rf Data", folder, undo=True)
    assert PR.irreversible("pushd /d/ && rm -rf Data", folder, undo=True)
    assert DG.command_reason("rm -rf /d/Data", folder)


def test_another_drive_or_a_network_share_is_outside_the_folder():
    known = [r"C:\Windows", r"C:\Program Files", r"C:\Users\Me\AppData\Local\Temp"]
    there = lambda d: d.lower() in ("c:\\", "d:\\", "c:\\data")                                                    # noqa: E731
    for word, real in ((r"D:\HR\pay.xlsx", r"D:\HR\pay.xlsx"), ("D:/HR/pay.xlsx", r"D:\HR\pay.xlsx"), (r"..\x", r"D:\work\x"),
                       (r"\\srv\hr\x", r"\\srv\hr\x"), ("//srv/hr/x", r"\\srv\hr\x"), (r"C:\Data", r"C:\Data"),
                       (r"\Data\x", r"C:\Data\x"), (r"C:\Windows2\x", r"C:\Windows2\x"), (r"\\?\D:\x", r"\\?\D:\x")):
        assert PR.other_drive(word, real, known, there), word
    for word, real in ((r"c:\windows\System32\x", r"c:\windows\System32\x"), ("/usr/bin/env", r"C:\usr\bin\env"), ("/s", r"C:\s"),
                       (r"\.csv$", r"C:\.csv$"), (r"\bfoo\b", r"C:\bfoo\b"), (r"\d\d", r"C:\d\d"), ("//s", r"\\s"), ("/dev/null", r"C:\dev\null"), (r"a:\s*", r"a:\s*"),
                       (r"C:\PROGRAM FILES\x", r"C:\PROGRAM FILES\x")):
        assert not PR.other_drive(word, real, known, there), word


def test_a_line_that_cannot_be_read_asks_and_a_very_long_one_is_quick(monkeypatch):
    import time
    t = time.process_time()                             # its own work, however busy the computer is
    for s in ("subprocess.run([" * 8000, "cat <<A " * 25000, "cat <<A\n" * 25000, "powershell -c '" + '@"\n' * 60000, "$(" * 90000,
              "powershell -c '" + "$a.Delete()\n" * 15000 + "'", "powershell -c '" + "::SetEnvironmentVariable(\"a\" " * 7000 + "'", "setup-" * 30000, "`a" * 20000, "cat > a.py <<'EOF'\n" + "x = f('a')\n" * 20000 + "EOF\npython a.py"):
        WC.forms(s)
    assert time.process_time() - t < 5
    monkeypatch.setattr(WC, "_Lexer", lambda *a: 1 / 0)
    assert WC.forms("never seen before 71") == ("rm -r $UNNAMED",)


def test_with_no_git_bash_the_line_itself_is_read_as_powershell(monkeypatch, folder):
    monkeypatch.setattr(WC, "outer_shell", lambda: "ps")
    assert asks(folder, "rm -Recurse -Force data", "auto")
    assert asks(folder, "Get-ChildItem *.md | ri", "auto") and not asks(folder, "Get-ChildItem", "ask")


def test_the_card_says_what_the_command_deletes():
    for cmd in ("cmd /c del notes.md", 'powershell -c "ri notes.md"', "powershell -enc " + enc("rm notes.md"), "rm.exe notes.md"):
        assert core._plain_command_title(cmd) == "Delete notes.md?", cmd
    assert core._plain_command_title('powershell -c "iwr https://x.com/a -OutFile a"').startswith("Use the internet")


# ---------------------------------------------------------------- the folder a delete runs in, on every system
@pytest.mark.parametrize("cmd", [
    "pushd data && ls && popd && rm notes.md", "pushd nothere; rm notes.md", "pushd data; popd; rm -rf ../Other",
    "pushd data >/dev/null; ls; popd >/dev/null; rm notes.md", "(pushd data; ls); rm notes.md", "(cd data; ls); rm notes.md",
    "cd data; cd -; rm notes.md", "cd data && ls && cd .. && rm notes.md", "cd nothere; rm notes.md", "cd nothere 2>/dev/null; rm notes.md",
    "cd nothere && ls; rm notes.md", "cd data | cat; rm notes.md", "pushd data || true; pushd; rm notes.md", "pushd data && rm q.csv",
    "pushd /tmp; popd; rm -rf data", "cd /tmp/nothere; rm notes.md",
    # bash has no chdir; a list in the background and each part of a pipe run in a shell of their own
    "chdir data; rm data/q.csv", "chdir data; rm q.csv", "chdir data; rm -rf data", "chdir data; rm -rf ../Other",
    "cd data 2>/dev/null & rm -rf data", "cd data 2>/dev/null | rm -rf src", "cd data >/dev/null 2>&1 & rm notes.md",
    "cd data & rm notes.md", "cd data && ls & rm notes.md", "ls | cd data; rm notes.md", "cd data 2>/dev/null |& cat; rm notes.md"])
@pytest.mark.parametrize("mode", ["ask", "edits", "auto"])
def test_a_delete_is_looked_up_from_every_folder_the_line_may_be_in(cmd, mode, folder, monkeypatch):
    """`popd` was not followed, so notes.md was looked for in data, was "not there", and went without a question."""
    monkeypatch.setattr(PR, "_temp_roots", lambda: [PR.Path("/tmp/nothere-at-all")])    # pytest's folder is a temp folder
    (folder.parent / "Other").mkdir()
    (folder.parent / "Other" / "x.md").write_text("x")
    (folder / "src").mkdir()
    (folder / "src" / "a.py").write_text("x")
    assert asks(folder, cmd, mode)


def test_a_plain_cd_is_still_one_folder(folder):
    root = folder.resolve()
    where = lambda c: [str(p.relative_to(root)) for p in PR._rm_targets(c, root)]                  # noqa: E731
    assert where("cd data && rm q.csv") == ["data/q.csv"] and where("cd data; rm q.csv") == ["data/q.csv"]
    assert where("mkdir -p out && cd out; rm x") == ["out/x"] and where("cd out || exit 1; rm x") == ["out/x"]
    assert where("cd data 2>/dev/null && rm x") == ["data/x"] and where("cd data && ls | cat; rm x") == ["data/x"]
    assert where("cd out && rm x") == ["out/x"] and sorted(where("cd out; rm x")) == ["out/x", "x"]
    assert sorted(where("pushd data; popd; rm x")) == ["data/x", "x"]
    assert PR._rm_targets("".join(f"pushd d{i}; " for i in range(60)) + "rm x", root) is None


def test_skip_permissions_follows_popd_too(folder, monkeypatch):
    monkeypatch.setattr(DG, "_temps", lambda: [])
    (folder.parent / "Other").mkdir()
    for cmd in ("pushd data; popd; rm -rf ../Other", "cd data; cd -; rm -rf ../Other", "pushd ..; rm -rf Other",
                'cmd //c "pushd data & popd & rd /s /q ..\\Other"', "powershell -c 'pushd data; popd; ri ../Other -r'"):
        assert DG.command_reason(cmd, folder), cmd
    assert not DG.command_reason("pushd data; popd; rm -rf data", folder)
