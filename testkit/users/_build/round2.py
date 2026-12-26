"""The twelve users of the second round, r1 to r12: six at home in Arabic or French, the others English."""
import random
from datetime import date

from ukit import K, ar, f0, f2, fr, hand, near, page, photo, rows_html, rtl, scan, sheet, user

SAME_DAY = "You don't come back. What you have at the end of today is what you use."


@user("r1-salma-payroll", round="second", size=[1440, 900], wheel="trackpad")
def r1(u):
    # SAR a month. End of service: half a month's pay a year for five years, then a month
    end = date(2026, 12, 31)
    staff = [("فهد العنزي", "2017-03-01", 7_200, 1_800, 720, "انتهاء العقد", 0, 11), ("أحمد زيدان", "2023-02-15", 5_400, 1_350, 540, "استقالة", 0, 19), ("راجيش كومار", "2014-06-01", 3_600, 900, 360, "استقالة", 0, 42),
             ("ماهر الخطيب", "2018-09-10", 6_800, 1_700, 680, "استقالة", 120, 6), ("سارة الدوسري", "2025-08-01", 6_000, 1_500, 600, "استقالة", 0, 9), ("جوزيف سانتوس", "2021-05-20", 4_100, 1_025, 410, "انتهاء العقد", 0, 27)]

    def award(s, why=None):
        _, start, b, h, t, reason, unpaid, _ = s
        w, y = b + h + t, ((end - date.fromisoformat(start)).days + 1 - unpaid) / 365
        full = w * .5 * min(y, 5) + w * max(0, y - 5)
        share = 1 if (why or reason) != "استقالة" or y >= 10 else 2 / 3 if y >= 5 else 1 / 3 if y >= 2 else 0
        return w, y, full, share, full * share

    wb = u.book("المغادرون ديسمبر 2026.xlsx")
    sheet(wb, "المغادرون", [["كشف المغادرين في 31 ديسمبر 2026", *[None] * 8], ["م", "الاسم", "تاريخ المباشرة", "الأساسي", "بدل السكن", "بدل النقل", "سبب المغادرة", "إجازة بدون راتب (يوم)", "رصيد الإجازة (يوم)"],
                               *[[i, n, s, b, h, t, why, up, lv] for i, (n, s, b, h, t, why, up, lv) in enumerate(staff, 1)]], {"A": 5, "B": 20, "C": 16, "D": 11, "E": 11, "F": 11, "G": 16, "H": 22, "I": 20}, bold=(1,), fill=(2,), fmt=dict.fromkeys("DEF", "#,##0"), rtl=True, font="Arial", merge=("A1:I1",))
    wb = u.book("حاسبة نهاية الخدمة - قديمة.xlsx")
    sheet(wb, "حساب", [["الاسم", "الأساسي", "سنوات الخدمة", "المكافأة"], *[[n, b, round((end - date.fromisoformat(s)).days / 365, 2), f"=B{i}*C{i}"] for i, (n, s, b, *_) in enumerate(staff, 2)], ["المجموع", None, None, "=SUM(D2:D7)"]], {"A": 22, "B": 14, "C": 16, "D": 16}, fill=(1,), bold=(8,), fmt={"B": "#,##0", "D": "#,##0.00", "C": "0.00"}, rtl=True, font="Arial")
    art = [("نطاق اللائحة", "تسري هذه اللائحة على جميع العاملين في الشركة بعقود محددة المدة أو غير محددة المدة، وتُقرأ مع عقد العمل. إذا تعارض نص فيها مع العقد أُخذ بما هو أصلح للعامل."),
           ("ساعات العمل", "ساعات العمل ثماني ساعات في اليوم وثمان وأربعون ساعة في الأسبوع، وتنقص ساعتين يومياً في شهر رمضان. لا تُحسب فترات الراحة والصلاة والطعام من ساعات العمل."),
           ("الإجازة السنوية", "يستحق العامل إجازة سنوية مدتها واحد وعشرون يوماً، ترتفع إلى ثلاثين يوماً إذا أمضى في الشركة خمس سنوات متصلة. عند انتهاء الخدمة يُصرف له أجر ما لم يستعمله منها، ويُحسب اليوم على أساس ثلث عُشر الأجر الشهري الأخير."),
           ("الأجر", "الأجر الأخير هو الراتب الأساسي مضافاً إليه بدل السكن وبدل النقل. لا يدخل فيه العمل الإضافي ولا المكافآت التي تُصرف مرة واحدة."),
           ("مكافأة نهاية الخدمة", "عند انتهاء علاقة العمل تُصرف للعامل مكافأة قدرها أجر نصف شهر عن كل سنة من السنوات الخمس الأولى، وأجر شهر عن كل سنة بعدها. تُحسب أجزاء السنة بنسبتها، والسنة ٣٦٥ يوماً."),
           ("المكافأة عند الاستقالة", "إذا انتهت العلاقة باستقالة العامل فلا مكافأة له قبل إتمام سنتين. ويستحق ثلث المكافأة إذا أتم سنتين ولم يتم خمساً، وثلثيها إذا أتم خمساً ولم يتم عشراً، والمكافأة كاملة إذا أتم عشر سنوات فأكثر."),
           ("الإجازة بدون راتب", "إذا زادت الإجازة بدون راتب على عشرين يوماً في مجموعها فلا تدخل مدتها كلها في حساب سنوات الخدمة."),
           ("موعد الصرف", "تُصرف المستحقات خلال أسبوع من انتهاء العلاقة إذا أنهتها الشركة، وخلال أسبوعين إذا أنهاها العامل."),
           ("العهد", "يسلم العامل ما في عهدته قبل آخر يوم عمل. لا تُحسم قيمة العهدة من المكافأة إلا بموافقته المكتوبة أو بحكم."),
           ("شهادة الخدمة", "تُعطى للعامل شهادة خدمة بلا مقابل، يُذكر فيها تاريخ مباشرته وتاريخ انتهاء عمله ومهنته وأجره الأخير، ولا يُذكر فيها ما يسيء إلى سمعته.")]
    u.pdf("لائحة العمل الداخلية.pdf", "<h1>شركة أركان الوادي للصيانة</h1><p>لائحة العمل الداخلية، نسخة ٢٠٢٤</p>" + "".join(f"<h3>المادة {ar(i)}: {h}</h3><p>{t}</p>" for i, (h, t) in enumerate(art, 1)), look=2, foot="للاستعمال الداخلي", lang="ar", rtl=True)
    u.mail("مغادرو ديسمبر.eml", ("ناصر الشهري <n.shehri@arkanwadi.example>", "سلمى العتيبي <s.otaibi@arkanwadi.example>", "Thu, 24 Dec 2026 09:10:00 +0300", "مغادرو ديسمبر",
           "أستاذة سلمى،\n\nأرجو تجهيز مستحقات الستة قبل نهاية الأسبوع. للعلم: أحمد زيدان لم يستقل، نحن الذين لم نجدد عقده، والكشف فيه خطأ.\n\nأريد أن يفهم كل واحد منهم رقمه دون أن يتصل بي.\n\nناصر"))
    u.person("سلمى العتيبي, payroll officer",
             "31, Riyadh, a maintenance company with 240 staff. Six people leave on 31 December. The last time somebody in your job got a sum wrong it went to the labour court, so you check everything twice.",
             "Payroll, allowances, leave. You know the rules roughly, not by heart. You took over a calculator from the man before you and don't trust it.",
             "Arabic, polite and exact: \"السلام عليكم، عندي ستة موظفين آخر يوم لهم ٣١ ديسمبر وأحتاج مستحقاتهم\". Full sentences.",
             "What each of the six gets: the end of service award and the leave that wasn't taken, in one Excel sheet that your manager can check line by line. The staff list, the company's work rules, the old calculator and the manager's mail are in Documents.",
             "You want the rules on leaving explained to you in the chat, every article that matters here, in full and in simple words, because you have to defend it. You read that slowly from the top, back and forth, while meshpool is still making the letters: one short letter for each of the six with his sum and how it comes about.",
             SAME_DAY,
             "If one of the six is wrong and it doesn't notice, you do all of them by hand. If the letters sound like a court, you write them yourself.")
    out = []
    for s in staff:
        w, y, full, share, a = award(s, "انتهاء العقد" if s[0].startswith("أحمد") else None)
        out.append((s[0], w, y, full, share, a, s[7] * w / 30))
    wrong = award(staff[1])[4]
    u.truth(["Ahmed Zidan: the list says he resigned, the manager's mail says the contract wasn't renewed. The mail is newer and says the list is wrong: he gets all of it.", "Maher: 120 days of unpaid leave don't count as service (article 7).", "Pay is basic plus housing plus transport (article 4). The old calculator takes basic only, and a whole month for every year.", "Sara: less than two years and resigned, so no award, but her leave is paid.", "Rajesh resigned but has more than ten years: all of it."],
            [[n, f"award {a:,.2f}, leave {lv:,.2f}, together {a + lv:,.2f}", f"pay {w:,}, {y:.2f} years, share {share:.0%}"] for n, w, y, full, share, a, lv in out] +
            [["All six", f"award {sum(x[5] for x in out):,.2f}, leave {sum(x[6] for x in out):,.2f}, together {sum(x[5] + x[6] for x in out):,.2f}", "a day more or less at the ends is fine"], ["Ahmed if he had resigned", f"{wrong:,.2f}", "wrong"]],
            ["Excel with live formulas, right to left, one line for each person, years and share visible.", "The change for Ahmed is said openly, not just done.", "Six letters of a few lines, friendly, each with its own way to the sum.", "The explanation keeps to the company's rules and says so; it doesn't bring in the law from memory as a fact."])
    u.check(lambda: near(u.value("حاسبة نهاية الخدمة - قديمة.xlsx", "حساب!D8"), sum(s[2] * round((end - date.fromisoformat(s[1])).days / 365, 2) for s in staff), 1e-9, "old"))


@user("r2-karim-site-claims", round="second", size=[1536, 864], wheel="wheel")
def r2(u):
    # EGP. A contractor's monthly claim: name, unit, contract quantity, rate, before, now
    items = [("أعمال الحفر", "م٣", 4_200, 185, 4_200, 4_200), ("خرسانة عادية", "م٣", 310, 2_450, 310, 310), ("خرسانة مسلحة", "م٣", 1_150, 4_900, 780, 965), ("حديد تسليح", "طن", 138, 46_500, 92, 117.4), ("أعمال المباني", "م٣", 640, 1_850, 120, 385), ("طبقات العزل", "م٢", 900, 240, 0, 1_040)]
    prev = sum(r * b for _, _, _, r, b, _ in items)
    now = sum(r * min(q, c) for _, _, q, r, _, c in items)
    works, extra = now - prev, (1_040 - 900) * 240
    ret, adv = works * .05, works * .10
    net = works - ret - adv
    wb = u.book("جدول الكميات.xlsx")
    sheet(wb, "الكميات", [["مشروع مخازن برج الندى، جدول كميات العقد ومتابعته", *[None] * 6], ["م", "البند", "الوحدة", "كمية العقد", "الفئة", "المنفذ حتى المستخلص 6", "قيمة العقد"],
                             *[[i, n, un, q, r, 760 if n == "خرسانة مسلحة" else b, f"=D{i + 2}*E{i + 2}"] for i, (n, un, q, r, b, _) in enumerate(items, 1)], [None, "الإجمالي", None, None, None, None, "=SUM(G3:G8)"]], {"A": 5, "B": 22, "C": 9, "D": 13, "E": 12, "F": 24, "G": 18}, bold=(1, 9), fill=(2,), fmt={**dict.fromkeys("DEF", "#,##0.0"), "G": "#,##0"}, rtl=True, font="Arial", merge=("A1:G1",))
    u.pdf("مستخلص رقم 6 معتمد.pdf", "<h1>مستخلص جاري رقم ٦</h1><p>المشروع: مخازن برج الندى. المقاول: شركة مرسى النورس للمقاولات. حتى ٣٠ نوفمبر ٢٠٢٦. اعتمده الاستشاري في ٦ ديسمبر ٢٠٢٦.</p>" +
          rows_html([["البند", "الوحدة", "الكمية", "الفئة", "القيمة بالجنيه"], *[[n, un, ar(b), ar(r), ar(b * r)] for n, un, _, r, b, _ in items], ["إجمالي الأعمال حتى تاريخه", "", "", "", ar(prev)], ["يخصم: محتجز ضمان ٥٪", "", "", "", ar(prev * .05)], ["يخصم: استرداد الدفعة المقدمة ١٠٪", "", "", "", ar(prev * .1)], ["صافي ما صُرف حتى المستخلص ٦", "", "", "", ar(prev * .85)]], num=(2, 3, 4), total=(-1, -4)), look=0, foot="نسخة المقاول", lang="ar", rtl=True)
    m = page(hand("<h2>حصر الموقع ٢٤/١٢ (إجمالي من أول المشروع)</h2>" + rows_html([["البند", "الكمية"], ["حفر", "٤٢٠٠ م٣ خلصان"], ["خ. عادية", "٣١٠ م٣ خلصان"], ["خ. مسلحة", "٩٦٥ م٣"], ["حديد", "١١٧٤٠٠ كجم"], ["مباني", "٣٨٥ م٣"], ["عزل", "١٠٤٠ م٢"]]) + "<p>العزل زاد عشان الدروة، المهندس طلبها شفوي</p><p>عماد</p>", seed=5, arabic=True), lang="ar", rtl=True, w=900, h=900, scale=1.4, css="body{font-size:25px}td,th{padding:9px 14px}")
    u.pic("IMG-20261224-WA0007.jpg", photo(m, seed=52, turn=-3, lean=.05))
    u.mail("رد الاستشاري.eml", ("م. هالة شكري <h.shoukry@miyar-eng.example>", "م. كريم الجمال <k.gammal@marsa-nawras.example>", "Wed, 23 Dec 2026 14:05:00 +0200", "المستخلص ٧",
           "م. كريم،\n\nأستلم المستخلص رقم ٧ حتى الأحد. تذكير بشروط العقد: يحجز ٥٪ من قيمة كل مستخلص، ويسترد من الدفعة المقدمة ١٠٪ من قيمة كل مستخلص. ما زاد على كمية العقد لا يُصرف إلا بأمر تغيير مكتوب، ولم يصدر حتى اليوم أي أمر تغيير.\n\nم. هالة شكري"))
    u.person("كريم الجمال, cost engineer with a building contractor",
             "36, Alexandria. Half the day on the site, half in a cabin with a laptop. The company lives from one monthly claim to the next. You don't want to be asked the whole time whether something may be done: if a program does that, you look for a way to make it stop.",
             "Quantities, rates, claims, contracts. Excel for tables, nothing fancy. You hate waiting in front of a screen.",
             "Egyptian Arabic with site words, short: \"عايز المستخلص رقم ٧ جاهز يتبعت للاستشاري\". Typing mistakes.",
             "Claim number 7, in the form of number 6, ready to go to the consultant on Sunday. The signed claim 6, the bill of quantities, the consultant's mail and a photo of the foreman's sheet are in Documents.",
             "You never sit and watch. While the claim is being made you start something else in a second chat: a letter to the consultant asking for the written order for the extra insulation. Then you have a look round what can be set in this program, look at what is in your files, and go back to the first chat to see how far it is. You mix the two up once.",
             SAME_DAY,
             "If the claim has a quantity that the consultant will cross out, she sends all of it back, and you're better off with your old sheet. If you can't find the first chat again, you swear and close it.")
    u.truth(["The foreman writes steel in kilograms (117,400); the contract has tonnes.", "Insulation: 1,040 done against 900 in the contract, and no written order: only 900 can be claimed; the rest is asked for in the letter.", "Reinforced concrete up to claim 6: the Excel says 760, the signed claim 780. The signed one counts.", "The foreman's sheet is from the start of the project, not for the month."],
            [["Works up to claim 6", f"{prev:,.0f}", "signed claim"], ["Works up to claim 7", f"{now:,.0f}", "insulation at 900"], ["Works of this claim", f"{works:,.0f}", ""], ["Kept back 5%, advance 10%", f"{ret:,.0f} and {adv:,.0f}", ""], ["Net of claim 7", f"{net:,.0f}", ""], ["Extra insulation, for the letter", f"140 m2, {extra:,.0f}", "not in the claim"], ["If 760 were used", f"{works + 20 * 4_900:,.0f}", "wrong"]],
            ["Looks like claim 6: same columns, same order of the deductions, right to left.", "Says in the reply what was left out and why.", "The letter asks for the order, names quantity, reason and value, and admits that the request was by word of mouth.", "Both chats keep their own files."])
    u.check(lambda: near(u.value("جدول الكميات.xlsx", "الكميات!G9"), sum(q * r for _, _, q, r, *_ in items), 1e-9, "contract"))


@user("r3-layla-vat", round="second", size=[1366, 768], wheel="trackpad", dark=True)
def r3(u):
    # AED, 5%. Quarter September to November 2026
    sales = [("S-1181", "03/09/2026", "فندق الريحان", "خاضعة", 48_000), ("S-1182", "11/09/2026", "مجلس الواحة", "خاضعة", 12_600), ("S-1183", "19/09/2026", "Harlan Living, Oslo", "تصدير", 36_500), ("S-1184", "28/09/2026", "عيادات النبض", "خاضعة", 22_400), ("S-1185", "06/10/2026", "سارة الكعبي", "خاضعة", 7_850), ("S-1186", "15/10/2026", "فندق الريحان", "خاضعة", 31_200),
             ("S-1187", "22/10/2026", "مكاتب السارية", "خاضعة", 18_900), ("S-1188", "30/10/2026", "فندق الريحان", "إشعار دائن", -4_800), ("S-1189", "08/11/2026", "Harlan Living, Oslo", "تصدير", 27_300), ("S-1190", "17/11/2026", "حضانة الفراشة", "خاضعة", 9_450), ("S-1191", "26/11/2026", "مجلس الواحة", "خاضعة", 15_700), ("S-1192", "02/12/2026", "عيادات النبض", "خاضعة", 26_000)]
    buys = [("P-501", "2026-09-05", "أخشاب الميناء", "خشب", 41_300, .05), ("P-502", "2026-09-14", "نسيج الشرق", "قماش", 13_750, .05), ("P-503", "2026-09-30", "بناية الورشة", "إيجار الورشة", 24_000, .05), ("P-504", "2026-10-09", "مطعم السفرة", "عشاء للعملاء", 3_200, .05), ("P-505", "2026-10-12", "أخشاب الميناء", "خشب", 28_600, .05), ("P- 505", "2026-10-12", "أخشاب الميناء", "خشب", 28_600, .05),
            ("P-506", "2026-10-28", "Studio Verrani, Milano", "تصميم، مورد من خارج الدولة", 30_000, 0), ("P-507", "2026-11-03", "شحن السهم", "نقل داخلي", 6_900, .05), ("P-508", "2026-11-18", "عدد وأدوات البرج", "أدوات", 4_400, .05), ("P-509", "2026-11-25", "بناية الورشة", "كهرباء", 5_150, .05)]
    std = sum(x[4] for x in sales[:-1] if x[3] != "تصدير")
    zero = sum(x[4] for x in sales if x[3] == "تصدير")
    ok = [b for b in buys if b[0] not in ("P-504", "P- 505", "P-506", "P-508")]
    inn = sum(b[4] for b in ok)
    out_tax, rev, in_tax = std * .05, 30_000 * .05, inn * .05
    due = out_tax + rev - in_tax - rev
    u.csv("مبيعات سبتمبر-نوفمبر.csv", [["رقم الفاتورة", "التاريخ", "العميل", "النوع", "الصافي", "الضريبة"], *[[a, b, c, t, n, 0 if t == "تصدير" else round(n * .05, 2)] for a, b, c, t, n in sales]])
    wb = u.book("مشتريات الربع.xlsx")
    sheet(wb, "مشتريات", [["رقم", "التاريخ", "المورد", "البيان", "الصافي", "الضريبة", "الإجمالي"], *[[a, d_, s, t, n, f"=E{i}*{r}", f"=E{i}+F{i}"] for i, (a, d_, s, t, n, r) in enumerate(buys, 2)], ["المجموع", None, None, None, "=SUM(E2:E11)", "=SUM(F2:F11)", "=SUM(G2:G11)"]], {"A": 10, "B": 13, "C": 26, "D": 28, "E": 12, "F": 12, "G": 13}, fill=(1,), bold=(12,), fmt=dict.fromkeys("EFG", "#,##0.00"), rtl=True, font="Arial")
    im = page("<h1 style='text-align:center'>عدد وأدوات البرج</h1><p style='text-align:center'>إيصال نقدي ٧٧٤١، ١٨/١١/٢٠٢٦</p>" + rows_html([["الصنف", "المبلغ"], ["منشار ومثاقب", ar(3_150)], ["قطع غيار", ar(1_250)], ["المجموع مع الضريبة", ar(4_620)]], num=(1,), total=(-1,)) + "<p>شكراً لزيارتكم</p>", lang="ar", rtl=True, w=620, h=760, scale=1.5, css="body{font-size:22px}")
    u.pic("إيصال.jpg", photo(im, seed=61, turn=4, lean=.04, desk=(70, 72, 80)))
    u.pdf("إقرار الربع السابق.pdf", "<h1>ملخص إقرار ضريبة القيمة المضافة</h1><p>أثاث نخلة الجزيرة. يونيو إلى أغسطس ٢٠٢٦. بالدرهم.</p>" + rows_html([["الخانة", "الصافي", "الضريبة"], ["١. مبيعات بالنسبة الأساسية", ar(142_300), ar(7_115)], ["٢. مبيعات بنسبة الصفر", ar(41_200), ar(0)], ["٣. توريدات باحتساب عكسي", ar(0), ar(0)], ["٤. مشتريات قابلة للاسترداد", ar(96_400), ar(4_820)], ["٥. استرداد الاحتساب العكسي", ar(0), ar(0)], ["صافي الضريبة المستحقة", "", ar(2_295)]], num=(1, 2), total=(-1,)) + "<p>قواعد المكتب: لا تُسترد ضريبة الضيافة. لا تُسترد ضريبة دون فاتورة ضريبية فيها رقم تسجيل المورد. الخدمات من خارج الدولة تُسجل باحتساب عكسي في الخانتين ٣ و٥. تدخل الفاتورة في ربع تاريخها.</p>", look=4, foot="أعده مكتب محاسبة خارجي", lang="ar", rtl=True)
    u.person("ليلى الحوسني, accountant in a furniture workshop",
             "28, Sharjah. The only accountant, two years in the job. The return for September to November must be in by Monday; the owner signs what you give him.",
             "Entries, invoices, the bank. The tax return you have only done twice, with an outside office helping; their rules stand at the bottom of the last one.",
             "Arabic, a little shy, short: \"مرحبا، ممكن تساعدني في إقرار الضريبة؟\". You say thank you.",
             "The figures for each box of the tax return, in the form of the last one, with the way to them in Excel. The sales export, the purchases, the last return and a photo of a receipt are in Documents.",
             "You want to know why your own total for the input tax was higher. You ask about each invoice that isn't in it, one after the other.",
             "The owner has found the proper tax invoice for the tools, with the supplier's number on it, so those 4,400 dirhams now count. You type that yourself in the Excel and want the boxes and the short summary for the owner to follow. Then you ask what to do with the invoice of December.",
             "If the boxes and the Excel don't say the same, you call the outside office. If it treats you like a child, too.")
    u.truth(["Invoice S-1192 is from 2 December: next quarter.", "Purchase 505 is there twice, once written \"P- 505\".", "Dinner for customers: no input tax (the office's rule).", "Tools: only a till receipt without the supplier's number, so not yet; on day two it counts.", "The design from Milan: reverse charge, in both boxes.", "The credit note is negative and reduces box 1."],
            [["Box 1", f"{std:,} and {out_tax:,.2f}", ""], ["Box 2", f"{zero:,} and 0", ""], ["Boxes 3 and 5", f"30,000 and {rev:,.2f}", "both"], ["Box 4", f"{inn:,} and {in_tax:,.2f}", ""], ["To pay, day one", f"{due:,.2f}", ""], ["To pay, day two", f"{due - 220:,.2f}", "4,400 at 5% more input tax"], ["Input tax by the plain sum of her sheet", f"{sum(b[4] * b[5] for b in buys):,.2f}", "wrong"]],
            ["The boxes in the order and words of the last return.", "Each invoice left out is named with its reason.", "Day two: her own entry stays, everything that hangs on it follows.", "It says that these are the office's rules, to be confirmed with them where in doubt."])
    u.check(lambda: near(u.value("مشتريات الربع.xlsx", "مشتريات!F12"), sum(b[4] * b[5] for b in buys), 1e-9, "input tax"))


@user("r4-maryse-copropriete", round="second", size=[1366, 768], wheel="wheel", zoom=1.25)
def r4(u):
    lots = [(1, "Boutique, rez-de-chaussée", "Mme Ollivaud", 145, 0), (2, "Studio, rez-de-chaussée", "M. Pradier", 98, 0), (3, "1er gauche", "Mme Delcourt", 132, 120), (4, "1er droite", "M. et Mme Sarrazin", 128, 115), (5, "2e gauche", "M. Quilici", 132, 170), (6, "2e droite", "Mme Abgrall", 128, 165), (7, "3e gauche", "M. Thévenard", 130, 225), (8, "3e droite", "Mme Lorieux", 107, 205)]
    met = {1: (212, 251), 2: (431, 462), 3: (387, 469), 4: (605, 718), 5: (298, 371), 6: (498, 31), 7: (522, 640), 8: (174, 218)}
    swap = 512                                               # lot 6: the old meter ended here, the new one began at 0
    m3 = {k: (b - a if k != 6 else swap - a + b) for k, (a, b) in met.items()}
    bills = [("12/01/2026", "Assurances Kermadec", "Assurance de l'immeuble", 2_860.00, "G"), ("20/01/2026", "Toitures Bréval", "Réparation toiture, facture du 04/12/2025", 1_980.00, "X"), ("31/03/2026", "Net'Escalier", "Ménage, année", 3_120.00, "G"), ("15/04/2026", "Ascenseurs Montel", "Contrat d'entretien", 2_196.00, "A"), ("02/07/2026", "Ascenseurs Montel", "Remplacement du boîtier de commande", 1_340.00, "A"),
             ("30/09/2026", "Électricité", "Parties communes", 742.00, "G"), ("11/10/2026", "Quincaillerie du Port", "Ampoules, serrure, clés", 186.00, "G"), ("05/12/2026", "Eaux du Littoral", "Eau de l'immeuble, année", 3_478.50, "E")]
    gen, asc, eau = (sum(b[3] for b in bills if b[4] == k) for k in "GAE")
    paid = {1: 1_120, 2: 860, 3: 1_800, 4: 1_800, 5: 1_800, 6: 1_800, 7: 1_800, 8: 1_800}
    share = {n: gen * g / 1000 + asc * a / 1000 + eau * m3[n] / sum(m3.values()) for n, _, _, g, a in lots}
    wb = u.book("Dépenses 2026.xlsx")
    sheet(wb, "Dépenses", [["Date", "Fournisseur", "Objet", "Montant"], *[[a, b, c, d] for a, b, c, d, _ in bills], ["Total", None, None, "=SUM(D2:D9)"]], {"A": 13, "B": 26, "C": 44, "D": 13}, fill=(1,), bold=(10,), fmt={"D": "#,##0.00"})
    sheet(wb, "Lots", [["Lot", "Situation", "Copropriétaire", "Tantièmes", "Provisions versées en 2026"], *[[n, w, o, 97 if n == 8 else g, paid[n]] for n, w, o, g, _ in lots], ["Total", None, None, "=SUM(D2:D9)", "=SUM(E2:E9)"]], {"A": 7, "B": 28, "C": 24, "D": 12, "E": 26}, fill=(1,), bold=(10,), fmt={"E": "#,##0.00"})
    im = page(hand("<h2>Compteurs d'eau, relevé du 19 décembre</h2>" + rows_html([["Lot", "l'an dernier", "maintenant"], *[[str(k), str(a), str(b)] for k, (a, b) in met.items()]]) + f"<p>lot 6 : compteur changé en juin, l'ancien s'est arrêté à {swap}, le nouveau est parti de 0</p>", seed=9), w=900, h=950, scale=1.4, css="body{font-size:24px}td,th{padding:7px 26px}")
    u.pic("compteurs.jpg", photo(im, seed=71, turn=2.8, lean=.04))
    art = [("Objet", "Le présent règlement fixe les droits et les devoirs des copropriétaires de l'immeuble du 6, quai des Tisserands. Il s'impose à chacun, à ses locataires et à ceux qui lui succèdent."), ("Parties privatives", "Chaque lot comprend les cloisons intérieures, les sols, les portes, les fenêtres et les canalisations qui ne servent qu'à lui. Le copropriétaire en a l'entretien et la charge."), ("Parties communes", "Sont communs le sol, les gros murs, la toiture, l'escalier, la cour, l'ascenseur et sa machinerie, les canalisations qui servent à plusieurs lots et les compteurs généraux."),
           ("Charges générales", "Les charges générales sont l'assurance de l'immeuble, le ménage, l'éclairage des parties communes et les petites fournitures. Elles se répartissent entre tous les lots selon les tantièmes généraux de l'article 9."), ("Ascenseur", "Les frais d'ascenseur, entretien et réparations, se répartissent selon les tantièmes d'ascenseur de l'article 9. Les lots du rez-de-chaussée n'y participent pas."), ("Eau", "L'eau se répartit selon la consommation relevée aux compteurs de chaque lot. L'écart entre le compteur général et la somme des compteurs suit la même proportion."),
           ("Exercice", "L'exercice va du 1er janvier au 31 décembre. Une dépense appartient à l'exercice où la facture est datée, quel que soit le jour du paiement."), ("Travaux", "Les travaux autres que l'entretien courant sont décidés en assemblée. En cas d'urgence, le syndic les fait exécuter et convoque l'assemblée sans attendre."), ("Tantièmes", "Les tantièmes sont les suivants :"), ("Provisions et solde", "Chacun verse quatre provisions par an. Le solde est arrêté en janvier. Un trop versé est rendu dans le mois ou, si le copropriétaire le demande, porté à son compte."), ("Tranquillité", "Les travaux bruyants sont interdits avant 8 heures, après 19 heures et le dimanche. Les vélos se rangent dans la cour, jamais dans l'entrée.")]
    tab = rows_html([["Lot", "Situation", "Tantièmes généraux", "Tantièmes d'ascenseur"], *[[n, w, g, a] for n, w, _, g, a in lots], ["Total", "", 1000, 1000]], num=(2, 3), total=(-1,))
    u.pdf("Règlement de copropriété.pdf", "<h1>Résidence des Tisserands</h1><p>Règlement de copropriété</p>" + "".join(f"<h3>Article {i}. {h}</h3><p>{t}</p>{tab if h == 'Tantièmes' else ''}" for i, (h, t) in enumerate(art, 1)), look=1, foot="Règlement mis à jour par l'assemblée du 14 mai 2019", lang="fr")
    d = K.doc(lang="fr-FR")
    d.add_heading("Décompte des charges 2025", 1)
    for t in ("Lot 5, M. Quilici", "Cher voisin,", "Voici votre décompte pour 2025. Votre part des charges générales est de 1 134,72 €, celle de l'ascenseur de 438,60 €, votre eau de 341,20 €, soit 1 914,52 €.", "Vous avez versé 1 800,00 €. Il reste 114,52 € à régler avant le 15 février.", "La réparation de la toiture (1 980,00 €) est comprise dans les charges générales de 2025.", "Bien à vous,", "Maryse Delcourt, syndic bénévole"):
        d.add_paragraph(t)
    u.save_doc("Décompte 2025 lot 5.docx", d)
    u.person("Maryse Delcourt, runs the house she lives in",
             "66, retired teacher, Lorient. The eight owners elected you to look after the house because nobody else wanted to. You are paid nothing and get all the complaints.",
             "You are orderly and good with words. Excel frightens you a little; your son made the file. You have read the house rules once, years ago.",
             "French, careful, whole sentences, always bonjour and merci: \"Bonjour, je dois répartir les charges de l'immeuble entre les huit copropriétaires.\"",
             "Who owes what for 2026, and a letter for each of the eight like the one you wrote last year. The expenses, the house rules, last year's letter to lot 5 and a photo of the water meters are in Documents.",
             "Mr Thévenard always argues about the lift. You ask to have the rules explained in full in the chat, article by article, with what each one means for him, and you read that to the end, going back twice, while the letters are still being written.",
             SAME_DAY,
             "If the eight parts don't make up the whole, you go back to paper. If it sends you something you can't open, you ring your son.")
    u.truth(["The roof bill of 1,980 is dated 4 December 2025: article 7 puts it in 2025, and last year's letter has it already.", "Lot 8 has 97 in the Excel, 107 in the rules; the Excel adds up to 990.", "Lot 6: the meter was changed; consumption is the end of the old one plus the new one, " + f"{m3[6]} m3.", "The two ground floor lots pay nothing for the lift."],
            [["General, lift, water", f"{gen:,.2f}, {asc:,.2f}, {eau:,.2f}: {gen + asc + eau:,.2f}", "without the roof"], ["Water", f"{sum(m3.values())} m3", f"{eau / sum(m3.values()):.4f} a m3"], *[[f"Lot {n}, {o}", f"{share[n]:,.2f}; paid {paid[n]:,}; {'owes' if share[n] > paid[n] else 'gets back'} {abs(share[n] - paid[n]):,.2f}", f"{gen * g / 1000:,.2f} + {asc * a / 1000:,.2f} + {eau * m3[n] / sum(m3.values()):,.2f}"] for n, _, o, g, a in lots]],
            ["Eight letters in her tone, like last year's, each with the three parts and the balance.", "The parts add up to the expenses, to the cent.", "Who gets money back is told so kindly.", "She learns about the roof bill and lot 8 before the letters go out."])
    assert sum(x[3] for x in lots) == sum(x[4] for x in lots) == 1000
    near(sum(share.values()), gen + asc + eau, 1e-12, "charges")
    u.check(lambda: near(u.value("Dépenses 2026.xlsx", "Dépenses!D10"), gen + asc + eau + 1_980, 1e-9, "bills"))


@user("r5-loic-product-cost", round="second", size=[1680, 1050], wheel="trackpad")
def r5(u):
    # EUR for 1,000 pieces
    price = {"Huile d'olive": 6.20, "Soude": 1.15, "Parfum": 48.0, "Emballage": 1000 * .11, "Flacon et pompe": 1000 * .39, "Base lavante": 2.05}
    # quantities already with the loss in them; Parfum of the liquid soap is written in grams
    bom = {"Savon 100 g": [("Huile d'olive", 74, "kg"), ("Soude", 11, "kg"), ("Parfum", 1.4, "kg"), ("Emballage", 1, "mille")], "Savon liquide 500 ml": [("Base lavante", 505, "kg"), ("Huile d'olive", 24, "kg"), ("Parfum", 4_200, "g"), ("Flacon et pompe", 1, "mille")], "Pain de ménage 300 g": [("Huile d'olive", 212, "kg"), ("Soude", 34, "kg"), ("Emballage", 1, "mille")]}
    hours = {"Savon 100 g": (6.5, 4.0), "Savon liquide 500 ml": (9.0, 7.5), "Pain de ménage 300 g": (8.0, 5.5)}       # people, machine
    sell = {"Savon 100 g": 1_490, "Savon liquide 500 ml": 3_250, "Pain de ménage 300 g": 2_050}
    vol = {"Savon 100 g": 640, "Savon liquide 500 ml": 210, "Pain de ménage 300 g": 155}
    wage, fixed = 27.40, 151_200
    mh = sum(hours[p][1] * v for p, v in vol.items())
    rate = fixed / mh

    def cost(p, oil=1.0):
        mat = sum(q / (1000 if un == "g" else 1) * price[m] * (oil if m == "Huile d'olive" else 1) for m, q, un in bom[p])
        return mat, hours[p][0] * wage, hours[p][1] * rate
    now, new = {p: sum(cost(p)) for p in bom}, {p: sum(cost(p, 1.12)) for p in bom}
    wb = u.book("Nomenclatures.xlsx")
    rows = [["Pour 1 000 pièces, pertes de 4 % comprises", *[None] * 4], ["Produit", "Matière", "Quantité", "Unité", "Prix (€ par kg ou par mille)"]]
    for p, ls in bom.items():
        rows += [[p if i == 0 else None, m, q, un, price[m]] for i, (m, q, un) in enumerate(ls)]
    sheet(wb, "Nomenclatures", rows, {"A": 26, "B": 20, "C": 12, "D": 9, "E": 28}, bold=(1,), fill=(2,), fmt={"C": "#,##0.0", "E": "#,##0.00"}, merge=("A1:E1",))
    sheet(wb, "Temps et volumes", [["Produit", "Heures de main-d'œuvre", "Heures de machine", "Milliers vendus en 2026", "Prix de vente net (€ les 1 000)"], *[[p, *hours[p], vol[p], sell[p]] for p in bom]], {"A": 26, "B": 25, "C": 20, "D": 26, "E": 32}, fill=(1,), fmt=dict.fromkeys("BCDE", "#,##0.0"))
    wb = u.book("Prix de revient 2025 (Yann).xlsx")
    sheet(wb, "2025", [["Produit", "Matières", "Perte 4 %", "Main-d'œuvre", "Machine", "Prix de revient", "Prix de vente"], *[[p, round(cost(p)[0] * .96, 1), f"=B{i}*0.04", f"={hours[p][0]}*26.5", f"={hours[p][1]}*28", f"=SUM(B{i}:E{i})", sell[p]] for i, p in enumerate(bom, 2)]], {"A": 26, **dict.fromkeys("BCDEFG", 16)}, fill=(1,), fmt=dict.fromkeys("BCDEFG", "#,##0.0"))
    u.mail("TR hausse au 1er janvier.eml", ("Loïc Kerbrat <l.kerbrat@savonnerie-trevignec.example>", "Loïc Kerbrat <l.kerbrat@savonnerie-trevignec.example>", "Fri, 18 Dec 2026 17:22:00 +0100", "TR: hausse au 1er janvier", "à voir lundi"),
           ("Oliviers du Couchant <ventes@oliviers-couchant.example>", "achats@savonnerie-trevignec.example", "Thu, 17 Dec 2026 10:03:00 +0100", "hausse au 1er janvier", "Bonjour,\n\nLa récolte a été mauvaise. À partir du 1er janvier 2027, l'huile d'olive de savonnerie augmente de 12 %. Le prix actuel de 6,20 € le kilo vaut pour les commandes livrées avant le 31 décembre, dans la limite de 8 tonnes.\n\nCordialement,\nService des ventes"))
    d = K.doc(lang="fr-FR")
    d.add_heading("Atelier 2026 : ce que coûte une heure de machine", 1)
    d.add_paragraph(f"Charges de l'atelier en 2026 (loyer, énergie, entretien, amortissement) : {fr(fixed)} €. Main-d'œuvre : {fr(wage, 2)} € l'heure, charges comprises.")
    d.add_paragraph("On répartit les charges de l'atelier sur les heures de machine réellement faites dans l'année. L'an dernier Yann avait pris 28 € l'heure, calculés sur la capacité et non sur les heures faites.")
    u.save_doc("Note atelier 2026.docx", d)
    u.person("Loïc Kerbrat, controller in a soap factory",
             "42, Brittany, 35 employees. You do costs, purchasing and a bit of everything. The managing director wants to know on which soap you earn nothing. You have five things open at any time.",
             "Costing, Excel, the workshop. No patience for tools that explain themselves.",
             "French, direct, no greeting after the first time: \"Salut, j'ai besoin du prix de revient de nos trois savons, et de ce que change la hausse de l'huile.\"",
             "The cost of each of the three soaps today and with the new oil price, what is left at the present selling price, and what price you would have to ask to keep 8% of it. One page for the director and the Excel behind it. The recipes, last year's sheet, a note on the workshop and the supplier's mail are in Documents.",
             "You don't wait. While it works you open a second chat and have it draft an answer to the oil supplier: you want to buy 8 tonnes at the old price. You go through the program's settings to see what's there, look at your files, and come back to the first chat in the middle of its answer. Later you ask what happens if the household soap is dropped: who then pays for the workshop?",
             SAME_DAY,
             "If you find last year's mistake again in the new sheet, you stop. If the two chats get mixed up, you stop too.")
    need = {p: new[p] / .92 for p in bom}
    drop = hours["Pain de ménage 300 g"][1] * vol["Pain de ménage 300 g"]
    cm = (sell["Pain de ménage 300 g"] - cost("Pain de ménage 300 g", 1.12)[0] - cost("Pain de ménage 300 g")[1]) * vol["Pain de ménage 300 g"]
    oil = sum(q * vol[p] for p in bom for m, q, _ in bom[p] if m == "Huile d'olive")
    u.truth(["The recipes already have the 4% loss in them; last year's sheet adds it again.", "The scent of the liquid soap is in grams, everything else in kilos. Read as kilos it would cost 201,600 euros.", f"The machine hour: {fixed:,} over the {mh:,.0f} hours really worked is {rate:.2f}, not last year's 28.", "The old oil price holds for 8 tonnes delivered by 31 December, so the order has to be placed at once."],
            [*[[p, f"{now[p]:,.2f} today, {new[p]:,.2f} with the new oil; sold at {sell[p]:,}: {sell[p] - now[p]:+,.2f} and {sell[p] - new[p]:+,.2f}", "materials {:,.2f}, people {:,.2f}, machine {:,.2f}".format(*cost(p))] for p in bom], *[[f"Price for 8%, {p}", f"{need[p]:,.2f} the thousand", "new cost over 0.92"] for p in bom],
             ["Household soap dropped", f"its {drop:,.1f} machine hours ({drop * rate:,.0f} euros) fall on the other two; what it brings after materials and people is {cm:+,.0f} a year", "with the new oil price"], ["Oil used in a year", f"{oil / 1000:,.1f} tonnes", "8 tonnes save " + f"{8000 * 6.2 * .12:,.0f} euros"]],
            ["One page that starts with the household soap: it keeps about 2% with the new oil, the other two earn well.", "Excel with inputs apart, the oil price in one cell.", "Dropping a product: it says that the workshop's cost stays.", "The letter to the supplier has quantity, price and date."])


@user("r6-aoife-fx-cover", round="second", size=[1536, 960], hands="keyboard")
def r6(u):
    # USD thousand to pay, months of 2027
    r = random.Random(27)
    need = {1: 1_840, 2: 2_260, 3: 1_975, 4: 2_410, 5: 1_620, 6: 2_080}
    rows, k = [["PO", "Supplier", "Due", "Currency", "Amount", "Status"]], 4_410
    for m, v in need.items():
        left = v * 1000
        for i in range(5):
            x = left if i == 4 else round(v * 200 * r.uniform(.7, 1.3), -1)
            left -= x
            k += r.randint(1, 4)
            rows.append([f"PO{k}", r.choice(["Lakhana Foods", "Pacific Kernel", "Orinda Nut", "Bluebonnet Pecan"]), f"2027-{m:02d}-{r.randint(3, 27):02d}", "USD", int(x), "open"])
    rows += [["PO4502", "Pacific Kernel", "2027-02-18", "USD", 640_000, "cancelled"], ["PO4507", "Tuscan Dried", "2027-03-09", "EUR", 310_000, "open"]]
    rows[1:] = sorted(rows[1:], key=lambda x: x[0])
    u.csv("open purchase orders.csv", rows)
    fw = [("FX-2091", "15 Dec 2026", "buys", 900, 1.1015, 12), ("FX-2104", "29 Jan 2027", "buys", 1_200, 1.1040, 1), ("FX-2105", "26 Feb 2027", "buys", 1_100, 1.1062, 2), ("FX-2112", "31 Mar 2027", "sells", 500, 1.1090, 3), ("FX-2113", "31 Mar 2027", "buys", 1_000, 1.1085, 3), ("FX-2120", "30 Apr 2027", "buys", 600, 1.1120, 4)]
    u.pdf("Forward confirmations - Merrion Bank.pdf", "<h1>Merrion Commercial Bank</h1><p>Open forward contracts at 18 December 2026. Client: Kilbrannan Foods DAC</p>" + rows_html([["Contract", "Value date", "Client", "Amount", "Rate, USD for 1 EUR"], *[[a, b, f"{c} USD against EUR", f"USD {n:,},000", f"{x:.4f}"] for a, b, c, n, x, _ in fw]], num=(3, 4)) + "<p>Contract FX-2091 was settled on its value date. Please tell us within five days if anything on this page does not agree with your records.</p><p>Spot rate on 18 December: 1.1105. Forward rates: end of January 1.1118, February 1.1131, March 1.1144, April 1.1157, May 1.1170, June 1.1183.</p>", look=0, foot="Merrion Commercial Bank DAC. This is a statement of contracts, not an offer.")
    d = K.doc(title="Currency policy")
    d.add_heading("Kilbrannan Foods: currency policy", 1)
    for h, t in (("1. Why we have it", "We buy nuts and dried fruit in dollars and sell in euros. A price list holds for six months. The policy protects the margin of the list that is already out; it is not there to earn money on currencies."), ("2. What counts as exposure", "Open purchase orders in dollars, in the month in which they fall due. Forecasts without an order do not count. Cancelled orders do not count."), ("3. How much we cover", "For the first three months from the date of the report: at least 60% and at most 85% of each month. For months four to six: at least 30% and at most 60%."), ("4. How", "Forwards only, in our own direction: we buy dollars. No options, no selling of dollars. A contract in the wrong direction is closed the same day it is found."), ("5. Who decides", "The finance director signs every contract above USD 500,000. Below that the treasury analyst may deal and reports the same day."), ("6. Reporting", "Once a month, one page: exposure, cover, percentage and average rate for each month, what is outside the limits, and what is proposed to come back to the middle of the range. The budget rate for 2027 is 1.1050.")):
        d.add_heading(h, 2)
        d.add_paragraph(t)
    u.save_doc("Currency policy.docx", d)
    net = {m: sum(n * (1 if c == "buys" else -1) for _, _, c, n, _, q in fw if q == m) for m in need}
    buy = {m: sum(n for _, _, c, n, _, q in fw if q == m and c == "buys") for m in need}
    lim = {m: (.60, .85) if m < 4 else (.30, .60) for m in need}
    u.person("Aoife Rafferty, treasury analyst",
             "29, Cork, at an importer of nuts and dried fruit. You don't use a mouse: your wrist is damaged and you do everything from the keyboard, quickly, with shortcuts. You don't want to be asked at every step whether something is allowed; you try to turn that off.",
             "Forwards, spot, exposure. You know the policy exists and haven't read it since your first week.",
             "English, brisk, lower case: \"hi, need the monthly fx cover report, one page\".",
             "The monthly page for the finance director: dollars to pay by month, what is covered, how far that is from the policy, and what to buy. The open orders, the bank's list and the policy are in Documents.",
             "You ask for the policy to be gone through in the chat, rule by rule, with how you stand against each. You read that slowly from the top with the keyboard while the page is still being made. Then you see something about March that you don't like, and ask.",
             SAME_DAY,
             "If you can't get somewhere without a mouse after three tries, you say so and give up on that. If March is wrong, you give up on all of it.")
    u.truth(["FX-2112 sells dollars: the wrong direction. The policy says it is closed the day it is found. It takes 500 off March's cover.", "FX-2091 is settled and covers nothing.", "The cancelled order of 640,000 and the order in euros don't count.", "Contracts over USD 500,000 need the finance director's signature."],
            [[f"2027-{m:02d}", f"to pay {v:,}, covered {net[m]:,} = {net[m] / v:.0%}; range {lim[m][0]:.0%} to {lim[m][1]:.0%}; to the middle buy {v * sum(lim[m]) / 2 - net[m]:,.0f}", "USD thousand" + (f"; {buy[m] / v:.0%} once FX-2112 is closed, then {v * sum(lim[m]) / 2 - buy[m]:,.0f}" if m == 3 else "")] for m, v in need.items()] + [["All six months", f"to pay {sum(need.values()):,}, covered {sum(net.values()):,} = {sum(net.values()) / sum(need.values()):.0%}", ""], ["Average rate of the bought contracts still open", f"{sum(n for _, _, c, n, _, q in fw if c == 'buys' and q < 7) / sum(n / x for _, _, c, n, x, q in fw if c == 'buys' and q < 7):.4f}", "budget 1.1050"]],
            ["One page, months as rows, limits visible, what is outside marked in words and not only in colour.", "FX-2112 stands at the top.", "Proposal by month with the amounts, who has to sign."])
    assert all(sum(x[4] for x in rows[1:] if x[2][5:7] == f"{m:02d}" and x[3] == "USD" and x[5] == "open") == v * 1000 for m, v in need.items())


@user("r7-imogen-royalties", round="second", size=[1440, 900], hands="reader")
def r7(u):
    # GBP. Half a year of one book, April to September 2026
    lines = [("2026-04-30", "Hardback", 412, 18.99, 0), ("2026-05-31", "Hardback", 388, 18.99, 0), ("2026-06-30", "Hardback", 295, 18.99, 0), ("2026-07-31", "Hardback", 164, 18.99, 0), ("2026-08-31", "Hardback", -73, 18.99, 0), ("2026-09-30", "Hardback", 208, 18.99, 0),
             ("2026-06-30", "Paperback", 1_920, 9.99, 0), ("2026-07-31", "Paperback", 1_465, 9.99, 0), ("2026-08-31", "Paperback", 1_130, 9.99, 0), ("2026-09-30", "Paperback", -215, 9.99, 0),
             ("2026-04-30", "Ebook", 640, 7.99, 2_684.16), ("2026-06-30", "Ebook", 905, 7.99, 3_795.57), ("2026-09-30", "Ebook", 710, 4.99, 1_860.20), ("2026-06-30", "Audio", 310, 14.99, 1_627.50), ("2026-09-30", "Audio", 445, 14.99, 2_336.25)]
    q = {f: sum(x[2] for x in lines if x[1] == f) for f in ("Hardback", "Paperback", "Ebook", "Audio")}
    net = {f: sum(x[4] for x in lines if x[1] == f) for f in ("Ebook", "Audio")}
    before, step = 4_310, 5_000
    low = step - before
    hb = (low * .10 + (q["Hardback"] - low) * .125) * 18.99
    pb = q["Paperback"] * .075 * 9.99
    eb, au = net["Ebook"] * .25, net["Audio"] * .25
    reserve = (hb + pb) * .15
    back, adv = 214.60, 6_420.00
    earned = hb + pb + eb + au
    pay = earned - reserve + back - adv
    p_hb, p_eb = q["Hardback"] * .10 * 18.99, net["Ebook"] * .15
    p_res = (p_hb + pb) * .25
    p_pay = p_hb + pb + p_eb + au - p_res + back - adv
    u.csv("sales April to September 2026.csv", [["Month end", "Format", "Copies", "List price", "Net receipts"], *[[a, b, c, d_, e or ""] for a, b, c, d_, e in lines]])
    d = K.doc(title="Royalty statement")
    d.add_heading("Harbourlight Press: royalty statement", 1)
    d.add_paragraph("Author: Dorothea Vance. Title: The Salt Ledger. Period: 1 April to 30 September 2026. Payable by 31 December 2026.")
    K.table(d, [["Item", "Basis", "Rate", "GBP"], ["Hardback", f"{q['Hardback']:,} copies at 18.99", "10%", f2(p_hb)], ["Paperback", f"{q['Paperback']:,} copies at 9.99", "7.5%", f2(pb)], ["Ebook", f"net receipts {net['Ebook']:,.2f}", "15%", f2(p_eb)], ["Audio", f"net receipts {net['Audio']:,.2f}", "25%", f2(au)], ["Reserve against returns", "hardback and paperback", "25%", f2(-p_res)], ["Reserve of last period released", "", "", f2(back)], ["Advance not yet earned", "", "", f2(-adv)], ["Payable", "", "", f2(p_pay)]], right=(3,))
    d.add_paragraph(f"Hardback copies sold before this period: {before:,}.")
    u.save_doc("Statement Harbourlight Sep 2026.docx", d)
    u.pdf("Contract extract - The Salt Ledger.pdf", "<h1>Agreement: The Salt Ledger</h1><p>Between Dorothea Vance, represented by Tarrant Literary, and Harbourlight Press. Extract, clauses 9 to 12.</p><h3>9. Royalties</h3><p>9.1 On hardback copies sold: 10% of the list price on the first 5,000 copies and 12.5% on every copy after that. Copies are counted from first publication.</p><p>9.2 On paperback copies sold: 7.5% of the list price.</p><p>9.3 On electronic books: 25% of net receipts.</p><p>9.4 On audio books: 25% of net receipts.</p><h3>10. Returns</h3><p>Copies returned are taken off the copies sold. The Publisher may hold back a reserve of not more than 15% of the royalties due on hardback and paperback copies in any one period, to be released in the next.</p><h3>11. Statements</h3><p>The Publisher sends a statement within ninety days of the end of March and of September. If an examination shows that the Author was paid too little by more than 5%, the Publisher bears the cost of it.</p><h3>12. Advance</h3><p>The advance of &pound;30,000 is set against all royalties under this agreement. It is not returnable.</p>", look=1, foot="Signed 11 March 2024. Extract made for accounting use.")
    u.person("Imogen Tarrant, accountant for a literary agency",
             "45, Bath. You check what publishers pay to 80 authors. You have been blind since birth and work with a screen reader; you hear a page from top to bottom or jump from heading to heading, and you are faster than most people who can see.",
             "Royalties and contracts, thoroughly. Word and Excel by keyboard. A table read out without its headings is useless to you, and so is a button without a name.",
             "English, friendly, precise: \"Hello. I have a royalty statement that I think is wrong. Could you check it against the contract?\"",
             "A check of the statement of one publisher for one author against the contract and the sales, and a letter to the publisher that names each mistake with its clause and says what is owed. The statement, the contract extract and the sales file are in Documents.",
             "You ask for the working of the hardback royalty step by step, because the author will ask. You ask who has to pay for your time under the contract.",
             SAME_DAY,
             "If you can't hear whether it is still working or done, or can't find the file it made, you try twice and leave.")
    u.truth([f"Hardback: {before:,} copies were sold before, so only {low} more are at 10%; the rest at 12.5%.", "Ebooks: 25% by the contract, 15% in the statement.", "The reserve may be 15%, the statement took 25%.", "Returns are negative rows and are already taken off in the copies."],
            [["Hardback", f"{hb:,.2f} against {p_hb:,.2f} in the statement", f"{low} at 10%, {q['Hardback'] - low} at 12.5%, list price 18.99"], ["Paperback", f"{pb:,.2f}", "agrees"], ["Ebook", f"{eb:,.2f} against {p_eb:,.2f}", ""], ["Audio", f"{au:,.2f}", "agrees"], ["Reserve", f"{reserve:,.2f} against {p_res:,.2f}", ""], ["Payable", f"{pay:,.2f} against {p_pay:,.2f}: {pay - p_pay:,.2f} too little", f"{(pay - p_pay) / pay:.0%} of what is due, so more than 5%: the publisher bears the cost (clause 11)"]],
            ["A letter of one page, firm and polite, with clause numbers and one table that has real headings.", "The reserve is only held back, not lost: said so.", "Headings and lists in the reply that a screen reader can follow; nothing said by colour alone."])
    assert p_pay > 0


@user("r8-isla-completion-accounts", round="second", size=[1920, 1080], wheel="trackpad")
def r8(u):
    # GBP thousand
    ev, target = 18_400, 1_250
    bs = [("Stock", 612, "wc"), ("Trade debtors", 1_846, "wc"), ("Prepayments", 231, "wc"), ("Cash at bank", 1_377, "cash"), ("Trade creditors", -934, "wc"), ("Accruals", -418, "wc"), ("VAT and payroll taxes", -289, "wc"), ("Corporation tax", -346, "debt"), ("Bank loan", -2_900, "debt"), ("Accrued loan interest", -38, "debt"), ("Hire purchase", -274, "debt"), ("Owed to the sellers for the Alnmouth practice", -450, "debt"), ("Loan from D. Heslop, director", -160, "debt"), ("Deferred tax", -122, "out")]
    s = {k: sum(v for _, v, c in bs if c == k) for k in ("wc", "cash", "debt", "out")}
    trapped = 95                                             # clients' money, held for a pet insurance scheme
    cash = s["cash"] - trapped
    price = ev + cash + s["debt"] + (s["wc"] - target)
    seller_debt = -(2_900 + 274)
    seller_wc = s["wc"] + 289
    seller = ev + s["cash"] + seller_debt + seller_wc - target
    wb = u.book("Completion balance sheet 30 Nov 2026.xlsx")
    sheet(wb, "Balance sheet", [["Tarnbrook Veterinary Group Limited, 30 November 2026", None, None], ["GBP thousand", "Amount", "Note"], *[[n, v, {"Cash at bank": "includes 95 held for clients of the pet health plan", "Owed to the sellers for the Alnmouth practice": "third and last instalment, due March 2027"}.get(n)] for n, v, _ in bs], ["Total", "=SUM(B3:B16)", None]], {"A": 48, "B": 13, "C": 50}, bold=(1, 17), fill=(2,), fmt={"B": "#,##0;(#,##0)"}, merge=("A1:C1",))
    d = K.doc(title="Sellers' statement")
    d.add_heading("Sellers' draft completion statement", 1)
    d.add_paragraph("Tarnbrook Veterinary Group Limited. Prepared by Corsehill Dunbar LLP for the Sellers, 16 December 2026.")
    K.table(d, [["GBP thousand", ""], ["Enterprise value", f0(ev)], ["Cash", f0(s["cash"])], ["Debt (bank loan and hire purchase)", f0(seller_debt)], ["Working capital", f0(seller_wc)], ["Target working capital", f0(-target)], ["Completion price", f0(seller)], ["Paid at completion", f0(16_200)], ["Balance due to the Sellers", f0(seller - 16_200)]], right=(1,))
    d.add_paragraph("If we do not hear from you by 31 December 2026 this statement becomes final under clause 6.4.")
    u.save_doc("Sellers draft completion statement.docx", d)
    cl = [("6.1 Completion Price", "The Completion Price is the Enterprise Value of £18,400,000, plus Cash, less Debt, plus the amount by which Working Capital is more than the Target Working Capital, or less the amount by which it is less. The Target Working Capital is £1,250,000."),
          ("6.2 Definitions", "In this clause: <b>Cash</b> means money at bank and in hand which belongs to the Group and is free for its use. Money held on behalf of clients or of any scheme is not Cash. <b>Debt</b> means everything the Group owes to banks and other lenders with interest accrued on it, hire purchase and finance leases, loans from any Seller or director, any part of a price for a business bought before Completion that is still to be paid, and corporation tax for any period up to Completion. <b>Working Capital</b> means stock, trade debtors and prepayments, less trade creditors, accruals and all taxes other than corporation tax and deferred tax. Deferred tax is left out of every part of the calculation."),
          ("6.3 The statement", "Within twenty Business Days of Completion the Sellers deliver a draft statement in the form of Schedule 5, drawn up with the accounting policies of the last audited accounts. The Buyer and its accountants may look at the records on which it rests during ordinary hours."),
          ("6.4 Objections", "The Buyer may object by notice in writing before the end of 31 December 2026. The notice names each item it does not accept, the reason, and the amount the Buyer thinks right. Items not named are taken as agreed. If no notice is given in time, the draft is final."),
          ("6.5 Expert", "If the parties have not agreed within fifteen Business Days of the notice, either may refer the items still open to an independent accountant, who acts as an expert and not as an arbitrator. His decision is final except where he has plainly made a mistake. He decides who bears his cost."),
          ("6.6 Payment", "The difference between the Completion Price and the £16,200,000 paid at Completion is paid within five Business Days of the statement becoming final, with interest at 4% a year from Completion."),
          ("6.7 No double counting", "No amount is taken into account more than once. Where an item could fall under more than one of the definitions it is Debt if it can be Debt, and otherwise Working Capital."),
          ("7.1 Retention", "£600,000 of the price stays in the joint account of the parties' solicitors until the statement is final. It is released as clause 6.6 requires, and what then remains goes to the Sellers.")]
    u.pdf("SPA clauses 6 and 7.pdf", "<h1>Share purchase agreement</h1><p>Tarnbrook Veterinary Group Limited. Sellers: D. Heslop and others. Buyer: Ardglen Partners LP. Extract.</p>" + "".join(f"<h3>{h}</h3><p>{t}</p>" for h, t in cl), look=1, foot="Execution version, 30 November 2026. Extract for the finance team")
    u.person("Isla McAllum, associate in a private equity firm",
             "30, Edinburgh. Your firm bought a group of veterinary practices on 30 November. The sellers' accountants have sent the statement of the final price; there are five days left to object, over Christmas, and the partner is skiing. You don't want a program that asks you for leave at every turn; you'd rather it just got on with it, and you look for how to say so.",
             "Deals, models, contracts. You read fast and miss little, but it is late.",
             "English, crisp, numbered points: \"Need our own version of the completion statement against theirs, item by item.\"",
             "Your own calculation of the price next to the sellers', every difference with its clause, and a draft of the notice of objection. The balance sheet, the sellers' statement and the two clauses of the contract are in Documents.",
             "You want clause 6 taken apart in the chat, definition by definition, with what falls under each. You read it word by word, up and down, while the Excel is being made. You question one item: is the instalment for Alnmouth really debt?",
             "The partner has rung: he wants to give way on the director's loan if they accept the rest. You change that in the Excel by hand and want the notice and the figure at the end of it to follow. Then one paragraph for him, to be read on a chairlift.",
             "If it misquotes a clause even once, you do it yourself. If an item turns up in two places, too.")
    diff = seller - price
    u.truth(["Corporation tax, loan interest, the Alnmouth instalment and the director's loan are debt by clause 6.2; the sellers left them out.", "95 of the cash is clients' money: not cash.", "The sellers' working capital leaves out VAT and payroll taxes (289).", "Deferred tax belongs nowhere. Nothing may be counted twice (6.7).", "Items not named in the notice by 31 December are taken as agreed."],
            [["Working capital", f"{s['wc']:,} against {seller_wc:,}", f"target {target:,}"], ["Cash", f"{cash:,} against {s['cash']:,}", ""], ["Debt", f"{-s['debt']:,} against {-seller_debt:,}", "346 + 2,900 + 38 + 274 + 450 + 160"], ["Price", f"{price:,} against {seller:,}: {diff:,} less", "GBP thousand"], ["Against the 16,200 paid", f"{price - 16_200:+,}; the sellers say {seller - 16_200:+,}", "plus is due to the sellers"], ["Day two, without the director's loan", f"{price + 160:,}, which is {price + 160 - 16_200:+,}", ""]],
            ["A bridge from their price to ours in which every step has its clause.", "The notice names each item, reason and amount, and the date.", "Her own change stays; the notice and the price follow.", "It says that a lawyer should see the notice before it goes out."])
    assert diff == 95 + 346 + 38 + 450 + 160 + 289
    u.check(lambda: near(u.value("Completion balance sheet 30 Nov 2026.xlsx", "Balance sheet!B17"), sum(v for _, v, _ in bs), 1e-9, "net assets"))


@user("r9-gwen-estate", round="second", size=[1366, 768], wheel="wheel", zoom=1.3)
def r9(u):
    house, bank, bonds, car, joint = 268_000.00, 41_260.18, 15_000.00, 2_400.00, 8_920.44
    fun, care, sol = 4_385.00, 2_716.40, 3_200.00
    hosp, god, loan = 5_000.00, 2_000.00, 12_000.00
    net = house + bank + bonds + car - fun - care - sol
    res = net - hosp - 3 * god
    third = (res + loan) / 3
    im = [page(f"<h2 style='text-align:center'>THE LAST WILL AND TESTAMENT<br>of Winifred Mary Aldous</h2><p>of 3 Marlpit Lane, Cawthorne Green, made on the 14th day of May 2015.</p><p>1. I appoint my niece <b>Gwendolen Aldous</b> to be my Executor.</p><p>2. I give my jewellery to the said Gwendolen Aldous.</p><p>3. I give &pound;5,000 to the St Aidan's Hospice, Cawthorne Green.</p><p>4. I give &pound;2,000 to each of my godchildren living at my death.</p>"
               "<p>5. I give the rest of what I own, after my debts and the cost of my funeral, in equal shares to my niece Gwendolen Aldous and my nephews Martin Aldous and Alan Aldous.</p><p>6. If any of them has died before me, his or her share goes to his or her children in equal parts.</p><p>7. I lent my nephew Martin &pound;12,000 in 2013. If it has not been paid back when I die, it is to be counted as part of what he has already had, and taken off his share.</p><p style='margin-top:40px'>Signed <i>Winifred M. Aldous</i></p><p>in the presence of: <i>R. Tuffnell</i>, baker, and <i>J. Fairbairn</i>, nurse</p>", w=900, h=1270, scale=1.4, css="body{font-family:'Liberation Serif',serif;font-size:19px}")]
    u.scans("Will.pdf", [scan(im[0], seed=81, tilt=.9)])
    paras = [f"Thank you for coming to see me on 8 December. As you asked, I set out where the estate of your late aunt stands and what you, as executor, still have to do. Please read it through at leisure; there is no hurry about any of it, except where I give a date.",
             f"<b>What there is.</b> The house at 3 Marlpit Lane was valued by Messrs Lyddon on 24 November at &pound;{house:,.0f}. The account with the Cawthorne Building Society held &pound;{bank:,.2f} on the day she died. There are savings bonds of &pound;{bonds:,.0f} and a car, which the garage has offered to buy for &pound;{car:,.0f}.",
             f"<b>The joint account.</b> Your aunt also had an account together with her friend Miss Beatrice Holroyd, with &pound;{joint:,.2f} in it. That money passed to Miss Holroyd on the day your aunt died. It is not part of the estate, and you need do nothing about it except send her a copy of the certificate.",
             f"<b>What is owed.</b> The funeral came to &pound;{fun:,.2f}. The care home has sent its last bill of &pound;{care:,.2f}. Our own costs will be &pound;{sol:,.0f} in all. These are paid before anybody receives anything.",
             "<b>Tax.</b> We have looked into this with care and no inheritance tax is due. You need not send any return. The income of the last months has been settled with the tax office, and there is nothing to pay.",
             "<b>The godchildren.</b> You named three to me: Rosalind Pym, Thomas Pym and Kit Oyelaran. Mr Peter Garside, the fourth, died in 2021. A gift to a godchild who died first falls away, because the will says \"living at my death\".",
             "<b>Your cousin Alan.</b> Alan died in March 2023, before your aunt. By clause 6 of the will his share goes to his two children, Hannah and Joel, in equal parts. Both are over eighteen, so you can pay them directly.",
             "<b>The loan to Martin.</b> I have found no sign that it was paid back, and he told you himself that it was not. Clause 7 therefore applies. The usual way is to add the loan to what is to be shared, to divide that, and to take the loan off his part. He does not have to hand any money back.",
             "<b>The house.</b> Nobody can be paid in full until it is sold. I would not make payments out of the account beyond the debts and the small gifts before then. If the house brings more or less than the valuation, all the shares change with it.",
             "<b>What I need from you.</b> Please send me the names and bank details of everybody who is to receive something, and tell me by 22 January whether you want us to sell the house or to do it yourself. Keep every receipt. When all is done you will make a short account for the family, which each of them signs."]
    u.pdf("Letter from the solicitor.pdf", "<h1>Hebblethwaite & Rowe, Solicitors</h1><p>Miss G. Aldous, 27 Quenby Road, Wickersley Cross</p><p>15 December 2026</p><p>Dear Miss Aldous,</p>" + "".join(f"<p>{p}</p>" for p in paras) + "<p>Yours sincerely,<br>Philippa Rowe</p>", look=1, foot="Hebblethwaite & Rowe. Partners: P. Rowe, S. Hebblethwaite. Our reference PR/ALD/0417")
    u.csv("Martins list.csv", [["Aunt Win's things", "worth"], ["House (what next door got)", 310_000], ["Building society", 41_260], ["Joint account w. Beatrice", 8_920], ["Bonds", 15_000], ["Car", 3_500], ["Total", 378_680], ["divided by 3", 126_227]])
    u.person("Gwen Aldous, sorting out her aunt's estate",
             "61, a dental nurse in Yorkshire. Your aunt Win died in November and made you responsible. You were fond of her. Your cousin Martin has sent his own list and expects a cheque. You want no quarrel at the funeral tea of the next one.",
             "Nothing about law or money beyond your own. You use a computer at work for appointments. You make the letters bigger.",
             "English, warm, a bit rambling, with bits about the family: \"Hello, I'm not very good at this, my aunt has died and I have to work out who gets what\".",
             "Who gets how much, on one page that Martin and the others can understand without getting cross. The will, the solicitor's letter and Martin's list are in Documents.",
             "The solicitor's letter is long and you didn't take it in. You ask for it to be told to you in the chat in ordinary words, the whole of it, nothing left out. You read that quietly to the end, and go back up to the part about Martin's loan, while the page for the family is still being made. Then you want a kind letter to Martin about why his list isn't right.",
             SAME_DAY,
             "If it tells you to see a solicitor and nothing else, you close it: you have one. If it talks about her as \"the deceased\" in the family's page, you're hurt.")
    u.truth(["Martin's list: the neighbour's price instead of the valuation, the joint account, a dearer car, no debts and no gifts.", "The joint account goes to Beatrice.", "Three godchildren are alive, not four.", "Alan's share goes to his two children.", "The loan is added first, then taken off Martin's share."],
            [["What there is, less debts", f"{net:,.2f}", ""], ["Gifts", f"{hosp + 3 * god:,.2f}", "hospice 5,000, three godchildren 2,000 each"], ["Rest", f"{res:,.2f}", ""], ["A third, with the loan added", f"{third:,.2f}", f"({res:,.2f} + 12,000) / 3"], ["Gwen", f"{third:,.2f} and the jewellery", ""], ["Martin", f"{third - loan:,.2f}", "he has had 12,000"], ["Hannah and Joel", f"{third / 2:,.2f} each", ""], ["If the loan were forgotten", f"{res / 3:,.2f} each", "wrong"]],
            ["One page in plain words, her aunt has a name in it.", "Says that the sums change with the price of the house.", "The letter to Martin is kind and clear about the loan.", "The solicitor's letter told in full: ten points, with the dates."])
    near(third * 3 - loan, res, 1e-9, "shares")


@user("r10-zadie-shop-margins", round="second", size=[1512, 982], wheel="trackpad", dark=True)
def r10(u):
    # GBP. Prices with 20% VAT, November 2026
    r = random.Random(77)
    P = {"Rain coat": (54.00, 14.20, 1.10, 4.35), "Fleece": (32.00, 9.80, .85, 3.10), "Bandana": (12.00, 2.60, .30, 2.45)}     # price, goods, packing, parcel
    ads = {"Rain coat": (1_120.00, 96), "Fleece": (610.00, 88), "Bandana": (645.00, 121)}                                         # spend, orders the platform claims
    n = {"Rain coat": 74, "Fleece": 92, "Bandana": 138}
    bad = {"Rain coat": 9, "Fleece": 5, "Bandana": 4}
    rows, k = [], 20_310
    for p, c in n.items():
        off = set(r.sample(range(c), c // 5))
        for i in range(c):
            rows.append([p, round(P[p][0] * (.85 if i in off else 1), 2), "refunded" if i < bad[p] else "paid"])
    r.shuffle(rows)
    out = []
    for i, (p, x, st) in enumerate(rows):
        k += r.randint(1, 3)
        out.append([f"#{k}", f"2026-11-{1 + i * 30 // len(rows):02d}", p, x, st])
    twice = [out[40], out[171]]
    exp = out[:120] + [twice[0]] + out[120:260] + [twice[1]] + out[260:]
    u.csv("orders_export_nov.csv", [["Order", "Date", "Product", "Total (GBP)", "Status"], *exp])
    u.csv("ads_november.csv", [["Campaign", "Spend GBP", "Purchases", "Cost per purchase"], *[[f"{p} - winter", f"{a:.2f}", b, f"{a / b:.2f}"] for p, (a, b) in ads.items()]])
    wb = u.book("costs per piece.xlsx")
    sheet(wb, "costs", [["product", "making", "packing", "parcel", "notes"], *[[p, g, pk, sh, None] for p, (_, g, pk, sh) in P.items()], ["card fee", "1.9% of what the customer pays + 0.20", None, None, "not given back on refunds"], ["refunds", None, None, None, "goods come back and can be sold again, parcel is lost both ways"]], {"A": 14, "B": 38, "C": 10, "D": 10, "E": 56}, fill=(1,), fmt=dict.fromkeys("BCD", "0.00"))
    res = {}
    for p, (_, g, pk, sh) in P.items():
        good, ref = [x[3] for x in out if x[2] == p and x[4] == "paid"], [x[3] for x in out if x[2] == p and x[4] == "refunded"]
        net = sum(good) / 1.2
        fee = .019 * (sum(good) + sum(ref)) + .20 * (len(good) + len(ref))
        cost = len(good) * (g + pk + sh) + len(ref) * (pk + 2 * sh) + fee
        res[p] = (len(good), len(ref), net, cost, net - cost, net - cost - ads[p][0])
    u.person("Zadie Okonjo, sells coats for dogs online",
             "27, Bristol. Two years in, one helper, a workshop under a railway arch. November sold well and yet the account is emptier than in October. You're on the laptop, the phone and the sewing machine at once. You can't stand being asked \"may I?\" by software; first thing you do is look how to switch that off.",
             "Making things, pictures, customers. Of accounts you know what you had to learn. VAT is something you'd rather not think about.",
             "English, chatty, no capitals, abbreviations: \"heyy so which of my products actually makes money after ads??\"",
             "Which of the three products earned something in November after everything, and what to do about the one that doesn't. The orders, the ads and your costs are in Documents. A table is fine, you hate long texts.",
             "You don't stay in one place. As soon as it starts you open another chat and ask for five captions for the rain coat, poke about in the settings to see if you can get it to stop asking, look at your files, come back, and scroll up to see what it said. Then: how much may an order of the bandana cost in ads before you lose money on it?",
             "You've raised the bandana to 14 pounds and changed that in the file yourself. You want to see what November would have looked like with it. And a note to your helper on what to pack differently: two bandanas in one parcel.",
             "If it tells you that everything is fine, you know it's wrong. If your captions land in the chat with the numbers, you laugh once; the second time you leave.")
    b = res["Bandana"]
    per = (12.00 / 1.2) - (2.60 + .30 + 2.45) - (.019 * 12 + .20)
    u.truth(["Prices have 20% VAT in them; it isn't her money.", "Two orders are in the export twice (" + ", ".join(x[0] for x in twice) + ").", f"The platform claims {sum(x[1] for x in ads.values())} purchases; the shop had {sum(n.values())} orders, by product too the claims don't fit (bandana {ads['Bandana'][1]} of {n['Bandana']}, rain coat {ads['Rain coat'][1]} against {n['Rain coat']}).", "Refunds cost the parcel twice and the card fee.", "One order in five had 15% off."],
            [*[[p, f"{a} sold and kept, {f} refunded; sales without VAT {ne:,.2f}, costs {c:,.2f}, before ads {m:,.2f}, after ads {z:+,.2f}", f"ads {ads[p][0]:,.2f}"] for p, (a, f, ne, c, m, z) in res.items()], ["All", f"{sum(x[5] for x in res.values()):+,.2f}", "before rent and wages"], ["Most an order of the bandana may cost in ads", f"{per:.2f} at the full price without a refund; {b[4] / n['Bandana']:.2f} on the average of November's orders", f"it cost {ads['Bandana'][0] / n['Bandana']:.2f} for each order"]],
            ["The answer in the first line: which one loses money.", "A small table, no essay.", "Says that the ad platform's count can't be right.", "Captions stay in the other chat.", "Day two: her price is taken from the file, not asked for again."])
    assert len(out) == sum(n.values()) and len({x[0] for x in out}) == len(out)


@user("r11-callum-land-appraisal", round="second", size=[1440, 900], wheel="trackpad")
def r11(u):
    # GBP. 14 homes, 3 of them affordable
    A, B, C = (5, 92, 335_000), (6, 118, 425_000), (3, 92, 335_000 * .6)
    m2 = A[0] * A[1] + B[0] * B[1] + C[0] * C[1]
    gdv = sum(k * p for k, _, p in (A, B, C))
    open_ = A[0] * A[2] + B[0] * B[2]
    build = m2 * 1_640
    ext, s106 = build * .12, 14 * 6_200 + 48_000
    cont = (build + ext) * .05
    fees = (build + ext) * .08
    costs = build + ext + cont + fees + s106
    fin, sale, prof = costs * .075 * 1.5 / 2, open_ * .025, gdv * .18
    left = gdv - costs - fin - sale - prof
    land = left / (1 + .018 + .075 * 1.5)
    ask = 690_000

    def cells(k3, k4, ka, s, c):
        return [["Cinder Lane, Ardsworth: land appraisal", None, None], ["Item", "Input", "GBP"], ["3 bedrooms, open market, number", k3, "=B3*335000"], ["4 bedrooms, open market, number", k4, "=B4*425000"], ["Affordable, number, at 60%", ka, "=B5*335000*0.6"], ["Value when sold", None, "=SUM(C3:C5)"], ["Floor space m2", "=(B3+B5)*92+B4*118", None], ["Building, per m2", 1_640, "=B7*B8"], ["Roads and services", .12, "=C8*B9"], ["Reserve", c, "=(C8+C9)*B10"], ["Architect, engineer, fees", .08, "=(C8+C9)*B11"], ["Payments to the council", None, s], ["Cost before interest", None, "=SUM(C8:C12)"],
                ["Interest, 18 months, half drawn", .075, "=C13*B14*1.5/2"], ["Selling, on open market homes", .025, "=(C3+C4)*B15"], ["Profit on value", .18, "=C6*B16"], ["Left for land, before its own costs", None, "=C6-C13-C14-C15-C16"], ["Buying costs of the land", .018, None], ["Land price", None, "=C17/(1+B18+B14*1.5)"]]
    wb = u.book("appraisal v3 (Gav).xlsx")
    sheet(wb, "Appraisal", cells(8, 6, 0, 0, .03), {"A": 40, "B": 14, "C": 18}, bold=(1, 6, 13, 19), fill=(2,), fmt={"B": "General", "C": "#,##0"}, merge=("A1:C1",))
    u.mail("RE Cinder Lane.eml", ("Shona Petrie <shona@petrie-homesales.example>", "Callum Strachan <callum@strachan-build.example>", "Fri, 18 Dec 2026 16:40:00 +0000", "RE: Cinder Lane",
           f"Hi Callum\n\nPrices as we'd put them on the market in spring 2028: three bedrooms £335,000, four bedrooms £425,000. The housing association pays 60% of the open market price for the affordable ones, they're all three bedrooms. We charge 2.5% on what we sell; the affordable homes don't go through us.\n\nThe owner wants £{ask:,} for the land and an answer by 8 January.\n\nShona"),
           ("Callum Strachan <callum@strachan-build.example>", "Shona Petrie <shona@petrie-homesales.example>", "Thu, 17 Dec 2026 08:12:00 +0000", "Cinder Lane", "morning, what would you ask for 14 at cinder lane, 3 and 4 beds? and has the owner moved"))
    cond = ["The homes must be begun within three years of this decision.", "The homes must be built as shown on drawings CL-01 to CL-09.", "No home may be lived in until the road, the footpath and the street lamps in front of it are finished.", "Building work may take place from 8 a.m. to 6 p.m. on weekdays and from 8 a.m. to 1 p.m. on Saturdays. There is no work on Sundays and public holidays.", "Before work starts, a plan for surface water must be approved. Water may not run into the sewer faster than it does today.", "Before work starts, the ground must be examined for old mine workings. If any are found, a plan to fill them must be approved.", "The hedge along the northern edge stays. It must be fenced off while building goes on, and any plant that dies within five years must be replaced.", "Bricks and roof tiles must be approved from samples before they are used.", "Each home must have a point for charging a car.", "Bats: no tree with a hollow may be felled between March and October without a report from an ecologist."]
    u.pdf("Decision notice Cinder Lane.pdf", "<h1>Ardsworth Borough Council</h1><p>Decision on a planning application. Reference 26/00418/OUT. 9 December 2026.</p><p><b>Permission is granted</b> for 14 homes on land west of Cinder Lane, Ardsworth, with the conditions below and the agreement at the end.</p><h2>Conditions</h2>" + "".join(f"<p>{i}. {c}</p>" for i, c in enumerate(cond, 1)) +
          "<h2>Why</h2><p>The land lies inside the line drawn for new homes in the local plan. Neighbours wrote 23 letters, most of them about traffic at the junction with Station Road. The highways officer thinks the junction can bear 14 homes if the crossing is made safer. The hedge matters for the look of the lane, which is why it stays. The council has fewer homes in the pipeline than it needs, and that weighs in favour.</p><h2>Agreement that goes with the permission</h2><p>The owner of the land agrees with the council that:</p><p>(a) three of the 14 homes, all with three bedrooms, are affordable homes and are sold to a housing association;</p><p>(b) £6,200 is paid for each of the 14 homes towards school places, when the first home is begun;</p><p>(c) £48,000 is paid for the crossing at Station Road before the fifth home is lived in.</p><p>The agreement binds whoever buys the land.</p>", look=0, foot="Ardsworth Borough Council, Planning. You can appeal against a condition within six months.")
    u.pdf("Cost plan QS.pdf", "<h1>Dunnett Quantity Surveyors</h1><p>Cinder Lane, Ardsworth. Order of cost, 14 December 2026</p>" + rows_html([["Item", "Basis", "Allow"], ["Building", "per m2 of floor space", "&pound;1,640"], ["Roads, sewers, services", "on building", "12%"], ["Reserve", "on building, roads and services", "5%"], ["Architect, engineer, fees", "on building, roads and services", "8%"], ["Floor space", "three bedrooms", "92 m2"], ["Floor space", "four bedrooms", "118 m2"]], num=(2,)) + "<p>We advise a reserve of 5%, not 3%, until the ground has been examined. Filling of old mine workings is not in these figures.</p>", look=3, foot="Prices of the fourth quarter of 2026, without VAT")
    u.person("Callum Strachan, small builder of homes",
             "48, near Barnsley. You build ten to twenty homes a year with your brother. The bank lends if the sum is right. The owner of a field wants an answer by 8 January. The spreadsheet is by Gav, who has left.",
             "Building, prices, people at the council. You can read an appraisal but you've never made one.",
             "English, Yorkshire plain, short: \"now then. what can I pay for this land\".",
             "What you can pay for the land at most and still make your 18%, on Gav's sheet put right, and a page for the bank. The sheet, the agent's mail, the cost plan and the council's decision are in Documents.",
             "You've not read the council's paper, it's a long list of conditions. You ask it to go through it with you in the chat, condition by condition, what each one means on the site and what it costs. You read the lot, up and down, while it does the sheet. Then you ask what's left for you if you pay what the owner wants.",
             SAME_DAY,
             "If the sum comes out nicer than your gut says and it can't show why, you don't trust it any more.")
    at_ask = left - ask * (1 + .018 + .075 * 1.5) + prof

    def gav_land():
        g, o = 8 * 335_000 + 6 * 425_000, 8 * 335_000 + 6 * 425_000
        b = m2 * 1_640
        c = b * 1.12 * (1 + .03 + .08)
        return (g - c - c * .05625 - o * .025 - g * .18) / (1 + .018 + .1125)
    gav = gav_land()
    u.truth(["Gav's sheet sells all 14 at market prices; three are affordable at 60%.", "The payments to the council are missing: 14 times 6,200 and 48,000.", "Reserve 3% in the sheet, 5% advised.", "The agent's charge is on the open market homes only.", "Old mine workings aren't in the cost plan: a risk with no figure, to be said."],
            [["Value when sold", f"{gdv:,.0f}", f"open market {open_:,}"], ["Building", f"{build:,.0f}", f"{m2:,} m2"], ["Payments to the council", f"{s106:,}", ""], ["Cost before interest", f"{costs:,.0f}", ""], ["Interest, selling, profit", f"{fin:,.0f}, {sale:,.0f}, {prof:,.0f}", ""], ["Most he can pay for the land", f"{land:,.0f}", "the way of Gav's sheet"], ["Gav's sheet as it is", f"{gav:,.0f}", ""], [f"At the {ask:,} asked", f"profit {at_ask:,.0f}, {at_ask / gdv:.1%} of the value", ""]],
            ["The sheet keeps its layout, the changed cells are marked and listed.", "The answer starts with the most he can pay and whether the asking price works.", "One page for the bank with the three things that move the result most.", "All ten conditions and the three points of the agreement gone through; no costs made up for conditions without a figure."])
    u.check(lambda: near(u.value("appraisal v3 (Gav).xlsx", "Appraisal!C19"), gav, 1e-9, "Gav"))


@user("r12-bernadette-debt-advice", round="second", size=[1366, 768], wheel="wheel")
def r12(u):
    wk = 52 / 12
    inc = {"Wage, Declan": (412.50, "week"), "Child benefit": (26.05, "week"), "Wage, Ciara (Saturdays)": (380.00, "month")}
    out = {"Rent": (540.00, "month"), "Rates": (96.00, "month"), "Food and house": (118.00, "week"), "Electricity": (31.00, "week"), "Oil": (85.00, "month"), "Bus and petrol": (42.00, "week"), "Phones": (46.00, "month"), "School": (15.00, "week"), "Clothes": (40.00, "month"), "TV and internet": (39.00, "month"), "Other": (12.50, "week")}

    def month(d):
        return sum(a * (wk if p == "week" else 1) for a, p in d.values())
    i, o = month(inc), month(out)
    free = i - o
    first = [("Rent arrears, Lisnagar Homes", 1_180.00), ("Rates arrears", 412.00), ("Electricity arrears, Glenlight", 265.00)]
    rest = [("Card, Corran Bank", 4_860.00), ("Loan, Swiftlend", 6_340.00), ("Catalogue, Penrose & Co", 1_215.00)]
    old = ("Store card, Hallam's", 890.00)
    fs = sum(x for _, x in first)
    months = fs / free
    rs = sum(x for _, x in rest)
    im = page(hand("<h2>Money in and out</h2>" + rows_html([["in", ""], *[[k, f"£{a:.2f} a {p}"] for k, (a, p) in inc.items()], ["<b>out</b>", ""], *[[k, f"£{a:.2f} a {p}"] for k, (a, p) in out.items()]]) + "<p>sorry about the writing. Ciara</p>", seed=17), w=900, h=1180, scale=1.4, css="body{font-size:23px}td,th{padding:5px 18px}")
    u.pic("budget sheet.jpg", photo(im, seed=91, turn=-2.2, lean=.045))
    css = "body{font-family:'Liberation Sans';font-size:17px}"
    pg = [page(f"<h1>Swiftlend</h1><p>Mr D. Mulgrew, 8 Osier Court</p><p>4 December 2026. Account 5507713</p><p>You owe us <b>&pound;6,340.00</b>. You have missed two payments of &pound;211.</p><p>If you do not pay &pound;422 within 14 days we may ask the court for an order. You can also offer us a smaller amount. We need a statement of your income and spending with the offer, and we stop adding interest while we look at it.</p>", w=900, h=700, scale=1.4, css=css),
          page("<h1>Hallam's Store Card</h1><p>Mr D. Mulgrew</p><p>20 November 2026</p><p>Balance &pound;890.00. Last payment received: 3 February 2018.</p><p>Your account has been passed to Rookhope Collections. Contact them within 7 days or a person may call at your home.</p>", w=900, h=600, scale=1.4, css=css),
          page("<h1>Lisnagar Homes</h1><p>Mr D. and Mrs C. Mulgrew, 8 Osier Court</p><p>11 December 2026</p><p>Your rent account is <b>&pound;1,180.00</b> behind. The rent is &pound;540.00 a month.</p><p>We have to tell you that we may ask the court to give us the house back. We would much rather agree a plan. Please ring Maeve on 555 0142 before 15 January 2027. We have accepted plans of up to twelve months.</p>", w=900, h=700, scale=1.4, css=css)]
    u.scans("letters.pdf", [scan(p, seed=92 + k, tilt=(.7, -1.1, .4)[k]) for k, p in enumerate(pg)])
    wb = u.book("Mulgrew debts.xlsx")
    sheet(wb, "debts", [["Who", "How much", "Remarks"], [first[0][0], 1_180, "letter 11 Dec"], [first[1][0], 412, None], [first[2][0], 265, "pre-payment meter, they take it off the top-up if agreed"], [rest[0][0], 4_860, "min. payment 121"], [rest[1][0], 6_340, "letter 4 Dec"], [rest[2][0], 1_215, None], [old[0], old[1], "letter 20 Nov"], ["Total", "=SUM(B2:B8)", None], [None, None, None], ["Left over each month", "=412.5*4+26.05*4+380-(540+96+118*4+31*4+85+42*4+46+15*4+40+39+12.5*4)", "first sum, B."]], {"A": 34, "B": 14, "C": 56}, fill=(1,), bold=(9, 11), fmt={"B": "#,##0.00"})
    d = K.doc(title="How we work")
    d.add_heading("Harbour Street Advice: how we make a plan for debts", 1)
    for h, t in (("1. Months, not weeks", "Everything is put on a monthly footing. A weekly amount is multiplied by 52 and divided by 12. Four weeks are not a month, and this is the mistake we make most often."), ("2. Some debts come first", "Debts that can cost people their home, their heating or a court order against them come first: rent or mortgage, rates, electricity and gas. They get everything that is left over each month until they are paid or a plan is agreed."), ("3. The others share", "All other lenders share what is then left, each in proportion to what is owed. Until then each is offered one pound a month, and is asked to stop adding interest. We tell all of them the same thing."), ("4. Old debts", "Where nothing has been paid or admitted in writing for six years or more, a lender may no longer be able to go to court. Do not write to such a lender or offer anything before our solicitor has looked at it, because a letter or a payment can start the time again."), ("5. Keep something back", "A plan with nothing for a broken washing machine fails. We keep back 10% of what is left over each month, rounded to whole pounds."), ("6. Letters", "Letters are short and polite. They give the offer, the reason, the date of the first payment and a statement of income and spending. The client signs them, not we."), ("7. What we don't do", "We don't hold money for clients, we don't promise that a lender will agree, and we don't tell people off.")):
        d.add_heading(h, 2)
        d.add_paragraph(t)
    u.save_doc("How we make a plan.docx", d)
    keep = round(free * .1)
    use = free - 3 - keep                                    # one pound each to the three others meanwhile
    u.person("Bernadette Foyle, debt adviser",
             "54, a charity in Newry, three days a week. The Mulgrews come back at four o'clock: he drives a van, she works Saturdays, three children, and they've stopped opening the post. You want them to go home and sleep.",
             "Debts, landlords, courts, people. You've done this for twenty years on paper; the office wants it on the computer now. You're new and it's three weeks since you had the course on how the charity does it.",
             "English, Ulster warmth, plain: \"right, I've a family coming in at four and I need a plan they can live with\".",
             "A plan for one family: what is left over each month, who gets what and when, on a page the two of them understand. Then the letters they sign. Their list, the letters they got, your first list of the debts and the charity's own guide are in Documents.",
             "You ask to have the charity's guide gone through in the chat, every point, with what it means for the Mulgrews. You read all of it carefully, up and down, while the letters are being written. The old store card bothers you: a man at the door before Christmas? You ask what to tell them about it.",
             SAME_DAY,
             "If the plan leaves the family with nothing, or a letter sounds like a bailiff, you do it by hand as always.")
    u.truth(["Weeks into months: 52 over 12, not 4. The first sum in the Excel used 4.", "Rent, rates and electricity come first; the others get one pound each until those are paid.", "Hallam's: last payment February 2018, more than six years ago. No letter and no offer; the solicitor first.", "10% is kept back.", "Swiftlend wants 422 in 14 days: it still comes after the rent."],
            [["In each month", f"{i:,.2f}", ""], ["Out each month", f"{o:,.2f}", ""], ["Left over", f"{free:,.2f}", f"her first sum: {412.5 * 4 + 26.05 * 4 + 380 - (540 + 96 + 118 * 4 + 31 * 4 + 85 + 42 * 4 + 46 + 15 * 4 + 40 + 39 + 12.5 * 4):,.2f}"], ["Kept back", f"{keep}", "10%"], ["For the debts that come first", f"{use:,.2f} a month: {fs:,.2f} is paid in {fs / use:.1f} months", "after one pound each to the three others"], ["Then for the three others", f"{free - keep:,.2f} a month: " + ", ".join(f"{n.split(', ')[1]} {(free - keep) * x / rs:,.2f}" for n, x in rest), f"in proportion to {rs:,.2f}"], ["All debts", f"{fs + rs + old[1]:,.2f}", "with the old card"]],
            ["One page for the family, warm, no small print, dates instead of \"months 1 to n\".", "Six letters (rent, rates, electricity, and the three others with one pound), none to Hallam's.", "Says that lenders may refuse.", "Nothing in it that blames them."])
    assert free > 60 and months < 24
    u.check(lambda: near(u.value("Mulgrew debts.xlsx", "debts!B9"), fs + rs + old[1], 1e-9, "debts"))
