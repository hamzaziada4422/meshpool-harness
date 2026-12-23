"""How a deck opens and ends (DK5): covers, section pages and closing pages that differ from deck to deck and stay the same
for the same deck, with no line broken inside a word or a range, nothing left out, and Arabic pages turned whole."""
import json
import re
import sys
from pathlib import Path

import pytest
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.forge import chrome as CH  # noqa: E402
from engines.forge import common as C  # noqa: E402
from engines.forge.render import render  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "forge_kb_briefs"
IN = 914400
PAGE = 13.333 * 7.5
needs_office = pytest.mark.skipif(not C.find_soffice(), reason="LibreOffice draws the page")

# (title, subtitle, date line, a section of it): the subjects people make decks about
SUBJECTS = [
    ("How coffee travelled the world", "A short history for the evening class", "City library, March 2027", "The first coffee houses"),
    ("Maya and Tom", "Our wedding weekend", "June 2027, Lake Como", "Saturday"),
    ("Machine learning for biologists", "Lecture 1 of 12", "Autumn term 2026", "Training a model"),
    ("Harbour Logistics term loan", "Credit memorandum", "Credit committee, January 2027", "Repayment"),
    ("Year 5 trip to the coast", "Safety briefing for parents", "Parents' evening, May 2027", "What to bring"),
    ("Tidepool finds leaks before they burst", "Seed round", "Investor meeting, January 2027", "The market"),
    ("Third quarter results", "Results and outlook for shareholders", "Investor call, October 2026", "Margins"),
    ("Cutting waiting times at Alder Hospital", "Plan for the board", "Hospital board, January 2027", "Where time is lost"),
    ("Growing Nordlys Energy to 2032", "Strategy options", "Supervisory board, February 2027", "Where growth is"),
    ("Welcome to the team", "Your first week", "New starters, September 2026", "Who does what"),
    ("Protecting the Mara wetlands", "Annual report to donors", "Donor evening, April 2027", "What we saw"),
    ("Office move to Quay Street", "What changes for you", "All staff, February 2027", "Dates"),
    ("Pulp market review", "For the purchasing team", "May 2027", "Supply"),
    ("Closing the pay gap", "People committee paper", "People committee, March 2027", "Causes"),
    ("The Roman aqueducts", "Class 7 history", "Spring term 2027", "How they were built"),
    ("Project Marlow", "Due diligence findings", "Investment committee, November 2026", "Earnings quality"),
    ("Healthy eating at school", "For parents and teachers", "School hall, June 2027", "Lunch"),
    ("A flatter organisation", "Redesign for the executive committee", "Executive committee, November 2026", "Layers"),
    ("Moving payments to the cloud", "Architecture review", "Engineering forum, March 2027", "Data"),
    ("City cycling plan", "Public consultation", "Town hall, July 2027", "Routes"),
    ("Autumn menu", "Tasting notes for the kitchen", "September 2027", "Starters"),
    ("Fire safety training", "For floor wardens", "Site 4, January 2027", "Exits"),
    ("Refinancing the Eastgate portfolio", "Discussion materials for lenders", "Lender meeting, March 2027", "Assets"),
    ("Our brand in 2027", "Creative direction", "Marketing team, December 2026", "Colour"),
    ("Living with diabetes", "A guide for families", "Clinic open day, May 2027", "Food"),
    ("Warehouse robots after one year", "Operations review", "Operations team, April 2027", "Throughput"),
    ("The night sky in winter", "Astronomy club", "Club night, January 2027", "Orion"),
    ("Budget for 2028", "Finance committee paper", "Finance committee, November 2027", "Spending"),
    ("Volunteering in Porto", "What we did and learned", "Reunion, August 2027", "The beach"),
    ("Launching the Lumen sleep band", "Launch plan", "Leadership team, November 2026", "Channels"),
    ("Cyber security readiness", "For the audit committee", "Audit committee, November 2026", "Gaps"),
    ("Jazz in the 1950s", "Listening evening", "Community centre, October 2027", "Bebop"),
    ("Selling to hospitals", "Sales kick-off", "Sales team, January 2027", "Who buys"),
    ("Granite Mining and the climate", "Position and pathway", "Sustainability committee, November 2026", "Emissions"),
    ("Growing tomatoes on a balcony", "Garden club workshop", "April 2027", "Soil"),
    ("Annual meeting of the residents", "Accounts and repairs", "Residents, June 2027", "The roof"),
    ("Merger of two clinics", "Day 45 status", "Steering committee, November 2026", "Staff"),
    ("Learning Spanish in a year", "Study plan", "January 2027", "Speaking"),
    ("Drone deliveries for islands", "Pilot results", "Transport ministry, March 2027", "Costs"),
    ("Thirty years of Bright and Sons", "Anniversary dinner", "Family and staff, May 2027", "The first shop"),
]
STEPS = [{"action": "Agree the plan", "detail": "One page, shared with everyone by Friday.", "owner": "Chair", "timing": "January 2027"},
         {"action": "Book the room", "detail": "Seats for forty, with a screen.", "owner": "Office", "timing": "February 2027"},
         {"action": "Send the invitations", "detail": "Names and numbers back within two weeks.", "owner": "Office", "timing": "March 2027"}]
AR_STEPS = [{"action": "اعتماد الميزانية", "detail": "توسعة قسم الطوارئ والفرز السريع.", "owner": "المدير المالي", "timing": "يناير 2027"},
            {"action": "تعيين الممرضين", "detail": "يكتمل التعيين قبل افتتاح القسم.", "owner": "مديرة التمريض", "timing": "مارس 2027"},
            {"action": "نشر النتائج شهرياً", "detail": "متوسط الانتظار لكل قسم.", "owner": "المدير الطبي", "timing": "أبريل 2027"}]
AR_COVER = {"archetype": "cover", "title": "خطة خفض أوقات الانتظار في مستشفى النور 2026-2028", "subtitle": "عرض لمجلس الإدارة",
            "date": "يناير 2027"}


def _render(path, slides, **brand):
    res = render(json.loads(json.dumps(slides)), str(path), carry=False, brand=brand)
    assert not res.get("errors"), res["errors"]
    return Presentation(str(path))


def _box(sh):
    return tuple((v or 0) / IN for v in (sh.left, sh.top, sh.width, sh.height))


def _said(sh):
    return sh.text_frame.text.strip() if sh.has_text_frame else ""


def _fill(sh):
    m = re.search(r'<a:(?:schemeClr|srgbClr) val="(\w+)"', _xml(sh).split("<a:ln", 1)[0])
    return m.group(1) if m else ""


def _xml(sh):
    from lxml import etree
    return etree.tostring(sh._element).decode()


def look(sl) -> tuple:
    """The design of a page, whatever its words: its large shapes (kind, colour, place to the inch), where its title starts and how
    it is aligned, and the left edges of its text."""
    big = {(sh.shape_type, _fill(sh), *(round(v) for v in _box(sh))) for sh in sl.shapes
           if not _said(sh) and not sh.is_placeholder and _box(sh)[2] * _box(sh)[3] > 1}
    t = sl.shapes.title
    return (frozenset(big), round(_box(t)[0]), str(t.text_frame.paragraphs[0].alignment),
            frozenset(round(_box(sh)[0]) for sh in sl.shapes if len(_said(sh)) > 3 and sh is not t))


@pytest.fixture(scope="module")
def decks(tmp_path_factory):
    d = tmp_path_factory.mktemp("subjects")
    return [_render(d / f"{i}.pptx", [{"archetype": "cover", "title": t, "subtitle": s, "date": w},
                                      {"archetype": "section_divider", "title": sec, "current": "1", "sections": [{"no": "1", "title": sec, "detail": "What this part shows"}]},
                                      {"archetype": "closing", "title": "What happens next", "steps": STEPS}])
            for i, (t, s, w, sec) in enumerate(SUBJECTS)]


@pytest.mark.parametrize("page,least,what", [(0, 8, "covers"), (1, 4, "section pages"), (2, 5, "closing pages")])
def test_decks_on_different_subjects_do_not_look_the_same(decks, page, least, what):
    seen = {look(p.slides[page]) for p in decks}
    assert len(seen) >= least, f"{len(decks)} decks share {len(seen)} design(s) of {what}"


def test_the_twelve_reference_decks_do_not_share_one_cover(tmp_path):
    from collections import Counter
    seen = Counter()
    for d in sorted(p for p in FIX.iterdir() if p.is_dir()):
        seen[look(_render(tmp_path / f"{d.name}.pptx", json.loads((d / "slides.json").read_text())[:1]).slides[0])] += 1
    assert max(seen.values()) <= 4, f"{max(seen.values())} of {sum(seen.values())} decks open on the same cover"


def test_a_deck_keeps_its_look_when_it_is_made_again(tmp_path):
    t, s, w, sec = SUBJECTS[7]
    deck = [{"archetype": "cover", "title": t, "subtitle": s, "date": w}, {"archetype": "section_divider", "title": sec},
            {"archetype": "closing", "title": "What happens next", "steps": STEPS}]
    a = _render(tmp_path / "a.pptx", deck)
    deck[2]["steps"] = [dict(STEPS[0], detail="Two pages, shared by Monday."), *STEPS[1:]]
    b = _render(tmp_path / "b.pptx", deck)
    assert [look(x) for x in a.slides] == [look(x) for x in b.slides]


def test_a_plain_cover_is_not_an_empty_field(decks):
    """Title, subtitle and date in the left half of a navy page: 80% of it had nothing on it."""
    bare = []
    for p, sub in zip(decks, SUBJECTS):
        got = 0.0
        for sh in p.slides[0].shapes:
            x, y, w, h = _box(sh)
            if w * h > 0.9 * PAGE or min(w, h) < 0.1 or (sh.has_text_frame and not _said(sh) and sh.name in ("Firm", "Date")):
                continue                                    # the field itself, a hairline, a box left without words
            got += max(0.0, min(x + w, 13.333) - max(x, 9.6)) * h
        if got < 3:
            bare.append(sub[0])
    assert not bare, f"nothing on the right of {len(bare)} covers of {len(decks)}, e.g. {bare[:3]}"


# ------------------------------------------------------------------ as drawn: LibreOffice's own lines
def _chars(page):
    tp = page.get_textpage()
    out = []
    for i in range(tp.count_chars()):
        c = tp.get_text_range(i, 1)
        if not c.strip() and c != "\x02":
            continue
        c = "-" if c in "\x02\ufffe\u2010\u2011\u2013" else c
        x0, y0, x1, y1 = tp.get_charbox(i)
        out.append((c, (y0 + y1) / 2, y1 - y0, y1))
    return out


def _pdf(pptx, out):
    import pypdfium2 as pdfium
    return pdfium.PdfDocument(str(C.soffice_convert(str(pptx), "pdf", str(out), 240)))


def _broken(page, words: str) -> list[str]:
    """The hyphenated words and ranges of `words` whose ends the page draws on two lines."""
    chars = _chars(page)
    text = "".join(c[0] for c in chars)
    out = []
    for tok in re.findall(r"\w+(?:[-\u2013]\w+)+", words):
        first, last = re.split(r"[-\u2013]", tok)[0], re.split(r"[-\u2013]", tok)[-1]
        a = text.find(first + "-")
        a = text.find(first) if a < 0 else a
        b = text.find(last, a + len(first)) if text.find(last, a + len(first)) >= 0 else text.find(last)
        assert a >= 0 and b >= 0, f"{tok!r} is not on the page"
        if abs(chars[a][1] - chars[b][1]) > max(chars[a][2], chars[b][2]):
            out.append(tok)
    return out


HYPHENATED = ["Entering Vietnam plant-based dairy in two stages", "Nimbus Air: on-time performance, July-September 2026",
              "Fixing the late-delivery problem at Brightwell Foods", "Our three-year plan for a zero-waste kitchen, 2026-28",
              "Endorse the long-term capital plan 2026-2030", "Community health-worker training in north-western Kenya"]


@needs_office
def test_no_cover_breaks_a_line_inside_a_word_or_a_range(tmp_path):
    covers = [{"archetype": "cover", "title": t, "subtitle": "For the committee", "date": "May 2027", "cover_style": style}
              for style in CH.STYLES for t in HYPHENATED] + [dict(AR_COVER, cover_style=style) for style in CH.STYLES]
    _render(tmp_path / "d.pptx", covers)
    doc = _pdf(tmp_path / "d.pptx", tmp_path)
    got = {f"{s['cover_style']}: {s['title'][:44]}": b for s, page in zip(covers, doc) if (b := _broken(page, s["title"]))}
    assert not got, got


@needs_office
def test_a_cover_with_its_contents_keeps_its_words_whole(tmp_path):
    body = [{"archetype": "argument_only", "section": n, "title": f"{n} in short", "blocks": [{"text": "What we see", "bullets": [
        {"text": "It holds in all three regions"}, {"text": "It has held for two years"}]}]} for n in ("What it costs", "Where it starts")]
    for i, t in enumerate(HYPHENATED[:4]):
        _render(tmp_path / f"{i}.pptx", [{"archetype": "cover", "title": t, "subtitle": "For the committee", "date": "May 2027"}] + body)
    got = {t: b for i, t in enumerate(HYPHENATED[:4]) if (b := _broken(_pdf(tmp_path / f"{i}.pptx", tmp_path)[0], t))}
    assert not got, got


@needs_office
def test_a_step_on_the_closing_page_keeps_its_words_whole(tmp_path):
    names = ["Endorse the 2026-28 strategy", "Sign the co-manufacturer", "Set the month-24 gate"]
    _render(tmp_path / "d.pptx", [{"archetype": "closing", "title": "Approve the plan", "steps": [
        dict(st, action=a, milestones=["Signed by both sides"]) for st, a in zip(STEPS, names)]}])
    page = _pdf(tmp_path / "d.pptx", tmp_path)[0]
    assert not [b for a in names for b in _broken(page, a)]


# ------------------------------------------------------------------ closing pages
def _sizes(sl, words: str) -> set:
    return {r.font.size.pt for sh in sl.shapes if sh.has_text_frame for p in sh.text_frame.paragraphs for r in p.runs
            if r.font.size and r.text.strip() and words in p.text}


@pytest.mark.parametrize("name", sorted(p.name for p in FIX.iterdir() if p.is_dir()))
def test_owner_and_date_are_as_large_as_the_text_beside_them(tmp_path, name):
    s = json.loads((FIX / name / "slides.json").read_text())[-1]
    sl = _render(tmp_path / "d.pptx", [s]).slides[0]
    for st in s["steps"]:
        text, own = min(_sizes(sl, st["detail"][:30])), min(_sizes(sl, st["owner"]))
        assert own >= text, f"{st['owner']} at {own:g} pt beside {text:g} pt"


def test_points_to_remember_are_not_called_next_steps(tmp_path):
    """No owner and no date on any of them: three facts to take home stood under "Next step" and "What it involves"."""
    sl = _render(tmp_path / "d.pptx", [{"archetype": "closing", "title": "Three things to remember about coffee", "steps": [
        {"action": "It began as a drink for prayer", "detail": "Monks in Yemen used it to stay awake at night."},
        {"action": "Trade carried it", "detail": "Merchants brought it to Venice by 1615."},
        {"action": "Price still decides who gains", "detail": "Growers keep a tenth of the price of a cup."}]}]).slides[0]
    said = {_said(sh) for sh in sl.shapes}
    assert not said & {"Next step", "What it involves"}


@needs_office
def test_one_decision_keeps_its_owner_and_its_date_whole(tmp_path):
    _render(tmp_path / "d.pptx", [{"archetype": "closing", "title": "One decision today: fund the spare aircraft", "steps": [
        {"action": "Approve the $7.8M lease", "detail": "A spare A320 at the hub from April 2027 recovers about 1.9 points of on-time performance.",
         "owner": "COO", "timing": "This meeting"}]}])
    chars = _chars(_pdf(tmp_path / "d.pptx", tmp_path)[0])
    i = "".join(c[0] for c in chars).find("Thismeeting")
    assert i >= 0 and abs(chars[i][1] - chars[i + 6][1]) < chars[i][2], '"This" and "meeting" are on two lines'


def test_an_end_page_has_no_rule_over_nothing(tmp_path):
    sl = _render(tmp_path / "d.pptx", [{"archetype": "cover", "title": "Maya and Tom", "subtitle": "Our wedding weekend", "date": "June 2027"},
                                       {"archetype": "end", "title": "Thank you for coming", "subtitle": "Photos will be on the shared album"}]).slides[1]
    rules = [_box(sh) for sh in sl.shapes if _box(sh)[3] < 0.05 and _box(sh)[2] > 6]
    lone = [r for r in rules if not any(_said(sh) and r[1] - 0.05 <= _box(sh)[1] < r[1] + 0.6 for sh in sl.shapes)]
    assert not lone, "a line across the foot of the page with no words under it"


# ------------------------------------------------------------------ long decks, and what a cover was given
def _body(n: int) -> list[dict]:
    parts = ("Demand", "Supply", "Price", "Plan")
    return [{"archetype": "argument_only", "section": parts[i * 4 // n], "title": f"Point {i + 1} about {parts[i * 4 // n].lower()}", "blocks": [
        {"text": "What we see", "bullets": [{"text": "It holds in all three regions"}, {"text": "It has held for two years"}]}]} for i in range(n)]


def test_a_deck_of_more_than_ten_slides_shows_where_the_reader_is(tmp_path):
    cover = {"archetype": "cover", "title": "Pulp market review", "subtitle": "For the purchasing team", "date": "May 2027"}
    on = lambda prs: [i for i, sl in enumerate(prs.slides, 1) if any("ov_TrackerTab" in sh.name or sh.name.startswith("AgendaName") for sh in sl.shapes)]   # noqa: E731
    assert on(_render(tmp_path / "long.pptx", [cover] + _body(11))), "12 slides in four parts: no agenda and no tracker"
    assert not on(_render(tmp_path / "short.pptx", [cover] + _body(5)))      # a short deck needs neither


@pytest.mark.parametrize("style", [s for s in CH.STYLES if s != "photo"])
def test_every_cover_shows_the_figures_it_was_given(tmp_path, style):
    sl = _render(tmp_path / "d.pptx", [{"archetype": "cover", "title": "Harbour Logistics term loan", "subtitle": "Credit memorandum", "date": "January 2027",
                                        "cover_style": style, "metrics": [{"value": "$85M", "label": "Facility requested"}, {"value": "2.4x", "label": "Net debt to EBITDA"}]}]).slides[0]
    said = " ".join(_said(sh) for sh in sl.shapes)
    assert "$85M" in said and "Net debt to EBITDA" in said


def test_a_clients_template_keeps_its_own_cover(tmp_path):
    kit = Path(__file__).resolve().parents[2] / "testkit"
    sys.path[:0] = [str(kit), str(kit / "masters")]
    import make_client_templates as MT
    from engines.forge import brand as B
    prof = B.learn([str(MT.make("northwind", tmp_path))], folder=str(tmp_path / "look"))
    for i, (t, s, w, _sec) in enumerate(SUBJECTS[:3]):
        render([{"archetype": "cover", "title": t, "subtitle": s, "date": w}], str(tmp_path / "d.pptx"), fix_labels=False, **B.render_kwargs(prof))
        sl = Presentation(str(tmp_path / "d.pptx")).slides[0]
        assert not [sh.name for sh in sl.shapes if not sh.is_placeholder], "something was drawn on the client's cover"


# ------------------------------------------------------------------ Arabic
def test_an_arabic_deck_has_no_english_headings_of_ours(tmp_path):
    rows = [{"no": str(i + 1), "title": t, "detail": d} for i, (t, d) in enumerate((("أين يضيع الوقت", "نصف الانتظار قبل الفرز"), ("الخطة", "ثلاث مراحل")))]
    prs = _render(tmp_path / "d.pptx", [AR_COVER, {"archetype": "agenda", "sections": rows},
                                        {"archetype": "closing", "title": "نطلب من المجلس اعتماد المرحلة الأولى", "steps": AR_STEPS}])
    got = {i: w for i, sl in enumerate(prs.slides, 1) if (w := [_said(sh) for sh in sl.shapes if re.search(r"[A-Za-z]{3}", _said(sh))])}
    assert not got, got


def test_an_arabic_section_page_turns_its_large_numeral_too(tmp_path):
    """The numeral stays on the side away from the name: only its place was turned, its alignment was turned back."""
    from pptx.enum.text import PP_ALIGN
    row = [{"no": "1", "title": "أين يضيع الوقت", "detail": "نصف الانتظار قبل الفرز"}]
    sl = _render(tmp_path / "d.pptx", [{"archetype": "section_divider", "title": "أين يضيع الوقت", "current": "1", "sections": row}]).slides[0]
    marks = [sh for sh in sl.shapes if "Watermark" in sh.name]
    assert all(sh.text_frame.paragraphs[0].alignment == PP_ALIGN.LEFT for sh in marks)


def test_an_arabic_subtitle_starts_on_the_edge_of_its_title(tmp_path):
    sl = _render(tmp_path / "d.pptx", [AR_COVER]).slides[0]
    edge = lambda sh: _box(sh)[0] + _box(sh)[2] - sh.text_frame.margin_right / IN                # noqa: E731
    sub = next(sh for sh in sl.placeholders if sh.placeholder_format.idx == 1)
    assert edge(sub) == pytest.approx(edge(sl.shapes.title), abs=0.03)


@needs_office
def test_an_arabic_cover_is_the_mirror_of_the_english_one(tmp_path):
    """The slanted block was moved to the other side but not turned, and the bar stood on the first line of the title."""
    styles = [s for s in CH.STYLES if s != "photo"]
    en = {"archetype": "cover", "title": "Shorter waits", "subtitle": "For the board", "date": "January 2027"}
    _render(tmp_path / "en.pptx", [dict(en, cover_style=s) for s in styles])
    prs = _render(tmp_path / "ar.pptx", [dict(AR_COVER, cover_style=s) for s in styles])
    e, a = _pdf(tmp_path / "en.pptx", tmp_path), _pdf(tmp_path / "ar.pptx", tmp_path)
    bad = []
    for i, s in enumerate(styles):
        x, y = (d[i].render(scale=1).to_pil().convert("RGB") for d in (e, a))
        w, h = x.size
        for px, py in ((3, 3), (3, h - 4), (w - 4, 3), (w - 4, h - 4)):     # the four corners, where no words stand
            if sum(abs(p - q) for p, q in zip(x.getpixel((px, py)), y.getpixel((w - 1 - px, py)))) > 60:
                bad.append(f"{s}: corner {px},{py} is not the mirror of the English page")
        bar = next((sh for sh in prs.slides[i].shapes if "CoverBar" in sh.name), None)
        if bar is not None:
            top = 7.5 - max(c[3] for c in _chars(a[i])) / 72
            if top < _box(bar)[1] + _box(bar)[3]:
                bad.append(f"{s}: the bar stands on the title")
    assert not bad, bad


# ------------------------------------------------------------------ found by the second reviewer
LONG_SOURCE = ("Company accounts 2023-2026; Knight Frank industrial rents, Q3 2026, table 4; interviews with 14 depot managers in Rotterdam, Antwerp "
               "and Ghent; Eurostat road freight statistics, series road_go_ta_tott; management plan, November 2026")
LONG = [{"archetype": "cover", "title": "Pulp market review", "subtitle": "For the purchasing team", "date": "May 2027"}] + [
    dict(b, source={"text": LONG_SOURCE if i % 3 == 0 else "Company accounts"}) for i, b in enumerate(_body(11))]


def _named(sl, start):
    return [sh for sh in sl.shapes if sh.name.startswith(start)]


def test_section_tabs_do_not_cost_a_page_its_source_line(tmp_path):
    prs = _render(tmp_path / "d.pptx", LONG)
    for i, sl in enumerate(prs.slides):
        if not i:
            continue
        src, tabs = _named(sl, "Source")[-1], _named(sl, "ov_TrackerTab")
        assert _said(src).endswith(LONG[i]["source"]["text"]), f"slide {i + 1}: {_said(src)}"
        assert tabs, f"slide {i + 1} has no tabs"
        assert _box(src)[1] + _box(src)[3] <= min(_box(t)[1] for t in tabs) + 0.02, "the source runs into the tabs"
    assert len({round(_box(_named(sl, "SourceRule")[0])[1], 2) for sl in list(prs.slides)[1:]}) == 1, "the foot jumps from page to page"


def test_an_exhibits_own_long_source_is_kept_with_tabs(tmp_path):
    deck = json.loads(json.dumps(LONG))
    for s in deck[1:]:
        s["source"] = {"text": "Company accounts"}
    deck[3] = {"archetype": "bar_takeaway", "section": "Demand", "title": "Demand grew in every region", "takeaway": {"text": "The north grew most"},
               "chart": {"kind": "column", "unit": "$m", "categories": ["2024", "2025", "2026"], "series": [{"name": "Sales", "values": [10, 12, 15]}],
                         "source": {"text": LONG_SOURCE}}, "bullets": [{"text": "The north grew most"}]}
    sl = _render(tmp_path / "d.pptx", deck).slides[3]
    said = " ".join(_said(sh) for sh in _named(sl, "Source"))
    if "Knight Frank" in said:                              # the page prints it: then whole
        assert "management plan, November 2026" in said


def test_section_tabs_can_be_refused(tmp_path):
    assert not any(_named(sl, "ov_TrackerTab") for sl in _render(tmp_path / "d.pptx", LONG, tracker=False).slides)
    for ask in ("A 14-slide market review without section tabs", "No tabs at the bottom, please"):
        assert CH.chrome_look(ask)["tracker"] is False
    assert CH.chrome_look("A market review with section tabs")["tracker"] is True


@pytest.mark.parametrize("name", ["northwind", "obsidian", "corvo", "halden"])
def test_a_long_deck_on_a_clients_template_keeps_its_source_line(tmp_path, name):
    """No tabs are drawn on a client's page, so nothing is taken from its source for them: as in the same deck with the tabs refused."""
    kit = Path(__file__).resolve().parents[2] / "testkit"
    sys.path[:0] = [str(kit), str(kit / "masters")]
    import make_client_templates as MT
    from engines.forge import brand as B
    kw = B.render_kwargs(B.learn([str(MT.make(name, tmp_path))], folder=str(tmp_path / "look")))
    said = []
    for off in ({}, {"tracker": False}):
        render(json.loads(json.dumps(LONG)), str(tmp_path / "d.pptx"), fix_labels=False, carry=False, **{**kw, "brand": {**(kw.get("brand") or {}), **off}})
        said.append(_said(_named(Presentation(str(tmp_path / "d.pptx")).slides[1], "Source")[0]))
    assert said[0] == said[1] and "Eurostat" in said[0]


def test_no_page_of_ours_has_the_bars_our_own_check_refuses(tmp_path):
    """Two of the closings drew a coloured bar on the edge of a card, which the final check calls drawn by hand (P9)."""
    from engines.forge.handmade import findings
    styles, figs = [s for s in CH.STYLES if s != "photo"], [{"value": "$85M", "label": "Facility requested"}, {"value": "2.4x", "label": "Net debt to EBITDA"}]
    cov = {"archetype": "cover", "title": "Harbour Logistics term loan", "subtitle": "Credit memorandum", "date": "January 2027"}
    rows = [{"no": str(i + 1), "title": t, "detail": "What this part shows"} for i, t in enumerate(("Demand", "Supply", "Price"))]
    from engines.forge.openings import CLOSINGS, SECTIONS
    _render(tmp_path / "d.pptx", [dict(cov, cover_style=s) for s in styles] + [dict(cov, cover_style=s, metrics=figs) for s in styles]
            + [{"archetype": "section_divider", "title": "Supply", "current": "2", "sections": rows, "section_style": s} for s in SECTIONS]
            + [{"archetype": "closing", "title": "Approve the plan", "closing_style": c, "steps": k}
               for c in CLOSINGS for k in (STEPS, STEPS[:2], STEPS[:1], [{"action": "Approve the plan", "detail": "It holds for one year."}])])
    assert not findings(str(tmp_path / "d.pptx"))


def test_every_closing_is_the_one_people_get(tmp_path):
    """A page that breaks a spacing rule is drawn again as the plain rows, without a word: a closing that always did was never seen."""
    mark = {"columns": "ov_StepHead1", "dates": "ov_StepBand1", "panel": "ov_StepPanel1", "owners": "OwnerAction1"}
    long = [dict(s, detail="Set a floor and a ceiling by customer segment so that a deep discount needs a written reason.",
                 milestones=["Signed off in December"]) for s in STEPS[:3]]
    for steps in (STEPS[:3], STEPS, long):
        for name, shape in mark.items():
            sl = _render(tmp_path / "d.pptx", [{"archetype": "closing", "title": "Approve the plan and name the lead", "closing_style": name, "steps": steps}]).slides[0]
            assert _named(sl, shape), f"{name} with {len(steps)} steps came out as {[sh.name for sh in sl.shapes][2:6]}"


def test_a_step_written_the_schemas_way_keeps_its_words(tmp_path):
    prs = _render(tmp_path / "d.pptx", [{"archetype": "closing", "title": "Approve the plan", "closing_style": c, "steps": [
        {"title": s["action"], "text": s["detail"]} for s in STEPS]} for c in ("rows", "columns", "panel")])
    for sl in prs.slides:
        said = " ".join(_said(sh) for sh in sl.shapes if sh.has_text_frame)
        assert all(s["action"] in said and s["detail"] in said for s in STEPS)


@pytest.mark.parametrize("closing", ["rows", "columns", "dates", "panel", "owners"])
def test_a_clean_deck_passes_the_final_check_with_every_closing(tmp_path, closing):
    from engines.forge.integrity import final_gate
    _render(tmp_path / "d.pptx", [{"archetype": "cover", "title": "Depot plan", "subtitle": "Paper for the board", "date": "January 2027"}, _body(1)[0] | {
        "source": {"text": "Company accounts"}, "title": "Two depots can serve the whole north region"},
        {"archetype": "closing", "closing_style": closing, "title": "Approve the plan and name the lead", "steps": STEPS}])
    got = final_gate(tmp_path / "d.pptx")
    assert "glued" not in got["why"], got["why"]


AR_TITLES = ["تقرير نتائج الربع الثالث 2026 وتوقعات السنة المالية لمجموعة النيل للأغذية والمشروبات",
             "خطة تقليل أوقات الانتظار في مستشفى النور من 6.4 إلى 3.5 ساعة خلال عام 2027",
             "إعادة هيكلة شبكة التوزيع وخفض التكاليف التشغيلية لشركة الدلتا للنقل"]


@needs_office
def test_an_arabic_title_does_not_run_into_its_subtitle(tmp_path):
    """Drawn in a wider face than it is measured in, the title took a line more than planned."""
    styles = [s for s in CH.STYLES if s != "photo"]
    figs = [{"value": "6.4", "label": "ساعة انتظار اليوم"}, {"value": "3.5", "label": "ساعة في نهاية 2027"}]
    deck = [{"archetype": "cover", "title": t, "subtitle": "عرض لمجلس الإدارة", "date": "نوفمبر 2026", "cover_style": s, **more}
            for t, more in ((AR_TITLES[0], {}), (AR_TITLES[1], {}), (AR_TITLES[2], {"metrics": figs})) for s in styles]
    prs = _render(tmp_path / "d.pptx", deck)
    subs = []
    for sl in prs.slides:                                   # the title alone, so its lines can be told from the rest
        subs.append(_box(next(sh for sh in sl.placeholders if sh.placeholder_format.idx == 1))[1])
        for sh in list(sl.shapes):
            if sh is not sl.shapes.title and sh.shape_id != sl.shapes.title.shape_id:
                sh._element.getparent().remove(sh._element)
    prs.save(str(tmp_path / "t.pptx"))
    bad = []
    for sl, s, top, page in zip(prs.slides, deck, subs, _pdf(tmp_path / "t.pptx", tmp_path)):
        tp = page.get_textpage()
        low = max(7.5 - tp.get_charbox(i)[1] / 72 for i in range(tp.count_chars()) if tp.get_text_range(i, 1).strip())
        if low > top + 0.12:                                # a letter's tail may touch the room over the subtitle, a line may not
            bad.append((s["cover_style"], s["title"][:30], round(low, 2), round(top, 2)))
    assert not bad, bad


def test_decks_with_named_sections_do_not_share_a_few_covers(tmp_path):
    """The planner names a section on every slide, so a deck under ten slides opens on the cover with its contents: eight designs too."""
    seen = {look(_render(tmp_path / "d.pptx", [{"archetype": "cover", "title": t, "subtitle": s, "date": d}] + [
        dict(b, section=p) for b, p in zip(_body(2), (sec, "What it costs"))]).slides[0]) for t, s, d, sec in SUBJECTS[::2]}
    assert len(seen) >= 8, f"{len(SUBJECTS[::2])} decks with sections share {len(seen)} covers"


def test_every_cover_has_its_own_ground_for_two_columns(tmp_path):
    figs = [{"value": "$85M", "label": "Facility requested"}, {"value": "2.4x", "label": "Net debt to EBITDA"}]
    prs = _render(tmp_path / "d.pptx", [{"archetype": "cover", "title": "Harbour Logistics term loan", "date": "May 2027", "cover_style": s, "metrics": figs}
                                        for s in CH.STYLES if s != "photo"])
    assert len({look(sl)[0] for sl in prs.slides}) == len(CH.STYLES) - 1


def test_two_decks_in_a_row_do_not_look_alike(tmp_path):
    """The look of the last deck is remembered for the user, whatever the subjects; a deck made again keeps its own."""
    from engines.forge import look_memory as LM
    finance = [s for s in SUBJECTS if re.search("loan|results|Budget|Refinanc|Seed|Project Marlow", " ".join(s))]
    pages, was = [], {}
    for i, (t, s, d, sec) in enumerate(finance * 2):
        deck = [{"archetype": "cover", "title": t, "subtitle": s, "date": d}, {"archetype": "section_divider", "title": sec},
                {"archetype": "closing", "title": "What happens next", "steps": STEPS}]
        LM.begin(deck)
        prs = _render(tmp_path / "d.pptx", deck)
        render(deck, str(tmp_path / "d.pptx"), carry=False)
        LM.keep(deck)
        now = deck[0]["_look"]
        if i < len(finance):
            if pages:
                assert now["cover"] != pages[-1]["cover"] and now["closing"] != pages[-1]["closing"] and now["section"] != pages[-1]["section"]
            pages.append(now)
            was[t] = [look(x) for x in prs.slides]
        else:
            assert [look(x) for x in prs.slides] == was[t], f"{t} made again looks different"
    assert t not in LM._file().read_text(), "the words of a cover are not for this file"


def test_an_edited_deck_keeps_its_cover(tmp_path):
    """The look is kept with the slides, so a new title does not change the design."""
    deck = [{"archetype": "cover", "title": "Third quarter results", "subtitle": "For shareholders", "date": "May 2027"}]
    render(deck, str(tmp_path / "a.pptx"), carry=False)
    a = look(Presentation(str(tmp_path / "a.pptx")).slides[0])
    for title in ("Wedding of Maya and Tom", "The Roman aqueducts", "Drone deliveries for islands"):
        deck[0]["title"] = title
        render(deck, str(tmp_path / "b.pptx"), carry=False)
        assert look(Presentation(str(tmp_path / "b.pptx")).slides[0])[0] == a[0]
