"""Did this step reach anyone outside the computer? A call that was cut off half-way may have gone through: a mail, a
post, a payment, a push. Looking again or writing a file in the project again does no harm; those do.

Read by Agent._repair (what the history says of a call that was stopped) and by ui/carry_on.py (Try again asks the
person before such a step is done a second time). It never refuses anything."""
from __future__ import annotations

import re
from pathlib import Path

from meshpool_harness.core import permrules as PR

# meshpool's own servers that work on this computer or only look things up
_HOME = ("mcp__meshpool_office__", "mcp__meshpool_assistant__", "mcp__meshpool_tools__", "mcp__meshpool_web__",
         "mcp__meshpool_resources__")
_SHELLS = ("bash", "bash_many", "bash_start", "shell", "exec_command", "probe", "trace")
# network commands that only bring something in
_FETCHES = re.compile(
    r"\bgit\s+(?:clone|fetch|pull|ls-remote|submodule|remote\s+update)\b"
    r"|\b(?:pip3?|python3?\s+-m\s+pip|uv\s+pip|npm|pnpm|yarn|bun|brew|apt|apt-get|dnf|yum|gem|cargo|go|composer|poetry|pipx|conda)"
    r"\s+(?:i|ci|install|add|get|download|update|upgrade)\b"
    r"|\bwget\b(?![^;&|\n]*--(?:post|method|body))"
    r"|\bcurl\b(?![^;&|\n]*\s(?:-[a-zA-Z]*[dFTX]|--(?:data|form|upload|json|request)))", re.I)
_SENDS = re.compile(
    r"(?:^|[;&|(`\n]\s*)(?:sudo\s+)?(?:mail|mailx|sendmail|mutt|msmtp|swaks|osascript|lpr?|aws|gcloud|gsutil|az|kubectl|helm|terraform|twine|"
    r"vercel|netlify|heroku|flyctl|firebase|rclone|stripe|psql|mysql)(?=$|[\s;&|)])", re.I)
_SCRIPT = re.compile(r"(?:^|[\s'\"/=])((?:[\w.~/\\-]+)\.(?:py|js|mjs|cjs|ts|sh|bash|rb|pl|php|ps1|bat|cmd))\b", re.I)
_RUNS = re.compile(r"\b(?:python[\d.]*|py|node|deno|bun|tsx|ts-node|bash|sh|zsh|ruby|perl|php|pwsh|powershell)\s|(?:^|[;&|\n]\s*)\.?[\\/]", re.I)
_IN_SCRIPT = re.compile(r"\b(?:requests|httpx|aiohttp|smtplib|urllib|http\.client|socket|paramiko|boto3|telegram|slack_sdk|"
                        r"twilio|sendgrid|stripe|nodemailer|axios|websockets?)\b|\bfetch\s*\(", re.I)


def command_leaves(cmd: str, root, cwd=None) -> bool:
    """A command that may have sent something: it uses the network for more than fetching, or runs a script that
    does. A script that is not there to be read counts: nobody knows what it did."""
    text = PR.commit_message_inert(str(cmd or ""))
    if _SENDS.search(text) or PR.NETWORK.search(_FETCHES.sub(" ", text)):
        return True
    for name in _SCRIPT.findall(text) if _RUNS.search(text) else ():
        try:
            f = Path(name).expanduser()
            body = (f if f.is_absolute() else Path(cwd or root) / f).read_text(encoding="utf-8", errors="replace")[:400_000]
        except OSError:
            return True
        if _IN_SCRIPT.search(body) or _SENDS.search(body) or PR.NETWORK.search(_FETCHES.sub(" ", body)):
            return True
    return False


def _looks_only(name: str, mcp=None) -> bool:
    """A connector's tool that only reads: the server says so, else by its name (agent/mcp.read_only_tools)."""
    from meshpool_harness.agent.mcp import read_only_tools
    try:
        ann = mcp.annotations(name) if hasattr(mcp, "annotations") else {}
    except Exception:  # noqa: BLE001 - no hints: the name decides
        ann = {}
    return bool(read_only_tools([{"name": str(name).split("__", 2)[-1], "annotations": ann}]))


def leaves(name: str, args: dict, root, mcp=None, is_mcp: bool | None = None) -> bool:
    """May this call, once started, have done something outside the computer?"""
    n = str(name or "").replace("-", "_")
    args = args if isinstance(args, dict) else {}
    if n.startswith(_HOME):
        return n.endswith("__run_subtasks") and _has_connector(mcp)
    if n.startswith("mcp__") or is_mcp:
        return not _looks_only(name, mcp)
    if n in _SHELLS:
        cwd = args.get("workdir") if isinstance(args.get("workdir"), str) else None
        return any(command_leaves(c, root, cwd) for c in PR.commands_of(n, args))
    if n == "run_code":
        code = str(args.get("code") or "")
        return bool("mcp__" in code or _IN_SCRIPT.search(code) or PR.NETWORK.search(_FETCHES.sub(" ", code)))
    return n == "delegate_task" and _has_connector(mcp)      # a helper can use the connectors too


def _has_connector(mcp) -> bool:
    return any(not str(k).replace("-", "_").startswith(_HOME) for k in (getattr(mcp, "map", None) or {}))


STOPPED = ("Stopped while it was running: this call may or may not have gone through. Do not assume either way, and do not "
           "do it again unless you have checked that it did not go through or the user says so.")
STOPPED_HERE = "Not finished: stopped while it was running. If it writes a file, look at what is there before you run it again."


def stopped_note(name: str, args: dict, root, mcp=None) -> str:
    """What the history says of a call that had started when the turn was stopped. "Not run" was untrue for a mail that
    was out, and the model sent it again."""
    try:
        return STOPPED if leaves(name, args, root, mcp) else STOPPED_HERE
    except Exception:  # noqa: BLE001 - not known: the careful words
        return STOPPED
