# Parity: what people do, and how meshpool does today

Made 23 December 2026 on `swarm/PARITY`, at `2c63383e`. The features session keeps this page; every session updates the rows of its own items.

## How to read it

- Tasks come (but for three, marked in the sources) from the public documentation of Claude's desktop app and are written in our own words. The number after a task is its source, listed at the end.
- How often is a judgement, not a measurement.
- **On par** means: the writer of this page, who built none of it, did the task in the running app and it was as good as the documentation says Claude's is. Claude's own app was not run beside it. The model was a script, so **the quality of answers is not measured in any row**.
- **Done, not yet tried by a second person**: the app has it, and nobody outside its building has done the whole task here. **Being built**: an item of this run is under way. **Gap**: nothing is under way yet, even if an item is waiting.
- "Tests exist, not run" means that I saw the test file and did not run it. "From the brief" and "from the study" mean that others saw it, not me.
- All checks were on Linux in a browser window. Nothing here was tried on Windows or on a Mac.

## Counts

104 tasks.

| State | Rows |
|---|---|
| on par | 16 |
| done, not yet tried by a second person | 30 |
| being built | 32 |
| gap | 26 |

45 rows were checked by doing them in the running app. For 17 more only a part was seen there, such as a menu or a button.

## Tasks

| No. | Group | Task | How often | How meshpool does today | How checked | What is missing | Item | State |
|---|---|---|---|---|---|---|---|---|
| 1 | Ask and answer | Ask a quick question and get a short answer [1] | daily | does it: the answer comes at once, with nothing to choose first | seen in the running app | nothing | none | on par |
| 2 | Ask and answer | Read an answer with headings, lists and tables without stray signs [1] | daily | partly: tables and simple lists are fine, but nested lists, struck text and check boxes show as typed | seen in the running app for a table and a numbered list; the rest from the brief, section 6.3 | a proper text parser | B8 | being built |
| 3 | Ask and answer | Copy an answer into an email or a document [1] | daily | partly: copy works, but the paste brings Markdown signs along | copy seen in the running app; the signs from the brief, B9 | formatted text on the clipboard | B9 | being built |
| 4 | Ask and answer | Reword my question after seeing the answer [3] | daily | does it: the message is edited in place, says what will be replaced, and the new answer takes its place | seen in the running app | nothing | none | on par |
| 5 | Ask and answer | Get another try at the same answer [4] | daily | does it: one press, and the old answer is replaced | seen in the running app | nothing | none | on par |
| 6 | Ask and answer | Stop an answer that goes the wrong way and redirect it [1] | daily | partly: stopping works and what I had typed is kept for my next message, but the steps still look odd after a stop | seen in the running app | the next answer in its own place; no false warning after a stop | UXREPLY, UXSTEPS | being built |
| 7 | Ask and answer | Add something while it is still working [5] | daily | does it: the addition waits visibly, can be taken back, or can be sent at once | seen in the running app | nothing | none | on par |
| 8 | Ask and answer | Start a second question while a long job runs [6] | daily | does it: a new chat answered while the first kept counting | seen in the running app | nothing | none | on par |
| 9 | Ask and answer | Get today's facts from the web, with where they came from [9] | daily | does it according to the code: search, page reading and sources | tests exist (test_forge_cold_research.py and others), not run; no internet here | a try with real internet | 7.2 | done, not yet tried by a second person |
| 10 | Ask and answer | Get an answer in Arabic that reads correctly [11] | daily | partly: a short Arabic answer runs right to left as it should; mixed lines, numbers and code do not | short answer seen in the running app; the rest from the study page UXARABIC | mixed text, code, handles, untranslated screens | UXARABIC | being built |
| 11 | Ask and answer | Follow a sum or formula in the answer [2] | weekly | partly: a formula on its own line is drawn, one inside a sentence shows as `$A = P(1 + r/n)^{nt}$` | seen in the running app | formulas inside a sentence | B8 | being built |
| 12 | Ask and answer | Pick an answer from offered choices when it needs to know more [7] | weekly | partly: the app has a card for questions, but in the two everyday chats I tried the question tool was not on offer and the question failed | seen in the running app | the question tool in every kind of chat | INTENT | being built |
| 13 | Ask and answer | Pick a stronger model or more effort for a hard question [8] | weekly | does it: a short menu names each model with a plain reason | menu seen in the running app; no switch made | nothing found | G10 (measuring which is best) | done, not yet tried by a second person |
| 14 | Ask and answer | Get a deep comparison written from many sources [10] | weekly | does it according to the code, as a longer research job | tests exist, not run; no internet here | a try with real internet; answers are not measured | 7.2 | done, not yet tried by a second person |
| 15 | Pictures, screen and voice | Ask about a screenshot or photo I have [12] | daily | does it: added from the file window or pasted, the picture goes along with the question | seen in the running app (how well a model reads it is not measured) | nothing | none | on par |
| 16 | Pictures, screen and voice | Ask about what is on my screen right now, from any app [13] | daily | no: I must take the picture myself, switch to meshpool and paste it | read in the code: no shortcut and no screen capture in the message box | a shortcut, area capture, small window | G3 | gap |
| 17 | Pictures, screen and voice | Ask something without leaving the app I am in [13] | daily | no: meshpool can only be used in its own window | read in the code | a small window over other apps | G3 | gap |
| 18 | Pictures, screen and voice | Speak my message in place of typing it [13] | daily | no: there is no microphone | seen in the running app and read in the code | dictation, English and Arabic | G2 | gap |
| 19 | Pictures, screen and voice | Hear an answer read aloud [14] | weekly | no | read in the code | read aloud on each reply | G2 | gap |
| 20 | Pictures, screen and voice | Talk with it back and forth, hands free [14] | weekly | no | read in the code | a spoken conversation; G2 covers only dictation and reading aloud | none | gap |
| 21 | Pictures, screen and voice | Dictate or have text rewritten inside another app [15] | weekly | no, except inside Word, Excel and PowerPoint through the add-in | read in the code | typing at the cursor in other apps | none (G3 brings selected text in, but nothing back) | gap |
| 22 | Pictures, screen and voice | Turn a recording of a meeting into minutes [16] | weekly | partly: audio files are read when the account has a speech model | test exists (test_transcribe.py), not run; my test file held no speech | a try with a real recording | none | done, not yet tried by a second person |
| 23 | Pictures, screen and voice | Get a picture or illustration made [17] | weekly | no: a chat has no tool for it. Claude's own page says it makes no photos either, so this would go beyond it | seen in the running app: the request failed | picture tool | G1 | being built |
| 24 | Pictures, screen and voice | See a diagram of a process in the answer [18] | weekly | does it: the flow chart is drawn in the reply | seen in the running app | saving the diagram as a picture | G4 | done, not yet tried by a second person |
| 25 | Pictures, screen and voice | See my numbers as a chart in the answer [18] | weekly | partly: a plain pale bar chart, with no values on hover and no way to keep it | seen in the running app | good charts, hover, save as picture | G4 | gap |
| 26 | Pictures, screen and voice | Play with the numbers in an answer (sliders, buttons) [18] | rare | no: only as a separate web page file | read in the code | small widgets in the reply | G4 | gap |
| 27 | Pictures, screen and voice | Look up weather or a recipe as a neat card [7] | rare | partly: as text | not checked | cards | none | gap |
| 28 | My files | Hand over a file by dropping it on the chat [12] | daily | does it: the file shows as a chip that can be removed | seen in the running app | nothing | none | on par |
| 29 | My files | Get the main points of a long PDF [16] | daily | does it: with the report in my folder it was read and answered in one step | seen in the running app (4 page PDF; answers are not measured) | a try with a really long one | none | done, not yet tried by a second person |
| 30 | My files | Open the finished file in Word, Excel or PowerPoint [16] | daily | does it according to the card: a button for the right program | button seen in the running app; no Office on this computer | a try on Windows and Mac | P2 | done, not yet tried by a second person |
| 31 | My files | Look at a finished sheet or deck without opening Office [20] | daily | partly: the sheet opens with formulas on click and slides open as pages, but the study found defects around it | seen in the running app | twelve smaller defects from the study | UXPREVIEW | being built |
| 32 | My files | Turn a report into a Word memo [16] | weekly | partly: the memo is made and gets a card, but notes such as 'Hermes agent is not available' and three format warnings stood beside a good file | seen in the running app | the false notes | UXSTEPS | being built |
| 33 | My files | Turn a report into a deck [6] | weekly | partly: the app has a full slide engine, checks and follow-ups | read in the code; the mock model cannot write a deck | slide quality work of this run | DK1 to DK16, B3 | being built |
| 34 | My files | Turn a table into a workbook with working totals [16] | weekly | does it: made, checked, opened beside the chat, total correct | seen in the running app | nothing | EXCEL (goes further) | on par |
| 35 | My files | Ask for the same thing as a PDF too [16] | weekly | does it: the PDF came with its own card | seen in the running app | nothing | none | on par |
| 36 | My files | Change one term in my contract and nothing else [16] | weekly | does it: only that sentence changed in my own file, with Undo | seen in the running app | nothing | none | on par |
| 37 | My files | Then change a number in my budget, in the same chat [16] | weekly | no: after I had named the Word file, the change to the workbook was refused out of sight, and the reply said it was done | seen in the running app: Budget.xlsx did not change; core.py `_scope_guard` | drop the rule that looks only at earlier file names; never show a false 'done' | T2A, EDITS, CORRECT | being built |
| 38 | My files | Change a number in my workbook when it is the first request [19] | weekly | does it: the cell changed and the file still opens | seen in the running app | nothing | none | on par |
| 39 | My files | Fix the title of slide 3 in a deck I brought [16] | weekly | partly: replacing words works; choosing a slide, a layout or a chart does not | seen in the running app for the words; the rest from the brief, B6 | changes aimed at one slide | B6 | being built |
| 40 | My files | Get several files at once and send them on as one zip [16] | weekly | no: the zip of a Word file and a PDF was refused with a message meant for reading files, and the reply said both were in it | seen in the running app | the refusal; a card for the zip | B1B2, T2A, F2 | being built |
| 41 | My files | Save all files of an answer in one go [16] | weekly | no: each card has its own download | seen in the running app | Download all | F2 (G7) | gap |
| 42 | My files | Read tables out of a PDF or a scan into a sheet [16] | weekly | does it according to the code, on this computer | tests exist (test_scan_pages_and_journal.py, test_ocrtable.py), not run | a try by a second person | none | done, not yet tried by a second person |
| 43 | My files | Compare two versions of a document [16] | weekly | partly: a workbook comparison exists; for text it depends on the model | read in the code | a clear before and after view | REVIEWEDITS | being built |
| 44 | My files | Translate a document and keep its layout [16] | weekly | partly: no tool of its own | read in the code | translation in place | WORD, B6 | being built |
| 45 | My files | Ask about an unusual file (calendar, slides from a Mac, mail archive) [12] | weekly | partly: several kinds are not read | from the brief, G8 | more kinds, or a plain sentence | G8 | being built |
| 46 | My files | Analyse a data file and find what stands out [16] | weekly | does it according to the code | read in the code; the mock model cannot do it | a try with a live model | O3 | done, not yet tried by a second person |
| 47 | My files | See what was changed and take it back [5] | weekly | partly: Undo named the file and brought it back, but it also removes later replies, and one single change cannot be taken back | seen in the running app | undo one change on its own | REVIEWEDITS, UXFILES | being built |
| 48 | My files | Tidy a messy folder by kind [6] | rare | does it: asked first, then sorted the files into folders | seen in the running app | nothing | none | on par |
| 49 | Things it makes | Get a small web page or tool made and use it at once [3] | weekly | no: the page opens beside the chat, but without its style file and scripts | seen in the running app: the red heading stayed black | files that belong to a page | B5 | being built |
| 50 | Things it makes | Ask for a change and see it at once [3] | weekly | does it: the open page changed after the request, apart from its style file (row above) | seen in the running app | nothing more than B5 | B5 | being built |
| 51 | Things it makes | Point at one part and say what to change [3] | weekly | partly: 'Change this slide' exists for decks; for text and pages I must describe the place | seen in the running app for the button; read in the code | select a part and ask | G5 | gap |
| 52 | Things it makes | Type a small correction into the result myself [3] | weekly | partly: a web page can be edited as code; Word, Excel and slides open in Office | button seen in the running app | direct editing of text | G5 | gap |
| 53 | Things it makes | Go back to the version before last [3] | weekly | partly: only by undoing whole replies | read in the code: no version list in the preview | versions, compare, restore | G5 | gap |
| 54 | Things it makes | Find something it made for me weeks ago [21] | weekly | does it: one page with all files, by kind, with the chat each came from | seen in the running app | nothing | none | on par |
| 55 | Things it makes | Send a page to someone who has no account [22] | weekly | partly: I can send the single file; a page of several files breaks | read in the code | one file that works offline, or a zip | G6 | gap |
| 56 | Things it makes | Keep my company's look on everything it makes [24] | weekly | does it according to the code: Company and brand, slide library | menus seen in the running app; tests exist (test_brand.py), not run | better templates | MASTERS | done, not yet tried by a second person |
| 57 | Things it makes | Work on one document together with others [3] | rare | no: there is no server for it | read in the code | shared documents | none | gap |
| 58 | Things it makes | Keep a small tracker that remembers what I enter [3] | rare | no: a page forgets when it is closed | read in the code | saved data for a page | none | gap |
| 59 | Things it makes | Use something it made as its own app window [23] | rare | no, only in the browser | read in the code | install as an app | none | gap |
| 60 | Picking up earlier work | Pick up yesterday's chat where I left it [20] | daily | partly: it opens and goes on in the same thread, but what I type right after opening is lost | seen in the running app; the lost typing from the study | the cursor in the message box | UXSIDEBAR | being built |
| 61 | Picking up earlier work | Find an old chat by a word I remember [21] | daily | partly: a word finds the chats, but the chat with the exact title came second and Enter opened the wrong one | seen in the running app | exact title first | none (suggest: first small step of G12) | gap |
| 62 | Picking up earlier work | Tell it once how I like things and have it remember [25] | daily | does it: saved, shown on a page in plain words, with the chat it came from | seen in the running app | nothing | none | on par |
| 63 | Picking up earlier work | Go on with the same chat on my phone or another computer [20] | daily | no: everything stays on one computer | read in the code | a server and a phone app | none (outside this run) | gap |
| 64 | Picking up earlier work | Not lose a message I had half typed [4] | daily | does it: still there after opening another chat | seen in the running app | nothing | none | on par |
| 65 | Picking up earlier work | Find an old chat when I do not remember the words [25] | weekly | no: 'when do the directors get together' listed the newest chats as if they matched | seen in the running app | search by meaning; say when nothing matches | G12 | gap |
| 66 | Picking up earlier work | Ask 'what did we decide about X' in a new chat [25] | weekly | does it: the assistant can look through earlier chats | scripted in the running app: the step ran; whether a model finds the right chat is not measured | a link to the chat it came from | G12 | done, not yet tried by a second person |
| 67 | Picking up earlier work | Keep the chats, files and rules of one client together [27] | weekly | does it: project made, instructions saved, chat added | seen in the running app; I did not check that a chat follows the instructions | dates on the project page | UXSIDEBAR | done, not yet tried by a second person |
| 68 | Picking up earlier work | Try another direction without losing the first [6] | weekly | does it: a copy of the chat from any point | seen in the running app (Claude's newest version no longer offers this) | nothing | none | on par |
| 69 | Picking up earlier work | Rename, pin, archive or remove a chat [28] | weekly | partly: renaming works at once; removing says files stay, though a chat's own files go with it | rename and the question before removing seen in the running app; the rest from the study | a true sentence about files | UXSIDEBAR | being built |
| 70 | Picking up earlier work | Have a chat that leaves no trace [29] | weekly | does it: the setting switched on by keyboard and the chat worked | switching on seen in the running app; I did not check what stays on disk | a check of what is left | P3 | done, not yet tried by a second person |
| 71 | Picking up earlier work | Send a chat or an answer to a colleague [30] | weekly | partly: only as a Markdown file or text | seen in the running app | PDF, Word and web page | G6 | gap |
| 72 | Picking up earlier work | See, correct or delete what it knows about me [25] | rare | does it: memory page with search and history | page seen in the running app; no entry deleted | a try by a second person | none | done, not yet tried by a second person |
| 73 | Picking up earlier work | Bring over what another assistant knows about me [26] | rare | does it according to the code | tests exist (test_memory_import.py, test_chat_import.py), not run | a try with a real file | none | done, not yet tried by a second person |
| 74 | Picking up earlier work | Clear out many old chats at once [28] | rare | partly: one by one, or all of them | read in the code | choose several | none | gap |
| 75 | Picking up earlier work | Take all my data with me [31] | rare | does it according to the code: a zip from Settings | read in the code | a try by a second person | none | done, not yet tried by a second person |
| 76 | My other apps and the web | Find a mail and draft an answer [32] | daily | partly: Outlook has a guided start, but its sign-in shows no code; Gmail needs the person to register an app first | from the brief, G11, and the study | sign-in that works in a minute | G11, UXCONNECT | being built |
| 77 | My other apps and the web | Ask what is in my calendar and add a meeting [33] | daily | partly: same obstacle | from the brief, G11 | same | G11, UXCONNECT | being built |
| 78 | My other apps and the web | Work from a file in Google Drive or OneDrive [34] | weekly | partly: same obstacle | from the brief, G11 | same | G11, UXCONNECT | being built |
| 79 | My other apps and the web | Catch up on messages from my team's chat app [6] | weekly | partly: Slack needs the person's own registration | from the brief, G11 | same | G11 | being built |
| 80 | My other apps and the web | Use an app's own screen inside the chat [35] | weekly | no | read in the code | app screens in a reply | none | gap |
| 81 | My other apps and the web | Have it save the file to my cloud folder [36] | weekly | partly: depends on the connected app | not checked | a try with a real account | G11 | gap |
| 82 | My other apps and the web | Have it look something up on a website and fill in a form [37] | weekly | partly: it opened my test form, but the questions showed raw tool names and code | seen in the running app | plain questions | UXCARD, UXALLOW | being built |
| 83 | My other apps and the web | Stay signed in on a site it uses for me [37] | weekly | does it according to the code | test exists (test_browser_e2e.py), not run | a secure form for the password | none | done, not yet tried by a second person |
| 84 | My other apps and the web | Get help inside my open Word, Excel or PowerPoint file [39] | weekly | does it according to the code | test exists (test_office_live.py), not run; no Office here | a try in real Office | none | done, not yet tried by a second person |
| 85 | My other apps and the web | Connect a work app by signing in [35] | rare | does it according to the page: 64 apps with search and groups | page seen in the running app; tests exist (test_connectors_auth_ws12.py), not run; no real account | a try with real accounts | G11 | done, not yet tried by a second person |
| 86 | My other apps and the web | Let it use a program on my computer that has no connection [38] | rare | does it according to the code | test exists (test_computer_backends.py), not run; no desktop here | a try on Windows and Mac | P2 | done, not yet tried by a second person |
| 87 | Work that goes on without me | Get a reminder or report every weekday morning [40] | weekly | does it: set up from one sentence, listed with the next time | seen in the running app; I did not wait for a run | nothing found | 7.2 | done, not yet tried by a second person |
| 88 | Work that goes on without me | Have that report made while my computer is off [40] | weekly | no: it runs only while the computer is on | read in the code | a server | none (outside this run) | gap |
| 89 | Work that goes on without me | Leave a long job and be told when it is done [5] | weekly | does it according to the settings | settings seen; tests exist (test_notify_own_name.py), not run | a try on Windows and Mac | P2 | done, not yet tried by a second person |
| 90 | Work that goes on without me | See how far a long job is [5] | weekly | partly: its steps are shown, not what I asked for | steps seen in the running app | a list of the things asked for | INTENT (G9) | being built |
| 91 | Work that goes on without me | Come back after a crash or restart and go on [24] | rare | partly: the chat is kept, but nothing marks the cut off job | from the study, UXSIDEBAR | a mark and going on from the same step | UXSIDEBAR, P1 | being built |
| 92 | Work that goes on without me | Understand what went wrong when the service fails [4] | rare | does it: one plain sentence and 'Try again', though only after 31 seconds | seen in the running app (server error) | shorter wait; the dropped connection case | UXFAIL | being built |
| 93 | Trust and set up | Decide what it may do without asking me [41] | weekly | partly: a delete asks clearly, but 'Always allow' on a small edit covers far more than it says | the question seen in the running app; the rest from the study | a rule as narrow as its words | UXALLOW | being built |
| 94 | Trust and set up | See its plan before it starts [5] | weekly | partly: the plan came first, with 'Build this plan' and 'Keep planning', but typing right after choosing it goes nowhere | seen in the running app; the lost typing from the study | the cursor in the message box | UXCOMPOSER | being built |
| 95 | Trust and set up | Teach it how I do a task and reuse that [43] | weekly | does it according to the code: skills and teaching | test exists (test_teach.py), not run | a try by a second person | none | done, not yet tried by a second person |
| 96 | Trust and set up | Set my own tone and rules for every chat [42] | rare | does it according to the settings: styles and instructions | menus seen in the running app; no style tried | a try by a second person | none | done, not yet tried by a second person |
| 97 | Trust and set up | Add a ready set of skills for my job [44] | rare | does it: bundles for finance, legal and sales with a switch | page seen in the running app; none installed | a try by a second person | none | done, not yet tried by a second person |
| 98 | Trust and set up | Choose dark or light, text size and language [45] | rare | partly: all three are there; the app itself calls its Arabic a draft | page seen in the running app | the rest of the Arabic | UXARABIC | being built |
| 99 | Trust and set up | Have quiet hours and few interruptions [46] | rare | does it according to the settings | read in the text of the settings | reminders to take a break are missing | none | done, not yet tried by a second person |
| 100 | Trust and set up | Look back at what I did this month [47] | rare | does it: a private page with files and habits | seen in the running app with one day of use | a try with a month of real use | none | done, not yet tried by a second person |
| 101 | Trust and set up | Open the app at a given question from a link [48] | rare | no | read in the code | links that open the app | none | gap |
| 102 | Code | Have a mistake in my project found and fixed, and review the change [5] | daily for developers | does it according to the code: Code mode with changes, terminal and Git | start page seen in the running app; tests exist (test_git_panel.py), not run | a try by a developer | none | done, not yet tried by a second person |
| 103 | Code | Work on two changes at once without mixing them [5] | weekly for developers | does it according to the code: isolated copy | tests exist (test_worktrees.py), not run | a try by a developer | none | done, not yet tried by a second person |
| 104 | Code | Follow a pull request until its checks pass [5] | weekly for developers | does it according to the code | tests exist (test_pr_view.py), not run; no GitHub sign-in here | a try with a real repository | none | done, not yet tried by a second person |

## Three defects to pass on today

1. **A normal edit is refused and reported as done** (row 37). Ask for a change in Contract.docx, then "Set Q2 travel to 15 in the budget" in the same chat. `_scope_guard` in `core.py` sees that only a document was named so far and answers the model "Not run: the user asked for a document, not a change to Budget.xlsx". The person sees no step and no warning, only "Q2 travel is now 15". The file is unchanged. A better model may say so honestly, but the refusal itself is wrong. For T2A, EDITS and CORRECT.
2. **Zipping Office files is refused** (row 40). `python3 -m zipfile -c both.zip 'Annual memo.docx' 'Annual memo.pdf'` gets the answer that Office files are read with another tool. The reply said "Both are in both.zip". A small warning, "None of the steps worked", stood above it. For T2A and F2. Only this command was tried, not `zip`.
3. **Search shows chats that do not match** (row 65, row 61). A sentence with no match lists the newest chats. "Annual memo" puts another chat above the one with that exact title, and Enter opens it. For G12.

## The ten gaps that matter most to people

Ranked by how often the task comes up, how much is lost when it fails, and whether the person can get round it. States "gap" and "being built" both count.

1. **Edits that are refused and reported as done** (row 37; T2A, EDITS, CORRECT). A wrong "done" on someone's own budget costs more trust than any missing feature.
2. **Mail, calendar and cloud files that take a developer to connect** (row 76, row 77, row 78; G11, UXCONNECT). Daily work for most office people, and there is no way round it. Part of it waits for the owner's registrations.
3. **Several files as one result** (row 40, row 41; B1B2, T2A, F2). It is the last step of many jobs, and it fails at the moment of handing over.
4. **Approvals wider than their words** (row 93; UXALLOW). People press it once and lose the protection without knowing.
5. **Asking from any app, with what is on the screen** (row 16, row 17; G3). It is the main reason to have a desktop app and not a web page. The way round is several steps, many times a day.
6. **Speaking in place of typing** (row 18, row 19; G2). Daily for those who use it, and for some people the only comfortable way. Typing is a way round for the others.
7. **Answers that paste and read badly** (row 3, row 2; B9, B8). Small each time, but every person meets it every day.
8. **Pages that open without their style and scripts** (row 49; B5). The thing asked for looks broken at first sight.
9. **Handing an answer to someone else** (row 71, row 55; G6). Weekly, and a Markdown file is of no use to most colleagues.
10. **Going on from a phone or with the computer off** (row 63, row 88; none). Many people would want it, but it needs a server and a phone app. It ranks last only because this run cannot close it.

Just below: charts in a reply (G4), versions and editing one part (G5), search by meaning (G12).

## Is a gap without an item more important than the features queue?

**No gap without an item should push one of the queue aside.** The large ones (phone, computer off, working together) need a server. The others (spoken conversation, typing into other apps, app screens in the chat, pages that keep data) are weekly or rare, and the first two build on G2 and G3 anyway.

Two things should still go before the queue:

- The two refusals above. They belong to items of the lead, but this exact case may not be known there. They matter more than anything in the queue. The features session should report them and not change `core.py` itself.
- One small fix without an item: the exact title first, and "nothing found" when nothing matches (row 61). It is a daily task and a small change, so it need not wait for the rest of G12.

## Recommended order for the features session

The queue was G2, G12, G4, G3, G6, F2, G5. G8, G11 and G1 come first, as they are nearly finished; G11 is the most valuable of the three. I recommend:

1. **F2, bundles and Download all.** From sixth to first. It completes work people already do with success, is small, and today ends in a refusal and a false "done". It needs B1B2 and the zip refusal fixed by the lead.
2. **G2, speech.** Its failing tests exist, it is a daily habit, and the small window of G3 needs the same microphone.
3. **G3, quick window.** The clearest difference between a desktop app and a web page. It needs a try on a real Mac and Windows computer, which this run does not have, so an early start leaves time to find one.
4. **G6, export to PDF, Word and web page.** Weekly for almost everyone who works with others, and mostly built from parts the app has.
5. **G4, charts and widgets.** Diagrams and simple charts already appear, so this makes something better and does not add something missing. Do charts and "Save as picture" first, widgets last.
6. **G5, artifacts.** Valuable but large, and it must wait for B5. Versions and restore first.
7. **G12, search by meaning.** Last, once the small fix above is in: words find most chats, and the assistant can already look through old chats when asked.

F2, G2 and G3 can run at the same time if they touch different files. How sure I am: high for F2 first and for G12 after G2 and G3; low for the order of G4 and G5.

## What could not be checked

- Windows and Mac: Open in Word, notifications, computer use, the Office add-in, dropping files from the desktop.
- Anything with a real account or the internet: mail, calendar, drives, web search, research, GitHub.
- Anything that needs a real model: decks, data analysis, whether it finds the right old chat, all answer quality.
- A scheduled task actually running, restart after a crash, what an incognito chat leaves on disk.
- Claude's own app. The comparison is with its documentation. Its release notes were read from 19 November to 22 December 2026 only.

## Sources

Read on 23 December 2026, unless marked: "title only" means that the page is listed in the help centre or the documentation index and was not opened, so what it says about the task is taken from its title and from other pages.

1. https://support.claude.com/en/articles/16761823-claude-cowork-and-chat-are-one-claude
2. https://support.claude.com/en/articles/10366421-how-does-claude-handle-mathematical-equations-and-calculations (title only)
3. https://support.claude.com/en/articles/17153992-what-are-artifacts-and-how-do-i-use-them
4. No page found that describes this. It is an everyday need that I added.
5. https://code.claude.com/docs/en/desktop
6. https://claude.com/docs/cowork/overview.md
7. https://support.claude.com/en/articles/13641943-visual-and-interactive-content
8. https://support.claude.com/en/articles/8664678-change-the-model-effort-and-thinking-settings
9. https://support.claude.com/en/articles/10684626-enable-and-use-web-search (title only)
10. https://support.claude.com/en/articles/11088861-use-research-on-claude
11. https://support.claude.com/en/articles/10769299-how-to-use-claude-in-your-preferred-language (title only)
12. https://support.claude.com/en/articles/8241126-upload-files-to-claude
13. https://support.claude.com/en/articles/12626668-use-quick-entry-with-claude-desktop-on-mac
14. https://support.claude.com/en/articles/11101966-use-voice-mode
15. https://support.claude.com/en/articles/18981055-use-quick-write-in-claude-desktop
16. https://support.claude.com/en/articles/12111783-create-and-edit-files-with-claude
17. https://support.claude.com/en/articles/9002504-can-claude-produce-images
18. https://support.claude.com/en/articles/13979539-custom-visuals-in-chat-and-cowork
19. https://support.claude.com/en/articles/18324300-get-started-with-claude-sheets (title only)
20. https://claude.com/docs/cowork/surfaces.md
21. https://support.claude.com/en/articles/18694317-get-started-with-the-new-look-in-claude
22. https://support.claude.com/en/articles/9547008-share-artifacts (title only)
23. https://support.claude.com/en/articles/18516354-install-an-artifact-as-an-app (title only)
24. https://claude.com/docs/cowork/changelog.md
25. https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context
26. https://support.claude.com/en/articles/12123587-import-and-export-your-memory-from-claude (title only)
27. https://support.claude.com/en/articles/9517075-what-are-projects
28. https://support.claude.com/en/articles/8230524-delete-or-rename-a-conversation
29. https://support.claude.com/en/articles/12260368-use-incognito-chats
30. https://support.claude.com/en/articles/10593882-share-and-unshare-chats (title only)
31. https://support.claude.com/en/articles/9450526-export-your-claude-data (title only)
32. https://claude.com/docs/connectors/google/gmail.md
33. https://claude.com/docs/connectors/google/calendar.md (title only)
34. https://claude.com/docs/connectors/google/drive.md (title only)
35. https://claude.com/docs/connectors/interactive.md
36. https://support.claude.com/en/articles/18534325-send-files-to-connected-apps-and-save-files-from-them (title only)
37. https://claude.com/docs/cowork/built-in-browser.md
38. https://support.claude.com/en/articles/14128542-let-claude-use-your-computer-in-cowork
39. https://claude.com/docs/cowork/safety.md#excel-and-powerpoint-add-ins
40. https://claude.com/docs/cowork/scheduled-tasks.md
41. https://claude.com/docs/cowork/safety.md
42. https://support.claude.com/en/articles/10185728-use-claude-s-personalization-features
43. https://support.claude.com/en/articles/12512198-how-to-create-custom-skills (title only)
44. https://support.claude.com/en/articles/13837440-use-plugins-in-claude (title only)
45. https://support.claude.com/en/articles/8887527-customizing-your-appearance-settings (title only)
46. https://support.claude.com/en/articles/15672868-set-break-reminders-and-quiet-hours (title only)
47. https://support.claude.com/en/articles/15672559-see-your-monthly-recap (title only)
48. https://support.claude.com/en/articles/14729294-open-claude-desktop-with-a-link (title only)
