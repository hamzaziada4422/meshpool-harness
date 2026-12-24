"""A request that says what goes on each slide: "Slide 1 (Summary): Title: "..." Content: a table of ...".

24 Dec 2026: the assistant's brief named three slides in Arabic, with their titles, the table and the chart, and the engine read
only English lines of the form "Slide 1: topic". It built its own three slides, a cover, a summary and a plan, and neither the
table nor the chart was in the deck. Here the brief is read in the languages people write in, and what it says about a slide
goes with that slide to its plan and to its writer."""
from __future__ import annotations

import re

_WORD = (r"slide|page|الشريحة|شريحة|السلايد|سلايد|الصفحة|diapositive|diapo|diapositiva|l[aá]mina|folie|slayt|"
         r"слайд|स्लाइड|スライド|幻灯片")
_HEAD = re.compile(rf"(?im)^[ \t]*(?:[#>*•-]+[ \t]*)?\**[ \t]*(?:{_WORD})[ \t]*(?:no\.?|number|رقم)?[ \t]*(\d{{1,2}})(?!\d)\**[ \t]*"
                   r"(?:[(\[]([^()\[\]\n]{1,80})[)\]])?\**[ \t]*(?:[:.)،,|]|[-\u2013\u2014](?!\d)|\n)[ \t]*\**[ \t]*")
_TITLE = re.compile(r"(?i)(?:\btitle\b|\bheadline\b|العنوان|\btitre\b|\bt[ií]tulo\b|\btitel\b|\bbaşlık\b)\**[ \t]*(?:\([^)\n]{0,60}\))?\**[ \t]*[:：=]?\**"
                    r"[ \t]*[\"“«‘']([^\"”»\n]{6,220})[\"”»’']")
_QUOTED = re.compile(r"^[\"“«]([^\"”»\n]{6,220})[\"”»]")
_NOT = r"(?i)(?:\bno|\bnot|\bwithout|\binstead of|\bnever|\bdon't|بدون|بلا|دون|لا|بدل)\W+(?:\w+\W+){0,2}$"
_TABLE = re.compile(r"(?i)\btables?\b|\btableau\b|\btabla\b|\btabelle\b|جدول")
_CHART = re.compile(r"(?i)\b(?:bar|column|line|pie|scatter|waterfall|stacked)?[ -]?(?:charts?|graphs?)\b|\b(?:bars|columns) (?:comparing|showing|by|of|for)\b|"
                    r"\bgraphique\b|\bgr[aá]fico\b|\bdiagramm\b|رسم(?! الخرائط)|مخطط|أعمدة|\bvisual(?:ly)? compar\w+|مقارنة مرئية|مقارنة بصرية")
_COVER = re.compile(r"(?i)^\W*(?:the )?(?:title|cover|الغلاف|غلاف|شريحة العنوان|صفحة العنوان|couverture|portada|titelfolie)(?:\s+(?:slide|page))?\W*(?:$|:)")
_SUMMARY = re.compile(r"(?i)\bsummary\b|\bsummari[sz](?:es|ing)\b|تلخص|تلخيص|\bat a glance\b|خلاصة|ملخص|\bsynth[eè]se\b|\bresumen\b|\bzusammenfassung\b")
_CLOSING = re.compile(r"(?i)\bnext steps?\b|\bclosing\b|\bconclusion\b|\bcall to action\b|الخطوات التالية|الخاتمة")
_DRAWN = {"bar_takeaway", "column_trend", "line_trend", "stacked_composition", "waterfall_bridge", "exhibit_argument", "benchmark",
          "football_field"}
# "3 slides: an opening slide that sums up ..., a slide with a chart of ... and a slide with the decision", all in one sentence
_COUNTS = {w: n for n, ws in enumerate(("two", "three|ثلاث", "four|أربع|اربع", "five|خمس", "six|ست", "seven|سبع", "eight|ثماني"), 2)
           for w in ws.split("|")}
_SAID = re.compile(r"(?i)(?<!\w)(\d{1,2}|" + "|".join(_COUNTS) + r")[ -]+(?:[a-z]+[ -]+)?(?:slides?|شرائح|سلايدات|صفحات)(?!\w)[^:\n]{0,160}:[ \t]*")
_ONE = re.compile(r"(?i)(?:^|[,،;؛.][ \t]*|[ \t]+(?=and |then |و(?:شريحة|سلايد)|ثم ))(?:(?:and|then)[ \t]+)*(?:ثم[ \t]+)?(?:"
                  r"(?:a|an|one|the)[ \t]+(?:[a-z-]+[ \t]+){0,3}?slide\b|و?(?:شريحة|سلايد)(?![ \t]*\d)(?=[ \t]))[ \t]*")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def read(brief: str) -> list[dict]:
    """[{"label", "title", "text"}] for slides 1..n in order, [] when the request does not go slide by slide from the first one."""
    req = (brief or "").split("\n--- ", 1)[0]
    at = req.translate(_DIGITS)
    heads = list(_HEAD.finditer(at))
    got: dict[int, dict] = {}
    for i, m in enumerate(heads):
        k = int(m.group(1))
        end = heads[i + 1].start() if i + 1 < len(heads) else len(req)
        text = req[m.end():end].split("\n[[", 1)[0].strip()
        if k in got or not text:
            continue
        t = _TITLE.search(text) or _QUOTED.search(text)
        got[k] = {"label": (m.group(2) or "").strip(), "title": " ".join(t.group(1).split()) if t else "", "text": text}
    if not heads:
        return _one_sentence(req)
    if len(got) < 2 or sorted(got) != list(range(1, len(got) + 1)):
        return []
    out = [got[k] for k in sorted(got)]
    if not any(re.search(r"\n[ \t]*\n", x["text"]) for x in out[:-1]):   # the paragraph after the last slide is about the whole deck
        out[-1]["text"] = re.split(r"\n[ \t]*\n", out[-1]["text"], maxsplit=1)[0].strip()
    return out


def _one_sentence(req: str) -> list[dict]:
    """The slides of "3 slides: an opening slide ..., a slide with ... and a slide with ...". Only when as many are named as are asked for."""
    for m in _SAID.finditer(req.translate(_DIGITS)):
        n = int(m.group(1)) if m.group(1).isdigit() else _COUNTS[m.group(1).lower()]
        line = req[m.end():].split("\n", 1)[0]
        ones = list(_ONE.finditer(line))
        if n < 2 or len(ones) != n or ones[0].start():
            continue
        ends = [o.start() for o in ones[1:]] + [len(line)]
        out = [{"label": "", "title": "", "text": line[o.start():e].strip(" ,،;؛.\t")} for o, e in zip(ones, ends)]
        out[-1]["text"] = re.split(r"(?<=[^\W\d_])\.[ \t]", out[-1]["text"], maxsplit=1)[0]      # the next sentence is about the whole deck
        return out
    return []


def topic(x: dict) -> str:
    """What to call the slide in the plan: its title as the request words it, else its label, else its first words."""
    if x["title"]:
        return x["title"][:200]
    first = re.split(r":\s|(?<=[a-z0-9)])\.\s|\n", x["text"], maxsplit=1)[0].strip(" *")
    return (first or x["label"])[:140]


def is_cover(x: dict) -> bool:
    return bool(_COVER.search(x["label"]) or not x["title"] and _COVER.search(x["text"]))


def is_summary(x: dict) -> bool:
    return bool(_SUMMARY.search(f"{x['label']} {'' if x['title'] else topic(x)}"))


def is_closing(x: dict) -> bool:
    return bool(_CLOSING.search(f"{x['label']} {topic(x)}"))


def exhibit(x: dict) -> str:
    """ "table" or "chart", whichever the request names first for this slide, "" when it names neither. What stands in its title is no order."""
    text = x["text"].replace(x["title"], " ") if x["title"] else x["text"]
    hits = [(m.start(), k) for k, rx in (("table", _TABLE), ("chart", _CHART)) for m in rx.finditer(text)
            if not re.search(_NOT, text[max(0, m.start() - 40):m.start()])]
    return min(hits)[1] if hits else ""


def holds(slide: dict, kind: str) -> bool:
    """Does the written slide have the table (or the chart) it was asked for?"""
    parts = [slide, *[p for p in slide.get("parts") or [] if isinstance(p, dict)]]
    if kind == "table":
        return any(p.get("rows") or isinstance(p.get("table"), dict) and p["table"].get("rows") for p in parts)
    return any(isinstance(p.get("chart"), dict) or p.get("series") or p.get("charts") for p in parts)


def settle(plan: list[dict], asked: list[dict]) -> list[dict]:
    """The plan with one entry per asked slide, in the asked order, each with what the request says about it. A cover, a summary or
    a last page the request does not have gives its place to the slide it does have."""
    if len(asked) < 2:
        return plan
    left = [dict(x) for x in plan if isinstance(x, dict)]
    out = []
    for i, a in enumerate(asked):
        words = _words(topic(a) + " " + a["label"])
        fits = sorted(((len(words & _words(x.get("title"))) / (len(words) or 1), -abs(k - i), k) for k, x in enumerate(left) if x), reverse=True)
        body = [f for f in fits if (left[f[2]].get("archetype") == "cover") == is_cover(a)]
        best = body[0] if body and (body[0][0] >= 0.4 or len(plan) == len(asked) and body[0][1] == 0) else None
        x = left[best[2]] if best else {"evidence": [], "needs": ""}
        if best:
            left[best[2]] = {}
        kind, arch = exhibit(a), x.get("archetype") or ""
        if is_cover(a):
            arch = "cover"
        elif kind == "table" and arch not in ("table_focus", "table_highlight", "benchmark"):
            arch = "table_focus"
        elif kind == "chart" and arch not in _DRAWN:
            arch = "exhibit_argument"
        elif not kind and arch in ("", "cover") or arch == "executive_summary" and not is_summary(a):
            arch = "executive_summary" if is_summary(a) else "argument_only"
        elif arch == "closing" and i < len(asked) - 1:
            arch = "argument_only"
        x.update(node=str(i + 1), archetype=arch, asked=f"slide {i + 1} of the request", the_request_says=a["text"][:2500],
                 title=a["title"] or x.get("title") or topic(a), section=x.get("section") or a["label"] or topic(a),
                 section_no=str(i + 1))
        if kind:
            x["exhibit_asked"] = kind
            x["visual"] = kind if kind == "table" else x.get("visual") if arch in _DRAWN and re.search("chart|bar|column|line", str(x.get("visual"))) else "chart"
        out.append(x)
    return out


def _words(t) -> set[str]:
    return {w for w in re.findall(r"[^\W\d_]{3,}", str(t or "").lower())}


def writer_note(x: dict) -> str:
    """What the writer of this slide is told beside the usual rules."""
    if not x.get("the_request_says"):
        return ""
    kind = x.get("exhibit_asked")
    return ("\nTHE REQUEST SAYS WHAT THIS SLIDE HOLDS (the_request_says). Do what it says: its title in its words, the rows, the columns and "
            "the figures it names, and nothing that belongs to another slide."
            + ({"table": " It asks for a table: draw it, one row per item with the columns named, not cards, bullets or a chart.",
                "chart": " It asks for a chart: draw it with every category it names. Two measures in two units are two charts side by side "
                         "(a grid with two chart parts), or the chart of the one the title is about with the other beside it in words."}.get(kind, "")))
