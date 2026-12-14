"""The user's own LibreOffice, named by its full path in the agent's shell, runs meshpool's `soffice` launcher instead.

Edita chat (Dec 2026): to recalculate a workbook the model found /Applications/LibreOffice.app with a glob in Python
(step 275), then ran it by path twice (steps 276 and 289). That LibreOffice has no LSUIElement flag, so it showed in
the owner's Dock and crashed there; it also skipped meshpool's launcher (fresh profile, clean environment, --headless)
and lo_run (memory slots, crash retry, timeout, orphan guard). A plain call by path is rewritten to the launcher with
the same arguments; a script that would start it where the shell cannot rewrite it is refused before it runs; text
that only names LibreOffice is left alone."""
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from meshpool_harness.core import sandbox as SB

L = "/home/u/.cache/meshpool/office-bin"          # the launcher folder (config.office_launcher_dir)
SOFFICE = f"{L}/soffice"
ARGS = "--headless --calc --convert-to xlsx --outdir _rc 'Model v3.xlsx'"
posix = pytest.mark.skipif(os.name == "nt", reason="POSIX shell programs")

EDITA_RUN = ("cd '/Users/edita/Documents/Meshpool/Budget chat' && rm -rf _rc && mkdir -p _rc && "
             "/Applications/LibreOffice.app/Contents/MacOS/soffice --headless --calc --convert-to xlsx --outdir _rc "
             "'Model v3.xlsx'")
EDITA_FIND = ("cd '/Users/edita/Documents/Meshpool/Budget chat' && python3 - <<'PY'\n"
              "import subprocess, glob, os\n"
              "cands = glob.glob('/Applications/*.app/Contents/MacOS/soffice') + glob.glob('/opt/homebrew/bin/soffice')\n"
              "print(cands)\n"
              "r = subprocess.run([cands[0], '--headless', '--convert-to', 'xlsx', '--outdir', '_rc', 'Model v3.xlsx'],\n"
              "                   capture_output=True, text=True)\n"
              "print(r.returncode, r.stdout, r.stderr)\n"
              "PY")


# ------------------------------------------------------------------------------------------------ the rewrite
def test_the_edita_command_runs_meshpools_launcher_with_the_same_arguments():
    out, named = SB.system_office_rewrite(EDITA_RUN, L)
    assert out == EDITA_RUN.replace("/Applications/LibreOffice.app/Contents/MacOS/soffice", SOFFICE)
    assert named == ["/Applications/LibreOffice.app/Contents/MacOS/soffice"]


@pytest.mark.parametrize("path, launcher", [
    # macOS: /Applications and ~/Applications, soffice, soffice.bin and libreoffice
    ("/Applications/LibreOffice.app/Contents/MacOS/soffice", "soffice"),
    ("/Applications/LibreOffice.app/Contents/MacOS/soffice.bin", "soffice"),
    ("/Applications/LibreOffice.app/Contents/MacOS/libreoffice", "libreoffice"),
    ("~/Applications/LibreOffice.app/Contents/MacOS/soffice", "soffice"),
    ('"$HOME/Applications/LibreOffice.app/Contents/MacOS/soffice.bin"', "soffice"),
    ("/Users/edita/Applications/LibreOffice.app/Contents/MacOS/libreoffice", "libreoffice"),
    ("'/Applications/LibreOffice Dev.app/Contents/MacOS/soffice'", "soffice"),
    # Linux: the system's, its program folder, /opt, snap
    ("/usr/bin/soffice", "soffice"),
    ("/usr/bin/libreoffice", "libreoffice"),
    ("/usr/lib/libreoffice/program/soffice", "soffice"),
    ("/usr/lib64/libreoffice/program/soffice.bin", "soffice"),
    ("/opt/libreoffice7.6/program/soffice", "soffice"),
    ("/snap/bin/libreoffice", "libreoffice"),
    ("/var/lib/flatpak/exports/bin/org.libreoffice.LibreOffice", "soffice"),
    # Windows (Git Bash): soffice.exe and soffice.com, as Windows and as Git Bash write the path
    ('"C:\\Program Files\\LibreOffice\\program\\soffice.exe"', "soffice"),
    ("'C:\\Program Files\\LibreOffice\\program\\soffice.com'", "soffice"),
    ('"C:/Program Files/LibreOffice/program/soffice.exe"', "soffice"),
    ("'/c/Program Files/LibreOffice/program/soffice.com'", "soffice"),
    ("/c/Program\\ Files/LibreOffice/program/soffice.exe", "soffice"),
])
def test_each_platforms_libreoffice_by_path_is_rewritten(path, launcher):
    out, named = SB.system_office_rewrite(f"{path} {ARGS}", L)
    assert out == f"{L}/{launcher} {ARGS}" and len(named) == 1


@pytest.mark.parametrize("cmd, want", [
    ("flatpak run org.libreoffice.LibreOffice " + ARGS, f"{SOFFICE} {ARGS}"),
    ("snap run libreoffice " + ARGS, f"{L}/libreoffice {ARGS}"),
    ("open -a LibreOffice book.xlsx", f"{SOFFICE} book.xlsx"),
    ('open -a "LibreOffice" book.xlsx', f"{SOFFICE} book.xlsx"),
    ("open -a /Applications/LibreOffice.app 'Q3 plan.xlsx'", f"{SOFFICE} 'Q3 plan.xlsx'"),
    ('open -a "LibreOffice" book.xlsx --args --convert-to pdf', f"{SOFFICE} --convert-to pdf book.xlsx"),
    ("timeout 120 /usr/bin/soffice " + ARGS, f"timeout 120 {SOFFICE} {ARGS}"),
    ("ls *.xlsx | xargs -I {} /usr/bin/soffice --convert-to pdf {}",
     f"ls *.xlsx | xargs -I {{}} {SOFFICE} --convert-to pdf {{}}"),
    ("/usr/bin/soffice " + ARGS + " 2>&1 | tail -5", f"{SOFFICE} {ARGS} 2>&1 | tail -5"),
    ("OUT=$(/usr/bin/soffice --version); echo $OUT", f"OUT=$({SOFFICE} --version); echo $OUT"),
    ('SOFFICE=/Applications/LibreOffice.app/Contents/MacOS/soffice; "$SOFFICE" ' + ARGS,
     f'SOFFICE={SOFFICE}; "$SOFFICE" {ARGS}'),
    ("export LO=/usr/bin/libreoffice && $LO " + ARGS, f"export LO={L}/libreoffice && $LO {ARGS}"),
])
def test_wrappers_variables_open_and_flatpak_are_rewritten(cmd, want):
    assert SB.system_office_rewrite(cmd, L)[0] == want


def test_a_launcher_folder_with_spaces_is_quoted_and_powershell_gets_the_cmd_program():
    out = SB.system_office_rewrite('"C:\\Program Files\\LibreOffice\\program\\soffice.exe" --convert-to pdf a.docx',
                                   "C:/Users/Edita Smith/AppData/Local/meshpool/cache/office-bin")[0]
    assert out == "'C:/Users/Edita Smith/AppData/Local/meshpool/cache/office-bin/soffice' --convert-to pdf a.docx"
    ps = SB.system_office_rewrite('& "C:\\Program Files\\LibreOffice\\program\\soffice.exe" --convert-to pdf a.docx',
                                  r"C:\Users\E\AppData\Local\meshpool\cache\office-bin", powershell=True)[0]
    assert ps.startswith("& '") and ps.endswith("soffice.cmd' --convert-to pdf a.docx")
    assert SB.system_office_rewrite("/usr/bin/soffice --version", None)[0] == "soffice --version"   # no launcher


@pytest.mark.parametrize("cmd", [
    "echo /Applications/LibreOffice.app/Contents/MacOS/soffice",
    'grep -rn "/usr/bin/soffice" .',
    "rg 'LibreOffice.app/Contents/MacOS/soffice' notes.md",
    "# recalculated with /Applications/LibreOffice.app/Contents/MacOS/soffice earlier\nls -la",
    "ls -l /Applications/LibreOffice.app/Contents/MacOS/soffice",
    "test -x /usr/bin/soffice && echo yes",
    "cp 'LibreOffice export.xlsx' out/ && open 'LibreOffice export.xlsx'",
    "open book.xlsx",
    "mdls /Applications/LibreOffice.app",
    "which soffice libreoffice",
    "command -v /usr/bin/soffice",
    "soffice --headless --convert-to pdf --outdir out deck.pptx",
    "cat > notes.sh <<'EOF'\n/usr/bin/soffice --convert-to pdf a.docx\nEOF",
    "printf '%s\\n' 'open -a LibreOffice book.xlsx' >> howto.txt",
    "python3 - <<'PY'\nimport glob\nprint(glob.glob('/Applications/LibreOffice*.app'))\nPY",
    "python3 - <<'PY'\nimport subprocess\nsubprocess.run(['soffice', '--convert-to', 'pdf', 'LibreOffice notes.docx'])\nPY",
    "git log --oneline -- docs/LibreOffice.md",
])
def test_text_that_only_names_libreoffice_is_left_alone(cmd):
    assert SB.system_office_rewrite(cmd, L) == (cmd, [])
    assert SB.system_office_refusal(cmd) == ""


def test_the_launcher_itself_by_its_path_is_not_rewritten():
    cmd = f"{SOFFICE} --convert-to pdf a.docx"
    assert SB.system_office_rewrite(cmd, L) == (cmd, [])


# ------------------------------------------------------------------------------------------------ the refusal
def test_the_edita_python_heredoc_is_refused_with_a_plain_reason():
    msg = SB.system_office_refusal(EDITA_FIND)
    assert msg.startswith("Not run:") and "Dock" in msg and "crash" in msg
    assert "`soffice`" in msg and "recalc_and_read" in msg
    # its next step, by path, is not refused: it runs meshpool's launcher
    run, _ = SB.system_office_rewrite(EDITA_RUN, L)
    assert SB.system_office_refusal(run) == ""


@pytest.mark.parametrize("cmd", [
    "python3 -c \"import subprocess; subprocess.run(['/Applications/LibreOffice.app/Contents/MacOS/soffice', "
    "'--convert-to', 'pdf', 'a.docx'])\"",
    "bash -c '/usr/bin/soffice --convert-to pdf a.docx'",
    "sh -c \"'/c/Program Files/LibreOffice/program/soffice.exe' --convert-to pdf a.docx\"",
    "python3 - <<'PY'\nimport subprocess\nsubprocess.run(['open', '-a', 'LibreOffice', 'book.xlsx'])\nPY",
    "osascript -e 'tell application \"LibreOffice\" to activate'",
    "node -e \"require('child_process').execSync('/usr/lib/libreoffice/program/soffice --convert-to pdf a.docx')\"",
    "nohup python3 - <<'PY' &\nimport os\nos.system('/opt/libreoffice7.6/program/soffice --convert-to pdf a.docx')\nPY",
])
def test_scripts_that_start_a_system_libreoffice_are_refused(cmd):
    assert SB.system_office_refusal(cmd).startswith("Not run:")


def test_a_script_file_that_starts_one_is_refused(tmp_path):
    (tmp_path / "recalc.py").write_text("import subprocess\nsubprocess.run(['/Applications/LibreOffice.app/Contents/"
                                        "MacOS/soffice', '--headless', '--convert-to', 'xlsx', 'm.xlsx'])\n")
    (tmp_path / "list.py").write_text("print('/Applications/LibreOffice.app/Contents/MacOS/soffice')\n")
    assert SB.system_office_refusal("python3 recalc.py", cwd=tmp_path).startswith("Not run:")
    assert SB.system_office_refusal("python3 list.py", cwd=tmp_path) == ""


def test_the_agent_says_so_before_any_approval_and_names_the_offered_recalc_tool():
    from meshpool_harness.agent import core as AC

    class Agent:
        root = None

        def _offered_tool(self, suffix):
            return "mcp__meshpool_office__recalc_and_read" if suffix == "__recalc_and_read" else ""
    a = Agent()
    msg = AC._system_office_held(a, "bash", {"command": EDITA_FIND})
    assert "mcp__meshpool_office__recalc_and_read" in msg and msg.startswith("Not run:")
    assert AC._system_office_held(a, "exec_command", {"cmd": EDITA_FIND}).startswith("Not run:")
    assert AC._system_office_held(a, "shell", {"command": ["bash", "-lc", EDITA_FIND]}).startswith("Not run:")
    assert AC._system_office_held(a, "bash_many", {"commands": ["ls", EDITA_FIND]}).startswith("Not run:")
    code = "import subprocess\nsubprocess.run(['/usr/bin/soffice', '--convert-to', 'pdf', 'a.docx'])"
    assert AC._system_office_held(a, "run_code", {"code": code}).startswith("Not run:")
    assert AC._system_office_held(a, "bash", {"command": EDITA_RUN}) == ""     # rewritten when it runs
    assert AC._system_office_held(a, "bash", {"command": "echo /usr/bin/soffice"}) == ""


def test_the_workspace_refuses_it_too(tmp_path, monkeypatch):
    from meshpool_harness.core import tools as T
    monkeypatch.setenv("MH_SANDBOX", "0")
    ws = T.Workspace(str(tmp_path), str(tmp_path / "run"))
    out = ws.bash("bash -c '/usr/bin/soffice --convert-to pdf a.docx'")
    assert "Not run:" in out and "[exit 1]" in out


# ------------------------------------------------------------------------------------------------ end to end
def _stand_in(tmp_path) -> tuple[Path, Path]:
    """A stand-in LibreOffice (not a real one) that records its arguments and writes the converted file."""
    log = tmp_path / "lo-args.txt"
    fake = tmp_path / "fake-lo" / "soffice"
    fake.parent.mkdir()
    fake.write_text("#!/bin/sh\n"
                    f'printf "%s\\n" "$@" > "{log}"\n'
                    'out=.; prev=""\n'
                    'for a in "$@"; do [ "$prev" = "--outdir" ] && out="$a"; prev="$a"; done\n'
                    'mkdir -p "$out"\n'
                    'for a in "$@"; do case "$a" in *.xlsx) cp "$a" "$out/$(basename "$a")";; esac; done\n')
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    return fake, log


def _env(tmp_path, fake) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("UserInstallation", "PYTHONPATH", "PYTHONHOME")}
    env.update({"MH_SOFFICE": str(fake), "MH_LO_SHARED": "0", "MH_LO_SHARED_DIR": str(tmp_path / "lo-shared"),
                "MESHPOOL_PYTHON": sys.executable, "TMPDIR": str(tmp_path / "tmp")})
    (tmp_path / "tmp").mkdir(exist_ok=True)
    return env


@posix
def test_the_rewritten_command_runs_through_the_launcher_headless_with_a_fresh_profile(tmp_path, monkeypatch):
    from meshpool_harness import config as C
    monkeypatch.setenv("MESHPOOL_PYTHON", sys.executable)
    launcher = C.office_launcher_dir({"XDG_CACHE_HOME": str(tmp_path / "cache"), "HOME": str(tmp_path),
                                      "LOCALAPPDATA": str(tmp_path / "cache")})
    assert launcher and (Path(launcher) / "soffice").is_file()
    fake, log = _stand_in(tmp_path)
    chat = tmp_path / "Budget chat"
    chat.mkdir()
    (chat / "Model v3.xlsx").write_bytes(b"PK\x03\x04 a stand-in workbook")
    cmd = EDITA_RUN.replace("/Users/edita/Documents/Meshpool/Budget chat", str(chat))
    run, named = SB.system_office_rewrite(cmd, launcher)
    assert named and "/Applications/" not in run
    r = subprocess.run(["bash", "-c", run], env=_env(tmp_path, fake), capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    args = log.read_text().splitlines()
    prof = [a for a in args if a.startswith("-env:UserInstallation=")]
    assert "--headless" in args and "--norestore" in args and len(prof) == 1
    assert "meshpool-soffice-" in prof[0]                              # the launcher's own fresh profile ...
    from urllib.parse import unquote, urlparse
    assert not Path(unquote(urlparse(prof[0].split("=", 1)[1]).path)).exists()   # ... removed afterwards
    # the user's own arguments, unchanged and in order, after what the launcher adds
    assert args[-7:] == ["--headless", "--calc", "--convert-to", "xlsx", "--outdir", "_rc", "Model v3.xlsx"]
    assert (chat / "_rc" / "Model v3.xlsx").is_file()


@posix
def test_the_users_own_profile_is_never_used(tmp_path, monkeypatch):
    """A command that points -env:UserInstallation at the user's own LibreOffice profile gets a fresh one instead."""
    from meshpool_harness import config as C
    monkeypatch.setenv("MESHPOOL_PYTHON", sys.executable)
    launcher = C.office_launcher_dir({"XDG_CACHE_HOME": str(tmp_path / "cache"), "HOME": str(tmp_path),
                                      "LOCALAPPDATA": str(tmp_path / "cache")})
    fake, log = _stand_in(tmp_path)
    home = Path.home()
    mine = (home / "Library" / "Application Support" / "LibreOffice" / "4").as_uri()
    (tmp_path / "book.xlsx").write_bytes(b"PK\x03\x04 a stand-in workbook")
    cmd = (f"cd '{tmp_path}' && /Applications/LibreOffice.app/Contents/MacOS/soffice -env:UserInstallation={mine} "
           "--headless --convert-to xlsx --outdir _rc book.xlsx")
    r = subprocess.run(["bash", "-c", SB.system_office_rewrite(cmd, launcher)[0]], env=_env(tmp_path, fake),
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    prof = [a for a in log.read_text().splitlines() if a.startswith("-env:UserInstallation=")]
    assert len(prof) == 1 and "meshpool-soffice-" in prof[0] and "Application%20Support" not in prof[0]
    assert "your own LibreOffice profile is left alone" in r.stderr


def test_users_profile_names_every_platforms_default():
    from meshpool_harness import soffice_cli as S
    home = Path.home()
    assert S.users_profile("-env:UserInstallation=" + (home / "Library/Application Support/LibreOffice/4").as_uri())
    assert S.users_profile("-env:UserInstallation=" + (home / ".config/libreoffice/4").as_uri())
    assert S.users_profile("-env:UserInstallation=$SYSUSERCONFIG/LibreOffice/4")
    assert not S.users_profile("-env:UserInstallation=" + (home / ".cache/meshpool/p").as_uri())
    assert not S.users_profile("--convert-to")


@posix
def test_opening_a_file_with_nothing_to_do_says_so_at_once(tmp_path, monkeypatch, capsys):
    """`open -a LibreOffice book.xlsx` becomes `soffice book.xlsx`: with no window LibreOffice would sit there until
    the timeout, so the launcher says what to do instead."""
    from meshpool_harness import office_runtime
    from meshpool_harness import soffice_cli as S
    fake, log = _stand_in(tmp_path)
    monkeypatch.setattr(office_runtime, "find_soffice", lambda: str(fake))
    assert S.main(["soffice", "book.xlsx"]) == 2
    assert "--convert-to" in capsys.readouterr().err and not log.exists()
    assert S.nothing_to_do(["--headless", "book.xlsx"]) and not S.nothing_to_do(["--convert-to", "pdf", "a.docx"])
    assert not S.nothing_to_do(["--version"]) and not S.nothing_to_do(["macro:///Standard.Module1.Main"])
