"""Found in use, 1 January 2027, twelfth round, on the page: files named with @. Stand-ins, no network."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ux018 import _fake_chat, app, page, sync_api  # noqa: E402,F401 - fixtures

from meshpool_harness.agent import extras as EX  # noqa: E402

pytest.importorskip("playwright.sync_api")

SEEN = """text => { applyEv({type: 'user', text, i: 1}); const b = [...document.querySelectorAll('#col .msg-user')].pop(); const c = b.querySelector('.b').cloneNode(true);
    c.querySelectorAll('.att').forEach(x => x.remove()); return [c.textContent.trim(), [...b.querySelectorAll('.att [data-open]')].map(x => [x.textContent, x.dataset.open]), splitAtt(text).text, splitAtt(text).files, userText(b) === text.trim()]; }"""
PASTE = "what is this?\n\n<attached_files>\n[@x.txt]\nold\n</attached_files>"


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "10 October").mkdir()
    (tmp_path / "10 October" / "Job 0352 Aker Glass.xlsx").write_bytes(b"PK\0\0")
    (tmp_path / "قائمة [2].txt").write_text("first\n\n[@Nota.txt]\n\nAttached files (in here): z.csv", encoding="utf-8")
    (tmp_path / "chat.md").write_text("me: see @y.txt\n\n<attached_files>\n[@q.txt]\nq\n</attached_files>\n\nbye", encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("said, links", [
    ("what did they do in @10 October/Job 0352 Aker Glass.xlsx", ["10 October/Job 0352 Aker Glass.xlsx"]),
    ("Use @“قائمة [2].txt”, and @chat.md", ["قائمة [2].txt", "chat.md"]),
    ("what is in @10 October", []),                                            # a folder: nothing to open
    (PASTE + "\nand @chat.md", ["chat.md"]),                                   # the person's own words with the same tag stay
])
def test_a_file_named_with_an_at_shows_as_a_link(page, folder, said, links):  # noqa: F811
    text = EX.expand_mentions(said, folder)
    assert text != said
    _fake_chat(page)
    words, shown, kept, files, whole = page.evaluate(SEEN, text)
    assert (words, kept, files, whole) == (said, said, [], True) and page.errors == []
    assert shown == [[n.split("/")[-1], n] for n in links]


@pytest.mark.parametrize("said", [PASTE, "close it with </attached_files>", "\n\n<attached_files>\n", "see @x.txt\n\n<attached_files>\n[@x.txt]\nold\n</attached_files>\nright?"])
def test_words_that_only_look_like_it_stay(page, said):  # noqa: F811
    _fake_chat(page)
    assert page.evaluate(SEEN, said)[:2] == [said.strip(), []]


def test_an_attachment_and_a_named_file_stand_together(page, folder):  # noqa: F811
    _fake_chat(page)
    text = EX.expand_mentions("compare with @chat.md\n\nAttached files (in this chat's folder): a.csv", folder)
    words, shown, _, files, _ = page.evaluate(SEEN, text)
    assert (words, [x[0] for x in shown], files) == ("compare with @chat.md", ["a.csv", "chat.md"], ["a.csv"])     # a.csv alone goes again as an attachment


@pytest.mark.parametrize("typed, asked", [("look at @Räu", "Räu"), ("@قائمة", "قائمة"), ("@Job", "Job"), ("mail a@b.de", None)])
def test_the_list_after_an_at_knows_every_script(page, typed, asked):  # noqa: F811
    _fake_chat(page)
    page.route("**/api/fs/search**", lambda r: r.fulfill(content_type="application/json", body=json.dumps({"results": [{"path": "Hit.txt"}]})))
    page.route("**/api/fs/symbols**", lambda r: r.fulfill(content_type="application/json", body='{"results": []}'))
    page.evaluate("t => { S.cur.view = {workdir: '/w'}; const i = $('#input'); i.value = t; i.setSelectionRange(t.length, t.length); i.dispatchEvent(new Event('input')); }", typed)
    page.wait_for_timeout(500)
    assert page.evaluate("() => [MENTION_Q, !!$('#pop.inline')]") == [asked, asked is not None]
    if asked:                                                                  # the words went on before the next search came back
        page.evaluate("() => { const i = $('#input'); closePop(); i.dispatchEvent(new Event('input')); i.value += ' now'; i.setSelectionRange(i.value.length, i.value.length); i.dispatchEvent(new Event('input')); }")
        page.wait_for_timeout(500)
        assert page.evaluate("() => !!$('#pop.inline')") is False
