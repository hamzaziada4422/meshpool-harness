"""Build or update the slide asset registry, or print its counts.

    python registry_build.py            # incremental: only new or changed library items are filed
    python registry_build.py --force    # rebuild from scratch
    python registry_build.py --stats    # counts by level, anchors by role, icons, duplicates

Everything is written under kb.cache_dir()/registry, never into a library. The same as
`cd app && python -m engines.forge.assets.registry build --force`.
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
    ap.add_argument("--force", action="store_true", help="rebuild from scratch")
    ap.add_argument("--stats", action="store_true", help="print the registry's counts and stop")
    ap.add_argument("--limit", type=int, default=None, help="file at most this many items (for a quick test)")
    a = ap.parse_args(argv)
    sys.path.insert(0, str(_app()))
    from engines.forge.assets import registry as RG
    if a.stats:
        print(json.dumps(RG.stats(), indent=1, default=str))
        return 0
    if not RG.on():
        print(json.dumps({"assets": 0, "skipped": "registry off (MH_ASSET_REGISTRY=0) or no library holds items"}))
        return 0
    res = RG.build(force=a.force, limit=a.limit, progress=lambda k, n: print(f"{k}/{n}", file=sys.stderr, flush=True))
    res["where"] = str(RG.root())
    print(json.dumps(res, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
