"""Which four blocks of text are the cells of a 2x2: a SWOT, or two scales crossed.

Quadrants say more than four columns do: each cell stands for a pair (inside or outside, for or against us). Four plain
topics set in them say something false, so the words of the title are not enough: "The decision matrix favours Lyon" over
cost, staff, transport and risk was drawn as a 2x2 with two axes that do not exist.
"""
from __future__ import annotations

import re

SWOT = tuple(re.compile(r, re.I) for r in (
    r"\b(?:strengths?|stärken?|forces?|fortalezas?|punti di forza|forças?|pontos fortes)\b|القوة",
    r"\b(?:weakness(?:es)?|schwächen?|faiblesses?|debilidades?|punti di debolezza|fraquezas?)\b|الضعف",
    r"\b(?:opportunit(?:y|ies)|chancen?|opportunités?|oportunidades?|opportunità)\b|الفرص",
    r"\b(?:threats?|risiken|bedrohungen|menaces?|amenazas?|minacce|ameaças?)\b|التهديدات|المخاطر"))
# the title says that four cells are crossed: "2x2", "quadrants". "matrix" alone does not: a skills matrix is a list
CROSSED = re.compile(r"(?i)\b2\s?[x×]\s?2\b|\btwo[- ]by[- ]two\b|\bquadrants\b")
MATRIX = re.compile(r"(?i)\bquadrant\b|\bmatrix\b|مصفوفة")
LEVEL = re.compile(r"(?i)\b(?:high|low|higher|lower|strong|weak|large|small|easy|hard|fast|slow)\b|عالي|مرتفع|منخفض")


def _t(v) -> str:
    if isinstance(v, dict):
        v = v.get("text") or v.get("title") or v.get("label") or ""
    return re.sub(r"\s+", " ", str(v or "")).strip()


def is_swot(names: list) -> bool:
    """The four names of a SWOT, each once, in any order, as people write them: "Internal strengths", "S: Strengths"."""
    hits = [next((i for i, rx in enumerate(SWOT) if rx.search(n)), None) for n in names]
    return sorted(-1 if h is None else h for h in hits) == [0, 1, 2, 3]


def is_matrix(s: dict, parts: list) -> bool:
    """Four blocks that belong in quadrants: they are named as a SWOT (a good title states the finding and never says
    SWOT), the title says 2x2, or it says matrix and every block names its level on a scale ("High fit, full price")."""
    if len(parts) != 4:
        return False
    if is_swot([_t(p.get("heading") or p.get("lead") or p.get("title")) for p in parts]):
        return True
    title = " ".join(_t(s.get(k)) for k in ("title", "subtitle"))
    return bool(CROSSED.search(title)) or bool(MATRIX.search(title)) and all(
        LEVEL.search(f"{_t(p.get('heading') or p.get('title'))} {_t(p.get('lead'))}") for p in parts)
