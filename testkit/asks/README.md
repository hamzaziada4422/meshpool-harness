# Ask set

- `asks.jsonl`: 116 everyday asks, one per line: 56 questions and rewrites, 60 small file jobs. 20 are the sample (10 of each kind), 14 are held out.
- Each has the words as typed, its files, the follow-ups, what the answer `must` do and what it `must_not` do. Stakes say how much a mistake costs.
- `files.json`: the files the asks name. `profile` files come from `testkit/look_profile.py`; `to make` files do not exist yet, `what` says what goes in them.
- **If you build the product, do not read the held-out asks.** They show whether a change helps asks nobody tuned for. Read the rest with `grep -v '"held_out": true' testkit/asks/asks.jsonl`.
- The person who runs the comparison runs the held-out asks too and reports them as a total, not one by one.
- Missing: the brief wants 300. The 60 documents, 40 workbooks, 20 decks and 60 odd ones are not here: a safety filter stopped the agent that was writing them. They are to come from the swarm's own ask bank.
- Also missing: 4 of the 60 drafted questions and rewrites, left out because their words name a real brand. Word and Excel stay, as names of file formats.
- Dates count from Wednesday 23 December 2026. People and firms in the files are invented.
- Check after every change: `python testkit/asks/check.py [index.json of the profile]`. `live_set.json` is a separate set with its own runner.
