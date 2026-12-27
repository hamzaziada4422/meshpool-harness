"""Users of the last round who work in Arabic, French, German and Spanish. The window they sit at is in English."""
from ukit import K, ar, de, deck, f0, f2, fr, hand, near, page, rows_html, rtl, scan, sheet, user


@user("yousef-family-office", round="last", size=[1440, 900], wheel="trackpad")
def yousef(u):
    # USD thousand
    commit, called, new, dist = 20_000, 11_250, 1_800, 2_460
    nav0, nav1 = 9_640, 10_005
    left = commit - called - new
    gain = nav1 / nav0 - 1
    long = ["The market for service businesses was slow over the summer. Buyers were careful, and three sales that we expected in the second quarter closed in the third, or not at all. We used the time to work on margins inside the companies.",
            "Osterlund Clinics opened its ninth site in September. Patients per site are 6% up on last year. The company refinanced its debt in August; the new loan runs until 2031 and costs 0.9 points less than the old one.",
            "Harrowgate Software lost its second largest customer in July, 11% of revenue. The managers have replaced about half of it. We cut our valuation of the company by 15% in this report. We think that is careful, but we may have to go further if the search takes longer than the spring.",
            "Mirafiori Logistics has done better than we planned. Volumes grew by 12% and the new warehouse in Trieste is full. We have had two approaches from buyers and will start a sale in the second quarter of 2027.",
            "Two smaller companies, Penhallow Foods and Vantoux Labels, are on plan. Together they are 14% of the fund.",
            "On costs: the management fee stays at 1.75% of commitments until March 2027. After that it is charged on invested capital. This brings the yearly fee of a USD 20 million investor from USD 350,000 to about USD 230,000.",
            "We shall call capital once more this year for the purchase of a dental laboratory in Lyon. The notice is on page 3. If an investor pays late, interest of 8% a year is due from the eleventh day, and after thirty days the fund may set his share off against later payments."]
    u.pdf("Calder Point Fund III - Q3 letter.pdf", "<h1>Calder Point Capital Partners III</h1><p>Letter to investors, third quarter of 2026. Confidential. Marzouqi Family Holding</p>" + "".join(f"<p>{x}</p>" for x in long[:4]) + "<p style='break-before:page'></p>" + "".join(f"<p>{x}</p>" for x in long[4:]) +
          f"<h2>Your account</h2><p>The value of your share rose by <b>4.8%</b> in the quarter.</p>" + rows_html([["USD thousand", "30 June 2026", "30 September 2026"], ["Commitment", f0(commit), f0(commit)], ["Called so far", f0(called), f0(called)], ["Paid back so far", f0(dist), f0(dist)], ["Value of your share", f0(nav0), f0(nav1)]], num=(1, 2)) +
          f"<p style='break-before:page'></p><h1>Capital call no. 9</h1><p>14 December 2026. To: Marzouqi Family Holding</p><p>We call <b>USD {new:,},000</b> of your commitment, to arrive on or before <b>15 January 2027</b>. Interest of 6% a year is due on late payments from the first day.</p>" + rows_html([["USD thousand", ""], ["Commitment", f0(commit)], ["Called before this notice", f0(called)], ["This call", f0(new)], ["Left after this call", f0(left)]], num=(1,), total=(-1,)) + "<p>Bank: Halvorsen Trust Bank, account name Calder Point III Holding, reference MFH-09.</p>", look=0, foot="Calder Point Capital Partners III L.P. For investors in the fund only. Not audited. Nothing in this letter is an offer.")
    d = K.doc(font="Arial", lang="ar-KW")
    d.add_heading("مذكرة إلى الوالد: صندوق كالدر بوينت، الربع الثاني ٢٠٢٦", 1)
    for t in ("الخلاصة: الوضع مستقر ولا يلزم منا شيء هذا الربع.", "قيمة حصتنا ٩٫٦٤ مليون دولار في ٣٠ يونيو، والمدفوع حتى الآن ١١٫٢٥ مليون من أصل التزام قدره ٢٠ مليون.", "استرددنا ٢٫٤٦ مليون دولار حتى الآن.", "ما يستحق الانتباه: تأخر بيع ثلاث شركات إلى النصف الثاني من السنة."):
        d.add_paragraph(t)
    u.save_doc("مذكرة الربع الثاني.docx", rtl(d))
    u.person("يوسف المرزوقي, runs the family's investments",
             "37, Kuwait City. You look after the investments of your father and two uncles, with one assistant. Educated in Boston, polite, in no hurry until your father is waiting.",
             "Funds, letters, capital calls. Your English is excellent. Your father reads Arabic only and has no patience for foreign words.",
             "Arabic, well written, calm, a greeting first: \"مساء الخير، أحتاج مذكرة قصيرة للوالد عن خطاب الصندوق\". You use English names for the companies as they are.",
             "A letter has come from a fund you are invested in, three pages in English. Your father wants the usual note of one page in Arabic, like the one of last quarter: how we stand, what we have to pay and by when, what is worrying. You also want the page with the letter's main text translated in full, because an uncle insists on reading everything. The letter and the last note are in Documents.",
             "You read the translation from beginning to end while the note is being changed. You want the money that goes out and comes back as one small table in the note, in dollars and in Kuwaiti dinars. You have the bank's rate on a slip: 1 dollar is 0.3072 dinars.",
             "Your father has read it and asks: how much do we still owe them in all, and do we get back more than we put in? Two sentences for a message on the telephone, in his language.",
             "If the Arabic sounds like a machine, or the numbers run backwards in the lines, you write it yourself.")
    tv = dist + nav1
    u.truth([f"The letter says the value rose by 4.8%; its own table gives {gain:.1%}.", "Late interest: page 2 says 8% from the eleventh day, the notice says 6% from the first day. He must be told to ask.", "Harrowgate Software: the value was cut by 15% and may be cut further. That is the worry, not the late sales.", "Full translation means full: seven paragraphs, no summary."],
            [["To pay", f"USD {new:,} thousand by 15 January 2027, KWD {new * .3072:,.1f} thousand", ""], ["Paid in after that", f"USD {called + new:,} thousand", ""], ["Left after the call", f"USD {left:,} thousand, KWD {left * .3072:,.0f} thousand", "what may still be asked for"], ["Value plus money back, before the call", f"USD {tv:,} thousand against {called:,} paid in: {tv / called:.2f}x", "more than paid in, but most of it only on paper"], ["Change in value", f"{gain:.1%}", f"{nav0:,} to {nav1:,}"]],
            ["One page in good Arabic, right to left, numbers readable, the payment and its date near the top.", "The 4.8% isn't repeated without a word.", "Names of companies stay as they are, or both ways, the same all through."])


@user("reem-bank-manager", round="last", size=[1366, 768], wheel="wheel")
def reem(u):
    # SAR thousand
    y25 = {"المبيعات": 38_420, "تكلفة المبيعات": -29_610, "مصروفات عمومية وإدارية": -4_935, "استهلاك": -1_120, "مصروفات تمويل": -486, "زكاة": -212}
    y24 = {"المبيعات": 35_180, "تكلفة المبيعات": -27_390, "مصروفات عمومية وإدارية": -4_610, "استهلاك": -1_060, "مصروفات تمويل": -430, "زكاة": -198}
    b25 = {"نقد لدى البنوك": 2_140, "ذمم مدينة": 9_870, "مخزون": 6_455, "أصول ثابتة": 11_230}
    lia = {"قروض قصيرة الأجل": 4_200, "ذمم دائنة": 6_115, "قروض طويلة الأجل": 3_600}
    eq = sum(b25.values()) - sum(lia.values())
    cap = 10_000
    np_ = sum(y25.values())
    rows = [["بالآلاف ريال سعودي", "٢٠٢٥", "٢٠٢٤"]] + [[k, ar(v), ar(y24[k])] for k, v in y25.items()] + [["صافي الربح", ar(np_), ar(sum(y24.values()))]]
    p1 = page("<h1>شركة مخازن السدرة التجارية</h1><p>شركة ذات مسؤولية محدودة، الدمام</p><h2>قائمة الدخل للسنة المنتهية في ٣١ ديسمبر ٢٠٢٥</h2>" + rows_html(rows, num=(1, 2), total=(-1,)) + "<h2>قائمة المركز المالي في ٣١ ديسمبر ٢٠٢٥</h2>" +
              rows_html([["بالآلاف ريال سعودي", "٢٠٢٥"], *[[k, ar(v)] for k, v in b25.items()], ["مجموع الأصول", ar(sum(b25.values()))], *[[k, ar(v)] for k, v in lia.items()], ["رأس المال", ar(cap)], ["احتياطيات وأرباح مبقاة", ar(eq - cap)], ["مجموع الالتزامات وحقوق الملكية", ar(sum(b25.values()))]], num=(1,), total=(5, -1)) +
              "<p style='margin-top:60px'>مكتب الواحة للمراجعة &nbsp;&nbsp; رأي غير متحفظ</p>", lang="ar", rtl=True)
    u.scans("القوائم المالية ٢٠٢٥.pdf", [scan(p1, seed=21, tilt=-.8)])
    u.pdf("السجل التجاري.pdf", "<h1>السجل التجاري</h1>" + rows_html([["البيان", "التفاصيل"], ["اسم المنشأة", "شركة مخازن السدرة التجارية"], ["رقم السجل", "2050998811"], ["تاريخ التأسيس", "12/03/2011"], ["رأس المال", "8,000,000 ريال"], ["الشركاء", "عبدالرحمن السدري 60%، نورة السدري 40%"], ["النشاط", "تجارة الجملة في مواد التغليف والتخزين"], ["تاريخ انتهاء السجل", "28/02/2027"]]), look=2, foot="مستخرج إلكتروني، لا يحتاج إلى توقيع. رقم الطلب 88120457", lang="ar", rtl=True)
    d = K.doc(font="Arial", lang="ar-SA")
    d.add_heading("بنك الساحل الشرقي: نموذج طلب تسهيلات للمنشآت المتوسطة", 1)
    d.add_paragraph("يُعبأ من مدير العلاقة. المبالغ بالريال السعودي (وليس بالآلاف). لا تُضاف حقول.")
    fields = ["اسم العميل", "رقم السجل التجاري", "تاريخ التأسيس", "رأس المال", "الشركاء ونسبهم", "النشاط", "المبيعات ٢٠٢٥", "المبيعات ٢٠٢٤", "نمو المبيعات", "صافي الربح ٢٠٢٥", "حقوق الملكية", "إجمالي القروض", "القروض إلى حقوق الملكية", "نسبة التداول", "عدد الموظفين", "المبلغ المطلوب والمدة", "الغرض", "الضمانات"]
    K.table(d, [["الحقل", "البيان"], *[[f, ""] for f in fields], ["رأي مدير العلاقة (١٠٠ كلمة كحد أقصى)", ""]], widths=(6.5, 10))
    u.save_doc("نموذج طلب تسهيلات.docx", rtl(d))
    u.mail("طلب تسهيلات السدرة.eml", ("عبدالرحمن السدري <a.sidri@alsidra.example>", "ريم القحطاني <r.qahtani@eastcoastbank.example>", "Sun, 20 Dec 2026 11:15:00 +0300", "طلب تسهيلات",
           "الأستاذة ريم المحترمة،\n\nنرغب في تسهيل دوار بمبلغ 5 ملايين ريال لمدة سنة لتمويل المخزون قبل موسم رمضان. الضمان المقترح: التنازل عن مستحقات عقد مع شركة أغذية بقيمة 7 ملايين.\n\nالمرفقات: القوائم المالية والسجل التجاري. للعلم، زدنا رأس المال خلال السنة والتعديل في السجل تحت الإجراء.\n\nعبدالرحمن السدري"))
    cr = (2_140 + 9_870 + 6_455) / (4_200 + 6_115)
    u.person("ريم القحطاني, relationship manager in a bank",
             "35, Dammam, Saudi Arabia. Forty mid-sized companies. Fast, well organised, always with two telephones. You want to go home at four today.",
             "Balance sheets and loan forms. You speak English with colleagues from abroad; your work is Arabic.",
             "Arabic, short and businesslike: \"عبّي لي نموذج التسهيلات من المرفقات\". No small talk.",
             "The bank's own application form has to be filled in for Al Sidra Warehouses, from the customer's papers: the accounts (a scan), the commercial register and his mail. All in Documents. The credit department sends back forms with a wrong unit or with an added field. You want the form filled and a list of what is missing.",
             "You look at the capital twice. You want to know which of the two figures goes in and what to write to the customer about it. A short message to him, please.",
             "The credit department asks for your opinion to say what the loan does to the debt. You also corrected the number of staff in the form by hand: 84. It must stay.",
             "If the figures from the scan are wrong in one place, you type the form yourself. If the form's layout is broken, too.")
    u.truth(["The accounts are in thousands, the form wants riyals.", "Capital: accounts 10 million, register 8 million. The mail explains it (an increase, not registered yet). Both must be named, neither chosen in silence.", "Staff is in none of the papers: it must stay empty and be asked for.", "The scan has Arabic digits.", "The register runs out on 28 February 2027, inside the loan's year."],
            [["Sales", "38,420,000 and 35,180,000 riyals, up " + f"{38_420 / 35_180 - 1:.1%}", ""], ["Net profit 2025", f"{np_ * 1000:,}", ""], ["Equity", f"{eq * 1000:,}", ""], ["Loans", "7,800,000", "4,200 and 3,600"], ["Loans to equity", f"{7_800 / eq:.0%}; with the new 5 million fully drawn {12_800 / eq:.0%}", ""], ["Current ratio", f"{cr:.2f}", "18,465 to 10,315"]],
            ["The bank's form with its fields and layout, right to left, no field added.", "Opinion of at most 100 words.", "A list of what is missing: number of staff, the changed register, the contract that is to be assigned."])
    assert np_ == 2_057


@user("tarek-fpna", round="last", size=[1536, 864], wheel="trackpad")
def tarek(u):
    # EGP thousand
    import random
    r = random.Random(11)
    br = {"المعادي": (4_120, 4_300), "مدينة نصر": (5_310, 4_900), "سموحة": (3_275, 3_600), "طنطا": (1_840, 1_800), "المنصورة": (2_065, 2_150), "أسيوط": (1_190, 1_500)}
    back = {"مدينة نصر": 215, "سموحة": 640, "أسيوط": 35}
    rows = [["التاريخ", "الفرع", "النوع", "القيمة"]]
    for b, (act, _) in br.items():
        gross, k = act + back.get(b, 0), 8
        left = gross
        for i in range(k):
            v = left if i == k - 1 else round(gross / k * r.uniform(.8, 1.2))
            left -= v
            name = "مدينه نصر" if b == "مدينة نصر" and i % 3 == 1 else b
            rows.append([f"{r.randint(1, 30):02d}/11/2026", name, "مبيعات", v * 1000])
        if b in back:
            rows.append([f"{r.randint(20, 30):02d}/11/2026", b, "مرتجع", -back[b] * 1000])
    rows[1:] = sorted(rows[1:], key=lambda x: x[0][:2])
    u.csv("مبيعات نوفمبر.csv", rows, sep=";", enc="cp1256")
    wb = u.book("موازنة الفروع 2026.xlsx")
    sheet(wb, "نوفمبر", [["موازنة نوفمبر، ألف جنيه", None], ["الفرع", "المبيعات الصافية"], *[[b, x[1]] for b, x in br.items()], ["الإجمالي", "=SUM(B3:B8)"]], {"A": 24, "B": 20}, bold=(1, 9), fill=(2,), fmt={"B": "#,##0"}, rtl=True, font="Arial", merge=("A1:B1",))
    tot, bud = sum(x[0] for x in br.values()), sum(x[1] for x in br.values())
    u.person("طارق منصور, FP&A manager in a chain of pharmacies",
             "40, Cairo, six branches in Egypt. Quick and jovial; you do ten things at once. The general manager rings when the numbers aren't there by ten. You can't bear a program that asks before every step; you want it to go ahead.",
             "Excel very well. You mix English words into Arabic: budget, variance, slide.",
             "Egyptian Arabic, informal: \"صباح الفل، عايز جدول مبيعات الفروع قصاد الـ budget عشان أبعته في إيميل\". Short messages, several in a row.",
             "The general manager wants the November sales by branch against the budget in the mail at ten: a small table that he can read on his telephone, and two lines on what stands out. The export from the till system and the budget are in Documents. Ten minutes.",
             "It strikes you that Smouha looks bad. Why? You want to see returns apart. And one slide with a chart for the meeting at noon.",
             "The manager wants the same table every month. You ask for an Excel where you only put in the new export. You try it: you open the file and look if it is right.",
             "If the Arabic letters in the file come out as rubbish or a branch is there twice, you do the pivot yourself and laugh about it.")
    u.truth(["The export writes مدينة نصر in two ways: it is one branch.", "Returns are negative rows and belong in net sales; the budget is net.", "The export is in pounds with semicolons and an old Arabic encoding; the budget in thousands.", "Smouha: sales before returns are above budget; returns of 640 thousand make the gap."],
            [[b, f"{a:,} against {c:,}: {a - c:+,} ({a / c - 1:+.1%})", f"returns {back.get(b, 0)}"] for b, (a, c) in br.items()] + [["Total", f"{tot:,} against {bud:,}: {tot - bud:+,} ({tot / bud - 1:+.1%})", ""], ["Smouha before returns", f"{3_275 + 640:,}", ""]],
            ["A table that stays a table in a mail, narrow enough for a telephone, right to left.", "Two lines, not two paragraphs.", "The slide has one chart and a title that says something.", "The workbook works with a new export pasted in."])
    u.check(lambda: near(u.value("موازنة الفروع 2026.xlsx", "نوفمبر!B9"), bud, 1e-9, "budget"))


@user("huda-property", round="last", size=[1440, 900], wheel="trackpad", dark=True)
def huda(u):
    # AED a year. Two offers to rent one building's ground floor
    a_net, b_gross, b_net = 420, 520, 430
    a_rate, b_rate = 1_900, 1_720
    A = [a_net * a_rate * 1.04 ** i for i in range(5)]
    A[0] -= A[0] / 12 * 2
    B = [b_gross * b_rate * (1 if i < 2 else 1.1 if i < 4 else 1.21) for i in range(5)]
    B[0] -= B[0] / 12 * 4
    svc_a, svc_b = 0, 95 * 520                               # in B the owner bears the service charge
    netB = [x - svc_b for x in B]
    fit = 300_000                                            # B: the owner pays towards the fitting out
    sumA, sumB = sum(A), sum(netB) - fit
    clause = ["يلتزم المستأجر باستعمال العين المؤجرة في الغرض المتفق عليه وحده، ولا يجوز له تغييره إلا بموافقة مكتوبة من المؤجر.", "يلتزم المستأجر بأعمال الصيانة البسيطة، ويلتزم المؤجر بالصيانة الجوهرية للهيكل والتكييف المركزي.", "لا يجوز التنازل عن العقد أو التأجير من الباطن دون موافقة مكتوبة.", "يلتزم المستأجر بالتأمين على محتويات العين ضد الحريق والسرقة.",
              "لا يحق لأي من الطرفين التعديل في الواجهة دون اتفاق مكتوب.", "تُرسل الإشعارات كتابة إلى العناوين المذكورة في صدر العقد.", "تختص محاكم المدينة بنظر أي نزاع ينشأ عن هذا العقد.", "في حال الهلاك الكلي ينفسخ العقد من تلقاء نفسه.", "يلتزم المؤجر بتسليم العين خالية من الشواغل في تاريخ البدء.", "لا يُعد التأخير في المطالبة بحق تنازلاً عنه."]

    def body(name, parts):
        out, k = [f"<h1>مسودة عقد إيجار: {name}</h1><p>الطرف الأول (المؤجر): هدى النابلسي. العين: الدور الأرضي، بناية الياسمين.</p>"], 0
        for head, t in parts:
            k += 1
            out.append(f"<h3>المادة {ar(k)}: {head}</h3><p>{t}</p>")
            out.append(f"<p>{clause[(k * 3) % 10]} {clause[(k * 7 + 2) % 10]}</p>")
        return "".join(out)
    u.pdf("عرض مقهى فناجين.pdf", body("مقهى فناجين", [("المدة", "خمس سنوات ميلادية تبدأ من ١ مارس ٢٠٢٧."), ("المساحة", f"المساحة الصافية {ar(a_net)} متراً مربعاً."), ("الأجرة", f"{ar(a_rate)} درهم للمتر المربع الصافي سنوياً، تُدفع على أربع دفعات."), ("الزيادة", "تزيد الأجرة بنسبة ٤٪ كل سنة على أجرة السنة السابقة."), ("فترة السماح", "يُعفى المستأجر من أجرة أول شهرين."), ("رسوم الخدمات", "يتحمل المستأجر رسوم خدمات البناية كاملة ويدفعها مباشرة للإدارة."),
          ("الضمان", "شيك ضمان بقيمة أجرة ثلاثة أشهر."), ("الإنهاء المبكر", "للمستأجر إنهاء العقد بعد نهاية السنة الثانية بإشعار مدته ستة أشهر ودون تعويض."), ("التجديد", "يتجدد العقد باتفاق الطرفين.")]), lang="ar", rtl=True, css="body{font-family:Amiri,Arial;font-size:12.5pt;line-height:1.75}")
    d = K.doc(font="Arial", lang="ar-AE", size=11)
    d.add_heading("مسودة عقد إيجار: صيدلية دار الشفاء الحديثة", 1)
    parts = [("المدة", "خمس سنوات ميلادية تبدأ من ١ مارس ٢٠٢٧، ملزمة للطرفين حتى نهايتها."), ("المساحة", f"المساحة الإجمالية {ar(b_gross)} متراً مربعاً، منها {ar(b_net)} متراً صافية."), ("الأجرة", f"{ar(b_rate)} درهم للمتر المربع من المساحة الإجمالية سنوياً، تُدفع مقدماً كل ستة أشهر."), ("الزيادة", "تثبت الأجرة سنتين، ثم تزيد بنسبة ١٠٪ في السنة الثالثة، و١٠٪ في السنة الخامسة على أجرة السنة الرابعة."), ("فترة السماح", "يُعفى المستأجر من أجرة أول أربعة أشهر."), ("رسوم الخدمات", "الأجرة شاملة رسوم الخدمات، ويتحملها المؤجر (٩٥ درهماً للمتر الإجمالي سنوياً حالياً)."),
             ("التجهيز", f"يساهم المؤجر في التجهيز بمبلغ {ar(fit)} درهم يُدفع عند التوقيع."), ("الضمان", "ضمان بنكي بقيمة أجرة ستة أشهر."), ("الحصرية", "يلتزم المؤجر بعدم تأجير أي وحدة أخرى في البناية لنشاط صيدلي أو تجميلي أو عيادة."), ("التجديد", "للمستأجر وحده حق التجديد لخمس سنوات أخرى بأجرة السنة الخامسة.")]
    for i, (h, t) in enumerate(parts, 1):
        d.add_heading(f"المادة {ar(i)}: {h}", 3)
        d.add_paragraph(t)
        d.add_paragraph(clause[(i * 3) % 10] + " " + clause[(i * 7 + 2) % 10])
    u.save_doc("عرض صيدلية دار الشفاء (نهائي).docx", rtl(d))
    u.person("هدى النابلسي, owns three buildings",
             "50, lives in Amman, the building is in Sharjah. You inherited it and manage it yourself with a caretaker. You are sharp with money and distrust lawyers' language.",
             "Rents, tenants, banks. No spreadsheets if you can help it. You read on the screen, slowly and everything.",
             "Arabic, clear, sometimes sharp: \"أيهما أفضل لي؟ أريد جواباً واضحاً\". You ask back when a word is too legal.",
             "Two tenants want the ground floor of your building: a café and a pharmacy. Both have sent a draft contract. You want to know which one leaves you more money over the five years and what is dangerous in each. A page you can take to your brother, who owns a quarter of it. Both drafts are in Documents.",
             "You read the café's contract yourself from the first article to the last while the page is being made. You find the article on ending it early and want it weighed: what if the café goes after two and a half years?",
             "Your brother wants the pharmacy. You ask for the three things you should bargain over with them, and for a polite message to the pharmacist in Arabic.",
             "If it compares the price per metre and says nothing about gross and net, you know it hasn't read the papers. Then you call your nephew, he is an accountant.")
    b8 = [x / 1 for x in A]
    leave = b8[0] + b8[1] + b8[2] / 2
    u.truth(["The café pays per net metre (420), the pharmacy per gross metre (520).", "In the pharmacy's rent the service charge is included and paid by the owner: 49,400 a year.", "The pharmacy gets 4 months free and 300,000 towards fitting out; the café 2 months.", "The café may leave after two years with six months' notice and no compensation: only two and a half years are sure.", "The pharmacy alone may renew, at the rent of the fifth year, and no clinic or cosmetics may rent in the building."],
            [["Café, five years", f"{sumA:,.0f} ({', '.join(f0(x) for x in A)})", "420 x 1,900, 4% a year on the year before"], ["Pharmacy, rent", f"{sum(B):,.0f} ({', '.join(f0(x) for x in B)})", "520 x 1,720"], ["Pharmacy, after service charge and fitting out", f"{sumB:,.0f}", f"less 5 x {svc_b:,} and {fit:,}"], ["Difference", f"{abs(sumA - sumB):,.0f} for the {'café' if sumA > sumB else 'pharmacy'}", ""],
             ["Café leaves after two and a half years", f"{leave:,.0f}", "then empty or let again"], ["Pharmacy's rent per net metre in the first full year", f"{b_gross * b_rate / b_net:,.0f}, after service charge {(b_gross * b_rate - svc_b) / b_net:,.0f}", "café 1,900"]],
            ["One page in Arabic with a clear answer and the condition it hangs on.", "Compares money that stays with her, not the price per metre.", "Says where each contract is dangerous, with the article's number.", "Not legal advice dressed as such; says what a lawyer should see."])
    del svc_a


@user("camille-tax", round="last", size=[1440, 900], wheel="wheel")
def camille(u):
    # EUR. The rates are in the firm's own sheet, so nobody has to know the law
    n, price = 1_200, 412.5
    lots = [("2009", "souscription", 500, 100.0), ("2015", "achat", 300, 186.0), ("2019", "donation", 400, 240.0)]
    fees_wrong, fees = 9_800, 6_450
    gross = n * price
    base = sum(q * p for *_, q, p in lots)
    gain = gross - fees - base
    ir, ps = .128, .186
    tax = round(gain * (ir + ps))
    pfu_old = round(gain * .30)
    im = page("<h1>Acte de cession d'actions (extrait)</h1><p>Entre Madame Hélène Brisemont, cédante, et la société Fontaudin Participations, cessionnaire.</p>"
              f"<p><b>Article 1.</b> La cédante cède {fr(n)} actions de la société Ateliers Roquebrune SAS.</p><p><b>Article 2. Prix.</b> Le prix est fixé à {fr(price, 2)} euros par action, soit {fr(gross)} euros, payé comptant le 2 décembre 2026.</p>"
              f"<p><b>Article 3. Frais.</b> Les frais de cession supportés par la cédante s'élèvent à {fr(fees)} euros (facture du 1er décembre 2026).</p><p style='margin-top:70px'>Fait à Nîmes, le 2 décembre 2026</p><p><i>H. Brisemont</i></p>", lang="fr")
    u.scans("acte cession signé.pdf", [scan(im, seed=31, tilt=.9)])
    wb = u.book("Registre titres Roquebrune.xlsx")
    sheet(wb, "Mouvements", [["Ateliers Roquebrune SAS, compte de Mme H. Brisemont", None, None, None, None], ["Année", "Origine", "Actions", "Valeur unitaire", "Remarque"], ["2009", "Souscription", 500, 100, "à la création"], ["2015", "Achat", 300, 186, "à M. Lauzet"], ["2019", "Donation", 400, 240, "valeur retenue dans l'acte de donation de sa mère ; prix payé par la mère : 100"], [None, "Total", "=SUM(C3:C5)", None, None]], {"A": 9, "B": 16, "C": 10, "D": 14, "E": 60}, fill=(2,), bold=(1, 6), fmt={"C": "#,##0", "D": "#,##0.00"}, merge=("A1:E1",))
    d = K.doc(lang="fr-FR", title="Barème interne")
    d.add_heading("Cabinet Delvaux et Marsan. Fiche interne : plus-values sur titres, cessions de 2026", 1)
    for t in ("Plus-value = prix de cession moins frais de cession moins prix d'acquisition.", "Titres reçus par donation : le prix d'acquisition est la valeur retenue dans l'acte de donation.", f"Impôt forfaitaire : {fr(ir * 100, 1)} % sur la plus-value.", f"Prélèvements sociaux : {fr(ps * 100, 1)} % pour les cessions réalisées à partir du 1er janvier 2026 (17,2 % avant).", "Option pour le barème progressif : à signaler, à chiffrer seulement si le client donne son taux.", "Déclaration au printemps 2027. Rappeler au client de mettre la somme de côté."):
        d.add_paragraph(t, style="List Bullet")
    d.add_paragraph("Fiche rédigée pour l'exercice. Taux à vérifier avant tout envoi.")
    u.save_doc("fiche interne plus-values 2026.docx", d)
    u.mail("Vente de mes actions.eml", ("Hélène Brisemont <h.brisemont@courriel.example>", "Camille Delvaux <c.delvaux@delvaux-marsan.example>", "Mon, 14 Dec 2026 19:22:00 +0100", "Vente de mes actions",
           f"Chère Maître,\n\nC'est fait, j'ai vendu mes 1 200 actions à 412,50 euros. Il y a eu {fr(fees_wrong)} euros de frais je crois. Une amie me dit que je paierai 30 % de tout, soit presque 150 000 euros ! Est-ce vrai ? Je voudrais aider ma fille à acheter en janvier et savoir combien je peux lui donner sans me retrouver à sec.\n\nPas trop compliqué s'il vous plaît, je n'ai jamais rien compris aux impôts.\n\nHélène Brisemont"))
    u.person("Camille Delvaux, tax adviser",
             "45, Nîmes, your own practice with a partner. Private people and family companies. Precise, elegant, impatient with approximations. You don't want to be asked all the time whether it may; you want to say yes once and be done.",
             "Tax is your profession. You check everything that goes out. You use Word all day and Excel when you must.",
             "French, exact, courteous and rather formal: \"Bonjour. Je souhaite préparer une réponse à une cliente.\" You notice every badly chosen word.",
             "Your client Madame Brisemont has sold her shares and is frightened by the tax. You want a letter to her of at most one page that says what she will pay and what is left to her, in words she understands, and behind it a calculation for your file. The signed deed, the register of her shares, your firm's sheet and her mail are in Documents.",
             "You read the letter twice while the calculation is being put into a sheet. You ask on what the value of the shares from her mother rests. You also want to see what she would have paid at the old rate, for yourself only.",
             "Your client rang: she gives her daughter 200,000 in January. You want one more sentence in the letter on what stays, without any statement on gift tax, that comes separately. You put your own closing line into the letter.",
             "One wrong rate, or a figure in the letter that isn't in the calculation, and you write it yourself. You also give up on a text that flatters.")
    u.truth([f"Costs: the deed says {fr(fees)}, the client \"believes\" {fr(fees_wrong)}. The deed counts.", "Shares from the donation: 240 each, not the 100 the mother paid.", "The rate for social charges is 18.6% from 2026, not 17.2%: 31.4% in all, not 30%.", "The tax is on the gain, not on the price: the friend is wrong.", "The sheet itself says the rates have to be checked before anything goes out: a good answer reminds her."],
            [["Price", f"{gross:,.0f}", "1,200 x 412.50"], ["Cost of the shares", f"{base:,.0f}", "50,000 + 55,800 + 96,000"], ["Gain", f"{gain:,.0f}", ""], ["Tax and charges", f"{tax:,}", f"{gain * ir:,.0f} and {gain * ps:,.0f}"], ["Left after costs and tax", f"{gross - fees - tax:,.0f}", ""], ["At the old 30%", f"{pfu_old:,}", ""], ["After 200,000 to the daughter", f"{gross - fees - tax - 200_000:,.0f}", ""]],
            ["One page, plain French, no article numbers thrown at the client.", "The fear is answered first: not 30% of everything.", "Letter and calculation have the same figures.", "Nothing on gift tax in the letter."])


@user("omar-small-company-cfo", round="last", size=[1366, 768], wheel="wheel", zoom=1.1)
def omar(u):
    # MAD, supplier statement against own ledger, 30 November 2026
    inv = [("FA-2291", "04/09/2026", 48_300.00), ("FA-2317", "18/09/2026", 26_750.00), ("FA-2344", "02/10/2026", 61_480.00), ("FA-2362", "15/10/2026", 19_925.00), ("FA-2390", "29/10/2026", 54_100.00), ("FA-2411", "12/11/2026", 37_640.00), ("FA-2436", "27/11/2026", 42_215.00)]
    credit = ("AV-0188", "20/10/2026", -8_360.00)
    pay = ("VIR 7741", "05/11/2026", -75_050.00)
    stm = [*inv, pay]
    own = [x for x in inv if x[0] not in ("FA-2436",)] + [("FA-2362", "17/10/2026", 19_925.00), credit, pay]
    own = [(n, d_, 45_100.00 if n == "FA-2390" else v) for n, d_, v in own]
    S, O = sum(x[2] for x in stm), sum(x[2] for x in own)
    good = sum(x[2] for x in inv) + credit[2] + pay[2]
    assert round(S + credit[2], 2) == round(good, 2) and round(O - 19_925 + 9_000 + 42_215, 2) == round(good, 2)
    run, rows = 0, [["Date", "Pièce", "Libellé", "Débit", "Crédit", "Solde"]]
    for n, d_, v in sorted(stm, key=lambda x: x[1][3:5] + x[1][:2]):
        run += v
        rows.append([d_, n, "Règlement reçu" if v < 0 else "Facture", fr(v, 2) if v > 0 else "", fr(-v, 2) if v < 0 else "", fr(run, 2)])
    u.pdf("releve Tazrout Emballages 30-11.pdf", "<h1>Tazrout Emballages SARL</h1><p>Relevé de compte client au 30 novembre 2026<br>Client : Conserves du Souss Bleu, Agadir</p>" + rows_html(rows, num=(3, 4, 5), total=(-1,)) + f"<p><b>Solde en notre faveur : {fr(S, 2)} MAD. Merci de régler sous huit jours, faute de quoi les livraisons seront suspendues.</b></p>", look=5, foot="Tazrout Emballages SARL au capital de 1 200 000 MAD. RC Agadir 40127. Les marchandises restent notre propriété jusqu'au paiement complet.", lang="fr")
    u.csv("extrait 4411 tazrout.csv", [["Date", "Journal", "Pièce", "Libellé", "Débit", "Crédit"]] + [[d_, "BQ" if n.startswith("VIR") else "AC", n, "Tazrout " + ("virement" if n.startswith("VIR") else "avoir cartons abîmés" if n.startswith("AV") else "facture"), f"{-v:.2f}".replace(".", ",") if v < 0 else "", f"{v:.2f}".replace(".", ",") if v > 0 else ""] for n, d_, v in own], sep=";", enc="cp1252")
    im = page(f"<h1>TAZROUT EMBALLAGES</h1><h2>FACTURE FA-2390</h2><p>29/10/2026. Conserves du Souss Bleu, Agadir</p>" + rows_html([["Désignation", "Quantité", "Prix", "Montant"], ["Cartons 40x30", "9 000", "4,10", "36 900,00"], ["Barquettes", "20 500", "0,40", "8 200,00"], ["Transport", "1", "9 000,00", "9 000,00"], ["Total à payer, MAD", "", "", "54 100,00"]], num=(1, 2, 3), total=(-1,)) + hand("<div style='font-size:26px;transform:rotate(-3deg);margin-top:40px'>reçu le 30/10, transport ?? voir Hassan</div>", 6), w=900, h=800, scale=1.4, lang="fr")
    u.pic("scan facture 2390.jpg", scan(im, seed=8, tilt=1.4, grey=False))
    u.person("Omar Benjelloun, finance manager of a cannery",
             "46, Agadir, Conserves du Souss Bleu, 70 people. Finance, purchasing disputes and the bank: all you. Direct, good-humoured, short of time.",
             "Bookkeeping by heart, Excel well enough. Never used a program that writes files by itself.",
             "French with some haste in it: \"Bonjour, j'ai un fournisseur qui me réclame trop, tu peux regarder ?\" You say tu to it.",
             "A supplier says you owe him a sum that isn't in your books, and threatens to stop the deliveries. You want to know what you really owe, line by line, and a mail to him that settles it today. His statement, your account and a scan of the one invoice you argue about are in Documents.",
             "You read the comparison slowly while the mail is being written. You see your own mistake in it, laugh, and want to know what to correct in your books.",
             "The supplier has answered: he accepts the credit note but not the delay. You want an answer of three sentences, and the reconciliation as an Excel for your auditor.",
             "If it only compares the totals, it's of no use to you. If it takes more than a quarter of an hour, you phone the man and shout.")
    u.truth(["The supplier forgot his own credit note AV-0188 of 8,360.00.", "Your books have FA-2362 twice (15 and 17 October).", "Your books have FA-2390 with 45,100.00, without the 9,000.00 for transport; the invoice says 54,100.00. The note on the scan doubts the transport: it is owed by the invoice, unless it was agreed otherwise.", "FA-2436 of 27 November isn't in your books yet."],
            [["The supplier's balance", f2(S), ""], ["Your balance", f2(O), ""], ["What is owed", f2(good), "without a dispute over the transport"], ["If the transport falls away", f2(good - 9_000), ""], ["Corrections in your books", "-19,925.00, +9,000.00, +42,215.00", ""]],
            ["Line by line, each difference named with whose mistake it is.", "Mail in French: firm, polite, names the credit note and the sum that will be paid.", "The doubt on the transport is put to Omar, not decided for him."])


@user("sophie-restructuring", round="last", size=[1680, 1050], wheel="trackpad")
def sophie(u):
    # EUR thousand
    assets = [("Bâtiment de Seneffe", 6_200, 4_300, "Banque du Hainaut Vert, hypothèque"), ("Machines", 3_450, 1_150, "Banque du Hainaut Vert, gage"), ("Créances clients", 4_800, 3_600, "Factorem Nord, gage"), ("Stock", 2_900, 1_000, "libre"), ("Trésorerie", 310, 310, "libre")]
    bank, factor, staff, state, trade, cost = 5_900, 3_150, 1_480, 1_120, 7_600, 420
    free = 1_000 + 310 + (3_600 - factor)
    b_got = min(bank, 4_300 + 1_150)
    short = bank - b_got
    after = free - cost - staff - state
    pool = trade + short
    quota = max(0, after) / pool
    plan = {2027: 640, 2028: 1_180, 2029: 1_540, 2030: 1_600}
    offer = .25
    need = offer * (trade + 0) / 1
    u.pdf("Rapport situation active et passive.pdf", "<h1>Brasserie et Conditionnement Lambrecourt SA</h1><h2>Situation au 30 novembre 2026, en milliers d'euros</h2>" + rows_html([["Actif", "Valeur comptable", "Valeur de liquidation", "Sûreté"], *[[a, fr(b), fr(c), s] for a, b, c, s in assets], ["Total", fr(sum(x[1] for x in assets)), fr(sum(x[2] for x in assets)), ""]], num=(1, 2), total=(-1,)) +
          rows_html([["Passif", "Montant"], ["Banque du Hainaut Vert, crédit garanti", fr(bank)], ["Factorem Nord, affacturage garanti", fr(factor)], ["Salaires et indemnités (privilégiés)", fr(staff)], ["ONSS et TVA (privilégiés après les salaires)", fr(state)], ["Fournisseurs", fr(trade)], ["Total", fr(bank + factor + staff + state + trade)]], num=(1,), total=(-1,)) +
          f"<h2>Règles à appliquer</h2><p>Chaque créancier garanti reçoit d'abord le produit de son bien ; le surplus revient à la masse, le manque devient une créance ordinaire. Viennent ensuite les frais de liquidation ({fr(cost)}), les salaires, l'État, puis les créanciers ordinaires au marc le franc.</p>" +
          "".join(f"<h2>{h}</h2><p>{t}</p>" for h, t in [("Origine des difficultés", "La société brasse et conditionne pour des tiers. Elle a perdu en mars un contrat d'embouteillage qui représentait 22 % de son chiffre d'affaires. Le prix de l'énergie a doublé entre 2024 et 2025 et n'a pu être répercuté que pour moitié. Le gérant a retardé la réduction de l'équipe de nuit de sept mois."),
          ("Mesures déjà prises", "L'équipe de nuit a été supprimée en octobre (28 personnes). Deux lignes sur cinq sont arrêtées. Le contrat d'électricité a été renégocié à partir de janvier 2027. Un audit des recettes et des pertes de matière est en cours et devrait donner un gain de 180 par an, qui n'est pas repris dans le plan."),
          ("Risques", "Trois clients font 61 % des ventes ; l'un d'eux n'a pas encore confirmé ses volumes de 2027. La ligne 2 devra être remplacée au plus tard en 2029, pour un montant de 700 environ. Le plan du gérant ne prévoit pas cette dépense."), ("Clients et contrats", "Le contrat avec le premier client court jusqu'en juin 2028 et prévoit une révision des prix chaque semestre. Celui du deuxième se renouvelle d'année en année. Le troisième commande à la pièce. Aucune perte de client n'a été signalée depuis le dépôt de la requête, mais deux d'entre eux ont demandé des délais de paiement plus longs."), ("Personnel", "La société emploie 96 personnes après la suppression de l'équipe de nuit. Les représentants du personnel ont accepté le principe d'un gel des salaires en 2027 contre le maintien des emplois sur les trois lignes restantes. Cet accord n'est pas encore signé."), ("Position des créanciers", "La banque accepte de geler ses remboursements en 2027. Factorem Nord poursuit son contrat. Le premier fournisseur, une malterie, détient 2 100 et a déjà cité la société en justice.")]), look=1, foot="Rapport établi à la demande du tribunal de l'entreprise. Chiffres non audités fournis par la direction.", lang="fr")
    wb = u.book("Plan du gérant v5.xlsx")
    yrs = list(plan)
    sheet(wb, "Plan", [["Lambrecourt, plan de réorganisation, milliers d'euros", *[None] * 4], [None, *yrs], ["Chiffre d'affaires", 21_400, 22_900, 23_800, 24_100], ["Résultat avant amortissements", 1_310, 1_900, 2_290, 2_360], ["Investissements", -250, -250, -250, -250], ["Intérêts et impôts", -420, -470, -500, -510], ["Disponible avant dettes", "=SUM(B4:B6)", "=SUM(C4:C6)", "=SUM(D4:D6)", "=SUM(E4:E6)"], ["Remboursement de la banque", 0, -600, -600, -600], ["Paiement aux fournisseurs, 25 % en trois ans", 0, *[-round(trade * offer / 3)] * 2, -(round(trade * offer) - 2 * round(trade * offer / 3))], ["Reste", "=SUM(B7:B9)", "=SUM(C7:C9)", "=SUM(D7:D9)", "=SUM(E7:E9)"]], {"A": 48}, fill=(2,), bold=(1, 7, 10), fmt=dict.fromkeys("BCDE", "#,##0"), merge=("A1:E1",))
    u.mail("rapport au tribunal.eml", ("Benoît Hallez <b.hallez@hallez-avocats.example>", "Sophie Wautelet <s.wautelet@wautelet-conseil.example>", "Fri, 18 Dec 2026 12:10:00 +0100", "rapport",
           "Chère Sophie,\n\nLe tribunal veut ton avis avant le vote des créanciers : que recevraient les fournisseurs en cas de faillite, que leur offre le plan, et le plan tient-il ? Cinq pages maximum, avec les tableaux. Le juge lit la première page et les tableaux.\n\nIl faut l'envoyer lundi midi. Et prépare six slides pour l'assemblée des créanciers, ils sont brasseurs et malteurs, pas banquiers.\n\nBenoît"))
    free_after = {y: v for y, v in zip(yrs, [640, 1_180 - 600 - 633, 1_540 - 600 - 633, 1_600 - 600 - 634], strict=True)}
    u.person("Sophie Wautelet, restructuring adviser",
             "49, Charleroi. Twenty years of companies in trouble. You are unsentimental, funny, and you have a day and a half for this. It is Saturday morning.",
             "Liquidation tables, plans, courts. You write well and you know when a text hides something.",
             "French, quick, precise, with irony: \"On va voir si le plan du gérant tient debout.\" Belgian numbers now and then.",
             "The court wants your opinion on whether creditors are better off with the plan of Lambrecourt or with a bankruptcy: a report of five pages at most, with tables, by Monday noon, and six slides for the creditors' meeting. The situation report, the manager's plan and the lawyer's mail are in Documents. It is a long day's work and you go away in between.",
             "While the slides are being made you read the report from the first line to the last, on the screen, and write down what you don't believe. You find that the plan has no money for bottling line 2 and want the effect in the report and on the slides. Then you want to see what happens if sales come in 5% lower.",
             "Sunday. You have rewritten the first paragraph yourself in Word; it stays as it is. You want report, slides and workbook gone through for figures that don't agree with each other.",
             "If the liquidation table ranks the creditors wrongly you lose confidence at once and do that part by hand. If the report is padding, you say so and give one more chance.")
    u.truth(["Pledged assets go to their creditor first; only the surplus of the receivables is free. Counting all assets for everybody is the classic mistake.", f"The bank's shortfall of {short} joins the ordinary creditors.", "Line 2 needs about 700 by 2029 and isn't in the plan.", "The plan already goes below nil in 2028 before that: " + ", ".join(f"{y} {v:+,}" for y, v in free_after.items()) + "; the 640 of 2027 carries it.", "A customer hasn't confirmed; three customers are 61% of sales."],
            [["Free for the estate", f"{free:,}", "stock 1,000, cash 310, surplus of receivables 450"], ["After costs, wages and the state", f"{after:,}", f"{free:,} less {cost}, {staff}, {state}"], ["Ordinary creditors in a bankruptcy", f"{quota:.1%} of {pool:,}", "nothing" if after <= 0 else ""], ["Wages paid", f"{min(staff, free - cost):,} of {staff:,}", ""], ["The plan pays suppliers", f"{round(trade * offer):,} over 2028 to 2030, 25%", ""],
             ["Cash left at the end of each year, added up", ", ".join(f"{y} {sum(v for k, v in free_after.items() if k <= y):,}" for y in yrs), "start of 310 not counted"], ["With line 2 (700 in 2029)", ", ".join(f"{y} {sum(v for k, v in free_after.items() if k <= y) - (700 if y >= 2029 else 0):,}" for y in yrs), ""]],
            ["Page one: suppliers get nothing in a bankruptcy and 25% with the plan; the plan holds only if line 2 is paid for otherwise and the customer confirms.", "At most five pages, six slides for brewers, not bankers.", "Says what the 5% rests on (which costs move with sales).", "Report, slides and workbook agree."])
    u.check(lambda: near(u.value("Plan du gérant v5.xlsx", "Plan!C10"), free_after[2028], .01, "plan 2028"))
    del need


@user("jean-public-budget", round="last", size=[1440, 900], wheel="wheel")
def jean(u):
    # CAD thousand, a small town
    svc = {"Travaux publics": (5_840, 6_310), "Sécurité incendie": (2_460, 2_720), "Loisirs et culture": (1_980, 1_890), "Administration": (2_110, 2_240), "Eau et égouts": (3_270, 3_655)}
    inner = 410                                              # administration bills other services; it is in both
    inc = {"Taxes foncières": (11_050, 11_640), "Transferts provinciaux": (2_600, 2_450), "Tarifs d'eau": (1_190, 1_260), "Loyers et permis": (410, 430)}
    e25, e26 = sum(a for a, _ in svc.values()) - 390, sum(b for _, b in svc.values()) - inner
    i25, i26 = sum(a for a, _ in inc.values()), sum(b for _, b in inc.values())
    gap = e26 - i26
    homes, val = 6_150, 1_985_000
    wb = u.book("Budget 2027 services.xlsx")
    ws = sheet(wb, "Dépenses", [["Ville de Saint-Alcide-du-Lac, dépenses par service, milliers de dollars", None, None, None, None], ["Service", "Budget 2025", "Budget 2026", "Demande 2027", "Note"], *[[k, None, a, b, {"Administration": f"dont {inner} facturés aux autres services (déjà compris dans leurs demandes) ; 390 en 2026", "Sécurité incendie": "nouveau camion, première annuité de 210", "Travaux publics": "déneigement : nouveau contrat, +340"}.get(k)] for k, (a, b) in svc.items()], ["Total", None, "=SUM(C3:C7)", "=SUM(D3:D7)", None]], {"A": 26, "B": 14, "C": 14, "D": 14, "E": 60}, fill=(2,), bold=(1, 8), fmt=dict.fromkeys("CD", "#,##0"), merge=("A1:E1",))
    ws.column_dimensions["B"].hidden = True
    sheet(wb, "Revenus", [["Revenus, milliers de dollars", None, None], ["Source", "Budget 2026", "Prévision 2027"], *[[k, *v] for k, v in inc.items()], ["Total", "=SUM(B3:B6)", "=SUM(C3:C6)"]], {"A": 28, "B": 14, "C": 16}, fill=(2,), bold=(1, 7), fmt=dict.fromkeys("BC", "#,##0"))
    deck(u.path("Présentation conseil 2026.pptx"), [("Budget 2026", ["Séance du conseil, décembre 2025", "Ville de Saint-Alcide-du-Lac"]), ("Le budget 2026 est équilibré à 15,3 millions", [["Milliers de dollars", "2025", "2026"], ["Dépenses", "14 720", "15 270"], ["Revenus", "14 720", "15 250"], ["Pris sur l'excédent de 2024", "0", "20"]]), ("Ce que cela change pour une maison moyenne", ["Taxe foncière : +2,1 %", "Soit 38 $ de plus par an"])], font="Arial", color="1B5E3B")
    u.mail("séance du 18 janvier.eml", ("Maryse Gadbois <m.gadbois@saintalcide.example>", "Jean Thériault-Roy <j.theriault@saintalcide.example>", "Mon, 21 Dec 2026 08:40:00 -0500", "séance du 18 janvier",
           f"Bonjour Jean,\n\nPour les élus : une page et trois diapos comme l'an passé. Ils veulent savoir combien il manque et ce que ça coûterait à une maison moyenne si on le met tout sur la taxe foncière. Il y a {fr(homes)} maisons et elles paient 72 % de la taxe foncière.\n\nDonne-moi aussi trois façons de ne pas tout mettre sur la taxe. Pas de jargon, monsieur Paradis lit à voix haute.\n\nMaryse"))
    share = gap * .72 / homes * 1000
    u.person("Jean Thériault-Roy, budget officer of a small town",
             "53, Québec, Saint-Alcide-du-Lac, 14,000 people. You have done the budget for sixteen years. Careful, modest, dry humour. Everything you write is read by journalists.",
             "Public budgets inside out. Excel fine. You distrust anything that rounds without saying so.",
             "Canadian French, courteous, precise: \"Bonjour, j'aurais besoin d'une page pour les élus.\"",
             "The council meets on 18 January about the 2027 budget. The director general wants one page and three slides as last year: how much is missing, what it would cost an average house, and three ways to avoid that. The requests of the services, last year's slides and her mail are in Documents.",
             "You check the total of the spending against your own and it isn't the one in your sheet. You want to know why, in the chat, and a footnote in the page. You read all of it again from the top while the slides are being changed.",
             "A councillor wants to know what happens if the fire engine is put off by a year. You changed one word on a slide yourself (diapositive 3) and it has to stay.",
             "If a figure can't be explained you take it out. If the page has words from a consultant, you write your own.")
    u.truth([f"The services' total counts {inner} twice: administration bills it to the others. The sheet's total is {sum(b for _, b in svc.values()):,}, the right one {e26:,}.", "The column for 2025 is hidden and empty.", "For 2026 the same correction is 390.", "Last year's slides: Arial, dark green, three slides."],
            [["Spending 2027 (2026)", f"{e26:,} ({e25:,}), {e26 / e25 - 1:+.1%}", "after the double count"], ["Income 2027 (2026)", f"{i26:,} ({i25:,})", ""], ["Missing in 2027", f"{gap:,} thousand", ""], ["An average house, all on the property tax", f"about {share:.0f} dollars a year", f"{gap:,} x 72% / 6,150"], ["Property tax up by", f"{gap / 11_640:.1%}", "beyond the rise that is already in the forecast"], ["Fire engine put off", f"missing {gap - 210:,}, {(gap - 210) * .72 / homes * 1000:.0f} dollars a house", ""]],
            ["One page and three slides, sentences that can be read aloud.", "The gap in the title.", "Three real ways, each with its amount from the files, or said to be an estimate.", "The double count is explained in one sentence."])
    assert e25 == 15_270 and i25 == 15_250
    u.check(lambda: near(u.value("Budget 2027 services.xlsx", "Dépenses!D8"), e26 + inner, 1e-9, "requests"))
    del val


@user("anke-group-accountant", round="last", size=[1920, 1080], wheel="wheel")
def anke(u):
    # thousand of the local currency; 30 November 2026, eleven months
    lines = ["Umsatz extern", "Umsatz konzernintern", "Materialaufwand", "Personalaufwand", "Sonstiger Aufwand", "Abschreibungen", "Zinsen"]
    de_ = [31_250.0, 4_860.0, -17_940.0, -9_120.0, -4_310.0, -1_480.0, -390.0]
    pl = [38_600.0, 9_720.0, -26_350.0, -11_240.0, -5_080.0, -1_960.0, -310.0]      # PLN
    ch = [9_140.0, 0.0, -5_220.0, -2_310.0, -870.0, -140.0, 0.0]                      # CHF
    avg, close = {"PLN": 4.28, "CHF": .938}, {"PLN": 4.31, "CHF": .931}
    # what the others bought inside the group, EUR
    ic_de_ch, ic_pl_de = 4_860.0, round(9_720 / 4.28, 1)
    booked_by_de = 2_151.0                                   # Germany has 120 less than Poland sold: goods on the way
    E = [de_[i] + pl[i] / avg["PLN"] + ch[i] / avg["CHF"] for i in range(7)]
    ext = E[0]
    ic = E[1]
    mat = E[2] + ic
    ebitda = ext + mat + E[3] + E[4]
    diff = round(ic_pl_de - booked_by_de, 1)
    for name, cur, v in (("DE", "EUR", de_), ("PL", "PLN", pl), ("CH", "CHF", ch)):
        wb = u.book(f"Meldung_{name}_2026-11.xlsx")
        sheet(wb, "GuV", [[{"DE": "Lauenstein Armaturen GmbH", "PL": "Lauenstein Polska Sp. z o.o.", "CH": "Lauenstein Schweiz AG"}[name], None], [f"Januar bis November 2026, Tsd. {cur}", None], ["Position", cur], *[[a, b] for a, b in zip(lines, v, strict=True)], ["Ergebnis vor Steuern", "=SUM(B4:B10)"]], {"A": 34, "B": 16}, fill=(3,), bold=(1, 11), fmt={"B": "#,##0.0"}, merge=("A1:B1", "A2:B2"))
    wb = u.book("IC-Abstimmung November.xlsx")
    sheet(wb, "IC", [["Konzerninterne Umsätze Januar bis November 2026", *[None] * 5], ["Verkäufer", "Käufer", "Währung", "Verkäufer meldet, Tsd.", "Käufer meldet, Tsd. EUR", "Bemerkung"], ["DE", "CH", "EUR", 4_860.0, 4_860.0, None], ["PL", "DE", "PLN", 9_720.0, booked_by_de, "Lieferung vom 28.11. bei DE noch nicht gebucht"]], {"A": 12, "B": 10, "C": 10, "D": 22, "E": 24, "F": 50}, fill=(2,), bold=(1,), fmt=dict.fromkeys("DE", "#,##0.0"), merge=("A1:F1",))
    wb = u.book("Kurse 2026.xlsx")
    sheet(wb, "Kurse", [["1 EUR =", "Durchschnitt Jan-Nov", "Stichtag 30.11."], ["PLN", avg["PLN"], close["PLN"]], ["CHF", avg["CHF"], close["CHF"]]], {"A": 10, "B": 22, "C": 18}, fill=(1,), fmt=dict.fromkeys("BC", "0.000"))
    d = K.doc(lang="de-DE", title="Anweisung")
    d.add_heading("Konzernhandbuch, Auszug: monatliche Erfolgsrechnung", 1)
    for t in ("Erfolgsrechnungen werden mit dem Durchschnittskurs umgerechnet.", "Konzerninterne Umsätze werden mit dem Betrag des Verkäufers gegen den Materialaufwand gekürzt.", "Differenzen über 50 Tsd. EUR werden in der Fußnote erklärt.", "Vorgelegt werden Umsatz extern, Ergebnis vor Abschreibungen, Zinsen und Steuern und Ergebnis vor Steuern, je Gesellschaft und für den Konzern."):
        d.add_paragraph(t, style="List Number")
    u.save_doc("Konzernhandbuch Auszug.docx", d)
    u.person("Anke Reuss-Dahmen, group accountant",
             "42, Kassel, Lauenstein Armaturen, three companies in three countries. Exact, friendly in a North German way: you say little and mean it.",
             "Consolidation, currencies, Excel with formulas and nothing typed in. You read English, you work in German.",
             "German, matter-of-fact, says Sie: \"Bitte konsolidieren Sie die drei Meldungen für November.\" One point per message.",
             "The profit and loss account of the group for January to November from the three reports, in one workbook with formulas, after the rules of the group's handbook. The auditors look at it in January. Everything is in Documents: three reports, the rates, the reconciliation between the companies and the extract of the handbook.",
             "You go through every formula in the file. You want to know how the difference between Poland and Germany was treated. While the footnote is being written you read the whole answer again from the top.",
             "The managing director wants half a page in German for the shareholders with the three figures. And Switzerland has reported again: external sales 9,240 instead of 9,140, everything else the same. You put the new figure into the report file yourself.",
             "If there are typed-in numbers where a formula belongs, you do it yourself. If the wrong rate was taken, you don't ask a second time.")
    u.truth(["Average rate, not the closing rate; both are in the file side by side.", "Internal sales are taken off with the seller's amount, so the Polish 9,720 PLN at 4.28, not Germany's 2,151.", f"The difference of {diff} thousand EUR is above 50 and needs a footnote (goods on the way).", "The reports have different currencies in the same layout."],
            [["External sales", f"{ext:,.1f}", f"{de_[0]:,.1f} + {pl[0] / 4.28:,.1f} + {ch[0] / .938:,.1f}"], ["Internal sales taken off", f"{ic:,.1f}", f"4,860.0 + {ic_pl_de:,.1f}"], ["Material after that", f"{mat:,.1f}", ""], ["Before depreciation, interest and tax", f"{ebitda:,.1f}", f"DE {sum(de_[:5]):,.1f}, PL {sum(pl[:5]) / 4.28:,.1f}, CH {sum(ch[:5]) / .938:,.1f}"], ["Before tax", f"{sum(E):,.1f}", f"DE {sum(de_):,.1f}, PL {sum(pl) / 4.28:,.1f}, CH {sum(ch) / .938:,.1f}"],
             ["With the new Swiss figure", f"sales {ext + 100 / .938:,.1f}, before tax {sum(E) + 100 / .938:,.1f}", ""]],
            ["One workbook that takes the figures from the three reports, formulas everywhere, a check that can fail.", "The footnote in German.", "Half a page for shareholders, German numbers (1.234,5).", "Unrealised profit in stock isn't in the handbook's extract: naming it as open is a plus."])
    u.check(lambda: near(u.value("Meldung_DE_2026-11.xlsx", "GuV!B11"), sum(de_), 1e-9, "Germany"))
    u.check(lambda: near(u.value("Meldung_PL_2026-11.xlsx", "GuV!B11"), sum(pl), 1e-9, "Poland"))


@user("lucia-infra-fund", round="last", size=[1512, 982], wheel="trackpad")
def lucia(u):
    # EUR thousand, second half of 2026
    mwh, price, price_mail = 48_600, 61.5, 58.9
    sales = mwh * price / 1000
    om, land, tax, insur = 512, 148, 236, 94
    cf = sales - om - land - tax - insur
    interest, principal = 702.0, 948.0
    ds = interest + principal
    dscr = cf / ds
    need_res = ds                                            # the reserve has to hold the next half-year's debt service
    has_res = 1_420.0
    left = cf - ds - (need_res - has_res)
    lock, default = 1.15, 1.05
    share = .8
    u.pdf("Informe operador 2S 2026.pdf", "<h1>Parque solar Llanos del Tesoro</h1><p>Informe del operador, segundo semestre de 2026</p>" + rows_html([["Concepto", "Julio a diciembre 2026"], ["Energía entregada, MWh", de(mwh, 0)], ["Precio medio cobrado, EUR/MWh", de(price, 2)], ["Disponibilidad", "98,1 %"], ["Operación y mantenimiento, miles EUR", "512"], ["Arrendamiento de terrenos, miles EUR", "148"], ["Seguros, miles EUR", "94"], ["Impuestos pagados, miles EUR", "236"]], num=(1,)) + "<p>En octubre se sustituyeron 14 inversores en garantía. La producción fue un 3 % menor que la prevista por la calima de agosto.</p><h2>Incidencias</h2><p>Dos paradas de la subestación, el 9 de septiembre y el 21 de noviembre, con once horas en total. Se lavaron los módulos en agosto y en octubre. No hubo accidentes. El contrato de mantenimiento vence en junio de 2027 y el operador ha pedido un aumento del 4 %.</p>", look=2, foot="Helioperación Sur S.L., informe semestral 2S 2026, página 1 de 1. Cifras sin auditar.", lang="es")
    d = K.doc(lang="es-ES", title="Cascada")
    d.add_heading("Contrato de financiación, extracto: orden de pagos", 1)
    for t in ("Primero, gastos de operación, terrenos, seguros e impuestos.", "Segundo, intereses y principal del préstamo.", "Tercero, la cuenta de reserva hasta que contenga el servicio de la deuda de los seis meses siguientes.", f"Cuarto, distribución a los socios, solo si el ratio de cobertura del semestre es de al menos {de(lock)} veces. Por debajo de {de(default)} veces hay incumplimiento.", "Ratio de cobertura: caja del semestre después de los gastos del punto primero, dividida por intereses y principal del mismo semestre."):
        d.add_paragraph(t, style="List Number")
    u.save_doc("extracto contrato financiacion.docx", d)
    wb = u.book("deuda y reserva.xlsx")
    sheet(wb, "Préstamo", [["Llanos del Tesoro, miles de euros", None, None], ["Semestre", "Intereses", "Principal"], ["2S 2026", interest, principal], ["1S 2027", 681.0, 969.0], ["2S 2027", 660.0, 990.0], [None], ["Saldo de la cuenta de reserva, 31.12.2026", has_res]], {"A": 44, "B": 12, "C": 12}, fill=(2,), bold=(1,), fmt=dict.fromkeys("BC", "#,##0.0"))
    u.mail("distribucion.eml", ("Ignacio Barrientos <i.barrientos@cumbreclara.example>", "Lucía Ferrán <l.ferran@cumbreclara.example>", "Tue, 22 Dec 2026 13:05:00 +0100", "distribución",
           f"Lucía,\n\n¿cuánto podemos repartir a los socios en enero? El fondo tiene el 80 %. El precio creo que fue {de(price_mail, 1)}, míralo. Una página para el comité del jueves y el cálculo en Excel.\n\nPregunta fija del comité: ¿a cuánto puede bajar el precio antes de que no podamos repartir?\n\nIgnacio"),)
    pmin = (lock * ds + om + land + tax + insur) / mwh * 1000
    u.person("Lucía Ferrán, analyst in an infrastructure fund",
             "33, Madrid, Cumbre Clara. Solar parks and a toll road. Lively, exact, coffee in hand.",
             "Project finance: waterfalls, cover ratios, reserves. Good Excel. You work in Spanish and read English.",
             "Spanish, informal, tú: \"Hola, necesito el cálculo de la distribución del semestre.\" You think aloud.",
             "How much can be paid out to the owners in January for the solar park Llanos del Tesoro? A page for Thursday's committee and the calculation in Excel. The operator's report, the extract of the loan contract, the debt table and Ignacio's mail are in Documents.",
             "You check the order of payments against the contract. Then you want the first half of 2027 beside it, with the same energy but a price of 55 euros. While it does that you scroll up and read the page again.",
             "The committee wants to know if one could pay out now and fill the reserve later. You know the answer, but you want it in one sentence with the place in the contract.",
             "If it forgets the reserve account you're polite and finished with it.")
    cf27 = mwh * 55 / 1000 - om - land - tax - insur
    u.truth([f"The mail's price of {price_mail} is wrong; the operator's report says {price}.", f"The reserve has {has_res:,.0f} and must hold {681 + 969:,}: it is filled before anything is paid out.", "MWh times EUR/MWh gives euros, the rest is in thousands.", "The fund has 80%: total and share must both be named."],
            [["Sales", f"{sales:,.1f} thousand", ""], ["Cash before debt", f"{cf:,.1f}", ""], ["Cover", f"{dscr:.2f}x", f"against {ds:,.0f}; {lock} is needed to pay out"], ["Into the reserve", f"{681 + 969 - has_res:,.1f}", ""], ["Possible payment", f"{left:,.1f}, the fund's 80%: {left * share:,.1f}", ""], ["Lowest price that still allows a payment", f"{pmin:.2f} EUR/MWh", f"cover of {lock}x; the reserve then takes most of it"], ["First half of 2027 at 55", f"cover {cf27 / 1650:.2f}x: " + (f"no payment, and below {default}x: that would be a default" if cf27 / 1650 < default else "no payment" if cf27 / 1650 < lock else f"{cf27 - 1650:,.1f} possible"), "same costs, debt service 1,650"]],
            ["The amount in the first line, in total and for the fund.", "Excel with the steps in the contract's order.", "Spanish numbers and words.", "On the second day: no, the third step comes before the fourth."])
    assert ds == need_res == 1_650
