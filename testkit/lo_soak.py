"""LibreOffice soak: every way meshpool runs LibreOffice, several chats at once, on a weak laptop's limits, with no
chaos kills, so every LibreOffice death it records is a natural one.

    python testkit/lo_soak.py [--chats 5] [--ops 320] [--cgroup weak] [--mode oneoff|shared|resident] [--out DIR]
                              [--inputs EARLIER_OUT]

--cgroup NAME puts the run (and everything it starts) in /sys/fs/cgroup/{cpu,memory}/NAME. `weak` exists in the dev
container (2 CPUs, 3 GB); `--make-cgroup` makes NAME with the same limits first, so a run does not share the budget
with another run in `weak`. --mode: oneoff is a fresh `soffice --convert-to` per conversion (the default on a Mac and
on Windows), shared is one LibreOffice for every process (lo_shared.py, the Linux default), resident is the kept
session with LibreOffice's Python (lo_session.py).

What runs, each "chat" being a process of its own with its own folder, ops picked at random (seeded) from:
  deck_render  the slides engine renders a plan (engines/forge/render) and LibreOffice draws it to PDF
  deck_pdf     soffice_convert(pptx, pdf): forge's conversion (decks of 6-60 slides, pictures, a huge picture, Arabic)
  deck_png     review.render_pngs: the slide pictures the reviewers see
  recalc       engines/sheets/qa.recalc_values: DCF workbooks (engines/sheets/scanned.build_dcf) and a 20,000-formula
               workbook
  convert      office_mcp_server.convert_document: docx, pptx, xlsx to PDF (long reports with pictures, Arabic, damaged)
  cli          the agents' own `soffice --convert-to pdf` (soffice_cli.main)
Damaged files (a cut-off docx, random bytes as xlsx, a cut-off pptx) must fail with a plain reason, not a crash.

Every LibreOffice exit goes to the ledger (MH_LO_TRACE, lo_run.trace_exit): code, signal, the end of what it said,
wall time, peak memory of its process tree, its profile, whether it held a slot and whether it wrote its file. A
monitor samples the soffice.bin processes of this run (how many at once, and each one's memory) and the cgroup's
memory counters (failcnt, max_usage_in_bytes, oom_kill).

The report (OUT/lo_soak.json, and a summary on stdout): each op's result, every LibreOffice death classified by cause,
the most LibreOffice runs seen at once against the slot limit, the profiles two live runs shared, the cgroup counters,
and what was left running. No model is called and nothing is sent anywhere."""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent / "app"
sys.path.insert(0, str(APP))

DAMAGED = ("cut_report.docx", "random.xlsx", "cut_deck.pptx")


# ---------------------------------------------------------------- the inputs, made once per run
def _photo(w: int, h: int, seed: int, path: Path, fmt: str = "JPEG") -> Path:
    """A picture that compresses like a photo: smooth colour fields and noise."""
    import numpy as np
    from PIL import Image
    rng = np.random.default_rng(seed)
    img = np.empty((h, w, 3), dtype="uint8")
    x = np.arange(w, dtype="float32")[None, :]
    for top in range(0, h, 500):                       # in strips: a 9000 x 7000 picture in a few hundred MB
        y = np.arange(top, min(h, top + 500), dtype="float32")[:, None]
        base = np.stack([(np.sin(x / (37 + seed % 11)) + np.cos(y / 53)) * 60 + 128,
                         (np.cos(x / 71) * np.sin(y / (29 + seed % 7))) * 60 + 128,
                         (x + y) / (w + h) * 200 + 20], axis=-1)
        img[top:top + len(y)] = np.clip(base + rng.normal(0, 18, base.shape).astype("float32"), 0, 255)
    Image.fromarray(img).save(path, fmt, **({"quality": 82} if fmt == "JPEG" else {}))
    return path


AR = ("تقرير الأداء الربعي للشركة. نما الإيراد بنسبة اثني عشر في المئة على أساس سنوي بفضل ارتفاع الأحجام والأسعار، "
      "وحافظت الهوامش على استقرارها مع تراجع تكاليف المدخلات. ")


def make_inputs(d: Path) -> dict:
    """Every input the ops use: {name: path}."""
    import openpyxl
    from docx import Document
    from docx.shared import Inches
    from pptx import Presentation
    from pptx.util import Inches as PI
    from pptx.util import Pt
    d.mkdir(parents=True, exist_ok=True)
    pics = d / "pics"
    pics.mkdir(exist_ok=True)
    out: dict = {}

    # forge plans (rendered to pptx by the deck_render op; three rendered here for the conversion ops)
    plans = sorted((APP / "tests" / "fixtures" / "forge_kb_briefs").glob("*/slides.json"))
    out["plans"] = [str(p) for p in plans]
    from engines.forge.render import render
    for k, plan in enumerate(plans[:3]):
        p = d / f"forge_{k}.pptx"
        render(json.loads(plan.read_text()), str(p), carry=False, density="balanced")
        out[p.name] = str(p)

    # 60 slides, each with a picture, a few with a table, text in Calibri
    prs = Presentation()
    prs.slide_width, prs.slide_height = PI(13.333), PI(7.5)
    for k in range(60):
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = f"Section {k + 1}: market review and outlook"
        pic = _photo(1600, 1000, k, pics / f"p{k}.jpg")
        s.shapes.add_picture(str(pic), PI(0.5), PI(1.5), width=PI(7))
        tb = s.shapes.add_textbox(PI(7.8), PI(1.5), PI(5), PI(5)).text_frame
        tb.word_wrap = True
        for j in range(6):
            para = tb.add_paragraph()
            para.text = f"Point {j + 1}: revenue grew on volume and price while margins held as costs eased."
            para.font.size = Pt(14)
        if k % 5 == 0:
            t = s.shapes.add_table(6, 5, PI(7.8), PI(5.2), PI(5), PI(1.8)).table
            for r in range(6):
                for c in range(5):
                    t.cell(r, c).text = f"{(r + 1) * (c + 2) * 1.37:,.1f}"
    prs.save(d / "big60.pptx")
    out["big60.pptx"] = str(d / "big60.pptx")

    # one huge picture (9000 x 7000 px, about 250 MB once decoded) on a three-slide deck
    prs = Presentation()
    big = _photo(9000, 7000, 99, pics / "huge.png", "PNG")
    for k in range(3):
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = f"Site photo {k + 1}"
        if k == 1:
            s.shapes.add_picture(str(big), PI(0.5), PI(1.5), width=PI(9))
    prs.save(d / "hugepic.pptx")
    out["hugepic.pptx"] = str(d / "hugepic.pptx")

    # Arabic deck, right to left
    prs = Presentation()
    for k in range(8):
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = f"القسم {k + 1}: مراجعة السوق"
        s.placeholders[1].text = AR * 3
    prs.save(d / "arabic.pptx")
    out["arabic.pptx"] = str(d / "arabic.pptx")

    # a long Word report with pictures and tables
    doc = Document()
    doc.add_heading("Annual review", 0)
    for k in range(40):
        doc.add_heading(f"Section {k + 1}", 1)
        for _ in range(4):
            doc.add_paragraph("Revenue grew on volume and price; margins held as input costs eased. " * 9)
        if k % 3 == 0:
            doc.add_picture(str(pics / f"p{k}.jpg"), width=Inches(6))
        if k % 4 == 0:
            t = doc.add_table(rows=10, cols=6)
            for r in range(10):
                for c in range(6):
                    t.cell(r, c).text = f"{(r + 1) * (c + 3) * 1.7:,.1f}"
    doc.save(d / "report.docx")
    out["report.docx"] = str(d / "report.docx")

    # Arabic Word document through the app's own make_document (right-to-left paragraphs and tables)
    from meshpool_harness.agent import office_mcp_server as O
    O._CALL.project = str(d)
    md = "# تقرير الأداء\n\n" + "\n\n".join(f"## القسم {k + 1}\n\n{AR * 6}\n\n| المنطقة | المبيعات | النمو |\n"
                                             f"|---|---|---|\n| الشمال | 1,240 | 4.1% |\n| الجنوب | 980 | 2.7% |"
                                             for k in range(15))
    O.make_document(md, filename="arabic.docx", title="تقرير الأداء", _clarity=False, _named=True, brand="")
    out["arabic.docx"] = str(d / "arabic.docx")

    # DCF workbooks, as the sheets engine builds them
    sys.path.insert(0, str(APP / "tests"))
    import test_market_check as TM
    from engines.sheets import scanned as SN
    for k, fixed in enumerate((False, True)):
        r = SN.build_dcf(TM._orwe_full(fixed), d / f"dcf_{k}.xlsx", market=dict(TM.MKT))
        out[f"dcf_{k}.xlsx"] = str(r["path"])

    # 20,000 formulas over five sheets, each sheet reading the one before
    wb = openpyxl.Workbook()
    ws0 = wb.active
    ws0.title = "Inputs"
    for r in range(1, 1001):
        for c in range(1, 5):
            ws0.cell(r, c, value=(r * c) % 97 + 1.5)
    prev = "Inputs"
    for s in range(1, 5):
        ws = wb.create_sheet(f"Calc{s}")
        for r in range(1, 1001):
            ws.cell(r, 1, value=f"='{prev}'!A{r}*1.05+'{prev}'!B{r}")
            ws.cell(r, 2, value=f"=SUM('{prev}'!A{max(1, r - 20)}:'{prev}'!D{r})/{s + 1}")
            ws.cell(r, 3, value=f"=IF(A{r}>B{r},A{r}-B{r},NPV(0.1,'{prev}'!A{r}:'{prev}'!D{r}))")
            ws.cell(r, 4, value=f"=ROUND(VLOOKUP(MOD({r},1000)+1,'{prev}'!A$1:D$1000,2,FALSE)*1.01,4)")
            ws.cell(r, 5, value=f"=AVERAGE(A{r}:D{r})")
        prev = ws.title
    wb.save(d / "formulas20k.xlsx")
    out["formulas20k.xlsx"] = str(d / "formulas20k.xlsx")

    # damaged files: they must fail with a reason, never crash or hang
    raw = (d / "report.docx").read_bytes()
    (d / "cut_report.docx").write_bytes(raw[: len(raw) // 2])
    (d / "random.xlsx").write_bytes(random.Random(7).randbytes(300_000))
    raw = (d / "forge_0.pptx").read_bytes()
    (d / "cut_deck.pptx").write_bytes(raw[: len(raw) * 2 // 3])
    for n in DAMAGED:
        out[n] = str(d / n)
    return out


# ---------------------------------------------------------------- the ops
OPS = (  # (op, input, weight)
    ("deck_render", "plan", 6),
    ("deck_pdf", "forge_0.pptx", 4), ("deck_pdf", "forge_1.pptx", 3), ("deck_pdf", "big60.pptx", 4),
    ("deck_pdf", "hugepic.pptx", 2), ("deck_pdf", "arabic.pptx", 2),
    ("deck_png", "forge_2.pptx", 4), ("deck_png", "big60.pptx", 2), ("deck_png", "arabic.pptx", 2),
    ("recalc", "dcf_0.xlsx", 7), ("recalc", "dcf_1.xlsx", 6), ("recalc", "formulas20k.xlsx", 4),
    ("convert", "report.docx", 4), ("convert", "arabic.docx", 3), ("convert", "forge_1.pptx", 3),
    ("convert", "dcf_0.xlsx", 3), ("convert", "formulas20k.xlsx", 1), ("convert", "big60.pptx", 1),
    ("convert", "cut_report.docx", 1), ("convert", "random.xlsx", 1), ("convert", "cut_deck.pptx", 1),
    ("recalc", "random.xlsx", 1),
    ("cli", "report.docx", 2), ("cli", "forge_0.pptx", 2), ("cli", "dcf_1.xlsx", 2), ("cli", "cut_report.docx", 1),
)


def _pdf_pages(p: Path) -> int:
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(str(p))
    try:
        return len(doc)
    finally:
        doc.close()


def run_op(op: str, src: str, inputs: dict, work: Path, rng: random.Random) -> str:
    """Run one op; returns what it made. Raises when it made nothing."""
    import shutil
    work.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(dir=work))
    try:
        if op == "deck_render":
            from engines.forge.common import soffice_convert
            from engines.forge.render import render
            plan = rng.choice(inputs["plans"])
            p = tmp / "deck.pptx"
            r = render(json.loads(Path(plan).read_text()), str(p), carry=False, density="balanced")
            if r.get("errors"):
                raise RuntimeError(f"render errors: {r['errors'][:2]}")
            pdf = soffice_convert(str(p), "pdf", str(tmp))
            return f"{Path(plan).parent.name}: {_pdf_pages(pdf)} pages"
        if op == "deck_pdf":
            from engines.forge.common import soffice_convert
            pdf = soffice_convert(inputs[src], "pdf", str(tmp))
            return f"{_pdf_pages(pdf)} pages"
        if op == "deck_png":
            from engines.forge import review
            pngs = review.render_pngs(inputs[src], str(tmp), width_px=900)
            if not pngs:
                raise RuntimeError("no pictures")
            return f"{len(pngs)} pictures"
        if op == "recalc":
            from engines.sheets import qa
            wb = qa.recalc_values(inputs[src])
            return f"{len(wb.sheetnames)} tabs"
        if op == "convert":
            from meshpool_harness.agent import office_mcp_server as O
            O._CALL.project = str(tmp)
            text, failed = O.convert_document(inputs[src], "pdf")
            if failed:
                raise RuntimeError(str(text)[:400])
            return str(text)[-80:]
        if op == "cli":
            from meshpool_harness import soffice_cli
            cwd = os.getcwd()
            os.chdir(str(tmp))
            try:
                rc = soffice_cli.main(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(tmp),
                                       inputs[src]])
            finally:
                os.chdir(cwd)
            pdf = tmp / (Path(src).stem + ".pdf")
            if rc or not pdf.is_file():
                raise RuntimeError(f"soffice exit {rc}, file {'made' if pdf.is_file() else 'not made'}")
            return f"{_pdf_pages(pdf)} pages"
        raise ValueError(op)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def worker(k: int, n: int, seed: int, inputs: dict, out: Path) -> None:
    import meshpool_harness.agent.office_mcp_server  # noqa: F401 - imported once, before the clock
    rng = random.Random(seed * 1000 + k)
    pool = [(op, src) for op, src, w in OPS for _ in range(w)]
    log = out / f"ops-{k}.jsonl"
    for i in range(n):
        op, src = rng.choice(pool)
        t0 = time.time()
        rec = {"chat": k, "i": i, "op": op, "src": src, "pid": os.getpid(), "t0": round(t0, 3)}
        try:
            rec["made"] = run_op(op, src, inputs, out / "work" / f"chat{k}", rng)
            rec["ok"] = True
        except BaseException as e:  # noqa: BLE001 - the failure is the finding
            rec["ok"] = False
            rec["error"] = f"{type(e).__name__}: {e}"[:600]
            rec["where"] = traceback.format_exc()[-800:]
        rec["t1"] = round(time.time(), 3)
        rec["s"] = round(rec["t1"] - t0, 2)
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- watching
def _cg(cgroup: str, name: str) -> str:
    try:
        return Path(f"/sys/fs/cgroup/memory/{cgroup}/{name}").read_text()
    except OSError:
        return ""


def _oom_kills(cgroup: str) -> int:
    for ln in _cg(cgroup, "memory.oom_control").splitlines():
        if ln.startswith("oom_kill "):
            return int(ln.split()[1])
    return -1


def monitor(stop: threading.Event, mark: str, cgroup: str, res: dict) -> None:
    import psutil
    peak: dict = {}
    names: dict = {}
    most, at, series = 0, 0.0, []
    while not stop.is_set():
        live = []
        for p in psutil.process_iter(["pid", "name", "cmdline", "memory_info"]):
            try:
                if (p.info["name"] or "") != "soffice.bin" or mark not in " ".join(p.info["cmdline"] or []):
                    continue
                live.append(p.info["pid"])
                rss = p.info["memory_info"].rss / 2 ** 20
                peak[p.info["pid"]] = max(peak.get(p.info["pid"], 0.0), rss)
                names[p.info["pid"]] = next((a.split("=", 1)[1] for a in p.info["cmdline"]
                                             if a.startswith("-env:UserInstallation=")), "")
            except (psutil.Error, AttributeError):
                continue
        if len(live) > most:
            most, at = len(live), time.time()
            res["at_most"] = [{"pid": q, "profile": names.get(q, "")} for q in live]
        use = _cg(cgroup, "memory.usage_in_bytes").strip()
        series.append((round(time.time(), 1), len(live), int(use) // 2 ** 20 if use.isdigit() else -1))
        stop.wait(0.5)
    res.update(most_at_once=most, most_at=at, rss_peak_mb={str(k): round(v, 1) for k, v in peak.items()},
               profiles={str(k): v for k, v in names.items()}, series=series[-4000:])


# ---------------------------------------------------------------- what the ledger says
def classify(ex: dict, op: dict | None) -> str | None:
    """The cause of one LibreOffice exit, or None when it was a clean run. Damaged inputs that LibreOffice refused
    with a message are 'refused-damaged', not deaths."""
    rc, err = ex.get("rc"), (ex.get("stderr") or "").lower()
    src = (op or {}).get("src", "")
    if ex.get("kind") == "timeout":
        return "timeout"
    if ex.get("kind") == "stopped":
        return "stopped-by-caller"
    if isinstance(rc, int) and rc < 0:
        return f"signal:{ex.get('signal') or rc}"
    if rc == 137:
        return "signal:SIGKILL(137)"
    if rc:
        if "libc++abi" in err or "uncaught exception" in err or "terminate called" in err:
            return "uncaught-exception"
        return f"exit:{rc}"
    if ex.get("wrote") is False:
        if src in DAMAGED:
            return "refused-damaged"
        if "impl_store" in err:
            return "no-output:impl_store"
        if "could not be loaded" in err:
            return "no-output:load-failed"
        return "no-output:silent"
    return None


def analyse(out: Path, slots: int, cgroup: str, mon: dict, cg0: dict) -> dict:
    ops = []
    for f in sorted(out.glob("ops-*.jsonl")):
        ops += [json.loads(ln) for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip()]
    led = []
    tr = out / "lo_trace.jsonl"
    if tr.is_file():
        led = [json.loads(ln) for ln in tr.read_text(encoding="utf-8").splitlines() if ln.strip()]
    exits = [r for r in led if r.get("kind") in ("exit", "timeout", "stopped")]
    by_pid = defaultdict(list)
    for o in ops:
        by_pid[o["pid"]].append(o)

    names = {Path(v).name for v in json.loads((out / "inputs.json").read_text()).values() if isinstance(v, str)}

    def op_of(r):
        o = next((o for o in by_pid.get(r["pid"], []) if o["t0"] <= r["t"] <= o["t1"] + 0.5), None)
        src = next((Path(a).name for a in reversed(r.get("inputs") or []) if Path(a).name in names), None)
        if src and (o is None or o["src"] != src):      # the run's own input decides (a forge render has none)
            o = {"op": (o or {}).get("op", "?"), "src": src, "ok": (o or {}).get("ok")}
        return o

    deaths, refused = [], []
    for r in exits:
        o = op_of(r)
        why = classify(r, o)
        if why is None:
            continue
        row = {"cause": why, "op": (o or {}).get("op"), "src": (o or {}).get("src"), "rc": r.get("rc"),
               "signal": r.get("signal"), "seconds": r.get("seconds"), "rss_peak_mb": r.get("rss_peak_mb"),
               "slot": r.get("slot"), "profile": r.get("profile"), "stderr": r.get("stderr"),
               "caller": r.get("caller"), "op_ok": (o or {}).get("ok"), "t": r["t"]}
        (refused if why in ("refused-damaged", "stopped-by-caller") else deaths).append(row)
    others = [r for r in led if r.get("kind") in ("shared-exit", "session-exit")]
    for r in others:
        deaths.append({"cause": f"{r['kind']}:rc={r.get('rc')}", "t": r["t"], "seconds": r.get("seconds")})

    # runs at once (from the ledger: start = t - seconds) and profiles shared by two live runs
    spans = sorted((r["t"] - (r.get("seconds") or 0), r["t"], r.get("profile") or "", r.get("slot")) for r in exits)
    most, now, shared = 0, 0, 0
    for _, step in sorted([(s[0], 1) for s in spans] + [(s[1], -1) for s in spans], key=lambda e: (e[0], e[1])):
        now += step
        most = max(most, now)
    for i, (_, b, prof, _) in enumerate(spans):
        shared += sum(1 for s in spans[i + 1:] if s[0] < b and s[2] == prof and prof)
    inc = []
    if (out / "incidents.jsonl").is_file():
        inc = [json.loads(ln) for ln in (out / "incidents.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    by_op = defaultdict(Counter)
    for o in ops:
        by_op[f"{o['op']} {o['src']}"]["ok" if o["ok"] else "failed"] += 1
    damaged_ok = [o for o in ops if o["src"] in DAMAGED]
    real_fail = [o for o in ops if not o["ok"] and o["src"] not in DAMAGED]
    return {
        "ops": len(ops), "ops_failed": len(real_fail), "lo_runs": len(exits),
        "deaths": len(deaths), "deaths_by_cause": dict(Counter(d["cause"] for d in deaths)),
        "death_rows": deaths, "refused": dict(Counter(f"{d['cause']} {d['src']}" for d in refused)),
        "failed_ops": [{k: o.get(k) for k in ("op", "src", "s", "error")} for o in real_fail],
        "damaged_ops": dict(Counter(f"{o['op']} {o['src']} {'made a file' if o['ok'] else 'refused'}"
                                    for o in damaged_ok)),
        "by_op": {k: dict(v) for k, v in sorted(by_op.items())},
        "seconds_by_op": {k: round(sum(o["s"] for o in ops if f"{o['op']} {o['src']}" == k) / max(1, sum(v.values())),
                                   1) for k, v in by_op.items()},
        "incidents": dict(Counter(f"{i.get('component')}/{i.get('code')}/{i.get('step')} recovered={i.get('recovered')}"
                                  for i in inc)),
        "slots": slots, "most_runs_at_once_ledger": most, "most_soffice_bin_at_once": mon.get("most_at_once"),
        "runs_without_slot": sum(1 for s in spans if s[3] is False), "profile_shared_by_live_runs": shared,
        "lo_rss_peak_mb": max([r.get("rss_peak_mb") or 0 for r in exits] or [0]),
        "lo_rss_peak_mb_p50": sorted([r.get("rss_peak_mb") or 0 for r in exits] or [0])[len(exits) // 2],
        "cgroup": {"failcnt": int(_cg(cgroup, "memory.failcnt") or 0) - cg0.get("failcnt", 0),
                   "max_usage_mb": int(_cg(cgroup, "memory.max_usage_in_bytes") or 0) // 2 ** 20,
                   "oom_kill": _oom_kills(cgroup) - cg0.get("oom_kill", 0)},
    }


def leftovers(mark: str) -> list:
    import psutil
    left = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            if (p.info["name"] or "").startswith(("soffice", "oosplash")) and mark in " ".join(p.info["cmdline"] or []):
                left.append(p.info["pid"])
        except psutil.Error:
            continue
    return left


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chats", type=int, default=5)
    ap.add_argument("--ops", type=int, default=320)
    ap.add_argument("--cgroup", default="")
    ap.add_argument("--make-cgroup", action="store_true")
    ap.add_argument("--mode", default="oneoff", choices=("oneoff", "shared", "resident"))
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default="")
    ap.add_argument("--worker", type=int, default=-1)
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("--inputs", default="", help="the OUT of an earlier run: use its inputs")
    a = ap.parse_args()
    out = Path(a.out or tempfile.mkdtemp(prefix="lo-soak-")).resolve()
    if a.worker >= 0:
        os.chdir(str(APP))
        worker(a.worker, a.n, a.seed, json.loads((out / "inputs.json").read_text()), out)
        return
    out.mkdir(parents=True, exist_ok=True)
    (out / "tmp").mkdir(exist_ok=True)
    env = {"MH_ALLOW_SYSTEM_SOFFICE": "1", "MH_CONVERT_CACHE": "0", "MH_CLARITY": "0",
           "MESHPOOL_HOME": str(out / "home"), "MH_LO_TRACE": str(out / "lo_trace.jsonl"),
           "MH_LO_SHARED_DIR": str(out / "lo"), "TMPDIR": str(out / "tmp"), "MH_INCIDENTS": str(out / "incidents.jsonl"),
           "MH_LO_SHARED": "1" if a.mode == "shared" else "0", "MH_LO_RESIDENT": "1" if a.mode == "resident" else "0"}
    os.environ.update(env)
    tempfile.tempdir = None
    os.chdir(str(APP))
    t0 = time.time()
    inp = out / "inputs.json"
    if a.inputs:                                       # the inputs of an earlier run, made once
        inp.write_text((Path(a.inputs).resolve() / "inputs.json").read_text())
    if not inp.is_file():                              # made before joining the cgroup: they are not the soak
        inputs = make_inputs(out / "inputs")
        inp.write_text(json.dumps(inputs))
    (out / "lo_trace.jsonl").unlink(missing_ok=True)   # the inputs' own renders are not part of the soak
    for f in out.glob("ops-*.jsonl"):
        f.unlink()
    print(f"inputs ready in {time.time() - t0:.0f} s: {out}", flush=True)
    if a.cgroup:
        if a.make_cgroup:
            mem, cpu = Path(f"/sys/fs/cgroup/memory/{a.cgroup}"), Path(f"/sys/fs/cgroup/cpu/{a.cgroup}")
            mem.mkdir(exist_ok=True)
            cpu.mkdir(exist_ok=True)
            (mem / "memory.limit_in_bytes").write_text(str(3 * 1024 ** 3))
            (cpu / "cpu.cfs_period_us").write_text("100000")
            (cpu / "cpu.cfs_quota_us").write_text("200000")
        for ctl in ("cpu", "memory"):
            Path(f"/sys/fs/cgroup/{ctl}/{a.cgroup}/cgroup.procs").write_text(str(os.getpid()))
        try:
            Path(f"/sys/fs/cgroup/memory/{a.cgroup}/memory.max_usage_in_bytes").write_text("0")
        except OSError:
            pass
    from meshpool_harness import lo_run
    cg0 = {"failcnt": int(_cg(a.cgroup, "memory.failcnt") or 0), "oom_kill": _oom_kills(a.cgroup)} if a.cgroup else {}
    stop, mon = threading.Event(), {}
    th = threading.Thread(target=monitor, args=(stop, str(out), a.cgroup, mon), daemon=True)
    th.start()
    per = [a.ops // a.chats + (1 if k < a.ops % a.chats else 0) for k in range(a.chats)]
    t1 = time.time()
    procs = [subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--worker", str(k), "--n", str(n),
                               "--seed", str(a.seed), "--out", str(out)], cwd=str(APP), env=dict(os.environ))
             for k, n in enumerate(per)]
    for p in procs:
        p.wait()
    seconds = round(time.time() - t1, 1)
    stop.set()
    th.join(10)
    from meshpool_harness import lo_session, lo_shared
    lo_session.close_all()
    lo_shared.stop()
    time.sleep(2)
    left = leftovers(str(out))
    rep = analyse(out, lo_run.slots(), a.cgroup, mon, cg0)
    rep.update(mode=a.mode, chats=a.chats, seconds=seconds, cgroup_name=a.cgroup, left_running=left,
               worker_exits=[p.returncode for p in procs])
    (out / "lo_soak.json").write_text(json.dumps({**rep, "monitor": mon}, indent=1, ensure_ascii=False))
    brief = {k: v for k, v in rep.items() if k not in ("death_rows", "by_op", "seconds_by_op")}
    print(json.dumps(brief, indent=1, ensure_ascii=False))
    print(f"report: {out / 'lo_soak.json'}")


if __name__ == "__main__":
    main()
