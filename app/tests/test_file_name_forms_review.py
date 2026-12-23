"""What a review of the file-name change found to hold: two files stay two where the disk keeps them apart, no link
under another spelling leaves the project, and a time limit still ends a command when the clock is set back."""
import os
import time
import unicodedata

import pytest

from meshpool_harness import checkpoints as CP
from meshpool_harness.core.tools import ToolError, Workspace

NFC, NFD = (unicodedata.normalize(f, "é.txt") for f in ("NFC", "NFD"))


@pytest.mark.parametrize("mode", ["scan", "journal"])
@pytest.mark.parametrize("pair", [(NFC, NFD), ("a.txt", "A.txt")])
def test_two_files_that_look_alike_stay_two_for_the_tools_and_for_undo(tmp_path, pair, mode):
    p = tmp_path / "proj"
    p.mkdir()
    for n in pair:
        (p / n).write_text(f"mine {ascii(n)}\n")
    if len(os.listdir(p)) < 2:
        pytest.skip("this disk keeps one of them")
    w = Workspace(str(p), str(tmp_path / "run"))
    c = CP.Checkpoints(str(p), tmp_path / "cp", mode=mode, shared=tmp_path / "sh")
    c.begin_turn("t")
    with c.tool("edit", {"path": pair[0]}):
        w.edit(pair[0], "mine", "agent")
    c.end_turn()
    assert (p / pair[0]).read_text().startswith("agent") and (p / pair[1]).read_text().startswith("mine")
    assert c.revert_to_before(1)["restored"] == [pair[0]]
    assert all((p / n).read_text() == f"mine {ascii(n)}\n" for n in pair)


@pytest.mark.parametrize("links", [1, 3, 8])
def test_a_chain_of_links_named_in_the_other_form_never_writes_outside(tmp_path, links):
    p, out = tmp_path / "proj", tmp_path / "outside"
    p.mkdir()
    out.mkdir()
    (out / "s.txt").write_text("secret")
    names = [f"é{i}" for i in range(links)]
    for i, n in enumerate(names):
        os.symlink(p / names[i + 1] if i + 1 < links else out, p / unicodedata.normalize("NFD", n))
    w = Workspace(str(p), str(tmp_path / "run"))
    for path in (f"{names[0]}/s.txt", f"{names[-1]}/s.txt", "../outside/s.txt", str(out / "s.txt")):
        try:
            w.write_file(path, "changed")
        except ToolError:
            pass
    assert (out / "s.txt").read_text() == "secret" and os.listdir(out) == ["s.txt"]


def test_a_command_still_ends_at_its_limit_when_the_clock_is_set_back(tmp_path, monkeypatch):
    p = tmp_path / "proj"
    p.mkdir()
    w = Workspace(str(p), str(tmp_path / "run"))
    real, t0, m0 = time.time, time.time(), time.monotonic()
    monkeypatch.setattr(time, "time", lambda: real() - (3600 if real() - t0 > 0.5 else 0))
    assert "timed out" in w.bash("sleep 20", 2)
    assert time.monotonic() - m0 < 12
