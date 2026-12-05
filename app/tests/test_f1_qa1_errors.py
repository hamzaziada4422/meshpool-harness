"""qa1-013: a model that cannot be reached is described in plain words (no address or port) and the wait ends, with a way
to try again. Port 9019 (nothing listens there on purpose)."""
from __future__ import annotations

import pytest

from f1_support import App, new_page, shot, sync_api


@pytest.fixture(scope="module")
def dead_app(tmp_path_factory):
    a = App(tmp_path_factory.mktemp("f1dead"), 9024, None, base_url="http://127.0.0.1:9019/v1",
            extra_env={"MH_RECOVER_MIN": "0.2", "MH_STREAM": "0"})
    yield a
    a.stop()


def test_unreachable_model_is_plain_and_stops_waiting(dead_app):
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, dead_app)
        pg.fill("#input", "Summarise the quarter in two lines.")
        pg.keyboard.press("Enter")
        pg.wait_for_function("() => document.body.innerText.includes(\"Can't reach\") || document.body.innerText.includes('not answering')", timeout=60000)
        seen = pg.inner_text("#col")
        assert "127.0.0.1" not in seen and ":9019" not in seen, seen
        # the wait is bounded: it ends with a message that says so and a way to go again
        pg.wait_for_function("() => document.body.innerText.includes('stopped waiting')", timeout=90000)
        final = pg.inner_text("#col")
        shot(pg, "qa1-013_after")
        assert "127.0.0.1" not in final and "Try again" in pg.inner_text("body"), final
        b.close()
