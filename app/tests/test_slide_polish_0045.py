"""0.0.45 slide polish, from a live 9-slide market-entry deck (Lumora Software, Germany)."""
from engines.forge.build import asked_sections, fit_count
from engines.forge.house import with_topic
from engines.forge.library_pick import _fig_note, _names_in
from engines.forge.render import stat_stack
from engines.forge.writer_rules import drop_placeholder_tiers

BRIEF = ("Build a 9-slide deck for the executive committee on whether to enter Germany in 2027.\n\n"
         "Include: an executive summary, the market, the competition, what buyers need, the options compared, the "
         "financial case, risks and mitigations, and next steps.")


def _s(node, section, title, ev, arch="grid"):
    return {"node": node, "archetype": arch, "section": section, "title": title, "evidence": ["F"] * ev}


PLAN = [_s("0", "Cover", "Lumora | Entering Germany", 4, "cover"),
        _s("1", "Answer", "Fund the EUR 18m direct entry", 9, "executive_summary"),
        _s("2.1", "Open market", "Germany is the largest market we do not sell into", 3),
        _s("2.2", "Open market", "No competitor holds more than a quarter of the mid-market", 3),
        _s("3.1", "Buyers", "German buyers will switch, but 61% require data residency", 2),
        _s("3.2", "Buyers", "The partner channel reaches the 48% who will not buy direct", 4),
        _s("4.1", "Waiting", "Waiting one year costs EUR 70m of segment growth", 3),
        _s("4.2", "Waiting", "The EUR 18m is affordable: 21% of group ARR", 3),
        _s("5", "Options", "Direct entry returns EUR 20m of ARR, more than partner-only and cheaper than buying "
                           "Nordwerk", 3, "table_focus"),
        _s("6", "Risks", "The plan pays back in year 5, and three risks decide whether it does", 4,
           "challenge_matrix"),
        _s("7", "Next", "Approve the EUR 18m in three tranches", 3, "closing")]


def test_asked_sections_reads_the_include_list_without_the_bookends():
    pats = asked_sections(BRIEF)
    assert len(pats) == 6                                   # market, competition, buyers, options, financial, risks
    assert not asked_sections("A 5-slide deck on our pricing.")
    assert asked_sections("Include: the hiring plan") == ["hiring"]


def test_fit_count_keeps_the_only_slide_on_each_asked_section():
    out, cut = fit_count(PLAN, 9, asked_sections(BRIEF))
    titles = [x["title"] for x in out]
    assert len(out) == 9
    assert any("partner-only" in t for t in titles)         # the options compared (the live trim cut it)
    assert any("61% require" in t for t in titles)          # what buyers need
    assert any("competitor" in t for t in titles)           # the competition
    assert [x["archetype"] for x in (out[0], out[1], out[-1])] == ["cover", "executive_summary", "closing"]
    assert set(cut) == {PLAN[7]["title"], PLAN[5]["title"]}  # the second slides of two sections


def test_fit_count_prefers_a_second_slide_in_a_section_without_an_asked_list():
    out, cut = fit_count(PLAN, 10)
    assert cut == [PLAN[5]["title"]] or cut == [PLAN[7]["title"]]
    assert any(x["node"] == "5" for x in out)


def test_iso_currency_units_read_as_money_in_big_numbers():
    c = {"unit": "EUR m", "categories": ["2026"], "series": [{"name": "Segment", "values": [640]}]}
    assert stat_stack(c)["items"][0]["value"] == "EUR 640m"
    assert stat_stack(dict(c, unit="GBP bn"))["items"][0]["value"] == "GBP 640bn"
    assert stat_stack(dict(c, unit="$m"))["items"][0]["value"] == "$640m"
    assert stat_stack(dict(c, unit="stores"))["items"][0]["value"] == "640 stores"


def test_a_tier_drawn_at_a_stand_in_value_comes_off():
    s = {"archetype": "market_sizing", "highlight": 1, "tiers": [
        {"label": "TAM", "name": "German market", "value": 1900, "basis": "All company sizes, 2026"},
        {"label": "SAM", "name": "Mid-market", "value": 640, "basis": "100 to 999 employees, 2026"},
        {"label": "SOM", "name": "Our ARR in Germany", "value": 1,
         "basis": "Group ARR by country, FY2026: Germany nil, shown at EUR 1m so the tier can be drawn"}]}
    log = drop_placeholder_tiers([s])
    assert [t["label"] for t in s["tiers"]] == ["TAM", "SAM"] and s["highlight"] == 1 and log
    real = {"tiers": [dict(t, value=v, basis="Spend, 2026") for t, v in zip(s["tiers"] * 2, (900, 300, 60))]}
    assert drop_placeholder_tiers([real]) == []
    two = {"tiers": [{"label": "TAM", "value": 9}, {"label": "SOM", "value": 0}]}
    assert drop_placeholder_tiers([two]) == [] and len(two["tiers"]) == 2   # two tiers always stay


def test_the_cover_and_a_title_with_its_own_topic_get_no_second_topic():
    cov = {"archetype": "cover", "topic": "Germany entry", "title": "Lumora Software | Entering Germany in 2027"}
    assert with_topic(cov) == cov["title"]
    led = {"archetype": "grid", "topic": "Germany entry", "title": "Market | The segment is open to a new entrant"}
    assert with_topic(led) == led["title"]
    plain = {"archetype": "grid", "topic": "Pricing", "title": "List price rise wins on revenue"}
    assert with_topic(plain) == "Pricing | List price rise wins on revenue"


def test_a_figure_note_keeps_a_names_capital():
    s = {"parts": [{"type": "chart", "chart": {"categories": ["Tessaro", "Flowbase", "All other vendors"]}}],
         "bullets": [{"text": "**No dominant incumbent:** Tessaro holds 24%."}]}
    names = _names_in(s)
    assert _fig_note("15%", "Tessaro list price below ours", names) == "15%: Tessaro list price below ours"
    assert _fig_note("47%", "Held by all other vendors", names) == "47%: held by all other vendors"
    assert _fig_note("EUR 301m", "Of the EUR 640m segment", names) == "EUR 301m of the EUR 640m segment"


def test_asked_section_names_are_the_listed_sections_as_written():
    from engines.forge.build import asked_section_names
    assert asked_section_names(BRIEF) == ["the market", "the competition", "what buyers need", "the options compared",
                                          "the financial case", "risks and mitigations"]


def test_the_storyline_prompt_carries_the_listed_sections():
    import inspect
    import engines.forge.build as B
    src = inspect.getsource(B)
    assert "_asked = asked_section_names(brief)" in src and "the deck holds at least one slide on each" in src


def test_an_added_summary_point_leads_without_its_slides_topic():
    from engines.forge.build import fill_summary
    slides = [{"archetype": "executive_summary", "points": [{"lead": "Germany is open"}]},
              {"archetype": "grid", "section": "Open", "title": "Germany is open to a new entrant now"},
              {"archetype": "grid", "section": "Base", "title": "Group ARR | Lumora is a EUR 84m ARR business today"}]
    fill_summary(slides)
    leads = [p["lead"] for p in slides[0]["points"]]
    assert "Lumora is a EUR 84m ARR business today" in leads and not any("|" in x for x in leads)
