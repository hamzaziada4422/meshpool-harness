"""Numbers as printed in financial statements, read into numbers (English and Arabic pages).

    parse("(1,284,560)")          -> Num(value=-1284560, ...)
    parse("١٬٢٨٤٬٥٦٠")             -> Num(value=1284560, ...)      Eastern digits and the Arabic thousands mark
    parse("-")                    -> Num(value=0, dash=True)        a dash in a statement means nil
    parse("1.284.560", "eu")      -> Num(value=1284560)             the column's own separator style

A column of a statement uses one separator style. column_style() reads it from all the strings of the column, and parse()
then never has to guess a single "1.234": it is a thousands mark in a "us" column only when written with a comma. Text
that is not a number (a word, a note reference) gives None, never a made-up value.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_EASTERN = {ord(c): str(i) for i, c in enumerate("٠١٢٣٤٥٦٧٨٩")}
_PERSIAN = {ord(c): str(i) for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹")}
_DIGITS = {**_EASTERN, **_PERSIAN}
_DASHES = "-\u2010\u2011\u2012\u2013\u2014\u2015\u2212\u058a\ufe58\ufe63\uff0d\u2796"   # written as escapes: no dash glyphs in the source
_MINUS = "-\u2212\u2012\u2013\u2014\ufe63\uff0d"            # a leading one of these is a minus sign
_NIL = re.compile(r"^[" + re.escape(_DASHES) + r"_~]+$|^nil$|^n/?a$|^لا\s*شيء$|^\u2014$", re.I)
_CUR = re.compile(r"(?i)(sar|aed|usd|eur|gbp|egp|kwd|qar|omr|bhd|jod|ر\.?\s?س\.?|ريال|درهم|دينار|\$|£|€|ج\.م)")
THOUSANDS_MARKS = "٬"                                  # ٬ ARABIC THOUSANDS SEPARATOR
DECIMAL_MARKS = "٫"                                    # ٫ ARABIC DECIMAL SEPARATOR


@dataclass
class Num:
    value: float | int | None
    text: str                    # the string as printed
    negative: bool = False
    dash: bool = False           # printed as a dash: nil
    percent: bool = False
    clean: bool = True           # the separators fit the column style (False: a slip worth a flag)
    note: str = ""


def digits(s: str) -> str:
    """Eastern (٠-٩) and Persian (۰-۹) digits to 0-9; the Arabic thousands and decimal marks to , and ."""
    return (s or "").translate(_DIGITS).replace(THOUSANDS_MARKS, ",").replace(DECIMAL_MARKS, ".")


def normal(s: str) -> str:
    """The form two readings of one cell are compared in: ASCII digits, no spaces, no currency, one minus style."""
    t = digits(str(s or ""))
    t = re.sub(r"[‎‏‪-‮⁦-⁩؜\s ]", "", t)
    t = _CUR.sub("", t)
    return t.replace("،", ",").replace("−", "-")


def _int_or_float(x: float):
    return int(x) if float(x).is_integer() and abs(x) < 1e15 else x


def column_style(strings: list[str]) -> str:
    """"us" (1,234.5) or "eu" (1.234,5) from the strings of one column. Default "us"."""
    eu = us = 0
    for raw in strings:
        t = normal(raw)
        t = re.sub(r"[()\-+%]", "", t)
        if not t:
            continue
        if "," in t and "." in t:
            if t.rfind(",") > t.rfind("."):
                eu += 2
            else:
                us += 2
        elif t.count(".") > 1:
            eu += 2                          # 1.284.560: dots are thousands marks
        elif t.count(",") > 1:
            us += 2
        elif "," in t:
            tail = t.split(",")[-1]
            if len(tail) != 3:
                eu += 1                      # 12,5: a decimal comma
            else:
                us += 1
        elif "." in t:
            tail = t.split(".")[-1]
            if len(tail) == 3 and len(t.split(".")[0]) <= 3:
                eu += 0                      # 1.234 in a column of others: left to the rest
    return "eu" if eu > us else "us"


def parse(raw, style: str = "us") -> Num | None:
    """The number in one printed cell, or None when it is not a number."""
    if raw is None:
        return None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return Num(_int_or_float(raw), str(raw), negative=raw < 0)
    text = str(raw)
    t = normal(text)
    if not t:
        return None
    if _NIL.match(t):
        return Num(0, text, dash=True)
    mixed = re.sub(r"[()\-+−‎‏\s]", lambda m: " " if m.group().isspace() else "", digits(text))
    if re.fullmatch(r"\d{1,3}(?:[ ,.]\d{3}){2,}", mixed.strip()) and re.search(r"\d \d{3}", mixed) \
            and re.search(r"\d[,.]\d{3}", mixed):
        # 41,027 346: thousands marked with a comma in one place and a space in another. Still 41,027,346, never 41.027
        v = float(re.sub(r"\D", "", mixed))
        neg = "(" in text or "-" in text or "−" in text
        return Num(_int_or_float(-v if neg else v), text, negative=neg, clean=False)
    neg = False
    if t.startswith("(") and t.endswith(")"):
        neg, t = True, t[1:-1]
    elif t.startswith("(") and re.fullmatch(r"\([\d.,]+", t):
        neg, t = True, t[1:]                                  # a lost closing bracket: still a negative
    elif t.endswith(")") and re.fullmatch(r"[\d.,]+\)", t):
        neg, t = True, t[:-1]
    if t and t[0] in _MINUS:
        neg, t = True, t[1:]
    elif t and t[-1] in _MINUS and len(t) > 1:
        neg, t = True, t[:-1]
    pct = t.endswith("%")
    t = t.rstrip("%").lstrip("+")
    if not t or not re.fullmatch(r"[\d.,]+", t) or not re.search(r"\d", t):
        return None
    clean = True
    if style == "eu":
        t = t.replace(".", "\0").replace(",", ".").replace("\0", ",")   # swap, then read as us
    if "," in t and "." in t:
        if t.rfind(",") > t.rfind("."):
            clean = False                                    # 1,234,56.7: the marks are out of order
        t = t.replace(",", "")
    elif t.count(".") > 1:
        t = t.replace(".", "")                               # 1.234.567 in a "us" column: a slip, still thousands
        clean = False
    elif "," in t:
        parts = t.split(",")
        if all(len(p) == 3 for p in parts[1:]) and 1 <= len(parts[0]) <= 3:
            t = "".join(parts)
        else:
            clean = False                                    # 12,34 or 1,2345: not a thousands pattern
            t = "".join(parts) if len(parts[-1]) == 3 else ".".join(["".join(parts[:-1]), parts[-1]])
    try:
        v = float(t)
    except ValueError:
        return None
    if neg:
        v = -v
    return Num(_int_or_float(v), text, negative=neg, percent=pct, clean=clean)


def looks_like_number(raw) -> bool:
    return parse(raw) is not None


def same(a, b, style: str = "us") -> bool:
    """Whether two printed readings of one cell are the same number."""
    pa, pb = parse(a, style), parse(b, style)
    if pa is None or pb is None:
        return normal(a) == normal(b)
    return pa.value == pb.value


def year_of(s) -> int | None:
    """A four-digit year in a column header (Arabic digits included), 1900 to 2099."""
    m = re.search(r"(?<!\d)(19\d\d|20\d\d)(?!\d)", digits(str(s or "")))
    return int(m.group(1)) if m else None


_HOLDS = str.maketrans({"\u2011": "-", "\u00a0": " "})


def as_typed(text: str) -> str:
    """The text as a person types it, character for character: a deck holds "2026-28" and "1.4 points" on one line with a
    hyphen and a space that do not break (engines/forge/keep_together.py), and a search or a comparison must find them."""
    return text.translate(_HOLDS)


def typed_deck(path):
    """A deck opened to be read: every text of its slides as typed (as_typed), so what looks for a number, a name or a
    sentence finds it whatever holds it on its line. Not for a deck that is saved again: its lines would lose their holds."""
    from pptx import Presentation
    prs = Presentation(path if hasattr(path, "read") else str(path))
    for sl in prs.slides:
        for t in sl._element.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}t"):
            if t.text and ("\u2011" in t.text or "\u00a0" in t.text):
                t.text = as_typed(t.text)
    return prs
