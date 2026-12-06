"""Temporary folders are removed again: the quality-bar grade's slide pictures when the grade ends, sub-agents' empty
folder when they finish, and the folders made for one job (review pictures, view pictures, a learned look) or for
the whole process (schema copies, the private icon cache) when the process exits, and short-lived ones after a few
hours in a long-running app. tempfile.mkdtemp() alone left every one behind for good."""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from meshpool_harness import tempdirs

APP = Path(__file__).resolve().parents[1]


def test_folders_are_removed_at_exit(monkeypatch):
    monkeypatch.setattr(tempdirs, "_MADE", [])
    monkeypatch.setattr(tempdirs, "_SHORT", {})
    a, b = tempdirs.until_exit("t_a_"), tempdirs.short_lived("t_b_")
    (Path(a) / "x.png").write_bytes(b"x")
    assert os.path.isdir(a) and os.path.isdir(b)
    tempdirs._cleanup()
    assert not os.path.exists(a) and not os.path.exists(b)


def test_old_short_lived_folders_go_when_new_ones_are_made(monkeypatch):
    monkeypatch.setattr(tempdirs, "_MADE", [])
    monkeypatch.setattr(tempdirs, "_SHORT", {})
    now = [1000.0]
    monkeypatch.setattr(tempdirs.time, "monotonic", lambda: now[0])
    old = tempdirs.short_lived("t_old_")
    keep = tempdirs.until_exit("t_keep_")                 # a per-process folder is never aged out
    now[0] += tempdirs.TTL + 1
    new = tempdirs.short_lived("t_new_")
    assert not os.path.exists(old) and os.path.isdir(new) and os.path.isdir(keep)
    tempdirs._cleanup()


def test_the_bar_grade_removes_its_slide_pictures(monkeypatch, tmp_path):
    from meshpool_harness.ui import deckbar_api as D
    from engines.forge import review as RV
    seen = []

    def grade(path, slides=None, out_dir=None, rules=None):
        (Path(out_dir) / "slide-1.png").write_bytes(b"x")
        seen.append(out_dir)
        return {"status": "not_run", "error": "no reference pages"}
    monkeypatch.setattr(RV, "grade_deck", grade)
    monkeypatch.setattr(D, "_slides_json", lambda p: None)
    monkeypatch.setattr(D, "_rules", lambda: {})
    D._grade_job("k-temp-test", tmp_path / "deck.pptx")
    assert seen and not os.path.exists(seen[0])
    with D._LOCK:
        D._JOBS.pop("k-temp-test", None)


@pytest.mark.parametrize("rel", ["engines/forge/review.py", "meshpool_harness/view.py", "engines/forge/engine.py",
                                 "engines/forge/ooxml_check.py", "engines/icons/__init__.py",
                                 "meshpool_harness/ui/deckbar_api.py"])
def test_no_folder_is_made_that_nothing_removes(rel):
    s = (APP / rel).read_text(encoding="utf-8")
    assert "mkdtemp(" not in s, rel


def test_sub_agents_without_a_project_remove_their_empty_folder():
    s = (APP / "meshpool_harness/assistant.py").read_text(encoding="utf-8")
    i = s.index("def run_subtasks")
    body = s[i:s.index("\ndef ", i + 1)]
    assert re.search(r'root = scratch = tempfile\.mkdtemp\(prefix="meshpool-sub-"\)', body)
    fin = body[body.index('halted["done"] = True'):]
    assert "shutil.rmtree(scratch" in fin
