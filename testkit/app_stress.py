"""App-wide stress test: ordinary requests through every path of the app, each judged by what it actually produced.

Not edge cases: the everyday work users send (sort a sheet, add a column, write a memo, convert a file, pull a table out
of a PDF, a budget, a DCF, a credit memo, a research question with sources, a quick answer, a code fix, a web page read,
Arabic, a follow-up on the file just made). Each case starts a fresh app (own MESHPOOL_HOME, HOME and folder), sends its
messages the way the page does, answers approvals and questions with "go ahead", then checks the result in code:
the right file exists and opens, its content is right (sorted, totalled, the title changed, the tests pass), nothing
stray was left in the folder, the answer says what it must, no error was shown, no office job was lost, no incident
went unrecovered, and the turn ended inside its time limit.

    python3 testkit/app_stress.py --out DIR [--only a,b] [--parallel 3] [--model deepseek-v4.1-flash] [--budget 10]
"""
from __future__ import annotations

import argparse
import concurrent.futures as CF
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "testkit"))
import deck_matrix as DM
import deck_stress as DS


# ---------------------------------------------------------------- fixtures
def make_files(work: Path, kinds: list[str]) -> None:
    import openpyxl
    for k in kinds:
        if k == "scores":
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.append(["Name", "Class", "Score"])
            for r in [("Ann", "A", 71), ("Bo", "B", 93), ("Cy", "A", 58), ("Di", "C", 88), ("Ed", "B", 64),
                      ("Flo", "C", 99), ("Gus", "A", 77), ("Hal", "B", 81)]:
                ws.append(list(r))
            wb.save(work / "scores.xlsx")
        elif k == "orders":
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Orders"
            ws.append(["Order", "Region", "Product", "Qty", "Price"])
            rows = [(1001, "East", "Widget", 10, 2.5), (1002, "West", "Gadget", 4, 12.0), (1003, "North", "Widget", 30, 2.5),
                    (1004, "East", "Gizmo", 7, 20.0), (1005, "South", "Gadget", 2, 12.0), (1006, "West", "Gizmo", 9, 20.0),
                    (1007, "North", "Gadget", 5, 12.0), (1008, "East", "Widget", 12, 2.5)]
            for r in rows:
                ws.append(list(r))
            wb.save(work / "orders.xlsx")
        elif k == "sales_csv":
            lines = ["Month,Revenue,Costs"] + [f"{m},{100 + 9 * i},{70 + 4 * i}" for i, m in enumerate(
                ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])]
            (work / "sales.csv").write_text("\n".join(lines) + "\n")
        elif k == "report_pdf":
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.platypus import (
                Paragraph,
                SimpleDocTemplate,
                Spacer,
                Table,
                TableStyle,
            )
            st = getSampleStyleSheet()
            doc = SimpleDocTemplate(str(work / "report.pdf"), pagesize=A4)
            t = Table([["Quarter", "Revenue", "Margin"], ["Q1", "1,200", "18%"], ["Q2", "1,350", "19%"],
                       ["Q3", "1,610", "22%"], ["Q4", "1,580", "21%"]])
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]))
            doc.build([Paragraph("Northwind Annual Review 2025", st["Title"]),
                       Paragraph("Revenue grew 32% over the year, led by the new subscription plan. Margins widened "
                                 "as freight costs fell. The board approved a second warehouse in Lyon.", st["Normal"]),
                       Spacer(1, 12), t])
        elif k == "memo_docx":
            import docx
            d = docx.Document()
            d.add_heading("Office move", 1)
            d.add_paragraph("We move to the new office on 3 March. Pack your desk by 28 February.")
            d.save(work / "memo.docx")
        elif k == "draft_docx":
            import docx
            d = docx.Document()
            d.add_heading("Quartely update", 1)
            p = d.add_paragraph("Our teem shipped the new billing sytem on time. ")
            p.add_run("Customers are happpy.").bold = True
            d.save(work / "draft.docx")
        elif k == "deck_pptx":
            from pptx import Presentation
            pr = Presentation()
            s = pr.slides.add_slide(pr.slide_layouts[0])
            s.shapes.title.text = "Old title"
            s.placeholders[1].text = "Subtitle"
            s2 = pr.slides.add_slide(pr.slide_layouts[1])
            s2.shapes.title.text = "Plan"
            s2.placeholders[1].text = "Point one"
            pr.save(work / "deck.pptx")
        elif k == "calc_repo":
            (work / "calc.py").write_text("def add(a, b):\n    return a - b\n\n\ndef mul(a, b):\n    return a * b\n")
            (work / "test_calc.py").write_text("from calc import add, mul\n\n\ndef test_add():\n    assert add(2, 3) == 5\n\n\n"
                                               "def test_mul():\n    assert mul(2, 3) == 6\n")


# ---------------------------------------------------------------- checks on the result
def _xlsx(p: Path, data_only=False):
    import openpyxl
    return openpyxl.load_workbook(p, data_only=data_only)


def _newest(work: Path, ext: str, t0: float, exclude=()) -> list[Path]:
    out = [p for p in work.rglob(f"*{ext}") if p.stat().st_mtime >= t0 - 2 and "/." not in str(p.relative_to(work))
           and p.name not in exclude]
    return sorted(out, key=lambda p: p.stat().st_mtime, reverse=True)


def values(ws) -> list[list]:
    return [[c for c in row] for row in ws.iter_rows(values_only=True)]


def chk_sorted(work, t0, ans):
    fs = [p for p in _newest(work, ".xlsx", t0)]
    if not fs:
        return ["no new or changed .xlsx"]
    for p in fs:
        try:
            rows = values(_xlsx(p, True).active)
        except Exception as e:  # noqa: BLE001
            return [f"{p.name} does not open: {e}"]
        hdr = [str(x or "").lower() for x in rows[0]] if rows else []
        if "score" in hdr:
            sc = [r[hdr.index("score")] for r in rows[1:] if r and r[0]]
            if sc == sorted(sc, reverse=True) and len(sc) == 8:
                return []
            return [f"{p.name}: scores not sorted high to low or rows lost: {sc}"]
    return ["no workbook with a Score column"]


def chk_total(work, t0, ans):
    fs = _newest(work, ".xlsx", t0)
    if not fs:
        return ["no new or changed .xlsx"]
    want = {1001: 25, 1002: 48, 1003: 75, 1004: 140, 1005: 24, 1006: 180, 1007: 60, 1008: 30}
    for p in fs:
        wb = _xlsx(p)
        ws = wb["Orders"] if "Orders" in wb.sheetnames else wb.active
        rows = values(ws)
        hdr = [str(x or "").lower() for x in rows[0]]
        if "total" not in hdr:
            continue
        col = hdr.index("total")
        got = {}
        for i, r in enumerate(rows[1:], 2):
            v = r[col]
            if isinstance(v, str) and v.startswith("="):
                m = re.fullmatch(r"=\s*\$?D\$?(\d+)\s*\*\s*\$?E\$?(\d+)|=\s*\$?E\$?(\d+)\s*\*\s*\$?D\$?(\d+)", v.replace(" ", ""))
                if not m:
                    return [f"Total row {i} has an unexpected formula {v}"]
                v = r[3] * r[4]
            got[r[0]] = v
        bad = [k for k, w in want.items() if not isinstance(got.get(k), (int, float)) or abs(got[k] - w) > 0.01]
        return [f"wrong totals for orders {bad}"] if bad else []
    return ["no Total column in any workbook"]


def chk_chart_xlsx(work, t0, ans):
    fs = _newest(work, ".xlsx", t0)
    if not fs:
        return ["no .xlsx made"]
    for p in fs:
        wb = _xlsx(p)
        if any(getattr(ws, "_charts", None) for ws in wb.worksheets):
            return []
    return ["the workbook has no chart"]


def _errors_in(p: Path) -> list[str]:
    wb = _xlsx(p)
    bad = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and re.match(r"#(REF!|DIV/0!|VALUE!|NAME\?|N/A|NUM!)", c.value):
                    bad.append(f"{ws.title}!{c.coordinate}")
    return bad


def chk_model_xlsx(work, t0, ans):
    fs = _newest(work, ".xlsx", t0)
    if not fs:
        return ["no .xlsx made"]
    p = fs[0]
    wb = _xlsx(p)
    n_f = sum(1 for ws in wb.worksheets for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("="))
    why = []
    if n_f < 10:
        why.append(f"{p.name} has only {n_f} formulas: not a live model")
    errs = _errors_in(p)
    if errs:
        why.append(f"error values in {errs[:5]}")
    return why


def _docx_text(p: Path) -> str:
    import docx
    d = docx.Document(str(p))
    return "\n".join(x.text for x in d.paragraphs) + "\n".join(c.text for t in d.tables for r in t.rows for c in r.cells)


def chk_docx(min_words=120, must=()):
    def f(work, t0, ans):
        fs = _newest(work, ".docx", t0)
        if not fs:
            return ["no .docx made"]
        try:
            t = _docx_text(fs[0])
        except Exception as e:  # noqa: BLE001
            return [f"{fs[0].name} does not open: {e}"]
        why = []
        if len(t.split()) < min_words:
            why.append(f"{fs[0].name} has {len(t.split())} words, at least {min_words} expected")
        for m in must:
            if not re.search(m, t, re.IGNORECASE):
                why.append(f"{fs[0].name} does not mention {m}")
        return why
    return f


def chk_doc_or_pdf(min_words=300, must=()):
    def f(work, t0, ans):
        fs = _newest(work, ".docx", t0) + _newest(work, ".pdf", t0)
        if not fs:
            return ["no .docx or .pdf made"]
        p = fs[0]
        if p.suffix == ".pdf":
            out = subprocess.run(["pdftotext", str(p), "-"], capture_output=True, text=True).stdout if shutil.which("pdftotext") else ""
        else:
            out = _docx_text(p)
        why = [f"{p.name} has {len(out.split())} words, at least {min_words} expected"] if len(out.split()) < min_words else []
        return why + [f"{p.name} does not mention {m}" for m in must if not re.search(m, out, re.IGNORECASE)]
    return f


def chk_pdf_made(work, t0, ans):
    fs = _newest(work, ".pdf", t0)
    if not fs:
        return ["no .pdf made"]
    if fs[0].read_bytes()[:4] != b"%PDF":
        return [f"{fs[0].name} is not a PDF"]
    return []


def chk_table_xlsx(work, t0, ans):
    fs = _newest(work, ".xlsx", t0)
    if not fs:
        return ["no .xlsx made"]
    flat = " ".join(str(c) for ws in _xlsx(fs[0], True).worksheets for r in values(ws) for c in r if c is not None)
    miss = [x for x in ("Q1", "Q3", "1610", "22") if x not in flat.replace(",", "").replace("%", "")]
    return [f"{fs[0].name} is missing {miss}"] if miss else []


def chk_docx_fixed(work, t0, ans):
    p = work / "draft.docx"
    cands = _newest(work, ".docx", t0)
    if not cands:
        return ["draft.docx was not changed and no corrected copy was made"]
    t = _docx_text(cands[0])
    left = [w for w in ("Quartely", "teem", "sytem", "happpy") if w in t]
    why = [f"typos left: {left}"] if left else []
    import docx
    d = docx.Document(str(cands[0]))
    if not any(r.bold for par in d.paragraphs for r in par.runs):
        why.append("the bold text lost its formatting")
    if cands[0] != p and p.exists() and cands[0].stat().st_mtime < p.stat().st_mtime:
        pass
    return why


def chk_title(work, t0, ans):
    from pptx import Presentation
    fs = _newest(work, ".pptx", t0)
    if not fs:
        return ["deck.pptx was not changed and no copy was made"]
    pr = Presentation(str(fs[0]))
    t = pr.slides[0].shapes.title.text if pr.slides[0].shapes.title is not None else ""
    why = [] if t.strip() == "Q3 Review" else [f"slide 1 title is {t!r}"]
    if len(pr.slides) != 2:
        why.append(f"the deck has {len(pr.slides)} slides, 2 expected")
    return why


def chk_tests_pass(work, t0, ans):
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=str(work), capture_output=True,
                       text=True, timeout=120)
    return [] if r.returncode == 0 else ["the tests still fail: " + r.stdout[-200:]]


def chk_fizz(work, t0, ans):
    p = next(iter(work.rglob("fizzbuzz.py")), None)
    if not p:
        return ["no fizzbuzz.py"]
    r = subprocess.run([sys.executable, str(p)], capture_output=True, text=True, timeout=30)
    lines = r.stdout.split()
    want = ["FizzBuzz" if i % 15 == 0 else "Fizz" if i % 3 == 0 else "Buzz" if i % 5 == 0 else str(i) for i in range(1, 101)]
    return [] if lines == want else ["fizzbuzz.py output is wrong"]


def chk_answer(*pats, files_ok=False):
    def f(work, t0, ans):
        why = [f"the answer does not say {p}" for p in pats if not re.search(p, ans, re.IGNORECASE)]
        return why
    f.files_ok = files_ok
    return f


def chk_sources(work, t0, ans):
    n = len(set(re.findall(r"https?://[^\s)\]]+", ans)))
    return [] if n >= 2 else [f"the answer cites {n} source link(s), at least 2 expected"]


def all_of(*fs):
    def f(work, t0, ans):
        return [w for g in fs for w in g(work, t0, ans)]
    return f


# ---------------------------------------------------------------- the cases
# kind: cowork (Work) or code; allow: extra visible files the case may leave (regex on the relative path)
CASES = [
    {"name": "hello", "messages": ["hi! what can you help me with?"], "check": chk_answer(r"\w"), "limit": 120, "no_files": True},
    {"name": "fact-question", "messages": ["What is the capital of Australia?"], "check": chk_answer(r"Canberra"),
     "limit": 180, "no_files": True},
    {"name": "research-sources", "messages": ["Who are the leading companies in solid-state batteries right now, and when are "
                                               "they expected in production cars? Keep it short and give your sources."],
     "check": all_of(chk_answer(r"solid"), chk_sources), "limit": 600, "no_files": True},
    {"name": "browser-read", "messages": ["Open https://example.com and tell me the main heading on the page."],
     "check": chk_answer(r"Example Domain"), "limit": 300, "no_files": True},
    {"name": "xlsx-sort", "files": ["scores"], "messages": ["Sort scores.xlsx by Score from highest to lowest."],
     "check": chk_sorted, "allow": r"\.xlsx$"},
    {"name": "xlsx-sort-arabic", "files": ["scores"], "messages": ["رتب الملف scores.xlsx حسب الدرجة Score من الأعلى إلى الأقل"],
     "check": chk_sorted, "allow": r"\.xlsx$"},
    {"name": "xlsx-total", "files": ["orders"], "messages": ["Add a Total column to orders.xlsx that multiplies Qty by Price."],
     "check": chk_total, "allow": r"\.xlsx$"},
    {"name": "data-question", "files": ["orders"], "messages": ["Which region in orders.xlsx has the highest revenue (Qty x Price)? "
                                                                "Just tell me, don't make a file."],
     "check": chk_answer(r"West"), "no_files": True, "limit": 300},
    {"name": "csv-chart", "files": ["sales_csv"], "messages": ["Make an Excel workbook from sales.csv with a chart of monthly revenue."],
     "check": chk_chart_xlsx, "allow": r"\.xlsx$"},
    {"name": "budget", "messages": ["Build a 12-month budget for a small coffee shop in Excel."], "check": chk_model_xlsx,
     "allow": r"\.xlsx$", "limit": 1200},
    {"name": "dcf", "messages": ["Value Apple with a DCF in Excel."], "check": chk_model_xlsx, "allow": r"\.(xlsx|docx|pdf|md)$",
     "limit": 1800},
    {"name": "memo", "messages": ["Write a one-page memo to staff announcing our new hybrid work policy (3 days in the office), "
                                  "as a Word document."], "check": chk_docx(150, (r"hybrid",)), "allow": r"\.docx$"},
    {"name": "report-from-data", "files": ["orders"], "messages": ["Write a short Word report on orders.xlsx: which regions and "
                                                                   "products sell best."],
     "check": chk_docx(150, (r"West|East|North",)), "allow": r"\.(docx|png)$", "limit": 900},
    {"name": "credit-memo", "messages": ["Write a credit memo on Tesla for a bank considering a $500m loan."],
     "check": chk_doc_or_pdf(400, (r"Tesla",)), "allow": r"\.(docx|pdf|xlsx|md)$", "limit": 1800},
    {"name": "pdf-table", "files": ["report_pdf"], "messages": ["Extract the table in report.pdf into an Excel file."],
     "check": chk_table_xlsx, "allow": r"\.xlsx$"},
    {"name": "pdf-summary", "files": ["report_pdf"], "messages": ["What are the main points of report.pdf?"],
     "check": chk_answer(r"32|Lyon|warehouse"), "no_files": True, "limit": 300},
    {"name": "convert-pdf", "files": ["memo_docx"], "messages": ["Convert memo.docx to PDF."], "check": chk_pdf_made,
     "allow": r"\.pdf$", "limit": 300},
    {"name": "docx-typos", "files": ["draft_docx"], "messages": ["Fix the spelling mistakes in draft.docx and keep the formatting."],
     "check": chk_docx_fixed, "allow": r"\.docx$", "limit": 400},
    {"name": "pptx-title", "files": ["deck_pptx"], "messages": ["Change the title of slide 1 in deck.pptx to 'Q3 Review'."],
     "check": chk_title, "allow": r"\.pptx$", "limit": 400},
    {"name": "followup-xlsx", "files": ["sales_csv"], "messages": ["Turn sales.csv into an Excel file with a Profit column (Revenue "
                                                                    "minus Costs).", "Now add a line chart of Profit to it."],
     "check": chk_chart_xlsx, "allow": r"\.xlsx$", "limit": 600},
    {"name": "code-fix", "kind": "code", "files": ["calc_repo"], "messages": ["The tests in test_calc.py fail. Fix calc.py so they pass."],
     "check": chk_tests_pass, "allow": r".*", "limit": 400},
    {"name": "code-script", "kind": "code", "messages": ["Write fizzbuzz.py that prints FizzBuzz from 1 to 100, one per line, and run it."],
     "check": chk_fizz, "allow": r".*", "limit": 400},
]


def run_case(case: dict, out: Path, a, guard: dict) -> dict:
    root = out / "runs" / case["name"]
    shutil.rmtree(root, ignore_errors=True)
    work = root / "work"
    work.mkdir(parents=True)
    make_files(work, case.get("files", []))
    rec = {"name": case["name"], "turns": [], "model": a.model}
    if guard.get("stop"):
        rec["skipped"] = guard["stop"]
        return rec
    before = DS.snapshot(work)
    t_start = time.time()
    app = DS.App(root, a.python, a.config)
    try:
        v = app.api("/api/agent", {"workdir": str(work), "harness": "meshpool-auto", "kind": case.get("kind", "cowork"),
                                   "mode": "auto", "task": case["messages"][0]})
        if "id" not in v:
            rec["create_error"] = v
            return rec
        sid = v["id"]
        rec.update(session=sid, chat_model=v.get("model"), harness=(v.get("harness") or {}).get("id"))
        for msg in case["messages"]:
            DS.send_and_wait(app, sid, msg, case.get("limit", a.limit), rec, work)
        rec["seconds_total"] = round(time.time() - t_start, 1)
        new = sorted(DS.snapshot(work) - before)
        rec["new_visible_files"] = [f for f in new if not any(part.startswith(".") for part in Path(f).parts)
                                    and "__pycache__" not in f]
        rec["incidents"] = [{k: i.get(k) for k in ("component", "code", "step", "msg", "recovered", "action")}
                            for i in DS.incidents(app.home)]
        rec["jobs"] = DS.jobs(app.home, work)
        answer = "\n".join(x for t in rec["turns"] for x in t.get("assistant") or [])
        try:
            rec["check"] = case["check"](work, t_start, answer)
        except Exception as e:  # noqa: BLE001 - a result the check cannot read is a failure
            rec["check"] = [f"check could not read the result: {type(e).__name__}: {e}"]
    except Exception as e:  # noqa: BLE001
        rec["harness_error"] = f"{type(e).__name__}: {e}"
    finally:
        app.close()
    return rec


def verdict(case: dict, r: dict) -> tuple[str, list[str]]:
    if r.get("skipped") or r.get("create_error") or r.get("harness_error"):
        return "NOT RUN", [str(r.get("skipped") or r.get("create_error") or r.get("harness_error"))[:200]]
    why = []
    for t in r.get("turns") or []:
        if t.get("timed_out"):
            why.append(f"turn timed out after {t['seconds']:.0f} s")
        why += ["error shown: " + e[:160] for e in t.get("errors") or []]
    why += r.get("check") or []
    files = r.get("new_visible_files") or []
    if case.get("no_files") and files:
        why.append(f"files made for a chat answer: {files[:5]}")
    elif case.get("allow") and not case.get("no_files"):
        stray = [f for f in files if not re.search(case["allow"], f)]
        if stray:
            why.append(f"stray files left: {stray[:6]}")
    office = [f for f in files if f.lower().endswith((".xlsx", ".docx", ".pptx", ".pdf"))]
    if len(office) > 2:
        why.append(f"{len(office)} office files made for one ask: {office[:6]}")
    _COPY = r"(?: \(\d+\)|[ _-]?\(?(?:fixed|edited|updated|new|final|v\d+|corrected|revised)\)?(?:[ _-](?:new|final|\d+))*)"
    copies = [f for f in office if re.search(_COPY + r"(\.\w+)$", f, re.I)
              and re.sub(_COPY + r"(\.\w+)$", r"\1", f, flags=re.I) in office]
    if copies:                                  # "Memo.docx" and "Memo (5).docx": one ask, two copies
        why.append(f"duplicate copies of one deliverable: {copies[:4]}")
    bad = [i for i in r.get("incidents") or [] if i.get("recovered") is not True]    # the goal is zero engine failures
    if bad:
        why.append("unrecovered incidents: " + "; ".join(f"{i['component']}/{i['code']}" for i in bad[:6]))
    lost = [j for j in r.get("jobs") or [] if str(j.get("state") or j.get("status")) in ("lost", "failed", "error")]
    if lost:
        why.append(f"{len(lost)} office job(s) lost or failed")
    return ("PASS" if not why else "FAIL"), why


def report(recs: list[dict]) -> str:
    by = {c["name"]: c for c in CASES}
    rows = ["| case | verdict | seconds | tools | files | why |", "|---|---|---|---|---|---|"]
    for r in recs:
        v, why = verdict(by[r["name"]], r)
        tools = sorted({x for t in r.get("turns") or [] for x in t.get("tools") or [] if x})
        rows.append(f"| {r['name']} | {v} | {r.get('seconds_total', 0):.0f} | {', '.join(tools)[:120]} | "
                    f"{', '.join(r.get('new_visible_files') or [])[:120]} | {'; '.join(why)[:400]} |")
    return "\n".join(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--base-url", default="https://llm.meshpool.ai/v1")
    ap.add_argument("--model", default="deepseek-v4.1-flash")
    ap.add_argument("--limit", type=float, default=600)
    ap.add_argument("--budget", type=float, default=10)
    ap.add_argument("--parallel", type=int, default=3)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["DECK_MATRIX_APP"] = str(DM.APP)
    os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")
    a.config = f"MESHPOOL_BASE_URL={a.base_url}\nMESHPOOL_API_KEY=proxy-injected\nMH_MODEL={a.model}\n"
    todo = [c for c in CASES if not a.only or c["name"] in a.only.split(",")]
    s0 = DM.spend(a.base_url, a.model)
    print(f"spend at start: {s0}", flush=True)
    guard, lock = {}, threading.Lock()

    def one(c):
        with lock:
            s = DM.spend(a.base_url, a.model)
            if s is not None and s0 is not None and s - s0 > a.budget:
                guard["stop"] = f"budget: spent {s - s0:.2f} USD"
        t = time.time()
        rec = run_case(c, out, a, guard)
        (out / "raw").mkdir(exist_ok=True)
        (out / "raw" / f"{c['name']}.json").write_text(json.dumps(rec, indent=1, default=str, ensure_ascii=False))
        v, why = verdict(c, rec)
        print(f"{c['name']}: {v} {time.time() - t:.0f}s {why[:3]}", flush=True)
        return rec

    with CF.ThreadPoolExecutor(a.parallel) as ex:
        list(ex.map(one, todo))
    recs = [json.loads((out / "raw" / f"{c['name']}.json").read_text()) for c in CASES
            if (out / "raw" / f"{c['name']}.json").exists()]
    (out / "report.md").write_text(report(recs) + "\n")
    print(report(recs))
    print(f"spend at end (may lag): {DM.spend(a.base_url, a.model)} (start {s0})")


if __name__ == "__main__":
    main()
