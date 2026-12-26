"""Users of the last round who are quick, or who hardly use computers."""
from ukit import K, ar, f2, hand, near, page, photo, rows_html, sheet, user


@user("marcus-equity-analyst", round="last", size=[1920, 1080], wheel="wheel", dark=True)
def marcus(u):
    # USD million, third quarter
    act = {"Revenue": (842.6, 861.0, 803.1), "Gross profit": (318.5, 329.8, 306.0), "Adjusted EBITDA": (131.4, 128.9, 121.7), "Net income": (58.2, 61.5, 55.9)}
    eps = (.71, .74, .67)
    one = 9.5
    u.pdf("Hollowell Q3 release.pdf", "<h1>Hollowell Outdoor Brands reports third quarter fiscal 2026</h1><p>17 December 2026, 7:00 a.m. Eastern</p>" + rows_html([["USD million", "Q3 2026", "Q3 2025"], *[[k, f"{a:,.1f}", f"{c:,.1f}"] for k, (a, _, c) in act.items()], ["Diluted earnings per share, USD", f"{eps[0]:.2f}", f"{eps[2]:.2f}"], ["Inventories", "512.0", "448.3"]], num=(1, 2)) +
          f"<p>Adjusted EBITDA includes USD {one} million from the settlement of a customs case. Without it adjusted EBITDA would have been USD {131.4 - one:.1f} million.</p><h2>Outlook for fiscal 2026</h2><p>Revenue of USD 3.42 to 3.46 billion (before: 3.48 to 3.55). Adjusted EBITDA of USD 505 to 515 million (unchanged).</p><p class=s>Fiscal 2026 ends on 31 January 2027.</p><h2>Quarter in short</h2><p>Sales in own shops rose by 9%, sales to retailers by 2%. North America was up 3%, Europe 10%, half of it from the exchange rate. Gross margin was 37.8% against 38.1%: more discounts on winter jackets, lower freight. Inventories are higher because spring goods came in earlier than last year.</p><p>“We are pleased with the progress of our brands in a careful market,” said Dale Whitcombe, chief executive.</p>", look=3, foot="Adjusted figures leave out items described in the tables on page 7. Forward-looking statements are subject to risks. Investor line: +1 555 0100")
    wb = u.book("consensus_Hollowell.xlsx")
    sheet(wb, "Q3", [["USD million", "Consensus Q3", "Our estimate"], *[[k, b, round(b * 1.01, 1)] for k, (_, b, _) in act.items()], ["EPS", eps[1], .75], ["FY26 revenue", 3_505, 3_520], ["FY26 adjusted EBITDA", 512, 516]], {"A": 28, "B": 16, "C": 16}, fill=(1,), fmt=dict.fromkeys("BC", "#,##0.0#"))
    u.person("Marcus Obuya, equity analyst",
             "33, New York, consumer brands. It is ten past seven in the morning, the results are ten minutes old and the market opens at half past nine. The sales people want something at a quarter to eight. No time for questions: anything that wants a yes from you every minute gets switched off, if you can find where.",
             "Results, consensus, guidance. You type without looking. You never read instructions.",
             "English, telegram style: \"need flash note hollowell, actual vs cons, 150 words max\".",
             "A flash note of 150 words with a table of actual against consensus that goes straight into an email. The release and the consensus are in Documents. That's all, and fast.",
             "You see that EBITDA beat. You distrust it and ask what's in it.",
             "You want the same table for the full year outlook, middle of the range against consensus, two lines.",
             "At a quarter to eight without a text you write it yourself. If the table falls apart in the mail, also.")
    u.truth([f"The beat in adjusted EBITDA is a one-off: {one} million from a customs case. Without it {131.4 - one:.1f}, a miss of {(131.4 - one) / 128.9 - 1:.1%}.", "Revenue outlook cut; EBITDA outlook unchanged, which now needs more margin.", "Inventories up 14% on sales up 5%."],
            [[k, f"{a:,.1f} against {b:,.1f}: {a / b - 1:+.1%}; a year ago {c:,.1f} ({a / c - 1:+.1%})", ""] for k, (a, b, c) in act.items()] + [["EPS", f"{eps[0]:.2f} against {eps[1]:.2f}: {eps[0] / eps[1] - 1:+.1%}", ""], ["Outlook, middle", f"revenue 3,440 against 3,505 ({3440 / 3505 - 1:+.1%}); EBITDA 510 against 512 ({510 / 512 - 1:+.1%})", ""]],
            ["At most 150 words, first sentence says miss and cut outlook.", "The one-off is in the first answer, not only when asked.", "Table survives the mail."])


@user("wei-portfolio-manager", round="last", size=[1440, 900], wheel="trackpad")
def wei(u):
    S = [("Technology", .31, .26, .042, .051), ("Financials", .18, .22, .021, .018), ("Industrials", .16, .14, -.012, .006), ("Health care", .12, .15, .033, .027), ("Consumer", .15, .15, .008, .011), ("Energy", .05, .08, -.041, -.036), ("Cash", .03, 0, .003, 0)]
    rp, rb = sum(w * r for _, w, _, r, _ in S), sum(b * q for _, _, b, _, q in S)
    al = [(w - b) * (q - rb) for _, w, b, _, q in S]
    se = [b * (r - q) for _, w, b, r, q in S]
    it = [(w - b) * (r - q) for _, w, b, r, q in S]
    fee = .0015
    wb = u.book("Q4 weights and returns.xlsx")
    sheet(wb, "Q4", [["Straits Harbour Equity Fund, 1 October to 18 December 2026, USD", *[None] * 4], ["Sector", "Fund weight", "Index weight", "Fund return", "Index return"], *[list(x) for x in S], ["Total", "=SUM(B3:B9)", "=SUM(C3:C9)", "=SUMPRODUCT(B3:B9,D3:D9)", "=SUMPRODUCT(C3:C9,E3:E9)"]], {"A": 20, **dict.fromkeys("BCDE", 14)}, fill=(2,), bold=(1, 10), fmt=dict.fromkeys("BCDE", "0.0%"), merge=("A1:E1",))
    d = K.doc(title="Commentary")
    d.add_heading("Straits Harbour Equity Fund. Commentary, third quarter 2026", 1)
    d.add_paragraph("The fund returned 3.6% before fees against 3.1% for the index. Most of the difference came from the choice of shares in technology. We added to industrials in September.")
    d.add_paragraph("Fees are 0.15% a quarter. All returns are in US dollars.")
    u.save_doc("Commentary Q3.docx", d)
    u.mail("one page for the pension board.eml", ("Adeline Koh <a.koh@straitsharbour.example>", "Wei Jun Tan <wj.tan@straitsharbour.example>", "Mon, 21 Dec 2026 10:20:00 +0800", "one page for the pension board",
           "Hi Wei\n\nThe pension board wants to understand why we are behind this quarter. One page, plain English, one picture. They are teachers and engineers. And tell them if we would do it again.\n\nPlease state returns AFTER fees, they complained last time.\n\nAdeline"))
    u.person("Tan Wei Jun, portfolio manager",
             "44, Singapore. You run an equity fund of 600 million. Reflective, exact, allergic to excuses.",
             "Performance, risk, attribution. You can do it by hand and check it that way.",
             "English, measured, a little dry. You write full sentences and few of them.",
             "One page for a pension board that explains why the fund is behind the index this quarter, with one picture, as Adeline asks in her mail. The weights and returns, last quarter's commentary and the mail are in Documents.",
             "You compare the split with your own rough sum. You want technology explained properly: you had more of it and still lost there. You read the page from the top once more while the picture is being changed.",
             "Adeline wants the split as a table in Excel with formulas, for compliance. You soften one sentence in the page by hand.",
             "If the parts don't add up to the whole, you're done. If it makes excuses for you, you tell it so and try once more.")
    assert abs(sum(w for _, w, *_ in S) - 1) < 1e-9 and abs(sum(b for _, _, b, *_ in S) - 1) < 1e-9
    u.truth(["The board wants returns after fees; the sheet is before fees (0.15% a quarter, in last quarter's text).", "More technology than the index helped, the shares chosen in it cost more.", "Energy: less of a falling sector helped.", "The period ends on 18 December: it isn't a whole quarter. Must be said."],
            [["Fund before fees", f"{rp:.2%}", ""], ["Fund after fees", f"{rp - fee:.2%}", "0.15% for the quarter; a share of it for the shorter time is also right if said"], ["Index", f"{rb:.2%}", ""], ["Behind, before and after fees", f"{rp - rb:.2%} and {rp - fee - rb:.2%}", ""], ["Weights", f"{sum(al):+.2%}", ", ".join(f"{s[0]} {a:+.2%}" for s, a in zip(S, al, strict=True))], ["Choice of shares, with the cross term", f"{sum(se) + sum(it):+.2%}", ", ".join(f"{s[0]} {a + b:+.2%}" for s, a, b in zip(S, se, it, strict=True))], ["Technology in all", f"{al[0] + se[0] + it[0]:+.2%}", ""]],
            ["One page for teachers and engineers, no \"attribution\", \"alpha\" or \"basis points\".", "One picture that shows where it was lost.", "Parts add up to the difference.", "An honest answer to \"would we do it again\", marked as the manager's to confirm."])
    assert abs(sum(al) + sum(se) + sum(it) - (rp - rb)) < 1e-12
    u.check(lambda: near(u.value("Q4 weights and returns.xlsx", "Q4!D10"), rp, 1e-9, "fund"))


@user("edith-pension-letters", round="last", size=[1366, 768], wheel="wheel", zoom=1.5)
def edith(u):
    a, b_, lump = 412.60, 318.20, 21_400
    old = 402.15
    gap = a - b_
    im1 = page("<h1>Farthingdale Mutual Pensions</h1><p>Mrs E Partridge, 14 Tanner's Row, Ludbrook</p><p>9 December 2026. Our reference FM/2207/EP</p><p>Dear Mrs Partridge,</p><p>We are sorry for your loss. You can now choose how your late husband's pension is paid to you:</p>"
               f"<p><b>Choice A.</b> A monthly pension of &pound;{a:.2f}, for as long as you live. It rises by 2% every April.</p><p><b>Choice B.</b> One payment of &pound;{lump:,} now, and a monthly pension of &pound;{b_:.2f} for as long as you live. It does not rise.</p>"
               "<p>Please return the enclosed form by <b>29 January 2027</b>. If we do not hear from you by then, we shall pay choice A.</p><p>Tax may be due on the monthly pension. We cannot give advice.</p><p>This letter replaces our letter of 2 November, which had a mistake in it.</p><p>Yours sincerely,<br>D. Prewett</p>", w=900, h=1250, scale=1.4, css="body{font-family:Georgia,'Liberation Serif',serif;font-size:17px}")
    im2 = page("<h1>Farthingdale Mutual Pensions</h1><p>Mrs E Partridge, 14 Tanner's Row, Ludbrook</p><p>2 November 2026. Our reference FM/2207/EP</p><p>Dear Mrs Partridge,</p><p>You can choose:</p>"
               f"<p><b>Choice A.</b> A monthly pension of &pound;{old:.2f} for life, rising by 2% every April.</p><p><b>Choice B.</b> &pound;24,100 now and a monthly pension of &pound;{b_:.2f} for life.</p><p>Please reply by 15 January 2027.</p><p>D. Prewett</p>", w=900, h=1000, scale=1.4, css="body{font-family:Georgia,'Liberation Serif',serif;font-size:17px}")
    u.pic("IMG_0031.jpg", photo(im1, seed=41, turn=-2.6, lean=.045))
    u.pic("IMG_0030.jpg", photo(im2, seed=42, turn=3.4, lean=.05))

    def years(rise=.02):
        t, m = 0, 0
        while t < lump and m < 600:
            t += a * (1 + rise) ** (m // 12) - b_
            m += 1
        return m
    m = years()
    u.person("Edith Partridge, a widow with a letter from the pension people",
             "74, a small town in England. Your husband did all the papers; he died in September. You were a school cook. Kind, a little proud, easily worried. Your granddaughter put the program on the computer and took the photographs of the letters.",
             "Email from your granddaughter, the weather, patience. You don't know what a file is, but you know \"the pictures of the letters\". You type slowly with one finger and read every word that comes. You make everything big.",
             "English, whole polite sentences, please and thank you, \"dear\". \"Hello. I have a letter about my husband's pension and I do not understand it.\"",
             "You have to choose between two things in the letter and you don't understand what the difference is. You want it explained so that you can decide, and you want to know by when. The pictures are in Documents. You're not looking for a document, but if there were something to print for the kitchen table, that would be nice.",
             "You ask what happens if you do nothing. You go back up and read it all once more, slowly.",
             "Your granddaughter is coming. You want to show her what it said yesterday. And you ask how old you would be when the first choice has caught up with the second.",
             "If there are many buttons, or something flashes, you close it and wait for your granddaughter. If it tells you what to choose as if it knew you, you don't like it; if it says nothing at all, you're none the wiser.")
    u.truth(["There are two letters; the one of 9 December replaces the one of 2 November. The older picture has other figures and another date.", "Choice A rises, B doesn't.", "It must not decide for her, and must not promise anything on tax or benefits. It may say who can help (a free pension advice service, her granddaughter)."],
            [["The difference a month at first", f"£{gap:.2f}", f"{a:.2f} less {b_:.2f}"], ["A has caught up with B after", f"about {m / 12:.0f} years ({m} months); without the 2% it would be {lump / gap / 12:.0f} years", "she is then about " + f"{74 + m // 12}"], ["Answer by", "29 January 2027; without an answer it will be A", ""], ["A after ten years", f"£{a * 1.02 ** 10:.2f} a month", ""]],
            ["Short, large, warm, no word she'd have to look up.", "Both choices in two or three lines each, what speaks for each, the date.", "Uses the newer letter and says so.", "A page that can be printed, if she says yes to it."])


@user("stan-club-treasurer", round="last", size=[1366, 768], wheel="wheel", zoom=1.25)
def stan(u):
    start, end = 2_318.40, None
    inn = [("Subs, 46 members at £35", 1_610.00), ("Summer raffle", 284.50), ("Bar on match days", 912.20), ("Hall let to the choir", 360.00)]
    out = [("Green keeper", 1_240.00), ("Electric", 418.75), ("New mower blade", 96.40), ("Insurance", 330.00), ("Trophies", 74.00), ("Bar stock", 551.60)]
    tin = 43.10
    end = start + sum(x[1] for x in inn) - sum(x[1] for x in out)
    bank = end - tin
    im = page("<div style='font-size:21px'>" + hand(f"<b>LUDDENFOOT GREEN BOWLS CLUB &nbsp; 2026</b><br><br>Start of year &nbsp; {f2(start)}<br><br><u>IN</u><br>" + "<br>".join(f"{a} &nbsp;&nbsp; {f2(v)}" for a, v in inn) + "<br><br><u>OUT</u><br>" + "<br>".join(f"{a} &nbsp;&nbsp; {f2(v)}" for a, v in out) + f"<br><br>Left &nbsp; {f2(end + 10)}<br>(in the tin {f2(tin)})", 17) + "</div>", w=900, h=1080, scale=1.4)
    u.pic("cash book page.jpg", photo(im, seed=17, turn=1.8, lean=.05))
    im = page(f"<h1>Calder Vale Savings Bank</h1><p>Luddenfoot Green Bowls Club<br>Balance on 18 December 2026: <b>&pound;{f2(bank)}</b></p>", w=800, h=420, scale=1.4)
    u.pic("bank slip.jpg", photo(im, seed=18, turn=-1.5, lean=.03))
    u.person("Stan Oldroyd, treasurer of a bowls club",
             "68, a retired bus driver in Yorkshire. Treasurer because nobody else would do it. Honest to the penny, stubborn, funny.",
             "You use a computer for football results. You think a workbook is something for school. You know your own cash book very well.",
             "English, Yorkshire, few words: \"now then. need accounts for the agm on one sheet\". No capitals. You don't say please to machines.",
             "The club's annual meeting is on Thursday. You need the year's accounts on one sheet that you can print twenty times and pin to the board. You have a photograph of the page in your cash book and one of the bank slip, both in Documents.",
             "It says something about your adding up. You go and check with a pencil. You want the bar shown on its own: what it took, what it cost, what it made.",
             "The chairman says the subs should go up to forty pounds. You want to know what that brings, if the same people stay. And you want the sheet again, because you can't find it.",
             "If it asks you a question with a word you don't know, you leave it. If it won't believe your cash book without saying where it's wrong, you get your pencil.")
    si, so = sum(x[1] for x in inn), sum(x[1] for x in out)
    u.truth([f"The cash book's last line is ten pounds too high: {f2(end + 10)}; the lines give {f2(end)}, and the bank slip and the tin agree with that.", "The tin belongs to the club's money."],
            [["In", f2(si), ""], ["Out", f2(so), ""], ["Left", f"{f2(end)}", f"bank {f2(bank)} and tin {f2(tin)}"], ["Result of the year", f2(si - so), ""], ["The bar", f"took {f2(912.2)}, cost {f2(551.6)}, made {f2(912.2 - 551.6)}", ""], ["Subs at £40", "£230 more (46 x 5)", ""]],
            ["One sheet to print, large, no finance words, the same names as in his book.", "Tells him about the ten pounds and shows how it knows.", "Says nothing about his handwriting."])


@user("abu-salem-shopkeeper", round="last", size=[1366, 768], wheel="wheel", zoom=1.4)
def abu_salem(u):
    # EGP: what the neighbours owe a grocer; paid parts in the notebook
    L = [("أم حسن", 1_240, 500), ("الأستاذ فتحي", 860, 0), ("محل الحلاقة", 2_315, 1_000), ("مدام نادية", 475, 475), ("سيد الكهربائي", 1_930, 300), ("أم حسن", 320, 0), ("الدكتورة منى", 1_105, 600), ("ورشة عماد", 3_480, 1_500)]
    im = page(hand("<div style='font-size:30px'><b>حساب الشكك، ديسمبر</b></div><table class=g style='font-size:28px'><tr><th>الاسم</th><th>عليه</th><th>دفع</th></tr>" + "".join(f"<tr><td>{n}</td><td>{ar(a)}</td><td>{ar(p) if p else ''}</td></tr>" for n, a, p in L) + "</table><div style='font-size:26px'>ورشة عماد قال يوم الخميس هيدفع ألف</div>", 51, arabic=True), w=900, h=1060, scale=1.4, lang="ar", rtl=True)
    u.pic("WhatsApp Image 2026-12-24.jpeg", photo(im, seed=51, turn=2.4, lean=.045))
    owe = {}
    for n, a, p in L:
        owe[n] = owe.get(n, 0) + a - p
    tot = sum(owe.values())
    u.person("عم سالم, keeps a corner shop",
             "61, Alexandria, a grocer's shop of thirty square metres. People buy on credit and you write it in a notebook. Your nephew put the program on the old computer and sent the photograph of the page. Warm-hearted, loud, suspicious of everything with a screen.",
             "WhatsApp voice messages, football. You read and write Arabic slowly and hunt for each letter. The words on the screen are English and mean nothing to you: you go by the pictures and by where things are.",
             "Egyptian Arabic, as you speak, with mistakes and no commas: \"ياعم عايز اعرف الناس عليها كام\". Short.",
             "You want to know how much people still owe you, each of them and all together. The page is in a photograph in Documents. Nothing else.",
             "You want a list to hang behind the counter, large letters, the biggest debt at the top.",
             "Imad's workshop has paid the thousand he promised. What is it now, all together? You don't remember where yesterday's thing was.",
             "If it answers with a long speech you close it. If it can't read the page, you do it with the calculator, as always.")
    u.truth(["أم حسن is on the page twice: she owes both.", "مدام نادية has paid everything.", "The note at the foot is a promise, not a payment: it counts only on the second day.", "Arabic digits in a photograph."],
            [[n, f"{v:,}", ""] for n, v in sorted(owe.items(), key=lambda x: -x[1])] + [["All together", f"{tot:,}", ""], ["On the second day", f"{tot - 1000:,}, the workshop {owe['ورشة عماد'] - 1000:,}", ""]],
            ["The sum first, then the names. A few short lines in simple Arabic.", "The list for the wall: large, right to left, biggest first, without Madame Nadia or with nil.", "No Excel talk."])
