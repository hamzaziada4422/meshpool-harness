"""The page around the exhibits (DK9): accent lines as wide as the words they mark, panel headings that match, one rule
under a heading, columns that end together, words that use the width they are given. Measured on the finished file."""
from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest
from pptx import Presentation

from engines.forge import render as R
from engines.forge.common import text_width_in, wrap_lines

IN = 914400


# ------------------------------------------------------------------ real content for the pages
def _grid(title, layout, look, *parts):
    return {"archetype": "grid", "title": title, "layout": layout, "look": look, "parts": list(parts),
            "source": {"text": "Internal records, 2026"}}


def _text(heading, lead, *bullets):
    return {"type": "text", "heading": heading, "bullets": list(bullets), **({"lead": lead} if lead else {})}


def _callout(heading, *bullets):
    return {"type": "callout", "heading": heading, "bullets": list(bullets)}


def _steps(heading, *steps):
    return {"type": "process", "heading": heading, "steps": [{"title": a, "text": b} for a, b in steps]}


def _stats(heading, *items):
    return {"type": "stats", "heading": heading, "items": [{"value": a, "label": b} for a, b in items]}


def _chart(heading, cats, vals, unit=""):
    return {"type": "chart", "heading": heading, "chart": {
        "kind": "column", "categories": cats, "series": [{"name": heading, "values": vals}], "unit": unit,
        "decimals": 0, "highlight_categories": [cats[-1]]}}


HOSPITAL = _grid("The hospital cuts waiting time in three moves", "thirds", "boxed",
                 _text("Triage first", "One nurse decides at the door", "Sort every arrival in under five minutes"),
                 _steps("Fast lanes", ("Minor injury", "Seen by a nurse practitioner"),
                        ("Chest pain", "Straight to the monitored bay"), ("Children", "Own waiting room and team"),
                        ("Mental health", "Quiet room, specialist on call")),
                 _callout("Weekly check", "**Median wait** by lane", "**Returns** within 48 hours",
                          "**Staffing** against arrivals"))
BRIDGE = _grid("Four measures say the bridge is safe to reopen", "quarters", "editorial",
               _stats("Load", ("44 t", "tested"), ("38 t", "limit")),
               _stats("Movement", ("6 mm", "measured"), ("10 mm", "allowed")),
               _stats("Steel", ("0.4%", "section lost"), ("5%", "trigger")),
               _stats("Traffic", ("18,000", "vehicles a day"), ("21,000", "design")))
HOTEL = _grid("The hotel is full, safe and paid for", "quarters", "editorial",
              _stats("Rooms sold", ("$410M", "this year"), ("1.8x", "last year")),
              _stats("Repairs", ("$41M", "spent"), ("$48M", "planned")),
              _stats("Safety", ("0.9", "injury rate"), ("1.1", "target")),
              _stats("Bookings", ("$540M", "ahead"), ("1.7x", "a normal year")))
COFFEE = _grid("Coffee moved from Yemen to the whole world in three centuries", "halves", "editorial",
               _chart("Share of world coffee output by growing region in the most recent season, %",
                      ["Indonesia", "Colombia", "Vietnam", "Brazil"], [6, 8, 17, 38], "%"),
               _text("How it spread", "Trade, then colonies, then tariffs", "Mocha held the trade until about 1700",
                     "Dutch ships took plants to Java", "Brazil overtook every rival by 1850"))
LIBRARY = _grid("Young readers borrow on the phone, older ones at the desk", "main_stack", "editorial",
                _chart("Books borrowed by phone, thousand", ["2023", "2024", "2025"], [210, 340, 580]),
                _stats("Under 30", ("62%", "on the phone"), ("21%", "at the desk")),
                _stats("Over 60", ("9.5%", "on the phone"), ("71%", "at the desk")))
RAIL = _grid("Rail is the best way to move the exhibition", "main_side", "boxed",
             {"type": "harvey", "heading": "Transport options", "criteria": ["Cost", "Speed", "Damage", "Carbon"],
              "rows": [{"label": "Road", "scores": [3, 3, 2, 1]}, {"label": "Rail", "scores": [3, 2, 4, 4]},
                       {"label": "Sea", "scores": [4, 0, 2, 3]}, {"label": "Air", "scores": [0, 4, 3, 0]}]},
             _callout("Why rail", "**Lowest** damage record", "**Half** the carbon of road", "**Two days** slower than air"))
FESTIVAL = _grid("The festival grows by one stage a year", "halves", "editorial",
                 {"type": "timeline", "heading": "Milestones", "milestones": [
                     {"date": "2026", "label": "River stage opens"}, {"date": "2027", "label": "Camping for 4,000 guests"},
                     {"date": "2028", "label": "Children's stage opens"}]},
                 _callout("What is missing", "**Buses** run only until 11 pm", "**Water** points serve half the field",
                          "**Permits** end in 2027"))
MUSEUM = _grid("The museum reopens with more space and fewer objects", "thirds", "minimal",
               _stats("In numbers", ("4,200 m2", "gallery space"), ("1,150", "objects on view"), ("11", "languages")),
               _text("What changed", "Rooms follow themes, not dates", "One story in each room", "Seats in every gallery"),
               _text("What stayed", "The core collection is free", "Late opening on Thursday"))
PLANT = _grid("One plant can serve both countries", "stack_main", "boxed",
              _stats("Capacity", ("82%", "used today"), ("12 kt", "spare")),
              _callout("Decision", "Do not build in 2027", "Add a third shift instead"),
              _steps("Path", ("January", "Agree shift terms with the union"), ("March", "Train 40 operators"),
                     ("June", "Third shift starts"), ("September", "Review the second site")))
WEDDING = _grid("The wedding weekend runs on four people", "quarters", "panel",
                _text("Friday", None, "Guests arrive from 4 pm", "Supper at the inn"),
                _text("Saturday", None, "Ceremony at 2 pm", "Dinner at 6 pm", "Band until midnight", "Buses at 12:15"),
                _text("Sunday", None, "Brunch from 10"),
                _text("Who to call", None, "Amal for travel", "Ben for the venue"))
REMOTE = _grid("Three habits make remote teams faster", "thirds", "editorial",
               _text("Write it down", None, "Decisions in one shared page", "No decision lives in a chat"),
               _text("Meet less", None, "Two fixed slots a week", "Everything else in writing", "Cancel if there is no agenda",
                     "Record for those who are away"),
               _text("Answer in a day", None, "One working day to reply"))
TICKETS = _grid("Ticket sales depend on two weekends", "halves_v", "boxed",
                _chart("Tickets sold by week, thousand", ["W1", "W2", "W3", "W4", "W5"], [12, 31, 9, 8, 28]),
                _callout("What it means", "**Weekends** two and five sell two thirds of all tickets",
                         "**Staff** should double on those dates"))
ARABIC = _grid("ثلاث خطوات تقلل زمن الانتظار في المستشفى", "thirds", "boxed",
               _text("الفرز أولا", "ممرضة واحدة تقرر عند الباب", "فرز كل مريض خلال خمس دقائق"),
               _steps("مسارات سريعة", ("إصابات بسيطة", "ممرض ممارس"), ("ألم الصدر", "غرفة المراقبة مباشرة"),
                      ("الأطفال", "فريق وغرفة انتظار خاصة")),
               _callout("مراجعة أسبوعية", "**متوسط** الانتظار لكل مسار", "**العودة** خلال 48 ساعة"))
GYM = {"archetype": "exhibit_argument", "title": "Members stay when they come twice in the first week",
       "title_right": "The second visit decides", "source": {"text": "Club records, 2026"},
       "exhibit": {"title": "Members still active after a year", "unit": "% of joiners by visits in week one"},
       "chart": {"kind": "column", "categories": ["None", "One", "Two", "Three"], "unit": "%", "decimals": 0,
                 "series": [{"name": "Active", "values": [18, 34, 61, 70]}], "highlight_categories": ["Two"]},
       "blocks": [{"text": "The second visit is the turning point", "bullets": ["Retention jumps from 34% to 61%"]},
                  {"text": "Staff can cause it", "bullets": ["A booked session raises it by half"]}],
       "callout": {"bullets": ["**Book** the second visit at the desk", "**Call** those who miss it"]}}
BUSES = dict(copy.deepcopy(GYM), title="Night buses carry shift workers, not party-goers",
             title_right="Hospitals and depots set the peak",
             exhibit={"title": "Boardings by hour", "unit": "thousand a night, 2026"},
             chart={"kind": "column", "categories": ["23h", "00h", "01h", "02h", "03h"], "unit": "k", "decimals": 0,
                    "series": [{"name": "Boardings by hour", "values": [4, 3, 2, 1, 1]}]},
             blocks=[{"text": "Most riders are going to or from work", "bullets": ["Hospitals alone are a quarter"]},
                     {"text": "The first hour is the busiest", "bullets": ["11 pm carries more than 1 am"]}],
             callout={"bullets": ["**Keep** the late service", "**Move** two buses to the depot route"]})
VINEYARD = _grid("The vineyard should replant the lower slope", "main_side", "boxed",
                 {"type": "harvey", "heading": "Slopes compared", "criteria": ["Sun", "Drainage", "Access", "Age"],
                  "rows": [{"label": "Upper", "scores": [4, 4, 1, 3]}, {"label": "Middle", "scores": [3, 3, 3, 3]},
                           {"label": "Lower", "scores": [2, 1, 4, 0]}]},
                 _text("What to plant", "Late grapes suit the cooler ground", "Rows run east to west",
                       "Drains go in before the vines"))
PAGES = {k: v for k, v in list(globals().items()) if k.isupper() and isinstance(v, dict)}


# ------------------------------------------------------------------ measuring the finished slide
@pytest.fixture(scope="module")
def deck(tmp_path_factory):
    """Each page drawn once, alone (a page never depends on its neighbours here): {name: slide}."""
    made = {}

    def get(name):
        if name not in made:
            out = tmp_path_factory.mktemp("dk9") / f"{name}.pptx"
            R.render([copy.deepcopy(PAGES[name])], str(out), carry=False, density="balanced")
            made[name] = Presentation(str(out)).slides[0]
        return made[name]
    return get


def _box(sh):
    return SimpleNamespace(x=sh.left / IN, y=sh.top / IN, w=sh.width / IN, h=sh.height / IN,
                           right=(sh.left + sh.width) / IN, foot=(sh.top + sh.height) / IN, sh=sh)


def _named(sl, *prefixes):
    return sorted((_box(s) for s in sl.shapes if (s.name or "").startswith(prefixes)), key=lambda b: (round(b.y, 1), b.x))


def _size(par):
    return next((r.font.size.pt for r in par.runs if r.font.size), None) or 12.0


def _pars(sh):
    return [p for p in sh.text_frame.paragraphs if p.text.strip()]


def _width(par):
    bold = any(r.font.bold for r in par.runs)
    return text_width_in(par.text.replace("\v", " "), _size(par), R._font("body", bold))


def _lines(par, w):
    bold = any(r.font.bold for r in par.runs)
    return wrap_lines(par.text.replace("\v", "\n"), w, _size(par), R._font("body", bold), 1.0)


def _inner(b):
    tf = b.sh.text_frame
    return b.x + tf.margin_left / IN, b.w - (tf.margin_left + tf.margin_right) / IN


def _words_h(b):
    """The height the words of a box take, as set."""
    _x, w = _inner(b)
    return sum(_lines(p, w) * _size(p) * 1.12 / 72 + (p.space_before.pt / 72 if p.space_before is not None and k else 0)
               for k, p in enumerate(_pars(b.sh)))


def _words_foot(b):
    tf, h = b.sh.text_frame, _words_h(b)
    top, low = tf.margin_top / IN, tf.margin_bottom / IN
    anchor = str(tf.vertical_anchor)
    if "MIDDLE" in anchor:
        return b.y + top + (b.h - top - low + h) / 2
    return b.foot - low if "BOTTOM" in anchor else b.y + top + h


def _body(sl):
    """Shapes with words between the title's rule and the source line."""
    return [b for b in (_box(s) for s in sl.shapes if s.has_text_frame and s.text_frame.text.strip()) if 1.45 < b.y < 7.0]


def _panel_heads(sl):
    return _named(sl, "Heading1", "Heading2", "Heading3", "Heading4", "Tab")


def _pair(marks, head):
    return min(marks, key=lambda m: abs(m.y - head.foot) + (0 if head.x - 0.02 <= m.x and m.right <= head.right + 0.02 else 9))


def _rules(sl):
    """Horizontal lines in the body, the title's rule included."""
    return [b for b in (_box(s) for s in sl.shapes) if b.h < 0.02 and b.w > 1.0 and 1.4 <= b.y < 6.95]


# ------------------------------------------------------------------ accent lines match the words
@pytest.mark.parametrize("name", ["HOSPITAL", "BRIDGE", "LIBRARY", "PLANT"])
def test_the_accent_line_is_as_wide_as_the_words_over_it(deck, name):
    """A floor of 0.6 in ran past "Load", "Steel" and "Path"; a cap of 45% of the panel stopped under the middle of a
    longer heading."""
    sl = deck(name)
    marks, bad = _named(sl, "ov_HeadingMark"), []
    for h in _panel_heads(sl):
        p = _pars(h.sh)[0]
        x, w = _inner(h)
        assert _lines(p, w) == 1, p.text
        m = _pair(marks, h)
        if abs(m.right - (x + _width(p))) > 0.06:
            bad.append((p.text, "words end", round(x + _width(p), 2), "line ends", round(m.right, 2)))
    assert not bad, bad


def test_under_a_heading_of_two_lines_the_accent_line_ends_with_words(deck):
    sl = deck("COFFEE")
    head = next(h for h in _panel_heads(sl) if h.sh.text_frame.text.startswith("Share"))
    p, (x, w) = _pars(head.sh)[0], _inner(head)
    assert _lines(p, w) == 2
    words, first = p.text.split(), ""
    f = R._font("body", True)
    while text_width_in(f"{first} {words[0]}".strip(), _size(p), f) <= w:
        first = f"{first} {words.pop(0)}".strip()
    ends = [x + text_width_in(t, _size(p), f) for t in (first, " ".join(words))]
    m = _pair(_named(sl, "ov_HeadingMark"), head)
    assert min(abs(m.right - e) for e in ends) <= 0.08, (round(m.right, 2), [round(e, 2) for e in ends])


def test_an_arabic_heading_starts_where_its_line_starts(deck):
    """The room kept at the end of a heading stayed on the right when the page was mirrored: the words began 0.12 in
    inside their own line, and beside a heading without that room the columns had two edges."""
    sl = deck("ARABIC")
    bad = [(h.sh.text_frame.text, round(h.sh.text_frame.margin_right / IN, 2)) for h in _panel_heads(sl)
           if h.sh.text_frame.margin_right / IN > 0.02]
    assert not bad, bad


@pytest.mark.parametrize("name", ["WEDDING", "REMOTE"])
def test_a_short_accent_bar_over_a_column_heading_is_as_wide_as_the_words(deck, name):
    """0.5 in over "Saturday" as over "Write it down": it matched neither."""
    sl = deck(name)
    bad = []
    for bar, card in zip(_named(sl, "ov_PillarBar"), _named(sl, "PillarCard"), strict=True):
        p = _pars(card.sh)[0]
        if abs(bar.w - _width(p)) > 0.08:
            bad.append((p.text, "words", round(_width(p), 2), "bar", round(bar.w, 2)))
    assert not bad, bad


# ------------------------------------------------------------------ panel headings
def test_the_two_headings_over_an_exhibit_and_its_argument_match(deck):
    sl = deck("GYM")
    left, right = _named(sl, "role_subtitle_ExhibitTitle")[0], _named(sl, "role_subtitle_Right")[0]

    def look(b):
        p = _pars(b.sh)[0]
        r = p.runs[0]
        return {"size": _size(p), "colour": str(r.font.color.theme_color), "bold": bool(r.font.bold),
                "pitch": p.line_spacing if isinstance(p.line_spacing, float) or p.line_spacing is None else p.line_spacing.pt,
                "top": round(b.y + b.sh.text_frame.margin_top / IN, 2)}
    assert look(left) == look(right)


def test_an_argument_page_and_a_grid_page_head_their_panels_alike(deck):
    """One deck, two kinds of page: 16 pt dark over one panel, 14 pt blue with an accent line over the next slide's."""
    def looks(bs):
        return {(_size(_pars(b.sh)[0]), str(_pars(b.sh)[0].runs[0].font.color.theme_color)) for b in bs}
    arg, grid = deck("GYM"), deck("COFFEE")
    assert looks(_named(arg, "role_subtitle_ExhibitTitle", "role_subtitle_Right")) == looks(_panel_heads(grid))


@pytest.mark.parametrize("name", ["TICKETS", "RAIL", "FESTIVAL"])
def test_every_heading_on_a_page_stands_the_same_way_over_its_rule(deck, name):
    """The rule under a chart's heading was 0.05 in further from the words than the one under the callout's."""
    sl = deck(name)
    gaps = {h.sh.text_frame.text: round(min(r.y for r in _named(sl, "HeadingRule") if r.y > h.y and abs(r.x - h.x) < 0.1)
                                        - h.y, 2) for h in _panel_heads(sl)}
    assert max(gaps.values()) - min(gaps.values()) <= 0.015, gaps


@pytest.mark.parametrize("name", ["HOSPITAL", "RAIL", "FESTIVAL", "PLANT", "REMOTE"])
def test_no_second_line_right_under_a_line(deck, name):
    """A callout drew its own accent rule 0.12 in under its heading's rule, and a page of columns drew one under the
    title's: two lines with nothing between them."""
    sl = deck(name)
    rules, bad = _rules(sl), []
    for a in rules:
        for b in rules:
            if 0.02 < b.y - a.y < 0.35 and min(a.right, b.right) - max(a.x, b.x) > 0.8 * min(a.w, b.w) and not any(
                    a.y - 0.02 <= t.y + 0.02 and _words_foot(t) <= b.y + 0.05 and t.x < b.right and t.right > b.x for t in _body(sl)):
                bad.append((a.sh.name, b.sh.name, round(b.y - a.y, 2)))
    assert not bad, bad


def test_the_headings_of_a_row_of_a_dashboard_stand_on_one_line(deck):
    """Two by two: "Safety" stood 0.11 in higher than "Bookings" beside it, since each column was fitted alone."""
    heads = _panel_heads(deck("HOTEL"))
    assert len(heads) == 4
    assert abs(heads[2].y - heads[3].y) <= 0.01, {h.sh.text_frame.text: round(h.y, 2) for h in heads}


@pytest.mark.parametrize("name", ["HOTEL", "BRIDGE"])
def test_the_figures_of_a_dashboard_are_one_size(deck, name):
    sizes = {b.sh.text_frame.text.split("\n")[0]: _size(_pars(b.sh)[0]) for b in _named(deck(name), "ov_role_numeral_Stat")}
    assert len(sizes) == 8 and len(set(sizes.values())) == 1, sizes


@pytest.mark.parametrize("name", ["HOTEL", "PLANT"])
def test_figures_start_on_the_edge_of_their_heading(deck, name):
    sl = deck(name)
    edges = {round(h.x, 2) for h in _panel_heads(sl)}
    first = [b for b in _named(sl, "ov_role_numeral_Stat") if any(abs(b.x - e) < 0.02 for e in edges)]
    assert first
    bad = [(b.sh.text_frame.text.split("\n")[0], round(b.sh.text_frame.margin_left / IN, 2)) for b in first
           if b.sh.text_frame.margin_left / IN > 0.02]
    assert not bad, bad


# ------------------------------------------------------------------ balance
def _columns(sl):
    """{left edge of a column's heading: (top of its content, foot of its words)}"""
    heads = [h for h in _panel_heads(sl)]
    first = min(h.y for h in heads)
    tops = [h for h in heads if h.y - first < 0.05]
    out = {}
    for h in tops:
        mine = [b for b in _body(sl) if b.x >= h.x - 0.05 and b.x < h.right - 0.05 and b.y > h.foot - 0.01]
        balls = [_box(s) for s in sl.shapes if (s.name or "").startswith("ov_Ball") and h.x <= s.left / IN < h.right]
        out[h.sh.text_frame.text] = max([_words_foot(b) for b in mine] + [b.foot for b in balls]) - h.foot
    return out


@pytest.mark.parametrize("name", ["HOSPITAL", "RAIL", "PLANT", "ARABIC"])
def test_columns_side_by_side_are_filled_to_much_the_same_depth(deck, name):
    """A third of a column beside a full one: the words were at the head of a column four inches tall."""
    cols = _columns(deck(name))
    assert len(cols) < 2 or min(cols.values()) >= 0.6 * max(cols.values()), {k: round(v, 2) for k, v in cols.items()}


@pytest.mark.parametrize("name", ["HOSPITAL", "ARABIC"])
def test_no_tinted_panel_is_mostly_empty(deck, name):
    sl = deck(name)
    bad = [(b.sh.name, round(_words_h(b) / b.h, 2)) for b in _named(sl, "ov_Tint", "Callout")
           if b.sh.text_frame.text.strip() and b.sh.fill.type == 1 and b.h > 1.5 and _words_h(b) < 0.5 * b.h]
    assert not bad, bad


@pytest.mark.parametrize("name", ["FESTIVAL", "MUSEUM"])
def test_words_under_an_exhibit_use_the_width_of_the_page(deck, name):
    """Three short lines at the left of a page-wide row left its right half blank: a row of columns, or larger type."""
    sl = deck(name)
    heads = _panel_heads(sl)
    low = [h for h in heads if h.y > heads[0].y + 1.0]
    words = [b for b in _body(sl) if low and b.y >= low[0].y - 0.02]
    if not words:                                        # beside each other instead: nothing is under anything
        return
    right = max(_inner(b)[0] + max(min(_width(p), _inner(b)[1]) for p in _pars(b.sh)) for b in words)
    assert (right - R.LEFT) / (R.RIGHT - R.LEFT) >= 0.6, (round(right, 2), "of", R.RIGHT)


@pytest.mark.parametrize("name", ["WEDDING"])
def test_a_page_of_columns_starts_where_every_page_starts(deck, name):
    """An open row of columns was pushed an inch down the page: a blank band between the title and its content."""
    sl = deck(name)
    top = min(b.y for b in _named(sl, "ov_PillarRule", "ov_PillarBar", "ov_Icon"))
    assert top <= R.BODY_Y + 0.4, round(top, 2)


@pytest.mark.parametrize("name", ["WEDDING", "REMOTE"])
def test_words_in_an_open_column_stand_on_the_edge_of_its_rule(deck, name):
    """With no box round it, a column's words stood 0.28 in inside the line over them: two left edges in each column."""
    sl = deck(name)
    bad = [(_pars(c.sh)[0].text, round(_inner(c)[0] - c.x, 2)) for c in _named(sl, "PillarCard")
           if c.sh.fill.type != 1 and _inner(c)[0] - c.x > 0.03]
    assert not bad, bad


def test_the_name_of_the_exhibit_is_said_once(deck):
    """"Boardings by hour, k" under the title and "Boardings by hour" under that."""
    sl = deck("BUSES")
    named = [b.sh.text_frame.text for b in _named(sl, "role_subtitle") if "Boardings by hour" in b.sh.text_frame.text]
    assert len(named) == 1, named


# ------------------------------------------------------------------ found while fixing the pages above

def test_a_side_column_starts_under_its_heading_and_uses_its_height(deck):
    """Two points beside a tall exhibit were centred in their column: the opening line hung an inch under its heading."""
    sl = deck("VINEYARD")
    head = next(h for h in _panel_heads(sl) if h.sh.text_frame.text == "What to plant")
    words = [b for b in _body(sl) if b is not head and b.x >= head.x - 0.02 and b.sh.text_frame.text != "What to plant"]
    first = min(_words_foot(b) - _words_h(b) for b in words)
    assert first - head.foot <= 0.8, round(first - head.foot, 2)       # in the middle of the first of three rows
    assert max(_words_foot(b) for b in words) - head.foot >= 0.7 * (R.BODY_Y + 5.0 - head.foot)
    lines = sorted(b.y for b in _rules(sl) if b.x >= head.x - 0.02 and b.y > head.foot + 0.1)
    assert all(b - a > 0.6 for a, b in zip(lines, lines[1:])), [round(y, 2) for y in lines]      # no line drawn twice


def test_an_argument_starts_under_its_heading(deck):
    sl = deck("BUSES")
    rule = _named(sl, "ov_ArgumentRule")[0]
    first = min(b.y for b in _named(sl, "ov_PointCard", "PointCard"))
    assert first - rule.y <= 0.4, round(first - rule.y, 2)


def test_every_other_conclusion_box_is_dark(tmp_path):
    """The so-what boxes of a deck take turns: dark, open, dark. Asking twice on one page made every one of them open."""
    out = tmp_path / "turns.pptx"
    R.render([copy.deepcopy(GYM), copy.deepcopy(BUSES), dict(copy.deepcopy(GYM), title="The same holds in winter")],
             str(out), carry=False, density="balanced")
    assert [bool(_named(sl, "ov_SoWhatArrow")) for sl in Presentation(str(out)).slides] == [True, False, True]


# ------------------------------------------------------------------ found by the reviewer of the first fix
def _argument(title, exhibit, unit, cats, vals, name):
    return dict(copy.deepcopy(GYM), title=title, exhibit=exhibit, title_right="What it means",
                chart={"kind": "column", "categories": cats, "unit": unit, "decimals": 0,
                       "series": [{"name": name, "values": vals}]})


def _drawn(page, tmp_path, *more):
    out = tmp_path / "page.pptx"
    R.render([copy.deepcopy(p) for p in (page, *more)], str(out), carry=False, density="balanced")
    return Presentation(str(out)).slides[0]


@pytest.mark.parametrize("line, unit, want", [
    ("Full year 2026", "EGP M", "Full year 2026, EGP M"), ("Average of three years", "t", "Average of three years, t"),
    ("", "ML", "ML"), ("EGP million, 2026", "EGP M", "EGP million, 2026"), ("Thousand minutes, 2026", "k min", "Thousand minutes, 2026"),
    ("Thousand tonnes a year", "k", "Thousand tonnes a year")])
def test_an_exhibits_line_names_the_unit_of_its_chart(line, unit, want):
    """A line that only says when ("Full year 2026") left bars of 560 and 410 with no unit anywhere on the page."""
    from engines.forge.unit_style import name_units
    page = _argument("Steel leads the order book", {"title": "Orders by product line", "unit": line}, unit,
                     ["Steel", "Cement"], [560, 410], "Orders")
    got = name_units(page)
    assert got["exhibit"]["unit"] == want and not got.get("subtitle")


def test_the_unit_is_on_the_page(tmp_path):
    sl = _drawn(_argument("Steel leads the order book", {"title": "Orders by product line", "unit": "Full year 2026"}, "EGP M",
                          ["Steel", "Cement", "Glass", "Paint"], [560, 410, 120, 95], "Orders"), tmp_path)
    assert sum("EGP M" in s.text_frame.text for s in sl.shapes if s.has_text_frame) == 1


LONG_WORDS = {
    "english": ("quarters", ["Internationalisation", "Telecommunications", "Disintermediation", "Decarbonisation"], [1, 3, 2, 1]),
    "german": ("quarters", ["Kundenzufriedenheit", "Digitalisierung", "Geschäftsführung", "Einkauf"], [2, 1, 3, 2]),
    "even": ("quarters", ["Rechtsschutzversicherung", "Bezirksverwaltung", "Verkehrsinfrastruktur", "Finanzen"], [1, 1, 1, 1]),
    "longest": ("quarters", ["Krankenversicherungsbeiträge", "Betriebskostenabrechnung", "Datenschutzgrundverordnung", "Nahverkehr"], [1, 2, 3, 1]),
    "in the points": ("quarters", ["Tax", "Trade", "Labour", "Health"], [3, 1, 2, 2]),
}


@pytest.mark.parametrize("case", LONG_WORDS)
def test_no_word_of_a_column_is_broken(tmp_path, case):
    """A word wider than its column counts as one line however wide it is: "Telecommunic|ations", its end over the rule."""
    layout, heads, many = LONG_WORDS[case]
    said = ["Internationalisation" if case == "in the points" else "New rules from May", "One owner for each", "Monthly review"]
    sl = _drawn(_grid("Four forces reshape the operator", layout, "boxed", *(_text(h, None, *said[:k]) for h, k in zip(heads, many))), tmp_path)
    bad = []
    for b in _body(sl):
        for p in _pars(b.sh):
            for word in p.text.split():
                need = text_width_in(word, _size(p), R._font("body", any(r.font.bold for r in p.runs)))
                if need > _inner(b)[1] + 0.01:
                    bad.append((b.sh.name, word, _size(p), round(need, 2), round(_inner(b)[1], 2)))
    assert not bad, bad


def _three(title, layout, first, second, chart):
    return _grid(title, layout, "boxed", _text(*first), _text(*second), _chart(chart, ["Q1", "Q2", "Q3"], [21, 25, 31]))


@pytest.mark.parametrize("page", [
    _three("Port calls grow while the cranes wait", "main_stack", ("Cranes", "Two of nine are down", "Parts take eight weeks"),
           ("Trucks", "Arrivals bunch at noon", "No slot system", "Gate opens late"), "Ship calls per week"),
    _three("Parcel volumes outgrow the two depots", "quarters", ("Depots", "Both run at 94%", "The lease ends in May"),
           ("Vans", "Eleven are leased", "Four need repair"), "Parcels per hour"),
    _three("المبيعات تنمو أسرع من المخزون", "main_stack", ("المخزون", "يكفي عشرين يوما", "التوريد يتأخر أسبوعا"),
           ("الفروع", "ثلاثة فروع جديدة", "فرع واحد مغلق"), "المبيعات")], ids=["port", "parcels", "arabic"])
def test_two_short_texts_stand_beside_a_full_height_chart(tmp_path, page):
    """One text alone at the head of a blank half page, with the chart squeezed under the other: the lone text was scored
    as if it ran down its column in rows, and it is only drawn so when every column holds one part."""
    sl = _drawn(page, tmp_path)
    chart = _box(next(s for s in sl.shapes if s.has_chart))
    assert chart.h >= 3.8, round(chart.h, 2)
    texts = [h for h in _panel_heads(sl) if h.sh.text_frame.text in {p["heading"] for p in page["parts"] if p["type"] == "text"}]
    assert len(texts) == 2 and abs(texts[0].x - texts[1].x) < 0.02, "the two texts share a column"


MARKED = {
    "chart": _grid("Staff costs are the whole overrun", "main_side", "boxed",
                   _chart("Overrun by line, $M", ["Staff", "Rent", "Fuel"], [14, 2, 1], "$M"),
                   {"type": "callout", "heading": "So what", "text": "Freeze hiring in the two back offices until the new roster is agreed with the union."}),
    "three figures": _grid("Three clinics carry the waiting list", "main_side", "boxed",
                           _stats("Patients waiting by clinic", ("420", "North"), ("310", "South"), ("95", "West")),
                           {"type": "callout", "heading": "Our advice", "text": "Move two surgeons from West to North until the list is shorter than six weeks."}),
    "two figures": _grid("The museum lives on two halls", "main_side", "boxed",
                         _stats("Visitors per day", ("1,900", "Main hall"), ("700", "Garden")),
                         {"type": "callout", "heading": "Decision", "text": "Open the main hall one hour earlier in July and August."}),
    "arabic": _grid("العيادة تحتاج إلى طبيبين", "main_side", "boxed", _stats("المرضى في اليوم", ("420", "الصباح"), ("310", "المساء")),
                    {"type": "callout", "heading": "القرار", "text": "تعيين طبيبين قبل الصيف."}),
}


@pytest.mark.parametrize("name", MARKED)
def test_the_accent_line_follows_a_heading_that_was_set_larger(tmp_path, name):
    """The spacing pass raised the heading from 14 to 16 or 20 pt after its line was drawn: the line stopped before "$M"."""
    sl = _drawn(MARKED[name], tmp_path)
    marks, heads, bad = _named(sl, "ov_HeadingMark"), _panel_heads(sl), []
    assert len(heads) == len(marks) == 2
    for h in heads:
        p, m = _pars(h.sh)[0], _pair(marks, h)
        x, w = _inner(h)
        ends = (m.x, x + w - _width(p)) if name == "arabic" else (m.right, x + _width(p))      # Arabic starts at the right
        if abs(ends[0] - ends[1]) > 0.06:
            bad.append((p.text, _size(p), "line ends", round(ends[0], 2), "words end", round(ends[1], 2)))
        if name == "arabic":
            assert abs(m.right - (x + w)) < 0.03, "the line starts where the words start"
    assert not bad, bad
