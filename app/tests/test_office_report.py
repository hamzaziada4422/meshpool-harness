"""Engine job reports: the headline never says "passed" above failing rules, and repeated builds are told to stop.
Seen live: a 5-slide deck was rebuilt 8 times in 20 minutes because each report said "quality checks passed" while
listing failing rules, and the renderer-scope failures could never be cleared by a rebuild. No model calls."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meshpool_harness.agent import office_mcp_server as O  # noqa: E402


def _job(tmp_path, monkeypatch, notes, qa, ok=True, build_no=1, engine="slides"):
    (tmp_path / "deck.pptx").write_bytes(b"x")
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: qa)
    O.JOBS["t1"] = {"engine": engine, "out": tmp_path, "started": time.time(), "done": time.time(),
                    "build_no": build_no, "result": {"ok": ok, "steps": [{"answer": notes}]}}
    try:
        return O._report("t1")[0]
    finally:
        O.JOBS.pop("t1", None)


def test_headline_reflects_failing_rules(tmp_path, monkeypatch):
    text = _job(tmp_path, monkeypatch, "Built deck.pptx: 5 slides.",
                "- deck.pptx: still to put right: Slide 2: text runs past its box")
    assert "the file is ready" not in text and "could still be better" in text
    text = _job(tmp_path, monkeypatch, "Built deck.pptx: 5 slides.",
                "- deck.pptx: nothing to put right")
    assert "finished and the file is ready" in text and "stop here" not in text
    text = _job(tmp_path, monkeypatch, "", "", ok=False)                  # a saved deck is not built again for what is left
    assert "what is left is told to the user, not rebuilt" in text and "the file is ready" not in text
    text = _job(tmp_path, monkeypatch, "", "", ok=False, engine="docs")
    assert "not everything in the file came out right" in text and "the file is ready" not in text


def test_repeated_builds_are_told_to_stop(tmp_path, monkeypatch):
    assert "stop here" not in _job(tmp_path, monkeypatch, "", "", build_no=O.REBUILD_LIMIT - 1)
    assert "stop here" in _job(tmp_path, monkeypatch, "", "", build_no=O.REBUILD_LIMIT)


def test_build_numbers_count_per_engine(tmp_path, monkeypatch):
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    monkeypatch.setattr(O, "WAIT", 0)
    monkeypatch.setattr(O, "_run_job", lambda jid, *a: None)
    saved = dict(O.JOBS)
    O.JOBS.clear()
    try:
        for i in range(3):
            O._engine("slides", f"a deck about topic {i}", None)   # distinct requests: the same one is not rebuilt
        O._engine("sheets", "a model", None)
        nos = sorted((j["engine"], j["build_no"]) for j in O.JOBS.values())
        assert nos == [("sheets", 1), ("slides", 1), ("slides", 2), ("slides", 3)]
    finally:
        O.JOBS.clear()
        O.JOBS.update(saved)


def test_check_notes_say_what_a_rebuild_can_fix():
    from engines.forge.tools import _scope_note
    assert _scope_note({"failures": []}) == ""
    content = {"failures": [{"rule": "X5", "status": "fail", "fix_scope": "content"}]}
    assert "at most twice" in _scope_note(content) and "/renderer" not in _scope_note(content)
    mixed = {"failures": [{"rule": "X5", "status": "fail", "fix_scope": "content"}, {"rule": "X5", "status": "fail", "fix_scope": "renderer"}]}
    assert "Do not rebuild for what comes from the layout" in _scope_note(mixed)
    assert _scope_note({"failures": [{"rule": "X5", "status": "pass", "fix_scope": "renderer"}]}) == ""
    # since 0.0.55 only for what is wrong whoever reads the file; every finding of the checks names its rule
    assert _scope_note({"failures": [{"rule": "X1", "status": "fail", "fix_scope": "content"}]}) == ""


def test_unknown_arguments_are_dropped_not_fatal(monkeypatch):
    got = {}
    monkeypatch.setitem(O.TOOLS, "probe", (lambda path: (got.setdefault("path", path) or "ok", False),
                                           "probe", {"path": {"type": "string"}}, ["path"]))
    r = O.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                  "params": {"name": "probe", "arguments": {"path": "a.pptx", "engine": "slides"}}})
    text = r["result"]["content"][0]["text"]
    assert not r["result"]["isError"] and got["path"] == "a.pptx" and "Ignored unknown argument(s): engine" in text


def test_engine_output_is_drained_while_it_runs(tmp_path):
    """An engine that writes more than a pipe buffer to stderr used to hang until the timeout."""
    from meshpool_harness.agent import office_jobs as OJ
    jid = OJ.new_job("sheets", "a model", [], tmp_path)
    OJ.JOBS[jid]["cmd"] = [sys.executable, "-c", "import sys; sys.stderr.write('x' * 500000); "
                                                 "print('log'); print('{\"ok\": true, \"steps\": []}')"]
    try:
        t0 = time.time()
        OJ.run(jid, timeout=60)
        assert time.time() - t0 < 30 and OJ.JOBS[jid]["result"] == {"ok": True, "steps": []}
    finally:
        OJ.JOBS.pop(jid, None)


def test_office_task_uses_the_shared_report(tmp_path, monkeypatch):
    """The agent's office_task and the MCP server read the same report: not "ready" above what is still wrong."""
    from meshpool_harness.agent import core
    from meshpool_harness.agent import office_jobs as OJ
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "- model.docx: still to put right: no date")

    def fake_run(jid, timeout=None, should_stop=None):
        j = OJ.JOBS[jid]
        (j["out"] / "model.docx").write_bytes(b"x")
        j.update(result={"ok": True, "steps": [{"answer": "Built model.docx."}]}, done=time.time())
    monkeypatch.setattr(OJ, "run", fake_run)
    a = core.Agent(str(tmp_path), mode="auto", profile="work")
    saved = dict(OJ.JOBS)
    OJ.JOBS.clear()
    try:
        text, ok = a._office({"engine": "docs", "request": "an operating memo for Acme Cafe"})
        assert ok and "could still be better" in text and "the file is ready" not in text
        assert "Acme Cafe" in text and "\n- model.docx\n" not in text and "no date" in text   # delivered under a name made from the request
        assert not (tmp_path / "Meshpool outputs").exists()
        for i in range(OJ.REBUILD_LIMIT - 1):             # distinct requests: the same one is returned, not rebuilt
            text, _ = a._office({"engine": "docs", "request": f"a memo on topic {i}"})
        assert "stop here" in text
        text, ok = a._office({"engine": "docs", "request": "x", "files": ["missing.csv"]})
        assert not ok and "missing.csv" in text
    finally:
        OJ.JOBS.clear()
        OJ.JOBS.update(saved)


def test_conversions_keep_the_words(tmp_path, monkeypatch):
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    seen = {}
    monkeypatch.setattr(O, "make_document", lambda md, name, _clarity=True, **kw: (seen.update(clarity=_clarity), ("ok", False))[1])
    (tmp_path / "a.md").write_text("# Title\n\nSome words.")
    assert O.convert_document("a.md", "docx") == ("ok", False) and seen["clarity"] is False


def test_engine_process_keeps_the_project_folder_off_sys_path(tmp_path):
    from meshpool_harness.agent import office_jobs as OJ
    jid = OJ.new_job("data", "x", [], tmp_path)
    try:
        cmd = OJ.JOBS[jid]["cmd"]
        assert cmd[0] == sys.executable and ("-P" in cmd[:3] if sys.version_info >= (3, 11) else cmd[1] == "-c")
        assert cmd[cmd.index("run"):][:2] == ["run", "x"]
    finally:
        OJ.JOBS.pop(jid, None)
