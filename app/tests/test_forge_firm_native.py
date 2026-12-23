"""A firm's master by default: meshpool's own layouts drawn on the firm's master (every exhibit kept), not only its
placeholders filled. MH_FIRM_TEMPLATE_MODE=strict keeps the placeholder-only path."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

from lxml import etree
from pptx import Presentation

from engines.forge import brand as B
from engines.forge import render as R

APP = Path(__file__).resolve().parents[1]
TEMPLATE = APP.parent / "testkit" / "masters" / "hrc_master.pptx"
EMU = 914400.0
SRC = {"text": "Harbor Ridge Capital finance, Q3 2026"}

PLAN = [
    {"archetype": "exhibit_argument", "title": "Legacy lost money while the core units grew, so the legacy book should be run off",
     "title_right": "The core earns $245.8m",
     "exhibit": {"title": "Segment profit", "unit": "$m, 2026"},
     "chart": {"kind": "column", "categories": ["Retail", "Corporate", "Markets", "Legacy"],
               "series": [{"name": "2026", "values": [120.5, 85.2, 40.1, -22.4]}], "unit": "$m"},
     "blocks": [{"label": "Core grows", "text": "Retail and corporate drive the gain"},
                {"label": "Legacy drags", "text": "Legacy lost **$22.4m**, so running it off lifts profit"}],
     "source": SRC},
    {"archetype": "line_trend", "title": "Deposits overtook wholesale funding, which cuts funding risk",
     "chart": {"kind": "line", "categories": [f"M{i}" for i in range(1, 14)],
               "series": [{"name": "Deposits", "values": [30 + i for i in range(13)]},
                          {"name": "Wholesale", "values": [41 - i for i in range(13)]}], "unit": "$bn"},
     "takeaway": {"text": "Deposits now fund most of the book, so funding costs fall"},
     "source": SRC},
]


def _kw(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir(exist_ok=True)
    prof = B.learn([str(TEMPLATE)], folder=str(tmp_path / "brand"))
    return B.render_kwargs(B.clean(prof))


def test_native_is_the_default_and_strict_stays_available(monkeypatch):
    monkeypatch.delenv("MH_FIRM_TEMPLATE_MODE", raising=False)
    assert R.firm_mode() == "native"
    monkeypatch.setenv("MH_FIRM_TEMPLATE_MODE", "strict")
    assert R.firm_mode() == "strict"


def test_strict_mode_still_fills_placeholders_only(tmp_path, monkeypatch):
    kw = _kw(tmp_path, monkeypatch)
    monkeypatch.setenv("MH_FIRM_TEMPLATE_MODE", "strict")
    called = {}
    import engines.forge.strict as S

    def fake(slides, out, template, rules, **k):
        called["template"] = template
        Presentation(template).save(out)
        return {"slides": 0, "errors": [], "remarks": []}
    monkeypatch.setattr(S, "render_strict", fake)
    R.render(PLAN, str(tmp_path / "s.pptx"), fix_labels=False, **kw)
    assert called.get("template") == kw["template"]


def test_the_firm_master_keeps_every_exhibit_and_its_own_marks(tmp_path, monkeypatch):
    kw = _kw(tmp_path, monkeypatch)
    monkeypatch.delenv("MH_FIRM_TEMPLATE_MODE", raising=False)
    marks = R.master_marks(kw["template"])
    assert marks["confidential"] and marks["logo"]
    out = tmp_path / "native.pptx"
    res = R.render(PLAN, str(out), fix_labels=False, **kw)
    assert res["slides"] == 2
    prs = Presentation(str(out))
    assert len(prs.slide_masters) == 2                                   # drawn on the firm's own master
    for sl in prs.slides:
        names = [sh.name for sh in sl.shapes]
        assert any(sh.has_chart for sh in sl.shapes)                    # the exhibit is on the page, not in the notes
        empty = [ph for ph in sl.placeholders if ph._element.tag.endswith("}sp") and ph.has_text_frame
                 and not ph.text_frame.text.strip()]
        assert not empty, names                                         # no "Click to add text" boxes
        text = " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
        assert not re.search(r"(?i)confidential", text)                 # the master prints its own tag, once
    panel = next(sh for sh in prs.slides[0].shapes if sh.name == "ov_ArgumentPanel")
    line = next(sh for sh in prs.slides[0].slide_layout.slide_master.shapes if sh.name == "HRC_Hairline")
    assert abs((panel.left + panel.width) - (line.left + line.width)) / EMU <= 0.01     # on the firm's own margin, with its rules
    # the firm's brick-red accent5 is not used for peers and rules. The file keeps the firm's own theme,
    # so what counts is the colour that every accent on the pages and in the charts comes out as
    with zipfile.ZipFile(out) as z:
        a = "http://schemas.openxmlformats.org/drawingml/2006/main"
        th = etree.fromstring(z.read("ppt/theme/theme1.xml"))
        red = th.find(f".//{{{a}}}clrScheme/{{{a}}}accent5/{{{a}}}srgbClr").get("val").upper()
        assert B.chroma(red) > 0.12
        drawn = [z.read(n).decode() for n in z.namelist() if re.fullmatch(r"ppt/(?:slides/slide|charts/chart)[^/]*\.xml", n)]
    assert len(drawn) >= 4 and not [x for x in drawn if 'schemeClr val="accent5"' in x or red in x.upper()]


def test_context_roles_leave_neutral_themes_alone():
    assert B.context_roles({"accent5": "BFBFBF", "accent6": "595959", "dk1": "000000"}) == {}
    got = B.context_roles({"accent1": "0E7C86", "accent5": "B03A2E", "accent6": "E8A33D", "dk1": "1B1F2A"})
    assert B.chroma(got["accent5"]) <= 0.12 and B.contrast(got["accent6"], "FFFFFF") >= 4.5


def test_several_lines_carry_their_end_value_beside_the_end(tmp_path):
    out = tmp_path / "l.pptx"
    R.render([PLAN[1]], str(out), fix_labels=False)
    ch = next(sh for sh in Presentation(str(out)).slides[0].shapes if sh.has_chart).chart
    c = "http://schemas.openxmlformats.org/drawingml/2006/chart"
    for s in ch.plots[0].series:
        dl = s._element.findall(f".//{{{c}}}dLbl")
        assert len(dl) == 1                                             # the end value only
        assert dl[0].find(f"{{{c}}}idx").get("val") == "12"
        assert dl[0].find(f"{{{c}}}dLblPos").get("val") == "r"


def test_the_validator_accepts_both_grids_on_a_firm_master():
    from engines.forge import validate_pptx as V
    rules = {"layout": {"margin_in": 0.5, "grid_columns": 12, "gutter_in": 0.2}}
    m = {"slide_size_in": (13.333, 7.5), "_template_body": (0.5, 12.833)}
    edges, (lo, hi) = V._grid(m, rules)
    assert (lo, hi) == (0.5, 12.833)                                   # the firm's body stays the content area
    assert any(abs(e - R.LEFT) < 1e-6 for e in edges) and any(abs(e - R.RIGHT) < 1e-6 for e in edges)
    own, _ = V._grid({"slide_size_in": (13.333, 7.5)}, rules)          # without a template: one grid only
    assert not any(abs(e - R.LEFT) < 1e-6 for e in own) or R.LEFT == 0.5
