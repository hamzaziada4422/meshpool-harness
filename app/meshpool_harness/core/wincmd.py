"""What a command line really runs when it goes through a Windows shell or a Windows program name.

The permission rules (permrules.py, dangerous.py, the deny rules) read bash. On Windows the agent's shell is Git Bash
(PowerShell when there is none), and from both of them a delete is also `cmd /c del x`, `powershell -c "ri x -r"`,
`powershell -EncodedCommand ...` or `rm.exe -rf x`: none of those was read as a delete, so they ran without a question.

forms(cmd) turns such a line into the plain bash lines that do the same (`rm -r x`, `curl`, `sudo reg add ...`), one
script per shell it starts. Every rule judges the line as written AND each form, so a form can only add a question,
never take one away. () for an ordinary bash command, which is judged as before.

Words in a form that stand for something else:
- `$UNNAMED`: a target the command does not spell out (a variable, %NAME%, what a pipe passes in, code that could not be
  read). The rules ask about those already.
- `sudo ...`: changes this computer's settings, accounts, services or other people's programs.
- `mkfs ...`: formats or wipes a disk or its backups. `shred HK...`: deletes from the Windows registry.
"""
from __future__ import annotations

import base64
import binascii
import functools
import os
import re
import shlex

UNNAMED = "$UNNAMED"
REGISTRY = re.compile(r"^shred '?HK", re.M)
_EXT = re.compile(r"\.(?:exe|cmd|bat|com)$", re.I)
_DEPTH = 6

_BASHES = {"bash", "sh", "zsh", "dash", "ksh"}
_PWSH = {"powershell", "pwsh"}
_WRAP = {"sudo", "doas", "nohup", "time", "nice", "ionice", "command", "exec", "builtin", "env", "stdbuf", "timeout",
         "xargs", "winpty", "setsid", "then", "do", "else", "call", "if", "!"}
# Programs the rules know by their bare bash name. On Windows (and on a Mac) `RM` and `/usr/bin/rm` are the same file.
_KNOWN = {"rm", "rmdir", "unlink", "shred", "truncate", "srm", "find", "curl", "wget", "git", "ssh", "scp", "sftp",
          "rsync", "dd", "mkfs", "pip", "pip3", "npm", "npx", "winget", "choco", "scoop"}
_DEL_CMD = {"del", "erase"}
_RD_CMD = {"rd", "rmdir"}
_DEL_PS = {"remove-item", "ri", "rm", "rmdir", "del", "erase", "rd"}
_CD = {"cd", "chdir", "pushd", "set-location", "sl", "push-location"}
_NET = {"iwr", "irm", "invoke-webrequest", "invoke-restmethod", "start-bitstransfer", "bitsadmin"}
_INSTALL = {"msiexec", "install-module", "install-package", "install-script", "install-psresource", "add-appxpackage",
            "add-appxprovisionedpackage", "dism", "pnputil", "scoop"}
_DISK = {"diskpart", "format-volume", "clear-disk", "initialize-disk", "remove-partition", "new-partition",
         "resize-partition", "reset-physicaldisk", "set-disk"}
_SYSTEM = {"bcdedit", "takeown", "runas", "setx", "shutdown", "regedit", "regsvr32", "rundll32", "stop-computer",
           "restart-computer", "set-executionpolicy", "new-service", "set-service", "stop-service", "start-service",
           "restart-service", "remove-service", "register-scheduledtask", "unregister-scheduledtask",
           "set-scheduledtask", "add-mppreference", "set-mppreference", "remove-mppreference", "new-localuser",
           "remove-localuser", "set-localuser", "add-localgroupmember", "set-acl", "netsh", "disable-windowsoptionalfeature",
           "enable-windowsoptionalfeature", "set-netfirewallprofile", "new-netfirewallrule"}
# (program, a word among its arguments that changes something): `reg query`, `sc query` and `net view` only look
_SYSTEM_WHEN = {
    "reg": {"add", "import", "restore", "load", "unload", "copy"},
    "schtasks": {"/create", "/delete", "/change", "/run", "/end"},
    "sc": {"create", "delete", "config", "stop", "start", "failure", "sdset", "pause"},
    "net": {"user", "localgroup", "share", "stop", "start", "accounts", "use", "group"},
    "icacls": {"/grant", "/grant:r", "/deny", "/remove", "/reset", "/setowner", "/inheritance:r", "/inheritance:d"},
    "wmic": {"call", "delete", "create", "set"},
    "taskkill": {"/im", "/fi"},                         # by name: the user's own Excel too. /pid is one process
}
_PS_ENV_DRIVE = re.compile(r"^(?:env|variable|function|alias):", re.I)
_REG_PATH = re.compile(r"^(?:registry::)?(hk(?:lm|cu|cr|u|cc|ey_[a-z_]+))(?::|\\|/|$)(.*)", re.I | re.S)
_PS_DELETE = re.compile(r"::\s*Delete\w*\s*\(\s*(?:'([^']*)'|\"([^\"$`]*)\")?|\.Delete\s*\(", re.I)
_PS_NET = re.compile(r"\bNet\.(?:WebClient|Http|Sockets|WebRequest|FtpWebRequest)\b|\bHttpClient\b|\bWinHttp\b|"
                     r"\bMSXML2\.\w*XMLHTTP|\.Download(?:String|File|Data)\w*\s*\(", re.I)
_PS_SETENV = re.compile(r"::\s*SetEnvironmentVariable\s*\([^)]*['\"](?:User|Machine)['\"]", re.I)
_HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n(.*?)(?:\n[ \t]*\2[ \t]*(?=\n|$)|\Z)", re.S)
_HERESTRING = re.compile(r"@(['\"])[ \t]*\n.*?\n\1@", re.S)
_SUBST = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")
_PY_SHELL = re.compile(r"\b(?:os\.(?:system|popen)|subprocess\.\w+|execSync|exec)\(\s*r?(\\?['\"])([^\n]*?)\1\s*[,)]")
_PY_ARGV = re.compile(r"\b(?:subprocess\.\w+|Popen)\(\s*\[([^\]\n]{0,2000})\]")
_PY_STR = re.compile(r"'([^']*)'|\"([^\"]*)\"")


def outer_shell() -> str:
    """The language of the agent's own command lines here: bash, or PowerShell on a Windows computer with no bash."""
    if os.name != "nt":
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
        return _forms(text, outer_shell())
    except Exception as e:  # noqa: BLE001 - a line this cannot read is asked about, never waved through
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "core.wincmd.forms")
        return ("rm -r " + UNNAMED,)


@functools.lru_cache(maxsize=256)                       # one tool call is judged by several rules in a row
def _forms(text: str, shell: str) -> tuple:
    out: list = []
    for m in _PY_SHELL.finditer(text):                              # os.system("del x") in a script
        _nested(m.group(2), "bash", [], out, 1)
    for m in _PY_ARGV.finditer(text):                               # subprocess.run(["cmd", "/c", "del x"])
        _nested(shlex.join(a or b for a, b in _PY_STR.findall(m.group(1))), "bash", [], out, 1)
    _script(text, shell, [], out, 0)
    return tuple(dict.fromkeys(f for f in out if f.strip() and f != text))


# ---------------------------------------------------------------- reading one line in each of the three languages
def _split(text: str, lang: str) -> list:
    """[(words, fed by a pipe?)] of a script. A word keeps nothing of its quoting."""
    esc = {"bash": "\\", "cmd": "^", "ps": "`"}[lang]
    quotes = '"' if lang == "cmd" else "'\""
    ends = {"bash": ";&|\n()", "cmd": "&|\n()", "ps": ";&|\n(){}"}[lang]
    segs, words, cur, has, q, piped, i = [], [], [], False, "", False, 0

    def word():
        nonlocal cur, has
        if has or cur:
            words.append("".join(cur))
        cur, has = [], False
    while i < len(text):
        ch = text[i]
        if q:
            if ch == q:
                if lang == "ps" and text[i + 1:i + 2] == q:          # '' and "" inside a string
                    cur.append(q)
                    i += 2
                    continue
                q = ""
            elif ch == esc and q == '"' and lang != "cmd" and i + 1 < len(text) and \
                    (lang == "ps" or text[i + 1] in '"\\$`\n'):
                cur.append(text[i + 1])
                i += 1
            else:
                cur.append(ch)
        elif ch in quotes:
            q, has = ch, True
        elif ch == esc and i + 1 < len(text):
            if text[i + 1] != "\n":
                cur.append(text[i + 1])
            i += 1
        elif ch in " \t\r":
            word()
        elif ch in ends:
            if ch == "&" and (text[i - 1:i] == ">" or text[i + 1:i + 2] == ">"):     # 2>&1, &>file
                cur.append(ch)
                i += 1
                continue
            word()
            if words:
                segs.append((words, piped))
                words = []
            piped = ch == "|" and text[i + 1:i + 2] != "|" and text[i - 1:i] != "|"
        else:
            cur.append(ch)
        i += 1
    word()
    if words:
        segs.append((words, piped))
    return segs


def _name(word: str) -> str:
    return _EXT.sub("", word.lstrip("@").replace("\\", "/").rsplit("/", 1)[-1]).lower()


def _slashes(word: str, lang: str) -> str:
    """A Windows path with forward slashes, which every Windows program and Python's own path functions read too."""
    if "\\" in word and (lang != "bash" or re.match(r"^(?:[A-Za-z]:|\\\\|\.{1,2})\\", word)):
        return word.replace("\\", "/")
    return word


def _target(word: str, lang: str) -> str:
    """One path a delete names, quoted for bash; UNNAMED when the line does not spell it out."""
    w = _slashes(word, lang)
    if not w or "$" in w or "%" in w or w.startswith("~") or (lang == "ps" and ("`" in w or w.startswith("@"))):
        return UNNAMED
    return "".join(c if c in "*?" else shlex.quote(c) if c in " '\"\\;&|<>(){}[]!#`" else c for c in w)


def _line(name: str, args: list, lang: str) -> str:
    return shlex.join([name] + [_slashes(a, lang) for a in args])


def _is_switch(a: str) -> bool:
    return bool(re.match(r"^/{1,2}[A-Za-z?](?::\S*)?$", a) or re.match(r"^//?[A-Za-z-]{1,12}$", a) and "/" not in a.lstrip("/"))


# ---------------------------------------------------------------- scripts
def _script(text: str, lang: str, before: list, out: list, depth: int) -> None:
    """Adds the forms of a script. before: the `cd` lines that already ran where it starts."""
    if depth > _DEPTH:
        out.append("rm -r " + UNNAMED)
        return
    if lang == "bash":
        def body(m):
            head = _split(text[text.rfind("\n", 0, m.start()) + 1:m.start()], "bash")
            prog = _name(head[-1][0][0]) if head else ""
            if prog in _BASHES:
                _nested(m.group(4), "bash", before, out, depth)
            elif prog == "cmd" or prog in _PWSH:
                _script(m.group(4), "cmd" if prog == "cmd" else "ps", before, out, depth + 1)
            return " " + m.group(3) + "\n"
        text = _HEREDOC.sub(body, text)                             # a file's text is not a command
        for m in _SUBST.finditer(text):
            _script(m.group(1) or m.group(2) or "", "bash", before, out, depth + 1)
    elif lang == "ps":
        text = _HERESTRING.sub("''", text)
        text = re.sub(r"(?m)(?:^|(?<=\s))#.*$", "", text)
    lines, cds, changed = list(before), list(before), lang != "bash"
    if lang == "ps":
        for m in _PS_DELETE.finditer(text):
            lit = m.group(1) if m.group(1) is not None else m.group(2)
            lines.append("rm -r " + (_target(lit, "ps") if lit else UNNAMED))
        if _PS_NET.search(text):
            lines.append("curl")
        if _PS_SETENV.search(text):
            lines.append("sudo setx")
    for words, piped in _split(text, lang):
        got = _one(words, piped, lang, cds, out, depth)
        if got is None:                                             # as written: kept for the folder it changes to
            got = [_line(words[0], words[1:], lang)]
        else:
            changed = True
        lines += got
        cds += [x for x in got if x.startswith("cd ")]
    if changed:
        out.append("\n".join(lines))


def _nested(text: str, lang: str, cds: list, out: list, depth: int) -> None:
    """A bash script inside the command: judged as it is, and for the Windows shells it starts in turn."""
    out.append("\n".join(cds + [text]))
    _script(text, lang, cds, out, depth + 1)


def _one(words: list, piped: bool, lang: str, cds: list, out: list, depth: int) -> list | None:
    """The bash lines one command stands for; [] when it is judged by the script it starts; None as written."""
    fed, i = piped and lang == "ps", 0
    while i < len(words):                                           # sudo -u x, FOO=1, timeout 5, xargs -n1
        n = _name(words[i])
        if re.match(r"^[A-Za-z_]\w*=", words[i]) and lang == "bash":
            i += 1
        elif n in _WRAP or (lang == "ps" and words[i] == "."):
            fed = fed or n == "xargs"
            i += 1
            if n == "if" and lang == "cmd":                         # if exist x del x
                verbs = [k for k in range(i, len(words)) if _name(words[k]) in _DEL_CMD | _RD_CMD | {"cmd", "powershell"}]
                i = verbs[0] if verbs else i
            while i < len(words) and (words[i].startswith("-") or re.match(r"^\d+[smhd]?$", words[i])):
                i += 1
        else:
            break
    if i >= len(words):
        return None
    raw, args = words[i], words[i + 1:]
    name, low = _name(raw), [a.lower() for a in args]
    if name == "start" and lang != "ps" or name in ("start-process", "saps") or (name == "start" and lang == "ps"):
        rest = [a for a in args if a and not a.startswith("-") and not (lang != "ps" and _is_switch(a))]
        inner = _one(rest, False, lang, cds, out, depth + 1) if rest and depth < _DEPTH else None
        up = ["sudo " + _line(name, args, lang)] if any(a == "runas" for a in low) else []
        return up + (inner or []) if (up or inner is not None) else None
    if name in _BASHES:
        for k, a in enumerate(args[:-1]):
            if a.startswith("-") and not a.startswith("--") and a.endswith("c"):
                _nested(args[k + 1], "bash", cds, out, depth)
                return []
        return None
    if name == "cmd":
        return _cmd(args, piped, lang, cds, out, depth)
    if name in _PWSH:
        return _pwsh(name, args, piped, cds, out, depth)
    if name in ("invoke-expression", "iex"):
        if fed or not args or any("$" in a for a in args):
            return ["rm -r " + UNNAMED]                             # it runs text nobody can read here
        _script(" ".join(args), "ps", cds, out, depth + 1)
        return []
    if name == "wsl":                                               # another system: its paths are not these
        rest = shlex.join([a for a in args if a not in ("-e", "--exec", "--", "~")])
        rest = re.sub(r"(?<![\w./$])/mnt/([a-z])(?=[/\s'\"]|$)", r"/\1", rest)     # /mnt/c is drive C, as /c is in Git Bash
        rest = re.sub(r"(?<![\w./$])/(?![a-z](?:[/\s'\"]|$))(?=\w)", UNNAMED + "/", rest)
        _script(rest, "bash", cds, out, depth + 1)
        out.append("\n".join(cds + [rest]))
        return ["sudo wsl"] if low[:1] in (["--unregister"], ["--shutdown"], ["--import"]) else []
    if name == "forfiles":
        for k, a in enumerate(low[:-1]):
            if a in ("/c", "//c"):
                _script(args[k + 1].replace("@", "%"), "cmd", cds, out, depth + 1)
                return []
        return None
    if name == "find" and lang == "bash":
        for k, a in enumerate(args[:-1]):
            if a in ("-exec", "-execdir", "-ok") and _name(args[k + 1]) not in ("rm",):
                return _one([x if x != "{}" else UNNAMED for x in args[k + 1:]], False, lang, cds, out, depth + 1)
    if name in _CD and (lang != "bash" or name not in ("cd", "pushd")):
        to = [a for a in args if not a.startswith("-") and not (lang == "cmd" and _is_switch(a))]
        return ["cd " + _target(to[0], lang)] if to else []
    return _verb(name, raw, args, low, fed, lang)


def _verb(name: str, raw: str, args: list, low: list, fed: bool, lang: str) -> list | None:
    """One program: a delete, a disk, a system setting, the network, an install, or the same under its bash name."""
    if lang == "ps" and name in _DEL_PS or name in ("remove-item", "ri"):
        return _remove_item(args, low, fed, lang)
    if name in _DEL_CMD | _RD_CMD and (lang == "cmd" or name in ("del", "erase", "rd") or any(_is_switch(a) for a in args)):
        paths = [a for a in args if not _is_switch(a)]
        deep = name in _RD_CMD and any(a.lstrip("/") == "s" and a.startswith("/") for a in low) or \
            name in _DEL_CMD and any(a.lstrip("/") == "s" and a.startswith("/") for a in low)
        if not paths:
            return None if not args else ["rm " + UNNAMED]
        return [("rm -r " if deep else "rmdir " if name in _RD_CMD else "rm ") + _target(p, lang) for p in paths]
    if name in ("clear-content", "clc"):
        return ["truncate -s 0 " + _target(p, lang) for p in args if not p.startswith("-")] or ["truncate " + UNNAMED]
    if name in ("remove-itemproperty", "rp") or name == "reg" and low[:1] == ["delete"]:
        return ["shred " + _reg(next((a for a in args if _REG_PATH.match(a)), "HKEY"))]
    if name == "clear-recyclebin":
        return ["shred RecycleBin"]
    if name == "robocopy" and any(a in ("/mir", "/purge", "//mir", "//purge") for a in low):
        paths = [a for a in args if not a.startswith("/")]
        return ["rm -r " + (_target(paths[1], lang) if len(paths) > 1 else UNNAMED)]    # what is not in the source goes
    if name in _DISK or name == "format" and any(re.match(r"^[a-z]:[\\/]?$", a) for a in low) or \
            name == "cipher" and any(re.match(r"^/{1,2}w", a) for a in low) or \
            name in ("vssadmin", "wbadmin") and "delete" in low or name == "wmic" and "shadowcopy" in low and "delete" in low:
        return ["mkfs " + _line(name, args, lang)]
    if name in ("set-itemproperty", "sp", "new-itemproperty", "new-item", "ni", "set-item", "si", "rename-itemproperty") \
            and any(_REG_PATH.match(a) for a in args):
        return ["sudo " + _line(name, args, lang)]
    if name in _SYSTEM and not (name == "netsh" and "show" in low) or \
            name in _SYSTEM_WHEN and any(a in _SYSTEM_WHEN[name] or a.replace("//", "/") in _SYSTEM_WHEN[name] for a in low) \
            and not (name == "net" and len(args) < 2) or name in ("stop-process", "spps", "kill") and lang == "ps" and \
            any(a.startswith(("-n", "-inputo")) for a in low):
        return ["sudo " + _line(name, args, lang)]
    if name in _NET or lang == "ps" and name in ("curl", "wget") or \
            name == "certutil" and any("urlcache" in a or "ping" in a for a in low):
        return [_line("curl", args, lang)]
    if name in _INSTALL:
        return [_line("winget", ["install"] + args, lang)]
    if lang != "bash" or _EXT.search(raw) or (raw != name and name in _KNOWN):
        return [_line(name, args, lang)]
    return None


def _remove_item(args: list, low: list, fed: bool, lang: str) -> list:
    if "-whatif" in low:
        return []
    paths, k = [], 0
    while k < len(args):
        a = low[k]
        if a.startswith("-") and len(a) > 1:
            if re.match(r"^-(?:f(?:i|$)|i|ex|c(?:r|$)|st)", a) and not re.match(r"^-(?:fo|co)", a) and ":" not in a:
                k += 1                                              # -Filter x, -Include x, -Exclude x, -Stream x
        else:
            paths += [p for p in args[k].split(",") if p]
        k += 1
    deep = any(re.match(r"^-r(?:e\w*)?(?::\$true)?$", a) for a in low)
    if not paths:
        return ["rm -r " + UNNAMED]
    out = []
    for p in paths:
        if _REG_PATH.match(p):
            out.append("shred " + _reg(p))
        elif not _PS_ENV_DRIVE.match(p):
            out.append(("rm -r " if deep or fed else "rm ") + _target(p, lang))
    return out


def _reg(path: str) -> str:
    return shlex.quote(path.replace("\\", "/")) if re.match(r"^HK", path) else "HK/" + shlex.quote(path.replace("\\", "/"))


def _cmd(args: list, piped: bool, lang: str, cds: list, out: list, depth: int) -> list | None:
    """cmd [/d /s /v:on] /c LINE. Git Bash wants //c; `/cdel x` works too."""
    for k, a in enumerate(args):
        m = re.match(r"^/{1,2}[ckCKrR](.*)$", a, re.S)
        if m and not (m.group(1) and _is_switch(a) and len(a) > 3 and " " not in a and not args[k + 1:]):
            rest = ([m.group(1)] if m.group(1) else []) + args[k + 1:]
            line = rest[0] if len(rest) == 1 else " ".join(f'"{x}"' if re.search(r"\s", x) or not x else x for x in rest)
            _script(line, "cmd", cds, out, depth + 1)
            return []
    return ["rm -r " + UNNAMED] if piped else None                  # echo del x | cmd


_PS_VALUED = ("executionpolicy", "windowstyle", "version", "inputformat", "outputformat", "psconsolefile",
              "configurationname", "configurationfile", "workingdirectory", "settingsfile", "custompipename",
              "encodedarguments")


def _pwsh(name: str, args: list, piped: bool, cds: list, out: list, depth: int) -> list | None:
    """powershell and pwsh: -Command, -EncodedCommand (any short form), or the command as plain words."""
    k = 0
    while k < len(args):
        a = args[k]
        m = re.match(r"^(?:--?|/|\u2013|\u2014|\u2015)([A-Za-z]+)$", a)
        if a == "-":
            break
        if not m:
            if re.search(r"\.ps1$", a, re.I):
                return None                                         # a script file, like `python x.py`
            _script(" ".join(args[k:]), "ps", cds, out, depth + 1)
            return []
        o = m.group(1).lower()
        if o == "ec" or "encodedcommand".startswith(o):
            code = _decode(args[k + 1] if k + 1 < len(args) else "")
            if code is None:
                return ["rm -r " + UNNAMED]
            _script(code, "ps", cds, out, depth + 1)
            return []
        if "command".startswith(o) or o == "commandwithargs" or o == "cwa":
            _script(" ".join(args[k + 1:]), "ps", cds, out, depth + 1)
            return ["rm -r " + UNNAMED] if args[k + 1:] == ["-"] else []
        if "file".startswith(o):
            return None
        k += 2 if o in ("ep", "wd", "wo") or any(v.startswith(o) for v in _PS_VALUED) else 1
    return ["rm -r " + UNNAMED] if piped else None                  # its script comes through the pipe


def _decode(b64: str) -> str | None:
    try:
        raw = base64.b64decode(b64 + "=" * (-len(b64) % 4), validate=True)
        s = raw.decode("utf-16-le")
    except (binascii.Error, ValueError):
        return None
    return s if s.strip() and s.isprintable() or "\n" in s else None
