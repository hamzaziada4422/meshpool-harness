"""What was changed outside the chat is not lost without a word, whatever the model writes.

The person corrects a phone number in letter.md in their own editor and asks for a friendlier greeting. A model that still
has the old text in its head writes the whole file again, and the correction is gone: with an edit tool, with a script,
with `cat > letter.md`. The write tools refuse a file that changed since it was read; a command does not know.

So the text of the files a chat has read or written is remembered as the model last saw it. When one is different at the
next call, that change came from outside. It is lost when two facts come together: the model's own calls carry most of the
OLD text (it wrote the file from memory; `sed`, an added line or a script that opens the file do not), and the file then
has the old lines and not the new ones. The model is told at once, in the answer of that call, and puts it right itself.
What is still missing at the end of the turn is saved beside the file and the person is told. The app never puts texts
together, and nothing here asks, refuses, or calls a model. Word, Excel and PowerPoint files are compared by their text.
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
OFFICE, OFFICE_CAP = {".docx", ".xlsx", ".xlsm", ".pptx"}, 800_000      # reading a larger workbook takes seconds
NOTE = "\n[meshpool] "
MARK = " (your version"                             # in the name of a saved copy; tidy.py and the checks leave it alone
_GIT = re.compile(r"(?:^|[\s;&|(\"'])git\s+(?:-\S+\s+(?:\S+\s+)?)*(?:checkout|restore|reset|stash|revert|pull|merge|rebase|switch|apply|am|cherry-pick)\b")
_BACK = re.compile(r"(?i)\b(?:undo|revert|discard|reset|restore|roll(?:ed)? back|go back|put (?:it |them |that )?back|"
                   r"the (?:old|original|earlier|previous) (?:version|text|one))\b|تراجع|ارجع|رجّ?ع|النسخة (?:القديمة|الأصلية|السابقة)")
_NAME = re.compile(r"[^\s\"'`<>|;&()=,]+\.\w{1,8}\b")
_QUOTED = re.compile(r"(?=\"([^\"\n]{1,200}\.\w{1,8})\"|'([^'\n]{1,200}\.\w{1,8})')")
_TOKEN = re.compile(r"\s+|\w+|[^\w\s]")


@dataclass
class State:
    seen: dict = field(default_factory=dict)     # path -> (stamp, the text as the model last saw or left it)
    hand: dict = field(default_factory=dict)     # path -> (that text, the text changed outside, its bytes)
    said: dict = field(default_factory=dict)     # path -> what the model's calls carried since that change
    lost: dict = field(default_factory=dict)     # path -> the outside versions a write took out, not put right yet
    kept: dict = field(default_factory=dict)     # file name -> "kept", or the name of the saved copy, for the reply
    what: dict = field(default_factory=dict)     # file name -> (their lines that are missing, the old ones that are back)
    ever: set = field(default_factory=set)       # every path changed outside this chat so far
    skip: dict = field(default_factory=dict)     # path -> stamp of a file that cannot be compared


def _stamp(p: Path):
    try:
        st = p.stat()
        return (st.st_mtime_ns, st.st_size) if st.st_size <= (OFFICE_CAP if p.suffix.lower() in OFFICE else CAP) else None
    except OSError:
        return None


def _read(p: Path) -> str | None:
    if p.suffix.lower() in OFFICE:
        from meshpool_harness.agent.outcome import _text
        t = _sheet(p) if p.suffix.lower() in (".xlsx", ".xlsm") else _text(p)
        return t if t and len(t) <= CAP else None
    try:
        data = p.read_bytes()
        return None if b"\0" in data[:4000] else data.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _sheet(p: Path) -> str | None:
    """A workbook with one line for each row, the cells as they were typed."""
    try:
        from openpyxl import load_workbook
        wb = load_workbook(p, read_only=True)
        try:
            out, size = [], 0
            for ws in wb.worksheets:
                for r in ws.iter_rows(values_only=True):
                    row = "\t".join(str(v) for v in r if v is not None)
                    size += len(row) + 1
                    if size > CAP:
                        return None
                    out.append(row)
            return "\n".join(out)
        finally:
            wb.close()
    except Exception:  # noqa: BLE001 - what cannot be read is not compared
        return None


def _flat(args: str) -> str:
    """The text in a call's arguments."""
    try:
        v = json.loads(args or "{}")
    except ValueError:
        return str(args)
    out = []

    def walk(x):
        if isinstance(x, dict):
            [walk(y) for y in x.values()]
        elif isinstance(x, list):
            [walk(y) for y in x]
        elif x is not None:
            out.append(str(x))
    walk(v)
    return "\n".join(out)


def named(root, args: str) -> list[Path]:
    """The project's text files a call names, whatever tool it is."""
    out, base = [], os.path.realpath(root)
    text = _flat(args)[:20000]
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
            st.said.pop(p, None)
            st.hand[p] = (text, new, Path(p).read_bytes())
            st.ever.add(p)
        st.seen[p] = (now, new)


def after(st: State, root, args: str, out: str, wrote=(), known: str = "", asked: str = "") -> str:
    """Right after a call: a file the model wrote from memory over a change from outside. A note for the model, or ""."""
    notes = []
    call = _flat(args) if st.hand else ""
    git = bool(_GIT.search(call))
    for p, (base, person, data) in list(st.hand.items()):
        q = Path(p)
        st.said[p] = (st.said.get(p, "") + "\n" + call)[-2 * CAP:]
        new = _read(q)
        back = came_back(base, person, new) if new is not None else None
        if p in st.lost and new is not None:
            if not back:
                st.kept[q.name] = "kept"             # the model put it right itself
                _drop(st, p)
                continue
        elif new is None or (git and new != person and not _carries(st.said[p], base, new)) or _knows(base, person, str(out), whole=True) \
                or _knows(base, person, call) or _knows(base, person, known) or _BACK.search(asked or "") or _asked_back(base, asked, person):
            _drop(st, p)                             # gone or moved; git put another version there on purpose; or the
            continue                                 # model has the new version, or is to bring back the old: it is meant
        if new == person or not back:
            continue
        if not _carries(st.said[p], base, new):
            continue                                 # it worked on the file as it is: an old line that is there again was meant
        if data not in st.lost.setdefault(p, []):
            st.lost[p].append(data)
        gone, came = back
        notes.append(f"{q.name} had been changed outside this chat since you last read it, and what you wrote brings the old text back. "
                     f"Old: {_show(came)} New: {_show(gone)} If the user did not ask for the old text, put the new text in again now, "
                     "together with your own change.")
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


def _drop(st: State, p: str) -> None:
    for d in (st.hand, st.lost, st.said):
        d.pop(p, None)


def _lines(text: str) -> set[str]:
    """The lines that say something, without the marks around them."""
    return {x for x in (y.strip(" \t#*->|\"',;") for y in text.splitlines()) if len(re.findall(r"\w", x)) >= 3}


def _part(line: str, text: str) -> bool:
    return line in text or "\t" in line and all(c in text for c in line.split("\t"))


def _carries(said: str, base: str, new: str | None = None) -> bool:
    """The calls hold most of the old text that is in the file now: the model wrote it from memory."""
    old = list(_lines(base) & _lines(new) if new is not None else _lines(base))[:2000]
    return bool(old) and sum(_part(x, said) for x in old) >= 0.6 * len(old)


def _show(lines: list) -> str:
    return " / ".join(f"\"{x.strip()[:160]}\"" for x in lines[:4]) or "(nothing)"


def _knows(base: str, person: str, seen: str, whole: bool = False) -> bool:
    """The model was shown a line that was changed outside, or wrote it; whole: or was shown most of the file as it is."""
    if not seen:
        return False
    seen = re.sub(re.escape(NOTE.strip()) + r"[^\n]*", "", seen)      # not in a note of the app
    now = _lines(person)
    return any(_part(x, seen) for x in list(now - _lines(base))[:200]) or whole and _carries(seen, person)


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
    b, p, n = (Counter(y for y in x.splitlines() if re.search(r"\w", y)) for x in (base, person, new))      # not "}" or an empty line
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


def copies(st: State) -> list[tuple[str, bytes, Path]]:
    """What is still missing and where it is saved: beside the file, under a free name."""
    out = []
    for p, versions in st.lost.items():
        q = Path(p)
        for data in versions:
            copy, k = q.with_name(f"{q.stem}{MARK}){q.suffix}"), 2
            while copy.exists() and copy.read_bytes() != data or any(copy == c for _, _, c in out):
                copy = q.with_name(f"{q.stem}{MARK} {k}){q.suffix}")
                k += 1
            out.append((p, data, copy))
    return out


def finish(st: State, where=None) -> None:
    """At the end of the turn: what is still missing is saved, so nothing the person wrote is gone."""
    for p, data, copy in copies(st) if where is None else where:
        name, had = Path(p).name, st.kept.get(Path(p).name)
        base, person, _ = st.hand.get(p) or ("", "", b"")
        st.what[name] = came_back(base, person, _read(Path(p)) or "") or st.what.get(name)
        try:
            copy.write_bytes(data)
            st.kept[name] = f"{had}, {copy.name}" if had and had != "kept" else copy.name
        except OSError:
            st.kept.setdefault(name, "")
        _drop(st, p)


def _differs(gone: list, came: list, lang: str) -> str:
    """What the person had written and what is there instead, in the words of the two texts."""
    from meshpool_harness.agent.outcome import around, say
    out, came = [], list(came)
    for x in gone[:3]:
        y = max(came, key=lambda c: _near(x, c), default="")
        near = bool(y) and (_near(x, y) > 0.4 or len(gone) == len(came) == 1)
        if near:
            came.remove(y)
        a, b = ("; ".join(c.strip() for c in t.split("\t")) for t in (around(x, y) if near else (x[:90], "")))
        out.append(say("had both" if near else "had added", lang, a=a.rstrip("."), b=b.rstrip(".")))
    out += [say("had removed", lang, b=y.strip()[:90].rstrip(".")) for y in came[:3 - len(out)]]
    return ("\u061b " if lang == "ar" else "; ").join(out)


def line(st: State, lang: str = "en") -> str:
    """The sentences for the person, once: whose change it is, what it was and where it is now."""
    from meshpool_harness.agent.outcome import say
    out = []
    for n, v in st.kept.items():
        if v == "kept":
            out.append(say("yours kept", lang, f=n))
            continue
        out.append(say("yours", lang, f=n, v=_differs(*(st.what.get(n) or ([], [])), lang)).replace(": .", ".").replace(" : .", "."))
        if v:
            out.append(say("saved", lang, v=v))
    st.kept, st.what = {}, {}
    return " ".join(out)
