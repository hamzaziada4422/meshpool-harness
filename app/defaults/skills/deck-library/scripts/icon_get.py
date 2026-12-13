"""Get one icon from the deck's icon set, or check that a deck's icons come from one set.

    python icon_get.py growth --words "retail growth strategy"     # the set is chosen from the deck's words
    python icon_get.py risk --set lucide --color 1E5BD8 --px 96 --out /tmp/icons
    python icon_get.py --check lucide:rocket lucide:users tabler:flag

Prints JSON: icon_id, set, name, path, license (the SVG text only with --svg). One set per deck: choose it once
with --words, then pass the same --set for every other icon of the deck.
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
    ap.add_argument("query", nargs="*", help="one plain word or two for the icon's meaning")
    ap.add_argument("--set", dest="set_name", help="the deck's icon set (from an earlier call)")
    ap.add_argument("--words", help="the deck's subject words, to choose the set when --set is not given")
    ap.add_argument("--style", help="outline, filled or duotone (only when the brand asks for one)")
    ap.add_argument("--color", default="currentColor", help="hex colour without #, or currentColor (default)")
    ap.add_argument("--px", type=int, default=96)
    ap.add_argument("--out", help="a folder to write the SVG into")
    ap.add_argument("--svg", action="store_true", help="include the SVG text in the output")
    ap.add_argument("--check", nargs="+", metavar="ICON_ID", help="check these icon ids come from one set")
    a = ap.parse_args(argv)
    if not a.check and not a.query:
        ap.error("give a query, or --check with icon ids")
    sys.path.insert(0, str(_app()))
    from engines.forge.assets import icons as IC
    if a.check:
        print(json.dumps({"one_set": bool(IC.one_set_ok(a.check)), "ids": a.check}))
        return 0
    set_name = a.set_name or IC.deck_set(a.words or " ".join(a.query), style=a.style)
    color = a.color if a.color == "currentColor" or a.color.startswith("#") else "#" + a.color
    got = IC.get(" ".join(a.query), set_name=set_name, color_hex=color, px=a.px)
    if not got:
        print(json.dumps({"found": False, "set": set_name,
                          "why": "no icon for that word in the deck's set: try a plainer word once, else drop the slot"}))
        return 1
    got = dict(got)
    if a.out:
        d = Path(a.out)
        d.mkdir(parents=True, exist_ok=True)
        p = d / f"{str(got.get('name') or 'icon').replace('/', '_')}.svg"
        p.write_text(got.get("svg") or "", encoding="utf-8")
        got["written"] = str(p)
    if not a.svg:
        got.pop("svg", None)
    got["found"] = True
    print(json.dumps(got, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
