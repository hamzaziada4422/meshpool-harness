"""Markdown in odd company (0.0.52, B8): two replies that stream at once, and pieces of Markdown, HTML and paths joined
at random. Nothing in them may become an element or an attribute markdown.js does not write, and what streamed is what
the finished text draws."""
from __future__ import annotations

import pytest

from test_markdown_0052 import clean, page  # noqa: F401 - the same page and its reset


def test_two_replies_streaming_at_once_do_not_mix(page):  # noqa: F811
    """The colours of a growing code block are kept between frames, in one place for the whole page."""
    got = page.evaluate("""() => { const A = '**Bold** one\\n\\n```py\\nx = 1\\ny = 2\\n```\\n\\nend', B = '- مرحبا **عريض**\\n- ثان\\n\\n```js\\nlet a = 1\\nlet b = 2\\n```\\n\\nنهاية';
        const a = mdBox('a'), b = mdBox('b'), ca = {live: a}, cb = {live: b};
        for (let i = 1; i <= 90; i++) for (const [c, t] of [[ca, A], [cb, B]]) { c.liveText = t.slice(0, i); c.liveDirty = true; flushLive(c); }
        mdRender(a, A); mdRender(b, B);
        return [a.innerHTML === mdRest('ra', A).innerHTML, b.innerHTML === mdRest('rb', B).innerHTML]; }""")
    assert got == [True, True]


PIECES = ["<img src=x onerror=alert(1)>", "<svg onload=alert(1)>", "<details open>", "</details>", "<summary>", "</summary>", "<br>", "|", "\n", "\n\n", "| a |\n|---|\n", "`", "```", "~~~",
          "$", "$$", "\\(", "\\)", "\\[", "[a](", "![a](", ")", "]", "[", "https://e.com/\"x'", "javascript:alert(1)", "[^1]", "[^1]: ", "[1]: javascript:alert(1)", "\"", "'", "<", ">", "&quot;",
          "&#34;", "&lt;", "\\", "*", "**", "- ", "1. ", "> ", "# ", "/w/proj/a.png", "/w/proj/\"b.docx", "mermaid\n", "-->", "<!--", "\u202e", "عربي ", "word ", "data-mermaid=\"", "</code></pre>", "/w/proj/<b>.md",
          "($)", "$5", "C:\\a\\_b\\c.docx", "\\\\srv\\s\\[x]\\", "[2]: https://e.com/a\n", "## Sources\n", "[a][2]", "[2]", "$x^2$", "| 1 | 2 | 3 |\n"]


@pytest.mark.parametrize("seed", [7, 99])
def test_pieces_joined_at_random_stay_harmless_and_stream_to_the_same_page(page, seed):  # noqa: F811
    bad = page.evaluate("""([A, seed]) => { let r = seed; const rnd = k => { r = (r * 1103515245 + 12345) & 0x7fffffff; return (r >> 8) % k; }, bad = [], root = window.curRoot; window.curRoot = () => '/w/proj';
        const ok = new Set('P BR HR H1 H2 H3 H4 H5 H6 UL OL LI BLOCKQUOTE STRONG EM S CODE PRE SPAN DIV SMALL TABLE THEAD TBODY TR TH TD A IMG BUTTON INPUT DETAILS SUMMARY SUP SECTION SVG PATH CIRCLE RECT LINE POLYLINE POLYGON ELLIPSE G'.split(' '));
        // a code block left open at the end may keep its last words uncoloured for a moment
        const page = d => { const c = d.cloneNode(true), z = c.querySelector('.mdh')?.lastElementChild; if (z?.classList.contains('codewrap')) z.remove(); return c.innerHTML.replace(/ data-done="1"/g, ''); };
        try { for (let i = 0; i < 700 && bad.length < 3; i++) {
            let s = ''; for (let j = 3 + rnd(14); j > 0; j--) s += A[rnd(A.length)];
            const x = document.createElement('div'), y = document.createElement('div'), cs = [...s]; mdRender(x, s);
            for (let q = 2; q < cs.length + 2; q += 2) mdRender(y, mdLive(cs.slice(0, q).join('')), true);
            mdRender(y, s);
            for (const e of [x, y].flatMap(d => [...d.querySelectorAll('*')])) { if (e.closest('.katex')) continue;
                if (!ok.has(e.tagName.toUpperCase())) bad.push([e.tagName, s]);
                for (const t of e.attributes) if (/^on|^style$/i.test(t.name) || /^(?:href|src)$/.test(t.name) && /^\\s*(?:javascript|data|vbscript)/i.test(t.value)) bad.push([t.name + '=' + t.value, s]); }
            if (page(x) !== page(y)) bad.push(['streamed is not the same', s]);
        } } finally { window.curRoot = root; }
        return bad; }""", [PIECES, seed])
    assert bad == [] and page.errors == [], bad
