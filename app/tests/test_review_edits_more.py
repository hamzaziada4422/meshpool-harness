"""REVIEWEDITS, the harder edits: rows put in above a total, sheets, slides moved or removed, tables, charts, pictures and
headers. Each is one change in the person's words; putting it back alone gives the old words and leaves the other edit of
the same reply; and the file still opens. The easier ones are in test_review_edits.py."""
from __future__ import annotations

import io

import pytest
import review_support as R
from test_review_edits import RE, Chat

import docx
import openpyxl
from pptx import Presentation


@pytest.fixture()
def chat(tmp_path):
    return Chat(tmp_path)


def _png(colour) -> io.BytesIO:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (40, 20), colour).save(b, "PNG")
    b.seek(0)
    return b


# ---- workbooks -----------------------------------------------------------------------------------------------------------
def _book(p):
    import datetime
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Orders"
    for r in (["Item", "Units", "Share", "Due"], ["Roses", 10, 0.1, datetime.date(2026, 3, 1)], ["Tulips", 20, 0.2, datetime.date(2026, 4, 1)],
              ["Lilies", 30, 0.3, datetime.date(2026, 5, 1)], ["Total", "=SUM(B2:B4)", None, None]):
        ws.append(r)
    for i in range(2, 5):
        ws.cell(i, 3).number_format = "0%"
    wb.create_sheet("Costs")["A1"] = "Rent"
    wb["Costs"]["B1"] = 4000
    wb.create_sheet("Sum")["A1"] = "=Costs!B1+Orders!B5"
    wb.save(p)


def _sheets(p) -> dict:
    wb = openpyxl.load_workbook(p)
    return {ws.title: {c.coordinate: c.value for row in ws.iter_rows() for c in row if c.value is not None} for ws in wb}


def _insert(wb):
    ws = wb["Orders"]
    total = ws["A5"].value
    ws.insert_rows(5)
    for c, v in enumerate(["Daisies", 40, 0.4], 1):
        ws.cell(5, c).value = v
    ws["A6"], ws["B6"] = total, "=SUM(B2:B5)"


BOOK = {   # the edit; (type, words before, words after) of its change
    "a row above the total": (_insert, ("rows", "", "Daisies | 40 | 0.4")),
    "a row removed": (lambda w: w["Orders"].delete_rows(3), ("rows", "Tulips | 20 | 20% | 2026-04-01", "")),
    "a column put in": (lambda w: (w["Orders"].insert_cols(2), [w["Orders"].cell(i, 2, f"C{i}") for i in range(1, 6)]), ("columns", "", "C1 | C2 | C3 | C4 | C5")),
    "a row at the end": (lambda w: w["Orders"].append(["Vat", 7]), ("row", "", "Vat | 7")),
    "a sheet removed": (lambda w: w.remove(w["Costs"]), ("sheet", "Rent | 4000", "")),
    "a sheet renamed": (lambda w: setattr(w["Costs"], "title", "Spending"), ("sheet", "Costs", "Spending")),
    "a percentage": (lambda w: w["Orders"].__setitem__("C2", 0.15), ("cell", "10%", "15%")),
    "a date": (lambda w: w["Orders"].__setitem__("D2", __import__("datetime").date(2026, 3, 9)), ("cell", "2026-03-01", "2026-03-09")),
}


@pytest.mark.parametrize("name", list(BOOK))
def test_a_workbook_edit_is_one_change_and_goes_back_alone(chat, name):
    fn, want = BOOK[name]
    p = chat.d / "Orders.xlsx"
    _book(p)
    old = _sheets(p)

    def edit():
        wb = openpyxl.load_workbook(p)
        fn(wb)
        wb["Orders"]["A1"] = "Flower"                              # the other edit of this reply, which stays
        wb.save(p)
    n = chat.turn(edit)
    ch = chat.file(n, "Orders.xlsx")["changes"]
    got = [c for c in ch if (c["before"], c["after"]) != ("Item", "Flower")]
    assert len(ch) == 2 and [(c["where"]["type"], c["before"], c["after"]) for c in got] == [want], ch
    r = RE().put_back(chat.cp, n, "Orders.xlsx", got[0]["id"])
    assert not r["kept"], r
    now = _sheets(p)
    assert now["Orders"].pop("A1") == "Flower" and old["Orders"].pop("A1") == "Item"
    assert now == old
    assert list(now) == list(old)


def test_the_kept_edit_moves_with_its_row_and_goes_back_after_the_row(chat):
    p = chat.d / "Orders.xlsx"
    _book(p)

    def edit():
        wb = openpyxl.load_workbook(p)
        wb["Orders"].insert_rows(2)
        wb["Orders"]["A2"], wb["Orders"]["B2"] = "Daisies", 5
        wb["Orders"]["B5"] = 33                                     # Lilies: 30, now one row lower
        wb.save(p)
    n = chat.turn(edit)
    ids = {c["where"]["type"]: c["id"] for c in chat.file(n, "Orders.xlsx")["changes"]}
    assert set(ids) == {"rows", "cell"}
    RE().put_back(chat.cp, n, "Orders.xlsx", ids["rows"])
    now = _sheets(p)["Orders"]
    assert (now["A2"], now["A4"], now["B4"]) == ("Roses", "Lilies", 33) and "A6" not in now
    RE().put_back(chat.cp, n, "Orders.xlsx", ids["cell"])
    assert _sheets(p)["Orders"]["B4"] == 30


def test_an_old_total_is_never_shown_after_a_put_back(chat):
    """A price goes back: the total stored next to it is of the other price. It is taken out, on every sheet that depends
    on it, and calculated again; a formula that does not depend on it keeps its stored result."""
    import re
    import zipfile
    p = chat.d / "Orders.xlsx"
    _book(p)

    def store(total):
        with zipfile.ZipFile(p) as z:
            parts = {i.filename: z.read(i.filename) for i in z.infolist()}
        for k in parts:
            if k.startswith("xl/worksheets/sheet"):
                parts[k] = re.sub(rb"(</f>)<v\s*/>|(</f>)<v></v>", rb"</f><v>" + total + b"</v>", parts[k])
        with zipfile.ZipFile(p, "w") as z:
            for k, v in parts.items():
                z.writestr(k, v)

    def edit():
        wb = openpyxl.load_workbook(p)
        wb["Orders"]["B2"] = 11
        wb["Costs"]["C1"] = "=B1*2"
        wb.save(p)
        store(b"61")
    store(b"60")
    n = chat.turn(edit)
    ch = next(c for c in chat.file(n, "Orders.xlsx")["changes"] if c["where"].get("ref") == "B2")
    RE().put_back(chat.cp, n, "Orders.xlsx", ch["id"])
    wb = openpyxl.load_workbook(p, data_only=True)
    assert wb["Orders"]["B5"].value is None and wb["Sum"]["A1"].value is None and wb["Costs"]["C1"].value == 61


# ---- documents -----------------------------------------------------------------------------------------------------------
def _doc(p):
    d = docx.Document()
    d.add_heading("Offer", 1)
    d.add_paragraph("We plant your garden.")
    t = d.add_table(3, 2)
    for r, row in enumerate((("Work", "Price"), ("Digging", "100"), ("Planting", "200"))):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    d.add_paragraph("Thank you.")
    d.sections[0].header.paragraphs[0].text = "Nile Gardens"
    d.save(p)


def _row(d):
    r = d.tables[0].add_row()
    r.cells[0].text, r.cells[1].text = "Watering", "50"


DOC = {
    "a table cell": (lambda d: setattr(d.tables[0].cell(1, 1), "text", "150"), {"type": "table", "row": 2, "col": 2}, "100", "150"),
    "a table row added": (_row, {"type": "table", "row": 4}, "", "Watering | 50"),
    "a table row removed": (lambda d: d.tables[0]._tbl.remove(d.tables[0].rows[1]._tr), {"type": "table"}, "Digging | 100", ""),
    "the header": (lambda d: setattr(d.sections[0].header.paragraphs[0], "text", "Delta Gardens"), {"type": "paragraph", "in": "header"}, "Nile Gardens", "Delta Gardens"),
    "a section of three paragraphs": (lambda d: [d.add_paragraph(x) for x in ("Terms", "Half now.", "Half later.")], {"type": "paragraph"}, "", "Terms\nHalf now.\nHalf later."),
    "a picture": (lambda d: d.add_picture(_png("red")), {"type": "paragraph", "what": "picture"}, "", ""),
}


def _doc_all(p) -> list:
    d = docx.Document(p)
    return R.doc_text(p) + [d.sections[0].header.paragraphs[0].text, len(d.inline_shapes)]


@pytest.mark.parametrize("name", list(DOC))
def test_a_document_edit_is_one_change_and_goes_back_alone(chat, name):
    fn, where, before, after = DOC[name]
    p = chat.d / "Offer.docx"
    _doc(p)
    old = _doc_all(p)

    def edit():
        d = docx.Document(p)
        d.paragraphs[1].text = "We plant and water your garden."
        fn(d)
        d.save(p)
    n = chat.turn(edit)
    ch = chat.file(n, "Offer.docx")["changes"]
    got = [c for c in ch if "water your" not in c["after"]]
    assert len(ch) == 2 and len(got) == 1, ch
    assert where.items() <= got[0]["where"].items() and (got[0]["before"], got[0]["after"]) == (before, after), got
    assert not RE().put_back(chat.cp, n, "Offer.docx", got[0]["id"])["kept"]
    now = _doc_all(p)
    assert now[1] == "We plant and water your garden." and now[:1] + now[2:] == old[:1] + old[2:]


# ---- decks -----------------------------------------------------------------------------------------------------------------
def _deck(p):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    pr = Presentation()
    for i in range(5):
        s = pr.slides.add_slide(pr.slide_layouts[1])
        s.shapes.title.text = ["Plan", "Costs", "Team", "Risks", "Next"][i]
        s.placeholders[1].text = ["Grow in Cairo", "Rent is 4,000", "Mona and Ali", "The rent may rise", "Hire two people"][i]
    s = pr.slides[2]
    t = s.shapes.add_table(2, 2, Inches(1), Inches(4), Inches(4), Inches(1)).table
    for k, v in enumerate(("Name", "Role", "Mona", "Lead")):
        t.cell(k // 2, k % 2).text = v
    cd = CategoryChartData()
    cd.categories = ["Q1", "Q2"]
    cd.add_series("Sales", (10, 20))
    pr.slides[1].shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(5), Inches(4), Inches(4), Inches(3), cd)
    pr.slides[0].notes_slide.notes_text_frame.text = "Smile"
    pr.slides[4].shapes.add_picture(_png("blue"), Inches(1), Inches(4))
    pr.save(p)


def _deck_all(p) -> list:
    out = []
    for s in Presentation(p).slides:
        one = [x.text_frame.text for x in s.shapes if x.has_text_frame]
        one += [c.text for x in s.shapes if x.has_table for r in x.table.rows for c in r.cells]
        one += [list(x.chart.plots[0].series[0].values) for x in s.shapes if x.has_chart]
        one += [x.image.sha1 for x in s.shapes if x.shape_type == 13]
        out.append(one + ([s.notes_slide.notes_text_frame.text] if s.has_notes_slide else []))
    return out


def _move(d, a, b):
    ids = d.slides._sldIdLst
    x = ids[a]
    ids.remove(x)
    ids.insert(b, x)


def _drop(d, *which):
    ids = d.slides._sldIdLst
    for x in [ids[i] for i in which]:
        d.part.drop_rel(x.rId)
        ids.remove(x)


def _chart(d):
    from pptx.chart.data import CategoryChartData
    cd = CategoryChartData()
    cd.categories = ["Q1", "Q2"]
    cd.add_series("Sales", (10, 25))
    next(x for x in d.slides[1].shapes if x.has_chart).chart.replace_data(cd)


def _bullet(d):
    d.slides[0].placeholders[1].text_frame.add_paragraph().text = "Then Alexandria"


def _box(d):
    from pptx.util import Inches
    d.slides[0].shapes.add_textbox(Inches(1), Inches(6), Inches(3), Inches(1)).text_frame.text = "Source: us"


def _pic(d):
    from pptx.util import Inches
    x = next(x for x in d.slides[4].shapes if x.shape_type == 13)
    x._element.getparent().remove(x._element)
    d.slides[4].shapes.add_picture(_png("green"), Inches(1), Inches(4))


DECK = {
    "a slide moved": (lambda d: _move(d, 4, 1), [({"type": "slide", "n": 2, "was": 5}, "", "")]),
    "two slides removed": (lambda d: _drop(d, 1, 2), [({"n": 2, "whole": True}, "Costs\nRent is 4,000\nSales: 10, 20", ""), ({"n": 3, "whole": True}, "Team\nMona and Ali\nName | Role\nMona | Lead", "")]),
    "a table cell": (lambda d: setattr(next(x for x in d.slides[2].shapes if x.has_table).table.cell(1, 1), "text", "Boss"), [({"n": 3, "part": "table", "row": 2, "col": 2}, "Lead", "Boss")]),
    "chart numbers": (_chart, [({"n": 2, "part": "chart"}, "Sales: 10, 20", "Sales: 10, 25")]),
    "a bullet": (_bullet, [({"n": 1}, "", "Then Alexandria")]),
    "a text box": (_box, [({"n": 1}, "", "Source: us")]),
    "the notes": (lambda d: setattr(d.slides[0].notes_slide.notes_text_frame, "text", "Smile more"), [({"n": 1, "part": "notes"}, "Smile", "Smile more")]),
    "another picture": (_pic, [({"n": 5, "part": "picture"}, "", "")]),
}


@pytest.mark.parametrize("name", list(DECK))
def test_a_deck_edit_goes_back_alone(chat, name):
    fn, want = DECK[name]
    p = chat.d / "Pitch.pptx"
    _deck(p)
    old = _deck_all(p)

    def edit():
        d = Presentation(p)
        fn(d)
        next(s for s in d.slides if s.shapes.title.text == "Risks").placeholders[1].text = "The rent will rise"
        d.save(p)
    n = chat.turn(edit)
    ch = chat.file(n, "Pitch.pptx")["changes"]
    got = [c for c in ch if c["after"] != "The rent will rise"]
    assert len(ch) == len(got) + 1 and len(got) == len(want), ch
    for c, (where, before, after) in zip(got, want):
        assert where.items() <= c["where"].items() and (c["before"], c["after"]) == (before, after), c
    for c in got:
        assert not RE().put_back(chat.cp, n, "Pitch.pptx", c["id"])["kept"], c
    now = _deck_all(p)
    assert now[3][1] == "The rent will rise"
    now[3][1] = old[3][1]
    assert now == old


# ---- misclicks and the look ------------------------------------------------------------------------------------------------
def test_a_put_back_can_itself_be_taken_back(chat):
    R.make_files(chat.d)
    n = chat.turn(lambda: R.edit_files(chat.d))
    new = {p.name: p.read_bytes() for p in chat.d.iterdir()}
    for name in ("Budget.xlsx", "Summary.md", "shop.py"):
        ch = chat.file(n, name)["changes"]
        one = ch[0]["id"] if ch else None
        RE().put_back(chat.cp, n, name, one)
        assert (not (chat.d / name).exists()) or (chat.d / name).read_bytes() != new[name]
        r = RE().put_back(chat.cp, n, name, one, again=True)
        assert r["put_back"] == [name] and (chat.d / name).read_bytes() == new[name]
        assert chat.file(n, name)["state"] == "kept"
    assert chat.cp.revert_to_before(n, dry=True)["kept"] == []


def test_words_and_look_are_two_changes_and_the_look_goes_back_alone(chat):
    from openpyxl.styles import Font
    R.make_files(chat.d)
    p, q = chat.d / "Budget.xlsx", chat.d / "Proposal.docx"

    def edit():
        wb = openpyxl.load_workbook(p)
        wb["Prices"]["B2"] = 11
        wb["Prices"]["A1"].font = Font(bold=True)
        wb.save(p)
        d = docx.Document(q)
        d.paragraphs[1].runs[0].text = "The price is 120."
        d.paragraphs[2].runs[0].italic = True
        d.save(q)
    n = chat.turn(edit)
    for f in (p, q):
        ch = chat.file(n, f.name)["changes"]
        assert [c["where"]["type"] == "look" for c in ch] == [False, True], ch
        assert not RE().put_back(chat.cp, n, f.name, ch[1]["id"])["kept"]
    ws = openpyxl.load_workbook(p)["Prices"]
    assert (ws["B2"].value, ws["A1"].font.bold) == (11, False)
    d = docx.Document(q)
    assert d.paragraphs[1].text == "The price is 120." and not d.paragraphs[2].runs[0].italic


def test_a_file_the_running_reply_is_working_on_waits(chat):
    R.make_files(chat.d)
    n = chat.turn(lambda: R.edit_files(chat.d))
    chat.cp.begin_turn("next")
    with chat.cp.tool("shell", {"command": ["edit"]}):
        (chat.d / "shop.py").write_text("x = 1\n")
        r = RE().put_back(chat.cp, n, "shop.py")
        assert r["why"] == {"shop.py": "busy"} and (chat.d / "shop.py").read_text() == "x = 1\n"
        assert RE().put_back(chat.cp, n, "Budget.xlsx")["put_back"] == ["Budget.xlsx"]
    chat.cp.end_turn()
    assert [c["path"] for c in chat.cp.turns()[-1]["changed"]] == ["shop.py"]          # not the person's own put back


# ---- what the app does with it ---------------------------------------------------------------------------------------------
def test_the_page_can_load_every_script_it_names():
    """review.js was in index.html and not in the server's list of files it hands out: the button did nothing."""
    import re
    ui = R.REPO / "app" / "meshpool_harness" / "ui"
    server = (ui / "server.py").read_text(encoding="utf-8")
    known = re.search(r'fullmatch\(r"(/ui/\(app[^"]+)"', server).group(1)
    named = re.findall(r'"(/ui/[\w.]+\.(?:js|css))\?', (ui / "index.html").read_text(encoding="utf-8"))
    assert len(named) > 15 and not [n for n in named if n != "/ui/i18n.js" and not re.fullmatch(known, n)]


def test_the_agent_is_told_what_went_back_in_a_few_words():
    from meshpool_harness.ui.agent_api import put_back_note
    note = put_back_note({"3 Budget.xlsx": {"1-a": 'Prices B2 is "10" again, not "11"'}, "4 notes.md": {"all": "again: "}})
    assert 'put back these: Budget.xlsx (Prices B2 is "10" again, not "11").' in note and "your version again of: notes.md." in note


def test_a_new_file_that_was_put_back_still_counts_as_a_change_of_the_reply(chat):
    from meshpool_harness.ui.workbench import own_changes
    n = chat.turn(lambda: (chat.d / "notes.md").write_text("hi\n"))
    RE().put_back(chat.cp, n)
    assert not (chat.d / "notes.md").exists()
    assert own_changes(chat.cp.turns(), chat.d)[-1]["changed"][0]["back"] is True


def test_a_file_put_back_during_a_reply_is_not_shown_as_made_by_that_reply(chat):
    """The later reply showed a card for Budget.xlsx, which the person had put back meanwhile."""
    from types import SimpleNamespace
    from meshpool_harness.core import deliver as DL
    from meshpool_harness.ui import agent_api as A
    R.make_files(chat.d)
    n = chat.turn(lambda: R.edit_files(chat.d))
    s = SimpleNamespace(id="no-such-chat", cp=chat.cp, workdir=str(chat.d), _fs_mark=DL.snapshot(chat.d))
    ids = {f["path"]: f["changes"][0]["id"] for f in RE().review(chat.cp, n)["files"] if f["changes"]}
    A.Session.put_back(s, n, "Proposal.docx", ids["Proposal.docx"])
    A.Session.put_back(s, n, "Summary.md")
    (chat.d / "Pitch.pptx").write_bytes((chat.d / "Pitch.pptx").read_bytes() + b"\0")      # the reply's own work
    assert DL.changed_since(s._fs_mark, chat.d) == ["Pitch.pptx"]
