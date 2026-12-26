"""What a buyer's committee needs and no slide of a takeover deck deals with: a question for the one reading of finished files. Whether a deck
is one stands in its plan (intent.py takeover), and whether a slide deals with a thing is judged by the reader, never here."""
from __future__ import annotations

import json
import re
from pathlib import Path

from engines.forge.intent import takeover

NEEDS = ("the answer whether to buy: buy, do not buy, or another way. It counts only on slide 1, 2 or 3, and a price or terms alone are no answer", "the other ways, such as a smaller holding or a contract",
         "what the purchase does to the buyer's own earnings, debt or value", "what the customers of the company will do",
         "who sells the company, and who has to approve", "the price, the most to pay, and how it is paid", "what similar companies were sold for")

KINDS = ("part",)


def of_deck(deck, jobs) -> dict | None:
    """The takeover in the plan this deck was built from. jobs: the folder of the chat's engine runs; the newest run that delivered the deck and
    has one, since the run of a later small change has a plan of its own that knows of no purchase."""
    for run in sorted((x for x in Path(jobs).glob("*/delivered.json")), key=lambda x: x.parent.name, reverse=True) if jobs else ():
        try:
            if str(Path(deck).resolve()) in [str(Path(f).resolve()) for f in json.loads(run.read_text(encoding="utf-8")).get("files") or []] \
                    and (got := takeover(json.loads((run.parent / "intent.json").read_text(encoding="utf-8")))):
                return got
        except (OSError, ValueError, AttributeError):
            continue
    return None


def for_reader(job):
    """For the one reading of finished files (engines/review/together.py): what a buyer's committee needs and no slide deals with. None for
    a job without slides on a takeover, among them the slides of the board of the company that would be bought."""
    from engines.review.together import Part
    decks = {f.path.name: got for f in job.files if f.kind == "deck" and (got := of_deck(f.path, job.jobs))}
    if not decks:
        return None
    facts = ["[takeover]", "Slides for a committee that decides whether to buy a company (file, buyer, company):"]
    facts += [f"> {name}, {t['buyer']}, {t['company']}" for name, t in decks.items()] + ["Such a committee needs:"] + [f"({i}) {x}" for i, x in enumerate(NEEDS, 1)]

    def holds(problem, _job):
        n = int(m.group()) if (m := re.search(r"\d+", str(problem.get("against") or ""))) else 0
        if problem["file"] not in decks or not 0 < n <= len(NEEDS):
            return False
        return "None of the first three slides says whether to buy." if n == 1 else f"No slide deals with this: {NEEDS[n - 1]}."
    return Part(name="what a buyer's committee needs", facts="\n".join(facts), holds=holds, adds=("part",), asks={
        "part": 'go through the list under [takeover] one number after the other: something on it that no slide of that file deals with, so that the committee could not vote before it had asked for it. A thing is there '
                'when any slide, title, table or chart deals with it, however briefly, in any words and any language, or says that it is not known yet or does not apply. Where the list names the slides, only those count. What the '
                'person asked to leave out is no fault, nor is a missing thing when they named the slides they want. One problem for each missing thing: "file" is the '
                'presentation, "against" the number on the list, "quote" the title of the slide that comes nearest to it or empty, "fix" what to add.'})
