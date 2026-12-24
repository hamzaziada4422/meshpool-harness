"""CODE-MODE deck writer (MH_DECK_MODE=code): the model writes a python-pptx script against engines/forge/kit.py, the
script is run, and the result is checked and sent back for fixes. A plain model with a plain pptx tool beat this app's
archetype pipeline 7.75 to 5.25 in a blind MD review on the same facts (8 Dec 2026, head-to-head); this path gives the
model that freedom and keeps the app's value on top: the facts and analysis it is handed, the house rules, the client's
colours, a lint of what an MD objects to, and a file that always comes out. Findings are sent back for repair rounds,
never used to refuse the deck."""
from __future__ import annotations

import time
from meshpool_harness.core.swallowed import swallowed
import json
import os
import re
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).with_name("kit.py")

KIT_API = """KIT (import kit as K; every position in inches, slide 13.333 x 7.5):
K.new_prs(); K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')
K.cover(prs, title, subtitle, footer='', logo=None, sections=[...]) ; K.frame(prs, action_title, 'Source: ...', page_no, total) -> slide (title bar, rule, source line, page number)
K.tb(sl,x,y,w,h, paras, size=14, color, bold, align, anchor, fill, bullet, space)  paras: str | [str | [(text,bold,color),...]]
K.bullets(sl,x,y,w,h, items, size=13, head=None) ; K.rect(sl,x,y,w,h,fill) ; K.badge(sl,x,y,d,'1') ; K.picture(sl,path,x,y,w,h)
K.sowhat(sl, text, y=6.12) orange-marked takeaway bar ; K.kpi_cards(sl,x,y,w,[(big,label,note)],h=1.15) ; K.chevrons(sl,x,y,w,[(head,detail)])
K.table(sl,x,y,w,colw,rows,rowh=0.4,size=14,hl={row idx},fmt={(r,c):dict(fill,bold,color)},align_right_from=col)  rows[0] is the header
K.chart(sl,x,y,w,h,cats,[(name,[vals])],colors,fmt='0.0',stacked,horizontal,legend,point_colors,labels)  bar/column
K.line_chart(sl,x,y,w,h,cats,[(name,[vals])],fmt='0.0',minv,maxv)  K.waterfall(sl,x,y,w,h,[(label,value,'start'|'delta'|'end')])
K.library(sl,kind,[(head,detail)...],box=(x,y,w,h))  draw a LIBRARY layout (kind: cycle, process_flow, pyramid_funnel, venn_overlap, timeline_roadmap, matrix_framework, text_layout) as editable native shapes in the deck's colours; returns the library item id or None when none fits (then use the helpers below). TRY THIS FIRST for every cycle, process, funnel, pyramid, venn, roadmap or 2x2 page
K.cycle(sl,x,y,w,h,[(head,detail)...],center='label')  a CIRCLE of numbered stages with arrows, last back to first: use for ANY loop or cycle (never chevrons or a list for a cycle)
K.icon(sl,'meaning',x,y,d)  library icon in the deck colour; False when none fits (then place none)
K.football_field(sl,x,y,w,h,[(method,low,high)],mark=current_price)  ; colours: K.NAVY K.ACC K.GREY K.LG K.MG K.WHITE K.BLUEG
prs.save(os.environ['DECK_OUT']) at the end. Call K.lint(prs) before saving and fix what it lists."""

SYSTEM = """You write a consulting deck as a python-pptx script. You are the author of every page: choose the exhibit that proves
each title (chart, table, waterfall, football field, KPI cards, process, two-column evidence with a so-what bar). Rules:
- DESIGN (consultant-powerpoint): one message per page; the accent colour marks the one series, bar or number that carries the
  message and everything else is muted grey or navy; label values on the marks, a legend only when direct labels do not
  fit; every data page has an action title, a chart subtitle with its unit, a visible so-what and a source line; body text
  at least 14 pt, notes and sources at least 10 pt; the same title position, margins and footer on every content page,
  gaps all 0.3 in; no shadows, no gradients, no accent lines, no clip art, no decoration that carries no information; a
  page with no chart, diagram, icon or table is a failed page; use an icon (K.icon) for every step or card that stands
  for a thing, or for none; use library layouts (K.library) and the kit's charts before drawing anything from scratch.
- Slides are READ documents, dense with evidence: each carries ONE exhibit (or two to four small charts side by side when
  the point rests on several measures moving together) plus 3-5 supporting points with numbers and a
  "So what" bar. The exhibit follows the content: a chart ONLY when the page has a real data series (three or more comparable
  numbers) that proves its point; otherwise a library layout, framework, process, cycle, icon list, table or timeline. Never
  a chart for the sake of a chart, never a chart of two numbers. Never a slide of bullets alone, never a half-empty slide.
- CONTRAST: text on any filled shape must reach a 4.5:1 contrast ratio against that fill: white on dark fills, dark navy on light
  fills, never grey on grey or dark on navy. Check every label placed over a coloured shape.
- Each title is a full-sentence action title stating what the page proves; titles read in order tell the whole story.
- Every number comes from the facts below or from arithmetic on them shown in a footnote or the Source line. A figure
  the facts do not give is left out or written as a labelled assumption; never invent a number, owner, date or source.
- Settle the deck's figures in one dict at the top of the script (name -> value, from the facts) and format every number
  on every slide from that dict, so one quantity has one value everywhere. Do arithmetic in code from the facts.
- An investment or valuation deck states a price target or value range with scenarios (bull/base/bear with the inputs
  that drive each) and a football field or equivalent; it sizes the position and names the exit trigger. A peer comparison
  states why the peer set is comparable and tests the conclusion with and without the weakest peers. Do not assign
  owners or dates that the facts do not give. Do not add yields on different bases (annualise or not, consistently).
- Valuation and research decks lead with the answer (value range, point estimate, upside, three reasons), then the football
  field, then the evidence in this order where the facts allow: company at a glance, business model, operations, edge,
  market, competition, peer benchmarks, news and catalysts, history and forecast ratios, assumptions, revenue build,
  margin bridge, capex and cash, leverage, WACC, DCF output, sensitivities and scenarios, comps, precedents, risks. Adapt
  it to the facts in hand; a section the facts cannot support is left out, never padded. Each title carries its number.
  Every deck number ties to the model's output sheet when a workbook is given.
- A decision ask ("should X acquire / buy / invest in Y") is answered on page one in one sentence (yes, no, or yes on
  conditions, with the price and the funding), then the deck covers in order: the alternatives to full acquisition
  (minority stake, joint venture, partnership, do nothing) with a verdict on each; the effect on the buyer's own valuation
  (EPS, leverage, multiple); the customer question; the path to control; price and financing with the source of every
  input; real comparables and precedent transactions (name, date, multiple); and the risks. Every number carries a filing
  or a dated source on its page.
- Dot-dash discipline: every dash of the outline appears on its page as a sourced fact; nothing on a page is unsupported
  by a dash. A page proves its title and no other.

WORKED PAGE (the shape every content page takes; real values come from the facts, never from this example):
  sl = K.frame(prs, "Services grew 14% a year to 41% of revenue and now carry the margin, not the hardware", "Source: FY2025 10-K p.38; Q3 2026 call, 21 Oct 2026", n, total)
  K.chart(sl, 0.4, 1.45, 7.4, 4.5, ["FY22","FY23","FY24","FY25"], [("Services",[F['s22'],F['s23'],F['s24'],F['s25']]),("Hardware",[...])], stacked=True)
  K.bullets(sl, 8.0, 1.45, 4.9, 4.5, ["Services revenue rose from $X bn to $Y bn (FY22-FY25), a 14% CAGR, against 2% for hardware", "Gross margin on services is 71% against 36% on hardware (10-K p.40)", "..."], size=13, head="What the numbers say")
  K.sowhat(sl, "So what: the multiple should follow services, so value the group at the services peer median.")
- When the content is a cycle or loop (water cycle, flywheel, feedback loop), draw it with K.cycle, one stage per node with its fact
  beside or under it. No shape may be empty: every box carries text or an exhibit. One font family only (the kit's).
- Build each page in its own function `def slide_01(prs, F):` ... `def slide_NN(prs, F):` (F is the figures dict), then call them in
  order in the main body, so one page can be rewritten without touching the others.
- Keep the script compact (under about 700 lines): helper functions and loops for repeated page shapes, short strings.
- Fill the page: the exhibit spans the body (1.45 to 6.0 in) and the text beside it carries the evidence; no area empty.
- Each slide has a Source line naming the filing, file or page the facts came from (never a fact id).
- Sentence case, no em dashes, no typed arrows, no all-caps words, no filler.
- Exhibits must not overlap and must stay inside the slide; leave 0.25 in of margin. Check text fits its box (about
  90 words per square foot at 12 pt).
{kit}
Reply with ONE python code block only: a complete script (imports, `import sys; sys.path.append(KITDIR); import kit as K`
where KITDIR is given in os.environ['KITDIR']), building every slide and saving to os.environ['DECK_OUT']."""



PAGE_MODE = """
PAGE MODE (overrides the last paragraph above): you write ONE page of the deck, number {nn} of {total}. Reply with ONE python code block
holding ONLY `def slide_{nn:02d}(prs, F):` (and helpers named _p{nn:02d}_*), no imports, no K.new_prs, no save: K is imported already, F is the
figures dict (canonical quantities, key -> number; copy any other number from the facts exactly). Call K.frame(prs, title, source, {nn}, {total})
for a content page, K.cover(...) for the cover. The other pages are written at the same time by other authors: keep to your page's title,
dashes and exhibit, and write nothing that belongs on another page."""


def _f_dict(canon: dict) -> dict:
    out = {}
    for q in (canon or {}).get("quantities") or []:
        try:
            out[re.sub(r"\W+", "_", str(q["key"]))] = float(re.sub(r"[^\d.\-]", "", str(q["value"])))
        except (ValueError, KeyError):
            continue
    return out


def _master_note() -> str:
    """When the deck builds on the client's own master (KIT_TEMPLATE): its layouts, so the writer keeps content inside the body area."""
    t = os.environ.get("KIT_TEMPLATE")
    if not t:
        return ""
    try:
        sys.path.insert(0, str(KIT.parent))
        import kit as K
        from pptx import Presentation
        cat = K.layout_catalogue(Presentation(t))
        return ("\n\nCLIENT MASTER: this deck is built on the client's own slide master (its fonts, colours, logo, footer and page furniture come "
                "from it). K.cover and K.frame add slides from its layouts and fill the title placeholder for you: do NOT draw your own title or "
                "page number, and keep your content inside the free body area below the title. Layouts (name, placeholder idx/type, box in inches): "
                + json.dumps(cat)[:3500])
    except Exception:  # noqa: BLE001
        return ""
    finally:
        try:
            sys.path.remove(str(KIT.parent))
        except ValueError:
            pass


def _page_entries(outline: list[dict]) -> list[dict]:
    return [x for x in outline if x.get("archetype") not in ("agenda", "section_divider")]


def _assemble(fns: dict, total: int, F: dict) -> str:
    names = [f"slide_{i:02d}" for i in range(1, total + 1)]
    body = "\n\n".join(fns[n].rstrip() for n in names if n in fns)
    calls = "\n".join(f"run({n})" for n in names if n in fns)
    return ("import os, sys, traceback\nsys.path.append(os.environ['KITDIR'])\nimport kit as K\n\n"
            f"F = {json.dumps(F)}\n\n{body}\n\n"
            "prs = K.new_prs()\n\n\ndef run(fn):\n    try:\n        fn(prs, F)\n    except Exception:\n"
            "        traceback.print_exc(file=sys.stderr)\n\n\n" + calls + "\ntry:\n    print(K.lint(prs))\nexcept Exception:\n    pass\n"
            "try:\n    K.finalize(prs)\nexcept Exception:\n    traceback.print_exc(file=sys.stderr)\nprs.save(os.environ['DECK_OUT'])\n")


def _facts_for_page(user: str, page: dict, cap: int = 45) -> str:
    """A page writer needs its own facts, not all of them: the FACTS list is cut to the lines that share words (and numbers)
    with the page, so each parallel call carries a fraction of the input (water20: 47k tokens a call, 9 calls = US$1.35)."""
    head, sep, tail = user.partition("\n\nFACTS:\n")
    if not sep:
        return user
    facts, _, rest = tail.partition("\n\n")
    lines = [x for x in facts.split("\n") if x.strip()]
    if len(lines) <= cap:
        return user
    want = set(re.findall(r"[a-z]{4,}|\d[\d.,]*", json.dumps(page, default=str).lower()))
    scored = sorted(range(len(lines)), key=lambda i: (-len(want & set(re.findall(r"[a-z]{4,}|\d[\d.,]*", lines[i].lower()))), i))
    keep = sorted(scored[:cap])
    return head + sep + "\n".join(lines[i] for i in keep) + ("\n\n" + rest if rest else "")


def write_pages_parallel(chat, system: str, user: str, outline: list, canon: dict, log=print, only: dict | None = None,
                         current: str = "") -> dict:
    """One writer call per page, all at once (a 15-page deck in the time of one page): {slide_NN: function source}.
    only: {slide_NN: problems} rewrites just those pages of `current`."""
    from concurrent.futures import ThreadPoolExecutor
    pages = _page_entries(outline)
    total = len(pages)
    old = _functions(current) if current else {}

    def one(i):
        nn = i + 1
        name = f"slide_{nn:02d}"
        if only is not None and name not in only:
            return name, None
        extra = ""
        if only is not None and name in old:
            extra = (f"\n\nTHE CURRENT FUNCTION:\n```python\n{old[name]}\n```\nA reviewer found these problems on it; fix each "
                     f"(change the layout or exhibit where the problem is a weak visual):\n{only[name]}")
        msg = (_facts_for_page(user, pages[i]) + "\n\nTHE WHOLE STORY, TITLES IN ORDER:\n" + "\n".join(f"{j + 1}. {x.get('title')}" for j, x in enumerate(pages))
               + f"\n\nYOUR PAGE ({nn} of {total}):\n" + json.dumps({k: v for k, v in pages[i].items()
                                                                    if k in ("title", "dashes", "archetype", "so_what", "exhibit")}) + extra)
        _fd = _f_dict(canon)
        fnote = ("\n\nF HOLDS EXACTLY THESE KEYS: " + json.dumps(_fd)[:1800] if _fd else
                 "\n\nF IS EMPTY: do not read it. Copy every number from the FACTS above as a literal in your code (parse a fact's own number, "
                 "never a guessed key such as 'F6').") + (" Never default a missing figure to 0 or divide by a sum you did not check: "
                 "a missing number is read from the facts, not zero.")
        for attempt in (0, 1):
            try:
                code = _code(chat(system + PAGE_MODE.format(nn=nn, total=total) + fnote, msg, 12000))
                got = _functions(code)
                if name in got:
                    head = code.split(f"def {name}(")[0]
                    head = re.sub(r"^(import|from) .*$", "", head, flags=re.M).strip()
                    return name, ((head + "\n\n") if head else "") + got[name]
            except Exception as e:  # noqa: BLE001
                log(f"code deck: page {nn} call failed (attempt {attempt + 1}): {e}")
        return name, None
    with ThreadPoolExecutor(max(1, min(8, total))) as ex:
        return {n: c for n, c in ex.map(one, range(total)) if c}


def _code(txt: str) -> str:
    m = re.search(r"```(?:python)?\n(.*?)```", txt or "", re.S)
    return (m.group(1) if m else txt or "").strip()


_FN = re.compile(r"^def (slide_\d+)\(", re.M)


def _functions(code: str) -> dict[str, str]:
    """name -> source of every top-level `def slide_NN(...)` in a script."""
    ms = list(_FN.finditer(code))
    out = {}
    for i, m in enumerate(ms):
        end = len(code)
        body = m.end() + code[m.end():].find("\n") + 1                       # from the next line on
        nxt = re.search(r"^(?=\S)", code[body:], re.M)          # the next top-level statement
        if nxt:
            end = body + nxt.start()
        out[m.group(1)] = code[m.start():end].rstrip() + "\n"
    return out


def splice(code: str, reply: str) -> str | None:
    """Replace the slide functions of `code` with those in `reply` (a reply that holds only the corrected functions).
    None when the reply has no slide function that the script also has (then the reply is read as a whole script)."""
    new, old = _functions(reply), _functions(code)
    hit = [n for n in new if n in old]
    if not hit or re.search(r"^import |^prs\s*=|^K\.new_prs", reply, re.M):
        return None
    for n in hit:
        code = code.replace(old[n], new[n].rstrip() + "\n", 1)
    return code


def _run(script: Path, out: Path, timeout: int = 150) -> tuple[bool, str]:
    env = {k: v for k, v in os.environ.items() if not re.search(r"KEY|TOKEN|SECRET|PASSWORD", k, re.I)}
    env.update(DECK_OUT=str(out), KITDIR=str(KIT.parent), PYTHONDONTWRITEBYTECODE="1")
    out.unlink(missing_ok=True)
    try:
        r = subprocess.run([sys.executable, "-I", str(script)], cwd=str(script.parent), env=env, capture_output=True,
                           text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, f"the script ran over {timeout}s"
    PAGE_ERRORS[:] = page_errors(r.stderr or "")
    if r.returncode != 0 or not out.exists():
        return False, (r.stderr or r.stdout or "no output file")[-1800:]
    return True, ""


PAGE_ERRORS: list = []        # (slide number, last line of the traceback) of the pages whose function raised in the last run


def page_errors(stderr: str) -> list[tuple[int, str]]:
    """A page function that raises is caught by the assembled script, so the deck still saves with that page half drawn. The
    error was only ever printed: it never went back to the writer (DeepSeek MADS run: four title-only slides). Now it is a finding."""
    out: list = []
    for blk in re.split(r"(?m)^Traceback \(most recent call last\):\n", stderr or "")[1:]:
        m = re.findall(r"in slide_(\d+)", blk)
        lines = [x for x in blk.strip().splitlines() if x.strip()]
        if m and lines:
            out.append((int(m[-1]), lines[-1][:220]))
    return out


def lint_file(path: Path, ask: str = "") -> list[tuple[int, str]]:
    """The kit's lint on a saved deck (in a clean process import: the script's own interpreter is not trusted)."""
    sys.path.insert(0, str(KIT.parent))
    try:
        import kit as K
        from pptx import Presentation
        from engines.forge import gates as G
        prs = Presentation(str(path))
        return K.lint(prs) + G.check(prs, ask)
    except Exception as e:  # noqa: BLE001 - a lint that cannot run is no finding
        return [(0, f"lint could not run: {type(e).__name__}")]
    finally:
        sys.path.remove(str(KIT.parent))


def slide_dicts(path: Path) -> list[dict]:
    """The deck read back as the structured pipeline's slide dicts (title, points, table, chart, takeaway), so the checks
    written for that path (consistency, synthesis, repeats, dates, arithmetic) run on a code-built deck too: they were
    bypassed by code mode (water9, Dec 2026)."""
    from pptx import Presentation
    from .meaning import unmarked
    out = []
    for i, sl in enumerate(Presentation(str(path)).slides, 1):
        d: dict = {"archetype": "cover" if i == 1 else "content", "title": "", "points": [], "parts": []}
        for sh in sl.shapes:
            if getattr(sh, "has_chart", False) and sh.has_chart:
                try:
                    ch = sh.chart
                    cats = [unmarked(c) for c in ch.plots[0].categories]
                    ser = [{"name": unmarked(s_.name), "values": list(s_.values)} for s_ in ch.plots[0].series]
                    d["parts"].append({"type": "chart", "chart": {"categories": cats, "series": ser, "title": ""}})
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "forge.codedeck.step167")
            elif getattr(sh, "has_table", False) and sh.has_table:
                rows = [[c.text_frame.text for c in r.cells] for r in sh.table.rows]
                if rows:
                    d["parts"].append({"type": "table", "table": {"columns": rows[0], "rows": rows[1:]}})
            elif sh.has_text_frame and sh.text_frame.text.strip():
                t = sh.text_frame.text.strip()
                if not d["title"]:
                    d["title"] = t
                elif re.match(r"(?i)so what", t):
                    d["takeaway"] = re.sub(r"(?i)^so what[:\s-]*", "", t)
                elif not re.match(r"(?i)source", t):
                    d["points"].append(t)
        out.append(d)
    return out


_NUM = re.compile(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)\s*(%|x|×|bn|b|m|k|million|billion|trillion|km3|km³|years?|days?)?", re.I)
_NUMBERING = re.compile(r"\s*0\d[.)]?\s*")   # "01" alone: a section or list mark, never a figure
_MARKS = re.compile(r"^(?:Firm|ov_SectionNo|ov_PointBadge\d*|ov_Badge\d*|ov_StepNum\d*|ov_Num\d*)$")   # page and list numbers
_POINTS = re.compile(r"\s*-?\s*(?:percentage[- ]points?|points?|pp|pts?)\b", re.I)


def _a_gap(x: float, raw: str, pcts: list) -> bool:
    """Is x the gap between two percentages the facts or the page give (0.0.40: "churn fell 0.7 percentage points"
    from 3.1% to 2.4% was flagged as a figure in no fact, and the deck was called not ready)?"""
    dec = len(raw.split(".")[1]) if "." in raw else 0
    vs = sorted(set(pcts))[:60]
    return any(abs(abs(a - b) - x) <= 0.5 * 10 ** -dec + 1e-9 for k, a in enumerate(vs) for b in vs[k + 1:])
_SHOWN = re.compile(r"[=÷×]|\bderived\b|\bcalc|\bcomputed\b|\bour (?:own )?(?:arithmetic|estimate)\b|\b\d[\d,.]*\s*(?:/|÷)\s*\d", re.I)


def _norm_num(t: str) -> str:
    t = t.replace(",", "")
    return t.rstrip("0").rstrip(".") if "." in t else t


def _page_pct(x: float, raw: str, page: str) -> bool:
    """A percentage the page works out from two of its own figures: the gap between them ("41.34 is within 1.4% of
    40.78", "the 37.85 low is 62% above the 23.29 high") or the yearly growth between them ("4.02 to 20.92 is +39% a
    year" over 1 to 10 years). 0.0.37: the Edita deck was held back for each of these."""
    import itertools
    nums = []
    for m in re.finditer(r"(?<![\d.])\d[\d,]*(?:\.\d+)?", page):
        try:
            v = float(m.group(0).replace(",", ""))
        except ValueError:
            continue
        if v > 0 and not re.fullmatch(r"(19|20)\d\d", m.group(0)) and v not in nums:
            nums.append(v)
    if len(nums) > 25:                    # a page dense with figures would match anything by chance
        return False
    years = sorted({int(y) for y in re.findall(r"(?<!\d)((?:19|20)\d\d)(?!\d)", page)})
    spans = {b - a for a in years for b in years if 1 <= b - a <= 10}   # growth only over the years the page names
    dec = len(raw.split(".")[1]) if "." in raw else 0
    tol = 0.5 * 10 ** -dec + 1e-9
    for a, b in itertools.permutations(nums, 2):
        r = a / b
        if abs(abs(r - 1) * 100 - x) <= tol or abs(r * 100 - x) <= tol and x < 100:
            return True
        if r > 1:
            for k in spans:
                if abs((r ** (1 / k) - 1) * 100 - x) <= tol:
                    return True
    return False


def numbers_unsupported(path: Path, facts: list[dict]) -> list[tuple[int, str]]:
    """Every figure in a page's text (title, bodies, table cells) must be in a fact (within rounding) or shown as arithmetic on the
    page: the writer deriving a number in prose is the commonest correctness failure ("7x" where the facts give 5x, a 86% title
    whose bullet says 86% of something else). Each is a finding on its page, so that page's writer regenerates it."""
    try:
        from pptx import Presentation
        vals = []
        for f in facts:
            for m in _NUM.finditer(str(f.get("text") or "")):
                try:
                    vals.append(float(m.group(1).replace(",", "")))
                except ValueError:
                    pass

        pct_vals = []
        for f in facts:
            for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*(?:%|percent|per cent|pp\b)", str(f.get("text") or ""), re.I):
                try:
                    pct_vals.append(float(m.group(1).replace(",", "")))
                except ValueError:
                    pass
        for f in facts:                                      # a workbook keeps a percent as a fraction
            for m in re.finditer(r"(?<![\d.])(-?[01]?\.\d{3,})(?![\d.])", str(f.get("text") or "")):
                pct_vals.append(float(m.group(1)) * 100)        # ("| EBITDA margin | % | 0.1879 |" is 18.79%)
        ftext = " ".join(str(f.get("text") or "") for f in facts).lower()

        def known(x: float, raw: str) -> bool:
            dec = len(raw.split(".")[1]) if "." in raw else 0
            return any(abs(v - x) <= max(abs(v) * 0.015, 0.5 * 10 ** -dec) for v in vals)
        out = []
        for i, sl in enumerate(Presentation(str(path)).slides, 1):
            if i == 1 and sum(len(sh.text_frame.text.split()) for sh in sl.shapes if sh.has_text_frame) < 40:
                continue                                          # a cover carries no figures; a first page that is a content page does (ds11: invented budget on slide 1)
            if "computed:1" in (getattr(sl, "name", "") or ""):
                continue                                          # a page drawn from the user's model is traced cell by cell
            texts = [sh.text_frame.text for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip()
                     and not _NUMBERING.fullmatch(sh.text_frame.text) and not _MARKS.match(sh.name or "")]
            for sh in sl.shapes:
                if getattr(sh, "has_table", False) and sh.has_table:
                    texts += [c.text_frame.text for r in sh.table.rows for c in r.cells if c.text_frame.text.strip()]
            if not texts:
                continue
            page = " ".join(texts)
            made = set()                               # numbers the page itself derives: 'a / b = c', 'a x b = c'
            for mm in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*(?:[=≈]|equals|is about)\s*(\d[\d,]*(?:\.\d+)?)", page):
                made.add(mm.group(2).replace(",", ""))
            for mm in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*=\s*(\d[\d,]*(?:\.\d+)?)[^\d=.]{1,40}?(?:-|−|–|\bminus\b|\bless\b|ناقص|\+|\bplus\b|زائد|\bوبعد طرح\b)[^\d=.]{0,10}(\d[\d,]*(?:\.\d+)?)", page):
                c, a, b = (float(g.replace(",", "")) for g in mm.groups())
                if min(abs(a - b - c), abs(a + b - c)) <= 0.06:           # "5.3 = 85 for the agreed sites minus 79.7", when it is so
                    made.update(g.replace(",", "") for g in mm.groups())
            for mm in re.finditer(r"\d[\d,.]*[a-zA-Z%]{0,3}\s*(?:/|÷|×|x|\+|-|–)\s*\d[\d,.]*[a-zA-Z%]{0,3}\s*(?:=|≈)?\s*(\d[\d,]*(?:\.\d+)?)?", page):
                for nm_ in re.findall(r"\d[\d,]*(?:\.\d+)?", mm.group(0)):      # the operands of shown arithmetic are shown, not invented
                    made.add(nm_.replace(",", ""))
            for x in texts:                            # the key of a scoring table on the page ("85+ = 4; 80-84 = 3; 76-79 = 2") sets
                steps = re.findall(r"(\d[\d,.]*)?\s*[-–+]?\s*(\d[\d,.]*)?[^\d=؛،;]{0,24}=\s?[0-5](?![\d.,]*\d)", x)      # its own limits: no fact has them
                if len(steps) >= 3:
                    made.update(g.rstrip(".,").replace(",", "") for st in steps for g in st if g)
            pcts = pct_vals + [float(v.replace(",", "")) for v in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*%", page)]
            bad = set()
            for t in texts:
                for m in _NUM.finditer(t):
                    raw, unit = m.group(1), (m.group(2) or "").lower()
                    digits = len(re.sub(r"\D", "", raw))
                    if re.fullmatch(r"(19|20)\d\d", raw) or (digits < 2 and unit not in ("x", "×", "%")):
                        continue
                    if re.match(_POINTS, t[m.end():]) and _a_gap(float(raw.replace(",", "")), raw, pcts):
                        continue                  # "0.7 percentage points" between 3.1% and 2.4%: shown arithmetic
                    try:
                        x = float(raw.replace(",", ""))
                    except ValueError:
                        continue
                    if raw.replace(",", "") in made:
                        continue
                    if unit == "%":                     # a percentage must be a percentage in the facts (60% is not the 60 attendees)
                        if not any(abs(v - x) <= max(abs(v) * 0.015, 0.05) for v in pct_vals) and \
                                not _page_pct(x, raw, page):
                            bad.add(raw + "%")
                        continue
                    if not known(x, raw):
                        bad.add(raw + (unit if unit in ("x", "×", "%") else ""))
            for dom in sorted(set(re.findall(r"\b[a-z0-9][a-z0-9-]{2,}\.(?:com|app|io|org|net|ai|co|gov|edu)\b", page.lower()))):
                if dom not in ftext:
                    out.append((i, f"the page cites '{dom}', which is not in the facts or the attachments: remove the claim or use a source from the facts"))
            if bad:
                out.append((i, "figures " + ", ".join(sorted(bad)[:8]) + " are in no fact and the page shows no arithmetic: use the fact's own "
                               "value, or compute it in the script from fact values and show the sum in the Source line"))
        return out
    except Exception:  # noqa: BLE001
        return []


def structured_checks(path: Path, brief: str = "", chat=None) -> list[tuple[int, str]]:
    """The structured path's deterministic checks on a code deck. A check that cannot run is skipped, never a finding."""
    try:
        slides = slide_dicts(path)
        from engines.forge import build as B, consistency as CON, synthesis as SY
    except Exception:  # noqa: BLE001
        return []
    found: list[tuple[int, str]] = []
    try:
        from engines.forge import layoutcheck as _LC
        found += _LC.findings(path)
    except Exception as _e:  # noqa: BLE001 - a check that cannot run is skipped, never a finding
        swallowed(_e, "forge.codedeck.layoutcheck")
    runs = [CON.check, B.repeat_checks, B.date_checks, B.tie_checks, B.arith_checks]
    if SY.checks_on():
        runs.append(SY.deck_checks)
    for fn in runs:
        try:
            for n, msgs in fn(slides).items():
                found += [(n, m) for m in msgs]
        except Exception:  # noqa: BLE001
            continue
    try:                                              # a comparable-company page names the subject's own industry
        from engines.forge import peers as PE
        from pptx import Presentation
        pages = [{"title": next((sh.text_frame.text for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip()), ""),
                  "text": " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
                  + " ".join(c.text_frame.text for sh in sl.shapes if getattr(sh, "has_table", False) and sh.has_table
                             for r in sh.table.rows for c in r.cells)} for sl in Presentation(str(path)).slides]
        gen = PE.industry_findings(pages, str(brief), chat) if chat else {}      # the general rule: classify every peer
        for n, msgs in (gen or PE.peer_findings(pages, str(brief))).items():     # the small table when it cannot
            found += [(n, m) for m in msgs]
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "forge.codedeck.peer_findings")
    return found


def slides_of(path: Path) -> list[dict]:
    """The deck's pages as the reviewers' outline expects them: archetype and title (the first text on the page)."""
    from pptx import Presentation
    out = []
    for i, sl in enumerate(Presentation(str(path)).slides, 1):
        t = next((sh.text_frame.text.strip() for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip()), "")
        out.append({"archetype": "cover" if i == 1 else "slide", "title": t})
    return out


_TYPE_WORDS = (("cycle", r"\b(cycle|loop|flywheel|circular|closed circuit)\b"), ("process", r"\b(steps?|stages?|process|workflow|timeline)\b"),
               ("chart", r"\b(grew|growth|revenue|share|trend|margin|%|cagr)\b"), ("table", r"\b(compare|comparison|versus|peers?|comps)\b"))


LIB_TYPES = {"cycle": "cycle", "process": "process_flow", "funnel": "funnel", "pyramid": "pyramid", "venn": "venn",
             "timeline": "timeline", "matrix": "matrix"}


def page_types(outline: list[dict], want_slides: int = 0) -> list[tuple[int, str]]:
    """[(slide number, slide type)] for the pages whose type the company skill says has a library layout: the index is
    asked once per page, here, so the check below does not depend on the writer's memory."""
    try:
        from engines.forge import company_skill as CS
        sk = CS.active() or CS.Skill(CS.build(None))
    except Exception:  # noqa: BLE001
        return []
    has_cover = any(o.get("archetype") == "cover" for o in outline)
    out = []
    for i, x in enumerate(outline, 1):
        if x.get("archetype") in ("cover", "agenda", "section_divider", "closing"):
            continue
        text = " ".join([str(x.get("title") or "")] + [str(d) for d in x.get("dashes") or []]).lower()
        st = x.get("archetype") if x.get("archetype") in sk.d["slide_types"] else None
        ex = x.get("exhibit") if isinstance(x.get("exhibit"), dict) else {}
        want = str(ex.get("library_kind") or ex.get("kind") or "").lower()       # the MD author's own decision wins
        for k, v in LIB_TYPES.items():
            if want in (k, v):
                st = k
        for k, rx in _TYPE_WORDS:
            if not st and re.search(rx, text):
                st = k
        if st in LIB_TYPES and sk.library(st):
            out.append((i if has_cover else i + 1, st))
    return out


def library_findings(pairs: list[tuple[int, str]], usage: dict) -> list[tuple[int, str]]:
    """Pages the skill typed as cycle/process/funnel... that were drawn without a library layout: each is a finding on that
    page, so the per-page repair rebuilds it from the library (a plain table or loose shapes is not accepted)."""
    lib = {u.get("page") for u in usage.get("library", [])}
    drawn = {d.get("page") for d in usage.get("drawn", [])}
    bad = []
    for n, st in pairs:
        if n in lib or n in drawn:              # drawn = K.cycle / K.chevrons, which ask the library first
            continue
        kind = LIB_TYPES[st]
        extra = ""
        bad.append((n, f"this is a {st} page and the library has {kind} layouts: draw it with K.library('{kind}', items, box) "
                       f"and use K.cycle / K.chevrons only if it returns None{extra}"))
    return bad


def variety_findings(usage: dict) -> list[tuple[int, str]]:
    """Deck-level variety (Hamza's page review of the water deck, 9 Dec): no library layout twice in a deck, no icon twice on a
    slide or on neighbouring slides. Each is a finding on the LATER page, so that page alone is rewritten with another layout/icon."""
    out: list[tuple[int, str]] = []
    seen: dict = {}
    for u in usage.get("library", []):
        pg, it = u.get("page"), u.get("item")
        if not pg or not it:
            continue
        if it in seen and seen[it] != pg:
            out.append((pg, f"this page uses the same library layout as page {seen[it]}: a deck never shows one visual twice; choose a "
                            "different layout (another K.library kind, a chart, a table or a map) for this page"))
        seen.setdefault(it, pg)
    last: dict = {}
    for u in usage.get("icons", []):
        pg, ic = u.get("page"), u.get("icon")
        if not pg or not ic:
            continue
        if ic in last and abs(pg - last[ic]) <= 1:
            out.append((pg, f"the icon '{u.get('meaning')}' repeats one used on page {last[ic]}: an icon is never reused on the same or the "
                            "next slide; use a different icon or none"))
        last[ic] = pg
    return out


def skill_notes(outline: list[dict]) -> str:
    """What the company skill (engines/forge/company_skill.py) says for each page: slide type, chart kind, whether icons
    belong, and the client's colours. The writer follows these answers instead of guessing; a cycle page must be drawn with
    K.cycle. Empty when the skill cannot be built (then the writer works from the kit alone)."""
    try:
        from engines.forge import company_skill as CS
        sk = CS.active() or CS.Skill(CS.build(None))
    except Exception:  # noqa: BLE001 - no skill: no notes, said in the log by the caller
        return ""
    ovr = CS.overrides()
    roles = sk.d["colors"]["roles"]
    prim = (ovr.get("colors") or {}).get("primary") or roles.get("dk2") or roles.get("accent1")
    acc = (ovr.get("colors") or {}).get("accent") or roles.get("accent2")
    lines = ["COMPANY SKILL (ask-and-answer; follow it, do not guess). Series colours: " + ", ".join(sk.series_colors(4))]
    if prim:
        lines.append(f"Start the script with K.set_theme(primary='{str(prim).lstrip('#')}'" + (f", accent='{str(acc).lstrip('#')}'" if acc else "") + ") so the deck wears the client's colours.")
    lines.append("Icons: K.icon(sl, 'meaning', x, y, d) places a library icon or returns False when none fits honestly; use icons on a page only when the page's note says allowed, and give EVERY item an icon or none.")
    lines += [f"Learned preference: {n}" for n in ovr.get("notes") or []]
    for i, x in enumerate((o for o in outline if o.get("archetype") not in ("agenda", "section_divider")), 1):
        text = " ".join([str(x.get("title") or "")] + [str(d) for d in x.get("dashes") or []]).lower()
        st = x.get("archetype") if x.get("archetype") in sk.d["slide_types"] else None
        for k, rx in _TYPE_WORDS:
            if not st and re.search(rx, text):
                st = k
        try:
            pl = sk.plan({"slide_type": st or "text", "title": x.get("title"), "intent": text[:80],
                          "n_items": len(x.get("dashes") or [])})
        except Exception:  # noqa: BLE001
            continue
        bits = [f"page {i}: type {pl['slide_type']}"]
        if pl["slide_type"] == "cycle":
            bits.append("DRAW A CYCLE with K.cycle (one node per stage)")
        elif pl["slide_type"] == "process":
            bits.append("draw a process with K.chevrons")
        if pl.get("chart"):
            bits.append(f"chart kind {pl['chart']['kind']} ({pl['chart']['use']})")
        bits.append("icons " + ("allowed" if pl["icons"]["allowed"] else "none: " + pl["icons"]["why"]))
        lines.append("- " + "; ".join(bits))
        try:
            eg = CS.example(pl["slide_type"], text)
        except Exception:  # noqa: BLE001
            eg = None
        if eg:                                          # the closest worked example: structure, density and look to match
            lines.append(f"  closest reference page ({eg['deck']} p{eg['page']}, {eg['words']} words, title \"{eg['title'][:90]}\"): {eg['layout']}")
    return "\n".join(lines)


def write(chat, model: str, *, brief: str, analysis: str, outline: list[dict], facts: list[dict], out_dir: Path,
          theme: str = "", skill: str = "", rounds: int = 2, log=print, review=None, want_slides: int = 0) -> dict | None:
    """chat(system, user, max_tokens) -> str. Returns {"pptx", "script", "issues", "calls"} or None when no run produced a
    file (the caller falls back to the other writers)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    try:                                           # the deck guide (DECK_GUIDE.md), on every deck (0.0.33)
        from engines.forge.build import deck_guide as _dg
        guide = _dg()
    except Exception:  # noqa: BLE001 - no guide: the kit alone
        guide = ""
    skill = "\n\n".join(x for x in (skill_notes(outline), skill, guide) if x)
    script, pptx = out_dir / "deck_script.py", out_dir / "deck.pptx"
    system = SYSTEM.replace("{kit}", KIT_API)
    canon, canon_block = {}, ""
    if os.environ.get("MH_CANON", "1") != "0" and len(facts) >= 20:       # one value per quantity, fixed before the writer starts
        try:
            from engines.forge import canon as _CN
            canon = _CN.build(lambda sy, us, mt: chat(sy, us, mt), facts)
            canon_block = _CN.block(canon)
            _req = _CN.required(lambda sy, us, mt: chat(sy, us, mt), outline, facts)
            canon["required"] = _req
            canon_block = "\n\n".join(x for x in (canon_block, _CN.required_block(_req)) if x)
            (out_dir / "canon.json").write_text(json.dumps(canon, indent=1))
        except Exception as _ce:  # noqa: BLE001
            log(f"code deck: canonical figures skipped: {_ce}")
    user = (f"BRIEF:\n{brief}\n\n" + (f"THE ANALYSIS (what the deck concludes):\n{analysis}\n\n" if analysis else "")
            + "DOT-DASH OUTLINE (dots are the action titles, dashes the supporting facts; write each page to prove its title):\n"
            + "\n".join(json.dumps({k: v for k, v in x.items() if k in ("title", "dashes", "archetype", "so_what", "exhibit")})
                        for x in outline if x.get("archetype") not in ("agenda", "section_divider"))
            + ("\n\n" + canon_block if canon_block else "")
            + "\n\nFACTS:\n" + "\n".join(f"- {f['text']}  [source: {f.get('source') or f.get('src') or 'research'}]" for f in facts)
            + (f"\n\nCLIENT LOOK: {theme}" if theme else "") + _master_note() + (f"\n\n{skill}" if skill else ""))
    par = os.environ.get("MH_DECK_PARALLEL", "1") != "0" and len(_page_entries(outline)) >= 3
    fix_pages: dict = {}
    calls, best, best_issues, best_score, msgs, prev_code = 0, None, None, None, user, ""
    best_usage = {}
    budget = float(os.environ.get("MH_DECK_CODE_BUDGET_S", "0") or 0)   # no wall clock: `rounds` caps the repair rounds
    t0 = time.monotonic()
    last = 0.0
    for k in range(rounds + 1):
        # a deck with open findings is not finished: the clock stretches (to 2.2x) while more than 5 remain, so a repair round
        # that would fix them is not cut off (water17 stopped with 43 open findings after 157 s of repair)
        cap_ = budget * (2.2 if best is not None and len(best_issues or []) > 5 else 1.0)
        if best is not None and budget and (time.monotonic() - t0) + last > cap_:
            log(f"code deck: stopping repair after round {k - 1}: the {budget:.0f} s time budget would be exceeded")
            break
        t_round = time.monotonic()
        calls += 1
        code = ""
        if par and (k == 0 or fix_pages):                    # every page at once: the deck takes the time of its slowest page
            try:
                if k == 0:
                    fns_ = write_pages_parallel(chat, system, user, outline, canon, log)
                    code = _assemble(fns_, len(_page_entries(outline)), _f_dict(canon)) if fns_ else ""
                else:
                    fns_ = write_pages_parallel(chat, system, user, outline, canon, log, only=fix_pages, current=prev_code)
                    code = prev_code
                    for nm_, src_ in fns_.items():
                        old_ = _functions(code).get(nm_)
                        if old_:
                            code = code.replace(old_, src_.rstrip() + "\n", 1)
                calls += len(fns_)
            except Exception as e:  # noqa: BLE001
                log(f"code deck: parallel pages failed, writing the whole script: {e}")
                code = ""
        for attempt in (0, 1) if not code else ():                  # one retry: a dropped connection is not a reason to lose the deck
            try:
                code = _code(chat(system, msgs, 40000))
                if k and prev_code and (merged := splice(prev_code, code)):
                    code = merged
                break
            except Exception as e:  # noqa: BLE001
                log(f"code deck: model call failed (attempt {attempt + 1}): {e}")
        if not code:
            break
        script.write_text(code)
        ok, err = _run(script, pptx)
        usage = {}
        try:
            usage = json.loads(Path(str(pptx) + ".usage.json").read_text())
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "forge.codedeck.step355")
        if not ok:
            log(f"code deck round {k}: script failed: {err[-200:]}")
            msgs = (user + f"\n\nYOUR PREVIOUS SCRIPT:\n```python\n{code}\n```\n\nIt failed:\n{err}\nReturn the full corrected script.")
            continue
        try:
            from engines.forge import deckedit as _DE
            _DE.strip_effects(pptx)               # no shadows or effects anywhere, whatever the script drew
        except Exception as e:  # noqa: BLE001
            log(f"code deck: could not strip effects: {e}")
        issues = [(n_, f"the page's code raised an error, so it is half drawn: {m_}. Fix the call that failed (check the K helper's arguments) and draw the whole page")
                  for n_, m_ in PAGE_ERRORS] + lint_file(pptx, brief) + structured_checks(pptx, brief, lambda sy, us, mt: chat(sy, us, mt)) + numbers_unsupported(pptx, facts)
        try:
            from engines.forge import canon as _CN
            from pptx import Presentation as _P
            _pages = [" ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame) + " " + " ".join(
                c.text_frame.text for sh in sl.shapes if getattr(sh, "has_table", False) and sh.has_table for r in sh.table.rows for c in r.cells)
                for sl in _P(str(pptx)).slides]
            issues = issues + [(n, "[canon] " + m) for n, m in _CN.findings(canon, _pages) + _CN.currency_findings(_pages)]
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "forge.codedeck.canon")
        from pptx import Presentation as _P
        n_made = len(_P(str(pptx)).slides)
        if want_slides and not (want_slides <= n_made <= want_slides + 2):
            issues.append((0, f"the deck has {n_made} slides; the brief and outline call for {want_slides}: one page per outline entry, plus the cover"))
        want = [m for m in re.findall(r"type (cycle|process|pyramid_funnel|venn_overlap|timeline_roadmap|matrix_framework)", skill)]
        if want and not usage.get("library") and not usage.get("cycle_used"):
            issues.append((0, "no library layout was used although the skill named page types that have one (" + ", ".join(sorted(set(want)))
                           + "): draw those pages with K.library(...) first, falling back to K.cycle / K.chevrons only when it returns None"))
        issues += library_findings(page_types(outline, want_slides), usage) + variety_findings(usage)
        if re.search(r"icons allowed", skill) and not usage.get("icons"):
            issues.append((0, "no icon was used although the skill allows icons on some pages: place K.icon(...) on every item of those pages"))
        score = None
        if review is not None and (not issues or k == rounds):   # the panel (4 calls, the dearest step) judges a deck whose lint is clean or the final round: repairs first, so a spend cap can never stop a deck with open findings (water21)
            try:
                score, found = review(pptx)
                issues = issues + [(n, t) for n, t in found]
            except Exception as e:  # noqa: BLE001 - a review that cannot run is reported, never silent
                log(f"code deck round {k}: review failed: {e}")
                issues = issues + [(0, f"the review panel could not run: {type(e).__name__}")]
        better = best is None or (score or 0) > (best_score or 0) or (score == best_score and len(issues) <= len(best_issues))
        if better:
            best, best_issues, best_score = pptx.read_bytes(), issues, score
            best_usage = {"library_layouts": usage.get("library", []), "icons": usage.get("icons", []), "charts": usage.get("charts", [])}
            (out_dir / "deck_best.py").write_text(code)
        last = time.monotonic() - t_round
        log(f"code deck round {k}: {len(issues)} findings in {last:.0f} s")
        if not issues or k == rounds:
            break
        bad_n = sorted({n for n, _ in issues if n})
        fns = _functions(code)
        if bad_n and all(n == 0 or n > 0 for n in bad_n) and not any(n == 0 for n, _ in issues) and fns:
            names = [f"slide_{n - 1:02d}" if f"slide_{n - 1:02d}" in fns else f"slide_{n:02d}" for n in bad_n]
            pages = [n for n in names if n in fns]
        else:
            pages = []
        listing = "\n".join(f"- slide {n}: {t}" for n, t in issues[:25])
        fix_pages = {}
        if par:                                     # flagged pages are rewritten in parallel
            for n, t in issues:
                if n:
                    nm_ = f"slide_{n - 1:02d}" if f"slide_{n - 1:02d}" in fns else f"slide_{n:02d}"
                    fix_pages.setdefault(nm_, []).append(t)
            fix_pages = {nm_: "\n".join(f"- {t}" for t in ts[:8]) for nm_, ts in fix_pages.items() if nm_ in fns}
        if pages:                                   # rebuild only the flagged pages: the rest of the deck is kept as it is
            msgs = (user + f"\n\nTHE CURRENT SCRIPT:\n```python\n{code}\n```\n\nA reviewer found these problems:\n{listing}\n\n"
                    f"Rewrite ONLY the functions {', '.join(pages)} (complete `def` blocks, changing the layout or exhibit where "
                    "the problem is a weak visual, not just the wording). Return those functions in one code block and nothing else.")
        else:
            msgs = (user + f"\n\nYOUR PREVIOUS SCRIPT:\n```python\n{code}\n```\n\nA reviewer found these problems; fix each and "
                    "return the full script:\n" + listing)
        prev_code = code
    if best is None:
        return None
    pptx.write_bytes(best)
    try:
        best_issues = _empty_pass(chat, system, user, outline, canon, pptx, script, out_dir, best_issues or [], log, facts)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "forge.codedeck.empty_pass")
    settle_deck(pptx, log)
    return {"pptx": str(pptx), "script": str(out_dir / "deck_best.py"), "issues": best_issues or [], "calls": calls,
            "score": best_score, "usage": {**best_usage, "skill_asks": skill.count("- page ")}}


def settle_deck(pptx: Path, log=print) -> list[str]:
    """The script's own coordinates put a two-line title over the chart's caption and bullets under the So-what bar
    (MADS deck, Dec 2026): every deck this path writes is settled until the checks find no overlapping text."""
    try:
        from engines.forge import settle as ST
        from engines.forge.common import load_rules
        from engines.forge.validate_pptx import validate
        R_ = load_rules()
        chk = lambda: validate(str(pptx), R_, render=True)  # noqa: E731
        done, _ = ST.settle_checked(str(pptx), chk, chk())
        if done:
            log("code deck: laid out so nothing overlaps: " + "; ".join(done[:8]))
        return done
    except Exception as e:  # noqa: BLE001 - said in the log; the deck stays as checked
        swallowed(e, "forge.codedeck.settle")
        log(f"code deck: the layout pass could not run ({type(e).__name__})")
        return []


def empty_pages(pptx: Path) -> list[int]:
    """Slide numbers (after the cover) that carry a title and no body: no chart, table, picture or twelve words of text."""
    from pptx import Presentation as _P
    out = []
    for i, sl in enumerate(_P(str(pptx)).slides, 1):
        if i == 1:
            continue
        body = 0
        for sh in sl.shapes:
            if sh.is_placeholder and "TITLE" in str(sh.placeholder_format.type):
                continue
            if sh.name == "ov_Logo":
                continue
            if (getattr(sh, "has_chart", False) and sh.has_chart) or (getattr(sh, "has_table", False) and sh.has_table) or sh.shape_type == 13:
                body += 99
            elif sh.has_text_frame:
                body += len(sh.text_frame.text.split())
            elif sh.shape_type == 6:
                body += 10
        if body < 12 and not re.search(r"(?i)closing|thank|contact|disclaimer", sl.slide_layout.name or "") and sl._element.cSld.get("name") not in ("ov_closing", "ov_cover"):
            out.append(i)
    return out


_FURNITURE = ("ov_Logo", "Firm", "Source", "Footnotes", "Subtitle", "ov_SectionNo", "ov_Tracker")


def bare_pages(pptx: Path) -> list[int]:
    """The empty_pages that carry nothing at all under the title but a footer or a source line. Only these may be cut from
    a finished deck: a short page ("12 releases", two cards of two words) is what the user asked for, not an empty one."""
    from pptx import Presentation as _P
    slides = list(_P(str(pptx)).slides)
    out = []
    for i in empty_pages(pptx):
        body = [sh for sh in slides[i - 1].shapes if sh.name not in _FURNITURE
                and not (sh.is_placeholder and "TITLE" in str(sh.placeholder_format.type))]
        if not any((sh.has_text_frame and sh.text_frame.text.strip()) or sh.shape_type == 6 for sh in body):
            out.append(i)
    return out


def _empty_pass(chat, system, user, outline, canon, pptx: Path, script: Path, out_dir: Path, issues: list, log, facts=None) -> list:
    """Empty pages are repaired by name, whatever else is still open: up to two passes that rewrite only those pages, each with
    its title, its facts and the reason (MADS ds4: 3 of 6 pages shipped title-only after the repair rounds ran out)."""
    best_code = out_dir / "deck_best.py"
    if not best_code.exists():
        return issues
    code = best_code.read_text()
    for _pass in range(2):
        bad = empty_pages(pptx)
        inv = [(n, t) for n, t in (numbers_unsupported(pptx, facts) if facts else [])]
        try:
            from engines.forge import render_text_check as _RTC
            inv += _RTC.findings(pptx) if os.environ.get("MH_RENDER_TEXT_CHECK", "1") != "0" else []
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "forge.codedeck.render_text")
        if not bad and not inv:
            break
        fns = _functions(code)
        fix = {}
        for n in bad:
            nm = f"slide_{n - 1:02d}" if f"slide_{n - 1:02d}" in fns else f"slide_{n:02d}"
            if nm in fns:
                fix[nm] = ("- this page came out as a title and no content: draw its exhibit and its supporting points from the facts "
                           "(copy numbers from the facts as literals; if a figure is missing say so on the page, never default it to 0)")
        for n, t in inv:
            nm = f"slide_{n - 1:02d}" if f"slide_{n - 1:02d}" in fns else f"slide_{n:02d}"
            if nm in fns:
                extra_ = (" Every number on the page must come from the facts: remove invented figures, budgets, targets and benchmarks; an assumption is not a fact."
                          if re.search(r"in no fact|cites '", str(t)) else "")
                fix[nm] = (fix.get(nm, "") + "\n- " + str(t) + "." + extra_).strip()
        if not fix:
            break
        log(f"code deck: empty pages {bad}: rewriting them (pass {_pass + 1})")
        fns_ = write_pages_parallel(chat, system, user, outline, canon, log, only=fix, current=code)
        new = code
        for nm_, src_ in fns_.items():
            old_ = _functions(new).get(nm_)
            if old_:
                new = new.replace(old_, src_.rstrip() + "\n", 1)
        if new == code:
            break
        script.write_text(new)
        ok, err = _run(script, pptx)
        if not ok:
            script.write_text(code)
            _run(script, pptx)
            break
        code = new
        best_code.write_text(code)
    left = empty_pages(pptx)
    inv_left = numbers_unsupported(pptx, facts) if facts else []
    return ([(n, t) for n, t in issues if not re.search(r"title and no body|in no fact", str(t))] + [(n, "the page has a title and no body") for n in left] + inv_left)


def revise(chat, run: Path, request: str, out_pptx: Path, rounds: int = 1, log=print) -> dict | None:
    """A follow-up on a code-mode deck ("fix the waterfall", "no grey text", "add a risks slide"): the earlier script is
    sent back with the request and edited, so every page the request does not touch stays exactly as it was. Returns
    {"pptx", "issues", "calls"} or None when no edited script ran."""
    prev = (run / "deck_best.py").read_text()
    work = out_pptx.parent / ".code-revise"
    work.mkdir(parents=True, exist_ok=True)
    script, tmp = work / "deck_script.py", work / "deck.pptx"
    system = SYSTEM.replace("{kit}", KIT_API) + "\nThis is an EDIT: change only what the request asks; every other page, figure and title stays as it is."
    user = f"CURRENT SCRIPT:\n```python\n{prev}\n```\n\nREQUEST: {request}\nReturn the full edited script."
    calls, best, issues = 0, None, []
    msgs = user
    for k in range(rounds + 1):
        calls += 1
        try:
            code = _code(chat(system, msgs, 40000))
        except Exception as e:  # noqa: BLE001
            log(f"code revise: model call failed: {e}")
            break
        script.write_text(code)
        ok, err = _run(script, tmp)
        if not ok:
            msgs = user + f"\n\nYour edit failed:\n{err}\nReturn the corrected full script."
            continue
        best, issues = tmp.read_bytes(), lint_file(tmp)
        (run / "deck_best.py").write_text(code)
        break
    if best is None:
        return None
    out_pptx.write_bytes(best)
    return {"pptx": str(out_pptx), "issues": issues, "calls": calls}
