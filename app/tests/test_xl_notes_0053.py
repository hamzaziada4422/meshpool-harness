"""X4: the comments of a sheet are read with their cell and author, and the shown form where it says more."""
import datetime
import zipfile

import openpyxl
import pytest
from openpyxl.comments import Comment

from meshpool_harness import docread, xl_notes as XN


@pytest.fixture
def book(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Code", "Share", "Amount", "Due", "Plain"])
    for i, n in enumerate((123, 77), start=2):
        ws.append([n, 0.155, 5000, datetime.date(2026, 5, 3), 1234])
        for c, f in zip("ABCD", ("00000", "0.0%", '[$EGP] #,##0', "dd/mm/yyyy")):
            ws[f"{c}{i}"].number_format = f
        ws[f"E{i}"].number_format = "#,##0"
    ws["C2"].comment = Comment("Omar:\nNot approved, ask Sara", "Omar")
    ws["C3"].comment = Comment("Second", "Mona")
    wb.create_sheet("Quiet")["A1"] = 1
    wb.save(tmp_path / "b.xlsx")
    return tmp_path / "b.xlsx"


def test_the_reader_gives_the_comments_and_what_excel_shows(book):
    text = docread.extract(book)
    assert "Comments on cells:\n- C2 (Omar): Not approved, ask Sara\n- C3 (Mona): Second" in text
    assert "| 00123 | 0.155 | 5000 |" in text and "| 00077 |" in text
    line = next(x for x in text.splitlines() if x.startswith("[Shown in Excel"))
    assert line == ("[Shown in Excel: A2:A3 like 00123 (stored 123); B2:B3 like 15.5% (stored 0.155); C2:C3 like EGP 5,000 "
                    "(stored 5000); D2:D3 like 03/05/2026 (stored 2026-05-03 00:00:00)]")
    assert text.count("Comments on cells") == 1


def test_a_range_gives_only_its_own(book):
    text = docread.xlsx_range(book, "Sheet!B3:C3")
    assert "- C3 (Mona): Second" in text and "Omar" not in text and "C3 like EGP 5,000" in text and "A2" not in text


@pytest.mark.parametrize("v,fmt,want", [
    (5, "00", ("zeros", "05")), (12, "00", ("", "")), (0, "0.00", ("", "")), (0.5, "0.00", ("", "")), (5, "#,##0.00", ("", "")),
    (-5, '"$"#,##0.00', ("currency", "-$5.00")), (0.2, "0%", ("percent", "20%")), ("x", "0%", ("", "")), (True, "0%", ("", "")),
    (datetime.datetime(2026, 5, 3), "d-mmm-yy", ("date", "3-May-26")), (datetime.datetime(2026, 5, 3), "yyyy-mm-dd", ("", "")),
    (datetime.datetime(2026, 5, 3, 9), "dd/mm/yyyy hh:mm", ("", ""))])
def test_shown(v, fmt, want):
    assert XN.shown(v, fmt) == want


def test_threaded_comments_come_with_their_author_and_replies(book):
    T = "http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments"
    with zipfile.ZipFile(book) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    name = next(n for n in parts if "comment" in n.lower() and n.endswith(".xml"))
    parts[name] = parts[name].replace(b"Second", b"[Threaded comment]&#10;&#10;Your version of Excel allows ...&#10;&#10;Comment:&#10;    Second")
    parts["xl/threadedComments/threadedComment1.xml"] = (
        f'<ThreadedComments xmlns="{T}"><threadedComment ref="C3" personId="{{1}}" id="a"><text>Second</text></threadedComment>'
        f'<threadedComment ref="C3" personId="{{2}}" id="b" parentId="a"><text>Agreed</text></threadedComment></ThreadedComments>').encode()
    parts["xl/persons/person.xml"] = (f'<personList xmlns="{T}"><person displayName="Mona Adel" id="{{1}}"/>'
                                      f'<person displayName="Ali" id="{{2}}"/></personList>').encode()
    rels = "xl/worksheets/_rels/sheet1.xml.rels"
    parts[rels] = parts[rels].replace(b"</Relationships>", b'<Relationship Id="t1" Type="http://schemas.microsoft.com/office/2017/10/'
                                      b'relationships/threadedComment" Target="../threadedComments/threadedComment1.xml"/></Relationships>')
    with zipfile.ZipFile(book, "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)
    got = XN.comments(book)["Sheet"]
    assert sorted(got) == [("C2", "Omar", "Omar:\nNot approved, ask Sara"), ("C3", "Ali", "Agreed"), ("C3", "Mona Adel", "Second")]
