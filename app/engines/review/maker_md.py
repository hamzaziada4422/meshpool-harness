"""The MD supervises the maker, by default, for any Excel, Word or PowerPoint request.

    brief -> build -> gate -> review -> fix -> build ... (until the MD accepts or the round limit is hit)

1. brief   The user's request goes to the MD first. The MD writes the maker a detailed build brief from the framework for
           this kind of document (engines/review/doc_kinds.FRAMEWORK): structure, tabs, required sources, checks, conventions.
2. build   The maker (the agent or an engine) builds to that brief.
3. gate    The deterministic gates run (office_finish.check_file: workbook rules, source gaps, Word MD rules).
4. review  The MD reads the result against a client-ready investment-banking standard and returns targeted objections.
5. fix     Only the objections go back to the maker; the loop repeats.

The graph is plain Python (GRAPH below), not LangGraph: see docs/dev/MAKER_MD.md. The user's own request overrides the MD
at every node. Every model call goes through `client.chat`, so the whole loop runs offline against core.client.MockClient.
Never raises: with no model, plan() and review() return status "not_run" and the build goes ahead on the gates alone.
"""
from __future__ import annotations

import os
from pathlib import Path

from engines.review import doc_kinds as K
from meshpool_harness.core import reply as RP

ROUNDS = 3


def on() -> bool:
    # 0 stops the MD writing the maker's build brief and reviewing the finished file
    return os.environ.get("MH_MD_SUPERVISE", "1") != "0"


PLAN = """The user has asked for a {label}. You are the MD. Write the BRIEF the maker will build from: the maker is capable but
does exactly what the brief says and nothing it was not told, and you will review the result against what a client of an
investment bank would accept. Be specific to THIS request: name the tabs or sections in order, what goes in each, every
input or figure that needs a source and the likely source (a filing, a statistic, the user's own data), the checks the file
must carry, the conventions (units, signs, colours, dates), what to leave out, and what to ask the user instead of guessing.
Where the request is silent, decide as an MD would and say you decided. The user's own words override the framework below
wherever they are specific: never add what they excluded, and say what a requested shortcut costs.
Return JSON only: {{"brief": "the full build brief, plain text, numbered", "assumptions": ["what you decided"],
"ask_user": ["a question only the user can answer, if any"]}}"""

REVIEW = """You are the MD reviewing the maker's finished {label} against the brief you wrote and a client-ready investment-bank
standard: figures sourced and dated, totals tie, nothing typed that should be a formula, no placeholders, an answer a
committee can find in ten seconds, conventions followed. Every objection must be concrete (quote the cell, tab, paragraph or
slide) with the exact fix. Never ask for a fact the request and its files do not have, nor for
more than the length the user asked for. Raise at most 8, most important first; raise nothing that is fine. Treat as blocking only what a
client would reject. The user's own request overrides your taste. If it is ready, accept it.
Return JSON only: {{"accept": true|false, "objections": [{{"where": "...", "issue": "...", "fix": "...", "blocking": true|false}}]}}"""


# read as the sender would, not as a bank's committee: letters and the like, and the everyday memo, plan or note (a one-page
# memo about an office move was sent back for a go/no-go date and a contingency section, and came out at 670 words with a
# lease date nobody gave, 24 December 2026)
OWN_READ = K.OWN_FACTS | {"memo", "plan", "document"}

OWN_REVIEW = """You read the finished {label} the user asked for, as the careful person who would send it. Judge it against the
user's REQUEST only: does it say what they asked, are the names, dates and figures they gave right, does it claim nothing they
did not say, and does it read naturally at a fitting length?
A detail the request does not give (a legal name, an address, a postcode, a clause or reference number) is the user's to add: a
field in square brackets is right, so never object to one, and never ask for a detail the request does not have. Do not ask for
legal points, clauses, sections or details the user did not ask for: the length they asked for (one page) comes first. Object only to what would embarrass the sender: a wrong fact, an
invented claim, a contradiction, a missing part of the request. Raise at most 4, each quoting the text with the exact fix.
Return JSON only: {{"accept": true|false, "objections": [{{"where": "...", "issue": "...", "fix": "...", "blocking": true|false}}]}}"""


def auto() -> bool:
    """The automatic hooks (a workbook job's brief, the finish gate's review) run only with the office gate on: the test
    suite turns the gate off, so no test reaches for a model by accident."""
    return on() and os.environ.get("MH_OFFICE_FINISH_GATE", "1") != "0"


BRIEF = {"brief": RP.TEXT, "assumptions": [RP.TEXT], "ask_user": [RP.TEXT]}
VERDICT = {"accept": RP.FLAG, "objections": [RP.item("issue", "where", "fix", blocking=RP.FLAG)]}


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
    if client is None or not model or not on() or not str(request).strip():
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


def _on_slide(shapes) -> list[str]:
    """What stands on a slide, in words: its text, the cells of its tables, its charts and pictures, groups opened."""
    out = []
    for sh in shapes:
        if sh.shape_type == 6:                              # a group
            out += _on_slide(sh.shapes)
        elif getattr(sh, "has_table", False) and sh.has_table:
            out.append("TABLE: " + " ; ".join(" | ".join(c.text.strip() for c in r.cells) for r in sh.table.rows))
        elif getattr(sh, "has_chart", False) and sh.has_chart:
            try:
                p = sh.chart.plots[0]
                out.append("CHART: " + "; ".join(f"{x.name}: " + ", ".join(f"{c} {v}" for c, v in zip(p.categories, x.values)) for x in p.series))
            except Exception:  # noqa: BLE001 - a chart kind python-pptx does not read: it is there
                out.append("CHART")
        elif sh.shape_type == 13:
            out.append("PICTURE")
        elif sh.has_text_frame:
            out.append(sh.text_frame.text.strip().replace("\n", " "))
    return out


def material(path: str) -> str:
    """What the MD reads of a finished file."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        from engines.sheets import review_digest
        return review_digest.digest(str(p), budget=22000)
    if ext == ".docx":
        from docx import Document
        d = Document(str(p))
        # in the order of the page: with every table at the end, the reader said "nothing appears under When we move" about a
        # memo whose dates stood in a table under that heading, and it was written again (24 December 2026)
        parts, i = [], 0
        for x in d.iter_inner_content():
            if hasattr(x, "rows"):
                i += 1
                parts.append(f"TABLE {i}:\n" + "\n".join(" | ".join(c.text.strip() for c in r.cells) for r in x.rows))
            else:
                pic = " (a picture or chart stands here)" if x._p.xpath(".//w:drawing | .//w:pict") else ""
                if x.text.strip() or pic:
                    parts.append(f"[{x.style.name}] {x.text}{pic}")
        return "\n".join(parts)[:22000]
    if ext == ".pptx":
        from pptx import Presentation
        out = []
        for n, s in enumerate(Presentation(str(p)).slides, 1):
            out.append(f"SLIDE {n}: " + " / ".join(x for x in _on_slide(s.shapes) if x))
        return "\n".join(out)[:22000]
    return ""


def review(client, model: str, path: str, request: str = "", brief: str = "", kind: str | None = None, project=None,
           task_id: str = "md-review") -> dict:
    """{"status", "accept", "objections": [{"where","issue","fix","blocking"}]}: the MD's read of the finished file."""
    out = {"status": "not_run", "accept": True, "objections": []}
    if client is None or not model or not on():
        return out
    try:
        from engines.review import personas as P
        office = K.office_of(str(path)) or "word"
        kind = kind or K.classify(request, office)
        label = (K.KINDS.get(kind) or K.KINDS["document"])["label"]
        d = _call(client, model, P.PERSONAS["md"]["who"] + " " + P.PERSONAS["md"]["voice"] + "\n\n" + REVIEW.format(label=label)
                  if kind not in OWN_READ else OWN_REVIEW.format(label=label),
                  f"REQUEST:\n{request[:3000]}\n\nYOUR BRIEF:\n{brief[:5000]}\n\nTHE MD'S STANDARD:\n{K.brief(kind)}\n\n"
                  f"{_context(project, kind)}THE FILE ({Path(path).name}):\n{material(path)}", task_id, VERDICT, 2000)
    except Exception:  # noqa: BLE001 - advice only
        return out
    obj = [{"where": str(o.get("where") or ""), "issue": str(o["issue"]), "fix": str(o.get("fix") or ""),
            "blocking": bool(o.get("blocking", True))} for o in d.get("objections") or [] if isinstance(o, dict) and o.get("issue")][:8]
    out.update(status="ok", objections=obj, accept=bool(d.get("accept")) and not any(o["blocking"] for o in obj))
    try:
        from engines.review import engagement as EG
        EG.note(project, "review", f"{Path(path).name}: " + ("accepted" if out["accept"] else "; ".join(o["issue"][:140] for o in obj[:4])), kind)
    except Exception:  # noqa: BLE001, S110
        pass
    return out


def fix_prompt(gate_fails: list[str], objections: list[dict], round_no: int) -> str:
    lines = [f"The MD sent this back (round {round_no}). Fix only these, keep everything else as it is, and say what you changed."]
    lines += [f"- [check] {f}" for f in gate_fails]
    lines += [f"- [{o['where'] or 'MD'}] {o['issue']} Fix: {o['fix']}" for o in objections if o["blocking"]]
    lines += [f"- (minor) [{o['where'] or 'MD'}] {o['issue']} Fix: {o['fix']}" for o in objections if not o["blocking"]]
    return "\n".join(lines)


def _gate(root, path: str) -> list[str]:
    from meshpool_harness import office_finish as OF
    p = Path(path)
    try:
        rel = str(p.relative_to(root))
    except ValueError:
        root, rel = p.parent, p.name
    r = OF.check_file(root, rel, render=False)
    return [f"[{x['rule']}] {x['message']}" for x in r["fails"] if x["scope"] == "content"]


# The graph: node -> (function name, next node by outcome). run() walks it; each node is a function of the state dict.
GRAPH = {"brief": {"next": "build"}, "build": {"next": "gate"}, "gate": {"next": "review"},
         "review": {"accept": "done", "revise": "build", "limit": "done"}}


def run(request: str, maker, client, model: str, office: str = "excel", kind: str | None = None, project=None,
        rounds: int = ROUNDS, gate=None) -> dict:
    """Walk GRAPH. maker(prompt) -> path of the file it built (called with the brief first, then with fix prompts only).
    Returns {"path", "kind", "accepted", "rounds", "history": [...], "brief", "open": [objections still standing]}."""
    root = Path(project or ".")
    gate = gate or (lambda p: _gate(root, p))
    st = {"request": request, "prompt": request, "path": "", "fails": [], "obj": [], "accepted": False, "round": 0,
          "history": [], "brief": "", "kind": kind or K.classify(request, office)}
    node = "brief"
    while node != "done":
        if node == "brief":
            res = plan(client, model, request, office, st["kind"], project)
            st["brief"] = res.get("brief", "")
            st["prompt"] = with_brief(request, res)
            st["history"].append({"node": "brief", "status": res["status"]})
        elif node == "build":
            st["path"] = maker(st["prompt"])
            st["round"] += 1
            st["history"].append({"node": "build", "round": st["round"]})
        elif node == "gate":
            st["fails"] = gate(st["path"])
            st["history"].append({"node": "gate", "fails": len(st["fails"])})
        elif node == "review":
            rv = review(client, model, st["path"], request, st["brief"], st["kind"], project)
            st["obj"] = rv["objections"]
            st["accepted"] = not st["fails"] and rv["accept"]
            st["history"].append({"node": "review", "status": rv["status"], "accept": st["accepted"], "objections": len(rv["objections"])})
            if st["accepted"]:
                node = GRAPH["review"]["accept"]
                continue
            if st["round"] >= rounds:
                node = GRAPH["review"]["limit"]
                continue
            st["prompt"] = fix_prompt(st["fails"], st["obj"], st["round"])
            node = GRAPH["review"]["revise"]
            continue
        node = GRAPH[node]["next"]
    return {"path": st["path"], "kind": st["kind"], "accepted": st["accepted"], "rounds": st["round"], "history": st["history"],
            "brief": st["brief"], "open": [] if st["accepted"] else st["obj"] + [{"where": "gate", "issue": f, "fix": "", "blocking": True} for f in st["fails"]]}
