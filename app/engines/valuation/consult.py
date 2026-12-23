"""The one-on-one before the build: the MD reads the builder's plan (the researched statements, the revenue drivers,
the assumptions it means to use) and says what a committee would attack, before any workbook exists.

It is the same MD persona and rubric that signs the finished model off (engines/review/personas.py, docs/dcf/MD_RUBRIC.md),
plus the lessons earlier reviews left in the user's memory (engines/review/memory, kind "excel"). Never raises: with no
model, or on any failure, it returns status "not_run" and the build goes ahead.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from meshpool_harness.core import reply as RP

RUBRIC = Path(__file__).resolve().parents[2] / "docs" / "dcf" / "MD_RUBRIC.md"

ASK = """The builder of a DCF is about to build it and wants your view of its PLAN first, as a one-on-one, before any
workbook exists. Below: the rubric you sign off against, the lessons from earlier reviews, then the plan.

Say what a hostile committee would attack in this plan, in the order they would: revenue drivers that do not fit the
business or that stop at one growth rate, a forecast that does not fade to a steady state, margin / capex / D&A / working
capital paths that contradict the history, a WACC or terminal assumption that cannot be sourced, a peer set or exit
multiple that does not fit, scenarios that do not differ in the drivers. Be specific: quote the figure. Give the change
that fixes each. Raise at most 6 points, most important first; raise nothing that is fine. If the plan is sound, say so.

The user's own request (user_request in the plan) overrides the rubric and your taste wherever it is specific: if they
asked for a method, a horizon, a rate or a format, do not object to it; only say what it costs.

Return JSON only: {"verdict": "proceed" | "rethink", "objections": [{"point": "...", "why": "...", "change": "..."}],
"to_research": ["what the builder should look up before building, if anything"]}.
"rethink" only when a blocking point stands (it would fail the rubric); otherwise "proceed" with the objections as notes."""


def _rubric() -> str:
    try:
        from engines.valuation import dcf_md
        return RUBRIC.read_text(encoding="utf-8")[:9000] + "\n\nMASTERCLASS THE BUILDER WAS GIVEN:\n" + dcf_md.masterclass()
    except OSError:
        return ""


def consult(client, model: str, plan, company: str = "", task_id: str = "dcf-consult") -> dict:
    """The MD's view of a build plan: {"status": "ok"|"not_run", "verdict", "objections", "to_research"}."""
    if client is None or not model:
        return {"status": "not_run"}
    try:
        from engines.review import personas as P
        from engines.review.memory import lessons_block
        body = plan if isinstance(plan, str) else json.dumps(plan, indent=1, default=str)
        lessons = lessons_block("excel")
        msgs = [{"role": "system", "content": P.PERSONAS["md"]["who"] + " " + P.PERSONAS["md"]["voice"] + "\n\n" + ASK},
                {"role": "user", "content": f"COMPANY: {company}\n\nRUBRIC:\n{_rubric()}\n\n"
                 + (f"LESSONS FROM EARLIER REVIEWS:\n{lessons}\n\n" if lessons else "") + "PLAN:\n" + body[:14000]}]
        r = client.chat(model=model, messages=msgs, max_tokens=1800, temperature=0.1, task_id=task_id, role="worker",
                        extra={"response_format": {"type": "json_object"}})
        d = RP.read(r, {"objections": [RP.item("point", "why", "change")], "to_research": [RP.TEXT]})
        if d is None:
            return {"status": "not_run"}
    except Exception:  # noqa: BLE001 - the one-on-one is advice; the build goes ahead without it
        return {"status": "not_run"}
    obj = [o for o in d.get("objections") or [] if isinstance(o, dict) and o.get("point")][:6]
    return {"status": "ok", "verdict": "rethink" if d.get("verdict") == "rethink" and obj else "proceed",
            "objections": obj, "to_research": [str(x) for x in d.get("to_research") or [] if str(x).strip()][:4]}


def reply(res: dict) -> str:
    """The MD's view as a tool reply, with what to do about it ("" when there is nothing to say)."""
    if res.get("status") != "ok" or not res.get("objections"):
        return ""
    pts = " ".join(f"({i}) {o['point']}" + (f" Why: {o['why']}" if o.get("why") else "")
                   + (f" Change: {o['change']}" if o.get("change") else "") for i, o in enumerate(res["objections"], 1))
    res_ = (" Look up first: " + "; ".join(res["to_research"]) + ".") if res.get("to_research") else ""
    return re.sub(r"\s+", " ", pts + res_)


ANSWER = """The builder is mid-build and asks you a question. You have the whole engagement in view (below): what it assumed,
what you already told it, what other documents in the project say. Answer as the MD would across the table: the
direct answer first, then the figure or the rule behind it, then what to change. Short (under 150 words). If the
answer depends on something you cannot see, say what to look up. Never invent a figure."""


def ask(client, model: str, question: str, about: str = "", project=None, task_id: str = "md-ask", extra: str = "") -> str:
    """A mid-build question to the MD, answered with the whole engagement in view. "" when no model is configured."""
    if client is None or not model or not str(question).strip():
        return ""
    try:
        from engines.review import engagement as EG
        from engines.review import personas as P
        from engines.review.memory import lessons_block
        lessons, seen = lessons_block("excel"), EG.view(project)
        msgs = [{"role": "system", "content": P.PERSONAS["md"]["who"] + " " + P.PERSONAS["md"]["voice"] + "\n\n" + ANSWER},
                {"role": "user", "content": f"RUBRIC:\n{_rubric()}\n\n"
                 + (f"LESSONS FROM EARLIER REVIEWS:\n{lessons}\n\n" if lessons else "")
                 + (f"THE ENGAGEMENT SO FAR:\n{seen}\n\n" if seen else "")
                 + (f"STANDARD FOR THIS KIND OF DOCUMENT:\n{extra}\n\n" if extra else "")
                 + (f"ABOUT: {about}\n" if about else "") + f"QUESTION: {question}"[:4000]}]
        r = client.chat(model=model, messages=msgs, max_tokens=700, temperature=0.2, task_id=task_id, role="worker")
        ans = RP.text_of(r).strip()
        EG.note(project, "question", question, about)
        EG.note(project, "answer", ans, about)
        return ans
    except Exception:  # noqa: BLE001 - advice only
        return ""
