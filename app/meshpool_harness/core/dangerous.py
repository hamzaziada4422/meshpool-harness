"""What "Skip permissions" still stops for: real destruction, in one place.

In Skip permissions (config.MODE_INFO["skip"], or MH_DANGEROUSLY_SKIP_PERMISSIONS=1) an agent never asks before
commands, edits, installs, the internet or paths outside the folder. It asks once, and only, before what is listed in
LIST below. command_reason() judges one shell command and tool_reason() a connected app's tool call; each returns a
plain reason for the card ("" when the step just runs). tests/test_skip_permissions_mode.py covers every entry.
"""
from __future__ import annotations

import glob as _glob
import os
import re
import shlex
import subprocess
from pathlib import Path

# The list, in the words the app shows. Keep it short: everything not on it runs without a question.
LIST = (
    ("database", "Deleting or dropping a database: DROP DATABASE, DROP TABLE, DROP SCHEMA, TRUNCATE TABLE, a DELETE "
                 "without WHERE, dropdb, dropping a collection, FLUSHALL, db:drop and similar resets, deleting a .db or "
                 ".sqlite file, deleting Docker volumes"),
    ("rm-outside", "Deleting a folder recursively (rm -rf and the like) outside the working folder, or the home "
                   "folder, the root folder or the working folder itself"),
    ("git-shared", "git push --force (or a delete) on a shared branch such as main, master, develop or release, and "
                   "history rewrites (filter-branch, filter-repo)"),
    ("git-lose", "git reset --hard, checkout or restore of changed files, git clean -f, a forced switch or worktree "
                 "remove, or stash drop, when it would lose uncommitted work"),
    ("disk", "Formatting or wiping a disk: mkfs, wipefs, diskutil erase, format C:, dd onto a device, partitioning"),
    ("cloud", "Deleting cloud resources: terraform or pulumi destroy, aws, gcloud or az deletes, bucket removal, "
              "kubectl delete, helm uninstall, gh repo delete and similar"),
)

SHARED_BRANCH = re.compile(r"^(?:main|master|develop|development|dev|trunk|stable|staging|prod|production|gh-pages|"
                           r"release(?:[/_.-].*)?|hotfix(?:[/_.-].*)?)$", re.I)

_DB_FILE = re.compile(r"\.(?:db|sqlite|sqlite3|db3|s3db|sl3|duckdb|mdb|accdb|realm|kdbx)(?:-wal|-shm|-journal)?"
                      r"(?=$|[\s'\"`;|&)*?\]])", re.I)
_SQL = re.compile(r"\bdrop\s+(?:database|schema|table|collection|keyspace)\b|\btruncate\s+table\b"
                  r"|\bdelete\s+from\s+[\w.\"`\[\]]+\s*(?:;|$|[\"')])", re.I)
_DB_CLIENT = re.compile(r"(?<![/\w.-])(?:psql|pg_\w+|mysql|mariadb|sqlite3?|duckdb|mongosh|mongo|redis-cli|sqlcmd|clickhouse"
                        r"(?:-client)?|cockroach|cqlsh|snowsql|bq|execute(?:script|many)?|query|sql\w*|knex|prisma|"
                        r"supabase|turso|wrangler|cursor|conn|engine|session|db)\b(?![/.])", re.I)
_DB_ALWAYS = re.compile(
    r"\bdropdb\b|\bmysqladmin\b[^\n;|&]*\bdrop\b|\.dropDatabase\s*\(|\bdb\.[\w.]+\.drop\s*\(|\bdropCollection\b"
    r"|\bredis-cli\b[^\n;|&]*\bflush(?:all|db)\b|\.flush(?:all|db)\s*\("
    r"|\b(?:rails|rake|bin/rails)\s+db:(?:drop|reset|purge|schema:load)\b|\bmanage\.py\s+(?:flush|reset_db)\b"
    r"|\bartisan\s+(?:db:wipe|migrate:fresh|migrate:reset)\b|\bprisma\s+migrate\s+reset\b"
    r"|\bprisma\s+db\s+push\b[^\n;|&]*--force-reset|\bsupabase\s+db\s+reset\b|\bdotnet\s+ef\s+database\s+drop\b"
    r"|\bdocker\s+volume\s+(?:rm|remove|prune)\b|\bdocker(?:\s+|-)compose\b[^\n;|&]*\bdown\b[^\n;|&]*(?:\s-v\b|--volumes)"
    r"|\bdocker\s+system\s+prune\b[^\n;|&]*--volumes|\bpodman\s+volume\s+(?:rm|prune)\b", re.I)
_DISK = re.compile(
    r"^(?:mkfs(?:\.\w+)?|mke2fs|mkswap|wipefs|blkdiscard|diskpart|format-volume|clear-disk|initialize-disk)\b"
    r"|^diskutil\s+(?:erase\w*|partitionDisk|zeroDisk|randomDisk|secureErase|reformat)\b"
    r"|^format(?:\.com)?\s+[a-z]:|^dd\b[^|;&]*\bof=/dev/(?!null\b|zero\b|stdout\b|stderr\b)"
    r"|^shred\b[^|;&]*\s/dev/|^sgdisk\b[^|;&]*\s(?:-Z|--zap|--zap-all|-o|--clear)\b"
    r"|^parted\b[^|;&]*\b(?:mklabel|mkpart|rm|resizepart)\b|^(?:fdisk|sfdisk|gdisk|cfdisk)\b(?![^|;&]*\s(?:-l|--list|-d|--dump)\b)",
    re.I)
_DEV_REDIRECT = re.compile(r">\s*/dev/(?:sd|hd|nvme|disk|rdisk|mmcblk|xvd|vd)\w*", re.I)
_CLOUD = re.compile(
    r"^(?:terraform|tofu|terragrunt)\s+(?:destroy\b|apply\b[^|;&]*\s-destroy\b)|^pulumi\s+(?:destroy|down)\b"
    r"|^(?:cdk|cdktf)\s+destroy\b|^(?:serverless|sls)\s+remove\b|^sam\s+delete\b"
    r"|^aws\s+s3\s+rb\b|^aws\s+s3\s+rm\b[^|;&]*--recursive|^aws\s+[\w-]+\s+(?:delete|terminate|deregister|remove)-[\w-]+"
    r"|^gcloud\b[^|;&]*\s(?:delete|destroy)\b|^gsutil\s+(?:rb\b|rm\b[^|;&]*\s-\w*r)|^gcloud\s+storage\s+rm\b[^|;&]*\s-\w*r"
    r"|^az\b[^|;&]*\s(?:delete|purge)\b|^kubectl\s+delete\b|^helm\s+(?:uninstall|delete)\b|^eksctl\s+delete\b"
    r"|^doctl\b[^|;&]*\s(?:delete|rm)\b|^(?:hcloud|linode-cli|oci|ibmcloud|scw|vultr-cli)\b[^|;&]*\s(?:delete|rm)\b"
    r"|^heroku\s+(?:apps:destroy|pg:reset|addons:destroy)\b|^(?:fly|flyctl)\s+(?:apps\s+)?destroy\b"
    r"|^vercel\s+(?:remove|rm)\b|^netlify\s+sites:delete\b|^firebase\b[^|;&]*\s(?:[\w:]*delete|[\w:]+:delete)\b"
    r"|^supabase\s+projects\s+delete\b|^gh\s+repo\s+delete\b|^wrangler\b[^|;&]*\s(?:delete)\b|^railway\s+delete\b",
    re.I)
_MCP_DELETE = re.compile(r"(?:^|[_.-])(?:delete|drop|destroy|terminate|purge|wipe|truncate|erase|teardown)(?:[_.-]|$)",
                         re.I)
_WRAPPERS = {"sudo", "doas", "nohup", "time", "nice", "ionice", "command", "exec", "builtin", "env", "stdbuf", "timeout"}
_SHELLS = {"bash", "sh", "zsh", "dash", "fish", "ksh"}
_PY_RMTREE = re.compile(r"\bshutil\.rmtree\(\s*(?:r|f)?(['\"])([^'\"]+)\1")
_PY_REMOVE = re.compile(r"\b(?:os\.(?:remove|unlink)|Path)\(\s*(?:r|f)?(['\"])([^'\"]+)\1")


def _tokens(seg: str) -> list[str] | None:
    try:
        lex = shlex.shlex(seg, posix=True, punctuation_chars=";&|<>()")
        lex.whitespace_split = True
        return list(lex)
    except ValueError:
        return None


def _segments(cmd: str) -> list[str]:
    from meshpool_harness.core import permrules as PR
    try:
        return PR._segments(cmd)
    except Exception:  # noqa: BLE001 - a command the splitter cannot read is judged whole
        return [cmd]


def _program(toks: list[str]) -> tuple[list[str], bool]:
    """The command without sudo, env VAR=x, nohup and the like in front; True when xargs feeds it (targets unknown)."""
    i, fed = 0, False
    while i < len(toks):
        t = toks[i]
        base = os.path.basename(t).lower()
        if re.match(r"^[A-Za-z_]\w*=", t):
            i += 1
        elif base in _WRAPPERS:
            i += 1
            while i < len(toks) and toks[i].startswith("-"):
                i += 1                                    # sudo -u x, timeout 5: options (and a duration) after it
                if i < len(toks) and re.match(r"^\d+[smhd]?$", toks[i]):
                    i += 1
            if base == "timeout" and i < len(toks) and re.match(r"^\d+[smhd]?$", toks[i]):
                i += 1
        elif base == "xargs":
            fed, i = True, i + 1
            while i < len(toks) and toks[i].startswith("-"):
                i += 1
        else:
            break
    return toks[i:], fed


def _home() -> Path:
    return Path(os.path.realpath(os.path.expanduser("~")))


def _temps() -> list[Path]:
    import tempfile
    out = []
    for t in {tempfile.gettempdir(), os.environ.get("TMPDIR") or "", "/tmp", "/var/tmp"}:
        if t and os.path.isdir(t):
            out.append(Path(os.path.realpath(t)))
    return out


def _under(p: Path, base: Path) -> bool:
    return base in p.parents


def _expand(arg: str, here: Path) -> str | None:
    """A path argument as the shell reads it: ~ and $HOME expanded; None when another variable or a substitution
    makes it unknowable."""
    from meshpool_harness.core.permrules import _msys_path
    a = re.sub(r"^\$\{?HOME\}?(?=/|$)", lambda m: str(_home()), _msys_path(arg))    # /d/Data in Git Bash is D:\\Data
    if a == "~" or a.startswith("~/"):
        a = str(_home()) + a[1:]
    if re.search(r"[$`]|^~", a):
        return None
    return a if os.path.isabs(a) or re.match(r"^[A-Za-z]:[\\/]", a) else os.path.join(str(here), a)


def _folder_reason(arg: str, here: Path, root: Path | None) -> str:
    """Why a recursive delete of `arg` stops for a yes, or ""."""
    if root is None:                                      # another computer (ssh): nothing there can be judged
        return "It deletes a folder on another computer."
    full = _expand(arg, here)
    if full is None:
        return "It deletes a folder the command does not name plainly ($VARIABLE or a substitution)."
    magic = any(ch in full for ch in "*?[")
    base = full
    if magic:                                             # judge the folder the pattern lives in, and each match
        base = os.path.dirname(full[:min(full.find(ch) for ch in "*?[" if ch in full)] + "x")
    home, r = _home(), Path(os.path.realpath(str(root)))
    cands = [Path(os.path.realpath(base))] + ([Path(os.path.realpath(g)) for g in _glob.glob(full)] if magic else [])
    for p in cands:
        if p == Path(p.anchor) or str(p) in ("/", "\\"):
            return "It deletes everything on this computer (the root folder)."
        if p == home or _under(home, p):
            return "It deletes your home folder."
        if p == r or _under(r, p):
            return "It deletes the whole working folder."
    for p in cands[1:] if magic else cands:
        if _under(p, r):
            continue                                      # inside the working folder: Undo and git cover it
        if any(_under(p, t) for t in _temps()):
            continue                                      # scratch in a temp folder
        if not (p.exists() or p.is_symlink()):
            continue                                      # nothing there: nothing is lost
        return f"It deletes {p}, a folder outside the working folder."
    if magic and not cands[1:] and not (_under(cands[0], r) or any(_under(cands[0], t) or cands[0] == t
                                                                   for t in _temps())):
        return f"It deletes files in {cands[0]}, outside the working folder."
    return ""


def _rm_reason(prog: list[str], here: Path, root: Path | None, fed: bool, seg: str) -> str:
    name = os.path.basename(prog[0]).lower() if prog else ""
    args = prog[1:]
    low = [a.lower() for a in args]
    recursive = False
    if name == "rm":
        recursive = any(re.match(r"^-[a-zA-Z]*[rR]", a) for a in args if not a.startswith("--")) or "--recursive" in args
    elif name in ("remove-item", "ri"):
        recursive = any(a.startswith("-r") for a in low)
    elif name in ("rd", "rmdir", "del", "erase"):
        recursive = any(a in ("/s", "-s") for a in low)
    elif name == "find":
        recursive = "-delete" in args or any(a == "-exec" and i + 1 < len(args) and args[i + 1] in ("rm", "/bin/rm")
                                             and any(re.match(r"^-[a-zA-Z]*[rR]", x) for x in args[i + 2:i + 5])
                                             for i, a in enumerate(args))
    deleting = name in ("rm", "unlink", "shred", "remove-item", "ri", "del", "erase") or \
        (name == "find" and ("-delete" in args or "-exec" in args))
    if deleting and any(_DB_FILE.search(a) for a in args):
        return "It deletes a database file."
    if not recursive:
        return ""
    if fed:
        return "It deletes folders that xargs passes in, which the command does not name."
    if name == "find":
        filtered = any(a in ("-name", "-iname", "-path", "-ipath", "-regex", "-iregex", "-newer", "-mtime", "-mmin",
                             "-size", "-empty", "-user") for a in low)
        paths = []
        for a in args:
            if a.startswith("-") or a in ("!", "(", ")"):
                break
            paths.append(a)
        paths = paths or ["."]
    else:
        opts, paths = True, []
        for a in args:
            if opts and a == "--":
                opts = False
            elif opts and (a.startswith("-") or (name in ("rd", "rmdir", "del", "erase") and a.startswith("/")
                                                 and len(a) == 2)):
                continue                                  # an option (Remove-Item's -Path name included)
            else:
                paths.append(a)
    for a in paths:
        why = _folder_reason(a, here, root)
        if why and name == "find" and filtered and why == _folder_reason(".", root, root):
            continue                                      # a filtered find in the working folder removes matches only
        if why:
            return why
    return ""


def _git_out(cwd: Path, *args: str) -> tuple[int, str]:
    from meshpool_harness.core import permrules as PR
    try:
        r = subprocess.run(PR._look_git("-C", str(cwd), *args), capture_output=True, timeout=15,
                           stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError, ValueError):
        return 1, ""


def _git_reason(prog: list[str], here: Path) -> str:
    args, i = prog[1:], 0
    cwd = here
    while i < len(args) and args[i].startswith("-"):     # git -C dir, --no-pager, -c k=v
        if args[i] in ("-C", "-c") and i + 1 < len(args):
            if args[i] == "-C":
                cwd = Path(os.path.realpath(os.path.join(str(cwd), args[i + 1])))
            i += 2
        else:
            i += 1
    if i >= len(args):
        return ""
    sub, rest = args[i], args[i + 1:]
    flags = [a for a in rest if a.startswith("-")]
    words = [a for a in rest if not a.startswith("-")]
    if sub in ("filter-branch", "filter-repo"):
        return "It rewrites the history of the repository's branches."
    if sub == "push":
        force = any(a in ("-f", "--force", "--mirror") or a.startswith(("--force-with-lease", "--force-if-includes"))
                    for a in flags) or any(re.match(r"^-[a-zA-Z]*f", a) and not a.startswith("--") for a in flags)
        delete = "--delete" in flags or "-d" in flags or any(w.startswith(":") for w in words[1:])
        plus = [w for w in words[1:] if w.startswith("+")]
        if "--mirror" in flags or ((force or delete) and "--all" in flags):
            return "It force-pushes every branch, which rewrites shared history."
        if not (force or delete or plus):
            return ""
        refs = words[1:]
        if not refs:
            if delete:
                return ""
            code, out = _git_out(cwd, "rev-parse", "--abbrev-ref", "HEAD")
            cur = out.strip()
            if code != 0 or not cur or cur == "HEAD":
                return "It force-pushes, and git cannot tell which branch."
            refs = [cur]
        for ref in refs:
            dst = ref.lstrip("+").split(":")[-1] if ":" in ref else ref.lstrip("+")
            if dst == "HEAD":
                code, out = _git_out(cwd, "rev-parse", "--abbrev-ref", "HEAD")
                dst = out.strip() if code == 0 else ""
            dst = re.sub(r"^refs/heads/", "", dst)
            if (force or delete or ref.startswith("+")) and (not dst or SHARED_BRANCH.match(dst)):
                what = "deletes" if delete and not force else "force-pushes"
                return f"It {what} the shared branch {dst or '(unknown)'}, which rewrites history others have."
        return ""
    if sub == "stash" and words[:1] and words[0] in ("drop", "clear"):
        return "It deletes stashed work for good."
    lose_all = (sub == "reset" and "--hard" in flags) or \
        (sub == "checkout" and ("-f" in flags or "--force" in flags or "." in words or "--" in rest)) or \
        (sub == "restore" and not ({"--staged", "-S"} & set(flags) and not {"--worktree", "-W"} & set(flags))) or \
        (sub == "switch" and ({"-f", "--force", "--discard-changes"} & set(flags)))
    if lose_all:
        paths = rest[rest.index("--") + 1:] if "--" in rest else ([w for w in words if sub == "restore"] or [])
        if sub == "checkout" and "--" not in rest and "." in words:
            paths = ["."]
        code, out = _git_out(cwd, "status", "--porcelain=v1", "--untracked-files=no", "--", *paths)
        if code != 0:
            return ""                                     # not a git folder: git itself will refuse
        if out.strip():
            return "It throws away changes that are not committed yet."
        return ""
    if sub == "worktree" and words[:1] == ["remove"] and ({"-f", "--force"} & set(flags)):
        return "It removes a worktree even though it has changes that are not committed."
    if sub == "clean":
        letters = "".join(a[1:] for a in flags if not a.startswith("--"))
        if "n" in letters or "--dry-run" in flags or ("f" not in letters and "--force" not in flags):
            return ""
        dry = ["clean", "-n"] + ["-" + c for c in "dxX" if c in letters] + words
        code, out = _git_out(cwd, *dry)
        if code != 0:
            return ""
        from meshpool_harness.core import permrules as PR
        code2, top = _git_out(cwd, "rev-parse", "--show-toplevel")
        r = Path(os.path.realpath(top.strip() or str(cwd)))
        lost = [Path(os.path.realpath(os.path.join(str(cwd), ln[len("Would remove "):].strip())))
                for ln in out.splitlines() if ln.startswith("Would remove ")]
        if any(not PR._regen(p, r) for p in lost):
            return "It deletes files that are not committed (git clean)."
    return ""


def _segment_reason(seg: str, root: Path | None, here: Path, depth: int) -> str:
    toks = _tokens(seg)
    if toks is None:
        return ""
    toks = [t for t in toks if t not in ("(", ")")]
    prog, fed = _program(toks)
    if not prog:
        return ""
    name = os.path.basename(prog[0]).lower()
    line = " ".join([name] + prog[1:])
    if name in _SHELLS and depth < 3:
        for j, a in enumerate(prog[1:-1], 1):
            if a in ("-c", "-lc", "-ic") or (a.startswith("-") and a.endswith("c") and not a.startswith("--")):
                return command_reason(prog[j + 1], root, here, depth + 1)
        return ""
    if name == "ssh" and depth < 3:
        rest = [a for a in prog[1:] if not a.startswith("-")]
        return command_reason(" ".join(rest[1:]), None, here, depth + 1) if len(rest) > 1 else ""
    if _DISK.search(line):
        return "It formats or wipes a disk."
    if _CLOUD.search(line):
        return "It deletes cloud resources."
    if name == "git":
        return _git_reason(prog, here)
    return _rm_reason(prog, here, root, fed, seg)


_SENDS = re.compile(
    r"\bcurl(?:\.exe)?\b[^;&|\n]*?\s(?:-T|--upload-file)[=\s]*\S"
    r"|\bcurl(?:\.exe)?\b[^;&|\n]*?\s(?:-F|--form)[=\s]*['\"]?[^\s=]+=[@<]"
    r"|\bcurl(?:\.exe)?\b[^;&|\n]*?\s(?:-d|--data(?:-binary|-ascii|-urlencode)?|--json)[=\s]*['\"]?(?:[\w.\[\]-]*=?)@"
    r"|\bwget\b[^;&|\n]*?\s--(?:post|body)-file\b")
_COPIES = re.compile(r"(?:^|[;&|\n(]\s*)(?:sudo\s+)?(?:scp|rsync)\s[^;&|\n]*?\s['\"]?(?:rsync://)?(?:[\w.-]+@)?([\w.-]{2,}):[^\s;&|]*\s*(?=$|[;&|\n)])")
_HERE = re.compile(r"^(?:localhost|127(?:\.\d+){3}|0\.0\.0\.0|::1|host\.docker\.internal)$", re.I)


def sends_file(cmd: str) -> str:
    """The other computer this shell command sends a file from here to (curl -F f=@a, wget --post-file, scp a host:),
    or "". A server on this computer is not another one."""
    for m in _SENDS.finditer(str(cmd or "")):
        at = re.search(r"https?://(?:[^\s/@'\"]*@)?(\[[^\]]+\]|[^\s/:'\"?#]+)", re.split(r"[;|\n]|&&", cmd[m.start():], maxsplit=1)[0], re.I)
        host = at.group(1).strip("[]") if at else "another computer"
        if not _HERE.match(host):
            return host if re.fullmatch(r"[\w.:-]+", host) or not at else "another computer"
    m = _COPIES.search(str(cmd or ""))
    return m.group(1) if m and not _HERE.match(m.group(1)) else ""


def skip_reason(cmd: str, root=None, cwd=None) -> str:
    """What stops for one yes in Skip permissions: real destruction, and a file leaving this computer."""
    why = command_reason(cmd, root, cwd)
    to = "" if why else sends_file(cmd)
    return why or (f"It sends a file from this computer to {to}." if to else "")


def command_reason(cmd: str, root=None, cwd=None, depth: int = 0) -> str:
    """Why this shell command stops for one yes in Skip permissions (a short sentence), or "" when it just runs.
    `root` is the working folder; None means paths cannot be judged (another computer)."""
    cmd = str(cmd or "")
    if not cmd.strip():
        return ""
    if depth == 0:                                        # what it runs through cmd, PowerShell or rm.exe (wincmd.py)
        from meshpool_harness.core import wincmd as WC
        for form in WC.forms(cmd):
            why = "It deletes from the Windows registry." if WC.REGISTRY.search(form) else \
                command_reason(form, root, cwd, 1)
            if why:
                return why
    r = Path(os.path.realpath(str(root))) if root is not None else None
    here = Path(os.path.realpath(str(cwd))) if cwd is not None else (r or Path.cwd())
    if _DB_ALWAYS.search(cmd) or (_SQL.search(cmd) and _DB_CLIENT.search(cmd)):
        return "It deletes or drops a database, its tables or its data."
    if _DEV_REDIRECT.search(cmd):
        return "It writes over a disk device."
    for m in _PY_RMTREE.finditer(cmd):
        why = _folder_reason(m.group(2), here, r)
        if why:
            return why
    for m in _PY_REMOVE.finditer(cmd):
        if _DB_FILE.search(m.group(2)) and re.search(r"\.(?:remove|unlink)\(", cmd[m.start():m.end() + 40]):
            return "It deletes a database file."
    from meshpool_harness.core import permrules as PR
    lost, at = False, PR._Folders(here)
    try:
        steps = PR._steps(cmd)
    except Exception:  # noqa: BLE001 - a command the splitter cannot read is judged whole
        steps = [(cmd, "")]
    for seg, sep in steps:
        words = [t for t in _tokens(seg) or seg.split() if t not in ("(", ")", "{", "}")]
        if words and words[0] in ("cd", "chdir", "pushd", "popd"):
            words = [words[0]] + [_expand(a, Path(".")) if re.match(r"^\$\{?HOME", a) else a for a in words[1:]]
            lost = "$UNNAMED" in seg                      # another drive (d:) or %VAR% (wincmd.py): where it is now is not known
            if any(a is None or re.search(r"[$`]", a) for a in words[1:]):
                continue                                  # a folder in a variable: judged from where the line was
        if words and at.step(words, sep):
            at.separator((")" if ")" in PR._scan(seg)[0] else "") or sep)
            continue
        why = next((w for w in (_segment_reason(seg, r, h, depth) for h in at.now[:PR._Folders.MANY]) if w), "")
        at.separator((")" if ")" in PR._scan(seg)[0] else "") or sep)
        if not why and lost and _segment_reason(seg, None, here, depth):
            why = "It deletes a folder in a place the command does not name plainly."
        if why:
            return why
    return ""


def code_reason(code: str, root=None, cwd=None) -> str:
    """The same for a program (run_code): what it deletes, from the literal paths and SQL it contains."""
    code = str(code or "")
    if _DB_ALWAYS.search(code) or _SQL.search(code):
        return "It deletes or drops a database, its tables or its data."
    return command_reason(code, root, cwd) if re.search(r"\b(?:rmtree|os\.remove|unlink|subprocess|os\.system)\b",
                                                        code) else ""


def tool_reason(name: str, args: dict) -> str:
    """A connected app's tool (mcp__server__tool): it deletes something by name (delete_project, drop_table,
    terminate_instance), or it runs SQL that drops a database or table. meshpool's own servers never stop here."""
    n = str(name or "")
    if not n.startswith("mcp__") or n.startswith("mcp__meshpool"):
        return ""
    tool = n.split("__", 2)[-1]
    if _MCP_DELETE.search(tool):
        return f"It deletes something through {n.split('__')[1] if '__' in n else 'a connected app'} ({tool})."

    def strings(v):
        if isinstance(v, str):
            yield v
        elif isinstance(v, dict):
            for x in v.values():
                yield from strings(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                yield from strings(x)
    for s in strings(args or {}):
        if _SQL.search(s) or _DB_ALWAYS.search(s):
            return "It deletes or drops a database, its tables or its data."
    return ""
