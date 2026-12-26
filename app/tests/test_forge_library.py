"""The user's slide library (engines/forge/library.py, library_pick.py, meshpool_harness/slide_library.py): on by
default in the data folder, import of a folder or a .zip (deduplicated, counted), the planner drawing a slide from a
fitting layout and falling back when none fits, chart presets styling the deck's own numbers, library icons recoloured
to the theme, the checks on library slides, and nothing from the library in shape names, alt text or notes.

Every file here is synthetic and made in the test: no vendor template is read or committed."""
import io
import json
import re
import sys
import warnings
import zipfile
from pathlib import Path

import pytest
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from engines.forge import kb, kb_ingest  # noqa: E402
from engines.forge import library as LIB  # noqa: E402
from engines.forge import library_pick as LP  # noqa: E402
from engines.forge import render as R  # noqa: E402
from engines.forge import validate_pptx as VP  # noqa: E402

PN = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
SRC = {"text": "Company accounts 2021-2025"}
SECRET = ("Lorem", "Sample text", "Keywords", "Help:", "Acme process kit", "zz-steps", "zz-funnel", "Icons_Rocket")


# ------------------------------------------------------------------ synthetic library files
def _tb(sl, x, y, w, h, text, size=14, bold=False):
    tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tb.text_frame.word_wrap = True
    tb.text_frame.text = text
    r = tb.text_frame.paragraphs[0].runs[0]
    r.font.size, r.font.bold = Pt(size), bold
    r.font.color.rgb = RGBColor(0x11, 0x11, 0x11)     # not a gray: a layout in gray text loses to the native slide
    return tb


def _process_slide(prs, n=4, title="Acme process kit"):
    sl = prs.slides.add_slide(prs.slide_layouts[5])                 # title only
    sl.shapes.title.text = title
    w = 11.6 / n
    for i in range(n):
        x = 0.8 + i * w
        ch = sl.shapes.add_shape(MSO_SHAPE.CHEVRON, Inches(x), Inches(2.3), Inches(w - 0.1), Inches(1.0))
        ch.fill.solid()
        ch.fill.fore_color.rgb = RGBColor(0x1F, 0x4E, 0x79)
        ch.line.fill.background()
        _tb(sl, x + 0.2, 2.45, w - 0.6, 0.7, f"0{i + 1}.", 20, True)
        _tb(sl, x, 3.7, w - 0.3, 0.45, "Sample text", 14, True)
        _tb(sl, x, 4.25, w - 0.3, 2.3, "Lorem ipsum dolor sit amet, consectetur adipiscing elit sed do", 12)
    _tb(sl, 0.5, 7.0, 3, 0.3, "Keywords: process, steps", 8)
    _tb(sl, 9.6, -0.7, 3, 0.5, "Help: how to change this layout", 9)     # a help box above the slide
    return sl


def _funnel_slide(prs, n=3):
    sl = prs.slides.add_slide(prs.slide_layouts[5])
    sl.shapes.title.text = "Funnel I"
    for i in range(n):
        y = 2.0 + i * 1.5
        tr = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(3.0 + 0.5 * i), Inches(y), Inches(4.0 - 1.0 * i),
                                 Inches(1.2))
        tr.fill.solid()
        tr.fill.fore_color.rgb = RGBColor(0x2E, 0x86, 0xC1)
        tr.line.fill.background()
        _tb(sl, 0.6, y + 0.2, 2.1, 0.8, "Lorem ipsum dolor sit", 12, True)
        _tb(sl, 7.6, y + 0.1, 5.0, 1.0, "Lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod", 12)
    _tb(sl, 0.5, 7.0, 3, 0.3, "Keywords: funnels", 8)
    return sl


def _deck_bytes(build) -> bytes:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    build(prs)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _as_template(data: bytes) -> bytes:
    """The same package saved as a .potx (a template's main content type)."""
    zin = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for it in zin.infolist():
            b = zin.read(it.filename)
            if it.filename == "[Content_Types].xml":
                b = b.replace(b"presentationml.presentation.main+xml", b"presentationml.template.main+xml")
            z.writestr(it, b)
    return out.getvalue()


def _chart_deck(prs):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    cd = CategoryChartData()
    cd.categories = ["A", "B", "C"]
    cd.add_series("One", (1.5, 2.5, 3.5))
    cd.add_series("Two", (4.5, 5.5, 6.5))
    gf = sl.shapes.add_chart(XL_CHART_TYPE.COLUMN_STACKED, Inches(1), Inches(1), Inches(6), Inches(4), cd)
    plot = gf.chart.plots[0]
    plot.gap_width = 55
    for s, col in zip(plot.series, (MSO_THEME_COLOR.ACCENT_3, MSO_THEME_COLOR.ACCENT_6)):
        s.format.fill.solid()
        s.format.fill.fore_color.theme_color = col


ICON = ('<svg viewBox="0 0 96 96" xmlns="http://www.w3.org/2000/svg" id="Icons_Rocket_M"><style>.a{fill:%s}</style>'
        '<path class="a" fill="%s" d="M48 6 L70 40 L60 90 L36 90 L26 40 Z"/></svg>')


def _source(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "zz-steps kit.potx").write_bytes(_as_template(_deck_bytes(lambda p: (_process_slide(p),
                                                                                   _process_slide(p, 5)))))
    (folder / "zz-funnel.pptx").write_bytes(_deck_bytes(_funnel_slide))
    (folder / "charts.pptx").write_bytes(_deck_bytes(_chart_deck))
    ic = folder / "Symbols"
    ic.mkdir(exist_ok=True)
    (ic / "kit-image1.svg").write_text(ICON % ("#A1A1A1", "#A1A1A1"))
    (ic / "kit-image2.svg").write_text(ICON % ("#C00000", "#C00000"))          # the same drawing in red: one icon
    Image.new("RGB", (16, 16), "red").save(ic / "kit-image3.png")
    (folder / "charts.json").write_text(json.dumps([
        {"chart_type": "barChart", "grouping": "clustered", "bar_direction": "bar", "number_format": "0.0",
         "has_data_labels": True, "series": [{"values": [9, 8], "colors": ["schemeClr:accent2"]}]}]))
    (folder / "notes.txt").write_text("not a library file")
    return folder


@pytest.fixture(autouse=True)
def _no_builtin_library(monkeypatch):
    """These tests are about the user's own library: the built-in one is off here (test_forge_builtin_library.py
    tests the two together)."""
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", "off")
    monkeypatch.setenv("MH_PILLARS", "0")       # the native slide as before 0.0.41: these test the library mechanism


@pytest.fixture
def home_lib(tmp_path, monkeypatch):
    """The default location (the data folder) with the synthetic set imported, no thumbnails."""
    monkeypatch.delenv("MESHPOOL_KB", raising=False)
    monkeypatch.setenv("MH_LIBRARY_THUMBS", "0")
    src = _source(tmp_path / "src")
    res = LIB.import_path(src)
    return res, src


# ------------------------------------------------------------------ location and import
def test_default_location_off_until_it_has_items(tmp_path, monkeypatch):
    monkeypatch.delenv("MESHPOOL_KB", raising=False)
    from meshpool_harness import config as C
    assert kb.location() == C.home() / "slide-library"
    assert kb.available() is False and kb.search() == [] and LP.prefer([{"archetype": "funnel"}]) == \
        [{"archetype": "funnel"}]
    LIB.ensure()                                          # an empty library: Forge behaves as without one
    assert LIB.exists() and kb.available() is False and LIB.counts()["slides"] == 0
    monkeypatch.setenv("MESHPOOL_KB", str(tmp_path / "elsewhere"))
    assert kb.location() == tmp_path / "elsewhere" and not LIB.exists()


def test_import_folder_counts_and_dedupes(home_lib):
    res, src = home_lib
    ad = res["added"]
    assert ad["slides"] == 4                              # 2 slides of the template, the funnel, the chart slide
    assert ad["templates"] == 1 and ad["icons"] == 2      # svg (the red copy is the same drawing) and the png
    assert ad["charts"] == 2                              # the chart part and the charts file
    c = LIB.counts()
    assert c["on"] and c["slides"] == 4 and c["icons"] == 2 and c["icons_drawn"] == 1 and c["charts"] == 2
    assert c["templates"] == 1 and c["own"]
    again = LIB.import_path(src)                          # incremental: nothing new
    assert again["added"]["slides"] == again["added"]["icons"] == again["added"]["charts"] == 0
    assert again["skipped"] >= 6 and LIB.counts()["slides"] == c["slides"]
    from meshpool_harness import config as C
    assert (C.home() / "slide-library" / ".meshpool-library").is_file()


def test_import_zip_is_safe_and_cleans_up(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_KB", str(tmp_path / "lib"))
    monkeypatch.setenv("MH_LIBRARY_THUMBS", "0")
    src = _source(tmp_path / "src")
    zp = tmp_path / "set.zip"
    with zipfile.ZipFile(zp, "w") as z:
        for f in src.rglob("*"):
            if f.is_file():
                z.write(f, "kit/" + f.relative_to(src).as_posix())
        z.writestr("../escape.svg", ICON % ("#000", "#000"))
        z.writestr("__MACOSX/kit/._x.svg", "junk")
    res = LIB.import_path(zp)
    assert res["added"]["slides"] == 4 and res["added"]["icons"] == 2
    assert not (tmp_path / "escape.svg").exists()
    assert not (tmp_path / "lib" / ".staging").exists()
    with pytest.raises(ValueError):
        LIB.import_path(tmp_path / "missing")


def test_template_repaired_and_cut_slides_mended(tmp_path, monkeypatch):
    data = _as_template(_deck_bytes(lambda p: (_process_slide(p), _funnel_slide(p))))
    zin = zipfile.ZipFile(io.BytesIO(data))

    def without(*names):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for it in zin.infolist():
                if it.filename not in names:
                    z.writestr(it.filename, zin.read(it.filename))
        return out.getvalue()
    fixed = kb_ingest.repair_package(without("ppt/slides/slide2.xml"))     # a slide list entry with no slide
    assert len(Presentation(io.BytesIO(fixed)).slides) == 1 and kb_ingest.broken(fixed) == ""
    one = kb_ingest._one_slide(fixed, 0)
    assert len(Presentation(io.BytesIO(one)).slides) == 1
    cut = kb_ingest.repair_package(without("ppt/slides/slide2.xml", "ppt/slides/_rels/slide1.xml.rels"))
    assert "lost their links" in kb_ingest.broken(cut)
    assert kb_ingest.broken(kb_ingest.mend_slides(cut)[0]) == ""         # pointed at the deck's first layout
    monkeypatch.setenv("MESHPOOL_KB", str(tmp_path / "lib"))
    monkeypatch.setenv("MH_LIBRARY_THUMBS", "0")
    src = tmp_path / "src"
    src.mkdir()
    (src / "cut-slide01.pptx").write_bytes(without("ppt/slides/slide2.xml", "ppt/slides/_rels/slide1.xml.rels"))
    res = LIB.import_path(src)
    assert res["added"]["slides"] == 1 and res["errors"] == 0 and not res["not_used"]
    (src / "cut-slide01.pptx").write_bytes(without("ppt/slides/slide2.xml", "ppt/slides/_rels/slide1.xml.rels",
                                                   *[n for n in zin.namelist() if n.startswith("ppt/slideLayouts/")]))
    res = LIB.import_path(src)                             # no layout left to point at: skipped, with the reason
    assert res["not_used"] == [{"files": 1, "why": "the slides in them lost their links to their layout, pictures "
                                                    "and charts"}]


def test_keywords_line_and_help_boxes_are_stripped(home_lib):
    for it in kb.search(limit=50):
        prs = Presentation(str(kb.item_file(it["id"])))
        texts = [sh.text_frame.text for sh in prs.slides[0].shapes if sh.has_text_frame]
        assert not [t for t in texts if t.startswith(("Keywords", "Help:"))]
    assert any("process" in (x.get("subcategory") or "") for x in kb.search(limit=50))   # kept for the index


# ------------------------------------------------------------------ the planner
def _process(n=4, **kw):
    s = {"archetype": "grid", "layout": "full", "title": "Launch runs in four steps from pilot to scale",
         "parts": [{"type": "process", "steps": [{"title": f"Step {i + 1}", "text": f"Short point {i + 1}"}
                                                 for i in range(n)]}],
         "source": SRC, "notes": "The presenter reads this."}
    s.update(kw)
    return s


def _funnel(**kw):
    # not TAM, SAM and SOM: those are drawn as the native market sizing diagram (test_phase2_library_pick.py)
    s = {"archetype": "funnel", "title": "The serviceable market is a third of the total",
         "stages": [{"label": "Leads", "value": "$120B", "text": "All mid-size firms"},
                    {"label": "Qualified", "value": "$40B", "text": "Firms in our regions"},
                    {"label": "Won", "value": "$6B", "text": "Firms we can reach by 2028"}],
         "source": SRC}
    s.update(kw)
    return s


def test_planner_picks_a_fitting_layout_and_falls_back(home_lib, monkeypatch):
    out = LP.prefer([_process(4), _process(9), _funnel(), {"archetype": "argument_only", "title": "x"}])
    a, b, c, d = out
    assert a["archetype"] == "library" and a["item"].startswith("ing_") and a["fallback"]["archetype"] == "grid"
    texts = [v["text"].replace("**", "") for v in a["slots"].values()]   # a bold lead is marked **lead**
    for i in range(4):
        assert f"Step {i + 1}" in texts and f"Short point {i + 1}" in texts
    assert {"01.", "02.", "03.", "04."} <= set(texts)     # the layout's numbers are renumbered, not left as sample
    assert b["archetype"] == "grid"                       # 9 steps: too many for a page of 4 or 5, drawn as written
    assert c["archetype"] == "library" and c["item"] != a["item"]
    ftexts = " | ".join(v["text"] for v in c["slots"].values())
    assert "Leads" in ftexts and "$120B" in ftexts and "Firms we can reach by 2028" in ftexts
    assert d["archetype"] == "argument_only"
    monkeypatch.setenv("MH_LIBRARY_PICK", "0")
    assert LP.prefer([_process(4)])[0]["archetype"] == "grid"


def _render(tmp_path, slides, name="d.pptx"):
    out = str(tmp_path / name)
    res = R.render(slides, out, carry=False, density="balanced")
    return out, res


def _all_text(prs):
    names, alts, texts, notes = [], [], [], []
    for sl in prs.slides:
        for sh in sl.shapes:
            names.append(sh.name)
            alts.append(sh._element.find(f".//{PN}cNvPr").get("descr") or "")
            if sh.has_text_frame:
                texts.append(sh.text_frame.text)
        if sl.has_notes_slide:
            notes.append(sl.notes_slide.notes_text_frame.text)
    return names, alts, texts, notes


def test_library_slide_drawn_checked_and_nothing_leaks(home_lib, tmp_path):
    out, res = _render(tmp_path, [_process(4), _funnel(takeaway={"text": "Focus on the reachable $6B"},
                                                       bullets=[{"text": "Two regions hold most of it"}])])
    prs = Presentation(out)
    arch = [sl._element.find(f"{PN}cSld").get("name") for sl in prs.slides]
    assert all("arch:library" in a for a in arch), arch
    names, alts, texts, notes = _all_text(prs)
    assert any(n.startswith("ov_Lib") for n in names)
    joined = " ".join(names + alts + texts + notes)
    for bad in SECRET + tuple(x["id"] for x in kb.search(limit=50)):
        assert bad not in joined, bad
    assert "Step 3" in joined and "$40B" in joined
    xml = "".join(zipfile.ZipFile(out).read(n).decode("utf8", "ignore") for n in zipfile.ZipFile(out).namelist()
                  if n.startswith("ppt/slides/") and n.endswith(".xml"))
    assert "ing_" not in xml and "zz_steps" not in xml and "zz-steps" not in xml
    v = VP.validate(out, VP.load_rules(), render=False, density="balanced")
    for rule in ("P6", "P8", "P9", "P17"):
        assert v["rules"][rule] == "pass", (rule, [f for f in v["failures"] if f["rule"] == rule])


def test_library_off_draws_the_slide_as_written(tmp_path, monkeypatch):
    monkeypatch.delenv("MESHPOOL_KB", raising=False)
    out, _ = _render(tmp_path, [_process(4)])
    sl = Presentation(out).slides[0]
    assert "arch:grid" in sl._element.find(f"{PN}cSld").get("name")
    assert not [s for s in sl.shapes if s.name.startswith("ov_Lib")]


# ------------------------------------------------------------------ chart presets
def _chart_slide(vals_a, vals_b):
    return {"archetype": "column_trend", "title": "Revenue doubled from 2021 to 2025 on both lines",
            "chart": {"kind": "stacked_column", "categories": ["2021", "2022", "2023", "2024", "2025"],
                      "series": [{"name": "Core", "values": vals_a}, {"name": "New", "values": vals_b}],
                      "unit": "", "prov": ["F1"]},
            "takeaway": {"text": "Both lines grew"}, "bullets": [{"text": "New products grew fastest"}],
            "source": SRC}


def test_chart_preset_styles_the_decks_own_numbers(home_lib, tmp_path):
    a, b = [40, 46, 52, 60, 70], [10, 14, 20, 28, 40]
    slide = _chart_slide(a, b)
    slide["chart"]["unit"] = "$m"                         # a growth rate is drawn over a known amount only
    out, _ = _render(tmp_path, [slide])
    z = zipfile.ZipFile(out)
    cx = next(z.read(n).decode() for n in z.namelist() if re.match(r"ppt/charts/chart\d+\.xml$", n))
    vals = [float(v) for v in re.findall(r"<c:v>([-\d.]+)</c:v>", cx)]
    for v in a + b:
        assert float(v) in vals
    for sample in (1.5, 2.5, 3.5, 4.5, 5.5, 6.5):         # the library's sample numbers never come along
        assert sample not in vals
    ser = re.findall(r"<c:ser>.*?</c:ser>", cx, re.S)
    fills = [re.search(r'<c:spPr><a:solidFill><a:schemeClr val="(\w+)"', s_).group(1) for s_ in ser]
    assert fills == ["accent3", "accent6"]                # the preset's colours, as theme slots
    assert '<c:gapWidth val="55"/>' in cx and '<c:overlap val="100"/>' in cx
    sl = Presentation(out).slides[0]
    totals = [sh.text_frame.text for sh in sorted(sl.shapes, key=lambda x: x.left) if sh.name.startswith("ov_StackTotal")]
    assert totals == ["50", "60", "72", "88", "110"]      # each stack's total over it (chartforms grammar)
    cagr = [sh.text_frame.text for sh in sl.shapes if sh.name == "ov_CagrLabel"]
    assert len(cagr) == 1 and ("21.8%" in cagr[0] or "22%" in cagr[0]), cagr      # CAGR of the totals


def test_chart_without_library_keeps_engine_colours(tmp_path, monkeypatch):
    monkeypatch.delenv("MESHPOOL_KB", raising=False)
    out, _ = _render(tmp_path, [_chart_slide([4, 5, 6, 7, 8], [1, 2, 3, 4, 5])])
    z = zipfile.ZipFile(out)
    cx = next(z.read(n).decode() for n in z.namelist() if re.match(r"ppt/charts/chart\d+\.xml$", n))
    assert "accent3" not in cx and "accent6" not in cx


# ------------------------------------------------------------------ icons
def test_library_icon_placed_recoloured_and_falls_back(home_lib, tmp_path):
    prs = Presentation(R.default_template())
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    shp = R.draw_icon(sl, "rocket", 1, 1, 0.6, MSO_THEME_COLOR.ACCENT_1, "launch")
    el = etree.tostring(shp._element).decode()
    assert shp._element.find(f".//{PN}cNvPr").get("descr") == "icon:library:launch"
    assert "custGeom" in el and 'schemeClr val="accent1"' in el and "srgbClr" not in el and "blip" not in el
    other = R.draw_icon(sl, "calendar", 2, 1, 0.6, MSO_THEME_COLOR.ACCENT_1, "date")
    assert other._element.find(f".//{PN}cNvPr").get("descr").startswith("icon:lucide:")
    R.ICON_SET["name"] = "phosphor"                       # a deck that chose a set keeps it
    try:
        ph = R.draw_icon(sl, "rocket", 3, 1, 0.6, MSO_THEME_COLOR.ACCENT_1, "launch")
        assert ph._element.find(f".//{PN}cNvPr").get("descr").startswith("icon:phosphor:")
    finally:
        R.ICON_SET["name"] = None
    rules = VP.load_rules()
    assert "library" in rules["pptx"]["icons"]["allowed_sets"]


# ------------------------------------------------------------------ the app and the command line
def test_settings_api_add_view_remove(tmp_path, monkeypatch):
    monkeypatch.delenv("MESHPOOL_KB", raising=False)
    monkeypatch.setenv("MH_LIBRARY_THUMBS", "0")
    from meshpool_harness import slide_library as SLB
    src = _source(tmp_path / "src")
    with pytest.raises(ValueError):
        SLB.api_action({"action": "add", "path": str(tmp_path / "nope")})
    with pytest.raises(ValueError):
        SLB.api_action({"action": "add", "path": ""})
    v = SLB.api_action({"action": "add", "path": str(src)})
    assert v["job"]["state"] in ("running", "done")
    SLB.wait(60)
    v = SLB.api_view()
    assert v["job"]["state"] == "done" and v["library"]["slides"] == 4 and v["library"]["icons"] == 2
    assert v["job"]["result"]["added"]["charts"] == 2
    v = SLB.api_action({"action": "remove"})
    assert not v["library"]["exists"] and not kb.available()
    monkeypatch.setenv("MESHPOOL_KB", str(ROOT / "engines" / "lib-test"))   # never inside the app
    with pytest.raises(ValueError):
        SLB.api_action({"action": "add", "path": str(src)})
    assert not (ROOT / "engines" / "lib-test").exists()


def test_remove_refuses_a_folder_meshpool_did_not_make(tmp_path, monkeypatch):
    monkeypatch.delenv("MESHPOOL_KB", raising=False)
    kb.create(kb.location())                              # a folder without the marker
    r = LIB.remove()
    assert not r["removed"] and kb.location().exists()


def test_cli_library_add_and_status(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("MESHPOOL_KB", raising=False)
    monkeypatch.setenv("MH_LIBRARY_THUMBS", "0")
    from meshpool_harness import cli
    src = _source(tmp_path / "src")
    assert cli.main(["library", "add", str(src)]) == 0
    out = capsys.readouterr().out
    assert "Added 4 slides, 2 icons and 2 chart styles" in out and "from 1 templates and 2 presentations" in out
    assert cli.main(["library"]) == 0 and "chart styles" in capsys.readouterr().out


# ------------------------------------------------------------------ the agent's index (READ-ME-FIRST)
def test_readme_written_on_import_from_what_is_there(home_lib, tmp_path):
    from meshpool_harness import config as C
    lib = C.home() / "slide-library"
    more = tmp_path / "more"
    more.mkdir()
    data = _as_template(_deck_bytes(lambda p: (_process_slide(p),)))
    zin = zipfile.ZipFile(io.BytesIO(data))
    with zipfile.ZipFile(more / "cut-slide.pptx", "w") as z:          # a slide that lost its links
        for it in zin.infolist():
            if it.filename != "ppt/slides/_rels/slide1.xml.rels" and not it.filename.startswith("ppt/slideLayouts/"):
                z.writestr(it.filename, zin.read(it.filename))        # and no layout to point it at again
    (more / "catalogue.json").write_text(json.dumps({"templates": []}))  # not a charts file
    LIB.import_path(more)
    p = lib / "00-READ-ME-FIRST.md"
    t = p.read_text()
    assert len(t.encode()) < 4096
    for part in ("READ ME FIRST", "## What is here", "## Read these first", "## How to use each kind",
                 "## Review before you hand it over", "## Limits", "`slide_layouts`", "`make_deck`", "`check_deck",
                 "`find_icon`", "Look at the rendered slide", "takeaway", "overlapping", "traces to a source",
                 "alt text", "style rules", "never client data", "stay on this computer"):
        assert part in t, part
    assert "| Slide layouts | 4 |" in t and "processes 2" in t and "funnels and pyramids 1" in t
    assert "| Templates | 1 |" in t and "| Chart styles | 2 |" in t and "stacked column 1" in t and "bar 1" in t
    assert "rocket" in t
    assert "lost their links" in t and "not a list of chart descriptions" in t
    # never written into the repo or the app; the one there is the built-in library's own, shipped read-only
    assert [p for p in ROOT.rglob("00-READ-ME-FIRST.md") if kb.BUILTIN_DIR not in p.parents] == []


def test_planner_and_office_tools_load_the_index(home_lib, monkeypatch):
    from engines.forge import build as B
    from engines.forge import tools as FT
    from meshpool_harness.agent import office_mcp_server as OM
    note = LIB.agent_note()
    assert note.startswith("The user's slide library is in use: 4 slide layouts") and len(note) < 1200
    assert note in B.layout_catalogue()
    assert note in FT.slide_layouts("Revenue grew in four steps")[0]
    tl = OM.tools()
    assert note in tl["make_deck"].description and note in tl["add_slides"].description
    monkeypatch.setenv("MESHPOOL_KB", "/nonexistent-library")             # no library: nothing is added
    assert LIB.agent_note() == "" and "slide library" not in B.layout_catalogue()
    assert "slide library is in use" not in OM.tools()["make_deck"].description
