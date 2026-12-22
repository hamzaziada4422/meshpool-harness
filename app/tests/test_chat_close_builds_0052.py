"""0.0.52: a deck or workbook that still builds when its chat closes. The build runs in an office server of its own, so a
chat that is idle can still have one."""
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness.agent import office_jobs as OJ  # noqa: E402
from meshpool_harness.ui import agent_api as A  # noqa: E402
from test_reaper import Fake  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "home" / "c"))
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr(A, "LIVE", {})
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    (tmp_path / "home").mkdir()
    (tmp_path / "P").mkdir()
    return tmp_path


@pytest.mark.parametrize("who", ["server", "job"])
def test_a_chat_whose_deck_still_builds_is_not_closed_for_being_idle(home, monkeypatch, who):
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        out = OJ.scratch_root("chat-b") / "j1"
        out.mkdir(parents=True)
        rec = {"id": "j1", "engine": "slides", "scope": "chat-b", "done": 0, "started": time.time(), "out": str(out),
               f"{who}_pid": p.pid, f"{who}_ctime": OJ._job_ctime({"pid": p.pid})}
        (out / "job.json").write_text(json.dumps(rec))
        monkeypatch.setattr(A, "LIVE", {"chat-b": Fake(age=2000), "other": Fake(age=2000)})
        assert A._reap_once(900) == ["other"]
        (out / "job.json").write_text(json.dumps(dict(rec, done=time.time())))
        assert A._reap_once(900) == ["chat-b"]
    finally:
        p.kill()
        p.wait()
