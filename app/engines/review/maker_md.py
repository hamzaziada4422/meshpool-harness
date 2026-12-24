"""The MD's brief for a banking workbook: the request goes to the MD first, who writes the maker a detailed build brief
from the framework for this kind of document (engines/review/doc_kinds.FRAMEWORK): structure, tabs, required sources,
checks, conventions. Only for banking work (one_review.banking); who reads the finished file is one_review's too. The
user's own request overrides the MD. Never raises: with no model, plan() returns status "not_run" and the build goes
ahead without a brief."""
from __future__ import annotations

from engines.review import doc_kinds as K
from meshpool_harness.core import reply as RP

PLAN = """The user has asked for a {label}. You are the MD. Write the BRIEF the maker will build from: the maker is capable but
does exactly what the brief says and nothing it was not told, and you will review the result against what a client of an
investment bank would accept. Be specific to THIS request: name the tabs or sections in order, what goes in each, every
input or figure that needs a source and the likely source (a filing, a statistic, the user's own data), the checks the file
must carry, the conventions (units, signs, colours, dates), what to leave out, and what to ask the user instead of guessing.
Where the request is silent, decide as an MD would and say you decided. The user's own words override the framework below
wherever they are specific: never add what they excluded, and say what a requested shortcut costs.
Return JSON only: {{"brief": "the full build brief, plain text, numbered", "assumptions": ["what you decided"],
"ask_user": ["a question only the user can answer, if any"]}}"""

BRIEF = {"brief": RP.TEXT, "assumptions": [RP.TEXT], "ask_user": [RP.TEXT]}


def _call(client, model: str, system: str, user: str, task_id: str, shape: dict, max_tokens: int = 3000) -> dict:
    r = client.chat(model=model, messages=[{"role": "system", "content": system}, {"role": "user", "content": user[:30000]}],
                    max_tokens=max_tokens, temperature=0.1, task_id=task_id, role="worker",
                    extra={"response_format": {"type": "json_object"}})
    d = RP.read(r, shape)
    if d is None:
        raise ValueError("no complete JSON in the reply")
    return d


def _context(project, kind: str) -> str:
    from engines.review import engagement as EG
    from engines.review.memory import lessons_block
    les = "\n".join(x for x in (lessons_block("docs"), lessons_block("excel") if K.KINDS.get(kind, {}).get("office") == "excel" else "") if x)
    seen = EG.view(project)
    return (f"LESSONS FROM EARLIER REVIEWS:\n{les}\n\n" if les else "") + (f"THE ENGAGEMENT SO FAR:\n{seen}\n\n" if seen else "")


def plan(client, model: str, request: str, office: str = "excel", kind: str | None = None, project=None,
         task_id: str = "md-brief") -> dict:
    """{"status": "ok"|"not_run", "kind", "brief", "assumptions", "ask_user"}: the MD's build brief for this request."""
    kind = kind or K.classify(request, office)
    out = {"status": "not_run", "kind": kind, "brief": "", "assumptions": [], "ask_user": [], "skills": []}
    if client is None or not model or not str(request).strip():
        return out
    try:
        from engines.review import personas as P
        label = (K.KINDS.get(kind) or K.KINDS["document"])["label"]
        skills = K.skills_for(request, kind)
        out["skills"] = skills
        sk = K.skills_text(skills)
        d = _call(client, model, P.PERSONAS["md"]["who"] + " " + P.PERSONAS["md"]["voice"] + "\n\n" + PLAN.format(label=label),
                  f"REQUEST:\n{request}\n\nFRAMEWORK FOR A {label.upper()}:\n{K.framework(kind)}\n\n"
                  f"THE MD'S STANDARD:\n{K.brief(kind)}\n\n"
                  + (f"SKILLS THE MAKER WILL HAVE (write a brief that fits them; where they clash with the user's request or the "
                     f"standard, the request and the standard win):\n{sk}\n\n" if sk else "") + _context(project, kind), task_id, BRIEF)
    except Exception:  # noqa: BLE001 - advice only
        return out
    brief = str(d.get("brief") or "").strip()
    if not brief:
        return out
    out.update(status="ok", brief=brief[:9000], assumptions=[str(x) for x in d.get("assumptions") or []][:8],
               ask_user=[str(x) for x in d.get("ask_user") or []][:4])
    try:
        from engines.review import engagement as EG
        EG.note(project, "plan", f"MD build brief for a {kind}: " + brief[:600], kind)
    except Exception:  # noqa: BLE001, S110
        pass
    return out


def with_brief(request: str, res: dict) -> str:
    """The request with the MD's brief appended, for an engine or the maker ("" brief: the request unchanged)."""
    if res.get("status") != "ok":
        return request
    ask = ("\nQuestions only the user can answer (put them in your reply, do not guess): " + "; ".join(res["ask_user"])) if res["ask_user"] else ""
    sk = ("\nSkills for this build (load each with use_skill before you start): " + ", ".join(res["skills"]) + ".") if res.get("skills") else ""
    return (f"{request}\n\nMD BUILD BRIEF (build to this; the request above overrides it where they differ):\n{res['brief']}{ask}{sk}")
