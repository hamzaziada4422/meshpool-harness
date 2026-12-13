"""Render a deck to PNGs and run the deck checks on it, so you can look at every slide.

    python deck_check_look.py deck.pptx                    # PNGs next to a report in deck_look/ beside the deck
    python deck_check_look.py deck.pptx --out /tmp/look --width 1600 --render-checks

Prints the path of every PNG, then the check report (the deck rules of check_deck, and for a one-slide deck the
library layout measures of libcheck), and writes the report to report.txt in the same folder. Needs LibreOffice to
render; without it the PNGs are not made, which is a check that did not run, not a pass.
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
    ap.add_argument("deck", help="the .pptx to look at")
    ap.add_argument("--out", help="folder for the PNGs and report (default: deck_look next to the deck)")
    ap.add_argument("--width", type=int, default=1500, help="PNG width in pixels")
    ap.add_argument("--no-check", action="store_true", help="only render, do not run the checks")
    ap.add_argument("--render-checks", action="store_true", help="also run the checks that need a LibreOffice render")
    a = ap.parse_args(argv)
    deck = Path(a.deck).expanduser().resolve()
    if not deck.is_file():
        print(f"No such file: {deck}", file=sys.stderr)
        return 2
    out = Path(a.out).expanduser() if a.out else deck.parent / f"{deck.stem}_look"
    out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(_app()))
    report: list[str] = []
    code = 0
    try:
        from engines.forge.common import find_soffice
        from engines.forge.review import render_pngs
        if not find_soffice():
            raise RuntimeError("LibreOffice is not installed here")
        for n, p in render_pngs(str(deck), str(out), width_px=a.width):
            print(p)
    except Exception as e:                             # noqa: BLE001 - say what did not run, never call it a pass
        msg = f"The slides were not rendered ({type(e).__name__}: {e}). The look check did not run."
        print(msg, file=sys.stderr)
        report.append(msg)
        code = 3
    if not a.no_check:
        try:
            from engines.forge import tools as FT
            check = getattr(FT, "check_deck", None)
            if callable(check):
                text, _err = check(str(deck), render=a.render_checks)
                report.append(text)
        except Exception as e:                         # noqa: BLE001
            report.append(f"check_deck did not run ({type(e).__name__}: {e}).")
        try:
            from pptx import Presentation
            from engines.forge import libcheck as LC
            if callable(getattr(LC, "measure", None)) and len(Presentation(str(deck)).slides) == 1:
                m = LC.measure(str(deck))
                report.append("libcheck: " + json.dumps({k: m.get(k) for k in (
                    "findings", "arrows_against", "gray", "ghost", "gray_text", "hidden", "empty", "missing")},
                    default=str))
        except Exception as e:                         # noqa: BLE001
            report.append(f"libcheck did not run ({type(e).__name__}: {e}).")
    if report:
        rp = out / "report.txt"
        rp.write_text("\n\n".join(report) + "\n", encoding="utf-8")
        print("\n\n".join(report))
        print(rp)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
