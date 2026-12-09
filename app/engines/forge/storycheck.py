"""Deterministic story structure: the deck opens with the answer and ends with what to do. A storyline missing either gets the page
added from its own titles (never invented content), when the page count allows."""
from __future__ import annotations

import re

_CLOSE = re.compile(r"(?i)recommend|next step|so what|conclusion|implication|decision|what to do|the ask|takeaway|what it means|"
                    r"what this means|action")
_OPEN = re.compile(r"(?i)summary|the answer|in one line|in short|key message|at a glance|overview")
_SKIP = ("cover", "agenda", "section_divider", "closing")


def bookends(story: dict, want: int = 0) -> list[str]:
    """Adds the missing summary / closing page to story['slides']; returns what was added."""
    sl = story.get("slides") or []
    body = [s for s in sl if isinstance(s, dict) and s.get("archetype") not in _SKIP]
    if len(body) < 3:
        return []
    added = []
    titles = [str(s.get("title") or "") for s in body]
    room = 2                         # the summary and the closing page are mandatory: they may take the deck up to two pages over the asked count
    last = body[-1]
    if not _CLOSE.search(str(last.get("title") or "") + " " + str(last.get("archetype") or "")) and room > 0:
        sl.append({"archetype": "closing", "title": "What this means: the conclusion to act on and the next step",
                   "dashes": [f"{i + 1}. {t}" for i, t in enumerate(titles[-4:])], "needs": "the conclusion and next step, from the pages above",
                   "so_what": "The reader leaves knowing what to do next."})
        added.append("closing")
        room -= 1
    first = body[0]
    if not _OPEN.search(str(first.get("title") or "")) and str(first.get("archetype")) != "exec_summary" and room > 0 \
            and not any(_OPEN.search(t) for t in titles[:2]):
        idx = next((i for i, s in enumerate(sl) if s is first), 0)
        sl.insert(idx, {"archetype": "exec_summary", "title": "The answer in one page: what we found and what follows",
                        "dashes": [f"{i + 1}. {t}" for i, t in enumerate(titles[:4])], "needs": "the governing thought and its proof points",
                        "so_what": "The reader has the answer before the detail."})
        added.append("summary")
    story["slides"] = sl
    return added
