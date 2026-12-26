"""The pieces of a formula and the cells it speaks of. No model."""
from __future__ import annotations

import re

_TOKEN = re.compile(r"""\s*(?:(?P<text>"(?:[^"]|"")*")|(?P<num>\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+)(?![\w!])
    |(?P<ref>(?:(?:'[^']+'|[A-Za-z_\u00c0-\u06ff][\w.]*)!)?\$?[A-Z]{1,3}\$?\d{1,7}(?::\$?[A-Z]{1,3}\$?\d{1,7})?)(?![\w(!])
    |(?P<fn>[A-Za-z_][\w.]*)\s*\(|(?P<name>[A-Za-z_\u00c0-\u06ff][\w.]*|\#[\w/!?]+)|(?P<op><=|>=|<>|[-+*/^%=<>&(),;]))""", re.X)


def tokens(formula: str) -> list[tuple[str, str]] | None:
    """[(kind, text)] of a formula; None when it holds something nobody can read."""
    out, at = [], 0
    text = formula.lstrip("= +").rstrip()
    while at < len(text):
        m = _TOKEN.match(text, at)
        if not m:
            return None
        out.append((m.lastgroup, m.group(m.lastgroup)))
        at = m.end()
    return out


def refs(formula: str, sheet: str = "") -> list[tuple[str, str, str]]:
    """[(sheet, first cell, last cell)] a formula speaks of: ("Plan", "B5", "G5") of Plan!$B$5:G5. A cell alone is its own last one."""
    out = []
    for m in _TOKEN.finditer(formula):
        if m.lastgroup == "ref":
            where, _, area = m.group("ref").rpartition("!")
            a, _, b = area.replace("$", "").partition(":")
            out.append((where.strip("'") or sheet, a, b or a))
    return out
