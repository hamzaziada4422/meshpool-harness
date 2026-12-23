"""Is a deck brief fit to judge the engine with? A brief is a folder: brief.md (the facts, F1 to Fn), meta.json,
slides.json (the finished words and numbers) and often data.csv. The judges fail a deck for one wrong number, so the
briefs themselves may not hold one. No model calls, nothing is rendered.

    python testkit/brief_check.py FOLDER_OF_BRIEFS [...]      one line per problem; exit 1 when there is one

problems(folder) says what is wrong:
  - a file is missing, or the number of slides is not the one the brief asks for
  - a slide does not follow engines/forge/schemas/slide.schema.json
  - a number on a slide is in neither the facts nor data.csv, or not in the fact the slide cites for it. A number worked
    out from the facts goes in meta.json: "derived": {"11.2": "142984 / 12756"}; the sum is done again here
  - a number in data.csv is on no slide
  - a bridge, a 100% chart or a total row does not add up
"""
from __future__ import annotations

import ast
import csv
import json
import operator
import re
import sys
from pathlib import Path

SCHEMA = Path(__file__).resolve().parents[1] / "app" / "engines" / "forge" / "schemas" / "slide.schema.json"
_AR = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬−", "0123456789.,-")
_NUM = re.compile(r"(?<![A-Za-z_\d.,:])(?:\d{1,2}:\d{2}(?!\d)|(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(\s?[%٪])?")
_RANGE = re.compile(r"\s?(?:-|–|to|إلى)\s?[\d.,]+\s?[%٪]")
_CITED = re.compile(r"(?m)^(F\d+): (.*)$")
_TOTAL = re.compile(r"(?i)^\W*(total|sum|المجموع|الإجمالي)\b")
NOT_TEXT = {"id", "node", "archetype", "layout", "look", "kind", "type", "icon", "prov", "title_prov", "decimals", "size", "level",
            "rating", "highlight", "highlight_rows", "x", "y", "no", "style", "form", "notes", "start", "end", "at",
            "base", "span"}
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow}
PLAIN = {1.0, 2.0, 12.0, 100.0, 365.0, 1000.0, 1000000.0}        # constants a sum may use without a fact


def numbers(text: str) -> list[tuple[str, bool]]:
    """(number, is a percentage) for each number in text; "3.10" and "3.1" are one number, "Q3" and "F12" are none."""
    t, out = str(text).translate(_AR), []
    for m in _NUM.finditer(t):
        raw = m.group(0).rstrip("%٪ ").replace(",", "")
        out.append((raw if ":" in raw else f"{float(raw):g}" if float(raw) < 1e5 else str(float(raw)),
                    bool(m.group(1)) or bool(_RANGE.match(t, m.end()))))
    return out


def _has(pool: set, n: tuple[str, bool]) -> bool:
    return n in pool if n[1] else (n[0], False) in pool or (n[0], True) in pool     # "52" may stand for 52%, not the reverse


def _value(expr: str) -> tuple[float, list[float]]:
    used: list[float] = []

    def go(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            used.append(float(n.value))
            return float(n.value)
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            return OPS[type(n.op)](go(n.left), go(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -go(n.operand)
        raise ValueError(f"not a plain sum: {expr}")
    return go(ast.parse(expr, mode="eval").body), used


def _derived(meta: dict, facts: set) -> tuple[set, list[str]]:
    ok, bad = set(), []
    for shown, expr in (meta.get("derived") or {}).items():
        n = numbers(shown)
        try:
            v, used = _value(expr)
        except (ValueError, SyntaxError, ZeroDivisionError) as e:
            bad.append(f"derived {shown}: {e}")
            continue
        places = len((re.search(r"\.(\d+)", shown.translate(_AR)) or ["", ""])[1])
        if len(n) != 1 or abs(abs(v) - float(n[0][0])) > 0.5 * 10 ** -places + 1e-9:
            bad.append(f"derived {shown}: {expr} is {v:.4g}")
        for u in used:
            if u not in PLAIN and not _has(facts, (f"{u:g}" if u < 1e5 else str(u), False)):
                bad.append(f"derived {shown}: {u:g} is not in the facts")
        ok |= set(n)
    return ok, bad


def _said(o, cited: list, pct: bool = False, key: str = ""):
    """Every number a slide shows, with the facts cited nearest to it ([] = none cited)."""
    if isinstance(o, dict):
        cited = o.get("prov") or cited
        pct = pct or "%" in str(o.get("unit") or "")
        for k, v in o.items():
            if k == "title" and o.get("title_prov"):
                yield from _said(v, o["title_prov"], pct, k)
            elif k == "source":                                  # who says so and when, not a figure of the slide
                yield from _said(v.get("text") if isinstance(v, dict) else v, [], pct, k)
            elif k == "periods":                                 # the calendar of a plan: only its years can be wrong
                yield from (x for x in _said(v, cited, pct, k) if re.fullmatch(r"(19|20)\d\d", x[0]))
            elif k not in NOT_TEXT:
                yield from _said(v, cited, pct, k)
    elif isinstance(o, list):
        for v in o:
            yield from _said(v, cited, pct, key)
    elif isinstance(o, (int, float)) and not isinstance(o, bool):
        yield numbers(str(abs(o)))[0][0], pct, cited
    elif isinstance(o, str) and key not in ("unit",):
        for n, p in numbers(o):
            yield n, p, cited


def _all(o, key: str):
    if isinstance(o, dict):
        if isinstance(o.get(key), dict):
            yield o[key]
        for v in o.values():
            yield from _all(v, key)
    elif isinstance(o, list):
        for v in o:
            yield from _all(v, key)


def _cell(c) -> tuple[float, float] | None:
    """(value, half of its last digit) of a table cell that is one number."""
    t = str(c.get("text") if isinstance(c, dict) else c).translate(_AR).strip()
    m = re.fullmatch(r"(\()?([-+]?)\s?[$€£]?\s?([\d,]+(?:\.(\d+))?)\s?[%٪MmKkx]?\)?", t)
    if not m or not re.search(r"\d", m[3]):
        return None
    v = float(m[3].replace(",", ""))
    return (-v if m[1] or m[2] == "-" else v), 0.5 * 10 ** -len(m[4] or "")


def sums(slide: dict, skip: list[str] = ()) -> list[str]:
    bad = []
    for c in _all(slide, "chart"):
        ser = [[v or 0 for v in s.get("values") or []] for s in c.get("series") or []]
        half = 0.5 * 10 ** -int(c.get("decimals") or 0)
        if c.get("kind") == "waterfall" and ser and len(ser[0]) > 2:
            v = ser[0]
            if abs(sum(v[:-1]) - v[-1]) > 1e-6:
                bad.append(f"the bridge adds up to {sum(v[:-1]):g}, not {v[-1]:g}")
        shares = ser and (str(c.get("kind")).startswith("pct_") or c.get("kind") in ("pie", "doughnut")) and "%" in str(c.get("unit"))
        for col in ([ser[0]] if c.get("kind") in ("pie", "doughnut") else list(zip(*ser))) if shares else []:
            if abs(sum(col) - 100) > half * len(col) + 1e-9:
                bad.append(f"the shares add up to {sum(col):g}%")
    for t in _all(slide, "table"):
        rows = t.get("rows") or []
        if len(rows) < 3 or not (t.get("total_row") or _TOTAL.search(str(rows[-1][0]))):
            continue
        for k in range(1, len(rows[-1])):
            name = str((t.get("columns") or [])[k]) if k < len(t.get("columns") or []) else str(k)
            col = [_cell(r[k]) if k < len(r) else None for r in rows]
            if name in skip or None in col:
                continue
            if abs(sum(v for v, _ in col[:-1]) - col[-1][0]) > sum(h for _, h in col[:-1]) + 1e-9:
                bad.append(f"column {name!r} adds up to {sum(v for v, _ in col[:-1]):g}, not {col[-1][0]:g}")
    return bad


def problems(d: Path) -> list[str]:
    from jsonschema import Draft202012Validator
    d = Path(d)
    gone = [f"{f} is missing" for f in ("brief.md", "meta.json", "slides.json") if not (d / f).exists()]
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8")) if (d / "meta.json").exists() else {}
    if meta.get("has_data") and not (d / "data.csv").exists():
        gone.append("data.csv is missing")
    if gone:
        return gone
    slides = json.loads((d / "slides.json").read_text(encoding="utf-8"))
    brief = (d / "brief.md").read_text(encoding="utf-8")
    facts = {k: set(numbers(v)) for k, v in _CITED.findall(brief)}
    head = re.sub(r"(?m)^(#|Format:|Data:|التنسيق:|F\d+:).*$", "", brief)       # the date of a meeting, the number of guests
    pool = set(numbers(head)).union(*facts.values()) if facts else set()
    cells: list[tuple[str, bool]] = []
    if (d / "data.csv").exists():
        with open(d / "data.csv", encoding="utf-8", newline="") as f:
            for row in list(csv.reader(f))[1:]:
                cells += [n for c in row if re.fullmatch(r"-?[\d,]+(\.\d+)?%?", c.strip()) for n in numbers(c)]
    pool |= set(cells)
    worked, bad = _derived(meta, pool)
    if meta.get("slides_wanted") and len(slides) != meta["slides_wanted"]:
        bad.append(f"{len(slides)} slides, the brief asks for {meta['slides_wanted']}")
    if len({s.get("id") for s in slides}) != len(slides):
        bad.append("two slides have the same id")
    v = Draft202012Validator(json.loads(SCHEMA.read_text()))
    shown = set()
    for i, s in enumerate(slides, 1):
        for e in v.iter_errors(s):
            bad.append(f"slide {i}: {'/'.join(map(str, e.absolute_path)) or 'slide'}: {e.message[:160]}")
        for n, pct, cited in _said(s, []):
            shown.add(n)
            what = f"{n}{'%' if pct else ''}"
            for c in cited:
                if c not in facts:
                    bad.append(f"slide {i}: {what} cites {c}, which is not a fact")
            near = set().union(*(facts.get(c, set()) for c in cited)) | set(cells) if cited else pool
            if re.fullmatch(r"(19|20)\d\d", n) and not pct:       # a date beside a cited figure need not be in that fact
                near = near | pool
            if not _has(near | worked, (n, pct)):
                bad.append(f"slide {i}: {what} is not in {', '.join(cited) if cited else 'the facts or data.csv'}")
        bad += [f"slide {i}: {m}" for m in sums(s, meta.get("not_additive") or [])]
    bad += [f"data.csv: {n} is on no slide" for n in sorted({n for n, _ in cells} - shown)]
    return list(dict.fromkeys(bad))


def main(argv: list[str]) -> int:
    n = 0
    for root in map(Path, argv):
        for d in [root] if (root / "brief.md").exists() else sorted(x for x in root.iterdir() if x.is_dir()):
            for p in problems(d):
                n += 1
                print(f"{d.name}: {p}")
    print(f"{n} problems")
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
