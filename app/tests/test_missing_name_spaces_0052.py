"""0.0.52, a hands-on tester: a missing "Ghost deck.pptx" was listed as two files, "Ghost deck.pptx" and "deck.pptx",
once the reply also had the name plain in a sentence. One missing file is listed once, by its whole name."""
import pytest

from meshpool_harness.core import deliver as DL

GHOST, MEMO = "Ghost deck.pptx", "Credit memo Acme.docx"
NOTE = ("(I could not confirm that {} exists on your computer, so treat it as not made.)",
        "I read your message: [meshpool] Your reply says {} was made, but no such file exists on disk (",
        "I could not find a usable file for: {} (it does not exist). Treat it as not made, and ask me to make it again.",
        '("{}" was not saved: there is no such file on your computer.)',            # what the app says since 0.0.55
        'The answer names "{}", but no such file was saved.')


def missing(reply, root, asked="make it", made=()):
    return DL.claims_missing(reply, root, list(made), asked)


@pytest.mark.parametrize("name", [GHOST, MEMO, "Q3 Board pack (2).pptx", "2026 budget.xlsx"])
@pytest.mark.parametrize("said", [
    "Your file is ready: **{}**.", 'I saved it as "{}".', "I saved it as `{}`.", "I saved it as \u201c{}\u201d.", "I saved *{}*.",
    "The file is saved as {}.", "I created {} for you.", "I have saved the file as {} in your folder.", "Saved: {}",
    "Your file is ready: [{}]({}).", "Done. Here is [{}](<out/{}>).", "- {} is ready", "{} is ready.", "I made the file (**{}**).",
])
def test_a_missing_file_is_listed_once_by_its_whole_name(tmp_path, name, said):
    first = said.replace("{}", name)
    assert missing(first, tmp_path) == [name]
    assert missing("\n\n".join([first, *(n.format(name) for n in NOTE)]), tmp_path) == [name]
    assert missing("\n\n".join([*(n.format(name) for n in NOTE), first]), tmp_path) == [name]


@pytest.mark.parametrize("reply,want", [
    ("Your file is ready: [Open it](Ghost%20deck.pptx).", [GHOST]),
    ("I saved it as ghost deck.pptx.", ["ghost deck.pptx"]),
    ("I saved **ghost deck.pptx**.\nThe finished ghost deck.pptx is ready.", ["ghost deck.pptx"]),
    ("Saved to /nope/My folder/Board pack.pptx.", ["/nope/My folder/Board pack.pptx"]),
    ("I created `plan.docx`, see [the source](https://example.com/c d.pdf).", ["plan.docx"]),
    ("I created deck.pptx.", ["deck.pptx"]),
    ("How the model is built: Read Budget.xlsx for the inputs.", []),
    ("I saved Profit and loss.xlsx.", ["Profit and loss.xlsx"]),
    ("Generated the Report for Acme.docx.", ["Report for Acme.docx"]),
    ("I created slides and deck.pptx.", ["deck.pptx"]),
    ("Your deck.pptx is ready.", ["deck.pptx"]),
    ("The finished deck.pptx is ready.", ["deck.pptx"]),
    ("I created the PowerPoint deck.pptx.", ["deck.pptx"]),
])
def test_the_name_is_the_files_own_words(tmp_path, reply, want):
    assert missing(reply, tmp_path) == want


@pytest.mark.parametrize("reply,want", [
    ("I saved Ghost deck.pptx and Board deck.pptx.", [GHOST, "Board deck.pptx"]),
    ("I saved **Ghost deck.pptx** and **Credit memo Acme.docx**.", [GHOST, MEMO]),
    ("I saved Ghost deck.pptx and Credit memo Acme.docx.", [GHOST, MEMO]),
    ("I saved `Ghost deck.pptx` and `deck.pptx`.", [GHOST, "deck.pptx"]),
    ("I saved Ghost deck.pptx and deck.pptx.", [GHOST, "deck.pptx"]),
    ("I saved Ghost deck.pptx, Board deck.pptx and plan.pptx.", [GHOST, "Board deck.pptx", "plan.pptx"]),
    ("I saved Acme.docx.\nI also saved Credit memo Acme.docx.", ["Acme.docx", MEMO]),
])
def test_two_different_missing_files_are_both_listed(tmp_path, reply, want):
    assert missing(reply, tmp_path) == want


def test_a_file_that_is_there_is_still_found_by_any_of_these(tmp_path):
    (tmp_path / GHOST).write_text("x")
    for said in ("I saved it as {}.", "Your file is ready: [{}]({}).", "The finished {} is ready.", "Ready: **{}**"):
        assert missing(said.replace("{}", GHOST), tmp_path) == []
    assert missing("I saved Ghost deck.pptx and Board deck.pptx.", tmp_path) == ["Board deck.pptx"]
