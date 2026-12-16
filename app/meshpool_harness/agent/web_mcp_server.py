"""Meshpool web tools as an MCP server, so every harness can search and read the web without a browser.

Tools: web_search, web_fetch, web_research. Built on meshpool_harness.web (keyless DuckDuckGo and Brave, or the
search API key the user set in settings).
"""
from __future__ import annotations

import re

from meshpool_harness import web as W
from meshpool_harness.agent.mcp_stdio import Tool, ToolFailed, serve


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


RECENCY = {"type": "string", "enum": ["", "day", "week", "month", "year"],
           "description": "Only results from the last day, week, month or year. Empty for any time."}


# The web said no (a page missing or blocked, engines resting after a rate limit): an answer, not a failed call. As
# failures, three in a row made Hermes pause the whole web server for up to a minute, and the agent ran "sleep 60" to
# wait it out (0.0.36 gate, Egyptian DCF: four pauses, about four minutes). A wrong call (no query, a bad URL) still fails.
_SOFT = re.compile(r"(?i)\bHTTP [45]\d\d\b|resting after a rate limit|blocks automated|no results|timed? ?out|"
                   r"not found|forbidden|too many requests|could not reach|connection reset|bad gateway")


# The caller's own mistake (no query, a link that is not a web address) or a site the user's settings refuse: worded
# for the agent, and no incident, since nothing in meshpool failed (0.0.36 gate, dcf-egp: one web_fetch of a link
# without http(s) was logged as an unrecovered tool error and failed the run)
_WRONG = re.compile(r"(?i)^url must start|^query is empty|^refused ")


def _soft(e: Exception, what: str) -> str:
    if _WRONG.search(str(e)):
        raise ToolFailed(f"{e}. Pass a full public web address (https://...) or a non-empty query.") from None
    if not _SOFT.search(str(e)):
        raise ToolFailed(str(e))
    tail = (" Do not wait for the engines: read pages you already know with web_fetch, or go on with what you have "
            "and say what is missing." if "resting" in str(e)
            else "" if "another source" in str(e) else " Try another source; do not fetch it again.")
    return f"{what}: {e}.{tail}"


def web_search(query: str, max_results: int = 8, recency: str = "", site: str = "") -> str:
    try:
        return W.format_results(W.search(query, max_results, recency, "", site))
    except W.WebError as e:
        return _soft(e, "No results this time")


def web_fetch(url: str, start: int = 0, max_chars: int = 15000, links: bool = False) -> str:
    try:
        return W.format_page(W.fetch(url, ocr="never"), start, max(2000, min(int(max_chars or 15000), 60000)), links)
    except W.WebError as e:
        return _soft(e, f"Could not read {url}")


def web_research(question: str, queries: list | None = None, max_sources: int = 6, recency: str = "",
                 site: str = "", deep: bool = False, subquestions: list | None = None, check: str = "",
                 ledger: str = "") -> str:
    try:
        if check:
            return W.verify_numbers(check, ledger)
        if deep or subquestions:
            return W.deep_research(question, subquestions, 3, max_sources if max_sources > 6 else 8, recency,
                                   queries=queries)
        return W.research(question, queries, max_sources, recency, site)
    except W.WebError as e:
        return _soft(e, "No research results this time")


TOOLS = {
    "web_search": Tool(web_search, "Search the web. Returns titles, links and snippets. Use this, not the browser, "
                       "to look things up. Then read pages with web_fetch, or use web_research to do both at once.",
                       {"query": {"type": "string"}, "max_results": {"type": "integer", "description": "1 to 20, default 8"},
                        "recency": RECENCY, "site": {"type": "string", "description": "Limit to one site, e.g. sec.gov"}},
                       ["query"]),
    "web_fetch": Tool(web_fetch, "Read a web page, PDF or Office file from a URL as clean text (title, date, main "
                      "content). Long pages come in parts: call again with start to read on. Use this, not the "
                      "browser, for any public page.",
                      {"url": {"type": "string"}, "start": {"type": "integer", "description": "Character offset to read from"},
                       "max_chars": {"type": "integer", "description": "Default 15000"},
                       "links": {"type": "boolean", "description": "Also list the links on the page"}}, ["url"]),
    "web_research": Tool(web_research, "Research a question in one step: runs several searches in parallel, opens the "
                         "best sources in parallel and returns the passages that answer it, numbered with their links "
                         "so you can cite them. Give 2 to 5 varied queries for broad questions. For a company outside the US, add queries in its local language and name its country or exchange. Call it again with new "
                         "queries to fill gaps, and use web_fetch to read a source in full. For a report, set deep=true with 2 to 6 "
                         "subquestions: it keeps searching and reading PDFs (OCR for scans) and archived copies in several rounds "
                         "until each is answered or shown unavailable (up to two minutes). Before sending a sourced answer, pass it as check= to list any figure that no collected passage contains.",
                         {"question": {"type": "string"},
                          "queries": {"type": "array", "items": {"type": "string"}, "description": "Search queries to run"},
                          "max_sources": {"type": "integer", "description": "Pages to read, 2 to 12, default 6"},
                          "recency": RECENCY, "site": {"type": "string"}, "deep": {"type": "boolean"},
                          "subquestions": {"type": "array", "items": {"type": "string"}},
                          "check": {"type": "string", "description": "A draft answer: its figures are checked against the collected passages"},
                          "ledger": {"type": "string"}}, ["question"]),
}

if __name__ == "__main__":
    try:
        from meshpool_harness import config as C
        C.load_into_env()                        # search API keys from settings
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.web_mcp_server.<module>")
    serve("meshpool-web", TOOLS, instructions="Search and read the web without a browser. Prefer these tools over "
          "browser or computer use for research; use the browser only for pages that need a sign-in or clicks.")
