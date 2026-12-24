"""T2, 0.0.52: what a message asks to have made (asked_thing.py), in many wordings. A new deck goes through the slides
engine also when the message first names a training program, a talk script, an app or a site, and a report "in slides" is
a deck. A script or an app that makes slides, and a report beside a deck, are what they are."""
import time

import pytest

from meshpool_harness.office_intent import builds_deck_by_hand, draws_slide_picture

HAND = "p = Presentation()\ns = p.slides.add_slide(l)\ns.shapes.title.text = 'Tea'\np.save('d.pptx')"
CHART = "import matplotlib.pyplot as plt\nplt.bar([1], [2])\nplt.savefig('c.png')"
DRAWN = "import matplotlib.pyplot as plt\nf, ax = plt.subplots(figsize=(16, 9))\nf.text(.1, .9, 'TAM')\nplt.savefig('out.png')"

A_DECK = """Write a script for my talk on tea and turn it into slides
Write a script for a 10 minute presentation about tea and make slides for it
Write a script for my presentation
Write a script for my presentation on tea and create the slides
Write a script for the webinar and put the main points on slides
Write a podcast script and convert it into slides
Write a script for my pitch and build the deck
Write a script for my pitch and build the slides
Give me a script for the talk and 10 slides
Write a script for a training video and make slides from it
Write a script to present tea to investors with slides
Draft a script for my speech and give me slides to go with it
Create a training program for new staff and give me the slides
Create a training program for new staff and put it in slides
Create a training program for new staff and turn it into slides
Create a training program for new staff and make slides for it
Create a 12 week fitness program for beginners and make it into slides
Create a loyalty program for my cafe and explain it in slides
Design a referral program for our app and present it in 5 slides
Plan an app for my cafe and make slides that explain it
Design an app for my cafe and make slides for the investors
Design a website for my cafe and make slides to present it
Make a website for my cafe, and slides to present it to my partner
Build a landing page for my cafe and slides to present it
Create an app for my cafe and prepare slides showing how it works
Build a budgeting tool for students and make a presentation to show it to the class
Write a Python script for my class project that sorts numbers, and make slides explaining it
Write a script that sorts numbers and slides explaining how it works
Write a program that sorts numbers and create slides that explain the code
Create a bot for my shop and make slides to show my boss what it does
I need a website redesign presentation
Create a mobile app strategy presentation
Make a web app launch deck
Make an AI tools overview deck
Create a loyalty program overview presentation
Build a CRM tool comparison deck
Make a deck about a tool that converts slides to PDF
I want to show my app to investors, make me a deck
Make an app for tracking tea. Put it in slides for investors.
I need slides to pitch my app that turns slides into videos
Make a presentation about the script we use to generate slides
Build a pitch for my app, 10 slides
I have an app that makes slides. Create a pitch deck for it
I built a tool that generates presentations. Make a deck to sell it to schools
We are launching a website that creates slides for teachers; make an investor deck
Create a 5-slide overview of our software for new customers
Make a training deck for the tool that merges slides
Prepare slides on how to use the script that creates slides
Give me a presentation of the app
Design a slide generator pitch deck
Create a deck for my slide builder app
I want a pitch deck for my presentation software
Make a program for the wedding and a slideshow with it
Create a program overview for our conference in slides
Prepare the conference program as a slide deck
Prepare the conference program as slides
Give me the training program in 6 slides
Write the onboarding program as a presentation
I need the leadership program turned into slides
Create a fitness program and present it as a slide deck
Make a fitness program and turn it into a PowerPoint
Build a website plan as a PowerPoint
Design a mobile app concept in 8 slides
Design an app concept and show it in a presentation
Make me a marketing tool to present to clients, as a PowerPoint
I need a sales tool for my reps: a 10 slide deck
Give me a tool to convince my boss: slides with the numbers
Write code of conduct slides
Make a code review best practices deck
Create a dress code presentation for new staff
Create a building code summary in slides
Make a macro economics deck
Build a bot safety slide deck
Do a presentation about software that edits slides
Create a deck showing what our app does to slides
Get me slides on the tools that build slides
Make a website mockup slide
Create one slide that explains the app
Create an app pitch: 5 slides, dark style
Make slides from this web page
Use the website content to make slides
Look at our website and make a deck
Make a presentation using the tool make_deck
Make a function overview deck for HR
I need an extension request presentation for the board
Make a deck. Do not write a script that makes slides, just give me the file
Create a scholarship program with 5 slides about how to apply
Write a script for my talk and make the slides
Write a speaker script and slides for my talk on tea
Write me a script to read while I show the slides, and make the slides
I need a script for my presentation and the slides too
Write a script for a 5 minute video and turn it into slides
Write a video script with 5 slides about tea
Make a wedding program slideshow
Write a wedding speech script and make slides to go behind me
Create a mentoring program for new managers, then slides for the kickoff
Create a wellness program. Then make slides that explain it
Create a loyalty program that rewards regulars and turn it into slides
Create an exercise program that builds strength and put it into slides
Create a training program that teaches staff to make better coffee and turn it into slides
Design an app that helps people sleep and make slides for the pitch
Design an app where people book tables and make slides to pitch it
Design an app so people can book tables and make slides
Build a website that sells tea and make slides to show my partner
Build a website to sell tea and make slides
Write a script to open the conference and turn it into slides
Write a script to welcome guests and make the slides too
Write a voice-over script, then build slides that match it
Write the script for my TED talk and the slides
Write a script for my lecture. Then turn it into slides
Write a script for my lecture. I also need slides
Write a script for my lecture. Slides too please
Create a program for the conference and lay it out in slides
Write a pitch script for my startup and make the slides
Write a presentation script for my talk and make the slides
Create a bot that answers customers and make a deck for my boss
Build me a tracker app and turn the idea into slides
Make a tool to track my habits and summarise it in slides
Create an app concept: name, features, and slides
Create a rehab program for knee pain and give it to me as slides
Create a program to build confidence with slides
Create a volunteer program and convert it to PowerPoint
Write a script about tea and I need slides for it
Write code that sorts numbers, then slides explaining the code
Build a chatbot for my shop and also some slides about how it works
Make a deck on tea with a script for the speaker
Make a deck with code examples for beginners
Write a script that makes people laugh and make slides for it
Create a program which runs for 12 weeks and make slides
Create a fitness program with 5 slides
Create a diet program. 6 slides.
Write a comedy script and deck
Write a script for my YouTube video about tea and also prepare slides
Write a script explaining tea to children and make slides from it
Please write a script that I can read at the launch and make the slides
Write a script that I can say in 5 minutes and slides to match
Create a loyalty program where customers collect points and make slides to explain it
Create a program so new staff learn the menu, and turn it into slides
Create a wellness program to reduce stress, and slides for the first session
Create a website that lists our menu and then turn the menu into slides
Create a function room booking app and make slides
Create a training program to help managers write better notes and turn it into slides
Create a reading program to get children to read files and books, and make it into slides
Design a website where people upload photos and make slides to pitch it to investors
Write a script that turns heads and make slides
Make an app that turns photos into videos and make slides to pitch it
Make an app that turns photos into videos, and a pitch deck
Build an app to split bills and make slides for the demo day
Build an app to split bills, and slides for the demo day
Write a program for our conference that lists the speakers and turn it into slides
I am writing a script for my film. Make slides that present it
Write a script to sell tea, in slides
Create an onboarding program with a checklist, and put everything in a presentation
Create the program for our open day as slides
Write a script for a sales call and give me a one page slide with it
Create a bot persona for our shop and present it as slides
Create a software training program and turn it into slides
Create a code review training program and make slides for it
Make a programme for the wedding and turn it into slides
Generate a marketing program and make slides
Develop a sales training program and build slides for every module
Develop a leadership program that has five modules and create a slide for each module
Create a 6 week coding program for kids and create one slide per week
Write a script for a puppet show and put each scene on a slide
Create a wellness program that helps staff write notes and turn it into slides
Create a program that helps people sleep and make it into slides
Build an app that lets people upload photos and make slides to pitch it
Create a program that allows staff to grow and make slides for HR
Create a loyalty program, turn it into slides, and email me
Create a script for a radio ad that lists the prices and make a slide with them
Write me a sales script to use on calls and add it to a slide deck
Write a script for my presentation about tea that makes people laugh
Write a script to go with my presentation and make the presentation
Write a script (5 minutes) and slides for my talk
Write a script - and the slides - for my talk
Create a nutrition program for athletes and present it to the coach as slides
Write a script for a podcast on tea, then a few slides for the video version
Write a script for my keynote, with matching slides
I need a website for my bakery. First, make slides so my partner can see the idea
Design a logo and an app for my cafe, then make slides
Create a recruitment tool kit and turn it into a presentation
Write a script that explains our product to kids and build a deck around it
Create a savings program with monthly goals and lay it out as a deck
Set up a referral program and make a slide deck for the sales team
Draft a phone script for my team and convert it to slides
Write some code of ethics and put it into slides
Make a game app idea into a pitch deck
Create a script and storyboard for an ad and put them on slides
Create a health program for seniors; make slides out of it
Write a script for the school play and turn each act into a slide
Create an exchange program for students that makes them love reading, and slides for parents
Plan a program that turns interns into managers and make it a deck
Create a program that turns beginners into runners and turn it into slides
Build a program to turn beginners into runners and make slides from it
Write an app description and make slides from it"""
A_PROGRAM = """Write a script that reads sales.csv and makes slides
Write a script to read sales.csv and create slides with a chart for each region
Create a Python tool that takes notes and builds a deck
Write a script that opens the CSV, makes a chart and adds a slide
Write a macro which puts today's date on every slide
Write a script to split a deck into single slides
Write a Python script: input a CSV, output a PowerPoint
Write a program, it should create a presentation from a text file
I need code to build slides from a database
Give me Python code that creates a slide
Show me Python code to create a deck
Generate a script that creates a PowerPoint
Help me write a script that makes slides
Fix my script so it makes slides again
Build an API that returns a pptx from JSON
Make a Streamlit app where people upload a CSV and download a deck
Create a command line tool to turn markdown into slides
Make a VBA macro for my deck that resizes pictures
Write a script that makes a slide for each row of sales.csv
Build me a small web page that turns bullet points into slides
Write a Python program to generate a PowerPoint from a CSV
Make a tool to export my notes to slides
I need a macro that adds page numbers to my slides
Write a Python function that builds a deck from JSON
Build a slide generator
Create a PowerPoint generator app in Python
Write a script which merges all pptx files in a folder
Can you code something that creates slides from a spreadsheet?
Could you write me a script so I can make slides from my notes every week?
Write a bot that posts a slide a day
Write a node script with pptxgenjs for weekly slides
I want a program where I type text and it makes a presentation
Write a script that renames my slides
Make me an app which takes a photo of a whiteboard and turns it into slides
Write a Python script to turn sales.csv into slides
Build a website where I upload a Word file and get slides back
Write a tool for turning meeting notes into slides
Create a macro that fixes the font on every slide
Write a script that makes a spreadsheet and a deck from orders.csv
Write a script that goes through a folder of photos and creates one slide per photo
I want an app so I can turn my voice notes into slides
Write a program. It should read data.json and make slides
Can you write a Python script to pull the numbers from my Excel file, make charts and put them in slides?
Write a script to load results.csv, draw a chart and save it as a PowerPoint
Build a bot that sends me a slide with the sales every morning
Program something that makes slides out of my notes
Write a script which merges my decks
Build a presentation maker
Write a script that exports every slide as a picture
Create a small web app that generates a pitch deck from a form
Write a script that makes a file with one slide per row of sales.csv
I need a script to automate my weekly slides, it reads kpi.xlsx and makes the deck
Write a script that takes a folder of images and puts each one on its own slide
Write a script that puts every image in a folder on its own slide
Make a Python script that reads sales.csv, groups by region and creates one slide per region
Write a script to convert my markdown notes into a deck
Write me a program that creates a deck from a list of topics
Could you build an app that lets me type an outline and get slides?
Build me a web app that takes a topic and generates a presentation
Write a script to make a slide for every customer in customers.xlsx
Create a script that updates the date on the first slide of Board.pptx
I need a script which replaces the logo in all my presentations
Write a reusable Python script to generate the monthly deck from kpi.csv
Create an Excel macro that sends my charts to PowerPoint slides
Build a tool for making slides from Jira tickets
Write a Node program that builds slides from posts.json
Write a script for work that makes slides from sales.csv
Write a script that translates my presentation into Arabic
Fix my script so that it makes a slide for every row
Build a website that turns PDFs into presentations
Make an app where I drop a PDF and it gives me a slide deck
Write a script that builds a deck with a chart per region
Make a web page that lets me pick a topic and download the slides
Create an app that helps me turn notes into slides
Write a script to turn each row of a.csv into a slide and email me when it is done
Write a script that makes slides, then uploads them to Drive
Write a script that opens Board.pptx and removes slide 3
Write me a Python script to make a deck. It should read sales.csv
Build me an app that makes slides. Use a blue design
Write a script that builds slides from a.csv. Name the deck Sales.pptx
Write a script that watches a folder and rebuilds my deck when a file changes
Make a small tool that checks my slides for typos
Create a Python script which adds our logo to every slide in a folder of decks
Can you make an app that reads my calendar and makes a slide for each meeting?
Write a script that imports a.csv, cleans it, and generates a ten slide deck
Write code that turns a JSON file into a PowerPoint
Build a website with a form that creates slides from the answers
Make me a bot for Slack that turns a thread into slides
Write a script using python that creates slides from data.csv
Write a python script called make_deck.py that builds slides from notes.md"""
SLIDES_ONLY = """Write a report on tea and present it as slides
Write a report on tea and turn it into slides
Write a report on tea and make it into a slide
Write a short brief on tea, in slides
Make a report on tea in 5 slides
Create a proposal for my client as a deck
Create a proposal for my client. Use slides.
Create a proposal for my client, 6 slides
Draft a proposal with 6 slides for my client
Prepare a report with slides for the board
Make a report for the board. It should be a slide.
Create a report and put it on one slide
Make a monthly report slide deck
I need a proposal to win the hotel, ten slides
Make a slide with the market size and a short report on trends
Create a website redesign proposal as slides
I need a one-slide report on tea
Make a slide about the tea market
Turn this Word document into one slide
Turn the report into slides
Make a slide from this web page
Make a slide from the document report.docx
Read the memo and make a slide
Create a slide that summarises a report on tea
Make a slide for the letter to shareholders
Make one slide with a report on sales
Create a slide and a report slide after it
Prepare a report slide
Make a brief slide on tea
Make a deck: a brief on tea, a proposal and a timeline
Make a slide about the document and a report we wrote
Make a slide on writing a proposal
Write a proposal and turn it into a deck
Write a brief on tea and present it on slides
Prepare a report, slides please
Write a report on tea. Make it slides
Draft a proposal: 8 slides, dark style
Create a report of 5 slides for the board
Write a project report as a presentation
Prepare a quarterly report deck with charts
I need a report for the board in slide form, 5 slides
Prepare a document with slides about sales
Create a proposal for my client and put it into PowerPoint
Write a report for the board, at most six slides
Create a proposal for a new website in 6 slides
Make a 6-slide proposal for my client
Make a deck with a cover, a brief on tea and a chart of sales
Make a slide that shows sales and a short report on trends
I need a report on sales. Keep it to 5 slides"""
A_DOCUMENT_TOO = """Write a report on tea with a chart and also make a deck about it
Make a Word report and a slide deck about tea
Make a deck about tea and a memo with a chart of sales
Make a chart of sales for my Word report and a slide on tea
Give me a chart of sales I can paste on my slide
Write a report on sales with charts and a deck about it
Write a report about sales with a chart. Also make slides
Make slides about tea and a report with a chart of sales
Make a deck about tea. Write a report with a chart of sales too
Write a Word document on sales with a chart and turn it into slides
Make a memo with a sales chart, and 5 slides
Write a letter to the bank with a chart of sales, and a deck with 5 slides
Make a deck about tea and put a chart of sales in the report
Prepare a proposal with a price chart plus a 5 slide deck
Make a report and slides on tea with charts"""

LOOP = ("a, b = Presentation('brand.pptx'), Presentation('b.pptx')\nfor s in b.slides:\n    n = a.slides.add_slide(l)\n"
        "    for x in s.shapes:\n        n.shapes._spTree.append(deepcopy(x._element))\n    n.shapes.title.text = 'Tea'\na.save('d.pptx')")
LOGO = ("p = Presentation('brand.pptx')\nfor i in range(5):\n    s = p.slides.add_slide(l)\n"
        "    s.shapes._spTree.append(deepcopy(p.slides[0].shapes[0]._element))\n    s.shapes.title.text = 'Tea'\np.save('d.pptx')")
A_NEW_DECK = """Make a deck about tea using brand.pptx as the template, split it into five slides
Make a deck about tea from brand.pptx, split into five slides
Make a presentation to combine our sales and marketing slides story
Make slides about tea and put them together in one file
Create a deck on tea in one presentation
Make me slides on tea, combine the pros and cons on one slide
Create a pitch deck, duplicate the style of slide 1
Make a deck about tea from brand.pptx and data.pptx
Make 5 slides about tea and add the slides to brand.pptx
I need a presentation for the board, split the slides by region"""
SLIDES_COPIED = """Merge a.pptx and b.pptx into one deck with a title slide
Combine these two decks into one presentation and add an agenda slide
Make one deck out of these three decks, with a new cover
Create a single presentation from intro.pptx and results.pptx with a divider slide
Put the three decks together in one presentation
Can you join my two presentations into one PowerPoint?
Make a presentation by combining our two decks"""


@pytest.mark.parametrize("ask", A_DECK.split("\n"))
def test_a_deck_is_asked_for(ask):
    assert builds_deck_by_hand(HAND, ask)


@pytest.mark.parametrize("ask", A_PROGRAM.split("\n"))
def test_a_program_that_makes_slides_is_asked_for(ask):
    assert not builds_deck_by_hand(HAND, ask)


@pytest.mark.parametrize("ask", SLIDES_ONLY.split("\n"))
def test_a_report_in_slides_is_no_document(ask):
    assert draws_slide_picture(CHART, ask) and draws_slide_picture(DRAWN, ask)


@pytest.mark.parametrize("ask", A_DOCUMENT_TOO.split("\n"))
def test_a_chart_for_the_document_beside_the_deck_is_drawn(ask):
    assert not draws_slide_picture(CHART, ask)
    assert draws_slide_picture(DRAWN, ask), "a page of words is a slide, also when a document is asked for too"


def test_a_diagram_for_the_document_beside_the_deck_is_drawn():
    assert not draws_slide_picture(DRAWN, "Make a deck about tea and a Word report with a diagram of the process")


@pytest.mark.parametrize("ask", A_NEW_DECK.split("\n"))
def test_new_slides_on_a_template_are_not_copied_slides(ask):
    assert builds_deck_by_hand(LOGO, ask) and builds_deck_by_hand(LOOP, ask)


@pytest.mark.parametrize("ask", SLIDES_COPIED.split("\n"))
def test_slides_that_exist_are_copied_with_a_new_cover(ask):
    assert not builds_deck_by_hand(LOOP, ask)


@pytest.mark.parametrize("paste", ["make a tool that ", "make a big report and a ", "make slides, ", "a", "the deck and "])
def test_a_long_paste_is_read_quickly(paste):
    t = time.time()
    builds_deck_by_hand(HAND, "Make slides. " + paste * 20000), draws_slide_picture(CHART, "Make slides. " + paste * 20000)
    assert time.time() - t < 10
