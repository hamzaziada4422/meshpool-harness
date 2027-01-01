"""Company files that are built in other ways than the ones the look was made with, the good pages of the other files in the look of a
company and in awkward colours, and the large type for a wall."""
import copy
import functools
import hashlib
import io
import re
import zipfile

import pytest
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

import test_deck_look_words_panel_more as panel_pages
import test_deck_look_words_story as story_pages
import test_deck_look_words_story_more as strategy_pages
from deck_look import Colours, contrast, drawn_right, faint, lum, named, off_the_page, opened, plain, save, shapes, words_over_words
from test_deck_look_words_template import LIGHT, _full, _made, pages, their_file
import deck as D
from deck import Deck

NAMES = ("Kestrel Foods", "Brandvold Shipping", "Ondine Hotels")


def changed(path, change, **how):
    """A company's file with something else about it: change gets the open file before it is saved again."""
    their_file(path, **how)
    prs = Presentation(str(path))
    change(prs)
    prs.save(str(path))
    return path


def on_master(prs, x, y, w, h, color=None, words="", name="Theirs"):
    slide = prs.slides[0]
    sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, *map(Inches, (x, y, w, h)))
    sh.name = name
    sh.fill.solid()
    sh.fill.fore_color.rgb = D.RGBColor.from_string(color or "2B5DA8")
    sh.line.fill.background()
    if words:
        sh.text_frame.text = words
    prs.slide_master.shapes._spTree.insert(2, sh._element)
    return sh


def fine(prs):
    """Every page can be read, nothing leaves it, no words lie on others."""
    assert faint(prs) == [] and off_the_page(prs) == [] and all(words_over_words(s) == [] for s in prs.slides)


def clear_of(prs, x, y, w, h):
    """No part of a page stands on this place, in inches; what fills its place by itself, such as a number of a page, counts too."""
    for slide in list(prs.slides)[1:]:
        for sh in slide.shapes:
            a, b, c, d = (v / 914400 for v in (sh.left, sh.top, sh.width, sh.height))
            assert min(a + c, x + w) - max(a, x) <= 0.02 or min(b + d, y + h) - max(b, y) <= 0.02, (sh.name, round(a, 2), round(b, 2), round(c, 2), round(d, 2))


def packed(path):
    with zipfile.ZipFile(path) as z:
        return b"\n".join(z.read(n) for n in z.namelist()), z.namelist()


# --------------------------------------------------------------------------------------------- files built in other ways
@pytest.mark.parametrize("w,h", [(10, 5.625), (20, 11.25), (13.333, 5.0)], ids=["the old wide page", "a very large page", "a strip"])
def test_pages_of_other_sizes_hold_their_words(tmp_path, w, h):
    def change(prs):
        for part in [prs.slide_master, *prs.slide_layouts]:
            for sh in part.shapes:
                if sh._element.find(".//" + qn("a:xfrm")) is not None:
                    sh.left, sh.width, sh.top, sh.height = int(sh.left * w / 13.333), int(sh.width * w / 13.333), int(sh.top * h / 7.5), int(sh.height * h / 7.5)
        prs.slide_width, prs.slide_height = Inches(w), Inches(h)
    d = Deck(template=str(changed(tmp_path / "t.pptx", change)))
    if h == 5.0:                                                                        # flat: one part on each page
        d.cover("The offer is right", "For the owners")
        p = d.page("Debt has fallen in each of the last four years", source="Accounts, October")
        p.bars(p.body, ["2023", "2024", "2025", "2026"], {"Net debt": [66, 58, 49, 41]}, title="Net debt, EUR m")
        assert _full(save(d, tmp_path / "new.pptx")[0]) == []
    else:
        _made(tmp_path, d)
    prs = opened(tmp_path / "new.pptx")
    assert (prs.slide_width, prs.slide_height) == (Inches(w), Inches(h))
    fine(prs)
    least = min(r.font.size.pt for s in shapes(prs.slides[1]) if s.text and s.name != "Source" for q in s.shape.text_frame.paragraphs for r in q.runs if r.font.size)
    assert least >= 9 and (w < 20 or least >= 15)


@pytest.mark.parametrize("x,y,w,h,color", [(0, 0, 13.333, 1.5, "1B2A49"), (0, 0, 0.35, 7.5, "C2571A"), (0, 6.9, 13.333, 0.6, "1B2A49"), (0.67, 1.42, 12, 0.03, "C2571A")],
                         ids=["a dark band behind the title", "a band at the side", "a dark band at the foot", "a line under the title"])
def test_what_stands_on_every_page_is_kept_clear_of_or_written_on_so_that_it_can_be_read(tmp_path, x, y, w, h, color):
    path = changed(tmp_path / "t.pptx", lambda prs: on_master(prs, x, y, w, h, color))
    prs = _made(tmp_path, Deck(template=str(path)))
    on_it = {s.text[:28] for slide in prs.slides for s in shapes(slide) if h > 0.5 and w > 1 and min(s.y + s.h, y + h) - max(s.y, y) > 0.8 * s.h}      # faint() knows no band of a master: those words are looked at below
    assert [f for f in faint(prs) if plain(f[1])[:28] not in on_it] == [] and off_the_page(prs) == [] and all(words_over_words(s) == [] for s in prs.slides)
    title = prs.slides[1].shapes.title
    look = D._Look(prs.slides[1].slide_layout)
    behind = look.behind(D.Box(*(v / 914400 for v in (title.left, title.top, title.width, title.height))))
    assert behind is None or contrast(look.type(D._holds(prs.slides[1].slide_layout)["title"][0])["color"], behind) >= 4.5
    if h > 1.4 and w > 1:                                                               # the parts begin under the band
        assert all(sh.top / 914400 >= 1.45 for s in list(prs.slides)[1:] for sh in s.shapes if not sh.is_placeholder)
    elif w < 1:
        clear_of(prs, x, y, w, h)
    elif h < 0.1:
        assert all((s.shapes.title.top + s.shapes.title.height) / 914400 <= y + 0.01 for s in list(prs.slides)[1:])
        clear_of(prs, x, y, w, h)
    else:                                                                               # the source stands on the band in light words, or above it
        source = named(prs.slides[1], "Source")[0]
        assert source.y + source.h <= y + 0.01 or contrast(Colours(prs).hex(source.shape._element.find(".//" + qn("a:rPr") + "/" + qn("a:solidFill"))), color) >= 4.5


def test_layouts_with_names_of_another_language_are_found_by_what_they_hold(tmp_path):
    def change(prs):
        for i, lay in enumerate(prs.slide_layouts):
            lay.name = ["Titelfolie", "Titel und Inhalt", "Abschnittsüberschrift", "Zwei Inhalte", "Vergleich", "Nur Titel", "Leer"][i] if i < 7 else f"Folie {i}"
    prs = _made(tmp_path, Deck(template=str(changed(tmp_path / "t.pptx", change))))
    fine(prs)
    assert [s.slide_layout.name for s in prs.slides] == ["Titelfolie", "Nur Titel", "Nur Titel", "Nur Titel"]


def test_a_file_with_one_layout_only_makes_a_whole_deck(tmp_path):
    def change(prs):
        for sl in list(prs.slides._sldIdLst):
            prs.part.drop_rel(sl.rId)
            prs.slides._sldIdLst.remove(sl)
        for lay in list(prs.slide_layouts):
            if lay.name != "Title and Content":
                prs.slide_layouts.remove(lay)
    d = Deck(template=str(changed(tmp_path / "t.pptx", change)))
    pages(d)
    d.section("What comes next", "Until June")
    assert _full(save(d, tmp_path / "new.pptx")[0]) == []
    prs = opened(tmp_path / "new.pptx")
    fine(prs)
    empty = [ph.name for s in prs.slides for ph in s.placeholders if ph.has_text_frame and not ph.text_frame.text.strip()]
    assert empty == [] and "Until June" in " ".join(s.text for s in shapes(prs.slides[4]))


def test_a_file_without_any_slide_of_its_own_is_enough(tmp_path):
    fine(_made(tmp_path, Deck(template=str(their_file(tmp_path / "t.pptx", slides=0)))))


def _no_places(prs):
    for part in [prs.slide_master, *prs.slide_layouts]:
        for el in list(part._element.iter(qn("a:xfrm"))):
            el.getparent().remove(el)


def _no_placeholders(prs):
    for part in [prs.slide_master, *prs.slide_layouts]:
        for ph in list(part.placeholders):
            ph._element.getparent().remove(ph._element)


def _no_styles(prs):
    styles = prs.slide_master._element.find(qn("p:txStyles"))
    styles.getparent().remove(styles)


def _titles(prs):
    return [ph for lay in prs.slide_layouts for ph in lay.placeholders if str(ph.placeholder_format.type).startswith("TITLE")]


def _narrow_titles(prs):
    for ph in _titles(prs):
        ph.left, ph.top, ph.width, ph.height = map(Inches, (0.5, 0.3, 3, 0.4))


def _titles_on_their_side(prs):
    for ph in _titles(prs):
        ph.rotation = 270


def _large_capitals(prs):
    for run in prs.slide_master._element.find(qn("p:txStyles")).iter(qn("a:defRPr")):
        run.set("cap", "all")
        run.set("sz", "6000")


@pytest.mark.parametrize("change", [_no_places, _no_placeholders, _no_styles, _narrow_titles, _titles_on_their_side, _large_capitals])
def test_layouts_that_leave_things_out_or_go_their_own_way_still_make_good_pages(tmp_path, change):
    prs = _made(tmp_path, Deck(template=str(changed(tmp_path / "t.pptx", change))))
    fine(prs)
    for slide in list(prs.slides)[1:]:
        title = slide.shapes.title
        assert title.width > 0.6 * prs.slide_width or D._lines(title.text_frame.text, D.TITLE, title.width / 914400, True) <= 2
        assert D._holds(slide.slide_layout)["title"][0]._element.find(".//" + qn("a:defRPr")).get("cap") == "none"


@pytest.mark.parametrize("dark", ["", "map"])
def test_long_titles_stay_in_their_place(tmp_path, dark):
    d = Deck(template=str(their_file(tmp_path / "t.pptx", dark=dark, logo=(11.2, 0.3, 1.7, 1.0))))
    d.cover("The offer of November is right for the owners and for the people who work in the three stores of the north", "For the owners and the managers of the three stores")
    d.section("What the bank, the owners and the managers of the stores have to do before June")
    p = d.page("The offer leaves EUR 135m for the owners once the debt of the three stores in the north is paid", source="Letter of 4 November")
    p.bars(p.body, ["2023", "2024", "2025", "2026"], {"Net debt": [66, 58, 49, 41]}, title="Net debt, EUR m")
    assert _full(save(d, tmp_path / "new.pptx")[0]) == []
    prs = opened(tmp_path / "new.pptx")
    fine(prs)
    clear_of(prs, 11.2, 0.3, 1.7, 1.0)


@pytest.mark.parametrize("ground", ["shaded", "picture"])
def test_a_dark_ground_that_is_no_plain_colour_is_a_dark_one(tmp_path, ground):
    def change(prs):
        master = prs.slide_master
        if ground == "shaded":
            bg = '<a:gradFill><a:gsLst><a:gs pos="0"><a:srgbClr val="0B1220"/></a:gs><a:gs pos="100000"><a:srgbClr val="1B2A49"/></a:gs></a:gsLst><a:lin ang="5400000"/></a:gradFill>'
        else:
            out = io.BytesIO()
            Image.new("RGB", (64, 36), (16, 24, 44)).save(out, "PNG")
            _, rid = master.part.get_or_add_image_part(io.BytesIO(out.getvalue()))
            bg = f'<a:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></a:blipFill>'
        c = master._element.cSld
        old = c.find(qn("p:bg"))
        if old is not None:
            c.remove(old)
        c.insert(0, etree.fromstring('<p:bg xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                                     f'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><p:bgPr>{bg}<a:effectLst/></p:bgPr></p:bg>'))
        for lvl in master._element.find(qn("p:txStyles")).iter(qn("a:schemeClr")):
            if lvl.get("val") == "tx1":
                lvl.set("val", "bg1")
    d = Deck(template=str(changed(tmp_path / "t.pptx", change)))
    assert lum(d._paper) < 0.05 and contrast(d.colors["ink"], d._paper) >= 7
    _made(tmp_path, d)


def test_words_of_a_look_that_are_too_pale_are_made_darker(tmp_path):
    """The usual layouts of Office write the second line of a cover and the number of a page in a grey of 3.4 to 1."""
    prs = _made(tmp_path, Deck(template=str(their_file(tmp_path / "t.pptx"))))
    for slide, kind in ((prs.slides[0], "words"), (prs.slides[1], "number")):
        look = D._Look(slide.slide_layout)
        assert contrast(look.type(D._holds(slide.slide_layout)[kind][0])["color"], "FFFFFF") >= 4.5, kind


def test_a_page_number_does_not_stand_on_their_logo(tmp_path):
    path = their_file(tmp_path / "t.pptx", logo=(11.2, 6.1, 1.7, 1.0))
    prs = _made(tmp_path, Deck(template=str(path)))
    number = D._holds(prs.slides[1].slide_layout)["number"][0]
    assert (number.left + number.width) / 914400 <= 11.2


@pytest.mark.parametrize("size", ["4:3", "A4 upright"])
def test_a_figure_has_room_when_another_font_takes_the_place_of_theirs(tmp_path, size):
    prs = _made(tmp_path, Deck(template=str(their_file(tmp_path / "t.pptx", size=size))))
    figures = named(prs.slides[1], "Figure")
    assert figures
    for s in figures:
        run = s.shape.text_frame.paragraphs[0].runs[0]
        D._font["wider"] = (1.0, 1.0)
        assert D._wide(run.text, run.font.size.pt, True) * 1.38 <= s.w + 0.01                 # Georgia is not here, and what takes its place is so much wider than Calibri


# ---------------------------------------------------------------------------------------------- nothing of theirs is carried over
def test_names_in_footers_tags_and_a_second_look_stay_behind(tmp_path):
    def change(prs):
        for part in [prs.slide_master, *prs.slide_layouts]:
            for ph in part.placeholders:
                if "FOOTER" in str(ph.placeholder_format.type):
                    ph.text_frame.text = f"Confidential, {NAMES[0]}"
        main, pack = prs.part, prs.part.package
        tag = Part(PackURI("/ppt/tags/tag1.xml"), "application/vnd.openxmlformats-officedocument.presentationml.tags+xml", pack,
                   f'<p:tagLst xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:tag name="CLIENT" val="{NAMES[1]}"/></p:tagLst>'.encode())
        prs.slide_layouts[5].part.relate_to(tag, RT.TAGS)
        custom = Part(PackURI("/customXml/item1.xml"), "application/xml", pack, f"<client>{NAMES[2]}</client>".encode())
        main.relate_to(custom, RT.CUSTOM_XML)
        prs.core_properties.subject = prs.core_properties.keywords = NAMES[0]
        prs.core_properties.category = prs.core_properties.comments = NAMES[1]
    path = changed(tmp_path / "t.pptx", change)
    before = packed(path)[0]
    assert all(n.encode() in before for n in NAMES)
    _made(tmp_path, Deck(template=str(path)))
    after, files = packed(tmp_path / "new.pptx")
    assert [n for n in (*NAMES, "Ostermark", "Berit") if n.encode() in after] == []
    assert len(files) == len(set(files)) and not [f for f in files if "customXml" in f or "tags" in f or "comment" in f]


def test_the_file_of_the_company_is_not_touched_and_a_deck_may_be_saved_twice(tmp_path):
    path = their_file(tmp_path / "t.pptx", dark="map", logo=(11.2, 0.3, 1.7, 1.0))
    before = hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns
    d = pages(Deck(template=str(path), colors={"main": "FFD400"}))
    assert _full(save(d, tmp_path / "a.pptx")[0]) == _full(save(d, tmp_path / "b.pptx")[0]) == []
    first, second = opened(tmp_path / "a.pptx"), opened(tmp_path / "b.pptx")
    assert [etree.tostring(s._element) for s in first.slides] == [etree.tostring(s._element) for s in second.slides]
    fine(second)
    assert (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns) == before
    assert not [f.name for f in tmp_path.iterdir() if f.name not in ("t.pptx", "a.pptx", "b.pptx")]


@pytest.mark.parametrize("kind", ["presentation.macroEnabled", "slideshow", "template.macroEnabled"])
def test_related_kinds_of_file_are_read_and_come_out_as_a_plain_one(tmp_path, kind):
    path = their_file(tmp_path / "t.pptx")
    new, usual = tmp_path / ("t." + {"p": "pptm", "s": "ppsx", "t": "potm"}[kind[0]]), "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
    other = f"application/vnd.ms-powerpoint.{kind}.main+xml" if "macro" in kind else f"application/vnd.openxmlformats-officedocument.presentationml.{kind}.main+xml"
    with zipfile.ZipFile(path) as a, zipfile.ZipFile(new, "w") as b:
        for n in a.namelist():
            b.writestr(n, a.read(n).replace(usual.encode(), other.encode()) if n == "[Content_Types].xml" else a.read(n))
    _made(tmp_path, Deck(template=str(new)))
    assert usual.encode() in zipfile.ZipFile(tmp_path / "new.pptx").read("[Content_Types].xml")


@pytest.mark.parametrize("bad", ["a folder", "a Word file", "the first half of it", "the lock file"])
def test_other_files_that_are_no_use_say_so_in_one_sentence(tmp_path, bad):
    path = tmp_path / "Look of Ostermark.pptx"
    if bad == "a folder":
        path.mkdir()
    elif bad == "a Word file":
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
            z.writestr("word/document.xml", "<w/>")
    elif bad == "the first half of it":
        whole = their_file(tmp_path / "whole.pptx").read_bytes()
        path.write_bytes(whole[:len(whole) // 2])
    else:
        path = tmp_path / "~$Look of Ostermark.pptx"
        path.write_bytes(b"\x05Berit" + b" " * 159)
    with pytest.raises(ValueError) as told:
        Deck(template=str(path))
    said = str(told.value)
    assert path.name in said and "\n" not in said and len(said) < 260 and not re.search(r"zip|exception|KeyError|None", said, re.I)


@pytest.mark.parametrize("rtl", [False, True])
@pytest.mark.parametrize("way", ["its path", "from its folder", "through a link"])
def test_a_deck_is_never_saved_over_the_file_of_the_company(tmp_path, monkeypatch, way, rtl):
    path = their_file(tmp_path / "theirs.pptx")
    before = path.read_bytes()
    to = {"its path": path, "from its folder": "theirs.pptx", "through a link": tmp_path / "link.pptx"}[way]
    if way == "through a link":
        to.symlink_to(path)
    monkeypatch.chdir(tmp_path)
    d = pages(Deck(template=str(path), rtl=rtl))
    with pytest.raises(ValueError, match=r'"theirs\.pptx" is the file that was given as template=.*another name'):
        d.save(to)
    assert path.read_bytes() == before
    _full(save(d, tmp_path / "new.pptx")[0])
    _full(save(d, tmp_path / "new.pptx")[0])                                              # over its own file it may be saved again


@pytest.mark.parametrize("gone", ["the part", "the link to it"])
def test_a_file_without_a_theme_is_one_plain_sentence(tmp_path, gone):
    path = their_file(tmp_path / "t.pptx")
    with zipfile.ZipFile(path) as a, zipfile.ZipFile(tmp_path / "Bare look.pptx", "w") as b:
        for n in a.namelist():
            data = a.read(n)
            if gone == "the link to it" and n.startswith("ppt/slideMasters/_rels/"):
                data = re.sub(rb'<Relationship [^>]*relationships/theme"[^>]*/>', b"", data)
            if gone != "the part" or not n.startswith("ppt/theme/"):
                b.writestr(n, data)
    with pytest.raises(ValueError, match=r'^template="Bare look\.pptx" (?:has no theme|is damaged)[^\n]*$'):
        Deck(template=str(tmp_path / "Bare look.pptx"))


def test_an_upright_paper_with_a_look_that_lies_across_is_said(tmp_path):
    path = their_file(tmp_path / "t.pptx")
    with pytest.raises(ValueError, match=r"t\.pptx.*lie across.*leave paper= out"):
        Deck(template=str(path), paper="A4")
    assert Deck(template=str(their_file(tmp_path / "u.pptx", size="A4 upright")), paper="A4")
    assert Deck(template=path)                                                           # a path need not be text


# -------------------------------------------------------------------------------- the good pages of the other files, in other looks
BRANDS = {"yellow": "FFD400", "near white": "F4F6D8", "black": "000000"}
LOOKS = {"a light look": ({}, {}), "a dark map": ({"dark": "map"}, {}), "a dark ground": ({"dark": "ground"}, {}), "a logo": ({"logo": (11.2, 0.3, 1.7, 1.0)}, {}),
         **{k: (None, {"colors": {"main": v}}) for k, v in BRANDS.items()}, **{k + " on dark": ({"dark": "map"}, {"colors": {"main": v}}) for k, v in BRANDS.items()}}


def _look(tmp_path, name):
    file, look = LOOKS[name]
    return look if file is None else {"template": str(their_file(tmp_path / "their.pptx", **file)), **look}


@pytest.mark.parametrize("name", LOOKS)
def test_the_good_pages_raise_nothing_in_the_look_of_a_company_or_an_awkward_colour(tmp_path, monkeypatch, name):
    look = _look(tmp_path, name)
    for part in (strategy_pages, story_pages, panel_pages):
        monkeypatch.setattr(part, "drawn_right", lambda *a, **k: None)                    # drawn once for a dark look, below
    strategy_pages.test_a_strategy_recommendation_with_its_tracker_raises_nothing(tmp_path, look)
    story_pages.test_a_board_paper_raises_nothing(tmp_path, look)
    panel_pages.test_a_pitch_and_a_workshop_deck_draw_as_they_should(tmp_path, look)
    for part, test in ((strategy_pages, "test_a_deck_without_any_data_raises_nothing"), (story_pages, "test_a_training_deck_raises_nothing"), (panel_pages, "test_a_workshop_deck_raises_nothing")):
        monkeypatch.setattr(part, "Deck", functools.partial(Deck, **look))
        getattr(part, test)(tmp_path)
    files = [f for f in tmp_path.glob("*.pptx") if f.name != "their.pptx"]
    assert len(files) >= 5
    for f in files:
        fine(opened(f))


def test_an_arabic_deck_in_a_dark_look_raises_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(strategy_pages, "drawn_right", lambda *a, **k: None)
    strategy_pages.test_a_strategy_recommendation_with_its_tracker_raises_nothing(tmp_path, {**_look(tmp_path, "a dark map"), "rtl": True})


def test_a_deck_in_a_dark_look_is_drawn_right(tmp_path):
    story_pages.test_a_board_paper_raises_nothing(tmp_path, _look(tmp_path, "a dark ground"))


def test_shapes_drawn_by_the_script_keep_their_colours(tmp_path):
    d = Deck(template=str(their_file(tmp_path / "t.pptx", dark="ground")), colors={"main": "FFD400"})
    p = d.page("Debt has fallen in each of the last four years")
    p.bars(p.body, ["2023", "2024"], {"Net debt": [66, 58]}, title="Net debt, EUR m")
    box = p.slide.shapes.add_textbox(Inches(9), Inches(6), Inches(2), Inches(0.4))
    run = box.text_frame.paragraphs[0].add_run()
    run.text, run.font.size = "Drawn by hand", Pt(14)
    run.font.color.theme_color = D.MAIN
    save(d, tmp_path / "x.pptx")
    assert run.font.color.theme_color == D.MAIN
    assert b"FFD400" in etree.tostring(next(s for s in p.slide.shapes if s.has_chart).chart._chartSpace)


def test_the_sample_colours_of_the_guide_do_not_replace_those_of_a_company(tmp_path):
    path = str(their_file(tmp_path / "t.pptx"))
    assert Deck(template=path, colors={"main": D.COLORS["main"], "dark": D.COLORS["dark"]}).colors["main"] == LIGHT["accent1"]
    assert Deck(template=path, colors={"main": "7A3E2B"}).colors["main"] == "7A3E2B"


# ------------------------------------------------------------------------------------------------------------------- a wall
def _wall(d):
    d.cover("Welcome to Hull", "For all visitors")
    p = d.page("Debt has fallen for four years", source="Accounts, October")
    a, b = p.body.cols(3, 2)
    p.bars(a, ["2023", "2024", "2025", "2026"], {"Net debt": [66, 58, 49, 41]}, title="Net debt, EUR m")
    p.panel(b, "Stores pay their way", "The rent is fixed", head="Why")
    p = d.page("Three reasons speak for Hull")
    p.reasons(p.body, ("The hall is new", "It was built last year."), ("The port is near", "Goods arrive in one night."), ("The rent is low", "It is fixed for ten years."))
    p = d.page("The move takes six weeks")
    p.steps(p.body, ("5 May", "Send the letter", "CFO"), ("20 May", "Sign the lease", "COO"), ("1 June", "Tell the staff", "CEO"))
    p = d.page("The sale closes in June")
    a, b = p.body.rows(1, 1)
    p.timeline(a, ("12 May", "Bank agrees"), ("June", "Sale", "", "key"), ("July", "Debt paid"))
    p.bullets(b, "No fee is due", "The bank agrees", head="What it rests on")
    return d


@pytest.mark.parametrize("look", ["plain", "rtl", "dark", "4:3"])
def test_the_parts_have_large_words_on_a_wall_and_raise_nothing(tmp_path, look):
    how = {"plain": {}, "rtl": {"rtl": True}, "dark": {"dark": "map"}, "4:3": {"size": "4:3"}}[look]
    d = _wall(Deck(paper="Wall", **(how if look in ("plain", "rtl") else {"template": str(their_file(tmp_path / "t.pptx", **how))})))
    faults, remarks = save(d, tmp_path / "w.pptx")
    assert (faults, [r for r in remarks if "outline" not in r and not (look == "4:3" and "is empty" in r)]) == ([], [])      # the same few words fill a higher page less
    prs = opened(tmp_path / "w.pptx")
    fine(prs)
    for s in (s for slide in prs.slides for s in shapes(slide)):
        frames = [c.text_frame for row in s.shape.table.rows for c in row.cells] if getattr(s.shape, "has_table", False) and s.shape.has_table else [s.shape.text_frame] if s.shape.has_text_frame else []
        for run in (r for f in frames for q in f.paragraphs for r in q.runs if r.text.strip() and r.font.size and s.name != "Source"):
            assert run.font.size.pt >= 24, (s.name, run.text, run.font.size.pt)


def test_too_many_words_for_a_wall_are_told_and_not_made_small(tmp_path):
    d = Deck(paper="wall")
    p = d.page("Each rule holds from the first day")
    p.reasons(p.body, *[("Customers hear it from us first", "The person they know calls them, says what changes for them and who picks up the phone from June on, and stays on the line until all is clear.")] * 4)
    assert any("more than fits" in f for f in save(d, tmp_path / "x.pptx")[0])


def test_a_wall_leaves_the_sizes_of_the_next_deck_alone(tmp_path):
    Deck(paper="wall")
    d = Deck()
    assert (D.BODY, D.UNIT, D.SPLIT, D.EDGE) == (D._SCREEN["BODY"], 1.0, 0.35, D._SCREEN["EDGE"])
    _made(tmp_path, d)
