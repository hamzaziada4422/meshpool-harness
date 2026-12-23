# Found during the run


## From the task table (parity.md), repeated by the lead on 23 December, 20:57

- A change to a second file of another kind in the same chat is refused by `_scope_guard` and reported as done. Confirmed. EDITS removes the rule and tests it; CORRECT has to stop the false "done".
- Packing, unpacking or listing Office files in a zip is refused by `_office_read_steer` as if it were reading them. Confirmed, 5 of 6 ordinary commands. Failing tests are committed on `swarm/T2A` (`tests/test_refusals_seen_by_people_0052.py`): start from there. The reply still said that both files were in the zip: CORRECT.
- Row 12: in everyday chats the question tool is not on offer, so a question to the person fails. INTENT.

## The combined trial of INTENT, EDITS and CORRECT, 23 December, 21:30

- `agent/intent.py` `_nothing_yet` goes by a list of English phrases, so "The total now includes Food" over an unchanged file passes. It must go by calls and files. The platform session does it in P-outcome, on top of INTENT.
- `testkit/bad_models.py` took the app's own note for a new request and counted repairs as failures. Its first numbers for "once" rows are too low.
- A person's hand edit is still written over by the next request, with all three branches. Real, and first in line (platform session).
