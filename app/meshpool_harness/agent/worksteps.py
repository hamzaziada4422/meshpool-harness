"""What a turn's steps wrote and ran, read back at its end to tell working files from results (agent/tidy.py).

A new file is a result unless the app knows better. It knows a file is working material when:
  - an engine wrote it for itself (a signed check file, a cache, a .tmp);
  - it is a script the model wrote and ran on the way to something else, and the reply does not name it;
  - the turn ran a heap of such scripts (HEAP or more), the reply names what it made, and this is one more thing the
    scripts left behind (a CSV per sheet, a JSON batch, a trial copy of the workbook).
Never: a file the reply names, one that another kept file loads or mentions, a zip, or part of a new folder that holds
anything worth keeping. The words of the request are only ever a reason to keep a file, never one to move it: guessed
from words alone, a zip, a website's app.js and a deck's PDF copy were hidden from the person who asked for them."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

HEAP = 6                        # this many helper scripts in one turn is a search for the answer, not a handful of steps

SCRIPT = {".py", ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd", ".js", ".mjs", ".cjs", ".ts", ".vbs", ".bas", ".r",
          ".rb", ".pl", ".php", ".applescript"}
DATA = {".json", ".jsonl", ".csv", ".tsv", ".txt", ".log", ".xml", ".yaml", ".yml", ".npy", ".npz", ".pkl", ".pickle",
        ".parquet", ".db", ".sqlite", ".sqlite3", ".bak", ".out"}
ARCHIVE = {".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar"}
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


def says(text: str, name: str) -> bool:
    """Is this file name in the text, as a name of its own ("a.py" is not in "data.py")?"""
    return bool(re.search(r"(?<![\w-])" + re.escape(name.lower()) + r"(?![\w-]|\.\w)", text))


def _series(name: str) -> str:
    return re.sub(r"\d+", "#", name.lower())


class _Look:
    """The questions the rules ask about one turn's new files."""

    def __init__(self, root: Path, new: list[str], steps: Steps):
        self.root, self.new = root, new
        self.reply = re.sub(r"\\([_*()~-])", r"\1", steps.reply).lower()
        self.said_series = {_series(m) for m in re.findall(r"[\w()&+-][\w ()&+.-]*?\.\w{1,8}\b", self.reply)}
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
        return says(self.reply, n) or (bool(re.search(r"\d", n)) and any(
            s == _series(n) or s.endswith(" " + _series(n)) for s in self.said_series))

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


def _new_folder(rel: str, before: set[str]) -> str:
    """The outermost folder of this file that held nothing before the turn, or ""."""
    parts = rel.replace("\\", "/").split("/")[:-1]
    for i in range(1, len(parts) + 1):
        d = "/".join(parts[:i]) + "/"
        if not any(b.replace("\\", "/").startswith(d) for b in before):
            return d
    return ""


def scratch(root, before: set[str], new: list[str], steps: Steps | None, asked: set[str], names: set[str]) -> set[str]:
    """Which of these new files (relative paths) the app knows are working material (see the module note). `asked` and
    `names`: the file types and names the request itself spells out, kept whatever else is true."""
    own = {r for r in new if _ENGINE.search(r)}
    if steps is None or not steps.reply.strip():           # no reply yet: the next message may go on from these files
        return own
    look = _Look(Path(root), new, steps)
    ext = {r: Path(r).suffix.lower() for r in new}
    kept_by_name = {r for r in new if look.named(r) or Path(r).name.lower() in names or ext[r] in ARCHIVE}
    runs = {r: look.runs(r) for r in new if ext[r] in SCRIPT}
    ran = {r for r, lines in runs.items() if lines and r not in kept_by_name and ext[r] not in asked}
    results = [r for r in new if ext[r] not in SCRIPT | DATA and r not in own and not look.typed(r)]
    told = [r for r in new if ext[r] not in SCRIPT and look.named(r)]
    heap = len(ran) >= HEAP
    # a page or an app written by hand: a script beside it is likely part of it (its server), unless it built the page
    product = any(ext[r] in PAGE and look.typed(r) for r in new)
    out = {r for r in ran if heap or (told and not product)
           or any(look.made_by(f, look.text(r), runs[r]) for f in results)}
    for r in new:                                          # a helper of the helpers, never run by itself
        if ext[r] in SCRIPT and r not in ran | kept_by_name and ext[r] not in asked and any(look.imports(o, r) for o in out):
            out.add(r)
    if heap:
        out |= {r for r in runs if r not in kept_by_name and ext[r] not in asked}
        if told:
            told_ext = {ext[r] for r in told}
            code = [(look.text(r), runs.get(r) or []) for r in out] + [(p, []) for p in look.programs]
            out |= {r for r in new if r not in out | kept_by_name and ext[r] not in SCRIPT
                    and (ext[r] not in asked or ext[r] in told_ext)
                    and (ext[r] in DATA or not look.typed(r))
                    and any(look.made_by(r, t, lines) for t, lines in code)}
    return (own - kept_by_name) | _settle(look, before, new, out)


def _settle(look: _Look, before: set[str], new: list[str], out: set[str]) -> set[str]:
    """Without the files a kept one uses, and without part of a new folder: it goes as a whole or not at all."""
    folder = {r: _new_folder(r, before) for r in new}
    while out:
        kept = [r for r in new if r not in out]
        stay = {r for r in out if any(look.uses(k, r) for k in kept)}
        held = {folder[r] for r in kept if folder[r]} | {
            d for d in {folder[r] for r in out} if d and re.search(r"(?<![\w-])" + re.escape(Path(d).name.lower()) + r"(?![\w-])", look.reply)}
        stay |= {r for r in out if folder[r] in held}
        if not stay:
            break
        out = out - stay
    return out
