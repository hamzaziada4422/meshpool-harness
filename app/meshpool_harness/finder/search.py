"""Search by meaning: which chats and files answer what was typed, and the passage that does.

A search is read word by word. Each word may be met by itself in another form, by the start of a longer word (the
person is still typing), by a word that means the same in either language, by a near meaning (less), or, when nobody
wrote it that way, by the word it is a slip of. A passage is scored by how much of the search it meets, rare words
counting more; the rest of its chat or file and its title help a little. What meets too little is not shown: a search
with no answer says so."""
from __future__ import annotations

import json
import math
import re
import sqlite3
from pathlib import Path

from meshpool_harness.finder import exact as E
from meshpool_harness.finder import index as I
from meshpool_harness.finder import language as L

ENOUGH = 0.45                              # the least part of the search a result must meet
OUTRIGHT = 0.6                             # one word at least is met by itself or by its meaning, not only by near ones,
ITSELF = 0.9                               # and by itself, or two are met, when another word is one nobody ever wrote ("zeppelin")
NEAR_BEST = 0.6                            # and at least this part of what the best result of its kind meets
CONTEXT = 0.55                             # a word met elsewhere in the same chat or file, not in the passage
UNKNOWN = 1.0                              # what an unknown word counts (a known rare one counts up to 1.25)
REPLY = 0.12                               # shown rather than the question before it, when both meet the search
CLOSE = 40                                 # chats, and files, read word by word
POOL = 500                                 # passages looked at closely
SHOW = 220                                 # characters of a shown passage


class _Word:
    """One word of the search: what may meet it and how well, and how much it counts."""

    def __init__(self, text: str, fs: tuple):
        self.text, self.forms = text, fs
        self.by: dict[str, float] = {}
        self.whole: set[str] = set()                                    # meanings of a longer term this word is part of
        for i, f in enumerate(fs):
            self.add(f, 1.0 if i == 0 else 0.9)
        self.unspaced = L.unspaced(text)
        start = text.removesuffix("'s").replace("'", "")                # as words are stored: "landlord's" is landlord
        self.start = start if len(start) >= 2 or self.unspaced else ""  # "invo" for invoice
        self.weight, self.unknown = 1.0, False

    def add(self, term: str, how: float) -> None:
        if term and how > self.by.get(term, 0):
            self.by[term] = how

    def met(self, terms, only=None) -> float:
        few, many = (self.by, terms) if len(self.by) <= len(terms) else (terms, self.by)
        best = max((self.by[t] for t in few if t in many and (only is None or t in only)), default=0.0)
        if only is not None:
            return best
        if best < 0.8 and self.start and any(t.startswith(self.start) and t[0] != L.MEANING for t in terms):
            best = 0.8
        return best


def _query(q: str, db) -> list[_Word]:
    lex = L.lexicon()
    ws = L.words(q, asked=True)[:24]
    fs = [L.forms(w) for w in ws]
    out = {i: _Word(w, fs[i]) for i, w in enumerate(ws) if not L.small(w) and not (L.unspaced(w) and w in ws[:i])}
    if not out:                                                         # only small words: search for them as typed
        out = {i: _Word(w, fs[i]) for i, w in enumerate(ws)}
    known = {t for w in out.values() for t in w.by
             if db.execute("SELECT 1 FROM terms WHERE term=?", (t,)).fetchone()}

    def meanings():
        has = lex.read(fs, ws)
        direct = {name for _, _, name in has}                           # said outright: not also counted as near something
        for a, b, name in has:
            for i in range(a, b):
                if i in out:
                    out[i].add(lex.code[name], 0.85)
                    for n in lex.inside.get(name, ()):                  # Turkey is met by Istanbul; Istanbul, less, by Turkey
                        out[i].add(lex.code[n], 0.8)
                    near = [lex.code[n] for n in (lex.near.get(name, set()) | {name.partition(".")[0]}) - direct]
                    for n in near:
                        out[i].add(n, 0.5)
                    if b - a > 1:
                        out[i].whole.update((lex.code[name], *near))
    meanings()
    slips = False
    for i, w in out.items():
        written = bool(known & set(w.by) or
                       (w.start and db.execute("SELECT 1 FROM terms WHERE term>=? AND term<? LIMIT 1", (w.start, w.start + "\uffff")).fetchone()))
        if _inside(w, written, db) or len(w.by) > len(w.forms) or written:
            continue
        w.unknown = True                                                # not the start of a word either
        first = w.forms[0][:1]
        pool = [t for (t,) in db.execute("SELECT term FROM terms WHERE term>=? AND term<?", (first, first + "\uffff"))]
        right = L.near_spelling(w.forms[0], pool) or L.near_spelling(w.forms[0], lex.stems)
        if right:
            w.add(right, ITSELF)                                        # a slip of the finger is the word itself
            w.unknown = False
            fs[i] = (*fs[i], right)
            slips = True
    if slips:
        meanings()
    total = max(1, db.execute("SELECT count(*) FROM passages").fetchone()[0])
    seen = {}
    for w in out.values():
        for t, how in w.by.items():
            if how >= 0.8 and t not in seen:
                r = db.execute("SELECT doc FROM terms WHERE term=?", (t,)).fetchone()
                seen[t] = r[0] if r else 0
        n = max((seen.get(t, 0) for t, how in w.by.items() if how >= 0.8), default=0)
        w.weight = 0.25 + min(1.0, math.log(1 + total / (1 + n)) / math.log(1 + total / 2 + 1))
        if not n and len(w.by) == len(w.forms):                         # nobody wrote it and it has no known meaning
            w.weight = UNKNOWN
    return list(out.values())


def _inside(w: _Word, written: bool, db) -> bool:
    """Longer words that hold this one anywhere: "4090" in RTX4090Ti, "contractor" in subcontractor, the last digits of
    a number. Short ones ("rent" in current) only when nobody wrote the word itself."""
    least = 3 if not written or re.search(r"\d", w.start) else 5
    subs = [s for s in dict.fromkeys((w.start, w.forms[0])) if len(s) >= least] if not w.unspaced else []
    if not subs:
        return False
    every, got = _all_words(db), set()
    for s in subs:
        at = every.find(s)
        while at >= 0:
            a, b = every.rfind("\n", 0, at) + 1, every.find("\n", at)
            if a < at:                                                  # at the start of a word is met anyway (_Word.start)
                got.add(every[a:b])
            at = every.find(s, b)
    for t in sorted(got, key=len)[:400]:
        w.add(t, 0.6 if written else 0.8)
    return bool(got)


_WORDS: list = [None, ""]                  # [state of the database file, every stored word, one a line]


def _all_words(db) -> str:
    """Read again only when the database has changed: over thousands of long chats it takes a tenth of a second."""
    st = I.file().stat()
    now = (str(I.file()), st.st_mtime_ns, st.st_size)
    if _WORDS[0] != now:
        _WORDS[:] = [now, "\n".join(t for (t,) in db.execute("SELECT term FROM terms") if t[0] != L.MEANING) + "\n"]
    return _WORDS[1]


def _match(words: list[_Word], least: float) -> str:
    terms = dict.fromkeys(f'"{t}"' for w in words for t, how in w.by.items() if how >= least)
    terms.update(dict.fromkeys(f'"{w.start}"*' for w in words if w.start))
    return " OR ".join(terms)


def _part(words: list[_Word], terms, around=frozenset()) -> float:
    got = sum(w.weight * max(w.met(terms), CONTEXT * w.met(around) if around else 0) for w in words)
    return got / sum(w.weight for w in words)


def passages(q: str, want: str, db, order: dict | None = None, limit: int = 40, hide=frozenset()) -> dict[str, list[dict]]:
    """The chats ("c") and files ("f") that answer q, best first: {key, title, score, role, snippet, find, marks}.
    `order`: key -> place in the chat list, newest first, for those that answer equally well. `hide`: keys that are not
    asked for; they take no place away from the others."""
    words = _query(q, db)
    if not words:
        return {k: [] for k in want}
    ask = " ".join(L.words(q, asked=True))
    names = len(ask) < 3 and not L.unspaced(ask)
    if names:                                                           # the first letters: names, and that very word
        words[0].start = ""
    away = [str(i) for i, k in db.execute("SELECT id, key FROM docs") if k in hide] if hide else []
    but = f" AND doc NOT IN ({','.join(away)})" if away else ""
    said = E.said(q, db, but)
    by: dict[int, list] = {}
    # near meanings are looked up only when little says it outright
    for least in (0.8, 0.5) if _match(words, 0.5) else ():
        by.clear()
        for doc, o, role, terms, text in db.execute(
                f"SELECT doc, ord, role, terms, text FROM passages WHERE passages MATCH ?{but} ORDER BY rank LIMIT ?", (_match(words, least), POOL)):
            by.setdefault(doc, []).append((o, role, set(terms.split()), text))
        if len(by) >= CLOSE:
            break
    for doc, ps in said.items():
        have = {o for o, *_ in by.setdefault(doc, [])}
        by[doc] += [x for x in ps if x[0] not in have]
    strange = any(w.unknown for w in words)
    out, rough, likely = [], [], []
    for doc, ps in by.items():
        r = db.execute("SELECT key, title FROM docs WHERE id=?", (doc,)).fetchone()
        kind = "c" if r and r[0][0] == "c" else "f"
        if not r or kind not in want:
            continue
        around = set().union(*(t for _, _, t, _ in ps))
        met = [m for w in words if (m := w.met(around)) >= OUTRIGHT]
        if doc not in said and (not met or strange and len(met) < 2 and met[0] < ITSELF):
            continue
        rough.append((max(_part(words, terms, around) for _, _, terms, _ in ps), -len(rough), kind, r, ps, said.get(doc)))
    for k in want:                                                      # the likely ones are read word by word
        mine = sorted((x for x in rough if x[2] == k and (x[0] >= ENOUGH or x[5])), reverse=True)
        likely += [x for i, x in enumerate(mine) if i < CLOSE or x[5]]
    for _, _, _, r, ps, whole in likely:
        ps = sorted(ps, key=lambda x: -_part(words, x[2]))
        best, scores = None, []
        for o, role, terms, text in (sorted(whole)[:4] if whole else ps[:4]):
            s = _close(text, words, set().union(*(t for x, _, t, _ in ps if x != o)))
            if len(words) > 1 and ask in " ".join(L.words(text)):
                s += 0.15                                               # the very words, together
            scores.append(s)
            rank = (s + {"assistant": REPLY, "title": -0.06}.get(role, 0), -o)
            if best is None or rank > best[0]:
                best = (rank, role, text)
        named = max((_part(words, terms) for _, role, terms, _ in ps if role == "title"), default=0)
        out.append({"key": r[0], "title": r[1], "score": max(scores), "named": named, "role": best[1], "text": best[2], "said": bool(whole)})
    if names:
        have = {h["key"] for h in out}
        out += [{"key": k, "title": t, "score": 1.0, "named": 1.0, "role": "title", "text": ""}
                for k, t in db.execute("SELECT key, title FROM docs") if k not in have and k not in hide and any(w.startswith(ask) for w in L.words(t))]
    res = {}
    for k in want:
        hs = [h for h in out if (h["key"][0] == "c") == (k == "c") and (h["score"] >= ENOUGH or h.get("said"))]
        hs.sort(key=lambda h: (not h.get("said"), -round(h["score"] + 0.1 * h["named"], 2), (order or {}).get(h["key"], 0)))
        top = max((h["score"] for h in hs), default=0)
        res[k] = [h for h in hs if h["score"] >= NEAR_BEST * top or h.get("said")][:limit]
        for h in res[k]:
            h.update(shown(h.pop("text"), h["role"], lambda ln: _met_words(ln, words)))
    return res


def shown(text: str, role: str, reads) -> dict:
    """The part of a passage to show, the line to open the chat at, and which of its words met the search. `reads`: a
    line -> ([(start, end, how well)], [how well each word of the search is met])."""
    if role == "title":
        return {"snippet": "", "find": "", "marks": []}
    lines = text.split("\n")
    read = [reads(ln) for ln in lines]
    k = max(range(len(lines)), key=lambda i: (sum(read[i][1]), -i))
    line, spots = lines[k], read[k][0]
    find = line
    if len(line) > SHOW:                                                # around where most of it is
        a = max((s for s, _, _ in spots), key=lambda s: sum(w for x, _, w in spots if s <= x < s + SHOW - 60), default=0)
        a = max(0, min(a - 40, len(line) - SHOW))
        if a:
            a = line.find(" ", a, a + 40) + 1 or a                      # at a space when there is one near
        b = min(len(line), a + SHOW)
        if b < len(line):
            b = max(line.rfind(" ", b - 40, b), 0) or b
        find = line[a:b].strip()
        snip = ("…" if a else "") + find + ("…" if b < len(line) else "")
    else:
        snip, i, j = line, k - 1, k + 1                                 # with its neighbours while there is room
        while j < len(lines) and len(snip) + len(lines[j]) < SHOW - 40:
            snip, j = f"{snip} {lines[j]}", j + 1
        while i >= 0 and len(snip) + len(lines[i]) < SHOW - 100:
            snip, i = f"{lines[i]} {snip}", i - 1
    at = []
    for s, e, _ in reads(snip)[0]:
        if at and s < at[-1][1]:                                        # letters that share letters: one mark
            at[-1][1] = max(e, at[-1][1])
        else:
            at.append([s, e])
    marks = [snip[s:e] for s, e in at]
    return {"snippet": snip, "find": find, "marks": list(dict.fromkeys(marks))[:12]}


def _close(text: str, words: list[_Word], around: set) -> float:
    """How much of the search one passage meets when each of its words may answer one word of the search only: "paid"
    is not both the salary and its payment. A longer term of the search ("plane ticket") is answered by one word."""
    _, has = _terms_at(text)
    used: dict[int, set] = {}
    got = 0.0
    for w in sorted(words, key=lambda w: -w.weight):
        at, best = -1, 0.0
        for i, h in enumerate(has):
            m = w.met(h, w.whole if i in used and used[i] & w.whole else ()) if i in used else w.met(h)
            if m > best:
                at, best = i, m
        if at >= 0:
            used.setdefault(at, set()).update(w.whole)
        got += w.weight * max(best, CONTEXT * w.met(around))
    return got / sum(w.weight for w in words)


def _terms_at(line: str) -> tuple[list, list]:
    """The words of a line with their places, and for each the stems and meanings it has there."""
    lex = L.lexicon()
    sp = L.spans(line)
    fs = [L.forms(w) for w, _, _ in sp]
    has = [set() if L.small(w) else {*f, *(g for p in L.parts(line[s:e]) for g in L.forms(p))} for (w, s, e), f in zip(sp, fs)]
    for a, b, name in lex.read(fs, [w for w, _, _ in sp]):
        for i in range(a, b):
            has[i].add(lex.code[name])
    return sp, has


def _met_words(line: str, words: list[_Word]) -> tuple[list, list]:
    """([(start, end, how well)] of the words of a line that meet the search, [how well each search word is met])."""
    sp, has = _terms_at(line)
    how = [[w.met(h) for h in has] for w in words]
    top = [max(row, default=0.0) for row in how]
    spots = []
    for i, (word, s, e) in enumerate(sp):                                  # a near meaning is marked only when nothing closer is there
        best = max((row[i] * w.weight for w, row, t in zip(words, how, top) if row[i] and (row[i] >= 0.8 or t < 0.8)), default=0)
        if best:
            if L.unspaced(word):                                        # 京 marks one letter, not the two kept together
                e = min(e, s + max(len(w.text) for w, row in zip(words, how) if row[i]))
            spots.append((s, e, best))
    return spots, [t * w.weight for w, t in zip(words, top)]


def search(q: str, rows: list[dict], sessions: Path, want: str = "cf", seconds: float = 0.8,
           hide=frozenset()) -> dict | None:
    """{"c": chats, "f": files, "left": how many are still to be read, "cut": names of files read only in part, when no
    file was found}. What has the typed name is first, then what holds the typed words as they are. `hide`: keys not to
    list. None when the database cannot be used (the
    caller then searches word by word, as before)."""
    try:
        left = I.refresh(rows, sessions, seconds)
    except (sqlite3.Error, OSError) as e:
        I.swallowed(e, "finder.refresh")
        left = 0
    try:
        with I.database() as db:
            order = {"c:" + r["id"]: i for i, r in enumerate(rows)}
            out = passages(q, want, db, order, hide=hide)
            E.add(out, q, db, order, hide)
            if "c" in out:
                out["c"] = E.first(out["c"], q, [("c:" + r["id"], r["title"]) for r in rows if "c:" + r["id"] not in hide])
            cut = []
            if "f" in out:
                files = db.execute("SELECT key, title, cut FROM docs WHERE key NOT LIKE 'c:%' ORDER BY id DESC").fetchall()
                out["f"] = E.first(out["f"], q, [f[:2] for f in files])
                cut = [t for _, t, c in files if c] if not out["f"] else []
            if out.get("f"):
                _whose(out["f"], [r["id"] for r in rows], db)
            return out | {"left": left, "cut": cut}
    except (sqlite3.Error, OSError) as e:
        I.swallowed(e, "finder.search")
        return None


def _whose(files: list[dict], chats: list[str], db) -> None:
    """Say where each file is from: the newest chat that made it (chat, root, path), or the project it was added to."""
    made = {k: f for k, f in db.execute("SELECT key, files FROM docs WHERE files != '[]'")}
    by = {}
    for sid in chats:
        for root, rel in json.loads(made.get("c:" + sid) or "[]"):
            by.setdefault(I.file_key(root, rel), {"chat": sid, "root": root, "path": rel})
    for h in files:
        if h["key"].startswith("k:"):
            h["project"] = h["key"][2:].partition("/")[0]
        else:
            h.update(by.get(h["key"], {}))

