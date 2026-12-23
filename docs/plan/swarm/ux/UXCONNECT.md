# UXCONNECT

Severity: blocks the task

Files:
- app/meshpool_harness/ui/app.js (renderSection, only the branch sec === "connectors", lines 4175-4313)
- app/meshpool_harness/ui/pages.js
- app/meshpool_harness/mcp_apps.py
- app/meshpool_harness/ui/preview.js (brwQuery, brwStop, showSignIn, browserAutoOpen, brwSend, brwTick, brwPoint, brwFlush, panelBrowser only)
- app/meshpool_harness/agent/assistant_mcp_server.py
- app/meshpool_harness/assistant.py (schedule store)
- app/meshpool_harness/ui/agent_api.py (create, _create, run_scheduled)

Defects:
- Connect Outlook never shows the code Microsoft asks for, nor any progress or error (newcomer, approver)
- Connecting Gmail or Google Calendar promises a few clicks and asks for a Google Cloud project (approver)
- The sign-in panel closed with X comes back in the next chat (critic)
- A task scheduled from an ordinary chat opens as a programmer's screen (approver)
- The Scheduled page does not say whether a task ran or how it went (approver)
- The Artifacts page says a file opens 'in its own app' (newcomer, part)
- 56 buttons are all named 'Connect'; file cards on Artifacts are not announced as something to open (keyboard, part)

GOAL: the recommended Connect button works from start to end without searching, and the pages for files, plugins and scheduled tasks say what is true.

COMMON RULES. Code paths start at app/meshpool_harness/. P = /tmp/claude-0/s/608069629490/scratchpad/tmp (pictures). Work in your own checkout, never in wt/UXSTUDY. Change only the functions listed under files; other people edit other functions of the same files now. renderSection is one long if chain: ownership there is per branch. In your first commit move the connectors branch into its own function and leave a one-line call; never touch another branch. Text a person reads goes through T() with a key in both strings/en.json and strings/ar.json, beside related keys; this includes all present English text in pages.js. Do not commit testkit/ui_budget.json. For each defect: see it first in the running app (testkit/dev_app.sh), fix it, add a test, look again at 1280x800 in English and Arabic.

1. OUTLOOK. New, on the card 'Connect Outlook / Recommended' click Connect. Settings opens far down a list of 64 apps at 'Microsoft 365'. The button greys and says Connect again. The browser opens login.microsoft.com/device and asks for a code. The code, the 'Starting the Microsoft sign-in...' line and any error ('sh: 1: ms-365-mcp-server: not found') are written in #cnRes at the top of the list, about 5,200 px above. Pictures P/ux1/83.png, P/ux1/87.png, P/ux8/pics/104-outlook-top.png. Causes: the [data-msdev] click handler at app.js 4294; connectApp() in pages.js 194; raw shell text from mcp_apps.py 1236. Result: coming from the home card, only the one row is shown (search box filled with the app's name; the row says Outlook). The row itself shows, in order: 'Starting the Microsoft sign-in...', then the code in large letters with a Copy button and 'Open the sign-in page', then 'Connected' or a plain error with 'Try again'. When the sign-in page opens in the Browser panel and Settings closes, the code stands above that page too, until the sign-in ends. The code must be on screen before the page asks for it. Shell text goes to the log only: 'Outlook sign-in could not start. Try again.' Do the same for GitHub and Bloomberg, which use the same handler pattern. After success, the home card says connected.

2. GOOGLE. More, Plugins, Connectors: 'Pick a service below to sign in. It takes a few clicks.' Click Gmail: it asks for a project in console.cloud.google.com, a consent screen, a client ID and secret. Picture P/ux8/pics/103-gmail.png. Result: services that sign in directly come first. Gmail, Google Calendar and Google Drive come after them, marked 'Needs setup by your IT person'. Remove the 'few clicks' promise for those. Keep the setup form for the person who does it.

3. SIGN-IN PANEL. Home, Connect Outlook, open Projects while the sign-in page is on the right, open the sign-in again, close it with the X, send a message about something else: the panel is back and the chat list is hidden. Picture P/ux7/shots/107-err.png. Result: the X does what Done does. Put that in one function named endSignIn() in preview.js. UXKEYS calls it from togglePanel when the browser panel closes, and clears S.panelWas there.

4. SCHEDULED FROM CHAT. In the Chat tab with Work docs linked, schedule a task, run it and open the run: Terminal, Changes, Git and CI, 'Not a Git repository', and the app switches to the Code tab. schedules.json has kind code. Picture P/ux8/pics/073-runlater.png. Causes: _create() makes a chat with a linked folder kind code; schedule_task copies the kind but not that the chat came from the Chat tab. Result: a chat started in the Chat tab stays a chat for the page even with a folder, and its scheduled runs do too and are listed under Chat. Do not change which agent does the work. Correct saved tasks made from the Chat tab when they are next run.

5. SCHEDULED PAGE. After Run now the card still shows only 'Active, every weekday at 08:00, next Thu 24 Dec 08:00'. Picture P/ux8/pics/075-sched-after.png. Result: one more line, 'Last run today 19:01: done', 'could not finish' or 'needs you', which opens that run. When the closed-app switch is not available on this computer, say 'Tasks run only while meshpool is open.'

6. ARTIFACTS PAGE. The banner says 'Open one to see it in its own app.' but a preview opens inside meshpool. Picture P/ux1/55.png. Result: remove the sentence. (UXPREVIEW adds 'Open in Word' to the preview.) Each card's file name is a real button, so Space and Enter open it and a screen reader says it can be opened. Picture P/ux6/shots/92-Artifacts.png.

7. NAMES OF BUTTONS. In the Directory give each Connect button the name of its row, 'Connect GitLab'. Picture P/ux6/shots/set-Connectors-0.png.

## Added after G11 was merged (23 December, 20:46)

G11 changed this page: `ui/connectors.js` and `connector_clients.py` are new. Read them first and build on them. Four small points it left belong here:

- Tab from "Set up" skips the guide's fields, because they come before the button.
- The focus is lost after Shopify connects.
- Under 720 px the guide has no pictures.
- In the Arabic interface the service descriptions and "Connect" are in English.
