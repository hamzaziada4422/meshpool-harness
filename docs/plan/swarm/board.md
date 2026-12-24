# Board

Only the lead edits this page. Started 17:07 UTC on 23 December 2026, no fixed end. If the run stops, read this first and go on from here.

## Times

- 17:07 setup. Base `79e6d1de`.
- 17:12 wave 1 started: app lanes and deck lanes side by side.

## Items

| Id | Owner | Item | State | Commit |
|---|---|---|---|---|
| B1B2 | F1 | Finished files hidden; files with no card | done, a smaller design than the three on the branch | facts decide, not words |
| B3 | A1 | Next steps after a deck refused | merged 21:15 (e1ac5ee0) | |
| T2A | A2 | Refusal rules in core.py | wave 1 | |
| B4 | C5 | Chat titles | merged 21:02 (26decf2e) | |
| T3 | P2 | Safe commands ask each time without a sandbox | wave 1 | |
| B8 | C1 | Text in the chat drawn wrong | wave 1 | |
| B9 | C2 | Copy gives raw Markdown | merged 712297136 | |
| B5 | C4 | Website preview | wave 1 | |
| B7, B6 | DK15 | Deck follow-ups; editing a user's own deck | wave 1 | |
| T1 | M2 | Tests that fail before the run | merged | f5d848959, 21:58 |
| BRIEFS, ASKBANK | M3 | 28 deck briefs; 300 asks | wave 1 | |
| D1D3, RIGHTCHART | DK1, DK2 | Growth rates and automatic marks; the right chart | wave 1 | |
| D2, TABLES | DK4 | Table turned into a wrong chart; tables | wave 1 | |
| D5, CHARTCRAFT | DK3 | Status colours; chart craft | wave 1 | |
| D6D7 | DK13 | Checker false alarms | wave 1 | |
| ENDS | DK5 | Covers, section pages, closings | wave 1 | |
| SUMMARY | DK6 | Summary and text pages | wave 1 | |
| TIME | DK7 | Timelines, Gantt charts, roadmaps | wave 1 | |
| JUDGEMENT | DK8 | Scoring, 2x2, risk maps, trees | wave 1 | |
| LAYOUT | DK9 | Grid and space | wave 1 | |
| TYPE | DK10 | D4 units; type and line breaks | wave 1 | |

| G1, G4 | C3 | Pictures in chat; inline charts and widgets | G1 merged 21:32 (548810e4); G4 waits for B5 | G1B: a picture is lost when the folder is gone |
| G2 | C2 | Microphone, read aloud | moved to the features session | |
| G12, G3 | C5 | Search by meaning; quick window | moved to the features session | |
| G8 | F3 | More file types read | merged 21:32 (548810e4) | G8B: weak models, writes through the shell, Arabic sentences |
| LIBRARY, STORY, MASTERS | DK12, DK14, DK16 | Slide library; story; templates and Arabic | moved to the documents session | |
| EXCEL, WORD | O1, O2 | Excel; Word and PDF | moved to the documents session | |
| G11 | A4 | Connector clients | merged 20:46 (c88d2a71), by the features session | nothing tried on a real service; the owner must register the clients (OWNER_ACTIONS.md) |
| INTENT | A1 | Understands what is meant with any model; list of things asked for (G9) | next release, on its branch | |
| EDITS | E1 | Edits done exactly as asked | next release, on its branch | two parts guessed from words and broke in three reviews; X5 of the bug hunt is in it |
| REVIEWEDITS | E2 | See, keep or put back changes | next release, on its branch | |
| CORRECT | Q1 | Replies and files are right, no false alarms | next release, on its branch | swarm/CORRECT-YEAR (one commit, 377 tests pass) goes in right after it |
| MADEUP | Q2 | No invented addresses, names, prices or attachments in new files | after CORRECT | |
| DATESHIFT | E2 | Dates that depend on a changed date are moved or named | after EDITS | |
| NEATFILE | D9 | New Word and Excel files are put in order without a model call | documents session, after WORD | |
| T2 second half | A2 | Checks that refused good commands and files | merged d9088fcc4 | platform session |
| STORY | D1 | A wedding, a class or a training deck is planned as what it is | merged d9088fcc4 | documents session; STORY2 (Arabic) open |
| P1, P2, P-files | F4, F5 | Kill and restart, Windows, documents of the same name | merged 7c2a54b98 | platform session; Windows only simulated |
| G2, G8B, G12 | C2, C5 | Speak and read aloud; files opened the wrong way; search by meaning | merged 7c2a54b98 | features session; no real microphone tried |
| WORD | D9 | Letters, contracts and forms keep their lines and numbers | merged cae831ba3 | documents session; only LibreOffice |
| P-shut, P-empty | F2, F3 | Nothing in a reply contacts another site by itself; an empty first reply is asked for again | merged cae831ba3 | platform session |
| INTENT2 | A1 | In Bypass permissions a finished email with "please send me everything" is taken for a question and written twice more; a two-part question answered by half | after INTENT | |
| UX study | lead | 162 reports, 155 stand, 14 items in `ux/` | done | |
| UXALLOW | UX | One 'Always allow in this folder' on a small edit saves the bare tool exec_command and switches off nearly every later question (and 8 more) | merged aa364ea8b | |
| UXREPLY | UX | After Stop, the next answer is written into the stopped one and the old text is lost (and 9 more) | merged 8edd0b946 | |
| UXCARD | UX | Typing while meshpool waits for permission leads nowhere (and 8 more) | the new question cards came with the look, TRAIN12; the rest dropped | |
| UXFILES | UX | The first letter in a new folder is called v5, then v7, then v9 (and 11 more) | dropped for this release | |
| UXCONNECT | UX | Connect Outlook never shows the code Microsoft asks for, nor any progress or error (and 6 more) | dropped for this release | |
| UXATTACH | UX | Saving a change to my own attached file fails with 'That file belongs to another chat.' (and 7 more) | merged 97098ac83 | |
| UXFAIL | UX | One dropped connection is explained three times and the chat is named after the broken reply (and 12 more) | dropped for this release | |
| UXKEYS | UX | Esc stops the job when I only want to close the side panel, even with 'Does nothing' set (and 12 more) | merged a391d5008 | |
| UXSIDEBAR | UX | Deleting a chat silently deletes the files it made (and 8 more) | dropped for this release | |
| UXSTEPS | UX | 'None of the steps worked' appears after I press Stop and above every paragraph (and 7 more) | the repeated "Thinking" merged cd48980a9; the rest dropped | |
| UXSETTINGS | UX | Taking a folder away in Settings changes nothing, asks nothing and has no Undo (and 11 more) | dropped for this release | |
| UXPREVIEW | UX | 'Change this slide' on the Artifacts page does nothing, then its words leak into the next new chat (and 11 more) | merged f28e4987b | |
| UXARABIC | UX | The resize handles lie in the middle of the chat, block buttons and drag backwards (and 7 more) | dropped for this release | |
| UXCOMPOSER | UX | After choosing a folder, a project or 'Plan first', typing goes nowhere (and 8 more) | dropped for this release | |

The run was cut short on 24 December (owner: less token use, launch once ready).

## Merged on 24 December

| what | commit |
|---|---|
| ARFILES (file messages in Arabic) | ff5bed8be |
| NOPROMPT (never writes as the person, Bypass answers permissions only) | 81257b7c6 |
| UXKEYS | a391d5008 |
| B6 (slide edits in any deck), EXCEL, DOCRULES, P-net, P-flow, P-office, G3, G3B, F2, G1B, UXALLOW | aa364ea8b |
| UXREPLY, D2 | 8edd0b946 |
| B7, UXSTEPS (repeated "Thinking") | cd48980a9 |
| UXPREVIEW | f28e4987b |
| TRAIN12: the new look, fewer refusals, Skip permissions at the start, questions go to the person, D1 and part of D3, main joined | c2b352230 |
| D4, B1, B2, B5, B8, D5 and the repairs from six live rounds | after TRAIN12 |
| LIBRARY (SWOT, two-by-two, long processes) | after TRAIN12 |
| F2 repaired (one zip of a reply's files), the platform branch (misspelled formulas), the quality branches (one reader, one repair, plain replies) | dfec70d02 and c8b573dea, joined on `swarm/UNITS` |

The run ended here. What is left is in `report.md` under "Next release".
