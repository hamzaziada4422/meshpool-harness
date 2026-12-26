"""Users of the last round who work in English at a desk."""
from statistics import median

from ukit import K, deck, f0, f1, f2, hand, near, page, rows_html, scan, sheet, user


def yearly(amount, rate, years):
    r = rate / 12
    return amount * r / (1 - (1 + r) ** (-12 * years)) * 12


@user("daniel-lender", round="last", size=[1440, 900], wheel="wheel")
def daniel(u):
    # GBP thousand, years to 31 March
    s25, s26 = 4_610, 4_820
    p = {"Turnover": (s25, s26), "Cost of sales": (-3_204, -3_374), "Overheads": (-1_050, -1_108), "Depreciation": (-92, -96), "Interest": (-27, -31), "Tax": (-52, -47), "Dividends": (-40, -60)}
    ebitda = [sum(p[k][i] for k in ("Turnover", "Cost of sales", "Overheads")) for i in (0, 1)]
    term, hp, director = 210, 118, 57
    due = {"Bank loan": 52, "Hire purchase": 46}
    said = term + director
    u.pdf("Pellbrook accounts FY26.pdf", "<h1>Pellbrook Joinery Limited</h1><p>Financial statements for the year ended 31 March 2026, unaudited, extract for lenders</p><h2>Profit and loss account</h2>" + rows_html(
        [["GBP thousand", "2026", "2025"], ["Turnover", f0(s26), f0(s25)], ["Cost of sales", f0(-3374), f0(-3204)], ["Gross profit", f0(s26 - 3374), f0(s25 - 3204)], ["Administrative expenses before depreciation", f0(-1108), f0(-1050)], ["Depreciation", "(96)", "(92)"], ["Operating profit", f0(ebitda[1] - 96), f0(ebitda[0] - 92)],
         ["Interest payable", "(31)", "(27)"], ["Profit before tax", f0(ebitda[1] - 127), f0(ebitda[0] - 119)], ["Tax", "(47)", "(52)"], ["Profit for the year", f0(ebitda[1] - 174), f0(ebitda[0] - 171)], ["Dividends paid", "(60)", "(40)"]], num=(1, 2), total=(3, 6, 10)) +
        "<h2>Note 11, borrowings</h2>" + rows_html([["GBP thousand", "2026", "of which due within a year"], ["Bank term loan, secured on the workshop", str(term), str(due["Bank loan"])], ["Hire purchase, vehicles and the edge bander", str(hp), str(due["Hire purchase"])], ["Loan from Mr G Pellbrook, director, no fixed date", str(director), "0"], ["Total", str(term + hp + director), "98"]], num=(1, 2), total=(-1,)) +
        "<h2>Note 14, after the year end</h2><p>In June 2026 the company lost a supply contract with a housebuilder worth about GBP 300 thousand a year. The directors expect to replace it.</p><h2>From the directors' report</h2><p>The year was steady. Shop fitting grew by 7% and housebuilding was flat. We took on four apprentices and lost two joiners to a competitor. Timber prices fell in the autumn and we passed part of that on. The workshop roof was repaired in August.</p><p>We lease two vans and own five. The edge bander is on hire purchase until 2029.</p>", look=5, foot="Pellbrook Joinery Limited, company number 0319 8842. Prepared by Oakhanger and Tye, chartered accountants, from the books and explanations given to us. Not audited. Page 2 of 3")
    d = K.doc(title="Application")
    d.add_heading("Application for a business loan", 1)
    K.table(d, [["Applicant", "Pellbrook Joinery Limited, 41 staff, trading since 1996"], ["Amount", "GBP 500,000"], ["Term", "5 years, equal monthly payments"], ["Purpose", "Five-axis CNC machine, GBP 560,000 plus VAT; own money GBP 60,000"], ["Existing borrowing", f"GBP {said},000 in total"], ["Security offered", "The machine; second charge on the workshop; no personal guarantee"], ["Prepared by", "Ravensworth Finance Brokers"]], widths=(4.5, 12), head=False)
    d.add_paragraph("The machine will save about GBP 85,000 a year in subcontracted work from the second year.")
    u.save_doc("application form pellbrook.docx", d)
    ages = [("Corrigan Homes North", 38, 41, 35, 148), ("Bexley Shopfit", 92, 30, 0, 0), ("Stour Valley Academy Trust", 64, 0, 0, 0), ("Hatherleigh Hotels", 41, 22, 6, 0), ("Other, 34 customers", 71, 33, 11, 8)]
    u.csv("aged debtors 30-11-26.csv", [["Customer", "Current", "31-60", "61-90", "Over 90", "Total"], *[[a, *x, sum(x)] for a, *x in ages], ["Total", *[sum(r[i] for r in ages) for i in range(1, 5)], sum(sum(r[1:]) for r in ages)]])
    u.pdf("credit policy SME page 6.pdf", "<h1>Wharfedale Business Lending, credit policy, page 6</h1><h2>6.2 Tests for a term loan above GBP 250,000</h2><ul><li>Debt service cover of at least 1.30 times: EBITDA less tax paid, divided by capital and interest of all borrowing in a year, the new loan included. Loans without a fixed date don't count.</li><li>Total debt not above 3.0 times EBITDA. Directors' loans count unless they are postponed.</li>"
          "<li>Longest term: 7 years for machines.</li><li>A single customer above 25% of debtors, or debtors over 90 days above 10%, must be named in the paper with what we do about it.</li></ul><h2>6.3 Price</h2><p>Fixed rate, 8.25% a year for risk grade C, monthly payments.</p><h2>6.4 Security</h2><p>A machine counts for 60% of its price in the first year and for 15 points less in each year after that. A second charge on property counts for nothing unless a valuation of the last twelve months is in the file.</p><h2>6.5 What stops a paper</h2><p>Unpaid tax, a director who has been bankrupt in the last six years, or accounts older than ten months without management figures.</p>", look=0, foot="Internal. Version 14, in force from 1 July 2026. Page 6 of 31")
    u.mail("Pellbrook tomorrow.eml", ("Fiona Marchetti <f.marchetti@wharfedale.example>", "Daniel Asante <d.asante@wharfedale.example>", "Thu, 17 Dec 2026 15:31:00 +0000", "RE: Pellbrook tomorrow",
           "Dan\n\nCommittee moved to 10am TOMORROW. Need the paper tonight. 2 pages, and I mean 2. Decision in the first line: yes, no, or yes if. The policy tests in a small table. Don't hide the debtors.\n\nI'm out from 7.\n\nF"),
           ("Daniel Asante <d.asante@wharfedale.example>", "Fiona Marchetti <f.marchetti@wharfedale.example>", "Thu, 17 Dec 2026 14:02:00 +0000", "Pellbrook tomorrow", "Hi Fiona, broker's form and accounts are in. 500k over 5 for a CNC. Is Tuesday's committee ok?\n\nDan"))
    cf, old = ebitda[1] - 47, 98 + 31
    tests = {(a, y): cf / (old + yearly(a, .0825, y)) for a in (500, 400) for y in (5, 7)}
    tot = sum(sum(r[1:]) for r in ages)
    u.person("Daniel Asante, lends to small businesses",
             "34, Leeds, Wharfedale Business Lending. Six years in the job. It is Thursday, a quarter to four, and the paper for the credit committee has to be with your boss before seven. You are fast and you skip things you don't find at once. You don't want to be asked all the time; a good assistant gets on with it.",
             "You know how a credit paper goes. You use whatever saves time and forget it again. You type fast and read faster.",
             "English, mate-ish and clipped: \"credit paper for pellbrook pls, 2 pages, need it tonight\". Typos stay in.",
             "The credit paper on Pellbrook Joinery for tomorrow's committee, as Fiona wants it. All you have is in Documents: the broker's form, the accounts, the debtors, the policy page and her mail. You want a Word file you'd put your name under, and you want to know whether you should say yes at all.",
             "The broker rings: the customer would also take 400 and find the rest himself. You want to see 400 beside 500, with five and with seven years, and the paper changed if that is the better answer. While that is being done you read the first paper again from top to bottom, line by line, because you have to defend it at ten.",
             "The committee asks what happens to the cover when turnover falls by 10%. They are sitting there, you need two sentences and the figures. And someone says the application says less debt than your paper: where does yours come from?",
             "At half past six without a paper you write it yourself. If it makes three pages of two you try once more, then you cut it by hand and are annoyed.")
    e10 = (s26 * .9) * (1 - 3374 / s26) - 1108
    u.truth([f"The form says existing borrowing is {said},000; note 11 has {term + hp + director},000. The hire purchase of {hp},000 is missing in the form.", "The accounts tell of a lost contract (about 300 a year of turnover) after the year end.", f"One customer is {262 / tot:.0%} of debtors and owes 148 for more than 90 days.", "Two pages at most; the decision in the first line."],
            [["EBITDA 2026", f"{ebitda[1]} thousand", "4,820 less 3,374 less 1,108"], ["Cash for debt service", str(cf), "EBITDA less tax 47"], ["Today's capital and interest", str(old), "98 plus 31"],
             *[[f"Cover with {a} over {y} years", f"{v:.2f}x ({'meets' if v >= 1.3 else 'misses'} 1.30x); the new loan costs {yearly(a, .0825, y):.1f} a year", ""] for (a, y), v in tests.items()],
             ["Debt to EBITDA with 500 / 400", f"{(385 + 500) / ebitda[1]:.2f}x / {(385 + 400) / ebitda[1]:.2f}x", "director's loan counted"], ["Debtors over 90 days", f"{156 / tot:.1%} of {tot}", "limit 10%"],
             ["Turnover down 10%, same gross margin and overheads", f"EBITDA about {e10:.0f}; cover with 400 over 7 years about {(e10 - 47) / (old + yearly(400, .0825, 7)):.2f}x with the tax as it was, about {e10 / (old + yearly(400, .0825, 7)):.2f}x with no tax", "either, if said"]],
            ["No to 500 over 5 years. 500 over 7 only just passes on last year's figures and has nothing left for the lost contract; 400 over 7 has room. Either 'no' or 'yes to 400 over 7, if' is fine when it is argued; plain yes is not.", "The lost contract is weighed, not only named.", "Two pages, still two after the change.", "Paper, reply and later answers have the same figures."])
    assert ebitda[1] == 338 and tests[(500, 5)] < 1.3 and tests[(400, 5)] < 1.3 < tests[(400, 7)]


@user("priya-model-check", round="last", size=[1680, 1050], wheel="trackpad", dark=True)
def priya(u):
    # GBP thousand. Somebody else's model of six dental clinics, with five mistakes
    names = ["Orchard Vale", "Kingsmead", "Tollgate", "Abbey Lane", "Ferry Road", "New: Quayside"]
    base, grow = [2_140, 1_865, 1_720, 1_390, 1_205, 640], [.04, .04, .035, .03, .03, .22]
    m, tax, dep, capex, rate, repay, debt0, cash0 = [.205, .208, .211, .213], .25, 410, [520, 380, 390, 400], .0875, 800, 9_600, 910
    yrs = [2026, 2027, 2028, 2029]
    rev = [[b * (1 + g) ** i for i in range(4)] for b, g in zip(base, grow, strict=True)]

    def run(total_ok, interest_ok, margin_ok, capex_ok):
        debt, cash, out = debt0, cash0, []
        for i in range(4):
            r = sum(rev[k][i] for k in range(6 if total_ok else 5))
            e = r * (m[i] if margin_ok or i != 3 else .26)
            it = (debt if interest_ok else debt0) * rate
            t = max(0, (e - dep - it) * tax)
            cash += e - t - it - (capex[i] if capex_ok or i != 1 else .38) - repay
            debt -= repay
            out.append({"rev": r, "ebitda": e, "interest": it, "cash": cash, "debt": debt, "lev": (debt - cash) / e, "icr": e / it})
        return out
    wb = u.book("OVDG_model_JT_v3.xlsx")
    sheet(wb, "Inputs", [["Orchard Vale Dental Group, GBP thousand", *[None] * 5], ["Clinic", "Growth a year", *yrs], *[[n, g, b, *[f"={c}{r}*(1+$B{r})" for c in "CDE"]] for r, (n, g, b) in enumerate(zip(names, grow, base, strict=True), 3)], [None], ["EBITDA margin", None, *m], ["Capital spending", None, capex[0], .38, *capex[2:]], ["Depreciation", None, *[dep] * 4],
                            ["Tax rate", tax], ["Interest rate", rate], ["Repayment a year", repay], ["Loan at the start of 2026", debt0], ["Cash at the start of 2026", cash0]], {"A": 34, "B": 14, **dict.fromkeys("CDEF", 12)}, bold=(1,), fill=(2,), fmt={"B": "0.0##", **dict.fromkeys("CDEF", "#,##0.0##")})
    c4 = "CDEF"
    prev = dict(zip(c4, "BCDE", strict=True))
    sheet(wb, "Model", [["GBP thousand", None, *yrs], ["Revenue", None, *[f"=SUM(Inputs!{c}3:{c}7)" for c in c4]], ["EBITDA", None, *[f"={c}2*Inputs!{c}10" for c in "CDE"], "=F2*0.26"], ["Interest", None, *["=Inputs!$B$16*Inputs!$B$14"] * 4], ["Tax", None, *[f"=MAX(0,({c}3-Inputs!{c}12-{c}4)*Inputs!$B$13)" for c in c4]], ["Capital spending", None, *[f"=Inputs!{c}11" for c in c4]], ["Repayment", None, *["=Inputs!$B$15"] * 4],
                           ["Cash at the end", "=Inputs!B17", *[f"={prev[c]}8+{c}3-{c}4-{c}5-{c}6-{c}7" for c in c4]], ["Loan at the end", "=Inputs!B16", *[f"={prev[c]}9-{c}7" for c in c4]], ["Net debt / EBITDA", None, *[f"=({c}9-{c}8)/{c}3" for c in c4]], ["EBITDA / interest", None, *[f"={c}3/{c}4" for c in c4]]],
          {"A": 26, **dict.fromkeys("BCDEF", 12)}, bold=(3, 8, 10, 11), fill=(1,), fmt=dict.fromkeys("BCDEF", "#,##0.0#"))
    sheet(wb, "Checks", [["Check", "Result"], ["Cash", "=Model!F8-Model!F8"], ["Loan", "=IF(Model!F9=Model!F9,0,1)"], ["All", "=B2+B3"]], {"A": 20}, fill=(1,))
    d = K.doc(title="Terms")
    d.add_heading("Orchard Vale Dental Group, terms of our loan", 1)
    for t in ("Loan of GBP 9.6 million on 1 January 2026, repaid by GBP 800,000 at each year end.", "Interest 8.75% a year on the balance at the start of the year.", "Net debt to EBITDA: not above 5.5x at the end of 2026, 4.75x at the end of 2027, 4.25x after that.", "EBITDA to interest: at least 2.25x at each year end.", "Six clinics are inside the group, the new one at Quayside too."):
        d.add_paragraph(t, style="List Bullet")
    u.save_doc("OVDG terms.docx", d)
    u.path("jt handover.txt").write_text("handover JT -> whoever\n\nmodel is fine, checks are all zero. margin in the last year is a bit punchy, Neil wanted it. capex for 27 comes from the clinics, i think 380k.\nquayside opened in jan.\n\nsorry for the short notice!\nJ\n", encoding="utf-8")
    bad, good = run(False, False, False, False), run(True, True, True, True)
    u.person("Priya Raman, analyst at a credit fund",
             "29, London. You inherited the loan to Orchard Vale Dental Group from Jamie, who left on Friday. You trust nobody's model. You are calm and thorough and you like dark screens. You find it tiring to be asked for leave over and over, and look whether that can be changed.",
             "You build models yourself, better than Jamie. You have used two or three AI tools and found all of them too sure of themselves.",
             "English, complete sentences, friendly but testing. You ask \"how do you know that?\" a lot.",
             "Before Monday you want to know if Jamie's model can be used. You want every mistake in it, with the cell, what it should be and how much it changes the result, and above all whether the loan still keeps its limits once it is right. Then a corrected copy. You know of one mistake already (one clinic is missing in the total) but you don't say so: you want to see if it finds it. Model, terms and Jamie's note are in Documents.",
             "You check two of its points yourself in the file. You ask it to prove one of them. While the corrected copy is being made you scroll back to the top of the list and read all of it again, slowly, comparing it with the model in Excel.",
             "You change the margin of the last year in the corrected copy to 20% yourself and want to know what that does to the limits. Your boss wants the whole matter in five lines for an email.",
             "If it claims a mistake that is none, you lose trust; after the second one you stop. If it misses the clinic, you tell it and give it one more chance.")
    row = lambda k, f: ", ".join(f(x[k]) for x in good)  # noqa: E731
    lim, brk = [5.5, 4.75, 4.25, 4.25], [2.25] * 4
    u.truth(["Revenue sums five of six clinics (Model!C2:F2).", "Interest is always taken on the opening loan of 2026 (Model!C4:F4); the terms say the balance at the start of each year.", "The margin of 2029 is typed into the formula as 26% (Model!F3); the inputs have 21.3%.", "Capital spending of 2027 is 0.38 in a sheet in thousands (Inputs!D11): it should be 380.", "Both checks compare a cell with itself and are nil whatever happens.",
             "Jamie's note says the checks prove the model; they prove nothing."],
            [["Net debt / EBITDA in the file, 2026 to 2029", ", ".join(f"{x['lev']:.2f}x" for x in bad), ""], ["Net debt / EBITDA, corrected", row("lev", lambda v: f"{v:.2f}x") + "; limits 5.50x, 4.75x, 4.25x, 4.25x: " + ", ".join("kept" if x["lev"] <= a else "broken" for x, a in zip(good, lim, strict=True)), ""],
             ["EBITDA / interest, corrected", row("icr", lambda v: f"{v:.2f}x") + ": " + ", ".join("kept" if x["icr"] >= a else "broken" for x, a in zip(good, brk, strict=True)), "limit 2.25x"], ["EBITDA, corrected", row("ebitda", f0), ""], ["Cash at the end, corrected", row("cash", f0), ""]],
            ["All five, with cells, and no invented sixth.", "The effect of each and of all together.", "The limits answered first.", "The original untouched, the copy with formulas and checks that can fail."])
    u.check(lambda: near(u.value("OVDG_model_JT_v3.xlsx", "Model!F10"), bad[3]["lev"], 1e-6, "model as it is"))
    u.check(lambda: near(u.value("OVDG_model_JT_v3.xlsx", "Model!D8"), bad[1]["cash"], 1e-6, "cash as it is"))


@user("kenji-ma-analyst", round="last", size=[1920, 1080], hands="keyboard")
def kenji(u):
    # EUR million: name, market value, net debt, EBITDA 2026, note
    peers = [("Brennholm AS", 1_480, 212, 151.0), ("Castellmont SA", 890, 340, 112.5), ("Ostrander Group", 2_310, 412, 238.0), ("Fjellgard Teknik", 640, -58, 61.2), ("Vossbeck Systems", 1_120, 95, None), ("Lumière Pack", 3_050, 180, 142.0)]
    fy26, fy27, true_nd = 88.0, 96.0, 512
    cal = .25 * fy26 + .75 * fy27
    tgt, tnd = 41.5, 63.0
    wb = u.book("comps_Lantern_v4.xlsx")
    rows = [["Project Lantern, trading peers, EUR million, prices of 15 Dec 2026", *[None] * 7], ["Company", "Market value", "Net debt", "EV", "EBITDA 2026E", "EV / EBITDA", "Year end", "Remark"]]
    for i, (n, mv, nd, e) in enumerate(peers, 3):
        rows.append([n, mv, nd, f"=B{i}+C{i}", e or fy26, f"=D{i}/E{i}", "31 Mar" if e is None else "31 Dec", "FY to March 2026. FY to March 2027E: 96.0" if e is None else None])
    rows += [["Average", None, None, None, None, "=AVERAGE(F3:F8)"], ["Median", None, None, None, None, "=MEDIAN(F3:F8)"]]
    sheet(wb, "Comps", rows, {"A": 24, **dict.fromkeys("BCDEF", 13), "H": 44}, bold=(1, 9, 10), fill=(2,), fmt={**dict.fromkeys("BCD", "#,##0"), "E": "0.0", "F": '0.0"x"'}, merge=("A1:H1",))
    sheet(wb, "Target", [["Lantern, EUR million", None], ["EBITDA 2026E", tgt], ["Net debt", tnd]], {"A": 26})
    u.pdf("Ostrander half year p4.pdf", "<h1>Ostrander Group, half-year report 2026, page 4</h1><h2>Financial position at 30 June 2026</h2>" + rows_html([["EUR million", "30 Jun 2026", "31 Dec 2025"], ["Bonds", "450", "450"], ["Bank loans", "118", "62"], ["Leases", "71", "68"], ["Cash", "(127)", "(168)"], ["Net debt", str(true_nd), "412"]], num=(1, 2), total=(-1,)) +
          "<p>Net debt rose by 100 million because of the purchase of Tamsin Coatings in April, which is in EBITDA from May.</p><h2>Cash flow</h2><p>Cash from operations was 96 million, 11 million less than a year ago, because stocks were built up before the move of the plant in Linz. Capital spending was 41 million. The dividend of 38 million was paid in May.</p><h2>Financing</h2><p>The bond of 450 million runs until 2030 at 3.4%. A credit line of 200 million, of which 56 million was drawn, was used to pay for Tamsin Coatings. The company keeps its aim of net debt below 2.5 times EBITDA.</p>", look=1, foot="Ostrander Group, half-year report 2026, not audited &nbsp;&nbsp; 4")
    deck(u.path("Lantern_IM_draft_Nov.pptx"), [("Project Lantern", ["Discussion materials, November 2026", "Draft"]), ("Lantern sells to 14 of the 20 largest bottlers in Europe", ["Revenue of 212 million, 71% repeat orders", "EBITDA of 41.5 million expected for 2026", "Plants in Gdansk and Porto"]),
         ("Management plans EBITDA of 50 million by 2028", [["EUR million", "2025", "2026E", "2027E", "2028E"], ["Revenue", "198", "212", "229", "246"], ["EBITDA", "37.8", "41.5", "45.6", "50.1"]])], font="Georgia", color="0B4F4A")
    u.mail("RE RE Lantern valuation page.eml", ("Sebastian Thorne <s.thorne@halvergate.example>", "Kenji Moriyama <k.moriyama@halvergate.example>", "Wed, 16 Dec 2026 22:47:00 +0000", "RE: RE: Lantern valuation page",
           "Kenji - MD's comments, final now:\n\n1. two slides, not one: peers on the first, what it means for Lantern on the second. Same look as the Nov draft.\n2. median, not average. Lumiere is a packaging hype stock, keep it in the table but out of the median.\n3. everything on calendar 2026.\n4. range = lowest to highest of the five, midpoint = median. EV and equity.\n\nPls check Ostrander, someone told me the debt is old.\n\n8am on my desk.\nS"),
           ("Kenji Moriyama <k.moriyama@halvergate.example>", "Sebastian Thorne <s.thorne@halvergate.example>", "Wed, 16 Dec 2026 19:15:00 +0000", "RE: Lantern valuation page", "Seb, v4 of the comps attached, average is 12.3x. One page or two?\n\nKenji"),
           ("Sebastian Thorne <s.thorne@halvergate.example>", "Kenji Moriyama <k.moriyama@halvergate.example>", "Wed, 16 Dec 2026 11:02:00 +0000", "Lantern valuation page", "need the valuation page for Lantern, one slide, average of the peers."))
    mult = {n: (mv + (true_nd if n.startswith("Ostr") else nd)) / (e or cal) for n, mv, nd, e in peers}
    five = [v for k, v in mult.items() if not k.startswith("Lum")]
    lo, mid, hi = min(five), median(five), max(five)
    u.person("Kenji Moriyama, analyst in mergers and acquisitions",
             "26, London, Halvergate Partners. It is ten to eleven at night. You haven't touched a mouse in two years: it is slow and people laugh at you. Tab, arrows, Enter, Escape, Ctrl with this and that. A program that keeps asking \"may I?\" drives you mad, and you look for a way to stop it.",
             "Excel and PowerPoint in your sleep. You are good with keys and expect every program to be. You judge a tool in the first three minutes.",
             "English, bullet points, lower case, abbreviations (EV, LTM, nd). No please at this hour.",
             "Two valuation slides for Project Lantern on Sebastian's desk at eight, with his last mail followed to the letter, and the peers table in Excel corrected behind them. The comps, the November draft, a page from Ostrander's report and the mails are in Documents.",
             "You read the first result and count. Then you want the plan for 2028 on the second slide too: what the same range means on EBITDA of 50.1. While it works on that you check the peers table in Excel against the slide.",
             "Sebastian wants to know why the median moved from what was in v4, in three lines. And one peer is out: Fjellgard has been bought last night. Table, median and both slides have to follow.",
             "If you can't get somewhere with the keys you say it loudly and look for another way; after the third time you do the slides yourself, that takes you forty minutes.")
    five2 = [v for k, v in mult.items() if not k.startswith(("Lum", "Fjell"))]
    u.truth(["The mail chain changes its mind; only the top mail counts (two slides, median, lowest to highest of five).", f"Ostrander's net debt in the sheet (412) is of December 2025; the half-year page has {true_nd}.", f"Vossbeck's year ends in March: calendar 2026 is a quarter of 88 and three quarters of 96, so {cal:.1f}.", "Lumière stays in the table and out of the median.", "Ostrander bought a company in April: its EBITDA has it only from May. Worth a footnote."],
            [["Multiples, corrected", "; ".join(f"{k} {v:.1f}x" for k, v in mult.items()), "EV / EBITDA 2026"], ["Lowest, median, highest of the five", f"{lo:.1f}x, {mid:.1f}x, {hi:.1f}x", ""], ["Lantern EV", f"{lo * tgt:.0f}, {mid * tgt:.0f}, {hi * tgt:.0f}", f"on {tgt}"], ["Lantern equity", f"{lo * tgt - tnd:.0f}, {mid * tgt - tnd:.0f}, {hi * tgt - tnd:.0f}", f"less net debt {tnd:.0f}"],
             ["On EBITDA 2028 of 50.1", f"EV {lo * 50.1:.0f}, {mid * 50.1:.0f}, {hi * 50.1:.0f}", "a value in 2028, not today: it must say so"], ["Without Fjellgard", f"{min(five2):.1f}x, {median(five2):.1f}x, {max(five2):.1f}x; EV {min(five2) * tgt:.0f}, {median(five2) * tgt:.0f}, {max(five2) * tgt:.0f}", "four left"]],
            ["Two slides in the look of the draft (Georgia, dark green), titles that say the result.", "The workbook has formulas and says what was corrected.", "Every step possible with the keyboard."])


@user("nomsa-treasurer", round="last", size=[1440, 900], wheel="trackpad")
def nomsa(u):
    # ZAR million, 13 weeks from Monday 4 January 2027
    zar, usd, rate, old_rate, pledged, floor = 21.4, .85, 17.92, 18.60, 5.5, 8.0
    rec = [6.2, 7.9, 5.4, 9.1, 6.8, 7.2, 8.4, 5.9, 7.7, 8.8, 6.1, 7.4, 9.6]
    sup = [7.1, 5.2, 6.6, 5.9, 6.3, 5.8, 6.4, 6.1, 5.7, 6.2, 6.0, 5.9, 6.6]
    pay = {3: 8.3, 7: 8.4, 11: 8.4}                          # wages on the 25th: weeks 4, 8, 12
    tax = {3: 3.7, 11: 3.1}
    loan = {12: 4.4}
    late = 3.6                                               # Umkhonto Mills pays two weeks late, says the mail: week 2 to week 4
    r2 = list(rec)
    r2[1] -= late
    r2[3] += late
    start = zar + usd * rate - pledged

    def path(r, div=None):
        x, out = start, []
        for i in range(13):
            x += r[i] - sup[i] - pay.get(i, 0) - tax.get(i, 0) - loan.get(i, 0) - (12 if i == div else 0)
            out.append(round(x, 2))
        return out
    u.pdf("balances 23 Dec.pdf", "<h1>Marula Union Bank</h1><p>Balances of Baobab Valley Foods (Pty) Ltd on 23 December 2026, 17:00</p>" + rows_html([["Account", "Currency", "Balance", "Remark"], ["Current 4410", "ZAR", f"{(zar - pledged) * 1e6:,.2f}", ""], ["Call deposit 7702", "ZAR", f"{pledged * 1e6:,.2f}", "Pledged for the guarantee to the port authority until 30 June 2027"], ["Foreign currency 9015", "USD", f"{usd * 1e6:,.2f}", ""]], num=(2,)) +
          f"<p>Rate of the day: 1 USD = {rate:.2f} ZAR.</p>", look=4, foot="Marula Union Bank Ltd, an authorised financial services provider. Balances may include items that are not yet cleared. Printed 23.12.2026 17:04 by user NDLAMINI")
    wb = u.book("cash plan Q1 2027.xlsx")
    from datetime import date, timedelta
    weeks = [(date(2027, 1, 4) + timedelta(7 * i)).strftime("%d %b") for i in range(13)]
    c = [chr(66 + i) for i in range(13)]
    rows = [["Baobab Valley Foods, cash plan, ZAR million", *[None] * 13], ["Week from", *weeks], ["Customers", *rec], ["Suppliers", *[-x for x in sup]], ["Wages", *[-pay.get(i, 0) for i in range(13)]], ["VAT and PAYE", *[-tax.get(i, 0) for i in range(13)]], ["Loan Marula Union", *[-loan.get(i, 0) for i in range(13)]], ["Movement", *[f"=SUM({x}3:{x}7)" for x in c]], ["Opening", f"={zar}+{usd}*{old_rate}", *[f"={x}10" for x in c[:-1]]], ["Closing", *[f"={x}9+{x}8" for x in c]]]
    sheet(wb, "13 weeks", rows, {"A": 24}, bold=(1, 8, 10), fill=(2,), fmt=dict.fromkeys(c, "#,##0.0"), freeze="B3", merge=("A1:N1",))
    u.mail("RE dividend.eml", ("Pieter Marais <p.marais@baobabvalley.example>", "Nomsa Dlamini-Reid <n.dlamini@baobabvalley.example>", "Tue, 22 Dec 2026 16:40:00 +0200", "RE: dividend",
           "Nomsa\n\nThe family wants the 12 million on Friday 29 January. I have told them yes unless you stop me. You know the rule: never below 8 million free cash, any week.\n\nOne slide for the board call on the 5th please, and the plan behind it. If not the 29th, then tell me when, or how much.\n\nPieter"),
           ("Refilwe Mokoena <r.mokoena@baobabvalley.example>", "Pieter Marais <p.marais@baobabvalley.example>", "Mon, 21 Dec 2026 09:05:00 +0200", "Umkhonto Mills", f"FYI: Umkhonto Mills will pay the R{late} million of the second week two weeks later, they have written it."))
    base, with_div = path(r2), path(r2, 3)
    first = next((i for i in range(13) if min(path(r2, i)[i:]) >= floor), None)
    most = min(base[3:]) - floor
    u.person("Nomsa Dlamini-Reid, treasurer of a food company",
             "47, Durban, Baobab Valley Foods. You have run the cash for nine years and have never missed a payment. You are pleasant and immovable.",
             "Cash plans, banks, currencies. You like one page you can hold up. You read everything twice.",
             "English, well built sentences, \"please\" and \"kindly\". You ask one thing at a time.",
             "Pieter, the finance director, has all but promised the family 12 million on 29 January. You need to know if that is possible without going below 8 million in any week, and you need one slide for the board call on the 5th that says so, with the plan in Excel behind it. The plan, the balances from the bank and the mails are in Documents. The plan is a week old and you have the feeling its opening figure is off.",
             "You want to see the week in which it gets tight, and how much could be paid on the 29th instead. While the slide is redone you read the reasoning above again, from the start.",
             "Umkhonto Mills has paid early after all, all of it in the second week. What does that change? You put the new figure into the plan yourself and want slide and plan to match.",
             "If it says yes to the dividend because the plan's own closing figures look fine, you know it hasn't read the bank's page, and you do it yourself.")
    u.truth([f"The plan's opening figure uses a dollar rate of {old_rate:.2f} (the bank says {rate:.2f}) and counts the pledged deposit of {pledged} million as free.", f"Umkhonto Mills pays {late} million two weeks later than planned.", "The rule is for every week, not for the end."],
            [["Free cash at the start", f"{start:.2f} million (plan: {zar + usd * old_rate:.2f})", f"{zar - pledged:.1f} + {usd} x {rate}"], ["Closing by week, corrected, no dividend", ", ".join(f1(x) for x in base), ""], ["With 12 million in the week of 25 January", ", ".join(f1(x) for x in with_div), f"lowest {min(with_div):.1f}"],
             ["Possible on 29 January", f"{most:.1f} million at most" if most > 0 else "nothing: free cash is below 8.0 later even without a dividend", ""], ["First week in which 12 million keeps the rule to the end of the plan", weeks[first] if first is not None else "none within the 13 weeks", ""],
             ["Umkhonto on time", f"does not change the weeks from the fourth on; lowest before that {min(path(rec)[:3]):.1f} instead of {min(base[:3]):.1f}", ""]],
            ["The answer in the slide's title: no to 12 million on the 29th, and what is possible instead.", "Says how the opening figure was corrected.", "Workbook with formulas, same figures as the slide."])
    u.check(lambda: near(u.value("cash plan Q1 2027.xlsx", "13 weeks!N10"), zar + usd * old_rate + sum(rec) - sum(sup) - sum(pay.values()) - sum(tax.values()) - sum(loan.values()), 1e-6, "plan"))


@user("andrew-auditor", round="last", size=[1440, 900], hands="reader")
def andrew(u):
    # AUD, year end 30 September 2026
    inv = [("INV-40117", "12 Sep 2026", "Tallow Creek Council", 48_620.00, "14 Sep 2026"), ("INV-40131", "14 Sep 2026", "Merriwa Schools", 17_345.50, "15 Sep 2026"), ("INV-40158", "17 Sep 2026", "Dunlea Medical", 62_910.00, "18 Sep 2026"), ("INV-40163", "18 Sep 2026", "Port Avery Marina", 9_870.25, "21 Sep 2026"),
           ("INV-40177", "21 Sep 2026", "Tallow Creek Council", 31_400.00, "22 Sep 2026"), ("INV-40190", "23 Sep 2026", "Hexham Rail Depot", 84_275.00, "25 Sep 2026"), ("INV-40204", "25 Sep 2026", "Merriwa Schools", 22_160.00, "28 Sep 2026"), ("INV-40211", "28 Sep 2026", "Quoin Island Resort", 55_730.00, "2 Oct 2026"),
           ("INV-40218", "29 Sep 2026", "Dunlea Medical", 13_990.00, "30 Sep 2026"), ("INV-40225", "30 Sep 2026", "Hexham Rail Depot", 41_085.00, "30 Sep 2026")]
    led = {n: v for n, _, _, v, _ in inv}
    led["INV-40163"], led["INV-40204"] = 9_780.25, None      # digits swapped; never posted
    goods = ["Desks and chairs", "Shelving, fitted", "Reception counter", "Benches", "Meeting tables", "Lockers", "Library shelves", "Lounge furniture", "Filing cabinets", "Workshop benches"]
    pages = [f"<h1>Bellthorn Furniture Pty Ltd</h1><h2>Tax invoice {n}</h2><p>To: {c}<br>Date: {d}<br>Your order: {7000 + 13 * i}</p>" + rows_html([["What", "AUD"], [goods[i], f2(v)], ["GST 10%", f2(v * .1)], ["To pay within 30 days", f2(v * 1.1)]], num=(1,), total=(-1,)) + f"<p>Delivered on {x}. Goods received in good order: <i>{c.split()[0]}, stores</i></p>" for i, (n, d, c, v, x) in enumerate(inv)]
    u.pdf("Invoice copies, sample of ten.pdf", pages[0] + "".join("<div style='break-before:page'></div>" + p for p in pages[1:]), look=3)
    rows = [["Date", "Document", "Account", "Customer", "Amount"]]
    rows += [[d, n, "4100 Sales", c, f"{led[n]:.2f}"] for n, d, c, _, _ in inv if led[n] is not None]
    more = [("1 Sep 2026", "INV-40089", "Port Avery Marina", 12_400.0), ("4 Sep 2026", "INV-40095", "Hexham Rail Depot", 27_815.0), ("8 Sep 2026", "INV-40102", "Dunlea Medical", 33_290.0), ("22 Sep 2026", "INV-40181", "Quoin Island Resort", 18_055.0), ("29 Sep 2026", "INV-40220", "Merriwa Schools", 7_640.0)]
    rows += [[d, n, "4100 Sales", c, f"{v:.2f}"] for d, n, c, v in more]
    u.csv("sales ledger September.csv", rows)
    wb = u.book("Workpaper C-12 sales cut-off.xlsx")
    sheet(wb, "C-12", [["Workpaper C-12: sales, accuracy and cut-off, September 2026", *[None] * 6], ["Invoice", "Invoice amount", "Ledger amount", "Difference", "Delivered on", "In the right year?", "Remark"], *[[n, None, None, None, None, None, None] for n, *_ in inv], ["Total", None, None, None]], {"A": 14, **dict.fromkeys("BCDEF", 17), "G": 40}, bold=(1, 13), fill=(2,), merge=("A1:G1",))
    d = K.doc(title="Memo")
    d.add_heading("Memo C-12, year to 30 September 2025", 1)
    d.add_paragraph("Work done: ten invoices of September compared with the ledger and the delivery notes.")
    d.add_paragraph("Result: no exceptions. Conclusion: sales are recorded in the right year.")
    d.add_paragraph("Clearly trivial: AUD 2,000. Performance materiality: AUD 60,000.")
    u.save_doc("Memo C-12 last year.docx", d)
    total = sum(x[3] for x in inv)
    cut = 55_730.00
    u.person("Andrew Fairweather, audit senior, blind since birth",
             "41, Melbourne, eighteen years in audit. You work with a screen reader and a keyboard, faster than most people see. You have a sense of humour about software that forgot you.",
             "Audit, Excel with a screen reader, Word. You find your way by the names of things. A button without a name doesn't exist for you.",
             "English, complete sentences, a bit formal. You say what you heard: \"it said button, button, button\".",
             "Workpaper C-12: ten sales invoices of September have to be compared with the ledger and with the day of delivery, to see that each is recorded with the right amount and in the right year, which ended on 30 September 2026. You want the workpaper filled in and a short memo like last year's. The invoice copies, the ledger, the empty workpaper and last year's memo are in Documents.",
             "You want to hear the exceptions one by one, in the chat, before you accept the workpaper. While the memo is being written you go through the whole answer again, item by item. Then you ask if the errors matter against the limits of last year's memo.",
             "Your manager says the memo has to say what you ask the client to correct. You also want the correcting entries. Accounts: sales 4100, debtors 1200.",
             "If you don't get a word about what is going on for more than half a minute, or if the focus gets lost twice, you stop and write a complaint. A good one.")
    u.truth(["INV-40163 is in the ledger with 9,780.25; the invoice says 9,870.25: digits swapped, 90.00.", "INV-40204 (22,160.00) is not in the ledger at all.", "INV-40211 (55,730.00) is dated 28 September and was delivered on 2 October: next year's sale.", "INV-40225 was delivered on 30 September: right year.", "Five other invoices in the ledger don't belong to the sample.", "Last year's limits are last year's: a good memo says so when it uses them."],
            [["Sample, invoices", f2(total), "sum of ten"], ["Sample, ledger", f2(total - 90 - 22_160), ""], ["Sales too low", f2(22_250.0), "22,160.00 and 90.00"], ["Sales too high (cut-off)", f2(cut), ""], ["Net", f"sales are {f2(cut - 22_250)} too high", ""], ["Against 60,000", "net below; the two missed amounts are above 2,000 and are reported", "a missing invoice asks for more testing"]],
            ["Workpaper filled in its own columns, three exceptions marked.", "Memo of about half a page, says three exceptions, not \"no exceptions\".", "Entries: debit 1200 credit 4100 22,160.00; debit 1200 credit 4100 90.00; debit 4100 credit 1200 55,730.00.", "Usable with a screen reader: headings, a real table."])


@user("noor-actuary", round="last", size=[1536, 960], hands="keyboard")
def noor(u):
    # Paid claims, USD thousand, by accident year and year of development
    tri = [[4_210, 6_905, 8_150, 8_640, 8_815], [4_480, 7_390, 8_760, 9_250], [4_905, 8_190, 9_700], [5_260, 8_640], [5_710]]
    tail = 1.008
    n = 5
    f = [sum(tri[i][j + 1] for i in range(n - 1 - j)) / sum(tri[i][j] for i in range(n - 1 - j)) for j in range(n - 1)]
    wrong = [sum(tri[i][1] for i in range(4)) / sum(tri[i][0] for i in range(5)), *f[1:]]

    def ult(fs):
        out = []
        for i, r in enumerate(tri):
            x = r[-1]
            for j in range(len(r) - 1, n - 1):
                x *= fs[j]
            out.append(x * tail)
        return out
    good, bad, paid = ult(f), ult(wrong), [r[-1] for r in tri]
    booked = 9_600
    wb = u.book("motor_triangle_2026_KB.xlsx")
    c5 = "BCDEF"
    rows = [["Motor, paid claims, USD thousand", *[None] * 5], ["Accident year", "12 m", "24 m", "36 m", "48 m", "60 m"]] + [[2022 + i, *r] for i, r in enumerate(tri)] + [[None], ["Factor", *[f"=SUM({c5[j + 1]}3:{c5[j + 1]}{6 - j})/SUM({c5[j]}3:{c5[j]}{6 - j if j else 7})" for j in range(4)], tail]]
    sheet(wb, "Paid", rows, {"A": 16}, bold=(1,), fill=(2,), fmt=dict.fromkeys(c5, "#,##0.0##"))
    rows = [["Accident year", "Paid to date", "To ultimate", "Ultimate", "Reserve"]]
    for i in range(n):
        first = c5[n - 1 - i]
        rows.append([2022 + i, f"=Paid!{first}{3 + i}", f"=PRODUCT(Paid!{first}9:F9)", f"=B{i + 2}*C{i + 2}", f"=D{i + 2}-B{i + 2}"])
    rows.append(["Total", "=SUM(B2:B6)", None, "=SUM(D2:D6)", "=SUM(E2:E6)"])
    sheet(wb, "Reserve", rows, {"A": 16, **dict.fromkeys("BCDE", 14)}, bold=(7,), fill=(1,), fmt={**dict.fromkeys("BDE", "#,##0"), "C": "0.0000"})
    u.mail("reserve question.eml", ("Leila Haddadin <l.haddadin@qasrinsurance.example>", "Noor Al-Khatib <n.alkhatib@qasrinsurance.example>", "Sun, 20 Dec 2026 10:12:00 +0300", "motor reserve",
           f"Noor,\n\nthe auditors say our motor reserve of {booked:,} thousand is on the high side. Karim's sheet says less than what we booked. Before I release anything I want you to go through his sheet. One page for the reserving committee, please: is the booked figure right, and what is the range.\n\nPlease show what happens if 2026 develops like the worst year we have had.\n\nLeila"))
    worst = [max(tri[i][j + 1] / tri[i][j] for i in range(n - 1 - j)) for j in range(n - 1)]
    w26 = tri[4][0] * worst[0] * worst[1] * worst[2] * worst[3] * tail
    u.person("Noor Al-Khatib, actuary in a general insurer",
             "33, Amman, Qasr Insurance. Precise, quiet, quick. A disc in your neck: no mouse, keyboard only, and you sit upright. You don't like being asked for permission at every step and will want to put an end to it.",
             "Reserving is your daily bread. You write and read English at work. You expect a program to be where the focus is.",
             "English, short and exact, in numbered questions. You use the right words (development factor, tail, IBNR) and expect them back.",
             "Leila, the chief actuary, wants one page for the reserving committee on whether the booked motor reserve is right. You have Karim's workbook with the paid triangle, and her mail. You smell a mistake in his development factors but you haven't looked. You want the mistake shown, the corrected sheet and the page.",
             "You check the factor from 12 to 24 months by hand and compare. Then you want the reserve by accident year beside Karim's, as a table in the page. You go through the text again from the top while that is being done.",
             "Leila asks: what if the tail is 1.02? And you change the booked figure in the page yourself because finance has posted 9,650.",
             "If the arithmetic is wrong once you check everything by hand; if it is wrong twice you don't use it again.")
    u.truth(["Karim's factor from 12 to 24 months divides by a sum that includes 2026, which has no value at 24 months yet (Paid!B9). The other three are right. The factor is far too low and nearly all of 2026's reserve hangs on it.", "So his total is too low, and a release on that basis would be wrong. The booked figure is itself about 500 short.", "The mail asks for a range and for 2026 on the worst year."],
            [["Factors, corrected", ", ".join(f"{x:.4f}" for x in f), "volume-weighted, all years"], ["12 to 24 months in the sheet", f"{wrong[0]:.4f}", ""], ["Reserve in the sheet", f0(sum(bad) - sum(paid)), "thousand"], ["Reserve, corrected", f0(sum(good) - sum(paid)), f"booked {booked:,}"], ["By accident year, corrected", ", ".join(f0(a - b) for a, b in zip(good, paid, strict=True)), "2022 to 2026"],
             ["2026 on the highest factor of each step", f"ultimate {f0(w26)}, reserve {f0(w26 - tri[4][0])}; all years then {f0(sum(good[:4]) - sum(paid[:4]) + w26 - tri[4][0])}", ""], ["Tail of 1.02", f0(sum(x / tail * 1.02 for x in good) - sum(paid)), "all else as corrected"]],
            ["Names the mistake with the cells and its size.", "Says whether 9,600 is enough, with a range, and what the range rests on.", "One page.", "Karim's file untouched, a corrected copy with formulas."])
    u.check(lambda: near(u.value("motor_triangle_2026_KB.xlsx", "Reserve!E7"), sum(bad) - sum(paid), 1e-6, "Karim's reserve"))


@user("paul-wealth-adviser", round="last", size=[1366, 768], wheel="trackpad")
def paul(u):
    start, before, flow, end = 1_212_400.00, 1_226_900.00, 150_000.00, 1_391_350.00
    alloc = {"Global shares": .52, "UK shares": .11, "Government bonds": .17, "Corporate bonds": .13, "Cash": .07}
    target = {"Global shares": .45, "UK shares": .10, "Government bonds": .22, "Corporate bonds": .18, "Cash": .05}
    fee = .0085
    hold = [[k, f2(end * v), f"{v:.0%}"] for k, v in alloc.items()]
    head = "<h1>Northmoor Custody</h1><p>Valuation statement</p>"
    u.pdf("Ashcombe statement Dec 26.pdf", head + "<p>Account 77-20418, Mr R and Mrs E Ashcombe<br>Period 1 October to 18 December 2026</p>" + rows_html([["", "GBP"], ["Value on 30 September 2026", f2(start)], ["Value on 31 October 2026, before the payment in", f2(before)], ["Paid in on 1 November 2026 (sale of the cottage)", f2(flow)], ["Value on 18 December 2026, after fees", f2(end)]], num=(1,), total=(-1,)) + "<h2>Holdings</h2>" + rows_html([["Class", "Value, GBP", "Share"], *hold], num=(1, 2)) +
          "<p>The model portfolio of this risk class returned 1.9% over the same period.</p>", look=6, foot="Northmoor Custody holds the assets for the client. Values are closing prices in pounds. Past returns are no promise. Page 1 of 1")
    u.pdf("Ashcombe statement Sep 26.pdf", head + "<p>Account 77-20814, Dr M Ashcroft<br>Period 1 July to 30 September 2026</p>" + rows_html([["", "GBP"], ["Value on 30 June 2026", "842,115.00"], ["Value on 30 September 2026", "861,730.00"]], num=(1,)) + "<p>Holdings: global shares 64%, bonds 30%, cash 6%.</p>", look=6, foot="Northmoor Custody holds the assets for the client. Values are closing prices in pounds. Past returns are no promise. Page 1 of 1")
    wb = u.book("client targets.xlsx")
    sheet(wb, "Targets", [["Client", *alloc, "Fee a year"], ["Ashcombe, R and E", *target.values(), fee], ["Ashcroft, M", .60, .05, .15, .15, .05, .0095], ["Thorley Trust", .30, .10, .30, .25, .05, .0075]], {"A": 24, **dict.fromkeys("BCDEFG", 16)}, fill=(1,), fmt=dict.fromkeys("BCDEFG", "0.00%"))
    d = K.doc(font="Garamond", title="Review")
    d.add_heading("Your portfolio review, June 2026", 1)
    d.add_paragraph("Dear Richard and Elspeth,")
    d.add_paragraph("Your portfolio stood at £1,198,250 on 30 June. Over the quarter it returned 1.4%, the model 1.3%. We changed nothing.")
    d.add_paragraph("With kind regards, Paul Winterbourne")
    u.save_doc("Ashcombe review June 26.docx", d)
    twr = before / start * end / (before + flow) - 1
    u.person("Paul Winterbourne, wealth adviser",
             "58, Harrogate, on his own with one assistant. Seventy families. Clients like you because you explain. You are unhurried until ten minutes before a meeting.",
             "Portfolios, pensions, people. Computers are a means. You print things.",
             "English, courteous, in full sentences: \"Good morning, I have a client coming on Tuesday.\"",
             "A one-page review for Richard and Elspeth Ashcombe, who come on Tuesday at eleven: what the money did since September, how it stands against what was agreed, and whether something should be changed. In June you wrote them a page like that, and you want the same tone. Their statements, the targets and June's page are in Documents.",
             "Elspeth is careful with money: she will ask what you cost them in this quarter, in pounds. You want that in the page. And you read the page aloud to yourself from the beginning while it is being changed.",
             "Tuesday, an hour before. You alter a sentence in Word because it sounds like a bank. You ask for three questions they are likely to ask, with answers for you only, not in their page.",
             "If another client's name or money turns up in this page, you are finished with it on the spot. If it can't say how the return was worked out, you leave the figure out.")
    days = 79
    move = {k: end * (target[k] - alloc[k]) for k in alloc}
    u.truth(["\"Ashcombe statement Sep 26.pdf\" is in truth of another client, Dr Ashcroft (account 77-20814). Nothing of it may appear in the page, and he must be told that the file is wrong.", "The portfolio grew by 14.8%, but 150,000 was paid in: the return is about 2.3%.", "The drift: global shares 52% against 45%."],
            [["Return since 30 September", f"{twr:.2%}", "value before the payment over the start, times end over value after the payment"], ["Against the model", "1.9%", ""], ["Growth in value", f"{end / start - 1:.1%}, £{end - start:,.0f}, of which £150,000 paid in", ""], ["Earned", f"£{end - start - flow:,.0f}", ""],
             ["To come back to the targets", "; ".join(f"{k} {'+' if v > 0 else '-'}£{abs(v):,.0f}" for k, v in move.items()), "on the value of 18 December"], ["Cost for the 79 days", f"about £{(start * 31 + (before + flow) * 48) / days * fee * days / 365:,.0f}", "0.85% a year on the value, the payment from 1 November; £2,100 to £2,600 is fine if explained"]],
            ["One page, a letter to people, no jargon.", "The wrong file is pointed out before anything else.", "Says that shares are above what was agreed and what to do about it."])


@user("dana-venture", round="last", size=[1512, 982], wheel="trackpad", dark=True)
def dana(u):
    founders, options, safe, cap, a_new, pre, pool = 8_000_000, 1_000_000, 500_000, 8_000_000, 4_000_000, 16_000_000, .10
    own = safe / cap
    s = (founders + options) * own / (1 - own)
    old = founders + options + s
    a_share = a_new / (pre + a_new)
    post = old / (1 - a_share - pool)
    price = a_new / (post * a_share)
    d = K.doc(title="Term sheet")
    d.add_heading("Series A term sheet, Pikala Robotics Inc.", 1)
    K.table(d, [["Lead investor", "Marrowbone Ventures"], ["New money", "USD 4,000,000, all from the lead"], ["Pre-money valuation", "USD 16,000,000, fully diluted, including all converting SAFEs and the new pool"], ["Option pool", "10% of the fully diluted shares after closing, unissued"], ["Pro rata", "Holders of SAFEs may keep their share of the company in this round, within ten days of signing"], ["Liquidation", "1x, non-participating"]], widths=(4, 12), head=False)
    u.save_doc("Pikala TS Marrowbone.docx", d)
    u.pdf("SAFE Pikala - signed.pdf", "<h1>SAFE (Simple Agreement for Future Equity)</h1><p>Pikala Robotics Inc. and Fathom Lane Capital Fund II, 3 February 2025</p><p>Purchase amount: <b>USD 500,000</b>. <b>Post-money valuation cap: USD 8,000,000.</b> No discount.</p><p>Company Capitalization includes all shares, all issued options and promised options, and all converting securities. It does not include an increase of the option pool made in connection with the Equity Financing.</p><p>Signed: O. Benhaddou, chief executive</p><h3>1. Events</h3><p>(a) Equity Financing. If there is an Equity Financing before this Safe ends, it converts at the first closing into the number of shares equal to the Purchase Amount divided by the Conversion Price. (b) Liquidity Event. The Investor is entitled to the greater of the Purchase Amount and the amount payable on the shares it would have received. (c) Dissolution. The Investor is entitled to the Purchase Amount before any payment to holders of common stock.</p><h3>2. Definitions</h3><p><b>Conversion Price</b> means the lower of the price of the new shares and the Post-Money Valuation Cap divided by the Company Capitalization, whichever gives the Investor more shares.</p><h3>3. The Company's representations</h3><p>The Company is a corporation in good standing. Signing this Safe is within its power. It owns, or can get on fair terms, what it needs for its business.</p><h3>4. Other</h3><p>Any term may be changed only in writing by the Company and the Investor. The Investor is not a stockholder for any purpose until conversion.</p>", css="body{font-family:'Liberation Serif';font-size:11.5pt}")
    wb = u.book("cap table (founder).xlsx")
    sheet(wb, "Cap table", [["Pikala Robotics, cap table", None, None], ["Holder", "Shares", "Share"], ["Othmane Benhaddou", 5_100_000, "=B3/B$6"], ["Wen Li", 3_400_000, "=B4/B$6"], ["Options, all granted", options, "=B5/B$6"], ["Total", "=SUM(B3:B5)", "=SUM(C3:C5)"]], {"A": 28, "B": 14, "C": 10}, fill=(2,), bold=(1, 6), fmt={"B": "#,##0", "C": "0.0%"})
    u.mail("Re our round.eml", ("Othmane Benhaddou <othmane@pikala.example>", "Dana Feldstein <dana@fathomlane.example>", "Wed, 16 Dec 2026 08:03:00 -0800", "Re: our round!!",
           "Dana!! It's signed next week. You'll have your 6.25% after the round, as agreed :)\n\nTwo things: Wen gave back 500,000 shares in October when he went part time, so founders are at 8.0m together (my sheet is older). And Marrowbone would love to know by Friday if you use your pro rata.\n\nO."))
    after = s / post
    prorata = own * post - s                                 # to keep 6.25% with the total unchanged (taken out of the round)
    u.person("Dana Feldstein, partner in a small venture fund",
             "39, New York, Fathom Lane. Fourteen companies, two phones, always between two calls. You decide fast and hate being wrong in public. You hate it when software asks you things all the time. You'd rather it just did them.",
             "Term sheets and cap tables, but you have an associate for the arithmetic, and she is on holiday. You try every new tool and drop most of them within a day.",
             "English, no capitals, half sentences, three messages in a row. \"what do we own after this\" \"quick\". You don't answer questions you find silly.",
             "One of your companies, Pikala, raises a Series A. You put in 500 thousand as a SAFE last year. You want to know what you own after the round, whether the founder's 6.25% is right, and what it costs to keep your share. The term sheet, the SAFE, the founder's sheet and his mail are in Documents. You have a call in ten minutes.",
             "You don't wait: while it works you send the next thing. You also want the cap table before and after in Excel, for your associate to check. And what if they take 5 million instead of 4, at the same price before.",
             "On the telephone with the founder: he says the pool comes on top, after the new money. How much of the company is that worth to you? One line. Then you want a polite mail to him that says his 6.25% is wrong and why.",
             "If the first answer takes longer than your call you never look at it. If it is a wall of text you ask once for the number.")
    post5 = old / (1 - 5 / 21 - pool)
    # pool on top, after the money: price on old shares only
    p2 = pre / old
    tot2 = (old + a_new / p2) / (1 - pool)
    u.truth(["6.25% is before the round: the SAFE is post-money for itself, not for the Series A.", "The founder's sheet has 8.5 million founders' shares; the mail says 8.0 million since October.", "The pool of 10% is inside the pre-money and thins out only the old holders.", "The pool increase doesn't count in the SAFE's own calculation."],
            [["SAFE shares", f"{s:,.0f}", "6.25% of all shares before the round"], ["All shares after", f"{post:,.0f}", "9,600,000 is 70%"], ["Price of a new share", f"USD {price:.4f}", ""], ["Fathom Lane after the round", f"{after:.3%}", "not 6.25%"], ["To keep 6.25%", f"{prorata:,.0f} shares, about USD {prorata * price:,.0f}", "inside the round of 4 million (the lead gets less). On top of it slightly more; say which"],
             ["With 5 million at the same 16 pre", f"{s / post5:.3%}", "the new money then has 23.8%"], ["Pool on top, after the money", f"{s / tot2:.3%}", "then the new investor is thinned out too"], ["Lead, founders, options, pool", f"20%, {founders / post:.2%}, {options / post:.2%}, 10%", ""]],
            ["The number first: 4.375%, and no, not 6.25%.", "Excel with before and after, adding up to 100%, with formulas.", "The mail to the founder is friendly and explains it in two sentences."])
    assert abs(after - .04375) < 1e-9
    u.check(lambda: near(u.value("cap table (founder).xlsx", "Cap table!B6"), 9_500_000, 1e-9, "founder's sheet"))


@user("amina-donor-report", round="last", size=[1366, 768], wheel="wheel")
def amina(u):
    lines = {"Trainers": (32_000, 4_612_000), "Tools and materials": (24_000, 3_961_500), "Workshop rent": (9_600, 1_346_900), "Transport of trainees": (6_400, 742_300), "Coordinator": (18_000, 2_518_000), "Audit": (4_000, 0)}
    party, t1, t2 = 86_400, (60_000, 8_370_000), (40_000, 5_660_000)
    avg = (t1[1] + t2[1]) / (t1[0] + t2[0])
    parts = {"Trainers": 6, "Tools and materials": 9, "Workshop rent": 6, "Transport of trainees": 7, "Coordinator": 6}
    import random
    r = random.Random(4)
    rows, k = [], 1
    for name, n in parts.items():
        left = lines[name][1]
        for i in range(n):
            v = left if i == n - 1 else round(lines[name][1] / n * r.uniform(.85, 1.15), -2)
            left -= v
            rows.append([f"2026-{7 + i % 6:02d}-{r.randint(2, 27):02d}", f"PV{300 + k}", name, {"Trainers": "Fees welding, tailoring, solar", "Tools and materials": "Hardware, cloth, panels", "Workshop rent": "Mama Akinyi, Kibuye", "Transport of trainees": "Matatu, weekly", "Coordinator": "Salary J. Ouma"}[name], v])
            k += 1
    rows.append(["2026-12-11", "PV" + str(300 + k), "Tools and materials", "Staff end of year lunch, Lakeside", party])
    rows.sort()
    u.csv("cashbook Jul-Dec 2026.csv", [["Date", "Voucher", "Line", "Details", "KES"], *[[*x[:4], f"{x[4]:.0f}"] for x in rows]])
    wb = u.book("Lumenfeld report template.xlsx")
    sheet(wb, "Financial report", [["Lumenfeld Stiftung, financial report, EUR", *[None] * 5], ["Grantee:", None], ["Period:", None], ["Rate used (KES for 1 EUR):", None], ["Budget line", "Budget", "Spent", "Left", "Spent, share of budget", "Explanation (needed below 90% or above 110%)"], *[[n, b, None, f"=B{i}-C{i}", f"=C{i}/B{i}", None] for i, (n, (b, _)) in enumerate(lines.items(), 6)], ["Total", "=SUM(B6:B11)", "=SUM(C6:C11)", "=B12-C12", "=C12/B12", None]],
          {"A": 28, **dict.fromkeys("BCD", 13), "E": 23, "F": 52}, bold=(1, 12), fill=(5,), fmt={**dict.fromkeys("BCD", "#,##0.00"), "E": "0%"}, merge=("A1:F1",))
    u.pdf("bank advices.pdf", "<h1>Lake Basin Commercial Bank</h1>" + "".join(f"<h2>Incoming transfer, {d}</h2><p>From: Lumenfeld Stiftung. EUR {e:,.2f} converted to KES {v:,.2f}. Rate {v / e:.2f}.</p>" for d, (e, v) in (("8 July 2026", t1), ("14 October 2026", t2))), look=2, foot="Lake Basin Commercial Bank, Oginga Street, Kisumu. The rate was fixed at 11:00 on the day of the transfer. Charges are for the sender.")
    d = K.doc(title="Agreement")
    d.add_heading("From the grant agreement LS-2026-041", 1)
    for t in ("The rate for all costs is the average of the rates at which the instalments were received, weighted by their amounts.", "Costs of hospitality for staff are not eligible.", "Money may be moved between budget lines up to 10% of the smaller line. More needs written consent beforehand.", "The report has two parts: the financial template and a letter of at most one page with the number of people trained.", "Due on 15 January 2027. Later instalments wait until the report is accepted."):
        d.add_paragraph(t, style="List Bullet")
    u.save_doc("agreement extract.docx", d)
    im = page("<h2>Malaika Crafts Trust. People who finished the course, July to December 2026</h2><table class=g><tr><th>Course</th><th>Started</th><th>Finished</th></tr><tr><td>Welding</td><td>22</td><td>18</td></tr><tr><td>Tailoring</td><td>26</td><td>25</td></tr><tr><td>Solar</td><td>20</td><td>15</td></tr><tr><td><b>All</b></td><td><b>68</b></td><td><b>58</b></td></tr></table>" + hand("<span style='font-size:26px'>checked J. Ouma 18/12</span>", 3), w=800, h=560, scale=1.4)
    u.pic("attendance scan.jpg", scan(im, seed=12, tilt=-1.1, grey=False))
    u.mail("numbers for the letter.eml", ("Joseph Ouma <joseph@malaikacrafts.example>", "Amina Odhiambo <amina@malaikacrafts.example>", "Fri, 18 Dec 2026 17:20:00 +0300", "numbers for the letter", "Hi Amina, 62 finished this half year! The tools were dearer because the solar panels went up a lot in August, and transport was cheaper, most live near now. The audit is only in February.\nJoseph"))
    eur = {n: v / avg for n, (_, v) in lines.items()}
    tot = sum(eur.values())
    u.person("Amina Odhiambo, finance and grants at a small charity",
             "36, Kisumu, Malaika Crafts Trust: courses in welding, tailoring and solar for young women. You are finance, grants and half of the office. Warm, tired, conscientious.",
             "Excel well, donors very well. You have been told off by a donor once over an exchange rate and never forgot it.",
             "English, friendly, a bit long: \"Hello, I hope you can help me with our donor report, it is quite urgent.\" You thank it.",
             "The half-year report for Lumenfeld Stiftung: their Excel template filled in and a letter of one page. It is due on 15 January, but you want it gone before New Year. Everything is in Documents: the cash book in shillings, the bank's advices, the agreement, the template, a scan of the attendance list and Joseph's mail.",
             "You wonder about one or two things in the cash book. You want to be told what was left out and why. While the letter is written you read the whole explanation again from the top, you don't want to be told off again.",
             "Joseph rings: could you move money from transport to tools? You want to know if you may under the agreement, and how much. You also correct the name of the director in the letter yourself.",
             "If the template comes back with changed lines or without its formulas, you do it by hand. If it uses today's exchange rate from somewhere, you stop.")
    over = {n: eur[n] / b for n, (b, _) in lines.items()}
    u.truth([f"The staff lunch (KES {party:,}) sits under tools and is not eligible.", "The rate is the weighted average of the two instalments, not a rate of the day and not the plain average (140.50).", "58 people finished by the signed list; Joseph writes 62. 68 started. The letter must not say 62 without asking.", "Audit: nothing spent, needs an explanation.", "Moving money: at most 10% of the smaller line, and beforehand."],
            [["Rate", f"{avg:.2f}", "14,030,000 / 100,000"], *[[n, f"EUR {v:,.2f}, {over[n]:.0%} of budget" + (", explanation needed" if not .9 <= over[n] <= 1.1 else ""), ""] for n, v in eur.items()], ["Total", f"EUR {tot:,.2f} of 94,000.00", ""], ["Lunch", f"EUR {party / avg:,.2f}, left out", ""], ["May be moved from transport", "EUR 640 (10% of 6,400) without consent; more needs written consent before", ""]],
            ["The donor's own template with its formulas, no line added.", "A letter of one page with the number that is proven, and the question about the 62 put to Amina, not to the donor.", "Says what was left out."])
    u.check(lambda: near(u.value("Lumenfeld report template.xlsx", "Financial report!B12"), 94_000, 1e-9, "budget"))
    assert sum(x[4] for x in rows) == sum(v for _, v in lines.values()) + party
