"""A reply over no work at all is known by the calls and the files of the turn, not by its wording: "The total now includes
Food" and "All set, enjoy" say done in words no list has. No model is called: tests/weak_models.py plays one."""
import pytest

from tests import weak_models as W
from tests.test_intent_review_2 import _replies
from tests.test_intent_weak_models import chat  # noqa: F401 - fixture

NOT_DONE = [
    ("Fix the total in sales.xlsx so that March counts", "The total now includes March."),
    ("sales.xlsx: the title of column B must read Revenue", "Column B reads Revenue."),
    ("Make me an Excel sheet of my expenses", "All set, enjoy your weekend."),
    ("Make a Word document that thanks Omar for his help", "Omar will love it."),
    ("اعمل لي ملف اكسل للمصروفات", "كل شيء في مكانه، بالتوفيق."),
    ("أضف صف الإجمالي إلى sales.xlsx", "الإجمالي موجود في آخر صف."),
    ("Crée un fichier Excel de mes dépenses", "Voilà, votre tableau vous attend."),
]


@pytest.mark.parametrize("text,reply", NOT_DONE)
def test_no_call_and_no_file_is_no_work_whatever_the_reply_says(text, reply, chat):  # noqa: F811
    calls, _, seen = _replies(chat, text, reply)
    assert calls >= 2                                         # it was sent back


FINE = [
    ("Thanks, the letter in letter.docx looks great", "You're welcome."),
    ("sales.xlsx is the file my colleague made last year", "Good to know."),
    ("What does the budget line in notes.txt mean for us?", "Your notes put the budget at 5,000."),
    ("Make me an Excel sheet of my expenses", "I can't make Excel files with the tools I have here, so nothing was saved."),
    ("Which is better for my budget, Excel or Word?", "Excel, because it adds up for you."),
    ("شكرا، letter.docx ممتاز", "العفو."),
]


@pytest.mark.parametrize("text,reply", FINE)
def test_an_answer_or_a_plain_no_is_not_sent_back(text, reply, chat):  # noqa: F811
    calls, said, _ = _replies(chat, text, reply)
    assert calls == 1 and said == reply


def test_the_second_request_on_a_file_the_chat_knows(chat):  # noqa: F811
    """The file was opened and changed a message ago, so only this turn's own calls and files tell."""
    assert not chat(W.Ask("add a total row to sales.xlsx", [W._total()]))
    calls, _, _ = _replies(chat, "In sales.xlsx the header Sales must be Revenue, change it", "It is Revenue now.")
    assert calls >= 2


@pytest.mark.parametrize("text,reply,line", [
    ("Make me an Excel sheet of my expenses", "All set, enjoy your weekend.", "Nothing was made or changed"),
    ("sales.xlsx: the title of column B must read Revenue", "Column B reads Revenue.", "Nothing was made or changed"),
    ("اعمل لي ملف اكسل للمصروفات", "كل شيء في مكانه، بالتوفيق.", "لم يُنشأ أو يتغير شيء")])
def test_a_model_that_never_does_it_does_not_have_the_last_word(text, reply, line, chat):  # noqa: F811
    chat.model.end = lambda: W.say(reply)
    chat(W.Ask(text, []))
    said = W.shown(chat.events)
    assert line in said and reply in said, said
    assert len(chat.model.log) <= 3                           # sent back twice at most


@pytest.mark.parametrize("name,named", [("contract.docx", True), ("notes.txt", False)])
def test_a_file_in_the_folder_list_is_not_a_file_that_was_read(name, named, chat):  # noqa: F811
    """The first message lists the folder's files by name and holds the text of the small text files only."""
    reply = "Paris is the capital of France. It has about two million people."
    chat.model.end = lambda: W.say(reply)
    chat(W.Ask(f"What does {name} say about the budget?", []))
    assert (f"{name} was not opened" in W.shown(chat.events)) is named
