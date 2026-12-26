"""Seeing what a reply changed, in the words of the file, and putting back one change, one file or all of them.

Built on the chat's Checkpoints (checkpoints.py), which already keep every file as it was before and after each reply.
The conversation is never touched, and nothing waits for an answer: the edits are in the files, this is for looking.

    review(cp, turn=None) -> {"files": [...], "note": ""}            turn None: everything the chat changed, to look at
    put_back(cp, turn, path=None, change=None, again=False)
        -> {"put_back": [paths], "kept": [paths], "notes": [sentences], "why": {path: code}}
        change: that one; path: that file; neither: every file. again: take a put back back (the agent's change returns).

How a change goes back. As long as the file holds what the agent left, the result is worked out from the agent's own
version and the list of changes put back so far, so the order never matters and the last one gives the old file byte
for byte. When the person (or a later reply) has edited the file since, only this change is made in the file as it is
now, and only if its spot still reads as the agent left it; otherwise it is kept and named. Taking a put back back works
the same way, with the two versions the other way round.

Replies build on each other: what goes back in one goes back in the before and after of the later ones too (_remember),
and before a file is worked out from a reply's own version, that version must still explain what is on disk (_explains).
Without both, putting back a change of reply 2 would bring back one the person had put back in reply 1.

Kept in the turn's record (turns.json): "left" {path: [before, after]} as the reply left it, and "back" {path: [ids]}.
The turn's "post" follows what is on disk, so Undo of the reply does not take meshpool's own write for the person's."""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import threading
import time
from collections import OrderedDict

from meshpool_harness import checkpoints as CP
from meshpool_harness import fsio
from meshpool_harness.review_ooxml import Conflict, align
from meshpool_harness.review_words import Change, Deck, Document

SHOWN = 300                    # changes listed for one file; the rest are counted
CLIP = 4000                    # letters of one side of a change
MAX_LINES = 60_000
KINDS = {".docx": "document", ".docm": "document", ".dotx": "document", ".xlsx": "workbook", ".xlsm": "workbook",
         ".xltx": "workbook", ".pptx": "deck", ".pptm": "deck", ".potx": "deck"}
WHY = {
    "edited": "it was edited after this reply, so what is there now was left as it is",
    "busy": "meshpool is working on it now. Try again when it has finished",
    "unsaved": "its earlier version was not saved, so it was left as it is",
    "shared": CP.AMBIGUOUS_NOTE,
    "locked": "it could not be written. Close it in other apps and try again",
    "earlier": "an earlier change to the same place was put back too. Undo that one first",
    "linked": "another change of this reply uses it. Put that one back first, or the whole file",
    "whole": "this change can only go back with the whole file",
}


# ---- text --------------------------------------------------------------------------------------------------------------------
class Text:
    kind = "text"

    def __init__(self, old: bytes, new: bytes):
        self.a, self.b = self._lines(old), self._lines(new)
        if len(self.a) + len(self.b) > MAX_LINES:
            raise ValueError("too long to compare")
        self.changes = []
        for st in _runs(self.a, self.b):
            i1, i2, j1, j2 = st
            w = {"type": "lines", "from": j1 + 1, "to": max(j2, j1 + 1)} if j2 > j1 else {"type": "lines", "from": i1 + 1, "to": i2}
            self.changes.append(Change(w, self._show(self.a[i1:i2]), self._show(self.b[j1:j2]), self._back(i1, i2, j1, j2)))

    @staticmethod
    def _lines(data: bytes) -> list:
        return data.decode("utf-8", "surrogateescape").splitlines(keepends=True)

    @staticmethod
    def _show(lines) -> str:
        return "".join(lines).rstrip("\r\n").encode("utf-8", "surrogateescape").decode("utf-8", "replace")

    def _back(self, i1, i2, j1, j2):
        def back(now):
            if now.at is None:
                now.at = [None] * len(self.b)
                keys = [x[1] for x in now.lines]
                for st in align(self.b, keys, pairs=False):
                    if st[0] == "same":
                        now.at[st[1]] = now.lines[st[2]]
            mine = now.at[j1:j2]
            if any(x is None for x in mine):
                raise Conflict()
            pos = {id(x): k for k, x in enumerate(now.lines)}
            spots = [pos.get(id(x), -1) for x in mine]
            if spots and (spots[0] < 0 or spots != list(range(spots[0], spots[0] + len(spots)))):
                raise Conflict()                                  # something of the person's stands between these lines
            if spots:
                k = spots[0]
            else:
                before, after = (now.at[j1 - 1] if j1 else None), (now.at[j1] if j1 < len(self.b) else None)
                if before is not None and id(before) in pos:
                    k = pos[id(before)] + 1
                elif after is not None and id(after) in pos:
                    k = pos[id(after)]
                elif not self.b and not now.lines:
                    k = 0
                else:
                    raise Conflict()
            now.lines[k:k + len(spots)] = [[0, x] for x in self.a[i1:i2]]
        return back

    def open(self, data: bytes):
        now = _TextNow()
        now.lines, now.at = [[0, x] for x in self._lines(data)], None
        return now


class _TextNow:
    def save(self) -> bytes:
        return "".join(x[1] for x in self.lines).encode("utf-8", "surrogateescape")


def _runs(a, b) -> list:
    import difflib
    return [o[1:] for o in difflib.SequenceMatcher(None, a, b, autojunk=len(a) + len(b) > 5000).get_opcodes() if o[0] != "equal"]


# ---- comparing two versions -----------------------------------------------------------------------------------------------------
_CACHE: OrderedDict = OrderedDict()
_LOCK = threading.RLock()


def kind_of(path: str) -> str:
    return KINDS.get(os.path.splitext(path)[1].lower(), "")


def compare(path: str, a: bytes, b: bytes):
    """The comparison of two versions of a file, or None when it can only be put back whole (a picture, a PDF, a
    damaged document). Every change carries an id that stays the same while others are put back."""
    kind = kind_of(path)
    key = (kind, hashlib.sha1(a).hexdigest(), hashlib.sha1(b).hexdigest())
    with _LOCK:
        if key in _CACHE:
            _CACHE.move_to_end(key)
            return _CACHE[key]
    try:
        if kind == "workbook":
            from meshpool_harness.review_cells import Workbook as Kind
        elif kind:
            Kind = Document if kind == "document" else Deck
        elif b"\0" in a[:8000] or b"\0" in b[:8000]:
            return None
        else:
            Kind = Text
        got = Kind(a, b)
    except Exception as e:  # noqa: BLE001 - a file that cannot be read is listed, and goes back whole
        CP.swallowed(e, "review_edits.compare")
        got = None
    if got is not None:
        if not got.changes:                                       # something changed, and none of it is words
            got.changes = [Change({"type": "look"})]
        for i, c in enumerate(got.changes):
            c.id = f"{i + 1}-" + hashlib.sha1(json.dumps([c.where, c.before, c.after], sort_keys=True).encode("utf-8", "replace")).hexdigest()[:10]
    with _LOCK:
        _CACHE[key] = got
        while len(_CACHE) > 12:
            _CACHE.popitem(last=False)
    return got


def _undo(cmp, data: bytes, todo: list, back: set) -> tuple:
    """`data` with the changes in `todo` put back -> (bytes, {those that could not be: why}). `back`: put back earlier."""
    rank = {"look": 2, "rows": 1, "columns": 1}
    todo, failed = sorted(todo, key=lambda c: rank.get(c.where["type"], 0)), {}
    while True:
        now = cmp.open(data)
        now.back, now.done, now.todo = back, set(), set(todo) - set(failed)
        again = False
        for c in todo:
            if c in failed:
                continue
            try:
                if c.back is None:
                    raise Conflict("whole")
                c.back(now)
                now.done.add(c)
            except Exception as e:  # noqa: BLE001 - a piece that cannot be written is left alone and named
                if not isinstance(e, Conflict):
                    CP.swallowed(e, "review_edits._undo")
                failed[c] = getattr(e, "why", "edited")
                if c.where["type"] not in ("cell", "paragraph", "lines"):   # many pieces: it may have stopped half way
                    again = True
                    break
        if again:
            continue
        if not now.done:
            return data, failed
        if hasattr(cmp, "finish"):
            cmp.finish(now)
        return (now.save() if hasattr(now, "save") else now.pkg.save()), failed


def _keys(cmp, turned=False) -> dict:
    """The changes of a comparison by what they are, so the same ones are found in another comparison: of the same two
    versions the other way round (turned), or of both after an earlier change was put back in them."""
    names = {c.after: c.before for c in cmp.changes if c.where["type"] == "sheet" and c.where.get("was")}
    out, seen = {}, {}
    for c in cmp.changes:
        w = c.where
        moved = (w.get("was"), w.get("n")) if w["type"] == "slide" and w.get("was") else ()
        sheet = w.get("sheet") if turned else names.get(w.get("sheet"), w.get("sheet"))
        k = (w["type"], w.get("part"), w.get("what"), w.get("in"), "" if moved or w["type"] == "sheet" and w.get("was") else sheet,
             *((c.after, c.before) if turned else (c.before, c.after)), moved[::-1] if turned else moved)
        seen[k] = seen.get(k, 0) + 1
        out[(k, seen[k])] = c
    return out


def _turned(p, da, db, cmp) -> tuple:
    """The comparison the other way round, and which change of it takes each change of `cmp` back in."""
    rev = compare(p, db, da)
    there = _keys(rev, turned=True) if rev is not None else {}
    return rev, {c: there[k] for k, c in _keys(cmp).items() if k in there}


def _redo(p, da, db, cmp, data, todo, back) -> tuple:
    """`data` with changes that were put back made again -> as _undo. `back`: all that is put back in it."""
    rev, of = _turned(p, da, db, cmp)
    lost = {c: "whole" for c in todo if c not in of}
    if rev is None or len(lost) == len(todo):
        return data, lost
    new, failed = _undo(rev, data, [of[c] for c in todo if c in of], {of[c] for c in cmp.changes if c not in back and c in of})
    return new, lost | {c: failed[of[c]] for c in todo if c in of and of[c] in failed}


def _build(p, da, db, cmp, want: set) -> tuple:
    """The file with the changes `want` (ids) put back and all others kept, worked out from the agent's version -> as
    _undo. What cannot be taken out of that version on its own is left out from the start: the old file, with the changes
    that are kept made in it."""
    if want >= {c.id for c in cmp.changes}:
        return da, {}
    if not want:
        return db, {}
    data, failed = _undo(cmp, db, [c for c in cmp.changes if c.id in want], set())
    if failed:
        other, lost = _redo(p, da, db, cmp, da, [c for c in cmp.changes if c.id not in want], set(cmp.changes))
        if not lost:
            return other, {}
    return data, failed


def _alike(p, x: bytes, y: bytes) -> bool:
    """Two files that say the same, however they were written."""
    if x == y:
        return True
    cmp = compare(p, x, y)
    return cmp is not None and len(cmp.changes) == 1 and cmp.changes[0].where["type"] == "look" and cmp.changes[0].back is None


def _reads_as(cp, p, v, w) -> bool:
    """Two recorded versions say the same, though a put back in a later reply wrote one of them another way."""
    x, y = _bytes(cp, v), _bytes(cp, w)
    return x is not None and y is not None and _alike(p, x, y)


# ---- reading ----------------------------------------------------------------------------------------------------------------------
def _bytes(cp, v) -> bytes | None:
    """The stored contents of a recorded value; None when they were never stored or are lost."""
    if v is None:
        return b""
    try:
        return cp._get(CP._sha(v)) if CP._stored(v) else None
    except CP.MissingObject:
        return None


def _turn(cp, n) -> dict:
    t = next((x for x in cp._load()["turns"] if x["n"] == int(n)), None)
    if t is None:
        raise ValueError("No such turn.")
    return t


def _shown(t: dict, p: str) -> list:
    """[before, after] of a file as the reply left it, whatever was put back since."""
    got = (t.get("left") or {}).get(p)
    return list(got) if got else [(t.get("pre") or {}).get(p), (t.get("post") or {}).get(p)]


def _entry(cp, path: str, a, b, back=(), ambiguous=False) -> dict:
    out = {"path": path, "kind": kind_of(path) or "other", "status": CP._status(a, b), "changes": [], "more": 0}
    if ambiguous:
        out["shared"] = True
    if not kind_of(path):
        x = _bytes(cp, a if b is None else b)
        if x is not None and b"\0" not in x[:8000]:
            out["kind"] = "text"
    if a is None or b is None:
        out["state"] = "put_back" if back else "kept"
        return out
    da, db = _bytes(cp, a), _bytes(cp, b)
    cmp = compare(path, da, db) if da is not None and db is not None and da != db else None
    if cmp is None:
        out["state"] = "put_back" if back else "kept"
        return out
    out["kind"] = cmp.kind
    told = {}
    if cmp.kind == "workbook":
        from meshpool_harness import review_moved
        try:
            told = review_moved.tell(cmp)
        except Exception as e:  # noqa: BLE001 - the names of the cells and what followed: the list stands without them
            CP.swallowed(e, "review_edits._entry")
    for c in cmp.changes[:SHOWN]:
        e = {"id": c.id, "where": c.where, "before": c.before[:CLIP], "after": c.after[:CLIP],
             "state": "put_back" if c.id in back else "kept"}
        if len(c.before) > CLIP or len(c.after) > CLIP:
            e["clipped"] = True
        out["changes"].append(e | {k: v for k, v in c.facts.items() if v} | (told.get("names") or {}).get(c.id, {}))
    out["more"] = max(0, len(cmp.changes) - SHOWN)
    if told.get("moved"):
        rows = review_moved.since(told["moved"], set(back), _bytes(cp, cp._value_of(path, store=True))) if back else told["moved"]
        out["moved"], out["moved_more"] = rows[:review_moved.MOST], max(0, len(rows) - review_moved.MOST) + told["more"]
    out["state"] = "put_back" if all(c.id in back for c in cmp.changes) else "kept"
    return out


def review(cp, turn=None) -> dict:
    """What a reply (or, with no number, the whole chat) changed, file by file. Writes nothing."""
    turns = cp._load()["turns"]
    if turn is not None:
        t = _turn(cp, turn)
        if t.get("pruned"):
            return {"files": [{"path": c["path"], "kind": "other", "status": c.get("status") or "modified", "changes": [], "more": 0,
                               "state": "kept"} for c in t.get("changed") or []], "note": "old"}
        cp._pre_post(t)
        if "before" in t:                                         # a record of an old version: looked at, not put back
            pre, post = cp._pre_post(t)
            return {"files": [_entry(cp, p, pre.get(p), post[p]) for p in sorted(post)], "note": "old"}
        amb = {c["path"] for c in t.get("changed") or [] if c.get("ambiguous")}
        back, files = t.get("back") or {}, []
        for p in sorted(set(t.get("post") or {}) | set(t.get("left") or {})):
            a, b = _shown(t, p)
            if a != b:
                files.append(_entry(cp, p, a, b, back.get(p) or (), p in amb))
        return {"files": files, "note": "", **cp.aside([t])}
    a, b = {}, {}
    for t in sorted(turns, key=lambda x: x["n"]):
        if t.get("pruned"):
            continue
        try:
            pre, post = cp._pre_post(t, live=True)
        except ValueError:
            continue
        for p in post:
            a.setdefault(p, pre.get(p))
            b[p] = post[p]
    return {"files": [_entry(cp, p, a[p], b[p]) for p in sorted(b) if a[p] != b[p]], "note": "",
            **cp.aside([t for t in turns if not t.get("pruned")])}


# ---- putting back -------------------------------------------------------------------------------------------------------------------
def put_back(cp, turn, path=None, change=None, again=False) -> dict:
    out: dict = {"put_back": [], "kept": [], "notes": [], "why": {}, "deleted": [], "restored": [], "done": {}}
    with cp._lk:
        t = _turn(cp, turn)
        if cp.disabled:
            raise ValueError(cp.disabled)
        if t.get("pruned") or "before" in t:
            raise ValueError("This reply is too old to put its changes back.")
        if not cp._done(t):
            raise ValueError("This reply is still being written. Wait for it to finish.")
        paths = [p for p in sorted(set(t.get("post") or {}) | set(t.get("left") or {})) if _shown(t, p)[0] != _shown(t, p)[1]]
        if path is not None:
            path = str(path).replace("\\", "/")
            if path not in paths:
                raise ValueError("This reply did not change that file.")
            paths = [path]
        elif change is not None:
            raise ValueError("Say which file the change is in.")
        cut = {c["path"] for c in t.get("changed") or [] if c.get("ambiguous")}
        for p in paths:
            try:
                why, data = ("shared", None) if p in cut else _one(cp, t, p, change, again, out)
            except CP._Newer:
                why, data = "edited", None
            except OSError as e:
                CP.swallowed(e, "review_edits.put_back")
                why, data = "locked", None
            out.pop("seen", None)
            if data:
                out["put_back"].append(p)
            if why:
                out["kept"].append(p)
                out["why"][p] = why
                out["notes"].append(f"{p}: {WHY[why]}.")
        if out["put_back"]:
            if change is None and not again:
                _empty_folders(cp, t)
            cp._dirty = True
            cp._flush()
            cp._save_cache(True)
    return out


def _busy(cp, p: str, cur) -> bool:
    """The reply being written now has changed this file, or is changing it."""
    o = cp._open_turn()
    if o is None:
        return False
    if p in (o.get("post") or {}) or p in cp.writing:
        return True
    return any(not (CP._same(CP._val(w["before"], p), cur) or CP._val(w["before"], p) == cur) for w in cp.windows if w.get("before") is not None)


def _one(cp, t, p, change, again, out) -> tuple:
    """Put back one file, or one change in it -> (why something was kept, whether anything went back)."""
    a, b = _shown(t, p)
    left = (t.get("post") or {}).get(p)                           # what is on disk if nobody else touched it
    out["seen"] = cp.seen(p)
    cur = cp._value_of(p, store=True)
    if cur is not None and not CP._hashed(cur):
        return "unsaved", False
    if _busy(cp, p, cur):
        return "busy", False
    da, db = _bytes(cp, a), _bytes(cp, b)
    if (b if again else a) is not None and (db if again else da) is None:
        return "unsaved", False
    back = set((t.get("back") or {}).get(p) or [])
    cmp = compare(p, da, db) if a is not None and b is not None and da is not None and db is not None and da != db else None
    exact = CP._same(cur, left)
    same = exact or cmp is not None and None not in (cur, left) and _reads_as(cp, p, cur, left)
    #                                                               nobody edited it since, and what this reply left (less
    mine = same and _explains(cp, p, a, b, da, db, cmp, back, left)     # what was put back) is what is there
    if cmp is None or (cmp.changes[0].where["type"] == "look" and len(cmp.changes) == 1 and cmp.changes[0].back is None):
        ids = {c.id for c in cmp.changes} if cmp else {"all"}
        if change is not None and change not in ids:
            raise ValueError("That change is not in this reply.")
        goal, v = (db, b) if again else (da, a)
        if bool(back) != again:
            return "", True                                       # it is that way already
        if not mine:
            return ("", _note_back(cp, t, p, ids, again, out)) if CP._same(cur, v) else ("earlier" if again and same else "edited", False)
        now = _write(cp, p, goal if v is not None else None, v, cur, out, keep=not exact)
        _remember(cp, t, p, set() if again else ids, now, cur)
        _said(out, p, cmp.changes if cmp else [], again)
        if a is None:
            out["done"][p] = {"all": "the new file is there again" if again else "the new file is gone again"}
        return "", True
    by = {c.id: c for c in cmp.changes}
    if change is not None and change not in by:
        raise ValueError("That change is not in this reply.")
    pick = ({change} if change is not None else set(by)) & (back if again else set(by) - back)
    if not pick:
        return "", True
    if mine:
        want = back - pick if again else back | pick
        data, failed = _build(p, da, db, cmp, want)
        if failed and again:
            return "edited", False
        v = a if want == set(by) else b if not want else None
        whys, want = {c.id: w for c, w in failed.items()}, want - {c.id for c in failed}
        done = (pick & want) if not again else pick
        if not done:
            return next(iter(whys.values()), "edited"), False
        if set(whys) - pick:                                      # one put back before cannot be kept back beside this one
            return "linked", False
        now = _write(cp, p, data, v, cur, out, keep=not exact)
    else:
        if cur is None:
            return "earlier" if again and same else "edited", False
        data = _bytes(cp, cur)
        if data is None:
            try:
                data = (cp.root / p).read_bytes()
            except OSError:
                return "unsaved", False
        todo, was = [by[i] for i in by if i in pick], {by[i] for i in back if i in by}
        try:
            data, failed = _redo(p, da, db, cmp, data, todo, was) if again else _undo(cmp, data, todo, was)
        except Exception as e:  # noqa: BLE001 - the file as it is now cannot be read: it is left alone
            CP.swallowed(e, "review_edits._one")
            return "edited", False
        whys = {c.id: "edited" if w == "whole" else w for c, w in failed.items()}
        done = pick - set(whys)
        if not done:
            why = next(iter(whys.values()))
            return "earlier" if again and same and why == "edited" else why, False
        want = back - done if again else back | done
        now = _write(cp, p, data, None, cur, out, keep=True)
    _remember(cp, t, p, want, now, cur, cmp=cmp, done=[by[i] for i in by if i in done], before={by[i] for i in back if i in by}, again=again)
    _said(out, p, [by[i] for i in by if i in done], again)
    return next(iter(whys.values()), ""), True


def _explains(cp, p, a, b, da, db, cmp, back: set, left) -> bool:
    """The reply's own version, less what was put back of it, is what it left behind. Not so when an earlier reply had a
    change put back that could not be followed here: then nothing may be worked out from that version."""
    if cmp is None:
        return CP._same(left, a if back else b)
    if CP._same(left, b if not back else a if len(back) == len(cmp.changes) else None):
        return True
    data = _bytes(cp, left) if left is not None else None
    if data is None:
        return False
    new, failed = _build(p, da, db, cmp, back)
    return not failed and _alike(p, new, data)


SETTING = {"freeze": "the frozen rows and columns", "view": "the view", "rules": "the conditional formatting", "lists": "the lists to pick from",
           "filter": "the filter", "links": "the links", "protect": "the protection", "print": "the print settings", "tab": "the tab color",
           "hide": "the hidden state", "tables": "the tables", "names": "the named cells", "order": "the order of the sheets",
           "page": "the page layout", "size": "the slide size"}


def _said(out, p, changes, again) -> None:
    out["done"][p] = {c.id: fact(c, again) for c in changes[:40]}


def fact(c, again=False) -> str:
    """One change in a few words, for the agent."""
    w, one = c.where, lambda s: " ".join(s.split())[:120]
    at = {"cell": f"{w.get('sheet')} {w.get('ref')}", "row": f"{w.get('sheet')} row {w.get('n')}", "column": f"{w.get('sheet')} column {w.get('ref')}",
          "rows": f"rows of {w.get('sheet')}", "columns": f"columns of {w.get('sheet')}", "sheet": f"sheet {w.get('sheet')}",
          "chart": f"chart on {w.get('sheet')}", "picture": f"picture on {w.get('sheet')}", "slide": f"slide {w.get('n')}",
          "paragraph": f"paragraph {w.get('n')}", "table": f"table {w.get('n')}", "lines": f"line {w.get('from')}", "look": "the look",
          "comment": "comment" + (f" on {w.get('sheet')} {w.get('ref')}" if w.get("ref") else ""),
          "setting": SETTING.get(w.get("what"), "something else") + (f" of {w['sheet']}" if w.get("sheet") else "")}[w["type"]]
    old, new = (c.after, c.before) if again else (c.before, c.after)
    return at + (f' is "{one(old)}" again, not "{one(new)}"' if old and new else f': "{one(new)}" is gone again' if new else f': "{one(old)}" is there again' if old else " is as it was")


def _note_back(cp, t, p, ids, again, out) -> bool:
    """The file already holds what was asked for (the person deleted a new file themselves): only the record changes."""
    _set_back(t, p, set() if again else ids)
    out["done"][p] = {}
    return True


def _write(cp, p, data, value, cur, out, keep: bool):
    """Write (or, with None, delete) one file and return its recorded value. keep: what is there now is not in the
    history, so a copy is put in the backup folder first."""
    f = cp.root / p
    if not cp._inside(f.parent) or f.is_symlink():
        raise OSError("behind a link that points outside the project")

    def last():                                                  # the person saved it since it was read
        if cp.seen(p) != out["seen"] and not CP._same(cp._value_of(p, store=False), cur):
            raise CP._Newer()
    if keep and f.is_file():
        dst = cp.store / "undone" / time.strftime("%Y%m%d-%H%M%S") / p
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
        cp._trim_backups()
    if data is None:
        last()
        f.unlink(missing_ok=True)
        out["deleted"].append(p)
    else:
        f.parent.mkdir(parents=True, exist_ok=True)
        fsio.atomic_write_bytes(f, data, fsync=False, mode=CP._mode(value) or CP._mode(cur), keep_links=True, last=last)
        out["restored"].append(p)
    return _adopt(cp, p)


def _adopt(cp, p):
    """The value of a file meshpool has just written for the person, booked to no reply: scans that are running take it
    for what was there before they began."""
    cp._load_cache().pop(p, None)
    cp._cache_dirty = True
    now = cp._value_of(p, store=True)
    CP.note_foreign_write(cp.root, p, str(cp.store), shared=cp.shared)
    for w in cp.windows:
        if w.get("before") is not None:
            if now is None:
                w["before"].pop(p, None)
            else:
                w["before"][p] = now
    return now


def _set_back(t, p, ids) -> None:
    rec = t.setdefault("back", {})
    if ids:
        rec[p] = sorted(ids)
    else:
        rec.pop(p, None)


def _remember(cp, t, p, want, now, cur, cmp=None, done=(), before=frozenset(), again=False) -> None:
    """Write down what was put back (or, with again, came back), here and in the later replies that built on this file:
    their Undo, their lists and what is worked out from them must all start from the file as it is without it."""
    da, db = (_bytes(cp, v) for v in _shown(t, p))
    t.setdefault("left", {}).setdefault(p, _shown(t, p))
    _set_back(t, p, want)
    whole = cmp is None or (want and len(want) == len(cmp.changes))
    for c in t.get("changed") or []:
        if c["path"] == p:
            c.pop("back", None)
            if want and whole:
                c["back"] = True
    known: dict = {}

    def follow(v):
        """(the recorded version v with the same put back made in it, whether that worked)."""
        if CP._same(v, cur):
            return now, True
        if v is None or cmp is None or not done:
            return v, False
        if v not in known:
            known[v] = v, False
            data = _bytes(cp, v)
            with contextlib.suppress(Exception):
                new, failed = (_redo(p, da, db, cmp, data, list(done), set(before)) if again else _undo(cmp, data, list(done), set(before))) if data is not None else (None, True)
                if not failed:
                    sha = hashlib.sha1(new).hexdigest()
                    cp._put(sha, new)
                    known[v] = sha + ":" + v.partition(":")[2], True
        return known[v]
    own = (t.get("post") or {}).get(p)
    t["post"][p] = follow(own)[0]
    for x in cp._load()["turns"]:
        if x["n"] <= t["n"] or p not in (x.get("post") or {}) or not cp._done(x):
            continue
        a, b = (x.get("pre") or {}).get(p), x["post"][p]
        shown = _shown(x, p)
        na, nb = follow(a)[0], follow(b)[0]
        if (na, nb) != (a, b):
            x["pre"][p], x["post"][p] = na, nb
            _follow_list(cp, x, p, shown, [follow(v) for v in shown] if cmp is not None else [])


def _follow_list(cp, x, p, shown: list, moved: list) -> None:
    """A later reply's list starts from the file an earlier change was put back in, with the same changes and the same
    ones put back. When that cannot be told, it stays as the reply left it (and _explains keeps it from being used)."""
    left, back = [v for v, _ok in moved], set((x.get("back") or {}).get(p) or [])
    if moved and all(ok for _v, ok in moved) and None not in left + shown and left[0] != left[1]:
        old, new = (compare(p, _bytes(cp, v[0]) or b"", _bytes(cp, v[1]) or b"") for v in (shown, left))
        if old is not None and new is not None:
            there = _keys(new)
            of = {c.id: there[k].id for k, c in _keys(old).items() if k in there}
            if back <= set(of):
                x.setdefault("left", {})[p] = left
                _set_back(x, p, {of[i] for i in back})
                return
    x.setdefault("left", {}).setdefault(p, shown)


def _empty_folders(cp, t) -> None:
    """Folders the reply made go once nothing is in them."""
    for d in sorted(t.get("dirs") or [], reverse=True):
        f = cp.root / d
        if f.is_dir() and not f.is_symlink() and cp._inside(f.parent):
            with contextlib.suppress(OSError):
                f.rmdir()


# ---- totals after a put back ---------------------------------------------------------------------------------------------------------
def fill_values(cp, turn, paths) -> list:
    """A workbook that had a cell put back has no stored results in the formulas that depend on it. Calculate them on a
    copy (LibreOffice, some seconds: call this in the background) and store them, unless the file changed meanwhile."""
    from meshpool_harness import xl_values
    done = []
    for p in paths:
        f = cp.root / p
        if kind_of(p) != "workbook" or not f.is_file():
            continue
        was = cp._value_of(p, store=True)
        tmp = cp.store / f"fill-{os.getpid()}-{time.time_ns()}{f.suffix}"
        try:
            shutil.copy2(f, tmp)
            if not xl_values.fill(tmp, timeout=90, most=100_000):
                continue
            data = tmp.read_bytes()
            with cp._lk:
                if not CP._same(cp._value_of(p, store=True), was) or _busy(cp, p, was):
                    continue
                seen = cp.seen(p)
                if not CP._same(cp._value_of(p, store=False), was):
                    continue

                def last(p=p, seen=seen):
                    if cp.seen(p) != seen:
                        raise CP._Newer()
                fsio.atomic_write_bytes(f, data, fsync=False, mode=CP._mode(was), keep_links=True, last=last)
                now = _adopt(cp, p)
                for x in cp._load()["turns"]:
                    for side in ("pre", "post"):
                        if CP._same((x.get(side) or {}).get(p), was) and (side == "post" or x["n"] > int(turn)):
                            x[side][p] = now
                cp._dirty = True
                cp._flush()
            done.append(p)
        except (OSError, CP._Newer) as e:
            CP.swallowed(e, "review_edits.fill_values")
        finally:
            tmp.unlink(missing_ok=True)
    return done
