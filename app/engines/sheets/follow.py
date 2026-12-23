"""Follow an example model to a T (0.0.43).

A workbook the user gives as the example ("build the same model for Acme", "follow the attached model", "use this as
the template") is copied whole: every sheet, formula, format, number format, column width, named range, chart and
check stays as it is, and only the inputs (the typed-in numbers the formulas read) and the labels (a company name, a
title, a year) change. The formulas then work out every output from the new inputs, so the new model computes exactly
like the example.

    bp = blueprint("example.xlsx")         # inputs (numbers with no formula, the ones formulas read first) and labels
    plan = {"inputs": {"Inputs!C5": 0.12}, "labels": {"Cover!B2": "Acme Corp"}}
    fill("example.xlsx", plan, "model.xlsx")

The file is never rebuilt and never passed through another program on its way out, so nothing about its look can
change. Excel recalculates it on opening (fullCalcOnLoad); the check after writing recalculates a copy with LibreOffice
and reports any formula that now ends in an error (#REF!, #DIV/0!). MH_FOLLOW_EXAMPLE=0 turns this off.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from openpyxl import load_workbook

from meshpool_harness.core.swallowed import swallowed
from openpyxl.utils import get_column_letter, range_boundaries
from meshpool_harness.core import reply as RP

FOLLOW_WORDS = re.compile(
    r"(?i)\b(?:example|sample|exemplar|precedent|blueprint)\b"
    r"|\b(?:follow|mirror|replicate|reproduce|copy|emulate|match|model(?:l?ed)? (?:it |this |them )?(?:on|after)|based on|"
    r"(?:do|the) same (?:for|again|with)|along the lines of|(?:using|use) (?:this|that|it|the attached)(?: \w+)? as|"
    r"same (?:as|model|structure|format|layout|tabs|sheets)|like (?:this|that|it|the attached|ours|our)|"
    r"in the style of)\b|\b(?:template|format|structure|layout)\b")
REF = re.compile(r"(?:(?:'([^']+)'|([A-Za-z_][\w.]*))!)?\$?([A-Z]{1,3})\$?(\d+)(?::\$?([A-Z]{1,3})\$?(\d+))?")
MAX_INPUTS, MAX_LABELS = 600, 300


def on() -> bool:
    return os.environ.get("MH_FOLLOW_EXAMPLE", "1") != "0"


def is_example(path: str) -> bool:
    """A model to copy: at least 10 formulas and at least one typed-in number they read."""
    try:
        wb = load_workbook(str(path))
    except Exception:  # noqa: BLE001 - an unreadable file is not an example
        return False
    f = sum(1 for ws in wb.worksheets for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("="))
    return f >= 10


def example_in(task: str, files) -> str | None:
    if not on():
        return None
    books = [f for f in files or [] if str(f).lower().endswith((".xlsx", ".xlsm")) and Path(f).is_file()]
    if not books or not FOLLOW_WORDS.search(task or ""):
        return None
    return next((b for b in books if is_example(b)), None)


def _refs(formula: str, here: str):
    """Every cell a formula reads, as "Sheet!A1" (ranges expanded, up to 400 cells each)."""
    for m in REF.finditer(formula[1:]):
        sh = (m.group(1) or m.group(2) or here).strip()
        c1, r1, c2, r2 = m.group(3), m.group(4), m.group(5), m.group(6)
        if c2:
            try:
                a, b, c, d = range_boundaries(f"{c1}{r1}:{c2}{r2}")
            except ValueError:
                continue
            if (c - a + 1) * (d - b + 1) > 400:
                continue
            for col in range(a, c + 1):
                for row in range(b, d + 1):
                    yield f"{sh}!{get_column_letter(col)}{row}"
        else:
            yield f"{sh}!{c1}{r1}"


def _label(ws, cell) -> str:
    """What a number is: the nearest text to its left on its row, and the text heading its column."""
    left = ""
    for col in range(cell.column - 1, 0, -1):
        v = ws.cell(cell.row, col).value
        if isinstance(v, str) and v.strip() and not v.startswith("="):
            left = v.strip()
            break
    top = ""
    for row in range(cell.row - 1, max(0, cell.row - 30), -1):
        v = ws.cell(row, cell.column).value
        if isinstance(v, str) and v.strip() and not v.startswith("="):
            top = v.strip()
            break
        if v is not None and not isinstance(v, (int, float)):
            break
    return " | ".join(x for x in (left, top) if x)[:120]


def blueprint(path: str) -> dict:
    """{"sheets": [{"name", "size", "formulas"}], "inputs": [{"cell", "value", "label", "format"}], "labels":
    [{"cell", "text"}]}. Inputs are numbers (and dates) with no formula that a formula reads; labels are text cells."""
    wb = load_workbook(str(path))
    read = set()
    sheets = []
    for ws in wb.worksheets:
        nf = 0
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    nf += 1
                    read.update(_refs(c.value, ws.title))
        sheets.append({"name": ws.title, "size": ws.dimensions, "formulas": nf})
    for dn in getattr(wb, "defined_names", {}).values() if hasattr(wb.defined_names, "values") else []:
        try:
            for title, rng in dn.destinations:
                read.update(_refs("=" + rng.replace("$", ""), title))
        except Exception:  # noqa: BLE001 - a name with no plain destination
            continue
    inputs, labels = [], []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                key = f"{ws.title}!{c.coordinate}"
                if isinstance(v, (int, float)) and not isinstance(v, bool) and key in read:
                    inputs.append({"cell": key, "value": v, "label": _label(ws, c), "format": c.number_format})
                elif isinstance(v, str) and v.strip() and not v.startswith("="):
                    labels.append({"cell": key, "text": v.strip()[:160]})
                elif isinstance(v, int) and not isinstance(v, bool) and 1990 <= v <= 2100:
                    labels.append({"cell": key, "text": v})          # a typed-in year heading: the new case may start later
    return {"file": Path(path).name, "sheets": sheets, "inputs": inputs[:MAX_INPUTS], "labels": labels[:MAX_LABELS],
            "more_inputs": max(0, len(inputs) - MAX_INPUTS)}


def _split(key: str):
    sheet, _, cell = key.rpartition("!")
    return sheet.strip("'"), cell.replace("$", "").upper()


def _sum(text: str) -> float | None:
    """A typed value as a number: "12%" is 0.12, "1,250" is 1250, and a worked sum the plan gives ("2400 * 1.06",
    "(26 + 14.5) / 2") is computed here, so the model never does the arithmetic itself. None for anything else."""
    import ast
    t = str(text).strip().replace(",", "").replace("×", "*")
    pct = t.endswith("%")
    t = t.rstrip("%").strip()
    try:
        tree = ast.parse(t, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):    # not a sum: a very long or deeply nested text too
        return None
    ok = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.USub, ast.UAdd)
    if not all(isinstance(n, ok) or (isinstance(n, ast.Constant) and isinstance(n.value, (int, float))
                                     and not isinstance(n.value, bool)) for n in ast.walk(tree)):
        return None
    if any(isinstance(n, ast.Pow) for n in ast.walk(tree)) and re.search(r"\*\*\s*[(-]*\s*\d{4}|\*\*.*\*\*", t):
        return None                                     # 9**9**9 never ends
    try:
        v = float(eval(compile(tree, "<sum>", "eval"), {"__builtins__": {}}))  # noqa: S307 - numbers and arithmetic only, checked above
    except (ZeroDivisionError, OverflowError, ValueError, TypeError, RecursionError, MemoryError):
        return None
    if not abs(v) < 1e18:                               # an infinity or no number at all
        return None
    v = v / 100 if pct else v
    return int(v) if v == int(v) and abs(v) < 1e15 and "." not in t and "/" not in t else round(v, 10)


def fill(example: str, plan: dict, out: str) -> dict:
    """The example with the plan's inputs and labels written in, nothing else touched. {"xlsx", "inputs", "labels",
    "unknown": [cells the plan named that are not in the workbook or hold a formula]}."""
    keep_vba = str(example).lower().endswith(".xlsm")
    wb = load_workbook(str(example), keep_vba=keep_vba)
    names = {ws.title: ws for ws in wb.worksheets}
    done_i = done_l = 0
    unknown = []
    for group in ("inputs", "labels"):
        for key, val in (plan.get(group) or {}).items():
            sheet, cell = _split(str(key))
            ws = names.get(sheet)
            if ws is None or not re.fullmatch(r"[A-Z]{1,3}\d+", cell):
                unknown.append(key)
                continue
            c = ws[cell]
            if isinstance(c.value, str) and c.value.startswith("="):
                unknown.append(key)                                 # a formula is never overwritten
                continue
            if group == "labels" and isinstance(c.value, int) and isinstance(val, str) and val.strip().isdigit():
                val = int(val)                                      # a year heading stays a number
            if group == "inputs" and isinstance(val, str):
                v = _sum(val)
                if v is not None:
                    val = v
            c.value = val
            if group == "inputs":
                done_i += 1
            else:
                done_l += 1
    try:
        wb.calculation.fullCalcOnLoad = True                        # Excel works the outputs out on opening
    except Exception as e:  # noqa: BLE001 - an old openpyxl without the setting: LibreOffice and Excel recalc anyway
        swallowed(e, "engines.sheets.follow.fill")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out))
    return {"xlsx": str(out), "inputs": done_i, "labels": done_l, "unknown": unknown}


def errors_after(path: str) -> list[str]:
    """Formula cells that end in an error once the new model is recalculated (LibreOffice); [] when it cannot run."""
    try:
        from engines.sheets.qa import recalc_values
        wb = recalc_values(path)
    except Exception:  # noqa: BLE001 - no LibreOffice here: Excel recalculates on opening
        return []
    bad = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("#") and c.value.rstrip("!?0/").upper() in (
                        "#REF", "#DIV", "#VALUE", "#NAME", "#N/A", "#NUM", "#NULL"):
                    bad.append(f"{ws.title}!{c.coordinate} {c.value}")
    return bad


SYSTEM = """You build a new financial model by following an example model to a T. The example workbook is kept exactly:
its sheets, formulas, formats and layout. You give only the new inputs (typed-in numbers the formulas read) and the
new labels (company name, titles, units, years where they are typed in).

Return JSON: {"inputs": {"Sheet!C5": number or "sum", ...}, "labels": {"Sheet!B2": "text", ...}, "notes": ["..."]}

Rules:
- Give a new value for every input the new case changes. An input the brief and its files say nothing about keeps the
  example's value only when it is a generic assumption (a tax rate, a day count); list each such input in notes.
- Percentages as decimals (12% is 0.12) where the example's value is a decimal; keep each input's units and scale
  (thousands stay thousands).
- Change every label that names the example's company, project, client or date; keep structural labels (Revenue,
  EBITDA, Year 1) as they are.
- Never name a cell holding a formula, and never invent a cell that is not listed.
- Every number comes from the brief and its files; say in notes which inputs are assumptions. A value worked out
  from given figures is written as its sum in a string, "2400 * 1.06", never as your own result: it is computed for you.
- Keep periods consistent with the formulas. When the formulas grow the first projected year from a base-year input
  (a label like "Revenue 2025" feeding the first year column), moving the years means moving that base too: its label
  names the year before the first projected year, and its value is worked forward with the given growth when the
  brief gives an earlier year. Say so in notes. Never relabel years in a way the formulas do not compute."""


def _compact(bp: dict) -> str:
    rows = ["Sheets: " + ", ".join(f"{s['name']} ({s['size']}, {s['formulas']} formulas)" for s in bp["sheets"]),
            "INPUTS (cell = example value | what it is | number format):"]
    rows += [f"  {i['cell']} = {i['value']} | {i['label']} | {i['format']}" for i in bp["inputs"]]
    if bp["more_inputs"]:
        rows.append(f"  ... and {bp['more_inputs']} more inputs not listed (they keep the example's values)")
    rows.append("LABELS (cell = text):")
    rows += [f"  {lb['cell']} = {json.dumps(lb['text'])}" for lb in bp["labels"]]
    return "\n".join(rows)


def with_files(task: str, files, example: str) -> str:
    """The request and the text of the other files given with it (a filing, a data sheet): the new case's facts."""
    parts = [task]
    for f in files or []:
        if str(f) == str(example):
            continue
        try:
            from meshpool_harness import docread
            text = docread.extract(Path(f))
        except Exception as e:  # noqa: BLE001 - an unreadable input is named, not fatal
            text = f"[could not read: {type(e).__name__}]"
        parts.append(f"\n--- {Path(f).name} ---\n{str(text)[:20000]}")
    return "\n".join(parts)


_YEAR = re.compile(r"\b(19[9]\d|20\d\d|2100)\b")


def period_gap(bp: dict, plan: dict, brief: str = "") -> str | None:
    """A plain warning when the plan's years and its base-year input disagree; else None. The example ties a base-year
    input ("Revenue 2025") to the year before its first year (2026). When the plan moves the years, that label must move
    with them; and when it names a year the brief gives no figure for, its value must be a worked sum, not a number
    the brief gives for another year."""
    labels = {lb["cell"]: lb["text"] for lb in bp["labels"]}
    new = dict(labels, **{k: v for k, v in (plan.get("labels") or {}).items()})
    def yrs(d):
        return sorted(int(v) for v in d.values() if isinstance(v, int) or (isinstance(v, str) and v.strip().isdigit()))
    years, nyears = yrs(labels), yrs(new)
    if not years or not nyears or years[0] == nyears[0]:
        return None
    for inp in bp["inputs"]:
        m = _YEAR.search(str(inp.get("label") or ""))
        if not m or int(m.group(1)) != years[0] - 1:
            continue
        want = str(nyears[0] - 1)
        cell = next((c for c, t in labels.items() if isinstance(t, str) and t == inp["label"]), None)
        got = _YEAR.search(str(new.get(cell) or "")) if cell else None
        if not got or got.group(1) != want:
            return (f"The years now start in {nyears[0]}, but {inp['cell']} ({inp['label']}) is still the base the first "
                    f"year grows from: check it is the {want} figure.")
        val = (plan.get("inputs") or {}).get(inp["cell"])
        if want not in brief and not (isinstance(val, str) and _sum(val) is not None and re.search(r"[*/+]", val)):
            return (f"{inp['cell']} now reads {new[cell]!r}, but the brief gives no {want} figure: {val!r} looks like "
                    f"another year's. Write it as the sum that works the given year forward, e.g. \"2400 * (1 + 0.06)\".")
    return None


def _cell_value(v):
    """What one cell takes: a number, true or false, or text; the value inside {"value": 5}. None for anything else."""
    if isinstance(v, dict):
        v = v.get("value")
    if isinstance(v, bool):
        return v
    return RP.shaped(v, RP.REAL if isinstance(v, (int, float)) else RP.LINE)


PLAN_SHAPE = {"inputs": {"*": _cell_value}, "labels": {"*": _cell_value}, "notes": [RP.TEXT]}


def build(brief: str, example: str, workdir: str, client, model: str, task_id: str = "follow") -> dict:
    """The model that follows the example: blueprint, the model's plan, the file, its recalculation check."""
    bp = blueprint(example)
    user = f"BRIEF\n{brief}\n\nTHE EXAMPLE MODEL ({bp['file']}):\n{_compact(bp)}"
    try:
        plan = RP.ask(client, PLAN_SHAPE, (12000, 24000), model=model,
                      messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
                      temperature=0.1, task_id=task_id + "-follow", role="worker",
                      extra={"response_format": {"type": "json_object"}})
    except RuntimeError as e:
        raise RuntimeError(f"the model returned no plan for the example workbook: {e}") from None
    gap = period_gap(bp, plan, brief)
    if gap:                                             # one repair round: the years and their base must agree
        try:
            r = client.chat(model=model, messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content":
                            user + "\n\nYOUR PLAN\n" + json.dumps(plan) + "\n\nFix this and return the whole plan again: " + gap}],
                            max_tokens=12000, temperature=0.1, task_id=task_id + "-follow-fix", role="worker",
                            extra={"response_format": {"type": "json_object"}})
            p2 = RP.read(r, PLAN_SHAPE)
            if p2 and not period_gap(bp, p2, brief):
                plan = p2
        except Exception as e:  # noqa: BLE001 - the first plan stays; the gap is reported in the notes
            print(f"follow: period repair failed: {type(e).__name__}: {e}", file=sys.stderr)
    stem = re.sub(r"(?i)[_ -]*(example|sample|template)\b", "", Path(example).stem).strip(" _-") or "model"
    out = Path(workdir) / f"{stem}_new{Path(example).suffix.lower()}"
    res = fill(example, plan, str(out))
    errs = errors_after(str(out))
    (Path(workdir) / "follow_plan.json").write_text(json.dumps({"example": str(example), "plan": plan, "result": res,
                                                                "errors": errs}, indent=1), encoding="utf-8")
    notes = [f"It follows {bp['file']} exactly: the same sheets, formulas and formats, with {res['inputs']} new inputs "
             f"and {res['labels']} new labels; every output is worked out by the example's own formulas."]
    notes += [str(n) for n in plan.get("notes") or []][:12]
    gap = period_gap(bp, plan, brief)
    if gap:
        notes.append("Check the years: " + gap)
    if res["unknown"]:
        notes.append(f"{len(res['unknown'])} cell(s) in the plan were left alone (a formula or no such cell): "
                     + ", ".join(res["unknown"][:8]))
    if errs:
        notes.append(f"After recalculation {len(errs)} formula(s) end in an error: " + ", ".join(errs[:8]))
    print(f"follow: {res}", file=sys.stderr)
    return dict(res, notes=notes, errors=errs, blueprint=bp)
