"""In-place deck editing through python-pptx: open an existing .pptx, find a slide or shape, change only that, verify, save.
This is the edit API a future "meshpool in PowerPoint" or "meshpool in Excel" add-in can call. It never rebuilds a deck
(audit M55): every slide a call does not name is left byte-for-byte as it was. A slide map (slide_map.json) sits next to a
deck so a later edit finds pages by number, title or shape text."""
from __future__ import annotations

import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from meshpool_harness.numnorm import as_typed


class Deck:
    def __init__(self, path):
        self.path = Path(path)
        self.prs = Presentation(str(self.path))

    # --- find
    def slide_map(self) -> list[dict]:
        out = []
        for i, sl in enumerate(self.prs.slides, 1):
            shapes = []
            for sh in sl.shapes:
                kind = "chart" if sh.has_chart else "table" if sh.has_table else "picture" if sh.shape_type == 13 else "text" if sh.has_text_frame else "shape"
                shapes.append({"id": sh.shape_id, "kind": kind, "text": (as_typed(sh.text_frame.text[:60]) if sh.has_text_frame else "")})
            first = next((s["text"] for s in shapes if s["text"].strip()), "")
            out.append({"slide": i, "title": first, "shapes": shapes})
        return out

    def find_slide(self, text: str) -> int | None:
        t = text.lower()
        for m in self.slide_map():
            if t in m["title"].lower() or any(t in s["text"].lower() for s in m["shapes"]):
                return m["slide"]
        return None

    def _slide(self, n: int):
        return self.prs.slides[n - 1]

    # --- change (each returns the number of things changed)
    def replace_text(self, n: int, old: str, new: str) -> int:
        k = 0
        for sh in self._slide(n).shapes:
            if sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        said = as_typed(r.text)              # a space or hyphen that holds its line is still one
                        if as_typed(old) in said:
                            r.text = r.text.replace(old, new) if old in r.text else said.replace(as_typed(old), new); k += 1
        return k

    def set_title(self, n: int, title: str) -> bool:
        for sh in self._slide(n).shapes:
            if sh.has_text_frame and sh.text_frame.text.strip():
                runs = [r for p in sh.text_frame.paragraphs for r in p.runs]
                if not runs:
                    return False
                runs[0].text = title
                for r in runs[1:]:
                    r.text = ""
                return True
        return False

    def set_chart_data(self, n: int, cats: list, series: list[tuple[str, list]]) -> bool:
        from pptx.chart.data import CategoryChartData
        for sh in self._slide(n).shapes:
            if sh.has_chart:
                cd = CategoryChartData(); cd.categories = cats
                for name, vals in series:
                    cd.add_series(name, vals)
                sh.chart.replace_data(cd)
                return True
        return False

    def recolor(self, n: int, old_hex: str, new_hex: str) -> int:
        k = 0
        for sh in self._slide(n).shapes:
            try:
                if sh.fill.type == 1 and str(sh.fill.fore_color.rgb) == old_hex.upper():
                    sh.fill.fore_color.rgb = RGBColor.from_string(new_hex.upper()); k += 1
            except Exception as _e:  # noqa: BLE001 - shapes without a solid fill
                from meshpool_harness.core.swallowed import swallowed
                swallowed(_e, "forge.deckedit.recolor")
        return k

    def delete_slide(self, n: int) -> None:
        lst = self.prs.slides._sldIdLst
        sid = list(lst)[n - 1]
        self.prs.part.drop_rel(sid.rId)
        lst.remove(sid)

    # --- verify and save
    def verify(self, ask: str = "") -> list[tuple[int, str]]:
        from engines.forge import codedeck
        self.save()
        return codedeck.lint_file(self.path, ask)

    def save(self, to=None) -> Path:
        p = Path(to) if to else self.path
        self.prs.save(str(p))
        (p.parent / "slide_map.json").write_text(json.dumps(self.slide_map(), indent=1))
        return p


import re as _re
import shutil as _sh


def simple_edit(task: str, run: Path, out_pptx: Path) -> dict | None:
    """Follow-ups that are exact text or colour swaps ("replace 'Q3' with 'Q4'", "change colour 1B2A4A to D96B00") are
    applied IN PLACE to a copy of the deck and, so the two never drift apart, to the saved build script. Returns None for
    anything else (the model edits the script then) or when the old text is not found literally in both."""
    m = _re.search(r"""replace\s+["'\u2018\u201c](.+?)["'\u2019\u201d]\s+with\s+["'\u2018\u201c](.+?)["'\u2019\u201d]""", task, _re.I)
    c = _re.search(r"colou?r\s+#?([0-9a-f]{6})\s+(?:to|with)\s+#?([0-9a-f]{6})", task, _re.I)
    script = Path(run) / "deck_best.py"
    if not (m or c) or not script.is_file():
        return None
    src = Path(run) / "deck.pptx"
    if not src.is_file():
        return None
    code = script.read_text()
    if m and m.group(1) not in code:
        return None                               # the script builds that text some other way: let the model edit it
    _sh.copyfile(src, out_pptx)
    d = Deck(out_pptx); n = 0
    for i in range(1, len(d.prs.slides) + 1):
        if m:
            n += d.replace_text(i, m.group(1), m.group(2))
        else:
            n += d.recolor(i, c.group(1), c.group(2))
    if not n:
        out_pptx.unlink(missing_ok=True)
        return None
    d.save()
    if m:
        script.write_text(code.replace(m.group(1), m.group(2)))
    else:
        script.write_text(_re.sub(c.group(1), c.group(2), code, flags=_re.I))
    _sh.copyfile(out_pptx, Path(run) / "deck.pptx")
    return {"pptx": str(out_pptx), "changed": n, "issues": d.verify()}


def strip_effects(path) -> int:
    """No shadows or other effects anywhere: an empty effect list on every shape, and the style's effect reference set to
    none (the theme's default shape style carries a shadow that some viewers draw). Returns the shapes changed."""
    from pptx.oxml.ns import qn
    from lxml import etree
    d = Deck(path); n = 0
    def walk(shapes):
        nonlocal n
        for sh in shapes:
            el = sh._element
            sp = el.find(qn("p:spPr"))
            if sp is not None and sp.find(qn("a:effectLst")) is None and el.tag != qn("p:pic"):
                eff = etree.SubElement(sp, qn("a:effectLst"))
                for tag in ("a:scene3d", "a:sp3d", "a:extLst"):      # schema order: effectLst precedes these
                    t = sp.find(qn(tag))
                    if t is not None:
                        sp.remove(eff); t.addprevious(eff); break
                n += 1
            st = el.find(qn("p:style"))
            if st is not None:
                ref = st.find(qn("a:effectRef"))
                if ref is not None and ref.get("idx") not in (None, "0"):
                    ref.set("idx", "0")
            if sh.shape_type == 6:
                walk(sh.shapes)
    for sl in d.prs.slides:
        walk(sl.shapes)
    d.prs.save(str(d.path))
    _strip_theme_shadows(d.path)
    return n


def _strip_theme_shadows(path) -> None:
    """The default theme's effect styles carry an outer shadow that shapes inherit in some viewers: empty them."""
    import re as _re
    import shutil
    import zipfile
    tmp = Path(str(path) + ".tmp")
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for it in zin.infolist():
            data = zin.read(it.filename)
            if it.filename.startswith("ppt/theme/theme") and it.filename.endswith(".xml"):
                x = data.decode("utf-8")
                x = _re.sub(r"<a:effectStyle>.*?</a:effectStyle>", "<a:effectStyle><a:effectLst/></a:effectStyle>", x, flags=_re.S)
                data = x.encode("utf-8")
            zout.writestr(it, data)
    shutil.move(str(tmp), str(path))
