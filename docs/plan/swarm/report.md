# What changed, 23 and 24 December 2026

This was planned as twelve hours with a large team of agents. On the morning of the 24th the owner asked for much lower token use and an earlier launch, so a large part of the planned work was stopped and is saved on branches for the next release. Eight of the bugs in the brief are still open, two of them serious (B1 and B2, below).

## What a user can do now that they could not do before

- Work without being stopped. A new installation starts in Skip permissions. It asks before real destruction (a database, a whole folder elsewhere, a disk, cloud resources, uncommitted work) and before something private is sent out of the computer. Deleting one file in the folder does not ask; Undo brings it back. meshpool never writes a message as the person, and a real question always goes to the person, in every mode. A saved choice or a company policy still wins.
- Use a new interface: the chat list on the left like other assistants, a Home page with example decks, one set of buttons and icons, new question cards, one simple search over chats and code. The work log, the calendar and the icon tiles are gone.
- Bring any PowerPoint file and change it slide by slide. This was the 77-step chat that ended with no file.
- Ask for the usual follow-ups on a finished deck in their own words ("less text", "add my logo"), in English and Arabic.
- Copy a reply into Word, Outlook or Google Docs with its formatting.
- Speak to meshpool and have replies read aloud, open a small quick window with a shortcut, make pictures in a chat, search by meaning, and connect more services. No real microphone, desktop shortcut or outside account was tried.
- Get correct figures from the deck engine more often: growth rates run over the real years, and a unit is written once.

## The bugs in section 6 of the brief

| Bug | Now | Test, or what is left |
|---|---|---|
| B1 finished files moved to a hidden folder | **open, serious** | three designs failed review; the work is on `swarm/B1B2` |
| B2 files without a card (code files and others) | **open, serious** | same branch |
| B3 the third next step refused after a deck | fixed | `test_after_the_file_is_built_0052` |
| B4 a chat named after a file | fixed | `test_chat_title_from_ask` |
| B5 a website of several files in the preview | open | `swarm/B5` |
| B6 editing a deck the person brings | fixed | `test_slide_edits_b6` |
| B7 follow-ups on a deck not understood | fixed | `test_deck_state_followup` |
| B8 lists, footnotes and maths drawn wrong in replies | open | `swarm/B8`, unfinished |
| B9 copy gives raw Markdown | fixed | `test_ui_copy_reply_0052` and two more |
| D1 wrong growth rates | fixed | `test_growth_rates_0053` |
| D2 a table turned into a wrong chart | fixed | `test_table_or_chart` |
| D3 an added line contradicts the slide | partly | an average that contradicts a stated one is left out (`test_growth_rates_0053`); difference arrows and brackets are not checked against the title |
| D4 the unit printed twice | fixed | `test_unit_said_once_0053` |
| D5 green, amber and red drawn in other colours | open | `swarm/D5` |
| D6 the checker fails the engine's own layouts | open | `swarm/D6D7`, unfinished |
| D7 a check that did not run reported as failed | open | same branch |
| T1 two failing browser tests | fixed | `test_browser_bundled_chromium` |
| T2 rules that refuse good commands | partly | "Not run" refusals went from 52 to 50, settings from 552 to 549; the rest is on `swarm/T2A` |
| T3 zip and rename ask every time without a sandbox | open in Ask mode | `swarm/T3`; it does not arise in Skip permissions |

## Tests

@@TESTS@@

These tests ran on Linux with a scripted model. Windows was only simulated, no Mac was reachable, and no fix of the 24th was tried with a real model.

## What does not exist

The brief asked for before and after pictures of twelve slides with judges' scores. The deck tournament was never run, so there are no scores and no such pictures, and nothing here shows that the decks look better than before. Pictures of the old interface are in `docs/plan/look/before`.

## What is still worse than Claude or ChatGPT

- Speed and cost of files. With the default model a memo took 18 calls, a letter 12, a workbook 26 and a report 45, measured before these changes and not since.
- Weak models. In 69 hard cases with a badly behaving model, 30 ended right or honest; the work that brings this to 65 is not in this version.
- Replies are drawn less well (B8), and a website of several files does not preview (B5).
- A reply is not yet checked against the figures in the file.
- Letters and contracts were checked in LibreOffice only, not in Word.

## Risks in this version

- A finished file can still be put away in the hidden folder (B1), or be made without a card (B2).
- A shell step can ruin a text file saved in an old Arabic encoding, and Undo does not bring it back outside the chat's folder.
- In Skip permissions, the question before something private leaves does not cover email and connector sends. Outside agents (Codex, Claude Code and others) ask only when a file is sent, not when an address carries what was read.
- "Load this picture" in a reply does nothing since `a260beca7`.
- Merging G1 on the 23rd broke two size-limit tests. They were repaired later the same run.
- `docs/plan/look` adds about 20 MB of pictures to the repository.

## What needs the owner

1. The word to merge, and separately the word to release.
2. A check on a real Mac and a real Windows computer (`testkit/device_check.py`; Mac tests are on `swarm/mac-tests`), including the quick window and the microphone.
3. Signing certificates and the sign-in clients for connectors (`OWNER_ACTIONS.md`).
4. The gateway bill for 23 December, to compare with the figure below. The gateway did not let the run read its own usage.

## What it used

- Live model calls: 5.69 USD of the 10 allowed, counted at the high end. Earlier figures given during the run (1.71 and 3.1) were too low. All live calls stopped at 21:52 UTC on 23 December.
- In the leading session: 281 agents and 12.5 million tokens written (1.9 billion read again from the cache). The four other sessions are not in this count.
- No GitHub Actions run was started from the branches of this work. The run on `main` for 0.0.52 failed on one test that counted another test's sleep; that test is repaired here.

## Next release

B1 and B2 first. Then checks of replies against files, exact edits, showing changes for review, understanding what is meant with weak models, B5, B8, D5 and T3. Each is on its own `swarm/` branch with tests and open findings.
