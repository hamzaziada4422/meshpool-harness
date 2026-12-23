"""What was changed outside the chat stays, whatever the model writes.

The person corrects a phone number in letter.md in their own editor and asks for a friendlier greeting. A model that still
has the old text in its head writes the whole file again, and the correction is gone: with an edit tool, with a script,
with `cat > letter.md`. The write tools refuse a file that changed since it was read; a command does not know.

So the text files a chat has read or written are remembered as the model last saw them. When one is different at the next
call, that change came from outside. If a later write brings the OLD lines back (and only then: a command that edits the
file as it is now keeps the change by itself), the model did not know. In plain prose, when the change stands in lines the
model did not touch, it is put back in. In every other case (the same words, code, data, a file too large to compare) the
model's text stays, the model is told what was lost, and if it is still missing at the end of the turn, the outside
version is saved beside the file and the person is told. Word, Excel and PowerPoint files are compared by their text and
never put together. Nothing here asks, refuses, or calls a model.
"""
from __future__ import annotations

import difflib
import json
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

CAP, FILES = 400_000, 60
OFFICE, OFFICE_CAP = {".docx", ".xlsx", ".xlsm", ".pptx"}, 3_000_000
PROSE = {".md", ".txt", ".markdown", ".rst", ".text", ""}
NOTE = "\n[meshpool] "
_GIT = re.compile(r"(?:^|[\s;&|(\"'])git\s")
_BACK = re.compile(r"(?i)\b(?:undo|revert|discard|reset|restore|roll(?:ed)? back|go back|put (?:it |them |that )?back|"
                   r"the (?:old|original|earlier|previous) (?:version|text|one))\b|تراجع|ارجع|رجّ?ع|النسخة (?:القديمة|الأصلية|السابقة)")
_NAME = re.compile(r"[^\s\"'`<>|;&()=,]+\.\w{1,8}\b")
_QUOTED = re.compile(r"(?=\"([^\"\n]{1,200}\.\w{1,8})\"|'([^'\n]{1,200}\.\w{1,8})')")
_TOKEN = re.compile(r"\s+|\w+|[^\w\s]")


@dataclass
class State:
    seen: dict = field(default_factory=dict)     # path -> (stamp, the text as the model last saw or left it)
    hand: dict = field(default_factory=dict)     # path -> (that text, the text changed outside)
    lost: dict = field(default_factory=dict)     # path -> the outside text a write took out, not put right yet
    kept: dict = field(default_factory=dict)     # file name -> "kept", or the name of the saved copy, for the reply
    ever: set = field(default_factory=set)       # every path changed outside this chat so far
    skip: dict = field(default_factory=dict)     # path -> stamp of a file that cannot be compared
    raw: dict = field(default_factory=dict)      # path of an Office file changed outside -> its bytes, for the copy


def _stamp(p: Path):
    try:
        st = p.stat()
        return (st.st_mtime_ns, st.st_size) if st.st_size <= (OFFICE_CAP if p.suffix.lower() in OFFICE else CAP) else None
    except OSError:
        return None


def _read(p: Path) -> str | None:
    if p.suffix.lower() in OFFICE:
        from meshpool_harness.agent.outcome import _text
        t = _text(p)
        return t if t and len(t) <= CAP else None
    try:
        data = p.read_bytes()
        return None if b"\0" in data[:4000] else data.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def named(root, args: str) -> list[Path]:
    """The project's text files a call names, whatever tool it is."""
    out, base = [], os.path.realpath(root)
    try:
        v = json.loads(args or "{}")
        flat = [x for y in (v.values() if isinstance(v, dict) else [v]) for x in (y if isinstance(y, list) else [y])]
        text = "\n".join(str(x) for x in flat)[:20000]
    except ValueError:
        text = str(args)[:20000]
    names = [m[0] for m in _NAME.finditer(text)] + [m[1] or m[2] for m in _QUOTED.finditer(text)]
    for n in list(dict.fromkeys([text.strip(), *names]))[:200]:
        if not n or len(n) > 400 or "\n" in n:
            continue
        p = os.path.realpath(os.path.join(base, os.path.expanduser(n)))
        if p.startswith(base + os.sep) and os.path.isfile(p) and p not in out:
            out.append(p)
    return [Path(p) for p in out[:12]]


def before(st: State, busy: bool = False, own=None) -> None:
    """Right before a call: a remembered file that is different now was changed outside this chat. own: path -> stamp of the
    last write meshpool made itself outside a call (results filled into a workbook)."""
    for p, (stamp, text) in list(st.seen.items()):
        now = _stamp(Path(p))
        if now == stamp:
            continue
        new = _read(Path(p)) if now else None
        if new is None or busy:                      # gone, too large, or a program of the chat's own is still running
            st.seen.pop(p)
            st.hand.pop(p, None)
            st.lost.pop(p, None)
            continue
        if new != text and (own or {}).get(p) != now:
            st.hand[p] = (st.hand.get(p, (text,))[0], new)
            st.lost.pop(p, None)
            st.ever.add(p)
            if Path(p).suffix.lower() in OFFICE:
                st.raw[p] = Path(p).read_bytes()
        st.seen[p] = (now, new)


def after(st: State, root, args: str, out: str, wrote=(), known: str = "", asked: str = "") -> str:
    """Right after a call: a file it wrote with the old lines in it again. A note for the model, or ""."""
    notes = []
    git = bool(_GIT.search(str(args or "")))
    for p, (base, person) in list(st.hand.items()):
        q = Path(p)
        new = _read(q)
        if new is None or (git and new != person) or _knows(base, person, str(out)):
            st.hand.pop(p)                           # deleted or moved; git put another version there on purpose; or the
            st.lost.pop(p, None)                     # model has read the new version: what it writes next is meant
            continue
        if new == person:
            continue
        back = came_back(base, person, new)
        if not back:
            if st.lost.pop(p, None) is not None:
                st.kept[q.name] = "kept"             # the model put it right itself
            continue
        if _knows(base, person, known) or _BACK.search(asked or "") or _asked_back(base, asked, person):
            st.hand.pop(p)
            st.lost.pop(p, None)
            continue
        text = put_in(base, person, new) if q.suffix.lower() in PROSE else None
        if text is not None and not came_back(base, person, text):
            try:
                _write(q, text)
                st.hand[p] = (new, text)             # what the model has in its head now, and the file as it is
                st.kept[q.name] = "kept"
                st.lost.pop(p, None)
                notes.append(f"{q.name} had been changed outside this chat since you last read it, and you wrote the old text back. "
                             "That change is in the file again, with yours. Read the file before you change it once more.")
                continue
            except OSError:
                pass
        st.lost[p] = person
        gone, came = back
        notes.append(f"{q.name} had been changed outside this chat since you last read it, and what you wrote brings the old text back. "
                     f"Old: {_show(came)} New: {_show(gone)} Put the new text in again, together with your own change.")
    for p in [*st.hand, *st.seen, *map(str, wrote or ()), *map(str, named(root, args))]:
        q = Path(p)
        stamp = _stamp(q)
        if stamp and st.skip.get(p) != stamp and (p not in st.seen or st.seen[p][0] != stamp):
            text = _read(q)
            if text is None:
                st.skip[p] = stamp                   # not text, or too much of it: not read again until it changes
                st.seen.pop(p, None)
            if text is not None:
                st.seen[p] = (stamp, text)
    while len(st.seen) > FILES:
        st.seen.pop(next(iter(st.seen)))
    return (NOTE + " ".join(notes)) if notes else ""


def _show(lines: list) -> str:
    return " / ".join(f"\"{x.strip()[:160]}\"" for x in lines[:4]) or "(nothing)"


def _write(p: Path, text: str) -> None:
    with open(p, "r+b") as f:                        # the same file: its rights, its links and its owner stay
        data = text.encode("utf-8")
        f.write(data)
        f.truncate(len(data))


def _knows(base: str, person: str, seen: str) -> bool:
    """One of the lines changed outside stands in what the model was shown (not in a note of the app)."""
    if not seen:
        return False
    seen = re.sub(re.escape(NOTE.strip()) + r"[^\n]*", "", seen)
    old = set(base.splitlines())
    return any(x.strip() in seen for x in person.splitlines() if x not in old and len(x.strip()) >= 3)


def _asked_back(base: str, asked: str, person: str) -> bool:
    """The request names words that were taken out: they are wanted."""
    if not asked:
        return False
    now = set(_TOKEN.findall(person))
    gone = [w for x in (Counter(base.splitlines()) - Counter(person.splitlines())) for w in _TOKEN.findall(x) if w not in now]
    return any(len(w) >= 3 and w in asked for w in gone[:200])


def came_back(base: str, person: str, new: str) -> tuple[list, list] | None:
    """(the outside lines that are missing in new, the old lines that are there again), or None when new was written from
    the text as it is now. By counting lines, so a large file costs no more than reading it."""
    b, p, n = (Counter(x.splitlines()) for x in (base, person, new))
    added, removed = p - b, b - p
    gone = [x for x in added if n[x] < p[x] and n[x] <= b[x]]
    came = [x for x in removed if n[x] > p[x]]
    if came:
        return gone, came
    if not gone:
        return None
    fresh = [x for x in n if x not in b and x not in p]
    if not removed:                                  # only lines added outside: missing, with nothing in their place
        small, was = len(gone) * len(fresh) <= 2500, [x for x in list(b)[:200] if x.strip()]
        for x in gone[:50] if small else []:         # unless the model wrote one of them anew: a line nearer to it than to any old one
            for y in fresh[:50]:
                if _near(x, y) > 0.6 and _near(x, y) > max((_near(z, y) for z in was), default=0):
                    return None
        return gone, []
    if len(gone) * len(fresh) > 2500:
        return None
    for x in gone[:50]:                              # neither line is there: the model changed it. From which of the two?
        for y in fresh[:50]:
            old = max((_near(r, y) for r in list(removed)[:50]), default=0)
            if old > 0.5 and old > _near(x, y):
                return [x], [y]
    return None


def _near(x: str, y: str) -> float:
    return difflib.SequenceMatcher(None, _TOKEN.findall(x[:1000]), _TOKEN.findall(y[:1000]), autojunk=False).ratio()


def put_in(base: str, person: str, new: str) -> str | None:
    """new with the outside change in it, when that is plain: whole lines whose old text stands in new just once and with the
    same neighbours, or one line in which the two changes are words apart. None when in doubt."""
    a, b, out = base.splitlines(True), person.splitlines(True), new.splitlines(True)
    if max(len(a), len(b), len(out)) > 3000:
        return None
    for op, i1, i2, j1, j2 in reversed(difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()):
        if op == "equal":
            continue
        lead, tail = a[max(0, i1 - 1):i1], a[i2:i2 + 1]
        want = [*lead, *a[i1:i2], *tail]
        spots = [k for k in range(len(out) - len(want) + 1) if out[k:k + len(want)] == want]
        if len(spots) == 1 and (lead or spots[0] == 0) and (tail or spots[0] + len(want) == len(out)):
            k = spots[0] + len(lead)
            out[k:k + i2 - i1] = b[j1:j2]
            continue
        if i2 - i1 != 1 or j2 - j1 != 1:
            return None
        near = [k for k, x in enumerate(out) if x not in a and _near(a[i1], x) > 0.5]
        merged = _both(a[i1], b[j1], out[near[0]]) if len(near) == 1 else None
        if merged is None:
            return None
        out[near[0]] = merged
    return "".join(out)


def _both(old: str, theirs: str, mine: str) -> str | None:
    """One line with both changes, when at least one unchanged word lies between them."""
    toks = _TOKEN.findall(old)
    if len(toks) > 600:
        return None

    def hunks(x):
        t = _TOKEN.findall(x)
        return [(i1, i2, t[j1:j2]) for o, i1, i2, j1, j2 in difflib.SequenceMatcher(None, toks, t, autojunk=False).get_opcodes() if o != "equal"]
    h1, h2 = hunks(theirs), hunks(mine)
    for s, e, _ in h1:
        for s2, e2, _ in h2:
            lo, hi = (e, s2) if s2 >= e else (e2, s)
            if (s < e2 and s2 < e) or not any(re.match(r"\w", t) for t in toks[lo:hi]):
                return None
    out, at = [], 0
    for s, e, t in sorted(h1 + h2, key=lambda h: h[:2]):
        out += toks[at:s] + t
        at = e
    return "".join(out + toks[at:])


def finish(st: State) -> None:
    """At the end of the turn: what is still missing is saved beside the file, so nothing the person wrote is gone."""
    for p, person in list(st.lost.items()):
        q = Path(p)
        copy, k = q.with_name(f"{q.stem} (your version){q.suffix}"), 2
        data = st.raw.get(p) or person.encode("utf-8")
        while copy.exists() and copy.read_bytes() != data:
            copy = q.with_name(f"{q.stem} (your version {k}){q.suffix}")
            k += 1
        try:
            copy.write_bytes(data)
            st.kept[q.name] = copy.name
        except OSError:
            st.kept[q.name] = ""
    st.lost.clear()
    st.hand.clear()
    st.raw.clear()


def line(st: State, arabic: bool = False) -> str:
    """The sentences for the person, once."""
    out = []
    for n, v in st.kept.items():
        if v == "kept":
            out.append(f"ما تغيّر في {n} خارج هذه المحادثة بقي كما هو." if arabic else f"What was changed in {n} outside this chat was kept.")
            continue
        out.append(f"النص الجديد في {n} لا يحتوي على ما تغيّر فيه خارج هذه المحادثة." if arabic else
                   f"The new text in {n} does not have what was changed in it outside this chat.")
        if v:
            out.append(f"تلك النسخة محفوظة باسم {v}." if arabic else f"That version is saved as {v}.")
    st.kept = {}
    return " ".join(out)
