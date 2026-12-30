"""Fixed-pipeline models: one model call fills sourced inputs, code builds the whole workbook.

The agentic sheets engine asks the model to write and debug a Python build script over many turns. A small model
(DeepSeek flash) could not: one run wrote '=B{ocf_row}' into whole columns, the next a #VALUE! chain, the next
saved a skeleton with no formulas, and one repeated a refused command 40 times. For the request types below the
workbook's structure is known, so it is written in code (engines/sheets/builder.py) and the model only supplies the
inputs, each with its source fact and rationale, the way the credit engine works. Quality then does not depend on
which model is plugged in.

    if pipeline.applies(task):
        res = pipeline.build(task, ws, client, model, task_id)     # {"path", "inputs", "missing", "notes"}

Recipes: three-statement model, alone or with a DCF on its free cash flow (engines/sheets/recipe_threestatement.py:
statements from the company's filings, market inputs from dated sources, the model names the company and picks two
drivers); capital allocation (return cash vs fund growth, buybacks, special dividends, uses of cash); LBO and
take-private (engines/sheets/recipe_deal.py: operating model, debt schedule, returns grids, comps, football field).
MH_SHEETS_PIPELINE=0 sends every request to the agent instead.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from engines.sheets import given as G
from meshpool_harness.core import reply as RP

CAPITAL_ALLOCATION = re.compile(r"(?i)capital allocation|return (?:more )?cash|uses of cash|cash return")
# a buyback / special dividend only selects the recipe when the request is not mainly about another model
_WEAK_CA = re.compile(r"(?i)buy ?backs?|special dividend")
_OTHER_MODEL = re.compile(r"(?i)three[- ]statement|\bdcf\b|\blbo\b|\bcomps\b|comparable|valuation|\beps\b|"
                          r"merger|accretion|credit|3[- ]statement|income statement|balance sheet")

# name, label, number format, what the model must give (units)
CA_INPUTS = [
    ("revenue_base", "Revenue, last full fiscal year ($m)", "usd", "last reported annual revenue, $ millions"),
    ("rev_growth", "Revenue growth per year", "pct", "decimal, e.g. 0.06 for 6%"),
    ("ocf_margin", "Operating cash flow / revenue", "pct", "decimal: last year's operating cash flow / revenue"),
    ("capex_base", "Capital expenditure, first forecast year ($m)", "usd", "$ millions, the plan or last year"),
    ("capex_growth", "Capex growth per year", "pct", "decimal"),
    ("cash", "Cash and equivalents, opening ($m)", "usd", "$ millions at the last balance sheet"),
    ("min_cash", "Cash floor the board keeps ($m)", "usd", "$ millions: a disclosed policy if there is one; "
                 "otherwise anchored on a cited fact (the lowest year-end cash in the history, or weeks of operating "
                 "cash outflow) and the rationale shows the arithmetic"),
    ("shares", "Shares outstanding (m)", "num", "millions of shares"),
    ("share_price", "Share price for buybacks ($)", "usd2", "$ per share, latest close"),
    ("dps", "Regular dividend per share, first forecast year ($)", "usd2", "$ per share per year"),
    ("dps_growth", "Regular dividend growth per year", "pct", "decimal"),
    ("special_dps", "Special dividend per share, first forecast year ($)", "usd2", "$ per share; 0 if none"),
    ("buyback", "Share buyback per year ($m)", "usd", "$ millions spent each year; 0 if none"),
    ("cash_yield", "Interest earned on cash", "pct", "decimal: the short-term rate (Treasury bill yield fact), "
                   "never the 10-year yield; the fact's value as stated"),
    ("down_growth", "Downside: revenue growth per year", "pct", "decimal: a stress case anchored on the weakest "
                    "year in the history; say why"),
    ("down_margin_cut", "Downside: cut to the operating cash flow margin", "pct", "decimal points taken off the "
                        "margin, e.g. 0.01; anchored on how far it moved in the history"),
    ("capex_overrun", "Downside: capex overrun", "pct", "decimal, e.g. 0.15 for 15% over plan"),
]


class Ask(Exception):
    """The recipe needs one thing from the person: the text is the question, in one plain sentence."""


class Reroute(Exception):
    """Not this recipe's company (no SEC filings, nothing attached): the text tells the agent which tool builds it.
    Never a question for the person: the Edita DCF stopped four times on "which exchange is it listed on?", each
    answer sent back to the same SEC lookup (12 Dec 2026)."""


def applies(task: str) -> str | None:
    """The recipe for this request, or None (the agent builds it)."""
    if os.environ.get("MH_SHEETS_PIPELINE", "1") == "0":
        return None
    t = task or ""
    if CAPITAL_ALLOCATION.search(t):
        return "capital_allocation"
    from engines.sheets import recipe_deal
    if recipe_deal.applies(t):                    # LBO / take-private: operating model, debt, returns, comps
        return "lbo"
    if recipe_deal.applies_comps(t) and not re.search(r"(?i)\bdcf\b|three[- ]statement|merger|accretion|"
                                                      r"precedent|income statement|balance sheet", t):
        return "comps"                            # comps alone: peers from filings, multiples as formulas
    from engines.sheets import recipe_threestatement as TS
    if TS.applies(t):                             # three-statement alone, or with a DCF on top
        return "three_statement"
    return "capital_allocation" if _WEAK_CA.search(t) and not _OTHER_MODEL.search(t) else None


PROMPT = """You fill the inputs of a capital-allocation model for a finance professional. Use ONLY the facts and
documents given: each value comes from a fact (cite its id, e.g. "F7") or is a labelled assumption with its
rationale. Growth rates are anchored on the company's own history ("grew x% a year over three years" facts) or its
guidance: cite that fact in the source and say in the rationale whether you keep, fade or cut the historical rate
and why. Only a floor the board would keep and similar policy choices are plain assumptions. Never invent a
reported figure. Units are fixed: money in $ millions (10-K figures in billions times 1000),
per-share amounts in $, rates as decimals (6% = 0.06), shares in millions.
For rev_growth, capex_growth, ocf_margin, cash_yield, min_cash, buyback and down_growth also give "low" and "high":
the range a committee would test, with the reason in the rationale (cash_yield: where short rates could go).
The downside is a stress a credit committee would accept as severe but plausible (the weakest year in the
history, not half of the average), so it tests whether the buyback must give. When a value departs from the history it cites (e.g. 6% growth against
a 7.8% three-year history), the rationale says why (guidance, base effects, the plan).
Return ONLY JSON:
{"company": "short company name", "title": "workbook title", "first_year": 2027, "years": 5,
 "inputs": {"<name>": {"value": number, "low": number, "high": number, "source": "F12 10-K FY2026 ..." or
 "assumption", "rationale": "one line"}}}
with exactly these input names:
"""


FIGURE = RP.item(value=RP.NUM, low=RP.NUM, high=RP.NUM, source=RP.LINE, rationale=RP.LINE)
INPUTS_SHAPE = {"company": RP.LINE, "title": RP.LINE, "first_year": RP.NUM, "years": RP.NUM, "inputs": {"*": FIGURE}}


CA_READS = G.names("company", "title", "first_year", "years",
                   inputs={n: {**G.ITEM, "low": None, "high": None} for n, *_ in CA_INPUTS})


def ask_inputs(task: str, client, model: str, task_id: str) -> dict:
    from engines.review import memory as _MEM             # the partner's and MD's Excel masterclass, every model
    spec = "\n".join(f'- "{n}": {lab} ({unit})' for n, lab, _, unit in CA_INPUTS)
    mc = _MEM.load("excel")
    try:
        return RP.ask_figures(
            client, INPUTS_SHAPE, [n for n, *_ in CA_INPUTS], number=_num, budgets=(4000, 8000), model=model,
            messages=[{"role": "system", "content": PROMPT + spec + (("\n\n" + mc[:16000]) if mc else "")},
                      {"role": "user", "content": task[:30000]}],
            temperature=0.0, task_id=f"{task_id}-inputs", extra={"response_format": {"type": "json_object"}})
    except RuntimeError as e:
        raise RuntimeError(f"the model did not return the model inputs: {e}") from None


TS_PROMPT = """You pick the subject and two judgement drivers of a three-statement model that code builds from the company's
SEC filings. You write no code and no figures from the filings. Return ONLY JSON:
{"company": "legal or common name of a US-listed company", "ticker": "its US ticker",
 "industry": "the closest industry name in Damodaran's US Betas by Sector table (e.g. Machinery, Software (System &
 Application), Aerospace/Defense)",
 "terminal_growth": {"value": 0.025, "source": "assumption or a cited source", "rationale": "one line"},
 "exit_multiple": {"value": 12.0, "source": "peer set and date, or assumption", "rationale": "one line"}}
If the request names a company use it. If it names only a kind of company (for example "a US industrial company") choose
one well-known US-listed company of that kind and say so in the rationale. terminal_growth is a decimal below the
risk-free rate; exit_multiple is EV / EBITDA for the company's peers."""


TARGET_SHAPE = {"company": RP.LINE, "ticker": RP.LINE, "industry": RP.LINE, "terminal_growth": FIGURE,
                "exit_multiple": FIGURE}


TARGET_READS = G.names("company", "ticker", "industry", terminal_growth=G.ITEM, exit_multiple=G.ITEM)


def ask_target(task: str, client, model: str, task_id: str) -> dict:
    try:
        return RP.ask(client, TARGET_SHAPE, (1500, 3000), model=model,
                      messages=[{"role": "system", "content": TS_PROMPT}, {"role": "user", "content": task[:6000]}],
                      temperature=0.0, task_id=f"{task_id}-target", extra={"response_format": {"type": "json_object"}})
    except RuntimeError as e:
        raise RuntimeError(f"the model did not name the company: {e}") from None


STATEMENT_FILES = (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".json")


def attached_statements(files):
    """(Financials, "") read from the first attached file that holds statements with years (a PDF or a picture through
    the statement reader, or a researched statements .json), or (None, why) when files were attached but none could be
    read, or (None, "") when nothing that could hold statements was attached."""
    cands = [Path(str(f)) for f in files or [] if str(f).lower().endswith(STATEMENT_FILES) and Path(str(f)).is_file()]
    if not cands:
        return None, ""
    from engines.sheets import scanned as SN
    why = []
    for f in cands:
        try:
            if f.suffix.lower() == ".json":
                fin, probs = SN.financials_from_spec(json.loads(f.read_text(encoding="utf-8")), f)
                if fin is None:
                    why.append(f"{f.name}: {'; '.join(probs)[:200]}")
                    continue
            else:
                fin = SN.read_financials(f)
        except Exception as e:  # noqa: BLE001 - the next file, then the SEC
            why.append(f"{f.name}: {type(e).__name__}: {str(e)[:160]}")
            continue
        if fin is not None and fin.years and fin.value("revenue", fin.years[-1]) is not None:
            return fin, ""
        notes = "; ".join(str(n) for n in (getattr(fin, "notes", None) or [])[:2])
        why.append(f"{f.name}: no statement years with revenue were read" + (f" ({notes})" if notes else ""))
    return None, "; ".join(why)


def _sec_cache(ws) -> list[str]:
    """Where the SEC filings are kept: the job folder first (a revision round or a resumed build reads them there instead
    of downloading again, FAILURE_MODES_0032 X12), then the chat folder's sec/ that dcf_from_scanned fills."""
    dirs = [str(Path(ws.root) / ".sec")]
    shared = os.environ.get("MH_CHECKPOINT_ROOT")              # the chat's folder (office_jobs sets it)
    if shared:
        dirs.append(str(Path(shared) / "sec"))
    return dirs


def _build_three_statement(task: str, ws, client, model: str, task_id: str, pin: dict | None = None,
                           files=None) -> dict:
    from engines.sheets import recipe_threestatement as TS
    from meshpool_harness.office_intent import three_statement_target
    pin = pin or {}
    got = ask_target(task, client, model, task_id)
    company, ticker = three_statement_target(task)          # the person's own words win over the model's pick
    if pin.get("company"):                                  # a revision round keeps the job's company (X11)
        company, ticker = pin["company"], pin.get("ticker") or ""
    fin, unread = attached_statements(files)
    company = company or str(got.get("company") or "").strip()
    ticker = ticker or str(got.get("ticker") or "").strip().upper()
    if fin is not None and not three_statement_target(task)[0] and not pin.get("company"):
        company, ticker = Path(str(fin.path)).stem.replace("_", " ")[:60], ""      # the attached file is the subject
    if not company and not ticker:
        raise Ask("Which company should the three-statement model be built for?")
    dcf = None
    if TS.wants_dcf(task):
        dcf = {"industry": got.get("industry") or "", "terminal_growth": got.get("terminal_growth"),
               "exit_multiple": got.get("exit_multiple")}
    safe = re.sub(r"[^\w]+", "_", company or ticker).strip("_")[:60] or "Company"
    out = Path(ws.root) / f"{safe}_three_statement_model.xlsx"
    kw = {"cache_dir": _sec_cache(ws), "dcf": dcf}
    left = G.not_used({k: v for k, v in got.items() if dcf or k not in ("terminal_growth", "exit_multiple")},
                      TARGET_READS, {}, {}) + list(getattr(fin, "left", None) or [])
    if left:
        kw["left"] = left
    if fin is not None:
        kw["financials"] = fin
    res = TS.build(company, ticker, str(out), **kw)
    if res.get("question") and res.get("not_sec") and fin is None and not unread:
        raise Reroute(f"{company or ticker} is not a US SEC filer, so this spreadsheet recipe cannot read its statements. "
                      "Do not ask the user anything. Call fetch_financials with company, ticker and country: it finds "
                      "Egyptian and Gulf filings itself; research the rest and flag what is missing on the Cover.")
    if res.get("question"):
        if unread:                                           # the attachment could not be read: say why, not only the SEC's question
            raise Ask(f"I could not read the statements in the attached file ({unread}). " + res["question"])
        raise Ask(res["question"])
    notes = list(res.get("notes") or [])
    if unread:
        notes.insert(0, f"The attached file could not be read as statements ({unread}), so the model is built from the "
                        "SEC filings instead.")
    if not three_statement_target(task)[0] and fin is None and not pin.get("company"):
        notes.insert(0, f"The request named no company, so it is built on {company} ({ticker}) as a worked example.")
    if res.get("checks_ok") is False:
        raise RuntimeError("the balance sheet or cash checks failed after recalculation")
    return {"path": res["path"], "inputs": {}, "missing": [], "notes": notes, "company": company, "ticker": ticker,
            "recipe": "three_statement", "open_points": res.get("open_points") or []}


def _col(n_years: int) -> str:
    from openpyxl.utils import get_column_letter
    return get_column_letter(1 + n_years)


def _num(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", str(v or ""))
    return float(m.group(0).replace(",", "")) if m else None


def _keep_company(task: str, pin: dict) -> str:
    """A revision round's request keeps the company the job was built for: the reviewers' notes must not move it."""
    if not pin.get("company"):
        return task
    return task + (f"\n\nThe company is {pin['company']}" + (f" ({pin['ticker']})" if pin.get("ticker") else "")
                   + ": it is fixed for this job; do not change it.")


def build(task: str, ws, client, model: str, task_id: str = "sheets", recipe: str | None = None,
          pin: dict | None = None, files=None) -> dict:
    """Write the workbook into ws.root. Returns {"path", "inputs", "missing", "notes", "company", "recipe"}; raises when
    inputs are missing. recipe and pin ({"company", "ticker"}) are the job's own after its first build: a revision round
    sends the reviewers' notes with the request, and words in them ("uses of cash", "LBO", another company) used to
    pick another recipe or company for the rebuild (FAILURE_MODES_0032 X11). files: the user's attachments, read for
    statements by the three-statement recipe."""
    from engines.sheets import builder as B
    recipe = recipe or applies(task)
    pin = dict(pin or {})
    if recipe == "three_statement":
        return _build_three_statement(task, ws, client, model, task_id, pin=pin, files=files)
    task = _keep_company(task, pin)
    if recipe == "lbo":
        from engines.sheets import recipe_deal
        return dict(recipe_deal.build(task, ws, client, model, task_id, company=pin.get("company")), recipe="lbo")
    if recipe == "comps":
        from engines.sheets import recipe_deal
        spec = recipe_deal.ask_peers(task, client, model, task_id)
        if pin.get("company"):
            spec["target"] = pin["company"]
        res = recipe_deal.build_comps(spec, ws.root)
        return dict(res, inputs={}, missing=[], company=str(spec.get("target") or ""), recipe="comps")
    got = ask_inputs(task, client, model, task_id)
    if pin.get("company"):
        got["company"] = pin["company"]
    raw = got.get("inputs") or {}
    inputs, missing = {}, []
    for name, label, fmt, _ in CA_INPUTS:
        it = raw.get(name) if isinstance(raw.get(name), dict) else {"value": raw.get(name)}
        v = _num(it.get("value"))
        if v is None:
            missing.append(name)
            continue
        if fmt == "pct" and abs(v) > 1.5:             # 6 meant 6%
            v /= 100.0
        lo, hi = _num(it.get("low")), _num(it.get("high"))
        if fmt == "pct":
            lo = lo / 100.0 if lo is not None and abs(lo) > 1.5 else lo
            hi = hi / 100.0 if hi is not None and abs(hi) > 1.5 else hi
        if lo is not None and hi is not None and lo > hi:
            lo, hi = hi, lo
        inputs[name] = {"value": v, "source": str(it.get("source") or "assumption"),
                        "rationale": str(it.get("rationale") or ""), "low": lo, "high": hi}
    if missing:
        raise RuntimeError("the model left these inputs out: " + ", ".join(missing))
    first = RP.year(_num(got.get("first_year")), time.gmtime().tm_year + 1)
    n = max(3, min(10, int(_num(got.get("years")) or 5)))
    points = G.not_used(got, CA_READS, {n: lab.split(" (")[0].split(",")[0] for n, lab, *_ in CA_INPUTS}, {}) \
        + G.span_left(got, first, n, _num)
    years = list(range(first, first + n))
    company = str(got.get("company") or "Company").strip()
    title = str(got.get("title") or f"{company} capital allocation model")
    wb = B.banker_workbook(title, "Cash generated and its uses: can the business fund growth and the cash returned?",
                           date=time.strftime("%Y-%m-%d"), middle=("Inputs", "Model", "Outputs"))
    B.title(wb["Inputs"], "Inputs: every number with its source")
    book = B.assumption_book(wb["Inputs"])
    sections = {"revenue_base": "Operations", "cash": "Balance sheet and shares", "dps": "Cash returned",
                "cash_yield": "Rates", "down_growth": "Downside case"}
    for name, label, fmt, _ in CA_INPUTS:
        if name in sections:
            book.section(sections[name])
        it = inputs[name]
        book.add(label, it["value"], fmt, name=name, source=it["source"], rationale=it["rationale"],
                 low=it.get("low"), high=it.get("high"))
    B.title(wb["Model"], f"{company}: cash generated and its uses, $m")
    ca = B.capital_allocation(wb["Model"], 3, years, names={"down_growth": "down_growth",
                                                             "down_margin_cut": "down_margin_cut",
                                                             "capex_overrun": "capex_overrun"})
    out = wb["Outputs"]
    B.title(out, "Outputs: the answer first")
    out["A3"], out["A4"] = "Question", "Answer"
    out["B3"] = (f"Can {company} fund its capital spending plan and the cash it returns over {years[0]}-{years[-1]} "
                 "without cash falling below the board's floor?")
    B._f(out, "B4", '="Over the forecast the business generates $"&TEXT(' + ca["fcf_total"] + ',"#,##0")&"m of free '
         'cash flow and returns $"&TEXT(' + ca["uses_total"] + ',"#,##0")&"m to shareholders; cash ends at $"&TEXT('
         + ca["cash_end"] + ',"#,##0")&"m and "&IF(' + ca["min_headroom"] + '>=0,"never falls below the $"&TEXT('
         'min_cash,"#,##0")&"m floor (lowest headroom $"&TEXT(' + ca["min_headroom"] + ',"#,##0")&"m).","falls $"&'
         'TEXT(-' + ca["min_headroom"] + ',"#,##0")&"m below the $"&TEXT(min_cash,"#,##0")&"m floor: the plan needs '
         'debt or a smaller return.")&" In the downside (lower growth, thinner margin, capex overrun) "&IF('
         + ca["down_suspended"] + '>0,"the buyback is suspended in "&' + ca["down_suspended"] + '&" year(s) and ","")'
         '&IF(' + ca["down_special_deferred"] + '>0,"the $"&TEXT(' + ca["down_special_deferred"] + ',"#,##0")&"m special '
         'dividend is deferred and ","")'
         '&"cash "&IF(' + ca["down_min_headroom"] + '>=0,"stays above the floor (lowest headroom $"&TEXT('
         + ca["down_min_headroom"] + ',"#,##0")&"m).","still falls $"&TEXT(-' + ca["down_min_headroom"]
         + ',"#,##0")&"m below the floor: the special dividend or capex must give.")')
    for ref in ("A3", "A4"):
        out[ref].font = B.Font(name=B.FONT, bold=True)
    out["B3"].alignment = out["B4"].alignment = B.Alignment(wrap_text=False, vertical="top")   # runs across the
    # empty cells to its right (merged cells are not allowed in a data area, X10)
    _model_ws, rws = wb["Model"], ca["rows"]
    out["A6"] = "Cash against the floor, $m"
    out["A6"].font = B.Font(name=B.FONT, bold=True)
    B.header(out, 7, ["", *[str(y) for y in years]])
    out["A8"], out["A9"] = "Closing cash", "Cash floor"
    from openpyxl.utils import get_column_letter as _gcl
    for i in range(len(years)):
        c = _gcl(2 + i)
        B._f(out, f"{c}8", f"='Model'!{c}{rws['close']}", "usd")
        B._f(out, f"{c}9", "=min_cash", "usd")
    B.chart(out, "line", (1, 8, 1 + len(years), 9), (2, 7, 1 + len(years), 7), "D12",
            "Closing cash against the board's floor ($m)", y_fmt="usd")
    from openpyxl.chart import Reference as _R  # the line chart reads its two series by row
    ch = out._charts[-1]
    ch.series.clear() if hasattr(ch.series, "clear") else None
    for rr in (8, 9):
        ch.add_data(_R(out, min_col=1, min_row=rr, max_col=1 + len(years), max_row=rr), from_rows=True,
                    titles_from_data=True)
    ch.set_categories(_R(out, min_col=2, min_row=7, max_col=1 + len(years), max_row=7))
    B.header(out, 11, ["Measure", "Value"])
    rows = [("Free cash flow, all forecast years ($m)", f"={ca['fcf_total']}", "usd"),
            ("Cash returned, all years ($m)", f"={ca['uses_total']}", "usd"),
            (f"Closing cash, {years[-1]} ($m)", f"={ca['cash_end']}", "usd"),
            ("Lowest headroom over the cash floor ($m)", f"={ca['min_headroom']}", "usd"),
            ("Closing shares (m)", f"={ca['shares_end']}", "num"),
            ("Funded without new debt?", f'=IF({ca["min_headroom"]}>=0,"Yes","No: cash falls below the floor")', None),
            ("Downside: closing cash ($m)", f"={ca['down_cash_end']}", "usd"),
            ("Downside: lowest headroom over the floor ($m)", f"={ca['down_min_headroom']}", "usd"),
            ("Funded in the downside?", f'=IF({ca["down_min_headroom"]}>=0,"Yes","No: in the downside cash falls below '
             'the floor")', None),
            ("Downside: years the buyback is suspended", f"={ca['down_suspended']}", "num"),
            ("Downside: special dividend deferred ($m)", f"={ca['down_special_deferred']}", "usd"),
            ("Closing cash across growth +/-2pp and investment +/-20% ($m, low)", f"={ca['grid_low']}", "usd"),
            ("Closing cash across growth +/-2pp and investment +/-20% ($m, high)", f"={ca['grid_high']}", "usd"),
            ("Year of the lowest headroom, base", f"=INDEX($B$7:${_col(len(years))}$7,MATCH(MIN('Model'!$B${rws['head']}:"
             f"${_col(len(years))}${rws['head']}),'Model'!$B${rws['head']}:${_col(len(years))}${rws['head']},0))", None),
            ("Year of the lowest headroom, downside", f"=INDEX($B$7:${_col(len(years))}$7,MATCH(MIN('Model'!$B${rws['d_head']}:"
             f"${_col(len(years))}${rws['d_head']}),'Model'!$B${rws['d_head']}:${_col(len(years))}${rws['d_head']},0))", None)]
    for i, (lab, expr, fmt) in enumerate(rows, start=12):
        out.cell(row=i, column=1, value=lab)
        B._f(out, f"B{i}", expr, fmt)
    B.widths(out, {"A": 46, "B": 22, "C": 14, "D": 14, "E": 14, "F": 14, "G": 14})
    B.widths(wb["Model"], default=14, first=40)
    safe = re.sub(r"[^\w]+", "_", company).strip("_")[:60] or "Company"
    path = Path(ws.root) / f"{safe}_capital_allocation_model.xlsx"
    G.tell(wb, points)
    wb.save(path)
    notes = [f"Built by the capital-allocation recipe in code: {len(CA_INPUTS)} sourced inputs, {n} forecast years "
             f"({years[0]}-{years[-1]}), every other number a formula.", *G.told(points)]
    assumed = [n for n, it in inputs.items() if it["source"].lower().startswith("assum")]
    if assumed:
        notes.append("Inputs that are assumptions (not reported figures): " + ", ".join(assumed) + ".")
    return {"path": str(path), "inputs": inputs, "missing": missing, "notes": notes, "years": years, "company": company,
            "recipe": "capital_allocation", "open_points": points}
