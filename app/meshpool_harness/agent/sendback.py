"""What a reply that did not end the turn is to the answer that follows it.

meshpool sends a final reply back to the model for three different reasons, and the person must see something different
for each: a reply cut at the output limit goes on in the same answer; a note that asks for the answer again gets one that
takes its place; any other note asks for one more step, so what was written stays."""
from __future__ import annotations

import re

CUT_NOTE = ("[meshpool] Your reply was cut off at the output limit. Continue exactly where it stopped, without repeating "
            "anything.")
CUT_OFF = re.compile(r"\((?:This reply was cut off(?: when meshpool closed|: the connection dropped)|"      # how a piece ends
                     r"Stopped by the user before this reply was finished)\.\)\s*$")
# The words that end a note whose answer is to be told again after the work: without them a model says only what it fixed,
# and that line would stand in for the whole answer.
WHOLE = " Then write your whole answer again, as the user will read it."
# Only a note that says so takes an answer away. Every other one asks for one more step (run the tests, say why a check
# failed), and what was written stays: a note nobody thought of here must never cost the person an answer.
_ASKS_AGAIN = re.compile(r"\b(?:write|give) (?:your(?: whole)? answer|the(?: same)? reply) again\b|"
                         r"\bend with your answer(?: to the user)? as before\b|\bas if it were the first one\b", re.I)
_WAS_WRONG = tuple("[meshpool] " + x for x in (               # the answer claimed something that is not so, or was none
    "Your reply says ", "Your reply tells the user to ignore a failure", "Every tool call in this turn failed",
    "Your last message was a command, not an answer"))
REVIEWER = "[Independent review] A reviewer who did not do this work"      # how the grader's note begins (agent/grader.INJECT)
# Not the tag alone: "Ask for these to be fixed" sent the person's own message with it, and a fork left that one out.
_NOTES = ("[meshpool]", REVIEWER)


def is_note(text) -> bool:
    """meshpool's own words to the model between two replies, not the user's."""
    return str(text or "").startswith(_NOTES)


def kind(note) -> str:
    """"goes_on" (the same answer continues), "again" (it is replaced) or "more" (it stands, more is asked for)."""
    if isinstance(note, list):
        note = " ".join(str(p.get("text") or "") for p in note if isinstance(p, dict))
    t = str(note or "")
    if t == CUT_NOTE:
        return "goes_on"
    return "again" if is_note(t) and (t.startswith(_WAS_WRONG) or _ASKS_AGAIN.search(t)) else "more"


def glue(first: str, rest: str) -> str:
    """Two parts of one answer. A model that goes on after a cut often leaves out the space between two words."""
    if not first or not rest:
        return (first or "") + (rest or "")
    a, b = first[-1], rest[0]
    word = a.isalpha() and a < "\u0e00" or a in ",;:!?،؛؟" or a == "." and not first[-2:-1].isdigit()
    if word and b.isalpha() and b < "\u0e00" and first.count("```") % 2 == 0:      # past Thai and Chinese: no spaces between words
        return first + " " + rest
    return first + rest
