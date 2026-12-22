"""0.0.52: a slide with a title and nothing under it is never the one that is kept. On the live model a deck came back
with two boxes that read "Step 1" and "Step 2": the writer had answered with empty rows, the rewrite filled them, and the
empty page won because a page without a figure has fewer faults."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import engines.forge.build as B  # noqa: E402

EMPTY = {"id": "2.1", "node": "2.1", "archetype": "challenge_matrix", "title": "20 cells hold 19% of revenue at 24.8% margin",
         "columns": ["Margin leak", "Evidence in 2026", "Value at stake"], "rows": [{"icon": "map"}, {"icon": "grid", "][": None}]}


def test_what_counts_as_an_empty_body():
    assert B.blank_body(EMPTY)
    assert B.blank_body({"archetype": "grid", "title": "A", "parts": [{"type": "callout", "heading": "What it means", "bullets": []}]})
    for s in ({"archetype": "column_trend", "chart": {"kind": "column", "categories": ["Q1", "Q2"], "series": [{"name": "Sales", "values": [3, 4]}]}},
              {"archetype": "closing", "steps": [{"action": "Approve the price", "icon": "tag"}]},
              {"archetype": "layout", "slots": {"1": "Cost per unit fell"}}):
        assert not B.blank_body(s), s
    said = "[schema] 'rows' is missing or empty: the slide says nothing under its title"
    assert B._slide_score([said])[0] > B._slide_score(["[P13] no source"] * 40)[0], "an empty slide beats a full one"


def test_a_slide_that_comes_back_empty_is_written_again(tmp_path, monkeypatch):
    from test_slides_resume import BRIEF, _Client
    from engines.forge import common, timeline as TLN, validate_pptx

    def no_soffice(*a, **k):
        raise FileNotFoundError("soffice is not started in these tests")
    monkeypatch.setattr(common, "soffice_convert", no_soffice)
    monkeypatch.setattr(validate_pptx, "soffice_convert", no_soffice)
    for k, v in {"MH_LIBRARY_THUMBS": "0", "MH_FETCH_LOGOS": "0", "MH_DOSSIER": "0"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_RESUME", raising=False)
    monkeypatch.setattr(TLN, "_wait", lambda s: None)
    monkeypatch.setattr(B, "MODEL", "main")
    monkeypatch.setattr(B, "STORY_MODEL", "main")
    asked = []

    class EmptyFirst(_Client):
        def chat(self, *, model, messages, **kw):
            r = super().chat(model=model, messages=messages, **kw)
            if "You write ONE consulting slide" in messages[0]["content"]:
                s = json.loads(r["choices"][0]["message"]["content"])
                if s.get("archetype") not in B.OPENERS and (not asked or asked[0] == s.get("node")):
                    asked.append(s.get("node"))
                    if len(asked) == 1:
                        return {"choices": [{"message": {"content": json.dumps({**EMPTY, "node": s.get("node")})}}]}
                    assert "nothing under it" in messages[1]["content"]
            return r
    B.build(BRIEF, str(tmp_path), 4, client=EmptyFirst(), task_id="t")
    assert len(asked) == 2, asked
    kept = [json.loads(p.read_text())["slide"] for p in sorted((tmp_path / ".checkpoint").glob("slide_*.json"))]
    assert kept and not [s["node"] for s in kept if s.get("archetype") not in B.OPENERS and B.blank_body(s)]
