"""Lowercase folder and file names (0.0.21 audit, C-copy-2: the owner chose to rename files too).

New installs get lowercase names: the data folder ("meshpool" in Application Support and %APPDATA%), the projects
folder (~/meshpool projects), the samples folder, the Windows install folder, the Start menu and Desktop shortcuts,
and meshpool.app in the disk image. An existing install keeps the folders it has and they are never renamed:
absolute paths under them are stored in chats, projects.json, project links, folder permissions and outside tools, and
on macOS a stored path keeps its case through Path.resolve(), so a case-only rename would make them stop matching.
Only the exact spelling on disk decides (os.listdir): on a case-insensitive Mac or Windows disk, exists() finds
"meshpool" whenever "Meshpool" is there. The release files keep their names: installed copies look for them.
"""
from __future__ import annotations

import os
import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from meshpool_harness import config as C

ROOT = Path(__file__).resolve().parents[2]


def _case_insensitive(monkeypatch):
    """Make exists() and is_dir() ignore case, the way a default Mac or Windows disk answers."""
    real_exists, real_is_dir = Path.exists, Path.is_dir

    def find(p: Path):
        parent = p.parent
        try:
            for n in os.listdir(parent):
                if n.lower() == p.name.lower():
                    return parent / n
        except OSError:
            return None
        return None

    monkeypatch.setattr(Path, "exists", lambda p, **k: real_exists(p) or (find(p) is not None and real_exists(find(p))))
    monkeypatch.setattr(Path, "is_dir", lambda p, **k: real_is_dir(p) or (find(p) is not None and real_is_dir(find(p))))


# ---------- the rule ------------------------------------------------------------------------------------------------
def test_new_installs_get_the_lowercase_name_and_an_existing_folder_is_kept(tmp_path, monkeypatch):
    assert C.kept_or_new(tmp_path, "meshpool", "Meshpool") == tmp_path / "meshpool"
    assert C.kept_or_new(tmp_path / "missing", "meshpool", "Meshpool") == tmp_path / "missing" / "meshpool"
    old = tmp_path / "Meshpool"
    old.mkdir()
    (old / "meshpool.config").write_text("MESHPOOL_API_KEY=sk-old\n")
    _case_insensitive(monkeypatch)
    assert (tmp_path / "meshpool").exists()              # what a case-insensitive disk says, so exists() cannot decide
    assert C.kept_or_new(tmp_path, "meshpool", "Meshpool") == old
    assert sorted(os.listdir(tmp_path)) == ["Meshpool"]  # nothing renamed, nothing new made
    assert (old / "meshpool.config").read_text() == "MESHPOOL_API_KEY=sk-old\n"


@pytest.mark.skipif(os.name == "nt", reason="needs a disk that tells Meshpool and meshpool apart; a Windows disk does not")
def test_on_a_case_sensitive_disk_with_both_the_old_folder_wins(tmp_path):
    (tmp_path / "Meshpool").mkdir()
    (tmp_path / "meshpool").mkdir()
    assert C.kept_or_new(tmp_path, "meshpool", "Meshpool") == tmp_path / "Meshpool"


class _NtOs:
    """os as config.py sees it on Windows (pathlib itself must keep working, so the real os.name is left alone)."""
    name = "nt"

    def __getattr__(self, attr):
        return getattr(os, attr)


class _PosixOs(_NtOs):
    """The same for Linux, when the tests run on Windows."""
    name = "posix"


def _windows(monkeypatch):
    monkeypatch.setattr(C.sys, "platform", "win32")
    monkeypatch.setattr(C, "os", _NtOs())


# ---------- the data folder ------------------------------------------------------------------------------------------
@pytest.fixture
def no_home_env(tmp_path, monkeypatch):
    monkeypatch.delenv("MESHPOOL_HOME", raising=False)
    monkeypatch.delenv("MESHPOOL_CONFIG", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    return tmp_path


def test_the_data_folder_on_a_new_mac_and_windows_install_is_lowercase(no_home_env, monkeypatch):
    t = no_home_env
    monkeypatch.setattr(C.sys, "platform", "darwin")
    assert C.home() == t / "Library" / "Application Support" / "meshpool"
    _windows(monkeypatch)
    assert C.user_home_default() == t / "appdata" / "meshpool"


def test_an_existing_data_folder_keeps_working(no_home_env, monkeypatch):
    t = no_home_env
    mac = t / "Library" / "Application Support" / "Meshpool"
    (mac / "runs").mkdir(parents=True)
    (mac / "meshpool.config").write_text("MESHPOOL_API_KEY=sk-mac\n")
    win = t / "appdata" / "Meshpool"
    win.mkdir(parents=True)
    _case_insensitive(monkeypatch)
    monkeypatch.setattr(C.sys, "platform", "darwin")
    assert C.home() == mac and C.config_path() == mac / "meshpool.config"
    assert os.listdir(mac.parent) == ["Meshpool"]
    _windows(monkeypatch)
    assert C.user_home_default() == win


def test_linux_keeps_its_lowercase_data_folder(no_home_env, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(no_home_env / "xdg"))
    monkeypatch.setattr(C.sys, "platform", "linux")
    monkeypatch.setattr(C, "os", _PosixOs())                           # also when this runs on Windows
    assert C.home() == no_home_env / "xdg" / "meshpool"


# ---------- the projects and samples folders ------------------------------------------------------------------------
def test_the_projects_folder_is_lowercase_unless_an_older_one_is_there(no_home_env, monkeypatch):
    from meshpool_harness.ui import desktop as D
    t = no_home_env
    assert D.default_project() == C.default_projects() == t / "meshpool projects"
    (t / "Meshpool Projects").mkdir()
    _case_insensitive(monkeypatch)
    assert D.default_project() == t / "Meshpool Projects"
    assert sorted(os.listdir(t)) == ["Meshpool Projects"]


def test_the_terminal_setup_offers_the_folder_that_is_used(no_home_env, monkeypatch):
    from meshpool_harness.agent import onboard as OB
    seen, picks = [], []
    monkeypatch.setattr(OB, "_step", lambda *a, **k: None)
    monkeypatch.setattr(OB, "_p", lambda *a, **k: None)
    monkeypatch.setattr(OB, "_choose", lambda st, opts, d: seen.append(opts) or (picks.pop(0) if picks else None))

    class Plain:                                                       # the terminal's colours, as plain text
        def __getattr__(self, name):
            return lambda s="", *a, **k: s
    start = no_home_env / "work"
    start.mkdir()
    assert OB._where_step(Plain(), start) is None                      # nothing chosen
    assert [o[0] for o in seen[0]] == ["This folder", "meshpool projects", "Another folder"]
    picks.append(2)                                                    # the projects folder, then stop
    OB._where_step(Plain(), start)
    names = os.listdir(no_home_env)                                    # the spelling on disk: exists() ignores case on Windows
    assert "meshpool projects" in names and "Meshpool Projects" not in names


def test_samples_go_to_an_older_samples_folder_when_there_is_one(no_home_env, monkeypatch):
    from meshpool_harness.ui import firstrun_api as FR
    monkeypatch.setenv("MESHPOOL_HOME", str(no_home_env / "data"))
    monkeypatch.setattr(FR.C, "APP", C.APP)
    r = FR.samples()
    assert Path(r["folder"]) == no_home_env / "meshpool projects" / "meshpool samples"
    shutil.rmtree(no_home_env / "meshpool projects")
    (no_home_env / "Meshpool Projects" / "Meshpool samples").mkdir(parents=True)
    r = FR.samples()
    assert Path(r["folder"]) == no_home_env / "Meshpool Projects" / "Meshpool samples"


# ---------- the launchers and terminal commands pick the same folder -----------------------------------------------
def _mac_cli_home(home: Path) -> str:
    text = (ROOT / "packaging" / "mac" / "meshpool").read_text()
    block = text[text.index('if [ -z "${MESHPOOL_HOME:-}" ]'):text.index("export MESHPOOL_HOME")]
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home)}
    return subprocess.run(["bash", "-c", block + 'echo "$MESHPOOL_HOME"'], env=env, capture_output=True,
                          text=True, timeout=30).stdout.strip()


@pytest.mark.skipif(os.name == "nt" or not shutil.which("bash"), reason="this is the Mac terminal command, run by a Mac or Linux shell")
def test_the_mac_terminal_command_uses_the_same_data_folder(tmp_path):
    a = tmp_path / "Library" / "Application Support"
    a.mkdir(parents=True)
    assert _mac_cli_home(tmp_path) == str(a / "meshpool")
    (a / "Meshpool").mkdir()
    assert _mac_cli_home(tmp_path) == str(a / "Meshpool")


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="install.sh is for macOS and Linux")
def test_install_sh_finds_the_settings_in_the_same_mac_folder(tmp_path):
    script = (ROOT / "install.sh").read_text().rsplit('main "$@"', 1)[0]
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(tmp_path), "DIR": "unused"}
    run = lambda: subprocess.run(["bash", "-c", "uname() { echo Darwin; }\n" + script + "\nsettings_file"], env=env,
                                 capture_output=True, text=True, timeout=30).stdout.splitlines()[-1]
    a = tmp_path / "Library" / "Application Support"
    assert run() == str(a / "meshpool" / "meshpool.config")
    (a / "Meshpool").mkdir(parents=True)
    assert run() == str(a / "Meshpool" / "meshpool.config")


def test_the_windows_command_and_launcher_use_the_same_rule():
    cmd = (ROOT / "packaging" / "win" / "meshpool.cmd").read_bytes()
    assert b"\r\n" in cmd                                          # cmd.exe needs CRLF line ends
    text = cmd.decode()
    assert 'set "MESHPOOL_HOME=%APPDATA%\\meshpool"' in text
    assert 'findstr /x /c:"Meshpool"' in text and 'set "MESHPOOL_HOME=%APPDATA%\\Meshpool"' in text
    go = (ROOT / "packaging" / "win" / "launcher" / "main.go").read_text()
    assert 'datafolder.KeptOrNew(appdata, "meshpool", "Meshpool")' in go and 'filepath.Join(appdata, "Meshpool")' not in go


@pytest.mark.skipif(not shutil.which("go"), reason="needs Go")
def test_the_windows_launcher_folder_rule_in_go(tmp_path):
    env = dict(os.environ, GOFLAGS="-mod=mod", GOPROXY="off", GOCACHE=str(tmp_path / "gocache"), CGO_ENABLED="0")
    r = subprocess.run(["go", "test", "./datafolder/"], cwd=ROOT / "packaging" / "win" / "launcher", env=env,
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr


# ---------- Windows installer ----------------------------------------------------------------------------------------
def test_the_windows_installer_uses_lowercase_names_for_new_installs_only():
    nsi = (ROOT / "packaging" / "nsis" / "installer.nsi").read_text(encoding="utf-8")
    assert 'InstallDir "$LOCALAPPDATA\\Programs\\meshpool"' in nsi
    assert 'InstallDirRegKey HKCU "Software\\Meshpool" "InstallDir"' in nsi     # an existing install keeps its folder
    main = nsi[nsi.index('Section "meshpool"'):nsi.index('Section "Uninstall"')]
    # the old shortcut is deleted before the new one is made, or Windows keeps the old spelling
    assert main.index('Delete "$SMPROGRAMS\\meshpool.lnk"') < main.index('CreateShortcut "$SMPROGRAMS\\meshpool.lnk"')
    silent = main[main.index("${If} ${Silent}"):main.index("${Else}", main.index("${If} ${Silent}"))]
    assert '${If} ${FileExists} "$DESKTOP\\meshpool.lnk"' in silent    # an update never brings back a deleted one
    for text in (nsi, (ROOT / "packaging" / "nsis" / "uninstaller.nsi").read_text(encoding="utf-8")):
        un = text[text.index('Section "Uninstall"'):]
        assert 'Delete "$SMPROGRAMS\\meshpool.lnk"' in un and 'Delete "$DESKTOP\\meshpool.lnk"' in un
    # what older versions' updaters and installers look for keeps its name
    assert '"$INSTDIR\\Meshpool.exe"' in nsi and "taskkill /F /IM Meshpool.exe" in nsi


@pytest.mark.skipif(not shutil.which("makensis"), reason="needs makensis")
def test_the_windows_installer_compiles(tmp_path):
    for n in ("installer.nsi", "uninstaller.nsi", "winsetup.nsh", "winsetup.ps1"):
        text = (ROOT / "packaging" / "nsis" / n).read_text(encoding="utf-8")
        text = text.replace("@VERSION_NUM@", "0.0.0").replace("@VERSION@", "0.0.0").replace("@BETA@", " test")
        (tmp_path / n).write_text(text, encoding="utf-8")
    (tmp_path / "Meshpool" / "app").mkdir(parents=True)
    shutil.copy2(ROOT / "packaging" / "icons" / "Meshpool.ico", tmp_path / "Meshpool" / "Meshpool.ico")
    (tmp_path / "Meshpool" / "Meshpool.exe").write_text("x")
    (tmp_path / "Meshpool" / "app" / "a.txt").write_text("x")
    for args in (["installer.nsi"], ["-DMP_UNINSTALLER_OUT=u.exe", "uninstaller.nsi"]):
        r = subprocess.run(["makensis", "-V2", *args], cwd=tmp_path, capture_output=True, text=True, timeout=300)
        assert r.returncode == 0, r.stdout + r.stderr


# ---------- macOS: meshpool.app in the disk image, and the updater across the rename --------------------------------
def test_the_disk_image_holds_meshpool_app_and_the_release_files_keep_their_names():
    repack = (ROOT / "packaging" / "mac" / "repack.sh").read_text()
    assert 'ditto "$APP" "$ST/meshpool.app"' in repack and "-volname meshpool " in repack
    assert "f=Meshpool.dmg; [ \"$a\" = x64 ] && f=Meshpool-Intel.dmg" in repack       # what installed copies download
    sign = (ROOT / "packaging" / "mac" / "sign.sh").read_text()
    assert '"$MNT/meshpool.app"' in sign and '"$MNT/Meshpool.app"' not in sign
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text()
    assert 'ditto "$MNT/meshpool.app" "$T/Meshpool.app"' in (ROOT / "packaging" / "mac" / "smoke_dmg.sh").read_text()
    for asset in ("Meshpool.dmg", "Meshpool-Intel.dmg", "Meshpool-Setup.exe", "Meshpool-Linux-x64.tar.gz",
                  "Meshpool-src.tar.gz"):
        assert asset in wf, asset
    from meshpool_harness import updater as U
    assert U.SRC_ASSET == "Meshpool-src.tar.gz"
    inst = (ROOT / "install.sh").read_text()
    assert "grep -ix 'meshpool.app'" in inst and 'APP="${APP:-meshpool.app}"' in inst


def _bundle(root: Path, version: str) -> Path:
    (root / "Contents" / "MacOS").mkdir(parents=True)
    (root / "Contents" / "MacOS" / "Meshpool").write_text(version)
    (root / "Contents" / "Info.plist").write_bytes(plistlib.dumps(
        {"CFBundleIdentifier": "ai.meshpool.desktop", "CFBundleShortVersionString": version,
         "CFBundleExecutable": "Meshpool"}))
    return root


@pytest.mark.parametrize("installed", ["Meshpool.app", "meshpool.app"])
def test_the_updater_takes_meshpool_app_from_the_image_and_keeps_the_installed_name(tmp_path, monkeypatch, installed):
    """An installed Meshpool.app (every copy before this release) or meshpool.app updates from an image that holds
    meshpool.app: the updater takes any .app from the image, checks it, and the helper moves it to where the installed
    copy is, under the installed copy's name. The data folder and the release file names do not change."""
    from meshpool_harness import autoupdate as AU
    from meshpool_harness import updater as U
    apps = tmp_path / "Applications"
    cur = _bundle(apps / installed, "0.0.22")
    monkeypatch.setattr(U, "APP", cur / "Contents" / "Resources" / "app")
    with monkeypatch.context() as mac:
        mac.setattr(sys, "platform", "darwin")
        assert AU.mac_bundle() == cur
    image = tmp_path / "image"

    def run(cmd, timeout=900):
        if cmd[0] == "hdiutil" and cmd[1] == "attach":
            mnt = Path(cmd[cmd.index("-mountpoint") + 1])
            shutil.copytree(_bundle(image / "meshpool.app", "0.0.23"), mnt / "meshpool.app")
        elif cmd[0] == "/usr/bin/ditto":
            shutil.copytree(cmd[1], cmd[2])
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(AU, "_run", run)
    checked = []
    monkeypatch.setattr(AU, "verify_staged_mac", lambda staged, current, v: checked.append((staged, current)))
    started = []
    monkeypatch.setattr(AU, "_check_mac_stage", started.append)       # this image holds no program to start
    out = AU.stage_mac(tmp_path / "meshpool.dmg", {"tag": "v0.0.23"}, cur, tmp_path / "work")
    staged = Path(out["staged"])
    assert staged.name == "meshpool.app" and staged.parent == apps / ".Meshpool-update-0.0.23"
    assert Path(out["bundle"]) == cur and checked == [(staged, cur)] and started == [staged]
    text = AU.mac_helper_script(999999, str(cur), str(staged), out["stage_root"], str(cur) + ".previous",
                                str(tmp_path / "log"), str(tmp_path / "result.json"), False)
    assert f"OLD={cur}" in text or f"OLD='{cur}'" in text
    assert "mv $Q_NEW $Q_OLD" in text                                   # the new app takes the installed path
    if not shutil.which("bash") or sys.platform == "win32":
        return
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for n, body in (("open", 'echo "$1" >> "$OPENED"'), ("pgrep", "exit 0"), ("true_cs", "exit 0")):
        (stubs / n).write_text(f"#!/bin/bash\n{body}\n")
        (stubs / n).chmod(0o755)
    text = text.replace("/usr/bin/codesign", str(stubs / "true_cs")).replace("/usr/bin/xattr", str(stubs / "true_cs"))
    (tmp_path / "apply.sh").write_text(text)
    subprocess.run(["/bin/bash", str(tmp_path / "apply.sh")], timeout=60, check=False,
                   env=dict(os.environ, PATH=f"{stubs}:{os.environ['PATH']}", OPENED=str(tmp_path / "opened")))
    assert sorted(p.name for p in apps.iterdir()) == [installed]       # same name, stage and backup gone
    assert (cur / "Contents" / "MacOS" / "Meshpool").read_text() == "0.0.23"
    assert (tmp_path / "opened").read_text().strip() == str(cur)
    assert re.search(r'"ok": true', (tmp_path / "result.json").read_text())
