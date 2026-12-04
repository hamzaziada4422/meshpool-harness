"""Live check of scanned-page reading against the generated fixtures (truth.json). Guarded: set MH_LIVE_OCR=1.

    MH_LIVE_OCR=1 MESHPOOL_HOME=/tmp/c6-eval MESHPOOL_API_KEY=x python3 testkit/ocr/eval_live.py [fixture ...]

Per fixture: numbers correct, flagged unsure (shown with both readings), confidently wrong (settled and not equal to the
printed value), and missing. Model answers are cached under the home folder, so a second run costs nothing.
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "app"))

if os.environ.get("MH_LIVE_OCR") != "1":
    sys.exit("Set MH_LIVE_OCR=1 to call the model.")

from meshpool_harness import numnorm as N, pdfpages as PP, scanread as SR, visionread as VR  # noqa: E402

FIX = HERE / "fixtures"
MODE = "full"                    # "baseline": one plain read of the page by the model, taken as printed (no straightening,
                                 # no second looks, no arithmetic, no local reader). "full": everything the app does.
for _a in list(sys.argv[1:]):
    if _a.startswith("--dir="):
        FIX = HERE / _a[6:]
        sys.argv.remove(_a)
    elif _a.startswith("--mode="):
        MODE = _a[7:]
        sys.argv.remove(_a)
OUTJSON = None
for _a in list(sys.argv[1:]):
    if _a.startswith("--out="):
        OUTJSON = _a[6:]
        sys.argv.remove(_a)
TRUTH = json.loads((FIX / "truth.json").read_text(encoding="utf-8"))


def _value(pick):
    p = N.parse(pick) if pick else None
    return None if p is None else p.value


def _match(pages, truth_rows):
    """For each truth row, the page row with the best mix of agreeing numbers and similar label (columns by year heading, so
    a page that prints 2023 before 2024 is not penalised). Yields (truth row, page row or None, column order, label similarity)."""
    import difflib
    from engines.sheets import statement_checks as SC
    years = TRUTH["columns"]
    cand = []
    for pd in pages:
        ycol = {}
        for c, h in enumerate(getattr(pd, "columns", []) or []):
            y = N.year_of(h)
            if y and y not in ycol:
                ycol[y] = c
        order = [ycol.get(y, i) for i, y in enumerate(years)] if len(ycol) == len(years) else list(range(len(years)))
        for r in pd.rows:
            cand.append((r, order))
    for t in truth_rows:
        best, bs, border, bsim = None, -1.0, None, 0.0
        for r, order in cand:
            cells = [r.cells[o] if o < len(r.cells) else None for o in order]
            vs = [_value(c.pick) if c is not None else None for c in cells]
            hits = sum(1 for a, b in zip(vs, t["values"]) if a == b)
            sim = difflib.SequenceMatcher(None, SC.fold(r.label), SC.fold(t["label"])).ratio()
            sc = hits * 10 + sim
            if sc > bs:
                best, bs, border, bsim = r, sc, order, sim
        yield t, best, border, bsim


def _score_rows(pages, truth_rows):
    """Count cells: correct when the settled value equals the printed value, unsure when the app flagged it, wrong when
    settled to something else, missing when empty."""
    ok = unsure = wrong = missing = 0
    for t, best, border, _sim in _match(pages, truth_rows):
        for i, w in enumerate(t["values"]):
            c = best.cells[border[i]] if best is not None and border[i] < len(best.cells) else None
            if c is None or (not c.pick and c.status != "unsure"):
                missing += 1
            elif c.status == "unsure":
                unsure += 1
            elif _value(c.pick) == w:
                ok += 1
            else:
                wrong += 1
    return ok, unsure, wrong, missing


def _digits(v):
    return len(str(int(abs(round(v)))))


def _field_counts(pages, truth_rows):
    """The four scored fields, as (numerator, denominator) pairs.
    label: the page row matched to a printed line carries the same standard line (or a very similar label);
    value: the cell was settled and equals the printed value;
    sign_scale: the cell is not confidently wrong in sign or size (right sign and digit count, or flagged unsure);
    ties: totals that add up on the final values (and are not left unflagged when they do not)."""
    from engines.sheets import statement_checks as SC
    lab = [0, 0]
    val = [0, 0]
    ss = [0, 0]
    for t, best, border, sim in _match(pages, truth_rows):
        want = SC.role_of(t["key"])
        got = SC.role_of(best.label) if best is not None else ""
        lab[1] += 1
        lab[0] += int(best is not None and ((want and got == want) or (not want and sim >= 0.6) or sim >= 0.85))
        for i, w in enumerate(t["values"]):
            val[1] += 1
            ss[1] += 1
            c = best.cells[border[i]] if best is not None and border[i] < len(best.cells) else None
            v = _value(c.pick) if c is not None and c.pick else None
            if c is not None and c.status == "unsure":
                ss[0] += 1
            elif v is not None:
                val[0] += int(v == w)
                ss[0] += int((v < 0) == (w < 0) and _digits(v) == _digits(w))
    tie = [0, 0]
    for pd in pages:
        if not pd.rows:
            continue
        st = SR.stmt_of(pd)
        totals = [(i, c) for i, r in enumerate(st.rows) if SC.row_kind(r) == "total" for c in range(len(r.vals)) if r.vals[c] is not None]
        bad = {(f.cells[0][1], f.cells[0][2]) for f in SC.check_footing(st)}
        for i, c in totals:
            tie[1] += 1
            tie[0] += int((i, c) not in bad)
    return {"label": lab, "value": val, "sign_scale": ss, "ties": tie}


def _baseline_page(path):
    """The naive way: the picture as it is, one model call, every value taken as printed with no checks."""
    from PIL import Image
    img = Image.open(path).convert("L")
    k = PP.LONG_SIDE / max(img.size)
    if k < 1:
        img = img.resize((int(img.width * k), int(img.height * k)), Image.LANCZOS)
    d = VR.read_page(PP.jpeg_bytes(img))
    cols, rows = SR.rows_of_vision(d)
    pd = SR.PageData(index=0, columns=cols)
    for r in rows:
        pd.rows.append(SR.RowData(r["label"], [SR.Cell({"vision": v} if v else {}, v or "", "single" if v else "blank") for v in r["raw"]],
                                  r["note"], r["doubt"]))
    return pd


def main(names):
    rows = []
    by_lang: dict = {}
    fields: dict = {}
    for name in names:
        spec = TRUTH["fixtures"][name]
        path = FIX / name
        if name.endswith(".pdf"):
            doc = SR.read_pdf(str(path))
            pages = [p for p in doc.pages.values()] if isinstance(doc.pages, dict) else list(doc.pages)
            statements = [p for p in pages if p.kind in ("pl", "bs", "cf")]
            truth = []
            for fx, sp in TRUTH["fixtures"].items():
                if fx.endswith(".jpg") and sp["lang"] == spec.get("lang", "en") and sp["digits"] == ("eastern" if "ar_east" in name else "western") \
                        and not fx.startswith(("rotated", "noisy", "stamp")):
                    truth += sp["rows"]
            if name == "mixed.pdf":
                truth = [r for fx in ("en_bs.jpg", "en_pl.jpg") for r in TRUTH["fixtures"][fx]["rows"]]
            ok, un, wr, mi = _score_rows(statements, truth)
        else:
            pd = _baseline_page(str(path)) if MODE == "baseline" else SR.read_image_file(str(path))
            ok, un, wr, mi = _score_rows([pd], spec["rows"])
            for grp in ("all", spec.get("lang", "en")):
                fc = fields.setdefault(grp, {})
                for k, (n, d) in _field_counts([pd], spec["rows"]).items():
                    fc.setdefault(k, [0, 0])
                    fc[k][0] += n
                    fc[k][1] += d
                cw = fc.setdefault("confident_wrong", [0, 0])
                cw[0] += wr
                cw[1] += ok + un + wr + mi
            g = by_lang.setdefault(spec.get("lang", "en"), [0, 0, 0, 0])
            for i, v in enumerate((ok, un, wr, mi)):
                g[i] += v
            if spec.get("covered_row"):
                cov = [t for t in spec["rows"] if t["key"] == spec["covered_row"]]
                c_ok, c_un, c_wr, c_mi = _score_rows([pd], cov)
                print(f"   under the stamp or signature ({spec['covered_row']}): correct {c_ok} unsure {c_un} wrong {c_wr} missing {c_mi}")
        rows.append((name, ok, un, wr, mi))
        print(f"{name:24} correct {ok:4}  unsure {un:3}  confidently wrong {wr:3}  missing {mi:3}", flush=True)
    t = [sum(r[i] for r in rows) for i in range(1, 5)]
    print(f"{'TOTAL':24} correct {t[0]:4}  unsure {t[1]:3}  confidently wrong {t[2]:3}  missing {t[3]:3}")
    for lang, g in sorted(by_lang.items()):
        n = sum(g)
        print(f"[{MODE}] {lang:4} cells {n:4}  correct {g[0]/n:6.1%}  unsure {g[1]/n:6.1%}  confidently wrong {g[2]/n:6.1%}  missing {g[3]/n:6.1%}")
    if OUTJSON:
        Path(OUTJSON).write_text(json.dumps({"mode": MODE, "dir": str(FIX), "fields": fields, "calls": dict(VR.STATS)}, indent=1))
    print("model calls", VR.STATS)


if __name__ == "__main__":
    main(sys.argv[1:] or list(TRUTH["fixtures"]))
