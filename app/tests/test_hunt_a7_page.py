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


def test_the_name_of_an_attached_file_opens_it(chat):
    page, runs, work, box = chat  # noqa: F811
    for n in NAMES[:3]:
        assert page.evaluate(OPENED, [f"The figure is in [{n}](<{n}>).", ""]) == [runs, f"_uploads/chat-{CID}/{n}"], n
    assert page.evaluate(OPENED, ["See [it](both.csv).", ""]) == [work, "both.csv"]                  # the folder's own file wins
    assert page.evaluate(OPENED, ["See [it](never.csv).", ""]) == [work, "never.csv"]                # and "it is gone" is said as before
    assert page.evaluate(OPENED, ["See [it](gone.csv).", ""]) == [runs, f"_uploads/chat-{CID}/gone.csv"]
    page.evaluate("() => { S.cur.id = 'another-chat'; }")
    assert page.evaluate(OPENED, ["See [it](<Till report.csv>).", ""]) == [work, "Till report.csv"]   # never what another chat was given
    assert page.errors == [], page.errors


def test_the_corrected_file_opens_and_not_the_attachment_it_was_made_from(chat):
    page, runs, work, box = chat  # noqa: F811
    n, link = NAMES[0], "I saved the corrected [Till report.csv](<Till report.csv>)."
    (Path(work) / "out").mkdir(exist_ok=True)
    (Path(work) / "out" / n).write_text("a,b\n9,9\n")
    card = "f => { const e = {type: 'files', files: [{path: f[0], inside: true, new: f[1]}], broken: [], missing: [], i: 8}; S.cur.log.push(e); applyEv(e); }"
    page.evaluate(card, ["out/Other.csv", True])
    page.evaluate(card, [f"out/{n}", False])                                                         # only shown, not made by the chat
    assert page.evaluate(OPENED, [link, ""]) == [runs, f"_uploads/chat-{CID}/{n}"]
    page.evaluate(card, [f"out/{n}", True])
    assert page.evaluate(OPENED, [link, ""]) == [work, f"out/{n}"]
    assert page.evaluate(OPENED, [f"The figure is in [{NAMES[1]}](<{NAMES[1]}>).", ""]) == [runs, f"_uploads/chat-{CID}/{NAMES[1]}"]
    assert page.errors == [], page.errors


def test_a_link_by_its_full_path_to_an_attached_file_is_a_link(chat):
    page, runs, work, box = chat  # noqa: F811
    for n in NAMES[:2]:
        for to in (f"<{box / n}>", quote(str(box / n)), f"{box / n}", f"<{box / n}#page=149>", "file://" + quote(str(box / n))):
            assert page.evaluate(OPENED, [f"See [the report]({to}).", ""]) == [runs, f"_uploads/chat-{CID}/{n}"], to
    for to in (str(box / NAMES[0]).replace(CID, "20261231-211731-ffff"), "/etc/hosts.csv", f"{box}/../chat-x/a.csv"):
        assert "[the report]" in page.evaluate(OPENED, [f"See [the report](<{to}>).", ""]), to
    assert page.errors == [], page.errors


def test_a_plan_is_not_followed_by_make_it_now(chat):
    page, *_ = chat  # noqa: F811
    lost = """plan => { applyEv({type: 'user', text: 'Make a checklist', plan, i: 20}); applyEv({type: 'assistant', text: 'Saved as `Call list.docx`.', i: 21});
        applyEv({type: 'files', files: [], broken: [], missing: ['Call list.docx'], i: 22}); return S.cur.lost.length + ' ' + document.querySelectorAll('#col .lost, #col .filelost').length; }"""
    with_plan, without = page.evaluate(lost, True), page.evaluate(lost, False)
    text = page.evaluate("() => document.querySelector('#col').innerText")
    assert text.count("Make it now") == 1, (with_plan, without, text)
    assert page.errors == [], page.errors
