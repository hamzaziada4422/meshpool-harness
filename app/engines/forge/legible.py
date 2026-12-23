"""Every word and number on a page reads on what is behind it: at least spacing.INK_MIN to 1.

A client's palette decides the colours, so a mid blue that carries white words in one look is too light for them in the
next, and an accent number that reads on a light card is lost on a grey one. White words keep their colour and the fill
behind them goes a shade darker (every fill of that colour on the page with it); other words take the text colour."""
from __future__ import annotations

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.oxml.ns import qn

from . import spacing as SP
from . import whitespace as WS
from .brand import contrast

DARKER = (0.94, 0.88, 0.82, 0.76, 0.70)     # shares of a fill's lightness tried in turn
LIGHT = 3.0                                 # a word this far from black in contrast is a light word


def _darker(hexa: str, k: float) -> str:
    import colorsys
    h, li, s = colorsys.rgb_to_hls(*(int(hexa[i:i + 2], 16) / 255 for i in (0, 2, 4)))
    return "".join(f"{round(v * 255):02X}" for v in colorsys.hls_to_rgb(h, li * k, s))


def _fills(slide, hexa, theme, cmap):
    """The colour nodes of every shape and cell on the page filled with this colour."""
    for sh in WS._flatten(slide.shapes):
        nodes = [WS._sppr(sh)] if WS._sppr(sh) is not None else []
        if getattr(sh, "has_table", False) and sh.has_table:
            nodes += [c._tc.tcPr for row in sh.table.rows for c in row.cells if c._tc.tcPr is not None]
        for nd in nodes:
            f = nd.find(qn("a:solidFill"))
            if f is not None and len(f) and SP._colour(f, theme, cmap) == hexa:
                yield f[0]


def _shade(node, k: float) -> None:
    old = node.find(qn("a:lumMod"))
    val = int(round((int(old.get("val")) if old is not None else 100000) * k))
    if old is None:
        old = node.makeelement(qn("a:lumMod"), {})
        node.append(old)
    old.set("val", str(val))


def settle(slide) -> int:
    """Make the page's weak words readable; the number of runs or fills changed."""
    k = 0
    for _ in range(4):
        weak = list(SP.weak_inks(slide))
        if not weak:
            break
        theme, cmap = SP._theme(slide)
        done = set()
        for _sh, run, fg, under, by in weak:
            if under in done:
                continue
            step = next((q for q in DARKER if contrast(fg, _darker(under, q)) >= SP.INK_MIN + 0.05), None) \
                if by is not None and contrast(fg, "000000") > contrast(fg, "FFFFFF") * LIGHT and contrast(fg, under) >= 2 else None
            if step:
                for node in list(_fills(slide, under, theme, cmap)):
                    _shade(node, step)
                    k += 1
                done.add(under)
                continue
            inks = [(contrast(SP._hex_of(role, theme, cmap), under), slot) for role, slot in (("tx1", TC.TEXT_1), ("bg1", TC.BACKGROUND_1))]
            best = max(inks, key=lambda v: v[0])
            if best[0] > contrast(fg, under) + 0.05:
                run.font.color.theme_color = best[1]
                k += 1
    return k
