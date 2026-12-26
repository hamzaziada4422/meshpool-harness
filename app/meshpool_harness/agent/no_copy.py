"""A step that could write over a file Undo has no copy of (checkpoints.held): the person is asked first, with the file's
name and the reason, or the step stops where nobody is asked. And what a program changed before anyone could know is said
at once (checkpoints.lost)."""
from __future__ import annotations

import json

from meshpool_harness.core import permrules as PR
from meshpool_harness.core.tools import ToolError
from meshpool_harness.harnesses.safe_tools import SAFE_MCP

ASK = {"room": "There is no room to keep a copy of {}", "rights": "meshpool isn't allowed to save a copy of {}",
       "save": "A copy of {} couldn't be saved", "size": "{} {} too large to keep a copy of", "read": "{} can't be read, so there is no copy"}


def _names(paths: list) -> str:
    n = [f"{p.rsplit('/', 1)[-1]} (in {p.rsplit('/', 1)[0]})" if "/" in p else p or "what is in this folder" for p in paths]
    more = len(n) - 4
    return ", ".join(n[:4]) + f" and {more} more" if more > 0 else " and ".join([", ".join(n[:-1]), n[-1]] if n[1:] else n)


def ask(agent, cp, ctx, name: str, args: dict):
    """-> (the open cp.tool context, allowed, the person's note). The step's window is open when this is called; it is shut
    while the person reads, and opened again after a yes, so the copies are tried again too."""
    safe = name.replace("-", "_") in SAFE_MCP
    while held := {} if safe else cp.held(json.dumps(args, ensure_ascii=False)):
        ctx.__exit__(None, None, None)
        cp.lost()
        by = {}
        for p, why in sorted(held.items()):
            by.setdefault(why, []).append(p)
        why, paths = next(iter(by.items()))
        what = ASK[why].format(_names(paths), "is" if len(paths) == 1 else "are") + ", so this change couldn't be undone."
        if agent.mode == "bypass" or not agent.approve:
            agent.emit({"type": "status", "text": f"{what} The step stopped, and nothing was changed.", "detail": ""})
            raise ToolError(f"Nothing was changed. {what} Nobody is asked here, so the step stopped. Tell the user which file it is and why, "
                            "and don't write it another way.")
        detail = "\n".join([*PR.commands_of(name, args), *(f"{p}: {ASK[w].format(p, 'is')}" for p, w in list(held.items())[:200] if p)])
        kind = "mcp" if name.startswith("mcp__") else "bash" if PR.commands_of(name, args) else "edit"
        decision, note = agent._asked(PR.approve_with_scope, agent.approve, kind, f"{what} Go ahead?", detail[:6000], "once")
        if decision not in ("yes", "always", "save"):
            return ctx, False, note or ""
        cp.agree(held)
        ctx = cp.tool(name, args)
        ctx.__enter__()
    return ctx, True, ""


def tell(emit, gone: dict) -> str:
    by = {}
    for p, why in gone.items():
        by.setdefault(why, []).append(p)
    said = " ".join(f"{_names(sorted(ps))} changed, and that can't be undone: "
                    f"{why.replace(' it ', ' them ').replace('it is', 'they are').replace(' copy of it', ' copy of them') if ps[1:] else why}."
                    for why, ps in by.items())
    emit({"type": "status", "text": said, "detail": "\n".join(f"{p}: {why}" for p, why in sorted(gone.items()))})
    return said
