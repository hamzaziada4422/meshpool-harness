"""The new version is checked while the current app is still running."""
import plistlib
import shlex
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from meshpool_harness import autoupdate as AU
from meshpool_harness import fsio
from meshpool_harness import updater as U


@pytest.fixture
def mac_bundle(monkeypatch, tmp_path):
    old = tmp_path / "Applications" / "Meshpool.app"
    old.mkdir(parents=True)
    (old / "version").write_text("old", encoding="utf-8")
    image = tmp_path / "image" / "Meshpool.app"
    exe = image / "Contents" / "MacOS" / "Meshpool"
    exe.parent.mkdir(parents=True)
    drop = "" if sys.version_info >= (3, 11) else "shift\n"                  # -P, which the app's own Python knows
    exe.write_text(f"#!/bin/sh\n{drop}exec {shlex.quote(sys.executable)} \"$@\"\n", encoding="utf-8")
    exe.chmod(0o755)
    (image / "Contents" / "Info.plist").write_bytes(plistlib.dumps({"CFBundleExecutable": exe.name}))
    pkg = image / "Contents" / "Resources" / "app" / "meshpool_harness"
    (pkg / "ui").mkdir(parents=True)
    for rel in ("__init__.py", "ui/server.py", "ui/desktop.py"):
        (pkg / rel).touch()
    verified = []

    def run(cmd, timeout=900):
        if cmd[:2] == ["hdiutil", "attach"]:
            shutil.copytree(image, Path(cmd[-2]) / image.name)
        if cmd[0] == "/usr/bin/ditto":
            shutil.copytree(cmd[1], cmd[2])
        return subprocess.CompletedProcess(cmd, 0)

    def verify(staged, current, release):
        assert current == old
        assert staged != old and staged.is_dir()
        verified.append(staged)

    monkeypatch.setattr(AU, "_run", run)
    monkeypatch.setattr(AU, "verify_staged_mac", verify)
    return old, pkg, verified


@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX launcher")
def test_mac_rejects_broken_bundle_before_the_swap(mac_bundle, tmp_path):
    old, pkg, verified = mac_bundle
    (pkg / "cli.py").write_text("def main(args):\n    return 1 if args == ['app'] else 0\n", encoding="utf-8")

    with pytest.raises(AU.UpdateError, match="could not start"):
        AU.stage_mac(tmp_path / "image.dmg", {"tag": "v0.2.0"}, old, tmp_path / "work")

    assert len(verified) == 1 and not verified[0].parent.exists()
    assert (old / "version").read_text(encoding="utf-8") == "old"
    assert not old.with_suffix(".app.previous").exists()


def test_mac_skips_start_check_if_temp_folder_cannot_be_created(monkeypatch, mac_bundle, tmp_path, capsys):
    old, _, verified = mac_bundle

    def no_temp_folder(*a, **kw):
        raise OSError("temporary folder is unavailable")

    monkeypatch.setattr(AU.tempfile, "TemporaryDirectory", no_temp_folder)
    staged = AU.stage_mac(tmp_path / "image.dmg", {"tag": "v0.2.0"}, old, tmp_path / "work")

    assert verified == [Path(staged["staged"])]
    assert verified[0].is_dir()
    assert "skipped start-up check" in capsys.readouterr().err


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_mac_first_start_cleans_backup_during_quit_helper(monkeypatch, mac_bundle, tmp_path):
    old, pkg, _ = mac_bundle
    calls = tmp_path / "checks"
    data = tmp_path / "data"
    monkeypatch.setenv("MESHPOOL_HOME", str(data))
    AU.udir().mkdir(parents=True)
    (pkg / "cli.py").write_text(
        "from pathlib import Path\n"
        "def main(args):\n"
        "    if args == ['app']:\n"
        f"        with Path({str(calls)!r}).open('a') as f:\n"
        "            f.write('checked\\n')\n"
        "    return 0\n", encoding="utf-8",
    )
    st = AU.stage_mac(tmp_path / "image.dmg", {"tag": "v0.2.0"}, old, tmp_path / "work")
    backup = old.with_suffix(".app.previous")
    result = tmp_path / "result.json"
    script = AU.mac_helper_script(
        999999, str(old), st["staged"], st["stage_root"], str(backup), str(tmp_path / "apply.log"), str(result),
        needs_admin=False, started=str(AU.started_path()), reopen=False,
    )
    # Simulate the first Finder launch just after the swap, while the helper is still running.
    xattr = tmp_path / "xattr"
    code = ("from pathlib import Path; import sys; from meshpool_harness import autoupdate as AU; "
            "AU.mac_bundle = lambda: Path(sys.argv[1]); AU.mark_started()")
    xattr.write_text(
        f"#!/bin/sh\n{shlex.quote(sys.executable)} -c {shlex.quote(code)} {shlex.quote(str(old))}\nexit 1\n",
        encoding="utf-8",
    )
    xattr.chmod(0o755)
    script = script.replace("/usr/bin/codesign", "true").replace("/usr/bin/xattr", shlex.quote(str(xattr)))
    subprocess.run(["bash", "-c", script], cwd=Path(__file__).resolve().parents[1], check=True, timeout=10)

    assert (data / "updates" / "started.json").is_file()
    assert not backup.exists()
    assert fsio.read_json(result)["ok"] is True
    assert calls.read_text(encoding="utf-8") == "checked\n" * 2          # after the download, and in its place


@pytest.fixture
def windows_release(monkeypatch, tmp_path):
    app = tmp_path / "installed" / "app"
    install_pkg = app / "meshpool_harness"
    install_pkg.mkdir(parents=True)
    init = install_pkg / "__init__.py"
    init.write_text('__version__ = "0.1.0"\n', encoding="utf-8")
    launchers = app.parent / "bin"
    launchers.mkdir()
    (launchers / "meshpool.cmd").touch()
    release = tmp_path / "release"
    pkg = release / "app" / "meshpool_harness"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text('__version__ = "0.2.0"\n', encoding="utf-8")
    archive = tmp_path / "source.tar"
    with tarfile.open(archive, "w") as tf:
        tf.add(release, arcname=release.name)
    v = {"kind": "win-app", "tag": "v0.2.0", "latest": "0.2.0", "assets": [
        {"name": U.SRC_ASSET, "url": "https://example.com/source"},
    ]}
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "data"))
    monkeypatch.delenv("MESHPOOL_NO_UPDATE", raising=False)
    monkeypatch.setattr(AU, "_ST", {"state": "idle"})
    monkeypatch.setattr(AU, "_CFG", {})
    monkeypatch.setattr(AU, "read_manifest", lambda *a: {"runtime_changed": False})
    monkeypatch.setattr(U, "APP", app)
    monkeypatch.setattr(U, "SRC", "")
    monkeypatch.setattr(U.MH, "__version__", "0.1.0")
    monkeypatch.setattr(U, "_sums", lambda v: {U.SRC_ASSET: U._sha256(archive)})
    monkeypatch.setattr(U, "_download", lambda url, dst: Path(shutil.copyfile(archive, dst)))
    return v, init


def test_windows_quit_only_swaps_code_already_checked(monkeypatch, windows_release):
    release, init = windows_release
    checks = []

    def check(stage, packages):
        assert not (stage / ".complete").exists()
        assert '0.1.0' in init.read_text(encoding="utf-8")
        checks.append(stage)
        return True

    monkeypatch.setattr(U, "_check_stage", check)
    AU.pipeline(release)
    assert AU.status()["state"] == "ready"
    assert len(checks) == 1
    assert fsio.read_json(checks[0] / ".complete")["checked"] is True

    AU.on_quit()
    assert '0.2.0' in init.read_text(encoding="utf-8")
    assert len(checks) == 1


def test_windows_apply_refuses_a_stage_prepared_without_a_check(monkeypatch, windows_release):
    release, init = windows_release
    staged = U.prepare(release, auto=True)
    assert staged["ok"], staged
    marker = Path(staged["stage"]) / ".complete"
    data = fsio.read_json(marker)
    del data["checked"]
    fsio.atomic_write_json(marker, data)
    monkeypatch.setattr(U, "_check_stage", lambda *a: pytest.fail("apply should not run the start check"))

    result = U.apply_staged(staged)

    assert not result["ok"]
    assert "not completely prepared" in result["error"]
    assert '0.1.0' in init.read_text(encoding="utf-8")
