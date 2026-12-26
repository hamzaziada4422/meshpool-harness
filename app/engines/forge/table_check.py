"""Tables add up and read cleanly (owner, Dec 2026: "a PPT table skill ... zero bugs"). The deck-tables skill
(defaults/skills/deck-tables/SKILL.md) states these rules; this module is what checks them, on the finished file
(any deck: engine-built, hand-edited with add_table, or written as code) and on a slide's JSON before the draw
(writer_rules.precheck), with one set of rules so the writer is told what the checker will fail.

P38 a total adds up: a row labelled Total, Subtotal or Grand total (a qualifier in brackets or after a comma is fine),
    or the last row of a table the slide JSON declares "total_row", equals the sum of the rows it totals, within the
    rounding shown. A subtotal totals the rows since the previous subtotal or total; a total totals the subtotals and
    the rows after the last of them. Averages, medians and italic benchmark rows are not added in; a "Less:" row
    with a positive figure is taken away. A column is checked only when the total and every row it totals hold a
    number in one unit: a share column only when its total is 100%, and never a rate, margin, growth, multiple or
    price column (those do not add); a total of layers, levels or span may be the whole's own figure (7, not 26). A table continued from the slide before carries that slide's rows into its sum.
P39 one unit and one number format per line of figures: the figures of one column (or one row, in a table whose
    columns are periods or whose rows are measures) share one currency, scale and unit ($m beside $bn, or % beside
    x, fails), one number of decimals per unit (12% beside 8.5% fails: write 12.0%), and a table writes negatives one
    way, (4.2) or -4.2, not both.
P40 a table fits its slide: at most rules.yaml pptx.tables.max_rows body rows (scaled to the slide's height) and
    max_columns_wide columns on a 16:9 slide (max_columns_standard on a 4:3 one), and no narrower than
    min_column_in a column on average.
P41 numbers are never left-aligned: every figure in a column of numbers is right-aligned (centred in a heat grid).

Every message names the slide, the table (its shape name), the row and the column.
"""
from __future__ import annotations

import re
from functools import lru_cache

from .common import failure as F

NAMES = {
    "P38": "Table totals add up to their rows",
    "P39": "One unit and one number format per line of a table",
    "P40": "A table fits its slide (rows and columns)",
    "P41": "Numbers in tables are right-aligned",
}
RULES = list(NAMES)

_CODES = r"USD|US\$|EUR|GBP|EGP|SAR|AED|INR|CNY|JPY|CHF|AUD|CAD"
_NUM = re.compile(r"^(?P<open>\()?\s*(?P<sign>[+\-−])?\s*(?P<cur>[$€£]|(?:" + _CODES + r")\s?)?\s*"
                  r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*"
                  r"(?P<scale>thousand|million|billion|trillion|mm|bn|tn|k|m|b|t)?\s*(?P<unit>%|pp|x|bps|bp)?\s*"
                  r"(?P<code>" + _CODES + r")?\s*(?P<close>\))?$", re.I)
_MARKS = re.compile(r"(?:\^\w+|[¹²³⁰⁴-⁹]+|\*+)\s*$")   # a footnote marker after a figure
_PLACEHOLDER = re.compile(r"(?i)^\s*(?:[-–—]|n/?a|n\.a\.|nm|none|tbc|tbd|\[gap[^\]]*\])?\s*$")
_SCALE = {"k": "k", "thousand": "k", "m": "m", "mm": "m", "million": "m", "b": "bn", "bn": "bn", "billion": "bn",
          "t": "tn", "tn": "tn", "trillion": "tn"}
_CUR = {"$": "$", "usd": "$", "us$": "$", "€": "€", "eur": "€", "£": "£", "gbp": "£"}

# a row that totals the rows above it, by its label alone: "Total", "Subtotal", "Grand total", "Total (three
# regions)", "Total, 2025". "Total revenue" is not read as one: a summary table lists "Total assets" under lines it
# does not total. The slide JSON says so with "total_row".
_TOTAL = re.compile(r"(?i)^\s*(?:grand\s+)?total\s*(?:[(,:].*)?$|^\s*sum\s*$")
_SUBTOTAL = re.compile(r"(?i)^\s*sub-?\s?total\s*(?:[(,:].*)?$")
_NOT_ADDED = re.compile(r"(?i)\b(?:mean|median|average|avg|percentile|memo|of which|o/w|incl\.?|including|"
                        r"excluding|excl\.?|benchmark|peer)\b")
_LESS = re.compile(r"(?i)^\s*(?:less\b|minus\b|deduct\b|−|-\s)")
_NOT_SUMMED_HEAD = re.compile(r"(?i)margin|growth|cagr|\brate\b|yield|ratio|multiple|\bprice\b|per share|per unit|"
                              r"average|\bavg\b|\bmean\b|median|\bx\)|\(x\)|\bindex\b|score|rank|\bdays\b|"
                              r"\byear\b|\bdate\b|\bage\b")
# a figure the whole has of its own, which is no sum of its parts (a company of three units with 7 layers each has 7, or
# 8 with the top one): anything from the smallest part up to the sum is accepted. Money always adds.
# "Level 1" and "Staff at all levels" are counts and add.
_WHOLE_HEAD = re.compile(r"(?i)^(?:(?:number|no\.?) of |management |reporting |organi[sz]ation(?:al)? |hierarchy |approval )*"
                         r"(?:layers|levels|tiers)\b(?!\s*\d)|^spans?(?: of control)?$|\btenure\b|"
                         r"\bper (?:manager|supervisor|lead|head|person|employee|fte)\b|"
                         r"^(?:عدد )?(?:ال)?(?:طبقات|مستويات)(?:\s+(?:ال)?(?:إدارية|ادارية))?$|نطاق (?:ال)?(?:إشراف|اشراف)|"
                         r"لكل (?:مدير|موظف)")
_MONEY_HEAD = re.compile(r"(?i)[$€£]|\b(?:" + _CODES + r")\b|variance|difference|\bbudget|\bcosts?\b|\brevenue\b|\bsales\b")
# periods as column headings (2024, 2025E, FY24, Q1 25, H1 2025, LTM): each row is then one measure over time
_PERIOD = re.compile(r"(?i)^\s*(?:(?:FY|CY)\s?'?\d{2}(?:\d{2})?(?:/\d{2})?|'?(?:19|20)\d{2}(?:/\d{2})?|"
                     r"(?:Q[1-4]|H[12]|[1-4]Q|9M|6M)\s?(?:FY|CY)?\s?'?(?:(?:19|20)\d{2}|\d{2})|LTM|NTM|TTM|YTD)"
                     r"(?:\s?\(?[AEFPB]\)?|\s+(?:actual|forecast|estimate|budget|plan|target))?\s*$")
# a table whose rows are measures, one value column (deal terms, a key-figures table): each row has its own unit
_MEASURE_HEAD = re.compile(r"(?i)^\s*(?:metric|measure|kpi|indicator|item|line item|term|terms|parameter|assumption|"
                           r"key figures?|figure|)\s*$")
# the same said in another form: one of these nouns anywhere in a short heading ("Key metrics", "KPIs (2025)", "Headline
# figures", "مؤشر الأداء"). "Item" and "term" count only alone or beside "line", "key", "deal": menu items are one kind.
_MEASURE_NOUN = re.compile(
    r"(?i)\b(?:metrics?|measures?|kpis?|indicators?|statistics?|stats?|parameters?|assumptions?|figures|numbers|facts?|checks?|tests?|covenants?|ratios?|criteri(?:on|a))\b|"
    r"\bat a glance\b|^(?:(?:key|main|line|headline|other|p&l|balance sheet|income statement|deal|financial)\s+)*(?:items|terms|item)$|"
    r"(?<!\w)(?:ال)?(?:مؤشر|مؤشرات|مقياس|مقاييس|إحصائيات|احصائيات|إحصاءات|احصاءات|إحصائية|احصائية|أرقام|ارقام|حقائق|"
    r"افتراض|افتراضات)(?!\w)|"
    r"^(?:ال)?(?:بيان|بند|بنود)(?:\s+(?:ال)?(?:رئيسي|رئيسية|مالي|مالية))?$")
_VALUE_HEAD = re.compile(r"(?i)^\s*(?:value|amount|figure|terms?|number|result|detail|details|)\s*$")


def rows_are_measures(head: str) -> bool:
    """The first heading of a table says that every row is a measure of its own (an empty one says it too)."""
    short = re.sub(r"\s*[(\[][^()\[\]]*[)\]]\s*$|[:\s]+$", "", head)
    return bool(_MEASURE_HEAD.match(short) or (len(short.split()) <= 5 and _MEASURE_NOUN.search(short.strip())))


@lru_cache(maxsize=1)
def _limits_base() -> dict:
    from .common import load_rules
    return dict((load_rules().get("pptx") or {}).get("tables") or {})


def limits(slide_w: float = 13.333, slide_h: float = 7.5, rules: dict | None = None) -> dict:
    """The P40 limits for a slide of this size (inches): body rows, columns, and the narrowest average column."""
    T = dict((rules or {}).get("pptx", {}).get("tables") or {}) if rules else _limits_base()
    rows = int(T.get("max_rows", 15))
    wide, std = int(T.get("max_columns_wide", 8)), int(T.get("max_columns_standard", 6))
    return {"rows": max(3, int(rows * min(1.0, slide_h / 7.5) + 1e-9)),
            "columns": wide if slide_w / max(slide_h, 0.1) >= 1.6 else std,
            "min_column_in": float(T.get("min_column_in", 0.7))}


def plain(t) -> str:
    """A cell as the reader sees it: markup and a footnote marker removed, spaces collapsed."""
    t = re.sub(r"\*\*", "", str("" if t is None else t)).replace(" ", " ")
    return re.sub(r"\s+", " ", t).strip()


def parse(cell) -> dict | None:
    """A cell that is one figure: {"v": value as shown (no scale), "dec", "key": (currency, scale, unit), "neg":
    "paren" | "minus" | None}. None for words, ranges, approximations and placeholders."""
    t = _MARKS.sub("", plain(cell))
    m = _NUM.match(t)
    if not m or bool(m.group("open")) != bool(m.group("close")):
        return None
    num = m.group("num").replace(",", "")
    neg = "paren" if m.group("open") else ("minus" if m.group("sign") in ("-", "−") else None)
    cur = (m.group("cur") or m.group("code") or "").strip().lower()
    key = (_CUR.get(cur, cur.upper()), _SCALE.get((m.group("scale") or "").lower(), ""),
           {"bps": "bp"}.get((m.group("unit") or "").lower(), (m.group("unit") or "").lower()))
    v = float(num)
    return {"v": -v if neg else v, "dec": len(num.split(".")[1]) if "." in num else 0, "key": key, "neg": neg,
            "raw": t}


def placeholder(cell) -> bool:
    return bool(_PLACEHOLDER.match(plain(cell)))


def unit_words(key: tuple) -> str:
    cur, scale, unit = key
    if not any(key):
        return "plain numbers"
    return {"%": "percent", "pp": "percentage points", "x": "multiples (x)", "bp": "basis points"}.get(
        unit, "") or (f"{cur}{scale}" if cur else f"numbers in {scale}" if scale else "")


def _fmt(v: float, dec: int, key: tuple) -> str:
    cur, scale, unit = key
    body = f"{abs(v):,.{dec}f}"
    s = f"{cur}{body}{scale}{unit}"
    return f"-{s}" if v < 0 else s


def _names(labels: list[str], k: int = 3) -> str:
    q = [f"'{x[:40]}'" for x in labels[:k]]
    return ", ".join(q) + (f" and {len(labels) - k} more" if len(labels) > k else "")


# ------------------------------------------------------------------------------------------------ one table
class Grid:
    """One table as the reader sees it: its header, its body rows as text, which rows are totals, subtotals or not
    added in, and (from the file) each body cell's alignment and the table's width."""

    def __init__(self, header, rows, name="Table", total_last=False, italic=(), align=None, width_in=None,
                 carried=None, carried_from=None):
        self.header = [plain(h) for h in header]
        self.rows = [[plain(c) for c in r] + [""] * max(0, len(self.header) - len(r)) for r in rows]
        self.name, self.total_last, self.italic = name, bool(total_last), set(italic or ())
        self.align, self.width_in = align, width_in
        self.carried = carried or []                   # rows of the slide before, for a continued table's sum
        self.carried_from = carried_from

    def label(self, i: int) -> str:
        return self.rows[i][0] if self.rows[i] else f"row {i + 1}"

    def kind(self, i: int) -> str:
        lab = self.label(i)
        if _SUBTOTAL.match(lab):
            return "subtotal"
        if _TOTAL.match(lab) or (self.total_last and i == len(self.rows) - 1):
            return "total"
        if i in self.italic or _NOT_ADDED.search(lab):
            return "skip"
        return "row"

    def numeric_cols(self) -> list[int]:
        """Value columns that are columns of figures: at least 60% of their filled cells are one figure (the
        renderer's rule for right-aligning a column)."""
        out = []
        for j in range(1, len(self.header)):
            body = [r[j] for r in self.rows if j < len(r) and not placeholder(r[j])]
            nums = [c for c in body if parse(c)]
            if nums and len(nums) >= 0.6 * len(body):
                out.append(j)
        return out


def _segments(g: Grid):
    """(total row index, the rows it totals) for every total and subtotal, as [(i, kind, [(label, row cells,
    sign)])]: a subtotal totals the rows since the last subtotal or total; a total totals the subtotals since the
    last total plus the rows after the last subtotal."""
    out = []
    leaf = [(lab, cells, 1) for lab, cells in g.carried]
    subs: list = []
    for i, r in enumerate(g.rows):
        k = g.kind(i)
        if k == "skip":
            continue
        if k == "row":
            leaf.append((g.label(i), r, -1 if _LESS.match(g.label(i)) else 1))
        elif k == "subtotal":
            out.append((i, k, list(leaf)))
            subs.append((g.label(i), r, 1))
            leaf = []
        else:
            out.append((i, k, subs + leaf))
            subs, leaf = [], []
    return out


def tail(g: Grid) -> list:
    """The rows after the table's last total: what a continuation on the next slide adds to."""
    leaf = list(g.carried)
    for i, r in enumerate(g.rows):
        k = g.kind(i)
        if k == "row":
            leaf.append((g.label(i), r))
        elif k in ("total", "subtotal"):
            leaf = []
    return leaf


def totals(g: Grid) -> list[tuple[str, str]]:
    """P38: [(check, message without the slide)]."""
    out = []
    for i, kind, parts in _segments(g):
        if len(parts) < 2:
            continue
        for j in range(1, len(g.header)):
            tot = parse(g.rows[i][j]) if j < len(g.rows[i]) else None
            if not tot:
                continue
            head = g.header[j]
            unit = tot["key"][2]
            if unit in ("x", "bp", "pp") or (unit == "%" and abs(tot["v"] - 100) > 1e-9):
                continue                                   # rates and multiples do not add; a share column sums to 100%
            if _NOT_SUMMED_HEAD.search(head):
                continue
            vals = []
            for lab, cells, sign in parts:
                p = parse(cells[j]) if j < len(cells) else None
                if not p or p["key"] != tot["key"]:
                    vals = None                            # a word, a gap or another unit: the sum is unknown
                    break
                vals.append((lab, p, sign))
            if not vals:
                continue
            dec = max([tot["dec"]] + [p["dec"] for _, p, _ in vals])
            s = sum(sign * p["v"] if not (sign < 0 and p["v"] < 0) else p["v"] for _, p, sign in vals)
            tol = 0.5 * 10 ** -dec * (len(vals) + 1) + 1e-9
            if abs(s - tot["v"]) <= tol:
                continue
            if _WHOLE_HEAD.search(head) and not tot["key"][0] and not _MONEY_HEAD.search(head) \
                    and min(p["v"] for _, p, _ in vals) <= tot["v"] <= s:
                continue                                   # the whole's own figure: 7 layers, not 26
            what = "subtotal" if kind == "subtotal" else "total"
            carried = (f" (with {len(g.carried)} rows carried from slide {g.carried_from})"
                       if g.carried and g.carried_from else "")
            out.append(("total_mismatch",
                        f"the {what} row '{g.label(i)[:40]}' shows {g.rows[i][j]} under '{head[:40]}', but the "
                        f"rows it totals ({_names([lab for lab, _, _ in vals], 4)}){carried} sum to "
                        f"{_fmt(s, dec, tot['key'])}. Correct the {what} or the rows so the {what} is their sum "
                        f"within the rounding shown, or label a row that is not their sum something other than "
                        f"'{what.capitalize()}'"))
    return out


def _lines(g: Grid):
    """The lines of figures that must share one format: ("column", j, [(row label, parsed, (i, j))]) for each value
    column of a table whose rows are items, ("row", i, [(column heading, parsed, (i, j))]) for each row across the
    period columns of a table whose columns are periods, or across the value columns of a table whose rows are
    measures."""
    vals = list(range(1, len(g.header)))
    periods = [j for j in vals if _PERIOD.match(g.header[j])]
    cols = [j for j in vals if j not in periods] if len(periods) >= 2 else vals
    by_row = periods if len(periods) >= 2 else []
    # "Area | Metric | Us | Others | Status": the second column names the measure of each row
    second = len(g.header) >= 4 and bool(g.header[1]) and rows_are_measures(g.header[1]) and not any(parse(r[1]) for r in g.rows if len(r) > 1)
    figs = [j for j in vals if any(parse(r[j]) for r in g.rows if j < len(r))]   # a "Source" column holds no figure
    if len(figs) == 1 and (_VALUE_HEAD.match(g.header[figs[0]]) or rows_are_measures(g.header[0])):
        cols = []                                          # deal terms, key figures: one measure per row
    elif not by_row and (second or _MEASURE_HEAD.match(g.header[0]) and g.header[0] != "") and len(vals) >= 2:
        by_row, cols = vals, []                            # "Metric | Gordon growth | Exit multiple"
    elif not by_row and len(vals) >= 2 and rows_are_measures(g.header[0]):
        # no heading, or one that may mean either ("Key figures by unit"): the figures decide. The rows are measures when
        # the columns disagree more often than the rows
        bad_c = sum(1 for j in vals if len({p["key"] for p in (parse(r[j]) for r in g.rows if j < len(r)) if p}) > 1)
        bad_r = sum(1 for r in g.rows if len({p["key"] for p in (parse(r[j]) for j in vals if j < len(r)) if p}) > 1)
        if bad_c > bad_r:
            by_row, cols = vals, []
    for j in cols:
        cells = [(g.label(i), parse(r[j]), (i, j)) for i, r in enumerate(g.rows) if j < len(r)]
        yield "column", j, [c for c in cells if c[1]]
    for i, r in enumerate(g.rows):
        cells = [(g.header[j], parse(r[j]), (i, j)) for j in by_row if j < len(r)]
        yield "row", i, [c for c in cells if c[1]]


def formats(g: Grid) -> list[tuple[str, str]]:
    """P39: [(check, message without the slide)]."""
    out = []
    for axis, k, cells in _lines(g):
        if len(cells) < 2:
            continue
        where = (f"the column '{g.header[k][:40]}'" if axis == "column" else f"the row '{g.label(k)[:40]}'")
        noun = "rows" if axis == "column" else "columns"
        keys: dict = {}
        for lab, p, _ in cells:
            keys.setdefault(p["key"], []).append(lab)
        if len(keys) > 1:
            parts = "; ".join(f"{unit_words(key) or 'no unit'} in {noun} {_names(labs)}" for key, labs in keys.items())
            out.append(("mixed_units", f"{where} mixes units ({parts}). Give every figure in it one currency, scale "
                                       "and unit, and put the unit in the heading (\"Revenue ($m)\")"))
            continue
        decs: dict = {}
        for lab, p, _ in cells:
            decs.setdefault(p["dec"], []).append(lab)
        if len(decs) > 1:
            parts = "; ".join(f"{d} decimal{'s' if d != 1 else ''} in {noun} {_names(labs)}"
                              for d, labs in sorted(decs.items()))
            top = max(decs)
            out.append(("mixed_decimals", f"{where} shows figures to different decimals ({parts}). Show every "
                                          f"figure in it to {top} decimal{'s' if top != 1 else ''} (12.0%, not 12%, "
                                          "beside 8.5%)"))
    styles: dict = {}
    for i, r in enumerate(g.rows):
        for j in range(1, len(r)):
            p = parse(r[j])
            if p and p["neg"]:
                styles.setdefault(p["neg"], []).append(f"{g.label(i)[:30]} / {g.header[j][:30] if j < len(g.header) else j}")
    if len(styles) > 1:
        out.append(("mixed_negatives", f"negatives are written two ways: in brackets at {_names(styles['paren'], 2)} "
                                       f"and with a minus sign at {_names(styles['minus'], 2)}. Write every negative "
                                       "one way in a table: (4.2) in a financial table, -4.2 elsewhere"))
    return out


def size(g: Grid, lim: dict, part: bool = False) -> list[tuple[str, str]]:
    """P40: [(check, message without the slide)]. part: a table in a grid region (its width is checked when known)."""
    out = []
    nb, nc = len(g.rows), len(g.header)
    if nb > lim["rows"]:
        out.append(("table_rows", f"{nb} body rows; a slide holds at most {lim['rows']} (rows "
                                  f"'{g.label(lim['rows'])[:40]}' to '{g.label(nb - 1)[:40]}' are past it). Keep the "
                                  "rows that carry the message and group the rest as one 'Other' row, or split the "
                                  "table across two slides"))
    if nc > lim["columns"]:
        extra = [h or f"column {j + 1}" for j, h in enumerate(g.header)][lim["columns"]:]
        past = f"the columns {_names(extra)} are" if len(extra) > 1 else f"the column {_names(extra)} is"
        out.append(("table_columns", f"{nc} columns; a slide this size holds at most {lim['columns']} ({past} past "
                                     "it). Drop or merge columns, or move the detail to an appendix table"))
    elif g.width_in and nc and g.width_in / nc < lim["min_column_in"] - 1e-6:
        out.append(("table_columns", f"{nc} columns in {g.width_in:.1f} in, {g.width_in / nc:.2f} in a column on "
                                     f"average (at least {lim['min_column_in']:g} in reads): drop columns or give the "
                                     "table a wider region"))
    return out


def alignment(g: Grid) -> list[tuple[str, str]]:
    """P41 (from the file): a figure in a column of figures that is left-aligned."""
    if not g.align:
        return []
    out = []
    for j in g.numeric_cols():
        left = [g.label(i) for i, r in enumerate(g.rows)
                if j < len(r) and parse(r[j]) and i < len(g.align) and j < len(g.align[i]) and g.align[i][j] == "left"]
        if left:
            out.append(("number_left_aligned", f"figures are left-aligned in the column '{g.header[j][:40]}' (rows "
                                               f"{_names(left)}). Right-align every figure in a column of numbers so "
                                               "the digits line up"))
    return out


# ------------------------------------------------------------------------------------------------ the finished file
def _align_of(cell) -> str:
    from pptx.enum.text import PP_ALIGN
    for p in cell.text_frame.paragraphs:
        if p.text.strip():
            a = p.alignment
            if a == PP_ALIGN.RIGHT:
                return "right"
            if a == PP_ALIGN.CENTER:
                return "center"
            return "left"                                  # unset inherits the left of the text defaults
    return "none"


def _italic(cell) -> bool:
    runs = [r for p in cell.text_frame.paragraphs for r in p.runs if r.text.strip()]
    return bool(runs) and all(r.font.italic for r in runs)


def _bold(cell) -> bool:
    runs = [r for p in cell.text_frame.paragraphs for r in p.runs if r.text.strip()]
    return bool(runs) and all(r.font.bold for r in runs)


def _header_rows(tb) -> int:
    """1, or 2 when the first row is a group row (a heading merged over several columns)."""
    if len(tb.rows) > 2 and any(tb.cell(0, c).is_merge_origin and tb.cell(0, c).span_width > 1
                                for c in range(len(tb.columns))):
        return 2
    return 1


def _key(t) -> str:
    return re.sub(r"[^a-z0-9]+", "", plain(t).lower())


def _title(sl) -> str:
    try:
        return (sl.shapes.title.text_frame.text or "").strip() if sl.shapes.title is not None else ""
    except Exception:  # noqa: BLE001 - a slide without a title placeholder
        return ""


def file_grids(prs, plan: dict | None = None) -> list[tuple[int, object, Grid]]:
    """(slide number, shape, Grid) for every native table, in slide order. plan: the provenance plan
    (render.plan_cells): a table it records with total_row has its last row read as the total when that row is the
    plan's last row (a table split across slides carries its total to the last part)."""
    out = []
    tails: dict = {}
    for n, sl in enumerate(prs.slides, 1):
        cont = bool(re.search(r"\(continued\)\s*$", _title(sl)))
        tabs = (plan or {}).get(str(n)) or []
        for sh in sl.shapes:
            if not (getattr(sh, "has_table", False) and sh.has_table):
                continue
            tb = sh.table
            if len(tb.rows) < 2 or len(tb.columns) < 2:
                continue
            h = _header_rows(tb)
            header = [tb.cell(h - 1, c).text for c in range(len(tb.columns))]
            rows = [[tb.cell(r, c).text for c in range(len(tb.columns))] for r in range(h, len(tb.rows))]
            align = [[_align_of(tb.cell(r, c)) for c in range(len(tb.columns))] for r in range(h, len(tb.rows))]
            italic = [i for i, r in enumerate(range(h, len(tb.rows))) if _italic(tb.cell(r, 0))]
            total_last = False
            hk = [_key(x) for x in header]
            for t in tabs:
                if t.get("kind") == "table" and t.get("total_row") and t.get("rows") and rows and \
                        sum(1 for c in t.get("columns") or [] if _key(c) in hk) >= min(2, len(hk)):
                    # the renderer draws a total row bold: a plain last row is not the total the plan named
                    total_last = _key(t["rows"][-1][0] if t["rows"][-1] else "") == _key(rows[-1][0]) and \
                        _bold(tb.cell(len(tb.rows) - 1, 0))
            sig = "|".join(hk)
            carried = tails.get(sig, (None, []))
            g = Grid(header, rows, sh.name, total_last, italic, align, sh.width / 914400,
                     carried=carried[1] if cont and carried[0] == n - 1 else None,
                     carried_from=n - 1 if cont and carried[0] == n - 1 else None)
            tails[sig] = (n, tail(g))
            out.append((n, sh, g))
    return out


def deck_failures(path: str, plan: dict | None = None, rules: dict | None = None) -> list[dict]:
    """P38-P41 on a finished .pptx."""
    from pptx import Presentation
    prs = Presentation(path)
    W, H = prs.slide_width / 914400, prs.slide_height / 914400
    lim = limits(W, H, rules)
    out: list[dict] = []
    grids = file_grids(prs, plan)
    per_slide: dict = {}
    for n, _, _ in grids:
        per_slide[n] = per_slide.get(n, 0) + 1
    seen: dict = {}
    for n, sh, g in grids:
        seen[n] = seen.get(n, 0) + 1                       # the table by its shape name, and which one when several
        where = f"Slide {n}, table '{sh.name}'" + (f" ({seen[n]} of {per_slide[n]} on the slide)"
                                                   if per_slide[n] > 1 else "") + ": "
        for rule, fn, scope in (("P38", totals, "content"), ("P39", formats, "content"),
                                ("P40", lambda g_: size(g_, lim), "content"), ("P41", alignment, "renderer")):
            for check, msg in fn(g):
                out.append(F(rule, check, where + msg + ".", slide=n, shape=sh.name, fix_scope=scope))
    return out


# ------------------------------------------------------------------------------------------------ the slide JSON
def is_total_label(label) -> bool:
    """A row label the check reads as a total or subtotal ("Total", "Subtotal", "Grand total (all regions)")."""
    lab = plain(label.get("text") or label.get("lead") or "" if isinstance(label, dict) else label)
    return bool(_TOTAL.match(lab) or _SUBTOTAL.match(lab))


def has_total(t: dict) -> bool:
    """A table JSON with a total or subtotal row (declared, or labelled so): cutting rows from it would leave a total
    that no longer adds up to the rows shown."""
    if not isinstance(t, dict):
        return False
    if t.get("total_row"):
        return True
    return any(is_total_label(r[0]) for r in t.get("rows") or [] if isinstance(r, list) and r)


def slide_grids(s: dict) -> list[tuple[str, Grid, bool]]:
    """(where, Grid, is a grid part) for every table on a slide JSON, as the renderer will read it (normalize: cells as
    text, gaps handled, owner and timing columns with holes dropped)."""
    if not isinstance(s, dict):
        return []
    from .render import normalize
    try:
        ns = normalize(s)
    except Exception:  # noqa: BLE001 - a slide the renderer cannot read is the schema check's to report
        return []
    out = []
    t = ns.get("table")
    if isinstance(t, dict) and t.get("columns") and isinstance(t.get("rows"), list):
        out.append(("the table", _json_grid(t), False))
    for i, p in enumerate(ns.get("parts") or [], 1):
        if isinstance(p, dict) and p.get("type") == "table":
            tb = p.get("table") if isinstance(p.get("table"), dict) else p
            if tb.get("columns") and isinstance(tb.get("rows"), list):
                out.append((f"the table of part {i}", _json_grid(tb), True))
    return out


def raw_tables(s: dict) -> list[dict]:
    """The table dicts a slide JSON holds as written (its "table", and each table part, nested in "grid" or not), for
    fixes made in place before the slide is drawn."""
    if not isinstance(s, dict):
        return []
    out = [s["table"]] if isinstance(s.get("table"), dict) else []
    g_ = s.get("grid") if isinstance(s.get("grid"), dict) else {}
    for p in (s.get("parts") if isinstance(s.get("parts"), list) else g_.get("parts")) or []:
        if isinstance(p, dict) and p.get("type") == "table":
            tb = p.get("table") if isinstance(p.get("table"), dict) else p
            out.append(tb)
    return out


def _json_grid(t: dict) -> Grid:
    rows = [r for r in t.get("rows") or [] if isinstance(r, list)]
    return Grid(t.get("columns") or [], rows, "table", bool(t.get("total_row")),
                [i for i in t.get("italic_rows") or [] if isinstance(i, int)])


def slide_problems(s: dict, slide_w: float = 13.333, slide_h: float = 7.5) -> list[str]:
    """P38-P40 on a slide JSON, as the writer's pre-check states them: "[P38] the table: ...". The row limit is
    stated for a grid part only: a table_focus slide longer than a page continues on the next slide."""
    lim = limits(slide_w, slide_h)
    out = []
    for where, g, part in slide_grids(s):
        found = [("P38", m) for _, m in totals(g)] + [("P39", m) for _, m in formats(g)]
        found += [("P40", m) for c, m in size(g, lim) if part or c != "table_rows"]
        out += [f"[{r}] {where}: {m}" for r, m in found]
    return out


def grid_problems(rows: list, header: bool = True, slide_w: float = 13.333, slide_h: float = 7.5,
                  width_in: float | None = None) -> list[str]:
    """P38-P40 on rows a tool is about to draw (rows[0] the header when header=True): for add_table's answer."""
    if not rows:
        return []
    head = [str(c) for c in rows[0]] if header else [f"column {j + 1}" for j in range(len(rows[0]))]
    g = Grid(head, [[("" if c is None else str(c)) for c in r] for r in (rows[1:] if header else rows)],
             width_in=width_in)
    lim = limits(slide_w, slide_h)
    return [m for _, m in totals(g) + formats(g) + size(g, lim)]


# ------------------------------------------------------------------------------------------------ fixed in code
def pad_decimals(t: dict) -> list[str]:
    """A line of figures shown to different decimals, padded in place to the most it shows ("12%" beside "8.5%"
    becomes "12.0%"): the same value, written the way the rest of its line is. Only cells written as plain text or
    numbers change; a line that mixes units is left for the writer. Returns what changed."""
    cols = [plain(c.get("text") if isinstance(c, dict) else c) for c in t.get("columns") or []]
    raw = [r for r in t.get("rows") or [] if isinstance(r, list)]
    if len(cols) < 2 or not raw:
        return []
    g = Grid(cols, [[c if isinstance(c, (str, int, float)) and not isinstance(c, bool) else "\x00" for c in r]
                    for r in raw])
    done = []
    for _axis, _k, cells in _lines(g):
        if len(cells) < 2 or len({p["key"] for _, p, _ in cells}) > 1:
            continue
        top = max(p["dec"] for _, p, _ in cells)
        for _lab, p, (i, j) in cells:
            if j >= len(raw[i]) or isinstance(raw[i][j], bool) or not isinstance(raw[i][j], (str, int, float)):
                continue
            if p["dec"] >= top or "**" in str(raw[i][j]):
                continue
            txt = str(raw[i][j])
            m = re.search(r"\d[\d,]*(?:\.\d+)?", txt)
            if not m:
                continue
            num = m.group(0)
            whole, _, frac = num.partition(".")
            new = txt[:m.start()] + whole + "." + (frac + "0" * top)[:top] + txt[m.end():]
            raw[i][j] = new
            done.append(f"{plain(raw[i][0]) if raw[i] else ''} / {cols[j]}: {txt} -> {new}")
    return done
