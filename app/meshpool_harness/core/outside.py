"""Does a command name a place outside the chat's folder that it may write to? Used where nothing confines a command
(core/unsandboxed.py): there such a command asks, in the chat's own folder and after the user's one yes too.

The rule: as soon as any command in the text can write, every outside place named anywhere in the text asks. Left out
is only what cannot be written to: what a plain copy copies from, what a command that only reads is given (unless its
output is handed to another command as a name), the program that is run, and the system's own programs and libraries.
A command whose options are not known to be harmless gets no exception.

The text is read as bash reads it, and on Windows also as PowerShell does; one reading that leaves the folder is enough."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from meshpool_harness.core import permrules as PR

_SHELLS = frozenset({"bash", "sh", "zsh", "dash", "ksh", "fish"})
_WRAPPERS = frozenset("env command builtin exec time nice nohup timeout stdbuf xargs parallel sudo doas setsid ionice "
                      "caffeinate busybox export declare typeset local readonly coproc".split())
_KEYWORDS = frozenset({"if", "elif", "while", "until", "then", "do", "else", "!", "{", "}", "fi", "done", "esac"})
_BLOCKS = frozenset({"if", "elseif", "while", "switch", "for", "foreach"})
_CD = frozenset({"cd", "pushd", "chdir", "set-location", "push-location", "sl"})
# Programs that only read. _SHOWS: their output does not repeat the names they were given.
_SHOWS = frozenset("cat head tail less more type xxd od hexdump strings nl tac cut comm column fold pwd uname id cmp test "
                   "[ [[ get-content gc import-csv measure-object select-object format-table format-list out-string "
                   "get-date get-location test-path popd true false : wait sleep exit return break continue shift unset "
                   "case".split())
_READERS = _SHOWS | frozenset(
    "ls dir tree stat file wc du df grep egrep fgrep rg ag ack diff md5sum sha1sum sha256sum shasum md5 cksum readlink "
    "realpath basename dirname which whereis echo printf tr jq date fc-list fc-match pdfinfo pdffonts identify find "
    "sort sed awk gawk get-childitem gci get-item gi select-string sls sort-object get-filehash write-output "
    "write-host get-command resolve-path split-path join-path compare-object convertfrom-json findstr where fc".split())
_GREPS = frozenset({"grep", "egrep", "fgrep", "rg", "ag", "ack", "findstr", "select-string", "sls"})
_SAYS = frozenset({"echo", "printf", "write-output", "write-host"})
# When one of them writes a file or runs a program after all.
_BUT = {"sort": re.compile(r"-[^-]*o|--(?:o|comp|temp)|/o$", re.I), "tree": re.compile(r"-[^-]*[oR]"),
        "less": re.compile(r"-[^-]*[oOk]|--log|\+"), "more": re.compile(r"\+"), "rg": re.compile(r"--pre|--hostname-bin"),
        "ag": re.compile(r"--pager"), "ack": re.compile(r"--pager"), "identify": re.compile(r"-write"),
        "find": re.compile(r"-(?:delete|fprint|fls)"), "file": re.compile(r"-\w*C|--comp"),
        "awk": re.compile(r"-\w*i|--in|.*(?:>(?!=|\s*[\d.])|(?<!\|)\|(?!\|)|\bsystem\b)", re.S)}
_BUT["gawk"] = _BUT["awk"]
_GIT_READS = frozenset("log show diff status grep blame ls-files rev-parse describe shortlog cat-file".split())
# Programs whose every word may be a file they write.
_WRITERS = frozenset("cp mv ln install rsync mkdir touch tee dd truncate zip tar unzip gunzip gzip bzip2 xz 7z 7za split "
                     "csplit chmod chown chgrp mktemp mkfifo mknod patch git copy-item copy cpi xcopy robocopy xxd".split())
# A copy with only these options writes to its last word and reads the others.
_COPY = {"cp": re.compile(r"-[abdfiHLnPpRruvxTZ]+|--(?:recursive|archive|force|interactive|no-clobber|verbose|update|"
                          r"dereference|no-dereference|parents|preserve(?:=[\w,]+)?|)"),
         "install": re.compile(r"-[bCDpv]+")}
_COPY["copy-item"] = _COPY["copy"] = _COPY["cpi"] = re.compile(r"-(?:r|recurse|force|verbose|passthru)|/-?y", re.I)
_UNPACK = {"tar": re.compile(r"-?[vzjJ]*x[vzjJ]*f"), "unzip": re.compile(r"-[oqnljC]+")}
_LIST = {"tar": re.compile(r"-?[vzjJ]*t[vzjJ]*f"), "unzip": re.compile(r"-[lvtqZ1p]+")}
_PATHS = frozenset("PATH PYTHONPATH NODE_PATH LD_LIBRARY_PATH DYLD_LIBRARY_PATH CLASSPATH MANPATH PERL5LIB "
                   "PKG_CONFIG_PATH".split())              # where programs are looked up, not a file to write
# Places a command only reads: programs, libraries, fonts, settings. Writing there takes an administrator.
_SYSTEM = re.compile(r"/(?:usr|bin|sbin|lib|lib32|lib64|etc|proc|sys|dev|nix|System|Library)(?:/|$)"
                     r"|(?:/(?:cygdrive/)?c/|[Cc]:[\\/]+)(?:Windows|Program Files)", re.I)
_DEV = re.compile(r"/dev/(?:null|stdin|stdout|stderr|tty|zero|u?random|fd/\d+)$")
_DRIVE = re.compile(r"[A-Za-z]:(?:[\\/]|$)|\\\\")
# In code: up to a space, except the one in Program Files.
_WINPATH = re.compile(r"(?<!\w)[A-Za-z]:[\\/]+(?:Program Files(?: \(x86\))?)?[^\s'\"|;&<>]*", re.I)
_UNC = re.compile(r"(?<![\w\\])\\\\[\w.$-]+\\[\w.$-]+[^\s'\"|;&<>]*")
# An address of a web page, not a file: <a href="/home">, @app.route('/home').
_WEB = re.compile(r"""(<[A-Za-z]\w*\s(?:[^<>'"]|["'][^<>'"]*["'])*?\b(?:src|href|action)=\\?["']|@\w+\.route\(\s*["'])/[^'"\\]*""")
_CHDIR = re.compile(r"chdir\(\s*r?['\"]([^'\"\n]+)['\"]")       # os.chdir('..')
_VAR = re.compile(r"\$\{?(?:env:)?([A-Za-z_]\w*)\}?|%(\w+)%", re.I)
_REDIR = re.compile(r"&>>?|<<<|<<-?|<>|<&|>>|>\||>&|[<>]")
_CUT = re.compile(r"\|\||\|&|&&|;;&?|;&|[;|&()]")
_PLAIN, _TEXT = re.compile(r"[\w./:=+@%-]+"), re.compile(r"[^\\\"$`]+|.", re.S)
_OPEN, _COMMA, _SHUT = "\ue000", "\ue001", "\ue002"           # an unquoted { , } of a word


def _windows() -> bool:
    return os.name == "nt" or sys.platform.startswith("win")


def _git_bash() -> bool:
    from meshpool_harness.config import find_bash
    return bool(find_bash())


# ---------- the text of a command, as commands ------------------------------------------------------------------------
class _Word(str):
    live = False                                               # holds a variable or a command's output


class _Cmd:
    def __init__(self):
        self.words, self.sends, self.texts, self.after = [], [], [], ""
        self.listed = self.inner = False                       # the words of D=(...); in brackets (PowerShell)


def _quoted_end(t: str, i: int, ps: bool) -> int:
    """Where the double quote opened just before i closes."""
    while i < len(t):
        if t[i] == '"':
            return i
        if t[i] == ("`" if ps else "\\"):
            i += 1
        elif t.startswith("$(", i):
            i = _paren_end(t, i + 2, ps)
        i += 1
    raise ValueError("a quote does not close")


def _paren_end(t: str, i: int, ps: bool) -> int:
    depth = 1
    while i < len(t):
        c = t[i]
        if c == ("`" if ps else "\\"):
            i += 1
        elif c == "'":
            i = t.index("'", i + 1)
        elif c == '"':
            i = _quoted_end(t, i + 1, ps)
        elif c == "#" and t[i - 1] in " \t\n;(":               # a note, with any quotes and brackets
            i = t.index("\n", i)
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if not depth:
                return i
        i += 1
    raise ValueError("a bracket does not close")


def _braces(w: str) -> list:
    """The words bash makes of one word: {/opt,/srv}/x is /opt/x and /srv/x."""
    done, todo = [], [w]
    while todo:
        w = todo.pop()
        start = w.rfind(_OPEN)                                 # the innermost list first
        end = w.find(_SHUT, start) if start >= 0 else -1
        if start < 0 or end < 0:
            done.append(w.replace(_OPEN, "{").replace(_COMMA, ",").replace(_SHUT, "}"))
        elif _COMMA not in w[start:end]:                       # {} or {1..3}: text (a range names nothing new to judge)
            todo.append(w[:start] + "{" + w[start + 1:end] + "}" + w[end + 1:])
        else:
            todo += [w[:start] + x + w[end + 1:] for x in w[start + 1:end].split(_COMMA)]
        if len(todo) + len(done) > 500:
            raise ValueError("too many names")
    return done[::-1]


class _Text:
    """One command text: .cmds, .subs (the text of each command substitution), .named (output or a variable the shell
    sets itself may become a name)."""

    def __init__(self, t: str, ps: bool):
        self.cmds, self.subs, self.extra, self.named, self.ps = [], [], [], False, ps
        self.cur, self.buf, self.live, self.quoted = _Cmd(), None, False, False
        self.redir, self.docs = "", []
        self.scan(t)

    def add(self, s: str):
        self.buf = (self.buf or "") + s

    def put(self):
        if self.buf is None:
            return
        for w in _braces(self.buf):
            word = _Word(w)
            word.live = self.live
            if self.redir.startswith("<<") and self.redir != "<<<":
                self.docs.append((self.cur, w, self.quoted, self.redir == "<<-"))
            elif self.redir == "<<<":
                self.cur.texts.append(w)
            elif self.redir:
                self.cur.sends.append((self.redir, word))
            else:
                self.cur.words.append(word)
        self.buf, self.live, self.quoted, self.redir = None, False, False, ""

    def cut(self, op: str):
        self.put()
        self.redir = ""
        self.cur.after = op
        self.cmds.append(self.cur)
        self.cur = _Cmd()

    def dollar(self, t: str, i: int) -> int:
        """A $ outside single quotes; the place after it."""
        if t.startswith("$(", i):
            j = _paren_end(t, i + 2, self.ps)
            inner = t[i + 2:j]
            if inner[:1] == "(" and _paren_end(inner + " ", 1, self.ps) == len(inner) - 1:     # arithmetic
                self.subs += _Text('"' + inner.replace('"', "") + '"', self.ps).subs
            else:
                self.subs.append(inner)
            self.add("$()")
            self.live = True
            return j + 1
        if t.startswith("${", i):
            j = t.index("}", i)
            m = re.search(r"\w:?[-=+](.*)", t[i + 2:j], re.S)      # ${D:-/opt}
            self.extra += [m.group(1)] if m else []
            self.add(t[i:j + 1])
            self.live = True
            return j + 1
        if re.compile(r"\$_(?![\w.])").match(t, i):                   # the last word of the command before
            self.named = True
        self.live = self.live or bool(re.match(r"[\w?@*#!]", t[i + 1:i + 2]))
        self.add("$")
        return i + 1

    def ticks(self, t: str, i: int) -> int:
        j = t.index("`", i + 1)
        while t[j - 1] == "\\":
            j = t.index("`", j + 1)
        self.subs.append(t[i + 1:j].replace("\\`", "`"))
        self.add("$()")
        self.live = True
        return j + 1

    def double(self, t: str, i: int) -> int:
        end = _quoted_end(t, i, self.ps)
        self.add("")
        while i < end:
            c = t[i]
            if c == ("`" if self.ps else "\\"):
                if self.ps or t[i + 1] in '\\"$`':
                    self.add(t[i + 1])
                elif t[i + 1] != "\n":
                    self.add(t[i:i + 2])
                i += 2
            elif c == "$":
                i = self.dollar(t, i)
            elif c == "`":
                i = self.ticks(t, i)
            else:
                m = _TEXT.match(t, i, end)
                self.add(m.group(0))
                i = m.end()
        self.quoted = True
        return end + 1

    def scan(self, t: str):
        i, ps = 0, self.ps
        while i < len(t):
            c = t[i]
            if c in " \t\r":
                self.put()
                i += 1
            elif c == "\n":
                self.cut("\n")
                i = self.bodies(t, i + 1)
            elif c == ("`" if ps else "\\") or t.startswith("\\\n", i) and _git_bash():
                if t[i + 1:i + 2] != "\n":
                    self.add(t[i + 1:i + 2])
                    self.quoted = True
                i += 2
            elif c == "'":
                j = t.index("'", i + 1)
                self.add(t[i + 1:j])
                self.quoted = True
                i = j + 1
            elif c == '"':
                i = self.double(t, i + 1)
            elif not ps and t.startswith('$"', i):
                i += 1
            elif not ps and t.startswith("$'", i):
                m = re.compile(r"\$'((?:[^'\\]|\\.)*)'", re.S).match(t, i)
                if not m:
                    raise ValueError("a quote does not close")
                self.add(re.sub(r"\\(x[0-9A-Fa-f]{1,2}|[0-7]{1,3}|.)", _escape, m.group(1), flags=re.S))
                i = m.end()
            elif c == "$":
                i = self.dollar(t, i)
            elif c == "`":
                i = self.ticks(t, i)
            elif c == "#" and self.buf is None:
                i = t.find("\n", i) % (len(t) + 1)
            elif c in "<>&" and (m := _REDIR.match(t, i)):
                if self.buf is not None and self.buf.isdigit() and not self.quoted:
                    self.buf = None                            # 2> : the stream's number
                self.put()
                i = m.end()
                if m.group(0) in "<>" and t[i:i + 1] == "(":
                    self.cut("(")
                    i += 1
                else:
                    self.redir = m.group(0)
            elif m := _CUT.match(t, i):
                i = m.end()
                listed = c == "(" and self.buf is not None and self.buf.endswith("=")          # D=(/opt /srv)
                self.put()
                if ps and c == "(" and self.cur.words and self.cur.words[0].lower() not in _BLOCKS:
                    self.named = True                          # cp a.txt (Join-Path D:\ x)
                self.cut(m.group(0))
                self.cur.listed, self.cur.inner = listed, ps and c == "("
            elif ps and c in "{},":
                self.put() if c == "," else self.cut(c)
                i += 1
            elif m := _PLAIN.match(t, i):
                self.add(m.group(0))
                i = m.end()
            else:
                self.add({"{": _OPEN, ",": _COMMA, "}": _SHUT}.get(c, c) if not ps else c)
                i += 1
        self.cut("")

    def bodies(self, t: str, i: int) -> int:
        """The texts of the << marks on the line that ended at i, each up to its own end line."""
        for cmd, end, quoted, tabs in self.docs:
            body = []
            while i < len(t):
                j = t.find("\n", i) % (len(t) + 1)              # the end of the text when there is no other line
                line, i = t[i:j].rstrip("\r"), j + 1
                if (line.lstrip("\t") if tabs else line) == end:
                    break
                body.append(line)
            cmd.texts.append("\n".join(body))
            if not quoted and not self.ps:                     # commands in it run
                self.subs += _Text('"' + "\n".join(body).replace('"', '\\"') + '"', False).subs
        self.docs = []
        return min(i, len(t))


def _escape(m) -> str:
    s = m.group(1)
    if s[0] == "x" and len(s) > 1:
        return chr(int(s[1:], 16))
    return chr(int(s, 8)) if s.isdigit() and s[0] in "01234567" else {"n": "\n", "t": "\t"}.get(s, s)


# ---------- places ----------------------------------------------------------------------------------------------------
def _in_home(p: Path) -> bool:
    home = PR._home()                                          # asked before the temp folders: a home can sit in one
    return home is not None and (p == home or home in p.parents)


def _outside(v: str, root, base) -> bool:
    """v is a path outside the folder, the temp folders and the null device."""
    v = re.sub(r"(?i)^file://(?:localhost)?(?=/)", "", v.strip("'\""))
    if not v or _DEV.match(v) or v.lower() == "nul":
        return False
    if _DRIVE.match(v) and os.name != "nt":
        return _windows()                                      # elsewhere C:/x is a folder named "C:" in this one
    if re.match(r"~[+-]?(?:/|$)|~\w", v) and os.path.expanduser(v) == v:
        return True                                            # ~- is the folder before, ~someone theirs
    if PR._inside(v, root, base):
        return False
    try:
        v = PR._msys_path(os.path.expanduser(v))
        p = Path(os.path.realpath(v if os.path.isabs(v) else os.path.join(str(base), v)))
    except (OSError, ValueError):
        return True
    return _in_home(p) or not any(PR._within(p, t, strict=False) for t in PR._temp_roots())


def _real_place(v: str) -> bool:
    """A path in code, or given to an unknown program, that may be a real place to write to: not the system's own, and
    its first folder is there ("/p" of "</p>", "/ppt/slides" or "// note" in a script name no place on this computer)."""
    if _DRIVE.match(v) or _windows() and re.match(r"/(?:cygdrive/)?[A-Za-z]/|//[\w.$-]+/[\w.$-]", v):
        gone = os.name == "nt" and v[1:2] == ":" and not os.path.exists(v[:2] + "\\")       # "A:\n" in a text
        return not gone and not _SYSTEM.match(v)
    v = re.sub(r"^/+", "/", v)
    if v == "/" or _SYSTEM.match(v):
        return False
    top = re.match(r"/[^/]+", v)
    if not top or re.match(r"/\$[\w{(]", v):                   # ../x, ~/x, /$D/x
        return True
    if re.search(r"[*?\[]", top.group(0)):
        import glob
        return bool(glob.glob(top.group(0)))
    return os.path.exists(top.group(0))


def _code_leaves(text: str, root, base) -> bool:
    text = _WEB.sub(r"\1", re.sub(r"(?i)file://(?:localhost)?(?=/)", " ", text))
    found = PR._PATHLIKE.findall(text) + (_WINPATH.findall(text) + _UNC.findall(text) if _windows() else [])
    return any(_real_place(v) and _outside(v, root, base) for v in found) or \
        any(_outside(v, root, base) for v in _CHDIR.findall(text))


def _values(a: str) -> list:
    """What one word may name: itself, the value after =, and the tails of an option (-C/opt, -t..)."""
    out = PR._arg_paths(a) + (a.split("=", 1)[1:] if a[:1] != "-" else [])
    return out + [".."] if re.match(r"-\w+\.\.$", a) else out


def _pathy(v: str) -> bool:
    return bool(re.search(r"[/\\]|^~|^\.\.$|^[A-Za-z]:", v))


# ---------- the check -------------------------------------------------------------------------------------------------
def leaves_folder(cmd: str, root, cwd=None) -> bool:
    """cmd may write outside the folder. Temp folders are fine. A place the text does not name (inside a script file it
    runs, or put together while it runs) cannot be seen here."""
    shell = PR.commit_message_inert(cmd or "")
    base = os.path.realpath(str(cwd if cwd is not None else root))
    return any(_Look(root, shell, ps).leaves(base) for ps in ((False, True) if _windows() else (False,)))


class _Look:
    def __init__(self, root, text: str, ps: bool):
        self.root, self.text, self.ps = root, text, ps
        self.loose = []                                        # (word, folder) that may become the name of a file
        self.shown = []                                        # the same for a reader's words, if its output is a name
        self.said = []                                         # text that is written to a file or piped on
        self.named = self.writes = self.sure = self.runs = self.shell = False
        self.vars = dict(re.findall(r"(?<!\w)([A-Za-z_]\w*)(\+?=)", text))

    def leaves(self, base: str) -> bool:
        if self.read(self.text, base, 0):
            return True
        for t, b in self.said if self.shell else ():           # it grows while a script in it says more
            if len(self.said) > 50 or self.read(t, b, 2):
                return True
        if not self.writes:
            return False
        if any(self.may(v, b, self.sure) for w, b in self.loose for v in _values(w)) or \
                any(_code_leaves(w, self.root, b) for w, b in self.loose):
            return True
        if self.named and any(self.may(v, b, self.sure and say) for w, b, say in self.shown for v in _values(w)):
            return True
        return (self.named or self.runs) and any(_code_leaves(t, self.root, b) for t, b in self.said)

    def out(self, v: str, base: str) -> bool:
        def value(m):
            n = m.group(1) or m.group(2)
            got = base if n == "PWD" else "" if n in self.vars or n == "_" else os.environ.get(n) or ""
            return got if os.path.isabs(got) or _DRIVE.match(got) and _windows() else m.group(0)
        return _outside(v, self.root, base) or bool(_VAR.search(v)) and _outside(_VAR.sub(value, v), self.root, base)

    def may(self, v: str, base: str, sure: bool) -> bool:
        return _pathy(v) and (sure or _real_place(v)) and self.out(v, base) or \
            (bool(_VAR.search(v)) or self.link(v, base)) and self.out(v, base)

    def link(self, v: str, base: str) -> bool:
        return os.path.islink(os.path.join(base, v))

    def read(self, text: str, base: str, depth: int) -> bool:
        """True when the text names a place outside that one of its commands writes to; what is only known at the end is
        kept for leaves()."""
        if depth > 4:
            return True
        try:
            t = _Text(text, self.ps)
        except (ValueError, IndexError):                       # quotes that do not close: judged as one text
            return _code_leaves(re.sub(r"[:=-](?=[/~.])", " ", text), self.root, base) or \
                any(_outside(v, self.root, base) for v in re.findall(r">[>|&]?\s*(['\"]?[^\s;&|<>()]+)", text))
        self.named = self.named or t.named or bool(t.subs)
        self.loose += [(w, base) for w in t.extra]
        start = base
        for n, cmd in enumerate(t.cmds):
            for op, w in cmd.sends:
                if self.private(w, base) or ">" in op and not (op.endswith("&") and re.fullmatch(r"\d+|-", w)) and \
                        self.out(w, base):
                    return True
                if ">" in op and w.live:
                    self.writes = self.sure = True             # to a name only known when it runs
            line = [cmd]
            while line[-1].after in ("|", "|&") and n + len(line) < len(t.cmds):
                line.append(t.cmds[n + len(line)])
            words = {PR._prog_name(w).lower() for c in line for w in c.words}
            quiet = all(PR._prog_name(c.words[0]).lower() in _READERS | {"tee"} for c in line if c.words)
            for body in cmd.texts:
                if words & _SHELLS:
                    if self.read(body, base, depth + 1):
                        return True
                elif not quiet and _code_leaves(body, self.root, base):
                    return True
                self.said.append((body, base))                 # for cat and tee it is only text
            if cmd.listed:
                self.loose += [(w, base) for w in cmd.words]
                continue
            go = self.step(cmd, base, depth, bool(cmd.sends) or len(line) > 1)
            if go is None:
                return True
            base = go
        return any(self.read(s, b, depth + 1) for s in t.subs for b in {start, base})

    def private(self, w: str, base: str) -> bool:
        """A link in the folder to the user's own files elsewhere: read or written, it asks."""
        return self.link(w, base) and not PR._inside(w, self.root, base) and \
            _in_home(Path(os.path.realpath(os.path.join(base, w))))

    def any_out(self, words, base: str) -> bool:
        return any(self.out(v, base) for a in words for v in _values(a))

    def step(self, cmd: _Cmd, base: str, depth: int, kept: bool) -> str | None:
        """None when this one command may write outside; else the folder the shell is in after it."""
        w, wrapped = list(cmd.words), ""
        while w:
            m = re.match(r"([A-Za-z_]\w*)\+?=(.*)", w[0], re.S)
            prog = PR._prog_name(w[0]).lower()
            if m:
                if m.group(1) not in _PATHS and (
                        _pathy(m.group(2)) or _VAR.search(m.group(2)) or self.link(m.group(2), base)):
                    used = re.search(r"\$\{?(?:env:)?%s\b" % re.escape(m.group(1)), self.text)
                    if used or _real_place(m.group(2)):
                        self.loose.append((m.group(2), base))  # D=/opt; cp a.txt $D
            elif prog in _WRAPPERS:
                wrapped = prog
                if prog in ("xargs", "parallel"):
                    self.named = True
            elif wrapped and re.match(r"-|\d", w[0]):
                if any(self.may(v, base, False) for v in _values(w[0])):
                    return None                                # env -C/opt touch x
                if wrapped == "xargs" and re.fullmatch(r"-[InPLdEas]", w[0]):
                    w = w[1:]                                  # and its value
            elif w[0] not in _KEYWORDS:
                break
            w = w[1:]
        if not w:
            return base
        prog, args = PR._prog_name(w[0]).lower(), w[1:]
        if _windows() and not args and re.fullmatch(r"[A-Za-z]:[\\/]?", w[0]):
            return self.go(w[0], base)                         # D: on its own changes the drive
        if (wrapped or cmd.inner or os.path.isdir(w[0])) and not os.path.isfile(os.path.join(base, w[0])) and \
                self.may(w[0], base, False):
            return None                                        # env -C /opt touch x, WriteAllText('D:\x', 'hi')
        if any(self.private(a, base) for a in args):
            return None
        if prog in ("for", "foreach", "select", "set"):
            self.loose += [(a, base) for a in args]            # each of these becomes $d, or $1
            return base
        if prog in ("read", "mapfile", "readarray"):
            self.named = True
            return base
        if self.ps and w[0].startswith("$"):
            if not args or args[0].startswith("-"):
                return base                                    # PowerShell: $_.Length -gt 1
            if args[0] == "=":
                self.loose += [(a, base) for a in args[1:]]
                return base
        if prog in _CD:
            to = [a for a in args if not re.match(r"-|/[dD]$", a)]
            for a in to:
                if self.out(a, base):
                    return self.go(a, base)
            return self.go(to[0], base) if to else base if args else os.path.realpath(os.path.expanduser("~"))
        if prog == "find" and any(re.match(r"-(?:exec|ok)", a) for a in args):
            return self.find(args, base, depth)
        if self.reads(prog, args):
            return self.reader(prog, args, base, kept)
        self.writes = True
        if _outside(base, self.root, base):
            return None                                        # it works from a folder outside, on names there
        if prog == "sed":
            return self.sed(args, base)
        self.shell = self.shell or prog in _SHELLS or prog in ("source", ".") or prog.endswith(".sh")
        if prog == "eval":
            return None if self.read(" ".join(args), base, depth + 1) else base
        flag = next((i for i, a in enumerate(args) if re.fullmatch(r"-[a-zA-Z]*c", a)), None) if prog in _SHELLS else None
        if flag is not None:
            self.loose += [(a, base) for a in args[flag + 2:]]             # $0, $1 in the script
            return None if any(self.read(a, base, depth + 1) for a in args[flag + 1:flag + 2]) else base
        if prog in _WRITERS or prog in _READERS and prog not in ("awk", "gawk"):
            self.sure = True
            args = _written(prog, args)
            return None if self.any_out(args, base) or any(
                _code_leaves(a, self.root, base) for a in args if re.search(r"\s", a)) else base
        self.runs = True
        named = [v for a in args for v in _values(a) if not re.search(r"[\s()]", v)]
        links = [a for a in args if self.link(a, base)]
        if any(self.may(v, base, False) for v in named) or self.any_out(links, base):
            return None
        return None if _code_leaves(" ".join(args), self.root, base) else base

    def go(self, to: str, base: str) -> str:
        if _DRIVE.match(to) and os.name != "nt" and _windows():
            return "/another drive"
        return os.path.realpath(os.path.join(base, PR._msys_path(os.path.expanduser(to))))

    def reads(self, prog: str, args: list) -> bool:
        if prog == "git":
            return bool(args) and args[0] in _GIT_READS and not any(
                re.match(r"-O|--(?:out|open|ext|no-index)", a) for a in args)
        if prog in _LIST:
            opts = [a for i, a in enumerate(args) if a.startswith("-") or prog == "tar" and i == 0]
            return bool(opts) and all(_LIST[prog].fullmatch(a) for a in opts) and \
                (prog == "tar" or bool(re.search(r"[lvtZp]", "".join(opts))))
        if prog == "xxd":
            return len([a for a in args if not re.match(r"-|\d+$", a)]) < 2
        if prog == "sed":
            _script, files, inplace = _sed_parts(args)
            return not inplace and not _SED_FILE.search(_script) and not _SED_RUN.search(_script)
        return prog in _READERS and not (prog in _BUT and any(_BUT[prog].match(a) for a in args))

    def reader(self, prog: str, args: list, base: str, kept: bool) -> str:
        if prog in _SAYS and kept:
            self.said.append((" ".join(args), base))           # echo 'cp a.txt /opt/x' | sh
        if prog == "printf" and args[:1] == ["-v"]:
            self.loose += [(a, base) for a in args[1:]]
        if prog in _GREPS and not any(re.match(r"-\w*[or]|--only|--rep" if prog == "rg" else r"-\w*o|--only", a)
                                      for a in args):
            at = next((i for i, a in enumerate(args) if not a.startswith("-")), len(args))
            args = args[:at] + args[at + 1:]                   # what it looks for is not in the names it prints
        if prog not in _SHOWS:
            self.shown += [(a, base, prog in _SAYS) for a in args]
        return base

    def find(self, args: list, base: str, depth: int) -> str | None:
        """find ... -exec CMD {} ; : CMD is judged as a command of its own, on the places find looks in."""
        self.named = True
        at = next(i for i, a in enumerate(args) if re.match(r"-(?:exec|ok)", a))
        end = next((i for i in range(at + 1, len(args)) if args[i] in (";", "+")), len(args))
        self.loose += [(a, base) for a in args[:at] if not a.startswith("-")]
        one = _Cmd()
        one.words = args[at + 1:end]
        if self.step(one, base, depth, False) is None:
            return None
        rest = args[end + 1:]
        one = _Cmd()
        one.words = [_Word("find"), *rest]
        return self.step(one, base, depth, False) if rest else base

    def sed(self, args: list, base: str) -> str | None:
        script, files, inplace = _sed_parts(args)
        self.sure = True
        if any(self.out(v, base) for v in _SED_FILE.findall(script)) or \
                _SED_RUN.search(script) and _code_leaves(script, self.root, base):
            return None
        return None if inplace and self.any_out(files, base) else base


_SED_FILE = re.compile(r"(?:^|[\s;{}$!/|#,@\d])[gpiIme\d]*[wW][ \t]*((?:/|~|\.\.)[^\n;}]*|(?<=\s)[^\s;}]+)")
_SED_RUN = re.compile(r"(?:^|[\s;{}$!\d])e(?:\s+\S|\s*$)|([/|#,@])[gpIiMm\d]*e[gpIiMm\d]*(?:$|[\s;}])")


def _sed_parts(args: list) -> tuple:
    """(the script, the files, whether they are changed in place)."""
    script, files, inplace, i = [], [], False, 0
    given = any(re.match(r"-[nErsuz]*[ef]|--(?:expr|file)", a) for a in args)
    while i < len(args):
        a = args[i]
        if re.fullmatch(r"-[nErsuz]*[ef]|--(?:expression|file)", a):
            script += args[i + 1:i + 2] if a.endswith(("e", "expression")) and a != "--file" else []
            i += 1
        elif m := re.match(r"-[nErsuz]*e(.+)|--expr\w*=(.*)", a, re.S):
            script.append(m.group(1) or m.group(2) or "")
        elif a.startswith("-") and len(a) > 1:
            if re.match(r"-[nErsuz]*i|--in", a):
                inplace = True
                files += _values(a)                            # -i/opt/*.bak: where the old copy goes
        elif not a:
            pass                                               # sed -i '' on a Mac
        elif not given and not script:
            script.append(a)
        else:
            files.append(a)
        i += 1
    return "\n".join(script), files, inplace


def _written(prog: str, args: list) -> list:
    """The words a writer may write to. All of them, unless it is a plain copy or a plain unpack."""
    if prog == "git":                                          # a message is text
        out, skip = [], False
        for a in args:
            if not skip and not re.match(r"--message=|-\w*m.+\s", a, re.S):
                out.append(a)
            skip = not skip and bool(re.fullmatch(r"-[a-ln-zA-Z]*m|--message", a))
        return out
    known = _COPY.get(prog)
    if known:
        words = [a for a in args if not known.fullmatch(a)]
        return words if any(a.startswith("-") for a in words) else words[-1:] if len(words) > 1 else []
    if prog in _UNPACK and args:                               # the archive is only read
        at = 1 if _UNPACK[prog].fullmatch(args[0]) else 0 if prog == "unzip" else len(args)
        if args[at:] and args[at][:1] != "-":
            return args[at + 1:]
    return args
