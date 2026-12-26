"""Clarity pass: the maker's own second look reads every line the reader will see and rewrites only the ones that are not
clear on first read. It never changes the facts: a rewrite is kept only when every number, footnote marker and the
bold markup survive and it is no longer than the line it replaces.

Model chain (first that answers wins): the main writing model, then the role "write" and the configured one
(core/models.py reviewer_models: never a built-in name; models the endpoint is remembered to lack are left out; none
left: the pass is skipped with a note and nothing is called). One batched call per deck (or per repaired set of slides).
"""
from __future__ import annotations

import re
import uuid

TEXT_KEYS = {"title", "title_right", "text", "lead", "action", "detail", "intro"}
# "label" is not sent: a tile's or a row's label ("2026 plan EBITDA", "Initial public offering") is a fragment by
# design, and the editor "fixed" it into "2026 plan EBITDA is" (live brand deck)
# a slide's subtitle ("Revenue, $M, 2021 to 2025") and a panel's title ("EV / EBITDA (x)") are labels, not sentences:
# the rubric's "subject and verb" turned them into "Revenue, $M, 2021 to 2025 is shown" (live IC deck)
LIST_KEYS = {"bullets", "milestones"}            # lists whose plain strings are reader-facing lines
SKIP_KEYS = {"source", "prov", "notes", "table", "chart", "id", "node", "archetype", "icon", "tags", "exhibit_unit",
             "footnotes", "firm", "date", "columns"}

RUBRIC = """You are the senior editor at a top strategy firm. Each line below will appear on a board slide. Make every
line clear to a smart reader who was not in the room, on first read:
- plain English, a concrete subject and verb; say who does what;
- no jargon or buzzwords (leverage, unlock, go-forward, robust, best-in-class, synergise, value creation as filler);
- no ambiguity: no dangling "this"/"it", no unexplained abbreviations (EPS, EV, GW, $B, % are fine);
- sound like a person wrote it: no hype, no filler openers, no stacked dashes or semicolons;
- keep EVERY number, unit, name and claim exactly as written; never add or drop a fact;
- keep **bold** markup around the same key phrase and keep ^1-style footnote markers;
- same length or shorter; a title stays one sentence with a verb.
Most lines are already fine: change only a line a reader would stumble on (expect to change about one in five),
and keep the author's voice and emphasis. Return JSON {"edits": [{"id": "<id>", "issue": "<= 8 words",
"text": "<rewrite>"}]} with only the lines you changed."""

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers(t: str) -> list[str]:
    return sorted(n.replace(",", "") for n in _NUM.findall(t))


def _markers(t: str) -> list[str]:
    return sorted(re.findall(r"\^\w+", t))


def _walk(obj, path, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in SKIP_KEYS or str(k).startswith("_") or k == "alternatives":   # the planner's own notes
                continue
            p = path + [k]
            if k == "title" and len(path) > 1:                 # a panel's or part's title is a label
                continue
            if k in TEXT_KEYS and isinstance(v, str) and v.strip():
                out.append((p, v))
            elif k in LIST_KEYS and isinstance(v, list):
                for i, x in enumerate(v):
                    if isinstance(x, str) and x.strip():
                        out.append((p + [i], x))
                    else:
                        _walk(x, p + [i], out)
            elif isinstance(v, (dict, list)):
                _walk(v, p, out)
    elif isinstance(obj, list):
        for i, x in enumerate(obj):
            _walk(x, path + [i], out)


def lines(slides: list[dict], only: set[int] | None = None) -> list[tuple[str, list, str]]:
    """Reader-facing lines as (id, path, text). Data (tables, charts), sources and notes are not touched."""
    out = []
    for si, s in enumerate(slides):
        if only is not None and si not in only:
            continue
        found: list = []
        _walk(s, [], found)
        if s.get("archetype") in ("cover", "section_divider", "agenda", "appendix_divider", "end"):
            found = [(p, t) for p, t in found if p != ["title"]]     # a cover title is a name, not a sentence
        for k, (p, t) in enumerate(found):
            out.append((f"s{si + 1}.{k}", [si] + p, t))
    return out


def acceptable(old: str, new: str) -> str | None:
    """None when the rewrite is safe to use; otherwise why it was rejected."""
    if not new or not new.strip():
        return "empty"
    if _numbers(old) != _numbers(new):
        return "numbers changed"
    from .whitespace import PLACEHOLDER
    if len(PLACEHOLDER.findall(new)) > len(PLACEHOLDER.findall(old)):
        return "a placeholder was added"
    if _markers(old) != _markers(new):
        return "footnote markers changed"
    if ("**" in old) != ("**" in new):
        return "bold markup changed"
    if len(new.split()) > max(len(old.split()) * 1.1, len(old.split()) + 2):
        return "longer than the original"
    if re.search(r"\b(?:is|are|was|were|the|a|an|of|to|and|or|with|for|by|in|on|at|from|that|which)\W*$", new.strip(),
                 re.I) and not re.search(r"\b(?:is|are|was|were|the|a|an|of|to|and|or|with|for|by|in|on|at|from|that|"
                                         r"which)\W*$", old.strip(), re.I):
        return "the rewrite ends on a dangling word"
    if re.search(r"\b(?:is|are) (?:shown|displayed|presented|depicted)\b", new, re.I) and not \
            re.search(r"\b(?:is|are) (?:shown|displayed|presented|depicted)\b", old, re.I):
        return "a label was turned into a sentence"
    return None


def _set(slides, path, value):
    obj = slides
    for k in path[:-1]:
        obj = obj[k]
    obj[path[-1]] = value


def review(slides: list[dict], client, only: set[int] | None = None, main_model: str | None = None,
           task_id: str = "clarity", seen: set | None = None) -> dict:
    """Edit `slides` in place. Returns a report: model used, lines checked, changed, rejected (with reasons). seen: the lines read
    before in this build, kept by the caller; they are not read, or paid for, again."""
    seen = set() if seen is None else seen
    items = [x for x in lines(slides, only) if x[2].strip() not in seen]
    if not items:
        return {"model": None, "checked": 0, "changed": 0, "edits": [], "rejected": []}
    from meshpool_harness.core.models import reviewer_models
    chain = reviewer_models(main_model)
    if not chain:
        return {"model": None, "checked": len(items), "changed": 0, "edits": [], "rejected": [], "status": "not_run",
                "errors": ["skipped: no reviewer model on this endpoint"]}
    errors: list[str] = []

    def one(batch):
        payload = "\n".join(f"{i}: {t}" for i, _, t in batch)
        for m in chain:
            try:
                r = client.chat(model=m, messages=[{"role": "system", "content": RUBRIC},
                                                   {"role": "user", "content": payload + f"\n<run id=\"{uuid.uuid4().hex[:8]}\"/>"}],
                                max_tokens=6000, temperature=0.2, task_id=task_id, role="verifier",
                                extra={"response_format": {"type": "json_object"}})
                txt = r["choices"][0]["message"].get("content") or "{}"
                from engines.forge.build import _settled, loads_lenient
                data = _settled(loads_lenient(txt[txt.find("{"): txt.rfind("}") + 1]))
                if isinstance(data.get("edits"), list):
                    return m, data["edits"]
            except Exception as e:  # model missing on the gateway, timeout, bad JSON: try the next one
                errors.append(f"{m}: {type(e).__name__}")
        return None, []
    from concurrent.futures import ThreadPoolExecutor
    batches = [items[k:k + 30] for k in range(0, len(items), 30)]      # parallel batches: one deck in ~20 s
    with ThreadPoolExecutor(min(6, len(batches))) as ex:
        results = list(ex.map(one, batches))
    models = [m for m, _ in results if m]
    if not models:
        return {"model": None, "checked": len(items), "changed": 0, "edits": [], "rejected": [],
                "status": "not_run", "errors": errors}
    used = max(set(models), key=models.count)
    seen.update(t.strip() for batch, (m, _) in zip(batches, results) if m for _, _, t in batch)
    by_id = {i: (p, t) for i, p, t in items}
    edits, rejected = [], []
    for e in [x for _, es in results for x in es]:
        if not isinstance(e, dict) or e.get("id") not in by_id:
            continue
        path, old = by_id[e["id"]]
        new = str(e.get("text") or "").strip()
        if new == old.strip():
            continue
        why = acceptable(old, new)
        if why:
            rejected.append({"id": e["id"], "old": old, "new": new, "why": why})
            continue
        _set(slides, path, new)
        seen.add(new)
        edits.append({"id": e["id"], "issue": e.get("issue", ""), "old": old, "new": new})
    return {"model": used, "checked": len(items), "changed": len(edits), "edits": edits, "rejected": rejected,
            "errors": errors}
