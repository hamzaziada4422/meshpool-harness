"""The no-internet switch, enforced here and in the agent, not only hidden in the UI.

Three things turn it on, and any one is enough:
  * Settings, Capabilities, "Use the internet" off (MH_INTERNET=0 in meshpool.config): every chat.
  * "No internet for this chat" in the message box menu (``no_internet`` in the chat's meta.json).
  * "No internet in this project" (a project setting that new chats inherit; the chat's own flag is set at creation).

What it takes away: web search, reading web pages from a link, browser use, and every connected app or tool server that
reaches the internet. What stays: meshpool's own tools that run on this computer (files, office tools, memory, the
calculator). The model still runs on meshpool.ai: that is where the message itself goes.

The enforcement points: ``agent/core.py`` (the tool list and a refusal when a model asks anyway), ``agent/mcp.py``
(servers that reach the internet are not started or called), ``web.py`` and the research engines (``require()``), and
``harnesses/`` (agents meshpool does not run itself are not started).
"""
from __future__ import annotations

import os
import re

# The agent's own tools that reach the internet.
WEB_TOOLS = frozenset({"web_search", "web_research", "fetch_url", "web_fetch"})
# Meshpool's own tool servers that reach the internet (module names, see agent/mcp._builtin).
ONLINE_BUILTIN = frozenset({"web_mcp_server", "browser_mcp_server"})

MESSAGE = ("The internet is off for this chat, so meshpool did not do that. To use it, turn on the internet for this "
           "chat or in Settings, then ask again.")
HARNESS_MESSAGE = ("The internet is off, and {name} cannot be kept offline. Turn the internet on, or use one of "
                   "meshpool's own agents, which can.")


class NoInternet(OSError):
    """Raised where something would reach the internet while it is off. An OSError, so the code around a download
    that already copes with a network failure carries on without the page."""


def _config_values(raw: bytes) -> dict:
    from meshpool_harness import config as C
    try:
        return C._parse(raw.decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001
        return {}


def global_off() -> bool:
    """"Use the internet" is off in Settings. Read from the settings file each time (a tool server is a separate
    process whose environment was set when it started); an environment value wins."""
    v = os.environ.get("MH_INTERNET")
    if v is None:
        try:
            from meshpool_harness import config as C
            from meshpool_harness import fsio
            v = (fsio.parse_cached(C.config_path(), _config_values, "mh-internet", {}) or {}).get("MH_INTERNET")
        except Exception:  # noqa: BLE001
            v = None
    return str(v or "1").strip().lower() in ("0", "off", "false", "no")


def blocked() -> bool:
    """Is the internet off for work running in this process (the settings switch, or a job started for a chat that
    has it off, which gets MH_NO_INTERNET=1)?"""
    return os.environ.get("MH_NO_INTERNET") == "1" or global_off()


def chat_flag(chat_id: str) -> bool:
    """The chat's own "No internet for this chat" flag, from its saved meta."""
    cid = str(chat_id or "")
    if not cid or not cid.replace("-", "").replace("_", "").isalnum():
        return False
    try:
        import json

        from meshpool_harness import config as C
        p = C.runs_dir() / "sessions" / cid / "meta.json"
        return bool(json.loads(p.read_text(encoding="utf-8")).get("no_internet"))
    except (OSError, ValueError, AttributeError):
        return False


def blocked_for(chat_id: str = "") -> bool:
    return global_off() or chat_flag(chat_id)


def require() -> None:
    """Call before reaching the internet; raises NoInternet while it is off."""
    if blocked():
        raise NoInternet(MESSAGE)


def web_tool(name: str, online_names=()) -> bool:
    """Is this tool one that reaches the internet: the agent's own web tools, meshpool's web and browser servers
    (their tool names start mcp__meshpool_web__ and mcp__browser__ or are listed in online_names)."""
    n = str(name or "").replace("-", "_")
    if n in WEB_TOOLS or n.startswith(("mcp__meshpool_web__", "mcp__browser__", "mcp__meshpool_browser__")):
        return True
    return name in online_names or n in online_names


def online_spec(spec) -> bool:
    """Does this tool server reach the internet? A server at an address (a connected app) does; meshpool's web and
    browser servers do; its other built-in servers run on this computer and do not. A server the user added that runs
    a command is counted as online, because meshpool cannot tell what it contacts (it can be marked "local": true in
    its entry)."""
    if not isinstance(spec, dict):
        return True
    if spec.get("url") or spec.get("connector") or str(spec.get("type") or "").lower() in ("http", "sse", "streamable-http"):
        return True
    from meshpool_harness.agent import mcp as M
    mod = M._builtin(spec)
    if mod:
        return mod in ONLINE_BUILTIN
    return not spec.get("local")


def harness_refusal(harness: dict) -> str:
    """The plain message for an agent meshpool does not run itself (Codex, OpenCode, Hermes, Pi and the other ACP
    agents bring their own web tools and shells that meshpool cannot switch off), "" for meshpool's own agents."""
    if not isinstance(harness, dict) or harness.get("type") not in ("acp", "pi"):
        return ""
    return HARNESS_MESSAGE.format(name=harness.get("name") or "That agent")


# Where the system cannot take a command off the network (Windows, a Linux without user namespaces), two weaker
# guards: programs are pointed at a proxy that does not exist, and a command that plainly goes online is not run.
_DEAD_PROXY = "http://127.0.0.1:9"


def deny_env(env: dict) -> dict:
    """Point the usual download routes at a closed port: curl, wget, git, pip, npm, Python, PowerShell 7 and most
    other tools read these. Local addresses stay reachable."""
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "FTP_PROXY", "http_proxy", "https_proxy", "all_proxy",
              "ftp_proxy", "npm_config_proxy", "npm_config_https_proxy"):
        env[k] = _DEAD_PROXY
    env["NO_PROXY"] = env["no_proxy"] = "localhost,127.0.0.1,::1"
    env["npm_config_offline"] = "true"
    env["PIP_NO_INDEX"] = "1"
    env["MH_NO_INTERNET"] = "1"
    return env


_NET_PROGS = re.compile(
    r"(?:^|[\s;&|(`'\"])(?:[\w./\\:-]*[/\\])?(curl|wget|aria2c|invoke-webrequest|invoke-restmethod|iwr|irm|"
    r"start-bitstransfer|bitsadmin|ssh|scp|sftp|ftp|tftp|telnet|nc|ncat|netcat|socat|ping|nslookup|dig|"
    r"test-netconnection|test-connection)(?:\.exe)?(?=$|[\s;&|)`'\"])", re.I)
_NET_SUBCMDS = re.compile(
    r"\bgit\s+(?:clone|fetch|pull|push|ls-remote|remote\s+update|submodule\s+update)\b|"
    r"\b(?:pip3?|python3?\s+-m\s+pip|uv\s+pip|conda|mamba)\s+install\b|\buv\s+(?:add|sync)\b|"
    r"\b(?:npm|pnpm|yarn|bun)\s+(?:install|i|ci|add|update|upgrade)\b|\bnpx\s|\b(?:winget|choco|scoop|brew|apt|apt-get)\s+install\b|"
    r"\bdocker\s+(?:pull|push|login)\b|\bNet\.WebClient\b|\bHttpClient\b|\bDownloadString\b|\bDownloadFile\b|"
    r"\burlopen\b|\brequests\.(?:get|post|put|head)\b|\bhttpx\.|\bsocket\.(?:create_connection|socket)\b|"
    r"\bhttps?://(?!(?:localhost|127\.0\.0\.1|\[::1\])(?:[:/]|$))", re.I)


def screen(command: str) -> str:
    """The plain refusal for a command that plainly goes online, "" for one that does not seem to. Only used where
    the system cannot take commands off the network, so it is a guess: it reads the command, not what it does."""
    text = str(command or "")
    m = _NET_PROGS.search(text)
    what = m.group(1) if m else ""
    if not what:
        m = _NET_SUBCMDS.search(text)
        what = " ".join(m.group(0).split())[:40] if m else ""
    if not what:
        return ""
    return (f"[meshpool] The internet is off for this chat, and this computer cannot cut a command off the network, "
            f"so meshpool did not run this command ({what} goes online). Turn the internet on to run it.")
