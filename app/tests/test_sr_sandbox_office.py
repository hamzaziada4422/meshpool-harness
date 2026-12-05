"""SR-01: LibreOffice run by the agent's shell inside the sandbox crashed on its first start.

The sandbox keeps ~/.config read-only, and LibreOffice writes its user profile there at every start, so
`soffice --headless --convert-to pdf deck.pptx` died with a DeploymentException ("LibreOffice crashed")."""
import os
import shutil
import sys
from pathlib import Path

import pytest

from meshpool_harness.core import sandbox as SB


def test_linux_wrap_gives_office_a_writable_profile(monkeypatch, tmp_path):
    monkeypatch.setenv("MH_SANDBOX", "1")
    monkeypatch.delenv("UserInstallation", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))                   # Path.home() reads this one on Windows
    out = SB.wrap(["bash", "-c", "ls"], tmp_path / "proj", platform="linux", which=lambda n: "/usr/bin/" + n)
    assert "--setenv" in out
    i = out.index("--setenv")
    assert out[i + 1] == "UserInstallation"
    from urllib.parse import unquote, urlparse
    from urllib.request import url2pathname
    prof = Path(url2pathname(unquote(urlparse(out[i + 2]).path)))   # file:///C:/x on Windows, file:///x elsewhere
    assert str(prof).startswith(str(home / ".cache"))
    binds = [out[j + 1] for j, x in enumerate(out) if x == "--bind"]
    assert str(prof.parent) in binds and prof.parent.is_dir()      # the command's own profile, in a writable folder
    assert out[-3:] == ["bash", "-c", "ls"]
    again = SB.wrap(["bash", "-c", "ls"], tmp_path / "proj", platform="linux", which=lambda n: "/usr/bin/" + n)
    assert again[again.index("--setenv") + 2] != out[i + 2]           # never shared by two commands


def test_old_command_profiles_are_removed(monkeypatch, tmp_path):
    import time
    parent = tmp_path / "profiles"
    old, new = parent / "cmd-1-old", parent / "cmd-2-new"
    old.mkdir(parents=True)
    new.mkdir()
    os.utime(old, (time.time() - 3 * 3600,) * 2)
    monkeypatch.setattr(SB, "_PROFILE_SWEPT", [0.0])
    SB._command_profile(str(parent))
    assert not old.exists() and new.exists()


def test_user_setting_wins(monkeypatch, tmp_path):
    monkeypatch.setenv("MH_SANDBOX", "1")
    monkeypatch.setenv("UserInstallation", "file:///somewhere/else")
    out = SB.wrap(["bash", "-c", "ls"], tmp_path, platform="linux", which=lambda n: "/usr/bin/" + n)
    assert "--setenv" not in out


def test_mac_wrap_sets_the_profile_too(monkeypatch, tmp_path):
    monkeypatch.setenv("MH_SANDBOX", "1")
    monkeypatch.delenv("UserInstallation", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    out = SB.wrap(["bash", "-c", "ls"], tmp_path, platform="darwin", which=lambda n: "/usr/bin/" + n)
    assert out[:2] == ["sandbox-exec", "-p"] and out[3] == "/usr/bin/env" and out[4].startswith("UserInstallation=")
    assert "sandbox-office-profile" in out[2] and out[-3:] == ["bash", "-c", "ls"]


def _deck(path: Path) -> None:
    from pptx import Presentation
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text = "Q3 Quarterly Review"
    s.placeholders[1].text = "Revenue up 12 percent"
    p.save(str(path))


def test_sandboxed_soffice_converts_a_deck_on_the_first_try(monkeypatch, tmp_path):
    """Through the same path the agent's shell uses (Workspace.exec_command), with the user's real HOME."""
    soffice = shutil.which("soffice")
    if not sys.platform.startswith("linux") or not shutil.which("bwrap") or not soffice:
        pytest.skip("needs bubblewrap and LibreOffice")
    if os.environ.get("MH_ALLOW_SYSTEM_SOFFICE") != "1":
        pytest.skip("system LibreOffice not allowed (MH_ALLOW_SYSTEM_SOFFICE=1)")
    from meshpool_harness.core import tools as T
    monkeypatch.setenv("MH_SANDBOX", "1")
    monkeypatch.delenv("UserInstallation", raising=False)
    home = Path.home()
    if str(home.resolve()).startswith("/tmp"):
        pytest.skip("HOME is under /tmp, which the sandbox keeps writable")
    proj = tmp_path / "proj"
    proj.mkdir()
    _deck(proj / "deck.pptx")
    ws = T.Workspace(str(proj), str(tmp_path / "out"))
    out = ws.exec_command("soffice --headless --convert-to pdf --outdir . deck.pptx 2>&1; echo rc=$?",
                          yield_time_ms=120000)
    assert "DeploymentException" not in out and "Application Error" not in out, out
    assert (proj / "deck.pdf").is_file() and (proj / "deck.pdf").stat().st_size > 1000, out


def test_two_sandboxed_conversions_at_once_both_finish(monkeypatch, tmp_path):
    """Two chats (or sub-agents in parallel) converting at the same moment: with one shared profile the second soffice
    found the first one's lock, could not reach that LibreOffice in the other sandbox, and exited with code 1."""
    import threading
    soffice = shutil.which("soffice")
    if not sys.platform.startswith("linux") or not shutil.which("bwrap") or not soffice:
        pytest.skip("needs bubblewrap and LibreOffice")
    if os.environ.get("MH_ALLOW_SYSTEM_SOFFICE") != "1":
        pytest.skip("system LibreOffice not allowed (MH_ALLOW_SYSTEM_SOFFICE=1)")
    from meshpool_harness.core import tools as T
    monkeypatch.setenv("MH_SANDBOX", "1")
    monkeypatch.delenv("UserInstallation", raising=False)
    if str(Path.home().resolve()).startswith("/tmp"):
        pytest.skip("HOME is under /tmp, which the sandbox keeps writable")
    outs, projs = {}, []
    for n in range(3):
        p = tmp_path / f"proj{n}"
        p.mkdir()
        _deck(p / "deck.pptx")
        projs.append(p)

    def convert(n):
        ws = T.Workspace(str(projs[n]), str(tmp_path / f"out{n}"))
        outs[n] = ws.exec_command("soffice --headless --convert-to pdf --outdir . deck.pptx 2>&1; echo rc=$?",
                                  yield_time_ms=120000)
    ts = [threading.Thread(target=convert, args=(n,)) for n in range(3)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(180)
    for n, p in enumerate(projs):
        assert (p / "deck.pdf").is_file() and (p / "deck.pdf").stat().st_size > 1000, outs.get(n)
