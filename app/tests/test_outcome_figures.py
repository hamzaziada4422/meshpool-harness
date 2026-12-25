"""Outcome checks on the files finance people work with: a rate is not there because another figure has the same digits, a
change asked for in two files is done in both, and the cell that was asked for is never "also changed"."""
import os
import shutil
import time

import pytest
from docx import Document
from openpyxl import Workbook, load_workbook

from meshpool_harness.agent import outcome as OC


@pytest.fixture
def job(tmp_path):
    d = tmp_path / "work"
    d.mkdir()
    wb = Workbook()
    for r in (["Discount rate", 0.08], ["Exit multiple", 9.5], ["Rent", 1200000], ["Growth", 0.19], ["Close date", "2026-03-31"], ["Value", "=B3/B1"]):
        wb.active.append(r)
    wb.save(d / "Model.xlsx")
    x = Document()
    x.add_paragraph("The discount rate is 8%. The value is 15.0m. Growth is 19%.")
    x.save(d / "Memo.docx")
    for f in d.iterdir():
        os.utime(f, (time.time() - 100,) * 2)
    old = tmp_path / "before"
    shutil.copytree(d, old)

    def run(asked, reply, cells=None, memo=None):
        time.sleep(0.1)
        t0 = time.time()
        if cells:
            wb = load_workbook(d / "Model.xlsx")
            for c, v in cells.items():
                wb.active[c] = v
            wb.save(d / "Model.xlsx")
        if memo:
            x = Document(d / "Memo.docx")
            x.paragraphs[0].text = x.paragraphs[0].text.replace(*memo)
            x.save(d / "Memo.docx")
        before = [(n, old / n, d / n) for n in ("Model.xlsx", "Memo.docx") if (old / n).read_bytes() != (d / n).read_bytes()]
        found = OC.problems(asked, reply, d, t0, [], "Model.xlsx Memo.docx", before=before) or OC.unasked(asked, reply, before)
        return [p.key for p in found]
    return run


@pytest.mark.parametrize("asked", [
    "In Model.xlsx change the discount rate to 9%", "Change the discount rate in Model.xlsx to 9.0%", "غيّر معدل الخصم في Model.xlsx إلى 9%",
    "In Model.xlsx set the exit multiple to 5x", "In Model.xlsx set the exit multiple to 9 EUR", "In Model.xlsx change the rent to 1.9m"])
def test_the_same_digits_in_another_figure_are_not_the_change(job, asked):
    assert job(asked, "Done." if asked.isascii() else "تم.") == ["unchanged:Model.xlsx"]


@pytest.mark.parametrize("asked", ["In Model.xlsx change the discount rate to 8%", "In Model.xlsx set the exit multiple to 9.5x", "In Model.xlsx set the rent to 1.2m",
                                   "In Model.xlsx set the rent to $1,200 thousand", "In Model.xlsx set the discount rate to 800 bps"])
def test_a_file_that_says_it_already_is_left_alone(job, asked):
    assert job(asked, "Done.") == []


@pytest.mark.parametrize("asked,cells", [
    ("In Model.xlsx change the discount rate to 9%", {"B1": 0.09}), ("غيّر معدل الخصم في Model.xlsx إلى 9%", {"B1": 0.09}),
    ("In Model.xlsx set the rent to 1.3m and the exit multiple to 10x", {"B3": 1300000, "B2": 10}),
    ("In Model.xlsx set the rent to 1.3m and the exit multiple to 10x", {"B3": 1300000, "B2": "10.0x"}),
    ("In Model.xlsx set growth to 250 bps", {"B4": 0.025}), ("In Model.xlsx set the discount rate to 9%", {"B1": 9})])
def test_the_change_that_was_asked_for_is_quiet(job, asked, cells):
    assert job(asked, "Done." if asked.isascii() else "تم.", cells) == []


def test_one_of_two_changes_is_named(job):
    assert job("In Model.xlsx set the rent to 1.3m and the exit multiple to 10x", "Both are in.", {"B3": 1300000}) == ["value:10x"]


@pytest.mark.parametrize("asked", ["Change the discount rate to 9% in Model.xlsx and Memo.docx", "غيّر معدل الخصم إلى 9% في Model.xlsx و Memo.docx",
                                   "In Memo.docx and Model.xlsx, change the discount rate to 9%"])
def test_a_change_asked_for_in_two_files_is_done_in_both(job, asked):
    done = "Both are changed." if asked.isascii() else "تم."
    assert job(asked, done, {"B1": 0.09}) == ["unchanged:Memo.docx"]
    assert job(asked, done, None, ("8%", "9%")) == []


@pytest.mark.parametrize("asked", ["In Model.xlsx change the discount rate to 9%. Memo.docx stays as it is.",
                                   "Change the discount rate to 9% in Model.xlsx and tell me what Memo.docx says about it"])
def test_a_file_that_is_only_mentioned_is_not_asked_to_change(job, asked):
    assert job(asked, "Done. The memo speaks of 8 percent.", {"B1": 0.09}) == []


# ---------------------------------------------------------------- what else changed is said with its place and its words
def _deck(p, last="Hire two people"):
    from pptx import Presentation
    d = Presentation()
    for t, b in (("Welcome", "Board meeting"), ("Costs rose 9%", "Energy is the main reason"), ("Next steps", last)):
        x = d.slides.add_slide(d.slide_layouts[1])
        x.shapes.title.text, x.placeholders[1].text = t, b
    d.save(p)


@pytest.mark.parametrize("asked,final,line,undo", [
    ("Make a new deck Short.pptx from slides 1 and 3 of Board.pptx.", "Short.pptx is ready with slides 1 and 3.",
     "Board.pptx was also changed, which you did not ask for: on slide 3 \u201cHire two people\u201d is now \u201cHire ten people\u201d.",
     "Undo takes back everything from this turn."),
    ("Créez une nouvelle présentation Short.pptx avec les diapositives 1 et 3 à partir de Board.pptx.", "Short.pptx est prêt.",
     "Board.pptx a aussi été modifié, ce que vous n\u2019avez pas demandé : diapositive 3, « Hire two people » est devenu « Hire ten people ».",
     "Le bouton Undo annule tout ce qui a été fait pour cette demande."),
    ("اعمل عرض جديد Short.pptx من Board.pptx", "العرض جاهز.",
     "تغيّر Board.pptx أيضًا وأنت لم تطلب ذلك: في الشريحة 3 «Hire two people» أصبحت «Hire ten people».",
     "زر التراجع يعيد كل ما تغيّر في هذا الطلب.")])
def test_a_source_that_was_changed_is_told_with_the_slide_and_the_words(tmp_path, asked, final, line, undo):
    _deck(tmp_path / "old.pptx"), _deck(tmp_path / "Board.pptx", "Hire ten people")
    got = OC.unasked(asked, final, [("Board.pptx", tmp_path / "old.pptx", tmp_path / "Board.pptx")])
    assert [p.line for p in got] == [line]
    assert OC.closing(asked, final, got) == f"{final}\n\n{line} {undo}"


def _doc(tmp_path, asked, old, new, final="Done.", name="notes.md"):
    a, b = tmp_path / "old.md", tmp_path / name
    a.write_text(old, encoding="utf-8"), b.write_text(new, encoding="utf-8")
    return [p.line for p in OC.unasked(asked, final, [(name, a, b)])]


BOOK = "Rent 1,200\nFood 500\nTotal 1,700\nNet margin 12.5%\nHeadcount 40\n"


@pytest.mark.parametrize("new,said", [
    ("Rent 1,300\nFood 500\nTotal 1,800\nNet margin 12.5%\nHeadcount 40\n", ""),                    # the total moves by the same 100
    ("Rent 1,300\nFood 500\nTotal 1,900\nNet margin 12.5%\nHeadcount 40\n", "Total 1,900"),          # this one does not
    ("Rent 1,300\nFood 500\nTotal 1,800\nNet margin 21.5%\nHeadcount 40\n", "Net margin 21.5%"),
])
def test_a_total_that_follows_is_known_by_its_sum_and_not_by_its_name(tmp_path, new, said):
    got = _doc(tmp_path, "Change the rent to 1,300 in notes.md", BOOK, new)
    assert (len(got) == 1 and said in got[0] and "the reply above does not say so" in got[0]) if said else got == []


@pytest.mark.parametrize("old,new,quiet", [
    ("Rent 1,200\nVAT 168\n", "Rent 1,300\nVAT 182\n", True),                                      # 14% of it, before and after
    ("Rent 1,200\nGrowth 20.0%\n", "Rent 1,300\nGrowth 30.0%\n", True),                            # against the same 1,000
    ("Rent 1,200\nShare 40.0%\nAll 3,000\n", "Rent 1,300\nShare 41.9%\nAll 3,100\n", True),
    ("Rent 1,200\nVAT 168\n", "Rent 1,300\nVAT 128\n", False),
    ("Rent 1,200\nGrowth 20.0%\n", "Rent 1,300\nGrowth 25.0%\n", False)])
def test_tax_growth_and_share_are_known_by_the_arithmetic(tmp_path, old, new, quiet):
    assert (_doc(tmp_path, "Change the rent to 1,300 in notes.md", old, new) == []) is quiet


def test_a_long_line_is_quoted_around_the_change(tmp_path):
    line = "The lender agrees to a facility of {} million euros under the terms that both parties have signed in the city of Lyon this spring.\nFee 2%\n"
    got = _doc(tmp_path, "Change the fee to 3% in notes.md", line.format(40), line.format(45).replace("2%", "3%"))
    assert "facility of 40 million euros" in got[0] and "facility of 45 million euros" in got[0] and "Lyon" not in got[0]


@pytest.mark.parametrize("asked,line", [
    ("Dans Model.xlsx, remplacez le taux par 9%", "Model.xlsx n\u2019a pas été modifié."), ("Mettez le taux à 9% dans Model.xlsx", "Model.xlsx n\u2019a pas été modifié."),
    ("In Model.xlsx change the discount rate to 9%", "Model.xlsx was not changed."), ("غيّر Discount rate إلى 9% في Model.xlsx", "لم يتغير Model.xlsx.")])
def test_the_person_is_told_in_their_own_language(job, tmp_path, asked, line):
    got = OC.problems(asked, "OK.", tmp_path / "work", time.time() + 5)
    assert [p.line for p in got] == [line]


@pytest.mark.parametrize("asked,lang", [
    ("Make the letter to Mme Dupont in letter.md shorter", "en"), ("Résumez le contrat", "fr"), ("Quel est le montant de la facture ?", "fr"),
    ("Change the résumé in cv.docx", "en"), ("Translate this to Arabic please: مرحبا", "en"), ("لخص report.docx", "ar"), ("DCF", "en")])
def test_which_language_a_request_is_in(asked, lang):
    assert OC.tongue(asked) == lang


def test_a_price_moved_from_one_file_to_another_is_not_called_unasked(tmp_path):
    (tmp_path / "offer.md").write_text("Offer\nPrice 4,200 EUR\n")
    got = _doc(tmp_path, "Move the price from letter.md to offer.md", "Dear Sara\nPrice 4,200 EUR\n", "Dear Sara\n", "Moved.", "letter.md")
    assert len(got) == 1 and "did not ask" not in got[0] and "\u201cPrice 4,200 EUR\u201d was removed" in got[0]


def test_a_reply_that_only_names_the_file_has_not_told_of_the_change(tmp_path):
    ask, old, new = "Make short.md from letter.md", "Pay two people\n", "Pay ten people\n"
    assert "ten people" in _doc(tmp_path, ask, old, new, "short.md is made from letter.md.", "letter.md")[0]
    assert _doc(tmp_path, ask, old, new, "short.md is ready. I also changed two to ten in letter.md.", "letter.md") == []
