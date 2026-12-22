"""The question card and the dropdowns (0.0.22): a question's answers are one list with a radio or checkbox on the left
and the number key on the right; menu rows hover visibly on the menu surface in both themes; native selects share one
chevron. The look itself was checked in screenshots, light and dark; these keep its structure."""
import re
from pathlib import Path

from test_unslop018 import DARK, LIGHT, _block, _css, _rgb, ratio

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
APP_JS = (UI / "app.js").read_text(encoding="utf-8")


def _card_js() -> str:
    return APP_JS.split("function questionCard(ev, add) {", 1)[1].split("\nfunction ", 1)[0]


def test_each_answer_has_a_choice_mark_and_its_number_key():
    js = _card_js()
    assert js.count("${QIND}") == 2                                   # every option and the "Something else" row
    assert js.count('<kbd class="qk">') == 2 and "${QCHECK}" not in js  # the number on the right, no stray tick
    assert 'class="qind"' in APP_JS and "qrec" in js and 'T("ask.all_that_apply")' in js


def test_the_answers_are_one_list_not_a_stack_of_boxes():
    assert "border:1px solid var(--line)" in _block(r"\.qopts", _css("app.css"))
    opt = _block(r"\.qopt", _css("app.css"))
    assert "border:0" in opt and "border-radius:0" in opt
    assert "border-radius:50%" in _block(r"\.qopt \.qind", _css("app.css"))                        # a radio
    assert "border-radius:4px" in _block(r'\.qq\[data-multi="1"\] \.qopt \.qind', _css("app.css"))  # a checkbox
    assert "outline:2px" not in _block(r"\.qopt:focus-visible", _css("app.css"))     # an inset ring, not a box around a box


def test_menu_rows_hover_visibly_on_the_menu_surface_in_both_themes():
    assert re.search(r"\.ctx,\.pop,\.routemenu\{--hover:var\(--hover-raise\)\}", _css("app.css"))
    for theme in (LIGHT, DARK):
        assert ratio(_rgb(theme["--hover-raise"]), _rgb(theme["--raise"])) >= 1.08, (theme["--hover-raise"], theme["--raise"])
    assert "box-shadow:none" in _block(r"\.ctx \.mi:focus-visible", _css("app.css"))


def test_native_selects_share_one_chevron_in_each_theme():
    css = _css("shell.css")
    rule = r"select:not\(\[multiple\]\):not\(\[size\]\)"
    assert "appearance:none" in _block(rule, css) and "%23686868" in _block(rule, css)
    assert css.count("%238e8e94") == 2                                # dark by choice, and dark by the system


# ---------- one highlighted row in a menu, in the real page ------------------------------------------------------------
from test_ux018 import app, page  # noqa: E402,F401  (the app and a page on it)

SHADED = """sel => [...document.querySelectorAll(sel)].filter(e => { const c = getComputedStyle(e).backgroundColor;
    return c !== 'rgba(0, 0, 0, 0)' && c !== 'transparent'; }).length"""


def test_a_hovered_row_and_the_keyboard_row_are_never_shaded_together(page):
    """A searchable list opened with its first row highlighted showed a second shaded row under the pointer. The
    pointer now moves the one highlight the arrow keys move; the same holds in the menus after an arrow key."""
    page.evaluate("""() => listPop({anchor: document.querySelector('#mPill') || document.body, placeholder: 'Search', groups: [{label: 'Recent',
        items: [{label: 'One'}, {label: 'Two'}, {label: 'Three'}]}]})""")
    page.wait_for_selector("#pop .lp-i")
    page.hover("#pop .lp-i >> nth=2")
    page.wait_for_timeout(250)
    assert page.evaluate(SHADED, "#pop .lp-i") == 1
    assert page.evaluate("() => document.querySelectorAll('#pop .lp-i')[2].classList.contains('act')")
    page.keyboard.press("ArrowUp")                     # the keyboard goes on from the row the pointer chose
    page.wait_for_timeout(250)
    assert page.evaluate("() => document.querySelectorAll('#pop .lp-i')[1].classList.contains('act')")
    assert page.evaluate(SHADED, "#pop .lp-i") == 1
    page.keyboard.press("Escape")
    page.evaluate("() => permMenu(document.querySelector('#aPill'))")
    page.wait_for_selector("#ctx .mi")
    page.hover("#ctx .mi.sel")                         # the checked row (it also carries the composer's .sel class)
    page.keyboard.press("ArrowDown")                   # the pointer rests on the first row, the keyboard moves on
    page.wait_for_timeout(250)
    assert page.evaluate(SHADED, "#ctx .mi") == 1
    assert page.errors == [], page.errors
