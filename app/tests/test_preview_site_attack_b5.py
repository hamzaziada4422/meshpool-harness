"""B5, from the fourth review: a menu in a frame with Arabic names, a page with its own policy and base, and two sites at once."""
from __future__ import annotations

from tests.test_preview_frames_b5 import _settle
from tests.test_preview_site_b5 import (GREEN, _color, _in_frame, _show, _text, _until,  # noqa: F401
                                        app, browser_page, page, proj)
from tests.test_preview_site_more_b5 import _put

H = _text("#h")


def test_a_menu_in_a_frame_with_arabic_names(page, proj):
    _put(proj, "موقع/الرئيسية.html", "<meta charset=utf-8><h1 id=h>الرئيسية</h1><iframe name='محتوى' src='صفحة أ.html'></iframe><iframe src='قائمة.html'></iframe>")
    _put(proj, "موقع/صفحة أ.html", "<meta charset=utf-8><h1 id=h>أ</h1>")
    _put(proj, "موقع/صفحة ب.html", "<meta charset=utf-8><h1 id=h>ب</h1>")
    _put(proj, "موقع/قائمة.html", "<meta charset=utf-8><h1 id=h>قائمة</h1><a id=a target='محتوى' href='صفحة ب.html'>ب</a>")
    _show(page, proj, "موقع/الرئيسية.html")
    assert _settle(page, ["أ", "قائمة"]) == ["أ", "قائمة"]
    page.query_selector("#pvStage .pv-frame").content_frame().child_frames[1].click("#a")
    assert _settle(page, ["ب", "قائمة"]) == ["ب", "قائمة"]


def test_a_page_with_its_own_policy_and_base(page, proj):
    _put(proj, "csp/index.html", "<!doctype html><meta http-equiv=content-security-policy content=\"default-src 'self'\"><base href='/'>"
                                 "<link rel=stylesheet href=s.css><h1 id=h>x</h1><script src=a.js></script>")
    _put(proj, "csp/a.js", "document.querySelector('#h').textContent = 'ran ' + document.scripts.length + document.compatMode")
    _put(proj, "csp/s.css", f"h1 {{ color: {GREEN} }}")
    _show(page, proj, "csp/index.html")
    assert _until(page, H, "ran 1CSS1Compat") == "ran 1CSS1Compat"      # the page finds its own script only, and its doctype still counts
    assert _until(page, _color("#h"), GREEN) == GREEN


def test_one_site_does_not_get_the_files_of_another(page, proj):
    _put(proj, "one/index.html", "<h1 id=h>One</h1>")
    _put(proj, "two/index.html", "<h1 id=h>Two</h1><script>fetch('../one/index.html').then(r => r.ok, () => false)"
                                 ".then(ok => { document.querySelector('#h').textContent = 'got it: ' + ok; })</script>")
    _show(page, proj, "one/index.html")
    assert _until(page, H, "One") == "One"
    _show(page, proj, "two/index.html")
    assert _until(page, H, "got it: false") == "got it: false"
