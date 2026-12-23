# UXKEYS

Severity: loses trust

Files:
- app/meshpool_harness/ui/shell.js (toggleSide, showKeys, globalKeys, closeSearch, srchIcon, srchDate, srchMark, openSearch, the modal focus block at the end)
- app/meshpool_harness/ui/app.js (ctxMenu, ctxAway, closeCtx, browseFolder, closePop, popAway, openPop, inlinePop, popKey, togglePanel)
- app/meshpool_harness/ui/shell.css (search rows, .sdate at line 275)

Defects:
- Esc stops the job when I only want to close the side panel, even with 'Does nothing' set (daily)
- Esc in a narrow or zoomed window stops the task and leaves the covering panel open (keyboard)
- The sidebar and side panel open over the chat but the keyboard stays behind them (keyboard)
- In Search, Tab throws you into a new chat and Enter on 'Close search' opens another chat (keyboard)
- After choosing a result in Search, typing opens Search again (daily, part)
- Folder picker: Enter opens a different folder from the one with the focus ring (keyboard)
- Search results, slash commands and folders are silent with the arrow keys (keyboard)
- Keyboard shortcuts do nothing with an Arabic keyboard; left and right are reversed in Search (arabic)
- Tab in an open menu sends you to the top of the window (keyboard)
- Theme buttons and tabs ignore the arrow keys (keyboard)
- The slash list covers my text on the home page; the Skills menu jumps to the top of the window (critic, part)
- A closed side panel comes back in the next chat (critic, part)
- Title and date touch in Search in Arabic (arabic, part)

GOAL: keys do what they say everywhere: Esc closes, Tab moves on, Enter opens what is marked, and nothing stops a job by accident.

COMMON RULES. Code paths start at app/meshpool_harness/. P = /tmp/claude-0/s/608069629490/scratchpad/tmp (pictures). Work in your own checkout, never in wt/UXSTUDY. Change only the functions listed under files; other people edit other functions of the same files now. Text a person reads goes through T() with a key in both strings/en.json and strings/ar.json, beside related keys; this includes the present English text of the search window and the folder picker. Do not commit testkit/ui_budget.json. For each defect: see it first in the running app (testkit/dev_app.sh), fix it, add a test with real key presses, look again at 1280x800, at 500x350 and in Arabic.

1. ESC. a) Send 'Slow research job', click Progress, press Esc: 'Stopped. Send a message to continue.' and the panel is still open. b) Settings, Appearance, 'Esc while a task runs' set to 'Does nothing': after a click in the panel Esc still stops the job. c) At 500x350 open the sidebar with a job running, Esc: the job stops, the sidebar stays; with Progress open over a waiting approval, the approval is dropped. Pictures P/ux3/96-after-esc.png, P/ux3/121-esc-off-stopped.png, P/ux6/shots/107-side-esc.png. Result: Esc first closes the topmost open thing: menu, dialog, search, a sidebar or side panel that lies over the chat, then an open side panel beside it. Focus goes back to what opened it. Only when nothing is open does it stop the job, and only if the escstop setting allows it (the message box branch in app.js already reads it). One press never does two things.

2. PANELS OVER THE CHAT. At 500x350 Tab to 'Show sidebar', Enter, Tab: focus moves through New chat, the title and Chat options, all covered. Same after 'Show progress'. Picture P/ux6/shots/102-panel-tab.png. Result: when either opens as an overlay, focus goes to its first control, the chat behind it is inert, and closing gives focus back. Reuse syncInert and giveBack at the end of shell.js. Beside the chat (wide window) nothing changes.

3. SEARCH KEYS. Open a chat, Ctrl+K, Tab: an empty New chat. Ctrl+K, Down, Shift+Tab to 'Close search', Enter: another chat opens. Picture P/ux6/shots/51-after-tab.png. Result: remove the Tab shortcut and its hint; Tab moves focus as in other dialogs. Enter and the arrows act on the list only when focus is in the search box.

4. AFTER SEARCH. Click Search, Enter on a result, type 'thanks for that': the space opens Search again with 'for that' in it. Picture P/ux3/26-type-after-search.png. Result: after a result was opened, focus is not put back on the Search button; it is in the message box. When Search was closed without a choice, focus goes back as now. (openThread itself belongs to UXSIDEBAR.)

5. FOLDER PICKER. + menu, 'Work in a folder', Down twice, Tab three times: the ring is on Photos, Enter opens Bakery. With Bakery marked the button still says 'Use the whole home folder'. Picture P/ux6/shots/18-fold-tab.png. Result: one position. The arrows move real focus; focus sets the mark, the choice and the button's words; Enter opens the focused folder. When /dirs answers missing: true, show 'That folder is gone. Pick the new place.' above the list.

6. SILENT LISTS. Ctrl+K, Down, or '/' then Down: a screen reader says nothing. Picture P/ux6/shots/111-slash.png. Result: one helper used by Search and the slash and mention list: rows have ids and role=option, the list role=listbox with a name, and the text box gets role=combobox, aria-expanded, aria-controls and aria-activedescendant while the list is open. The folder list has a name and uses real focus.

7. ARABIC KEYBOARD. With an Arabic layout Ctrl+K sends 'ن' and nothing opens; R in the chat menu sends 'ق' and nothing happens. Picture P/ux4/shots/127-R-ar.png. Result: one helper: when ev.key is not a Latin letter and ev.code is KeyX, use X. Use it in globalKeys and ctxMenu. Typing Arabic text must never trigger a shortcut without Ctrl or Command. In Search with a right-to-left page, the left arrow goes to the next tab on the left. In sub-menus the arrow that points into the menu opens it.

8. TAB IN A MENU. Model button, Enter, Down, Tab: focus is on 'Hide sidebar'. Picture P/ux6/shots/13-menu-tab.png. Result: Tab closes the menu and goes on from its opener. Left out of a sub-menu returns to the row that opened it.

9. TABS AND RADIOS. Settings, Appearance, focus 'Light', Right: nothing; same for sheet tabs and Chat and Code. Picture P/ux6/shots/113-dark-settings.png. Result: one key listener on the document for [role=tablist] and [role=radiogroup] that moves to and chooses the next item, mirrored in Arabic.

10. POPUPS IN PLACE. New chat, type '/': the list covers the typed line. + then Skills: the menu jumps from y 436 to y 8 and covers the title. Pictures P/ux7/shots/70-slash.png, P/ux7/shots/09-skills.png. Result: the slash list never covers the text line, above or below as there is room. A menu keeps its place when a sub-menu opens; it gets a height limit and scrolls.

11. CLOSED MEANS CLOSED. Open Progress, open Projects, return, close the panel, open a chat: it is back. See P/ux7/shots/107-err.png. Result: closing in togglePanel sets S.panelWas to null, and calls endSignIn() (from UXCONNECT, if defined) when it was the browser panel.

12. SEARCH ROWS IN ARABIC. Title and date touch ('النمو23 Dec'). Picture P/ux4/shots/76-search.png. Result: margin-inline-start in .sdate.
