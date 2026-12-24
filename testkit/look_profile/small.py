"""Small copies of the design pictures for the repository: WebP, each under 200 KB."""
from pathlib import Path

from PIL import Image


def small(src, dest, kinds="", quality=60):
    """Every PNG under src as WebP in dest, in the same folders; with kinds only names that end like one of them
    ("light-1440-en,dark-760-ar"). Copies that have no picture any more go."""
    src, dest, total, keep = Path(src), Path(dest), 0, set()
    for p in sorted(src.rglob("*.png")):
        if kinds and not p.stem.endswith(tuple(kinds.split(","))):
            continue
        out = dest / p.relative_to(src).with_suffix(".webp")
        out.parent.mkdir(parents=True, exist_ok=True)
        for q in (quality, 45, 30):
            Image.open(p).convert("RGB").save(out, "WEBP", quality=q, method=6)
            if out.stat().st_size < 200_000:
                break
        keep.add(out)
        total += out.stat().st_size
    for old in set(dest.rglob("*.webp")) - keep:
        old.unlink()
    return len(keep), total
