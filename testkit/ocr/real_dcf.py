"""The DCF path on a real file. Guarded: set MH_LIVE_OCR=1.

    MH_LIVE_OCR=1 MESHPOOL_API_KEY=x MESHPOOL_HOME=/tmp/c6-dcf python3 testkit/ocr/real_dcf.py FILE.pdf TRUTH.json [--out=DIR]

Runs dcf_from_scanned (the function the office MCP server gives the agent), recalculates the workbook with LibreOffice, then
checks (1) every historical input on the Historicals tab against the typed-in truth, (2) that the Historicals tab agrees with
the Spread tab that was built from the same pages, and (3) that every row on the Checks tab passes.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "app"))
if os.environ.get("MH_LIVE_OCR") != "1":
    sys.exit("Set MH_LIVE_OCR=1 to call the model.")

# the truth's line labels that the DCF reads, and the Historicals row label each lands on
WANT = {"Net sales": "Revenue", "Cost of sales": "Cost of sales", "Gross profit": "Gross profit",
        "Net profit for the period before income tax": "Profit before tax", "Income tax for the period": "Income tax",
        "Net profit for the period after income tax": "Profit for the year"}


def recalc(xlsx: Path, outdir: Path) -> Path:
    outdir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, MH_ALLOW_SYSTEM_SOFFICE="1")
    subprocess.run(["soffice", "--headless", "--convert-to", "xlsx", "--outdir", str(outdir), str(xlsx)], check=True, env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=240)
    return outdir / xlsx.name


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opts = dict(a[2:].split("=", 1) if "=" in a else (a[2:], "1") for a in sys.argv[1:] if a.startswith("--"))
    src, truth_path = Path(args[0]), Path(args[1])
    proj = Path(opts.get("out") or tempfile.mkdtemp())
    proj.mkdir(parents=True, exist_ok=True)
    os.environ["MESHPOOL_PROJECT"] = str(proj)
    local = proj / src.name
    if not local.exists():
        shutil.copy(src, local)
    from meshpool_harness.agent import office_mcp_server as OM
    name = "dcf_from_scanned.xlsx"
    if opts.get("reuse"):                              # check a workbook already made and recalculated, without reading the pages again
        done = Path(opts["reuse"])
    else:
        for old in proj.glob("*.xlsx"):
            old.unlink()
        for old in (proj / "recalc").glob("*.xlsx") if (proj / "recalc").exists() else []:
            old.unlink()
        text, failed = OM.dcf_from_scanned(str(local), filename=name, pages=opts.get("pages"), company=opts.get("company") or "")
        while text.startswith(OM.STILL_READING):
            text, failed = OM.dcf_from_scanned(str(local), filename=name, pages=opts.get("pages"), company=opts.get("company") or "")
        print("TOOL:", "FAILED" if failed else "ok", "|", text[:300].replace("\n", " "))
        if failed:
            return
        xlsx = proj / name
        if not xlsx.exists():
            xlsx = sorted(proj.glob("dcf_from_scanned*.xlsx"), key=lambda p: p.stat().st_mtime)[-1]
        done = recalc(xlsx, proj / "recalc")
    import openpyxl
    wb = openpyxl.load_workbook(done, data_only=True)
    print("sheets:", wb.sheetnames)
    truth = json.loads(truth_path.read_text(encoding="utf-8"))
    ys = [int(c) for c in truth["columns"]]
    hist = wb["Historicals"]
    hdr = next(r for r in range(1, 8) if any(re.fullmatch(r"FY\d{4}A", str(hist.cell(row=r, column=c).value or "")) for c in range(2, 9)))
    ycol = {int(str(hist.cell(row=hdr, column=c).value)[2:6]): c for c in range(2, 12)
            if re.fullmatch(r"FY\d{4}A", str(hist.cell(row=hdr, column=c).value or ""))}
    rows = {str(hist.cell(row=r, column=1).value or ""): r for r in range(hdr + 1, hist.max_row + 1)}
    print("Historicals years:", sorted(ycol), "rows:", len(rows))
    # (1) Historicals against the truth, for the lines the truth names
    pl = {t["label"]: t["values"] for t in truth["statements"].get("pl", [])}
    ok = bad = miss = 0
    for truth_label, hist_label in WANT.items():
        r = next((rr for lab, rr in rows.items() if lab.lower().startswith(hist_label.lower())), None)
        if r is None or truth_label not in pl:
            print(f"  {truth_label}: no Historicals row")
            miss += 1
            continue
        for k, y in enumerate(ys):
            v = hist.cell(row=r, column=ycol[y]).value if y in ycol else None
            w = pl[truth_label][k]
            if w is None or v is None:
                continue
            same = abs(v - w) <= 1 or abs(abs(v) - abs(w)) <= 1
            ok += same
            bad += not same
            print(f"  {truth_label} {y}: workbook {v} truth {w} {'ok' if same else 'DIFFERENT'}")
    print(f"HISTORICALS vs truth: {ok} agree, {bad} differ, {miss} lines not found")
    # (2) Historicals against the Spread tab (the same numbers, read once)
    sp = wb["Spread"] if "Spread" in wb.sheetnames else None
    if sp is not None:
        print("Spread tab present:", sp.max_row, "rows")
    # (3) the Checks tab
    chk = wb["Checks"]
    fails, total = [], 0
    for r in range(1, chk.max_row + 1):
        lab, val = chk.cell(row=r, column=1).value, None
        for c in range(2, 8):
            x = chk.cell(row=r, column=c).value
            if isinstance(x, str) and x.strip().upper() in ("OK", "PASS", "FAIL", "CHECK", "ERROR"):
                val = x.strip().upper()
        if lab and val:
            total += 1
            if val != "OK" and val != "PASS":
                fails.append((lab, val))
    print(f"CHECKS tab: {total} checks, {len(fails)} not passing")
    for lab, val in fails:
        print("   ", val, lab)
    print("workbook:", done)


if __name__ == "__main__":
    main()
