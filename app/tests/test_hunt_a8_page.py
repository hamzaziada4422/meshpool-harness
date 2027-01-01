"""Found in use, 1 January 2027, eighth round, on the page: the question before Undo, the Scheduled tasks page. Stand-ins, no network.
A8_PICS=folder keeps the pictures; MH_TEST_UI_LANG=ar draws the Arabic page."""
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hunt_a8 import _undo  # noqa: E402
from test_ui_bugs018 import _fake_chat, app, page  # noqa: E402,F401 - fixtures

ARABIC = os.environ.get("MH_TEST_UI_LANG") == "ar"


def _picture(page, name):  # noqa: F811
    if os.environ.get("A8_PICS"):
        page.screenshot(path=f"{os.environ['A8_PICS']}/{name}{'-ar' if ARABIC else ''}.png")


def test_the_undo_dialog_names_first_what_needs_a_look(page, tmp_path):  # noqa: F811
    from meshpool_harness.ui import agent_api as A
    _, cp = _undo(tmp_path, ["~$Plan.pptx"], n=60)
    plan = cp.revert_to_before(1, dry=True)
    _fake_chat(page)
    page.route("**/undo_plan", lambda r: r.fulfill(json={**plan, "words": A.undo_words(plan)}))
    page.evaluate("() => { undoTurn(1); }")
    page.wait_for_selector(".asklist")
    said = page.evaluate("[...document.querySelectorAll('.asklist li')].map(x => x.innerText.replace(/[\\u2066-\\u2069\\u200e\\u200f]/g, ''))")
    _picture(page, "undo")
    assert "Plan.pptx" in said[0] and "Letter 07.docx" in said[1] and len(said) == 9 and page.errors == []
    if not ARABIC:
        assert said[0] == "Plan.pptx goes back to how it was before. It looks open in another program. Close it first, or its next save brings the change back."
        assert said[1] == "Letter 07.docx stays as it is, because it changed after this reply"


# ---------- Scheduled tasks ----------------------------------------------------------------------------------------------------
TASKS = {"tasks": [{"id": "a", "name": "Invoices", "prompt": "List the unpaid invoices.", "enabled": True, "status": "Active", "schedule": "every day at 07:30, next Fri 1 January 07:30", "running": False,
                    "unread": False, "error": "", "invalid": "", "skipped": "", "project": "Supplier invoices of the whole group 2026, all offices", "folder": "/work/si", "last_thread": ""},
                   {"id": "b", "name": "Rota", "prompt": "Check next week's rota for gaps.", "enabled": True, "status": "Active", "schedule": "every weekday at 18:00, next Mon 4 January 18:00", "running": True,
                    "unread": False, "error": "the model key was refused, so the run did not begin", "invalid": "", "skipped": "", "project": "Rota", "folder": "/work/r", "last_thread": "x"}], "templates": [], "problem": ""}


def _tasks(page, now):  # noqa: F811
    page.route(re.compile(r"/api/hub/scheduled(\?.*)?$"), lambda r: r.fulfill(json=now[0]))
    page.evaluate("() => { goPage('scheduled'); }")
    page.wait_for_selector(".gcard.task")


@pytest.mark.parametrize("width", [1280, 683])
def test_the_folder_of_a_task_stands_in_a_line_of_its_own(page, width):  # noqa: F811
    """Found in use 3.2-h2: it lay over "next Fri ..." and over "Running now"."""
    page.set_viewport_size({"width": width, "height": 700})
    _tasks(page, [TASKS])
    _picture(page, f"tasks-{width}")
    over = page.evaluate("""[...document.querySelectorAll('.gcard.task')].flatMap(c => { const k = c.querySelector('.gchip').getBoundingClientRect(), box = c.getBoundingClientRect();
        const r = document.createRange();
        return [...c.querySelectorAll('.gt > :not(.gchip), .more')].filter(x => { r.selectNodeContents(x); return [...r.getClientRects()].some(b => b.bottom > k.top + 1 && b.top < k.bottom - 1 && b.right > k.left && b.left < k.right); }).map(x => x.innerText)
          .concat(k.bottom > box.bottom || k.left < box.left || k.right > box.right ? ['outside the card'] : []); })""")
    assert over == [] and page.errors == []


@pytest.mark.parametrize("size", [(683, 384), (1280, 500)])
def test_a_field_of_new_task_that_gets_the_focus_stands_above_the_buttons(page, size):  # noqa: F811
    """Found in use 5.1-h3: in a small window "Repeat" and "Time" lay under Cancel and Create task, and the keys changed them unseen."""
    page.set_viewport_size({"width": size[0], "height": size[1]})
    _tasks(page, [TASKS])
    page.focus("#tkNew")
    page.keyboard.press("Enter")
    page.wait_for_selector(".dlg #tkName")
    page.focus("#tkName")
    seen = {}
    for _ in range(14):                                     # the hours, the minutes and AM or PM are three stops
        page.keyboard.press("Tab")
        k, free = page.evaluate("""() => { const f = document.activeElement, b = f.getBoundingClientRect(), row = f.closest('.dlg').querySelector(':scope > .row:last-child'), box = f.closest('.dlg').getBoundingClientRect();
            return [f.id || f.dataset.a, row.contains(f) || b.bottom <= row.getBoundingClientRect().top + 1 && b.top >= box.top - 1]; }""")
        seen[k] = seen.get(k, True) and free
        if k == "tkTime":
            _picture(page, f"newtask-{size[0]}")
    assert {"tkPrompt", "tkWhen", "tkTime", "tkKind", "tkFolder", "tkSkip", "tkChange"} <= set(seen)
    assert [k for k, free in seen.items() if not free] == [] and page.errors == []
