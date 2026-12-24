# Features session

Branch `swarm/cloud-features`. Order: G8, G11, G1, G2, G12, then F2 (with G7), G3, G6, G4, G5 (after B5 is merged by the lead). Changed on 23 December after `../parity.md`: several files as one result, and asking from any app, matter to people more often than charts in a reply.
Only this session edits this page. After a restart: do the setup in `README.md`, make local branches for the pushed `swarm/ITEM` branches (`git branch --track`), then go on from the table. One workflow per item (`tools/lanes.js`), three items at a time.

| Item | State | Commit | Open points |
|---|---|---|---|
| G8 more file types | merged, with the lead; G8B (weak models) merged here, handed to the lead | 386bf366, 4df11b34 and the commit after it | A part of a long table carries a line meant for the model into the search index (`finder/index.py` should ask for `person=True`) |
| ARFILES sentences about files in Arabic | merged, handed to the lead | 7b4cfa86 | A file that may not be read (no permission) still shows Python's English text, and a Word or PDF file then is called damaged |
| G11 connectors | merged | 3ad3aa35, and the commit after it | See below |
| G1 pictures in chat | with the lead; G1B in its cut-down form merged here | | Not reviewed in this form. Accepted misses are in the docstring of `agent/picture_rule.py` |
| G2 speech | merged, handed to the lead | 7824fd47 | Try with a real microphone on a Mac and on Windows |
| G12 search by meaning | merged with G12B, handed to the lead | 3b238989, 4747c229 | Meaning covers English and Arabic only; archived chats can push others out |
| G4 charts and calculator in a reply | dropped for this release | `swarm/G4` 3f2585b97 and later | Built, its tests passed (330), never reviewed. The Work prompt is over its size limit with it (`test_fix_tokens_agent.py`) |
| G3 quick window | with the lead; G3B point C (closing ends the listening) checked and fixed, merged here | | Real Mac and Windows computers: see the list below |
| G6 sharing and export | dropped for this release | `swarm/G6` | Built (PDF, Word, web page, zip), reviewed once; the fix for that review is the last commit, unfinished and not tested |
| F2 bundles, Download all (G7) | merged here with the simple rule | | The answer to the last review (background programs, the person's own files, two chats of one project) was not reviewed again |
| G5 artifacts | dropped for this release, never started | | |
| ENCSHELL old encodings and the shell | dropped for this release | `swarm/ENCSHELL` | The cut-down version is the last commit, unfinished and not tested. The risk stays: see `repro-ENCSHELL.md` |
| PARITY task table | merged | 3adaf805 | Rows are updated as items land |

## G11, open

- For the owner: register meshpool with each service (steps in `OWNER_ACTIONS.md`), then connect one real Odoo, Shopify and Salesforce. Everything here was tested against stand-ins only.
- Small, for later: Tab from "Set up" skips the guide's fields (they come before the button); focus is lost after Shopify connects; no pictures in the guide under 720 px; service descriptions and Connect are English in the Arabic interface.


## Found on the way, for others

- The empty chat list says "Your chats show up here. Start one with New." in English in the Arabic interface (`ui/shell.js`, near line 363), and so does "Jump to latest". Lead: UXARABIC.
- `testkit/swarm_env.sh` also blocks `git push`: push from a shell that has not sourced it.


## Decisions

- F2: the app never replaces a zip the model made on a reading of the words. It names what is in it that the chat did not make, and leaves out hidden files and keys unless the person clicks to include them. It makes a zip by itself only for a plain ask for everything.
- With every new or changed tool, run `tests/test_small_bench.py` and `tests/test_fix_tokens_agent.py` (the size of the calls). The lead gave make_image a short form until a message is about a picture: G1B has to keep it when it merges. Check F2, G3, G4 and G6 for this before the handover.
- ENCSHELL: a right edit is never thrown away. Bytes are put back only on proof; a doubt gives a sentence, or nothing.
- G1B: the app never pays for a picture by itself, and never takes away or rewrites a reply. It knows from the calls whether a picture was made: if none was, it sends the reply back once, then adds one true line.

## G3, to try on real computers

- Mac: the shortcut from another app, in full screen and on a second Space, without pulling the main window forward; a key another app holds; the first questions for Screen Recording and Accessibility, a refusal, and whether a restart is needed; selected text from Safari, Chrome, Word, Preview and Mail with a picture on the clipboard before; the area picker over two screens; "Open in meshpool" and a language change between the two windows; quitting; the signed build.
- Windows: the window takes the keyboard when the key opens it and never later; a second WebView2 window on the same data folder; first paint of a hidden window; two screens with different scaling; Ctrl+Alt+M on Arabic, German and US keyboards (AltGr+M types a sign on some); a key another app holds; the snip tool and its cancel; selected text from Edge, Word, Excel, Notepad and an app run as administrator; no process left after quitting.

## State on 24 December

The plan's weekly limit stopped the agents. The owner wants far fewer tokens used, so the list was cut (lead, 09:04). Nothing is running and nothing new is to be started here.

Left from G3B, small: chat 2 takes along chat 1's unsent picture on "Open in meshpool"; the last words stay in the small window when that is pressed while speaking; "New chat" there puts an unsent follow-up out of reach; two unsteady tests in `test_speech_ui.py` (`two_recordings_that_fail...`); a refused key such as Ctrl+C is called taken by another app.

Seen once in a run beside other tests, not again in seven runs, cause not known: `test_make_image.py::test_a_model_list_that_cannot_be_read_is_not_called_a_missing_model[401...]`.
