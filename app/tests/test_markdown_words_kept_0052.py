"""No word of a text is lost when its Markdown is drawn (0.0.52, B8): dollar signs in ordinary text, Windows paths, lists
of sources and notes, a table row longer than its heading, and formulas where nothing used to draw them (the approval
card, a review, the Session panel, an opened .md file)."""
from __future__ import annotations

import pytest

from test_markdown_0052 import _settle, clean, page  # noqa: F401 - the same page and its reset

# drawn at rest and streamed; .katex holds each formula twice (drawn and for screen readers), so it is left out
DRAW = """([src, root]) => { const keep = window.curRoot; if (root != null) window.curRoot = () => root; REPLY_IMG_BAD.clear();
  try { return [mdRest('r', src), mdStream('s', src, 1)].map(d => ({text: d.innerText.replace(/\\n+/g, '\\n').trim(), maths: d.querySelectorAll('.mathsrc').length,
    open: [...d.querySelectorAll('[data-open]')].map(b => b.dataset.open), pics: d.querySelectorAll('img').length, links: [...d.querySelectorAll('a')].map(a => a.getAttribute('href'))})); } finally { window.curRoot = keep; } }"""


def _draw(page, src, root=None):  # noqa: F811
    rest, live = page.evaluate(DRAW, [src, root])
    assert rest == live, src
    assert page.errors == [], page.errors
    return rest


MONEY = ["Revenue ($) and cost ($) are in millions.", "Price ($)/unit and total ($).", "الإيراد ($) والتكلفة ($) بالمليون.", "Dinner is $$-$$$ here", "Range: $–$$$", 'Use "$" or "$$"', "Costs $5/month (or 50$).",
         "$1 = 50 EGP and 2$ = 100", "$1 = 50 EGP, 2$ = 100 EGP", "$100 = 5,000 EGP ($)", "Restaurants: $$ (mid), $$$ (high)", "$$ is mid, $$$ is high and $$$$ is top", "Set $HOME/my_dir and $PATH, then $HOME.", "$/unit and €/$",
         "in $K ($M) and % of $", "US$ or $US, C$ and A$", "$5-$10, $5–10$", "بين $5و6$ أو $7 و 8$", "$5 for snake_case and 6$", "=$A$1+$B$2, $A2 and B$", "$ and $", "Budget_$ and cost_$ ($, £)", "($=USD, £=GBP), in $"]


@pytest.mark.parametrize("src", MONEY)
def test_a_dollar_sign_in_ordinary_text_is_not_maths(page, src):  # noqa: F811
    got = _draw(page, src)
    assert (got["maths"], got["text"]) == (0, src)
    # and it is not held back for long while it arrives
    late = page.evaluate("""src => { let worst = 0; const all = src + ' and then the reply goes on with more words'; mdStream('l', all, 1, (d, t) => { worst = Math.max(worst, t.length - d.innerText.length); }); return worst; }""", src)
    assert late <= 25, late


def test_a_dollar_sign_in_headings_tables_bold_and_links(page):  # noqa: F811
    assert _draw(page, "## Revenue ($) vs cost ($)")["text"] == "Revenue ($) vs cost ($)"
    assert _draw(page, "**$**5 and **$**6")["text"] == "$5 and $6"
    assert _draw(page, "[Cost ($)](https://example.com/a) and [price ($)](https://example.com/b)")["text"] == "Cost ($) and price ($)"
    got = _draw(page, "| Item | Price ($), was ($) |\n|---|---|\n| Cost ($) | 5$ or $6 |")
    assert got["maths"] == 0 and all(t in got["text"] for t in ("Price ($), was ($)", "Cost ($)", "5$ or $6"))


FORMULAS = ["x^2", "a", "n=3", "E = mc^2", "F = ma", "PV = nRT", "g = (b - a)/a", "[0, 1)", "2x + 3", "3c", "ab + c", "3 \\times 4", "1/2", "0 < x < 1", "5", "100\\%", "5%", "Revenue = Price * Quantity", "\\frac{Net Profit}{Revenue}", "ROI = \\frac{a}{b}",
            "\\left[0, 1\\right)", "x_1, x_2, \\dots, x_n", "1, 2, 3", "-5", "|x|", "\\text{cost of goods}", "P(A|B) = 0.5", "\\sin x", "e^{-x}", "\\{1,2\\}", "P_{total} = 5", "س = 5", "NPV > 0", "2\\pi r", "e^-", "\\$5 + \\$6", "n - k"]


def test_formulas_are_still_formulas(page):  # noqa: F811
    lost = [f for f in FORMULAS if [d["maths"] for d in page.evaluate(DRAW, [f"so ${f}$ is", None])] != [1, 1]]
    assert lost == []
    for src in ("$x$-axis", "($x$)", "قيمة $x$و", "$$x^2$$", "so $$x+1$$ is", "$$\nRevenue growth = b\n$$", "$$ Net Profit = Revenue - Cost $$", "\\(a\\beta\\)", "\\[ a\\_b \\]"):
        assert _draw(page, src)["maths"] == 1, src
    _settle(page)
    assert page.evaluate("[...document.querySelectorAll('#mdhost .mathsrc')].filter(m => !m.querySelector('.katex')).map(m => m.textContent)") == []


PATHS = [
    ("\\\\server\\share\\proj", "\\report.docx"), ("\\\\server\\share\\_proj", "\\_a\\report.docx"), ("C:\\Users\\me\\_work", "\\out\\chart.png"), ("C:\\Users\\me\\proj", "\\[old]\\b.docx"),
    ("C:\\Users\\me\\proj", "\\_final_\\report.docx"), ("C:\\Users\\me\\proj", "\\#1 plan.docx"), ("C:\\Users\\me\\proj", "\\(old)\\b.docx"), ("C:\\Users\\me\\proj", "\\.hidden\\b.docx"),
    ("C:\\My Docs\\_work", "\\_x\\a report.docx"), ("C:\\Users\\me\\$proj", "\\~b.docx"), ("C:\\Users\\me\\-proj", "\\!b.docx"), ("C:\\محمد\\_عمل", "\\_تقرير.docx"),
]


@pytest.mark.parametrize("root,rel", PATHS)
def test_a_windows_path_keeps_its_backslashes_and_its_button(page, root, rel):  # noqa: F811
    for src in (f"Saved to {root}{rel}", f"**{root}{rel}**", f"- {root}{rel}", f"| File |\n|---|\n| {root}{rel} |"):
        got = _draw(page, src, root)
        if ")" in rel:                                   # linkFiles ends a path at ")": no button, before this change too
            assert root + rel in got["text"]
            continue
        want = rel[1:].replace("\\", "/")
        assert got["open"] == [want] * (2 if rel.endswith(".png") else 1), (src, got)
        assert got["pics"] == rel.endswith(".png")
        assert want.split("/")[-1] in got["text"] and "\\" not in got["text"], got
        assert _draw(page, src, "D:\\other")["text"].endswith(root + rel)            # another folder's file: as it was written


@pytest.mark.parametrize("src,text", [
    ("C:\\temp and snake\\_case \\*x\\*", "C:\\temp and snake_case *x*"),
    ("C:\\\\Users\\\\me\\\\\\_work\\\\a.docx", "C:\\Users\\me\\_work\\a.docx"),            # written the Markdown way
    ("**C:\\Users\\me\\** and \"C:\\My Docs\\_x\\\"", "C:\\Users\\me\\ and \"C:\\My Docs\\_x\\\""),
    ("C:\\Users\\me\\\nnext", "C:\\Users\\me\\\nnext"),
    ("out\\_final\\report.docx and C:\\logs\\*.txt", "out\\_final\\report.docx and C:\\logs\\*.txt"),
    ("\\\\srv\\c$\\_a and \\\\srv\\d$\\_b", "\\\\srv\\c$\\_a and \\\\srv\\d$\\_b"),
    ("see \\[4\\] and \\[draft\\]", "see [4] and [draft]"),
    ("a \\*b\\* 5\\% \\$5 snake\\_case\\_name \\# x", "a *b* 5% $5 snake_case_name # x"),        # escapes are still escapes
])
def test_backslashes_that_are_signs_and_those_that_are_escapes(page, src, text):  # noqa: F811
    got = _draw(page, src)
    assert (got["text"], got["maths"]) == (text, 0)


A, B = "https://example.com/report", "https://example.com/y"
SOURCES = [
    (f"## Sources\n[1]: {A}\n[2]: {B}", f"Sources\n[1]: {A}\n[2]: {B}", [A, B]),
    (f'Growth was 5% (1).\n\n**Sources**\n\n[1]: {A} "Report"', f'Growth was 5% (1).\nSources\n[1]: {A} "Report"', [A]),
    (f"المصادر:\n\n[1]: {A}", f"المصادر:\n[1]: {A}", [A]),
    (f"Growth was 5% [1].\n\n[1]: {A}", f"Growth was 5% [1].\n[1]: {A}", [A, A]),                     # a bare number does not name its source
    (f"See [the guide][1].\n\n[1]: {A}", "See the guide.", [A]),
    (f"See [the guide][1].\n\n### Links\n[1]: {A}\n[2]: {B}", f"See the guide.\nLinks\n[1]: {A}\n[2]: {B}", [A, A, B]),      # never a heading over nothing
    (f"[1]: {A}\n[1]: {B}", f"[1]: {A}\n[1]: {B}", [A, B]),
    (f"- [1]: {A}\n- [2]: {B}", f"[1]: {A}\n[2]: {B}", [A, B]),
    ("Growth was 5%.\n\n[^1]: Annual report 2025, page 12", "Growth was 5%.\nAnnual report 2025, page 12", []),
    ("Up[^1].\n\n[^1]: one\n[^1]: two\n[^2]: three", "Up1.\none\ntwo\nthree", []),
]


@pytest.mark.parametrize("src,text,links", SOURCES)
def test_sources_and_notes_are_never_dropped(page, src, text, links):  # noqa: F811
    got = _draw(page, src)
    assert (got["text"], got["links"]) == (text, links)


def test_a_table_row_longer_than_its_heading_keeps_its_cells(page):  # noqa: F811
    got = _draw(page, "| City | Sales |\n|---|--:|\n| Cairo | 1 | up |\n| Giza | 2 |\n\nEnd")
    assert "up" in got["text"] and page.evaluate("[...document.querySelectorAll('#mdhost tr')].map(r => r.children.length)") == [3] * 6
    assert _draw(page, "City | Sales\n---|---\nCairo | 1 | up")["text"].split() == ["City", "Sales", "Cairo", "1", "up"]


def test_a_formula_that_cannot_be_drawn_shows_as_typed(page):  # noqa: F811
    page.evaluate("() => { window.mdNow = mdRest('x', 'so $\\\\frac{a}$ is'); }")
    assert "$\\frac{a}$" in page.evaluate("mdNow.textContent")                            # also before the maths script has come
    _settle(page)
    assert page.evaluate("mdNow.textContent.trim()") == "so $\\frac{a}$ is"


CARD = "The growth rate is $g = (b-a)/a$ and the area is $x^2$.\n\nRevenue ($) and cost ($) are shown.\n\n```mermaid\ngraph TD; A-->B\n```\n"


@pytest.fixture(scope="module")
def chat(page, tmp_path_factory):  # noqa: F811
    """A chat of a project that holds notes.md, in a second page of the same app."""
    proj = tmp_path_factory.mktemp("cards") / "proj"
    proj.mkdir()
    (proj / "notes.md").write_text(CARD, encoding="utf-8")
    pg = page.context.browser.new_page(viewport={"width": 1300, "height": 860})
    pg.errors, pg.proj = [], str(proj)
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.add_init_script("try { localStorage.setItem('mp_onbDone', '1'); } catch (e) {}")
    pg.goto(page.url)
    pg.wait_for_selector("#newThread", timeout=30000)
    pg.wait_for_timeout(800)
    pg.evaluate("w => post('/api/projects', {action: 'add', path: w})", pg.proj)
    pg.evaluate("() => { openThread('t-words', true); }")
    pg.wait_for_function("() => S.cur && S.cur.id === 't-words' && !S.cur.stage", timeout=30000)
    pg.evaluate("""w => { clearTimeout(S.cur.pollT); clearInterval(S.cur.pollT); S.cur.pollT = null; stopStream(S.cur); S.cur.stage = null;
        $('#col').replaceChildren(); $('#col').classList.remove('loading'); S.cur.view = Object.assign(S.cur.view || {}, {workdir: w}); }""", pg.proj)
    yield pg
    pg.close()


def _drawn(pg, sel):
    pg.wait_for_selector(f"{sel} .mermaid-box svg", state="attached", timeout=20000)
    pg.wait_for_selector(f"{sel} .katex", state="attached", timeout=20000)
    got = pg.evaluate("s => { const d = document.querySelector(s); return [d.querySelectorAll('.katex').length, d.textContent]; }", sel)
    assert got[0] == 2 and "Revenue ($) and cost ($) are shown." in got[1], got
    assert pg.errors == [], pg.errors


@pytest.mark.parametrize("ev,sel", [({"type": "approval", "id": "zz1", "kind": "doc", "title": "Make a Word document report.docx?", "detail": CARD, "options": []}, ".docprev"),
                                    ({"type": "receipt", "text": CARD}, ".receipt .rcbody")])
def test_an_approval_card_and_a_review_draw_formulas(chat, ev, sel):
    chat.evaluate("ev => { applyEv(ev); }", ev)
    _drawn(chat, sel)


def test_a_reopened_chat_draws_the_formulas_of_its_cards(chat):
    """A chat with a long history is built off-screen, in parts, and then put on the page."""
    chat.evaluate("""async t => { beginStage(S.cur); applyEv({type: 'receipt', text: t}); applyEv({type: 'approval', id: 'zz2', kind: 'doc', title: 'Make a document?', detail: t, options: []});
        await new Promise(r => setTimeout(r, 50)); commitStage(S.cur); }""", CARD)
    _drawn(chat, "#col .docprev")
    _drawn(chat, "#col .receipt .rcbody")


def test_the_session_panel_draws_the_formulas_of_its_review(chat):
    chat.evaluate("""t => { const d = document.createElement('div'); d.id = 'spx'; document.body.append(d); S.cur.log = [{type: 'receipt', text: t}];
        d.innerHTML = spHTML({environment: {name: 'proj', folder: '/w/proj'}, context: {percent: 1, used: 1, size: 9, source: ''}, connectors: {servers: [], used: []}, background: {running: [], recent: []}, tree: {}, outputs: []}); }""", CARD)
    _drawn(chat, "#spx")


def test_an_opened_md_file_draws_formulas_and_diagrams(chat):
    chat.evaluate("w => openPreview(w, 'notes.md')", chat.proj)
    _drawn(chat, "#edView .pv-md, .pv-md")
