"""The release gate (Phase 6): nothing is published unless the real build was installed and smoke tested on macOS Apple
silicon, macOS Intel, Windows 11, Windows 10 and Ubuntu: a chat against the stand-in model, an office file, the
terminal command and a clean quit. The workflow cannot run here, so this reads it."""
import os
import subprocess
from pathlib import Path

import pytest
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


@pytest.mark.skipif(os.name == "nt", reason="the publish job runs on Linux")
@pytest.mark.parametrize("bad, code", [(0, 0), (2, 0), (3, 1)])
def test_an_installer_that_did_not_arrive_whole_is_never_published(tmp_path, bad, code):
    """GitHub's download step once ended halfway through an installer and called it a success (23 Dec 2026). The
    checksums users' apps trust are made from the files that arrive, so nothing there would have noticed."""
    steps = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8"))["jobs"]["publish"]["steps"]
    names = [s.get("name") for s in steps]
    get = names.index("Get the builds, whole")
    assert get < names.index("Check the builds") and not any("download-artifact" in s.get("uses", "") for s in steps)
    (tmp_path / "gh").write_text('#!/bin/sh\necho "$@" >> calls\nmkdir -p built/windows; echo part > "built/windows/$(wc -l < calls | tr -d " ")"\n'
                                 f'[ "$(wc -l < calls)" -gt {bad} ]\n')
    (tmp_path / "sleep").write_text("#!/bin/sh\n")
    for f in ("gh", "sleep"):
        (tmp_path / f).chmod(0o755)
    r = subprocess.run(["bash", "-e", "-c", steps[get]["run"]], cwd=tmp_path, capture_output=True, text=True,
                       env={"PATH": f"{tmp_path}:{os.environ['PATH']}", "GITHUB_RUN_ID": "7", "GITHUB_REPOSITORY": "o/r"})
    assert r.returncode == code, r.stdout + r.stderr
    assert (tmp_path / "calls").read_text().splitlines()[0] == "run download 7 --repo o/r --dir built"
    assert ("nothing is published" in r.stdout) == bool(code)
    if not code:
        assert [p.name for p in (tmp_path / "built/windows").iterdir()] == [str(bad + 1)]     # no leftovers of a bad try
