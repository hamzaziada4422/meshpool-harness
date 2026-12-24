# UXARABIC

Severity: loses trust

Files:
- app/meshpool_harness/ui/app.js (paneRightKey, paneDefault, paneWant, paneSizes, paneLayout, paneAnchor, paneSet, paneReset, paneHandle, setupPanes, chatRoomWithSide, fitPanel; mdLive, flushLive, mdBlocks, mdRoot, mdRender, inline, codeHTML, md)
- app/meshpool_harness/ui/i18n.js (helpers, not the TW title patterns)
- app/meshpool_harness/ui/shell.css (the [dir=rtl] block at about lines 665-678)
- app/meshpool_harness/ui/hub.py (search() only)
- app/meshpool_harness/ui/agent_api.py (search() only)
- app/meshpool_harness/ui/memory.js, yourwork.js, company.js, home.js, goal.js
- app/meshpool_harness/ui/strings/en.json and ar.json

Defects:
- The resize handles lie in the middle of the chat, block buttons and drag backwards (arabic, keyboard)
- Code in an Arabic reply is drawn right to left (arabic)
- File names, paths, phone numbers and negative numbers are scrambled (arabic)
- An Arabic reply that starts with an English word turns left to right (arabic)
- Search finds nothing when Arabic is typed without the hamza (arabic)
- Many screens are still English after Arabic is chosen (arabic, part)
- Menus and usage boxes are ragged (arabic)
- Arrows point the wrong way (arabic)

GOAL: the app reads and works in Arabic as well as in English, also when only the reply is Arabic.

COMMON RULES. Code paths start at app/meshpool_harness/. P = /tmp/claude-0/s/608069629490/scratchpad/tmp (pictures). Work in your own checkout, never in wt/UXSTUDY. Change only the functions listed under files; other people edit other functions of the same files now. Every other work item moves the text of its own functions to strings/en.json and strings/ar.json; you do the pages in your list and at the end read ar.json for one voice. Do not rename keys. Do not commit testkit/ui_budget.json. For each defect: see it first in the running app (testkit/dev_app.sh; Settings, Appearance, language Arabic), fix it, add a test, look again at 1280x820 in Arabic, and in English with an Arabic reply.

1. RESIZE HANDLES. Arabic, open a chat, click the centre of the model button: no menu, but a blue line from top to bottom. #rzSide is at x=287 while the sidebar edge is at 992; it also covers Cancel when editing a message. With a preview open #rzRight is at 691 and the edge at 589; dragging 100 px to widen it makes it narrower, 489. Pictures P/ux4/shots/66b-model-centre.png, P/ux4/shots/53-dragged.png, P/ux6/shots/123-ar-handle.png. Cause: paneLayout() sets style.left from left-to-right positions; paneHandle() does not mirror the drag or the arrow keys. Result: each handle lies exactly on the visible edge of its panel in both directions, the drag and the arrow keys follow the pointer, and nothing in the chat is covered. Test: elementFromPoint at the centre of the model button is the button.

2. CODE. Ask in Arabic for a reply with bash, Python and SQL: 'npm run dev -- --port 3000' shows as '3000 npm run dev -- --port', 'WHERE year = 2024 AND amount > 0' as '0 < year = 2024 AND amount WHERE'. Pictures P/ux4/shots/22-code.png, P/ux4/shots/13-zoom-code.png. Result: .msg-ai pre is direction ltr and text-align left in both interface languages, and spans inside pre and code are left out of the unicode-bidi: plaintext rule.

3. NAMES AND NUMBERS. 'مبيعات 2024.csv' shows as 'csv.2024 مبيعات'; 'C:\Users\Ahmed\...' is reversed; '+966 50 123 4567' shows as '4567 123 50 966+'; -5.3% as '5.3%-'; -$1,200 as '$1,200-'. Pictures P/ux4/shots/21-code.png, P/ux4/shots/11-sum-top.png. Result: inline code is isolated and left to right, but an Arabic file name inside it still reads right within the whole. Table cells that hold only a number, date, money or percent are left to right and isolated. In running text, phone numbers, signed numbers and paths are wrapped with the ltr() helper of i18n.js. This must not depend on [dir=rtl], and copied text must not contain extra marks.

4. DIRECTION OF A REPLY. 'Excel هو أفضل أداة...' with three Arabic bullets: the bullets are at the far left, the text at the far right. Picture P/ux4/shots/31-mix.png. Cause: dir=auto on the whole .msg-ai follows the first letter. Result: one small function that counts letters outside code and sets dir on the reply. Call it in mdRender() and while streaming in flushLive(). It must not flip back and forth: decide after about 20 letters and change only if the other script clearly leads. Do not edit add() in applyEvRaw.

5. SEARCH. 'الربع الأول' finds two chats, 'الربع الاول' says 'Nothing matches'; 'اشغل السيرفر' does not find 'أشغّل السيرفر'. Picture P/ux4/shots/74-s-noham.png. Result: fold query and text the same way before comparing, in hub.search() and agent_api.search(): أ إ آ ٱ to ا, ى to ي, ة to ه, ؤ to و, ئ to ي, no vowel marks, shadda or tatweel, Arabic digits to 0-9. The highlighted words in the result stay the original text. Chats and files. Measure that search stays fast with many chats.

6. ENGLISH PAGES. Company 0 of 28 lines in Arabic, and Memory, Recap, response styles, goal card and home texts are English too. Pictures P/ux4/shots/m-100.png, P/ux4/shots/m-104.png, P/ux4/shots/05-ar-home.png. Result: all text in memory.js, yourwork.js, company.js, home.js and goal.js has keys and Arabic. Code mode tools (Git, terminal, pull requests) may stay English. The language row says 'Arabic is a draft: some parts are still in English'; when all items are merged, count again and keep that sentence only if it is still true.

7. RAGGED MENUS. Model menu, Style menu and Usage boxes: names left, descriptions right. Pictures P/ux4/shots/136-modelmenu.png, P/ux4/shots/135-submenu.png, P/ux4/shots/109-usage.png. Result: English lines inside an Arabic block align to the right like the rest. One rule beside the present [dir=rtl] block.

8. ARROWS. Back arrows point left at the right edge; 'more' arrows at the left edge point right; closed step rows and 'Up one level' too. Pictures P/ux4/shots/135-submenu.png, P/ux4/shots/121-headmenu.png. Result: one CSS rule flips left and right chevron and arrow icons under [dir=rtl], except up, down, media and undo icons. The keys themselves belong to UXKEYS.

9. FROM THE FEATURES SESSION, 23 December, read in the code and not reproduced. Point 3 may also hit tables in replies: `.msg-ai` in ui/app.css sets unicode-bidi: plaintext for p, li, h3 and blockquote, not for td and th. 'Jump to latest' and the empty chat list (ui/shell.js) are English in Arabic. The sentences about files from G8 are the features session's.
