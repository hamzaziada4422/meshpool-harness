#!/usr/bin/env python3
"""Why did one research question fail? Prints, for a question, what each search returned and, for each link, how the page was
fetched (plain, sharp, browser, archive), its size, whether it was a PDF and how many pages, or the exact error.

    python3 testkit/research_diag.py "Saudi Aramco 2025 dividend and capital expenditure guidance" [--queries "q1" "q2"]
"""
import argparse
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--queries", nargs="*", default=[])
    a = ap.parse_args()
    os.environ.update(MESHPOOL_HOME=tempfile.mkdtemp(prefix="mp-diag-"), MH_SEARCH_CACHE_S="0", MH_PAGE_CACHE_S="0")
    from meshpool_harness import web as W
    qs = a.queries or [W._keywords(a.question)] + W._worldwide_queries(a.question, [W._keywords(a.question)])
    for q in qs:
        print(f"\n== search: {q}")
        try:
            rows = W.search(q, 20)
        except Exception as e:  # noqa: BLE001
            print("   FAILED:", str(e)[:400])
            continue
        print(f"   {len(rows)} results from {len({W._pub(r['url']) for r in rows})} publishers")
        for r in rows[:12]:
            t0 = time.time()
            try:
                p = W.fetch(r["url"])
                kind = "PDF" if p.get("pdf_path") else p.get("type", "")
                print(f"   OK   {time.time() - t0:4.1f}s via={p.get('via', 'plain'):7} {kind:10} {len(p.get('text') or ''):7} chars  {r['url'][:90]}")
            except Exception as e:  # noqa: BLE001
                print(f"   FAIL {time.time() - t0:4.1f}s {str(e)[:110]}  {r['url'][:70]}")
    print("\n== engines (answered / calls):")
    print("   (see the failures above; a refused page names the HTTP code)")


if __name__ == "__main__":
    main()
