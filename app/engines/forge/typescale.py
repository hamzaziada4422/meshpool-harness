"""Hold each text role to the density mode's number of font sizes (validator rule P4).

The renderer picks sizes slide by slide (the density scale, growing short text, shrinking long text to fit), so a
deck can end up with seven body sizes where a reader sees noise. After the deck is saved this pass measures it the
way the validator does and, for any role over its cap, keeps the smallest size plus the others that cost the text least
and moves every other size DOWN to the nearest kept one. Text never gets larger, so nothing that fitted can overflow."""
from __future__ import annotations

from collections import Counter

ROLES = ("body", "subtitle", "footnote")


def _plan(m: dict, R: dict) -> dict:
    """{(mode, role): {size: new_size}} for every role over its cap."""
    import re
    from .validate_pptx import slide_density
    caps = R["fonts"].get("max_sizes_per_role_by_density") or {}
    tag_re = re.compile(R["density"].get("mode_regex") or r"density:([a-z]+)")
    for s in m["slides"]:                                 # the mode the validator holds each slide to
        s["density"] = slide_density(s, R, None) if tag_re.search(s.get("name") or "") else None
    seen: dict = {}
    for s in m["slides"]:
        for role, c in (s.get("font_sizes") or {}).items():
            if role in ROLES:
                seen.setdefault((s.get("density"), role), Counter()).update(c)
    plan = {}
    for (mode, role), c in seen.items():
        cap = (caps.get(mode) or {}).get(role, R["fonts"]["max_sizes_per_role"])
        sizes = sorted(c)
        if len(sizes) <= cap or cap < 1:
            continue
        floor = (R.get("text_fit") or {}).get("min_body_pt", 0) if role == "body" else 0
        base = {sizes[0]} | ({min(z for z in sizes if z >= floor)} if floor and any(z >= floor for z in sizes) else set())
        if role == "body" and sizes[-1] >= 24:            # a figure set large (36 pt over its label) stays large: with
            base.add(sizes[-1])                           # many sizes in the deck it was set down to the text beside it
        # the smallest size and the smallest legal one stay: a size moved down never lands under the floor (13 pt
        # mapped to an 11 pt caption was skipped, and the deck kept eight body sizes)
        keep = base | _least_shrink(c, base, max(0, cap - len(base)))
        plan[(mode, role)] = {z: max(k for k in keep if k <= z) for z in sizes if z not in keep}
    return plan


def _least_shrink(c: Counter, base: set, k: int) -> set:
    """The k other sizes that together take the fewest points off the deck's text. The most used ones could all sit at
    the small end, and the large type of a short page then fell from 15 to 12 pt on a half-empty body."""
    from itertools import combinations
    rest = sorted(set(c) - base, key=lambda z: (-c[z], -z))[:14]
    if k >= len(rest):
        return set(rest)

    def lost(keep) -> float:
        kept = base | set(keep)
        return sum(n * (z - max(v for v in kept if v <= z)) for z, n in c.items() if z >= min(kept))
    return set(min(combinations(rest, k), key=lambda t: (round(lost(t), 3), [-z for z in t])))


def harmonize(path: str) -> int:
    """Rewrite run sizes in place; returns how many runs changed (0 when every role is within its cap)."""
    from pptx import Presentation
    from pptx.util import Pt
    from .common import load_rules
    from .measure_pptx import measure
    R = load_rules()["pptx"]
    m = measure(path)
    plan = _plan(m, R)
    if not plan:
        return 0
    prs = Presentation(path)
    changed = 0

    def walk(shapes):
        for sh in shapes:
            yield sh
            if sh._element.tag.endswith("}grpSp"):       # group (shape_type raises for a shape with no geometry)
                yield from walk(sh.shapes)

    tf = R["text_fit"]
    for rec, slide in zip(m["slides"], prs.slides):
        roles = {x["id"]: x["role"] for x in rec.get("shapes", [])}
        body_floor = (tf.get("min_dense_pt", tf["min_body_pt"]) if rec.get("archetype") in tf.get("dense_archetypes", [])
                      else tf["min_body_pt"])
        floor = {"footnote": tf["min_footnote_pt"]}
        for sh in walk(slide.shapes):
            # measure counts a shape it later infers to be a title as body text
            role = {"footer": "footnote", "title_inferred": "body"}.get(roles.get(sh.shape_id), roles.get(sh.shape_id))
            mp = plan.get((rec.get("density"), role))
            if not mp or not sh.has_text_frame:
                continue
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    if r.font.size is None:
                        continue
                    new = mp.get(round(r.font.size.pt, 2)) or mp.get(r.font.size.pt)
                    if new and new < floor.get(role, body_floor) <= r.font.size.pt:
                        continue                         # never push legal text below the minimum (P5)
                    if new:
                        r.font.size = Pt(new)
                        changed += 1
    if changed:
        prs.save(path)
    return changed
