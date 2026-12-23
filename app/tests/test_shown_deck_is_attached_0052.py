"""0.0.52, the owner's chat: "show me the deck as is" was answered with five pictures of a deck from another chat's folder
and no file ("It didn't even output a file. Just give me images."). A reply that shows or names a deck gets its card."""
import json
import threading
import time
import zipfile
from pathlib import Path

import pytest

from meshpool_harness import project_store as PS
from meshpool_harness.core import deliver as DL
from meshpool_harness.ui import agent_api as A

NAME = "water_cycle_mckinsey.pptx"
PICTURES = f"Below is the deck that already exists.\n\n**{NAME}** (5 slides)\n\n![Slide 1](preview/slide-01.png)\nSlide 1: the cover."


def _office(p: Path) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
    return p


@pytest.fixture
def chat(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "Application Support" / "meshpool"))
    root = PS.chats_root() / "4831281d80a5"
    root.mkdir(parents=True)
    return root


def _turn(root, asked, reply, steps=()):
    s = A.Session.__new__(A.Session)
    sent = []
    s.__dict__.update(lock=threading.RLock(), workdir=str(root), _turn_t0=time.time(), _fs_mark=DL.snapshot(root), id="t",
                      events=[{"type": "user", "text": asked}, *steps, {"type": "assistant", "text": reply}])
    s.emit = sent.append
    s.attachments_dir = lambda: root / "none"
    s._deliver_files()
    return [f for e in sent if e["type"] == "files" for f in e["files"]], [m for e in sent for m in e.get("missing") or []]


def test_pictures_of_a_deck_in_another_chats_folder_bring_the_deck(chat):
    deck = _office(PS.chats_root() / "4b96a5bcf150" / NAME)
    step = {"type": "tool_end", "id": "1", "ok": True, "output": f"found one file: {deck}"}
    files, missing = _turn(chat, "show me the deck as is", PICTURES, [step])
    assert [f["abs"] for f in files] == [str(deck.resolve())] and not missing


def test_the_deck_is_found_when_no_step_kept_its_path(chat):
    deck = _office(PS.chats_root() / "4b96a5bcf150" / NAME)
    files, _ = _turn(chat, "ok", PICTURES)
    assert [f["abs"] for f in files] == [str(deck.resolve())]


def test_asking_where_an_earlier_file_is_gives_it_again(chat):
    _office(chat / "Q3 review.xlsx")
    files, _ = _turn(chat, "where is the workbook?", "It is saved as Q3 review.xlsx in this chat's folder.")
    assert [f["path"] for f in files] == ["Q3 review.xlsx"]


def test_a_file_only_mentioned_gets_no_card(chat):
    _office(chat / "brief.docx")
    files, _ = _turn(chat, "What is our margin?", "It was 41% in 2025, according to brief.docx.")
    assert files == []


def test_another_folders_file_no_step_named_is_not_looked_for(tmp_path):
    root = tmp_path / "work"
    root.mkdir()
    _office(tmp_path / "private" / NAME)
    assert DL.shown([], PICTURES, root, "show me the deck") == []


def test_a_name_with_glob_marks_does_not_break_the_turn(chat):
    json.dumps(DL.shown([], "![x](a.png) see a?b.pptx", chat, "show it"))
