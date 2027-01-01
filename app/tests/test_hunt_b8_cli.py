"""Commands that said something else than what happened, found by the standing hunt, round 8."""
from __future__ import annotations

import json

import pytest

from meshpool_harness import cli_app as CA


def run(capsys, *argv):
    capsys.readouterr()
    rc = CA.main(list(argv))
    got = capsys.readouterr()
    return rc, got.out, got.err


def test_a_project_is_made_for_a_folder(tmp_path, capsys, monkeypatch):
    """`projects new NAME --folder PATH` answered "A link needs a folder or a repository." for every path."""
    from meshpool_harness import project_store as PS
    (tmp_path / "Kitchen plans").mkdir()
    monkeypatch.chdir(tmp_path)
    for given in ("Kitchen plans", str(tmp_path / "Kitchen plans"), "./Kitchen plans/"):
        rc, out, err = run(capsys, "projects", "new", "Kitchen", "--folder", given)
        assert rc == 0, err
        assert PS.detail(out.split()[0])["link"] == {"type": "folder", "path": str((tmp_path / "Kitchen plans").resolve())}
    rc, out, _ = run(capsys, "projects", "new", "Kitchen", "--folder", ".", "--json")
    assert rc == 0 and json.loads(out)["link"]["path"] == str(tmp_path.resolve())
    rc, out, _ = run(capsys, "projects", "new", "No folder")
    assert rc == 0 and not PS.detail(out.split()[0])["link"]
    n = len(PS.list_projects())
    (tmp_path / "note.txt").write_text("x")
    for given in ("Gone", "note.txt", ""):
        rc, out, err = run(capsys, "projects", "new", "Kitchen", "--folder", given)
        assert rc == 1 and not out and ("There is no folder" in err if given else "--folder needs a value" in err)
    assert len(PS.list_projects()) == n
