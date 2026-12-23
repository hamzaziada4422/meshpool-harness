"""A data analysis that stops before its checks pass keeps what it made (0.0.32 audit).

The report used to say "stopped before it made the file, so nothing was saved" and drop the analysis the engine had
written, and the charts and evidence table it had saved stayed in the job folder: only Office files were looked for."""
from __future__ import annotations

import sys
import textwrap
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import office_jobs as OJ  # noqa: E402

FINDINGS = "North orders grew 18% year on year while South fell 4%; the gap comes from three accounts. " * 4
STOPPED = textwrap.dedent(f"""
    import json, os, sys
    out = sys.argv[sys.argv.index("--out") + 1]
    open(os.path.join(out, "orders_by_region.png"), "wb").write(b"\\x89PNG fake chart")
    open(os.path.join(out, "evidence.csv"), "w").write("claim,value\\nNorth growth,18%\\n")
    open(os.path.join(out, "analysis.py"), "w").write("print(1)")
    print(json.dumps({{"ok": False, "steps": [{{"engine": "data", "ok": False, "reason": "turn limit reached",
                                              "answer": {FINDINGS!r}, "artifacts": []}}]}}))
""")


@pytest.fixture()
def engine(tmp_path, monkeypatch):
    script = tmp_path / "stopped_engine.py"
    script.write_text(STOPPED)
    monkeypatch.setattr(OJ, "_python_m", lambda: [sys.executable, str(script)])
    saved = dict(OJ.JOBS)
    OJ.JOBS.clear()
    yield
    OJ.JOBS.clear()
    OJ.JOBS.update(saved)


def test_a_stopped_analysis_delivers_its_charts_and_its_findings(tmp_path, engine):
    project = tmp_path / "Sales"
    project.mkdir()
    jid, _ = OJ.start("data", "why did South orders fall", [], project, scope="chat-data")
    OJ.run(jid, timeout=60)
    text, failed = OJ.report(jid, rel_to=project)
    assert not failed, text
    assert "North orders grew 18%" in text and "not everything in the file came out right" in text
    got = {p.name for p in project.iterdir()}
    assert {"orders_by_region.png", "evidence.csv"} <= got and "analysis.py" not in got, got


def test_a_deck_job_still_delivers_only_office_files():
    assert ".png" not in OJ._kept_suffixes({"engine": "slides"})
    assert ".png" in OJ._kept_suffixes({"engine": "data"})


def test_a_stopped_analysis_with_no_files_still_gives_its_findings(tmp_path, monkeypatch):
    script = tmp_path / "bare.py"
    script.write_text(STOPPED.replace('open(os.path.join(out, "orders_by_region.png"), "wb").write(b"\\x89PNG fake chart")', "")
                      .replace('open(os.path.join(out, "evidence.csv"), "w").write("claim,value\\nNorth growth,18%\\n")', ""))
    monkeypatch.setattr(OJ, "_python_m", lambda: [sys.executable, str(script)])
    project = tmp_path / "Bare"
    project.mkdir()
    jid, _ = OJ.start("data", "why did South orders fall", [], project, scope="chat-data2")
    OJ.run(jid, timeout=60)
    text, failed = OJ.report(jid, rel_to=project)
    assert not failed and "North orders grew 18%" in text and "not verified" in text, text
