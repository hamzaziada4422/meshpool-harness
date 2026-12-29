"""Every page of a deck is looked at before the answer: sheets of a long deck, the questions a look asks,
a new script-written deck nobody viewed, and a plain error when this install cannot draw pages."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Inches, Pt

from meshpool_harness import view as V
from meshpool_harness.agent import after_build as AB
from meshpool_harness.agent import look as L
from meshpool_harness.office_runtime import Unavailable

ASK_LOOK = (
    "Look at each page you wrote as its reader; a page the person gave you stays as it is. 1. Is the title true for every figure on the page "
    "(\"the only one\", \"the highest\")? 2. Is a part of the page empty, crowded or cut off? "
    "3. Does a chart or a figure say again what stands beside it? 4. Does one colour mean one thing "
    "in the whole deck? 5. Does a condition that matters stand only in small print? "
    "6. Does a bold start name what its line says? 7. Is something they asked to see missing, such as a measure of a comparison? Name each page "
    "that fails, repair all of them in one go, look at those once more, then stop."
)
NO_OFFICE = (
    "pages can't be drawn on this install; do not look for a program or install one; "
    "what d.save() checked stands; tell the person in one sentence that the pages were not looked at"
)


def _soffice() -> bool:
    from engines.forge.common import find_soffice
    return bool(find_soffice())


needs_office = pytest.mark.skipif(not _soffice(), reason="LibreOffice is not available here")


def _deck(path: Path, n: int, title: str = "Slide") -> Path:
    prs = Presentation()
    blank = prs.slide_layouts[6]
    for i in range(1, n + 1):
        s = prs.slides.add_slide(blank)
        box = s.shapes.add_textbox(Inches(0.5), Inches(0.4), Inches(8), Inches(1))
        run = box.text_frame.paragraphs[0].add_run()
        run.text = f"{title} {i} of {n}"
        run.font.size = Pt(28)
    prs.save(path)
    return path


def _pdf(path: Path, n: int) -> Path:
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument.new()
    for _ in range(n):
        pdf.new_page(400, 300)
    pdf.save(str(path))
    return path


def _call(path, pages=None):
    args = {"path": str(path)}
    if pages is not None:
        args["pages"] = pages
    return {"function": {"name": "view_output", "arguments": json.dumps(args)}}


class _WS:
    def __init__(self):
        self.turn_files, self.commands = set(), []


class _Agent:
    def __init__(self, root):
        self.root = Path(root)
        self.ws = _WS()
        self.trace = []
        self.messages = [{"role": "user", "content": "Make a short deck of the quarter."}]
        self.id = "t"
        self.plan = False
        self._asked_text = "Make a short deck of the quarter."
        self._turn_started = time.time() - 5
        self._turn_no = 1
        self.events = []

    def emit(self, e):
        self.events.append(e)

    def _check_stop(self):
        return None

    def _trace_note(self, *a, **k):
        return None

    def _model_is_blind(self):
        return False

    def current_model(self):
        return "local/see"


def _png(path: Path) -> Path:
    Image.new("RGB", (40, 30), "white").save(path)
    return path


# ---------- 1. all pages of a longer deck ------------------------------------------------------------------------------
@needs_office
def test_a_long_deck_is_drawn_as_sheets_of_four(tmp_path):
    p = _deck(tmp_path / "long.pptx", 12)
    r = V.render(str(p), out_dir=tmp_path / "out")
    labels = [lb for lb, _ in r["shots"]]
    assert labels == ["pages 1 to 4 of 12", "pages 5 to 8 of 12", "pages 9 to 12 of 12"]
    notes = " ".join(r["notes"]).lower()
    assert "every page" in notes and "small" in notes and "pages" in notes
    for _, f in r["shots"]:
        with Image.open(f) as im:
            assert im.width == 1800
    assert "Slide 1 of 12" in V.texts[r["shots"][0][1]]
    assert "Slide 4 of 12" in V.texts[r["shots"][0][1]]
    assert "Slide 12 of 12" in V.texts[r["shots"][2][1]]
    seen = V.reading(r["shots"])
    assert "Slide 1 of 12" in seen and "Slide 12 of 12" in seen


@needs_office
def test_eight_pages_pages_asked_and_other_files_stay_as_they_are(tmp_path):
    eight = _deck(tmp_path / "eight.pptx", 8)
    r = V.render(str(eight), out_dir=tmp_path / "e")
    assert [lb for lb, _ in r["shots"]] == [f"page {i} of 8" for i in range(1, 9)]
    long = _deck(tmp_path / "long.pptx", 12)
    asked = V.render(str(long), pages="2,5", out_dir=tmp_path / "p")
    assert [lb for lb, _ in asked["shots"]] == ["page 2 of 12", "page 5 of 12"]
    pdf = _pdf(tmp_path / "long.pdf", 12)
    pages = V.render(str(pdf), out_dir=tmp_path / "d")
    assert len(pages["shots"]) == 8
    assert pages["shots"][0][0] == "page 1 of 12"
    assert any("first 8" in n for n in pages["notes"])


@needs_office
def test_a_deck_over_thirty_two_pages_stops_at_thirty_two(tmp_path):
    p = _deck(tmp_path / "huge.pptx", 34)
    r = V.render(str(p), out_dir=tmp_path / "out")
    assert len(r["shots"]) == 8
    assert r["shots"][0][0] == "pages 1 to 4 of 34"
    assert r["shots"][-1][0] == "pages 29 to 32 of 34"
    assert "Only the first 32 are shown small" in " ".join(r["notes"]) and "Every page" not in " ".join(r["notes"])


def test_a_whole_deck_look_counts_the_pages_it_showed(tmp_path):
    long = _deck(tmp_path / "long.pptx", 12)
    assert AB.parts("view_output", _call(long)) == [str(i) for i in range(1, 13)]
    huge = _deck(tmp_path / "huge.pptx", 40)
    assert AB.parts("view_output", _call(huge)) == [str(i) for i in range(1, 33)]
    eight = _deck(tmp_path / "eight.pptx", 8)
    assert AB.parts("view_output", _call(eight)) == [str(i) for i in range(1, 9)]
    assert AB.parts("view_output", _call(long, "9-12")) == ["9", "10", "11", "12"]
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF")
    assert AB.parts("view_output", _call(pdf)) == [str(i) for i in range(1, 9)]


# ---------- 2. what to look for ----------------------------------------------------------------------------------------
def test_view_output_asks_the_reader_questions_once_before_the_page_text(tmp_path, monkeypatch):
    from meshpool_harness.agent import browser_mcp_server as BM
    shot = _png(tmp_path / "p.png")
    V.texts[shot] = "Quarter sales"

    def fake_render(path, pages=None, out_dir=None, launch=None, width=1280):
        return {"kind": "office", "shots": [("page 1 of 1", shot)], "notes": ["1 page in all."],
                "file": str(tmp_path / "q.pptx")}

    monkeypatch.setattr(V, "render", fake_render)
    (tmp_path / "q.pptx").write_bytes(b"PK")
    out = BM.view_output(str(tmp_path / "q.pptx"))
    body = out[0]["text"]
    assert ASK_LOOK in body
    assert body.index(ASK_LOOK) < body.index("Quarter sales")
    assert body.count(ASK_LOOK) == 1
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF")

    def fake_pdf(path, pages=None, out_dir=None, launch=None, width=1280):
        return {"kind": "pdf", "shots": [("page 1 of 1", shot)], "notes": ["1 page in all."], "file": str(pdf)}

    monkeypatch.setattr(V, "render", fake_pdf)
    other = BM.view_output(str(pdf))
    assert ASK_LOOK not in other[0]["text"]


def test_the_look_questions_are_a_constant_in_view():
    assert V.LOOK_QUESTIONS == ASK_LOOK


# ---------- 3. a deck nobody looked at ---------------------------------------------------------------------------------
def _ready(proj, n=3, name="quarter.pptx"):
    deck = _deck(proj / name, n)
    a = _Agent(proj)
    a.ws.turn_files.add(str(deck))
    a.trace = [{"tool": "bash", "ok": True}]
    g = {"t0": time.time() - 5, "trace0": 0, "decks0": {}, "req": a._asked_text}
    return a, g, deck


def _clean_render(tmp_path, n, sheets=False):
    shots = []
    if sheets:
        for i, start in enumerate(range(1, n + 1, 4)):
            end = min(start + 3, n)
            shots.append((f"pages {start} to {end} of {n}", _png(tmp_path / f"s{i}.png")))
    else:
        for i in range(1, n + 1):
            shots.append((f"page {i} of {n}", _png(tmp_path / f"p{i}.png")))
    return {"findings": [], "shots": shots, "text": "\n".join(f"[{lb}] x" for lb, _ in shots),
            "pages": {"shown": list(range(1, n + 1)), "total": n}}


def test_a_new_script_deck_nobody_looked_at_is_sent_back_once(proj_home, tmp_path, monkeypatch):
    proj = proj_home
    a, g, deck = _ready(proj, 3)
    drawn = []

    def render_doc(path, out_dir, tag="r1", request="", added=None, all_pages=False):
        drawn.append({"path": path, "all_pages": all_pages})
        return _clean_render(tmp_path, 3)

    monkeypatch.setattr(L, "render_doc", render_doc)
    again, final = L._gate(a, g, "The deck is ready: quarter.pptx.")
    assert again is True
    assert drawn and drawn[0]["all_pages"] is True
    assert g["look"]["rounds"] == 1
    msg = a.messages[-1]
    text = msg["content"] if isinstance(msg["content"], str) else " ".join(
        p.get("text", "") for p in msg["content"] if isinstance(p, dict))
    assert ASK_LOOK in text
    pics = [p for p in (msg["content"] if isinstance(msg["content"], list) else []) if p.get("type") == "image_url"]
    assert len(pics) == 3
    again2, final2 = L._gate(a, g, "Looked, nothing to change.")
    assert again2 is False
    assert g["look"]["rounds"] == 1


@needs_office
def test_the_send_back_with_the_real_drawing_carries_all_pages(proj_home):
    a, g, _ = _ready(proj_home, 6)
    again, _ = L._gate(a, g, "The deck is ready: quarter.pptx.")
    assert again is True
    content = a.messages[-1]["content"]
    assert ASK_LOOK in content[0]["text"] and "Slide 6 of 6" in content[0]["text"]
    assert "pages 1 to 4 of 6, pages 5 to 6 of 6" in content[0]["text"]
    assert len([p for p in content if p.get("type") == "image_url"]) == 2
    again, _ = L._gate(a, g, "Looked, nothing to change.")
    assert again is False and g["look"]["rounds"] == 1


def test_a_looked_at_deck_gets_no_extra_round(proj_home, tmp_path, monkeypatch):
    a, g, deck = _ready(proj_home, 3)
    a.trace = [{"tool": "bash", "ok": True}, {"tool": "view_output", "ok": True}]
    monkeypatch.setattr(L, "render_doc", lambda *a, **k: _clean_render(tmp_path, 3))
    again, final = L._gate(a, g, "The deck is ready.")
    assert again is False
    assert not any(m.get("role") == "user" and ASK_LOOK in str(m.get("content")) for m in a.messages)


def _booked(proj, *changed):
    return SimpleNamespace(root=str(proj), turns=lambda: [{"n": 1, "done": False, "changed": [dict(zip(("path", "status"), c)) for c in changed]}])


def test_a_deck_built_in_the_background_and_viewed_is_not_sent_back(proj_home, tmp_path, monkeypatch):
    """The build came through bash_start, so no step before the view looks like a write; the ls after it does."""
    a, g, _ = _ready(proj_home, 3)
    a.trace = [{"tool": "bash_start", "ok": True, "arg": "python make.py"}, {"tool": "bash_output", "ok": True},
               {"tool": "mcp__meshpool_browser__view_output", "ok": True, "arg": '{"path": "final-notes.pptx"}'}, {"tool": "bash", "ok": True, "arg": "python tidy.py; mv final-notes.pptx quarter.pptx"}]
    g["decks0"] = {"notes.pptx": {"sha": "x"}}
    monkeypatch.setattr(L, "render_doc", lambda *a, **k: _clean_render(tmp_path, 3))
    assert L._gate(a, g, "The deck is ready.")[0] is False


def test_the_persons_deck_in_a_subfolder_is_not_sent_back(proj_home, tmp_path, monkeypatch):
    a, g, _ = _ready(proj_home, 3)
    (proj_home / "sub").mkdir()
    theirs = _deck(proj_home / "sub" / "theirs.pptx", 3)
    a.ws.turn_files.clear()
    a.ws.turn_files.add(str(theirs))
    monkeypatch.setattr(L, "render_doc", lambda *a, **k: _clean_render(tmp_path, 3))
    a.checkpoint = _booked(proj_home, ("sub/theirs.pptx", "modified"))
    assert L._gate(a, dict(g), "Updated the deck.")[0] is False
    a.checkpoint = None                                          # nothing says whether it is new: no round
    assert L._gate(a, dict(g), "Updated the deck.")[0] is False
    a.checkpoint = _booked(proj_home, ("sub/theirs.pptx", "added"))
    assert L._gate(a, dict(g), "The deck is ready.")[0] is True


def test_a_view_of_the_persons_own_deck_is_no_look_at_the_new_one(proj_home, tmp_path, monkeypatch):
    a, g, _ = _ready(proj_home, 3)
    g["decks0"] = {"last year.pptx": {"sha": "x"}}
    a.trace = [{"tool": "view_output", "ok": True, "arg": '{"path": "old/last year.pptx", "pages": "1"}'}, {"tool": "bash", "ok": True}]
    monkeypatch.setattr(L, "render_doc", lambda *a, **k: _clean_render(tmp_path, 3))
    assert L._gate(a, g, "The deck is ready.")[0] is True


@pytest.mark.parametrize("cmd", ["mv incoming/user.pptx handout.pptx", "cp incoming/user.pptx handout.pptx", "curl -o handout.pptx https://x.test/a.pptx"])
def test_a_deck_that_was_only_moved_copied_or_fetched_is_not_sent_back(proj_home, tmp_path, monkeypatch, cmd):
    a, g, _ = _ready(proj_home, 3, "handout.pptx")
    a.trace = [{"tool": "bash", "ok": True, "arg": cmd}]
    monkeypatch.setattr(L, "render_doc", lambda *a, **k: _clean_render(tmp_path, 3))
    a.checkpoint = _booked(proj_home, ("handout.pptx", "added"))
    assert L._gate(a, dict(g), "It is there.")[0] is False
    a.trace.append({"tool": "bash", "ok": True, "arg": "python3 check.py"})
    a.checkpoint = _booked(proj_home, ("handout.pptx", "added"), ("incoming/user.pptx", "deleted"))
    assert L._gate(a, dict(g), "It is there.")[0] is False


def test_an_edited_deck_that_existed_before_is_not_sent_back_when_clean(proj_home, tmp_path, monkeypatch):
    deck = _deck(proj_home / "old.pptx", 3)
    a = _Agent(proj_home)
    a.ws.turn_files.add(str(deck))
    a.trace = [{"tool": "bash", "ok": True}]
    g = {"t0": time.time() - 5, "trace0": 0, "decks0": {"old.pptx": {"sha": "x"}}, "req": a._asked_text}
    monkeypatch.setattr(L, "render_doc", lambda *a, **k: _clean_render(tmp_path, 3))
    again, _ = L._gate(a, g, "Updated old.pptx.")
    assert again is False


def test_a_blind_model_gets_no_extra_round_for_an_unlooked_deck(proj_home, tmp_path, monkeypatch):
    a, g, deck = _ready(proj_home, 3)
    monkeypatch.setenv("MH_VISION", "0")
    monkeypatch.setattr(L, "render_doc", lambda *a, **k: _clean_render(tmp_path, 3))
    again, final = L._gate(a, g, "The deck is ready.")
    assert again is False
    assert "Checked:" in final


def test_hand_over_plan_and_the_off_switch_still_end_the_look(proj_home, tmp_path, monkeypatch):
    a, g, deck = _ready(proj_home, 3)
    monkeypatch.setattr(L, "render_doc", lambda *a, **k: _clean_render(tmp_path, 3))
    a.messages[-1]["content"] = "give me the file now"
    a._asked_text = "give me the file now"
    again, _ = L._gate(a, g, "Here it is.")
    assert again is False
    a2, g2, _ = _ready(proj_home, 3, "b.pptx")
    a2.plan = True
    again, final = L._gate(a2, g2, "Plan only.")
    assert again is False and final == "Plan only."
    a3, g3, _ = _ready(proj_home, 3, "c.pptx")
    monkeypatch.setenv("MH_LOOK_REVIEW", "0")
    again, final = L._gate(a3, g3, "Done.")
    assert again is False and final == "Done."


def test_a_failed_drawing_is_not_sent_back(proj_home, monkeypatch):
    a, g, deck = _ready(proj_home, 3)
    monkeypatch.setattr(L, "render_doc", lambda *a, **k: {"error": "could not draw", "findings": [], "shots": []})
    again, final = L._gate(a, g, "The deck is ready.")
    assert again is False
    assert "could not draw" in final


@needs_office
def test_render_doc_shows_every_page_of_an_unlooked_deck(tmp_path):
    short = _deck(tmp_path / "short.pptx", 4)
    r = L.render_doc(str(short), tmp_path / "s", all_pages=True)
    assert not r.get("error"), r
    assert [lb for lb, _ in r["shots"]] == [f"page {i} of 4" for i in range(1, 5)]
    mid = _deck(tmp_path / "mid.pptx", 6)
    r = L.render_doc(str(mid), tmp_path / "m", all_pages=True)
    assert not r.get("error"), r
    assert [lb for lb, _ in r["shots"]] == ["pages 1 to 4 of 6", "pages 5 to 6 of 6"]
    long = _deck(tmp_path / "long.pptx", 12)
    r = L.render_doc(str(long), tmp_path / "l", all_pages=True)
    assert not r.get("error"), r
    assert len(r["shots"]) == 3
    assert r["shots"][0][0].startswith("pages 1 to 4")
    today = L.render_doc(str(long), tmp_path / "t")
    assert not today.get("error"), today
    assert len(today["shots"]) <= 4
    assert all(lb.startswith("page ") for lb, _ in today["shots"])


def test_message_carries_the_questions_and_up_to_eight_sheets(tmp_path):
    shots = [(f"pages {i} to {i+3} of 32", _png(tmp_path / f"s{i}.png")) for i in range(1, 32, 4)]
    res = {"findings": [], "shots": shots, "text": "pages", "pages": {"shown": list(range(1, 33)), "total": 32},
           "ask": True}
    msg = L.message("doc", {"label": "long.pptx", "files": [tmp_path / "long.pptx"]}, res, "make a deck", False)
    text = msg["content"][0]["text"]
    assert ASK_LOOK in text
    pics = [p for p in msg["content"] if p.get("type") == "image_url"]
    assert len(pics) == 8


def test_a_repair_that_made_it_worse_is_still_undone(proj_home, tmp_path, monkeypatch):
    a, g, deck = _ready(proj_home, 3)
    n = {"i": 0}

    def render_doc(path, out_dir, tag="r1", **kw):
        n["i"] += 1
        if n["i"] == 1:
            return _clean_render(tmp_path, 3)
        return {"findings": [{"rule": "layout", "msg": "text over other text", "sel": "", "views": []}],
                "shots": _clean_render(tmp_path, 3)["shots"], "text": "x",
                "pages": {"shown": [1, 2, 3], "total": 3}}

    monkeypatch.setattr(L, "render_doc", render_doc)
    again, _ = L._gate(a, g, "The deck is ready.")
    assert again is True
    deck.write_bytes(deck.read_bytes() + b"x")
    again2, final = L._gate(a, g, "Fixed.")
    assert again2 is False
    assert "undone" in final or g.get("look_undone") or "Checked:" in final


def _title(deck: Path) -> str:
    return Presentation(str(deck)).slides[0].shapes[0].text_frame.text


def _sent_back(proj, tmp_path, monkeypatch, then=None):
    """A new clean deck of five pages, built by a tool under the real journal and sent back for one look."""
    from meshpool_harness.checkpoints import Checkpoints
    a, g, deck = _ready(proj, 5)
    deck.unlink()
    a.checkpoint = Checkpoints(str(proj), tmp_path / "store", mode="journal")
    a.checkpoint.begin_turn("a deck")
    with a.checkpoint.tool("bash", {"command": "python make.py"}):
        _deck(deck, 5)
    clean = _clean_render(tmp_path, 5)
    draws = [clean, {**clean, "findings": then or []}]
    monkeypatch.setattr(L, "render_doc", lambda *a, **k: draws.pop(0))
    assert L._gate(a, g, "The deck is ready.")[0] is True
    return a, g, deck


WORSE = [{"rule": "layout", "msg": "text over other text", "sel": "", "views": []}]


@pytest.mark.parametrize("tool", ["bash", "bash_many", "run_code", "mcp__meshpool_office__add_chart"])
def test_a_repair_after_a_look_without_findings_stays(proj_home, tmp_path, monkeypatch, tool):
    """No check asked for it, so no check can say that it helped: it stays unless it made something worse."""
    a, g, deck = _sent_back(proj_home, tmp_path, monkeypatch)
    with a.checkpoint.tool(tool, {}):
        _deck(deck, 5, "Better title")
    again, final = L._gate(a, g, "The title says what the page shows now.")
    assert again is False and _title(deck) == "Better title 1 of 5"
    assert "undone" not in final and "changed it" in final and not g.get("look_undone")


@pytest.mark.parametrize("tool", ["bash", "bash_many", "run_code", "mcp__meshpool_office__add_chart"])
@pytest.mark.parametrize("bad", ["fault", "pages lost", "deck gone"])
def test_a_repair_after_a_look_that_made_it_worse_is_put_back(proj_home, tmp_path, monkeypatch, tool, bad):
    a, g, deck = _sent_back(proj_home, tmp_path, monkeypatch, WORSE if bad == "fault" else None)
    deck_words = "Slide with a good many more words on it"
    with a.checkpoint.tool(tool, {}):
        deck.unlink() if bad == "deck gone" else _deck(deck, 5 if bad == "fault" else 1, deck_words if bad == "fault" else "Slide")
    if bad == "deck gone":
        monkeypatch.setattr(L, "hand_over_now", lambda *a: True)
    assert L._gate(a, g, "Fixed.")[0] is False
    assert len(Presentation(str(deck)).slides) == 5 and _title(deck) == "Slide 1 of 5"


@pytest.mark.parametrize("now", [False, True])
@pytest.mark.parametrize("step", [None, "ls -l quarter.pptx", "python make.py"])
def test_what_the_person_saves_during_the_look_is_never_put_back(proj_home, tmp_path, monkeypatch, step, now):
    """The file is no longer what a tool left in it, so it is the person's, also when the checks like it less."""
    a, g, deck = _sent_back(proj_home, tmp_path, monkeypatch, WORSE)
    if step and "make" in step:
        with a.checkpoint.tool("bash", {"command": step}):
            _deck(deck, 5, "Better title")
    _deck(deck, 1, "Mine")
    if step and "ls" in step:
        with a.checkpoint.tool("bash", {"command": step}):
            pass
    if now:
        monkeypatch.setattr(L, "hand_over_now", lambda *a: True)
    again, final = L._gate(a, g, "Looked, nothing to change.")
    assert again is False and _title(deck) == "Mine 1 of 1"
    assert "undone" not in final and "changed it" not in final


def test_without_a_journal_the_file_is_left_alone(proj_home, tmp_path, monkeypatch):
    a, g, deck = _sent_back(proj_home, tmp_path, monkeypatch, WORSE)
    a.checkpoint.end_turn()
    _deck(deck, 1, "Whose")
    assert L._gate(a, g, "Fixed.")[0] is False and _title(deck) == "Whose 1 of 1"


# ---------- 4. no LibreOffice ------------------------------------------------------------------------------------------
def test_view_output_without_libreoffice_says_not_to_install_one(tmp_path, monkeypatch):
    from meshpool_harness.agent import browser_mcp_server as BM
    from meshpool_harness.agent.mcp_stdio import ToolFailed
    p = tmp_path / "q.pptx"
    p.write_bytes(b"PK")

    def boom(*a, **k):
        raise Unavailable()

    monkeypatch.setattr(V, "render", boom)
    with pytest.raises(ToolFailed) as e:
        BM.view_output(str(p))
    msg = str(e.value)
    assert "pages can't be drawn on this install" in msg
    assert "do not look for a program or install one" in msg
    assert "d.save()" in msg
    assert "not looked at" in msg
    assert "Run view_output once more" not in msg


def test_view_output_with_libreoffice_keeps_the_old_draw_error(tmp_path, monkeypatch):
    from meshpool_harness.agent import browser_mcp_server as BM
    from meshpool_harness.agent.mcp_stdio import ToolFailed
    p = tmp_path / "q.pptx"
    p.write_bytes(b"PK")

    def boom(*a, **k):
        raise RuntimeError("conversion failed")

    monkeypatch.setattr(V, "render", boom)
    with pytest.raises(ToolFailed) as e:
        BM.view_output(str(p))
    assert str(e.value) == (
        "conversion failed\nThe pages were not drawn, so they were not checked. Run view_output once more. If "
        "it fails again, say in your answer that the pages were not checked visually, and why.")


@pytest.fixture
def proj_home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_LOOK_REVIEW", "1")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    monkeypatch.delenv("MH_VISION", raising=False)
    from meshpool_harness import config as C
    C.ensure_home()
    p = tmp_path / "proj"
    p.mkdir()
    return p
