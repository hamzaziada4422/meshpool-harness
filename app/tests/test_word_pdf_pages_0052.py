"""What a demanding reader sees on the page of a Word or PDF file that make_document and make_pdf wrote: a letter's
address keeps its lines, a list goes on counting after a sub-point, no Markdown marks are printed, no asterisk of a
sum is lost, table words stay whole, figures line up. Found by looking at every page of 24 files (letter, CV,
contract, report, minutes, invoice, Arabic letter, form, comparison table and more). No model calls."""
from __future__ import annotations

import re

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

from meshpool_harness.agent import office_mcp_server as O

BOTH = pytest.mark.parametrize("kind", ["docx", "pdf"])
MARGIN = 2 / 2.54 * 72                                     # make_pdf's page margin, in points


@pytest.fixture(autouse=True)
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setenv("MH_CLARITY", "0")
    monkeypatch.setenv("LANG", "en_GB.UTF-8")
    return tmp_path


def make(proj, kind, md, **kw):
    msg, err = (O.make_document if kind == "docx" else O.make_pdf)(md, f"out.{kind}", **kw)
    assert not err, msg
    return proj / f"out.{kind}"


def words(path):
    """[(page, x0, bottom, x1, top, word)] in reading order, from the characters drawn on each page (points). A raised or
    lowered figure (m2, H2O) belongs to its word."""
    import pypdfium2 as pdfium
    out = []
    doc = pdfium.PdfDocument(str(path))
    for n, page in enumerate(doc):
        tp = page.get_textpage()
        cur = None
        for i in range(tp.count_chars()):
            ch = tp.get_text_range(i, 1)
            if not ch.strip():
                cur = None
                continue
            l, b, r, t = tp.get_charbox(i, loose=True)
            if cur and abs(cur[2] - b) < 5.5 and l - cur[3] < 3 and l >= cur[1] - 1:
                cur[3], cur[4], cur[5] = r, max(cur[4], t), cur[5] + ch
            else:
                cur = [n, l, b, r, t, ch]
                out.append(cur)
    doc.close()
    return out


def lines(path):
    """The text lines a reader sees, top to bottom: the words of one baseline joined."""
    if path.suffix == ".docx":
        d, out = Document(str(path)), []
        for p in d.element.body.iter(qn("w:p")):
            text = "".join("\n" if e.tag == qn("w:br") else (e.text or "") for e in p.iter(qn("w:t"), qn("w:br")))
            out += [x.strip() for x in text.split("\n")]
        return [x for x in out if x]
    rows = []
    for w in words(path):
        if rows and rows[-1][0] == w[0] and abs(rows[-1][1] - w[2]) < 3:
            rows[-1][2].append(w[5])
        else:
            rows.append([w[0], w[2], [w[5]]])
    return [" ".join(r[2]) for r in rows]


def text(path):
    return re.sub(r"\s+", " ", " ".join(lines(path)))


def at(path, word):
    hit = next((w for w in words(path) if word in w[5]), None)
    assert hit, (word, lines(path))
    return hit


def images(path):
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    doc = pdfium.PdfDocument(str(path))
    out = []
    for page in doc:
        for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]):
            out.append((o.get_bounds if hasattr(o, "get_bounds") else o.get_pos)())
    doc.close()
    return out


def picture(proj, size=(1200, 700)):
    from PIL import Image
    Image.new("RGB", size, "#14304F").save(proj / "site.png")


# ---------- lines -------------------------------------------------------------------------------------------------

LETTER = ("Harbour & Lane Ltd\n14 Quay Street\nBristol BS1 4DB\n\n23 December 2026\n\nMs Amina Farouk\nHead of Facilities\n"
          "Northgate College\n\nDear Ms Farouk,\n\nThank you for meeting us.\n\nYours sincerely,\n\n\n\nDaniel Reed\nDirector\n")


def test_pdf_letter_keeps_the_address_lines(proj):
    got = lines(make(proj, "pdf", LETTER))
    for want in ("Harbour & Lane Ltd", "14 Quay Street", "Bristol BS1 4DB", "Head of Facilities", "Director"):
        assert want in got, got


def test_pdf_arabic_letter_keeps_the_address_lines(proj):
    f = make(proj, "pdf", "شركة النيل للتجارة\n١٢ شارع التحرير، القاهرة\n\nتحية طيبة وبعد،\n")
    assert len(lines(f)) == 3, lines(f)


def test_pdf_labelled_lines_stay_on_their_own_lines(proj):
    md = "**Invoice number:** INV-0148\n**Invoice date:** 23 December 2026\n**Due date:** 22 January 2027\n"
    got = lines(make(proj, "pdf", md))
    assert got == ["Invoice number: INV-0148", "Invoice date: 23 December 2026", "Due date: 22 January 2027"]


@BOTH
def test_a_hard_wrapped_paragraph_is_one_paragraph(proj, kind):
    """Text typed with a line end every 75 characters is one paragraph, not a stack of half lines."""
    md = ("The team has since won one of the two customers back on a two year contract\n"
          "and expects the second to follow in the spring, when its present agreement\nwith the cheaper supplier ends.\n")
    f = make(proj, kind, md)
    if kind == "docx":
        got = [p.text for p in Document(str(f)).paragraphs if p.text.strip()]
        assert len(got) == 1 and "\n" not in got[0], got
    else:
        assert "contract and" in lines(f)[0] or "contract and" in text(f)
        assert len(lines(f)) == 2, lines(f)


def test_word_address_block_is_set_tight(proj):
    """An address is one block: its lines have no paragraph space between them."""
    d = Document(str(make(proj, "docx", LETTER)))
    ps = [p for p in d.paragraphs if p.text.strip()]
    first = ps[0]
    if "14 Quay Street" in first.text:                     # line breaks inside one paragraph
        return
    gap = first.paragraph_format.space_after
    assert gap is not None and gap.pt <= 1, (first.text, gap)


@BOTH
def test_a_letter_leaves_room_to_sign(proj, kind):
    """The empty lines typed between "Yours sincerely," and the name are the space for the signature."""
    f = make(proj, kind, LETTER)
    if kind == "pdf":
        assert at(f, "sincerely")[2] - at(f, "Daniel")[4] >= 24
        return
    ps = Document(str(f)).paragraphs
    a = next(i for i, p in enumerate(ps) if "sincerely" in p.text)
    b = next(i for i, p in enumerate(ps) if "Daniel" in p.text)
    room = [x.pt for x in (ps[a].paragraph_format.space_after, ps[b].paragraph_format.space_before) if x is not None]
    assert b - a >= 3 or sum(room) >= 24


# ---------- lists -------------------------------------------------------------------------------------------------

BREAKS = {"sub-points": "   - Late sums carry interest.\n   - Disputed sums may be held back.\n",
          "a paragraph": "\n   The bank line is not used.\n\n", "a picture": "   ![Layout](site.png)\n",
          "code": "\n   ```bash\n   ./install.sh\n   ```\n\n", "a sub-list": "   1. In writing.\n   2. By email.\n"}


def numbers(path, items):
    """The number each of these list items shows."""
    if path.suffix == ".pdf":
        ws, out = words(path), []
        for item in items:
            w = at(path, item)
            near = [x for x in ws if x[0] == w[0] and x[3] <= w[1] + 1 and abs(x[2] - w[2]) < 6]
            out.append(int(re.sub(r"\D", "", near[-1][5]) or 0) if near else None)
        return out
    d = Document(str(path))
    num = d.part.numbering_part.element
    start = {}
    for n in num.findall(qn("w:num")):
        s = n.find(f"{qn('w:lvlOverride')}/{qn('w:startOverride')}")
        start[n.get(qn("w:numId"))] = int(s.get(qn("w:val"))) if s is not None else 1
    count, shown = {}, {}
    for p in d.paragraphs:
        npr = p._p.pPr.numPr if p._p.pPr is not None else None
        if npr is None or npr.numId is None or (npr.ilvl is not None and npr.ilvl.val):
            continue
        k = str(npr.numId.val)
        count[k] = count.get(k, start.get(k, 1) - 1) + 1
        shown[p.text] = count[k]
    return [next((n for t, n in shown.items() if item in t), None) for item in items]


@BOTH
@pytest.mark.parametrize("what", list(BREAKS))
def test_a_numbered_list_goes_on_counting_after(proj, kind, what):
    picture(proj, (300, 100))
    f = make(proj, kind, f"1. Alpha step.\n2. Bravo step.\n{BREAKS[what]}3. Charlie step.\n")
    assert numbers(f, ["Alpha", "Bravo", "Charlie"]) == [1, 2, 3]


@BOTH
def test_a_list_that_starts_at_five_shows_five(proj, kind):
    f = make(proj, kind, "Points one to four are agreed.\n\n5. Echo step.\n6. Foxtrot step.\n")
    assert numbers(f, ["Echo", "Foxtrot"]) == [5, 6]


@BOTH
def test_two_lists_with_prose_between_each_start_at_one(proj, kind):
    f = make(proj, kind, "1. Alpha step.\n2. Bravo step.\n\nThen, in May:\n\n1. Charlie step.\n2. Delta step.\n")
    assert numbers(f, ["Alpha", "Bravo", "Charlie", "Delta"]) == [1, 2, 1, 2]


def test_pdf_sub_points_are_indented(proj):
    f = make(proj, "pdf", "- Alpha\n  - Bravo\n- Charlie\n")
    assert at(f, "Bravo")[1] > at(f, "Alpha")[1] + 6
    assert abs(at(f, "Charlie")[1] - at(f, "Alpha")[1]) < 1


def test_pdf_arabic_list_numbers_stand_on_the_right(proj):
    f = make(proj, "pdf", "الشروط:\n\n1. التسليم خلال أسبوع\n2. الدفع خلال شهر\n")
    ws = words(f)
    # right to left, the dot of "2." stands on the left of the number, as Word sets it
    n = next(w for w in ws if re.fullmatch(r"\.?[2٢][.)]?", w[5]))
    assert n[1] > max(w[1] for w in ws if w is not n and abs(w[2] - n[2]) < 6), ws


@BOTH
def test_a_task_list_shows_boxes(proj, kind):
    got = text(make(proj, kind, "- [x] I have read the handbook\n- [ ] I need a parking space\n"))
    assert "[x]" not in got and "[ ]" not in got, got
    assert re.search(r"[☒☑✓✔]\s*I have read", got) and re.search(r"☐\s*I need", got), got


# ---------- marks in the text ------------------------------------------------------------------------------------

@BOTH
@pytest.mark.parametrize("md,want", [
    ("The area is 5 * 3 * 2 metres.", "The area is 5 * 3 * 2 metres."),          # a sum lost its signs
    ("Use a*b*c here.", "Use a*b*c here."),
    ("It __must__ be _saved_ first.", "It must be saved first."),
    ("Open my_config_file.yaml now.", "Open my_config_file.yaml now."),
    ("This is ***urgent*** today.", "This is urgent today."),
    ("The ~~old~~ new price.", "The old new price."),
    ("\\* Prices exclude VAT.", "* Prices exclude VAT."),
    ("Water is H<sub>2</sub>O, area 3 m<sup>2</sup>.", "Water is H2O, area 3 m2."),
    ("First line.<br>Second line.", "First line. Second line."),
    ("See <https://example.com/a> for more.", "See https://example.com/a for more."),
    ("Kept.\n\n<!-- a note to self -->", "Kept."),
])
def test_marks_are_read_not_printed(proj, kind, md, want):
    assert text(make(proj, kind, "Hello there.\n\n" + md)) == "Hello there. " + want


@BOTH
def test_a_rule_line_is_not_printed_as_dashes(proj, kind):
    assert "---" not in text(make(proj, kind, "Part one.\n\n---\n\nPart two.\n"))


@BOTH
def test_a_footnote_is_a_note_not_its_code(proj, kind):
    f = make(proj, kind, "Sales were USD 41m.[^1]\n\nMore text.\n\n[^1]: Unaudited management accounts.\n")
    assert "[^1]" not in text(f), text(f)
    if kind == "pdf" or "Unaudited" in text(f):
        assert "Unaudited management accounts." in text(f)
    else:                                                  # a real Word footnote lives in its own part
        import zipfile
        assert "Unaudited" in zipfile.ZipFile(f).read("word/footnotes.xml").decode()


# ---------- tables -----------------------------------------------------------------------------------------------

@BOTH
@pytest.mark.parametrize("rule", ["|--|--|", "|:-:|--:|", "|-|-|", "| :-- | --: |"])
def test_a_table_with_a_short_divider_is_a_table(proj, kind, rule):
    got = text(make(proj, kind, f"| Item | Price |\n{rule}\n| Desk | 120 |\n"))
    assert "|" not in got and "Desk" in got, got


@BOTH
def test_a_cell_with_a_pipe_or_a_line_break(proj, kind):
    got = lines(make(proj, kind, "| Item | Note |\n|---|---|\n| A \\| B | one<br>two |\n"))
    assert "\\" not in " ".join(got) and "<br>" not in " ".join(got), got
    assert "A | B" in " ".join(got), got


INVOICE = ("| Description | Qty | Amount |\n|---|---:|---:|\n| Consumer unit | 1 | £620.00 |\n"
           "| Panel lights | 12 | £1,582.00 |\n| **Total due** | | **£2,202.00** |\n")


def test_pdf_figures_line_up_on_the_right(proj):
    f = make(proj, "pdf", INVOICE)
    ends = [at(f, x)[3] for x in ("£620.00", "£1,582.00", "£2,202.00")]
    assert max(ends) - min(ends) < 1.5, ends


def test_word_follows_the_alignment_the_table_asks_for(proj):
    d = Document(str(make(proj, "docx", "| Item | Status |\n|---|:---:|\n| Desk | Ready |\n")))
    assert d.tables[0].cell(1, 1).paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER


def test_pdf_table_header_is_bold(proj):
    import pypdf
    fonts = {}
    f = make(proj, "pdf", INVOICE)
    pypdf.PdfReader(str(f)).pages[0].extract_text(
        visitor_text=lambda t, cm, tm, fd, sz: fonts.__setitem__(t.strip(), (fd or {}).get("/BaseFont", "")) if t.strip() else None)
    assert "Bold" in str(fonts.get("Description")), fonts


WIDE = ("| Supplier | Country | Price per unit | Lead time (days) | Minimum order | Payment terms | Quality score | "
        "Certification | Contact |\n" + "|---" * 9 + "|\n"
        "| Shenzhen Brightway Manufacturing | China | $4.20 | 45 | 5,000 | 30% deposit, 70% on shipment | 8.1/10 | ISO 9001 "
        "| sales@brightway-manufacturing.example.com |\n"
        "| Porto Fixings | Portugal | $5.60 | 12 | 250 | 45 days | 9.2/10 | ISO 14001 | hello@portofixings.example.com |\n")


def test_pdf_wide_table_breaks_no_word(proj):
    got = {w[5] for w in words(make(proj, "pdf", WIDE))}
    want = {"Supplier", "Country", "Price", "Minimum", "Payment", "Quality", "Certification", "Shenzhen", "Manufacturing",
            "China", "Portugal", "$4.20", "shipment", "8.1/10"}
    assert not want - got, sorted(want - got)


def test_word_wide_table_breaks_no_word(proj):
    """Each column is wide enough for its longest word at the size it is set in (Word's cells: 5.5 pt of padding)."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    d = Document(str(make(proj, "docx", WIDE)))
    bad = []
    for col in d.tables[0].columns:
        for c in col.cells:
            size = next((r.font.size.pt for r in c.paragraphs[0].runs if r.font.size), 11.0)
            longest = max((w for w in c.text.split() if "@" not in w), key=len, default="")
            if stringWidth(longest, "Helvetica", size) * 0.92 + 11 > col.width.pt:       # Calibri is a little narrower
                bad.append((longest, round(col.width.pt)))
    assert not bad, bad


@BOTH
def test_columns_are_as_wide_as_their_text_needs(proj, kind):
    """A "#" column is narrow and the column of sentences is wide, not all the same."""
    f = make(proj, kind, "| # | Action | Owner |\n|---|---|---|\n"
             "| 1 | Send the approved budget to every department head and collect their signed copies | M. Chen |\n")
    if kind == "docx":
        w = [c.width.pt for c in Document(str(f)).tables[0].columns]
    else:
        x = [at(f, h)[1] for h in ("#", "Action", "Owner")]
        w = [x[1] - x[0], x[2] - x[1]]
    assert w[0] * 3 < w[1], w


def test_word_table_rows_stay_whole_across_pages(proj):
    d = Document(str(make(proj, "docx", INVOICE)))
    assert all(r._tr.find(f".//{qn('w:cantSplit')}") is not None for r in d.tables[0].rows)


# ---------- pages ------------------------------------------------------------------------------------------------

PARA = "Sales grew in every region except the north, where two of our five largest customers moved in August. " * 4


@pytest.mark.parametrize("n", range(8, 20))
def test_pdf_heading_is_never_the_last_line_of_a_page(proj, n):
    filler = "\n\n".join(f"Line {i}." for i in range(n + 20))
    f = make(proj, "pdf", f"{filler}\n\n## Quality\n\n{PARA}\n")
    ws = words(f)
    h = at(f, "Quality")
    assert [w for w in ws if w[0] == h[0] and w[2] < h[2] - 3 and w[2] > MARGIN - 2], f"heading alone at the foot of page {h[0] + 1}"


def test_pdf_long_document_has_page_numbers(proj):
    f = make(proj, "pdf", "# Report\n\n" + "\n\n".join([PARA] * 30))
    n = max(w[0] for w in words(f)) + 1
    assert n > 2
    assert re.search(rf"Page 2 of {n}", text(f)), lines(f)[-1]


def test_pdf_takes_the_brand_as_word_does(proj):
    """"Navy headings and our footer" works for the Word file; the same call for a PDF failed on `brand`."""
    assert "brand" in O.tools()["make_pdf"].schema["properties"], "make_pdf offers no brand"
    f = make(proj, "pdf", "# Proposal\n\nText.\n", brand="navy #14304F, footer 'Ridgeway Advisory | Confidential'")
    assert "Ridgeway Advisory | Confidential" in text(f)


def test_pdf_confidential_line_goes_to_the_foot_of_the_page(proj):
    f = make(proj, "pdf", "# Memo\n\nConfidential\n\nText of the memo.\n")
    assert at(f, "Confidential")[2] < MARGIN


def test_pdf_picture_stays_inside_the_margins(proj):
    picture(proj)
    f = make(proj, "pdf", "Before the picture.\n\n![Site](site.png)\n\nAfter.\n")
    l, b, r, t = images(f)[0]
    left = at(f, "Before")[1]
    assert l >= left - 1 and r <= 595.3 - left + 1, (l, r, left)


@pytest.mark.parametrize("before", ["1. One\n2. Lastitem step\n", "- Lastitem step\n", "Lastitem step\n"])
def test_pdf_picture_does_not_touch_the_text_above(proj, before):
    picture(proj)
    f = make(proj, "pdf", f"{before}\n![Site](site.png)\n")
    assert at(f, "Lastitem")[2] - images(f)[0][3] >= 2


@pytest.mark.parametrize("before", ["1. One\n2. Lastitem step\n", "- Lastitem step\n", "Lastitem step\n"])
def test_pdf_table_does_not_touch_the_text_above(proj, before):
    f = make(proj, "pdf", f"{before}\n| Headcell | B |\n|---|---|\n| 1 | 2 |\n")
    assert at(f, "Lastitem")[2] - at(f, "Headcell")[4] >= 6          # the cell's own top padding is 3 points


@pytest.mark.parametrize("src", ["missing.png", "https://example.com/a.png"])
def test_pdf_with_a_missing_picture_is_still_made(proj, src):
    """As in Word: the picture is left out and named; the rest of the document is not refused."""
    msg, err = O.make_pdf(f"# Report\n\n![Site]({src})\n\nThe text.\n", "out.pdf")
    assert not err, msg
    assert (proj / "out.pdf").exists() and src.rsplit("/", 1)[-1] in msg


@BOTH
@pytest.mark.parametrize("ask", ["## Contents\n", "[TOC]\n"])
def test_a_contents_list_is_made(proj, kind, ask):
    """An empty "Contents" heading printed as an empty heading."""
    f = make(proj, kind, f"# Annual report\n\n{ask}\n## Results\n\n{PARA}\n\n## Outlook\n\n{PARA}\n")
    if kind == "docx":
        code = " ".join(e.text or "" for e in Document(str(f)).element.body.iter(qn("w:instrText")))
        assert "TOC" in code
    assert "[TOC]" not in text(f)
    assert text(f).count("Outlook") == 2, text(f)[:200]      # once in the list, once as the heading


def test_pdf_arabic_bold_line_is_bold(proj):
    import pypdf
    r = pypdf.PdfReader(str(make(proj, "pdf", "نص عادي هنا\n\n**الموضوع: تجديد العقد**\n")))
    assert len(r.pages[0]["/Resources"]["/Font"]) >= 2 and "Bold" in str(
        [f.get_object()["/BaseFont"] for f in r.pages[0]["/Resources"]["/Font"].values()])
