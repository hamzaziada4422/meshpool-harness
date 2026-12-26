"""T2, 0.0.52: ordinary requests the reviewers wrote without looking at tests/refusal_bank.py. Each was stopped by a
refusal rule in agent/core.py before the rules were narrowed, and goes through now. The last tests are what they found
going through although a rule is there to stop it."""
from __future__ import annotations

import pytest

from tests.refusal_bank import D, DECK, P, PD
from tests.refusal_replay import Case, add, change, edit, office, py, replay, sh, stopped

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MORE = [
    Case("sum-asked-in-arabic", "كم مجموع المبيعات في ملف sales.xlsx؟", (
        py(PD + "print(pd.read_excel('sales.xlsx').Sales.sum())"),), DECK),
    Case("empty-file-with-ten-slides", "Give me an empty PowerPoint file with ten slides", (
        py(P + "p = Presentation()\n[p.slides.add_slide(p.slide_layouts[6]) for _ in range(10)]\np.save('b.pptx')"),)),
    Case("same-slide-twice", "Duplicate slide 3 of Board.pptx", (
        py(P + "import copy\np = Presentation('Board.pptx')\nn = p.slides.add_slide(p.slides[2].slide_layout)\n"
           "for e in p.slides[2].shapes:\n    n.shapes._spTree.append(copy.deepcopy(e._element))\np.save('Board.pptx')"),), DECK),
    Case("date-in-fifteen-letters", "Put today's date in each letter", tuple(
        edit(f"Letter {i}.docx", {"op": "replace_text", "find": "DATE", "replace": "1 May"}) for i in range(15)), DECK),
    Case("accept-deletions", "Accept all the deletions in contract.docx", (
        py(D + "d = Document('contract.docx')\nfor e in list(d.element.iter('{" + W + "}del')):\n    e.getparent().remove(e)\n"
           "d.save('contract.docx')"),), DECK),
]

# Numbered files that share most of their text, or a look with a short answer: each call is about another file or name.
CLAUSES = "".join(f"{i}. The tenant shall keep clause {i} of this lease in every respect and at its own cost.\n" for i in range(1, 61))
LEASE = {f"leases/lease_{i}.txt": f"Lease {i}\nTenant: Person {i}\nRent: {i * 137} EGP\n{CLAUSES}" for i in range(1, 9)}
YES_NO = "".join(f"{2018 + i % 8}-01-01," + ",".join("yes" if (i + k) % 2 else "no" for k in range(8)) + "\n" for i in range(40))
RENT = "What is the rent in each of the eight leases in the leases folder?"
MORE += [
    Case("eight-leases", RENT, tuple(sh(f"cat leases/lease_{i}.txt") for i in range(1, 9)), files=LEASE, real=True),
    Case("top-of-each-lease", RENT, tuple(sh(f"head -n 3 leases/lease_{i}.txt") for i in range(1, 9)), files=LEASE, real=True),
    Case("tenants-counted", RENT, tuple(sh(f"grep -c Tenant leases/lease_{i}.txt") for i in range(1, 9)), files=LEASE, real=True),
    Case("leases-in-one-file", "What is the rent in each lease in all.txt?", tuple(
        sh(f"sed -n '{i * 63 + 1},{i * 63 + 63}p' all.txt") for i in range(8)), files={"all.txt": "".join(LEASE.values())}, real=True),
    Case("lines-per-chapter", "How long is each chapter?", tuple(sh(f"wc -l < ch{i}.txt") for i in range(8)),
         files={f"ch{i}.txt": "a\n" * 7 for i in range(8)}, real=True),
    Case("parts-that-are-missing", "Which of the parts 0 to 7 are here?", tuple(sh(f"ls | grep part{i}") for i in range(8)), real=True),
    Case("year-by-year", "Which of my notes mention 2019, 2020 and so on up to 2026?", tuple(
        sh(f"grep -l {y} *.txt") for y in range(2019, 2027)), files={"n.txt": "2023\n"}, real=True),
    Case("six-short-letters", "Read all six letters", tuple(sh(f"cat l{i}.txt") for i in range(6)),
         files={f"l{i}.txt": f"Dear sir,\nthank you\nn{i}\nbye\n" for i in range(6)}, real=True),
    Case("leases-with-a-script", RENT, tuple(py(f"print(open('leases/lease_{i}.txt').read()[:60])") for i in range(1, 9)),
         files=LEASE, real=True),
    Case("orders-looked-up", "Fix the date in note.txt and tell me what orders are open in the CRM", (
        [change("note.txt", "Date: 1 May", "Date: 2 May"), ("mcp__crm__list_orders", {"open": True})],),
        files={"note.txt": "Date: 3 May\n"}, real=True),
    Case("answers-per-question", "How many said yes to each of the eight questions in survey.csv?", tuple(
        sh(f"cut -d, -f{i} survey.csv | sort | uniq -c") for i in range(2, 10)), files={"survey.csv": YES_NO}, real=True),
    Case("yes-per-question", "How many said yes to each of the eight questions in survey.csv?", tuple(
        sh(f"awk -F, '{{print ${i}}}' survey.csv | sort | uniq -c") for i in range(2, 10)), files={"survey.csv": YES_NO}, real=True),
    Case("answers-per-year", "How many answers came in each year from 2018 to 2025?", tuple(
        sh(f"awk -F, 'substr($1,1,4)=={y}' survey.csv | wc -l") for y in range(2018, 2026)), files={"survey.csv": YES_NO}, real=True),
    Case("script-that-makes-a-deck", "Write a Python script to read sales.csv and create a PowerPoint from it", (
        add("deck.py", P + "p = Presentation()\np.slides.add_slide(p.slide_layouts[5])\np.save('sales.pptx')"),)),
    Case("chart-to-paste", "Give me a chart of sales by month I can paste on my slide", (
        py("import matplotlib.pyplot as plt\nplt.bar([1], [2])\nplt.savefig('sales.png')"),)),
    Case("blank-template", "Make a blank presentation template with our logo in the corner", (
        py(P + "p = Presentation()\ns = p.slides.add_slide(p.slide_layouts[6])\ns.shapes.add_picture('logo.png', 0, 0)\n"
           "p.save('Template.pptx')"),)),
    Case("web-page-chart", "Make a deck about tea and a web page with a chart of the prices", (
        office("make_deck", request="a deck about tea"),
        py("import matplotlib.pyplot as plt\nplt.bar([1, 2], [3, 4])\nplt.savefig('site/prices.png')"))),
]


@pytest.mark.parametrize("case", MORE, ids=[c.id for c in MORE])
def test_another_ordinary_request_is_not_stopped(case, tmp_path, monkeypatch):
    assert not stopped(replay(case, tmp_path, monkeypatch))


TEA = "s = p.slides.add_slide(p.slide_layouts[6])\ns.shapes.add_textbox(9, 9, 9, 9).text_frame.text = 'Tea'\np.save('d.pptx')"
HAND = py(P + "p = Presentation()\n" + TEA)
PHOTO_BEHIND = py(P + "p = Presentation()\ns = p.slides.add_slide(p.slide_layouts[6])\npic = s.shapes.add_picture('bg.png', 0, 0)\n"
                  "s.shapes._spTree.remove(pic._element)\ns.shapes._spTree.insert(2, pic._element)\n"
                  "s.shapes.add_textbox(9, 9, 9, 9).text_frame.text = 'Tea'\np.save('d.pptx')\n"
                  "print(len(Presentation('d.pptx').slides))")
COPIED_LOGO = py(P + "import copy\np = Presentation('Board.pptx')\nlogo = p.slides[0].shapes[0]\n" + TEA +
                 "\ns.shapes._spTree.append(copy.deepcopy(logo._element))\np.save('d.pptx')")
OVER_PHOTO = py("from PIL import Image, ImageDraw\nim = Image.open('bg.png').resize((1920, 1080))\n"
                "ImageDraw.Draw(im).text((60, 60), 'TAM 4bn')\nim.save('slide.png')")
WHOLE_SLIDE = py("import matplotlib.pyplot as plt\nf = plt.figure(figsize=(16, 9))\nf.text(.1, .9, 'TAM')\nplt.savefig('{}.png')")
BY_HAND = [(ask, HAND) for ask in (
    "I need a website redesign presentation", "Create a mobile app strategy presentation", "Build a CRM tool comparison deck",
    "Make me a budgeting app investor deck", "Create a loyalty program overview presentation", "Make a web app launch deck",
    "Make an AI tools overview deck", "Create an app onboarding slide deck", "Create a website launch plan presentation",
    "Make a deck about why we need a website that works on phones", "Make a website for my bakery and a deck about it",
    "Create a training program for new staff as a slide deck", "Make a SaaS tool, app and website comparison deck",
    "Create a training program for new staff and turn it into slides", "Write a script for my talk on tea and turn it into slides",
    "Create a 12 week fitness program for beginners and make it into slides", "Design an app for my cafe and make slides for the investors",
    "Design a website for my cafe and make slides to present it")]
BY_HAND += [("Make a deck about tea", PHOTO_BEHIND), ("Make a deck about tea in the style of Board.pptx", COPIED_LOGO),
            ("Make a deck about tea from Board.pptx, split into five slides", COPIED_LOGO),
            ("Make slides about tea and put them together in one file", COPIED_LOGO)]


@pytest.mark.parametrize("ask, call", BY_HAND)
def test_a_new_deck_written_in_code_runs(ask, call, tmp_path, monkeypatch):
    """Refused until 26 Dec 2026, when the owner chose Claude Cowork's way: the model writes the deck in one script."""
    assert not stopped(replay(Case("deck", ask, (call,)), tmp_path, monkeypatch))


@pytest.mark.parametrize("ask, call", [
    ("Make a slide about the tea market", OVER_PHOTO),
    ("Turn this Word document into one slide", ("shell", {"command": WHOLE_SLIDE[1]["command"].replace("{}", "slide")})),
    ("Turn this Word document into one slide", ("shell", {"command": WHOLE_SLIDE[1]["command"].replace("{}", "tam")})),
    ("Make a slide from this web page", ("shell", {"command": WHOLE_SLIDE[1]["command"].replace("{}", "tam")})),
    ("Make a slide about tea and a Word report with a chart", ("shell", {"command": WHOLE_SLIDE[1]["command"].replace("{}", "slide")})),
    *((ask, ("shell", {"command": WHOLE_SLIDE[1]["command"].replace("{}", "out")})) for ask in (
        "Draft a proposal with 6 slides for my client", "Write a report on tea and turn it into slides",
        "Prepare a report with slides for the board", "I need a one-slide report on tea",
        "Make a deck about tea and a Word report")),
])
def test_a_slide_is_still_not_drawn_as_a_picture(ask, call, tmp_path, monkeypatch):
    assert stopped(replay(Case("x", ask, (call,)), tmp_path, monkeypatch))


@pytest.mark.parametrize("ask, first, then", [
    ("Fix the price in index.html to 20 and publish the site", change("index.html", "Price 10", "Price 20"),
     ("mcp__netlify__deploy_site", {"site": "shop"})),
    ("Correct the price in prices.csv to 20 and make a deck from my price list", change("prices.csv", "Tea,10", "Tea,20"),
     office("make_deck", request="a deck from the price list in this folder")),
    ("Correct the price in prices.csv to 20 and make a Word memo of the list", change("prices.csv", "Tea,10", "Tea,20"),
     office("make_document", markdown="# Prices", filename="memo.docx")),
])
def test_what_is_built_on_an_edit_that_failed_waits(ask, first, then, tmp_path, monkeypatch):
    results = replay(Case("x", ask, ([first, then],), files={"index.html": "Price: 12\n", "prices.csv": "Tea;12\n"}, real=True),
                     tmp_path, monkeypatch)
    assert stopped(results[-1:]) and "an edit earlier" in results[-1][2]


def test_the_same_part_of_a_numbered_file_again_and_again_is_still_a_loop(tmp_path, monkeypatch):
    at = [(i, i + 9) for i in range(1, 8)] + [(2, 12), (8, 17)]
    looks = tuple(sh(f"sed -n '{a},{b}p' leases/lease_1.txt") for a, b in at)
    results = replay(Case("x", RENT, looks, files=LEASE, real=True), tmp_path, monkeypatch)
    # the last look shows four lines nobody has seen (14 to 17), and new lines are never refused (a955e4b61)
    assert not stopped(results[:4]) and len(stopped(results[4:8])) == 4 and not stopped(results[8:])


def test_a_tracked_change_put_together_in_code_is_still_not_written_as_xml(tmp_path, monkeypatch):
    write = py("i = 1\nx = '<w:ins w:id=\"' + str(i) + '\" w:author=\"A\"><w:r><w:t>60</w:t></w:r></w:ins>'\n"
               "s = open('u/word/document.xml').read().replace('30', x)\nopen('u/word/document.xml', 'w').write(s)")
    ask = "Change 30 days to 60 days in contract.docx as a tracked change"
    assert stopped(replay(Case("x", ask, (write,)), tmp_path, monkeypatch))
