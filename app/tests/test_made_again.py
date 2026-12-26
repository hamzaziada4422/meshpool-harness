"""A document made again never silently replaces the one the person edited, and is still one file when they did not."""
from __future__ import annotations

import pytest
from docx import Document

from meshpool_harness import outname
from meshpool_harness.agent import office_mcp_server as O

ASKS = {"en": ("Write the covenant memo for Harbour Lane", "Covenant memo.docx", "# Covenant memo\n\nNet debt to EBITDA is {}x."),
        "fr": ("Rédige la note sur les covenants", "Note covenants.docx", "# Note covenants\n\nLe ratio dette nette sur EBE est de {}x."),
        "ar": ("اكتب مذكرة التعهدات المالية", "مذكرة التعهدات.docx", "# مذكرة التعهدات\n\nنسبة صافي الدين إلى الأرباح {}x.")}


@pytest.fixture(params=list(ASKS))
def made(request, tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setenv("MH_CLARITY", "0")
    monkeypatch.setattr(outname, "_recent", lambda: [])
    for d in ("_WROTE", "_LEFT", "_RENAMED"):
        monkeypatch.setattr(O, d, {})
    asked, name, text = ASKS[request.param]
    tool = O._as_mcp(O.make_document, O.TOOLS["make_document"][2])

    def make(figure, ask=asked):
        return tool(markdown=text.format(figure), filename=name, _asked=ask, _chat="c1")
    return tmp_path, make, asked


def docs(p):
    return {f.name: f.read_bytes() for f in p.glob("*.docx")}


def words(p):
    return "\n".join(x.text for x in Document(p).paragraphs)


def test_the_correction_of_a_moment_ago_is_the_same_file(made):
    folder, make, _ = made
    make("3.2")
    make("3.4")
    assert len(docs(folder)) == 1 and "3.4x" in words(next(folder.glob("*.docx")))


def test_the_one_the_person_edited_stays_and_the_reply_says_so(made):
    folder, make, asked = made
    make("3.2")
    (name,) = docs(folder)
    d = Document(folder / name)
    d.add_paragraph("My own line")
    d.save(folder / name)
    was = (folder / name).read_bytes()
    said = make("3.4")                                        # the same words sent again
    assert (folder / name).read_bytes() == was and f"{name} was changed by the user" in said
    make("3.6", asked + " !")                                 # and another message
    assert (folder / name).read_bytes() == was and len(docs(folder)) == 3
    assert sorted(w[-5:-1].strip() for n in docs(folder) if n != name for w in [words(folder / n)]) == ["3.4x", "3.6x"]
