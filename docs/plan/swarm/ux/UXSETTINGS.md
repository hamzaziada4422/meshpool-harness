# UXSETTINGS

Severity: loses trust

Files:
- app/meshpool_harness/ui/app.js (renderSection: all branches except connectors; drawRules, permRows, permAsk, skillKind, showOnboarding, mpSignIn, mpSignedIn, contextPanel, importPanel, permStep, keyNote, endOnboarding, setupStep, drawPlugins, drawMcpLibrary)
- app/meshpool_harness/ui/settings.js
- app/meshpool_harness/ui/composer.js (accessWords, modeItems, permMenu only)
- app/meshpool_harness/ui/hub.py (everything except search())
- app/meshpool_harness/core/meshpool_signin.py
- app/meshpool_harness/ui/account_api.py
- app/meshpool_harness/core/sandbox.py (PLAIN_NOTICE)
- app/meshpool_harness/ui/workbench.py (models())

Defects:
- Taking a folder away in Settings changes nothing, asks nothing and has no Undo (approver)
- Settings says no folders are in use while I am working in one (critic)
- The three places that explain when meshpool asks do not agree (approver)
- The same permission choice has different names in Settings and in the chat (approver)
- Saved permissions are hidden and written in code (approver)
- Settings, Models: Refresh empties the list (trouble)
- The Account page does not say who is signed in and has no Sign out (newcomer)
- Setup step 2: 'Ask for anything below' with nothing to ask in, and a worry about spending (newcomer)
- The import step has no Back and 'Copy this prompt' seems to do nothing (newcomer)
- Fourteen Appearance settings have no name; Edit, Add, Favorite and Make default repeat without their row (keyboard)
- The settings search does not find Arabic names as people type them (arabic)
- The permission page and other settings are English in Arabic (arabic, part)

GOAL: Settings tells the truth about what meshpool may do, in the same words as the chat, and setup has no dead ends.

COMMON RULES. Code paths start at app/meshpool_harness/. P = /tmp/claude-0/s/608069629490/scratchpad/tmp (pictures). Work in your own checkout, never in wt/UXSTUDY. Change only the functions listed under files; other people edit other functions of the same files now. renderSection is one long if chain: ownership there is per branch. In your first commit move each branch you change into its own function and leave a one-line call; never touch the connectors branch. Text a person reads goes through T() with a key in both strings/en.json and strings/ar.json, beside related keys. Do not commit testkit/ui_budget.json. For each defect: see it first in the running app (testkit/dev_app.sh, testkit/mock_signin.py), fix it, add a test, look again at 1280x800 in English and Arabic.

1. REMOVE A FOLDER. Settings, Permissions and privacy: click the x beside Work docs. It goes at once, the list says 'No folders yet.', but Work docs stays in the sidebar, and a new chat opens there and asks 'Change budget_notes.txt?'. Picture P/ux8/pics/125-chat-after-remove.png. Cause: the data-rmp click (4457) removes only from /api/projects. Result: the x also unlinks the folder from its project (the project page has 'Unlink'), new chats no longer start there, and the message is 'Work docs removed. Your files are not touched. Undo'. Undo puts back both. Chats that already work in that folder say so when opened and ask before they go on.

2. FOLDERS IN USE. Choose a folder with + , Work in a folder, chat in it, open this page: 'No folders yet'. After a reload it is there. Picture P/ux7/shots/63-5.png. Result: the page loads the list from the server each time it opens.

3. ONE TRUTH ABOUT ASKING. Settings: 'reads, runs and writes files in the chat's folder on its own'. The chat: 'meshpool will ask before it changes or runs anything on your computer.' The access menu: 'On some computers it also asks before it runs other commands.' 'Works on its own' used the internet without a word about it. Picture P/ux8/pics/050-access.png. Result: one short sentence per level, held in one place and used in all three. On a computer without the command sandbox (most Linux and Windows; see core/sandbox.py) the sentence says that meshpool asks before it runs commands there. A level that uses the internet without asking says so. Check each sentence against what the app does.

4. ONE SET OF NAMES. Settings: 'Only for risky actions', 'Before every command and change', 'Almost never (Full access)', 'Skip permissions in every chat (dangerous)'. Chat menu: 'Asks before risky steps', 'Edits files freely', 'Works on its own', 'Skip permissions', 'Bypass permissions'. Picture P/ux8/pics/120-set-full.png. Result: the same list with the same names and order in both. Show one 'never asks' level, not two; saved values of the dropped one keep working and show as the one that stays, never as a wider one. Warnings use plain words, no 'rm -rf' or 'force push'. Do not change what any level permits.

5. SAVED PERMISSIONS. After 'Always allow in Work docs' the page says most people never need this, behind a closed 'Advanced rules'; inside it says 'exec_command'. Remove closes the section with no word. Picture P/ux8/pics/039-adv-rules.png. Result: an open list in plain words, 'In Work docs: run <command> without asking', each with Remove and then 'Removed. meshpool will ask again.' Old bare exec_command rules are no longer used (UXALLOW); show them as 'Old rule, not used' with Remove. Writing own rules stays under Advanced.

6. MODELS REFRESH. Settings, Models (8 models), Refresh: the list is blank for good. Picture P/ux5/shots/50_refresh3.png. Result: the old list stays until the new one is there. If the refresh fails, it stays with 'The list could not be refreshed. Check your connection.' Test with the service up and down.

7. WHO AM I. Settings, Account and models shows no email and no Sign out. Picture P/ux1/72.png. meshpool_signin.py line 396 stores the email and no page reads it. Result: 'Signed in as name@example.com' with 'Sign out' beside it; without an email, 'Signed in'. Sign out removes the stored key, asks once, and goes to the sign-in screen. Chats stay on the computer.

8. SETUP STEP 2. The toast says 'You are signed in. Ask for anything below.' on a screen with no box, and 'No spending limit is set...' stands between the heading and the folder choices. Picture P/ux1/06.png. Result: 'You are signed in.' The spending line shows there only when a limit is set.

9. IMPORT STEP. There is no Back; '1. Copy this prompt' writes its answer below the window; 'unless you tick it' shows with nothing to tick. Picture P/ux1/09.png. Result: the same Back link as step 2. The button says 'Copied' for two seconds and is announced. The step says 'Paste it in the other AI app you use, then paste its answer here.' The tick sentence shows only when there are boxes.

10. NAMES FOR SCREEN READERS. Appearance has 14 selects without a name, among them text size, motion and contrast; also 4 in Your data, 1 in Styles, 1 in Code. In Skills 141 buttons are 'Edit', in Models 7 'Make default' and 8 'Favorite', in Custom tools 21 'Add'. Picture P/ux6/shots/set-Appearance-0.png. Result: setRow() gives its title an id and the control aria-labelledby. Row buttons have aria-label with the row's name.

11. SEARCH IN SETTINGS. In Arabic 'إشعارات', 'الاشعارات', 'الذاكره' and 'حجم الخط' find nothing. Picture P/ux4/shots/106-setsearch.png. Result: match the translated names of pages, tabs and rows too, with the article left out and letters folded (أ إ آ to ا, ى to ي, ة to ه, vowel marks dropped). Write this small function in settings.js.

12. ARABIC. Lines in Arabic out of all: Permissions 2 of 18, Account 6 of 17, Instructions 0 of 12, Models 0 of 28, Usage 2 of 22, Agents 0 of 11, About 0 of 5. Picture P/ux4/shots/m-104.png. Result: every line of your branches has a key, permissions first.
