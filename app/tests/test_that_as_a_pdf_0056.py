"""Live test, 27 Dec 2026, on the default model: a one page Word file, then "now give me that as a pdf". The PDF was written
anew from Markdown, in another typeface and partly in other words. The same document as a PDF is a conversion."""
import os

import pytest

from meshpool_harness import chat_text as CT
from meshpool_harness.agent import office_mcp_server as O

TEXT = """# Vela Pumps: summary

Vela Pumps makes water pumps and sells to farms and to building contractors. Sales were 410 million in 2025.

**1. Cash to the founder.** The offer is worth 213.3 million in cash, after net debt of 95 million is taken off the price.

**2. The plant.** The bank lends at most 2.5 times EBITDA, so the plant of 120 million needs equity from the buyer as well.
"""


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    O._TOLD_SAME.clear()
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    return tmp_path


def test_the_same_text_is_sent_to_the_converter_once(folder):
    said, bad = O.make_document(TEXT, "Vela_summary.docx")
    assert not bad, said
    said, bad = O.make_pdf(TEXT, "Vela_summary.pdf")
    assert bad and "convert_document" in said and "Vela_summary.docx" in said
    assert not list(folder.glob("*.pdf"))
    said, bad = O.make_pdf(TEXT, "Vela_summary.pdf")                    # meant to differ: it is made
    assert not bad and list(folder.glob("*.pdf"))


def test_another_text_a_short_one_and_a_folder_without_word_files_are_made_at_once(folder):
    assert not O.make_pdf(TEXT, "First.pdf")[1]
    O.make_document(TEXT, "Vela_summary.docx")
    assert not O.make_pdf("# Terms\n\n" + "The buyer pays the price on the day of signing and takes the land. " * 9, "Terms.pdf")[1]
    assert not O.make_pdf("Paid in full.", "Receipt.pdf")[1]
    (folder / "broken.docx").write_bytes(b"not a file")
    os.utime(folder / "broken.docx")
    assert not O.make_pdf(TEXT.replace("Vela", "Lyra").replace("million", "thousand") + "\n\nNew words. " * 40, "Lyra.pdf")[1]


def test_the_model_is_told_which_tool_is_which():
    assert "convert_document" in CT.KIND["pdf"][1] and "new text" in O.TOOLS["make_pdf"][1]
