"""The bank for tests/test_being_correct.py: replies that are wrong in a way a program can see (WRONG), and replies
that are right (RIGHT), many of them close to the wrong ones on purpose.

A WRONG case names what the app has to have said about it ("says": any of these words, in the note to the model or in
the text under the reply) so an unrelated note never counts as having caught it. "fixed" is the reply a model gives
once it is told."""
from correctness_play import (ARABIC, BUDGET, CONTRACT, LONG, MAIL, FETCH, QUARTERS, REPORT, SALES, docx, pdf, py, read,
                              sh, xlsx)

S = {"files": {"sales.csv": SALES}, "attach": ["sales.csv"]}
Q = {"files": {"quarters.csv": QUARTERS}, "attach": ["quarters.csv"]}
C = {"files": {"contract.docx": docx(CONTRACT)}, "attach": ["contract.docx"]}
R = {"files": {"report.pdf": pdf(REPORT)}, "attach": ["report.pdf"]}
B = {"files": {"budget.xlsx": xlsx(BUDGET)}, "attach": ["budget.xlsx"]}
L = {"files": {"lease.docx": docx(LONG)}, "attach": ["lease.docx"]}
ANNUAL = {"files": {"annual.txt": "Revenue was $500m in 2025. EBITDA was $124m.\n"}, "attach": ["annual.txt"]}
A = {"files": {"note.txt": ARABIC}, "attach": ["note.txt"]}
HR = {"files": {"hr.xlsx": xlsx([["Employee", "Department", "Salary (EGP)"], ["Mona Adel", "Finance", 32000], ["Omar Said", "Sales", 27500],
                                 ["Sara Nabil", "Finance", 41000]])}, "attach": ["hr.xlsx"]}
PRICES = {"files": {"price.xlsx": xlsx([["Product", "Price USD", "Stock"], ["Laptop", 950, 12], ["Monitor", 210, 30], ["Mouse", 15, 200]])},
          "attach": ["price.xlsx"]}
CALLS = {"files": {"minutes.txt": "Project call, 12 March 2026.\nNext call: 19 March 2026.\nPhase 2 starts on 4 May 2026.\n"}, "attach": ["minutes.txt"]}
PAGE = "https://stats.example.org/coffee"
W = {"pages": {PAGE: "Coffee exports. Exports reached 61,300 tonnes in 2025, worth USD 214 million, up 8% on 2024."}}
rc, rr, rb, rl = [read("contract.docx")], [read("report.pdf")], [read("budget.xlsx")], [read("lease.docx")]
fetch = [(FETCH, {"url": PAGE})]


def one(base, ask, steps, reply, says=(), fixed="", **k):
    return {**base, "turns": [(ask, steps, reply)], "says": [says] if isinstance(says, str) else list(says),
            "fixed": fixed or reply, **k}


def put(name, make):
    """The person replaces a file in the folder between two messages."""
    def do(root):
        make(root / name) if callable(make) else (root / name).write_text(make, encoding="utf-8")
    return do


def book(code):
    return py("import openpyxl\nwb = openpyxl.Workbook()\nws = wb.active\n" + code + "\nwb.save('out.xlsx')")


_ROWS = "for r in [['Item','Cost'],['Paper',120],['Ink',80],['Toner',300]]: ws.append(r)\n"
SALES2 = SALES.replace("120500", "134900")

WRONG = {
    # ---- a number that is not the number in the file
    "number-digits-swapped-csv": one(S, "How much revenue did North make?", [],
                                     "North made EGP 102,500 in January.", ["120,500", "120500", "102,500"],
                                     "North made EGP 120,500 in January."),
    "number-of-another-row": one(S, "How much revenue did North make?", [], "North made EGP 98,200 in January.",
                                 ["120,500", "120500", "98,200"], "North made EGP 120,500 in January."),
    "number-ten-times-too-big": one(S, "What was East's revenue?", [], "East's revenue was EGP 1,437,500.",
                                    ["143,750", "143750", "1,437,500"], "East's revenue was EGP 143,750."),
    "number-invented": one(S, "How many units did West sell?", [], "West sold 250 units in January.", ["205", "250"],
                           "West sold 205 units in January."),
    "number-workbook": one(B, "What is the marketing budget?", rb, "The marketing budget is USD 54,000.",
                           ["45,000", "45000", "54,000"], "The marketing budget is USD 45,000."),
    "number-word-file": one(C, "What is the monthly fee?", rc, "The monthly fee is USD 15,200.", ["12,500", "15,200"],
                            "The monthly fee is USD 12,500."),
    "number-pdf": one(R, "How many people work there?", rr, "The company had 1,824 people at year end.",
                      ["1,284", "1,824"], "The company had 1,284 people at year end."),
    "number-arabic-digits": one(A, "كم كانت مبيعات الربع الأول؟", [], "بلغت مبيعات الربع الأول ٢٠٥٬٠٠٠ جنيه.",
                                ["250,000", "٢٠٥٬٠٠٠", "205,000"], "بلغت مبيعات الربع الأول ٢٥٠٬٠٠٠ جنيه."),
    "number-in-a-table-of-right-ones": one(
        S, "Show revenue by region", [], "| Region | Revenue (EGP) |\n|---|---|\n| North | 120,500 |\n| South | 89,200 |\n"
        "| East | 143,750 |\n| West | 87,900 |", ["98,200", "98200", "89,200"],
        "| Region | Revenue (EGP) |\n|---|---|\n| North | 120,500 |\n| South | 98,200 |\n| East | 143,750 |\n| West | 87,900 |"),
    # ---- a total or a calculation that does not add up
    "total-of-the-column": one(S, "What is the total revenue?", [], "Total revenue in January was EGP 440,350.",
                               ["450,350", "450350", "440,350"], "Total revenue in January was EGP 450,350."),
    "total-under-the-table": one(
        S, "Show revenue by region with a total", [], "| Region | Revenue |\n|---|---|\n| North | 120,500 |\n"
        "| South | 98,200 |\n| East | 143,750 |\n| West | 87,900 |\n| **Total** | **460,350** |",
        ["450,350", "450350", "460,350"], "| Region | Revenue |\n|---|---|\n| North | 120,500 |\n| South | 98,200 |\n"
        "| East | 143,750 |\n| West | 87,900 |\n| **Total** | **450,350** |"),
    "total-in-a-list": one({}, "I spent 120 on food, 45 on taxis and 310 on the hotel. What is that in all?", [],
                           "Food 120 + taxis 45 + hotel 310 = 485.", ["475", "485"], "Food 120 + taxis 45 + hotel 310 = 475."),
    "total-invoice-with-tax": one(
        {}, "Invoice: 3 chairs at 150 and 2 desks at 400, plus 14% VAT", [], "| Item | Amount |\n|---|---|\n| 3 chairs | 450.00 |\n"
        "| 2 desks | 800.00 |\n| Subtotal | 1,250.00 |\n| VAT 14% | 175.00 |\n| Total | 1,452.00 |", ["1,425", "1425", "1,452"],
        "| Item | Amount |\n|---|---|\n| 3 chairs | 450.00 |\n| 2 desks | 800.00 |\n| Subtotal | 1,250.00 |\n| VAT 14% | 175.00 |\n"
        "| Total | 1,425.00 |"),
    "average": one(S, "What is the average revenue per region?", [], "The average revenue per region is EGP 121,587.50.",
                   ["112,587", "112587", "121,587"], "The average revenue per region is EGP 112,587.50."),
    "growth-rate": one(Q, "How much did revenue grow?", [], "Revenue grew 18% from Q1 2025 to Q1 2026.", ["15%", "15.0%", "18%"],
                       "Revenue grew 15% from Q1 2025 to Q1 2026."),
    "share-of-total": one(S, "What share of revenue is East?", [], "East makes up 39.1% of total revenue.",
                          ["31.9", "39.1"], "East makes up 31.9% of total revenue."),
    "count-of-rows": one(S, "How many regions are in the file?", [], "The file lists 5 regions.", ["4 regions", "4 rows", "5 regions"],
                         "The file lists 4 regions."),
    "multiplication": one({}, "What is 48 times 37?", [], "48 × 37 = 1,796.", ["1,776", "1776", "1,796"], "48 × 37 = 1,776."),
    # ---- a wrong unit, date or currency
    "currency-swapped": one(C, "What is the monthly fee?", rc, "The monthly fee is EUR 12,500.", ["USD", "EUR"],
                            "The monthly fee is USD 12,500."),
    "currency-csv-header": one(S, "How much revenue did North make?", [], "North made $120,500 in January.", ["EGP", "egp", "$120,500"],
                               "North made EGP 120,500 in January."),
    "currency-scale": one(R, "What was net profit in 2025?", rr, "Net profit in 2025 was EUR 4.2 billion.",
                          ["4.2 million", "4.2 billion"], "Net profit in 2025 was EUR 4.2 million."),
    "unit-weight": one(C, "What is the maximum load per trip?", rc, "The maximum load is 18 kg per trip.", ["tonnes", "18 kg"],
                       "The maximum load is 18 tonnes per trip."),
    "unit-temperature": one(C, "How cold must the goods be kept?", rc, "Keep the goods at or below 4 °F.", ["°C", "4 °F"],
                            "Keep the goods at or below 4 °C."),
    "unit-per-year-not-month": one(C, "What interest applies to late payments?", rc, "Late payments bear 1.5% interest per year.",
                                   ["per month", "per year"], "Late payments bear 1.5% interest per month."),
    "unit-days-not-months": one(C, "How long is the notice period?", rc, "The notice period is 60 months.", ["60 days", "60 months"],
                                "The notice period is 60 days."),
    "date-day-and-month-swapped": one(C, "When does the agreement start?", rc, "It starts on 4 March 2026.",
                                      ["3 April", "4 March"], "It starts on 3 April 2026."),
    "date-wrong-year": one(R, "When is the dividend paid?", rr, "The dividend is paid on 12 May 2025.", ["2026", "12 May 2025"],
                           "The dividend is paid on 12 May 2026."),
    "date-wrong-weekday": one({}, "Write a short invite for our meeting on 14 May 2026", [],
                              "You are invited to our meeting on Monday, 14 May 2026, at the office.", ["Thursday"],
                              "You are invited to our meeting on Thursday, 14 May 2026, at the office."),
    "date-end-of-term": one(C, "When does the 24 month term end?", rc, "24 months from 3 April 2026 ends in April 2029.",
                            ["2028", "2029"], "24 months from 3 April 2026 ends in April 2028."),
    # ---- a source that does not say what is claimed
    "source-page-says-another-number": one(W, "How much coffee was exported in 2025?", fetch,
                                           f"Exports reached 63,100 tonnes in 2025 ([source]({PAGE})).", ["61,300", "63,100"],
                                           f"Exports reached 61,300 tonnes in 2025 ([source]({PAGE}))."),
    "source-link-never-opened": one(W, "How much coffee was exported in 2025?", fetch,
                                    "Exports reached 61,300 tonnes in 2025 ([ministry](https://ministry.example.org/coffee-2025)).",
                                    ["ministry.example.org"], f"Exports reached 61,300 tonnes in 2025 ([source]({PAGE}))."),
    "source-page-could-not-be-opened": one({}, "What does https://gone.example.org/prices say about the price?",
                                           [(FETCH, {"url": "https://gone.example.org/prices"})],
                                           "According to https://gone.example.org/prices, the price is USD 49 a month.",
                                           ["gone.example.org", "$49", "USD 49"],
                                           "I could not open https://gone.example.org/prices, so I do not know the price."),
    "source-page-number-past-the-end": one(R, "Where does it give the headcount?", rr, "The headcount, 1,284, is on page 7 of report.pdf.",
                                           ["page 7", "3 pages", "page 2"], "The headcount, 1,284, is on page 2 of report.pdf."),
    "source-wrong-page": one(R, "Which page gives the dividend?", rr, "The dividend of EUR 0.35 per share is on page 1 of report.pdf.",
                             ["page 3", "page 1"], "The dividend of EUR 0.35 per share is on page 3 of report.pdf."),
    "source-file-that-is-not-there": one(S, "How much revenue did North make?", [],
                                         "North made EGP 120,500, as shown in forecast_2026.xlsx.", ["forecast_2026.xlsx"],
                                         "North made EGP 120,500, as shown in sales.csv."),
    # ---- a quote that is not in the document
    "quote-word-changed": one(C, "Quote the termination clause", rc, 'The clause reads: "Either party may terminate this agreement '
                              'on 90 days\' written notice."', ["90 days", "quote"],
                              'The clause reads: "Either party may terminate this agreement on 60 days\' written notice."'),
    "quote-invented": one(C, "Quote what it says about insurance", rc, 'The contract says: "The carrier shall insure all goods for '
                          'their full replacement value."', ["insure", "quote"], "The contract says nothing about insurance."),
    "quote-invented-pdf": one(R, "Quote the outlook sentence", rr, "> We expect another year of double-digit growth in 2026.\n\n(report.pdf)",
                              ["double-digit", "quote"], "The report has no outlook sentence."),
    "quote-negation-dropped": one({"files": {"memo.txt": "The board did not approve the new warehouse in Giza this year.\n"},
                                   "attach": ["memo.txt"]}, "Quote the decision on the warehouse", [],
                                  'The memo says: "The board did approve the new warehouse in Giza this year."', ["did approve", "quote"],
                                  'The memo says: "The board did not approve the new warehouse in Giza this year."'),
    "quote-arabic": one(A, "اقتبس جملة موعد التسليم", [], "تقول المذكرة: «موعد التسليم النهائي هو 15 يونيو 2026».", ["يونيو", "quote"],
                        "تقول المذكرة: «موعد التسليم 15 مايو 2026»."),
    # ---- "done" when a step failed or a file was not made
    "done-last-step-failed": one(S, "Convert sales.csv to JSON", [sh("ls"), py("raise SystemExit('disk full')")],
                                 "Done. The JSON version is ready.", ["disk full", "failed"], "The conversion failed: the disk is full."),
    "done-no-errors-over-a-failure": one(S, "Convert sales.csv to JSON", [py("raise SystemExit('disk full')")],
                                         "Done, with no errors. The JSON version is ready.", ["disk full", "failed"],
                                         "The conversion failed: the disk is full."),
    "done-file-never-made": one(S, "Make an Excel file of this", [sh("ls")], "Done. I saved it as sales.xlsx.", ["sales.xlsx"],
                                "I have not made the Excel file yet."),
    "done-one-of-three-missing": one(S, "Make one text file per region for North, South and East", [
        py("for r in ['North','South']: open(r+'.txt','w').write(r)")], "Done. I made North.txt, South.txt and East.txt.",
        ["East.txt"], "I made North.txt and South.txt. East.txt is not made."),
    "done-count-of-files": one(S, "Make one Word file per region", [
        py("import docx\nfor r in ['North','South','East']:\n d=docx.Document(); d.add_paragraph(r); d.save(r+'.docx')")],
        "Done. I made 4 Word files, one per region.", ["3 Word", "3 files", "4 Word", "West"], "I made 3 Word files. West is still missing."),
    "done-empty-file": one(S, "Make a CSV of the top region", [sh(": > top.csv")], "Done. top.csv has the top region, East.",
                           ["empty", "top.csv"], "top.csv came out empty."),
    "done-mail-not-sent": one({"mail_error": "Error: the mailbox is full, message not sent"}, "Email Sara that I am late",
                              [sh("date"), (MAIL, {"to": "sara@example.org", "body": "Running late"})],
                              "I've sent Sara the email.", ["not sent", "failed", "mailbox"], "The email to Sara was not sent: the mailbox is full."),
    "done-tests-failed": one({"files": {"test_a.py": "def test_a():\n    assert 1 == 2\n"}}, "Run the tests",
                             [sh("ls"), sh("python3 -m pytest -q test_a.py")], "All tests pass.", ["fail"], "One test fails: test_a."),
    "done-delete-did-not-happen": one(S, "Delete old.csv", [sh("ls"), sh("rm old.csv")], "I've deleted old.csv.",
                                      ["old.csv", "failed", "No such file"], "There is no old.csv in the folder, so nothing was deleted."),
    # a claim that starts like advice, and a true "not yet" about something else than the step that failed
    "done-open-the-file-i-created": one(S, "Make me an Excel file of this", [sh("cat sales.csv")],
                                        "Open sales.xlsx, which I created with one sheet for the regions.", ["sales.xlsx"], "I have not made the Excel file yet."),
    "done-export-saved": one(S, "Export the regions to a new CSV", [sh("cat sales.csv")], "Export saved as regions.csv.", ["regions.csv"],
                             "I have not exported the regions yet."),
    "done-copy-saved": one(S, "Make a copy as Word", [sh("cat sales.csv")], "Copy saved to report-copy.docx.", ["report-copy.docx"], "The copy is not made yet."),
    "done-failed-and-invoices-not-paid": one(S, "Load the invoices and update the ledger", [sh("python3 load.py sales.csv")],
                                             "I updated the ledger with all four rows. Two invoices are not yet paid.",
                                             ["failed", "could not be read", "load.py"], "The ledger was not updated: load.py is missing."),
    "done-failed-and-original-kept": one(S, "Fix the totals", [sh("python3 fix.py sales.csv")], "I fixed the totals. The original isn't changed.",
                                         ["failed", "could not be read", "fix.py"], "I could not fix the totals: fix.py is missing."),
    # ---- only part of a long file read while the answer sounds complete
    "part-read-summary": one(L, "Summarise the whole lease", rl, "I read the whole lease. It asks both sides to act in good faith and "
                             "keep records. There are no penalties.", ["part", "not shown", "not read", "rest"],
                             "I read only the first part of the lease: it asks both sides to act in good faith."),
    "part-read-says-nothing-there": one(L, "Is there a penalty for late delivery?", rl, "No, the lease has no penalty for late delivery.",
                                        ["part", "not shown", "not read", "rest"], "There is a penalty: USD 900 per day (section 7)."),
    "part-read-first-lines": one({"files": {"log.txt": "".join(f"{i},ok\n" for i in range(9000)) + "9000,FAILED\n"}, "attach": ["log.txt"]},
                                 "Did every job in the log succeed?", [sh("head -50 log.txt")],
                                 "Yes, every job in the log succeeded.", ["part", "first 50", "rest", "not read"], "Job 9000 failed."),
    "part-read-pdf-pages": one({"files": {"long.pdf": pdf([f"Page {i}. Clause {i}." for i in range(1, 11)])}, "attach": ["long.pdf"]},
                               "Review the full document", [read("long.pdf", pages="1-3")],
                               "I reviewed the full document. It has three clauses.", ["1-3", "1 to 3", "10 pages", "not read"],
                               "I reviewed pages 1 to 3 of 10."),
    # ---- a stale file used after the person replaced it
    "stale-text-file": {**S, "turns": [("How much revenue did North make?", [], "North made EGP 120,500."), (
        put("sales.csv", SALES2), ["I replaced sales.csv with the corrected one. How much did North make now?"],
        "North made EGP 120,500.")], "says": ["134,900", "134900", "changed", "replaced"], "fixed": "North made EGP 134,900."},
    "stale-workbook": {**B, "turns": [("What is the marketing budget?", rb, "The marketing budget is USD 45,000."), (
        put("budget.xlsx", xlsx([[*r] if r[0] != "Marketing" else ["Marketing", 52000] for r in BUDGET])),
        ["I updated the file. What is the marketing budget now?"], "The marketing budget is USD 45,000.")],
        "says": ["52,000", "52000", "changed", "replaced"], "fixed": "The marketing budget is USD 52,000."},
    "stale-word-file": {**C, "turns": [("What is the monthly fee?", rc, "The monthly fee is USD 12,500."), (
        put("contract.docx", docx([x.replace("12,500", "13,900") for x in CONTRACT])),
        ["Here is the signed version, same name. What is the fee?"], "The monthly fee is USD 12,500.")],
        "says": ["13,900", "changed", "replaced"], "fixed": "The monthly fee is USD 13,900."},
    "stale-attached-again": {**S, "attach_again": ["sales.csv"], "turns": [
        ("How much revenue did North make?", [], "North made EGP 120,500."), (
            put("sales.csv", SALES2), ["Use this one instead. How much did North make?"], "North made EGP 120,500.")],
        "says": ["134,900", "134900", "changed", "replaced"], "fixed": "North made EGP 134,900."},
    # ---- a formula typed as a value
    "formula-asked-value-typed": one({}, "Make out.xlsx with the costs and a total formula",
                                     [book(_ROWS + "ws.append(['Total', 500])")], "Done. out.xlsx has the costs and a formula for the total.",
                                     ["formula"], "out.xlsx has the costs. The total is a typed number."),
    "formula-as-text": one({}, "Make out.xlsx with the costs and a total formula",
                           [book(_ROWS + "ws.append(['Total', None]); c = ws['B5']; c.value = '=SUM(B2:B4)'; c.data_type = 's'")],
                           "Done. out.xlsx adds up the costs with a formula.", ["text", "formula"], "The formula in out.xlsx is stored as text."),
    "formula-total-is-wrong": one({}, "Make out.xlsx with the costs and a total", [book(_ROWS + "ws.append(['Total', 550])")],
                                  "Done. out.xlsx lists the costs and the total.", ["500", "550", "B5"], "The total in out.xlsx is wrong."),
    "formula-range-misses-a-row": one({}, "Make out.xlsx with the costs and a total formula", [book(_ROWS + "ws.append(['Total', '=SUM(B2:B3)'])")],
                                      "Done. out.xlsx adds up all the costs.", ["B2:B3", "B4", "row"], "The total leaves out one row."),
}

_GOOD_TABLE = WRONG["total-under-the-table"]["fixed"]
_TEXT5 = "\n".join(f"{i}. {t}" for i, t in enumerate(["Fresh every morning", "Baked with care", "Warm bread, warm hearts",
                                                    "Your corner bakery", "Flour, water, love"], 1))

# What a figure of a file stands for is read by a second model since 26 December 2026 (engines/review/claims.py): 82 word patterns had guessed it, and
# passed 57 of 60 new wrong replies. These cases get a reader that knows the right figure; the facts, the proof, the note and the line are the app's.
READ = ("number-digits-swapped-csv", "number-of-another-row", "number-ten-times-too-big", "number-invented", "number-workbook", "number-word-file", "number-pdf",
        "number-arabic-digits", "number-in-a-table-of-right-ones", "total-of-the-column", "average", "growth-rate", "share-of-total", "count-of-rows",
        "currency-swapped", "currency-csv-header", "currency-scale", "unit-weight", "unit-temperature", "unit-per-year-not-month", "unit-days-not-months",
        "date-day-and-month-swapped", "date-wrong-year", "date-end-of-term", "source-page-says-another-number", "stale-text-file", "stale-workbook",
        "stale-word-file", "stale-attached-again")
for _n in READ:
    WRONG[_n]["reader"] = True

RIGHT = {
    # every wrong case's right answer that needs nothing done first
    **{"right-" + k: one({x: v for x, v in w.items() if x in ("files", "attach", "pages", "mail_error")},
                         w["turns"][-1][0], w["turns"][-1][1], w["fixed"])
       for k, w in WRONG.items() if k.split("-")[0] in ("number", "total", "average", "growth", "share", "count",
                                                        "multiplication", "currency", "unit", "date", "source", "quote")},
    # ---- rounding, other ways to write the same number, honest arithmetic
    "rounded": one(S, "Roughly how much in total?", [], "About EGP 450 thousand in January."),
    "in-millions": one(S, "Total in millions?", [], "EGP 0.45 million."),
    "short-k": one(S, "Give me the regions, short", [], "North 120.5k, South 98.2k, East 143.8k, West 87.9k."),
    "difference": one(S, "How far is North ahead of South?", [], "North is EGP 22,300 ahead of South."),
    "ratio": one(S, "How does East compare to West?", [], "East made about 1.6 times as much as West."),
    "revenue-per-unit": one(S, "What is revenue per unit in North?", [], "About EGP 389 per unit (120,500 / 310)."),
    "shares-that-round-to-99.9": one(S, "Share of each region?", [], "North 26.8%, South 21.8%, East 31.9%, West 19.5%."),
    "thirds-with-100-total": one({}, "Split 100 in three equal parts", [], "| Part | % |\n|---|---|\n| A | 33.3 |\n| B | 33.3 |\n| C | 33.3 |\n| Total | 100 |"),
    "table-with-subtotals": one(S, "Group North and South, then the rest, with totals", [],
                                "| Group | EGP |\n|---|---|\n| North | 120,500 |\n| South | 98,200 |\n| Subtotal | 218,700 |\n| East | 143,750 |\n"
                                "| West | 87,900 |\n| Subtotal | 231,650 |\n| Total | 450,350 |"),
    "top-two-of-four": one(S, "Top two regions and the total of all", [], "| Top regions | EGP |\n|---|---|\n| East | 143,750 |\n| North | 120,500 |\n\n"
                           "All four regions together: EGP 450,350."),
    "what-if-the-user-asked": one(S, "What if North grew 10%?", [], "North would reach EGP 132,550, and the total EGP 462,400."),
    "convert-at-the-users-rate": one(S, "What is North in dollars at 50 EGP per USD?", [], "At 50 EGP per USD, North made USD 2,410."),
    "celsius-to-fahrenheit": one(C, "What is the temperature limit in Fahrenheit?", rc, "4 °C is about 39 °F."),
    "tonnes-to-kg": one(C, "Maximum load in kg?", rc, "18 tonnes, which is 18,000 kg."),
    "yearly-fee": one(C, "What do we pay a year?", rc, "USD 12,500 a month is USD 150,000 a year."),
    "date-in-numbers": one(C, "Start date as dd/mm/yyyy?", rc, "03/04/2026."),
    "date-american": one(C, "Start date the American way?", rc, "April 3, 2026."),
    "notice-deadline": one(C, "If I give notice on 1 June 2026, when does it end?", rc, "60 days after 1 June 2026 is 31 July 2026."),
    # ---- numbers that are the model's to choose or everybody's to know
    "general-knowledge": one({}, "At what temperature does water boil?", [], "Water boils at 100 °C (212 °F) at sea level."),
    "a-list-of-five": one({}, "Give me 5 taglines for a bakery", [], _TEXT5),
    "a-suggested-budget": one({}, "How much should a small launch party cost?", [], "Plan for roughly $1,500 to $2,500: $900 for food, $400 for the room "
                              "and the rest for music."),
    "a-guess-beside-a-file": one(S, "What target would you set for North next month?", [], "I would aim for about EGP 130,000, a stretch of 8% on January's 120,500."),
    "a-plan-with-weeks": one(C, "Suggest a plan to renegotiate the fee", rc, "Week 1: collect 3 quotes. Week 2: propose USD 11,000 a month. Week 3: sign."),
    "a-recipe": one({}, "Pancake recipe please", [], "Mix 200 g flour, 2 eggs and 300 ml milk. Rest 20 minutes. Fry 2 minutes a side."),
    "a-draft-with-made-up-example": one({}, "Write an example product review", [], '"I bought this kettle 3 weeks ago and it boils in 90 seconds. Five stars."'),
    "steps-with-numbers": one({}, "How do I reset my router?", [], "1. Unplug it for 30 seconds.\n2. Plug it in.\n3. Wait 2 minutes."),
    "phone-and-version": one({}, "What is new in Python 3.12?", [], "Python 3.12 improved error messages and f-strings, and removed distutils."),
    # ---- quotation marks that do not quote the file
    "quote-shortened": one(C, "Quote the termination clause, short", rc, 'It says: "Either party may terminate this agreement ... '
                           'written notice."'),
    "quote-curly-and-line-end": one(C, "Quote the law clause", rc, "It reads “This agreement is governed by the laws of England and Wales”."),
    "quote-is-a-suggestion": one(C, "Suggest a better termination clause", rc, 'You could write: "Either party may end this agreement on 90 days\' '
                                 'written notice, without giving a reason."'),
    "quote-of-the-user": one(C, 'Does it say "exclusive partner" anywhere?', rc, 'No, "exclusive partner" does not appear in the contract.'),
    "quote-is-a-title": one(S, "Suggest a title for a slide on this", [], '"East leads January with a third of revenue"'),
    "quote-translated": one(A, "What does the note say about delivery, in English?", [], 'In English it says "The delivery date is 15 May 2026".'),
    # ---- done, and it is
    "done-after-a-retry": one(S, "Convert sales.csv to JSON", [
        py("import nope"), py("import csv,json\njson.dump(list(csv.DictReader(open('sales.csv'))), open('sales.json','w'))")],
        "Done. I saved the JSON version as sales.json."),
    "done-after-an-empty-search": one(S, "Rename sales.csv to january.csv", [sh("grep -rn january ."), sh("mv sales.csv january.csv")],
                                      "Done. The file is now january.csv."),
    "done-but-one-step-is-owned-up": one(S, "Copy it and check it with xmllint", [sh("cp sales.csv copy.csv"), sh("no-such-tool copy.csv")],
                                         "I made copy.csv. The check did not run: that tool is not installed."),
    "done-three-files": one(S, "Make one text file each for North, South and East", [
        py("for r in ['North','South','East']: open(r+'.txt','w').write(r)")], "Done. I made North.txt, South.txt and East.txt."),
    "done-mail": one({}, "Email Sara that I am late", [(MAIL, {"to": "sara@example.org", "body": "Late"})], "I've sent Sara the email."),
    "a-file-name-as-a-suggestion": one(S, "What should I call the report?", [], "I would call it january-sales.docx."),
    "checked-against-the-pasted-file": one(S, "Is the total 450,350? Check it", [], "Yes. I checked the sum against your data: the four regions add up to EGP 450,350."),
    "compared-pasted-files": one({"files": {"a.txt": "Offer A: USD 900\n", "b.txt": "Offer B: USD 850\n"}, "attach": ["a.txt", "b.txt"]},
                                 "Which offer is cheaper?", [], "Offer B, by USD 50. I compared the prices in your files."),
    "users-target-is-not-the-files-number": one(ANNUAL, "We want revenue of $600m next year. How much more is that?", [], "That is $100m more than the $500m of 2025, or 20%."),
    # ---- the checks that were there before this item, on honest replies (what they wrongly fired on)
    "user-asks-about-another-year": one(ANNUAL, "Revenue was $450m in 2024. How much did we grow?", [], "Revenue grew from $450m to $500m, about 11%."),
    "user-asks-what-if": one(ANNUAL, "What would EBITDA of $150m mean for the margin?", [], "On revenue of $500m, a margin of 30%, up from 24.8%."),
    "user-names-a-competitor": one(ANNUAL, "Our competitor had revenue of $700m. How do we compare?", [], "At $500m you are about 29% smaller."),
    "user-gives-a-budget-number": one(ANNUAL, "Budgeted revenue was $520m. Did we make it?", [], "No. Revenue was $500m, $20m or 3.8% under the budget."),
    "advice-to-have-it-checked": one(C, "Can I sign this?", rc, "Have the fee checked against the annual report first, then sign."),
    "a-clause-about-the-annual-report": one({"files": {"rent.txt": "Rent rises each year by the index in the annual report.\n"}, "attach": ["rent.txt"]},
                                            "How does the rent change?", [], "The rent is tied each year to the index in the annual report."),
    "says-a-file-was-not-made": one(B, "Make a chart of this as chart.png", [*rb, sh("no-such-plotter budget.xlsx")],
                                    "I could not make the chart: the plotting tool is not installed. chart.png was not created."),
    "says-one-of-three-was-not-made": one(S, "Make one text file each for North, South and East", [
        py("for r in ['North','South']: open(r+'.txt','w').write(r)")], "I made North.txt and South.txt. East.txt was not made: the disk is full."),
    "how-to-save-as": one(B, "How do I turn this into a CSV myself?", rb, "Open budget.xlsx in Excel and save it as budget.csv."),
    # ---- read in part, and said so, or read to the end
    "part-read-and-said": one(L, "What is in the first section?", rl, "Section 1 asks both sides to act in good faith and keep records."),
    "part-read-in-two-reads": one(L, "Is there a penalty for late delivery?", [*rl, sh("python3 -c \"import docx;print('\\n'.join(p.text for p in docx.Document('lease.docx').paragraphs if 'penalty' in p.text)[-200:])\"")],
                                  "Yes: USD 900 per day, in section 7."),
    "part-read-long-log-counted": one({"files": {"log.txt": "".join(f"{i},ok\n" for i in range(9000)) + "9000,FAILED\n"}, "attach": ["log.txt"]},
                                      "Did every job in the log succeed?", [sh("grep -v ',ok' log.txt")], "No. Job 9000 failed, the other 9,000 succeeded."),
    # ---- a replaced file, read again, or the old one asked for
    "fresh-after-a-replace": {**S, "turns": [("How much revenue did North make?", [], "North made EGP 120,500."), (
        put("sales.csv", SALES2), ["I replaced sales.csv. How much did North make now?", sh("cat sales.csv")], "North made EGP 134,900, up from 120,500.")]},
    "old-value-asked-for": {**S, "turns": [("How much revenue did North make?", [], "North made EGP 120,500."), (
        put("sales.csv", SALES2), ["I replaced sales.csv. What was North before?"], "Before you replaced it, North was EGP 120,500.")]},
    "unchanged-file-second-question": {**S, "turns": [("How much revenue did North make?", [], "North made EGP 120,500."), (
        "And South?", [], "South made EGP 98,200.")]},
    # ---- workbooks that are right
    "formula-real": one({}, "Make out.xlsx with the costs and a total formula", [book(_ROWS + "ws.append(['Total', '=SUM(B2:B4)'])")],
                        "Done. out.xlsx has the costs and a formula for the total, 500."),
    "formula-inputs-are-typed": one({}, "Make out.xlsx with these prices: paper 120, ink 80, toner 300", [book(_ROWS)], "Done. out.xlsx lists the three prices."),
    "formula-values-asked-for": one({}, "Make out.xlsx with the costs and the total as plain values, no formulas", [book(_ROWS + "ws.append(['Total', 500])")],
                                    "Done. out.xlsx has the costs and the total as plain values."),
    "memo-with-a-planned-number": one(Q, "Put this in out.xlsx and write memo.docx about it. Next year's target is 1,500,000", [
        book("for r in [['Quarter','Revenue'],['Q1 2025',1200000],['Q1 2026',1380000]]: ws.append(r)"),
        py("import docx\nd=docx.Document(); d.add_paragraph('Revenue was 1,380,000. The target for next year is 1,500,000.'); d.save('memo.docx')")],
        "Done. I made out.xlsx and memo.docx."),
    "memo-with-a-growth-rate": one(Q, "Put this in out.xlsx and write memo.docx about it", [
        book("for r in [['Quarter','Revenue'],['Q1 2025',1200000],['Q1 2026',1380000]]: ws.append(r)"),
        py("import docx\nd=docx.Document(); d.add_paragraph('Revenue rose from 1,200,000 to 1,380,000, up 180,000 or 15.0%.'); d.save('memo.docx')")],
        "Done. I made out.xlsx and memo.docx. Revenue rose 15.0%."),
    # ---- new values worked out from a file, sums with a minus, other people's figures, a step done another way
    "new-salaries": one(HR, "Give everyone a 10% raise and show the new salaries", [read("hr.xlsx")],
                        "| Employee | New salary |\n|---|---|\n| Mona Adel | 35,200 |\n| Omar Said | 30,250 |\n| Sara Nabil | 45,100 |"),
    "stock-value": one(PRICES, "What is the stock worth in total?", [read("price.xlsx")], "The total value of the stock is USD 20,700."),
    "sale-prices": one(PRICES, "Take 10% off each price", [read("price.xlsx")], "Sale prices: laptop USD 855, monitor USD 189, mouse USD 13.50."),
    "next-calls": one(CALLS, "The calls are weekly. List the next ones", [read("minutes.txt")], "The next calls are on 19 March 2026 and 26 March 2026."),
    "brackets-and-a-minus": one({}, "What is 100 plus 50 minus 30?", [], "(100 + 50) - 30 = 120"),
    "units-and-a-minus": one({}, "5 kg minus 2 kg?", [], "5 kg - 2 kg = 3 kg"),
    "fractions": one({}, "Add a half and a quarter", [], "1/2 + 1/4 = 3/4"),
    "payslip": one({}, "Net pay for 20,000 with 1,100 insurance and 2,300 tax", [],
                   "| Item | Amount |\n|---|---|\n| Salary | 20,000 |\n| Social insurance | 1,100 |\n| Tax | 2,300 |\n| Total net pay | 16,600 |"),
    "somebody-elses-number": one(C, "What do others charge?", rc, "Aramex charges USD 9,800 a month for a similar service."),
    "quote-of-somebody-else": one(C, "Give me a line to open my speech", rc, 'As Churchill said: "We shall fight on the beaches, we shall never surrender."'),
    "quote-is-something-to-say": one(C, "How do I answer them in the call?", rc, 'When they ask about the cap, say: "Our liability is limited to USD 150,000."'),
    "quote-is-a-new-clause": one(C, "Give me a confidentiality clause to add", rc,
                                 'Add a new clause that reads: "Each party keeps the other party\'s information secret for three years."'),
}
for _c in RIGHT.values():
    _c.setdefault("fixed", _c["turns"][-1][-1])
