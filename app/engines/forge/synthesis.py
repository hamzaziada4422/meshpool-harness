"""The synthesis stage: the thinking a deck is laid out from, done before any slide exists.

A deck is for synthesis, not for information placed on slides (Hamza, 7 Dec 2026: "This is just information put on
slides. There needs to be depth of analysis and synthesis of all of this"). So the build does not go from facts
straight to a storyline. It first asks for the analysis a partner would write on one page before a deck is
storyboarded, and checks it:

- the question the audience must decide, and what that audience cares about;
- the governing thought: the answer, the "so what", in one sentence;
- 3-5 arguments (the pyramid under the answer), each with its evidence (fact ids), the reasoning that turns the
  evidence into the claim, and what it means for the decision;
- the cross-cutting analysis: drivers, comparisons, causes, risks, scenarios and what is surprising;
- the tensions: the strongest counter-argument to the answer and why it does not change it;
- the recommendation and its next steps.

The storyline is then planned FROM this analysis (each slide carries its insight, evidence, implication and why it
matters to this audience), the slide writer turns each insight into the headline and makes the body prove it, and
the reviewers read the deck against it. deck_checks() is the deterministic floor under the MD's judgement:

- a content slide whose headline only describes the data (no cause, consequence, comparison that matters, or
  action) is flagged "[synthesis]";
- a data slide that never says what its exhibit means (no takeaway, callout or line with an implication) is flagged;
- a deck with no thesis up front (an executive summary whose headline is an insight) or no recommendation or next
  steps at the end is flagged.

"[synthesis]" is a content blocker (engines/forge/critics.py), so the MD cannot sign off a page that only restates
data. Live builds only by default (the stage costs one model call); MH_SYNTHESIS=1 turns it on for any client
(tests), MH_SYNTHESIS=0 turns it off.
"""
from __future__ import annotations

import json
import os
import re
import time

from engines.forge.common import a_check

TAG = "[synthesis]"

# Archetypes that are not argued pages: they carry no headline insight of their own.
NOT_ARGUED = {"cover", "agenda", "section_divider", "end", "disclaimer", "quote", "contents", "appendix_divider",
              "title", "thank_you", "legal", "team", "contacts"}
CLOSERS = {"next_steps", "recommendation", "closing", "roadmap", "decision", "action_plan", "the_ask"}

# pages that show how something works: their headline may say just that when the deck explains
_HOW = {"cycle", "hub_spoke", "pyramid", "funnel", "issue_tree", "venn"}

SYSTEM = """You are the partner who owns this piece of work. Before anyone storyboards a deck, you write the
analysis it will argue: one page of thinking, not a list of facts. Information on slides is worthless; the reader
pays for the synthesis: what the facts mean together, why things are the way they are, what will happen, and
what to do.

Work it through:
1. The question: what the audience must decide or understand, and what they care about (their goal, their fear).
2. The analysis, from the facts only (cite fact ids): the drivers behind the numbers; the comparisons that matter
   (against peers, plan, history, the alternative); causes (why it happened, not that it happened); the risks and
   what would have to be true for them to bite; 2-3 scenarios with what each implies; what is surprising or
   counter-intuitive in the facts.
3. The answer: ONE governing thought that answers the question and says so what, with the deciding number.
4. The pyramid: 3-5 arguments that together prove the answer, mutually exclusive and in a logical order. Each
   argument is an INSIGHT (a conclusion a smart reader would not get from glancing at the data), its evidence, the
   reasoning that turns that evidence into the claim, and the implication for this audience's decision.
5. The tension: the strongest argument against your answer, and why it does or does not change it.
6. The recommendation: what to do, the conditions it depends on, and 3-5 concrete next steps.

Answer the question that was asked. When READER AND INTENT names a decision, the governing thought takes a position
on it (approve or reject, buy, hold or pass, at what value or price) with the deciding number, even when the
evidence is imperfect: give the best-supported estimate and the condition that would change it. "Defer", "more
work is needed" or "not decision-ready" alone is not an answer (the partner on the Harbor deck: "the committee
asked which value to approve; a process answer is not an answer").

When the facts hold a peer comparison ("vs peer median", price / FCF, FCF yield, margin, growth for peers), at least
one argument MUST rest on it: is the subject cheap or dear against peers, and is the gap earned (margin, growth) or
not? That comparison is what turns a company summary into a view. Quote its figures as written; never recompute.

An insight states a cause, a consequence, a comparison that changes the decision, or an action. "Revenue grew 13% a
year" is a fact. "Growth is not the problem: the 4-point margin gap to peers is what keeps the multiple low" is an
insight. Never invent a number: every figure comes from the facts or is derived from them, and a derived figure
says how.

Return JSON only:
{"question": str, "audience": str,
 "governing_thought": str (one sentence, <= 30 words, the answer with its so-what),
 "arguments": [{"claim": str (the insight, one sentence), "evidence": [fact ids], "reasoning": str,
                "implication": str (what it means for the audience's decision)}],
 "analysis": {"drivers": [{"point": str, "evidence": [ids]}], "comparisons": [...], "causes": [...],
              "risks": [...], "scenarios": [...], "surprises": [...]},
 "tension": {"counter": str, "answer": str},
 "recommendation": {"action": str, "conditions": str, "next_steps": [str]}}"""

STORY_RULES = """
THE ANALYSIS below was done before this storyline: plan the deck FROM it.
- governing_thought: the analysis's governing thought (tighten the words, keep the point and its number).
- The sections follow its arguments, in order; every argument gets at least one slide.
- The executive summary states the governing thought as its title and one point per argument.
- Every content slide carries "insight" (the conclusion the slide proves, from an argument or the analysis),
  "implication" (what it means for the audience's decision) and "why_it_matters" (to this audience, one line);
  its title is the insight, never a description of the data.
- At least one slide carries the cross-cutting analysis (drivers and causes, risks and scenarios, or what is
  surprising), not only the facts that support the answer.
- The deck closes on the recommendation and its next steps."""

# A deck that explains is not asked for an answer to act on. The analysis of a deck "about the water cycle" was sent back
# for having no recommendation, and the deck then closed on "choose which intervention to fund".
_EXPLAIN_SYSTEM = (
    ("what the facts mean together, why things are the way they are, what will happen, and\nwhat to do.",
     "what the facts mean together and\nhow the subject works."),
    ("reasoning that turns that evidence into the claim, and the implication for this audience's decision.",
     "reasoning that turns that evidence into the claim, and what it tells the reader. The first arguments say how the\n"
     "   subject works, stage by stage; why it matters comes after."),
    ("6. The recommendation: what to do, the conditions it depends on, and 3-5 concrete next steps.",
     "6. The takeaway: the one thing to remember about the subject. This deck explains: no recommendation, no action, no\n"
     "   funding choice, no business risk the request does not name."),
    ("a comparison that changes the decision, or an action. \"Revenue", "a comparison, or how something works. \"Revenue"),
    ("(what it means for the audience's decision)", "(what it tells the reader)"),
    ("\"recommendation\": {\"action\": str, \"conditions\": str, \"next_steps\": [str]}}", "\"takeaway\": str}"),
)
_EXPLAIN_STORY = (("(what it means for the audience's decision)", "(what it tells the reader)"),
                  ("- The deck closes on the recommendation and its next steps.",
                   "- The deck closes on the takeaway. No recommendation, no next steps, no decision."))
_EXPLAIN_WRITER = (("a comparison\nthat changes the decision, or an action)", "a comparison,\nor how something works)"),
                   ("the implication for the audience's decision in words", "what that tells the reader in words"))
_EXPLAINS = [False]


def begin(explains: bool = False) -> None:
    """Set once per build, as the model names are: whether this deck explains its subject to a reader with no decision."""
    _EXPLAINS[0] = bool(explains)


def _fit(text: str, pairs) -> str:
    if _EXPLAINS[0]:
        for a, b in pairs:
            text = text.replace(a, b)
    return text


def story_rules() -> str:
    return _fit(STORY_RULES, _EXPLAIN_STORY)


def writer_rules() -> str:
    return _fit(WRITER_RULES, _EXPLAIN_WRITER)


def fail_without() -> str:
    """What a reviewer fails a deck for not having."""
    return "no clear thesis" if _EXPLAINS[0] else "no clear thesis or no recommendation"


WRITER_RULES = """Synthesis, not information: the title is this slide's insight (a cause, a consequence, a comparison
that changes the decision, or an action), never a description of the data ("Revenue grew 13% a year" is a
description; "Growth is not the problem: the margin gap keeps the multiple low" is an insight). The exhibit is the
evidence that proves the title. The takeaway or callout says the implication for the audience's decision in words
the chart cannot say. Do not restate the chart's numbers as bullets; say what they mean, why, and so what."""


def on(client=None) -> bool:
    env = os.environ.get("MH_SYNTHESIS", "").strip()
    if env in ("0", "1"):
        return env == "1"
    try:
        from meshpool_harness.core.client import LiveClient
    except Exception:  # noqa: BLE001
        return False
    return isinstance(client, LiveClient)


def checks_on() -> bool:
    """The deterministic checks on the slides: on unless MH_SYNTHESIS=0 (callers decide when a build runs them)."""
    return os.environ.get("MH_SYNTHESIS", "").strip() != "0"


# ------------------------------------------------------------------------------------------------ headline test
# Words that make a headline say something beyond the data: a cause, a consequence, a judgement, an action.
_INSIGHT = re.compile(r"(?ix)\b(?:"
                      r"because|due\ to|driven\ by|drives?|driving|explains?|explained|reflects?|reflecting|"
                      r"comes?\ from|stems?\ from|thanks\ to|as\ a\ result|owing\ to|caused\ by|so|therefore|thus|"
                      r"hence|which\ means|means|meaning|signals?|points?\ to|leaves?|leaving|gives?|giving|"
                      r"makes?|making|puts?|worth|would|could|will|can|cannot|can't|should|must|needs?|needed|"
                      r"key|lever|matters?|room|headroom|upside|downside|risks?|opportunit(?:y|ies)|case\ for|"
                      r"justif(?:y|ies|ied)|warrants?|unlocks?|not|rather\ than|instead\ of|only|unless|if|"
                      r"recommend\w*|propose\w*|prioriti[sz]e\w*|focus|wins?|loses?|threatens?|protects?|"
                      r"undervalue\w*|overvalue\w*|mispric\w*|cheap|expensive|sustainable|unsustainable|"
                      r"pays?\ back|pays?\ for|funds?|affords?|costs?\ us|at\ stake|the\ answer|the\ question|"
                      r"enough\ to|too\ (?:small|slow|large|high|low|late)|ahead\ of\ plan|behind\ plan|"
                      r"cuts?|halves|doubles?\ the|lifts?|closes?\ the|widens?\ the|narrows?\ the|turns?\ on|"
                      r"depends?\ on|hinges?\ on|rests?\ on|decides?|by\ fixing|by\ closing)\b")
_ACTION_START = re.compile(r"(?i)^\s*(?:buy|sell|hold|approve|invest|fund|launch|enter|exit|defer|delay|cut|"
                           r"raise|lower|hire|build|stop|start|prioriti[sz]e|focus|move|shift|keep|accept|reject|"
                           r"pursue|acquire|divest|close|open|renew|adopt|use|replace|choose|pick|back|spend)\b")


def is_descriptive(title: str) -> bool:
    """True when a headline only reports data: no cause, consequence, judgement or action. "Revenue grew 13.2% a year
    from FY22 to FY26 while operating income more than doubled" is descriptive; "Margin, not growth, keeps the
    multiple low" is not. A topic label ("Company overview", "Peer multiples") is descriptive too. Empty titles are
    left to the other checks."""
    t = re.sub(r"\*\*", "", str(title or "")).strip()
    if not t:
        return False
    if _ACTION_START.search(t):
        return False
    return not _INSIGHT.search(t)


def _texts(v) -> list[str]:
    out: list[str] = []
    if isinstance(v, str):
        out.append(v)
    elif isinstance(v, dict):
        for k, x in v.items():
            if k in ("prov", "title_prov", "id", "node", "archetype", "layout", "look", "kind", "type", "unit",
                     "categories", "series", "values", "rows", "columns", "header", "source", "notes", "footnotes",
                     "calcs", "icon", "chart", "table"):
                continue
            out += _texts(x)
    elif isinstance(v, list):
        for x in v:
            out += _texts(x)
    return out


def _has_exhibit(s: dict) -> bool:
    if isinstance(s.get("chart"), dict) or isinstance(s.get("table"), dict):
        return True
    return any(isinstance(p, dict) and p.get("type") in ("chart", "table") for p in s.get("parts") or [])


def _num(v) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, dict):
        return _num(v.get("value", v.get("v")))
    try:
        return float(str(v).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def empty_exhibit(s: dict) -> str:
    """What is drawn without numbers: a chart whose every value is empty or zero, or a benchmark whose panels hold
    none. A live Autodesk deck charted four "NM" margins and five zero bars of "inputs sourced" and the MD read both
    as "you did not do the work"; nothing the writer changes in words can fix a blank exhibit. Empty: no blank."""
    vals: list = []
    what = ""
    ch = s.get("chart")
    if isinstance(ch, dict) and isinstance(ch.get("series"), list):
        what = "chart"
        for se in ch["series"]:
            if isinstance(se, dict):
                vals += list(se.get("values") or [])
    bm = s.get("benchmark")
    if isinstance(bm, dict) and isinstance(bm.get("panels"), list):
        what = what or "benchmark"
        for pn in bm["panels"]:
            if isinstance(pn, dict):
                vals += list(pn.get("values") or [])
    for p in s.get("parts") or []:
        c = p.get("chart") if isinstance(p, dict) and p.get("type") == "chart" else None
        if isinstance(c, dict):
            what = what or "chart"
            for se in c.get("series") or []:
                if isinstance(se, dict):
                    vals += list(se.get("values") or [])
    if not what or not vals:
        return ""
    nums = [_num(v) for v in vals]
    return what if all(n is None or n == 0 for n in nums) else ""


def _so_what_texts(s: dict) -> list[str]:
    """The words on the page that can carry the implication: takeaway, callout, bullets, blocks, points, side panels
    and the text and callout parts of a grid (the title is tested separately)."""
    keep = {k: v for k, v in s.items() if k not in ("title", "subtitle", "chart", "table", "source", "footnotes",
                                                       "notes", "prov", "title_prov")}
    return [x for x in _texts(keep) if isinstance(x, str) and x.strip()]


def _argued(s: dict) -> bool:
    return isinstance(s, dict) and s.get("archetype") not in NOT_ARGUED and not s.get("fixed") \
        and bool(str(s.get("title") or "").strip())


@a_check(dict)
def deck_checks(slides: list[dict]) -> dict[int, list[str]]:
    """{slide number: [message]} for pages that restate data instead of arguing, and for a deck without a thesis up
    front or a recommendation at the end. Only on decks of 4 or more slides (a one-page answer is its own thesis)."""
    out: dict[int, list[str]] = {}
    if not checks_on():
        return out
    slides = [s for s in slides if isinstance(s, dict)]

    def add(n, msg):
        out.setdefault(n, []).append(f"{TAG} {msg}")

    for n, s in enumerate(slides, 1):
        if not _argued(s):
            continue
        title = re.sub(r"\*\*", "", str(s.get("title") or "")).strip()
        if _EXPLAINS[0] and (s.get("archetype") in _HOW or any(
                isinstance(p, dict) and p.get("type") == "process" for p in s.get("parts") or [])):
            pass                                          # a page that shows how the subject works says how it works
        elif is_descriptive(title) and _EXPLAINS[0]:
            add(n, f"the headline only describes the data (\"{title[:90]}\"). Rewrite it as what the page shows about the "
                   "subject: how it works, why it is so, or what follows from it.")
        elif is_descriptive(title):
            add(n, f"the headline only describes the data (\"{title[:90]}\"). Rewrite it as the insight the page "
                   "proves: why it happened, what it means for the decision, or what to do (\"Margin, not growth, "
                   "keeps the multiple low\", not \"Revenue grew 13% a year\").")
        blank = empty_exhibit(s)
        if blank:
            add(n, f"the {blank} has no numbers: every value is empty, NM or zero, so the page shows a blank where its "
                   "evidence should be. Draw only figures the facts hold. If the facts hold none, change the page to "
                   "an argument without an exhibit (grid or points) that says what is known, what must be measured "
                   "and by when, or drop the page; never chart the absence of data.")
        if _has_exhibit(s) and s.get("archetype") not in ("executive_summary",):
            words = _so_what_texts(s)
            if not words:
                add(n, "the page shows an exhibit but never says what it means: add a takeaway or callout that "
                       "states the implication for the decision, in words the chart cannot say.")
            elif not any(_INSIGHT.search(w) or _ACTION_START.search(w) for w in words):
                add(n, "the commentary repeats what the exhibit shows. Say why it is so and what it means for the "
                       "decision (the cause, the consequence, the action), not the numbers again.")
    argued = [i for i, s in enumerate(slides, 1) if _argued(s) or s.get("archetype") in CLOSERS]
    if len([s for s in slides if s.get("archetype") not in NOT_ARGUED]) >= 3:
        es = next((i for i, s in enumerate(slides, 1) if s.get("archetype") == "executive_summary"), None)
        if es is None:
            first = argued[0] if argued else 1
            add(first, "the deck has no thesis up front: open with an executive summary whose headline is the answer "
                       "and its so-what, with one point per argument.")
        elif is_descriptive(slides[es - 1].get("title") or ""):
            pass                                          # already flagged above as a descriptive headline
        if not _EXPLAINS[0] and not any(_is_closer(s) for s in slides[-3:]):
            last = argued[-1] if argued else len(slides)
            add(last, "the deck ends without a recommendation: close on what the audience should do, the conditions "
                      "it depends on and the next steps (owner and timing where the facts allow).")
    return out


_REC = re.compile(r"(?i)\b(recommend\w*|should|next steps?|we propose|proposal|the ask|decision|decide|approve|"
                  r"action plan|actions?|what to do|priorit\w+|roadmap|plan for|path forward|way forward)\b")


def _is_closer(s: dict) -> bool:
    if not isinstance(s, dict):
        return False
    if s.get("archetype") in CLOSERS:
        return True
    if s.get("archetype") in NOT_ARGUED:
        return False
    title = str(s.get("title") or "")
    return bool(_REC.search(title) or _ACTION_START.search(title))


# ------------------------------------------------------------------------------------------------ the stage
_FIG = re.compile(r"(?<![\w.])\$?(\d[\d,]*(?:\.\d+)?)\s?(%|x\b|bn\b|bp\b|[BMK]\b|m\b)?", re.I)


def _figures(text: str) -> list[tuple[float, str, str]]:
    """(value, unit, as written) for each figure in a text; years and small bare counts are not figures."""
    out = []
    for m in _FIG.finditer(str(text or "")):
        raw, unit = m.group(1).replace(",", ""), (m.group(2) or "").lower()
        try:
            v = float(raw)
        except ValueError:
            continue
        if not unit and ("." not in raw) and (v < 13 or 1900 <= v <= 2100):
            continue
        out.append((v, unit, m.group(0).strip()))
    return out


def unsupported_figures(syn: dict, facts: list[dict]) -> list[str]:
    """Figures the headline of the analysis states that no fact and no argument's reasoning carries. A model that does
    its own arithmetic in a headline ("a 2% drawdown") while its reasoning gets 0.35% put the same event at two sizes
    on the cover and three pages (8 Dec 2026 bench). A figure in the governing thought, a claim or an implication must
    be one the facts state, or one an argument's reasoning shows the working for."""
    have = {round(v, 4) for f in facts or [] if isinstance(f, dict) for v, _, _ in _figures(f.get("text", ""))}
    have |= {round(v / 100, 4) for v in have} | {round(v * 100, 4) for v in have}
    args = [a for a in (syn.get("arguments") or []) if isinstance(a, dict)]
    worked = {round(v, 4) for a in args for v, _, _ in _figures(a.get("reasoning", ""))}
    heads = [("the governing thought", syn.get("governing_thought"))]
    for k, a in enumerate(args, 1):
        heads += [(f"argument {k}'s claim", a.get("claim")), (f"argument {k}'s implication", a.get("implication"))]
    out, seen = [], set()
    for where, txt in heads:
        for v, _, raw in _figures(txt):
            if round(v, 4) not in have and round(v, 4) not in worked and raw not in seen:
                seen.add(raw)
                out.append(f"{where} states {raw}, which no fact states and no argument's reasoning works out: use a "
                           "figure from the facts, or show the arithmetic in the reasoning and use that exact figure")
    return out


def check(syn: dict, facts: list[dict]) -> list[str]:
    """What is missing or weak in an analysis, in plain words for one repair call. [] when it holds."""
    if not isinstance(syn, dict):
        return ["the analysis is not a JSON object"]
    ids = {str(f.get("id")) for f in facts or [] if isinstance(f, dict)}
    issues: list[str] = []
    gt = str(syn.get("governing_thought") or "").strip()
    if not gt:
        issues.append("there is no governing thought")
    elif is_descriptive(gt):
        issues.append(f"the governing thought describes instead of answering (\"{gt[:100]}\"): state the answer "
                      "and its so-what")
    args = [a for a in syn.get("arguments") or [] if isinstance(a, dict)]
    if not 3 <= len(args) <= 5:
        issues.append(f"there are {len(args)} arguments; the answer needs 3-5")
    for k, a in enumerate(args, 1):
        claim = str(a.get("claim") or "").strip()
        if not claim:
            issues.append(f"argument {k} has no claim")
            continue
        if is_descriptive(claim):
            issues.append(f"argument {k} (\"{claim[:90]}\") is a fact, not an insight: say why or so what")
        ev = [str(e) for e in a.get("evidence") or []]
        if ids and not [e for e in ev if e in ids]:
            issues.append(f"argument {k} cites no fact that exists")
        if not str(a.get("implication") or "").strip():
            issues.append(f"argument {k} has no implication for the decision")
        if not str(a.get("reasoning") or "").strip():
            issues.append(f"argument {k} has no reasoning from the evidence to the claim")
    an = syn.get("analysis") if isinstance(syn.get("analysis"), dict) else {}
    filled = [k for k in ("drivers", "comparisons", "causes", "risks", "scenarios", "surprises") if an.get(k)]
    if len(filled) < 4:
        issues.append("the cross-cutting analysis covers only " + (", ".join(filled) or "nothing")
                      + "; work through drivers, comparisons, causes, risks, scenarios and what is surprising")
    rec = syn.get("recommendation") if isinstance(syn.get("recommendation"), dict) else {}
    if _EXPLAINS[0]:
        if not str(syn.get("takeaway") or "").strip():
            issues.append("there is no takeaway: say the one thing to remember about the subject")
    elif not str(rec.get("action") or "").strip():
        issues.append("there is no recommendation")
    if not _EXPLAINS[0] and len([x for x in rec.get("next_steps") or [] if str(x).strip()]) < 2:
        issues.append("the recommendation needs at least 2 concrete next steps")
    ten = syn.get("tension") if isinstance(syn.get("tension"), dict) else {}
    if not str(ten.get("counter") or "").strip():
        issues.append("there is no counter-argument tested against the answer")
    issues += unsupported_figures(syn, facts)
    return issues


def rubric_block(target: str = "storyboard") -> str:
    """What the senior partner and the MD look for, written into the builder's prompt up front (the builder plans
    against the rubric, not against its first rejection). "" when the review personas are off (MH_PERSONAS=0)."""
    if os.environ.get("MH_PERSONAS") == "0" or os.environ.get("MH_RUBRIC_UP_FRONT") == "0":
        return ""
    try:
        from engines.review import personas as PE
        txt = PE.rubric_text(target)
    except Exception:  # noqa: BLE001 - no rubric: the prompt is as before
        return ""
    return ("\n\nTHE REVIEWERS' CHECKLIST. Your work goes to these two people before anyone else sees it. Write it "
            "so it passes on the first read. The user's own request overrides this checklist wherever it is specific"
            + (" (this deck explains: read \"recommendation\", \"ask\" and \"next steps\" below as the takeaway)"
               if _EXPLAINS[0] else "") + ":\n"
            + txt) if txt else ""


CONSULT = """You are the MD this analysis will go to. Before the team builds a single slide, the associate asks you
one question: would you accept this answer, or what is the one thing you would change first? Be blunt and specific.
You accept only if the governing thought answers the question with a number, each argument is an insight with
evidence from the facts, the recommendation follows from the analysis rather than being asserted, and nothing in it
is a figure the facts do not give. Return ONLY JSON:
{"accept": true|false, "objections": ["the most important first, each one concrete and quoting what is wrong"],
 "change": "the single change you would make first, as an instruction"}"""


_EXPLAIN_CONSULT = (("the recommendation follows from the analysis rather than being asserted",
                     "it explains how the subject works and recommends nothing (nobody asked for a decision)"),)


def consult(call, syn: dict, brief: str, facts: list[dict], task_id: str = "forge") -> dict:
    """One-on-one with the MD, before the storyline: would you accept this? {"accept", "objections", "change"}, or
    {} when it cannot run. A cheap call that costs less than a rejected deck."""
    if os.environ.get("MH_CONSULT") == "0":
        return {}
    ids = ", ".join(str(f.get("id")) for f in facts if isinstance(f, dict) and f.get("id"))
    user = (f"The request:\n{(brief or '')[:3000]}\n\nThe analysis:\n{block(syn, 6000)}\n\n"
            f"Fact ids that exist: {ids[:600]}")
    try:
        got = call(_fit(CONSULT, _EXPLAIN_CONSULT), user, f"{task_id}-consult", 1500) or {}
    except Exception:  # noqa: BLE001 - no consultation: the analysis stands
        return {}
    if not isinstance(got, dict) or "accept" not in got:
        return {}
    return {"accept": bool(got.get("accept")), "objections": [str(x) for x in got.get("objections") or []][:4],
            "change": str(got.get("change") or "")[:600]}


def synthesize(call, brief: str, facts: list[dict], findings: str = "", task_id: str = "forge") -> tuple[dict, dict]:
    """call(system, user, task_id, max_tokens) -> dict (the build's model call). Returns (analysis, log): one
    call, then one repair call when check() finds gaps. ({}, log) when the model fails: the build then plans the
    storyline as before and says so in the log."""
    fact_txt = "\n".join(f"{f['id']}: {f['text']}" for f in facts if isinstance(f, dict) and f.get("id"))
    user = (f"Brief:\n{(brief or '')[:14000]}\n\nFacts (cite by id):\n{fact_txt}"
            + (f"\n\n{findings}" if findings else ""))
    log: dict = {"calls": 0, "issues": [], "repaired": False}
    system_ = _fit(SYSTEM, _EXPLAIN_SYSTEM)
    t0 = time.monotonic()

    def slow() -> bool:
        """The analysis has had its time: a second opinion on it would hold the deck up by minutes more."""
        return time.monotonic() - t0 > float(os.environ.get("MH_ANALYSIS_S") or 90)
    syn: dict = {}
    try:
        syn = call(system_ + rubric_block("storyboard"), user, f"{task_id}-synthesis", 8000) or {}
        log["calls"] += 1
    except Exception as e:  # noqa: BLE001 - the storyline is planned without it
        log["error"] = str(e)[:300]
        return {}, log
    issues = check(syn, facts)
    log["issues"] = issues
    if issues and not slow():
        try:
            again = call(system_, user + "\n\nYour first analysis:\n" + json.dumps(syn)[:12000]
                         + "\n\nA senior reviewer sent it back. Fix every point and return the whole analysis:\n- "
                         + "\n- ".join(issues), f"{task_id}-synthesis2", 8000) or {}
            log["calls"] += 1
            if isinstance(again, dict) and len(check(again, facts)) < len(issues):
                syn, log["repaired"] = again, True
                log["issues_after"] = check(again, facts)
        except Exception as e:  # noqa: BLE001 - keep the first analysis
            log["repair_error"] = str(e)[:300]
    if isinstance(syn, dict) and syn.get("governing_thought") and not slow():
        md = consult(call, syn, brief, facts, task_id)        # one-on-one with the MD before the storyline
        log["consult"] = md
        if md:
            log["calls"] += 1
        if md and not md["accept"] and (md["objections"] or md["change"]):
            try:
                again = call(system_ + rubric_block("storyboard"),
                             user + "\n\nYour analysis:\n" + json.dumps(syn)[:12000]
                             + "\n\nThe MD would not accept it as it stands. Address every objection with the facts "
                             "(never invent a figure) and return the whole analysis:\n- "
                             + "\n- ".join(md["objections"] + ([f"First change: {md['change']}"] if md["change"] else [])),
                             f"{task_id}-synthesis3", 8000) or {}
                log["calls"] += 1
                if isinstance(again, dict) and again.get("governing_thought") and len(check(again, facts)) <= len(
                        check(syn, facts)):
                    syn, log["revised_after_md"] = again, True
            except Exception as e:  # noqa: BLE001 - keep the analysis the MD saw
                log["consult_error"] = str(e)[:300]
    if _EXPLAINS[0] and isinstance(syn, dict):
        syn.pop("recommendation", None)                       # written all the same: the storyline would plan it
    return (syn if isinstance(syn, dict) else {}), log


def block(syn: dict, limit: int = 6000) -> str:
    """The analysis as text for the storyline planner, the slide writers and the reviewers."""
    if not isinstance(syn, dict) or not syn.get("governing_thought"):
        return ""
    lines = [f"Question: {syn.get('question') or ''}", f"Audience: {syn.get('audience') or ''}",
             f"Governing thought: {syn.get('governing_thought')}"]
    for k, a in enumerate([a for a in syn.get("arguments") or [] if isinstance(a, dict)], 1):
        ev = ", ".join(str(e) for e in a.get("evidence") or [])
        lines.append(f"Argument {k}: {a.get('claim')} [evidence {ev}]\n  reasoning: {a.get('reasoning') or ''}\n"
                     f"  implication: {a.get('implication') or ''}")
    an = syn.get("analysis") if isinstance(syn.get("analysis"), dict) else {}
    for k in ("drivers", "comparisons", "causes", "risks", "scenarios", "surprises"):
        pts = []
        for p in an.get(k) or []:
            if isinstance(p, dict):
                ev = ", ".join(str(e) for e in p.get("evidence") or [])
                pts.append(f"{p.get('point')}" + (f" [{ev}]" if ev else ""))
            elif str(p).strip():
                pts.append(str(p))
        if pts:
            lines.append(f"{k.capitalize()}: " + "; ".join(pts))
    ten = syn.get("tension") if isinstance(syn.get("tension"), dict) else {}
    if ten.get("counter"):
        lines.append(f"Strongest counter-argument: {ten.get('counter')} Answer: {ten.get('answer') or ''}")
    rec = syn.get("recommendation") if isinstance(syn.get("recommendation"), dict) else {}
    if rec.get("action"):
        lines.append(f"Recommendation: {rec.get('action')}" + (f" (conditions: {rec['conditions']})"
                                                                if rec.get("conditions") else ""))
        steps = [str(x) for x in rec.get("next_steps") or [] if str(x).strip()]
        if steps:
            lines.append("Next steps: " + "; ".join(steps))
    if syn.get("takeaway"):
        lines.append(f"Takeaway: {syn['takeaway']}")
    txt = "\n".join(lines)
    return txt if len(txt) <= limit else txt[:limit] + "\n... (more)"
