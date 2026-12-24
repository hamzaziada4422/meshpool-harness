"""The preview's bar keeps every button inside it, at each width and for each kind of file (24 December 2026: with the new
words in it the cross stood past the edge of the window)."""
import pytest

from test_ui_bugs018 import app, page  # noqa: F401 - fixtures


@pytest.mark.parametrize("width", [1024, 1280, 1440, 1920])
@pytest.mark.parametrize("name,web", [("Growth plan for the board.pptx", False), ("Savings dashboard.html", True)])
def test_every_button_of_the_bar_is_inside_it(page, width, name, web):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 860})
    out = page.evaluate("""([name, web]) => { PVX.root = '/x'; PVX.path = name; PVX.open = true; pvShell(name, 'Deck, 12 slides');
        if (web) { document.querySelector('#pvSeg').hidden = false; const a = document.querySelector('#pvAlt'); a.hidden = false; a.textContent = 'Edit'; }
        paneLayout(); const bar = document.querySelector('.pv-bar'), b = bar.getBoundingClientRect();
        const r = [...bar.children].filter(e => e.offsetWidth && !e.classList.contains('sp')).map(e => [e.id || e.className, e.getBoundingClientRect()])
            .filter(([, q]) => q.left < b.left - 1 || q.right > Math.min(b.right, innerWidth) + 1).map(([n]) => n);
        const close = !!document.querySelector('#pvClose').offsetWidth; closePreview(true); return {r, close, w: b.width}; }""", [name, web])
    assert out["r"] == [] and out["close"], out
