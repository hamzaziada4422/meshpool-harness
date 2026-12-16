"""0.0.36 gate, deck-coffee: a timeline milestone read "The chronicler Ibrahim Pecevi, writing in the 1630s, records that
these coffee…" in a box with room for the whole sentence. The density pass cut a sentence with no clean break at its
word budget; it now keeps one up to twice the budget whole, and the layout fits it or moves it to the notes."""
from engines.forge.density import headline

PECEVI = ("The chronicler Ibrahim Pecevi, writing in the 1630s, records that these coffee houses were places where "
          "news was exchanged")


def test_a_sentence_with_no_clean_break_stays_whole():
    assert headline(PECEVI, 12) == PECEVI


def test_a_clean_clause_is_still_taken():
    t = "Brazil became the largest producer; its 2016 harvest reached 50.3 million bags across both main varieties"
    assert headline(t, 8) == "Brazil became the largest producer"


def test_a_very_long_sentence_is_still_shortened():
    long = " ".join(["word"] * 40)
    assert len(headline(long, 12).split()) <= 12
