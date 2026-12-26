"""Writes that Undo cannot take back: a file outside the chosen folder (by its path, or through a link in the folder), and
a document in it that is too big to keep a copy of. The person is asked before one, in every mode but Bypass permissions.

A Python program is held while it runs (sitecustomize.py): what it writes is known only then, and its text can spell a path
in any way. Where the system has a sandbox for commands (sandbox.py), it holds every program to the folder in the modes that
use it. A plain shell command is read (question), and so is a program in another language, or a Python started without its
environment (-I, -E, -S): one that names or builds such a path is asked about before it runs."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
_OTHER = re.compile(r"(?:node|nodejs|deno|bun|tsx|ts-node|ruby|perl|php|rscript|julia|lua|osascript|pwsh|powershell|java|go)[\d.]*")
_PY_ALONE = re.compile(r"-[a-zA-Z]*[IES][a-zA-Z]*")
_BARE_ENV = re.compile(r"\benv\s+(?:-\S+\s+|\w+=\S*\s+)*(?:-i|-|--ignore-environment)\s|\bunset\b[^;&|\n]*\bPYTHONPATH\b")
_PATH_WORDS = (re.compile(r"\"([^\"\n]{1,300})\""), re.compile(r"'([^'\n]{1,300})'"))     # apart: one stands inside the other
_REMOVERS = ("rm", "unlink", "shred", "truncate", "tee", "trash")
_WRITE_WORD = re.compile(r"write|save|unlink|remove|delete|rename|copy|move|truncate|append|out-file|open", re.I)


def _folders(ws, root) -> list[str]:
    from meshpool_harness.core import permrules as PR, sandbox as SBX
    home = Path.home()
    return [str(p) for p in (*SBX._writable(Path(root)), *PR._temp_roots(), *getattr(ws, "extra_roots", ()),
                             ws.__dict__.get("_scratch_dir") or "", getattr(ws, "run_dir", None) or "", home / "Library", home / "AppData")
            if str(p) and str(p) not in ("/tmp", "/var/tmp")]          # the temp folders are _temp_roots


def env(ws, env: dict, command: str = "") -> dict:
    """Put the hold into the environment of a command the chat's agent runs. Not for one the person said yes to."""
    from meshpool_harness import checkpoints as CK
    from meshpool_harness.core import sandbox as SBX
    mode = ws.get_mode() if getattr(ws, "get_mode", None) else None
    d = ws.__dict__.get("_scratch_dir")
    if mode in (None, "bypass") or not d or getattr(ws, "container", None) or \
            command.strip() in (ws.__dict__.get("asked_cmds") or ()):
        return env
    root = os.path.realpath(str(ws.root))
    conf = {"root": root, "log": os.path.join(d, "held-writes.txt"), "free": _folders(ws, root),
            "allowed": sorted(ws.__dict__.get("may_write") or ()), "documents": sorted(CK.DOCUMENTS),
            "only_documents": mode in ("auto", "skip"), "limit": CK.MAX_BIG, "secret": list(SBX._SECRET_DIRS),
            "unkept": [os.path.join(root, x) for x in sorted(CK.NOT_KEPT.get(root) or ()) if not x.endswith("/")][:2000]}
    path = os.path.join(d, "write-hold.json")
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(conf, f)
    except OSError:
        return env
    env["MESHPOOL_WRITE_HOLD"] = path
    env["PYTHONPATH"] = str(HERE) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return env


def keep_first(command: str, env: dict) -> str:
    """A command that sets PYTHONPATH itself keeps the hold in front of its own folders (bash; not in a heredoc)."""
    if not env.get("MESHPOOL_WRITE_HOLD"):
        return command
    head, mark, rest = command.partition("<<")
    return re.sub(r"((?:^|[;&|(\n]|\benv|\bexport)\s*(?:\w+=\S*\s+)*PYTHONPATH=)(?=\S)",
                  lambda m: m.group(1) + "'" + str(HERE) + "'" + os.pathsep, head) + mark + rest


def taken(ws) -> list[tuple[str, str]]:
    """What programs were stopped before since the last look: (outside or undo, full path)."""
    d = ws.__dict__.get("_scratch_dir")
    log = os.path.join(d, "held-writes.txt") if d else ""
    if not log or not os.path.exists(log):
        return []
    try:
        with open(log, encoding="utf-8") as f:
            rows = [tuple(x.split("\t", 1)) for x in f.read().splitlines() if "\t" in x]
        os.remove(log)
    except OSError:
        return []
    return list(dict.fromkeys(rows))


def card(path: str, kind: str, root) -> str:
    n = os.path.basename(path)
    return f"Change {n}, outside the project folder ({path[:120]})?" if kind == "outside" else \
        f"Change {n}? Undo cannot put it back: it keeps no copy of this file."


def _judge(path: Path, root: Path, made, everything: bool) -> str:
    """The card's question when writing over or deleting what is at path loses something for good; "" when it does not."""
    from meshpool_harness import checkpoints as CK
    from meshpool_harness.core import permrules as PR
    try:
        real = Path(os.path.realpath(str(path)))
        if str(real) in made or any(PR._within(real, t, strict=False) for t in PR._temp_roots()) and not PR._within(real, root, strict=False):
            return ""
        outside = not PR._within(real, root, strict=True)
        if real.is_file() and (CK.is_document(real) or everything and outside) and PR.undo_covers(real, root):
            return card(str(real), "outside" if outside else "undo", root)
    except OSError:
        pass
    return ""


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
    elif name in ("rm", "unlink", "shred", "del", "erase", "rmdir", "trash"):
        out, trees = out + plain, trees + plain
    elif name in ("truncate", "tee"):
        out += plain
    elif name in ("sed", "perl") and any(re.match(r"-[a-zA-Z]*i|--in-place", a) for a in args):
        out += plain
    elif name == "find" and ("-delete" in args or "rm" in args):
        trees += plain[:1] or ["."]
    elif name in ("tar", "bsdtar", "unzip", "7z", "ditto"):          # unpacked over what is in that folder
        trees += [args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-C", "-d", "--directory")]
    return out, trees


def question(cmd: str, root, cwd=None, made=(), everything: bool = False, depth: int = 0) -> str:
    """The question a command has to be asked before it runs, "" when it loses nothing that Undo keeps no copy of.
    made: files this chat made. everything: count any file outside the folder, not only documents."""
    from meshpool_harness.core import dangerous as DG, permrules as PR
    r = Path(os.path.realpath(str(root)))
    here = Path(os.path.realpath(str(cwd))) if cwd else r
    made = {os.path.realpath(str(m)) for m in made or ()}
    try:
        steps = PR._steps(PR.commit_message_inert(str(cmd or "")))
    except Exception:  # noqa: BLE001 - a command the splitter cannot read is judged by the other checks
        return ""
    at, names, links, piped = PR._Folders(here), {}, {}, []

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
        if not at.step(w, sep):
            if fed:
                verb = next((i for i, a in enumerate(w) if os.path.basename(a) in _REMOVERS), None)
                w = w if verb is None else [*w[verb:], *piped]
            piped = [t for t in w[1:] if not t.startswith("-")]
            out, trees = _targets(w, redirects)
            if w[0] == "ln" and len(piped) == 2:
                for h in at.now[:1]:
                    if (a := DG._expand(piped[0], h)) and (b := DG._expand(piped[1], h)):
                        links[os.path.normpath(b)] = a
            for h in at.now[:PR._Folders.MANY]:
                for t in dict.fromkeys(out):
                    for p in full(t, h):
                        if why := _judge(p, r, made, everything):
                            return why
                for t in dict.fromkeys(trees):
                    for p in full(t, h):
                        if p.is_dir() and not p.is_symlink():
                            for n, (base, _d, files) in enumerate(os.walk(p)):
                                if n > 2000:
                                    break
                                for f in files:
                                    if why := _judge(Path(base, f), r, made, everything):
                                        return why
                name = os.path.basename(w[0]).lower().removesuffix(".exe")
                if _OTHER.fullmatch(name) or re.match(r"python|pypy", name) and (
                        any(_PY_ALONE.fullmatch(a) for a in w[1:]) or _BARE_ENV.search(cmd)):
                    text = "\n".join([cmd, *(_text(p) for a in w[1:] if not a.startswith("-") for p in full(a, h))])
                    if why := _other_language(text, h, r, made, everything):
                        return why
                if depth < 3 and name in DG._SHELLS:
                    for j, a in enumerate(w[1:], 1):
                        if re.fullmatch(r"-\w*c", a) and j + 1 < len(w):
                            if why := question(w[j + 1], root, h, made, everything, depth + 1):
                                return why
                            break
                        if not a.startswith("-"):
                            for p in full(a, h):
                                if why := question(_text(p), root, h, made, everything, depth + 1):
                                    return why
                            break
        at.separator((")" if ")" in PR._scan(seg)[0] else "") or sep)
    return ""


def _text(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() and p.stat().st_size < 400_000 else ""
    except OSError:
        return ""


def _other_language(text: str, here: Path, root: Path, made, everything: bool) -> str:
    """A program that is not held while it runs, which can write: every path in it is looked at."""
    from meshpool_harness.core import dangerous as DG
    if not _WRITE_WORD.search(text):
        return ""
    for m in (m for q in _PATH_WORDS for m in q.finditer(text)):
        p = DG._expand(m.group(1), here)
        if p and (why := _judge(Path(p), root, made, everything)):
            return why
    return ""
