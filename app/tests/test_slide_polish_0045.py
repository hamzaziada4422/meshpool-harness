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
    assert any("buy" in t for t in titles)                  # what buyers need
    assert any("competitor" in t for t in titles)           # the competition
    assert [x["archetype"] for x in (out[0], out[1], out[-1])] == ["cover", "executive_summary", "closing"]
    assert len(cut) == 2 and not {PLAN[8]["title"], PLAN[3]["title"]} & set(cut)


def test_fit_count_breaks_an_evidence_tie_with_a_second_slide_in_a_section():
    plan = [dict(x, evidence=["F"] * 3) if x["archetype"] == "grid" else x for x in PLAN]
    out, cut = fit_count(plan, 10)
    assert cut == [PLAN[7]["title"]]                        # 4.2: the later second slide, not a section's only one
    out, cut = fit_count(PLAN, 10)
    assert cut == [PLAN[4]["title"]]                        # without the tie the thinnest slide goes (2 facts)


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


def test_a_harvey_grid_of_values_becomes_a_table():
    from engines.forge.writer_rules import harvey_values_as_table
    s = {"parts": [{"type": "harvey", "heading": "Three options", "criteria": ["Investment, EUR m", "Payback"],
                    "rows": [{"label": "Direct entry", "scores": [18, "Year 5"], "highlight": True},
                             {"label": "Partner only", "scores": [6, "Not stated"]}]}]}
    assert harvey_values_as_table([s])
    t = s["parts"][0]
    assert t["type"] == "table" and t["columns"] == ["", "Investment, EUR m", "Payback"]
    assert t["rows"][0] == ["Direct entry", "18", "Year 5"] and t["highlight_rows"] == [0]
    scores = {"parts": [{"type": "harvey", "criteria": ["Fit", "Speed"],
                         "rows": [{"label": "A", "scores": [4, 2]}, {"label": "B", "scores": ["3", "n/a"]}]}]}
    assert harvey_values_as_table([scores]) == [] and scores["parts"][0]["type"] == "harvey"


def test_a_three_period_line_is_drawn_as_columns():
    from engines.forge.writer_rules import short_lines_as_columns
    s = {"archetype": "line_trend", "chart": {"kind": "line", "categories": ["FY24", "FY25", "FY26"],
                                              "series": [{"name": "ARR", "values": [61, 71, 84]}], "unit": "EUR m"}}
    assert short_lines_as_columns([s]) and s["chart"]["kind"] == "column" and s["archetype"] == "column_trend"
    long_ = {"chart": {"kind": "line", "categories": list("abcde"), "series": [{"values": [1, 2, 3, 4, 5]}]}}
    assert short_lines_as_columns([long_]) == [] and long_["chart"]["kind"] == "line"


def test_a_figure_keeps_its_iso_currency_as_written():
    from engines.forge.render import _as_written
    assert _as_written(84, "Lumora is a EUR 84m ARR business") == "EUR 84m"
    assert _as_written(84, "revenue of $84m") == "$84m"


def test_a_slide_naming_markets_in_passing_does_not_cover_the_market_section():
    plan = [_s("0", "Cover", "Enter Germany", 4, "cover"), _s("1", "Answer", "Enter Germany in 2027", 9,
                                                              "executive_summary"),
            _s("2", "Group ARR", "Lumora is a EUR 84m ARR business, but four markets carry all of it", 3),
            _s("3", "Market", "Germany's EUR 640m mid-market segment grows 11% a year", 2),
            _s("4", "Rivals", "Three competitors hold 53% of the German mid-market", 3),
            _s("5", "Case", "Direct entry returns EUR 20m of ARR and pays back in year 5", 4),
            _s("9", "Next", "Approve the EUR 18m", 3, "closing")]
    out, cut = fit_count(plan, 6, asked_sections(BRIEF))
    assert cut == [plan[2]["title"]]                        # the market-size slide stays, though it has less evidence


def test_an_auto_difference_arrow_is_marked_so_a_short_chart_can_drop_it():
    import inspect
    from engines.forge import chart_auto, render
    assert 'out["delta_auto"] = True' in inspect.getsource(chart_auto)
    src = inspect.getsource(render)
    assert 'c.get("delta_auto")' in src     # only an arrow the chart added itself is dropped
