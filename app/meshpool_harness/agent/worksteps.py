"""What a turn's steps wrote and ran, read back at its end to tell the steps on the way from the results (agent/tidy.py).

Every new file is a result with a card of its own, except what these facts show to be a step on the way (folded):
  - a script that ran and that the reply does not name;
  - data (text, CSV, JSON, XML, logs) that such a script wrote, that the reply does not name, and that a later step read
    or that came in a heap of others like it;
  - an earlier save of a file that a later step read and saved again under a variant of its name.
Never: a document, workbook, deck, PDF, picture, recording, page or any other kind of file; a program that waits for a
person; a file that a kept one uses; part of a program with its own folder or manifest. Folding hides nothing: the files
stay where they are, one click away in a row under the cards. Where the facts leave it open, the file gets its card."""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path
from urllib.parse import unquote

from meshpool_harness.core.filecards import DOCUMENTS, PARTS, folders, new_folder

TOO_MANY = 2000                 # a turn that made more files than this unpacked or converted something: nothing is folded
HEAP = 6                        # this many scripts in one turn is a search for the answer, not a handful of steps
A_SET = 10                      # up to this many numbered files from one script are the parts of something, not a dump

SCRIPT = {".py", ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd", ".js", ".mjs", ".cjs", ".ts", ".vbs", ".bas", ".r",
          ".rb", ".pl", ".php", ".applescript"}
TEXT_DATA = {".csv", ".tsv", ".txt", ".xml"}
MACHINE = {".log", ".npy", ".npz", ".pkl", ".pickle"}      # never written for a person to open
DATA = TEXT_DATA | MACHINE | {".json", ".jsonl"}
STORE = {".db", ".sqlite", ".sqlite3"}                     # what a program keeps its data in: never the result itself
MANIFEST = {"requirements.txt", "package.json", "manifest.json", "pyproject.toml", "setup.py", "makefile", "dockerfile", "go.mod",
            "cargo.toml", "__init__.py"}
_READABLE = SCRIPT | DATA - {".log"} | PARTS | {".md", ".svg", ".ipynb", ".yaml", ".yml", ".webmanifest", ""}

# A program that waits for a person or keeps running: a question, a window, a server, a main loop, options to choose.
_WAITS = re.compile(
    r"\b(?:raw_)?input\(|\bread-host\b|\bprompt\(|\bcreateinterface\(|^\s*read\s+(?:-\w+\s+)*[\"']?\w|\bmainloop\(|\bserve_forever\b|"
    r"\brun_polling\b|\binfinity_polling\b|\.listen\(|\bcreateserver\(|\bapp\.run\(|\bhttp\.server\b|\bwhile (?:true|1):[^\0]{0,2000}?\bsleep\(|"
    r"\b(?:import|from)\s+(?:tkinter|customtkinter|pygame|arcade|turtle|curses|textual|pyqt\d|pyside\d|wx|kivy|streamlit|gradio|dash|"
    r"flask|fastapi|bottle|telegram|telebot|discord|socketserver|schedule|watchdog|argparse|click|typer)\b", re.M)

# The program that runs a script, as people and models write it: python3, /usr/bin/python3, .venv/bin/python,
# "C:\\Program Files\\Python312\\python.exe", "$PYTHON", %PYTHON%, $(which python3).
_NAMES = (r"(?:i?python[\d.]*|pythonw|pypy[\d.]*|py|node|nodejs|bash|sh|zsh|ruby|perl|php|Rscript|deno\s+run|bun(?:\s+run)?|(?:npx\s+)?tsx|"
          r"(?:npx\s+)?ts-node|uv\s+run(?:\s+--with\s+\S+)*(?:\s+python[\d.]*)?|(?:poetry|pipenv)\s+run|powershell|pwsh|cscript|osascript|source)")
_RUNNER = (r"(?:(?:\"[^\"\n]*[/\\]|'[^'\n]*[/\\]|[\"']?(?:[^\s\"'()]*[/\\])?)" + _NAMES + r"(?:\.exe)?[\"')]?|\.|"
           r"[\"']?(?:\$\{?(?:env:)?|%)\w*(?:py|node|bash|shell|interp|exe|runner)\w*(?::?-[^}\s]*)?[}%]?[\"']?)")
# -c and -e run the text after them, -m a module, -n and --check only read the file
_FLAGS = r"(?:\s+-[XW]\s+\S+|\s+-(?!-?(?:c|e|m|n|p|check|eval|print)\b)\S+)*"
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)([\w.]+)\1([^\n]*)\n(.*?)\n\s*\2(?=\s|$|\))", re.S)
_INLINE = re.compile(r"(?:python[\d.]*|node)(?:\.exe)?[\"']?\s+(?:-\S+\s+)*-[ce]\s+(\"(?:[^\"\\]|\\.)*\"|'[^']*')", re.S)
# What only opens a file did not make it: "Presentation('Deck.pptx')", "json.load(open('ops.json'))", "glob('*.csv')".
_QUOTED = r"\s*(?:path\(\s*)?[rbf]{0,2}(?:'[^'\n]*'|\"[^\"\n]*\")\s*\)?\s*"
_READS = re.compile(r"\b(?:presentation|load_workbook|document|pdfreader|fitz\.open|pdfplumber\.open|glob|read_\w+|readfilesync)\(" + _QUOTED +
                    r"|\bopen\(" + _QUOTED + r"(?:,\s*(?:mode\s*=\s*)?['\"]r[bt]?['\"]\s*)?(?:,\s*(?:encoding|newline|errors)\s*=[^)\n]*)?\)"
                    r"|\bpath\(" + _QUOTED + r"\.read_\w+\(")
_LOOP = re.compile(r"\bfor\s+(\w+)\s+in\s+([^;\n]+)")
_PATCHED = re.compile(r"(?m)^\*\*\* (?:Add|Update) File: (.+?)\s*$")
_WRITES = re.compile(r"write|patch|create|edit|append|make|save|build|revise", re.I)
_VARIANT = re.compile(r"(?:\s*\(updated(?:\s+\d+)?\)|[\s_\-]+(?:final|draft|tmp|temp|v?\d+)(?:[\s_\-]*\d+)?)+$", re.I)


@dataclass
class Steps:
    """One turn's final reply, the commands it ran, and the names each of its other tools was given: the ones that write
    files, and the ones that look at them."""
    reply: str = ""
    commands: list[str] = field(default_factory=list)
    wrote: list[str] = field(default_factory=list)
    read: list[str] = field(default_factory=list)


def note(agent, call: dict) -> None:
    """Remember a tool call of this turn. Kept apart from the messages, which a long chat shortens while it works."""
    if "_work_steps" not in agent.__dict__:
        return
    from meshpool_harness.core import permrules as PR
    f = call.get("function") or {}
    name = str(f.get("name") or "").rsplit("__", 1)[-1]
    try:
        args = json.loads(f.get("arguments") or "{}")
        args = args if isinstance(args, dict) else {"input": str(args)}
        cmds = PR.commands_of(str(f.get("name") or ""), args)
    except (ValueError, TypeError):
        return                                             # arguments that are not JSON: the call itself says so
    s = agent._work_steps
    s.commands += cmds
    names = [*_short(args), *(m for v in args.values() if isinstance(v, str) for m in _PATCHED.findall(v))]
    if names and not cmds:
        (s.wrote if _WRITES.search(name) else s.read).append("\n".join(names))


def _short(v):
    """The names in a call's arguments: short values, never the text of a file it writes."""
    if isinstance(v, dict):
        for x in v.values():
            yield from _short(x)
    elif isinstance(v, list):
        for x in v[:200]:
            yield from _short(x)
    elif isinstance(v, str) and 0 < len(v) < 300 and "\n" not in v:
        yield v


def of(agent) -> Steps:
    """What this agent's turn did, with the reply it ended on."""
    s = agent.__dict__.get("_work_steps") or Steps()
    said = getattr(agent, "_last_final", None)
    return Steps(said if isinstance(said, str) else "", list(s.commands), list(s.wrote), list(s.read))


# Where a name begins and ends in running text. A Latin name may touch letters of another script, as Arabic joins "and"
# and "with" to the next word and Chinese has no spaces; an Arabic name may have those joined words before it.
_LATIN = r"A-Za-z0-9_\u00c0-\u024f"
_JOINED = r"(?:(?<![\w-])|(?<=(?<![\w-])[وفبلك])|(?<=(?<![\w-])[وف][بلك])|(?<=(?<![\w-])ال)|(?<=(?<![\w-])[وفبك]ال))"


def says(text: str, name: str, series: bool = False) -> bool:
    """Is this file name in the text, as a name of its own ("a.py" is not in "data.py")? `series`: or one that differs
    only in its numbers."""
    n = name.lower()
    if not n or (not series and n not in text):
        return False
    rx = re.escape(n)
    if series:
        rx = re.sub(r"\d+", r"\\d+", rx)
    start = rf"(?<![{_LATIN}-])" if re.match(rf"[{_LATIN}]", n) else _JOINED
    end = rf"(?![{_LATIN}-]|\.\w)" if re.search(rf"[{_LATIN}]$", n) else r"(?![\w-]|\.\w)"
    return bool(re.search(start + rx + end, text))


def _words(name: str) -> list[str]:
    """The words a file is called by: "bankParser_2.py" is bank, parser."""
    return [w.lower() for w in re.findall(r"[^\W\d_]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", Path(name).stem)) if len(w) > 2]


def _has(text: str, word: str) -> bool:
    return bool(re.search(rf"(?<![^\W\d_]){re.escape(word.rstrip('s'))}(?:e?s)?(?![^\W\d_])", text))


class _Look:
    """The questions the rules ask about one turn's new files."""

    def __init__(self, root: Path, new: list[str], steps: Steps):
        self.root, self.new, self.steps = root, new, steps
        said = re.sub(r"\\([_*()~-])", r"\1", steps.reply)
        self.reply = (said + ("\n" + unquote(said) if "%" in said else "")).lower()       # a link: [the tool](my%20tool.py)
        self.wrote, self.read = "\n".join(steps.wrote).lower(), "\n".join(steps.read).lower()
        self.lines: list[str] = []                         # the commands, without the text they pipe into a file
        self.programs: list[str] = []                      # code run without being saved: python3 - <<PY
        for c in steps.commands:
            for m in _HEREDOC.finditer(c):
                start = c[c.rfind("\n", 0, m.start()) + 1:m.start()]
                if ">" not in start + m.group(3) and re.search(_RUNNER + r"(?:\s|$)", start):
                    self.programs.append(m.group(4).lower())
            self.programs += [m.group(1).lower() for m in _INLINE.finditer(c)]
            bare = re.sub(r"\bcat\s+(\S+)\s*\|\s*(\S*python\S*)\s+-", r"\2 \1", _HEREDOC.sub(lambda m: m.group(3), c))
            bare = re.sub(r"(python[\d.]*)\s+<\s*(?=[\w.\"'/])", r"\1 ", bare)
            for m in re.finditer(r"([^\s'\"]*\*\.\w+)['\"]?[^\n;]*?(?:\bxargs|\s-exec)\b([^\n;{\\]*)", bare):       # find *.py -exec python3 {}
                bare += "".join(f"\n{re.sub(r'-n ?1', '', m.group(2)).strip()} {r}" for r in new if fnmatch(Path(r).name, m.group(1)))
            loops = [(v, self._items(what)) for v, what in _LOOP.findall(bare)]
            for ln in re.split(r"\n|;|&&|\|\|?", bare):
                self.lines += self._unrolled(ln, loops)
        self._texts: dict[str, str] = {}

    def _items(self, what: str) -> list[str]:
        """What a shell loop goes through: "a.py b.py", "s*.py", "{1..8}", "$(seq 1 8)"."""
        m = re.search(r"\{(\d+)\.\.(\d+)\}|\bseq\s+(?:(\d+)\s+)?(\d+)", what)
        if m:
            a, b = int(m.group(1) or m.group(3) or 1), int(m.group(2) or m.group(4))
            span = [str(n) for n in range(a, min(b, a + 500) + 1)]
            return [what.replace(m.group(0), n).strip() for n in span] if m.group(1) else span
        words = [w.strip("\"'") for w in what.split()[:500]]
        return [x for w in words for x in ([r for r in self.new if fnmatch(r, w.removeprefix("./"))] if set(w) & set("*?[") else [w])]

    def _unrolled(self, line: str, loops) -> list[str]:
        """The line once for each turn of the loop it is in."""
        out = [line]
        for var, items in loops:
            rx = re.compile(rf"\$(?:{var}\b|\{{{var}\}})")
            if items and len(out) * len(items) < 5000:
                out = [rx.sub(lambda _m, x=x: x, ln) for ln in out for x in items] if rx.search(line) else out
        return out

    def text(self, rel: str) -> str:
        if rel not in self._texts:
            p, out = self.root / rel, ""
            try:
                if p.suffix.lower() in _READABLE and p.stat().st_size < 2_000_000:
                    out = p.read_text(encoding="utf-8", errors="ignore").lower()
            except OSError:
                pass
            self._texts[rel] = out
        return self._texts[rel]

    def named(self, rel: str) -> bool:
        """Does the reply name it, another of its series ("slide-1.png to slide-9.png"), its kind ("the CSV files", "the
        script") or, for data, the folder it is in?"""
        p = Path(rel)
        ext = p.suffix.lower()
        kind = r"\bscripts?\b|سكر[ي]?بت" if ext in SCRIPT else rf"(?<![\w.]){ext[1:]}s?(?!\w)" if ext in DATA else r"(?!)"
        return (says(self.reply, p.name, series=True) or bool(re.search(kind, self.reply))
                or (ext in SCRIPT and "_" in p.stem and says(self.reply, p.stem))
                or ext not in SCRIPT and any(re.search(rf"(?<![\w/\\-]){re.escape(d.lower())}(?![\w/\\.-]|\.\w)", self.reply) for d in p.parts[:-1]))

    def runs(self, rel: str) -> list[str]:
        """The command lines that ran this script."""
        name = Path(rel).name.lower()
        n = re.escape(name)
        rx = re.compile(r"(?:^|[\s(])(?:" + _RUNNER + _FLAGS + r"\s+[\"']?(?:[^\s\"']*[/\\])?|[\"']?(?:~|\.{1,2})?"
                        r"(?:[/\\][^\s\"']*)?[/\\])" + n + r"(?=[\"'\s)&]|$)", re.I)
        out = [ln for ln in self.lines if name in ln.lower() and rx.search(ln)]
        ran = re.compile(rf"exec\(open\(\s*['\"][^'\"]*{n}|run_path\(\s*['\"][^'\"]*{n}|\bimport\s[^\n;]*\b{re.escape(Path(name).stem)}\b")
        return out + [p for p in self.programs if ran.search(p)]

    def by_hand(self, rel: str) -> bool:
        """Was it written straight from the model's own text: a file tool, or a redirect that runs no program?"""
        n = Path(rel).name.lower()
        rx = re.compile(r"(?:>|\btee\b(?:\s+-a)?)\s*[\"']?(?:[^\s\"']*/)?" + re.escape(n) + r"(?=[\"'\s)]|$)", re.I)
        return says(self.wrote, n) or any(n in ln.lower() and rx.search(ln) and not re.match(r"\s*" + _RUNNER + r"\s", ln) for ln in self.lines)

    def imports(self, user: str, rel: str) -> bool:
        """Does this code load the other script by its bare name ("import helpers")?"""
        stem, text = re.escape(Path(rel).stem.lower()), self.text(user)
        return Path(rel).suffix.lower() in SCRIPT and bool(re.search(
            rf"\b(?:import|from)\s+(?:[\w.]+\.)?{stem}\b|(?:from|import|require\()\s*['\"][^'\"\n]*/{stem}(?:\.\w+)?['\"]", text))

    def uses(self, user: str, rel: str) -> bool:
        """Does this file load or mention the other?"""
        return Path(rel).stem.lower() in self.text(user) and (says(self.text(user), Path(rel).name) or self.imports(user, rel))


def _writes(text: str, name: str) -> str:
    """How this code names a file it writes: "name", as it stands, "ending" (f"{sheet}.csv"), or ""."""
    if says(text, name):
        return "name"
    ext = Path(name).suffix.lower()
    return "ending" if ext and re.search(r"(?:[}'\"]|%[sd])" + re.escape(ext) + r"\b", text) else ""


def _explained(look: _Look, results: list[str]) -> bool:
    """Is what the reply opens with one of the files it leaves behind ("The deck is ready", "Tea.pptx has 12 slides")? "The
    parser is ready" is not, when all there is to see is a workbook, nor is "The class exports your orders to Orders.xlsx"."""
    from meshpool_harness.agent import tidy as TD
    parts = re.split(r"([.!?؟\n،,;؛:](?=\s|$)|\s+and\s+|(?<=\S\s)(?<!^)(?=و))", re.sub(r"[*`#>_]+", " ", look.reply).strip())
    names = [Path(r).name.lower() for r in results]
    head = ""
    for clause, sep, after in zip(parts[::2], [*parts[1::2], ""], [*parts[2::2], ""]):
        clause, head = (head + clause).strip(), ""
        words = clause.split()
        there = any(n in clause for n in names)
        if not there and len(words) < (2 if clause.startswith("ال") else 3):
            head = clause + " " if len(words) == 1 and sep == "" else ""       # an Arabic word that begins with "and"
            if len(words) < 2 or sep != ":":
                continue                                       # "Done."
        to = re.search(r"\s(?:to|into|في|إلى)\s+\S+\.\w{2,5}\b", clause)
        if to and re.match(r"(?:the|your)\s|ال", clause) and len(clause[:to.start()].split()) > 2:
            clause, there = " ".join(words[:3]), False             # something that writes the file
        return (there or sep == ":" and any(after.strip().startswith(n) for n in names)
                or bool(TD.asked([clause])[0] & {Path(n).suffix for n in names}) or any(_has(clause, w) for n in names for w in _words(n)))
    return True


def folded(root, before: set[str], new: list[str], steps: Steps | None, changed=()) -> set[str]:
    """Which of these new files (relative paths) are steps on the way (see the module note). `changed`: the files that were
    there before and that this turn wrote again: they have cards too."""
    if steps is None or not steps.reply.strip() or len(new) > TOO_MANY:       # no reply: the next message may go on from these files
        return set()
    look = _Look(Path(root), new, steps)
    ext = {r: Path(r).suffix.lower() for r in new}
    told = {r for r in new if look.named(r)}
    runs = {r: look.runs(r) for r in new if ext[r] in SCRIPT}
    waits = {r for r in runs if _WAITS.search(look.text(r))}
    ran = {r for r in runs if runs[r]} - told - waits
    codes = {r: (look.text(r), runs[r]) for r in runs} | {f"\n{i}": (p, []) for i, p in enumerate(look.programs)}
    put = {k: _READS.sub(" ", t) for k, (t, _) in codes.items()}               # the code without what it only opens
    writers = {r: {k for k, (_, lines) in codes.items() if _writes(put[k], Path(r).name) or any(says(ln.lower(), Path(r).name) for ln in lines)}
               for r in new if ext[r] not in SCRIPT and not look.by_hand(r)}
    for r in [r for r, by in writers.items() if not by and not any(says(ln.lower(), Path(r).name) for ln in look.lines)]:
        writers[r] = {k for k, (t, _) in codes.items() if says(t, Path(r).name)}         # nobody else made what is new and this code opens
    heap = len(ran) + len(look.programs) >= HEAP
    finished = [r for r in new if ext[r] not in SCRIPT | DATA]

    # the scripts that ran, except one the reply is about
    known = {w for r in finished + list(changed) for w in _words(r)}
    opening = re.split(r"[.!?؟\n](?=\s|$)", look.reply.strip())[0]
    from meshpool_harness.agent import tidy as TD
    bare = re.sub(r"\S+\.\w{1,5}\b", " ", opening if heap else look.reply)
    about = {r for r in ran for w in _words(r) if w not in known and _has(bare, w) and not TD.asked([w])[0]}
    if not heap and not about and ran and not _explained(look, finished + list(changed)):
        made = [r for r in ran if any(r in writers.get(f, ()) for f in finished)] or list(ran)
        about = {max(made, key=lambda r: max((i for i, ln in enumerate(look.lines) if ln in runs[r]), default=-1))}
    out = ran - about
    out |= {r for r in runs if r not in out | told | waits | about and any(look.imports(o, r) for o in out)}

    # what they wrote: data that was handed on or that came in a heap
    goal = [r for r in finished if r in told and r in writers] or finished
    makers = {k for r in goal for k in writers.get(r, ())}
    series = Counter(re.sub(r"\d+", "#", r.lower()) for r in new)
    several = bool(re.search(r"(?<!your )(?<!attached )\bfiles\b|(?<!\w)(?:ال)?ملف(?:ات|ان|ين)(?!\w)", look.reply))
    for r in new:
        by = writers.get(r) or set()
        if ext[r] not in DATA or r in told or not by or not all(k in out or k.startswith("\n") for k in by):
            continue
        name = Path(r).name
        if ext[r] not in MACHINE:
            if ext[r] in TEXT_DATA and by & makers:
                continue                                       # saved beside the result by what made the result
            literal = any(_writes(put[k], name) == "name" or codes[k][1] and says("\n".join(codes[k][1]).lower(), name) for k in by)
            if literal and not re.search(r"\d", name) and _words(name) and all(_has(look.reply, w) for w in _words(name)):
                continue                                       # "The numbers behind it are ...": tea_numbers.csv
            star = re.compile(r"\*" + re.escape(ext[r]) + r"\b")
            handed = says(look.read, name) or any(says(t, name) or star.search(t) for k, (t, _) in codes.items() if k not in by) or any(
                says(ln.lower(), name) or star.search(ln) for ln in look.lines if not any(ln in codes[k][1] for k in by) and ">" not in ln)
            mine = [x for x in new if writers.get(x) == by and len(by) == 1 and ext[x] == ext[r]]
            a_set = 2 <= series[re.sub(r"\d+", "#", r.lower())] <= A_SET and ext[r] in TEXT_DATA and len(
                [x for x in mine if re.sub(r"\d+", "#", x.lower()) == re.sub(r"\d+", "#", r.lower())]) == series[re.sub(r"\d+", "#", r.lower())]
            crowd = heap and not a_set and not (several and ext[r] in TEXT_DATA) and not any(ext[t] == ext[r] for t in told)
            if not handed and not crowd:
                continue
        out.add(r)
    out |= {r for r in finished if r not in told and _replaced(look, r, finished, codes)}
    out = _settle(look, before, new, out)
    return out if changed or any(r not in out and ext[r] not in STORE for r in new) else set()


def _replaced(look: _Look, rel: str, finished: list[str], codes) -> bool:
    """Was this file read by a later step and saved again under a variant of its name ("Board (updated)", "Board-final")?"""
    p = Path(rel)
    base = lambda q: _VARIANT.sub("", q.stem).lower()         # noqa: E731
    for x in finished:
        q = Path(x)
        if x == rel or q.parent != p.parent or q.suffix.lower() != p.suffix.lower() or base(p) != base(q):
            continue
        try:
            if (look.root / x).stat().st_mtime < (look.root / rel).stat().st_mtime:
                continue
        except OSError:
            continue
        copied = [ln.lower() for ln in look.lines if re.match(r"\s*(?:cp|mv|copy|move)\b", ln)] + [c.lower() for c in look.steps.wrote]
        if any(says(ln, p.name) and says(ln, q.name) and ln.find(p.name.lower()) < ln.find(q.name.lower()) for ln in copied):
            return True
        if any(says(m.group(0), p.name) for t, _ in codes.values() if says(_READS.sub(" ", t), q.name) for m in _READS.finditer(t)):
            return True
    return False


def _settle(look: _Look, before: set[str], new: list[str], out: set[str]) -> set[str]:
    """Without the files a kept one uses, and without the parts of a program: what is in a new folder with code that was kept,
    or beside a manifest (package.json, requirements.txt)."""
    had = folders(before)
    folder = {r: new_folder(r, had) for r in new}
    own = [r for r in sorted(before)[:3000] if Path(r).suffix.lower() in _READABLE - DATA][:400]       # the person's page may load a new file too
    while out:
        kept = [r for r in new if r not in out]
        stay = {r for r in out if any(look.uses(k, r) for k in [*kept, *own])}
        held = {folder[r] for r in kept if folder[r] and Path(r).suffix.lower() in PARTS} - {""}
        beside = {Path(r).parent for r in kept if Path(r).name.lower() in MANIFEST}
        stay |= {r for r in out if folder[r] in held or Path(r).parent in beside}
        if not stay:
            break
        out = out - stay
    return out
