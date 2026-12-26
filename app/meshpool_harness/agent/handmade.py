"""What the person changed by hand is not lost without a word, whatever the model writes.

The person corrects a phone number in letter.md in their own editor and asks for a friendlier greeting. A model that still has the
old text in its head writes the whole file again, or runs the script again that built it, and the correction is gone.

The app knows what it left in each file: Undo keeps that on disk after every turn, also when the app is opened again
(checkpoints.py). What differs from it when the next turn begins is the person's. After each call and at the end of the turn every
piece of it is looked for in the file: lines, cells, slides, table cells, notes, chart figures, comments, formats, and what they took out
(agent/content.py). The model is told as soon as one is missing, in the answer of that call. One that is still missing at the
end is told to the person, with their version saved beside the file. The app never puts texts together, never says that something was
kept, and does not guess whether the loss was meant: that it is not there is true either way.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from meshpool_harness.agent import content as C

FILES, TOTAL = 60, 40_000_000                    # files a chat keeps an eye on, and the bytes of them it holds
NOTE = "\n[meshpool] "
MARK = " (your version"                          # in the name of a saved copy; tidy.py and the checks leave it alone


@dataclass
class Theirs:
    """One time the person changed a file: the text before, their file, and what they did."""
    base: bytes
    data: bytes
    edits: list


@dataclass
class State:
    turn: object = None                          # the turn that `files` belongs to
    seen: dict = field(default_factory=dict)     # path -> (stamp, bytes) as the last call left the file
    files: dict = field(default_factory=dict)    # path -> [Theirs]
    during: dict = field(default_factory=dict)   # path -> what the person changed while this turn ran
    told: set = field(default_factory=set)       # what the model was told of already
    lost: list = field(default_factory=list)     # (file name, [(edit, what stands there now)], names of the saved copies), for the reply


def _stamp(p):
    try:
        st = os.stat(p)
        return (st.st_mtime_ns, st.st_size) if st.st_size <= (C.OFFICE_CAP if _ext(p) in C.OFFICE else C.CAP) else None
    except OSError:
        return None


def _ext(p) -> str:
    return os.path.splitext(str(p))[1].lower()


def _bytes(p) -> bytes | None:
    try:
        return Path(p).read_bytes()
    except OSError:
        return None


def _theirs(base: bytes | None, data: bytes | None, ext: str) -> Theirs | None:
    if base is None or data is None or base == data:
        return None
    got = C.edits(C.atoms(base, ext), C.atoms(data, ext))
    return Theirs(base, data, got) if got else None


def named(root, args: str) -> list[Path]:
    """The project's files whose names stand in the arguments of a call, whatever tool it is."""
    from meshpool_harness.agent.outcome import files_of
    import json
    try:
        text = args + "\n" + json.dumps(json.loads(args), ensure_ascii=False)       # a name written with escapes
    except (ValueError, TypeError):
        text = str(args)
    text = text[:200_000]
    return [p.resolve() for p in files_of(root)[0] if p.name in text][:12]


def begin(st: State, turn, cp=None) -> None:
    """The first step of a turn: what the person did to the chat's files since the app last wrote them."""
    if st.turn is not None and st.turn == turn:
        return
    st.turn, st.files, st.during, st.told = turn, {}, {}, set()
    left = cp.left() if cp is not None else {}   # {path: [(what the app left, what it found there next time), ...]}
    for p, pairs in left.items():
        now = _bytes(p) if _stamp(p) else None
        if now is None:
            continue
        here, ext, found = C.atoms(now, _ext(p)), _ext(p), []
        for base, then in pairs:
            t = _theirs(base, now if then is None else then, ext)
            if t and then is not None:           # an older edit counts while it is still in the file
                a, b = C.atoms(t.base, ext), C.atoms(t.data, ext)
                t = Theirs(t.base, now, [e for e in t.edits if C.undone(e, a, b, here or []) is None])
            if t and t.edits:
                found.append(t)
        if found:
            st.files[p] = found
        st.seen[p] = (_stamp(p), now)
    for p, (stamp, data) in list(st.seen.items()):
        if p not in left and _stamp(p) != stamp:         # a file the chat only read, or one Undo does not know
            t = None if cp is not None and cp.own_stamps.get(p) == _stamp(p) else _theirs(data, _bytes(p), _ext(p))
            if t:
                st.files[p] = [t]
            _look(st, p)


def _look(st: State, p: str) -> None:
    stamp = _stamp(p)
    st.seen.pop(p, None)
    data = _bytes(p) if stamp else None
    if data is not None:
        st.seen[p] = (stamp, data)
        while len(st.seen) > FILES or len(st.seen) > 1 and sum(len(d) for _, d in st.seen.values()) > TOTAL:
            st.seen.pop(next(iter(st.seen)))


def before(st: State, busy: bool = False, own=None) -> None:
    """Right before a call: a file that is not as the last call left it was changed by the person while the turn runs. busy: a program
    of the chat's own is still running, so it may have been that. own: stamps of the writes meshpool made itself."""
    for p, (stamp, data) in list(st.seen.items()):
        now = _stamp(p)
        if now == stamp:
            continue
        t = None if busy or not now or (own or {}).get(p) == now else _theirs(data, _bytes(p), _ext(p))
        if t:
            st.files.setdefault(p, []).append(t)
            st.during.setdefault(p, []).extend(t.edits)
        _look(st, p)


def missing(t: Theirs, p, now: bytes | None = None) -> list:
    """[(edit, what stands there instead)] of the person's edits that are not in the file."""
    ext = _ext(p)
    final = C.atoms(_bytes(p) if now is None else now, ext)
    a, b = C.atoms(t.base, ext), C.atoms(t.data, ext)
    if final is None or a is None or b is None:
        return []
    return [(e, got) for e in t.edits for got in [C.undone(e, a, b, final)] if got is not None]


def after(st: State, root, args: str, wrote=()) -> str:
    """Right after a call: a note for the model when that call took out what the person had changed, or ""."""
    notes = []
    for p, ts in list(st.files.items()):
        if p in st.seen and _stamp(p) == st.seen[p][0]:
            continue
        gone = [(e, got) for t in ts for e, got in missing(t, p) if (p, e) not in st.told]
        if gone:
            st.told |= {(p, e) for e, _ in gone}
            notes.append(f"{Path(p).name} had been changed by the user outside this chat, and this step took that out again: "
                         + "; ".join(f"the user's {e.kind} was {_q(e.now)}, it is {_q(got)} now" if e.now else f"the user had taken out {_q(e.was)}, and it is back" for e, got in gone[:6])
                         + ". Unless the user asked for that, put the user's text in again now, together with your own change.")
    for p in {*st.seen, *st.files, *(os.path.realpath(os.path.join(root, str(w))) for w in wrote or ()), *map(str, named(root, args))}:
        if p not in st.seen or _stamp(p) != st.seen[p][0]:
            _look(st, p)
    return (NOTE + " ".join(notes)) if notes else ""


def _q(t: str) -> str:
    return f"\"{t.strip()[:160]}\"" if t else "(nothing)"


def copies(st: State) -> list[tuple[str, list, bytes, Path]]:
    """(the file, what is missing, the person's version, where it is saved: beside the file, under a free name)."""
    out: list = []
    for p, ts in st.files.items():
        q = Path(p)
        if not q.is_file():
            continue
        gone = [(t, missing(t, p)) for t in ts]
        for i, (t, lost) in enumerate(gone):
            later = [u for u, _ in gone[i + 1:]]
            if not lost or any(not missing(Theirs(t.base, t.data, [e for e, _ in lost]), p, u.data) for u in later):
                if lost and later:               # a later version of theirs has it all: one copy is enough
                    gone[-1][1].extend(x for x in lost if x not in gone[-1][1])
                continue
            copy, k = q.with_name(f"{q.stem}{MARK}){q.suffix}"), 2
            while copy.exists() and copy.read_bytes() != t.data or any(copy == c for *_, c in out):
                copy, k = q.with_name(f"{q.stem}{MARK} {k}){q.suffix}"), k + 1
            out.append((p, lost, t.data, copy))
    return out


def finish(st: State, where=None) -> None:
    """At the end of the turn: what is still missing is saved, so nothing the person wrote is gone."""
    for p, lost, data, copy in copies(st) if where is None else where:
        try:
            copy.write_bytes(data)
            name = copy.name
        except OSError:
            name = ""
        st.lost.append((Path(p).name, lost, name))
    st.files, st.during = {}, {}


def line(st: State, lang: str = "en") -> str:
    """The sentences for the person, once: whose change it is, what it was, what stands there now and where theirs is."""
    from meshpool_harness.agent.outcome import joined, say, shown
    out = []
    for name in dict.fromkeys(n for n, _, _ in st.lost):
        lost = [x for n, xs, _ in st.lost if n == name for x in xs]
        parts = []
        for e, got in lost:
            a, b = (shown(e.kind, e.name, t, lang) for t in C.around(e.now, got if got and e.now else ""))
            parts.append(say("had removed", lang, b=shown(e.kind, e.name, " ".join(e.was.split())[:90], lang)) if not e.now
                         else say("had both", lang, a=a, b=b) if got and e.kind not in ("format", "picture") else say("had added", lang, a=a))
        out.append(say("yours", lang, f=name, v=joined(parts, lang)))
        saved = [c for n, _, c in st.lost if n == name and c]
        if saved:
            out.append(say("saved", lang, v=("\u060c " if lang == "ar" else ", ").join(saved)))
    st.lost = []
    return " ".join(out)
