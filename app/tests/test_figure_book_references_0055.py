"""No {{reference}} reaches the person unsaid: the writer is asked once, what can be filled is filled, and a sentence with one that names nothing stays as it is and
is named. A template keeps its own {{fields}}. Invented company; no model; no network."""
import sys
from pathlib import Path

import pytest
from docx import Document
from pptx import Presentation
from pptx.util import Inches

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_figure_book_wired_0055 import CHAT, NINE, desk, model, text  # noqa: E402,F401

from engines.sheets import book as B  # noqa: E402
from meshpool_harness import xl_values  # noqa: E402
from meshpool_harness.agent import figures as FG  # noqa: E402
from meshpool_harness.agent.mcp_stdio import ToolFailed  # noqa: E402


@pytest.fixture()
def root(desk):  # noqa: F811
    model(desk.proj / "Model.xlsx")
    xl_values.fill(desk.proj / "Model.xlsx")
    return desk.proj


def close(root, reply="Ready.", wrote=(), lang="en"):
    return FG.closing(CHAT, root, reply, wrote, 0, None, lang)


@pytest.mark.parametrize("reply, stays, told", [
    ("The memo is ready. Cover is {{DSCR}}.", "The memo is ready. Cover is [DSCR].", ["DSCR", "1.31x", "0.92x"]),
    ("Cover is {{DSCR | Rents fall 50%}}. The rate is {{Interest rate}}.", "The rate is 8.0%.", ["\u201cCover is [DSCR | Rents fall 50%]."]),
    ("- Cover is {{Inputs!B99}}\n- The rate is {{Interest rate}}", "- The rate is 8.0%", ["Inputs!B99"]),
    ("| Measure | Base |\n|---|---|\n| Cover | {{Inputs!B99}} |", "| Cover | [Inputs!B99] |", ["Inputs!B99"]),
])
def test_a_reply_never_shows_a_reference(root, reply, stays, told):
    out = close(root, reply)
    assert "{{" not in out and "}}" not in out and stays in out and all(t in out for t in told) and ("has no figure behind it" in out or "can mean more than one figure" in out), out


def test_a_reply_without_any_workbook_shows_none_either(desk):  # noqa: F811
    out = close(desk.proj, "Done. Cover is {{Scenarios!B6}}, see page 2.")
    assert "{{" not in out and out.startswith("Done.") and "Scenarios!B6" in out


def test_a_reply_about_a_template_keeps_its_fields(root):
    d = Document()
    d.add_paragraph("Dear {{Client contact person}}, thank you.")
    d.save(root / "Letter.docx")
    for t in ("Fill in {{client_name}} and send it.", "Fill in {{Client contact person}} and send it.", "Use {{ name | upper }} there."):
        assert close(root, t) == t


def test_a_name_nobody_knows_beside_one_that_is_known_goes_back_once(desk, root):  # noqa: F811
    with pytest.raises(ToolFailed) as e:
        desk("make_document", markdown="# Memo\n\nThe covenant headroom is {{Covenant headroom}} and cover is {{DSCR | Base}}.", filename="Memo.docx")
    assert "Covenant headroom" in str(e.value) and "Nothing was made" in str(e.value) and not (root / "Memo.docx").exists()


def test_an_edit_with_a_name_nobody_knows_goes_back_and_a_template_is_left_alone(desk, root):  # noqa: F811
    desk("make_document", markdown="# Memo\n\nCover is good.\n\nEnd.", filename="Memo.docx")
    with pytest.raises(ToolFailed) as e:
        desk("edit_office_file", path="Memo.docx", operations=[{"op": "replace_text", "find": "Cover is good", "replace": "Cover is {{DSCR}} and headroom {{Headroom}}"}])
    assert "DSCR | Base" in str(e.value) and "Cover is good." in text(root / "Memo.docx")
    desk("edit_office_file", path="Memo.docx", operations=[{"op": "replace_text", "find": "Cover is good", "replace": "The rate is {{Interest rate}}"}])
    assert "The rate is 8.0%." in text(root / "Memo.docx")
    desk("make_document", markdown="# Letter\n\nDear {{Client contact person}}, thank you.", filename="Letter.docx")
    desk("edit_office_file", path="Letter.docx", operations=[{"op": "replace_text", "find": "thank you", "replace": "thank you for {{Interest topic}}"}])
    assert "{{Interest topic}}" in text(root / "Letter.docx")


def test_a_memo_a_deck_and_a_note_written_by_a_script_are_filled_and_followed(desk, root):  # noqa: F811
    d = Document()
    d.add_paragraph("Cover is {{DSCR | Base}} in the base case. Headroom is {{DSCR | Rents fall 50%}}. We lend.")
    t = d.add_table(2, 2)
    for (r, c), x in {(0, 0): "$m", (0, 1): "Base", (1, 0): "Debt service", (1, 1): "{{Scenarios!B5}}"}.items():
        t.cell(r, c).text = x
    d.save(root / "Memo.docx")
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Cover is {{DSCR | Base}}"
    s.shapes.add_textbox(Inches(1), Inches(2), Inches(5), Inches(1)).text_frame.text = "{{Client contact person}}"
    prs.save(root / "Deck.pptx")
    (root / "Notes.md").write_text("The rate is {{Interest rate}}.\nAt {{Inputs!B99}} we stop.", encoding="utf-8")
    out = close(root, wrote=["Memo.docx", "Deck.pptx", "Notes.md", "Model.xlsx"])
    assert text(root / "Memo.docx").strip() == "Cover is 1.31x in the base case. Headroom is {{DSCR | Rents fall 50%}}. We lend."          # nothing is cut from the text
    assert Document(str(root / "Memo.docx")).tables[0].cell(1, 1).text == "18.0"
    assert Presentation(str(root / "Deck.pptx")).slides[0].shapes.title.text == "Cover is 1.31x"
    assert (root / "Notes.md").read_text(encoding="utf-8").strip() == "The rate is 8.0%.\nAt {{Inputs!B99}} we stop."
    assert "Memo.docx: \u201c" in out and "Headroom is [DSCR | Rents fall 50%]." in out and "Notes.md: \u201cAt [Inputs!B99] we stop.\u201d has no figure behind it. It is not finished." in out and "Deck.pptx has fields to fill in: Client contact person" in out, out
    desk("edit_office_file", path="Model.xlsx", operations=NINE)
    assert "Cover is 1.21x in the base case." in text(root / "Memo.docx") and Document(str(root / "Memo.docx")).tables[0].cell(1, 1).text == "19.5"


def test_the_writer_hears_of_a_reference_in_a_file_while_it_can_still_be_put_right(root):
    d = Document()
    d.add_paragraph("Cover is {{DSCR}} and the rate is {{Interest rate}}.")
    d.save(root / "Memo.docx")
    got = [f for f in B.check([root / "Memo.docx"], B.build(root / "Model.xlsx")) if f["rule"] == "reference"]
    assert [f["said"] for f in got] == ["DSCR"] and "DSCR | Base" in got[0]["message"]


def test_a_chart_block_takes_bare_numbers(root):
    md = '```chart\n{"type":"bar","title":"DSCR {{DSCR | Base}}","labels":["Base"],"values":[{{Scenarios!B6}}, {{Interest rate}},\n{{Inputs!B3}}]}\n```\nCover is {{DSCR | Base}}.'
    out, used, unknown = B.fill(md, B.build(root / "Model.xlsx"))
    assert '"values":[1.31, 8.0,\n150]' in out and '"title":"DSCR 1.31x"' in out and out.endswith("Cover is 1.31x.") and not unknown and len(used) == 5


def test_a_pdf_with_a_chart_from_references_is_drawn_again(desk, root):  # noqa: F811
    md = '# Cover\n\nCover is {{DSCR | Base}}.\n\n```chart\n{"type":"bar","title":"DSCR by case","labels":["Base","Rents fall 30%"],"values":[{{Scenarios!B6}},{{Scenarios!C6}}]}\n```\n'
    desk("make_pdf", markdown=md, filename="Cover.pdf")
    before = (root / "Cover.pdf").read_bytes()
    out = desk("edit_office_file", path="Model.xlsx", operations=NINE)
    assert (root / "Cover.pdf").read_bytes() != before and "Updated to match: Cover.pdf" in out, out


def test_a_closing_that_fails_shows_no_reference(root, monkeypatch):
    monkeypatch.setattr(B, "sync", lambda *a, **k: 1 / 0)
    out = close(root, "Ready. Cover is {{DSCR | Base}}.")
    assert "{{" not in out and "Ready." in out


@pytest.mark.parametrize("lang, word", [("fr", "pas de chiffre"), ("ar", "\u0628\u0644\u0627 \u0631\u0642\u0645")])
def test_it_is_said_in_the_language_of_the_person(root, lang, word):
    assert word in close(root, "OK. {{Inputs!B99}}.", lang=lang)
