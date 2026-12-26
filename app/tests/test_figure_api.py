"""Task 4, the server's part: a written figure finds its figure in the book, the card says what the book knows, and the figures of a file have their
place on its pages, whole and never guessed."""
from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from meshpool_harness import config as C
from meshpool_harness.ui import figure_api as FIG
from tests.job_record import figure, write_book

FIGS = [figure("Scenarios!C4", "Debt service cover", 1.3099, "x", format="0.00", case="Base", date="2029", made_from=[{"name": "Cash", "text": "$4.91m"}]),
        figure("Scenarios!C7", "Debt service cover", 0.8803, "x", format="0.00", case="Rents fall 30%"),
        figure("Inputs!B4", "Interest rate", 0.08, "%", format="0%", source="Term sheet, page 1", **{"from": "reported"}),
        figure("Inputs!B9", "Margin", 0.08, "%", format="0%", **{"from": "assumed"}),
        figure("Inputs!B3", "Loan", 40, "$m", format="0")]


@pytest.fixture()
def chat(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "runs_dir", lambda: tmp_path / "runs")
    write_book(tmp_path, "c1", figures=FIGS, used=[{"file": "memo.pdf", "where": "p1", "id": "Scenarios!C4", "text": "1.31x"},
                                                   {"file": "memo.pdf", "where": "p1", "id": "Scenarios!C7", "text": "0.88x"}])
    return SimpleNamespace(id="c1")


def test_a_written_figure_finds_its_cell_and_a_doubtful_one_does_not(chat, monkeypatch):
    monkeypatch.setattr(FIG, "_engine", lambda: None)
    said = [{"text": t, "near": ""} for t in ("1.31x", "0.88x", "8%", "$40m", "7.7x")]
    assert FIG.answer(chat, {"op": "find", "said": said})["ids"] == ["Scenarios!C4", "Scenarios!C7", None, "Inputs!B3", None]      # 8% is two figures


def test_the_card_says_what_the_book_knows(chat):
    c = FIG.answer(chat, {"op": "card", "id": "Scenarios!C4"})
    assert (c["case"], c["date"], c["file"], c["from"], c["used"]) == ("Base", "2029", "Model.xlsx", "worked out", ["memo.pdf"]), c
    assert c["text"].startswith("1.31") and c["made_from"] == [{"name": "Cash", "value": "$4.91m"}]
    with pytest.raises(ValueError):
        FIG.answer(chat, {"op": "card", "id": "Gone!A1"})


def test_a_chat_without_a_book_has_none_of_this(chat):
    assert FIG.view(chat)["k"] and FIG.view(SimpleNamespace(id="other")) is None


@pytest.mark.parametrize("page,text,want", [("cover of 11.31x and 1.31x.", "1.31x", 1), ("8.5% then 8%", "8%", 1), ("(1,200) and 1,200.5", "1,200", 1), ("1.31 x", "1.31x", 1),
                                            ("\u221212% or -12%", "-12%", 2)])
def test_a_figure_is_found_whole(page, text, want):
    assert len(FIG._hits(page, text)) == want


def _pdf(path, lines):
    from reportlab.pdfgen.canvas import Canvas
    c = Canvas(str(path), pagesize=(600, 800))
    for i, t in enumerate(lines):
        c.drawString(60, 700 - 100 * i, t)
    c.save()


def test_figures_have_their_place_on_the_page(chat, tmp_path, monkeypatch):
    _pdf(tmp_path / "memo.pdf", ["Cover is 1.31x in the base case.", "In the worst case it drops to 0.88x."])
    monkeypatch.setattr(FIG, "_pdf", lambda root, rel: (tmp_path / rel, "k"))
    got = FIG.answer(chat, {"op": "page", "root": str(tmp_path), "path": "memo.pdf"})["pages"]["0"]
    assert [g["id"] for g in got] == ["Scenarios!C4", "Scenarios!C7"], got
    a, b = got
    assert 0.1 < a["x"] < 0.3 and 0.10 < a["y"] < 0.13 and 0.23 < b["y"] < 0.26, got
    assert all(g["top"] <= g["y"] and g["bottom"] >= g["y"] + g["h"] - 1e-3 and g["bottom"] - g["top"] < 0.05 for g in got), got
    assert FIG.answer(chat, {"op": "page", "root": str(tmp_path), "path": "other.pdf"})["pages"] == {}


def test_a_file_that_still_says_the_old_figure_is_out_of_date(chat, tmp_path, monkeypatch):
    monkeypatch.setattr(FIG, "_engine", lambda: None)
    assert FIG.view(chat)["stale"] == []
    write_book(tmp_path, "c1", change={"inputs": [{"id": "Inputs!B4", "name": "Interest rate", "old": "8%", "new": "9%"}], "words": [],
                                       "moved": [{"id": "Scenarios!C4", "name": "Debt service cover", "case": "Base", "old": "1.31x", "new": "1.22x", "files": ["memo.pdf"]}]})
    v = FIG.view(chat)
    assert v["stale"] == [{"path": "memo.pdf", "name": "memo.pdf", "figures": [{"text": "1.31x", "now": "1.22x", "name": "Debt service cover"}]}], v
    assert v["inputs"] == [{"name": "Interest rate", "new": "9%"}]
    _pdf(tmp_path / "memo.pdf", ["Cover is 1.31x in the base case.", "In the worst case it drops to 0.88x."])
    monkeypatch.setattr(FIG, "_pdf", lambda root, rel: (tmp_path / rel, "k2"))
    got = FIG.answer(chat, {"op": "page", "root": str(tmp_path), "path": "memo.pdf"})["pages"]["0"]
    assert [g.get("now") for g in got] == ["1.22x", None]
    # the file is made again: its uses say the new figure, and nothing is out of date
    write_book(tmp_path, "c1", used=[{"file": "memo.pdf", "where": "p1", "id": "Scenarios!C4", "text": "1.22x"}])
    assert FIG.view(chat)["stale"] == []


def test_a_workbook_saved_in_excel_is_noticed_once_and_never_during_a_turn(chat, tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(FIG, "_engine", lambda: SimpleNamespace(refresh=lambda c, root: asked.append((c, root))))
    monkeypatch.setattr(FIG, "LOOK_EVERY", 0)
    monkeypatch.setattr(FIG.threading, "Thread", lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args)))
    chat.workdir = tmp_path
    (tmp_path / "Model.xlsx").write_bytes(b"1")
    write_book(tmp_path, "c1", files={"Model.xlsx": {"sha": "", "at": ""}})
    FIG.view(chat), FIG.view(chat)
    assert asked == [("c1", tmp_path)], "once when the chat is opened"
    os.utime(tmp_path / "Model.xlsx", (1, 1))
    chat._turn_open = True
    FIG.view(chat)
    assert len(asked) == 1
    chat._turn_open = False
    FIG.view(chat)
    assert len(asked) == 2
