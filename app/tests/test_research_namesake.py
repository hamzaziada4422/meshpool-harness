"""Research facts about a different firm with the subject's name never reach the deck."""
from engines.forge.research import _namesake
from engines.research.dossier import listed_namesake


def test_a_firm_sharing_the_first_word_is_not_the_subject():
    names = ["Meridian Asset Management"]
    assert _namesake("Meridian Bank, a subsidiary of Meridian Corporation, serves Pennsylvania", names) == "Meridian Bank"
    assert _namesake("Meridian Asset Management (MAM) is not Meridian Bank", names) is None
    assert _namesake("MAM reported assets of $64B", names) is None
    assert _namesake("Costco Q3 results beat", ["Costco Wholesale Corporation"]) is None


def test_a_listing_for_a_private_company_marks_a_namesake():
    ident = {"companies": [{"name": "Meridian Bank", "ticker": "", "market_symbol": ""},
                           {"name": "Apple", "ticker": "AAPL", "market_symbol": "AAPL"}]}
    assert listed_namesake("Meridian Bank, the subsidiary of Meridian Corporation (Nasdaq: MRBK), serves Pennsylvania",
                           ident)
    assert not listed_namesake("Meridian Bank sold its asset manager", ident)
    assert not listed_namesake("Apple (Nasdaq: AAPL) reported revenue", ident)
