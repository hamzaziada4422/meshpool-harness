"""LibreOffice for the agents: one `soffice` for every agent's shell whose conversions run on the app session's one
LibreOffice (office_runtime), LibreOffice's own folder (and its python) off PATH, and conversions that run outside
the sandbox where LibreOffice cannot start. Reports: "LibreOffice python is failing and does not always work"."""
import os
import sys
from pathlib import Path

import pytest

from meshpool_harness import soffice_cli as S

posix = pytest.mark.skipif(os.name == "nt", reason="POSIX shell programs")


# ------------------------------------------------------------------------------------------------ the command line
# The agents' soffice used to start a LibreOffice of its own per command (a fresh profile each time, see the Dec 2026
# office audit). Conversions now go to office_runtime.convert, which runs them on the app session's one LibreOffice
# with its own profile and the clean environment (tests/test_office_runtime.py covers those); anything that is not a
# conversion is refused, so nothing outside office_runtime starts LibreOffice.
def test_conversions_are_read_and_everything_else_is_refused():
    assert S.parse(["--headless", "--convert-to", "pdf", "--outdir", "out", "a.docx", "b.pptx"]) == {
        "mode": "convert", "to": "pdf", "outdir": "out", "infilter": "", "files": ["a.docx", "b.pptx"]}
    one_dash = S.parse(["-headless", "-convert-to", "pdf:writer_pdf_Export", "-outdir", "o", "a.docx"])
    assert one_dash["to"] == "pdf:writer_pdf_Export" and one_dash["outdir"] == "o"
    own = S.parse(["-env:UserInstallation=file:///mine", "--norestore", "--infilter=writer_pdf_import",
                   "--convert-to=docx", "s.pdf"])
    assert own["to"] == "docx" and own["infilter"] == "writer_pdf_import" and own["files"] == ["s.pdf"]
    assert S.parse(["--cat", "a.docx"])["mode"] == "cat"
    assert S.parse(["--version"])["mode"] == "version"
    for refused in (["a.docx"], ["--headless", "macro:///Standard.Module1.Main", "a.docx"],
                    ["--print-to-file", "a.docx"], ["--accept=socket,port=2002;urp;"], ["--convert-to", "pdf"],
                    ["--convert-to"], ["--show", "a.odp"], ["-env:SomethingElse=1", "--convert-to", "pdf", "a.docx"], []):
        assert S.parse(refused) is None, refused


def test_the_launcher_converts_on_the_one_libreoffice(tmp_path, monkeypatch, capsys):
    from meshpool_harness import office_runtime
    seen = []

    def convert(src, to, out_dir, **kw):
        seen.append((Path(src), to, Path(out_dir), kw.get("recalc"), kw.get("infilter")))
        if Path(src).name == "bad.docx":
            raise office_runtime.ConvertFailed("LibreOffice could not convert bad.docx: LibreOffice made no file")
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        out = Path(out_dir) / (Path(src).stem + "." + to.split(":")[0])
        out.write_text("a,b\n" if to == "csv" else "made")
        return out
    monkeypatch.setattr(office_runtime, "find_soffice", lambda: "/opt/lo/soffice")
    monkeypatch.setattr(office_runtime, "convert", convert)
    monkeypatch.chdir(tmp_path)
    for n in ("a.docx", "bad.docx", "m.xlsx"):
        (tmp_path / n).write_text("x")
    assert S.main(["soffice", "--headless", "--convert-to", "pdf", "--outdir", "out", "a.docx"]) == 0
    assert seen[-1] == (tmp_path / "a.docx", "pdf", tmp_path / "out", False, "")
    assert f"convert {tmp_path / 'a.docx'} -> {tmp_path / 'out' / 'a.pdf'}" in capsys.readouterr().out
    assert S.main(["soffice", "--convert-to", "xlsx", "m.xlsx", "--outdir", "r"]) == 0
    assert seen[-1][1:4] == ("xlsx", tmp_path / "r", True)                # a workbook to a workbook: recalculated
    assert S.main(["soffice", "--convert-to", "pdf", "m.xlsx"]) == 0 and seen[-1][2:4] == (tmp_path, False)
    assert S.main(["soffice", "--convert-to", "pdf", "a.docx", "bad.docx", "gone.docx"]) == 1
    err = capsys.readouterr().err
    assert "LibreOffice could not convert bad.docx: LibreOffice made no file" in err and "gone.docx: there is no" in err
    assert S.main(["soffice", "--cat", "m.xlsx"]) == 0 and capsys.readouterr().out == "a,b\n"
    n = len(seen)
    assert S.main(["soffice", "a.docx"]) == 2 and len(seen) == n           # opening a window: refused, nothing runs
    assert "runs conversions only" in capsys.readouterr().err


def test_the_launcher_with_the_real_libreoffice(tmp_path, monkeypatch, capsys):
    from meshpool_harness import office_runtime
    if not office_runtime.find_soffice():
        pytest.skip("LibreOffice is not installed here")
    from docx import Document
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_OFFICE_JOB", "job-cli")
    monkeypatch.chdir(tmp_path)
    d = Document()
    d.add_paragraph("hello from the agent")
    d.save(str(tmp_path / "a.docx"))
    assert S.main(["soffice", "--headless", "--convert-to", "pdf", "--outdir", "out", "a.docx"]) == 0
    assert (tmp_path / "out" / "a.pdf").read_bytes()[:4] == b"%PDF"
    assert S.main(["soffice", "--cat", "a.docx"]) == 0 and "hello from the agent" in capsys.readouterr().out
    st = office_runtime.job_stats("job-cli")
    assert st["conversions"] + st["cache_hits"] == 2
    office_runtime.shutdown()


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
