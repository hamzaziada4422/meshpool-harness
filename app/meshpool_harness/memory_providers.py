"""Where recalled memory can come from. The local provider is today's fact store, unchanged. The organization provider
is an optional HTTP service (see docs/setup/organization-memory.md) that shares facts across a team. It is off unless
a URL is set and the switch is on, it never blocks a chat, and nothing is sent to it unless the user shares a fact.

The shape (prefetch, save, sync, health behind one small interface, failures contained) follows Hermes Agent's memory
provider design (MIT); written anew."""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("meshpool.org_memory")

TIMEOUT_S = 3.0                    # every call to the organization service
BACKOFF_S = 60.0                   # after a failure, chats skip the service for this long
FACT_MAX = 400                     # characters kept from one organization fact
LIMIT_MAX = 20                     # facts asked for at most
SOURCE_LOCAL, SOURCE_ORG = "local", "organization"


class MemoryProvider:
    """prefetch -> facts ({id, text, source}); save for a fact the user shares; sync and health for the settings page."""
    name = "provider"

    def available(self) -> bool:
        return True

    def prefetch(self, query: str = "", project: str = "", limit: int = 2500, **kw) -> list[dict]:
        return []

    def save(self, fact: dict) -> dict:
        raise NotImplementedError

    def sync(self) -> dict:
        return {"ok": True}

    def health(self) -> dict:
        return {"ok": self.available()}


class LocalProvider(MemoryProvider):
    """Wraps memstore.select, with the same rules and the same result as before."""
    name = SOURCE_LOCAL

    def prefetch(self, query: str = "", project: str = "", limit: int = 0, harness: str = "", exclude=(), **kw) -> list[dict]:
        from meshpool_harness import memstore as MS
        return [{"id": f["id"], "text": f["text"], "source": SOURCE_LOCAL}
                for f in MS.select(query, project, harness, exclude, limit or None)]

    def save(self, fact: dict) -> dict:
        from meshpool_harness import memstore as MS
        f, made = MS.add(fact.get("text", ""), kind="stated", source={"type": "manual"})
        return {"id": f["id"], "created": made}


# ---------- configuration ----------------------------------------------------------------------------------------
# Stored with the other settings and keys (the settings file), or set in the environment. The key is never logged.
URL_KEY, SECRET_KEY, ON_KEY = "MH_ORG_MEMORY_URL", "MH_ORG_MEMORY_KEY", "MH_ORG_MEMORY_ON"


def _get(name: str) -> str:
    v = os.environ.get(name)
    if v is None:
        try:
            from meshpool_harness import config as C
            v = C.read().get(name, "")
        except Exception:  # noqa: BLE001
            v = ""
    return (v or "").strip()


def config() -> dict:
    url = _get(URL_KEY).rstrip("/")
    on = _get(ON_KEY)
    return {"url": url, "key": _get(SECRET_KEY), "on": bool(url) and on not in ("0", "false", "no", "off")}


def visible() -> bool:
    """The settings section shows only for people who opted in with MH_ORG_MEMORY=1 or already have a URL."""
    return _get("MH_ORG_MEMORY") == "1" or bool(_get(URL_KEY))


def save_config(url: str = None, key: str = None, on: bool = None) -> dict:
    from meshpool_harness import config as C
    vals = {}
    if url is not None:
        url = re.sub(r"\s", "", url or "")
        if url and not re.match(r"^https?://[^/\s]+", url):
            raise ValueError("The address must start with http:// or https:// and name a host.")
        vals[URL_KEY] = url.rstrip("/")
    if key:                                            # a blank key keeps the saved one
        vals[SECRET_KEY] = C.clean_key(key)
    if on is not None:
        vals[ON_KEY] = "1" if on else "0"
    if vals:
        C.write(vals)
        for k, v in vals.items():
            if v:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)
    return public_config()


def public_config() -> dict:
    c = config()
    return {"url": c["url"], "key_set": bool(c["key"]), "key_hint": ("ends in " + c["key"][-4:]) if len(c["key"]) >= 8 else
            ("set" if c["key"] else ""), "on": c["on"]}


# ---------- the organization provider ------------------------------------------------------------------------------
_state = {"warned": False, "down_until": 0.0}
_lock = threading.Lock()


def reset() -> None:
    with _lock:
        _state.update(warned=False, down_until=0.0)


def clean_fact(text) -> str:
    """One organization fact as plain text: no fence tags (it must not close or fake the memory fence), one line."""
    from meshpool_harness import assistant as A
    t = " ".join(str(text or "").replace(A.FENCE_OPEN, "").replace(A.FENCE_CLOSE, "").split())[:FACT_MAX]
    return "" if (not t or A.BAD.search(t)) else t


class OrgProvider(MemoryProvider):
    name = SOURCE_ORG

    def __init__(self, url: str, key: str = ""):
        self.url, self.key = url.rstrip("/"), key

    def available(self) -> bool:
        return bool(self.url)

    def _call(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, method=method)
        req.add_header("Accept", "application/json")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if self.key:
            req.add_header("Authorization", "Bearer " + self.key)
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            raw = r.read(1_000_000)
        return json.loads(raw.decode("utf-8")) if raw.strip() else {}

    def _why(self, e: Exception) -> str:
        if isinstance(e, urllib.error.HTTPError):
            return f"HTTP {e.code}"
        if isinstance(e, (TimeoutError, urllib.error.URLError, OSError)):
            r = getattr(e, "reason", e)
            return "timed out" if isinstance(r, TimeoutError) or "timed out" in str(r) else "cannot connect"
        return "unexpected answer"

    def _fail(self, e: Exception) -> None:
        with _lock:
            _state["down_until"] = time.time() + BACKOFF_S
            first, _state["warned"] = not _state["warned"], True
        if first:                                      # once, with no key and no address details
            log.warning("Organization memory is not available (%s). Chats continue with local memory.", self._why(e))

    def prefetch(self, query: str = "", project: str = "", limit: int = 1250, count: int = LIMIT_MAX, **kw) -> list[dict]:
        if time.time() < _state["down_until"]:
            return []
        q = urllib.parse.urlencode({"q": (query or "")[:500], "project": (project or "")[:200],
                                    "limit": max(1, min(int(count), LIMIT_MAX))})
        try:
            d = self._call("GET", "/v1/org-memory/search?" + q)
            rows = d.get("facts") if isinstance(d, dict) else None
            if not isinstance(rows, list):
                raise ValueError("bad shape")
        except Exception as e:  # noqa: BLE001 - never block a chat
            self._fail(e)
            return []
        with _lock:
            _state["warned"] = False
        out, used = [], 0
        for r in rows[:LIMIT_MAX]:
            t = clean_fact(r.get("text") if isinstance(r, dict) else "")
            if not t or used + len(t) + 3 > limit:
                continue
            used += len(t) + 3
            out.append({"id": str(r.get("id", ""))[:80], "text": t, "source": SOURCE_ORG})
        return out

    def save(self, fact: dict) -> dict:
        """Share one fact. Raises with a plain message when the service refuses; only called after an explicit action."""
        t = clean_fact(fact.get("text"))
        if not t:
            raise ValueError("That fact cannot be shared.")
        try:
            d = self._call("POST", "/v1/org-memory/facts",
                           {"text": t, "project": str(fact.get("project") or "")[:200],
                            "client_id": str(fact.get("id") or "")[:80]})
        except Exception as e:  # noqa: BLE001
            raise RuntimeError("Could not share this with your organization: " + self._why(e) + ".") from None
        return {"id": str((d or {}).get("id", "")), "shared": True}

    def health(self) -> dict:
        try:
            d = self._call("GET", "/v1/org-memory/health")
            return {"ok": bool(isinstance(d, dict) and d.get("ok")), "version": (d or {}).get("version")}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "reason": self._why(e)}

    def sync(self) -> dict:
        h = self.health()
        if h["ok"]:
            reset()
        return h


def org_provider() -> OrgProvider | None:
    """The organization provider when it is configured and switched on, else None (and nothing changes anywhere)."""
    c = config()
    return OrgProvider(c["url"], c["key"]) if c["on"] else None


def share_fact(fact: dict) -> dict:
    """Send one fact the user chose to share. Never called automatically."""
    p = org_provider()
    if p is None:
        raise ValueError("Organization memory is not turned on.")
    return p.save(fact)
