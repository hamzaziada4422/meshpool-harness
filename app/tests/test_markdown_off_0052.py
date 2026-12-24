"""Lists, tables and bold text written a little off (0.0.52, B8), as models write them: a list indented by four or more, a
table with no |---| line or with empty lines between its rows, "**Label: **text". The reader follows CommonMark, where each of
these is code or plain text with its marks on show; the app drew them as meant before it had that reader, and must go on."""
from __future__ import annotations

import re

import pytest

from test_markdown_0052 import READ, _look, _settle, clean, page  # noqa: F401 - the same page and its reset

# the outline of what is drawn: each list, item, table, row, code block and bold word, at rest and streamed
OUTLINE = """src => { const walk = n => [...n.childNodes].map(c => { if (c.nodeType === 3) return c.textContent.replace(/\\s+/g, ' '); const t = c.nodeName.toLowerCase(), i = walk(c);
    return c.classList.contains('codehd') ? '' : {ul: `(${i})`, ol: `#${c.start}(${i})`, li: `[${i.trim()}]`, table: `{${i}}`, tr: `<${i}>`, th: `${i.trim()};`, td: `${i.trim()},`, pre: `\\`${i}\\``, strong: `*${i.trim()}*`, em: `/${i.trim()}/`, a: `@${i}@`, blockquote: `>${i}<`, br: '~', p: i + ' '}[t] ?? i; }).join('');
  return [mdRest('r', src), mdStream('s', src, 1), mdStream('q', src, 7)].map(d => walk(d).replace(/\\s+/g, ' ').trim()); }"""


def _outline(page, src):  # noqa: F811
    got = page.evaluate(OUTLINE, src)
    assert got[0] == got[1] == got[2], src
    assert page.errors == [], page.errors
    return _tight(got[0])


def _tight(s):
    return re.sub(r"\s*([()\[\]{}<>;,~#])\s*", r"\1", s)


LISTS = [
    ("Steps:\n    - a\n    - b", "Steps: ([a][b])"),
    ("**A**\n    - x\n    - y", "*A* ([x][y])"),
    ("Steps:\n    1. a\n    2. b", "Steps: #1([a][b])"),
    ("الخطوات:\n    - أ\n    - ب", "الخطوات: ([أ][ب])"),
    ("Files:\n\n    - **report.docx**: the report\n    - chart: see [link](https://a.com)", "Files: ([*report.docx*: the report][chart: see @link@])"),
    ("الخطوات:\n\n    - أولا **مهم**\n    - ثانيا", "الخطوات: ([أولا *مهم*][ثانيا])"),
    ("Steps:\n\t- a\n\t\t- b\n\t- c", "Steps: ([a([b])][c])"),
    ("## Plan\n\t* a\n\t* b", "Plan([a][b])"),
    ("- a\n      - b\n      - c", "([a([b][c])])"),
    ("- a\n        - b\n    - c\n- d", "([a([b][c])][d])"),
    ("1. a\n\n        - b\n2. c", "#1([a ([b])][c ])"),
    ("1. a\n    - b\n        1. c\n        2. d\n    - e\n2. f", "#1([a([b#1([c][d])][e])][f])"),
    ("> Steps:\n>     - a\n>     - b", ">Steps: ([a][b])<"),
    ("-      a\n-\tb", "([a][b])"),
    ("10. a\n\n   more\n\n11. b", "#10([a more ][b ])"),
    ("The next steps:\n4. Deploy\n5. Test", "The next steps: #4([Deploy][Test])"),
    # what stands under an item moves with it
    ("Steps:\n    - a\n      more\n    - b\n\n      last", "Steps: ([a ~ more ][b last ])"),
    ("Run:\n    ```py\n    x = 1\n      y\n    ```\ndone", "Run: `x = 1 y `done"),
    ("1. Run:\n   ```sh\nls\n\npwd\n   ```\n2. Next", "#1([Run:`ls pwd `][Next])"),
    ("- t:\n\n      | a | b |\n      |---|---|\n      | 1 | 2 |", "([t: {<a;b;><1,2,>}])"),
    ("Run this:```sh\nls\n```\nThen **go**", "Run this: `ls `Then *go*"),
    ("Files:\n\n    - a\n    - b\n\n    These **are** it.\n\nend", "Files: ([a][b])These *are* it. end"),
    # still code, still text
    ("Run:\n\n    npm install\n    - x\n\n    npm start\n\nend", "Run: `npm install - x npm start `end"),
    ("I was born in\n1986. It was cold", "I was born in ~ 1986. It was cold"),
]


@pytest.mark.parametrize("src,want", LISTS)
def test_a_list_stays_a_list_however_far_it_is_indented(page, src, want):  # noqa: F811
    assert _outline(page, src) == _tight(want)


def test_the_indent_of_the_code_in_a_moved_list_is_kept(page):  # noqa: F811
    for src in ("Steps:\n    - Run:\n      ```py\n      def f():\n          return 1\n      ```", "1. Run:\n   ```py\ndef f():\n    return 1\n   ```\n2. Next"):
        got = page.evaluate("src => [mdRest('c', src), mdStream('d', src, 1)].map(d => d.querySelector('pre').textContent.trimEnd())", src)
        assert got == ["def f():\n    return 1"] * 2, src


def test_an_indented_arabic_list_is_on_the_right(page):  # noqa: F811
    for ui in ("en", "ar"):
        _look(page, "light", ui)
        got = page.evaluate("src => [...mdRest('d', src).querySelectorAll('ul')].map(n => getComputedStyle(n).direction)", "الخطوات:\n\n    - أولا **مهم**\n    - ثانيا")
        assert got == ["rtl"]


TABLES = [
    ("Totals:\n\n| Item | Cost |\n| Rent | 5 |\n| Food | 6 |\n\nDone", "Totals: {<Item;Cost;><Rent,5,><Food,6,>}Done"),
    ("Totals:\n| Item | Cost |\n| Rent | 5 |\nDone", "Totals: {<Item;Cost;><Rent,5,>}Done"),
    ("| البند | القيمة |\n| إيجار | 5 |", "{<البند;القيمة;><إيجار,5,>}"),
    ("| A | B |\n|---|---|\n| 1 | 2 |\n\n| 3 | 4 |", "{<A;B;><1,2,><3,4,>}"),
    ("| A | B |\n\n|---|---|\n\n| 1 | 2 |\n\n| 3 | 4 |\n\nend", "{<A;B;><1,2,><3,4,>}end"),
    ("| a | b |\n|---+---|\n| 1 | 2 |", "{<a;b;><1,2,>}"),
    ("+---+---+\n| a | b |\n+---+---+\n| 1 | 2 |\n+---+---+\n\nend", "{<a;b;><1,2,>}end"),
    ("|a|b|\n|1|2|", "{<a;b;><1,2,>}"),
    ("| A | B |\n|---|---|\n| 1 | 2 |\n\n| C | D |\n|---|---|\n| 5 | 6 |", "{<A;B;><1,2,>}{<C;D;><5,6,>}"),
    ("| a | b |\n|---|---|\n| - | - |\nSource: x", "{<a;b;><-,-,>}Source: x"),                         # dashes for "none" are a row
    ("a | b\n---|---\n1 | 2\ntext", "{<a;b;><1,2,>}text"),
    ("- a\n| x | y |\n|---|---|\n| 1 | 2 |", "([a]){<x;y;><1,2,>}"),
    ("> Note\n| x | y |\n| 1 | 2 |", ">Note <{<x;y;><1,2,>}"),
    ("|x| is its size\n\n|a| = |b|\n\n|x|", "|x| is its size |a| = |b| |x|"),                       # bars that are no table
]


@pytest.mark.parametrize("src,want", TABLES)
def test_a_table_without_its_line_or_with_gaps_is_a_table(page, src, want):  # noqa: F811
    assert _outline(page, src) == _tight(want)


@pytest.mark.parametrize("src", [t[0] for t in TABLES if "|x|" not in t[0]])
def test_a_table_that_is_a_little_off_never_falls_apart_while_it_arrives(page, src):  # noqa: F811
    """Its first row was drawn as a table, and became "| a | b |" again when the next row began."""
    got = page.evaluate("""src => { const n = [], bars = []; mdStream('t', src, 1, d => { n.push(d.querySelectorAll('tr').length); if (/\\|/.test(mdSeen(d)) && !/^a \\|/.test(src)) bars.push(mdSeen(d)); }); return [n, bars]; }""", src)
    assert got[0] == sorted(got[0]), got[0]
    assert got[1] == []


BOLD = [
    ("**ملاحظة: **النص هنا", "*ملاحظة:*النص هنا"),
    ("- **Price: **$5 per unit\n- **Owner: **Sara", "([*Price:*$5 per unit][*Owner:*Sara])"),
    ("**Revenue ** grew **fast**", "*Revenue* grew *fast*"),
    ("**Title **", "*Title*"),
    ("** Note:** read this", "*Note:* read this"),
    ("| **Item ** | b |\n|---|---|\n| **Total ** | 5 |", "{<*Item*;b;><*Total*,5,>}"),
    ("**Q: **What? **A: **Yes, **B:** no", "*Q:*What? *A:*Yes, *B:* no"),
    ("**Sum: **up 5. ** Note:** in $, 2 ** 3 ** 4", "*Sum:*up 5. *Note:* in $, 2 ** 3 ** 4"),
    ("**A: **x **B** y **C: **z", "*A:*x *B* y *C:*z"),
    ("__Label: __text and *Note: *text", "*Label:*text and /Note:/text"),
    ("`a ** b` and **Total **: 2 ** 3", "a ** b and *Total*: 2 ** 3"),
]


@pytest.mark.parametrize("src,want", BOLD)
def test_bold_with_a_space_just_inside_its_marks_is_bold(page, src, want):  # noqa: F811
    assert _outline(page, src) == _tight(want)
    # nor do its marks show on the way
    seen = page.evaluate("src => { const bad = []; mdStream('b', src, 1, (d, t) => { if (/\\*\\*|__/.test(mdSeen(d))) bad.push([t, mdSeen(d)]); }); return bad; }", src)
    assert seen == [] or "2 **" in src, seen[:2]


@pytest.mark.parametrize("src", ["2 ** 3 ** 4", "x ** y and z**2", "2 **3 ** 4", "**args and **kwargs", "f(**a) and g(**b)", "src/** and **/*.py", "5 *x * y", "**one mark", "a ** b"])
def test_stars_that_are_not_bold_stay_as_typed(page, src):  # noqa: F811
    assert page.evaluate("src => mdRest('x', src).innerText.trim()", src) == src
    assert _outline(page, src) == _tight(src)
