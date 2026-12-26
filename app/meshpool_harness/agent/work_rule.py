"""What the app does when a reply says more than the turn did. It works like picture_rule.py: the reply goes back once, and when
nothing has changed after that, one true line stands below it. A reply is never removed, shortened or rewritten.

  untouched   the message names a file of the folder, and the turn ends without a single step. Nothing can have been read or
              changed, whatever the reply says.
  left_out    a file was changed, and words the person put in quotation marks, or a figure, stand in nothing the turn wrote or read.
              Figures count in a short message only: a long brief is full of dates and limits that belong in no file.
  language    the reply went back for its language once and is still in another script than the person's.

It does not read promises or claims in the reply. Known and accepted: an answer about a file's name costs one more request, and
a missing part without quotation marks or a figure ("... and how many employees?") goes unseen."""
from __future__ import annotations

import json
import os
import re

from meshpool_harness.agent.picture_rule import _asks_something, own, say

NOTHING = ("[meshpool] The message names {names}, and no tool ran in this turn, so nothing was read or changed. Do the work now. "
           "If the message needs no file, give the same answer again.")
PARTS = ("[meshpool] This stands in the message and in nothing you wrote or read in this turn: {parts}. If it belongs in the work, do "
         "it now and answer again. If not, give the same answer again.")
_QUOTED = re.compile(r"[\"\u201c\u201e\u00ab]([^\"\u201c\u201d\u201e\u00ab\u00bb\n]{4,160})[\"\u201c\u201d\u00bb]")
_FIGURE = re.compile(r"(?<![\w.,/-])\d[\d.,]*(?![\w/-])")
SHORT = 300


def _off(agent) -> bool:
    return bool(agent.plan or getattr(agent, "mode", "") == "plan" or getattr(agent, "_is_grader", False) or getattr(agent, "_delegate_depth", 0)
                or getattr(agent, "reports_to_agent", False) or getattr(agent, "goal_active", False)
                or os.environ.get("MH_FINISH_CHECK", "1") == "0")


def _calls(agent, start: int) -> list:
    """(tool, arguments as text) of every call from message `start` on."""
    return [(str((c.get("function") or {}).get("name") or "").split("__")[-1], str((c.get("function") or {}).get("arguments") or ""))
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


def untouched(agent, g: dict) -> list:
    """The named files, when no step ran in this turn, none of the chat's earlier steps names them and the disk shows no change."""
    start = g.get("msg0", 0)
    if _off(agent) or _calls(agent, start) or not agent._turn_ask_is_own(g):
        return []
    before = " ".join(a for _, a in _calls(agent, 0)).lower()
    mine = own(agent).lower()
    names = [n for n in _named(agent) if "@" + n.lower() not in mine]     # @name puts the file's text in the message
    try:
        if any(os.stat(os.path.join(agent.root, n)).st_mtime > g.get("t0", 0) for n in names):
            return []
    except OSError:
        return []
    return [n for n in names if n.lower() not in before]


def _flat(text: str) -> str:
    return " ".join(re.sub(r"[\u201c\u201d\u201e\u00ab\u00bb\"\\]", " ", text).replace("\u2019", "'").lower().split())


def left_out(agent, g: dict) -> tuple[list, list]:
    """(quoted words, figures) of the message that no call of this turn holds and no result showed."""
    start = g.get("msg0", 0)
    calls = _calls(agent, start)
    from meshpool_harness.agent.core import _changes_things
    changed = [n for n, a in calls if _changes_things({"function": {"name": n, "arguments": a}})]
    if _off(agent) or not changed or not agent._turn_ask_is_own(g) or not _named(agent):
        return [], []
    ask = own(agent)
    seen = []
    for _, a in calls:
        try:
            seen.append(json.dumps(json.loads(a), ensure_ascii=False).replace("\\n", " "))
        except ValueError:
            seen.append(a)
    seen += [str(m.get("content") or "") for m in agent.messages[start:] if m.get("role") == "tool"]
    text = _flat(" ".join(seen))
    words = [q.strip() for q in _QUOTED.findall(ask) if len(q.split()) > 1 and _flat(q) not in text]
    figures = []
    if len(ask) <= SHORT:
        bare = ask
        for n in _named(agent):
            bare = re.sub(re.escape(n), " ", bare, flags=re.I)
        have = {x.rstrip(".,").replace(",", "") for x in re.findall(r"\d[\d.,]*", text)}
        for f in _FIGURE.findall(_QUOTED.sub(" ", bare)):
            f = f.rstrip(".,")
            n = f.replace(",", "")
            try:
                share = f"{float(n) / 100:g}"
            except ValueError:
                share = n
            if n not in have and share not in have and f not in figures:
                figures.append(f)
    return words, figures


def send_back(agent, g: dict, final: str, tools_off: bool) -> bool:
    """Once in a turn, for one of the two."""
    if g.get("work_back") or tools_off or getattr(agent, "_pace_wrapped", False) or not final.strip() or _asks_something(final):
        return False
    names = untouched(agent, g)
    if names:
        g["work_nothing"] = True                              # the code check (critic.py) does not ask for the same again
        note = NOTHING.format(names=", ".join(names[:5]))
    else:
        words, figures = left_out(agent, g)
        if not words and not figures:
            return False
        note = PARTS.format(parts=", ".join([f'"{w}"' for w in words[:5]] + figures[:5]))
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
    if _asks_something(final) or not g.get("work_back"):
        return ""
    if untouched(agent, g):
        return say(agent, "work.nothing")
    words, figures = left_out(agent, g)
    return say(agent, "work.part", part=", ".join((words + figures)[:3])) if words or figures else ""
