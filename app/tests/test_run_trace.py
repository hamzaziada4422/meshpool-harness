"""One trace bundle per chat run (core/runtrace.py): input, model calls, every tool call with its traceback, files, verdicts."""
import json
import zipfile

import pytest

from meshpool_harness.core import runtrace as RT

pytestmark = pytest.mark.golden


def test_scrub_hides_keys_emails_and_home_names():
    s = RT.scrub("mail jane.doe@acme.com key sk-abcdefghijklmnopqrstuvwx at /Users/hamzaziada/Desktop/x.xlsx")
    assert "jane.doe" not in s and "sk-abcdef" not in s and "hamzaziada" not in s
    assert "~/Desktop/x.xlsx" in s   # redact.scrub_personal turns the home folder into ~


class _A:
    def __init__(self, d, root):
        self.dir, self.root, self.persist, self.mode = d, root, True, "auto"

    def current_model(self):
        return "m"


def test_trace_records_input_tools_failures_files_and_verdicts(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    a = _A(tmp_path / "sess", root)
    att = tmp_path / "in.csv"
    att.write_text("a,b\n1,2\n")
    RT.run_start(a, "Build a DCF for jane@acme.com", files=[str(att)])
    try:
        raise ValueError("boom")
    except ValueError as e:
        RT.tool(a, "build_dcf", {"ticker": "X"}, "", 0.0, e)
    RT.tool(a, "check_workbook", {"path": "m.xlsx"}, "3 errors", 0.0)
    (root / "m.xlsx").write_bytes(b"xlsx")
    RT.run_end(a, "done")
    rows = RT.rows(a.dir)
    kinds = [r["ev"] for r in rows]
    assert kinds == ["run", "tool", "tool", "verdict", "turn", "files"]
    assert "jane@acme.com" not in json.dumps(rows) and rows[0]["attachments"][0]["sha256"]
    assert rows[1]["ok"] is False and rows[1]["error"].startswith("ValueError: boom") and isinstance(rows[1]["trace"], list)
    assert [f["path"] for f in rows[-1]["files"]] == ["m.xlsx"] and rows[-1]["files"][0]["sha256"]


def test_bundle_is_a_zip_with_a_manifest_that_hashes_each_part(tmp_path):
    a = _A(tmp_path / "sess", tmp_path)
    RT.run_start(a, "hi")
    (a.dir / "session.json").write_text(json.dumps({"m": "write to bob@x.org"}))
    out = RT.bundle(a.dir, tmp_path / "out" / "r.zip")
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        man = json.loads(z.read("manifest.json"))
        assert {"manifest.json", "trace.jsonl", "session.json", "incidents.jsonl"} <= names
        assert "bob@x.org" not in z.read("session.json").decode()
    assert set(man["parts"]) == {"trace.jsonl", "session.json", "incidents.jsonl", "log.md"}   # the readable log


def test_report_this_run_returns_a_zip_of_the_chat(tmp_path, monkeypatch):
    """The /report command and the error note's "Save run report" button: one scrubbed zip for the open chat."""
    import base64
    import io

    from meshpool_harness import chats
    from meshpool_harness.ui import agent_api as A
    proj = tmp_path / "p"
    proj.mkdir()
    s = chats.get(chats.create({"workdir": str(proj), "mode": "auto"})["id"])
    s.agent.dir.mkdir(parents=True, exist_ok=True)
    RT.run_start(s.agent, "Build a model for jane@acme.com")
    r = A.session_action(s.id, "run_report", {})["report"]
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(r["data"]))) as z:
        assert "manifest.json" in z.namelist() and "jane@acme.com" not in z.read("trace.jsonl").decode()
    assert r["name"].startswith("meshpool-run-") and r["name"].endswith(".zip")
