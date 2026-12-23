"""What a GraphQL document would do: the kind of each operation in it, read by GraphQL's own lexical rules.

A tool that only reads has to know this before it sends a document. Looking for the word "mutation" is not enough:
GraphQL skips commas and a byte order mark, a comment also ends at a carriage return, and a block string can hold
escaped quotes. So the text is split into tokens as the GraphQL specification says, and a text that does not split
cleanly has no answer (None) instead of a guess.
"""
from __future__ import annotations

import re

_STRING = (r'"""(?:\\"""|(?!\\?""")[^\x00-\x08\x0b\x0c\x0e-\x1f])*"""(?!")'                          # a block string
           r'|"(?!"")(?:[^"\\\x00-\x08\x0a-\x1f]|\\(?:["\\/bfnrt]|u[0-9A-Fa-f]{4}|u\{[0-9A-Fa-f]+\}))*"')
_TOKEN = re.compile(rf"""(?P<skip>[\ufeff\t\n\r ,]+|\#[^\x00-\x08\x0a-\x1f]*)
    |(?P<string>{_STRING})
    |(?P<name>[A-Za-z_][A-Za-z0-9_]*)
    |(?P<other>-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?|\.\.\.|[!$&()\[\]{{}}:=@|])""", re.X)
_PAIR = {")": "(", "]": "[", "}": "{"}


def kinds(document: str) -> set[str] | None:
    """The kinds of definition in the document: query, mutation, subscription, fragment (or whatever word stands where
    one starts). None when it is not a whole GraphQL document."""
    if not isinstance(document, str):
        return None
    found, still_open, at, starts = set(), [], 0, True
    while at < len(document):
        m = _TOKEN.match(document, at)
        if not m:
            return None
        at, tok = m.end(), m.group()
        if m["skip"] or m["string"]:                    # a string where a definition starts is its description
            continue
        if starts:
            found.add("query" if tok == "{" else tok)
            starts = False
        if tok in _PAIR.values():
            still_open.append(tok)
        elif tok in _PAIR:
            if not still_open or still_open.pop() != _PAIR[tok]:
                return None
            starts = tok == "}" and not still_open      # the selection ended, and the definition with it
    return found if found and starts else None


def only_reads(document: str) -> bool:
    """Every operation is known to be a query. Anything else, or a text that cannot be read, is not. A carriage return
    on its own ends a comment by the specification, but some servers read on to the newline and would see another
    document, so such a text is not known to read only."""
    if isinstance(document, str) and re.search(r"\r(?!\n)", document):
        return False
    return (kinds(document) or {"?"}) <= {"query", "fragment"}
