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


def test_a_ticker_after_the_name_or_in_the_source_title_marks_a_namesake():
    from engines.research.dossier import _fact_where
    ident = {"companies": [{"name": "Meridian Bank", "ticker": "", "market_symbol": ""}]}
    f = {"text": "Net Interest Income: $23.44 million compared to the $23.33 million estimate.",
         "source": "finance.yahoo.com, Meridian Bank (MRBK) Q3 Earnings: Taking a Look at Key Metrics",
         "url": "https://finance.yahoo.com/markets/stocks/articles/meridian-bank-mrbk-q3-earnings.html"}
    assert not listed_namesake(f["text"], ident)
    assert listed_namesake(_fact_where(f), ident)
    ident["companies"].append({"name": "Meridian Asset Management", "ticker": ""})
    assert not listed_namesake("Meridian Asset Management (MAM) grew AUM to $64B", ident)   # initials, not a ticker
    assert not listed_namesake("Meridian Bank (MB) owns MAM", ident)
    assert not listed_namesake("Meridian Bank (the seller) runs a sale process", ident)


def test_a_listed_parent_of_a_private_namesake_is_dropped():
    t = "Meridian Corporation Reports Third Quarter 2026 Results and Announces a Quarterly Dividend of $0.14 per Common Share"
    assert _namesake(t, ["Meridian Bank", "Meridian Asset Management"]) == "Meridian Corporation"
    assert _namesake("Acme Corporation reported record sales", ["Acme Corporation"]) is None
    ident = {"companies": [{"name": "Meridian Bank", "ticker": "", "exchange": "private"}]}
    assert listed_namesake(t, ident)
    assert not listed_namesake("Meridian Bank wants to sell its asset manager", ident)
    ident["companies"][0]["exchange"] = ""                     # not known to be private: nothing to judge
    assert not listed_namesake("Meridian pays a quarterly dividend", ident)
