"""The exact characters that were typed, for what a search by words cannot know: the name of a chat or file, a sentence
word for word, signs ("C++", "50%", a picture character), small words alone ("the"), and as the last try before
"Nothing matches"."""
from __future__ import annotations

import functools
import re
import unicodedata

from meshpool_harness.finder import language as L

LIMIT = 24
SAID = 40                                  # chats and files that hold the typed sentence, the newest ones
_EDGE = " .,;:!?\"'“”‘’«»…،؛؟"


@functools.lru_cache(maxsize=20000)
def plain(text: str) -> str:
    """How two names are compared: case, spaces, Arabic letter variants and what cannot be seen do not matter."""
    t = "".join(c for c in str(text or "") if unicodedata.category(c) != "Cf")
    return " ".join(L.fold(t).split())


def same(name: str, typed: str, is_file: bool = False) -> bool:
    """Whether this is the name that was typed; a file's also without its ending."""
    names = {plain(name), plain(name.rpartition(".")[0])} if is_file else {plain(name)}
    q = plain(typed)
    return bool(q) and (q in names or (bool(q.strip(_EDGE)) and q.strip(_EDGE) in {n.strip(_EDGE) for n in names}))


def first(hits: list[dict], typed: str, names) -> list[dict]:
    """`hits` with those that have the typed name before all others, also when they were not among them. `names`:
    (key, title) of all of one kind, the newest first."""
    have = {h["key"]: h for h in hits}
    top = [have.get(k) or {"key": k, "title": t, "score": 1.0, "named": 1.0, "role": "title", "snippet": "", "find": "", "marks": []}
           for k, t in names if same(t, typed, k[:2] != "c:")][:LIMIT]
    return [h | {"exact": True} for h in top] + [h for h in hits if h["key"] not in {t["key"] for t in top}]


def said(q: str, db, but: str = "") -> dict[int, list]:
    """The passages that hold everything that was typed as it is, when that is more than one word that says something: doc -> [(place, role, terms,
    text)]. `but`: SQL that leaves documents out."""
    ws, typed = L.words(q, asked=True), plain(q).strip(_EDGE)
    need = list(dict.fromkeys(L.forms(w)[0] for w in ws if not L.small(w)))
    if len(need) < 2 and (need or len(ws) < 3):
        return {}
    word = lambda c: bool(re.match(r"\w", c)) and not L.unspaced(c)  # noqa: E731
    rx = re.compile(("(?<!\\w)" if word(typed[0]) else "") + re.escape(typed) + ("(?!\\w)" if word(typed[-1]) else ""))
    if need:
        rows = db.execute(f"SELECT doc, ord, role, terms, text FROM passages WHERE passages MATCH ?{but} ORDER BY rowid DESC LIMIT 3000",
                          (" AND ".join(f'"{t}"' for t in need),))
    else:                                                               # "to be or not to be": no word of it is kept
        rows = db.execute(f"SELECT doc, ord, role, terms, text FROM passages WHERE text LIKE ? ESCAPE '!'{but} LIMIT 300",
                          ("%" + re.sub("([%_!])", r"!\1", " ".join(q.split())) + "%",))
    out: dict[int, list] = {}
    for doc, o, role, terms, text in rows:
        if (doc in out or len(out) < SAID) and rx.search(" ".join(L.fold(text).split())):
            out.setdefault(doc, []).append((o, role, set(terms.split()), text))
    return out


def _sign(q: str) -> bool:
    return any(c in "#%&@" or unicodedata.category(c)[0] == "S" for c in q)


def add(out: dict, q: str, db, order: dict, hide=frozenset()) -> None:
    """Put the chats and files that hold every typed piece as it is into `out` (search.passages): before the others when
    a sign was typed, else only when nothing was found."""
    signs = _sign(q)
    if any(out.values()) and not signs:
        return
    for k, hits in find(q, list(out), db, order, hide).items():
        if hits and signs and len("".join(L.words(q))) < 3:              # "c++" is not every name with a c
            out[k] = []
        have = {h["key"] for h in hits}
        out[k] = hits + [h for h in out[k] if h["key"] not in have]


def find(q: str, want: list[str], db, order: dict, hide=frozenset()) -> dict[str, list[dict]]:
    from meshpool_harness.finder.search import shown
    pieces = list(dict.fromkeys(q.lower().split()))
    got: dict[int, list] = {}
    docs: set | None = None
    for p in sorted(pieces, key=len, reverse=True):                      # the database looks for most pieces ten times quicker than a loop here
        if p.isascii() or p.upper() == p:                                # it knows no capitals but A to Z
            like = "%" + re.sub("([%_!])", r"!\1", p) + "%"
            here = {d for (d,) in db.execute("SELECT DISTINCT doc FROM passages WHERE text LIKE ? ESCAPE '!'", (like,))}
            docs = here if docs is None else docs & here
            if not docs:
                return {k: [] for k in want}
    some = f" WHERE doc IN ({','.join(map(str, docs))})" if docs is not None and len(docs) < 500 else ""
    for doc, role, text in db.execute("SELECT doc, role, text FROM passages" + some) if pieces else ():
        low = text.lower()
        if has := {p for p in pieces if p in low}:
            g = got.setdefault(doc, [set(), (-1, False), "", ""])
            g[0] |= has
            if (rank := (len(has), role != "title")) > g[1]:             # the first passage with the most of it
                g[1:] = [rank, role, text]

    def reads(line: str) -> tuple[list, list]:
        low = line.lower()
        at = [[(m.start(), m.end(), 1.0) for m in re.finditer(re.escape(p), low)] for p in pieces]
        return sorted(s for a in at for s in a), [float(bool(a)) for a in at]

    res: dict[str, list] = {k: [] for k in want}
    for doc, (has, _, role, text) in got.items():
        if len(has) == len(pieces) and (r := db.execute("SELECT key, title FROM docs WHERE id=?", (doc,)).fetchone()):
            k = "c" if r[0][0] == "c" else "f"
            if k in res and r[0] not in hide:
                res[k].append({"key": r[0], "title": r[1], "score": 1.0, "named": float(role == "title"), "role": role, "text": text})
    for k, hits in res.items():
        hits.sort(key=lambda h: order.get(h["key"], 0))
        res[k] = [h | shown(h.pop("text"), h["role"], reads) for h in hits[:LIMIT]]
    return res
