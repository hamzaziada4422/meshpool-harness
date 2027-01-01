"""Round 7 of the faults found in use, in the real page: the name of an attached file in an answer opens it, a link by its full path
is a link, and a plan that names its file is not followed by "Make it now"."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

import pytest

from tests.test_ui_persona019 import _root
from tests.test_ux018 import _fake_chat, app, page, sync_api  # noqa: F401  (the fixtures start the real server and a browser)

pytest.importorskip("playwright.sync_api")
CID = "20261231-211731-e575"
NAMES = ["Till report.csv", "تقرير المبيعات.csv", "Rabatt 50% neu.csv", "both.csv", "gone.csv"]
OPENED = """async ([text, pick]) => { const was = openPreview; let got = null; window.openPreview = (r, p) => { got = [r, p]; };
    try { applyEv({type: 'assistant', text, i: 9}); const b = S.cur.lastAi.querySelector(pick || '.flink'); if (!b) return S.cur.lastAi.innerText;
      b.click(); for (let i = 0; i < 60 && !got; i++) await new Promise(r => setTimeout(r, 50)); return got; } finally { window.openPreview = was; } }"""


@pytest.fixture
def chat(app, page):  # noqa: F811
    runs, work = Path(app["log"]).parent / "mh" / "runs", Path(app["work"])
    box = runs / "_uploads" / f"chat-{CID}"
    box.mkdir(parents=True, exist_ok=True)
    for n in NAMES[:-1]:
        (box / n).write_text("a,b\n1,2\n", encoding="utf-8")
    (work / "both.csv").write_text("a,b\n3,4\n")
    _fake_chat(page, CID)
    _root(page, str(work))
    page.evaluate("t => applyEv({type: 'user', text: t, i: 1})", "Look at these.\n\nAttached files (in meshpool's attachments for this chat): "
                  + ", ".join(str(box / n) for n in NAMES))
    return page, str(runs), str(work), box


def test_a_plan_is_not_followed_by_make_it_now(chat):
    page, *_ = chat  # noqa: F811
    lost = """plan => { applyEv({type: 'user', text: 'Make a checklist', plan, i: 20}); applyEv({type: 'assistant', text: 'Saved as `Call list.docx`.', i: 21});
        applyEv({type: 'files', files: [], broken: [], missing: ['Call list.docx'], i: 22}); return S.cur.lost.length + ' ' + document.querySelectorAll('#col .lost, #col .filelost').length; }"""
    with_plan, without = page.evaluate(lost, True), page.evaluate(lost, False)
    text = page.evaluate("() => document.querySelector('#col').innerText")
    assert text.count("Make it now") == 1, (with_plan, without, text)
    assert page.errors == [], page.errors
