"""Every page of a long deck is shown when it is viewed: sheets of a long deck, the questions a look asks,
and a plain error when this install cannot draw pages."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Inches, Pt

from meshpool_harness import ocr
from meshpool_harness import view as V
from meshpool_harness.agent import after_build as AB
from meshpool_harness.office_runtime import Unavailable

ASK_LOOK = (
    "Look at each page you wrote as its reader; a page the person gave you stays as it is. 1. Is the title true for every figure on the page "
    "(\"the only one\", \"the highest\")? 2. Is a part of the page empty, crowded or cut off? "
    "3. Does a chart or a figure say again what stands beside it? 4. Does one colour mean one thing "
    "in the whole deck? 5. Does a condition that matters stand only in small print? "
    "6. Does a bold start name what its line says? 7. Is something they asked to see missing, such as a measure of a comparison? Name each page "
    "that fails, repair all of them in one go, look at those once more, then stop."
)
NO_OFFICE = (
    "pages can't be drawn on this install; do not look for a program or install one; "
    "what d.save() checked stands; tell the person in one sentence that the pages were not looked at"
)


def _soffice() -> bool:
    from engines.forge.common import find_soffice
    return bool(find_soffice())


needs_office = pytest.mark.skipif(not _soffice(), reason="LibreOffice is not available here")


def _deck(path: Path, n: int, title: str = "Slide") -> Path:
    prs = Presentation()
    blank = prs.slide_layouts[6]
    for i in range(1, n + 1):
        s = prs.slides.add_slide(blank)
        box = s.shapes.add_textbox(Inches(0.5), Inches(0.4), Inches(8), Inches(1))
        run = box.text_frame.paragraphs[0].add_run()
        run.text = f"{title} {i} of {n}"
        run.font.size = Pt(28)
    prs.save(path)
    return path


def _pdf(path: Path, n: int) -> Path:
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument.new()
    for _ in range(n):
        pdf.new_page(400, 300)
    pdf.save(str(path))
    return path


def _call(path, pages=None):
    args = {"path": str(path)}
    if pages is not None:
        args["pages"] = pages
    return {"function": {"name": "view_output", "arguments": json.dumps(args)}}


def _png(path: Path) -> Path:
    Image.new("RGB", (40, 30), "white").save(path)
    return path


# ---------- 1. all pages of a longer deck ------------------------------------------------------------------------------
@needs_office
def test_a_long_deck_is_drawn_as_sheets_of_four(tmp_path, monkeypatch):
    p = _deck(tmp_path / "long.pptx", 12)
    r = V.render(str(p), out_dir=tmp_path / "out")
    labels = [lb for lb, _ in r["shots"]]
    assert labels == ["pages 1 to 4 of 12", "pages 5 to 8 of 12", "pages 9 to 12 of 12"]
    notes = " ".join(r["notes"]).lower()
    assert "every page" in notes and "small" in notes and "pages" in notes
    for _, f in r["shots"]:
        with Image.open(f) as im:
            assert im.width == 1800
    assert "Slide 1 of 12" in V.texts[r["shots"][0][1]]
    assert "Slide 4 of 12" in V.texts[r["shots"][0][1]]
    assert "Slide 12 of 12" in V.texts[r["shots"][2][1]]
    monkeypatch.setattr(ocr, "available", lambda: False)
    seen = V.reading(r["shots"])
    assert "Slide 1 of 12" in seen and "Slide 12 of 12" in seen


@needs_office
def test_eight_pages_pages_asked_and_other_files_stay_as_they_are(tmp_path):
    eight = _deck(tmp_path / "eight.pptx", 8)
    r = V.render(str(eight), out_dir=tmp_path / "e")
    assert [lb for lb, _ in r["shots"]] == [f"page {i} of 8" for i in range(1, 9)]
    long = _deck(tmp_path / "long.pptx", 12)
    asked = V.render(str(long), pages="2,5", out_dir=tmp_path / "p")
    assert [lb for lb, _ in asked["shots"]] == ["page 2 of 12", "page 5 of 12"]
    pdf = _pdf(tmp_path / "long.pdf", 12)
    pages = V.render(str(pdf), out_dir=tmp_path / "d")
    assert len(pages["shots"]) == 8
    assert pages["shots"][0][0] == "page 1 of 12"
    assert any("first 8" in n for n in pages["notes"])


@needs_office
def test_a_deck_over_thirty_two_pages_stops_at_thirty_two(tmp_path):
    p = _deck(tmp_path / "huge.pptx", 34)
    r = V.render(str(p), out_dir=tmp_path / "out")
    assert len(r["shots"]) == 8
    assert r["shots"][0][0] == "pages 1 to 4 of 34"
    assert r["shots"][-1][0] == "pages 29 to 32 of 34"
    assert "Only the first 32 are shown small" in " ".join(r["notes"]) and "Every page" not in " ".join(r["notes"])


def test_a_whole_deck_look_counts_the_pages_it_showed(tmp_path):
    long = _deck(tmp_path / "long.pptx", 12)
    assert AB.parts("view_output", _call(long)) == [str(i) for i in range(1, 13)]
    huge = _deck(tmp_path / "huge.pptx", 40)
    assert AB.parts("view_output", _call(huge)) == [str(i) for i in range(1, 33)]
    eight = _deck(tmp_path / "eight.pptx", 8)
    assert AB.parts("view_output", _call(eight)) == [str(i) for i in range(1, 9)]
    assert AB.parts("view_output", _call(long, "9-12")) == ["9", "10", "11", "12"]
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF")
    assert AB.parts("view_output", _call(pdf)) == [str(i) for i in range(1, 9)]


# ---------- 2. what to look for ----------------------------------------------------------------------------------------
def test_view_output_asks_the_reader_questions_once_before_the_page_text(tmp_path, monkeypatch):
    from meshpool_harness.agent import browser_mcp_server as BM
    monkeypatch.setattr(ocr, "available", lambda: False)
    shot = _png(tmp_path / "p.png")
    V.texts[shot] = "Quarter sales"

    def fake_render(path, pages=None, out_dir=None, launch=None, width=1280, made=()):
        return {"kind": "office", "shots": [("page 1 of 1", shot)], "notes": ["1 page in all."],
                "file": str(tmp_path / "q.pptx")}

    monkeypatch.setattr(V, "render", fake_render)
    (tmp_path / "q.pptx").write_bytes(b"PK")
    out = BM.view_output(str(tmp_path / "q.pptx"))
    body = out[0]["text"]
    assert ASK_LOOK in body
    assert body.index(ASK_LOOK) < body.index("Quarter sales")
    assert body.count(ASK_LOOK) == 1
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF")

    def fake_pdf(path, pages=None, out_dir=None, launch=None, width=1280, made=()):
        return {"kind": "pdf", "shots": [("page 1 of 1", shot)], "notes": ["1 page in all."], "file": str(pdf)}

    monkeypatch.setattr(V, "render", fake_pdf)
    other = BM.view_output(str(pdf))
    assert ASK_LOOK not in other[0]["text"]


def test_view_output_asks_the_reader_questions_once_before_ocr_text(tmp_path, monkeypatch):
    from meshpool_harness.agent import browser_mcp_server as BM
    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "read_image", lambda img, lang: {"text": "WORDS READ", "script": "multi", "confidence": 1.0})
    shot = _png(tmp_path / "p.png")
    p = tmp_path / "q.pptx"
    p.write_bytes(b"PK")

    def fake_render(path, pages=None, out_dir=None, launch=None, width=1280, made=()):
        return {"kind": "office", "shots": [("page 1 of 1", shot)], "notes": ["1 page in all."], "file": path}

    monkeypatch.setattr(V, "render", fake_render)
    body = BM.view_output(str(p))[0]["text"]
    assert body.count(ASK_LOOK) == 1
    assert body.index(ASK_LOOK) < body.index("WORDS READ")


def test_the_look_questions_are_a_constant_in_view():
    assert V.LOOK_QUESTIONS == ASK_LOOK


# ---------- 3. no LibreOffice ------------------------------------------------------------------------------------------
def test_view_output_without_libreoffice_says_not_to_install_one(tmp_path, monkeypatch):
    from meshpool_harness.agent import browser_mcp_server as BM
    from meshpool_harness.agent.mcp_stdio import ToolFailed
    p = tmp_path / "q.pptx"
    p.write_bytes(b"PK")

    def boom(*a, **k):
        raise Unavailable()

    monkeypatch.setattr(V, "render", boom)
    with pytest.raises(ToolFailed) as e:
        BM.view_output(str(p))
    msg = str(e.value)
    assert "pages can't be drawn on this install" in msg
    assert "do not look for a program or install one" in msg
    assert "d.save()" in msg
    assert "not looked at" in msg
    assert "Run view_output once more" not in msg


def test_view_output_with_libreoffice_keeps_the_old_draw_error(tmp_path, monkeypatch):
    from meshpool_harness.agent import browser_mcp_server as BM
    from meshpool_harness.agent.mcp_stdio import ToolFailed
    p = tmp_path / "q.pptx"
    p.write_bytes(b"PK")

    def boom(*a, **k):
        raise RuntimeError("conversion failed")

    monkeypatch.setattr(V, "render", boom)
    with pytest.raises(ToolFailed) as e:
        BM.view_output(str(p))
    assert str(e.value) == (
        "conversion failed\nThe pages were not drawn, so they were not checked. Run view_output once more. If "
        "it fails again, say in your answer that the pages were not checked visually, and why.")
