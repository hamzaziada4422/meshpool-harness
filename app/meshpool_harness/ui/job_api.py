"""What the screen shows of a chat's job, read from its two records: the job sheet (job.json) and the figure book (book.json),
docs/plan/finance/shape.md. A chat without them gets None, and its page is as it always was.

    view(session) -> dict | None      the files, questions and assumptions as they stand, for the page (agent_api.Session.view)
    seen(session)                     a "job" event in the turn that began or changed the sheet: where the page puts its card
    change(session, body) -> dict     the person changed one line; the running agent hears of it
    ended(session)                    the end of a turn: a job whose files are all made leaves how long it took, for the next one like it

The records belong to engines/review/job.py and engines/sheets/book.py. Only _load and _save know where they are."""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from meshpool_harness import config as C
from meshpool_harness import fsio
from meshpool_harness.core.swallowed import swallowed

UNIT = {"deck": "slide", "document": "page", "pdf": "page", "workbook": "sheet", "email": "word"}
OPEN = ("asked", "making", "stale")
TOOK_BACK = "the person took it back"                       # the reason of a line the person left out: they know, so the screen does not say it
TAG = "[meshpool: the person changed what was asked]"      # a message with it is the app's own: never shown as the person's words


def _home(chat) -> Path:
    return C.runs_dir() / "sessions" / str(chat)


def _load(chat, name: str) -> dict | None:
    try:
        d = fsio.read_json(_home(chat) / name)
    except (fsio.CorruptFile, OSError):
        return None
    return d if isinstance(d, dict) else None


def _save(chat, name: str, fn) -> dict:
    return fsio.update_json(_home(chat) / name, fn)


def _stamp(chat) -> tuple:
    out = []
    for name in ("job.json", "book.json"):
        try:
            st = (_home(chat) / name).stat()
            out.append((st.st_mtime_ns, st.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def _rows(d: dict | None, key: str) -> list[dict]:
    v = (d or {}).get(key)
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _when(at) -> float:
    try:
        return datetime.fromisoformat(str(at).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _kinds(files: list[dict]) -> str:
    return "+".join(sorted(str(f.get("kind") or "other") for f in files))


# ---- how long a job like this one takes --------------------------------------------------------------------------------------
def _times() -> Path:
    return C.runs_dir() / "job_times.json"


def usual(files: list[dict]) -> list[int] | None:
    """[shortest, longest] of the last jobs with the same kinds of file on this computer, in seconds. Fewer than three: None."""
    try:
        rows = (fsio.read_json(_times()) or {}).get(_kinds(files)) or []
    except (fsio.CorruptFile, OSError, AttributeError):
        return None
    rows = [int(x) for x in rows if _num(x)]
    return [min(rows), max(rows)] if len(rows) >= 3 else None


def ended(s) -> None:
    """A turn ends: its card has a place in the chat, and a finished job tells how long the next one may take."""
    try:
        _seen(s)
        done(s)
        s.__dict__["_job_left"] = _stamp(s.id)[0]               # the sheet as this turn left it: the next one may start in the same second
    except Exception as e:  # noqa: BLE001 - a record that cannot be read never keeps a turn from ending
        swallowed(e, "ui.job_api.ended")


def done(s) -> None:
    """At the end of a turn that began this sheet: the seconds it took, once, and only when every file was made."""
    began = s.__dict__.pop("_job_began", None)
    files = [f for f in _rows(_load(s.id, "job.json"), "files") if f.get("state") != "dropped"]
    if not began or not files or any(f.get("state") != "made" for f in files):
        return
    took = sum(_num(f.get("took")) or 0 for f in files) if all(_num(f.get("took")) for f in files) else time.time() - began

    def add(d):
        d = d if isinstance(d, dict) else {}
        d[_kinds(files)] = [*(d.get(_kinds(files)) or []), int(took)][-8:]
        return d
    fsio.update_json(_times(), add, default={})


# ---- the page -----------------------------------------------------------------------------------------------------------------
def _file(f: dict) -> dict:
    unit = str(f.get("unit") or "") or UNIT.get(str(f.get("kind")), "")
    return {"id": str(f.get("id") or ""), "kind": str(f.get("kind") or "other"), "what": str(f.get("what") or ""), "limit": _num(f.get("limit")),
            "unit": unit, "hard": bool(f.get("hard")), "path": str(f.get("path") or "").replace("\\", "/"), "state": str(f.get("state") or "asked"),
            "length": _num(f.get("length")), "why": str(f.get("why") or "")}


def _public(chat) -> dict | None:
    sheet = _load(chat, "job.json")
    files = _rows(sheet, "files")
    if not files:
        return None
    rows = [_file(f) for f in files if f.get("state") != "dropped"]
    # What was settled without asking: first where two of the person's own papers disagree, then what meshpool assumed.
    settled = [{"kind": "dropped", "what": str(x.get("what") or ""), "why": str(x.get("why") or "")} 
               for x in _rows(sheet, "dropped") if x.get("what") and x.get("why") != TOOK_BACK]
    settled += [{"kind": "assumed", "i": i, "what": str(x.get("what") or ""), "value": str(x.get("value") or ""), "why": str(x.get("why") or "")}
                for i, x in enumerate(_rows(sheet, "assumed")) if x.get("what")]
    return {"at": str((sheet or {}).get("at") or ""), "files": rows,
            "decisions": [{k: str(d.get(k) or "") for k in ("id", "question", "answer")} for d in _rows(sheet, "decisions")],
            "settled": settled, "usual": usual(rows)}


def view(s) -> dict | None:
    """The job of a chat for its page. Read again only when a record changed: a page asks every few seconds."""
    try:
        now = _stamp(s.id)
        kept = s.__dict__.get("_job_view")
        if not kept or kept[0] != now:
            kept = s.__dict__["_job_view"] = (now, _public(s.id) if now[0] else None)
        return kept[1]
    except Exception as e:  # noqa: BLE001 - a record that cannot be read never keeps a chat from opening
        swallowed(e, "ui.job_api.view")
        return None


def seen(s) -> None:
    try:
        _seen(s)
    except Exception as e:  # noqa: BLE001 - a record that cannot be read never breaks a turn
        swallowed(e, "ui.job_api.seen")


def _seen(s) -> None:
    """One "job" event in a turn that wrote or changed the sheet: the page puts the card there, also after a restart."""
    turn, now = s.__dict__.get("_turn_t0"), _stamp(s.id)[0]
    if not s.__dict__.get("_turn_open") or not turn or not now or s.__dict__.get("_job_turn") == turn or now[0] < (turn - 1) * 1e9 or now == s.__dict__.get("_job_left"):
        return
    sheet = _load(s.id, "job.json")
    files = [f for f in _rows(sheet, "files") if f.get("state") != "dropped"]
    if not any(f.get("state", "asked") in OPEN for f in files) and _when((sheet or {}).get("at")) < turn - 1:
        return                                                  # a later turn that only looked at the sheet
    s.__dict__["_job_turn"], s.__dict__["_job_began"] = turn, turn
    s.emit({"type": "job", "files": len(files), "questions": len(_rows(sheet, "decisions"))})


# ---- a line changed by the person ----------------------------------------------------------------------------------------------
def _limit(v):
    if v in (None, "", 0, "0"):
        return None
    try:
        n = float(str(v).replace(",", ""))
    except ValueError:
        raise ValueError("The length is a number, 2 for example.") from None
    if not 0 < n <= 100000:
        raise ValueError("The length is a number, 2 for example.")
    return int(n) if n == int(n) else n


def _most(f: dict) -> str:
    return f"at most {f['limit']} {f.get('unit') or 'page'}{'' if f['limit'] == 1 else 's'}" if f.get("limit") else "no limit"


def _find(rows: list[dict], b: dict) -> dict:
    got = next((x for x in rows if str(x.get("id")) == str(b.get("id"))), None)
    if got is None:
        raise ValueError("This line is no longer there.")
    return got


def _new_id(rows: list[dict], letter: str) -> str:
    have = {str(x.get("id")) for x in rows}
    return next(f"{letter}{n}" for n in range(1, 1000) if f"{letter}{n}" not in have)


def _apply(sheet: dict, b: dict) -> str:
    """The change made in the sheet. Returns it in words, for the agent."""
    files, asks, op = sheet.setdefault("files", []), sheet.setdefault("decisions", []), str(b.get("op") or "")
    what = " ".join(str(b.get("what") or "").split())[:200]
    if op in ("file", "add_file"):
        if op == "add_file":
            if not what:
                raise ValueError("Give the file a name.")
            kind = b.get("kind") if b.get("kind") in UNIT else "document"
            f = {"id": _new_id(files, "f"), "kind": kind, "what": what, "limit": None, "unit": UNIT[kind], "hard": True, "reader": "", "lang": "", "path": "",
                 "state": "asked", "quote": "", "source": "message", "by": "screen"}
            files.append(f)
            was = ""
        else:
            f = _find(files, b)
            was = f"{f.get('what')}, {_most(f)}"
        if what:
            f["what"] = what
        if "limit" in b:
            f["limit"], f["hard"] = _limit(b["limit"]), True
        f["by"] = "screen"                                      # set by the person's own hand: nothing read later changes it
        if b.get("unit") in UNIT.values():
            f["unit"] = b["unit"]
        now = f"{f['what']}, {_most(f)}"
        if not was:
            return f"A file was added: {now}."
        over = f.get("limit") and _num(f.get("length")) and f["length"] > f["limit"]
        if f.get("state") == "made" and over and b.get("again"):
            f["state"] = "stale"
        return f"{now} (it was: {was})." if now != was else ""
    if op == "drop_file":
        f = _find(files, b)
        f["state"], f["by"] = "dropped", "screen"
        sheet.setdefault("dropped", []).append({"what": str(f.get("what") or ""), "why": TOOK_BACK})
        return f"{f.get('what')} is no longer wanted. Do not make it."
    if op == "back_file":
        f = _find(files, b)
        f["state"] = "stale" if f.get("path") else "asked"
        lost = sheet.get("dropped") or []
        sheet["dropped"] = [x for x in lost if not (x.get("why") == TOOK_BACK and x.get("what") == f.get("what"))]
        return f"{f.get('what')} is wanted after all, {_most(f)}. Make it."
    if op in ("ask", "add_ask", "drop_ask"):
        if op == "drop_ask":
            d = _find(asks, b)
            asks.remove(d)
            return f"This question is no longer asked: {d.get('question')}"
        if not what:
            raise ValueError("Write the question.")
        if op == "add_ask":
            asks.append({"id": _new_id(asks, "d"), "question": what, "options": [], "answer": "", "reasons": [], "worst": "", "first": [], "quote": "", "source": "message", "by": "screen"})
            return f"A question was added: {what}"
        d = _find(asks, b)
        was, d["question"], d["answer"], d["by"] = d.get("question"), what, "", "screen"
        return f"The question is now: {what} (it was: {was})" if was != what else ""
    if op == "assumed":
        rows, i, value = sheet.setdefault("assumed", []), b.get("i"), " ".join(str(b.get("value") or "").split())[:200]
        if not isinstance(i, int) or not 0 <= i < len(rows) or rows[i].get("what") != b.get("was"):
            raise ValueError("This line is no longer there.")
        if not value:
            raise ValueError("Write what to use instead.")
        a = rows.pop(i)
        sheet.setdefault("terms", []).append({"what": a.get("what"), "value": value, "quote": value, "source": "message", "by": "screen"})
        return f"{a.get('what')}: {value}, fixed by the person (assumed before: {a.get('value') or 'nothing'})."
    raise ValueError("Unknown change.")


def change(s, b: dict) -> dict:
    said = []

    def fn(sheet):
        if not isinstance(sheet, dict) or not _rows(sheet, "files"):
            raise ValueError("This chat has no list of files yet.")
        said[:] = [_apply(sheet, b)]
        return sheet
    _save(s.id, "job.json", fn)
    if said[0]:
        words = f"{TAG} {said[0]} Go on from the sheet as it is now; what is done and still right stays."
        if getattr(s, "state", "idle") in ("working", "waiting", "starting") and hasattr(s.agent, "steer") and s.harness.get("type") != "acp":
            s.agent.steer(words)                              # read before its next step
        else:
            s.note_undo(words)                                # rides, hidden, on the next message
    return {"said": said[0]}
