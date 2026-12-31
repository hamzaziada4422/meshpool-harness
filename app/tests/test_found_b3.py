"""PR 6, B3: in an Arabic reply a sign stands before its number, in the page and in a mail it is pasted into (found.md p2, p7), and
the cells of a table keep one side (p4); a greeting in French, German, Spanish or Arabic does not name the chat (p9); a strings
file says each thing once (pr1 B2). The real app in Chromium with measured places, English and Arabic interface; no model call."""
import json
import re
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright  # noqa: E402

from meshpool_harness import chat_titles as CT  # noqa: E402
from meshpool_harness.ui import agent_api as A  # noqa: E402
from tests.test_ui_bugs018 import _fake_chat  # noqa: E402
from tests.test_ui_copy_reply_0052 import _copy, _paste  # noqa: E402
from tests.ui_rig import Rig  # noqa: E402

STRINGS = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui" / "strings"


@pytest.fixture(scope="module", params=["en", "ar"])
def pg(request, tmp_path_factory):
    """The app's window, in the English and in the Arabic interface."""
    r = Rig(tmp_path_factory.mktemp("b3" + request.param), {"MH_TEST_UI_LANG": request.param})
    try:
        with sync_playwright() as pw:
            p = r.page(pw, 1366, 768)
            assert p.evaluate("document.documentElement.lang") == request.param
            p.context.grant_permissions(["clipboard-read", "clipboard-write"])
            yield p
            assert not p.errors
    finally:
        r.close()


def reply(pg, text, step=0):
    """One finished answer, drawn by the app's own code, whole or in pieces of `step` letters; its HTML."""
    _fake_chat(pg)
    pg.evaluate("""([text, step]) => { S.cur.view = S.cur.view || {}; S.cur.ready = true; applyEv({type: 'user', text: 'go', i: 0});
        for (let i = 0; step && i < text.length; i += step) applyEv({type: 'text_delta', text: text.slice(i, i + step)});
        applyEv({type: 'assistant', text, i: 1, ...(step ? {streamed: true} : {})}); applyEv({type: 'turn_end', i: 2}); }""", [text, step])
    pg.wait_for_selector(".racts010 [data-ra=copy]")
    return pg.evaluate("() => { const m = [...document.querySelectorAll('.msg-ai .mdh, .msg-ai .md')].pop(); return m.innerHTML; }")


SEE = """([sel, want]) => { const root = [...document.querySelectorAll(sel)].pop(), text = [], out = [];
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); for (let n; (n = w.nextNode());) for (let i = 0; i < n.data.length; i++) text.push([n, i]);
    const all = text.map(([n, i]) => n.data[i]).join('');
    const box = k => { const r = document.createRange(); r.setStart(text[k][0], text[k][1]); r.setEnd(text[k][0], text[k][1] + 1); const b = r.getBoundingClientRect(); return [b.left, b.right, b.top]; };
    for (const s of want) { const at = all.indexOf(s); if (at < 0) { out.push(null); continue; }
        const g = [...s].map((c, k) => [c, ...box(at + k)]); out.push(g.sort((a, b) => a[1] - b[1]).map(x => x[0]).join('')); }
    return out; }"""


def drawn(pg, sel, *want):
    """Each piece of text as the eye reads it, from the left to the right."""
    return pg.evaluate(SEE, [sel, list(want)])


LAST = ".msg-ai"
SENTENCE = "المبيعات 1,250 والفرق -450 (-2.5%) عن الموازنة، والنمو +410 أي 12% هذا الشهر."


@pytest.mark.parametrize("text", [SENTENCE, "- " + SENTENCE + "\n- بند ثان", "1. " + SENTENCE, "> " + SENTENCE, "## " + SENTENCE, "**" + SENTENCE + "**",
                                  SENTENCE.replace("-450", "**-450**")],
                         ids=["sentence", "list", "numbered", "quote", "heading", "bold", "a bold figure"])
def test_a_sign_stands_before_its_number_in_an_arabic_sentence(pg, text):
    reply(pg, text)
    assert drawn(pg, LAST, "-450", "-2.5%", "+410", "12%", "1,250") == ["-450", "-2.5%", "+410", "12%", "1,250"]


@pytest.mark.parametrize("figure", ["-£450", "-$1,250.75", "-0.5", "\u2212450", "+12.5%", "-1.234,56", "-12,34,567", "-EGP 450",
                                    "\u2013450", "\u00b15%", "-1.2bn", "+3.5x", "-25 bps", "$450", "450\u20ac", "-5\u00b0C", "-12\u202f450,50 \u20ac", "+1,250,000", "12.5 %", "12\u066a", "-.5%"])
def test_the_ways_a_signed_figure_is_written(pg, figure):
    reply(pg, f"والفرق {figure} عن الموازنة")
    assert drawn(pg, LAST, figure) == [figure]


MORE = {"after a bold name in Latin letters": ("المبيعات **EBITDA** -450 جنيه", ["-450"]), "the bold ends before the percent": ("النمو **12.5**% هذا الشهر", ["12.5%"]),
        "only the number is bold": ("الفرق -**450** جنيه", ["-450"]), "in bold words": ("ملخص: **الفرق -450 أي 12%** اليوم", ["-450", "12%"]), "in a link's words": ("انظر [فرق -4.2% هنا](https://example.com/a)", ["-4.2%"]),
        "a line that begins in Latin": ("TRF 55 الفرق -450 جنيه في الفرع", ["-450"]), "a line of figures under a line of words": ("الفرق:\n-450 (-2.5%)", ["-450", "-2.5%"]),
        "the figure first": ("-450 هو الفرق\n+12% هو النمو", ["-450", "+12%"]), "English with an Arabic name": ("Sales at سموحة -450 fell 12% at المنار 12% more", ["-450", "12% at", "12% more"]),
        "glued to a word": ("زادت بـ12% وقلت بـ-7% والباقي و30%", ["12%", "-7%", "30%"]), "an Arabic comma": ("الفرق:-450، ثم +7.", ["-450", "+7"]), "one after the other": ("القيم -1، -2، -3% و 4%/5%", ["-1", "-2", "-3%", "4%", "5%"]),
        "and, by, or, for": ("القيم -5 و-120 وب-7 أو-3 ول-450 ف-9 ك+4.", ["-5", "-120", "-7", "-3", "-450", "-9", "+4"]), "a word onto a percent": ("الهامش-3% والربح-$450 والنمو+8 %", ["-3%", "-$450", "+8 %"]),
        "and a currency": ("بين -£450 و-£1,120.50 و\u2212EGP 30", ["-£450", "-£1,120.50", "\u2212EGP 30"]), "a note": ("زاد[^1].\n\n[^1]: الفرق -450 هنا", ["-450"]), "a folded part": ("<details open><summary>الفرق -450</summary>\n\nنص -7\n\n</details>", ["-450", "-7"])}


@pytest.mark.parametrize("name", MORE)
def test_where_a_signed_figure_stands(pg, name):
    text, want = MORE[name]
    html = reply(pg, text)
    assert drawn(pg, LAST, *want) == want, html
    assert reply(pg, text, 3) == html


# A bracket with Arabic in it takes the side of the line, also after a Latin word, and so does what stands after a Latin word in brackets
BRACKETS = {"الأدوات P-508 (-220.00، أي -3.7%) لأن الإيصال بلا رقم.": ["-220.00", "-3.7%"], "العميل Harlan Living (-4,800 درهم) دفع متأخرا.": ["-4,800"],
            "هامش EBITDA (-2.5% عن الموازنة) انخفض.": ["-2.5%"], "المشروع Phase 2 (-15 يوما) متقدم.": ["-15"], "الإيراد $4.2bn (+8% سنويا) والهامش 31%.": ["$4.2bn", "+8%", "31%"],
            "التدفق (EBITDA) -450 ألف جنيه.": ["-450"], "سعر WTI [-3.2% اليوم] تراجع.": ["-3.2%"], "انحراف P-508 (-220.00) فقط.": ["-220.00"],
            "هامش (P-508) +12% -4,800 ثم (Q3) [-7%، -9%] المبيعات": ["+12%", "-4,800", "-7%", "-9%"], "بند Capex (**-3,200** ألف، (EBITDA) -5%) مؤجل": ["-3,200", "-5%"],
            "فرع Lille -12,400 يورو، وفرع Lyon +3,100 يورو.": ["-12,400", "+3,100"]}


@pytest.mark.parametrize("text", BRACKETS)
@pytest.mark.parametrize("form", ["{}", "- {}\n- بند ثان", "البنود:\n\n| البند | حالة |\n|---|---|\n| {} | مفتوح |"], ids=["sentence", "list", "cell"])
def test_a_signed_figure_in_brackets_after_a_latin_word(pg, text, form):
    html = reply(pg, form.format(text))
    assert drawn(pg, LAST, *BRACKETS[text]) == BRACKETS[text], html


def test_a_cell_that_begins_in_latin_letters_keeps_the_sign_of_its_figure(pg):
    """Such a cell is given the side of its Arabic words in this branch, so its sign moved: on main it stood right."""
    reply(pg, "الفروق حسب البند:\n\n| البند | الفرق |\n|---|---:|\n| P-508 (-220.00 درهم) | -3.7% |\n| EBITDA (-2.5% عن الموازنة) | -450 |\n| Lille (+3,100 يورو) | +8% |\n")
    want = ["-220.00", "-3.7%", "-2.5%", "-450", "+3,100", "+8%"]
    assert drawn(pg, ".msg-ai table", *want) == want


def test_a_long_answer_full_of_figures_is_drawn_quickly(pg):
    """The time grew with the square of the figures of one paragraph: 2,000 took four seconds, 4,000 eighteen."""
    took = lambda n: pg.evaluate("""n => { const t = 'المبيعات في الفرع -450 (-2.5%) مقابل '.repeat(n); let best = 1e9;
        for (let i = 0; i < 3; i++) { const a = performance.now(); mdParse(t); best = Math.min(best, performance.now() - a); } return best; }""", n)  # noqa: E731
    small, large = took(500), took(4000)
    assert large < 25 * max(small, 5), (small, large)                       # eight times the figures: 64 times as long before


ALONE = {"code": "شغل `x = -5` ثم أعد", "link": "انظر [التقرير](https://example.com/a-5%25-b) الآن", "address": "انظر https://example.com/q-3 الآن",
         "date": "التاريخ 2026-12-30 أو 30-12-2026", "phone": "اتصل على +20 100 123 4567 الآن", "a phone number with lines": "اتصل على 010-1234-5678 الآن",
         "span of numbers": "من 5-10 أيام", "name": "الطلب COVID-19 والرمز TRF-55 هنا", "arabic digits": "الفرق ٤٥٠ جنيه", "arabic digits with a sign": "الفرق -٤٥٠ جنيه أي ٤٫٥٪",
         "a phone number in one piece": "اتصل على +201001234567 الآن", "a phone number in threes": "اتصل على +966 500 123 456 الآن", "a name in arabic with a number": "لقاح كوفيد-19 متاح", "a name after and": "وكوفيد-19 والمرحلة-2 والمادة-15", "a span after and": "أيام و5-10 ساعات", "a time zone": "الموعد 10:30 GMT+3 مساء",
         "a version": "الإصدار 2.5.1 متاح", "a dash between words": "البند 5 - الإيجار 450 جنيه", "a label in Latin": "أرباح EBITDA -450 هذا العام", "plain number": "لدينا 1,250 عميلا"}


@pytest.mark.parametrize("name", ALONE)
def test_what_is_no_signed_figure_gets_no_mark(pg, name):
    html = reply(pg, ALONE[name])
    assert not re.search(r"<(?:span|bdi)[^>]*\bdir=", html), html


def test_the_path_of_a_file_with_a_sign_in_its_name_is_still_one_button(pg):
    pg.evaluate("() => { window._root = window.curRoot; window.curRoot = () => '/w/proj'; }")
    try:
        html = reply(pg, "الملف /w/proj/تقرير -450 نهائي.xlsx جاهز والفرق -7 جنيه")
        assert 'data-open="تقرير -450 نهائي.xlsx"' in html and drawn(pg, LAST, "-7") == ["-7"], html
    finally:
        pg.evaluate("() => { window.curRoot = window._root; }")


def test_code_and_a_link_beside_a_signed_figure_stay_as_they_are(pg):
    html = reply(pg, "الفرق -450 في `a = -7` وفي [ملف -8](https://example.com/x-9) اليوم\n\n```\ny = -10\n```\n")
    assert '<code>a = -7</code>' in html and 'href="https://example.com/x-9"' in html and "y = -10" in re.sub(r"<[^>]+>", "", html)
    assert drawn(pg, LAST, "-450") == ["-450"]


# ---------- the cells of a table -----------------------------------------------------------------------------------------------------------
CELLS = ("المبيعات:\n\n| الفرع مع اسم طويل جدا حتى آخر السطر | فعلي | الفرق |\n|---|---:|---|\n| سموحة | 640 | -180 |\n| **الإجمالي** | **-890** | **+410** |\n| *الصافي* | 5 | -4.2% |\n"
         "| [رابط](https://example.com) | 5 | *-7* |\n| TRF 55 المنار للتوريدات | 5 | 0 |\n| `R-1` المخزن | 5 | 0 |\n| ***معا*** | 5 | 0 |\n")
GAPS = """sel => { const t = [...document.querySelectorAll(sel)].pop(); return [...t.rows].map(r => { const c = r.cells[0], g = document.createRange(); g.selectNodeContents(c);
    const a = g.getBoundingClientRect(), b = c.getBoundingClientRect(); return [c.textContent, Math.round(b.right - a.right), Math.round(a.left - b.left)]; }); }"""


def test_every_first_cell_of_an_arabic_table_stands_at_the_right(pg):
    reply(pg, CELLS)
    gaps = pg.evaluate(GAPS, ".msg-ai table")
    assert len(gaps) == 8 and max(r for _, r, _ in gaps) - min(r for _, r, _ in gaps) <= 2 and gaps[0][1] < 20, gaps


def test_signs_in_the_cells_stand_before_the_number(pg):
    reply(pg, CELLS)
    want = ["-180", "-890", "+410", "-4.2%", "-7", "640"]
    assert drawn(pg, ".msg-ai table", *want) == want


SIDES = """n => { const t = [...document.querySelectorAll('.msg-ai table')].pop(); return [...t.rows].map(r => { const c = r.cells[n], g = document.createRange(); g.selectNodeContents(c);
    const a = g.getBoundingClientRect(), b = c.getBoundingClientRect(), x = Math.round(a.left - b.left), y = Math.round(b.right - a.right); return Math.abs(x - y) < 4 ? 'mid' : x < y ? 'left' : 'right'; }); }"""


def test_every_kind_of_cell_stands_at_the_side_of_an_arabic_table(pg):
    cells = ["-180", "12%", "-EGP 450", "1.234,56", "TRF-55", "Harbour (UK) Ltd.", "2026-12-30", "**NR-01** قسط", "[Q3](https://example.com)", "`x`", "\u2014", "٤٥٠"]
    reply(pg, "الأرقام:\n\n| الفرع | عنوان عمود طويل يترك مكانا للخلايا |\n|---|---|\n" + "".join(f"| فرع | {c} |\n" for c in cells))
    assert set(pg.evaluate(SIDES, 1)[1:]) == {"right"}
    want = ["-180", "12%", "-EGP 450", "TRF-55", "Harbour (UK) Ltd.", "2026-12-30"]
    assert drawn(pg, ".msg-ai table", *want) == want


def test_the_side_a_column_was_given_still_counts(pg):
    reply(pg, "الأرقام:\n\n| عنوان عمود طويل جدا | عنوان عمود طويل جدا | عنوان عمود طويل جدا |\n|:---|:---:|---:|\n| يسار | وسط | يمين |\n| **-5** | **-6** | **-7** |\n")
    assert [pg.evaluate(SIDES, n)[1:] for n in range(3)] == [["left"] * 2, ["mid"] * 2, ["right"] * 2]


def test_a_table_whose_first_heads_have_no_letters(pg):
    reply(pg, "الأرقام:\n\n| | 2025 | عنوان عمود طويل جدا |\n|---|---|---|\n| عنوان صف طويل جدا | 640 | -5 |\n| **صاف** | عنوان عمود طويل | *-7* |\n")
    assert pg.evaluate(SIDES, 1)[:2] == ["right"] * 2 and pg.evaluate(SIDES, 2)[1:] == ["right"] * 2 and pg.evaluate(SIDES, 0)[2] == "right"


def test_an_arabic_cell_of_an_english_table_stands_as_it_did_also_in_bold(pg):
    html = reply(pg, "Sales:\n\n| Branch with a long name | Actual |\n|---|---|\n| سموحة | -640 |\n| **سموحة** | **-890** |\n| TRF 55 المنار للتوريدات | 5 |\n| Total | 5 |\n")
    assert pg.evaluate(SIDES, 0)[1:] == ["right", "right", "right", "left"] and html.count("<td dir=") == 2, html


def test_the_cells_of_an_english_table_stand_at_the_left(pg):
    reply(pg, "Sales:\n\n| Branch with a long name | Actual |\n|---|---:|\n| Smouha | 640 |\n| **Total** | **-890** |\n| *Net* | 5 |\n| [Link](https://example.com) | 5 |\n| 55 TRF | 5 |\n")
    gaps = pg.evaluate(GAPS, ".msg-ai table")
    assert max(g for *_, g in gaps) - min(g for *_, g in gaps) <= 2 and gaps[0][2] < 20, gaps
    assert drawn(pg, ".msg-ai table", "-890") == ["-890"]


PIECEWISE = {"cells of every kind": CELLS + "\n" + SENTENCE + "\n", "no words after the table's lines": "| الفرع | فعلي |\n|---|---:|\n$5 جنيه", "an empty cell": "| الفرع | فعلي |\n|---|---:|\n| سموحة | |\n| | -5 |\n\nوالفرق -7.",
             "an Arabic cell in an English table": "| Site | Name |\n|---|---:|\n| A | **الإجمالي** |\n| B | TRF 55 فرع |\n| C | -5 |\n"}


@pytest.mark.parametrize("step", [1, 2, 9])
@pytest.mark.parametrize("name", PIECEWISE)
def test_streamed_it_ends_as_the_loaded_one(pg, name, step):
    text = PIECEWISE[name]
    whole = reply(pg, text)
    assert reply(pg, text, step) == whole


@pytest.mark.parametrize("name", PIECEWISE)
def test_drawn_again_after_every_letter_it_ends_as_drawn_once(pg, name):
    assert pg.evaluate("""s => { const x = document.createElement('div'), y = document.createElement('div'); mdRender(x, s);
        for (let i = 1; i <= s.length; i++) mdRender(y, mdLive(s.slice(0, i)), true); mdRender(y, s); return x.innerHTML === y.innerHTML; }""", PIECEWISE[name])


WAYS = ["١٢٬٣٤٥", "1.234,56", "1,250,000", "12,34,567", "4.2 مليار", "4.2bn", "٤٫٥"]


def test_figures_in_a_table_are_shown_as_written(pg):
    reply(pg, "الأرقام:\n\n| البند | القيمة |\n|---|---|\n" + "".join(f"| بند {i} | {w} |\n" for i, w in enumerate(WAYS)))
    assert pg.evaluate("() => [...[...document.querySelectorAll('.msg-ai table')].pop().rows].slice(1).map(r => r.cells[1].textContent)") == WAYS


ENGLISH = ("Costs were -450 (-2.5%), so **+410** is left; see [the plan](https://example.com/p-1) and `x = -5`.\n\n- first -7\n- second 12%\n\n"
           "| Branch | Change |\n|---|---:|\n| **Total** | -4.2% |\n| *Net* | +8 |\n\nCall +20 100 123 4567 by 2026-12-30.")
ENGLISH_HTML = ('<p>Costs were -450 (-2.5%), so <strong>+410</strong> is left; see <a href="https://example.com/p-1" target="_blank" rel="noopener">the plan</a> and <c'
    'ode>x = -5</code>.</p>\n<ul dir="ltr">\n<li>first -7</li>\n<li>second 12%</li>\n</ul>\n<div class="tblw" dir="ltr"><table dir="ltr">\n<thead>\n<tr>\n<th>Branc'
    'h</th>\n<th class="a-right">Change</th>\n</tr>\n</thead>\n<tbody>\n<tr>\n<td><strong>Total</strong></td>\n<td class="a-right fig">-4.2%</td>\n</tr>\n<tr>\n<td><'
    'em>Net</em></td>\n<td class="a-right fig">+8</td>\n</tr>\n</tbody>\n</table></div><p>Call +20 100 123 4567 by 2026-12-30.</p>\n')
ENGLISH_MAIL = ('<html><head><meta charset="utf-8"></head><body><div dir="ltr"><p>Costs were -450 (-2.5%), so <strong>+410</strong> is left; see <a href="https://examp'
    'le.com/p-1">the plan</a> and <code>x = -5</code>.</p>\n<ul>\n<li>first -7</li>\n<li>second 12%</li>\n</ul>\n<table border="1" cellspacing="0" dir="ltr" sty'
    'le="border-collapse: collapse;">\n<thead>\n<tr>\n<th style="border: 1px solid rgb(191, 191, 191); padding: 4px 8px; vertical-align: top; text-align: left'
    ';">Branch</th>\n<th style="border: 1px solid rgb(191, 191, 191); padding: 4px 8px; vertical-align: top; text-align: right;">Change</th>\n</tr>\n</thead>\n'
    '<tbody>\n<tr>\n<td style="border: 1px solid rgb(191, 191, 191); padding: 4px 8px; vertical-align: top; text-align: left;"><strong>Total</strong></td>\n<t'
    'd style="border: 1px solid rgb(191, 191, 191); padding: 4px 8px; vertical-align: top; text-align: right;">-4.2%</td>\n</tr>\n<tr>\n<td style="border: 1px'
    ' solid rgb(191, 191, 191); padding: 4px 8px; vertical-align: top; text-align: left;"><em>Net</em></td>\n<td style="border: 1px solid rgb(191, 191, 191)'
    '; padding: 4px 8px; vertical-align: top; text-align: right;">+8</td>\n</tr>\n</tbody>\n</table><p>Call +20 100 123 4567 by 2026-12-30.</p>\n</div></body><'
    '/html>')


def test_an_english_reply_comes_out_as_before_to_the_letter(pg):
    assert reply(pg, ENGLISH) == ENGLISH_HTML
    assert reply(pg, ENGLISH, 5) == ENGLISH_HTML


# ---------- copied into a mail ----------------------------------------------------------------------------------------------------------
def mail(pg, html):
    """The pasted HTML in a page that knows nothing of the app, as a mail program shows it."""
    p = pg.context.new_page()
    p.set_content("<!doctype html><body style='font:14px sans-serif'>" + html)
    return p


@pytest.mark.parametrize("how", ["button", "selection"])
def test_a_copied_arabic_table_keeps_its_signs(pg, how):
    reply(pg, CELLS + "\n" + SENTENCE + "\n")
    if how == "button":
        got = _copy(pg)
    else:
        pg.evaluate("() => { const r = document.createRange(); r.selectNodeContents([...document.querySelectorAll('.msg-ai .mdh, .msg-ai .md')].pop()); const s = getSelection(); s.removeAllRanges(); s.addRange(r); }")
        pg.keyboard.press("Control+C")
        got = _paste(pg)
    m = mail(pg, got["html"])
    try:
        want = ["-180", "-890", "+410", "-4.2%", "-7", "640"]
        assert drawn(m, "table", *want) == want
        assert m.evaluate("() => document.querySelector('table').closest('[dir]').dir") == "rtl"
        gaps = m.evaluate(GAPS, "table")
        assert max(r for _, r, _ in gaps) - min(r for _, r, _ in gaps) <= 2 and gaps[0][1] < 20, gaps
        want = ["-450", "-2.5%", "+410"]
        assert drawn(m, "p:last-of-type", *want) == want
    finally:
        m.close()


def test_a_copied_reply_in_two_languages_keeps_the_side_of_each_part(pg):
    """In the mail each part reads from the side it has in the page: an English table and list in an Arabic reply, and a line that begins with a Latin code."""
    reply(pg, "الملخص بالعربية -7 جنيه.\n\n| Branch | Change |\n|---|---|\n| Smouha | -640 |\n\n- First item (a).\n- Second item\n\nTRF 55 الفرق -450 جنيه في الفرع.\n\n"
          "| المدينة | الفرق |\n|---|---|\n| سموحة | -180 |\n| Zamalek (new). | -$90 |\n")
    where = """() => { const x = (s, up) => { const e = [...document.querySelectorAll(up)].find(n => n.textContent.includes(s)), r = document.createRange(); r.selectNodeContents(e); return Math.round(r.getBoundingClientRect().left); };
        const wide = document.body.getBoundingClientRect(), li = document.querySelector('li'), list = li.parentNode;
        return {english: x('Branch', 'th') < x('Change', 'th'), arabic: x('المدينة', 'th') > x('الفرق', 'th'), list: [getComputedStyle(list).direction, getComputedStyle(li).direction, li.getBoundingClientRect().left < 80],
            line: getComputedStyle([...document.querySelectorAll('p')].pop()).direction}; }"""
    m = mail(pg, _copy(pg)["html"])
    try:
        assert m.evaluate(where) == {"english": True, "arabic": True, "list": ["ltr", "ltr", True], "line": "rtl"}
        assert drawn(m, "body", "-7", "-640", "-450", "-180", "-$90", "(a).", "Zamalek (new).") == ["-7", "-640", "-450", "-180", "-$90", "(a).", "Zamalek (new)."]
    finally:
        m.close()


def test_the_plain_text_of_a_copy_has_no_marks_in_it(pg):
    reply(pg, CELLS + "\n" + SENTENCE + "\n")
    text = _copy(pg)["text"]
    assert SENTENCE in text and "سموحة\t640\t-180" in text and not re.search("[\u200e\u200f\u202a-\u202e\u2066-\u2069]", text)


def test_an_english_copy_is_unchanged(pg):
    reply(pg, ENGLISH)
    assert _copy(pg)["html"] == ENGLISH_MAIL


# ---------- the chat's name ---------------------------------------------------------------------------------------------------------------
HELLOS = ["Bonjour", "Bonsoir", "Salut", "Coucou", "Bonjour Madame", "Bonjour à tous", "Guten Tag", "Guten Morgen", "Guten Abend", "Hallo zusammen", "Moin", "Buenos días",
          "Buenas tardes", "Buenas noches", "Hola, buenos días", "السلام عليكم", "السلام عليكم ورحمة الله وبركاته", "سلام عليكم", "صباح الخير", "مساء الخير", "مرحبا",
          "مرحبًا", "أهلا", "أهلا وسهلا"]
WISHES = {"fr": "Je souhaite une lettre pour ma cliente", "de": "Ich brauche den Bericht für November", "es": "Necesito el informe de noviembre", "ar": "عايز تسوية البنك لشهر نوفمبر"}


HELLOS += ["Bonjour Madame Lefèvre", "Salut Camille", "Bonjour, ça va ?", "Guten Tag Herr Novak", "Grüß Gott", "Hallo, wie geht's?", "Moin moin", "Hola Marta", "Hola, ¿qué tal?", "Buenas",
           "السلام عليكم يا أحمد", "صباح النور", "مرحباً، كيف حالك؟", "مرحبا كيف الحال", "أهلاً", "سلام عليكم ورحمه الله"]


def wish(hello):
    if re.search("[\u0600-\u06ff]", hello):
        return WISHES["ar"]
    return WISHES["de" if re.match("Guten|Gr|Hallo|Moin", hello) else "es" if re.match("Buen|Hola", hello) else "fr"]


@pytest.mark.parametrize("hello", HELLOS)
def test_a_greeting_does_not_name_the_chat(hello):
    w = wish(hello)
    for text in (f"{hello}. {w}", f"{hello}, {w}", f"{hello}! {w}", f"{hello}\n{w}", f"{hello}،\n\n{w}" if w == WISHES["ar"] else f"{hello},\n\n{w}"):
        assert A.nice_title(text) == A.nice_title(w), text


@pytest.mark.parametrize("text", ["Bonjour je souhaite une lettre pour ma cliente", "Guten Tag ich brauche den Bericht für November", "Hola necesito el informe de noviembre", "السلام عليكم محتاج جدول المبيعات"])
def test_a_wish_right_after_the_hello_without_a_comma(text):
    want = re.sub("^(?:Bonjour|Guten Tag|Hola|السلام عليكم) ", "", text)
    assert A.nice_title(text) == want[0].upper() + want[1:]


@pytest.mark.parametrize("hello", ["Bonjour, ça va ?", "Hallo zusammen!", "Hola, ¿qué tal?", "مرحبا كيف الحال", "Bonjour !", "Guten Tag", "Buenos días", "السلام عليكم", "صباح الخير"])
def test_a_greeting_sent_alone_leaves_the_name_to_the_next_message(hello):
    assert CT.first_request([hello, wish(hello)]) == wish(hello)


@pytest.mark.parametrize("text", ["Hallo Welt poster", "Hola mundo poster", "Bonjour tristesse, fiche de lecture", "Guten Morgen Deutschland poster", "Buenos Aires travel plan",
                                  "أهلا بكم لوحة ترحيب للفرع", "Hallo Berlin travel plan", "Bonjour Paris guide for tourists", "Hej verden plakat", "Moinblick Hotel Broschüre", "Buenas prácticas de seguridad en la planta",
                                  "Buenas noticias para el equipo", "صباح الخير يا مصر حلقة اليوم", "سلام عليكم أغنية كلمات", "Salut les copains fan page", "Hola.com landing page", "Hallo-Kitty invitation cards", "Morgen brauche ich den Bericht", "Salutation letters for the gala", "Bonjour", "السلام عليكم", "Hallo Welt"])
def test_a_subject_that_looks_like_a_greeting_keeps_its_name(text):
    assert A.nice_title(text) == text


@pytest.mark.parametrize("text,want", [("Hello. I need the November report.", "I need the November report"), ("Hi Sam, make a deck about tea", "Make a deck about tea")])
def test_english_greetings_as_before(text, want):
    assert A.nice_title(text) == want


# ---------- the strings files ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", sorted(p.name for p in STRINGS.glob("*.json")))
def test_no_key_stands_twice_in_a_strings_file(name):
    twice = []

    def pairs(items):
        seen = set()
        for k, _ in items:
            if k in seen:
                twice.append(k)
            seen.add(k)
        return dict(items)
    json.loads((STRINGS / name).read_text(encoding="utf-8"), object_pairs_hook=pairs)
    assert not twice
