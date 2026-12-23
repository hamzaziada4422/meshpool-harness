"""Whether a small table of figures is one measure, so that one chart on one axis can stand in for it.

A reader compares the bars of a chart by their length, which is only fair when every bar measures the same thing. Layers,
average span and managers are all plain figures, and still three measures. The unit in the cells cannot tell (house
style puts units in the headings), so the headings are read: with the period ("2024", "FY25E", "Q1"), the scenario
("Plan", "Actual") and the numbers taken out, what is left names the measure and its unit, and it must be the same over
every value column. "2024 ($m)" and "2025 ($m)" are one measure; "Amount ($m)" and "Share (%)" are two. Headings that
cannot be shown to be one measure count as different: the native table is then the clear and complete picture.
"""
from __future__ import annotations

import re

from .table_check import _MEASURE_HEAD, _VALUE_HEAD, is_total_label, plain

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
_ALL = re.compile(r"(?i)\btotals?\b|^\s*(?:all|overall|sum)\b|إجمالي|اجمالي|مجموع|^\s*(?:جميع|كل)\b")
_RATIO = re.compile(r"(?i)margin|cagr|\brate\b|yield|\bratio\b|\bmultiple\b|\bper (?:share|unit)\b|average|\bavg\b|\bmean\b|median|"
                    r"متوسط|هامش|نسبة|معدل")
_ROW_UNIT = re.compile(r"\(([^()]*)\)\s*$|(%)\s*$")


def measure(heading) -> str:
    """What a column heading measures, with its unit, once period, scenario and numbers are taken out: "Revenue 2025
    ($m)" -> "revenue $m", "Plan" -> ""."""
    return _BREAKS.sub(" ", _NOT_MEASURE.sub(" ", plain(heading).lower())).strip()


def _positions(heading, values: list) -> bool:
    """A column that places the row (the year an office opened, its rank) and is not an amount a bar can show."""
    if _RANK.search(plain(heading)):
        return True
    if not measure(heading):                               # "2024", "Plan": the amounts of that year or scenario
        return False
    whole = all(float(v).is_integer() for v in values)
    return whole and (all(1900 <= v <= 2100 for v in values)
                      or (len(values) > 2 and sorted(values) == list(range(1, len(values) + 1))))


def _rows_differ(first_heading, labels: list) -> bool:
    """Rows that are not all one kind: measures (Revenue, Staff, Margin under "Metric"), or items and their average."""
    if first_heading and _MEASURE_HEAD.match(first_heading):
        return True
    units = {(m.group(1) or m.group(2)).lower() if (m := _ROW_UNIT.search(x)) else "" for x in labels}
    if len(units) > 1 and any(re.search(r"[%$€£]|^(?:x|pp|days?|hours?|k|m|bn|usd|eur|gbp)$", u) for u in units):
        return True
    ratio = [bool(_RATIO.search(x)) for x in labels]
    return any(ratio) and not all(ratio)


def has_total(t: dict, labels: list, columns: list) -> bool:
    """A row that totals the others, said so, named so, or seen: the last row is the sum of the rest in every column, or
    the first one is over two columns or more (in one column, "half of the plan is one project" adds up the same way).
    As a bar it would dwarf its parts, and left out it is a figure lost."""
    if t.get("total_row") or any(is_total_label(x) or _ALL.search(x) for x in labels):
        return True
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
    return not (any(_positions(h, c) for h, c in zip(heads[1:], columns)) or _rows_differ(heads[0], labels)
                or has_total(t, labels, columns))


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
    its heading goes first ("Sales per sq m, cities in Egypt"); a unit that no bar shows is added ("by region, $m")."""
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
            if head.lower() in _SMALL or _words(head) & _words(noun):      # no capital in the middle of the line
                head = head.lower()
            sub = f"{noun}{comma} {head} {rest}".rstrip() if sub else noun
    said = _words(sub) | _words(" ".join(names) if len(names) > 1 else "")
    if unit and _words(unit) - said:
        sub = f"{sub}{comma} {unit}" if sub else unit
    return sub
