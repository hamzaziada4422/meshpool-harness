# Bug hunt, round 1 (23 December)

Each finding was seen twice by its finder. "Checked" says what a second tester found who tried to prove it wrong. Paths are under `app/meshpool_harness/`, lines at `4f7e67f7`.

## Difficult files and folders (P-hunt2)

| Id | What a person sees | Cause | Checked |
|---|---|---|---|
| H1 | Two long documents with the same name (or all-Arabic names) read in one chat: the saved full text of the first is overwritten by the second, and the answer is built on the wrong one | `agent/office_mcp_server.py:1689` names the copy from the file's stem only | stands, weekly for Arabic users; fixing on P-files |
| H2 | Undo after a rename or move takes the person's file away and does not bring the old name back (over 500 MB, folders called build, dist, coverage, ignored files, files from outside) | `checkpoints.py:1410` decides each path alone | stands, larger: 280 photos of 4 MB renamed, 42 gone after Undo (a copy stays in meshpool's own data, no way to open it). After P-mac, P-win, P-long |
| H3 | Undo deletes files that were there all along, in a folder that could not be read when the turn began | `checkpoints.py:764` (also fixed in P-mac) | stands, rare; P-mac fixes it |
| H4 | 2025/Budget.docx and 2026/Budget.docx converted to PDF: one result is put away as a draft; a PDF is called "Latest message document.pdf" | `agent/claims.py:193`, `office_mcp_server.py:1026` | stands, wider: also `Offer v1.docx` and `Offer v2.docx` in one folder; fixing on P-files |
| H5 | Undo while a USB or network folder is away uses up the Undo and gives a false reason | `checkpoints.py:1532` | stands, rare. After P-mac, P-win, P-long, with H2 |
| H6 | An Office edit turns a link into a copy, changes a read-only file, and writes over the document named as output | `office_mcp_server.py:2907`, `3142` | stands, smaller, three things: link becomes a copy (rare), read-only changed without a word (rare), a taken output name is written over (monthly). After EDITS |
| H7 | Names that start or end with a space open and save another file | `ui/files_api.py:124`, `core/deliver.py:67` | stands, rare; after P-mac |
| H8 | "Budget, 2026.txt" attached shows two files, one of them the person's other file | `ui/app.js:2998`, `ui/agent_api.py:3356`, `docfigures.py:385`, `408` | stands, smaller: the model gets the right path, the screen does not. app.js: UXATTACH |
| H9 | A name of more than about 100 Arabic letters loses its ending when attached and is read as noise | `ui/workbench.py:467` | stands, rare; fixing on P-files |
| H10 | Arabic text from an Arabic Windows (code page 1256) is read as noise with no warning | `docread.py:856`, `office_mcp_server.py:4045`, `ui/previews.py:505` | mostly fixed by G8; left: convert_document of an old .txt; fixing on P-files |
| H11 | No card for a finished file in a folder with more than 6,000 files | `core/deliver.py:232` | stands, monthly with a big folder; belongs with B2 (F1) |
| H12 | A 1.2 MB workbook that unpacks to 306 MB takes 1.4 GB and a minute to preview | `ui/previews.py:416` | stands, weekly with exports: 60,000 honest rows take 47 s and 567 MB; cause `xl_values._uncached`; fixing on P-files |
## The network and the model go wrong (P-hunt1)

| Id | What a person sees | Cause | Checked |
|---|---|---|---|
| N1 | Stop does not end the request to the model; after two stops on a local model every new chat waits | `agent/core.py:8919` | stands, smaller: only when the service sent its headers and then stays silent; two such stops on a local model block new chats |
| N2 | "Try again" on a hanging reply does finished steps twice (a mail goes out twice) and loses a message added meanwhile | `ui/agent_api.py:4317` | stands, in Ask and Auto, whenever Try again is pressed on a hang after a finished step |
| N3 | A silent model is started again up to 20 times, with a false reason, each time paid | `agent/core.py:8357`, `agent_api.py:4130` | stands, smaller: needs 6 to 7 minutes of silence; all 20 tries would be about 40 to 60 requests |
| N4 | After a retry that worked, Stop saves the old words as the answer and drops the real ones; they can land in the next answer | `agent/core.py:5292`, `11199` | stands |
| N5 | `{"command": 5}` from the model ends the whole job | `core/tools.py:538` | stands, narrow: only a number or true/false |
| N6 | Proxy sign-in, unknown address and bad certificate are called "did not answer" and retried | `agent/core.py:6542`, `8380` | stands for certificate and proxy sign-in; for an unknown address only the wording |
| N7 | Two tidy-ups in one second overwrite each other's file | `agent/tidy.py:276` (belongs to B1) | stands, negligible |

## Round 2

| Id | What happens | Cause | State |
|---|---|---|---|
| F4-1 | In Ask, a page or document that tells the model to fetch an address can take a short secret out in that address without a question (under 200 characters of query, a limit chosen on purpose so that ordinary pages do not ask) | `agent/core.py` `_outside`, fetch_url | seen in the code by a second reader; fixing on P-flow by where the text came from, the limit stays |
| F4-2 | Text from a page or document can be saved as a memory without a question and reaches every later chat | `harnesses/safe_tools.py`, `assistant.context_block` | same |
| F4-3 | A diagram in an ordinary reply loads a picture from another site by itself, without a click; its address can carry what the reply knows | `ui/server.py` app_csp allowed pictures from any https site | seen in a real browser; fixed on P-shut (no outside pictures in the app's page), in review |
| F4-4 | Near the spending limit the app says "wrapping up" and then refuses its own closing reply | `agent/core.py` _budget_wrap against `usage.reserve` | seen twice; fixed on P-shut, in review |
| F4-5 | Texts written by a connector (tool descriptions) reach the model without a mark that they are data | `agent/mcp.py` | open, not proven to do harm |
| X1 | "Turn this CSV into Excel" destroys long account numbers, leading zeros and phone numbers, and puts files with `;` or tabs in one column; the reply says "Saved" | `office_mcp_server.py` convert_document | smaller: only where convert_document is offered (Code, after building a file); in an ordinary Work chat the model writes Python, where plain pandas loses the same digits; fixing on P-office |
| X2 | A workbook with a wrong stored size is read as one row, without a word | `docread.py:716`, `720`, `ui/previews.py:403`, `417`, `418`: no `reset_dimensions()` | stands, monthly for people who open system exports; the preview shows it to anyone; fixing on P-office |
| X3 | Changing one cell replaces right results elsewhere with #NAME? (add-in and company functions LibreOffice does not know) | `xl_values.py:443`, `218` | stands, also in an ordinary chat: the app's own fill-in step writes #NAME? over right results; fixing on P-office |
| X4 | Comments on Excel cells are never read and never mentioned; the shown form (00123, 15.5%, EGP 5,000) is lost | `docread.py:739` | smaller, comments monthly; fixing on P-office |
| X5 | A workbook edit drops embedded files, Power Query, header pictures, spilling formulas, formatting inside a cell; write_cells drops macros | `office_mcp_server.py:2668`, `engines/forge/edits.py:246` | smaller; three gaps left on EDITS: write_cells loses formatting inside a cell and stored numbers from another workbook, add_comment loses an embedded file: for the EDITS owner |
| X6 | On a computer with another user name every chat without a folder is locked although its files are there | `ui/agent_api.py:898` | stands, rare; fixing on P-office |
| X7 | "Strict Open XML" workbooks open as empty | `docread._xlsx`, `previews.py:516` | stands, rare; fixing on P-office |
| X8 | .xls files that are really HTML, text or XML (banks, ERPs) cannot be read | `docread.py:874` | smaller: read_document only; fixing on P-office |
| X9 | Converting a file with a password gives a false reason | convert_document | smaller, rare; fixing on P-office |
| X10 | Conversions leave out macros, hidden slides, tracked changes, equations without a word | convert_document | smaller; fixing on P-office |
| X11 | A workbook attached in a chat without a folder comes with the note "Read it with read_document", and that tool is not offered there | attach notes | seen once; on P-office |

Note for finders: a scripted model may call a tool that was not offered. Look at the tool list of the request first; an ordinary Work chat gets exec_command only.

Held up in round 2: upgrades from 0.0.40, 0.0.45, 0.0.47 and 0.0.51 and back to 0.0.51 (chats, projects, permissions, schedules, Undo), a goal through a crash, three days switched off, the local server against other web pages, path tricks, ten chats in ten folders, permission titles. Also: cost figures against what the model reported (streams, failures, pictures, sub-agents), limits across several chats, preview frames in a real browser, settings, hooks and connectors in a stranger's project folder, paths outside the folder in office tools, ten chats in one folder with questions open at once.
