"""The MD's standing demands as one playbook the builder reads before it plans or writes (owner, Dec 2026: the builder had
to learn what the MD always asks for). A shipped base (data/md_playbook.md, compiled from every blind review so far) plus a
learned part: each panel review's major and blocking issues are counted by their key words and the most frequent join the
text, so the playbook grows with use. Backend only; the customer never sees it. Never raises."""
from __future__ import annotations

import json
from meshpool_harness.core.swallowed import swallowed
import os
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent / "data" / "md_playbook.md"


def _learned_path() -> Path:
    home = os.environ.get("MESHPOOL_HOME") or os.path.join(os.path.expanduser("~"), ".meshpool")
    return Path(os.environ.get("MH_LESSONS_DIR") or home) / "md_playbook_learned.json"


def _key(text: str) -> str:
    words = [w for w in re.findall(r"[a-z]{4,}", text.lower())][:9]
    return " ".join(sorted(set(words)))


def append(issues: list[dict]) -> int:
    """Count the review's major and blocking issues. Returns how many were recorded."""
    try:
        path = _learned_path()
        data = json.loads(path.read_text()) if path.exists() else {}
        n = 0
        for i in issues or []:
            if i.get("severity") not in ("blocking", "major") or not i.get("issue"):
                continue
            k = _key(str(i["issue"]))
            if not k:
                continue
            e = data.setdefault(k, {"text": str(i["issue"])[:220], "fix": str(i.get("fix") or "")[:220], "n": 0})
            e["n"] += 1
            n += 1
        if n:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, indent=1))
        return n
    except Exception:  # noqa: BLE001 - a lesson that cannot be saved is no reason to fail a build
        return 0


def load(limit: int = 8) -> str:
    """The playbook text: the shipped base, then the most frequent learned demands (seen at least twice)."""
    try:
        text = BASE.read_text("utf-8")
    except Exception:  # noqa: BLE001
        text = ""
    try:
        path = _learned_path()
        data = json.loads(path.read_text()) if path.exists() else {}
        top = sorted((e for e in data.values() if e.get("n", 0) >= 2), key=lambda e: -e["n"])[:limit]
        if top:
            text += "\nLearned from this installation's reviews (most frequent first):\n" + "\n".join(
                f"- {e['text']}" + (f" Fix: {e['fix']}" if e.get("fix") else "") + f" (seen {e['n']} times)" for e in top)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "forge.md_playbook")
    return text
