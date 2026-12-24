"""Whether a small table of figures is one measure, so that one chart on one axis can stand in for it.

A reader compares the bars of a chart by their length, which is only fair when every bar measures the same thing. Layers,
average span and managers are all plain figures, and still three measures. The unit in the cells cannot tell (house
style puts units in the headings), so the headings are read: with the period ("2024", "FY25E", "Q1"), the scenario
("Plan", "Actual") and the numbers taken out, what is left names the measure and its unit, and it must be the same over
every value column. "2024 ($m)" and "2025 ($m)" are one measure; "Amount ($m)" and "Share (%)" are two. When the
headings are only periods or scenarios ("Before", "After"), the rows are read too: they must be items of one kind
(regions, plants) and not measures of their own (layers, managers, days to approve). Tables that
cannot be shown to be one measure count as different: the native table is then the clear and complete picture.
"""
from __future__ import annotations

import re

from .table_check import _VALUE_HEAD, is_total_label, parse, plain, rows_are_measures

_WHEN = (r"\b(?:fy|cy|hy|q|h)\s?'?\d+(?:[aefpb]\b)?|\b[1-4][qh]\b|'?(?:19|20)\d{2}\s?[aefpb]\b|'?\d+(?:[.,/]\d+)*|\b(?:ltm|ntm|ttm|ytd|mtd|"
         r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|"
         r"nov(?:ember)?|dec(?:ember)?|يناير|فبراير|مارس|أبريل|ابريل|مايو|يونيو|يوليو|أغسطس|اغسطس|سبتمبر|أكتوبر|اكتوبر|"
         r"نوفمبر|ديسمبر|first|second|third|fourth|(?:ال)?(?:أول|اول|ثاني|ثالث|رابع)(?:ى|ة)?)\b")
_SCENARIO = (r"\b(?:actuals?|plan(?:ned)?|budget(?:ed)?|forecasts?|estimated?|expected|projected|targets?|goal|results?|"
             r"outturn|flexed|revised|original|approved|latest|current|today|now|future|before|after|"
             r"last year|this year|prior year|previous year|prior|previous|baseline|base|stretch|low|mid|high|upside|downside|case|"
             r"(?:ال)?(?:فعلي|فعلية|مخطط|مخططة|خطة|موازنة|ميزانية|مستهدف|مستهدفة|هدف|متوقع|متوقعة|حالي|حالية|سابق|سابقة)|"
             r"قبل|بعد)\b")
_NOT_MEASURE = re.compile(f"{_WHEN}|{_SCENARIO}", re.I)
_BREAKS = re.compile(r"[\s()\[\]{},.:;'\"/\\_–—-]+")       # "%", "$" and "+" stay: they are part of the measure
_RANK = re.compile(r"(?i)\brank(?:ing|ed)?\b|\bposition\b|\bpriority\b|^\s*(?:#|no\.?)\s*$|ترتيب|مرتبة")
# a heading that dates the row: "Founded", "Year built", "Opening year", "In service since". Beside a noun the same word counts
# or sizes things ("Homes built", "Built area", "Registered users"), and "Visitors a year" or "to date" is an amount.
_DATED = re.compile(
    r"(?i)^(?:(?:year|date|when|first|last|originally|newly|fully)\s+)*(?:re-?)?(?:founded|established|built|constructed|created|"
    r"opened|opens|launched|completed|commissioned|inaugurated|incorporated|registered|chartered|renovated|refurbished|"
    r"restored|converted|extended|listed|born|died|invented|discovered|patented|published|introduced|started|began|begun|formed|"
    r"closed|closes|ended|ends|expires|acquired|joined|planted|settled|demolished|in service)"
    r"(?=\s*(?:$|[(,:/]|(?:in|on|by|as|at|to|from|year|date)\b))|"
    r"^(?:founding|foundation|opening|construction|completion|launch|birth|incorporation|start|end|closing|expiry|vintage)$|"
    r"\bsince$|^date\b|(?<!to )(?<!to-)\bdate$|^year(?: of\b.*)?$|\(year\)$|"
    r"\b(?:\w+ing|foundation|construction|completion|launch|birth|incorporation|start|end|expiry|build|model|target) year$|"
    r"^(?:ال)?(?:سنة|عام|تاريخ)(?!\w)|\bمنذ$|"
    r"^(?:تأسس|تأسست|(?:ال)?تأسيس|افتتح|افتتحت|(?:ال)?افتتاح|بني|بنيت|(?:ال)?بناء|(?:ال)?إنشاء|أنشئ|أنشئت|(?:ال)?إطلاق|أطلق|"
    r"أطلقت)(?:\s+(?:في|عام|سنة).*)?$")
_ALL = re.compile(r"(?i)\btotals?\b|^\s*(?:all|overall|sum)\b|إجمالي|اجمالي|مجموع|^\s*(?:جميع|كل)\b")
_RATIO = re.compile(r"(?i)margin|cagr|\brate\b|yield|\bratio\b|\bmultiple\b|\bper (?:share|unit)\b|average|\bavg\b|\bmean\b|median|"
                    r"متوسط|هامش|نسبة|معدل")
_ROW_UNIT = re.compile(r"\(([^()]*)\)\s*$|(%)\s*$")
# a first heading that does not say what the rows are ("Area", "Topic"), beside the ones table_check knows ("Metric")
_VAGUE_HEAD = re.compile(r"(?i)^\s*(?:areas?|topics?|themes?|aspects?|dimensions?|factors?|elements?|criteri(?:on|a)|descriptions?|"
                         r"details?|outcomes?|results?|objectives?|goals?|what\b.*|measured?\b.*|"
                         r"(?:ال)?(?:مؤشر|مقياس|بند|مجال|عنصر|معيار|نتيجة|هدف|وصف|جانب|محور)(?:ات)?)\s*$")
# a row label that is a measure by itself ("Days to approve", "Staff per manager"); "8 to 30 days" is a class of items
_MEASURE_ROW = re.compile(r"(?i)\bper\b|(?<!\d )(?<!\d)\b(?:minutes?|hours?|days|weeks|months)\b|%|\blength of\b|"
                          r"\b(?:number|share|percentage|cost|time) (?:of|to)\b|(?<!part )(?<!full )(?<!part-)(?<!full-)\b(?:time|size|speed|"
                          r"count|turnover|headcount)\s*$|"
                          r"(?<!\w)(?:لكل|عدد|مدة|زمن|(?:ال)?(?:أيام|ايام|ساعات|دقائق|أسابيع|اسابيع))(?!\w)")
# nouns of amounts a label ends with: two different ones ("Management layers", "Managers") are two measures. "Sales"
# beside "Marketing" is a department, "Sales suite" a product, and a "Harbour store" one of the stores.
_AMOUNT = re.compile(r"(?i)\b(revenue|sales|income|cost|expense|profit|earnings|ebitda|ebit|cash|debt|capex|asset|staff|employee|"
                     r"people|manager|layer|level|span|customer|patient|visit|visitor|booking|order|handover|output|defect|error|"
                     r"complaint|accident|incident|score|price|volume|stock|downtime|uptime|overtime|scrap|waste|wait|delay|satisfaction|"
                     r"retention|churn|utili[sz]ation|occupancy|productivity)s?(?:\s+(?:of|in|to|at|on|for|by|who|involved)\b.*)?\s*$|"
                     r"^\s*(stores|shops|sites|beds|units|teachers|nurses|drivers)\s*$|"
                     r"(?<!\w)(?:ال)?(إيرادات|مبيعات|تكلفة|تكاليف|أرباح|موظفين|موظفون|عملاء|مديرين|مديرون|طلبات|زيارات|شكاوى|"
                     r"مستويات|عيوب)(?!\w)")
# rows further apart than this, under headings that name no measure, are not one measure; the second is for a table with
# decimals in some rows only
SPREAD_MAX = (20, 5)


def measure(heading) -> str:
    """What a column heading measures, with its unit, once period, scenario and numbers are taken out: "Revenue 2025
    ($m)" -> "revenue $m", "Plan" -> ""."""
    return _BREAKS.sub(" ", _NOT_MEASURE.sub(" ", plain(heading).lower())).strip()


def _years(heading: str, cells: list) -> bool:
    """A column of calendar years: digits and nothing else ("2027", not "2,027" or "$2027"). 1900 to 2100 is a year under
    any heading; an older or a later one ("1788", "859") is told by a heading that dates the row ("Founded")."""
    c = [plain(v) for v in cells]
    if not all(v.isdigit() and len(v) in (3, 4) for v in c):
        return False
    y = [int(v) for v in c]
    return (1900 <= min(y) and max(y) <= 2100) or (1000 <= max(y) < 2200 and bool(_DATED.search(heading)))


def _positions(heads: list, cells: list, columns: list) -> bool:
    """A column that places the row (the year an office opened, its rank) and is not an amount a bar can show. The year of
    a milestone is one under any heading, "Plan" and "Actual" too."""
    if any(_RANK.search(h) for h in heads) or any(map(_years, heads, cells)):
        return True
    ranks = [len(c) > 2 and sorted(c) == list(range(1, len(c) + 1)) for c in columns]
    if len(columns) > 1 and all(ranks):                    # places in 2024 and in 2025
        return True
    return any(r and measure(h) for r, h in zip(ranks, heads))    # "2025": 3, 1, 2 can be the amounts of that year


def _names_measure(heads: list, cells: list) -> bool:
    """The value headings, or a currency in every cell, say what is measured. "Before" and "After", "2025", "Value" and a
    bare "%" do not: what the figures are is then up to the row labels."""
    if all(re.search(r"[$€£]", plain(v)) for c in cells for v in c):
        return True
    return all((m := measure(h)) not in ("", "%", "x", "pp") and not _VALUE_HEAD.match(m) for h in heads)


def _rows_differ(heads: list, labels: list, cells: list) -> bool:
    """Rows that are not all one kind: measures (Revenue, Staff, Margin under "Metric"), or items and their average."""
    if heads[0] and rows_are_measures(heads[0]):
        return True
    units = {(m.group(1) or m.group(2)).lower() if (m := _ROW_UNIT.search(x)) else "" for x in labels}
    if len(units) > 1 and any(re.search(r"[%$€£]|^(?:x|pp|days?|hours?|k|m|bn|usd|eur|gbp)$", u) for u in units):
        return True
    own = [bool(_RATIO.search(x) or _MEASURE_ROW.search(x)) for x in labels]
    if any(own) and not all(own):
        return True
    if _names_measure(heads[1:], cells):
        return False
    if not heads[0] or _VAGUE_HEAD.match(heads[0]) or any(own):
        return True
    if len({next(filter(None, m.groups())).lower() for x in labels if (m := _AMOUNT.search(x))}) > 1:
        return True
    rows = list(zip(*cells))                               # the figures tell too: 6.1 days beside 410 operations, 1,210
    size = [max(abs(p["v"]) for v in r if (p := parse(v))) for r in rows if any(map(parse, r))]    # pupils beside 24 a class
    whole = {all((p := parse(v)) and not p["dec"] for v in r) for r in rows}
    return len(cells) > 1 and min(size, default=0) * SPREAD_MAX[len(whole) > 1] < max(size, default=0)


def has_total(t: dict, labels: list, columns: list) -> bool:
    """A row (or a last column) that totals the others, said so, named so, or seen: the last row is the sum of the rest in every column, or
    the first one is over two columns or more (in one column, "half of the plan is one project" adds up the same way).
    As a bar it would dwarf its parts, and left out it is a figure lost."""
    if t.get("total_row") or any(is_total_label(x) or _ALL.search(x) for x in labels):
        return True
    if len(columns) > 2 and all(abs(r[-1] - sum(r[:-1])) <= 0.005 * abs(r[-1]) for r in zip(*columns)):
        return True                                        # the last column adds the others: "Q1", "Q2", "H1"
    n = len(labels)
    return n > 2 and any(all(any(c) and abs(c[k] - (sum(c) - c[k])) <= 0.005 * abs(c[k]) for c in columns)
                         for k in ((0, n - 1) if len(columns) > 1 else (n - 1,)))


def one_measure(t: dict, columns: list) -> bool:
    """True when every value column of the table measures one thing and every row is a part, not a total or an average.
    `columns` holds the figures of each value column."""
    if t.get("groups") or t.get("italic_rows"):            # headings over the columns, an average row: lost in a chart
        return False
    heads = [plain(h) for h in (t.get("columns") or [])]
    labels = [plain(r[0]) for r in t.get("rows") or []]
    if len(columns) > 1 and (len({measure(h) for h in heads[1:]}) > 1 or not all(heads[1:])):
        return False
    cells = [[r[j] for r in t["rows"]] for j in range(1, len(columns) + 1)]
    return not (_positions(heads[1:], cells, columns) or _rows_differ(heads, labels, cells) or has_total(t, labels, columns))


# ------------------------------------------------------------- what the headings said, kept when the chart is drawn
_ON_LABEL = {"%": "%", "x": "x", "pp": "pp"}               # units printed on every bar
_IN_HEAD = re.compile(r"\s*[(\[]([^()\[\]]+)[)\]]\s*$")
_WORD = {"$": "usd", "us$": "usd", "dollars": "usd", "dollar": "usd", "€": "eur", "euro": "eur", "euros": "eur", "£": "gbp",
         "m": "million", "mn": "million", "mm": "million", "millions": "million", "b": "billion", "bn": "billion",
         "billions": "billion", "k": "thousand", "thousands": "thousand", "'000": "thousand", "000": "thousand"}
_SMALL = {"of", "in", "per", "by", "the", "a", "an", "and", "to", "for", "at", "number"}


def label_unit(heads: list) -> str:
    """The unit every value heading ends with, when a bar can carry it on its label: "2024 (%)", "2025 (%)" -> "%"."""
    found = {(m.group(1).strip().lower() if (m := _IN_HEAD.search(plain(h))) else "") for h in heads}
    return _ON_LABEL.get(found.pop(), "") if len(found) == 1 else ""


def _words(text) -> set[str]:
    raw = re.findall(r"us\$|[$€£]|[^\W_]+", plain(text).lower())
    return {_WORD.get(x, x[:-1] if len(x) > 3 and x.endswith("s") else x) for x in raw} - _SMALL


def chart_subtitle(s: dict, chart: dict) -> str:
    """The slide's subtitle with what the table's headings said and the chart would lose: one series has no legend, so
    its heading goes first ("Sales per sq m: Cities in Egypt"); a unit that no bar shows is added ("by region, $m").
    The writer's words keep their capitals, since the first one can be a name ("US imports, 2025"); only a small word
    that can never be one is lowered ("Sales per sq m, by city")."""
    sub, unit = str(s.get("subtitle") or "").strip(), str(chart.get("unit") or "")
    names = [plain(se["name"]) for se in chart["series"]]
    unit = "" if unit in _ON_LABEL else unit
    comma = "،" if re.search(r"[\u0600-\u06ff]", sub + names[0]) else ","
    if len(names) == 1:
        inside = _IN_HEAD.search(names[0])
        noun = names[0][:inside.start()] if inside else names[0]
        in_head = inside.group(1).strip() if inside else ""
        unit = unit or ("" if in_head.lower() in _ON_LABEL else in_head)
        if not _VALUE_HEAD.match(noun) and _words(noun) - _words(sub) - _words(s.get("title")):
            head, _, rest = sub.partition(" ")
            if head.capitalize() == head and head.lower() in _SMALL:
                head = head.lower()
            sub = f"{noun}{':' if head[:1].isupper() else comma} {head} {rest}".rstrip() if sub else noun
    said = _words(sub) | _words(" ".join(names) if len(names) > 1 else "")
    if unit and _words(unit) - said:
        sub = f"{sub}{comma} {unit}" if sub else unit
    return sub
