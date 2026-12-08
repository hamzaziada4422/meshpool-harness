"""What a deck build did and how long each step took (Dec 2026: a deck took about 45 minutes after the app said
"2 to 5 minutes"). Every stage line the build shows goes in here with its start and duration; build() writes it to
timeline.json next to the deck. The build also has one wall-clock budget: past it no new review, storyboard or
quality round starts, and the deck ships with its open issues listed. Builds run one at a time, so one recorder."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

# MH_DECK_BUDGET_S: seconds after which no new review round starts (default 900 = 15 minutes; 0 = no budget)
DEFAULT_BUDGET_S = 900

_T: dict = {}


def begin(budget_s: float | None = None) -> None:
    b = budget_s if budget_s is not None else float(os.environ.get("MH_DECK_BUDGET_S") or DEFAULT_BUDGET_S)
    _T.clear()
    _T.update(t0=time.monotonic(), budget=b, steps=[], cut=[])


def _kind(text: str) -> str:
    return re.sub(r"\s*\(round \d+\)", "", re.sub(r"\d+", "N", text)).strip()


def mark(text: str) -> None:
    """A new stage starts; the previous one ends."""
    if not _T:
        return
    now = time.monotonic()
    if _T["steps"]:
        _T["steps"][-1]["secs"] = round(now - _T["steps"][-1]["_t"], 2)
    _T["steps"].append({"stage": text, "kind": _kind(text), "at": round(now - _T["t0"], 2), "_t": now})


def elapsed() -> float:
    return time.monotonic() - _T["t0"] if _T else 0.0


def over_budget(what: str = "") -> bool:
    """True once the budget is spent; the loop that asked stops and the cut is recorded."""
    if not _T or not _T["budget"] or elapsed() < _T["budget"]:
        return False
    if what and what not in _T["cut"]:
        _T["cut"].append(what)
    return True


def report() -> dict:
    if not _T:
        return {}
    mark("end")
    steps = [{k: v for k, v in s.items() if k != "_t"} for s in _T["steps"][:-1]]
    by: dict[str, dict] = {}
    for s in steps:
        d = by.setdefault(s["kind"], {"count": 0, "secs": 0.0})
        d["count"] += 1
        d["secs"] = round(d["secs"] + s.get("secs", 0), 2)
    return {"total_s": round(elapsed(), 2), "budget_s": _T["budget"], "cut": list(_T["cut"]), "steps": steps,
            "by_kind": by}


def write(out: Path) -> dict:
    rep = report()
    try:
        (Path(out) / "timeline.json").write_text(json.dumps(rep, indent=1))
    except OSError:
        pass
    return rep
