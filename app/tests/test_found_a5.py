"""PR 6, A5: every file a turn hands over is looked at, and the closing line names the file it is about (found.md c16). It
took one file, the newest: slides and a report made together had the report drawn, and "text over other text" from the
slides stood under the report's name. The model is a script, the pictures are stand-ins except in the last test."""
import os
import re
import shutil
import threading
import time
from pathlib import Path

import pytest

from meshpool_harness import checks as CK
from meshpool_harness.agent import core, look as L
from tests.test_look_review import Model, _env, agent, call, proj, reviews, text_of  # noqa: F401

ASK = "Make the slides for the board and a one-page report on October"
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\xdac"
       b"d\xf8\xcfP\x0f\x00\x03\x86\x01\x80Z4}k\x00\x00\x00\x00IEND\xaeB`\x82")


def deck(path, bad=False):
    """One slide with two lines of text. bad: the second is drawn over the first."""
    from pptx import Presentation
    from pptx.util import Inches, Pt
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    for y, t in ((2.0, "Costs rose by four percent in October"), (2.1 if bad else 4.0, "Cash is fine until the end of June")):
        b = s.shapes.add_textbox(Inches(1), Inches(y), Inches(8), Inches(0.6))
        b.text_frame.text = t
        b.text_frame.paragraphs[0].runs[0].font.size = Pt(24)
    p.save(path)


def word(path, text="October was a good month."):
    import docx
    d = docx.Document()
    d.add_paragraph(text)
    d.save(path)


def book(path):
    import openpyxl
    wb = openpyxl.Workbook()
    wb.active.append(["Line", "EGP"])
    wb.save(path)


def files(proj, *names, bad=()):  # noqa: F811
    """These files, made in this order by the turn."""
    out = []
    for i, n in enumerate(names):
        p = proj / n
        {".pptx": lambda: deck(p, n in bad), ".docx": lambda: word(p), ".xlsx": lambda: book(p)}.get(
            p.suffix, lambda: p.write_bytes(PNG))()
        t = time.time() - 60 + i * 5
        os.utime(p, (t, t))
        out.append(p)
    return out


class Drawn:
    """render_doc's stand-in: which files were drawn, and what each was found to have."""
    def __init__(self, tmp_path, found=None, broken=(), then=None):
        self.names, self.found, self.broken, self.then, self.dir = [], found or {}, broken, then, tmp_path / "drawn"
        self.dir.mkdir()

    def __call__(self, path, out_dir, tag="r1", **kw):
        n = Path(path).name
        self.names.append(n)
        if self.then:
            self.then(n)
        if n in self.broken or "*" in self.broken:
            return {"error": f"could not draw {n}: LibreOffice is not installed", "findings": [], "shots": []}
        shot = self.dir / f"{len(self.names)}.png"
        shot.write_bytes(PNG)
        return {"findings": [dict(f) for f in self.found.get(n, [])], "shots": [("page 1 of 1", str(shot))],
                "text": f"[page 1 of 1]\nThe words of {n}", "pages": {"shown": [1], "total": 1}}


def look(proj, made, draw, ask=ASK, trace=()):  # noqa: F811
    """The look at the end of a turn that made these files: (sent back?, the closing line, the agent)."""
    a, ev = agent(proj)
    a.ws.turn_files = {str(p) for p in made}
    a.trace = list(trace)
    again, _ = L.gate(a, {"t0": time.time() - 300, "cmd0": 0, "trace0": 0, "req": ask}, "Made them.", render_doc_fn=draw)
    return again, (getattr(a, "last_look", None) or {}).get("line", ""), a


TODO = [{"rule": "placeholder", "msg": 'page 1 of 1: placeholder or error text "TBD"', "sel": "", "views": []}]


# ---------- every file ----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("names", [("Board.pptx", "Report.docx"), ("Report.docx", "Board.pptx"), ("Memo.docx", "Memo AR.docx"),
                                   ("Memo AR.docx", "Memo.docx"), ("November.xlsx", "Memo.docx"), ("Memo.docx", "November.xlsx"),
                                   ("Board.pptx", "November.xlsx", "Memo.docx"), ("Board.pptx", "Report.pdf")])
def test_every_file_of_the_turn_is_drawn_and_named(proj, tmp_path, names):  # noqa: F811
    draw = Drawn(tmp_path)
    again, line, _ = look(proj, files(proj, *names), draw)
    assert not again and sorted(draw.names) == sorted(names)
    assert line.startswith("Checked: looked at ") and all(n in line for n in names), line
    assert CK.footer(line)[0] == "Checked · all good"


def test_decks_first_and_three_at_most(proj, tmp_path):  # noqa: F811
    draw = Drawn(tmp_path)
    names = ["Board.pptx", "Investors.pptx", "Memo.docx", "November.xlsx", "Report.docx"]
    _, line, _ = look(proj, files(proj, *names), draw)
    assert len(draw.names) == 3 and set(draw.names[:2]) == {"Board.pptx", "Investors.pptx"}, draw.names
    left = [n for n in names if n not in draw.names]
    assert not any(n in line for n in left) or "not" in line, "a file nobody looked at is not called looked at"


def test_pictures_and_scripts_the_files_were_made_with_are_not_drawn(proj, tmp_path):  # noqa: F811
    draw = Drawn(tmp_path)
    made = files(proj, "Board.pptx", "Report.docx", "chart.png", "page-1.png")
    (proj / "build.py").write_text("print(1)\n")
    look(proj, [*made, proj / "build.py"], draw)
    assert sorted(draw.names) == ["Board.pptx", "Report.docx"]


@pytest.mark.parametrize("order", [("Memo.docx", "Memo AR.docx"), ("Memo AR.docx", "Memo.docx")])
def test_what_is_wrong_is_said_of_the_file_that_has_it(proj, tmp_path, order):  # noqa: F811
    _, line, _ = look(proj, files(proj, *order), Drawn(tmp_path, {"Memo AR.docx": TODO}), "A memo and its Arabic translation")
    m = re.search(r"still open: (.*)", line)
    assert m and "placeholder text" in m.group(1) and "Memo AR.docx" in m.group(1), line
    assert "Memo.docx" not in m.group(1), line
    assert CK.footer(line)[0].startswith("Checked · 1 to look at"), CK.footer(line)


def script(code, cid):
    cmd = f"python3 - <<'EOF'\n{code}EOF"

    def pick(names):
        if "exec_command" in names:
            return call("exec_command", {"cmd": cmd}, cid)
        return call("bash", {"command": cmd}, cid) if "bash" in names else call("shell", {"command": ["bash", "-lc", cmd]}, cid)
    return pick


def turn(proj, monkeypatch, tmp_path, order, blind=False):  # noqa: F811
    """A whole turn: bad slides and a report, one message back, the slides repaired."""
    ready = tmp_path / "ready"
    ready.mkdir()
    deck(ready / "bad.pptx", bad=True)
    deck(ready / "good.pptx")
    word(ready / "r.docx")
    put = {"Board.pptx": f"shutil.copyfile({str(ready / 'bad.pptx')!r}, 'Board.pptx')\n",
           "Report.docx": f"shutil.copyfile({str(ready / 'r.docx')!r}, 'Report.docx')\n"}
    draw = Drawn(tmp_path)
    monkeypatch.setattr(L, "render_doc", draw)
    Model(monkeypatch, [script("import shutil, time\n" + "time.sleep(0.05)\n".join(put[n] for n in order), "c1"), "Both are ready.",
                        script(f"import shutil\nshutil.copyfile({str(ready / 'good.pptx')!r}, 'Board.pptx')\n", "c2"), "Both are ready now."])
    a, ev = agent(proj)
    if blind:
        from meshpool_harness import providers as PV
        a._no_vision_models = {PV.split(a.current_model())[1]}
    from tests.test_look_review import journal
    journal(a, proj)
    return a, a.send(ASK), draw


@pytest.mark.parametrize("order", [("Board.pptx", "Report.docx"), ("Report.docx", "Board.pptx")])
def test_bad_slides_beside_a_report_go_back_by_name_and_the_line_names_the_repair(proj, monkeypatch, tmp_path, order):  # noqa: F811
    a, final, draw = turn(proj, monkeypatch, tmp_path, order)
    rv = reviews(a)
    assert len(rv) == 1, "one message back, as before"
    said = text_of(rv[0])
    wrong = [x for x in said.splitlines() if "overlaps other text" in x]
    assert wrong and all("Board.pptx" in x and "Report.docx" not in x for x in wrong), wrong
    assert {"Board.pptx", "Report.docx"} <= set(draw.names)
    assert "The words of Board.pptx" in said and "The words of Report.docx" in said
    assert sum(p.get("type") == "image_url" for p in rv[0]["content"]) == 2 <= L.MAX_IMAGES
    line = a.last_look["line"]
    fixed = re.search(r"fixed ([^;]*)", line)
    assert fixed and "Board.pptx" in fixed.group(1) and "Report.docx" not in fixed.group(1), line
    assert CK.footer(line)[0] == "Checked · fixed 1 thing"


def test_a_model_that_cannot_see_pictures_gets_the_words_of_both(proj, monkeypatch, tmp_path):  # noqa: F811
    a, _, _ = turn(proj, monkeypatch, tmp_path, ("Board.pptx", "Report.docx"), blind=True)
    rv = reviews(a)
    assert len(rv) == 1 and isinstance(rv[0]["content"], str)
    assert "The words of Board.pptx" in rv[0]["content"] and "The words of Report.docx" in rv[0]["content"]


# ---------- one file: as before ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["Board.pptx", "Memo.docx", "November.xlsx"])
def test_one_file_reads_as_it_did(proj, tmp_path, name):  # noqa: F811
    draw = Drawn(tmp_path)
    again, line, _ = look(proj, files(proj, name), draw)
    assert (again, draw.names, line) == (False, [name], f"Checked: looked at {name}; no problems found.")


def test_one_file_with_something_open_reads_as_it_did(proj, tmp_path):  # noqa: F811
    _, line, _ = look(proj, files(proj, "Memo.docx"), Drawn(tmp_path, {"Memo.docx": TODO}), "A memo")
    assert line == "Checked: looked at Memo.docx; still open: placeholder text."


def test_a_look_the_model_took_itself_still_counts(proj, tmp_path):  # noqa: F811
    draw = Drawn(tmp_path)
    steps = [{"tool": "bash", "ok": True}, {"tool": "view_output", "ok": True}]
    look(proj, files(proj, "Board.pptx", "Report.docx"), draw, trace=steps)
    assert draw.names == []


def test_files_only_turned_into_a_pdf_are_not_judged(proj, tmp_path):  # noqa: F811
    p = proj / "Memo.pdf"
    p.write_bytes(b"%PDF-1.4\n%%EOF\n")
    draw = Drawn(tmp_path)
    _, line, _ = look(proj, [p], draw, "convert Memo.docx to pdf")
    assert draw.names == [] and line == "Checked: Memo.pdf was made and opens."


# ---------- it cannot be drawn, or Stop ---------------------------------------------------------------------------------------------
def test_without_libreoffice_there_is_one_plain_sentence_and_no_all_good(proj, tmp_path):  # noqa: F811
    again, line, _ = look(proj, files(proj, "Board.pptx", "Report.docx"), Drawn(tmp_path, broken="*"))
    assert not again and line.startswith("Checked: could not draw "), line
    assert "Board.pptx" in line and "Report.docx" in line and "no problems" not in line
    assert line.count("LibreOffice is not installed") == 1 and len(re.findall(r"\.(?:\s|$)", line)) == 1, line
    assert CK.footer(line)[0] == "Not checked"


@pytest.mark.parametrize("broken", ["Board.pptx", "Report.docx"])
def test_one_that_could_not_be_drawn_is_named_and_the_other_is_still_looked_at(proj, tmp_path, broken):  # noqa: F811
    draw = Drawn(tmp_path, broken=(broken,))
    _, line, _ = look(proj, files(proj, "Board.pptx", "Report.docx"), draw)
    other = "Report.docx" if broken == "Board.pptx" else "Board.pptx"
    assert other in draw.names and other in line
    assert re.search(r"could not (?:draw|look at) " + re.escape(broken), line), line
    assert "all good" not in CK.footer(line)[0], CK.footer(line)


def test_stop_between_two_files_draws_no_more(proj, tmp_path):  # noqa: F811
    a, _ = agent(proj)
    draw = Drawn(tmp_path, then=lambda n: setattr(a, "_stop", True))
    a.ws.turn_files = {str(p) for p in files(proj, "Board.pptx", "Report.docx")}
    with pytest.raises(core.Interrupted):
        L.gate(a, {"t0": time.time() - 300, "cmd0": 0, "trace0": 0, "req": ASK}, "Made them.", render_doc_fn=draw)
    assert len(draw.names) == 1


@pytest.mark.parametrize("names", [("Board.pptx",), ("Board.pptx", "Report.docx")])
def test_stop_while_a_file_is_drawn_ends_the_turn_at_once(proj, tmp_path, names):  # noqa: F811
    """Drawing a long deck takes LibreOffice many seconds: Stop does not wait for it."""
    a, _ = agent(proj)
    a.ws.turn_files = {str(p) for p in files(proj, *names)}
    ended, begun = threading.Event(), threading.Event()

    def slow(n):
        begun.set()
        ended.wait(12)
    timer = threading.Thread(target=lambda: (begun.wait(10), time.sleep(0.3), a.stop()), daemon=True)
    timer.start()
    t = time.monotonic()
    try:
        with pytest.raises(core.Interrupted):
            L.gate(a, {"t0": time.time() - 300, "cmd0": 0, "trace0": 0, "req": ASK}, "Made them.", render_doc_fn=Drawn(tmp_path, then=slow))
        assert time.monotonic() - t < 4
    finally:
        ended.set()


@pytest.mark.skipif(not (os.environ.get("MH_ALLOW_SYSTEM_SOFFICE") and shutil.which("soffice")), reason="LibreOffice not available")
def test_real_slides_and_a_real_report_are_both_drawn(proj):  # noqa: F811
    from meshpool_harness import lo_session
    try:
        again, line, a = look(proj, files(proj, "Report.docx", "Board.pptx", bad=("Board.pptx",)), L.render_doc)
    finally:
        lo_session.close_all()
    assert again
    said = text_of(reviews(a)[0])
    assert "Costs rose by four percent" in said and "October was a good month" in said
