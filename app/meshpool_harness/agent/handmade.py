"""What the person changed by hand stays, whatever the model writes.

The person corrects a phone number in letter.md in their own editor and asks for a friendlier greeting. A model that still
has the old text in its head writes the whole file again, and the correction is gone: with an edit tool, with a script,
with `cat > letter.md`. The write tools refuse a file that changed since it was read; a command does not know.

So the text files a chat has read or written are remembered as the model last saw them. When one has changed by the time
of the next call, that change is the person's. If the call then writes the file without the model having seen the change,
both changes are put together: the person's words where only the person changed something, the model's where only the
model did. Where both changed the same words the model's stand, because that is what was asked for, and the person is told.
Nothing here asks, refuses, or calls a model.
"""
from __future__ import annotations

import difflib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

CAP, FILES = 400_000, 60
_BACK = re.compile(r"(?i)\b(?:undo|revert|restore|roll(?:ed)? back|go back|put (?:it |them |that )?back|the (?:old|original|earlier|previous) (?:version|text|one))\b|"
                   r"تراجع|ارجع|رجّ?ع|النسخة (?:القديمة|الأصلية|السابقة)")
_NAME = re.compile(r"[^\s\"'`<>|;&()=,]+\.\w{1,8}\b")
_QUOTED = re.compile(r"(?=\"([^\"\n]{1,200}\.\w{1,8})\"|'([^'\n]{1,200}\.\w{1,8})')")
_TOKEN = re.compile(r"\s+|\w+|[^\w\s]")


@dataclass
class State:
    seen: dict = field(default_factory=dict)     # path -> (stamp, the text as the model last saw or left it)
    hand: dict = field(default_factory=dict)     # path -> (that text, the person's text)
    kept: dict = field(default_factory=dict)     # file name -> what was kept or lost, for the reply


def _stamp(p: Path):
    try:
        st = p.stat()
        return (st.st_mtime_ns, st.st_size) if st.st_size <= CAP else None
    except OSError:
        return None


def _read(p: Path) -> str | None:
    try:
        data = p.read_bytes()
        return None if b"\0" in data[:4000] else data.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def named(root, args: str) -> list[Path]:
    """The project's text files a call names, whatever tool it is."""
    out, base = [], os.path.realpath(root)
    text = str(args or "").replace("\\\"", '"').replace("\\\\", "\\").replace("\\n", "\n")[:20000]
    names = [m[0] for m in _NAME.finditer(text)] + [m[1] or m[2] for m in _QUOTED.finditer(text)]
    for n in dict.fromkeys(names[:200]):
        p = os.path.realpath(os.path.join(base, os.path.expanduser(n)))
        if p.startswith(base + os.sep) and os.path.isfile(p) and p not in out:
            out.append(p)
    return [Path(p) for p in out[:12]]


def before(st: State, busy: bool = False) -> None:
    """Right before a call: a remembered file that is different now was changed by the person."""
    for p, (stamp, text) in list(st.seen.items()):
        now = _stamp(Path(p))
        if now == stamp:
            continue
        new = _read(Path(p)) if now else None
        if new is None or busy:                      # gone, too large, or a program of the chat's own is still running
            st.seen.pop(p), st.hand.pop(p, None)
            continue
        if new != text:
            st.hand[p] = (st.hand.get(p, (text,))[0], new)
        st.seen[p] = (now, new)


def after(st: State, root, args: str, out: str, wrote=(), known: str = "", asked: str = "") -> str:
    """Right after a call: put the person's changes back into a file the call wrote without them. A note for the model,
    or ""."""
    notes = []
    for p, (base, person) in list(st.hand.items()):
        q = Path(p)
        new = _read(q)
        if new is None:                              # deleted, moved: not a write over it
            st.hand.pop(p)
            continue
        if new == person:
            if _knows(base, person, str(out)):       # it has read the new version: what it writes next is meant
                st.hand.pop(p)
            continue
        st.hand.pop(p)
        if _knows(base, person, known) or _BACK.search(asked or "") or _asked_back(base, person, asked):
            continue
        text, clash = merge(base, person, new)
        if text != new:
            try:
                _write(q, text)
            except OSError:
                st.kept[q.name] = "lost"
                continue
        st.kept[q.name] = "part" if clash else "kept"
        if text != new or clash:
            notes.append(f"{q.name}: the user had changed it by hand since you last read it. Their changes were kept and yours were added" +
                         ("; where both changed the same words, yours stand" if clash else "") + ". Read the file again before you change it.")
    for p in [*st.hand, *st.seen, *map(str, wrote or ()), *map(str, named(root, args))]:
        q = Path(p)
        stamp = _stamp(q)
        if stamp and (p not in st.seen or st.seen[p][0] != stamp):
            text = _read(q)
            if text is not None:
                st.seen[p] = (stamp, text)
    while len(st.seen) > FILES:
        st.seen.pop(next(iter(st.seen)))
    return ("\n[meshpool] " + " ".join(notes)) if notes else ""


def _write(p: Path, text: str) -> None:
    with open(p, "r+b") as f:                        # the same file: its rights, its links and its owner stay
        data = text.encode("utf-8")
        f.write(data)
        f.truncate(len(data))


def _tokens(text: str) -> list:
    """Words, spaces and marks, line by line: a run of empty lines is as many tokens as lines."""
    return [t for x in text.splitlines(True) for t in _TOKEN.findall(x)]


def _hunks(a: list, b: list) -> list:
    return [(i1, i2, b[j1:j2]) for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op != "equal"]


def _knows(base: str, person: str, seen: str) -> bool:
    """One of the person's changed lines stands in what the model was shown."""
    if not seen:
        return False
    old = set(base.splitlines())
    lines = [x.strip() for x in person.splitlines() if x not in old and len(x.strip()) >= 3]
    return any(x in seen for x in lines)


def _asked_back(base: str, person: str, asked: str) -> bool:
    """The request names the words the person had replaced: they are wanted."""
    a = _tokens(base)
    if len(a) > 40_000 or not asked:
        return False
    words = ["".join(a[i1:i2]).strip() for i1, i2, _ in _line_hunks(base, person)]
    return any(len(w) >= 3 and w in asked for w in words)


def _line_hunks(base: str, new: str) -> list:
    """What changed as (from, to, new tokens) in the tokens of base, found by lines first and by words inside them."""
    a, b = base.splitlines(True), new.splitlines(True)
    pos, at = [0], 0
    for x in a:
        at += len(_TOKEN.findall(x))
        pos.append(at)
    out = []
    for i1, i2, lines in _hunks(a, b):
        ta, tb = _tokens("".join(a[i1:i2])), _tokens("".join(lines))
        if len(ta) * len(tb) > 4_000_000:
            out.append((pos[i1], pos[i2], tb))
        else:
            out += [(pos[i1] + s, pos[i1] + e, t) for s, e, t in _hunks(ta, tb)]
    return out


def merge(base: str, person: str, model: str) -> tuple[str, bool]:
    """(both changes to base put together, whether they met in the same words: the model's stand there)."""
    toks = _tokens(base)
    theirs, mine = _line_hunks(base, person), _line_hunks(base, model)
    if sum(e - s for s, e, _ in mine) > 0.6 * max(1, len(toks)):
        return model, any(t not in [m[2] for m in mine] for _, _, t in theirs)      # written anew: there is nothing to put together
    clash, take = False, list(mine)
    for s, e, t in theirs:
        met = [m for m in mine if (s < m[1] and m[0] < e) or (s == m[0] and (s == e or m[0] == m[1])) or (m[0] == m[1] and s < m[0] < e)]
        if not met:
            take.append((s, e, t))
        elif any(m != (s, e, t) for m in met):
            clash = True
    out, at = [], 0
    for s, e, t in sorted(take, key=lambda h: (h[0], h[1])):
        out += toks[at:s] + t
        at = max(at, e)
    return "".join(out + toks[at:]), clash


def line(st: State, arabic: bool = False) -> str:
    """The sentence for the person, once: "Your own changes in letter.md were kept."."""
    kept = [n for n, v in st.kept.items() if v == "kept"]
    part = [n for n, v in st.kept.items() if v != "kept"]
    st.kept = {}
    out = []
    if kept:
        out.append(f"تعديلاتك في {'، '.join(kept)} محفوظة." if arabic else f"Your own changes in {', '.join(kept)} were kept.")
    if part:
        out.append(f"بعض تعديلاتك في {'، '.join(part)} حلّ محلها النص الجديد، ويمكنك استعادتها بالتراجع." if arabic else
                   f"Some of your own changes in {', '.join(part)} were replaced by the new text; Undo brings them back.")
    return " ".join(out)
