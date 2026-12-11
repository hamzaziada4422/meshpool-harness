"""Fonts for chart labels in other scripts, for the analysis scripts the data engine's model writes.

matplotlib's own font (DejaVu Sans) has Latin, Greek, Cyrillic, Arabic and Hebrew, but no Chinese, Japanese or
Korean: those labels were drawn as empty boxes, and nothing looked at the chart. A script calls setup() before it
plots; it adds the fonts this computer has for those scripts (and the Arabic font the app ships) as fallbacks behind
DejaVu Sans, so each label takes its glyphs from the first font that has them. matplotlib 3.11 joins Arabic and lays
it out right to left by itself once the font has the letters.

    from engines.data.chartfont import setup; setup()
"""
from __future__ import annotations

import os
import re
from pathlib import Path

_WIN = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
_OWN = Path(__file__).resolve().parents[1] / "forge" / "fonts"
CANDIDATES = [
    # Chinese, Japanese, Korean
    _WIN / "msyh.ttc", _WIN / "YuGothR.ttc", _WIN / "malgun.ttf", _WIN / "simhei.ttf",
    Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"), Path("/Library/Fonts/Arial Unicode.ttf"),
    Path("/System/Library/Fonts/Hiragino Sans GB.ttc"), Path("/System/Library/Fonts/AppleSDGothicNeo.ttc"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    Path("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"),
    Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
    Path("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"),
    # Arabic and others (DejaVu Sans covers them already; these are for a script that set another font first)
    _OWN / "NotoSansArabic-Regular.ttf", _WIN / "arial.ttf", _WIN / "segoeui.ttf",
]
NEEDS_FALLBACK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff]")    # what DejaVu Sans lacks


def setup() -> list[str]:
    """Add this computer's fonts for other scripts as fallbacks behind matplotlib's default. Returns the family list
    now in use. Safe to call more than once; does nothing when matplotlib is missing."""
    try:
        from matplotlib import font_manager as fm
        from matplotlib import rcParams
    except Exception:  # noqa: BLE001 - no matplotlib: nothing draws charts here
        return []
    names: list[str] = []
    for f in CANDIDATES:
        if not f.is_file():
            continue
        try:
            fm.fontManager.addfont(str(f))
            name = fm.FontProperties(fname=str(f)).get_name()
        except Exception:  # noqa: BLE001 - a font matplotlib cannot read is skipped
            continue
        if name not in names:
            names.append(name)
    fams = ["DejaVu Sans"] + [n for n in names if n != "DejaVu Sans"]
    rest = [n for n in rcParams["font.sans-serif"] if n not in fams]
    # the names themselves, not "sans-serif": matplotlib falls back glyph by glyph only along a list of named
    # families; the generic family resolves to its first font alone, and the boxes stayed
    rcParams["font.family"] = fams
    rcParams["font.sans-serif"] = fams + rest
    rcParams["axes.unicode_minus"] = False
    return fams


def needs_fallback(text: str) -> bool:
    return bool(NEEDS_FALLBACK.search(text or ""))


_MISSING = re.compile(r"Glyph \d+ \(.{1,80}?\) missing from (?:current )?font")


def missing_glyphs(command_log: str) -> list[str]:
    """The commands whose latest run warned that a chart label had characters its font lacks (drawn as boxes):
    matplotlib says "Glyph 20013 (...) missing from font(s) DejaVu Sans." A command run again since without the
    warning is fixed."""
    last: dict[str, str] = {}
    for block in re.split(r"\n\$ ", "\n" + (command_log or "")):
        if not block.strip():
            continue
        cmd, _, out = block.partition("\n")
        last[cmd.strip()] = out
    return [c for c, out in last.items() if _MISSING.search(out)]
