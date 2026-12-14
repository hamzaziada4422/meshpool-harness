"""Scrolling (0.0.35). The Memory page's long list (more than 150 facts, drawn a screenful at a time): the mouse wheel
reaches the last fact, a scroll keeps the row being edited and the row with the keyboard focus, a pin or an edit
leaves the reader where they were, another tab opens at its top, and leaving the page stops the list's scroll work.
A real app (no model) driven by Playwright; skipped where no Chromium starts."""
from __future__ import annotations

import socket

import pytest

from f1_support import App, new_page, sync_api

N_FACTS = 180          # past MEM_VIRTUAL (150): the list is drawn a screenful at a time


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    a = App(tmp_path_factory.mktemp("scroll35"), _free_port(), None, base_url="http://127.0.0.1:9/v1")
    words = ["Prefers sentence case in headings", "Works on the Larkfield lending model", "Uses metric units",
             "Writes decks for the Ostrava board", "Keeps a weekly status note", "Prefers tables over charts"]
    for i in range(N_FACTS):
        a.api("/api/memory", {"action": "add", "text": f"{words[i % len(words)]} (note {i + 1})"})
    yield a
    a.stop()


def _memory(pg):
    pg.evaluate("() => { MEM.tab = 'memory'; goPage('memory'); }")
    pg.wait_for_function("() => document.querySelector('#memList[data-virt]') && document.querySelector('#memList').style.height", timeout=20000)
    pg.wait_for_timeout(600)


def _wheel_to_end(pg):
    box = pg.locator("#conv").bounding_box()
    pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    for _ in range(60):
        pg.mouse.wheel(0, 900)
        pg.wait_for_timeout(30)
    pg.wait_for_timeout(500)


@pytest.mark.parametrize("size", [(1440, 900), (1024, 640)])
def test_the_wheel_reaches_the_last_fact_and_the_top_bar_stays(app, size):
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, *size)
        _memory(pg)
        _wheel_to_end(pg)
        r = pg.evaluate("""() => { const c = document.querySelector('#conv'), cb = c.getBoundingClientRect();
          const rows = [...document.querySelectorAll('#memList .mem-row')].sort((a, z) => a.getBoundingClientRect().top - z.getBoundingClientRect().top);
          const last = rows[rows.length - 1], lb = last.getBoundingClientRect(), hb = document.querySelector('.mem-health').getBoundingClientRect();
          return {atEnd: c.scrollHeight - c.clientHeight - c.scrollTop, last: last.dataset.id, want: MEM.d.facts[MEM.d.facts.length - 1].id,
                  lastIn: lb.top >= cb.top && lb.bottom <= cb.bottom, healthIn: hb.bottom <= cb.bottom,
                  top: document.querySelector('#topbar').getBoundingClientRect().top, doc: document.scrollingElement.scrollTop}; }""")
        assert r["atEnd"] <= 1, r
        assert r["last"] == r["want"], r                          # the row drawn last is the list's last fact
        assert r["lastIn"] and r["healthIn"], r
        assert r["top"] == 0 and r["doc"] == 0, r                 # the panel scrolled, not the window
        assert not pg.errors, pg.errors
        b.close()


def test_a_scroll_keeps_the_focused_row_and_the_row_being_edited(app):
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1440, 900)
        _memory(pg)
        pg.evaluate("() => { document.querySelector('#conv').scrollTop = document.querySelector('#memList').offsetTop; }")
        pg.wait_for_timeout(300)
        pg.locator("#memList .mem-row").first.focus()
        first = pg.evaluate("() => document.activeElement.dataset.id")
        for _ in range(25):                                       # far enough that the list scrolls several screens' worth of rows
            pg.keyboard.press("ArrowDown")
            pg.wait_for_timeout(40)
        r = pg.evaluate("() => [document.activeElement.classList.contains('mem-row'), document.activeElement.dataset.id, document.querySelector('#conv').scrollTop]")
        assert r[0] and r[1] != first, r
        pg.locator("#memList .mem-text[data-edit]").nth(2).click()
        pg.wait_for_selector(".mem-edit")
        pg.keyboard.press("End")
        pg.keyboard.type(" and more")
        pg.mouse.move(800, 500)
        for _ in range(3):                                        # the edited row scrolls out of view and back
            pg.mouse.wheel(0, 400)
            pg.wait_for_timeout(120)
        for _ in range(3):
            pg.mouse.wheel(0, -400)
            pg.wait_for_timeout(120)
        r = pg.evaluate("() => [document.activeElement.className, document.activeElement.value || '']")
        assert r[0] == "mem-edit" and r[1].endswith(" and more"), r
        pg.keyboard.press("Escape")
        assert not pg.errors, pg.errors
        b.close()


def test_a_pin_keeps_the_place_and_the_list_has_its_height_before_the_place_is_put_back(app):
    """WebKit (the Mac app) cuts a scroll position to the page's height at the moment it is set: the place must be put
    back after the long list has its full height, or every action threw the reader back near the top."""
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1440, 900)
        _memory(pg)
        pg.evaluate("() => { const c = document.querySelector('#conv'); c.scrollTop = document.querySelector('#memList').offsetTop + 4000; }")
        pg.wait_for_timeout(400)
        pg.evaluate("""() => { const c = document.querySelector('#conv'), d = Object.getOwnPropertyDescriptor(Element.prototype, 'scrollTop');
          window.__sets = [];
          Object.defineProperty(c, 'scrollTop', {configurable: true, get() { return d.get.call(this); },
            set(v) { const l = document.querySelector('#memList'); window.__sets.push([v, l ? l.offsetHeight : -1, d.get.call(this)]); d.set.call(this, v); }}); }""")
        y0 = pg.evaluate("() => document.querySelector('#conv').scrollTop")
        row = pg.locator("#memList .mem-row").nth(3)
        rid = row.get_attribute("data-id")
        row.hover()
        pg.locator(f'#memList .mem-row[data-id="{rid}"] [data-pin]').click()
        pg.wait_for_function(f"() => MEM.d.facts.find(f => f.id === '{rid}').pinned", timeout=10000)
        pg.wait_for_timeout(500)
        sets = pg.evaluate("() => window.__sets")
        y1 = pg.evaluate("() => document.querySelector('#conv').scrollTop")
        assert sets, "the place was never put back"
        assert all(h > 4000 for v, h, _ in sets if v > 0), sets   # the list was full height whenever a place was set
        assert abs(y1 - y0) <= 2, (y0, y1)
        b.close()


def test_another_tab_opens_at_its_top_and_leaving_stops_the_list(app):
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1440, 900)
        _memory(pg)
        _wheel_to_end(pg)
        pg.evaluate("() => document.querySelector('[data-mtab=history]').click()")
        pg.wait_for_selector(".mem-hist")
        pg.wait_for_timeout(300)
        assert pg.evaluate("() => document.querySelector('#conv').scrollTop") == 0
        pg.evaluate("() => document.querySelector('[data-mtab=memory]').click()")
        pg.wait_for_selector("#memList[data-virt]")
        pg.wait_for_timeout(300)
        assert pg.evaluate("() => typeof MEM.vOff") == "function"
        pg.evaluate("() => goPage('projects')")
        pg.wait_for_timeout(300)
        pg.evaluate("() => { const c = document.querySelector('#conv'); c.dispatchEvent(new Event('scroll')); }")
        pg.wait_for_timeout(300)
        r = pg.evaluate("() => [MEM.vOff, MEM.vpaint, document.querySelector('#conv').onscroll]")
        assert r == [None, None, None], r
        b.close()


def test_a_sentence_of_the_short_version_scrolls_to_its_fact(app):
    """memScrollTo counted rows only, so a fact under a few category headings landed rows away from it."""
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1440, 900)
        _memory(pg)
        fid = pg.evaluate("() => MEM.d.facts[MEM.d.facts.length - 1].id")
        pg.evaluate(f"() => memScrollTo('{fid}')")
        pg.wait_for_timeout(500)
        r = pg.evaluate(f"""() => {{ const el = document.querySelector('#memList .mem-row[data-id="{fid}"]'); if (!el) return null;
          const b = el.getBoundingClientRect(), c = document.querySelector('#conv').getBoundingClientRect(); return [b.top >= c.top, b.bottom <= c.bottom]; }}""")
        assert r == [True, True], r
        b.close()


def test_a_settings_page_drawn_again_keeps_the_place_and_another_page_opens_at_the_top(app):
    """Every settings page scrolled itself to the top when drawn, so Save at the end of Custom tools (or a library tool
    set up, the developer switch, a sign-in that finished) threw the reader back to the page's start."""
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1024, 640)
        pg.evaluate("() => openSettings('connectors')")
        pg.wait_for_function("() => document.querySelector('#mbody') && document.querySelector('#mbody').scrollHeight > document.querySelector('#mbody').clientHeight + 800", timeout=20000)
        pg.wait_for_timeout(500)
        box = pg.locator("#mbody").bounding_box()
        pg.mouse.move(box["x"] + 200, box["y"] + 200)
        for _ in range(4):
            pg.mouse.wheel(0, 300)
            pg.wait_for_timeout(60)
        pg.wait_for_timeout(300)
        y0 = pg.evaluate("() => document.querySelector('#mbody').scrollTop")
        assert y0 > 600, y0
        pg.evaluate("() => renderSection('connectors')")
        pg.wait_for_timeout(1500)
        assert abs(pg.evaluate("() => document.querySelector('#mbody').scrollTop") - y0) <= 2
        pg.evaluate("() => document.querySelector('[data-sub=skills]').click()")
        pg.wait_for_timeout(1500)
        assert pg.evaluate("() => document.querySelector('#mbody').scrollTop") == 0
        assert not pg.errors, pg.errors
        b.close()
