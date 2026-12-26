"""What the deck is for: the reader, the decision in front of them, the one question, and the questions they will ask.

Read once, before research and planning (0.0.40). Until then a deck's purpose came from keyword rules alone
(engines/forge/frame.py kind_of), and they misread it: "a valuation deck for our investment committee" was framed
as an explainer, so the planner was told to recommend nothing, and "the question the deck answers" was the request
itself. Decks for a reader who has to decide something must be built around that decision.

    read(call, brief, kind_guess) -> intent dict (one model call on live builds; rules otherwise)
    from_rules(brief, kind_guess) -> the same shape from the request's words alone
    block(intent)                 -> the READER AND INTENT text the synthesis, storyline, writers and reviewers read

The intent is a reading of the request, never a source of facts: it names questions, not answers. A results deck
stays a results deck unless the user's words ask for a decision (the Edita FY2025 release: a results deck became a
board decision on a capital plan nobody mentioned).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .occasion import KINDS as _OCCASIONS, plain as _plain, reader as _reader_of

KINDS = ("decision", "diagnosis", "results", "update", "explainer") + _OCCASIONS

# Readers whose job is to decide: a deck for them is a decision deck even when the request does not say "decide".
_DECIDERS = re.compile(r"(?i)\b(investment|credit|deal|capital|approvals?) committee\b|"
                       r"\bIC\b(?! chip)|\binvestment (?:memo|case|thesis|recommendation)\b|\bboard (?:approval|paper|"
                       r"decision)\b|\bfor approval\b|\bsign[- ]off\b|\bgo/no-go\b")
_VALUATION = re.compile(r"(?i)\bvaluation\b|\bvalu(?:e|ing) (?:the |a )?(?:company|business|shares|stock|equity)\b|"
                        r"\bdcf\b|\bdiscounted cash flow\b|\bfair value\b|\btarget price\b|\bprice target\b")

SYSTEM = """You read a request for a slide deck the way a partner at a top strategy firm reads a new engagement,
before any research or slide. Work out who will read the deck, what they must decide or do after reading it, and
the questions they will ask. Return JSON only:
{"reader": "who reads it, in a few words (e.g. 'the fund's investment committee')",
 "reader_cares": "what that reader cares about most when reading this deck, one sentence",
 "decision": "the decision or action the reader takes after reading, one sentence; '' if the deck only informs",
 "question": "the ONE question the deck must answer, phrased as the reader would ask it",
 "must_answer": ["3 to 5 questions the reader will ask, in the order they will ask them; each is answered by one slide"],
 "already_knows": "what this reader already knows and must not be explained to them, one sentence",
 "success": "what the reader must believe or do at the end for the deck to have worked, one sentence",
 "kind": "decision | diagnosis | results | update | pitch | sales | teaching | training | occasion | explainer",
 "takeover": {"buyer": "who would buy", "company": "the company bought"} or null}
Rules:
- "takeover" only when the reader decides for the buyer whether a company or a fund buys a whole company, buys control of it, or merges
  with it, in whatever words and language the request says so. null when the reader stands on another side of such a purchase: the
  board or the owners of the company that would be bought, a bank that lends for it, an adviser or auditor after it was done.
  null for everything else too: a machine, a building, a licence, a lease, a business
  service, shares or bonds held as an investment, teams or units inside one company.
- kind "decision" when the reader must choose, approve, invest, buy, sell, fund or allocate, even if the request
  does not say "decide": a deck for an investment, credit or deal committee, a board approval, a go/no-go.
- kind "results" for an earnings release or a period's results, unless the request itself asks for a decision.
- Never invent a decision, an option, a budget or a figure the request does not imply. Questions, not answers: no
  numbers that are not in the request.
- kind "pitch" raises money, "sales" wins a customer, "teaching" is a class or lesson, "training" prepares people for a job,
  "occasion" is a wedding, a memorial, a birthday: people and moments, no questions of evidence.
- kind "explainer": the first questions are how the subject works, part by part; how much and why it matters come after.
  "already_knows" never holds the subject itself: explaining it is what was asked.
- The question is specific to this request and this reader, never the request reworded ("Make a deck about X" is
  not a question)."""


_PLAINER = ("explainer", "diagnosis", "update")


def _clean(s, n: int = 300) -> str:
    return " ".join(str(s or "").split())[:n]


def from_rules(brief: str, kind_guess: str = "") -> dict:
    """The intent from the request's words alone: the fallback when no model is asked, and the floor under it."""
    from .frame import unlabel, _AUD
    b = unlabel(brief)
    kind = kind_guess if kind_guess in KINDS else "explainer"
    decider = _DECIDERS.search(b)
    if decider and kind in ("explainer", "update"):
        kind = "decision"
    aud = _AUD.search(b)
    reader = aud.group(1).strip() if aud else (decider.group(0) if decider else _reader_of(brief))
    val = bool(_VALUATION.search(b))
    if kind == "decision" and val:
        question = "What is the business worth against its price, how sure is that value, and what should we do?"
        must = ["What is it worth, and how does that compare with the price?",
                "Which assumptions drive the value, and are they credible?",
                "How wide is the range of value across those assumptions?",
                "What do the market and peers imply, and why do we differ?",
                "What do we recommend, and on what conditions?"]
        decision = "Whether to invest at the current price, and on what conditions"
    else:
        question, must, decision = "", [], ""
    return {"reader": _clean(reader, 120), "reader_cares": "", "decision": decision, "question": question,
            "must_answer": must, "already_knows": "", "success": "", "kind": kind, "valuation": val,
            "source": "rules"}


def takeover(got) -> dict | None:
    """{"buyer", "company"} when the model that read the request says a whole company is bought: the demands of a takeover hang on this alone."""
    t = got.get("takeover") if isinstance(got, dict) else None
    company = _clean(t.get("company"), 80) if isinstance(t, dict) else ""
    return {"buyer": _clean(t.get("buyer"), 80) or "the buyer", "company": company} if company else None


def takeover_block(t: dict) -> str:
    """What a board expects of a deck on a takeover, for every writer of it."""
    who, what = t["buyer"], t["company"]
    return (f"THE DECISION (answer exactly this, on page one, before any evidence): should {who} buy {what}? Page one says acquire, partner or "
            f"walk away, and why. The deck is written for {who}'s own board or CEO, never as a fund's position, a stock rating or a "
            f"watch-list. Cover: the alternatives (full purchase, minority stake, joint venture, supply or development agreement); the effect "
            f"on {who}'s own valuation, margins, multiple and shareholders; the target's other customers and what ownership does to them; the "
            f"path to control (who sells, terms, approvals, timing); price and financing (standalone value that reconciles, a control premium, "
            f"the walk-away price, effect on EPS and the balance sheet); real comparables and precedent transactions. Every number ties to the "
            f"company's own filing or a dated source, never an exchange, forum or aggregator; two companies never share a figure unless it is "
            f"true of both; no page is left unfinished.")


NEEDS = ("the answer, on one of the first three slides: buy, do not buy, or another way", "the other ways, such as a smaller holding or a contract",
         "what the purchase does to the buyer's own earnings, debt or value", "what the customers of the company will do",
         "who sells the company, and who has to approve", "the price, the most to pay, and how it is paid", "what similar companies were sold for")


def of_deck(deck, jobs) -> dict | None:
    """The takeover in the plan this deck was built from. jobs: the folder of the chat's engine runs; the newest run that delivered the deck and
    has one, since the run of a later small change has a plan of its own that knows of no purchase."""
    for run in sorted((x for x in Path(jobs).glob("*/delivered.json")), key=lambda x: x.parent.name, reverse=True) if jobs else ():
        try:
            if str(Path(deck).resolve()) in [str(Path(f).resolve()) for f in json.loads(run.read_text(encoding="utf-8")).get("files") or []] \
                    and (got := takeover(json.loads((run.parent / "intent.json").read_text(encoding="utf-8")))):
                return got
        except (OSError, ValueError, AttributeError):
            continue
    return None


def for_reader(job):
    """For the one reading of finished files (engines/review/together.py): what a buyer's committee needs and no slide deals with. None for
    a job without slides on a takeover, among them the slides of the board of the company that would be bought."""
    from engines.review.together import Part
    decks = {f.path.name: got for f in job.files if f.kind == "deck" and (got := of_deck(f.path, job.jobs))}
    if not decks:
        return None
    facts = ["[takeover]"] + [f"{name} is for the committee of {t['buyer']}, which decides whether to buy {t['company']}." for name, t in decks.items()]
    facts += ["Such a committee needs:"] + [f"({i}) {x}" for i, x in enumerate(NEEDS, 1)]

    def holds(problem, _job):
        n = int(m.group()) if (m := re.search(r"\d+", str(problem.get("against") or ""))) else 0
        return f"No slide deals with this: {NEEDS[n - 1]}." if problem["file"] in decks and 0 < n <= len(NEEDS) else False
    return Part(name="what a buyer's committee needs", facts="\n".join(facts), holds=holds, adds=("part",), asks={
        "part": 'something on the list under [takeover] that no slide of that file deals with, so that the committee could not vote before it had asked for it. A thing is there '
                'when any slide, title, table or chart deals with it, however briefly, in any words and any language, or says that it is not known yet or does not apply. What the '
                'person asked to leave out is no fault, nor is a missing thing when they named the slides they want. One problem for each missing thing: "file" is the '
                'presentation, "against" the number on the list, "quote" the title of the slide that comes nearest to it or empty, "fix" what to add.'})


def _valid(got: dict) -> bool:
    return (isinstance(got, dict) and isinstance(got.get("question"), str) and len(got["question"].split()) >= 4
            and isinstance(got.get("must_answer"), list) and len([q for q in got["must_answer"] if str(q).strip()]) >= 2)


def read(call, brief: str, kind_guess: str = "") -> dict:
    """call(system, user, max_tokens) -> dict. One call; the rules' reading when it fails or is off
    (MH_INTENT=0). The model's kind is kept only within the guard rules above."""
    base = from_rules(brief, kind_guess)
    if os.environ.get("MH_INTENT", "1") == "0" or call is None:
        return base
    try:
        got = call(SYSTEM, f"REQUEST:\n{(brief or '')[:6000]}\n\nKind the keyword rules guessed: {base['kind']}", 1500)
    except Exception:  # noqa: BLE001 - the rules' reading stands
        return base
    if not _valid(got):
        return base
    kind = str(got.get("kind") or "").strip().lower()
    kind = kind if kind in KINDS else base["kind"]
    if base["kind"] == "results" and kind == "decision" and not re.search(
            r"(?i)\b(decid\w*|whether|should (?:we|the|it)|recommend\w*|approv\w*)\b", brief or ""):
        kind = "results"                                   # the Edita rule: only the user's words make results a decision
    if base["kind"] == "decision" and kind in ("explainer", "update"):
        kind = "decision"                                  # a deciding reader (a committee) keeps the decision frame
    if kind in {"occasion": _PLAINER, "pitch": _PLAINER, "sales": _PLAINER, "teaching": ("diagnosis",)}.get(base["kind"], ()):
        kind = base["kind"]                                # a wedding never explains itself, and a class that asks why has no root
        # cause; but a workshop, a session or a class may be only a word in a business request, and the reading says so
    must = [_clean(q, 200) for q in got.get("must_answer") or [] if str(q).strip()][:5]
    if kind == "explainer":             # "they know the water cycle, do not introduce it" on a deck asked to explain it
        got = dict(got, already_knows="")
    return {"reader": _clean(got.get("reader"), 120) or base["reader"],
            "reader_cares": _clean(got.get("reader_cares")),
            "decision": _clean(got.get("decision")) if kind != "results" and not _plain(kind) else "",
            "question": _clean(got.get("question")), "must_answer": must,
            "already_knows": _clean(got.get("already_knows")), "success": _clean(got.get("success")),
            "kind": kind, "valuation": base["valuation"], "takeover": takeover(got), "source": "model"}


_FOR = {
    "pitch": "- They decide whether to invest: every slide earns the ask on the last one",
    "sales": "- They decide whether to buy: every slide answers what is in it for them",
    "teaching": "- A lesson: judge it by what the class can answer afterwards, never by a recommendation, an ask or its charts",
    "training": "- A training session: judge it by what people can do afterwards, never by a recommendation, an ask or its charts",
    "occasion": "- A family occasion: a story told to the people in it. Never ask it for evidence, charts, a source or a plan"}


def block(it: dict | None) -> str:
    """The READER AND INTENT text: every stage after this one plans and judges against it."""
    if not it or not (it.get("question") or it.get("reader") or it.get("must_answer")):
        return ""
    lines = ["READER AND INTENT (what the deck is for; every slide serves it):"]
    if it.get("reader"):
        lines.append(f"- Reader: {it['reader']}" + (f". They care most about: {it['reader_cares']}"
                                                    if it.get("reader_cares") else ""))
    if it.get("kind") in _OCCASIONS and not it.get("decision"):
        lines.append(_FOR[it["kind"]])
    elif it.get("decision"):
        lines.append(f"- The decision in front of them: {it['decision']}")
    else:                                   # 0.0.40: a results deck headed a panel "What it means for the decision"
        lines.append("- No decision is in front of them: the deck informs. Never write \"the decision\" on a slide; "
                     "say what a result means for the reader or the plan" if it.get("kind") != "explainer" else
                     "- Nobody asked for a decision: the deck explains its subject. No recommendation, funding choice, plan or call "
                     "to act on any slide, and a review never asks for one; it closes on the takeaway")
    if it.get("question"):
        lines.append(f"- The one question the deck answers: {it['question']}")
    if it.get("must_answer"):
        lines.append("- The questions they will ask, in order (each answered by a slide whose title is the answer):")
        lines += [f"  {i}. {q}" for i, q in enumerate(it["must_answer"], 1)]
    if it.get("already_knows"):
        lines.append(f"- They already know (do not explain): {it['already_knows']}")
    if it.get("success"):
        lines.append(f"- The deck works if: {it['success']}")
    return "\n".join(lines)
