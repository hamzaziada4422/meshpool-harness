"""What the gateway says about its own pricing, for the setup text. Off unless MH_GATEWAY_PRICING_INFO is on.

The gateway may add an optional `meshpool` object ({"discount_pct": 10, "pricing_note": "..."}) to GET /v1/models, or
answer GET /v1/meshpool/info with it. Nothing about prices is written in this app: the note comes from the gateway,
or the app shows FALLBACK, which has no number. The answer is kept in memory for 24 hours. Any error gives FALLBACK.
The key is only sent as the request's auth header; it is never logged."""
from __future__ import annotations

import json
import os
import time
import urllib.request

FALLBACK = "Every model on one key, at the prices on meshpool.ai/pricing."
TTL = 24 * 3600
TIMEOUT = 3
_cache: dict = {}        # {"at": float, "note": str}


def _enabled() -> bool:
    v = os.environ.get("MH_GATEWAY_PRICING_INFO")
    if v is None:
        from meshpool_harness import config as C
        v = C.read().get("MH_GATEWAY_PRICING_INFO", "")
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def _get(url: str, key: str):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "User-Agent": "meshpool"} if key
                                 else {"User-Agent": "meshpool"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:     # noqa: S310 - the configured gateway address
        return json.loads(r.read(200_000).decode("utf-8", "replace"))


def _note_from(obj) -> str:
    info = obj.get("meshpool") if isinstance(obj, dict) else None
    note = info.get("pricing_note") if isinstance(info, dict) else ""
    return " ".join(note.split())[:200] if isinstance(note, str) else ""


def _fetch() -> str:
    from meshpool_harness import providers as PV
    base, key = (PV.key_base() or "").rstrip("/"), PV.key()
    if not base:
        return ""
    for path in ("/models", "/meshpool/info"):
        try:
            note = _note_from(_get(base + path, key))
        except Exception:  # noqa: BLE001 - quiet fallback on any error
            note = ""
        if note:
            return note
    return ""


def pricing_note(force: bool = False) -> str:
    """The gateway's pricing note, or FALLBACK (no number) when it is off, absent, or the call fails."""
    if not _enabled():
        return FALLBACK
    now = time.time()
    if not force and _cache and now - _cache["at"] < TTL:
        return _cache["note"] or FALLBACK
    try:
        note = _fetch()
    except Exception:  # noqa: BLE001
        note = ""
    _cache.update(at=now, note=note)
    return note or FALLBACK
