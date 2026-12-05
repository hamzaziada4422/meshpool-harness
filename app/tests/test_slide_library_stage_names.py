"""Staging keeps letters of every language and never lets two chosen files overwrite each other (Q2-009)."""
from pathlib import Path

from meshpool_harness import config as C
from meshpool_harness import slide_library as S


def test_arabic_names_are_kept_and_distinct(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "home", lambda: tmp_path)
    a = S.stage("b1", "تقرير.pptx", b"A")
    b = S.stage("b1", "ميزان.pptx", b"B")
    assert a["name"] == "تقرير.pptx" and b["name"] == "ميزان.pptx"
    assert len(list(Path(a["folder"]).iterdir())) == 2


def test_same_name_different_content_gets_a_hash_suffix(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "home", lambda: tmp_path)
    a = S.stage("b2", "تقرير.pptx", b"A")
    b = S.stage("b2", "تقرير.pptx", b"B")
    c = S.stage("b2", "تقرير.pptx", b"A")                    # the same file again is not a second copy
    assert a["name"] != b["name"] and c["name"] == a["name"]
    assert b["name"].startswith("تقرير-") and b["name"].endswith(".pptx")
    assert len(list(Path(a["folder"]).iterdir())) == 2


def test_path_parts_and_bad_characters_are_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "home", lambda: tmp_path)
    r = S.stage("b3", "../../x/deck: Q1?.pptx", b"A")
    assert "/" not in r["name"] and ":" not in r["name"] and "?" not in r["name"] and r["name"].endswith(".pptx")
    assert Path(r["folder"], r["name"]).parent == Path(r["folder"])
