"""Style rules the user states in a chat, kept for the rest of that chat and checked on what it makes.

Release report, Nov 2026 (the TAM, SAM and SOM slide): the user wrote "I said I don't want any gray text ever". The
next version still had gray text, and the reply said there was none. The learning loop (learn.py) did not keep it
("ever" is not "never"), and nothing held a rule for the chat itself or checked the file against it.

Now a rule is found with plain rules, no model call (detect), kept in the chat's meta.json ("chat_rules"), sent with
every later message of that chat as a hidden note (note), passed to the deck engine with each build (request_line:
engines/forge/requested.py reads it, recolours gray text and checks it as rule P28), and handed to the look step,
which measures it on a picture the agent drew itself (agent/look.py).

Only rules a check can hold are kept here. Everything else the user teaches goes to memory through learn.py.
"""
from __future__ import annotations

import json
import re
from pathlib import Path


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


SEP = "\n\n​"                                   # notes only the model sees follow this (pace.SEP)

_GRAY = r"gr[ae]y(?:ish)?"
_TEXT = r"(?:text|texts|font|fonts|type|words?|writing|letters?|copy|labels?|captions?|lines?)"
# "I don't want any gray text ever", "no grey text", "never use gray fonts", "stop using gray for the text",
# "gray text is not allowed", "make all the text black, not gray".
_RULES = {
    "no_gray_text": re.compile(
        r"\b(?:no|never|don'?t|do not|without|stop|avoid|ban|lose|drop|remove|get rid of)\b[^.!?\n,;]{0,40}?\b" + _GRAY
        + r"\s+(?:[\w-]+\s+){0,2}?" + _TEXT + r"\b"
        r"|\b" + _GRAY + r"\s+" + _TEXT + r"\b[^.!?\n]{0,30}?\b(?:never|not allowed|not ok(?:ay)?|at all|ever|"
        r"no more|anywhere|must go|has to go)\b"
        r"|\b(?:all|every|any)\s+(?:of\s+)?(?:the\s+)?" + _TEXT + r"\s+(?:(?:should|must|has to|have to|needs? to)\s+be\s+)?"
        r"(?:black|dark)\b[^.!?\n]{0,20}?\bnot\s+" + _GRAY + r"\b"
        # phase 3: "no gray", "I don't want any grey anywhere", "no gray boxes": gray of any kind, text included
        r"|\b(?:no|never|don'?t|do not|without|stop|avoid|ban|lose|drop|remove|get rid of)"
        r"(?:\s+(?:want|wanna|use|using|like|any|more|have|need|see|show|put|add|anything|i|we|the|of|to|really|"
        r"ever))*\s+" + _GRAY + r"\b(?!\s*-?\s*(?:areas?|hairs?|haired|matter|beards?|literature|zones?|markets?)\b)"
        r"(?=\s*(?:$|[.!?,;)]|(?:anywhere|ever|at all|please|in|on|colou?rs?|tones?|shades?|fills?|boxes|bars?|"
        r"shapes?|backgrounds?|panels?)\b))", re.I),
}
# What each rule means, said to the agent and to the engine. Plain words, no rule codes.
RULE_TEXT = {
    "no_gray_text": ("No gray or grey text anywhere, ever: every word is near-black, white on a dark fill, or a strong "
                     "colour. Source lines, footnotes, captions and labels too. No gray fill behind text either: use a "
                     "tint of the accent colour."),
}
# The line make_deck adds to the engine's request (engines/forge/requested.py parse() reads it).
REQUEST_TEXT = {
    "no_gray_text": "Style rule from the user: no gray text anywhere.",
}


def detect(text: str) -> list[str]:
    """The checkable style rules a user message states, in a fixed order. Only the user's own words count, not the
    notes after the separator."""
    t = str(text or "").split(SEP)[0].split("​")[0]
    t = t.replace("’", "'")
    return [k for k, rx in _RULES.items() if rx.search(t)]


def _meta_path(chat_id: str) -> Path | None:
    if not isinstance(chat_id, str) or not re.fullmatch(r"[\w-]+", chat_id or ""):
        return None
    from meshpool_harness import config as C
    return C.runs_dir() / "sessions" / chat_id / "meta.json"


def for_chat(chat_id: str | None) -> list[str]:
    """The rules this chat holds (read from its meta.json; works in the office tool server's process too)."""
    p = _meta_path(chat_id or "")
    if p is None:
        return []
    try:
        got = json.loads(p.read_text(encoding="utf-8")).get("chat_rules") or []
    except (OSError, ValueError, AttributeError):
        return []
    return [k for k in RULE_TEXT if k in got]


def remember(chat_id: str, text: str, write=None) -> list[str]:
    """Add the rules `text` states to the chat's rules and return all of them. `write(chat_id, chat_rules=[...])`
    stores them (ui.agent_api.write_meta); without it nothing is written."""
    have = for_chat(chat_id)
    new = [k for k in detect(text) if k not in have]
    if new and write is not None:
        try:
            write(chat_id, chat_rules=have + new)
        except Exception as _e:  # noqa: BLE001 - a chat with no folder keeps nothing; the note still goes out this turn
            swallowed(_e, "chat_rules.remember")
    return have + new


def note(rules) -> str:
    """The hidden note for each message of a chat that holds rules ("" when none)."""
    lines = [RULE_TEXT[k] for k in rules or [] if k in RULE_TEXT]
    if not lines:
        return ""
    return ("Rules the user set for this chat. They hold for every file and reply from now on, and meshpool checks "
            "them on what you make. Never say one holds unless a check shows it:\n" + "\n".join(f"- {x}" for x in lines))


def request_line(rules) -> str:
    """The line for an engine request ("" when none)."""
    return " ".join(REQUEST_TEXT[k] for k in rules or [] if k in REQUEST_TEXT)
