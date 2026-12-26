# The old faults, checked again

Each fault of `docs/plan/swarm/ux/` UXFILES, UXFAIL, UXSIDEBAR, UXCOMPOSER, UXCONNECT and UXSETTINGS, tried in the running app with the scripted model on 25 December 2026.

- **fixed**: it was still there, and is fixed on this branch. The test failed on the code before.
- **gone**: it was already right. **changed**: right in part, or wrong in another way now. **there**: still wrong. **not checked**: nobody tried it here, so nothing is known.
- Tests are in `app/tests/`, pictures in `pics/`. "old_faults_x" is `test_ui_old_faults_x.py`. Functions are in `app/meshpool_harness/ui/app.js` unless named.

## UXFILES

| | Fault | Now | Shown by | Function |
|---|---|---|---|---|
| 1 | First letter in a new folder called v5 | fixed | test_outname, test_same_name_files_0053 | `outname.py` `_taken` |
| 2 | No Undo when the reply deleted a file of its own | fixed | old_faults_undo | `agent_api._end_cp_turn` |
| 3 | The Undo question says something else than Undo does | fixed | old_faults_undo, `undo_dialog_before.png`, `undo_dialog_after.png` | `undoTurn`, route in `server.py` |
| 4 | "1 file changed" after a delete or a new file | changed: the words are right now; a click on one changed file still opens the list, not the file | old_faults_undo | `changeWords`, `evCheckpoint` |
| 5 | Open panel not redrawn after a reply or Undo | fixed | old_faults_undo | `panelFresh` |
| 6 | "A file you attached is a copy here", files listed twice | fixed | old_faults_small | `panelOutputs` |
| 7 | "No slide file was made" after a delete | changed: quiet after a delete; after Stop not checked | old_faults_undo | `preview.js` `pvExpectNote` |
| 8 | "meshpool kept a copy" without a way to it | fixed: "Show the copies" opens the folder | test_undo_copies | `Session._revert`, `case "status"` |
| 9 | The chat's cost falls after Undo | gone: $0.0021 before and after | seen once in the app | `agent_api.revert` |
| 10 | Icon row above the file card | fixed: the files stand first | test_ui_reply_and_menus_0053 | `preview.js` `pvTurnCards` |
| 11 | Session and Progress show the same in Chat | fixed: Chat has Progress, Artifacts and Browser; what runs in the background, with Stop, stands in Progress | test_ui_persona019, test_ui_signin_panel | `PANELS`, `progressBg` |

## UXFAIL

| | Fault | Now | Shown by | Function |
|---|---|---|---|---|
| 1 | Cut connection | changed: said now, in two long sentences | seen in the app | `core.py`, end of turn (A1) |
| 2 | "None of the steps worked", without why | fixed: the first line of the last error stands beside it | test_audit021_ui, test_undo_copies | `_last_step_error`, `stepsFailed` |
| 3 | A reply that goes silent halfway shows nothing | fixed | old_faults_errors | `workTick` |
| 4 | "A little longer than usual" while the model does not answer | fixed | old_faults_errors | string `calm.retrying` |
| 5 | Blames the internet for a fault of the service | changed: "The model keeps failing" | seen in the app | `core.py` (A1) |
| 6 | Chat too long: repeated lines, and advice that does not help on a first message | fixed: one line, and "Send a shorter part, or attach it as a file." on a first message | test_undo_copies | `core.py` |
| 7 | Model gone, no way to another | fixed | old_faults_errors | `evError` |
| 8 | Empty reply or refused key without Try again | fixed | old_faults_errors | `evError` |
| 9 | "Busy" said twice | gone | seen in the app | `applyEvRaw` |
| 10 | Spending limit without a way to change it | changed: a button now; the sentence is still long | old_faults_errors | `evError`, `usage.py` |
| 11 | Failure not announced to a screen reader | fixed | old_faults_errors | `evError` |
| 12 | Folder moved: every step fails | fixed: said before the message goes, and the words are kept. No "Change folder" button yet | old_faults_errors | `agent_api.session_action` |
| 13 | Folder window empty when the last folder is gone | fixed | old_faults_errors | `server.py`, `dirs` |

## UXSIDEBAR

| | Fault | Now | Shown by | Function |
|---|---|---|---|---|
| 1 | Deleting a chat deletes its files without a word | fixed | old_faults_chats, `delete_chat_before.png`, `delete_chat_after.png` | `confirmDelete` |
| 2 | New files a private question with the last project | fixed. "No project" chosen and not sent is still not remembered | old_faults_sidebar | `newThread` |
| 3 | Typing after opening a chat goes nowhere | fixed | old_faults_box | `openThread` |
| 4 | Jobs cut off by a restart show no mark | fixed | old_faults_chats, `sidebar_marks_after.png` | `agent_api._disk_rows`, `shell.js` `stateOf` |
| 5 | Working and done look the same | fixed: a ring and a full dot. A folded project still shows only "done" | old_faults_sidebar, `sidebar_marks_after.png` | `shell.css` `.dot.run`, `pjRowHTML` |
| 6 | New drawn as the current page | changed: never lit now; an old chat past the first 40 still has no row | old_faults_sidebar | `shell.js` `renderSide` |
| 7 | New keeps an empty panel and hides the chat list | fixed | old_faults_sidebar | `newThread` |
| 8 | Project page: no dates, "on the right" | changed: the words are gone, the dates are not there | code | `projects.js` |
| 9 | Chat rows have no role | fixed: a link, and the open one says so | test_ui_signin_panel | `shell.js` `thHTML` |

## UXCOMPOSER

| | Fault | Now | Shown by | Function |
|---|---|---|---|---|
| 1 | Typing after a folder, plan first or Esc goes nowhere | fixed. Esc leaves the keyboard on the button, and typing there goes into the box | old_faults_box | `shutMenu`, `shell.js` `globalKeys` |
| 2 | "Use $word-document" chips in Chat | not checked from Artifacts; none on a typed request in Chat | seen in the app | `composer.js` |
| 3 | Chips of the old chat stay after New | gone in Chat; Code not checked | seen in the app | `composer.js` |
| 4 | Code commands and "$anthropic-docx" in Chat | fixed: typed in full they still work | test_ui_brand, seen in the app | `CODE_CMDS`, `skillsShown` |
| 5 | The button names a model, the menu ticks Automatic; "General work." three times | fixed | test_ui_reply_and_menus_0053 | `renderBar`, `modelMenu` |
| 6 | Low window: no room for the chat | fixed | old_faults_small, `low_window_after.png` | `shell.css`, last block |
| 7 | Cost shown up to three times | fixed: in Chat under the reply and in Usage only | test_cxo_settings022 | `renderBar` |
| 8 | Two lines under the box | fixed in Chat: the second line is empty unless a goal is set or a task runs | seen in the app | `renderBar` |
| 9 | "Recommended" too faint | changed: the fading is removed; the contrast was not measured | code | `memory.css` |
| 10 | Focus lost when a chip goes | fixed for plan first; other chips not checked | old_faults_box | `shell.js` `morphKids` |

## UXCONNECT

| | Fault | Now | Shown by | Function |
|---|---|---|---|---|
| 1 | Outlook sign-in: the code is shown far up the page | not checked: needs a real sign-in | | `renderSection("connectors")` |
| 2 | Google: "a few clicks" | changed: that sentence was not found; the order of services not checked | code | `pages.js` |
| 3 | Sign-in panel comes back after it was closed | fixed: its X does what Done does | test_ui_signin_panel | `endSignIn` |
| 4 | A task made in Chat runs as Code | not checked | | `agent_api._create` |
| 5 | Scheduled page without the last run | not checked: no task had run | | `pages.js` |
| 6 | "Open one to see it in its own app" | fixed. File names are still not buttons | code | `pages.js` |
| 7 | Connect buttons without the name of the app | fixed | old_faults_sidebar | `settings.js` `nameRows` |

## UXSETTINGS

| | Fault | Now | Shown by | Function |
|---|---|---|---|---|
| 1 | Removing a folder changes nothing | fixed, with Undo. Old chats of that folder go on in it without a word | old_faults_box | `renderSection`, `project_store.unlink_folder` |
| 2 | Folder in use missing from the list | gone: right when the page is opened again | seen in the app | `renderSection` |
| 3 | Three descriptions of when it asks | changed: one list in both places | seen in the app | `settings.js` |
| 4 | Two sets of names, and two levels that never ask | changed: one set of names; "Skip permissions" and "Bypass permissions" are both still there | seen in the app | `settings.js` |
| 5 | Saved permissions hidden under "Advanced rules" | fixed: they stand in plain words | test_ui_reply_and_menus_0053 | `renderSection` |
| 6 | Refresh empties the list of models | fixed. It did so even when it worked: the new list was drawn into the page about to go. Any Settings page that redraws itself could do the same | old_faults_small | `shell.js` `refreshModels`, `company.js` `newPage` |
| 7 | No email, no Sign out | there | `account.png` | `renderSection("general")` |
| 8 | Setup step 2: "Ask for anything below" | changed: it says "You are signed in."; the spending line not checked | code | `showOnboarding` |
| 9 | Import step without Back | not checked | | setup pages |
| 10 | Choices and buttons without a name for a screen reader | fixed on Appearance, Models, Directory and Skills, the four pages the test opens. Custom tools has the same code but was not tested | old_faults_sidebar | `setRow`, `nameRows` |
| 11 | Arabic search in Settings finds nothing | not checked: no letter folding found in `settings.js` | code | `settings.js` |
| 12 | Settings lines without Arabic | not checked | | `strings/ar.json` |
