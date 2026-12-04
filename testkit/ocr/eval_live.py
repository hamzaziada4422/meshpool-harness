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
TRUTH = json.loads((FIX / "truth.json").read_text(encoding="utf-8"))


def _value(pick):
    p = N.parse(pick) if pick else None
    return None if p is None else p.value


def _score_rows(pages, truth_rows):
    """Match each truth row to the page row whose numbers agree best; count its cells."""
    ok = unsure = wrong = missing = 0
    rows = [r for pd in pages for r in pd.rows]
    for t in truth_rows:
        want = t["values"]
        best, hits = None, -1
        for r in rows:
            vs = [_value(c.pick) for c in r.cells][:len(want)]
            h = sum(1 for a, b in zip(vs, want) if a == b)
            if h > hits:
                best, hits = r, h
        for i, w in enumerate(want):
            c = best.cells[i] if best is not None and i < len(best.cells) else None
            if c is None or (not c.pick and c.status != "unsure"):
                missing += 1
            elif c.status == "unsure":
                unsure += 1
            elif _value(c.pick) == w:
                ok += 1
            else:
                wrong += 1
    return ok, unsure, wrong, missing


def main(names):
    rows = []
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
            pd = SR.read_image_file(str(path))
            ok, un, wr, mi = _score_rows([pd], spec["rows"])
        rows.append((name, ok, un, wr, mi))
        print(f"{name:24} correct {ok:4}  unsure {un:3}  confidently wrong {wr:3}  missing {mi:3}", flush=True)
    t = [sum(r[i] for r in rows) for i in range(1, 5)]
    print(f"{'TOTAL':24} correct {t[0]:4}  unsure {t[1]:3}  confidently wrong {t[2]:3}  missing {t[3]:3}")
    print("model calls", VR.STATS)


if __name__ == "__main__":
    main(sys.argv[1:] or list(TRUTH["fixtures"]))
