# Design brief: meshpool desktop

**What it is.** A desktop app where people ask for work in plain words and get finished files back: documents, workbooks, decks, PDFs, small tools, answers. It works in the person's own folders, asks before anything risky, and shows what it did and what it cost.

**Who uses it.** Office people, not developers. Sara Haddad (see `agents.md`) is the one we draw for. She comes to: get a file made, change a file made earlier, get an answer she can trust, find last week's work, and approve or stop something. She has ten minutes and a client waiting.

**The idea.** "Exact, calm, accountable. A tidy desk of real files with a work log beside it." Her files are the most beautiful thing on the screen, and everything else steps back. She should see her document, not an icon of one.

**What is wrong today.** Nearly all text is 12 to 14 px in two close weights, grey on grey, so nothing leads. The brand blue is only in dots and the main buttons are black. Home shows two adverts and none of her work. The end of a reply is up to eight separate bits. File cards show a "W" on grey. Artifacts are grey tiles, Projects are identical cards, empty pages are empty boxes, Settings is a menu in a menu in a window, dark mode is one flat near-black. The full list is section 5.1 of the main brief; the pictures are in `before/`.

**What we want.** Clear size steps. Blue for the one main action on a screen. Real page pictures. Warmth and depth without decoration. Small quick movement that explains a change. Three clear levels of depth in dark.

**What we refuse.** Purple gradients, glows, glass, emoji as icons, cards inside cards, a centred greeting over four suggestion boxes, an uppercase label above every heading, short coloured lines beside titles, and anything that looks like Claude's or ChatGPT's own app.

**Fixed.** The logo (`app/meshpool_harness/ui/brand/`), text contrast of 4.5 to 1 or more, the cost total (kept, in one quiet place), right to left for Arabic, 760 px wide windows, 200% text. May change if clearly better: IBM Plex, the blue `#1F6FD0`, token names and values in `ui/brand/tokens.css`. Fonts ship inside the app, so any new family must be open licence, small, and cover Arabic or pair with one that does.

**Words.** Real text and file names from the cast. No filler. "meshpool" in lower case, sentence case, no em dashes.
