"""Content ids: BLAKE3 of the bytes, used for exact dedupe and as the cache key of every file the registry writes.

BLAKE3 when the blake3 package is installed (the `library` extra); otherwise BLAKE2b-256 from the standard library.
The registry stores which one built it (ALGO) and rebuilds from scratch when that changes, so ids never mix.
"""
from __future__ import annotations

import hashlib
import json

try:                                                   # optional: pip install blake3 (app/pyproject.toml, extra "library")
    import blake3 as _b3
    ALGO = "blake3"
except ImportError:                                    # pragma: no cover - exercised where blake3 is absent
    _b3 = None
    ALGO = "blake2b"


def content_id(data: bytes) -> str:
    """64 hex characters naming these bytes."""
    if _b3 is not None:
        return _b3.blake3(data).hexdigest()
    return hashlib.blake2b(data, digest_size=32).hexdigest()


def canon(obj) -> bytes:
    """Sorted-key compact JSON: the same structure always gives the same bytes."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode()


def canon_id(obj) -> str:
    return content_id(canon(obj))


def short(cid: str, n: int = 16) -> str:
    return cid[:n]
