"""PR 6, A5: every file a turn hands over is looked at, and the closing line names the file it is about (found.md c16). It
took one file, the newest: slides and a report made together had the report drawn, and "text over other text" from the
slides stood under the report's name. The model is a script, the pictures are stand-ins except in the last test."""
import contextlib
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
        self.dir.mkdir(parents=True)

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


# ---------- found while repairing -------------------------------------------------------------------------------------------------
def repaired(proj, tmp_path, found, change, names=("Board.pptx", "Report.docx"), broken_after=(), bad=("Board.pptx",)):  # noqa: F811
    """Bad slides beside a report, sent back once; then `change` is what the model did about it."""
    draw = Drawn(tmp_path, found)
    a, _ = agent(proj)
    made = files(proj, *names, bad=bad)
    a.ws.turn_files = {str(p) for p in made}
    g = {"t0": time.time() - 300, "cmd0": 0, "trace0": 0, "req": ASK}
    assert L.gate(a, g, "Made them.", render_doc_fn=draw)[0]
    change(draw)
    draw.broken = broken_after
    again, _ = L.gate(a, g, "Made them now.", render_doc_fn=draw)
    assert not again
    return a.last_look["line"], reviews(a)[0], draw


def test_a_repair_nobody_could_see_is_not_called_fixed(proj, tmp_path):  # noqa: F811
    def change(draw):
        deck(proj / "Board.pptx")
        draw.found = {}
    line, _, _ = repaired(proj, tmp_path, {"Report.docx": TODO}, change, broken_after=("Report.docx",))
    assert "fixed text over other text or past its shape in Board.pptx." in line, line
    assert "placeholder" not in line and "could not draw Report.docx" in line, line


def test_a_repair_that_leaves_a_fault_in_the_other_file_says_so_and_puts_nothing_back(proj, tmp_path):  # noqa: F811
    """Only the slides were sent back, so only they are held. The report may be another text for a good reason (the person asked, or edited it)."""
    def change(draw):
        deck(proj / "Board.pptx")
        word(proj / "Report.docx", "TBD")
        draw.found = {"Report.docx": TODO}
    line, _, _ = repaired(proj, tmp_path, {}, change)
    import docx
    assert docx.Document(proj / "Report.docx").paragraphs[0].text == "TBD"
    assert not any("over" in x for x in _layout(proj / "Board.pptx")), "the repaired slides stay"
    assert "did not help" not in line and "Report.docx" in line and not CK.footer(line)[0].endswith("all good"), line


def _with_undo(proj, tmp_path, repair, names=("Memo.docx", "Board.pptx")):  # noqa: F811
    """The slides are sent back; repair(cp) is what happens to the files until the next answer. The chat keeps an Undo record."""
    from meshpool_harness.checkpoints import Checkpoints
    cp = Checkpoints(str(proj), tmp_path / "cp", mode="journal", shared=tmp_path / "shared")
    a, _ = agent(proj)
    a.checkpoint = cp
    cp.begin_turn("make")
    with cp.own_write([proj / n for n in names]):
        made = files(proj, *names, bad=("Board.pptx",))
    a.ws.turn_files, draw = {str(p) for p in made}, Drawn(tmp_path)
    g = {"t0": time.time() - 300, "cmd0": 0, "trace0": 0, "req": ASK}
    assert L.gate(a, g, "Made them.", render_doc_fn=draw)[0]
    repair(cp)
    L.gate(a, g, "Fixed.", render_doc_fn=draw)
    cp.end_turn()
    return a.last_look["line"]


@pytest.mark.parametrize("undo", [True, False], ids=["undo kept", "no undo"])
@pytest.mark.parametrize("text", ["Short.", "October was a good month. " * 20 + "My own note: TBD by Sara"], ids=["shorter", "longer"])
def test_a_memo_the_person_edits_while_the_slides_are_repaired_stays(proj, tmp_path, text, undo):  # noqa: F811
    """The memo from before their edit was written over it, and Undo had no copy of theirs."""
    import docx

    def repair(cp):
        with cp.own_write([proj / "Board.pptx"]) if undo else contextlib.nullcontext():
            deck(proj / "Board.pptx")
        word(proj / "Memo.docx", text)
    line = _with_undo(proj, tmp_path, repair) if undo else repaired(proj, tmp_path, {}, lambda draw: repair(None), names=("Memo.docx", "Board.pptx"))[0]
    assert docx.Document(proj / "Memo.docx").paragraphs[0].text == text
    assert "undone" not in line, line


@pytest.mark.parametrize("who, stays", [("the person", True), ("the agent", False)])
def test_slides_that_were_sent_back_go_back_only_when_the_agent_made_them_worse(proj, tmp_path, who, stays):  # noqa: F811
    """The person opens the deck and changes it while the agent repairs it: theirs stays, also when it is no better."""
    def repair(cp):
        with cp.own_write([proj / "Board.pptx"]) if who == "the agent" else contextlib.nullcontext():
            deck(proj / "Board.pptx", True)
            from pptx import Presentation
            p = Presentation(proj / "Board.pptx")
            p.core_properties.title = "changed"
            p.save(proj / "Board.pptx")
    line = _with_undo(proj, tmp_path, repair)
    from pptx import Presentation
    assert (Presentation(proj / "Board.pptx").core_properties.title == "changed") is stays
    assert ("undone" in line) is not stays, line


@pytest.mark.parametrize("who, how, back", [("agent", "worse", True), ("agent", "gone", True), ("person", "worse", False), ("person", "gone", False),
                                            ("agent, then the person", "worse", False)])
def test_what_the_office_checks_hold_goes_back_only_over_the_agents_own_write(proj, tmp_path, who, how, back):  # noqa: F811
    """one_review.Kept is shared with the office check, which holds every file of the turn."""
    from meshpool_harness.checkpoints import Checkpoints
    from meshpool_harness.office_finish import Gate
    cp, memo = Checkpoints(str(proj), tmp_path / "cp", mode="journal", shared=tmp_path / "shared"), proj / "Memo.docx"
    cp.begin_turn("make")
    with cp.own_write([memo]):
        word(memo, "October was a good month. " * 20)
    gate = Gate(proj, time.time() - 300, own=cp.own_write, left_so=cp.left_so)
    gate.report = {"files": [{"file": "Memo.docx", "fails": [], "warns": []}]}
    gate.hold([], "fix the slides")
    kept = gate.keep
    for w in who.split(", then the "):
        with cp.own_write([memo]) if w == "agent" else contextlib.nullcontext():
            memo.unlink() if how == "gone" else word(memo, f"Short, by the {w}.")
    assert (kept.settle(lambda p: (9, 9, 9)) == [memo]) is back
    assert (memo.is_file() and len(memo.read_bytes()) > 0) is (back or how == "worse")
    cp.end_turn()


@pytest.mark.parametrize("names, of, where", [(("Board.pptx",), "", ""), (("Board.pptx", "Report.docx"), " of Board.pptx", " in Board.pptx")])
def test_a_correction_that_was_undone_leaves_the_fault_open(proj, tmp_path, names, of, where):  # noqa: F811
    """The first version is back with its fault, and the footer said "all good"."""
    line, _, _ = repaired(proj, tmp_path, {}, lambda draw: (proj / "Board.pptx").write_bytes(b"not a deck"), names=names,
                          broken_after=("Board.pptx",))
    assert any("overlaps other text" in x for x in _layout(proj / "Board.pptx")), "the first version is back"
    assert line == (f"Checked: the last correction{of} did not help and was undone; still open: text over other text or past its "
                    f"shape{where}."), line
    assert CK.footer(line)[0].startswith("Checked · 1 to look at"), CK.footer(line)


def _layout(path):
    from engines.forge import visual_check as VC
    return VC.layout_findings(str(path))


@pytest.mark.parametrize("deck_, memo", [("Profit and loss.pptx", "Costs, June.docx"), ("Dr. Hana board.pptx", "Memo v1. final.docx"),
                                               ("عرض المجلس، نوفمبر.pptx", "تقرير نوفمبر.docx"), ("Q3; draft.pptx", "R&D and IT and HR.docx")])
def test_a_name_with_and_or_a_comma_counts_as_one_thing(proj, tmp_path, deck_, memo):  # noqa: F811
    draw = Drawn(tmp_path, {memo: TODO, deck_: TODO})
    _, line, _ = look(proj, files(proj, memo, deck_), draw)
    assert deck_ in line and memo in line
    assert CK.footer(line)[0] == "Checked · 2 to look at", (line, CK.footer(line))
    _, line, _ = look(proj, files(proj, memo, deck_), Drawn(tmp_path / memo[:3].strip(), {deck_: TODO}))
    assert CK.footer(line)[0].startswith("Checked · 1 to look at") and deck_ in line, (line, CK.footer(line))


def test_a_deck_and_the_pdf_saved_from_it_are_one_look(proj, tmp_path):  # noqa: F811
    draw = Drawn(tmp_path)
    _, line, _ = look(proj, files(proj, "Board.pptx", "Board.pdf"), draw)
    assert draw.names == ["Board.pptx"] and line == "Checked: looked at Board.pptx; no problems found."


def test_a_workbook_and_a_pdf_of_the_same_name_are_two(proj, tmp_path):  # noqa: F811
    draw = Drawn(tmp_path)
    look(proj, files(proj, "November.xlsx", "November.pdf"), draw)
    assert sorted(draw.names) == ["November.pdf", "November.xlsx"]


def test_a_placeholder_in_a_pdf_is_sent_back_also_when_a_deck_stands_before_it(proj, tmp_path):  # noqa: F811
    again, _, a = look(proj, files(proj, "Board.pptx", "Lease.pdf"), Drawn(tmp_path, {"Lease.pdf": TODO}))
    assert again and "Lease.pdf, page 1 of 1: placeholder" in text_of(reviews(a)[0])


@pytest.mark.parametrize("name", ["Board.pptx", "Report.docx"])
def test_a_status_tbd_beside_a_good_pdf_is_not_sent_back(proj, tmp_path, name):  # noqa: F811
    again, _, _ = look(proj, files(proj, "Lease.pdf", name), Drawn(tmp_path, {name: TODO}))
    assert not again, "a word that may be a status is said, not sent back (as with one file)"


def test_charts_alone_are_all_looked_at_and_the_gray_one_is_named(proj, tmp_path, monkeypatch):  # noqa: F811
    from meshpool_harness import imgcheck as IC
    monkeypatch.setattr(IC, "gray_text_lines", lambda f, limit=4: ["May.png: text in gray at the top"] if str(f).endswith("May.png") else [])
    monkeypatch.setattr(core.Agent, "chat_rules", ["no_gray_text"], raising=False)
    draw = Drawn(tmp_path)
    again, _, a = look(proj, files(proj, "May.png", "June.png"), draw, "Two charts, please, no gray text")
    assert sorted(draw.names) == ["June.png", "May.png"] and again
    assert [f["in"] for f in a._look_st["last"]["findings"]] == ["May.png"]


def test_when_the_time_is_up_the_rest_is_said_not_drawn(proj, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(L, "DOCS_S", 0.05)
    draw = Drawn(tmp_path, then=lambda n: time.sleep(0.1))
    _, line, _ = look(proj, files(proj, "Report.docx", "Memo.docx", "Board.pptx"), draw)
    assert draw.names == ["Board.pptx"]
    assert line.endswith("no problems found. Not checked: Memo.docx and Report.docx were not looked at."), line
    assert "all good" not in CK.footer(line)[0]


def test_a_libreoffice_that_fails_is_tried_once_more_in_a_look_not_once_a_file(proj, tmp_path):  # noqa: F811
    draw = Drawn(tmp_path, broken="*")
    look(proj, files(proj, "Board.pptx", "Report.docx", "Memo.docx"), draw)
    assert len(draw.names) == 4


def test_a_workbook_the_engine_checked_is_left_alone_and_the_memo_beside_it_is_looked_at(proj, tmp_path):  # noqa: F811
    draw = Drawn(tmp_path)
    made = files(proj, "Memo.docx", "Model.xlsx")
    (proj / "Model.xlsx.provenance.json").write_text("{}")
    _, line, _ = look(proj, made, draw)
    assert draw.names == ["Memo.docx"] and line == "Checked: looked at Memo.docx; no problems found."


def test_no_more_pictures_than_for_one_file(proj, monkeypatch, tmp_path):  # noqa: F811
    """Six slides, an eight-page report and a memo: four pictures in all, each file with at least one, slides first."""
    asked = []

    def draw(path, out_dir, tag="r1", limit=9, **kw):
        n = Path(path).name
        asked.append((n, limit))
        return {"findings": [], "text": n, "pages": {"shown": list(range(1, limit + 1)), "total": 9},
                "shots": [(f"page {i} of 9", str(shot)) for i in range(1, limit + 1)]}
    shot = tmp_path / "x.png"
    shot.write_bytes(PNG)
    again, _, a = look(proj, files(proj, "Memo.docx", "Report.docx", "Board.pptx", bad=("Board.pptx",)), draw)
    assert again and asked == [("Board.pptx", 2), ("Report.docx", 1), ("Memo.docx", 1)]
    msg = reviews(a)[0]
    assert sum(p.get("type") == "image_url" for p in msg["content"]) == 4 == L.MAX_IMAGES
    assert "Pictures attached: Board.pptx, page 1 of 9, Board.pptx, page 2 of 9, Report.docx, page 1 of 9, Memo.docx, page 1 of 9." in text_of(msg)


def test_two_files_of_one_name_in_two_folders_are_told_apart(proj, tmp_path):  # noqa: F811
    (proj / "en").mkdir()
    (proj / "ar").mkdir()
    draw = Drawn(tmp_path)
    _, line, _ = look(proj, files(proj, "en/Memo.docx", "ar/Memo.docx"), draw)
    assert len(draw.names) == 2 and os.path.join("en", "Memo.docx") in line and os.path.join("ar", "Memo.docx") in line


def test_a_real_page_limit_holds(proj, tmp_path):  # noqa: F811
    import fitz
    d = fitz.open()
    for i in range(5):
        d.new_page().insert_text((72, 72), f"Page {i + 1} of the lease")
    d.save(proj / "Lease.pdf")
    for limit, want in ((1, [1]), (2, [1, 2]), (4, [1, 2])):
        r = L.render_doc(str(proj / "Lease.pdf"), tmp_path / f"o{limit}", limit=limit)
        assert r["pages"] == {"shown": want, "total": 5} and len(r["shots"]) == len(want)
    r = L.render_doc(str(proj / "Lease.pdf"), tmp_path / "o", request="change page 2, page 3, page 4 and page 5", limit=2)
    assert r["pages"]["shown"] == [2, 3]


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
