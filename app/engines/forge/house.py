"""The deck's house style (0.0.42).

"consulting" (the default) is the grammar of a strategy-consulting exhibit, taken from the reference pack the user
gave as the bar for every deck: a "Topic | message" title with the topic in the accent colour, panel headings in
the accent colour over a hairline with a short accent mark under the words, one takeaway set in an outlined accent
banner across the foot, the closing panel of an argument tinted, and a strip of typical impacts under the exhibits
when the slide carries one. Only the layout grammar and density are taken: colours and type are the deck's own
(meshpool's theme or the company's template), never another firm's.

"classic" draws the 0.0.41 look: dark headings over a rule, the light so-what panel with its lightbulb badge.
MH_HOUSE_STYLE picks it for the process; render(house_style=...) picks it for one deck.
"""
from __future__ import annotations

import os
import re

STYLES = ("consulting", "classic")
_STYLE = {"name": None}          # set per deck by render(house_style=...); None: the environment's choice


def name() -> str:
    v = _STYLE["name"] or os.environ.get("MH_HOUSE_STYLE", "consulting")
    return v if v in STYLES else "consulting"


def consulting() -> bool:
    return name() == "consulting"


def set_style(v) -> None:
    _STYLE["name"] = v if v in STYLES else None


# "Topic | message" or "Topic: message": a short noun phrase (1 to 4 words, no figure, no verb ending) heading the
# message. The topic is set in the accent colour, the message in the title colour.
_TOPIC = re.compile(r"^\s*([^|:]{2,42}?)\s*(\||:)\s+(\S.*)$")
_NOT_TOPIC = re.compile(r"\d|%|\$|€|£")


def split_topic(title: str) -> tuple[str, str, str]:
    """(topic, separator, message) for a "Topic | message" title, or ("", "", title)."""
    m = _TOPIC.match(title or "")
    if not m:
        return "", "", title
    head, sep, rest = m.group(1).strip(), m.group(2), m.group(3).strip()
    if not 1 <= len(head.split()) <= 4 or _NOT_TOPIC.search(head) or len(rest.split()) < 3:
        return "", "", title
    return head, sep, rest


def with_topic(s: dict) -> str:
    """The title as drawn: a slide's "topic" field put in front of its message, unless the title already leads with
    it."""
    title = str(s.get("title") or "")
    topic = str(s.get("topic") or "").strip()
    if not topic or len(topic.split()) > 4 or _NOT_TOPIC.search(topic):
        return title
    if title.lower().startswith(topic.lower()):
        return title
    # 0.0.45: a cover, a divider or an agenda is not a message slide, and a title that already leads with a topic
    # keeps it ("Germany entry | Lumora Software | Entering Germany ..." on a live cover)
    if s.get("archetype") in ("cover", "section_divider", "agenda", "end") or split_topic(title)[0]:
        return title
    return f"{topic} | {title}"
