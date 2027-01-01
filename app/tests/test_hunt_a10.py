"""Found in use, 1 January 2027, tenth round. Stand-ins, no network, no model."""
import pytest


# ---- "one word file each" is no length of one word, "one slide deck" no deck of one slide -----------------------------------
@pytest.mark.parametrize("text, want", [
    ("a statement for each customer who still owes, one word file each, in a folder Statements Jan", []),
    ("put it all in one Word document", []),
    ("two word documents please: the letter and the statement", []),
    ("one word cover letter per client", []),
    ("the memo: one word version and one pdf", []),
    ("3 word reports, 2 pages each", ["2 pages"]),
    ("make one slide deck out of these", []),
    ("two slide decks: one for the bank, one for staff", []),
    ("2 slide decks", []),
    ("one slide deck of 10 slides", ["10 slides"]),
    # a length, as before
    ("write a 300 word summary", ["300 words"]),
    ("a 300-word letter", ["300 words"]),
    ("a 500 word document", ["500 words"]),
    ("two 500 word essays", ["500 words"]),
    ("write 300 word summaries of each report", ["300 words"]),
    ("a 10-slide deck", ["10 slides"]),
    ("a 12 slide presentation", ["12 slides"]),
    ("a 5 slide deck and one word memo", ["5 slides"]),
    ("a one slide deck", ["1 slide"]),
    ("1-slide deck", ["1 slide"]),
    ("two-slide decks for each client", ["2 slides"]),
    ("three 10 slide decks", ["10 slides"]),
    ("one slide for the board", ["1 slide"]),
    ("one slide summary", ["1 slide"]),
    ("one page letter to the council", ["1 page"]),
    ("a one page word letter", ["1 page"]),
])
def test_a_number_in_front_of_a_word_file_or_slide_deck_counts_the_files(text, want):
    from engines.review import asks
    assert [a.words() for a in asks.read(text)] == want


def test_the_engine_makes_no_deck_of_two_slides_of_two_slide_decks():
    from engines.forge import brief
    assert [brief.slide_count(x) for x in ("2 slide decks for the bank", "one slide deck out of these", "a 5 slide deck", "three 10 slide decks")] == [None, None, 5, 10]
