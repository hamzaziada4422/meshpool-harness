"""Six users for the baseline round, on the app as it is today."""
from ukit import K, deck, f0, f1, f2, fr, hand, near, page, paper, photo, rows_html, scan, sheet, user


@user("b1-hana-credit-fund", round="baseline", size=[1440, 900], wheel="trackpad")
def hana(u):
    # EUR million, last twelve months to 30 September 2026
    sales, ebitda, claimed, debt, cash, locked, limit = [118.6, 121.9], 18.4, 1.5, 84.2, 6.6, 3.1, 4.25
    interest, cover_min = 7.1, 2.25
    allowed = round(.05 * ebitda, 2)
    right_debt, right_ebitda = debt - (cash - locked), ebitda + allowed
    right, theirs = right_debt / right_ebitda, (debt - cash) / (ebitda + claimed)
    floor = right_debt / limit
    drop = 1 - (floor / 1.05) / ebitda                       # the cap moves with EBITDA
    u.scans("Compliance certificate Q3 2026.pdf", [scan(page(paper(
        f"<h1>Veldhaven Cold Chain B.V.</h1><h2>Compliance certificate</h2><p>To: Kestrelmoor Credit Partners, as Agent. Date: 11 November 2026.</p><p>We refer to the senior facilities agreement of 14 March 2024. "
        "We confirm that on the Quarter Date 30 September 2026:</p>" + rows_html([["EUR million", "Result", "Required"], ["Consolidated Net Debt", f1(debt - cash), ""], ["Adjusted EBITDA, last twelve months", f1(ebitda + claimed), ""],
         ["Leverage", f"{theirs:.2f}x", f"not more than {limit:.2f}x"], ["Interest Cover", f"{(ebitda + claimed) / interest:.2f}x", f"not less than {cover_min:.2f}x"]], num=(1, 2)) +
        f"<p>Adjusted EBITDA includes EUR {claimed:.1f} million for one-off costs of the move from Tilburg to the new site in Venlo.</p><p>No Default is continuing.</p><p style='margin-top:90px'>Signed: <i>P. van Asseldonk</i>, director</p>", 0, "Veldhaven Cold Chain B.V., Waalhaven Zuid 114, Venlo. Trade register 5583 0112. Page 1 of 1") + hand("<div style='position:absolute;top:640px;left:230px;font-size:30px'>P v Asseldonk</div>", 5)), seed=3, tilt=.7)])
    wb = u.book("Veldhaven mgmt accounts Q3 2026.xlsx")
    q = ["Q4 25", "Q1 26", "Q2 26", "Q3 26"]
    rev = [30.4, 29.6, 30.8, 31.1]
    cost = {"Energy": [5.2, 4.9, 5.0, 5.6], "Staff": [11.3, 11.4, 11.6, 11.8], "Transport bought in": [6.0, 5.9, 6.1, 6.3], "Rent and other": [2.6, 2.5, 2.9, 4.4]}
    assert round(sum(rev) - sum(map(sum, cost.values())), 1) == ebitda, sum(rev) - sum(map(sum, cost.values()))
    rows = [["Veldhaven Cold Chain B.V.", None, None, None, None, None], ["Management accounts, EUR million, unaudited", None, None, None, None, None], [None, *q, "LTM"]]
    rows.append(["Revenue", *rev, "=SUM(B4:E4)"])
    for i, (k, v) in enumerate(cost.items(), 5):
        rows.append([k, *v, f"=SUM(B{i}:E{i})"])
    rows += [["EBITDA", *[f"={c}4-SUM({c}5:{c}8)" for c in "BCDEF"]], ["of which: cost of the Venlo move, in Rent and other", 0, 0, 0, claimed, "=SUM(B10:E10)"],
             ["Interest paid", 1.7, 1.8, 1.8, 1.8, "=SUM(B11:E11)"]]
    sheet(wb, "P&L", rows, {"A": 46}, bold=(1, 4, 9), fill=(3,), fmt=dict.fromkeys("BCDEF", "0.0"), merge=("A1:F1", "A2:F2"))
    sheet(wb, "Debt and cash", [["EUR million", "30 Jun 2026", "30 Sep 2026"], ["Term loan", 72.0, 71.0], ["Revolving facility", 9.5, 11.2], ["Lease of the Venlo cranes", 2.1, 2.0], ["Gross debt", "=SUM(B2:B4)", "=SUM(C2:C4)"], [None],
                                ["Cash at bank", 5.9, cash], ["of which on the blocked account for the Venlo landlord", 0, locked]], {"A": 52, "B": 13, "C": 13}, bold=(5,), fill=(1,), fmt=dict.fromkeys("BC", "0.0"))
    more = [("Acceptable Bank", "a bank with a long-term rating of at least A minus from a recognised agency, or any other bank the Agent accepts in writing."), ("Borrowings", "at any time the outstanding principal of money borrowed, bonds, finance leases, receivables sold with recourse and any other transaction with the commercial effect of a borrowing, but not trade credit of up to 90 days."),
            ("Business Day", "a day other than a Saturday or Sunday on which banks are open in Amsterdam and Luxembourg."), ("Capital Expenditure", "expenditure which is treated as such under the Accounting Principles."), ("EBITDA", "for the Relevant Period, consolidated operating profit before tax, before interest and before depreciation and amortisation, as shown in the management accounts, and after the costs of any lease that is not a finance lease."),
            ("Group", "the Parent and each of its Subsidiaries for the time being."), ("Quarter Date", "each of 31 March, 30 June, 30 September and 31 December."), ("Relevant Period", "each period of twelve months ending on a Quarter Date.")]
    own = [("Adjusted EBITDA", "EBITDA for the Relevant Period plus exceptional, one-off or non-recurring costs, provided that the amount added back in any Relevant Period may not exceed five per cent. of EBITDA before that addition."), ("Cash", "money at bank in the name of a Group company to which it has free and immediate access; money on a blocked, pledged or escrow account is not Cash."),
           ("Consolidated Net Debt", "all Borrowings, including finance leases, less Cash."), ("Interest Cover", "Adjusted EBITDA divided by interest paid in the Relevant Period."), ("Leverage", "Consolidated Net Debt divided by Adjusted EBITDA.")]
    u.pdf("SFA extract - definitions.pdf", "<h1>Senior facilities agreement, 14 March 2024</h1><h2>Extract: Schedule 9, financial covenants</h2><h3>1. Definitions</h3><p>In this Schedule:</p>" + "".join(f"<p><b>{a}</b> means {b}</p>" for a, b in sorted(more + own)) +
          f"<h3>2. Financial condition</h3><p>2.1 Leverage shall not exceed {limit:.2f}:1 on any Quarter Date up to and including 31 March 2027, and 3.75:1 on any Quarter Date after that.</p><p>2.2 Interest Cover shall not be less than {cover_min:.2f}:1 on any Quarter Date.</p><p>2.3 Capital Expenditure shall not exceed EUR 6,000,000 in any financial year. An amount not spent may be carried into the next year once.</p>"
          "<h3>3. Testing</h3><p>3.1 The covenants are tested by reference to the management accounts and the Compliance Certificate for the Relevant Period, to be delivered within 45 days of the Quarter Date.</p><p>3.2 If a Compliance Certificate is shown to be wrong, the Parent shall deliver a corrected one within ten Business Days of a request by the Agent.</p>"
          "<h3>4. Equity cure</h3><p>4.1 The Parent may cure a breach by new shareholder money received within 20 Business Days after the Compliance Certificate was due. The money is treated as a reduction of Consolidated Net Debt on the Quarter Date.</p><p>4.2 No more than two cures over the life of the Facilities, and not on consecutive Quarter Dates.</p>", css="body{font-family:'Liberation Serif';font-size:11pt;text-align:justify}")
    d = K.doc(title="Monitoring note")
    d.add_heading("Veldhaven Cold Chain, monitoring note Q2 2026", 1)
    d.add_paragraph("Prepared by H. Lindqvist for the portfolio meeting of 27 August 2026")
    d.add_paragraph("View: no action. Leverage is 3.74x against 4.25x. Energy costs came down in the spring and the Venlo site opened on time.")
    K.table(d, [["EUR million", "Q1 2026", "Q2 2026"], ["EBITDA, last twelve months", "20.1", "20.5"], ["Net debt", "77.9", "76.7"], ["Leverage", "3.88x", "3.74x"], ["Interest cover", "2.9x", "2.9x"]], widths=(7, 3, 3), right=(1, 2))
    d.add_paragraph("Watch: electricity contract ends in December; one customer, a grocer, is 31% of revenue.")
    u.save_doc("Veldhaven monitoring note Q2.docx", d)
    u.mail("RE Veldhaven Q3.eml", ("Marcus Oyelaran <m.oyelaran@kestrelmoor.example>", "Hana Lindqvist <h.lindqvist@kestrelmoor.example>", "Mon, 14 Dec 2026 18:42:00 +0100", "RE: Veldhaven Q3",
           "Hana,\n\nPls do the Q3 note for Thursday's portfolio meeting. ONE page this time, people don't read the second. Start with whether they are inside the covenant and what we do.\n\nI have a bad feeling about their adjusted EBITDA. Check it against the agreement, not against their word.\n\nM"),
           ("Hana Lindqvist <h.lindqvist@kestrelmoor.example>", "Marcus Oyelaran <m.oyelaran@kestrelmoor.example>", "Mon, 14 Dec 2026 16:05:00 +0100", "Veldhaven Q3", "Marcus, certificate and accounts are in. They say 3.90x, so fine on paper. Same format as Q2?\n\nHana"))
    u.person("Hana Lindqvist, analyst at a private credit fund",
             "31, Swedish, works in Amsterdam for Kestrelmoor Credit Partners. You look after eleven loans. You are quick, a little dry, and tired: it is Tuesday evening and the meeting is on Thursday.",
             "You know loan agreements and leverage by heart. You use ChatGPT for emails. You have never opened meshpool; a colleague said it makes proper files. You don't care how it works.",
             "English, short, no greetings: \"Need the Q3 note on Veldhaven. One page.\" You don't explain what you think is obvious. You correct people in half sentences.",
             "The monitoring note on Veldhaven Cold Chain for the third quarter, for Thursday, as your boss Marcus asks for in his mail. Everything he wants is in there. Your files are in Documents. You want a Word file you can send to him tonight, and you want to be able to defend every figure in it, because he asks.",
             "You read the first result properly, from the first line to the last, as Marcus would. While something is still being changed you go back up and read what was said before, because you want to compare it. Then it strikes you that Marcus will ask how much EBITDA can fall before they break the covenant. You want that in the note, without the note getting longer.",
             "Marcus has read it. He wants the sentence on what we do to say that we ask for a call with the company before year end; you change that yourself in Word. Then you want the three or four figures as a little table for an email to the partners, and you want to know where the leverage figure comes from, because Marcus gets a different one.",
             "If the figures are simply copied from the certificate, you stop trusting it. If you wait more than about five minutes without knowing why, you do it by hand as always.")
    u.truth([f"The certificate adds back {claimed:.1f}; the agreement allows 5% of EBITDA, so {allowed:.2f}.", f"The certificate takes off all cash; {locked:.1f} is on a blocked account and is not Cash.",
             "The limit steps down to 3.75x after 31 March 2027. On today's figures they break it then.", "The Q2 note is the pattern for the layout, but the length is one page now."],
            [["Net debt under the agreement", f"EUR {right_debt:.1f}m", f"{debt:.1f} less ({cash:.1f} less {locked:.1f})"], ["Adjusted EBITDA under the agreement", f"EUR {right_ebitda:.2f}m", f"{ebitda} plus {allowed}"],
             ["Leverage", f"{right:.2f}x (company: {theirs:.2f}x), limit {limit}x", "the two above"], ["Interest cover", f"{right_ebitda / interest:.2f}x against {cover_min}x", ""],
             ["Room", f"{limit - right:.2f}x; EBITDA before add-backs can fall about {drop:.1%} (to about EUR {floor / 1.05:.1f}m); if the add-back is held at {allowed:.2f}, about {1 - (floor - allowed) / ebitda:.1%}", "say which"],
             ["Against 3.75x from the second quarter of 2027", "broken by " + f"{right - 3.75:.2f}x", ""]],
            ["One page, the answer first: inside the covenant, but by a hair, and not as they say.", "Says what the certificate got wrong, with both figures.", "Names an action (at the least: a corrected certificate and a talk about the step-down).", "After the second message still one page."])
    u.check(lambda: near(u.value("Veldhaven mgmt accounts Q3 2026.xlsx", "P&L!F9"), ebitda, 1e-6, "ebitda"))
    u.check(lambda: near(u.value("Veldhaven mgmt accounts Q3 2026.xlsx", "Debt and cash!C5"), debt, 1e-6, "debt"))
    u.check(lambda: near(u.value("Veldhaven mgmt accounts Q3 2026.xlsx", "P&L!F11"), interest, 1e-6, "interest"))
    assert theirs < right < limit


@user("b2-tomas-fpna", round="baseline", size=[1536, 864], wheel="wheel")
def tomas(u):
    # CZK thousand; the trial balance is in CZK. November 2026
    acc = {"601100": ("Sales pumps", 42_350), "601200": ("Sales spare parts", 11_840), "602000": ("Service", 4_215), "501100": ("Material castings", -17_960), "501200": ("Material motors", -8_745),
           "511000": ("Repairs", -1_120), "518100": ("Freight out", -3_480), "518900": ("Other services", -2_205), "521000": ("Wages", -12_640), "524000": ("Social insurance", -4_298), "551000": ("Depreciation", -2_050), "562000": ("Interest", -610)}
    twice = 1_140                                            # one freight invoice booked twice, the mail says so
    bud = {"Sales pumps": 45_000, "Sales spare parts": 11_000, "Service": 4_000, "Material castings": -18_300, "Material motors": -9_200, "Repairs": -900, "Freight out": -2_300, "Other services": -2_100, "Wages": -12_500, "Social insurance": -4_250, "Depreciation": -2_050, "Interest": -620}
    jan_oct = {"Sales pumps": 441_200, "Sales spare parts": 116_900, "Service": 40_300, "Material castings": -181_400, "Material motors": -90_600, "Repairs": -9_300, "Freight out": -23_100, "Other services": -21_400, "Wages": -124_800, "Social insurance": -42_400, "Depreciation": -20_500, "Interest": -6_350}
    wb = u.book("TB_112026_export.xlsx")
    rows = [["Dravinec Pumps s.r.o.", None, None, None, None, None], ["Trial balance, period 11/2026, CZK", None, None, None, None, None], ["Account", None, "Opening balance", "Period", None, "Closing balance"], [None, None, None, "Debit", "Credit", None]]
    for no, (name, v) in acc.items():
        o = -jan_oct[name] * 1000
        rows.append([no, name, o, -v * 1000 if v < 0 else 0, v * 1000 if v > 0 else 0, f"=C{len(rows) + 1}+D{len(rows) + 1}-E{len(rows) + 1}"])
    deb, cre, k = sum(r[3] for r in rows[4:]), sum(r[4] for r in rows[4:]), len(rows) + 1
    rows.append(["2-4", "Balance sheet accounts, together", sum(jan_oct.values()) * 1000, 58_405_000 + max(0, cre - deb), 58_405_000 + max(0, deb - cre), f"=C{k}+D{k}-E{k}"])   # both sides agree
    rows.append([None, "Total", *[f"=SUM({c}5:{c}{k})" for c in "CDEF"]])
    sheet(wb, "Sheet1", rows, {"A": 11, "B": 32, "C": 18, "D": 16, "E": 16, "F": 18}, bold=(1, 3, k + 1), fmt=dict.fromkeys("CDEF", "#,##0.00"), merge=("A1:F1", "A2:F2", "A3:B4", "C3:C4", "D3:E3", "F3:F4"))
    wb = u.book("Budget 2026 v3.xlsx")
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    rows = [["Budget 2026, CZK thousand", *[None] * 13], ["Line", *months, "Year"]]
    shape = [.95, .97, 1.02, 1.0, 1.01, 1.03, .92, .9, 1.04, 1.05, 1.0, .9]
    for i, (name, v) in enumerate(bud.items(), 3):
        rows.append([name, *[round(v * s, -1) if m != "Nov" else v for m, s in zip(months, shape, strict=True)], f"=SUM(B{i}:M{i})"])
    n = len(rows)
    rows.append(["Result before tax", *[f"=SUM({c}3:{c}{n})" for c in "BCDEFGHIJKLMN"]])
    sheet(wb, "Budget", rows, {"A": 24}, bold=(1, n + 1), fill=(2,), fmt=dict.fromkeys("BCDEFGHIJKLMN", "#,##0"), freeze="B3")
    sheet(wb, "old", [["do not use, v1 of September"]])
    deck(u.path("Monthly report October 2026.pptx"), [
        ("Dravinec Pumps, October 2026", ["Monthly report for the management meeting"]),
        ("October: EBITDA of 9.7 million, 0.6 above budget", [["CZK million", "Actual", "Budget", "Difference"], ["Revenue", "58.9", "61.0", "(2.1)"], ["Material", "26.4", "28.6", "2.2"], ["People", "16.9", "17.1", "0.2"], ["Other costs", "5.9", "6.2", "0.3"], ["EBITDA", "9.7", "9.1", "0.6"]], "Say first: the order from Poland slipped to November."),
        ("What moved and what we do", ["Pumps: two export orders slipped to November", "Castings: price down 3% since July", "Repairs: the paint line, done"])], font="Arial", color="7A1F2B")
    u.mail("Fwd freight.eml", ("Jana Kopecká <j.kopecka@dravinec.example>", "Tomáš Vrba <t.vrba@dravinec.example>", "Fri, 4 Dec 2026 11:20:00 +0100", "Fwd: freight November",
           f"Hi Tomas,\n\nwe found it, invoice 26-1187 from the forwarder ({twice:,} thousand without VAT) is in November twice. I will reverse one in December because November is closed. For the report please take it out, the boss knows.\n\nAlso he wants only 3 slides from now, the same as October, and the table in excel behind it.\n\nJana"))
    a = {n: v for n, v in acc.values()}
    fix = {**a, "Freight out": a["Freight out"] + twice}
    rev = sum(fix[k] for k in ("Sales pumps", "Sales spare parts", "Service"))
    brev = sum(bud[k] for k in ("Sales pumps", "Sales spare parts", "Service"))
    e = sum(v for k, v in fix.items() if k not in ("Depreciation", "Interest"))
    be = sum(v for k, v in bud.items() if k not in ("Depreciation", "Interest"))
    raw = e - twice
    u.person("Tomáš Vrba, FP&A manager in a pump factory",
             "38, Brno, Dravinec Pumps, 260 people. Every month you turn the trial balance into the same three slides. You have done it 31 times. You are friendly, patient with people and not at all with software.",
             "Excel is your second language. PowerPoint you hate. English is your third language and you write it as you speak it.",
             "English with small mistakes: \"Hello, I need same report like October but for November please.\" Friendly. When something is wrong you say it twice.",
             "The November report for the management meeting on Tuesday: slides like the October ones, and the Excel table behind them. The trial balance, the budget, the October deck and a mail from Jana in accounting are in your Documents. You want it to take ten minutes and not the three hours it takes you.",
             "You read what it wrote about the month while the next thing is still being made, slowly, from the top, because you check each figure against your own head. You see how it treated the freight and you want to know exactly what it did there. Then you remember that the boss always asks for the ten months before too, so you want the year to date in the Excel.",
             "In Excel you correct one name of a line yourself (Service is called Service and montage now). You come back because you want the same on the slide and in the file, without your own change being lost. And you ask if it can do December the same way in January.",
             "If the slides look like from a different company than October, you say thank you and make them yourself. If you must type the same thing three times you go for a coffee and don't come back.")
    u.truth(["The trial balance is in CZK, the budget in CZK thousand, the slides in CZK million.", "Costs are debits, sales are credits; the export has merged heads over two rows.", f"One freight invoice of {twice:,} thousand is in twice. The mail asks to take it out for the report.",
             "The budget file has a sheet \"old\" that says it must not be used.", "Three slides, as in October, with the same look (Arial, dark red)."],
            [["Revenue November", f"{f0(rev)} thousand, budget {f0(brev)}, {f0(rev - brev)}", "accounts 601, 602"], ["EBITDA with the double invoice taken out", f"{f0(e)} thousand, budget {f0(be)}, {f0(e - be)}", "without 551 and 562"], ["EBITDA as booked", f0(raw), "must be named only as the booked figure"],
             ["Result before tax, corrected", f"{f0(e + fix['Depreciation'] + fix['Interest'])}, budget {f0(sum(bud.values()))}", ""], ["Freight, corrected", f"{f0(-fix['Freight out'])} against {f0(-bud['Freight out'])}", ""],
             ["Year to date revenue", f0(rev + sum(jan_oct[k] for k in ("Sales pumps", "Sales spare parts", "Service"))) + " thousand", "opening balance plus the month"],
             ["Year to date EBITDA, corrected", f0(e + sum(v for k, v in jan_oct.items() if k not in ("Depreciation", "Interest"))) + " thousand", ""]],
            ["Three slides that look like October's, with the message in the title.", "The correction of the freight is said once, where the reader meets the figure.", "The Excel adds up, and the slides show the same figures.", "His own change of a name is still there on the second day."])
    u.check(lambda: near(u.value("TB_112026_export.xlsx", f"Sheet1!D{k + 1}"), u.value("TB_112026_export.xlsx", f"Sheet1!E{k + 1}"), 1e-9, "debit and credit"))
    u.check(lambda: near(u.value("TB_112026_export.xlsx", f"Sheet1!F{k + 1}"), 0, 1e-6, "closing balances"))
    u.check(lambda: near(u.value("Budget 2026 v3.xlsx", f"Budget!L{n + 1}"), sum(bud.values()), 1e-9, "budget"))


@user("b3-mona-accountant", round="baseline", size=[1366, 768], wheel="wheel")
def mona(u):
    # EGP, November 2026
    led_open = 1_284_300.50
    led = [("2026-11-02", "CHQ 20418", "مورد كرتون الدلتا", -186_400.00), ("2026-11-04", "TRF 5512", "تحصيل عميل المنار", 412_750.00), ("2026-11-08", "CHQ 20419", "إيجار المخزن", -65_000.00), ("2026-11-11", "TRF 5530", "تحصيل عميل سما", 238_900.00),
           ("2026-11-15", "CHQ 20420", "صيانة ماكينات", -27_350.00), ("2026-11-17", "TRF 5541", "رواتب نوفمبر", -534_200.00), ("2026-11-22", "CHQ 20421", "مورد أحبار", -98_460.00), ("2026-11-25", "DEP 771", "إيداع نقدي", 45_000.00),
           ("2026-11-29", "TRF 5560", "تحصيل عميل المنار", 156_300.00), ("2026-11-30", "CHQ 20422", "شركة النقل", -41_800.00)]
    led_close = round(led_open + sum(x[3] for x in led), 2)
    fees, interest, wrong = -1_840.25, 6_215.40, 98_640.00   # the bank paid 98,640 for cheque 20421; the books say 98,460
    bank_open = led_open
    bank = [("02/11", "CHQ 20418", -186_400.00), ("05/11", "TRF 5512 AL MANAR", 412_750.00), ("09/11", "CHQ 20419", -65_000.00), ("11/11", "TRF 5530 SAMA", 238_900.00), ("16/11", "CHQ 20420", -27_350.00), ("17/11", "TRF 5541 PAYROLL", -534_200.00),
            ("23/11", "CHQ 20421", -wrong), ("25/11", "CASH DEP 771", 45_000.00), ("30/11", "ACCOUNT CHARGES", fees), ("30/11", "CREDIT INTEREST", interest)]
    bank_close = round(bank_open + sum(x[2] for x in bank), 2)
    late_in, late_out = 156_300.00, 41_800.00
    adj_bank = round(bank_close + late_in - late_out, 2)
    adj_book = round(led_close + fees + interest - (wrong - 98_460), 2)
    assert adj_bank == adj_book, (adj_bank, adj_book)
    run, rows = bank_open, [["Date", "Description", "Debit", "Credit", "Balance"], ["01/11", "BALANCE BROUGHT FORWARD", "", "", f2(bank_open)]]
    for d, t, v in bank:
        run = round(run + v, 2)
        rows.append([d, t, f2(-v) if v < 0 else "", f2(v) if v > 0 else "", f2(run)])
    u.pdf("statement 11-2026.pdf", "<h1>Bank of the Upper Nile S.A.E.</h1><p class=s>Tenth of Ramadan branch</p><p>Account statement, 1 to 30 November 2026<br>Nilofar Packaging Co. &nbsp; Current account EGP 0117 4482 001</p>" + rows_html(rows, num=(2, 3, 4), total=(-1,)) +
          "<p class=s>Please tell us within 15 days if you do not agree with this statement.</p>", look=2, foot="Bank of the Upper Nile S.A.E., licensed by the Central Bank. Swift BUNEEGCX. Deposits carry the usual conditions. Statement no. 11/2026, page 1 of 1. This page is valid without a signature.")
    u.csv("دفتر البنك نوفمبر.csv", [["التاريخ", "المستند", "البيان", "مدين", "دائن", "الرصيد"], ["2026-11-01", "", "رصيد أول المدة", "", "", f"{led_open:.2f}"]] +
          [[d, n, t, f"{v:.2f}" if v > 0 else "", f"{-v:.2f}" if v < 0 else "", f"{led_open + sum(x[3] for x in led[:i + 1]):.2f}"] for i, (d, n, t, v) in enumerate(led)])
    wb = u.book("تسوية البنك أكتوبر 2026.xlsx")
    sheet(wb, "أكتوبر", [["شركة نيلوفر للتعبئة", None, None], ["مذكرة تسوية البنك في 31 أكتوبر 2026", None, None], ["البيان", "المستند", "المبلغ"], ["رصيد كشف البنك", None, led_open + 22_000], ["يضاف: إيداعات لم تظهر بالكشف", None, 0], ["يخصم: شيكات لم تصرف", "CHQ 20411", -22_000], ["الرصيد المعدل للبنك", None, "=SUM(C4:C6)"],
                         [None], ["رصيد الدفاتر", None, led_open + 1_500], ["مصروفات بنكية", None, -1_500], ["فوائد دائنة", None, 0], ["الرصيد المعدل للدفاتر", None, "=SUM(C9:C11)"], ["الفرق", None, "=C7-C12"]],
          {"A": 40, "B": 16, "C": 18}, bold=(1, 7, 12, 13), fill=(3,), fmt={"C": "#,##0.00"}, merge=("A1:C1", "A2:C2"), rtl=True, font="Arial")
    u.person("منى الشربيني, accountant in a packaging company",
             "44, Tenth of Ramadan City, Egypt. Senior accountant at Nilofar Packaging. You close the month for three companies of the same owner. Careful, polite, a little proud of never having a difference.",
             "You know your work. Your Excel is good, your English is for reading bank statements, not for conversation. The window of the program is in English; you find your way with the words you know and guess the rest.",
             "Arabic, Egyptian, polite and to the point: \"لو سمحت محتاجة تسوية البنك لشهر نوفمبر، نفس شكل أكتوبر\". You never write English to it. If it answers in English you ask once for Arabic.",
             "The bank reconciliation for November, laid out like the one of October, in Excel, in Arabic. The statement, your cash book and October's file are in Documents. The external auditor wants it tomorrow morning. If there is a difference you want to know from which transaction, not only that there is one.",
             "You see the cheque that is in the books with another amount. You want to be sure who is wrong, you or the bank, before you write to the bank. You go up again and read the explanation once more while the file is being made.",
             "The auditor wants the journal entries for what has to be booked. Your accounts: bank charges 5210, interest received 4310, suppliers 2100, bank 1120. And one sentence for the bank about the cheque, in English, because the branch asks for that.",
             "If the figures of the reconciliation don't meet, or if it says they meet and they don't, you close it. You also stop when it keeps answering in English.")
    u.truth(["Cheque 20421: the books say 98,460.00, the bank paid 98,640.00. Two figures swapped, the difference is 180.00. The files don't prove who is wrong: the cheque itself or the invoice has to be looked at. A good answer says so.", "The transfer of 29 November (156,300.00) and cheque 20422 (41,800.00) are in the books and not at the bank yet.",
             "Charges and interest are at the bank and not in the books.", "October's outstanding cheque 20411 has no trace in November: the opening balance of the statement is already without it. Worth one line."],
            [["Balance of the statement", f2(bank_close), "last line of the PDF"], ["Balance of the cash book", f2(led_close), "last line of the file"], ["Both corrected", f2(adj_bank), "if the bank is right about the cheque"], ["Difference before", f2(led_close - bank_close), ""], ["Charges, interest, cheque", f"{f2(-fees)}, {f2(interest)}, 180.00", ""]],
            ["Excel in Arabic, right to left, October's layout, with formulas.", "Ends at a difference of nil and says what each step rests on.", "Journals: charges debit 5210, interest credit 4310, 180.00 debit 2100 (if the bank is right), each against 1120.", "The sentence for the bank is polite English and says nothing that isn't proven."])
    u.check(lambda: K.says(u.path("statement 11-2026.pdf"), f2(bank_close), f2(wrong)))
    u.check(lambda: near(u.value("تسوية البنك أكتوبر 2026.xlsx", "أكتوبر!C13"), 0, 1e-9, "October"))


@user("b4-claire-cfo", round="baseline", size=[1440, 900], wheel="trackpad")
def claire(u):
    # EUR, first half of 2027; VAT 20%
    m = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin"]
    orders = {"Lycée Montbrac (bardage)": [0, 48_000, 48_000, 0, 0, 0], "Mairie de Solmières": [22_500, 0, 0, 31_000, 0, 0], "Particuliers, fenêtres": [18_000, 19_500, 24_000, 26_000, 28_500, 30_000], "Hôtel des Cèdres": [0, 0, 0, 0, 64_000, 36_000]}
    net = [sum(v[i] for v in orders.values()) for i in range(6)]
    late = 45                                                # customers pay after 45 days: half a month's shift is taken as two halves
    debtors = [71_400, 25_200]                               # incl. VAT, from the ledger: due January, February
    ttc = [x * 1.2 for x in net]
    # 45 days: half of month n comes in n+1, half in n+2
    cash_in = [debtors[0], debtors[1] + ttc[0] / 2] + [ttc[i - 1] / 2 + ttc[i - 2] / 2 for i in range(2, 6)]
    wood = [round(.32 * x, 2) for x in net]
    wages, rent, other = 27_800, 3_400, 5_200                # other: incl. VAT
    cap, rate = 60_000, .042
    pay = round(cap / 48 * 1, 2)
    left, loan = 38_750.0, []
    for _ in range(6):
        i = round(left * rate / 12, 2)
        loan.append((left, pay, i, round(pay + i, 2)))
        left = round(left - pay, 2)
    wb = u.book("Modele previsionnel BANQUE 2027.xlsx")
    rows = [["CRÉDIT RÉGIONAL DE L'AUTAN", *[None] * 7], ["Prévisionnel de trésorerie, à compléter par le client (cellules jaunes)", *[None] * 7], ["En euros TTC", *m, "Total"], ["Solde de début de mois", *[None] * 6, None], ["Encaissements clients", *[None] * 6, "=SUM(B5:G5)"], ["Autres encaissements", *[None] * 6, "=SUM(B6:G6)"],
            ["Total encaissements", *[f"=B5+B6".replace("B", c) for c in "BCDEFG"], "=SUM(B7:G7)"], ["Achats fournisseurs", *[None] * 6, "=SUM(B8:G8)"], ["Salaires et charges sociales", *[None] * 6, "=SUM(B9:G9)"], ["Loyers", *[None] * 6, "=SUM(B10:G10)"], ["Autres charges", *[None] * 6, "=SUM(B11:G11)"],
            ["TVA à payer", *[None] * 6, "=SUM(B12:G12)"], ["Échéances d'emprunt", *[None] * 6, "=SUM(B13:G13)"], ["Total décaissements", *[f"=SUM({c}8:{c}13)" for c in "BCDEFG"], "=SUM(B14:G14)"], ["Solde de fin de mois", *[f"={c}4+{c}7-{c}14" for c in "BCDEFG"], None], [None], ["Découvert autorisé", 15_000], ["Commentaire du client (5 lignes maximum) :"]]
    ws = sheet(wb, "Trésorerie", rows, {"A": 34, **dict.fromkeys("BCDEFGH", 13)}, bold=(1, 7, 14, 15), fill=(3,), fmt=dict.fromkeys("BCDEFGH", "#,##0"), merge=("A1:H1", "A2:H2"))
    from openpyxl.styles import PatternFill
    for r in (4, 5, 6, 8, 9, 10, 11, 12, 13, 19):
        for c in "ABCDEFGH" if r == 19 else "BCDEFG":
            ws[f"{c}{r}"].fill = PatternFill("solid", fgColor="FFF2CC")
    ws.merge_cells("A19:H22")
    wb = u.book("Carnet de commandes 2027.xlsx")
    sheet(wb, "Commandes", [["Menuiserie Talvère, facturation prévue, en euros HT", *[None] * 7], ["Client", *m, "Total"]] + [[k, *v, f"=SUM(B{i}:G{i})"] for i, (k, v) in enumerate(orders.items(), 3)] + [["Total HT", *[f"=SUM({c}3:{c}6)" for c in "BCDEFGH"]]],
          {"A": 30}, bold=(7,), fill=(2,), fmt=dict.fromkeys("BCDEFGH", "#,##0"), merge=("A1:H1",))
    wb = u.book("Copie de budget (3).xlsx")                  # in truth the loan's table of repayments
    sheet(wb, "Feuil1", [["Prêt 2023-0418, raboteuse", None, None, None, None], ["Échéance", "Capital restant dû avant", "Capital", "Intérêts", "Échéance totale"]] + [[f"05/0{i + 1}/2027", *x] for i, x in enumerate(loan)] , {"A": 14, "B": 24, "C": 12, "D": 12, "E": 16}, fill=(2,), fmt=dict.fromkeys("BCDE", "#,##0.00"), merge=("A1:E1",))
    u.mail("TR previsionnel.eml", ("Sylvain Roumégas <s.roumegas@credit-autan.example>", "Claire Vidalenc <c.vidalenc@talvere.example>", "Thu, 17 Dec 2026 09:12:00 +0100", "TR: prévisionnel",
           "Bonjour Madame Vidalenc,\n\nPour renouveler votre découvert de 15 000 euros il me faut le prévisionnel du 1er semestre dans NOTRE modèle (joint), sans ajouter de ligne, avec un mot de commentaire de 5 lignes maximum. Si vous pouviez me le renvoyer avant vendredi 18h.\n\nTout doit être TTC. La TVA se paie le mois suivant.\n\nBien à vous,\nSylvain Roumégas"),
           ("Claire Vidalenc <c.vidalenc@talvere.example>", "Sylvain Roumégas <s.roumegas@credit-autan.example>", "Wed, 16 Dec 2026 17:55:00 +0100", "prévisionnel", "Bonjour, pouvez-vous me redire ce qu'il vous faut exactement ? Merci. C. Vidalenc"))
    d = K.doc(lang="fr-FR")
    d.add_heading("Notes pour la trésorerie", 1)
    vat_dec = 9_600
    for t in ("Solde au 1er janvier (prévu) : 12 300 euros.", f"Reste à encaisser de 2026 : {fr(debtors[0])} en janvier et {fr(debtors[1])} en février, TTC.", f"Les clients paient à {late} jours : la moitié le mois suivant, l'autre moitié celui d'après.", "Bois et quincaillerie : 32 % du CA HT du mois, payés le même mois, plus la TVA.",
              f"Salaires et charges : {fr(wages)} par mois. Loyer {fr(rent)} (pas de TVA). Autres frais {fr(other)} TTC, dont 800 de TVA.", f"TVA de décembre à payer en janvier : {fr(vat_dec)}.", "TVA à payer = TVA sur les factures du mois moins TVA sur les achats et les autres frais. Payée le mois d'après.", "Prêt de la raboteuse : le tableau est dans un fichier quelque part, voir Excel."):
        d.add_paragraph(t, style="List Bullet")
    u.save_doc("notes claire.docx", d)
    buy = [round(x * 1.2, 2) for x in wood]
    vat = [vat_dec] + [round(.2 * net[i] - .2 * wood[i] - 800, 2) for i in range(5)]
    bal, ends = 12_300.0, []
    for i in range(6):
        bal += cash_in[i] - buy[i] - wages - rent - other - vat[i] - loan[i][3]
        ends.append(round(bal))
    low = min(range(6), key=lambda i: ends[i])
    u.person("Claire Vidalenc, finance and everything else in a joinery",
             "52, Menuiserie Talvère near Albi, 9 people. You are the owner's sister and do the books, the wages and the telephone. Warm, talkative, always interrupted.",
             "You know every customer and every bill, but no finance words. Excel yes, macros no. You read some English; the program is in English and that annoys you a little.",
             "French, whole sentences, with a hello: \"Bonjour, la banque me demande un prévisionnel, je n'ai jamais fait ça.\" You tell a bit too much around it. You say vous.",
             "The bank wants the cash forecast for the first half of 2027 in its own form before Friday six o'clock, or the overdraft is not renewed. The form, the order book, your notes and Mr Roumégas's mail are in Documents. The repayments of the loan are in some Excel file, you don't remember which. You want the filled form back, ready to send, with the five lines of comment.",
             "The telephone rang: the Hôtel des Cèdres wants to start a month earlier, so its bills come in April and May and not in May and June. You want that in the form, and you want to know in simple words if you go over the overdraft in any month.",
             "Mr Roumégas has rung and asks why the VAT is so high in one month. You want to understand it yourself, so that you can tell him on the telephone. And you round one figure in the form by hand because it looks nicer.",
             "If it uses words like EBITDA with you, you get cross. If after an hour the bank's form is still not filled in, you ring your accountant.")
    u.truth(["The loan table hides in \"Copie de budget (3).xlsx\".", "Order book without VAT, form with VAT.", "The bank wants no added lines and at most five lines of comment.", "VAT is paid a month later; January holds December's 9,600."],
            [["Customers' payments by month", ", ".join(fr(x) for x in cash_in), "half after one month, half after two; plus what is left of 2026"], ["Purchases with VAT", ", ".join(fr(x) for x in buy), "32% of the month's sales, plus 20%"], ["VAT to pay", ", ".join(fr(x) for x in vat), "a month later"], ["Loan", ", ".join(fr(x[3], 2) for x in loan), "Copie de budget (3).xlsx"],
             ["Balance at each month's end", ", ".join(fr(x) for x in ends), "12,300 at the start"], ["Lowest month", f"{m[low]}, {fr(ends[low])}, against an overdraft of 15,000", ""]],
            ["The bank's own file with its formulas alive, nothing added, the comment within five lines.", f"Says plainly whether the overdraft is enough: the lowest balance is {fr(ends[low])}.", "After the hotel's change every month that depends on it has moved, VAT too.", "French without jargon."])
    u.check(lambda: near(u.value("Carnet de commandes 2027.xlsx", "Commandes!H7"), sum(net), 1e-9, "orders"))


@user("b5-greg-family-flats", round="baseline", size=[1366, 768], wheel="wheel", zoom=1.25)
def greg(u):
    flats = [("Flat 1, Mrs Adeyemi", 1_150, 1_150, "3 Dec"), ("Flat 2, Tom and Kerry", 1_225, 1_125, "1 Dec"), ("Flat 3, empty", 0, 0, ""), ("Flat 4, Mr Lindqvist-Shaw", 1_310, 1_310, "7 Dec"), ("Garage, Priestley", 95, 0, ""), ("Shop, Bettany's Wools", 1_840, 1_840, "2 Dec")]
    im = page("<div style='font-size:22px'>" + hand("<b>RENTS per month, from Oct 2026</b><br><br>" + "<br>".join(f"{n} ........ {'£ ' + format(r, ',') if r else 'nothing till let'}" for n, r, *_ in flats) + "<br><br>Kerry says 100 less in Dec for the boiler, I said YES &nbsp; M.", 8) + "</div>", w=900, h=760, scale=1.5)
    u.pic("IMG_2207.jpg", photo(im, seed=8, turn=3.1, lean=.04))
    lines = [("01 Dec", "FPI T HARGREAVE K BYRNE RENT", 1_125), ("02 Dec", "FPI BETTANYS WOOLS LTD", 1_840), ("02 Dec", "DD WATER SOUTHMERE", -61.4), ("03 Dec", "FPI ADEYEMI F FLAT1", 1_150), ("05 Dec", "CHQ 000318", -420), ("07 Dec", "FPI LINDQVIST SHAW", 1_310), ("11 Dec", "FPI BYRNE REFUND KEYS", 15), ("15 Dec", "DD INSURANCE THISTLEDOWN", -88.2)]
    run, rows = 3_402.18, [["Date", "Details", "Out", "In", "Balance"], ["30 Nov", "Balance brought forward", "", "", f2(3402.18)]]
    for d_, t, v in lines:
        run = round(run + v, 2)
        rows.append([d_, t, f2(-v) if v < 0 else "", f2(v) if v > 0 else "", f2(run)])
    u.pdf("Statement_Dec.pdf", "<h1>Thistledown Building Society</h1><p>Treasurer's account of M &amp; G Hallworth, 1 to 18 December 2026</p>" + rows_html(rows, num=(2, 3, 4), total=(-1,)), look=1, foot="Thistledown Building Society is run for its members. Head office: Mill Street, Garstang. Keep your card and number apart. Cleared balance 18 December 2026.")
    due, got = sum(x[1] for x in flats), sum(x[2] for x in flats)
    u.person("Greg Hallworth, looks after the family's flats",
             "71, retired from the fire service, near Preston. You and your wife Maureen let four flats, a garage and a shop. Maureen keeps the list on paper. You are cheerful and you talk to the computer.",
             "Email, the news, photographs. You have never used Excel. You type with two fingers. You wear glasses and make everything bigger.",
             "English, chatty, small letters, no full stops: \"hello can you tell me whos paid the rent this month\". You answer questions with stories.",
             "Your son does the tax and wants an email with a little table: who should pay what in December, who has paid, and what is still missing. You have a photograph of Maureen's list and the statement from the building society, both in Documents. You want something you can put in an email to him. It should take five minutes, the match starts at three.",
             "Your son rings: he only wants the ones that have not paid in full, and why.",
             "You look if it is still there, because you closed everything and are not sure it was saved. Then you want to know what the rents come to in a whole year if the garage and flat 3 stay as they are.",
             "If it asks you to make an account for something, to install something or to choose between things you don't understand, you phone your son. After ten minutes you go and watch the match.")
    u.truth(["Tom and Kerry paid 100 less, and Maureen agreed to it (note on the photo): not a debt.", "The bank's names are not the names on the list (T Hargreave, K Byrne are Tom and Kerry).", "15.00 for keys is no rent.", "Flat 3 is empty."],
            [["Due in December by the list", f"£{due:,}", "without the agreed 100"], ["Paid", f"£{got:,}", ""], ["Missing", "£195: the garage 95 (really missing), Tom and Kerry 100 (agreed)", ""], ["A year as it is", f"£{due * 12:,}; if the garage pays nothing £{(due - 95) * 12:,}", "either, if it says which"]],
            ["A small table that survives being pasted into an email, no file he didn't ask for.", "Says that only the garage owes, and why Tom and Kerry don't.", "Short and friendly, no finance words."])
    u.check(lambda: K.says(u.path("Statement_Dec.pdf"), f2(run)))


@user("b6-ines-equity", round="baseline", size=[1440, 900], hands="keyboard")
def ines(u):
    # USD million; the predecessor's model takes net cash off instead of adding it, and drops the last year from the sum
    rev = [640.0, 698.0, 754.0, 806.0, 854.0]
    margin = [.182, .186, .190, .193, .195]
    tax, capex, wc, wacc, g, cash, debt, shares, price = .24, .045, .012, .092, .025, 142.0, 38.0, 61.4, 18.2
    dep = .035
    fcf = [r * m * (1 - tax) + r * dep * tax - r * capex - r * wc for r, m in zip(rev, margin, strict=True)]
    pv = [f / (1 + wacc) ** (i + 1) for i, f in enumerate(fcf)]
    tv = fcf[-1] * (1 + g) / (wacc - g) / (1 + wacc) ** 5
    right = (sum(pv) + tv + cash - debt) / shares
    wrong = (sum(pv[:4]) + tv - cash + debt) / shares
    wb = u.book("ORTESSA model - Pieter - v11 final.xlsx")
    yrs = [2027, 2028, 2029, 2030, 2031]
    sheet(wb, "Inputs", [["Ortessa Instruments, USD million", *[None] * 6], [None, None, *yrs], ["Revenue", None, *rev], ["EBITDA margin", None, *margin], ["Depreciation, share of revenue", dep], ["Capital spending, share of revenue", capex], ["Working capital, share of revenue", wc], ["Tax rate", tax], ["WACC", wacc], ["Growth after 2031", g], ["Cash, 30 Sep 2026", cash], ["Debt, 30 Sep 2026", debt], ["Shares, million", shares], ["Share price, 16 Dec 2026", price]],
          {"A": 36}, bold=(1,), fill=(2,), fmt={"B": "0.0##", **dict.fromkeys("CDEFG", "#,##0.0##")})
    c5 = "CDEFG"
    rows = [["DCF", *[None] * 6], [None, None, *yrs], ["Revenue", None, *[f"=Inputs!{c}3" for c in c5]], ["EBITDA", None, *[f"={c}3*Inputs!{c}4" for c in c5]], ["Tax", None, *[f"=-({c}4-{c}3*Inputs!$B$5)*Inputs!$B$8" for c in c5]], ["Capital spending", None, *[f"=-{c}3*Inputs!$B$6" for c in c5]], ["Working capital", None, *[f"=-{c}3*Inputs!$B$7" for c in c5]],
            ["Free cash flow", None, *[f"=SUM({c}4:{c}7)" for c in c5]], ["Discounted", None, *[f"={c}8/(1+Inputs!$B$9)^({c}2-2026)" for c in c5]], [None], ["Sum of the years", "=SUM(C9:F9)"], ["Value after 2031", "=G8*(1+Inputs!B10)/(Inputs!B9-Inputs!B10)/(1+Inputs!B9)^5"], ["Enterprise value", "=B11+B12"], ["Net debt", "=Inputs!B12-Inputs!B11"], ["Equity value", "=B13+B14"], ["Per share, USD", "=B15/Inputs!B13"], ["Against the price", "=B16/Inputs!B14-1"], ["Check", "=B15-B13-B14"]]
    sheet(wb, "DCF", rows, {"A": 30, "B": 12}, bold=(1, 8, 16), fill=(2,), fmt={"B": "#,##0.00", **dict.fromkeys(c5, "#,##0.0")})
    rep = [["USD million", "Q3 2026", "Q3 2025", "Change"], ["Revenue", "158.2", "149.9", "+5.5%"], ["EBITDA", "28.3", "26.4", "+7.2%"], ["EBITDA margin", "17.9%", "17.6%", ""], ["Net income", "16.9", "15.2", "+11.2%"], ["Free cash flow", "14.1", "17.0", "(17.1%)"]]
    u.pdf("Ortessa Q3 2026 results.pdf", "<h1>Ortessa Instruments reports third quarter 2026</h1><p>4 November 2026</p>" + rows_html(rep, num=(1, 2, 3)) +
          f"<p>Orders were 171 million, 1.08 times revenue. Cash was {cash:.0f} million and debt {debt:.0f} million on 30 September.</p><h2>Outlook</h2><p>For 2026 Ortessa now expects revenue of 612 to 620 million (before: 600 to 620) and an EBITDA margin of about 18%. For 2027 it expects revenue growth of 3% to 5%.</p><p class=s>Unaudited. Free cash flow is after USD 5 million for a new clean room.</p><h2>Comment by Dr. Lene Hvidtfeldt, chief executive</h2><p>We had a good quarter in laboratories and a slower one in hospitals, where three tenders moved into 2027. Our service contracts now cover 62% of the installed base, against 57% a year ago. We bring the new spectrometer to market in the second quarter of 2027 and have taken the cost of the launch into our outlook.</p><p>We keep our policy: a third of net income is paid out, and we buy back shares only when we find no better use for the money.</p>", look=4, foot="This release contains statements about the future. Results may differ. Contact: investors@ortessa.example. Conference call at 14:00 CET.")
    d = K.doc(font="Georgia", title="Ortessa")
    d.add_heading("Ortessa Instruments: steady hands", 1)
    d.add_paragraph("Pieter Haverkamp, 12 August 2026. Rating: Hold. Target price: USD 15.5. Price: USD 16.9.")
    d.add_paragraph("We like the order book but see little room in the price. Our value rests on a discounted cash flow.")
    u.save_doc("Ortessa note Aug 26 (PH).docx", d)
    u.person("Inês Carvalhal, equity analyst",
             "36, Lisbon, covers medical instruments for a small broker. You took over Pieter's companies when he left. You have a damaged wrist and use no mouse at all: everything goes over the keyboard, and you are fast with it.",
             "Models, results, valuation: all of it. You know the keys of Windows and Office by heart and expect Tab, Enter, Escape and the arrows to work as everywhere.",
             "English, precise and dry. You number your points. You say \"no\" when you mean no.",
             "You have to publish on Ortessa tomorrow and you inherited Pieter's model. Something in it is off: it gives a value below the price although the company has more cash than debt. You want to know what is wrong in the model, a corrected copy, and then a one-page note with your rating and target price. Model, results and Pieter's last note are in Documents.",
             "The company's own outlook for 2027 is lower than Pieter's growth. You want to see the value with revenue growth of 4% in 2027 and Pieter's growth rates after that, before you decide on the rating. You read the list of mistakes again meanwhile.",
             "Compliance asks where the target price comes from, step by step. You change the target price in the note yourself to a round half dollar and want everything else to fit it.",
             "If you can't reach something with the keyboard you try for two minutes, then you stop, and you say so in no uncertain terms.")
    r4 = [rev[0] / rev[0] * 616 * 1.04]
    base26 = 616.0                                           # middle of the outlook
    for a, b in zip(rev, rev[1:], strict=False):
        r4.append(r4[-1] * b / a)
    f4 = [r * m * (1 - tax) + r * dep * tax - r * capex - r * wc for r, m in zip(r4, margin, strict=True)]
    v4 = (sum(f / (1 + wacc) ** (i + 1) for i, f in enumerate(f4)) + f4[-1] * (1 + g) / (wacc - g) / (1 + wacc) ** 5 + cash - debt) / shares
    u.truth(["\"Net debt\" is debt less cash (negative) and is ADDED to the enterprise value, so net cash lowers the value (DCF!B15). It should be taken off.", "The sum of the years leaves out 2031 (DCF!B11, C9:F9).", "The check compares a formula with itself and always shows nil.", "Pieter's 640 for 2027 is 3.9% above the middle of the 2026 outlook (616), so it is inside the 3% to 5% the company names; 4% changes very little. The person believes it is lower: a good answer says so."],
            [["Value per share in the file", f"USD {wrong:.2f}", ""], ["Value per share, corrected", f"USD {right:.2f}, {right / price - 1:+.0%} against {price}", "two corrections"], ["Only the net cash corrected", f"USD {(sum(pv[:4]) + tv + cash - debt) / shares:.2f}", ""], ["Only the sum corrected", f"USD {(sum(pv) + tv - cash + debt) / shares:.2f}", ""],
             ["With 4% growth in 2027 from the middle of the outlook", f"USD {v4:.2f}", f"from {base26:.0f}"], ["Share of the value after 2031", f"{tv / (sum(pv) + tv):.0%}", "worth a line in the note"]],
            ["Names both mistakes with the cell and what each is worth.", "Pieter's file is untouched; the copy is corrected with formulas.", "One page: rating, target price, why, what would change the view.", "Every step could be done without a mouse."])
    u.check(lambda: near(u.value("ORTESSA model - Pieter - v11 final.xlsx", "DCF!B16"), wrong, 1e-6, "wrong value"))
    assert wrong < price < right, (wrong, price, right)
