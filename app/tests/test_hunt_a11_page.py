"""Found in use, 1 January 2027, eleventh round, on the page. Stand-ins, no network."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ux018 import _fake_chat, app, page, sync_api  # noqa: E402,F401 - fixtures

pytest.importorskip("playwright.sync_api")


# ---------- Stop while a script saves over a good file -------------------------------------------------------------------
def test_the_line_about_a_cut_off_file_names_undo_only_when_it_helps(page):  # noqa: F811
    _fake_chat(page)
    why = "it is not a valid Office file"
    said = page.evaluate("""rows => { applyEv({type: 'user', text: 'add the VAT', i: 1}); applyEv({type: 'interrupted', text: 'Stopped. Send a message to continue.', i: 2});
        return rows.map((broken, n) => { applyEv({type: 'files', files: [], broken, missing: [], i: 3 + n}); return [...document.querySelectorAll('#col .note.warn')].pop().innerText; }); }""",
                         [[{"path": "a/Jobs 2026.xlsx", "why": why, "kept": True}, {"path": "New.xlsx", "why": why}], [{"path": "New.xlsx", "why": why}]])
    assert said == [f"This did not come out right: Jobs 2026.xlsx ({why}), New.xlsx ({why}). The version of Jobs 2026.xlsx from before this reply is kept. "
                    "Undo under this reply brings it back.", f"This did not come out right: New.xlsx ({why})."]
    assert page.errors == []
