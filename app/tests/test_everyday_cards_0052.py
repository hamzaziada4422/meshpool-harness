"""Every file a turn made and kept gets a card (swarm brief, B2). Three lists of file types decided it, one after the
other: core/deliver.py DELIVERABLE (the "files" event), its OUT_RX (a file saved outside the chat's folder) and the
page's own PV_CARD_RX, which left out a zip even when the event had it."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness.agent import claims as CL  # noqa: E402
from meshpool_harness.core import deliver as DL  # noqa: E402
from test_wf_ui018 import _fake_chat, app, page  # noqa: E402,F401

NAMES = ["rename.py", "app.js", "Pricing.tsx", "style.css", "run.sh", "q.sql", "analysis.ipynb", "invite.ics", "contact.vcf",
         "email.eml", "subs.srt", "subs.vtt", "folder.tar.gz", "all.7z", "config.yaml", "feed.xml", "paper.tex", "stand.stl",
         "plan.dxf", "data.parquet", "voice.m4a", "clip.webm", "scan.tiff", "Dockerfile", "Makefile", "odd.unknownkind"]
OFFICE = ["template.potx", "macros.pptm"]


def _make(root: Path, name: str) -> Path:
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.suffix in (".potx", ".pptm", ".zip"):
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("[Content_Types].xml", "<Types/>")
    else:
        p.write_bytes(b"x" * 20)
    return p


@pytest.mark.parametrize("name", NAMES + OFFICE)
def test_a_new_file_of_any_kind_is_delivered(tmp_path, name):
    before = DL.snapshot(tmp_path)
    _make(tmp_path, name)
    good, bad = DL.verified(DL.changed_since(before, tmp_path), tmp_path)
    assert [g["path"] for g in good] == [name] and not bad


@pytest.mark.parametrize("name", ["invite.ics", "folder.tar.gz", "rename.py"])
def test_a_file_saved_outside_the_folder_is_delivered_too(tmp_path, name):
    f = _make(tmp_path / "Downloads", name)
    evs = [{"type": "tool_end", "id": "1", "ok": True, "output": f"Saved {f}"}]
    root = tmp_path / "chat"
    root.mkdir()
    good, _ = DL.verified(DL.paths_in_events(evs, root), root)
    assert [g["abs"] for g in good] == [str(f.resolve())]


def test_lock_files_caches_and_folders_the_app_keeps_are_still_no_card(tmp_path):
    before = DL.snapshot(tmp_path)
    for n in ("~$deck.pptx", ".~lock.deck.pptx#", "node_modules/a/index.js", "__pycache__/a.cpython-312.pyc",
              ".meshpool/work/t1/diag.py", ".git/config"):
        _make(tmp_path, n)
    good, bad = DL.verified(DL.changed_since(before, tmp_path), tmp_path)
    assert (good, bad) == ([], [])


def test_two_versions_made_in_one_turn_are_both_the_persons(tmp_path):
    """The look gate (agent/look.py _tidy_scratch) moves the older one out of the folder altogether, to meshpool's own
    data, when the reply names neither."""
    made = [_make(tmp_path, n) for n in ("Letter v1.docx", "Letter v2.docx")]
    assert CL.stray_files(made, "Both letters are ready.", tmp_path) == []


def _cards(page, files):
    _fake_chat(page, "t-everyday", view={"workdir": page.app["work"]})
    return page.evaluate("""files => {
        applyEv({type: "user", text: "Make it", i: 0});
        for (const e of [{type: "assistant", text: "Done.", i: 1}, {type: "files", files, broken: [], missing: [], i: 2},
                         {type: "turn_end", i: 3}]) applyEv(e);
        return {cards: [...document.querySelectorAll('#col .pvcard .pvcm b')].map(b => b.getAttribute('title') || b.textContent),
                text: document.querySelector('#col').innerText};
    }""", files)


def _row(name, **more):
    return {"path": name, "name": name.split("/")[-1], "size": 9, "inside": True, "abs": "/x/" + name, "new": True, **more}


@pytest.mark.parametrize("name", ["Budget.xlsx", "bundle.zip", "folder.tar.gz", "invite.ics", "rename.py", "notes.txt", "data.json", "Dockerfile"])
def test_the_page_draws_a_card_for_every_file_the_server_sent(page, name):  # noqa: F811
    got = _cards(page, [_row(name)])
    assert len(got["cards"]) == 1 and name in got["text"], got
    assert page.errors == [], page.errors


def test_the_page_draws_one_card_for_a_website_with_download_all(page):  # noqa: F811
    site = [f"site/{n}" for n in ("index.html", "style.css", "app.js", "logo.svg")]
    got = _cards(page, [_row("site", main="site/index.html", files=site)])
    assert len(got["cards"]) == 1 and "Download all" in got["text"], got
    assert page.errors == [], page.errors
