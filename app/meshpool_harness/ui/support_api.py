"""Private support reports: "Report this" sends to the organization's own support address instead of a public GitHub
issue, when one is set (policy support_endpoint, else the setting MH_SUPPORT_ENDPOINT). Without one, nothing here is
used and the page opens GitHub as before.

    POST /api/support/status     {enabled}
    POST /api/support/preview    {note, step} -> {enabled, id, payload, host}: the exact report, for the user to read
    POST /api/support/send       {id} -> {ok}: sends the payload that preview returned, unchanged

The report holds the user's note, the version, the system, the step that failed, the last 200 lines of the app log,
with keys, tokens and passwords hidden, and the recurring failures of the last 7 days from the incident log
(incidents.digest: no paths, prompts or file contents). Nothing is sent before the user confirms the preview. The server sends it (over
HTTPS only), so the page never talks to another host. server.py checks the launch token and origin first.
"""
from __future__ import annotations

import json
import platform
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

from meshpool_harness import config as C

LOG_LINES = 200
_KEEP_S = 15 * 60
_PREVIEWS: dict = {}
_LOCK = threading.Lock()
_LAUNCH_KEY = re.compile(r"([?&](?:k|key|token)=)[^&\s\"']+", re.I)


def endpoint() -> str:
    """The support address in force: the policy's, else the setting's; https only, else ""."""
    from meshpool_harness import policy as POL
    e = (POL.get("support_endpoint") or "").strip()
    if not e:
        import os
        e = (os.environ.get("MH_SUPPORT_ENDPOINT") or C.read().get("MH_SUPPORT_ENDPOINT") or "").strip()
    try:
        u = urlparse(e)
    except ValueError:
        return ""
    return e if u.scheme == "https" and u.hostname else ""


def redact(text: str) -> str:
    """Keys hidden with the app's own helpers (redact.py for what the chat shows, config.redact_secrets for logs),
    and the window's launch key taken out of any address."""
    from meshpool_harness.redact import redact as _hide
    s = _hide(str(text or ""))
    s = C.redact_secrets(s)
    return _LAUNCH_KEY.sub(lambda m: m.group(1) + "[hidden]", s)


def log_tail(n: int = LOG_LINES) -> list[str]:
    p = C.runs_dir() / "app.log"
    try:
        with open(p, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 512 * 1024))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    return [redact(x)[:2000] for x in lines[-n:]]


def _os_name() -> str:
    try:
        return f"{platform.system()} {platform.release()} ({platform.machine()})".strip()
    except Exception:  # noqa: BLE001
        return sys.platform


def build(note: str = "", step: str = "") -> dict:
    try:
        from meshpool_harness import __version__ as ver
    except Exception:  # noqa: BLE001
        ver = "unknown"
    return {"note": redact(note)[:4000], "version": ver, "os": _os_name(), "step": redact(step)[:1500],
            "log": log_tail(), "incidents": incidents()}


INCIDENT_FIELDS = ("fp", "component", "code", "step", "exc", "where", "count", "recovered", "unrecovered", "first",
                   "last", "versions", "sample")


def incidents(days: float = 7, top: int = 20) -> list[dict]:
    """The failures meshpool recorded on this computer lately (incidents.py), grouped: already free of secrets,
    paths and content, and shown in the preview like the rest of the report."""
    try:
        from meshpool_harness import incidents as IN
        return [{k: g[k] for k in INCIDENT_FIELDS if k in g} for g in IN.digest(days=days)[:top]]
    except Exception:  # noqa: BLE001 - a report without them is still a report
        return []


def preview(note: str = "", step: str = "") -> dict:
    ep = endpoint()
    if not ep:
        return {"enabled": False}
    payload = build(note, step)
    pid = secrets.token_urlsafe(16)
    now = time.time()
    with _LOCK:
        for k in [k for k, (t, _p) in _PREVIEWS.items() if now - t > _KEEP_S]:
            _PREVIEWS.pop(k, None)
        while len(_PREVIEWS) >= 20:
            _PREVIEWS.pop(next(iter(_PREVIEWS)), None)
        _PREVIEWS[pid] = (now, payload)
    return {"enabled": True, "id": pid, "payload": payload, "host": urlparse(ep).hostname}


def send(pid: str) -> dict:
    ep = endpoint()
    if not ep:
        raise ValueError("Private support is not set up on this computer.")
    with _LOCK:
        item = _PREVIEWS.pop(str(pid or ""), None)
    if not item or time.time() - item[0] > _KEEP_S:
        raise ValueError("This report has expired. Open Report this again.")
    from meshpool_harness.core import http as H
    req = urllib.request.Request(ep, data=json.dumps(item[1]).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "meshpool"})
    try:
        with H.open(req, timeout=20) as r:
            r.read(10_000)
    except urllib.error.HTTPError as e:
        raise ValueError(f"The support address answered with an error ({e.code}). The report was not sent.")
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"Could not reach the support address ({type(e).__name__}). The report was not sent.")
    return {"ok": True}


def handle_get(path: str, q: dict):
    return 404, {"error": "not found"}


def handle_post(path: str, body: dict):
    body = body if isinstance(body, dict) else {}
    if path == "/api/support/status":
        return 200, {"enabled": bool(endpoint())}
    if path == "/api/support/preview":
        return 200, preview(str(body.get("note") or ""), str(body.get("step") or ""))
    if path == "/api/support/send":
        return 200, send(str(body.get("id") or ""))
    return 404, {"error": "not found"}
