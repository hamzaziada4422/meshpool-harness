"""Helpers for permission decisions: which shell commands a tool call runs, whether a command is a single plain
command, the "Allow in this chat" patterns for one, the Supervised read-only shortcut, and the saved rule file.
The chained-command matcher for saved rules stays in agent/core.py (`_rule_hit`); this module adds what it needs."""
from __future__ import annotations

import inspect
import os
import re
import shlex
import unicodedata
from pathlib import Path

from meshpool_harness import config as C
from meshpool_harness import fsio
from meshpool_harness.core import wincmd as WC

_SUBCMD = frozenset("git npm npx pnpm yarn bun cargo go docker kubectl make uv pip pip3 poetry dotnet gradle mvn gh "
                    "brew terraform helm".split())
# Programs that run another program or code given to them: a chat grant on one would cover whatever it runs
# ("Allow timeout" then covers `timeout 5 bash -c "rm -rf ~"`; "Allow find" covers `find . -exec rm -rf {} ;`).
_NO_GRANT = frozenset("bash sh zsh dash fish eval exec env xargs sudo su doas ssh perl ruby php "
                      "timeout nice nohup command time stdbuf watch find awk gawk mawk sed parallel "
                      "busybox chroot unshare nsenter setsid script strace ltrace "
                      # Windows: a shell, a script host, or a program that starts another one
                      "cmd powershell pwsh wsl start call forfiles wscript cscript mshta rundll32 runas winpty "
                      "start-process saps invoke-expression iex invoke-command icm".split())
_RUNNERS = {"npm", "yarn", "pnpm"}
# Runners that start whatever program follows them: a grant names that program too ("uv run pytest", "npx eslint"),
# else "Allow uv run" covered `uv run bash -c "rm -rf ~"`. docker and kubectl run or exec a command in a container.
_EXEC_VERBS = {"uv": {"run"}, "poetry": {"run"}, "pipenv": {"run"}, "pdm": {"run"}, "hatch": {"run"},
               "conda": {"run"}, "pixi": {"run"}, "npm": {"exec", "x"}, "pnpm": {"exec", "dlx"},
               "yarn": {"exec", "dlx", "node"}, "bun": {"x"}, "pipx": {"run"}, "dotnet": {"exec"}}
_EXEC_PROGS = frozenset({"npx", "bunx", "uvx", "pnpx"})
_NO_GRANT_VERBS = {"docker": {"run", "exec"}, "kubectl": {"run", "exec", "debug"}}
# Two-word commands whose second word is the real verb: a grant names all three words ("docker compose ps"), else
# "Allow docker compose" covered `docker compose exec web sh -c ...` (security review, 0.0.18). "exec" verbs run the
# program that follows (`uv tool run` is uvx); "no" verbs run a command in a container: never granted.
_NESTED = {("uv", "tool"): {"exec": {"run"}, "no": set()},
           ("docker", "compose"): {"exec": set(), "no": {"run", "exec"}},
           ("docker", "container"): {"exec": set(), "no": {"run", "exec", "start", "attach"}},
           ("docker", "image"): {"exec": set(), "no": set()}}
_OKREDIR = re.compile(r"\d?>\s*/dev/null|\d?>&\d|&>\s*/dev/null")


# A tool name in a saved rule or a hook matcher stands for every tool that does that job: the lean (Codex-style) lanes
# run "shell" and "apply_patch", the classic lanes "bash" and "edit". Keys are lower case (a Claude Code plugin writes
# "Bash", "Edit|Write"). One map for hooks (agent/extras.py) and saved allow and deny rules (agent/core.py _rule_hit).
# The "c171" profile runs Codex 0.171's "exec_command": a bash rule or hook covers it too.
_BASH_FAMILY = {"bash", "bash_many", "bash_start", "shell", "exec_command", "probe", "trace"}
TOOL_FAMILY = {
    "bash": _BASH_FAMILY,
    "shell": _BASH_FAMILY,
    "exec_command": _BASH_FAMILY,
    "edit": {"edit", "apply_patch", "notebook_edit"},
    "multiedit": {"edit", "apply_patch"},
    "write": {"write_file", "apply_patch"},
    "write_file": {"write_file", "apply_patch"},
    "apply_patch": {"apply_patch", "edit", "write_file"},
    "read": {"read_file"},
    "notebookedit": {"notebook_edit"},
}

# Tools that run whatever command they are given: "allow this tool" would then mean "allow everything", so a saved yes is
# always one command ("bash:npm test"), never one of these names (0.0.52: "Always allow in Work docs" on a small edit
# saved "exec_command", and a delete, an upload and a copy to the Desktop ran without a question from then on).
_COMMAND_TOOLS = frozenset(_BASH_FAMILY | set(
    "terminal write_stdin run_code run_command run_commands run_shell run_shell_command run_terminal_cmd "
    "run_terminal_command execute_command execute_shell shell_command local_shell start_process interact_with_process "
    "powershell cmd zsh sh exec execute_code code_execution run_python python".split()))


def command_tool(name: str) -> bool:
    """The tool (built in, or a connector's) runs any command or code it is given."""
    return str(name or "").replace("-", "_").split("__")[-1].strip().lower() in _COMMAND_TOOLS


def bare_command_rule(rule: str) -> bool:
    """A saved rule that is only a command tool's name: it says nothing about which command, so it allows none."""
    return not str(rule).startswith("bash:") and command_tool(rule)


# A command that deletes recursively, rewrites git history, wipes a disk, pipes the web into a shell or uses sudo: it
# always needs a person's yes (agent/core.py _destructive) and is never re-run unasked (core/tools.py _recheckable).
# git's global options may stand before the subcommand (git --no-pager reset --hard, git -C . push --force).
_GIT = r"\bgit(?:\s+(?:-[Cc]\s*(?:\"[^\"]*\"|'[^']*'|\S+)|--?[\w-]+(?:=\S*)?))*\s+"
DESTRUCTIVE = re.compile(
    r"(\brm\s+(-[a-zA-Z]*[rf][a-zA-Z]*\s+|--recursive|--force)|" + _GIT +
    r"(push\s+.*(--force|-f\b|--delete)|reset\s+--hard|clean\s+-[a-z]*f|branch\s+-D|checkout\s+--\s|checkout\s+\.(\s|$)|restore\s+(--\S+\s+)*\.(\s|$)|worktree\s+remove\s+.*(-f\b|--force)|stash\s+(drop|clear))"
    r"|\bdd\s+if=|\b(mkfs|shred|wipefs|fdisk|diskutil\s+erase)\b|\b(curl|wget)\b[^|;&]*\|\s*(sudo\s+)?(ba|z|fi)?sh\b"
    r"|\bchmod\s+-R\s+777|\bsudo\b|>\s*/dev/sd|\bdrop\s+(table|database)\b|\bformat\s+[a-z]:|\bRemove-Item\b.*-Recurse|\bdel\s+/[sq]\b|\brmdir\s+/s\b)",
    re.I)


# Recursive deletes that only clear caches: rm -rf __pycache__ (dev6 traces: the agent tidying up after its tests).
_CACHE_DIRS = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".hypothesis"})


def _temp_roots() -> list[Path]:
    import tempfile
    out = []
    for t in {tempfile.gettempdir(), os.environ.get("TMPDIR") or "", "/tmp"}:
        if t and os.path.isdir(t):
            out.append(Path(os.path.realpath(t)))
    return out


def _real(base, word: str) -> Path:
    """A path word as the shell means it from `base`, links followed. Git Bash's /d/Data is D:\\Data: read as a folder
    named "d" on the current drive it was "not there", and its delete ran unasked as one that loses nothing."""
    return Path(os.path.realpath(os.path.join(str(base), _msys_path(word))))


class _Folders:
    """The folders a shell line may be in at each step (now). One while every cd is plain and its folder is there. After
    pushd, popd, `cd -` or a closing bracket every folder the line has been in counts, the start included; after a cd
    whose folder is not there, the one it stayed in too. A delete is looked up from each of them."""
    MANY = 32

    def __init__(self, start: Path):
        self.now, self.seen, self._stay, self._made, self._or = [start], [start], [], set(), False
        self._list, self._pipe, self._piped = [start], [start], False       # where this list, and this pipe, began

    @property
    def lost(self) -> bool:
        return len(self.seen) > self.MANY

    def _add(self, dirs) -> None:
        self.seen += [d for d in dict.fromkeys(dirs) if d not in self.seen]

    def separator(self, sep: str) -> None:
        """What stands between two steps: ; && || | & a new line, brackets."""
        if ")" in sep:
            self.now = list(self.seen)
        if set(sep) & set("<>"):
            return                                                  # a redirect: the command goes on after its file
        pipe, alone = sep.strip("()") in ("|", "|&"), re.search(r"(?<!&)&(?!&)", sep) is not None
        if pipe or self._piped:                                     # each part of a pipe has a shell of its own, and so
            self.now = list(dict.fromkeys(self.now + self._pipe))   # has a list in the background: the line itself stays
        if alone and not pipe:
            self.now = list(dict.fromkeys(self.now + self._list))
        self._or = sep == "||"
        if sep != "&&" and not self._or and set(sep) & set(";|&\n") and not set(sep) & set("<>"):
            self.now, self._stay = list(dict.fromkeys(self.now + self._stay)), []
        self._piped = pipe
        if not pipe:
            self._pipe = list(self.now)
            if sep not in ("&&", "||"):
                self._list = list(self.now)

    def step(self, words: list, sep: str) -> bool:
        """One command, and the separator after it. True when it changes the folder."""
        if self._or:
            self._stay = [] if words[0] in ("exit", "return") else self._stay        # cd x || exit 1
            self.now, self._or = list(dict.fromkeys(self.now + self._stay)), False
        if words[0] == "mkdir":
            self._made.update(_real(h, a) for h in self.now for a in words[1:] if not a.startswith("-"))
        if words[0] not in ("cd", "chdir", "pushd", "popd") or self.lost:
            return False
        if sep.startswith((">", "<")) and re.match(r"^\d$", words[-1]):
            words = words[:-1]                                      # cd x 2>/dev/null
        args = [a for a in words[1:] if a == "-" or not re.match(r"^-|^\+\d", a)]
        dirs = [_real(h, os.path.expanduser(args[0] if args else "~")) for h in self.now] if args[:1] != ["-"] and \
            (args or words[0] in ("cd", "chdir")) else []
        self._add(dirs)
        if words[0] in ("pushd", "popd") or not dirs or not args:
            self.now = list(self.seen)
        elif words[0] == "chdir":
            self.now = list(dict.fromkeys(self.now + dirs))         # zsh knows it, bash does not and stays
        else:
            if not all(os.path.isdir(d) or d in self._made for d in dirs):
                self._stay = list(self.now)
            self.now = dirs
        return True


def _within(p: Path, base: Path, strict: bool) -> bool:
    return base in p.parents or (not strict and p == base)


def scratch_rm(cmd: str, root, workdir: str | None = None) -> bool:
    """True when every part of `cmd` that DESTRUCTIVE matches is an rm that only clears scratch, so it needs no yes:
    - rm without -r of named files inside the project or a temp folder (what apply_patch's Delete File does unasked);
    - rm -r of a Python cache folder (__pycache__, .pytest_cache, ...) inside the project;
    - rm -r of a literal path strictly inside a temp folder.
    dev6 traces: `rm -f debug_slug.py`, `rm -rf __pycache__` were refused in headless auto mode ("No one is available
    to approve this"), 1-3 wasted calls each, 12 times in 37 runs. Anything else stays destructive: $ or backticks,
    ~, a target that is only wildcards, the project or temp folder itself, a path that leaves them, rm behind another
    program (sudo, xargs), or a cd whose target is not a plain path."""
    if not cmd or not DESTRUCTIVE.search(cmd) or re.search(r"[$`~]", cmd):
        return False
    # every destructive match in the WHOLE command must be an rm: a pattern that only matches across pieces
    # (curl ... | sh, wget -qO- ... | bash) is never cleared by judging the pieces one by one (PR #19 review)
    if any(not m.group(0).lstrip().lower().startswith("rm") for m in DESTRUCTIVE.finditer(cmd)):
        return False
    try:
        lex = shlex.shlex(cmd, posix=True, punctuation_chars=";&|<>()\n")
        lex.whitespace = " \t\r"
        lex.whitespace_split = True        # a ":" or "@" in a path (C:/x, a@b) stays inside its word
        toks = list(lex)
    except ValueError:
        return False
    segs, cur = [], []
    for t in toks:
        if t and set(t) <= set(";&|<>()\n"):
            if set(t) & set("<>()"):
                return False                       # redirections, subshells: not judged here
            segs.append((cur, t))
            cur = []
        else:
            cur.append(t)
    segs.append((cur, ""))
    r = Path(os.path.realpath(str(root)))
    temps = _temp_roots()
    at = _Folders(Path(os.path.realpath(os.path.join(str(r), workdir))) if workdir else r)
    before = ""
    for w, sep in segs:
        at.separator(before)
        before = sep
        if not w:
            continue
        if w[0] == "cd" and (len(w) != 2 or any(ch in w[1] for ch in "*?[") or w[1] == "-"):
            return False
        if at.step(w, sep):
            continue
        if at.lost:
            return False
        if not DESTRUCTIVE.search(shlex.join(w)):
            continue
        if os.path.basename(w[0]) != "rm":
            return False
        flags, targets, opts = [], [], True
        for a in w[1:]:
            if opts and a == "--":
                opts = False
            elif opts and a.startswith("-") and a != "-":
                flags.append(a)
            else:
                targets.append(a)
        if not targets:
            return False
        rec = any(f in ("--recursive",) or (not f.startswith("--") and set(f[1:]) & {"r", "R"}) for f in flags)
        if any(f.startswith("--") and f not in ("--recursive", "--force", "--verbose") for f in flags):
            return False
        for t in targets:
            name = os.path.basename(t.rstrip("/"))
            if not name or set(name) <= set("*?.[]") or ".." in Path(t).parts:
                return False                       # rm -rf *, rm -rf ., rm -rf ../x
            if any(ch in t for ch in "*?["):
                return False                       # a wildcard (rm -f *.py): what it matches is not known here
            if ".git" in Path(t).parts or name == ".git":
                return False                       # the repository's own history (rm -f .git/HEAD)
            for p in [_real(h, t) for h in at.now]:
                if p == r or p in r.parents:
                    return False                   # the project or a folder holding it
                if rec and not (_within(p, r, strict=True) and name in _CACHE_DIRS):
                    return False                   # a recursive delete: only a cache folder in the project (/tmp is
                if not _within(p, r, strict=True) and \
                        not any(_within(p, tb, strict=True) for tb in temps):   # shared: other projects live there)
                    return False                   # neither the project nor a temp folder
    return True


# Folders a build or an install makes again: deleting one loses nothing that cannot be brought back.
_REGEN_DIRS = frozenset({"node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache",
                         ".hypothesis", ".next", ".nuxt", ".svelte-kit", "dist", "build", ".cache", ".turbo",
                         ".parcel-cache", ".gradle", "target", ".tox", ".nox", "coverage", "htmlcov", "Pods",
                         ".terraform", ".angular", ".expo"})
_TREE_LIMIT = 20000          # a folder with more entries than this is not walked: its delete asks


def _regen(p: Path, r: Path) -> bool:
    """p is (or is inside) a build, cache or dependency folder within the project."""
    try:
        rel = p.relative_to(r).parts
    except ValueError:
        return False
    return any(x in _REGEN_DIRS or x.endswith(".egg-info") for x in rel)


def _git_restorable(p: Path, r: Path) -> bool:
    """Every file at p is committed in the project's git repository and unchanged, with nothing untracked or
    ignored under it: `git checkout` brings it all back."""
    import subprocess
    try:
        rel = os.path.relpath(str(p), str(r))
        if rel.startswith(".."):
            return False
        ls = subprocess.run(_look_git("-C", str(r), "ls-files", "-z", "--", rel), capture_output=True, timeout=10,
                            stdin=subprocess.DEVNULL)
        if ls.returncode != 0 or not ls.stdout.strip(b"\0"):
            return False                                     # not in git at all
        st = subprocess.run(_look_git("-C", str(r), "status", "--porcelain=v1", "-z", "--ignored",
                                      "--untracked-files=all", "--", rel),
                            capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
        if st.returncode != 0:
            return False
        return not [e for e in st.stdout.decode("utf-8", "replace").split("\0")
                    if len(e) > 3 and not _regen(Path(os.path.join(str(r), e[3:])), r)]
    except (OSError, subprocess.SubprocessError, ValueError):
        return False


def _undo_keeps(p: Path, r: Path) -> bool:
    """Undo (checkpoints.py) holds a copy of every file at p, so a delete there can be put back."""
    from meshpool_harness import checkpoints as CK
    try:
        rules = CK._ignore_rules(r)
    except Exception:  # noqa: BLE001
        return False

    def kept(f: Path) -> bool:
        try:
            rel = f.relative_to(r).as_posix().split("/")
            if f.is_symlink() or f.stat().st_size > CK.MAX_FILE:
                return False
        except (OSError, ValueError):
            return False
        return not any(CK._ignored("/".join(rel[:i]), i < len(rel), rules) for i in range(1, len(rel) + 1))
    if p.is_symlink() or p.is_file():
        return kept(p) if not p.is_symlink() else True       # deleting a link never deletes what it points to
    n = 0
    for dp, dns, fns in os.walk(str(p)):
        dns[:] = [d for d in dns if not _regen(Path(dp) / d, r)]
        if ".git" in dns:
            return False                                     # a repository's history inside it
        for f in fns:
            n += 1
            if n > _TREE_LIMIT or not kept(Path(dp) / f):
                return False
    return True


def _git_would_lose(r: Path, cwd: Path, clean_flags: list | None) -> list | None:
    """The paths a `git clean` with these flags (asked as a dry run, which never deletes), or a discard of uncommitted
    changes (clean_flags None: reset --hard, checkout -- ., restore .), would remove or overwrite. None when git cannot
    tell."""
    import subprocess

    def git(*a):
        return subprocess.run(_look_git("-C", str(cwd), *a), capture_output=True, timeout=15, stdin=subprocess.DEVNULL)
    try:
        top = git("rev-parse", "--show-toplevel").stdout.decode("utf-8", "replace").strip()
        if not top:
            return None
        if clean_flags is not None:
            letters = "".join(f[1:] for f in clean_flags if f.startswith("-") and not f.startswith("--"))
            dry = ["clean", "-n"] + ["-" + c for c in "dxX" if c in letters]
            dry += [f for f in clean_flags if not f.startswith("-")]
            out = git(*dry)
            if out.returncode != 0:
                return None
            return [Path(os.path.realpath(os.path.join(str(cwd), ln[len("Would remove "):].strip())))
                    for ln in out.stdout.decode("utf-8", "replace").splitlines() if ln.startswith("Would remove ")]
        out = git("status", "--porcelain=v1", "-z", "--untracked-files=no")
        if out.returncode != 0:
            return None
        return [Path(os.path.realpath(os.path.join(top, e[3:])))
                for e in out.stdout.decode("utf-8", "replace").split("\0") if len(e) > 3]
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _recoverable(p: Path, r: Path, undo: bool) -> bool:
    """A delete or overwrite of p can be undone: p is not there, is a build or cache folder in the project, is
    committed in git and unchanged, or (with Undo on) every file in it has a copy in Undo."""
    if not (p.exists() or p.is_symlink()):
        return True
    if not _within(p, r, strict=True) or ".git" in p.relative_to(r).parts:
        return False                                         # outside the project, or git's own history
    return _regen(p, r) or _git_restorable(p, r) or (undo and _undo_keeps(p, r))


def irreversible(cmd: str, root, cwd=None, undo: bool = False, made=None) -> bool:
    """Full access asks only before this: a command that deletes or overwrites data that cannot be brought back.
    Brought back means: Undo has a copy (`undo`: this chat's checkpoints are on), git has it committed, it is a build,
    cache or dependency folder, or it is scratch in a temp folder. Not a delete, so never asked here: sudo, a script
    piped from the web, chmod, git branch -D (the reflog keeps the commits). Always asked: force pushes and remote
    deletes, stash drop, disk wipes, DROP TABLE, recursive deletes on Windows, and deletes whose targets the command
    does not spell out ($VAR, ~, backticks). `made`: full paths of files this chat created, which the user never had.
    """
    if not cmd:
        return False
    return any(_irreversible(c, root, cwd, undo, made) for c in (cmd, *WC.forms(cmd)))


def _irreversible(cmd: str, root, cwd, undo: bool, made) -> bool:
    cmd = re.sub(r"(?:(?<=[\s;&|(])|^)" + _IN_BIN + r"rm(?:\.exe)?(?=\s)", "rm", cmd)
    plain_rm = bool(re.search(r"(?:^|[\s;&|(])rm\s", cmd))
    if not DESTRUCTIVE.search(cmd) and not plain_rm:
        return False
    r = Path(os.path.realpath(str(root)))
    here = Path(os.path.realpath(str(cwd))) if cwd is not None else r
    for seg in _segments(cmd) or [cmd]:
        for m in DESTRUCTIVE.finditer(seg):
            s = re.sub(r"\s+", " ", m.group(0).strip()).lower()
            if s == "sudo" or s.startswith("chmod") or re.match(r"(curl|wget)\b", s):
                continue                                     # not a delete (what sudo runs is matched on its own)
            if re.search(r"\bbranch -d\b", s):
                continue                                     # git keeps the commits (reflog): it can be brought back
            if s.startswith("rm"):
                continue                                     # judged below, target by target
            if re.search(r"\b(reset --hard|checkout --|checkout \.|restore |clean )", s):
                if re.search(r"[$`~]", seg):
                    return True
                words = _tokens(seg) or []
                clean = None
                if "clean" in words:
                    clean = words[words.index("clean") + 1:]
                hit = _git_would_lose(r, here, clean)
                if hit is None or not all(_recoverable(p, r, undo) for p in hit):
                    return True
                continue
            return True                                      # push --force, stash drop, mkfs, DROP TABLE, ...
    if not plain_rm:
        return False
    named = _rm_targets(cmd, r, cwd)
    if named is None or not named:
        return True                                          # targets the command does not spell out ($VAR, ~,
                                                             # backticks, `xargs rm`); a `$` elsewhere, as in a sed
                                                             # pattern 's/^x$/y/', no longer counts
    import glob as _glob
    targets = []
    for t in named:
        if any(ch in t.name for ch in "*?["):
            targets += [Path(os.path.realpath(g)) for g in _glob.glob(str(t))]
        else:
            targets.append(t)
    if any(t == r or t in r.parents for t in targets):
        return True                                          # the project itself, or a folder holding it
    temps = _temp_roots()

    mine = {os.path.realpath(str(m)) for m in (made or ())}

    def ok(t: Path) -> bool:                                 # the project's own rules first: a project may live in /tmp
        if str(t) in mine and (t.is_file() or t.is_symlink()):
            return True                                      # the agent's own scratch file (dev6: rm -f debug.py)
        if _within(t, r, strict=True) or not (t.exists() or t.is_symlink()):
            return _recoverable(t, r, undo)
        return any(_within(t, tb, strict=True) for tb in temps)
    return not all(ok(t) for t in targets)


def commands_of(name: str, args: dict) -> list[str]:
    """The shell command strings a tool call runs ([] for a tool that runs none)."""
    from meshpool_harness.core import tools as T
    args = args or {}
    n = (name or "").replace("-", "_")
    if n in ("bash", "bash_start", "probe", "trace"):
        c = args.get("command") or args.get("cmd")
        return [str(c)] if c else []
    if n == "bash_many":
        return [str(c) for c in args.get("commands") or [] if c]
    if n == "shell":
        c = T.shell_script(args.get("command"))
        return [c] if c else []
    if n == "exec_command":                       # Codex 0.171 (profile "c171"): the script is `cmd`
        c = args.get("cmd")
        return [str(c)] if c else []
    return []


def _scan(cmd: str):
    """(unquoted text with quoted parts blanked, compound?). A quote that never closes counts as compound."""
    out, q, i, compound = [], "", 0, False
    while i < len(cmd):
        ch = cmd[i]
        if q:
            if ch == "\\" and q == '"' and i + 1 < len(cmd):
                out.append("  "); i += 2; continue
            if ch == q:
                q = ""
            elif ch == "`" or (ch == "$" and cmd[i + 1:i + 2] == "(" and q == '"'):
                compound = True
            out.append(" ")
        elif ch in "'\"":
            q = ch; out.append(" ")
        elif ch == "\\":
            out.append("  "); i += 1
        else:
            out.append(ch)
            if ch in ";|\n`" or (ch == "$" and cmd[i + 1:i + 2] == "(") or (
                    ch == "&" and cmd[i - 1:i] != ">" and cmd[i + 1:i + 2] != ">"):
                compound = True
        i += 1
    return "".join(out), compound or bool(q)


def compound(cmd: str) -> bool:
    """More than one command, a substitution, or a background job: any of ; && || | & newline $( and backticks."""
    return _scan(cmd)[1]


def writes(cmd: str) -> bool:
    """Output redirection (other than to /dev/null or 2>&1) or a heredoc, outside quotes."""
    s = _OKREDIR.sub(" ", _scan(cmd)[0])
    return ">" in s or "<<" in s or "<(" in s


def _tokens(cmd: str):
    try:
        return shlex.split(cmd)
    except ValueError:
        return None


_WIN_EXT = re.compile(r"\.(exe|cmd|bat|com)$", re.I)


def _prog_name(tok: str) -> str:
    """The program a command word names: its file name without a folder (either slash) and, for Windows programs,
    without .exe/.cmd/.bat, so python.exe is python and a grant reads the way the user thinks of it."""
    return _WIN_EXT.sub("", tok.replace("\\", "/").rsplit("/", 1)[-1])


def grant_patterns(cmd: str) -> list[str]:
    """What "Allow in this chat" remembers for one plain command: the program, plus its subcommand where the program
    has them ("git status", "npm run build", "python -m pytest"). [] for a compound command or a risky program."""
    if compound(cmd) or writes(cmd):
        return []
    w = _tokens(cmd)
    while w and re.match(r"^[A-Za-z_]\w*=", w[0]):
        w = w[1:]
    if not w:
        return []
    prog, rest = _prog_name(w[0]), w[1:]
    if prog.lower() in _NO_GRANT:
        return []
    pos = [a for a in rest if not a.startswith("-")]
    if pos and (prog, pos[0]) in _NESTED:
        rule = _NESTED[(prog, pos[0])]
        if len(pos) < 2 or rest[:2] != pos[:2]:
            return []                     # no verb, or an option before it (docker compose -f x run ...): not judged
        verb, inner = pos[1], rest[2:]
        if verb in rule["no"]:
            return []
        if verb in rule["exec"]:
            if not inner or inner[0].startswith("-"):
                return []
            return [f"{prog} {pos[0]} {verb} " + p for p in grant_patterns(shlex.join(inner))]
        return [f"{prog} {pos[0]} {verb}"]
    if prog in _EXEC_PROGS or (pos and pos[0] in _EXEC_VERBS.get(prog, ())):
        head = [prog] if prog in _EXEC_PROGS else [prog, pos[0]]
        inner = rest if prog in _EXEC_PROGS else rest[1:]
        if prog not in _EXEC_PROGS and rest[:1] != pos[:1]:
            return []                     # an option before the verb (uv --directory x run ...): not judged
        if not inner or inner[0].startswith("-"):
            return []                     # options of the runner (npx -y, uvx --from): what runs is not plain
        return [" ".join(head) + " " + p for p in grant_patterns(shlex.join(inner))]
    if pos and pos[0] in _NO_GRANT_VERBS.get(prog, ()):
        return []
    if prog in _SUBCMD:
        if not pos:
            return []
        if prog in _RUNNERS and pos[0] in ("run", "run-script") and len(pos) > 1:
            return [f"{prog} run {pos[1]}"]
        return [f"{prog} {pos[0]}"]
    if re.match(r"^(python|node)[\d.]*$", prog):
        if rest[:1] == ["-m"] and len(rest) > 1:
            return [f"{prog} -m {rest[1]}"]
        return [f"{prog} {rest[0]}"] if rest and not rest[0].startswith("-") else []
    return [prog]


def granted(cmd: str, patterns) -> bool:
    """A later command is covered by a chat grant only when it is one plain command that starts with a pattern."""
    c = cmd.strip()
    if not patterns or not c or "$" in c or compound(c) or writes(c):
        return False                    # any $ (ANSI-C $'...' quoting can hide a ; from the compound check)
    w = _tokens(c)
    while w and re.match(r"^[A-Za-z_]\w*=", w[0]):
        w = w[1:]
    if not w or _prog_name(w[0]).lower() in _NO_GRANT:
        return False                    # a wrapper runs whatever follows it: never covered by a grant
    if any(c == p or c.startswith(p + " ") for p in patterns):
        return True
    first = c.split(None, 1)[0]
    if os.name == "nt" and _WIN_EXT.search(first) and "/" not in first and "\\" not in first and c.startswith(first):
        c2 = _WIN_EXT.sub("", first) + c[len(first):]       # python.exe -m pytest is the grant "python -m pytest"
        return any(c2 == p or c2.startswith(p + " ") for p in patterns)
    return False


def _inside(arg: str, root, cwd=None) -> bool:
    """The path resolves inside the project with symlinks followed: a relative `docs/id_rsa` where docs -> ~/.ssh is
    outside. A relative path is taken from cwd (default: the project root). A drive-relative Windows path (C:x,
    relative to that drive's own current folder) is never inside, nor is a drive or UNC path when checked off
    Windows."""
    p = _msys_path(os.path.expanduser(arg))
    if re.match(r"^[A-Za-z]:(?![\\/])", p):
        return False
    if (re.match(r"^[A-Za-z]:[\\/]", p) or p.startswith("\\")) and os.name != "nt":
        return False                                  # a drive or UNC path is never inside a POSIX project root
    try:
        rp = Path(os.path.realpath(p if os.path.isabs(p) else os.path.join(str(cwd or root), p)))
        r = Path(os.path.realpath(str(root)))
        return rp == r or r in rp.parents
    except (OSError, ValueError):
        return False


def _arg_paths(a: str) -> list[str]:
    """The paths one argument may name: a plain word itself; an option's value after = (--file=/x); and for an option
    with / \\ or ~ in it, every tail after its dash(es), so `file -f/etc/passwd` and `grep -rf~/.ssh/x` are checked."""
    if not a.startswith("-"):
        return [a]
    out = [a.split("=", 1)[1]] if "=" in a else []
    if any(ch in a for ch in "/\\~"):
        body = a.lstrip("-")
        if not a.startswith("--"):
            out += [body[i:] for i in range(1, len(body))]
        out = [v for v in out if v not in ("/", "\\")]          # cut -d/ : a delimiter, not the root folder
    return [v for v in out if v]


# Only spaces and tabs separate the words: a newline after `cd` ends that command (a bare `cd` goes home), so
# "cd\nNAME && cat .ssh/id_rsa" ran NAME and the read in the home folder. An unquoted folder is plain characters only:
# braces, globs and ~ expand ("cd {/home/me,} && ..." is `cd /home/me`), so what the shell enters is not what is checked.
_CD_FIRST = re.compile(r"""[ \t]*cd[ \t]+("[^"$`\\\n]*"|'[^'\n]*'|[A-Za-z0-9_./+@%:,-]+)[ \t]*&&[ \t]*(?=\S)""")


# On Windows a folder is often written C:\Users\me\proj. Backslashes are plain characters in single quotes and in
# PowerShell, and a backslash that bash swallows only turns the name into a relative one (inside the working folder,
# which is checked too), so they are allowed there. Unquoted, a backslash must come before a plain character: `sub\&&x`
# is `cd 'sub&' & x` to bash. Inside double quotes a backslash before \ " $ ` stays out.
_CD_FIRST_NT = re.compile(
    r"""[ \t]*cd[ \t]+("(?:[^"$`\\\n]|\\(?![\\"$`\n]))*"|'[^'\n]*'|(?:[A-Za-z0-9_./+@%:,-]|\\(?=[A-Za-z0-9_.]))+)[ \t]*&&[ \t]*(?=\S)""")
_MSYS_DRIVE = re.compile(r"^/(?:cygdrive/)?([A-Za-z])(?:/(.*))?$", re.S)


def _program_folders() -> list[str]:
    """Windows: where programs live, and nothing of the user's."""
    import sys
    e = os.environ
    return [x for x in (e.get("SystemRoot"), e.get("ProgramFiles"), e.get("ProgramFiles(x86)"), e.get("ProgramW6432"),
                        sys.prefix, sys.base_prefix) if x]


def other_drive(word: str, path: str, known, there=os.path.isdir) -> bool:
    """Windows: `word` (`path` once resolved) is on a drive or a network share, in none of the `known` folders. Commands have
    no sandbox there, so `cp report.xlsx D:/Shared/` or a read of \\\\server\\hr leaves the folder: it asks, as the
    home folder does. (On Linux and Mac the sandbox keeps writes in the folder.) Git Bash's own /usr/bin, a
    switch (/s), a search pattern (\\.csv) and a drive this computer does not have are not places."""
    import ntpath
    w = _msys_path(word)
    if re.match(r"^\\[\w. -]{2,}\\[\w. -]", w):      # \Data\x is on this drive, when there is such a folder; \bfoo\b is a pattern
        drive, tail = ntpath.splitdrive(ntpath.normpath(path))
        if not there(drive + "\\" + tail.strip("\\").split("\\")[0]):
            return False
    elif re.match(r"^[\\/](?![\\/])", w) or (re.match(r"^[\\/]{2}", w) and not re.match(r"^[\\/]{2}[\w.?$-]+[\\/]+[\w$]", w)):
        return False
    full = ntpath.normcase(ntpath.normpath(path))
    drive = ntpath.splitdrive(full)[0]
    if not drive or full == "\\\\.\\nul" or (re.match(r"^[a-z]:$", drive) and not there(drive + "\\")):
        return False
    for k in known:
        base = ntpath.normcase(ntpath.normpath(str(k))).rstrip("\\")
        if full == base or full.startswith(base + "\\"):
            return False
    return True


def _msys_path(p: str) -> str:
    """Git Bash writes a drive path as /c/Users/me (or /cygdrive/c/...): the Windows path it means. Other paths, and
    every path off Windows, come back as they are."""
    if os.name != "nt":
        return p
    m = _MSYS_DRIVE.match(p)
    if not m:
        return p
    return m.group(1).upper() + ":\\" + (m.group(2) or "").replace("/", "\\")


def _peel_cd(cmd: str, root, cwd=None):
    """(rest, folder) for `cd FOLDER && rest` when FOLDER is a plain path inside the project, else None. Models write
    `cd /path/to/project && git status` all the time; the cd alone made a plain read ask for approval
    (anthropics/claude-code#28240)."""
    m = (_CD_FIRST_NT if os.name == "nt" else _CD_FIRST).match(cmd or "")
    if not m:
        return None
    d = m.group(1)
    d = d[1:-1] if d[:1] in "\"'" else d
    d = _msys_path(d)
    if not d or d.startswith(("~", "-")):
        return None
    if os.environ.get("CDPATH") and not os.path.isabs(d) and not re.match(r"\.\.?(?:[\\/]|$)", d):
        return None                                  # with CDPATH set, `cd NAME` may enter a folder elsewhere
    if re.match(r"^[A-Za-z]:(?![\\/])", d):
        return None                                  # C:x is relative to that drive's own folder: never followed
    p = d if os.path.isabs(d) else os.path.join(str(cwd if cwd is not None else root), d)
    if not _inside(p, root) or not os.path.isdir(p):
        return None
    return cmd[m.end():], os.path.realpath(p)


def safe_read(cmd: str, root, cwd=None) -> bool:
    """H-15: a single plain read-only command (tools.read_only, which already refuses writes and unknown programs)
    whose paths stay inside the project. Compound commands, substitutions and `$` never qualify, except a leading
    `cd FOLDER &&` into a folder of the project (the read is then checked from there). cwd: the folder the command
    runs in (a shell call's workdir); it must be inside the project too, and relative paths start there."""
    from meshpool_harness.core import tools as T
    if cwd is not None and not _inside(str(cwd), root):
        return False
    if "\\" in cmd and WC.outer_shell() == "ps" and not safe_read(cmd.replace("\\", "/"), root, cwd):
        return False                      # PowerShell keeps the backslashes bash drops: `type ..\Other\x` leaves the folder
    peeled = _peel_cd(cmd, root, cwd)
    if peeled:
        return safe_read(peeled[0], root, peeled[1])
    if not cmd or "$" in cmd or compound(cmd) or writes(cmd) or not T.read_only(cmd):
        return False
    if cwd is not None and not _inside(str(cwd), root):
        return False                      # `cat id_rsa` with workdir ~/.ssh reads outside the project
    masked = _scan(cmd)[0]
    if re.search(r"\{[^\s{}]*(?:,|\.\.)[^\s{}]*\}|(?:^|[\s/=])\.[^\s/]*[*?\[]|(?:^|[\s=])~[+-]", masked):
        return False                      # what the shell expands is not what is checked: {/etc/passwd,a}, .*/x, ~-/x
    # `cat </etc/passwd`: the file after < is a word of its own, whatever stands beside it
    w = _tokens("".join(" < " if m == "<" else c for m, c in zip(masked.ljust(len(cmd)), cmd, strict=False)))
    if not w or re.match(r"^[A-Za-z_]\w*=", w[0]):
        return False
    prog, rest = os.path.basename(w[0]), w[1:]
    if any(a.startswith("-files0-from") or T._long(a, "--files0-from") for a in rest) or prog == "file" and any(
            T._long(a, "--files-from") or re.match(r"-[A-Za-z]*f", a) for a in rest) or \
            prog == "date" and any(re.match(r"-[A-Za-z]*[sf]|[^-+]", a) or T._long(a, "--set", "--file") for a in rest) or \
            prog == "hostname" and not all(re.fullmatch(r"-[sfdiIAy]|--(?:short|fqdn|long|domain|ip-address|all-ip-addresses)", a) for a in rest) or \
            prog.endswith("sum") and any(re.match(r"-[a-z]*c|--check", a) for a in rest):
        return False                      # the paths it opens are in a list it reads, not in the command
    if prog == "git" and not T.git_config_safe(root):
        return False                      # the repository's own config can run programs (fsmonitor, pager, hooks)
    pos = [a for a in rest if not a.startswith("-")]
    if prog == "tree" and any(a.startswith("-") and not a.startswith("--") and "o" in a for a in rest):
        return False
    if prog == "uniq" and len(pos) > 1:
        return False
    if prog in ("xxd", "less") and (prog == "less" or "-r" in rest or len(pos) > 1):
        return False
    return all(_inside(v, root, cwd) for a in rest for v in _arg_paths(a))


def safe_read_chain(cmd: str, root, cwd=None) -> bool:
    """safe_read, and also a plain chain (; && || |, one line or several) where every part, judged alone by safe_read,
    only reads inside the project ("ls; head a.csv", "cat a.csv | wc -l"). The parts share one folder: a `cd` counts
    only first, as in safe_read. Anything else the shell could do between the parts asks: a redirection (but
    2>/dev/null), a background job, a group, a substitution, a comment, a line continued with a backslash."""
    if cwd is not None and not _inside(str(cwd), root):
        return False
    if safe_read(cmd, root, cwd):
        return True
    peeled = _peel_cd(cmd, root, cwd)
    if peeled:
        return safe_read_chain(peeled[0], root, peeled[1])
    if not cmd or re.search(r"[$`\r\x00]|\\\n", cmd) or writes(cmd):
        return False
    masked = _OKREDIR.sub(lambda m: " " * len(m.group(0)), _scan(cmd)[0])
    if re.search(r"[(){}#!]", masked) or "&" in masked.replace("&&", "  "):
        return False
    segs = _segments(cmd)
    return len(segs) > 1 and all(safe_read(s, root, cwd) for s in segs)


# A program written with its folder, or with the backslash that passes over an alias: /bin/rm and \rm are rm.
_IN_BIN = r"(?:/(?:usr/(?:local/)?|opt/homebrew/)?s?bin/|\\)?"
# Commands that reach the network or install software: they still ask, and run with the network when allowed.
NETWORK = re.compile(
    r"(?:^|[\s;&|(`])" + _IN_BIN + r"(?:curl|wget|ssh|scp|sftp|rsync|nc|ncat|netcat|telnet|ftp|http|https|aria2c|gh|brew|apt|apt-get|"
    r"dnf|yum|snap|winget|choco|npx|bunx|pnpx|uvx|ollama)(?:\.exe)?(?=$|[\s;&|)])"
    r"|\b(?:pip3?|python3?\s+-m\s+pip|uv\s+pip|conda|mamba|gem|cargo|go|composer|poetry|pipx)\s+(?:install|download|add|get|update|upgrade|publish)\b"
    r"|\b(?:npm|pnpm|yarn|bun)\s+(?:i|install|ci|add|update|upgrade|publish|login|dlx|create|x|exec)\b"
    r"|\buv\s+(?:add|sync|lock|tool\s+install|run\s+--with)\b"
    r"|\bgit\s+(?:clone|fetch|pull|push|submodule|ls-remote|remote\s+update)\b"
    r"|\bdocker\s+(?:pull|push|login|build|run)\b"
    # calls in a script that reach the network (0.0.19: any "https://" in the text asked, so an XML namespace string
    # in a Python script read "Use the internet (schemas.openxmlformats.org)?" and a commit message with a link asked
    # too). A URL that is only text (a namespace, a message, a comment) is not network use; these calls are.
    r"|\brequests\s*\.\s*(?:get|post|put|patch|delete|head|options|request|Session)\b|\burlopen\s*\("
    r"|\burllib\.request\b|\burllib[23]\b|\burlretrieve\s*\(|\bhttp\.client\.HTTPS?Connection\b|\bhttplib2\.Http\b"
    r"|\bhttpx\s*\.\s*(?:get|post|put|patch|delete|head|request|stream|Client|AsyncClient)\b|\baiohttp\.ClientSession\b"
    r"|\bpycurl\.Curl\b|\bwebsockets\.connect\b|\bsocket\s*\.\s*(?:create_connection|socket)\b"
    r"|\b(?:ftplib\.FTP|smtplib\.SMTP|poplib\.POP3|imaplib\.IMAP4|telnetlib\.Telnet|paramiko\.SSHClient)"
    r"|\bfetch\s*\(\s*['\"`]?(?:https?:|//)|\baxios\b|\bXMLHttpRequest\b|\bnew\s+WebSocket\b|\bhttps?\.(?:get|request)\s*\("
    r"|\bread_(?:csv|excel|json|html|table|parquet|xml)\s*\(\s*['\"]https?://|\bload_dataset\s*\("
    r"|\b(?:Invoke-WebRequest|Invoke-RestMethod|Start-BitsTransfer)\b|\b(?:iwr|irm)\s+['\"]?https?://"
    r"|(?:^|[\s;&|(])(?:xdg-open|open|start)\s+['\"]?https?://"
    # builds that fetch their dependencies (review, 0.0.18): run offline they fail, and nobody is asked
    r"|\bcargo\s+(?:build|run|test|check|fetch|update|install|doc|bench|add|vendor|publish)\b"
    r"|\bgo\s+(?:build|test|run|mod|generate|work|vet)\b|\bgit\s+lfs\b"
    r"|(?:^|[;&|(\n]\s*)(?:\./)?(?:mvn|mvnw|gradle|gradlew|sbt|lein|bundle|pod|carthage|hf|huggingface-cli)(?=\s|$)"
    r"|\b(?:swift\s+(?:build|package|run|test)|dotnet\s+(?:restore|build|run|test|add|publish|tool)|"
    r"(?:flutter|dart)\s+pub|deno\s+(?:run|install|cache))\b"
    r"|(?:^|[;&|(\n]\s*)(?:yarn|pnpm|bun)\s*(?=$|[;&|)\n])", re.I)

# The home folder named without a literal path: $HOME, %USERPROFILE%, a bare cd, Path.home() in a script (review,
# 0.0.18: `cd && cat .ssh/id_rsa` and `cat $HOME/.aws/credentials` ran without a question).
_HOME_REF = re.compile(
    r"\$\{?(?:HOME|USERPROFILE|HOMEPATH|HOMEDRIVE|APPDATA|LOCALAPPDATA|XDG_CONFIG_HOME|XDG_DATA_HOME)\b"
    r"|%(?:USERPROFILE|HOMEPATH|HOMEDRIVE|APPDATA|LOCALAPPDATA)%|\$env:|\bexpanduser\b|\bPath\.home\b|\bgetpwuid\b"
    r"|\bos\.environ\b|\bgetenv\b|\bhomedir\b"
    r"|(?:^|[;&|(\n]\s*)(?:cd|pushd|chdir)(?=\s*$|\s*[;&|)\n]|\s+-(?:\s|$|[;&|)]))", re.I)
_UNCPATH = re.compile(r"(?<![\w\\/:])\\\\[\w.?$-]+\\[^\s'\"|;&<>]*")
_WINPATH = re.compile(r"(?<![\w])[A-Za-z]:[\\/][^\s'\"|;&<>]*")
# Deletes never run unasked (review, 0.0.18): Undo skips ignored, large and very many files, often the data files.
# rm of named scratch (temp files, caches, a named file in the project: scratch_rm) still runs.
DELETES = re.compile(
    r"(?:^|[\s;&|(`])" + _IN_BIN + r"(?:rm|rmdir|unlink|shred|truncate|srm)(?:\.exe)?(?=$|[\s;&|)])"
    r"|\bfind\b[^;&|\n]*\s-(?:delete\b|exec(?:dir)?\s+(?:\S*/)?rm\b)"
    r"|\bshutil\.rmtree\b|\bos\.(?:remove|unlink|rmdir|removedirs)\b|\.unlink\s*\(|\.rmdir\s*\(|\bRemove-Item\b"
    r"|\bfs\.(?:rm|unlink|rmdir)\b|\.(?:rmSync|unlinkSync|rmdirSync)\s*\(|\bunlink\s*\(", re.I)


DELETE_PROGS = frozenset("rm rmdir unlink shred srm del erase rd ri remove-item trash trash-put gtrash rimraf".split())
# Programs that run the command that follows them: what they run is what counts.
RUN_NEXT = frozenset("sudo doas env command builtin exec eval nohup nice ionice time timeout stdbuf setsid chronic caffeinate xargs "
                      "busybox toybox".split())
_SHELL_PROGS = frozenset("sh bash zsh dash ash ksh mksh fish".split())
# a delete in code given on the command line, where Perl and Ruby need no brackets: perl -e 'unlink "a.csv"'
_CODE_DELETES = re.compile(r"\b(?:unlink|rmtree|remove_tree|rmdir|rm_rf|rm_r|rm_f|os\.remove|(?:File|Dir|FileUtils)\.(?:rm\w*|delete|unlink|rmdir))\b")


def _said(words: list) -> str:
    return words[0] if len(words) == 1 else " ".join(f'"{x}"' if re.search(r"\s", x) else x for x in words)


def inner_script(words: list) -> str | None:
    """The command line that a shell started by these words runs (bash -c '...', cmd /c ..., powershell -Command ...);
    None when they start no shell, or one whose command cannot be read here."""
    if not words:
        return None
    prog, rest = _prog_name(words[0]).lower(), words[1:]
    if prog in _SHELL_PROGS:
        i = 0
        while i < len(rest) and rest[i].startswith(("-", "+")):
            if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", rest[i]):
                return next((x for x in rest[i + 1:] if not x.startswith("-")), None)
            i += 2 if rest[i] in ("-o", "+o", "-O", "+O", "--rcfile", "--init-file") else 1
        return None
    if prog == "eval":
        return " ".join(rest) or None
    if prog == "cmd":
        at = next((i for i, a in enumerate(rest) if a.lower() in ("/c", "/k", "//c", "//k")), None)
        return _said(rest[at + 1:]) if at is not None else None
    if prog in ("powershell", "pwsh"):
        at = next((i for i, a in enumerate(rest) if len(a) > 1 and "-command".startswith(a.lower())), None)
        return _said(rest[at + 1:]) if at is not None else None
    return None


_DELETING_TOOL = re.compile(r"(?:^|_)(?:delete|remove|forget|trash|erase|wipe|purge|destroy|drop)(?:_|$)", re.I)


def keep_backslashes(text: str) -> str:
    """The text with the backslashes of unquoted Windows paths (C:\\Users\\me\\a.csv, \\\\server\\share) doubled, so that reading
    it as the shell does leaves them in."""
    masked, out, at = _scan(text)[0].ljust(len(text)), [], 0
    for m in re.finditer(r"(?<!\S)(?:[A-Za-z]:|\\)\\[^\s;&|<>()\"']*", text):
        if masked[m.start()] != " " or text[m.start()] == "\\":        # inside quotes they are kept anyway
            out += [text[at:m.start()], m.group(0).replace("\\", "\\\\")]
            at = m.end()
    return "".join(out) + text[at:]


def words_of(seg: str) -> list | None:
    """The words of one command as _tokens reads them, with Windows paths whole."""
    return _tokens(keep_backslashes(seg))


def unwrap(script: str) -> str:
    """The command with each shell it starts (bash -c '...', cmd /c ..., powershell -c "...") replaced by what that shell
    runs: that is what the question is about. Several steps whose output goes to one file, and a shell that is fed text, stay as they are."""
    s, out, at = str(script or ""), [], 0
    if "<<" in s or not re.search(r"sh\b|\beval\b|\bcmd\b|powershell", s, re.I):
        return s
    for m in [*re.finditer(r"&&|\|\||[;|\n]", _scan(s)[0]), None]:
        seg = s[at:m.start() if m else len(s)]
        w = words_of(seg) or []
        while len(w) > 1 and (re.match(r"[A-Za-z_]\w*\+?=", w[0]) or w[0] in ("sudo", "env", "time", "nohup", "command", "exec")):
            w = w[1:]
        inner = inner_script(w)
        if inner and writes(seg):                          # one step whose output goes to a file keeps that part
            to = re.search(r"\s(?:\d|&)?>", _scan(seg)[0])
            inner = f"{unwrap(inner)} {seg[to.start():]}" if to and len(_segments(inner)) == 1 else None
            out += [f" {inner} " if inner else seg, m.group(0) if m else ""]
            at = m.end() if m else at
            continue
        out += [f" {unwrap(inner)} " if inner else seg, m.group(0) if m else ""]
        at = m.end() if m else at
    return "".join(out)


def _shell_text(cmd: str) -> str:
    """The command without the text it hands to a program (a heredoc's lines), unless that program is a shell: `del x`
    in Python is no delete of a file."""
    out, at = "", 0
    for m in re.finditer(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n", cmd):
        if m.start() < at or re.search(r"\b(?:ba|z|da|k)?sh\b[^\n;&|]*$", cmd[:m.start()]):
            continue
        end = re.search(r"^[ \t]*" + re.escape(m.group(2)) + r"[ \t]*$", cmd[m.end():], re.M)
        out, at = out + cmd[at:m.end()], m.end() + end.end() if end else len(cmd)
    return out + cmd[at:]


_LEAVES = re.compile(r"(?<![\w./-])(?:nohup|setsid|disown|start-job|start-threadjob)(?![\w./-])"
                     r"|(?:(?<![\w./-])start-process|(?:^|[;&|({\n])\s*start(?:\.exe)?)(?=\s)(?![^;|\n]*\s[-/]wait\b)", re.I)


def leaves_running(cmd: str) -> bool:
    """A program of this command may go on after the command is over: `make.py &`, nohup, setsid, disown, start, Start-Process,
    Start-Job, also in a shell of its own. An & between two commands of cmd, in a quote or in Python code leaves nothing."""
    for script, win in _inner_scripts(_shell_text(cmd)):
        text = _scan(script)[0]
        if _LEAVES.search(text) or re.search(r"&[ \t]*(?:\n|$)" if win else r"(?<![&>|<])&(?![&>])", re.sub(r"&&", "  ", text)):
            return True
    return False


# A line that only names a program or asks its version, whole: nothing in it runs but the looking up.
_ONLY_ASKS = re.compile(r"\s*(?:(?:ba|z|da|k)?sh\s+-c\s+(?P<q>['\"]))?\s*(?:(?:which|type|whereis|command\s+-v)\s+[\w.-]+|[\w./-]+\s+--version)\s*(?(q)(?P=q))\s*")


def read_as(cmd: str) -> tuple:
    """What a line that is one call of a Windows shell runs, once wincmd.py has read all of it; () for any other line."""
    segs = _segments(cmd or "")
    w = words_of(segs[0]) or [] if len(segs) == 1 and "$(" not in cmd and "`" not in cmd else []
    if not w or _prog_name(w[0]).lower() not in ("powershell", "pwsh", "cmd"):
        return ()
    got = WC.forms(cmd)
    return () if WC.UNREAD in got or cmd in got else got


def deletes(cmd: str) -> bool:
    """Some step of the command deletes, however it is written (/bin/rm, rm.exe, cmd /c del, bash -c 'rm x'): its yes is
    for this once, never for a folder or a chat."""
    if _ONLY_ASKS.fullmatch((cmd or "").strip()):
        return False
    if DELETES.search(cmd or ""):
        return True
    ran = read_as(cmd or "")
    if ran:                                       # read to the end, -EncodedCommand too: what it runs is what counts
        return any(deletes(c) for c in ran)
    for seg in _segments(_shell_text(cmd or "")):
        named = re.match(r"\s*[\"']?(?:`([^`]*)`|\$\(.*\))", seg, re.S)      # `which rm` a.csv, $(which rm) a.csv: the program is what it prints
        if named and set(re.split(r"[^\w-]+", named.group(0).lower())) & DELETE_PROGS:
            return True
        w = words_of(seg) or seg.split()
        while w and re.match(r"[A-Za-z_]\w*=|(?:do|then|else|if|while|until|!|\(|\{)$", w[0]):
            w = w[1:]
        if not w:
            continue
        progs = [_prog_name(x.lstrip("({")).lower() for x in w]
        if "&" in w and deletes(" ".join(w[w.index("&") + 1:])):       # `dir & del a.csv`: & separates in cmd
            return True
        if progs[0] in DELETE_PROGS or progs[:2] == ["gio", "trash"] or progs[0] in RUN_NEXT and set(progs) & DELETE_PROGS:
            return True
        for i, p in enumerate(progs):
            inner = inner_script(w[i:])
            if inner and inner != cmd and deletes(inner):
                return True
            if p in ("powershell", "pwsh") and any(re.match(r"-e(?:nc?\w*|c)?$", a, re.I) for a in w[i + 1:]):
                return True                       # -EncodedCommand: nobody can read what it does
        if re.match(r"(?:python[\d.]*|perl|ruby|node|php)$", progs[0]) and _CODE_DELETES.search(" ".join(w[1:])):
            return True
    return False


def deleting_tool(name: str) -> bool:
    """A tool whose name says that it deletes (delete_scheduled_task, memory_forget)."""
    return bool(_DELETING_TOOL.search(str(name or "").replace("-", "_").split("__")[-1]))


def _deletes_unasked_ok(cmd: str, root, cwd=None, made=None) -> bool:
    """Every delete in cmd is a plain rm that scratch_rm clears (named files in the project or temp, caches), and no
    named file in the project that it deletes is one the user already had: only files this chat made (`made`, full
    paths) or that are not there. Omar, 0.0.19: `rm sample.csv` ran without a question while Settings said "asks
    before deleting"."""
    hits = [m.group(0).strip(" ;&|(`\n").lower() for m in DELETES.finditer(cmd)]
    if re.search(r"\bxargs\s[^;&|\n]*?-I\s*(\S+)\s+\1(?:\s|$)", cmd):
        return False                          # the program xargs runs is what the step before it printed
    if not hits:
        return not deletes(cmd) or bool(read_as(cmd))      # read: sandbox_auto_ok judges each thing it runs. Else bash -c 'rm a.csv', cmd /c del a.csv: a delete this cannot follow
    if scratch_delete_ok(cmd, root, cwd, made):
        return True                           # only scratch: temp, this chat's own files and folders, caches
    if any(h != "rm" for h in hits) or re.search(r"(?<![\w-])rm\s+[^;&|\n]*[*?\[]", cmd):
        return False                          # rmdir, find -delete, a script's rmtree, a wildcard: ask
    if not scratch_rm(re.sub(r"(?<![\w-])rm\s+(?!-)", "rm -f ", cmd), root,
                      None if cwd is None else os.path.relpath(str(cwd), str(root))):
        return False
    r = Path(os.path.realpath(str(root)))
    mine = {os.path.realpath(str(m)) for m in (made or ())}
    for t in _rm_targets(cmd, r, cwd):
        if t.name in _CACHE_DIRS or not _within(t, r, strict=True):
            continue                          # a cache folder, or a temp file (scratch_rm checked where it is)
        if (t.exists() or t.is_symlink()) and str(t) not in mine:
            return False                      # the user's own file: deleting it asks
    return True


def _git_shelves_unasked_ok(cmd: str, root, cwd=None, touched=None) -> bool:
    """`git stash` (push or save) and `git restore` of a file with uncommitted changes shelve or throw away work. They run
    unasked only when every changed file is one this chat changed (`touched`): Omar, 0.0.19, ran `git stash` and
    `git stash pop` five times over his own hand edit with no card."""
    if "git" not in cmd:
        return True
    here = Path(os.path.realpath(str(cwd or root)))
    for seg in _segments(cmd):
        w = _tokens(seg) or []
        while w and re.match(r"^[A-Za-z_]\w*=", w[0]):
            w = w[1:]
        if w and w[0] in ("cd", "pushd"):               # release review: `cd sub && git restore u.txt` counts from sub
            if len(w) != 2 or w[1] == "-" or any(ch in w[1] for ch in "*?[$`~"):
                return False
            here = _real(here, w[1])
            continue
        if len(w) < 2 or os.path.basename(w[0]) != "git":
            continue
        i, at = 1, here
        while i < len(w) and w[i].startswith("-"):                 # git -C dir, --no-pager
            if w[i] == "-C" and i + 1 < len(w):
                at = _real(at, w[i + 1])
            i += 2 if w[i] in ("-C", "-c") else 1
        verb, rest = (w[i], w[i + 1:]) if i < len(w) else ("", [])
        if verb == "stash":
            sub = rest[0] if rest and not rest[0].startswith("-") else "push"
            if sub in ("push", "save") and _git_unmade_changes(
                    root, at, touched, any(a in ("-u", "--include-untracked", "-a", "--all") for a in rest)):
                return False
        elif verb == "restore" and not (any(a in ("--staged", "-S") for a in rest)
                                        and not any(a in ("--worktree", "-W") for a in rest)):
            paths = [a for a in rest if not a.startswith("-")]
            if paths and _git_dirty(root, at, paths) and not _only_touched(root, at, paths, touched):
                return False
        elif verb == "switch" and any(a in ("-f", "--force", "--discard-changes") for a in rest):
            return False                                           # throws away local changes
        elif verb == "checkout":
            if any(a in ("-f", "--force") for a in rest):
                return False
            if any(a in ("-b", "-B", "--orphan") for a in rest) and "--" not in rest:
                continue                                           # a new branch: the work comes along
            # `checkout [<ref>] [--] <paths>`: the words that name files here are what it overwrites
            paths = rest[rest.index("--") + 1:] if "--" in rest else \
                [a for a in rest if not a.startswith("-") and os.path.lexists(os.path.join(str(at), a))]
            if paths and _git_dirty(root, at, paths) and not _only_touched(root, at, paths, touched):
                return False
    return True


def _only_touched(root, cwd, paths, touched) -> bool:
    """Every path is a file this chat changed."""
    made = {os.path.realpath(str(x)) for x in (touched or ())}
    base = str(cwd or root)
    return all(os.path.realpath(os.path.join(base, p)) in made for p in paths)


def _rm_targets(cmd: str, root: Path, cwd=None) -> list | None:
    """The paths the rm commands in cmd name, resolved from where each one runs (a `cd` before it counts). None when
    an rm or cd argument is not spelled out ($VAR, ~, backticks): what it deletes cannot be judged."""
    try:
        lex = shlex.shlex(cmd, posix=True, punctuation_chars=";&|<>()\n")
        lex.whitespace = " \t\r"
        lex.whitespace_split = True        # a ":" or "@" in a path (C:/x, a@b) stays inside its word
        toks = list(lex)
    except ValueError:
        return []
    at = _Folders(Path(os.path.realpath(str(cwd))) if cwd is not None else root)
    out, seg = [], []
    for t in toks + [";"]:
        if t and set(t) <= set(";&|<>()\n"):
            if seg and (seg[0] in ("cd", "pushd") or os.path.basename(seg[0]) == "rm" or "rm" in seg) \
                    and any(re.search(r"[$`~]", a) for a in seg[1:]):
                return None
            if seg and at.step(seg, t):
                pass
            elif seg and os.path.basename(seg[0]) == "rm":
                if at.lost:
                    return None
                opts = True
                for a in seg[1:]:
                    if opts and a == "--":
                        opts = False
                    elif not (opts and a.startswith("-") and a != "-"):
                        out += [_real(h, a) for h in at.now]
            at.separator(t)
            seg = []
        else:
            seg.append(t)
    return out


_PATHLIKE = re.compile(r"(?<![\w.:/-])(~[\w.~/-]*|/[\w.~/-]*|\.\./[\w.~/-]*)")


def _home() -> Path | None:
    try:
        return Path(os.path.realpath(os.path.expanduser("~")))
    except (OSError, ValueError):
        return None


def url_argument(cmd: str) -> bool:
    """A program is handed a web address as a plain word (`python3 fetch.py https://x/y.csv`): it will reach the
    internet, which the offline sandbox would only let fail. A URL inside quoted code or printed by echo is not."""
    for seg in _segments(cmd):
        w = _tokens(seg) or seg.split()
        while w and re.match(r"^[A-Za-z_]\w*=", w[0]):
            w = w[1:]
        if not w or os.path.basename(w[0]) in ("echo", "printf", "true", ":"):
            continue
        if re.search(r"(?:^|\s)(?:https?|ftp|wss?)://", _scan(seg)[0]):
            return True
    return False


# ---------- deleting scratch without a question (the way Claude Code's auto mode judges deletes) ------------------
# Claude Code's auto mode lets routine work run and stops only for actions that destroy something the user would want
# back. Deleting the agent's own leftovers is routine: temp files and folders, what this chat made, caches and build
# output. Deleting anything the user already had still asks. Every target is resolved (wildcards expanded) and judged
# on its own; a target that cannot be spelled out ($VAR, ~, backticks, a computed path) asks.
_PY_DELETE = re.compile(r"\b(?:shutil\.rmtree|os\.(?:remove|unlink|rmdir|removedirs))\(\s*(?:r|f)?(['\"])([^'\"]+)\1\s*[,)]")
_PATHLIB_DELETE = re.compile(r"\bPath\(\s*r?(['\"])([^'\"]+)\1\s*\)\.(?:unlink|rmdir)\(")
_SCRATCH_TREE_LIMIT = 5000


def own_folder(root) -> bool:
    """root is a chat's own folder, the one meshpool made for a chat with no folder of the user's (chats/<id>): every
    file in it is meshpool's, so the agent may change or delete anything in it without a question (0.0.43)."""
    try:
        from meshpool_harness import project_store as PS
        return bool(root) and PS.is_scratch(str(root))
    except Exception:  # noqa: BLE001 - unknown: treated as the user's folder
        return False


def _scratch_target(t: Path, r: Path, mine: set) -> bool:
    """t is the agent's scratch: missing, strictly inside a temp folder (and not the project), a file or folder this
    chat made, a cache or build folder in the project, or anything inside a chat's own folder (own_folder)."""
    if t == r or t in r.parents or ".git" in t.parts:
        return False
    if _within(t, r, strict=True) and own_folder(r):
        return True
    temps = _temp_roots()
    in_temp = any(_within(t, tb, strict=True) for tb in temps) and not _within(t, r, strict=False)
    if not (t.exists() or t.is_symlink()):
        return in_temp                              # a name that is not there proves nothing, except in temp
    if str(t) in mine:
        return True
    if t.is_dir() and not t.is_symlink() and _within(t, r, strict=True):
        if _regen(t, r) or t.name in _CACHE_DIRS:
            return True
        n = 0                                       # a folder this chat filled: every file in it is one it made
        for dp, dns, fns in os.walk(str(t)):
            if ".git" in dns:
                return False
            for f in fns:
                n += 1
                if n > _SCRATCH_TREE_LIMIT or os.path.realpath(os.path.join(dp, f)) not in mine:
                    return False
        return n > 0
    if _within(t, r, strict=True):
        return _regen(t, r) or t.name in _CACHE_DIRS
    return in_temp and not any(t == tb for tb in temps)


def _glob_targets(paths: list) -> list | None:
    """Wildcards expanded to what they match now. A pattern whose folder is a temp folder itself (rm -rf /tmp/*) or
    that has no literal part in its name is not judged: None."""
    import glob as _glob
    temps = _temp_roots()
    out = []
    for t in paths:
        if any(ch in t.name for ch in "*?["):
            lit = re.sub(r"[*?\[\]]", "", t.name)
            if len(lit) < 2 or Path(os.path.realpath(str(t.parent))) in temps:
                return None
            hits = [Path(os.path.realpath(g)) for g in _glob.glob(str(t))]
            if not hits:
                return None                         # matches nothing now: what it would match later is not known
            out += hits
        else:
            out.append(t)
    return out


def scratch_delete_ok(cmd: str, root, cwd=None, made=None) -> bool:
    """Every delete in cmd only removes scratch (_scratch_target): rm (any flags, wildcards expanded), rmdir,
    `find <scratch folder> ... -delete`, and in a script shutil.rmtree / os.remove / Path(...).unlink with a literal
    path. False when cmd deletes nothing judgeable or anything that is the user's."""
    if not cmd or re.search(r"[`]|\$\(|\$\{?[A-Za-z_]", cmd) or re.search(r"(?:^|\s)~", cmd):
        return False
    if any(not m.group(0).lstrip().lower().startswith("rm") for m in DESTRUCTIVE.finditer(cmd)):
        return False                                # git reset, dd, a pipe into sh: not a scratch delete
    if re.search(r"\b(?:sudo|xargs|doas)\b", cmd):
        return False
    r = Path(os.path.realpath(str(root)))
    here = Path(os.path.realpath(str(cwd))) if cwd is not None else r
    at = _Folders(here)
    mine = {os.path.realpath(str(m)) for m in (made or ())}
    targets: list = []
    hits = [m.group(0).strip(" ;&|(`\n").lower() for m in DELETES.finditer(cmd)]
    if not hits:
        return False
    try:
        lex = shlex.shlex(cmd, posix=True, punctuation_chars=";&|<>()\n")
        lex.whitespace = " \t\r"
        lex.whitespace_split = True
        toks = list(lex)
    except ValueError:
        toks = None
    if toks is not None:
        seg: list = []
        for tk in toks + [";"]:
            if tk and set(tk) <= set(";&|<>()\n"):
                if seg:
                    prog = os.path.basename(seg[0])
                    if at.step(seg, tk):
                        pass
                    elif at.lost:
                        return False
                    elif prog in ("rm", "rmdir", "unlink"):
                        for a in seg[1:]:
                            if not a.startswith("-"):
                                targets += [_real(h, a) for h in at.now]
                    elif prog == "find" and ("-delete" in seg or ("-exec" in seg and "rm" in seg)):
                        roots = [a for a in seg[1:] if not a.startswith("-") and not a.startswith("(")][:1]
                        if not roots:
                            return False
                        targets += [_real(h, roots[0]) for h in at.now]
                    elif prog in ("shred", "truncate", "srm"):
                        return False
                at.separator(tk)
                seg = []
            else:
                seg.append(tk)
    for rx in (_PY_DELETE, _PATHLIB_DELETE):        # deletes inside a script (python -c, a heredoc)
        for m in rx.finditer(cmd):
            targets += [_real(h, m.group(2)) for h in at.now]
    script_deletes = len(re.findall(r"\bshutil\.rmtree\b|\bos\.(?:remove|unlink|rmdir|removedirs)\b|\.unlink\s*\(|"
                                    r"\.rmdir\s*\(|\bfs\.(?:rm|unlink|rmdir)|\.(?:rmSync|unlinkSync|rmdirSync)\s*\(", cmd))
    literal_script = len(_PY_DELETE.findall(cmd)) + len(_PATHLIB_DELETE.findall(cmd))
    if script_deletes > literal_script:
        return False                                # a delete whose path the script computes: ask
    if not targets:
        return False
    expanded = _glob_targets(targets)
    if expanded is None:
        return False
    return all(_scratch_target(t, r, mine) for t in expanded)


def sandbox_auto_ok(cmd: str, root, cwd=None, made=None, touched=None) -> bool:
    """A command that may run without a question inside the OS sandbox (writes only in the project and temp folders,
    network cut): it does not reach the network or install software, and every path it names is in the project, a
    temp folder, or outside the user's home folder (programs, system files). A path elsewhere in the home folder
    (~/.ssh, ~/Documents outside the project) still asks, as do deletes of the user's files (`made`: the files this
    chat made, which it may delete) and git's risky verbs (GIT_ASK). Compound commands are fine: the sandbox confines
    them all."""
    cmd = commit_message_inert(cmd)                    # a commit message is text, whatever paths or words it holds
    return all(_sandbox_auto_ok(c, root, cwd, made, touched) for c in (cmd, *WC.forms(cmd))) and \
        not any(destructive(c) for c in WC.forms(cmd))


def destructive(cmd: str) -> bool:
    """DESTRUCTIVE, read through the Windows shells and program names the command goes through (wincmd.py)."""
    return any(DESTRUCTIVE.search(c) for c in (str(cmd or ""), *WC.forms(cmd)))


def _sandbox_auto_ok(cmd: str, root, cwd, made, touched) -> bool:
    if _ONLY_ASKS.fullmatch((cmd or "").strip()):
        return True
    if not cmd or not cmd.strip() or NETWORK.search(cmd) or _HOME_REF.search(cmd) or GIT_ASK.search(cmd) or \
            url_argument(cmd):
        return False
    if cwd is not None and not _inside(str(cwd), root):
        return False
    said = unwrap(cmd)                                 # bash -c 'scp a.csv me@host:': what the inner shell runs counts too
    if said != cmd and not sandbox_auto_ok(said, root, cwd, made, touched):
        return False
    if re.search(_GIT + r"commit\b[^;&|\n]*--amend\b", cmd) and amend_pushed(root):
        return False
    if not _deletes_unasked_ok(cmd, root, cwd, made):
        return False
    if not _git_shelves_unasked_ok(cmd, root, cwd, touched if touched is not None else made):
        return False
    # paths from the words of the command (when it parses) and from anywhere in its text, heredoc bodies and
    # `python -c` code included: '/home/u/.ssh/id_rsa' inside a script is a path like any other
    toks = _tokens(cmd.replace("&&", " ").replace("||", " ").replace("|", " ").replace(";", " ")) or []
    # a lone "/" found in the text is division in code (a / b), not the root folder; as a word (find /) it counts
    cands = [v for a in toks for v in _arg_paths(a)] + [v for v in _PATHLIKE.findall(cmd) if v != "/"]
    cands += _WINPATH.findall(cmd) + _UNCPATH.findall(cmd)      # C:\Users\me\.ssh (no sandbox there: Windows)
    home, _temps = _home(), _temp_roots()
    for v in cands:
        v = v.strip("'\"")
        if not (v.startswith(("/", "~", "..", "./")) or "/" in v or "\\" in v):
            continue                                  # a word, not a path
        if _inside(v, root, cwd):
            continue
        try:
            rp = _real(cwd or root, os.path.expanduser(v))
        except (OSError, ValueError):
            return False
        # the user's own files outside the project, or a folder above them (find /, ls /home). Checked before the
        # temp folders: a home folder can sit under one.
        if home is not None and (rp == home or home in rp.parents or rp in home.parents):
            return False
        if os.name == "nt" and other_drive(v, str(rp), _program_folders() + [str(t) for t in _temps]):
            return False
    return True


# git verbs that always ask: the network, history rewrites, clean, and git's own config and hooks (a hook or a config
# value runs programs later, outside any sandbox).
GIT_ASK = re.compile(
    _GIT + r"(?:push|pull|fetch|clone|clean|rebase|filter-branch|filter-repo|submodule|update-ref|replace|prune|gc"
    r"|reflog\s+(?:expire|delete)|remote\s+(?:add|set-url|remove|rm|rename|prune|update|set-head|set-branches)"
    r"|reset\s+(?:[^;&|\n]*\s)?--(?:hard|merge|keep)|config(?!\s+(?:--get\S*|--list|-l)\b))\b"
    r"|\.git[\\/]+(?:hooks|config)\b|\bcore\.hooksPath\b", re.I)


def _look_git(*args: str) -> list:
    """argv for git calls that only look (the checks before an approval): never the repository's own programs, never
    .git/index.lock (core.tools.SAFE_GIT_OPTS)."""
    from meshpool_harness.core.tools import safe_git
    return safe_git(*args)


def amend_pushed(root) -> bool:
    """HEAD is already on a remote branch, so amending it rewrites history others may have (or git cannot tell)."""
    import subprocess
    try:
        r = subprocess.run(_look_git("-C", str(root), "branch", "-r", "--contains", "HEAD"), capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=10)
    except (OSError, subprocess.SubprocessError):
        return True
    return r.returncode != 0 or bool(r.stdout.strip())


def _segments(cmd: str) -> list[str]:
    """The commands of a chain (&& || ; | and newlines), split where the shell splits, never inside quotes."""
    return [s for s, _ in _steps(cmd)]


def _steps(cmd: str) -> list[tuple]:
    """[(command, the separator after it)] of a chain."""
    masked, out, at = _scan(cmd)[0], [], 0
    for m in re.finditer(r"&&|\|\||[;|\n]", masked):
        out.append((cmd[at:m.start()].strip(), m.group(0)))
        at = m.end()
    out.append((cmd[at:].strip(), ""))
    return [x for x in out if x[0]]


_COMMIT_VALUE = {"-m", "--message", "-F", "--file", "-C", "-c", "--reuse-message", "--reedit-message", "--author",
                 "--date", "--fixup", "--squash", "-t", "--template", "--cleanup", "--trailer"}
_COMMIT_BAD = {"-p", "--patch", "--interactive", "-i", "--include", "-o", "--only", "-e", "--edit", "--pathspec-from-file"}


def _git_dirty(root, cwd, files) -> bool:
    """Any of these files has changes not yet committed (or git cannot tell): restoring it throws them away."""
    import subprocess
    try:
        r = subprocess.run(_look_git("-C", str(cwd or root), "diff", "--quiet", "HEAD", "--", *files),
                           capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return True
    return r.returncode != 0


def _git_unmade_changes(root, cwd, chat_made, untracked: bool) -> bool:
    """Uncommitted changes the chat did not make (or git cannot tell): `git stash` would shelve the user's work."""
    import subprocess
    try:
        r = subprocess.run(_look_git("-C", str(cwd or root), "status", "--porcelain=v1", "-z",
                                     "--untracked-files=" + ("all" if untracked else "no")),
                           capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return True
    if r.returncode != 0:
        return True
    top = subprocess.run(_look_git("-C", str(cwd or root), "rev-parse", "--show-toplevel"), capture_output=True,
                         timeout=10, stdin=subprocess.DEVNULL).stdout.decode("utf-8", "replace").strip()
    made = {os.path.realpath(str(x)) for x in (chat_made or ())}
    parts = r.stdout.decode("utf-8", "replace").split("\0")
    i = 0
    while i < len(parts):
        e = parts[i]
        i += 1
        if len(e) < 4:
            continue
        paths = [e[3:]]
        if e[0] in "RC" and i < len(parts):
            paths.append(parts[i])                              # a rename lists the old name next
            i += 1
        if any(os.path.realpath(os.path.join(top, q)) not in made for q in paths):
            return True
    return False


def _git_local_seg(w: list, root, cwd, chat_made=None) -> bool:
    """One `git <verb> ...` (already split into words) that only writes the local repository."""
    if len(w) < 2 or w[0] != "git":
        return False
    verb, rest = w[1], w[2:]
    inside = lambda a: _inside(a, root, cwd)                     # noqa: E731
    exists = lambda a: os.path.lexists(os.path.join(str(cwd or root), os.path.expanduser(a)))   # noqa: E731
    if verb == "add":
        if any(a in ("-p", "--patch", "-i", "--interactive", "-e", "--edit") or a.startswith("--pathspec-from")
               for a in rest):
            return False
        return all(inside(a) for a in rest if not a.startswith("-"))
    if verb == "commit":
        skip = False
        for a in rest:
            if skip:
                skip = False
                continue
            if a in _COMMIT_BAD or a.split("=")[0] in _COMMIT_BAD:
                return False
            if a in _COMMIT_VALUE or (re.match(r"^-[a-zA-Z]*[mFCct]$", a) and not a.startswith("--")):
                skip = True                                     # its value follows (-m msg, -am msg, -F file)
                if a.endswith(("F", "t")) or a in ("--file", "--template"):
                    skip = False                                # a file: the next word is checked as a path
                continue
            if a.startswith("--amend") and amend_pushed(root):
                return False                                    # rewrites a commit that is already pushed
            if not a.startswith("-") and not inside(a):
                return False
        return True
    if verb == "stash":
        sub = rest[0] if rest and not rest[0].startswith("-") else "push"
        if sub not in ("push", "save", "list", "show", "apply", "pop", "create", "store"):
            return False                                        # drop, clear, branch: ask
        if sub in ("push", "save") and _git_unmade_changes(root, cwd, chat_made,
                                                           any(a in ("-u", "--include-untracked", "-a", "--all")
                                                               for a in rest)):
            return False                                        # shelving the user's own uncommitted work: ask
        return all(inside(a) for a in rest[1:] if not a.startswith("-") and sub == "push" and "--" in rest)
    if verb == "reset":
        return "--soft" in rest and not any(a in ("--hard", "--merge", "--keep", "--mixed") for a in rest)
    if verb == "restore":
        paths = [a for a in rest if not a.startswith("-")]
        ok = bool(paths) and all(a not in (".", ":/", "*") and inside(a) for a in paths) and \
            not any(a.startswith(("--pathspec-from", "-p", "--patch", "-s", "--source")) for a in rest)
        unstage = any(a in ("--staged", "-S") for a in rest) and not any(a in ("--worktree", "-W") for a in rest)
        # release review: restoring the working copy throws away uncommitted work (perhaps the user's): ask then
        return ok and (unstage or not _git_dirty(root, cwd, paths))
    if verb in ("checkout", "switch"):
        if any(a in ("-B", "-C", "--force", "-f", "--orphan", "-p", "--patch", "--force-create") for a in rest):
            return False
        if any(a in ("-b", "-c", "--create") for a in rest):    # a new branch (from here or a start point)
            return True
        if verb == "switch":
            return False                                        # switching branches: ask
        files = rest[rest.index("--") + 1:] if "--" in rest else [a for a in rest if not a.startswith("-")]
        return bool(files) and all(a not in (".", ":/", "*") and inside(a) and exists(a) for a in files) and \
            not _git_dirty(root, cwd, files)                    # it would throw away uncommitted changes: ask
    if verb == "branch":
        pos = [a for a in rest if not a.startswith("-")]
        return 1 <= len(pos) <= 2 and all(a in ("--track", "--no-track", "-q", "--quiet") for a in rest
                                          if a.startswith("-"))
    return False


_MSG_FILE = re.compile(r"""((?:-F|--file)(?:\s+|=)-)[ \t]*<<-?[ \t]*(['"])(\w+)\2[ \t]*\n.*?\n[ \t]*\3[ \t]*(?:\n|$)""",
                       re.S)


def commit_message_inert(cmd: str) -> str:
    """The command with the heredoc message of a `git commit` taken out: `-m "$(cat <<'EOF' ... EOF)"` becomes
    `-m "message"` and `-F - <<'EOF' ... EOF` becomes `-F -`. The delimiter is quoted, so the body is only text (nothing
    in it expands or runs); it is the commit message and no more. Any other heredoc stays as it is."""
    if "<<" not in (cmd or "") or not re.search(_GIT + r"commit\b", cmd):
        return cmd
    out = _msg_subst(cmd)
    return _MSG_FILE.sub(lambda m: m.group(1) + "\n", out) if _commit_flag(out, out.find("-F")) else out


_MSG_HEAD = re.compile(r"""((?:-\w*m|--message)(?:\s+|=))"\$\(\s*cat\s*<<(-?)\s*(['"])(\w+)\3[ \t]*\n""")


def _commit_flag(cmd: str, at: int) -> bool:
    """The option at `at` belongs to a `git ... commit` in the same command of the chain (not `bash -cm ...` after it)."""
    if at < 0:
        return False
    start = max(cmd.rfind(c, 0, at) for c in (";", "&", "|", "\n", "(")) + 1
    return bool(re.match(r"\s*(?:[A-Za-z_]\w*=\S*\s+)*" + _GIT + r"commit\b", cmd[start:at]))


def _msg_subst(cmd: str) -> str:
    """`-m "$(cat <<'EOF'` ... the FIRST line that is exactly EOF (tabs before it only with <<-), then `)"` at once:
    where bash ends the heredoc (release review, 0.0.18: a lazy match ran on to a later `EOF\n)"`, and the lines in
    between, which bash runs as commands, were taken for the message). Anything else is left as it is, so the checks
    that follow see it all."""
    out, i = [], 0
    while True:
        m = _MSG_HEAD.search(cmd, i)
        if not m:
            break
        delim, dash = m.group(4), m.group(2) == "-"
        pos, end = m.end(), None
        while pos <= len(cmd):
            nl = cmd.find("\n", pos)
            line = cmd[pos:] if nl < 0 else cmd[pos:nl]
            if (line.lstrip("\t") if dash else line) == delim:
                tail = re.match(r"\s*\)\"", cmd[(len(cmd) if nl < 0 else nl):])
                if tail:
                    end = (len(cmd) if nl < 0 else nl) + tail.end()
                break                                  # bash ends the heredoc here, whatever follows
            if nl < 0:
                break
            pos = nl + 1
        if end is not None and _commit_flag(cmd, m.start()):
            out.append(cmd[i:m.start()] + m.group(1) + '"message"')
        else:
            out.append(cmd[i:m.end()] if end is None else cmd[i:end])
        i = m.end() if end is None else end
    out.append(cmd[i:])
    return "".join(out)


def git_local_ok(cmd: str, root, cwd=None, chat_made=None) -> bool:
    """A command made only of local git writes in the project's repository and plain reads: add, commit (--amend only
    while the commit is not pushed), stash, reset --soft, restore, checkout of a file, and a new branch (git branch x,
    checkout -b, switch -c). The repository's config and hooks must not run programs (tools.git_config_safe), no
    path leaves the project, and nothing expands ($, backticks) or redirects. Push, pull, fetch, clone, reset --hard,
    clean, rebase, filter-branch and git config still ask."""
    from meshpool_harness.core import tools as T
    cmd = commit_message_inert(cmd)
    if not _git_shelves_unasked_ok(cmd, root, cwd, chat_made):
        return False                          # it would shelve or throw away work the chat did not make
    if not cmd or not cmd.strip() or re.search(r"[$`\r\x00-\x08\x0b-\x1f]", cmd) or writes(cmd) or \
            GIT_ASK.search(cmd) or NETWORK.search(cmd) or DESTRUCTIVE.search(cmd):
        return False
    if cwd is not None and not _inside(str(cwd), root):
        return False
    wrote = False
    for seg in _segments(cmd):
        if T.git_read_only(seg) or safe_read(seg, root, cwd):
            continue
        w = _tokens(seg)
        if not w or not _git_local_seg(w, root, cwd, chat_made):
            return False
        wrote = True
    return wrote and T.git_config_safe(root)


def undo_covers(path, root) -> str:
    """"" when Undo (checkpoints.py) keeps the file's contents and can put it back after a change; else why not."""
    from meshpool_harness import checkpoints as CK
    try:
        r = Path(os.path.realpath(str(root)))
        p = Path(os.path.realpath(str(path)))
        rel = p.relative_to(r)
    except (OSError, ValueError):
        return "it is outside the folder"
    if any(CK.left_out(r.joinpath(*rel.parts[:i])) for i in range(1, len(rel.parts))):
        return "Undo does not keep files in that folder"
    try:
        if p.exists() and p.stat().st_size > CK.MAX_FILE:
            return f"Undo does not keep files over {CK.MAX_FILE // 1_000_000} MB"
    except OSError:
        return "it cannot be read"
    rules = CK._ignore_rules(r)
    parts = rel.as_posix().split("/")
    if any(CK._ignored("/".join(parts[:i]), i < len(parts), rules) for i in range(1, len(parts) + 1)):
        return "the folder's .gitignore lists it, so Undo does not keep it"
    return ""


_OFFICE_ENDS = r"\.(?:pptx?|pptm|docx?|docm|xlsx?|xlsm|xlsb|odp|odt|ods|rtf)"
_OFFICE_FILE = re.compile(r"[^\s'\"<>|;&()]+" + _OFFICE_ENDS + r"\b", re.I)
# a command that can replace or rewrite a file it names: copy or move over it, redirect into it, or a script that saves
_REWRITES = re.compile(r"(?:^|[\s;&|(])" + _IN_BIN + r"(?:cp|mv|tee|dd|install|rsync|ln|truncate|soffice|libreoffice|unoconv|pandoc)(?=\s)"
                       r"|\.save\s*\(|\bto_excel\b|\bsave_as\b|\bSaveAs\b|open\([^)]*['\"][wa]b?\+?['\"]", re.I)


# the same in cmd and PowerShell, at the start of a command
_WIN_REWRITES = re.compile(r"(?:^|[;&|({\n])\s*(?:copy|move|xcopy|robocopy|ren|rename|cpi|mi|(?:copy|move|rename)-item|out-file|set-content)(?=\s)", re.I)
_ONLY_SAYS = frozenset("echo printf grep egrep fgrep rg".split())


def _inner_scripts(cmd: str, deep: int = 4):
    """(script, whether cmd or PowerShell runs it) for the command and each one a shell in it is started with, also behind env,
    sudo, timeout or xargs, and one inside another: a quote stands before its first word, so no pattern for a command sees it."""
    yield cmd, WC.outer_shell() == "ps"
    for seg in _segments(cmd) if deep and re.search(r"sh\b|\beval\b|\bcmd\b|powershell", cmd, re.I) else ():
        w = words_of(seg) or []
        if w and _prog_name(w[0]) in _ONLY_SAYS:
            continue
        for i, x in enumerate(w):
            inner = inner_script([x.lstrip("({!`$"), *w[i + 1:]])
            if inner:
                win = _prog_name(x).lower() in ("cmd", "powershell", "pwsh")
                yield from ((s, v or win and s == inner) for s, v in _inner_scripts(inner, deep - 1))
                break


_SAVES = re.compile(r"\.save\s*\(|\bto_excel\b|\bsave_as\b|\bSaveAs\b|open\([^)]*['\"][wa]b?\+?['\"]", re.I)
_SAVED_AS = re.compile(r"(?:\.save|\bto_excel|\bSaveAs)\s*\(\s*r?(['\"])([^'\"$`{}]+)\1|open\(\s*r?(['\"])([^'\"$`{}]+)\3\s*,[^)]*['\"][wa]b?\+?['\"]", re.I)
_COPIES = frozenset("cp install rsync ln copy xcopy robocopy cpi copy-item".split())
_ALL_NAMED = frozenset("mv tee truncate move ren rename mi move-item rename-item out-file set-content".split())     # mv: the open file goes away
_CONVERTS = frozenset("soffice libreoffice unoconv pandoc".split())


def _written(script: str, win: bool) -> str:
    """What the commands of a script write, one in quotes a line, and the folders they go to first; the whole script when a target is
    not spelled out ($1, a saved name). `cp Plan.xlsx copy.xlsx` and `md5sum Plan.xlsx > sums.txt` only read Plan.xlsx."""
    saves, to = _SAVES.findall(script), [m[1] or m[3] for m in _SAVED_AS.findall(script)]
    if len(to) < len(saves):
        return script
    out: list = []
    for seg in _segments(script):
        for seg in re.split(r"\s&\s", seg) if win else (seg,):
            masked = _OKREDIR.sub(lambda m: " " * len(m.group()), _scan(seg)[0])
            arrows = list(re.finditer(r"[\d&]?>{1,2}\|?", masked))
            to += [(words_of(seg[m.end():]) or ["$"])[0] for m in arrows]
            w = words_of(seg[:arrows[0].start()] if arrows else seg) or []
            names = [_prog_name(x.lstrip("({!`")).lower() for x in w]
            if names[:1] in (["cd"], ["pushd"]):
                out.append(seg)
            if not w or names[0] in _ONLY_SAYS:
                continue
            i = next((i for i, n in enumerate(names) if n in _COPIES | _ALL_NAMED | _CONVERTS | {"dd"}), None)
            if i is None:
                continue
            rest = [x.rstrip(")}") for x in w[i + 1:]]
            ops = [x for x in rest if not x.startswith("-") and not (win and re.fullmatch(r"/\w{1,2}", x))]
            if names[i] in _COPIES:
                at = next((k for k, x in enumerate(rest) if x == "-t" or x.lower() == "-destination"), None)
                if at is None and (len(ops) < 2 or any(x.startswith("--target") for x in rest)) or at == len(rest) - 1:
                    return script
                goal = ops[-1] if at is None else rest[at + 1]
                to += [goal, *(f"{goal.rstrip('/')}/{os.path.basename(x)}" for x in ops if x != goal and not re.search(_OFFICE_ENDS + "$", goal, re.I))]
            elif names[i] == "dd":
                to += [x[3:] for x in rest if x.startswith("of=")]
            elif names[i] in _CONVERTS:                      # to a PDF or a text it only reads; into the same kind it may be written over
                if any(re.match(r"\.?(?:pdf|txt|csv|html?|png|jpe?g|md|markdown|plain)\b", x, re.I) for x in rest):
                    continue
                to += ops
            else:
                to += ops
    if any(re.search(r"[$`{}*?]", x) for x in to):
        return script
    return "\n".join([*out, *(f'"{x}"' for x in to)])


def office_lock(path) -> bool:
    """The file is open in Word, Excel, PowerPoint (they leave ~$name, or ~$ and the name less its first one or two
    letters) or LibreOffice (.~lock.name#) right now."""
    try:
        f = Path(path)
        d, n = f.parent, f.name
        return any((d / x).exists() for x in ("~$" + n, "~$" + n[1:], "~$" + n[2:], ".~lock." + n + "#"))
    except (OSError, ValueError):
        return False


def open_office_write(cmd: str, root, cwd=None) -> str:
    """The open Office file a command may overwrite ("" for none): persona run, 0.0.18, `cp new.pptx Q3.pptx` replaced
    the deck the user had open in PowerPoint, without a question once ordinary work stopped asking. Such a command
    asks again; a command that only reads the open file does not."""
    name = _may_write_open(cmd, root, cwd)
    if name and not ((writes(cmd) or _REWRITES.search(cmd)) and _open_without_spaces(cmd, root, cwd)):
        from meshpool_harness.core import python_reads
        code = python_reads.may_write(cmd)
        if code:                                                 # Python that reads "Budget 2027.xlsx" and saves another file
            return _may_write_open(code[1], root, cwd) or _open_and_named(code[0], str(cwd or root), code[1])
    return name


def _may_write_open(cmd: str, root, cwd=None) -> str:
    """The open Office file named in a command, or in a script in it, that writes something."""
    for script, win in _inner_scripts(cmd) if cmd else ():
        if script == cmd and (writes(script) or _REWRITES.search(script)):
            name = _open_in_command(cmd, root, cwd)
        elif writes(script) or _REWRITES.search(script) or win and _WIN_REWRITES.search(script):
            text = _written(script, win)
            name = _open_in_command(text, root, cwd) or (_open_in_command(cmd, root, cwd) if text == script != cmd else "")
        else:
            continue
        if name:
            return name
    return ""


def _open_in_command(cmd: str, root, cwd=None) -> str:
    """The open Office file the command names, or ""."""
    return _open_without_spaces(cmd, root, cwd) or _open_and_named(cmd, str(cwd or root))


def _open_without_spaces(cmd: str, root, cwd=None) -> str:
    for m in _OFFICE_FILE.finditer(cmd):
        v = os.path.expanduser(m.group(0).strip("'\""))
        f = v if os.path.isabs(v) else os.path.join(str(cwd or root), v)
        if office_lock(f):
            return os.path.basename(f)
    return ""


def _bare(text: str) -> str:
    """A name or a command without what a shell or a script puts around and inside a name: its quotes and backslashes."""
    return re.sub(r"""[\\'"]""", "", unicodedata.normalize("NFC", text)).casefold()


def _open_and_named(cmd: str, cwd: str, more: str = "") -> str:
    """An open Office file that the command names, found from the other end: the lock files in the folders it works in or names,
    and then whether the command holds the name one of them stands for. The pattern above cuts "Budget 2027.xlsx" at the space.
    more: a text that names folders only."""
    words = [x for c in (cmd, more) for x in [x for q in "'\"" for x in re.findall(f"{q}([^{q}\n]{{1,500}}){q}", c)] + (_tokens(c) or c.split())]
    folders = [cwd]
    for w in dict.fromkeys(x.replace("\\", "/") for x in words[:400] if len(x) < 500 and "\0" not in x):
        for base in folders[:8]:                             # one may be named from another: cd "To do" && cp x "May/..."
            f = os.path.normpath(os.path.join(base, os.path.expanduser(w)))
            d = f if os.path.isdir(f) else os.path.dirname(f)
            if d not in folders and len(folders) < 40 and os.path.isdir(d):
                folders.append(d)
    said = [unicodedata.normalize("NFC", x).casefold() for x in (cmd, cmd.replace("\\", "/"))]       # the second for Windows paths
    for d in folders:
        try:
            names = os.listdir(d)
        except OSError:
            continue
        locks = ("~$", ".~lock.")
        if not any(n.startswith(locks) for n in names):
            continue
        # in this folder, or in one that only the run knows ($OUT/, {out}/)
        here = re.compile(r"(?:^|[^\w.-])(?:\.{1,2}|\$\w+|" + re.escape(_bare(os.path.basename(d))) + r")/$|[})%]/$")
        for n in names:
            if n.startswith(locks) or not re.search(_OFFICE_ENDS + "$", n, re.I) or not office_lock(os.path.join(d, n)):
                continue
            plain = unicodedata.normalize("NFC", n).casefold()
            written = re.compile(r"""[\\'"]*""".join(map(re.escape, _bare(n))) + r"""(?![\\'"]*\w)""")
            for text in said:
                for m in written.finditer(text):
                    raw = text[max(0, m.start() - 300):m.start()]
                    before = _bare(raw)
                    if re.search(r"[\w.-]\Z", before) or _goes_on(raw, m.group() == plain):
                        continue                             # "Old Budget 2027.xlsx" is another file
                    if before[-1:] != "/" or here.search(before):
                        return n
    return ""


def _goes_on(before: str, plain: bool) -> bool:
    """The name began before this: "New Budget 2027.xlsx" in quotes, or New\\ Budget\\ 2027.xlsx. before: the command up to
    "Budget"; plain: the rest stands there without a quote or backslash of its own, so its spaces are inside quotes that began earlier."""
    return before.endswith("\\ ") or plain and bool(re.search(r"[^\s,;:=|<>(\\'\"][ \t]+$", before))


def approve_with_scope(approve, kind, title, detail, scope: str, save: bool = True):
    """Call an approver, passing `scope` (what a yes for the chat covers) and `save` (False: there is nothing to save for
    the folder, so that choice is not offered) only when its signature accepts them."""
    try:
        ps = inspect.signature(approve).parameters
        anything = any(p.kind is p.VAR_KEYWORD for p in ps.values())
    except (TypeError, ValueError):
        ps, anything = {}, False
    more = {}
    if scope and (anything or "scope" in ps):
        more["scope"] = scope
    if not save and (anything or "save" in ps):
        more["save"] = False
    return approve(kind, title, detail, **more)


# --- the saved rule file (G-05) -------------------------------------------------------------------------------

def user_path() -> Path:
    return C.home() / "permissions.json"


def project_path(root) -> Path:
    return Path(root) / ".meshpool" / "permissions.json"


def check_rule(rule, kind: str = "") -> str:
    """"" when the rule is acceptable (for the list `kind`: allow, ask or deny), else why not."""
    if not isinstance(rule, str) or not rule.strip():
        return "The rule is empty."
    if len(rule) > 300 or "\n" in rule or "\r" in rule:
        return "A rule is one line of at most 300 characters."
    if rule.strip().startswith("bash:") and not rule.strip()[5:].strip():
        return "A bash rule needs a command pattern, for example bash:npm test*."
    if kind == "allow" and bare_command_rule(rule.strip()):
        return "A rule that allows every command is not used. Name the command, for example bash:npm test*."
    return ""


def list_rules(path) -> dict:
    d = fsio.read_json(path, default={}) if Path(path).exists() else {}
    d = d if isinstance(d, dict) else {}
    return {k: [x for x in (d.get(k) or []) if isinstance(x, str)] for k in ("allow", "ask", "deny")}


def _edit(path, kind: str, rule: str, add: bool) -> dict:
    if kind not in ("allow", "ask", "deny"):
        raise ValueError("kind is allow, ask or deny")
    rule = rule.strip()
    if add and check_rule(rule, kind):
        raise ValueError(check_rule(rule, kind))

    def fn(d):
        d = d if isinstance(d, dict) else {}
        cur = [x for x in (d.get(kind) or []) if isinstance(x, str)]
        if add and rule not in cur:
            cur.append(rule)
        if not add:
            cur = [x for x in cur if x != rule]
        d[kind] = cur
        d.setdefault("allow", []); d.setdefault("deny", [])
        return d
    fsio.update_json(path, fn, default={})
    return list_rules(path)


def add_rule(path, kind: str, rule: str) -> dict:
    return _edit(path, kind, rule, True)


def remove_rule(path, kind: str, rule: str) -> dict:
    return _edit(path, kind, rule, False)
