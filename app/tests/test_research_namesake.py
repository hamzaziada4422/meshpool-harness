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


def test_only_a_us_listed_subject_is_looked_up_in_sec_filings(tmp_path, monkeypatch):
    """Two live decks carried a US namesake's filings as the subject's figures: "Agility" (listed in Kuwait) matched
    Agility Robotics and "ValU" (private, Egypt) matched the ticker of Value Line Inc."""
    from engines.research import dossier as D
    from engines.forge import research as RS
    assert D.sec_filer({"name": "Apple", "ticker": "AAPL", "exchange": "NASDAQ", "country": "United States"})
    assert D.sec_filer({"name": "Costco", "ticker": "COST", "exchange": "", "country": "US"})
    assert not D.sec_filer({"name": "Agility", "ticker": "AGLTY", "exchange": "Kuwait Stock Exchange", "country": "Kuwait"})
    assert not D.sec_filer({"name": "ValU", "ticker": "", "exchange": "private", "country": "Egypt"})
    assert not D.sec_filer({"name": "Acme", "ticker": "", "exchange": "private", "country": "United States"})
    ident = {"companies": [{"name": "ValU", "short": "ValU", "exchange": "private", "country": "Egypt"},
                           {"name": "Agility", "short": "Agility", "ticker": "AGLTY", "exchange": "Kuwait Stock Exchange",
                            "country": "Kuwait"}], "decision": "", "market": {"name": "", "geography": ""}, "questions": []}
    seen = {}
    monkeypatch.setattr(D, "identify", lambda *a, **k: ident)
    monkeypatch.setattr(D, "questions_for", lambda *a, **k: [{"question": "ValU loan book", "kind": "brief"}])
    monkeypatch.setattr(D, "sizing_questions", lambda *a, **k: [])
    monkeypatch.setattr(D, "_queries", lambda q, i: ["ValU loan book"])
    monkeypatch.setattr(RS, "market_facts", lambda *a, **k: [])

    def investigate(qs, facts, **kw):
        seen["names"] = kw.get("names")
        return {"facts": [], "questions": []}
    monkeypatch.setattr(RS, "investigate", investigate)
    D.build_dossier("Should ValU and Agility ...", [], client=None, models=["m"], out_dir=str(tmp_path),
                    search_fn=lambda *a, **k: [])
    assert seen["names"] == []                     # no SEC filer among them: a market, never a US namesake
