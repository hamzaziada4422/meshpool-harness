import sys

sys.path.insert(0, ".")
from engines.review import asks as K
from engines.review import together as T

LENGTHS = [
    ("Make a one-pager on Acme for the IC", "document", 1), ("Prepare a 1-pager", "document", 1), ("one page memo please", "document", 1),
    ("IC memo, 4pp max", "document", 4), ("Memo: 2 pp.", "document", 2), ("memo should fit on two sides of A4", "document", 2),
    ("a teaser of 2 pages", "document", 2), ("a 3-page CIM summary", "document", 3), ("a two-page tear sheet", "document", 2),
    ("a 5-slide pitch book", "deck", 5), ("pitchbook of no more than 10 pages", "deck", 10), ("a 10 page IC deck", "deck", 10),
    ("single slide summarising the deal", "deck", 1), ("just one slide", "deck", 1), ("a slide on the valuation", "deck", 1),
    ("Keep the deck to 6", "deck", 6), ("6 slides tops", "deck", 6), ("half a page summary", "document", None),
    ("Board paper (maximum length: 3 pages including appendices)", "document", 3), ("Please limit your response to 500 words", "document", 500),
    ("Memo \u2013 two (2) pages", "document", 2), ("2 page (max) investment memorandum", "document", 2), ("Deck: 5 slides + appendix", "deck", 5),
    ("5 slides excluding cover", "deck", 5), ("Deliverable 1: Model. Deliverable 2: 2-page memo. Deliverable 3: 5-page PowerPoint", "deck", 5),
    ("\u0645\u0630\u0643\u0631\u0629 \u0645\u0646 \u0635\u0641\u062d\u062a\u064a\u0646", "document", 2), ("\u0634\u0631\u064a\u062d\u062a\u064a\u0646 \u0641\u0642\u0637", "deck", 2),
    ("une note de deux pages", "document", 2), ("it says max 2 slides", "deck", 2), ("2 slides max!!", "deck", 2),
    ("cut it to 2 pages", "document", 2), ("make it shorter, 2 pages", "document", 2),      # said about a memo made earlier in the chat
]
DECISIONS = [
    "Buy / Hold / Pass on the equity investment", "Should we participate in the loan?", "Recommend whether IC should approve the acquisition",
    "Give a go/no-go on the bond", "Invest or pass?", "Your lending decision", "Rate the stock (Buy, Hold or Sell)", "Do we tender into the offer?",
    "Recommend an approve or decline decision for the credit line", "Which of the two bids should we accept?",
    "Conclude with an Overweight / Neutral / Underweight rating on the shares",
]

if __name__ == "__main__":
    miss = 0
    for text, kind, want in LENGTHS:
        got = next((a.n for a in K.read(text) if a.kind == kind and a.n), None)
        if got != want:
            miss += 1
            print(f"MISSED | {text} | want {want}, got {got}")
    lost = [d for d in DECISIONS if not T.decisions("Latest message:\n" + d)]
    print(*[f"MISSED | {d}" for d in lost], sep="\n")
    print(f"lengths missed {miss} of {len(LENGTHS)}")
    print(f"decisions missed {len(lost)} of {len(DECISIONS)}")
