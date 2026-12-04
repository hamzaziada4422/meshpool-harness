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
