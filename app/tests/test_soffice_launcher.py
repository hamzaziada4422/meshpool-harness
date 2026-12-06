"""LibreOffice for the agents, the way Hermes Agent runs it: one `soffice` for every agent's shell, a fresh profile and a
clean environment per command, LibreOffice's own folder (and its python) off PATH, and conversions that run outside
the sandbox where LibreOffice cannot start. Reports: "LibreOffice python is failing and does not always work"."""
import os
import stat
import sys
import tempfile
from pathlib import Path

import pytest

from meshpool_harness import soffice_cli as S

posix = pytest.mark.skipif(os.name == "nt", reason="POSIX shell programs")


# ------------------------------------------------------------------------------------------------ the command line
def test_each_command_gets_its_own_profile_and_no_window():
    prof = str(Path(tempfile.gettempdir()) / "p")                      # an absolute folder on every system
    cmd = S.build("/x/soffice", ["--convert-to", "pdf", "a.docx"], prof)
    assert cmd[0] == "/x/soffice" and cmd[-3:] == ["--convert-to", "pdf", "a.docx"]
    assert f"-env:UserInstallation={Path(prof).as_uri()}" in cmd and "--norestore" in cmd and "--headless" in cmd
    # the agent's own profile, flags and order stay as typed
    own = S.build("/x/soffice", ["-env:UserInstallation=file:///mine", "--headless", "--norestore", "--cat", "a.docx"],
                  prof)
    assert own == ["/x/soffice", "-env:UserInstallation=file:///mine", "--headless", "--norestore", "--cat", "a.docx"]
    # opening a file for the user is not made headless; with the sandbox's profile no other is added
    assert "--headless" not in S.build("/x/soffice", ["a.docx"], prof)
    assert not any(a.startswith("-env:") for a in S.build("/x/soffice", ["--convert-to", "pdf", "a.docx"], None))


@posix
def test_the_launcher_runs_libreoffice_cleanly_and_tidies_up(tmp_path, monkeypatch):
    """A stand-in soffice that records what it got: a fresh profile that is gone afterwards, no PYTHONHOME or PYTHONPATH
    from meshpool's Python, the output and exit code passed through."""
    log = tmp_path / "log.txt"
    fake = tmp_path / "soffice"
    fake.write_text("#!/bin/sh\n"
                    f'echo "args: $*" > "{log}"\necho "home: ${{PYTHONHOME:-none}} path: ${{PYTHONPATH:-none}}" >> "{log}"\n'
                    'echo "convert a.docx -> a.pdf"\nexit 3\n')
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    from meshpool_harness import lo_run, office_runtime
    monkeypatch.setattr(office_runtime, "find_soffice", lambda: str(fake))
    monkeypatch.setattr(lo_run, "mark_warm", lambda exe: None)
    monkeypatch.setattr(lo_run, "is_warm", lambda exe: True)
    monkeypatch.setenv("PYTHONHOME", "/app/python")
    monkeypatch.setenv("PYTHONPATH", "/app/code")
    monkeypatch.delenv("UserInstallation", raising=False)
    made = []
    real = S.tempfile.mkdtemp
    monkeypatch.setattr(S.tempfile, "mkdtemp", lambda **kw: made.append(real(**kw)) or made[-1])
    assert S.main(["soffice", "--convert-to", "pdf", "a.docx"]) == 3
    text = log.read_text()
    assert f"-env:UserInstallation={Path(made[0]).as_uri()}" in text and "--headless" in text
    assert "home: none path: none" in text
    assert made and not Path(made[0]).exists()                          # the profile is removed
    # in the sandbox (it sets UserInstallation to a folder it made writable) the profile is made inside that folder
    # and passed on the command line: LibreOffice never sees the variable (soffice_env drops it), so leaving it to
    # the variable started LibreOffice on the default profile, which the sandbox forbids writing (it crashed)
    box = tmp_path / "sandbox-profile"
    monkeypatch.setenv("UserInstallation", box.as_uri())
    made.clear()
    assert S.main(["soffice", "--convert-to", "pdf", "a.docx"]) == 3
    assert made and Path(made[0]).parent == box
    assert f"-env:UserInstallation={Path(made[0]).as_uri()}" in log.read_text()
    assert not Path(made[0]).exists()


def test_harmless_libreoffice_noise_is_left_out():
    out = S.quiet("Warning: failed to launch javaldx - java may not function correctly\nconvert a.docx -> a.pdf\n")
    assert out == "convert a.docx -> a.pdf\n"


def test_no_libreoffice_says_why(monkeypatch, capsys):
    from meshpool_harness import office_runtime
    monkeypatch.setattr(office_runtime, "find_soffice", lambda: None)
    monkeypatch.setattr(office_runtime, "unavailable_reason", lambda: "LibreOffice is not installed")
    assert S.main(["soffice", "--version"]) == 1
    assert "soffice: LibreOffice is not installed" in capsys.readouterr().err


# ------------------------------------------------------------------------------------------------ on PATH
def test_the_launcher_programs_start_meshpools_python_without_its_settings(tmp_path, monkeypatch):
    from meshpool_harness import config as C
    monkeypatch.setenv("MESHPOOL_PYTHON", sys.executable)
    monkeypatch.setattr(C, "_OFFICE_BIN", {})
    d = Path(C.office_launcher_dir({"HOME": str(tmp_path), "LOCALAPPDATA": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path)}))
    assert d.name == "office-bin" and d.is_dir()
    names = {"soffice", "libreoffice"} | ({"soffice.cmd", "libreoffice.cmd"} if os.name == "nt" else set())
    assert names <= {p.name for p in d.iterdir()}
    body = (d / "soffice").read_text()
    assert "-E -s -B" in body and "soffice_cli.py" in body                # no PYTHONHOME, no user site, no bytecode
    if os.name != "nt":
        assert os.access(d / "soffice", os.X_OK)
    assert C.office_launcher_dir({"HOME": str(tmp_path), "LOCALAPPDATA": str(tmp_path),
                                  "XDG_CACHE_HOME": str(tmp_path)}) == str(d)


@pytest.mark.parametrize("plat, lo_on_path", [("linux", False), ("win32", False), ("darwin", True)])
def test_libreoffices_folder_and_its_python_stay_off_path(tmp_path, monkeypatch, plat, lo_on_path):
    """Linux and Windows LibreOffice keep their own python (python.exe) in the program folder: on PATH, a `python`
    typed in an agent's shell ran it, without the packages the agent expected. The launcher folder goes there instead;
    with no launcher, only the Mac folder (which holds no python) may stand in."""
    from meshpool_harness import bundled
    from meshpool_harness import config as C
    vendor = tmp_path / "vendor"
    lo = vendor / "libreoffice" / ("LibreOffice.app/Contents/MacOS" if plat == "darwin" else "program")
    lo.mkdir(parents=True)
    monkeypatch.setattr(bundled, "packaged", lambda: True)
    monkeypatch.setattr(bundled, "vendor_dir", lambda name: vendor / name)
    monkeypatch.setattr(bundled.sys, "platform", plat)
    monkeypatch.setattr(C, "office_launcher_dir", lambda env=None: str(tmp_path / "office-bin"))
    front = bundled.front_dirs()
    assert str(tmp_path / "office-bin") in front and str(lo) not in front
    monkeypatch.setattr(C, "office_launcher_dir", lambda env=None: "")
    assert (str(lo) in bundled.front_dirs()) is lo_on_path


@posix
def test_the_launcher_is_not_taken_for_a_system_libreoffice(tmp_path, monkeypatch):
    from meshpool_harness import office_runtime
    d = tmp_path / "office-bin"
    d.mkdir()
    (d / "soffice").write_text("#!/bin/sh\n# meshpool's LibreOffice for the agents\n")
    (d / "soffice").chmod(0o755)
    monkeypatch.setenv("PATH", str(d))
    assert office_runtime._system_copy() is None
    assert office_runtime._launcher(str(d / "soffice"))


# ------------------------------------------------------------------------------------------------ the sandbox
@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))          # the home folder on Windows
    (tmp_path / "home" / ".ssh").mkdir(parents=True)
    (tmp_path / "home" / ".ssh" / "id_rsa").write_text("key")
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.docx").write_text("x")
    (root / "b.pptx").write_text("x")
    return root


@pytest.mark.parametrize("command, outside", [
    ("soffice --headless --convert-to pdf a.docx", True),
    ("mkdir -p out && soffice --headless --convert-to pdf --outdir out a.docx b.pptx", True),
    ("soffice --headless --convert-to pdf *.docx", True),
    ("libreoffice --headless --convert-to 'pdf:writer_pdf_Export' --outdir out a.docx", True),
    pytest.param("libreoffice --headless --convert-to pdf --outdir /tmp/x a.docx", True,
                 marks=pytest.mark.skipif(os.name == "nt", reason="/tmp is not a Windows folder; no sandbox there")),
    ("soffice -headless -convert-to pdf a.docx", True),                       # LibreOffice's one-dash spelling
    ("soffice --cat a.docx", True),
    ("soffice --headless --convert-to pdf a.docx | tee log", False),          # anything else keeps the sandbox
    ("soffice --headless --convert-to pdf a.docx > log", False),
    ("soffice --headless --convert-to pdf a.docx && rm -rf ~", False),
    ("python3 make.py && soffice --convert-to pdf a.docx", False),
    ("soffice --headless --convert-to pdf $(cat list)", False),
    ("soffice --headless --convert-to pdf a.docx &", False),
    ("soffice --headless --convert-to pdf --outdir ~/Desktop a.docx", False),  # writes only where the sandbox would
    ("soffice --headless --convert-to pdf ~/.ssh/id_rsa", False),             # reads nothing it hides
    ("soffice a.docx", False),                                                # opens a window
    ("soffice --headless 'macro:///Standard.Module1.Main' a.docx", False),
    ("soffice -env:UserInstallation=file:///tmp/p --convert-to pdf a.docx", False),
    ("soffice --headless --print-to-file a.docx", False),
    ("mkdir -p ~/elsewhere && soffice --convert-to pdf a.docx", False),
    ("", False),
])
def test_only_plain_conversions_in_the_project_leave_the_sandbox(project, command, outside):
    from meshpool_harness.core import sandbox as SB
    assert SB.office_only(command, project) is outside


@pytest.mark.skipif(os.name == "nt", reason="there is no sandbox on Windows: every command runs the same way")
def test_the_shell_runs_a_conversion_outside_the_sandbox_and_the_rest_inside(project, monkeypatch):
    """A step that ran without a question is sandboxed with its network cut: on a Mac LibreOffice cannot open the
    local socket it needs, so `soffice --convert-to` failed or worked depending on whether the step was asked."""
    from meshpool_harness.core import sandbox as SB
    from meshpool_harness.core import tools as T
    ws = T.Workspace(str(project), str(project / ".run"))
    ws.get_mode = lambda: "ask"
    wrapped, ran = [], []
    monkeypatch.setattr(SB, "requested", lambda mode=None: True)
    monkeypatch.setattr(SB, "wrap", lambda argv, root, **kw: wrapped.append(argv) or ["sandboxed"] + argv)

    class R:
        returncode, stdout, stderr = 0, "", ""
    monkeypatch.setattr(ws, "_proc", lambda args, env, timeout_s, **kw: ran.append(args) or R())
    ws.__dict__["sbx_offline"] = {"soffice --headless --convert-to pdf a.docx", "ls"}
    ws.bash("soffice --headless --convert-to pdf a.docx")
    assert ran[-1][0] != "sandboxed" and not wrapped
    ws.bash("ls")
    assert ran[-1][0] == "sandboxed" and wrapped


def test_paths_compare_without_regard_to_case_where_the_system_does(monkeypatch):
    """Windows paths are not case sensitive: a secret folder spelled ~\\.SSH is the same folder as ~\\.ssh."""
    from meshpool_harness.core import sandbox as SB
    monkeypatch.setattr(SB.os.path, "normcase", lambda s: s.replace("/", SB.os.sep))   # case-sensitive (Linux)
    assert SB._under("/home/x/.ssh/id_rsa", "/home/x/.ssh") and not SB._under("/home/x/.SSH/id_rsa", "/home/x/.ssh")
    monkeypatch.setattr(SB.os.path, "normcase", lambda s: s.lower().replace("/", SB.os.sep))   # Windows
    assert SB._under("/Home/X/.SSH/id_rsa", "/home/x/.ssh") and not SB._under("/home/x/.sshx", "/home/x/.ssh")
