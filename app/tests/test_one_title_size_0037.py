"""0.0.37: every content slide carries one title size (the Edita deck set titles at 25, 22 and 20 pt by length)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

LONG = ("A much longer action title that runs across two full lines of the slide and needs a smaller size to fit "
        "there because it keeps going with more words and clauses")


def _sizes(path):
    from pptx import Presentation
    out = []
    for s in Presentation(str(path)).slides:
        for sh in s.shapes:
            if sh.name.lower().startswith("title") and sh.has_text_frame:
                out.append(max(r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs if r.font.size))
    return out


def _deck(tmp_path, monkeypatch, on=True):
    from engines.forge.render import render
    monkeypatch.setenv("MH_LIBRARY_PICK", "0")
    monkeypatch.setenv("MH_ONE_TITLE_SIZE", "1" if on else "0")
    sl = [{"archetype": "cover", "title": "Edita"},
          {"archetype": "grid", "layout": "full", "title": "Short title",
           "parts": [{"type": "text", "bullets": [{"text": "One point"}]}]},
          {"archetype": "grid", "layout": "full", "title": LONG,
           "parts": [{"type": "text", "bullets": [{"text": "Another point"}]}]}]
    out = tmp_path / "d.pptx"
    render(sl, str(out), fix_labels=False)
    return _sizes(out)


def test_content_titles_share_one_size(tmp_path, monkeypatch):
    sizes = _deck(tmp_path, monkeypatch)
    assert len(set(sizes[1:])) == 1 and sizes[0] > sizes[1]       # the cover keeps its own


def test_the_pass_can_be_turned_off(tmp_path, monkeypatch):
    sizes = _deck(tmp_path, monkeypatch, on=False)
    assert len(set(sizes[1:])) == 2
