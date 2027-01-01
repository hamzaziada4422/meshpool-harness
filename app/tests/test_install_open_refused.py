"""The Mac installer keeps the previous app when macOS refuses to open the download."""
from __future__ import annotations

import pytest

from tests.test_install_keeps_old_app import _entries, _make_existing_app, _setup_mac_env, _write_tool, needs_sh
from tests.test_install_two_at_once import COPY, SHELLS, _run, _version
from tests.test_install_way_back import _set_dmg_autoupdate


@needs_sh
@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("download_cleanup", [False, True], ids=["older-release", "newer-release"])
def test_open_refusal_puts_back_the_existing_app(tmp_path, shell, download_cleanup):
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    app = _make_existing_app(apps, "Meshpool.app")
    source = "def cleanup_previous():\n    return True\n" if download_cleanup else "def check():\n    return None\n"
    _set_dmg_autoupdate(tmp_path, source)
    _write_tool(tmp_path / "fakebin" / "open", "exit 1\n")

    code, out = _run(env, shell)

    assert code != 0, out
    assert _entries(apps) == ["Meshpool.app"]
    assert _version(app) == "old-version"
    assert "Could not open Meshpool.app" in out and "was put back" in out


@needs_sh
@pytest.mark.parametrize("shell", SHELLS)
def test_open_refusal_on_retry_preserves_the_existing_backup(tmp_path, shell):
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    app = _make_existing_app(apps, "Meshpool.app", "second")
    backup = _make_existing_app(apps, "Meshpool.app.previous", "first")
    _set_dmg_autoupdate(tmp_path, "def check():\n    return None\n")
    _write_tool(tmp_path / "fakebin" / "open", "exit 1\n")

    code, out = _run(env, shell)

    assert code != 0, out
    assert _entries(apps) == ["Meshpool.app", "Meshpool.app.previous"]
    assert _version(app) == "second" and _version(backup) == "first"
    assert "Could not open Meshpool.app" in out and "was put back" in out


@needs_sh
@pytest.mark.parametrize("shell", SHELLS)
def test_open_refusal_on_fresh_install_leaves_the_new_app(tmp_path, shell):
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    _write_tool(tmp_path / "fakebin" / "open", "exit 1\n")

    code, out = _run(env, shell)

    assert code != 0, out
    assert _entries(apps) == ["meshpool.app"]
    assert _version(apps / "meshpool.app") == "new-version"
    assert "Could not open meshpool.app" in out and "Try opening it from Applications" in out


@needs_sh
@pytest.mark.parametrize("shell", SHELLS)
def test_older_release_removes_backup_after_open_succeeds(tmp_path, shell):
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    _make_existing_app(apps, "Meshpool.app")
    _set_dmg_autoupdate(tmp_path, "def check():\n    return None\n")
    _write_tool(tmp_path / "fakebin" / "open", 'if [ -d "$1.previous" ]; then echo "Backup present at open"; fi\n')

    code, out = _run(env, shell)

    assert code == 0, out
    assert "Backup present at open" in out
    assert _entries(apps) == ["Meshpool.app"]
