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
    assert d("i = Image.open('bg.jpg')\nImageDraw.Draw(i).text((1, 1), 'TAM 4bn')\ni.save('tam.jpg')", ask), "words over a photo"
    assert not d("i = Image.open('me.jpg')\nm = Image.new('L', i.size)\nImageDraw.Draw(m).ellipse((0, 0, 9, 9), fill=255)\n"
                 "i.putalpha(m)\ni.save('me round.png')", ask), "a photo cut to a circle"
    plot = "plt.plot(x)\nplt.savefig('sales.png')"
    assert not d(plot, "Make a deck about tea, and a Word report with a chart of the sales")
    for ask in ("Make a deck from report.docx", "Turn this Word document into one slide", "Make a slide from this email and a "
                "Word document", "Make a slide about our website", "Make a report presentation",
                "Make a one page brief on tea as a slide", "We need a website for tea. Make a slide about why"):
        assert d(plot, ask), "the document is what the slide is made from"
    for ask in ("Write a Word report about sales with a chart, and make a deck from it", "Make a deck and a memo about tea with "
                "charts", "Make a deck about tea and add a chart to the Word report"):
        assert not d(plot, ask), ask


STOP = """Make a deck for people who want a tool that tracks orders
Build me a small app, then make a pitch deck for it
We need a website that sells tea. Create a deck to convince my boss
Create a deck comparing CRM tools for small shops
Create a website and app redesign presentation
Make an app to track tea and make a deck about it
Make a website with a presentation about tea
Make a presentation about our new code that saves money
Create a tool that sorts photos, and slides about it
Create a loyalty program for cafes, in slides
Design a mobile app for dog walkers in a slide deck"""
GO = """Write a script that makes a title slide and a chart slide for each region
Build me an app. It should turn my notes into slides.
I need a tool, it should turn my notes into slides
Build me a slide generator
Create an app that turns meeting notes into a presentation
Make a PowerPoint add-in that numbers my slides
Write a macro for PowerPoint that makes all slides blue
Can you write a script to build a deck from data.json every Monday?
Create a website where teachers can upload notes and get a presentation"""


def test_the_thing_asked_for_decides_not_a_word_in_the_message():
    add = "p = Presentation()\np.slides.add_slide(l)\np.save('x.pptx')"
    for ask in STOP.split("\n"):
        assert builds_deck_by_hand(add, ask), ask
    for ask in GO.split("\n"):
        assert not builds_deck_by_hand(add, ask), ask
