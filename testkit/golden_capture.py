#!/usr/bin/env python3
"""Turn a real chat into a golden-flow fixture.

    python3 testkit/golden_capture.py "<chat folder or session.json>" [--keep-content] > app/tests/golden/captured/<name>.json

Run on the computer where the chat happened (read-only: it only reads the chat's session.json). The output is what the
model did, turn by turn, in the shape tests/golden/replay.py plays back: say(text), call(name, args), and cut(name, partial
args) where the chat's next tool result said the call was cut off at the output limit.

Privacy: text goes through meshpool's secret remover, email addresses become <email>, and unless --keep-content is
given every string longer than 80 characters is replaced by filler of the same length (the shape and size of a long
write survive, a client's figures do not). Read the file before committing it.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

CUT = re.compile(r"cut off|output limit|stopped at the (?:model's )?(?:output|token) limit", re.I)
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")


def _clean(v, keep: bool):
    if isinstance(v, str):
        try:
            from meshpool_harness.redact import redact
            v = redact(v)
        except Exception:  # noqa: BLE001
            pass
        v = EMAIL.sub("<email>", v)
        if not keep and len(v) > 80:
            return ("lorem ipsum dolor sit amet " * (len(v) // 27 + 1))[:len(v)]
        return v
    if isinstance(v, dict):
        return {k: _clean(x, keep) for k, x in v.items()}
    if isinstance(v, list):
        return [_clean(x, keep) for x in v]
    return v


def load(path: str) -> dict:
    p = Path(path)
    if p.is_dir():
        p = p / "session.json"
    return json.loads(p.read_text(encoding="utf-8"))


def steps_from_session(session: dict, keep: bool = False) -> list[dict]:
    msgs = session.get("messages") or []
    out = []
    for i, m in enumerate(msgs):
        if m.get("role") != "assistant":
            continue
        calls = m.get("tool_calls") or []
        if not calls:
            if (m.get("content") or "").strip():
                out.append({"say": _clean(m["content"], keep)})
            continue
        nxt = " ".join(str(x.get("content") or "") for x in msgs[i + 1:i + 1 + len(calls)] if x.get("role") == "tool")
        for c in calls[:1]:                                  # one call per model turn is what the replay plays
            f = c.get("function") or {}
            raw = f.get("arguments") or "{}"
            if CUT.search(nxt):
                out.append({"cut": f.get("name"), "args_prefix": _clean(raw if isinstance(raw, str) else json.dumps(raw), keep)})
                continue
            try:
                args = json.loads(raw) if isinstance(raw, str) else raw
            except ValueError:
                args = {}
            out.append({"call": f.get("name"), "args": _clean(args, keep), "text": _clean(m.get("content") or "", keep)})
    return out


def main(argv):
    keep = "--keep-content" in argv
    paths = [a for a in argv[1:] if not a.startswith("--")]
    if len(paths) != 1:
        print(__doc__)
        return 2
    json.dump({"source": "golden_capture", "steps": steps_from_session(load(paths[0]), keep)}, sys.stdout, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
