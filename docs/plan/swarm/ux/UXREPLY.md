# UXREPLY

Severity: blocks the task

Files:
- app/meshpool_harness/ui/app.js (applyEvRaw: the add() helper and the cases user, unsteer, text_delta, stream_reset, retry_ok, assistant, review_round, interrupted, turn_end, new cases reply_superseded and reply_trim; foldDraft, keepDraft, dropRepeatedFold, clearBusy)
- app/meshpool_harness/ui/agent_api.py (emit, _pre_user, _persist, _fold_deltas, events_from_messages, _close_open_items)
- app/meshpool_harness/agent/review_loop.py
- app/meshpool_harness/agent/look.py (_close and the text at line 1141)
- app/meshpool_harness/agent/honesty.py
- app/meshpool_harness/agent/agent_guards.py (_grade_gate, grade_now)
- app/meshpool_harness/ui/chat.js (checkThis010, reviewCard010, insightUnder010)

Defects:
- After Stop, the next answer is written into the stopped one and the old text is lost (trouble)
- The live chat and the reopened chat show different answers; late warnings; the answer appears twice (consultant, critic)
- The app's own review instructions are printed as findings in the reply (consultant, keyboard)
- A replaced answer stays beside the new one; a failed turn repeats the answer three times (consultant, trouble)
- 'Check this' promises a reviewer and nothing comes back (consultant, critic)
- 'Continue' stays after use and runs the paid job again (daily)
- 'Retry now' and 'Stop' come back in a stopped chat after reload and do nothing (trouble)
- 'Still working on it' stays above 'Stopped.' (trouble)
- Next-step chips come back under old turns when a chat is reopened (consultant)
- The chat does not say who wrote what to a screen reader (keyboard, part)

GOAL: under each question there is exactly one answer, it is the right one, and it is the same now and after reopening.

COMMON RULES. Code paths start at app/meshpool_harness/. P = /tmp/claude-0/s/608069629490/scratchpad/tmp (pictures). Work in your own checkout, never in wt/UXSTUDY. Change only the functions listed under files; other people edit other functions of the same files now. applyEvRaw is one long switch: ownership there is per case. In your first commit move the body of each of your cases into its own function and leave a one-line call; never touch another case. Text a person reads goes through T() with a key in both strings/en.json and strings/ar.json, beside related keys. Do not commit testkit/ui_budget.json. For each defect: see it first in the running app (testkit/dev_app.sh), fix it, add a test, look again live and after a reload.

1. ANSWER AFTER STOP. New chat, ask 'Now tell me about lakes' with a slow model. After 5 s press Stop. Ask 'and what about oceans'. The ocean words are added inside the lakes answer, the lakes text is lost and nothing stands under the new question, also after a reload. Pictures P/ux5/shots/54_end.png (during: 54_c.png). Cause: cases interrupted and user never clear cur.live. Result: on interrupted, draw what is there, set cur.lastAi to it, then clear cur.live, cur.liveText, cur.held and cur.liveDirty. Do the same at the start of case user when it is not a steer. The lakes text stays, with 'Stopped.' under it, and the ocean answer stands under its own question.

2. LIVE AND SAVED DIFFER. Ask for a short deck saved as CFO deck.pptx. Live: one short line. After a reload: the draft and the final answer, then 'Office checks: CFO deck.pptx still fails 2 of meshpool's checks', a list and 'Shall I keep polishing these?'. The same with a budget: 'The figures were not checked' shows only later. Pictures P/ux2/shots/50_live.png against P/ux2/shots/51_reopened.png; P/ux7/shots/live-reply.png against reopened-reply.png in that folder. Causes: emit() changes the saved text on reply_trim and returns, so the open page is never told; the reloaded page does not hide the draft that review_round folds away live. Result: reply_trim is sent to the page as an event that replaces the text of the last answer, and a replaced draft is hidden the same way on reload. A warning a person needs before using the file is one short line, visible live. The 'Checked as a shopper...' line stays out of the reply in both views.

3. APP TEXT AS FINDINGS. The list says 'Before you call this done, look at what you made.' and 'meshpool opened CFO deck.pptx as pictures of pages 1 and 2 of 8'. Pictures P/ux2/shots/65_wrongchat.png, P/ux6/shots/127-toast.png. Cause: review_loop.finding_lines() falls back to the first two sentences when there is no '- ' line; look.py line 1141 is that text. Result: no '- ' lines means no findings. With no findings there is no list and no polishing question. Fix this together with point 2, or the text will show live as well.

4. REPLACED ANSWERS. A turn whose steps failed shows 'Done. The cover now has the new wording.' above 'The cover wording is unchanged'. With a renamed project folder, 'Save a packing list for the trip' shows the answer 3 times. Pictures P/ux12/shots/18_f2.png, P/ux2/shots/28_c2_done.png, P/ux5/shots/27_b.png. Cause: core.py line 5696 sends reply_superseded and only agent/tui.py handles it. Result: the page removes the replaced answer, live and when a saved chat is drawn. Only the last answer of a turn stays.

5. CHECK THIS. Click the round tick under a finished reply in Chat mode: a toast says 'A separate reviewer is checking this...', then nothing, also after 35 s. Pictures P/ux2/shots/43_after.png, P/ux7/shots/90-c1.png. Cause: _grade_gate() returns early on _lean(), always true in Chat, even with force=True. Result: with force, the lean, bare-codex and local-check shortcuts are skipped, and every way out ends in one line under that answer: what was checked and the result, or 'This could not be checked: <plain reason>'. While it runs, the line says 'Checking...' in the same place, in place of the toast. Test with a text reply, a table and a file.

6. CONTINUE. Restart the app while a chat works, open it, press Continue, wait for the answer: the line and both links are still above it, and pressing again runs and charges again. Picture P/ux3/93-continue-again.png. Result: the links go as soon as one is pressed, and are not drawn when a later message exists.

7. DEAD RETRY BUTTONS. With no connection send a message, press Stop, reload: 'Trying again in 19 s. Retry now Stop Open Settings' is back above 'Stopped.' and does nothing. Picture P/ux5/shots/57_after_retry.png. Result: case interrupted removes the outage line. 'Stopped.' carries one 'Try again' that sends the last message, and nothing else.

8. STILL WORKING. While the service fails after some words, press Stop: 'Still working on it' stays above 'Stopped.'. Picture P/ux5/shots/21_stop.png. Result: call clearRetry() (owned by UXFAIL) in case interrupted.

9. CHIPS. In a chat with several turns, open another chat and return: 'Add speaker notes' and similar show under 8 of 9 turns, even a stopped one. Picture P/ux2/shots/80_reopen2.png. Result: chips only under the last turn, live and reopened, and none after a stopped or failed turn. Also stop the repeated 404 on /api/insights/act when a chat is reopened.

10. WHO SAID IT. .msg-user and .msg-ai have no label. Result: each message starts with a visually hidden heading 'You said' or 'meshpool said', so a screen reader can jump from message to message. It must not enter copied text.
