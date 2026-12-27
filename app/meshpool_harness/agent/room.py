"""How much one reply of the model holds, and what happens to a call that did not fit.

modelcaps.reply_room() knows the room (thinking and answer share it). Here it is used three ways:

  tell(agent, tools, base, model)   the tool that writes files says how long a script may be in one call, so that a long one
                                    is written in parts from the first try. Nothing is said where no such limit is known.
  keep(agent, call, raw)            the text of a call that was cut off is put in the chat's scratch folder, and the model is
                                    told where it is and how to go on from its last line. The call itself is never run: half
                                    a script or half a file is not what was asked for.
  keep_stopped(agent, calls)        the same for a call the person stopped while it was being written."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

SMALL = 20000                   # a reply with more room than this needs no word about it
KEEP_MIN = 400                  # characters: less than this is written again sooner than it is explained
_SHELLS = ("shell", "bash", "exec_command", "bash_start")
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_]\w*)\1")
_OUT = re.compile(r"(>>?)\s*(\"[^\"]+\"|'[^']+'|[^\s;&|<>]+)")
_RUNS = ((re.compile(r"\bpython[\d.]*\b"), "step.py"), (re.compile(r"\bnode\b"), "step.js"), (re.compile(r"\b(?:ba)?sh\b"), "step.sh"))
_KIT = {"deck.py", "slides.md"}          # meshpool's own files in the scratch folder: a kept text never takes their name


def lines_a_call(room: int) -> int:
    """How many lines of a script fit beside the thinking: about half of the room, at some fifty tokens a line."""
    return max(40, min(300, (room or 16384) // 100 // 10 * 10 - 10))


def _writer(names) -> str:
    return "write_file" if "write_file" in names else next((n for n in _SHELLS if n in names), "")


def in_parts(names, room: int = 0) -> str:
    """How to write a long file with the tools this chat has."""
    n = lines_a_call(room)
    if "write_file" in names:
        return f"write_file the first part, then write_file with append=true for each further part of about {n} lines or fewer"
    return f"`cat > file <<'EOF'` for the first part, then `cat >> file <<'EOF'` for each further part of about {n} lines or fewer"


def room_of(agent) -> int:
    try:
        from meshpool_harness import providers as PV
        from meshpool_harness.core import modelcaps as MC
        prov, model = PV.split(agent.current_model())
        return 0 if prov == "chatgpt" else MC.reply_room(PV.endpoint(prov)[0], model)
    except Exception as e:  # noqa: BLE001 - not known
        swallowed(e, "agent.room.room_of")
        return 0


def tell(agent, tools: list) -> list:
    """The tools, the one that writes files with one sentence about the room. Codex's own request stays as it is."""
    room = room_of(agent)
    if not tools or not 0 < room <= SMALL or agent._c171():
        return tools
    at = _writer([t["function"]["name"] for t in tools])
    if not at:
        return tools
    say = (f" One reply holds about {round(room, -3):,} tokens, your thinking included: write a script or file of more than "
           f"{lines_a_call(room)} lines in parts, one call each: {in_parts([at], room)}.")
    return [{**t, "function": {**t["function"], "description": t["function"].get("description", "") + say}}
            if t["function"]["name"] == at else t for t in tools]


# ------------------------------------------------------------------------------------------- what a cut call had written
def _in_shell(script: str) -> list:
    """[(name, its text, >>, whole)] of the texts a shell command writes with heredocs. The last may have no end."""
    out, at = [], 0
    while True:
        m = _HEREDOC.search(script, at)
        eol = script.find("\n", m.end()) if m else -1
        if not m or eol < 0:
            return out
        line = script[script.rfind("\n", 0, m.start()) + 1:eol]
        end = re.compile(rf"^\t*{re.escape(m.group(2))}[ \t]*$", re.M).search(script, eol + 1)
        text = script[eol + 1:end.start() if end else len(script)]
        to = _OUT.search(_HEREDOC.sub(" ", line))
        tee = re.search(r"\btee\s+(-a\s+)?(\"[^\"]+\"|'[^']+'|[^\s;&|<>-]\S*)", line)
        if to and re.search(r"\bcat\b", line):
            out.append((to.group(2).strip("'\""), text, to.group(1) == ">>", bool(end)))
        elif tee:
            out.append((tee.group(2).strip("'\""), text, bool(tee.group(1)), bool(end)))
        else:
            out.append((next((n for rx, n in _RUNS if rx.search(line)), "step.txt"), text, None, bool(end)))
        if not end:
            return out
        at = end.end()


def _in_patch(patch: str) -> list:
    out = []
    for m in re.finditer(r"^\*\*\* Add File: (.+)\n((?:\+.*(?:\n|\Z))*)", patch, re.M):
        whole = patch[m.end():m.end() + 3] == "***"
        out.append((m.group(1).strip(), "".join(x[1:] for x in m.group(2).splitlines(True)), False, whole))
    return out


def texts(name: str, args: dict) -> list:
    """[(file name, text, append, whole)] of the files or scripts a call was writing. append None: a script that was to run."""
    if name == "write_file":
        ok = isinstance(args.get("content"), str) and args.get("path")
        return [(str(args["path"]), args["content"], args.get("append") is True, False)] if ok else []
    if name == "apply_patch":
        return _in_patch(str(args.get("input") or args.get("patch") or ""))
    if name == "run_code":
        return [("step.py", str(args.get("code") or ""), None, False)]
    if name in _SHELLS:
        c = args.get("command") or args.get("cmd") or ""
        if isinstance(c, list):
            if c and c[0] == "apply_patch":
                return _in_patch(str(c[-1]))
            c = c[-1] if c else ""
        return _in_shell(str(c))
    return []


def _scratch(agent) -> str:
    ws = agent.ws
    if getattr(ws, "container", None):
        return ""
    d = ws._scratch({}).get("TMPDIR") or ""
    return d if d and os.path.isdir(d) else ""


def _inside(path: str, folder: str, args: dict) -> bool:
    """The file was to be written in the scratch folder: by its name, or by the folder the command goes to."""
    if re.match(r"\$\{?(?:TMPDIR|TMP|TEMP)\b", path):
        return True
    if os.path.isabs(path):
        return Path(folder).resolve() in Path(path).resolve().parents
    c = args.get("command") or args.get("cmd") or ""
    c = str(c[-1] if isinstance(c, list) and c else c)[:300]
    return bool(re.search(r"\bcd\s+[\"']?(?:\$\{?TMPDIR\b|" + re.escape(folder) + ")", c)) or \
        str(args.get("workdir") or "").startswith((folder, "$TMPDIR"))


def keep(agent, call: dict, raw: str, stopped: bool = False) -> str:
    """Put what a cut call had written in the scratch folder. Returns what the model is told, "" when there was nothing worth
    keeping. The call in the history then shows what was written, so the rest can follow from it."""
    from meshpool_harness.core.wire import close_arguments
    f = call["function"]
    name = f.get("name") or ""
    try:
        args = json.loads(raw)
    except ValueError:
        args = close_arguments(raw)
    if not isinstance(args, dict):
        return ""
    got = [x for x in texts(name, args) if x[1].strip()]
    folder = _scratch(agent) if got and sum(len(x[1]) for x in got) >= KEEP_MIN else ""
    if not folder:
        return ""
    names = agent._tool_names()
    shown, how, last = [], "", ""
    for path, text, append, whole in got:
        if not whole and "\n" in text:
            text = text[:text.rfind("\n") + 1]            # the line it stopped in is written again
        base = re.split(r"[\\/]", path)[-1] or "step.txt"
        here = append is not None and _inside(path, folder, args)
        if here:                                         # with its sub-folder, and never outside the scratch folder
            rel = re.sub(r"^\$(?:\w+|\{\w+\})/*", "", path.replace(folder, "", 1).lstrip("/") if os.path.isabs(path) else path)
            top, to = Path(folder).resolve(), (Path(folder) / rel).resolve()
            if top in to.parents:
                to.parent.mkdir(parents=True, exist_ok=True)
                base = to.relative_to(top).as_posix()
        if not here:                                     # its own name there: another file of that name is not written over
            stem, ext = os.path.splitext("my_" + base if append is not None and base in _KIT else base)
            stem, n = stem + (".part" if append else ""), 1     # .part: more of a file that is in the person's folder
            while (Path(folder) / (base := f"{stem}{n if n > 1 else ''}{ext}")).exists():
                n += 1
        with open(Path(folder) / base, "a" if append and here else "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        at = str(Path(folder) / base) if "write_file" in names else f"$TMPDIR/{base}"
        n = len((Path(folder) / base).read_text(encoding="utf-8").splitlines())
        shown.append(f"{at} now has {n} line{'' if n == 1 else 's'}" + (" (that text is whole)" if whole else ""))
        last = "" if whole else text.rstrip("\n").rsplit("\n", 1)[-1][-200:]
        if name == "run_code":
            how = f"then run_code with exec(open({at!r}).read())"
        elif append is None:
            how = "then run it"
        elif here:
            how = "then use it as you meant to"
        else:
            how = f"then `cat \"{at}\" >> \"{path}\"`" if append else f"then `mv \"{at}\" \"{path}\"`"
    f["arguments"] = json.dumps(args, ensure_ascii=False)
    n = lines_a_call(room_of(agent))
    more = f"write_file path={at} append=true" if "write_file" in names else f"`cat >> \"{at}\" <<'EOF'`"
    head = ("The user stopped this call while it was being written, so it was not run." if stopped else
            f"this {name} call was cut off at the model's output limit, so it was not run.")
    # the file and its number of lines first: a long chat keeps only the first words of an old result
    return (head + " What it had written so far is kept: " + ", ".join(shown) + "." + (
        f" The last line there is:\n{last}\nDo not write those lines again. Go on from the next line with {more}, about {n} lines a "
        f"call, {how}." if last else f" Go on from there, {how}.") + " Nothing else in the call was done.")


def blank(call: dict) -> bool:
    return str((call.get("function") or {}).get("arguments") or "").strip() in ("", "{}")


def cut_calls(agent, calls: list, cut: set, bad: list) -> bool:
    """Every call of a reply that ended at the limit: its text kept, and what the model is told about it (note). True when
    something was kept."""
    raws = {b["id"]: b["raw"] for b in bad}
    notes = agent.__dict__["_cut_notes"] = {}
    for c in calls:
        if c["id"] not in cut:
            continue
        try:
            told = keep(agent, c, raws.get(c["id"]) or c["function"].get("arguments") or "")
        except Exception as e:  # noqa: BLE001 - a text that cannot be kept is asked for again, in parts
            swallowed(e, "agent.room.cut_calls")
            told = ""
        notes[c["id"]] = told
    return any(notes.values())


def note(agent, cid: str, name: str) -> str:
    """The result of a call that was cut off."""
    return (agent.__dict__.get("_cut_notes") or {}).get(cid) or (
        f"this {name} call was cut off at the model's output limit, so its arguments are incomplete and it was not run. Split "
        f"the content into smaller pieces: {in_parts(agent._tool_names(), room_of(agent))}, or make several smaller edits.")


def keep_stopped(agent, live: dict) -> list:
    """The messages that keep the calls the model was writing when the person pressed Stop: the call and its result."""
    calls, results = [], []
    for i in sorted(dict(live or {})):
        c = json.loads(json.dumps(live[i]))
        if not c["function"].get("name"):
            continue
        c["id"] = c.get("id") or f"call_stopped_{i}"
        try:
            told = keep(agent, c, c["function"].get("arguments") or "", stopped=True)
        except Exception as e:  # noqa: BLE001 - Stop always ends the turn
            swallowed(e, "agent.room.keep_stopped")
            told = ""
        if told:
            calls.append(c)
            results.append({"role": "tool", "tool_call_id": c["id"], "content": told})
    return [{"role": "assistant", "content": "", "tool_calls": calls}, *results] if calls else []
