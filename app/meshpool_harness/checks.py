"""Visible quality checks: a record of the checks that actually ran while a turn made a file or a report.

The office engines (deck rules, workbook rules, Office schema) and the research verifier call `passed()` or
`failed()` when a check finishes. The turn runner calls `begin(run_id)` at the start of a turn and `end(run_id)` after
it, shows `events_for()` in the progress panel and `final_line()` under the reply.

Honest by construction: only a check that ran is counted; a rule that could not be evaluated ("not_run") is never
listed as passed or failed. A check that was meant to run and could not (LibreOffice did not start, the slides could not
be drawn, the workbook could not be recalculated) is recorded apart with `not_checked()`: the line under the reply says
"Not checked: ..." with the reason, and the footer never says "all good" over it. With no recorder active every call
does nothing, so the engines behave exactly as before.

The record is a small file under <Meshpool data folder>/checks/, not memory, because the engines often run in another
process (the office tool server) than the app. `begin()` writes a pointer file and sets MH_CHECK_RUN for child
processes; both are read by `passed()`.

PA-toplevel-23: that pointer and MH_CHECK_RUN are one per process, so two chats running at once would mix their
checks. In this process the recorder is therefore also keyed by context: `begin()` binds the run to the calling
thread's context (a ContextVar), `bind()` carries it into a worker thread, and `env_for(chat)` gives an engine process
started for one chat that chat's own run. The process-wide pointer is only the fallback (a tool server started
before the turn, say).

0.0.32 (Costco deck): the office server is one process for every chat, and the app's begin() runs in another process,
so neither its ContextVar nor _ACTIVE ever held a run there: every progress line and check of a build fell through to
the pointer, which is the chat that began a turn last. A Costco deck's "Deck: still building" lines showed in the chat
the user had moved to. A call or job that knows its chat now binds it (`bind_chat`, MH_CHECK_CHAT for an engine
process); its records go to that chat's newest turn (found on disk when the turn began in another process), or
nowhere, never to another chat's.
"""
from __future__ import annotations

import contextvars
import json
import os
import re
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from meshpool_harness import config as C
from meshpool_harness import fsio


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


STALE_S = 6 * 3600
_LABELS = {                                   # kind -> (singular, plural) wording for the one-line summary
    "deck_rules": ("design rule", "design rules"),
    "workbook_rules": ("workbook rule", "workbook rules"),
    "sources": ("source", "sources"),
}
# Plain words for the person reading the chat (priya018). A kind with a "the <thing>" noun counts its checks:
# "Checked the workbook: 16 of 20 checks passed". The others are one fixed sentence.
_NOUN = {"deck_rules": "deck", "workbook_rules": "workbook"}
_SAID = {"office_structure": ("the file opens and reads correctly", "the file may not open cleanly"),
         "office_schema": ("the file follows Office's own format rules", "the file breaks Office's format rules")}


_RUN: contextvars.ContextVar = contextvars.ContextVar("meshpool_check_run", default="")
_CHAT: contextvars.ContextVar = contextvars.ContextVar("meshpool_check_chat", default="")
_OFF: contextvars.ContextVar = contextvars.ContextVar("mh_check_off", default=False)
_ACTIVE: dict = {}                            # run id -> start time: runs begun in this process and not ended
_ACTIVE_LOCK = threading.Lock()


def _dir() -> Path:
    d = C.home() / "checks"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe(run_id: str) -> str:
    return re.sub(r"[^\w.-]", "_", str(run_id))[:100] or "run"


def _file(run_id: str) -> Path:
    return _dir() / f"{_safe(run_id)}.jsonl"


def _pointer() -> Path:
    return _dir() / "current.json"


def begin(run_id: str) -> None:
    """Start recording for `run_id`. Replaces any earlier record of the same id."""
    with _ACTIVE_LOCK:
        _ACTIVE[str(run_id)] = time.time()
    _RUN.set(str(run_id))                     # this thread's context: its checks go to this run, whatever began later
    try:
        _file(run_id).write_text("", encoding="utf-8")
        fsio.atomic_write_json(_pointer(), {"run": str(run_id), "ts": time.time()}, indent=None, fsync=False)
        os.environ["MH_CHECK_RUN"] = str(run_id)
    except OSError:
        pass


def end(run_id: str) -> None:
    """Stop recording. The record stays readable."""
    with _ACTIVE_LOCK:
        _ACTIVE.pop(str(run_id), None)
    if _RUN.get() == str(run_id):
        _RUN.set("")
    try:
        if current() == str(run_id):
            _pointer().unlink(missing_ok=True)
        if os.environ.get("MH_CHECK_RUN") == str(run_id):
            os.environ.pop("MH_CHECK_RUN", None)
    except OSError:
        pass


def current() -> str:
    """The run being recorded now ("" when none): this context's own run first, then the process-wide one."""
    if _OFF.get():
        return ""
    own = _RUN.get()
    if own:
        with _ACTIVE_LOCK:
            live = own in _ACTIVE             # bound here and not ended (a thread reused after end() falls through)
        if live and (C.home() / "checks" / f"{_safe(own)}.jsonl").is_file():   # and its record is in this data folder
            return own
    chat = _CHAT.get() or os.environ.get("MH_CHECK_CHAT", "")
    if chat:                                  # work for a known chat: its own run or none, never the pointer's chat
        return run_for(chat)
    rid = os.environ.get("MH_CHECK_RUN", "")
    if rid:
        return rid
    try:
        d = json.loads(_pointer().read_text(encoding="utf-8"))
        if time.time() - float(d.get("ts", 0)) < STALE_S:
            return str(d.get("run", ""))
    except (OSError, ValueError):
        pass
    return ""


@contextmanager
def off_record():
    """Checks run inside this block are booked nowhere: the person's own earlier file is looked at only to tell its faults
    from this work's, and its "10 checks did not pass" stood in the footer under a clean deck (26 Dec 2026)."""
    tok = _OFF.set(True)
    try:
        yield
    finally:
        _OFF.reset(tok)


@contextmanager
def bind(run_id: str):
    """Record the checks made inside this block (in a worker thread, say) into `run_id`."""
    tok = _RUN.set(str(run_id or ""))
    try:
        yield
    finally:
        _RUN.reset(tok)


@contextmanager
def bind_chat(chat_id: str):
    """Records made inside this block go to chat `chat_id`'s newest turn (or nowhere), whatever chat began a turn
    last. An empty id binds nothing: the caller keeps the behaviour it had."""
    tok = _CHAT.set(str(chat_id or ""))
    try:
        yield
    finally:
        _CHAT.reset(tok)


def run_for(chat_id: str) -> str:
    """The newest run for chat `chat_id` (run ids are "<chat id>:<turn start>"), else "": one begun in this process,
    or else the chat's newest record on disk (the app begins turns; the office server and its engines record into
    them from other processes)."""
    if not chat_id:
        return ""
    pre = f"{chat_id}:"
    with _ACTIVE_LOCK:
        mine = [(t, r) for r, t in _ACTIVE.items() if r.startswith(pre)]
    if mine:
        return max(mine)[1]
    stem, best, now = _safe(pre), ("", -1.0), time.time()
    try:
        for f in _dir().iterdir():
            n = f.name
            if not (n.startswith(stem) and n.endswith(".jsonl")):
                continue
            try:                              # "<chat>_<turn start>": another chat whose id starts alike is not a number
                t = float(n[len(stem):-len(".jsonl")])
                if t > best[1] and now - f.stat().st_mtime < STALE_S:
                    best = (n[:-len(".jsonl")], t)
            except (ValueError, OSError):
                continue
    except OSError:
        return ""
    return best[0]


def env_for(chat_id: str) -> dict:
    """Environment for a process started for chat `chat_id`: its checks go to that chat's newest turn (looked up at
    each record, so a turn that begins while the engine runs gets its lines), not to whichever chat began a turn last.
    Empty for no chat (the inherited behaviour stays)."""
    if not chat_id:
        return {}
    rid = run_for(chat_id)
    return {"MH_CHECK_CHAT": str(chat_id), **({"MH_CHECK_RUN": rid} if rid else {})}


def record(kind: str, label: str, count: int | None = None, ok: bool = True, subject: str = "") -> bool:
    """One check that ran. Returns False (and does nothing) when no recorder is active. Never raises."""
    try:
        rid = current()
        if not rid:
            return False
        row = {"ts": round(time.time(), 3), "kind": kind, "label": label, "count": count, "ok": bool(ok),
               "subject": subject}
        with _file(rid).open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return True
    except Exception:  # noqa: BLE001 - a check record must never break an engine
        return False


def stage(text: str) -> bool:
    """What a long engine job (deck, report, workbook) is doing now, e.g. "Deck: writing the slides". It goes into the
    same record as the checks, so the turn's watcher (agent_api._turn_begin, every 1.5 s) brings it to the chat's
    working line as a "job_stage" event: no extra polling. Not a check: never counted in the summary."""
    try:
        from meshpool_harness import heartbeat as HB
        HB.stage(str(text or ""))
    except Exception:  # noqa: BLE001, S110 - a progress line never breaks an engine
        pass
    return record("stage", str(text or "")[:120])


def last_stage(run_id: str = "") -> str:
    """The latest stage line an engine recorded for this run ("Deck: writing the slides"), or ""."""
    try:
        for r in reversed(_rows(run_id or current())):
            if r.get("kind") == "stage" and r.get("label"):
                return str(r["label"])
    except Exception as _e:  # noqa: BLE001 - a progress line never breaks a call
        from meshpool_harness.core.swallowed import swallowed
        swallowed(_e, "checks.stage_label")
    return ""


def passed(kind: str, label: str, count: int | None = None, subject: str = "") -> bool:
    return record(kind, label, count, True, subject)


def failed(kind: str, label: str, count: int | None = None, subject: str = "") -> bool:
    return record(kind, label, count, False, subject)


def rules_ran(kind: str, label: str, statuses: dict, subject: str = "", names: dict | None = None,
              unchecked: list | None = None) -> None:
    """From a validator's per-rule status dict ({"P3": "pass" | "fail" | "warn" | "not_run"}): the rules that ran.
    Rules marked not_run are not counted. `names` ({"P3": "Slide 3: ..."}): what is wrong, in the finding's own words with its
    place, for the line under the reply. The validators pass only what is proven (engines/forge/findings.proven).
    `unchecked` ([(what, why)]): checks that were meant to run and could not; each is recorded with not_checked()
    after the rows of this pass, so a later pass that did run them clears them."""
    try:
        ran = [s for s in (statuses or {}).values() if s != "not_run"]
        ok = sum(1 for s in ran if s in ("pass", "warn"))
        if ok:
            passed(kind, label, ok, subject)
        if len(ran) > ok:
            failed(kind, label, len(ran) - ok, subject)
            det = [f"{subject}: {v}" if subject else str(v) for k, v in (names or {}).items() if (statuses or {}).get(k) == "fail"][:8]
            if det:
                _detail(kind, subject, det)
        for what, why in unchecked or []:
            not_checked(kind, what, why, subject)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "checks.rules_ran")


def not_checked(kind: str, what: str, why: str = "", subject: str = "") -> bool:
    """A check that was meant to run and could not: `what` was not checked (plain words, "how the slides look when
    drawn"), `why` says why ("LibreOffice did not start"). Never counted as a pass or as a failure of the file. The
    line under the reply names it ("Not checked: ..."), and the footer never says "all good" over it. A later run of
    the same kind of check on the same file clears it. Never raises."""
    return record("not_checked", " ".join(str(what or "").split())[:160], None, False,
                  json.dumps({"kind": kind, "subject": subject, "why": " ".join(str(why or "").split())[:200]}))


def fact(name: str, value: bool, subject: str = "") -> bool:
    """A fact about the file that decides what the closing line may say ("workbook_totals": it has a totals row or a SUM).
    Not a check: never counted."""
    return record("fact", name, None, bool(value), subject)


def traced(subject: str, total: int, done: int, slides=(), open_slides=(), source: bool = True, unread=(), partly=(), differ=(), lines=(), passed: bool = False, left_out=(), found: int = 0) -> bool:
    """How many figures of a deck were found in its sources (deck_trace.py). slides: those with a figure that was not, open_slides:
    those of them where it was not found; on the others the source has another value. source False: there was nothing to hold the figures against. unread and
    partly: files that could not be read, or not all of them. left_out: files that were not read, to save time. differ: [(slides, the file used, or "" for a sum or an assumption, the file that has another value)].
    found: how many of the done were found by value and place alone, because their names are in another language in the source: they count as found, not as traced.
    lines: the figures not found, for the details. passed: the slides hold other numbers that are not among the figures. A count and no pass: the line says it as it is. A later record of the same deck
    takes its place. Never raises."""
    d = {"subject": subject, "total": int(total), "done": int(done), "slides": sorted(set(slides)), "open": sorted(set(open_slides)), "source": bool(source),
         "unread": list(unread), "partly": list(partly), "differ": [[sorted(set(n)), a, b] for n, a, b in differ], "lines": [str(x)[:400] for x in lines][:8], "passed": bool(passed), "left_out": list(left_out), "found": int(found)}
    return record("traced", _traced_said(d), int(total), source and done == total and not found, json.dumps(d, ensure_ascii=False))


def _slide_list(slides: list) -> str:
    """"slide 4", "slides 4 and 7", "slides 2-9, 12 and 14"."""
    runs: list = []
    for n in slides:
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    said = [x for a, b in runs for x in ([str(a)] if a == b else [str(a), str(b)] if b == a + 1 else [f"{a}-{b}"])]
    return ("slides " if len(slides) > 1 else "slide ") + (said[0] if len(said) == 1 else ", ".join(said[:-1]) + " and " + said[-1])


def _traced_said(d: dict) -> str:
    """The count of one deck. The page says it phrase by phrase in the person's language (the chk.* strings), so each phrase here
    has its string there."""
    if not d["source"]:
        return "The figures were not traced" + ("" if d["unread"] or d.get("left_out") else ": there was no source to compare them with") + "."
    if found := d.get("found", 0):
        out = f"{d['done'] - found} of {d['total']} figures traced. {found} more found in your files." if d["done"] > found else f"{found} of {d['total']} figures found in your files."
        out += " Their names are in another language there, so check that each stands in the right row." if found > 1 else " Its name is in another language there, so check that it stands in the right row."
    elif d["done"] == d["total"] > 1:
        out = f"{d['total']} figures traced."
    elif d["total"] == 1:
        out = "The one figure is traced." if d["done"] else "The one figure is not traced."
    else:
        out = f"{d['done']} of {d['total']} figures traced."
    if d["slides"]:
        out += f" Look at {_slide_list(d['slides'])}."
    if d.get("passed"):                                          # never "all" figures: what was not read as one is not known
        out += " Other numbers on the slides were not compared."
    for slides, used, other in d["differ"][:2]:
        if not used:                                             # a sum of the script, or an assumption
            out += f" {other} has another figure than {_slide_list(slides)}, where it is worked out or assumed."
            continue
        out += f" Two sources differ on {_slide_list(slides)}: {used} was used, not {other}."
    return out


def _traced(run_id: str) -> dict:
    """{"said": the sentences on the figures of this turn's decks, "look": what is left to look at, in brief, "clean": every figure
    was found and every source read, "lines": the figures not found, "rows": one per deck}."""
    last: dict = {}
    for r in _rows(run_id):
        if r.get("kind") == "traced":
            try:
                d = json.loads(r.get("subject") or "")
                last[d["subject"]] = (d, r)
            except (ValueError, KeyError, TypeError):
                continue
        elif r.get("kind") == "not_checked" and '"figures_traced"' in str(r.get("subject")):     # looked at again, and the look broke
            last.pop(json.loads(r["subject"]).get("subject"), None)
    said, look, lines, unread, partly, left = [], [], [], [], [], []
    for name, (d, r) in last.items():
        said.append((f"{name}: " if len(last) > 1 else "") + str(r["label"]))
        if d["source"] and d["open"]:
            look.append((f"{name}: " if len(last) > 1 else "") + f"figures not traced on {_slide_list(d['open'])}")
        if d["source"] and (rest := [n for n in d["slides"] if n not in d["open"]]):
            look.append((f"{name}: " if len(last) > 1 else "") + f"another value in the source on {_slide_list(rest)}")
        lines += [f"{name}: {x}" for x in d["lines"]]
        unread += [x for x in d["unread"] if x not in unread]
        partly += [x for x in d["partly"] if x not in partly]
        left += [x for x in d.get("left_out") or () if x not in left]
    for names, what, more in ((unread, "could not be read", "could not be read"), (partly, "could only be read in part", "could only be read in part"),
                              (left, "was left out, because it takes too long", "were left out, because it takes too long")):
        shown = names if len(names) <= 4 else names[:3]
        said += [f"{x} {what}." for x in shown] + ([f"{len(names) - 3} more files {more}."] if len(names) > 4 else [])
        look += [f"{x} {what}" for x in names]
    ds = [d for d, _ in last.values()]
    return {"said": " ".join(said), "look": look, "lines": lines, "rows": [r for _, r in last.values()], "none": any(not d["source"] for d in ds),
            "clean": all(d["source"] and d["done"] == d["total"] and not d["differ"] and not d.get("found") for d in ds) and not unread and not partly and not left}


def _detail(kind: str, subject: str, lines: list) -> None:
    """The names of what did not pass, for the "details" line. Not a check: never counted."""
    record("detail", kind, None, True, json.dumps({"kind": kind, "subject": subject, "lines": lines}))


def _rows(run_id: str) -> list[dict]:
    out = []
    try:
        for line in _file(run_id).read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip():
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def _latest(rows: list[dict]) -> list[dict]:
    """A deck checked three times while it was fixed counts once. Per (kind, subject) the latest run of results
    counts: the rows written within a second of the last row of that group."""
    groups: dict = {}
    for r in rows:
        groups.setdefault((r["kind"], r.get("subject", "")), []).append(r)
    out = []
    for g in groups.values():
        end = g[-1]["ts"]
        out += [r for r in g if end - r["ts"] <= 1.0]
    return sorted(out, key=lambda r: r["ts"])


def _phrase(kind: str, label: str, n: int | None) -> str:
    one, many = _LABELS.get(kind, (label, label))
    if n is None:
        return label
    return f"{n} {one if n == 1 else many}"


def _row_text(r: dict) -> str:
    """One check row in plain words: "16 checks on the workbook passed", "the file opens and reads correctly"."""
    kind, n, ok = r["kind"], r.get("count"), r["ok"]
    if kind in _NOUN and n is not None:
        return f"{n} {'check' if n == 1 else 'checks'} on the {_NOUN[kind]} {'passed' if ok else 'did not pass'}"
    if kind in _SAID:
        return _SAID[kind][0 if ok else 1]
    return _phrase(kind, r["label"], n) + (" passed" if ok else " did not pass")


_NOT_A_CHECK = ("stage", "detail", "fact", "not_checked", "traced")


def _checked_rows(run_id: str) -> list[dict]:
    return [r for r in _rows(run_id) if r.get("kind") not in _NOT_A_CHECK]


def _latest_details(run_id: str, row_kind: str = "detail") -> list[dict]:
    """The detail rows that still hold: a detail counts only when no later run of the same check on the same file
    came after it. A deck fixed in three passes wrote the failures of every pass; first-hour run, 0.0.18: the line
    under a finished deck named "an empty box is left on slide 4" from a middle pass the final file no longer had.
    row_kind "not_checked": the same for the checks that could not run."""
    # By position in the record, not by time: a pass writes its check rows first and its detail last (rules_ran), so a
    # detail holds when no check row of its kind and file comes after it. A time window of one second kept a detail of
    # a pass that a later pass, within that second, no longer had.
    rows = _rows(run_id)
    last: dict = {}
    for i, r in enumerate(rows):
        if r.get("kind") not in _NOT_A_CHECK:
            last[(r.get("kind"), r.get("subject", ""))] = i
        elif r.get("kind") == "traced":
            last[("figures_traced", json.loads(r["subject"]).get("subject", ""))] = i
    out = []
    for i, r in enumerate(rows):
        if r.get("kind") != row_kind:
            continue
        try:
            d = json.loads(r.get("subject") or "{}")
        except ValueError:
            d = {}
        d = d if isinstance(d, dict) else {}
        end = last.get((d.get("kind") or r.get("label"), d.get("subject", "")))
        if end is None or i > end:
            out.append(r)
    return out


_TECH_REASON = re.compile(r"libre\s*office|soffice|MH_[A-Z_]+|pypdfium|bundled|\bflag\b|env(?:ironment)? var", re.I)


def plain_reason(why: str, what: str = "") -> str:
    """A reason a check could not run, in words a banker can use. The engineering cause (LibreOffice, an environment
    variable, a missing helper) never reaches the chat: the person reads that the pictures or the calculation could not
    be made on this computer, and the real text stays in the details fold and the log."""
    t = " ".join(str(why or "").split()).rstrip(".")
    if not t or not _TECH_REASON.search(t):
        return t
    low = (t + " " + str(what or "")).lower()
    if "recalculate" in low or "calculat" in low or "formula" in low:
        return "the formulas could not be calculated on this computer"
    if "draw" in low or "slide" in low or "render" in low or "picture" in low or "pypdfium" in low:
        return "slide pictures could not be made on this computer"
    return "a helper this check needs is not available on this computer"


def plain_text(text: str) -> str:
    """A whole sentence that may carry such a reason in brackets or after a colon: the technical part is replaced."""
    s = str(text or "")
    if not _TECH_REASON.search(s):
        return s
    s = re.sub(r"\(([^()]*(?:\([^()]*\))?[^()]*)\)", lambda m: f"({plain_reason(m.group(1))})" if _TECH_REASON.search(m.group(1)) else m.group(0), s)
    if _TECH_REASON.search(s):
        s = re.sub(r"[Ll]ibre\s*[Oo]ffice could not draw the slides", "Slide pictures could not be made on this computer", s)
    return s


def unchecked_raw(run_id: str) -> list[str]:
    """The same list with the real reasons, for the Details fold and support."""
    return _unchecked(run_id, plain=False)


def unchecked(run_id: str) -> list[str]:
    """What was meant to be checked and could not be, each once, in plain words with the reason and the file:
    "how the slides look when drawn in deck.pptx (slide pictures could not be made on this computer)"."""
    return _unchecked(run_id, plain=True)


def _unchecked(run_id: str, plain: bool) -> list[str]:
    out: list = []
    for r in _latest_details(run_id, "not_checked"):
        try:
            d = json.loads(r.get("subject") or "{}")
        except ValueError:
            d = {}
        d = d if isinstance(d, dict) else {}
        what = str(r.get("label") or "").strip().rstrip(".")
        if not what:
            continue
        if d.get("subject") and str(d["subject"]) not in what:
            what += f" in {d['subject']}"
        if d.get("why"):
            what += f" ({(plain_reason(d['why'], what) if plain else str(d['why'])).rstrip('.')})"
        if plain:
            what = plain_text(what)
        if what not in out:
            out.append(what)
    return out


def _details(run_id: str) -> list[str]:
    """What did not pass, by name: one line per failing check, for those who want to know."""
    out: list = []
    for r in _latest_details(run_id):
        if r.get("kind") == "detail":
            try:
                d = json.loads(r.get("subject") or "{}")
            except ValueError:
                continue
            for x in d.get("lines", []):
                x = re.sub(r"^[FR]\d: ", "", str(x))
                if x and x not in out:
                    out.append(x)
    return out


# What a kind of check looks at, in plain words for the line under the reply.
_WHAT = {"workbook_rules": "the formulas", "deck_rules": "the slide layout and text",
         "figures_match": "that the figures in the documents match the workbook",
         "sources_read": "that every source could be read",
         "figures_rows": "that the workbook matches the data it came from",
         "figures_stale": "that each PDF shows its document's latest version",
         "figures_chart": "that every chart series has values",
         "office_structure": "that the file opens cleanly", "office_schema": "that the file opens cleanly"}


def _problems(run_id: str) -> list[str]:
    """What is wrong in the files, each finding once and in its own words: which place, which values. Never the name of the
    kind of check instead: "the balance sheet does not balance" stood under a buyout model that has no balance sheet, for a
    row of the sources and uses called a plug (27 Dec 2026)."""
    out = [re.split(r"(?<=[a-z0-9!)])\. (?=[A-Z])", x)[0].strip().rstrip(".").replace("; ", ", ")[:200] for x in _details(run_id)]
    out = list(dict.fromkeys(out))
    return out if len(out) <= 3 else [*out[:3], f"{len(out) - 3} more"]


def summary(run_id: str) -> dict:
    """{"line": "Checked the totals and formulas, and that the file opens cleanly.", "items": [...], "details":
    [...], "failed": n, "not_checked": [...]}. The line says what was checked in plain words and names only a real
    problem in the file ("One thing to look at: b.xlsx: Summary!C4: evaluates to #DIV/0!."); counts and the checks that did not pass
    stay in "items" and "details", the details fold. A check that could not run is always in the line, with its
    reason ("Not checked: how the slides look when drawn in deck.pptx (LibreOffice did not start)."): it is never
    left out, and never called a pass."""
    rows = _latest(_checked_rows(run_id))
    kinds: dict = {}
    for r in rows:                                     # same kind from several files: add their counts
        k = kinds.setdefault(r["kind"], {"label": r["label"], "ok": 0, "bad": 0, "okn": False, "okrow": False,
                                         "badrow": False})
        n = r.get("count")
        if r["ok"]:
            k["ok"] += int(n or 0)
            k["okn"] = k["okn"] or n is not None
            k["okrow"] = True
        else:
            k["bad"] += int(n or 1)
            k["badrow"] = True
    facts = {r.get("label"): bool(r.get("ok")) for r in _rows(run_id) if r.get("kind") == "fact"}
    nbad = sum(k["bad"] for k in kinds.values())
    probs = _problems(run_id) if nbad else []
    what, sents = [], []
    for kind, k in sorted(kinds.items(), key=lambda kv: kv[0] not in _NOUN):      # what was checked in the file first
        if kind in _WHAT:
            if (k["okrow"] or kind in _NOUN) and _WHAT[kind] not in what \
                    and not (probs and k["bad"] and kind == "deck_rules"):   # a deck rule that failed is named below
                w = _WHAT[kind]
                if kind == "workbook_rules":                       # "totals" only for a workbook that has a totals row or a SUM
                    w = "the totals and formulas" if facts.get("workbook_totals") else \
                        "the formulas" if facts.get("workbook_formulas", True) else ""
                if w and w not in what:
                    what.append(w)
        elif k["okrow"]:
            sents.append(f"Checked {_phrase(kind, k['label'], k['ok'] if k['okn'] else None)}"
                         + (f" ({k['bad']} did not hold up)" if k["bad"] else ""))
    if what:
        sents.insert(0, "Checked " + (what[0] if len(what) == 1 else ", ".join(what[:-1]) + ", and " + what[-1]))
    trace = _traced(run_id)
    if trace["said"]:
        sents.append(trace["said"])
    if probs:
        sents.append(("One thing to look at: " if len(probs) == 1 else "Things to look at: ") + "; ".join(probs))
    skipped = unchecked(run_id)
    if skipped:
        sents.append("Not checked: " + "; ".join(skipped))
    line = " ".join(x.rstrip(".") + "." for x in sents)
    items = [{"kind": r["kind"], "label": _row_text(r), "ok": r["ok"], "subject": r.get("subject", "")} for r in rows]
    items += [{"kind": "not_checked", "label": "Not checked: " + x, "ok": False, "not_checked": True} for x in skipped]
    items += [{"kind": "figures_traced", "label": r["label"], "ok": r["ok"]} for r in trace["rows"]]
    details = [*(_details(run_id) if nbad else []), *trace["lines"]]
    raw = unchecked_raw(run_id)
    if raw and raw != skipped:
        details = details + ["Technical detail: " + x for x in raw]
    return {"line": line, "items": items, "details": details, "failed": nbad,
            "not_checked": skipped, **({"traced": trace} if trace["said"] else {})}


_LOOK_RX = re.compile(r"Checked(?: as (?P<who>[^:]+?))?: (?P<body>.+)", re.S)
_GENERIC_WHO = re.compile(r"^(?:someone|anyone|a (?:first-time )?(?:visitor|user)|the (?:visitor|user)|people|a person)\b", re.I)


# The reply ends unsure of its own result: a question back to the user, or words of doubt about the output. Sara: a
# reply that asked "I can't see section 3's ..., want me to fix it?" sat over "Checked it ...: all good."
# Priya, round 4: "I haven't opened it to confirm the summary formulas... My check of the workbook didn't finish." sat
# over "Checked · all good": the doubt was in the first paragraph, and "opened" and "didn't finish" were not read.
_DOUBT = re.compile(r"\b(?:can(?:'|’|no)?t|cannot|could ?not|couldn(?:'|’)t|unable to|did ?not|didn(?:'|’)t|"
                    r"have ?not|haven(?:'|’)t|has ?not|hasn(?:'|’)t|was not able to|wasn(?:'|’)t able to)\s+"
                    r"(?:yet\s+|been able to\s+|fully\s+)?(?:see|seen|view|viewed|check|checked|verify|verified|confirm|"
                    r"confirmed|open|opened|test|tested|look at|looked at|recalculate|recalculated|finish|finished|"
                    r"render|rendered|read it back|run the check)\b|"
                    r"\b(?:not sure|unsure|may be wrong|might be wrong|please check|double-check|unchecked|unverified|"
                    r"unseen|not (?:yet )?(?:checked|verified|looked at|seen|opened|tested|confirmed)|"
                    r"(?:check|checks|review)\b[^.?!\n]{0,40}\b(?:did ?n(?:o|')t|never) (?:finish|run|complete))\b", re.I)


def open_doubt(reply) -> bool:
    """The reply ends with an open question or says it could not confirm part of the result. A list: any of its
    texts (the reply, the look's own line with its offer)."""
    if isinstance(reply, (list, tuple)):
        return any(open_doubt(r) for r in reply)
    paras = [p.strip() for p in re.split(r"\n\s*\n", str(reply or "")) if p.strip()]
    if not paras:
        return False
    last = paras[-1]
    return last.rstrip("*_ )\"'").endswith("?") or bool(_DOUBT.search(last)) or bool(_DOUBT.search(paras[0]))


def merge_line(look: str, checks: str, reply: str = "", clean: bool = True) -> str:
    """One line from the look line ("Checked as a florist shop owner: found nothing to fix.") and the checks line ("Checked
    the formulas, and that the file opens cleanly."): "Checked it the way a florist shop owner would, and the formulas, and
    that the file opens: all good." The persona is left out when it adds nothing ("someone opening this file"). "" when the
    look line is not in the shape this reads (the two lines then stay as they are). clean False: something that stands
    outside these two lines is open, so there is no "all good"."""
    if _LOOK_NOT_RUN.search(str(look or "").strip()):
        return ""                                      # the look did not run: it is said as it is, never merged
    m = _LOOK_RX.fullmatch(str(look or "").strip())
    bare = re.fullmatch(r"Checked it(?: as (?P<who>.+?))?\.", str(look or "").strip())     # the look made no claim
    if not (m or bare) or not str(checks or "").strip():
        return ""
    who = ((m or bare).group("who") or "").strip()
    body = m.group("body").strip() if m else ""
    sents = [x.strip() for x in re.split(r"(?<=\.)\s+(?=[A-Z])", checks.strip()) if x.strip()]
    what = ""
    rest = []
    for x in sents:
        if x.startswith("Checked ") and not what:
            what = re.sub(r"\bopens cleanly\b", "opens", x[len("Checked "):].rstrip("."))
        else:
            rest.append(x)
    head = "Checked it" + (f" the way {who} would" if who and not _GENERIC_WHO.match(who) else "")
    if what:
        head += (", and " if what.startswith(("that ", "the ")) else ", ") + what
    first = body.rstrip(".")
    verdict = "all good" if first.lower() == "found nothing to fix" and not rest else first
    if first.lower() == "found nothing to fix" and not clean or verdict == "all good" and open_doubt(reply):
        verdict = ""                                   # the reply itself is unsure: the line claims nothing it is not
    return " ".join([f"{head}: {verdict}." if verdict else f"{head}."] + rest)


_NUM_WORDS = {"one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def _count(part: str) -> int:
    """Things named in "fixed 2 things: a and b", "fixed low contrast and a console error", "still open: a, b"."""
    m = re.match(r"\s*(\d+|one|a|an|two|three|four|five)\s+(?:things?|problems?|issues?)\b", part, re.I)
    if m:
        w = m.group(1).lower()
        return int(w) if w.isdigit() else _NUM_WORDS[w]
    part = re.split(r"[.;]", part, maxsplit=1)[0]
    m = re.search(r"\band (\d+) more\b", part)
    names = [x for x in re.split(r",\s*|\s+and\s+", re.sub(r"\band \d+ more\b", "", part)) if x.strip()]
    return max(1, len(names) + (int(m.group(1)) if m else 0))


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


# A look line that says the look could not be made: "Checked: could not draw deck.pptx: ...", "Checked: could not look
# at the page: ...", "Checked: could not open a browser to look at it: ...", "Checked: could not finish the check: ...".
_LOOK_NOT_RUN = re.compile(r"^Checked(?: as [^:]+)?:\s*(?:could not|couldn't|cannot|did not|was not able to)\b"
                           r"|\bNot checked:", re.I)


def footer(look: str, checks: dict | None = None, reply="") -> tuple[str, str]:
    """(the short muted line for the turn's footer, the full sentence for its fold) from the look line and the
    checks summary: "Checked · all good", "Checked · fixed 2 things", "Checked · fixed 1 thing · 1 to look at",
    "Checked · 1 not checked" (a check that could not run: never "all good"), "Not checked" (none could run). The
    reply itself carries no "Checked as ..." sentence (Lina, Priya, round 3). A reply that is itself unsure (open_doubt)
    gets no "all good". ("", "") when there is nothing."""
    look = str(look or "").strip()
    sm = checks or {}
    cline = str(sm.get("line") or "").strip()
    if not look and not cline:
        return "", ""
    trace = sm.get("traced") or {}
    if trace.get("said"):                              # the count of the figures keeps its own sentences, whatever the rest is merged into
        cline = " ".join(cline.replace(trace["said"], "", 1).split())
    clean = bool(trace.get("clean", True))
    full = (merge_line(look, cline, reply=reply, clean=clean) if look and cline else "") or " ".join(x for x in (look, cline) if x)
    full = " ".join(x for x in (full, trace.get("said")) if x)
    fixed = still = 0
    named: list = []                                   # what is still open, by name (Maya, round 4: "1 to look at" said
    low = look.lower()                                 # not what)
    m = re.search(r"\bfixed\s+(.+?)(?:\.\s|$|;\s*still open)", look, re.I | re.S)
    if m and not re.match(r"\s*nothing\b", m.group(1), re.I):
        fixed = _count(m.group(1).split(": ", 1)[0] if re.match(r"\s*\d+\s+things?\s*:", m.group(1)) else m.group(1))
    m = re.search(r"\bstill open:\s*(.+?)(?:\.\s|\.$|$)", look, re.I | re.S)
    if m:
        still += _count(m.group(1))
        named.append(m.group(1))
    if re.search(r"\b(?:does|do) not open\b|\bis empty\b|\bare empty\b|did not open", low):
        still = max(still, 1)
    # the look itself could not be made (the pages could not be drawn, the browser did not start, the page froze):
    # nothing was checked, and the footer says so instead of "all good" (LibreOffice failing on a Mac, 0.0.23)
    skipped = 1 if _LOOK_NOT_RUN.search(look) else 0
    m = re.search(r"\b(?:One thing to look at|Things to look at):\s*(.+?)(?:\.\s|\.$|$)", cline, re.S)
    if m:
        still += len([x for x in m.group(1).split("; ") if x.strip()]) if m.group(0).startswith("Things") else 1
        named.append(m.group(1))
    if trace.get("look"):
        still += len(trace["look"])
        named += trace["look"]
    skipped += len(sm.get("not_checked") or []) if isinstance(sm.get("not_checked"), list) else \
        (1 if re.search(r"\bNot checked:", cline) else 0)
    bits = []
    if fixed:
        bits.append("fixed " + _plural(fixed, "thing"))
    if still:
        point = _brief(named[0]) if still == 1 and len(named) == 1 else ""
        bits.append(f"{still} to look at" + (f": {point}" if point else ""))
    if skipped:
        ran = bool(re.match(r"Checked\b", cline)) or bool(trace) or bool(look and not _LOOK_NOT_RUN.search(look))
        if not ran and not bits:                       # nothing was checked at all: never "Checked ..."
            return "Not checked", full
        bits.append(f"{skipped} not checked")
    if not bits:
        if trace.get("none"):                          # figures, and no source to find them in: said, and nobody's fault
            return "Checked · figures not traced", full
        if open_doubt(reply) or int(sm.get("failed") or 0) > 0 or not clean:      # a check that did not pass and names nothing: no claim
            return "Checked", full
        bits.append("all good")
    return "Checked · " + " · ".join(bits), full


def _brief(point: str, limit: int = 60) -> str:
    """One open point, short enough for the footer: "legend sits on top of the two most expensive bars"."""
    t = re.sub(r"\s*\([^)]*\)", "", str(point or ""))          # "(where: ...)" stays in the fold
    t = " ".join(t.split()).strip(" .;:,")
    if re.match(r"(?:\d+|one|a|an|two|three|four|five)\s+(?:things?|problems?|issues?)\b", t, re.I):
        return ""                                              # "Still open: 1 thing." names nothing
    if len(t) <= limit:
        return t
    cut = t[:limit].rsplit(" ", 1)[0].rstrip(" ,;:")
    return cut + "..."


def final_line(run_id: str) -> str:
    return summary(run_id)["line"]


def events_for(run_id: str, since: int = 0) -> list[dict]:
    """Events for the progress panel, one per recorded check after the first `since` records."""
    out = []
    for r in _rows(run_id)[since:]:
        if r.get("kind") == "stage":                   # an engine's stage: the working line, not a check row
            out.append({"type": "job_stage", "text": r.get("label", "")})
            continue
        if r.get("kind") in ("detail", "fact"):        # names of what failed: shown with the final line, not as a row
            continue
        if r.get("kind") == "not_checked":             # a check that could not run: a row of its own, never a pass
            try:
                d = json.loads(r.get("subject") or "{}")
            except ValueError:
                d = {}
            d = d if isinstance(d, dict) else {}
            why = str(d.get("why") or "").rstrip(".")
            out.append({"type": "check", "kind": "not_checked", "ok": False, "not_checked": True,
                        "subject": d.get("subject", ""),
                        "text": "Not checked: " + str(r.get("label") or "").rstrip(".") + (f" ({why})" if why else "")})
            continue
        if r.get("kind") == "traced":                  # the count of a deck's figures: said as it is, no pass and no failure
            try:
                name = str(json.loads(r.get("subject") or "{}").get("subject") or "")
            except (ValueError, AttributeError):
                name = ""
            out.append({"type": "check", "kind": "figures_traced", "ok": r["ok"], "subject": name, "text": str(r.get("label") or "")})
            continue
        out.append({"type": "check", "kind": r["kind"], "ok": r["ok"], "subject": r.get("subject", ""),
                    "text": _row_text(r)})
    return out
