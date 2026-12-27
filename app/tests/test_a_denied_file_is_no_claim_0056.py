"""27 Dec 2026: the line "I could not find a usable file for: ..." stood under answers that said a file was not made or not
changed. It also sent the app back to make it."""
import time

import pytest

from meshpool_harness.core import deliver as DL


def _missing(tmp_path, reply):
    f = tmp_path / "Vela answers.docx"
    f.write_bytes(b"x" * 900)
    made = [{"name": f.name, "new": True, "abs": str(f), "path": f.name}]
    return DL.claims_missing(reply, tmp_path, made, "solve this", time.time() - 60)


@pytest.mark.parametrize("reply", [
    "I made no changes to Vela_Case.docx.",
    "I did not create a separate Vela_model.xlsx because the figures fit in the memo.",
    "I didn't save a Vela_model.xlsx.",
    "No Excel file was made, so there is no Vela_model.xlsx.",
    "The answers are in Vela answers.docx, without building Vela_model.xlsx."])
def test_a_file_the_answer_says_it_did_not_make_is_not_missing(tmp_path, reply):
    assert _missing(tmp_path, reply) == []


@pytest.mark.parametrize("reply", [
    "I created Vela_model.xlsx with three tabs.",
    "I did not touch the plan, I saved Vela_model.xlsx.",
    "I not only created Vela_model.xlsx but checked it.",
    "There are no errors and I saved Vela_model.xlsx.",
    "No problem, I saved Vela_model.xlsx."])
def test_a_file_it_says_it_made_and_did_not_is_still_named(tmp_path, reply):
    assert _missing(tmp_path, reply) == ["Vela_model.xlsx"]
