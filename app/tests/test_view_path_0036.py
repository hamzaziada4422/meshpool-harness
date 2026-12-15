"""view_output given "work/x.png" while the project folder is itself named work: find the file, not work/work/x.png."""
import pytest

from meshpool_harness import view as V


def _png(p):
    from PIL import Image
    Image.new("RGB", (8, 8), "white").save(p)


def test_repeated_project_name_is_dropped(tmp_path, monkeypatch):
    proj = tmp_path / "work"
    proj.mkdir()
    _png(proj / "deck.png")
    monkeypatch.setenv("MESHPOOL_PROJECT", str(proj))
    res = V.render("work/deck.png", out_dir=tmp_path / "out")
    assert res["file"].endswith("deck.png") and "work/work" not in res["file"].replace("\\", "/")


def test_missing_file_still_reported(tmp_path, monkeypatch):
    proj = tmp_path / "work"
    proj.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(proj))
    with pytest.raises(FileNotFoundError):
        V.render("work/nothing.png", out_dir=tmp_path / "out")


def test_real_subfolder_wins(tmp_path, monkeypatch):
    proj = tmp_path / "work"
    (proj / "work").mkdir(parents=True)
    _png(proj / "work" / "deck.png")
    _png(proj / "deck.png")
    monkeypatch.setenv("MESHPOOL_PROJECT", str(proj))
    res = V.render("work/deck.png", out_dir=tmp_path / "out")
    assert res["file"].replace("\\", "/").endswith("work/work/deck.png")
