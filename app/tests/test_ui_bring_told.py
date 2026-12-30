"""What is wrong with a file is told to the person, in the chat, by the app: a locked, cut-off, misnamed, empty or very long
file gave a note only the model could read. One plain sentence a file, still there after a restart; a good file says nothing."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sync_api = pytest.importorskip("playwright.sync_api")

from tests import bring_files as BF  # noqa: E402
from ui_rig import rig_fixture  # noqa: E402

rig = rig_fixture("bringtold", {"MH_VISION": "0"})
TECH = re.compile(r"\b\w+(?:Error|Exception|Found)\b|/tmp/|\.meshpool")


def _files(folder: Path) -> dict:
    f = BF.make(folder, "locked", "cut", "misnamed", "empty_word", "scan")
    f["long"] = folder / "data book.pdf"
    BF.contract(f["long"], 200, text=BF.MEMO)
    return f


def _attach(pg, *files):
    pg.evaluate("() => { document.getElementById('pick')?.remove(); const i = document.createElement('input'); i.type = 'file'; i.multiple = true; "
                "i.id = 'pick'; i.style.display = 'none'; document.body.append(i); }")
    pg.set_input_files("#pick", [str(f) for f in files])
    pg.evaluate("() => addAttachments([...document.getElementById('pick').files])")
    pg.wait_for_function("n => S.attachments.length === n", arg=len(files))


def _lines(pg, name: str) -> list[str]:
    """What the chat shows about this file, without its chip and without the model's own words."""
    text = pg.evaluate("() => { const c = document.querySelector('#col').cloneNode(true); c.querySelectorAll('.flink, .msg-ai, .md').forEach(x => x.remove()); return c.innerText; }")
    return [ln for ln in text.splitlines() if name in ln and ln.strip() != name]


WANT = {"locked": "password", "cut": "damaged|download|cut off", "misnamed": "PDF", "empty_word": "no text|empty|nothing", "scan": "scan|picture", "long": "80"}


def test_each_file_with_something_wrong_gets_one_sentence_and_keeps_it(rig, tmp_path):
    f = _files(tmp_path)
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        _attach(pg, *f.values())
        cid = rig.say(pg, "What is in these?")
        missing = {k for k, p in f.items() if len(_lines(pg, p.name)) != 1 or not re.search(WANT[k], _lines(pg, p.name)[0], re.I)}
        assert not missing, {k: _lines(pg, f[k].name) for k in missing}
        assert not any(TECH.search(x) for p in f.values() for x in _lines(pg, p.name))
        rig.say(pg, "And the first one?")
        assert all(len(_lines(pg, p.name)) == 1 for p in f.values())                    # not said again in a follow-up
        pg.context.browser.close()
        rig.restart()
        pg = rig.page(pw)
        pg.evaluate("id => openThread(id)", cid)
        pg.wait_for_function("() => document.querySelector('#col')?.innerText.includes('What is in these?')")
        assert all(len(_lines(pg, p.name)) == 1 for p in f.values())
        pg.context.browser.close()


def test_good_files_say_nothing(rig, tmp_path):
    f = BF.right(tmp_path)
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        _attach(pg, *(f[k] for k in ("word", "macro_word", "book", "deck", "pk_csv", "landscape")))
        rig.say(pg, "What is in these?")
        assert not [x for k in ("word", "macro_word", "book", "deck", "pk_csv", "landscape") for x in _lines(pg, f[k].name)]
        pg.context.browser.close()
