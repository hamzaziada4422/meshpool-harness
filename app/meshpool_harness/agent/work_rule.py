"""What the app does when a reply says more than the turn did. It works like picture_rule.py: the reply goes back once, and when
nothing has changed after that, one true line stands below it. A reply is never removed, shortened or rewritten.

  untouched   the message names a file of the folder, and the turn ends without a single step. Nothing can have been read or
              changed, whatever the reply says. When an editor sent the file's text along with a question, the reply does not go
              back, but the line that nothing was changed stands below it: "can you sort it out?" is a question too.
  left_out    a file was changed, and words the person put in quotation marks, or a figure, stand in nothing the turn wrote or read.
              Figures count in a short message only: a long brief is full of dates and limits that belong in no file.
  not_there   the message asks about a named file, nothing was changed, and the answer gives a figure that nothing in the chat and no
              named file holds, and that does not follow from the figures that are there (Figures).
  language    the reply went back for its language once and is still in another script than the person's.

It does not read promises or claims in the reply. Known and accepted: an answer about a file's name costs one more request, so does a
ratio of two figures far apart when the answer names neither. In a file of thousands of figures most invented ones pass, because
something there adds up to them. A missing part without quotation marks or a figure ("... and how many employees?") goes unseen."""
from __future__ import annotations

import bisect
import json
import os
import re
import unicodedata
from pathlib import Path

from meshpool_harness.agent import critic
from meshpool_harness.agent.picture_rule import _asks_something, own, say

NOTHING = ("[meshpool] The message names {names}, and no tool ran in this turn, so nothing was read or changed. Do the work now. "
           "If the message needs no file, give the same answer again.")
PARTS = ("[meshpool] This stands in the message and in nothing you wrote or read in this turn: {parts}. If it belongs in the work, do "
         "it now and answer again. If not, give the same answer again.")
LOOSE = ("[meshpool] In your answer, and neither in {names} nor in anything you read: {parts}. Look it up in the file and put it right. "
         "If you worked it out, show from which figures.")
_QUOTED = re.compile(r"[\"\u201c\u201e\u00ab]([^\"\u201c\u201d\u201e\u00ab\u00bb\n]{4,160})[\"\u201c\u201d\u00bb]")
_FIGURE = re.compile(r"(?<![\w.,/-])\d[\d.,]*(?![\w/-])")
SHORT = 300


def _off(agent) -> bool:
    return bool(agent.plan or getattr(agent, "mode", "") == "plan" or getattr(agent, "_is_grader", False) or getattr(agent, "_delegate_depth", 0)
                or getattr(agent, "reports_to_agent", False) or getattr(agent, "goal_active", False)
                or os.environ.get("MH_FINISH_CHECK", "1") == "0")


def _calls(agent, start: int) -> list:
    """(tool, arguments as text) of every call from message `start` on."""
    return [(str((c.get("function") or {}).get("name") or ""), str((c.get("function") or {}).get("arguments") or ""))
            for m in agent.messages[start:] if m.get("role") == "assistant" for c in m.get("tool_calls") or []]


def _named(agent) -> list:
    """The files at the top of the chat's folder that the message names, but not one attached to it (its text came along)."""
    said = str((getattr(agent, "_user_said", None) or [""])[-1] or "").lower()
    mine = own(agent).lower()
    try:
        names = [e.name for e in os.scandir(agent.root) if not e.name.startswith(".") and "." in e.name and e.is_file()]
    except OSError:
        return []
    return sorted(n for n in names if n.lower() in mine and said.count(n.lower()) == mine.count(n.lower()))


def _came_along(agent) -> set:
    """The files an editor sent along with a question, text and all (acp_server.prompt): they have been read. A request for a change is
    not answered by reading, so it, and a message that can't be told to be a question, leaves them out."""
    words, paths = getattr(agent, "sent_along", None) or ("", ())
    if not paths or any(map(critic.asks_for_change, re.split(r"(?<=[.?!\u061f])\s+|\n+", words))) \
            or not (critic._QUESTION.match(words) or _asks_something(words)):
        return set()
    return {re.split(r"[/\\]", p)[-1].lower() for p in paths}             # by name: an editor beside a container has another path for it


def untouched(agent, g: dict, here=None) -> list:
    """The named files, when no step ran in this turn, none of the chat's earlier steps names them and the disk shows no change.
    here: the files that count as read already (_came_along, unless another set is given)."""
    start = g.get("msg0", 0)
    if _off(agent) or _calls(agent, start) or not agent._turn_ask_is_own(g):
        return []
    before = " ".join(a for _, a in _calls(agent, 0)).lower()
    mine = own(agent).lower()
    here = _came_along(agent) if here is None else here
    names = [n for n in _named(agent) if "@" + n.lower() not in mine and n.lower() not in here]     # @name puts the file's text in the message
    try:
        if any(os.stat(os.path.join(agent.root, n)).st_mtime > g.get("t0", 0) for n in names):
            return []
    except OSError:
        return []
    return [n for n in names if n.lower() not in before]


def _flat(text: str) -> str:
    return " ".join(re.sub(r"[\u201c\u201d\u201e\u00ab\u00bb\"\\]", " ", text).replace("\u2019", "'").lower().split())


def _western(text: str) -> str:
    """Its digits and the signs between them as 1,800.50, letter for letter: "١٬٨٠٠٫٥٠" is the same figure."""
    if text.isascii():
        return text
    text = "".join(str(unicodedata.digit(c)) if c.isdecimal() else c for c in text)
    return re.sub(r"(?<=\d)[\u066c\u060c](?=\d{3}(?!\d))", ",", re.sub(r"(?<=\d)\u066b(?=\d)", ".", text))


def _failed(agent, start: int) -> set:
    """Which of _calls(agent, start) ended in an error and wrote nothing. A shell command may have written before it failed."""
    from meshpool_harness.agent.check_guard import _SHELL
    said = {m.get("tool_call_id"): str(m.get("content") or "") for m in agent.messages[start:] if m.get("role") == "tool"}
    calls = [c for m in agent.messages[start:] if m.get("role") == "assistant" for c in m.get("tool_calls") or []]
    return {k for k, c in enumerate(calls) if said.get(c.get("id"), "").startswith("ERROR")
            and str((c.get("function") or {}).get("name") or "") not in _SHELL}


def left_out(agent, g: dict) -> tuple[list, list]:
    """(quoted words, figures) of the message that no call of this turn holds and no result showed."""
    start = g.get("msg0", 0)
    calls = _calls(agent, start)
    from meshpool_harness.agent import honesty
    from meshpool_harness.agent.core import PLAN_MCP, _changes_things
    changed = [n for n, a in calls if n.replace("-", "_") not in PLAN_MCP and _changes_things({"function": {"name": n, "arguments": a}})]
    if _off(agent) or not changed or not agent._turn_ask_is_own(g) or not _named(agent):
        return [], []
    ask = own(agent)
    failed = _failed(agent, start)
    seen = []
    for k, (_, a) in enumerate(calls):
        if k in failed:                                           # its words were asked for, not written
            continue
        try:
            seen.append(json.dumps(json.loads(a), ensure_ascii=False).replace("\\n", " "))
        except ValueError:
            seen.append(a)
    seen += [str(m.get("content") or "") for m in agent.messages[start:] if m.get("role") == "tool" and not str(m.get("content") or "").startswith("ERROR")]
    text = _flat(" ".join(seen))
    words = [q.strip() for q in _QUOTED.findall(ask) if len(q.split()) > 1 and _flat(q) not in text]
    figures = []
    if len(ask) <= SHORT:
        bare = ask
        for n in _named(agent):
            bare = re.sub(re.escape(n), " ", bare, flags=re.I)
        have = {x.rstrip(".,").replace(",", "") for x in re.findall(r"\d[\d.,]*", _western(text))}
        values = {float(x) for x in have if x.count(".") < 2}
        bare = _QUOTED.sub(" ", bare)                             # 26,90 and 1 234,50 stand in a cell as 26.9 and 1234.5:
        written = [n.at for n in honesty._numbers(bare, keep_years=True) if honesty.fits(n, lambda x: {x.value, x.value / x.scale} & values)]
        for m in _FIGURE.finditer(_western(bare)):
            n = m.group().rstrip(".,")
            f = bare[m.start():m.start() + len(n)]                    # as the person wrote it
            n = n.replace(",", "")
            try:
                share = f"{float(n) / 100:g}"
            except ValueError:
                share = n
            same = any(a <= m.start() < b for a, b in written)
            if n not in have and share not in have and not same and f not in figures:
                figures.append(f)
    return words, figures


def _near(want: float, tol: float, have: list) -> bool:
    i = bisect.bisect_left(have, want - tol)
    return i < len(have) and have[i] <= want + tol


class Figures:
    """The figures of a text, line by line, and what follows from them. A figure is held when it is one of these at any scale (4,200
    in a table of thousands is 4.2 million; 0.14 is 14%), or worked out: the sum or mean of figures that stand in a run, along a line
    or down a column, or a sum, difference, product, ratio, change or yearly growth of two that are next to each other or of which
    the answer names one. Everything is worked out once, then looked up. `texts`: the rows of each text, because nobody adds up a
    column that begins in the message and ends in the file."""

    def __init__(self, texts: list):
        self.all = sorted({v for rows in texts for r in rows for v in r})
        texts = [[[v for v in r if not 1900 <= v <= 2100] for r in rows] for rows in texts]              # nor years
        self.have = sorted({v for rows in texts for r in rows for v in r})
        runs = [run for rows in texts for run in
                (*rows, *([r[i] for r in rows if len(r) > i] for i in range(min(12, max(map(len, rows), default=0)))))]
        self.made, self.ratios = [], []
        for run in runs:
            for i, first in enumerate(run):
                total = first
                for k, v in enumerate(run[i + 1:i + 60], 2):
                    total += v
                    self.made += (total, total / k)
            for a, b in zip(run, run[1:]):
                self._two(a, b)
        self.made.sort()
        self.ratios.sort()

    def _two(self, a: float, b: float) -> None:
        self.made += (a + b, abs(a - b), a * b)
        if a and b:
            self.made += (a / b, b / a)
            self.ratios += (a / b, b / a)

    def holds(self, n, named: list) -> bool:
        tol = max(0.5 * 10 ** -n.decimals, 1e-9)
        shown = abs(n.value / (n.scale or 1.0))
        money = n.scale != 1.0 or len(n.unit) == 3                  # "6.2 million" and "EUR 6.2" are no percentages
        wants = [(shown * f, tol * f) for f in (1, 1e3, 1e6, 1e9, 1e-3, 1e-6, 1e-9, *(() if money else (1e-2, 1e2)))]
        if any(_near(w, t, self.all) for w, t in wants):
            return True
        wants = wants[:7]                                    # a figure worked out is in the same unit, or in thousands of it
        share, st = shown / 100, tol / 100
        grown = [] if money else [((1 + d) ** y, st * y * (1 + d) ** (y - 1)) for d in (share, -share) if d > -1 for y in range(1, 11)] + [(share, st)]
        if any(_near(w, t, self.made) for w, t in wants) or any(_near(w, t, self.ratios) for w, t in grown):
            return True
        for a in named:
            if not a or 1900 <= a <= 2100:
                continue
            for w, t in wants:
                if _near(w - a, t, self.have) or _near(a - w, t, self.have) or _near(a + w, t, self.have) or _near(w / a, t / a, self.have) \
                        or w and (_near(a / w, a * t / w ** 2, self.have) or _near(a * w, a * t, self.have)):
                    return True
            if any(_near(a / q, a * t / q ** 2, self.have) or _near(a * q, a * t, self.have) for q, t in grown if q):
                return True
        return False


def _given(said: str) -> str:
    """A message without what the app put there itself: the clock, the folder's path, the sizes of its files, the programs'
    versions, its own notes. The clock (14:57) and the folder's number made an invented figure "follow"."""
    first, *rest = re.sub(r"<environment_snapshot>.*?</environment_snapshot>", "", said, flags=re.S).split("\n\n\u200b")
    out = [first]
    for part in rest:
        if part.startswith("Today is "):
            out.append(part.partition("\n")[2])                 # below it: what it remembers, the project's notes
        elif "<environment_context>" in part:
            out += re.findall(r'<file path="[^"]*">\n(.*?)\n</file>', part, re.S)
        elif not part.startswith("[meshpool]"):
            out.append(part)
    return "\n".join(out)


def not_there(agent, g: dict, final: str) -> list:
    """The figures of the answer, as written, that neither the chat nor the named files hold and that do not follow from them."""
    start = g.get("msg0", 0)
    from meshpool_harness.agent import honesty
    if _off(agent) or not _calls(agent, start) or getattr(agent.ws, "turn_files", None) or not agent._turn_ask_is_own(g):
        return []
    names = _named(agent)
    said = [n for n in honesty._numbers(final) if honesty._material(n) and abs(n.value) not in (0, 100)]
    if not names or not said:
        return []
    texts = [_given(t) if m["role"] == "user" else t for m in agent.messages if m.get("role") in ("user", "tool")
             for t in [str(m.get("content") or "")] if not t.startswith("[meshpool]")]             # what the app sent back names the figure too
    read = [honesty.read_whole(Path(agent.root) / n, 200000) for n in names[:5]]
    if len(names) > 5 or not all(whole for _, whole in read):                                                # a photo, a scan, a long file: the figure may well stand there
        return []
    texts += [text for text, _ in read]
    tables, size = [], 0
    for text in texts:
        lines = [honesty.pool(line_) for line_ in text.splitlines()]
        size += sum(len(ways[0]) for ways in lines)
        for k in range(max(map(len, lines), default=1)):      # a table of its own for each way to read "1.234" and "580,690"
            tables.append([])
            columns, sheet = {}, 0
            for raw, ways in zip(text.splitlines(), lines):
                found = ways[min(k, len(ways) - 1)]
                sheet += raw.startswith("#")
                if raw.startswith("|"):
                    for x in found:
                        columns.setdefault((sheet, raw.count("|", 0, x.at[0])), []).append(x.value)
                if found:                                     # as written, and in full: "4.2 million" is 4.2 and 4,200,000
                    tables[-1].append([abs(x.value / (x.scale or 1.0)) for x in found])
                    if any(x.scale != 1.0 for x in found):
                        tables[-1].append([abs(x.value) for x in found])
            tables.append([[abs(sum(c)), abs(sum(c) / len(c))] for c in columns.values() if len(c) > 60])      # shorter: Figures adds them up
    tables.append([[int(n) - 1.0] for t in texts for n in re.findall(r"\b(\d{2,9}) rows x \d", t)])     # "600 items" in a table of 601 rows
    if not any(tables) or size > 8000:                        # nothing to hold it against, or too much to hold it against while someone waits
        return []
    known = Figures(tables)

    def bare(way: list) -> list:
        return [abs(x.value / (x.scale or 1.0)) for x in way]

    used: set = set()
    rates = {x.value / 100 for n in said for way in [[n], *n.other] for x in way if x.unit == "%"}

    def with_a_rate(x) -> bool:                               # "with 20% VAT: 29.88": a held figure and a percentage the answer states
        if x.unit == "%":                                     # a percentage only when it led to a figure: 43.7 is always 43.7% of a 100
            return x.value / 100 in used
        tol, shown = max(0.5 * 10 ** -x.decimals, 1e-9), abs(x.value / (x.scale or 1.0))
        led = {r for r in rates for f in (1 + r, 1 - r, 1 / (1 + r), r) for have in (known.have, known.made)      # made: a total with its VAT
               if f > 0 and _near(shown / f, tol / f, have)}
        used.update(led)
        return bool(led)
    good = [v for n in honesty._numbers(final) for v in bare(honesty.fits(n, lambda x: known.holds(x, [])))]
    for n in said:
        if n.unit != "%" and not honesty.fits(n, lambda x: known.holds(x, good)):
            honesty.fits(n, with_a_rate)
    out = []
    for n in said:
        if way := honesty.fits(n, lambda x: known.holds(x, good) or with_a_rate(x)):
            good += bare(way)                                 # what follows from a figure that follows is fine too
        elif n.raw not in out:
            out.append(n.raw)
    return out


def send_back(agent, g: dict, final: str, tools_off: bool) -> bool:
    """Once in a turn, for one of the three."""
    if g.get("work_back") or tools_off or getattr(agent, "_pace_wrapped", False) or not final.strip() or _asks_something(final):
        return False
    names = untouched(agent, g)
    if names:
        g["work_nothing"] = True                              # the code check (critic.py) does not ask for the same again
        note = NOTHING.format(names=", ".join(names[:5]))
    else:
        words, figures = left_out(agent, g)
        loose = [] if words or figures else not_there(agent, g, final)
        if not words and not figures and not loose:
            return False
        note = LOOSE.format(names=", ".join(_named(agent)[:5]), parts=", ".join(loose[:6])) if loose else \
            PARTS.format(parts=", ".join([f'"{w}"' for w in words[:5]] + figures[:5]))
    g["work_back"] = True
    agent.messages.append({"role": "user", "content": note})
    return True


def line(agent, g: dict, final: str) -> str:
    """"" when nothing has to be said."""
    if not final.strip() or _off(agent):
        return ""
    if g.get("lang_nudged"):
        from meshpool_harness import replytext
        if replytext.wrong_language(agent._user_texts(), final):
            return say(agent, "work.language")
    if _asks_something(final):
        return ""
    if not g.get("work_back"):
        return say(agent, "work.unchanged") if _came_along(agent) and not untouched(agent, g) and untouched(agent, g, set()) else ""
    if untouched(agent, g):
        return say(agent, "work.nothing")
    words, figures = left_out(agent, g)
    if words or figures:
        return say(agent, "work.part", part=", ".join((words + figures)[:3]))
    loose = not_there(agent, g, final)
    return say(agent, "work.not_there", part=", ".join(loose[:3]), names=", ".join(_named(agent)[:3])) if loose else ""
