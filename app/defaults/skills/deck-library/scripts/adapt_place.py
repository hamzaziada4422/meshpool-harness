"""Plan how a registry asset is adapted to a slide, and check whether the slide's words fit it.

    python adapt_place.py ASSET_ID                         # the plan at the asset's own count
    python adapt_place.py ASSET_ID --n 4 --box-aspect 2.4  # re-counted to 4 units, re-spaced to the box
    python adapt_place.py ASSET_ID --n 4 --units units.json --slide slide.json

units.json is a list of items, each {"head": "...", "body": "...", "value": "..."} (or plain strings). With --units
the words are fitted against the adapted geometry in the deck's body box (library_pick.fit): the slot texts are
printed, or why they do not fit. With --slide (the slide as written, a JSON file) a library slide dict is printed
with that slide as its fallback, ready for make_deck; its item id stays in the slide spec and is never written
into the deck.
"""
import argparse
import json
import os
import sys
from pathlib import Path


def _app() -> Path:
    """The app folder: four levels up from this file in the source tree, else MESHPOOL_APP."""
    here = Path(__file__).resolve().parents[4]
    for p in (here, Path(os.environ.get("MESHPOOL_APP") or here)):
        if (p / "engines" / "forge").is_dir():
            return p
    return here


def _units(path: str) -> list:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for u in raw:
        u = {"head": u} if isinstance(u, str) else dict(u)
        out.append({"head": str(u.get("head") or ""), "body": str(u.get("body") or ""),
                    "value": str(u.get("value") or ""), "prov": u.get("prov")})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("asset_id", help="an asset id from lookup.py")
    ap.add_argument("--n", type=int, default=None, help="the units wanted (default: the asset's own count)")
    ap.add_argument("--box-aspect", type=float, default=None, help="target box width over height (default: the body)")
    ap.add_argument("--units", help="a JSON file with the slide's items, to fit the words")
    ap.add_argument("--slide", help="the slide as written (JSON file): print a library slide with it as fallback")
    ap.add_argument("--highlight", type=int, default=None, help="the unit index (from 0) to highlight, for --slide")
    a = ap.parse_args(argv)
    if a.slide and not a.units:
        ap.error("--slide needs --units")
    sys.path.insert(0, str(_app()))
    from engines.forge import library_pick as LP
    from engines.forge.assets import adapt as AD
    from engines.forge.assets import registry as RG
    if not RG.ensure(wait=True):
        print(json.dumps({"ok": False, "why": "the registry is off or could not be built"}))
        return 1
    asset = RG.asset(a.asset_id)
    rec = RG.recipe(a.asset_id)
    if not asset or not rec or not asset.get("item"):
        print(json.dumps({"ok": False, "why": "no such asset, or it has no recipe (filed by its labels only)"}))
        return 1
    ops = RG.ops_of(a.asset_id)
    item = asset["item"]
    keep = json.loads(asset["keep"]) if asset.get("keep") else None
    kind = ops.get("recount_kind") or ""
    box = LP._boxes(False, False)
    asp = a.box_aspect or box[2] / max(0.1, box[3])
    lo, hi = RG._range(asset)
    n = None if a.n == asset.get("count") else a.n      # the asset's own count is not a re-count
    adapt = {"units": rec.get("units") or [], "kind": kind, "n": n, "box_aspect": asp if kind else None,
             "keep": keep}
    pl = AD.plan(AD.rects_of(item), adapt["units"], kind, n, adapt["box_aspect"], keep)
    out = {"asset_id": a.asset_id, "level": asset.get("level"), "job": asset.get("job"), "count": asset.get("count"),
           "count_range": [lo, hi], "recount_kind": kind, "part": keep is not None}
    if pl is None:
        out.update(ok=False, why="the asset cannot be adapted safely to that count (outside its range or no safe kind)")
        print(json.dumps(out))
        return 1
    out.update(ok=True, shapes=len(pl["place"]), units=[list(u) for u in pl["units"]])
    if a.units:
        units = _units(a.units)
        st0 = LP.structure(item)
        st1 = AD.to_structure(st0, pl, rec.get("pictures") or []) if st0 else None
        f = LP.fit(item, units, box, asset.get("job") == "matrix", st=st1) if st1 else None
        if not f:
            out.update(fits=False, why="the words do not fit at the type floor, or the body stays too empty: shorten "
                                       "once, then take the next candidate")
            print(json.dumps(out, default=str))
            return 1
        out.update(fits=True, slots=f["slots"], unused_series=f["unused"], loose_slots=f["loose"])
        if a.slide:
            s = json.loads(Path(a.slide).read_text(encoding="utf-8"))
            keep_keys = ("title", "subtitle", "source", "notes")   # fitted in the full body: no side text
            slide = {**{k: s[k] for k in keep_keys if k in s}, "archetype": "library", "item": item,
                     "slots": f["slots"], "adapt": adapt, "fallback": s}
            if a.highlight is not None:
                slide["highlight"] = a.highlight
            out["slide"] = slide
    print(json.dumps(out, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
