"""What the turn's own checks found against what the reply says, and whether the file is the kind the user asked for.

Release report, Nov 2026 (the TAM, SAM and SOM slide, about 15 rounds): the user asked for a slide and got a PNG drawn
with Python. Reply after reply said "no overlaps" and "no gray text" over pictures that plainly had both. Three plain
rules, no model call, used by the look step (agent/look.py):

- wrong_kind(): the chat asked for a slide or deck and this turn made a picture and no .pptx. Unless the user asked
  for a picture, that is the wrong file: a slide is made with make_deck, which builds a real PowerPoint file and checks
  it (overlaps, text fit, gray text).
- found_lines(): what the checks of this turn found: the look's own measurements and reviewer, and the deck rules
  that failed on the last build (checks.py record).
- contradicted(): the reply says a problem is gone ("no overlaps", "no gray text") while a check found it. The agent
  is told once per turn, and must fix it or say plainly what is still wrong.
"""
from __future__ import annotations

import re
from pathlib import Path

SEP = "​"
IMG = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}

# The user asks for a picture outright: "as a PNG", "an image of the funnel", "export it to JPG".
_IMAGE_ASK = re.compile(
    r"\b(?:as|into|to|export(?:ed)?|save(?:d)?|give me|send me|make|create|draw|want|need|render|produce)\b"
    r"(?:\s+(?:it|this|that|them|the slide|the deck|a|an|one|single|high[- ]res(?:olution)?))*"
    r"\s+(?:png|jpe?g|svg|webp|gif|image|picture|graphic|screenshot|infographic)s?\b", re.I)


def _own_words(m: dict) -> str:
    """The user's own words in a chat message: not meshpool's hidden notes after the separator, not its nudges."""
    if not isinstance(m, dict) or m.get("role") != "user":
        return ""
    c = m.get("content")
    t = c if isinstance(c, str) else " ".join(str(p.get("text", "")) for p in c or [] if isinstance(p, dict)
                                              and p.get("type") == "text")
    t = str(t or "").split(SEP)[0].strip()
    return "" if t.startswith(("[meshpool]", "[Meshpool]")) else t


def user_texts(messages) -> list[str]:
    return [t for t in (_own_words(m) for m in messages or []) if t]


def asked_for_slides(texts) -> bool:
    """Some message of the chat asks for a new slide or deck."""
    from meshpool_harness import capabilities as CAP
    from meshpool_harness.office_intent import styled_deliverable
    for t in texts:
        try:
            if "presentation" in CAP.needs(t) or (styled_deliverable(t) and re.search(
                    r"\b(?:slides?|decks?|presentations?|pptx?|power ?points?|exhibits?)\b", t, re.I)):
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def asked_for_image(texts) -> bool:
    return any(_IMAGE_ASK.search(t) for t in texts)


def wrong_kind(texts, made, root=None) -> str:
    """A finding when the chat asked for a slide or deck and this turn made pictures and no .pptx; "" otherwise (also
    when the user asked for a picture)."""
    pics = [Path(f) for f in made or [] if Path(f).suffix.lower() in IMG]
    if not pics or not asked_for_slides(texts) or asked_for_image(texts):
        return ""
    if any(Path(f).suffix.lower() in (".pptx", ".ppt", ".odp") for f in made or []):
        return ""                                       # the deck is there; a picture beside it is an export
    names = ", ".join(p.name for p in pics[:3])
    return (f"The user asked for a slide, and this turn made a picture ({names}) and no PowerPoint file. A slide is a "
            ".pptx: make it with make_deck (or office_task with the slides engine), which builds a real PowerPoint "
            "file and checks it for overlaps, text that does not fit and gray text. Give a picture only if the user "
            "asks for one, exported from the deck with convert_document. Delete the picture or keep it out of the "
            "reply.")


# A reply that says a problem is gone. Kept narrow: a claim about the result, not any sentence with "overlap" in it.
_CLAIM = {
    "overlap": re.compile(
        r"\b(?:no|zero|without(?: any)?)\s+(?:more\s+|remaining\s+|longer\s+)?(?:overlap\w*|collisions?|clashes)\b|"
        r"\bnothing\s+(?:\w+\s+){0,2}?(?:overlaps|collides|touches|clashes|runs (?:off|into))\b|"
        r"\bno longer (?:overlap\w*|collid\w*|touch\w*|run\w* into)\b|"
        r"\b(?:text|everything|all (?:the )?text|every (?:element|label|line))\s+(?:now\s+)?(?:stays?|sits?|fits?)\s+"
        r"(?:clear|cleanly|inside|within)\b", re.I),
    "gray": re.compile(
        r"\bno\s+(?:more\s+|remaining\s+)?gr[ae]y(?:\s+text)?\b|\bnot\s+gr[ae]y\b|\bwithout\s+(?:any\s+)?gr[ae]y\b|"
        r"\bremoved?\s+(?:all|every)(?:\s+bit\s+of)?\s+(?:the\s+)?gr[ae]y\b|\bno\s+text\s+is\s+gr[ae]y\b", re.I),
}
_FOUND = {
    "overlap": re.compile(r"overlap|collid|collision|clash|cross(?:es|ing) (?:the|a|its)|runs? (?:into|off|past)|"
                          r"outside (?:its|the) box|off the (?:slide|page)|past the edge|cut off|touch", re.I),
    "gray": re.compile(r"gr[ae]y|low contrast|too little contrast|contrast", re.I),
}
_WHAT = {"overlap": "nothing overlaps", "gray": "there is no gray text"}


def found_lines(st: dict | None, run_id: str = "") -> list[str]:
    """What this turn's checks found: the last look's measurements, the reviewer's problems, and the deck rules that
    failed on the last build (checks.py, read only)."""
    out: list[str] = []
    st = st or {}
    res = st.get("last") or {}
    for f in res.get("findings") or []:
        out.append(f"{f.get('sel') + ': ' if f.get('sel') else ''}{f.get('msg', '')}")
    for v in (st.get("evals") or [])[-1:]:
        for p in v.get("problems") or []:
            if isinstance(p, dict):
                out.append(f"{p.get('what', '')}" + (f" ({p['where']})" if p.get("where") else ""))
    if run_id:
        try:
            from meshpool_harness import checks as CK
            out += CK.summary(run_id).get("details") or []
        except Exception:  # noqa: BLE001
            pass
    return [x.strip() for x in out if x and x.strip()]


def contradicted(reply: str, found: list[str]) -> list[tuple[str, str]]:
    """(what the reply says, what a check found) for each claim a check contradicts."""
    text = str(reply or "")
    out = []
    for k, rx in _CLAIM.items():
        if not rx.search(text):
            continue
        hit = next((f for f in found if _FOUND[k].search(f)), "")
        if hit:
            out.append((_WHAT[k], hit))
    return out


def nudge(pairs: list[tuple[str, str]]) -> str:
    lines = [f"- Your reply says {said}, but a check found: {f[:240]}" for said, f in pairs]
    return ("[meshpool] Your reply contradicts what meshpool's checks found:\n" + "\n".join(lines) + "\nDo not say "
            "it holds. Fix it and check again, or tell the user plainly what is still wrong.")


# A picture the agent made only to look at its own work: a crop, a zoom, a half, a preview, a check render.
_SCRATCH_NAME = re.compile(r"(?:^|[_\-. ])(?:check|checks|crop|cropped|zoom|zoomed|preview|debug|test|tmp|temp|scratch|"
                           r"half|left|right|top|bottom|detail|closeup|close-up|inspect|verify|look)(?:[_\-. \d]|$)",
                           re.I)


def scratch_pictures(added, reply: str) -> list[Path]:
    """Pictures this turn added to the project folder only to check its own work: not named in the reply, while
    another file made this turn is (that one is the deliverable), and named as a check (crop, zoom, preview, check,
    left, right ...). Release report, Nov 2026: crops of the slide were left in the user's folder."""
    pics = [Path(f) for f in added or [] if Path(f).suffix.lower() in IMG and Path(f).is_file()]
    if not pics:
        return []
    text = str(reply or "")
    named = {Path(f).name for f in added or [] if Path(f).name in text}
    out = []
    for p in pics:
        if p.name in text:
            continue
        if (named - {p.name}) and _SCRATCH_NAME.search(p.stem):
            out.append(p)
    return out
