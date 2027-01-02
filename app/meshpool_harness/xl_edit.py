"""One edit to a workbook, done the way a person at the keyboard would: what is typed is stored as what it is (a date,
a percent, an amount), a new row joins its list and the total under it, a merged cell is one cell, bold words inside a
cell stay bold, and a table's header keeps its column's name. The rows themselves are moved by xl_refs."""
from __future__ import annotations

import datetime as _dt
import re

from meshpool_harness import xl_refs as R

# ------------------------------------------------------------------------------------------------ typed values
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬٪", "01234567890123456789.,%")
_CODES = "USD|EUR|GBP|EGP|SAR|AED|KWD|QAR|BHD|OMR|JOD|MAD|INR|JPY|CHF|CAD|AUD|CNY|TRY|ZAR|SEK|NOK|DKK|SGD|HKD|NZD"
_CUR = rf"US\$|E£|[$€£¥₹₪₺]|(?:{_CODES})|ج\.م\.?|ر\.س\.?|د\.إ\.?"
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+"
_AMOUNT = re.compile(rf"(?P<open>\()?\s*(?P<s1>[-−+])?\s*(?P<cur>{_CUR})?\s*(?P<s2>[-−])?\s*(?P<num>{_NUM})\s*"
                     rf"(?P<tail>%|{_CUR})?\s*(?P<close>\))?")
_EURO = re.compile(rf"\s*(?P<s>[-−])?\s*(?P<c1>€)?\s*(?P<n>\d{{1,3}}(?:\.\d{{3}})+,\d{{1,2}})\s*(?P<c2>€)?\s*")
_ISO = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[T ](\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?Z?)?")
_DMY = re.compile(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})")
_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_NAMED = (re.compile(rf"(?P<d>\d{{1,2}})(?:st|nd|rd|th)?[ -]{_MON},?[ -](?P<y>\d{{4}})", re.I),
          re.compile(rf"{_MON} (?P<d>\d{{1,2}})(?:st|nd|rd|th)?,? (?P<y>\d{{4}})", re.I))
_CODE_HEAD = re.compile(r"(?i)\b(code|sku|zip|postal|postcode|phone|mobile|tel|fax|isbn|ean|barcode|iban|serial|id)\b|account (no|number)|"
                        r"رمز|كود|هاتف|جوال|موبايل|باركود")


def _is_code(v) -> bool:
    """Digits kept as text: 00123, a barcode."""
    return isinstance(v, str) and bool(re.fullmatch(r"\d+", v.strip()))


def reads_as_figure(text: str) -> bool:
    """Text that is a number, an amount, a percent or a date as a person writes it."""
    t = re.sub(r"[\u200e\u200f\u061c\u00a0\u202f]", " ", text).strip().translate(_DIGITS)
    return any(c.isdigit() for c in t) and bool(_as_number(t, "", True) or _as_date(t, "", True))


def _fits_rates(v: str, like) -> bool:
    """The text v, a figure without a percent sign, can be one more of the rates that end in the cell `like`: a bare
    number of up to 100%, or up to twice the largest of them (1.08 under 105%). 15 is 15% where the sign is only a word
    of the format (0"%"). A price of 1,250.5 or $0.50 is no rate."""
    t = re.sub(r"[\u200e\u200f\u061c\u00a0\u202f]", " ", v).strip().translate(_DIGITS)
    got = None if "%" in t else _as_number(t, "", True)
    if got is None or re.search(r"[^#0,.]", got[1].replace("General", "")):
        return False
    most = 1 if "%" in _bare(like.number_format) else 100
    for r in range(like.row, max(0, like.row - 300), -1):
        up = like.parent._cells.get((r, like.column))
        if up is None or "%" not in str(up.number_format):
            break
        if isinstance(up.value, (int, float)) and not isinstance(up.value, bool):
            most = max(most, 2 * abs(up.value))
    return abs(got[0]) <= most


def _year(v):
    """2025 for the text "2025", else None."""
    t = v.strip().translate(_DIGITS) if isinstance(v, str) else ""
    return int(t) if re.fullmatch(r"(?:19|20)\d\d", t) else None


def _words_before(cell) -> bool:
    """The line has its name to the left of this cell: what stands here is its figure."""
    return any(isinstance(v, str) and re.search(r"[^\W\d]", v) and not v.startswith("=")
               for v in (getattr(cell.parent._cells.get((cell.row, c)), "value", None) for c in range(1, cell.column)))


def _heads_column(cell, year: int, coming=None) -> bool:
    """The year in this cell is a heading over its column: nothing is written above it, or the year before or after it
    stands beside it. coming: {(row, column): value} of cells about to be written."""
    ws, r, c = cell.parent, cell.row, cell.column

    def at(row, col):
        v = (coming or {}).get((row, col))
        return v if v is not None else getattr(ws._cells.get((row, col)), "value", None)
    if r == 1 or at(r - 1, c) in (None, ""):
        return True
    beside = [int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else _year(v) for v in (at(r, c - 1), at(r, c + 1))]
    return any(b is not None and abs(b - year) == 1 for b in beside)


def _code_like(t: str, cell, like) -> bool:
    """t goes on a column of codes: bare digits under digits kept as text. An amount, a percent or a date is no code,
    and a year kept as text over a column ("2025") is its heading."""
    if not _is_code(t) or not _is_code(like.value):
        return False
    year = _year(like.value)
    if year is not None and _heads_column(like, year):
        return _year(t) is not None and not _words_before(cell)          # a column of years
    before = above(like.parent, like)
    return len(t) == len(like.value.strip()) or (before is not None and _is_code(before.value))


def _kept_as_text(like) -> bool:
    """The cell above is formatted as text because its column is, not because it is a heading."""
    if like.number_format != "@" or not isinstance(like.value, str):
        return False
    year = _year(like.value)
    return any(c.isdigit() for c in like.value) and not (year is not None and _heads_column(like, year))


def _is_date_format(fmt) -> bool:
    from openpyxl.styles.numbers import is_date_format
    return bool(fmt) and is_date_format(str(fmt))


def _bare(fmt: str) -> str:
    """A number format without its quoted words, colours and locale marks."""
    return re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", str(fmt or ""))


def _day(y, m, d):
    try:
        return _dt.datetime(int(y), int(m), int(d))
    except ValueError:
        return None


def _as_date(t: str, fmt: str, dated: bool):
    """(date, the format to show it with when the cell has none), or None. dated: the cell, or the one above it, holds
    a date; only then is a date in words or one that could be read two ways (05/03/2026) taken as one."""
    m = _ISO.fullmatch(t)
    if m:
        d = _day(*m.groups()[:3])
        if d is None:
            return None
        if m.group(4) and int(m.group(4)) < 24 and int(m.group(5)) < 60:
            return d.replace(hour=int(m.group(4)), minute=int(m.group(5)), second=min(59, int(m.group(6) or 0))), "yyyy-mm-dd hh:mm"
        return d, "yyyy-mm-dd"
    m = _DMY.fullmatch(t)
    if m:
        a, b, y = (int(x) for x in m.groups())
        if a <= 12 and b <= 12 and a != b and not dated:
            return None
        bare = _bare(fmt).lower()
        month_first = "d" in bare and "m" in bare and bare.index("m") < bare.index("d") and not bare.startswith("y")
        if b > 12 or (a <= 12 and month_first):
            return (_day(y, a, b), "mm/dd/yyyy") if _day(y, a, b) else None
        return (_day(y, b, a), "dd/mm/yyyy") if _day(y, b, a) else None
    if not dated:
        return None
    for rx in _NAMED:
        m = rx.fullmatch(t)
        if m:
            mon = next(g for g in m.groups() if g and g[:3].lower() in _MONTHS)
            d = _day(m.group("y"), _MONTHS[mon[:3].lower()], m.group("d"))
            return (d, "d mmm yyyy") if d else None
    m = re.fullmatch(rf"{_MON}[ -](\d{{4}})", t, re.I) or re.fullmatch(r"(\d{4})-(\d{2})", t)
    if m and "d" not in _bare(fmt).lower():
        y, mon = (m.group(2), _MONTHS[m.group(1)[:3].lower()]) if not m.group(1).isdigit() else m.groups()
        d = _day(y, mon, 1)
        return (d, "mmm yyyy") if d else None
    return None


def _as_number(t: str, fmt: str, sure: bool):
    """(number, the format to show it with when the cell has none), or None when t is words, a code or a phone number."""
    m = _EURO.fullmatch(t.strip())
    if m:
        v = float(m.group("n").replace(".", "").replace(",", "."))
        return (-v if m.group("s") else v), ('"€"#,##0.00' if m.group("c1") or m.group("c2") else "#,##0.00")
    m = _AMOUNT.fullmatch(t.strip())
    if not m or bool(m.group("open")) != bool(m.group("close")):
        return None
    num, cur, tail = m.group("num"), m.group("cur"), m.group("tail")
    whole = num.replace(",", "").split(".")[0]
    pct = tail == "%"
    if cur and tail or m.group("s1") == "+" and not (pct or sure):
        return None
    if (len(whole) > 1 and whole[0] == "0") or len(num.replace(",", "").replace(".", "")) > 15:
        return None                                       # 00123, a card number: Excel would lose digits
    if m.group("open") and not (cur or tail or "," in num or "." in num or sure):
        return None                                       # (1) is a note's mark, not minus one
    v = float(num.replace(",", ""))
    neg = m.group("open") or m.group("s1") in ("-", "−") or m.group("s2")
    v = -v if neg else v
    dec = len(num.partition(".")[2])
    places = "." + "0" * dec if dec else ""
    if pct:
        if "%" in str(fmt) and "%" not in _bare(fmt):     # 0"%": the sign is only a word there
            return _whole(v), f'0{places}"%"'
        return round(v / 100, dec + 4), f"0{places}%"
    c = cur or (tail or "")
    if c:
        shown = c if c == "$" else f'"{c}"' if not c.isalpha() else f'"{c} "' if cur else f'" {c}"'
        return _whole(v), (f"{shown}#,##0{places}" if cur else f"#,##0{places}{shown}")
    return _whole(v), ("#,##0" + places if "," in num else "0" + places if num.endswith("0") and dec else "General")


def _whole(v: float):
    return int(v) if v == int(v) and abs(v) < 1e15 else v


def typed(value, cell, like=None, coming: dict | None = None):
    """(what to store, the number format to give the cell or None). A model passes what it read or was told as text
    ("2026-03-05", "75%", "$1,240.50", "450"); stored as text, a total over it ignored it. The cell's own format and
    value, or those of `like` (the cell above, for an empty one), say what it is; codes such as 00123 stay text, and
    so does anything after an apostrophe, as in Excel. coming: the cells written with this one, {(row, column): value};
    given when a year over a column is to stay a label."""
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    was = forget_day(cell)
    if cell.parent is not None:
        cell.parent.__dict__.setdefault("_typed", {}).setdefault(id(cell), (cell, cell.number_format))
    if not isinstance(value, str) or value.startswith("="):
        if isinstance(value, str) and cell.parent is not None:
            cell.parent.__dict__.setdefault("_formulas", {})[id(cell)] = cell
        return value, None
    value = ILLEGAL_CHARACTERS_RE.sub("", value)
    t = re.sub(r"[\u200e\u200f\u061c\u00a0\u202f]", " ", value).strip().translate(_DIGITS)
    if not t or len(t) > 40 or not any(c.isdigit() for c in t):
        return value, None
    if t[0] == "'":
        return (value.strip()[1:], None) if _as_number(t[1:], "", True) or _is_code(t[1:]) or _as_date(t[1:], "", True) else (value, None)
    old, fmt = cell.value, cell.number_format or "General"
    if fmt == "@" or (_is_code(old) and _is_code(t)):
        return value, None
    if old is None and like is not None and like.value is not None:
        if fmt == "General" and not isinstance(like.value, str) and (
                ("%" in t) == ("%" in str(like.number_format)) or "%" not in t and _fits_rates(t, like)):
            fmt = like.number_format or "General"         # a price under a rate is not 125050%, a rate under a price not 0
        if _kept_as_text(like) or _code_like(t, cell, like):
            return value, None
        old = like.value
    own = cell.number_format if cell.number_format != "General" else (fmt if fmt != "General" else None)
    dated = _is_date_format(fmt) or isinstance(old, (_dt.datetime, _dt.date))
    got = _as_date(t, fmt, dated)
    _note_day(t, value, cell, like, dated, was, got[0] if got else value)
    if got:
        return got[0], (own if own and _is_date_format(own) else got[1])
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", t)
    if m and (isinstance(old, (_dt.time, _dt.timedelta)) or "h" in _bare(fmt).lower()) and int(m.group(1)) < 24 and int(m.group(2)) < 60:
        return _dt.time(int(m.group(1)), int(m.group(2)), min(59, int(m.group(3) or 0))), own or "hh:mm"
    number = isinstance(old, (int, float)) and not isinstance(old, bool)
    if coming is not None and not number and fmt == "General" and _year(t) and (
            _heads_column(cell, _year(t), coming) or not _words_before(cell)):
        return value, None                                # a year over a column, or down one, is a label
    got = _as_number(t, fmt, number or not (fmt == "General" or dated))
    if got is None or (dated and got[1] == "General" and not number):
        return value, None
    if _is_code(t) and not number and fmt == "General" and _CODE_HEAD.search(_heading(cell)):
        return value, None                                # a ZIP code or a phone number under its heading
    if own and not _is_date_format(own):
        return got[0], own
    return got[0], (got[1] if got[1] != "General" else None)


# ------------------------------------------------------------------------------------------------ 01/12/2026: which is the day
def forget_day(cell) -> dict | None:
    """The cell is written again: what settle() was to decide for it is over, and is returned."""
    return cell.parent.__dict__.get("_days", {}).pop(id(cell), None) if cell.parent is not None else None


def _note_day(t: str, value: str, cell, like, dated: bool, was: dict | None, put) -> None:
    """Keep that a date like 01/12/2026 was written to this cell: settle() decides for the column, once all of it is there. known: a date
    that stood there before says how to read it. was: what was kept of this cell. put: what the cell gets for now."""
    m = _DMY.fullmatch(t)
    a, b, y = (int(x) for x in m.groups()) if m else (99, 99, 0)
    if min(a, b) > 12 or cell.parent is None:
        return
    held = cell.parent.__dict__.setdefault("_days", {})
    up = held.get(id(like)) if like is not None else None
    known = dated and all(e is None or e["known"] for e in (up, was))
    held[id(cell)] = {"cell": cell, "text": value, "a": a, "b": b, "y": y, "known": known, "put": put, "fmt": was["fmt"] if was else cell.number_format}


def _day_first(entries: list):
    """True or False when a number over 12 says it for all of these dates, None when none has one, "both" when they don't agree."""
    ways = {e["a"] > 12 for e in entries if max(e["a"], e["b"]) > 12}
    return "both" if len(ways) > 1 else ways.pop() if ways else None


def _column_way(e: dict) -> bool | None:
    """True when the dates that stood in this column before are shown with the day first, False with the month, None when they don't say."""
    c = e["cell"]
    bare = _bare(c.number_format).lower() if e["known"] else ""
    return None if "d" not in bare or "m" not in bare or bare.startswith("y") else bare.index("d") < bare.index("m")


def settle(wb) -> list[str]:
    """The dates written in this edit, read by their column: 01/12/2026 above 13/12/2026 is the first of December. Read cell by cell, the
    first twelve days of a month stayed text and the others became dates. Where no date of a column says it, they stay text, and the
    sentence for that is returned."""
    said = [x for ws in wb.worksheets for x in _no_time(ws) + _under_table(ws)]
    for ws in wb.worksheets:
        cols: dict = {}
        for e in ws.__dict__.pop("_days", {}).values():
            c = e["cell"]
            if ws._cells.get((c.row, c.column)) is c and c.value == e["put"]:             # what was written over it since stays
                cols.setdefault(c.column, []).append(e)
        beside, rows = [e for es in cols.values() for e in es], {}
        for c in [c for c, es in cols.items() if len(es) == 1 and not es[0]["known"]]:     # dates side by side: a row of months
            rows.setdefault(cols[c][0]["cell"].row, []).append(cols.pop(c)[0])
        for es in [*(cols[c] for c in sorted(cols)), *(rows[r] for r in sorted(rows))]:
            es.sort(key=lambda e: (e["cell"].row, e["cell"].column))
            first, row = _day_first(es), es[0]["cell"].row
            if first is None and es is rows.get(row):
                first = _day_first([e for e in beside if e["cell"].row == row])
                first = None if first == "both" else first
            if first is None and all(e["a"] == e["b"] for e in es):
                continue
            left, turned, by_new = [], [], []
            for e in es:
                c = e["cell"]
                own = _column_way(e)
                if isinstance(first, bool) and own is (not first) and max(e["a"], e["b"]) <= 12 and e["a"] != e["b"]:
                    turned.append(c.coordinate)                                          # 05/12 in a dd/mm column stays 5 December beside a new 12/15
                elif isinstance(first, bool):
                    day = _day(e["y"], e["b"], e["a"]) if first else _day(e["y"], e["a"], e["b"])
                    if day:
                        if e["known"] and day != e["put"]:
                            by_new.append(c.coordinate)
                        c.value = day
                        if not (e["known"] or _is_date_format(e["fmt"])) or not _is_date_format(c.number_format):
                            c.number_format = "dd/mm/yyyy" if first else "mm/dd/yyyy"
                        make_room(ws, c)
                elif not e["known"]:
                    c.value, c.number_format = e["text"], e["fmt"]
                    left.append(c.coordinate)
            if turned:
                way = "day" if not first else "month"
                said.append(f"{ws.title}: the dates in {_list(turned)} are read with the {way} first, as the column shows its dates, but another date of "
                            f"this edit can only have the {'day' if first else 'month'} first. Write them as 2026-12-31 to be sure")
            if by_new:
                said.append(f"{ws.title}: the dates in {_list(by_new)} are read with the {'day' if first else 'month'} first, because another date of this "
                            "edit can only be read so. Write them as 2026-12-31 to be sure")
            if left:
                said.append(f"{ws.title}: the dates in {_list(left)} are kept as text, because " + (
                    "some of them have the day first and others the month" if first else "nothing says which number is the day")
                    + ". Write them as 2026-12-31 to have dates")
            for col in dict.fromkeys(e["cell"].column for e in es) if isinstance(first, bool) else ():
                old: list = []
                while (c := ws._cells.get((row - len(old) - 1, col))) is not None \
                        and isinstance(c.value, str) and c.number_format != "@" and _DMY.fullmatch(c.value.strip().translate(_DIGITS)):
                    old.insert(0, c.coordinate)
                if not old:
                    continue
                said.append(f"{ws.title}: {_list(old)} above hold{'s' if len(old) == 1 else ''} dates as text from before")
    from meshpool_harness.xl_date_formats import show_dates
    show_dates(wb)
    return said


def _no_time(ws) -> list[str]:
    """What this edit wrote into a column of times that may be one and is none: 7.30 is the number 7.3 there, and 16.15 a word. What was meant
    isn't guessed. A column of times has one heading over them, two times or more (one, where the cell itself was formatted as a time), and no
    figure but those of this edit. In a form of two columns (Hall | Main, Doors open | 09:00, Guests | 12) each row is its own thing: two columns
    count only with a bold heading. 7:30 under such a cell is a time all the same."""
    from itertools import groupby
    off, timed = {}, set()
    for c, fmt in ws.__dict__.pop("_typed", {}).values():
        v = c.value
        if ws._cells.get((c.row, c.column)) is c and (isinstance(v, (int, float)) and not isinstance(v, bool) and not (0 <= v <= 1 and _is_date_format(c.number_format))
                or isinstance(v, str) and len(v) < 9 and v.strip().translate(_DIGITS)[:1].isdigit()):
            off.setdefault(c.column, {})[c.row] = c
            if "h" in _bare(fmt).lower() and "[h" not in str(fmt).lower():
                timed.add(c.coordinate)
    if not off or not any(isinstance(c.value, _dt.time) for c in ws._cells.values()):
        return []
    rows, found, like = _values_by_row(ws), [], None
    for col, new in sorted(off.items()):
        for _, run in groupby(sorted(new), key=lambda r, n=iter(range(1 << 30)): r - next(n)):
            run = list(run)
            ends, held = [run[0] - 1, run[-1] + 1], []
            for i, step in enumerate((-1, 1)):                        # up and down to an empty row
                while ends[i] in rows and len(held) < 2000:
                    if ends[i] not in new and not R._is_formula(v := rows[ends[i]].get(col)) and v is not None:
                        held.append((ends[i], v))
                    ends[i] += step
            times = [(r, v) for r, v in held if isinstance(v, _dt.time)]
            words = [(r, v) for r, v in held if isinstance(v, str) and not any(x.isdigit() for x in v)]
            if len(times) < 2 - any(new[r].coordinate in timed for r in run) or len(times) + len(words) < len(held):
                continue
            top = min(times)[0]
            over = [r for r, _ in words if r < top]
            if len(over) != 1 or sum(v not in (None, "") for v in rows[over[0]].values()) < 3 and not (ws.cell(over[0], col).font.b and not ws.cell(top, col).font.b):
                continue
            for r in list(run):
                if isinstance(v := new[r].value, str) and (m := re.fullmatch(r"(\d{1,2}):(\d{2})", v.strip().translate(_DIGITS))) and int(m[1]) < 24 and int(m[2]) < 60:
                    new[r].value, new[r].number_format = _dt.time(int(m[1]), int(m[2])), ws.cell(times[0][0], col).number_format
                    run.remove(r)
            like = like or times[0][1]
            found += [f"{new[r].coordinate} is " + (f'the text "{new[r].value}"' if isinstance(new[r].value, str) else f"the number {new[r].value:g}")
                      for r in run if not is_total_name(rows[r]) and _like_time(new[r].value)]
    if not found:
        return []
    more = f" and {len(found) - 6} more" if len(found) > 6 else ""
    return [f"{ws.title}: {', '.join(found[:6])}{more}, but the other cells of {'that column' if len(found) == 1 else 'those columns'} are times like {like:%H:%M}. "
            f"If {'a time is' if len(found) == 1 else 'times are'} meant, write {'it' if len(found) == 1 else 'them'} with a colon"]


def _like_time(v) -> bool:
    """Could this be how somebody wrote a time: 7.3, 9, 1615, "16.15", "7h30"? Not 170, 45.5 or "24/7"."""
    if isinstance(v, (int, float)):
        return 0 <= v <= 24 or v == int(v) and 100 <= v <= 2400 and v % 100 < 60
    m = re.fullmatch(r"(\d{1,2})(?:[^\d/]{0,2}(\d{2}))?[^\d/]{0,5}", str(v).strip().translate(_DIGITS))
    return bool(m) and int(m[1]) <= 24 and int(m[2] or 0) < 60


def _list(refs: list) -> str:
    return ", ".join(refs) if len(refs) < 4 else f"{refs[0]} to {refs[-1]}"


def _heading(cell) -> str:
    """The words above a cell, up its column."""
    ws = cell.parent
    for r in range(cell.row - 1, max(0, cell.row - 300), -1):
        c = ws._cells.get((r, cell.column))
        v = getattr(c, "value", None)
        if isinstance(v, str) and re.search(r"[^\W\d]", v) and not v.startswith("="):
            return v
    return ""


def above(ws, cell):
    return ws._cells.get((cell.row - 1, cell.column)) if cell.row > 1 else None


def put(ws, cell, value) -> None:
    ws.__dict__.setdefault("_put", {})[id(cell)] = cell
    v, fmt = typed(value, cell, above(ws, cell))
    cell.value = v
    if fmt:
        cell.number_format = fmt
    make_room(ws, cell)


# ------------------------------------------------------------------------------------------------ merged cells
def merged_at(ws, row: int, col: int):
    return next((m for m in ws.merged_cells.ranges if m.min_row <= row <= m.max_row and m.min_col <= col <= m.max_col), None)


def one_cell(ws, ref: str):
    """(the cell that holds what is shown at ref, "" or a note): a merged cell keeps its content in its first cell."""
    from openpyxl.cell.cell import MergedCell
    ref = str(ref).replace("$", "").upper()
    c = ws[ref]
    if not isinstance(c, MergedCell):
        return c, ""
    m = merged_at(ws, c.row, c.column)
    if m is None:                                         # left over from a merge that is gone: a cell again
        from openpyxl.cell.cell import Cell
        c = ws._cells[(c.row, c.column)] = Cell(ws, row=c.row, column=c.column)
        return c, ""
    head = ws.cell(m.min_row, m.min_col)
    return head, f" ({ref} is part of the merged cell {m.coord}, so it went into {head.coordinate})"


# ------------------------------------------------------------------------------------------------ bold words in a cell
def open_book(path, **kw):
    """(workbook, keep): cells with words in several styles are read as plain text, so the edit sees ordinary values;
    keep() puts the styled words back into those the edit did not change. Without it any edit made them all plain."""
    from openpyxl import load_workbook
    from openpyxl.cell.rich_text import CellRichText
    kw.setdefault("keep_vba", str(path).lower().endswith(".xlsm"))                   # its macros stay
    wb = load_workbook(str(path), rich_text=True, **kw)
    held = []
    for ws in wb.worksheets:
        for c in ws._cells.values():
            if isinstance(getattr(c, "value", None), CellRichText):
                rich = c.value
                c.value = str(rich)
                c.data_type = "s"
                held.append((c, c.value, rich))

    def keep():
        for c, text, rich in held:
            if c.value == text:
                c.value = rich
    return wb, keep


# ------------------------------------------------------------------------------------------------ table headers
def table_heads(wb) -> dict:
    """{(sheet object, table, column number): its header cell's value}."""
    from openpyxl.utils.cell import range_boundaries
    out = {}
    for ws in wb.worksheets:
        for tab in ws.tables.values():
            if tab.headerRowCount == 0:
                continue
            c0, r0, c1, _ = range_boundaries(tab.ref)
            for i, c in enumerate(range(c0, c1 + 1)):
                out[(id(ws), tab.displayName, i)] = getattr(ws._cells.get((r0, c)), "value", None)
    return out


def rename_columns(wb, before: dict) -> list[str]:
    """After an edit: a table column is named what its header cell says (Excel repairs a file where they differ), and
    formulas that used the old name use the new one."""
    from openpyxl.utils.cell import range_boundaries
    said = []
    for ws in wb.worksheets:
        for tab in ws.tables.values():
            cols = tab.tableColumns or []
            if tab.headerRowCount == 0 or not cols:
                continue
            c0, r0, _, _ = range_boundaries(tab.ref)
            for i, col in enumerate(cols):
                cell = ws.cell(r0, c0 + i)
                if (id(ws), tab.displayName, i) not in before or before[(id(ws), tab.displayName, i)] == cell.value:
                    continue
                taken = {str(c.name).casefold() for c in cols if c is not col}
                name = str(cell.value).strip() if cell.value not in (None, "") and not R._is_formula(cell.value) else ""
                base, k = name or f"Column{i + 1}", 2
                name = base
                while name.casefold() in taken:
                    name, k = f"{base}{k}", k + 1
                if cell.value != name:                    # Excel needs words there, each column its own
                    said.append(f"{ws.title}!{cell.coordinate} is a table header, so it now reads {name!r}")
                    cell.value, cell.number_format = name, "@"
                old, col.name = col.name, name
                _rename_in_formulas(wb, ws, tab, str(old), name)
    return said


def _rename_in_formulas(wb, home, tab, old: str, new: str) -> None:
    def esc(s):
        return re.sub(r"(['\[\]#])", r"'\1", s)
    a, b = re.escape(esc(old)), esc(new)
    inner = re.compile(rf"(\[@?){a}(?=\])|(?<=@){a}(?=\])", re.I)
    named = re.compile(rf"(?<![\w.]){re.escape(tab.displayName)}\[(?:[^\[\]]|\[[^\[\]]*\])*\]", re.I)
    here = re.compile(r"(?<![\w.\]])\[@(?:[^\[\]]|\[[^\[\]]*\])*\]")

    def fix(m):
        return inner.sub(lambda k: (k.group(1) or "") + b, m.group(0))

    def fn(text, host, _cell, _sqref):
        if "[" not in text:
            return text
        text = named.sub(fix, text)
        return here.sub(fix, text) if host == home.title else text
    R.each_formula(wb, fn)


_COLUMN = re.compile(r"(?<![\w.\]'])(?P<t>[^\W\d][\w.]*)?\[(?P<in>(?:[^\[\]]|\[[^\[\]]*\])+)\](?![\w'\[.])")


def full_names(wb) -> None:
    """Table references as Excel keeps them in a file: "[@Qty]" is only how it shows SalesT[[#This Row],[Qty]]; written
    as shown, other programs and Excel itself cannot read the formula."""
    from openpyxl.utils.cell import range_boundaries
    boxes = {ws.title: [(range_boundaries(t.ref), t.displayName) for t in ws.tables.values()] for ws in wb.worksheets}
    names = {n.casefold() for b in boxes.values() for _, n in b}
    if not names:
        return

    def spell(text, home):
        def sub(m):
            t, inner = m.group("t") or home, m.group("in").strip()
            if not t or (m.group("t") and t.casefold() not in names) or (inner.isdigit() and not m.group("t")):
                return m.group(0)
            row = re.fullmatch(r"\[#This Row\]\s*,\s*([^\[\]]+)", inner, re.I)
            if inner.startswith("@") or row:
                col = row.group(1).strip() if row else inner[1:].strip()
                return f"{t}[[#This Row],{col if col.startswith('[') else f'[{col}]'}]" if col else f"{t}[#This Row]"
            return f"{t}[{m.group('in')}]"
        parts = re.split(r'("(?:[^"]|"")*")', text)
        return "".join(x if i % 2 else _COLUMN.sub(sub, x) for i, x in enumerate(parts))

    def fn(text, host, cell, _sqref):
        if cell is None or "[" not in text:
            return text
        return spell(text, next((n for (c0, r0, c1, r1), n in boxes[host]
                                 if c0 <= cell.column <= c1 and r0 <= cell.row <= r1), None))
    R.each_formula(wb, fn)
    for ws in wb.worksheets:
        for tab in ws.tables.values():
            for col in tab.tableColumns or []:
                f = col.calculatedColumnFormula
                if f is not None and "[" in str(f.attr_text or ""):
                    f.attr_text = spell(f.attr_text, tab.displayName)


# ------------------------------------------------------------------------------------------------ a new row
_TOTAL = re.compile(
    r"(?i)(?:(?:grand|sub|overall|net|gross|final|running|monthly|annual|yearly)?[\s-]*totals?|sum|average|mean|totaux|summe|gesamt|suma|totale)"
    r"(?:\s+(?:amount|due|cost|costs|expenses?|income|sales|revenue|spend|spent|hours|paid|price|value|owed|payable|budget|"
    r"incl\.?.*|excl\.?.*|\(.*\)|for .*|per .*))?\s*:?"
    r"|(?:ال)?(?:إجمالي|اجمالي|مجموع|متوسط)(?:\s.*)?:?")
_AFTER_TOTAL = re.compile(r"(?i)\b(vat|tax|gst|discount|shipping|delivery|deposit|paid|balance|due|net|budget|remaining|per person)\b|"
                          r"ضريبة|الضريبة|خصم|الخصم|المدفوع|المتبقي|الميزانية|لكل شخص")
_NOTE = re.compile(r"(?i)\s*(\*|notes?\b|source|sources?:|ملاحظ|المصدر)")


def _values_by_row(ws) -> dict:
    out: dict = {}
    for (r, c), cell in ws._cells.items():
        v = getattr(cell, "value", None)
        if v is not None and v != "":
            out.setdefault(r, {})[c] = v
    return out


def _own_column(v, ws, row: int, col: int, ranges: bool):
    """The rows above that a formula reads in its own column: over a range (a total) or one by one (a balance)."""
    from openpyxl.utils import get_column_letter
    L = get_column_letter(col)
    return [r1 for sheet, c1, r1, c2, r2, _ in R.refs(getattr(v, "text", v) or "")
            if (sheet is None or sheet.casefold() == ws.title.casefold()) and c1 == L and r1 < row
            and ((r2 is not None and c2 == L and r2 < row) if ranges else r2 is None)]


_SUMMARY = re.compile(r"(?i)\b(?:SUM|SUBTOTAL|AGGREGATE|AVERAGE|COUNT|COUNTA|MIN|MAX|MEDIAN)\(")
_LATEST = re.compile(r"(?i)\b(last|latest|recent|past|trailing|previous)\b|آخر|الأخير|السابق")


def _sums_up(ws, row: int, cells: dict) -> bool:
    """A line of words and formulas only, one of them over the rows right above it: Count | =COUNTA(A2:A9)."""
    def reaches(r2):                                      # no empty row between
        return row > 1048576 or all(any(getattr(ws._cells.get((r, c)), "value", None) not in (None, "") for c in range(1, ws.max_column + 1))
                                    for r in range(r2 + 1, row))
    texts = [getattr(v, "text", v) for v in cells.values()]
    return all(isinstance(t, str) for t in texts) and any(
        _SUMMARY.search(t) and any((s is None or s.casefold() == ws.title.casefold()) and r2 is not None and r2 < row and reaches(r2)
                                    for s, _, _, _, r2, _ in R.refs(t))
        for t in texts if R._is_formula(t))


def is_total_line(ws, values: list) -> bool:
    """A row about to be added is a total by its name or by a formula over the rows above it."""
    label = str(next((v for v in values if isinstance(v, str) and v.strip() and not v.startswith("=")), "")).strip()
    return bool(_TOTAL.fullmatch(label)) or _sums_up(ws, 1 << 21, {j: v for j, v in enumerate(values) if v not in (None, "")})


def embolden(ws, row: int, span) -> None:
    from copy import copy
    for c in span:
        cell = ws._cells.get((row, c))
        if cell is not None:
            font = copy(cell.font)
            font.b = True
            cell.font = font


def _is_total(ws, row: int, cells: dict) -> bool:
    return is_total_name(cells) or _sums_up(ws, row, cells) or any(
        R._is_formula(getattr(v, "text", v)) and _own_column(v, ws, row, c, True) for c, v in cells.items())


def _under_total(ws, row: int, cells: dict) -> bool:
    """A line that belongs with the total above it: tax on it, a balance, a note."""
    if len(cells) == 1:
        return True
    texts = [v for v in cells.values() if isinstance(v, str) and not v.startswith("=")]
    forms = [(c, v) for c, v in cells.items() if R._is_formula(getattr(v, "text", v))]
    return bool(texts and _AFTER_TOTAL.search(texts[0])) or bool(
        forms and len(forms) + len(texts) == len(cells) and len(texts) < 2 and any(_own_column(v, ws, row, c, False) for c, v in forms))


def _adds_up(ws, row: int, cells: dict):
    """(first, last) of the rows a line adds up in one of its own columns: =SUM(B2:B9) or =B2+B3;
    None when it adds up none."""
    got = []
    for c, v in cells.items():
        v = getattr(v, "text", v)
        if not R._is_formula(v):
            continue
        L = _letter(c)
        own = [(r1, r2) for s, c1, r1, c2, r2, _ in R.refs(v) if (s is None or R._same(s, ws.title)) and c1 == L and c2 in (None, L) and r1 < row]
        if not own:
            continue
        got += [(min(r), max(r)) for r in own if r[1] and max(r) < row]
        if re.fullmatch(rf"=\s*(?:\+?\s*\$?{L}\$?\d+\s*)+", v, re.I) and (len(own) > 1 or own and is_total_name(cells)):
            rows = sorted(r1 for r1, _ in own)
            if rows == list(range(rows[0], rows[-1] + 1)):
                got.append((rows[0], rows[-1]))
    return max(got, key=lambda r: r[1] - r[0], default=None)


def is_total_name(cells: dict) -> bool:
    label = next((v for _, v in sorted(cells.items()) if isinstance(v, str) and not v.startswith("=")), "")
    return bool(_TOTAL.fullmatch(label.strip()))


def _typed_total(rows: dict, run: list, i: int) -> bool:
    """Total | 150, typed, under 100 and 50."""
    def num(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    cells = rows[run[i]]
    over = [rows[r] for r in run[:i]] if is_total_name(cells) else []
    return bool(over) and any(num(v) and len(col := [r[c] for r in over if num(r.get(c))]) and abs(sum(col) - v) < .005 for c, v in cells.items())


def _reads_rows(rows: dict, run: list, a: int, b: int) -> bool:
    """A line of run names a cell of rows a..b."""
    return any(s is None and a <= r1 <= b for r in run for v in rows[r].values() for s, _, r1, _, _, _ in _refs_of(v))


def _refs_of(v):
    v = getattr(v, "text", v)
    return R.refs(v) if R._is_formula(v) else ()


def _has_figure(cells: dict) -> bool:
    return any(not isinstance(getattr(v, "text", v), str) or R._is_formula(getattr(v, "text", v)) for v in cells.values())


def _of_the_total(rows: dict, run: list, total: int) -> bool:
    """Lines after an empty row under a list that has its total, with no heading of their own over their columns, and it
    or what follows works with that total: Income, Left over =B6-B4."""
    return _has_figure(rows[run[0]]) and _reads_rows(rows, [r for r in rows if r >= run[0]], total, run[0] - 1)


def list_end(ws, run: list, rows: dict) -> tuple[int, int]:
    """(the row of the total that ends the list, or 0; the row of a total that does not count what comes after it).

    What the lines add up says it: a total over every line from the first of the list to the one above it ends the list,
    whatever the lines under it are called. Only a later total over lines after it (the next group, or all of them)
    takes the list further. Names are asked when nothing is added up that way."""
    from meshpool_harness.xl_ends import runs_on

    def under(rs):
        return all(_is_total(ws, k, rows[k]) or _under_total(ws, k, rows[k]) for k in rs)
    end, over, start = 0, 0, next((r for r in run if _has_figure(rows[r])), run[-1])
    for i, r in enumerate(run):
        if not i or r <= start or not (_has_figure(rows[r])):
            continue
        got = _adds_up(ws, r, rows[r])
        if not end:
            if got and got[0] <= start + 1 and got[1] == r - 1 or _typed_total(rows, run, i):
                end = r
        elif got and got[1] > end and got[0] != end and (got[0] < end or not under([k for k in run if got[0] <= k < r])):
            end, over = r, end if got[0] > end else 0
    if not end:
        end = next((r for i, r in enumerate(run) if i and _is_total(ws, r, rows[r]) and under(run[i:])), 0)
        return end, 0 if end else next((r for r in reversed(run[1:-1]) if is_total_name(rows[r]) or _adds_up(ws, r, rows[r])), 0)
    after = run[run.index(end) + 1:]
    if not over and (balance := runs_on(ws, after, rows, end)):
        return 0, balance                                 # a cash book: the next month goes under the last one
    if over and any({over, end} <= {r1 for _, _, r1, _, _, _ in _refs_of(v)} and "-" not in str(getattr(v, "text", v))
                    for r in after for v in rows[r].values()):
        over = 0                                          # Grand total =B4+B7: both are counted there
    if _goes_on(ws, after, rows, end):
        return 0, end                                     # a heading, or April and May under Q1: a list goes on there
    return end, over


def _goes_on(ws, after: list, rows: dict, end: int) -> bool:
    """The lines right after the total in row `end` are another list, not lines that belong to that total."""
    heads = any(not _has_figure(rows[r]) and _has_figure(rows[n]) for r, n in zip(after, after[1:])) or bool(
        after and not _has_figure(rows[after[-1]]) and len(rows[after[-1]]) > 1)
    more = sum(any(not isinstance(getattr(v, "text", v), str) for v in rows[r].values()) for r in after) > 1
    under = all(_is_total(ws, k, rows[k]) or _under_total(ws, k, rows[k]) for k in after)
    return (heads or more) and not under and not _reads_rows(rows, [r for r in rows if r > end], end, end)


class _List:
    """The list a new row belongs to: columns c0..c1, its header row, its first and last filled rows, and tail, the
    first row of the totals right under it (0 when there are none). over: a total above the list's last line that may
    look like the list's own but does not count what is added. sure: no other list of the sheet was in question."""

    def __init__(self, c0, c1, head, first, last, tail, block=1, over=0, sure=True):
        self.c0, self.c1, self.head, self.first, self.last, self.tail, self.block = c0, c1, head, first, last, tail, block
        self.over, self.sure = over, sure


def _figures(ws, area) -> set:
    """The places in a line of the list that hold a number or a date."""
    import numbers
    return {c - area.c0 for r in range(area.first, area.last + 1) for c, v in _row_values(ws, r, range(area.c0, area.c1 + 1)).items()
            if isinstance(v, (numbers.Number, _dt.date)) and not isinstance(v, bool)}


def _find_list(ws, filled: dict, values: list):
    """The last list on the sheet that is wide enough for the values, and that holds figures where they do when there
    is one (not "Prepared by | Sam | Finance" under it); None when there is none."""
    from meshpool_harness.xl_ends import foot_total, runs_on, under_top_total
    given, lead_blank = len(values), values[0] in (None, "")
    if not filled:
        return None
    used = sorted({c for row in filled.values() for c in row})
    c0 = used[0]
    if lead_blank and c0 > 1:                             # the values start with a blank for the empty column before it
        c0 = 1
    c1 = max(c0 + given - 1, c0)
    while c1 + 1 in used:
        c1 += 1
    rows = {r: {c: v for c, v in cells.items() if c0 <= c <= c1} for r, cells in filled.items()}
    rows = {r: c for r, c in rows.items() if c}
    blocks, run = [], []
    for r in sorted(rows):
        if run and r != run[-1] + 1:
            blocks.append(run)
            run = []
        run.append(r)
    blocks.append(run)
    wide = len(used) > 1 and c1 > c0
    found, on, held = [], None, None
    if ws.auto_filter.ref:
        m = re.search(r"\d+", ws.auto_filter.ref)
        on = int(m.group()) if m else None
    for run in blocks:
        for f in reversed(found):
            at = 0 if f.tail else foot_total(ws, run, rows, f.first, f.last, f.over)
            if at:                                        # its total, after an empty row, with what stands around it
                f.tail, rest = at, [r for r in run if r > at]
                run = rest if _goes_on(ws, rest, rows, at) else []
                break
        if not run:
            continue
        if held:
            break                                         # the filter says which list it is
        while run and wide and len(rows[run[0]]) == 1 and (on is None or run[0] < on) and any(len(rows[r]) > 1 for r in run):
            run = run[1:]                                 # a title right over the header
        if on in run:
            run = run[run.index(on):]
        else:
            run = under_top_total(ws, run, rows)
        carried = runs_on(ws, run, rows, found[-1].tail or found[-1].over) if found and (found[-1].tail or found[-1].over) else 0
        tail, over = (0, carried) if carried else list_end(ws, run, rows)      # the next month of a cash book
        if wide and found and found[-1].tail and not tail and _of_the_total(rows, run, found[-1].tail) and not carried:
            continue                                      # Income and Left over, after an empty row
        if wide and found and all(_under_total(ws, r, rows[r]) or _is_total(ws, r, rows[r]) for r in run):
            continue                                      # the total, or Budget and Remaining, after an empty row
        body = [r for r in run if not tail or r < tail]
        if body and _is_total(ws, body[0], rows[body[0]]) and not any(not _is_total(ws, r, rows[r]) for r in body):
            continue                                      # only totals: the foot of a form
        while len(body) > 2 and wide and len(rows[body[-1]]) == 1 and _NOTE.match(str(next(iter(rows[body[-1]].values())))):
            tail = tail or body[-1]
            body = body[:-1]
        if not body or (wide and max(len(rows[r]) for r in body) < 2):
            continue
        words = all(isinstance(v, str) and not v.startswith("=") for v in rows[body[0]].values())
        head = body[0] if words and (len(body) > 1 or len(rows[body[0]]) > 1 or _bold(ws, body[0], c0)) else 0
        first = body[1] if head and len(body) > 1 else (head + 1 if head else body[0])
        if not over and not tail and found and found[-1].tail and (not head or _reads_rows(rows, run, found[-1].tail, run[0] - 1)):
            over = found[-1].tail                         # lines with no heading, or that work with the total above them
        found.append(_List(c0, c1, head, first, body[-1], tail, max(len(rows[r]) for r in body), over))
        held = found[-1] if on is not None and on in run else None
    if held:
        return held
    fits = [f for f in found if f.block >= given and (f.head or f.last > f.first)]
    if not fits and given > 1:                            # a lone column of figures is no list of lines this wide
        found = [f for f in found if f.block > 1]
    want = {j for j, v in enumerate(values) if (isinstance(v, (int, float)) and not isinstance(v, bool)) or (
        isinstance(v, str) and not v.startswith("=") and reads_as_figure(v))}
    want = want or {j for j, v in enumerate(values) if R._is_formula(v)}
    if want and len(fits) > 1:
        fits = [f for f in fits if want & _figures(ws, f)] or fits
    got = (fits or found or [None])[-1]
    if got:
        got.sure = len(found) == 1 and not ws.tables and all(c in used for c in range(c0, c1 + 1))
    return got


def repeats_head(ws, area, values: list) -> bool:
    """Words only, and over the figures the list's own heading again: By month | Cost under Item | Cost."""
    row = [(area.c0 + j, v) for j, v in enumerate(values) if v not in (None, "")]
    if not area.head or len(row) < 2 or any(not isinstance(v, str) or R._is_formula(v) or reads_as_figure(v) for _, v in row):
        return False
    figures = {area.c0 + j for j in _figures(ws, area)}
    head = _row_values(ws, area.head, [c for c, _ in row])
    return any(c in figures and str(head.get(c, "")).strip().casefold() == v.strip().casefold() for c, v in row)


def _bold(ws, r, c) -> bool:
    cell = ws._cells.get((r, c))
    return bool(cell is not None and cell.has_style and cell.font and cell.font.b)


def _table_for(ws, given: int):
    from openpyxl.utils.cell import range_boundaries
    fits = [(range_boundaries(t.ref), t) for t in ws.tables.values()]
    fits = [(b, t) for b, t in fits if b[2] - b[0] + 1 >= given]
    if not fits:
        return None
    exact = [x for x in fits if x[0][2] - x[0][0] + 1 == given]
    return max(exact or fits, key=lambda x: x[0][3])


def trimmed(values) -> list:
    """The values of a row without the empty ones at its end."""
    values = list(values or [])
    while values and (values[-1] is None or isinstance(values[-1], str) and not values[-1].strip()):
        values.pop()
    return values


def list_for(ws, filled: dict, values: list):
    """The list or the Excel table a row belongs to: (list or None, table or None)."""
    tab = _table_for(ws, len(values))
    if tab is None:
        return _find_list(ws, filled, values), None
    (c0, r0, c1, r1), tab = tab
    head = r0 if tab.headerRowCount != 0 else 0
    end = r1 - int(tab.totalsRowCount or 0)
    first = r0 + 1 if head else r0
    last = max((r for r in range(first, end + 1) if any(c in filled.get(r, {}) for c in range(c0, c1 + 1))), default=first - 1)
    return _List(c0, c1, head, first, last, end + 1 if tab.totalsRowCount else 0, sure=len(ws.tables) == 1), tab


def _under_table(ws) -> list[str]:
    """The lines written with set_range or set_cell right under an Excel table, which Excel would have taken into it as they are typed: what
    adds the table up leaves them out, and its worked-out columns stay empty there. Only the fact is said: a highest value or a target under it is
    right where it is. A total, a note, a heading, a line that leaves a column empty which every row has, and what stood there before are none,
    nor is anything under the table's own total row."""
    from openpyxl.utils.cell import range_boundaries
    new, said = ws.__dict__.pop("_put", {}), []
    rows = {}
    for c in new.values():
        if c.value not in (None, "") and ws._cells.get((c.row, c.column)) is c:
            rows.setdefault(c.row, {})[c.column] = c.value
    areas = [(range_boundaries(t.ref), t) for t in ws.tables.values()] if rows else []
    for (c0, r0, c1, r1), tab in areas:
        if tab.totalsRowCount or r1 + 1 not in rows:
            continue
        cols = range(c0, c1 + 1)
        head = [_row_values(ws, r, cols) for r in range(max(r0 + (tab.headerRowCount != 0), r1 - 19), r1 + 1)]
        kinds = {c: {_kind(v) for h in head if (v := h.get(c)) is not None} for c in cols}
        full = {c for c in cols if kinds[c] - {"formula"} and all(h.get(c) not in (None, "") for h in head)}
        at, like = r1 + 1, 0
        while at in rows and not any(b[1] <= at <= b[3] and b[0] <= c1 and c0 <= b[2] for b, _ in areas):
            line = {c: v for c, v in _row_values(ws, at, cols).items() if v != ""}
            held = {c: v for c, v in line.items() if kinds[c] == {_kind(v)}}
            if len(line) < 2 or full - line.keys() or line.keys() - rows[at].keys() or 2 * len(held) < len(line) or all(_kind(v) != "figure" or re.fullmatch(r"(?:19|20)\d\d", str(v)) for v in held.values()) \
                    or _is_total(ws, at, line) or _under_total(ws, at, line) or any("[" in str(getattr(v, "text", v)) for v in line.values() if _kind(v) == "formula"):
                break
            at, like = at + 1, like + 1
        if like:
            lines = [_row_values(ws, r, cols) for r in range(r1 + 1, at)]
            one = like == 1
            empty = any(_kind(v) == "formula" and h.get(c) in (None, "") for h in lines for c, v in head[-1].items())
            said.append(f"{ws.title}: {f'row {at - 1} is' if one else f'rows {r1 + 1} to {at - 1} are'} not in the table {tab.displayName}, which ends at row {r1}: a "
                        f"formula over {tab.displayName} leaves {'it' if one else 'them'} out{' and the formulas of its columns are missing there' if empty else ''}. "
                        "That is right for a figure beside the table, such as a target; a new line of the table goes in with add_row instead, and not under it as well")
    return said


def _kind(v) -> str:
    return "formula" if R._is_formula(getattr(v, "text", v)) else "word" if isinstance(v, (str, bool)) else "figure"


def table_end(tab) -> int:
    from openpyxl.utils.cell import range_boundaries
    return range_boundaries(tab.ref)[3]


def add_row(wb, ws, values: list) -> str:
    """Add one line to the list on the sheet. Returns what was done, in words."""
    return place_row(wb, ws, values)[0]


class Next:
    """Room made for several lines at once: each add_row otherwise moves everything under the list and every formula
    again, which took minutes on a large sheet. at: the row of the next one; left: how many are to come."""

    def __init__(self, area, at: int, left: int, end: int, text: str, latest: list):
        self.area, self.at, self.left, self.end, self.text, self.latest = area, at, left, end, text, latest

    def put(self, ws, values: list) -> tuple[str, int]:
        from meshpool_harness.xl_latest import show_latest
        at, area = self.at, self.area
        area.last = at - 1
        src = _model_row(ws, area)
        taken = _look(ws, area, src, at)
        left = _write(ws, area, at, trimmed(values), src, self.end, taken=taken)
        self.at, self.left, self.end = at + 1, self.left - 1, self.end + 1
        return "; ".join([f"row {at}{self.text}"] + left + show_latest(ws, self.latest, at)), at


def _look(ws, area, src: int, at: int, ruled: bool = False) -> dict:
    """The new row looks like the line src. Returns {column: the cell there} for the number formats that came from it."""
    taken = {}
    for c in range(area.c0, area.c1 + 1) if src else ():
        s = ws._cells.get((src, c))
        if s is None or not s.has_style:
            continue
        cell = ws.cell(at, c)
        if not (ruled and cell.has_style):
            R.copy_style(s, cell)
        elif cell.number_format == "General":
            cell.number_format = s.number_format
        else:
            continue
        taken[c] = s
    if src and src in ws.row_dimensions and ws.row_dimensions[src].height and ws.row_dimensions[at].height is None:
        ws.row_dimensions[at].height = ws.row_dimensions[src].height
    return taken


def _alike(ws, area, at: int, end: int, first: list, rows: list) -> int:
    """How many of the rows after `first` surely go into the same list right after it: figures where it has them, and no
    formula that reads below the line it is in."""
    def figures(row):
        return {j for j, v in enumerate(row) if v is not None and not (isinstance(v, str) and (R._is_formula(v) or not reads_as_figure(v)))}

    def reads_up(row, i):
        return all(r2 is None and s is None and (r1 <= at + i or r1 == end + i and "$" not in t) for v in row if R._is_formula(v)
                   for s, _, r1, _, r2, t in R.refs(v)) and not any(R._is_formula(v) and "[" in v for v in row)
    want, n = figures(first), 0
    for row in rows if want and reads_up(first, 0) else ():
        row = trimmed(row)
        same = figures(row) == want and len(row) == len(first) or area.sure and len(row) <= min(len(first), area.c1 - area.c0 + 1)
        if not row or not figures(row) or not same or (row[0] in (None, "")) != (first[0] in (None, "")) \
                or is_total_line(ws, row) or not reads_up(row, n + 1):
            break
        n += 1
    return n


def place_row(wb, ws, values: list, under: bool = False, moved=None, coming=()) -> tuple[str, int, "Next | None"]:
    """Add one line to the list on the sheet, where a person would: under its last line and above its total, with the
    look of the lines above it and its formulas filled down, counted by every total, name, chart and filter over the
    list. A total goes under the list, and so does any row with under=True. moved: (formula, row) -> that formula with
    its references where the cells are now. coming: the lines to add right after this one. Returns (what was done, in words;
    the row; the room made for those of them that go there too, or None)."""
    from openpyxl.utils import get_column_letter
    from openpyxl.utils.cell import range_boundaries
    values = trimmed(values)
    given = sum(1 for v in values if v not in (None, ""))
    if not given:
        return "", 0, None
    filled, old_end = _values_by_row(ws), ws.max_row + 1
    lone = values[0] if len(values) == 1 and isinstance(values[0], str) else ""
    if lone and max((len(c) for c in filled.values()), default=0) > 1 and (_NOTE.match(lone) or len(lone) > 80):
        at = max(filled) + 1                              # a note, under everything
        put(ws, ws.cell(at, min(c for row in filled.values() for c in row)), lone)
        return f"note added to {ws.title} in row {at}", at, None
    area, tab = list_for(ws, filled, values)
    if area is None:
        at = max(filled, default=0) + 1
        for j, v in enumerate(values):
            if v is not None:
                put(ws, ws.cell(at, 1 + j), v)
        return f"row {at} added to {ws.title}", at, None
    from meshpool_harness.xl_below import sums_table
    from meshpool_harness.xl_ends import leave_out
    from meshpool_harness.xl_latest import show_latest
    figure = any(isinstance(v, (int, float)) and not isinstance(v, bool) or isinstance(v, str) and not R._is_formula(v) and reads_as_figure(v) for v in values)
    own_total = sums_table(ws, tab, area, values) if tab else is_total_line(ws, values) or any(
        R._is_formula(v) and any(r2 and r2 > r1 >= area.first and c1 == c2 == get_column_letter(area.c0 + j)
                                 for _, c1, r1, c2, r2, _ in R.refs(v)) for j, v in enumerate(values))
    at = area.last + 1
    below = own_total or under
    if below:                                             # the new line is itself a total: it goes under the rest
        if tab:                                           # an Excel table ends where it ended: its lines are what a total adds up
            at = table_end(tab) + 1
        elif area.tail:
            at = area.tail
        while at in filled and any(area.c0 <= c <= area.c1 for c in filled[at]):
            at += 1
    span = range(area.c0, area.c1 + 1)
    busy = any(c in filled.get(at, {}) for c in span)
    ruled = any(getattr(ws._cells.get((at, c)), "has_style", False) for c in span)
    pressed = any(c in filled.get(at + 1, {}) for c in span) and not ruled        # one blank line before what follows
    in_table = bool(tab) and not below and at <= table_end(tab) - int(tab.totalsRowCount or 0)
    body = range(area.first, area.last + 1)
    src = _model_row(ws, area) if len(body) else None
    said, more = [], 0
    shift = (busy or pressed or any(merged_at(ws, at, c) for c in span)) and not in_table
    if coming and not below and src and not in_table and (shift or at >= old_end):
        more = _alike(ws, area, at, old_end, values, coming)
    if shift:
        said += R.shift_rows(wb, ws, at, 1 + more)[1]
        for r in range(at, at + 1 + more):
            _clear_row(ws, r)
        ruled = False
    taken = _look(ws, area, src, at, ruled)
    said += _write(ws, area, at, values, None if below else src, old_end, moved if below else None, taken)
    if below:
        if own_total:
            embolden(ws, at, span)
        return "; ".join([f"row {at} added to {ws.title}"] + said), at, None
    grown, missed, latest, first = 0, [], [], []
    end = area.tail + (1 + more if shift else 0) if area.tail else 0
    if len(body):
        grown, missed, latest, first = _count_in(wb, ws, area, at, span, more, end, coming)
    if tab and not in_table:
        b = range_boundaries(tab.ref)
        R.set_table_rows(tab, b[1], max(b[3], at + more + int(tab.totalsRowCount or 0)))
    text = " added to " + ws.title + (f" in the table {tab.displayName}" if tab else f" above its total in row {end}" if area.tail else "")
    if grown:
        text += f"; {grown} range{'' if grown == 1 else 's'} over the list now include{'s' if grown == 1 else ''} it"
    shown = show_latest(ws, latest, at)
    if area.over and not tab and figure and not _counts(ws, area.over, at):
        missed.append(f"the total in row {area.over} does not count it (if it should, put it in a row inserted above that total)")
    if not tab and figure and not missed:
        missed += leave_out(ws, filled, area, at, 1 + more if shift else 0)
    missed += [f"{k} ({v}) still shows the earlier line, not the new one" for k, v in first if not any(m.startswith(f"{k} ") for m in missed)]
    return ("; ".join([f"row {at}{text}"] + said + missed + shown), at,
            Next(area, at + 1, more, old_end + 1, text, latest) if more else None)


def _counts(ws, total: int, at: int) -> bool:
    """A formula in row `total` reads row `at`."""
    return any(r1 <= at <= (r2 or r1) for r, c in list(ws._cells) if r == total for _, _, r1, _, r2, _ in _refs_of(ws._cells[(r, c)].value))


def _starts(ws, area, span) -> set:
    """The rows a range over the list may begin on: its header, its first line, the line after a subtotal, and the
    headings inside it (the second row of a header, the name of a group) with the line after each."""
    body = range(area.first, area.last + 1)
    rows = {r: _row_values(ws, r, span) for r in body}
    figures = {r for r, row in rows.items() if any(not isinstance(getattr(v, "text", v), str) or R._is_formula(getattr(v, "text", v)) for v in row.values())}
    out = {area.head or area.first, area.first} | {r + 1 for r in body if _is_total(ws, r, rows[r])}
    if figures:
        out |= {k for r in body if r not in figures for k in (r, r + 1)}
    return out


def _count_in(wb, ws, area, at: int, span, more: int = 0, end: int = 0, coming=()) -> tuple[int, list[str], list, list]:
    """Have what reads the list read its new line, and the `more` after it, too. end: the row of the total that ends the list,
    whatever it is called. coming: the values of those `more` lines, not written yet. Returns (ranges made longer, what
    still leaves it out, the cells that show the latest value of a column, those left on its first: (name, formula))."""
    last, cols, body = area.last, (area.c0, area.c1), set(range(area.first, area.last + 1))
    from meshpool_harness.xl_latest import single_refs, words_at
    starts, totals = _starts(ws, area, span), {}
    groups, under = set(starts), {}
    for r in sorted({r for r, c in ws._cells if r > at + more and area.c0 <= c <= area.c1}):
        row = _row_values(ws, r, span)
        under[r] = row
        if not row or r != end and not _is_total(ws, r, row):
            continue
        totals[r] = row
        if not any(isinstance(v, str) and not v.startswith("=") and _LATEST.search(v) for v in row.values()):
            starts |= {r1 for v in row.values() for s, _, r1, _, r2, _ in R.refs(getattr(v, "text", v) if not isinstance(v, (int, float)) else "")
                       if r2 == last and r1 <= last and (s is None or s.casefold() == ws.title.casefold())}
    grown, left = R.grow_ranges(wb, ws, last, starts, cols, body | set(range(at, at + 1 + more)), 1 + more)
    top = {r: row for r in range(1, area.head or area.first) if (row := _row_values(ws, r, span))}
    latest, sums, stay, first = single_refs(ws, area, at, groups, {**top, **under}, {r for r in top if is_total_name(top[r])} | set(totals))
    for r, row in {**{r: row for r, row in top.items() if is_total_name(row) or any("+" in str(v) for v in row.values())}, **totals}.items():
        for c, v in row.items():                          # Total | =B2+B3
            longer = v
            for i in range(more + 1):
                new = getattr(ws._cells.get((at, c)), "value", None) if not i else coming[i - 1][c - area.c0] if c - area.c0 < len(coming[i - 1]) else None
                words = words_at(ws, at, c) if not i else isinstance(new, str) and not R._is_formula(new) and not reads_as_figure(new)
                longer = longer if words else _one_more(ws, longer, c, last + i, at + i, area.first, isinstance(new, bool), (r, c) in sums) or longer
            if longer != v:
                ws._cells[(r, c)].value = longer
                grown += 1
    said = [f"{ref} ({text[:60]}) does not include it" for ref, text in left[:3]]
    if totals and area.tail:
        said += _left_out(ws, at, min(totals), [c for c in span if (min(totals), c) not in latest + stay])
    said += [_NOT_COUNTED.format(ws._cells[k].coordinate, ws._cells[k].value) for k in stay if getattr(ws._cells.get((at, k[1])), "value", None) not in (None, "")]
    return grown, said, latest, [(ws._cells[k].coordinate, ws._cells[k].value) for k in first if getattr(ws._cells.get((at, k[1])), "value", None) not in (None, "")]


def _one_more(ws, v, col: int, last: int, at: int, first: int, yes_no: bool = False, only: bool = False) -> str:
    """=B2+B3 with +B4 after it, when it adds up every line down to the last one that has a figure; else "". A single =B2
    is a sum only when it was found to be one (xl_latest.single_refs). yes_no: the new line has TRUE or FALSE there."""
    from openpyxl.utils import get_column_letter
    from meshpool_harness.xl_latest import words_at
    if not R._is_formula(v):
        return ""
    L = get_column_letter(col)
    m = re.fullmatch(rf"=\s*\+?\s*\$?{L}\$?\d+(?:\s*\+\s*\$?{L}\$?\d+)*\s*", v, re.I)
    rows = [int(x) for x in re.findall(r"\d+", v)] if m else []
    if len(rows) < 2 - only or rows[0] < first or rows != sorted(set(rows)) or rows[-1] > last or any(words_at(ws, r, col) for r in rows) or (
            yes_no and not any(isinstance(ws._cells[(r, col)].value, bool) for r in rows if (r, col) in ws._cells)):
        return ""
    return f"{v.rstrip()}+{L}{at}" if all(_no_figure(ws, r, col) for r in set(range(rows[0], last + 1)) - set(rows)) else ""


def _no_figure(ws, r: int, c: int) -> bool:
    from meshpool_harness.xl_latest import words_at
    v = getattr(ws._cells.get((r, c)), "value", None)
    return v in (None, "") or isinstance(v, bool) or words_at(ws, r, c)


_NOT_COUNTED = "the total in {} ({:.60}) does not count the new row: correct its formula"


def _left_out(ws, at: int, total: int, span) -> list[str]:
    """The first total under the list, when it reads the lines above but not the new one, or was typed as a number."""
    out = []
    for c in span:
        new, cell = getattr(ws._cells.get((at, c)), "value", None), ws._cells.get((total, c))
        v = getattr(getattr(cell, "value", None), "text", getattr(cell, "value", None))
        if v is None or isinstance(new, bool) or not (isinstance(new, (int, float)) or R._is_formula(new)):
            continue
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out.append(f"the total in {cell.coordinate} is a typed number, so it does not count the new row: make it a formula")
        elif R._is_formula(v):
            own = [r1 for s, c1, r1, c2, r2, _ in R.refs(v) if s is None and r2 is None and c1 == _letter(c) and r1 < total]
            if own and at not in own and all(_no_figure(ws, k, c) for k in range(max(own) + 1, at)):
                out.append(_NOT_COUNTED.format(cell.coordinate, v))
    return out


def _letter(c: int) -> str:
    from openpyxl.utils import get_column_letter
    return get_column_letter(c)


def _row_values(ws, r: int, span) -> dict:
    return {c: ws._cells[(r, c)].value for c in span if (r, c) in ws._cells and getattr(ws._cells[(r, c)], "value", None) is not None}


def _clear_row(ws, r: int) -> None:
    for k in [k for k in ws._cells if k[0] == r]:
        del ws._cells[k]


def _model_row(ws, area) -> int:
    """The line whose look the new one takes: the last, or the one before it in a list striped in two colours."""
    def fill(r):
        c = ws._cells.get((r, area.c0))
        return (c.fill.fill_type, str(getattr(c.fill.fgColor, "rgb", "")), str(getattr(c.fill.fgColor, "theme", ""))) if c is not None else None
    n = area.last
    if n - area.first >= 2 and fill(n) == fill(n - 2) != fill(n - 1):
        return n - 1
    return n


def _goes_down(ws, area, src: int, c: int) -> bool:
    """The formula in line src is that of a worked-out column, so the next line has it too. Closing balance | =C4 right
    under the lines, or Change | =C4-C2, reads other rows only and not as the line above it does: it is no such line."""
    from openpyxl.formula.translate import Translator
    cell, before = ws._cells[(src, c)], getattr(ws._cells.get((src - 1, c)), "value", None)
    v, refs = cell.value, [x for x in _refs_of(cell.value) if x[0] is None or R._same(x[0], ws.title)]
    if re.fullmatch(rf"=\s*\+?\s*\$?{_letter(c)}\$?\d+\s*", getattr(v, "text", v), re.I):
        r = src                                           # Rent | 100, =B2, =B3: each line repeats the one above it
        while r > area.first and re.fullmatch(rf"=\s*{_letter(c)}{r - 1}\s*", str(getattr(ws._cells.get((r, c)), "value", None)), re.I):
            r -= 1
        return r < src - 1 and isinstance(getattr(ws._cells.get((r, c)), "value", None), (int, float))
    if src - 1 < area.first or not refs or any(r1 <= src <= (r2 or r1) for _, _, r1, _, r2, _ in refs):
        return True
    return isinstance(before, str) and Translator(before, f"{_letter(c)}{src - 1}").translate_formula(cell.coordinate) == v


def _write(ws, area, at: int, values: list, src, old_end: int, moved=None, taken=None) -> list[str]:
    """Write the values and fill the worked-out columns down. Returns what to say of one that was left empty. taken:
    {column: the cell its number format was taken from}."""
    from openpyxl.formula.translate import Translator
    said = []
    for j in range(max(len(values), area.c1 - area.c0 + 1)):
        c = area.c0 + j
        v = values[j] if j < len(values) else None
        up = ws._cells.get((src, c)) if src else None
        up_v = getattr(up, "value", None)
        if v in (None, "") and R._is_formula(up_v):       # a worked-out column goes on, as in Excel
            before = getattr(ws._cells.get((src - 1, c)), "value", None)
            if not (src - 1 < area.first or R._is_formula(before)):
                continue
            if not _goes_down(ws, area, src, c):
                said.append(f"{_letter(c)}{at} is left empty, as {up.coordinate} ({up_v:.60}) only reads earlier rows")
            else:
                ws.cell(at, c).value = Translator(up_v, up.coordinate).translate_formula(ws.cell(at, c).coordinate)
            continue
        if v is None:
            continue
        cell, _ = one_cell(ws, ws.cell(at, c).coordinate)
        if R._is_formula(v):
            if moved is not None:
                v = moved(v, at)
            elif R._is_formula(up_v) and v.replace(" ", "") == up_v.replace(" ", ""):           # the line above, copied as it was
                v = Translator(up_v, up.coordinate).translate_formula(cell.coordinate)
            elif old_end != at and not any(r1 == at for s, _, r1, _, _, _ in R.refs(v) if s is None):
                v = re.sub(rf"(?<![\w.!'\"$])(\$?[A-Za-z]{{1,3}}){old_end}(?![\w(.!])", rf"\g<1>{at}", v)   # the row it was thought to land in
            cell.value = v
            ws.__dict__.setdefault("_formulas", {})[id(cell)] = cell
            continue
        if isinstance(v, str) and v.strip().endswith(("%", "٪")) and "%" not in cell.number_format and reads_as_figure(v):
            cell.number_format = "General"                # a rate among amounts is not $0.14
        elif isinstance(v, str) and c in (taken or {}) and "%" in cell.number_format and "%" not in v.translate(_DIGITS) \
                and reads_as_figure(v) and not _fits_rates(v, taken[c]):
            cell.number_format = "General"                # nor a price under a rate 125050%; 0.14 under rates stays one
        new, fmt = typed(v, cell, up)
        cell.value = new
        if fmt:
            cell.number_format = fmt
        make_room(ws, cell)
    return said


# ------------------------------------------------------------------------------------------------ column widths
def make_room(ws, cell, shows=None) -> None:
    """A date or a formatted figure that its column is too narrow for shows as ####: Excel widens the column as it is
    typed, and so does this. shows: a value like the one a formula will give."""
    from openpyxl.utils import get_column_letter
    from engines.sheets.look import shown_len
    v = cell.value if shows is None else shows
    if isinstance(v, (str, bool)) or v is None or cell.number_format == "General" or merged_at(ws, cell.row, cell.column):
        return
    from meshpool_harness.xl_dates import show_date         # "September 2026" is longer than its format, mmmm yyyy
    need, col = max(shown_len(v, cell.number_format), len(show_date(v, cell.number_format) or "")) + 1.5, get_column_letter(cell.column)
    dim = next((d for k, d in ws.column_dimensions.items() if d.min and d.max and d.min <= cell.column <= d.max), None)
    if dim is None:
        if need > (ws.sheet_format.defaultColWidth or 8.43):
            ws.column_dimensions[col].width = need
    elif not dim.hidden and need > (dim.width or 0):
        if dim.min != dim.max:                            # one width kept for several columns: this one gets its own
            _split_width(ws, dim)
        ws.column_dimensions[col].width = need


def _split_width(ws, dim) -> None:
    from copy import copy
    from openpyxl.utils import get_column_letter
    a, b, width, hidden = dim.min, dim.max, dim.width, dim.hidden
    for c in range(a, min(b, a + 200) + 1):
        L = get_column_letter(c)
        new = dim if c == a else ws.column_dimensions[L]
        new.min = new.max = c
        new.width, new.hidden = width, hidden
        if c != a:
            new._style = copy(dim._style)


def widths_now(ws) -> dict:
    """{column letter: width} that fits what the sheet holds."""
    from engines.sheets.look import fit_widths
    return fit_widths(ws)


def refit(ws, before: dict | None) -> None:
    """Give a sheet meshpool made widths that fit its words. before: widths_now() from before the write; a column whose
    width is not that one was set on purpose and stays. None: a new sheet, every column is fitted."""
    if before is None:                                    # and it prints on pages as wide as it is, not cut in two
        from openpyxl.worksheet.properties import PageSetupProperties
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
    for col, w in widths_now(ws).items():
        dim = ws.column_dimensions[col] if col in ws.column_dimensions else None
        if before is None or (dim is not None and before.get(col) is not None and abs((dim.width or 0) - before[col]) < .01) or (
                before and dim is None and col not in before):
            ws.column_dimensions[col].width = w
