"""PR 6, repairs of the third review (reviews-pr6.md, "Round 3"): signs and labels in an Arabic text, in the answer and in the person's own message."""
import pytest

from tests.test_found_b3 import LAST, drawn, pg, reply  # noqa: F401

MINE = "#col .msg-user .b"


def said(pg, text):  # noqa: F811
    """The person's own message as the chat draws it."""
    pg.evaluate("""t => { document.querySelectorAll(".msg-user").forEach(n => n.remove()); const n = document.createElement("div"); n.className = "msg-user";
        n.innerHTML = `<div class="b">${userBody(t)}</div>`; document.querySelector("#col").append(n); }""", text)
    assert pg.evaluate("s => (document.querySelector(s + ' .ulong') || document.querySelector(s)).textContent", MINE) == text                 # a copy has no hidden marks


@pytest.mark.parametrize("text, label", [("القاعة ك-101 في الدور الأول.", "ك-101"), ("المبنى ب-4 والمبنى ل-7.", "ل-7"), ("النموذج ف-45 مطلوب.", "ف-45"), ("الفئة و-2 من الجدول.", "و-2"),
                                         ("الفرق -450 جنيه في الشقة ب-12.", "ب-12")], ids=["room", "building", "form", "class", "after a figure"])
@pytest.mark.parametrize("draw", [(reply, LAST), (said, MINE)], ids=["answer", "own"])
def test_a_letter_and_a_number_stay_one_label(pg, text, label, draw):  # noqa: F811
    draw[0](pg, text)
    letter, number = label.split("-")
    assert drawn(pg, draw[1], label) == [f"{number}-{letter}"]


@pytest.mark.parametrize("text, want", [("الفرق -450 و-120 عن الموازنة.", ["-450", "-120"]), ("خسر الفرع ب-450 درهم.", ["-450"]), ("تراجع الربح ب-3 مليون هذا العام.", ["-3"]),
                                        ("الفرق بين الفرعين -450/+300 جنيه.", ["-450", "+300"]), ("النمو في الفرعين -3%/+2% هذا العام.", ["-3%", "+2%"])],
                         ids=["and", "by, a currency", "by, millions", "slash", "slash, percent"])
@pytest.mark.parametrize("draw", [(reply, LAST), (said, MINE)], ids=["answer", "own"])
def test_a_sign_on_an_amount_stands_before_it(pg, text, want, draw):  # noqa: F811
    draw[0](pg, text)
    assert drawn(pg, draw[1], *want) == want


@pytest.mark.parametrize("text", ["غيري فرق الشيك في C12 لـ -180.50", "غيري فرق الشيك في C12 لـ -180.50\nوشكرا <b>لك</b>", "\n".join(["غيري فرق الشيك في C12 لـ -180.50"] * 16)],
                         ids=["one line", "two lines", "a long one"])
def test_the_persons_own_message_is_drawn_the_same_way(pg, text):  # noqa: F811
    said(pg, text)
    assert drawn(pg, MINE, "-180.50") == ["-180.50"]


@pytest.mark.parametrize("text", ["Change C12 to -180.50 & save <b>it</b>", "الفرق -٤٥٠ جنيه", "انظر الملف /home/a/ب-12/x.docx"], ids=["english", "arabic digits", "path"])
def test_what_needs_nothing_gets_nothing(pg, text):  # noqa: F811
    said(pg, text)
    assert not pg.evaluate("s => document.querySelectorAll(s + ' [dir]').length", MINE)
