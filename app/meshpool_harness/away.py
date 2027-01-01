"""While you were away: what finished since the user last looked, and nothing else.

Finished scheduled runs get one line each, and so does a goal that was met, stopped or paused. A task with "Only tell me when something changed" is reported only when
its result says something else than the previous run's (`same`). Insight cards (within budget) follow. Everything is read from data Meshpool
already keeps; no model call. The last time the user looked is kept in <Meshpool data folder>/insights/away.json.
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

from meshpool_harness import config as C


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


MAX_RUNS = 6
SAME = 0.9                      # this share of two reports' words is the same: the rest is another way to say it
RUN_S = 900                     # a clock time in a report this soon after its run began is the time of the run


def _file() -> Path:
    return C.home() / "insights" / "away.json"


def _state() -> dict:
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    from meshpool_harness import assistant as A
    A._write(_file(), json.dumps(d))


_CLOCK = re.compile(r"(?<![\d:.,])(\d{1,2}):(\d\d)(?::\d\d)?(?!:?\d)(?:\s*(?:([ap])\.?m\b\.?|([صم])(?!\w)))?", re.I)
_NUMERIC = re.compile(r"(?<![\d/.-])(\d{1,4})([/.-])(\d{1,2})\2(\d{2,4})(?![\d/-]|\.\d)")
_DAY_YEAR = re.compile(r"(?<![\d/.-])(\d{1,2})[^\W\d_]{0,2}\.?\s+(?:([^\W\d_]{2})\s+)?[^\W\d_]{3,}\.?\s+(?(2)\2\s+)(\d{4})\b")
_ITEM = re.compile(r"\s*(?:#+|>|([-*+•–]))\s+")


def _unstamped(line: str, ran: float) -> str:
    """A line without the date and the time of the run itself."""
    from engines.review import asked_for as AF
    began, ended = datetime.fromtimestamp(ran), datetime.fromtimestamp(ran + RUN_S)
    days = {(d.year, d.month, d.day) for d in (began, ended)}
    minute = began.hour * 60 + began.minute

    def clock(m):
        h, noon = int(m.group(1)), (m.group(3) or m.group(4) or "").lower()
        if noon:
            h = h % 12 + (12 if noon in ("p", "م") else 0)
        after = (h * 60 + int(m.group(2)) - minute) % 1440
        return " " if h < 24 and (after <= RUN_S // 60 or after == 1439) else m.group(0)

    def named(m):
        g = m.groupdict()
        mon = g["m3"] or (g["m1"] or g["m2"]).lower()
        mon, day, year = int(mon) if g["m3"] else AF._MONTHS[mon], int(g["d1"] or g["d2"] or g["d3"]), g["y1"] or g["y2"] or g["y3"]
        w = (g["w"] or "").lower()
        w = AF._AR_DAYS.get(w, AF._DAYS.index(w) if w in AF._DAYS else None)
        ours = any(day == d and mon == mo and int(year or y) == y and w in (None, datetime(y, mo, d).weekday()) for y, mo, d in days)
        if g["m2"] and not year and re.match(r"\s+[^\W\d_]", m.string[m.end():m.end() + 9]):
            ours = False                                    # "in December 31 invoices came" is a count
        return " " if ours else m.group(0)

    def numeric(m):
        x, y, z = int(m.group(1)), int(m.group(3)), int(m.group(4))
        ours = any(t in days for t in ((x, y, z), (z, y, x), (z, x, y), (2000 + z, y, x), (2000 + z, x, y)))
        return " " if ours else m.group(0)

    def worded(m):                                          # "31. Dezember 2026", "31 de dezembro de 2026": the month in any language
        return " " if any(int(m.group(1)) == d and int(m.group(3)) == y for y, _mo, d in days) else m.group(0)
    line = AF._DATE.sub(named, re.sub(r"(?<=\d)T(?=\d)", " ", line))
    return _CLOCK.sub(clock, _NUMERIC.sub(numeric, _DAY_YEAR.sub(worded, line)))


def _facts(line: str) -> str:
    """What may not differ in a line of a report: its figures, its names (a capital letter that does not only begin a sentence) and its
    marks such as a tick, in their order; of a row of a table every cell. "" when it has none."""
    if line.count("|") > 1:
        return " | ".join(" ".join(c.split()) for c in line.casefold().split("|")) if re.search(r"[^\s|:-]", line) else ""
    lead = _ITEM.match(line)
    words, out, begins = line[lead.end() if lead else 0:].split(), [], not (lead and lead.group(1))      # "- Marsh: 300": a name
    for w, after in zip(words, [*words[1:], ""]):
        core = w.strip(".,;:!?\"'…“”‘’«»„_*،؛؟")
        if not (core[:1] == "(" and core[-1:] == ")" and any(c.isdecimal() for c in core)):      # (300) may be a minus
            core = core.strip("()[]")
        name = any(c.isupper() for c in core[begins:]) and not re.fullmatch(r"I(?:['’]\w+)?", core)
        if name or any(c.isdigit() or unicodedata.category(c) in ("So", "Sm", "Sc") for c in core) or w == "-" and after[:1].isdigit():
            out.append(core or w)
        begins = bool(re.search(r"[.!?؟][\"'”’»)]*$", w))
    return " ".join(out)


def _said(text: str, ran: float) -> tuple[set, Counter]:
    """(the words of a report, the facts of its lines). ran: the date and time of this run in its first line are no facts; further down
    they may be the news: "The last payment came in on 31 December 2026"."""
    t = "".join(str(unicodedata.digit(c)) if c.isdecimal() and not c.isascii() else c for c in unicodedata.normalize("NFC", text or ""))
    t = re.sub(r"\[([ xX])\]", lambda m: "☐" if m.group(1) == " " else "☑", re.sub(r"\*\*|`", "", t)).strip()
    first, _, rest = t.partition("\n")
    bare = _unstamped(first, ran) if ran else first
    if rest.strip() and not re.search(r"\w", bare):           # nothing but the stamp
        t = rest
    return set(re.findall(r"\w+", t.casefold())), Counter(f for x in (bare, *rest.splitlines()) if (f := _facts(x)))


def same(a: dict, b: dict) -> bool:
    """Do two runs ({"text", "ts"}) say the same? A figure, a name or a date more, less or changed is a change, in whatever order the
    lines stand. Other words may differ a little: no model words a report the same way twice."""
    for stamped in (True, False):                           # a date in the first line: the same one again, or each time that of the run
        (x, fx), (y, fy) = (_said(r["text"], 0 if stamped else r.get("ts") or 0) for r in (a, b))
        if fx == fy and len(x & y) >= SAME * len(x | y):
            return True
    return False


def _before(prev: dict | None, sid: str) -> dict | None:
    """The run before the one in chat `sid`; None when it is not known, and then the run is told."""
    if not prev:
        return None
    if prev.get("sid") == sid:                              # looked at before, perhaps while it was still writing
        return prev.get("before")
    text = str(prev.get("text") or "")                      # an older version kept the first 4,000 characters only
    return {"text": text, "ts": prev.get("ts") or 0} if text and ("before" in prev or len(text) < 4000) else None


def one_line(text: str, n: int = 160) -> str:
    from meshpool_harness import assistant as A
    t = A.dashless(re.sub(r"\s+", " ", re.sub(r"[#*_`>]+", "", text or "")).strip())
    m = re.match(r"(.{20,%d}?[.!?])(\s|$)" % n, t)
    t = m.group(1) if m else t
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def last_reply(sid: str) -> str:
    from meshpool_harness.ui import hub
    evs = hub._events(sid)
    return next((e.get("text", "") for e in reversed(evs) if e.get("type") == "assistant" and e.get("text")), "")


def mark_seen(now: float | None = None) -> None:
    s = _state()
    s["seen"] = now or time.time()
    _save(s)


def goal_runs(since: float) -> list[dict]:
    """One line for each goal (agent/goal.py) that was met, stopped or paused since the user last looked."""
    out = []
    try:
        from meshpool_harness.agent import goal as G
        files = list((C.runs_dir() / "sessions").glob("*/goal.json"))     # this data folder's chats
    except Exception:  # noqa: BLE001
        return out
    for f in files:
        st = G.load(f.parent)
        if not st or st.get("status") not in ("met", "stopped", "paused") or st.get("dismissed"):
            continue
        ts = float(st.get("ended") or st.get("updated") or 0)
        if ts <= since:
            continue
        sid = f.parent.name
        try:
            from meshpool_harness.ui import agent_api as AG
            meta = AG.read_meta(sid)
            if meta.get("incognito") or meta.get("deleted"):
                continue
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "away.goal_runs")
        out.append({"task_id": "goal:" + sid, "name": "Goal", "ts": ts, "line": G.away_line(st)[:240],
                    "chat_id": sid, "changed": True, "goal": st.get("status")})
    return out


def report(now: float | None = None, with_cards: bool = True) -> dict:
    """{runs: [{task_id, name, ts, line, chat_id, changed}], quiet: [names of tasks that did not change],
    cards: [...], since}. Empty runs and cards: nothing to show."""
    from meshpool_harness import assistant as A
    now = now or time.time()
    st = _state()
    since = st.get("seen") or (now - 86400)
    results = st.setdefault("results", {})
    runs, quiet = [], []
    for t in A.tasks():
        sid, ran = t.get("last_thread"), t.get("last_run")
        if not sid or not ran or ran <= since:
            continue
        try:
            from meshpool_harness.ui import agent_api as AG
            if AG.read_meta(sid).get("incognito"):
                continue
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "away.report")
        text = last_reply(sid)
        if not text:
            continue
        now_, before = {"text": text, "ts": ran}, _before(results.get(t["id"]), sid)
        changed = not t.get("only_on_change") or not before or not same(before, now_)
        results[t["id"]] = {"sid": sid, **now_, "before": before}
        if changed:
            runs.append({"task_id": t["id"], "name": t.get("name", ""), "ts": ran, "line": one_line(text),
                         "chat_id": sid, "changed": True})
        else:
            quiet.append(t.get("name", ""))
    runs += goal_runs(since)                 # a goal met, stopped or paused while the user was away: one line each
    runs.sort(key=lambda r: -r["ts"])
    cards = []
    if with_cards:
        try:
            from meshpool_harness import insights as I
            cards = I.cards_for("home")[:3]
        except Exception:  # noqa: BLE001
            cards = []
    _save(st)                                # remember the results for the next comparison, not that it was seen
    return {"runs": runs[:MAX_RUNS], "quiet": quiet, "cards": cards, "since": since,
            "empty": not runs and not cards}
