import pytest
from pptx import Presentation

from meshpool_harness import office_intent as OI
from meshpool_harness.agent import toolset as TS
from tests import bring_files as BF


@pytest.mark.parametrize("text", [
    "edit slide 3 of Board.pptx", "change the title on slide 3 of Board.pptx to X", "fix slide 4 of Board.pptx",
    "slide 2: make the chart bigger", "edit the title on slide 2"])
def test_slide_edits_are_revisions(text):
    from meshpool_harness.office_intent import deck_followup
    assert deck_followup(text, "Board.pptx")


def test_no_deck_is_not_a_followup():
    from meshpool_harness.office_intent import deck_followup
    assert not deck_followup("edit slide 3", "")


def test_new_deck_request_still_not_a_followup():
    from meshpool_harness.office_intent import deck_followup
    assert not deck_followup("make a new deck on pricing", "Board.pptx")


def _deck(path, n=4):
    prs = Presentation()
    for k in range(n):
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = f"T{k + 1}"
    prs.save(str(path))


def test_title_edit_only_touches_that_slide(tmp_path):
    from engines.forge.engine import edit_slide_title
    d = tmp_path / "Board.pptx"
    _deck(d)
    r = edit_slide_title("change the title on slide 2 of Board.pptx to Hello there", str(d), workdir=str(tmp_path / "w"))
    assert r["ok"]
    assert [s.shapes.title.text for s in Presentation(str(d)).slides] == ["T1", "Hello there", "T3", "T4"]
    assert (tmp_path / "w" / "undo" / "Board.pptx").is_file()


def test_title_edit_out_of_range(tmp_path):
    from engines.forge.engine import edit_slide_title
    d = tmp_path / "Board.pptx"
    _deck(d, 2)
    r = edit_slide_title("change the title on slide 9 to X", str(d), workdir=str(tmp_path / "w"))
    assert r["ok"] is False and "no slide 9" in r["answer"]


def test_non_title_edit_is_not_a_title_change(tmp_path):
    from engines.forge.engine import edit_slide_title
    d = tmp_path / "Board.pptx"
    _deck(d)
    assert edit_slide_title("fix slide 4", str(d), workdir=str(tmp_path / "w")) is None


# ---------------------------------------------------------------- "add a slide", said in many ways (package B4 of "bring your files")
NEW_SLIDE = [
    'add a slide about pricing', 'can you add one more slide on pricing', 'I need another slide for pricing', 'put in a pricing slide', 'new slide: pricing',
    'add a slide on pricing to this deck', 'أضف شريحة عن التسعير', 'محتاج سلايد زيادة عن الأسعار', 'ad a slied abuot pricng',
    'ajoute une diapositive sur les prix', 'ضيف slide عن pricing', 'add slides on hiring', 'add two slides about hiring', 'add the pricing slide',
    'insert a slide after page 3', 'could you please include a new pricing slide?', 'we need one more slide on pricing', "let's have a slide on pricing",
    'Can we get an extra slide with the prices', 'make another slide about pricing', 'make a slide about pricing in this deck',
    'create a new slide for pricing', 'one more slide on pricing please', 'another slide: prices', 'a slide about pricing, please',
    'how about another slide on pricing?', 'why not add a slide on pricing?', 'squeeze in a slide on pricing', 'isnert anohter sldie on pricing',
    'adding a slide on pricing would help', 'update this add a slide showing how meshpool is better than github copilot', 'Please add 2 slides on pricing',
    'the deck needs a slide on pricing', 'there is no pricing slide. add one slide for it', "I'd like a slide on pricing before the closing",
    'ضيف سلايد عن الأسعار', 'عايز شريحة جديدة عن الأسعار', 'عاوز سلايد كمان عن التسعير', 'ممكن تضيف شريحة عن التسعير؟', 'شريحة جديدة: التسعير',
    'كمان سلايد عن الأسعار', 'اعمل سلايد جديد عن الأسعار', 'زود شريحة للأسعار بعد الصفحة 3', 'أبغى شريحة إضافية عن الأسعار', 'نحتاج شريحة عن المخاطر',
    'حط سلايد عن الأسعار', 'لو سمحت أضف لي شريحة واحدة عن التسعير', 'ياريت تزود سلايد عن الاسعار', 'il me faut une diapo de plus sur les prix',
    'rajoute une slide sur les tarifs', 'nouvelle diapo : tarifs', 'insérer une nouvelle diapositive sur les prix', "j'ai besoin d'une diapo sur les prix",
    'peux-tu ajouter une diapositive ?', 'je voudrais une autre slide sur les prix', 'add a slide pls عن الأسعار', 'محتاج another slide عن pricing',
    'is it possible to add a slide on pricing?', 'Is it OK to add a slide on pricing', 'is there any way to get another slide on pricing?', 'keep the slides as they are and add one about pricing', 'are you able to add a pricing slide?',
    'there should be a slide on pricing', 'there needs to be another slide about pricing', 'the deck should have a slide on pricing', 'Add a slide 4 about pricing',
    'insert a new slide 5 on pricing', 'slide on pricing please', 'slide about our three plans, pls', 'زود شريحة ٧ عن الأسعار', 'أضف شريحة 4 حول التسعير',
    'ajoute une diapo 4 sur les prix', 'extend the deck with a pricing slide', 'finish the deck with a slide on pricing', 'follow slide 4 with a slide on pricing',
    'slip in something on pricing as a new slide', 'I need two slides made on pricing', 'add a slide on the products we removed', 'add a slide on merged accounts',
    'add a slide, keep it at 6 pages', "add a slide for pricing and don't change the other slides",
    'please dont touch slide 2, but add a new slide on pricing', 'Add a pricing slide with a table: Basic 900, Pro 2400',
]
NO_NEW_SLIDE = [
    'I need three slides deleted', 'I want two slides merged into one', 'Can we have two slides swapped?', 'include the slides in the email', 'attach and include our slides',
    'I want a few slides shorter', 'I need two slides on costs merged into one', "I'd like some slides removed", 'we need two slides to be translated', 'I want a slide by slide summary',
    'the slide on pricing needs a chart please', 'slide on pricing is wrong, please fix', 'أضف جدول على شريحة ٧ عن الأسعار', 'is it possible to shorten the slide on pricing?',
    'is there a slide on pricing please?', 'the deck should be two slides', 'add a chart to slide 4 about pricing',
    'what does the slide on pricing say?', 'how many slides are in it?', 'summarise this', 'make slide 3 lighter', 'delete the pricing slide',
    'translate the slides into Arabic', 'ما الذي تقوله شريحة التسعير؟', 'add a row', 'add a row for Tanta', 'add a chart to slide 3',
    'add a page about pricing', 'add a title to each slide', 'add slide numbers', 'add a slide number to every page', 'add notes to all slides',
    'put the logo on every slide', 'make the pricing slide shorter', 'I want the pricing slide shorter', 'I need the slides in Arabic',
    'make a 10-slide pitch deck', 'I need a slide deck on pricing', "don't add a slide, just fix slide 3", 'do not add any slides',
    'without adding a slide, shorten it', 'how do I add a slide?', 'should we add another slide?', 'is there a slide on pricing?',
    'do we need another slide on pricing?', 'add a side note on page 2', 'write an ad for the new slide', 'add a slide-in animation to the sidebar component',
    'أضف صفا جديدا', 'احذف شريحة التسعير', 'أضف عنوان لكل شريحة', 'أضف رقم على شريحة 3', 'عايز شريحة التسعير تبقى أقصر', 'ترجم الشرائح', 'لا تضف شريحة جديدة',
    'كيف أضيف شريحة؟', 'كم شريحة في العرض؟', 'غير لون الشريحة', 'أضف جدول إلى الشريحة 3', 'ajoute un titre à la diapo 3', "n'ajoute pas de diapositive",
    'combien de diapositives ?', 'traduis les diapos', 'supprime la diapo sur les prix', 'add the logo to the slide', 'add a sentence to the pricing slide',
    'include slide 3 in the summary', 'put a chart on a slide', 'change the slide on pricing', 'add more detail to the slides', 'add a transparent logo',
    'merge the two slides', 'turn this into slides', 'add a slice to the pie', 'insert the table into slide 4', 'I want slide 4 and slide 5 merged',
    'Make 3 slides for the board: an opening slide that summarises the best sites, a slide with a bar chart of rent, and a slide with the decision.',
    'oct actuals vs budget pls. ehab wants ONE slide with the bridge, plus the excel behind', 'add a slide-in animation', 'write an ad for the new store',
]
SENT = "\n\nAttached files (in meshpool's attachments for this chat): /home/ann/runs/_uploads/chat-1/"


@pytest.mark.parametrize("ask", NEW_SLIDE)
def test_a_request_for_a_new_slide_is_known(ask):
    assert OI.new_slides(ask)
    for deck in ("Results deck.pdf", "Results deck.pptx"):
        assert OI.adds_slides(ask + SENT + deck), deck
        assert "deck add" in TS.kinds(ask + SENT + deck), deck
    assert OI.adds_slides(ask, "/home/ann/Results deck.pdf"), "the deck of an earlier message"


@pytest.mark.parametrize("ask", NO_NEW_SLIDE)
def test_what_is_not_a_new_slide_stays_what_it_was(ask):
    assert not OI.new_slides(ask)
    jobs = TS.kinds(ask + SENT + "Results deck.pdf")
    assert "deck add" not in jobs or "deck edit" in jobs, "add_slides never comes without the tool that changes a slide: the model chooses"
    assert not OI.adds_slides(ask, "/home/ann/Results deck.pdf")


@pytest.mark.parametrize("deck", ["Results deck.pdf", "Results deck.pptx"])
@pytest.mark.parametrize("ask", [
    "slot a pricing slide in after 3", "we are missing a pricing slide", "pricing slide after slide 4 please", "how about a slide on pricing", "one more slide: risks",
    "squeeze in a slide for the CFO", "a slide on hiring would help", "the board asked for a slide on debt", "نحتاج شريحة عن الديون", "محتاجين سلايد للمخاطر",
    "il manque une diapo sur les prix", "add a comment saying which slides moved", "can we have fewer slides", "add transitions between slides"])
def test_with_a_deck_and_the_word_slide_the_model_has_both_tools(ask, deck):
    assert {"deck add", "deck edit"} <= TS.kinds(ask + SENT + deck)
    assert OI.may_add_slides(ask, "/home/ann/Results deck.pdf")


@pytest.mark.parametrize("ask, file", [
    ("make it shorter", "Results deck.pdf"), ("summarise this", "Results deck.pptx"), ("add a transparent logo", "Results deck.pdf"), ("add a row", "Results deck.pdf"),
    ("how many slides are in it?", "Results deck.pdf"), ("add a slide on pricing", "ledger.xlsx"), ("we are missing a pricing slide", "Supply agreement.docx"),
    ("add a slide-in animation to the sidebar component", "Results deck.pdf"), ("landslide risk, update the text", "Results deck.pdf")])
def test_without_a_deck_or_the_word_slide_add_slides_is_not_there(ask, file):
    assert "deck add" not in TS.kinds(ask + SENT + file)


def test_a_new_slide_with_no_deck_anywhere_or_only_a_workbook_is_not_add_slides():
    for ask in ("add a slide about pricing", "أضف شريحة عن التسعير", "ajoute une diapositive sur les prix"):
        assert not OI.adds_slides(ask)
        for other in ("ledger.xlsx", "Supply agreement.docx", "photo.png"):
            assert not OI.adds_slides(ask + SENT + other), other


def test_the_deck_of_an_earlier_message_is_found_and_a_contract_is_not_a_deck(tmp_path):
    def said(text, role="user"):
        return {"role": role, "content": text}
    deck = "summarise this" + SENT + "Results deck.pdf"
    assert TS.deck_sent([said(deck), said("It is about 2025.", "assistant"), said("thanks")]).endswith("Results deck.pdf")
    assert TS.deck_sent([said("look at board.pptx"), said("ok", "assistant")])
    assert not TS.deck_sent([said("hello"), said("I read Results deck.pdf", "assistant")]), "only the person's own files"
    assert not TS.deck_sent([said("read this" + SENT + "ledger.xlsx")])
    BF.contract(tmp_path / "Supply agreement.pdf")
    here = f"\n\nAttached files (in meshpool's attachments for this chat): {tmp_path}/Supply agreement.pdf"
    assert not TS.deck_sent([said("read this" + here)]), "a contract in PDF is read, and is no deck"
    assert not OI.adds_slides("add a slide about pricing" + here)
    assert OI.adds_slides("add a slide about pricing to this deck" + here), "the person says that it is a deck"


def test_a_long_message_is_read_quickly():
    import time
    for text in ("add " * 50000, "slide " * 20000, "add a b c d e " * 8000 + "slide", "ضيف " * 20000 + "شريحة"):
        start = time.monotonic()
        OI.new_slides(text)
        assert time.monotonic() - start < 1
