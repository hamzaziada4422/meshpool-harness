"""The real tool path, cell by cell. Guarded: set MH_LIVE_OCR=1.

    MH_LIVE_OCR=1 MESHPOOL_API_KEY=x MESHPOOL_HOME=/tmp/c6-wb python3 testkit/ocr/real_workbook.py FILE.pdf TRUTH.json [--pages=4,5,8] [--out=DIR] [--v]

Runs the function the office MCP server gives the agent (spread_from_scanned) on the file, then reads every input cell of the
Spread sheet back from the saved workbook (a blue input: a line item, or the printed total kept beside a total that is a
formula) and compares it with the typed-in truth: correct, unsure (yellow), wrong (a confident cell that differs from the
printed number) and missing (a truth cell with no input in the workbook).
"""
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "app"))
if os.environ.get("MH_LIVE_OCR") != "1":
    sys.exit("Set MH_LIVE_OCR=1 to call the model.")

KINDS = {"Income statement": "pl", "Balance sheet": "bs", "Cash flow statement": "cf"}


def sections(ws):
    """Spread rows by statement: {kind: [(row label, {year: (value, unsure) or None}, row number)]}, the years and the page of each statement."""
    hdr = next(r for r in range(1, 12) if str(ws.cell(row=r, column=1).value or "").startswith("Line as printed"))
    years, ycol, pcol = [], {}, {}
    for c in range(3, ws.max_column + 1):
        h = str(ws.cell(row=hdr, column=c).value or "")
        m = re.fullmatch(r"FY(\d{4})A", h)
        if m:
            years.append(int(m.group(1)))
            ycol[int(m.group(1))] = c
        m = re.fullmatch(r"FY(\d{4}) total as printed", h)
        if m:
            pcol[int(m.group(1))] = c
    out, kind, page = {}, None, {}
    for r in range(hdr + 1, ws.max_row + 1):
        a = ws.cell(row=r, column=1).value
        m = re.fullmatch(r"(Income statement|Balance sheet|Cash flow statement) \(page (\d+)\)", a) if isinstance(a, str) else None
        if m:
            kind = KINDS[m.group(1)]
            page.setdefault(kind, int(m.group(2)))
            out.setdefault(kind, [])
            continue
        if kind is None:
            continue
        a = a if a is not None else "(no label)"          # a subtotal printed without a label
        vals = {}
        for y in years:
            c = pcol[y] if (y in pcol and ws.cell(row=r, column=pcol[y]).value is not None) else ycol[y]
            cell = ws.cell(row=r, column=c)
            v = cell.value
            if isinstance(v, str) and v.startswith("="):
                v = None
            if v is None:
                vals[y] = None
                continue
            fill = cell.fill.fgColor.rgb if cell.fill is not None and cell.fill.fill_type == "solid" else None
            vals[y] = (v, str(fill or "").upper().endswith("FFF2A8"))
        if any(v is not None for v in vals.values()):
            out[kind].append((a, vals, r))
    return out, years, page


def align(truth_rows, rows, years):
    n, m = len(truth_rows), len(rows)

    def sc(i, j):
        t, r = truth_rows[i], rows[j]
        hits = near = 0
        for k, y in enumerate(years):
            cell, w = r[1].get(y), t["values"][k]
            if cell is None or w is None or not isinstance(cell[0], (int, float)):
                continue
            if cell[0] == w or (w < 0 < cell[0] and cell[0] == -w):
                hits += 1
            elif abs(cell[0] - w) <= 0.2 * abs(w):
                near += 1
        return 3 * hits + 0.7 * near
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            s = sc(i, j)
            best[i][j] = max(best[i + 1][j], best[i][j + 1], (s + best[i + 1][j + 1]) if s >= 1.5 else 0.0)
    out, i, j = {}, 0, 0
    while i < n and j < m:
        s = sc(i, j)
        if s >= 1.5 and abs(best[i][j] - (s + best[i + 1][j + 1])) < 1e-9:
            out[i] = j
            i, j = i + 1, j + 1
        elif best[i + 1][j] >= best[i][j + 1]:
            i += 1
        else:
            j += 1
    return out


def compare(xlsx, truth, cells=None):
    """cells, when a list is given, receives one (statement, label, year, truth, workbook, verdict) per printed number."""
    import openpyxl
    wb = openpyxl.load_workbook(xlsx)
    got, years, page = sections(wb["Spread"])
    ys = [int(c) for c in truth["columns"]]
    res = {}
    for kind, trows in truth["statements"].items():
        rows = got.get(kind)
        k = {"ok": 0, "unsure": 0, "unsure_right": 0, "wrong": 0, "missing": 0}
        detail = []
        if not rows:
            k["missing"] = sum(1 for t in trows for v in t["values"] if v is not None)
            res[kind] = (k, detail, None)
            continue
        al = align(trows, rows, ys)
        for i, t in enumerate(trows):
            r = rows[al[i]] if i in al else None
            for ci, w in enumerate(t["values"]):
                cell = r[1].get(ys[ci]) if r is not None else None
                if cells is not None and w is not None:
                    have = cell[0] if cell is not None else None
                    same = isinstance(have, (int, float)) and (have == w or (w < 0 < have and have == -w and kind == "pl"))
                    if not isinstance(have, (int, float)):
                        verdict = "missing"
                    elif cell[1]:
                        verdict = "yellow, right" if same else "yellow, differs"
                    else:
                        verdict = "correct" if same else "WRONG"
                    cells.append((kind, t["label"], ys[ci], w, have if isinstance(have, (int, float)) else None, verdict))
                if w is None:
                    if cell is not None and not cell[1] and cell[0] not in (0, None):
                        k["wrong"] += 1
                        detail.append(f"WRONG {t['label']!r} {ys[ci]}: printed a dash, workbook has {cell[0]}")
                    continue
                if cell is None or not isinstance(cell[0], (int, float)):
                    k["missing"] += 1
                    detail.append(f"MISSING {t['label']!r} {ys[ci]} want {w}")
                elif cell[1]:
                    k["unsure"] += 1
                    if cell[0] == w:
                        k["unsure_right"] += 1
                    detail.append(f"UNSURE {t['label']!r} {ys[ci]} want {w} has {cell[0]}")
                elif cell[0] == w:
                    k["ok"] += 1
                elif w < 0 < cell[0] and cell[0] == -w and kind == "pl":
                    k["ok"] += 1                              # a cost printed without brackets: the workbook keeps it as printed and subtracts it
                    k["flipped"] = k.get("flipped", 0) + 1
                else:
                    k["wrong"] += 1
                    detail.append(f"WRONG {t['label']!r} {ys[ci]} want {w} has {cell[0]} (row {r[2]})")
        res[kind] = (k, detail, page.get(kind))
    return res


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opts = dict(a[2:].split("=", 1) if "=" in a else (a[2:], "1") for a in sys.argv[1:] if a.startswith("--"))
    src, truth_path = Path(args[0]), args[1]
    proj = Path(opts.get("out") or tempfile.mkdtemp())
    proj.mkdir(parents=True, exist_ok=True)
    os.environ["MESHPOOL_PROJECT"] = str(proj)
    local = proj / src.name
    if not local.exists():
        shutil.copy(src, local)
    from meshpool_harness.agent import office_mcp_server as OM
    for old in proj.glob("*.xlsx"):
        old.unlink()                                  # the tool never replaces a file, it writes "name (2).xlsx"
    name = Path(truth_path).parent.name + "_" + Path(truth_path).stem + "_spread.xlsx"
    text, failed = OM.spread_from_scanned(str(local), filename=name, pages=opts.get("pages"))
    while text.startswith(OM.STILL_READING):          # a long report: the tool says so and the same call waits on the same work
        text, failed = OM.spread_from_scanned(str(local), filename=name, pages=opts.get("pages"))
    print("TOOL:", "FAILED" if failed else "ok", "|", text[:400].replace("\n", " "))
    if failed:
        return
    xlsx = proj / name
    if not xlsx.exists():
        xlsx = sorted(proj.glob(Path(name).stem + "*.xlsx"), key=lambda p: p.stat().st_mtime)[-1]
    truth = json.loads(Path(truth_path).read_text(encoding="utf-8"))
    res = compare(xlsx, truth)
    tot = {"ok": 0, "unsure": 0, "unsure_right": 0, "wrong": 0, "missing": 0}
    for kind, (k, detail, pg) in res.items():
        print(f"{kind:3} page {pg}: correct {k['ok']:3} unsure {k['unsure']:3} (of which right {k['unsure_right']:3}) wrong {k['wrong']:3} missing {k['missing']:3}")
        for a in tot:
            tot[a] += k[a]
        if opts.get("v"):
            for d in detail:
                print("   ", d)
    print(f"TOTAL correct {tot['ok']} unsure {tot['unsure']} (right {tot['unsure_right']}) wrong {tot['wrong']} missing {tot['missing']}  workbook {xlsx}")


if __name__ == "__main__":
    main()
