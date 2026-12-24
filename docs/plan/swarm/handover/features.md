# Features session

Branch `swarm/cloud-features`. Order: G8, G11, G1, G2, G12, then F2 (with G7), G3, G6, G4, G5 (after B5 is merged by the lead). Changed on 23 December after `../parity.md`: several files as one result, and asking from any app, matter to people more often than charts in a reply.
Only this session edits this page. After a restart: do the setup in `README.md`, make local branches for the pushed `swarm/ITEM` branches (`git branch --track`), then go on from the table. One workflow per item (`tools/lanes.js`), three items at a time.

| Item | State | Commit | Open points |
|---|---|---|---|
| G8 more file types | merged, with the lead; G8B (weak models) merged here, handed to the lead | 386bf366, 4df11b34 and the commit after it | A part of a long table carries a line meant for the model into the search index (`finder/index.py` should ask for `person=True`) |
| ARFILES sentences about files in Arabic | merged, handed to the lead | 7b4cfa86 | A file that may not be read (no permission) still shows Python's English text, and a Word or PDF file then is called damaged |
| G11 connectors | merged | 3ad3aa35, and the commit after it | See below |
| G1 pictures in chat | with the lead; G1B failed four reviews because it read the words of replies, and is being cut down to facts | 1538f5f7 | By choice, a logo or icon asked for in a Code chat on Codex or Pi stays there |
| G2 speech | merged, handed to the lead | 7824fd47 | Try with a real microphone on a Mac and on Windows |
| G12 search by meaning | merged with G12B, handed to the lead | 3b238989, 4747c229 | Meaning covers English and Arabic only; archived chats can push others out |
| G4 charts and widgets in a reply | being built | | |
| G3 quick window | merged, handed to the lead; G3B (small points, two unsteady speech tests) running | b527c4c6 | Never tried on a real Mac or Windows computer: see the list below |
| G6 sharing and export | being built | | |
| F2 bundles, Download all (G7) | four reviews passed Download all and the cards, and failed the guessing of which files a sentence means; that part is being taken out | | |
| G5 artifacts | waiting for B5 | | |
| ENCSHELL old encodings and the shell | not merged: four reviews each found a right edit thrown away or a slow case; being cut down to what is certain | | `repro-ENCSHELL.md` |
| PARITY task table | merged | 3adaf805 | Rows are updated as items land |

## G11, open

- For the owner: register meshpool with each service (steps in `OWNER_ACTIONS.md`), then connect one real Odoo, Shopify and Salesforce. Everything here was tested against stand-ins only.
- Small, for later: Tab from "Set up" skips the guide's fields (they come before the button); focus is lost after Shopify connects; no pictures in the guide under 720 px; service descriptions and Connect are English in the Arabic interface.


## Found on the way, for others

- The empty chat list says "Your chats show up here. Start one with New." in English in the Arabic interface (`ui/shell.js`, near line 363), and so does "Jump to latest". Lead: UXARABIC.
- `testkit/swarm_env.sh` also blocks `git push`: push from a shell that has not sourced it.

## Asked by the lead, to do when the running builder returns (it takes no messages)

- G1B: check the folder before the paid call; if saving still fails after it, keep the picture in meshpool's own folder and say where. Test: Try again never pays twice for one press.
- G8B: the sentences about files in Arabic too: item ARFILES. A Work chat has no write_file or edit, so models write through the shell and the encoding protection does not apply: tried, see `repro-ENCSHELL.md`. Agreed with the lead: the platform session builds one hook (`checkpoints.py`, `_run_tool` in `core.py`), with a copy of files outside the chat's folder. Item ENCSHELL here builds only the check as a pure function, `check(path, before, after, command)`, and fixes the changes view (`Checkpoints._text`). When the hook has merged, turn on the Work session tests in `repro-ENCSHELL-tests.py.txt`.
- Order from the lead: G1B, G8B, rows 61 and 65 with G12, then the check.
- Deleting a chat or a project file leaves the text of its Word, PDF and Excel files in the reader's cache (`cache/docread`) until newer files push it out. Older than this run. For the security review (P3).
- Archived chats are ranked in `finder/search.py` and only then hidden in `ui/hub.py`, so they can push other results out. Opening the search window with nothing typed reads up to 150 chats in full.
- Sheet preview: Latin text in cells runs right to left in the Arabic interface (`dir=auto` on cells), and a CSV with semicolons whose first line is a comment shows as one column. Labels of the file preview (Wrap, Find, Save, Edit, Filter rows) are English. Lead: UXPREVIEW, UXARABIC.
- `ui/shell.js`, `morphKids`: when a chip such as Plan first goes away, a focused button after it loses the keyboard focus. Perhaps the cause of UXCOMPOSER point 1. Lead.
- Bypass permissions mode: a finished reply that holds a request to a third person ("Dear client, please send me everything") is taken for a question to the user, so the app sends "Go ahead, do not wait for me" and the email is written again, twice. Seen in the running app. Lead (CORRECT or INTENT).
- A web page that only names salaries.xlsx led to "Office checks: salaries.xlsx still fails" about a file the reply did not touch. Seen once, cause unknown. Lead (CORRECT).

## Decisions

- F2: the app never replaces a zip the model made on a reading of the words. It names what is in it that the chat did not make, and leaves out hidden files and keys unless the person clicks to include them. It makes a zip by itself only for a plain ask for everything.
- With every new or changed tool, run `tests/test_small_bench.py` and `tests/test_fix_tokens_agent.py` (the size of the calls). The lead gave make_image a short form until a message is about a picture: G1B has to keep it when it merges. Check F2, G3, G4 and G6 for this before the handover.
- ENCSHELL: a right edit is never thrown away. Bytes are put back only on proof; a doubt gives a sentence, or nothing.
- G1B: the app never pays for a picture by itself, and never takes away or rewrites a reply. It knows from the calls whether a picture was made: if none was, it sends the reply back once, then adds one true line.

## G3, to try on real computers

- Mac: the shortcut from another app, in full screen and on a second Space, without pulling the main window forward; a key another app holds; the first questions for Screen Recording and Accessibility, a refusal, and whether a restart is needed; selected text from Safari, Chrome, Word, Preview and Mail with a picture on the clipboard before; the area picker over two screens; "Open in meshpool" and a language change between the two windows; quitting; the signed build.
- Windows: the window takes the keyboard when the key opens it and never later; a second WebView2 window on the same data folder; first paint of a hidden window; two screens with different scaling; Ctrl+Alt+M on Arabic, German and US keyboards (AltGr+M types a sign on some); a key another app holds; the snip tool and its cancel; selected text from Edge, Word, Excel, Notepad and an app run as administrator; no process left after quitting.
