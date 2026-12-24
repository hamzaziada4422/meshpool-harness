"""Did a step of a chat make this file? From what the step was: its command, the scripts it ran, what it said it saved.

A file that only turned up while a step was running is nobody's by that: the person saves files too, and so does a program
another chat left running. So a step makes a file here only when it says which one. Used by bundle_whose.py; the rules are in
tests/test_bundle_whose.py."""
from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path

from meshpool_harness.core import deliver as DL
from meshpool_harness.core import tools as T
from meshpool_harness.core.swallowed import swallowed

_WRITERS = re.compile(r"(?:^|_)(?:write|write_file|edit|edit_file|multiedit|multi_edit|append_file|create_file|notebook_edit|apply_patch)$", re.I)
_READERS = re.compile(r"(?:^|_)(?:read|view|open|ls|list|glob|grep|search|find|fetch|look|check|ask|todo|update_plan)(?:_|$)", re.I)
_SHELLS = {"bash", "shell", "bash_start", "exec_command", "bash_many", "run_terminal_cmd", "terminal", "execute"}
_HELPERS = re.compile(r"(?:^|_)(?:delegate|task|agent|subagent)", re.I)         # its own steps are not in the record, its answer is
# the step ends and its program goes on
_LEFT_RUNNING = re.compile(r"(?<![&>|\\])&(?![&>\d])|\b(?:nohup|setsid|disown|start-process|start-job|start /b|schtasks|crontab)\b|\bat now\b", re.I)
_RUN = re.compile(r"[^\s\"'`=;|&<>()]+")               # one unbroken piece of a command
_SCRIPT_END = re.compile(r"\.(?:py|js|mjs|cjs|ts|sh|bash|ps1|bat|cmd|rb|pl|r)\b", re.I)
_SCRIPT_QUOTED = re.compile(r"(?<=[\"'])[^\"'\n]{1,300}\.(?:py|js|mjs|sh|ps1)(?=[\"'])", re.I)
_PIECE = re.compile(r"'[^']*(?:'|$)|\"(?:\\.|[^\"\\])*(?:\"|\\?$)|(;|&&|\|\||\n)", re.S)
_MOST = 300_000                                      # of a step's text: all of it is read by patterns that take time in line
_PLACES = 500                                        # with its length, and these two are the second guard
# "read_csv('" and the like, right before a name: that one is read, not made
_READS = re.compile(r"(?:\bread\w*|\bload\w*|\bPdfReader|\bDocument|\bPresentation|\bImage\.open|(?<![.\w])open)\s*\(\s*(?:\w+\s*=\s*)?[rfb]?[\"']$", re.I)
_HOLE = re.compile(r"\$?\{[^{}]*\}|%[-+ 0-9.]*[sdif]|\$\([^)]*\)|\$\w+")
_BUILT = re.compile(r"[\"'`]((?:\{[^{}\n]{0,80}\}|[^\"'`\n{}]){0,160}\.\w{1,5})[\"'`]")
_BUILT_BARE = re.compile(r"[^\s\"'`;|&<>()]+")
_ENDING = re.compile(r"\.\w{1,5}")
# what stands right before a name that is written there, up to its quote
_TO = re.compile(r"""(?:(?<![-=>])>{1,2} | \btee(?:\s+(?:-a|--append))? | \btouch | \bof=
    | (?:^|\s)(?:-o|-O|--out\w*(?:[-_]\w+)*|--dest\w*|--to)(?:\s|=)
    | \b(?:\w+\.)*(?:save\w*|to_\w+|write\w+|export\w*|imwrite|createWriteStream|ExcelWriter|Canvas|SimpleDocTemplate|PdfPages
        |xlsxwriter\.Workbook)\s*\(\s*(?:\w+\s*=)?
    | \b(?:save\w*|write\w+|export\w*|copy\w*|move|rename|replace)\s*\([^()\n]*,\s*(?:\w+\s*=)?
    | \b(?:sed|perl)\s(?:[^\n|;]*\s)?-\w*i\w*\s[^\n|;<>]*
    | \b(?:set-content|add-content|out-file|export-\w+|new-item)\b[^\n;|(]*
    )\s*[rfbu]{0,2}["'`]?$""", re.I | re.X)
_COPY_TO = re.compile(r"(?:^|[\s;&|(\"'])(?:cp|mv|install|rsync|copy|move|copy-item|move-item)\s[^\n;|&<>]*\s[\"']?$", re.I)
_LAST_WORD = re.compile(r"[\"']?[ \t]*(?:$|[\n;|&)\"'])")
_OPENED = re.compile(r"(?:(?<![\w])open|\w\.open|ZipFile)\s*\(\s*(?:\w+\s*=\s*)?[rfbu]{0,2}[\"']?$", re.I)
_MODE = re.compile(r"[\"']?\s*,\s*(?:mode\s*=\s*)?[\"'][^\"']*[wax+]")
_THEN_WRITES = re.compile(r"[\"']?\s*\){0,3}\s*\.(?:write_\w+|touch\s*\(|open\s*\(\s*(?:mode\s*=\s*)?[\"'][^\"']*[wax+])")
_READS_IT = re.compile(r"(?:\bread\w*|\bload\w*|\bPdfReader|\bDocument|\bPresentation|\bImage\.open|(?<![.\w])open)\s*\(\s*(?:\w+\s*=\s*)?$", re.I)
_WRITES_AT_ALL = re.compile(r"\b(?:save|write|dump|export|to_\w|touch|copy|move|rename|replace|tee|run|system|popen|spawn|exec|call)|[\"'][wax]b?\+?[\"']|>", re.I)
_THEN_READS = re.compile(r"[\"']?\s*\){0,3}\s*\.(?:read_\w+|read\s*\(|open\s*\(\s*(?:\)|[\"']r))")
_GIVEN = re.compile(r"(?:(?:^|\s)--(?:in|input|infile|src|source|from|data|read)(?:[-_]\w+)*(?:\s|=)|(?<!<)<)\s*[\"']?$", re.I)
_CALLED = re.compile(r"(?:^|[\s;,(])([A-Za-z_]\w*)\s*=\s*(?:[\w.]*(?:path|join)\([^\n]*|[\w.]+\s*/\s*)?[rfbu]{0,2}[\"']?$", re.I)
_MAKERS = re.compile(r"(?:^|_)(?:make|create|write|save|edit|update|fill|set|add|insert|append|replace|apply|generate|export)(?:_|$)", re.I)


def fold(s) -> str:
    return unicodedata.normalize("NFC", str(s or "")).casefold().replace("\\", "/")


def _calls(session) -> dict[str, dict]:
    """The arguments of the built-in agent's calls in full; the record keeps one line of some."""
    out = {}
    try:
        for m in list(getattr(session.agent, "messages", None) or []):
            for c in (m.get("tool_calls") if isinstance(m, dict) else None) or []:
                try:
                    args = json.loads((c.get("function") or {}).get("arguments") or "{}")
                except ValueError:
                    continue
                if isinstance(args, dict):
                    out[str(c.get("id"))] = args
    except Exception as e:  # noqa: BLE001 - more to go by, not a need
        swallowed(e, "ui.bundle_steps._calls")
    return out


def _doing(cmd: str) -> str:
    """A command without the parts that only read (cat, ls, grep)."""
    if "<<" in cmd:
        return cmd
    parts, at = [], 0
    for m in _PIECE.finditer(cmd):
        if m.group(1):
            parts.append(cmd[at:m.start()])
            at = m.end()
    return "\n".join(p for p in [*parts, cmd[at:]] if p.strip() and (len(p) > 5000 or re.match(r"\s*(?:export\s+)?\w+=", p) or not T.read_only(p)))


def _saved(output: str, root: Path) -> list[str]:
    """What the output says was saved ("Saved x.docx"), not what it only names ("File: x.docx")."""
    return [DL._best(m.group(1).strip(), root) for m in DL._written(output)
            if DL._WROTE.search(m.group(0)[:m.start(1) - m.start()]) and not DL._prose(m.group(1))]


def steps_of(session, evs: list) -> list[dict]:
    """The steps of a chat that can have made a file: {a, z: from when to when (None: still running), text: what it says of
    itself, sure: the files it certainly wrote, goes_on: its program still runs, until: when that one ended, reads: its
    scripts are known and write nothing, reply: the number of its message}."""
    root, args, on, out, reply = Path(session.workdir), _calls(session), {}, [], -1
    waits: dict[str, dict] = {}                      # the session or background id of a program -> its step
    said: dict[str, str] = {}                        # a script that is gone again: what the step that wrote it holds
    for e in evs:
        kind, t = e.get("type"), float(e.get("t") or 0)
        if kind == "user" and not e.get("steer"):
            reply += 1
        elif kind == "tool_start":
            name, known = str(e.get("name") or ""), args.get(str(e.get("id"))) or {}
            short, full = name.split("__")[-1], "\n".join([str(e.get("summary") or ""), DL._strings(known)])
            if _READERS.search(short) and short not in _SHELLS and not _WRITERS.search(short):
                continue
            s = {"a": t, "z": None, "reply": reply, "name": short, "text": "", "sure": set(), "goes_on": False, "until": None, "reads": False, "aim": [],
                 "made_by": bool(_MAKERS.search(short))}
            on[e.get("id")] = s
            out.append(s)
            if _WRITERS.search(short):
                s["aim"] = _targets(e, known)
                for p in s["aim"]:
                    said[fold(p).split("/")[-1]] = str(e.get("diff") or "") + "\n" + DL._strings(known)
                continue
            text = "\n".join(_doing(x) for x in ([str(e.get("summary") or ""), *_commands(known)] if short in _SHELLS else [full]))
            text = text[:_MOST]
            s["goes_on"] = short in ("bash_start", "exec_command") or bool(short in _SHELLS and _LEFT_RUNNING.search(text))
            known_all, scripts = True, _scripts(text)
            for m in scripts:
                key = fold(m).split("/")[-1]
                if _written_into(text, m):                                         # cat > make.py <<'X'
                    said[key] = text
                else:
                    holds = _script(root, m) or said.get(key, "")
                    known_all = known_all and bool(holds)
                    text += "\n" + holds
            s["reads"] = bool(scripts) and known_all and not _WRITES_AT_ALL.search(text)
            s["text"] = unicodedata.normalize("NFC", text[:2 * _MOST])
        elif kind == "tool_end" and e.get("id") in on:
            s, output = on[e["id"]], str(e.get("output") or "")
            s["z"] = t
            _ended(session, s, output, t, waits, args.get(str(e.get("id"))) or {})
            if e.get("ok") and not e.get("denied"):
                s["sure"] |= {_full(root, p) for p in s["aim"]}
                got = _saved(output, root)
                if s["name"] in _SHELLS:             # a program can print anything: it still has to be running then
                    s["text"] += "".join(f"\n> \"{p}\"" for p in got)
                else:
                    s["sure"] |= {_full(root, p) for p in got}
                if _HELPERS.search(s["name"]):
                    s["text"] += "\n" + output
            elif e.get("denied"):
                s["text"] = ""                       # it never ran
    return out


def _ended(session, s: dict, output: str, t: float, waits: dict, known: dict) -> None:
    """At the end of a step: does its program go on, and which program of an earlier step is over now?"""
    if s["name"] == "exec_command":                  # it says so itself when the command runs on
        sid = T.exec_session_id(output)
        if sid is not None:
            waits[f"s{sid}"] = s
        elif not _LEFT_RUNNING.search(s["text"]):
            s["goes_on"] = False
    elif s["name"] == "bash_start":
        m = re.match(r"started (bg\d+)\b", output)
        if m:
            waits[m.group(1)] = s
            end = _bg_end(session, m.group(1))
            if end:
                s["goes_on"], s["until"] = False, max(end, t)
    elif s["name"] == "write_stdin" and T.exec_session_id(output) is None:
        sid = known.get("session_id") or next(iter(re.findall(r"\d+", s["text"])), None)
        _over(waits.pop(f"s{sid}", None), t)
    elif s["name"] == "bash_stop":
        for b in re.findall(r"bg\d+", output):
            _over(waits.pop(b, None), t)
    for b in re.findall(r"^\[(bg\d+) exited", output, re.M):
        _over(waits.pop(b, None), t)


def _over(s: dict | None, t: float) -> None:
    if s and s["goes_on"] and not _LEFT_RUNNING.search(s["text"]):
        s["goes_on"], s["until"] = False, t


def _bg_end(session, bid: str) -> float | None:
    """When a background command of this chat ended (core/tools.py bash_start), None while it runs or when nobody knows."""
    ws = getattr(getattr(session, "agent", None), "ws", None)
    e = (getattr(ws, "_bg", None) or {}).get(bid) if ws is not None else None
    return e.get("end") if isinstance(e, dict) else None


def _scripts(text: str) -> list[str]:
    """The script files a command names, each once."""
    out = {}
    for m in _RUN.finditer(text):
        ends = [x.end() for x in _SCRIPT_END.finditer(m.group()) if x.start()]
        if ends and ends[-1] <= 1000:
            out[m.group()[:ends[-1]]] = 1
    out.update(dict.fromkeys(m.group() for m in _SCRIPT_QUOTED.finditer(text)))
    return list(out)[:20]


def _written_into(text: str, name: str) -> bool:
    """"cat > make.py": the command writes this script."""
    return any(re.search(r">\s*[\"']?[^\s\"'>]*$", text[max(0, i - 200):i]) for i in _finds(text, name))


def _finds(text: str, word: str):
    at = -1
    for _ in range(_PLACES):
        at = text.find(word, at + 1)
        if at < 0:
            return
        yield at


def _commands(args: dict) -> list[str]:
    return [x if isinstance(x, str) else " ".join(map(str, x)) for k in ("command", "cmd", "commands", "script")
            for x in ([args[k]] if isinstance(args.get(k), str) else args[k] if isinstance(args.get(k), list) else [])]


def _targets(e: dict, args: dict) -> list[str]:
    paths = [args[k] for k in ("path", "file_path", "notebook_path", "filename") if isinstance(args.get(k), str)]
    paths += [str(c.get("path")) for c in args.get("changes") or [] if isinstance(c, dict) and c.get("path")]
    paths += re.findall(r"^\*\*\* (?:Add File|Update File|Move to): (.+)$", DL._strings(args), re.M)
    summary = str(e.get("summary") or "").strip()
    return list(dict.fromkeys(p.strip() for p in [*paths, summary, *summary.split(", ")] if p.strip() and len(p) < 1000))[:_PLACES]


def _full(root: Path, p: str) -> str:
    q = DL._resolve(p, root)
    return fold(os.path.normpath(q)) if q else ""


def _script(root: Path, name: str) -> str:
    try:
        p = DL._resolve(name, root)
        return p.read_text(encoding="utf-8", errors="replace") if p and p.is_file() and p.stat().st_size < 300_000 else ""
    except (OSError, ValueError):
        return ""


def names(s: dict, p: Path) -> bool:
    """The step names this file as one it may make: its name, not only where it is read, and in the right folder."""
    return next(_places(s["text"], p), None) is not None


def writes(s: dict, p: Path, rel: str) -> bool:
    """The step surely writes this file: its name, or one that it builds, stands where something is written."""
    text = s["text"]
    if s["made_by"] and s["name"] not in _SHELLS and names(s, p):         # a tool for making or changing files was given it
        return True
    return any(_target(text, a, b) for a, b in _places(text, p)) or any(_target(text, a, b) for a, b in _built_places(s, rel))


def _places(text: str, p: Path):
    """(start, end) of each place where the text names the file and does not only read it."""
    base, full, seen = unicodedata.normalize("NFC", p.name), fold(p), 0
    if base.casefold() not in text.casefold():
        return
    for m in re.finditer(re.escape(base) + r"(?!\w|\.\w)", text, re.I):
        seen += 1
        if seen > _PLACES:
            return
        line = text[max(0, m.start() - 300):m.start()].rsplit("\n", 1)[-1]
        run = re.match(r"[^\s\"'`=(\[,:;|&<>{}$%*]*", line[::-1]).group()[::-1]
        folder = run if run[-1:] in ("/", "\\") else ""
        if run and not folder:
            continue                                 # "budget.csv" in "old-budget.csv"
        if line.endswith(" ") and _inside_a_longer_name(line):
            continue                                 # "salary.md" in "'B salary.md'"
        at = line[:len(line) - len(folder)]
        if folder and at[-1:] in ("$", "%", "}"):    # "$OUT/a.md", "{d}/sub/a.md": only what is written out counts
            folder = folder[re.search(r"[/\\]", folder).end():]
        folder = re.sub(r"^(?:\.{1,2}/)+", "", fold(folder)).lstrip("/")
        if folder and not full.endswith("/" + folder + fold(base)):
            continue
        after = text[m.end():m.end() + 60]
        rd = _READS.search(at)
        if rd and not (re.search(r"open\s*\(", rd.group(0)) and _MODE.match(after)):
            continue
        if _GIVEN.search(at) or _THEN_READS.match(after) or _only_read_later(text, at):
            continue
        yield m.start(), m.end()


def _before(text: str, start: int) -> str:
    """The line up to a name, without the folder before the name."""
    line = text[max(0, start - 300):start].rsplit("\n", 1)[-1]
    k = len(line)
    while k and line[k - 1] not in " \t\"'`>(=,":
        k -= 1
    return line[:k]


def _target(text: str, start: int, end: int, through: bool = True) -> bool:
    """Something is written to the name that stands here: "> x", "to_csv('x')", "open('x', 'w')", "p = 'x' ... save(p)"."""
    at, after = _before(text, start), text[end:end + 60]
    if _TO.search(at) or _OPENED.search(at) and _MODE.match(after) or _THEN_WRITES.match(after):
        return True
    if _COPY_TO.search(at) and _LAST_WORD.match(after):
        return True
    return through and any(_target(text, a, b, False) for a, b in _uses(text, at))


def _uses(text: str, at: str) -> list[tuple[int, int]]:
    """Where the variable is used that this line gives the name to."""
    m = _CALLED.search(at)
    if not m:
        return []
    v, out = m.group(1), []
    for i in _finds(text, v):
        j = i + len(v)
        if not (text[i - 1:i].isalnum() or text[i - 1:i] == "_" or text[j:j + 1].isalnum() or text[j:j + 1] in ("_", "=")):
            out.append((i, j))
    return out


def _only_read_later(text: str, at: str) -> bool:
    """"src = 'x' ... read_csv(src)": the variable is read, and nothing is written to it."""
    uses = _uses(text, at)
    return any(_READS_IT.search(_before(text, a)) or _THEN_READS.match(text[b:b + 60]) for a, b in uses) and \
        not any(_target(text, a, b, False) for a, b in uses)


def _inside_a_longer_name(line: str) -> bool:
    m = re.search(r"[\"'`]([^\"'`]*)$", line)
    if not m or line[:m.start() + 1].count(m.group(0)[0]) % 2 == 0:
        return False
    return not re.search(r"[<>|;&=]|\.\w{1,5}\s|\s-", m.group(1))


def pattern(s: dict, rel: str) -> bool:
    """A name the text builds in a loop: f"Invoice {n}.docx", "letters/$name.md". It has to say more than an extension."""
    return next(_built_places(s, rel), None) is not None


def _built(s: dict) -> list[tuple[list[str], str, int, int]]:
    """The names a step's text builds, read once: (the folders and the name without its ending, the ending, where)."""
    if "built" not in s:
        text, found = s["text"], []
        for m in _BUILT.finditer(text):
            found.append((m.group(1), m.start(1), m.end(1)))
        for m in _BUILT_BARE.finditer(text):
            k = m.group().find("$")
            ends = [x.end() for x in _ENDING.finditer(m.group()[:300], k)] if 0 <= k < 300 else []
            if ends:
                found.append((m.group()[:ends[-1]], m.start(), m.start() + ends[-1]))
        s["built"] = out = []
        for said, a, b in found:
            said = said.replace("\\", "/")
            holes = len(_HOLE.findall(said))
            if not holes or holes > 6:
                continue
            stem, ext = os.path.splitext(said)
            parts = [x for x in stem.split("/") if x not in ("", ".", "..")]
            while parts and not re.search(r"\w", _HOLE.sub("", parts[0])):
                parts.pop(0)                         # "{out}/Invoice {n}.md": a folder that is not told
            if not parts or len(re.findall(r"\w", _HOLE.sub("", "/".join(parts)))) >= 2:
                out.append((parts, ext, a, b))
                if len(out) >= _PLACES:
                    break
    return s["built"]


def _built_places(s: dict, rel: str):
    rel, bare = unicodedata.normalize("NFC", rel), None
    mine = os.path.splitext(rel.split("/")[-1])
    for parts, ext, a, b in _built(s):
        if parts:
            if _fits(_HOLE.split("/".join(parts) + ext), rel):
                yield a, b
        elif mine[1].casefold() == ext.casefold() and len(mine[0]) > 1:
            if bare is None:                         # f"{name}.md": the name has to be in the text as well
                bare = bool(re.search(rf"(?<!\w){re.escape(mine[0])}(?!\w|\.\w)", s["text"], re.I))
            if bare:
                yield a, b


def _fits(bits: list[str], rel: str) -> bool:
    """rel ends in these pieces, in this order, with at least one character and no / between two of them."""
    rel, bits = rel.casefold(), [b.casefold() for b in bits]
    for start in [0, *(i + 1 for i, c in enumerate(rel) if c == "/")]:
        at = start
        if not rel.startswith(bits[0], at):
            continue
        at += len(bits[0])
        for b in bits[1:-1]:
            k = rel.find(b, at + 1)
            if k < 0 or "/" in rel[at:k]:
                break
            at = k + len(b)
        else:
            k = len(rel) - len(bits[-1])
            if len(bits) > 1 and k > at and rel.endswith(bits[-1]) and "/" not in rel[at:k]:
                return True
    return False


def folder(text: str, rel: str, whole: set[str]) -> bool:
    """The file is in a folder that the text names and in which nothing is from before (`whole`, bundle_whose.py)."""
    parts = rel.split("/")[:-1]
    return any("/".join(parts[:i + 1]) in whole and re.search(rf"(?<![\w.-]){re.escape(unicodedata.normalize('NFC', parts[i]))}(?![\w.])", text, re.I)
               for i in range(len(parts)))
