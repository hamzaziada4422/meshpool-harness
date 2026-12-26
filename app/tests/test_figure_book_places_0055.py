"""A place is known by its row, its column and its words as they are written; every part of a file is read; files are known by what is in them. An old, wrong or
raw figure never stands without a true word. Each case changes files as people do, and reads them with a reader of its own. Invented company; no network."""
import copy
import sys
import zipfile
from pathlib import Path

import openpyxl
import pytest
from docx import Document
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_figure_book_wired_0055 import CHAT, desk  # noqa: E402,F401

from engines.sheets import book as B  # noqa: E402
from meshpool_harness.agent import figures as FG  # noqa: E402
from meshpool_harness.agent.mcp_stdio import ToolFailed  # noqa: E402

YEARS = ("FY2026", "FY2027", "FY2028")


def plan(p, cover=(1.31, 1.42, 1.55), cash=(-3.2, 4.1, 6.3), **more):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Plan"
    for r in (["$m", *YEARS], ["DSCR", *cover], ["Free cash flow", *cash], ["Interest rate", .08, .08, .08], *([k.replace("_", " "), *v] for k, v in more.items())):
        ws.append(r)
    for c in "BCD":
        ws[c + "2"].number_format, ws[c + "3"].number_format, ws[c + "4"].number_format = '0.00"x"', "0.0", "0.0%"
    wb.save(p)
    return p


def close(root, reply="ok", chat=CHAT, wrote=()):
    return FG.closing(chat, root, reply, list(wrote), 0, None, "en")


def updated(said):
    return said.partition("Updated to match:")[2].partition(". ")[0]


def grid(t):
    return [[c.text for c in r.cells] for r in t.rows]


TABLE = "# Cover\n\nCover is {{DSCR | FY2026}} in FY2026.\n\n| | FY2026 | FY2027 | FY2028 |\n|---|---|---|---|\n| DSCR | {{DSCR | FY2026}} | {{DSCR | FY2027}} | {{DSCR | FY2028}} |\n"


@pytest.fixture()
def memo(desk):  # noqa: F811
    plan(desk.proj / "Plan.xlsx")
    desk("make_document", markdown=TABLE, filename="Memo.docx")
    return desk.proj / "Memo.docx"


# ---- 1. the row and the column as they are written -----------------------------------------------------------------------------------
@pytest.mark.parametrize("how", ["typed", "moved"])
def test_a_year_table_turned_newest_first_keeps_each_year(memo, how):
    d = Document(str(memo))
    t = d.tables[0]
    for r in t.rows:
        if how == "typed":                                 # the words are typed again, the cells and their hidden marks stay
            a, b = r.cells[1].text, r.cells[3].text
            r.cells[1].paragraphs[0].runs[0].text, r.cells[3].paragraphs[0].runs[0].text = b, a
        else:
            tcs = r._tr.tc_lst
            tcs[0].addnext(tcs[3])
            tcs[2].addnext(tcs[1])
    d.save(str(memo))
    plan(memo.parent / "Plan.xlsx", (1.11, 1.22, 1.33))
    said = close(memo.parent)
    got = dict(zip(*grid(Document(str(memo)).tables[0])))
    assert {k: got[k] for k in YEARS} == {"FY2026": "1.11x", "FY2027": "1.22x", "FY2028": "1.33x"} and "Memo.docx" in updated(said), (got, said)


def test_a_year_table_in_a_deck_turned_newest_first(desk):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx")
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Cover"
    t = s.shapes.add_table(2, 4, Inches(1), Inches(2), Inches(8), Inches(1)).table
    for r, row in enumerate((["", *YEARS], ["DSCR", *(f"{{{{DSCR | {y}}}}}" for y in YEARS)])):
        for c, x in enumerate(row):
            t.cell(r, c).text = x
    prs.save(root / "Deck.pptx")
    close(root, wrote=["Plan.xlsx", "Deck.pptx"])
    prs = Presentation(str(root / "Deck.pptx"))
    t = next(x for x in prs.slides[0].shapes if x.has_table).table
    was = [[t.cell(r, c).text for c in range(4)] for r in range(2)]
    assert was[1] == ["DSCR", "1.31x", "1.42x", "1.55x"]
    for r in range(2):
        for c, x in enumerate([was[r][0], *was[r][:0:-1]]):
            t.cell(r, c).text = x
    prs.save(root / "Deck.pptx")
    plan(root / "Plan.xlsx", (1.11, 1.22, 1.33))
    said = close(root)
    t = next(x for x in Presentation(str(root / "Deck.pptx")).slides[0].shapes if x.has_table).table
    assert [t.cell(1, c).text for c in range(4)] == ["DSCR", "1.33x", "1.22x", "1.11x"] and "Deck.pptx" in updated(said), said


def test_two_places_that_fit_are_not_written_into(memo):
    """The years are gone from the header, and two figures look the same: nobody can say which is which."""
    plan(memo.parent / "Plan.xlsx", (1.31, 1.42, 1.42))
    close(memo.parent)
    d = Document(str(memo))
    for c in d.tables[0].rows[0].cells[1:]:
        c.paragraphs[0].runs[0].text = "Year"
    d.save(str(memo))
    plan(memo.parent / "Plan.xlsx", (1.31, 1.22, 1.33))
    said = close(memo.parent)
    assert grid(Document(str(memo)).tables[0])[1][2:] == ["1.42x", "1.42x"] and "Memo.docx" not in updated(said) and "Memo.docx" in said.partition("Out of date:")[2], said


def test_a_year_beside_a_figure_in_a_sentence_is_part_of_its_place(memo):
    d = Document(str(memo))
    p = next(p for p in d.paragraphs if p.text.startswith("Cover is"))
    for r in p.runs:
        r.text = r.text.replace("FY2026", "FY2027")
    d.save(str(memo))
    plan(memo.parent / "Plan.xlsx", (1.11, 1.42, 1.55))
    said = close(memo.parent)
    assert "Cover is 1.11x in FY2027." not in [p.text for p in Document(str(memo)).paragraphs] and "Memo.docx" not in updated(said), said


# ---- 2. the sign belongs to the figure ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("fmt, shows", [("{}", ("-3.2", "4.4", "-5.5", "6.6")), ("({})", ("(3.2)", "4.4", "(5.5)", "6.6"))])
def test_a_figure_that_goes_below_zero_and_comes_back(desk, fmt, shows):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx")
    d = Document()
    t = d.add_table(2, 2)
    for (r, c), x in {(0, 0): "$m", (0, 1): "FY2026", (1, 0): "Free cash flow", (1, 1): "{{Free cash flow | FY2026}}"}.items():
        t.cell(r, c).text = x
    d.save(root / "Memo.docx")
    close(root, wrote=["Plan.xlsx", "Memo.docx"])
    d = Document(str(root / "Memo.docx"))
    d.tables[0].cell(1, 1).paragraphs[0].runs[0].text = fmt.format("3.2") if "(" in fmt else "-3.2"
    d.save(root / "Memo.docx")
    B.record(CHAT, root, root / "Memo.docx", ids=["Plan!B3"])
    for v, want in zip((-3.2, 4.4, -5.5, 6.6), shows):
        plan(root / "Plan.xlsx", cash=(v, 4.1, 6.3))
        said = close(root)
        assert Document(str(root / "Memo.docx")).tables[0].cell(1, 1).text == want, said
    assert not B.marks(CHAT)


def test_a_sign_in_a_sentence_goes_when_the_figure_is_above_zero_again(desk):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx")
    desk("make_document", markdown="# Cash\n\nCover less one turn is {{DSCR | FY2027}} and free cash flow is ${{Free cash flow | FY2027}}m.", filename="Memo.docx")
    for a, b, want in ((-1.11, -2, "is -1.11x and free cash flow is -$2.0m."), (1.2, 7, "is 1.20x and free cash flow is $7.0m.")):
        plan(root / "Plan.xlsx", (1.31, a, 1.55), (-3.2, b, 6.3))
        close(root)
        assert any(p.text.endswith(want) for p in Document(str(root / "Memo.docx")).paragraphs), [p.text for p in Document(str(root / "Memo.docx")).paragraphs]


# ---- 3 and 6. every part of a file is read ----------------------------------------------------------------------------------------------
NOTE = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:footnote w:id="1"><w:p><w:r><w:t>{}</w:t></w:r></w:p></w:footnote></w:footnotes>')


def with_note(p, words):
    """A footnote, as Word keeps it: in a part of its own."""
    with zipfile.ZipFile(p) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    parts["word/footnotes.xml"] = NOTE.format(words).encode()
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(b"</Types>", b'<Override PartName="/word/footnotes.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/></Types>')
    k = "word/_rels/document.xml.rels"
    parts[k] = parts[k].replace(b"</Relationships>", b'<Relationship Id="rId99" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes" Target="footnotes.xml"/></Relationships>')
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in parts.items():
            z.writestr(n, b)


def everything(p):
    with zipfile.ZipFile(p) as z:
        return " ".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith(".xml"))


def with_parts(p, words, note=True):
    d = Document()
    d.add_paragraph("We lend.")
    s = d.sections[0]
    s.header.paragraphs[0].text = f"Header {words}"
    s.footer.paragraphs[0].text = f"Footer {words}"
    d.save(p)
    if note:
        with_note(p, f"Note {words}")


def test_a_reference_in_a_header_a_footer_and_a_footnote_is_filled_and_followed(desk):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx")
    with_parts(root / "Memo.docx", "cover {{DSCR | FY2026}}")
    said = close(root, wrote=["Plan.xlsx", "Memo.docx"])
    x = everything(root / "Memo.docx")
    assert "{{" not in x and all(f"{w} cover 1.31x" in x for w in ("Header", "Footer", "Note")), said
    plan(root / "Plan.xlsx", (1.11, 1.42, 1.55))
    said = close(root)
    x = everything(root / "Memo.docx")
    assert all(f"{w} cover 1.11x" in x for w in ("Header", "Footer", "Note")) and "Memo.docx" in updated(said), said


def test_an_unknown_name_in_a_header_stays_and_is_told(desk):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx")
    with_parts(root / "Memo.docx", "{{DSCR | FY2031}}")
    said = close(root, wrote=["Plan.xlsx", "Memo.docx"])
    assert "{{DSCR | FY2031}}" in everything(root / "Memo.docx") and "[DSCR | FY2031]" in said and "It is not finished" in said, said


def test_an_unknown_name_never_goes_out_raw(desk):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx")
    assert "{{" not in (out := close(root, "Done. Headroom is {{Covenant headroom}}.", wrote=["Plan.xlsx"])) and "Covenant headroom" in out and out.startswith("Done.")
    for tool, name, field in (("make_document", "Memo.docx", "Interest rate margin"), ("make_pdf", "Memo.pdf", "Covenant headroom")):
        with pytest.raises(ToolFailed) as e:
            desk(tool, markdown=f"# Memo\n\nHeadroom is {{{{{field}}}}}.", filename=name)
        assert field in str(e.value) and not (root / name).exists()
    desk("make_document", markdown="# Memo\n\nHeadroom is {{Covenant headroom}}.", filename="Open.docx")       # a field, or a wrong name: nobody can say, so it is told
    desk("make_pdf", markdown="# Letter\n\nDear {{client_name}}, thank you.", filename="Letter.pdf")
    out = close(root, wrote=["Open.docx", "Letter.pdf"])
    assert "Open.docx has fields to fill in: Covenant headroom. It is not finished." in out and "Letter.pdf has fields to fill in: client_name. It is not finished." in out, out
    desk("make_document", markdown="# Letter\n\nDear {{client_name}}, thank you.", filename="Letter.docx")
    assert "{{client_name}}" in everything(root / "Letter.docx")
    d = Document()
    d.add_paragraph("Headroom is {{Covenant headroom}}.")
    d.save(root / "Script.docx")
    out = close(root, wrote=["Script.docx"])                                   # a script wrote it: a field of somebody's template, or a wrong name
    assert "{{" not in everything(root / "Script.docx") or "Script.docx" in out and "not finished" in out, out


def test_a_pdf_that_shows_a_raw_reference_is_called_unfinished(desk):  # noqa: F811
    from reportlab.pdfgen import canvas
    root = desk.proj
    plan(root / "Plan.xlsx")
    c = canvas.Canvas(str(root / "Script.pdf"))
    c.drawString(72, 700, "Cover is {{DSCR | FY2026}} this year.")
    c.save()
    out = close(root, wrote=["Plan.xlsx", "Script.pdf"])
    assert "Script.pdf" in out and "not finished" in out, out


def test_an_old_figure_typed_into_a_header_a_footnote_or_a_chart_title_is_noticed(desk):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx")
    desk("make_document", markdown=TABLE, filename="Memo.docx")
    d = Document(str(root / "Memo.docx"))
    d.sections[0].header.paragraphs[0].text = "DSCR FY2026 1.31x"
    d.save(root / "Memo.docx")
    with_note(root / "Memo.docx", "DSCR in FY2026 was 1.31x")
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Cover is {{DSCR | FY2026}} in FY2026"
    prs.save(root / "Deck.pptx")
    close(root, wrote=["Deck.pptx"])
    prs = Presentation(str(root / "Deck.pptx"))
    s = prs.slides[0]
    cd = CategoryChartData()
    cd.categories = ["DSCR floor"]
    cd.add_series("Floor", (1,))
    ch = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(5), Inches(3), cd).chart
    ch.has_title = True
    ch.chart_title.text_frame.text = "DSCR 1.31x in FY2026"
    s.notes_slide.notes_text_frame.text = "Say that DSCR is 1.31x in FY2026."
    prs.save(root / "Deck.pptx")
    plan(root / "Plan.xlsx", (1.11, 1.42, 1.55))
    said = close(root)
    late = said.partition("Out of date:")[2]
    for n in ("Memo.docx", "Deck.pptx"):
        assert "1.31x" not in everything(root / n) or n not in updated(said) and n in late, (n, said)


# ---- 4. files are known by what is in them -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("to", ["Cover memo final.docx", "old/Memo.docx"])
@pytest.mark.parametrize("touched", [False, True])
def test_a_renamed_or_moved_memo_is_followed(memo, to, touched):
    root = memo.parent
    q = root / to
    q.parent.mkdir(exist_ok=True)
    memo.rename(q)
    if touched:
        d = Document(str(q))
        d.add_paragraph("One more line.")
        d.save(str(q))
    plan(root / "Plan.xlsx", (1.11, 1.22, 1.33))
    said = close(root)
    assert grid(Document(str(q)).tables[0])[1] == ["DSCR", "1.11x", "1.22x", "1.33x"] and q.name in updated(said), said


def test_a_renamed_workbook_is_the_same_workbook(memo):
    root = memo.parent
    (root / "Plan.xlsx").unlink()
    plan(root / "Plan v2.xlsx", (1.11, 1.22, 1.33))
    said = close(root)
    assert grid(Document(str(memo)).tables[0])[1] == ["DSCR", "1.11x", "1.22x", "1.33x"] and "Memo.docx" in updated(said), said


def test_a_memo_that_is_nowhere_is_told_by_name_once(memo, tmp_path):
    memo.rename(tmp_path / "elsewhere.docx")
    plan(memo.parent / "Plan.xlsx", (1.11, 1.22, 1.33))
    said = close(memo.parent)
    assert "Memo.docx" in said and "Memo.docx" not in updated(said) and "find" in said, said
    plan(memo.parent / "Plan.xlsx", (1.12, 1.22, 1.33))
    assert "Memo.docx" not in close(memo.parent)


def test_a_workbook_that_is_nowhere_is_told_by_name_once(memo, tmp_path):
    (memo.parent / "Plan.xlsx").rename(tmp_path / "elsewhere.xlsx")
    said = close(memo.parent)
    assert "Plan.xlsx" in said and "Memo.docx" in said and "find" in said, said
    assert "Plan.xlsx" not in close(memo.parent)


def test_a_copy_of_the_memo_with_the_old_figures_is_named(memo):
    (memo.parent / "Memo v2.docx").write_bytes(memo.read_bytes())
    plan(memo.parent / "Plan.xlsx", (1.11, 1.22, 1.33))
    said = close(memo.parent)
    assert "Memo.docx" in updated(said) and "Memo v2.docx" in said.partition("Out of date:")[2], said


def test_an_archive_of_old_versions_is_left_alone(memo):
    (memo.parent / "before").mkdir()
    for n in ("Memo.docx", "Plan.xlsx"):
        (memo.parent / "before" / n).write_bytes((memo.parent / n).read_bytes())
    plan(memo.parent / "Plan.xlsx", (1.11, 1.22, 1.33))
    said = close(memo.parent)
    assert "Memo.docx" in updated(said) and "Out of date" not in said and not B.marks(CHAT), said


def test_another_chat_hears_of_the_memo(memo):
    root, two = memo.parent, "20260909-1010-other"
    plan(root / "Plan.xlsx", (1.11, 1.22, 1.33))
    said = close(root, chat=two, wrote=["Plan.xlsx"])
    assert "Memo.docx" in said and "1.31x" in said and "another chat" in said and "Updated" not in said, said
    assert "Memo.docx" not in close(root, chat=two)
    said = close(root)                                                            # and the first chat brings it up to date
    assert "Memo.docx" in updated(said) and grid(Document(str(memo)).tables[0])[1][1] == "1.11x"
    plan(root / "Plan.xlsx", (1.11, 1.22, 1.33), (9, 9, 9))
    assert "Memo.docx" not in close(root, chat=two, wrote=["Plan.xlsx"])             # its figures stand


# ---- 5. only what is known ------------------------------------------------------------------------------------------------------------------
def test_no_reason_is_given_that_nobody_knows_and_the_rest_is_counted(desk):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx")
    for n in range(5):
        desk("make_document", markdown=TABLE, filename=f"Memo {n}.docx")
        d = Document(str(root / f"Memo {n}.docx"))
        p = next(p for p in d.paragraphs if p.text.startswith("Cover is"))
        for r in p.runs:
            r.text = r.text.replace("1.31x", "1.30x")
        d.save(root / f"Memo {n}.docx")
    said = close(root)
    assert "by hand" not in said and "Memo 0.docx says 1.30x" in said and "2 more" in said, said
    assert "1.30x" not in close(root)


def test_a_small_edit_beside_a_figure_gives_no_false_reason(memo):
    d = Document(str(memo))
    p = next(p for p in d.paragraphs if p.text.startswith("Cover is"))
    p.runs[-1].text += " We visited 3 plants and 1.4x is the floor."
    d.save(str(memo))
    plan(memo.parent / "Plan.xlsx", (1.11, 1.42, 1.55))
    said = close(memo.parent)
    assert "by hand" not in said and "1.4x" in " ".join(p.text for p in Document(str(memo)).paragraphs) and "Cover is 1.11x in FY2026." in " ".join(p.text for p in Document(str(memo)).paragraphs), said


def test_a_table_copied_and_changed_does_not_confuse_the_first(memo):
    d = Document(str(memo))
    t = copy.deepcopy(d.tables[0]._tbl)
    d.element.body.insert(0, t)
    for c, y in zip(d.tables[0].rows[0].cells[1:], ("FY2036", "FY2037", "FY2038")):
        c.paragraphs[0].runs[0].text = y
    d.save(str(memo))
    plan(memo.parent / "Plan.xlsx", (1.11, 1.22, 1.33))
    said = close(memo.parent)
    ts = [grid(t)[1][1:] for t in Document(str(memo)).tables]
    assert ts[1] == ["1.11x", "1.22x", "1.33x"] and (ts[0] == ["1.31x", "1.42x", "1.55x"]), (ts, said)


BOX = ('<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"><w:r><mc:AlternateContent>'
       '<mc:Choice Requires="wps"><w:txbxContent><w:p><w:r><w:t>{0}</w:t></w:r></w:p></w:txbxContent></mc:Choice>'
       '<mc:Fallback><w:txbxContent><w:p><w:r><w:t>{0}</w:t></w:r></w:p></w:txbxContent></mc:Fallback></mc:AlternateContent></w:r></w:p>')


def p_box(o, x):
    from docx.oxml import parse_xml
    o.element.body.insert(0, parse_xml(BOX.format(x)))


def p_comment(o, x):
    o.add_comment(o.paragraphs[0].runs[0], text=x, author="A", initials="A")


def p_layout(o, x):
    o.slides[0].slide_layout.placeholders[0].text_frame.text = x


def p_behind(o, x):
    o.slides[0].shapes[0]._element.nvSpPr.cNvPr.set("descr", x)


@pytest.mark.parametrize("where", [p_box, p_comment, p_layout, p_behind], ids=lambda f: f.__name__)
@pytest.mark.parametrize("how", ["{{DSCR | FY2026}}", "{{DSCR | FY2050}}", "1.31x"])
def test_no_part_of_a_file_is_forgotten(desk, where, how):  # noqa: F811
    root = desk.proj
    plan(root / "Plan.xlsx")
    make, name = (Document, "Memo.docx") if where in (p_box, p_comment) else (Presentation, "Deck.pptx")
    o = make()
    if make is Document:
        o.add_paragraph("In FY2027 DSCR is {{DSCR | FY2027}}.")
    else:
        o.slides.add_slide(o.slide_layouts[5]).shapes.title.text = "In FY2027 DSCR is {{DSCR | FY2027}}"
    if "{" in how:
        where(o, f"DSCR in FY2026 is {how}")
    o.save(root / name)
    said = close(root, wrote=["Plan.xlsx", name])
    assert ("{{" in everything(root / name)) == ("FY2050" in how) == (f"{name}: \u201cDSCR in FY2026 is [DSCR | FY2050]\u201d has no figure behind it" in said), said
    if "{" not in how:
        o = make(str(root / name))
        where(o, f"DSCR in FY2026 is {how}")
        o.save(root / name)
    plan(root / "Plan.xlsx", (1.11, 1.22, 1.55))
    said = close(root)
    if "{" in how:
        assert "1.31x" not in everything(root / name) and (name in updated(said)) == ("1.11x" in everything(root / name)) == ("FY2026" in how), said
    else:
        assert name not in updated(said) and f"{name} (DSCR, FY2026 still says 1.31x)" in said, said
