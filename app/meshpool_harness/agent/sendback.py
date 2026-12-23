"""What a reply that did not end the turn is to the answer that follows it.

meshpool sends a final reply back to the model for three different reasons, and the person must see something different
for each: a reply cut at the output limit goes on in the same answer; a note to carry on asks for more, so what was
written stays; any other note asks for the answer again, and the next one takes its place."""
from __future__ import annotations

import re

CUT_NOTE = ("[meshpool] Your reply was cut off at the output limit. Continue exactly where it stopped, without repeating "
            "anything.")
CUT_OFF = re.compile(r"\((?:This reply was cut off(?: when meshpool closed|: the connection dropped)|"      # how a piece ends
                     r"Stopped by the user before this reply was finished)\.\)\s*$")
# The notes that ask for more work, by words of their own. The texts are in agent/core.py.
_MORE = ("Full access is on, so the user has already said to go ahead", "Skip permissions is on, so the user has already said",
         "The user asked for a file (a deck, paper, report, memo or model), and this turn made none",
         "These items on your todo list are not completed", "Part of the request has no trace in your work yet",
         "Your reply ends with what you will do next", "Your reply ends by offering more work instead of doing it",
         "You said you would do that. Do it now with the tools")


def kind(note) -> str:
    """"goes_on" (the same answer continues), "more" (the answer stands, more is asked for) or "again" (it is replaced)."""
    if isinstance(note, list):
        note = " ".join(str(p.get("text") or "") for p in note if isinstance(p, dict))
    t = str(note or "")
    if t == CUT_NOTE:
        return "goes_on"
    return "more" if t.startswith("[meshpool]") and any(w in t[:4000] for w in _MORE) else "again"


def glue(first: str, rest: str) -> str:
    """Two parts of one answer. A model that goes on after a cut often leaves out the space between two words."""
    if not first or not rest:
        return (first or "") + (rest or "")
    a, b = first[-1], rest[0]
    word = a.isalpha() and a < "\u0e00" or a in ",;:!?،؛؟" or a == "." and not first[-2:-1].isdigit()
    if word and b.isalpha() and b < "\u0e00" and first.count("```") % 2 == 0:      # past Thai and Chinese: no spaces between words
        return first + " " + rest
    return first + rest
