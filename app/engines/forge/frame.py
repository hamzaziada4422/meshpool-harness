"""The deck frame: a deterministic reading of the brief, made BEFORE any model sees it, so every build starts from the
same skeleton whatever the model and however the brief is worded. The storyline model fills the frame; it does not
invent the deck's shape.

frame_brief(brief, slides) -> {"audience", "occasion", "question", "options", "no_cover", "kind", "skeleton"} and
frame_block(frame) -> the text block that goes in front of the brief in the storyline prompt.

Kinds and their skeletons (the consulting shapes the BCG and McKinsey decks use):
- decision: the answer and the ask, where we stand, why it matters now, the options on the same measures, the
  economics of the recommendation, the plan with owners and dates.
- diagnosis: the answer, the symptom sized, the drivers ranked, the root cause proven, what to do.
- results: the period's results, revenue and its drivers, profitability, segments, cash and the balance sheet, what to
  watch. A results release or an earnings deck reports; it gets no decision, options or plan unless the user asks.
- update: the headline, results against plan, what moved them, what is next.
- explainer: the point, the mechanism, the context, the evidence, what it means for the reader.
- pitch, sales, teaching, training, occasion: engines/forge/occasion.py.
"""
from __future__ import annotations

import re

from . import occasion as OC

KINDS = {
    "decision": ["Executive summary: the answer and the decision asked for",
                 "Where we stand: the situation, sized with the key numbers",
                 "Why it matters now: the complication or the cost of waiting",
                 "The options compared on the same measures",
                 "Why the recommended option wins: its economics and its risks",
                 "The plan: steps with owners, dates and the decision gates"],
    "diagnosis": ["Executive summary: the answer",
                  "The symptom, sized",
                  "The drivers, ranked by impact",
                  "The root cause, proven with evidence",
                  "What to do about it, with owners and dates"],
    "results": ["Executive summary: the period's results in one line, with the headline numbers",
                "Revenue: how much it grew and what drove it (price, volume, mix)",
                "Profitability: the margins and what moved them",
                "Segments or regions: which grew and which lagged",
                "Cash, debt and the balance sheet",
                "What to watch: the outlook and the risks the source itself states"],
    "update": ["The headline: results against plan",
               "What moved the results",
               "Risks and issues",
               "What is next, with owners and dates"],
    # a decision on a value (a committee deciding on an investment at a price): the reader's questions in order
    "valuation": ["Executive summary: the value against the price, and the recommendation",
                  "What drives the cash flows: growth, margin and reinvestment, against history",
                  "The discount rate: how the WACC is built and what it rests on",
                  "From cash flows to value per share: the bridge",
                  "How sure the value is: the range across the assumptions that move it most",
                  "What the market and peers imply, and why the view differs",
                  "The recommendation, the conditions on it and the next steps"],
    "explainer": ["The point in one line",
                  "How it works",
                  "The context the reader needs",
                  "The evidence",
                  "What it means for the reader"],
    **OC.SHAPES,
}
PRIORITY = {6: [2, 0, 3, 1], 5: [2, 0, 1], 4: [0, 1]}   # decision: options, situation, economics, urgency
ORDER = {"results": [0, 1, 3, 2],                     # a short results deck: revenue, profit, cash, segments
         "explainer": [0, 2, 1],                      # a short explainer: how it works, the evidence, the context
         **OC.SHORT,
         "valuation": [3, 2, 4, 0, 1]}                  # a short valuation deck: range, bridge, cross-check first
_QUESTION = re.compile(r"(?i)\b(decid\w*|whether|should (?:we|the|it)|recommend\w*|choose)\b|\?")
_DECIDE = re.compile(r"(?i)\b(decid\w*|whether|should (?:we|the|it)|options?\b|choose|choice|approve|recommend\w*|"
                     r"go/no-go)\b")
_DECIDE_VERB = re.compile(r"\b(invest|fund|buy|sell)\b")   # in lower case only: "Quantum Invest", "Kingsway Fund" are names
_DIAG = re.compile(r"(?i)\b(why (?:is|are|did|do|has|have)|root cause|diagnos\w*|what is driving|driven by|decline|"
                   r"falling|dropp\w*|underperform\w*)\b")
# A results deck: an earnings release, the period's results. Only the user asking for a decision makes it one (the
# Edita FY2025 release came out as a board decision on a capital plan the release never mentions).
_RESULTS = re.compile(r"(?i)\b(earnings(?: release| deck| call| update| presentation)?|results (?:deck|story|release|"
                      r"presentation|summary|review|announcement)|financial results|(?:full[- ]year|annual|quarterly|"
                      r"half[- ]year|interim|first[- ]half|q[1-4]|[1-4]q|h[12]|fy)\s?(?:20\d\d\s)?results|"
                      r"(?:q[1-4]|[1-4]q|h[12]|fy)\s?20\d\d results|investor (?:results|update|presentation))\b")
_ASK = re.compile(r"(?i)\b(decid(?:e|es|ing)\s+(?:whether|on|between|if|to)|whether to|should (?:we|the|it)|"
                  r"recommend\w*|approv(?:e|al)|go/no-go|choose between|which option)\b")
# Labels the app puts round the brief: "The user's own words (they decide; ...)" made every deck from the app a
# decision deck. They are taken off before the brief is read.
_LABELS = re.compile(r"The user's own words \([^)]*\):|The assistant's request \([^)]*\):|Latest message:|"
                     r"Earlier messages:")
_UPDATE = re.compile(r"(?i)\b(update|progress|status|quarterly review|results against|month(?:ly)? review|qbr)\b")
_AUD = re.compile(r"(?i)\bfor (?:the )?((?:board|leadership team|executive committee|investment committee|investors|"
                  r"management|ceo|cfo|steering committee|partners|team)(?: of [A-Z][\w&.\- ]{1,60}?)?)(?=[,.;:]| who| "
                  r"deciding| on | to |$)")
_OPTS = re.compile(r"(?i)\boptions?\s*(?:are|:)\s*(.+?)(?:\.\s|$)")


def _options(brief: str) -> list[str]:
    m = _OPTS.search(brief)
    if not m:
        return []
    parts = re.split(r"\s*(?:;|,\s*or\s+|\bor\b|,)\s*", m.group(1))
    return [p.strip(" .") for p in parts if 2 <= len(p.split()) <= 18][:5]


def unlabel(brief: str) -> str:
    return " ".join(_LABELS.sub(" ", str(brief or "")).split())


def kind_of(brief: str) -> str:
    occasion = OC.kind_of("\n".join(unlabel(x) for x in OC.head(brief).splitlines()))
    brief = unlabel(brief)
    if occasion == "occasion":
        return occasion
    if _RESULTS.search(brief) and not _ASK.search(brief):
        return "results"
    if occasion:
        return occasion
    from .intent import _DECIDERS
    if _DECIDE.search(brief) or _DECIDE_VERB.search(brief) or _DECIDERS.search(brief):
        return "decision"                                # 0.0.40: a deck for a deciding reader (a committee) too
    if _DIAG.search(brief):
        return "diagnosis"
    if _UPDATE.search(brief):
        return "update"
    return "explainer"


def _fit(skel: list[str], n: int, kind: str = "decision", more: bool = True) -> list[str]:
    """The skeleton for n content slides: the first and the last beats always; a short deck keeps the middle ones it needs
    most, a longer one gets more real beats (`more`), never a beat that only fills the count ("Further evidence (a new
    angle)" put the same proof on slide after slide). It can be shorter than n: frame_block says what the rest is for."""
    if n <= 0:
        return []
    if n >= len(skel):
        extra = OC.MORE.get(kind, [])[: n - len(skel)] if more else []
        return skel[:-1] + extra + [skel[-1]]
    if n == 1:
        return [skel[0]]
    mid = skel[1:-1]
    order = ORDER.get(kind) or PRIORITY.get(len(skel), list(range(len(mid))))   # the beats a short deck keeps, most needed first
    pick = sorted(order[: max(0, n - 2)])
    return [skel[0]] + [mid[i] for i in pick if i < len(mid)] + [skel[-1]]


def frame_brief(brief: str, slides: int, intent: dict | None = None) -> dict:
    """The deck's shape. intent (engines/forge/intent.py) gives the kind, the reader, the question and the questions
    the reader will ask; without it they come from the request's words."""
    from .brief import ceiling
    from .intent import _VALUATION
    b = unlabel(brief)
    no_cover = bool(re.search(r"(?i)\bno (?:cover|title) (?:slide|page)\b|\bwithout a cover\b", b))
    it = intent or {}
    k = it.get("kind") if it.get("kind") in KINDS else kind_of(b)
    aud = _AUD.search(b)
    content = max(1, slides - (0 if no_cover else 1))
    q = next((s.strip() for s in re.split(r"(?<=[.?!])\s+", b)
              if _QUESTION.search(s) and not s.lower().startswith(("facts", "options"))), "")
    shape = "valuation" if k == "decision" and _VALUATION.search(b) and not _options(b) else k
    at_most, end = ceiling(brief), OC.ending(brief)
    skel = _fit(KINDS[shape], content, shape, more=not at_most)
    if end and len(skel) > 1:
        skel[-1] = f"The ending the request names: {end}"
    return {"kind": k, "audience": it.get("reader") or (aud.group(1).strip() if aud else "") or OC.reader(brief),
            "question": (it.get("question") or q)[:300], "must_answer": list(it.get("must_answer") or [])[:5],
            "decision": it.get("decision") or "", "options": _options(b), "no_cover": no_cover, "slides": slides,
            "shape": shape, "skeleton": skel, "at_most": at_most}


def frame_block(fr: dict) -> str:
    lines = ["DECK FRAME (fixed before planning; fill it, do not change its shape):",
             f"- Kind: {fr['kind']} deck" + (f" for {fr['audience']}" if fr["audience"] else "") + ".",
             ]
    if fr.get("decision"):
        lines.append(f"- The decision the reader takes after reading: {fr['decision']}")
    if fr["question"]:
        lines.append(f"- The question the deck answers: {fr['question']}")
    if fr.get("must_answer"):
        lines.append("- The reader's questions, in order; each is answered by a slide whose title IS the answer: "
                     + " / ".join(fr["must_answer"]))
    if fr["options"]:
        lines.append("- Options to compare, each on the same measures: " + "; ".join(fr["options"]) + ".")
    up_to = "Up to " if fr.get("at_most") else ""
    lines.append(f"- {up_to}{fr['slides']} slides" + (", no cover" if fr["no_cover"] else ", starting with the cover") + ".")
    lines.append("- Slide by slide after the cover (each is one message" + (
        "):" if OC.plain(fr["kind"]) else "; its title states the takeaway with its number):"))
    lines += [f"  {i}. {beat}" for i, beat in enumerate(fr["skeleton"], 1)]
    left = fr["slides"] - (0 if fr["no_cover"] else 1) - len(fr["skeleton"])
    if fr.get("at_most"):
        lines.append("- The request gives no number of slides: leave out a beat the facts cannot fill. Five slides that each say "
                     "something new beat twelve that repeat.")
    elif left > 0:
        lines.append(f"- The other {left} slide(s) go to the beats with the most to say: each further fact, moment or step gets "
                     "its own slide and its own point, never one point told twice.")
    if fr["kind"] != "decision" and fr["kind"] not in OC.KINDS:
        lines.append("- No decision, recommendation, options or plan unless the user's words ask for one: report what "
                     "the sources say. Never propose figures the sources do not state (a capital plan, a budget, a "
                     "target, a buffer).")
    if OC.plain(fr["kind"]):
        lines.append("- Every fact, figure and moment appears once in the deck.")
        return "\n".join(lines)
    lines.append("- Every fact appears once in the deck; later slides add new evidence. The insight is drawn on each "
                 "exhibit (gap arrow, target line, descriptors), the so-what is stated beside it.")
    return "\n".join(lines)
