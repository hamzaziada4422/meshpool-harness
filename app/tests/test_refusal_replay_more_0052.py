"""T2, 0.0.52: ordinary requests the reviewer wrote without looking at tests/refusal_bank.py. Each was stopped by a
refusal rule in agent/core.py before the rules were narrowed, and goes through now."""
from __future__ import annotations

import pytest

from tests.refusal_bank import D, DECK, P, PD
from tests.refusal_replay import Case, edit, py, replay, stopped

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MORE = [
    Case("sum-asked-in-arabic", "كم مجموع المبيعات في ملف sales.xlsx؟", (
        py(PD + "print(pd.read_excel('sales.xlsx').Sales.sum())"),), DECK),
    Case("empty-file-with-ten-slides", "Give me an empty PowerPoint file with ten slides", (
        py(P + "p = Presentation()\n[p.slides.add_slide(p.slide_layouts[6]) for _ in range(10)]\np.save('b.pptx')"),)),
    Case("same-slide-twice", "Duplicate slide 3 of Board.pptx", (
        py(P + "import copy\np = Presentation('Board.pptx')\nn = p.slides.add_slide(p.slides[2].slide_layout)\n"
           "for e in p.slides[2].shapes:\n    n.shapes._spTree.append(copy.deepcopy(e._element))\np.save('Board.pptx')"),), DECK),
    Case("date-in-fifteen-letters", "Put today's date in each letter", tuple(
        edit(f"Letter {i}.docx", {"op": "replace_text", "find": "DATE", "replace": "1 May"}) for i in range(15)), DECK),
    Case("accept-deletions", "Accept all the deletions in contract.docx", (
        py(D + "d = Document('contract.docx')\nfor e in list(d.element.iter('{" + W + "}del')):\n    e.getparent().remove(e)\n"
           "d.save('contract.docx')"),), DECK),
]


@pytest.mark.parametrize("case", MORE, ids=[c.id for c in MORE])
def test_another_ordinary_request_is_not_stopped(case, tmp_path, monkeypatch):
    assert not stopped(replay(case, tmp_path, monkeypatch))
