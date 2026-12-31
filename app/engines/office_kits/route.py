"""office_find: a hash-table lookup from what the user asked for to the way to do it.

The same idea as the icon search: no model has to remember which of 30 tools, 150 skills and 20 checks applies. It
describes the task in a few words and gets back the route (tools in order), the skill to follow, the checks that must
pass and the mistakes to avoid. Three sources go into one inverted index (token -> {entry: weight}):

  * RECIPES below: the curated routes for deck and workbook work, each with its checks and pitfalls
  * every skill in defaults/skills (name and description from SKILL.md)
  * every agent tool of the kits and of forge (name and description)

find(query) tokenises the query, looks each token up in the table and sums the weights, so the cost of a lookup does not
grow with the catalogue.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parent.parent / "defaults" / "skills"

_STOP = set("a an and are as at be by for from how i in into is it me my of on or our please that the this to we what with you your "
            "can do need want make build create new use using file files".split())

RECIPES = [
    {"id": "deck-template-fill", "title": "Fill a supplied PowerPoint template (Path A)",
     "words": "deck slides presentation pptx potx template company master brand fill client design follow template attached "
              "corporate theme layouts fonts colours colors",
     "skill": "deck-template-fill",
     "route": ["deck_profile (template)", "deck_structure (keep, order, repeat slides)", "deck_search + deck_place (library parts)",
               "deck_profile + copy as baseline", "deck_idmap (see shape ids)", "deck_fill (spec by shape id)", "deck_check",
               "render and look at every slide"],
     "checks": "fitcheck --baseline, leftovers, integrity (theme, masters, layouts unchanged), overlaps --baseline, numbers, "
               "validate, deck gates, check_deck",
     "avoid": "drawing a deck from nothing; shrinking type to fit (cut words); keeping any sample text, Logo or Flag slot; "
              "numbers not in the user's files"},
    {"id": "deck-house-template", "title": "No template: build on the rebranded house template (Path B)",
     "words": "deck slides presentation executive consulting no template without template brand logo colour color house "
              "storyline pyramid mckinsey bcg bain",
     "skill": "deck-house-template",
     "route": ["house_template (keep slides, rehue, swap logo)", "deck_structure", "deck_search + deck_place", "deck_profile + baseline",
               "deck_fill", "deck_check", "render and compare with the house slide of the same archetype"],
     "checks": "same as template fill; no Xxxx text, Logo or Flag slot left",
     "avoid": "a slide generator drawing plain slides; leaving house placeholders"},
    {"id": "deck-edit-existing", "title": "Change slides in an existing deck",
     "words": "edit change update revise fix slide deck pptx text overflow overlap font chart number replace reword shorten",
     "skill": "deck-polish-review",
     "route": ["deck_check (what is wrong now)", "deck_idmap", "deck_fill on a copy", "deck_check again"],
     "checks": "fitcheck, overlaps, numbers, integrity against the original",
     "avoid": "changing the master or theme; editing the user's original"},
    {"id": "deck-table", "title": "Put a table on a slide (totals, units, alignment, size)",
     "words": "table tables slide deck pptx rows columns total subtotal totals add up units decimals format align aligned "
              "right numbers benchmark peer comparison financials years forecast heat grid",
     "skill": "deck-tables",
     "route": ["choose table or chart (skill deck-tables)", "make_deck with a table_focus slide, or add_table on a copy",
               "check_deck"],
     "checks": "P38 totals add up, P39 one unit and format per line, P40 rows and columns fit, P41 numbers right-aligned, "
               "P13 source line, P24 no blank cells",
     "avoid": "a total that is not the sum of its rows; $m beside $bn or 12% beside 8.5% in one column; "
              "left-aligned figures; N/A or blank cells; owner columns with holes"},
    {"id": "deck-library-piece", "title": "Find a slide part (chart, org chart, funnel, KPI row, timeline)",
     "words": "library piece component chart org chart funnel pyramid kpi metrics timeline icon diagram search find slide part layout",
     "skill": "deck-template-fill",
     "route": ["deck_search (category, text, scope)", "look at the thumbnail", "deck_place (x y w h on the slide's grid)"],
     "checks": "overlaps after placing", "avoid": "placing off the template's grid"},
    {"id": "excel-edit", "title": "Change an existing workbook safely",
     "words": "excel workbook model xlsx edit change update modify assumption input scenario what if formula cell sheet "
              "understand explain trace precedents",
     "skill": "excel-model-edit",
     "route": ["excel_map", "excel_trace (the cells you will touch)", "plan the change", "edit a copy", "excel_whatif or excel_diff",
               "excel_audit", "log what moved and by how much"],
     "checks": "no formula pasted over by a number, checks sheet still 1, no new errors, outputs that moved reported",
     "avoid": "editing the original; typing numbers over formulas; restructuring without mapping first"},
    {"id": "excel-whatif", "title": "What happens to the outputs if an input changes",
     "words": "what if sensitivity scenario impact change wacc growth margin rate price volume moved output effect",
     "skill": "excel-model-edit",
     "route": ["excel_map (find the input and the outputs)", "excel_whatif (Inputs!C8=0.12 ...) with watch cells"],
     "checks": "checks flag, new errors", "avoid": "judging from one cell; report every output that moved"},
    {"id": "excel-restyle", "title": "Make a model look like a company's template",
     "words": "template style format look colours colors font header input link company restyle brand workbook house style conditional "
              "formatting",
     "skill": "excel-model-edit",
     "route": ["excel_style (read the company workbook)", "excel_restyle (a copy; no formula or value touched)",
               "excel_audit with the style's colours"],
     "checks": "audit clean in the template's own input and link colours",
     "avoid": "adding conditional formatting where FORMATTING_AND_TEMPLATES.md does not call for it"},
    {"id": "dcf-company", "title": "Value a company with a DCF (its filings or the user's statements)",
     "words": "dcf discounted cash flow value valuation company listed ticker share price intrinsic statements filings annual "
              "report sec edgar fair value worth excel workbook",
     "skill": "finance-dcf-valuation",
     "route": ["fetch_financials (the audited statements, every printed line)", "research_pack",
               "build the workbook with a Python script (skill dcf-model)", "recalc_and_read until clean", "excel_cases", "excel_audit",
               "check_workbook"],
     "checks": "every statement total ties to the printed total, the balance sheet balances, no error cells",
     "avoid": "typed totals, a flat debt line, discounting free cash flow to the firm at the cost of equity"},
    {"id": "excel-build", "title": "Build a workbook or model of any kind",
     "words": "excel workbook model spreadsheet build budget forecast weekly cash liquidity unit economics subscription saas churn debt schedule loan "
              "credit property real estate project fund returns waterfall pricing sum of the parts tracker reconciliation low high case drivers",
     "skill": "excel-model",
     "route": ["say the question in one line and take the method that answers it (skill excel-model)", "read the files, with file, page and words for each figure",
               "build the smallest workbook that answers with a Python script and sheet.py (the answer first, sources beside the inputs, one column for a period, balances that roll)", "recalc_and_read until clean",
               "excel_cases when the result rests on assumptions (low, high and turning point for the reply)", "excel_audit"],
     "checks": "every input has a source or a reason and is read by a formula, each opening is the closing before it, checks that can fail",
     "avoid": "a sheet nobody asked for; a favourite template for every question; a typed opening balance; a result without what it depends on"},
    {"id": "excel-build-lbo", "title": "Build an LBO",
     "words": "lbo leveraged buyout sources uses debt schedule sweep irr moic returns private equity",
     "skill": "finance-buy-side-deal-analysis",
     "route": ["build the workbook with a Python script (skill excel-model)", "recalc_and_read until clean",
               "excel_cases", "excel_audit"],
     "checks": "sources equal uses, debt schedule balances, returns tie", "avoid": "circular references without a switch"},
    {"id": "excel-three-statement", "title": "Three-statement model",
     "words": "three statement income balance cash flow forecast integrated model historicals ratios",
     "skill": "finance-three-statement-model",
     "route": ["excel_map on any supplied workbook", "build with the sheets engine", "check_workbook", "excel_cases", "excel_audit"],
     "checks": "balance sheet balances every year, cash ties, no plugs", "avoid": "forecasting before the historicals tie to the source"},
    {"id": "excel-audit", "title": "Review or audit a model",
     "words": "audit review check errors broken hardcode hardcoded formula consistency link volatile validate integrity quality",
     "skill": "excel-model-edit",
     "route": ["excel_map", "excel_audit", "check_workbook", "excel_trace on each finding"],
     "checks": "errors, broken rows, hardcodes, colours, formats, links, volatile and unsupported functions, checks flag",
     "avoid": "fixing in the original"},
    {"id": "excel-compare", "title": "What changed between two versions",
     "words": "compare diff difference versions changed old new before after version control reconcile",
     "skill": "excel-model-edit",
     "route": ["excel_diff (old, new, values)"], "checks": "formulas replaced by numbers are the commonest damage",
     "avoid": "comparing by eye"},
]


def _tokens(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if w in _STOP or len(w) < 2:
            continue
        for suf in ("ing", "ed", "es", "s"):
            if w.endswith(suf) and len(w) - len(suf) >= 3:
                w = w[: -len(suf)]
                break
        out.append(w)
    return out


def _skill_entries() -> list[dict]:
    out = []
    if not SKILLS.is_dir():
        return out
    for d in sorted(SKILLS.iterdir()):
        f = d / "SKILL.md"
        if not f.is_file():
            continue
        head = f.read_text(encoding="utf8", errors="replace")[:1500]
        m = re.search(r"^description:\s*(.+)$", head, re.M)
        out.append({"id": f"skill:{d.name}", "kind": "skill", "title": d.name, "words": "", "desc": (m.group(1).strip() if m else "")})
    return out


def _tool_entries() -> list[dict]:
    out = []
    try:
        from engines.office_kits.tools import TOOLS
        for k, v in TOOLS.items():
            out.append({"id": f"tool:{k}", "kind": "tool", "title": k, "words": k.replace("_", " "), "desc": v[1]})
    except Exception:  # noqa: BLE001
        out = []
    return out


@lru_cache(maxsize=1)
def _index():
    """(entries by id, postings): token -> {entry id: weight}."""
    entries: dict[str, dict] = {}
    for r in RECIPES:
        entries[r["id"]] = dict(r, kind="recipe", desc="")
    for e in _skill_entries() + _tool_entries():
        entries[e["id"]] = e
    post: dict[str, dict[str, float]] = {}
    for eid, e in entries.items():
        for field, w in (("words", 3.0), ("title", 2.0), ("desc", 1.0)):
            for t in set(_tokens(e.get(field, ""))):
                post.setdefault(t, {})
                post[t][eid] = max(post[t].get(eid, 0.0), w) if field != "words" else post[t].get(eid, 0.0) + w
    return entries, post


def find(query: str, limit: int = 3) -> list[dict]:
    entries, post = _index()
    score: dict[str, float] = {}
    n = len(entries)
    for t in set(_tokens(query)):
        idf = 1.0 + math.log(n / max(1, len(post.get(t, {}))))          # a word in few entries says more than a common one
        for eid, w in post.get(t, {}).items():
            score[eid] = score.get(eid, 0.0) + w * idf
    bonus = {"recipe": 1.5, "skill": 0.3, "tool": 0.0}
    ranked = sorted(score, key=lambda i: -(score[i] + bonus.get(entries[i]["kind"], 0)))
    return [dict(entries[i], score=round(score[i], 1)) for i in ranked[:limit * 3]]


def _skill_body(name: str, limit: int = 3500) -> str:
    f = SKILLS / name / "SKILL.md"
    if not name or not f.is_file():
        return ""
    t = f.read_text(encoding="utf8", errors="replace")
    t = t.split("---", 2)[2] if t.startswith("---") and t.count("---") >= 2 else t
    t = t.strip()
    return t if len(t) <= limit else t[:limit].rsplit("\n", 1)[0] + "\n..."


def _workflow_extract(limit: int = 7000) -> str:
    """The deck workflow's rules every deck follows: the standing rules, the never list, the failure modes and done-means
    (engines/office_kits/deck/DECK_WORKFLOW.md has the whole workflow; its path is printed for the agent to read)."""
    f = Path(__file__).resolve().parent / "deck" / "DECK_WORKFLOW.md"
    if not f.is_file():
        return ""
    text = f.read_text(encoding="utf8", errors="replace")
    keep = []
    for head in ("### Standing rules from the user", "### Never", "## 5. Failure modes", "## 7. Done means"):
        i = text.find(head)
        if i < 0:
            continue
        j = text.find("\n#", i + 5)
        keep.append(text[i: j if j > 0 else len(text)].strip())
    out = "\n\n".join(keep)
    out = out if len(out) <= limit else out[:limit].rsplit("\n", 1)[0] + "\n..."
    return out + f"\n\nThe whole workflow, step by step: {f}"


def office_find(query: str, limit: int = 3) -> tuple[str, bool]:
    """Describe the task in a few words; get the route, the skill, the checks and the pitfalls."""
    if not (query or "").strip():
        return "Say what you want to do in a few words, e.g. \"fill the attached client template with this report\".", True
    hits = find(query, limit)
    if not hits:
        return "No match. Try other words (deck, template, workbook, DCF, what-if, audit, restyle).", False
    lines = []
    recipes = [h for h in hits if h["kind"] == "recipe"][:limit]
    for h in recipes:
        lines.append(f"## {h['title']}  [{h['id']}]")
        lines.append(f"Skill: {h['skill']} (follow it)")
        lines.append("Route: " + " -> ".join(h["route"]))
        lines.append(f"Checks that must pass: {h['checks']}")
        lines.append(f"Avoid: {h['avoid']}")
        lines.append("")
    if recipes:                                           # the skill itself, so the agent need not find a file to follow it
        body = _skill_body(recipes[0].get("skill", ""))
        if body:
            lines.append(f"### The procedure ({recipes[0]['skill']}), follow it:\n{body}\n")
        if str(recipes[0].get("skill", "")).startswith("deck"):
            wf = _workflow_extract()
            if wf:
                lines.append("### Deck workflow rules (every deck, no exceptions):\n" + wf + "\n")
    rest = [h for h in hits if h["kind"] != "recipe"][:limit * 2]
    if rest:
        lines.append("Also relevant: " + "; ".join(f"{h['kind']} {h['title']}" for h in rest))
    return "\n".join(lines).strip(), False
