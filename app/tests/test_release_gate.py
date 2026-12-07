"""The release gate (Phase 6): nothing is published unless the real build was installed and smoke tested on macOS Apple
silicon, macOS Intel, Windows 11, Windows 10 and Ubuntu: a chat against the stand-in model, an office file, the
terminal command and a clean quit. The workflow cannot run here, so this reads it."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github" / "workflows" / "release.yml"


def _wf():
    return yaml.safe_load(WF.read_text(encoding="utf-8"))


def _publish_run():
    return next(st["run"] for st in _wf()["jobs"]["publish"]["steps"] if st.get("name") == "Check the builds")


def test_publish_needs_every_platform():
    pub = _wf()["jobs"]["publish"]
    assert set(pub["needs"]) >= {"mac", "windows", "windows10-gate", "linux", "mac-arm64-smoke"}
    for job in ("windows", "windows10-gate", "linux", "mac"):
        assert f"needs.{job}.result == 'success'" in pub["if"]
    run = _publish_run()
    for f in ("Meshpool-Setup.exe", "Meshpool-Intel.dmg", "Meshpool-Linux-x64.tar.gz"):
        assert f'[ -s built/' in run and f in run
    assert "::warning::No Linux build" not in run                 # a missing Linux build stops the release now
    assert "cp dist/Meshpool-Intel.dmg dist/Meshpool.dmg" not in run   # no Intel app in place of a failed native one


def test_the_two_windows_legs():
    jobs = _wf()["jobs"]
    assert jobs["windows"]["runs-on"] == "windows-2025" and jobs["windows10-gate"]["runs-on"] == "windows-2022"
    assert jobs["windows10-gate"]["needs"] == ["windows"]
    steps = " ".join(st.get("run", "") for st in jobs["windows10-gate"]["steps"])
    assert "bash packaging/win/install_smoke.sh out/Meshpool-Setup.exe" in steps
    script = (ROOT / "packaging" / "win" / "install_smoke.sh").read_text(encoding="utf-8")
    assert 'packaging/smoke.py --app "$D/app" --version "$VER" || exit 1' in script   # a failed check fails the leg
    assert 'packaging/win_cli_smoke.py "$W" || exit 1' in script


def test_smoke_chats_makes_office_files_and_quits_cleanly():
    smoke = (ROOT / "packaging" / "smoke.py").read_text(encoding="utf-8")
    assert '"Word and PDF files"' in smoke and "/send" in smoke
    q = smoke.index('api("/api/quit", {})')
    assert "wait(timeout=30)" in smoke[q:q + 200] and "rc != 0" in smoke[q:q + 600]
