"""Match the effort to the request: a quick question gets a quick answer.

Without this every request was handled like a deep job: a two-line "do some quick research and tell me X" ran 13 to
25 tool calls and took 70 to 100 s in the built-in agents (practical check, 13 Nov 2026). classify() sorts a message
into quick / normal / deep with plain rules (no model call, no delay). A quick request gets a hidden note with a small
budget, and the built-in agents are told to wrap up if they run past it. Deep and normal requests are unchanged.
Goal turns are deep work (classify(..., goal=True)).
"""
from __future__ import annotations

import re

QUICK_S = 25            # the built-in agents are asked to answer once a quick request runs this long
QUICK_STEPS = 3         # ... or after this many rounds of tool calls

_DEEP = re.compile(r"\b(deep|deeply|thorough(ly)?|comprehensive|in[- ]depth|detailed|exhaustive|full report|"
                   r"literature review|due diligence|step[- ]by[- ]step plan|take your time)\b", re.I)
_MAKE = re.compile(r"\b(make|create|build|write|draft|generate|produce|prepare|design|fix|implement|refactor|edit|"
                   r"change|update|add|remove|delete|rename|move|deploy|install|run|test|debug|commit|push|merge|"
                   r"migrate|convert|translate|summari[sz]e (this|the|my|these|that) (file|folder|doc|pdf|project))\b",
                   re.I)
# Builds, CI and the machinery around code: "why is CI failing?" got the quick budget (3 rounds, 25 s, "do not change
# files") and stopped before it read a log. These are never a 30-second answer.
_WORK = re.compile(r"\b(ci|cd|ci/cd|pipelines?|workflows?|github actions|actions? runs?|builds?|deploy(?:s|ment)?|"
                   r"releases?|docker(?:file)?|containers?|kubernetes|k8s|helm|terraform|lint(?:er|ing)?|compil(?:e|er|ing)|"
                   r"npm|pnpm|yarn|pip|poetry|cargo|gradle|maven|makefile|webpack|vite|migrations?|stack ?trace|"
                   r"traceback|exceptions?|crash(?:es|ing)?|segfault)\b", re.I)
_FILES = re.compile(r"\.(docx?|xlsx?|pptx?|pdf|csv|json|py|js|ts|tsx|md|html|css|sql)\b|\b(document|report|deck|"
                    r"slides?|spreadsheet|workbook|presentation|memo|file|folder|script|code|repo|app|website|"
                    r"function|class|bug|tests?|charts?|graphs?|plots?|diagrams?)\b", re.I)
# Maya, round 4: "Can you make me a simple chart comparing the prices of my 12 bouquets" was a quick request, whose note
# says not to create files, so the chart came as bars of text characters. A chart is a picture, made as a file.
_ASK = re.compile(r"^\s*(whats|hows|whos|what|which|who|whom|whose|when|where|why|how|is|are|was|were|can|could|does|do|did|should|"
                  r"would|will|tell me|explain|compare|define|give me|list|name|suggest|recommend|find out|look up|"
                  r"search|research|quick(ly)?|briefly|any idea|i wonder)\b|\?\s*$|\b(quick|short|brief|briefly|"
                  r"in (one|a few|two|three) (words?|sentences?|lines?))\b", re.I)

SEP = "\n\n\u200b"      # the separator every producer puts before notes only the model sees
NOTE = (SEP + "[meshpool] This is a quick request. Answer within about 30 seconds: use only the tools you need. "
        "For research, run one web_research call with 2 or 3 queries; if its results do not answer the question, "
        "open the single most relevant page (for example the official site) and answer from that. Do not create or "
        "change files. Always end with a direct answer, briefly, with links for facts you looked up; offer to dig "
        "deeper if it would help.")
WRAP = ("[meshpool] Time is up for this quick request. Answer now with what you have, briefly, with links for the "
        "facts you looked up. Do not call more tools.")


# A request only to look: "run the tests and tell me which fail" asks for a report. Under Full access the go-ahead
# nudges read the closing "Want me to fix test_b?" as a stop and pushed the model on, and it edited the test in 2 of 3
# live runs (owner, Dec 2026: auto mode must not do more than was asked).
_CHANGE = re.compile(r"\b(fix(es|ing)?|implement|refactor|edit|change|update|add|remove|delete|rename|move|deploy|"
                     r"install|commit|push|merge|migrate|convert|make|create|build|write|draft|generate|repair|patch|"
                     r"resolve|solve|address|clean ?up|set ?up|upgrade|bump|go ahead|proceed|do it|carry on|continue|"
                     r"finish|complete|get (it|this|them) (working|passing|green))\b", re.I)
_LOOK = re.compile(r"\b(tell me|report|explain|describe|summari[sz]e|check|look (at|into)|list|show me|which|why|what|"
                   r"investigate|diagnose|review|find out|audit|assess|analy[sz]e)\b", re.I)


def report_only(text: str) -> bool:
    """True when the request asks only to look, check, explain or report, with no word asking for a change."""
    t = str(text or "").split(SEP)[0]
    return bool(_LOOK.search(t)) and not _CHANGE.search(t)


_FOLLOW_UP = re.compile(r"^\s*(?:so\s+)?(?:where(?:'s| is| are)\s+(?:it|they|the \w+)|go|go ahead|do it|proceed|continue|"
                        r"keep going|carry on|finish(?: it)?|status|any (?:update|news|progress)|is it (?:done|ready)|"
                        r"did you (?:do|finish|make|write|build)\b.*|what happened|i (?:want|need) (?:the|a|it)\b.*)\W*$",
                        re.I)


_MAKE = re.compile(r"\b(make|build|create|prepare|draft|write|produce|put together|run|do)\b.{0,80}?\b(dcf|lbo|"
                   r"(?:financial |valuation |three[- ]statement |3[- ]statement )?model|memo(?:randum)?|deck|"
                   r"presentation|slides|report|paper|workbook|spreadsheet|valuation|teaser|one[- ]pager)\b", re.I | re.S)


def classify(text: str, has_files: bool = False, goal: bool = False) -> str:
    """quick, normal or deep. A turn under goal mode (agent/goal.py) is always deep work: it never gets the quick
    budget or the quick wrap, whatever its words."""
    if goal:
        return "deep"
    t = str(text or "").split(SEP)[0].strip()   # model-only notes follow SEP; a pasted bare \u200b is user text
    if not t:
        return "normal"
    if _DEEP.search(t):
        return "deep"
    from meshpool_harness.core import runtrace as RT
    if RT.asks_for_log(t):
        return "normal"                       # "send me the full logs", "what took so long": the log is a file to hand
                                              # over (runtrace.log_note), which the quick note's "do not create or
                                              # change files" forbade
    if _FOLLOW_UP.search(t):
        return "normal"                       # "where is it", "go": about work already asked for, never a 30 s answer
    if has_files or len(t) > 400 or t.count("\n") > 4:
        return "normal"
    if _FILES.search(t) or _WORK.search(t):
        return "normal"                       # about the project's code or files ("why does test_x.py fail?"): real
                                              # work that the quick note's 3-step cut-off and "do not change files"
                                              # stopped half way (owner, Dec 2026: long tasks cut short)
    from meshpool_harness import capabilities as CAP
    if CAP.needs(t):
        return "normal"                       # a PowerPoint, document, workbook or PDF: never a 30-second answer
                                              # (the quick note says not to create files: "can you create a ppt"
                                              # was answered with "I can't")
    if re.search(r"\b(fix|implement|refactor|debug|deploy|install|commit|merge)\b", t, re.I):
        return "normal"
    from meshpool_harness.agent.asked import split
    if split(t):
        return "normal"                       # "an agenda, then a sign-in sheet, then a thank you note" is three jobs:
                                              # the quick note forbids files and stops after 3 steps
    if _MAKE.search(t):
        return "normal"                       # "Can you make a DCF model ... Make the DCF model please" asks for a
                                              # file without naming a format: the quick wrap cut it at 30 s with no
                                              # workbook (Edita real-model run, Dec 2026)
    return "quick" if _ASK.search(t) else "normal"
