"""Sara's 40 chats: what she asked, the steps meshpool took and what it answered. home.py saves them the way the app does.

A turn is T(what she wrote, steps, reply). Steps, one per line: "read X" and "make X" (a file in the project folder),
"web Q", "mail Q" and "drive Q" (the two connected apps), "fetch URL", "run COMMAND => OUTPUT", "fail COMMAND => OUTPUT".
Names and numbers come from facts.py and the files."""
from dataclasses import dataclass, field


@dataclass
class T:
    ask: str
    steps: str = ""
    reply: str = ""
    secs: int = 40
    cost: float = .02
    check: str = ""          # the line of the checks under the reply; "all" is the usual one
    chips: tuple = ()        # next steps offered under the reply
    error: str = ""          # the turn ended with this error


@dataclass
class Chat:
    title: str
    look: str                # the project (facts.PROJECTS), or "" for none
    at: str                  # when the last reply came, month-day hour:minute
    turns: list
    kind: str = "cowork"
    meta: dict = field(default_factory=dict)


BOARD_TABLE = """| | 2027 | 2028 | 2029 | Three years |
|---|---:|---:|---:|---:|
| Neighbourhood shops | 4 | 6 | 7 | 17 |
| Supermarkets | 2 | 3 | 4 | 9 |
| Stores at year end | 48 | 57 | 68 | |
| Investment, SAR million | 53.8 | 80.7 | 101.4 | **235.9** |
| Group sales, SAR million | 1,383 | 1,624 | 1,976 | |"""

CHATS = [
    # ------------------------------------------------------------------------------------------ today, 23 December
    Chat("Board pack for 14 January", "najd", "12-23 09:40", [
        T("Put the board paper, the deck, the workbook and the Arabic summary into one zip I can send to Noura. Check first that they all say the same numbers.",
          "read Board paper on store openings.docx\nread Growth plan for the board.pptx\nread Store economics model.xlsx\nread ملخص خطة النمو.docx\nmake Board pack for 14 January.zip",
          "The pack is ready: **Board pack for 14 January.zip**, four files.\n\nI compared the main numbers in all four before I packed them, and they agree:\n\n- 26 new stores, from 42 today to 68 at the end of 2029\n- SAR 235.9 million of investment\n- Group sales of SAR 1,976 million in 2029\n- About 4.5 years for a store to pay back\n\nOne thing to know: the Arabic summary rounds the investment to 236 million.", 71, .061, "all",
          ("Write the email to Noura", "Add the questions from the chair"))], meta={"unread": True}),
    Chat("Growth plan for the board", "najd", "12-23 09:18", [
        T("Make a deck for the Najd board from the board paper and the model. Seven slides at most, one message per slide, their green.",
          "read Board paper on store openings.docx\nread Store economics model.xlsx\nmake Growth plan for the board.pptx",
          "Here is the deck, seven slides. It opens with the decision you want from the board and ends with what happens in January.\n\n1. Growth plan for the board\n2. We can open 26 stores and stay well inside the bank limits\n3. Sales grow by half to SAR 1.98 billion\n4. Both kinds of store pay back in under five years\n5. North and East Riyadh come first\n6. When we stop and look again\n7. Today we ask you to release the first year only", 214, .184, "all"),
        T("Slide 4 is too full. Keep the chart and move the table to the notes.",
          "read Growth plan for the board.pptx\nmake Growth plan for the board.pptx",
          "Slide 4 now has the chart and one line under it. The table is in the speaker notes, with the same figures.", 48, .037, "all",
          ("Write speaker notes for every slide", "Make a two page handout"))], meta={"pinned": True}),
    Chat("Train times to Eastmouth", "", "12-23 08:31", [
        T("What is the best train to be at Eastmouth port by 10 on 8 January? From London.",
          "web London to Eastmouth trains Friday 8 January 2027 arrive before 10:00",
          "Take the **07:12 from London**. It reaches Eastmouth at 09:21, and the port gate is ten minutes away by taxi.\n\n| Leaves | Arrives | Changes |\n|---|---|---|\n| 06:42 | 08:55 | none |\n| **07:12** | **09:21** | none |\n| 07:40 | 10:06 | one |\n\nThe steering group starts at 10:00, so the 07:40 is too late. Check again the evening before: 8 January is a Friday and track work is often announced late.", 19, .006)]),
    Chat("Reply to Khalid about Al Narjis", "", "12-23 08:12", [
        T("خالد يسأل متى نحتاج توقيع عقد النرجس. اكتب له رداً قصيراً ومهذباً.",
          "mail خالد الدوسري النرجس",
          "هذا رد مقترح:\n\n> أهلاً خالد،\n>\n> شكراً على المتابعة. ينتظر المالك ردنا حتى **31 يناير**، ويجتمع مجلس الإدارة في 14 يناير. نقترح أن نوقّع في الأسبوع الذي يليه، بشرط حذف البند الذي يسمح بتأجير المحل المجاور لمتجر أغذية آخر.\n>\n> هل يناسبك اتصال قصير يوم الأحد؟\n>\n> سارة\n\nلم أرسله. إذا وافقت عليه أحفظه مسودة في Outlook.", 14, .005, "", ("احفظه مسودة في Outlook",))]),

    # ------------------------------------------------------------------------------------------ 22 December
    Chat("Steering group update", "harbour", "12-22 18:31", [
        T("Three slides for the Harbourline steering group on 8 January. What we found, what is agreed, what we need from them.",
          "read Savings tracker.xlsx\nread Cost review interim report.pdf\nmake Steering group update.pptx",
          "The update is three slides: a cover, what we found, and three decisions.\n\n- **£12.48 million found**, £0.48 million above the target\n- **£6.54 million** of it is signed off or agreed\n- **Three decisions for 8 January**, one line each", 142, .118, "all"),
        T("Good. Zip it with the report and the tracker for Gillian.", "make Steering group papers.zip",
          "Done: **Steering group papers.zip** holds the slides, the interim report and the tracker.", 9, .004)], meta={"unread": True}),
    Chat("Savings dashboard", "harbour", "12-22 17:30", [
        T("Turn the savings tracker into a page I can open in a browser and filter by terminal and status.",
          "read Savings tracker.xlsx\nmake Savings dashboard.html",
          "**Savings dashboard.html** works on its own, with no internet. You can filter by terminal, status and kind of spend, and the total follows what you pick.\n\nIt shows all 22 actions and £12.48 million. When the tracker changes, ask me to refresh it.", 126, .092, "all")]),
    Chat("Savings tracker", "harbour", "12-22 17:12", [
        T("Build a tracker for the Harbourline savings. One row per action with owner, terminal, amount, status and due date, and a summary by status and by kind of spend.",
          "read Supplier spend by category.csv\nread Interview notes.docx\nmake Savings tracker.xlsx",
          "The tracker has two sheets: **Savings**, one row per action, and **Summary**, by status and by kind of spend. It starts with 22 actions worth £12.48 million a year against the £12.0 million target.\n\n| Status | Actions | A year |\n|---|---:|---:|\n| Signed off | 7 | £3.34 million |\n| Agreed | 5 | £3.20 million |\n| In progress | 7 | £4.45 million |\n| At risk | 3 | £1.49 million |\n\nThe totals are formulas, so they follow when you change a row.", 168, .131, "all"),
        T("The office at Saltreach is signed off now, and so is the cleaning contract. Night patrols: at risk.",
          "make Savings tracker.xlsx",
          "Updated three rows. Signed off is now £3.34 million and at risk is £1.49 million. The total has not changed.", 31, .017),
        T("Which of the at risk ones would you worry about most?", "read Savings tracker.xlsx\nread Interview notes.docx",
          "**The dredging survey at Saltreach, £0.94 million.** It is the largest of the three, and it is the only one where the client's own director doubts it.\n\n- Rob Tennant told you the channel silted up twice in 2023. If it does so again, there is no saving that year.\n- The £12.0 million target still holds without it only if nothing else slips: £12.48 million less £0.94 million is **£11.54 million**.\n\nThe pilot boat (£0.28 million) waits for one answer from the harbour authority. Night patrols (£0.27 million) is a question of insurance.\n\nI would ask Rob for the 2023 survey data before 8 January.", 26, .014, "",
          ("Draft the email to Rob", "Show the total without the three"))], meta={"pinned": True}),
    Chat("Proposal for Westgate Hospitals", "bids", "12-22 16:10", [
        T("We are bidding for the outpatient work at Westgate Hospitals. Make the proposal deck: their problem in their words, our plan in three phases, the team, the fee. Look at what we did for other hospitals.",
          "read Our work with hospitals.pdf\nread Team CVs.docx\nread Clarification questions.md\nweb Westgate Hospitals outpatient waiting times\nmake Proposal for Westgate Hospitals.pptx",
          "The proposal is ready. It leads with what a patient waits today, 23.1 weeks for the eye clinic, and what it would be after 16 weeks of work: 13.\n\n**The plan**\n\n1. *Find out*, four weeks from 1 March\n2. *Design*, five weeks from 29 March\n3. *Try it*, seven weeks from 3 May\n\n**The fee** is £289,805 with the 10% discount and expenses, for 233 days.\n\nPlease check two things: I named Ellen as the partner on the bid, and the reference from Gulf Care Group is not confirmed yet.", 296, .271, "all"),
        T("Ellen is right. Make the PDF, zip everything as sent, and put the decision dates in a calendar file.",
          "make Proposal for Westgate Hospitals.pdf\nmake Westgate bid as sent.zip\nmake Westgate decision dates.ics",
          "All three are saved:\n\n- **Proposal for Westgate Hospitals.pdf**, for sending\n- **Westgate bid as sent.zip**, your record of what went out today\n- **Westgate decision dates.ics**, with the interview week and the answer on 29 January", 54, .029, "all")]),
    Chat("Cover letter to Westgate", "bids", "12-22 14:05", [
        T("One page cover letter for the Westgate bid, from Ellen. Warm, not salesy.",
          "read Proposal for Westgate Hospitals.pptx\nmake Cover letter to Westgate Hospitals.docx",
          "The letter is one page. It starts with the eye clinic and not with us, says what we would do in the first four weeks, and ends with Ellen's direct number.\n\nI left the date as 22 December.", 61, .033, "all", ("Make it shorter", "Make a PDF"))]),
    Chat("ملخص خطة النمو", "najd", "12-22 13:25", [
        T("أحتاج ملخصاً بالعربية لخطة النمو في صفحتين لأعضاء المجلس. الأرقام نفسها الموجودة في الورقة.",
          "read Board paper on store openings.docx\nread Store economics model.xlsx\nmake ملخص خطة النمو.docx",
          "الملخص جاهز في صفحتين، والأرقام مأخوذة من ورقة المجلس كما هي:\n\n- افتتاح **26 فرعاً** بين 2027 و2029، ليصبح العدد 68 فرعاً\n- استثمار **235.9 مليون ريال** على ثلاث سنوات\n- مبيعات المجموعة تصل إلى **1,976 مليون ريال** في 2029\n- يسترد الفرع تكلفته في نحو أربع سنوات ونصف\n\nاستخدمت كلمة «فرع» بدل «متجر» في كل النص. هل هذا ما تستخدمه الشركة؟", 118, .083, "all"),
        T("نعم، فرع هي الكلمة الصحيحة. شكراً.", "", "ممتاز، سأستخدم «فرع» في كل ملفات نجد بالعربية.", 5, .002)]),
    Chat("Westgate fee estimate", "bids", "12-22 11:32", [
        T("Work out the fee for Westgate: Ellen 20 days, me 68, Priya 80, Daniel 65, over the three phases. 10% off and £9,500 for expenses.",
          "make Fee estimate.xlsx",
          "The fee comes to **£289,805**, without VAT.\n\n| Phase | Days | Fee before discount |\n|---|---:|---:|\n| Find out | 64 | £85,100 |\n| Design | 73 | £97,700 |\n| Try it | 96 | £128,650 |\n| **All** | **233** | **£311,450** |\n\nThe 10% discount takes off £31,145, and expenses add £9,500.", 58, .036, "all"),
        T("Make a small page where I can change the days and see the fee. For the call with Ellen.",
          "read Fee estimate.xlsx\nmake Fee calculator.html",
          "Open **Fee calculator.html** in your browser. Change the days, the rates or the discount and the fee changes at once. It starts from the numbers in the workbook.", 83, .055, "all")]),
    Chat("جدول افتتاح الفروع", "najd", "12-22 11:15", [
        T("حوّل قائمة المواقع إلى جدول عربي مرتب حسب تاريخ الافتتاح، مع المساحة والإيجار.",
          "read Site shortlist.csv\nmake جدول افتتاح الفروع.xlsx",
          "الجدول فيه 14 موقعاً مرتبة حسب تاريخ الافتتاح، من النرجس في مارس 2027 إلى الصحافة في 2029. اتجاه الورقة من اليمين إلى اليسار، والإيجار بالريال للمتر المربع.", 64, .038, "all")]),
    Chat("Questions people ask about the move", "move", "12-22 10:08", [
        T("People keep asking me the same things about Aldgate. Write a short page of questions and answers from the memo and the plan.",
          "read Office move memo.docx\nread Floor plan options.pdf\nmake Questions and answers.md",
          "The page answers the questions people ask most, in one or two lines each: the lift, bikes, desks, chairs, the quiet room and where to work each day.\n\nTwo have no answer yet, and the page says so: whether we keep the Farringdon phone number, and who waters the plants that weekend.", 44, .021)]),
    Chat("Store openings dashboard", "najd", "12-22 09:30", [
        T("Can you make a page that shows the store openings on a timeline, by area, with the money per year? For the call with Noura.",
          "read Store economics model.xlsx\nread Site shortlist.csv\nmake Store openings dashboard.html",
          "**Store openings dashboard.html** shows the 26 stores by year and area, the investment for each year and the 14 sites on the list. Click a year to see only that year.", 139, .101, "all")]),

    # ------------------------------------------------------------------------------------------ 21 December
    Chat("Monday client news", "", "12-21 08:03", [
        T("Search for news from the last week about Najd Grocers, Harbourline and Westgate Hospitals. Give me the three things worth knowing for each, with links. Skip anything older.",
          "web Najd Grocers Riyadh supermarket news December 2026\nweb Harbourline ports news December 2026\nweb Westgate Hospitals news December 2026",
          "**Najd Grocers**\n\n- A rival, Tamwin Mart, opened its ninth store in north Riyadh on Thursday.\n- The city published new parking rules for shops over 1,500 square metres. They touch three of your supermarkets.\n\n**Harbourline**\n\n- The harbour authority meets on 12 January. Pilot boats are on the agenda.\n\n**Westgate Hospitals**\n\n- The new operations director, Helen Arden, starts on 4 January. She ran the outpatient work at Oakhurst.\n\nNothing else new this week.", 66, .031)], meta={"task": "news", "unread": True}),
    Chat("Welcome booklet for Aldgate", "move", "12-21 17:05", [
        T("Welcome sheet for the new office. Friendly. Where things are, the first day, who to ask.",
          "read Office move memo.docx\nread Questions and answers.md\nmake Welcome to Aldgate.pdf",
          "**Welcome to Aldgate.pdf** has a small map of the third floor, how to get in, and where coffee and lunch are.", 97, .068, "all")]),
    Chat("Board paper on store openings", "najd", "12-21 16:50", [
        T("I need a board paper for Najd Grocers on opening new stores from 2027 to 2029. Two to three pages. The board meets on 14 January and has to approve the money for the first year. Use the model and the site list.",
          "read Store economics model.xlsx\nread Site shortlist.csv\nread Lease terms side by side.docx\nmake Board paper on store openings.docx",
          "The paper is ready. It asks the board for one decision, SAR 53.8 million for the six stores of 2027, and shows the full plan behind it.\n\n" + BOARD_TABLE + "\n\n**What I assumed**\n\n- A store opens in the middle of its year on average\n- Sales per square metre are the average of the 12 newest stores\n- No change in rent after signing\n\nPlease read the paragraph on Al Narjis with care: it says the landlord waits until 31 January.", 247, .206, "all"),
        T("Noura thinks the board will ask what happens if building costs go up 10%. Add that.",
          "read Store economics model.xlsx\nmake Board paper on store openings.docx",
          "Added under *What could go wrong*: with 10% higher building costs the plan needs **SAR 259.5 million** in place of 235.9, and a neighbourhood shop pays back in about 4.8 years in place of 4.5.", 52, .041, "all"),
        T("Better. The first paragraph is too long. Lead with the decision.",
          "make Board paper on store openings.docx",
          "The paper now opens with:\n\n> We ask the board to approve SAR 53.8 million to open six stores in 2027. They are the first of 26 stores that take Najd Grocers from 42 to 68 by the end of 2029.\n\nThe background moved to the second paragraph and lost two sentences.", 39, .027, "all"),
        T("Perfect. PDF too please.", "make Board paper on store openings.pdf",
          "Saved **Board paper on store openings.pdf** next to the Word file. Two pages, the same text.", 12, .004, "all",
          ("Make the deck for the meeting", "Write it in Arabic"))]),
    Chat("Store economics model", "najd", "12-21 14:10", [
        T("Build a model for new Najd stores: two formats, openings per year, investment, sales and payback. I want to change the inputs myself.",
          "read Site shortlist.csv\nread Competitor price check.xlsx\nmake Store economics model.xlsx",
          "The workbook has three sheets: **Plan** with the three years, **Inputs** with every number you may want to change, and **Per store** with the payback of each format.\n\nWith today's inputs:\n\n| | Neighbourhood shop | Supermarket |\n|---|---:|---:|\n| Investment | SAR 6.2 million | SAR 14.5 million |\n| Full year sales | SAR 21.6 million | SAR 57.6 million |\n| Pays back in | 4.5 years | 4.4 years |\n| Return | 20.3% | 20.4% |", 231, .197, "all"),
        T("How is the return worked out? I need to explain it to Noura.", "",
          "It is the yearly rate at which the money coming back is worth exactly what you put in. For a neighbourhood shop:\n\n$$-6.2 + \\sum_{t=1}^{10} \\frac{\\text{profit}_t}{(1+r)^t} = 0$$\n\nHere \\(\\text{profit}_t\\) is small in the first two years, about SAR 0.1 million and SAR 1.0 million, and SAR 2.05 million a year after that. The \\(r\\) that makes the sum zero is **20.3%**.\n\nA simple way to say it to Noura:\n\n> Money in these stores earns about 20% a year. The bank facility costs less than half of that.\n\nOne caution: the figure leans on year three and later. If a store takes a year longer to reach full sales, the return falls to about 16%.", 21, .009),
        T("Can I get it in Excel without the workbook, as one formula?", "",
          "Yes. Put the investment as a negative number in A1 and the ten years of profit in A2 to A11, then:\n\n```excel\n=IRR(A1:A11)\n```\n\nIf Noura wants to see the value today at a 10% rate as well:\n\n```excel\n=NPV(10%, A2:A11) + A1\n```\n\nNote that `NPV` starts counting at the end of year one, so the investment in A1 is added outside it.", 11, .005)]),
    Chat("Team CVs", "bids", "12-21 13:50", [
        T("Short CVs for the Westgate team, half a page each, same layout. Our old ones are in Drive.",
          "drive CV Ellen Brandt Priya Nair Daniel Okafor\nmake Team CVs.docx",
          "Four CVs, half a page each: Ellen, you, Priya and Daniel. Each starts with the hospital work.\n\nDaniel's old CV has no hospital project, so his starts with the bus routes in Brackwell.", 88, .062, "all")]),
    Chat("Move budget", "move", "12-21 12:33", [
        T("Set up a budget for the office move. Total is £186,400. Track what is ordered against each line.",
          "read Removals quotes.xlsx\nmail quote Brightwell Fold & Field Northlight\nmake Move budget.xlsx",
          "The budget has 13 lines in six groups and comes to **£186,400**. So far **£118,320** is ordered.\n\nOne line is over: the meeting rooms, £38,200 against £36,800, because the glass doors cost more. The contingency of £17,500 is untouched.", 104, .077, "all"),
        T("Who do I still need to chase?", "read Move budget.xlsx",
          "Three things have no order yet and a date coming up:\n\n1. **Brightwell**, the kitchen quote, due 8 January\n2. **The landlord at Farringdon**, the survey on 14 January. It decides the £22,000 line.\n3. **Pellam**, crates, to order in February", 13, .006)]),
    Chat("Letter to suppliers", "harbour", "12-21 10:26", [
        T("Letter from Gillian to all Harbourline suppliers: we are reviewing contracts, please send your terms by 22 January. Firm but friendly.",
          "make Letter to suppliers.docx",
          "The letter is one page with the date, the four things we need from each supplier and Anita Shaw as the contact. The supplier's name is a merge field, so you can print all of them from Word.", 47, .026, "all")]),
    Chat("Answers to Westgate's questions", "bids", "12-21 09:36", [
        T("Westgate sent four questions about our bid. Our answers are due today. Draft them from the proposal, short.",
          "mail Westgate clarification questions\nmake Clarification questions.md",
          "Four answers, saved in **Clarification questions.md**. The one to read twice is patient data: it says we never receive names or addresses. Please have the lawyer confirm that before you send it.", 38, .018)]),

    # ------------------------------------------------------------------------------------------ last week
    Chat("Weekly savings summary, 18 December", "harbour", "12-18 16:03", [
        T("Read the savings tracker and write a one page summary: where we are against 12 million, what changed this week, what needs attention.",
          "read Savings tracker.xlsx\nmake Weekly savings summary 18 December.md",
          "We are at **£12.48 million**, £0.48 million above target. £6.54 million is signed off or agreed.\n\nThis week the empty office at Saltreach and the cleaning contract were signed off. Cameras in place of night patrols moved to at risk.\n\nThe Calder crane offer ends on 26 February and needs a decision on 8 January.", 41, .019)], meta={"task": "savings"}),
    Chat("Questions from the chair", "najd", "12-18 15:40", [
        T("The chair rang me with five questions for the board meeting. My notes are attached. Draft short answers we can stand behind.",
          "read Store economics model.xlsx\nread Board paper on store openings.docx\nmake Questions from the chair.docx",
          "Five questions with an answer of two or three lines each. Every number comes from the model.\n\nThe hardest one is *What do we give up if we wait a year?* The honest answer is three of the first six sites.", 93, .064, "all")]),
    Chat("Moving day checklist", "move", "12-18 14:20", [
        T("Checklist for the move weekend, 19 to 22 March, by day and by person. One page if you can.",
          "read Office move memo.docx\nmake Moving day checklist.docx",
          "One page, from Friday in Farringdon to Monday in Aldgate, each task with a name and a time. Friday has the most to do. Marcus leads, so his number is at the top.", 58, .035, "all")]),
    Chat("Interim report for Harbourline", "harbour", "12-18 13:05", [
        T("Write the interim report for the Harbourline cost review as a PDF. Cover page, one page summary, then the findings by kind of spend. Use the interviews.",
          "read Interview notes.docx\nread Supplier spend by category.csv\nread Savings tracker.xlsx\nread Crane contract options.docx\nmake Savings by kind of spend.png\nmake Cost review interim report.pdf",
          "The report is ready, with a drawn cover and a one page summary.\n\n**What it says**\n\n- Harbourline spends £148.6 million a year with suppliers. We found savings of £12.48 million.\n- Maintenance is the largest, £3.19 million, and most of it is one crane contract.\n- Labour is the fastest: two agencies in place of seven can start on 29 January.\n\n**What I am less sure about**\n\n- The dredging saving rests on one survey from 2024\n- Nobody has rebid insurance since 2021, and it is not in the numbers", 318, .294, "all"),
        T("Quote Steve on the spare parts, he said it better than we did.", "read Interview notes.docx\nmake Cost review interim report.pdf",
          "Steve's line is on page two now, beside the maintenance chart:\n\n> Cranes stop because parts are missing, not because they break.", 44, .031, "all")]),
    Chat("Notes from the interviews", "harbour", "12-17 17:35", [
        T("I have eleven sets of interview notes in Drive, very messy. Turn them into one document: what we heard most, then one section per person.",
          "drive Harbourline interview notes\nread Interview list.csv\nmake Interview notes.docx",
          "**Interview notes.docx** starts with the three things people said most:\n\n1. Cranes stop because parts are missing\n2. Shifts start at six, ships do not\n3. Nobody owns the supplier list\n\nAfter that there is one section for each person. I kept their own words where they were clear and left out two remarks about colleagues.", 176, .139, "all")]),
    Chat("Office move memo", "move", "12-16 12:00", [
        T("Memo to everyone about the move to Aldgate: why, when, what they need to do. Not more than two pages.",
          "read Floor plan options.pdf\nread Notice to end our lease.docx\nmake Office move memo.docx\nmake Move weekend.ics",
          "The memo is two pages and starts with the date: the last day in Farringdon is Friday 19 March, the first day in Aldgate is Monday 22 March.\n\nI also made a calendar file for the weekend that people can add with one click.", 81, .052, "all")]),
    Chat("Lease terms side by side", "najd", "12-15 16:30", [
        T("Compare the draft leases for Al Narjis, Al Arid and Qurtubah. What should we push for?",
          "mail lease draft Al Narjis Al Arid Qurtubah\nmake Lease terms side by side.docx",
          "The three leases are in one table with rent, term, rent-free months, increases and ways out.\n\n**Push for**\n\n- Al Narjis: eight rent-free months in place of six\n- Al Arid: the right to put a sign on the main road\n- Qurtubah: a cap of 8% on the first increase\n\n**Do not accept** the clause in the Al Narjis draft that lets the landlord rent the next unit to another food shop.\n\nI am not a lawyer. Please have the clause numbers checked before you quote them.", 112, .084, "all")]),
    Chat("Floor plans for Aldgate", "move", "12-14 17:45", [
        T("We have the third floor at Aldgate, 40 people, four meeting rooms. Draw two or three options so people can choose.",
          "drive Aldgate third floor drawing\nmake Floor plan options.pdf",
          "Two options, and a page that compares them:\n\n| | A: rooms at the edges | B: rooms in the middle |\n|---|---|---|\n| Desks | 40, all near a window | 40, in two long rows |\n| Cost of the rooms | £36,800 | £44,200 |\n| Building work | 5 weeks | 7 weeks |\n\nI would choose **A**. It is quiet in the middle, costs less and is ready two weeks sooner.", 264, .231, "all")]),
    Chat("Crane contract options", "harbour", "12-14 11:48", [
        T("Three offers for the crane maintenance contract came in. Compare them on price, repair time and what happens if we leave early.",
          "mail crane maintenance offer Calder Portway\nmake Crane contract options.docx",
          "**Calder** is not the cheapest, and I would still choose it.\n\nAn hour of a stopped crane costs about £4,200. Portway promise a repair in eight hours, Calder in three. With 22 stops a year, that is £462,000 a year that Portway's lower price does not show.", 99, .071, "all")]),
    Chat("Weekly savings summary, 11 December", "harbour", "12-11 16:04", [
        T("Read the savings tracker and write a one page summary: where we are against 12 million, what changed this week, what needs attention.",
          "read Savings tracker.xlsx\nmake Weekly savings summary 11 December.md",
          "We are at **£11.9 million**, just under target. £5.8 million is signed off or agreed. The power price for 2027 to 2029 was signed on Friday, worth £1.12 million.", 38, .017)], meta={"task": "savings"}),
    Chat("Removals quotes compared", "move", "12-11 10:50", [
        T("Three removal firms sent quotes. Put them side by side and tell me which one.",
          "mail removals quote Aldgate\nmake Removals quotes.xlsx",
          "**Pellam Removals**, £8,950. It is the cheapest once everything is in, finishes on Saturday and can store the crates. Citylift looks cheaper at first but is £9,020 with insurance, finishes on Sunday and was late once.", 63, .043, "all")]),
    Chat("Competitor price check", "najd", "12-10 09:45", [
        T("Lina photographed the shelf prices at Tamwin Mart and Sahl. Compare them with ours for twenty everyday items.",
          "drive Al Yasmin shelf photos\nmake Competitor price check.xlsx",
          "Najd is dearer than the cheapest rival on 14 of 20 items, by about 4% on average over the whole basket. The gap is widest on water, 20%, and nappies, 13%. Najd is cheapest on dates, tomatoes, cucumbers, Arabic coffee and labneh.", 121, .094, "all")]),
    Chat("Supplier spend by category", "harbour", "12-09 17:20", [
        T("Harbourline sent their supplier payments, 41,000 rows. Group them into sensible kinds of spend and give me the totals.",
          "run python3 group_spend.py => 41,208 rows read\\n612 suppliers\\n8 groups\nmake Supplier spend by category.csv",
          "The payments fall into eight kinds of spend, **£148.6 million** in all. Maintenance is the largest at £31.4 million, then dredging at £24.2 million and energy at £22.8 million.\n\nI could not place 37 small suppliers, £0.2 million together. They are under *Professional services* and marked in the file.", 157, .112, "all")]),
    Chat("Monday client news, 14 December", "", "12-14 08:02", [
        T("Search for news from the last week about Najd Grocers, Harbourline and Westgate Hospitals. Give me the three things worth knowing for each, with links. Skip anything older.",
          "web Najd Grocers Riyadh supermarket news December 2026\nweb Harbourline ports news December 2026\nweb Westgate Hospitals news December 2026",
          "**Harbourline** named Rob Tennant to the port safety council. **Westgate Hospitals** published its waiting times for November: the eye clinic is at 23.1 weeks. Nothing new about **Najd Grocers**.", 58, .027)], meta={"task": "news"}),

    # ------------------------------------------------------------------------------------------ one that failed
    Chat("Reference letters for Westgate", "bids", "12-22 15:20", [
        T("Ask our three hospital clients for a reference letter: get their addresses from Outlook, write each one a short personal note, and save the letters in Proposals.",
          "read Client references.csv\nmail hospital client references\nfail save_letters.py => The connection to Outlook was closed.",
          "", 48, .021, error="Outlook stopped answering, so the letters were not finished. Nothing was sent. Connect Outlook again in Settings, then press Try again.")], meta={"unread": True}),

    # ------------------------------------------------------------------------------------------ Code
    Chat("Desk booking page", "move", "12-17 15:02", [
        T("Make the page where people choose their desk in Aldgate. 40 desks on plan A, click one, type your name. Save the choices so I can paste them into our list.",
          "read Seating plan.csv\nmake Choose your desk.html\nrun node check.js \"Choose your desk.html\" => 40 desks\\nchoose, change, clear: ok\\nno errors",
          "**Choose your desk.html** works. I opened it and tried it: choosing a desk, changing it and clearing it all work, and two people cannot take the same desk.\n\n- Choices are kept in the browser\n- *Copy as table* gives a table with desk, name and team\n\n```js\nconst taken = desks.filter(d => d.name);\ncopy([\"Desk\\tName\\tTeam\", ...taken.map(d => `${d.id}\\t${d.name}\\t${d.team}`)].join(\"\\n\"));\n```", 187, .143)], kind="code"),
    Chat("Rename the client files by date", "harbour", "12-07 12:00", [
        T("The files Harbourline sent have names like SCAN_0041.pdf. Rename them to date and supplier, from the text inside. Show me the list before you do it.",
          "run ls Scans | head -5 => SCAN_0041.pdf\\nSCAN_0042.pdf\\nSCAN_0043.pdf\\nSCAN_0044.pdf\\nSCAN_0045.pdf\nrun python3 rename.py --dry-run => 118 files\\n115 with a date and a supplier\\n3 without",
          "115 of the 118 files have a clear date and supplier. This is how they would look:\n\n| Now | New name |\n|---|---|\n| SCAN_0041.pdf | 2026-10-02 Calder Cranes invoice.pdf |\n| SCAN_0042.pdf | 2026-10-02 Sparrow Cleaning invoice.pdf |\n| SCAN_0043.pdf | 2026-10-05 Northlight statement.pdf |\n\nThree have no date I can read: 0077, 0091 and 0104. Shall I rename the 115 and leave those three?", 74, .049),
        T("Yes please.", "run python3 rename.py => 115 renamed\\n3 left as they were",
          "Done. 115 files renamed, 3 left as they were. A list of old and new names is in **rename log.csv**, so it can be undone.", 16, .008)], kind="code"),
    Chat("Site map from the shortlist", "najd", "12-16 10:12", [
        T("Draw a map of Riyadh with the 14 sites from the shortlist, so I can see how far out they are. A picture I can put in the paper.",
          "read Site shortlist.csv\nrun python3 site_map.py => 14 sites drawn\\nSaved Site map.png",
          "**Site map.png** shows all 14 sites with rings at 9, 18 and 27 km from the centre. Green is a neighbourhood shop and orange is a supermarket. Most of the first sites are in the north and east, 18 to 27 km out.", 69, .046)], kind="code"),
]
assert len(CHATS) == 40, len(CHATS)

MEMORY = [  # text, kind, category, project or "", days ago, pinned
    ("Sara Haddad is an engagement manager at Harlow & Reed, a consulting firm of 40 people in London", "stated", "about", "", 21, True),
    ("Has clients in the Gulf and works in English and Arabic", "stated", "about", "", 21, False),
    ("Titles in sentence case, never in capitals", "learned", "preferences", "", 18, False),
    ("Lead with the decision, then the reasons", "learned", "preferences", "", 2, False),
    ("Tables: numbers on the right, one decimal for millions", "learned", "preferences", "", 14, False),
    ("Money in pounds for UK clients and in riyals (SAR) for Najd Grocers", "stated", "preferences", "", 17, False),
    ("Ellen Brandt is the partner. Priya Nair and Daniel Okafor are on Sara's team", "stated", "people", "", 16, False),
    ("Noura Al Harbi is the finance lead at Najd Grocers and reads everything before the board", "learned", "people", "", 9, False),
    ("Gillian Marsh at Harbourline counts a saving only once the invoice is lower", "learned", "people", "", 13, False),
    ("Files for clients go out as PDF, with the Word or PowerPoint file kept beside it", "learned", "routines", "", 5, False),
    ("Najd Grocers uses the word فرع for a store, not متجر", "stated", "projects", "najd", 1, False),
    ("Najd green for charts and headings", "stated", "projects", "najd", 12, False),
    ("The savings target is £12.0 million a year", "stated", "projects", "harbour", 19, False)]
NOTICED = [("You often ask for a PDF right after a Word document. Make both each time?", "routines"),
           ("Your board papers are two to three pages long", "preferences")]
PROJECTS_TEXT = {
    "najd": ("Riyadh supermarket chain. Store openings 2027 to 2029, board meeting on 14 January.",
             "Money in SAR million with one decimal. Najd green. Call a store a store in English and فرع in Arabic. Lead with the decision."),
    "harbour": ("UK port operator with three terminals. Find £12 million of savings a year.",
                "Money in pounds. Name the owner of every action. Count a saving as signed off only when Gillian has agreed it."),
    "move": ("Farringdon to Aldgate, weekend of 19 to 22 March 2027.", "Friendly and short. Everyone in the firm reads these."),
    "bids": ("Bids, CVs and references.", "No sales talk. Start with the client's problem. Two people check every fee.")}
TASKS = {
    "news": ("Monday client news", "Search for news from the last week about Najd Grocers, Harbourline and Westgate Hospitals. Give me the three things worth knowing for each, with links. Skip anything older.", "mon", "08:00", ""),
    "savings": ("Weekly savings summary", "Read the savings tracker and write a one page summary: where we are against 12 million, what changed this week, what needs attention.", "fri", "16:00", "harbour")}
