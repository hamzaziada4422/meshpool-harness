"""Find registry candidates for a slide, in the lookup order (exact, re-count, part, compose, semantic).

    python lookup.py "process|5|light|chevrons|nodata|full|-|wide" --text "Five steps to launch"
    python lookup.py --slide slide.json          # the signature is built from the slide dict
    python lookup.py --slide slide.json --describe

Each line is one candidate as JSON: asset_id, step, op, reason, count, origin and its anchors (id, role, capacity).
Asset and item ids are for your planning only: never write them into a deck.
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("signature", nargs="?", help="job|count|density|visual|data|scope|slots|aspect")
    ap.add_argument("--slide", help="a JSON file holding one slide dict; its signature is used")
    ap.add_argument("--text", default="", help="the slide's title or intent, for the semantic step")
    ap.add_argument("--limit", type=int, default=12)
    ap.add_argument("--steps", default="1,2,3,4,5", help="the lookup steps to run, comma separated")
    ap.add_argument("--used", nargs="*", default=[], help="item ids already used in the deck")
    ap.add_argument("--describe", action="store_true", help="also print what the slide needs (signature fields)")
    a = ap.parse_args(argv)
    if not a.signature and not a.slide:
        ap.error("give a signature or --slide")
    sys.path.insert(0, str(_app()))
    from engines.forge.assets import registry as RG
    from engines.forge.assets import signature as SG
    sig, text = a.signature, a.text
    if a.slide:
        s = json.loads(Path(a.slide).read_text(encoding="utf-8"))
        sig = sig or SG.of_slide(s)
        text = text or " ".join(str(s.get(k) or "") for k in ("title", "subtitle"))
        if a.describe:
            d = dict(SG.describe(s))
            d.pop("units", None)
            print(json.dumps({"describe": d}, default=str))
    print(json.dumps({"signature": sig, "legacy_key": SG.prefix(sig), "registry_on": RG.on()}))
    steps = tuple(int(x) for x in a.steps.split(",") if x.strip())
    RG.ensure(wait=True)                               # first use: build it here rather than in the background
    for c in RG.lookup(sig, used=set(a.used), text=text, limit=a.limit, steps=steps):
        c = dict(c)
        c["anchors"] = [{k: x.get(k) for k in ("anchor_id", "role", "capacity_chars", "capacity_lines", "min_pt")}
                        for x in c.get("anchors") or []]
        print(json.dumps(c, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
