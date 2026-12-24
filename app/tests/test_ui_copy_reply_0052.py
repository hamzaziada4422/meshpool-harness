"""Copy under a reply (B9), in the real app in Chromium. The button put the reply's Markdown source on the clipboard as
plain text, so Word, Outlook and Google Docs showed ** and |. These tests press the button, paste with the keyboard and
read what the other program is given: the formatted reply and a clean plain text, with nothing that belongs to the app
only (its buttons, its icons, the address and key of its own server). They look at what the reply says, not at how
md() builds it. No model is called. Skipped without Chromium."""
from __future__ import annotations

import base64
import json
import re
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_audit023 import app, page  # noqa: E402,F401  (the fixtures)
from test_ui_bugs018 import _fake_chat  # noqa: E402

AR = json.loads((Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui" / "strings" / "ar.json").read_text(encoding="utf-8"))

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")

WORDS = """## Sales by region

The **north** grew *fast*; see [the report](https://example.com/r).

- first point
- second **point**

1. step one
2. step two"""

TABLE = """Here are the numbers:

| Region | Sales | Change |
|---|---|---|
| North | 1,200 | **+8%** |
| South | 900 | -2% |

The north leads."""

CODE = """Save this:

```html
<b class="x">a | b</b>
  <i>**two**</i>
```

Done."""


def _open(page):
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    _fake_chat(page)


def _reply(page, text: str, workdir: str = "", older: list | None = None):
    """One finished turn with this reply, drawn by the app's own code."""
    page.evaluate("""([text, workdir, older]) => {
        S.cur.view = Object.assign(S.cur.view || {}, workdir ? {workdir} : {}); S.cur.ready = true;
        applyEv({type: 'user', text: 'go', i: 0});
        if (older) S.cur.view.versions = {[String(S.cur.turn)]: older};
        applyEv({type: 'assistant', text, i: 1}); applyEv({type: 'turn_end', i: 2}); }""", [text, workdir, older])
    page.wait_for_selector(".racts010 [data-ra=copy]")


def _paste(page) -> dict:
    """Ctrl+V into an empty document: the types on the clipboard, its plain text, and its HTML read as a page."""
    page.evaluate("""() => { const d = document.createElement('div'); d.contentEditable = 'true'; d.id = 'pasted';
        d.style.cssText = 'position:fixed;left:0;bottom:0;width:300px;height:40px;z-index:99999'; document.body.appendChild(d); d.focus();
        window._got = new Promise(ok => d.addEventListener('paste', e => { e.preventDefault(); e.stopPropagation();
            const html = e.clipboardData.getData('text/html'), doc = new DOMParser().parseFromString(html, 'text/html');
            doc.querySelectorAll('style, script, annotation').forEach(n => n.remove());
            const say = s => [...doc.querySelectorAll(s)].map(n => n.textContent.replace(/\\s+/g, ' ').trim());
            ok({types: [...e.clipboardData.types], html, text: e.clipboardData.getData('text/plain').replace(/\\r\\n/g, '\\n'),
                seen: doc.body.textContent, bold: say('strong, b'), italic: say('em, i'), heads: say('h1, h2, h3, h4, h5, h6'),
                bullets: say('ul > li'), steps: say('ol > li'), links: [...doc.querySelectorAll('a')].map(a => [a.textContent, a.getAttribute('href')]),
                pre: [...doc.querySelectorAll('pre')].map(n => n.textContent), pictures: [...doc.querySelectorAll('img')].map(n => n.getAttribute('src')),
                controls: say('button, svg, input, select, [data-copycode], [data-open], .codehd'), rtl: !!doc.querySelector('[dir=rtl]'),
                tables: [...doc.querySelectorAll('table')].map(t => [...t.rows].map(r => [...r.cells].map(c => c.textContent.trim())))});
            d.remove(); }, {once: true})); }""")
    page.keyboard.press("Control+V")
    return page.evaluate("() => window._got")


def _copy(page, sel: str = ".racts010 [data-ra=copy]") -> dict:
    page.evaluate("async () => { await navigator.clipboard.writeText('what was there before'); document.querySelectorAll('.toast').forEach(t => t.remove()); }")
    page.locator(sel).last.click()
    page.wait_for_selector(".toast")
    return _paste(page)


def _copy_markdown(page, label: str) -> dict:
    """The reply's menu, opened from its More button or by a right click on the reply, then Copy as Markdown."""
    more = page.locator(".racts010 [data-ra=more]")
    if more.count():
        more.last.click()
    else:
        page.locator(".msg-ai").last.click(button="right", position={"x": 4, "y": 4})
    page.wait_for_timeout(200)
    names = page.evaluate("() => [...document.querySelectorAll('#ctx .mi')].map(b => b.textContent.trim())")
    assert any(label in n for n in names), f"the reply has no menu with {label!r}: {names}"
    return _copy(page, f"#ctx .mi:has-text({json.dumps(label, ensure_ascii=False)})")


def test_a_copied_reply_pastes_with_its_formatting(page):
    _open(page)
    _reply(page, WORDS)
    got = _copy(page)
    assert "text/html" in got["types"] and "text/plain" in got["types"], got
    assert got["heads"] == ["Sales by region"] and got["bold"] == ["north", "point"] and got["italic"] == ["fast"], got
    assert got["bullets"] == ["first point", "second point"] and got["steps"] == ["step one", "step two"], got
    assert got["links"] == [["the report", "https://example.com/r"]], got
    assert page.errors == [], page.errors


def test_the_plain_text_of_a_copied_reply_has_no_markdown_signs(page):
    _open(page)
    _reply(page, WORDS)
    text = _copy(page)["text"]
    assert not re.search(r"\*\*|^#|\]\(|\*fast\*", text, re.M), text
    lines = [x.strip() for x in text.split("\n") if x.strip()]
    assert lines[0] == "Sales by region" and lines[1].startswith("The north grew fast; see the report"), text
    for want in ("first point", "second point", "step one", "step two"):              # each on its own line
        assert sum(want in x for x in lines) == 1 and not any(want in x and len(x) > len(want) + 4 for x in lines), text
    assert page.errors == [], page.errors


def test_a_table_in_a_copied_reply_pastes_as_a_table(page):
    _open(page)
    _reply(page, TABLE)
    got = _copy(page)
    rows = [["Region", "Sales", "Change"], ["North", "1,200", "+8%"], ["South", "900", "-2%"]]
    assert got["tables"] == [rows], got
    assert "|" not in got["text"] and "---" not in got["text"], got["text"]
    lines = [x.strip() for x in got["text"].split("\n") if x.strip()]
    assert lines == ["Here are the numbers:", *["\t".join(r) for r in rows], "The north leads."], got["text"]      # a sheet splits tabs into cells
    assert page.errors == [], page.errors


def test_code_in_a_copied_reply_is_whole_and_leaves_its_buttons_behind(page):
    _open(page)
    _reply(page, CODE)
    assert page.locator(".msg-ai button").count() >= 2                  # Preview and Copy are in the reply on the page
    got = _copy(page)
    code = '<b class="x">a | b</b>\n  <i>**two**</i>'                   # inside code the signs are the text
    assert [p.strip("\n") for p in got["pre"]] == [code] and got["controls"] == [], got
    assert code in got["text"] and "```" not in got["text"], got["text"]
    for said in (got["seen"], got["text"]):
        assert "Save this:" in said and "Done." in said and "Copy" not in said and "Preview" not in said, said
    assert page.errors == [], page.errors


def test_files_and_pictures_in_a_copied_reply_carry_no_app_address_or_key(page, app):
    """A file name in a reply is a button and a picture comes from the app's own server, with the session's key in its
    address: neither works in another program, and the key must not leave the app."""
    work = Path(app["work"])
    page.route("**/raw?*", lambda r: r.fulfill(status=200, content_type="image/png", body=PNG))
    _open(page)
    _reply(page, f"I saved {work}/report.xlsx for you.\n\n![Sales chart](chart.png)", str(work))
    page.wait_for_function("() => document.querySelector('.msg-ai img.mdimg')?.naturalWidth && document.querySelector('.msg-ai .flink')")
    got = _copy(page)
    assert "text/html" in got["types"] and got["controls"] == [], got
    assert "report.xlsx" in got["seen"] and "report.xlsx" in got["text"] and "![" not in got["text"], got
    key = page.evaluate("() => MP.token")
    assert key and key not in got["html"] + got["text"] and "/raw?" not in got["html"], got
    assert all(p.startswith("data:image/") for p in got["pictures"]), got["pictures"]            # the picture itself, or
    assert got["pictures"] or "Sales chart" in got["seen"], got                                  # its name
    assert page.errors == [], page.errors


def test_maths_and_a_diagram_in_a_copied_reply_are_there_once_and_readable(page):
    _open(page)
    _reply(page, "The energy:\n\n$$E = mc^2$$\n\n```mermaid\ngraph TD; A[Begin] --> B[Finish];\n```\n\nThat is all.")
    page.wait_for_selector(".msg-ai .katex", state="attached", timeout=30000)
    page.wait_for_selector(".msg-ai .mermaid-box.rendered", state="attached", timeout=30000)
    got = _copy(page)
    assert "text/html" in got["types"] and "katex-html" not in got["html"], got
    for said in (got["seen"], got["text"]):
        assert len(re.findall(r"m\s*c", said)) == 1, said               # KaTeX draws a formula twice; it is copied once
        assert "$$" not in said and "```" not in said and "font-family" not in said, said
        assert "The energy:" in said and "That is all." in said, said
    assert "Begin" in got["text"] and "Finish" in got["text"], got["text"]
    assert page.errors == [], page.errors


def test_copy_gives_the_answer_that_is_shown_not_the_newest(page):
    """After Try again the earlier answers can be paged through. Copy always gave the newest one."""
    _open(page)
    _reply(page, "The **new** answer.", older=["The **old** answer."])
    page.click(".ver010 [data-vv='-1']")
    page.wait_for_function("() => /old answer/.test(document.querySelector('.msg-ai').textContent)")
    assert "The old answer." in _copy(page)["text"]
    page.click(".ver010 [data-vv='1']")
    assert "The new answer." in _copy(page)["text"]
    assert page.errors == [], page.errors


def test_copy_as_markdown_is_in_the_menu_of_a_reply(page):
    _open(page)
    _reply(page, WORDS + "\n\n" + TABLE)
    got = _copy_markdown(page, "Copy as Markdown")
    assert got["text"].strip() == WORDS + "\n\n" + TABLE and "text/html" not in got["types"], got      # the source, as text only
    assert page.errors == [], page.errors


@pytest.mark.parametrize("gone", ["window.ClipboardItem = undefined", "navigator.clipboard.write = () => Promise.reject(new DOMException('no', 'NotAllowedError'))"])
def test_without_formatted_copy_the_clean_text_is_still_copied(page, gone):
    """An older system web view has no ClipboardItem, or refuses HTML: the readable text is copied, not the source."""
    _open(page)
    _reply(page, TABLE)
    page.evaluate("() => { " + gone + "; }")
    text = _copy(page)["text"]
    assert "North\t1,200\t+8%" in text and "**" not in text and "|" not in text, text
    assert page.errors == [], page.errors


def test_in_arabic_the_copy_words_are_arabic_and_the_text_keeps_its_direction(page):
    def arabic(route):
        r = route.fetch()
        head, rest = r.text().split(";\n", 1)
        data = json.loads(head.split("=", 1)[1])
        data.update(lang="ar", cur=AR)
        route.fulfill(response=r, body="window.MP_STRINGS = " + json.dumps(data) + ";\n" + rest)
    page.route("**/ui/i18n.js*", arabic)
    page.reload()
    page.wait_for_function("() => window.MP_LANG === 'ar' && typeof S === 'object' && S.settings && S.settings.ready !== undefined", timeout=30000)
    _open(page)
    _reply(page, "النمو في **الشمال** سريع.\n\n| المنطقة | المبيعات |\n|---|---|\n| الشمال | 1200 |")
    got = _copy(page)
    said = page.evaluate("() => [...document.querySelectorAll('.toast')].map(t => t.textContent.trim())")
    assert got["tables"] == [[["المنطقة", "المبيعات"], ["الشمال", "1200"]]] and got["bold"] == ["الشمال"], got
    assert got["rtl"], got["html"]                                      # Word does not work the direction out by itself
    assert said and not re.search(r"[A-Za-z]{3,}", " ".join(said)), said
    md = _copy_markdown(page, AR["shell.copy_markdown"])
    assert "**الشمال**" in md["text"], md
    assert page.errors == [], page.errors


def _side_answer(page):
    _open(page)
    page.route("**/btw", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"answer": TABLE})))
    page.evaluate("async () => { await navigator.clipboard.writeText('what was there before'); runSlash('/btw which region leads'); }")
    page.wait_for_selector(".dlg [data-a='0']")


def test_copy_of_a_side_answer_is_formatted_too(page):
    """/btw answers in a small window with its own Copy: the same source went to the clipboard from there."""
    _side_answer(page)
    page.click(".dlg [data-a='0']")
    page.wait_for_timeout(400)
    got = _paste(page)
    assert got["tables"] and got["tables"][0][1] == ["North", "1,200", "+8%"], got
    assert "**" not in got["text"] and "|" not in got["text"], got["text"]
    assert page.errors == [], page.errors


def test_closing_a_side_answer_leaves_the_clipboard_alone(page):
    """Esc and a click beside the window counted as its Copy button, so closing it replaced what the person had copied."""
    _side_answer(page)
    page.keyboard.press("Escape")
    page.wait_for_selector(".dlg", state="detached")
    page.wait_for_timeout(300)
    assert _paste(page)["text"] == "what was there before"
    assert page.errors == [], page.errors


def test_selecting_a_reply_and_ctrl_c_leaves_app_parts_behind(page, app):
    """The browser's own copy of a selection took the code block's header with it ("html", "Preview", "Copy") and wrote
    the address of each picture, with the session's key in it, into the HTML other programs are given."""
    page.route("**/raw?*", lambda r: r.fulfill(status=200, content_type="image/png", body=PNG))
    _open(page)
    _reply(page, CODE + "\n\n![Sales chart](chart.png)\n\nThe end.", app["work"])
    page.wait_for_function("() => document.querySelector('.msg-ai img.mdimg')?.naturalWidth")
    page.evaluate("() => { document.activeElement?.blur(); getSelection().selectAllChildren(document.querySelector('.msg-ai')); }")
    page.keyboard.press("Control+C")
    page.wait_for_timeout(200)
    got = _paste(page)
    assert "Save this:" in got["text"] and "The end." in got["text"], got["text"]
    assert page.evaluate("() => MP.token") not in got["html"], [p[:60] for p in got["pictures"]]
    assert "Preview" not in got["text"] and "Copy" not in got["text"], got["text"]
    assert page.errors == [], page.errors


def test_the_side_answers_copy_button_works_from_the_keyboard(page):
    _side_answer(page)
    page.focus(".dlg [data-a='0']")
    page.keyboard.press("Enter")
    page.wait_for_selector(".dlg", state="detached")
    page.wait_for_timeout(400)
    assert _paste(page)["tables"], "Enter on Copy only closed the window"
    assert page.errors == [], page.errors


def test_the_plain_text_keeps_what_the_page_shows_nested_lists_numbers_links_and_empty_cells(page):
    """Drawn as any Markdown parser draws it (lists in lists, boxes to tick, a header link, folds), so this holds
    whichever one the app uses."""
    _open(page)
    got = page.evaluate("""h => { const d = document.createElement('div'); d.className = 'msg-ai'; d.innerHTML = h; document.querySelector('#col').append(d); const b = crBuild(d), r = [crPlain(b), crHTML(b)]; d.remove(); return r; }""",
        '<h2>Plan <a aria-hidden="true" href="#plan">#</a></h2><ul><li>one<ul><li>deep</li></ul></li><li><input type="checkbox" checked disabled> done</li></ul>'
        '<ol start="4"><li><p>run</p><pre><code>  a\n    b\n</code></pre></li><li>see <a href="https://example.com/r">the report</a></li></ol>'
        '<table><tr><th style="text-align:right">N</th><th>B</th></tr><tr><td></td><td>x<br>y</td></tr></table><span data-nocopy>Play</span>')
    assert got[0] == "Plan\n\n\u2022 one\n  \u2022 deep\n\u2022 \u2611 done\n\n4. run\n  a\n    b\n5. see the report (https://example.com/r)\n\nN\tB\n\tx y", got[0]
    assert "text-align:right" in got[1].replace(": ", ":") and "Play" not in got[1] and "<input" not in got[1] and 'start="4"' in got[1], got[1]
    assert page.errors == [], page.errors


def test_a_formula_pastes_raised_and_lowered_or_as_its_source_never_as_another_formula(page):
    """Word and Google Docs drop the maths markup and keep its letters: a/2b, or 1 over 2 read as 12, would be wrong."""
    _open(page)
    _reply(page, r"\(\frac{a+b}{2a}x^2\) then \(\begin{pmatrix}1&2\\3&4\end{pmatrix}\) end")
    page.wait_for_selector(".msg-ai .katex", state="attached", timeout=30000)
    got = _copy(page)
    assert "((a + b)/(2a))x2" in got["seen"] and re.search(r"<sup[^>]*>2</sup>", got["html"]), got["html"]
    assert r"\begin{pmatrix}1&2\\3&4\end{pmatrix}" in got["seen"], got["seen"]
    assert r"\frac{a+b}{2a}x^2 then" in got["text"], got["text"]
    assert page.errors == [], page.errors


def test_selecting_everything_copies_the_chat_not_the_app_around_it(page):
    _open(page)
    _reply(page, CODE)
    page.evaluate("() => { document.activeElement?.blur(); getSelection().selectAllChildren(document.body); }")
    page.keyboard.press("Control+C")
    page.wait_for_timeout(200)
    lines = [x for x in _paste(page)["text"].split("\n") if x.strip()]
    assert lines == ["go", "Save this:", '<b class="x">a | b</b>', "  <i>**two**</i>", "Done."], lines
    # inside one code block the browser's own copy stands: the code, line by line
    page.evaluate("() => getSelection().selectAllChildren(document.querySelector('.msg-ai pre code'))")
    page.keyboard.press("Control+C")
    page.wait_for_timeout(200)
    assert _paste(page)["text"].strip("\n") == '<b class="x">a | b</b>\n  <i>**two**</i>'
    assert page.errors == [], page.errors
