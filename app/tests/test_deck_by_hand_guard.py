"""Slides asked for are built by the slides engine on every route (owner, Dec 2026: "the slides are not using the
engine"). Outside Work, a python-pptx deck written by the agent itself was allowed."""
from meshpool_harness.office_intent import builds_deck_by_hand

ASK = "Make me a 6 slide pitch book for a SaaS take-private with comps and an LBO summary"


def test_new_deck_in_python_pptx_is_refused():
    assert builds_deck_by_hand("python3 -c 'from pptx import Presentation; p = Presentation(); p.save(\"x.pptx\")'", ASK)


def test_add_slide_and_pptxgenjs_are_refused():
    assert builds_deck_by_hand("prs.slides.add_slide(layout)", ASK)
    assert builds_deck_by_hand("const p = new PptxGenJS();", ASK)


def test_reading_a_deck_is_fine():
    assert not builds_deck_by_hand("python3 -c 'from pptx import Presentation; print(len(Presentation(\"a.pptx\").slides))'", ASK)


def test_not_a_slides_turn_is_fine():
    assert not builds_deck_by_hand("p = Presentation()", "fix the failing test in utils.py")


def test_user_asked_for_code_is_fine():
    assert not builds_deck_by_hand("p = Presentation()", ASK + ", write it with python-pptx")


def test_the_users_own_program_a_merge_and_an_empty_file_are_fine():
    add = "p = Presentation()\np.slides.add_slide(l)\np.save('x.pptx')"
    for ask in ("Write me a Python script that makes a slide for each row of products.csv",
                "Build a small web page where I paste notes and download them as slides",
                "I need a tool that turns my notes into slides"):
        assert not builds_deck_by_hand(add, ask), ask
    for ask in ("Make a deck about our new web app", "Create a pitch deck for our app", "Make a slide on our website",
                "Make a PowerPoint for the sales tool", "Build a one page website deck"):
        assert builds_deck_by_hand(add, ask), ask
    merge = "a, b = Presentation('a.pptx'), Presentation('b.pptx')\nn = a.slides.add_slide(l)\nn.shapes._spTree.append(deepcopy(x))"
    assert not builds_deck_by_hand(merge, "Merge a.pptx and b.pptx into one presentation")
    assert not builds_deck_by_hand("p = Presentation()\np.save('x.pptx')", "Give me an empty PowerPoint file")
    assert builds_deck_by_hand(add + "\ns.shapes.title.text = 'Tea'", "Make a deck about tea with no blank slides")


def test_only_a_slide_drawn_with_code_is_a_slide_picture():
    from meshpool_harness.office_intent import draws_slide_picture as d
    ask = "Make a slide about the tea market"
    assert d("i = Image.new('RGB', (9, 9))\nImageDraw.Draw(i).text((1, 1), 'Tea')\ni.save('s.png')", ask)
    assert d("import matplotlib.pyplot as plt\nplt.bar(x, y)\nplt.savefig('slide.png')", ask)
    assert not d("from PIL import Image\nImage.open('me.jpg').resize((40, 40)).save('small.jpg')", ask)
    assert not d("i = Image.open('me.jpg')\nImageDraw.Draw(i).text((1, 1), 'Draft')\ni.save('me draft.jpg')", ask)
    plot = "plt.plot(x)\nplt.savefig('sales.png')"
    assert not d(plot, "Make a deck about tea, and a Word report with a chart of the sales")
    assert d(plot, "Make a deck from report.docx"), "the document is what the deck is made from"
