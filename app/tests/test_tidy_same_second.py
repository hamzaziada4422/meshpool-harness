"""Two tidy-ups in one second: the second file took the place of the first (os.replace into the same folder name)."""
from meshpool_harness.agent import tidy


def test_both_files_are_kept(tmp_path):
    for said in ("first", "second", "third"):
        (tmp_path / "notes.txt").write_text(said)
        folder, moved = tidy.put_away(tmp_path, [tmp_path / "notes.txt"], stamp="20261223-120000")
        assert moved[0][1].read_text() == said and moved[0][1].parent == folder
    assert sorted(p.read_text() for p in tmp_path.rglob("notes.txt")) == ["first", "second", "third"]
