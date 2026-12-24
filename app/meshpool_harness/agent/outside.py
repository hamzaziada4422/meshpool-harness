"""Did this step reach anyone outside the computer? A call that was cut off half-way may have gone through: a mail, a
post, a payment, a push. Looking again or writing a file in the project again does no harm; those do.

Read by Agent._repair (what the history says of a call that was stopped) and by ui/carry_on.py (Try again asks the
person before such a step is done a second time). It never refuses anything."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from meshpool_harness.core import permrules as PR
from meshpool_harness.core import wincmd as WC

# meshpool's own servers that work on this computer or only look things up
_HOME = ("mcp__meshpool_office__", "mcp__meshpool_assistant__", "mcp__meshpool_tools__", "mcp__meshpool_web__",
         "mcp__meshpool_resources__")
_SHELLS = ("bash", "bash_many", "bash_start", "shell", "exec_command", "probe", "trace")
# programs that send when they run, and the ones that do so with certain words only
_SENDERS = set("mail mailx sendmail mutt msmtp swaks osascript lp lpr ssh sftp ftp lftp telnet nc ncat netcat psql mysql redis-cli mongosh "
               "mongo ntfy slack".split())
_CLOUD = set("aws gcloud gsutil az kubectl helm terraform rclone stripe gh glab hub vercel netlify wrangler fly flyctl supabase firebase "
             "heroku railway serverless sls cdk pulumi amplify surge eas doctl ansible-playbook".split())
# one command per line (docker build ...), and the ones that take several tasks (make build deploy, npm run deploy)
_ONE_VERB = set("cargo dotnet docker podman composer poetry uv twine gem flit hatch nuget pip pip3".split())
_TASKS = set("npm pnpm yarn bun make gmake just task rake gradle gradlew mvn mvnw ant invoke cap".split())
_PACKAGES = re.compile(r"^(?:add|install|i|ci|sync|lock|view|info|show|remove|uninstall|update|upgrade|outdated|audit|why|pack|link|list|ls)$")
_LOOK_WORD = re.compile(r"^(?:view|list|ls|get|show|describe|status|diff|logs?|top|version|plan|validate|help|search|checks|checkout|clone|"
                        r"download|browse|explain|whoami|current-context|(?:get|list|describe)-[\w-]+|[\w-]+:(?:list|start|status|info|logs?))$", re.I)
# these only look, or stay on this computer, when they are the program's command: further on "test" is as likely a pod's name
_LOOK_FIRST = re.compile(r"^(?:dev|build|login|logout|auth|config|configure|test|start|stop|init|synth|lint|fmt|template|watch|port-forward|listen|"
                         r"proxy|completion|console|open|link|pull|serve)$", re.I)
_ACT_WORD = re.compile(r"^(?:delete|remove|rm|apply|create|put|install|uninstall|upgrade|update|patch|set|exec|send|publish|deploy|invoke|trigger|"
                       r"merge|close|comment|scale|label|annotate|edit|drain|(?:put|delete|create|update|send|start|stop|run|terminate)-[\w-]+)$", re.I)
_COPY = re.compile(r"^(?:cp|copy|copyto|sync|rsync)$")
_REMOTE = re.compile(r"^(?:[a-z]\w+://|[\w./-]{2,}:)")
_SEND_WORD = re.compile(r"(?:^|[:_/-])(?:deploy|publish|release|push|upload|send|notify|ship)(?:$|[:_/-])", re.I)
_TASK_HERE = re.compile(r"^(?:pre|post)?(?:build|test|lint|check|compile|clean|watch|format|docs?)(?:$|[:_/-])|"      # build:release, release-notes
                        r"[:_/-](?:notes?|check|status|list|logs?|dry-?run)$", re.I)
_LAUNCHERS = set("npx bunx pnpx uvx xargs caffeinate".split())
_INTERPRETERS = re.compile(r"^(?:python[\d.]*|py|node|deno|tsx|ts-node|ruby|perl|php|pwsh|powershell)$", re.I)
_SETUP = re.compile(r"(?:^|[\\/.])(?:activate(?:\.\w+)?|env|\.?env\.\w+|envrc|\w*rc|\w*profile|nvm\.sh|\w*completion\w*)$", re.I)
_SHELL_PROG = re.compile(r"^(?:ba|z|da|k)?sh$")
_SCRIPT = re.compile(r"\.(?:py|js|mjs|cjs|ts|sh|bash|rb|pl|php|ps1|bat|cmd)$", re.I)
_IN_CODE = re.compile(r"\b(?:requests|httpx|aiohttp|smtplib|urllib|http\.client|socket|paramiko|boto3|telegram|slack_sdk|twilio|"
                      r"sendgrid|stripe|nodemailer|axios|websockets?)\b|\bfetch\s*\(|\b(?:git|npm|twine|gh)\b.{0,12}\b(?:push|publish|upload)\b|"
                      r"\bSend-MailMessage\b|\bInvoke-(?:RestMethod|WebRequest)\b[^\n]*-Method\s+(?:Post|Put|Patch|Delete)\b", re.I)
_LOCAL = re.compile(r"^(?:https?://)?(?:localhost|127\.\d+\.\d+\.\d+|0\.0\.0\.0|\[::1\])(?::\d+)?(?:[/?]|$)", re.I)


def _reads_code(path: str, root, cwd, depth: int, shell: bool = False) -> bool:
    """A script that sends, or that cannot be read: nobody knows what it did. A module beside it counts too. shell: it is
    read by a shell, whatever its name."""
    try:
        f = Path(os.path.expandvars(path)).expanduser()
        f = f if f.is_absolute() else Path(cwd or root) / f
        body = f.read_text(encoding="utf-8", errors="replace")[:400_000]
    except OSError:
        return True
    if (shell or f.suffix.lower() in (".sh", ".bash")) and depth < 3:
        return command_leaves(body, root, cwd, depth + 1)
    if _IN_CODE.search(body):
        return True
    near = [f.parent / (m.replace(".", "/") + ".py") for m in re.findall(r"^\s*(?:from|import)\s+([\w.]+)", body, re.M)]
    return depth < 2 and f.suffix.lower() == ".py" and any(n.is_file() and _reads_code(str(n), root, cwd, depth + 1) for n in near)


def _program(w: list) -> str:
    return re.sub(r"\.(?:exe|cmd|bat)$", "", w[0].replace("\\", "/").rsplit("/", 1)[-1], flags=re.I)


def _cloud_sends(head: str, args: list) -> bool:
    """aws, kubectl, gh ...: does this command change something there? The first word that says so decides."""
    while args and args[0].startswith("-") and len(args) > 1:       # kubectl -n test delete, aws --profile dev s3 rm
        args = args[1:] if "=" in args[0] or args[1].startswith("-") else args[2:]
    words = [a for a in args if not a.startswith("-")]
    if head in ("gh", "glab") and words[:1] == ["api"]:
        return bool(re.search(r"(?:^|\s)(?:-X|--method|-f|-F|--field|--raw-field|--input)", " ".join(args)))
    if not words:
        return not any(re.match(r"^(?:--version|-v|-V|--help|-h)$", a) for a in args)
    for i, a in enumerate(words[:3]):
        if _COPY.match(a) and len(words) > i + 2:                   # from there to here: a download
            return not _REMOTE.match(words[i + 1]) or any(_REMOTE.match(x) for x in words[i + 2:])
        if _LOOK_WORD.match(a) or i == 0 and _LOOK_FIRST.match(a):
            return False
        if _ACT_WORD.match(a):
            return True
    return True


def _task_sends(head: str, args: list) -> bool:
    """A build tool: the name of what it is asked to do is all there is to go by."""
    words = [a for a in args if not a.startswith("-")]
    if head in _TASKS:
        if head in ("npm", "pnpm", "yarn", "bun") and words and _PACKAGES.match(words[0]):
            return False
        return any(_SEND_WORD.search(a) and not _TASK_HERE.search(a) for a in words[:4] if "/" not in a)
    if head == "dotnet":                                            # dotnet publish only writes a folder
        return words[:2] == ["nuget", "push"]
    verb = words[1:2] if words[:1] and words[0] in ("compose", "image", "buildx", "manifest", "trunk") else words[:1]
    return bool(verb and _SEND_WORD.search(verb[0])) or head in ("docker", "podman", "poetry") and "--push" in args


def _sends(w: list, root, cwd, depth: int, stdin: str | None = None) -> bool:
    """One simple command, as its words. stdin: the text it is given, when the line spells it out."""
    head = ""
    for _ in range(50):                                 # what only stands in front: A=1, sudo -u x, timeout -k 5 60, npx
        w = [str(x) for x in WC._Reader(False).strip(list(w), "bash")[0]]
        if not w:
            return False
        head = _program(w)
        if head in _LAUNCHERS or w[0].startswith("-") or w[0] in ("$", "{}") or w[:2] == ["bundle", "exec"]:
            w = w[2:] if head == "bundle" else w[1:]
        elif head in ("uv", "poetry", "hatch", "pipenv", "rye", "pnpm", "npm", "yarn") and w[1:2] in (["run"], ["exec"]) and len(w) > 2 \
                and (head in ("uv", "poetry", "hatch", "pipenv", "rye") or w[1] == "exec"):
            w = w[2:]
        else:
            break
    args = w[1:]
    words = [a for a in args if not a.startswith("-")]
    if args in (["--version"], ["--help"], ["-V"]):
        return False
    if head == "eval":
        return depth >= 3 or command_leaves(" ".join(args), root, cwd, depth + 1)
    if head in ("source", "."):                         # its lines run here; a profile or an environment only sets things up
        return bool(words) and not _SETUP.search(words[0]) and _reads_code(words[0], root, cwd, depth, shell=True)
    if head.lower() == "cmd" or head.lower() in ("powershell", "pwsh"):
        at = next((i for i, a in enumerate(args) if re.match(r"^(?://?[ck]|-c(?:ommand)?)$", a, re.I)), None)
        if at is not None:
            return depth >= 3 or command_leaves(" ".join(args[at + 1:]), root, cwd, depth + 1, "cmd" if head.lower() == "cmd" else "ps") \
                or bool(_IN_CODE.search(" ".join(args)))
    if head == "git":
        while args and args[0].startswith("-"):         # git -C dir push, git -c a=b push
            args = args[2:] if args[0] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else args[1:]
        return bool(args) and (args[0] in ("push", "send-email", "request-pull", "p4") or args[:2] in (["lfs", "push"], ["svn", "dcommit"]))
    if head in ("curl", "wget", "http", "https", "xh"):
        if any(_LOCAL.match(a) for a in words) and not any(re.match(r"https?://", a) and not _LOCAL.match(a) for a in words):
            return False
        line = " ".join(args)
        if head == "wget":                              # -d is debug and -T a time limit there
            return bool(re.search(r"--(?:post|body)-|--method[ =](?!GET|HEAD)", line, re.I))
        if head == "curl":
            if re.search(r"(?:^|\s)(?:-G|--get)(?:\s|$)", line) and not re.search(r"-X|--request", line):
                return False
            how = re.search(r"(?:^|\s)-[a-zA-Z]*X\s*([A-Za-z]+)|--(?:request|method)[ =]([A-Za-z]+)", line)
            return bool(how and (how[1] or how[2]).upper() not in ("GET", "HEAD", "OPTIONS")) or \
                bool(re.search(r"(?:^|\s)(?:-[a-zA-Z]*[dFT](?:[@\s'\"{]|\w|$)|--(?:data|form|upload|json|post|body))", line))
        return any(a in ("POST", "PUT", "PATCH", "DELETE") or re.match(r"^[\w-]+:?=[^=]", a) for a in args)
    if head in ("scp", "rsync"):
        return bool(words) and ":" in words[-1] and not (WC.on_windows() and re.match(r"^[A-Za-z]:[\\/]", words[-1]))
    if head in _CLOUD:
        return _cloud_sends(head, args)
    if head in ("nc", "ncat", "netcat", "telnet", "psql", "mysql", "redis-cli", "ssh") and any(
            _LOCAL.match(re.sub(r"^(?:-h|--host=)(?=\w)", "", a)) for a in args):
        return False                                    # a server on this computer
    if head in ("psql", "mysql") and re.search(r"(?:^|\s)-[ceE]\s*(?:select|show|explain|describe|\\\\)", " ".join(args), re.I):
        return False                                    # a query that only looks
    if head in _SENDERS or _SEND_WORD.search(re.sub(r"\.\w+$", "", head)) and not _TASK_HERE.search(head) and not Path(cwd or root, w[0]).is_file():
        return "--help" not in args
    if head in _TASKS or head in _ONE_VERB:
        return _task_sends(head, args)
    if _SHELL_PROG.match(head) and "-c" in [a[:1] + a[-1:] for a in args if a.startswith("-") and not a.startswith("--")]:
        return depth >= 3 or command_leaves(words[0] if words else "", root, cwd, depth + 1)
    if _INTERPRETERS.match(head):
        if "-m" in args[:3]:                            # python -m twine upload: the module is the program
            rest = args[args.index("-m") + 1:]
            local = Path(cwd or root, (rest[0] if rest else "").replace(".", "/") + ".py")
            return _reads_code(str(local), root, cwd, depth) if local.is_file() else _sends(rest, root, cwd, depth + 1)
        if any(a in ("-c", "-e", "-p", "--eval", "-Command", "-") for a in args[:3]) or not words:
            return bool(_IN_CODE.search(" ".join(args) + "\n" + (stdin or "")))
        if not _SCRIPT.search(words[0]):
            return bool(_IN_CODE.search(" ".join(args)))
        return _reads_code(words[0], root, cwd, depth)
    if _SHELL_PROG.match(head):
        if not words:                                   # bash <<EOF, echo "git push" | sh
            return bool(stdin) and (depth >= 3 or command_leaves(stdin, root, cwd, depth + 1))
        return _reads_code(words[0], root, cwd, depth, shell=True)
    return bool(_SCRIPT.search(w[0]) and re.match(r"^(?:\.{0,2}[\\/]|~|[A-Za-z]:)", w[0]) and _reads_code(w[0], root, cwd, depth))


def command_leaves(cmd: str, root, cwd=None, depth: int = 0, lang: str = "") -> bool:
    """A command that may have sent something: it pushes, posts, deploys or mails, or runs a script that does. Building,
    testing, fetching and looking do not count, nor does a request to this computer itself. The line is split by the
    lexer the permission rules use (core/wincmd.py), so $(...), backticks, here documents and quotes are the shell's own."""
    lx = WC._Lexer(str(cmd or ""), lang or WC.outer_shell())
    if any(depth >= 3 or command_leaves(x, root, cwd, depth + 1, lang) for x in lx.subs):
        return True
    prev = None
    for s in lx.segs:
        fed = s.stdin if s.stdin is not None else WC._Reader.printed(prev) if s.piped and prev is not None else None
        if s.words and _sends(s.words, root, cwd, depth, fed):
            return True
        prev = s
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
        return bool("mcp__" in code or _IN_CODE.search(code))
    return n == "delegate_task" and _has_connector(mcp)      # a helper can use the connectors too


def _has_connector(mcp) -> bool:
    return any(not str(k).replace("-", "_").startswith(_HOME) for k in (getattr(mcp, "map", None) or {}))


STOPPED = ("Stopped while it was running: this call may or may not have gone through. Do not assume either way, and do not "
           "do it again unless you have checked that it did not go through or the user says so.")
STOPPED_HERE = "Not finished: stopped while it was running. If it writes a file, look at what is there before you run it again."
# what a result says when nobody knows: ours, the one after a crash (core.RESUMED_UNKNOWN), a command that Stop ended
_NOT_KNOWN = (STOPPED[:40], "Result lost: the app closed while", "[stopped by the user]")
SAID_NO = "The user was asked whether to do this call again and said no. Do not do it again; go on with the rest."
_NOT_THE_PERSON = ("[meshpool]", "[Added by the user", "Image returned by")


def stopped_note(name: str, args: dict, root, mcp=None) -> str:
    """What the history says of a call that had started when the turn was stopped. "Not run" was untrue for a mail that
    was out, and the model sent it again."""
    try:
        return STOPPED if leaves(name, args, root, mcp) else STOPPED_HERE
    except Exception:  # noqa: BLE001 - not known: the careful words
        return STOPPED


def _lost(messages: list, root, mcp=None) -> list:
    """[(the result, (name, args))] of the calls since the person's last message whose result nobody knows and that may have left the
    computer. Read from the history, so it holds after Stop, after a crash and in a chat opened again."""
    lost, calls = [], {}
    for m in reversed([m for m in messages or [] if isinstance(m, dict)]):
        text = m.get("content")
        text = str(text[0].get("text") or "") if isinstance(text, list) and text and isinstance(text[0], dict) else str(text or "")
        if m.get("role") == "user" and not text.lstrip().startswith(_NOT_THE_PERSON):
            break
        if m.get("role") == "tool" and any(x in text for x in _NOT_KNOWN) and SAID_NO not in text:
            lost.insert(0, m)
        for c in m.get("tool_calls") or []:
            f = c.get("function") or {}
            try:
                args = json.loads(f.get("arguments") or "{}")
            except (ValueError, TypeError):
                args = {}
            calls[c.get("id")] = (str(f.get("name") or ""), args if isinstance(args, dict) else {})
    known = [(m, calls[m.get("tool_call_id")]) for m in lost if m.get("tool_call_id") in calls]
    return [(m, c) for m, c in known if leaves(*c, root, mcp)]


def unsure(messages: list, root, mcp=None) -> list:
    """[(name, args)] of the calls the person is asked about before the work goes on (_lost)."""
    return [c for _, c in _lost(messages, root, mcp)]


def refuse(messages: list, root, mcp, numbers: list) -> None:
    """The person said no to these of unsure(): it stands in the history, for the model and so that nobody asks again."""
    lost = _lost(messages, root, mcp)
    for i in numbers:
        if i < len(lost):
            lost[i][0]["content"] = f"{lost[i][0].get('content') or ''}\n{SAID_NO}"
