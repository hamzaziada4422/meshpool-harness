"""0.0.36 release gate (Autodesk investment committee deck): fetch_financials left "Autodesk financials.xlsx" in the
user's folder beside the deck, and the review step then reworked it for five minutes as if it had been asked for. For a
deck or a Word document the statements workbook is working material: it goes to .meshpool/work. A workbook, a DCF or
the statements themselves still land in the chat folder."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness.agent import office_mcp_server as O  # noqa: E402


@pytest.mark.parametrize("ask,hidden", [
    ("Deck on Autodesk for our investment committee: should we own the stock?", True),
    ("Make a 6-slide deck introducing CI Capital to a new institutional client", True),
    ("Value Apple with a DCF in Excel.", False),
    ("Build a DCF of Juhayna Food Industries in Excel, in Egyptian pounds", False),
    ("A deck on Apple with its financials in Excel", False),
    ("Get me Apple financials", False),
    ("Spread Edita's financial statements", False),
    ("", False),
])
def test_only_a_deck_or_document_ask_hides_the_statements(ask, hidden):
    assert O._support_only(ask) is hidden


def test_the_path_follows_the_ask(tmp_path, monkeypatch):
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    monkeypatch.setattr(O._CALL, "asked", "Deck on Autodesk for our investment committee", raising=False)
    p = O._financials_dest(None, "Autodesk")
    assert p == tmp_path / ".meshpool" / "work" / "Autodesk financials.xlsx" and p.parent.is_dir()
    assert O._financials_dest("Autodesk numbers.xlsx", "Autodesk").parent == tmp_path    # a name given is kept
    monkeypatch.setattr(O._CALL, "asked", "Value Autodesk with a DCF in Excel", raising=False)
    assert O._financials_dest(None, "Autodesk").parent == tmp_path
