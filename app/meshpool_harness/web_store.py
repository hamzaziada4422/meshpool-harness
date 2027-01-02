"""What web search and fetch keep between calls and between restarts: a SQLite cache (search answers, fetched
pages), the circuit breaker that rests an engine that failed us, and the polite global rate limits of the
public-data hosts (SEC, Wikipedia, arXiv). Everything lives in one file under the app data folder; a store that
cannot be opened degrades to nothing (no cache, no persisted rest), never to an error."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from collections import deque
from pathlib import Path

_LOCK = threading.Lock()
_CONN: dict[str, sqlite3.Connection] = {}       # database path -> connection (the data folder differs per test and per user)
REST_STEPS = (300, 1800, 21600)                 # 5 min, 30 min, 6 h: each new trip in a row rests longer
NAMES = {"metasearch": "Startpage"}             # an engine's name for people, where ours says nothing to them (web._ddgs)
TRIP_AFTER = 3                                  # consecutive soft failures before a trip; a hard one (429, 403, captcha) trips at once


def _path() -> Path:
    from meshpool_harness import config
    return config.home() / "cache" / "web.sqlite"


def _db() -> sqlite3.Connection | None:
    try:
        p = str(_path())
    except Exception:                            # noqa: BLE001 - no data folder: no store
        return None
    c = _CONN.get(p)
    if c is not None:
        return c
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        c = sqlite3.connect(p, timeout=5, check_same_thread=False, isolation_level=None)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("CREATE TABLE IF NOT EXISTS kv (kind TEXT, k TEXT, at REAL, v TEXT, PRIMARY KEY (kind, k))")
        c.execute("CREATE TABLE IF NOT EXISTS breaker (name TEXT PRIMARY KEY, fails INT, level INT, until REAL)")
        # why an engine rests: a table of its own, so an older meshpool on the same folder still writes breaker
        c.execute("CREATE TABLE IF NOT EXISTS rest_why (name TEXT PRIMARY KEY, until REAL, why TEXT)")
    except (sqlite3.Error, OSError):
        return None
    if len(_CONN) > 8:
        _CONN.clear()
    _CONN[p] = c
    return c


def _run(sql: str, args: tuple = ()):
    with _LOCK:
        c = _db()
        if c is None:
            return None
        try:
            return c.execute(sql, args).fetchall()
        except sqlite3.Error:
            return None


# ---- cache -------------------------------------------------------------------------------------------------------
def ttl(kind: str) -> float:
    """Seconds an answer is kept: search 24 h (MH_SEARCH_CACHE_S), pages 7 d (MH_PAGE_CACHE_S). 0 turns it off."""
    name, default = ("MH_SEARCH_CACHE_S", 86400) if kind == "search" else ("MH_PAGE_CACHE_S", 604800)
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def get(kind: str, key: str):
    t = ttl(kind)
    if t <= 0:
        return None
    rows = _run("SELECT at, v FROM kv WHERE kind=? AND k=?", (kind, key))
    if not rows or time.time() - rows[0][0] >= t:
        return None
    try:
        return json.loads(rows[0][1])
    except ValueError:
        return None


def put(kind: str, key: str, value) -> None:
    if ttl(kind) <= 0:
        return
    try:
        blob = json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        return
    _run("INSERT OR REPLACE INTO kv VALUES (?,?,?,?)", (kind, key, time.time(), blob))


def clear() -> int:
    """Settings > Clear cache: forget every kept answer and page. Returns how many were removed."""
    rows = _run("SELECT COUNT(*) FROM kv") or [(0,)]
    _run("DELETE FROM kv")
    return int(rows[0][0])


def search_key(query: str, n: int, recency: str, region: str) -> str:
    return json.dumps([" ".join(query.lower().split()), n, recency or "", region or ""])


# ---- circuit breaker ---------------------------------------------------------------------------------------------
def resting_until(name: str) -> float:
    rows = _run("SELECT until FROM breaker WHERE name=?", (name,))
    return float(rows[0][0]) if rows else 0.0


def _because(name: str, until: float, why: str) -> None:
    _run("INSERT OR REPLACE INTO rest_why VALUES (?,?,?)", (name, until, why))


def resting() -> list[dict]:
    """The engines that rest now, the first one back first: [{"engine", "name" (the one people know), "until" (seconds
    since 1970), "why"}]. It only reads. why is "refused" (429, 403, a check for people), "failing" (three failures or
    empty answers in a row), "unrelated" (answers that had nothing to do with the question), "unreachable" (no answer
    in time: the connection as often as the engine) or "" (not known)."""
    rows = _run("SELECT b.name, b.until, w.why FROM breaker b LEFT JOIN rest_why w ON w.name=b.name AND w.until=b.until "
                "WHERE b.until>? ORDER BY b.until, b.name", (time.time(),)) or []
    return [{"engine": n, "name": NAMES.get(n, n), "until": float(u), "why": w or ""} for n, u, w in rows]


def trip(name: str, hard: bool, floor: float = 0.0) -> float:
    """A failure of one engine. Hard (429, 403, captcha, an empty answer) rests it at once; a soft one only after
    TRIP_AFTER in a row. Each trip in a row rests longer (5 min, 30 min, 6 h). Returns the time it may be asked again
    (0 when it is not resting)."""
    rows = _run("SELECT fails, level, until FROM breaker WHERE name=?", (name,)) or []
    fails, level, until = (rows[0] if rows else (0, 0, 0.0))
    if until > time.time():                      # already resting: parallel stragglers do not escalate it
        return float(until)
    fails += 1
    if not hard and fails < TRIP_AFTER:
        _run("INSERT OR REPLACE INTO breaker VALUES (?,?,?,?)", (name, fails, level, 0.0))
        return 0.0
    until = time.time() + max(REST_STEPS[min(level, len(REST_STEPS) - 1)], floor)
    _run("INSERT OR REPLACE INTO breaker VALUES (?,?,?,?)", (name, 0, level + 1, until))
    _because(name, until, "refused" if hard else "failing")
    return until


def rest(name: str, seconds: float, why: str = "") -> float:
    until = time.time() + seconds
    _run("INSERT OR REPLACE INTO breaker VALUES (?,?,?,?)",
         (name, 0, (_run("SELECT level FROM breaker WHERE name=?", (name,)) or [(0,)])[0][0], until))
    _because(name, until, why)
    return until


def ok(name: str) -> None:
    """The engine answered: its failures and its climb up the rest steps are forgotten."""
    _run("DELETE FROM breaker WHERE name=? AND until<?", (name, time.time()))


# ---- polite limits for public-data hosts -------------------------------------------------------------------------
# host suffix -> (requests, per seconds). SEC allows 10 a second in all; 8 keeps room. Wikimedia asks for under 5 a
# second. arXiv asks for one request every 3 seconds on one connection.
LIMITS = (("sec.gov", 8, 1.0), ("wikipedia.org", 4, 1.0), ("wikidata.org", 4, 1.0), ("arxiv.org", 1, 3.0))
_HITS: dict[str, deque] = {}
_HOLD: dict[str, float] = {}                     # host group -> not before (a Retry-After)
_LIM_LOCK = threading.Lock()
MAX_WAIT = 20.0


def _group(host: str):
    host = host.lower().removeprefix("www.")
    for suffix, n, per in LIMITS:
        if host == suffix or host.endswith("." + suffix):
            return suffix, n, per
    return None


def polite(host: str) -> None:
    """Block until one more request to this host is within its limit, counted across every tool and thread."""
    g = _group(host)
    if g is None:
        return
    suffix, n, per = g
    while True:
        with _LIM_LOCK:
            now = time.monotonic()
            q = _HITS.setdefault(suffix, deque())
            while q and now - q[0] >= per:
                q.popleft()
            wait = max(_HOLD.get(suffix, 0) - now, 0.0)
            if not wait and len(q) < n:
                q.append(now)
                return
            if not wait:
                wait = per - (now - q[0])
        if wait > MAX_WAIT:
            raise OverflowError(f"{suffix} asked too often; try again in a moment")
        time.sleep(min(max(wait, 0.01), 1.0))


def retry_after(host: str, seconds: float) -> None:
    """The host asked us to wait (Retry-After on a 429): nobody calls it before that."""
    g = _group(host)
    if g is not None:
        with _LIM_LOCK:
            _HOLD[g[0]] = max(_HOLD.get(g[0], 0), time.monotonic() + min(max(seconds, 0), 120))
