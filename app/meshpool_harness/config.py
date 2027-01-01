"""Settings file (meshpool.config) and local tool discovery.

The config file is plain KEY=VALUE lines. Values already set in the shell environment win, so a one-off
`MH_MODEL=... meshpool run ...` still works. The file path comes from MESHPOOL_CONFIG, else the folder above the app.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path


def ui_lang() -> str:
    """The interface is in English for everyone since 0.0.54 (the owner, 25 December 2026): a choice of Arabic saved by an older version counts for nothing.
    The Arabic strings and the right-to-left page are parked, not offered: only the test suite's MH_TEST_UI_LANG=ar draws them.
    The language of an answer or a file is another matter: that follows the person's request (replytext.language_note)."""
    return "ar" if os.environ.get("MH_TEST_UI_LANG") == "ar" else "en"


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


APP = Path(__file__).resolve().parents[1]

# What each access mode does, in one place: the web app (ui/app.js MODES), the terminal (first-run choice, /status)
# and the settings help read these words, so the two surfaces never say different things. A test keeps app.js equal.
MODE_INFO = {
    "ask": ("Ask", "Works in this folder on its own where the computer can sandbox commands (Undo keeps every change); "
                   "without a sandbox it asks first. Always asks before deleting, using the internet, installing "
                   "software or going outside the folder."),
    "edits": ("Accept edits", "File edits in this folder and local git commits never ask, sandbox or not. Commands "
                              "follow the same rules as Ask."),
    "auto": ("Full access", "Works on its own until the task is done. It stops only to ask you a question, or before "
                            "deleting something Undo and git cannot bring back."),
    "skip": ("Skip permissions", "Dangerous. Never asks before commands, edits, installs, the internet or paths "
                                 "outside the folder. Asks once only before real destruction: deleting a database, "
                                 "rm -rf outside the folder, force pushes to shared branches, losing uncommitted work, "
                                 "formatting a disk or deleting cloud resources, and before a file or something private "
                                 "it read goes to another computer."),
    "bypass": ("Bypass permissions", "Extremely dangerous. Never asks permission, not even before real destruction: "
                                     "deleting a database, rm -rf anywhere, force pushes, losing uncommitted work, "
                                     "formatting a disk or deleting cloud resources all run without a question. Only "
                                     "your own never-allow rules still stop it."),
}
# The short warning the chat's mode picker shows under "Skip permissions" (ui/app.js MODES has the same words).
SKIP_WARNING = "Dangerous: never asks, except before real destruction and before something private leaves this computer."
# ... and under "Bypass permissions" (ui/app.js MODES has the same words).
BYPASS_WARNING = "Extremely dangerous: never asks permission, not even before deleting databases or wiping files."
# Modes in which ordinary steps never ask: Full access, Skip permissions and Bypass permissions.
FULL_MODES = ("auto", "skip", "bypass")
# Modes in which nothing ordinary asks at all; Bypass permissions also drops the stop before real destruction.
SKIP_MODES = ("skip", "bypass")
# The same three modes in one short line each, for the terminal's footer ("Ask: runs in this folder, asks before risky
# steps"). The names are MODE_INFO's; a test keeps the two together.
MODE_FOOTER = {"ask": "runs in this folder, asks before risky steps",
               "edits": "edits and local commits run without asking",
               "auto": "asks only before permanent deletes",
               "skip": "asks only before real destruction or sending private content",
               "bypass": "never asks, not even before real destruction"}

# Keys the web app shows and edits, in display order. (key, label, default, help)
FIELDS = [
    ("MESHPOOL_API_KEY", "API key", "", "Your meshpool key (or any OpenAI-compatible key)."),
    ("MESHPOOL_BASE_URL", "Endpoint", "https://llm.meshpool.ai/v1", "OpenAI-compatible base URL."),
    ("MH_MODEL", "Model", "deepseek-v4.1-flash", "Any model id the endpoint serves."),
    ("MH_TEAMS_FAST_MODEL", "Teams: the Fast model", "", "Only with MH_PROFILE=teams. The model behind Fast in the "
     "model menu. Empty: deepseek-v4.1-flash, or the default model when the endpoint does not serve it."),
    ("MH_TEAMS_BEST_MODEL", "Teams: the Best model", "", "Only with MH_PROFILE=teams. The model behind Best in the "
     "model menu. Empty: the default model."),
    ("MH_AUTH_HEADER", "Key header", "", "Optional. The header that carries the key when it is not Authorization: "
     "Bearer: api-key (Azure OpenAI), x-api-key, Authorization. Empty picks the right one for the endpoint."),
    ("MH_AUTH_SCHEME", "Key scheme", "", "Optional. How the key is sent: bearer, basic, token or raw (the key alone)."),
    ("MESHPOOL_AZURE_API_VERSION", "Azure api-version", "", "Optional. The api-version sent to an Azure OpenAI "
     "endpoint. Empty uses the current GA version."),
    ("MH_PROVIDER", "Provider", "meshpool", "What the models run on: meshpool (your meshpool key), custom (another "
     "OpenAI-compatible key) or chatgpt (your ChatGPT sign-in)."),
    ("MH_REASONING_EFFORT", "Reasoning effort", "", "How hard models that take an effort level think: off, low, medium, "
     "high or xhigh. Empty: each model's own default. A chat can override it (/effort, --effort)."),
    ("MH_GATEWAY_PRICING_INFO", "Show the gateway's pricing note", "0", "1 asks the gateway for a short pricing note "
     "to show in setup. Off by default; nothing is sent when off."),
    ("MH_OTEL", "OpenTelemetry export", "0", "1 sends spans and metrics (ids, names, counts, durations, cost; no text) to "
     "the endpoint below. Off by default; nothing is sent without an endpoint."),
    ("MH_OTEL_ENDPOINT", "OpenTelemetry endpoint", "", "An OTLP/HTTP collector, e.g. http://localhost:4318. "
     "OTEL_EXPORTER_OTLP_ENDPOINT also works."),
    ("MH_OTEL_CONTENT", "OpenTelemetry: include text", "0", "1 adds prompt, reply and tool-argument text (cut to 2 KB) "
     "to the exported spans. Off by default."),
    ("MH_SUPPORT_ENDPOINT", "Private support address", "", "Optional. An https address your organization gave you. "
     "When set, Report this sends a private report there (after you see and confirm everything in it) instead of "
     "opening a public GitHub issue. Empty: GitHub, as before."),
    ("MH_CRASH_REPORTS", "Send crash reports", "0", "1 sends a short report when something breaks, and one health "
     "summary a day, to the address below: version, system, feature names, error codes and model speed. Never your "
     "messages, file names, file contents or replies. Off by default; nothing is sent without an address."),
    ("MH_CRASH_ENDPOINT", "Crash report address", "", "An https address that receives crash reports and health "
     "summaries."),
    ("MH_AGENT_PERMISSIONS", "What agents may do without asking", "skip",
     " ".join(f"{MODE_INFO[k][0]}: {MODE_INFO[k][1]}" for k in ("ask", "edits", "auto", "skip", "bypass"))),
    ("MH_SANDBOX_AUTO", "Ordinary work in the folder runs without asking", "1",
     "0 asks before every command and file change, as before 0.0.18."),
    ("MH_DANGEROUSLY_SKIP_PERMISSIONS", "Dangerously skip all permissions", "0",
     "1: every chat runs in Skip permissions. Agents never ask before commands, edits, installs, the internet, paths "
     "outside the folder or meshpool's own rule files. They still ask once before real destruction: deleting or "
     "dropping a database, rm -rf outside the folder or of the home or root folder, a force push or history rewrite "
     "on a shared branch, git reset --hard or clean that loses uncommitted work, formatting a disk, deleting cloud "
     "resources. For long unattended work on a computer or folder you can restore. Off by default."),
    ("MH_COMMIT_TRAILER", "Line at the end of the agent's commits", "", "For example Co-Authored-By: meshpool "
     "<noreply@example.com>. The agent ends its own commit messages and pull request descriptions with it. Empty: "
     "nothing is added."),
    ("MH_STATUSLINE", "Terminal status line command", "", "A command whose first line of output shows at the "
     "bottom of the terminal, refreshed every few seconds. It gets the session (folder, model, mode, tokens, cost) "
     "as JSON on standard input."),
    ("MH_COMPACT_PROMPT", "Summary instructions", "", "What the summary of a long chat must keep, used in place of "
     "meshpool's own instructions. Text, or the full path of a .md or .txt file. Empty: meshpool's own."),
    ("MH_INSTRUCTIONS_EXCLUDE", "Instruction files to skip", "", "Comma-separated patterns of instruction and rules "
     "files never loaded, for example */legacy/AGENTS.md or */.cursor/rules/*."),
    ("MH_EXTRA_HEADERS", "Extra headers for the model provider", "", "Added to every model request, as JSON or "
     "Name: value pairs split by ;. They never replace the key header."),
    ("MH_EXTRA_QUERY", "Extra query parameters for the model provider", "", "Added to every model request URL, "
     "like a=1&b=2."),
    ("MH_PLANS_DIR", "Plans folder", "", "Plans that plan mode writes are also saved here as Markdown files. Empty: "
     "plans/ in meshpool's data folder. off: no files."),
    ("MH_KEEP_DAYS", "Keep chats for (days)", "0", "Chats not touched for this many days are deleted, with their "
     "private folders; pinned and open chats are kept. 0 keeps every chat. Whole days, 1 or more. Checked when "
     "meshpool starts and once a day."),
    ("MH_CHECKPOINT_MAX_MB", "Undo history limit (MB)", "0", "When the saved copies Undo uses pass this size, the oldest "
     "are deleted (never those of an open chat), and Undo can no longer take back those older changes. 0: no limit, "
     "nothing is deleted. Checked when meshpool starts and once a day."),
    ("MH_FETCH_ALLOW", "Web pages: only these sites", "", "Comma-separated domains (example.com covers its subdomains). "
     "When set, agents read web pages only from these sites. Empty: any public site."),
    ("MH_FETCH_DENY", "Web pages: never these sites", "", "Comma-separated domains agents never read, even when allowed above."),
    ("MH_BUDGET_USD", "Spending limit per task (USD)", "0", "Empty or 0 (the default): no spending limit. Type an "
     "amount, up to 10,000, to set one: each message you send is one task, and a task stops at that amount (a check you run with "
     "/grade and helpers it starts share the task's money). A call that could take the task past it is not sent."),
    ("MH_SCRUB_PERSONAL", "Hide personal data from the model", "", "Empty (the default) or 1: email addresses and "
     "US social security numbers are replaced in every chat request before it leaves this computer, except an address written so that it "
     "cannot be told where it begins or ends, or that is part of the name of a file, which most chats send as it is. In most chats each one has its "
     "own word, such as [email-1], and the real one is put back in the reply and in the files it writes; phone numbers, card numbers and the user name "
     "in home folder paths are sent there as they are. For models that use the Responses interface (not a ChatGPT sign-in), in the summary of a long "
     "chat and in Office files meshpool builds itself, those are replaced too, all with plain words ([email], [phone], [SSN], [card], ~) that are "
     "not put back. Another agent in the app (Hermes, Codex, OpenCode, Pi, "
     "Claude Code) gets your request as you wrote it, also when meshpool hands it Office work by itself. "
     "2: only social security numbers, and card numbers where those are replaced. 0: nothing is "
     "hidden. Incident logs and support reports always hide all of them."),
    ("MH_COMMAND_JUDGE", "Safety check for commands", "0", "On: a command that would ask first gets a short check on "
     "your model, and runs without a question when the check finds it plainly harmless (reads, counts, conversions, "
     "new files in the folder). It never clears deletes, installs, the network, secrets, paths outside the folder or "
     "anything your rules say to ask about, and costs one small request per new command. Off: every such command "
     "asks."),
    ("MH_MAX_STEPS", "Max steps per reply", "0", "The most tool steps the agent takes for one message. 0 (the default) "
     "means no limit: a long task runs to the end. With a limit it stops there and keeps its work; send a message to "
     "continue."),
    ("MH_PRE_CI_REVIEW", "Code review before CI/CD", "1", "On: before a push, pull request, workflow run, release, "
     "publish or deploy, Open Code Review checks the change on your model, and serious findings hold the step back "
     "until they are fixed. Off: no review."),
    ("MH_CI_WAIT", "Wait for GitHub Actions", "1", "On: after a push, pull request or workflow run, meshpool waits for "
     "the GitHub Actions runs it started and gives the agent the results and the failed logs. Off: no wait."),
    ("MH_HOOKS", "Run hooks", "1", "On: commands in hooks.json run at set moments (yours, and a trusted folder's). "
     "Off: no hook runs."),
    ("MH_ONBOARDED", "Setup finished", "0", "Set when the first-run steps are done."),
    ("MH_AUTO_SUBSCRIPTIONS", "Let Auto use your ChatGPT subscription", "0",
     "On: meshpool auto may pick an agent on your ChatGPT sign-in when you did not choose it as the provider (it "
     "uses that plan's limits). Off: Auto stays on the provider you chose."),
    ("MH_AUTO_GOAL", "Bigger asks run as a goal", "1", "On: a request that ends with a list of three or more steps, "
     "each an instruction such as add, fix or write, runs as a goal: a rubric, turns until an independent check "
     "passes (at most 12 turns, 4 checks, 1 hour), and a report. Off: it is a normal message."),
    ("MH_SUBAGENTS", "Sub-agents", "1", "On: an agent can hand self-contained parts of a job to sub-agents that "
     "work at the same time, each in a fresh context, and report back. Off: it does the parts itself."),
    ("MH_SUBAGENT_MODEL", "Sub-agent model", "", "The model sub-agents run on. Empty: the same model as the chat that "
     "starts them."),
    ("MH_BUILD_MODEL", "Model for decks and financial models", "", "The model that makes decks and financial models, in "
     "every chat, from the next one on. Everything else stays on the chat's own model: questions, Word files, plain "
     "tables and small changes to a file. Empty: the chat's own model."),
    ("MH_SUBAGENT_ACCESS", "What sub-agents may do", "inherit", "Same as the chat: the chat's tools and permission "
     "mode; anything that would need your yes is refused (they cannot ask), unless they may approve their own "
     "actions below. Read and edit files: no commands. Read and research: files and the web only. They work inside "
     "the chat's turn, so Undo covers what they change and Stop stops them. Sub-agents started from Hermes, Codex "
     "or Pi only read."),
    ("MH_SUBAGENT_AUTO_APPROVE", "Sub-agents approve their own actions", "0", "On: what would need your yes in the "
     "chat (a command in Ask, say) is allowed once for a sub-agent. Off: it is refused and the sub-agent "
     "reports it."),
    # PA-toplevel-20: these ranges must match the clamps in agent/delegate.settings and assistant.subagent_settings
    ("MH_SUBAGENT_PARALLEL", "Sub-agents at the same time", "4", "1 to 10. Sub-agents started from Hermes, Codex or "
     "Pi: 6 at most."),
    ("MH_SUBAGENT_STEPS", "Steps per sub-agent", "0", "0 (the default): no limit. A number caps the tool steps one "
     "sub-agent takes before it reports (5 to 250; 200 at most for sub-agents started from Hermes, Codex or Pi)."),
    ("MH_SUBAGENT_MINUTES", "Sub-agent time limit (minutes)", "0", "0 (the default): no limit. A number stops all "
     "sub-agents of one job at that many minutes, with what they have (up to 240). Sub-agents started from Hermes, "
     "Codex or Pi stop at 25 minutes at most, also with 0."),
    ("MH_SUBAGENT_DEPTH", "Sub-agent levels", "1", "1: sub-agents do their part themselves. 2 or 3: they may hand "
     "parts on to sub-agents of their own."),
    ("MH_MAX_INFLIGHT", "Model calls at the same time", "", "Per endpoint and key, across all chats and sub-agents. "
     "Blank: automatic. meshpool sizes it to the provider (16 on the meshpool gateway, 32 on the major cloud APIs, 2 "
     "on a local server or Ollama, 8 on others) and lowers it when the provider answers too many requests. A number sets a "
     "fixed cap. While the endpoint is recovering from an outage, calls go one at a time."),
    ("MH_BROWSER_USE", "Browser use: which browser", "meshpool",
     "meshpool: meshpool's own browser window (default). installed: the Chrome, Edge or Brave on this computer, with a "
     "profile folder that belongs to meshpool (Chrome does not allow automation of your everyday profile). attach: "
     "connect to a browser you started with --remote-debugging-port."),
    ("MH_BROWSER_CDP_URL", "Browser use: debugging address (attach)", "http://127.0.0.1:9222",
     "Where your browser listens when you started it with --remote-debugging-port=9222 and its own --user-data-dir."),
    ("MH_BROWSER_HEADLESS", "Browser use: show a window", "",
     "Empty (the default): meshpool's browser stays hidden and shows inside the app, in the Browser panel. 0: it also "
     "opens a window of its own."),
    ("MH_BROWSER_APP", "Browser use: which installed browser", "",
     "chrome, edge or brave. Empty: the first one found."),
    ("GITHUB_TOKEN", "GitHub token", "", "Optional. Connects GitHub (issues, pull requests, Actions runs) through "
                                       "the GitHub MCP server. Create one at github.com/settings/tokens."),
    ("BRAVE_SEARCH_API_KEY", "Brave Search API key", "", "Optional. Faster, steadier web search (free tier at brave.com/search/api)."),
    ("TAVILY_API_KEY", "Tavily API key", "", "Optional. Web search built for agents (free tier at tavily.com)."),
    ("SERPER_API_KEY", "Serper API key", "", "Optional. Google results through serper.dev."),
    ("SEARXNG_URL", "SearXNG address", "", "Optional. Your own SearXNG search server, for example http://localhost:8888."),
    ("MH_SHARP_FETCH", "Read pages behind bot checks", "fallback", "fallback (default), first or off. fallback: when a "
     "site refuses to show a page to agents (403, 429, a bot check or an empty page), meshpool asks again the way Safari "
     "would, then as a Slack or iMessage link preview. first: every page is read that way. off: never. Nothing is sent "
     "anywhere else."),
    ("INSTANTLY_API_KEY", "Instantly API key", "", "Set from Settings, Connectors."),
    ("MH_SANDBOX", "Sandbox for commands", "", "On by default where available (Linux: bubblewrap, which the Linux app carries; macOS has it built in; "
     "not available on Windows) except in Full access. 1 = always on, 0 = off. Commands can write only in the project and temporary folders."),
    ("MH_SANDBOX_NETWORK", "Network for sandboxed commands", "", "Empty or 1 = commands may use the network. 0 = no network inside the sandbox."),
    ("MH_SHELL_ENV_ALLOW", "Secrets the agent's commands may see", "", "Optional. Comma-separated variable names (for example OPENAI_API_KEY) kept in the "
     "environment of the agent's commands. Everything named like a key, token, secret, password or credential is removed otherwise."),
    ("MH_TIPS", "Show tips", "1", "1 (default): meshpool now and then suggests a feature (a tip card in the app, a "
     "suggested prompt in the terminal). 0: no tips, in the app and in the terminal."),
    ("MH_LOOK_REVIEW", "Look at web pages it makes", "1","1 (default): before it says a web page, document, deck, "
     "sheet or chart is done, meshpool renders it (a headless browser at desktop and phone width, or LibreOffice), "
     "measures what is wrong and has the model check it against the request and fix it, at most twice. 0: off."),
    ("MH_AUTO_CHECK", "Check after edits", "off", "off, lint, test or both: after a Code chat edits files, run the project's linter and/or the tests "
     "for the touched files, and give failures back to the agent once."),
    ("MH_ACP_IDLE_S", "Agent idle limit (seconds)", "300", "A connected coding agent that sends nothing for this long during a turn is stopped and restarted."),
    ("MH_MESHPOOL_SIGNIN", "Sign in with meshpool", "1", "1 (default): signing in is the only way to connect a "
     "meshpool account (no key to paste). auto: on only when meshpool's sign-in service accepts this app. 0: off (paste "
     "a key instead). The addresses below are set for meshpool's own service; change them only for another one."),
    ("MH_SIGNIN_AUTHORIZE_URL", "Sign-in: authorize address", "", "The meshpool sign-in page (https)."),
    ("MH_SIGNIN_TOKEN_URL", "Sign-in: token address", "", "Where the app exchanges a sign-in for a key (https)."),
    ("MH_SIGNIN_DEVICE_URL", "Sign-in: device address", "", "Where meshpool login --device asks for a code (https)."),
    ("MH_SIGNIN_CLIENT_ID", "Sign-in: client id", "", "The app's client id with the meshpool sign-in service."),
]
FIELD_DEFAULTS = {f[0]: f[2] for f in FIELDS}
SECRET = {"MESHPOOL_API_KEY", "GITHUB_TOKEN", "BRAVE_SEARCH_API_KEY", "TAVILY_API_KEY", "SERPER_API_KEY",
          "INSTANTLY_API_KEY", "MH_ORG_MEMORY_KEY"}


def replace_file(src, dst, keep_src: bool = False) -> None:
    """os.replace that survives Windows: a reader, the search indexer or antivirus holding the target or the fresh
    file for a moment makes the rename fail with PermissionError, so try again briefly before giving up. A temp file
    the caller just wrote is removed on failure; `keep_src` keeps it (a finished download worth retrying later)."""
    import time

    from meshpool_harness.winlock import raw
    n = (100 if keep_src else 20) if os.name == "nt" else 1
    for i in range(n):
        try:
            raw(os.replace)(src, dst)
            return
        except PermissionError:
            if i == n - 1:
                if not keep_src:
                    try:
                        os.unlink(src)
                    except OSError:
                        pass
                raise
            time.sleep(0.05)


def home() -> Path:
    """Where settings, MCP config and runs live: MESHPOOL_HOME when set (the desktop apps and the launchers set
    it), else the per-user data folder. Never the source tree: a checkout must stay clean (C-02, C-90)."""
    h = os.environ.get("MESHPOOL_HOME")
    return Path(h).expanduser() if h else user_home_default()


def upload_roots(chat: str | None = None) -> list[Path]:
    """The attached-file folders one chat may read: its own runs/_uploads/chat-<id> and the folders that belong to no
    chat (the company profile's files). Never _uploads itself, which lists every chat, and never another chat's
    folder (release review, 0.0.18: dropped files moved there, and any chat could read every other chat's)."""
    try:
        up = (runs_dir() / "_uploads").resolve()
        out = [up / f"chat-{chat}"] if chat else []
        if up.is_dir():
            out += [d.resolve() for d in up.iterdir() if d.is_dir() and not d.name.startswith("chat-")]
        return out
    except OSError:
        return []


def runs_dir() -> Path:
    return Path(os.environ["MH_RUNS_DIR"]) if os.environ.get("MH_RUNS_DIR") else home() / "runs"


def kept_or_new(parent: Path, new: str, old: str) -> Path:
    """parent/new for a new install; parent/old when an existing install already has a folder spelled `old` there.

    The product name is lowercase, so new installs get lowercase folders ("meshpool", "meshpool projects"). A folder an
    existing install made ("Meshpool", "Meshpool Projects") is kept and never renamed: chat records, projects.json,
    project links, folder permissions and outside tools (Codex trust, git worktrees) hold absolute paths under it, and
    the app compares them as resolved paths. macOS keeps a path's case in Path.resolve(), so after a case-only rename
    every stored path would stop matching by string, even though it still opens the same files on a case-insensitive
    disk. Only the exact spelling on disk counts (os.listdir): on a case-insensitive disk "meshpool" exists whenever
    "Meshpool" does, so an exists() check cannot tell them apart. When both exist (a case-sensitive disk), the old one
    holds the data and wins. The launchers and terminal commands (packaging/) pick the folder the same way."""
    try:
        names = set(os.listdir(parent))
    except OSError:
        names = set()
    return parent / (old if old in names else new)


def user_home_default() -> Path:
    """The per-user data folder the desktop apps use: lowercase "meshpool" on a new install, the folder an older
    install made otherwise (kept_or_new)."""
    if sys.platform == "darwin":
        return kept_or_new(Path.home() / "Library" / "Application Support", "meshpool", "Meshpool")
    if os.name == "nt":
        return kept_or_new(Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"), "meshpool",
                           "Meshpool")
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "meshpool"


def default_projects() -> Path:
    """The folder for the user's work that the app offers and always allows: ~/meshpool projects on a new install,
    the ~/Meshpool Projects an older install made otherwise (kept_or_new)."""
    return kept_or_new(Path.home(), "meshpool projects", "Meshpool Projects")


# What lives in the data folder. An older layout kept it in the source tree (or, on Linux, under ~/.config).
_HOME_ITEMS = ("meshpool.config", "mcp.json", "mcp-auth.json", "connectors.json", "projects.json", "runs", "skills",
               "memory", "brand", "harnesses", "mcp-health.json", "mcp-tools-cache.json")


def _legacy_homes() -> list:
    out = [APP.parent]
    if sys.platform != "darwin" and os.name != "nt":
        out.append(Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "meshpool")
    return out


def _migrate_legacy_home(h: Path) -> None:
    """Copy (never move) the settings and data an older layout kept elsewhere into the new data folder, once."""
    if os.environ.get("MESHPOOL_HOME") or (h / "meshpool.config").exists() or (h / ".migrated").exists():
        return
    for old in _legacy_homes():
        try:
            if old.resolve() == h.resolve() or not (old / "meshpool.config").exists():
                continue
            for name in _HOME_ITEMS:
                src, dst = old / name, h / name
                if dst.exists() or not src.exists():
                    continue
                if src.is_dir():
                    shutil.copytree(src, dst, dirs_exist_ok=True)
                else:
                    shutil.copy2(src, dst)
            (h / ".migrated").write_text(str(old), encoding="utf-8")
            return
        except OSError:
            continue


def ensure_home() -> Path:
    """Create the data folder and copy the default settings and MCP list into it the first time."""
    h = home()
    h.mkdir(parents=True, exist_ok=True)
    _migrate_legacy_home(h)
    for name in ("meshpool.config", "mcp.json"):
        src, dst = APP / "defaults" / name, h / name
        if not dst.exists() and src.exists():
            dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    runs_dir().mkdir(parents=True, exist_ok=True)
    _upgrade_mcp(h / "mcp.json")
    _upgrade_budget(h / "meshpool.config")
    _drop_staging(h / "meshpool.config")
    mode_change_notice(record=True)
    try:
        from meshpool_harness.harnesses import ensure_defaults
        ensure_defaults()
    except Exception as _e:
        swallowed(_e, "config.ensure_home")
    return h


_OLD_BUDGET = ("# Spending limit per task in US dollars. Each message you send is one task. 5 is the default; 0 turns the "
               "limit off.\nMH_BUDGET_USD=5\n")
_NEW_BUDGET = "# Spending limit per task in US dollars. Each message you send is one task. Empty or 0 (the default): no limit.\nMH_BUDGET_USD=\n"


STAGING_HOSTS = ("llm.stg.meshpool.ai",)


def _drop_staging(path: Path) -> None:
    """0.0.49: meshpool sign-in is production only (owner, Dec 2026: "when they press login, it doesn't fall back onto
    staging. It's only for meshpool.ai"). A settings file left on the staging gateway by 0.0.46's server switch goes
    back to the default (production); its staging key is dropped with it, so the next chat asks to sign in."""
    from urllib.parse import urlparse
    try:
        vals = read(path)
    except Exception as _e:  # noqa: BLE001 - an unreadable settings file has nothing to move
        swallowed(_e, "config._drop_staging")
        return
    host = (urlparse(str(vals.get("MESHPOOL_BASE_URL") or "").strip()).hostname or "").lower()
    if host in STAGING_HOSTS:
        try:
            write({"MESHPOOL_BASE_URL": "", "MESHPOOL_API_KEY": ""}, path)
        except Exception as _e:  # noqa: BLE001 - the app still starts; sign-in ignores staging regardless
            swallowed(_e, "config._drop_staging")


def _upgrade_budget(path: Path) -> None:
    """0.0.36: no spending limit by default (owner, Dec 2026: "remove any USD limit or any token limit for any run").
    A settings file still holding the shipped $5 lines word for word gets the new ones; a limit someone typed (any
    other value, or the line edited) is kept."""
    try:
        s = path.read_text(encoding="utf-8")
        if _OLD_BUDGET in s:
            path.write_text(s.replace(_OLD_BUDGET, _NEW_BUDGET), encoding="utf-8")
    except OSError:
        pass


def _upgrade_mcp(path: Path) -> None:
    """Older versions listed browser and computer use as npx servers (Node.js needed, off by default). Swap in the
    built-in ones and drop the other Node-only entries the user never turned on."""
    import json
    try:
        new = json.loads((APP / "defaults" / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    except (OSError, ValueError, KeyError):
        return

    def upgrade(servers: dict, cfg: dict) -> None:
        changed = False
        for name in ("browser", "computer-use"):
            cur = servers.get(name)
            if not isinstance(cur, dict) or cur.get("command") in ("npx", "npx.cmd"):
                servers[name] = new[name]
                changed = True
        for name in ("meshpool-web", "meshpool-assistant"):        # 2.4: shared web and assistant tools
            if name not in servers and name in new:
                servers[name] = new[name]
                changed = True
        if not cfg.get("_upgraded_24"):                          # 2.4: computer use is opt-in; research uses web tools
            cu = servers.get("computer-use")
            if isinstance(cu, dict) and not cu.get("disabled"):
                cu["disabled"] = True
            for name in ("browser", "computer-use"):
                if isinstance(servers.get(name), dict) and name in new:
                    servers[name]["description"] = new[name]["description"]
            cfg["_upgraded_24"] = True
            changed = True
        gh = servers.get("github")
        if isinstance(gh, dict) and gh.get("disabled") and gh.get("url") == "https://api.githubcopilot.com/mcp/":
            del servers["github"]                      # GitHub is a connector now (Settings, Connectors)
            changed = True
        for name in ("memory", "sequential-thinking", "filesystem", "fetch"):
            cur = servers.get(name)
            if isinstance(cur, dict) and cur.get("disabled") and cur.get("command") in ("npx", "uvx"):
                del servers[name]
                changed = True
        from meshpool_harness import mcp_library as _L      # the ones still on: one exact version each (audit P4)
        for name in _L.PINNED:
            if _L.pin(name, servers.get(name)):
                changed = True
        if changed:                                    # the default servers first, in their order
            order = {k: servers[k] for k in new if k in servers}
            order.update({k: v for k, v in servers.items() if k not in order})
            servers.clear()
            servers.update(order)

    from meshpool_harness.agent import mcp as M
    try:
        M.edit_config(upgrade, path=path, create=False, whole=True)
    except (OSError, ValueError):
        return


def config_path() -> Path:
    p = os.environ.get("MESHPOOL_CONFIG")
    return Path(p) if p else home() / "meshpool.config"


def decode_settings(raw: bytes) -> tuple[str, bool]:
    """Settings text from raw bytes, and whether it was UTF-16 (PowerShell's `>` writes that): a byte-order mark, or
    NUL bytes in every other position, means UTF-16. utf-8-sig drops a Notepad BOM; errors=replace keeps an ANSI "é"
    from breaking every save."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace"), True
    if len(raw) >= 4 and raw.count(b"\x00") * 3 >= len(raw):
        return raw.decode("utf-16-le" if raw[1] == 0 else "utf-16-be", errors="replace"), True
    return raw.decode("utf-8-sig", errors="replace"), False


def read_text(path: Path) -> str:
    """The settings file as text; a UTF-16 file is decoded and put back as UTF-8 (C-01)."""
    raw = path.read_bytes()
    text, wide = decode_settings(raw)
    text = text.replace("\ufeff", "")
    if wide:
        try:
            with _WRITE_LOCK, _file_lock(path.with_name(path.name + ".lock")):
                if path.read_bytes() == raw:
                    _store(path, text)
        except OSError:
            pass
    return text


def read(path: Path | None = None) -> dict:
    """The settings file's values. With no path (the live settings), a machine-wide policy (policy.py) shows in place
    of what the user saved."""
    live = path is None
    path = path or config_path()
    out = {}
    if path.exists():
        out = _parse(read_text(path))
    return _with_policy(out) if live else out


def _with_policy(vals: dict) -> dict:
    """vals with the policy's fixed settings put in, and a default model the policy does not allow replaced."""
    try:
        from meshpool_harness import policy as POL
        fixed = POL.overrides()
        allowed = POL.get("allowed_models")
        if not fixed and not allowed:
            return vals
        vals = dict(vals, **fixed)
        if allowed and vals.get("MH_MODEL") and not POL.model_allowed(vals["MH_MODEL"]):
            vals["MH_MODEL"] = POL.first_model()
        elif allowed and not vals.get("MH_MODEL") and not POL.model_allowed(FIELD_DEFAULTS.get("MH_MODEL", "")):
            vals["MH_MODEL"] = POL.first_model()
    except Exception as _e:  # noqa: BLE001 - a policy problem never hides the user's settings
        swallowed(_e, "config._with_policy")
    return vals


def _drop_locked(values: dict) -> dict:
    """values without the settings a machine-wide policy fixes: saving one never changes what is in force."""
    try:
        from meshpool_harness import policy as POL
        lock = POL.locked()
    except Exception:  # noqa: BLE001
        lock = set()
    return {k: v for k, v in values.items() if k not in lock} if lock else values


def _parse(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        k, sign, v = line.partition("=")
        k = k.strip()
        mode = next((m for m in _MODE_KEYS if re.match(m + r"\b", k)), None)
        if mode and (not sign or k != mode):              # a mode with a colon, or a line that was cut off: an unclear mode
            out[mode] = "?"
            continue
        if not sign:
            continue
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        out[k] = v
    return out


# One set of names for what an agent may do without asking: Ask, Accept edits, Full access. Stored as ask, edits,
# auto. Earlier spellings stay as aliases everywhere a name is read (F-19).
MODE_ALIASES = {"ask": "ask", "manual": "ask", "supervised": "ask", "default": "ask",
                "edits": "edits", "accept edits": "edits", "accept-edits": "edits", "accept_edits": "edits",
                "acceptedits": "edits", "auto-accept edits": "edits", "auto-accept-edits": "edits",
                "auto-accept": "edits", "edit": "edits",
                "auto": "auto", "full": "auto", "full access": "auto", "full-access": "auto", "full_access": "auto",
                "fullaccess": "auto",
                "skip": "skip", "skip permissions": "skip", "skip-permissions": "skip", "skip_permissions": "skip",
                "skippermissions": "skip", "dangerously-skip-permissions": "skip", "dangerous": "skip",
                "bypass": "bypass", "bypass permissions": "bypass", "bypass-permissions": "bypass",
                "bypass_permissions": "bypass", "bypasspermissions": "bypass", "no permissions": "bypass",
                "no-permissions": "bypass", "none": "bypass", "yolo": "bypass"}


def tips_on() -> bool:
    """"Show tips" (Settings, MH_TIPS): on unless it is 0. The app and the terminal both read this one setting; an
    environment value for this process wins."""
    v = os.environ.get("MH_TIPS")
    if v is None:
        try:
            v = read().get("MH_TIPS")
        except OSError:
            v = None
    return str(v if v is not None else "1").strip().lower() not in ("0", "off", "false", "no")


def _mode_word(v) -> str:
    """The access mode as somebody wrote it. It counts only when it is exactly a known word: nothing is guessed from half a
    quote or a comment behind it."""
    return str(v or "").strip().lower()


def normalize_mode(v, default: str | None = "ask") -> str | None:
    """ask / edits / auto from any accepted spelling; `default` for anything else (plan is not an access level).
    Never higher than a machine-wide policy's max_permission_mode allows (policy.py)."""
    m = MODE_ALIASES.get(_mode_word(v), default)
    try:
        from meshpool_harness import policy as POL
        return POL.clamp_mode(m)
    except Exception:  # noqa: BLE001 - the policy module itself failed: fail closed
        return "ask" if m in ("edits", "auto", "skip", "bypass") else m


def _file_mode(vals: dict, limit=str) -> str | None:
    """The mode the settings file asks for. MH_PERMISSION_MODE is the older name of the line; with both there the stricter
    one counts, so a mode saved later never loosens what somebody wrote by hand. A word nobody knows was
    somebody's choice: ask. `limit` lowers each line to what a company allows, before the two are compared."""
    new, old = (_mode_word(vals.get(k)) for k in _MODE_KEYS)
    said = [MODE_ALIASES[w] for w in (new, old) if w in MODE_ALIASES]
    if new and new not in MODE_ALIASES or old and old not in MODE_ALIASES and (old != "plan" or not said):
        return "ask"                                      # plan is no mode of its own: the saved one stays below it
    return _stricter(*map(limit, said)) if said else None              # Full access and Skip: the older line, as before


def _stricter(a: str, b: str | None = None) -> str:
    """The one that asks more. Full access and Skip permissions each ask about something the other does not: the second."""
    if b is None or {a, b} == {"auto", "skip"}:
        return b or a
    return min(a, b, key=list(MODE_INFO).index)           # MODE_INFO: strictest first


def new_chat_mode(shown=None) -> str:
    """The mode of a new chat nobody picked one for: the saved one, or what the app's window showed by the Send button when
    that asks more. The window may not know yet what was saved elsewhere, and nobody gets less than they saw."""
    return _stricter(permission_mode(), normalize_mode(shown, None))


_MODE_KEYS = ("MH_AGENT_PERMISSIONS", "MH_PERMISSION_MODE")
_OLDER_LINE: dict = {}                                    # settings file -> its MH_PERMISSION_MODE line when it was last loaded


def _careful_mode(*words) -> str | None:
    """Accept edits or Ask when one of these words says anything but Skip or Bypass permissions, else None. For what was
    said without saving a mode: it may keep a new installation careful, it never picks a mode that does not ask."""
    said = {MODE_ALIASES.get(w, "ask") for w in map(_mode_word, words) if w}
    return "ask" if said - {"edits", *SKIP_MODES} else "edits" if "edits" in said else None


def _no_mode_saved() -> bool:
    """True when the settings file plainly says nothing about the mode: there is none, or it has text and no line in it
    names the mode or is broken. A file that is held, empty or cut off may have said "ask" a moment ago."""
    try:
        text = read_text(config_path())
    except FileNotFoundError:
        return True
    except OSError:
        return False
    lines = [x for x in map(str.strip, text.replace("\0", "").splitlines()) if x]
    empty = [{k: ""} for k in _MODE_KEYS]                  # `MH_AGENT_PERMISSIONS=` is how the app clears it
    return bool(lines) and not any("=" not in x or any(k in x.upper() for k in _MODE_KEYS) and _parse(x) not in empty
                                   for x in lines if not x.startswith("#"))


def permission_mode() -> str:
    """The access mode a NEW chat starts in (C-08): one setting, MH_AGENT_PERMISSIONS, read from the settings file at
    that moment so an edit made by hand or by another process reaches the next chat; `MH_PERMISSION_MODE` (what
    `meshpool --permission-mode` sets) is the same setting for one process and wins when it is set. A line of that name in
    the file is an older way to save the mode: it is read here and never copied into the environment (PROCESS_OWNED)."""
    one_off = normalize_mode(os.environ.get("MH_PERMISSION_MODE"), None)
    if one_off:
        return one_off
    try:
        vals = read()
    except OSError:                                       # another program holds the file: _no_mode_saved says so below
        vals = {}
    m = _file_mode(vals, normalize_mode)
    if not m:                                             # nobody saved one: skip, the owner's choice, 24 December 2026
        m = _careful_mode(*map(os.environ.get, _MODE_KEYS), _OLDER_LINE.get(config_path()))   # "plan" for this run is Ask below it
        m = m or ("skip" if _no_mode_saved() and normalize_mode("skip") == "skip" else "ask")      # a company that forbids skip gets ask, not its limit
    return normalize_mode(m)                              # a policy may lower it


def _mode_notice_path() -> Path:
    return home() / "mode-notice.json"


def _app_version() -> str:
    import meshpool_harness
    return str(getattr(meshpool_harness, "__version__", "") or "")


def _read_mode_state() -> dict | None:
    """What was remembered: texts only, so a damaged file cannot stop the start."""
    import json
    try:
        raw = _mode_notice_path().read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("mode-notice.json must be a JSON object")
    n = data.get("notice")
    out = {k: v for k, v in data.items() if isinstance(v, str)}
    if isinstance(n, dict):
        out["notice"] = {k: v for k, v in n.items() if isinstance(v, str)}
    return out


def _one_off_mode() -> bool:
    """`meshpool --permission-mode ask`, or a mode from the shell while none is saved: this run only, not what new chats
    start in without it."""
    if _mode_word(os.environ.get("MH_PERMISSION_MODE")) in MODE_ALIASES:
        return True
    if not _careful_mode(*(os.environ.get(k) for k in _MODE_KEYS if k not in _INJECTED)):
        return False
    try:
        return not _file_mode(read(config_path()))
    except OSError:
        return True


def _write_mode_state(state: dict) -> None:
    from meshpool_harness import fsio
    fsio.atomic_write_json(_mode_notice_path(), state, fsync=False)


def _valid_mode_notice(n) -> dict | None:
    if isinstance(n, dict) and n.get("old") in MODE_INFO and n.get("new") in MODE_INFO and n["old"] != n["new"]:
        return {"old": n["old"], "new": n["new"]}
    return None


def _person_chose_mode(cur: str) -> bool:
    """True when meshpool.config (without policy) sets `cur`. A mode from the shell never gets here (_one_off_mode)."""
    try:
        vals = read(config_path())
        return cur == (_file_mode(vals) or ("" if _no_mode_saved() else "ask"))
    except OSError:
        return False


def mode_change_notice(record: bool = False, dismiss: bool = False) -> dict | None:
    """Remember the version and new-chat access mode at start; return {"old", "new"} while an unchosen update change
    has not been dismissed yet. An unreadable or damaged file stays silent and never stops start-up."""
    try:
        prev = _read_mode_state()
    except ValueError as _e:                              # damaged: nothing is remembered, this start writes it afresh
        swallowed(_e, "config.mode_change_notice")
        prev = None
    except Exception as _e:  # noqa: BLE001 - an unreadable file stays silent
        swallowed(_e, "config.mode_change_notice")
        return None
    if record and _one_off_mode():
        return _valid_mode_notice(prev.get("notice")) if prev else None
    if dismiss:
        if prev is None:
            return None
        state = {"version": prev.get("version") if isinstance(prev.get("version"), str) else _app_version(),
                 "mode": prev.get("mode") if prev.get("mode") in MODE_INFO else permission_mode()}
        try:
            _write_mode_state(state)
        except Exception as _e:  # noqa: BLE001 - never break saving settings
            swallowed(_e, "config.mode_change_notice")
        return None
    if not record:
        return _valid_mode_notice(prev.get("notice")) if prev else None
    try:
        cur_ver = _app_version()
        cur_mode = permission_mode()
    except Exception as _e:  # noqa: BLE001 - never stop start-up
        swallowed(_e, "config.mode_change_notice")
        return None
    notice = _valid_mode_notice(prev.get("notice")) if prev else None
    if notice and notice["new"] != cur_mode:
        notice = None
    if prev is not None:
        prev_ver = prev.get("version") if isinstance(prev.get("version"), str) else ""
        prev_mode = prev.get("mode") if prev.get("mode") in MODE_INFO else ""
        if prev_ver and cur_ver and prev_mode and prev_ver != cur_ver and cur_mode != prev_mode and not _person_chose_mode(cur_mode):
            notice = {"old": prev_mode, "new": cur_mode}
    state = {"version": cur_ver, "mode": cur_mode}
    if notice:
        state["notice"] = notice
    try:
        _write_mode_state(state)
    except Exception as _e:  # noqa: BLE001 - an unwritable folder never stops start-up
        swallowed(_e, "config.mode_change_notice")
        return None
    return notice


def _refresh_saved_mode(values: dict, path: Path) -> None:
    """Keep the remembered mode in step after saving the access mode, so an update never reports the person's own choice."""
    if not _is_live(path) or not any(k in values for k in ("MH_AGENT_PERMISSIONS", "MH_PERMISSION_MODE")) or _one_off_mode():
        return
    try:
        cur = permission_mode()
        prev = _read_mode_state()
        ver = prev.get("version") if prev and isinstance(prev.get("version"), str) and prev.get("version") else _app_version()
        state = {"version": ver, "mode": cur}
        notice = _valid_mode_notice(prev.get("notice")) if prev else None
        if notice and notice["new"] == cur:
            state["notice"] = notice
        _write_mode_state(state)
    except Exception as _e:  # noqa: BLE001 - never break saving settings
        swallowed(_e, "config._refresh_saved_mode")


def clean_key(k) -> str:
    """A key the way people paste it: in quotes, with a header name or "Bearer " in front, or with line breaks and
    zero-width characters in it. Nothing else is touched: dashes, dots, =, _ and any prefix (or none) stay."""
    k = str(k or "").strip()
    for _ in range(3):
        if len(k) >= 2 and (k[0], k[-1]) in {('"', '"'), ("'", "'"), ("`", "`"), ("\u201c", "\u201d"), ("\u2018", "\u2019")}:
            k = k[1:-1].strip()
    k = re.sub(r"^(?:(?:authorization|api-key|x-api-key|ocp-apim-subscription-key)\s*[:=]\s*)", "", k, flags=re.I)
    k = re.sub(r"^(?:bearer|token)\s+", "", k, flags=re.I)
    return re.sub(r"[\s\u200b-\u200f\u2060\ufeff]", "", k)


_WRITE_LOCK = __import__("threading").Lock()


def write(values: dict, path: Path | None = None) -> Path:
    """Update keys in place, keeping comments and unknown keys. One writer at a time, and the file is replaced in one
    step: two saves at once (two favourite stars clicked quickly) used to lose the API key."""
    path = path or config_path()
    if _is_live(path):
        values = _drop_locked(values)
    with _WRITE_LOCK, _file_lock(path.with_name(path.name + ".lock")):
        out = _write(values, path)
    _settle_endpoint(values, path)
    _refresh_saved_mode(values, path)
    return out


def update(fn, path: Path | None = None) -> Path:
    """Read-modify-write under the same lock as write(): `fn(current_values)` returns the keys to set. Two favourites
    starred together, or a star and a save, can no longer undo each other (M16-03)."""
    path = path or config_path()
    with _WRITE_LOCK, _file_lock(path.with_name(path.name + ".lock")):
        cur = _parse(decode_settings(path.read_bytes())[0].replace("\ufeff", "")) if path.exists() else {}
        changes = fn(cur) or {}
        if _is_live(path):
            changes = _drop_locked(changes)
        out = _write(changes, path) if changes else path
    _settle_endpoint(changes, path)
    _refresh_saved_mode(changes, path)
    return out


# The key and its address are one endpoint: saving either one decides both, so a saved key is never sent to an
# address the shell gave for another key, and a shell key never to an address saved for another.
ENDPOINT_PAIR = ("MESHPOOL_API_KEY", "MESHPOOL_BASE_URL")


def _is_live(path: Path) -> bool:
    try:
        return Path(path).resolve() == config_path().resolve()
    except OSError:
        return False


def _settle_endpoint(values: dict, path: Path) -> None:
    """After an explicit save, the endpoint names it wrote come from the settings file, not the shell: what the shell
    once gave for them is forgotten (the key and the address together, never one alone), and the process environment
    takes the saved values, marked as Meshpool's own copy, so the new key works on this first save and a later
    load_into_env(override=True) never records them as the shell's."""
    names = {k for k in values if k in ENDPOINT_NAMES}
    if names & set(ENDPOINT_PAIR):
        names |= set(ENDPOINT_PAIR)
    if not names:
        return
    for k in names:
        SHELL.pop(k, None)               # an explicit save replaces what the shell once gave for this name
    if not _is_live(path):
        return
    try:
        saved = read(path)
    except OSError:
        return
    for k in names:
        v = (saved.get(k) or "").strip()
        if v:
            os.environ[k] = v
            _INJECTED.add(k)
        else:                            # nothing saved: the shell's old value must not stand in for it
            os.environ.pop(k, None)
            _INJECTED.discard(k)


@__import__("contextlib").contextmanager
def _file_lock(lock: Path):
    """An exclusive lock across processes for one read-modify-write (the app, `meshpool login`, MCP servers)."""
    import time
    try:
        lock.parent.mkdir(parents=True, exist_ok=True)
        fh = open(lock, "a+b")
    except OSError:
        yield                                             # no lock file possible: same as before
        return
    with fh:
        try:
            if os.name == "nt":
                import msvcrt
                while True:
                    try:
                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
                        break
                    except OSError:
                        time.sleep(0.05)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        except OSError:
            pass
        try:
            yield
        finally:
            if os.name == "nt":
                import msvcrt
                try:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass


def _write(values: dict, path: Path) -> Path:
    lines = decode_settings(path.read_bytes())[0].replace("\ufeff", "").splitlines() if path.exists() else []
    done = set()
    for i, line in enumerate(lines):
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k = s.split("=", 1)[0].strip()
            if k in values:
                lines[i] = f"{k}={values[k]}"
                done.add(k)
    for k, v in values.items():
        if k not in done:
            lines.append(f"{k}={v}")
    _store(path, "\n".join(lines) + "\n")
    return path


def _store(path: Path, text: str) -> None:
    from meshpool_harness import fsio
    fsio.atomic_write_text(path, text, private=True)    # it holds API keys: owner-only from its first byte


_SECRET_NAME = re.compile(r"(API_?KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIALS?|PRIVATE_KEY|CONNECTION_STRING|DATABASE_URL)$", re.I)
_INJECTED: set = set()          # names Meshpool itself copied into the environment from its saved settings
# The endpoint names exactly as the user's own shell had them, kept apart from what load_into_env copies in from the file,
# so a key and the address it was set for can be told from a key and an address that came from different places.
ENDPOINT_NAMES = ("MESHPOOL_API_KEY", "MESHPOOL_BASE_URL", "MH_API_WIRE", "MH_AUTH_HEADER", "MH_AUTH_SCHEME",
                  "MESHPOOL_AZURE_API_VERSION", "MH_API_KIND", "MH_API_VERSION",
                  "OPENAI_API_KEY", "OPENAI_BASE_URL")
SHELL: dict = {k: os.environ[k].strip() for k in ENDPOINT_NAMES if os.environ.get(k, "").strip()}


# S-06/G-03: names whose value is a credential. Like Codex's shell_environment_policy (openai/codex, Apache-2.0), every
# variable matching one of these is dropped from what the agent's commands start with, unless MH_SHELL_ENV_ALLOW lists it.
_SECRET_WORDS = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH)", re.I)
_PROVIDER_ENV = frozenset({
    "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY",
    "MISTRAL_API_KEY", "DEEPSEEK_API_KEY", "XAI_API_KEY", "TOGETHER_API_KEY", "COHERE_API_KEY", "PERPLEXITY_API_KEY",
    "HF_TOKEN", "HUGGINGFACE_TOKEN", "GH_TOKEN", "GITHUB_TOKEN", "GITLAB_TOKEN", "NPM_TOKEN", "PYPI_TOKEN",
    "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AZURE_OPENAI_API_KEY", "DATABASE_URL",
    "SLACK_BOT_TOKEN", "STRIPE_SECRET_KEY", "SENTRY_AUTH_TOKEN", "NETLIFY_AUTH_TOKEN", "VERCEL_TOKEN"})
_SAFE_NAMES = frozenset({"SSH_AUTH_SOCK", "GPG_AGENT_INFO", "XAUTHORITY", "KEYBOARD", "TERM_SESSION_ID",
                         "SSH_AGENT_PID", "DBUS_SESSION_BUS_ADDRESS", "XDG_SESSION_ID"})


_SAFE_RX = re.compile(r"^(GIT_CONFIG_(KEY|VALUE)_\d+|GIT_(AUTHOR|COMMITTER)_\w+|\w*_TOKENS|\w*PUBLIC_?KEY\w*|\w*KEYBOARD\w*)$", re.I)


def is_secret_name(name: str) -> bool:
    n = str(name)
    if n.upper() in _PROVIDER_ENV:
        return True
    return n.upper() not in _SAFE_NAMES and not _SAFE_RX.match(n) and bool(_SECRET_WORDS.search(n))


def _shell_allow() -> set:
    raw = os.environ.get("MH_SHELL_ENV_ALLOW", "")
    if not raw:
        try:
            raw = str(read().get("MH_SHELL_ENV_ALLOW", ""))
        except Exception:  # noqa: BLE001
            raw = ""
    return {x.strip().upper() for x in re.split(r"[,\s;]+", raw) if x.strip()}


def scrub_env(env: dict) -> dict:
    """The environment for a command the agent runs: without any variable whose name looks like a credential (KEY,
    TOKEN, SECRET, PASSWORD, CREDENTIAL, AUTH, or a known provider's key), so `env` or a script the model writes cannot
    read them and send them to the model provider or into a log. MH_SHELL_ENV_ALLOW (comma separated names) lists the
    ones to keep (S-06, G-03). MCP servers do not pass through here: they get what their own config gives them."""
    allow = _shell_allow()
    for k in list(env):
        if k.upper() in allow:
            continue
        if k == "MESHPOOL_API_KEY" or is_secret_name(k) or (k in _INJECTED and (k in SECRET or _SECRET_NAME.search(k))):
            env.pop(k, None)
    return env


_KEY_SHAPES = re.compile(r"\b(?:sk-[A-Za-z0-9_\-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
                         r"xox[abprs]-[A-Za-z0-9\-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{30,}|"
                         r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,})")
_SECRET_ASSIGN = re.compile(r"\b([A-Za-z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH)[A-Za-z0-9_]*)"
                            r"([\"']?\s*[=:]\s*[\"']?)(?!\[redacted\])([A-Za-z0-9_\-+/=]{8,})(?![\w(\[])")


def redact_key_shapes(text):
    """Only the well-known key shapes (sk-..., ghp_..., AKIA...): safe to run over a whole JSON document."""
    return _KEY_SHAPES.sub("[redacted]", text) if isinstance(text, str) and len(text) >= 20 else text


def redact_secrets(text):
    """OSS-29: secret-looking values replaced by [redacted] before text is stored in a session file or a log."""
    if not isinstance(text, str) or len(text) < 8:
        return text
    text = _KEY_SHAPES.sub("[redacted]", text)
    return _SECRET_ASSIGN.sub(lambda m: m.group(1) + m.group(2) + "[redacted]", text)


# Names that belong to the running process, not to the settings: a line in the file must never replace them (C-09).
PROCESS_OWNED = frozenset({
    "PATH", "PATHEXT", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR", "SHELL", "USER",
    "LOGNAME", "COMSPEC", "SYSTEMROOT", "WINDIR", "PYTHONPATH", "PYTHONHOME", "PYTHONIOENCODING", "VIRTUAL_ENV",
    "LD_LIBRARY_PATH", "LD_PRELOAD", "DYLD_LIBRARY_PATH", "DYLD_INSERT_LIBRARIES", "MESHPOOL_HOME", "MESHPOOL_CONFIG",
    "MH_RUNS_DIR", "MH_PERMISSION_MODE", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"})


def load_into_env(override: bool = False) -> dict:
    """Copy config values into os.environ (shell values win unless override). An empty value clears what this
    function copied in before (so a cleared setting really is cleared (M16-01)."""
    vals = read()
    if "MH_PERMISSION_MODE" in vals:
        _OLDER_LINE[config_path()] = vals["MH_PERMISSION_MODE"]
    for k, v in vals.items():
        if k.upper() in PROCESS_OWNED:
            continue
        if v == "":
            if k in _INJECTED:
                os.environ.pop(k, None)
                _INJECTED.discard(k)
            continue
        if override and k in ENDPOINT_NAMES and os.environ.get(k) and k not in _INJECTED:
            SHELL[k] = os.environ[k].strip()           # the shell's own value, before the file's replaces it
        if override or k not in os.environ:
            os.environ[k] = v
            _INJECTED.add(k)
    try:                                      # a machine-wide policy wins over the shell too (policy.py)
        from meshpool_harness import policy as _POL
        for k, v in _POL.overrides().items():
            os.environ[k] = v
            _INJECTED.add(k)
            SHELL.pop(k, None)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "config.load_into_env")
    from meshpool_harness import bundled
    bundled.use_bundled_tools()               # packaged app: its own Node and Git come first on PATH (idempotent)
    try:
        from meshpool_harness.core import http as _h
        _h.use_system_trust()                 # the system's certificate store (a company proxy's CA), once
        _h.install_tls()                      # CA trust fallback (python.org macOS, a company proxy's CA)
    except Exception as _e:  # noqa: BLE001 - never block start-up
        swallowed(_e, "config.load_into_env")
    return vals


# ---------- local tools -------------------------------------------------------------------------------------------

def find_soffice() -> str | None:
    """LibreOffice for Office conversions. One resolver (office_runtime.py): MH_SOFFICE, the copy bundled in the app;
    never the customer's install in the packaged app."""
    from meshpool_harness import office_runtime
    return office_runtime.find_soffice()


_VERSIONS: dict = {}
_VERSIONS_LOCK = __import__("threading").Lock()


def program_version(exe: str, arg: str = "--version", timeout: float = 3) -> tuple[int, str] | None:
    """(exit code, first line of the output) of `exe arg`, or None when it cannot run. Kept per program file (its
    path, size and modification time): every new chat used to run python, node, git, go, cargo, java and docker again
    for a line that only changes when the program is reinstalled."""
    import subprocess
    try:
        real = os.path.realpath(exe)
        st = os.stat(real)
        key = (real, arg, st.st_size, st.st_mtime_ns, st.st_ino)
    except OSError:
        return None
    with _VERSIONS_LOCK:
        if key in _VERSIONS:
            return _VERSIONS[key]
    try:
        r = subprocess.run([exe, arg], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL,
                           creationflags=0x08000000 if os.name == "nt" else 0)
        lines = (r.stdout or r.stderr or "").strip().splitlines()
        got = (r.returncode, lines[0] if lines else "")
    except subprocess.TimeoutExpired:
        return None                                    # a slow start (a cold disk) is asked again next time
    except (OSError, ValueError, subprocess.SubprocessError):
        got = None
    with _VERSIONS_LOCK:
        _VERSIONS[key] = got
    return got


def find_bash() -> str | None:
    """A real bash for the agent's shell commands. On Windows: Git Bash, never WSL's System32 bash."""
    if os.environ.get("MH_BASH"):
        return os.environ["MH_BASH"]
    from meshpool_harness import bundled
    if os.name == "nt" and bundled.bundled_bash():
        return bundled.bundled_bash()                  # the Git that ships with Meshpool, never the customer's
    if bundled.packaged() and os.name == "nt":
        return None
    if os.name != "nt":
        return shutil.which("bash")                    # macOS: /bin/bash is part of the OS
    cands = []
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432"), r"C:\Program Files",
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        if base:
            cands.append(Path(base) / "Git" / "bin" / "bash.exe")
    for c in cands:
        if c.exists():
            return str(c)
    hit = shutil.which("bash")
    if hit and "system32" not in hit.lower():
        return hit
    return None


def system_check(probe: bool = True) -> list[dict]:
    """What is installed, and what each missing piece limits. probe=False (Settings): no network call; the context
    window row says what the endpoint already told this process, so the page opens without waiting on it (B12)."""
    rows = [{"name": "Python", "ok": sys.version_info >= (3, 10), "detail": sys.version.split()[0],
             "fix": "Install Python 3.10 or newer."}]
    rows.append({"name": "Shell", "ok": bool(find_bash()), "detail": find_bash() or "not found",
                 "fix": "Agents run shell commands. The Windows app includes one; for the terminal-only harness on "
                        "Windows, install Git for Windows (git-scm.com)."})
    from meshpool_harness import bundled
    git = bundled.bundled_git() if bundled.packaged() else shutil.which("git")
    rows.append({"name": "Git", "optional": True, "ok": bool(git),
                 "detail": (f"{git} (ships with meshpool)" if bundled.packaged() else git) if git else "not found",
                 "fix": ("Missing from this install; reinstall meshpool." if bundled.packaged() else
                         "Optional. Used to spot edited tests and for pull requests. On a Mac, run: xcode-select --install")})
    node = bundled.node_exe()
    rows.append({"name": "Node.js", "optional": True, "ok": bool(node),
                 "detail": (f"{node} (ships with meshpool)" if bundled.packaged() else node) if node else "not found",
                 "fix": ("Missing from this install; reinstall meshpool." if bundled.packaged() else
                         "Optional. Pi runs on Node.js (the app includes it); from the command "
                         "line, install Node.js 22 or newer.")})
    try:
        import playwright  # noqa: F401
        pw = True
    except ImportError:
        pw = False
    from meshpool_harness import bundled
    why = bundled.browser_needs_newer_macos()
    if why:                                 # the app opens on macOS 11, its Chromium needs 13
        rows.append({"name": "Browser use", "optional": True, "ok": False, "detail": "needs macOS 13 or later",
                     "fix": why})
    else:
        from meshpool_harness import browser_use as BU
        have = BU.find_playwright_chromium()
        if bundled.packaged() and not (pw and have):     # the app never downloads one: it ships inside it
            rows.append({"name": "Browser use", "optional": True, "ok": False,
                         "detail": "the browser that ships with meshpool is missing",
                         "fix": "Missing from this install; reinstall meshpool."})
        else:
            rows.append({"name": "Browser use", "ok": True,
                         "detail": (f"ready ({have})" if pw and have else "sets itself up the first time it is used"),
                         "fix": "To do it now, run: meshpool install-browser"})
    try:
        from meshpool_harness.agent import computer_mcp_server as CU
        st = CU.computer_status()
        rows.append({"name": "Computer use", "optional": True, "ok": st["ready"],
                     "detail": "ready" if st["ready"] else st["summary"],
                     "fix": " ".join(f"{i['name']}: {i['fix']}" for i in st["items"] if i["fix"])})
    except Exception as e:  # noqa: BLE001  a failing probe must never break the settings page
        rows.append({"name": "Computer use", "optional": True, "ok": False, "detail": f"check failed ({e})", "fix": ""})
    from meshpool_harness import office_runtime
    lo = office_runtime.describe()
    rows.append({"name": "LibreOffice", "optional": True, "ok": bool(lo["path"]),
                 "detail": f"{lo['path']} ({lo['note']})" if lo["path"] else lo["note"],
                 "fix": "Optional. meshpool uses only its own LibreOffice (the copy inside the app), never one you "
                        "installed. With it, meshpool checks spreadsheet formula results, "
                        "renders slides to review them and converts Office files. Files are complete without it."})
    rows.extend(_bundled_program_rows(bundled))
    rows.append({"name": "Slide icons", "optional": True, "ok": True, "detail": "built in",
                 "fix": "Not needed: icons ship pre-rendered with meshpool."})
    try:                                    # the model's context window and where that number came from
        from meshpool_harness.core import context as _ctx
        # Shown in Settings: plain words, not "context 1,000k (from provider); older steps are summarized above 120k".
        plain = re.sub(r"^context (\S+) \(([^)]+)\); older steps are summarized above (\S+) tokens$",
                       r"Up to \1 tokens per chat (\2). Past \3, older steps are summed up to make room.",
                       _ctx.describe(probe_endpoint=True if probe else "cache"))
        rows.append({"name": "Context window", "optional": True, "ok": True, "detail": plain,
                     "fix": "Set MESHPOOL_CONTEXT_WINDOW (tokens) if this is wrong for your model."})
    except Exception as _e:  # noqa: BLE001 - a check must report, not crash
        swallowed(_e, "config.system_check")
    return rows


def _bundled_program_rows(bundled) -> list[dict]:
    """ffmpeg, pandoc and notebooks, each with the version that is really there. In the app they are
    Meshpool's own copies (vendor/); a source or terminal install may use the ones on PATH. A probe that fails shows as a
    row that says so; it never breaks the settings page."""
    rows = []
    for name, label, uses in (("ffmpeg", "ffmpeg", "converts audio and video"),
                              ("pandoc", "pandoc", "converts documents between Markdown, HTML, Word, EPUB and more")):
        try:
            mine = bundled.bundled_program(name)
            exe = mine if (mine or bundled.packaged()) else shutil.which(name)
            why = bundled.ffmpeg_needs_newer_macos() if name == "ffmpeg" and exe else ""
            ver = bundled.program_version(exe, "-version" if name == "ffmpeg" else "--version") if exe and not why else ""
            if why:
                rows.append({"name": label, "optional": True, "ok": False, "detail": "needs macOS 12 or later", "fix": why})
            elif exe:
                tail = " (ships with meshpool)" if mine else ""
                rows.append({"name": label, "optional": True, "ok": bool(ver),
                             "detail": f"{ver or 'found but did not start'} at {exe}{tail}",
                             "fix": "Missing from this install; reinstall meshpool." if not ver and bundled.packaged() else
                                    f"Optional. {label} {uses}."})
            else:
                rows.append({"name": label, "optional": True, "ok": False, "detail": "not found",
                             "fix": ("Missing from this install; reinstall meshpool." if bundled.packaged() else
                                     f"Optional. {label} {uses}. The desktop app includes it; for a terminal install, "
                                     "install it with your package manager.")})
        except Exception as e:  # noqa: BLE001
            rows.append({"name": label, "optional": True, "ok": False, "detail": f"check failed ({e})", "fix": ""})
    try:
        from importlib import metadata
        have = {}
        for pkg in ("nbformat", "nbconvert", "ipykernel"):
            try:
                have[pkg] = metadata.version(pkg)
            except metadata.PackageNotFoundError:
                pass
        ok = len(have) == 3
        rows.append({"name": "Notebooks", "optional": True, "ok": ok,
                     "detail": ", ".join(f"{k} {v}" for k, v in have.items()) if have else "not installed",
                     "fix": "" if ok else ("Missing from this install; reinstall meshpool." if bundled.packaged() else
                                           "The desktop app includes them. In a terminal install: pip install nbformat "
                                           "nbconvert ipykernel")})
    except Exception as e:  # noqa: BLE001
        rows.append({"name": "Notebooks", "optional": True, "ok": False, "detail": f"check failed ({e})", "fix": ""})
    return rows


def packaged() -> bool:
    """True inside the installed app (Meshpool.app or the Windows install), where Python is Meshpool's own. A
    command-line install (its own venv, or the launcher the installers write) is not the app, even when it
    downloaded its own Python."""
    if (APP.parent / "venv").is_dir() or (APP / "meshpool_launch.py").exists():
        return False
    return (APP.parent / "python").is_dir() or (APP.parent / "runtime").is_dir()


def _windows_locale_name() -> str:
    """The Windows user locale ("de-DE"), or "" when it cannot be read."""
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(85)
        if ctypes.windll.kernel32.GetUserDefaultLocaleName(buf, 85):
            return buf.value
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "config._windows_locale_name")
    return ""


def msys_lang(env: dict, nt: bool | None = None, locale_name=_windows_locale_name) -> dict:
    """Git Bash's /etc/profile.d/lang.sh runs /usr/bin/locale when LC_ALL, LC_CTYPE and LANG are all unset, as they
    are on Windows. MinGit (the bundled Git) has no locale program, so every login shell printed "lang.sh: line 19:
    /usr/bin/locale: No such file or directory" into the command's output. LANG is set here the way that program sets
    it: the Windows user locale, UTF-8 ("de_DE.UTF-8"), else C.UTF-8. A locale the user set is never changed."""
    if not (os.name == "nt" if nt is None else nt) or any(env.get(k) for k in ("LC_ALL", "LC_CTYPE", "LANG")):
        return env
    name = locale_name() or ""
    env["LANG"] = name.replace("-", "_") + ".UTF-8" if re.fullmatch(r"[a-z]{2,3}-[A-Z]{2}", name) else "C.UTF-8"
    return env


def cache_dir(env: dict | None = None, platform: str | None = None) -> Path:
    """meshpool's per-user cache folder, never inside the app: macOS ~/Library/Caches/meshpool, Windows
    %LOCALAPPDATA%\\meshpool\\cache, else $XDG_CACHE_HOME/meshpool (~/.cache/meshpool)."""
    env = os.environ if env is None else env
    plat = platform or sys.platform
    home_dir = Path(env.get("HOME") or Path.home())
    if plat == "darwin":
        return home_dir / "Library" / "Caches" / "meshpool"
    if plat.startswith("win"):
        base = env.get("LOCALAPPDATA") or str(home_dir / "AppData" / "Local")
        return Path(base) / "meshpool" / "cache"
    return Path(env.get("XDG_CACHE_HOME") or home_dir / ".cache") / "meshpool"


def pycache_dir(env: dict | None = None, platform: str | None = None) -> Path:
    """Where Python run from the agent's shell keeps its bytecode (PYTHONPYCACHEPREFIX): the app's own folder is
    signed (macOS checks every file in it), so nothing may ever be written there (audit 0.0.21, B1)."""
    return cache_dir(env, platform) / "pycache"


def bundled_python_dirs() -> list[str]:
    """The folders of the app's own Python that hold programs: python/bin (macOS, Linux), runtime and runtime/Scripts
    (Windows). Only those that exist."""
    root = APP.parent
    cands = [root / "python" / "bin", root / "runtime", root / "runtime" / "Scripts"]
    if sys.executable:
        cands.append(Path(sys.executable).parent)
    return list(dict.fromkeys(str(p) for p in cands if p.is_dir()))


_SHIM: dict = {}


def bundled_python() -> str:
    """The app's own python3 (the launcher hands it over as MESHPOOL_PYTHON; else the running interpreter)."""
    py = os.environ.get("MESHPOOL_PYTHON") or ""
    return py if py and os.path.isfile(py) else (sys.executable or "")


def python_shim_dir(env: dict | None = None) -> str:
    """A folder in the user's cache with `python3` and `python` programs that start the app's own Python, or "" when
    it cannot be made (Windows, an unwritable cache). The agent's shell gets this folder first on PATH instead of the
    app's python/bin, so `python3` still has the app's packages (openpyxl, python-pptx, pandas: the office skills need
    them) while pip, pytest and ruff are the user's own and nothing the shell runs can write into the signed app.
    The program also turns off pip installs outside a virtual environment, which would write into the app."""
    if os.name == "nt":
        return ""
    py = bundled_python()
    if not py:
        return ""
    d = cache_dir(env) / "bin"
    body = ("#!/bin/sh\n# meshpool's own Python for the agent's shell. Made by meshpool; it is made again when missing.\n"
            "PIP_REQUIRE_VIRTUALENV=1; export PIP_REQUIRE_VIRTUALENV\n"
            f"exec '{py}' \"$@\"\n")
    if _SHIM.get(str(d)) == body and all((d / n).is_file() for n in ("python3", "python")):
        return str(d)
    if "'" in py:
        return ""
    try:
        d.mkdir(parents=True, exist_ok=True)
        for n in ("python3", "python"):
            p = d / n
            try:
                same = p.read_text(encoding="utf-8") == body
            except OSError:
                same = False
            if not same:
                tmp = d / f".{n}.{os.getpid()}.tmp"
                tmp.write_text(body, encoding="utf-8")
                tmp.chmod(0o755)
                os.replace(tmp, p)
            elif not os.access(p, os.X_OK):
                p.chmod(0o755)
    except OSError:
        return ""
    _SHIM[str(d)] = body
    return str(d)


_OFFICE_BIN: dict = {}


def office_launcher_dir(env: dict | None = None) -> str:
    """A folder in the user's cache with `soffice` and `libreoffice` programs that run meshpool's LibreOffice through
    soffice_cli.py (a fresh profile and a clean environment for every command, as Hermes Agent's skills do), or ""
    when it cannot be made. It goes on every agent's PATH in place of LibreOffice's own program folder, which also
    holds LibreOffice's python (python.exe on Windows) that a `python` typed in the shell would otherwise run.
    Windows gets .cmd programs for cmd and PowerShell and plain ones for Git Bash."""
    py = bundled_python()
    script = APP / "meshpool_harness" / "soffice_cli.py"
    if not py or not script.is_file():
        return ""
    d = cache_dir(env) / "office-bin"
    if os.name == "nt":
        fpy, fscript = py.replace("\\", "/"), str(script).replace("\\", "/")
        if '"' in py or '"' in str(script):
            return ""
        files = {f"{n}.cmd": f'@echo off\r\nrem meshpool\'s LibreOffice for the agents. Made by meshpool.\r\n'
                             f'"{py}" -E -s -B "{script}" %*\r\n' for n in ("soffice", "libreoffice")}
        files.update({n: f'#!/bin/sh\n# meshpool\'s LibreOffice for the agents. Made by meshpool.\n'
                         f'exec "{fpy}" -E -s -B "{fscript}" "$@"\n' for n in ("soffice", "libreoffice")})
    else:
        if "'" in py or "'" in str(script):
            return ""
        files = {n: "#!/bin/sh\n# meshpool's LibreOffice for the agents (a fresh profile for every command). Made by "
                    f"meshpool; it is made again when missing.\nexec '{py}' -E -s -B '{script}' \"$@\"\n"
                 for n in ("soffice", "libreoffice")}
    if _OFFICE_BIN.get(str(d)) == files and all((d / n).is_file() for n in files):
        return str(d)
    try:
        d.mkdir(parents=True, exist_ok=True)
        for n, body in files.items():
            p = d / n
            try:
                same = p.read_text(encoding="utf-8") == body
            except OSError:
                same = False
            if not same:
                tmp = d / f".{n}.{os.getpid()}.tmp"
                tmp.write_text(body, encoding="utf-8", newline="")
                tmp.chmod(0o755)
                os.replace(tmp, p)
            elif os.name != "nt" and not os.access(p, os.X_OK):
                p.chmod(0o755)
    except OSError:
        return ""
    _OFFICE_BIN[str(d)] = files
    return str(d)


def user_path(path: str, env: dict | None = None) -> str:
    """PATH for the agent's shell in the app: the app's own python folders are taken out, the python3 program in the
    user's cache (python_shim_dir) goes first, and only when that cannot be made do the app's folders come back, last."""
    own = set(bundled_python_dirs())
    parts = [p for p in dict.fromkeys((path or "").split(os.pathsep)) if p and p not in own]
    shim = python_shim_dir(env)
    if shim:
        return os.pathsep.join([shim] + [p for p in parts if p != shim])
    if os.name == "nt":                     # no signed bundle on Windows: the app's runtime stays where it was
        return path
    return os.pathsep.join(parts + [p for p in bundled_python_dirs() if p not in parts])


def user_env(base: dict | None = None) -> dict:
    """Environment for the user's own commands (the agent's shell, the terminal panel). Inside the app, drop the
    variables that point Python at Meshpool's bundled runtime, so the user's python3, pip and tools behave as in
    their own terminal. Bytecode goes to the user's cache (PYTHONPYCACHEPREFIX) whichever Python runs, so even the
    app's own Python called by its full path never writes into the signed app (B1), and the app's python/bin is not
    first on PATH (user_path)."""
    env = scrub_env(dict(os.environ if base is None else base))
    if packaged():
        for k in ("PYTHONHOME", "PYTHONPATH", "PYTHONNOUSERSITE", "PYTHONPYCACHEPREFIX", "PYTHONDONTWRITEBYTECODE",
                  "PYTHONEXECUTABLE", "__PYVENV_LAUNCHER__"):
            env.pop(k, None)
        env["PYTHONPYCACHEPREFIX"] = str(pycache_dir(env))
        try:                                # made now, so the command sandbox lets Python write there (sandbox.py)
            os.makedirs(env["PYTHONPYCACHEPREFIX"], exist_ok=True)
        except OSError:
            pass
        if "PATH" in env or os.name != "nt":
            env["PATH"] = user_path(env.get("PATH", ""), env)
        shim = python_shim_dir(env)
        if shim and env.get("MESHPOOL_PYTHON"):
            env["MESHPOOL_PYTHON"] = str(Path(shim) / "python3")
    return env


def effective_mode(mode) -> str:
    """The access mode an agent works in right now: the chat's own (ask, edits, auto, skip, bypass), or Skip permissions in
    every chat while "Dangerously skip all permissions" is on. Never above a machine-wide policy's limit."""
    m = normalize_mode(mode, "ask") or "ask"
    if m not in SKIP_MODES and skip_all_permissions():
        m = normalize_mode("skip", "ask") or m
    return m


def skip_all_permissions() -> bool:
    """"Dangerously skip all permissions" (Settings, MH_DANGEROUSLY_SKIP_PERMISSIONS, or the terminal's
    --dangerously-skip-permissions): every chat runs in Skip permissions (MODE_INFO["skip"]: nothing ordinary asks,
    only the destruction core/dangerous.py lists). An environment value for this process wins."""
    v = os.environ.get("MH_DANGEROUSLY_SKIP_PERMISSIONS")
    if v is None:
        try:
            v = read().get("MH_DANGEROUSLY_SKIP_PERMISSIONS", "0")
        except Exception:  # noqa: BLE001 - an unreadable config never turns it on
            v = "0"
    return str(v).strip().lower() in ("1", "true", "yes", "on")
