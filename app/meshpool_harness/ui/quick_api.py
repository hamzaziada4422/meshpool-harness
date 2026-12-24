"""The quick window's page and the settings row ask here (quick.py).

    GET  /api/quick                      {can, reason, on, keys, taken, told, shown}
    POST /api/quick {action: "hide" | "open" | "told"}             {ok}
                    {action: "set", keys} | {action: "turn", on}   the state, with error "taken" | "bare" | "system"
                    {action: "picture"}      {name, mime, data} | {cancelled} | {need} | {error}
                    {action: "selection"}    {text} | {need} | {error}

server.py checks the launch token and origin first."""
from __future__ import annotations

import base64
import json
import sys
import time

from meshpool_harness.core.swallowed import swallowed
from meshpool_harness.ui import quick as Q
from meshpool_harness.ui import quick_system as SYS

_NONE = {"on": False, "keys": Q.KEYS, "taken": False, "told": True}


def _take(q, what: str) -> dict:
    try:
        got = getattr(q, what)()
    except SYS.Need as e:
        return {"need": e.what}
    except Exception as e:  # noqa: BLE001 - the page says it in one sentence; the details are for the log
        swallowed(e, "ui.quick_api." + what)
        return {"error": "failed"}
    if what == "selection":
        return {"text": got}
    if not got:
        return {"cancelled": True}
    return {"name": time.strftime("Screenshot %H.%M.%S.png"), "mime": "image/png", "data": base64.b64encode(got).decode()}


def handle(method: str, u, body: bytes = b""):
    q = Q.CURRENT[0]
    if method == "GET":
        return 200, q.state() if q else {"can": False, "reason": "linux" if sys.platform.startswith("linux") else "browser", **_NONE}
    try:
        b = json.loads(body or b"{}")
    except ValueError:
        b = None
    act = b.get("action") if isinstance(b, dict) else None
    if act not in ("hide", "open", "told", "set", "turn", "picture", "selection"):
        return 400, {"error": "unknown action"}
    if q is None:
        return 409, {"error": "no quick window"}
    if act in ("picture", "selection"):
        return 200, _take(q, act)
    if act == "set":
        return 200, q.set(b.get("keys"))
    if act == "turn":
        return 200, q.turn(b.get("on") is True)
    getattr(q, act)()
    return 200, {"ok": True}
