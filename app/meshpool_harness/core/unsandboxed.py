"""What a command may do without a question on a computer with no command sandbox (Windows, a Linux without bubblewrap).

Two checks, both used by agent/core.py _permit:

- plain_step(cmd, root, cwd, undo): one zip, tar (create), mv, cp or mkdir that only touches files in the chat's folder,
  overwrites nothing and that Undo can take back. It runs unasked in a folder the user chose. "Zip these files" and
  "rename this file" asked every time there (swarm item T3).
- leaves_folder(cmd, root, cwd), in core/outside.py: a command let through by permrules.sandbox_auto_ok (the chat's own
  folder, or the user's one yes for the folder) names a place outside the folder that it may write to. sandbox_auto_ok
  was written for commands the sandbox confines; here nothing does, so such a command asks.

plain_step reads a command the way both bash and PowerShell would, and says no to anything it does not know: one
command, words that are plain or wholly in quotes, no variables, substitution, redirects or chains, only the options
listed in _OPTIONS. Python is never cleared: what a script does cannot be told from its text (a path or a module name
can be built while it runs), so it asks, and one "always" for the folder covers it for the rest of the chat."""
from __future__ import annotations

import fnmatch
import os
import re
import stat
import unicodedata
from pathlib import Path

from meshpool_harness.core import permrules as PR
from meshpool_harness.core.outside import _windows, leaves_folder  # noqa: F401 - the second check

# Every option a plain step may have. Left out on purpose: whatever deletes (zip -m, tar --remove-files), runs a program
# (zip -TT, tar -I, --checkpoint-action), reads names from a file (zip -@, tar -T), leaves the folder (tar -C, cp -t),
# follows links (cp -L, tar -h) or overwrites (mv -f, tar -r, -u).
_OPTIONS = {"mkdir": re.compile(r"-[pv]+|--parents|--verbose"),
            "mv": re.compile(r"-[nv]+|--no-clobber|--verbose"),
            "cp": re.compile(r"-[rRpavn]+|--recursive|--archive|--no-clobber|--verbose"),
            "zip": re.compile(r"-[rqvjDX0-9]+|--recurse-paths|--quiet|--junk-paths")}
_TAR_CREATE = re.compile(r"-?(?=[vzjJ]*c[vzjJ]*f)[cvzjJ]+f")
_DEVICES = frozenset({"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} |
                     {d + n for d in ("COM", "LPT") for n in "0123456789\u00b9\u00b2\u00b3"})
_SMART = re.compile("[\u2013-\u2015\u2018-\u201f]")       # PowerShell reads these as quotes and dashes


# ---------- the words of one plain command -----------------------------------------------------------------------------
def _words(cmd: str) -> list | None:
    """[(word, quoted)], or None when the shell could read more into the text than its words. A quoted word is quoted
    from end to end: PowerShell and bash join 'a''b' differently."""
    win, out, i = _windows(), [], 0
    if any(unicodedata.category(c) == "Cc" and c != "\t" for c in cmd) or (win and _SMART.search(cmd)):
        return None
    while i < len(cmd):
        ch = cmd[i]
        if ch in " \t":
            i += 1
            continue
        if ch in "'\"":
            j = cmd.find(ch, i + 1)
            w = cmd[i + 1:j]
            if j < 0 or cmd[j + 1:j + 2] not in ("", " ", "\t") or not w or w[0] in "-~" or w.endswith("\\"):
                return None
            if ch == '"' and re.search(r"[$`]|\\[\\\"$`]", w) or win and re.search(r"[\[\]*?]|\\\\", w):
                return None                                    # PowerShell expands wildcards in quotes too
            out.append((w, True))
            i = j + 1
            continue
        j = i
        while j < len(cmd) and cmd[j] not in " \t":
            if not (cmd[j].isalnum() or cmd[j] in "._-/+=:*?" or unicodedata.category(cmd[j])[0] == "M"):
                return None
            j += 1
        out.append((cmd[i:j], False))
        i = j
    return out


# ---------- where a word points ----------------------------------------------------------------------------------------
class _Folder:
    """The chat's folder, and the folder in it the command runs in."""

    def __init__(self, root, cwd):
        from meshpool_harness import checkpoints as CK
        self.ck = CK
        self.root = os.path.realpath(str(root))
        self.given = str(root)
        self.base = os.path.realpath(str(cwd)) if cwd is not None else self.root
        self.rules = CK._ignore_rules(Path(self.root))

    def rel(self, p: str) -> str:
        r = os.path.relpath(p, self.root).replace(os.sep, "/")
        return "" if r == "." else r

    def place(self, word: str) -> str | None:
        """The full path a word names, when it is the folder or a plain name inside it that Undo follows, reached
        through no link; else None."""
        w = word
        if _windows():
            w = w.replace("\\", "/")
            if os.name == "nt" and re.match(r"/(?:cygdrive/)?[A-Za-z]/", w):
                from meshpool_harness.config import find_bash
                w = PR._msys_path(w).replace("\\", "/") if find_bash() else w
        elif "\\" in w:
            return None
        drive = bool(re.match(r"[A-Za-z]:/", w)) and _windows()
        if ":" in (w[2:] if drive else w):
            return None                                        # another drive's own folder, a hidden stream, host:file
        cur = self.base
        if drive or w.startswith("/"):
            for pre in (self.given, self.root):
                pre = pre.replace(os.sep, "/").rstrip("/")
                a, b = (w.lower(), pre.lower()) if _windows() else (w, pre)
                if a == b or a.startswith(b + "/"):
                    w, cur = w[len(pre):], self.root
                    break
            else:
                return None
        for part in w.split("/"):
            if part in ("", "."):
                continue
            cur = os.path.dirname(cur) if part == ".." else os.path.join(cur, part)
            if not self.inside(cur) or os.path.normcase(os.path.realpath(cur)) != os.path.normcase(cur):
                return None                                    # out of the folder, or through a link (or a junction)
        return cur if self.plain(cur) else None

    def inside(self, p: str) -> bool:
        return p == self.root or p.startswith(self.root.rstrip(os.sep) + os.sep)

    def plain(self, p: str) -> bool:
        """No part of the name is hidden (.git, .meshpool, .mcp.json), special on Windows, or left out of Undo."""
        rel = self.rel(p)
        parts = rel.split("/") if rel else []
        for i, n in enumerate(parts, 1):
            if n[0] in ".~" or n[-1] in ". " or re.search(r'[<>:"|?*\\\x00-\x1f\x7f]', n) or \
                    n.split(".")[0].rstrip().upper() in _DEVICES:
                return False
            if n in self.ck.SKIP_DIRS or n in self.ck.SKIP_FILES or \
                    any(self.ck._ignored("/".join(parts[:i]), d, self.rules) for d in (True, False)):
                return False
        return True


def _expand(words: list, f: _Folder) -> list | None:
    """The words with * and ? replaced by the names they match now, as the shell would."""
    out = []
    for w, quoted in words:
        if quoted or not re.search(r"[*?]", w):
            out.append(w)
            continue
        head, sep, pat = w.rpartition("/")
        d = f.place(head or ".") if not re.search(r"[*?]", head) and (head or not sep) else None
        if d is None or not os.path.isdir(d):
            return None
        same = fnmatch.fnmatch if _windows() else fnmatch.fnmatchcase
        hits = [n for n in sorted(os.listdir(d)) if not n.startswith(".") and same(n, pat)]
        if not hits or not head and any(n.startswith("-") for n in hits):
            return None                                        # a file named like an option (-TT ...)
        out += [head + sep + n for n in hits]
    return out


def _is_link(p: str, st) -> bool:
    return stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0) == 0xA0000003        # a junction on Windows


def _files(p: str, moving: bool) -> list | None:
    """Every file at p. None when p holds a link or a special file, or too many files; for a move also an empty folder
    (Undo puts back files) or a file open in Office."""
    try:
        st = os.lstat(p)
        if stat.S_ISREG(st.st_mode):
            return None if moving and PR.office_lock(p) else [p]
        if not stat.S_ISDIR(st.st_mode) or _is_link(p, st):
            return None
        out = []

        def fail(e):
            raise e
        for d, dns, fns in os.walk(p, onerror=fail):
            if moving and not dns and not fns:
                return None
            for n in dns + fns:
                q = os.path.join(d, n)
                st = os.lstat(q)
                if _is_link(q, st) or not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode)):
                    return None
                if moving and n.startswith(("~$", ".~lock.")):
                    return None
            out += [os.path.join(d, n) for n in fns]
            if len(out) > PR._TREE_LIMIT:
                return None
        return out
    except OSError:
        return None


def _shadowed(prog: str, root: str) -> bool:
    """The PATH would find this program in the chat's folder, or in no fixed place: it is not the one it names."""
    for d in (os.environ.get("PATH") or "").split(os.pathsep):
        if not os.path.isabs(d) or PR._inside(d, root):
            if any(os.path.exists(os.path.join(root, d, prog + x)) for x in ("", ".exe", ".cmd", ".bat", ".ps1")):
                return True
    return False


def plain_step(cmd: str, root, cwd=None, undo=None) -> bool:
    """cmd is one zip, tar (create), mv, cp or mkdir inside the folder that overwrites nothing and that `undo` (this
    chat's Checkpoints) can take back. One `cd FOLDER &&` into the folder may come first."""
    if undo is None or getattr(undo, "disabled", "") or not cmd or len(cmd) > 8000:
        return False
    peeled = PR._peel_cd(cmd, root, cwd)
    if peeled:
        cmd, cwd = peeled
    words = _words(cmd)
    if not words or len(words) < 2 or words[0][1]:
        return False
    prog, rest = words[0][0], words[1:]
    if prog not in _OPTIONS and prog != "tar":
        return False
    f = _Folder(root, cwd)
    if not f.inside(f.base) or os.path.realpath(str(undo.root)) != f.root or _shadowed(prog, f.root) or \
            any(os.environ.get(v) for v in ("ZIPOPT", "ZIP", "TAR_OPTIONS")):
        return False
    if prog == "tar":
        if rest[0][1] or not _TAR_CREATE.fullmatch(rest[0][0]):
            return False
        rest = rest[1:]
    else:
        flags = [w for w, _q in rest if w.startswith("-")]
        if not all(_OPTIONS[prog].fullmatch(w) for w in flags):
            return False
        rest = [(w, q) for w, q in rest if not w.startswith("-")]
    made_at = 0 if prog in ("zip", "tar") else -1              # where the new name stands
    if not rest or any(w.startswith("-") for w, _q in rest) or \
            (prog != "mkdir" and (len(rest) < 2 or not rest[made_at][1] and re.search(r"[*?]", rest[made_at][0]))):
        return False
    names = _expand(rest, f)
    places = [f.place(n) for n in names or ()]
    if not places or None in places:
        return False
    if prog == "mkdir":
        new = [p for p in places if not os.path.isdir(p)]
        return not any(os.path.lexists(p) for p in new) and _undo_ready(undo, f, [], 0)
    if prog in ("zip", "tar"):
        out, sources = places[0], places[1:]
        new = [out] + ([out + ".zip"] if prog == "zip" and "." not in os.path.basename(out) else [])   # zip adds it
    else:
        out, sources = places[-1], places[:-1]
        if f.root in sources:
            return False
        if os.path.isdir(out):
            new = [os.path.join(out, os.path.basename(s)) for s in sources]
        elif len(sources) == 1:
            new = [out]
        else:
            return False
        if any(p == s or p.startswith(s + os.sep) for p in new for s in sources):
            return False                                       # a folder into itself
    same = [unicodedata.normalize("NFC", p).casefold() for p in new]
    if out == f.root and prog in ("zip", "tar") or len(set(same)) < len(same) or \
            any(os.path.lexists(p) or not f.plain(p) for p in new):
        return False
    trees = [_files(s, prog == "mv") for s in sources]
    if None in trees:
        return False
    files = [q for t in trees for q in t]
    return _undo_ready(undo, f, files if prog == "mv" else [], {"mv": 0, "cp": len(files)}.get(prog, 1))


def _undo_ready(undo, f: _Folder, moved: list, more: int) -> bool:
    """Undo follows this folder now, still would with `more` files in it, and has a copy of each file that moves. The
    look is the one Undo takes anyway right before the command (Checkpoints.tool), so that one is then quick."""
    seen = undo._scan()
    return seen is not None and len(seen) + more <= f.ck.MAX_FILES and \
        all(f.ck._stored(v := seen.get(f.rel(p))) and undo._has(f.ck._sha(v)) for p in moved)
