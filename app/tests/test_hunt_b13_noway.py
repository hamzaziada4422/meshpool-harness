"""A conversion that can never work is not called slow: the answer says so and names the tool that makes the file (hunt 13.1-h17)."""
import docx
import openpyxl
import pptx
import pytest

from meshpool_harness.agent import office_mcp_server as O


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    d = docx.Document()
    d.add_paragraph("Parents evening")
    d.save(tmp_path / "letter.docx")
    wb = openpyxl.Workbook()
    wb.active["A1"] = "Class"
    wb.save(tmp_path / "list.xlsx")
    wb.save(tmp_path / "list.data")
    pptx.Presentation().save(tmp_path / "deck.pptx")
    (tmp_path / "list.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    (tmp_path / "notes.md").write_text("# Notes\n", encoding="utf-8")
    (tmp_path / "page.html").write_text("<html><body><p>Hello</p></body></html>", encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("name, to, tool", [
    ("list.xlsx", "docx", "make_document"), ("list.xlsx", ".PPTX", "make_deck"), ("deck.pptx", "docx", "make_document"), ("deck.pptx", "odt", "make_document"),
    ("letter.docx", "xlsx", ".csv"), ("letter.docx", "pptx", "make_deck"), ("list.csv", "docx", "make_document"), ("notes.md", "xlsx", ".csv"),
    ("deck.pptx", "xlsx", ".csv"), ("list.data", "docx", "make_document")])
def test_it_is_said_at_once_and_the_tool_is_named(proj, monkeypatch, name, to, tool):
    monkeypatch.setattr(O, "_soffice", lambda: pytest.fail("LibreOffice was asked"))
    said, bad = O.convert_document(name, to)
    assert bad and tool in said and "was not converted" in said and "again changes nothing" in said and "slow" not in said


@pytest.mark.skipif(not O._soffice(), reason="no LibreOffice")
def test_what_can_be_converted_still_is_and_an_unknown_kind_is_not_called_slow(proj):
    for name, to in [("list.xlsx", "ods"), ("list.xlsx", "html"), ("letter.docx", "odt"), ("letter.docx", "txt"), ("deck.pptx", "odp"), ("list.csv", "xlsx"),
                     ("notes.md", "docx"), ("notes.md", "odt"), ("page.html", "odt"), ("list.xlsx", "pdf"), ("deck.pptx", "pdf")]:
        said, bad = O.convert_document(name, to)
        assert not bad and said.startswith("Saved") and (proj / f"{name.split('.')[0]}.{to}").exists(), said
    (proj / "table.txt").write_text("a\tb\n1\t2\n", encoding="utf-8")
    for name, to, tool in [("page.html", "docx", "make_document"), ("table.txt", "xlsx", ".csv"), ("list.xlsx", "epub", "the tool for that kind")]:
        said, bad = O.convert_document(name, to)
        assert bad and tool in said and "again changes nothing" in said and "slow" not in said
