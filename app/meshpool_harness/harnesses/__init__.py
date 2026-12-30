"""Harness registry: the built-in agents plus every ACP agent described by a .json file in <home>/harnesses."""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import sys
import threading
from pathlib import Path

from meshpool_harness import config as C


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


BUILTIN = [
    {"id": "meshpool-code", "name": "meshpool code", "mode": "code", "type": "builtin", "default": True,
     "models": "meshpool", "tagline": "Coding in your project: more fixes solved, for less, than Codex CLI",
     "description": ("Best for coding in your project. On SWE-bench Verified it solved 18 of 20 tasks at $0.008 "
                     "each, more and cheaper than Codex CLI on the same model. Edits code, runs commands and tests, "
                     "and uses a browser, your connected apps and skills.")},
    {"id": "meshpool-work", "name": "meshpool work", "mode": "cowork", "type": "builtin", "models": "meshpool",
     "tagline": "Word, Excel, PowerPoint and PDF, checked before you get them",
     "description": ("Best for documents, spreadsheets, decks, data and research. Passed all 7 tasks in our office "
                     "run, from a live-formula workbook to editing a contract in place. Every deck and workbook is "
                     "checked against meshpool's design and formula rules before it reaches you.")},
]
PI = {"id": "pi", "name": "Pi", "mode": "code", "type": "pi", "models": "meshpool",
      "tagline": "Quick, low-cost code fixes",
      "description": ("Best for quick, low-cost coding. A small open-source coding agent: 19 of 20 SWE-bench "
                      "Verified tasks at $0.007 each in our run.")}
AUTO = {"id": "meshpool-auto", "name": "meshpool auto", "mode": "any", "type": "auto", "models": "meshpool",
        "tagline": "Picks the best agent per task: quality first, then cost and speed",
        "description": ("Best when you are not sure. For each task it takes the agent with the best benchmark "
                        "quality for that kind of work, then the cheapest and fastest of the equally good ones, "
                        "and tells you which one and why.")}
# The official Codex agent, over the Agent Client Protocol. It is a harness (which agent runs); the provider of the
# thread's model decides the credentials it runs on (see credentials() below).
CODEX_ACP = "@agentclientprotocol/codex-acp@2.6.0"
NODE_NOTE = "It needs Node.js, which was not found on this computer. Install it from nodejs.org and pick this again."
# Codex: the same official agent on the Meshpool key, another API key (its own config in the Meshpool data folder
# points it at that endpoint) or the user's ChatGPT sign-in (Codex's own login in ~/.codex).
CODEX = {"id": "codex", "name": "Codex", "mode": "code", "type": "acp", "models": "meshpool", "login": "codex",
         # Codex's read-only mode refuses to edit rather than asking; in Workspace access it edits the project and
         # asks before anything outside it. Meshpool's Undo covers every change.
         "modes": {"ask": "workspace-write", "edits": "workspace-write", "auto": "agent-full-access"},
         "command": "npx", "args": ["-y", CODEX_ACP], "share_mcp": True, "lean": True, "install": NODE_NOTE,
         # the modes Codex runs commands in its own sandbox, which refuses the local socket LibreOffice needs
         # (acp.ACPAgent._sandbox_note: office conversions and page pictures go through meshpool's office tools)
         "no_soffice_in": ["ask", "edits", "skip"],
         "tagline": "Terminal and command-line work, on GPT models",
         "description": ("Best for terminal and command-line work. OpenAI's open-source Codex agent, on your meshpool "
                         "account. It edits files in your project without "
                         "asking and asks before anything outside it; Undo reverses its changes.")}
# Thread files and settings saved by older versions name these ids: agents Meshpool no longer has open in
# Meshpool Code, so old chats still open.
LEGACY = {"chatgpt-subscription": "codex", "claude-subscription": "meshpool-code", "claude-code": "meshpool-code",
          "gemini-cli": "meshpool-code"}
MODES = ("code", "cowork")


def retired(hid: str) -> str | None:
    """The built-in agent a chat from an agent Meshpool no longer has continues in, or None. LEGACY, plus Pi when it is
    not in this install: the desktop apps stopped shipping it in 0.0.33, so a Pi chat reopens in Meshpool Code."""
    if hid in LEGACY:
        return LEGACY[hid]
    if hid == "pi":
        from meshpool_harness.harnesses import pi_rpc
        if not pi_rpc.available():
            return "meshpool-code"
    return None
# OpenCode: the open-source coding agent, over ACP (`opencode acp`). It runs on the same providers as Meshpool's own
# agents: its config in the Meshpool data folder points it at the key endpoint or at the local ChatGPT relay.
OPENCODE_PKG = "opencode-ai@1.19.5"
CODEX_CLI = "@openai/codex@0.171.0"         # only its `login` is used; pinned like the others (PA-core-05),
                                             # the version every benchmark in docs/results ran
OPENCODE = {"id": "opencode", "name": "OpenCode", "mode": "code", "type": "acp", "models": "meshpool",
            "command": "npx", "args": ["-y", OPENCODE_PKG, "acp"], "share_mcp": True, "install": NODE_NOTE,
            "tagline": "The open-source coding agent, with its own tools and plans",
            "description": ("OpenCode, the popular open-source coding agent, on your meshpool "
                            "account.")}
# Claude Code, over ACP through the Claude agent adapter. It runs on what Claude Code itself is signed in with on this
# computer: an Anthropic key in the environment, or the user's own Claude plan (`claude auth login --claudeai`, on
# Anthropic's page). Meshpool never reads that sign-in (core/claude_signin.py asks the CLI), only starts the agent.
# It is the one agent that runs on a Claude plan: Meshpool's own agents never do, and there is no Claude provider in
# the model picker (providers.SUPPORTS). Listed only when the `claude` command is installed. docs/PROVIDERS.md.
CLAUDE_ACP = "@agentclientprotocol/claude-agent-acp@0.109.0"
CLAUDE_AGENT = {"id": "claude-agent", "name": "Claude Code", "mode": "code", "type": "acp", "models": "harness",
                "login": "claude", "command": "npx", "args": ["-y", CLAUDE_ACP], "share_mcp": True,
                "install": NODE_NOTE,
                # The adapter's mode ids (claude-agent-acp 0.109.0, session-mode.js). Manual asks before every edit and
                # command, and Meshpool applies Ask to each. Full access asks for nothing; in a session where the adapter
                # does not offer bypassPermissions, _ask_mode falls back to Manual and Meshpool approves each request
                # itself. Undo scans the folder per turn, so it covers every mode. (Checked against the real adapter on
                # 3 Dec 2026: session/new lists default, acceptEdits, plan, auto, bypassPermissions; each set_mode works.)
                "modes": {"ask": "default", "edits": "acceptEdits", "auto": "bypassPermissions"},
                "plan_mode": "plan",
                # Claude Code's own command sandbox (session/new _meta, acp.ACPAgent._claude_meta): on, fails to start
                # rather than run unsandboxed, writes only inside the chat's folder. Its sandbox refuses the local socket
                # LibreOffice needs, so office conversions go through meshpool's office tools (_sandbox_note).
                "claude_sandbox": True, "no_soffice_in": ["ask", "edits", "auto", "skip"],
                # The client name the adapter reports to Claude Code: Meshpool's own, not the CLI's entry point.
                "env": {"CLAUDE_AGENT_SDK_CLIENT_APP": "meshpool-harness"},
                "tagline": "Anthropic's coding agent, on your own Claude Code sign-in",
                "description": ("Anthropic's Claude Code agent on what Claude Code is signed in with on this computer: "
                                "your Anthropic API key, or your own Claude plan (Sign in with Claude). Only this agent "
                                "uses that sign-in; meshpool never reads it. Anthropic has not confirmed that a plan "
                                "may be used this way: an API key is the recommended way.")}
# Set by a Claude Code session for the processes it starts (a Meshpool started from inside Claude Code would pass them
# on), plus CLAUDE_CODE_EXECUTABLE: with it the adapter passes the chat's MCP servers, with their keys, on the CLI's
# command line. Without it they go over stdin to the CLI the adapter brings.
CLAUDE_ENV_UNSET = ("CLAUDE_CODE_EXECUTABLE",)
# OpenHands: the open-source agent for long software-engineering and research tasks, over ACP (`openhands acp`). The
# pinned CLI (MIT; it brings the OpenHands SDK) installs on first use with uvx, on Python 3.12, with its dependencies
# as published up to OPENHANDS_EXCLUDE_NEWER, so nothing floats. openhands_launch.py starts it (see there why).
OPENHANDS_PKG = "openhands==1.16.0"
OPENHANDS_EXCLUDE_NEWER = "2026-11-14"
UV_NOTE = ("It installs on first use and needs uv (docs.astral.sh/uv): install it first (the meshpool app brings its "
           "own uv).")
OPENHANDS = {"id": "openhands", "name": "OpenHands", "mode": "code", "type": "acp", "models": "meshpool",
             "command": "uvx", "args": ["--exclude-newer", OPENHANDS_EXCLUDE_NEWER, "--from", OPENHANDS_PKG,
                                        "python", "-I", str(Path(__file__).with_name("openhands_launch.py")), "acp"],
             "share_mcp": True, "install": UV_NOTE, "prepare": "openhands",
             # OpenHands asks before every action (its always-ask mode) whatever the meshpool setting: meshpool then
             # applies Ask, Accept edits, Full access and Plan to each action itself, as for the other agents, and its
             # slide and open-file guards still see every command.
             "modes": {"ask": "always-ask", "edits": "always-ask", "auto": "always-ask"},
             # its permission request names no action ("Confirm Agent Actions"): the pending tool calls are the request
             "batch_permission": True,
             # its "Always proceed" turns asking off inside OpenHands for good; meshpool keeps that choice itself
             "option_map": {"always_proceed": "accept"}, "hide_options": ["risk_based"],
             # the model is read from its settings file when a session opens (session/set_model does nothing)
             "model_in_config": True,
             # a sub-agent's steps are not streamed: a quiet turn is not a hung one for 20 minutes (MH_ACP_IDLE_S wins)
             "idle_s": 1200,
             # an engine meshpool runs for long coding tasks (Auto, where measured better), not an agent in the
             # pickers; `meshpool -p --agent openhands` still names it
             "engine": True, "hidden": True,
             "engine_line": "Working on this with the OpenHands engine.",
             "start_line": "Starting the OpenHands engine. The first time, it downloads itself once (about a minute).",
             "tagline": "Long software-engineering and research tasks",
             "description": ("OpenHands, the open-source agent for long software-engineering and research tasks, on "
                             "your meshpool account. It installs on first use. "
                             "Uses your connected apps and skills.")}
RESERVED = {"meshpool-code", "meshpool-work", "hermes", "pi", "meshpool-auto", "codex", "opencode", "claude-agent",
            "openhands", *LEGACY}
ID_RE = r"[A-Za-z0-9_.-]{1,60}"
HERMES_NOTE = ("Best for ongoing work where memory matters: Hermes remembers what it learns across chats, uses "
               "the web, files and terminal, and makes Office files.")


def vendored_hermes() -> Path | None:
    p = C.APP / "vendor" / "hermes"
    return p if (p / "acp_adapter").is_dir() else None


def hermes_home() -> Path:
    return C.home() / "hermes"


def _bundled_hermes() -> dict | None:
    v = vendored_hermes()
    if not v:
        return None
    env = {"PYTHONPATH": str(v), "HERMES_HOME": str(hermes_home()), "HERMES_BUNDLED_SKILLS": str(v / "skills"),
           "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "HERMES_DISABLE_LAZY_INSTALLS": "1",
           "HERMES_ASK_EVERY_COMMAND": "1",   # every command asks Meshpool, which applies the user's permission mode
           "HERMES_ACP_APPROVAL_TIMEOUT": "86400"}   # an approval card waits for the user, as in every harness
    if os.environ.get("PYTHONPYCACHEPREFIX"):
        env["PYTHONPYCACHEPREFIX"] = os.environ["PYTHONPYCACHEPREFIX"]
    else:
        env["PYTHONDONTWRITEBYTECODE"] = "1"
    # Not the cowork default (office handoff, 13 Nov 2026): Meshpool Work passed every office task tested, was faster
    # on the Word proposal (42 s vs 64 s) and runs the forge deck/workbook checks; Hermes stays one click away.
    return {"id": "hermes", "name": "Hermes", "mode": "cowork", "type": "acp", "prepare": "hermes",
            "models": "meshpool", "command": sys.executable, "args": ["-m", "acp_adapter"], "env": env,
            "tagline": "Ongoing work: remembers what it learns across chats", "description": HERMES_NOTE}


def codex_home() -> Path:
    """Codex's config when it runs on an API key: in the Meshpool data folder, apart from the user's own Codex."""
    return C.home() / "codex"


def user_codex_home() -> Path:
    """The user's own Codex folder, where `codex login` keeps the ChatGPT sign-in (auth.json)."""
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def _chat_dir(base: Path, chat: str) -> Path:
    import re
    return base / "chats" / re.sub(r"[^\w.-]", "_", chat) if chat else base


def prune_codex_homes(max_age_days: float = 30, now: float | None = None) -> list[str]:
    """OSS-36: per-chat CODEX_HOME folders pile up (one per chat, forever). Remove those of chats that no longer exist
    and those not touched for max_age_days. Returns the names removed. Called at start-up."""
    import re
    import shutil
    import time
    base = codex_home() / "chats"
    if not base.is_dir():
        return []
    sess = C.runs_dir() / "sessions"
    live = {re.sub(r"[^\w.-]", "_", d.name) for d in sess.iterdir()} if sess.is_dir() else None
    cutoff = (now or time.time()) - max_age_days * 86400
    gone = []
    for d in base.iterdir():
        try:
            if d.is_dir() and ((live is not None and d.name not in live) or d.stat().st_mtime < cutoff):
                shutil.rmtree(d, ignore_errors=True)
                gone.append(d.name)
        except OSError:
            pass
    return gone


_SANDBOX_FAIL = (
    "bwrap:", "No permissions to create new namespace", "creating new namespace", "unshare: ", "Can't mount proc",
    "Failed RTM_NEWADDR", "sandbox setup", "sandbox failed", "failed to set up the sandbox", "CreateRestrictedToken",
    "windows sandbox", "setup_refresh", "ACL", "landlock", "seccomp", "Sandbox(", "sandbox denied")


def codex_sandbox_failure(text: str, platform: str | None = None) -> str | None:
    """OSS-02: Codex's own sandbox could not start (Windows ACLs, bubblewrap inside a container or another bwrap, a
    kernel without user namespaces). Returns the plain-language note for the user, or None when the text is something else."""
    t = str(text or "")
    low = t.lower()
    if not any(k.lower() in low for k in _SANDBOX_FAIL) or ("sandbox" not in low and "bwrap" not in low and "namespace" not in low and "acl" not in low):
        return None
    win = (platform or sys.platform).startswith("win")
    return ("Codex could not start its own sandbox on this computer" + (" (Windows file permissions block it)" if win else
            " (it needs bubblewrap and user namespaces, which are not available here)") + ". Its commands did not run. "
            + ("Switch this chat to Full access to run Codex without its sandbox, or use the meshpool agent: the command sandbox "
               "is not available on Windows either, so approvals and Undo are the safety net." if win else
               "Switch this chat to Full access to run Codex without its sandbox (meshpool's Undo still covers the edits), "
               "or use the meshpool agent, which runs commands in its own sandbox."))


def prepare_codex(model: str | None = None, chat: str = "") -> dict:
    """Point Codex at the API key endpoint and model: its own config.toml, in a folder of the chat's own (its
    CODEX_HOME), so chats starting at once never run on each other's model. Codex reads the key from MESHPOOL_API_KEY
    in its own environment (set by _launch), never from the file. Returns the environment that points Codex there."""
    from meshpool_harness import providers as PV
    home = _chat_dir(codex_home(), chat)
    home.mkdir(parents=True, exist_ok=True)
    base = PV.key_base()
    model = PV.agent_model(model)
    q = lambda v: '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'
    from meshpool_harness import fsio
    extra = ""
    if PV.key_kind() == "azure-classic":       # Codex's documented Azure provider: base .../openai and an api-version
        from meshpool_harness.core import endpoint as EP
        base = base.rstrip("/") + "/openai"
        extra = f"query_params = {{ api-version = {q(PV.key_api_version() or EP.AZURE_DEFAULT_VERSION)} }}\n"
    fsio.atomic_write_text(home / "config.toml",
        f"model = {q(model)}\nmodel_provider = \"meshpool\"\nmodel_context_window = 128000\n"
        "\n"
        f"[model_providers.meshpool]\nname = \"meshpool\"\nbase_url = {q(base)}\nenv_key = \"MESHPOOL_API_KEY\"\n"
        f"{extra}wire_api = \"responses\"\nrequest_max_retries = 6\nstream_max_retries = 6\n", fsync=False)
    return {"CODEX_HOME": str(home)}


def write_private(p: Path, text: str) -> None:
    """Write a file only the user can read (it holds a key or tokens): written to a 0600 temp file and moved into
    place, so it is never readable by others and a reader never sees it half written."""
    from meshpool_harness import fsio
    fsio.atomic_write_text(p, text, fsync=False, private=True)       # 0600 from the first byte
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass


def opencode_home() -> Path:
    return C.home() / "opencode"


def prepare_opencode(model: str | None = None, chat: str = "") -> dict:
    """Write OpenCode's config for the thread's provider and model (a file of the chat's own, so chats starting at
    once never read each other's); returns the extra environment it needs. The key stays in the environment
    ({env:...} in the config), never in the file."""
    from meshpool_harness import providers as PV
    prov, bare = PV.split(model or os.environ.get("MH_MODEL") or "")
    env = {}
    if prov == "chatgpt":
        from meshpool_harness.core import chatgpt_relay
        env = chatgpt_relay.env()               # the relay holds the sign-in; OpenCode only sees its address and token
        base, key_env = env["MESHPOOL_CHATGPT_RELAY_URL"], "MESHPOOL_CHATGPT_RELAY_KEY"
    else:
        base, key_env, bare = PV.agent_endpoint("key")[0], "MESHPOOL_API_KEY", bare or PV.DEFAULT_MODEL
    home = opencode_home()
    home.mkdir(parents=True, exist_ok=True)
    # "permission": OpenCode allows everything by default, so it never asked and Supervised and Plan meant nothing.
    # Asking hands every edit, command and fetch to Meshpool, which applies the user's mode (and blocks in Plan).
    cfg = {"$schema": "https://opencode.ai/config.json", "autoupdate": False, "share": "disabled",
           "permission": {"edit": "ask", "bash": "ask", "webfetch": "ask"},
           "provider": {"meshpool": {"npm": "@ai-sdk/openai-compatible", "name": "meshpool",
                                     "options": {"baseURL": base, "apiKey": "{env:" + key_env + "}"},
                                     "models": {bare: {"name": bare}}}},
           "model": f"meshpool/{bare}"}
    path = (_chat_dir(home, chat) / "opencode.json") if chat else home / "opencode.json"
    from meshpool_harness import fsio
    fsio.atomic_write_text(path, json.dumps(cfg, indent=2), fsync=False)
    return {**env, "OPENCODE_CONFIG": str(path)}


def openhands_home() -> Path:
    return C.home() / "openhands"


OH_EFFORT = {"low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh", "max": "xhigh", "off": "none",
             "none": "none"}


def openhands_settings(model: str, base: str, effort: str = "") -> dict:
    """OpenHands' agent_settings.json for one chat: its default CLI agent (terminal, file editor, task tracker, sub-
    agents) on the given LiteLLM model and endpoint, with the summarizing condenser that keeps a long task inside the
    model's context. No key: LiteLLM reads it from the environment (OPENAI_API_KEY or ANTHROPIC_API_KEY)."""
    llm = {"model": model, "api_key": None, "base_url": base, "usage_id": "agent", "num_retries": 6}
    if OH_EFFORT.get((effort or "").lower()):
        llm["reasoning_effort"] = OH_EFFORT[effort.lower()]
    return {"llm": llm,
            "tools": [{"name": n, "params": {}} for n in ("terminal", "file_editor", "task_tracker", "task_tool_set")],
            "system_prompt_kwargs": {"cli_mode": True},
            "condenser": {"kind": "LLMSummarizingCondenser", "llm": dict(llm, usage_id="condenser"), "max_size": 80,
                          "keep_first": 4},
            "kind": "Agent"}


def prepare_openhands(model: str | None = None, chat: str = "", effort: str = "") -> dict:
    """Point OpenHands at the thread's provider and model. Its ACP server reads only its settings file (never the
    LLM_* variables), so each chat gets a folder of its own (OPENHANDS_PERSISTENCE_DIR) with agent_settings.json;
    the conversations of every chat share one folder, so a restarted agent reopens its session. The key stays in the
    environment, never in the file. Returns the environment the process starts with."""
    from meshpool_harness import providers as PV
    prov = PV.for_harness("openhands", model or os.environ.get("MH_MODEL")) or "key"
    p_, bare = PV.split(model or os.environ.get("MH_MODEL") or "")
    env = {}
    if prov == "chatgpt":
        from meshpool_harness.core import chatgpt_relay
        if not (p_ == prov and bare):
            from meshpool_harness.core import chatgpt as CG
            bare = CG.default_model()
        relay = chatgpt_relay.env()             # the relay holds the sign-in; OpenHands only sees its address and token
        base, key, lm = relay["MESHPOOL_CHATGPT_RELAY_URL"], relay["MESHPOOL_CHATGPT_RELAY_KEY"], "openai/" + bare
        key_var = "OPENAI_API_KEY"
    else:
        bare = bare if p_ == prov and bare else PV.DEFAULT_MODEL   # a ChatGPT model never goes to the key endpoint
        base, key = PV.agent_endpoint("key")     # the key endpoint, or the local relay (Azure)
        if PV.key_wire() == "anthropic" and base == PV.key_base():
            # LiteLLM's Anthropic route adds /v1/messages itself
            base, lm, key_var = re.sub(r"/v1/?$", "", base.rstrip("/")), "anthropic/" + bare, "ANTHROPIC_API_KEY"
        else:
            lm, key_var = "openai/" + bare, "OPENAI_API_KEY"
    env[key_var] = key or "none"                # LiteLLM wants a key even for an endpoint that takes none
    home = openhands_home()
    d = _chat_dir(home, chat) if chat else home / "default"
    d.mkdir(parents=True, exist_ok=True)
    from meshpool_harness import fsio
    fsio.atomic_write_text(d / "agent_settings.json", json.dumps(openhands_settings(lm, base, effort), indent=1),
                           fsync=False)
    (home / "conversations").mkdir(parents=True, exist_ok=True)
    env.update({"OPENHANDS_PERSISTENCE_DIR": str(d), "OPENHANDS_CONVERSATIONS_DIR": str(home / "conversations"),
                "OPENHANDS_SUPPRESS_BANNER": "1",
                "LITELLM_LOCAL_MODEL_COST_MAP": "True",     # no price list fetched from GitHub at every start
                "MESHPOOL_AGENT_PATH": os.environ.get("PATH", ""), "MESHPOOL_PARENT_PID": str(os.getpid())})
    return env


HERMES_ENV = {"base_url": "MESHPOOL_HERMES_BASE_URL", "default": "MESHPOOL_HERMES_MODEL",
              "api_key": "MESHPOOL_HERMES_API_KEY", "api_mode": "MESHPOOL_HERMES_API_MODE"}


def _env_int(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, str(default)) or 0))
    except ValueError:
        return default


def prepare_hermes(model: str | None = None) -> dict:
    """Point the bundled Hermes at the thread's provider (the key endpoint or the ChatGPT relay), model and key.
    Every chat runs its own Hermes on one HERMES_HOME (its memory is shared across chats), and Hermes re-reads
    config.yaml whenever the file changes. So the file names no provider: it holds ${VAR} references that each Hermes
    resolves from its own environment, which this returns. The file is the same for every chat and is rewritten
    (atomically) only when it changes."""
    from meshpool_harness import providers as PV
    import yaml
    home = hermes_home()
    home.mkdir(parents=True, exist_ok=True)
    p = home / "config.yaml"
    try:
        cfg = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}
    except Exception:
        cfg = {}
    cfg = cfg if isinstance(cfg, dict) else {}
    m = cfg.get("model") if isinstance(cfg.get("model"), dict) else {}
    prov = PV.for_harness("hermes", model or os.environ.get("MH_MODEL")) or "key"
    base, key = PV.agent_endpoint(prov)         # the key endpoint, or the local relay when it needs more than Bearer
    p_, bare = PV.split(model or os.environ.get("MH_MODEL") or "")
    env = {HERMES_ENV["base_url"]: base, HERMES_ENV["default"]: PV.agent_model(model, prov),
           HERMES_ENV["api_key"]: key or "",
           # an Anthropic Messages endpoint (Hermes strips the /v1 itself), else chat completions
           HERMES_ENV["api_mode"]: "anthropic_messages" if prov == "key" and PV.key_wire() == "anthropic"
           else "chat_completions"}
    m.update({"provider": "custom", **{k: "${" + v + "}" for k, v in HERMES_ENV.items()}})
    m.pop("key_env", None)
    cfg["model"] = m
    tools = cfg.get("tools") if isinstance(cfg.get("tools"), dict) else {}
    ts = tools.get("tool_search") if isinstance(tools.get("tool_search"), dict) else {}
    ts["enabled"] = "off"                       # show Meshpool's office tools directly, not behind a search
    tools["tool_search"] = ts
    cfg["tools"] = tools
    sec = cfg.get("security") if isinstance(cfg.get("security"), dict) else {}
    sec["allow_lazy_installs"] = False          # no pip downloads at runtime; never write into the signed app
    cfg["security"] = sec
    au = cfg.get("auth") if isinstance(cfg.get("auth"), dict) else {}
    au["adopt_external_logins"] = False         # never borrow another app's sign-in: Hermes runs on the key above
    cfg["auth"] = au
    ap = cfg.get("approvals") if isinstance(cfg.get("approvals"), dict) else {}
    ap["mode"] = "manual"                       # every command comes to Meshpool, which applies the user's setting;
    cfg["approvals"] = ap                       # Hermes's own "smart" mode auto-approved deletes
    cp = cfg.get("compression") if isinstance(cfg.get("compression"), dict) else {}
    # Hermes compacts at half the model's window: 500k tokens on deepseek-v4.1-flash, so a DCF never compacted and
    # its context grew to 470k. Every call re-sent it (58-94M input tokens a DCF, 250-330 calls): about 4 s a call
    # here on a warm cache, many times that from a desktop (the owner, 0.0.35: "it took 3 hours"). Old tool output
    # is pruned without a model call past MH_HERMES_PRUNE_TOKENS, and the history compacts past
    # MH_HERMES_CONTEXT_TOKENS; files stay on disk, so the agent reads again what it needs.
    # MH_HERMES_CONTEXT_TOKENS: Hermes compacts its history past this many tokens (default 160000; 0 = Hermes's own)
    cp["threshold_tokens"] = _env_int("MH_HERMES_CONTEXT_TOKENS", 160000)
    # MH_HERMES_PRUNE_TOKENS: old tool output is pruned, without a model call, past this many (default 64000; 0 = off)
    cp["proactive_prune_tokens"] = _env_int("MH_HERMES_PRUNE_TOKENS", 64000)
    for k in ("threshold_tokens", "proactive_prune_tokens"):
        if not cp[k]:
            cp.pop(k)                              # 0: Hermes's own default
    cfg["compression"] = cp
    ag = cfg.get("agent") if isinstance(cfg.get("agent"), dict) else {}
    # Hermes tried a failed model call 3 times over about 8 s, then stopped the turn: one provider blip ("502:
    # Upstream did not respond") ended a deck and a DCF mid-way in the 0.0.36 gates. Only temporary errors (5xx,
    # 429, timeouts) are retried, with backoff 2, 4, 8 ... 60 s, so 8 tries wait about 3 to 4 minutes; a refused key
    # or budget still stops at once.
    # MH_HERMES_API_RETRIES: tries for a model call that fails with a temporary error (default 8; 0 = Hermes's own)
    ag["api_max_retries"] = _env_int("MH_HERMES_API_RETRIES", 8)
    if not ag["api_max_retries"]:
        ag.pop("api_max_retries")
    cfg["agent"] = ag
    db = cfg.get("database") if isinstance(cfg.get("database"), dict) else {}
    # Each chat runs its own Hermes process on the same state.db. In WAL mode one process closing retired the
    # write-ahead log the others still held, and Hermes then refused to open the database for every chat.
    db["journal_mode"] = "delete"
    cfg["database"] = db
    from meshpool_harness import fsio
    try:
        from meshpool_harness import skills as SK
        with fsio.file_lock(home / "skills"):              # two launches must not copy over each other
            SK.sync_to(home / "skills" / "meshpool")       # the user's Meshpool skills, for Hermes too
    except Exception as _e:
        swallowed(_e, "harnesses.__init__.prepare_hermes")
    text = yaml.safe_dump(cfg, sort_keys=False)
    with fsio.file_lock(p):
        try:
            same = p.read_text(encoding="utf-8") == text
        except OSError:
            same = False
        if not same:                                       # an unchanged file keeps its mtime: no re-read
            write_private(p, text)
    # Hermes keeps a "last known good" copy of config.yaml and skips the copy when the newest one matches.
    # Writing it here keeps Hermes off shutil.copy2 at startup (CopyFile2 is missing on some Windows
    # compatibility layers) and keeps the backup folder from filling with one copy per launch.
    try:
        b = home / "backups" / "config"
        b.mkdir(parents=True, exist_ok=True)
        olds = sorted((f for f in b.iterdir() if f.name.startswith("config.yaml.good.")), reverse=True)
        if not olds or olds[0].read_text(encoding="utf-8", errors="replace") != text:
            import time
            dst = b / f"config.yaml.good.{time.strftime('%Y%m%d-%H%M%S')}"
            write_private(dst, text)
            for stale in [dst, *olds][5:]:
                stale.unlink(missing_ok=True)
    except OSError:
        pass
    return env


def hermes_model(env: dict) -> dict:
    """The model section of Hermes's config.yaml as a Hermes started with env (prepare_hermes's result) reads it."""
    import re
    import yaml
    m = (yaml.safe_load((hermes_home() / "config.yaml").read_text(encoding="utf-8")) or {}).get("model") or {}
    return {k: re.sub(r"\$\{([^}]+)\}", lambda g: env.get(g.group(1), g.group(0)), v) if isinstance(v, str) else v
            for k, v in m.items()}


def folder() -> Path:
    return C.home() / "harnesses"


def ensure_defaults() -> None:
    """First run: copy the shipped manifests (Hermes) and the examples into the user's harness folder."""
    src = C.APP / "defaults" / "harnesses"
    dst = folder()
    if dst.exists() or not src.exists():
        return
    tmp = dst.with_name(dst.name + ".part")         # copy then rename, so a failed first run never leaves half a folder
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(src, tmp, copy_function=shutil.copyfile)
    tmp.rename(dst)


def _validate(d: dict) -> dict:
    if not isinstance(d, dict):
        raise ValueError("A harness file must be a JSON object.")
    for k in ("id", "name", "command"):
        if not isinstance(d.get(k), str) or not d[k].strip():
            raise ValueError(f"The harness file needs \"{k}\" (text).")
    if not re.fullmatch(ID_RE, d["id"]):
        raise ValueError("\"id\" may only use letters, numbers, dots, dashes and underscores.")
    if d["id"] in RESERVED:
        raise ValueError(f"\"{d['id']}\" is a built-in harness id. Pick another.")
    d.setdefault("type", "acp")
    if d["type"] != "acp":
        raise ValueError("Only ACP harnesses (\"type\": \"acp\") can be added.")
    d.setdefault("mode", "cowork")
    if d["mode"] not in MODES:
        raise ValueError("\"mode\" must be \"code\" or \"cowork\".")
    if not isinstance(d.get("args", []), list):
        raise ValueError("\"args\" must be a list.")
    return d


def _available(d: dict) -> bool:
    return bool(runner(d.get("command", "")))


# Agents installed on first use at a pinned version by a package runner: Codex and OpenCode with npx, OpenHands with
# uvx. The packaged app runs them with its own Node and uv only (bundled.py), never a system npx or uvx.
FIRST_USE = ("codex", "opencode", "openhands", "claude-agent")
# Agents left out of the packaged app on purpose. Claude Code ships since the Claude Code sign-in decision
# (docs/PROVIDERS.md): its adapter starts with the app's own npx, and the `claude` CLI is the one on the computer.
NOT_SHIPPED: tuple = ()


def runner(cmd: str) -> str | None:
    """The program that starts an agent: in the packaged app the bundled npx or uvx for those two (None when the
    install lacks it, never a system copy); elsewhere the command on PATH, or a path that exists."""
    from meshpool_harness import bundled
    name = Path(str(cmd or "")).name.lower()
    name = re.sub(r"\.(cmd|exe|bat)$", "", name)
    if name in ("npx", "uvx") and bundled.packaged():
        return bundled.bundled_npx() if name == "npx" else bundled.bundled_uvx()
    return shutil.which(cmd) or (cmd if cmd and Path(cmd).exists() else None)


def _builtin(hid: str) -> dict | None:
    return next((h for h in (CODEX, OPENCODE, OPENHANDS, CLAUDE_AGENT) if h["id"] == hid), None)


def unsupported(hid: str) -> str:
    """Why a built-in agent cannot run in this copy of meshpool, or "". In the packaged app: an agent installed on
    first use (Claude Code's adapter too) needs the app's own Node.js or uv, and one in NOT_SHIPPED is not offered."""
    from meshpool_harness import bundled
    from meshpool_harness import product
    if product.blocked_harness(hid):                # the teams profile never offers or installs it (product.py)
        return f"{(_builtin(hid) or {}).get('name', hid)} is not offered in this version of meshpool."
    if not bundled.packaged():
        return ""
    h = _builtin(hid)
    name = (h or {}).get("name", hid)
    if hid in NOT_SHIPPED:
        return f"{name} is not part of the meshpool app."
    if hid in FIRST_USE and h and not runner(h["command"]):
        what = "Node.js" if h["command"] == "npx" else "uv"
        return f"{name} needs the {what} that comes with meshpool, and this install is missing it. Reinstall meshpool."
    return ""


def auto_skip(hid: str) -> bool:
    """Auto never starts a download the user did not choose: in the packaged app Codex and OpenCode, installed on first
    use, are picked by hand only. The OpenHands engine is Auto's to start (it says so in the chat) once routing.json
    lets it (harness_router: "engines"). Claude Code is never Auto's pick, anywhere: it may run on the user's Claude
    plan, which only the user starts."""
    from meshpool_harness import bundled
    from meshpool_harness import product
    if hid == CLAUDE_AGENT["id"] or product.blocked_harness(hid):
        return True
    return hid in FIRST_USE and hid != "openhands" and bundled.packaged()


def _npx_agent(h: dict, available: bool | None = None, **extra) -> dict:
    """A built-in agent started by a package runner (Codex, OpenCode, OpenHands, Claude Code). One the app cannot run
    is listed as unavailable; Claude Code is also hidden in the packaged app."""
    if available is None:
        available = _available(h)
    why = unsupported(h["id"])
    row = dict(h, available=available and not why, builtin=True, **extra, **credentials(h["id"]))
    if why:
        row.update(unsupported=why, install="")
        if h["id"] in NOT_SHIPPED:
            row["hidden"] = True
    return row


def load_all() -> list[dict]:
    from meshpool_harness import providers as PV
    from meshpool_harness.harnesses import pi_rpc
    out = [dict(BUILTIN[0], available=True, builtin=True, **credentials("meshpool-code"))]
    if pi_rpc.available():
        out.append(dict(PI, available=True, builtin=True, **credentials("pi")))
    bh = _bundled_hermes()
    if bh:
        out.append(dict(bh, available=True, builtin=True, **credentials("hermes")))
    out += [dict(b, available=True, builtin=True, **credentials(b["id"])) for b in BUILTIN[1:]]
    from meshpool_harness import product
    if not product.blocked_harness(CODEX["id"]):   # the teams profile leaves out every agent installed on first use
        codex = _npx_agent(CODEX, signed_in=signed_in(CODEX["login"]))
        if not PV.chatgpt_shown():
            codex.pop("login", None)             # its ChatGPT sign-in is offered only when switched on (providers.signins_on)
        out.append(codex)
    out += [_npx_agent(h) for h in (OPENCODE, OPENHANDS) if not product.blocked_harness(h["id"])]
    if shutil.which("claude") and PV.signins_on() and not product.blocked_harness(CLAUDE_AGENT["id"]):
        out.append(_npx_agent(CLAUDE_AGENT, **claude_state()))   # Claude Code is installed, and its sign-in is on
    out.insert(0, dict(AUTO, available=True, builtin=True, **credentials("meshpool-auto")))
    if folder().exists():
        for p in sorted(folder().glob("*.json")):
            if p.stem in RESERVED:
                continue                   # an agent added from an example before it became built in, or one
                                           # Meshpool no longer has
            try:
                d = _validate(json.loads(p.read_text(encoding="utf-8")))
                out.append(dict(d, available=_available(d), builtin=False, file=str(p)))
            except (ValueError, TypeError, OSError) as e:
                out.append({"id": p.stem, "name": p.stem, "mode": "cowork", "type": "acp", "available": False,
                            "builtin": False, "error": str(e), "file": str(p)})
    return out


def examples() -> list[dict]:
    rows = []
    ex = folder() / "examples"
    if ex.exists():
        for p in sorted(ex.glob("*.json")):
            try:
                d = _validate(json.loads(p.read_text(encoding="utf-8")))
                if not (folder() / p.name).exists():
                    rows.append(dict(d, available=_available(d), file=str(p)))
            except (ValueError, TypeError, OSError):
                continue
    return rows


def signed_in(which: str) -> bool:
    """Whether a sign-in already exists on this computer: Codex's ChatGPT sign-in, or what Claude Code reports
    (`claude auth status --json`). Neither secret is ever read."""
    try:
        if which == "codex":
            from meshpool_harness.core import chatgpt as CG
            return bool(CG.signin_state()["ok"])      # a rejected or API-key sign-in is not a ready one
        if which == "claude":
            from meshpool_harness.core import claude_signin as CS
            return bool(CS.status()["ok"])
    except Exception:  # noqa: BLE001
        return False
    return False


def claude_state() -> dict:
    """The Claude Code agent row's readiness, from the CLI (core/claude_signin.py): ready, runs_on, setup, the sign-in
    the CLI reports, and the session names its process must not inherit. default_for() honours `ready`."""
    from meshpool_harness.core import claude_signin as CS
    out = {"env_unset": sorted({*CS.SESSION_VARS, *CS.session_vars(), *CLAUDE_ENV_UNSET}),
           "signed_in": False, "auth_method": "", "account": None, "claude_plan": None, "runs_on": "",
           "env_credential": CS.env_credential()}
    v = CS.version()
    if not CS.version_ok(v):
        out.update(ready=False, setup=(f"Claude Code {v} is older than {CS.min_version()}. Update it (claude update), "
                                       "then sign in." if v else "Claude Code did not report its version. Run "
                                       "`claude --version` in a terminal to check it."), version_ok=False)
        return out
    st = CS.status()
    out.update(ready=st["ok"], version_ok=True, auth_method=st["method"], runs_on=CS.runs_on(st) if st["ok"] else "",
               signed_in=st["ok"] and st["method"] == "claude.ai", account=st["email"] if st["ok"] else None,
               claude_plan=st["plan"] if st["ok"] else None)
    if not st["ok"]:
        out["setup"] = "Sign in with Claude: Settings, Account and models."
        out["setup_reason"] = st["reason"]
    run = login_progress("claude")
    if run:
        out["signin"] = run
    return out


def npx() -> str:
    return runner("npx") or "npx"             # the packaged app: its own Node's npx


LOGIN_TIMEOUT_S = 600                     # an abandoned sign-in (ChatGPT or Claude) is stopped after this long
_LOGIN: dict = {"proc": None, "which": ""}  # the sign-in this process started: `npx codex login` or `claude auth login`
# What the running Claude sign-in printed that Meshpool shows: Anthropic's sign-in link (when no browser opened) and
# whether the CLI could not save the login. Kept in memory only, never written or logged.
_CLAUDE_RUN: dict = {"url": "", "failed": False, "done": False}
LOGIN_NAMES = {"codex": "ChatGPT", "claude": "Claude"}
_LOGIN_LOCK = threading.Lock()
_LOGIN_ATEXIT = [False]


def _login_file() -> Path:
    return C.home() / "codex-login.json"


def _pid_alive(pid: int) -> bool:
    """Whether a process with this pid is running (a zombie is not)."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        import subprocess
        try:
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace",
                                 timeout=10, creationflags=0x08000000).stdout
        except Exception:  # noqa: BLE001
            return False
        return str(pid) in out
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            return f.read().rsplit(b")", 1)[1].split()[0] != b"Z"
    except (OSError, IndexError):
        return True


def _kill_tree(proc) -> None:
    """Stop a sign-in and everything it started (npx -> node -> codex): SIGTERM to its group (it is its own group
    leader, start_new_session), 2 s grace, then SIGKILL; taskkill /T on Windows."""
    from meshpool_harness import proctree
    proctree.kill_tree(proc, grace=2)


def _clear_login(proc) -> None:
    """Forget this sign-in: the state and its pid file (only if the file is still ours)."""
    from meshpool_harness import fsio
    with _LOGIN_LOCK:
        if _LOGIN["proc"] is proc:
            if _LOGIN.get("which") == "claude":
                _CLAUDE_RUN["done"] = True
                from meshpool_harness.core import claude_signin as CS
                CS.clear_cache()               # signed in (or not): the next status asks the CLI again
            _LOGIN["proc"] = None
    try:
        with fsio.file_lock(_login_file(), timeout=5):
            rec = fsio.read_json(_login_file(), None)
            if isinstance(rec, dict) and rec.get("pid") == proc.pid:
                _login_file().unlink(missing_ok=True)
    except (TimeoutError, OSError, ValueError, fsio.CorruptFile):
        pass


def _login_watchdog(proc) -> None:
    """Wait for the sign-in; stop it after LOGIN_TIMEOUT_S; either way clear the state when it is over."""
    import subprocess
    try:
        proc.wait(timeout=LOGIN_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "harnesses.__init__._login_watchdog")
    _clear_login(proc)


def stop_login() -> None:
    """Stop the sign-in this app started (ChatGPT or Claude), with its whole process tree. Called when the app
    quits."""
    with _LOGIN_LOCK:
        proc, _LOGIN["proc"] = _LOGIN["proc"], None
    if proc is None:
        return
    if proc.poll() is None:
        _kill_tree(proc)
    _clear_login(proc)


def _cmdline(pid: int) -> str:
    """The command line of a running process, or "" (Linux and macOS; Windows is not asked)."""
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read().replace(b"\0", b" ").decode("utf-8", "replace")
    except OSError:
        pass
    if os.name == "nt" or not shutil.which("ps"):
        return ""
    import subprocess
    try:
        return subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              timeout=5).stdout
    except Exception:  # noqa: BLE001
        return ""


def reap_stale_login() -> bool:
    """Stop a ChatGPT sign-in left by a meshpool that is gone (killed, or crashed before it could stop it): it held the
    sign-in port and ran for good (seen 16 minutes after the user had picked another option). Only a process whose
    command line is still Codex's login, and only when the app that started it is no longer running. True when one
    was stopped. One small file read when there is nothing to do."""
    from meshpool_harness import fsio
    import signal
    try:
        rec = fsio.read_json(_login_file(), None)
    except (fsio.CorruptFile, OSError, ValueError):
        return False
    if not isinstance(rec, dict):
        return False
    pid, owner = rec.get("pid"), rec.get("owner")
    if owner == os.getpid() or (isinstance(owner, int) and owner > 0 and _pid_alive(owner)):
        return False
    if not (isinstance(owner, int) and owner > 0):
        # no owner on the record: an older meshpool may still be running this sign-in. Only one past the timeout is stale.
        import time
        try:
            started = float(rec.get("started") or 0)
        except (TypeError, ValueError):
            started = 0.0
        if time.time() - started <= LOGIN_TIMEOUT_S:
            return False
    if not _pid_alive(pid):
        _login_file().unlink(missing_ok=True)
        return False
    cl = _cmdline(pid)
    tool = "claude" if rec.get("which") == "claude" else "codex"     # an older record names no tool: Codex's
    if tool not in cl or "login" not in cl:
        return False                                  # the pid now belongs to something else: leave it alone
    for sig in (signal.SIGTERM, getattr(signal, "SIGKILL", signal.SIGTERM)):
        try:
            os.killpg(pid, sig) if os.name != "nt" else os.kill(pid, sig)
        except (ProcessLookupError, PermissionError, OSError):
            break
        import time
        end = time.monotonic() + 2
        while time.monotonic() < end and _pid_alive(pid):
            time.sleep(0.05)
        if not _pid_alive(pid):
            break
    _login_file().unlink(missing_ok=True)
    return True


def _login_running() -> bool:
    """A sign-in is open: started by this process, or by another Meshpool (its pid file names a live process)."""
    from meshpool_harness import fsio
    proc = _LOGIN["proc"]
    if proc is not None and proc.poll() is None:
        return True
    reap_stale_login()                            # one an app that is gone left behind does not count
    try:
        rec = fsio.read_json(_login_file(), None)
    except fsio.CorruptFile:                      # a damaged record names no sign-in
        return False
    # A record older than the timeout is stale even if its pid now belongs to an unrelated process.
    import time
    fresh = isinstance(rec, dict) and time.time() - float(rec.get("started") or 0) < LOGIN_TIMEOUT_S + 60
    return fresh and _pid_alive(rec.get("pid"))


def _running_which() -> str:
    """Which sign-in the open one is ("codex" or "claude"), from this process or the pid file another one wrote."""
    from meshpool_harness import fsio
    proc = _LOGIN["proc"]
    if proc is not None and proc.poll() is None:
        return _LOGIN.get("which") or "codex"
    try:
        rec = fsio.read_json(_login_file(), None)
    except (fsio.CorruptFile, OSError, ValueError):
        return "codex"
    return (rec.get("which") if isinstance(rec, dict) else "") or "codex"


def _start_login(which: str, cmd: list, capture: bool) -> dict | tuple:
    """Start one sign-in command in its own process group, recorded in the shared pid file, with the 600 s watchdog.
    One at a time across every kind and every Meshpool: a second click finds the first one running. Returns the
    "already" answer (a dict) or (proc,) when this call started it."""
    import subprocess
    import time
    from meshpool_harness import fsio
    if os.name != "nt" and shutil.which("timeout"):
        # a time limit the sign-in keeps even if this app is killed and its watchdog with it
        cmd = ["timeout", "-k", "10", str(LOGIN_TIMEOUT_S), *cmd]
    try:
        with _LOGIN_LOCK, fsio.file_lock(_login_file(), timeout=10):
            if _login_running():
                other = _running_which()
                name = LOGIN_NAMES.get(other, "")
                return {"ok": True, "already": True, "which": other,
                        "message": (f"The {name} sign-in is already open in your browser. Finish it there, or wait "
                                    "a moment and try again.") if other == which else
                                   (f"A {name} sign-in is still open. Finish or close it first, then try again.")}
            flags = {"creationflags": 0x08000000 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
            env = None
            if which == "claude":
                from meshpool_harness.core import claude_signin as CS
                env = CS.clean_env()
            out = subprocess.PIPE if capture else subprocess.DEVNULL
            try:
                proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT if capture else subprocess.DEVNULL,
                                        stdin=subprocess.DEVNULL, env=env, **flags)
            except OSError as e:
                raise ValueError(f"Could not start the sign-in: {e}")
            _LOGIN["proc"], _LOGIN["which"] = proc, which
            if which == "claude":
                _CLAUDE_RUN.update(url="", failed=False, done=False)
            fsio.atomic_write_json(_login_file(), {"pid": proc.pid, "started": time.time(), "owner": os.getpid(),
                                                   "which": which})
    except TimeoutError:
        raise ValueError("Another sign-in is starting. Try again in a moment.")
    if capture:
        threading.Thread(target=_watch_claude_login, args=(proc,), daemon=True).start()
    threading.Thread(target=_login_watchdog, args=(proc,), daemon=True).start()
    if not _LOGIN_ATEXIT[0]:
        import atexit
        _LOGIN_ATEXIT[0] = True
        atexit.register(stop_login)
    return (proc,)


def _watch_claude_login(proc) -> None:
    """Read what `claude auth login` prints, for two things only: Anthropic's sign-in link (shown when no browser
    opened) and the "couldn't save your login" failure. Nothing it prints is stored or logged, and nothing is ever
    typed into it: a code Anthropic's page shows goes to the CLI, never through Meshpool."""
    from meshpool_harness.core import claude_signin as CS
    try:
        for raw in proc.stdout:
            line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
            if CS.LOGIN_FAILED.search(line):
                _CLAUDE_RUN["failed"] = True
            m = CS.LOGIN_URL.search(line)
            if m and not _CLAUDE_RUN["url"]:
                _CLAUDE_RUN["url"] = m.group(0)
    except (OSError, ValueError):
        pass


def login_progress(which: str) -> dict:
    """The Claude sign-in this process started, for the agent row: {running, url, failed}. {} when there is none."""
    if which != "claude" or (_LOGIN.get("which") != "claude" and not _CLAUDE_RUN["done"]):
        return {}
    proc = _LOGIN["proc"]
    running = bool(proc is not None and proc.poll() is None and _LOGIN.get("which") == "claude")
    if not running and not _CLAUDE_RUN["failed"]:
        return {}
    out = {"running": running, "failed": bool(_CLAUDE_RUN["failed"])}
    if running and _CLAUDE_RUN["url"]:
        out["url"] = _CLAUDE_RUN["url"]
    if _CLAUDE_RUN["failed"]:
        out["message"] = ("Claude Code could not save your login on this computer. Run `claude auth login` in a "
                          "terminal to see why.")
    return out


def login(which: str) -> dict:
    """Start an official sign-in. "codex": the ChatGPT sign-in (Codex's own login), which opens the browser by itself.
    "claude": Claude Code's own `claude auth login --claudeai`, on Anthropic's page. One at a time: a second click (or
    a second Meshpool) finds it running instead of fighting it for the sign-in port."""
    if which == "codex" and unsupported("codex"):      # the app's own Node.js is missing from this install
        raise ValueError("Signing in with ChatGPT needs Codex. " + unsupported("codex") + " Or use the meshpool API "
                         "key or another API key.")
    if which == "codex":
        if not runner("npx"):
            raise ValueError("Signing in with ChatGPT needs Node.js (npx), which was not found. Install Node.js, or use "
                             "an API key instead.")
        got = _start_login("codex", [npx(), "-y", CODEX_CLI, "login"], capture=False)
        if isinstance(got, dict):
            return got
        return {"ok": True, "message": "Your browser opens for the ChatGPT sign-in. Come back here when it says you "
                                       "are signed in."}
    if which == "claude":
        from meshpool_harness import product
        if product.blocked_harness(CLAUDE_AGENT["id"]):
            raise ValueError(unsupported(CLAUDE_AGENT["id"]))
        return _claude_login()
    raise ValueError("Unknown sign-in.")


def _claude_login() -> dict:
    import time
    from meshpool_harness.core import claude_signin as CS
    # One user, one computer: the app's server answers on 127.0.0.1 only, with the per-launch key (ui/server.py),
    # so this is never offered to another person or another machine.
    exe = CS.executable()
    if not exe:
        raise ValueError("Signing in with Claude needs Claude Code on this computer (the `claude` command). Install it "
                         "from Anthropic, or use an API key.")
    v = CS.version(exe)
    if not CS.version_ok(v):
        raise ValueError(f"Claude Code {v or '(unknown version)'} is older than {CS.min_version()}. Update it (claude "
                         "update), then sign in.")
    got = _start_login("claude", CS.login_argv(exe), capture=True)
    if isinstance(got, dict):
        return got
    end = time.monotonic() + 2                    # the link, when the CLI prints it at once (no browser here)
    while time.monotonic() < end and not _CLAUDE_RUN["url"] and got[0].poll() is None:
        time.sleep(0.05)
    out = {"ok": True, "message": "Anthropic's sign-in page opens in your browser. Sign in with your Claude account "
                                  "there; come back here when it says you are signed in."}
    if _CLAUDE_RUN["url"]:
        out["url"] = _CLAUDE_RUN["url"]
        out["message"] += " If no browser opened, open the link shown."
    return out


def logout(which: str) -> dict:
    """Sign out of an official sign-in. Only Claude Code's is offered here (`claude auth logout`, 30 s)."""
    if which != "claude":
        raise ValueError("Unknown sign-out.")
    from meshpool_harness.core import claude_signin as CS
    if _LOGIN.get("which") == "claude":
        stop_login()                              # a sign-in still open ends first
    return CS.logout()


def get(hid: str, model: str | None = None) -> dict:
    """A harness, with the credentials for the thread's model when one is given."""
    hid = retired(hid) or hid
    from meshpool_harness import product
    if product.blocked_harness(hid):                # never started, so never installed (teams profile)
        raise ValueError(unsupported(hid))
    for d in load_all():
        if d["id"] == hid:
            if d.get("error"):
                raise ValueError(f"{d['name']}: {d['error']}")
            if model and d.get("providers"):
                d = {k: v for k, v in d.items() if k not in ("env", "env_unset", "prepare", "auth", "plan", "setup")}
                cred = credentials(hid, model)
                # The harness's own environment (bundled Hermes: PYTHONPATH, HERMES_HOME ...) plus the provider's.
                env = {**(_manifest_env(hid)), **(cred.get("env") or {})}
                d.update(cred)
                if env:
                    d["env"] = env
            return d
    raise KeyError(hid)


def _manifest_env(hid: str) -> dict:
    """The environment a built-in harness itself needs, apart from any provider's credentials."""
    if hid == "hermes":
        return dict((_bundled_hermes() or {}).get("env") or {})
    h = next((h for h in (*BUILTIN, PI, AUTO, CODEX, OPENCODE, OPENHANDS, CLAUDE_AGENT) if h["id"] == hid), None)
    return dict((h or {}).get("env") or {})


def default_for(mode: str) -> str:
    want = (os.environ.get(f"MH_HARNESS_{mode.upper()}") or C.read().get(f"MH_HARNESS_{mode.upper()}") or "").strip()
    want = retired(want) or want
    rows = {d["id"]: d for d in load_all()}

    def usable(hid: str) -> bool:
        d = rows.get(hid) or {}
        return bool(d.get("available") and not d.get("error") and d.get("ready", True))
    if want and usable(want):
        return want
    # Meshpool's own harnesses are the defaults: they passed every task in the practical check (13 Nov 2026) and
    # need nothing else installed. Hermes and the others stay one click away in the harness picker.
    return builtin_for(mode)


def builtin_for(mode: str) -> str:
    """The mode's own agent: the one place that names it (Auto's way back and default_for read it)."""
    return "meshpool-code" if mode == "code" else "meshpool-work"


def own_for(mode: str) -> str:
    """The agent a chat in this mode goes back to from an Auto pick: the user's default, or the mode's own agent when
    that default is Auto itself."""
    hid = default_for(mode)
    return builtin_for(mode) if hid == AUTO["id"] else hid


def add(text: str) -> dict:
    try:
        d = _validate(json.loads(text))
    except json.JSONDecodeError as e:
        raise ValueError(f"That file is not valid JSON: {e}")
    folder().mkdir(parents=True, exist_ok=True)
    p = folder() / f"{d['id']}.json"
    p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    return dict(d, available=_available(d), builtin=False, file=str(p))


def _check_id(hid: str) -> str:
    if not isinstance(hid, str) or not re.fullmatch(ID_RE, hid):
        raise KeyError(hid)
    return hid


def add_example(hid: str) -> dict:
    _check_id(hid)
    p = folder() / "examples" / f"{hid}.json"
    if not p.exists():
        raise KeyError(hid)
    return add(p.read_text(encoding="utf-8"))


def remove(hid: str) -> None:
    if hid in RESERVED:
        raise ValueError("Built-in harnesses cannot be removed.")
    _check_id(hid)
    p = folder() / f"{hid}.json"
    if not p.exists():
        raise KeyError(hid)
    p.unlink()


# ---------- providers: what the models run on -----------------------------------------------------------------------
# A harness is which agent runs; a provider is where its models run (providers.py). The model picker chooses the
# provider per thread; sign-up chooses the default one (MH_PROVIDER):
#   meshpool  the Meshpool key                  custom   another OpenAI-compatible key and URL
#   chatgpt   the user's ChatGPT sign-in
PROVIDER_NAMES = {"meshpool": "meshpool API key", "custom": "Another API key", "chatgpt": "ChatGPT subscription"}
LOGINS = {"chatgpt": "codex"}   # provider -> the official sign-in it uses
SIGNIN_PROVIDERS = tuple(LOGINS)


def provider() -> str:
    p = (C.read().get("MH_PROVIDER") or os.environ.get("MH_PROVIDER") or "meshpool").strip() or "meshpool"
    return p if p in PROVIDER_NAMES else "meshpool"


def api_key() -> str:
    from meshpool_harness import providers as PV
    return PV.key()


def base_url() -> str:
    from meshpool_harness import providers as PV
    return PV.key_base()


def env_keys(env: dict) -> tuple[str, ...]:
    """The keys and passwords among these settings: a name that says so and a value that is no plain word, path or web address."""
    from meshpool_harness import config as C
    return tuple(v for k, v in env.items() if isinstance(v, str) and len(v) >= 8 and C.is_secret_name(k)
                 and (len(v) >= 16 or re.search(r"[^\w-]|\d", v)) and not re.match(r"https?://", v)
                 and not (os.path.isabs(v) and ("." in os.path.basename(v) or os.path.exists(v))))


def error_keys(harness: dict | None, agent=None) -> tuple[str, ...]:
    """Keys from the process environment or current launch settings, without starting a process or relay."""
    keys = set()
    with contextlib.suppress(Exception):      # an unreadable setting must not hide the error
        m = harness or {}
        if m.get("type") not in ("acp", "pi"):
            return ()
        pi, prepare = m.get("type") == "pi", m.get("prepare")
        if isinstance(m.get("auth"), dict):               # what an own sign-in of the agent is given
            from meshpool_harness import config as C
            keys.update(v for k, v in m["auth"].items() if k != "methodId" and isinstance(v, str)
                        and (C.is_secret_name(k) or re.search(r"[^\w-]|\d", v)))       # a user name can be a plain word
        started = getattr(agent, "_started_keys", None)
        if started is None:
            env = {**os.environ, **(m.get("env") or {})}
            for name in m.get("env_unset") or ():
                env.pop(name, None)
            keys.update(env_keys(env))
            if pi or prepare in ("hermes", "opencode", "openhands"):
                from meshpool_harness.core import chatgpt_relay, key_relay
                keys.add(key_relay._STATE["token"])
                if prepare != "opencode":
                    keys.add(chatgpt_relay._STATE["token"])
        else:
            keys.update(started)
        if pi or m.get("provider") == "key" or prepare in ("hermes", "opencode", "openhands"):
            from meshpool_harness import providers as PV
            keys.add(PV.key())
    return tuple(sorted((k for k in keys if isinstance(k, str) and len(k) >= 8), key=len, reverse=True))


def hide_keys(text, harness: dict | None, agent=None, n: int | None = None) -> str:
    """`text` of an outside engine, or its first `n` letters, without the keys it works with."""
    from meshpool_harness.core.endpoint import shown
    text = str(text)
    return shown(text, len(text) if n is None else n, *error_keys(harness, agent))


def _launch(hid: str, prov: str | None) -> dict:
    """How a harness process starts on a provider: env, config to write, how Meshpool picks its models."""
    from meshpool_harness import providers as PV
    if hid == "codex":
        if prov == "key":
            return {"prepare": "codex", "models": "meshpool",
                    "env": {"CODEX_HOME": str(codex_home()), "MESHPOOL_API_KEY": PV.key()},
                    "env_unset": ["OPENAI_API_KEY", "OPENAI_BASE_URL"]}
        return {"models": "harness", "env": {"CODEX_HOME": str(user_codex_home())},
                "env_unset": ["OPENAI_API_KEY", "OPENAI_BASE_URL"]}
    if hid == "hermes":
        return {"prepare": "hermes"}
    if hid == "opencode":
        return {"prepare": "opencode", "env": {"OPENCODE_CONFIG": str(opencode_home() / "opencode.json"),
                                               "MESHPOOL_API_KEY": PV.agent_endpoint("key")[1]},
                "env_unset": ["OPENAI_API_KEY", "OPENAI_BASE_URL"]}
    if hid == "openhands":                     # prepare_openhands gives the endpoint, key and model per chat
        return {"prepare": "openhands", "env_unset": ["OPENAI_BASE_URL", "OPENAI_API_BASE", "ANTHROPIC_BASE_URL",
                                                      "LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"]}
    return {}


def credentials(hid: str, model: str | None = None) -> dict:
    """What a built-in harness runs on: {providers, provider, ready, runs_on, setup} for the pickers, plus the
    environment and config its process starts with. model: the thread's model, whose provider wins when the
    harness can use it."""
    from meshpool_harness import providers as PV
    sup = PV.SUPPORTS.get(hid)
    if sup is None:
        return {}
    prov = PV.for_harness(hid, model)
    out = {"providers": sup, "provider": prov, "ready": prov is not None,
           "runs_on": PV.name(prov) if prov else ""}
    if prov == "chatgpt":
        out["plan"] = prov                      # a subscription: Auto uses it only when it is the chosen provider
    if prov is None:
        out["setup"] = PV.setup(sup[0])
    out.update(_launch(hid, prov))
    return out


def provider_values(which: str) -> dict:
    """What choosing a provider writes to the settings: the provider, the default agents and a model that fits it."""
    if which not in PROVIDER_NAMES:
        raise ValueError(f"Unknown provider: {which}")
    vals = {"MH_PROVIDER": which, "MH_HARNESS_CODE": "", "MH_HARNESS_COWORK": ""}
    cur = (C.read().get("MH_MODEL") or "").strip()
    if which == "chatgpt":
        from meshpool_harness.core import chatgpt as CG
        if not cur.startswith("chatgpt:"):
            vals["MH_MODEL"] = "chatgpt:" + CG.default_model()
    elif which in ("meshpool", "custom") and cur.startswith("chatgpt:"):
        vals["MH_MODEL"] = ""                   # back to the key endpoint's default model
    return vals


def apply_env(vals: dict) -> None:
    """Mirror settings just written into this process."""
    for k, v in vals.items():
        if v:
            os.environ[k] = v
        elif k != "MH_PROVIDER":
            os.environ.pop(k, None)


def use_provider(which: str) -> None:
    """Save the provider chosen at sign-up and pick the defaults from it: its models become the default model, and
    Meshpool Code and Work stay the default agents."""
    vals = provider_values(which)
    C.write(vals)
    apply_env(vals)


def ready() -> bool:
    """Whether Meshpool has something to run on: an API key, or a signed-in subscription chosen as the provider."""
    from meshpool_harness import providers as PV
    if provider() == "chatgpt":
        return signed_in(LOGINS["chatgpt"])
    return PV.ready("key")
