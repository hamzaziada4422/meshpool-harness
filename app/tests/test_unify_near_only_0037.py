"""0.0.37: the one-value-per-metric replace wrote "12-6.9%" over a 12-15% volume forecast on the Edita deck, because
the checker named the 6.9% reported quarter as the same quantity. Only near-equal figures are swapped."""
from engines.forge import build as B


def test_far_apart_values_are_not_swapped(monkeypatch):
    slides = [{"archetype": "grid", "title": "The model's 12-15% volume forecast is the risk"},
              {"archetype": "grid", "title": "Volume grew 6.9% in 2Q2024"}]
    key = B._consistency_key(slides)
    monkeypatch.setitem(B._CONSISTENCY_CACHE, key, {"conflicts": [
        {"slides": [1, 2], "quantity": "volume growth", "values": ["15%", "6.9%"], "use": "6.9%"}]})
    monkeypatch.setattr(B, "consistency_checks", lambda *a, **k: {})
    assert B.unify_figures(slides, object(), ["m"]) == []
    assert "12-15%" in slides[0]["title"]


def test_a_rounding_difference_is_unified(monkeypatch):
    slides = [{"archetype": "grid", "title": "EBITDA margin of 18.79% in FY2025"},
              {"archetype": "grid", "title": "The 18.8% margin holds"}]
    key = B._consistency_key(slides)
    monkeypatch.setitem(B._CONSISTENCY_CACHE, key, {"conflicts": [
        {"slides": [1, 2], "quantity": "EBITDA margin", "values": ["18.79%", "18.8%"], "use": "18.8%"}]})
    monkeypatch.setattr(B, "consistency_checks", lambda *a, **k: {})
    assert B.unify_figures(slides, object(), ["m"])
    assert "18.8%" in slides[0]["title"]
