"""B5, from the independent review: more ways a person meets a website of several files in the preview. The app, the
project and the helpers are those of test_preview_site_b5."""
from __future__ import annotations

from tests.test_preview_site_b5 import (BLUE, GREEN, _color, _in_frame, _show, _text, _until,  # noqa: F401
                                        app, browser_page, page, proj)


def _put(root, rel, text):
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    return f


def test_a_site_with_arabic_folders_and_links_works_on_every_page(page, proj):
    _put(proj, "موقع/الرئيسية.html", '<html dir="rtl"><meta charset="utf-8"><link rel="stylesheet" href="أنماط/نمط.css">'
                                     '<h1 id="h">متجر</h1><a id="n" href="صفحات/عن.html">عن</a>')
    _put(proj, "موقع/أنماط/نمط.css", f"h1 {{ color: {GREEN}; }}")
    _put(proj, "موقع/صفحات/عن.html", '<meta charset="utf-8"><link rel="stylesheet" href="../أنماط/نمط.css"><h1 id="h">عن الشركة</h1>')
    _show(page, proj, "موقع/الرئيسية.html")
    assert _until(page, _color("#h"), GREEN) == GREEN
    _in_frame(page, "() => { document.querySelector('#n').click(); }")
    assert _until(page, _text("#h"), "عن الشركة") == "عن الشركة"
    assert _until(page, _color("#h"), GREEN) == GREEN


def test_two_windows_with_two_sites_each_follow_their_own_files(app, page, proj):
    for k in ("one", "two"):
        _put(proj, f"{k}/index.html", f'<link rel="stylesheet" href="s.css"><h1 id="h">{k}</h1>')
        _put(proj, f"{k}/s.css", "h1 { color: black; }")
    other = page.context.new_page()
    try:
        other.goto(app["base"] + "/")
        other.wait_for_function("() => typeof S === 'object' && S.booted", timeout=30000)
        assert _show(page, proj, "one/index.html") != _show(other, proj, "two/index.html")
        assert _until(page, _text("#h"), "one") == "one" and _until(other, _text("#h"), "two") == "two"
        _put(proj, "one/s.css", f"h1 {{ color: {GREEN}; }}")
        _put(proj, "two/s.css", f"h1 {{ color: {BLUE}; }}")
        assert _until(page, _color("#h"), GREEN, 15) == GREEN
        assert _until(other, _color("#h"), BLUE, 15) == BLUE
    finally:
        other.close()


def test_a_page_edited_in_the_app_still_follows_its_stylesheet(page, proj):
    html = '<link rel="stylesheet" href="s.css"><h1 id="h">{}</h1>'
    _put(proj, "ed/index.html", html.format("First"))
    _put(proj, "ed/s.css", "h1 { color: black; }")
    _show(page, proj, "ed/index.html")
    assert _until(page, _text("#h"), "First") == "First"
    page.click("#pvAlt")
    page.wait_for_selector("#edTa", timeout=15000)
    page.fill("#edTa", html.format("Second"))
    page.click("#edSave")
    page.wait_for_function("() => !EDX.dirty && !EDX.saving", timeout=15000)
    page.click("#pvAlt")
    assert _until(page, _text("#h"), "Second") == "Second"
    _put(proj, "ed/s.css", f"h1 {{ color: {GREEN}; }}")
    assert _until(page, _color("#h"), GREEN, 15) == GREEN


def test_a_page_deleted_for_a_moment_stays_and_comes_back_new(page, proj):
    """Some programs save by deleting the file and writing it again."""
    f = _put(proj, "gone/index.html", '<h1 id="h">Before</h1>')
    _show(page, proj, "gone/index.html")
    assert _until(page, _text("#h"), "Before") == "Before"
    f.unlink()
    page.wait_for_timeout(3000)
    assert _in_frame(page, _text("#h")) == "Before"
    _put(proj, "gone/index.html", '<h1 id="h">After</h1>')
    assert _until(page, _text("#h"), "After", 15) == "After"


def test_a_search_form_of_the_site_sends_its_words_to_the_page(page, proj):
    _put(proj, "form/index.html", '<h1 id="h"></h1><form><input name="q" value="1"><button id="b">Go</button></form>'
                                  "<script>document.querySelector('#h').textContent = 'q' + location.search</script>")
    _show(page, proj, "form/index.html")
    assert _until(page, _text("#h"), "q") == "q"
    _in_frame(page, "() => { document.querySelector('#b').click(); }")
    assert _until(page, _text("#h"), "q?q=1") == "q?q=1"
