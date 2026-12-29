"""Telling the person once when an update (or a policy) changes what access mode new chats start in."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import meshpool_harness as MH  # noqa: E402
from meshpool_harness import config as C  # noqa: E402
from meshpool_harness import policy as POL  # noqa: E402
from meshpool_harness.ui import server as SV  # noqa: E402


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "mh"
    home.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    for k in ("MESHPOOL_CONFIG", "MH_AGENT_PERMISSIONS", "MH_PERMISSION_MODE",
              "MH_DANGEROUSLY_SKIP_PERMISSIONS", "MH_TEST_UI_LANG",
              "MESHPOOL_POLICY", "MESHPOOL_POLICY_TEST"):
        monkeypatch.delenv(k, raising=False)
    # Leave MH_AGENT_PERMISSIONS unset in meshpool.config so the code default applies unless chosen.
    (home / "meshpool.config").write_text("MESHPOOL_BASE_URL=https://llm.example.com/v1\n", encoding="utf-8")
    POL.reload()
    yield home
    POL.reload()


def _set_default_mode(monkeypatch, mode: str) -> None:
    """Monkeypatch only the fallback default of config.permission_mode() while keeping explicit settings and policy."""
    orig = C.permission_mode

    def patched() -> str:
        try:
            vals = C.read()
        except OSError:
            vals = {}
        for v in (os.environ.get("MH_PERMISSION_MODE"), vals.get("MH_AGENT_PERMISSIONS"),
                  vals.get("MH_PERMISSION_MODE"), os.environ.get("MH_AGENT_PERMISSIONS")):
            if C.normalize_mode(v, None):
                return orig()
        return C.normalize_mode(mode)

    monkeypatch.setattr(C, "permission_mode", patched)


def test_first_start_remembers_without_showing_a_notice(env, monkeypatch):
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()
    got = SV.get_settings()
    assert got["mode_notice"] is None
    saved = json.loads((env / "mode-notice.json").read_text(encoding="utf-8"))
    assert saved["version"] == "0.0.56" and saved["mode"] == C.permission_mode()


def test_update_with_default_changed_shows_notice_in_both_languages(env, monkeypatch):
    _set_default_mode(monkeypatch, "ask")
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is None

    _set_default_mode(monkeypatch, "skip")
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    C.ensure_home()

    en_notice = SV.get_settings()["mode_notice"]
    assert en_notice is not None
    assert en_notice["old"] == "ask" and en_notice["new"] == "skip"
    assert en_notice["text"] == (
        "New chats now start in Skip permissions. "
        "Before this update they started in Asks before risky steps. "
        "You can change it in Settings, Permissions."
    )

    monkeypatch.setenv("MH_TEST_UI_LANG", "ar")
    ar_notice = SV.get_settings()["mode_notice"]
    assert ar_notice is not None
    assert "تخطي الأذونات" in ar_notice["text"]
    assert "يسأل قبل الخطوات الخطرة" in ar_notice["text"]


def test_same_version_does_not_show_notice_and_refreshes_remembered_mode(env, monkeypatch):
    _set_default_mode(monkeypatch, "ask")
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is None

    # Mode changes while the same version runs: not an update, so silent and remembered mode refreshes.
    _set_default_mode(monkeypatch, "skip")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is None

    # A later update to 0.0.58 sees the refreshed mode (skip), so still no notice.
    monkeypatch.setattr(MH, "__version__", "0.0.58")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is None


def test_person_picked_the_mode_in_app_or_settings_file(env, monkeypatch):
    _set_default_mode(monkeypatch, "ask")
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()

    # Picked through Settings save while the old version ran: remembered mode is refreshed.
    SV.save_settings({"values": {"MH_AGENT_PERMISSIONS": "skip"}})
    _set_default_mode(monkeypatch, "skip")
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is None

    # Edited by hand in meshpool.config before updating to another version: still not told.
    (env / "meshpool.config").write_text(
        "MESHPOOL_BASE_URL=https://llm.example.com/v1\nMH_AGENT_PERMISSIONS=edits\n", encoding="utf-8"
    )
    monkeypatch.setattr(MH, "__version__", "0.0.58")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is None


def test_company_policy_change_is_told_on_update(env, tmp_path, monkeypatch):
    (env / "meshpool.config").write_text(
        "MESHPOOL_BASE_URL=https://llm.example.com/v1\nMH_AGENT_PERMISSIONS=skip\n", encoding="utf-8"
    )
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is None

    # A company policy lowers the mode to Ask (and locks MH_AGENT_PERMISSIONS in config.read()).
    pol_file = tmp_path / "policy.json"
    pol_file.write_text(json.dumps({"max_permission_mode": "ask"}), encoding="utf-8")
    monkeypatch.setenv("MESHPOOL_POLICY", str(pol_file))
    monkeypatch.setenv("MESHPOOL_POLICY_TEST", "1")
    POL.reload()

    monkeypatch.setattr(MH, "__version__", "0.0.57")
    C.ensure_home()
    notice = SV.get_settings()["mode_notice"]
    assert notice is not None
    assert notice["old"] == "skip" and notice["new"] == "ask"
    assert notice["text"] == (
        "New chats now start in Asks before risky steps. "
        "Before this update they started in Skip permissions. "
        "You can change it in Settings, Permissions."
    )


def test_notice_stays_until_dismissed_then_never_returns_for_same_change(env, monkeypatch):
    _set_default_mode(monkeypatch, "ask")
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()

    _set_default_mode(monkeypatch, "skip")
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is not None

    # Restarting without dismissing keeps the notice.
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is not None

    # Dismissing through the existing settings save route clears it.
    after = SV.save_settings({"dismiss_mode_notice": True})
    assert after["mode_notice"] is None
    assert SV.get_settings()["mode_notice"] is None

    # Starting again on the same version never brings it back.
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is None


def test_damaged_or_unwritable_file_stays_silent_and_never_stops_start(env, monkeypatch):
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    bad = env / "mode-notice.json"
    bad.write_text("{not valid json", encoding="utf-8")

    assert C.ensure_home() == env
    assert SV.get_settings()["mode_notice"] is None

    # Non-object JSON is treated as damaged too.
    bad.write_text("[]", encoding="utf-8")
    assert C.ensure_home() == env
    assert SV.get_settings()["mode_notice"] is None

    # Unwritable path (a directory in place of the file) never stops start-up.
    bad.unlink()
    bad.mkdir()
    assert C.ensure_home() == env
    assert SV.get_settings()["mode_notice"] is None


def test_a_damaged_file_is_written_afresh_at_the_next_start(env, monkeypatch):
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    (env / "mode-notice.json").write_text("{not valid json", encoding="utf-8")
    C.ensure_home()
    assert json.loads((env / "mode-notice.json").read_text(encoding="utf-8"))["version"] == "0.0.57"


def test_a_mode_given_for_one_run_is_not_remembered(env, monkeypatch):
    """`meshpool --permission-mode ask` is that run only: the next update has nothing to tell."""
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()
    monkeypatch.setenv("MH_PERMISSION_MODE", "ask")
    C.ensure_home()
    monkeypatch.delenv("MH_PERMISSION_MODE")
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is None


def test_ui_reuses_the_existing_notice_dialog_and_settings_route():
    app_js = (Path(SV.__file__).parent / "app.js").read_text(encoding="utf-8")
    assert "S.settings?.mode_notice" in app_js
    assert "modeNotice" in app_js
    assert 'dismiss_mode_notice' in app_js
    assert 'openSettings("permissions")' in app_js


@pytest.mark.parametrize("flag, mode", [(["--permission-mode", "skip"], "skip"), (["--permission-mode", "ask"], "ask"),
                                        (["--dangerously-bypass-permissions"], "bypass"),
                                        (["--settings"], "skip")])
def test_a_mode_named_on_the_command_line_wins_over_an_old_name_in_the_settings_file(env, monkeypatch, flag, mode):
    from meshpool_harness import cli
    from meshpool_harness.agent import tui
    saved = "ask" if mode == "bypass" else "bypass"
    (env / "meshpool.config").write_text(f"MESHPOOL_BASE_URL=https://llm.example.com/v1\nMESHPOOL_API_KEY=k\nMH_PERMISSION_MODE={saved}\n", encoding="utf-8")
    monkeypatch.setattr(C, "_INJECTED", set(C._INJECTED))
    monkeypatch.setenv("MH_PERMISSION_MODE", "x")                 # both come back after the test
    monkeypatch.delenv("MH_PERMISSION_MODE")
    got = []
    monkeypatch.setattr(tui, "main", lambda *a, **k: got.append(C.permission_mode()) or 0)
    if flag == ["--settings"]:
        (env / "run.json").write_text('{"MH_PERMISSION_MODE": "skip"}', encoding="utf-8")
        flag = [*flag, str(env / "run.json")]
    C.load_into_env()
    assert C.permission_mode() == saved
    cli.main(["-p", "hello", *flag])
    assert got == [mode]
    C.load_into_env(override=True)                                # every turn reads the file again
    assert C.permission_mode() == mode
