"""The writing rules every deck prompt and the checker share, generated from rules.yaml, and a cheap deterministic
pre-check of each written slide (Dec 2026 audit: rules the checker enforced after the fact were missing from the
prompts or contradicted them, so the repair rounds spent model calls teaching the writer what it could have been told).

- block(density, archetype): one compact WRITING RULES block (the P21 banned phrases, the P10 word and bullet caps for
  the slide's archetype in the deck's density mode, the P11 title rule, the clarity rubric and chart honesty) for the
  storyline planner, every slide writer and the repair and re-plan prompts. Its numbers come from rules.yaml, the
  file validate_pptx reads, so a prompt and the checker can never disagree.
- autofix(slide): what can be fixed in code without a model (an exclamation mark, an em dash, a filler opener such as
  "Moreover,", a run of capitals, a full stop at the end of a title).
- precheck(slide): what is left that the checker will flag (banned phrases, the title rule, the caps) plus the clarity
  rules a model must fix (a dangling "this", an abbreviation nobody spelled out, hedging, a chart without its unit).
  build.py runs both on every written slide and asks the writer once more, in one targeted call, before the draw.
- figure_sheet(plan): the figures the storyline already fixed, given to every slide writer so the slides agree.
- unplotted(slide) / move_unplotted(slide): the figures a chart slide's title and body quote that its chart does not
  plot (the checker's own P14 rule, read on the slide JSON), and the bullets that quote them moved to the footnotes
  in code. Live run, Dec 2026: a funding slide quoted $6.8M, $71.4M and $16M beside a chart of company counts; the
  pre-check did not know P14, so nothing asked before the draw, and six rewrites kept the bullets.
- tables: autofix pads a table line shown to mixed decimals; precheck states the table checks (P38 totals, P39 units
  and formats, P40 size, table_check.py) on the slide JSON, so a wrong total is fixed before the draw.
"""
from __future__ import annotations

import copy
import re
import threading
from meshpool_harness.core.swallowed import swallowed

_LOCK = threading.RLock()        # note() may start the counts (reset) while it holds it
_STATS: dict = {}
_RULES: dict = {}

# archetypes whose title is not an action title (rules.yaml titles.exempt_archetypes, plus the engine's own pages)
_NO_TITLE_RULE = {"cover", "section_divider", "agenda", "appendix_divider", "end", "closing"}

# Abbreviations a board reader knows; anything else in capitals must be spelled out once or appear in the user's words
# or the facts.
COMMON_ABBR = set("""AI API AR ARPU ARR B2B B2C BPS CAGR CAPEX CEO CFO CHRO CIO CMO CO2 COO CPI CRM CTO DCF EBIT EBITDA EBITDAR
EM EPS ERP ESG EU EV EVS FCF FDI FTE FX FY GBP GCC GDP GHG GM GW GWH HQ HR ID IPO IRR IT KPI KPIS KWH LBO LTM LTV M&A MENA
MW MWH NATO NPS NPV NTM OECD OEM OPEX P&L PE PPP Q1 Q2 Q3 Q4 R&D RFP ROA ROCE ROE ROI ROIC SAM SEC SKU SKUS SME SMES SOM
TAM TV TWH UAE UK UN US USA USD EUR EGP SAR AED JPY CNY CHF INR VAT VC WACC YTD OK PDF CSV IOT SAAS AUM NAV LP GP""".split())
_ROMAN = re.compile(r"^(?:I{1,3}|IV|V|VI{0,3}|IX|X{1,3})$")

_SKIP = {"notes", "prov", "title_prov", "id", "node", "archetype", "icon", "layout", "_viz", "alternatives", "chart",
         "calcs", "options", "evidence", "section_icon", "_design", "form", "kind", "unit", "highlight", "density",
         "look", "dashes", "needs", "intent", "visual", "exhibit", "_qa", "qa", "fixed", "logo", "image", "url"}
_NOT_BODY = {"title", "source", "footnotes", "subtitle", "tags", "date", "firm", "section", "section_no", "tracker",
             "table", "title_right"}

_FILLER_OPENERS = re.compile(r"(?i)(^|(?<=[.;:!?]\s))(?:moreover|furthermore|in conclusion|additionally|"
                             r"it is important to note that|it's important to note that|importantly)\s*,?\s+")
_CAPS_RUN = re.compile(r"(?:\b[A-Z]{6,}\b[\s,]+){2,}\b[A-Z]{6,}\b")
_DANGLING = re.compile(r"(?:^|[.;:!?]\s+)(This|That|These|Those|It)\s+(?:is|are|was|were|means|shows|suggests|implies|"
                       r"matters|reflects|drives|leads|makes|creates|will|would|could|can|helps|explains)\b")
_HEDGE = re.compile(r"(?i)\b(perhaps|arguably|somewhat|potentially|possibly|it seems|seems to|appears to|"
                    r"could potentially|may potentially|to some extent)\b")
_ABBR = re.compile(r"(?<![\w&$])([A-Z][A-Z0-9&]{1,5})(?:s)?(?![\w&])")
_HARD = ("[P21]", "[P11]", "[P10]", "[P14]", "[P38]", "[P39]", "[P40]")


def reset() -> None:
    """A new build: the pre-check's counts start again."""
    with _LOCK:
        _STATS.clear()
        _STATS.update(slides=0, found=0, autofixed=0, retried=0, retry_fixed=0, left=0)


def stats() -> dict:
    with _LOCK:
        return dict(_STATS)


def _rules(rules: dict | None = None) -> dict:
    if rules and isinstance(rules.get("pptx"), dict):
        return rules
    if not _RULES:
        from engines.forge.common import load_rules
        _RULES.update(load_rules())
    return _RULES


def _mode(density: str | None) -> str:
    return {"present": "present", "balanced": "balanced"}.get(str(density or "read"), "read")


def banned(rules: dict | None = None) -> list[str]:
    return [b for b in (_rules(rules)["pptx"].get("language") or {}).get("banned_phrases") or [] if b]


def _banned_words(rules: dict | None = None) -> list[str]:
    """The banned list as the prompt shows it: a regular-expression entry in plain words."""
    out = []
    for b in banned(rules):
        if b.startswith("re:"):
            if "leverag" in b:
                out.append("leverage as a verb (net leverage 3.0x is fine)")
            continue
        out.append(b)
    return out


def _ban_re(rules: dict | None = None):
    ban = banned(rules)
    if not ban:
        return None
    return re.compile(r"(?i)(?<![\w-])(" + "|".join(b[3:] if b.startswith("re:") else re.escape(b) for b in ban)
                      + r")(?![\w-])")


def title_rule(rules: dict | None = None) -> str:
    """The one title rule every prompt states, with the checker's numbers (rules.yaml titles, P11)."""
    t = _rules(rules)["pptx"]["titles"]
    return (f"Titles: one full sentence with a verb that states the slide's takeaway (an action title, never a topic "
            f"label), at most {t['max_words']} words and at most {t['max_lines']} lines on the page, no full stop; the "
            "number in the title when the point is a number.")


def caps(density: str | None, archetype: str | None, rules: dict | None = None) -> tuple[int, int]:
    """(body words, bullets) the checker allows on a slide of this archetype in this density mode (P10)."""
    from engines.forge.validate_pptx import density_caps
    D = density_caps(_rules(rules)["pptx"], _mode(density))
    return (int((D.get("by_archetype") or {}).get(archetype or "", D["max_body_words"])),
            int((D.get("bullets_by_archetype") or {}).get(archetype or "", D["max_bullets"])))


CLARITY = ("Clarity (the editor's rubric): plain English, a concrete subject and verb, say who does what; no dangling "
           "\"this\" or \"it\" (name the thing); no abbreviation a board reader may not know unless spelled out once "
           "(EPS, EV, EBITDA, $bn and % are fine); no hedging (perhaps, arguably, somewhat, potentially, it seems); no "
           "hype, no filler openers, no stacked dashes.")
CHARTS = ("Charts are honest: bars start at zero, one measure in one unit per chart, the unit and the axes labelled, the "
          "same period type throughout. On a slide with a chart, the title and body quote only figures the chart plots "
          "(or reads off it: a change, a share, a total); a sourced figure it does not plot goes in \"footnotes\" or "
          "on another slide.")


def block(density: str | None = "read", archetype: str | None = None, rules: dict | None = None,
          deck: bool = False) -> str:
    """The WRITING RULES block. archetype: the slide's own caps only (a slide writer or a repair); deck=True: the caps
    of the archetypes a deck uses most (the planner and the whole-deck writer); neither: no caps."""
    R = _rules(rules)
    L = R["pptx"].get("language") or {}
    lines = ["WRITING RULES (the checker applies exactly these; a slide that breaks one is sent back):",
             "- Never use: " + ", ".join(f'"{w}"' for w in _banned_words(R)) + "."]
    no = []
    if L.get("forbid_exclamation", True):
        no.append("no exclamation marks")
    if L.get("forbid_em_dash", True):
        no.append("no em dashes")
    no.append(f"no runs of capitals for emphasis (at most {int(L.get('max_caps_words', 2))} long words in capitals)")
    lines.append("- " + "; ".join(no) + "; sentence case.")
    lines.append("- " + title_rule(R))
    if archetype:
        w, b = caps(density, archetype, R)
        lines.append(f"- This slide ({archetype}, {_mode(density)} density): at most {w} words of body text and at most "
                     f"{b} bullets, outside the title, source and notes; detail goes in the notes.")
    elif deck:
        from engines.forge.validate_pptx import density_caps
        D = density_caps(R["pptx"], _mode(density))
        ba = D.get("by_archetype") or {}
        common = [a for a in ("executive_summary", "exhibit_argument", "grid", "table_focus", "closing") if a in ba]
        lines.append(f"- Body text per slide ({_mode(density)} density): at most {D['max_body_words']} words and "
                     f"{D['max_bullets']} bullets by default; " + ", ".join(f"{a} {ba[a]}" for a in common) + " words.")
    lines.append("- " + CLARITY)
    lines.append("- " + CHARTS)
    return "\n".join(lines)


# ---- the deterministic pre-check ------------------------------------------------------------------------------------
def _walk(node, key: str = "", path: tuple = ()):
    """(path, key, text) for every reader-facing string of a slide."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k in _SKIP or str(k).startswith("_"):
                continue
            yield from _walk(v, k, path + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, key, path + (i,))
    elif isinstance(node, str) and node.strip():
        yield path, key, node


def _set(node, path: tuple, value: str) -> None:
    for p in path[:-1]:
        node = node[p]
    node[path[-1]] = value


def _body_words(slide: dict) -> int:
    n = 0
    for path, _, t in _walk(slide):
        if path and path[0] in _NOT_BODY:
            continue
        n += len(t.split())
    return n


def _bullets(slide) -> int:
    n = 0
    if isinstance(slide, dict):
        for k, v in slide.items():
            if k in _SKIP or k == "table":
                continue
            if k == "bullets" and isinstance(v, list):
                n += len(v)
            elif isinstance(v, (dict, list)):
                n += _bullets(v)
    elif isinstance(slide, list):
        n += sum(_bullets(x) for x in slide)
    return n


def plain_units(text: str) -> str:
    """A title's short forms in words (0.0.39, the deck method: "percentage points" in sentences, so nobody reads 1.2
    points as 1.2%; "3.5 times" and "compared with" in sentences, "pp", "3.5x" and "vs." only in labels)."""
    def pts(m):
        n = m.group(1)
        return f"{n} percentage point" + ("" if n in ("1", "1.0") else "s")
    t = re.sub(r"(?<![\w.])([+-]?\d+(?:\.\d+)?)\s?(?:pp|ppt|ppts|p\.p\.)(?![\w])", pts, text)
    t = re.sub(r"(?<![\w.])([+-]?\d+(?:\.\d+)?)\s?(?:bps|bp)(?![\w])",
               lambda m: f"{m.group(1)} basis point" + ("" if m.group(1) == "1" else "s"), t)
    t = re.sub(r"(?<![\w.])(\d+(?:\.\d+)?)\s(points?)(?!\w)(?<!percentage points)",
               lambda m: pts(m), t) if not re.search(r"(?i)percentage|basis|score|index|net promoter|nps", t) else t
    t = re.sub(r"(?<![\w.$€£])(\d+(?:\.\d+)?)x(?![\w])", lambda m: f"{m.group(1)} times", t)
    t = re.sub(r"(?i)(?<!\w)vs\.?(?=\s)", "compared with", t)
    return t


def autofix(slide: dict, rules: dict | None = None) -> list[str]:
    """Fix in place what needs no model; returns what was changed."""
    done: list[str] = []
    if not isinstance(slide, dict):
        return done
    for path, key, t in list(_walk(slide)):
        new = t
        new = re.sub(r"!(?=\s|$)", ".", new)
        new = re.sub(r"\s*—\s*", ", ", new)
        new = _FILLER_OPENERS.sub("\x00", new)            # the opener goes; the word after it starts the sentence
        new = re.sub(r"\x00(\w)", lambda m: m.group(1).upper(), new).replace("\x00", "")
        new = _CAPS_RUN.sub(lambda m: m.group(0).lower() if m.start() else m.group(0).capitalize(), new)
        if key == "title" and len(path) == 1:
            new = re.sub(r"(?<![.])(?<!\b[A-Z])\.\s*$", "", new)     # not "U.S." or an ellipsis
            new = plain_units(new)
        new = re.sub(r",\s*,", ",", new).strip() if new != t else new
        if new != t:
            _set(slide, path, new)
            done.append(f"{'.'.join(map(str, path))}: {t[:40]!r} -> {new[:40]!r}")
    from engines.forge import table_check as TC        # "12%" beside "8.5%" in a table line becomes "12.0%" (P39)
    for tb in TC.raw_tables(slide):
        try:
            done += [f"table decimals: {x}" for x in TC.pad_decimals(tb)]
        except Exception as e:  # noqa: BLE001 - a table code cannot pad is left for the pre-check to name
            swallowed(e, "engines.forge.writer_rules.autofix")
    return done


def precheck(slide: dict, density: str | None = "read", rules: dict | None = None, known: str = "") -> list[str]:
    """What the checker (and the editor) would flag on this slide, as instructions for the writer. Tags: [P21]
    language, [P11] title, [P10] caps (the checker's own rules: these trigger the targeted retry), [clarity] and
    [chart] (ride along with a retry)."""
    if not isinstance(slide, dict):
        return []
    R = _rules(rules)
    arch = str(slide.get("archetype") or "")
    out: list[str] = []
    ban = _ban_re(R)
    hits, abbr, dangling, hedges = set(), set(), [], set()
    known_up = known or ""
    defined = set(re.findall(r"\(([A-Z][A-Z0-9&]{1,5})s?\)", " ".join(t for _, _, t in _walk(slide))))
    for path, key, t in _walk(slide):
        if ban:
            hits |= {m.group(1).lower() for m in ban.finditer(t)}
        if "!" in t and re.search(r"!(\s|$)", t):
            out.append(f"[P21] {'.'.join(map(str, path))}: an exclamation mark; state it plainly")
        if _CAPS_RUN.search(t):
            out.append(f"[P21] {'.'.join(map(str, path))}: words in capitals for emphasis; use sentence case")
        if key in ("source", "footnotes") or (path and path[0] in ("source", "footnotes")):
            continue
        for m in _ABBR.finditer(t):
            a = m.group(1)
            if a in COMMON_ABBR or a.upper() in COMMON_ABBR or _ROMAN.match(a) or a in defined or len(a) >= 6 \
                    or re.fullmatch(r"[A-Z]\d+|\d+[A-Z]|Q[1-4]|H[12]|FY\d*", a):
                continue
            if known_up and re.search(r"(?<![A-Za-z])" + re.escape(a) + r"(?![A-Za-z])", known_up):
                continue
            abbr.add(a)
        if _DANGLING.search(t) and (key == "title" or key in ("text", "lead", "takeaway", "bullets", "detail")):
            dangling.append(t[:60])
        hedges |= {m.group(1).lower() for m in _HEDGE.finditer(t)}
    if hits:
        out.append("[P21] reads as machine-written, say it plainly without: " + ", ".join(f'"{h}"' for h in sorted(hits)))
    if arch not in _NO_TITLE_RULE:
        T = R["pptx"]["titles"]
        title = str(slide.get("title") or "")
        n_w = len(title.split())
        if not title:
            out.append("[P11] the slide has no title; write its takeaway as one sentence with a verb")
        else:
            if n_w > int(T["max_words"]):
                out.append(f"[P11] the title has {n_w} words; cut it to at most {T['max_words']}, keeping its number")
            if T.get("require_verb", True):
                from engines.forge.validate_pptx import _has_verb
                if not _has_verb(title):
                    out.append(f"[P11] the title \"{title[:70]}\" is a topic label; state the takeaway as a sentence "
                               "with a verb")
        w_cap, b_cap = caps(density, arch, R)
        bw, nb = _body_words(slide), _bullets(slide)
        if bw > w_cap:
            out.append(f"[P10] {bw} words of body text; cut to at most {w_cap} (about 15% under), detail to the notes")
        if nb > b_cap:
            out.append(f"[P10] {nb} bullets; keep at most {b_cap}")
    found = unplotted(slide, R)
    if found:
        where = "; ".join(f"{'the title' if p == ('title',) else '.'.join(map(str, p))}: {', '.join(r)}"
                          for p, r in found[:4])
        from engines.forge.validate_pptx import plotted_values
        vals = plotted_values(exhibit_charts(slide))
        out.append(f"[P14] the text quotes figures the slide's chart does not plot ({where}; the chart plots "
                   f"{', '.join(vals[:8])}): the title and body quote only what the chart shows (its values, or a "
                   "change, share or total read off them); move a sentence with another figure to \"footnotes\", or "
                   "drop the figure")
    from engines.forge.table_check import slide_problems as _table_problems
    out += _table_problems(slide)                       # [P38]-[P40] totals, units and size, as the checker reads them
    for a in sorted(abbr)[:4]:
        out.append(f"[clarity] spell out \"{a}\" once (or drop it): the reader may not know it")
    for d in dangling[:2]:
        out.append(f"[clarity] \"{d}\": name what \"this\"/\"it\" refers to")
    if hedges:
        out.append("[clarity] no hedging: drop " + ", ".join(f'"{h}"' for h in sorted(hedges)))
    ch = slide.get("chart") if isinstance(slide.get("chart"), dict) else None
    if ch and str(ch.get("kind") or "bar") in ("bar", "column", "stacked", "line", "bar_h", "clustered"):
        if not ch.get("unit") and not ch.get("y_label") and not ch.get("axis_title"):
            out.append("[chart] give the chart its unit (\"unit\": e.g. \"$m\", \"%\") so the axis is labelled")
        mn = ch.get("y_min", ch.get("axis_min"))
        if str(ch.get("kind") or "bar") != "line" and isinstance(mn, (int, float)) and mn > 0:
            out.append("[chart] bars start at zero: drop the axis minimum")
    return out


def hard(findings: list[str]) -> list[str]:
    """The findings the checker itself will flag (they trigger the targeted retry)."""
    return [f for f in findings if f.startswith(_HARD)]


def note(found: int, fixed_in_code: int, retried: bool, fixed_by_retry: int, left: int) -> None:
    with _LOCK:
        if not _STATS:
            reset()
        _STATS["slides"] += 1
        _STATS["found"] += found
        _STATS["autofixed"] += fixed_in_code
        _STATS["retried"] += 1 if retried else 0
        _STATS["retry_fixed"] += fixed_by_retry
        _STATS["left"] += left


RETRY = """Fix only the problems listed for this one consulting slide JSON. Change nothing else: keep its node, archetype,
exhibit, figures and prov ids (except a figure a problem says to move or drop), and the point of its title. Return the
full slide JSON."""


def check_slide(slide: dict, density: str | None, rules: dict | None, known: str, retry=None) -> tuple[dict, dict]:
    """autofix, precheck, and when the checker's own rules are still broken one targeted retry (retry(findings, slide)
    -> slide dict or None, the writer's model). Code fixes first (autofix; a bullet quoting a figure its chart does
    not plot goes to the footnotes), so the one call asks only for what code cannot do (a title, a lead). Returns
    (the slide to keep, a report)."""
    if not isinstance(slide, dict) or slide.get("archetype") in ("agenda", "section_divider"):
        return slide, {}
    before = precheck(slide, density, rules, known)
    fixed = autofix(slide, rules)
    moved = move_unplotted(slide, rules)
    after = precheck(slide, density, rules, known)
    rep = {"found": len(before), "autofixed": fixed, "after_code": after, "retried": False}
    left = after
    if hard(after) and retry is not None:
        rep["retried"] = True
        try:
            got = retry(after, copy.deepcopy(slide))
        except Exception as e:  # noqa: BLE001 - the slide as written goes on to the draw and the repair loop
            got, rep["retry_error"] = None, f"{type(e).__name__}: {str(e)[:120]}"
        if isinstance(got, dict) and got.get("archetype") == slide.get("archetype"):
            for k in ("node", "section", "section_icon", "section_no"):
                if slide.get(k) is not None and got.get(k) is None:
                    got[k] = slide[k]
            autofix(got, rules)
            moved_again = move_unplotted(got, rules)       # a bullet the retry brought back goes the same way
            again = precheck(got, density, rules, known)
            if len(hard(again)) < len(hard(after)) and len(again) <= len(after):
                slide, left, moved = got, again, moved + moved_again
    if moved:
        rep["moved"] = moved
    rep["left"] = left
    note(len(before), max(0, len(before) - len(after)), rep["retried"], max(0, len(after) - len(left)), len(left))
    return slide, rep


# ---- text against the chart (P14) on the slide JSON ---------------------------------------------------------------
_NOT_QUOTED = {"source", "footnotes", "section", "section_no", "tracker", "date", "firm", "tags"}
_CUR = re.compile(r"[$€£]|\b(?:USD|EUR|GBP|EGP|SAR|AED|INR|CNY|JPY|CHF)\b", re.I)


def _fmt_of(unit) -> str:
    """The number format a chart in this unit is drawn with, as far as the P14 rule reads it (pct, amount, multiple,
    plain)."""
    u = str(unit or "").strip()
    if "%" in u or u.lower() in ("pp", "percent", "percentage points"):
        return "0%"
    if _CUR.search(u):
        return '"$"#,##0'
    if u.lower() in ("x", "times") or u.lower().endswith(" x"):
        return '0.0"x"'
    return "#,##0"


def exhibit_charts(slide: dict) -> list[dict]:
    """The slide's charts as the checker reads them after the draw ({"series": [{"values"}], "categories",
    "formats"}): its chart, charts, the charts of its parts and a benchmark's panels."""
    if not isinstance(slide, dict):
        return []
    found = [slide.get("chart")] + list(slide.get("charts") or [])
    for p in slide.get("parts") or []:
        if isinstance(p, dict):
            found.append(p.get("chart") if isinstance(p.get("chart"), dict) else p if p.get("type") == "chart" else None)
    out = []
    for c in found:
        if not isinstance(c, dict) or not isinstance(c.get("series"), list):
            continue
        series = [{"values": [v for v in (se.get("values") or []) if isinstance(v, (int, float))]}
                  for se in c["series"] if isinstance(se, dict)]
        if any(se["values"] for se in series):
            out.append({"series": series, "categories": [str(x) for x in c.get("categories") or []],
                        "formats": [_fmt_of(c.get("unit"))]})
    b = slide.get("benchmark")
    if isinstance(b, dict):
        names = [str(x) for x in b.get("companies") or []]
        for pn in b.get("panels") or []:
            if not isinstance(pn, dict):
                continue
            vals = [v for v in pn.get("values") or [] if isinstance(v, (int, float))]
            vals += [pn[k] for k in ("median", "p25", "p75") if isinstance(pn.get(k), (int, float))]
            if vals:
                out.append({"series": [{"values": vals}], "categories": names, "formats": [_fmt_of(pn.get("unit"))]})
    return out


def unplotted(slide: dict, rules: dict | None = None) -> list[tuple[tuple, list[str]]]:
    """[(path, figures)]: each title or body text of a chart slide and the figures it quotes that the chart does not
    plot, by the checker's own P14 rule (validate_pptx.unplotted). A page computed from a model is traced cell by
    cell instead, so it is not read here."""
    if not isinstance(slide, dict) or slide.get("fixed"):
        return []
    charts = exhibit_charts(slide)
    if not charts:
        return []
    from engines.forge.validate_pptx import unplotted as _unplotted
    R = _rules(rules)["pptx"]
    ignore = re.compile(R["provenance"]["ignore_numbers"])
    out = []
    for path, _key, t in _walk(slide):
        if path and path[0] in _NOT_QUOTED:
            continue
        bad = _unplotted(charts, [re.sub(r"\*\*", "", t)], ignore, R["agreement"])
        if bad:
            out.append((path, bad))
    return out


NOTE_MAX = 3            # the footnotes a slide prints (render.NOTE_MAX): the rest go to the speaker notes


def move_unplotted(slide: dict, rules: dict | None = None) -> list[str]:
    """Every bullet of a chart slide that quotes a figure the chart does not plot leaves the body, in code: to the
    footnotes while the slide prints them, else to the speaker notes (the P14 rule's own fix: "a figure the chart
    does not plot moves to a footnote ... or is dropped"). The title and single-line fields (a takeaway) stay for the
    writer: a slide without its title or lead is no fix. Only a sourced bullet (one with prov) moves; one with no
    source is left for the grounding checks. Returns what was moved."""
    moved: list[str] = []
    hits = [p for p, _ in unplotted(slide, rules)]
    items = []                                           # (list, index) of each bullet to move, once
    for path in hits:
        for k in range(len(path) - 1, 0, -1):
            if isinstance(path[k], int) and path[k - 1] == "bullets":
                node = slide
                for p in path[:k]:
                    node = node[p]
                it = node[path[k]] if isinstance(node, list) and path[k] < len(node) else None
                # only a sourced bullet moves: a figure with no source is the grounding checks' to drop or undo,
                # and a footnote would hide it from them (a rework's invented "$999m" stayed, in a footnote)
                if (isinstance(it, dict) and it.get("prov") and (id(node), path[k]) not in
                        {(id(a), b) for a, b in items}):
                    items.append((node, path[k]))
                break
    if not items:
        return moved
    from engines.forge import notes as NT
    texts = [str(lst[i].get("text") if isinstance(lst[i], dict) else lst[i] or "") for lst, i in items]
    for lst, i in sorted(items, key=lambda x: (id(x[0]), -x[1])):   # from the end, so the indexes hold
        lst.pop(i)
    for t in texts:                                      # in the order the slide had them
        txt = re.sub(r"\*\*", "", t).strip()
        if not txt:
            continue
        notes = slide.get("footnotes")
        notes = notes if isinstance(notes, list) else ([notes] if notes else [])
        if txt in [re.sub(r"\*\*", "", str(x)).strip() for x in notes]:
            moved.append(f"already a footnote: {txt[:60]}")
        elif len(notes) < NOTE_MAX:
            slide["footnotes"] = notes + [txt]
            moved.append(f"to a footnote: {txt[:60]}")
        else:
            NT.moved(slide, txt)
            moved.append(f"to the notes: {txt[:60]}")
    return moved


def figure_sheet(plan: list, syn: dict | None = None, limit: int = 1800) -> str:
    """The figures the storyline already fixed (each slide's dashes and numbered titles, with their fact ids), as one
    list every slide writer sees: six writers in parallel, none seeing the others' pages, put one event at 2% on the
    cover and 0.35% on page 9 (8 Dec 2026)."""
    seen, rows = set(), []
    gt = str((syn or {}).get("governing_thought") or "")
    if re.search(r"\d", gt):
        rows.append(f"- (the answer) {gt[:200]}")
    for x in plan or []:
        if not isinstance(x, dict) or x.get("archetype") in ("agenda", "section_divider", "cover"):
            continue
        for d in [x.get("title")] + list(x.get("dashes") or []):
            d = re.sub(r"\s+", " ", str(d or "")).strip()
            if not d or not re.search(r"\d", d) or d.lower() in seen:
                continue
            seen.add(d.lower())
            rows.append(f"- [{x.get('node')}] {d[:180]}")
    if not rows:
        return ""
    txt = ("FIGURE SHEET (the figures the whole deck uses, fixed by the storyline: quote each one exactly, with the same "
           "value, unit, year and basis, wherever it appears; never a second value for the same quantity. The sheet "
           "fixes values, not where they go: a chart slide's title and body quote only what its chart plots, and a "
           "sheet figure that chart does not plot goes in its footnotes):\n")
    out = []
    for r in rows:
        if len(txt) + sum(len(o) + 1 for o in out) + len(r) > limit:
            break
        out.append(r)
    return txt + "\n".join(out) + "\n\n"


_SCORE_UNIT = re.compile(r"(?i)^\s*(?:%|pp\b|percent|months?|years?|weeks?|days?|[mbk]n?\b|bn\b|x\b)")


def _fmt_score(v: float) -> str:
    return f"{v:g}" if abs(v - round(v)) > 1e-6 else str(int(round(v)))


def fix_score_totals(slide: dict) -> list[str]:
    """A total the text gives for an option of a harvey grid is the sum of that option's scores on the page: "Acquire
    scores 18 of 20" over discs that add to 17 is a sum the reader can redo and find wrong (0.0.44 audit, Halden deck).
    Only a sentence that speaks of scores is read, only a number of at most the grid's maximum and with no unit after
    it, and only after the option's own first word ("Acquire", "build own"). Returns what was changed."""
    grids = []

    def walk(x):
        if isinstance(x, dict):
            if isinstance(x.get("criteria"), list) and isinstance(x.get("rows"), list):
                grids.append(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(slide)
    totals: dict[str, float] = {}
    top = 0.0
    for g in grids:
        k = len(g["criteria"])
        for r in g["rows"]:
            if not isinstance(r, dict) or not isinstance(r.get("scores"), list):
                continue
            sc = [v for v in r["scores"] if isinstance(v, (int, float)) and not isinstance(v, bool)]
            if len(sc) != k or not str(r.get("label") or "").strip():
                continue
            w = re.findall(r"[A-Za-z][\w-]*", str(r["label"]))
            if w:
                totals.setdefault(w[0].lower(), sum(sc))
                top = max(top, 4.0 * k)
    if not totals:
        return []
    keys = [w for w in totals if sum(1 for o in totals if o == w) == 1]
    pat = re.compile(r"(?i)\b(" + "|".join(re.escape(w) for w in sorted(keys, key=len, reverse=True)) +
                     r")[\w-]*(?:\s+[\w-]+){0,3}?\s+(?:scores?|scored|totals?|at|on)\s+(\d+(?:\.\d+)?)")
    done: list[str] = []

    def fix_sentence(sent: str) -> str:
        if not re.search(r"(?i)\bscor", sent):
            return sent
        out, last = [], 0
        for m in pat.finditer(sent):
            v, want = float(m.group(2)), totals[m.group(1).lower()]
            if v > top or _SCORE_UNIT.match(sent[m.end(2):]) or abs(v - want) < 0.051:
                continue
            out += [sent[last:m.start(2)], _fmt_score(want)]
            last = m.end(2)
            done.append(f"'{m.group(1)}' scores {_fmt_score(want)} on the grid, not {m.group(2)}")
        return "".join(out) + sent[last:] if out else sent

    def fix(t: str) -> str:
        return "".join(fix_sentence(p) for p in re.split(r"(?<=[.;!?])(\s+)", t))

    def edit(x):
        if isinstance(x, dict):
            for k_, v in list(x.items()):
                if k_ in ("prov", "title_prov", "id", "node", "rows", "criteria"):
                    continue
                if isinstance(v, str):
                    x[k_] = fix(v)
                else:
                    edit(v)
        elif isinstance(x, list):
            for i, v in enumerate(x):
                if isinstance(v, str):
                    x[i] = fix(v)
                else:
                    edit(v)
    edit(slide)
    return done


_MONEY = re.compile(r"([£$€])\s?(\d+(?:\.\d+)?)\s?(bn|billion|m|million|k)\b", re.I)
_PER_YEAR = re.compile(r"^\s+(?:a|per|each)\s+year\b|^\s+annually\b|^\s+every\s+year\b", re.I)
_YEARS = {2: "two", 3: "three", 4: "four", 5: "five"}


def _money_m(num: str, unit: str) -> float:
    u = unit.lower()
    return float(num) * (1000.0 if u.startswith("b") else 0.001 if u == "k" else 1.0)


def fix_growth_period(slides: list) -> list[str]:
    """A money figure said to come "a year" that is the growth of several years: "the segment adds about £200m a year"
    when £1.1bn growing 9% adds about £100m a year and £200m over two (0.0.44 audit, Halden deck). The bases are the
    deck's own money figures, the rate a percentage in the same sentence; the words change only when the figure is
    far from one year's growth and within 6% of two to five years' growth. Returns what was changed."""
    texts: list[str] = []

    def collect(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k not in ("prov", "title_prov", "id", "node", "notes"):
                    collect(v)
        elif isinstance(x, list):
            for v in x:
                collect(v)
        elif isinstance(x, str):
            texts.append(x)
    collect(slides)
    bases = sorted({(m.group(1), _money_m(m.group(2), m.group(3))) for t in texts for m in _MONEY.finditer(t)})
    done: list[str] = []

    def fix_sentence(sent: str) -> str:
        rates = [float(r) / 100 for r in re.findall(r"(\d+(?:\.\d+)?)\s?%", sent) if 0 < float(r) <= 50]
        if not rates:
            return sent
        for m in list(_MONEY.finditer(sent))[::-1]:
            tail = _PER_YEAR.match(sent[m.end():])
            if not tail:
                continue
            v = _money_m(m.group(2), m.group(3))
            fits = []                                     # (error, years): the same currency, the closest fit
            for cur, b in bases:
                for r in rates:
                    if cur != m.group(1) or b < 3 * v or abs(b * r - v) <= 0.2 * v:
                        continue
                    for n, word in _YEARS.items():
                        err = abs(b * ((1 + r) ** n - 1) - v) / v
                        if err <= 0.06:
                            fits.append((err, n, word))
            best = min(fits)[2] if fits else None
            if best:
                sent = sent[:m.end()] + f" over {best} years" + sent[m.end() + tail.end():]
                done.append(f"'{m.group(0)} a year' is {best} years of growth: now 'over {best} years'")
        return sent

    def fix(t: str) -> str:
        return "".join(fix_sentence(p) for p in re.split(r"(?<=[.;!?])(\s+)", t))

    def edit(x):
        if isinstance(x, dict):
            for k, v in list(x.items()):
                if k in ("prov", "title_prov", "id", "node"):
                    continue
                x[k] = fix(v) if isinstance(v, str) else (edit(v) or v)
        elif isinstance(x, list):
            for i, v in enumerate(x):
                x[i] = fix(v) if isinstance(v, str) else (edit(v) or v)
    edit(slides)
    return done


# A market-sizing tier the writer drew at a value the sources do not hold, to have something to draw: "Our ARR in
# Germany EUR 1m ... Germany nil, shown at EUR 1m so the tier can be drawn" (0.0.45 audit, Lumora deck). The page
# then states a figure no one gave; the band goes, and the page's text keeps saying there is none.
_PLACEHOLDER_TIER = re.compile(
    r"(?i)\bnil\b|\bnone (?:today|yet)\b|\bplaceholder\b|\bnominal(?:ly)?\b|"
    r"\bso (?:that )?(?:the|this|it|a) (?:tier|band|circle|ring|bar|level)\b[^.]{0,20}\b(?:drawn|shown|visible|appears?)|"
    r"\bshown at\b[^.]{0,30}\bso\b|\bfor (?:display|drawing)(?: only)?\b|\bnot (?:yet )?(?:sized|known|available)\b|"
    r"\bno (?:\w+ ){0,2}(?:arr|revenue|sales|share|customers)\b[^.]{0,20}\b(?:today|yet)\b")


def drop_placeholder_tiers(slides: list) -> list[str]:
    """Market-sizing tiers whose value is zero or below, or whose basis says the figure is not real (nil, a
    placeholder, shown at a value so the tier can be drawn), come off. Two tiers always stay. Returns what changed."""
    done: list[str] = []
    for n, s in enumerate(slides or [], 1):
        nodes = [s] + [p for p in (s.get("parts") or []) if isinstance(p, dict)] if isinstance(s, dict) else []
        for node in nodes:
            tiers = node.get("tiers")
            if not isinstance(tiers, list) or len(tiers) < 3:
                continue
            bad = []
            for i, t in enumerate(tiers):
                if not isinstance(t, dict):
                    continue
                v = t.get("value")
                words = f"{t.get('basis') or ''} {t.get('note') or ''}"
                if (isinstance(v, (int, float)) and v <= 0) or _PLACEHOLDER_TIER.search(words):
                    bad.append(i)
            bad = bad[:max(0, len(tiers) - 2)]
            if not bad:
                continue
            hl = node.get("highlight")
            for i in reversed(bad):
                t = tiers.pop(i)
                done.append(f"slide {n}: took off the {t.get('label') or 'tier'} band "
                            f"({t.get('name') or ''}): its value is not in the sources")
                if isinstance(hl, int):
                    hl = hl - 1 if hl > i else (len(tiers) - 1 if hl == i else hl)
            if isinstance(hl, int):
                node["highlight"] = max(0, min(hl, len(tiers) - 1))
    return done


# A Harvey-ball grid holds scores (0-4 or percent). The writer sometimes fills it with the values themselves:
# "EUR 18m", "Year 5", "Own channel, localisation and data residency" (0.0.45 audit, Lumora options slide). The balls
# then say nothing (18 drew a quarter ball, words drew empty ones); the same rows read right as a table.
_NOT_A_VALUE = re.compile(r"(?i)^\s*(?:|n/?a|-|\u2013|\u2014|none|tbd)\s*$")
_MONEY_HEAD = re.compile(r"(?i)(?:^|[\s,(])(?:EUR|USD|GBP|CHF|[$€£])|\b(?:bn|m)\)?\s*$|\bmonths?\b|\byears?\b")


def _holds_values(part: dict) -> bool:
    crit = [str(c) for c in part.get("criteria") or part.get("columns") or []]
    if any(_MONEY_HEAD.search(c) for c in crit):
        return True
    for r in part.get("rows") or []:
        scores = r.get("scores") if isinstance(r, dict) else (list(r[1:]) if isinstance(r, list) else [])
        for v in scores or []:
            if isinstance(v, str) and not _NOT_A_VALUE.match(v):
                try:
                    float(v.strip().rstrip("%"))
                except ValueError:
                    return True
    return False


def harvey_values_as_table(slides: list) -> list[str]:
    """Harvey parts that hold values rather than scores become tables with the same rows and columns."""
    done: list[str] = []
    for n, s in enumerate(slides or [], 1):
        if not isinstance(s, dict):
            continue
        for k, p in enumerate(s.get("parts") or []):
            if not (isinstance(p, dict) and p.get("type") == "harvey" and _holds_values(p)):
                continue
            crit = [str(c) for c in p.get("criteria") or p.get("columns") or []]
            rows = []
            for r in p.get("rows") or []:
                if isinstance(r, dict):
                    cells = [str(r.get("label") or "")] + ["" if v is None else str(v) for v in r.get("scores") or []]
                elif isinstance(r, list):
                    cells = ["" if v is None else str(v) for v in r]
                else:
                    continue
                rows.append((cells + [""] * (len(crit) + 1))[:len(crit) + 1])
            t = {"type": "table", "columns": [str(p.get("row_head") or "")] + crit, "rows": rows}
            for key in ("heading", "prov", "note", "source"):
                if p.get(key):
                    t[key] = p[key]
            hl = [i for i, r in enumerate(p.get("rows") or []) if isinstance(r, dict) and r.get("highlight")]
            if hl:
                t["highlight_rows"] = hl
            s["parts"][k] = t
            done.append(f"slide {n}: part {k + 1} held values, not scores: drawn as a table, not Harvey balls")
    return done


def short_lines_as_columns(slides: list) -> list[str]:
    """A line over two or three periods becomes columns (a line needs four or more points). The renderer drew such a
    chart as bare figures, "61m / 71m / 84m" down an empty page (0.0.45 audit, Lumora ARR slide)."""
    done: list[str] = []
    for n, s in enumerate(slides or [], 1):
        if not isinstance(s, dict):
            continue
        found = [s.get("chart")] + list(s.get("charts") or [])
        for p in s.get("parts") or []:
            if isinstance(p, dict):
                found.append(p.get("chart") if isinstance(p.get("chart"), dict) else p if p.get("type") == "chart"
                             else None)
        for c in found:
            if isinstance(c, dict) and c.get("kind") == "line" and 2 <= len(c.get("categories") or []) <= 3:
                c["kind"] = "stacked_column" if len(c.get("series") or []) > 1 and c.get("stacked") else "column"
                done.append(f"slide {n}: a {len(c['categories'])}-period line drawn as columns")
        if s.get("archetype") == "line_trend" and isinstance(s.get("chart"), dict) and \
                s["chart"].get("kind") in ("column", "stacked_column"):
            s["archetype"] = "column_trend"
    return done
