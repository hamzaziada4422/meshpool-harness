# UXCOMPOSER

Severity: slows down

Files:
- app/meshpool_harness/ui/composer.js (everything except accessWords, modeItems, permMenu)
- app/meshpool_harness/ui/app.js (setupComposer, resetInput, fitInput, chooseDraftFolder, setPlan, SLASH, runSlash, suggestNow, useSuggestion, menuFromInput, mentionPop, restoreDraft, modelPop, modelLabel, priceLine)
- app/meshpool_harness/suggest.py
- app/defaults/model_hints.json
- app/meshpool_harness/ui/chat.js (ev010, receiptBits010)
- app/meshpool_harness/ui/memory.css (.rectag line 401, .rcpt010)
- app/meshpool_harness/ui/shell.css (.composer, .selrow, .hintline rules)

Defects:
- After choosing a folder, a project or 'Plan first', typing goes nowhere (keyboard, daily)
- 'Use $word-document' and 'Use meshpool work' chips in Chat (newcomer)
- The chips stay above an empty box in a new chat (consultant)
- The slash menu offers coding commands in Chat; Skills lists raw names (critic, part)
- The model button names one model while its menu says 'Automatic'; three models have the same description (newcomer)
- In a low or zoomed window a long message covers the whole chat (keyboard)
- Money and seconds are shown everywhere (critic)
- The area around the message box is ragged (critic)
- 'recommended' beside the model name is too pale (keyboard)

GOAL: the message box is quiet, always ready to type in, and offers only what this person needs.

COMMON RULES. Code paths start at app/meshpool_harness/ (model_hints.json is at app/defaults/). P = /tmp/claude-0/s/608069629490/scratchpad/tmp (pictures). Work in your own checkout, never in wt/UXSTUDY. Change only the functions listed under files; other people edit other functions of the same files now. Text a person reads goes through T() with a key in both strings/en.json and strings/ar.json, beside related keys. Do not commit testkit/ui_budget.json. For each defect: see it first in the running app (testkit/dev_app.sh), fix it, add a test, look again at 1280x800, 500x350 and in Arabic. Remove rather than add.

1. TYPING AFTER A CHOICE. a) New chat, + , 'Work in a folder', Bakery, 'Use Bakery', type 'Summarise my notes', Enter: the box is empty and nothing was sent. b) The same after + , 'Plan first' and after clicking that chip off. c) On New open the project picker, press Esc and type a sentence with Enter: the 'New project' dialog opens; after 'No project' the sentence vanishes. Pictures P/ux6/shots/21-running.png, P/ux3/87-402.png. Cause: renderBar() redraws the button that should get focus back. Result: after any of these choices, and after closing them with Esc, the cursor is in the message box. One place is enough: at the end of renderBar(), if focus was in the bar or fell to the body, focus #input. Not while a dialog or menu is open, and not when a keyboard user is moving through the bar without having chosen.

2. CHIPS IN CHAT. Artifacts, 'Make something new', Docs: 'Use $word-document' and 'Use meshpool work' above the box; the first turns the text into '$word-document Write a Word document:'. Pictures P/ux1/65.png, P/ux1/66.png. Result: these chips do not show in Chat; meshpool chooses the skill itself. In Code they stay, with the skill's plain name and no dollar sign on the chip.

3. STALE CHIPS. Type 'In the model, raise Sensors growth to 12%' in one chat and click New: both chips stay above an empty box. Picture P/ux2/shots/49_new.png. Result: in Code too, chips are cleared when the box is empty and when the chat changes (do it in restoreDraft(), which every change of chat calls), and a late answer for the old text is ignored.

4. COMMANDS AND SKILLS. In Chat '/' lists '/agent', '/review: Review this branch's changes for bugs', '/simplify', '/diff'. + , Skills lists '$anthropic-docx' with 'Creating, editing or reading Word documents with docx-js or...'. Pictures P/ux7/shots/70-slash.png, P/ux7/shots/09-skills.png. Result: in Chat leave out commands that only make sense for code (/agent, /review, /simplify, /qa, /diff, /terminal, /git, /prs, /add-dir, /log, /compact). Typed in full they still work. Skills show a plain name such as 'Word documents' and one short line; the raw name is in the tooltip. Where these popups stand belongs to UXKEYS.

5. MODEL BUTTON. The button says 'DeepSeek V4.1 Flash recommended', the menu ticks 'Automatic'. DeepSeek V4.1, Devstral 2 and Kimi K2 all say 'General work.' Picture P/ux1/67.png. Result: with nothing chosen the button says 'Automatic', and the tooltip names the model in use. The catch-all 'General work.' is not shown.

6. LOW WINDOWS. At 500x350 the chat has 118 px, and a message of 650 characters takes all of it. Picture P/ux6/shots/112-200-longinput.png. Result: one rule for max-height 520px: the box starts at one line beside + and Send, grows to at most 35% of the window and then scrolls inside, and the small lines under it are hidden. At least half the window stays for the chat.

7. MONEY AND TIME. After 'Hi there' the same $0.00063 stands under the reply and as 'This chat', 'Today $0.04' stands on the new chat page, all in typewriter letters. Pictures P/ux7/shots/51-hi.png, P/ux7/shots/50-newchat.png. Result: keep cost information but show it once and quietly: time and cost of a reply under that reply when it is hovered or focused (always present for screen readers), in the body font. This chat and today are together in one place that opens on a click, for example the model button's menu, and in Settings, Usage. Nothing on the new chat page, nothing under the box, except when 80% of a limit the person set is used. The running total was added on purpose (audit item U-C3, with tests): move it, do not delete it, and change those tests to the new place.

8. EDGES. With an empty box about 165 of 820 px are used; the text under the box starts at 472 and the box at 456, the chip ends at 1095 and the line at 1112. Picture P/ux7/shots/90-c6.png. Result: everything under the box lines up with its edges, and there is one small line, not two: 'Answers can be wrong. Check what matters.', replaced by the keys hint while a job runs. Keep the two-row box with its buttons.

9. RECOMMENDED. Contrast is 2.93 to 1 in light and 3.39 to 1 in dark. Picture P/ux6/shots/10-light-input-focus.png. Result: remove opacity:.7 in memory.css line 401; at least 4.5 to 1 in both.

10. FOCUS. ui/shell.js, morphKids: when a chip such as Plan first goes away, a focused button after it loses the keyboard focus (seen in the running app by the features session). Result: the focus stays on the same button, or goes to the box when the button is gone.
