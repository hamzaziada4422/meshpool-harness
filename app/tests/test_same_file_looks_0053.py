"""Looking at one Office file again and again without changing it ends in a change or an answer (24 December 2026: "slide 3
has too much text, make it lighter" on a slide with four words, 25 looks, seven minutes, no word to the user)."""
from __future__ import annotations

import json
import types

import pytest

from meshpool_harness.agent import agent_guards as G
from meshpool_harness.office_intent import draws_slide_picture

from meshpool_harness.agent.core import Agent  # noqa: E402

HOLDER = next(v for v in vars(G).values() if isinstance(v, type) and "_same_file_looks" in vars(v))


def agent(root):
    a = types.SimpleNamespace(root=str(root), ws=types.SimpleNamespace(edits=0), _LOOKED_FILE=HOLDER._LOOKED_FILE, _SAVES=Agent._SAVES)
    a.step = lambda g, cmd: HOLDER._same_file_looks(a, [{"function": {"name": "exec_command", "arguments": json.dumps({"cmd": cmd})}}], g)
    return a


def test_looking_without_a_change_is_told_to_stop_then_stopped(tmp_path):
    (tmp_path / "Board update.pptx").write_bytes(b"a")
    a, g = agent(tmp_path), {}
    notes = [a.step(g, f"python3 -c \"p=Presentation('Board update.pptx'); print(3)\"") for _ in range(16)]
    said = [i for i, n in enumerate(notes) if n]
    assert len(said) == 3 and said[0] <= 7 and said[-1] <= 15
    assert "ask one short question" in notes[said[0]] and g["hard_wrap"] is True and "Tools are off" in notes[said[-1]]


def test_another_look_each_time_is_never_stopped(tmp_path):
    """Fourteen commands that differed were ended here. They may be fourteen questions, so tools stay on; what they show decides
    whether a word of advice comes (test_same_file_new_ground.py)."""
    (tmp_path / "Board update.pptx").write_bytes(b"a")
    a, g = agent(tmp_path), {}
    assert not any("Tools are off" in a.step(g, f"python3 -c \"p=Presentation('Board update.pptx'); print({i})\"") for i in range(60)) and not g.get("hard_wrap")


def test_a_change_starts_the_count_again(tmp_path):
    f = tmp_path / "Board update.pptx"
    f.write_bytes(b"a")
    a, g = agent(tmp_path), {}
    for i in range(30):
        if i % 5 == 4:
            f.write_bytes(b"a" * (i + 2))
        assert a.step(g, f"python3 x.py 'Board update.pptx' {i}") == ""


def test_different_files_and_code_are_free(tmp_path):
    for i in range(30):
        (tmp_path / f"r{i}.docx").write_bytes(b"a")
    a, g = agent(tmp_path), {}
    assert not any(a.step(g, f"cat r{i}.docx") for i in range(30))
    assert not any(a.step(g, f"sed -n {i},{i + 40}p src/app.py") for i in range(60))


@pytest.mark.parametrize("cmd, drawn", [
    ("python3 -c \"from PIL import Image; im=Image.open('tmp/slide-3.png'); print(im.size)\"", False),
    ("python3 -c \"from PIL import Image, ImageDraw; im=Image.new('RGB',(1280,720)); ImageDraw.Draw(im); im.save('slide.png')\"", True),
    ("python3 -c \"import matplotlib.pyplot as plt; plt.bar([1],[2]); plt.savefig('slide.png')\"", True)])
def test_reading_a_pictures_size_is_not_drawing_a_slide(cmd, drawn):
    assert draws_slide_picture(cmd, "make the slide lighter in my deck", followup=True) is drawn
