"""Real published statements against typed-in truth. Guarded: set MH_LIVE_OCR=1.

    MH_LIVE_OCR=1 MESHPOOL_API_KEY=x MESHPOOL_HOME=/tmp/c6-real python3 testkit/ocr/real_eval.py FILE.pdf TRUTH.json PAGES [--dpi=N]

PAGES is 1-based and comma separated (for example 5,6,9). With --dpi=N a text or scan PDF is first rasterised to a picture-only PDF at that
resolution with a little blur and skew (a copy is written next to the home folder), so the scan path is exercised.
For every truth statement (bs, pl, cf) the page of that kind is found, truth rows are lined up with the read rows in order (values and
standard-line roles decide), and each cell is counted: correct, unsure (flagged), confidently wrong, missing.
"""
import difflib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "app"))
if os.environ.get("MH_LIVE_OCR") != "1":
    sys.exit("Set MH_LIVE_OCR=1 to call the model.")
from meshpool_harness import numnorm as N, pdfpages as PP, scanread as SR  # noqa: E402
from engines.sheets import statement_checks as SC  # noqa: E402


def _val(pick):
    p = N.parse(pick) if pick else None
    return None if p is None else p.value


def rasterise(src, dst, dpi, blur=0.8, skew=0.6):
    import subprocess, tempfile
    from PIL import Image, ImageFilter
    tmp = Path(tempfile.mkdtemp())
    subprocess.run(["pdftoppm", "-r", str(dpi), "-gray", "-jpeg", src, str(tmp / "p")], check=True)
    ims = []
    for f in sorted(tmp.glob("p-*.jpg")):
        im = Image.open(f).convert("L").filter(ImageFilter.GaussianBlur(blur))
        im = im.rotate(skew, resample=Image.BICUBIC, expand=True, fillcolor=255)
        ims.append(im)
    ims[0].save(dst, save_all=True, append_images=ims[1:], resolution=dpi)
    return dst


def align(truth_rows, rows, order):
    """DP over rows in order: a truth row and a read row pair up when their values agree (the standard-line role adds a little)."""
    n, m = len(truth_rows), len(rows)

    def sc(i, j):
        t, r = truth_rows[i], rows[j]
        vs = [_val(r.cells[o].pick) if o < len(r.cells) and r.cells[o].pick else None for o in order]
        hits = sum(1 for a, b in zip(vs, t["values"]) if a is not None and a == b)
        role = SC.role_of(r.label)
        extra = 0.5 if role and role == SC.role_of(t["label"]) else 0.0
        near = sum(1 for a, b in zip(vs, t["values"]) if a is not None and b is not None and a != b and abs(a - b) <= 0.2 * abs(b))
        return 3 * hits + 0.7 * near + extra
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


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dpi = next((int(a[6:]) for a in sys.argv[1:] if a.startswith("--dpi=")), 0)
    src, truth_path, pages = args[0], args[1], [int(x) - 1 for x in args[2].split(",")]
    T = json.loads(Path(truth_path).read_text(encoding="utf-8"))
    path = src
    if dpi:
        from meshpool_harness import config as C
        d = C.home() / "real"
        d.mkdir(parents=True, exist_ok=True)
        path = rasterise(src, str(d / f"{Path(src).stem}_{dpi}.pdf"), dpi)
    doc = SR.read_pdf(path, pages=pages, explicit_pages=True)
    tot = {"ok": 0, "unsure": 0, "wrong": 0, "missing": 0}
    detail = []
    cols = T["columns"]
    for kind, trows in T["statements"].items():
        cands = [p for p in doc.pages.values() if p.kind == kind and p.rows]
        if not cands:
            print(f"{kind}: no page of this kind was found")
            tot["missing"] += sum(len([v for v in r["values"] if v is not None]) for r in trows)
            continue
        pg = max(cands, key=lambda p: len(p.rows))
        ycol = {}
        for c, h in enumerate(pg.columns):
            y = N.year_of(h)
            if y and y not in ycol:
                ycol[y] = c
        order = [ycol.get(int(y) if str(y).isdigit() else y, i) for i, y in enumerate(cols)] if len(ycol) >= len(cols) else list(range(len(cols)))
        order = [ycol.get(y, i) if y in ycol else i for i, y in enumerate([int(x) for x in cols])] if ycol else order
        if len(set(order)) != len(order):
            order = list(range(len(cols)))
        al = align(trows, pg.rows, order)
        k = {"ok": 0, "unsure": 0, "wrong": 0, "missing": 0}
        for i, t in enumerate(trows):
            r = pg.rows[al[i]] if i in al else None
            for ci, w in enumerate(t["values"]):
                if w is None:
                    c = r.cells[order[ci]] if r is not None and order[ci] < len(r.cells) else None
                    if c is not None and c.pick and c.status != "unsure" and _val(c.pick) not in (None, 0):
                        k["wrong"] += 1
                        detail.append(f"WRONG {kind} {t['label']!r} col{ci}: printed a dash, read {c.pick}")
                    continue
                c = r.cells[order[ci]] if r is not None and order[ci] < len(r.cells) else None
                if c is None or (not c.pick and c.status != "unsure"):
                    k["missing"] += 1
                    detail.append(f"MISSING {kind} {t['label']!r} col{ci} want {w}")
                elif c.status == "unsure":
                    k["unsure"] += 1
                elif _val(c.pick) == w:
                    k["ok"] += 1
                else:
                    k["wrong"] += 1
                    detail.append(f"WRONG {kind} {t['label']!r} col{ci} want {w} got {c.pick} reads {list(c.reads.values())}")
        print(f"{kind:3} page {pg.index + 1}: correct {k['ok']:3} unsure {k['unsure']:3} confidently wrong {k['wrong']:3} missing {k['missing']:3}  (read rows {len(pg.rows)}, truth rows {len(trows)})")
        for a in tot:
            tot[a] += k[a]
    print(f"TOTAL correct {tot['ok']} unsure {tot['unsure']} confidently wrong {tot['wrong']} missing {tot['missing']}")
    for d in detail:
        print("  " + d)


if __name__ == "__main__":
    main()
