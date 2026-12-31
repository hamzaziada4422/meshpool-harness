"""What a turn read and what it wrote itself, told from its tool calls. For the figure check (agent/honesty.py): only what was read
can show where a figure comes from.

- A command that shows, searches, copies or converts a file: what it prints, or puts into another file with ">", is the file's.
- What a script of this turn or the agent's own text ("echo", a here-document) put into a file is the agent's, however it is read back.
  Only a call that is seen to write a file makes it the agent's: any other new file may be the person's, who works in the same folder.
- A script file that runs is read for the files it names, and these are looked up on the disk. What a script from before the turn writes
  is not called the agent's: it may be the person's own export.
- The text of programs and of meshpool's own guides is no source, and a figure the agent typed in its own code is none either.
- A tool of a connector: read, unless its name or its SQL says that it writes, or it runs code.

Each call is looked at once, so the time grows with the length of the turn and not with its square."""
from __future__ import annotations

import fnmatch
import json
import os
import re
import sys
import time
from itertools import islice
from pathlib import Path

from meshpool_harness.ui import bundle_steps as BS          # "is this name written to here": the same rules as for the files of a step

WEB, READ = "a web page the agent fetched", "what the agent read"
# Files whose figures come from nobody's papers: programs and their settings, fonts, sound and video, drawings nothing here opens
NO_SOURCE = frozenset("""py js mjs cjs ts tsx jsx java c h cc cpp hpp cs go rs rb php sh bash zsh bat cmd ps1 swift kt lua pl r m vue svelte css scss sass less
    lock map ini cfg conf env toml pyc pkl ico icns cur ttf otf woff woff2 eot exe dll so dylib msi pkg deb rpm apk class wasm o a lib bin dat tmp bak
    dwg dwf psb ai indd sketch fig xd eps cdr skp rvt mobi azw3""".split())
_OFFICE = ("docx", "pptx", "xlsx", "xlsm")
_PROGRAM = frozenset("py js mjs cjs ts sh bash zsh bat cmd ps1 rb pl r php lua go java".split())
NOT_THEIRS = re.compile(r"(?i)^(?:package(?:-lock)?|npm-shrinkwrap|composer|bower|tsconfig[\w.-]*|jsconfig)\.json$|^(?:pnpm-lock|package-lock)\.ya?ml$")

_GUIDES = Path(__file__).resolve().parents[2] / "defaults" / "skills"            # meshpool's own; a skill the person wrote is theirs

_BEGAN: dict[str, float] = {}


def began(root) -> None:
    """A turn begins in this folder: a file that is older is none of the agent's making, whatever a script calls it."""
    _BEGAN[str(root)] = time.time()


# ---------- a command, taken apart ---------------------------------------------------------------------------------------
_HERE = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n(.*?)(?:\n[ \t]*\2[ \t]*(?=\n|$)|\Z)", re.S)
_BIT = re.compile(r"(?P<q>'[^']*'|\"(?:\\.|[^\"\\])*\")|(?P<to>&>>?|\d?>>?(?:&\d)?|<)|(?P<op>&&|\|\||\|&?|[;\n&()])|(?P<w>(?:\\.|[^\s'\"|;&<>()\\])+)|(?P<gap>\s+)|.", re.S)
_SET = re.compile(r"([A-Za-z_]\w*)=(.*)", re.S)
_BEFORE = re.compile(r"sudo|time|nohup|env|exec|command|do|then|else|if|while|!|\{|timeout|\d+[smh]?", re.S)
_SHELLS = ("bash", "shell", "exec_command", "powershell", "bash_many", "bash_start", "run_terminal_cmd", "terminal", "start_process", "run_command", "execute_command")
_GOES_ON = ("bash_output", "write_stdin")                  # more of what the last command prints
_SHELL = {"bash", "sh", "zsh", "dash", "cmd", "powershell", "pwsh"}
_CODE = re.compile(r"(?:python[\d.]*|py|node|ruby|perl|rscript|php|deno|bun)$")
_RUNS = {"make", "npm", "npx", "yarn", "pnpm", "cargo", "go", "java", "gradle", "uv", "poetry", "bc", "expr", "seq"}
_SAYS = {"echo", "printf", "write-output", "write-host"}
_QUIET = set("""ls dir cd pwd wc stat du df date mkdir rm rmdir cp mv touch chmod chown ln export set source which file tree sleep kill pip pip3 apt apt-get
    brew test [ true false exit done fi esac uname whoami git clear""".split())
_CONVERTS = re.compile(r"2|to|conv|magick|pandoc")        # pdftotext a.pdf b.txt, xlsx2csv a.xlsx b.csv: the last file comes out of it
_UNPACKS = {"unzip", "tar", "7z", "unrar", "expand-archive"}
_COPIES = {"cp", "mv", "copy", "move", "copy-item", "move-item", "rsync", "ln"}
_EVAL = re.compile(r"-(?:[a-zA-Z]*[ceE]|r|-eval|-command|command)$|/c$")


def _parts(cmd: str):
    """[[(words, files written with ">", here-documents)]]: the statements of a command, each a list of its pipe's parts."""
    bodies: list[str] = []

    def keep(m):
        bodies.append(m.group(4))
        return f" \0{len(bodies) - 1}\0 {m.group(3)}\n"
    text = _HERE.sub(keep, cmd) if "<<" in cmd else cmd
    out, pipe, part, word, to = [], [], ([], [], []), None, ""

    def end_word():
        nonlocal word, to
        if word is not None:
            if to:
                if to != "<" and word not in ("/dev/null", "$null", "NUL"):
                    part[1].append(word)
                elif to == "<":
                    part[0].append(word)
                to = ""
            elif re.fullmatch("\0\\d+\0", word):
                part[2].append(bodies[int(word.strip("\0"))])
            else:
                part[0].append(word)
        word = None

    def end_part():
        nonlocal part
        end_word()
        if any(part):
            pipe.append(part)
        part = ([], [], [])
    comment = False
    for m in _BIT.finditer(text):
        kind, x = m.lastgroup, m.group()
        if comment and x != "\n":
            continue
        comment = False
        if kind == "op":
            end_part()
            if x not in ("|", "|&") and pipe:
                out.append(pipe)
                pipe = []
        elif kind == "gap":
            end_word()
        elif kind == "to":
            end_word()
            to = "" if "&" in x[1:] else x
        elif kind == "w" and word is None and x.startswith("#"):
            comment = True
        else:
            word = (word or "") + (x[1:-1] if kind == "q" else x.replace("\\ ", " "))
    end_part()
    return out + ([pipe] if pipe else [])


# ---------- names of files ---------------------------------------------------------------------------------------------------
_QUOTED = re.compile(r"[\"'`]([^\"'`\n]{1,300}\.\w{1,8})[\"'`]")
_FILEISH = re.compile(r"(?!https?://|s3://|gs://)[^\n]{0,300}\.\w{1,8}")
_DIR = re.compile(r"[\"'`]((?:~|/|[A-Za-z]:[\\/])[^\"'`\n]{0,200})[\"'`]")
_NETWORK = re.compile(r"https?://|\b(?:connect|create_engine|read_sql\w*|urlopen|urlretrieve)\s*\(")
_SAVES = re.compile(r"(?:\.to_\w+|\.save\w*|\.write_\w+|writeFile(?:Sync)?)\([^()\n]{0,60}$")                  # d.to_csv(OUT / "sums.csv")
_FOUND_IN = re.compile(r"(?m)^([^\s:]{1,300}\.\w{1,8}):.*\n?")
_BRINGS = re.compile(r"\b(?:extractall|unpack_archive|ZipFile|extract)\b")
_ARCHIVE = re.compile(r"(?i)\.(?:zip|tar|t?gz|bz2|xz|7z|rar|docx|xlsx|pptx)$")
_COPIED = re.compile(r"https?://|\b(?:unzip|tar|7z|unrar|expand-archive|cp|mv|copy\w*|move|move-item|copy-item|rsync|shutil|download\w*|attachments?)\b")
_SAID_WROTE = re.compile(r"(?i)\b(?:wrote|written|saved?|created?|made)\b[^\n]{0,80}?([^\s\"'`(]+\.\w{1,8})(?!\w)")
_REFUSED = re.compile(r"(?:ERROR: )?(?:Not run\b|Denied\b|Not allowed\b|The user (?:said no|denied))")
_TYPED = re.compile(r"\d[\d,.]*\d|\d")
# ... in code, but not a limit or a condition: "df[df.amount > 500]", "head(100)", "[:300]", "limit 50"
_CONDITION = re.compile(r"(?:[<>]=?|[!=]=|\[ *:|(?i:\b(?:limit|top|nrows|head|tail|sample|nlargest|range|width|size|days|n)\b)[ (=]*) *$")
_HELPER = re.compile(r"delegate|sub_?agent|^(?:task|agent)$|run_subtasks")
_FROM = re.compile(r"(?m)^\s*from\s+([A-Za-z_]\w*)[\w.]*\s+import\b")
_CALLS = re.compile(r"(?<![\w.)\]\"'])([A-Za-z_]\w*)\.[A-Za-z_]\w*(?:\.\w+)?\(")


def _base(name: str) -> str:
    return name.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].lower()


def _ending(name: str) -> str:
    return _base(name).rpartition(".")[2] if "." in _base(name) else ""


def _is_name(s: str) -> bool:
    return bool(_FILEISH.fullmatch(s)) and bool(re.search(r"[^\W\d_]", _base(s))) and not _SQL_READS.match(s)


def _no_paper(name: str) -> bool:
    """A program, or one of meshpool's own guides: whatever numbers stand in it are nobody's figures."""
    if _ending(name) in NO_SOURCE:
        return True
    at = name.replace("\\", "/").split("/skills/")
    return len(at) > 1 and bool(folder := at[-1].partition("/")[0]) and folder not in (".", "..") and (_GUIDES / folder).is_dir()


def _connects(code: str) -> bool:
    """A program of run_code calls a connector: "mail.get_message(...)", a name that the program itself never made."""
    if any(m not in sys.stdlib_module_names for m in _FROM.findall(code)):
        return True
    return any(not re.search(rf"\bimport\b[^\n]*\b{x}\b|\b(?:as|def|class|for)\s+(?:[\w, ]*,\s*)?{x}\b|(?<![\w.]){x}\s*(?:,[^=\n]*)?=(?!=)", code) for x in set(_CALLS.findall(code[:50_000])))


def strings(v) -> list[str]:
    """Every text in a call's arguments, however deep."""
    if isinstance(v, str):
        return [v]
    return [s for x in (v.values() if isinstance(v, dict) else v if isinstance(v, list) else ()) for s in strings(x)]


# ---------- the tools of a connector ---------------------------------------------------------------------------------------------
_GETS = frozenset("""get read list search fetch query find lookup view open show download export retrieve extract describe analyze analyse check count ocr select
    recalc browse""".split())
_DOES = frozenset("""create update write send save edit add make append insert delete remove post upload put set draft reply move copy patch apply fill replace generate
    run exec execute eval code script python shell bash terminal notebook start interact""".split())
_SQL_READS = re.compile(r"\s*(?:--[^\n]*\n\s*)*(?:select|with|show|describe|explain|from)\b", re.I)
_SQL_WRITES = re.compile(r"\b(?:insert\s+into|update\s+\w+\s+set|delete\s+from|create\s+(?:or\s+replace\s+)?(?:table|view)|merge\s+into|drop|alter|truncate)\b", re.I)


def _asks(tool: str, args: dict) -> bool:
    """The tool of a connector only reads. A word nobody knows ("balance_sheet") counts as reading: where it can't be told, nobody is
    accused."""
    said = strings(args)
    if any(_SQL_READS.match(s) for s in said):
        return not any(_SQL_WRITES.search(s) for s in said)
    words = tool.split("_")
    if re.search(r"sql|quer|report", tool) and not set(words) & {"create", "update", "delete", "insert", "write", "save", "add", "make"}:
        return not any(_SQL_WRITES.search(s) for s in said)
    return next((w in _GETS for w in words if w in _GETS or w in _DOES), True)


# ---------- the turn ----------------------------------------------------------------------------------------------------------------
class Trace:
    """read: [(what it was, its text)] of everything the turn only read. named: the files it named to read them, on the disk.
    own(name): the agent wrote this file itself."""

    def __init__(self, calls: list[tuple[str, dict, str]], root, made=()):
        self.root, self.since = str(root), _BEGAN.get(str(root), 0.0)
        self.read: list[tuple[str, str]] = []
        self._own: dict[str, set] = {}
        self._stems: set[str] = set()                       # "memo" of a memo.docx that was turned into another kind
        self._made = {str(m).lower() for m in made}
        self._names: dict[str, None] = {}
        self._bases = [self.root]
        self._ran = False
        self._brought: list[str] = []
        self._unpacked = False                              # an archive was unpacked that nobody can list any more
        self._own_dirs: list[str] = []
        self._earlier = False                               # the last script that ran is from before the turn
        self.changed: dict[str, str] = {}                   # their files that the agent changed where they lie, and what it typed for it
        self._wanted: dict[str, None] = {}                  # what its programs read
        self.lost: list[str] = []                           # ... and is not on the disk any more, or not where anyone can tell
        self._dirs: list[str] = []                          # the folders that programs name: base = "/data"; read_csv(base + "/x.csv")
        self.unsure = False                                 # a helper worked on the agent's own files: its report may be either's
        self._last = False
        self._vars: dict[str, str] = {}
        self._said, self._reads_own, self._shown_programs = "", False, []
        for name, args, text in calls:
            self._call(name, args, text)
        self.named = self._on_disk()

    # ----- what the agent wrote
    def _paths(self, name: str) -> list[str]:
        name = os.path.expanduser(name)
        return [os.path.normpath(os.path.join(b, name)).lower() for b in self._bases]

    def _wrote(self, name: str, anywhere: bool = False) -> None:
        self._own.setdefault(_base(name), set()).update([None] if anywhere and not os.path.isabs(os.path.expanduser(name)) else self._paths(name)[-1:])

    def _written(self, name: str) -> bool:
        """The calls so far wrote a file of this name (or one that the pattern, or the folder, covers)."""
        base = _base(name)
        if base in self._made or base.rpartition(".")[0] in self._stems:
            return True
        if "*" in base or "?" in base:
            return any(fnmatch.fnmatch(b, base) for b in [*self._own, *self._made])
        if any(p.startswith(d + os.sep) for d in self._own_dirs for p in self._paths(name)):
            return True
        got = self._own.get(base)
        if got is None:
            return not _ending(name) and any(p and p.startswith(q + os.sep) for q in self._paths(name) for ps in self._own.values() for p in ps)
        return None in got or bool(got & set(self._paths(name)))

    def _at(self, name: str) -> str:
        """Where this file lies on the disk, or ""."""
        return next((p for p in (os.path.normpath(os.path.join(b, os.path.expanduser(name))) for b in [*reversed(self._bases), *self._dirs]) if os.path.isfile(p)), "")

    def own(self, name) -> bool:
        """A call wrote it, and the file on the disk does not say that it is older than the turn. A new file that no call is seen to have
        written may be the person's: they drop one in the folder, or save theirs again, while the agent works."""
        name = str(name)
        if not self._written(name):
            return False
        at = self._at(name) if self.since and _base(name) not in self._made else ""
        return not at or os.path.getmtime(at) >= self.since - 2

    def brought(self, name) -> bool:
        """It came out of an archive, or a copy or a download names it."""
        return self._unpacked or any(_base(str(name)) in x for x in self._brought)

    def theirs(self, name: str, text: str) -> str:
        """The text of one of their files, without the figures the agent typed when it changed that file this turn."""
        return _without(text, typed) if (typed := self.changed.get(name.lower())) else text

    def _unpack(self, archive: str, to: str, text: str) -> None:
        """What comes out of the agent's own file ("unzip memo.docx") is its own; what comes out of another is theirs, and only that."""
        to = os.path.normpath(os.path.join(self._bases[-1], os.path.expanduser(to or ".")))
        try:
            import tarfile
            import zipfile
            at = self._at(archive)
            if at and zipfile.is_zipfile(at):
                with zipfile.ZipFile(at) as z:
                    names = z.namelist()[:5000]
            elif os.path.getsize(at) < 100_000_000:
                with tarfile.open(at) as z:
                    names = [m.name for m in islice(z, 5000)]
        except Exception:  # noqa: BLE001 - gone, damaged, or of a kind Python can't list: what the command printed tells
            names = []
        if self.own(archive):
            for n in names:
                self._wrote(os.path.join(to, n))
            if not names and to not in self._bases:
                self._own_dirs.append(to.lower())
        else:
            self._brought.append("\n".join(names).lower())
            self._unpacked = self._unpacked or not (names or re.search(r"\w\.\w", text))

    # ----- one call
    def _call(self, name: str, args: dict, text: str) -> None:
        n = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", name).replace("-", "_").lower()
        server, tool = n.split("__")[1] if n.startswith("mcp__") else "", n.rsplit("__", 1)[-1]
        if _REFUSED.match(text):
            return
        said = strings(args)
        blob = "\n".join(said)
        self._said = text[:20000]
        if _COPIED.search(blob) or _COPIED.search(tool.replace("_", " ")):
            self._brought.append((blob + "\n" + text[:20000]).lower())
        what, typed = "", ""
        cmd = args.get("command") or args.get("cmd") or args.get("commands")
        if tool in _GOES_ON:
            what = READ if self._last else ""
        elif tool in _SHELLS or server and not server.startswith("meshpool") and isinstance(cmd, str) and re.search(r"command|shell|process|terminal", tool):
            what, typed = self._command(cmd, args)
            text, self._last = self._without_programs(text), bool(what)
            if self._ran and not self._earlier:
                for m in _SAID_WROTE.finditer(text[:20000]):
                    if not self.brought(m.group(1)):
                        self._wrote(m.group(1))
        elif re.search(r"fetch_url|web_research|web_search", n):
            what = WEB
        elif tool in ("run_code", "python", "execute_code") and not server and args.get("code"):       # run_code can call the connectors
            typed = str(args.get("code") or "")
            what = READ if self._code(typed) or _connects(typed) and not self._reads_own else ""
        elif _HELPER.search(tool):                           # nobody can tell what a helper read from what it made up
            names, low = [w for s in [*said, text[:20000]] for w in _names_in(s)], blob.lower()
            what, typed = READ, blob
            if any(x in low for x in [*self._made, *self._own] if _ending(x) and self.own(x)):               # "check memo.docx": it repeats the agent's figures
                what, self.unsure = "", True
            self._names.update(dict.fromkeys(x for x in names if not self.own(x)))
        elif server.startswith("meshpool") or not server:
            paths = [s for s in said if _is_name(s)]
            if re.search(r"(?:^|_)(?:write|edit|create|patch|multiedit|make|fill)", tool):
                self._writes_file(tool, args, said, paths)
            elif paths and re.match(r"(?:read|analyze|recalc|extract|ocr|grep)", tool):
                what = self._shown(paths)
        else:
            code = [str(args[k]) for k in ("code", "script", "input", "source") if isinstance(args.get(k), str) and "\n" in args[k] + "\n" and "(" in args[k]]
            paths = [s for s in said if _is_name(s)]
            if code and not _asks(tool, {"x": tool}):
                read = [self._code(c) for c in code]
                what, typed = READ if all(read) else "", "\n".join(code)
            elif _asks(tool, args):
                what, typed = self._shown(paths), "" if any(s in _GETS for s in tool.split("_")) else blob
            else:
                for p in paths:
                    if re.search(r"(?:^|_)(?:write|save|create|edit|append)", tool):
                        self._wrote(p)
        if what and typed:
            text = _without(text, typed)
        if what and text.strip():
            self.read.append((what, text))

    def _shown(self, paths: list[str]) -> str:
        """The label of what a reading tool gave back: nothing for the agent's own files and for programs."""
        if any(self.own(p) for p in paths) or paths and all(_no_paper(p) for p in paths):
            return ""
        self._names.update(dict.fromkeys(paths))
        return READ + (f" in {_base_as_written(paths[0])}" if paths else "")

    def _writes_file(self, tool: str, args: dict, said: list[str], paths: list[str]) -> None:
        to = [str(args[k]) for k in ("path", "file_path", "filename", "output", "out") if isinstance(args.get(k), str)] or paths[:1]
        args_text = "\n".join(said)
        to += re.findall(r"^\*\*\* (?:Add File|Update File|Move to): (.+)$", args_text, re.M)
        for p in to:
            if tool.startswith(("edit", "multiedit", "patch", "apply_patch")) and _ending(p) not in (*_OFFICE, *_PROGRAM) and not self.own(p.strip()) and "*** Add File: " + p not in args_text:
                self.changed[_base(p.strip())] = self.changed.get(_base(p.strip()), "") + "\n" + "\n".join(said)
            else:
                self._wrote(p.strip(), anywhere=True)
        if any(_ending(p) in _PROGRAM for p in to):          # a script saved first and run later
            self._code("\n".join(s for s in said if s not in to))

    def _code(self, code: str, mine: bool = True) -> bool:
        """Notes the files that this program text writes and reads; whether it reads anything of theirs, a database or the web. `mine`:
        written in this turn. What an older one writes may be the person's own export."""
        code, fetches = code[:300_000], bool(_NETWORK.search(code))
        reads, writes = [], []
        for m in islice(_QUOTED.finditer(code), 80):
            name = m.group(1)
            if "{" in name:                                  # f"{folder}/bank.csv"
                name = name.rpartition("}")[2].lstrip("/\\")
            if "://" in name or re.match(r"\.\w", name) or not re.search(r"\w\.(?:[A-Za-z]\w*|7z)$", name):       # '#,##0.00' is no file
                continue
            if BS._target(code, m.start(1), m.end(1)) or _SAVES.search(code[max(0, m.start() - 90):m.start()]):
                writes.append(name)
            elif _ending(name) not in NO_SOURCE:
                reads.append(name)
        self._reads_own = own = any(self.own(r) for r in reads)
        for w in writes:
            if mine and w in reads and not self.own(w):      # their table, sorted or put right where it lies
                self.changed[_base(w)] = self.changed.get(_base(w), "") + "\n" + code
            elif mine and not fetches:
                self._wrote(w, anywhere=True)
        self._dirs = [*dict.fromkeys([*self._dirs, *islice((d for x in _DIR.findall(code) if os.path.isdir(d := os.path.expanduser(x))), 9)])][-20:]
        self._wanted.update(dict.fromkeys(r for r in reads if r not in writes))
        reads = [r for r in reads if r not in writes]
        if _BRINGS.search(code):
            for r in reads:
                if _ARCHIVE.search(r):
                    self._unpack(r, "", "")
        self._names.update(dict.fromkeys(reads))
        self._ran, self._earlier = True, not mine
        return (bool(reads) or fetches) and not own

    def _script(self, name: str, typed: list[str]) -> bool | None:
        """A script file that runs, read from the disk as if its text stood in the command. None: it is not there."""
        at = self._at(name)
        if not at or os.path.getsize(at) > 300_000:
            return None
        try:
            code = Path(at).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        typed.append(code)
        if _ending(name) in ("sh", "bash", "zsh", "bat", "cmd", "ps1"):             # names stand there without quotes
            code = "\n".join(f'"{w}"' for w in _names_in(code)) + ("\nhttps://" if "://" in code else "")
        return self._code(code, mine=self.own(name))

    def _command(self, cmd, args: dict) -> tuple[str, str]:
        """(what a shell command printed, "" when it is not known to be theirs; the text the agent typed itself in it)."""
        cmds = [str(c) for c in cmd] if isinstance(cmd, list) else [str(cmd or "")]
        if isinstance(cmd, list) and len(cmds) > 1 and _base(cmds[0]).removesuffix(".exe") in _SHELL:      # ["bash", "-lc", "..."]
            cmds = [cmds[-1]]
        if isinstance(args.get("workdir"), str):
            self._go(args["workdir"])
        good, bad, typed, names = False, False, [], []
        todo = [s for c in cmds for s in _parts(c[:300_000])]
        while todo:
            pipe = todo.pop(0)
            kinds, reads, targets, inner = [], [], [], False
            for words, outs, bodies in pipe:
                words = [self._filled(w) for w in words]
                kind, more = self._part(words, bodies, reads, typed, targets)
                kinds.append(kind)
                targets += [self._filled(t) for t in outs]
                if more is not None:                         # bash -c "...": the command inside it
                    todo = _parts(more) + todo
                    inner = True
            if inner:
                continue
            own = any(self.own(r) for r in reads)
            mine = own or bool({"runs", "code", "typed"} & set(kinds)) or "says" in kinds and "shows" not in kinds
            for t in targets:
                if mine:
                    self._wrote(t)
                else:
                    self._brought.append(t.lower())
            if own and pipe[0][0]:                           # a copy of the agent's own file, or that file as a PDF
                self._carried(pipe[0][0], reads)
            if not own:
                names += reads
            if reads and all(_no_paper(x) for x in reads) and "code" not in kinds:
                continue                                     # a program or a guide: _without_programs
            if own and set(kinds) - {"quiet"} or "runs" in kinds:
                bad = True
            elif any(p[1] for p in pipe):
                pass                                         # it went into the file
            elif {"shows", "code"} & set(kinds):
                good = True
        label = next((_base_as_written(x) for x in names if not _no_paper(x)), "")
        self._shown_programs = [x for x in names if _no_paper(x)]
        self._names.update(dict.fromkeys(names))
        return (READ + (f" in {label}" if label else "") if good and not bad else ""), "\n".join(typed)

    def _without_programs(self, text: str) -> str:
        """The output without the lines of the programs and guides that the command showed beside something else, and without those that a
        search found in a program or in the agent's own file ("deck.py:12: ...")."""
        text = _FOUND_IN.sub(lambda m: "" if _ending(m[1]) in _PROGRAM or self.own(m[1]) else m.group(), text)
        lines: set[str] = set()
        for x in self._shown_programs[:20]:
            at = self._at(x)
            if at and os.path.getsize(at) < 2_000_000:
                lines.update(y.strip() for y in Path(at).read_text(encoding="utf-8", errors="replace").splitlines())
        return "\n".join(y for y in text.splitlines() if y.strip() not in lines) if lines else text

    def _filled(self, word: str) -> str:
        """The word with the names this command gave a value: OUT=/tmp/a.csv; cat "$OUT"."""
        return re.sub(r"\$\{?([A-Za-z_]\w*)\}?", lambda m: self._vars.get(m.group(1), m.group()), word) if "$" in word else word

    def _part(self, words: list[str], bodies: list[str], reads: list[str], typed: list[str], targets: list[str]):
        """(what kind of thing one part of a pipe is, the command inside it or None). Adds to `reads` the files it names, and to
        `targets` those it writes without a ">"."""
        while words and (_SET.fullmatch(words[0]) or _BEFORE.fullmatch(words[0])):
            if m := _SET.fullmatch(words[0]):
                self._vars[m.group(1)] = m.group(2)
            words = words[1:]
        if not words:
            return "quiet", None
        prog, rest = _base(words[0]).removesuffix(".exe"), words[1:]
        files = [f for w in rest for f in [w.partition("=")[2] if w.startswith("-") else w] if f and (_is_name(f) or re.search(r"[*/\\]", f))
                 and "://" not in f and len(f) < 1000]
        if prog == "cd":
            self._go(rest[0] if rest else "~")
            return "quiet", None
        if prog in _SHELL:
            if bodies:
                return "shows", bodies[0]
            at = next((i for i, w in enumerate(rest) if _EVAL.match(w)), None)
            if at is not None and rest[at + 1:]:
                return "shows", " ".join(rest[at + 1:]) if prog in ("cmd", "powershell", "pwsh") else rest[at + 1]
        elif _CODE.match(prog) and "-m" not in rest[:1]:
            at = next((i for i, w in enumerate(rest) if not w.startswith("-") or _EVAL.match(w)), None)
            code = rest[at + 1] if at is not None and _EVAL.match(rest[at]) and rest[at + 1:] else bodies[0] if bodies and at is None else None
            if code is not None:
                typed.append(code)
                reads += [f for f in files if f != code]
                known = self._code(code)
                return "code" if known or any(f != code for f in files) else "typed", None
        elif prog in _SAYS or bodies and prog in ("cat", "tee") and not files:
            typed.append("\n".join([*rest, *bodies]))
            return "says", None
        elif prog == "tee":
            targets += [w for w in rest if not w.startswith("-")]
            return "quiet", None
        elif prog in _UNPACKS:
            archive = next((f for f in files if _ARCHIVE.search(f)), "")
            if archive and ({"-p", "-c", "-O", "-so"} & set(rest) or prog == "tar" and re.match(r"-?\w*O", rest[0])):     # printed
                reads.append(archive)
                return "shows", None
            if archive and not ({"-l", "-Z", "-t"} & set(rest)):
                self._unpack(archive, next((b for a, b in zip(rest, rest[1:]) if a in ("-d", "-C", "-DestinationPath")), ""), self._said)
            return "quiet", None
        elif prog in _QUIET or prog == "find" and "-exec" not in rest:
            if prog in _COPIES:
                reads += files[:1]
            return "quiet", None
        elif not (prog in _RUNS or words[0].startswith("./") or _ending(prog) in _PROGRAM):
            if prog in ("awk", "gawk", "jq", "psql", "mysql", "sqlite3", "duckdb") and not re.search(r"(?i)\bfrom\b", " ".join(rest)) and not files:
                typed.append(" ".join(rest))
            to = [b for a, b in zip(rest, rest[1:]) if a in ("-o", "-O", "--output", "--out")]
            if not to and _CONVERTS.search(prog) and len(files) > 1 and _is_name(files[-1]):
                to = files[-1:]
            if "--convert-to" in rest[:-1] and files:        # soffice --convert-to csv bank.xlsx
                to = [f"{_base_as_written(f).rpartition('.')[0]}.{rest[rest.index('--convert-to') + 1].partition(':')[0]}" for f in files if _is_name(f)]
            targets += to
            reads += [f for f in files if f not in to]
            return "shows", None
        reads += [f for f in files if _ending(f) not in NO_SOURCE]
        script = words[0] if _ending(prog) in _PROGRAM or words[0].startswith("./") else next((f for f in files if _ending(f) in _PROGRAM), "")
        self._ran, self._earlier = True, prog in _RUNS       # "make export": what the folder's own programs do
        known = self._script(script, typed) if script else None
        return "code" if known else "runs", None             # not there, or it reads nothing: what it prints is nobody's

    def _go(self, to: str) -> None:
        p = os.path.normpath(os.path.join(self._bases[-1], os.path.expanduser(to)))
        self._bases = [b for b in self._bases if b != p or b == self.root][-6:] + [p]
        if self.root not in self._bases:
            self._bases.insert(0, self.root)

    def _carried(self, words: list[str], reads: list[str]) -> None:
        """cp own.csv x.csv, soffice --convert-to pdf memo.docx: what comes out is the agent's too."""
        if _base(words[0]) in _COPIES and len(words) > 2:
            to = words[-1]
            self._wrote(to if _ending(to) else to.rstrip("/") + "/" + _base(words[-2]))
        elif re.search(r"soffice|libreoffice|docx2pdf|pandoc|unoconv|convert", _base(words[0])):
            self._stems.update(_base(r).rpartition(".")[0] for r in reads if self.own(r))

    # ----- the files it named
    def _on_disk(self) -> list[Path]:
        """The files a call named in order to read them, wherever they lie: never one of the agent's own, a hidden one or a program."""
        out: dict[str, Path] = {}
        for name in list(self._names)[:400]:
            if _no_paper(name) or not (_ending(name) or "*" in name) or len(out) >= 40:
                continue
            hits = []
            for b in [*reversed(self._bases), *self._dirs]:
                p = Path(b) / os.path.expanduser(name)
                try:
                    hits = [p] if p.is_file() else sorted(p.parent.glob(p.name))[:40] if "*" in p.name and p.parent.is_dir() else []
                except (OSError, ValueError):
                    hits = []
                for h in hits:
                    h = Path(os.path.normpath(h))
                    if h.is_file() and not any(x.startswith(".") for x in h.parts[1:]) and not self.own(str(h)):
                        out.setdefault(str(h), h)
                if hits:
                    break
            if not hits and name in self._wanted and not self.own(name):
                self.lost.append(_base_as_written(name))
        return list(out.values())[:40]


def _base_as_written(name: str) -> str:
    return name.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


def _names_in(text: str) -> list[str]:
    """The names of files in a sentence or a shell script: "Read ~/Downloads/bank.csv and list the amounts"."""
    return list(dict.fromkeys(w for w in re.findall(r"(?<![\w/:.~])[\w~./\\:-]*\w\.[A-Za-z]\w{1,7}(?!\w)", text[:100_000]) if "://" not in w and _is_name(w)))[:60]


def _value(figure: str) -> float | str:
    try:
        return float(figure.replace(",", ""))
    except ValueError:
        return figure


def _without(text: str, typed: str) -> str:
    """The output without the figures that the agent typed itself: a line of nothing else goes ("echo 'Raffle 918,250.40'; cat bank.csv"), and
    beside a real one only the typed figure does ("print(df.amount.sum(), online)")."""
    said = {_value(m.group()) for m in _TYPED.finditer(typed) if not _CONDITION.search(typed[max(0, m.start() - 24):m.start()])}
    if not said:
        return text
    figures = {w for v in said if isinstance(v, float) and (v >= 100 or v != int(v)) for w in (v, round(v, 1), round(v)) if w == v or v >= 100}
    out = []
    for x in text.splitlines():
        f = [n for n in _TYPED.findall(x) if len(n) > 2]
        if not f or not all(_value(n) in said for n in f):
            out.append(_TYPED.sub(lambda m: " " if _value(m.group()) in figures else m.group(), x) if f else x)
    return "\n".join(out)


def calls_of(messages: list) -> list[tuple[str, dict, str]]:
    """(tool name, arguments, output) for every tool call in the slice of messages."""
    outs = {m.get("tool_call_id"): str(m.get("content") or "") for m in messages if m.get("role") == "tool"}
    res = []
    for m in messages:
        for c in m.get("tool_calls") or []:
            f = c.get("function") or {}
            try:
                a = json.loads(f.get("arguments") or "{}")
            except ValueError:
                a = {}
            res.append((str(f.get("name") or ""), a if isinstance(a, dict) else {}, outs.get(c.get("id"), "")))
    return res
