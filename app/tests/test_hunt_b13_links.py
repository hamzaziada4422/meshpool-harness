"""A tracked change of the address a link shows: the link stays, as the change may be turned down, and the answer says so. Round 13 of the hunt."""
import docx
import pytest
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from meshpool_harness.agent import office_mcp_server as O

MAIL, WEB = "mailto:ali@nile.example", "https://nile.example/booking"
STAYS = "once the change is accepted"


def _edit(tmp_path, shown, goes, *steps, where="body"):
    """(what the tool says, where the link goes, the words when all is accepted, the words when all is turned down)"""
    d = docx.Document()
    p = {"body": lambda: d.add_paragraph("Write to "), "footer": lambda: d.sections[0].footer.paragraphs[0], "cell": lambda: d.add_table(1, 2).cell(0, 1).paragraphs[0]}[where]()
    h, r, t = (OxmlElement(f"w:{x}") for x in ("hyperlink", "r", "t"))
    h.set(qn("r:id"), p.part.relate_to(goes, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True))
    t.text = shown
    r.append(t)
    h.append(r)
    p._p.append(h)
    p.add_run(" today." if where != "cell" else "")
    d.save(tmp_path / "Letter.docx")
    said, _ = O.edit_office_file(path=str(tmp_path / "Letter.docx"), operations=list(steps), in_place=True)
    d = docx.Document(tmp_path / "Letter.docx")
    part = d.sections[0].footer.part if where == "footer" else d.part
    h, = (x for x in part.element.iter(qn("w:hyperlink")))

    def words(gone, kind):
        return "".join(t.text for t in h.iter(qn(kind)) if not any(a.tag == qn(gone) for a in t.iterancestors()))
    return said, part.rels[h.get(qn("r:id"))].target_ref, words("w:del", "w:t"), words("w:ins", "w:t") + "".join(t.text for t in h.iter(qn("w:delText")))


def _track(find, new, **more):
    return {"op": "tracked_replace", "find": find, "replace": new, **more}


@pytest.mark.parametrize("where, step", [
    ("body", _track("ali@nile.example", "mona@nile.example")), ("footer", _track("ali@nile.example", "mona@nile.example")),
    ("body", {"op": "replace_text", "tracked": True, "find": "ali@nile.example", "replace": "mona@nile.example"}),
    ("cell", {"op": "set_table_cell", "table": 1, "row": 1, "column": 2, "text": "mona@nile.example", "tracked": True})])
def test_where_the_link_still_goes_is_said(tmp_path, where, step):
    said, goes, now, was = _edit(tmp_path, "ali@nile.example", MAIL, step, where=where)
    assert goes == MAIL and now == "mona@nile.example" and was.startswith("ali@nile.example")
    assert f"the link of 'mona@nile.example' still goes to {MAIL}" in said and STAYS in said


def test_part_of_the_address_words_over_a_mail_link_and_another_page(tmp_path):
    for i, (shown, goes, step) in enumerate([("ali@nile.example", MAIL, _track("ali", "mona", whole_word=False)), ("ali@nile.example", MAIL, _track("ali@nile.example", "our office")),
                                             (WEB, WEB, _track(WEB, "https://delta.example/x"))]):
        (tmp_path / str(i)).mkdir()
        said, to, *_ = _edit(tmp_path / str(i), shown, goes, step)
        assert to == goes and f"still goes to {goes}" in said


@pytest.mark.parametrize("shown, goes, step", [
    (WEB, WEB, _track(WEB, "booking form")), ("booking form", WEB, _track("booking form", "form")), ("ali@nile.example", MAIL, _track("ali@nile.example", "Ali@nile.example")),
    ("ali@nile.example", MAIL, _track("today", "now")), ("ali@nile.example", MAIL, {"op": "tracked_delete", "find": "ali@nile.example"}),
    ("ali@nile.example", MAIL, {"op": "tracked_insert_after", "find": "ali@nile.example", "text": " (Ali)"})])
def test_a_link_that_stays_right_raises_no_remark(tmp_path, shown, goes, step):
    said, to, *_ = _edit(tmp_path, shown, goes, step)
    assert to == goes and "the link of" not in said and "tracked change in 1 place(s)" in said


def test_without_tracking_the_link_goes_along(tmp_path):
    said, goes, *_ = _edit(tmp_path, "ali@nile.example", MAIL, {"op": "replace_text", "find": "ali@nile.example", "replace": "mona@nile.example"})
    assert goes == "mailto:mona@nile.example" and STAYS not in said
