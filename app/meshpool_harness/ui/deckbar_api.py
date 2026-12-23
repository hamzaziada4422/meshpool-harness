"""The quality bar in the deck view and in Settings > Company: reference decks and a ready / needs work mark per slide.

    GET  /api/deckbar                         the references, whose bar is in use (theirs, else the built-in one)
    POST /api/deckbar/add    {paths, name?}   keep uploaded decks (pptx or pdf; paths from /api/upload) as the bar
    POST /api/deckbar/remove {id}
    GET  /api/deckbar/grade?root=&path=       {"state": "none" | "working" | "ready", "ready": bool, "slides": [{"n",
                                              "ok", "reason", "problems"}], "source", "vision"}
    POST /api/deckbar/rework {root, path, slide}   the sentence the page sends to the chat to rebuild that slide

A deck the slides engine built carries its own grade (the engine's quality field in qa.json, written by the build); a
deck without one is graded here against the bar (engines/forge/review.grade_deck) on a background thread, once per
file version. References live under <meshpool home>/refbar. Pages are shown to the configured model only when it can
read images, under the same switch as the partner review; with no such model nothing is sent.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs

from meshpool_harness.errors import why as _why

_JOBS: dict[str, dict] = {}
_LOCK = threading.Lock()
_KEEP = 60                                          # cached grades kept


def _grades_dir() -> Path:
    from meshpool_harness import config as C
    d = C.home() / "refbar" / "grades"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _bar_sig() -> str:
    from engines.forge import refbar as RB
    return hashlib.sha1("|".join(r["id"] for r in RB.references()).encode()).hexdigest()[:8] or "default"


def _key(p: Path) -> str:
    st = p.stat()
    return hashlib.sha1(f"{p.resolve()}|{st.st_mtime_ns}|{st.st_size}|{_bar_sig()}".encode()).hexdigest()[:20]


def _run_files(p: Path) -> list[Path]:
    """Folders that may hold the build's records for this deck: beside it, and one level up (Meshpool outputs/<job>)."""
    return [p.parent, p.parent.parent]


def _is_engine_deck(p: Path) -> bool:
    return any((d / "slides.json").is_file() or (d / "qa.json").is_file() for d in _run_files(p))


def _slides_json(p: Path):
    for d in _run_files(p):
        f = d / "slides.json"
        if f.is_file():
            try:
                s = json.loads(f.read_text(encoding="utf-8"))
                return s.get("slides", s) if isinstance(s, dict) else s
            except (OSError, ValueError):
                return None
    return None


def view_of(res: dict) -> dict:
    """The page's view of a grade: one line per slide, whatever produced it."""
    sl = []
    for s in res.get("slides") or []:
        probs = [str(x) for x in (s.get("problems") or []) if str(x).strip()]
        sl.append({"n": int(s["n"]), "ok": bool(s.get("ok")), "problems": probs,
                   "reason": "" if s.get("ok") else (probs[0] if probs else "Below the quality bar.")})
    ready = None if not sl else (all(x["ok"] for x in sl) and res.get("ready") is not False)
    return {"ready": ready, "slides": sl, "source": res.get("source"), "vision": bool(res.get("vision")),
            "refs": res.get("refs") or []}


def _engine_quality(p: Path):
    """The build's own quality field (qa.json "quality": {"ready", "slides": [{"n", "ok", "problems"}]}) when it is
    at least as new as the deck; None otherwise (absent, or the deck was changed after it). Only the build's own,
    signed for this deck: a qa.json beside a deck may be the person's, or made up."""
    from engines.forge import integrity as IG
    for d in _run_files(p):
        for name in ("qa.json", "quality.json"):
            f = d / name
            if not f.is_file() or not (IG.trusted(f, p)):
                continue
            try:
                q = json.loads(f.read_text(encoding="utf-8"))
                q = q.get("quality") if name == "qa.json" and isinstance(q, dict) else q
                if isinstance(q, dict) and isinstance(q.get("slides"), list) and q["slides"] \
                        and f.stat().st_mtime + 5 >= p.stat().st_mtime:
                    return q
            except (OSError, ValueError):
                continue
    return None


def _grade_job(key: str, p: Path) -> None:
    from engines.forge import review as RV
    try:
        import tempfile
        with tempfile.TemporaryDirectory(prefix="bar_") as tmp:     # the slide pictures are only needed for the grade
            res = RV.grade_deck(str(p), slides=_slides_json(p), out_dir=tmp, rules=_rules())
        out = {"state": "ready", **view_of(res)} if res.get("status") == "ok" else \
            {"state": "none", "note": res.get("error") or "The deck could not be graded."}
        if out["state"] == "ready":
            f = _grades_dir() / f"{key}.json"
            f.write_text(json.dumps(out), encoding="utf-8")
            for old in sorted(f.parent.glob("*.json"), key=lambda x: x.stat().st_mtime)[:-_KEEP]:
                old.unlink(missing_ok=True)
    except Exception as e:  # noqa: BLE001 - a failed grade is "none", the deck stays usable
        out = {"state": "none", "note": f"The deck could not be graded. {_why(e)}"}
    with _LOCK:
        _JOBS[key] = dict(out, t=time.time())


def _rules() -> dict:
    try:
        from engines.forge import validate_pptx as VP
        return VP.load_rules()
    except Exception:  # noqa: BLE001
        return {}


def grade(root: str, rel: str) -> dict:
    from meshpool_harness.ui import previews as PV
    p = PV.resolve(root, rel)
    if p.suffix.lower() != ".pptx" or not _is_engine_deck(p):
        return {"state": "none"}
    q = _engine_quality(p)
    if q is not None:
        return {"state": "ready", **view_of(q), "source": "build"}
    key = _key(p)
    f = _grades_dir() / f"{key}.json"
    if f.is_file():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    with _LOCK:
        job = _JOBS.get(key)
        if job and job.get("state") in ("ready", "none"):
            return {k: v for k, v in job.items() if k != "t"}
        if not job:
            _JOBS[key] = {"state": "working", "t": time.time()}
            threading.Thread(target=_grade_job, args=(key, p), daemon=True).start()
    return {"state": "working"}


def rework_prompt(root: str, rel: str, slide: int) -> str:
    g = grade(root, rel)
    row = next((s for s in g.get("slides") or [] if s["n"] == slide), None)
    name = Path(rel).name
    why = " ".join(row["problems"][:2]) if row and row["problems"] else "It is below the quality bar."
    return (f"Fix slide {slide} of {name}: {why} Rebuild it so the body is full, the content sits in framed panels "
            f"with header bands and every figure has context, at the quality of our reference decks.")


def state() -> dict:
    from engines.forge import refbar as RB
    ab = RB.active_bar()
    return {"refs": [{k: r[k] for k in ("id", "name", "kind", "pages", "added")} for r in RB.references()],
            "source": ab["source"], "default_pages": len(RB.default_pages()),
            "bar": ab["bar"] and {m: ab["bar"][m] for m in RB.METRICS}}


def handle(method: str, u, body: bytes = b""):
    from engines.forge import refbar as RB
    path = u.path.rstrip("/")
    q = parse_qs(u.query)
    if method == "GET":
        if path == "/api/deckbar":
            return 200, state()
        if path == "/api/deckbar/grade":
            return 200, grade((q.get("root") or [""])[0], (q.get("path") or [""])[0])
        return 404, {"error": "not found"}
    data = json.loads(body.decode("utf-8")) if body else {}
    if not isinstance(data, dict):
        return 400, {"error": "The request must be a JSON object."}
    if path == "/api/deckbar/add":
        from meshpool_harness.ui.company_api import _uploads_only
        added = [RB.add_reference(p, data.get("name") or None) for p in _uploads_only(data.get("paths"))]
        return 200, dict(state(), added=[r["id"] for r in added])
    if path == "/api/deckbar/remove":
        if not RB.remove_reference(str(data.get("id") or "")):
            raise ValueError("That reference no longer exists.")
        return 200, state()
    if path == "/api/deckbar/rework":
        n = data.get("slide")
        if not isinstance(n, int) or isinstance(n, bool) or n < 1:
            raise ValueError("Say which slide.")
        return 200, {"prompt": rework_prompt(str(data.get("root") or ""), str(data.get("path") or ""), n)}
    return 404, {"error": "not found"}
