"""The changes of a reply, for the screen (review_edits.py does the work, review.js draws them).

    GET  /api/changes?chat=<id>&turn=<n>     each file's changes in its own words; without turn, everything this chat changed
    POST /api/changes/put_back {chat, turn, path, change, again}    one change, one file (no change), or all (no path)
    POST /api/changes/after_undo {chat, id, path, copy}    what one Undo replaced stands there again: one file, or all (no
                                             path); with copy it goes beside the file, under another name

Unlike Undo the conversation stays, and it works while the agent is busy with other files. The agent is told with the
person's next message (note); a workbook's results are worked out again in the background."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from urllib.parse import parse_qs

from meshpool_harness.core.swallowed import swallowed


def handle(method: str, u, body: bytes = b""):
    from meshpool_harness import review_edits as RE
    from meshpool_harness.ui import agent_api as A
    if u.path == "/api/changes" and method == "GET":
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        s = A.get(q.get("chat") or "")
        return 200, RE.review(s.cp, int(q["turn"]) if q.get("turn") else None) if s.cp else {"files": [], "note": ""}
    if u.path == "/api/changes/put_back" and method == "POST":
        b = json.loads(body.decode("utf-8")) if body else {}
        if not isinstance(b, dict):
            return 400, {"error": "The request must be a JSON object."}
        return 200, put_back(A.get(str(b.get("chat") or "")), int(b.get("turn") or 0), b.get("path"), b.get("change"), bool(b.get("again")))
    if u.path == "/api/changes/after_undo" and method == "POST":
        b = json.loads(body.decode("utf-8")) if body else {}
        if not isinstance(b, dict):
            return 400, {"error": "The request must be a JSON object."}
        return 200, after_undo(A.get(str(b.get("chat") or "")), str(b.get("id") or ""), b.get("path"), bool(b.get("copy")))
    return 404, {"error": "not found"}


def way_back(r: dict) -> dict:
    """For the line the chat shows after Undo: what can be had again, and under which id (Checkpoints.put_kept)."""
    k = r.get("kept_before") or {}
    n = {x: len(k.get(x) or []) for x in ("replaced", "older")}
    return {"way_back": {"id": k["id"], "replaced": k["replaced"][:50], "older": k["older"][:50], "n": n}} if any(n.values()) else {}


def after_undo(s, ident: str, path=None, copy: bool = False) -> dict:
    """The person changes their mind after Undo. Said in the chat, and to the model with the next message."""
    if not s.cp:
        raise ValueError("No checkpoints for this chat.")
    r = s.cp.put_kept(ident, path, copy=copy)
    done, beside, failed = r["restored"], r["beside"], r["failed"]

    def names(xs):
        xs = [Path(x).name for x in xs]
        return ", ".join(xs[:4]) + (f" and {len(xs) - 4} more" if len(xs) > 4 else "")
    said = [f"Put back as before Undo: {names(done)}."] if done else []
    said += [f"Saved a copy as {names(beside.values())}."] if beside else []
    said += [f"Not put back: {names(failed)}. " + " ".join(dict.fromkeys(f"{w[:1].upper()}{w[1:]}".rstrip(".") + "." for w in failed.values()))] if failed else []
    r["said"] = " ".join(said) or "Nothing to put back: the files are as they were before Undo."
    if done or beside:
        _not_its_work(s, [*done, *(str(Path(p).with_name(n)) for p, n in beside.items())])
        s.emit({"type": "status", "text": r["said"], **way_back(r)})
        s.note_undo(f"(After that Undo the person used the app to do this: {r['said']})")
    return r


def put_back(s, turn: int, path=None, change=None, again: bool = False) -> dict:
    """Put back what reply `turn` of the chat s changed, or with `again` take the agent's version once more."""
    from meshpool_harness import review_edits as RE
    from meshpool_harness.ui.agent_api import read_meta, write_meta
    if not s.cp:
        raise ValueError("No checkpoints for this chat.")
    r = RE.put_back(s.cp, turn, path, change, again=again)
    done = r.pop("done")
    if not r["put_back"]:
        return r
    try:                                         # {"3 Budget.xlsx": {change id: what it is again}}: said once, as it stands then
        rec = dict(read_meta(s.id).get("put_back") or {})
        for p, facts in done.items():
            key = f"{turn} {p}"
            mine = dict(rec.get(key) or {})
            for k, v in (facts or {"all": ""}).items():
                if mine.pop(k, None) is None or not again:       # put back and taken again unseen: nothing to say
                    mine[k] = ("again: " if again else "") + v
            rec[key] = mine
        write_meta(s.id, put_back={k: v for k, v in rec.items() if v})
    except Exception as e:  # noqa: BLE001 - a note never breaks it
        swallowed(e, "ui.review_api.put_back")
    _not_its_work(s, [*r["restored"], *r["deleted"]])
    books = [p for p in r["restored"] if p.lower().endswith((".xlsx", ".xlsm"))]
    if books:
        def fill():
            RE.fill_values(s.cp, turn, books)
            _not_its_work(s, books)
        threading.Thread(target=fill, daemon=True, name=f"totals-{s.id}").start()
    return r


def _not_its_work(s, paths) -> None:
    """Files the person put back while a later reply is being written: the picture of the folder it started from takes them
    as they are now, so that reply does not show them as files it made."""
    from meshpool_harness.core.deliver import DELIVERABLE
    before = s.__dict__.get("_fs_mark")
    for p in paths if before is not None else ():
        try:
            f = Path(s.workdir) / p
            rel = f.relative_to(s.workdir).as_posix()
        except ValueError:
            continue
        try:
            st = f.stat()
        except OSError:
            before.pop(rel, None)
            continue
        if rel.rsplit(".", 1)[-1].lower() in DELIVERABLE:
            before[rel] = (st.st_mtime_ns, st.st_size)


def words(rec: dict) -> str:
    """What the user put back in the files, for the model: {"3 Budget.xlsx": {id: words}}."""
    files: dict = {}
    for key, facts in rec.items():
        files.setdefault(key.partition(" ")[2], []).extend(facts.values())
    back, again = [], []
    for p, said in list(files.items())[:12]:
        for box, mine in ((back, [w for w in said if not w.startswith("again: ")]), (again, [w[7:] for w in said if w.startswith("again: ")])):
            if mine:
                text = "; ".join(w for w in mine[:12] if w) + (f"; and {len(mine) - 12} more" if len(mine) > 12 else "")
                box.append(p + (f" ({text})" if text else ""))
    out = []
    if back:
        out.append("The user looked at your changes and put back these: " + ", ".join(back) + ". The files are that way "
                   "now. Do not make those changes again unless they ask, and read a file again before you edit it.")
    if again:
        out.append("The user took your version again of: " + ", ".join(again) + ".")
    return " ".join(out)


def note(chat: str, commits: list) -> str:
    """The part of the next message that says what went back; it counts as said once the turn starts (commits)."""
    from meshpool_harness.ui.agent_api import read_meta, write_meta
    try:
        rec = read_meta(chat).get("put_back")
        if not rec:
            return ""
        commits.append(lambda: write_meta(chat, put_back={}))
        return "\n\n\u200b" + words(rec)
    except Exception as e:  # noqa: BLE001 - a note never breaks a turn
        swallowed(e, "ui.review_api.note")
        return ""


def forget(chat: str, turn: int) -> None:
    """Undo took reply `turn` and the ones after it away: what was put back in them is nothing to tell any more."""
    from meshpool_harness.ui.agent_api import read_meta, write_meta
    if rec := read_meta(chat).get("put_back"):
        write_meta(chat, put_back={k: v for k, v in rec.items() if int(k.partition(" ")[0]) < int(turn)})
