# UXFILES

Severity: loses trust

Files:
- app/meshpool_harness/outname.py
- app/meshpool_harness/ui/app.js (applyEvRaw cases files and checkpoint; bindFoot, undoTurn, undoWords, diffTurnGone, afterUndo, ingest, renderPanel, outputFiles, panelOutputs, panelProgress, panelSession, spHTML, spDraw)
- app/meshpool_harness/ui/agent_api.py (undo_note, undo_message, _end_cp_turn, revert, _revert)
- app/meshpool_harness/chat_rewind.py
- app/meshpool_harness/ui/server.py (only the route pattern at about lines 1956 and 1978)
- app/meshpool_harness/ui/preview.js (pvExpectNote, pvTurnCards only)
- app/meshpool_harness/ui/chat.js (under010)
- app/meshpool_harness/ui/shell.js (PANELS, panelSet only)

Defects:
- The first letter in a new folder is called v5, then v7, then v9 (newcomer)
- Undo is missing under a reply that made a file (newcomer)
- The Undo dialog promises a change that does not happen (consultant, approver)
- Undo does not say a new file goes or a deleted one returns; a delete is called 'changed' (newcomer, approver)
- '1 file changed' does not show which file or what changed (consultant, approver)
- The Artifacts panel is out of date while open (newcomer, consultant)
- The file panel makes an untrue claim about attached files and lists files twice (newcomer)
- 'No slide file was made... Ask again' after deleting a deck (consultant)
- Undo says a copy was kept but gives no way to it (newcomer)
- The cost of the chat goes down after Undo (approver)
- The finished file sits below icons and is called 'changed' (critic)
- The side panel shows the same things under several names (critic)

GOAL: a person always knows which files were made, changed or deleted, and exactly what Undo will do.

COMMON RULES. Code paths start at app/meshpool_harness/. P = /tmp/claude-0/s/608069629490/scratchpad/tmp (pictures). Work in your own checkout, never in wt/UXSTUDY. Change only the functions listed under files; other people edit other functions of the same files now. applyEvRaw is one long switch: ownership there is per case. In your first commit move the bodies of files and checkpoint into their own functions and leave one-line calls; never touch another case. Text a person reads goes through T() with a key in both strings/en.json and strings/ar.json, beside related keys. Do not commit testkit/ui_budget.json. For each defect: see it first in the running app (testkit/dev_app.sh), fix it, add a test, look again live, after a reload, and in Arabic.

1. VERSION NUMBERS. Add a folder with no letter in it and ask 'write a letter to my landlord about the broken heating': the only file is 'Letter to landlord v5.docx'. Again: v7, v9. After Undo and send again: v2 or v3. Pictures P/ux1/106.png, P/ux1/109.png. Cause: outname._taken() counts names from recent_outputs.json, even of deleted files and other folders. Result: a name is taken only when that file exists in the folder being saved to. Remove the recent-names list and rule 3 with its tests. When the same reply makes the same file again, it writes over its own file. It never writes over a file the person had before.

2. MISSING UNDO. In 4 of 4 letters that were made again within one reply there is no '1 file changed' and no Undo, also after a reload. Pictures P/ux1/109.png, good case P/ux1/106.png for the file. Cause: _end_cp_turn() puts a list named gone on the checkpoint event, and view(), the event stream (server.py 907) and the transcript writer drop every event with a truthy gone. Result: rename that key (for example removed_files) here and in case checkpoint, which should still read the old name in saved chats. Undo shows under every reply that changed a file. For old chats whose event was lost, draw the row from S.cur.view.turns.

3. UNDO TELLS THE TRUTH FIRST. Ask for a model, change the xlsx outside the app, click Undo: 'This file changes: Six units model.xlsx', then 'No files were put back'. Pictures P/ux2/shots/53_undodlg.png, P/ux8/pics/030-undone-edited.png. Cause: undo_plan is missing in the route pattern of server.py, so the request gets 404. Result: add it. The dialog has one line per file: 'Letter to landlord.docx: will be removed', 'lease.txt: comes back', 'budget.csv: goes back to how it was', 'summary.md: stays, you changed it after this reply'. If the plan cannot be read, say so and do not guess. Afterwards there is one message with the same words, not two that differ. Pictures of the old words P/ux1/29.png, P/ux1/30.png, P/ux1/105.png.

4. THE BUTTON UNDER THE REPLY. After a delete it says '1 file changed' and the panel does not name the file; after an edit it opens a list with nothing marked. Pictures P/ux1/102.png, P/ux8/pics/026-changed2.png, P/ux2/shots/35_review.png. Result: '1 file made', '1 file changed', '1 file deleted' or a short mix. When the file card already shows a single new file, leave the button out. A click on one changed file opens that file in the preview; for a text file it shows before and after. Deleted files are named in the panel's list with 'deleted'.

5. STALE PANEL. Open the Artifacts panel in a chat, then make v2, delete the old deck, or Undo: the list does not change and clicking gives 'That file is gone.' In a new chat it stays 'Empty folder'. Pictures P/ux1/32.png, P/ux1/33.png, P/ux2/shots/67_stalefile.png. Cause: ingest() redraws only for 'diff'. Result: whichever panel is open is redrawn when a turn ends and after Undo, keeping its scroll position.

6. ONE LIST. The panel says 'A file you attached is a copy here' although it is not, and lists Shop sales.xlsx twice; Browse files opens the same list a third time. Picture P/ux1/44.png. Result: remove the sentence. In a chat with its own private folder show one list and no 'All files in the folder', and let Browse files open the real folder. In a project folder keep the full list under the chat's own files. No 'Empty folder' in a chat that has attached files; say 'Files this chat makes show here.'

7. NO SLIDE FILE. 'Now delete the old deck, keep v2' ends with 'No slide file was made, so there is nothing to open. Ask again'. Picture P/ux2/shots/66_delete.png. Result: the note shows only when the reply claims it made such a file and none exists. Never after a delete, a stop, or when cur.failedTurn === cur.turn (set by UXFAIL).

8. THE KEPT COPY. Details under 'Undone' says 'meshpool kept a copy... in case you change your mind' with no way to it. Picture P/ux1/31.png. Result: one link, 'Show the copy', that opens its folder; if that cannot be done, remove the sentence.

9. COST AFTER UNDO. 'This chat $0.0087' becomes $0.0061 after Undo. Picture P/ux8/pics/028-undone.png. Result: Undo and Rewind never lower the chat's total. Where the total is shown belongs to UXCOMPOSER.

10. ORDER. After a letter the order is text, icon row, card, offer, cost. Picture P/ux7/shots/35-letter.png. Result: text, file card, then one icon row with Undo in it.

11. SIDE PANEL. In Chat, Session and Progress both show 'Files and outputs' and 'Where it works', and Session has buttons named like the tabs above it. Picture P/ux7/shots/31-session.png. Result: in Chat remove the Session tab. Progress keeps steps, files and where it works. Move Session's Review and Background tasks into Progress, shown only when they have content. Show the Browser tab only when a page is open. Code mode keeps its tabs. Anything that opened 'session' in Chat opens Progress.
