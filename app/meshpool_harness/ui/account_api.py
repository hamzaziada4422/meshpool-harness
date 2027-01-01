"""What the regrouped Settings pages need beyond the old ones: the profile, capability switches, key spend and usage
by day, where the data lives (export, clear). server.py exposes them under /api/profile, /api/capabilities,
/api/spend, /api/data."""
from __future__ import annotations

import io
import ipaddress
import json
import math
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import Future
from datetime import date
from pathlib import Path

from meshpool_harness import assistant as AS
from meshpool_harness import config as C
from meshpool_harness import fsio


def swallowed(exc, where, *, key=""):      # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where, key=key)


BILLING_URL = "https://meshpool.ai/auth/signin"    # where keys, billing and accounts are managed (never the chat site)

# ---------- profile ----------------------------------------------------------------------------------------------------
PROFILE_KEYS = ("name", "address", "language", "plan_first")


def _pfile() -> Path:
    return AS._dir() / "profile.json"


def profile() -> dict:
    try:
        d = json.loads(AS._read(_pfile()) or "{}")
    except ValueError:
        d = {}
    return {"name": str(d.get("name", ""))[:80], "address": str(d.get("address", ""))[:80],
            "language": str(d.get("language", ""))[:40], "plan_first": bool(d.get("plan_first", False))}


def save_profile(**kw) -> dict:
    d = profile()
    for k in ("name", "address", "language"):
        if kw.get(k) is not None:
            d[k] = " ".join(str(kw[k]).split())[:80]
    if kw.get("plan_first") is not None:
        d["plan_first"] = bool(kw["plan_first"])
    with AS._memory_lock():
        AS._write(_pfile(), json.dumps(d))
    return d


def profile_note() -> str:
    """One line for a chat's first message: who the user is and the language to answer in."""
    p = profile()
    bits = []
    if p["name"]:
        bits.append(f"The user's name is {p['name']}" + (f"; address them as {p['address']}" if p["address"] else "") + ".")
    elif p["address"]:
        bits.append(f"Address the user as {p['address']}.")
    if p["language"]:
        bits.append(f"Reply in {p['language']} unless the user writes in another language.")
    return " ".join(bits)


# ---------- capabilities --------------------------------------------------------------------------------------------------
# id, name, what it does, where the switch lives. "server" ones turn a built-in tool server on or off in mcp.json.
CAPS = [
    {"id": "internet", "name": "Use the internet", "desc": "Off: meshpool never searches the web, opens web pages or uses online apps. Your model still runs on meshpool.ai.", "kind": "env", "env": "MH_INTERNET"},
    {"id": "memory", "name": "Memory", "desc": "Remember lasting facts and preferences between chats.", "kind": "memory"},
    {"id": "web", "name": "Web search", "desc": "Search the web, read pages and research across sources.", "kind": "server", "server": "meshpool-web"},
    {"id": "browser", "name": "Browser use", "desc": "Open pages, click, type and fill in forms for you.", "kind": "server", "server": "browser"},
    {"id": "subtasks", "name": "Sub-tasks", "desc": "Split big jobs into parts that run at the same time.", "kind": "env", "env": "MH_SUBAGENTS"},
    {"id": "look", "name": "Look at web pages it makes", "desc": "Before it says a web page, document or chart is done, meshpool opens it, checks it against your request and fixes what is wrong.", "kind": "env", "env": "MH_LOOK_REVIEW"},
    {"id": "grader", "name": "Independent check on big tasks", "desc": "A separate reviewer checks big jobs before meshpool tells you they are done.", "kind": "env", "env": "MH_GRADER"},
    {"id": "scan_vision", "name": "Double-check scanned pages with your model", "desc": "Scanned pages are sent to your model to be read. This uses more credit and gives better numbers.", "kind": "env", "env": "MH_SCAN_VISION"},
    {"id": "tips", "name": "Show tips", "desc": "Now and then meshpool suggests a feature you may not know. Off hides every tip, in the app and in the terminal.", "kind": "env", "env": "MH_TIPS"},
    {"id": "plan_first", "name": "Plan first", "desc": "New chats start with a plan and wait for your OK.", "kind": "profile", "advanced": True},
    {"id": "computer", "name": "Computer use", "desc": "Let meshpool see your screen and use the mouse and keyboard.", "kind": "server", "server": "computer-use", "advanced": True},
]


def _server_on(name: str) -> bool | None:
    from meshpool_harness.agent import mcp as M
    try:
        s = M.load_config().get(name)
    except (OSError, ValueError):
        return None
    return None if not isinstance(s, dict) else not s.get("disabled")


def capabilities() -> list[dict]:
    out = []
    for c in CAPS:
        k = c["kind"]
        if k == "memory":
            on = AS.settings()["memory_on"]
        elif k == "server":
            on = _server_on(c["server"])
        elif k == "env":
            on = (C.read().get(c["env"]) or os.environ.get(c["env"], "1")) != "0"
        else:
            on = profile()["plan_first"]
        row = {"id": c["id"], "name": c["name"], "desc": c["desc"], "on": on, "advanced": bool(c.get("advanced")),
               "available": on is not None}
        if c["id"] == "browser":
            row["browser_use"] = browser_use()              # which browser: Meshpool's, the installed one, or attached
        if c["id"] == "computer":
            row["computer_status"] = computer_status()      # what is missing (macOS permissions, Windows lock, Linux)
        if c["id"] == "scan_vision":
            note = scan_note()
            if note:
                row["note"] = note
        why = unavailable_reason(c["id"], row)
        if why:                                             # not a switch that looks usable and then fails in a chat
            row.update(available=False, on=False, reason=why)
        if _locked(c):                                      # a machine-wide policy fixes it (policy.py)
            row["locked"] = True
        out.append(row)
    return out


def _locked(c: dict) -> bool:
    from meshpool_harness import policy as POL
    if c["kind"] == "env" and c.get("env") in POL.locked():
        return True
    return c["id"] == "internet" and POL.web_off()


def scan_note() -> str:
    """One plain line under the scanned-pages switch about what this computer can do on its own."""
    try:
        from meshpool_harness import ocr
        local = ocr.available()
    except Exception:  # noqa: BLE001
        local = False
    if not local:
        return "This copy of meshpool cannot read scanned pages on this computer by itself, so your model reads them. Turning this off means scanned pages are not read."
    return ""


def unavailable_reason(cid: str, row: dict | None = None) -> str:
    """Why this capability cannot work on this computer at all ("" when it can, or only needs setting up)."""
    if cid == "computer":
        st = (row or {}).get("computer_status") or computer_status()
        if not st.get("supported"):
            return st.get("summary") or "Computer use is not supported on this computer."
    if cid == "browser":
        import importlib.util
        if importlib.util.find_spec("playwright") is None:
            return ("Browser use is missing from this copy of meshpool. Download and install the latest meshpool "
                    "from meshpool.ai to turn it on.")
        bu = (row or {}).get("browser_use") or browser_use()
        cur = next((m for m in bu.get("modes") or [] if m["id"] == bu.get("mode")), None)
        if cur is not None and not cur.get("available"):
            return f"The chosen browser is not available: {cur.get('detail') or cur.get('name')}. Pick another under Browser for browser use."
    return ""


def browser_use() -> dict:
    """{mode, modes[{id, name, desc, available, detail}], cdp_url, installed[...]}: the "Which browser" setting."""
    from meshpool_harness import browser_use as BU
    return BU.describe()


def set_browser_use(mode: str, cdp_url: str | None = None, app: str | None = None, show_window: bool | None = None) -> dict:
    """Save which browser browser use drives (meshpool, installed, attach), the debugging address for attach and, for
    installed, which of chrome, edge, brave (empty: the first found). New chats use it."""
    from meshpool_harness import browser_use as BU
    vals = {"MH_BROWSER_USE": str(mode or "meshpool").strip().lower()}
    if cdp_url is not None:
        vals["MH_BROWSER_CDP_URL"] = str(cdp_url).strip()
    if app is not None:
        vals["MH_BROWSER_APP"] = str(app).strip().lower()
    if show_window is not None:                    # off (the default, saved as empty): hidden, shown in the app. On: 0, its own window.
        vals["MH_BROWSER_HEADLESS"] = "0" if show_window else ""
    BU.validate(vals)
    C.write(vals)
    for k, v in vals.items():
        os.environ[k] = v
    return browser_use()


def computer_status() -> dict:
    from meshpool_harness.agent import computer_mcp_server as CU
    return CU.computer_status()


def set_capability(cid: str, on: bool) -> list[dict]:
    c = next((x for x in CAPS if x["id"] == cid), None)
    if not c:
        raise ValueError("Unknown feature.")
    if _locked(c):
        raise ValueError("This is set by your organization.")
    k = c["kind"]
    if k == "memory":
        AS.save_settings(memory_on=on)
    elif k == "server":
        from meshpool_harness.agent import mcp as M
        if _server_on(c["server"]) is None:
            raise ValueError(f"{c['name']} isn't set up on this computer.")
        why = unavailable_reason(c["id"]) if on else ""
        if why:
            raise ValueError(why)

        def toggle(servers):
            s = servers[c["server"]]
            s.pop("disabled", None) if on else s.__setitem__("disabled", True)
        M.edit_config(toggle, create=False)
    elif k == "env":
        C.write({c["env"]: "1" if on else "0"})
        C.load_into_env(override=True)
    else:
        save_profile(plan_first=on)
    return capabilities()


# ---------- spend ---------------------------------------------------------------------------------------------------------
_SPEND = {"t": 0.0, "v": None}       # the last answer, and "kept": {account: (when, answer)} of the last minute


def _quota_amount(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        amount = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return amount if math.isfinite(amount) else None


def _own_service(base: str) -> bool:
    """True for meshpool's own service, and for a gateway on this computer."""
    from meshpool_harness import providers as PV
    from meshpool_harness.core.http import _is_loopback
    host = PV.host(base).rstrip(".")
    return host == "meshpool.ai" or host.endswith(".meshpool.ai") or _is_loopback(host)


def _beside(base: str, path: str, query: str = "") -> str:
    """The address of a page of the service: behind the path of `base`, with a query that `base` has already."""
    from urllib.parse import urlsplit, urlunsplit
    u = urlsplit(base)
    return urlunsplit((u.scheme, u.netloc, u.path.rstrip("/") + path, "&".join(q for q in (u.query, query) if q), ""))


def _read_quota(base: str, key: str) -> dict | None:
    """What is spent and left, from the service's free read. None when it gives no figure: key_spend goes on without."""
    from meshpool_harness.core import endpoint as EP
    if not _own_service(base):
        return None
    try:
        req = urllib.request.Request(_beside(base, "/usage/quota"),
                                     headers={"Authorization": "Bearer " + key, "Accept": "application/json", "User-Agent": "Meshpool"})
        with EP.urlopen(req, timeout=2) as resp:           # beside the reads below, so a slow one costs little
            data = json.loads(resp.read(200_000).decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001 - the key page and probe are still available
        swallowed(exc, "ui.account_api.key_spend", key=key)
        return None
    if not isinstance(data, dict) or data.get("object") != "meshpool.quota":
        return None

    def figures(spent: str, budget: str) -> tuple[float | None, float | None]:
        most = _quota_amount(data.get(budget))
        return _quota_amount(data.get(spent)), None if most is None or most < 0 else most      # a limit below zero is none

    seat = figures("seat_month_to_date_usd", "seat_monthly_budget_usd")
    company = figures("month_to_date_usd", "monthly_budget_usd")
    prepaid = str(data.get("billing_mode")).upper() == "PREPAID"
    wallet = _quota_amount(data.get("wallet_balance_usd")) if prepaid else None      # else it limits nothing
    own = seat[0] is not None or (company[0] is None and seat[1] is not None)
    spent, budget = seat if own else company

    models = []
    rows = data.get("model_quota")
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        model_spent, model_budget = _quota_amount(row.get("spend_usd")), _quota_amount(row.get("budget_usd"))
        if model_spent is not None and model_budget is not None and model_budget >= 0:
            label = str(row.get("label") or row.get("alias") or "").replace(key, "***")
            models.append({"label": label, "spent": model_spent, "budget": model_budget})
    if spent is None and wallet is None:                 # a budget or a model alone does not say what is left: the key page can
        return None

    res = {"available": True, "spent": spent, "budget": budget, "source": "quota"}
    if spent is not None:
        res["own"] = own
    if models:
        res["models"] = models
    remaining = {name: limit - used for name, (used, limit) in (("company", company), ("person", seat))
                 if used is not None and limit is not None and math.isfinite(limit - used)}
    if wallet is not None:
        remaining["credit"] = wallet
    # Every limit must be known: one whose spend is not known can be the lower one, however high it is.
    if remaining and (wallet is not None or not prepaid) and all(limit is None or used is not None for used, limit in (seat, company)):
        res["left"] = max(0.0, min(remaining.values()))
    if not remaining and not prepaid and seat[1] is None and company[1] is None:      # no limit said: the key page may know one
        try:
            used, most = _key_info(base, key)
            if used is not None and most is not None and math.isfinite(most - used) and most >= 0:
                res["left"] = remaining["credit"] = max(0.0, most - used)
        except Exception as exc:  # noqa: BLE001 - what is spent is known without it
            swallowed(exc, "ui.account_api.key_spend", key=key)
    for name in ("company", "credit", "person"):
        if name in remaining and remaining[name] <= 0:
            res.update(limit=name, no_credit=True)
            break
    return res


# The days the account was billed for, kept a minute for one address and key. _DAILY holds a read that is still running
# as well, so a slow service is asked once at a time.
_DAILY: dict[tuple[str, str], tuple[float, Future[list[dict]]]] = {}
_DAILY_LOCK = threading.Lock()


def _read_billed_days(base: str, key: str) -> list[dict]:
    """[{day, cost}] of the newest 7 days (UTC) with a cost, for every device; [] when the service does not say."""
    from meshpool_harness.core import endpoint as EP
    end = int(time.time())
    try:
        request = urllib.request.Request(_beside(base, "/usage/daily", f"start_time={(end // 86400 - 91) * 86400}&end_time={end}"),
                                         headers={"Authorization": "Bearer " + key, "Accept": "application/json",
                                                  "User-Agent": "Meshpool"})
        with EP.urlopen(request, timeout=10) as response:
            reply = json.loads(response.read(1_000_000))
        if not isinstance(reply, dict) or reply.get("object") != "list" or not isinstance(reply.get("data"), list):
            return []
        rows = []
        for row in reply["data"]:
            if not isinstance(row, dict) or not row.get("date"):
                continue
            day, cost = row["date"], _quota_amount(row.get("cost_usd"))
            try:
                if date.fromisoformat(day).isoformat() != day:
                    continue                            # no day as the service writes it: the other days count
            except (TypeError, ValueError):
                continue
            if cost is None:
                return []
            if cost > 0:
                rows.append({"day": day, "cost": cost})
        return sorted(rows, key=lambda row: row["day"], reverse=True)[:7]
    except Exception as exc:  # noqa: BLE001 - the daily figures are optional
        swallowed(exc, "ui.account_api.billed_days", key=key)
        return []


def start_billed_days(pair: tuple[str, str] | None = None) -> Future[list[dict]] | None:
    """The billed days, read in the background: the running or kept read for this address and key, else a new one.
    None when there is nobody to ask, or another account's read is still running."""
    from meshpool_harness.core.usage import key_id
    base, key = pair or _pair() or ("", "")
    if not key or not _own_service(base):
        return None
    identity = (_address(base), key_id(key))
    with _DAILY_LOCK:
        now = time.monotonic()
        for old in [k for k, (until, _) in _DAILY.items() if until <= now]:
            del _DAILY[old]
        if identity in _DAILY:
            return _DAILY[identity][1]
        if any(not read.done() for _, read in _DAILY.values()):
            return None
        future: Future[list[dict]] = Future()

        def read():
            rows = _read_billed_days(base, key)
            with _DAILY_LOCK:
                _DAILY[identity] = (time.monotonic() + 60, future)
                future.set_result(rows)

        _DAILY[identity] = (math.inf, future)
        try:
            threading.Thread(target=read, daemon=True).start()
        except RuntimeError:
            del _DAILY[identity]
            return None
        return future


def _key_info(base: str, key: str) -> tuple[float | None, float | None]:
    """(spent, limit) in USD from the gateway's key-info page (LiteLLM: GET /key/info next to /v1), None where it does
    not say. The page may not exist (404): then this raises and the caller asks another way."""
    from urllib.parse import urlsplit, urlunsplit
    from meshpool_harness.core import endpoint as EP
    u = urlsplit(base)
    root = urlunsplit((u.scheme, u.netloc, "", "", ""))
    r = urllib.request.Request(root + "/key/info", headers={"Authorization": "Bearer " + key, "Accept": "application/json",
                                                           "User-Agent": "Meshpool"})
    with EP.urlopen(r, timeout=15) as resp:
        data = json.loads(resp.read(200_000).decode("utf-8", "replace") or "{}")
    info = data.get("info") if isinstance(data, dict) and isinstance(data.get("info"), dict) else data
    if not isinstance(info, dict):
        return None, None

    def num(v):
        try:
            return None if v in (None, "", "None") or isinstance(v, bool) else float(v)
        except (TypeError, ValueError):
            return None
    return num(info.get("spend")), num(info.get("max_budget"))


_SPEND_LOCKS: dict[tuple[str, str], threading.Lock] = {}      # two pages at once: the second takes the first one's answer


def _address(base: str) -> str:
    """One name for one address: https://host/v1 and https://HOST:443/v1/ are the same place."""
    from urllib.parse import urlsplit
    try:
        u = urlsplit(base)
        port = "" if u.port in (None, {"https": 443, "http": 80}.get(u.scheme)) else f":{u.port}"
        host = str(ipaddress.ip_address(u.hostname)) if ":" in (u.hostname or "") else u.hostname
        return f"{u.scheme}://{host}{port}{u.path.rstrip('/')}" + (f"?{u.query}" if u.query else "")
    except ValueError:
        return base


def _pair() -> tuple[str, str] | None:
    """(address, key) now, None when they cannot be read. Read once for everything one page shows together."""
    from meshpool_harness import providers as PV
    try:
        return PV.endpoint_pair()[:2]
    except Exception as _e:  # noqa: BLE001 - the page says "not available"; never an error for this
        swallowed(_e, "ui.account_api.key_spend")
        return None


def key_spend(force: bool = False, pair: tuple[str, str] | None = None) -> dict:
    """What the Meshpool key has spent and its limit: from the service's free read (which also says what is left and
    which limit is used up), else from the gateway's key-info page when it has one, else from the headers the model
    service adds to any reply (a one-token call). An answer is kept for a minute for its account, also after a switch
    and back. {available: False} when the service does not say; "no_credit": True when the account has no credit left
    (a spent limit, or the one-token call was refused for it). The key is never returned."""
    from meshpool_harness.core.usage import key_id
    res = {"available": False, "spent": None, "budget": None}
    base, key = pair or _pair() or ("", "")
    account = (_address(base), key_id(key))
    with _SPEND_LOCKS.setdefault(account, threading.Lock()):
        kept, now = _SPEND.setdefault("kept", {}), time.time()
        if _SPEND["v"] is None:
            kept.clear()
        for old, answer in list(kept.items()):
            if now - answer[0] >= 60 and kept.get(old) is answer:      # another page may just have put a new one there
                kept.pop(old, None)
        if account in kept and not force:
            return kept[account][1]
        quota = _read_quota(base, key) if key else None
        if quota is not None:
            res = quota
        elif key:
            if not _key_page_or_probe(res, key, base):
                return res                       # left half way: asked again at the next look
        if res["budget"] is not None and res["spent"] is not None and res["spent"] >= res["budget"]:
            res["no_credit"] = True                # nothing of the limit is left
        kept[account] = (time.time(), res)       # also when the paid call failed half way: it was paid as well
        _SPEND.update(t=time.time(), v=res)
    return res


def _key_page_or_probe(res: dict, key: str, base: str) -> bool:
    """Fill `res` from the key page, else from the headers of a one-token call, which is paid. False when that call was
    left out: the free page did not answer in time, or the person has changed the account."""
    try:
        try:                                       # a gateway without the page (404, a redirect) is not an error
            sp, mx = _key_info(base, key)
            if sp is not None:
                res.update(available=True, spent=round(sp, 4))
                if mx is not None:
                    res["budget"] = round(mx, 2)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.account_api.key_spend", key=key)
            if isinstance(_e, OSError) and not isinstance(_e, urllib.error.HTTPError):
                return False                           # no answer at all says nothing about the page: no paid call for that
        if not res["available"]:
            if _pair() not in (None, (base, key)):                       # not paid for an account the person has left
                return False
            _probe_spend(res, key, base)
    except Exception as _e:  # noqa: BLE001 - the page says "not available"; never an error for this
        swallowed(_e, "ui.account_api.key_spend", key=key)
    return True


def _probe_spend(res: dict, key: str, base: str) -> None:
    from meshpool_harness import providers as PV
    from meshpool_harness.core import endpoint as EP
    from meshpool_harness.providers import DEFAULT_MODEL as _DM
    model = C.read().get("MH_MODEL") or os.environ.get("MH_MODEL") or _DM
    url, out, hdrs = EP.chat_request(base, key, {"model": PV.split(model)[1], "max_tokens": 1,
                                                 "messages": [{"role": "user", "content": "1"}]})
    r = urllib.request.Request(url, data=json.dumps(out).encode(), headers=hdrs)
    try:
        with EP.urlopen(r, timeout=20) as resp:
            sp, mx = resp.headers.get("x-litellm-key-spend"), resp.headers.get("x-litellm-key-max-budget")
            if sp not in (None, ""):
                res.update(available=True, spent=round(float(sp), 4))
            if mx not in (None, "", "None"):
                res["budget"] = round(float(mx), 2)
    except urllib.error.HTTPError as e:
        try:
            from meshpool_harness.core import errtext as ET
            said = ET.said(e.read(50_000).decode("utf-8", "replace"), key)
            if e.code == 402 or (e.code == 429 and re.search(
                    r"budget (?:has been )?exceeded|budget_exceeded|out of credit|insufficient[_ ](?:credits?|balance|funds)",
                    said, re.I)):
                res["no_credit"] = True
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.account_api._probe_spend", key=key)


def usage_by_day(days: int = 30) -> list[dict]:
    """Tokens and cost per day from the call ledger (by the day of each call). Days before the first ledger record
    come from the saved chats (a chat counts on the day it was last used) and have no cost."""
    from meshpool_harness.agent.core import SESSIONS
    from meshpool_harness.core import usage as U
    U.flush()
    recs = list(U.read_records())
    first = min((float(r.get("ts") or 0) for r in recs), default=0.0)
    buckets: dict[str, dict] = {}
    key_cost = U.key_cost_by_day(recs)                 # N3: what the key itself was charged that day, where it said
    for day, b in U.summarize(recs)["by_day"].items():
        buckets[day] = {"day": day, "in": b["in"], "out": b["out"], "calls": b["calls"], "cost": round(b["cost"], 6),
                        "unpriced_calls": b["unpriced_calls"], "saved": round(b.get("saved", 0.0), 6), "list_calls": b.get("list_calls", 0),
                        "key_cost": key_cost.get(day)}
    first_day = time.strftime("%Y-%m-%d", time.localtime(first)) if first else ""
    for p in SESSIONS.glob("*/session.json") if SESSIONS.exists() else []:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        u = d.get("usage") or {}
        day = time.strftime("%Y-%m-%d", time.localtime(d.get("updated", 0) or 0))
        if first_day and day >= first_day:
            continue
        b = buckets.setdefault(day, {"day": day, "in": 0, "out": 0, "calls": 0, "cost": 0.0, "unpriced_calls": 0})
        b["in"] += int(u.get("in") or 0)
        b["out"] += int(u.get("out") or 0)
        b["calls"] += int(u.get("calls") or 0)
        b["unpriced_calls"] += int(u.get("calls") or 0)
    return sorted(buckets.values(), key=lambda r: r["day"], reverse=True)[:days]


def today_spend(now: float | None = None, records: list[dict] | None = None) -> dict:
    """What today's model calls on this computer cost, from the call ledger (local day): {day, cost, calls,
    unpriced_calls}. The running total under the message box (U-C3). Only known prices are added: a call without a
    price counts in unpriced_calls, never as $0. No network call. Settings, Usage shows the same numbers (`records`:
    the ledger rows it has read already), so the two never disagree."""
    from meshpool_harness.core import usage as U
    now = time.time() if now is None else now
    lt = time.localtime(now)
    start = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
    U.flush()

    def ours(r):
        try:
            return start <= float(r.get("ts") or 0) <= now + 60
        except (TypeError, ValueError):
            return False
    t = U.summarize(r for r in (U.read_records(since=start) if records is None else records) if ours(r))
    return {"day": time.strftime("%Y-%m-%d", lt), "cost": round(t["cost"], 6), "calls": t["calls"],
            "unpriced_calls": t["unpriced_calls"], "failed_calls": t.get("failed_calls", 0)}


# ---------- data ----------------------------------------------------------------------------------------------------------
def data_info() -> dict:
    """The data folder, its history size, and the counts the sidebar shows: "chats" are the Chats list and "code" the
    Code sessions (an imported Claude Code session is one), so Settings never says "2 chats" next to a list of one.
    "total" is everything "Delete all chats" removes."""
    from meshpool_harness.agent.core import SESSIONS
    from meshpool_harness.ui import agent_api as A
    from meshpool_harness.ui.hub import is_code_session
    size = 0
    for p in SESSIONS.glob("*/session.json") if SESSIONS.exists() else []:
        if p.parent.name.startswith("sub-"):
            continue
        try:
            size += p.stat().st_size
        except OSError:
            pass
    rows = A.listing()
    code = sum(1 for r in rows if is_code_session(r))
    from meshpool_harness import offline as OFF
    from meshpool_harness import providers as PV
    from meshpool_harness.core import modelcaps as MC
    model = PV.configured_model()
    web_on = False
    try:
        web_on = not OFF.global_off() and bool(_server_on("meshpool-web"))
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "ui.account_api.data_info")
    return {"model": model, "model_line": MC.maker_line(model), "web_search_on": web_on, "internet_off": OFF.global_off(),
            "folder": str(C.home()), "chats": len(rows) - code, "code": code, "total": len(rows), "bytes": size,
            "keep_days": _int_setting("MH_KEEP_DAYS"), "checkpoint_max_mb": _int_setting("MH_CHECKPOINT_MAX_MB"),
            "keeper": _keeper_status()}


# A chat's folder holds more than session.json: the newest messages (session.journal) and what was said before a long
# chat was shortened (transcript.jsonl; transcript.json in old chats). The journal is read first: a save folds it into
# session.json and removes it. Pictures and step files stay out.
CHAT_FILES = ("session.journal", "session.json", "transcript.jsonl", "transcript.json", "meta.json")


def _as_told(raw: bytes) -> bytes:
    """A chat's transcript.jsonl without the messages that the person took back before they were read."""
    if b'"unsteer"' not in raw:
        return raw
    keep: list = []
    for line in raw.splitlines(keepends=True):
        try:
            e = json.loads(line)
        except ValueError:                               # a save on its way
            e = {}
        e = e if isinstance(e, dict) else {}
        if e.get("type") == "unsteer":
            at = next((i for i in range(len(keep) - 1, -1, -1) if keep[i][1].get("steer") and keep[i][1].get("text") == e.get("text")), None)
            if at is not None:
                del keep[at]
        else:
            keep.append((line, e))
    return b"".join(line for line, _ in keep)


def export_zip() -> bytes:
    """Every chat's history, the memory files and the scheduled tasks, as a zip the user can keep."""
    from meshpool_harness.agent.core import SESSIONS
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
        def put(f: Path, name: str) -> None:
            try:
                if f.is_file():
                    raw = f.read_bytes()
                    z.writestr(zipfile.ZipInfo.from_file(f, name, strict_timestamps=False),
                               _as_told(raw) if f.name == "transcript.jsonl" else raw, zipfile.ZIP_DEFLATED)
            except FileNotFoundError:                    # a chat deleted, or its journal folded in, while this runs
                pass
        for d in sorted(SESSIONS.iterdir()) if SESSIONS.exists() else []:
            if not d.name.startswith("sub-") and any((d / n).is_file() for n in CHAT_FILES[1:4]):
                for n in CHAT_FILES:
                    put(d / n, f"chats/{d.name}/{n}")
        for name in ("memory/memory.md", "memory/instructions.md", "memory/profile.json", "schedules.json"):
            put(C.home() / name, name)
        proot = C.home() / "projects"
        if proot.is_dir():
            for f in proot.rglob("*"):
                if "knowledge" not in f.relative_to(proot).parts:
                    put(f, "projects/" + str(f.relative_to(proot)))
    return buf.getvalue()


# ---------- storage: what each part takes, and freeing space (P2) -------------------------------------------------------
# Nothing here deletes on its own: every action runs because the user confirmed it in Settings, Your data, or set a
# limit there (Keep chat files for N days, Undo history limit), which also asked first. The one exception is
# storage_keeper.py (0.0.43): temp files no longer used, and the storage limit (15 GB by default), which never deletes
# outputs, chats or attachments.
WINDOW_CACHE_DIRS = {"Cache", "Code Cache", "GPUCache", "DawnCache", "DawnGraphiteCache", "DawnWebGPUCache",
                     "GrShaderCache", "GraphiteDawnCache", "ShaderCache", "CacheStorage", "ScriptCache", "Crashpad"}


def _du(p: Path) -> int:
    """Bytes under p, links not followed; unreadable parts count as 0."""
    total = 0
    try:
        if p.is_symlink():
            return 0
        if p.is_file():
            return p.stat().st_size
    except OSError:
        return 0
    for dirpath, dirnames, filenames in os.walk(p, onerror=lambda e: None):
        for f in filenames:
            try:
                fp = os.path.join(dirpath, f)
                if not os.path.islink(fp):
                    total += os.stat(fp).st_size
            except OSError:
                pass
    return total


def _checkpoints_root() -> Path:
    return C.runs_dir() / "checkpoints"


def _window_profile() -> Path:
    return C.runs_dir() / "window-profile"


def _window_cache_dirs() -> list[Path]:
    root = _window_profile()
    out = []
    if root.is_dir():
        for dirpath, dirnames, _ in os.walk(root, onerror=lambda e: None):
            for d in list(dirnames):
                if d in WINDOW_CACHE_DIRS:
                    out.append(Path(dirpath) / d)
                    dirnames.remove(d)              # its own sub-folders are part of it
    return out


def storage() -> dict:
    """What each part of meshpool's data folder takes on disk: {folder, total, parts[{id, name, desc, bytes, free}]}.
    `free` is what the matching action can delete (the window keeps its settings, only its cache goes)."""
    from meshpool_harness import project_store as PS
    from meshpool_harness.agent.core import SESSIONS
    home = C.home()
    cache = sum(_du(d) for d in _window_cache_dirs())
    parts = [
        {"id": "sessions", "name": "Chat history", "bytes": _du(SESSIONS),
         "desc": "Every chat's messages and steps. Delete chats you no longer need to free this."},
        {"id": "chat_files", "name": "Files of chats without a folder", "bytes": _du(PS.chats_root()),
         "desc": "What chats started without a folder made. Each folder goes with its chat."},
        {"id": "checkpoints", "name": "Undo history", "bytes": _du(_checkpoints_root()),
         "desc": "Saved copies of files meshpool changed, so Undo can take a change back."},
        {"id": "window", "name": "Window profile", "bytes": _du(_window_profile()), "free": cache,
         "desc": "The app window's own browser data. Only its cache can be cleared; your settings in it stay."},
    ]
    total = _du(home)
    known = sum(p["bytes"] for p in parts if _inside(home, p["id"]))
    parts.append({"id": "other", "name": "Everything else", "bytes": max(0, total - known),
                  "desc": "Settings, memory, projects, logs and engines' own data. Not cleared from here."})
    return {"folder": str(home), "total": total, "parts": parts, "keep_days": _int_setting("MH_KEEP_DAYS"),
            "checkpoint_max_mb": _int_setting("MH_CHECKPOINT_MAX_MB"), "keeper": _keeper_status()}


def _keeper_status() -> dict:
    try:
        from meshpool_harness import storage_keeper as SK
        return SK.status()
    except Exception:  # noqa: BLE001 - the page still opens
        return {}


def _inside(home: Path, pid: str) -> bool:
    from meshpool_harness import project_store as PS
    from meshpool_harness.agent.core import SESSIONS
    p = {"sessions": SESSIONS, "chat_files": PS.chats_root(), "checkpoints": _checkpoints_root(),
         "window": _window_profile()}[pid]
    try:
        p.resolve().relative_to(home.resolve())
        return True
    except (OSError, ValueError):
        return False


# ---------- a large data folder: one prompt to set how long chats are kept (audit 0.0.23, retention) --------------------
# The default keeps everything, so data folders grow (4.7 GB on one Mac, 1.9 GB of it chat history). When the folder
# passes about 2 GB (MH_SIZE_NOTICE_GB) and nothing is set to clean it, the app asks once, offering "Keep chat files
# for". The size is measured in the background at most once a day, never while a page waits for it.
SIZE_NOTICE_GB = 2.0


def _size_file() -> Path:
    return C.home() / "storage-notice.json"


def _size_state() -> dict:
    try:
        d = json.loads(_size_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _size_threshold() -> int:
    try:
        gb = float(os.environ.get("MH_SIZE_NOTICE_GB") or C.read().get("MH_SIZE_NOTICE_GB") or SIZE_NOTICE_GB)
    except (TypeError, ValueError, OSError):
        gb = SIZE_NOTICE_GB
    return int(gb * 1024 ** 3)


def measure_size(now: float | None = None, max_age: float = 86400) -> dict:
    """Measure the data folder (at most once per max_age) and remember it. Runs on a background thread."""
    now = time.time() if now is None else now
    st = _size_state()
    if now - float(st.get("t") or 0) < max_age:
        return st
    st.update(bytes=_du(C.home()), t=now)
    try:
        fsio.atomic_write_json(_size_file(), st, fsync=False)
    except OSError:
        pass
    return st


def size_notice() -> dict | None:
    """{bytes, folder} when the data folder passed the threshold, nothing cleans it yet (Keep chat files for is "keep
    everything") and the prompt was not answered before; else None. Reads only the remembered size."""
    st = _size_state()
    if st.get("seen") or _int_setting("MH_KEEP_DAYS") > 0 or _size_threshold() <= 0:
        return None
    n = int(st.get("bytes") or 0)
    return {"bytes": n, "folder": str(C.home())} if n >= _size_threshold() else None


def size_notice_seen() -> dict:
    """The prompt was answered (either way): it is not shown again."""
    st = _size_state()
    st["seen"] = time.time()
    try:
        fsio.atomic_write_json(_size_file(), st, fsync=False)
    except OSError:
        pass
    return {"ok": True}


def _int_setting(k: str) -> int:
    try:
        return max(0, int(float(os.environ.get(k) or C.read().get(k) or 0)))
    except ValueError:
        return 0


def _live_stores() -> tuple[set, set]:
    """(checkpoint stores of open chats, the shared folders they use): never cleared while a chat holds them."""
    from meshpool_harness.ui import agent_api as A
    stores, shared = set(), set()
    for sid, s in list(A.LIVE.items()):
        stores.add(str((A.SESSIONS / sid / "checkpoints").resolve()))
        cp = getattr(s, "cp", None)
        if cp is not None and getattr(cp, "shared", None):
            shared.add(str(Path(cp.shared).resolve()))
    return stores, shared


def _clear_store(d: Path, live: tuple[set, set]) -> int:
    """Delete one folder's saved copies and the Undo lists of the chats that used it. Returns the bytes freed, 0 when
    an open chat uses it (left alone). Each chat keeps its turn counter and the copies Undo itself put aside."""
    stores, shared = live
    if str(d.resolve()) in shared:
        return 0
    try:
        reg = json.loads((d / "chats.json").read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        reg = {}
    if any(str(Path(sp).resolve()) in stores for sp in reg):
        return 0
    size = _du(d)
    for sp in reg:
        for name in ("turns.json", "turns.json.bak"):
            try:
                (Path(sp) / name).unlink()
            except OSError:
                pass
    shutil.rmtree(d, ignore_errors=True)
    return size


def _stores_oldest_first() -> list[Path]:
    root = _checkpoints_root()
    if not root.is_dir():
        return []

    def last_used(d: Path) -> float:
        try:
            reg = json.loads((d / "chats.json").read_text(encoding="utf-8")) or {}
            return max([float(v.get("time") or 0) for v in reg.values() if isinstance(v, dict)] or [d.stat().st_mtime])
        except (OSError, ValueError):
            try:
                return d.stat().st_mtime
            except OSError:
                return 0.0
    return sorted((d for d in root.iterdir() if d.is_dir()), key=last_used)


def clear_checkpoints() -> int:
    """Settings, Free up space, Undo history: clears the saved copies of every folder no open chat is using."""
    live = _live_stores()
    return sum(_clear_store(d, live) for d in _stores_oldest_first())


def prune_checkpoints(limit_mb: int | None = None) -> int:
    """The Undo history limit: past it, the oldest folders' saved copies go until the total is under it. 0 or unset:
    nothing is deleted. Returns the bytes freed."""
    limit = _int_setting("MH_CHECKPOINT_MAX_MB") if limit_mb is None else max(0, int(limit_mb))
    if limit < 1:
        return 0
    total, freed, live = _du(_checkpoints_root()), 0, _live_stores()
    for d in _stores_oldest_first():
        if total - freed <= limit * 1024 * 1024:
            break
        freed += _clear_store(d, live)
    return freed


def clear_window_cache() -> int:
    """The app window's cache folders (pictures, scripts, shader caches). Its local storage and cookies stay."""
    freed = 0
    for d in _window_cache_dirs():
        n = _du(d)
        shutil.rmtree(d, ignore_errors=True)
        freed += n - (_du(d) if d.exists() else 0)
    return freed


def free_space(parts: list, days: int = 0) -> dict:
    """Run the actions the user ticked and confirmed: old_chats (with days), checkpoints, window. {freed, deleted}."""
    from meshpool_harness.ui import agent_api as A
    parts = [str(p) for p in (parts or [])]
    unknown = set(parts) - {"old_chats", "checkpoints", "window"}
    if unknown or not parts:
        raise ValueError("Choose what to delete.")
    before = storage()["total"]
    deleted = 0
    if "old_chats" in parts:
        if int(days or 0) < 1:
            raise ValueError("Choose how old a chat must be to delete it.")
        deleted = len(A.prune_old_chats(int(days)))
    if "checkpoints" in parts:
        clear_checkpoints()
    if "window" in parts:
        clear_window_cache()
    after = storage()
    return {"freed": max(0, before - after["total"]), "deleted": deleted, **after}


def set_keep_days(days: int) -> dict:
    """Keep chat files for N days (0: keep everything). Saved, and applied at once to chats already that old."""
    from meshpool_harness.ui import agent_api as A
    days = max(0, int(days or 0))
    C.write({"MH_KEEP_DAYS": str(days)})
    os.environ["MH_KEEP_DAYS"] = str(days)
    gone = A.prune_old_chats(days) if days else []
    return {"deleted": len(gone), **storage()}


def set_storage_limit(gb: float) -> dict:
    """The storage limit in GB (0: no limit; 15 by default). Saved, then one sweep runs so it applies at once."""
    from meshpool_harness import storage_keeper as SK
    gb = max(0.0, float(gb or 0))
    if 0 < gb < 1:
        raise ValueError("Choose at least 1 GB, or no limit.")
    v = str(int(gb)) if gb == int(gb) else str(gb)
    C.write({"MH_STORAGE_LIMIT_GB": v})
    os.environ["MH_STORAGE_LIMIT_GB"] = v
    return {"swept": SK.sweep(), **storage()}


def set_temp_clean(on: bool) -> dict:
    """Clean temp files on their own (MH_TEMP_CLEAN), on by default."""
    from meshpool_harness import storage_keeper as SK
    v = "1" if on else "0"
    C.write({"MH_TEMP_CLEAN": v})
    os.environ["MH_TEMP_CLEAN"] = v
    return {"swept": SK.sweep() if on else {}, **storage()}


def clean_now() -> dict:
    """Settings, Your data, Clean up now: one sweep (temp files no longer used, then the storage limit)."""
    from meshpool_harness import storage_keeper as SK
    return {"swept": SK.sweep(), **storage()}


def set_checkpoint_limit(mb: int) -> dict:
    """The Undo history limit in MB (0: no limit). Saved, and applied at once."""
    mb = max(0, int(mb or 0))
    C.write({"MH_CHECKPOINT_MAX_MB": str(mb)})
    os.environ["MH_CHECKPOINT_MAX_MB"] = str(mb)
    freed = prune_checkpoints(mb) if mb else 0
    return {"freed": freed, **storage()}


def clear_chats() -> int:
    """Delete every chat (and the private folders of chats that had no folder). Memory, projects and settings stay."""
    from meshpool_harness.ui import agent_api as A
    n = 0
    ids = [d.name for d in sorted(A.SESSIONS.iterdir()) if d.is_dir() and not d.name.startswith("sub-")
           and (d / "session.json").is_file()] if A.SESSIONS.is_dir() else []
    ties = A.chat_ties() if ids else None
    for sid in ids:
        try:
            A.thread_action(sid, {"action": "delete"})
            A._purge(sid, ties=ties)               # "Clear all chats" has its own confirmation: no Undo window
            n += 1
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "ui.account_api.clear_chats")
    return n
