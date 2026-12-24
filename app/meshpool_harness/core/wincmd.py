"""What a command line really runs when it goes through a Windows shell or a Windows program name.

The permission rules (permrules.py, dangerous.py, the deny rules) read bash. On Windows the agent's shell is Git Bash
(PowerShell when there is none), and from both of them a delete is also `cmd /c del x`, `powershell -c "ri x -r"`,
`powershell -EncodedCommand ...` or `rm.exe -rf x`: none of those was read as a delete, so they ran without a question.

forms(cmd) turns such a line into the plain bash lines that do the same (`rm -r x`, `curl`, `sudo reg add ...`), one
script per shell it starts. Every rule judges the line as written AND each form, so a form can only add a question,
never take one away. () for an ordinary bash command, which is judged as before.

The line is read by a small lexer per language (bash, cmd, PowerShell): quotes, escapes, comments, redirects, here
documents and $(...) are the shell's own, so text that is only written to a file or quoted is not taken for a command.
What a line hands to another shell that cannot be read (a variable as the program, code from a pipe) asks.

Off Windows a plain bash script inside a line (bash -c "...", python -c "os.system(...)") only counts for what it
deletes: the sandbox is what keeps it off the network there.

Words in a form that stand for something else:
- `$UNNAMED`: a target the command does not spell out (a variable, %NAME%, what a pipe passes in, code that could not be
  read). The rules ask about those already.
- `sudo ...`: changes this computer's settings, accounts, services or other people's programs.
- `mkfs ...`: formats or wipes a disk or its backups. `shred HK...`: deletes from the Windows registry.
"""
from __future__ import annotations

import ast
import base64
import binascii
import functools
import os
import re
import shlex
import warnings

UNNAMED = "$UNNAMED"
UNREAD = "rm -r " + UNNAMED                             # work handed on that cannot be read: every rule asks about this
REGISTRY = re.compile(r"^shred '?HK", re.M)
_EXT = re.compile(r"\.(?:exe|cmd|bat|com)$", re.I)
_DEPTH = 6

_BASHES = {"bash", "sh", "zsh", "dash", "ksh"}
_PWSH = {"powershell", "pwsh"}
_CODE = re.compile(r"^(?:py|pythonw?[\d.]*|pypy3?|node|nodejs|deno|bun|perl|ruby)$")
# words in front of a command that only say how or when it runs; {option: takes a value} where that matters
_WRAP = {"sudo": "ugChprtUTD", "doas": "uC", "nohup": "", "time": "fo", "nice": "n", "ionice": "cnp", "command": "",
         "exec": "a", "builtin": "", "env": "uCS", "stdbuf": "ioe", "timeout": "sk", "winpty": "", "setsid": "",
         "chronic": "", "caffeinate": "tw",
         "watch": "n", "busybox": ""}
_KEYWORDS = {"bash": {"then", "do", "else", "elif", "if", "while", "until", "!", "{", "}", "time", "coproc"},
             "cmd": {"do", "else", "call"},
             "ps": {"return", "throw", "else", "do", "try", "finally", "if", "while", "until"}}
# Programs the rules know by their bare bash name. On Windows (and on a Mac) `RM` and `/usr/bin/rm` are the same file.
_DELETERS = {"rm", "rmdir", "unlink", "shred", "truncate", "srm", "dd", "mkfs"}
_KNOWN = _DELETERS | {"find", "curl", "wget", "git", "ssh", "scp", "sftp", "rsync", "pip", "pip3", "npm", "npx",
                      "winget", "choco", "scoop"}
_DEL_CMD = {"del", "erase"}
_RD_CMD = {"rd", "rmdir"}
_DEL_PS = {"remove-item", "ri", "rm", "rmdir", "del", "erase", "rd"}
_CD = {"cd", "chdir", "set-location", "sl"}
_PUSH = {"pushd", "push-location"}
_MOVES = ("cd ", "pushd ", "popd")
_GLUED = re.compile(r"^(@?(?:del|erase|rd|rmdir|cd|chdir|pushd|start|call|copy|move|ren|format))([/\\.].*)$", re.I | re.S)
_NET = {"iwr", "irm", "invoke-webrequest", "invoke-restmethod", "start-bitstransfer", "bitsadmin"}
_INSTALL = {"msiexec", "install-module", "install-package", "install-script", "install-psresource", "add-appxpackage",
            "add-appxprovisionedpackage"}
_PACKAGE = (".msi", ".msix", ".msixbundle", ".appx", ".appxbundle")
_DISK = {"diskpart", "format-volume", "clear-disk", "initialize-disk", "remove-partition", "new-partition",
         "resize-partition", "reset-physicaldisk", "set-disk"}
_SYSTEM = {"bcdedit", "takeown", "runas", "regsvr32", "rundll32", "stop-computer", "restart-computer",
           "set-executionpolicy", "new-service", "set-service", "stop-service", "start-service",
           "restart-service", "remove-service", "register-scheduledtask", "unregister-scheduledtask",
           "set-scheduledtask", "add-mppreference", "set-mppreference", "remove-mppreference", "new-localuser",
           "remove-localuser", "set-localuser", "add-localgroupmember", "set-acl", "disable-windowsoptionalfeature",
           "enable-windowsoptionalfeature", "set-netfirewallprofile", "new-netfirewallrule"}
# (program, what among its arguments changes something): `reg query`, `sc query` and `net view` only look
_SYSTEM_WHEN = {
    "reg": r"add|import|restore|load|unload|copy", "regedit": r".+",
    "schtasks": r"/(?:create|delete|change|run|end)",
    "sc": r"create|delete|config|stop|start|failure|sdset|pause",
    "net": r"user|localgroup|share|stop|start|accounts|use|group",
    "icacls": r"/(?:grant(?::r)?|deny|remove|reset|setowner|inheritance:[rd])",
    "wmic": r"call|delete|create|set",
    "taskkill": r"/(?:im|fi)",                          # by name: the user's own Excel too. /pid is one process
    "netsh": r"set|add|delete|reset|import|exec",
    "shutdown": r"/(?:s|r|p|h|l|g|sg|hybrid|o)",
    "dism": r"/(?:enable|disable|add|remove|apply|capture|cleanup|set)-?.*",
    "pnputil": r"[-/](?:add|delete|install|remove|disable|enable|restart)-.*|-[adif]",
}
_PS_ENV_DRIVE = re.compile(r"^(?:env|variable|function|alias):", re.I)
_REG_PATH = re.compile(r"^(?:(?:microsoft\.powershell\.core\\)?registry::)?(?:hk(?:lm|cu|cr|u|cc|ey_[a-z_]+))(?::|\\|/|$)", re.I)


def on_windows() -> bool:
    return os.name == "nt"


def outer_shell() -> str:
    """The language of the agent's own command lines here: bash, or PowerShell on a Windows computer with no bash."""
    if not on_windows():
        return "bash"
    from meshpool_harness.config import find_bash
    try:
        return "bash" if find_bash() else "ps"
    except Exception:  # noqa: BLE001 - bash is what the app carries
        return "bash"


def forms(cmd: str) -> tuple:
    """The bash scripts that do what `cmd` does through Windows shells and program names; () when there are none."""
    text = str(cmd or "")
    if not text.strip():
        return ()
    try:
        return _forms(text, outer_shell(), on_windows())
    except Exception as e:  # noqa: BLE001 - a line this cannot read is asked about, never waved through
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "core.wincmd.forms")
        return (UNREAD,)


@functools.lru_cache(maxsize=256)                       # one tool call is judged by several rules in a row
def _forms(text: str, shell: str, windows: bool) -> tuple:
    r = _Reader(windows)
    r.script(text, shell, [], 0)
    return tuple(dict.fromkeys(f for f in r.out if f.strip() and f != text))


# ---------------------------------------------------------------- reading one line in each of the three languages
class _Word(str):
    """A word as the program gets it. quoted: its first character stood in quotes."""
    quoted = False


class _Seg:
    """One command of a script: its words, what reaches its input, and the character that ended it."""
    __slots__ = ("words", "piped", "stdin", "infile", "end")

    def __init__(self, words, piped, stdin, infile, end):
        self.words, self.piped, self.stdin, self.infile, self.end = words, piped, stdin, infile, end


_HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][\w.-]*)\1[^\n]*\n")


def _close(text: str, i: int, esc: str) -> int:
    """Where the `)` of a `$(` that starts before i is, quotes and nesting counted; the end of the text when it never
    closes."""
    depth, q = 1, ""
    while i < len(text):
        ch = text[i]
        if q:
            if ch == esc and q == '"':
                i += 1
            elif ch == q:
                q = ""
        elif ch == esc:
            i += 1
        elif ch in "'\"":
            q = ch
        elif esc == "\\" and ch == "<" and (m := _HEREDOC.match(text, i)):      # its text may hold any quote: "It's done"
            e = re.compile(rf"^\t*{re.escape(m.group(2))}[ \t\r]*$", re.M).search(text, m.end())
            i = e.end() if e else m.end()
            continue
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if not depth:
                return i
        i += 1
    return len(text)


def _ansi(body: str) -> str:
    try:
        return body.encode("latin-1", "backslashreplace").decode("unicode_escape")
    except (UnicodeDecodeError, ValueError):
        return body


class _Lexer:
    """The commands of a script (segs), the scripts inside its $(...) and backticks (subs), and its text without comments
    and here strings (code), read once from left to right."""

    def __init__(self, text: str, lang: str, deep: int = 0):
        self.deep = deep
        if lang == "ps":
            text = text.translate({0x2018: "'", 0x2019: "'", 0x201c: '"', 0x201d: '"', 0x2013: "-", 0x2014: "-"})
        self.text, self.lang, self.n = text, lang, len(text)
        self.esc = {"bash": "\\", "cmd": "^", "ps": "`"}[lang]
        self.ends = {"bash": ";&|\n()", "cmd": "&|\n()", "ps": ";|\n(){}"}[lang]
        self.segs, self.subs, self.code = [], [], []
        self.words, self.cur, self.has, self.quoted = [], [], False, False
        self.piped, self.stdin, self.infile, self.take, self.docs = False, None, False, "", []
        self.i = 0
        self.read()

    # -- words and commands
    def word(self):
        if self.has or self.cur:
            w = _Word("".join(self.cur))
            w.quoted = self.quoted
            if self.take == "<":
                self.infile = True
            elif self.take == "<<<":
                self.stdin = str(w)
            elif not self.take:                                     # the file of a > is not one of the words
                self.words.append(w)
            self.take = ""
        self.cur, self.has, self.quoted = [], False, False

    def seg(self, end: str):
        self.word()
        self.take = ""
        if self.words or self.stdin is not None:
            self.segs.append(_Seg(self.words, self.piped, self.stdin, self.infile, end))
        self.words, self.stdin, self.infile, self.piped = [], None, False, False

    def sub(self, script: str):
        self.subs.append(script)
        self.cur.append(UNNAMED)
        self.has = True

    def read(self):
        t, n, lang = self.text, self.n, self.lang
        while self.i < n:
            i, ch = self.i, t[self.i]
            at = not (self.cur or self.has)                          # at the start of a word
            if ch == self.esc and i + 1 < n:
                if t[i + 1] != "\n":
                    self.cur.append(t[i + 1])
                    self.has = True
                self.i += 2
            elif ch == '"' or (ch == "'" and lang != "cmd"):
                self.quote(ch)
            elif ch in " \t\r" or (lang == "cmd" and ch in ",;=") or (lang == "ps" and ch == ","):
                self.word()
                self.i += 1
            elif at and ch == "#" and lang != "cmd":
                self.i = t.find("\n", i) if "\n" in t[i:i + 1] or t.find("\n", i) >= 0 else n
            elif lang == "ps" and t.startswith("<#", i):
                e = t.find("#>", i)
                self.i = n if e < 0 else e + 2
            elif lang == "ps" and at and ch == "@" and t[i + 1:i + 2] in ("'", '"') and \
                    re.match(r"[ \t]*\n", t[i + 2:i + 40]):
                e = t.find("\n" + t[i + 1] + "@", i)
                body = t[t.index("\n", i) + 1:e if e >= 0 else n]
                self.cur.append(body)
                self.has = self.quoted = True
                self.i = n if e < 0 else e + 3
            elif lang != "cmd" and t.startswith("$(", i) and not (lang == "bash" and t.startswith("$((", i)):
                e = _close(t, i + 2, self.esc)
                self.sub(t[i + 2:e])
                self.i = e + 1
            elif lang == "bash" and ch == "(" and self.cur and self.cur[-1] == "=" and not self.has:     # a=("rm" "x")
                e = _close(t, i + 1, self.esc)
                self.subs += _Lexer(t[i + 1:e], lang, self.deep + 1).subs if self.deep < _DEPTH else [t[i + 1:e]]
                self.cur.append("()")
                self.i = e + 1
            elif lang == "ps" and at and t.startswith("@(", i) and self.words:
                e = _close(t, i + 2, self.esc)                       # @("/c","del x"): its words are the command's
                inner = _Lexer(t[i + 2:e], lang, self.deep + 1) if self.deep < _DEPTH else None
                if inner is None or len(inner.segs) > 1 or inner.subs:
                    self.sub(t[i + 2:e])
                    self.word()
                elif inner.segs:
                    self.words += inner.segs[0].words
                self.i = e + 1
            elif lang == "bash" and ch == "`":
                self.backtick()
            elif lang == "bash" and ch == "$" and t[i + 1:i + 2] == "'":
                e = i + 2
                while e < n and t[e] != "'":
                    e += 2 if t[e] == "\\" else 1
                self.cur.append(_ansi(t[i + 2:e]))
                self.has = self.quoted = True
                self.i = e + 1
            elif ch in "<>" or (ch == "&" and t[i + 1:i + 2] == ">" and lang == "bash"):
                self.redirect()
            elif ch == "&" and lang == "ps" and t[i + 1:i + 2] != "&":
                self.word()
                self.words.append(_Word("&"))                        # the call operator: what follows is run
                self.i += 1
            elif ch in self.ends or (ch == "&" and lang == "ps"):
                pipe = ch == "|" and t[i + 1:i + 2] != "|" and t[i - 1:i] != "|"
                self.seg(ch)
                self.piped = pipe
                self.code.append(ch)
                self.i += 1
                if ch == "\n" and self.docs:
                    self.heredocs()
                continue
            else:
                self.cur.append(ch)
                self.i += 1
            if lang == "ps" and not (at and (ch == "#" or t.startswith(("<#", "@'", '@"'), i))):
                self.code.append(t[i:self.i])
        if self.docs:
            self.heredocs()
        self.seg("")

    def quote(self, q: str):
        t, i, lang = self.text, self.i + 1, self.lang
        if not self.cur and not self.has:
            self.quoted = True
        self.has = True
        while i < self.n:
            ch = t[i]
            if ch == q:
                if lang == "ps" and t[i + 1:i + 2] == q:             # '' and "" inside a string
                    self.cur.append(q)
                    i += 2
                    continue
                break
            if q == '"' and lang != "cmd":
                if ch == self.esc and i + 1 < self.n and (lang == "ps" or t[i + 1] in '"\\$`\n'):
                    if t[i + 1] != "\n":
                        self.cur.append(t[i + 1])
                    i += 2
                    continue
                if t.startswith("$(", i) and not (lang == "bash" and t.startswith("$((", i)):
                    e = _close(t, i + 2, self.esc)
                    self.sub(t[i + 2:e])
                    i = e + 1
                    continue
                if lang == "bash" and ch == "`":
                    self.i = i
                    self.backtick()
                    i = self.i
                    continue
            self.cur.append(ch)
            i += 1
        self.i = i + 1

    def backtick(self):
        t, i = self.text, self.i + 1
        e = i
        while e < self.n and t[e] != "`":
            e += 2 if t[e] == "\\" else 1
        self.sub(re.sub(r"\\([`$\\])", r"\1", t[i:e]))
        self.i = e + 1

    def redirect(self):
        """>, >>, 2>, &>, *>, >&, <, << and <<<: they end the word before them; the word after is a file (or a text)."""
        t, i = self.text, self.i
        if "".join(self.cur) in ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9") or \
                (self.lang == "ps" and self.cur == ["*"]):
            self.cur, self.has = [], False                           # 2>nul: the 2 is not a word
        self.word()
        m = re.compile(r"&?>>?\|?&?|<<<|<<-?|<&?|<>").match(t, i)
        op = m.group(0)
        self.i = m.end()
        if op.startswith("<<") and op != "<<<" and self.lang == "bash":
            d = re.compile(r"[ \t]*(?:'([^'\n]*)'|\"([^\"\n]*)\"|\\?([^\s;&|<>()]+))").match(t, self.i)
            if d:
                self.docs.append((next(g for g in d.groups() if g is not None), op == "<<-", self.words,
                                  d.group(3) is not None and "\\" not in d.group(0)))
                self.i = d.end()
            return
        if op.endswith("&"):
            d = re.compile(r"[\d-]+").match(t, self.i)
            if d:                                                    # 2>&1
                self.i = d.end()
                return
        if t[self.i:self.i + 1] == "(" and self.lang == "bash":      # <(...): its own commands, read as they come
            return
        self.take = "<<<" if op == "<<<" else "<" if op.startswith("<") else ">"

    def heredocs(self):
        """The texts of the << on the line that just ended. Each belongs to the command that reads it."""
        for tag, dash, words, expands in self.docs:
            a = self.i
            while True:
                e = self.text.find("\n", self.i)
                line = self.text[self.i:e if e >= 0 else self.n]
                last = self.i
                self.i = self.n if e < 0 else e + 1
                if (line.lstrip("\t") if dash else line).rstrip("\r") == tag:
                    body = self.text[a:last]
                    break
                if e < 0:
                    body = self.text[a:]
                    break
            if expands:                                              # <<EOF without quotes: its $(...) and `...` run
                k = 0
                while True:
                    m = re.compile(r"\\.|\$\((?!\()|`", re.S).search(body, k)
                    if not m:
                        break
                    k = m.end()
                    if not m.group(0).startswith("\\"):
                        e = body.find("`", k) if m.group(0) == "`" else _close(body, k, "\\")
                        e = len(body) if e < 0 else e
                        self.subs.append(body[k:e])
                        k = e + 1
            for s in reversed(self.segs):
                if s.words is words:
                    s.stdin = body
                    break
            else:
                if self.words is words:
                    self.stdin = body
        self.docs = []


# ---------------------------------------------------------------- words
def _name(word: str) -> str:
    w = word.lstrip("@")
    if re.match(r"^(?:%comspec%|\$\{?comspec\}?|\$env:comspec)$", w, re.I):
        return "cmd"
    if re.match(r"^\$\{?SHELL\}?$", w):
        return "bash"
    return _EXT.sub("", w.replace("\\", "/").rsplit("/", 1)[-1]).lower()


def _slashes(word: str, lang: str) -> str:
    """A Windows path with forward slashes, which every Windows program and Python's own path functions read too."""
    if "\\" in word and (lang != "bash" or re.match(r"^(?:[A-Za-z]:|\\\\|\.{1,2})\\", word)):
        return word.replace("\\", "/")
    return word


def _is_switch(a: str) -> bool:
    return bool(re.match(r"^/{1,2}[A-Za-z?-][\w-]{0,12}(?::\S*)?$", a))


def _installer(raw: str) -> bool:
    """x.msi, setup.exe, Git-2.4-setup.exe: running it installs software."""
    n = raw.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return n.endswith(_PACKAGE) or n.endswith(".exe") and not {"setup", "installer", "install"}.isdisjoint(re.split(r"[-_. ]", n))


def _split_switches(args: list) -> list:
    """cmd takes `/s/q` as `/s /q`."""
    out = []
    for a in args:
        if re.match(r"^/{1,2}[A-Za-z?-][^/\\]*(?:/[A-Za-z?-][^/\\]{0,3})+$", a):
            out += ["/" + x for x in a.split("/") if x]
        else:
            out.append(a)
    return out


def _quote(word: str) -> str:
    """For bash; a word that only looks like a deleting program ("where { $_ -match 'rm' }") keeps its quotes."""
    q = shlex.quote(word)
    return f"'{word}'" if q == word and (word.lower() in _DELETERS or word.lower() in ("sudo", "format")) else q


def _line(name: str, args: list, lang: str) -> str:
    return " ".join([shlex.quote(name)] + [_quote(_slashes(a, lang)) for a in args])


def _reg(path: str) -> str:
    return shlex.quote("HKEY/" + path.replace("\\", "/"))


# ---------------------------------------------------------------- scripts
_PS_NET = re.compile(r"\bNet\.(?:WebClient|Http|Sockets|WebRequest|FtpWebRequest)\b|\bHttpClient\b|\bWinHttp\b|"
                     r"\bMSXML2\.\w*XMLHTTP|\.Download(?:String|File|Data)\w*\s*\(", re.I)
_PS_SETENV = re.compile(r"::\s*SetEnvironmentVariable\s*\([^)]{0,300}['\"](?:User|Machine)['\"]", re.I)
_PS_STATIC = re.compile(r"(?:::\s*['\"]?Delete\w*['\"]?|\.\s*Delete(?:File|Folder|Directory))\s*\(\s*"
                        r"(?:'([^']*)'|\"([^\"$`]*)\")?", re.I)
_PS_REGKEY = re.compile(r"\.\s*Delete(?:SubKeyTree|SubKey|Value)\s*\(", re.I)
_PS_HIDDEN = re.compile(r"\[scriptblock\]\s*::\s*Create\s*\(|\.\s*InvokeScript\s*\(|\.\s*GetMethod\s*\(", re.I)
_PS_START = re.compile(r"\bProcess\]\s*::\s*Start\s*\(([^()]{0,2000})\)", re.I)
_PS_FILES = r"(?:get-item|get-childitem|gi|gci|ls|dir|get-wmiobject|gwmi|get-ciminstance|gcim)\b|(?:File|Directory)Info\b|\.\s*Get(?:File|Folder|Files|Directories|SpecialFolder)\s*\("
_PS_OBJECT = re.compile(r"(\$[\w:]+|\))(?:\[[^\]\n]{0,40}\])?\s*\.\s*Delete\s*\(\s*(?:\$?(?:true|false|0|1))?\s*\)", re.I)


class _Reader:
    """Turns scripts into forms (out). windows: the rules about the network and settings count for plain bash too."""

    def __init__(self, windows: bool):
        self.windows, self.out = windows, []

    def script(self, text: str, lang: str, before: list, depth: int) -> None:
        """Adds the forms of a script. before: the `cd` lines that already ran where it starts."""
        if depth > _DEPTH:
            self.out.append(UNREAD)
            return
        lx = _Lexer(text, lang)
        lines, cds, changed = list(before), list(before), lang != "bash"
        for s in lx.subs:
            self.script(s, lang, before, depth + 1)
        if lang == "ps":
            lines += self.objects("".join(lx.code), before, depth)
        prev = None
        for s in lx.segs:
            if s.piped and s.stdin is None and prev is not None:
                s.stdin = self.printed(prev)
            got = self.one(s.words, s, lang, cds, depth) if s.words else []
            if got is None:                                         # as written: kept for the folder it changes to
                got = [_line(s.words[0], s.words[1:], lang)]
            elif s.words:
                changed = True
            lines += got
            cds += [x for x in got if x.startswith(_MOVES)]
            prev = s
        if changed:
            self.out.append("\n".join(lines))

    @staticmethod
    def printed(s) -> str | None:
        """The text a command sends into a pipe, when the line spells it out."""
        name = _name(s.words[0]) if s.words else ""
        if name in ("cat", "") and s.stdin is not None and len(s.words) <= 1:
            return s.stdin
        if name in ("echo", "printf", "write-output") or (len(s.words) == 1 and s.words[0].quoted):
            said = " ".join(s.words[1:] if name in ("echo", "printf", "write-output") else s.words)
            return re.sub(r"\\r?\\n|\\r|\\n", "\n", said) if name == "printf" else said
        return None

    def nested(self, text: str, cds: list, depth: int) -> None:
        """A bash script inside the command: judged as it is, and for the Windows shells it starts in turn."""
        if depth > _DEPTH:
            self.out.append(UNREAD)
            return
        from meshpool_harness.core import permrules as PR
        if self.windows:
            if PR.DELETES.search(text) and not any(self.deletes(s) for s in PR._segments(text)):
                text = "\n".join(_line(s.words[0], s.words[1:], "bash") for s in _Lexer(text, "bash").segs if s.words)
            self.out.append("\n".join(cds + [text]))               # (`which rm` names a program and deletes nothing)
        else:                                                       # off Windows only what it deletes
            steps = [s.strip(" (){}") for s in PR._segments(text)]
            keep = [self.deletes(s) for s in steps]
            if any(keep):
                self.out.append("\n".join(cds + [s for s, k in zip(steps, keep) if k or s.startswith(_MOVES)]))
        self.script(text, "bash", cds, depth + 1)

    def deletes(self, step: str) -> bool:
        """The step runs something that deletes, not only names it (`which rm`, `echo rm`)."""
        from meshpool_harness.core import permrules as PR
        if PR.DESTRUCTIVE.search(step):
            return True
        if not PR.DELETES.search(step):
            return False
        for s in _Lexer(step, "bash").segs:
            w, _ = self.strip(list(s.words), "bash")
            n = _name(w[0]) if w else ""
            if n in _DELETERS or n == "xargs" and any(_name(x) in _DELETERS for x in w[1:]) or n == "find" or \
                    _CODE.match(n) or n in _BASHES:
                return True
        return False

    def target(self, word: str, lang: str) -> str:
        """One path a delete names, quoted for bash; UNNAMED when the line does not spell it out."""
        w = _slashes(word.strip('"') if lang == "cmd" else word, lang)      # del ^"a b.md^"
        if not w or "$" in w or "%" in w or "!" in w and lang == "cmd" or w.startswith("~") or \
                (lang == "ps" and w.startswith("@")) or (not self.windows and re.match(r"^[A-Za-z]:", w)):
            return UNNAMED                                          # (a drive cannot be looked up off Windows)
        return "".join(c if c in "*?" else shlex.quote(c) if c in " '\"\\;&|<>(){}[]!#`" else c for c in w)

    # -- one command
    def one(self, words: list, seg, lang: str, cds: list, depth: int) -> list | None:
        """The bash lines one command stands for; [] when it is judged by the script it starts; None as written."""
        if depth > _DEPTH:
            return [UNREAD]
        words, called = self.strip(list(words), lang)
        if not words:
            return [UNREAD] if called and seg.end == "(" else None if lang == "bash" else []    # & ('r'+'i') x
        if lang == "ps" and not called and (re.match(r"[$\[-]|\.(?![\\/.])", words[0]) or
                                            (getattr(words[0], "quoted", False))):
            return [_line("true", words, lang)]                     # a value, not a program; its paths still count
        if lang != "ps" or not called:
            m = _GLUED.match(words[0]) if lang == "cmd" or "/" in words[0] else None
            if m and not (lang != "cmd" and not m.group(2).startswith("/")) and not _EXT.match(m.group(2)):
                words[:1] = [m.group(1)] + _split_switches([m.group(2)])      # del/q x, rd/s/q x, cd..
        raw, args = words[0], [str(a) for a in words[1:]]
        name = _name(raw)
        if (called and "$" in raw or lang == "cmd" and re.search(r"[%!$]", raw) or lang == "ps" and "$" in raw) and name not in ("cmd", "bash"):
            return [UNREAD]                                         # & $x y, %X% y: the program itself is not spelled out
        if lang == "cmd" and re.match(r"^[A-Za-z]:$", raw) or lang == "ps" and re.match(r"^[A-Za-z]:\\?$", raw):
            return ["cd " + UNNAMED]                                # d: goes to the folder that drive was last in
        if name in ("start", "start-process", "saps"):
            return self.start(name, words[1:], seg, lang, cds, depth)
        if name in _BASHES:
            if lang == "cmd" and any(a.startswith("'") for a in args):      # Git's bash reads the quotes cmd leaves in
                args = [str(x) for s in _Lexer(" ".join(args), "bash").segs for x in s.words]
            args = [a for a in args if a != "--"]
            for k, a in enumerate(args[:-1]):
                if re.match(r"^-[a-z]*c$", a):
                    self.nested(args[k + 1], cds, depth)
                    return []
            if seg.stdin is not None:
                self.nested(seg.stdin, cds, depth)
            return None
        if name in ("eval", "trap") and lang == "bash" and args:
            if name == "trap" and not self.windows:                 # its own scratch, almost always: trap 'rm -f "$tmp"' EXIT
                self.script(args[0], "bash", cds, depth + 1)
            else:
                self.nested(" ".join(args) if name == "eval" else args[0], cds, depth)
            return None
        if name == "cmd":
            return self.cmd(words[1:], seg, cds, depth)
        if name in _PWSH:
            return self.pwsh(args, seg, cds, depth)
        if lang == "ps" and name in ("invoke-expression", "iex"):
            code = [re.sub(r"(?i)^-c(?:ommand)?:?", "", a) for a in args]
            code = [a for a in code if a]
            if not code or any("$" in a for a in code) or seg.piped and not code:
                return [UNREAD]                                     # it runs text nobody can read here
            self.script(" ".join(code), "ps", cds, depth + 1)
            return []
        if _CODE.match(name):
            flag = re.compile(r"^-[A-Za-z]*c$" if name.startswith("py") else r"^-[A-Za-z0-9]*[ep]$|^--eval$")
            code = next((args[k + 1] for k, a in enumerate(args[:-1]) if flag.match(a)), None)
            if code is None and (not args or args[0] == "-" or all(a.startswith("-") for a in args)):
                code = seg.stdin
            got = self.code(code, name, cds, depth) if code else []
            if got:
                self.out.append("\n".join(cds + got))
        if name == "wsl":                                           # another system: its paths are not these
            rest = shlex.join([a for a in args if a not in ("-e", "--exec", "--", "~")])
            rest = re.sub(r"(?<![\w./$])/mnt/([a-z])(?=[/\s'\"]|$)", r"/\1", rest)     # /mnt/c is drive C, as /c is in Git Bash
            rest = re.sub(r"(?<![\w./$])/(?![a-z](?:[/\s'\"]|$))(?=\w)", UNNAMED + "/", rest)
            self.script(rest, "bash", cds, depth + 1)
            self.out.append("\n".join(cds + [rest]))
            return ["sudo wsl"] if args[:1] in (["--unregister"], ["--shutdown"], ["--import"]) else []
        if name == "mshta" and args and re.match(r"(?:java|vb)script:", args[0], re.I):
            return [UNREAD]
        if name == "forfiles":
            for k, a in enumerate(args[:-1]):
                if a.lower() in ("/c", "//c"):
                    self.script(args[k + 1].replace("@", "%"), "cmd", cds, depth + 1)
                    return []
            return None
        if name == "parallel" and lang == "bash":
            args = args[:args.index(":::")] if ":::" in args else args
        if name in ("xargs", "parallel") and lang == "bash":
            return self.xargs(args, seg, cds, depth)
        if name == "find" and lang == "bash":
            got = self.find(args, seg, cds, depth)
            return got if got is not None else self.verb(name, raw, args, seg, lang, cds)
        if name in ("popd", "pop-location"):
            return ["popd"] if lang != "bash" else None
        if name in _CD | _PUSH and (lang != "bash" or name not in ("cd", "pushd")):
            to = [a for a in args if not a.startswith("-") and not (lang == "cmd" and _is_switch(a))]
            if to and _REG_PATH.match(to[0]):
                return ["cd " + _reg(to[0])]
            go = "pushd " if name in _PUSH else "cd "
            return [go + self.target(to[0], lang)] if to else [go.strip()] if name in _PUSH else []
        return self.verb(name, raw, args, seg, lang, cds)

    def strip(self, w: list, lang: str) -> tuple:
        """(words from the program on, was it called with & or . in PowerShell)."""
        called = False
        for _ in range(200):                                        # more prefixes than anyone writes: it asks
            if not w:
                break
            n = _name(w[0])
            if lang == "ps":
                if "--%" in w:                                      # "the rest as it is"
                    w = [x for x in w if x != "--%"]
                    continue
                if w[0] in ("&", "."):
                    called = True
                    w = w[1:]
                    continue
                if len(w) > 1 and w[1].startswith("$") and re.match(r"^\[[\w.\[\]]+\]$", w[0]):     # [string] $x = ...
                    w = w[1:]
                    continue
                eq = next((k for k, x in enumerate(w[:8]) if not x.startswith("$")), 0)
                if eq > 1 and w[eq] == "=":                          # $a,$b = ri y
                    w = w[eq + 1:]
                    continue
                m = re.match(r"^\$[\w:.{}]+\s*[-+*/]?=(.*)$", w[0], re.S)
                if len(w) > 1 and w[0].startswith(("$", "[")) and re.match(r"^[-+*/]?=", w[1]):     # $x = ri y
                    w = ([_Word(w[1].split("=", 1)[1])] if w[1].split("=", 1)[1] else []) + w[2:]
                    continue
                if m and not getattr(w[0], "quoted", False):                                      # $x=ri y
                    w = ([_Word(m.group(1))] if m.group(1) else []) + w[1:]
                    continue
            if lang == "bash" and re.match(r"^[A-Za-z_]\w*\+?=", w[0]) and not getattr(w[0], "quoted", False):
                w = w[1:]
            elif w[0].lower() in _KEYWORDS[lang]:
                w = w[1:]
            elif lang == "bash" and w[0] == "function":
                w = w[2:]
            elif lang == "cmd" and n == "if":
                w = self.after_if(w[1:])
            elif lang == "cmd" and w[0].startswith("'") and w[-1].endswith("'"):    # for /f %i in ('command') do
                w = [_Word(w[0][1:])] + w[1:-1] + [_Word(w[-1][:-1])] if len(w) > 1 else [_Word(w[0].strip("'"))]
            elif lang != "cmd" and n in _WRAP:
                value, w = _WRAP[n], w[1:]
                while w and (w[0].startswith("-") or n == "env" and re.match(r"^\w+=", w[0])):
                    o, w = w[0], w[1:]
                    if len(o) == 2 and o[1] in value and w and not (n == "env" and o == "-S"):
                        w = w[1:]
                if n == "timeout" and w and re.match(r"^[\d.]+[smhd]?$", w[0]):
                    w = w[1:]
            else:
                break
        else:
            return [_Word(UNNAMED)], True
        return w, called

    @staticmethod
    def after_if(w: list) -> list:
        """What an `if` of cmd runs: if [/i] [not] exist X, defined X, errorlevel N, A==B, A equ B."""
        while w and w[0].lower() in ("/i", "not"):
            w = w[1:]
        if w and w[0].lower() in ("exist", "defined", "errorlevel", "cmdextversion"):
            return w[2:]
        if len(w) > 1 and w[1].lower() in ("equ", "neq", "lss", "leq", "gtr", "geq"):
            return w[3:]
        return w[2:]                                                # "=" already split A==B into two words

    def start(self, name: str, words: list, seg, lang: str, cds: list, depth: int) -> list | None:
        """`start "title" /wait prog args` and Start-Process prog -ArgumentList a,b: what they start."""
        prog, args, up, cds = None, [], False, list(cds)
        if name == "start" and lang != "ps":
            w = list(words)
            if w and getattr(w[0], "quoted", False) and (not w[0] or len(w) > 1 and not _is_switch(w[1][:3])
                                                         or len(w) > 1 and re.match(r"^/{1,2}\w", w[1])):
                w = w[1:]                                           # the title of the window
            while w and re.match(r"^/{1,2}[A-Za-z]", w[0]):
                o, w = w[0].lstrip("/").lower(), w[1:]
                if o in ("d", "node", "affinity", "machine") and w:
                    if o == "d":
                        cds.append("cd " + self.target(w[0], lang))
                    w = w[1:]
            if not w:
                return None
            prog, args = w[0], w[1:]
        else:
            k, w = 0, list(words)
            while k < len(w):
                m = re.match(r"^-([A-Za-z]+):?$", w[k])
                o = m.group(1).lower() if m and not getattr(w[k], "quoted", False) else ""
                if not o:
                    prog, args = (w[k], args) if prog is None else (prog, args + [w[k]])
                elif "verb".startswith(o) and k + 1 < len(w):
                    up, k = up or w[k + 1].lower() == "runas", k + 1
                elif "filepath".startswith(o) and k + 1 < len(w):
                    prog, k = w[k + 1], k + 1
                elif "workingdirectory".startswith(o) and o[0] == "w" and len(o) > 1 and o[1] == "o" and k + 1 < len(w):
                    cds.append("cd " + self.target(w[k + 1], lang))
                    k += 1
                elif o.startswith(("windows", "redirect", "cred")) and k + 1 < len(w):
                    k += 1
                k += 1                                              # -ArgumentList: its words follow
            if prog is None:
                return [UNREAD] if seg.piped or seg.end == "(" else None
            args = [_Word(a) for a in args]
            if _name(prog) != "cmd":
                args = [_Word(x) for a in args for x in a.split()]  # "-rf data" is two arguments
        lines = ["sudo " + _line(name, [str(x) for x in words], lang)] if up else []
        if "$" in prog and _name(prog) not in ("cmd", "bash"):
            return lines + [UNREAD]
        prog = _Word(prog)
        inner = self.one([_Word("&"), prog] + args if lang == "ps" else [prog] + args,
                         _Seg([], False, None, False, ""), lang, cds, depth + 1)
        new = [c for c in cds if c.startswith("cd ")][-1:] if inner and any("rm" in x for x in inner) else []
        if inner is None:
            return (lines + [_line(str(prog), args, lang)]) if lines or lang != "bash" else None
        return lines + new + inner

    def cmd(self, words: list, seg, cds: list, depth: int) -> list | None:
        """cmd [/d /s /v:on] /c LINE. Git Bash wants //c; `/cdel x` works too."""
        for k, a in enumerate(words):
            m = re.match(r"^(?:/{1,2}[a-bd-jl-qs-zA-BD-JL-QS-Z](?::\w+)?)*/{1,2}([ckCKrR])(.*)$", a, re.S)
            if m:
                rest = ([m.group(2)] if m.group(2) else []) + [str(x) for x in words[k + 1:]]
                if len(rest) == 1 and _VARIABLE.match(rest[0]):     # cmd /c "$LINE"
                    return [UNREAD]
                line = rest[0] if len(rest) == 1 else " ".join(f'"{x}"' if re.search(r"\s", x) or not x else x for x in rest)
                self.script(line, "cmd", cds, depth + 1)
                return []
            if not a.startswith("/"):
                break
        if seg.stdin is not None:                                   # echo del x | cmd, cmd <<EOF
            self.script(seg.stdin, "cmd", cds, depth + 1)
            return [UNREAD] if UNNAMED in seg.stdin or "$" in seg.stdin else []
        return [UNREAD] if seg.piped or seg.infile else None

    def pwsh(self, args: list, seg, cds: list, depth: int) -> list | None:
        """powershell and pwsh: -Command, -EncodedCommand (any short form), or the command as plain words."""
        k, piped = 0, False
        while k < len(args):
            a = args[k]
            m = re.match(r"^(?:--?|/|[\u2013\u2014\u2015])([A-Za-z]+)(?::(.*))?$", a, re.S)
            if a == "-":
                piped = True
                break
            if not m:
                if re.search(r"\.ps1$", a, re.I):
                    return None                                     # a script file, like `python x.py`
                self.script(" ".join(args[k:]), "ps", cds, depth + 1)
                return []
            o, rest = m.group(1).lower(), ([m.group(2)] if m.group(2) else []) + args[k + 1:]
            if o == "ec" or "encodedcommand".startswith(o):
                code = _decode(rest[0] if rest else "")
                if code is None:
                    return [UNREAD]
                self.script(code, "ps", cds, depth + 1)
                return []
            if "command".startswith(o) or o in ("commandwithargs", "cwa"):
                if rest == ["-"] or not rest:
                    piped = True
                    break
                if len(rest) == 1 and _VARIABLE.match(rest[0]):     # powershell -c "$LINE"
                    return [UNREAD]
                self.script(" ".join(rest).replace('\\"', '"'), "ps", cds, depth + 1)
                return []
            if "file".startswith(o):
                if rest[:1] != ["-"]:
                    return None
                piped = True
                break
            k += 1 if m.group(2) else 2 if o in ("ep", "wd", "wo") or any(v.startswith(o) for v in _PS_VALUED) else 1
        if seg.stdin is not None:
            self.script(seg.stdin, "ps", cds, depth + 1)
            return []
        return [UNREAD] if piped or seg.piped or seg.infile else None

    def xargs(self, args: list, seg, cds: list, depth: int) -> list | None:
        k, mark = 0, ""
        while k < len(args) and args[k].startswith("-"):
            o = args[k]
            k += 1
            if o.startswith(("-I", "-i", "-J")) or o.startswith("--replace"):
                mark = o.split("=", 1)[1] if "=" in o else o[2:] if not o.startswith("--") else ""
                if not mark and o in ("-I", "-J") and k < len(args):
                    mark, k = args[k], k + 1
                mark = mark or "{}"
            elif o in ("-n", "-P", "-L", "-s", "-d", "-a", "-E", "--max-args", "--max-procs", "--arg-file", "--delimiter"):
                k += 1
        w = args[k:]
        if not w or w[0] == "rm":                                   # the rules read a plain `xargs rm` themselves
            return None
        mark = mark or ("{}" if any("{}" in x for x in w) else "")
        w = [x.replace(mark, UNNAMED) for x in w] if mark else w + [UNNAMED]
        return self.one([_Word(x) for x in w], _Seg([], False, None, False, ""), "bash", cds, depth + 1)

    def find(self, args: list, seg, cds: list, depth: int) -> list | None:
        got, any_ = [], False
        for k, a in enumerate(args[:-1]):
            if a in ("-exec", "-execdir", "-ok", "-okdir") and args[k + 1] != "rm":
                w = []
                for x in args[k + 1:]:
                    if x in (";", "+"):
                        break
                    w.append(_Word(x.replace("{}", UNNAMED)))
                r = self.one(w, _Seg([], False, None, False, ""), "bash", cds, depth + 1) if w else None
                if r is not None:
                    any_, got = True, got + r
        return got if any_ else None

    # -- what a program does
    def verb(self, name: str, raw: str, args: list, seg, lang: str, cds: list) -> list | None:
        """One program: a delete, a disk, a system setting, the network, an install, or the same under its bash name."""
        low = [re.sub(r"^//", "/", a.lower()) for a in args]
        fed = seg.piped and lang == "ps"
        if lang == "ps" and name in _DEL_PS or name == "remove-item":
            return self.remove_item(args, [a.lower() for a in args], fed, lang, cds)
        if name in _DEL_CMD | _RD_CMD and (lang == "cmd" or name in ("del", "erase", "rd") or any(_is_switch(a) for a in args)):
            if lang == "cmd":                                       # del notes.md/q
                args = [x for a in args for x in (re.split(r"(?=(?:/[A-Za-z](?::\w+)?)+$)", a, maxsplit=1) if a[:1] != "/" else [a]) if x]
            args = _split_switches(args)
            paths = [a for a in args if not _is_switch(a)]
            deep = any(a.lstrip("/").lower() == "s" and a.startswith("/") for a in args)
            if not paths:
                return ["rm " + UNNAMED] if args else None
            return [("rm -r " if deep else "rmdir " if name in _RD_CMD else "rm ") + self.target(p, lang) for p in paths]
        if lang == "ps" and name in ("%", "foreach", "foreach-object") and any(re.match(r"^delete\w*$", a) for a in low):
            return [UNREAD]                                         # gci | % Delete
        if lang == "ps" and name in ("set-alias", "sal", "new-alias", "nal") and \
                any(a in _DEL_PS | {"iex", "invoke-expression", "cmd", "powershell"} for a in low):
            return [UNREAD]                                         # another name for a delete
        if name == "clear-content" or lang == "ps" and name == "clc":
            return ["truncate -s 0 " + self.target(p, lang) for p in args if not p.startswith("-")] or ["truncate " + UNNAMED]
        if name == "remove-itemproperty" or lang == "ps" and name == "rp" or name == "reg" and low[:1] == ["delete"]:
            return ["shred " + _reg(next((a for a in args if _REG_PATH.match(a)), ""))]
        if name == "clear-recyclebin":
            return ["shred RecycleBin"]
        if name == "robocopy" and any(a in ("/mir", "/purge") for a in low):
            paths = [a for a in args if not a.startswith("/")]
            return ["rm -r " + (self.target(paths[1], lang) if len(paths) > 1 else UNNAMED)]    # what is not in the source goes
        if name in _DISK or name == "format" and any(re.match(r"^[a-z]:[\\/]?$", a) for a in low) or \
                name == "cipher" and any(a.startswith("/w") for a in low) or \
                name in ("vssadmin", "wbadmin") and "delete" in low or name == "wmic" and "shadowcopy" in low and "delete" in low:
            return ["mkfs " + _line(name, args, lang)]
        if name == "wmic" and "create" in low and args and " " in args[-1]:
            self.script(args[-1], "cmd", cds, 1)
        if name == "wmic" and "datafile" in low and "delete" in low:
            return [UNREAD]
        if (name in ("set-itemproperty", "new-itemproperty", "new-item", "set-item", "rename-itemproperty") or
                lang == "ps" and name in ("sp", "ni", "si")) and any(_REG_PATH.match(a) for a in args):
            return ["sudo " + _line(name, args, lang)]
        when = _SYSTEM_WHEN.get(name)
        if name in _SYSTEM or raw.lower().endswith(".reg") or when and any(re.fullmatch(when, a) for a in low) and \
                not (name in ("net", "reg") and len(args) < 2) or name == "setx" and len(args) > 1 or \
                lang == "ps" and name in ("stop-process", "spps", "kill") and any(a.startswith(("-n", "-inputo")) for a in low):
            return ["sudo " + _line(name, args, lang)]
        if name in _NET - {"iwr", "irm"} or lang == "ps" and name in ("curl", "wget", "iwr", "irm") or \
                name == "certutil" and any("urlcache" in a or "ping" in a for a in low):
            return [_line("curl", args, lang)]
        if name in _INSTALL or _installer(raw) and (self.windows or not raw.lower().endswith(".exe") or
                                                    any(a.startswith("/") for a in args)) or name == "scoop" and low[:1] in (["install"], ["update"]):
            return [_line("winget", ["install"] + args, lang)]
        if name == "py" and args[:2] == ["-m", "pip"] or args[:1] == ["-mpip"] and (name == "py" or self.windows or _EXT.search(raw)):
            return [_line("python3", ["-m", "pip"] + [a for a in args if a not in ("-mpip", "-m", "pip")], lang)]
        plain = _versionless(name) if self.windows or _EXT.search(raw) else name
        if lang != "bash" or _EXT.search(raw) or plain != name or \
                raw != name and name in (_KNOWN if self.windows else _DELETERS):
            return [_line(plain, args, lang)]
        return None

    def remove_item(self, args: list, low: list, fed: bool, lang: str, cds: list) -> list:
        if "-whatif" in low:
            return []
        paths, k = [], 0
        while k < len(args):
            a = low[k]
            if a.startswith("-") and len(a) > 1:
                if re.match(r"^-(?:fi|i|ex|ea|e|cr|st|er|ev|warninga)", a) and ":" not in a and k + 1 < len(args):
                    k += 1                                          # -Filter x, -Include x, -Exclude x, -ErrorAction x
            else:
                paths.append(args[k])
            k += 1
        deep = any(re.match(r"^-r(?:e\w*|f)?(?::\$true)?$", a) for a in low)
        if not paths:
            return [UNREAD]
        out, in_reg = [], bool(cds) and re.match(r"^cd '?HK", cds[-1])
        for p in paths:
            if _REG_PATH.match(p) or in_reg and not re.match(r"^[A-Za-z]:|^[\\/]", p):
                out.append("shred " + _reg(p))
            elif not _PS_ENV_DRIVE.match(p):
                out.append(("rm -r " if deep or fed else "rm ") + self.target(p, lang))
        return out

    def objects(self, code: str, cds: list, depth: int) -> list:
        """What a PowerShell script deletes, fetches or runs through .NET and COM objects."""
        out = []
        for m in _PS_STATIC.finditer(code):
            lit = m.group(1) if m.group(1) is not None else m.group(2)
            out.append("rm -r " + (self.target(lit, "ps") if lit else UNNAMED))
        if _PS_REGKEY.search(code):
            out.append("shred " + _reg(""))
        if _PS_HIDDEN.search(code):
            out.append(UNREAD)
        seen: set = set()
        for k, m in enumerate(_PS_OBJECT.finditer(code)):
            if m.group(1) in seen:
                continue
            if m.group(1) != ")":
                seen.add(m.group(1))
            if k > 200 or self.is_file(code, m):
                out.append(UNREAD)
                break
        for m in _PS_START.finditer(code):
            self.script("Start-Process " + m.group(1), "ps", cds, depth + 1)
        if _PS_NET.search(code):
            out.append("curl")
        if _PS_SETENV.search(code):
            out.append("sudo setx")
        return out

    @staticmethod
    def is_file(code: str, m) -> bool:
        """X.Delete(): X is a file or folder, or cannot be told from one. A row, sheet or list item of an Office document
        (`$w.Sheets(1).Rows(3).Delete()`) is not."""
        who = m.group(1)
        if who == ")":
            i, depth = m.start(), 0
            low = max(0, i - 2000)
            while i >= low:
                depth += (code[i] == ")") - (code[i] == "(")
                if not depth:
                    break
                i -= 1
            if re.search(r"(?:File|Directory)Info\]\s*::\s*new\s*$", code[max(0, i - 60):i], re.I):
                return True
            if re.search(r"\.\s*Get(?:File|Folder|SpecialFolder)\s*$", code[max(0, i - 40):i], re.I):
                return True                                         # $fs.GetFile("x"): Scripting.FileSystemObject
            if re.search(r"[\w)]$", code[max(0, i - 1):i]) and not re.search(r"\b(?:in|if)$", code[max(0, i - 3):i]):
                return False                                        # .Rows(3): what a method gave back
            return bool(re.search(_PS_FILES, code[max(0, i):m.start()], re.I)) or "New-Object" not in code[max(0, i):m.start()]
        if who.lower() in ("$_", "$psitem"):
            return True
        for _ in range(6):                                          # foreach ($f in $files), where $files = gci
            made = re.search(re.escape(who) + r"\b\s*(?:=|\bin\b)([^;\n]*)", code, re.I)
            if made is None or re.search(_PS_FILES, made.group(1), re.I):
                return True
            other = re.match(r"\s*(?:@?\()?\s*(\$[\w:]+)(?!\s*\.)(?![\w:])", made.group(1))
            if other is None or other.group(1).lower() == who.lower():
                return False
            who = other.group(1)
        return True

    # -- programs written in the line itself
    def code(self, text: str, name: str, cds: list, depth: int) -> list:
        """Shell commands and registry deletes in code given to python, node, perl or ruby on the line."""
        got: list = []
        if name.startswith("py"):
            try:
                runs, reg = _python_runs(text)
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                runs, reg = _loose_runs(text), False
            if reg:
                got.append("shred " + _reg(""))
        else:
            runs = _loose_runs(text)
        for r in runs:
            if re.match(r"\s*@?(?:del|erase|rd|rmdir|if|for|call|start)\b", r, re.I):
                self.script(r, "cmd", cds, depth + 1)               # shell=True is cmd on Windows
            else:
                self.nested(r, cds, depth + 1)
        return got


# a whole command line in one variable; PowerShell's own ($PSVersionTable, $input) only print something
_VARIABLE = re.compile(r"^\$\{?(?!(?:ps\w+|input|host|home|pwd|profile|args|true|false|null|pid|error)\b)\w+\}?$", re.I)


def _versionless(name: str) -> str:
    """pip3.12 is pip, python3.12 is python3."""
    return re.sub(r"^(pip|python)3?(?:\.\d+)?$", r"\g<1>3", name) if re.match(r"^(?:pip|python)3?\.\d+$", name) else name


_PS_VALUED = ("executionpolicy", "windowstyle", "version", "inputformat", "outputformat", "psconsolefile",
              "configurationname", "configurationfile", "workingdirectory", "settingsfile", "custompipename",
              "encodedarguments")


def _decode(b64: str) -> str | None:
    try:
        raw = base64.b64decode(b64 + "=" * (-len(b64) % 4), validate=True)
        s = raw.decode("utf-16-le").strip("\x00")
    except (binascii.Error, ValueError):
        return None
    return s if s.strip() and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", s) else None


_RUN_FUNCS = {"run", "call", "check_call", "check_output", "Popen", "getoutput", "getstatusoutput"}


def _python_runs(text: str) -> tuple:
    """(the shell commands Python code runs from texts written in it, does it delete a registry key)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")                             # an odd escape in the agent's code is not ours to report
        tree = ast.parse(text)
    mods, funcs = {"subprocess": "subprocess", "os": "os"}, {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name in ("subprocess", "os"):
                    mods[a.asname or a.name] = a.name
        elif isinstance(n, ast.ImportFrom) and n.module in ("subprocess", "os"):
            for a in n.names:
                funcs[a.asname or a.name] = (n.module, a.name)

    def text_of(v) -> str | None:
        if isinstance(v, ast.Constant):
            return v.value if isinstance(v.value, str) else v.value.decode("latin-1") if isinstance(v.value, bytes) else str(v.value)
        if isinstance(v, ast.JoinedStr):
            return "".join(text_of(x) if isinstance(x, ast.Constant) else UNNAMED for x in v.values)
        if isinstance(v, ast.BinOp) and isinstance(v.op, (ast.Add, ast.Mod)):
            a, b = text_of(v.left), text_of(v.right)
            return None if a is None else re.sub(r"%[sr]", lambda m: UNNAMED, a) if isinstance(v.op, ast.Mod) else a + (b or UNNAMED)
        return None
    runs, reg = [], False
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        f = n.func
        if isinstance(f, ast.Attribute):
            if re.match(r"DeleteKey(?:Ex)?$|DeleteValue$", f.attr):
                reg = True
            where = mods.get(f.value.id) if isinstance(f.value, ast.Name) else None
            who = (where, f.attr)
        else:
            who = funcs.get(getattr(f, "id", ""), (None, ""))
        if not (who[0] == "subprocess" and who[1] in _RUN_FUNCS or who[0] == "os" and who[1] in ("system", "popen")):
            continue
        arg = n.args[0] if n.args else next((k.value for k in n.keywords if k.arg in ("args", "cmd", "command")), None)
        if isinstance(arg, (ast.List, ast.Tuple)):
            words = [text_of(x) for x in arg.elts]
            if words and words[0]:
                runs.append(" ".join('"' + UNNAMED + '"' if x is None else shlex.quote(x) if UNNAMED not in x else f'"{x}"'
                                     for x in words))
        elif arg is not None and text_of(arg):
            runs.append(text_of(arg))
    return runs, reg


_LOOSE_RUN = re.compile(r"(?P<text>'{3}[\s\S]*?(?:'{3}|\Z)|\"{3}[\s\S]*?(?:\"{3}|\Z)|'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\")|(?:\bos\.(?:system|popen)|\bsubprocess\.\w+|(?<![\w.])(?:execSync|execFileSync|execFile|spawnSync|spawn)|"
                        r"(?:\)|\bcp|\bchild_?process)\.(?:exec|execSync|execFileSync|execFile|spawnSync|spawn)|"
                        r"(?<![\w.])system)\s*\(?\s*(\\?['\"])((?:(?!\2)[^\n]){0,2000})\2((?:\s*,\s*\[[^\]\n]{0,2000}\])?)", re.I)
_STR = re.compile(r"'([^']*)'|\"([^\"]*)\"")


def _loose_runs(text: str) -> list:
    """The same for node, perl, ruby, and Python that does not parse: a text right after the call."""
    if not re.search(r"child_process|\bsystem\b|\bpopen\b|\bsubprocess\b", text):
        return []
    return [" ".join([m.group(3)] + [shlex.quote(a or b) for a, b in _STR.findall(m.group(4))])
            for m in _LOOSE_RUN.finditer(text) if m.group("text") is None]            # (a text that quotes such a call is only text)
