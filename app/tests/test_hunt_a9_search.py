"""Found in use, 1 January 2027, ninth round: the line about attached files in the search of earlier chats. Invented texts, no network."""
import time

import pytest

from meshpool_harness import session_store as SS
from meshpool_harness.finder import index as I
from test_search_by_meaning import A, _chat, _items, seeded  # noqa: F401

AT = "\n\nAttached files (in /home/quillfeather/uploads-zone): {}"


@pytest.mark.parametrize("said, kept", [
    ("Check the rent" + AT.format("lease.pdf, old/plan b.xlsx"), "Check the rent\n\nlease.pdf, plan b.xlsx"),
    (AT.format("lease.pdf").strip(), "lease.pdf"),                                                       # sent without a word
    ("[Added by the user while you were working] And this" + AT.format("b.csv"), "And this\n\nb.csv"),
    ("Why does it say Attached files at the top?", "Why does it say Attached files at the top?"),           # their own words
    ("Attached files: two leases", "Attached files: two leases"),
    ("Line one\n\n  indented" + AT.format("a.txt") + "\n\n\u200bhidden", "Line one\n\n  indented\n\na.txt"),
    ("  plain, as typed ", "  plain, as typed "),
])
def test_a_message_keeps_its_words_and_the_names_of_its_files(said, kept):
    assert I._chat_parts({"messages": [{"role": "user", "content": said}]}) == [("user", kept)]
    assert I._chat_parts({"events": [{"type": "user", "text": said}]}) == [("user", kept)]               # an outside agent's chat


@pytest.mark.parametrize("run", [" ", "\n", "\t \n"])
def test_a_long_run_of_blanks_costs_nothing(run):
    """20,000 blanks in a message took 13 seconds each time the chat was indexed."""
    t, blanks = time.perf_counter(), run * (60_000 // len(run))
    assert I._chat_parts({"messages": [{"role": "user", "content": "a" + blanks + "b" + blanks + AT.format("lease.pdf")}]}) == [
        ("user", "a" + blanks + "b\n\nlease.pdf")]
    assert time.perf_counter() - t < 2


def test_what_the_assistant_wrote_stays_whole():
    said = "The note reads" + AT.format("a.txt")
    assert I._chat_parts({"messages": [{"role": "assistant", "content": said}]}) == [("assistant", said)]


def test_the_folder_finds_nothing_and_the_file_name_finds_the_chat(seeded):  # noqa: F811
    _chat("c-att", "Rent", "Check the rent" + AT.format("zanzibar-lease.pdf"), "Fine.")
    for q, found in (("quillfeather", []), ("zanzibar", ["c-att"])):
        assert [i["id"] for i in _items(q) if i["id"] == "c-att"] == found, q


def test_a_message_on_the_page_and_in_the_saved_chat_is_one(seeded):  # noqa: F811
    first, added = "Check the rent" + AT.format("lease.pdf"), "And the deposit" + AT.format("bank.csv")
    _chat("c-two", "Rent", first + "\n\n\u200bhidden", "Fine.", "[Added by the user while you were working] " + added, "Done.")
    d = A.SESSIONS / "c-two"
    SS.TranscriptLog(d).append([{"type": "user", "text": first}, {"type": "assistant", "text": "Fine."},
                                {"type": "user", "text": added, "steer": True}, {"type": "assistant", "text": "Done."}])
    assert [t for _, t in I.chat_parts(d, SS.read(d))] == ["Check the rent\n\nlease.pdf", "Fine.", "And the deposit\n\nbank.csv", "Done."]
