"""Which bundled icon set looks most like the slide library's icons.

A deck that mixes library icons with set icons should still look like one family. This measures how the library's
SVGs are drawn (how many are outlines or solid shapes, how thick their lines are against the icon's size, how
round their corners are) and the same for a sample of each bundled set, and names the closest set. The answer is
cached on disk, keyed by the library files and the sets, so it is measured once.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from meshpool_harness.core.swallowed import swallowed

SAMPLE = 40
_MEM: dict = {}


def measure(svgs: list[str]) -> dict:
    """{"solid": share drawn without a stroke, "line": mean stroke width / icon size of the stroked ones (0 if none),
    "round": share of corners that are round (round caps and joins, or curve commands in solid shapes), "n": count}."""
    solid = line = rnd = 0.0
    nlines = 0
    n = 0
    for t in svgs:
        if not t or "<svg" not in t:
            continue
        n += 1
        vb = re.search(r'viewBox="([^"]+)"', t)
        size = 24.0
        if vb:
            parts = re.split(r"[ ,]+", vb.group(1).strip())
            try:
                size = max(float(parts[2]), float(parts[3])) or 24.0
            except (IndexError, ValueError):
                pass
        strokes = [s for s in re.findall(r'stroke="([^"]*)"', t) if s.lower() not in ("none", "")]
        strokes += re.findall(r"stroke:\s*([^;\"]+)", t)
        strokes = [s for s in strokes if s.strip().lower() != "none"]
        widths = [float(w) for w in re.findall(r'stroke-width[=:]\s*"?([0-9.]+)', t)]
        if not strokes:
            solid += 1
            d = " ".join(re.findall(r'\sd="([^"]*)"', t))
            curves = len(re.findall(r"[CcSsQqAa]", d))
            cmds = len(re.findall(r"[MmLlHhVvCcSsQqTtAaZz]", d)) or 1
            rnd += min(1.0, curves / cmds * 1.5)
        else:
            w = (sum(widths) / len(widths)) if widths else 1.0
            line += w / size
            nlines += 1
            rnd += 1.0 if ('linecap="round"' in t or "linecap:round" in t or 'linejoin="round"' in t) else 0.0
    if not n:
        return {"solid": 0.0, "line": 0.0, "round": 0.0, "n": 0}
    return {"solid": round(solid / n, 4), "line": round(line / nlines, 4) if nlines else 0.0,
            "round": round(rnd / n, 4), "n": n}


def distance(a: dict, b: dict) -> float:
    """How far two measurements are apart: solid against outline counts most, then line weight, then corners."""
    return abs(a["solid"] - b["solid"]) + 6.0 * abs(a["line"] - b["line"]) + 0.3 * abs(a["round"] - b["round"])


def library_svgs() -> list[str]:
    """The SVG text of every drawable library icon (the user's library first, then the built-in one)."""
    out: list[str] = []
    try:
        from . import library as LIB
        for row in LIB._icon_rows():
            try:
                out.append((Path(row["root"]) / row["file"]).read_text(encoding="utf-8", errors="replace"))
            except OSError:
                pass
    except Exception as _e:                                      # noqa: BLE001 - no library, no measurement
        swallowed(_e, "engines.forge.icon_style.library_svgs")
    return out


def set_svgs(set_name: str, k: int = SAMPLE) -> list[str]:
    """A fixed sample of k icons of a bundled set: every n-th name in sorted order."""
    from engines import icons as IC
    names = sorted(IC._icons(set_name))
    step = max(1, len(names) // k)
    return [t for t in (IC.svg(n, set_name) for n in names[::step][:k]) if t]


def _cache_file() -> Path:
    try:
        from engines import icons as IC
        return IC.forge_cache() / "icon_style.json"
    except Exception:                                      # noqa: BLE001
        return Path.home() / ".meshpool" / "icon_style.json"


def _key(svgs: list[str]) -> str:
    from engines import icons as IC
    h = hashlib.sha1(("|".join(IC.SETS) + str(len(svgs))).encode())
    for t in svgs:
        h.update(hashlib.sha1(t.encode()).digest())
    return h.hexdigest()[:16]


def closest_set(svgs: list[str] | None = None) -> str:
    """The bundled set whose style is closest to the library icons (measured, cached). "lucide" when there is no
    library or nothing can be measured."""
    svgs = library_svgs() if svgs is None else svgs
    if not svgs:
        return "lucide"
    key = _key(svgs)
    if key in _MEM:
        return _MEM[key]["set"]
    f = _cache_file()
    try:
        c = json.loads(f.read_text(encoding="utf-8"))
        if c.get("key") == key and c.get("set"):
            _MEM[key] = c
            return c["set"]
    except (OSError, ValueError):
        pass
    res = rank(svgs)
    c = {"key": key, "set": res["set"], "library": res["library"], "scores": res["scores"]}
    _MEM[key] = c
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(c), encoding="utf-8")
    except OSError:
        pass
    return c["set"]


def rank(svgs: list[str]) -> dict:
    """{"library": measurement, "set": closest set, "scores": {set: distance}} (no cache)."""
    from engines import icons as IC
    lib = measure(svgs)
    scores = {}
    for s in IC.SETS:
        try:
            scores[s] = round(distance(lib, measure(set_svgs(s))), 4)
        except Exception:                                  # noqa: BLE001 - a set that cannot be read is skipped
            continue
    if not scores:
        return {"library": lib, "set": "lucide", "scores": {}}
    best = min(scores, key=lambda s: (scores[s], s != "lucide", s))
    return {"library": lib, "set": best, "scores": dict(sorted(scores.items(), key=lambda kv: kv[1]))}
