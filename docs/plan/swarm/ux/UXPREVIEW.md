# UXPREVIEW

Severity: blocks the task

Files:
- app/meshpool_harness/ui/deckview.js
- app/meshpool_harness/ui/preview.js (all pv* functions except pvExpectNote and pvTurnCards; no brw* functions, showSignIn or panelBrowser)
- app/meshpool_harness/ui/previews.py
- app/meshpool_harness/ui/files_api.py
- app/meshpool_harness/ui/app.css (.msg-ai table and .tblw rules at 119-123, .pv* and .dv* rules, .pvnative, .pvth)

Defects:
- 'Change this slide' on the Artifacts page does nothing, then its words leak into the next new chat (consultant)
- No way to see a slide at full size (consultant)
- One long cell makes a wide table huge (consultant)
- Word preview is too small to read and has no zoom (keyboard)
- The preview opened from Artifacts has no 'Open in Word' (newcomer, part)
- Slides and Word pages are pictures with no words for a screen reader (keyboard)
- Formulas can only be seen with a mouse; column names read out drag instructions (keyboard)
- The selected cell shrinks and jumps (consultant)
- Arabic text sticks to the wrong side of its cell; negative numbers read '0.053-' (arabic)
- The file card comes apart when the chat is narrow or the preview is open (consultant, keyboard)
- The deck thumbnail cuts the title in the middle (consultant)
- 'That file is gone.' is a dead end (trouble)

GOAL: a person can look at the finished file properly, large enough, with every button doing something.

COMMON RULES. Code paths start at app/meshpool_harness/. P = /tmp/claude-0/s/608069629490/scratchpad/tmp (pictures). Work in your own checkout, never in wt/UXSTUDY. Change only the functions and CSS rules listed under files; other people edit other functions of the same files now. Text a person reads goes through T() with a key in both strings/en.json and strings/ar.json, beside related keys; this includes the present English buttons and type names in the preview, such as 'Document · .docx'. Do not commit testkit/ui_budget.json. For each defect: see it first in the running app (testkit/dev_app.sh), fix it, add a test, look again at 1280x800 and 1000x700, in English and Arabic.

1. CHANGE THIS SLIDE. Artifacts, open a deck, click 'Change this slide' under slide 1: nothing. Then New: the box already holds 'On slide 1,'. Pictures P/ux2/shots/63_changeart.png, P/ux2/shots/76_err2.png. Cause: dvChange() writes into #input while it is hidden. Result: from Artifacts it opens the chat the deck came from, with the deck beside it, and fills the box there with the cursor at the end. If that chat no longer exists, it starts a new chat with the deck attached. Nothing leaks into another chat. Call openThread(); do not edit it.

2. FULL SIZE. Click and double-click only select a slide. At its widest the pane gives about 470 px in a 1360 px window. Picture P/ux2/shots/22_drag.png. Result: double-click or Enter on a slide fills the window with that slide, sharp; arrow keys move (mirrored in Arabic), Esc returns to the same slide and closes nothing else. A tooltip on the slide says so. No new button or setting.

3. WORD PAGES. At 1000x700 a page is 351 px wide, so 11 pt text is about 6.5 px, and there is no zoom. Picture P/ux6/shots/81-memo.png. Result: the deck's zoom group (minus, Fit, plus) for document pages, double-click for full size as in point 2, and no thumbnail strip for documents of up to 3 pages.

4. OPEN IN WORD. The preview opened from Artifacts has only Download, Copy path and Show in file manager; the chat card for the same file has 'Open in Word'. Pictures P/ux1/57.png, P/ux1/59.png. Result: the same 'Open in Word', 'Excel' or 'PowerPoint' button in every preview when that app is there.

5. WIDE TABLES IN REPLIES. Ask 'Give me every unit in one table' (13 columns, the last a comment): rows are 145 px tall because of a comment column that is off screen. Pictures P/ux2/shots/73_tabletop.png, P/ux2/shots/74_tableright.png. Cause: app.css 119-123. Result: a text column is up to 24em wide before it wraps; number columns stay narrow and do not wrap. Leave the scroll bar as it is; its absence was the test browser.

6. SELECTED CELL. Open an .xlsx, click a number: the cell goes from 88 x 28.5 to 80 x 32 px and the type grows. Picture P/ux2/shots/40_cell.png. Cause: two classes named .sel (shell.css 188, app.css 1098). Result: rename the one in the sheet; nothing moves on a click.

7. SHEETS WITH THE KEYBOARD. Tab goes past the cells, and each column is read as 'A Drag to make this column wider...'. Picture P/ux6/shots/34-ap2.png. Result: the table is one Tab stop with a visible ring; the arrows move the selected cell and the formula line follows. Headers are named 'Column A'; the grip is hidden from screen readers.

8. ARABIC SHEETS. In the Arabic interface text cells are left, numbers right, so 'الرياض' touches '0.125' of the next column; negatives read '0.053-'. Pictures P/ux4/shots/50-xlsx.png, P/ux4/shots/51-csv.png. Result: text cells have dir=auto and text-align: start; number cells are left-to-right and isolated.

9. WORDS FOR PICTURES. A slide is read as 'Slide 1 of Bakery sales, image' and nothing else; a page as 'Page 1 of 2'. Picture P/ux6/shots/76b.png. Result: the alt text has the title, 'Slide 2: What changed', and a visually hidden block after it has the slide's or page's text, sent with the preview data.

10. CARD IN TWO WIDTHS. With the preview open the card is 584 px and its 'Open in Word' bar 360 px. Pictures P/ux2/shots/23_cardbreak.png, P/ux6/shots/76b.png. Result: .pvnative is 100% of its wrapper, and the wrapper sets the width.

11. THUMBNAIL. A deck card reads 'g Corvane for / urns'. Pictures P/ux2/shots/15_done.png, P/ux2/shots/62_openart.png. Result: the whole slide is shown (object-fit: contain) on cards and on the Artifacts page.

12. FILE GONE. Rename a file on disk and click its card: an empty panel with 'That file is gone.' Picture P/ux5/shots/41_cardgone.png. Result: 'report.md was moved, renamed or deleted.' with 'Open the folder'. When the chat can still undo the delete, say so in one sentence.
