"""Did this step reach anyone outside the computer? A call that was cut off half-way may have gone through: a mail, a
post, a payment, a push. Looking again or writing a file in the project again does no harm; those do.

Read by Agent._repair (what the history says of a call that was stopped) and by ui/carry_on.py (Try again asks the
person before such a step is done a second time). It never refuses anything."""
from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

from meshpool_harness.core import permrules as PR

# meshpool's own servers that work on this computer or only look things up
_HOME = ("mcp__meshpool_office__", "mcp__meshpool_assistant__", "mcp__meshpool_tools__", "mcp__meshpool_web__",
         "mcp__meshpool_resources__")
_SHELLS = ("bash", "bash_many", "bash_start", "shell", "exec_command", "probe", "trace")
# programs that send when they run, and the ones that do so with certain words only
_SENDERS = set("mail mailx sendmail mutt msmtp swaks osascript lp lpr ssh sftp ftp telnet nc ncat netcat psql mysql hub".split())
_CLOUD = set("aws gcloud gsutil az kubectl helm terraform rclone stripe gh glab vercel netlify wrangler fly flyctl supabase firebase "
             "heroku railway serverless sls cdk pulumi amplify surge eas doctl ansible-playbook".split())
_RUNNERS = set("npm pnpm yarn bun make gmake just task rake gradle gradlew mvn mvnw ant cargo dotnet docker podman composer poetry uv "
               "twine gem flit hatch nuget invoke".split())
_LOOK_WORD = re.compile(r"^(?:view|list|ls|get|show|describe|status|diff|logs?|top|version|--version|-v|plan|validate|template|help|--help|-h|search|"
                        r"watch|checks|checkout|clone|download|browse|explain|whoami|dev|build|login|test|start|init|synth|lint|fmt|"
                        r"(?:get|list|describe)-[\w-]+)$", re.I)
_SEND_WORD = re.compile(r"(?:^|[:_/-])(?:deploy|publish|release|push|upload|send|notify|ship)(?:$|[:_/-])", re.I)
_WRAPPERS = set("sudo env nohup time nice exec command builtin xargs eval npx bunx pnpx uvx stdbuf caffeinate then do else if while".split())
_INTERPRETERS = re.compile(r"^(?:python[\d.]*|py|node|deno|tsx|ts-node|ruby|perl|php|pwsh|powershell)$", re.I)
_SHELL_PROG = re.compile(r"^(?:ba|z|da|k)?sh$")
_SCRIPT = re.compile(r"\.(?:py|js|mjs|cjs|ts|sh|bash|rb|pl|php|ps1|bat|cmd)$", re.I)
_IN_CODE = re.compile(r"\b(?:requests|httpx|aiohttp|smtplib|urllib|http\.client|socket|paramiko|boto3|telegram|slack_sdk|twilio|"
                      r"sendgrid|stripe|nodemailer|axios|websockets?)\b|\bfetch\s*\(|\b(?:git|npm|twine|gh)\b.{0,12}\b(?:push|publish|upload)\b|"
                      r"\bSend-MailMessage\b|\bInvoke-(?:RestMethod|WebRequest)\b[^\n]*-Method\s+(?:Post|Put|Patch|Delete)\b", re.I)
_LOCAL = re.compile(r"^(?:https?://)?(?:localhost|127\.\d+\.\d+\.\d+|0\.0\.0\.0|\[::1\])(?::\d+)?(?:[/?]|$)", re.I)


def _segments(cmd: str) -> list:
    """The simple commands in a shell line, each as its words; quoted text stays one word."""
    text = str(cmd or "").replace("\\\n", " ")
    lex = shlex.shlex(text, posix=True, punctuation_chars=";&|()\n")
    lex.whitespace, lex.whitespace_split, lex.commenters = " \t\r", True, ""
    out, cur = [], []
    try:
        for w in lex:
            if w and not w.strip(";&|()\n"):
                out.append(cur)
                cur = []
            else:
                cur.append(w)
    except ValueError:                                  # a quote that never closes
        return [x.split() for x in re.split(r"[;&|()\n]+", text) if x.split()]
    return [x for x in [*out, cur] if x]


def _reads_code(path: str, root, cwd, depth: int) -> bool:
    """A script that sends, or that cannot be read: nobody knows what it did. A module beside it counts too."""
    try:
        f = Path(path).expanduser()
        f = f if f.is_absolute() else Path(cwd or root) / f
        body = f.read_text(encoding="utf-8", errors="replace")[:400_000]
    except OSError:
        return True
    if f.suffix.lower() in (".sh", ".bash") and depth < 3:
        return command_leaves(body, root, cwd, depth + 1)
    if _IN_CODE.search(body):
        return True
    near = [f.parent / (m.replace(".", "/") + ".py") for m in re.findall(r"^\s*(?:from|import)\s+([\w.]+)", body, re.M)]
    return depth < 2 and f.suffix.lower() == ".py" and any(n.is_file() and _reads_code(str(n), root, cwd, depth + 1) for n in near)


def _sends(w: list, root, cwd, depth: int) -> bool:
    """One simple command, as its words."""
    while w:                                            # what only stands in front: A=1, sudo, env, timeout 5, npx
        head = re.sub(r"\.(?:exe|cmd|bat)$", "", w[0].replace("\\", "/").rsplit("/", 1)[-1], flags=re.I)
        if re.match(r"^\w+=", w[0]) or head in _WRAPPERS:
            if head == "eval":
                return command_leaves(" ".join(w[1:]), root, cwd, depth + 1) if depth < 3 else True
            w = w[1:]
        elif head == "timeout":
            w = w[2:]
        elif w[0].startswith("-") or w[0] in ("$", "{", "}", "!"):
            w = w[1:]
        else:
            break
    if not w:
        return False
    args = w[1:]
    words = [a for a in args if not a.startswith("-")]
    if head == "git":
        while args and args[0].startswith("-"):         # git -C dir push, git -c a=b push
            args = args[2:] if args[0] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else args[1:]
        return bool(args) and (args[0] in ("push", "send-email", "request-pull", "p4") or args[:2] in (["lfs", "push"], ["svn", "dcommit"]))
    if head in ("curl", "wget", "http", "https", "xh"):
        if any(_LOCAL.match(a) for a in words) and not any(re.match(r"https?://", a) and not _LOCAL.match(a) for a in words):
            return False
        line = " ".join(args)
        if head in ("curl", "wget"):
            if re.search(r"(?:^|\s)(?:-G|--get)(?:\s|$)", line) and not re.search(r"-X|--request", line):
                return False
            how = re.search(r"(?:^|\s)-[a-zA-Z]*X\s*([A-Za-z]+)|--(?:request|method)[ =]([A-Za-z]+)", line)
            return bool(how and (how[1] or how[2]).upper() not in ("GET", "HEAD", "OPTIONS")) or \
                bool(re.search(r"(?:^|\s)(?:-[a-zA-Z]*[dFT](?:[@\s'\"{]|\w|$)|--(?:data|form|upload|json|post|body))", line))
        return any(a in ("POST", "PUT", "PATCH", "DELETE") or re.match(r"^[\w-]+:?=[^=]", a) for a in args)
    if head in ("scp", "rsync"):
        return bool(words) and ":" in words[-1] and not re.match(r"^[A-Za-z]:[\\/]", words[-1])
    if head in _CLOUD:
        if head in ("gh", "glab") and words[:1] == ["api"]:
            return bool(re.search(r"(?:^|\s)(?:-X|--method|-f|-F|--field|--raw-field|--input)", " ".join(args)))
        return not any(_LOOK_WORD.match(a) for a in (words[:3] or args[:1]))
    if head in ("psql", "mysql") and re.search(r"(?:^|\s)-[ceE]\s*(?:select|show|explain|describe|\\\\)", " ".join(args), re.I):
        return False                                    # a query that only looks
    if head in _SENDERS or _SEND_WORD.search(re.sub(r"\.\w+$", "", head)) and not Path(cwd or root, w[0]).is_file():
        return "--help" not in args
    if head in _RUNNERS:
        return any(_SEND_WORD.search(a) for a in words[:3])
    if _SHELL_PROG.match(head) and "-c" in [a[:1] + a[-1:] for a in args if a.startswith("-") and not a.startswith("--")]:
        return depth >= 3 or command_leaves(words[0] if words else "", root, cwd, depth + 1)
    if _INTERPRETERS.match(head):
        if "-m" in args[:3]:                            # python -m twine upload: the module is the program
            rest = args[args.index("-m") + 1:]
            local = Path(cwd or root, (rest[0] if rest else "").replace(".", "/") + ".py")
            return _reads_code(str(local), root, cwd, depth) if local.is_file() else _sends(rest, root, cwd, depth + 1)
        if any(a in ("-c", "-e", "-p", "--eval", "-Command", "-") for a in args[:3]) or not words:
            return bool(_IN_CODE.search(" ".join(args)))
        if not _SCRIPT.search(words[0]):
            return bool(_IN_CODE.search(" ".join(args)))
        return _reads_code(words[0], root, cwd, depth)
    if _SHELL_PROG.match(head):
        return bool(words) and _reads_code(words[0], root, cwd, depth)
    return bool(_SCRIPT.search(w[0]) and re.match(r"^(?:\.{0,2}[\\/]|~|[A-Za-z]:)", w[0]) and _reads_code(w[0], root, cwd, depth))


def command_leaves(cmd: str, root, cwd=None, depth: int = 0) -> bool:
    """A command that may have sent something: it pushes, posts, deploys or mails, or runs a script that does. Building,
    testing, fetching and looking do not count, nor does a request to this computer itself."""
    text = str(cmd or "")
    segs = _segments(text)
    if any(_sends(list(w), root, cwd, depth) for w in segs):
        return True
    # code handed to an interpreter in a heredoc is not a command line of its own
    return "<<" in text and any(_INTERPRETERS.match(Path(x).name) for w in segs for x in w[:2]) and bool(_IN_CODE.search(text))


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
        return bool("mcp__" in code or _IN_CODE.search(code))
    return n == "delegate_task" and _has_connector(mcp)      # a helper can use the connectors too


def _has_connector(mcp) -> bool:
    return any(not str(k).replace("-", "_").startswith(_HOME) for k in (getattr(mcp, "map", None) or {}))


STOPPED = ("Stopped while it was running: this call may or may not have gone through. Do not assume either way, and do not "
           "do it again unless you have checked that it did not go through or the user says so.")
STOPPED_HERE = "Not finished: stopped while it was running. If it writes a file, look at what is there before you run it again."
# what a result says when nobody knows: ours, the one after a crash (core.RESUMED_UNKNOWN), a command that Stop ended
_NOT_KNOWN = (STOPPED[:40], "Result lost: the app closed while", "[stopped by the user]")
_NOT_THE_PERSON = ("[meshpool]", "[Added by the user", "Image returned by")


def stopped_note(name: str, args: dict, root, mcp=None) -> str:
    """What the history says of a call that had started when the turn was stopped. "Not run" was untrue for a mail that
    was out, and the model sent it again."""
    try:
        return STOPPED if leaves(name, args, root, mcp) else STOPPED_HERE
    except Exception:  # noqa: BLE001 - not known: the careful words
        return STOPPED


def unsure(messages: list, root, mcp=None) -> list:
    """[(name, args)] of the calls since the person's last message whose result nobody knows and that may have left the
    computer. Read from the history, so it holds after Stop, after a crash and in a chat opened again."""
    lost, calls = [], {}
    for m in reversed([m for m in messages or [] if isinstance(m, dict)]):
        text = m.get("content")
        text = str(text[0].get("text") or "") if isinstance(text, list) and text and isinstance(text[0], dict) else str(text or "")
        if m.get("role") == "user" and not text.lstrip().startswith(_NOT_THE_PERSON):
            break
        if m.get("role") == "tool" and any(x in text for x in _NOT_KNOWN):
            lost.insert(0, m.get("tool_call_id"))
        for c in m.get("tool_calls") or []:
            f = c.get("function") or {}
            try:
                args = json.loads(f.get("arguments") or "{}")
            except (ValueError, TypeError):
                args = {}
            calls[c.get("id")] = (str(f.get("name") or ""), args if isinstance(args, dict) else {})
    return [calls[i] for i in lost if i in calls and leaves(*calls[i], root, mcp)]
