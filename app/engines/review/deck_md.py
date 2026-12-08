"""The MD as a standing supervisor of a deck: the one-on-one on the finished storyline, and the mid-build question.

Both see the whole engagement (engines/review/engagement.py: the DCF's plan and reviews, what the MD already told the
builder), the MD rubric (personas.rubric_text) and the house lessons, and both leave a line in the engagement record so
the DCF side sees the deck's decisions. The prompter's own request overrides the rubric. Never raises.
"""
from __future__ import annotations

import json
import os

ASK = """You are the MD supervising this engagement. The analyst is about to write the slides from the storyline below and
wants your view first. Judge it as a committee reader would: does each title say the answer with a number, does the order
build the argument (answer first, then evidence, then risks and recommendation), do the slides agree with what the DCF
and earlier work in the engagement say (below), is anything asserted without a fact id, is anything missing a partner
would ask for. The user's brief overrides the rubric wherever it is specific: never object to what they asked for; only
say what it costs. At most 5 points, most important first, each concrete (quote the slide). If it is sound, say so.
Return ONLY JSON {"accept": true|false, "objections": [{"slide": "node id or title", "issue": "...", "fix": "..."}]}."""


def on() -> bool:
    return os.environ.get("MH_CONSULT") != "0"


def story_consult(call, story: dict, brief: str, project=None, syn_text: str = "", task_id: str = "forge") -> dict:
    """call(system, user, task_id, max_tokens) -> dict. {} when it cannot run; else {"accept", "objections": [..]}."""
    if not on() or call is None:
        return {}
    try:
        from engines.review import engagement as EG
        from engines.review import personas as P
        from engines.review.memory import lessons_block
        slides = [{"node": s.get("node"), "title": s.get("title"), "archetype": s.get("archetype"),
                   "evidence": s.get("evidence")} for s in story.get("slides") or [] if isinstance(s, dict)]
        seen, lessons = EG.view(project), lessons_block("slides")
        user = (f"THE REQUEST:\n{(brief or '')[:3000]}\n\nRUBRIC:\n{P.rubric_text('storyboard')}\n\n"
                + (f"LESSONS:\n{lessons[:3000]}\n\n" if lessons else "")
                + (f"THE ENGAGEMENT SO FAR:\n{seen}\n\n" if seen else "")
                + (f"THE ANALYSIS:\n{syn_text[:3000]}\n\n" if syn_text else "")
                + "STORYLINE:\n" + json.dumps(slides)[:9000])
        got = call(P.PERSONAS["md"]["who"] + " " + P.PERSONAS["md"]["voice"] + "\n\n" + ASK, user,
                   f"{task_id}-md-consult", 4000) or {}
    except Exception:  # noqa: BLE001 - advice only
        return {}
    if not isinstance(got, dict) or "accept" not in got:
        return {}
    obj = [o for o in got.get("objections") or [] if isinstance(o, dict) and o.get("issue")][:5]
    try:
        from engines.review import engagement as EG
        EG.note(project, "review", f"deck storyline ({len(story.get('slides') or [])} slides): "
                + ("accepted" if got.get("accept") or not obj else "; ".join(str(o["issue"])[:160] for o in obj)),
                "deck")
    except Exception:  # noqa: BLE001, S110
        pass
    return {"accept": bool(got.get("accept")) or not obj, "objections": obj}


def as_panel(res: dict) -> dict:
    """The MD's objections in the shape replan_storyline reads."""
    return {"issues": [{"severity": "major", "scope": "storyline", "persona": "md", "where": str(o.get("slide") or ""),
                        "issue": str(o["issue"]), "fix": str(o.get("fix") or "")} for o in res.get("objections") or []],
            "reviews": []}
