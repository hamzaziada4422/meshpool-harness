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
_SCRIPT = re.compile(r"[^\s\"'`=;|&<>()]+\.(?:py|js|mjs|cjs|ts|sh|bash|ps1|bat|cmd|rb|pl|r)\b|(?<=[\"'])[^\"'\n]+\.(?:py|js|mjs|sh|ps1)(?=[\"'])", re.I)
_PIECE = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"|(;|&&|\|\||\n)")
# "read_csv('" and the like, right before a name: that one is read, not made
_READS = re.compile(r"(?:\bread\w*|\bload\w*|\bPdfReader|\bDocument|\bPresentation|\bImage\.open|(?<![.\w])open)\s*\(\s*(?:\w+\s*=\s*)?[rfb]?[\"']$", re.I)
_OPEN_TO_WRITE = re.compile(r"^[\"']\s*,\s*(?:mode\s*=\s*)?[\"'][^\"']*[wax+]")
_HOLE = re.compile(r"\$?\{[^{}]*\}|%[-+ 0-9.]*[sdif]|\$\([^)]*\)|\$\w+")
_PATTERN = re.compile(r"[\"'`]((?:\{[^{}\n]*\}|[^\"'`\n{}])*\.\w{1,5})[\"'`]|([^\s\"'`;|&<>()]*\$[^\s\"'`;|&<>()]*\.\w{1,5})")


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
    return "\n".join(p for p in [*parts, cmd[at:]] if p.strip() and not T.read_only(p))


def _saved(output: str, root: Path) -> list[str]:
    """What the output says was saved ("Saved x.docx"), not what it only names ("File: x.docx")."""
    return [DL._best(m.group(1).strip(), root) for m in DL.OUT_RX.finditer(output)
            if DL._WROTE.search(m.group(0)[:m.start(1) - m.start()]) and not DL._prose(m.group(1))]


def steps_of(session, evs: list) -> list[dict]:
    """The steps of a chat that can have made a file: {a, z: from when to when (None: still running), text: what it says of
    itself, sure: the files it certainly wrote, goes_on: it left a program running, reply: the number of its message}."""
    root, args, on, out, reply = Path(session.workdir), _calls(session), {}, [], -1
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
            s = {"a": t, "z": None, "reply": reply, "name": short, "text": "", "sure": set(), "goes_on": False, "aim": []}
            on[e.get("id")] = s
            out.append(s)
            if _WRITERS.search(short):
                s["aim"] = _targets(e, known)
                for p in s["aim"]:
                    said[fold(p).split("/")[-1]] = str(e.get("diff") or "") + "\n" + DL._strings(known)
                continue
            text = "\n".join(_doing(x) for x in ([str(e.get("summary") or ""), *_commands(known)] if short in _SHELLS else [full]))
            s["goes_on"] = short in ("bash_start", "exec_command") or bool(short in _SHELLS and _LEFT_RUNNING.search(text))
            for m in dict.fromkeys(m.group(0) for m in _SCRIPT.finditer(text)):
                key = fold(m).split("/")[-1]
                if re.search(r">\s*[\"']?[^\s\"']*" + re.escape(m), text):         # cat > make.py <<'X'
                    said[key] = text[:300_000]
                else:
                    text += "\n" + _script(root, m) + "\n" + said.get(key, "")
            s["text"] = unicodedata.normalize("NFC", text)
        elif kind == "tool_end" and e.get("id") in on:
            s, output = on[e["id"]], str(e.get("output") or "")
            s["z"] = t
            if e.get("ok") and not e.get("denied"):
                s["sure"] |= {_full(root, p) for p in s["aim"]}
                got = _saved(output, root)
                if s["name"] in _SHELLS:             # a program can print anything: it still has to be running then
                    s["text"] += "".join(f"\n\"{p}\"" for p in got)
                else:
                    s["sure"] |= {_full(root, p) for p in got}
                if _HELPERS.search(s["name"]):
                    s["text"] += "\n" + output
            elif e.get("denied"):
                s["text"] = ""                       # it never ran
    return out


def _commands(args: dict) -> list[str]:
    return [x if isinstance(x, str) else " ".join(map(str, x)) for k in ("command", "cmd", "commands", "script")
            for x in ([args[k]] if isinstance(args.get(k), str) else args[k] if isinstance(args.get(k), list) else [])]


def _targets(e: dict, args: dict) -> list[str]:
    paths = [args[k] for k in ("path", "file_path", "notebook_path", "filename") if isinstance(args.get(k), str)]
    paths += [str(c.get("path")) for c in args.get("changes") or [] if isinstance(c, dict) and c.get("path")]
    paths += re.findall(r"^\*\*\* (?:Add File|Update File|Move to): (.+)$", DL._strings(args), re.M)
    summary = str(e.get("summary") or "").strip()
    return list(dict.fromkeys(p.strip() for p in [*paths, summary, *summary.split(", ")] if p.strip()))


def _full(root: Path, p: str) -> str:
    q = DL._resolve(p, root)
    return fold(os.path.normpath(q)) if q else ""


def _script(root: Path, name: str) -> str:
    try:
        p = DL._resolve(name, root)
        return p.read_text(encoding="utf-8", errors="replace") if p and p.is_file() and p.stat().st_size < 300_000 else ""
    except (OSError, ValueError):
        return ""


def names(text: str, p: Path) -> bool:
    """The text names this file as one it makes: its name, not only where it is read, and in the right folder."""
    base = unicodedata.normalize("NFC", p.name)
    full = fold(p)
    for m in re.finditer(re.escape(base) + r"(?!\w|\.\w)", text, re.I):
        before = text[max(0, m.start() - 300):m.start()]
        line = before.rsplit("\n", 1)[-1]
        folder = re.search(r"(?:[^\s\"'`=(\[,:;|&<>{}$%*]*[/\\])?$", line).group(0)
        if not folder and line and re.search(r"[^\s\"'`=(\[,:;|&<>]$", line):
            continue                                 # "budget.csv" in "old-budget.csv"
        if line.endswith(" ") and _inside_a_longer_name(line):
            continue                                 # "salary.md" in "'B salary.md'"
        at = line[:len(line) - len(folder)]
        if folder and at[-1:] in ("$", "%", "}"):    # "$OUT/a.md", "{d}/sub/a.md": only what is written out counts
            folder = folder[re.search(r"[/\\]", folder).end():]
        folder = re.sub(r"^(?:\.{1,2}/)+", "", fold(folder)).lstrip("/")
        if folder and not full.endswith("/" + folder + fold(base)):
            continue
        rd = _READS.search(at)
        if rd and not (re.search(r"open\s*\(", rd.group(0)) and _OPEN_TO_WRITE.match(text[m.end():m.end() + 40])):
            continue
        return True
    return False


def _inside_a_longer_name(line: str) -> bool:
    m = re.search(r"[\"'`]([^\"'`]*)$", line)
    if not m or line[:m.start() + 1].count(m.group(0)[0]) % 2 == 0:
        return False
    return not re.search(r"[<>|;&=]|\.\w{1,5}\s|\s-", m.group(1))


def pattern(text: str, rel: str) -> bool:
    """A name the text builds in a loop: f"Invoice {n}.docx", "letters/$name.md". It has to say more than an extension."""
    rel = unicodedata.normalize("NFC", rel)
    for m in _PATTERN.finditer(text):
        s = (m.group(1) or m.group(2)).replace("\\", "/")
        holes = _HOLE.findall(s)
        if not holes or len(holes) > 6:
            continue
        stem, ext = os.path.splitext(s)
        parts = [x for x in stem.split("/") if x not in ("", ".", "..")]
        while parts and not re.search(r"\w", _HOLE.sub("", parts[0])):
            parts.pop(0)                             # "{out}/Invoice {n}.md": a folder that is not told
        if not parts:                                # f"{name}.md": the name has to be in the text as well
            mine = os.path.splitext(rel.split("/")[-1])
            if mine[1].casefold() == ext.casefold() and len(mine[0]) > 1 and re.search(rf"(?<!\w){re.escape(mine[0])}(?!\w|\.\w)", text, re.I):
                return True
            continue
        if len(re.findall(r"\w", _HOLE.sub("", "/".join(parts)))) < 2:
            continue
        rx = r"[^/]+?".join(re.escape(x) for x in _HOLE.split("/".join(parts) + ext))
        if re.search(rf"(?:^|/){rx}$", rel, re.I):
            return True
    return False


def folder(text: str, rel: str, whole: set[str]) -> bool:
    """The file is in a folder that the text names and in which nothing is from before (`whole`, bundle_whose.py)."""
    parts = rel.split("/")[:-1]
    return any("/".join(parts[:i + 1]) in whole and re.search(rf"(?<![\w.-]){re.escape(unicodedata.normalize('NFC', parts[i]))}(?![\w.])", text, re.I)
               for i in range(len(parts)))
