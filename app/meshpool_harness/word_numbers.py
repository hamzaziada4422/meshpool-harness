"""The numbers Word draws before its list items and numbered headings ("4.2", "(b)", "iii."). They are not in the text of
the file, so a reader that skips them cannot tell which clause "4.2(b)" is."""
from __future__ import annotations

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _roman(n: int) -> str:
    out = ""
    for v, s in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"),
                 (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= v:
            out, n = out + s, n - v
    return out


def _shown(n: int, fmt: str) -> str:
    if fmt in ("lowerLetter", "upperLetter") and n > 0:
        s = chr(97 + (n - 1) % 26) * ((n - 1) // 26 + 1)
        return s if fmt == "lowerLetter" else s.upper()
    if fmt in ("lowerRoman", "upperRoman"):
        return _roman(n) if fmt == "lowerRoman" else _roman(n).upper()
    return f"{n:02d}" if fmt == "decimalZero" else str(n)


def _val(el, tag: str) -> str | None:
    x = el.find(_W + tag) if el is not None else None
    return x.get(_W + "val") if x is not None else None


class Numbers:
    """Asked for each paragraph in order: of(p) gives ("4.2", level), ("-", level) for a bullet, or None."""

    def __init__(self, doc):
        self.nums: dict = {}                               # numId -> (abstract id, {level: start override})
        self.levels: dict = {}                             # abstract id -> {level: (format, text, start)}
        self.at: dict = {}                                 # (abstract id, numId when it restarts) -> counters
        self.begun: set = set()
        self.styles = {s.get(_W + "styleId"): s for s in doc.styles.element.iter(_W + "style")}
        root = next((r.target_part.element for r in doc.part.rels.values() if r.reltype.endswith("/numbering")), None)
        for a in root.findall(_W + "abstractNum") if root is not None else []:
            self.levels[a.get(_W + "abstractNumId")] = {
                int(v.get(_W + "ilvl")): (_val(v, "numFmt") or "decimal", _val(v, "lvlText") or "", int(_val(v, "start") or 1))
                for v in a.findall(_W + "lvl")}
        for n in root.findall(_W + "num") if root is not None else []:
            over = {int(o.get(_W + "ilvl")): int(_val(o, "startOverride")) for o in n.findall(_W + "lvlOverride")
                    if _val(o, "startOverride")}
            self.nums[n.get(_W + "numId")] = (_val(n, "abstractNumId"), over)

    def _place(self, p) -> tuple[str, int] | None:
        """(numId, level) of a paragraph: its own, else its style's."""
        num = lvl = None
        ppr = p.find(_W + "pPr")
        style = _val(ppr, "pStyle")
        for _ in range(12):
            npr = ppr.find(_W + "numPr") if ppr is not None else None
            if npr is not None:
                num, lvl = num or _val(npr, "numId"), lvl if lvl is not None else _val(npr, "ilvl")
            st = self.styles.get(style)
            if num is not None or st is None:
                break
            ppr, style = st.find(_W + "pPr"), _val(st, "basedOn")
        return (num, int(lvl or 0)) if num and num != "0" else None

    def of(self, p) -> tuple[str, int] | None:
        got = self._place(p)
        if got is None or got[0] not in self.nums:
            return None
        num, lvl = got
        ab, over = self.nums[num]
        levels = self.levels.get(ab) or {}
        if lvl not in levels:
            return None
        fmt, text, _ = levels[lvl]
        if fmt in ("bullet", "none"):
            return ("-", lvl) if fmt == "bullet" else None
        count = self.at.setdefault(ab, {})
        if num not in self.begun:                          # a list of its own starts at the number it asks for
            self.begun.add(num)
            for k, start in over.items():
                count[k] = start - 1
        count[lvl] = count.get(lvl, levels[lvl][2] - 1) + 1
        for k in [k for k in count if k > lvl]:
            del count[k]
        for k in range(lvl):
            count.setdefault(k, levels[k][2] if k in levels else 1)
        for k in range(lvl + 1):
            text = text.replace(f"%{k + 1}", _shown(count[k], (levels.get(k) or ("decimal",))[0]))
        return (text.strip(), lvl) if text.strip() else None
