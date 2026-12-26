"""The person gets what they meant, whichever model runs (INTENT). What a strong model knows by itself, the app knows and
says to any model, once, in words it can act on:

- before the turn: which files this chat made and changed (`before`);
- before the reply: that a call was written down and not made, and that a file on the job sheet is as it was after a step that
  set out to change it (`after`). Without a job sheet nobody is sent back for what a message or a reply seems to mean.

Each note names the thing it means and leaves the model a way to say "that was right". None of them refuses a call."""
from __future__ import annotations

import functools
import json
import os
import re
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

SEP = "\u200b"                        # what follows it in a message is a note of the app

_SKIP = {".git", ".meshpool", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target"}


# ---------- what the chat did -----------------------------------------------------------------------------------------------
def _never_raises(default):
    """These notes help a turn; an error in one of them must not end it."""
    def deco(fn):
        @functools.wraps(fn)
        def run(*a, **k):
            try:
                return fn(*a, **k)
            except Exception as e:  # noqa: BLE001
                swallowed(e, "agent.intent." + fn.__name__)
                return default
        return run
    return deco


def _own(p: str) -> bool:
    return not any(x in _SKIP or x.startswith(".") for x in str(p).replace("\\", "/").split("/"))


def turns(agent) -> list:
    """The chat's turns with the files each changed ({"changed": [{"path", "status"}], "done", "title"}), oldest first."""
    cp = getattr(agent, "checkpoint", None)
    try:
        return [dict(t, changed=[c for c in t.get("changed") or [] if _own(c["path"])]) for t in cp.turns()] if cp else []
    except Exception:  # noqa: BLE001 - no history: the checks that need one stay quiet
        return []


def here(root, cap: int = 400) -> list:
    """The files in the folder, two folders deep."""
    out, base = [], str(root)
    try:
        for d, dirs, files in os.walk(base):
            rel = os.path.relpath(d, base).replace("\\", "/")
            deep = 0 if rel == "." else rel.count("/") + 1
            dirs[:] = sorted(x for x in dirs if x not in _SKIP and not x.startswith(".") and deep < 2)
            out += [f if rel == "." else f"{rel}/{f}" for f in sorted(files) if not f.startswith((".", "~$"))]
            if len(out) >= cap:
                break
    except OSError:
        return []
    return out[:cap]


def _ext(p: str) -> str:
    return os.path.splitext(str(p))[1].lower()


def _same_kind(root, like: list, but: set) -> list:
    kinds = {os.path.splitext(p)[1].lower() for p in like} - {""}
    return [f for f in here(root) if os.path.splitext(f)[1].lower() in kinds and f not in but]


def _list(files, n: int = 8) -> str:
    files = list(files)
    return ", ".join(files[:n]) + (f" and {len(files) - n} more" if len(files) > n else "")


# ---------- before the turn ---------------------------------------------------------------------------------------------------
def wrote(agent, g: dict) -> bool:
    """A file of the project is another one than before this turn."""
    return bool(agent._turn_did(g))


def files_note(agent) -> str:
    """The files this chat made and changed, for "make it shorter", "the other one", "send me everything": the messages
    that made them may be long gone from the model's view."""
    done = [t for t in turns(agent) if t.get("done") and t["changed"]]
    if not done:
        return ""
    root = Path(agent.root)
    files: list = []
    for t in reversed(done):
        files += [c["path"] for c in t["changed"] if c["path"] not in files and (root / c["path"]).exists()]
    last = done[-1]
    now = [c["path"] + (" (deleted)" if c["status"] == "deleted" else "") for c in last["changed"]]
    out = f"[meshpool] The last change in this chat was to {_list(now, 4)}"
    title = " ".join(str(last.get("title") or "").split())[:80]
    out += f", for \"{title}\"." if title else "."
    if files:
        out += f" Files this chat made or changed, newest first: {_list(files, 20)}."
    other = _same_kind(root, [c["path"] for c in last["changed"]], set(files))
    if other:
        out += f" Other files here of the same kind: {_list(other)}."
    return out + " When the user says \"it\", \"that\" or \"the other one\", it is most likely one of these."


@_never_raises([])
def chat_files_in(agent, reply: str) -> list:
    """The files this chat made or changed that a reply names, still there: they get their card again."""
    said, out = str(reply or "").lower(), []
    for t in turns(agent):
        for c in t["changed"]:
            name = c["path"].rsplit("/", 1)[-1].lower()
            if c["path"] not in out and re.search(r"(?<![\w.-])" + re.escape(name) + r"(?![\w-])", said) \
                    and (Path(agent.root) / c["path"]).is_file():
                out.append(c["path"])
    return out


@_never_raises("")
def before(agent) -> str:
    """The hidden notes for this message ("" when there is nothing to say)."""
    if getattr(agent, "_delegate_depth", 0) or getattr(agent, "_is_grader", False):
        return ""
    note = files_note(agent)
    if note and not any(note in str(m.get("content") or "") for m in agent.messages if m.get("role") == "user"):
        return "\n\n" + SEP + note
    return ""


# ---------- a call written as text: made, or only shown? ---------------------------------------------------------------------
_AS_CALL = re.compile(r"[\"']\w+\\?[\"']\s*:\s*\\?[\"']?$|\w\(\s*\w*\s*=?\s*[\"']$|<\w+>\s*$")      # `"command": "`, `shell(cmd="`, `<command>`


def _stands_in(agent, calls, asked: str, anywhere: bool) -> bool:
    """A command of the call stands as a call in something the chat read (a page, a file, the person's own message): then the reply can as well
    repeat it, and what a page says is never run. anywhere: as a command is enough, because nobody knows yet that work is wanted."""
    read = " ".join((asked + "\n" + "\n".join(str(m.get("content") or "") for m in agent.messages if m.get("role") == "tool" or m.get("role") == "user")).split())
    for _, a in calls:
        for v in (a.values() if isinstance(a, dict) else ()):
            c = " ".join(v.split()) if isinstance(v, str) else ""
            for form in {c, json.dumps(c, ensure_ascii=False)[1:-1]} if len(c) >= 6 and " " in c else ():
                at = read.find(form)
                while at >= 0:
                    if anywhere or _AS_CALL.search(read[max(0, at - 40):at]):
                        return True
                    at = read.find(form, at + len(form))
    return False


def leads_to_a_call(before: str) -> bool:
    """The words right before a call say that it is being made: "I'll make it now:", "Let me look at the file."."""
    from meshpool_harness.agent.core import _announces_action
    t = " ".join(re.sub(r"[*_`#>]", "", str(before or "")).split()).rstrip(" :.\u2026")
    last = re.split(r"(?<=[.!?\u061f:])\s+", t)[-1]
    return bool(last) and _announces_action(last)


def call_meant(agent, before: str, after: str, calls: list, form: str) -> bool:
    """A call that a reply holds as text is made when the reply is nothing else, or ends with it right after saying that it does it. Any other
    can as well be an example, and so can one that stands in something the chat read: what is shown never runs, and the model is told
    so (`_call_shown`). A command that the chat only read about ("to clean up, run ...") runs at once when the reader of the job sheet found work,
    and else when the model sends it again after it was told."""
    asked = str(getattr(agent, "_asked_text", "") or "").split(SEP)[0]
    return not after and (not before or leads_to_a_call(before)) and not _stands_in(agent, calls, asked, not (sheet_of(agent) or _told(agent)))


SHOWN = "[meshpool] Your reply holds a tool call written as text, and it was not run: "


def _told(agent) -> bool:
    """The model was told that its call did not run, and nobody has written since."""
    last = next((m for m in reversed(agent.messages) if m.get("role") == "user"), {})
    return str(last.get("content") or "").startswith(SHOWN) and not only_words(agent)


def _call_shown(agent, g: dict, asked: str, final: str) -> str:
    """The reply holds a call as text that was not run: the model hears of it, whatever the request sounds like, unless the reader of the job
    sheet found that only words are wanted."""
    from meshpool_harness.core import textcalls as TC
    if g.get("shown_n") or only_words(agent) or not TC.recover({"content": final}, [t["function"]["name"] for t in agent.tool_schemas()], lambda *a: True):
        return ""
    g["shown_n"] = 1
    return (SHOWN + "it can as well be an example or something you read. If the user's request needs it, call the tool now. If you only quoted it, give your answer "
            "again and say in words what the call is.")


def their_words(asked: str, final: str) -> bool:
    """What the reply says will be done ("we will start", "I'll send it") stands in the request itself: it is the text that was asked for."""
    a, b = (re.findall(r"\w+", str(t or "").lower().replace("\u2019", "'").replace("'ll", " will")) for t in (asked, final))
    said = {tuple(b[i - 1:i + 2]) for i, w in enumerate(b) if w == "will" and 0 < i < len(b) - 1}
    return any(tuple(a[i:i + 3]) in said for i in range(len(a) - 2))


# ---------- what was asked for: the job sheet ----------------------------------------------------------------------------------------
def whole_ask(agent, g: dict) -> str:
    """The person's words for this turn; with the message before them when they answer a question of the chat ("To what value?", "9%")."""
    own = lambda m: str(m.get("content") if isinstance(m.get("content"), str) else "").split(SEP)[0].strip()      # noqa: E731
    asked, at = str(getattr(agent, "_asked_text", "") or "").split(SEP)[0].strip(), g.get("msg0", len(agent.messages))
    said = [m for m in agent.messages[:at] if m.get("role") in ("user", "assistant") and own(m) and not own(m).startswith("[meshpool]")]
    while said and said[-1]["role"] == "user" and own(said[-1])[:80] == asked[:80]:
        said.pop()
    if len(said) > 1 and own(said[-1]).split("\n\n")[0].rstrip(" *_)\"'").endswith(("?", "\u061f")):
        asked = next((own(m) for m in reversed(said) if m["role"] == "user"), "") + "\n" + asked
    return asked[:6000]


@_never_raises(None)
def sheet_of(agent):
    """The chat's job sheet, when a model has read this very message into it; None without one: then nothing is judged."""
    from engines.review import job
    sheet = job.load(getattr(agent, "dir", None))
    return sheet if job.judges(sheet) else None


@_never_raises(False)
def only_words(agent) -> bool:
    """A model has read this very message and found no work in it. False without a reading: nobody knows, and nobody guesses."""
    from engines.review import job
    sheet = job.load(getattr(agent, "dir", None))
    return bool(sheet and sheet["from"] == "model" and sheet["read"] and not sheet["now"] and len(sheet["said"]) == 1)


def as_they_were(sheet: dict, root) -> list:
    """The lines about a file that was there already and has not been written since the message came. Such a line may also want it checked or kept,
    so it says nothing about the work by itself. What is closed with a reason is done."""
    from engines.review import job
    job.look(sheet, root)
    return [f for f in sheet["files"] if f.get("there") and f.get("path") and f["state"] != "dropped" and not f.get("optional") and not f.get("closed")
            and (Path(root) / f["path"]).stat().st_mtime < job._began(sheet)]


@_never_raises(False)
def all_done(agent) -> bool:
    """The job sheet has no open line. False without a sheet: nobody knows."""
    from engines.review import job
    sheet = sheet_of(agent)
    return sheet is not None and not as_they_were(sheet, agent.root) \
        and all(m["rule"] in ("asked:closed", "asked:unclear") for m in job.missing(sheet, agent.root))


_EDITS = {"write_file", "edit", "notebook_edit", "apply_patch", "edit_office_file", "revise_slides", "add_slides"}


@_never_raises(())
def tried(agent, g: dict, did=None) -> list:
    """The files of the folder that an edit of this turn set out to write and that hold what they held before: the names of the ones that were there.
    A command that failed is no such edit: it can as well have looked for something and not found it."""
    from meshpool_harness.agent import handmade as HM
    root, out = Path(agent.root).resolve(), []
    did = {(root / p).resolve() for p in (agent._turn_did(g) if did is None else did)}
    for m in agent.messages[g.get("msg0", 0):]:
        for c in m.get("tool_calls") or []:
            if str(c["function"].get("name")).split("__")[-1] in _EDITS:
                out += [p.name for p in HM.named(root, str(c["function"].get("arguments") or "")) if p not in did and p.name not in out]
    return out


@_never_raises(())
def not_listed(agent, sheet, did, asked: str) -> set:
    """The files that were there, were changed, and are on no line of the sheet and not named by the person."""
    if not sheet or not any(f.get("path") for f in sheet.get("files") or []):
        return set()
    mine = {os.path.normpath(f["path"]) for f in sheet["files"] if f.get("path")}
    return {p for p, (was, _) in did.items() if was is not None and os.path.normpath(p) not in mine and os.path.basename(p).casefold() not in asked.casefold()}


def nothing_left(agent, final: str) -> bool:
    """A reply that says what will be done is no unkept promise: the future is the person's own ("we will start"), the reply ends with the
    block it speaks of, or the job sheet has no open line."""
    return their_words(str(getattr(agent, "_asked_text", "") or "").split(SEP)[0], final) or final.rstrip().endswith("```") or all_done(agent)


def _still_the_same(agent, g: dict) -> str:
    """An edit of a file that the sheet wants changed failed, and the file is as it was: asked once, and either answer will do. A line that does not say
    whether the file is to be changed sends nobody back."""
    sheet = None if g.get("open_n") else sheet_of(agent)
    names = tried(agent, g) if sheet else []
    left = [f for f in as_they_were(sheet, agent.root) if f.get("change") and os.path.basename(f["path"]) in names] if names else []
    if not left:
        return ""
    from engines.review import job
    g["open_n"] = 1
    return (f"[meshpool] {_list(f['path'] + ' (' + f['id'] + ')' for f in left)} is as it was before this turn. If nothing had to change, say so and why, and close "
            f"the line with {job.TOOL}: its id, and why_not. If something had to, do it.")


@_never_raises(("", ""))
def after(agent, g: dict, final: str) -> tuple:
    """(name of the check, the note) for a reply that would end the turn, or ("", ""): a call that was only written down, and an open line of the
    job sheet. Files that are missing, limits and decisions are the finish check's (office_finish.py)."""
    if not agent._turn_ask_is_own(g):
        return "", ""
    note = _call_shown(agent, g, str(getattr(agent, "_asked_text", "") or "").split(SEP)[0].strip(), final)
    if note:
        return "call", note
    note = _still_the_same(agent, g)
    return ("open", note) if note else ("", "")
