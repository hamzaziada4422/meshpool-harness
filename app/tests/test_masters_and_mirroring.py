"""Decks on client masters of odd shapes, and Arabic decks: an Arabic page is mirrored whole (tables, charts and what is drawn
over them, the client's own artwork respected), and a template of any page size or title box keeps its page and its words.

No LibreOffice and no model: the slide JSON is fixed and the saved file is read."""
from __future__ import annotations

import copy
import sys
import zipfile
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.oxml.ns import qn

from engines.forge import brand as B
from engines.forge import client_frame as CF
from engines.forge import render as R
from engines.forge.common import is_rtl

KIT = Path(__file__).resolve().parents[2] / "testkit"
sys.path[:0] = [str(KIT), str(KIT / "masters")]
import make_client_templates as MT  # noqa: E402

EMU = 914400.0
W16 = MT.W16


def _t(s):
    return {"text": s}


COLUMN = {"archetype": "column_trend", "title": "نمت الإيرادات 41% خلال أربع سنوات", "subtitle": "الإيرادات، مليون ريال، 2021-2025",
          "chart": {"kind": "column", "categories": ["2021", "2022", "2023", "2024", "2025"],
                    "series": [{"name": "الإيرادات", "values": [452, 498, 541, 590, 640]}], "unit": "مليون ريال", "decimals": 0,
                    "highlight_categories": ["2025"]},
          "takeaway": _t("زادت الإيرادات 188 مليون ريال في أربع سنوات"), "bullets": [_t("الرعاية المنزلية تمثل 28% من الإيرادات")],
          "source": _t("التقارير السنوية 2021-2025")}
BAR = {"archetype": "bar_takeaway", "title": "الرياض وجدة تمثلان أكثر من نصف الطلب", "subtitle": "عدد المرضى بالآلاف، 2025",
       "chart": {"kind": "bar", "categories": ["الرياض", "جدة", "الدمام", "مكة المكرمة"],
                 "series": [{"name": "المرضى", "values": [86, 64, 41, 33]}], "unit": "ألف", "decimals": 0, "highlight_categories": ["الرياض"]},
       "takeaway": _t("مدينتان تخدمان 150 ألف مريض"), "bullets": [_t("الدمام هي الثالثة")], "source": _t("وزارة الصحة 2025")}
LINE = {"archetype": "line_trend", "title": "انخفضت حصتنا السوقية منذ بداية 2025", "subtitle": "الحصة السوقية، %",
        "chart": {"kind": "line", "categories": ["ر1 2025", "ر2 2025", "ر3 2025", "ر4 2025"],
                  "series": [{"name": "حصتنا", "values": [34.0, 33.6, 32.9, 32.1]}, {"name": "أقرب منافس", "values": [18.0, 18.9, 20.1, 21.4]}],
                  "unit": "%", "decimals": 1},
        "takeaway": _t("يقترب المنافس الأول كل ربع"), "bullets": [_t("معظم الخسارة من العقود المنتهية")], "source": _t("متتبع السوق")}
BRIDGE = {"archetype": "waterfall_bridge", "title": "الرعاية المنزلية تقدم أكبر جزء من نمو الإيرادات", "subtitle": "جسر الإيرادات، مليون ريال",
          "chart": {"kind": "waterfall", "categories": ["إيرادات 2025", "المستشفيات", "الرعاية المنزلية", "إيرادات 2028"],
                    "series": [{"name": "الإيرادات", "values": [640, 48, 148, 836]}], "unit": "مليون ريال", "decimals": 0},
          "takeaway": _t("الرعاية المنزلية تضيف 148 مليون ريال"), "bullets": [_t("المستشفيات تضيف 48 مليون ريال")], "source": _t("نموذج النمو")}
STACK = {"archetype": "stacked_composition", "title": "الخدمات الرقمية ترتفع إلى خُمس الإيرادات", "subtitle": "الإيرادات حسب القطاع، مليون ريال",
         "chart": {"kind": "stacked_column", "categories": ["2026", "2027", "2028", "2029"], "unit": "مليون ريال", "decimals": 0,
                   "series": [{"name": "المستشفيات", "values": [420, 440, 455, 470]}, {"name": "الرعاية المنزلية", "values": [180, 230, 280, 330]},
                              {"name": "الخدمات الرقمية", "values": [60, 110, 155, 200]}]},
         "takeaway": _t("ينمو الإجمالي من 660 إلى 1,000 مليون ريال"), "bullets": [_t("الخدمات الرقمية تضيف 140 مليون ريال")], "source": _t("الخطة المالية")}
TABLE = {"archetype": "table_focus", "title": "الرياض تجمع أسرع نمو وأعلى هامش", "subtitle": "مقارنة المدن، 2025",
         "table": {"columns": ["المدينة", "الإيرادات", "الحالة", "الهامش (%)"], "size": 12, "highlight_rows": [0],
                   "rows": [["الرياض", "240", "جاهز", "19.5"], ["جدة", "180", "جاهز", "13.8"], ["الدمام", "110", "قيد الدراسة", "12.1"]]},
         "takeaway": _t("الرياض أولا في المقياسين"), "bullets": [_t("الدمام الأخيرة")], "source": _t("الحسابات الإدارية 2025")}
RISKS = {"archetype": "risk_matrix", "title": "نقص الممرضين هو الخطر الوحيد المرتفع في البعدين", "x_axis": "الاحتمال", "y_axis": "الأثر",
         "items": [{"label": "نقص الممرضين", "x": 3, "y": 3}, {"label": "تأخر التراخيص", "x": 2, "y": 3}, {"label": "عطل المنصة", "x": 1, "y": 2}],
         "takeaway": _t("خطران في صف الأثر المرتفع"), "bullets": [_t("تأخر التراخيص يؤجل مركز الرياض")], "source": _t("سجل المخاطر")}
STEPS = {"archetype": "closing", "title": "نطلب من المجلس اعتماد المرحلة الأولى اليوم", "steps": [
    {"action": "اعتماد الاستثمار", "detail": "85 مليون ريال على مرحلتين.", "owner": "الرئيس التنفيذي", "timing": "يناير 2027"},
    {"action": "تقديم ملف التراخيص", "detail": "للمدينتين معا.", "owner": "القانونية", "timing": "فبراير 2027"},
    {"action": "بدء التوظيف", "detail": "أول 60 ممرضا.", "owner": "الموارد البشرية", "timing": "مارس 2027"}]}
ENGLISH = {"archetype": "table_focus", "title": "The north quay costs more but opens a year earlier than the other two sites",
           "subtitle": "Site comparison", "table": {"columns": ["Site", "Cost ($M)", "Permit", "Opens"], "size": 12,
           "rows": [["North quay", "84", "Granted", "2028"], ["Basin 4", "71", "Filed", "2029"], ["Outer mole", "96", "Not started", "2030"]]},
           "takeaway": _t("Only the north quay has a permit"), "bullets": [_t("Basin 4 is too shallow for large ships")], "source": _t("Harbour study, 2026")}
COVER = {"archetype": "cover", "title": "Port of Aldmoor: a new cold-storage terminal", "subtitle": "Investment paper", "date": "December 2026"}


def _odd(**k):
    return dict(copy.deepcopy(MT.SPECS["northwind"]), **k)


ODD = {     # pages a client really sends: a title box that shares its row, 16:10 and A4 pages, a Keynote export (1920 x 1080 pt), Google Slides
    "narrow_title": _odd(title=(0.6, 0.4, 5.2, 1.3), body=(0.6, 1.95, 12.13, 4.6)),
    "a4": _odd(size=(11.69, 8.27), title=(0.6, 0.4, 8.4, 0.95), body=(0.6, 1.6, 10.49, 5.6), art=[("rect", 0, 7.85, 11.69, 0.42, "dk2")],
               logo=(9.7, 0.42, 1.38, 0.5), ftr=(0.6, 7.9, 7.0, 0.32), num=(10.0, 7.9, 1.03, 0.32)),
    "keynote": _odd(size=(26.667, 15.0), title=(1.2, 0.8, 20.6, 1.9), body=(1.2, 3.2, 24.26, 10.0), title_pt=52,
                    art=[("rect", 0, 14.16, 26.667, 0.84, "dk2")], logo=(22.7, 0.84, 2.76, 1.0), ftr=(1.2, 14.26, 16.0, 0.64), num=(23.4, 14.26, 2.06, 0.64)),
    "google_slides": _odd(size=(10.0, 5.625), title=(0.45, 0.3, 7.7, 0.7), body=(0.45, 1.2, 9.1, 3.75), title_pt=20,
                          art=[("rect", 0, 5.31, 10.0, 0.315, "dk2")], logo=(8.5, 0.31, 1.03, 0.37), ftr=(0.45, 5.35, 6.0, 0.24), num=(8.8, 5.35, 0.75, 0.24)),
}


@pytest.fixture(scope="module")
def on(tmp_path_factory):
    """on(template or None, slides): the deck as saved, and what the template was read as."""
    d, seen = tmp_path_factory.mktemp("odd"), {}
    MT.SPECS.update(ODD)
    MT.FILES.update({k: f"{k}.pptx" for k in ODD})

    def get(name, *slides):
        key = (name, repr(slides))
        if key not in seen:
            out, prof = d / f"{len(seen)}.pptx", {}
            if name:
                t = MT.make(name, d)
                prof = B.learn([str(t)], folder=str(d / f"look{len(seen)}"))
            res = R.render([copy.deepcopy(s) for s in slides], str(out), fix_labels=False, **(B.render_kwargs(prof) if name else {}))
            assert not res["errors"], res["errors"]
            seen[key] = (Presentation(str(out)), prof, out)
        return seen[key]
    yield get
    for k in ODD:
        MT.SPECS.pop(k)
        MT.FILES.pop(k)


def _chart(sl):
    return next(sh for sh in sl.shapes if sh.has_chart)


def _turned(chart, axis: str) -> bool:
    ax = chart._chartSpace.find(f".//{qn('c:' + axis)}")
    o = ax.find(f"{qn('c:scaling')}/{qn('c:orientation')}")
    return o is not None and o.get("val") == "maxMin"


def _box(sh):
    return sh.left / EMU, sh.top / EMU, (sh.left + sh.width) / EMU, (sh.top + sh.height) / EMU


# ------------------------------------------------------------------------------------------- Arabic pages, mirrored whole
def test_an_arabic_table_has_its_first_column_on_the_right(on):
    sl = on(None, TABLE)[0].slides[0]
    tbl = next(sh for sh in sl.shapes if sh.has_table)._element.find(f".//{qn('a:tblPr')}")
    assert tbl.get("rtl") == "1"


@pytest.mark.parametrize("slide", [COLUMN, LINE, BRIDGE], ids=["columns", "lines", "bridge"])
def test_an_arabic_chart_over_time_starts_on_the_right(on, slide):
    ch = _chart(on(None, slide)[0].slides[0]).chart
    assert _turned(ch, "catAx")


def test_arabic_bars_grow_from_the_right_beside_their_names(on):
    ch = _chart(on(None, BAR)[0].slides[0]).chart
    assert _turned(ch, "valAx")


def _drawn(sl, start: str) -> list:
    return [sh for sh in sl.shapes if (sh.name or "").startswith(start)]


def test_the_growth_arrow_ends_at_the_last_year(on):
    """What is drawn over a chart is turned round with the page: when the chart is not, the arrow runs back in time."""
    sl = on(None, COLUMN)[0].slides[0]
    ch, head = _chart(sl), _drawn(sl, "ov_Head_Cagr")
    if not head:
        pytest.skip("no growth arrow on this chart")
    ends_left = _box(head[0])[0] < (_box(ch)[0] + _box(ch)[2]) / 2
    assert ends_left == _turned(ch.chart, "catAx")


def test_the_lines_of_a_bridge_join_the_bars_they_belong_to(on):
    """The running total rises from the first bar to the last, so the highest line is next to the last bar, wherever that is."""
    sl = on(None, BRIDGE)[0].slides[0]
    lines = sorted(_drawn(sl, "ov_BridgeLine"), key=lambda s: s.top)
    assert len(lines) == 3
    assert (lines[0].left < lines[-1].left) == _turned(_chart(sl).chart, "catAx")


def test_the_total_over_a_stack_is_that_stacks_total(on):
    """660, 780, 890 and 1,000 rise from 2026 to 2029: the first total stands over the first column, wherever that is."""
    sl = on(None, STACK)[0].slides[0]
    totals = {sh.text_frame.text: sh.left for sh in _drawn(sl, "ov_StackTotal")}
    assert set(totals) == {"660", "780", "890", "1,000"}
    assert (totals["660"] > totals["1,000"]) == _turned(_chart(sl).chart, "catAx")


def _words(sh):
    """The room a shape leaves for its words: its box less its own left and right margins."""
    tf, (x0, y0, x1, y1) = sh.text_frame, _box(sh)
    return x0 + tf.margin_left / EMU, y0, x1 - tf.margin_right / EMU, y1


def _over(a, b) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > 0.05 and min(a[3], b[3]) - max(a[1], b[1]) > 0.05


def test_the_number_of_a_point_stands_beside_its_words(on):
    """The card keeps a wide margin for its number; turned round, the number moved to the right and the margin stayed left."""
    sl = on(None, dict(COLUMN, bullets=[*COLUMN["bullets"], _t("المستشفيات ما زالت أكبر قناة")]))[0].slides[0]
    cards, badges = _drawn(sl, "ov_PointCard"), _drawn(sl, "ov_PointBadge")
    assert cards and badges
    assert [(c.name, b.name) for c in cards for b in badges if _over(_words(c), _box(b))] == []


def test_what_a_step_involves_stays_clear_of_who_does_it(on):
    """On a dark master the closing page is a row of blocks; the middle words keep a margin for the owner's column."""
    sl = on("obsidian", COVER, STEPS)[0].slides[1]
    detail, when = _drawn(sl, "Detail"), _drawn(sl, "When")
    assert len(detail) == len(when) == 3
    assert [(d.name, w.name) for d in detail for w in when if _over(_words(d), _words(w))] == []


def _said(prs) -> list:
    return [sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame]


def test_the_growth_label_on_an_arabic_page_is_arabic(on):
    assert [t for t in _said(on(None, COLUMN)[0]) if "CAGR" in t] == []


@pytest.mark.parametrize("slide", [RISKS, STEPS], ids=["risk map", "next steps"])
def test_the_headings_the_engine_adds_to_an_arabic_page_are_arabic(on, slide):
    """Nothing in the slide's own words is English, so every English word on the page is the engine's."""
    import re
    assert [t for t in _said(on(None, slide)[0]) if re.search("[A-Za-z]{2}", t)] == []


def test_the_closing_page_added_to_an_arabic_deck_is_arabic(on, tmp_path):
    import shutil

    from engines.forge import template_ends as TE
    out = tmp_path / "deck.pptx"
    shutil.copy(on("corvo", TABLE)[2], out)
    done = TE.apply(str(out), str(MT.make("corvo", tmp_path)), TABLE["title"])
    assert done["closing"]
    last = list(Presentation(str(out)).slides)[-1]
    words = [sh.text_frame.text for sh in last.shapes if sh.has_text_frame and sh.text_frame.text.strip()]
    assert words and [t for t in words if not is_rtl(t)] == []


def test_an_arrow_in_the_words_of_an_arabic_page_points_the_way_the_axis_runs(on):
    """The likelihood axis of a mirrored risk map runs to the left; its name still said it runs to the right."""
    assert [t for t in _said(on(None, RISKS)[0]) if "\u2192" in t] == []


def test_a_unit_added_to_an_arabic_heading_follows_an_arabic_comma(on):
    said = _said(on(None, BAR)[0])
    assert [t for t in said if is_rtl(t) and "," in t.replace(",000", "")] == []               # a comma between Arabic words is \u060c


def test_an_english_page_beside_an_arabic_one_is_not_turned(on):
    prs = on(None, TABLE, ENGLISH)[0]
    en = prs.slides[1]
    assert next(sh for sh in en.shapes if sh.has_table)._element.find(f".//{qn('a:tblPr')}").get("rtl") in (None, "0")
    assert not any((sh.name or "").startswith("rtl:mirrored") for sh in en.shapes)


# ------------------------------------------------------------------------------------------- Arabic on a client's master
@pytest.mark.parametrize("name", ["corvo", "northwind"])
def test_an_arabic_page_stays_clear_of_what_the_clients_master_draws(on, name):
    """The master's band, logo and corner shapes do not move when the page is turned round, so the content may not land on them."""
    prs = on(name, COVER, TABLE)[0]
    sl = prs.slides[1]
    assert is_rtl(sl.shapes.title.text_frame.text)
    art = [(nm, b) for nm, b in CF.artwork(prs, sl.slide_layout)]
    hit = []
    for sh in sl.shapes:
        if sh.is_placeholder and sh.placeholder_format.type in (13, 15, 16) or not sh.width or not sh.height:
            continue                                                        # footer and page number sit in the footer bar by design
        x0, y0, x1, y1 = _box(sh)
        hit += [(sh.name, nm) for nm, b in art if min(x1, b[2]) - max(x0, b[0]) > 0.05 and min(y1, b[3]) - max(y0, b[1]) > 0.05]
    assert hit == []


@pytest.mark.parametrize("name", ["corvo", "northwind", "halden"])
def test_the_title_footer_and_page_number_of_an_arabic_page_keep_their_height_on_the_page(on, name):
    """Only the side changes. The place is the layout's own, and writing `left` alone put the shape at the top of the page."""
    sl = on(name, COVER, TABLE)[0].slides[1]
    want = {p.placeholder_format.type: p for p in sl.slide_layout.placeholders}
    moved = [(str(sh.placeholder_format.type), round(sh.top / EMU, 2), round(want[sh.placeholder_format.type].top / EMU, 2)) for sh in sl.placeholders
             if sh.placeholder_format.type in want and abs(sh.top - want[sh.placeholder_format.type].top) > 0.3 * EMU]
    assert moved == []
    half = [sh.name for sh in sl.placeholders if (x := sh._element.spPr.find(qn("a:xfrm"))) is not None and x.find(qn("a:ext")) is None]
    assert half == []                                                       # a place without a size


# ------------------------------------------------------------------------------------------- templates of odd shapes
@pytest.mark.parametrize("name", list(ODD))
def test_a_template_of_an_odd_shape_is_kept_whole(on, name):
    prs, prof, _ = on(name, COVER, ENGLISH)
    assert prof.get("client_frame") and prof.get("template_mode") == "master", prof.get("notes")
    ratio = ODD[name]["size"][0] / ODD[name]["size"][1]
    assert abs(prs.slide_width / prs.slide_height - ratio) < 0.01


@pytest.mark.parametrize("name", list(ODD))
def test_a_title_fits_the_box_the_template_gives_it(on, name):
    from engines.forge.common import text_width_in
    sl = on(name, COVER, ENGLISH)[0].slides[1]
    t = sl.shapes.title
    pt = max([r.font.size.pt for p in t.text_frame.paragraphs for r in p.runs if r.font.size] or [CF.title_type(sl.slide_layout)[0]])
    words, lines, cur = t.text_frame.text.split(), 1, ""
    for w in words:
        if cur and text_width_in(f"{cur} {w}", pt, None) > t.width / EMU:
            lines, cur = lines + 1, w
        else:
            cur = f"{cur} {w}".strip()
    assert lines * pt * 1.0 / 72 <= t.height / EMU + 0.05, f"{lines} lines of {pt} pt in {t.height / EMU:.2f} in"


def _sizes(sh) -> list:
    boxes = [c.text_frame for row in sh.table.rows for c in row.cells] if sh.has_table else [sh.text_frame] if sh.has_text_frame else []
    return [r.font.size.pt for b in boxes for p in b.paragraphs for r in p.runs if r.font.size]


@pytest.mark.parametrize("name", list(ODD))
def test_the_words_are_as_large_on_a_large_page_as_on_a_usual_one(on, name):
    """16 pt on a page 15 in tall is read as 8 pt: type follows the page's height (7.5 in is the usual one)."""
    prs = on(name, COVER, ENGLISH)[0]
    page = prs.slide_height / EMU / 7.5
    body = [z / page for sh in prs.slides[1].shapes if not sh.is_placeholder and sh.name != "Source" for z in _sizes(sh)]
    assert body and min(body) >= 10.5, sorted(set(body))


@pytest.mark.parametrize("name", list(ODD))
def test_the_title_is_the_largest_text_of_the_page(on, name):
    sl = on(name, COVER, ENGLISH)[0].slides[1]
    title = min(_sizes(sl.shapes.title) or [CF.title_type(sl.slide_layout)[0]])
    rest = [z for sh in sl.shapes if not sh.is_placeholder for z in _sizes(sh)]
    assert title >= max(rest) + 2, (title, max(rest))


# ------------------------------------------------------------------------------------------- the file format
def test_the_test_masters_layouts_carry_no_attribute_the_format_does_not_have():
    """`show` belongs to a slide. On a layout PowerPoint offers to repair the file, so no client file can carry it."""
    import re
    bad = []
    for f in sorted((KIT / "masters").glob("hrc_master.pot*")) + [KIT / "masters" / "hrc_master.pptx"]:
        with zipfile.ZipFile(f) as z:
            bad += [f"{f.name}: {n}" for n in z.namelist() if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml", n)
                    and re.search(r"<p:sldLayout\b[^>]*\sshow=", z.read(n).decode("utf-8"))]
    assert bad == []
