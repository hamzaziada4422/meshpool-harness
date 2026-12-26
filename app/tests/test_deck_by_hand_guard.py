"""A new deck is written by the model itself, in one script, with the page parts of defaults/skills/slides, and it looks at
its own pages (owner, 26 Dec 2026: "copy as much as we can from" Claude Cowork and ChatGPT Work). Until then this file
said that every such script is refused and the slides engine builds the deck."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pptx import Presentation

from meshpool_harness import chat_text as CHAT
from meshpool_harness.agent import toolset as TS

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import Deck  # noqa: E402

ASK = "Make me a 6 slide board deck on the third quarter from these accounts"


def _tools(ask, monkeypatch, look):
    monkeypatch.setattr(CHAT, "company_look", lambda: look)

    class Chat:
        messages, root = [], "."
    TS.start(Chat, ask)
    return Chat._tools_for


def test_the_model_gets_the_page_parts_and_eyes_not_the_engine(monkeypatch):
    note = CHAT.file_note(["presentation"], ASK)
    assert "from deck import Deck" in note and "view_output" in note and "make_deck" not in note
    want = _tools(ASK, monkeypatch, False)
    assert "view_output" in want and "make_deck" not in want


def test_a_company_look_from_settings_is_still_drawn_by_the_engine(monkeypatch):
    assert "make_deck" in _tools(ASK, monkeypatch, True)
    note = CHAT.file_note(["presentation"], ASK)
    assert "make_deck" in note and "from deck import Deck" not in note


def test_every_call_in_the_note_works_as_written(tmp_path):
    """What the note shows the model is run as it stands, so the two cannot drift apart."""
    note = CHAT.file_note(["presentation"], ASK)
    lines = [x for x in note.splitlines() if x.startswith(("from deck", "d = Deck", "d.cover", "Boxes", "p.", "p.bridge"))]
    code = "\n".join(lines[:-1]).replace("Boxes, side by side or stacked: ", "").replace(", series, title=\"\", fmt=\"\"", ", series")
    code = code.replace('"Budget": [..]', '"Budget": [3, 4]').replace('"Actual": [..]', '"Actual": [2, 5]').replace(', ".."', ', "Costs"')
    code = code.replace(', ..)', ')').replace('"By 12 May"', '"By 12 May"').replace("; p.picture(b, file, about=\"\")", "")
    head = "title, under, names, series, rows = 'T', 'U', ['A', 'B'], {'Cash': [1, 2]}, [['Item', 'EUR'], ['Rent', '4.0']]\n"
    r = subprocess.run([sys.executable, "-c", head + code + "\nd.save('x.pptx')"], cwd=tmp_path, capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(APP / "defaults" / "skills" / "slides")})
    assert r.returncode == 0, r.stderr
    assert len(Presentation(tmp_path / "x.pptx").slides) == 3


def test_the_script_runs_through_the_chats_own_shell(tmp_path):
    """The guard keeps the app's folder shut, so the page parts lie beside the script, in the chat's throwaway folder."""
    from meshpool_harness.agent import check_guard as CG
    from meshpool_harness.core.tools import Workspace
    cmd = ("cat > \"$TMPDIR/build.py\" <<'EOF'\nfrom deck import Deck\nd = Deck()\np = d.page('Sales held')\n"
           "p.text(p.body, 'North grew')\nd.save('Sales.pptx')\nEOF\npython3 \"$TMPDIR/build.py\"")
    assert CG.refuse("shell", {"command": ["bash", "-lc", cmd]}, "work", tmp_path) == ""
    out = str(Workspace(tmp_path, tmp_path / "run").bash(cmd))
    assert (tmp_path / "Sales.pptx").is_file(), out


def test_the_files_sent_with_a_message_are_not_files_it_asks_for():
    from meshpool_harness import capabilities as CAP
    sent = "\n\nAttached files (in the chat): /a/Consensus.xlsx, /a/Terms note.docx, /a/Report p88.pdf"
    assert CAP.needs("I need 5 slides for Monday's board" + sent) == ["presentation"]
    assert CAP.needs("I need 5 slides and the Excel table behind them" + sent) == ["presentation", "spreadsheet"]


def test_text_stays_readable_and_what_does_not_fit_is_said(tmp_path):
    d = Deck()
    p = d.page("Costs rose")
    a, b = p.body.cols(1, 1)
    p.bullets(a.rows(1, 6)[0], *["A long point about the costs of the northern plant that goes on and on"] * 4)
    p.text(b, "Short")
    said = " ".join(w for _, w in d.save(tmp_path / "x.pptx"))
    assert "too long for its box" in said
    sizes = {r.font.size.pt for s in d.prs.slides for sh in s.shapes if sh.name == "Text" for q in sh.text_frame.paragraphs for r in q.runs}
    assert min(sizes) >= 14


def test_overlap_and_a_bridge_that_does_not_add_up_are_said(tmp_path):
    d = Deck()
    p = d.page("Profit fell")
    p.bridge(p.body, [("Budget", 10.5), ("Price", -1.6), ("Actual", 9.7)])
    p.callout(p.body, "Ask for the money")
    said = " ".join(w for _, w in d.save(tmp_path / "x.pptx"))
    assert "does not add up" in said and "overlap" in said


@pytest.mark.parametrize("rtl", [False, True])
def test_titles_are_real_placeholders_and_colours_come_from_the_theme(tmp_path, rtl):
    d = Deck(colors={"main": "7A3E2B"}, rtl=rtl)
    d.cover("Third quarter", "Board, 4 May")
    p = d.page("Sales held", source="Accounts, May")
    a, b = p.body.cols(3, 2)
    p.bars(a, ["North", "South"], {"2025": [3, 4], "2026": [4, 5]}, title="Sales, EUR million")
    p.table(b, [["Region", "Sales"], ["North", "4.0"], ["Total", "9.0"]], total=True)
    assert d.save(tmp_path / "x.pptx") == []
    deck = Presentation(tmp_path / "x.pptx")
    assert [s.shapes.title.text for s in deck.slides] == ["Third quarter", "Sales held"]
    assert (b.x < a.x) is rtl
    xml = "".join(s._element.xml for s in deck.slides if hasattr(s, "_element"))
    assert "srgbClr" not in xml
