"""Word files with changes nobody accepted yet and with comments (package B2)."""
import os

import pytest

from meshpool_harness import docread
from tests import bring_files as BF


@pytest.fixture(autouse=True)
def _no_cache(monkeypatch):
    monkeypatch.setitem(os.environ, "MH_DOC_CACHE", "0")


def test_word_lists_each_change_and_each_comment(tmp_path):
    p = tmp_path / "contract.docx"
    BF.reviewed_word(p)
    text = docread.extract(p)
    assert "Payment is due within 45 days of the invoice." in text
    assert '- Sara Adel (2026-01-05) deleted "30 days"' in text and '- Sara Adel (2026-01-05) added "45 days"' in text
    assert '- Omar Fathy, on "two years": Finance wants one year.' in text


def test_a_plain_word_file_has_no_list_of_changes(tmp_path):
    import docx
    d = docx.Document()
    d.add_paragraph("Nothing was changed here.")
    d.save(str(tmp_path / "plain.docx"))
    text = docread.extract(tmp_path / "plain.docx")
    assert "Tracked changes" not in text and "Comments" not in text


def test_changes_in_a_table_a_header_and_a_moved_sentence_and_an_answered_comment(tmp_path):
    BF.reviewed_table_and_header(tmp_path / "r.docx")
    text = docread.extract(tmp_path / "r.docx")
    assert 'deleted "900", in "950"' in text and 'added "Draft"' in text and 'moved away "Cairo law applies."' in text
    assert text.count('added "always free"') == 1                       # one change in two formats
    assert '- Omar Fathy (resolved), on "ten days": Too short?' in text and '- Sara Adel (resolved) replied, on "ten days": Agreed with legal.' in text
