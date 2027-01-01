"""A sentence replaced in a Word letter or on a slide keeps the look of its words, round 12 of the hunt: "We meet on **Monday 4 May**",
sent again with another date, lost its bold date, and "**Please note:** the door is locked at 18:00." went bold from end to end."""
import docx
import pytest
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pptx import Presentation

from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.agent import word_text as WT

MEET = ["We meet on ", "**Monday 4 May**", " from 9:00 to 13:00."]
NOTE = ["**Please note: **", "the door is locked at 18:00."]


def _fill(p, parts):
    for t in parts:
        r = p.add_run()
        r.text = t.replace("**", "")
        r.font.bold = True if t.startswith("**") else None


def _marked(runs) -> str:
    """The words of a paragraph, those in bold between stars."""
    out = []
    for r in runs:
        if r.text and out and out[-1][1] == bool(r.font.bold):
            out[-1][0] += r.text
        elif r.text:
            out.append([r.text, bool(r.font.bold)])
    return "".join(f"**{t}**" if b else t for t, b in out)


def _word(tmp_path, build, new, find="") -> object:
    d = docx.Document()
    p = d.add_paragraph()
    build(p)
    d.save(tmp_path / "a.docx")
    find = find or WT.text_of(p._p)
    said, bad = O.edit_office_file(str(tmp_path / "a.docx"), [{"op": "replace_text", "find": find, "replace": new}], in_place=True)
    assert not bad and "1 place(s)" in said, said
    return docx.Document(tmp_path / "a.docx").paragraphs[0]


@pytest.mark.parametrize("parts, want", [
    (MEET, "We meet on **Tuesday 5 May** from 9:00 to 13:00."),
    (MEET, "We meet on **Friday 8 June** from 10:00 to 14:30."),
    (NOTE, "**Please note: **the door is locked at 17:00."),
    (NOTE, "**Please note: **nobody may park in the yard tonight."),
    (NOTE, "**Please note: **all of the door is locked at 18:00."),                              # words put in lean on what follows
    (["Pay by ", "**Monday**", "."], "Pay by **Monday morning**."),                               # or on what is before them
    (MEET, "We meet on **Monday** from 9:00 to 13:00."),
    (["Total: ", "**EGP 12,500.50**", " net"], "Total: **EGP 12,900.50** net"),
    (["The ", "**con**", "tract ends"], "The contact ends"),                                      # never a cut inside a word
    (["**Name:**", " Ahmed Ali"], "**Name:** Sara Nabil"),
    (["نجتمع يوم ", "**الاثنين ٤ مايو**", " من ٩:٠٠."], "نجتمع يوم **الثلاثاء ٥ مايو** من ٩:٠٠."),
    (["يُرجى ", "**الحُضورُ**", " مبكرًا"], "يُرجى **الوُصولُ** مبكرًا"),
    (MEET, "Bring your pass."), (["**Note** ", "this now."], "**Bring your pass.**"),              # no word in common: as the first letter
    (MEET, "We meet on **Monday 4 May** from 9:00 to 13:00."),
])
def test_the_words_that_stay_keep_their_look(tmp_path, parts, want):
    new = want.replace("**", "")
    assert _marked(_word(tmp_path, lambda p: _fill(p, parts), new).runs).replace("** ", "**") == want.replace("** ", "**")
    s = Presentation()
    _fill(s.slides.add_slide(s.slide_layouts[6]).shapes.add_textbox(0, 0, 5000000, 900000).text_frame.paragraphs[0], parts)
    s.save(tmp_path / "a.pptx")
    O.edit_office_file(str(tmp_path / "a.pptx"), [{"op": "replace_text", "find": "".join(parts).replace("**", ""), "replace": new}], in_place=True)
    runs = Presentation(tmp_path / "a.pptx").slides[0].shapes[0].text_frame.paragraphs[0].runs
    assert _marked(runs).replace("** ", "**") == want.replace("** ", "**")


def test_stars_ask_for_bold_as_before(tmp_path):
    assert _marked(_word(tmp_path, lambda p: _fill(p, MEET), "We meet **on** Tuesday 5 May from 9:00 to 13:00.").runs) == "We meet **on** Tuesday 5 May from 9:00 to 13:00."


def test_tabs_and_line_breaks_stay(tmp_path):
    p = _word(tmp_path, lambda p: _fill(p, ["**Date**", "\t4 May\nRoom ", "**12**"]), "Date\t5 May\nRoom 14")
    assert p.text == "Date\t5 May\nRoom 14" and _marked(p.runs) == "**Date**\t5 May\nRoom **14**"


def test_a_link_a_field_and_a_note_mark_stay_where_they_are(tmp_path):
    def el(tag, text="", **attrs):
        x = OxmlElement(f"w:{tag}")
        if text:
            x.text = text
        for k, v in attrs.items():
            x.set(qn(f"w:{k}"), v)
        return x

    def build(p):
        p.add_run("See ")
        link, r = el("hyperlink", anchor="x"), el("r")
        r.append(el("t", "our site"))
        link.append(r)
        p._p.append(link)
        p.add_run(" for the fee")
        p.add_run()._r.append(el("footnoteReference", id="2"))
        p.add_run(", page ")
        for x in (el("fldChar", fldCharType="begin"), el("instrText", " PAGE "), el("fldChar", fldCharType="separate"), el("t", "3"), el("fldChar", fldCharType="end")):
            p.add_run()._r.append(x)
        p.add_run(" of 9")
    p = _word(tmp_path, build, "See our site today for the fee, page 3 of 10")
    seen = [(WT.run_text(r) or next((x.tag.rpartition("}")[2] for x in r), ""), r.getparent().tag.rpartition("}")[2]) for r in WT.runs(p._p)]
    assert seen == [("See ", "p"), ("our site", "hyperlink"), (" today for the fee", "p"), ("footnoteReference", "p"), (", page ", "p"), ("fldChar", "p"),
                    ("instrText", "p"), ("fldChar", "p"), ("3", "p"), ("fldChar", "p"), (" of 10", "p")]


RAISED = [(["We meet on 1", "^st", " May"], "We meet on 2nd May"), (["the 3", "^rd", " of May and the 4", "^th", " of June"], "the 5th of May and the 6th of June"),
          (["We meet on 1", "^st", " May"], "We meet on 1st sunny May"), (["We meet on 1", "^st"], "We meet on 1st morning"), (["٥", "^م", " في مايو"], "٦ في مايو")]


@pytest.mark.parametrize("parts, new", RAISED)
def test_no_digit_is_raised_with_the_letters_after_it(tmp_path, parts, new):
    def up(p):
        for t in parts:
            r = p.add_run(t.lstrip("^"))
            r.font.superscript = True if t[0] == "^" else None
    runs = [(r.text, bool(r.font.superscript)) for r in _word(tmp_path, up, new).runs if r.text]
    assert "".join(t for t, _ in runs) == new and not any(t.strip("stndrhم") for t, raised in runs if raised)
    s = Presentation()
    p = s.slides.add_slide(s.slide_layouts[6]).shapes.add_textbox(0, 0, 5000000, 900000).text_frame.paragraphs[0]
    for t in parts:
        r = p.add_run()
        r.text = t.lstrip("^")
        if t[0] == "^":
            r._r.get_or_add_rPr().set("baseline", "30000")
    s.save(tmp_path / "a.pptx")
    O.edit_office_file(str(tmp_path / "a.pptx"), [{"op": "replace_text", "find": "".join(parts).replace("^", ""), "replace": new}], in_place=True)
    runs = Presentation(tmp_path / "a.pptx").slides[0].shapes[0].text_frame.paragraphs[0].runs
    assert "".join(r.text for r in runs) == new and not any(r.text.strip("stndrhم") for r in runs if r._r.rPr is not None and r._r.rPr.get("baseline"))


ALI, MAY = ("Write to ", "ali@nile.example", "mailto:ali@nile.example", " by Friday."), ("Book at ", "www.nile.example/may", "http://www.nile.example/may", " until 4 May.")


@pytest.mark.parametrize("parts, find, new, want, said", [
    (ALI, "", "Write to mona@nile.example by Friday.", ("mona@nile.example", "mailto:mona@nile.example"), "goes to mailto:mona@nile.example now"),
    (MAY, "", "Book at www.nile.example/june until 4 June.", ("www.nile.example/june", "http://www.nile.example/june"), "goes to http://www.nile.example/june now"),
    (MAY, MAY[1], "www.nile.example/june", ("www.nile.example/june", "http://www.nile.example/june"), "goes to"),                     # the address alone
    (ALI, "", "Write to the office by Friday.", None, "'the office' is no link any more: it went to mailto:ali@nile.example"),
    (("Call ", "0100 123 4567", "tel:+201001234567", " today."), "", "Call 0111 222 3333 today.", None, "no link any more"),
    (ALI, "", "Write to ali@nile.example by Monday.", ALI[1:3], ""),
    (("See ", "our site", "http://www.nile.example", " in May."), "", "See our shop in June.", ("our shop", "http://www.nile.example"), ""),
])
def test_a_link_goes_to_the_address_it_shows(tmp_path, parts, find, new, want, said):
    before, text, url, after = parts
    step = {"op": "replace_text", "find": find or before + text + after, "replace": new}

    def build(p, d):
        p.add_run(before)
        link, r, t = OxmlElement("w:hyperlink"), OxmlElement("w:r"), OxmlElement("w:t")
        link.set(qn("r:id"), d.part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True))
        t.text = text
        r.append(t)
        link.append(r)
        p._p.append(link)
        p.add_run(after)
    d = docx.Document()
    build(d.add_paragraph(), d)
    d.save(tmp_path / "a.docx")
    told, bad = O.edit_office_file(str(tmp_path / "a.docx"), [step], in_place=True)
    p = docx.Document(tmp_path / "a.docx").paragraphs[0]
    assert not bad and [(h.text, h.address) for h in p.hyperlinks] == [x for x in [want] if x] and (said or "1 place(s)") in told
    assert p.text == (before + new + after if find else new) and ("link" in told.split("1 place(s)")[1].split("\n")[0]) == bool(said)
    s = Presentation()
    q = s.slides.add_slide(s.slide_layouts[6]).shapes.add_textbox(0, 0, 5000000, 900000).text_frame.paragraphs[0]
    for x, to in ((before, None), (text, url), (after, None)):
        r = q.add_run()
        r.text = x
        r.hyperlink.address = to
    s.save(tmp_path / "a.pptx")
    told, bad = O.edit_office_file(str(tmp_path / "a.pptx"), [step], in_place=True)
    runs = Presentation(tmp_path / "a.pptx").slides[0].shapes[0].text_frame.paragraphs[0].runs
    assert not bad and [(r.text, r.hyperlink.address) for r in runs if r.hyperlink.address] == [x for x in [want] if x] and (said or "1 place(s)") in told


def test_an_address_in_a_table_cell_takes_its_link_along(tmp_path):
    d = docx.Document()
    p = d.add_table(rows=2, cols=2).rows[1].cells[1].paragraphs[0]
    link, r, t = OxmlElement("w:hyperlink"), OxmlElement("w:r"), OxmlElement("w:t")
    link.set(qn("r:id"), d.part.relate_to(ALI[2], "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True))
    t.text = ALI[1]
    r.append(t)
    link.append(r)
    p._p.append(link)
    d.save(tmp_path / "a.docx")
    told, _ = O.edit_office_file(str(tmp_path / "a.docx"), [{"op": "set_table_cell", "table": 1, "row": 2, "column": 2, "text": "mona@nile.example"}], in_place=True)
    p = docx.Document(tmp_path / "a.docx").tables[0].rows[1].cells[1].paragraphs[0]
    assert [(h.text, h.address) for h in p.hyperlinks] == [("mona@nile.example", "mailto:mona@nile.example")] and "goes to mailto:mona@nile.example now" in told


def test_a_slide_link_that_leads_nowhere_stops_no_edit(tmp_path):
    s = Presentation()
    p = s.slides.add_slide(s.slide_layouts[6]).shapes.add_textbox(0, 0, 5000000, 900000).text_frame.paragraphs[0]
    for x in ALI[:2]:
        p.add_run().text = x
    p.runs[1].hyperlink.address = ALI[2]
    p.runs[1]._r.rPr.hlinkClick.set(qn("r:id"), "rId99")
    s.save(tmp_path / "a.pptx")
    step = {"op": "replace_text", "find": ALI[0] + ALI[1], "replace": "Write to mona@nile.example"}
    told, bad = O.edit_office_file(str(tmp_path / "a.pptx"), [step], in_place=True)
    assert not bad and "1 place(s)" in told, told


FORM, SHOP = ("https://forms.example/abc123",) * 2, ("www.nile.example/shop/offers", "https://www.nile.example/shop/offers")


@pytest.mark.parametrize("was, new, goes", [
    (FORM, "booking form", FORM[1]), (FORM, "Booking.", FORM[1]), (FORM, "نموذج الحجز", FORM[1]), (FORM, "form 12.5", FORM[1]), (FORM, "offer.pdf", FORM[1]),
    (SHOP, "nile.example/shop…", SHOP[1]), (SHOP, "www.nile.example/shop...", SHOP[1]), (SHOP, "nile.example", SHOP[1]), (SHOP, "https://www.nile.example/", SHOP[1]),
    (SHOP, "www.nile.example/shop/june", "https://www.nile.example/shop/june"), (SHOP, "giza.example", "https://giza.example"),
    (("nile.example/shop…", SHOP[1]), "giza.example/x", "https://giza.example/x"),                       # was cut short: another address all the same
    (("nile.example.org", "https://nile.example.org"), "nile.example", "https://nile.example"),          # another site, not its beginning
    (ALI[1:3], "Reception.", None),                                                                      # a mail link goes nowhere, not to http://Reception.
])
def test_a_web_link_stays_under_words_and_under_its_address_cut_short(tmp_path, was, new, goes):
    text, url = was

    def put(p, part):
        link, r, t = OxmlElement("w:hyperlink"), OxmlElement("w:r"), OxmlElement("w:t")
        link.set(qn("r:id"), part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True))
        t.text = text
        r.append(t)
        link.append(r)
        p._p.append(link)

    def places(d):
        return [d.paragraphs[0], d.sections[0].header.paragraphs[0], d.sections[0].footer.paragraphs[0], d.tables[0].cell(0, 1).paragraphs[0]]
    d = docx.Document()
    d.add_paragraph()
    d.add_table(rows=1, cols=2)
    for p in places(d):
        put(p, p.part)
    d.save(tmp_path / "a.docx")
    cell = {"op": "set_table_cell", "table": 1, "row": 1, "column": 2, "text": new}
    told, bad = O.edit_office_file(str(tmp_path / "a.docx"), [cell, {"op": "replace_text", "find": text, "replace": new}], in_place=True)
    want = [(new, goes)] if goes else []
    d = docx.Document(tmp_path / "a.docx")
    assert not bad and [[(h.text, h.address) for h in p.hyperlinks] for p in places(d)] == [want] * 4 and [p.text for p in places(d)] == [new] * 4
    assert (f"goes to {goes} now" in told) == (goes not in (url, None)) and ("no link any more" in told) == (goes is None)
    s = Presentation()
    r = s.slides.add_slide(s.slide_layouts[6]).shapes.add_textbox(0, 0, 5000000, 900000).text_frame.paragraphs[0].add_run()
    r.text, r.hyperlink.address = text, url
    s.save(tmp_path / "a.pptx")
    O.edit_office_file(str(tmp_path / "a.pptx"), [{"op": "replace_text", "find": text, "replace": new}], in_place=True)
    runs = Presentation(tmp_path / "a.pptx").slides[0].shapes[0].text_frame.paragraphs[0].runs
    assert [(r.text, r.hyperlink.address) for r in runs] == [(new, goes)]
