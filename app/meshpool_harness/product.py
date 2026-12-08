"""Product profiles: what the app offers, for whom. The default ("developer") is the app as it always was.

MH_PROFILE=teams (or "profile": "teams" in the machine policy file, which policy.py turns into MH_PROFILE) picks the
profile in profiles/teams.profile.json: no Code mode, no agent picker (Auto routing), a Fast or Best model choice
(MH_TEAMS_FAST_MODEL, MH_TEAMS_BEST_MODEL), plain permission words, no ECC developer skills or sub-agents, and none of
the agents that install themselves on first use (Codex, OpenCode, OpenHands, Claude Code).

MH_PROFILE also names model profiles (profiles/*.yaml) and harness profiles (hrouter/profiles.py). A value that names
no product profile here means the developer profile, so those keep working as before.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

DIR = Path(__file__).resolve().parents[1] / "profiles"
DEVELOPER = "developer"
from meshpool_harness.providers import DEFAULT_MODEL as FAST_DEFAULT  # noqa: E402         # the model the router already uses for quick calls (hrouter/route.py)


def name() -> str:
    v = (os.environ.get("MH_PROFILE") or "").strip().lower()
    if v and v.replace("-", "").replace("_", "").isalnum() and (DIR / f"{v}.profile.json").is_file():
        return v
    return DEVELOPER


def settings() -> dict:
    """The active profile's switches ({} for the developer profile). A damaged file means the developer profile."""
    n = name()
    if n == DEVELOPER:
        return {}
    try:
        d = json.loads((DIR / f"{n}.profile.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def is_teams() -> bool:
    return name() == "teams"


def blocked_harness(hid: str) -> bool:
    """True when the active profile never offers or installs this agent."""
    return str(hid or "") in (settings().get("blocked_harnesses") or [])


def ecc_off() -> bool:
    return settings().get("ecc", True) is False


def _setting(k: str) -> str:
    v = (os.environ.get(k) or "").strip()
    if v:
        return v
    try:
        from meshpool_harness import config as C
        return (C.read().get(k) or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def models() -> dict:
    """{"fast": model id, "best": model id}. Empty means the default model."""
    return {"fast": _setting("MH_TEAMS_FAST_MODEL") or FAST_DEFAULT, "best": _setting("MH_TEAMS_BEST_MODEL")}


def view() -> dict:
    """What the page needs (server.get_settings "profile")."""
    s = settings()
    out = {"name": name(), "hide_code_mode": bool(s.get("hide_code_mode")),
           "hide_agent_picker": bool(s.get("hide_agent_picker")),
           "plain_permission_labels": bool(s.get("plain_permission_labels"))}
    if s.get("model_choices"):
        out["models"] = models()
    return out
