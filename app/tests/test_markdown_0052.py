"""How a reply's Markdown is drawn (0.0.52, B8). fixtures/markdown_cases.json holds 60 cases, each in English and Arabic.

Every case is drawn by the real page twice: at rest (the finished text at once, as a reopened chat does) and streamed
(a few characters at a time through flushLive, as a live reply does). Checked for each: the elements that must be there
("want": how many match each selector), Markdown marks that must not show ("raw", outside code and maths), text that must
show ("text"), and as pictures: streamed and at rest are the same picture, and a case written another way ("same") is the
same picture as the usual way. Pictures are taken light and dark, in the English and the right-to-left page.

MD_SHOTS=<folder> keeps the pictures to look at: one sheet for each look, at rest and streamed."""
from __future__ import annotations

import io
import json
import os
import re
import socket
import time
from pathlib import Path

import pytest

from f1_support import App, new_page, sync_api

CASES = json.loads((Path(__file__).parent / "fixtures" / "markdown_cases.json").read_text(encoding="utf-8"))
BY_ID = {c["id"]: c for c in CASES}
LANGS = ("en", "ar")
LOOKS = [(theme, lang) for theme in ("light", "dark") for lang in LANGS]
# While a reply streams these are only settled by text that comes later (a footnote's note, a heading's underline):
# their marks may show until then. Every other mark must never flash on the screen.
SETTLED_LATER = {"heading-underlined", "footnotes", "link-by-reference", "html-shown-as-text", "bad-addresses", "entities"}

# One 14px-wide logo for the picture case: nothing here goes to the network.
LOGO = b'<svg xmlns="http://www.w3.org/2000/svg" width="140" height="40"><rect width="140" height="40" fill="#47a"/></svg>'

SETUP = """() => {
  const host = document.createElement('div'); host.id = 'mdhost';
  host.style.cssText = 'position:absolute;inset:0 auto auto 0;width:760px;z-index:99999;background:var(--bg);padding:16px;box-sizing:border-box';
  document.body.append(host);
  document.body.style.overflow = 'visible';
  const st = document.createElement('style');     // pictures of a still page
  st.textContent = '*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}';
  document.head.append(st);
  window.mdBox = id => { const d = document.createElement('div'); d.className = 'msg-ai'; d.dir = 'auto'; d.dataset.case = id; host.append(d); return d; };
  // the text a person reads as text: code and drawn maths may hold any character
  window.mdSeen = d => { const c = d.cloneNode(true); c.querySelectorAll('pre, code, .codehd, .mathsrc, .mermaid-box, svg').forEach(n => n.remove()); return c.textContent; };
  window.mdRest = (id, src) => { const d = mdBox(id); mdRender(d, src); return d; };
  window.mdStream = (id, src, step, each) => {
    const d = mdBox(id), cur = {live: d, liveText: '', liveDirty: false}, cs = [...src];
    for (let i = step; i < cs.length + step; i += step) { cur.liveText = cs.slice(0, i).join(''); cur.liveDirty = true; flushLive(cur); each && each(d, cur.liveText); }
    mdRender(d, src);                             // what applyEv does with the finished reply
    each && each(d, src);
    return d;
  };
  // a diagram and maths are drawn a moment later
  window.mdSettled = () => ![...document.querySelectorAll('#mdhost .mermaid-box')].some(b => !b.querySelector('svg, .mm-err'))
    && !document.querySelector('#mdhost .mathsrc:not([data-done])') && [...document.querySelectorAll('#mdhost img')].every(i => i.complete);
}"""


def _port() -> int:
    for port in range(20060, 20070):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    pytest.skip("no free port in 20060-20069")


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    app = App(tmp_path_factory.mktemp("md"), _port(), None, base_url="http://127.0.0.1:9/v1")
    try:
        with sync_api.sync_playwright() as pw:
            b, pg = new_page(pw, app, 1000, 900)
            pg.asked = []
            pg.route(re.compile("^https://"), lambda r: (pg.asked.append(r.request.url), r.fulfill(body=LOGO, content_type="image/svg+xml"))[1])
            pg.evaluate(SETUP)
            yield pg
            b.close()
    finally:
        app.stop()


@pytest.fixture(autouse=True)
def clean(page):
    page.evaluate("() => { document.querySelector('#mdhost').textContent = ''; }")
    _look(page, "light", "en")
    page.errors.clear()


def _look(page, theme: str, lang: str) -> None:
    page.evaluate("""([theme, lang]) => { const de = document.documentElement; de.dataset.theme = theme; de.lang = lang; de.dir = lang === 'ar' ? 'rtl' : 'ltr'; }""", [theme, lang])


def _settle(page) -> None:
    end = time.time() + 30                        # asked from here: a wait inside the page would need eval, which its policy forbids
    while not page.evaluate("mdSettled()"):
        assert time.time() < end, "a diagram, a formula or a picture was never drawn"
        page.wait_for_timeout(50)
    page.evaluate("() => document.fonts.ready.then(() => true)")


def _pictures(page, sheet: str) -> dict:
    """{case id: its picture} of what is in the host now."""
    from PIL import Image

    _settle(page)
    img = Image.open(io.BytesIO(page.locator("#mdhost").screenshot())).convert("RGB")
    if os.environ.get("MD_SHOTS"):
        Path(os.environ["MD_SHOTS"]).mkdir(parents=True, exist_ok=True)
        img.save(Path(os.environ["MD_SHOTS"]) / f"{sheet}.png")
    boxes = page.evaluate("""() => { const h = document.querySelector('#mdhost').getBoundingClientRect();
        return [...document.querySelectorAll('#mdhost > .msg-ai')].map(d => { const r = d.getBoundingClientRect(); return [d.dataset.case, r.left - h.left, r.top - h.top, r.width, r.height]; }); }""")
    page.evaluate("() => { document.querySelector('#mdhost').textContent = ''; }")
    return {i: img.crop((round(x), round(y), round(x + w), round(y + h))) for i, x, y, w, h in boxes}


def _differ(a, b) -> bool:
    from PIL import ImageChops

    return a.size != b.size or ImageChops.difference(a, b).point(lambda v: 255 if v > 8 else 0).getbbox() is not None


CHECK = """([want, src, streamed]) => {
  const d = streamed ? mdStream('x', src, 3) : mdRest('x', src);
  window.mdNow = d;
  return null;
}"""
READ = """want => { const d = mdNow, n = {}; for (const s in want) n[s] = d.querySelectorAll(s).length;
  return {n, seen: mdSeen(d), all: d.textContent, code: [...d.querySelectorAll('pre')].map(p => p.textContent).join('\\n'), html: d.innerHTML.slice(0, 700)}; }"""


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("cid", list(BY_ID))
def test_case_is_drawn(page, cid, lang):
    case = BY_ID[cid]
    _look(page, "light", lang)
    for streamed in (False, True):
        page.evaluate("() => { document.querySelector('#mdhost').textContent = ''; }")
        page.evaluate(CHECK, [case["want"], case[lang], streamed])
        _settle(page)
        got = page.evaluate(READ, case["want"])
        bad = {s: (got["n"][s], n) for s, n in case["want"].items() if got["n"][s] != n}
        marks = [m for m in case.get("raw", []) if m in got["seen"]]
        gone = [t for t in case.get("text_ar" if lang == "ar" and "text_ar" in case else "text", []) if t not in got["all"]]
        incode = [t for t in case.get("code_not", []) if t in got["code"]]
        assert not (bad or marks or gone or incode), (
            f"{'streamed' if streamed else 'at rest'}: elements (found, wanted) {bad}; marks shown {marks}; text missing {gone}; "
            f"shown as code {incode}\n--- source\n{case[lang]}\n--- drawn\n{got['html']}")
    assert page.errors == [], page.errors


@pytest.mark.parametrize("theme,lang", LOOKS)
def test_streamed_and_at_rest_are_the_same_picture(page, theme, lang):
    _look(page, theme, lang)
    page.evaluate("cs => cs.forEach(([id, src]) => mdRest(id, src))", [[c["id"], c[lang]] for c in CASES])
    rest = _pictures(page, f"{theme}-{lang}-at-rest")
    page.evaluate("cs => cs.forEach(([id, src]) => mdStream(id, src, 3))", [[c["id"], c[lang]] for c in CASES])
    streamed = _pictures(page, f"{theme}-{lang}-streamed")
    assert len(rest) == len(streamed) == len(CASES) == 60
    assert [i for i in rest if _differ(rest[i], streamed[i])] == []


@pytest.mark.parametrize("theme,lang", LOOKS)
def test_another_way_to_write_it_is_the_same_picture(page, theme, lang):
    cs = [c for c in CASES if "same" in c]
    _look(page, theme, lang)
    page.evaluate("cs => cs.forEach(([id, src]) => mdRest(id, src))", [[c["id"], c[lang]] for c in cs])
    one = _pictures(page, f"{theme}-{lang}-written")
    page.evaluate("cs => cs.forEach(([id, src]) => mdRest(id, src))", [[c["id"], c["same" if lang == "en" else "same_ar"]] for c in cs])
    other = _pictures(page, f"{theme}-{lang}-usual")
    assert [i for i in one if _differ(one[i], other[i])] == []


def test_no_marks_flash_while_a_reply_streams(page):
    """At every step of the stream, the marks of a case ("raw") are not on the screen: a list box, a table row or bold
    text is drawn as such as soon as it shows."""
    flashed = {}
    for c in CASES:
        if "raw" not in c or c["id"] in SETTLED_LATER:
            continue
        # one bare mark may start a line for a moment ("*" before "**"): marks of one character are checked at the end only
        marks = [m for m in c["raw"] if len(m) > 1]
        for lang in LANGS:
            bad = page.evaluate("""([id, src, marks]) => { const bad = []; mdStream(id, src, 1, (d, t) => { const s = mdSeen(d); for (const m of marks) if (s.includes(m) && bad.length < 3) bad.push([m, t]); }); return bad; }""",
                                [c["id"], c[lang], marks + [m for m in ("**", "__", "~~", "```", "$x", "|--", "<br", "<summary", "[x", "[ ]", "](") if m not in marks]])
            if bad:
                flashed[c["id"], lang] = bad[0]
    assert flashed == {}, json.dumps([[*k, *v] for k, v in flashed.items()], ensure_ascii=False)


def test_a_streaming_reply_does_not_jump(page):
    """While a reply arrives, what is finished keeps its place, and the reply never gets shorter by more than a line and its margin
    (what follows it on the page, and the scroll at the end, would jump)."""
    jumps = {}
    page.evaluate("mdRest('warm', '$$x$$')")           # the maths script is loaded before anything is measured
    _settle(page)
    for lang in LANGS:
        _look(page, "light", lang)
        # all cases as one reply, then each alone
        for cid, src in [("all", "\n\n".join(c[lang] for c in CASES if c["id"] not in ("diagram", "footnotes", "link-by-reference")))] + [(c["id"], c[lang]) for c in CASES]:
            got = page.evaluate("""async ([id, src]) => { let h = 0, seen = new Map(); const out = [], d = mdBox(id), cur = {live: d}, cs = [...src], step = id === 'all' ? 5 : 1;
                for (let i = step; i < cs.length + 2 * step; i += step) {
                    const t = cs.slice(0, i).join('');
                    if (i < cs.length + step) { cur.liveText = t; cur.liveDirty = true; flushLive(cur); } else mdRender(d, src);
                    for (let k = 0; k < 20; k++) await null;                    // maths is drawn after this turn, before the screen is
                    const kids = [...(d.querySelector('.mdh') || d).children], box = d.getBoundingClientRect(), now = new Map();
                    if (h - box.height > 40) out.push(['shorter by ' + Math.round(h - box.height), t.slice(-40)]);
                    kids.slice(0, -1).forEach(k => now.set(k, k.getBoundingClientRect().top - box.top));
                    for (const [k, y] of seen) if (!k.isConnected) out.push(['a finished ' + k.nodeName + ' was replaced', t.slice(-40)]);
                      else if (now.has(k) && Math.abs(now.get(k) - y) > 1) out.push(['a finished ' + k.nodeName + ' moved', t.slice(-40)]);
                    seen = now; h = box.height;
                }
                d.remove(); return out; }""", [cid, src])
            if got:
                jumps[cid, lang] = got[:2]
    assert jumps == {}, json.dumps([[*k, *v] for k, v in jumps.items()], ensure_ascii=False)


@pytest.mark.parametrize("lang", LANGS)
def test_heading_levels_have_their_own_sizes(page, lang):
    _look(page, "light", lang)
    word = {"en": "Results", "ar": "النتائج"}[lang]
    px = page.evaluate("""src => { const d = mdRest('h', src); return [...d.querySelectorAll('h1, h2, h3, h4'), d.querySelector('p')].map(h => parseFloat(getComputedStyle(h).fontSize)); }""",
                       f"# {word}\n\n## {word}\n\n### {word}\n\n#### {word}\n\n{word}")
    assert len(px) == 5 and px[0] > px[1] > px[2] >= px[3] >= px[4], px


@pytest.mark.parametrize("lang", LANGS)
def test_table_columns_are_aligned_as_written(page, lang):
    _look(page, "light", lang)
    got = page.evaluate("""src => [...mdRest('t', src).querySelectorAll('th, td')].map(c => getComputedStyle(c).textAlign)""", BY_ID["table-columns-aligned"][lang])
    assert got == ["left", "center", "right"] * 2, got


def test_code_and_maths_read_left_to_right_in_an_arabic_reply(page):
    """Seen: "x = 1" in an Arabic reply was drawn as "1 = x", at the right-hand edge."""
    _look(page, "light", "ar")
    page.evaluate("cs => cs.forEach(([id, src]) => mdRest(id, src))", [[i, BY_ID[i]["ar"]] for i in ("code-block", "numbers-with-code", "maths-brackets")])
    _settle(page)
    got = page.evaluate("() => [...document.querySelectorAll('#mdhost pre code, #mdhost .katex')].map(n => [n.className || n.nodeName, getComputedStyle(n).direction, getComputedStyle(n).textAlign])")
    assert len(got) == 5 and all(d == "ltr" and a in ("left", "start", "center") for _, d, a in got), got


@pytest.mark.parametrize("lang", LANGS)
def test_each_block_reads_in_its_own_direction(page, lang):
    """A list, quote or table takes the side of its own words, whatever the reply began with: seen, the bullets of an
    Arabic list stood at the left edge and its words at the right when the reply began in English."""
    _look(page, "light", lang)
    parts = {"en": "- one\n- two\n\n> said\n\n| City | Sales |\n|---|---|\n| Cairo | 1 |", "ar": "- واحد\n- اثنان\n\n> قال\n\n| المدينة | المبيعات |\n|---|---|\n| القاهرة | 1 |"}
    first = {"en": "Here it is.", "ar": "هذا هو."}
    for a, b in (("en", "ar"), ("ar", "en")):
        got = page.evaluate("src => [...mdRest('d', src).querySelectorAll('ul, blockquote, table')].map(n => [n.nodeName, getComputedStyle(n).direction])", first[a] + "\n\n" + parts[b])
        assert got == [[n, "rtl" if b == "ar" else "ltr"] for n in ("UL", "BLOCKQUOTE", "TABLE")], (a, b, got)


@pytest.mark.parametrize("lang", LANGS)
def test_an_arabic_line_that_starts_with_a_code_is_an_arabic_line(page, lang):
    """"1. NR-01 ..." in an Arabic reply stood at the left edge with its number, and the points under it at the right."""
    _look(page, "light", lang)
    got = page.evaluate("""src => [...mdRest('d', src).querySelectorAll('ol, ol > li, p')].map(n => getComputedStyle(n).direction)""",
                        "1. NR-01 النرجس\n2. ER-01 قرطبة\n\nNR-01 يفتح في مارس\n\nThe site Al Narjis (النرجس) opens in March")
    assert got == ["rtl", "rtl", "rtl", "rtl", "ltr"], got


def test_the_code_block_buttons_are_in_the_interface_language(page):
    got = page.evaluate("""() => { const keep = window.T; window.T = k => '[' + k + ']';
        try { return [...mdRest('b', '```html\\n<p>x</p>\\n```').querySelectorAll('.codeacts button')].map(b => [b.textContent, b.title]); } finally { window.T = keep; } }""")
    assert len(got) == 2 and all(t.startswith("[") and tip.startswith("[") for t, tip in got), got


def test_a_file_preview_draws_markdown_the_same_way(page):
    """The preview of a .md file, a document step and the review card call md() themselves, with the whole text at once."""
    for c in CASES:
        got = page.evaluate("""src => { const d = mdBox('m'), r = document.createElement('div'); d.append(r); r.className = 'mdh'; r.innerHTML = md(src);
            const e = mdRest('n', src), norm = h => { const t = document.createElement('div'); t.innerHTML = h; t.querySelectorAll('.mathsrc, .mermaid-box').forEach(n => { n.textContent = ''; }); return t.innerHTML.replace(/>\\s+</g, '><').trim(); };
            return [norm(r.innerHTML), norm(e.querySelector('.mdh').innerHTML)]; }""", c["en"])
        assert got[0] == got[1], c["id"]


def test_nothing_in_a_reply_runs_or_breaks_the_page_policy(page):
    page.evaluate("() => { window.__csp = []; document.addEventListener('securitypolicyviolation', e => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI)); window.alert = m => window.__csp.push('ran ' + m); }")
    hostile = ["<details open ontoggle=alert(1)><summary onclick=alert(2)>More</summary>x</details>", "a<br onclick=alert(3)>b", "<details style=\"position:fixed;inset:0\"><summary>x</summary></details>",
               "| a |\n|---|\n| <br/onclick=alert(4)> |", "[a](JaVaScRiPt:alert(5))", "[a](\u0001javascript:alert(6))", "[a](vbscript:x) [b](file:///etc/passwd)", "[a](https://example.com/\"onmouseover=alert(7))",
               "![x](https://img.example.com/a.png\"onload=alert(8))", "![\" onerror=alert(9) x=\"](https://img.example.com/b.png)", "[^1]\n\n[^1]: <img src=x onerror=alert(10)>", "$\\href{javascript:alert(11)}{x}$",
               "```\"><img src=x onerror=alert(12)>\nx\n```", "- [x] <img src=x onerror=alert(13)>", "<https://example.com/<script>alert(14)</script>>", "<style>body{display:none}</style>", "<iframe src=https://example.com></iframe>"]
    page.evaluate("cs => cs.forEach(([id, src]) => { mdRest(id, src); mdStream(id, src, 2); })", [[f"h{i}", h] for i, h in enumerate(hostile)] + [[c["id"], c["en"]] for c in CASES])
    _settle(page)
    page.wait_for_timeout(300)
    got = page.evaluate("""() => ({ csp: window.__csp, on: [...document.querySelectorAll('#mdhost *')].filter(n => !n.closest('.mermaid-box') && [...n.attributes].some(a => /^on/i.test(a.name))).length,
        styled: document.querySelectorAll('#mdhost details[style]').length, tags: document.querySelectorAll('#mdhost script, #mdhost iframe, #mdhost .mdh > style, #mdhost p style').length,
        hrefs: [...document.querySelectorAll('#mdhost a')].map(a => a.getAttribute('href') || '#').filter(h => !/^(https?:|mailto:|#)/i.test(h)) })""")
    assert got == {"csp": [], "on": 0, "styled": 0, "tags": 0, "hrefs": []}, got
    assert page.errors == [], page.errors


@pytest.mark.parametrize("lang", LANGS)
def test_a_long_reply_streamed_is_the_same_page_as_at_rest(page, lang):
    """Only the last blocks are read again while a reply arrives (mdRender): the page must not depend on how it came."""
    for skip in ((), ("footnotes", "link-by-reference")):           # with these two in it, all of the text is read each time
        src = "\n\n".join(c[lang] for c in CASES if c["id"] not in (*skip, "diagram"))
        for step in (7, 40):
            page.evaluate("([src, step]) => { document.querySelector('#mdhost').textContent = ''; mdStream('s', src, step); mdRest('r', src); }", [src, step])
            _settle(page)
            a, b = page.evaluate("() => [...document.querySelectorAll('#mdhost > .msg-ai')].map(d => d.innerHTML)")
            assert a == b, (skip, step)


LOOSE = [
    ("1. Plan\n  - scope\n2. Build\n  - parts", {"ol": 1, "ol > li": 2, "li > ul": 2}, None),              # bullets not indented far enough
    ("9. Nine\n   - a\n10. Ten\n   - b\n11. Eleven", {"ol": 1, "ol > li": 3, "li > ul": 2}, None),
    ("1. Run:\n  ```sh\n  ls\n  ```\n2. Read", {"ol": 1, "li pre": 1}, None),
    ("| a | b |\n|---|\n| 1 | 2 |", {"table": 1, "th": 2, "td": 2}, None),                               # a column missing from the |---| line
    ("2*3*4 and 2**3, src/**/*.py and *.js, __init__.py", {"em": 0, "strong": 0}, "2*3*4 and 2**3, src/**/*.py and *.js, __init__.py"),
    ("From $100 to $200, US$5, $20-$30, $$5 and $$10", {".mathsrc": 0}, "From $100 to $200, US$5, $20-$30, $$5 and $$10"),
    ("where $a$ and $n=3$", {".mathsrc .katex": 2}, None),
]


@pytest.mark.parametrize("src,want,text", LOOSE)
def test_what_models_write_a_little_off(page, src, want, text):
    page.evaluate("src => { window.mdNow = mdRest('x', src); }", src)
    _settle(page)
    got = page.evaluate(READ, want)
    assert got["n"] == want, got["html"]
    assert text is None or got["seen"].strip() == text


def test_a_picture_on_the_web_opens_in_the_browser_only(page):
    """Loading it here would tell the site the reply was opened, and its address could carry the chat's words. The page's own rule
    refuses it too (server.app_csp), so it is a link that names the site."""
    url = "https://img.example.com/waits.png?said=secret"
    page.asked.clear()
    page.evaluate("u => { window.mdNow = mdRest('w', `![Sales](${u})`); }", url)
    page.wait_for_timeout(200)
    assert page.asked == [] and page.evaluate("mdNow.querySelectorAll('img').length") == 0
    assert "img.example.com" in page.evaluate("mdNow.textContent")
    assert page.evaluate("(a => [a.href, a.target, a.rel])(mdNow.querySelector('a.mdweb'))") == [url, "_blank", "noopener noreferrer"]
    assert page.errors == [], page.errors


def test_what_the_page_did_to_a_growing_block_stays(page):
    """A fold the person opened stays open, and maths already drawn is not drawn again, while the words around them arrive."""
    page.evaluate("""() => { window.mdNow = mdBox('g'); window.mdCur = {live: mdNow}; window.mdGrow = t => { mdCur.liveText = t; mdCur.liveDirty = true; flushLive(mdCur); };
        mdGrow('<details>\\n<summary>More</summary>\\n\\n- the $x^2$ term'); }""")
    _settle(page)
    page.click("#mdhost summary")
    got = page.evaluate("""() => { const k = mdNow.querySelector('.katex'); mdGrow(mdCur.liveText + ' and more\\n- next'); return [mdNow.querySelector('details').open, k === mdNow.querySelector('.katex'), mdNow.querySelectorAll('li').length]; }""")
    assert got == [True, True, 2], got


def test_a_note_number_goes_to_its_note(page):
    page.evaluate("src => { window.mdNow = mdRest('n', src); }", BY_ID["footnotes"]["en"])
    page.click("#mdhost .fnref")
    assert page.evaluate("() => mdNow.querySelector('[data-fnote=\"1\"]').classList.contains('on') && !location.hash")


RTL = ["**كل السطر عريض**", "**عريض** ثم نص", "[رابط](https://example.com/a) ثم نص", "![شعار](https://example.com/c.png)", "# **عنوان**", "- **أول** x\n- ثان", "```py\nx = 1\n```\n\nنص"]


@pytest.mark.parametrize("ui", LANGS)
@pytest.mark.parametrize("src", RTL)
def test_an_arabic_line_is_on_the_right_in_either_page(page, src, ui):
    """The first word may be inside bold, a link or a picture's name. Code reads left to right wherever it is."""
    _look(page, "light", ui)
    page.evaluate("src => { window.mdNow = mdRest('x', src); }", src)
    got = page.evaluate("""() => { const box = mdNow.getBoundingClientRect(), pre = mdNow.querySelector('.codewrap'), last = [...mdNow.querySelectorAll('p, h1, li')].pop();
        const rg = document.createRange(); rg.selectNodeContents(last); const r = [...rg.getClientRects()].reduce((m, c) => Math.max(m, c.right), 0);
        return {gap: Math.round(box.right - r), copy: pre && pre.querySelector('[data-copycode]').getBoundingClientRect().left > pre.getBoundingClientRect().left + 300}; }""")
    assert got["gap"] <= 26 and got["copy"] is not False, got


def test_a_bracket_in_a_formula_stays_on_its_line(page):
    """KaTeX calls a closing bracket .mclose, the name of the settings' close button: it was placed as that button is."""
    page.evaluate("() => { window.mdNow = mdRest('b', 'The rate is $g = (b - a)/a$ here'); }")
    _settle(page)
    tops = page.evaluate("() => ['.mopen', '.mclose'].map(s => Math.round(mdNow.querySelector('.katex-html ' + s).getBoundingClientRect().top))")
    assert tops[0] == tops[1], tops


def test_a_file_named_in_a_sentence_sits_on_its_line(page):
    got = page.evaluate("""() => { const root = window.curRoot; window.curRoot = () => '/w/proj'; let d; try { d = mdRest('f', 'See [the notes](out/notes.md) now'); } finally { window.curRoot = root; }
        const b = d.querySelector('.flink'), rg = document.createRange(), at = n => { rg.selectNodeContents(n); return Math.round(rg.getBoundingClientRect().bottom); };
        return [b.dataset.open, at(b.lastChild) - at(d.querySelector('p').firstChild)]; }""")
    assert got[0] == "out/notes.md" and abs(got[1]) <= 1, got


def test_a_md_file_is_drawn_like_a_reply(page):
    """The file preview had no quote bar, wider lists and an empty gap where a formula or a diagram belongs."""
    src = "- one\n\n> said\n\n$x^2$\n\n```mermaid\ngraph TD; A-->B\n```\n\n```py\nx = 1\n```"
    got = page.evaluate("""src => { const h = document.querySelector('#mdhost'), a = mdRest('a', src), b = document.createElement('div'); b.className = 'pv-md md'; h.append(b); b.innerHTML = md(src); rich010(b);
        const of = d => ['ul', 'blockquote', 'pre'].map(s => { const c = getComputedStyle(d.querySelector(s)); return [c.paddingLeft, c.borderLeftWidth, c.marginTop]; }); return [of(a), of(b)]; }""", src)
    assert got[0] == got[1]
    _settle(page)
    assert page.evaluate("document.querySelectorAll('#mdhost .pv-md .katex, #mdhost .pv-md .mermaid-box svg').length") >= 2
