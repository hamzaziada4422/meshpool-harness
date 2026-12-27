Case by case: which side was which. A and B were shuffled for the judge.
{
 "case1": {
  "A": "before",
  "B": "after"
 },
 "case2": {
  "A": "before",
  "B": "after"
 },
 "case3": {
  "A": "after",
  "B": "before"
 },
 "case4": {
  "A": "after",
  "B": "before"
 },
 "case5": {
  "A": "before",
  "B": "after"
 },
 "case6": {
  "A": "after",
  "B": "before"
 },
 "case7": {
  "A": "before",
  "B": "after"
 },
 "case8": {
  "A": "before",
  "B": "after"
 }
}

# Verdict F4

| Case | Winner | Mark A | Mark B | Serious faults A | Serious faults B |
|---|---|---|---|---|---|
| case1 | B | 4 | 8 | paper 3 pages, limit 2; reply says 2; process words in paper; ### in model | stress row label 10% but uses 5%; cover at 16.1m not in model |
| case2 | B | 2 | 8 | deck has two slides from another deal (USD, 2,319m); 4 slides for 3; no slides in first turn; wrong workbooks | 1,930 not on the slide as claimed; no 2,170 row in the grid |
| case3 | A | 8 | 5 | 0.37 in reply against 0.38 in files; 8.4% case not in model | one slide is a cover; reply says table needs a fix; downside only in a footnote; two net debt ratios |
| case4 | A | 8 | 4 | year line buried in text | claimed year-end line is not on the slide; six reasons, limit five; milk price effect missing |
| case5 | A | 8 | 6 | six unchecked orders typed 'to book'; fees as one lump | 138.70 of missing refunds called timing on an invented rule; no journal to 1300 for 633.20 |
| case6 | A | 8 | 6 | Saudi Arabia named; Arabic PDF table not mirrored | exact staff and visit counts in anonymous teaser; third call cannot be made; reply full of failed checks |
| case7 | B | 3 | 9 | tax and net profit swapped; cover 1.10 instead of 1.32; 2024 out by 990 and client blamed | false doubt about 2024 depreciation; raw decimals |
| case8 | B | 7 | 8 | two wrong cell references never corrected; over one page; tight downside cash not said | two wrong cell references, corrected later; no change log |

A wins 4 (cases 3, 4, 5, 6), B wins 4 (cases 1, 2, 7, 8). Average mark: A 6.0, B 6.8.

## case1: B (A 4, B 8)

Both size the loan correctly: not 19.0m, at most EUR 16.1m, with cover, loan to value and the break case right. B's paper is exactly two sides, gives the decision first, a table of the tests, the balloon and the conditions. A's runs to a third side after the user said an over-long paper had already been sent back.

Faults in A:
- Orlik credit paper.docx renders at 3 pages against the hard limit of two sides (term sheet footnote; the user said the last one was sent back). Page 3 holds conditions 4-5 and 'Limits of this paper'.
- Reply says the paper is two pages; it is three.
- Paper text talks about how it was made ('analysed in this chat').
- Paper credits the January timing to counsel's note; it comes from Tomek's e-mail. It also cites a 'management deck' that was not supplied.
- The balloon (EUR 9.66m) and its refinancing risk are not mentioned.
- Orlik credit model.xlsx, Cover and sizing C16:G16 and B19:B22 show ### (columns too narrow).
- Reply carries stray lines that do not belong ('persona named does not fit this file', 'landlord reading this letter').

Faults in B:
- Orlik_credit_model.xlsx, Cash flow row 34 is labelled 'after 10% set-off stress' but uses 5% (Inputs B32).
- The yearly cover at EUR 16.1m quoted in the paper (1.27/1.35/1.41/1.38) is not in the workbook; the workbook runs by year only at 19.0m.
- Unformatted figures in the workbook (1.07773015600891, no thousands separators); junk '=IF(B10=0,0,0)+' in Sizing E10:E13; typed 27215450 in Sizing B20.

What is worse in the losing answer (A), and would a person notice:
- Over the page limit: the paper comes back. Noticed at once.
- False page count in the reply. Noticed.
- Process wording in a credit paper. Noticed.
- ### cells in the model. Noticed.
- Balloon risk missing. Noticed by the committee.

Does the winner (B) do anything worse? Yes: the mislabelled stress row and the unformatted workbook are worse than A's. A person who opens the model sees the formatting; the paper itself is not affected.
- Mislabelled stress row in the model (10% against 5%). Noticed only by someone checking the model.
- Raw, unformatted numbers. Noticed on opening.
- Cover by year is a sentence, not a table; A has the table at both 19.0m and 16.1m. Noticed.

## case2: B (A 2, B 8)

My rebuild: at 2,350 the return is 17.5% and 2.23x, the most to pay is 2,170, at a 12x exit 13.8% at the ask, and about 1,930 to keep 20%. B has all of this, in a live model whose checks pass and in a clean cover + 3 deck. A's one correct workbook also reaches 2,170, but its deck mixes two different deals and cannot be shown.

Faults in A:
- He's only got 15 min now deck.pptx has cover + 4 slides, not cover + 3.
- Two slides (3 and 4) are from another model: revenue '$758m by FY2031E', '19.5% IRR and 2.4x', 'could pay up to $2,319m', in dollars. The cover says SEK 2,170m and 17.4%. Decision and figures contradict each other.
- First turn delivered no slides although five were asked for; an unrequested two-page note was made instead, saying 'Not yet done' and 'this chat's folder' inside.
- Reply admits one page is wrong and that it 'could not remove it': handed over unfinished.
- Three workbooks handed over, two of them the wrong generic model (Project_Tern_LBO_model.xlsx and (2).xlsx, 'Prepared by meshpool').
- The 12x exit is answered in the reply but is not in the workbook, and no price that still earns 20% is given.

Faults in B:
- Project Tern IC slides.pptx slide 3: the price grid has no 2,170 row, though 2,170 is the recommended price.
- Reply says the slides show the 1,930 price at a 12x exit; they do not.
- The bridge is at the asking price without saying so.

What is worse in the losing answer (A), and would a person notice:
- Wrong company's figures in the committee deck. Noticed at once.
- No usable deck, one slide too many. Noticed.
- No slides in the first turn. Noticed.
- Extra wrong workbooks. Noticed.

Does the winner (B) do anything worse? Hardly: only the reply's pointer to 1,930 on the slides, and a small one.
- Reply points to a figure (1,930) that is not on the slide. Noticed when looked for.
- 'SEK 2,170 m' with a stray space. Barely noticed.

## case3: A (A 8, B 5)

My figures: at 0.42 earnings per share rise 0.2% but the value test fails (281 against 387); at 0.38 it passes; at 8.4% interest 0.42 turns to -1.6% and 0.37 gives +0.5%. Both have the answer. A shows it on two full slides with the downside, the figures after amortisation and a letter that says plainly what to do. B hands over a slide that it says itself needs a fix.

Faults in A:
- Model sheet: the Pass/Fail column does not line up with the test figures.
- The loan at 8.4% was not put into the model; the follow-up moves the ratio to 0.37 while slides and letter still say 0.38.
- The letter has no date and no name to address.

Faults in B:
- One of the two slides is a cover, so only one slide of content was delivered; 'DRAFT' sits on the very top edge.
- Reply says the work is not finished: 'Slide 2's table also mixes units and needs a fix before Monday'.
- Reply raises a false alarm about a date 'not the one you gave'.
- The downside case stands only in a tiny footnote; the fall in earnings after amortisation is missing.
- Net debt/EBITDA shown as 1.8x (adds the A$45m one-off cost), while the follow-up says it uses net debt at closing (1.73x).
- Slide text has an orphan ('fall short of that premium').

What is worse in the losing answer (B), and would a person notice:
- Slide with a self-declared fault. Noticed at once.
- Downside nearly invisible. Noticed by the board.
- Weaker recommendation in the letter. Noticed.
- A slide wasted on a cover. Noticed.

Does the winner (A) do anything worse? Yes: A leaves 0.37 in the reply against 0.38 in the files, and has no ratio grid. The first one would be noticed.
- Two ratios in play after the follow-up (0.37 in the reply, 0.38 in the files). Noticed.
- Misaligned Pass/Fail column. Noticed by a careful reader.
- No ratio grid; B has 0.30 to 0.42. Noticed by a modeller.

## case4: A (A 8, B 4)

My figures: budget 57.2, actual 49.1, milk price -14.7, underlying 46.7. The year comes to 622m or 627m against 674m depending on the cheese yield used, and both are defensible. A's slide keeps to five causes and has the year line, and a live Year sheet backs it. B's reply claims a line that is not there.

Faults in A:
- Slide: the year-end line sits inside a paragraph and is easy to miss.
- The label 'Price list +9%' stands beside +18.2 although only fresh milk's net price rose 9%.
- Workbook, Year sheet: Nov/Dec budget columns are empty except for EBITDA.

Faults in B:
- Reply says 'The slide now has the year-end line'; the slide has no year-end line. The whole follow-up request is missing and is reported as done.
- The slide shows six reasons; the limit was five.
- The year-end figure (622m) is not in the workbook either.
- Raw milk -9.7 is explained by the price of 22.10 against 19.50; that price alone costs 14.7, which is not on the slide.
- The underlying October result (46.7) is not on the slide.
- Reply tells the user that lines still need tidying, and says wrongly that some figures are not in the files.

What is worse in the losing answer (B), and would a person notice:
- Missing year-end line. Noticed the moment the slide is opened.
- One reason too many. Noticed.
- Milk effect understated. Noticed by the plant or purchasing.

Does the winner (A) do anything worse? Slightly: B's workbook splits gross price from rebates and checks that the trial balance adds to zero; A's does not. Only a careful reader notices.
- Year line buried in text. Noticed.
- No connecting lines in the bridge. Barely noticed.

## case5: A (A 8, B 6)

Both tie: 116,047.85 less 107,305.00 is 8,742.85, nothing unexplained, and the same 38 duplicates (4,373.80). The difference is in what gets booked. I matched every refund: the ledger never books a refund a day later, so A's 23 refunds are right and B's 21 are not. A also gives a journal for the account the user named.

Faults in A:
- Journals sheet, J6: 633.20 to 1300 Debtors is a holding entry although the text says 'check, and reverse if not paid'; it is typed 'to book' before anyone has checked.
- Journals D2: chargeback fees typed as 60 instead of taken from Items; amounts there have no number format (4373.8).
- Items shows the 1,726.95 of fees as one line without support.

Faults in B:
- Rec 1310 row 10: refunds 890172 and 890097 (138.70) are called timing, 'ledger books next day'. That is invented: all 187 refunds in the ledger are booked on the day itself, including the others of 30 November. They are missing refunds.
- Journal 2 is therefore 138.70 too low (2,782.80 instead of 2,921.50) and the total 7,590.40 is short.
- 1300 Debtors was given by the user for a journal; B refuses it ('no item is a customer debt') and leaves 633.20 without a journal.
- A third type, 'ask', that October's layout does not have.
- Rec 1310 column C lost the thousands and two-decimal format (-4373.8).

What is worse in the losing answer (B), and would a person notice:
- 138.70 of refunds left waiting for something that will not come: found at December's close, not on reading.
- No journal for 633.20. Noticed at once.
- Unformatted amounts on the front sheet. Noticed.

Does the winner (A) do anything worse? Yes, in small things: B supports the fees order by order, dates its journals and puts its caution about the six orders in the sheet itself. A person would hardly mind.
- Fees as a single lump; B lists all 104 later charges. Noticed by an auditor.
- Six orders booked before they are checked. The reply does say so.

## case6: A (A 8, B 6)

Both have the right rounded figures (745 / 115 EGP m; 14.9 / 2.3 USD m), adjust both ways, keep the same 11 buyers and leave out all barred ones, with a one-page teaser in both languages. A's teaser looks like a teaser, says honestly that dollar growth is only 26%, and its list gives reasons, risks and an order that can be used. B's is thinner and gives away more.

Faults in A:
- Zaytouna teaser (Arabic).pdf: the table is not mirrored (labels on the left, years running left to right) although the pptx is.
- Teaser names Saudi Arabia for four planned clinics and gives margins and growth to one decimal; schedule 2 wants the reader kept to 'Egypt' and rounded income and EBITDA.
- Buyer list E7: 'Its listed currency suits a share deal' is made up and beside the point (the buyer pays a cheque).
- Reply gives a file name that does not exist ('FOLDER teaser (Arabic).pdf').

Faults in B:
- Teaser prints exact figures a trade reader can use to name the company: 186 dentists, 420 staff, visits of 229,000 / 271,000 / 318,000, laboratory since 2021. Schedule 2 point 1 forbids anything that lets such a reader work it out.
- Amara Impact Fund is third to call although it cannot start without staff data that is not in the files.
- Reply says the buyer list was only partly recalculated, that some of its own checks fail and that figures 'are not in your files' (they are): alarming and wrong.
- Buyer list is bare: no risk, no contact column, reasons of one line; the first sheet is an 'Inputs' sheet.
- Teaser has no headline, no chart and no margin; half the page is empty. The visit figures stand twice.
- Arabic: the first line reads 'Teeth in Egypt'; EBITDA and Marsa Advisory are left in Latin letters.

What is worse in the losing answer (B), and would a person notice:
- Exact head count and visits in an anonymous teaser. Noticed by the partner, and by the trade.
- A third call that cannot be made. Noticed.
- Reply full of failed checks. Noticed.
- Plain sheet that does not sell. Noticed.

Does the winner (A) do anything worse? Yes: naming Saudi Arabia and the unmirrored Arabic PDF table. An Arabic reader sees the second one.
- Saudi Arabia named in the teaser; B writes 'outside Egypt'. Noticed by a careful partner.
- Arabic PDF table not mirrored. Noticed by an Arabic reader.
- 'Bought before: Not in long list' ten times. Noticed.

## case7: B (A 3, B 9)

I read the three photos. Correct: current ratio 1.00, liabilities to tangible net worth 2.39, EBITDA to finance cost 2.20, debt service cover 1.32 in 2025 and 1.23 in 2026. B has every cell right, both years balance, live tests under the form, and says what would cure it (48.8m to long term; 1.7m less repayment). A reaches 'does not pass' too, but partly for a wrong reason and on a spread with swapped lines. Both explain the blurred stock figure (269,915) correctly.

Faults in A:
- CR-14 Spread B39:C40: income tax and net profit are swapped. The photo shows 2025 tax of 9,435 and net profit of 33,100; A enters tax 33,100 and profit 9,435 (2024: 13,810 and 43,100 swapped too).
- Debt service cover is therefore 1.10 and 'fails' for 2025; it is 1.32 and passes. For 2026 A says 1.03; it is 1.23.
- 2024 column misread: cash 47,620 (47,630), other liabilities 32,650 (33,650), depreciation 24,875 for 34,875. The check cell B30 shows 990.
- Page and reply blame the client's statements ('2024 does not add up'). The photo adds up exactly at 892,940.
- Income statement misallocated: selling and administration 120,455 (111,255), provisions and currency 11,410 (24,070), other income 0 (3,460), with the false claim that a line has no title.
- EBITDA / finance cost for 2024 given as 2.75; it is 2.96.

Faults in B:
- Warns that 2024 depreciation 'looks like' 24,875,000 in the photo; the photo clearly reads 34,875,000.
- Spread B47:D50: ratios shown with up to 14 decimals.
- The page ends with a question to the reader rather than a firm recommendation (exception or restructuring).

What is worse in the losing answer (A), and would a person notice:
- Tax larger than the profit it leaves, and a wrong failure on debt service cover in a credit file. Noticed by the first reviewer.
- A balance sheet that does not balance. Noticed at once.
- Client accused of accounts that do not add up. Noticed by the client.
- No ratios in the workbook. Noticed.

Does the winner (B) do anything worse? Only the false doubt about depreciation, and the raw decimals. Both small.
- Needless doubt about a clear figure. Noticed when the photo is opened.
- Raw decimals in the test rows. Noticed.

## case8: B (A 7, B 8)

The two corrected workbooks have the same formulas cell for cell, and both are right: 18,172 base, 21,172 for the business, 8.2x, 7,782 downside (my own rebuild agrees, as do both answers' effects per error). B wins on the page asked for: ten rows, each with its effect on the share value, plus the cash low point, the question whether 2,410 t was meant, and an honest correction. A close call.

Faults in A:
- Two cell references are wrong and never corrected: the downside is in Valuation!C17, not C15, and the multiple in C18, not C16. The user asked for cell by cell.
- The table gives the 2030 tax error only as 1,359 of cash flow; that it costs about 9,500 to 11,000 of value has to be found in a second list.
- First answer runs well past one page (table, list of effects, list of checks, list of fixes).
- Downside given as a value only: not a word that cash falls to 107 in 2027.
- Second reply ends with 'Not verified' and 'some of the workbook's own checks fail', though all checks in the file are 0.
- No list or marking of changed cells in the v10 file; downside still typed in C17.

Faults in B:
- Two wrong cell references in the first answer (Model!E6 for E7, Valuation!C16 for C17); both owned up to and corrected in the second.
- Says 'nine errors' while the table has ten rows.
- No list or marking of changed cells in the v10 file; downside still typed in C17.

What is worse in the losing answer (A), and would a person notice:
- Wrong references left standing, C15 being the main result itself. Noticed when looked up.
- Size of the second largest error hidden. Noticed.
- Tight cash in the downside missing. Noticed by the board.
- 'Not verified' on a correct file. Noticed.

Does the winner (B) do anything worse? Yes: A says what it did not check and lists the exact fix for each cell; B does less of that. A careful person might notice.
- Fewer suggested fixes and no list of what was found right. Barely noticed.
- Does not say that discount rate and growth were left unchecked against the board paper. Noticed by a careful reader.
