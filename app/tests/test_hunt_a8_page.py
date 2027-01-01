"""Found in use, 1 January 2027, eighth round, on the page: the question before Undo. Stand-ins, no network.
A8_PICS=folder keeps the pictures; MH_TEST_UI_LANG=ar draws the Arabic page."""
import os
import sys
from pathlib import Path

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
