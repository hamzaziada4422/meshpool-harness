"""The exact characters that were typed, for what a search by words cannot know: signs ("C++", "50%", a picture
character), small words alone ("the"), and as the last try before "Nothing matches"."""
from __future__ import annotations

import re
import unicodedata

from meshpool_harness.finder import language as L

LIMIT = 24


def _sign(q: str) -> bool:
    return any(c in "#%&@" or unicodedata.category(c)[0] == "S" for c in q)


def add(out: dict, q: str, db, order: dict) -> None:
    """Put the chats and files that hold every typed piece as it is into `out` (search.passages): before the others when
    a sign was typed, else only when nothing was found."""
    signs = _sign(q)
    if any(out.values()) and not signs:
        return
    for k, hits in find(q, list(out), db, order).items():
        if hits and signs and len("".join(L.words(q))) < 3:              # "c++" is not every name with a c
            out[k] = []
        have = {h["key"] for h in hits}
        out[k] = hits + [h for h in out[k] if h["key"] not in have]


def find(q: str, want: list[str], db, order: dict) -> dict[str, list[dict]]:
    from meshpool_harness.finder.search import shown
    pieces = list(dict.fromkeys(q.lower().split()))
    got: dict[int, list] = {}
    for doc, role, text in db.execute("SELECT doc, role, text FROM passages") if pieces else ():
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
            if k in res:
                res[k].append({"key": r[0], "title": r[1], "score": 1.0, "named": float(role == "title"), "role": role, "text": text})
    for k, hits in res.items():
        hits.sort(key=lambda h: order.get(h["key"], 0))
        res[k] = [h | shown(h.pop("text"), h["role"], reads) for h in hits[:LIMIT]]
    return res
