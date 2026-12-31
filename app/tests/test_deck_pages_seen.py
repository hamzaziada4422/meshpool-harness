"""Which pages of a deck a look has been at (agent/after_build.py)."""
import json

import pytest
from pptx import Presentation

from meshpool_harness.agent import after_build as AB


@pytest.mark.parametrize("slides, hidden, drawn", [(14, (3, 9), 12), (10, (1, 2, 3), 8), (12, (), 12)])
def test_a_hidden_slide_is_no_page_of_a_whole_look(tmp_path, slides, hidden, drawn):
    prs = Presentation()
    for i in range(slides):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        if i in hidden:
            s._element.set("show", "0")
    prs.save(tmp_path / "plan.pptx")
    call = {"function": {"name": "view_output", "arguments": json.dumps({"path": str(tmp_path / "plan.pptx")})}}
    assert AB.parts("view_output", call) == [str(i) for i in range(1, drawn + 1)]
