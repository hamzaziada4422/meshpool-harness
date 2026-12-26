"""D7: testkit/forge_kb_eval.py said "ooxml False" when the schema files were not installed: a check that did not run
was reported as failed. Not run is its own answer, in the line, in the record and in the totals."""
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))
import forge_kb_eval as KIT  # noqa: E402


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """The kit on one two-page deck, with a stand-in for the slow part (the deck rules): {what it printed, its record,
    its totals}."""
    fix = tmp_path / "briefs"
    d = fix / "01_small"
    d.mkdir(parents=True)
    (d / "brief.md").write_text("# Small deck\n")
    (d / "slides.json").write_text(json.dumps([
        {"archetype": "cover", "title": "A small deck", "date": "May 2026"},
        {"archetype": "closing", "title": "Two steps remain", "steps": [{"action": "Ask", "owner": "Ann", "timing": "May"},
                                                                         {"action": "Answer", "owner": "Bo", "timing": "June"}]}]))
    (fix / "split.json").write_text(json.dumps({"dev": ["01"], "test": []}))
    monkeypatch.setattr(KIT, "FIX", fix, raising=False)      # the kit before it took a folder on its line
    import engines.forge.build  # noqa: F401 - before the stand-in: a module loaded under it would keep it for later tests
    from engines.forge import validate_pptx as V
    monkeypatch.setattr(V, "validate", lambda *a, **k: {"rules": {"P1": "pass"}, "failures": [], "stats": {}})

    def go(ooxml):
        from engines.forge import ooxml_check as X
        monkeypatch.setattr(X, "check", ooxml(X.check))
        out = tmp_path / "out"
        shutil.rmtree(out, ignore_errors=True)
        monkeypatch.setattr(sys, "argv", ["forge_kb_eval.py", str(out), "--no-png",
                                          *(["--fixtures", str(fix)] if hasattr(KIT, "fixtures") else [])])
        KIT.main()
        s = json.loads((out / "summary.json").read_text())
        return capsys.readouterr().out, s["decks"][0], s["aggregate"]
    return go


def test_no_schemas_is_not_run(run, monkeypatch):
    from engines.forge import ooxml_check as X
    monkeypatch.setattr(X, "_schema_dir", lambda *a: None)
    said, rec, agg = run(lambda real: real)
    assert "ooxml False" not in said and "ooxml not run" in said
    assert rec["ooxml_clean"] is None and agg["ooxml_not_run"] == 1 and agg["ooxml_clean"] == 0


def test_a_fault_found_without_schemas_is_still_a_failure(run):
    said, rec, agg = run(lambda real: lambda p: {"ok": False, "schema_validation": "not_run", "problems": ["two shapes share an id"]})
    assert "ooxml False" in said and rec["ooxml_clean"] is False and agg["ooxml_not_run"] == 0


def test_a_check_that_crashed_is_not_run_and_says_why(run):
    def broken(_real):
        def check(_p):
            raise OSError("disk full")
        return check
    said, rec, agg = run(broken)
    assert rec["ooxml_clean"] is None and agg["ooxml_not_run"] == 1 and "disk full" in json.dumps(rec) and "not run" in said


def test_a_check_that_ran_clean_says_so(run):
    said, rec, agg = run(lambda real: lambda p: {"ok": True, "schema_validation": "run", "problems": []})
    assert "ooxml True" in said and rec["ooxml_clean"] is True and agg["ooxml_clean"] == 1
