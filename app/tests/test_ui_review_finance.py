"""The change view in the real app on finance files: an operating model, a covenant table in Word and a deck with a chart, changed
in one reply with the app's own tool. English, French and Arabic files in the English screen (the screen has no Arabic any more,
the files do). One change goes back, what moved because of it follows, and the rest stays. Invented companies."""
from __future__ import annotations

import os
from pathlib import Path

import openpyxl
import pytest
import review_support as R
from docx import Document
from test_ui_review_edits import _changes, _open, _row, _until, app, pw  # noqa: F401 - fixtures

from tests import exact_book, test_exact_deck as deck, test_exact_word_covenants as cov


@pytest.mark.parametrize("lang,theme,width", [("en", "light", 1280), ("fr", "dark", 1280), ("ar", "light", 420)])
def test_a_reply_on_a_model_an_agreement_and_a_pack(app, pw, tmp_path, lang, theme, width):  # noqa: F811
    d = tmp_path / "Deal"
    d.mkdir()
    w = exact_book.build(d / "Model.xlsx", lang)
    cov.agreement(d / "Facility.docx", lang)
    dw = deck.build(d / "Pack.pptx", lang)
    _name, lev, _rule, old, new, _head, limit, *_ = cov.WORDS[lang]
    was = {p.name: R.parts(p) for p in d.iterdir()}
    edit = lambda name, *ops: ["edit_office_file", {"path": name, "operations": list(ops)}]                    # noqa: E731
    sid = app.new_chat(d)
    v = app.ask(sid, f"Lower the rent growth {lang}", [
        edit("Model.xlsx", {"op": "set_cell", "sheet": w["inputs"], "cell": "B3", "value": 0.025}),
        edit("Facility.docx", {"op": "set_table_cell", "table": 1, "row": 2, "column": 2, "text": new}),
        edit("Pack.pptx", {"op": "set_chart_data", "slide": 3, "categories": dw["years"], "series": {dw["ser"]: [10.0, 11.0, 12.6]}})])
    assert len(v["turns"][-1]["changed"]) == 3, v["turns"][-1]
    pg = _open(pw, app, sid, "en", theme, width)
    _changes(pg)
    book = _row(pg, "Model.xlsx")
    assert _until(lambda: "…" not in book.inner_text(), 60), book.inner_text()
    text = book.inner_text()
    assert w["rent"] in text and "3.0%" in text and "2.5%" in text and "What moved with it" in text and "Net debt / EBITDA" in text and w["ebitda"] in text, text
    text = _row(pg, "Facility.docx").inner_text()
    assert lev in text and limit in text and old in text and new in text, text
    text = _row(pg, "Pack.pptx").inner_text()
    assert dw["ser"] + ("\u060c " if lang == "ar" else ", ") + "2028" in text and "12.1" in text and "12.6" in text and "11" not in text, text
    left = pg.evaluate("[...document.querySelectorAll('#rv .rv-where')].map(e => Math.round(e.getBoundingClientRect().left))")
    assert len(set(left)) == 1, "a name in Arabic stands on the other side of the English page"
    assert pg.evaluate("document.documentElement.scrollWidth") <= width + 1
    if os.environ.get("RV_SHOTS"):
        pg.evaluate("for (let e = document.querySelector('#rv'); e && e !== document.body; e = e.parentElement) { e.style.overflow = 'visible'; e.style.maxHeight = 'none'; }")
        pg.set_viewport_size({"width": width, "height": 1500})
        pg.screenshot(path=str(Path(os.environ["RV_SHOTS"]) / f"rv_{lang}.png"))
        pg.set_viewport_size({"width": width, "height": 860})
    book.locator('.rv-change [data-rv="back"]').first.click()
    assert _until(lambda: openpyxl.load_workbook(d / "Model.xlsx")[w["inputs"]]["B3"].value == 0.03), book.inner_text()
    assert _until(lambda: book.locator(".rv-moved").count() == 0, 60), "results that went back are still listed as moved"
    assert Document(d / "Facility.docx").tables[0].cell(1, 1).text == new, "a put back in the model touched the agreement"
    pg.locator('#rv [data-rv="back_all"]').click()
    assert _until(lambda: all(R.parts(d / n) == x for n, x in was.items())), [n for n, x in was.items() if R.parts(d / n) != x]
    assert not pg.errors
