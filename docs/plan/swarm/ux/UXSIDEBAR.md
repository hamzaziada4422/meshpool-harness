# UXSIDEBAR

Severity: loses trust

Files:
- app/meshpool_harness/ui/shell.js (rememberWhere, lastWhere, loadThreads, stateOf, navRows, navHTML, recentsHTML, pjRowHTML, thHTML, codeGroupsHTML, sideStops, renderSide, bindSide, panelAway, goPage)
- app/meshpool_harness/ui/app.js (threadMenu, confirmDelete, moveChat, threadAct, newThread, openThread, line 5154)
- app/meshpool_harness/ui/projects.js
- app/meshpool_harness/ui/agent_api.py (stop, quitting, close, close_all, _list_project, _decorate, _disk_rows, listing, _purge, thread_action)
- app/meshpool_harness/project_store.py
- app/meshpool_harness/ui/shell.css (.dot rules at lines 92-93, .th rows, project page)

Defects:
- Deleting a chat silently deletes the files it made (newcomer, daily)
- New puts the next chat into the last used project (daily)
- After opening a chat, what I type goes nowhere (daily, part)
- After a restart, jobs that were cut off show no mark (daily)
- A working chat and a finished chat have the same blue dot (daily)
- With a chat open that has no row, New is highlighted (daily)
- New opens with a large empty panel and hides the chat list (newcomer)
- The chat list on a project page has no dates; count and heading touch in Arabic (daily, arabic)
- Chats in the sidebar are not announced as something to open (keyboard, part)

GOAL: the list of chats shows at a glance where I am, what works and what is done, and deleting never surprises me.

COMMON RULES. Code paths start at app/meshpool_harness/. P = /tmp/claude-0/s/608069629490/scratchpad/tmp (pictures). Work in your own checkout, never in wt/UXSTUDY. Change only the functions listed under files; other people edit other functions of the same files now. Text a person reads goes through T() with a key in both strings/en.json and strings/ar.json, beside related keys; this includes all present English text of projects.js and the empty sidebar text. Do not commit testkit/ui_budget.json. For each defect: see it first in the running app (testkit/dev_app.sh), fix it, add a test, look again at 1280x800 in English and Arabic.

1. DELETE. In a chat without a folder make Shop sales.xlsx, then ..., Delete. The dialog says only 'Files it made in a project folder stay where they are.' After the Undo toast the file is gone from disk and from Artifacts. The same happens in a project with no linked folder, where the sentence is false. Pictures P/ux1/91.png, P/ux3/67-delete-withfile.png, P/ux3/69-artifacts.png. Result: the dialog depends on whether the chat has its own private folder (meta scratch), not on whether it is in a project. With files: 'Its 1 file, Shop sales.xlsx, is deleted too.' (up to three names, then 'and 4 more'), and the Undo toast says 'Chat and 1 file deleted'. Working in a real folder: 'Files stay in <folder>.' With no files: no sentence about files. The names come from the server at that moment. Count only the person's files, not build files. No extra step.

2. NEW STAYS WHERE I AM. Send a chat in project Client onboarding, open a plain chat from Recents, click New: the page is set to Client onboarding and 'Quick question on my personal rent' is filed there. 'No project' chosen without sending does not last. Pictures P/ux3/52-new-after-plain.png, P/ux3/60-misfiled.png. Result: New follows the chat that is open: from a plain chat a plain chat, from a project chat that project. 'No project' is remembered as a choice. With no chat open, use the last choice; a first start still uses the folder picked in setup (test_wf_ui018.py 'new chats start in it' stays true for that case). Same rule in Code for its own memory.

3. TYPE AFTER OPENING. Click a chat in the sidebar and type: the words are lost, focus is on the row. Picture P/ux3/30-type-after-sideclick.png. Result: openThread puts the cursor in the message box when a click, Enter or Search opened the chat. Moving with the arrow keys in the list keeps focus on the row. Not on touch screens, where it would open the keyboard.

4. CUT OFF JOBS. Start several 'Slow research job number N' chats, stop the app while they run and start it again: no row has a mark; only opening one says 'meshpool closed while this was running, so it stopped.' After a normal stop some chats are even saved as stopped by the user. Pictures P/ux3/82-app-back.png, P/ux3/94-num5.png. Result: at shutdown the app records that it, not the person, ended the work (a different saved reason), and a chat whose saved state still says running counts too. The list gives these rows the amber 'waiting for you' dot until the chat is opened. Opened, they say the app closed, not 'Stopped'.

5. DOTS. Two running jobs and two finished ones look the same (rgb 31,111,208); a folded project shows nothing while its chats work. Pictures P/ux3/45-two-working.png, P/ux3/48-after-finish.png. Result: working is a small turning ring, finished and not seen is the solid dot, waiting is amber. With reduced motion the ring stands still but still looks like a ring. A project row shows the most urgent state of its chats: waiting, then working, then finished. Each has a text for screen readers.

6. WHERE AM I. New, Ctrl+K, open a chat older than the 40 in Recents: New is highlighted and no row is selected. The same right after a first message into a folded project. Picture P/ux3/125-new-lit.png. Result: New is never drawn as the current page (remove the second rule at line 383). The open chat always has a visible, marked row: added to Recents when it is past the first 40, and shown under its project even if that is folded.

7. NEW AND THE PANEL. Open the Artifacts panel in a chat, click New: a third of the window is an empty panel and the chat list is hidden. Picture P/ux1/36.png. Result: New closes the right panel and the sidebar comes back if the panel had hidden it. A chat opened later does not bring back a panel the person closed.

8. PROJECT PAGE. With 25 chats of similar names each row shows only a title. Pictures P/ux3/43-project-chats.png, P/ux4/shots/85-proj.png. Result: the short date that Search uses stands at the end of each row. The count has a gap before 'Chats' in both directions (margin-inline-start). Remove the words 'on the right' about files instead of translating them.

9. SCREEN READER. Rows are li with tabindex and no role. Result: each chat row is announced as a button or link, the open one has aria-current, Enter and Space open it.
