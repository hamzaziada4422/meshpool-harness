"""The standing hunt, round 12, fixer A: dashes in files, a PDF made again, names with a curly apostrophe, @ and the lines of a long output."""
import pytest


# ---- an en dash that says "to" ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("said,want", [
    ("Mon–Fri 9–5", "Mon-Fri 9-5"), ("January–March 2027", "January-March 2027"), ("Q1–Q3, A4–A15", "Q1-Q3, A4-A15"),
    ("الأحد–الخميس ١٠ ص – ٦ م", "الأحد-الخميس ١٠ ص-٦ م"), ("10 am – 6 pm – closed on Friday", "10 am-6 pm, closed on Friday"),
    ("5% – 7%, EGP 500 – EGP 700, 500 ج.م – 700 ج.م, $900k – $1.2m", "5%-7%, EGP 500-EGP 700, 500 ج.م-700 ج.م, $900k-$1.2m"),
    ("كتالوج متجر ريحان – يناير ٢٠٢٧", "كتالوج متجر ريحان، يناير ٢٠٢٧"),
    # as before
    ("The plan — a good one – holds", "The plan, a good one, holds"), ("2025 – 2029, 10—15", "2025-2029, 10-15"), ("The end –\nnext", "The end\nnext"),
    ("12 trays – 3 trays were broken", "12 trays, 3 trays were broken"), ("Up in 2025 – in 2026 it fell", "Up in 2025, in 2026 it fell"),
    ("Box 5 kg – 10 cm high", "Box 5 kg, 10 cm high"), ("5% — 7%", "5%, 7%"), ("متجر — Lotus", "متجر, Lotus"),
])
def test_a_range_in_a_file_stays_a_range(said, want):
    from meshpool_harness.assistant import dashless
    assert dashless(said) == want


def test_opening_hours_in_a_word_file_made_from_markdown(tmp_path, monkeypatch):
    import docx
    from meshpool_harness.agent import office_mcp_server as OM
    monkeypatch.chdir(tmp_path)
    assert not OM.make_document("# Hours\n\nOpen Mon–Fri, 10 am – 6 pm.\n", "hours.docx")[1]
    assert "Open Mon-Fri, 10 am-6 pm." in [p.text for p in docx.Document(tmp_path / "hours.docx").paragraphs]


# ---- a lost file, and a folder of the same name that was removed -----------------------------------------------------------------------
@pytest.mark.parametrize("path, command, gone", [
    ("out/a.png", "rm -rf tmp/out", False), ("out/a.png", "rm tmp/out/*.png", False), ("out/a.png", "rm -rf /srv/other/out", False),
    ("out/a.png", "mv tmp/out old", False), ("out/a.png", "python -c \"import shutil; shutil.rmtree('tmp/out')\"", False),
    ("out/a.png", "rm -rf out", True), ("out/a.png", "rm -rf ./out/", True), ("out/a.png", "rm -rf /srv/chat/out", True), ("out/a.png", "rm -rf $PWD/out", True),
    ("out/a.png", "cd .. && rm -rf chat/out", True), ("a/out/a.png", "cd a && rm -rf out", True), ("tmp/out/a.png", "rm -rf tmp/out", True),
    ("tmp/out/a.png", "rm -rf tmp", True), ("/srv/x/out/a.png", "rm -rf /srv/x/out", True)])
def test_a_folder_that_was_removed_is_known_by_its_path(path, command, gone):
    from meshpool_harness.core import deliver as DL
    assert DL._removed(path, command, "/srv/chat") is gone


# ---- the same call again ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("tool, told", [
    ("mcp__meshpool-office__convert_document", False), ("mcp__meshpool-office__make_pdf", False), ("mcp__meshpool-office__edit_office_file", False),
    ("mcp__gmail__send_message", True), ("mcp__my-office__create_invoice", True), ("mcp__office__convert_document", True),
    ("mcp__meshpool-office-365__send_mail", True), ("mcp__calendar__get_event", False)])
def test_a_pdf_made_again_is_no_duplicate_booking(tmp_path, tool, told):
    from meshpool_harness.agent import core
    from meshpool_harness.agent import mcp_assist as MA
    a = core.Agent(str(tmp_path), mode="auto")
    args = {"path": "Quote.docx", "to": "pdf"}
    assert a._repeat_note(tool, args, True) == "" and a._repeat_note(tool, args, True) == (MA.REPEAT if told else "")
