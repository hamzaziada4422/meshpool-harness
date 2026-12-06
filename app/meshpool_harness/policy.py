"""Machine-wide policy: a JSON file an IT team puts on the computer to fix some settings for every user.

Where it is read from:
  macOS    /Library/Application Support/meshpool/policy.json
  Windows  %ProgramData%\\meshpool\\policy.json
  Linux    /etc/meshpool/policy.json
MESHPOOL_POLICY names another path (tests, or a pilot group).

A missing file means no policy: nothing changes. A file that cannot be read, is not a JSON object, has a value of the
wrong type or an unknown max_permission_mode is logged and replaced by the safest choices: no Full access (new chats
start in Ask) and no connectors. Unknown keys are logged and ignored, so a newer policy file still works.

Policy values win over the user's settings. config.read() shows them in place of the saved values, config.write()
never saves a locked key, and each feature checks the policy where it decides (permission mode, model list, web
access, connectors, update channel, crash reports, support reports). docs/setup/it-deployment.md lists every key.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
from pathlib import Path

LOG = logging.getLogger("meshpool.policy")

# policy name -> the access mode name the code uses (config.MODE_ALIASES)
MODES = {"ask": "ask", "accept-edits": "edits", "full": "auto"}
_RANK = {"ask": 0, "edits": 1, "auto": 2}
CHANNELS = ("stable", "beta", "off")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}$")      # a model id or a profile name

# key -> the setting it fixes in meshpool.config (None: enforced where the feature decides, not a setting)
SETTING = {"base_url": "MESHPOOL_BASE_URL", "web_access": "MH_INTERNET", "crash_reports": "MH_CRASH_REPORTS",
           "support_endpoint": "MH_SUPPORT_ENDPOINT", "profile": "MH_PROFILE",
           "allowed_models": None, "max_permission_mode": None, "connectors_enabled": None, "update_channel": None}
KEYS = tuple(SETTING)
# what an invalid file turns into: fail closed
SAFE = {"max_permission_mode": "ask", "connectors_enabled": False}


def default_path() -> Path:
    if sys.platform == "darwin":
        return Path("/Library/Application Support/meshpool/policy.json")
    if os.name == "nt":
        return Path(os.environ.get("ProgramData") or os.environ.get("PROGRAMDATA") or r"C:\ProgramData") \
            / "meshpool" / "policy.json"
    return Path("/etc/meshpool/policy.json")


def path() -> Path:
    p = os.environ.get("MESHPOOL_POLICY", "").strip()
    return Path(p).expanduser() if p else default_path()


class Policy:
    def __init__(self, values: dict | None = None, invalid: bool = False, error: str = "", source: str = ""):
        self.values = dict(values or {})
        self.invalid = invalid
        self.error = error
        self.source = source

    @property
    def active(self) -> bool:
        return bool(self.values) or self.invalid

    def get(self, key: str, default=None):
        return self.values.get(key, default)


def _url(v, https_only: bool) -> bool:
    from urllib.parse import urlparse
    if not isinstance(v, str) or not v.strip() or re.search(r"\s", v.strip()):
        return False
    try:
        u = urlparse(v.strip())
    except ValueError:
        return False
    return bool(u.hostname) and (u.scheme == "https" or (not https_only and u.scheme == "http"))


def validate(doc) -> tuple[dict, list[str]]:
    """(the values to apply, problems). Any problem makes the whole file invalid; unknown keys are only logged."""
    if not isinstance(doc, dict):
        return {}, ["the file must hold a JSON object"]
    out, bad = {}, []
    for k, v in doc.items():
        if k not in SETTING:
            LOG.warning("meshpool policy: unknown key %r ignored", k)
            continue
        if k == "base_url":
            ok = _url(v, https_only=False)
            v = v.strip().rstrip("/") if ok else v
        elif k == "support_endpoint":
            ok = _url(v, https_only=True)
            v = v.strip() if ok else v
        elif k == "allowed_models":
            ok = isinstance(v, list) and bool(v) and all(isinstance(x, str) and _NAME.match(x.strip()) for x in v)
            v = [x.strip() for x in v] if ok else v
        elif k == "max_permission_mode":
            ok = isinstance(v, str) and v.strip().lower() in MODES
            v = v.strip().lower() if ok else v
        elif k == "update_channel":
            ok = isinstance(v, str) and v.strip().lower() in CHANNELS
            v = v.strip().lower() if ok else v
        elif k == "profile":
            ok = isinstance(v, str) and bool(_NAME.match(v.strip()))
            v = v.strip() if ok else v
        else:                                        # connectors_enabled, web_access, crash_reports
            ok = isinstance(v, bool)
        if ok:
            out[k] = v
        else:
            bad.append(f"{k} has a value that is not allowed")
    return out, bad


_LOCK = threading.Lock()
_CACHE: dict = {"stamp": None, "policy": Policy()}


def _stamp(p: Path):
    try:
        st = p.stat()
    except FileNotFoundError:
        return (str(p), None)
    except OSError as e:                             # there but unreadable: fail closed
        return (str(p), "error", type(e).__name__)
    return (str(p), st.st_mtime_ns, st.st_size)


def load(p: Path | None = None) -> Policy:
    """Parse the policy file now (no cache)."""
    p = Path(p) if p else path()
    try:
        raw = p.read_bytes()
    except FileNotFoundError:
        return Policy()
    except OSError as e:
        LOG.error("meshpool policy: %s cannot be read (%s); using the safest choices", p, type(e).__name__)
        return Policy(SAFE, invalid=True, error=f"cannot be read: {type(e).__name__}", source=str(p))
    try:
        doc = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as e:
        LOG.error("meshpool policy: %s is not valid JSON (%s); using the safest choices", p, e)
        return Policy(SAFE, invalid=True, error="not valid JSON", source=str(p))
    vals, bad = validate(doc)
    if bad:
        LOG.error("meshpool policy: %s is not valid (%s); using the safest choices", p, "; ".join(bad))
        return Policy(SAFE, invalid=True, error="; ".join(bad), source=str(p))
    return Policy(vals, source=str(p))


def current() -> Policy:
    """The policy in force, read again only when the file changes (one stat per call)."""
    p = path()
    st = _stamp(p)
    with _LOCK:
        if _CACHE["stamp"] == st:
            return _CACHE["policy"]
    pol = load(p) if st[1] is not None else Policy()
    with _LOCK:
        _CACHE.update(stamp=st, policy=pol)
    return pol


def reload() -> Policy:
    with _LOCK:
        _CACHE["stamp"] = None
    return current()


def get(key: str, default=None):
    try:
        return current().get(key, default)
    except Exception:  # noqa: BLE001 - a policy problem must never stop the app; the safest choice stands
        return SAFE.get(key, default)


# ---------- what the rest of the app asks ---------------------------------------------------------------------------

def _flag(v: bool) -> str:
    return "1" if v else "0"


def overrides() -> dict:
    """Settings (meshpool.config names) the policy fixes, as the strings the settings file would hold."""
    pol = current()
    out = {}
    for k, name in SETTING.items():
        if name and k in pol.values:
            v = pol.values[k]
            out[name] = _flag(v) if isinstance(v, bool) else str(v)
    if max_mode() == "ask":                            # only one choice left: the setting itself is fixed
        out["MH_AGENT_PERMISSIONS"] = "ask"
    return out


def locked() -> set:
    """The settings a user cannot change while this policy is in force."""
    return set(overrides())


def max_mode() -> str | None:
    """The most an agent may do without asking (ask, edits or auto), or None for no limit."""
    v = get("max_permission_mode")
    return MODES.get(v) if v else None


def clamp_mode(mode):
    """An access mode (ask, edits, auto) no higher than the policy allows. Anything else is returned as it is."""
    top = max_mode()
    if top and mode in _RANK and _RANK[mode] > _RANK[top]:
        return top
    return mode


def model_allowed(model: str) -> bool:
    allow = get("allowed_models")
    if not allow:
        return True
    m = str(model or "").strip()
    bare = m.split(":", 1)[1] if ":" in m and m.split(":", 1)[0] in ("chatgpt", "key") else m
    return m in allow or bare in allow


def first_model() -> str:
    allow = get("allowed_models") or []
    return allow[0] if allow else ""


def connectors_allowed() -> bool:
    return get("connectors_enabled") is not False


def web_off() -> bool:
    return get("web_access") is False


def update_channel() -> str:
    return get("update_channel") or ""


def describe() -> dict:
    """What the Settings page needs: whether a policy is in force, which settings it locks, and its limits."""
    pol = current()
    return {"active": pol.active, "invalid": pol.invalid, "locked": sorted(locked()),
            "max_mode": max_mode(), "allowed_models": list(pol.get("allowed_models") or []),
            "connectors": connectors_allowed(), "update_channel": update_channel(),
            "label": "Set by your organization"}
