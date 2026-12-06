"""The user's own Claude Code sign-in, as the Claude Code CLI reports it. Written for Meshpool (no code copied).

Meshpool never reads Claude Code's credential store (~/.claude/.credentials.json, the macOS keychain item, the Windows
Credential Manager entry): it asks the CLI. `claude auth status --json` says whether the CLI is signed in and how,
and `claude auth login --claudeai` runs Anthropic's own sign-in page. Meshpool never asks for, receives or forwards a
sign-in code or token. Only the Claude Code agent (`claude-agent`, Anthropic's CLI behind the ACP adapter) runs on this
sign-in; Meshpool's own agents never do (see docs/PROVIDERS.md).

  status()      {ok, method, email, plan, reason}: the four fields Meshpool keeps from the CLI's answer, cached 15 s.
  clean_env()   the environment for a Claude Code process, without what a parent Claude Code session leaves behind.
  version()     the CLI's version; version_ok() against MIN_VERSION.
  logout()      `claude auth logout`.

The keys in the environment (ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN, CLAUDE_CODE_OAUTH_TOKEN) are never set or removed
here: Claude Code uses one before the plan sign-in, and status() reports which one is in use.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


MIN_VERSION = (2, 1, 232)
STATUS_TIMEOUT_S = 8
LOGOUT_TIMEOUT_S = 30
OUTPUT_CAP = 64 * 1024
CACHE_S = 15
FIELDS = ("loggedIn", "authMethod", "email", "subscriptionType")      # all Meshpool keeps from the CLI's answer
LOGIN_ARGS = ("auth", "login", "--claudeai")
LOGOUT_ARGS = ("auth", "logout")
STATUS_ARGS = ("auth", "status", "--json")
# Keys Claude Code uses before a plan sign-in. Named, never read or changed.
TOKEN_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")
# What a Claude Code session sets for the processes it starts. A Meshpool started from inside Claude Code would pass
# them on, and the CLI would then act as a child of that session. The host-auth names are the host's own way to hand
# Claude Code a sign-in and stay.
SESSION_VARS = frozenset({
    "CLAUDECODE", "CLAUDE_CODE_BRIDGE_SESSION_ID", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_CHROME_MCP_ORG_DENIED",
    "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_EVAL_INTERVIEW_SESSION", "CLAUDE_CODE_EXECPATH",
    "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_CODE_SESSION_ACCESS_TOKEN",
    "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_SESSION_KIND", "CLAUDE_CODE_SESSION_NAME",
    "CLAUDE_CODE_SESSION_ORIGIN", "CLAUDE_CODE_SSE_PORT", "CLAUDE_EFFORT", "CLAUDE_PID"})
SESSION_PREFIXES = ("CLAUDE_CODE_HOST_", "CLAUDE_BG_")
HOST_AUTH_VARS = frozenset({"CLAUDE_CODE_HOST_AUTH_ENV_VAR", "CLAUDE_CODE_HOST_AUTH_REFRESH_TIMEOUT_MS",
                            "CLAUDE_CODE_HOST_CREDS_FILE"})

_CACHE: dict = {"t": 0.0, "key": None, "val": None}
_CACHE_LOCK = threading.Lock()
_VERSIONS: dict = {}


def session_var(name: str, value: str = "") -> bool:
    """Whether an environment variable belongs to a parent Claude Code session (and is dropped by clean_env)."""
    if name in HOST_AUTH_VARS:
        return False
    if name in SESSION_VARS or name.startswith(SESSION_PREFIXES):
        return True
    return name == "AI_AGENT" and str(value or "").startswith("claude-code")


def session_vars(env: dict | None = None) -> list[str]:
    """The session names present in env (os.environ by default), for a harness's env_unset."""
    env = os.environ if env is None else env
    return sorted(k for k, v in env.items() if session_var(k, v))


def clean_env(base: dict | None = None) -> dict:
    """A copy of base (os.environ by default) without a parent Claude Code session's variables. The API keys and
    CLAUDE_CODE_OAUTH_* stay: they are the user's own choice."""
    env = dict(os.environ if base is None else base)
    for k in [k for k, v in env.items() if session_var(k, v)]:
        env.pop(k, None)
    return env


def executable() -> str | None:
    return shutil.which("claude")


def parse_version(text: str | None) -> tuple[int, ...] | None:
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", str(text or ""))
    return tuple(int(x) for x in m.groups()) if m else None


def version_ok(v: str | None) -> bool:
    t = parse_version(v)
    return bool(t and t >= MIN_VERSION)


def min_version() -> str:
    return ".".join(str(x) for x in MIN_VERSION)


def _flags() -> dict:
    return {"creationflags": 0x08000000 | 0x00000200} if os.name == "nt" else {"start_new_session": True}


def _stop(proc) -> None:
    """Stop a CLI call and what it started (it is its own process group)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True,
                           creationflags=0x08000000)
        else:
            import signal
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError, PermissionError):
        pass
    try:
        proc.kill()
    except OSError:
        pass
    try:
        proc.wait(timeout=5)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "core.claude_signin._stop")


def run(args, timeout: float, cap: int = OUTPUT_CAP, exe: str | None = None) -> tuple[int | None, bytes, str]:
    """Run `claude <args>` with stdin closed, the clean environment, a time limit and an output cap.
    (exit code or None, stdout up to cap, problem: "" | "missing" | "timeout" | "too_long" | "failed")."""
    exe = exe or executable()
    if not exe:
        return None, b"", "missing"
    try:
        proc = subprocess.Popen([exe, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, env=clean_env(), **_flags())
    except OSError:
        return None, b"", "failed"
    buf = bytearray()
    over = threading.Event()

    def read():
        try:
            while True:
                chunk = proc.stdout.read1(8192) if hasattr(proc.stdout, "read1") else proc.stdout.read(8192)
                if not chunk:
                    return
                buf.extend(chunk[:cap + 1 - len(buf)])
                if len(buf) > cap:
                    over.set()
                    _stop(proc)
                    return
        except (OSError, ValueError):
            return
    t = threading.Thread(target=read, daemon=True)
    t.start()
    try:
        code = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _stop(proc)
        t.join(2)
        return None, bytes(buf[:cap]), "timeout"
    t.join(2)
    try:
        proc.stdout.close()
    except OSError:
        pass
    if over.is_set():
        return None, bytes(buf[:cap]), "too_long"
    return code, bytes(buf), ""


def version(exe: str | None = None) -> str | None:
    """`claude --version`, remembered until the executable changes."""
    exe = exe or executable()
    if not exe:
        return None
    try:
        mt = os.stat(exe).st_mtime
    except OSError:
        return None
    if _VERSIONS.get(exe, (None, ""))[0] != mt:
        code, out, _ = run(["--version"], 8, 4096, exe)
        t = parse_version(out.decode("utf-8", "replace")) if code == 0 else None
        _VERSIONS[exe] = (mt, ".".join(map(str, t)) if t else "")
    return _VERSIONS[exe][1] or None


def env_credential(env: dict | None = None) -> str:
    """The name of the key in the environment that Claude Code uses before the plan sign-in, or "". Names only."""
    env = os.environ if env is None else env
    return next((v for v in TOKEN_VARS if (env.get(v) or "").strip()), "")


def parse(stdout: bytes | str | None) -> dict | None:
    """The kept fields of `claude auth status --json`, or None when it is not that answer."""
    try:
        d = json.loads(stdout.decode("utf-8", "replace") if isinstance(stdout, bytes) else (stdout or ""))
    except ValueError:
        return None
    if not isinstance(d, dict) or not isinstance(d.get("loggedIn"), bool):
        return None
    return {k: d.get(k) for k in FIELDS}


def _result(ok: bool, method: str = "", email=None, plan=None, reason: str = "") -> dict:
    s = lambda v: v if isinstance(v, str) and v.strip() else None      # noqa: E731
    return {"ok": ok, "method": method or "", "email": s(email), "plan": s(plan), "reason": reason}


def _ask() -> dict:
    exe = executable()
    if not exe:
        return _result(False, reason="Claude Code is not installed on this computer (no `claude` command).")
    code, out, problem = run(STATUS_ARGS, STATUS_TIMEOUT_S, OUTPUT_CAP, exe)
    if problem == "timeout":
        return _result(False, reason="Claude Code did not answer in time. Try again in a moment.")
    if problem in ("missing", "failed"):
        return _result(False, reason="Claude Code could not be started.")
    st = None if problem == "too_long" else parse(out)
    # A signed-out CLI exits 1 with its JSON: that answer counts. Any other failure, or output that is not the
    # status, is not a sign-in.
    if st is None or (code != 0 and st["loggedIn"] is not False):
        return _result(False, reason="Claude Code's sign-in status could not be read. Run `claude auth status` in a "
                                     "terminal to see why.")
    if not st["loggedIn"]:
        return _result(False, method=str(st.get("authMethod") or ""),
                       reason="Claude Code is not signed in. Sign in with your Claude account.")
    return _result(True, str(st.get("authMethod") or ""), st.get("email"), st.get("subscriptionType"))


def status(force: bool = False) -> dict:
    """{ok, method, email, plan, reason}. method is the CLI's authMethod ("claude.ai" for a plan sign-in, "api_key",
    "oauth_token"...). Cached for CACHE_S, per executable and per key in the environment; never logged."""
    key = (executable(), env_credential())
    with _CACHE_LOCK:
        if not force and _CACHE["key"] == key and _CACHE["val"] and time.monotonic() - _CACHE["t"] < CACHE_S:
            return dict(_CACHE["val"])
    val = _ask()
    with _CACHE_LOCK:
        _CACHE.update(t=time.monotonic(), key=key, val=val)
    return dict(val)


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.update(t=0.0, key=None, val=None)


def runs_on(st: dict) -> str:
    """What the Claude Code agent runs on, in the words the agent row shows."""
    var = env_credential()
    if st.get("method") == "claude.ai" and not var:
        return "Claude plan" + (f", {st['email']}" if st.get("email") else "")
    if var:
        return f"{var} from your environment"
    if st.get("method") == "api_key":
        return "an Anthropic API key Claude Code has saved"
    return "Claude Code's own sign-in" if st.get("ok") else ""


def login_argv(exe: str) -> list[str]:
    return [exe, *LOGIN_ARGS]


LOGIN_FAILED = re.compile(r"couldn.t save your login", re.I)
LOGIN_URL = re.compile(r"https://(?:claude\.ai|claude\.com|platform\.claude\.com|console\.anthropic\.com)/[^\s\"'<>]+")


def logout() -> dict:
    """`claude auth logout`, then the cached status is forgotten."""
    exe = executable()
    if not exe:
        raise ValueError("Claude Code is not installed on this computer (no `claude` command).")
    code, _out, problem = run(LOGOUT_ARGS, LOGOUT_TIMEOUT_S, OUTPUT_CAP, exe)
    clear_cache()
    if problem == "timeout":
        return {"ok": False, "message": "Claude Code did not finish signing out in time. Run `claude auth logout` in "
                                        "a terminal."}
    if code != 0:
        return {"ok": False, "message": "Claude Code could not sign out. Run `claude auth logout` in a terminal."}
    var = env_credential()
    return {"ok": True, "message": "Signed out of Claude Code." + (
        f" {var} is still set in your environment, and Claude Code uses it." if var else "")}
