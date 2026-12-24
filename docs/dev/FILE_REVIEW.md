# Who checks a finished file

One place decides it: `app/meshpool_harness/one_review.py`. The document tool (`make_document`), the end of the turn
(`office_finish.py`), the look (`agent/look.py`) and the workbook engine's brief (`agent/office_jobs.py`) all ask it.

1. **Free checks, every time.** `office_finish.check_file`: the file opens, the rules for its kind, and for a new file what
   the request itself says (`engines/review/asked_for.py`: names, dates, amounts, parts, language, placeholders, a typed total,
   a table or a sentence that stops). No model. What fails goes back once, all of it, the most important first.
2. **One reader, only when it matters.** `decide()` says yes for money, law, a board, a client, more than three pages, or
   when the person asks for a check; never for a small change to a file that exists, a conversion, or when the person says no
   review. The reader is the person who will really read it, taken from the request (`reader()`). It gets one checklist
   (`SYSTEM`) and the whole text of the file. meshpool's own agent has it in the look, with pictures of the pages; an outside
   agent's file is read by `office_finish.Gate` from its text. It reads once, and at most one repair follows.
3. **A repair never makes a file worse.** `Kept` holds the version before the repair. When the checks say it is not better, or
   a large part of the content is gone, that version goes back and the person is told. A repair of some of the faults is
   better: each finding says in how many places it stands (`n`), and a finding that only came to light because the one before
   it is gone is not a new fault. When the reader asked for a shorter file, it may lose most of its words, but no name or date of
   the request.

A check against the request leaves alone what it cannot decide: `test_an_ordinary_right_file_passes_the_checks_against_the_request`
holds files that are right and look wrong (a subtotal above a total, a meeting that moved, a sign-in sheet). Add to it first.

The banker (`BANKER`, `BANKING`) reads banking work only: deals, valuations and models for them. For a banking workbook the MD
also writes the build brief first (`engines/review/maker_md.py`, `plan`), from the framework of its kind
(`doc_kinds.FRAMEWORK`). The slides engine has its own reviews and is not touched by this.

`MH_LOOK_REVIEWER=0` turns the reader off. Faulty files and who catches each: `python testkit/faulty_files.py`; the same list is
in `app/tests/test_one_review.py`.
