"""Fill a picture anchor through the picture cascade, cheapest first. No spending cap unless CAP_USD is above 0.

    python picture_get.py "warehouse aisle" --w-in 4.5 --h-in 3
    python picture_get.py "team meeting" --w-in 6 --h-in 4 --steps 1,2 --library ~/Pictures --finish

Prints JSON: path, source, step, license, cost_usd, credit (or found false). --spent says how much the deck
already spent on pictures; it matters only when CAP_USD is above 0. Put the credit in the source line or notes
when the licence asks for it.
"""
import argparse
import json
import os
import sys
from pathlib import Path

CAP_USD = 0.0                                          # 0 = no limit


def _app() -> Path:
    """The app folder: four levels up from this file in the source tree, else MESHPOOL_APP."""
    here = Path(__file__).resolve().parents[4]
    for p in (here, Path(os.environ.get("MESHPOOL_APP") or here)):
        if (p / "engines" / "forge").is_dir():
            return p
    return here


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("query", nargs="+", help="what the picture shows")
    ap.add_argument("--w-in", type=float, required=True, help="the anchor's width in inches")
    ap.add_argument("--h-in", type=float, required=True, help="the anchor's height in inches")
    ap.add_argument("--steps", default="1,2,3,4", help="cascade steps to try, comma separated (1,2 spends nothing)")
    ap.add_argument("--library", nargs="*", default=None, help="folders or files of the user's own pictures")
    ap.add_argument("--spent", type=float, default=0.0, help="USD this deck already spent on pictures")
    ap.add_argument("--finish", action="store_true", help="crop and size the picture to the anchor")
    a = ap.parse_args(argv)
    left = round(CAP_USD - max(0.0, a.spent), 4) if CAP_USD > 0 else None
    sys.path.insert(0, str(_app()))
    from engines.forge.assets import pictures as PX
    steps = tuple(int(x) for x in a.steps.split(",") if x.strip())
    if left is not None and left <= 0:                 # the cap is reached: only the free steps may run
        steps = tuple(s for s in steps if s in (1, 2))
        left = 0.0
    budget = PX.Budget(cap_usd=left, per_image_usd=left) if left is not None else PX.Budget()
    lib = [str(Path(p).expanduser()) for p in a.library] if a.library else None
    got = PX.get(" ".join(a.query), a.w_in, a.h_in, budget=budget, steps=steps, library_paths=lib)
    if not got:
        print(json.dumps({"found": False, "budget_left_usd": left,
                          "why": "no step filled the anchor inside the budget: hide the anchor or take the next "
                                 "candidate without a picture slot"}))
        return 1
    got = dict(got)
    if a.finish and got.get("path"):
        done = PX.finish(got["path"], a.w_in, a.h_in)
        if done:
            got["finished"] = str(done)
    got["found"] = True
    if left is not None:
        got["budget_left_usd"] = round(left - float(got.get("cost_usd") or 0), 4)
    print(json.dumps(got, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
