"""Match the effort to the request: a quick question gets a quick answer.

Without this every request was handled like a deep job: a two-line "do some quick research and tell me X" ran 13 to
25 tool calls and took 70 to 100 s in the built-in agents (practical check, 13 Nov 2026). classify() sorts a message
into quick / normal / deep with plain rules (no model call, no delay). "quick" is a guess from words, and half of 16 work
orders sounded quick ("Can you set the exit multiple to 9x?"). So it takes nothing away: the hidden note asks for a
short answer if it is a question and for the whole job if it is not, and a long search is reminded once to answer.
Every tool stays, and so does the right to change files (docs/plan/finance/word_rules.md).
"""
from __future__ import annotations

import re

QUICK_S = 25            # the agents are reminded to answer once a quick question runs this long
QUICK_STEPS = 3         # ... or after this many rounds of tool calls

_DEEP = re.compile(r"\b(deep|deeply|thorough(ly)?|comprehensive|in[- ]depth|detailed|exhaustive|full report|"
                   r"literature review|due diligence|step[- ]by[- ]step plan|take your time)\b", re.I)
# Builds, CI and the machinery around code are never a 30-second answer.
_WORK = re.compile(r"\b(ci|cd|ci/cd|pipelines?|workflows?|github actions|actions? runs?|builds?|deploy(?:s|ment)?|"
                   r"releases?|docker(?:file)?|containers?|kubernetes|k8s|helm|terraform|lint(?:er|ing)?|compil(?:e|er|ing)|"
                   r"npm|pnpm|yarn|pip|poetry|cargo|gradle|maven|makefile|webpack|vite|migrations?|stack ?trace|"
                   r"traceback|exceptions?|crash(?:es|ing)?|segfault)\b", re.I)
_FILES = re.compile(r"\.(docx?|xlsx?|pptx?|pdf|csv|json|py|js|ts|tsx|md|html|css|sql)\b|\b(document|report|deck|"
                    r"slides?|spreadsheet|workbook|presentation|memo|file|folder|script|code|repo|app|website|"
                    r"function|class|bug|tests?|charts?|graphs?|plots?|diagrams?)\b", re.I)
_ASK = re.compile(r"^\s*(whats|hows|whos|what|which|who|whom|whose|when|where|why|how|is|are|was|were|can|could|does|do|did|should|"
                  r"would|will|tell me|explain|compare|define|give me|list|name|suggest|recommend|find out|look up|"
                  r"search|research|quick(ly)?|briefly|any idea|i wonder)\b|\?\s*$|\b(quick|short|brief|briefly|"
                  r"in (one|a few|two|three) (words?|sentences?|lines?))\b", re.I)

SEP = "\n\n\u200b"      # the separator every producer puts before notes only the model sees
NOTE = (SEP + "[meshpool] This looked like a quick question. If it is one, answer it first and briefly, within about 30 seconds: "
        "use only the tools you need. For research, run one web_research call with 2 or 3 queries; if its results do not answer the "
        "question, open the single most relevant page (for example the official site) and answer from that, with links for facts "
        "you looked up. If it asks for something to be made, changed or checked, do all of it and ignore this note.")
WRAP = ("[meshpool] This looked like a quick question and has taken a while. If you can answer it now, do so, briefly, with "
        "links for the facts you looked up. If something is still to be made, changed or checked, go on and finish it.")


_FOLLOW_UP = re.compile(r"^\s*(?:so\s+)?(?:where(?:'s| is| are)\s+(?:it|they|the \w+)|go|go ahead|do it|proceed|continue|"
                        r"keep going|carry on|finish(?: it)?|status|any (?:update|news|progress)|is it (?:done|ready)|"
                        r"did you (?:do|finish|make|write|build)\b.*|what happened|i (?:want|need) (?:the|a|it)\b.*)\W*$",
                        re.I)


_MAKE = re.compile(r"\b(make|build|create|prepare|draft|write|produce|put together|run|do)\b.{0,80}?\b(dcf|lbo|"
                   r"(?:financial |valuation |three[- ]statement |3[- ]statement )?model|memo(?:randum)?|deck|"
                   r"presentation|slides|report|paper|workbook|spreadsheet|valuation|teaser|one[- ]pager)\b", re.I | re.S)


def classify(text: str, has_files: bool = False, goal: bool = False) -> str:
    """quick, normal or deep. A turn under goal mode (agent/goal.py) is always deep work: it never gets the quick
    note, whatever its words."""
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
                                              # over (runtrace.log_note)
    if _FOLLOW_UP.search(t):
        return "normal"                       # "where is it", "go": about work already asked for, never a 30 s answer
    if has_files or len(t) > 400 or t.count("\n") > 4:
        return "normal"
    if _FILES.search(t) or _WORK.search(t):
        return "normal"                       # about the project's code or files ("why does test_x.py fail?"): work
    from meshpool_harness import capabilities as CAP
    if CAP.needs(t):
        return "normal"                       # a PowerPoint, document, workbook or PDF: never a 30-second answer
    if re.search(r"\b(fix|implement|refactor|debug|deploy|install|commit|merge)\b", t, re.I):
        return "normal"
    if _MAKE.search(t):
        return "normal"                       # "Can you make a DCF model ... Make the DCF model please" asks for a
                                              # file without naming a format
    return "quick" if _ASK.search(t) else "normal"
