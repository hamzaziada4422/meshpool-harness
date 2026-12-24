"""Faults seen by building decks through make_deck and looking at every slide: pages lost, typed page numbers, the engine's
own files named as a source, titles cut to a fragment."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("pptx")

from engines.forge import render as R                                     # noqa: E402


def _deck(tmp_path, *slides):
    out = tmp_path / "d.pptx"
    cover = {"archetype": "cover", "title": "Team day", "date": "December 2026"}
    R.render([cover, *slides], str(out), carry=False)
    return out


SHORT = {"archetype": "grid", "layout": "full", "title": "We shipped",
         "parts": [{"type": "stats", "items": [{"value": "12", "label": "releases"}]}]}
CARDS = {"archetype": "grid", "layout": "halves", "title": "Two things matter next year",
         "parts": [{"type": "text", "heading": "Speed", "bullets": ["Ship weekly"]},
                   {"type": "text", "heading": "Care", "bullets": ["Fix bugs first"]}]}


# ---- pages with few words

def test_a_page_with_few_words_is_not_an_empty_page(tmp_path):
    """"We shipped: 12 releases" and a two-card page were deleted from the finished deck for having under twelve words."""
    from engines.forge import codedeck as C
    empty = {"archetype": "agenda", "title": "Nothing here", "sections": []}
    out = _deck(tmp_path, SHORT, CARDS, empty, SHORT)
    assert C.bare_pages(out) == [4]


# ---- page numbers

def test_page_numbers_are_live_fields_and_right_after_a_page_goes(tmp_path):
    from pptx import Presentation
    from engines.forge.merge import renumber
    out = _deck(tmp_path, SHORT, CARDS, SHORT)
    prs = Presentation(str(out))
    boxes = [next(sh for sh in s.shapes if sh.name == "Firm") for s in list(prs.slides)[1:]]
    assert [b.text_frame.text.split()[-1] for b in boxes] == ["2", "3", "4"]
    assert all('type="slidenum"' in b._element.xml for b in boxes)
    ids = prs.slides._sldIdLst
    prs.part.drop_rel(list(ids)[1].rId)
    ids.remove(list(ids)[1])
    renumber(prs)
    assert [next(sh for sh in s.shapes if sh.name == "Firm").text_frame.text.split()[-1]
            for s in list(prs.slides)[1:]] == ["2", "3"]


# ---- sources

def test_the_engines_own_log_files_are_never_a_source(tmp_path):
    """A slide's source line read "Source: .engine-stderr.txt, .engine-stdout.txt, notes.md"."""
    from engines.forge.engine import _inputs
    for n in (".engine-stderr.txt", ".engine-stdout.txt", "notes.md"):
        (tmp_path / n).write_text("x")
    assert [Path(f).name for f in _inputs(str(tmp_path), None)] == ["notes.md"]


# ---- titles

W = R.RIGHT - R.LEFT


@pytest.mark.parametrize("t", [
    "Four dated steps settle the contract, the fuel hedge and the Lyon recovery before the half year",
    "The South is the only region below plan, and the gap comes from one depot in Lyon",
    "Lower linehaul cost did more for profit than volume did, and it is the part that will repeat",
    "From sites to wins | Of 6,770 open sites, about 900 can be won with two bid teams"])
def test_a_title_that_fits_two_lines_is_never_cut(t):
    """They were drawn as "Four dated steps settle the contract" and "Of 6,770 open sites"."""
    assert R._short_title(t, W) == ""


def test_a_cut_title_is_a_sentence_and_never_part_of_a_list():
    tail = " in every one of the nine countries that the programme office has measured since the start of the year"
    assert R._short_title("Site wins | Of 6,770 open sites, about 900 can be won with two bid teams" + tail, W) == ""
    assert R._short_title("Four dated steps settle the contract, the fuel hedge and the Lyon recovery" + tail, W) == ""
    assert R._short_title("Demand | Orders outside agreed terms sit in three regions, which helps because few local "
                          "decisions would close most of the gap" + tail, W) == \
        "Demand | Orders outside agreed terms sit in three regions"


# ---- the company template's cover and closing

def test_a_template_cover_keeps_its_layout_and_a_sample_page_is_no_closing_page(tmp_path):
    """The cover was cloned onto the blank layout, so it lost its colour field, place and size; the engine's own cover
    stayed behind it; and the template's sample content page became a "Thank you" nobody asked for."""
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import template_ends as TE
    t = Presentation()
    t.slide_width, t.slide_height = Inches(13.333), Inches(7.5)
    for i, words in ((0, "Presentation title"), (1, "Slide title")):
        s = t.slides.add_slide(t.slide_layouts[i])
        s.shapes.title.text, s.placeholders[1].text = words, "Sample text"
    t.save(str(tmp_path / "t.pptx"))
    R.render([{"archetype": "cover", "title": "Autumn review", "subtitle": "For store managers"}, SHORT],
             str(tmp_path / "d.pptx"), template=str(tmp_path / "t.pptx"), carry=False)
    assert TE.apply(tmp_path / "d.pptx", tmp_path / "t.pptx", "Autumn review") == {"cover": True, "closing": False}
    names = zipfile.ZipFile(tmp_path / "d.pptx").namelist()
    assert len(names) == len(set(names))
    slides = list(Presentation(str(tmp_path / "d.pptx")).slides)
    assert [s.shapes.title.text for s in slides] == ["Autumn review", "We shipped"]
    assert slides[0].slide_layout.name == "Title Slide" and slides[0].placeholders[1].text == "For store managers"


# ---- slides planned and never drawn

def test_dividers_nobody_asked_for_never_replace_planned_slides(tmp_path, monkeypatch):
    """A 27-slide strategy lost its cash, risk and milestone pages to four section dividers. The storyline is told to
    leave the dividers room, and a plan that fills the count keeps every slide."""
    from engines.forge import build as B, chrome as CH
    from test_slides_resume import _Client
    told = []

    class Stop(BaseException):
        pass

    class C(_Client):
        def chat(self, *, model, messages, **kw):
            if "engagement manager" in messages[0]["content"]:
                told.append(messages[0]["content"])
                raise Stop
            return super().chat(model=model, messages=messages, **kw)
    monkeypatch.setattr(B, "MODEL", "main")
    monkeypatch.setattr(B, "STORY_MODEL", "main")
    with pytest.raises(Stop):
        B.build("A strategy deck for the board.", str(tmp_path), 20, client=C(), task_id="t")
    assert "Exactly 15 slides" in told[0] and "exactly 4 sections" in told[0]      # 20, less an agenda and 4 dividers
    assert CH.dividers_asked("with section dividers") and not CH.dividers_asked("A strategy deck")


# ---- line chart labels

def _line_labels(tmp_path, cats, series):
    from pptx import Presentation
    R.render([{"archetype": "cover", "title": "T"}, {
        "archetype": "line_trend", "title": "Sales rose in every region this year",
        "chart": {"kind": "line", "categories": cats, "unit": "$", "series": [{"name": n, "values": v} for n, v in series]}}],
        str(tmp_path / "l.pptx"), carry=False)
    ch = next(sh for sh in Presentation(str(tmp_path / "l.pptx")).slides[1].shapes if sh.has_chart).chart
    out = []
    for s in ch.plots[0].series:
        x = s._element.find(R.qn("c:dLbls"))
        val = lambda e, t: e.find(R.qn("c:" + t)) is not None and e.find(R.qn("c:" + t)).get("val") == "1"   # noqa: E731
        own = {int(d.find(R.qn("c:idx")).get("val")): val(d, "showVal") and not val(d, "delete") for d in x.findall(R.qn("c:dLbl"))}
        out.append(sum(own.get(j, val(x, "showVal")) for j in range(len(cats))))
    return out


def test_close_lines_carry_their_latest_value_only(tmp_path):
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    regions = [("North", [29268, 33924, 33666, 36324, 37032, 37734, 42243, 42804, 42363, 48405, 48552, 50229]),
               ("South", [24388, 25956, 25983, 27600, 27186, 28704, 32853, 32091, 33693, 36078, 37428, 39384]),
               ("East", [18384, 21024, 20307, 22125, 21663, 22215, 25089, 27318, 26049, 26616, 29190, 29226]),
               ("West", [25736, 26703, 28785, 30111, 32637, 36378, 36489, 37860, 37530, 39963, 41787, 39504])]
    assert all(n <= 1 for n in _line_labels(tmp_path, months, regions))           # 48 values overprinted each other
    clear = [("Services", [24.1, 25, 27.8, 29.9, 31.2]), ("Equipment", [13.4, 13.6, 13.2, 13, 12.7])]
    assert _line_labels(tmp_path, ["FY22", "FY23", "FY24", "FY25", "FY26"], clear) == [5, 5]


def test_two_lines_never_put_their_labels_on_each_other(tmp_path):
    """2022: the upper line's value under it and the lower line's over it were printed on the same spot."""
    from pptx import Presentation
    R.render([{"archetype": "cover", "title": "T"}, {
        "archetype": "line_trend", "title": "Service outgrows new lifts", "chart": {
            "kind": "line", "categories": ["2022", "2024", "2026", "2028", "2030"], "unit": "B",
            "series": [{"name": "Service", "values": [40, 43, 48, 54, 61]}, {"name": "New", "values": [44, 43, 44, 45, 46]}]}}],
        str(tmp_path / "l.pptx"), carry=False)
    ch = next(sh for sh in Presentation(str(tmp_path / "l.pptx")).slides[1].shapes if sh.has_chart).chart
    where = [{int(d.find(R.qn("c:idx")).get("val")): d.find(R.qn("c:dLblPos")).get("val")
              for d in s._element.findall(R.qn("c:dLbls") + "/" + R.qn("c:dLbl"))}.get(0) for s in ch.plots[0].series]
    assert where == ["b", "t"]


# ---- library layouts

def test_two_next_steps_are_never_put_in_a_picture_with_five_parts(monkeypatch):
    from engines.forge import library_pick as L
    asked = []
    monkeypatch.setattr(L.kb, "search", lambda **k: asked.append(k) or [])
    monkeypatch.setattr(L, "on", lambda: True)
    s = {"archetype": "closing", "title": "Lunch at one", "steps": [{"action": "Pick a table"}, {"action": "Meet someone new"}]}
    assert L._choose_index(s) is None and not asked             # not even looked for: drawn as two plain rows
    L._choose_index(dict(s, steps=s["steps"] + [{"action": "Sit down"}]))
    assert asked


def test_a_points_text_stays_beside_its_name():
    """Four points in an eight-part wheel: the names stood right of it, their texts left of it."""
    from engines.forge import library_pick as L
    def col(ks, x):
        return {"orient": "col", "members": [{"k": k, "x": x, "y": 10 * i, "w": 20, "h": 9, "num": False, "size": 14,
                                              "filled": False} for i, k in enumerate(ks)]}
    st = {"W": 100, "H": 40, "slots": [], "series": [col((1, 2, 3, 4), 80), col((5, 6, 7, 8), 0)],
          "bbox": (0, 0, 100, 40), "inked": [], "pictures": 0}
    units = [{"head": "Name", "value": "", "body": "Its text", "prov": None, "icon": None}] * 4
    assert L.fit("x", units, (0, 0, 10, 4), st=st) is None and "across the drawing" in L.WHY["x"]


def test_a_library_shape_beside_a_chart_shows_its_figures_large(monkeypatch):
    """The pitch deck's three figures were put in a drawing made for pictures, small, next to blank white boxes: the rule
    for a whole slide's figures (the largest text on the block) did not hold for a part of one."""
    from engines.forge import library_pick as L
    part = {"type": "stats", "items": [{"value": "$520", "label": "hardware"}, {"value": "$580", "label": "gross profit"}]}
    fit = {"slots": {"1": {"text": "$520"}}, "unused": 0, "loose": 0, "even": [], "nums": [], "value_big": True}
    monkeypatch.setattr(L, "on", lambda: True)
    monkeypatch.setattr(L, "_ours_only", lambda: False)         # a client's library: ours is not used for figures (0.0.53)
    monkeypatch.setattr("engines.forge.library_index.on", lambda: False)    # an index another test built is not asked
    monkeypatch.setattr(L.kb, "search", lambda **k: [{"id": "x", "title": "key figures kpi numbers", "category": "kpi"}])
    monkeypatch.setattr(L, "_part_registry", lambda *a: None)
    monkeypatch.setattr(L, "_off_part", lambda *a: False)
    monkeypatch.setattr(L, "fit", lambda *a, **k: dict(fit, value_pt=30))
    assert L.pick_part(part, (0.6, 1.6, 3.4, 5.1), {})[0] == "x"
    monkeypatch.setattr(L, "fit", lambda *a, **k: dict(fit, value_pt=12))
    assert L.pick_part(part, (0.6, 1.6, 3.4, 5.1), {}) is None


# ---- entries with no words

def test_entries_with_no_words_are_not_drawn():
    """Odd input: "" and "   " came out as a dot, a number and a table row with nothing in them."""
    s = R.normalize({"archetype": "table_focus", "title": "T", "bullets": ["", {"text": " "}, "Real point"],
                     "table": {"columns": ["Item", "Value"], "rows": [["A", 0], ["", ""], ["B", 3]], "highlight_rows": [2]},
                     "parts": [{"type": "text", "bullets": ["", "One"]},
                               {"type": "process", "steps": [{"title": "", "text": "", "icon": "flag"}, {"title": "Go"}]}]})
    assert [b["text"] for b in s["bullets"]] == ["Real point"]
    assert [r[0] for r in s["table"]["rows"]] == ["A", "B"] and s["table"]["highlight_rows"] == [1]
    assert s["parts"][0]["bullets"] == ["One"] and [x["title"] for x in s["parts"][1]["steps"]] == ["Go"]
    steps = R.normalize({"archetype": "closing", "title": "N", "steps": [{"action": "", "detail": "Call them"}]})["steps"]
    assert steps[0]["action"] == "Call them" and not steps[0]["detail"]


def test_a_marked_phrase_is_as_bold_as_the_line_it_is_in():
    """**Three installers** without a field sales team: the phrase that matters was the only light part of the line."""
    from pptx import Presentation
    sl = Presentation()
    p = sl.slides.add_slide(sl.slide_layouts[6]).shapes.add_textbox(0, 0, 9, 9).text_frame.paragraphs[0]
    R._rich(p, "**Three installers** without a sales team", 14, bold=True)
    assert [bool(r.font.bold) for r in p.runs] == [True, True]
    q = sl.slides[0].shapes.add_textbox(0, 0, 9, 9).text_frame.paragraphs[0]
    R._rich(q, "**Three installers** without a sales team", 14)
    assert not any(r.font.bold for r in q.runs)              # in body text the accent colour is enough


# ---- matrix, benchmark and next steps

def _slide(tmp_path, spec):
    from pptx import Presentation
    R.render([{"archetype": "cover", "title": "T"}, spec], str(tmp_path / "x.pptx"), carry=False)
    return Presentation(str(tmp_path / "x.pptx")).slides[1].shapes


def _apart(a, b):
    return a.left >= b.left + b.width or b.left >= a.left + a.width or a.top >= b.top + b.height or b.top >= a.top + a.height


def test_a_matrix_axis_word_is_clear_of_the_arrow(tmp_path):
    sh = {x.name: x for x in _slide(tmp_path, {"archetype": "grid", "layout": "full", "title": "Only one is quick", "parts": [
        {"type": "matrix2x2", "x_axis": "Speed", "y_axis": "Ease", "quadrants": [{"title": t} for t in "ABCD"]}]})}
    heads = [v for k, v in sh.items() if k.startswith("ov_Head_")]
    x_high = next(v for k, v in sh.items() if k.startswith("ov_MxXHigh"))
    y_high = next(v for k, v in sh.items() if k.startswith("ov_MxYHigh"))
    assert len(heads) == 2 and all(_apart(h, x_high) for h in heads)
    assert all(_apart(h, y_high) for h in heads)


def test_a_benchmark_without_medians_has_no_median_row(tmp_path):
    spec = {"archetype": "benchmark", "title": "Leaders earn on use", "benchmark": {"companies": ["A", "B", "C"], "panels": [
        {"title": "Use (%)", "values": [11, 19, 14], "unit": "%"}]}}
    names = [x.text_frame.text for x in _slide(tmp_path, spec) if x.name.startswith("ov_BenchName")]
    assert names == ["A", "B", "C"]
    spec["benchmark"]["panels"][0]["median"] = 14
    assert [x.text_frame.text for x in _slide(tmp_path, spec) if x.name.startswith("ov_BenchName")][-1] == "Median"


# ---- the user's own pictures

def _photo(path, size, turn=1):
    from PIL import Image
    im = Image.new("RGB", size, (90, 120, 160))
    ex = im.getexif()
    ex[274] = turn
    im.save(path, exif=ex)


def _photo_slide(tmp_path, name, layout="halves"):
    from engines.forge import parts as P
    P.use_pictures(tmp_path)
    words = {"type": "text", "heading": "What guests get", "bullets": ["40 cabins", "A lake"]}
    return _slide(tmp_path, {"archetype": "grid", "layout": layout, "title": "The valley site suits families",
                             "parts": [{"type": "image", "path": name, "alt": "The valley at noon"}, words]})


def test_an_attached_photo_is_shown_beside_its_words(tmp_path):
    """The photo's file name was printed as a heading and the photo was not in the deck."""
    _photo(tmp_path / "valley.jpg", (1800, 900))
    sh = _photo_slide(tmp_path, "valley.jpg")
    pic = next(x for x in sh if x.shape_type == 13)
    assert not any("valley.jpg" in x.text_frame.text for x in sh if x.has_text_frame)
    assert pic._element.nvPicPr.cNvPr.get("descr") == "The valley at noon"
    shown = 1800 * (1 - pic.crop_left - pic.crop_right) / (900 * (1 - pic.crop_top - pic.crop_bottom))
    assert abs(shown - pic.width / pic.height) < 0.02                # cropped, never squeezed
    assert pic.crop_left + pic.crop_right <= 0.41 and pic.height > 3.5 * 914400
    text = next(x for x in sh if x.has_text_frame and "40 cabins" in x.text_frame.text)
    assert text.left >= pic.left + pic.width


def test_a_sideways_phone_photo_is_turned_and_a_huge_one_is_made_smaller(tmp_path):
    import io
    from PIL import Image
    _photo(tmp_path / "phone.jpg", (4000, 3000), turn=6)
    pic = next(x for x in _photo_slide(tmp_path, "phone.jpg") if x.shape_type == 13)
    with Image.open(io.BytesIO(pic.image.blob)) as im:
        assert im.size[1] > im.size[0] and max(im.size) <= 2600


def test_a_picture_not_among_the_users_files_is_left_out_without_its_name(tmp_path):
    from engines.forge import parts as P
    away = tmp_path / "private"
    away.mkdir()
    _photo(away / "secret.png", (300, 200))
    (tmp_path / "deck").mkdir()
    for name in ("missing.jpg", str(away / "secret.png"), "../private/secret.png"):
        sh = _photo_slide(tmp_path / "deck", name)
        assert not any(x.shape_type == 13 for x in sh), name
        assert not any("jpg" in x.text_frame.text or "png" in x.text_frame.text for x in sh if x.has_text_frame), name
    assert P.part_errors({"type": "image", "path": "missing.jpg"}, 1)


def test_a_changed_slide_keeps_the_photo_the_deck_was_built_with(tmp_path):
    from engines.forge import parts as P
    run, now = tmp_path / "run", tmp_path / "now"
    run.mkdir(), now.mkdir()
    _photo(run / "tower.jpg", (300, 400))
    P.use_pictures(now, run)
    assert P.picture_file({"path": "tower.jpg"}) == now / "tower.jpg" and "tower.jpg" in P.picture_help()


def test_a_figure_stays_on_one_line_with_its_unit(tmp_path):
    """"98M" and "requests" stood on two lines, in a column of a fixed width."""
    from engines.forge import parts as P
    sh = _slide(tmp_path, {"archetype": "bar_takeaway", "title": "One bar dwarfs the rest", "subtitle": "**Requests**, number",
                           "chart": {"kind": "bar", "categories": ["Main site", "Mobile", "Partner", "Test"], "unit": "requests",
                                     "series": [{"name": "Requests", "values": [98000000, 120000, 4300, 7]}]},
                           "takeaway": {"text": "**99.9% of requests hit the main site**"}, "bullets": []})
    figs = [x for x in sh if "_Stat" in x.name and "requests" in x.text_frame.text]
    assert len(figs) == 4
    for x in figs:
        size = x.text_frame.paragraphs[0].runs[0].font.size.pt
        assert P._head_w(x.text_frame.text, size) < x.width / 914400 - 0.1, x.text_frame.text


def test_columns_carry_an_icon_each_or_a_number_each():
    """Two of four columns had a picture and two had "2" and "3"."""
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import compose as C, render as R
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    items = [{"lead": f"Issue {k}", "icon": ic, "bullets": [{"text": "It costs time"}]}
             for k, ic in zip("ABCD", ("database", None, None, "users"))]
    C._columns(R.Ctx({}), {}, sl, 1, items, "icons", 1.5, 4.5)
    texts = [x.text_frame.text for x in sl.shapes if x.has_text_frame]
    assert [t for t in texts if t in ("1", "2", "3", "4")] == ["1", "2", "3", "4"]


def test_a_title_the_app_writes_names_its_subject_once():
    """"North leads every month; North grew fastest, up 72% ..." headed the page made from a workbook."""
    import pandas as pd
    from engines.forge import data_pages as DP
    df = pd.DataFrame([{"Month": m, "Region": r, "Revenue": v} for r, vals in (("North", (10, 20, 30)), ("South", (8, 9, 10)))
                       for m, v in zip(("2026-01", "2026-02", "2026-03"), vals)])
    spec = {"category": ("column", "Month"), "series": ("column", "Region"), "measure": "revenue"}
    pv = {"categories": ["2026-01", "2026-02", "2026-03"],
          "series": [{"name": r, "values": list(df[df.Region == r].Revenue)} for r in ("North", "South")]}
    title, _, _ = DP._compose(spec, pv, {"North": "D1", "South": "D2"}, lambda _t: "D9")
    assert title.count("North") == 1 and "leads every" in title and "grew fastest, up 200%" in title


def test_the_heads_of_a_sensitivity_grid_stand_over_their_cells(tmp_path):
    sh = _slide(tmp_path, {"archetype": "table_focus", "title": "Two points of growth are worth more than margin",
                           "table": {"columns": ["Growth", "10%", "12%", "14%"], "heat_grid": {"center": 342, "base": [1, 2]},
                                     "rows": [["16%", "331", "338", "346"], ["18%", "334", "342", "349"],
                                              ["20%", "338", "345", "352"], ["22%", "341", "348", "356"]]},
                           "takeaway": {"text": "The plan sits in the middle"}, "bullets": []})
    t = next(x for x in sh if getattr(x, "has_table", False) and x.has_table).table
    al = [[t.cell(r, c).text_frame.paragraphs[0].alignment for c in range(1, 4)] for r in (0, 1)]
    assert al[0] == al[1], al


def test_a_milestone_with_a_name_and_words_keeps_both():
    """A library roadmap drew "Halden offer" and dropped what happens then."""
    from engines.forge import library_pick as L
    ms = [{"date": f"{m} 2027", "label": "Halden offer", "text": "Goes to the customer"} for m in ("Jan", "Feb", "Mar")]
    assert L.part_units({"type": "timeline", "milestones": ms}) is None
    assert L.part_units({"type": "timeline", "milestones": [{k: v for k, v in m.items() if k != "text"} for m in ms]})


def _words(shapes):
    return " ".join(x.text_frame.text for x in shapes if x.has_text_frame)


def _chart(shapes):
    return next(x for x in shapes if x.has_chart).chart


def _bars(vals, unit="$", **k):
    return {"archetype": "column_trend", "title": "Profit came back", "takeaway": {"text": "Up"}, "bullets": ["One point"],
            "chart": {"kind": "column", "unit": unit, "categories": [str(2021 + i) for i in range(len(vals))],
                      "series": [{"name": "Net result", "values": vals}]}, **k}


def test_billions_are_drawn_as_billions_with_the_unit_once(tmp_path):
    """Ten digits stood on every bar."""
    sh = _slide(tmp_path, _bars([-1204500000, 910000000, 2210000000, 3400000000], subtitle="**Net result**, $"))
    assert max(_chart(sh).plots[0].series[0].values) == pytest.approx(3.4)
    assert "Net result, $bn" in _words(sh)
    assert "Net result, €m" in _words(_slide(tmp_path, _bars([2100000, 4200000, 5300000], "€")))
    odd = _words(_slide(tmp_path, _bars([98000000, 120000, 700], "")))        # no one scale shows 98 million and 700
    assert "0.00" not in odd and "700" in odd


def test_a_chart_always_says_its_unit(tmp_path):
    assert "Net result, $M" in _words(_slide(tmp_path, _bars([12, 14, 19], "$M")))
    said = _words(_slide(tmp_path, _bars([12, 14, 19], "$M", subtitle="Net result, $M")))
    assert said.count("$M") == 1


def test_one_way_to_write_billions_in_a_deck(tmp_path):
    from pptx import Presentation
    out = tmp_path / "d.pptx"
    R.render([{"archetype": "cover", "title": "T"}, _bars([5, 6, 7.8], "€B", subtitle="Net result, €B"),
              {"archetype": "grid", "layout": "full", "title": "A market of €7.8B, of which €0.4B is ours",
               "parts": [{"type": "text", "bullets": ["It was €5bn in 2023", "Bn is not a unit here"]}]}], str(out), carry=False)
    text = " ".join(_words(s.shapes) for s in Presentation(str(out)).slides)
    assert "€5B in 2023" in text and "€7.8B" in text and "bn" not in text


def test_a_peer_chart_shows_no_digit_nobody_gave(tmp_path):
    b = {"companies": ["A", "B", "C"], "panels": [{"title": "Margin (%)", "unit": "%", "values": [11, 19, 14]}]}
    spec = {"archetype": "benchmark", "title": "Leaders earn on use", "benchmark": b}
    assert "0.0" not in _chart(_slide(tmp_path, spec)).plots[0].series[0]._element.xml


def test_one_area_is_a_light_field_under_a_line(tmp_path):
    spec = _bars([9, 8, 7, 5, 4.8], "per 100")
    spec["chart"]["kind"] = "area"
    x = _chart(_slide(tmp_path, spec)).plots[0].series[0]._element.xml
    assert '<a:alpha val="22000"/>' in x


def test_a_falling_bar_has_a_readable_label(tmp_path):
    """"(249)" was dark on the dark grey of a falling step."""
    from pptx.enum.dml import MSO_COLOR_TYPE

    from engines.forge.chartforms import ink
    spec = _bars([500, -249, 88, 339], "$M")
    spec["chart"]["kind"] = "waterfall"
    steps = [se.points[1] for se in _chart(_slide(tmp_path, spec)).plots[0].series
             if se.points[1].data_label.has_text_frame and se.points[1].data_label.text_frame.text]
    assert steps
    for pt in steps:
        fill = pt.format.fill.fore_color                  # a loss has the fixed red of a status, or a slot of the theme
        assert pt.data_label.text_frame.paragraphs[0].runs[0].font.color.theme_color == \
            ink(str(fill.rgb) if fill.type == MSO_COLOR_TYPE.RGB else fill.theme_color)


def test_five_bars_use_the_page(tmp_path):
    spec = _bars([4.2, 0.5, -0.4, -3.1, -7.9], "pp")
    spec["chart"].update(kind="bar", categories=["Unit A", "Unit D", "Unit C with a long name in it", "Unit B", "Unit E"])
    top, low = _box_of([x for x in _slide(tmp_path, spec) if x.has_chart])
    assert low - top >= 0.8 * (R.BODY_B - R.BODY_Y)


# ---- second round: short pages, units

def _box_of(shapes):
    """(top, bottom) in inches of what is drawn in the body."""
    from types import SimpleNamespace
    from engines.forge import respace as SP
    b = [(i.a, i.b) for i in SP._items(SimpleNamespace(shapes=shapes), R.BODY_Y) if i.kind not in ("empty", "line")]
    return min(v[0] for v in b), max(v[1] for v in b)


def _ink_sizes(shapes):
    return {r.text: r.font.size.pt for x in shapes if x.has_text_frame for p in x.text_frame.paragraphs for r in p.runs if r.font.size}


@pytest.mark.parametrize("part", [
    {"type": "timeline", "milestones": [{"date": f"{d} 2027", "label": t} for d, t in
                                        (("Jan", "Team in place"), ("Apr", "Design signed"), ("Jul", "Trial close"), ("Sep", "Live"))]},
    {"type": "timeline", "milestones": [{"date": f"{d} 2027", "label": t, "text": "The committee signs"} for d, t in
                                        (("Jan", "Halden offer"), ("Feb", "Fuel hedge"), ("Mar", "Decision"))]},
    {"type": "chevrons", "phases": [{"label": t, "date": d, "bullets": ["Two countries", "Gate: books close"]} for t, d in
                                    (("Prepare", "Q1 2027"), ("Wave 1", "Q2 2027"), ("Wave 2", "Q3 2027"))]},
    {"type": "process", "steps": [{"title": "Only step", "text": ""}]},
    {"type": "stats", "items": [{"value": "12", "label": "releases"}]}])
def test_a_page_of_few_words_uses_the_middle_of_the_body(tmp_path, part):
    """Dates, phases and lone figures sat under the title with more than half the page blank below them."""
    top, low = _box_of(_slide(tmp_path, {"archetype": "grid", "layout": "full", "title": "A short page", "library": False,
                                         "parts": [part]}))
    above, below = top - R.BODY_Y, R.BODY_B - low
    assert max(above, below) <= 0.37 * (R.BODY_B - R.BODY_Y), (above, below)
    assert below - above < 0.8, (above, below)


def test_columns_of_two_lines_take_most_of_the_body(tmp_path):
    top, low = _box_of(_slide(tmp_path, {"archetype": "grid", "layout": "thirds", "title": "One client cut lost hours", "library": False, "parts": [
        {"type": "text", "heading": "Context", "bullets": ["22 sites", "6 suppliers"]},
        {"type": "text", "heading": "Actions taken", "bullets": ["One desk", "All lines replaced"]},
        {"type": "stats", "heading": "Impact", "items": [{"value": "-67%", "label": "hours lost"}, {"value": "2.1 h", "label": "to fix"}]}]}))
    assert low - top >= 0.6 * (R.BODY_B - R.BODY_Y)


def test_a_full_page_is_not_moved(tmp_path):
    sh = _slide(tmp_path, {"archetype": "column_trend", "title": "Revenue rose", "takeaway": {"text": "Up"}, "bullets": ["Two points"],
                           "chart": {"kind": "column", "unit": "$M", "categories": ["2024", "2025", "2026"], "series": [{"name": "Revenue", "values": [3, 4, 5]}]}})
    assert abs(next(x for x in sh if x.has_chart).top / 914400 - R.BODY_Y) < 0.02


def test_a_phase_date_stays_on_one_line(tmp_path):
    ph = [{"label": n, "date": d, "bullets": ["Two countries", "Gate: books close"]} for n, d in
          (("Prepare", "Q1-Q2 2027"), ("Wave 1", "Q2-Q3 2027"), ("Wave 2", "Q4 2027-Q1 2028"), ("Wave 3", "Q1-Q2 2028"))]
    sh = _slide(tmp_path, {"archetype": "grid", "layout": "full", "title": "Four phases", "library": False,
                           "parts": [{"type": "chevrons", "phases": ph}]})
    c = next(x for x in sh if x.has_text_frame and "Q1 2028" in x.text_frame.text)
    run = c.text_frame.paragraphs[0].runs[0]
    inner = (c.width - c.text_frame.margin_left - c.text_frame.margin_right) / 914400 - 2 * 0.22
    assert R._need_w(run.text, run.font.size.pt, True) <= inner
