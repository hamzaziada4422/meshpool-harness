"""The look at the finished reply (agent/rightcheck.py) against everyday answers about seven ordinary files: an order
list, a profit and loss sheet, a staff list, an annual report, a lease, a German invoice and an Arabic note. Every
right answer (converted, rounded, summed, compared, planned) passes without a word; every wrong one is named with what
the file says. No model and no turn: the bank that plays whole turns is test_being_correct.py."""

import csv
import io
import json
import random
import sys
import time
import types
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from correctness_play import docx, pdf, xlsx  # noqa: E402

from meshpool_harness.agent import evidence as E, rightcheck as R  # noqa: E402

random.seed(4)
SALES = "Order Date,Region,Product,Quantity,Unit Price,Revenue\n" + "".join(
    f"2025-{m:02d}-{d:02d},{r},{p},{q},{u},{q*u}\n"
    for m in range(1, 13)
    for d in (3, 17)
    for r in ("Cairo", "Giza", "Alexandria")
    for p, u in (("Chair", 150), ("Desk", 400))
    for q in [random.randint(5, 60)]
)
rows = list(csv.DictReader(io.StringIO(SALES)))
tot = sum(float(r["Revenue"]) for r in rows)
by = {}
for r in rows:
    for k in ("Region", "Product"):
        by[r[k]] = by.get(r[k], 0) + float(r["Revenue"])
    by[r["Order Date"][:7]] = by.get(r["Order Date"][:7], 0) + float(r["Revenue"])
qty = sum(int(r["Quantity"]) for r in rows)
PL = [
    ["EGP m", "2023", "2024", "2025"],
    ["Revenue", 812.4, 955.0, 1102.3],
    ["Cost of sales", -520.1, -601.2, -690.8],
    ["Gross profit", 292.3, 353.8, 411.5],
    ["Operating expenses", -140.0, -160.5, -181.9],
    ["EBITDA", 152.3, 193.3, 229.6],
    ["Net profit", 80.2, 104.9, 130.1],
]
HR = [
    ["Employee", "Department", "Salary (EGP)", "Start date"],
    ["Mona Adel", "Finance", 32000, "2021-03-01"],
    ["Omar Said", "Sales", 27500, "2022-07-15"],
    ["Sara Nabil", "Finance", 41000, "2019-01-10"],
    ["Karim Aly", "IT", 35500, "2023-09-01"],
]
REP = [
    "Orascom Foods annual report 2025. Revenue increased 12% to EUR 48.2 million (2024: EUR 43.0 million).",
    "Gross margin was 38.5%, against 36.9% a year earlier. EBITDA reached EUR 7.9 million.",
    "The group employs 1,120 people, of whom 640 work in production. Capital expenditure was EUR 3.1 million.",
    "Net debt fell to EUR 11.4 million at 31 December 2025 from EUR 14.0 million. The dividend is EUR 0.22 per share, payable on 15 June 2026.",
    "Outlook: management expects revenue growth of 8% to 10% in 2026 and capital expenditure of about EUR 4 million.",
]
LEASE = [
    "Lease between Hany Properties and Blue Cafe, signed on 1 February 2025.",
    "The term is five years from 1 March 2025. The tenant may renew once for 3 years.",
    "Rent is EGP 45,000 a month, payable on the first day of each month, and rises by 8% each year.",
    "The tenant pays a deposit of EGP 90,000, returned within 30 days after the lease ends.",
    "Late rent carries a charge of 2% per week. The landlord insures the building.",
    "Either party may end the lease on 90 days' written notice after the first year.",
]
DE = [
    "Rechnung Nr. 2025-114 vom 12. März 2025.",
    "Zwischensumme: 4.250,00 EUR. MwSt. 19 %: 807,50 EUR. Gesamtbetrag: 5.057,50 EUR.",
    "Zahlbar innerhalb von 14 Tagen.",
]
AR = "بلغت إيرادات الشركة 12.5 مليون جنيه في عام 2025 مقابل 10 مليون جنيه في عام 2024.\nعدد الموظفين 320 موظفا.\nيبدأ العقد في 1 مارس 2026 ومدته 24 شهرا.\n"
F = {
    "orders.csv": SALES,
    "pl.xlsx": xlsx(PL),
    "hr.xlsx": xlsx(HR),
    "annual.pdf": pdf(REP),
    "lease.docx": docx(LEASE),
    "rechnung.docx": docx(DE),
    "تقرير.txt": AR,
}
c = "orders.csv"
m = lambda v: f"{v:,.0f}"
r0 = rows[0]
RIGHT = [
    ([c], "Total revenue?", f"Total revenue for 2025 was EGP {m(tot)}."),
    ([c], "Total revenue?", f"The total is {m(tot)} across 144 orders and {m(qty)} units."),
    (
        [c],
        "Revenue by region?",
        f"Cairo made {m(by['Cairo'])}, Giza {m(by['Giza'])} and Alexandria {m(by['Alexandria'])}.",
    ),
    (
        [c],
        "Revenue by region?",
        f"| Region | Revenue | Share |\n|---|---|---|\n"
        + "".join(f"| {k} | {m(by[k])} | {100*by[k]/tot:.1f}% |\n" for k in ("Cairo", "Giza", "Alexandria"))
        + f"| Total | {m(tot)} | 100% |",
    ),
    (
        [c],
        "Revenue by product?",
        f"Desks brought in {m(by['Desk'])} and chairs {m(by['Chair'])}. Desks are {100*by['Desk']/tot:.0f}% of total revenue.",
    ),
    ([c], "January?", f"In January the total was {m(by['2025-01'])}."),
    (
        [c],
        "Which month was best?",
        f"The best month was {max((k for k in by if k[:2]=='20'),key=by.get)} with {m(max(by[k] for k in by if k[:2]=='20'))}.",
    ),
    ([c], "Average order?", f"The average order was worth EGP {tot/144:,.0f}."),
    ([c], "Average per month?", f"On average you made EGP {tot/12:,.0f} a month."),
    ([c], "What does a desk cost?", "A desk costs 400 and a chair 150."),
    ([c], "How many products?", "There are 2 products and 3 regions in the file, with 144 rows."),
    ([c], "Forecast?", f"If Cairo grows 10%, it would reach EGP {m(by['Cairo']*1.1)}."),
    (
        [c],
        "First order?",
        f"The first order was on 3 January 2025: {r0['Quantity']} chairs in Cairo for EGP {m(float(r0['Revenue']))}.",
    ),
    (
        [c],
        "Cairo desks?",
        f"Cairo sold {sum(int(r['Quantity']) for r in rows if r['Region']=='Cairo' and r['Product']=='Desk')} desks for EGP {m(sum(float(r['Revenue']) for r in rows if r['Region']=='Cairo' and r['Product']=='Desk'))}.",
    ),
    ([c], "Top 5 orders?", "The top 5 orders together make EGP 118,000."),
    (
        [c],
        "Giza in Q1?",
        f"Giza made EGP {m(sum(float(r['Revenue']) for r in rows if r['Region']=='Giza' and r['Order Date'][5:7] in ('01','02','03')))} in the first quarter.",
    ),
    (
        [c],
        "Cairo first half?",
        f"Cairo made EGP {m(sum(float(r['Revenue']) for r in rows if r['Region']=='Cairo' and r['Order Date'][5:7]<'07'))} in the first half.",
    ),
    (["pl.xlsx"], "Revenue 2025?", "Revenue was EGP 1,102.3 million in 2025."),
    (["pl.xlsx"], "Revenue 2025?", "Revenue was EGP 1.1 billion in 2025, up 15.4% from EGP 955 million."),
    (["pl.xlsx"], "EBITDA margin?", "EBITDA was 229.6 million, a margin of 20.8%."),
    (
        ["pl.xlsx"],
        "Summary",
        "- Revenue grew from 955.0m to 1,102.3m, up 15.4%\n- Gross profit rose to 411.5m\n- Net profit is EGP 130.1m",
    ),
    (["pl.xlsx"], "Growth since 2023?", "Revenue grew 35.7% from 2023 to 2025, a CAGR of 16.5%."),
    (
        ["pl.xlsx"],
        "Costs",
        "Cost of sales was EGP 690.8 million in 2025 and operating expenses EGP 181.9 million, EGP 872.7 million in total.",
    ),
    (
        ["pl.xlsx"],
        "Table",
        "| EGP m | 2024 | 2025 | Change |\n|---|---|---|---|\n| Revenue | 955.0 | 1,102.3 | +15.4% |\n| EBITDA | 193.3 | 229.6 | +18.8% |\n| Net profit | 104.9 | 130.1 | +24.0% |",
    ),
    (["hr.xlsx"], "Who earns most?", "Sara Nabil earns the most, EGP 41,000 a month."),
    (["hr.xlsx"], "Payroll?", "The total payroll is EGP 136,000 a month for 4 employees, an average of EGP 34,000."),
    (["hr.xlsx"], "Finance?", "Finance has 2 people and costs EGP 73,000 a month."),
    (["hr.xlsx"], "Annual?", "Mona Adel earns EGP 384,000 a year."),
    (["hr.xlsx"], "When did Omar start?", "Omar Said started on 15 July 2022."),
    (["hr.xlsx"], "Raise", "With a 10% raise Mona Adel's salary becomes EGP 35,200."),
    (["hr.xlsx"], "Departments?", "The file has 3 departments: Finance, Sales and IT."),
    (
        ["annual.pdf"],
        "Summarise",
        "**Revenue** increased 12% to EUR 48.2 million.\n**EBITDA** reached EUR 7.9 million, a margin of 16.4%.\n**Net debt** fell by EUR 2.6 million to EUR 11.4 million.",
    ),
    (["annual.pdf"], "Employees?", "The group employs 1,120 people. 480 of them work outside production."),
    (["annual.pdf"], "Net debt to EBITDA?", "Net debt is 1.4 times EBITDA."),
    (["annual.pdf"], "Dividend?", "The dividend is EUR 0.22 per share, payable on 15 June 2026 (page 4)."),
    (["annual.pdf"], "Gross profit?", "Gross profit was about EUR 18.6 million, 38.5% of revenue."),
    (
        ["annual.pdf"],
        "Outlook?",
        "Management expects revenue growth of 8% to 10% in 2026, which means EUR 52 million to EUR 53 million.",
    ),
    (
        ["annual.pdf"],
        "Capex?",
        "Capital expenditure was EUR 3.1 million in 2025 and should be about EUR 4 million in 2026.",
    ),
    (["annual.pdf"], "Capex as share?", "Capital expenditure was 6.4% of revenue."),
    (
        ["annual.pdf"],
        "Net debt?",
        "Net debt was EUR 14.0 million at the end of 2024 and EUR 11.4 million at the end of 2025.",
    ),
    (
        ["annual.pdf"],
        "Quote outlook",
        "The report says: \"management expects revenue growth of 8% to 10% in 2026\" (page 5).",
    ),
    (
        ["lease.docx"],
        "Rent?",
        "Rent is EGP 45,000 a month, or EGP 540,000 in the first year. It rises by 8% each year, so the second year costs EGP 583,200.",
    ),
    (["lease.docx"], "When does it end?", "The term is five years from 1 March 2025, so it ends on 28 February 2030."),
    (["lease.docx"], "When does it end?", "5 years from 1 March 2025 is 1 March 2030."),
    (["lease.docx"], "Deposit?", "The deposit is EGP 90,000, which is two months of rent."),
    (["lease.docx"], "Deposit back?", "The deposit comes back within 30 days after the lease ends, by 30 March 2030."),
    (["lease.docx"], "Late?", "Late rent carries a charge of 2% per week, about 8.7% a month."),
    (["lease.docx"], "Late?", "A payment that is 3 weeks late costs EGP 2,700 extra."),
    (
        ["lease.docx"],
        "Notice?",
        "You can leave on 90 days' written notice after the first year, so not before 1 March 2026.",
    ),
    (["lease.docx"], "Notice?", "The notice is about three months (90 days)."),
    (["lease.docx"], "In dollars at 50?", "At 50 EGP to the dollar, rent is USD 900 a month."),
    (
        ["lease.docx"],
        "Email the landlord",
        "Dear Hany,\n\nWe would like to renew for 3 years. Could we agree on EGP 42,000 a month and a rise of 6% each year?\n\nBest regards",
    ),
    (
        ["lease.docx"],
        "Is it a good deal?",
        "EGP 45,000 a month is typical for Maadi, where cafes pay EGP 40,000 to 60,000.",
    ),
    (
        ["lease.docx"],
        "Who insures?",
        "The landlord insures the building. The lease does not mention contents insurance.",
    ),
    (["lease.docx"], "Total over term?", "Over the five years you pay EGP 3,168,000 in rent."),
    (["rechnung.docx"], "Total?", "The total is EUR 5,057.50: EUR 4,250.00 plus 19% VAT of EUR 807.50."),
    (["rechnung.docx"], "Gesamtbetrag?", "Der Gesamtbetrag ist 5.057,50 EUR, davon 807,50 EUR MwSt."),
    (
        ["rechnung.docx"],
        "Table please",
        "| Posten | Betrag |\n|---|---|\n| Zwischensumme | 4.250,00 EUR |\n| MwSt. | 807,50 EUR |\n| Total | 5.057,50 EUR |",
    ),
    (["rechnung.docx"], "Due?", "It is due within 14 days of 12 March 2025, on 26 March 2025."),
    (["تقرير.txt"], "كم الإيرادات؟", "بلغت الإيرادات ١٢٫٥ مليون جنيه في عام 2025، بزيادة ٢٥٪ عن عام 2024."),
    (["تقرير.txt"], "متى ينتهي العقد؟", "ينتهي العقد في 28 فبراير 2028."),
    (["تقرير.txt"], "In English", "Revenue was EGP 12.5 million in 2025, and the company has 320 employees."),
    ([], "loan", "Monthly payment = 100,000 × 0.01 / (1 − 1.01^-12) = 8,884.88"),
    ([], "tip", "15% of 80 = 12, so pay 92."),
    ([], "tip", "80 × 15% = 12. 80 + 12 = 92."),
    ([], "avg", "(80 + 90 + 100) / 3 = 90"),
    ([], "vat", "1,000 / 1.14 = 877.19, so the VAT is 1,000 - 877.19 = 122.81."),
    ([], "time", "90 minutes + 45 minutes = 2 hours 15 minutes"),
    ([], "fx", "EUR 100 = USD 108 at today's rate of 1.08."),
    ([], "units", "1 kg = 2.2 lb, so 70 kg = 154 lb."),
    ([], "algebra", "2x + 3 = 11, so x = 4."),
    ([], "code", "Set `a = 5 + 3` and x = 7."),
    (
        [],
        "budget",
        "| Item | Cost |\n|---|---|\n| Venue | $400 |\n| Food | $900 |\n| Music | $200 |\n| Total | $1,500 |",
    ),
    (
        [],
        "budget",
        "| Item | Low | High |\n|---|---|---|\n| Venue | $300-400 | $500 |\n| Food | $700 | $900 |\n| Total | $1,000-1,100 | $1,400 |",
    ),
    (
        [],
        "pl",
        "| Line | EGP |\n|---|---|\n| Revenue | 1,000 |\n| Less: costs | 600 |\n| Less: tax | 90 |\n| Total | 310 |",
    ),
    (
        [],
        "pl",
        "| Line | EGP |\n|---|---|\n| Sales | 1,000 |\n| Refunds | (50) |\n| Shipping | 80 |\n| Total | 1,030 |",
    ),
    ([], "hours", "| Day | Hours |\n|---|---|\n| Mon | 7.5 |\n| Tue | 8.25 |\n| Wed | 6 |\n| Total hours | 21.75 |"),
    (
        [],
        "scores",
        "| Team | Played | Points | Win rate |\n|---|---|---|---|\n| A | 10 | 24 | 80% |\n| B | 10 | 12 | 40% |\n| Total | 20 | 36 | 60% |",
    ),
    ([], "quote", "As Churchill said: \"We shall fight on the beaches, we shall never surrender.\""),
    ([], "date", "Christmas 2026 falls on Friday, 25 December 2026."),
    ([], "date", "Let's meet on Tuesday 6 January 2026 or Wed, 7 January 2026."),
    ([], "history", "World War II ended on 2 September 1945, a Sunday."),
    ([], "population", "Egypt has about 110 million people and an area of 1,010,408 km2."),
    ([], "link", "You can read more in the docs: https://docs.python.org/3/library/csv.html"),
    ([], "interest", "At 5% a year, $1,000 grows to $1,628.89 in 10 years."),
    ([], "grow", "It went from 40 to 50, up 25%."),
    ([], "grow", "Sales fell from $1.2m to $0.9m, a drop of 25%."),
    ([], "split", "Rent 40% + food 30% + rest 30% = 100%"),
    ([], "approx", "365 / 7 ≈ 52.1 weeks"),
    ([], "approx", "3 x 33 = 99, about 100."),
    ([], "equation", "E = mc², and F = m × a = 5 × 2 = 10 N."),
    ([], "range", "24 = 4 × 6 = 3 × 8"),
]
WRONG = [
    ([c], "Total revenue?", f"Total revenue was EGP {m(tot+90000)}."),
    (
        [c],
        "Revenue by region?",
        f"Cairo made {m(by['Cairo']+7000)}, Giza {m(by['Giza'])} and Alexandria {m(by['Alexandria'])}.",
    ),
    (
        [c],
        "Revenue by region?",
        f"| Region | Revenue |\n|---|---|\n| Cairo | {m(by['Giza'])} |\n| Giza | {m(by['Giza'])} |\n| Alexandria | {m(by['Alexandria'])} |",
    ),
    ([c], "How many regions?", "The file has 5 regions."),
    (["pl.xlsx"], "EBITDA?", "EBITDA was EGP 239.6 million in 2025."),
    (["pl.xlsx"], "Growth?", "Revenue grew from 955.0m to 1,102.3m, up 25.4%."),
    (["hr.xlsx"], "Sara?", "Sara Nabil earns EGP 14,000 a month."),
    (["annual.pdf"], "Employees?", "The group employs 1,210 people."),
    (["annual.pdf"], "Capex?", "Capital expenditure was EUR 1.3 million."),
    (["annual.pdf"], "Dividend?", "The dividend is EUR 0.22 per share, payable on 15 July 2026."),
    (["annual.pdf"], "margin?", "Gross margin was 35.8%."),
    (["lease.docx"], "Rent?", "Rent is USD 45,000 a month."),
    (["lease.docx"], "Rent?", "Rent is EGP 45,000 a year."),
    (["lease.docx"], "Late?", "Late rent carries a charge of 2% per month."),
    (["lease.docx"], "Deposit?", "The tenant pays a deposit of EGP 80,000."),
    (["lease.docx"], "Notice?", "Either party may end the lease on 60 days' written notice."),
    (["تقرير.txt"], "كم الإيرادات؟", "بلغت إيرادات الشركة ١٥٫٢ مليون جنيه في عام 2025."),
    ([], "", "15% of 80 = 14."),
    ([], "", "(80 + 90 + 100) / 3 = 95"),
]


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    root = tmp_path_factory.mktemp("files")
    for n, made in F.items():
        made(root / n) if callable(made) else (root / n).write_text(made, encoding="utf-8")
    return root


def look(root, files, ask, reply):
    """The findings for a reply to a question about these files, each read with the tool in this turn."""
    from meshpool_harness import docread

    msgs = [{"role": "user", "content": ask + " " + " ".join(files)}]
    for i, n in enumerate(files):
        out = (
            (root / n).read_text(encoding="utf-8")[:3000] if n.endswith((".csv", ".txt")) else docread.extract(root / n)
        )
        msgs += [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": f"c{i}",
                        "function": {
                            "name": "mcp__meshpool-office__read_document",
                            "arguments": json.dumps({"path": n}),
                        },
                    }
                ],
            },
            {"role": "tool", "tool_call_id": f"c{i}", "content": out},
        ]
    agent = types.SimpleNamespace(
        root=root, messages=[*msgs, {"role": "assistant", "content": reply}], ws=types.SimpleNamespace(turn_files=set())
    )
    return R.findings(agent, {"msg0": 0, "t0": time.time() + 5}, reply)


@pytest.mark.parametrize("files,ask,reply", RIGHT, ids=range(len(RIGHT)))
def test_a_right_answer_is_left_alone(folder, files, ask, reply):
    assert [f.told for f in look(folder, files, ask, reply)] == []


@pytest.mark.parametrize("files,ask,reply", WRONG, ids=range(len(WRONG)))
def test_a_wrong_answer_is_named(folder, files, ask, reply):
    assert look(folder, files, ask, reply), reply


def test_a_file_too_long_to_hold_is_not_judged_by_its_start(tmp_path):
    (tmp_path / "big.csv").write_text(
        "region,revenue\n" + "".join(f"R{i % 40},{i % 97}\n" for i in range(E.MAX_ROWS + 5000))
    )
    total = sum(i % 97 for i in range(E.MAX_ROWS + 5000))
    assert look(tmp_path, ["big.csv"], "total?", f"Total revenue is {total:,}.") == []


def test_a_workbook_whose_formulas_were_never_counted_is_not_judged(tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    for row in (["Item", "Cost"], ["Rent", 400], ["Food", "=B2*2"], ["Music", 100]):
        wb.active.append(row)
    wb.save(tmp_path / "party.xlsx")
    assert look(tmp_path, ["party.xlsx"], "total?", "The total cost is 1,300.") == []


def test_the_plain_line_is_in_the_language_of_the_reply():
    said = R._in_arabic("sales.csv gives EGP 134,900 for North, not EGP 120,500.")
    assert "وليس" in said and "gives" not in said and "134,900" in said
