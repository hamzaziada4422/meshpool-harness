"""The owner's Edita log turn (Dec 11) ended with "I could not find a usable file for: out_001_mcp.txt (it does not
exist), ..." for ten of the app's own tool-output files. Those are working files (core/tools.py _cap), never a
deliverable the reply claims to have made."""
from meshpool_harness.core import deliver as DL


def test_tool_output_files_named_in_a_reply_are_not_claimed_deliverables(tmp_path):
    reply = ("I built the log from the saved tool outputs out_001_mcp.txt, out_007_bash.txt and "
             "runs/sessions/x/tool-output/out_013_mcp.txt, and saved Edita_chat_full_log.docx.")
    assert DL.claims_missing(reply, tmp_path, []) == ["Edita_chat_full_log.docx"]


def test_a_real_deliverable_that_is_missing_is_still_reported(tmp_path):
    (tmp_path / "Edita_chat_full_log.docx").write_bytes(b"x" * 10)
    reply = "I saved Edita_chat_full_log.docx and notes_out.txt."
    assert DL.claims_missing(reply, tmp_path, [], "save the log and the notes to notes_out.txt") == ["notes_out.txt"]
    assert DL.claims_missing(reply, tmp_path, [], "save the log") == []       # a .txt nobody asked for: a working file


def test_escaped_and_hyphenated_tool_output_names_are_not_claims():
    """0.0.34: the owner was told again "I could not find a usable file for: out_001_mcp.txt ..." when the reply
    wrote the names with markdown escapes (out\\_001\\_mcp.txt); a hyphenated tool label slipped through too."""
    from meshpool_harness.core import deliver as DL
    for r in (r"I saved the outputs in out\_001\_mcp.txt and out\_004\_bash.txt.",
              "Saved out_001_web-fetch.txt and out_1000_mcp.txt."):
        assert DL.claims_missing(r, "/nonexistent", []) == [], r
    assert DL.claims_missing(r"I saved the deck as Q3\_review.pptx.", "/nonexistent", []) == ["Q3_review.pptx"]
