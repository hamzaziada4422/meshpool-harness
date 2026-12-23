# UXATTACH

Severity: blocks the task

Files:
- app/meshpool_harness/ui/editor.js
- app/meshpool_harness/ui/chat.js (acts010, feedback010, rewind010, retry010, editHere)
- app/meshpool_harness/ui/app.js (initTips, addAttachments, renderAttach, attachNote, splitAtt, attTarget, userBody, userText, fillInput, rewindFork)
- app/meshpool_harness/ui/agent_api.py (_save_files, _save_images, rewind, _plain_snippet, nice_title)
- app/meshpool_harness/ui/app.css (line 1241, .dlg .dlgck)

Defects:
- Saving a change to my own attached file fails with 'That file belongs to another chat.' (newcomer)
- Files sent together with a picture disappear from my message (trouble, critic)
- Editing a message sends it again without its picture and files (critic)
- The rewind dialog's checkbox cannot be seen (critic)
- Editing leaves 'Rewound. No files in this chat's folder had changed.' (critic)
- A tooltip is left in the top corner after clicking the pencil (arabic, critic)
- Search results and chat tooltips show meshpool's internal attachment note (newcomer)
- Thumbs down talks about 'agents like this' (newcomer, critic)

GOAL: what a person attached and wrote stays visible, can be corrected, and is sent again complete.

COMMON RULES. Code paths start at app/meshpool_harness/. P = /tmp/claude-0/s/608069629490/scratchpad/tmp (pictures). Work in your own checkout, never in wt/UXSTUDY. Change only the functions listed under files; other people edit other functions of the same files now. Text a person reads goes through T() with a key in both strings/en.json and strings/ar.json, beside related keys; this includes the present English toasts in your functions, for example 'Attached sales.csv'. Do not commit testkit/ui_budget.json. For each defect: see it first in the running app (testkit/dev_app.sh), fix it, add a test, look again after a reload and in Arabic.

1. SAVE MY FILE. New, attach sales.csv, ask 'make a spreadsheet from my sales', click sales.csv in your own message, Edit, add a line, Save. The toast says 'That file belongs to another chat.' and nothing is saved. Picture P/ux1/51.png. Cause: edFetch in editor.js line 13 does not send the x-meshpool-chat header that api() in app.js sends. Result: the edit is saved to that chat's copy. Remove the second request helper if api() can keep the status that the save-conflict check needs; else send the same header. Do not weaken the rule in files_api.py: another chat's file must still be refused, with a test.

2. FILES BESIDE A PICTURE. Attach a picture and costs.xlsx, type a question, send. The message shows only the picture, also after a reload; with six files only the picture shows. The model did get them. Pictures P/ux7/shots/75-attsent.png, P/ux5/shots/17b_steps.png. Causes seen: _save_images() adds its note after a hidden mark (a zero-width space) and _save_files() then adds 'Attached files' behind that mark, where the page cuts the text. Result: the visible 'Attached files' line always stands before the hidden mark, so _pre_user shows it at once and it is saved. Every attached file shows on the message, whether it was already in the folder or not, and the toast 'already in Budget so it was used there' goes away. Do not change emit() or _pre_user(); they belong to UXREPLY.

3. EDIT AND RESEND. In that chat hover the message, click the pencil, change a word, Send. The edit box shows no attachments and the new message has neither file; the person is not told. Pictures P/ux7/shots/88-edit.png, P/ux7/shots/89-resent.png. Cause: editHere() rebuilds attachments only from the 'Attached files' line. Result: the edit box shows every picture and file of the message, each can be removed, and all that stay are sent again. Also for messages saved before this fix, where the chat still has the pictures.

4. REWIND CHECKBOX. Hover one of your messages and click the rewind arrow: the box beside 'Also undo the file changes meshpool made from here on' is 2 by 16 px. Picture P/ux7/shots/87-rewind.png. Cause: 'width:auto' in app.css line 1241. Result: a normal 16 px box, clearly on or off in light and dark.

5. REWOUND LINE. Edit any message and send: 'Rewound. No files in this chat's folder had changed.' stays above it. Picture P/ux7/shots/112-editsent.png. Result: nothing is said when no file changed. When files went back, say which. Your function is Session.rewind(); the words of undo_note() belong to UXFILES, so do not call it when nothing changed.

6. STUCK TOOLTIP. Hover a message, move to the pencil, click within half a second and keep the mouse still: 'Edit and send again' appears at the top left corner over the logo or header buttons and stays. Pictures P/ux4/shots/115-tip4s.png, P/ux7/shots/111-editx.png. Result: show() in initTips does nothing when the element is no longer in the page or has no size, and a click hides the tip and cancels its timer.

7. INTERNAL NOTE. Attach lease.txt, ask 'What does my lease say about the rent?', search 'rent': the result goes on with 'Attached files (in meshpool's attachments for this chat):...'. The chat's tooltip in the sidebar has it too. Picture P/ux1/53.png. Result: cut the note where titles and snippets are made (nice_title and _plain_snippet), also for chats already saved.

8. THUMBS DOWN. The toast says 'meshpool will use agents like this less for this kind of task.' Picture P/ux1/114.png. Result: 'Thanks. Tell meshpool what to change.' and the cursor is in the message box. If the person had a draft there, it stays.
