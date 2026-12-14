"""Corporate events take the date their own sentence states, not the date of the page they sit on. Regression (Juhayna,
Dec 2026): a company-history page and an old annual report uploaded in Nov 2025 put "Juhayna inaugurates Al Dawleya
plant 2010", "The company inaugurates EgyFood Assiut 2005" and "Commissions new line ..." on the Cover as new capacity
dated 2025-11-16, with broken hyphenation ("6 Oc - tober City") and headings for names. Offline: no network, no model."""
import datetime as dt
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from engines.valuation import event_reader as ER  # noqa: E402
from engines.valuation import research_pack as RP  # noqa: E402

TODAY = dt.date(2026, 12, 11)
PAGE_DAY = "2025-11-16"
UPLOAD = "https://www.juhayna.com/app/uploads/2025/11/1637757709_juhayna-annual-report-2020.pdf"
HISTORY = ("Juhayna Food Industries annual report 2020. Our history. "
           "The company inaugurates EgyFood Assiut 2005. "
           "Juhayna inaugurates Al Dawleya plant 2010. "
           "The company inaugurates EgyFood 6 Oc - tober City, a 35,000 sqm facility 2015. "
           "Commissions new line for fruit concentrates at Al Marwa plant. "
           "During 2020, the company worked on and prepared for its new plant-based product line, Nuts & Grains, "
           "which was officially launched in Janu - ary 2021. "
           "Revenue in 2020 rose 4% on 2019, and in 2018 the company sold 1.2 m tonnes. "
           "The board met in 2020 and in 2019.")


def test_a_sentence_with_its_own_year_is_dated_by_it():
    assert ER.event_date("Juhayna inaugurates Al Dawleya plant 2010", PAGE_DAY) == "2010-12-31"
    assert ER.event_date("The company inaugurates EgyFood Assiut 2005", PAGE_DAY) == "2005-12-31"
    assert ER.event_date("...which was officially launched in Janu - ary 2021.", PAGE_DAY).startswith("2021-01")
    # no date of its own: the page's date stands, and a date after the page cannot be the event's
    assert ER.event_date("The company commissioned a new bakery line at Beni Suef.", PAGE_DAY) == PAGE_DAY
    assert ER.event_date("The plant opens in 2027.", PAGE_DAY) == PAGE_DAY


def test_an_old_report_is_dated_by_the_year_it_reports():
    assert ER.page_date(HISTORY, PAGE_DAY) == "2020-12-31"
    assert ER.page_date("Results for the nine months to September 2025, against 2024.", PAGE_DAY) == PAGE_DAY


def test_broken_hyphenation_is_joined():
    assert "6 October City" in ER.dehyphenate("EgyFood 6 Oc - tober City")
    assert "January 2021" in ER.dehyphenate("launched in Janu - ary 2021")
    assert ER.dehyphenate("a new plant - the largest") == "a new plant - the largest"


def test_a_fragment_with_no_subject_or_object_is_not_an_event():
    assert ER.facility_name("Commissions new line for fruit concentrates at Al Marwa plant") == ""
    assert ER.read_events("Commissions new line for fruit concentrates at Al Marwa plant", "Juhayna", "x",
                          PAGE_DAY) == []
    assert ER.facility_name("The company inaugurates EgyFood Assiut 2005") == ""        # names no plant or line
    assert ER.facility_name("Juhayna inaugurates Al Dawleya plant 2010") == "Al Dawleya plant"
    assert ER.facility_name("The company inaugurates EgyFood 6 Oc - tober City, a 35,000 sqm facility 2015") \
        == "35,000 sqm facility"
    assert ER.facility_name("The Company commissioned a new bakery line at its Beni Suef plant in July 2026.") \
        == "new bakery line at its Beni Suef plant"
    assert ER.facility_name("Local cake production started in Iraq in March 2026.") == "Local cake production in Iraq"


def _sources(pages, day=PAGE_DAY):
    def search(q, n=8):
        return [{"url": u, "title": "Juhayna Food Industries: " + t.split(". ")[1][:60], "description": t[:200]}
                for u, t in pages.items()]

    def fetch(url, *a, **k):
        return {"text": pages.get(url, ""), "date": day if url in pages else ""}
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("not used"))  # noqa: E731
    return RP.Sources(search=search, fetch=fetch, news=lambda q, n=12: [], sec_json=boom, locate=boom)


def test_a_history_page_gives_no_new_capacity():
    pack = RP.Pack(company="Juhayna Food Industries", ticker="JUFO.CA", country="EG", currency="EGP")
    RP.collect_corporate(pack, _sources({UPLOAD: HISTORY}), TODAY)
    events = pack.sections.get("corporate_events", [])
    assert not events, [(f.date, f.text[:60]) for f in events]
    assert any(t[0] == "corporate:background" or "corporate:rejected" == t[0] for t in pack.tried
               if UPLOAD in str(t[1]))


def test_a_dated_launch_on_a_current_page_keeps_its_date():
    url = "https://www.juhayna.com/en/news/new-line"
    text = ("8 October 2026. Juhayna Food Industries commissioned a new yoghurt line at its Sadat City plant in "
            "September 2026, adding 20% to cup capacity.")
    pack = RP.Pack(company="Juhayna Food Industries", ticker="JUFO.CA", country="EG", currency="EGP")
    RP.collect_corporate(pack, _sources({url: text}, "2026-10-08"), TODAY)
    events = [f for f in pack.sections.get("corporate_events", []) if f.kind == "facility"]
    assert events and events[0].date.startswith("2026-09"), [(f.date, f.text[:60]) for f in events]


def test_a_title_case_headline_is_not_another_company():
    # live Juhayna run: "Juhayna Inaugurates ..." was set aside as about a firm called "Juhayna Inaugurates"
    head = "Juhayna Inaugurates New Production Line At Sadat City Plant"
    assert ER.namesake(head, "Juhayna Food Industries") == ""
    other = "Vodafone Idea raised funds in March. Vodafone Idea issued new shares. Vodafone Group was not involved."
    assert ER.namesake(other, "Vodafone Group") == "Vodafone Idea"
