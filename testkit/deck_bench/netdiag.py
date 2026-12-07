"""Which search engines and sources work from this computer, with the full error of each. Run with the app's Python:
python netdiag.py   (prints JSON; no model needed)."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "app"))
from meshpool_harness import web as W  # noqa: E402

out = {}
for name, fn in W.ENGINES.items():
    t = time.time()
    try:
        rows = getattr(W, fn)("autodesk fiscal 2026 revenue growth", 5)
        out[name] = {"ok": len(rows), "first": rows[0]["url"] if rows else "", "s": round(time.time() - t, 1)}
    except Exception as e:  # noqa: BLE001
        out[name] = {"error": f"{type(e).__name__}: {e}"[:900], "s": round(time.time() - t, 1)}
for url in ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=ADSK", "https://query1.finance.yahoo.com/v7/finance/quote?symbols=ADSK",
            "https://en.wikipedia.org/wiki/Autodesk", "https://investors.autodesk.com/", "https://csimarket.com/"):
    try:
        st = W._get(url, timeout=12)[0]
        out[url] = {"status": st}
    except Exception as e:  # noqa: BLE001
        out[url] = {"error": f"{type(e).__name__}: {e}"[:600]}
try:
    out["search()"] = [r["url"] for r in W.search("autodesk fiscal 2026 revenue growth", 5)]
except Exception as e:  # noqa: BLE001
    out["search()"] = {"error": str(e)[:1200]}
print(json.dumps(out, indent=1))
