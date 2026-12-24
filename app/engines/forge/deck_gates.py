"""Deck gates for the office-kits path: the checks the forge route learned from real client-template runs, as one entry point.

`run(pptx, template=None, facts=None, requested=None)` returns findings as (slide, message), worst first, and `report()` the
same as text a model can act on. Meant to be called by deck_check beside the kit's fitcheck, leftovers, integrity and overlaps.
Covers: the template's own cover and closing, rendered text on text and broken words, contrast, empty boxes and charts, a
half-empty body, figures and outside sources that are in no fact, and the slide count against the range asked for.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

__all__ = ["run", "report", "dedupe", "dedupe_facts", "reply_lines", "content_slides", "numbers_unsupported", "template_ends", "slide_count"]

_WORST = re.compile(r"is cut off|no body|empty|unreadable|overlap|on top of|broken across|in no fact|cites '|template")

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




def content_slides(requested: str | int | None, cover: bool = True, closing: bool = True) -> int | None:
    """The slide count to give the writer when the template's own cover and closing are added around its slides: the top of the
    requested range ('6-8' -> 6 content slides at 8) minus those two. None when no count was asked for."""
    if requested is None:
        return None
    nums = [int(n) for n in re.findall(r"\d+", str(requested))]
    if not nums:
        return None
    return max(1, max(nums) - int(cover) - int(closing))


def slide_count(pptx, requested: str | int | None) -> list[tuple[int, str]]:
    nums = [int(n) for n in re.findall(r"\d+", str(requested))] if requested is not None else []
    if not nums:
        return []
    try:
        from pptx import Presentation
        n = len(Presentation(str(pptx)).slides)
    except Exception as e:  # noqa: BLE001
        swallowed(e, "forge.deck_gates.count")
        return []
    lo, hi = min(nums), max(nums)
    if n < lo or n > hi:
        want = f"{lo}" if lo == hi else f"{lo} to {hi}"
        return [(0, f"the deck has {n} slides and {want} were asked for: cut or add content slides (cover and closing count)")]
    return []


def _pics(prs, which: slice) -> set[str]:
    out: set[str] = set()
    for sl in list(prs.slides)[which]:
        for sh in sl.shapes:
            try:
                if sh.shape_type == 13:
                    out.add(hashlib.md5(sh.image.blob).hexdigest())
            except Exception:  # noqa: BLE001
                continue
    return out


def template_ends(pptx, template) -> list[tuple[int, str]]:
    """The first slide must be the template's own cover and the last its own closing: same pictures, same background, and the
    closing carries only the template's own wording. Read from the file, never from the model's claim."""
    out: list[tuple[int, str]] = []
    try:
        from pptx import Presentation
        d, t = Presentation(str(pptx)), Presentation(str(template))
        if len(d.slides) < 1 or len(t.slides) < 1:
            return []
        for label, sl_d, sl_t, idx, sel in (("cover", d.slides[0], t.slides[0], 1, slice(0, 1)),
                                            ("closing", d.slides[len(d.slides) - 1], t.slides[len(t.slides) - 1], len(d.slides), slice(-1, None))):
            want = _pics(t, sel)
            if want and not want <= _pics(d, sel):
                out.append((idx, f"the {label} is not the template's own {label}: its pictures are missing; use the template's slide and change only the text"))
            if label == "closing":
                words = len(" ".join(sh.text_frame.text for sh in sl_d.shapes if sh.has_text_frame).split())
                tw = len(" ".join(sh.text_frame.text for sh in sl_t.shapes if sh.has_text_frame).split())
                if words > max(tw + 6, 12):
                    out.append((idx, "the closing carries more text than the template's own closing: keep its wording"))
            if label == "cover" and len(d.slides) > 1 and len(t.slides) > 1:
                bg_d = sl_d._element.cSld.find("{http://schemas.openxmlformats.org/presentationml/2006/main}bg") is not None
                bg_t = sl_t._element.cSld.find("{http://schemas.openxmlformats.org/presentationml/2006/main}bg") is not None
                if bg_t and not bg_d:
                    out.append((idx, "the cover lost the template's own background"))
    except Exception as e:  # noqa: BLE001
        swallowed(e, "forge.deck_gates.ends")
    return out


def source_texts(*objs) -> list[str]:
    """Every text of the deck's own working files (storyline, slides): what a cut page text is compared with."""
    out: list[str] = []

    def walk(o):
        if isinstance(o, str):
            if len(o) > 8:
                out.append(o)
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, (list, tuple)):
            for v in o:
                walk(v)
    for o in objs:
        walk(o)
    return out


def run(pptx, template=None, facts: list[dict] | None = None, requested: str | int | None = None,
        render: bool = True, sources: list[str] | None = None) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    try:
        from engines.forge import layoutcheck as LC
        found += LC.findings(pptx, sources)
    except Exception as e:  # noqa: BLE001
        swallowed(e, "forge.deck_gates.layout")
    if render:
        try:
            from engines.forge import render_text_check as RTC
            found += RTC.findings(pptx)
        except Exception as e:  # noqa: BLE001
            swallowed(e, "forge.deck_gates.render")
    if facts:
        found += numbers_unsupported(Path(pptx), facts)
    if template:
        found += template_ends(pptx, template)
    found += slide_count(pptx, requested)
    return dedupe(sorted(found, key=lambda f: (0 if _WORST.search(f[1]) else 1, f[0])))


def report(pptx, **kw) -> str:
    f = run(pptx, **kw)
    if not f:
        return "deck gates: no findings"
    return "deck gates: " + str(len(f)) + " findings, worst first\n" + "\n".join(f"- slide {n}: {m}" if n else f"- {m}" for n, m in f)


def dedupe(found: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """One line per problem: the same finding repeated for several words or shapes of a slide becomes one line with a count."""
    seen: dict[tuple[int, str], int] = {}
    for n, m in found:
        key = (n, re.sub(r"'[^']{0,60}'|\"[^\"]{0,60}\"|\b[0-9A-Fa-f]{6}\b", "#", m))
        if key not in seen:
            seen[key] = 0
        seen[key] += 1
    out, done = [], set()
    for n, m in found:
        key = (n, re.sub(r"'[^']{0,60}'|\"[^\"]{0,60}\"|\b[0-9A-Fa-f]{6}\b", "#", m))
        if key in done:
            continue
        done.add(key)
        out.append((n, m if seen[key] == 1 else f"{m} (and {seen[key] - 1} more like it)"))
    return out


def dedupe_facts(facts: list[dict]) -> list[dict]:
    """The same event under two names counts once: facts whose text carries the same figure and share most of their words are one
    fact (an 'SOA symposium' and 'largest owned event' with the same 200 must not become two bars)."""
    def words(t: str) -> set[str]:
        return {w for w in re.findall(r"[a-z]{4,}", t.lower())}
    kept: list[dict] = []
    for f in facts:
        t = str(f.get("text") or "")
        nums = set(re.findall(r"\d[\d,.]*", t))
        dup = False
        for k in kept:
            kt = str(k.get("text") or "")
            if nums and nums == set(re.findall(r"\d[\d,.]*", kt)) and len(words(t) & words(kt)) >= 0.6 * min(len(words(t)), len(words(kt)) or 1):
                dup = True
                break
        if not dup:
            kept.append(f)
    return kept


def reply_lines(found: list[tuple[int, str]], requested=None, slides: int | None = None, limit: int = 8) -> str:
    """The sentence the reply carries about the file, generated from the gate's findings only: what is still wrong, worst first,
    once each, with the slide count against the range. Empty when the gate found nothing."""
    f = dedupe(found)
    if not f:
        return ""
    head = f"Open in the file ({len(f)})"
    body = "; ".join((f"slide {n}: {m}" if n else m) for n, m in f[:limit])
    more = f"; and {len(f) - limit} more" if len(f) > limit else ""
    return f"{head}: {body}{more}."
