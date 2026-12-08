# The MD supervises the maker (engines/review/maker_md.py)

By default, for any Excel, Word or PowerPoint request: the request goes to the MD, who writes the maker a detailed build brief from the
framework for that kind of document (`doc_kinds.FRAMEWORK`: structure, tabs, required sources, checks, conventions). The maker
builds to the brief. The deterministic gates run (`office_finish.check_file`: workbook rules, source gaps, Word rules W1-W19). The MD
then reads the result against a client-ready investment-bank standard and returns targeted objections; only those go back to the
maker, for up to three rounds. The user's own words override the MD at every step. Off: `MH_MD_SUPERVISE=0`.

Where it is wired: `make_spreadsheet` appends the brief to the request automatically; `ask_md` with question "Brief for: <request>"
returns the brief for Word and PowerPoint (the agent prompt says to call it before `make_document`); the end-of-turn finish gate runs the
MD's review on every Word, Excel or PowerPoint file that passed the checks. The deck engine (deck thread) can call `maker_md.plan` and
`maker_md.review` the same way. Proven offline with `core.client.MockClient` in `tests/test_maker_md.py` (budget: brief, build, gate
fails, MD objection, fix, accept).

## Graph engine: native, not LangGraph

LangGraph was evaluated and not adopted. The workflow is four nodes and one bounded cycle (brief, build, gate, review, back to build at
most three times), which is a dozen lines of Python (`maker_md.GRAPH` and `run`), while LangGraph would add langchain-core, pydantic and the
checkpoint and SDK packages to a desktop bundle that PyInstaller must freeze on Mac, Windows and Linux (hidden imports, tens of MB, a
fast-moving API to pin), and its state and node abstractions sit beside the agent loop's own tool_health and incident hooks instead of
inside them. The native loop calls `client.chat` for every model step, so the whole run is testable offline with the mock client and
needs no extra dependency. Revisit if the graph grows branches, human-in-the-loop pauses or resumable checkpoints.

Known limit: the MD review makes one model call per file per gate round; on an unreachable endpoint a call can wait for the client's
own timeout, so the gate skips it when `MH_NO_INTERNET=1`.
