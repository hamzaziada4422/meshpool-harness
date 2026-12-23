# UXFAIL

Severity: blocks the task

Files:
- app/meshpool_harness/ui/app.js (applyEvRaw cases stall, status, gate, error; retryLine, markStopped, clearRetry, downWords, DOWN_ACTS, bindDownActs, busyWords, busyTick, workTick, waitNote, retryLast, splitErrText, errHtml, errWords, bindErr helpers)
- app/meshpool_harness/agent/core.py (_turn_inner: only the except block at about 6510-6610; _chat_call_raw: only the status lines at about 8472 and 8678; _fit_body)
- app/meshpool_harness/core/errtext.py
- app/meshpool_harness/core/gateway.py
- app/meshpool_harness/core/usage.py (BudgetExceeded)
- app/meshpool_harness/errors.py
- app/meshpool_harness/ui/agent_api.py (send, outage_words, _title_after_reply, _resume_next)
- app/meshpool_harness/ui/server.py (only act == "dirs")
- app/meshpool_harness/ui/strings/en.json and ar.json (retry.*, calm.*, busy.* keys)

Defects:
- One dropped connection is explained three times and the chat is named after the broken reply (newcomer)
- A build that fails halfway ends with six different lines and hides the cause (trouble)
- A reply that hangs says 'Writing the answer' for five minutes (trouble)
- While the model fails, the app says 'Still working on it' (critic)
- A problem at the service is blamed on my internet (trouble)
- A message that is too long gives repeated notes and raw server text (trouble)
- A missing model shows '404' and '/v1' with no way to pick another (trouble)
- An empty reply or a refused key has no 'Try again' (trouble)
- 'Waiting: the model is busy' stays in the chat for good (trouble)
- The spending limit message is hard to read and its button opens the wrong page (approver)
- Errors are not announced (keyboard)
- An open chat never says that its folder was moved or deleted (trouble)
- 'Change folder' for a missing folder opens an empty window (trouble)

GOAL: when something goes wrong the person sees one sentence with the real reason and one button that helps.

COMMON RULES. Code paths start at app/meshpool_harness/. P = /tmp/claude-0/s/608069629490/scratchpad/tmp (pictures). Work in your own checkout, never in wt/UXSTUDY. Change only the functions listed under files; other people edit other functions of the same files now. applyEvRaw is one long switch: ownership there is per case. In your first commit move the bodies of your cases into their own functions and leave one-line calls; never touch another case. Text a person reads goes through T() with a key in both strings/en.json and strings/ar.json, beside related keys. Do not commit testkit/ui_budget.json. For each defect: see it first in the running app (testkit/dev_app.sh with testkit/mock_llm.py faults), fix it, add a test, look again after a reload and in Arabic.

THE PATTERN for every failed turn: one block at the end of the turn: a sentence with the most useful cause first, 'What it wrote is kept.' when there is text, one button, and Details for all technical words. In case error set cur.failedTurn = cur.turn, and remove from this turn the lines .stopmark, .stepwarn and any retry line. UXSTEPS (the 'None of the steps worked' badge) and UXFILES (the 'No slide file' note) stay quiet when cur.failedTurn === cur.turn.

1. DROPPED CONNECTION. The service drops part way: '(This reply was cut off: the connection dropped.)', 'This answer stopped here.', then red 'The model keeps failing: it returned a server error on every try... send "continue"'. The chat is renamed 'The first thing to do is'. Picture P/ux1/89.png. Result: 'The answer stopped because the connection dropped. What it wrote is kept.' and 'Try again'. A chat never takes its name from a reply that failed; it keeps the name from the question.

2. TWO FAILURES IN ONE TURN. A deck step fails with 'No space left on device' and then the service drops: six lines, and the disk is not mentioned unless a step is opened. Picture P/ux5/shots/19_b.png. Result: 'The deck was not made: your disk is full.' with 'Try again'. The rest is under Details. Use a short list of known causes (disk full, no permission, file open in another program, file missing); else the pattern above.

3. HANG. The model sends three words and goes silent: 'Writing the answer' with a counter for about 5 minutes. Picture P/ux5/shots/34_steer60.png. Cause: the quiet check in workTick() needs !cur.live. Result: count from the last received word, also when a reply has begun. After 30 s the same line says 'No new words for 30 s' with 'Try again'. It goes away when words come. No false alarm while a step runs.

4. RETRYING. With a server error on every try: 'Still working on it. This is taking a little longer than usual.' for 30 s. Picture P/ux7/shots/108-err2.png. Result: 'The model is not answering. Trying again.' The final error has 'Try again', and the words 'another model' in it open the model menu.

5. INTERNET. With a 503 or an error web page: 'The model service is not answering. Check your internet connection.' Picture P/ux5/shots/07b_500.png. Result: the internet is named only when nothing answered at all. When the service answered with 502, 503, 504 or a page: 'The model service has a problem on its side. Trying again in 19 s.' No second line.

6. TOO LONG. On a first message: four identical grey lines about 'older tool outputs', then an address, '400 bad request' and token numbers, and 'Start a new chat'. Pictures P/ux5/shots/07b_toolong.png, P/ux5/shots/31_bigsent.png. Result: one line updated in place while it shortens. At the end: 'This is too long for the model. Send a shorter part, or attach it as a file.' No 'start a new chat' on a first message.

7. MODEL GONE. '127.0.0.1:20651 (model ...) refused the request (404 not found)... usually ends in /v1'. Picture P/ux5/shots/07b_nomodel.png. Result: 'This model is not available any more.' with 'Pick another model', which opens the picker.

8. EMPTY REPLY. 'Send your message again' without a button; the refused key message too. Picture P/ux5/shots/07b_empty.png. Result: 'The model sent nothing back.' with 'Try again' (send the again mark). A refused key: 'Try again' and 'Open Settings' at the right page.

9. BUSY. Keep two chats running on a local model and send in a third: 'Waiting: the model is busy...' shows twice and one stays for good. Picture P/ux5/shots/10_midreply.png. Cause: gateway.acquire() sends a status line as well as the gate event. Result: only the gate event, which goes when the turn starts. In saved chats do not draw the old line. The terminal still shows its own.

10. SPENDING LIMIT. 'Stopped at your $0.001 limit: this task has used $0.00 and the next call could cost up to $0.0035 more, which would pass it...'; 'Open Settings' opens the account tab. Picture P/ux8/pics/094-limit-settings.png. Result: 'Stopped before spending more than your $0.001 limit for one task.' with 'Change the limit', which opens Plan and billing with the cursor in that field.

11. ANNOUNCE. With 401 or 402 a screen reader hears nothing after 'Working'. Picture P/ux6/shots/83-err401.png. Result: announce(first sentence, true) in case error, only when S.cur.ready.

12. FOLDER MOVED. Rename a project's folder on disk and send in an existing chat: it asks to write packing.md, then 'ERROR: No file or folder named the file was found.' Picture P/ux5/shots/27_b.png. Result: send() checks the folder before anything starts. If it is missing, nothing is sent, the message stays in the box, and the chat says 'This folder was moved or deleted.' with 'Change folder'. Also correct the odd sentence in errors.py: no name means 'A file was not found.'

13. EMPTY FOLDER WINDOW. On the project page press Change folder: an empty list and 'Can't open that folder (No such file or directory).' Picture P/ux5/shots/30_change.png. Result: act dirs answers with the nearest parent that exists, else the home folder, plus a mark so the window can say 'That folder is gone. Pick the new place.' UXKEYS owns browseFolder and shows that sentence when the answer has missing: true.

14. NOT YOURS. The bug hunt found that "Try again" on a hanging reply does finished steps twice, that Stop does not end the request to the model, and that a silent model is started again up to 20 times. The platform session fixes these (N1 to N4 in handover/hunt.md on swarm/cloud-platform). Look in swarm/integration for them before you start, and build the words and the button on top.
