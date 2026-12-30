"""The deck as far as a build got, from its journal alone (0.0.52): no model call, no wait.

A build that was stopped, or that ended on an error, had its slides written and often drawn in its job folder, and the
user was told that nothing was saved. "Show me the deck as is" then got pictures of an old deck out of another chat."""
from __future__ import annotations

import shutil
from pathlib import Path

NAME = "deck.pptx"


def make(out: str | Path) -> Path | None:
    """Write the newest state of the build in this job folder as a deck, or None when no slide with a body exists yet."""
    from meshpool_harness import checkpoint as CP
    out = Path(out)
    cp = CP.Checkpoint(out, read=True)
    dest = out / NAME
    drawn = sorted(cp.dir.glob("state-*.pptx"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in drawn:
        if _opens(p):
            shutil.copy2(p, dest)
            return dest
    slides = _written(cp)
    if not _bodies(slides):
        return None
    from engines.forge.render import render
    look = cp.get("look") or {}
    tpl, brand = look.get("template"), look.get("brand")
    try:
        render(slides, str(dest), carry=False, theme=look.get("theme"), density=look.get("density") or "balanced",
               template=tpl if tpl and Path(str(tpl)).is_file() else None, brand=brand if isinstance(brand, dict) else None,
               notes=True)
    except Exception:  # noqa: BLE001 - a look that cannot be read back: the app's own look
        render(slides, str(dest), carry=False, density="balanced", notes=True)
    return dest if _opens(dest) else None


def finished(out: str | Path) -> tuple[int, int]:
    """(slides finished, slides planned) of the build in this job folder; (0, _) when make() would find no deck in it."""
    from meshpool_harness import checkpoint as CP
    cp = CP.Checkpoint(Path(out), read=True)
    slides = _written(cp)
    n = len(slides) if _bodies(slides) else 0
    plan = cp.get("plan") or {}
    return n, max(n, len(plan.get("slides") or []) if isinstance(plan, dict) else 0)


def _bodies(slides: list[dict]) -> bool:
    return any(s.get("archetype") not in ("cover", "agenda", "section_divider", "end") for s in slides)


def _written(cp) -> list[dict]:
    """The slides written so far, in the deck's order."""
    whole = cp.get("slide:all")
    if isinstance(whole, list):
        return [s for s in whole if isinstance(s, dict)]
    keep = cp.get("clarity")
    if isinstance(keep, dict) and isinstance(keep.get("slides"), list):
        return [s for s in keep["slides"] if isinstance(s, dict)]
    got = [cp.get(k) for k in sorted(k for k in cp.kept("slide:") if k != "slide:all")]
    return [g["slide"] for g in got if isinstance(g, dict) and isinstance(g.get("slide"), dict)]


def _opens(p: Path) -> bool:
    try:
        from pptx import Presentation
        return len(Presentation(str(p)).slides) > 0
    except Exception:  # noqa: BLE001 - half written
        return False
