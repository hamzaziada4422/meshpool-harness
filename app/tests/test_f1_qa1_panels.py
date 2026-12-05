"""qa1-014 (the slide-library toast does not cover the first message) and qa1-016 (the Progress panel names the folder,
it does not print a path or a chat id). Ports 9020 and 9021."""
from __future__ import annotations

import pytest

from f1_support import App, new_page, shot, sync_api


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    a = App(tmp_path_factory.mktemp("f1panels"), 9021, 9020)
    yield a
    a.stop()


def _panel(pg, env, name):
    data = {"environment": env, "repo": None, "branch": None, "tree": {"files": 0, "added": 0, "removed": 0},
            "context": {"percent": 1, "used": 10, "size": 1000, "source": "x"}, "connectors": {"servers": [], "used": []},
            "background": {"running": [], "finished": 0}, "outputs": [], "state": "idle"}
    return pg.evaluate("""([d, name]) => { const g = document.createElement('div'); g.id = name; g.innerHTML = spHTML(d, null);
      document.body.append(g); return g.innerText; }""", [data, name])


def test_progress_panel_names_the_folder_without_a_path_or_an_id(app):
    with sync_api.sync_playwright() as pg_:
        b, pg = new_page(pg_, app)
        pg.evaluate("() => { S.settings = S.settings || {}; S.cur = S.cur || {}; localStorage.removeItem('mp_dev'); }")
        if not pg.evaluate("() => typeof chatMode === 'function' && chatMode()"):
            pytest.skip("not in chat mode")
        txt = _panel(pg, {"where": "computer", "label": "This computer", "managed": False,
                          "folder": "/tmp/mp-home/chats/3f9a1c7be2d44a10", "name": "3f9a1c7be2d44a10"}, "t1")
        assert "/tmp" not in txt and "3f9a1c7be2d44a10" not in txt and "chats/" not in txt, txt
        assert "own folder" in txt and ("Show in" in txt), txt
        txt2 = _panel(pg, {"where": "computer", "label": "This computer", "managed": False,
                           "folder": "/Users/dana/Deals/Acme lending", "name": "Acme lending"}, "t2")
        assert "Acme lending" in txt2 and "/Users/dana" not in txt2 and "Show in" in txt2, txt2
        shot(pg, "qa1-016_after")
        b.close()


def test_the_slide_library_hint_is_not_a_toast_over_the_first_message(app):
    with sync_api.sync_playwright() as pg_:
        b, pg = new_page(pg_, app)
        pg.evaluate("() => { localStorage.removeItem('mp_slidelib_hint'); S.libEmpty = true; S.libBuiltin = true; }")
        pg.evaluate("() => { try { deckStarterHint('Make a pitch deck from these files'); } catch (e) {} }")
        pg.wait_for_timeout(600)
        assert pg.locator(".toast", has_text="slide library").count() == 0
        b.close()
