"""A deck in the look of the person's own file: size, colours, fonts, the place of the title and a logo that nothing covers.
None of what stood in the file may be in the new one, and a file that is no use says so in one sentence. Also the large type
for a wall, and two decks made in one script or at one time."""
import hashlib
import io
import re
import subprocess
import sys
import textwrap
import zipfile
from pathlib import Path

import pytest
from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from pptx.util import Inches

from deck_look import APP, Colours, charts, contrast, crossing, faint, lum, named, off_the_page, opened, save, shapes, words_over_words
import deck as D
from deck import Deck

LIGHT = {"dk1": "202124", "lt1": "FFFFFF", "dk2": "1B2A49", "lt2": "EEF1F6", "accent1": "2B5DA8", "accent2": "C2571A", "accent3": "9AA5B5", "accent4": "3F8F5B", "accent5": "B23A3A", "accent6": "5B6577"}
DARK = {**LIGHT, "accent1": "7FB2FF", "accent3": "7D879A"}
SIZES = {"4:3": (10, 7.5), "13.33 x 9": (13.333, 9), "A4 upright": (8.27, 11.69), "screen": (13.333, 7.5)}


def their_file(path, size="screen", colors=LIGHT, font="Georgia", dark="", logo=None, slides=2, names=()):
    """A company's file: its theme, its size, a logo on the master, and slides with words and notes of their own.
    dark: "map" swaps ink and paper in the master's map of colours, "ground" gives the master a dark background."""
    prs = Presentation()
    w, h = SIZES[size]
    for part in [prs.slide_master, *prs.slide_layouts]:
        for sh in part.shapes:
            if sh._element.find(".//" + qn("a:xfrm")) is not None:
                sh.left, sh.width, sh.top, sh.height = int(sh.left * w / 10), int(sh.width * w / 10), int(sh.top * h / 7.5), int(sh.height * h / 7.5)
    prs.slide_width, prs.slide_height = Inches(w), Inches(h)
    theme = next(r.target_part for r in prs.slide_master.part.rels.values() if r.reltype.endswith("/theme"))
    blob = theme.blob.decode("utf-8")
    for slot, code in colors.items():
        blob = re.sub(rf"(<a:{slot}>).*?(</a:{slot}>)", rf'\g<1><a:srgbClr val="{code}"/>\2', blob, flags=re.S)
    theme._blob = re.sub(r'(<a:(?:major|minor)Font>\s*<a:latin typeface=")[^"]*', rf"\g<1>{font}", blob).encode("utf-8")
    master = prs.slide_master
    if dark == "map":
        for a, b in (("bg1", "dk1"), ("tx1", "lt1"), ("bg2", "dk2"), ("tx2", "lt2")):
            master._element.find(qn("p:clrMap")).set(a, b)
    elif dark == "ground":
        fill = master.background.fill
        fill.solid()
        fill.fore_color.rgb = D.RGBColor.from_string("101A2E")
        for lvl in master._element.find(qn("p:txStyles")).iter(qn("a:schemeClr")):
            if lvl.get("val") == "tx1":
                lvl.set("val", "bg1")
    if logo:
        x, y, lw, lh = logo
        mark = master.shapes._spTree
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(lw), Inches(lh))
        sh.name = "Their logo"
        mark.append(sh._element)
    for i in range(slides):
        sl = prs.slides.add_slide(prs.slide_layouts[1])
        sl.shapes.title.text = f"Old page {i + 1}: {names[i % len(names)] if names else 'Ostermark'}"
        sl.placeholders[1].text = "Margin of Ostermark by quarter"
        if names:
            sl.notes_slide.notes_text_frame.text = f"Do not tell {names[(i + 1) % len(names)]}"
    prs.core_properties.author, prs.core_properties.title = "Berit Ostermark", "Ostermark, internal"
    if names:                                                 # where PowerPoint also writes them: the list of titles, the names of the sections, a picture of page 1
        for part in prs.part.package.iter_parts():
            if part.partname == "/docProps/app.xml":
                part._blob = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
                              'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"><TitlesOfParts><vt:vector size="1" baseType="lpstr"><vt:lpstr>'
                              f'{names[0]}</vt:lpstr></vt:vector></TitlesOfParts><Company>{names[1]}</Company></Properties>').encode("utf-8")
            elif str(part.partname).startswith("/docProps/thumbnail"):
                part._blob = b"A picture of page 1, " + names[2].encode("utf-8")
        ids = "".join(f'<p14:sldId id="{x.get("id")}"/>' for x in prs.slides._sldIdLst)
        prs.part._element.append(etree.fromstring(
            f'<p:extLst xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:ext uri="{{521415D9-36F7-43E2-AB2F-B90AF26B5E84}}"><p14:sectionLst '
            f'xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main"><p14:section name="{names[3]}" id="{{7A3C1F0E-1111-4222-8333-444455556666}}"><p14:sldIdLst>{ids}</p14:sldIdLst>'
            '</p14:section></p14:sectionLst></p:ext></p:extLst>'))
    prs.save(str(path))
    return path


def pages(d):
    """What a deck of the plain parts holds: a strip, a table, a chart, words, dates and tasks."""
    d.cover("The offer is right", "For the owners")
    p = d.page("The offer leaves EUR 135m for the owners", source="Letter of 4 November")
    top, low = p.body.rows(1, 2)
    p.numbers(top, ("EUR 176m", "Offer", "letter"), "-", ("EUR 41m", "Net debt", "October"), "=", ("EUR 135m", "Left", "for the owners"))
    a, b = low.cols(3, 2)
    p.table(a, [["Site", "Cost, EUR m"], ["Leeds", "3.1"], ["Hull", "4.2"], ["York", "5.3"], ["Total", "12.6"]], total=True)
    p.bullets(b, "The bank agrees", "No fee is due", head="What it rests on")
    p = d.page("Debt has fallen in each of the last four years", source="Accounts, October")
    a, b = p.body.cols(3, 2)
    p.bars(a, ["2023", "2024", "2025", "2026"], {"Net debt": [66, 58, 49, 41]}, title="Net debt, EUR m")
    p.panel(b, "Each store pays its own way", "The rent is fixed until 2031", head="Why it falls")
    p = d.page("The sale closes in June")
    top, low = p.body.rows(1, 1)
    p.timeline(top, ("12 May", "Bank agrees"), ("June", "Sale", "", "key"), ("July", "Debt is paid"))
    p.steps(low, ("5 May", "Send the letter", "CFO"), ("20 May", "Sign the lease", "COO"), ("1 June", "Tell the staff", "CEO"))
    return d


def _full(faults):
    return [f for f in faults if "empty" not in f and "fills only" not in f]


def _made(tmp_path, d):
    faults, _ = save(pages(d), tmp_path / "new.pptx")
    assert _full(faults) == [], faults
    return opened(tmp_path / "new.pptx")


# ----------------------------------------------------------------------------------------------------------- their look
@pytest.mark.parametrize("size", SIZES)
def test_a_deck_has_the_size_of_the_template_and_nothing_leaves_the_page(tmp_path, size):
    prs = _made(tmp_path, Deck(template=str(their_file(tmp_path / "their.pptx", size))))
    assert (prs.slide_width / 914400, prs.slide_height / 914400) == (pytest.approx(SIZES[size][0], abs=0.01), pytest.approx(SIZES[size][1], abs=0.01))
    assert len(prs.slides) == 4 and off_the_page(prs) == [] and faint(prs) == []
    assert all(words_over_words(s) == [] for s in prs.slides)


@pytest.mark.parametrize("size,least,most", [("4:3", 0.8, 1.05), ("screen", 0.99, 1.01), ("13.33 x 9", 1.05, 1.25)])
def test_the_type_grows_with_the_page(tmp_path, size, least, most):
    prs = _made(tmp_path, Deck(template=str(their_file(tmp_path / "their.pptx", size))))
    heading = named(prs.slides[1], "Heading")[0].shape.text_frame.paragraphs[0].runs[0].font.size.pt
    _made(tmp_path, Deck())
    usual = named(opened(tmp_path / "new.pptx").slides[1], "Heading")[0].shape.text_frame.paragraphs[0].runs[0].font.size.pt
    assert least * usual - 1 <= heading <= most * usual + 1


def test_colours_and_fonts_are_those_of_the_template(tmp_path):
    prs = _made(tmp_path, Deck(template=str(their_file(tmp_path / "their.pptx"))))
    slot = Colours(prs).slot
    assert (slot["accent1"], slot["dk2"], slot["lt1"]) == ("2B5DA8", "1B2A49", "FFFFFF")
    theme = next(r.target_part for r in prs.slide_master.part.rels.values() if r.reltype.endswith("/theme")).blob.decode("utf-8")
    assert re.findall(r"<a:(?:major|minor)Font>\s*<a:latin typeface=\"([^\"]*)", theme) == ["Georgia", "Georgia"]
    used = {r.font.name for sl in prs.slides for s in shapes(sl) if s.text for q in s.shape.text_frame.paragraphs for r in q.runs}
    assert used <= {None, "+mn-lt", "+mj-lt", "Georgia"}
    bars = next(c for sl in prs.slides for c in charts(sl))
    assert 'val="accent1"' in bars.part.blob.decode("utf-8") or "2B5DA8" in bars.part.blob.decode("utf-8")


def test_the_title_stands_where_the_template_has_it(tmp_path):
    path = their_file(tmp_path / "their.pptx")
    prs = Presentation(str(path))
    only = next(x for x in prs.slide_layouts if x.name == "Title Only")
    prs.slide_master.placeholders[0].left, prs.slide_master.placeholders[0].top = Inches(1.4), Inches(0.62)
    for ph in only.placeholders:
        if "TITLE" in str(ph.placeholder_format.type):
            ph.left, ph.top, ph.width, ph.height = Inches(1.4), Inches(0.62), Inches(10.4), Inches(0.9)
    prs.save(str(path))
    new = _made(tmp_path, Deck(template=str(path)))
    title = new.slides[1].shapes.title
    assert title.left / 914400 == pytest.approx(1.4, abs=0.1) and 0.5 <= title.top / 914400 <= 1.2
    first = min(s.y for s in shapes(new.slides[1]) if not s.shape.is_placeholder)
    assert first >= title.top / 914400 + 0.35


@pytest.mark.parametrize("dark", ["map", "ground"])
def test_on_a_dark_template_ink_and_paper_change_places(tmp_path, dark):
    prs = _made(tmp_path, Deck(template=str(their_file(tmp_path / "their.pptx", colors=DARK, dark=dark))))
    colours = Colours(prs)
    for slide in list(prs.slides)[1:]:
        ground = colours.page(slide)
        assert lum(ground) < 0.2
        for chart in charts(slide):                                                    # the names on the axis are words too
            for solid in chart._chartSpace.iterfind(".//" + qn("c:catAx") + "/" + qn("c:txPr") + "//" + qn("a:solidFill")):
                assert contrast(colours.hex(solid), ground) >= 4.5
    assert faint(prs) == []


@pytest.mark.parametrize("logo", [(11.2, 0.25, 1.6, 0.7), (11.2, 6.1, 1.7, 1.0), (0.4, 6.2, 1.6, 0.9)], ids=["top right", "bottom right", "bottom left"])
def test_nothing_is_drawn_over_their_logo(tmp_path, logo):
    path = their_file(tmp_path / "their.pptx", logo=logo)
    if logo[1] < 1:                                                                    # their title keeps clear of it as well
        prs = Presentation(str(path))
        for part in [prs.slide_master, *prs.slide_layouts]:
            for ph in part.placeholders:
                if "TITLE" in str(ph.placeholder_format.type) and "SUB" not in str(ph.placeholder_format.type):
                    ph.left, ph.top, ph.width, ph.height = Inches(0.6), Inches(0.4), Inches(10.2), Inches(0.9)
        prs.save(str(path))
    prs = _made(tmp_path, Deck(template=str(path)))
    held = [s for part in (prs.slide_master, *prs.slide_layouts) for s in part.shapes if s.name == "Their logo"]
    assert held, "their logo is gone"
    from types import SimpleNamespace as Seen
    mark = Seen(x=logo[0], y=logo[1], r=logo[0] + logo[2], b=logo[1] + logo[3])
    for n, slide in enumerate(prs.slides, 1):
        if n > 1:
            for s in shapes(slide):
                if s.shape.is_placeholder:                                              # its box may be wide: what counts are its words
                    s.r = min(s.r, s.x + max((D._wide(line, 24, True) for line in s.text.split("\n")), default=0) + 0.1) if s.text else s.x
                assert not crossing(s, mark), (n, s.name, s.text)


# ---------------------------------------------------------------------------------------------------- nothing of theirs
NAMES = ["Halvorsen Fisk", "Brambleton Dairy", "Quillfeather Ltd", "Osterhout Marine", "Zandvoort Bakkerij"]


def test_nothing_of_their_sixty_pages_is_in_the_new_file(tmp_path):
    path = their_file(tmp_path / "their.pptx", slides=60, names=NAMES)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    prs = _made(tmp_path, Deck(template=str(path)))
    assert len(prs.slides) == 4 and hashlib.sha256(path.read_bytes()).hexdigest() == before
    with zipfile.ZipFile(tmp_path / "new.pptx") as z:
        held = {n: z.read(n).decode("utf-8", "replace") for n in z.namelist()}
        assert len([n for n in held if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]) == 4 and len(held) == len(z.namelist())
    for word in [*NAMES, "Ostermark", "Berit", "Do not tell", "Old page"]:
        assert [n for n, text in held.items() if word in text] == [], word
    assert "sectionLst" not in held["ppt/presentation.xml"]                              # it would name pages that are gone


def test_a_path_with_spaces_and_arabic_letters_is_read_while_the_file_is_open(tmp_path):
    folder = tmp_path / "عروض الشركة 2026"
    folder.mkdir()
    path = their_file(folder / "قالب الشركة final.pptx")
    (folder / "~$قالب الشركة final.pptx").write_bytes(b"\x05Berit" + b"\0" * 160)       # PowerPoint has it open
    before = path.read_bytes()
    prs = _made(tmp_path, Deck(template=str(path)))
    assert Colours(prs).slot["accent1"] == "2B5DA8" and path.read_bytes() == before
    assert sorted(x.name for x in folder.iterdir()) == sorted(["قالب الشركة final.pptx", "~$قالب الشركة final.pptx"])


# --------------------------------------------------------------------------------------------------- files that are no use
def _damaged(path):
    path.write_bytes(their_file(path).read_bytes()[:9000])


def _locked(path):                                                                      # with a password it is another kind of file, with these words in it
    path.write_bytes(bytes.fromhex("D0CF11E0A1B11AE1") + b"\0" * 504 + "EncryptedPackage".encode("utf-16-le") + b"\0" * 2000)


def _workbook(path):
    from openpyxl import Workbook
    out = io.BytesIO()
    Workbook().save(out)
    path.write_bytes(out.getvalue())


BAD = {"their.pptx": {"missing": lambda path: None, "damaged": _damaged, "locked": _locked, "empty": lambda path: path.write_bytes(b""), "a workbook": _workbook, "words": lambda path: path.write_text("hello")},
       "their.ppt": {"old kind": lambda path: path.write_bytes(bytes.fromhex("D0CF11E0A1B11AE1") + b"\0" * 504 + "PowerPoint Document".encode("utf-16-le") + b"\0" * 2000)},
       "their.pdf": {"a pdf": lambda path: path.write_bytes(b"%PDF-1.7\n%%EOF\n")}}


@pytest.mark.parametrize("name,make", [(n, m) for n, kinds in BAD.items() for m in kinds.values()], ids=[k for kinds in BAD.values() for k in kinds])
def test_a_file_that_is_no_use_is_one_plain_sentence(tmp_path, name, make):
    make(tmp_path / name)
    with pytest.raises(ValueError) as said:
        Deck(template=str(tmp_path / name))
    told = str(said.value)
    assert name in told and "\n" not in told and len(told.replace(str(tmp_path), "")) < 260
    assert re.search(r"(?i)\b(save|open|give|send|export|remove|check|leave)\b", told), told           # what to do
    assert not re.search(r"(?i)zip|traceback|package|exception|KeyError", told), told


def test_a_template_of_the_kind_potx_is_read_or_refused_in_one_sentence(tmp_path):
    usual, path = their_file(tmp_path / "their.pptx"), tmp_path / "their.potx"
    with zipfile.ZipFile(usual) as a, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as b:
        for n in a.namelist():
            data = a.read(n)
            b.writestr(n, data.replace(b"presentationml.presentation.main+xml", b"presentationml.template.main+xml") if n == "[Content_Types].xml" else data)
    try:
        d = Deck(template=str(path))
    except ValueError as e:
        assert "their.potx" in str(e) and "\n" not in str(e) and ".pptx" in str(e)
        return
    prs = _made(tmp_path, d)
    assert Colours(prs).slot["accent1"] == "2B5DA8"
    with zipfile.ZipFile(tmp_path / "new.pptx") as z:                                  # a presentation, or PowerPoint opens it as a template
        assert b"presentationml.presentation.main+xml" in z.read("[Content_Types].xml")


# ---------------------------------------------------------------------------------------------------------------- a wall
def test_the_type_for_a_wall_can_be_read_from_afar(tmp_path):
    d = Deck(paper="wall")
    p = d.page("Two sites save the most", source="Accounts, October")
    a, b = p.body.cols(1, 1)
    p.bars(a, ["Leeds", "Hull", "York"], {"Saving": [4.1, 3.2, 1.0]}, title="Saving, EUR m")
    p.bullets(b, "Leeds is ready", "Hull needs a year", "York waits")
    p = d.page("The sale closes in June", source="Letter of 4 November")
    top, low = p.body.rows(1, 1)
    p.numbers(top, ("EUR 176m", "Offer"), ("EUR 41m", "Net debt"))
    p.table(low, [["Site", "Cost"], ["Leeds", "3.1"], ["Hull", "4.2"]])
    faults, _ = save(d, tmp_path / "wall.pptx")
    assert _full(faults) == [], faults
    prs = opened(tmp_path / "wall.pptx")
    assert prs.slide_width > prs.slide_height and off_the_page(prs) == []               # a wall is no sheet of paper
    small = []
    for slide in prs.slides:
        for s in shapes(slide):
            frames = [c.text_frame for c in s.shape.table.iter_cells()] if getattr(s.shape, "has_table", False) and s.shape.has_table else [s.shape.text_frame] if s.text and s.name != "Source" and not s.shape.is_placeholder else []
            small += [(r.text, r.font.size.pt) for f in frames for q in f.paragraphs for r in q.runs if r.text.strip() and r.font.size is not None and r.font.size.pt < 24]
    assert small == []


# ------------------------------------------------------------------------------------------------- two decks in one script
def _places(prs):
    return [(s.name, round(s.x, 2), round(s.y, 2), round(s.w, 2), round(s.h, 2), s.text) for sl in prs.slides for s in shapes(sl)]


@pytest.mark.parametrize("first", [{"paper": "wall"}, {"paper": "A4"}, {"rtl": True}, {"template": "dark"}, {"font": "Courier New"}], ids=["wall", "A4", "right to left", "template", "wide letters"])
def test_the_second_deck_of_a_script_has_its_own_sizes(tmp_path, first):
    alone = _places(_made(tmp_path, Deck()))
    if first.get("template"):
        first = {"template": str(their_file(tmp_path / "their.pptx", "4:3", colors=DARK, dark="map"))}
    save(pages(Deck(**first)), tmp_path / "first.pptx")
    assert _places(_made(tmp_path, Deck())) == alone


def test_two_decks_made_at_once_have_their_own_sizes(tmp_path):
    script = textwrap.dedent('''
        import sys; sys.path[:0] = [%r, %r]
        from deck import Deck
        d = Deck(**{"paper": sys.argv[1]} if sys.argv[1] else {})
        for i in range(12):
            p = d.page("Leeds loses money in every year", source="Accounts, June")
            a, b = p.body.cols(2, 1)
            p.bars(a, ["2024", "2025", "2026"], {"Loss": [2, 3, 5]}, title="Loss, EUR m")
            p.bullets(b, "Rent rose", "Orders moved", head="Why")
        d.save(sys.argv[2])
    ''') % (str(APP / "defaults" / "skills" / "slides"), str(APP))
    jobs = [(subprocess.Popen([sys.executable, "-c", script, paper, str(tmp_path / f"{name}.pptx")], cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True), name) for paper, name in (("A4", "sheet"), ("", "screen"))]
    for job, _ in jobs:
        said = job.communicate(timeout=80)[0]
        assert job.returncode == 0, said
    assert [round(opened(tmp_path / f"{n}.pptx").slide_width / 914400, 2) for n in ("sheet", "screen")] == [8.27, 13.33]
    assert all(off_the_page(opened(Path(tmp_path) / f"{n}.pptx")) == [] for n in ("sheet", "screen"))
