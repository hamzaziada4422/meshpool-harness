"""The note about a changed access mode: damaged files, a cleared setting, a mode for one run, a failed save."""
from __future__ import annotations

import json
import os
import stat
import sys
from concurrent.futures import ThreadPoolExecutor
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
    monkeypatch.setattr(C, "_INJECTED", set())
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
            if C._mode_word(v):                           # also "plan" or a word the app does not know: never the default
                return orig()
        return C.normalize_mode(mode)

    monkeypatch.setattr(C, "permission_mode", patched)


# ---- Real breaks (expected to fail until product code is fixed) ----


def test_unhashable_mode_in_notice_file_must_not_crash_startup(env, monkeypatch):
    """A damaged mode-notice.json with a JSON list for mode must stay silent and never stop startup."""
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    (env / "mode-notice.json").write_text(
        json.dumps({"version": "0.0.56", "mode": ["ask"]}), encoding="utf-8"
    )
    assert C.ensure_home() == env
    assert SV.get_settings()["mode_notice"] is None


def test_unhashable_notice_field_must_not_crash_startup(env, monkeypatch):
    """A damaged mode-notice.json with a JSON object inside notice.old must stay silent and never stop startup."""
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    (env / "mode-notice.json").write_text(
        json.dumps({"version": "0.0.57", "mode": "ask", "notice": {"old": {}, "new": "skip"}}), encoding="utf-8"
    )
    assert C.ensure_home() == env
    assert SV.get_settings()["mode_notice"] is None


def test_clearing_saved_mode_in_settings_must_not_cause_false_alarm_on_update(env, monkeypatch):
    """Clearing MH_AGENT_PERMISSIONS back to default via Settings must refresh remembered mode, not cause a false alarm."""
    _set_default_mode(monkeypatch, "ask")
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()

    SV.save_settings({"values": {"MH_AGENT_PERMISSIONS": "edits"}})
    SV.save_settings({"values": {"MH_AGENT_PERMISSIONS": ""}})
    assert C.permission_mode() == "ask"

    # Update to another version with the exact same default: nothing changed in the update.
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is None


def test_saving_settings_during_one_off_permission_mode_must_not_remember_one_off_mode(env, monkeypatch):
    """Saving permissions while --permission-mode is active must not record the one-run mode into mode-notice.json."""
    _set_default_mode(monkeypatch, "ask")
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()

    # One-off run with --permission-mode skip; user saves blank MH_AGENT_PERMISSIONS (stay on default ask).
    monkeypatch.setenv("MH_PERMISSION_MODE", "skip")
    SV.save_settings({"values": {"MH_AGENT_PERMISSIONS": ""}})
    monkeypatch.delenv("MH_PERMISSION_MODE")

    # Next normal start on a new version with the default still ask: no mode change happened.
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is None


def test_non_mode_env_value_in_mh_permission_mode_must_not_silence_update_notice(env, monkeypatch):
    """MH_PERMISSION_MODE=plan holds for one run, and that run is in Ask. The next start without it tells what the update
    changed."""
    _set_default_mode(monkeypatch, "ask")
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()

    monkeypatch.setenv("MH_PERMISSION_MODE", "plan")
    _set_default_mode(monkeypatch, "skip")
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    C.ensure_home()
    assert C.permission_mode() == "ask" and SV.get_settings()["mode_notice"] is None
    monkeypatch.delenv("MH_PERMISSION_MODE")
    C.ensure_home()
    assert C.permission_mode() == "skip"
    notice = SV.get_settings()["mode_notice"]
    assert notice is not None
    assert notice["old"] == "ask" and notice["new"] == "skip"


def test_a_waiting_notice_is_not_shown_in_a_run_that_starts_in_another_mode(env, monkeypatch):
    """The update's notice waits. A run told "ask" from the shell does not say that new chats start in Skip permissions."""
    _set_default_mode(monkeypatch, "ask")
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()
    _set_default_mode(monkeypatch, "skip")
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"]["new"] == "skip"

    monkeypatch.setenv("MH_PERMISSION_MODE", "ask")
    C.ensure_home()
    assert C.permission_mode() == "ask" and SV.get_settings()["mode_notice"] is None
    monkeypatch.delenv("MH_PERMISSION_MODE")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"]["new"] == "skip"


def test_mh_permission_mode_loaded_from_config_must_not_silence_policy_update_notice(env, tmp_path, monkeypatch):
    """MH_PERMISSION_MODE injected from meshpool.config by load_into_env() is not a CLI one-off flag."""
    (env / "meshpool.config").write_text(
        "MESHPOOL_BASE_URL=https://llm.example.com/v1\nMH_PERMISSION_MODE=skip\n", encoding="utf-8"
    )
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()
    C.load_into_env()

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


def test_failed_save_settings_with_dismiss_must_not_clear_notice(env, monkeypatch):
    """If save_settings() rejects invalid input with ValueError, it must not have already cleared the mode notice."""
    _set_default_mode(monkeypatch, "ask")
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()

    _set_default_mode(monkeypatch, "skip")
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is not None

    with pytest.raises(ValueError):
        SV.save_settings({"dismiss_mode_notice": True, "values": {"MESHPOOL_BASE_URL": "not-a-valid-url"}})

    assert SV.get_settings()["mode_notice"] is not None


def test_empty_app_version_must_not_trigger_false_update_notice(env, monkeypatch):
    """When the current app version is empty/unknown, startup must not claim an update changed the mode."""
    _set_default_mode(monkeypatch, "ask")
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()

    _set_default_mode(monkeypatch, "skip")
    monkeypatch.setattr(MH, "__version__", "")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is None


def test_utf8_bom_in_notice_file_must_not_drop_pending_notice(env, monkeypatch):
    """A UTF-8 BOM written on Windows must not cause mode-notice.json to be treated as damaged and lose a pending notice."""
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    payload = json.dumps({"version": "0.0.57", "mode": "skip", "notice": {"old": "ask", "new": "skip"}})
    (env / "mode-notice.json").write_bytes(b"\xef\xbb\xbf" + payload.encode("utf-8"))
    assert SV.get_settings()["mode_notice"] is not None


# ---- Passing guards for cases the builder missed (at most 5) ----


def test_guard_policy_clamping_to_edits_tells_the_person_in_both_languages(env, tmp_path, monkeypatch):
    """A policy capping max_permission_mode at accept-edits does not lock MH_AGENT_PERMISSIONS, yet must still tell."""
    (env / "meshpool.config").write_text(
        "MESHPOOL_BASE_URL=https://llm.example.com/v1\nMH_AGENT_PERMISSIONS=skip\n", encoding="utf-8"
    )
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()

    pol_file = tmp_path / "policy.json"
    pol_file.write_text(json.dumps({"max_permission_mode": "accept-edits"}), encoding="utf-8")
    monkeypatch.setenv("MESHPOOL_POLICY", str(pol_file))
    monkeypatch.setenv("MESHPOOL_POLICY_TEST", "1")
    POL.reload()

    monkeypatch.setattr(MH, "__version__", "0.0.57")
    C.ensure_home()
    en = SV.get_settings()["mode_notice"]
    assert en is not None and en["old"] == "skip" and en["new"] == "edits"
    assert "Edits files freely" in en["text"] and "Skip permissions" in en["text"]

    monkeypatch.setenv("MH_TEST_UI_LANG", "ar")
    ar = SV.get_settings()["mode_notice"]
    assert ar is not None
    assert "يعدّل الملفات بحرية" in ar["text"] and "تخطي الأذونات" in ar["text"]


def test_guard_windows_crlf_and_alias_in_config_count_as_person_choice(env, monkeypatch):
    """Windows CRLF line endings and an alias spelling in meshpool.config still count as chosen by the person."""
    _set_default_mode(monkeypatch, "ask")
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()

    (env / "meshpool.config").write_bytes(
        b"MESHPOOL_BASE_URL=https://llm.example.com/v1\r\nMH_AGENT_PERMISSIONS=\"Skip permissions\"\r\n"
    )
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is None


def test_guard_unreadable_file_and_readonly_folder_stay_silent(env, monkeypatch):
    """An unreadable mode-notice.json or read-only home folder never stops startup, settings load, or dismiss."""
    if os.name == "nt" or os.geteuid() == 0:
        pytest.skip("POSIX non-root chmod test")
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    C.ensure_home()
    p = env / "mode-notice.json"
    p.chmod(0)
    try:
        assert C.ensure_home() == env
        assert SV.get_settings()["mode_notice"] is None
        assert SV.save_settings({"dismiss_mode_notice": True})["mode_notice"] is None
    finally:
        p.chmod(stat.S_IRUSR | stat.S_IWUSR)

    env.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        assert C.ensure_home() == env
        assert SV.get_settings()["mode_notice"] is None
    finally:
        env.chmod(stat.S_IRWXU)


def test_guard_dismiss_twice_and_concurrent_starts_stay_consistent(env, monkeypatch):
    """Concurrent starts on an update keep the notice intact, and dismissing twice stays silent and clean."""
    _set_default_mode(monkeypatch, "ask")
    monkeypatch.setattr(MH, "__version__", "0.0.56")
    C.ensure_home()

    _set_default_mode(monkeypatch, "skip")
    monkeypatch.setattr(MH, "__version__", "0.0.57")
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(C.ensure_home) for _ in range(4)]
        for f in futs:
            assert f.result() == env

    assert SV.get_settings()["mode_notice"] is not None
    assert SV.save_settings({"dismiss_mode_notice": True})["mode_notice"] is None
    assert SV.save_settings({"dismiss_mode_notice": True})["mode_notice"] is None
    C.ensure_home()
    assert SV.get_settings()["mode_notice"] is None


def test_guard_very_long_version_and_all_mode_names_in_arabic(env, monkeypatch):
    """A very long version string and Arabic names for auto/bypass/edits render cleanly without error."""
    _set_default_mode(monkeypatch, "auto")
    monkeypatch.setattr(MH, "__version__", "1." + "0" * 1000)
    C.ensure_home()

    _set_default_mode(monkeypatch, "bypass")
    monkeypatch.setattr(MH, "__version__", "2." + "0" * 1000)
    C.ensure_home()

    monkeypatch.setenv("MH_TEST_UI_LANG", "ar")
    notice = SV.get_settings()["mode_notice"]
    assert notice is not None
    assert notice["old"] == "auto" and notice["new"] == "bypass"
    assert "تجاوز الأذونات" in notice["text"] and "يعمل من تلقاء نفسه" in notice["text"]


def test_the_mode_picked_in_settings_wins_over_an_older_line_in_the_file(env):
    """MH_PERMISSION_MODE in meshpool.config is an older way to save the mode: Ask picked in Settings is what holds."""
    (env / "meshpool.config").write_text("MH_PERMISSION_MODE=skip\n", encoding="utf-8")
    C.load_into_env()
    assert C.permission_mode() == "skip"
    C.write({"MH_AGENT_PERMISSIONS": "ask"})
    assert C.permission_mode() == "ask"


@pytest.mark.parametrize("old", ["ask", "edits", "auto", "skip", "bypass"])
@pytest.mark.parametrize("new", ["ask", "edits", "auto", "skip", "bypass"])
def test_with_both_lines_in_the_file_the_stricter_one_counts(env, new, old):
    """A mode saved under the name of today must not loosen an older line somebody wrote by hand."""
    (env / "meshpool.config").write_text(f"MH_AGENT_PERMISSIONS={new}\nMH_PERMISSION_MODE={old}\n", encoding="utf-8")
    C.load_into_env(override=True)
    order = ["ask", "edits", "auto", "skip", "bypass"]
    want = order[min(order.index(new), order.index(old))]
    if {new, old} == {"auto", "skip"}:                    # each asks about something the other does not: the older line holds, as before
        want = old
    assert C.permission_mode() == want
    assert C._person_chose_mode(want)


@pytest.mark.parametrize("new, old, want", [("skip", "plan", "skip"), ("", "plan", "ask"), ("nonsense", "skip", "ask"),
                                            ("skip", "", "skip"), ("", "edits # by hand", "ask")])
def test_words_that_are_not_a_mode_in_one_of_the_two_lines(env, new, old, want):
    (env / "meshpool.config").write_text(f"MH_AGENT_PERMISSIONS={new}\nMH_PERMISSION_MODE={old}\n", encoding="utf-8")
    C.load_into_env(override=True)
    assert C.permission_mode() == want


@pytest.mark.parametrize("limit", ["ask", "accept-edits", "full", "skip-permissions", "bypass-permissions"])
@pytest.mark.parametrize("old", ["ask", "edits", "auto", "skip", "bypass"])
@pytest.mark.parametrize("new", ["ask", "edits", "auto", "skip", "bypass"])
def test_a_companys_limit_counts_before_the_two_lines_are_compared(env, tmp_path, monkeypatch, new, old, limit):
    """Full access saved over an older Bypass line, the limit Skip: the older line is Skip there, and stays it."""
    (tmp_path / "policy.json").write_text(json.dumps({"max_permission_mode": limit}), encoding="utf-8")
    monkeypatch.setenv("MESHPOOL_POLICY", str(tmp_path / "policy.json"))
    monkeypatch.setenv("MESHPOOL_POLICY_TEST", "1")
    POL.reload()
    (env / "meshpool.config").write_text(f"MH_AGENT_PERMISSIONS={new}\nMH_PERMISSION_MODE={old}\n", encoding="utf-8")
    C.load_into_env(override=True)
    order = ["ask", "edits", "auto", "skip", "bypass"]
    top = {"accept-edits": "edits", "full": "auto", "skip-permissions": "skip", "bypass-permissions": "bypass"}.get(limit, "ask")
    a, b = (min(m, top, key=order.index) for m in (new, old))
    got = C.permission_mode()
    assert got == (b if {a, b} == {"auto", "skip"} else min(a, b, key=order.index))
    assert order.index(got) <= order.index(top)
    if (new, old, limit) == ("auto", "bypass", "skip-permissions"):
        assert got == "skip"


@pytest.mark.parametrize("saved, shown, starts", [("skip", "ask", "ask"), ("ask", "skip", "ask"), ("skip", None, "skip"),
                                                  ("auto", "skip", "skip"), ("skip", "auto", "auto"), ("skip", "plan", "skip")])
def test_a_new_chat_starts_in_the_stricter_of_the_saved_and_the_shown_mode(env, saved, shown, starts):
    (env / "meshpool.config").write_text(f"MH_AGENT_PERMISSIONS={saved}\n", encoding="utf-8")
    assert C.new_chat_mode(shown) == starts


@pytest.mark.parametrize("line, want", [("bypass", "bypass"), ("bypass # not for now", "ask"), ("ask # keep asking", "ask"),
                                        ("edits # by hand", "ask"), ("auto # by hand", "ask"), ("skip # by hand", "ask")])
@pytest.mark.parametrize("name", ["MH_AGENT_PERMISSIONS", "MH_PERMISSION_MODE"])
def test_a_line_with_a_comment_starts_in_ask(env, name, line, want):
    """Such a line was not read before and gave Skip. What it means is not guessed at: new chats ask."""
    (env / "meshpool.config").write_text(f"{name}={line}\n", encoding="utf-8")
    C.load_into_env(override=True)
    assert C.permission_mode() == want


@pytest.mark.parametrize("line", ["edits # by hand", "auto # by hand", "skip # by hand", "bypass # by hand"])
@pytest.mark.parametrize("name", ["MH_AGENT_PERMISSIONS", "MH_PERMISSION_MODE"])
def test_an_ask_said_elsewhere_holds_beside_a_line_with_a_comment(env, monkeypatch, name, line):
    """A line with a comment behind the mode means Ask by itself, and nothing said beside it makes it less."""
    (env / "meshpool.config").write_text(f"{name}={line}\n", encoding="utf-8")
    monkeypatch.setenv("MH_AGENT_PERMISSIONS", "ask")
    assert C.permission_mode() == "ask"
    monkeypatch.delenv("MH_AGENT_PERMISSIONS")
    other = {"MH_AGENT_PERMISSIONS": "MH_PERMISSION_MODE", "MH_PERMISSION_MODE": "MH_AGENT_PERMISSIONS"}[name]
    (env / "meshpool.config").write_text(f"{name}={line}\n{other}=ask\n", encoding="utf-8")
    assert C.permission_mode() == "ask"


@pytest.mark.parametrize("old", ["ask # by hand", '"ask', "asks", "skip # by hand"])
@pytest.mark.parametrize("new", ["edits", "auto", "skip", "bypass"])
def test_an_unclear_older_line_means_ask_beside_a_clear_one(env, new, old):
    """Somebody wrote it to say something. It was passed over when the line of today held a mode the app knows."""
    (env / "meshpool.config").write_text(f"MH_AGENT_PERMISSIONS={new}\nMH_PERMISSION_MODE={old}\n", encoding="utf-8")
    C.load_into_env()
    assert C.permission_mode() == "ask"


@pytest.mark.parametrize("old", ["", "plan"])
@pytest.mark.parametrize("new", ["ask", "edits", "auto", "skip", "bypass"])
def test_an_empty_older_line_or_plan_leaves_the_saved_mode(env, new, old):
    """Plan is a word the app knows and no mode of its own: the saved mode is the one below it."""
    (env / "meshpool.config").write_text(f"MH_AGENT_PERMISSIONS={new}\nMH_PERMISSION_MODE={old}\n", encoding="utf-8")
    C.load_into_env()
    assert C.permission_mode() == new


@pytest.mark.parametrize("line", ["MH_PERMISSION_MODE: ask", "MH_PERMISSION_MODE ask", "MH_PERMISSION_MODE", "MH_PERMISSION_MODE: skip",
                                  "MH_PERMISSION_MODE: ask # scope=work", "MH_AGENT_PERMISSIONS: \0", "MH_AGENT_PERMISSIONS: ask # a=b"])
@pytest.mark.parametrize("new", ["edits", "auto", "skip", "bypass"])
def test_a_mode_line_without_its_sign_is_an_unclear_one(env, new, line):
    """A colon for the = sign, or a line that was cut off: it was no line at all, and the other one counted alone."""
    (env / "meshpool.config").write_text(f"MH_AGENT_PERMISSIONS={new}\n{line}\n", encoding="utf-8")
    C.load_into_env()
    assert C.permission_mode() == "ask"
    C.write({"MH_TIPS": "0"})                                          # saving something else keeps the line as it was written
    assert line in (env / "meshpool.config").read_text(encoding="utf-8").splitlines() and C.permission_mode() == "ask"


def test_only_a_line_of_the_mode_counts_without_its_sign(env):
    (env / "meshpool.config").write_text("MH_AGENT_PERMISSIONS=edits\n# MH_PERMISSION_MODE: ask\nMH_TIPS: 0\nMH_PERMISSION_MODEL ask\n", encoding="utf-8")
    assert C.permission_mode() == "edits" and C.read() == {"MH_AGENT_PERMISSIONS": "edits"}
