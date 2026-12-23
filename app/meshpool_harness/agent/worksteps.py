"""What a turn's steps wrote and ran, read back at its end to tell working files from results (agent/tidy.py).

A new file is a result unless the app knows better. It knows a file is working material when:
  - an engine wrote it for itself (a signed check file, a cache, a .tmp);
  - it is a script the model wrote and ran, the turn made the document (or picture, page, table) that was asked for or
    that the reply names, and nothing says the script itself was wanted (agent/programs.py);
  - the turn ran a heap of such scripts (HEAP or more) and this is data, a picture or a workbook that a script other
    than the one that made the result left behind (a CSV per sheet, a JSON batch, a trial copy of the workbook).
Never: a file the reply names, one that another kept file loads or mentions, a zip, a deck, a PDF or a Word file, or
part of a new folder that holds more than documents. The words of the request are only ever a reason to keep a file,
never one to move it: guessed from words alone, a zip, a website's app.js and a deck's PDF copy were hidden from the
person who asked for them."""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

from meshpool_harness.agent import programs
from meshpool_harness.core.filecards import DOCUMENTS, folders, new_folder

TOO_MANY = 2000                 # a turn that made more files than this unpacked or converted something: nothing is moved
HEAP = 6                        # this many helper scripts in one turn is a search for the answer, not a handful of steps

SCRIPT = {".py", ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd", ".js", ".mjs", ".cjs", ".ts", ".vbs", ".bas", ".r",
          ".rb", ".pl", ".php", ".applescript"}
DATA = {".json", ".jsonl", ".csv", ".tsv", ".txt", ".log", ".xml", ".yaml", ".yml", ".npy", ".npz", ".pkl", ".pickle",
        ".parquet", ".db", ".sqlite", ".sqlite3", ".bak", ".out"}
ARCHIVE = {".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar"}
SHEET = {".xlsx", ".xlsm", ".xls", ".ods"}
DOCS = DOCUMENTS - ARCHIVE
PAGE = {".html", ".htm", ".css", ".jsx", ".tsx", ".vue", ".svelte"}
# Written by a program for itself, whoever ran it.
_ENGINE = re.compile(r"\.(?:pyc|tmp|sig)$", re.I)
_BINARY = {".pptx", ".xlsx", ".docx", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp3", ".mp4", ".wav", ".mov",
           ".ico", ".woff", ".woff2", ".ttf", ".otf"} | ARCHIVE

_RUNNER = (r"(?:python[\d.]*|py|node|bash|sh|zsh|ruby|perl|php|Rscript|deno\s+run|bun(?:\s+run)?|(?:npx\s+)?tsx|"
           r"(?:npx\s+)?ts-node|uv\s+run(?:\s+python[\d.]*)?|powershell|pwsh|cscript|osascript|source|\.)")
# -c and -e run the text after them, -m a module, -n and --check only read the file
_FLAGS = r"(?:\s+-(?!-?(?:c|e|m|n|p|check|eval|print)\b)\S+)*"
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)([\w.]+)\1([^\n]*)\n(.*?)\n\s*\2(?=\s|$|\))", re.S)
_INLINE = re.compile(r"(?:python[\d.]*|node)\s+(?:-\S+\s+)*-[ce]\s+(\"(?:[^\"\\]|\\.)*\"|'[^']*')", re.S)
# A program that only opens a file did not make it: "Presentation('Deck.pptx')", "json.load(open('ops.json'))".
_QUOTED = r"\s*(?:path\(\s*)?[rbf]{0,2}(?:'[^'\n]*'|\"[^\"\n]*\")\s*\)?\s*"
_READS = re.compile(r"\b(?:presentation|load_workbook|document|pdfreader|fitz\.open|pdfplumber\.open|read_\w+|readfilesync)\(" + _QUOTED +
                    r"|\bopen\(" + _QUOTED + r"(?:,\s*(?:mode\s*=\s*)?['\"]r[bt]?['\"]\s*)?(?:,\s*(?:encoding|newline|errors)\s*=[^)\n]*)?\)"
                    r"|\bpath\(" + _QUOTED + r"\.read_\w+\(")
# The request or the reply speaks of a file beside the result without its name: "the numbers are in a separate file".
_BESIDE = re.compile(r"\bseparate(?:ly)?\b|\b(?:next to|beside|behind) (?:it|them|the)\b|\balongside\b|\bas well\b|\btoo\b|"
                     r"\b(?:another|second|third|other|extra|small|data) files?\b|\b(?:both|all) (?:\w+ )?files\b|"
                     r"\b(?:raw|source|underlying|backing) (?:data|numbers|figures)\b|"
                     r"\b(?:give|send|share|export|save|include|attach) (?:me |us )?(?:the |its |all )+(?:\w+ )?(?:data|numbers|figures|tables?)\b|"
                     r"منفصل|بجانب|بجوار|بجنب|ملف (?:ثاني|آخر|اخر|تاني)|الملفين|الملفات|(?:الأرقام|الارقام|البيانات)", re.I)
_MACHINE = {".log", ".npy", ".npz", ".pkl", ".pickle", ".out", ".bak"}
_PATCHED = re.compile(r"(?m)^\*\*\* (?:Add|Update) File: (.+?)\s*$")


@dataclass
class Steps:
    """One turn's final reply, the commands it ran and the names its other tools were given."""
    reply: str = ""
    commands: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)

    def add(self, other: Steps) -> None:
        self.reply = f"{self.reply}\n{other.reply}".strip()
        self.commands += other.commands
        self.names += other.names


def note(agent, call: dict) -> None:
    """Remember a tool call of this turn. Kept apart from the messages, which a long chat shortens while it works."""
    if "_work_steps" not in agent.__dict__:
        return
    from meshpool_harness.core import permrules as PR
    f = call.get("function") or {}
    try:
        args = json.loads(f.get("arguments") or "{}")
        args = args if isinstance(args, dict) else {"input": str(args)}
        cmds = PR.commands_of(str(f.get("name") or ""), args)
    except (ValueError, TypeError):
        return                                             # arguments that are not JSON: the call itself says so
    agent._work_steps.commands += cmds
    if not cmds:
        agent._work_steps.names += [*_short(args), *(m for v in args.values() if isinstance(v, str)
                                                    for m in _PATCHED.findall(v))]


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
    return Steps(said if isinstance(said, str) else "", list(s.commands), list(s.names))


# Where a name begins and ends in running text. A Latin name may touch letters of another script, as Arabic joins "and"
# and "with" to the next word and Chinese has no spaces; an Arabic name may have those joined words before it.
_LATIN = r"A-Za-z0-9_\u00c0-\u024f"
_JOINED = r"(?:(?<![\w-])|(?<=(?<![\w-])[وفبلك])|(?<=(?<![\w-])[وف][بلك])|(?<=(?<![\w-])ال)|(?<=(?<![\w-])[وفبك]ال))"


def says(text: str, name: str, series: bool = False) -> bool:
    """Is this file name in the text, as a name of its own ("a.py" is not in "data.py")? `series`: or one that differs
    only in its numbers."""
    n = name.lower()
    if not n:
        return False
    rx = re.escape(n)
    if series:
        rx = re.sub(r"\d+", r"\\d+", rx)
    start = rf"(?<![{_LATIN}-])" if re.match(rf"[{_LATIN}]", n) else _JOINED
    end = rf"(?![{_LATIN}-]|\.\w)" if re.search(rf"[{_LATIN}]$", n) else r"(?![\w-]|\.\w)"
    return bool(re.search(start + rx + end, text))


def _series(name: str) -> str:
    return re.sub(r"\d+", "#", name.lower())


class _Look:
    """The questions the rules ask about one turn's new files."""

    def __init__(self, root: Path, new: list[str], steps: Steps):
        self.root, self.new = root, new
        said = re.sub(r"\\([_*()~-])", r"\1", steps.reply)
        self.reply = (said + ("\n" + unquote(said) if "%" in said else "")).lower()       # a link: [the tool](my%20tool.py)
        self.tool_names = "\n".join(steps.names).lower()
        self.lines: list[str] = []                         # the commands, without the text they pipe into a file
        self.programs: list[str] = []                      # code run without being saved: python3 - <<PY
        for c in steps.commands:
            for m in _HEREDOC.finditer(c):
                start = c[c.rfind("\n", 0, m.start()) + 1:m.start()]
                if ">" not in start + m.group(3) and re.search(_RUNNER + r"(?:\s|$)", start):
                    self.programs.append(m.group(4).lower())
            self.programs += [m.group(1).lower() for m in _INLINE.finditer(c)]
            self.lines += re.split(r"\n|;|&&|\|\|?", _HEREDOC.sub(lambda m: m.group(3), c))
        self.text_of: dict[str, str] = {}

    def text(self, rel: str) -> str:
        if rel not in self.text_of:
            p, out = self.root / rel, ""
            try:
                if p.suffix.lower() not in _BINARY and p.stat().st_size < 2_000_000:
                    out = p.read_text(encoding="utf-8", errors="ignore").lower()
            except OSError:
                pass
            self.text_of[rel] = out
        return self.text_of[rel]

    def named(self, rel: str) -> bool:
        """Does the reply name it, or another of its series ("slide-1.png to slide-9.png")?"""
        n = Path(rel).name
        return says(self.reply, n, series=True) or (
            Path(rel).suffix.lower() in SCRIPT and "_" in Path(rel).stem and says(self.reply, Path(rel).stem))

    def runs(self, rel: str) -> list[str]:
        """The command lines that ran this script."""
        n = re.escape(Path(rel).name)
        rx = re.compile(r"(?:^|[\s(])(?:" + _RUNNER + _FLAGS + r"\s+[\"']?(?:[^\s\"']*[/\\])?|[\"']?(?:~|\.{1,2})?"
                        r"(?:[/\\][^\s\"']*)?[/\\])" + n + r"(?=[\"'\s)&]|$)", re.I)
        return [ln for ln in self.lines if rx.search(ln)]

    def typed(self, rel: str) -> bool:
        """Was it written straight from the model's own text: a file tool, or a redirect?"""
        n = Path(rel).name.lower()
        rx = re.compile(r"(?:>|\btee\b(?:\s+-a)?)\s*[\"']?(?:[^\s\"']*/)?" + re.escape(n) + r"(?=[\"'\s)]|$)", re.I)
        return says(self.tool_names, n) or any(rx.search(ln) for ln in self.lines)

    def made_by(self, rel: str, text: str, runs: list[str]) -> bool:
        """Does this program name the file, as it stands or by its ending (f"{sheet}.csv"), or was it told the name?"""
        p = Path(rel)
        if says(text, p.name) or any(says(ln.lower(), p.name) for ln in runs):
            return True
        return bool(p.suffix) and bool(re.search(r"(?:[}*'\"]|%[sd])" + re.escape(p.suffix.lower()) + r"\b", text))

    def makers(self, goals: list[str], codes: dict[str, tuple[str, list[str]]]) -> set[str]:
        """The programs that made one of these results: that name it other than to read it, else those told its name."""
        out: set[str] = set()
        for g in goals:
            wrote = {k for k, (t, _) in codes.items() if self.made_by(g, _READS.sub(" ", t), [])}
            out |= wrote or {k for k, (t, lines) in codes.items() if self.made_by(g, "", lines)}
        return out

    def uses(self, user: str, rel: str) -> bool:
        """Does this file load or mention the other?"""
        return says(self.text(user), Path(rel).name) or self.imports(user, rel)

    def imports(self, user: str, rel: str) -> bool:
        """The same for a script that names the other without its ending ("import helpers")."""
        p = Path(rel)
        stem = re.escape(p.stem.lower())
        return p.suffix.lower() in SCRIPT and bool(re.search(
            rf"\b(?:import|from)\s+(?:[\w.]+\.)?{stem}\b|(?:from|import|require\()\s*['\"][^'\"\n]*/{stem}(?:\.\w+)?['\"]",
            self.text(user)))


def scratch(root, before: set[str], new: list[str], steps: Steps | None, asked: set[str], names: set[str],
            texts=(), spoken=frozenset()) -> set[str]:
    """Which of these new files (relative paths) the app knows are working material (see the module note). `asked` and
    `names`: the file types and names the request itself spells out, kept whatever else is true. `texts`: the request in
    the person's words. `spoken`: the types the reply speaks of ("the workbook is there as well")."""
    own = {r for r in new if _ENGINE.search(r)}
    if steps is None or not steps.reply.strip() or len(new) > TOO_MANY:   # no reply yet: the next message may go on from these files
        return own
    look = _Look(Path(root), new, steps)
    ext = {r: Path(r).suffix.lower() for r in new}
    program = programs.wanted(texts, steps.reply)
    asked = asked | SCRIPT if program == "sure" else asked
    kept_by_name = {r for r in new if look.named(r) or Path(r).name.lower() in names or ext[r] in ARCHIVE}
    runs = {r: look.runs(r) for r in new if ext[r] in SCRIPT}
    ran = {r for r, lines in runs.items() if lines and r not in kept_by_name and ext[r] not in asked}
    # what the turn was for: a document, or any other file a program wrote, that was asked for or that the reply names.
    # A picture or data only the reply names may be what a finished program was tried on ("See screenshot.png").
    heap = len(ran) >= HEAP
    goals = [r for r in new if ext[r] not in SCRIPT and r not in own and (ext[r] in DOCS or not look.typed(r))
             and (ext[r] in asked or (look.named(r) and (heap or ext[r] in DOCS)))]
    if not goals:
        return own - kept_by_name
    codes = {r: (look.text(r), runs[r]) for r in runs} | {f"\n{i}": (p, []) for i, p in enumerate(look.programs)}
    makers = look.makers(goals, codes)
    # a page or an app written by hand: a script beside it is likely part of it (its server), unless it made the result
    product = any(ext[r] in PAGE and look.typed(r) for r in new)
    if product:
        ran &= makers
    if program == "maybe":                                 # one of them may be what was asked for: which, only a heap tells
        last = max(ran, key=lambda r: look.lines.index(runs[r][-1]), default="")
        ran = ran - makers - {last} if heap else set()
    out = set(ran)
    for r in new:                                          # a helper of the helpers, never run by itself
        if ext[r] in SCRIPT and r not in ran | kept_by_name and ext[r] not in asked and any(look.imports(o, r) for o in out):
            out.add(r)
    if heap and not product:
        if not program:
            out |= {r for r in runs if r not in kept_by_name and ext[r] not in asked}
        beside = bool(_BESIDE.search("\n".join([steps.reply, *texts])))
        many = Counter(_series(r) for r in new if re.search(r"\d", r))
        others = [c for k, c in codes.items() if k not in makers]
        out |= {r for r in new if r not in out | kept_by_name and ext[r] not in SCRIPT | asked | spoken
                and ext[r] not in DOCS - SHEET and (ext[r] in DATA or not look.typed(r))
                and not (beside and ext[r] not in _MACHINE and many[_series(r)] < 3)
                and any(look.made_by(r, t, lines) for t, lines in others)
                and not look.makers([r], {k: codes[k] for k in makers})}
    return (own - kept_by_name) | _settle(look, before, new, out)


def _settle(look: _Look, before: set[str], new: list[str], out: set[str]) -> set[str]:
    """Without the files a kept one uses, and without part of a new folder that is one thing (a site, a package): such a
    folder goes as a whole or not at all. A folder made only to hold a deck is no such thing: its build script goes."""
    had = folders(before)
    folder = {r: new_folder(r, had) for r in new}
    while out:
        kept = [r for r in new if r not in out]
        stay = {r for r in out if any(look.uses(k, r) for k in kept)}
        full = {folder[r] for r in kept if folder[r]}
        held = {folder[r] for r in kept if folder[r] and Path(r).suffix.lower() not in DOCS} | {
            d for d in {folder[r] for r in out} - full if d and says(look.reply, Path(d).name)}
        stay |= {r for r in out if folder[r] in held}
        if not stay:
            break
        out = out - stay
    return out
