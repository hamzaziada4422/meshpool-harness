"""What tells a call that does harm from an ordinary one (0.0.52, T2; tests/test_refusal_replay_0052.py).

Each refusal in agent/core.py was written after one bad chat and matched words in the command, or counted calls by the
tool's name, so of 110 ordinary requests 74 were stopped. The questions they ask now are here: does this command only
wait, did this look bring anything new, does this call need the file whose edit failed, is this the model's own rework of
a deck it just built, is a new tracked change written as XML. What is worth saying but not worth stopping a call for (a
file read or changed with a script) is a note after the result."""
from __future__ import annotations

import json
import os
import re

from meshpool_harness.core import tools as T

_SHELLS = ("shell", "bash", "bash_many", "exec_command")


def args_of(c: dict) -> dict:
    try:
        a = json.loads((c.get("function") or {}).get("arguments") or "{}")
    except (ValueError, TypeError):
        return {}
    return a if isinstance(a, dict) else {}


def script_of(name: str, args: dict) -> str:
    """The script of a shell call, whichever of the shell tools sent it ("" for any other call)."""
    if name not in _SHELLS:
        return ""
    if name == "bash_many":
        return "\n".join(str(x) for x in args.get("commands") or [])
    return str(T.shell_script(args.get("cmd") if name == "exec_command" else args.get("command")) or "")


# ---------- a command that only waits ----------
_SLEEP = re.compile(r"(?:^|[;&|(\n]\s*)sleep\s+(\d+(?:\.\d+)?)")


def only_waits(script: str) -> bool:
    """A sleep of 5 seconds or more with nothing beside it but looks ("sleep 60 && ls", a loop that lists the folder).
    A command that starts a site, waits for it and opens it does its own work: that sleep is part of it."""
    if max([float(x) for x in _SLEEP.findall(script or "")], default=0) < 5:
        return False
    s = re.sub(r"\bfor\s+\w+\s+in\b[^;\n]*", "", script)
    s = re.sub(r"\bsleep\s+[\d.]+[smh]?|\bbreak\b", "true", s)
    s = re.sub(r"\b(?:while|until|if|then|else|do|done|fi)\b|[()]", ";", re.sub(r"(?:^|(?<=\s))!\s", "", s))
    return T.read_only(s)


# ---------- a look that brought something new ----------
_EXEC_HEAD = re.compile(r"\A(?:Chunk ID|Wall time|Process exited|Original token count)[\s\S]*?\nOutput:\n")


def seen_lines(out) -> set[str]:
    """What a command printed, without the lines the tool puts around it."""
    text = re.sub(r"(?m)^\[exit \d+\]", "", _EXEC_HEAD.sub("", str(out or "")))
    return {x.strip() for x in text.splitlines() if x.strip()}


def brought_new(lines: set[str], before: set[str]) -> bool:
    """More than half of what a look showed was not shown by the ones before it. A window moved by one line over the same
    bytes is not new."""
    return bool(lines) and 2 * len(lines - before) > len(lines)


# commands whose numbers say which part to show; elsewhere a number is a name or what is looked for ("ls 2021")
_WINDOW = re.compile(r"\A\s*(?:head|tail|sed|awk|gawk|od|xxd|hexdump|cut|dd|nl|fold|split|sleep|timeout|column|python3?\s+-(?:c\b|\s|$)|"
                     r"python3?\s*<<|node\s+-e)")
# words that name something, digits and all: a file, a path, a pattern between slashes, a column, a year looked for
_NAMED = re.compile(r"(?<=['\",\s!])/[^/\n]*[A-Za-z][^/\n]*/|(?<![\w-])[A-Za-z_~./][\w./~-]*|"
                    r"(?<![\w-])\d[\w-]*[./][\w./-]*[A-Za-z][\w./-]*|(?<=\s)-f\s*\d+|\$\d+|(?<!NR)(?<!NR )==\s*\d+")
_PARTS = re.compile(r"""(?:'[^']*'|"(?:\\.|[^"\\])*"|[^|;&\n'"]|['"])+?(?=[|;&\n]|\Z)|[|;&\n]""")       # a pipe in quotes splits nothing


def look_shape(script: str) -> str:
    """The look with the numbers that only pick a part of a file taken out: `od -c m.py | sed -n '8,9p'` and '9,10p' are
    one look, lease_7.txt and lease_8.txt are two. What a look prints cannot tell that: leases share most of their text,
    and `grep -c` answers 1 for each."""
    out, code = [], False
    for part in _PARTS.findall(re.sub(r"(?m)(?:^|(?<=\s))#.*$", "", script or "")):
        code = code or bool(re.match(r"\s*(?:python3?|node)\b", part) and _WINDOW.match(part))    # the lines of an inline script
        if code or _WINDOW.match(part):
            at, kept = 0, []
            for m in _NAMED.finditer(part):
                kept += [re.sub(r"\d+", "#", part[at:m.start()]), m.group(0)]
                at = m.end()
            part = "".join(kept) + re.sub(r"\d+", "#", part[at:])
        else:
            part = re.sub(r"(?<!\S)(-[A-Za-z]*|-[ABCm]\s+)\d+\b", r"\1#", part)                  # grep -A3, ls -1
        out.append(part)
    return "".join(out)


_RANGE = re.compile(r"(?<![\w.])(\d+)\s*([,:])\s*(\d+)")
_HEAD = re.compile(r"\bhead\s+(?:-n\s*|-)(\d+)")
_TAIL = re.compile(r"\btail\s+(?:-n\s*|-)?(\+?)(\d+)")
_ONE = re.compile(r"\bsed\s+-n\s+['\"]?(\d+)p|\bNR\s*==\s*(\d+)")


def window_of(script: str) -> tuple[int, int] | None:
    """The part of a file a look shows, as (first, last): sed -n '41,80p', head -80 | tail -40, lines[40:80]."""
    m = _RANGE.search(script or "")
    if m:
        first, last = int(m.group(1)), int(m.group(3))
        return (first + 1, last) if m.group(2) == ":" else (first, last)
    m = _ONE.search(script or "")
    if m:
        return int(m.group(1) or m.group(2)), int(m.group(1) or m.group(2))
    h, t = _HEAD.search(script or ""), _TAIL.search(script or "")
    if h and t:
        n, k = int(h.group(1)), int(t.group(2))
        if t.group(1):                                        # tail -n +41 | head -40
            return k, k + n - 1
        return (n - k + 1, n) if h.start() < t.start() else None
    return None


def is_next_part(script: str, lines: set[str], shown: list) -> bool:
    """The look showed a part of the file that none of the looks in `shown` did, whatever words the parts share."""
    w = window_of(script)
    return bool(w and lines and w[0] <= w[1] and all(w[0] > b or w[1] < a for a, b in shown))


# ---------- after an edit that failed ----------
_PATCHED = re.compile(r"(?m)^\*\*\* (?:Update|Add|Delete) File: (.+?)\s*$|^\*\*\* Move to: (.+?)\s*$")


def edited(c: dict) -> set[str]:
    """The names of the files an edit call changes."""
    a = args_of(c)
    names = [x or y for x, y in _PATCHED.findall(str(a.get("input") or a.get("patch") or ""))]
    names += [str(a.get(k)) for k in ("path", "file_path") if a.get(k)]
    return {re.split(r"[\\/]", n)[-1] for n in names}


_EDITS = ("apply_patch", "edit", "edit_file", "write_file", "create_file", "notebook_edit", "edit_office_file")
_LOOKS_UP = re.compile(r"\A(?:get|list|search|read|find|fetch|lookup)(?:(?:_|-)(?!(?:.*[_-])?(?:create|update|replace|delete|send|set|add)(?:[_-]|\Z)).*)?\Z|"
                       r"\Aoffice_job_status\Z", re.I)


def needs_failed_edit(c: dict, failed: set[str], looks: bool) -> bool:
    """False for a call that has no use for the edit that failed: it only looks something up, or it edits another file.
    Every other call may be built on that edit without naming the file: a site published through a connected app, a deck
    made from the price list, a check, a commit."""
    short = str((c.get("function") or {}).get("name") or "").rsplit("__", 1)[-1]
    if looks or _LOOKS_UP.search(short):
        return False
    if short not in _EDITS or not failed:
        return True
    return any(n in json.dumps(args_of(c), ensure_ascii=False) for n in failed)


# ---------- the model's own rework of a deck ----------
_REVISES = ("revise_slides", "revise_deck")


def _limit(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name) or default)
    except ValueError:
        return default


def _base(path) -> str:
    return re.split(r"[\\/]", str(path or ""))[-1].lower()


def _cap_said(n: int, what: str, short: str) -> str:
    return (f"[meshpool] {what} already been reworked {n} times in this turn, so {short} was not run. Stop editing: "
            "deliver it as it is, and in your answer list what is still open (for example a short last line on a title) "
            "so the user can say which of those to fix next.")


def rework_refusal(tally: dict, turn: int, short: str, args: dict) -> str:
    """Edita, 0.0.29: a deck the engine made in 14 minutes was then revised 16 times by the model itself, 51 minutes in
    all. So the slides of one deck are redone at most so often in one turn, and a deck built in this turn (the build ran
    its own reviews) fewer times still. Counted by deck, since a person may ask for one change in each of twelve letters,
    ten corrections in a budget or a new slide on each of three topics: those are the request, not rework of it."""
    if tally.get("turn") != turn:
        tally.clear()
        tally.update(turn=turn, built=None, n={}, fixed={})
    if short == "make_deck":
        tally["built"] = (tally["built"] or set()) | ({_base(args["save_as"])} if args.get("save_as") else set())
        return ""
    if short not in _REVISES + ("edit_office_file",):
        return ""
    deck = _base(args.get("deck") or args.get("path") or args.get("file"))
    built = tally["built"]
    own = built is not None and (not deck or deck in built or (not built and deck.endswith((".pptx", ".ppt"))))
    if own:
        # times the model may rework a deck it built in the same turn (default 2)
        after = _limit("MH_DECK_FIXES_AFTER_BUILD", 2)
        tally["fixed"][deck] = tally["fixed"].get(deck, 0) + 1
        if after and tally["fixed"][deck] > after:
            return _cap_said(tally["fixed"][deck] - 1, "The deck was built in this turn and has", short)
    if short in _REVISES:
        # times the slides of one deck are redone in one turn before the next is refused (default 8)
        lim = _limit("MH_DECK_EDITS_PER_TURN", 8)
        tally["n"][deck] = tally["n"].get(deck, 0) + 1
        if lim and tally["n"][deck] > lim:
            return _cap_said(tally["n"][deck] - 1, f"{deck or 'This deck'} has", short)
    return ""


def deck_built(tally: dict, names) -> None:
    """The names an engine gave the deck it finished: what the model does to these is rework of its own build."""
    if tally.get("built") is not None:
        tally["built"] |= {_base(n) for n in names if str(n).lower().endswith((".pptx", ".ppt"))}


# ---------- tracked changes written as XML ----------
# a whole opening tag, as it stands in a file: a pattern that looks for one ("<w:ins [^>]*>") or takes it out is not that
_NEW_REVISION = re.compile(r"""<w:(?:ins|del)(?:\s+w:\w+=\\?["'][^"'\[\]*]*\\?["'])*\s*>(?!["']\s*,\s*(?:''|""))|"""
                           r"""<w:(?:ins|del)\s[^>\[\]*\n]{0,200}>\s*<w:(?:r|t|delText)\b|"""        # its number put together in code
                           r"""(?:OxmlElement|makeelement|SubElement|Element)\([^)\n]{0,200}?(?:w:|\})(?:ins|del)\b""")
_WRITES = re.compile(r"\.write\(|writestr|(?<!['\"\w=\]*?/-])>\s*[\w./~$'\"]|sed\s+-i|\.save\(|ZipFile\([^)]*['\"][wa]['\"]")


def writes_revision(name: str, text: str) -> bool:
    """A call that writes a new tracked change into a file as raw XML. Listing, accepting or rejecting the ones that are
    there is not: edit_office_file has no step for that."""
    return bool(_NEW_REVISION.search(text) and (name in ("write_file", "edit", "apply_patch") or _WRITES.search(text)))


# ---------- notes: the call ran, this is worth knowing ----------
_OFFICE_FILE = re.compile(r"\.(?:xlsx|xlsm|xls|docx|doc|pptx|ppt)\b", re.I)
_READ = re.compile(r"\bunzip\b(?!\s+-\w*[dl])|sharedStrings\.xml|word/document\.xml|ppt/slides/|xl/worksheets/|"
                   r"\bload_workbook\b|\bDocument\(\s*[^)\s]|\bPresentation\(\s*[^)\s]")
_OUT = re.compile(r"\.save\(|savefig|\bto_\w+\(|writestr|\.write\(|open\([^)]*['\"][wax]b?\+?['\"]|\bcat\s*>|\btee\b|\bextract(?:all)?\(|"
                  r"\bwrite_(?:text|bytes)\(|\bunzip\b[^\n;&|]*\s-d\s|\bos\.rename\(|\bshutil\.|"
                  r">\s*['\"]?[^\s|;&<>]+\.(?:png|pdf|xlsx|docx|pptx|csv|html|json|txt|md)\b", re.I)
_LOAD = re.compile(r"\b(?:load_workbook|Document|Presentation)\(\s*([^,)\s][^,)]*)")
_SAVE = re.compile(r"\.save\(\s*([^,)]+)")
_KIND = {".xlsx": "workbook", ".xlsm": "workbook", ".docx": "document", ".pptx": "deck"}


def rewrites_office_file(script: str) -> bool:
    """A script that opens an office file and then saves it under the same name. A new file that is saved and opened
    again to check it is not one."""
    def norm(x: str) -> str:
        return re.split(r"[\\/]", x.strip().strip("'\""))[-1]
    loads = {}
    for m in _LOAD.finditer(script):
        loads.setdefault(norm(m.group(1)), m.start())
    return any(loads.get(norm(m.group(1)), len(script)) < m.start() for m in _SAVE.finditer(script))


def script_note(script: str, offered, said: set) -> str:
    """Chat mode: a file read or changed with a script where a tool does it without a question to the person (Maya: her
    price list was read with "cat; cp; unzip" behind an approval card; Lina: "freeze the top row" rewrote her workbook).
    Said once a chat each. `offered` gives a tool's full name, "" when the chat does not have it."""
    if "edit" not in said and rewrites_office_file(script):
        tool = offered("__edit_office_file")
        if tool:
            said.add("edit")
            return (f"\n\n[meshpool] A script saved the user's file again. That is right for what {tool} has no step for "
                    "(a chart, sorting, a style), but a script can drop what its library does not read, such as shapes "
                    "and some pictures: check that they are still there. For new text, a cell, a row, a sheet, a frozen "
                    f"row or a column width use {tool}: it keeps the rest of the file as it is and Undo can put it back.")
    if "read" not in said and _OFFICE_FILE.search(script) and _READ.search(script) and not _OUT.search(script):
        tool = offered("__read_document")
        if tool:
            said.add("read")
            return (f"\n\n[meshpool] To see what is in a Word, Excel or PowerPoint file, {tool} needs no approval from "
                    "the user (`sheet` and `range` pick cells of a workbook). A script is right for working something out.")
    return ""


def other_file_note(args: dict, asked: str) -> str:
    """The person asked for one kind of file and this edit changed another (Ferrari: asked for a deck, it spent two hours
    on the workbook's formulas). The change may be part of the request, so it is made, and the reply has to name it."""
    from meshpool_harness.agent import tidy as TD
    path = str(args.get("path") or "")
    kind = _KIND.get(os.path.splitext(path)[1].lower())
    if not kind or not TD.enabled():
        return ""
    exts, names = TD.asked([asked])
    wanted = sorted({_KIND[e] for e in exts if e in _KIND})
    if not wanted or kind in wanted or _base(path) in names:
        return ""
    return (f"\n\n[meshpool] The user's message asks for a {' and a '.join(wanted)}, and this changed {os.path.basename(path)}. If "
            "they did not ask for that, make no more changes to it: go on with what they asked for, and say in your "
            "reply what you changed and why.")
