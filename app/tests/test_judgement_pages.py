"""Judgement pages (options against criteria, 2x2, risk maps, SWOT, value chains, risk rows): what the slide shows is
what the writer gave. No score turned into another, no word or figure lost, a key that explains every mark, the winner
marked, points where their values put them. Renderer only: no model, no LibreOffice.

Names the tests rely on: `ov_Hv{part}_{row}_{column}` a score, `ov_HvKeyBall*` its key, `ov_HvCell{part}_{row}` a row's
label, `ov_MxPoint{part}_{k}` a plotted point (its alt text holds the point's label), `ov_Quadrant{part}_{k}`,
`ov_M3Cell*`, `ov_M3Key*` the key of a risk map's shading.
"""
import json
import re
from pathlib import Path

import pytest
from pptx import Presentation

from engines.forge import render as R

BRIEFS = Path(__file__).parent / "fixtures" / "forge_kb_briefs"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
CRIT = ["Five-year cost", "Time to go live", "Fit with plants", "Vendor risk"]
ERP = [{"label": "Upgrade current system", "scores": [3, 4, 1, 2]},
       {"label": "Cloud ERP suite", "scores": [3, 3, 3, 4]},
       {"label": "Best-of-breed stack", "scores": [1, 1, 4, 3]},
       {"label": "Build in house", "scores": [0, 0, 4, 1]}]


def _grid(title, *parts, layout="full", **k):
    return dict({"archetype": "grid", "id": "s1", "node": "n1", "title": title, "layout": layout, "parts": list(parts),
                 "source": {"text": "Steering group, 2026"}}, **k)


def _harvey(rows, crit=CRIT, **k):
    return dict({"type": "harvey", "heading": "Options against criteria", "criteria": crit, "rows": rows}, **k)


def _draw(tmp_path, *slides):
    """The last of the slides as drawn, and the result of the render."""
    out = tmp_path / "deck.pptx"
    r = R.render(list(slides), str(out), carry=False, density="balanced", fix_labels=False)
    return r, Presentation(str(out)).slides[-1]


def _alt(sh) -> str:
    return (sh._element.xpath("./*[1]/p:cNvPr/@descr") or [""])[0]


def _text(sl) -> str:
    out = []
    for sh in sl.shapes:
        if sh.has_text_frame:
            out.append(sh.text_frame.text)
        elif getattr(sh, "has_table", False) and sh.has_table:
            out += [c.text for row in sh.table.rows for c in row.cells]
    return "\n".join(out)


def _named(sl, start):
    return [sh for sh in sl.shapes if sh.name.removeprefix("rtl:mirrored ").startswith(start)]


def _ball(sl, row, col) -> str:
    """The level drawn for one score, from the alternative text ("75%"); "" when no ball is drawn there."""
    got = [_alt(sh) for sh in _named(sl, f"ov_Hv1_{row}_{col}") if not sh.name.endswith("_fill")]
    m = re.search(r"\d+", got[0]) if got else None
    return f"{m.group()}%" if m else ""


def _surface(sh):
    """The fill and the outline of a shape as the file states them, without its text."""
    sp = sh._element.spPr
    fill = "|".join(e.get("val") for e in sp.xpath("./a:solidFill/*"))
    line = "|".join(e.get("val") for e in sp.xpath("./a:ln/a:solidFill/*"))
    return fill, line


def _seen(sh) -> bool:
    """A box that can be seen on the white page: a fill that is not the page's own, or an outline."""
    fill, line = _surface(sh)
    return bool(line and line != "bg1") or bool(fill and fill != "bg1")


# ------------------------------------------------------------------ options against criteria

def test_the_key_explains_every_level_the_balls_show(tmp_path):
    _, sl = _draw(tmp_path, _grid("The cloud suite is the best of four systems", _harvey(ERP)))
    drawn = {_ball(sl, r, c) for r in range(1, 5) for c in range(1, 5)}
    assert drawn == {"0%", "25%", "50%", "75%", "100%"}
    key = {f"{m}%" for sh in _named(sl, "ov_HvKeyBall") for m in re.findall(r"(\d+)%", _alt(sh))}
    assert drawn <= key, f"the key has no entry for {sorted(drawn - key)}"


def test_scores_from_1_to_5_are_not_drawn_as_empty_balls(tmp_path):
    rows = [{"label": "Alpha Castings", "scores": [3, 2, 5]}, {"label": "Delta Forge", "scores": [5, 5, 3]},
            {"label": "Gamma Tooling", "scores": [1, 2, 4]}]
    _, sl = _draw(tmp_path, _grid("Delta Forge leads on quality and delivery",
                                  _harvey(rows, ["Quality", "Delivery", "Price"], heading="Supplier scores, 1 to 5")))
    assert _ball(sl, 2, 1) == "100%", "5 of 5 is a full ball"
    assert _ball(sl, 1, 1) not in ("0%", "100%"), "3 of 5 is a part-filled ball"
    assert int(_ball(sl, 3, 1)[:-1]) < int(_ball(sl, 1, 1)[:-1]) < int(_ball(sl, 2, 1)[:-1])


def test_a_score_that_was_not_given_is_not_drawn_as_the_worst_score(tmp_path):
    rows = [{"label": "Air-source pump", "scores": [3, 3, None]}, {"label": "Ground-source pump", "scores": [4, 4, "n/a"]},
            {"label": "Gas boiler", "scores": [1, 3, 0]}]
    _, sl = _draw(tmp_path, _grid("Noise was not measured for heat pumps", _harvey(rows, ["Cost", "Comfort", "Noise"])))
    assert _ball(sl, 3, 3) == "0%"                         # a real zero stays an empty ball
    assert _ball(sl, 1, 3) == "" and _ball(sl, 2, 3) == "", "a missing score reads as 'weak'"
    assert re.search(r"n/a|–|not (scored|measured|available)", _text(sl), re.I)


def test_a_score_between_two_levels_is_not_rounded_to_full_marks(tmp_path):
    rows = [{"label": "Heat pump", "scores": [3.5, 0.5]}, {"label": "Gas boiler", "scores": [2, 4]}]
    _, sl = _draw(tmp_path, _grid("The heat pump runs at a lower cost", _harvey(rows, ["Running cost", "Fit"])))
    assert _ball(sl, 1, 1) != "100%", "3.5 of 4 is drawn as a full ball"
    assert _ball(sl, 1, 2) != "0%", "0.5 of 4 is drawn as an empty ball"


def test_weights_and_weighted_totals_are_on_the_slide(tmp_path):
    _, sl = _draw(tmp_path, _grid("The cloud suite scores highest once cost and speed are weighted",
                                  _harvey(ERP, weights=[40, 30, 20, 10])))
    text = _text(sl)
    for w in ("40%", "30%", "20%", "10%"):
        assert w in text, f"weight {w} is not shown"
    # 3x.4+4x.3+1x.2+2x.1, 3x.4+3x.3+3x.2+4x.1, 1x.4+1x.3+4x.2+3x.1, 4x.2+1x.1
    for total in ("2.8", "3.1", "1.8", "0.9"):
        assert re.search(rf"(?<![\d.]){re.escape(total)}(?!\d)", text), f"weighted total {total} is not shown"


@pytest.mark.parametrize("title,rows,best", [
    ("The cloud suite is the system to buy", [dict(r, highlight=k == 1) for k, r in enumerate(ERP)], 1),
    ("SME focus plus efficiency scores highest of four strategic options",
     [{"label": "Stay the course", "scores": [0, 4, 4, 1]}, {"label": "Digital-led retail", "scores": [2, 2, 2, 3]},
      {"label": "SME focus plus efficiency", "scores": [4, 3, 3, 3]}, {"label": "Merger", "scores": [3, 0, 1, 2]}], 2),
    ("Option B balances speed, cost and scale better than A or C",
     [{"label": "A. Export only", "scores": [4, 1, 1, 0]}, {"label": "B. Co-manufacturer", "scores": [3, 3, 2, 4]},
      {"label": "C. Own plant", "scores": [0, 0, 4, 4]}], 1)], ids=["highlight", "named in the title", "by its letter"])
def test_the_winning_option_is_marked(tmp_path, title, rows, best):
    _, sl = _draw(tmp_path, _grid(title, _harvey(rows)))
    looks = [_surface(sh) for sh in _named(sl, "ov_HvCell")]
    assert len(looks) == len(rows)
    others = {v for k, v in enumerate(looks) if k != best}
    assert len(others) == 1 and looks[best] not in others, f"the rows look alike: {looks}"


def test_no_option_is_marked_when_nothing_names_a_winner(tmp_path):
    _, sl = _draw(tmp_path, _grid("Each system has one weak point the board must accept", _harvey(ERP)))
    assert len({_surface(sh) for sh in _named(sl, "ov_HvCell")}) == 1


# ------------------------------------------------------------------ 2x2

QUADS = [{"title": "Protect"}, {"title": "Invest"}, {"title": "Exit"}, {"title": "Fix"}]
ROUTES = [("Dubai", 14, 24), ("Riyadh", 17, 27), ("Paris", 4, 21), ("Milan", 3, 8), ("Nairobi", 16, 6)]
AXES = {"x_axis": {"label": "Demand growth", "low": "0%", "high": "20%"},
        "y_axis": {"label": "Operating margin", "low": "0%", "high": "30%"}}


def test_points_with_values_are_plotted_where_their_values_are(tmp_path):
    part = dict(type="matrix2x2", heading="Routes by growth and margin", quadrants=QUADS, **AXES,
                points=[{"label": n, "x": x, "y": y} for n, x, y in ROUTES])
    _, sl = _draw(tmp_path, _grid("Two routes earn high margin on growing demand", part))
    text = _text(sl)
    assert [n for n, _x, _y in ROUTES if n not in text] == [], "points given with values are not on the slide"
    at = {n: (sh.left + sh.width / 2, sh.top + sh.height / 2) for n, _x, _y in ROUTES
          for sh in _named(sl, "ov_MxPoint") if n in _alt(sh)}
    assert set(at) == {n for n, _x, _y in ROUTES}
    assert sorted(at, key=lambda n: at[n][0]) == [n for n, x, _y in sorted(ROUTES, key=lambda r: r[1])]
    assert sorted(at, key=lambda n: -at[n][1]) == [n for n, _x, y in sorted(ROUTES, key=lambda r: r[2])]
    invest = next(sh for sh in _named(sl, "ov_Quadrant1_2"))
    assert at["Dubai"][0] >= invest.left and at["Dubai"][1] <= invest.top + invest.height


def test_items_with_values_in_the_quadrants_are_plotted_too(tmp_path):
    part = {"type": "matrix2x2", "heading": "Features by value and effort", "x_axis": "Effort", "y_axis": "Value",
            "quadrants": [{"title": "Do now", "items": [{"label": "Saved searches", "x": 0.2, "y": 0.9},
                                                        {"label": "Dark mode", "x": 0.4, "y": 0.6}]},
                          {"title": "Plan", "items": [{"label": "Offline mode", "x": 0.8, "y": 0.85}]},
                          {"title": "Later", "items": [{"label": "New icons", "x": 0.3, "y": 0.2}]},
                          {"title": "Drop", "items": [{"label": "Watch app", "x": 0.9, "y": 0.15}]}]}
    _, sl = _draw(tmp_path, _grid("Two features give the most value for the least work", part))
    assert len(_named(sl, "ov_MxPoint")) == 5


@pytest.mark.parametrize("kind", ["matrix2x2", "risk_matrix"])
def test_the_ends_of_an_axis_carry_the_words_given_for_them(tmp_path, kind):
    axes = {"x_axis": {"label": "Ease of delivery", "low": "Hard", "high": "Easy"},
            "y_axis": {"label": "Margin", "low": "Thin", "high": "Rich"}}
    body = {"quadrants": [dict(q, items=["One"]) for q in QUADS]} if kind == "matrix2x2" else {
        "items": [{"label": "Item", "x": 1, "y": 1}, {"label": "Other", "x": 3, "y": 3}, {"label": "Third", "x": 2, "y": 2}]}
    _, sl = _draw(tmp_path, _grid("Easy moves with a rich margin come first", dict(type=kind, heading="Moves", **axes, **body)))
    shown = {sh.text_frame.text for sh in sl.shapes if sh.has_text_frame}
    assert {"Hard", "Easy", "Thin", "Rich"} <= shown, "the axis says Low and High instead of the words given"


def test_a_2x2_is_not_stretched_into_four_strips(tmp_path):
    part = {"type": "matrix2x2", "heading": "Levers by effort and savings", "x_axis": "Effort", "y_axis": "Savings",
            "quadrants": [{"title": "Quick wins", "items": ["Marketing $6.2M", "Procurement $5.5M"]},
                          {"title": "Core programme", "items": ["Store labour $14.0M", "Logistics $9.5M"]},
                          {"title": "Fill-ins", "items": ["Real estate $2.5M"]},
                          {"title": "Long projects", "items": ["IT $5.3M"]}]}
    text = {"type": "text", "heading": "What drives each lever", "lead": "Each lever rests on a measured waste",
            "bullets": ["9% of store hours are idle", "38% of trucks leave under 70% full"]}
    _, sl = _draw(tmp_path, _grid("Quick wins fund the harder levers", part, text, layout="halves", look="editorial"))
    q = _named(sl, "ov_Quadrant1_1")[0]
    assert q.width / q.height <= 2.5, f"a quadrant is {q.width / 914400:.1f} x {q.height / 914400:.1f} in"


SWOT = [("Strengths", ["Known name in three districts", "62% of customers return each month"]),
        ("Weaknesses", ["One oven limits output"]), ("Opportunities", ["Office catering grows 11% a year"]),
        ("Threats", ["Rent review in June 2027"])]


def test_the_four_boxes_can_be_seen_and_their_words_are_not_tiny(tmp_path):
    part = {"type": "matrix2x2", "quadrants": [{"title": t, "items": i} for t, i in SWOT]}
    _, sl = _draw(tmp_path, _grid("The bakery should win office catering before rents rise", part))
    quads = _named(sl, "ov_Quadrant")
    assert len(quads) == 4 and all(_seen(sh) for sh in quads), "white boxes without an outline on a white page"
    small = {r.font.size.pt for sh in quads for p in sh.text_frame.paragraphs for r in p.runs if r.font.size}
    assert min(small) >= 14, f"{min(small)} pt in a box {quads[0].height / 914400:.1f} in tall with three lines"


# ------------------------------------------------------------------ pages the writer names that the library lacks

def test_a_swot_page_shows_its_words(tmp_path):
    s = dict({"archetype": "swot", "id": "s1", "node": "n1", "title": "The bakery can win office catering",
              "source": {"text": "Owner interviews"}}, **{t.lower(): i for t, i in SWOT})
    r, sl = _draw(tmp_path, s)
    text = _text(sl)
    assert [w for t, i in SWOT for w in [t, *i] if w not in text] == [], "the page is empty"
    assert r["errors"] == []


STEPS = [("Farming", "12%", "Two harvests a year"), ("Milling", "6%", "Washed at co-operatives"),
         ("Shipping", "9%", "Forty days at sea"), ("Roasting", "41%", "Blend, roast and brand"),
         ("Retail", "32%", "Shops and online")]


@pytest.mark.parametrize("kind", ["value_chain", "chevrons"])
def test_a_value_chain_shows_every_step_with_its_figure(tmp_path, kind):
    steps = [{"title": t, "value": v, "text": x} for t, v, x in STEPS]
    if kind == "value_chain":
        s = {"archetype": "value_chain", "id": "s1", "node": "n1", "title": "Roasting keeps most of the coffee price",
             "subtitle": "Share of the retail price", "steps": steps, "highlight": 3, "source": {"text": "Trade data"}}
    else:
        s = _grid("Roasting keeps most of the coffee price",
                  {"type": "chevrons", "heading": "Share of the retail price", "phases": steps, "highlight": 3})
    r, sl = _draw(tmp_path, s)
    text = _text(sl)
    assert [w for st in STEPS for w in st if w not in text] == []
    assert r["errors"] == []


# ------------------------------------------------------------------ risk maps

def _risks(items, **k):
    return dict({"archetype": "risk_matrix", "id": "s1", "node": "n1", "title": "Two risks lead the register",
                 "subtitle": "Risks by likelihood and impact", "items": items, "source": {"text": "Risk register"}}, **k)


def _where(sl, label):
    return next((sh for sh in sl.shapes if (sh.has_text_frame and label in sh.text_frame.text or label in _alt(sh))
                 and not sh.is_placeholder), None)


@pytest.mark.parametrize("kx,ky", [("x", "y"), ("likelihood", "impact")])
def test_risks_scored_1_to_5_are_drawn_on_a_map(tmp_path, kx, ky):
    given = [("Cyber attack", 4, 5), ("Skills loss", 5, 4), ("Drought", 3, 5), ("Supplier failure", 2, 3), ("Fraud", 1, 4)]
    s = _risks([{"label": n, kx: x, ky: y} for n, x, y in given])
    assert R.schema_errors(s) == []
    r, sl = _draw(tmp_path, s)
    assert r["errors"] == [] and _named(sl, "ov_M3Cell")
    a, b = _where(sl, "Cyber attack"), _where(sl, "Supplier failure")
    assert a.left > b.left and a.top < b.top


CROWD = ["Storm closes the pass for more than three days", "Altitude sickness", "Porter strike before the second camp",
         "Fuel runs short", "Radio failure"]


def test_a_crowded_corner_of_a_risk_map_keeps_every_risk_at_one_size(tmp_path):
    items = [{"label": n, "x": 3, "y": 3} for n in CROWD] + [{"label": "Visa delay", "x": 2, "y": 1},
                                                             {"label": "Tent damage", "x": 2, "y": 2}]
    r, sl = _draw(tmp_path, _risks(items, takeaway={"text": "Carry six spare days and a second radio"}))
    text = _text(sl)
    assert [n for n in CROWD if n not in text] == [], f"a top risk is cut from the map: {r['errors']}"
    frames = [sh.text_frame for sh in _named(sl, "ov_M3Cell")]      # the names stand in the cells, or in the register
    frames += [row.cells[1].text_frame for sh in sl.shapes if sh.has_table for row in list(sh.table.rows)[1:]]
    sizes = {run.font.size.pt for tf in frames for p in tf.paragraphs for run in p.runs if run.font.size}
    assert len(sizes) == 1 and min(sizes) >= 12, f"the labels of one map are set in {sorted(sizes)} pt"


def test_the_shading_of_a_risk_map_has_a_key(tmp_path):
    _, sl = _draw(tmp_path, _risks([{"label": "Hiring slips", "x": 3, "y": 3}, {"label": "Licence late", "x": 2, "y": 3},
                                    {"label": "Tax change", "x": 1, "y": 1}]))
    assert _named(sl, "ov_M3Key"), "three shades and nothing that says what they mean"


def test_the_numbers_of_the_risks_are_set_one_way(tmp_path):
    _, sl = _draw(tmp_path, _risks([{"label": "Hiring slips", "x": 3, "y": 3}, {"label": "Supply gap", "x": 1, "y": 3},
                                    {"label": "Tax change", "x": 1, "y": 1}]))
    firsts = [sh.text_frame.paragraphs[0].runs[0] for sh in _named(sl, "ov_M3Cell") if sh.text_frame.text.strip()]
    assert len(firsts) == 3 and len({bool(run.font.bold) for run in firsts}) == 1


def test_a_risks_owner_and_mitigation_are_not_dropped_in_silence(tmp_path):
    r, sl = _draw(tmp_path, _risks([
        {"label": "Hiring slips", "x": 3, "y": 3, "mitigation": "Sign an agency contract", "owner": "HR lead"},
        {"label": "Licence late", "x": 2, "y": 3, "mitigation": "File in January", "owner": "Legal lead"},
        {"label": "Tax change", "x": 1, "y": 1, "mitigation": "Watch the budget", "owner": "Finance lead"}]))
    assert [w for w in ("Sign an agency contract", "File in January", "HR lead", "Legal lead") if w not in _text(sl)] == []


def _risks_after_a_scored_page(tmp_path):
    """The risks of a reference deck, after its page of scored options: the renderer sets them as columns today
    (render.plan_forms), and rows with the two lenses as column heads would do as well."""
    pages = json.loads((BRIEFS / "01_market_entry" / "slides.json").read_text())
    k = next(k for k, s in enumerate(pages) if s["archetype"] == "challenge_matrix")
    return _draw(tmp_path, *pages[k - 1:k + 1])[1]


def test_exposure_and_mitigation_stand_over_their_own_details(tmp_path):
    ps = [p for sh in _risks_after_a_scored_page(tmp_path).shapes if sh.has_text_frame for p in sh.text_frame.paragraphs]
    lens = [p for p in ps if p.text.startswith(("Exposure", "Mitigation"))]
    details = [p for p in ps if p.text.startswith(("15% tariff", "They will defend", "Aim at shoppers"))]
    assert len(lens) >= 2 and len(details) == 3

    def level(p):
        ppr = p._p.pPr
        bullet = ppr is not None and ppr.find(f"{A}buChar") is not None
        return bullet, p.level, int((ppr.get("marL") if ppr is not None else None) or 0)
    assert not {level(p) for p in lens} & {level(p) for p in details}, "a lens is a bullet beside its own details"


def test_no_line_cuts_the_icon_of_a_risk_off_from_its_heading(tmp_path):
    sl = _risks_after_a_scored_page(tmp_path)
    icon = min(_named(sl, "ov_Icon"), key=lambda sh: (sh.left, sh.top))
    head = next(sh for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.startswith("Tariff"))
    lines = [sh for sh in sl.shapes if sh.height <= 12700 and sh.width > 914400 and sh.left <= icon.left]
    assert not any(icon.top + icon.height <= r.top <= head.top for r in lines)


# ------------------------------------------------------------------ driver trees and org charts

def test_the_link_leaves_a_tree_box_at_its_middle(tmp_path):
    """One branch with children and one without: the box of the root and the start of its link were placed two ways."""
    s = {"archetype": "issue_tree", "id": "s1", "node": "n1", "title": "Visits explain most of the fall in sales",
         "subtitle": "Change in sales, 2025 against 2024", "root": {"label": "Sales", "value": "-9%"},
         "branches": [{"label": "Visits", "value": "-7%", "children": [{"label": "New", "value": "-5%"},
                                                                       {"label": "Returning", "value": "-2%"}]},
                      {"label": "Spend per visit", "value": "-2%"}], "source": {"text": "Till data"}}
    _, sl = _draw(tmp_path, s)
    root = next(sh for sh in _named(sl, "ov_ITNode") if sh.text_frame.text.startswith("Sales"))
    stub = min(_named(sl, "ov_ITStub"), key=lambda sh: sh.left)
    assert abs(stub.top - (root.top + root.height / 2)) <= 0.03 * 914400


def test_the_boxes_of_a_team_end_inside_their_column(tmp_path):
    s = {"archetype": "org_chart", "id": "s1", "node": "n1", "title": "Three directors report to the chief executive",
         "subtitle": "Structure from January 2027", "root": {"label": "Mona Adel", "role": "Chief executive"},
         "children": [{"label": "Karim Said", "role": "Operations", "children": ["Plants", "Transport"]},
                      {"label": "Laila Fouad", "role": "Finance", "children": ["Accounts"]},
                      {"label": "Omar Zaki", "role": "People", "children": ["Training", "Hiring"]}],
         "source": {"text": "HR plan"}}
    _, sl = _draw(tmp_path, s)
    cols, subs = _named(sl, "ov_OCColumn"), _named(sl, "ov_OCSub")
    assert cols and subs
    assert max(sh.top + sh.height for sh in subs) <= min(sh.top + sh.height for sh in cols)


# ------------------------------------------------------------------ Arabic

def test_an_arabic_page_has_no_english_words_from_the_engine(tmp_path):
    hv = _harvey([{"label": "شراكة محلية", "scores": [3, 4, 3]}, {"label": "امتياز تجاري", "scores": [4, 0, 2]}],
                 ["التكلفة", "السرعة", "العائد"], heading="الخيارات مقابل المعايير")
    mx = {"type": "matrix2x2", "heading": "المشاريع حسب الأثر والجهد", "x_axis": "الجهد", "y_axis": "الأثر",
          "quadrants": [{"title": "ابدأ الآن", "items": ["الفوترة"]}, {"title": "خطط له", "items": ["المخزون"]},
                        {"title": "لاحقا", "items": ["الموقع"]}, {"title": "تجنب", "items": ["التطبيق"]}]}
    for part in (hv, mx):
        s = _grid("الشراكة المحلية هي أفضل خيار للتوسع", part)
        s["source"] = {"text": "فريق الاستراتيجية"}
        _, sl = _draw(tmp_path, s)
        assert re.findall(r"[A-Za-z]{3,}", _text(sl)) == []


def test_the_upright_axis_of_an_arabic_2x2_still_points_up(tmp_path):
    part = {"type": "matrix2x2", "heading": "المشاريع", "x_axis": "الجهد", "y_axis": "الأثر",
            "quadrants": [{"title": t, "items": ["بند"]} for t in ("ابدأ الآن", "خطط له", "لاحقا", "تجنب")]}
    _, sl = _draw(tmp_path, _grid("مشروعان سريعان يمولان بقية البرنامج", part))
    head = _named(sl, "ov_Head_ov_MxYAxis")[0]
    xf = head._element.find(f".//{A}xfrm")
    # a chevron points right; turned by 270 degrees it points up, and flipped before the turn it points down
    turn = (int(xf.get("rot") or 0) // 60000 + (180 if xf.get("flipH") == "1" else 0)) % 360
    assert turn == 270, "the arrow head points down while High is at the top"


# ------------------------------------------------------------------ which option the title names

ABC = ["Option A: build in Suez", "Option B: lease in Sokhna", "Option C: buy in Damietta"]


@pytest.mark.parametrize("title,labels,row", [
    ("Option B balances cost and speed better than A or C", ABC, 1),
    ("Options A and C could both work", ABC, None),
    ("Leasing in Sokhna is the best option", ABC, 1),
    ("The hybrid model scores highest", ["Keep regional units", "Functional model", "Hybrid"], 2),
    ("Vendor B is the best fit", ["Vendor A", "Vendor B"], 1),
    ("Discount control is the weakest capability today", ["Price setting", "Discount control"], None),
    ("Riverside should be rejected", ["Riverside", "Station road"], None),
    ("The three options were scored on five criteria", ABC, None),
    ("الشراكة المحلية هي أفضل خيار للتوسع", ["شراكة محلية", "امتياز تجاري"], 0)])
def test_a_row_is_marked_only_when_the_title_names_it_as_the_pick(title, labels, row):
    from engines.forge.judgement import named_row
    assert named_row(title, labels) == row


def test_no_weighted_score_is_made_up_for_a_row_with_a_gap(tmp_path):
    part = _harvey([{"label": "Lease", "scores": [4, None, 2]}, {"label": "Buy", "scores": [2, 3, 4]}],
                   ["Cost", "Speed", "Risk"], weights=[50, 30, 20])
    _, sl = _draw(tmp_path, _grid("Two ways to house the team compare on three criteria", part))
    assert [sh.text_frame.text for sh in _named(sl, "ov_HvTotal")] == ["–", "2.7"]


def test_an_exhibit_named_as_the_page_is_drawn_and_no_page_comes_out_empty(tmp_path):
    base = {"id": "s1", "node": "n1", "source": {"text": "Team"}}
    s = dict(base, archetype="harvey", title="Leasing is the better way to house the team", criteria=["Cost", "Speed"],
             rows=[{"label": "Lease", "scores": [4, 3]}, {"label": "Buy", "scores": [1, 2]}])
    r, sl = _draw(tmp_path, s)
    assert r["errors"] == [] and _named(sl, "ov_HvCell")
    odd = dict(base, archetype="fishbone_wheel", title="Three causes explain the delay",
               items=[{"text": "Late drawings"}, {"text": "Two crane failures"}])
    _, sl = _draw(tmp_path, odd)
    assert "Late drawings" in _text(sl) and "Two crane failures" in _text(sl)


def test_a_full_score_on_a_scale_of_shares_reads_100_percent(tmp_path):
    from engines.forge.strict import _harvey_table
    part = _harvey([{"label": "Lease", "scores": [1, 0.85]}, {"label": "Buy", "scores": [0.5, 0]}], ["Cost", "Speed"], weights=[50, 50])
    _, sl = _draw(tmp_path, _grid("Two ways to house the team compare on two criteria", part))
    said = _text(sl)
    assert "100%" in said and "85%" in said and "1%" not in said.split()
    assert [r[1:] for r in _harvey_table(part)["rows"]] == [["\u25cf" * 4 + "  100%", "\u25cf" * 3 + "\u25cb  85%", "93%"],
                                                            ["\u25cf" * 2 + "\u25cb" * 2 + "  50%", "\u25cb" * 4 + "  0%", "25%"]]


@pytest.mark.parametrize("answer,beside", [("Sign the agency contract", True), ("Sign an agency contract for sixteen nurses before March", False)])
def test_a_register_with_owners_and_responses_keeps_every_risk(tmp_path, answer, beside):
    """Long responses go to the notes when the page is full: a risk is never left out to make room for them."""
    items = [{"label": f"Risk number {k} of the clinic", "x": 1 + k % 3, "y": 3 - k % 2, "owner": "Project manager",
              "mitigation": answer} for k in range(8)]
    more = {"takeaway": {"text": "Hiring and the licence decide the date"}, "bullets": ["24 of 40 posts are filled", "The review takes 90 days"]}
    _, sl = _draw(tmp_path, _risks(items, **more))
    rows = [[c.text_frame.text for c in r.cells] for sh in sl.shapes if sh.has_table for r in list(sh.table.rows)[1:]]
    assert [r[1] for r in rows] == [it["label"] for it in items]
    assert all(r[2:] == ([answer, "Project manager"] if beside else ["Project manager"]) for r in rows)
    assert beside or sl.notes_slide.notes_text_frame.text.count(answer) == 8
    assert "24 of 40 posts are filled" in _text(sl)


def test_an_icon_of_a_risk_row_stands_level_with_its_label(tmp_path):
    rows = [{"icon": ic, "label": lb, "cells": [{"lead": "Two of five years were late", "bullets": ["The review takes 90 days"]},
                                                {"lead": "File the papers early", "bullets": ["The clerk meets monthly"]}]}
            for ic, lb in (("time", "Licence late"), ("people", "Nurses leave"), ("money", "Costs rise"))]
    _, sl = _draw(tmp_path, {"id": "s1", "node": "n1", "archetype": "challenge_matrix", "title": "Three risks need an owner before opening",
                             "columns": ["Risk", "Exposure", "Mitigation"], "rows": rows, "source": {"text": "Register"}})
    icons = [sh for sh in sl.shapes if sh.name.startswith("ov_Icon_")]
    labels = [sh for sh in sl.shapes if sh.name.startswith("Label")]
    assert len(icons) == len(labels) == 3
    mid = lambda sh: (sh.top + sh.height / 2) / 914400  # noqa: E731
    assert max(abs(a - b) for a, b in zip(sorted(map(mid, icons)), sorted(map(mid, labels)))) <= 0.04
