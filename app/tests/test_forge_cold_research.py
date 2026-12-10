"""Cold prompts on the real app got no researched facts: the deck charted blanks and invented its numbers (deck bench,
Dec 2026). The dossier now finds a listed company without a model, retries a JSON reply as plain text, and a blank
exhibit is a content blocker."""
from engines.forge import synthesis as SY
from engines.research import dossier as D

ROWS = [{"ticker": "AAPL", "title": "Apple Inc."}, {"ticker": "TGT", "title": "TARGET CORP"},
        {"ticker": "ADSK", "title": "AUTODESK, INC."}, {"ticker": "PTC", "title": "PTC INC."},
        {"ticker": "BAC", "title": "BANK OF AMERICA CORP /DE/"}]


def test_sec_guess_finds_a_listed_company_named_in_lowercase():
    got = D.sec_guess("deck on autodesk for our IC, should we own it", ROWS)
    assert [(c["ticker"], c["short"]) for c in got] == [("ADSK", "Autodesk")]
    assert D.sec_filer(got[0])            # so its filings and quote are fetched


def test_sec_guess_ignores_briefs_without_a_company_and_common_words():
    assert D.sec_guess("strategy deck: should a mid-size european grocer launch quick commerce", ROWS) == []
    assert D.sec_guess("board update deck for a series B saas company; target 5% of the market", ROWS) == []
    assert D.sec_guess("training deck for new analysts on how to build a DCF", ROWS[:3], top=2) == []


def test_sec_guess_only_for_live_clients(monkeypatch):
    called = []
    monkeypatch.setattr(D, "sec_guess", lambda *a, **k: called.append(1) or [])

    class Stub:
        def chat(self, **kw):
            return {"choices": [{"message": {"content": "{}"}}]}

    assert D.identify("deck on autodesk", Stub(), ["m"])["companies"] == []
    assert called == []


def test_json_reply_retried_as_plain_text():
    seen = []

    class Flaky:
        def chat(self, *, model, messages, **kw):
            seen.append("extra" in kw)
            content = "" if "extra" in kw else 'Here: {"companies": [{"name": "Autodesk, Inc.", "short": "Autodesk"}]}'
            return {"choices": [{"message": {"content": content}}]}

    got = D.identify("deck on autodesk", Flaky(), ["m"])
    assert seen == [True, False]
    assert [c["short"] for c in got["companies"]] == ["Autodesk"]


def _deck(exhibit_slide):
    return [{"archetype": "cover", "title": "Buy half now"},
            {"archetype": "executive_summary", "title": "We recommend buying half now because renewals hold"},
            exhibit_slide,
            {"archetype": "closing", "title": "We recommend the sprint; next steps by Friday"}]


def test_blank_chart_is_a_blocker():
    s = {"archetype": "exhibit_argument", "title": "Margin gap means the multiple can re-rate",
         "chart": {"kind": "bar", "categories": list("abcde"), "series": [{"name": "x", "values": [0, 0, 0, 0, 0]}]},
         "takeaway": {"text": "So the sprint must measure the gap before sizing."}}
    msgs = SY.deck_checks(_deck(s)).get(3, [])
    assert any("has no numbers" in m for m in msgs)


def test_blank_benchmark_is_a_blocker_and_a_real_one_is_not():
    blank = {"archetype": "benchmark", "title": "Margin, not growth, keeps the multiple low",
             "benchmark": {"companies": ["A", "B"], "panels": [{"title": "Margin", "values": [None, "NM"]}]},
             "takeaway": {"text": "So the re-rating depends on closing the gap."}}
    assert any("has no numbers" in m for m in SY.deck_checks(_deck(blank)).get(3, []))
    real = dict(blank, benchmark={"companies": ["A", "B"], "panels": [{"title": "Margin", "values": [21.5, None]}]})
    assert not any("has no numbers" in m for m in SY.deck_checks(_deck(real)).get(3, []))


def _cover_sections(slides, tmp_path):
    from pptx import Presentation

    from engines.forge import render as R
    p = tmp_path / "d.pptx"
    R.render(slides, str(p), carry=False)
    return [sh.name for sh in Presentation(str(p)).slides[0].shapes if sh.name.startswith("ov_CoverSec")]


def test_one_contents_list_per_deck(tmp_path):
    body = [{"archetype": "grid", "title": f"Point {i} matters because it moves the decision", "section": f"Part {i}",
             "parts": [{"type": "text", "text": "Because the renewal base holds, the case stands."}]} for i in (1, 2, 3)]
    cover = {"archetype": "cover", "title": "Buy half now"}
    assert _cover_sections([cover] + body, tmp_path)                       # the cover lists the sections
    agenda = {"archetype": "agenda", "title": "Agenda"}
    assert _cover_sections([cover, agenda] + body, tmp_path) == []         # unless an agenda page does


def test_word_stats_are_drawn_as_points_with_icons(tmp_path):
    from pptx import Presentation

    from engines.forge import render as R
    s = {"archetype": "grid", "title": "A renewal shock hits revenue and margin, so confirm the renewal rate first",
         "layout": "main_side",
         "parts": [{"type": "text", "text": "Because the renewal base sets every case, the sprint measures it first."},
                   {"type": "stats", "heading": "The three lines a renewal shock moves",
                    "items": [{"value": "Recurring base", "label": "Renewal revenue that repeats each year"},
                              {"value": "Churn drag", "label": "Revenue lost when renewals fall below today"},
                              {"value": "Margin flow-through", "label": "Profit effect as the base changes"}]}]}
    p = tmp_path / "w.pptx"
    R.render([s], str(p), carry=False)
    names = [sh.name for sh in Presentation(str(p)).slides[0].shapes]
    assert sum(1 for x in names if "Icon" in x) >= 2, names


def test_network_ok_tries_every_research_host(monkeypatch):
    import socket

    from engines.forge import research as RS
    tried = []

    class Conn:
        def close(self):
            pass

    def connect(addr, timeout=None):
        tried.append(addr[0])
        if addr[0] == "www.sec.gov":
            return Conn()
        raise OSError("unreachable")

    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.delenv("https_proxy", raising=False)
    monkeypatch.setattr(RS, "_NET", {})
    monkeypatch.setattr(socket, "create_connection", connect)
    assert RS.network_ok() is True                 # DuckDuckGo blocked, the SEC reachable: research runs
    assert tried[:2] == ["html.duckduckgo.com", "www.sec.gov"]
    monkeypatch.setattr(RS, "_NET", {})
    monkeypatch.setattr(socket, "create_connection", lambda addr, timeout=None: (_ for _ in ()).throw(OSError()))
    assert RS.network_ok() is False


def test_a_market_brief_never_becomes_a_company_named_by_a_common_word(monkeypatch):
    """Live run: "One slide that shows TAM, SAM and SOM for EV charging in Europe" became a deck about POOL CORP and
    Block, Inc. (the agent's brief said "a large pool"): six minutes of SEC research for one slide."""
    rows = [{"title": "POOL CORP", "ticker": "POOL"}, {"title": "Block, Inc.", "ticker": "XYZ"}] + ROWS
    brief = ("Create one slide titled 'Europe EV charging: a large pool, with a focused wedge to win'. Show a nested "
             "TAM / SAM / SOM visual; block out the assumptions.\n\n[[the user's own words]]\nLatest message:\n"
             "One slide that shows TAM, SAM and SOM for EV charging in Europe.\n[[end of the user's own words]]")
    assert D.sec_guess(brief, rows) == []
    assert D.sec_guess("deck on a large pool of buyers", rows) == []
    monkeypatch.setattr(D, "_live", lambda c: True)
    monkeypatch.setattr(D, "_chat_json", lambda *a, **k: {"companies": [], "market": {"name": "EV charging",
                                                                                      "geography": "Europe"}})
    monkeypatch.setattr(D, "sec_guess", lambda *a, **k: (_ for _ in ()).throw(AssertionError("guessed")))
    assert D.identify(brief, object(), None)["companies"] == []
