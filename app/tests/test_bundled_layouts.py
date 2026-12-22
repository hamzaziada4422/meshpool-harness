"""The packaged app finds what the release build puts in each bundle: the real folder and file names of the Mac apps
(Apple silicon and Intel), the Windows install and the Linux download, built here as stub files. A lookup that only
matches a name the build does not produce (MinGit's mingw64 after it became ucrt64, python3 on Windows, the
LibreOffice fonts outside Linux) fails here instead of on a customer's computer."""
import importlib.util
import os
import sys
from pathlib import Path

import pytest

from meshpool_harness import bundled, config

ROOT = Path(__file__).resolve().parents[2]

# Where packaging/build_all.py puts each bundle's root (config.APP.parent), and the files a lookup needs there.
RES = {"mac-arm64": "Meshpool.app/Contents/Resources", "mac-x64": "Meshpool.app/Contents/Resources",
       "win-x64": "Meshpool", "linux-x64": "Meshpool"}
LO_FONTS = {"mac-arm64": "LibreOffice.app/Contents/Resources/fonts/truetype",
            "mac-x64": "LibreOffice.app/Contents/Resources/fonts/truetype",
            "win-x64": "share/fonts/truetype", "linux-x64": "share/fonts/truetype"}
GIT = {"mac-arm64": ["git/bin/git"], "mac-x64": ["git/bin/git"], "linux-x64": ["git/bin/git"],
       # MinGit 2.56.1 (the pinned zip): cmd/git.exe, ucrt64/bin/git.exe, usr/bin/sh.exe (+ bash.exe from the build)
       "win-x64": ["git/cmd/git.exe", "git/ucrt64/bin/git.exe", "git/usr/bin/sh.exe", "git/usr/bin/bash.exe"]}
PLATS = list(RES)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = m
    spec.loader.exec_module(m)
    return m


def _touch(p: Path, data: bytes = b"stub") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


@pytest.fixture
def layout(tmp_path, monkeypatch):
    """layout(plat) -> the bundle root, with config.APP pointing at its app folder and the app counted as packaged."""
    def make(plat):
        root = tmp_path / plat / RES[plat]
        (root / "app").mkdir(parents=True)
        (root / ("runtime" if plat == "win-x64" else "python")).mkdir()
        for f in GIT[plat]:
            _touch(root / f)
        for face in ("Carlito-Regular", "Carlito-Bold", "LiberationSans-Regular", "LiberationSans-Bold"):
            _touch(root / "app" / "vendor" / "libreoffice" / LO_FONTS[plat] / f"{face}.ttf")
        monkeypatch.setattr(config, "APP", root / "app")
        monkeypatch.setattr(bundled, "packaged", lambda: True)
        return root
    return make


def _as(monkeypatch, plat):
    """The lookups' view of the platform. os.name is set only around calls that build no new Path (pathlib picks
    WindowsPath from it)."""
    monkeypatch.setattr(sys, "platform", {"mac-arm64": "darwin", "mac-x64": "darwin", "win-x64": "win32"}.get(plat, "linux"))


# ---------------------------------------------------------------- Git: MinGit's programs folder is on PATH
@pytest.mark.parametrize("plat", PLATS)
def test_the_folder_holding_the_real_git_is_put_on_path(layout, monkeypatch, plat):
    """bundled.git_dirs listed MinGit's mingw64/bin, but MinGit 2.56.1 (the pinned zip) has ucrt64/bin and no
    mingw64: on Windows only the cmd/ wrapper and usr/bin went on PATH, never the folder git.exe and its helpers
    (git-remote-https, git-credential-manager) are in."""
    root = layout(plat)
    _as(monkeypatch, plat)
    monkeypatch.setattr(os, "name", "nt" if plat == "win-x64" else "posix")
    dirs, git = bundled.git_dirs(), bundled.bundled_git()
    monkeypatch.undo()
    rel = [d.relative_to(root).as_posix() for d in dirs]
    want = {"win-x64": ["git/cmd", "git/ucrt64/bin", "git/usr/bin"]}.get(plat, ["git/bin"])
    assert rel == want
    assert git and Path(git).is_file() and root in Path(git).parents


def test_an_older_mingit_with_mingw64_still_works(tmp_path, monkeypatch):
    root = tmp_path / "Meshpool"
    for f in ("git/cmd/git.exe", "git/mingw64/bin/git.exe", "git/usr/bin/bash.exe"):
        _touch(root / f)
    monkeypatch.setattr(bundled, "root", lambda: root)
    monkeypatch.setattr(os, "name", "nt")
    rel = [d.relative_to(root).as_posix() for d in bundled.git_dirs()]
    monkeypatch.undo()
    assert rel == ["git/cmd", "git/mingw64/bin", "git/usr/bin"]


def test_the_pinned_mingit_has_the_folders_the_app_looks_for():
    """The pinned MinGit's programs folder is one bundled.git_dirs knows (checked against the zip, 2.56.1)."""
    bt = _load("mp_bundled_tools", ROOT / "packaging" / "bundled_tools.py")
    assert "2.56.1" in bt.MINGIT_URL                    # the zip whose layout GIT["win-x64"] copies
    assert "ucrt64" in bundled.MINGIT_PROGRAM_DIRS


# ---------------------------------------------------------------- the git panel uses the bundled Git
@pytest.mark.parametrize("plat", PLATS)
def test_the_git_panel_uses_the_git_inside_the_app(layout, monkeypatch, plat):
    """workbench.git_exe took /opt/homebrew/bin/git or /usr/local/bin/git first, so on a Mac with Homebrew the Git
    panel, clone and branch checks ran the customer's Git while everything else ran the app's own."""
    from meshpool_harness.ui import workbench
    root = layout(plat)
    _as(monkeypatch, plat)
    real = os.path.exists
    monkeypatch.setattr(os.path, "exists", lambda p: str(p) in ("/opt/homebrew/bin/git", "/usr/local/bin/git") or real(p))
    monkeypatch.setattr("shutil.which", lambda n, *a, **k: "/usr/local/bin/" + n)
    monkeypatch.setattr(os, "name", "nt" if plat == "win-x64" else "posix")
    got = workbench.git_exe()
    monkeypatch.undo()
    assert got and root in Path(got).parents, got


# ---------------------------------------------------------------- python3 on Windows
def test_the_windows_runtime_answers_to_python3(tmp_path, monkeypatch):
    """Skills and models type python3 (transcribe-audio, notebooks). python-build-standalone's Windows Python has only
    python.exe and pythonw.exe, so on Windows python3 ran the Microsoft Store stub in WindowsApps. The build copies
    python.exe to python3.exe beside it."""
    ba = _load("mp_build_all_layouts", ROOT / "packaging" / "build_all.py")
    rt = tmp_path / "deps" / "rt-win" / "python"
    _touch(rt / "python.exe", b"MZpython")
    _touch(rt / "pythonw.exe", b"MZpythonw")
    _touch(rt / "python312.dll", b"MZdll")
    monkeypatch.setitem(ba.RT, "win", rt)
    root = tmp_path / "Meshpool"
    root.mkdir()
    ba.win_runtime(root)
    for name in ("python.exe", "pythonw.exe", "python3.exe"):
        assert (root / "runtime" / name).is_file(), name
    assert (root / "runtime" / "python3.exe").read_bytes() == b"MZpython"


def test_a_windows_python_without_python_exe_stops_the_build(tmp_path):
    bt = _load("mp_bundled_tools", ROOT / "packaging" / "bundled_tools.py")
    with pytest.raises(bt.BundleError, match="python.exe"):
        bt.add_python_aliases(tmp_path)


def test_the_alias_moves_the_runtime_so_updates_take_the_installer():
    """The python3.exe alias is made in bundled_tools.py, a file the release marks as runtime: a Windows copy that
    updates gets the full installer (with python3.exe), not only the in-place code update."""
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "--runtime-file packaging/bundled_tools.py" in wf
    assert "add_python_aliases" in (ROOT / "packaging" / "build_all.py").read_text(encoding="utf-8")


# ---------------------------------------------------------------- the fonts decks are measured with
@pytest.mark.parametrize("plat", PLATS)
def test_office_faces_are_measured_with_the_fonts_in_the_apps_libreoffice(layout, monkeypatch, plat):
    """Calibri, Arial, Cambria and Times New Roman are measured with their metric twins (Carlito, Liberation,
    Caladea). Those were found only through fc-match or /usr/share/fonts (Linux), so on macOS and Windows every deck
    in those faces was measured at a guessed width, although the app's LibreOffice carries the files."""
    from engines.forge import common as CM
    root = layout(plat)
    _as(monkeypatch, plat)
    monkeypatch.setattr("shutil.which", lambda n, *a, **k: None)          # no fc-match on macOS or Windows
    monkeypatch.setattr(CM, "_windows_office_face", lambda *a, **k: None)  # a machine without Office's own fonts
    lo = root / "app" / "vendor" / "libreoffice" / LO_FONTS[plat]
    CM.font_file.cache_clear()
    try:
        assert CM.font_file("Calibri", False, False, (("Calibri", "Carlito"),)) == (str(lo / "Carlito-Regular.ttf"), False)
        assert CM.font_file("Arial", True, False, (("Arial", "Liberation Sans"),)) == (
            str(lo / "LiberationSans-Bold.ttf"), False)
        assert CM.font_file("Liberation Sans", False, False, ()) == (str(lo / "LiberationSans-Regular.ttf"), True)
        # the engine's own Selawik still wins, but on a Mac: LibreOffice there never sees it and draws the deck in Arial's
        # twin, so that is the face to measure with (0.0.52, words broke in a deck measured with Selawik)
        path, _ = CM.font_file("Segoe UI", False, False, ())
        assert Path(path).name == ("LiberationSans-Regular.ttf" if plat.startswith("mac") else "Selawik-Regular.ttf")
    finally:
        CM.font_file.cache_clear()


def test_a_source_checkout_without_a_bundled_libreoffice_is_unchanged(tmp_path, monkeypatch):
    from engines.forge import common as CM
    monkeypatch.setattr(config, "APP", tmp_path / "app")
    from meshpool_harness import office_runtime
    monkeypatch.setattr(office_runtime, "find_soffice", lambda: None)
    assert CM._bundled_office_font("Carlito", "") is None


def test_the_libreoffice_in_use_lends_its_fonts_when_the_app_carries_none(tmp_path, monkeypatch):
    """Windows CI and a developer's MH_SOFFICE: LibreOffice in C:\\Program Files carries Carlito; Calibri was measured
    at a guessed width because only the app's own copy was searched."""
    from engines.forge import common as CM
    from meshpool_harness import office_runtime
    monkeypatch.setattr(config, "APP", tmp_path / "app")
    root = tmp_path / "LibreOffice"
    (root / "program").mkdir(parents=True)
    (root / "program" / "soffice.exe").write_bytes(b"")
    fonts = root / "share" / "fonts" / "truetype"
    fonts.mkdir(parents=True)
    (fonts / "Carlito-Bold.ttf").write_bytes(b"x")
    monkeypatch.setattr(office_runtime, "find_soffice", lambda: str(root / "program" / "soffice.exe"))
    assert CM._bundled_office_font("Carlito", "Bold") == str((fonts / "Carlito-Bold.ttf").resolve())


def test_windows_measures_calibri_with_the_system_file(tmp_path, monkeypatch):
    from engines.forge import common as CM
    win = tmp_path / "Windows"
    (win / "Fonts").mkdir(parents=True)
    (win / "Fonts" / "calibrib.ttf").write_bytes(b"x")
    monkeypatch.setattr(CM, "_on_windows", lambda: True)
    monkeypatch.setenv("WINDIR", str(win))
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    assert CM._windows_office_face("Calibri", True, False) == str(win / "Fonts" / "calibrib.ttf")
    assert CM._windows_office_face("Calibri", False, False) is None
    assert CM._windows_office_face("Comic Sans MS", True, False) is None


# ---------------------------------------------------------------- LibreOffice's fonts from the Windows MSI
@pytest.mark.parametrize("fonts_dir", ["Fonts", "Windows/Fonts", "PFiles/Fonts"])
def test_the_msi_fonts_reach_share_fonts_truetype_wherever_the_unpack_put_them(tmp_path, fonts_dir):
    """Release 0.0.20: msiextract leaves the fonts in Fonts/, msiexec /a (the Windows build) elsewhere under TARGETDIR.
    The Windows smoke test failed with no Carlito. Every .ttf and .otf left outside the LibreOffice folder is copied."""
    bt = _load("mp_bundled_tools", ROOT / "packaging" / "bundled_tools.py")
    out, dest = tmp_path / "x", tmp_path / "dest"
    for f in ("Carlito-Regular.ttf", "LiberationSans-Bold.ttf", "readme.txt"):
        _touch(out / fonts_dir / f)
    (dest / "share" / "fonts" / "truetype").mkdir(parents=True)
    (dest / "share" / "fonts" / "truetype" / "LiberationSans-Bold.ttf").write_text("keep")
    assert bt.collect_msi_fonts(out, dest) == 1
    have = sorted(p.name for p in (dest / "share" / "fonts" / "truetype").iterdir())
    assert have == ["Carlito-Regular.ttf", "LiberationSans-Bold.ttf"]
    assert (dest / "share" / "fonts" / "truetype" / "LiberationSans-Bold.ttf").read_text() == "keep"


# The two real layouts, read from the pinned MSI's Directory table (msiinfo export LibreOffice_26.2.7.3_Win_x86-64.msi
# Directory): INSTALLLOCATION is "LIBREO~1|LibreOffice:." and ProgramFiles64Folder ".", so msiexec /a, which lays files
# out by the source names, puts program/ and share/ straight in TARGETDIR, beside Fonts (FontsFolder, where Carlito's
# component goes), System and System64. msiextract keeps LibreOffice in a folder of its own named "LibreOffice:.".
_MSI_LAYOUTS = {"msiexec /a (Windows build)": "", "msiextract": "LibreOffice:."}


@pytest.mark.parametrize("lo_dir", [pytest.param(v, marks=pytest.mark.skipif(
    bool(v) and os.name == "nt", reason="msiextract is the Linux cross-build tool; its folder name has a colon")) for v in
    _MSI_LAYOUTS.values()], ids=list(_MSI_LAYOUTS))
def test_the_windows_unpack_keeps_carlito_and_leaves_windows_folders_out_of_the_app(tmp_path, monkeypatch, lo_dir):
    """Release 0.0.20, second Windows failure: msiexec /a puts LibreOffice's folders straight in TARGETDIR, so moving
    everything in it took Fonts/ into the app too, and no font was left to find ("0 files"). The Windows folders stay
    out of the app, and Carlito ends in share/fonts/truetype. The System64 runtime holds an x64 and an ARM64 copy under
    the same names (the ARM64 one is unpacked last), so it is never copied next to soffice.exe: the x64 copy comes
    from the MSI by its File key (msi_vc_runtime)."""
    bt = _load("mp_bundled_tools", ROOT / "packaging" / "bundled_tools.py")
    vc_calls = []

    def fake_vc(msi, program):
        vc_calls.append((msi, program))
        for n in bt.VC_RUNTIME:
            (program / n).write_text("x64 copy from the MSI by File key")
        return list(bt.VC_RUNTIME)
    monkeypatch.setattr(bt, "msi_vc_runtime", fake_vc)

    def fake_unpack(cmd, timeout=1800):
        out = Path(next(a for a in cmd if a.startswith("TARGETDIR=")).split("=", 1)[1]) if cmd[0] == "msiexec" \
            else Path(cmd[cmd.index("-C") + 1])
        lo = out / lo_dir if lo_dir else out
        for rel in ("program/soffice.exe", "program/mergedlo.dll", "share/registry/main.xcd", "NOTICE"):
            _touch(lo / rel)
        for rel in ("Fonts/Carlito-Regular.ttf", "Fonts/LiberationSans-Regular.ttf", "System64/vcruntime140.dll",
                    "System/vcruntime140.dll"):
            _touch(out / rel)
    monkeypatch.setattr(bt, "_run", fake_unpack)
    if not lo_dir:                                        # the msiexec branch, without changing os.name for pathlib

        class _WinOS:
            name = "nt"

            def __getattr__(self, k):
                return getattr(os, k)
        monkeypatch.setattr(bt, "os", _WinOS())
    monkeypatch.setattr(bt.shutil, "which", lambda n: "/usr/bin/msiextract" if n == "msiextract" else None)
    dest = tmp_path / "lo"
    bt.extract(tmp_path / "lo.msi", dest, "win-x64")
    assert sorted(p.name for p in dest.iterdir()) == ["NOTICE", "program", "share"]
    assert sorted(p.name for p in (dest / "share" / "fonts" / "truetype").iterdir()) == \
        ["Carlito-Regular.ttf", "LiberationSans-Regular.ttf"]
    assert vc_calls == [(tmp_path / "lo.msi", dest / "program")]
    assert (dest / "program" / "vcruntime140.dll").read_text() == "x64 copy from the MSI by File key"


def _pe_header(machine: int) -> bytes:
    b = bytearray(512)
    b[:2] = b"MZ"
    b[0x3C:0x40] = (0x80).to_bytes(4, "little")
    b[0x80:0x84] = b"PE\0\0"
    b[0x84:0x86] = machine.to_bytes(2, "little")
    return bytes(b)


def _fake_7z(bt, monkeypatch, tmp_path, machine_of):
    """A 7-Zip that lists x64, ARM64 and x86 copies of the runtime by File key and extracts what it is asked for."""
    import subprocess as sp
    keys = [f"{n}_{arch}.ID" for n in bt.VC_RUNTIME for arch in ("amd64", "arm64", "x86")]
    monkeypatch.setattr(bt, "_seven_zip", lambda: "/usr/bin/7z")
    real_run = sp.run

    def fake_list(cmd, **kw):
        if cmd[:2] == ["/usr/bin/7z", "l"]:
            return sp.CompletedProcess(cmd, 0, "".join(f"Path = {k}\nSize = 1\n\n" for k in keys), "")
        return real_run(cmd, **kw)
    monkeypatch.setattr(bt.subprocess, "run", fake_list)
    asked = []

    def fake_extract(cmd, timeout=1800):
        out = Path(next(a for a in cmd if a.startswith("-o"))[2:])
        for k in cmd[cmd.index(next(a for a in cmd if a.startswith("-o"))) + 1:]:
            asked.append(k)
            (out / k).write_bytes(_pe_header(machine_of(k)))
    monkeypatch.setattr(bt, "_run", fake_extract)
    return asked


def test_the_runtime_is_the_x64_copy_taken_by_its_file_key(tmp_path, monkeypatch):
    bt = _load("mp_bundled_tools", ROOT / "packaging" / "bundled_tools.py")
    asked = _fake_7z(bt, monkeypatch, tmp_path, lambda k: 0x8664 if "_amd64." in k else 0xAA64)
    program = tmp_path / "lo" / "program"
    program.mkdir(parents=True)
    assert bt.msi_vc_runtime(tmp_path / "lo.msi", program) == list(bt.VC_RUNTIME)
    assert asked and all("_amd64." in k for k in asked) and len(asked) == 5
    assert all(bt.pe_machine(program / n) == 0x8664 for n in bt.VC_RUNTIME)


def test_a_runtime_copy_that_is_not_x64_stops_the_build(tmp_path, monkeypatch):
    bt = _load("mp_bundled_tools", ROOT / "packaging" / "bundled_tools.py")
    _fake_7z(bt, monkeypatch, tmp_path, lambda k: 0xAA64)          # a damaged or mislabelled MSI
    program = tmp_path / "lo" / "program"
    program.mkdir(parents=True)
    with pytest.raises(bt.BundleError, match="not an x64 file"):
        bt.msi_vc_runtime(tmp_path / "lo.msi", program)


def test_no_7zip_is_a_clear_build_error(tmp_path, monkeypatch):
    bt = _load("mp_bundled_tools", ROOT / "packaging" / "bundled_tools.py")
    monkeypatch.setattr(bt, "_seven_zip", lambda: None)
    with pytest.raises(bt.BundleError, match="7-Zip"):
        bt.msi_vc_runtime(tmp_path / "lo.msi", tmp_path)
