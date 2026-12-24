"""Documents that are right as they stand, as the Markdown the model hands to make_document, with what the person asked
for. The rules of engines/review/doc_md.py must pass every one of them (tests/test_good_work_passes_0052.py)."""

DOCS = {
    "letter": ("write a letter to our landlord giving notice on 18 Farringdon Lane", None, """
Harlow & Reed LLP
18 Farringdon Lane, London EC1R 3AU

12 January 2026

Mr Peter Ansell
Ansell Property Management
4 Clerkenwell Green, London EC1R 0DP

**Notice to end the lease of 18 Farringdon Lane**

Dear Mr Ansell,

We are writing to end our lease of the second floor at 18 Farringdon Lane. Under clause 7.2 we give you three months' notice, so the lease ends on 12 April 2026.

We will move out on Friday 19 March and hand back the keys on Tuesday 31 March. The rent of £9,400 a month is paid to the end of the lease. Our deposit of £28,200 is held under clause 4 and we ask you to return it within 28 days of the handover.

Could you please let us know by 30 January which day suits you for the inspection, and who will take the meter readings? Our office manager, Dana Webb, will be there on the day and can be reached on 020 7946 0112.

Thank you for ten good years in the building.

Yours sincerely,

Helen Harlow
Managing partner
"""),
    "cv": ("write my CV from these notes, I am going for a head of operations job", None, """
# Dana Webb

London | 020 7946 0112 | dana.webb@example.com

## Profile

Operations manager with twelve years in professional services. Runs offices, suppliers and moves for firms of 40 to 250 people, and has led teams of up to nine.

## Experience

### Office manager, Harlow & Reed LLP

2019 to now

- Cut the cost of suppliers by 14% in two years by going from 31 contracts to 12.
- Led the move of 40 people to a new office in one weekend, £3,000 under the budget of £65,000.
- Set up the hybrid working rules that 38 of 40 people still use.

### Facilities coordinator, Marlowe Consulting

2014 to 2019

- Looked after three floors and 250 people, with a yearly budget of £1.2m.
- Brought the average time to close a repair from nine days to three.

## Education

BA in Business Management, University of Leeds, 2013

## Skills

Supplier contracts, budgets, health and safety (IOSH), Excel, Arabic (fluent)
"""),
    "move memo": ("Write a one page memo to all staff about the office move to Aldgate", "Memorandum: Office Move from Farringdon to Aldgate", """
# Memorandum

**To:** All staff
**From:** Dana Webb, Office manager
**Date:** 12 January 2026
**Subject:** Office move from Farringdon to Aldgate

Harlow & Reed moves to Aldgate on Friday 19 March. Our last working day in Farringdon is Thursday 18 March, and the new office at 40 Leman Street opens at 9:00 on Monday 22 March.

## What you need to do

- Pack your desk by 17:00 on Thursday 18 March. Crates arrive on Monday 15 March.
- Label each crate with your name and your new desk number.
- Take laptops and anything personal or valuable home with you.
- Work from home on Friday 19 March while the movers and the IT team do their work.

## What stays the same

Your phone number, your e-mail and your working hours do not change. The new office is four minutes from Aldgate East and has 44 desks, two meeting rooms and a kitchen.

## Who to ask

Questions about packing go to Dana Webb. Questions about computers go to Sam Patel. A plan of the new floor is on the notice board from 1 March.
"""),
    "policy memo": ("draft a memo to the team about the new expenses process", "New expenses process", """
**To:** All staff
**From:** Finance
**Date:** 5 February 2026
**Subject:** New expenses process

From Monday 2 March, expense claims go through the Pleo app and paper forms stop. Claims sent by the 20th of the month are paid with that month's salary.

## How it works

1. Take a photo of the receipt in the app when you pay.
2. Pick the client or the internal project.
3. Your manager approves it in the app, normally within two days.

## What is covered

Meals while travelling are covered up to £35 a day and hotels up to £160 a night in London and £120 elsewhere. Anything above that needs a manager's approval before you book.

## Dates to remember

Training is on 24 February at 10:00 in the large meeting room. The last paper forms are accepted on Friday 27 February. Ask Priya Nair if you cannot make the training or have a claim that is still open.
"""),
    "minutes": ("write up the minutes of Tuesday's meeting", "Minutes: office move project meeting", """
**Date:** 13 January 2026, 10:00 to 10:45
**Present:** Dana Webb (chair), Sam Patel, Priya Nair, Helen Harlow
**Apologies:** Tom Reed

## Decisions

- The move takes place on Friday 19 March 2026.
- Crown Removals gets the job at £9,600 plus VAT.
- Staff work from home on the day of the move.

## Actions

| Action | Owner | Due |
|---|---|---|
| Sign the contract with Crown Removals | Dana Webb | 16 January |
| Order the line for the new office | Sam Patel | 20 January |
| Tell the bank and the insurer about the new address | Priya Nair | 2 March |

## Notes

The lease in Aldgate starts on 1 March, which gives three weeks to fit out the office. Sam needs two days for the network. Helen asked for the total to stay under £65,000, and Priya will report the figure every Friday.

The next meeting is on Tuesday 27 January at 10:00.
"""),
    "invoice": ("make an invoice for Kestrel Foods for the January design work", "Invoice 2026-014", """
**Invoice date:** 31 January 2026
**Due date:** 2 March 2026

**From:** Lumen Studio Ltd, 22 Mare Street, London E8 4RT. VAT number GB 412 7788 21
**To:** Kestrel Foods Ltd, 9 Dock Road, Hull HU1 2PP

| Item | Quantity | Unit price | Amount |
|---|---|---|---|
| Label design, three flavours | 3 | £800.00 | £2,400.00 |
| Print proofs | 2 | £120.00 | £240.00 |
| Photography, half a day | 1 | £450.00 | £450.00 |
| | | Subtotal | £3,090.00 |
| | | VAT at 20% | £618.00 |
| | | Total due | £3,708.00 |

Please pay by bank transfer to Lumen Studio Ltd, sort code 20-00-00, account 12345678, and use 2026-014 as the reference. Payment is due within 30 days of the invoice date. Questions about this invoice go to accounts@lumen.example.
"""),
    "invoice, total in the first column": ("create an invoice for the garden work at 5 Elm Road", "Invoice 88", """
**Date:** 6 May 2026

**From:** Greenway Gardens, 3 Mill Lane, York
**To:** Mrs J Okafor, 5 Elm Road, York

| Item | Hours | Rate | Amount |
|---|---|---|---|
| Hedge cutting | 6 | £28.00 | £168.00 |
| Lawn and beds | 4 | £28.00 | £112.00 |
| Subtotal | | | £280.00 |
| VAT at 20% | | | £56.00 |
| Total | | | £336.00 |

Please pay £336.00 within 14 days by bank transfer to Greenway Gardens, sort code 20-00-00, account 87654321.
"""),
    "contract": ("draft a simple contract for a freelance photographer", "Photography services agreement", """
This agreement is made on 3 February 2026 between Harlow & Reed LLP, 18 Farringdon Lane, London ("the Client"), and Noor Aziz, 7 Hill Street, London ("the Photographer").

## 1. The work

The Photographer will take portraits of the Client's 40 staff at the Client's office on 24 March 2026 and deliver the edited pictures by 7 April 2026.

## 2. Payment

The Client will pay £1,850 in total: £500 on signing and £1,350 within 14 days of delivery. Travel in London is included.

## 3. Rights

The Client may use the pictures on its website, in proposals and in the press without limit in time. The Photographer keeps the copyright and may show up to five pictures in a portfolio, with the consent of the person shown.

## 4. Cancelling

Either party may cancel in writing. If the Client cancels less than seven days before the day of the work, the first payment is not returned.

## 5. Law

The law of England and Wales applies to this agreement.

## Signatures

| For the Client | The Photographer |
|---|---|
| Name: | Name: |
| Signature: | Signature: |
| Date: | Date: |
"""),
    "quarter report": ("write a report on our third quarter sales from sales.xlsx", "Third quarter sales report", """
2 October 2026

## Summary

Sales in the third quarter of 2026 were £4.2m, 9% higher than a year before. Cloud contracts brought two thirds of the growth. We recommend moving two people from the hardware team to cloud before the end of the year.

## Sales by product

| Product | Q3 2025 (£m) | Q3 2026 (£m) | Change |
|---|---|---|---|
| Cloud | 1.30 | 1.55 | 19% |
| Support | 1.20 | 1.30 | 8% |
| Hardware | 1.35 | 1.35 | 0% |
| Total | 3.85 | 4.20 | 9% |

Source: sales.xlsx, sheet Orders, as of 1 October 2026.

Cloud grew because 14 customers moved from yearly to three-year contracts (sales.xlsx, sheet Contracts). Hardware stood still for the third quarter in a row.

## What could change this

Two large cloud renewals are due in November. If both are lost, growth for the full year falls from 8% to 5% (own calculation from sheet Renewals).

## Next steps

- Head of sales to name the two people who move by 16 October.
- Finance to report on the two renewals every Friday until they are signed.
"""),
    "interim report": ("write a short interim report on the cost review", "Harbourline cost review: interim report", """
# Interim report

14 March 2026

## Summary

Harbourline can save £410,000 a year, about 6% of what it spends with suppliers. Most of it comes from three contracts that end this year.

## What we found

### Freight

Freight costs £2.1m a year and is split across nine carriers. Moving to three would save £230,000 a year (estimate from the carriers' own price lists, February 2026).

### Packaging

Packaging costs £1.4m a year. The two plants pay different prices for the same boxes, and one price for both would save £120,000 a year (supplier invoices, 2025).

### Cleaning and security

These contracts end in June. A joint tender would save about £60,000 a year (estimate based on the last tender).

## Next steps

- Agree the list of carriers by 28 March, owner: Lina Farouk.
- Start the joint tender by 7 April, owner: Omar Said.
- Final report on 30 April.
"""),
    "notice": ("make a notice for the lift being out of order next week", "The lift is closed from Monday 9 to Wednesday 11 February", """
The lift in the main entrance will be closed for repairs from 8:00 on Monday 9 February to 18:00 on Wednesday 11 February 2026.

## Getting around

- Please use the stairs, or the lift at the back entrance on Leman Street. The back entrance is open from 7:30 to 19:00 and the code has not changed.
- If you cannot use the stairs, call reception on extension 100 and we will meet you at the back entrance.
- Deliveries for floors two to five go to the loading bay. The caretaker brings them up twice a day, at 11:00 and at 15:30.

## Questions

Call the building manager, Rosa Lind, on 020 7946 0155. We are sorry for the trouble and will put up a new notice if the work ends early.
"""),
    "form": ("make a holiday request form", "Holiday request form", """
Fill in this form and give it to your manager at least four weeks before the first day.

| Your details | |
|---|---|
| Full name | |
| Department | |
| Manager | |
| First day of leave | |
| Last day of leave | |
| Number of working days | |

Type of leave: ☐ holiday ☐ unpaid leave ☐ other

Signature: ______________________  Date: ______________

**For the manager**

☐ Approved ☐ Not approved

Signature: ______________________  Date: ______________
"""),
    "proposal": ("write a proposal for Kestrel Foods to redesign their website", "Website redesign for Kestrel Foods", """
9 February 2026

## Summary

Kestrel Foods loses orders because its shop does not work well on a phone. We propose a new shop in ten weeks for a fixed price of £24,000.

## Scope

- A new design for the home, product, basket and payment pages.
- All 140 products moved from the old shop.
- Two hours of training for your team.

Texts and new photographs are not included.

## Timeline

| Phase | Weeks | Result |
|---|---|---|
| Design | 1 to 3 | Pages you can click through |
| Build | 4 to 8 | A working shop on a test address |
| Launch | 9 to 10 | The new shop is live |

## Price

| Item | Price |
|---|---|
| Design | £8,000 |
| Build | £13,000 |
| Launch and training | £3,000 |
| Total | £24,000 |

The price does not include VAT. Half is due at the start and half at the launch.

## Next steps

Sign and return this proposal by 27 February and we start on 9 March.
"""),
    "plan": ("write a plan for the day of the office move", "Plan for the day of the move", """
This plan covers Friday 19 March 2026, from the last crate in Farringdon to the first login in Aldgate. Its goal is 40 desks that work by 17:00. Dana Webb runs the day.

## Schedule

| Time | What | Who |
|---|---|---|
| 07:30 | Movers arrive in Farringdon | Dana Webb |
| 08:00 | Network cabinet is switched off | Sam Patel |
| 11:00 | First van unloads in Aldgate | Crown Removals |
| 14:00 | Network and printers are tested | Sam Patel |
| 17:00 | Walk through all desks | Dana Webb |

## If something goes wrong

- The van is late: the second van goes first, since it holds the desks.
- The line in Aldgate does not work: Sam has two mobile routers, good for 40 people for a day.
- Someone is hurt: the first aid box is in the kitchen, and Priya Nair is the first aider.

## After the move

The Farringdon office is cleaned on Monday 22 March and the keys go back on 31 March.
"""),
    "Arabic letter": ("اكتب خطاب إلى المالك لإنهاء عقد الإيجار", None, """
شركة النور للاستشارات
١٨ شارع التحرير، القاهرة

١٢ يناير ٢٠٢٦

السيد/ أحمد منصور
شركة منصور لإدارة العقارات

**الموضوع: إنهاء عقد إيجار المكتب**

السيد الأستاذ أحمد منصور،

تحية طيبة وبعد،

نكتب إليكم لإنهاء عقد إيجار الدور الثاني في ١٨ شارع التحرير. وفقًا للبند السابع نمنحكم إشعارًا مدته ثلاثة أشهر، وبذلك ينتهي العقد في ١٢ أبريل ٢٠٢٦.

سنخلي المكتب يوم الخميس ١٩ مارس ونسلم المفاتيح يوم الثلاثاء ٣١ مارس. الإيجار الشهري وقدره ٤٥٬٠٠٠ جنيه مدفوع حتى نهاية العقد، ونرجو رد مبلغ التأمين وقدره ٩٠٬٠٠٠ جنيه خلال ٢٨ يومًا من التسليم.

نشكركم على تعاونكم معنا طوال السنوات العشر الماضية وعلى سرعة استجابتكم لكل طلب صيانة تقدمنا به.

نرجو إبلاغنا قبل ٣٠ يناير باليوم المناسب لمعاينة المكتب. يمكنكم التواصل مع مديرة المكتب دانا يوسف على الرقم ٠١٠٠٥٥٥٠١١٢.

وتفضلوا بقبول فائق الاحترام،

هالة النجار
المدير العام
"""),
    "Arabic memo": ("اكتب مذكرة لكل الموظفين عن انتقال المكتب", "مذكرة: انتقال المكتب إلى ألدغيت", """
# مذكرة

**إلى:** جميع الموظفين
**من:** دانا ويب، مديرة المكتب
**التاريخ:** ١٢ يناير ٢٠٢٦
**الموضوع:** انتقال المكتب إلى ألدغيت

ينتقل المكتب إلى ألدغيت يوم الجمعة ١٩ مارس. آخر يوم عمل في فارينغدون هو الخميس ١٨ مارس، ويفتح المكتب الجديد يوم الاثنين ٢٢ مارس الساعة ٩ صباحًا.

## المطلوب منك

- جهّز مكتبك قبل الساعة ٥ مساء يوم الخميس ١٨ مارس.
- اكتب اسمك ورقم مكتبك الجديد على كل صندوق.
- خذ الحاسوب المحمول وأغراضك الشخصية معك إلى البيت.
- اعمل من المنزل يوم الجمعة ١٩ مارس.

## ما لا يتغير

رقم هاتفك وبريدك الإلكتروني وساعات العمل كما هي. المكتب الجديد على بعد أربع دقائق من محطة ألدغيت إيست وفيه ٤٤ مكتبًا وغرفتا اجتماعات ومطبخ.

## للأسئلة

أسئلة التعبئة إلى دانا ويب، وأسئلة الحواسيب إلى سام باتيل.
"""),
    "Arabic report": ("اكتب تقرير عن مبيعات الربع الثالث", "تقرير مبيعات الربع الثالث", """
٢ أكتوبر ٢٠٢٦

## الملخص

بلغت المبيعات ٤٫٢ مليون جنيه في الربع الثالث، بزيادة ٩٪ عن العام السابق. جاء ثلثا النمو من عقود الخدمات السحابية.

## المبيعات حسب المنتج

| المنتج | الربع الثالث ٢٠٢٥ | الربع الثالث ٢٠٢٦ | التغير |
|---|---|---|---|
| السحابة | 1.30 | 1.55 | 19% |
| الدعم | 1.20 | 1.30 | 8% |
| الأجهزة | 1.35 | 1.35 | 0% |
| الإجمالي | 3.85 | 4.20 | 9% |

المصدر: ملف المبيعات، ١ أكتوبر ٢٠٢٦.

## الخطوات التالية

- يحدد مدير المبيعات الموظفين المنقولين قبل ١٦ أكتوبر.
- ترسل المالية تقريرًا عن التجديدات كل يوم جمعة.
"""),
    "Arabic invoice": ("اعمل فاتورة لشركة كيان عن أعمال التصميم", "فاتورة رقم ٢٠٢٦-٠١٤", """
**التاريخ:** ٣١ يناير ٢٠٢٦
**من:** استوديو لومن، ٢٢ شارع النيل، الجيزة
**إلى:** شركة كيان، ٩ شارع الميناء، الإسكندرية

| البند | الكمية | سعر الوحدة | المبلغ |
|---|---|---|---|
| تصميم الملصقات | 3 | 800.00 | 2,400.00 |
| نماذج الطباعة | 2 | 120.00 | 240.00 |
| | | المجموع الفرعي | 2,640.00 |
| | | ضريبة القيمة المضافة 14% | 369.60 |
| | | الإجمالي المستحق | 3,009.60 |

يرجى السداد خلال ٣٠ يومًا بتحويل بنكي مع ذكر رقم الفاتورة.
"""),
    "Arabic form": ("اعمل نموذج طلب إجازة", "نموذج طلب إجازة", """
املأ النموذج وسلمه إلى مديرك قبل أول يوم بأربعة أسابيع على الأقل.

| البيان | |
|---|---|
| الاسم الكامل | |
| القسم | |
| أول يوم | |
| آخر يوم | |

التوقيع: ______________________  التاريخ: ______________
"""),
    "Arabic CV": ("اكتب سيرتي الذاتية", None, """
# دانا يوسف

القاهرة | ٠١٠٠٥٥٥٠١١٢ | dana@example.com

## نبذة

مديرة مكتب بخبرة اثني عشر عامًا في الشركات المهنية، أدارت مكاتب وموردين وفرقًا حتى تسعة أشخاص.

## الخبرة

### مديرة مكتب، شركة النور

٢٠١٩ حتى الآن

- خفضت تكلفة الموردين بنسبة ١٤٪ خلال عامين.
- قادت انتقال ٤٠ موظفًا إلى مكتب جديد في عطلة نهاية أسبوع واحدة.

## التعليم

بكالوريوس إدارة أعمال، جامعة القاهرة، ٢٠١٣
"""),
    "thank you letter": ("write a letter to Tom to thank him for the move", None, """
12 January 2026

Hello Tom,

Thank you for the weekend you gave to our move. The office was ready on Monday because of you and your team. The network came up at once and nobody lost a file, which is more than we had hoped for.

We would like to take you and your team to lunch on Friday 6 February at one, and there is a small gift waiting for you at reception. If that day does not suit you, please choose any other Friday in February and we will move the table. The best time to reach me is before noon.

Everyone here asked me to pass on their thanks, and Helen in particular says that she has never seen a calmer move in thirty years of work. We hope to work with you again when the second floor is done.

Warm wishes,

Dana
"""),
    "job description": ("write a job description for an office manager", "Office manager", """
Harlow & Reed is a law firm of 40 people in Aldgate. The office manager keeps the office running and leads a team of two.

## What you will do

- Look after suppliers, from cleaning to coffee.
- Plan desks, moves and small repairs.
- Keep the budget of the office and report on it each month.
- Welcome new people on their first day and show them how things work.

## What we look for

- Three years in a similar job.
- Clear writing and a calm manner on a busy day.
- Good with spreadsheets.

## What we offer

A salary of £38,000 to £42,000, 27 days of holiday and a pension. You can work from home one day a week. We answer every application within two weeks.

## How to apply

Send your CV and a short note to jobs@harlow.example by 30 January 2026.
"""),
    "guide": ("write a short guide to setting up the new phones", "How to set up your new phone", """
Charge the phone, put in your card and sign in with your work e-mail. It takes about ten minutes.

1. Hold the side button until the logo shows.
2. Choose your language and the office network.
3. Sign in with your work e-mail and the code from the text message.
4. Open Settings and turn on updates.

## If it does not work

If the code does not come, wait five minutes and ask for a new one. If the phone does not find the network, stand near reception and try again. The help desk is open from 8:00 to 18:00 on extension 200, and you can bring the phone to Sam Patel at any time of the day. Keep the old phone until the new one has made a first call, then hand it in at reception so that we can wipe it.
"""),
}
