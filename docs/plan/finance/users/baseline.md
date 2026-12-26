# Six users on today's app

The base commit `07d36e7c6`, an agent as the person, another as the model, a third as the reader. Not a live run.

| User | Finished | Would send it | Use it again | Mark by the person | Minutes | Mark by the reader |
|---|---|---|---|---|---|---|
| credit fund analyst, one-page quarterly note | yes | yes | yes | 8 | 30 | 7.8 for the note, 7.5 with the replies |
| accountant in Egypt, bank reconciliation in Arabic, then journal entries | yes | after about ten minutes of their own work | yes | 7 | 17 | 7 for the workbook, 6.5 with the replies |
| planner in Czechia, monthly slides and workbook like October's | yes | after five minutes of their own work | yes | 8 | 33 | 8.4 for the slides, 8.4 for the workbook |
| landlord of a few flats, who has paid the rent | yes | after rubbing out two lines, two minutes | yes | 8 | 17, six of them the test tool's | 7: the three replies about 9 each, held down by the PDF nobody asked for |
| bookkeeper of a joinery in France, the bank's cash forecast form | yes | yes | yes | 8 | 37 | 8: every figure right, the bank's comment box broken |
| equity analyst, keyboard only, a colleague's faulty model and a one-page note | yes | after changes | yes | 7 | 31 | 8.3: note 8.4, workbook 8.2; both model errors and the false premise found |

## What went wrong

1. The permission question wasn't noticed and ran out after five minutes. The finished note was not saved. (desktop, G1)
2. The question doesn't say which file changes; the details are code. (G1)
3. A question about the app's own page preview. (A4, G1)
4. "How much can EBITDA fall before they break the covenant" was taken for a software bug, because of the word "break". The reply then spoke of tests and word counts and asked the same question twice. (A1)
5. Reading the layout of last quarter's note was refused, so the new note got a design of its own. (A4)

The reader found every figure right. What kept the note from a 9:

6. The limit falls to 3.75x next June and today's 4.18x would break it. That stood at the foot, not beside the answer or in the actions. (E1)
7. "EBITDA can fall 1.7%" doesn't say that the add-back falls with it. (E1)
8. 4.18x can't be rebuilt from the page. (E1)
9. Three action lines are too short to understand. (E1)

The test tool made the person wait 50 minutes for five files to open. That time is taken off, and the tool is mended.

The accountant's session:

10. A figure that stands in the October file was told as "not in your files". It made them doubt the whole workbook. The check had been given only the new workbook, not the October one. (A2)
11. A strange second file, "nothing to store in ...", appeared twice; a click on it said it was deleted. The app takes the sentence "Saved: nothing to store in X.xlsx" for the name of a file. (A3)
12. Giving the second sheet the look of the first failed after two minutes and a permission question in English with a path in it: scripts on Office files are refused and the edit tool can't set a fill or a sheet's direction. (A4, A3)
13. "failed" and "Deleted" in red beside the name of their own file, although nothing was lost. (G1)
14. "Building the model" for a bank reconciliation. (G1)
15. Two files with the same name in Downloads, one with (2). (G1)

The reader found every figure right and all four traps caught. What cost the marks: the second sheet doesn't look like the first (12), and the file never says that both balances meet at 1,188,235.65 once the cheque is settled; that stood only in the chat. (E1)

The planner's session:

16. A second question sent while the app was still at work: the finished reply disappeared, came back with the new answer inside, then a third time. The page jumped with it. (G1)
17. After the work had ended the text moved by itself, 374 and 143 px, and a click meant for "Open in Excel" landed on thumbs down. (G1)
18. The first line of their own trial balance was told as "not in your files", in a raw row with | signs. The same cause as 10. (A2)
19. "A figure could not be traced" and "checks fail" without saying which; the workbook's own checks were all OK. (S1, G1)
20. Renaming one line in the workbook gave #N/A: the budget was looked up by name, not by account number. (S1)
21. "No slide file was made. Ask again", twice, after they had asked to leave the slides alone. (G1)
22. Files nobody asked for: "nothing to store", `restyled_tmp.pdf`, an empty Word file named after their own message. (A3, G1)
23. The new sheet came without the look of the others, as with 12. (A3)

The reader found every figure right. What kept the files from a 9:

24. The last slide repeats the differences and gives no cause; the files hold none, and only the chat said so. (E1)
25. What October's slide had announced, two export orders moved to November, isn't answered. (E1)
26. Rounded figures on a slide don't add up in sight, and nothing says why. (E1)
27. One formula reads the first of four correction rows, so December would break it. (E1)

About the tool: for people with a zoomed screen the clicks landed beside what the picture showed (0.8 of the place at zoom 1.25). The landlord's five dead presses on "sign in" and the first lost day come from that, not from meshpool; they don't count as a fault or as time. It is mended in ff1d26c03 (U0); every later user starts from there. The planner's wrong click in 17 is meshpool's: the page moved 143 px, exactly the distance between the two places.

The landlord's session:

28. A text to paste into an email held sentences meant for the person ("you can paste this in", "change that line before you send it"). (E1)
29. The last column of a table ran off the edge of the reply. (G1)
30. "No spending limit is set" and small dollar figures: four users in a row asked what they are paying. (G1)
31. A PDF nobody asked for, made from the reply and named after their message; the app had told the model "this message asks for a PDF". The same as the Word file in 22. (A1)

A third user, the joiner's bookkeeper, saw "not in your files" too, but for another reason than in 10 and 18: the check had read the order book, turned down the whole row because of a tax rate in it that stands in no file, and the app then named the right figure beside it. The verdict is per figure now. (A2)

The bookkeeper's session:

32. The comment in the bank's yellow box took three tries: one sentence, then cut off, then readable, but the box is no longer one yellow box. The tools can't wrap text. (A3)
33. A question in English whether meshpool may write its own scratch file; no answer in time, eight minutes for a small wish. (A4)
34. After the person had rounded a figure in the form, the next answer still gave the old one. (A2)
35. "Nothing to store in ..." under nearly every answer, as in 22; three users of five. (A3)

The equity analyst's session:

36. Three false lines "Correction from the workbook" under a text for compliance; after their complaint three more, under the text they were to send. "I nearly gave up." The same fault as in earlier sessions. (A2)
37. The list they were reading vanished when their second question was taken up, and came back further down. (G1)
38. A step says "Changed" of the colleague's file, of which only a copy was saved. (A3)
39. Keyboard: a new chat doesn't put the cursor in the message box, no key leads there from the text, about 25 Tabs. (G1)
40. "Nothing to store in ...", four users of six. (A3)
41. New sheets in somebody's workbook don't take over its look; "meshpool" stands as author of the comments. (A3)

## The six together

All six finished without help and nobody lost work. Their own marks: 8, 7, 8, 8, 8, 7, on average 7.7. The readers' marks: 7.8, 7, 8.4, 7, 8 and 8.3, on average 7.75. The bar for the last round is an average of 8 and none under 6. This is today's app; none of the branches is in it.

What several of them met: file cards for files that don't exist (four of six), and lines of meshpool's own that call right figures wrong. Both cost trust, though the figures in the files were right.
