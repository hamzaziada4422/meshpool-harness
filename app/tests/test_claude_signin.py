"""Claude Code sign-in (docs/PROVIDERS.md, Claude Code sign-in): the state comes from a fake `claude` on PATH, only four
fields are kept, the environment is cleaned of a parent session but keeps the user's keys, the sign-in argv is exact
and one at a time, and no other agent or provider runs on it."""
import json
import os
import stat
import sys
import time

import pytest

from meshpool_harness import config as C
from meshpool_harness import harnesses as HR
from meshpool_harness import providers as PV
from meshpool_harness.core import claude_signin as CS

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the fake claude is a shell script")


@pytest.fixture(autouse=True)
def _signins_on(monkeypatch):
    """The Claude Code sign-in is offered only when switched on (providers.signins_on); these tests switch it on."""
    monkeypatch.setenv("MESHPOOL_SIGNINS", "1")

SIGNED_IN = {"loggedIn": True, "authMethod": "claude.ai", "email": "me@example.com", "subscriptionType": "max",
             "orgId": "org-1", "orgName": "Me", "apiProvider": "firstParty", "configDirectory": "/secret/place"}

# A fake `claude`: its behaviour comes from FAKE_CLAUDE_* (passed through clean_env), and it logs each call's argv.
SCRIPT = r"""#!/bin/sh
echo "$*" >> "$FAKE_CLAUDE_LOG"
if [ "$1" = --version ]; then echo "${FAKE_CLAUDE_VERSION:-2.1.300} (Claude Code)"; exit 0; fi
if [ "$1" = auth ] && [ "$2" = status ]; then
  case "$FAKE_CLAUDE_STATUS" in
    out) echo '{"loggedIn": false, "authMethod": "none", "apiProvider": "firstParty"}'; exit 1 ;;
    garbage) echo 'Welcome to Claude Code!'; exit 0 ;;
    hang) exec /bin/sleep 30 ;;
    huge) /usr/bin/head -c 70000 /dev/zero | /usr/bin/tr '\0' 'x'; exit 0 ;;
    *) /bin/cat "$FAKE_CLAUDE_JSON"; exit 0 ;;
  esac
fi
if [ "$1" = auth ] && [ "$2" = login ]; then
  echo "Opening browser to sign in..."
  echo "If the browser didn't open, visit:"
  echo "https://claude.ai/oauth/authorize?code=true&state=abc"
  if [ -n "$FAKE_CLAUDE_LOGIN_FAIL" ]; then echo "Login failed: couldn't save your login"; exit 1; fi
  exec /bin/sleep 30
fi
if [ "$1" = auth ] && [ "$2" = logout ]; then echo "Logged out"; exit 0; fi
exit 2
"""


@pytest.fixture
def claude(tmp_path, monkeypatch):
    """A data folder, a HOME, and a fake `claude` alone on PATH."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "mh" / "meshpool.config"))
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "mh").mkdir()
    b = tmp_path / "bin"
    b.mkdir()
    exe = b / "claude"
    exe.write_text(SCRIPT)
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", str(b))
    for k in (*CS.TOKEN_VARS, "MH_HARNESS_CODE", "MESHPOOL_API_KEY", "MESHPOOL_BASE_URL", "MH_PROVIDER", "MH_MODEL"):
        monkeypatch.delenv(k, raising=False)
    js = tmp_path / "status.json"
    js.write_text(json.dumps(SIGNED_IN))
    monkeypatch.setenv("FAKE_CLAUDE_JSON", str(js))
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(tmp_path / "calls.log"))
    monkeypatch.setenv("FAKE_CLAUDE_STATUS", "in")
    CS.clear_cache()
    CS._VERSIONS.clear()
    yield tmp_path
    HR.stop_login()
    CS.clear_cache()


def calls(tmp) -> list[str]:
    p = tmp / "calls.log"
    return p.read_text().splitlines() if p.exists() else []


def test_signed_in_keeps_only_four_fields(claude):
    st = CS.status()
    assert st == {"ok": True, "method": "claude.ai", "email": "me@example.com", "plan": "max", "reason": ""}
    assert CS.parse(json.dumps(SIGNED_IN)) == {k: SIGNED_IN[k] for k in CS.FIELDS}
    assert "/secret/place" not in json.dumps(st) and "org-1" not in json.dumps(st)
    assert calls(claude) == ["auth status --json"]
    CS.status()                                       # cached: the CLI is not asked again within 15 s
    assert calls(claude) == ["auth status --json"]
    CS.clear_cache()
    CS.status()
    assert len(calls(claude)) == 2
    row = next(h for h in HR.load_all() if h["id"] == "claude-agent")
    assert row["ready"] and row["signed_in"] and row["runs_on"] == "Claude plan, me@example.com"


def test_signed_out_with_exit_1_is_read(claude, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_STATUS", "out")
    st = CS.status()
    assert st["ok"] is False and "not signed in" in st["reason"] and st["email"] is None
    row = next(h for h in HR.load_all() if h["id"] == "claude-agent")
    assert row["ready"] is False and row["setup"].startswith("Sign in with Claude")
    assert HR.default_for("code") == "meshpool-code"


def test_unreadable_and_oversized_output_is_not_a_sign_in(claude, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_STATUS", "garbage")
    st = CS.status()
    assert st["ok"] is False and "could not be read" in st["reason"]
    monkeypatch.setenv("FAKE_CLAUDE_STATUS", "huge")
    code, out, problem = CS.run(CS.STATUS_ARGS, 8)
    assert problem == "too_long" and len(out) <= CS.OUTPUT_CAP
    assert CS.status(force=True)["ok"] is False


def test_a_hanging_cli_times_out(claude, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_STATUS", "hang")
    monkeypatch.setattr(CS, "STATUS_TIMEOUT_S", 1)
    t0 = time.monotonic()
    st = CS.status()
    assert time.monotonic() - t0 < 6 and st["ok"] is False and "in time" in st["reason"]


def test_an_old_cli_is_not_used(claude, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_VERSION", "2.1.231")
    assert CS.version() == "2.1.231" and not CS.version_ok(CS.version())
    assert CS.version_ok("2.1.232") and CS.version_ok("2.2.0") and not CS.version_ok(None)
    row = next(h for h in HR.load_all() if h["id"] == "claude-agent")
    assert row["ready"] is False and "older than 2.1.232" in row["setup"]
    assert "auth status --json" not in calls(claude)              # an old CLI is not even asked
    with pytest.raises(ValueError, match="older than"):
        HR.login("claude")


def test_clean_env_drops_session_names_and_keeps_keys():
    base = {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s", "CLAUDE_CODE_ENTRYPOINT": "cli", "CLAUDE_PID": "9",
            "CLAUDE_CODE_HOST_PORT": "1", "CLAUDE_BG_TASK": "x", "AI_AGENT": "claude-code/2",
            "CLAUDE_CODE_HOST_AUTH_ENV_VAR": "X", "CLAUDE_CODE_HOST_CREDS_FILE": "/f",
            "CLAUDE_CODE_HOST_AUTH_REFRESH_TIMEOUT_MS": "5",
            "ANTHROPIC_API_KEY": "sk-ant-api03-k", "ANTHROPIC_AUTH_TOKEN": "t", "CLAUDE_CODE_OAUTH_TOKEN": "o",
            "PATH": "/bin", "HOME": "/h"}
    env = CS.clean_env(base)
    assert set(env) == {"CLAUDE_CODE_HOST_AUTH_ENV_VAR", "CLAUDE_CODE_HOST_CREDS_FILE",
                        "CLAUDE_CODE_HOST_AUTH_REFRESH_TIMEOUT_MS", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
                        "CLAUDE_CODE_OAUTH_TOKEN", "PATH", "HOME"}
    assert CS.clean_env({"AI_AGENT": "cursor"}) == {"AI_AGENT": "cursor"}
    assert "CLAUDECODE" in base                       # the caller's dict is not changed


def test_an_api_key_in_the_environment_is_shown_not_touched(claude, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-api03-" + "k" * 30)
    (claude / "status.json").write_text(json.dumps({"loggedIn": True, "authMethod": "api_key"}))
    row = next(h for h in HR.load_all() if h["id"] == "claude-agent")
    assert row["ready"] and not row["signed_in"] and row["runs_on"] == "ANTHROPIC_API_KEY from your environment"
    assert "ANTHROPIC_API_KEY" not in row["env_unset"] and os.environ["ANTHROPIC_API_KEY"].startswith("sk-ant-")


def test_sign_in_argv_is_exact_one_at_a_time_and_shows_the_link(claude):
    r = HR.login("claude")
    assert r["ok"] and not r.get("already") and r["url"].startswith("https://claude.ai/oauth/authorize")
    for _ in range(100):
        if "auth login --claudeai" in calls(claude):
            break
        time.sleep(0.05)
    assert [c for c in calls(claude) if "login" in c] == ["auth login --claudeai"]
    proc = HR._LOGIN["proc"]
    assert proc.args[-3:] == ["auth", "login", "--claudeai"] and proc.args[-4].endswith("claude")
    again = HR.login("claude")
    assert again["already"] and again["which"] == "claude"
    with pytest.raises(ValueError):
        HR.login("nonsense")
    other = HR.login("codex") if HR.runner("npx") else {"already": True, "which": "claude"}
    assert other["already"] and other["which"] == "claude"          # ChatGPT waits for the open Claude sign-in
    assert HR.login_progress("claude")["running"]
    rec = json.loads(HR._login_file().read_text())
    assert rec["which"] == "claude" and "url" not in rec            # the link is never written down
    HR.stop_login()
    assert not HR._login_file().exists()


def test_a_login_that_cannot_be_saved_is_reported(claude, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_LOGIN_FAIL", "1")
    HR.login("claude")
    for _ in range(100):
        if HR.login_progress("claude").get("failed"):
            break
        time.sleep(0.05)
    p = HR.login_progress("claude")
    assert p["failed"] and "could not save your login" in p["message"]


def test_sign_out(claude):
    r = HR.logout("claude")
    assert r["ok"] and "auth logout" in calls(claude)
    with pytest.raises(ValueError):
        HR.logout("codex")


def test_no_other_agent_or_provider_runs_on_the_claude_sign_in(claude, monkeypatch):
    assert PV.PROVIDERS == ("key", "chatgpt")
    assert all("claude" not in p for sup in PV.SUPPORTS.values() for p in sup)
    assert "claude-agent" not in PV.SUPPORTS
    assert HR.auto_skip("claude-agent")
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-test-key-for-the-endpoint-1234")
    assert PV.split("claude-sonnet-5-5")[0] == "key"
    assert PV.for_harness("meshpool-code", "claude-sonnet-5-5") == "key"
    cred = HR.credentials("meshpool-code", "claude-sonnet-5-5")
    assert cred["provider"] == "key" and "claude" not in json.dumps(cred.get("env") or {}).lower()


def test_the_agent_starts_with_a_clean_env_no_secrets_in_argv_and_the_sandbox(claude, monkeypatch, tmp_path):
    from meshpool_harness.harnesses.acp import ACPAgent
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_EXECUTABLE", "/usr/local/bin/claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-api03-" + "s" * 30)
    monkeypatch.setenv("PATH", str(claude / "bin") + os.pathsep + os.path.dirname(sys.executable) + os.pathsep
                       + "/usr/bin:/bin")
    row = next(h for h in HR.load_all() if h["id"] == "claude-agent")
    assert {"CLAUDECODE", "CLAUDE_CODE_EXECUTABLE", "CLAUDE_CODE_SESSION_ID"} <= set(row["env_unset"])
    got = {}

    class Stop(Exception):
        pass

    def popen(cmd, *a, **k):
        got.update(cmd=cmd, env=k.get("env"))
        raise Stop
    monkeypatch.setattr("subprocess.Popen", popen)
    work = tmp_path / "proj"
    work.mkdir()
    a = ACPAgent(dict(row, command=sys.executable), str(work))
    with pytest.raises(Stop):
        a._start()
    env = got["env"]
    assert "CLAUDECODE" not in env and "CLAUDE_CODE_EXECUTABLE" not in env
    assert env["ANTHROPIC_API_KEY"].startswith("sk-ant-") and env["CLAUDE_AGENT_SDK_CLIENT_APP"] == "meshpool-harness"
    assert "CLAUDE_CODE_ENTRYPOINT" not in env
    assert not any("sk-ant" in str(x) for x in got["cmd"])
    meta = a._claude_meta()["_meta"]["claudeCode"]["options"]["sandbox"]
    assert meta["enabled"] and meta["failIfUnavailable"] and not meta["allowUnsandboxedCommands"]
    assert meta["filesystem"]["allowWrite"] == [str(work)]
    assert ACPAgent(dict(HR.CODEX, builtin=True), str(work))._claude_meta() == {}


@pytest.mark.parametrize("mode,plan,want", [("ask", False, "default"), ("edits", False, "acceptEdits"),
                                            ("auto", False, "bypassPermissions"), ("ask", True, "plan")])
def test_modes_use_the_adapters_ids(tmp_path, mode, plan, want):
    from meshpool_harness.harnesses.acp import ACPAgent
    a = ACPAgent(dict(HR.CLAUDE_AGENT, builtin=True), str(tmp_path))
    a.mode, a.plan, a.acp_session = mode, plan, "s1"
    sent = []
    a._request = lambda m, p, timeout=0: sent.append((m, p)) or {}
    ids = ["default", "acceptEdits", "plan", "auto", "bypassPermissions"]
    a._ask_mode({"availableModes": [{"id": i} for i in ids], "currentModeId": "auto"})
    assert sent == [("session/set_mode", {"sessionId": "s1", "modeId": want})]


def test_full_access_falls_back_to_manual_where_bypass_is_not_offered(tmp_path):
    from meshpool_harness.harnesses.acp import ACPAgent
    a = ACPAgent(dict(HR.CLAUDE_AGENT, builtin=True), str(tmp_path))
    a.mode, a.plan, a.acp_session = "auto", False, "s1"
    sent = []
    a._request = lambda m, p, timeout=0: sent.append(p["modeId"]) or {}
    a._ask_mode({"availableModes": [{"id": i} for i in ("default", "acceptEdits", "plan")], "currentModeId": "plan"})
    assert sent == ["default"]


def test_claude_tokens_are_masked_in_logs_and_chat():
    from meshpool_harness.redact import redact
    tok = "sk-ant-oat01-" + "Ab3_" * 12
    for line in (tok, f"CLAUDE_CODE_OAUTH_TOKEN={tok}", 'export CLAUDE_CODE_OAUTH_TOKEN="' + "Zz9" * 8 + '"',
                 '{"CLAUDE_CODE_OAUTH_TOKEN": "' + "Zz9" * 8 + '"}', "ANTHROPIC_API_KEY=sk-ant-api03-" + "a" * 40):
        for out in (C.redact_secrets(line), redact(line)):
            assert "Ab3_Ab3_" not in out and "Zz9Zz9" not in out and "aaaaaaaa" not in out
