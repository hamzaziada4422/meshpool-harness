"""PR 6, review round 4: cases that break the branch, or that the branch breaks. Rules, stand-ins and Chromium only: no model, no network.
Rows K31 to K34 and K36 of scenarios-pr6.md."""
import os

import pytest

from meshpool_harness import capabilities as CAP
from tests.test_found_a5 import deck, files, look, repaired, Drawn, word  # noqa: F401
from tests.test_found_b3 import LAST, drawn, pg, reply  # noqa: F401
from tests.test_found_fix3_signs import MINE, said
from tests.test_look_review import _env, proj  # noqa: F401


# ---------- K31: a sign that is a dash --------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text, piece, seen", [("التسليم من 5 -10 أيام", "5 -10", "10- 5"), ("انظر الصفحات 12 -15 من التقرير", "12 -15", "15- 12"),
                                               ("الدوام من 9 -5 يوميا", "9 -5", "5- 9"), ("الخسارة -450 جنيه، راجع البند و-2.", "و-2", "2-و")],
                         ids=["days", "pages", "hours", "a clause after an amount"])
@pytest.mark.parametrize("draw", [(reply, LAST), (said, MINE)], ids=["answer", "own"])
def test_a_span_and_a_label_are_no_minus(pg, text, piece, seen, draw):  # noqa: F811
    """New on this branch: "5 to 10 days" is drawn as five and minus ten. Main draws all four right."""
    draw[0](pg, text)
    assert drawn(pg, draw[1], piece) == [seen]


# ---------- K32: a message that changes no file, and one that does ----------------------------------------------------------------------
@pytest.mark.parametrize("text", ["Traduis-moi ici le deuxième paragraphe de contrat.docx", "Übersetz mir Klausel 4 aus vertrag.docx", "Tradúceme la cláusula 4 de contrato.docx",
                                  "ترجملي هنا الفقرة التانية من contract.docx", "Est-ce qu'il faut corriger contrat.docx ?", "Muss ich vertrag.docx noch korrigieren?",
                                  "Corrige-moi si je me trompe : ventes.xlsx va jusqu'à mars ?", "صححني لو غلطان: recon.xlsx لحد مارس بس؟"])
def test_a_question_or_words_for_the_reply_change_no_file(text):
    """New on this branch: the model is told "This message changes a file that exists. Change that file". Main says nothing in these languages
    (the English twins are wrong on main too)."""
    assert not CAP.edits(text)


@pytest.mark.parametrize("text", ["As I said in the chat, change the date in report.docx to Friday", "You left it out in your reply: add the November column to sales.xlsx",
                                  "Update report.docx with the numbers in your reply", "Add the table in your answer to report.docx",
                                  "Correct report.docx with what you wrote in the chat", "The total in your answer is right, so fix it in sales.xlsx"])
def test_a_change_that_speaks_of_the_reply_is_still_a_change(text):
    """New on this branch, in plain English: main sees the edit in all six."""
    assert CAP.edits(text)


# ---------- K33: a file moved or deleted while the slides are put right ------------------------------------------------------------------
@pytest.mark.parametrize("gone", ["renamed", "deleted"])
def test_a_file_renamed_or_deleted_in_the_repair_does_not_come_back(proj, tmp_path, gone):  # noqa: F811
    """The slides are sent back; the person added "only the slides, please" or another name for the report meanwhile, and the model did it. Main brings
    back only the newest file of the turn, the one it looked at; this branch brings back every one."""
    def change(draw):
        deck(proj / "Board.pptx")
        if gone == "renamed":
            os.rename(proj / "Report.docx", proj / "October report.docx")
        else:
            os.remove(proj / "Report.docx")
    line, _, _ = repaired(proj, tmp_path, {}, change, broken_after=("Report.docx",))
    assert not (proj / "Report.docx").exists(), line
    assert "did not help" not in line, line


# ---------- K34: two files, one stem ------------------------------------------------------------------------------------------------------
def test_a_pdf_in_another_folder_is_not_the_export_of_this_one(proj, tmp_path):  # noqa: F811
    """en/Contract.docx and fr/Contract.pdf are two texts. The PDF is neither drawn nor named, and the footer says "all good"."""
    (proj / "en").mkdir()
    (proj / "fr").mkdir()
    draw = Drawn(tmp_path)
    _, line, _ = look(proj, files(proj, "en/Contract.docx", "fr/Contract.pdf"), draw)
    assert "Contract.pdf" in draw.names or "Contract.pdf" in line, line


# ---------- K36: time ----------------------------------------------------------------------------------------------------------------------
def test_a_long_row_of_readings_in_an_arabic_message_does_not_hold_the_page(pg):  # noqa: F811
    """The time grows with the square of the row: 40,000 numbers took 29 seconds, main under a millisecond."""
    ms = pg.evaluate("() => { const t = 'القراءات ' + '123 456 '.repeat(8000), a = performance.now(); userBody(t); return performance.now() - a; }")
    assert ms < 600, ms
