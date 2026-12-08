"""In-place deck editing through python-pptx: open an existing .pptx, find a slide or shape, change only that, verify, save.
This is the edit API a future "meshpool in PowerPoint" or "meshpool in Excel" add-in can call. It never rebuilds a deck
(audit M55): every slide a call does not name is left byte-for-byte as it was. A slide map (slide_map.json) sits next to a
deck so a later edit finds pages by number, title or shape text."""
from __future__ import annotations

import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor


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
                shapes.append({"id": sh.shape_id, "kind": kind, "text": (sh.text_frame.text[:60] if sh.has_text_frame else "")})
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
                        if old in r.text:
                            r.text = r.text.replace(old, new); k += 1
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
            except Exception:  # noqa: BLE001 - shapes without a solid fill
                pass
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
