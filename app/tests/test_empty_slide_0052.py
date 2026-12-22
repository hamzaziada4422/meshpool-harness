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


def test_a_deck_is_read_once_per_draw_for_figures_that_disagree():
    """0.0.52: on the live model each draw waited twice for the same read, two to four minutes each."""
    asked = []

    class Reader:
        def chat(self, **kw):
            asked.append(kw["messages"][1]["content"])
            return {"choices": [{"message": {"content": json.dumps({"conflicts": [
                {"slides": [1, 2], "quantity": "profit", "values": ["$4.1m", "$5.2m"], "use": "$4.1m", "fix": "Use $4.1m."},
                {"slides": [1, 2], "quantity": "sites", "values": ["14", "19 sites"], "use": "14", "fix": "Use 14."}]})}}]}
    page = lambda n, *t: {"node": str(n), "archetype": "argument_only", "title": t[0], "bullets": [{"text": x} for x in t[1:]]}  # noqa: E731
    deck = [page(1, "Profit was $4.1m", "Sales grew 6%", "We run 14 sites", "Costs fell 3%", "Prices rose 2%"),
            page(2, "Profit was $5.2m", "Rent rose 5%", "We run 19 sites", "Energy cost 8% less", "Staff grew by 40")]
    B._CONSISTENCY_CACHE.clear()
    B._LAST_READ.clear()
    B.unify_figures(deck, Reader(), ["m"])
    deck[1]["bullets"][1]["text"] = "We run all our sites"
    got = B.consistency_checks(deck, Reader(), ["m"], same_draw=True)
    assert len(asked) == 1 and "profit" in str(got) and "sites" not in str(got), (len(asked), got)
    B.consistency_checks(deck[:1] + [page(2, "Margins", "A 1", "B 2", "C 3", "D 4", "E 5")], Reader(), ["m"], same_draw=True)
    assert len(asked) == 2                               # another deck is read


def test_no_cold_read_when_no_round_will_follow(monkeypatch):
    from engines.forge import timeline as TLN
    TLN.begin(None)
    monkeypatch.setattr(TLN, "elapsed", lambda: 10.0)
    assert not TLN.rounds_over()
    monkeypatch.setattr(TLN, "elapsed", lambda: TLN.DEFAULT_ROUNDS_S + 1.0)
    assert TLN.rounds_over()
