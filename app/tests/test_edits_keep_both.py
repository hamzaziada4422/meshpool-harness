"""One file too many can be deleted; a letter written over is gone. When the model asks for a copy of a file the person
brought, that file stays as it is, whatever the message says. A second document under the name of the first is saved
beside it, unless the message is plainly a change to the first."""
from __future__ import annotations

import pytest
from docx import Document

from meshpool_harness.agent import mine
from meshpool_harness.agent import office_mcp_server as O
from tests.edits_files import proposal, texts, visible
from tests.test_edits_chat import ask, chat, proj, read  # noqa: F401 - the fixtures

TO_OMAR = [{"op": "replace_text", "find": "Regards, Sara", "replace": "Regards, Omar"}]

KEEP = [
    "غيّر السعر مع الاحتفاظ بالملف القديم",
    "غير السعر وخلي القديم زي ما هو",
    "عدل التاريخ في ملف تاني",
    "Change the client to Acme, I still need the old one", "Change the price to 500. Mine stays as it is",
    "Change the price to 500 but only in yours, mine is signed", "Change the price to 500 in a fresh file", "Make it in Arabic",
    "Change the price to 500, on the side please", "Fix the typos so I can compare with mine", "Change the sign-off to Omar",
    "Hands off the signed one, change the price", "make it shorter",
]


@pytest.mark.parametrize("how", [{"in_place": False}, {"output": "Proposal v2.docx"}], ids=["copy", "v2"])
@pytest.mark.parametrize("asked", KEEP)
def test_the_file_a_person_brought_stays_when_the_model_makes_a_copy(proj, asked, how):  # noqa: F811
    """"Change ..., mine is signed": the message begins as a change, so the signed file was the one that changed."""
    proposal(proj)
    was = (proj / "Proposal.docx").read_bytes()
    ask(asked)
    msg, err = O.edit_office_file("Proposal.docx", TO_OMAR, **how)
    other = [f for f in visible(proj) if f != "Proposal.docx"]
    assert not err and (proj / "Proposal.docx").read_bytes() == was and len(other) == 1, (msg, visible(proj))
    assert texts(proj / other[0])[-1] == "Regards, Omar" and "Proposal.docx itself was not changed" in msg


@pytest.mark.parametrize("asked", [
    "غيّر التوقيع إلى عمر مع الاحتفاظ بالملف القديم",
    "Change the sign-off to Omar. Mine stays as it is, it is signed"], ids=["arabic", "english"])
def test_the_reply_that_says_yours_is_untouched_is_true(proj, chat, asked):  # noqa: F811
    proposal(proj)
    was = (proj / "Proposal.docx").read_bytes()
    chat.turn(asked, [("edit_office_file", {"path": "Proposal.docx", "in_place": False, "operations": TO_OMAR})],
              "Saved as a second file, yours is untouched.")
    assert (proj / "Proposal.docx").read_bytes() == was and len(visible(proj)) == 2


def test_the_next_change_goes_into_the_copy_and_no_other_file_is_written_over(proj):  # noqa: F811
    proposal(proj)
    was = (proj / "Proposal.docx").read_bytes()
    ask("Change the sign-off to Omar, mine is signed")
    O.edit_office_file("Proposal.docx", TO_OMAR, output="Proposal v2.docx")
    ask("Change the sign-off to Mona")
    to = [{"op": "replace_text", "find": "Regards, Omar", "replace": "Regards, Mona"}]
    O.edit_office_file("Proposal v2.docx", to, output="Proposal v3.docx")
    assert visible(proj) == ["Proposal v2.docx", "Proposal.docx"] and texts(proj / "Proposal v2.docx")[-1] == "Regards, Mona"
    ask("One for Omar too, please")                                            # under the name of the copy that is there
    O.edit_office_file("Proposal.docx", TO_OMAR, output="Proposal v2.docx")
    assert len(visible(proj)) == 3 and texts(proj / "Proposal v2.docx")[-1] == "Regards, Mona"
    assert (proj / "Proposal.docx").read_bytes() == was


# ---- two documents, one name ---------------------------------------------------------------------------------------
SARA = "# Offer letter\n\nDear Sara, we are glad to offer you the role of analyst."
OMAR = "# Offer letter\n\nDear Omar, we are glad to offer you the role of designer."
PARKING = "# Memo\n\nTo all staff. The parking lot is closed for repairs in May and we will use the street."
MERGER = "# Memo\n\nTo the board. The merger with Acme is agreed and we will sign in June."
ACME, BETA = ("# Invoice\n\n{} owes {} for the design work.".format(*x) for x in (("Acme", 500), ("Beta", 700)))
SARA_AR = "# خطاب تعيين\n\nالسيدة سارة، يسرنا تعيينك محللة في الشركة."
OMAR_AR = "# خطاب تعيين\n\nالسيد عمر، يسرنا تعيينك مصمما في الشركة."

TWO = [
    ("Write a job offer letter for Sara, analyst", "Omar too, as a designer", "Offer letter", SARA, OMAR),
    ("Write a job offer letter for Sara, analyst", "Now Omar, he will be a designer", "Offer letter", SARA, OMAR),
    ("Write a job offer letter for Sara, analyst", "Add one for Omar, designer", "Offer letter", SARA, OMAR),
    ("Write a job offer letter for Sara, analyst", "Add Omar, designer", "Offer letter", SARA, OMAR),
    ("Write a job offer letter for Sara, analyst", "Omar should be offered a job as designer", "Offer letter", SARA, OMAR),
    ("Write a job offer letter for Sara, analyst", "Omar is missing, he will be a designer", "Offer letter", SARA, OMAR),
    ("Write a job offer letter for Sara, analyst", "Omar should have one too, as designer", "Offer letter", SARA, OMAR),
    ("Write a memo to staff about parking", "The board should be told about the merger", "Memo", PARKING, MERGER),
    ("Write a memo to staff about parking", "Prepare the memo to the board about the merger", "Memo", PARKING, MERGER),
    ("Write a memo to staff about parking", "We also have to tell the board about the merger with Acme", "Memo", PARKING, MERGER),
    ("Write an invoice for Acme, 500", "Beta gets one as well, 700", "Invoice", ACME, BETA),
    ("Write an invoice for Acme, 500", "The invoice for Beta is 700, for the same design work", "Invoice", ACME, BETA),
    ("Write up the minutes of Monday", "Here are my notes from Thursday's meeting: Sara wants a new laptop. Write them up", "Minutes",
     "# Minutes\n\nMonday. Sara and Omar met about the budget.", "# Minutes\n\nThursday. Sara wants a new laptop."),
    ("Write up the minutes of Monday", "Thursday:\nFix the printer\nSara wants a laptop\nCall Omar", "Minutes",
     "# Minutes\n\nMonday. Sara and Omar met about the printer.", "# Minutes\n\nThursday. Fix the printer. Sara wants a laptop."),
    ("اكتب خطاب تعيين لسارة", "وعمر كمان بوظيفة مصمم", "خطاب تعيين", SARA_AR, OMAR_AR),
    ("اكتب خطاب تعيين لسارة", "عايز خطاب لعمر برضه", "خطاب تعيين", SARA_AR, OMAR_AR),
    ("اكتب خطاب تعيين لسارة", "عدل الخطاب لعمر", "خطاب تعيين", SARA_AR, OMAR_AR),
]


@pytest.mark.parametrize("make, ext", [(O.make_document, ".docx"), (O.make_pdf, ".pdf")], ids=["word", "pdf"])
@pytest.mark.parametrize("first, then, name, one, two", TWO, ids=[t[1][:32].split("\n")[0] for t in TWO])
def test_a_second_document_does_not_replace_the_first(proj, make, ext, first, then, name, one, two):  # noqa: F811
    ask(first)
    make(one, name + ext)
    was = (proj / (name + ext)).read_bytes()
    ask(then)
    make(two, name + ext)
    assert len(visible(proj)) == 2 and (proj / (name + ext)).read_bytes() == was, visible(proj)


@pytest.mark.parametrize("then, two", [
    ("Same but in Arabic", "# خطاب إلى Acme\n\nالسادة Acme، سيتأخر التسليم أسبوعا."),
    ("Make it in Arabic", "# خطاب إلى Acme\n\nالسادة Acme، سيتأخر التسليم أسبوعا."),
    ("Change it, I want it for our Cairo office", "# خطاب إلى Acme\n\nالسادة Acme، سيتأخر التسليم أسبوعا."),
    ("Now in French", "# Lettre à Acme\n\nChère Acme, la livraison a une semaine de retard."),
], ids=["same-but", "make-it", "language-only-in-the-text", "french"])
def test_a_translation_is_a_second_file(proj, chat, then, two):  # noqa: F811
    """The company's name in Latin letters was enough to take the Arabic letter for the English one."""
    chat.turn("Write a letter to Acme about the delay", [("make_document", {
        "markdown": "# Letter to Acme\n\nDear Acme, the delivery is late by a week.", "filename": "Letter.docx"})], "Saved.")
    was = (proj / "Letter.docx").read_bytes()
    chat.turn(then, [("make_document", {"markdown": two, "filename": "Letter.docx"})], "It is ready.")
    assert len(visible(proj)) == 2 and (proj / "Letter.docx").read_bytes() == was, visible(proj)


def test_a_change_said_before_is_not_read_into_the_next_message(proj):  # noqa: F811
    from engines.forge.units import latest_first
    said = ["Write a job offer letter for Sara", "Change the date to May"]
    ask(said[0])
    O.make_document(SARA, "Offer letter.docx")
    ask(latest_first([*said, "Omar too"]))
    O.make_document(OMAR, "Offer letter.docx")
    assert len(visible(proj)) == 2 and "Sara" in read(proj / "Offer letter.docx")
    ask(latest_first([*said, "yes please"]))
    msg, _ = O.make_document(SARA.replace("analyst", "analyst from May"), "Offer letter.docx")
    assert len(visible(proj)) == 2 and "from May" in read(proj / "Offer letter.docx"), msg
    assert "Omar" in read(proj / "Offer letter (Omar).docx")
    ask("Make it shorter")                                                     # Omar's, under the name of Sara's
    O.make_document(OMAR.replace("we are glad to", "we"), "Offer letter.docx")
    assert len(visible(proj)) == 2 and "Sara" in read(proj / "Offer letter.docx") and "we offer" in read(proj / "Offer letter (Omar).docx")


@pytest.mark.parametrize("asked", [
    "Shorter please", "Make it shorter. The board has no time", "Make it shorter but keep the table", "It is too formal", "More formal please",
    "The date is missing", "Rewrite the second paragraph, the rest stays the same", "It needs to be shorter", "Could you make the tone friendlier",
    "Please make these changes:\n1. Date to May\n2. Sign as Omar\n3. Drop the table\n4. Bold title", "Use 500 instead of 400",
    "Thanks! Looks good.\nChange the date to May", "I would like the price changed to 500", "put back the old intro", "No, the date is 5 May",
    "اختصره", "خليه أقصر من فضلك", "طويل جدا", "غير التاريخ والباقي كما هو", "عدل الفقرة الثانية", "ممكن تختصر المقدمة"])
def test_a_plain_change_is_still_one_file(proj, asked):  # noqa: F811
    """And the answer says that the earlier text is no longer in the file."""
    ask("Write a memo to staff about parking")
    O.make_document(PARKING, "Memo.docx")
    ask(asked)
    msg, _ = O.make_document("# Memo\n\nTo all staff. Parking lot closed in May.", "Memo v2.docx")
    assert visible(proj) == ["Memo.docx"] and "lot closed" in read(proj / "Memo.docx") and "earlier text of Memo.docx is replaced" in msg


def test_a_copy_the_model_wants_of_a_file_of_the_chat_is_judged_by_its_text(proj):  # noqa: F811
    """The message is not read for it ("make it for Omar", "on the side please"): a text that is for somebody else is a
    second file, a small change is not."""
    for asked in ("Make it for Omar", "Change the name to Omar, one letter each", "\u062e\u0644\u064a\u0647\u0627 \u0644\u0639\u0645\u0631"):
        for f in proj.glob("*.docx"):
            f.unlink()
        ask("Write a job offer letter for Sara")
        O.make_document(SARA, "Offer letter.docx")
        was = (proj / "Offer letter.docx").read_bytes()
        ask(asked)
        msg, _ = O.edit_office_file("Offer letter.docx", [{"op": "replace_text", "find": "Dear Sara", "replace": "Dear Omar"}], in_place=False)
        assert len(visible(proj)) == 2 and (proj / "Offer letter.docx").read_bytes() == was, (asked, msg)
    ask("The role is manager")
    msg, _ = O.edit_office_file("Offer letter.docx", [{"op": "replace_text", "find": "analyst", "replace": "manager"}], in_place=False)
    assert len(visible(proj)) == 2 and "manager" in read(proj / "Offer letter.docx") and "is replaced" in msg


def test_a_page_written_with_its_items_left_out_keeps_them(proj, chat):  # noqa: F811
    """A Work chat writes a text file with apply_patch: "existing items" in it was written as it stood, the items were gone."""
    page = "<ul>\n  <li>Tea 20</li>\n  <li>Coffee 30</li>\n  <li>Water 10</li>\n</ul>\n"
    (proj / "menu.html").write_text(page)
    _said, tools = chat.turn("Add milk for 10 to the menu page", [("apply_patch", {"input": (
        "*** Begin Patch\n*** Add File: menu.html\n+<ul>\n+  <!-- ... existing items ... -->\n+  <li>Milk 10</li>\n+</ul>\n*** End Patch")})],
        "I could not add it.")
    assert (proj / "menu.html").read_text() == page and "existing items" in str(tools), tools
