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
# How every other note ends: the answer stands, and only a line that is no longer right is given again (mend()). A whole answer written a
# second time took the first one off the screen, came back the same, or shorter than it was (real sessions, 26 December 2026).
MEND = ("\n\nYour answer to the user stands as it is and they have it already, so don't write it again. When the work is done, look at it once more and reply with only the "
        "lines of it that are no longer right, or that the user needs besides, each like this:\nOLD: the line exactly as it stands in your answer (leave it empty for a new "
        "line)\nNEW: the line as it should read (leave it empty when the line has to go)\nIf no line changes, reply with only: NO CHANGE. The user knows nothing of this note, "
        "so don't mention it, or what you repaired, in a line.")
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
    return "again" if is_note(t) and (t.startswith(_WAS_WRONG) or MEND.strip() in t or _ASKS_AGAIN.search(t)) else "more"


def joined(points, end: str | None = None) -> str:
    """Everything that was found, in the one message a finished answer gets back."""
    points = [str(x).replace(MEND, "").strip() for x in points if str(x or "").strip()]
    if len(points) > 1:                                    # what one point says of its own files doesn't speak against the next one
        points = [x.replace("Change nothing else.", "Change nothing else in these files.") for x in points]
    return "\n\n".join([*points[:1], *(x.removeprefix("[meshpool] ") for x in points[1:])]) + (MEND if end is None else end)


_LINE = re.compile(r"^[ \t>*`_#-]*(OLD|NEW)[*`_]*[ \t]*:[*`_]*[ \t]?", re.M)
_NOTHING = re.compile(r"[\W_]*NO CHANGE[\W_]*", re.I)


def _find(old: str, text: str) -> tuple[int, int] | None:
    """Where these words stand in the answer, however they are spaced and marked; else the one line that is nearly the same."""
    words = re.findall(r"[^\s*`_]+", old)
    if not words:
        return None
    if m := re.search(r"[\s*`_]+".join(map(re.escape, words)), text):
        return m.span()
    import difflib
    best, at, place = 0.0, 0, None
    for piece in re.split(r"(\n+|(?<=[.!?\u061f\u3002])\s+)", text):
        r = difflib.SequenceMatcher(None, " ".join(words), " ".join(re.findall(r"[^\s*`_]+", piece)), autojunk=False).ratio() if piece.strip() else 0
        if r > best:
            best, place = r, (at, at + len(piece))
        at += len(piece)
    return place if best >= 0.85 else None


def mend(was: str, reply) -> tuple[str, bool]:
    """(the answer the person gets, is it the one of before with its lines mended). reply: what the agent said to a note that ends with
    MEND. Nothing said, or nothing to change: the answer stands. A whole answer instead of lines is a new one, and filereply.settle() sees
    to it that a shorter one doesn't take the place of the first."""
    was, reply = str(was or ""), str(reply or "").strip()
    if not reply or _NOTHING.fullmatch(reply):
        return was, True
    marks = list(_LINE.finditer(reply))
    if not marks or not was.strip():
        return (_NOTHING.sub("", reply).strip() if not was.strip() else reply), False
    out, old = was, None
    for m, after in zip(marks, [*marks[1:], None]):
        text = _NOTHING.sub("", reply[m.end():after.start() if after else len(reply)]).strip()
        if m.group(1) == "OLD":
            old = text
            continue
        if old is None:                                    # a NEW without its OLD: nobody knows where it belongs
            continue
        if not old:
            if text and text not in out:
                out = out.rstrip() + "\n\n" + text
        elif at := _find(old, out):
            a, b = at
            if not text:                                   # the line goes with the space and the bullet that were its own
                a = re.search(r"[ \t]*(?:[-*\u2022]|\d+[.)])?[ \t]*$", out[:a]).start()
                if (not a or out[a - 1] == "\n") and out[b:b + 1] == "\n":
                    b += 1
            out = out[:a] + text + out[b:]
        old = None
    return re.sub(r"\n{3,}", "\n\n", out).strip() or was, True


def glue(first: str, rest: str) -> str:
    """Two parts of one answer. A model that goes on after a cut often leaves out the space between two words."""
    if not first or not rest:
        return (first or "") + (rest or "")
    a, b = first[-1], rest[0]
    word = a.isalpha() and a < "\u0e00" or a in ",;:!?،؛؟" or a == "." and not first[-2:-1].isdigit()
    if word and b.isalpha() and b < "\u0e00" and first.count("```") % 2 == 0:      # past Thai and Chinese: no spaces between words
        return first + " " + rest
    return first + rest
