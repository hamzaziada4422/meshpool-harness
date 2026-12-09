"""A research cache shared by every run on this computer: a search answered once is never asked again within its life, a page
read once is never fetched again. Free search engines limit a computer fast, so a rerun, a second deck or a retry must cost
no searches. MH_RESEARCH_CACHE=0 turns it off; MESHPOOL_HOME (or ~/.meshpool) holds it."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

SEARCH_TTL = 3 * 86400
PAGE_TTL = 14 * 86400


def enabled() -> bool:
    return os.environ.get("MH_RESEARCH_CACHE", "1") != "0"


def folder() -> Path:
    home = os.environ.get("MESHPOOL_HOME") or os.path.join(os.path.expanduser("~"), ".meshpool")
    return Path(os.environ.get("MH_RESEARCH_CACHE_DIR") or Path(home) / "research_cache")


def _key(kind: str, text: str) -> Path:
    norm = re.sub(r"\s+", " ", str(text or "").strip().lower())
    return folder() / kind / (hashlib.sha256(norm.encode()).hexdigest()[:24] + ".json")


def get(kind: str, text: str, ttl: float):
    if not enabled():
        return None
    p = _key(kind, text)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if time.time() - float(d.get("t", 0)) <= ttl:
            return d.get("v")
    except (OSError, ValueError):
        pass
    return None


def put(kind: str, text: str, value) -> None:
    if not enabled() or not value:
        return
    p = _key(kind, text)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({"t": time.time(), "q": str(text)[:300], "v": value}), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass
