"""The same document changed, or a second one? agent/mine.py compares the two texts: realistic letters, memos, invoices
and reports, each with the message that asked for the second text (which decides nothing by itself)."""
# ruff: noqa: E501, E231, E225 - the texts are easier to compare on one line
from __future__ import annotations

import re

import pytest

from meshpool_harness.agent.mine import compare

OFFER="""# Offer letter

Dear Sara,

We are pleased to offer you the position of financial analyst at Nile Foods. You will join the finance team in Cairo and report to Mona Adel.

Your start date is 1 March 2026. The monthly salary is 20,000 EGP, paid on the last working day.

You will have 21 days of leave each year and medical insurance for you and your family.

Please sign and return this letter by 15 February.

Kind regards,
Hany Samir
"""
MEMO="""# Parking closure

To: All staff
From: Facilities
Date: 3 May 2026
Subject: Parking lot closed in May

The parking lot will be closed for repairs from 5 May to 28 May. Please use the street parking on Tahrir Street or the garage behind the bank.

- The bike racks stay open
- Deliveries go to the back door

Thank you for your patience.
"""
INV="""# Invoice

| Client | Acme Ltd |
|---|---|
| Invoice no. | 14 |
| Date | 3 March 2026 |

| Item | Price |
|---|---|
| Design work | 500 |
| Total | 500 |

Please pay within 30 days.
"""
REPORT="""# Sales report

## Summary

Sales in January rose by 12% to 1.2 million. The Cairo store did best, and the online shop grew for the third month.

## Details

- Cairo: 600,000
- Giza: 350,000
- Online: 250,000

## Next steps

We will open one more store in Alexandria in June.
"""
AR="""# عرض عمل

السيدة سارة أحمد المحترمة،

يسعدنا أن نعرض عليك وظيفة محللة مالية في شركة النيل للأغذية. ستعملين مع الفريق المالي في القاهرة.

يبدأ العمل في أول مارس ٢٠٢٦ براتب شهري قدره ٢٠ ألف جنيه.

نرجو توقيع الخطاب وإعادته قبل منتصف فبراير.

مع خالص التحية،
هاني سمير
"""
ARM="""# إغلاق موقف السيارات

إلى: جميع الموظفين
من: إدارة المرافق
الموضوع: إغلاق الموقف في مايو

سيغلق موقف السيارات للصيانة من ٥ مايو حتى ٢٨ مايو. نرجو استخدام موقف الشارع أو الجراج خلف البنك.

شكرا لتعاونكم.
"""
BIO="""# Bio

Lina Fawzy is an architect in Cairo. She has designed twelve schools and two museums, and teaches at the American University. Her work won the Aga Khan prize in 2019, and she writes about light in public buildings for several magazines.
"""


def r(text, *pairs):
    for old, new in pairs:
        assert old in text
        text = text.replace(old, new)
    return text


OM=r(OFFER,("Dear Sara","Dear Omar"),("financial analyst","product designer"),("finance team","design team"),("20,000","25,000"))
SO="# Note\n\nDear Sara,\n\nOmar will be your manager from June. Please meet him this week.\n"
OS="# Note\n\nDear Omar,\n\nSara will be your manager from June. Please meet her this week.\n"
CHANGED = [
    ("Make it shorter",OFFER,"# Offer letter\n\nDear Sara,\n\nWe are pleased to offer you the position of financial analyst at Nile Foods from 1 March 2026, at 20,000 EGP a month.\n\nPlease sign and return this letter by 15 February.\n\nKind regards,\nHany Samir\n"),
    ("Without the salary",OFFER,r(OFFER,(" The monthly salary is 20,000 EGP, paid on the last working day.",""))),
    ("Try again",OFFER,"# Offer letter\n\nDear Sara,\n\nNile Foods is delighted to offer you the role of financial analyst. You will be part of our finance team in Cairo, reporting to Mona Adel.\n\nYou will start on 1 March 2026 with a monthly salary of 20,000 EGP. You also get 21 days of leave and medical insurance for your family.\n\nPlease sign this letter and send it back by 15 February.\n\nBest regards,\nHany Samir\n"),
    ("More formal please",OFFER,r(OFFER,("Dear Sara,","Dear Ms. Sara,"),("We are pleased","It is our pleasure"),("Kind regards","Yours sincerely"))),
    ("Warmer",OFFER,r(OFFER,("Dear Sara,","Hi Sara,"),("We are pleased","We are so happy"))),
    ("Raise the salary to 25,000",OFFER,r(OFFER,("20,000","25,000"))),
    ("She starts 1 April",OFFER,r(OFFER,("1 March","1 April"))),
    ("Sign it as Omar Adel",OFFER,r(OFFER,("Hany Samir","Omar Adel"))),
    ("add a line about the car",OFFER,r(OFFER,("Please sign","You will also have a company car.\n\nPlease sign"))),
    ("much shorter, two lines",OFFER,"# Offer letter\n\nDear Sara,\n\nWe offer you the position of financial analyst from 1 March 2026 at 20,000 EGP a month.\n"),
    ("Shorter",MEMO,"# Parking closure\n\nTo: All staff\nFrom: Facilities\nDate: 3 May 2026\nSubject: Parking lot closed in May\n\nThe parking lot is closed from 5 May to 28 May. Please use the street or the garage behind the bank.\n"),
    ("Take out the bike racks",MEMO,r(MEMO,("- The bike racks stay open\n",""))),
    ("Change the date to 4 May",MEMO,r(MEMO,("Date: 3 May","Date: 4 May"))),
    ("no From line",MEMO,r(MEMO,("From: Facilities\n",""))),
    ("The price is 600",INV,r(INV,("500","600"))),
    ("the date is wrong, it is 5 April",INV,r(INV,("3 March","5 April"))),
    ("Too long",REPORT,"# Sales report\n\nSales in January rose by 12% to 1.2 million. The Cairo store did best, and the online shop grew.\n\nWe will open a store in Alexandria in June.\n"),
    ("Put the details first",REPORT,"# Sales report\n\n## Details\n\n- Cairo: 600,000\n- Giza: 350,000\n- Online: 250,000\n\n## Summary\n\nSales in January rose by 12% to 1.2 million. The Cairo store did best, and the online shop grew for the third month.\n\n## Next steps\n\nWe will open one more store in Alexandria in June.\n"),
    ("أقصر من فضلك",AR,"# عرض عمل\n\nالسيدة سارة أحمد المحترمة،\n\nيسعدنا أن نعرض عليك وظيفة محللة مالية في شركة النيل من أول مارس ٢٠٢٦ براتب ٢٠ ألف جنيه.\n\nمع خالص التحية،\nهاني سمير\n"),
    ("بدون الراتب",AR,r(AR,(" براتب شهري قدره ٢٠ ألف جنيه",""))),
    ("جرب تاني",AR,"# عرض عمل\n\nالسيدة سارة أحمد المحترمة،\n\nيسر شركة النيل للأغذية أن تقدم لك عرض عمل في وظيفة محللة مالية ضمن الفريق المالي بالقاهرة.\n\nتبدئين العمل أول مارس ٢٠٢٦، والراتب الشهري ٢٠ ألف جنيه.\n\nيرجى توقيع الخطاب وإعادته قبل منتصف فبراير.\n\nمع التحية،\nهاني سمير\n"),
    ("غير الراتب لـ ٢٥ ألف",AR,r(AR,("٢٠ ألف","٢٥ ألف"))),
    ("خلي التوقيع باسم منى",AR,r(AR,("هاني سمير","منى عادل"))),
    ("شيل سطر المرافق",ARM,r(ARM,("من: إدارة المرافق\n",""))),
    ("المدة لحد ٣٠ مايو",ARM,r(ARM,("٢٨ مايو","٣٠ مايو"))),
    ("make it shorter",BIO,"# Bio\n\nLina Fawzy is an architect in Cairo who has designed twelve schools and two museums. She teaches at the American University and won the Aga Khan prize in 2019.\n"),
    ("Try again, friendlier",BIO,"# Bio\n\nMeet Lina Fawzy, an architect from Cairo. She has designed twelve schools and two museums, teaches at the American University, won the Aga Khan prize in 2019 and loves to write about light in public buildings.\n"),
    ("change the date to 4 June",MEMO,r(MEMO,("Date: 3 May","Date: 4 June"))),
    ("the date is 5 April",INV,r(INV,("3 March","5 April"))),
    ("Design is 900 now",INV,r(INV,("500","900"))),
    ("no bullets","# Plan\n\n- Buy paper\n- Print the forms\n- Call the bank\n","# Plan\n\nBuy paper, print the forms and call the bank.\n"),
    ("add a section on risks",REPORT,REPORT+"\n## Risks\n\nThe rent may rise in autumn.\n"),
    ("Swap the first two sections",REPORT,r(REPORT,("## Summary","## Overview"))),
    ("try again","# Letter to the landlord\n\nDear Mr. Adel,\n\nThe heating in flat 4 has been broken since Monday. Please send a repair man this week.\n\nThanks,\nSara","# Letter to the landlord\n\nDear Mr. Adel,\n\nI am writing about the heating in flat 4, which has not worked since Monday. Could you please send someone to repair it this week?\n\nKind regards,\nSara"),
    ("politer","Hi team,\n\nThe printer is broken again. Use the one upstairs.","Hi team,\n\nI am sorry to say the printer is broken again. Please use the one upstairs until it is fixed."),
    ("make the salary clearer",OFFER,r(OFFER,("The monthly salary is 20,000 EGP","The monthly salary before tax is 20,000 EGP"))),
    ("اختصر الفقرة الأولى",ARM,r(ARM,(" نرجو استخدام موقف الشارع أو الجراج خلف البنك.",""))),
    ("خليها ودية اكتر",AR,r(AR,("يسعدنا أن نعرض عليك","يسعدنا جدا أن نعرض عليك"),("مع خالص التحية","تحياتنا"))),
    ("ضيف سطر عن التأمين",AR,r(AR,("نرجو توقيع","ويشمل العرض تأمينا طبيا.\n\nنرجو توقيع"))),
    ("التاريخ ٤ يونيو","# محضر\n\nالتاريخ: ٣ مايو ٢٠٢٦\n\nاتفق الفريق على ميزانية المكتب الجديد وموعد النقل.","# محضر\n\nالتاريخ: ٤ يونيو ٢٠٢٦\n\nاتفق الفريق على ميزانية المكتب الجديد وموعد النقل."),
    ("احذف النقط","# خطة\n\n- شراء الورق\n- طباعة النماذج\n","# خطة\n\nشراء الورق وطباعة النماذج.\n"),
    ("رجع الجملة الأخيرة",AR,AR+"\nفي انتظار ردكم.\n"),
    ("shorter please","# Complaint\n\nTo whom it may concern,\n\nI bought a kettle from your shop on 3 May and it stopped working after two days. I would like my money back, or a new kettle, within two weeks.\n\nSara Ali","# Complaint\n\nTo whom it may concern,\n\nThe kettle I bought from your shop on 3 May stopped working after two days. Please refund or replace it within two weeks.\n\nSara Ali"),
    ("Only bullet points",MEMO,"# Parking closure\n\n- Parking lot closed for repairs from 5 May to 28 May\n- Use street parking on Tahrir Street or the garage behind the bank\n- Bike racks stay open\n- Deliveries go to the back door\n"),
]
SECOND = [
    ("Omar too, designer",OFFER,OM),
    ("Same letter for Omar",OFFER,r(OFFER,("Dear Sara","Dear Omar"))),
    ("next one",OFFER,r(OFFER,("Dear Sara","Dear Omar"))),
    ("Now Mr. Omar Hassan",OFFER,r(OM,("Dear Omar","Dear Mr. Omar Hassan"))),
    ("one for omar",OFFER,"# Offer letter\n\nWe are pleased to offer Omar the position of product designer at Nile Foods.\n\nThe monthly salary is 25,000 EGP.\n"),
    ("Omar gets the same",OFFER.replace("Dear Sara,\n\nWe are pleased to offer you","We are pleased to offer Sara"),OFFER.replace("Dear Sara,\n\nWe are pleased to offer you","We are pleased to offer Omar")),
    ("and the other one",OFFER.replace("Dear Sara,\n\nWe are pleased to offer you","We are pleased to offer Sara"),OFFER.replace("Dear Sara,\n\nWe are pleased to offer you","We are pleased to offer Omar")),
    ("In Arabic",OFFER,AR),("In English",AR,OFFER),
    ("The board has to hear about the merger",MEMO,"# Merger with Delta\n\nTo: The board\nFrom: Legal\nSubject: Merger with Delta\n\nThe merger with Delta is agreed and will be signed in June.\n"),
    ("memo for the drivers",MEMO,r(MEMO,("To: All staff","To: Drivers"))),
    ("Beta also, 700",INV,r(INV,("Acme Ltd","Beta Co"),("500","700"),("| 14 |","| 15 |"))),
    ("February now",REPORT.replace("# Sales report","# Sales report, January"),r(REPORT,("# Sales report","# Sales report, February"),("January","February"),("12%","8%"))),
    ("The Q2 one",REPORT.replace("# Sales report","# Sales report Q1"),REPORT.replace("# Sales report","# Sales report Q2")),
    ("وعمر كمان بوظيفة مصمم",AR,r(AR,("السيدة سارة أحمد المحترمة","السيد عمر حسن المحترم"),("محللة مالية","مصمم"),("ستعملين","ستعمل"))),
    ("اللي بعده",AR,r(AR,("السيدة سارة أحمد المحترمة","السيد عمر حسن المحترم"))),
    ("خطاب لمنى",AR,r(AR,("سارة أحمد","منى عادل"))),
    ("عمر برضه","# عرض عمل\n\nيسعدنا تعيين سارة في وظيفة محلل بالشركة من أول مارس براتب ٢٠ ألف جنيه.\n","# عرض عمل\n\nيسعدنا تعيين عمر في وظيفة محلل بالشركة من أول مارس براتب ٢٠ ألف جنيه.\n"),
    ("مذكرة للسائقين",ARM,r(ARM,("جميع الموظفين","السائقين"))),
    ("notes from Thursday","# Minutes\n\nMonday, 3 May. Present: Sara, Omar.\n\nWe agreed the budget for the new office and the date of the move.","# Minutes\n\nThursday, 6 May. Present: Sara, Mona.\n\nMona needs a new laptop, and the printer on the second floor is broken."),
    ("now for Karim","# Certificate\n\nThis certifies that\n\nSara Ali\n\nhas completed the course in first aid.","# Certificate\n\nThis certifies that\n\nKarim Nabil\n\nhas completed the course in first aid."),
    ("Bio for Omar",BIO,"# Bio\n\nOmar Hassan is a chef in Alexandria. He runs two restaurants and writes about food for several magazines."),
    ("Karim next","Dear Sara,\n\nThank you for coming to our wedding. Your gift was lovely.\n\nLove, Nada","Dear Karim,\n\nThank you for coming to our wedding. Your gift was lovely.\n\nLove, Nada"),
    ("Now the one for Omar",SO,OS),
    ("Omar next","# Offer\n\nWe are glad to offer Sara a job. Omar will be her manager.","# Offer\n\nWe are glad to offer Omar a job. Sara will be his manager."),
    ("وعمر برضه","# عرض\n\nيسعدنا تعيين سارة في الشركة، ومديرها عمر.","# عرض\n\nيسعدنا تعيين عمر في الشركة، ومديرته سارة."),
    ("another for Acme",INV,r(INV,("| 14 |","| 15 |"),("Design work","Printing"),("500","700"))),
    ("فاتورة تانية لنفس العميل","# فاتورة\n\nرقم الفاتورة: ١٤\nالعميل: شركة النيل\n\nأعمال التصميم بمبلغ ٥٠٠ جنيه.","# فاتورة\n\nرقم الفاتورة: ١٥\nالعميل: شركة النيل\n\nأعمال الطباعة بمبلغ ٧٠٠ جنيه."),
    ("the supplier has to know as well",r(MEMO,("To: All staff","To: Staff")),r(MEMO,("To: All staff","To: Suppliers"))),
    ("ditto, Lina","Dear Mona,\nThank you for the flowers.","Dear Lina,\nThank you for the flowers."),
    ("and mama","يا بابا،\nكل سنة وأنت طيب.","يا ماما،\nكل سنة وأنت طيبة."),
    ("وواحدة لمنى","عزيزتي سارة،\n\nشكرا على الهدية الجميلة.","عزيزتي منى،\n\nشكرا على الهدية الجميلة."),
    ("for grade 6","# Lesson plan\n\nGrade: Five\nSubject: Fractions\n\nThe pupils cut paper circles into halves.","# Lesson plan\n\nGrade: Six\nSubject: Decimals\n\nThe pupils measure the room."),
    ("the Giza branch","# Branch report\n\nBranch: Cairo\nManager: Hany\n\nSales rose by 5% and costs fell.","# Branch report\n\nBranch: Giza\nManager: Mona\n\nSales rose by 2% and costs rose."),
    ("فرع الجيزة","# تقرير الفرع\n\nالفرع: القاهرة\nالمدير: هاني\n\nزادت المبيعات ٥٪.","# تقرير الفرع\n\nالفرع: الجيزة\nالمدير: منى\n\nزادت المبيعات ٢٪."),
    ("same for the tenant upstairs","# Rent reminder\n\nMr. Hassan, your rent for May is due.","# Rent reminder\n\nMrs. Farouk, your rent for May is due."),
    ("cover letter for the other job","# Cover letter\n\nDear hiring team at Vodafone,\n\nI am applying for the analyst job. I have five years of experience in finance.","# Cover letter\n\nDear hiring team at Orange,\n\nI am applying for the analyst job. I have five years of experience in finance."),
    ("خطاب التغطية للوظيفة التانية","# خطاب تقديم\n\nالسادة شركة فودافون،\n\nأتقدم لوظيفة محلل مالي.","# خطاب تقديم\n\nالسادة شركة أورنج،\n\nأتقدم لوظيفة محلل مالي."),
    ("french now","Hello Sara,\n\nThe meeting is on Monday at ten in the big room.","Bonjour Sara,\n\nLa réunion est lundi à dix heures dans la grande salle."),
    ("a reference for Omar","# Reference\n\nTo whom it may concern,\n\nSara Ali worked with us for three years as an analyst.","# Reference\n\nTo whom it may concern,\n\nOmar Adel worked with us for three years as an analyst."),
    ("توصية لعمر","# خطاب توصية\n\nإلى من يهمه الأمر،\n\nعملت سارة علي معنا ثلاث سنوات.","# خطاب توصية\n\nإلى من يهمه الأمر،\n\nعمل عمر عادل معنا ثلاث سنوات."),
    ("one for him too","# Reference\n\nTo whom it may concern,\n\nSara Ali worked with us for three years as an analyst.","# Reference\n\nTo whom it may concern,\n\nOmar Adel worked with us for three years as an analyst."),
    ("Latest message:\nوله هو كمان\n\nEarlier messages:\nاكتب توصية لسارة علي","# خطاب توصية\n\nإلى من يهمه الأمر،\n\nعملت سارة علي معنا ثلاث سنوات.","# خطاب توصية\n\nإلى من يهمه الأمر،\n\nعمل عمر عادل معنا ثلاث سنوات."),
]


def title(text):
    m = re.search(r"(?m)^#{1,3}[ \t]+(.+)$", text)
    return m.group(1) if m else ""


@pytest.mark.parametrize("asked, old, new", CHANGED, ids=[x[0][:40] for x in CHANGED])
def test_the_old_text_changed_is_the_same_document(asked, old, new):
    assert compare(old, new, (title(old), title(new)), asked) == (True, "")


@pytest.mark.parametrize("asked, old, new", SECOND, ids=[x[0][:40] for x in SECOND])
def test_a_text_for_somebody_else_is_a_second_document(asked, old, new):
    assert compare(old, new, (title(old), title(new)), asked)[0] is False


def test_a_short_and_a_long_one_for_one_message_are_two():
    short = "# Bio\n\nLina Fawzy is an architect in Cairo."
    assert not compare(short, BIO, ("Bio", "Bio"), "a short and a long bio", at_once=True)[0]
    assert compare(BIO, r(BIO, ("an architect", "a leading architect")), ("Bio", "Bio"), "a bio", at_once=True)[0]
    assert compare(BIO, short, ("Bio", "Bio"), "shorter")[0]


@pytest.mark.parametrize("asked, old, new, tag", [
    ("Omar too", OFFER, OM, "Omar"), ("In Arabic", OFFER, AR, "Arabic"), ("Beta also", INV, r(INV, ("Acme Ltd", "Beta Co")), "Beta"),
    ("", "# Bio\n\nLina Fawzy is an architect in Cairo.", "# Bio\n\nOmar Hassan is a chef in Alexandria.", "Omar Hassan"),
    ("\u0648\u0639\u0645\u0631", AR, r(AR, ("\u0627\u0644\u0633\u064a\u062f\u0629 \u0633\u0627\u0631\u0629 \u0623\u062d\u0645\u062f", "\u0627\u0644\u0633\u064a\u062f \u0639\u0645\u0631 \u062d\u0633\u0646")), "\u0639\u0645\u0631 \u062d\u0633\u0646")])
def test_the_name_that_tells_the_two_apart(asked, old, new, tag):
    assert compare(old, new, (title(old), title(new)), asked)[1] == tag
