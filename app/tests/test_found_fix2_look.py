"""PR 6, repairs of the second review: a look at one file is no look at another of the same name (agent/look.py)."""
from types import SimpleNamespace

import pytest

from meshpool_harness.agent import core, look as LK

VIEW = "mcp__meshpool_browser__view_output"


@pytest.mark.parametrize("names, seen, want", [
    (["Lille/Report.docx", "Lyon/Report.docx"], ["Lille/Report.docx"], ["Lyon/Report.docx"]),
    (["Lille/Report.docx", "Lyon/Report.docx"], ["Lille/Report.docx", "{root}/Lyon/Report.docx"], []),
    (["Report.docx", "Lyon/Report.docx"], ["Report.docx"], ["Lyon/Report.docx"]),
    (["Report.docx", "Lyon/Report.docx"], ["./Lyon/Report.docx"], ["Report.docx"])])
def test_a_look_counts_for_the_file_whose_path_it_was(tmp_path, names, seen, want):
    files = [tmp_path / n for n in names]
    for p in files:
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(b"x")
    trace = [{"tool": "write_file", "ok": True}] + [{"tool": VIEW, "ok": True, "path": s.format(root=tmp_path)} for s in seen]
    agent = SimpleNamespace(root=str(tmp_path), trace=trace)
    assert LK._unseen(agent, {"trace0": 0}, files) == [tmp_path / n for n in want]


def test_a_step_keeps_the_path(tmp_path):
    import inspect
    assert 'step["path"] = args["path"]' in inspect.getsource(core.Agent)
