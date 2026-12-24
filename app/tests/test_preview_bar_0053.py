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


@pytest.mark.parametrize("width", [760, 1440])
def test_each_answer_of_an_approval_has_its_own_full_width_row(page, width):  # noqa: F811
    """The owner chose rows over buttons side by side (24 December 2026): there is room for "Always allow in ..."."""
    page.set_viewport_size({"width": width, "height": 860})
    got = page.evaluate("""() => { const d = document.createElement('div'); d.className = 'appr';
        d.innerHTML = '<b>Delete a file?</b><div class="acts"><button class="btn primary">Allow just this</button><button class="btn">Always allow in Harbourline cost review</button><button class="btn danger">Deny</button><input class="apnote"></div>';
        document.querySelector('#col').append(d); const w = d.querySelector('.acts').getBoundingClientRect().width;
        const r = [...d.querySelectorAll('.acts > *')].map(e => e.getBoundingClientRect()).map(q => [Math.round(q.top), Math.abs(q.width - w) < 1]); d.remove(); return r; }""")
    assert all(full for _, full in got) and [t for t, _ in got] == sorted({t for t, _ in got}), got
