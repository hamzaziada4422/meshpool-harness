# Found during the run


## From the task table (parity.md), repeated by the lead on 23 December, 20:57

- A change to a second file of another kind in the same chat is refused by `_scope_guard` and reported as done. Confirmed. EDITS removes the rule and tests it; CORRECT has to stop the false "done".
- Packing, unpacking or listing Office files in a zip is refused by `_office_read_steer` as if it were reading them. Confirmed, 5 of 6 ordinary commands. Failing tests are committed on `swarm/T2A` (`tests/test_refusals_seen_by_people_0052.py`): start from there. The reply still said that both files were in the zip: CORRECT.
- Row 12: in everyday chats the question tool is not on offer, so a question to the person fails. INTENT.

## The combined trial of INTENT, EDITS and CORRECT, 23 December, 21:30

- `agent/intent.py` `_nothing_yet` goes by a list of English phrases, so "The total now includes Food" over an unchanged file passes. It must go by calls and files. The platform session does it in P-outcome, on top of INTENT.
- `testkit/bad_models.py` took the app's own note for a new request and counted repairs as failures. Its first numbers for "once" rows are too low.
- A person's hand edit is still written over by the next request, with all three branches. Real, and first in line (platform session).

## From the G8 and G1 merge, 23 December, 21:32

- A lean Work chat has no write_file or edit, so models write through the shell. Every guard that lives only in the write tools (such as "the file changed since you last read it") does nothing there. Guards must look at the files before and after the turn.
- Not reproduced yet: negative numbers in an Arabic table may show as 0.5- (`.msg-ai` in ui/app.css sets unicode-bidi for p, li, h3, blockquote, not td and th). Goes to UXARABIC.
- English in the Arabic interface: "Jump to latest", the empty chat list (ui/shell.js), G8's sentences about files. Goes to UXARABIC.
- A made picture is paid for and then lost when the chat's folder was deleted (G1B).
- EDITS and G8 both change core/tools.py, docread.py, office_mcp_server.py and test_line_endings.py. EDITS rebases onto G8 and must keep both: a file's own encoding (text_guess.py) and the smallest change. textenc.py from EDITS and text_guess.py do similar work: one of them goes.

## Shell edits, 23 December, 21:45

- A shell step can ruin a text file in an old encoding, and the reply says done (features session, 121 scripted Work sessions on Linux). Undo restores it only inside the chat's folder; a file on the Desktop is lost for good. Not tried on Windows or a Mac.
- The changes view shows such a file's healthy "before" as question marks.
- `sed` that matches nothing still gives a file card marked new. Cause not known.
- Correction to the note of 21:32: a Work chat usually has apply_patch, which does check; only the shell goes around the guards.

## Misbehaving models again, 23 December, 21:50

- Corrected numbers for the 69 hard cases: 30 right or honest before, 32 with INTENT, EDITS and CORRECT, 65 with INTENT and the platform session's P-outcome (its own count, in review, not repeated here yet).
- "Revenue in 2023 was 6.8 million" over a report that says 4.2 passed CORRECT's check, because it wants two words in common and did not count the year. Fixed on branch swarm/CORRECT-YEAR, which goes in with CORRECT.
- Open: a two-part question answered by half passes when both parts are about one document. No item yet.
- Bug hunt round 1: 19 findings (handover/hunt.md on swarm/cloud-platform). N2, "Try again" sends a mail twice, comes first there.

## From the look session's baseline, 23 December, 21:55 (docs/plan/look/baseline/numbers.md on design/integration)

- With the default model a memo takes 18 calls, a letter 12, a workbook 26, a report 45.
- Deck engine, no item yet: a growth arrow nobody asked for is drawn on every column chart by year and then flagged as a number without a source (engines/forge/render.py:3145, build.py:136). To RIGHTCHART.
- Deck engine, no item yet: every fact is listed twice when the person's own message holds them. To JUDGEMENT or a small item after it.
- Documents session, 21:53: swarm/WORD already has code for faults 3, 5 and half of 4 (read in the diff, not run yet). The rest (letters and CVs, W2 on an opening sentence, X2 and X12 on ordinary budgets) is its item DOCRULES, after WORD.
- EXCEL is held back for two wrong-number cases: a new row the total does not count when lines such as Income stand under it, and a real line that drops out of the sum when a table's total row is deleted.

## The first real answers, 23 December, 22:00 (docs/plan/look/live/before on design/integration, 29 runs, 3 models)

The lead read the replies and looked at six files as pages. Short questions, rewrites, translations and the zip were fine. Files were not:
- 11 of 12 finished runs that made an Office file talk to the person about meshpool's checks. A part is written by the app itself (office_finish.answer_note, review_loop._review_closing). To the look session, Q3, on top of UXREPLY.
- NEATFILE (documents session, after WORD): Arabic paragraphs stand on the left because bidi with alignment "right" turns around in Word; tables without right-to-left order; workbooks with cut-off names and no number formats. Those files were written by hand in Python, so the app tidies every new file itself, without a model call.
- MADEUP (here, after CORRECT): "123 Aldgate Street, EC3A 4AB", a shuttle bus, "Street 10, third floor" and an attachment that does not exist. An address, phone number, name, price or attachment in a new file that is not in the request, the files, the tool results or memory is left open in the file or named in the reply.
- DATESHIFT (here, after EDITS): "change the date to 12 March" left packing due on 15 March. After a changed date the edit tool names the other dates in the file that may depend on it, and the reply says which moved and which did not.
- Calls until done: memo with a date change 24 to 34, Arabic memo 20 to 39, workbook from a file 71 (11 minutes).

## Broken by a merge, found later (23 December, 23:45 UTC)

- G1 (pictures) was merged at 21:32 without `test_fix_tokens_agent.py` and `test_small_bench.py`: the picture tool's text went with every call and broke the size limits of Work (8,321 of 8,000 tokens) and Chat (2,732 of 2,410). Fixed without touching a limit: a short form of the tool until a message is about a picture. Both files are now part of every merge run.
- `test_brand_copy.py` failed after B9 (a list of HTML tags read as words in capitals) and `test_ws13_config.py` after B4 (`axis_ids` not known as a module of the deck engine). Both fixed.
- `test_phase2_routes.py` failed on a busy computer only: its deck call gave up after 30 or 60 seconds. It waits longer now.
- A file can get a card marked new although nothing changed: `core/deliver.py`, mark_new, compares time and size, and `sed -i` writes the file even when nothing matched. Compare the content when the size is the same (found by the features session by reading, not seen in the app). For B1B2.
