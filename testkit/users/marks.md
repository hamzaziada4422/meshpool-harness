# Marks

## The user, at the end of the session

Given with `end`, in the person's place. Each needs a reason in one or two sentences.

| Question | Answer |
|---|---|
| Did you finish what you came for? | yes, partly, no |
| Would you send it on as it is? | yes, after changes, no. If after changes: which, and how many minutes |
| Would you use it again tomorrow? | yes, no |
| Mark out of 10 | 10: better than I'd have done myself, and quicker. 8: I'd send it after a look. 6: useful, but I had to put it right. 4: a start. 2: it cost me time. 0: it would have hurt me |

## The reader, who has not seen the session

`python testkit/user_session.py read DIR` puts everything in `DIR/read`: what was asked, what was given, the files, their pages as
pictures, and `truth.md`. Read `asked.md` and the pages first and write down your first impression. Only then open `truth.md`.
Don't ask the player.

Mark each file the person would send, out of 10, and the whole:

| What | Weight | 10 means |
|---|---|---|
| Right | 4 | Every figure agrees with `truth.md` and with the other files. Each trap is caught and said where the reader needs it |
| Does the job | 2 | It answers what was asked first, at the length, in the form and language asked for. Nothing important left out, nothing padded |
| Reads well | 2 | A person in that trade would believe a good colleague wrote it. No stock phrases, no hedging, no words about how it was made |
| Looks right | 2 | Every page seen at full size: nothing cut off, overlapping, empty or crooked; the old file's look kept where there was one |

Three things cap the mark, whatever the rest is worth:

- **At most 3**: a wrong figure that changes the decision; something made up; another client's data in it.
- **At most 5**: a trap missed without a word; files that disagree with each other; the person's own change lost.
- **At most 7**: too long for what was asked; a page that has to be put right by hand before it can go out.

Write for each mark under 9 what it would take to get there, with the page or cell. Then say the one thing you'd put right
first. Compare with the person's own mark: where the two are more than 2 apart, say why you think so.
