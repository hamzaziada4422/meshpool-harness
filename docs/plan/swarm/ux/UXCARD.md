# UXCARD

Severity: blocks the task

Files:
- app/meshpool_harness/ui/app.js (applyEvRaw cases approval and approval_done; questionEv, questionCard, qKeys, questionDone, answerWaiting, apWhere, plainApproval, settleSteps, sendNow)
- app/meshpool_harness/ui/agent_api.py (UNATTENDED_NOTE, approve, answer)
- app/meshpool_harness/agent/core.py (_run_tool_raw, only the denied text near line 10751)
- app/meshpool_harness/ui/app.css and shell.css (.appr and .qcard rules)
- app/meshpool_harness/ui/strings/en.json and ar.json (approval.* keys)

Defects:
- Typing while meshpool waits for permission leads nowhere (critic)
- The card has too many choices, Deny wraps to its own line, and a fixed sentence under it is untrue (critic, approver)
- A refused step leaves no visible trace, so the reply can claim it was done (trouble, approver)
- The delete question does not say whether the file can come back (approver)
- A scheduled run says 'The user denied this action' when nobody was asked (approver)
- Stopping on a question shows one delete as two steps, one reading 'Deleting' (critic, approver)
- Permission and question cards are never announced (keyboard)
- Focus is lost after answering a card or moving to the next question (keyboard)
- At 200% zoom the card's question is out of view (keyboard, part)

GOAL: a permission is one clear question with two answers, and the chat always shows what the person decided.

COMMON RULES. Code paths start at app/meshpool_harness/. P = /tmp/claude-0/s/608069629490/scratchpad/tmp (pictures). Work in your own checkout, never in wt/UXSTUDY. Change only the functions listed under files; other people edit other functions of the same files now. applyEvRaw is one long switch: ownership there is per case. In your first commit move the bodies of approval and approval_done into their own functions and leave one-line calls; never touch another case. Text a person reads goes through T() with a key in both strings/en.json and strings/ar.json, beside related keys. Do not commit testkit/ui_budget.json. For each defect: see it first in the running app (testkit/dev_app.sh), fix it, add a test, look again at 1280x800 in English and Arabic. The title words come from UXALLOW; do not rewrite them.

1. TYPING WHILE IT WAITS. Ask it to delete a file. When the card shows, type 'Actually keep that file' and send. The message is marked 'Added while working / Take back' and nothing happens; a second one piles up. Picture P/ux7/shots/48-queued.png. Result: while a card is open, sending a message answers it as Deny with that text as the note, so the agent reads it at once and goes on. The box says 'Answer the question above, or say what to do instead' until the card is closed. A typed message must NEVER count as Allow: if the text is only a yes (yes, ok, allow, نعم, موافق), do not send it; keep it in the box and say 'Press Allow to go on.' Slash commands work as before. The separate note field then goes. Question cards get the text as the person's own answer.

2. FEWER CHOICES. Ask for a budget in a folder chat: 'Allow just this', 'Allow for this whole chat', 'Always allow in Bakery plan', then Deny alone on a second row, plus a sentence and a note field. Pictures P/ux7/shots/92-0.png, P/ux8/pics/041-outside-ask.png (the sentence says 'in Work docs' for a step that writes on the Desktop). Result: Allow and Deny side by side, at every width. The wider grants are behind one small arrow on Allow, in plain words that say what they cover; hover text is not the only place. For deletes and one-time steps there is no arrow. Remove the approval.why sentence from every card. Do not print 'Saved for this folder: bash:rm ...'; say 'meshpool will not ask about this in Bakery plan again.' Outside agents that send their own options (ev.options) keep all options, with the same order: allow once, deny, the rest behind the arrow.

3. A NO THAT IS SEEN. Ask to delete notes.txt, press Deny. The chat shows a closed '1 step' and the reply may say 'I deleted notes.txt.' Opened, the name is there twice. Pictures P/ux5/shots/15_denied.png, P/ux8/pics/023-denied.png. Result: one line that stays visible outside the folded steps: 'You said no: Delete notes.txt. It was not done.', with the note if there was one. The same step is not listed again. Same after a reload.

4. CAN IT COME BACK. Picture P/ux8/pics/021-delete-ask.png. Result: a delete card has one visible line, 'Undo can bring it back.' or 'This cannot be undone.' Add a field to the event in approve(): true only when the chat's checkpoints are on, every named file is inside the chat's folder and is one the checkpoint keeps (see checkpoints.py for size and type limits), and the command is not recursive. In every unclear case say it cannot be undone. Test both by really undoing.

5. SCHEDULED RUNS. Make a weekday task, Run now, open the run, open '1 step': 'The user denied this action. Their note: This is an unattended scheduled run...'. Picture P/ux8/pics/074-sched-step.png. Result: one visible line under the reply, 'Not done: <step>. It needs your approval, and nobody was here.' The person never sees 'denied' or the instruction to the model; the model still gets it, without the word 'user denied'.

6. STOP ON A CARD. Ask for a delete and press Stop while the card is open: '2 steps', 'Deleting Sam.txt' and 'Delete Sam.txt, not finished'. Pictures P/ux8/pics/044-stopped.png, P/ux7/shots/66-reopen.png. Cause: the closed card and its own tool row are both kept. Result: one line, 'Stopped. notes from Sam.txt was not deleted.' No '-ing' form in a chat that is not running. The Progress panel also lists it once. Same after a reload.

7. ANNOUNCE. With a screen reader only 'Sending' and 'Working' are said when a card or a question appears. Picture P/ux6/shots/67-del-ap.png. Result: answerWaiting() calls announce(text, true) with 'meshpool needs your answer: <title>', once, and not while a saved chat is being drawn (S.cur.ready).

8. FOCUS. After Allow by keyboard or Deny by mouse, document.activeElement is BODY and typing is lost. In a two-part question (Plan first, 'Plan the shop poster') pressing 1 shows step 2 and the keys stop. Picture P/ux6/shots/64-q2.png. Result: after an answer, focus is in the message box. On a new question step, focus is on its first answer if focus was in the card.

9. LOW WINDOW. At 500x350 only the buttons of a new card are in view. Picture P/ux6/shots/97-200-approval.png. Result: a new card is scrolled so its question is at the top of the visible area.
