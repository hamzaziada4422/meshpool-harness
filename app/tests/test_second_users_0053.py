"""What two more test users met on 24 December 2026 (Nora with a deck, Dana with a letter, a memo and a budget)."""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness import office_guard as OG  # noqa: E402
from meshpool_harness import xl_charts as XCH  # noqa: E402
from meshpool_harness.agent import core, honesty  # noqa: E402
from meshpool_harness.core import deliver as DL  # noqa: E402


def _end(out):
    return {"type": "tool_end", "ok": True, "output": out}


@pytest.mark.parametrize("blank", [" ", "\n", "\t", " \n"])
def test_blanks_in_a_steps_output_never_hold_up_the_end_of_a_chat(tmp_path, blank):
    """Nora's chat stood on "Working" for 16 minutes after its answer: 551 spaces beside the word "file"."""
    t = time.time()
    DL.paths_in_events([_end("file" + blank * 3000 + "saved" + blank * 3000 + "x")], tmp_path)
    DL._written_names([_end("output" + blank * 3000 + "file" + blank * 3000)])
    assert time.time() - t < 2


def test_paths_are_still_read_from_what_a_step_says(tmp_path):
    (tmp_path / "My deck.pptx").write_bytes(b"x")
    got = DL.paths_in_events([_end(f"Saved the deck as {tmp_path}/My deck.pptx\nCreated:      b.docx\nwrote\n\n\n\n\n  c.pdf")], tmp_path)
    assert got == [f"{tmp_path}/My deck.pptx", "b.docx", "c.pdf"]


def test_a_long_folder_path_in_a_reply_is_read_at_once():
    t = time.time()
    assert OG.dead_paths("It is in " + "/folder" * 60 + "/x", "/w") == []
    assert time.time() - t < 1
    assert OG._ABS.search("see /tmp/a b/c or /tmp/work/deck.pptx.").group(2) == "/tmp/work/deck.pptx"


def test_a_part_inside_an_office_file_is_not_a_file_of_the_person():
    files = ["/c/tmp/unz/ppt/embeddings/Microsoft_Excel_Sheet2.xlsx", "/c/Board update.pptx", "/c/x/Microsoft_Excel_Sheet.xlsx", "/c/Budget.xlsx"]
    assert [p.name for p in honesty.deliverables(files)] == ["Board update.pptx", "Budget.xlsx"]


def test_a_step_that_tidies_its_own_files_does_not_read_as_a_loss():
    w = core._plain_forms("Delete files? (8 steps: python3, rm, unzip, soffice, pdftoppm, pdftotext)")
    assert w[2] == "Ran a step that can change files in this folder"
    assert core._plain_forms("Delete old draft.docx?")[2] == "Deleted old draft.docx"      # a named file is still said


def test_the_second_reader_sees_a_document_in_its_own_order(tmp_path):
    from docx import Document
    from meshpool_harness import one_review as ONE
    d = Document()
    d.add_heading("When we move", 2)
    t = d.add_table(1, 2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Thursday 18 March", "Pack your desk"
    d.add_heading("Open questions", 2)
    d.save(tmp_path / "m.docx")
    s = ONE.text_of(tmp_path / "m.docx")
    assert s.index("When we move") < s.index("Thursday 18 March") < s.index("Open questions")


def _budget(path, at="F4"):
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    wb = Workbook()
    ws = wb.active
    for row in [["Item", "Category", "Qty", "Cost", "Total", "Comes with us", "Goes to", "Note"]] + [[f"i{n}", "A", n, 2, 2 * n, "Yes", "Desk", "n"] for n in range(1, 12)]:
        ws.append(row)
    for where in (at, at):
        ch = BarChart()
        ch.title = "By category"
        ch.add_data(Reference(ws, min_col=5, min_row=1, max_row=12), titles_from_data=True)
        ws.add_chart(ch, where)
    wb.save(path)
    return path


def test_charts_leave_the_figures_and_each_other_free(tmp_path):
    from openpyxl import load_workbook
    f = _budget(tmp_path / "b.xlsx")
    assert XCH.free_charts(f) == 2
    ws = load_workbook(f).active
    boxes = [XCH._box(c, ws) for c in ws._charts]
    assert all(b[0] >= 8 for b in boxes) and XCH._apart(*boxes), boxes
    assert ws["F2"].value == "Yes" and XCH.free_charts(f) == 0
    beside = _budget(tmp_path / "c.xlsx", "K2")
    was = beside.read_bytes()
    assert XCH.free_charts(beside) == 0 and beside.read_bytes() == was       # nothing covered: not touched


def test_the_reader_is_told_of_the_charts_a_workbook_has(tmp_path):
    from engines.sheets import review_digest
    assert 'chart: BarChart "By category", 1 series from F4' in review_digest.digest(str(_budget(tmp_path / "b.xlsx")))


LETTER = "24 December 2026\n\nHarrow Estates\n\nDear Sir or Madam,\n\nMay we stay two more weeks?\n\nYours faithfully,\n\nDana Reid"


@pytest.mark.parametrize("text,letter", [
    (LETTER, True), ("# Letter to Harrow Estates\n\n" + LETTER, True), ("السادة شركة هارو،\n\nنرجو التمديد.", True),
    ("**To:** All staff\n\n## When we move\n\nMarch.\n\n## Dear diary\n\nDear me", False), ("Our dear friends agree.\n\nMore.", False)])
def test_what_is_a_letter(text, letter):
    from meshpool_harness.agent import office_mcp_server as O
    assert O._is_letter(text) is letter


def test_a_letter_has_no_headline(tmp_path, monkeypatch):
    from docx import Document
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MH_CLARITY", "0")
    out = tmp_path / "l.docx"
    said, bad = O.make_document("# Letter to Harrow Estates\n\n" + LETTER, "l.docx", title="Letter to Harrow Estates", _path=out)
    assert not bad, said
    paras = [p.text for p in Document(str(out)).paragraphs if p.text.strip()]
    assert paras[0] == "24 December 2026" and "Letter to Harrow Estates" not in paras
    O.make_document("Text of the plan.", "p.docx", title="Move plan", _path=tmp_path / "p.docx")
    assert Document(str(tmp_path / "p.docx")).paragraphs[0].text == "Move plan"


def test_a_readers_remark_says_what_is_wrong():
    fail = dict(OF._fail("md:review", 'Final paragraph: "The coffee machine is coming with us.": It stands under Open questions. Fix: move it.'),
                issue="It stands under Open questions, where it is not a question. Move it.")
    note = OF.answer_note({"files": [{"file": "memo.docx", "tool": "check_document", "fails": [fail], "unchecked": [], "error": ""}]})
    assert note == "One thing to look at in memo.docx: it stands under Open questions, where it is not a question."


def test_only_a_workbook_the_turn_made_has_its_charts_moved(tmp_path):
    from meshpool_harness import xl_keep
    from meshpool_harness.checkpoints import Checkpoints
    (tmp_path / "p").mkdir()
    old = _budget(tmp_path / "p" / "old.xlsx")
    cp = Checkpoints(tmp_path / "p", tmp_path / "cp")
    cp.begin_turn("x")
    new = _budget(tmp_path / "p" / "new.xlsx")
    old.write_bytes(old.read_bytes() + b"")
    assert xl_keep.made_this_turn(cp, new) and not xl_keep.made_this_turn(cp, old) and not xl_keep.made_this_turn(None, new)


def _agent(tmp_path, *said):
    a = core.Agent.__new__(core.Agent)
    a.root, a.messages = str(tmp_path), [{"role": "user", "content": t} for t in said]
    a._office_live_host = lambda: ""
    return a


def test_the_one_deck_a_person_attached_is_the_chats_deck(tmp_path):
    for n in ("Board update.pptx", "b.pptx"):
        (tmp_path / n).write_bytes(b"x")
    line = "Make slide 3 lighter\n\nAttached files (in this chat's folder): Board update.pptx, notes.txt"
    assert _agent(tmp_path).attached_deck(line) == str(tmp_path / "Board update.pptx")
    assert _agent(tmp_path, line).attached_deck("and slide 4") == str(tmp_path / "Board update.pptx")
    assert _agent(tmp_path, line).attached_deck("join them\n\nAttached files (in this chat's folder): b.pptx") == ""   # two: not guessed
    assert _agent(tmp_path).attached_deck("What is in Board update.pptx?") == ""
    assert _agent(tmp_path).attached_deck("Attached files (in this chat's folder): gone.pptx") == ""


def test_long_blanks_in_a_command_or_a_cell_are_read_at_once():
    from meshpool_harness import xl_edit
    from meshpool_harness.core import permrules, reply
    t, blank = time.time(), " " * 3000
    assert permrules._ONLY_ASKS.fullmatch("which python3 ".strip())
    assert xl_edit._as_number(blank + "x", "", False) is None and xl_edit._as_number(" $5 ", "", True)
    assert reply.real(" 7% ") is not None
    assert time.time() - t < 1


def test_a_scratch_file_that_is_gone_is_not_reported():
    """Nora: "I could not find a usable file for: orig.pdf", under a finished slide. The step had made tmp/orig.pdf."""
    turn = [{"type": "tool_start", "summary": "soffice --convert-to pdf --outdir tmp tmp/orig.pptx && pdftoppm tmp/orig.pdf tmp/s3 && ls tmp"},
            {"type": "tool_start", "summary": "python3 make.py report.pdf"}]
    assert DL.only_scratch("orig.pdf", turn, "slide 3 is lighter")
    assert not DL.only_scratch("orig.pdf", turn, "i saved orig.pdf")          # the reply speaks of it
    assert not DL.only_scratch("report.pdf", turn, "slide 3 is lighter")


def test_words_keep_their_hyphens_close():
    """Aligned figures on the whole page also widened every hyphen: "a one - slide summary"."""
    css = (Path(DL.__file__).parents[1] / "ui" / "app.css").read_text(encoding="utf-8")
    body = next(ln for ln in css.split("\n") if ln.startswith("body{background"))
    assert "tabular-nums" not in body
