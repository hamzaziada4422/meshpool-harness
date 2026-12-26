"""What the app does when a picture was asked for and the model made none (docs/plan/swarm/bar.md, section 1).

It works from what it knows: was make_image called in this message, how many pictures are there, what error came back.

  send_back(agent, g, final, tools_off)   a message that asks for a picture (make_image.asks), no call, and a reply that
                                          asks nothing (no question mark): the reply goes back once.
  line(agent, g, final)                   the one true line that stands below the reply when there is still no picture, or
                                          when the calls failed: no picture was made, why, and one next step.

The app never pays for a picture by itself, and never removes, shortens or rewrites a reply. It does not read numbers,
plurals, promises or claims in what the person or the model writes. So these are known and accepted: a false "Done" to a
message that is not itself an ask ("make it blue", or the cafe's name after the model asked for it), a false "Done" with a
question mark in it as the first reply, and a wrong number in the reply's text. The cards under the reply show what is
there. A picture that another tool drew into the folder in this message counts as made."""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path

from meshpool_harness.agent import make_image as MI

BACK = ("[meshpool] No picture was made in this turn: make_image was not called. Call make_image now, or say in plain words "
        "what is missing.")
_DRAWN = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".bmp", ".tif", ".tiff", ".avif")
_OTHER_TOOL = re.compile(r"(?i)(?:gen|creat|make|draw|edit|text).*(?:image|picture|photo|logo)|(?:image|picture|photo).*(?:gen|creat|edit)")


def own(agent) -> str:
    """The person's own words of this message, without the notes about attachments."""
    said = str((getattr(agent, "_user_said", None) or [""])[-1] or "").split("\u200b")[0]
    return re.sub(r"\[The user (?:attached|sent)[^\]]*\]", " ", said).strip()


def _asks_something(final: str) -> bool:
    return "?" in final or "\u061f" in final


def _missing(agent, g: dict, c: dict) -> bool:
    """A picture was asked for, or tried, and there is none. Not in Plan mode, a goal's step or a helper's own work."""
    if c["made"] or agent.plan or getattr(agent, "mode", "") == "plan" or getattr(agent, "_is_grader", False) \
            or getattr(agent, "_delegate_depth", 0) or getattr(agent, "reports_to_agent", False) or getattr(agent, "goal_active", False):
        return False
    if not c.get("called") and not MI.asks(own(agent), code=getattr(agent, "profile", "") == "code"):
        return False
    from meshpool_harness.agent.core import _recent_files
    return not _recent_files(agent.root, g.get("t0", 0), _DRAWN) and \
        not any(t != MI.NAME and _OTHER_TOOL.search(t) for t in agent._turn_tools(g))


def send_back(agent, g: dict, final: str, tools_off: bool) -> bool:
    c = MI._count(agent)
    if c.get("called") or c.get("back") or tools_off or getattr(agent, "_pace_wrapped", False) \
            or MI.NAME not in agent._tool_names() or not agent._turn_ask_is_own(g) or not _missing(agent, g, c):
        return False
    if _asks_something(final):                             # the turn waits for the answer: no other check pushes it on either
        g["handed_back"] = g.get("handed_back") or "?"
        return False
    c["back"] = True
    g["act_nudged"] = len(agent.messages)                  # it is told once, not again by the check for a promise
    agent.messages.append({"role": "user", "content": BACK})
    return True


def line(agent, g: dict, final: str) -> str:
    """"" when nothing has to be said."""
    c = MI._count(agent)
    if c.get("kept"):                                      # paid for, and the chat's folder took no file
        return say(agent, "pic.kept", name=str(c["kept"][0].parent))
    if not final.strip() or not c.get("called") and not c.get("back") and _asks_something(final) or not _missing(agent, g, c):
        return ""
    if agent._net_off():
        return say(agent, "pic.no_internet")
    key, words = c.get("why") or ("pic.none", {})
    return say(agent, "pic.none_yet" if key == "pic.none" and _asks_something(final) else key, **words)


def said(agent, g: dict, final: str, files: list) -> bool:
    """The line is due and says it all of these files: they are pictures."""
    return bool(files) and all(str(f).lower().endswith(_DRAWN) for f in files) and bool(line(agent, g, final))


def close(agent, g: dict, final: str) -> str:
    """The end of the turn: the reply as it is, with the line below it when one is due."""
    from meshpool_harness.agent import work_rule
    said = line(agent, g, final) or work_rule.line(agent, g, final)
    if not said:
        return final
    for m in reversed(agent.messages):                     # the model reads it with the next message
        if m.get("role") == "assistant" and not m.get("tool_calls"):
            if isinstance(m.get("content"), str):
                m["content"] = m["content"].rstrip() + "\n\n" + said
            break
    agent.emit({"type": "assistant", "text": said, "append": True, "merged": True, "streamed": False, "has_tools": False})
    return final.rstrip() + "\n\n" + said


@functools.lru_cache(2)
def _strings(lang: str) -> dict:
    return json.loads((Path(__file__).resolve().parents[1] / "ui" / "strings" / f"{lang}.json").read_text(encoding="utf-8"))


def say(agent, key: str, **words) -> str:
    """A sentence for the person, in Arabic when they write in it."""
    ar = bool(re.search(r"[\u0621-\u064a]", own(agent)))
    text = _strings("ar" if ar else "en")[key]
    for k, v in words.items():                             # a file name keeps its own order inside Arabic
        text = text.replace("{" + k + "}", f"\u2066{v}\u2069" if ar else str(v))
    return text
