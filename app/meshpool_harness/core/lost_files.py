"""Files a step would lose for good: one outside the chosen folder (by its path, or through a link in the folder), and one in
it that Undo has no copy of. The person is asked before such a step runs, in every mode but Bypass permissions.

The command, or the program it names, is read beforehand (look). What a program spells in a way that cannot be read here is not
seen, and the card says so. Where the system has a sandbox for commands (sandbox.py), that holds every program to the folder."""
from __future__ import annotations

import os
import re
from pathlib import Path

_OTHER = re.compile(r"(?:node|nodejs|deno|bun|tsx|ts-node|ruby|perl|php|rscript|julia|lua|osascript|pwsh|powershell|java|go)[\d.]*")
_RUNS = ("make", "npm", "npx", "yarn", "pnpm", "just", "task", "cargo", "dotnet", "mvn", "gradle")   # what they start is not read
_PATH_WORDS = (re.compile(r"\"([^\"\n]{1,300})\""), re.compile(r"'([^'\n]{1,300})'"))     # apart: one stands inside the other
_DELETES = ("rm", "unlink", "shred", "del", "erase", "rmdir", "trash", "find")
_REMOVERS = ("rm", "unlink", "shred", "truncate", "tee", "trash")
_CALL = re.compile(r"([\w.$]+)\(\s*$")
_READ_CALL = re.compile(r"(?:^|\.)(?:read[\w.]*|createReadStream|exists\w*|l?stat(?:Sync)?|File\.read|console\.log|print|require)$")
_INTO = re.compile(r"(?:\.(?:save\w*|to_\w+)|\b(?:remove|unlink|truncate|rmtree))\(\s*$|\b(?:copy\w*|move|rename|replace)\([^()\n]*,\s*$")
_REMOVES = re.compile(r"\b(?:remove|unlink\w*|rmtree|os\.rename|os\.replace|shutil\.move)\(\s*$")
_NAMED = re.compile(r"([A-Za-z_]\w*)\s*=\s*(?:[\w.]*\b(?:expanduser|expandvars|abspath|realpath|Path|str)\(\s*)*$")
_LOOPED = re.compile(r"\bfor\s+(\w+)\s+in\s+[\[(][^\])\n]*$")
_WRITE_MODE = re.compile(r"\s*,\s*(?:mode\s*=\s*)?['\"][rbt]*[wax+]")
_WRITE_WORD = re.compile(r"write|save|unlink|remove|delete|rename|copy|move|truncate|append|out-file|open", re.I)


def inside(path, root) -> bool:
    from meshpool_harness.core import permrules as PR
    return PR._within(Path(os.path.realpath(str(path))), Path(os.path.realpath(str(root))), strict=True)


class Card(str):
    """The question about files, all of them by name, and what a yes to it covers for the rest of the chat, and nothing else:
    (path, write or delete) of each."""
    about: tuple = ()


def _names(paths: list) -> str:
    n = list(dict.fromkeys(os.path.basename(p) for p in paths))
    return ", ".join(n[:-1]) + " and " + n[-1] if n[1:] else n[0]


def card(files: dict, unseen: bool = False) -> str:
    """files: {(path, write or delete): why Undo cannot help, "" for a file outside the folder}."""
    rows: dict = {}
    for (path, op), why in files.items():
        rows.setdefault((op, why), []).append(path)
    said = []
    for (op, why), paths in rows.items():
        verb = "Delete" if op == "delete" else "Change"
        where = list(dict.fromkeys(paths if len(paths) == 1 else map(os.path.dirname, paths)))
        said.append(f"{verb} {_names(paths)}? Undo cannot put {'it' if len(paths) == 1 else 'them'} back: {why}." if why else
                    f"{verb} {_names(paths)}, outside the project folder ({', '.join(w[:120] for w in where[:3])})?")
    q = Card(" ".join([*said, *(["What else the program changes cannot be seen beforehand."] if unseen and said else [])]))
    q.about = tuple(files)
    return q


def allow(ws, files) -> None:
    """The person said yes to these files. A yes to a change is no yes to a deletion."""
    may = ws.__dict__.setdefault("may_write", {})
    for path, op in files:
        may[path] = "delete" if may.get(path) == "delete" else op


class Look:
    """Which files a step writes over or deletes with no way back. keep(path) says whether Undo has the file as it is now, and
    makes the copy when it has none yet (checkpoints.keep). made: files this chat made. everything: count any file outside the
    folder, not only documents. may: what the person said yes to already (allow)."""

    def __init__(self, root, keep, made=(), everything: bool = False, may: dict | None = None):
        self.root, self.keep, self.everything, self.may = Path(os.path.realpath(str(root))), keep, everything, may or {}
        self.made = {os.path.realpath(str(m)) for m in made or ()}
        self.files: dict = {}
        self.unseen = False                      # a program runs, and its text need not show all it writes

    def card(self) -> str:
        return card(self.files, self.unseen) if self.files else ""

    def judge(self, path, op: str = "write") -> bool:
        from meshpool_harness import checkpoints as CK
        from meshpool_harness.core import permrules as PR
        try:
            real = Path(os.path.realpath(str(path)))
            p = str(real)
            if not real.is_file() or p in self.made or self.may.get(p) in (op, "delete"):
                return False
            if PR._within(real, self.root, strict=True):
                # what a build or an install made is made again
                tool = any(CK.made_by_tool(d) for d in real.parents if self.root in d.parents)
                why = "" if tool and not CK.is_document(real) else self.keep(real)
            else:
                if any(PR._within(real, t, strict=False) for t in PR._temp_roots()) or not (self.everything or CK.is_document(real)):
                    return False
                why = None
            if why == "":
                return False
            if (p, "delete") not in self.files:
                self.files.pop((p, "write"), None)
                self.files[(p, op)] = why or ""
            return True
        except OSError:
            return False


def _targets(w: list, redirects: list) -> tuple[list, list]:
    """(files a plain command writes over or removes, folders whose files it removes)."""
    name, args = os.path.basename(w[0]).lower().removesuffix(".exe"), w[1:]
    plain = [a for a in args if not a.startswith("-")]
    out, trees = list(redirects), []
    for i, a in enumerate(args[:-1]):
        if a in ("-o", "--output", "-O") and name not in ("grep", "ls", "ps"):
            out.append(args[i + 1])
    out += [a.split("=", 1)[1] for a in args if a.startswith(("--output=", "of="))]
    if name in ("cp", "mv", "install", "ln", "rsync", "copy", "move") and len(plain) > 1:
        out += [plain[-1], *(os.path.join(plain[-1], os.path.basename(p)) for p in plain[:-1])]
        trees += plain[:-1] if name in ("mv", "move") else []
    elif name in _DELETES[:-1]:
        out, trees = out + plain, trees + plain
    elif name in ("truncate", "tee"):
        out += plain
    elif name in ("sed", "perl") and any(re.match(r"-[a-zA-Z]*i|--in-place", a) for a in args):
        out += plain
    elif name == "find" and ("-delete" in args or "rm" in args):
        trees += plain[:1] or ["."]
    elif name in ("tar", "bsdtar", "unzip", "7z", "ditto"):          # unpacked over what is in that folder
        trees += [args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-C", "-d", "--directory")]
    elif args[:1] == ["-m"] and args[1:2] in (["zipfile"], ["tarfile"]) and any(a in ("-e", "--extract") for a in args):
        trees += plain[2:]
    return out, trees


def look(cmd: str, at: Look, cwd=None, depth: int = 0) -> None:
    """Finds the files a command loses for good, before it runs (into at)."""
    from meshpool_harness.core import dangerous as DG, permrules as PR
    here = Path(os.path.realpath(str(cwd))) if cwd else at.root
    try:
        steps = PR._steps(PR.commit_message_inert(str(cmd or "")))
    except Exception:  # noqa: BLE001 - a command the splitter cannot read is judged by the other checks
        return
    now, names, links, piped = PR._Folders(here), {}, {}, []

    def full(word: str, h: Path) -> list:
        m = re.fullmatch(r"\$\{?(\w+)\}?", word)
        if m and isinstance(names.get(m[1]), list):                  # the variable of a loop: each of its files
            return [p for x in names[m[1]] for p in full(x, h)]
        word = re.sub(r"\$\{?(\w+)\}?", lambda m: v if isinstance(v := names.get(m[1]), str) else m[0], word)
        p = DG._expand(word, h)
        if p is None:
            return []
        p = links.get(os.path.normpath(p), p)                        # a link this command makes itself
        if any(c in p for c in "*?["):
            import glob
            return [Path(x) for x in glob.glob(p)[:500]]
        return [Path(p)]
    for seg, sep in steps:
        toks = [t for t in DG._tokens(seg) or [] if t not in ("(", ")", "{", "}")]
        while toks and toks[0] in ("do", "then", "else"):
            toks.pop(0)
        if len(toks) > 3 and toks[0] == "for" and toks[2] == "in":
            names[toks[1]] = toks[3:]
            continue
        while toks and re.match(r"^[A-Za-z_]\w*=", toks[0]):
            k, v = toks.pop(0).split("=", 1)
            names[k] = v
        w, redirects, i = [], [], 0
        while i < len(toks):
            if re.fullmatch(r"&?>{1,2}\|?|>&", toks[i]) and i + 1 < len(toks):
                redirects.append(toks[i + 1])
                i += 2
                continue
            w.append(toks[i])
            i += 1
        fed = w and os.path.basename(w[0]) == "xargs"            # its files are what the step before names
        w = DG._program(w)[0] or [":"]
        if sep.startswith(">"):                                  # the splitter ends a step at its redirect
            after = steps[steps.index((seg, sep)) + 1][0] if steps.index((seg, sep)) + 1 < len(steps) else ""
            redirects += (DG._tokens(after) or [])[:1]
        if not now.step(w, sep):
            if fed:
                verb = next((i for i, a in enumerate(w) if os.path.basename(a) in _REMOVERS), None)
                w = w if verb is None else [*w[verb:], *piped]
            piped = [t for t in w[1:] if not t.startswith("-")]
            out, trees = _targets(w, redirects)
            op = "delete" if os.path.basename(w[0]).lower().removesuffix(".exe") in _DELETES else "write"
            if w[0] == "ln" and len(piped) == 2:
                for h in now.now[:1]:
                    if (a := DG._expand(piped[0], h)) and (b := DG._expand(piped[1], h)):
                        links[os.path.normpath(b)] = a
            for h in now.now[:PR._Folders.MANY]:
                for t in dict.fromkeys(out):
                    for p in full(t, h):
                        at.judge(p, "write" if t in redirects else op)
                for t in dict.fromkeys(trees):
                    for p in full(t, h):
                        if p.is_dir() and not p.is_symlink():
                            for n, (base, _d, files) in enumerate(os.walk(p)):
                                if n > 2000:
                                    break
                                for f in files:
                                    at.judge(Path(base, f), op)
                name = os.path.basename(w[0]).lower().removesuffix(".exe")
                python = bool(re.match(r"i?python|pypy", name))
                if python or _OTHER.fullmatch(name):
                    line = re.sub(r"\$\{?(\w+)\}?", lambda m: v if isinstance(v := names.get(m[1]), str) else m[0], cmd)
                    _program("\n".join([line, *(_text(p) for a in w[1:] if not a.startswith("-") for p in full(a, h))]), h, at, python)
                at.unseen |= python or bool(_OTHER.fullmatch(name)) or name in _RUNS or w[0].startswith("./")
                if depth < 3 and name in DG._SHELLS:
                    for j, a in enumerate(w[1:], 1):
                        if re.fullmatch(r"-\w*c", a) and j + 1 < len(w):
                            look(w[j + 1], at, h, depth + 1)
                            break
                        if not a.startswith("-"):
                            for p in full(a, h):
                                look(_text(p), at, h, depth + 1)
                            break
        now.separator((")" if ")" in PR._scan(seg)[0] else "") or sep)


def _text(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() and p.stat().st_size < 400_000 else ""
    except OSError:
        return ""


def _only_read(text: str, m: re.Match) -> bool:
    """The path at m is handed to a call that reads it, itself or by the one name it is given, and to nothing else."""
    if c := _CALL.search(text[:m.start()]):
        return bool(_READ_CALL.search(c[1]))
    n = re.search(r"([A-Za-z_]\w*)\s*(?:=|<-)\s*$", text[:m.start()])
    uses = [u for u in re.finditer(rf"(?<![\w.$]){n[1]}(?!\w)", text) if u.start() != n.start(1)] if n else []
    return bool(uses) and all((c := _CALL.search(text[:u.start()])) and _READ_CALL.search(c[1]) for u in uses)


def _writes(text: str, m: re.Match, deep: bool = True) -> bool:
    """The path at m plainly goes into a call that writes it, itself or by the one name it is given."""
    before, after = text[:m.start()], text[m.end():m.end() + 60]
    if _INTO.search(before) or _REMOVES.search(before) or re.search(r"\bopen\(\s*$", before) and _WRITE_MODE.match(after):
        return True
    if c := re.search(r"\bPath\(\s*$", before):
        if re.match(r"\s*\)\s*\.\s*(?:write_|unlink|touch|open\(\s*['\"][rb]*[wax+])", after):
            return True
        before = before[:c.start()]
    elif not deep and re.match(r"\s*\.\s*(?:write_|unlink|open\(\s*['\"][rb]*[wax+])", after):
        return True
    n = (_NAMED.search(before) or _LOOPED.search(before)) if deep else None
    return bool(n) and any(_writes(text, u, False) for u in re.finditer(rf"(?<![\w.]){n[1]}(?!\w)", text) if u.start() != n.start(1))


def _joined(text: str) -> str:
    """The text with each path it puts together from plain pieces written as one: os.path.join(os.pardir, 'a'), Path('..') / 'a'."""
    def one(m):
        bits = [re.fullmatch(r"\s*(?:[rR]?(['\"])([^'\"]*)\1|(?:os\.)?(pardir|curdir))\s*", x) for x in m[1].split(",")]
        return repr("/".join(b[2] if b[1] else {"pardir": "..", "curdir": "."}[b[3]] for b in bits)) if all(bits) else m[0]
    text = re.sub(r"\b(?:os\.)?path\.join\(([^()\n]*)\)", one, text)
    was = ""
    while was != text:
        was, text = text, re.sub(r"\bPath\(\s*(['\"])([^'\"\n]*)\1\s*\)\s*/\s*(['\"])([^'\"\n]*)\3", r"Path('\2/\4')", text)
    return text


def _program(text: str, here: Path, at: Look, python: bool) -> None:
    """The files a program writes, by the paths in its text. Python: what it plainly writes. Another language: every path that it
    does not only read, for its calls are not known as well."""
    from meshpool_harness.core import dangerous as DG
    if not _WRITE_WORD.search(text):
        return
    text = _joined(text) if python else text
    for m in (m for q in _PATH_WORDS for m in q.finditer(text)):
        p = DG._expand(m.group(1), here)
        if p and os.path.isfile(p) and (_writes(text, m) if python else not _only_read(text, m)):
            at.judge(p, "delete" if _REMOVES.search(text[:m.start()]) else "write")
