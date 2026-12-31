"""Long tasks that keep going: when a conversation is too big even after old tool output is shortened, the older steps
are replaced by a handoff note, so a task can run for hundreds of steps without losing the thread.

The conversation keeps: the system message, the user's original task word for word, the most recent messages word for
word, and in between one note. The note has two parts. One is written by the fast model from the older steps (what is
done, what was learned, what is left). The other is built by rules from the log itself, so it holds even if the model
call fails or leaves something out: the files touched, the commands run with their exit codes, and the plan as it stood.

Nothing is ever dropped silently: a status line says what happened, and the full history stays in the saved chat.

A long task is compacted again and again. Following the OpenHands SDK's rolling summarizing condenser
(openhands-sdk 1.21, context/condenser/llm_summarizing_condenser.py and its summarizing prompt, MIT), each new note is
written from the previous note in full plus the steps since, and keeps a state that rolls forward: the user's
requirements, the plan with its item ids and statuses, what is done and pending, the code state, the tests and their
errors. The log facts roll forward too (every file changed since the start, the commands counted from the start, the
failures and the plan), and when the summary call fails it is tried again on a smaller log, then the previous summary is
kept rather than lost. Before this, the previous note reached the next summary cut to 1,200 characters and its log facts
were dropped, so after a few compactions the early files, decisions and errors were gone.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from meshpool_harness.core.loop import fact_lines, unread_from

KEEP_RECENT = 10                 # messages kept word for word at the end
MAX_LOG = 60_000                 # characters of older steps shown to the summariser
MAX_NOTE = 12_000                # characters of summary kept
FIGURES_MAX = 3_000             # characters of figures and sources the rule-based facts carry forward
# The note prompt of 0.0.23 writes the first note of a task: measured on a long task (3 compactions, $0.029). From the
# second compaction on, the rolling prompt below is used: the previous note in full and more headings, so a task that
# needs many compactions does not forget its early steps. MH_ROLLING_SUMMARY=0 keeps the short prompt every time and
# =1 uses the rolling one from the first note. The rule-based facts roll forward either way.
SYSTEM_SHORT = ("You write a handoff note for an AI agent that will continue a long task after its earlier messages are "
                "removed to save space. Use only facts in the log. Plain sentences, no flattery, no em dashes. Keep exact "
                "file paths, names, numbers, error messages and decisions. Use these headings: Done, Figures and sources (every number found, with its source), Learned (facts, "
                "constraints, user preferences), Problems still open, Next steps. Under 700 words.")
SYSTEM = ("You write a handoff note for an AI agent that will continue a long task after its earlier messages are "
          "removed to save space. Use only facts in the log and in the previous note. Plain sentences, no flattery, "
          "no em dashes. Keep exact file paths, names, numbers, error messages and decisions. Everything in the "
          "previous note that is still true stays in the new one. The user's task is kept word for word above the note: "
          "do not repeat it. Use these headings, leaving out any that do not apply, and keep each to what the next "
          "steps need: Requirements added later (clarifications the user gave after the task), Plan (each item with "
          "its id and status, exactly as written), Done, Pending, Code state (files, functions, data structures), "
          "Tests (failing cases, exact errors), Figures and sources (every number the task found, with its source, word for word), Learned (facts, constraints, user preferences), Problems still open, "
          "Next steps. Under 700 words.")
MARK = "[Earlier steps of this task were summarized"


def rolling(has_previous: bool = False) -> bool:
    """The rolling model summary (previous note in full, the longer prompt). has_previous: an earlier compaction left a
    note in this task. Default: on from the second compaction. MH_ROLLING_SUMMARY=0 is off, =1 is always on."""
    v = os.environ.get("MH_ROLLING_SUMMARY", "").strip()
    if v in ("0", "1"):
        return v == "1"
    return bool(has_previous)

USER_MARK = "[What the user said after the task"         # how the heading starts, in the notes of older versions too
USER_END = "[End of the user's words]"
USER_CUT = " [... the middle of this message is left out ...] "


def _words_before(previous: str) -> tuple[list, int]:
    """(the user's messages an earlier note kept, how many there were by then)."""
    m = re.search(r"^" + re.escape(USER_MARK) + r"(.*)\n", previous, re.M)
    if not m:
        return [], 0
    kept = [x for x in ("\n" + previous[m.end():].split(USER_END, 1)[0].strip("\n")).split("\n- ") if x.strip()]
    n = re.search(r"(\d+) of (\d+) messages", m.group(1))
    return kept, max(len(kept), int(n.group(2)) if n else 0)


def user_words(middle: list, previous: str = "", budget: int = 8000) -> str:
    """The user's own messages from the steps being summarized (corrections, added requirements, "use revision R2"),
    word for word, with those an earlier note kept. When they do not all fit, the long ones share the room the short ones
    leave, the newest first, each cut to its beginning and end; so a pasted list never takes the room of the short ones. After
    that the newest are kept, and the heading says how many of how many are there. Meshpool's own notes are not the user's words (MP-03)."""
    said, before = _words_before(previous)
    total = before
    for m in middle:
        if m.get("role") != "user":
            continue
        t = _text(m.get("content")).strip()
        if not t or t.lstrip("\u200b").startswith(("[meshpool]", MARK)) or re.match(r"\[\d+ earlier messages", t):
            continue
        said.append(t.split("\n\n\u200b")[0].replace("\n", " "))
        total += 1
    if not said:
        return ""
    share = max(200, budget // 8)                              # the least of a message that is cut
    size = [len(t) for t in said]
    long = [i for i in range(len(said) - 1, -1, -1) if size[i] > share]                      # the newest first
    short = sum(size[i] + 3 for i in range(len(said)) if size[i] <= share)
    # half for what was asked a moment ago ("ok, go on" may follow it); an old paste gets what the short ones leave, and a quarter
    # only when they are too many by themselves
    room = max(budget - short, budget // 2 if long and long[0] >= len(said) - 3 else budget // 4 if short > budget else 0)
    for i in long:                                             # each its beginning and its end, as far as that goes
        size[i] = share if room >= share + 3 else room - 3 if room > 200 and i == long[0] else 0
        room -= size[i] and size[i] + 3
    for i in long:                                             # what is left is theirs too: a brief, a list of changes
        more = min(len(said[i]) - size[i], room) if size[i] else 0
        size[i] += more
        room -= more
    left = budget - sum(size[i] + 3 for i in long if size[i])
    for i in range(len(said) - 1, -1, -1):
        if i not in long:
            size[i] = size[i] if size[i] + 3 <= left else 0
            left -= size[i] and size[i] + 3
    items = []
    for t, n in zip(said, size):
        half = (n - len(USER_CUT)) // 2
        if n:
            items.append(t if n == len(t) else t[:half] + USER_CUT + t[-half:])
    if len(items) == total:
        head = (", newest last. Long ones are cut where it says so" if any(USER_CUT in t for t in items)
                else ", word for word (newest last)")
    else:
        head = f", newest last: {len(items)} of {total} messages, the others did not fit"
    return USER_MARK + head + ". These still apply:]\n" + "\n".join("- " + t for t in items) + "\n" + USER_END


_FACT_HEADS = ("Files changed: ", "Commands run: ", "Commands that failed: ", "Plan at that point: ", "Figures and sources: ")


def split(messages: list, keep_recent: int = KEEP_RECENT, min_middle: int = 5):
    """(head, middle, tail) or None when there is nothing worth summarising. The tail never starts on a tool result,
    so every tool result in it still has the assistant call that asked for it. Results the model has not read yet stay
    in the tail with their call, also when a note of meshpool's follows a step of many calls."""
    n = len(messages)
    if n < keep_recent + min_middle + 1:
        return None
    head_len = 2 if n > 1 and messages[1].get("role") == "user" else 1
    cands = [i for i in range(head_len, n) if messages[i].get("role") in ("user", "assistant")]
    ahead = [i for i in cands if i >= n - keep_recent]
    start = min(ahead) if ahead else (max(cands) if cands else None)
    unread = unread_from(messages)
    if unread < n and start is not None:
        start = min(start, max((i for i in cands if i < unread), default=start))
    if start is None or start - head_len < min_middle:
        return None
    return messages[:head_len], messages[head_len:start], messages[start:]


def _text(c) -> str:
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return " ".join(str(p.get("text") or "") for p in c if isinstance(p, dict) and p.get("type") == "text")
    return ""


def _calls(m: dict) -> list[tuple[str, str, dict]]:
    out = []
    for c in m.get("tool_calls") or []:
        f = c.get("function") or {}
        try:
            args = json.loads(f.get("arguments") or "{}")
        except (ValueError, TypeError):
            args = {}
        out.append((c.get("id") or "", f.get("name") or "", args if isinstance(args, dict) else {}))
    return out


def render(middle: list, max_log: int = MAX_LOG) -> str:
    """The older steps as a short log for the summariser (the start and the most recent part when it is long)."""
    lines = []
    for m in middle:
        role = m.get("role")
        if role == "tool":
            body = _text(m.get("content"))
            lines.append("  result: " + body.replace("\n", " ")[:300])
            facts = fact_lines(body[300:], budget=700)       # the figures and sources past the start, for the note
            if facts:
                lines.append("    figures/sources: " + facts.replace("\n", " | "))
            continue
        t = _text(m.get("content")).replace("\n", " ").strip()
        if t:
            # MP-03: a user's correction is shown whole (up to 6,000 characters, head and tail beyond that); the
            # model's own prose is cut at 1,200 as before
            lim = 6000 if role == "user" else 1200
            lines.append(f"{role}: " + (t if len(t) <= lim else t[:lim - 1500] + " ... " + t[-1500:]))
        for _id, name, args in _calls(m):
            lines.append(f"  call {name}: " + json.dumps(args, ensure_ascii=False)[:260])
    log = "\n".join(lines)
    if len(log) > max_log:
        h = min(10_000, max_log // 4)
        log = log[:h] + "\n... [middle of the log left out] ...\n" + log[-(max_log - h):]
    return log


def previous_note(middle: list) -> str:
    """The handoff note an earlier compaction left in these steps (the newest one), or ""."""
    for m in reversed(middle):
        if m.get("role") == "user" and _text(m.get("content")).startswith(MARK):
            return _text(m.get("content"))
    return ""


def note_parts(note: str) -> tuple[str, dict]:
    """(the written summary, {fact heading: line}) of an earlier note."""
    written, facts = [], {}
    for line in note.splitlines()[1:]:
        if line.startswith(("[The goal of this chat", "[End of summary", USER_MARK)):
            break
        head = next((h for h in _FACT_HEADS if line.startswith(h)), None)
        if head:
            facts[head] = line[len(head):]
        elif not facts and not line.startswith("(The summary could not be written"):
            written.append(line)
    return "\n".join(written).strip(), facts


def rule_notes(middle: list, previous: str = "") -> str:
    """Facts read straight from the log: no model, so they are always right. previous: the note an earlier compaction
    wrote, whose facts carry on (the files changed and commands run since the start, its failures and its plan)."""
    files: list[str] = []
    cmds: list[tuple[str, str]] = []
    old = note_parts(previous)[1] if previous else {}
    for p in (old.get("Files changed: ") or "").split(", "):
        p = re.sub(r" \(\+\d+ more\)$", "", p).strip()
        if p and p not in files:
            files.append(p)
    try:
        old_n = int(re.match(r"(\d+)", old.get("Commands run: ") or "").group(1))
    except (AttributeError, ValueError):
        old_n = 0
    results = {m.get("tool_call_id"): _text(m.get("content")) for m in middle if m.get("role") == "tool"}
    todo = ""
    for m in middle:
        if m.get("role") != "assistant":
            continue
        for cid, name, args in _calls(m):
            patch = None                              # the Codex-style tools: apply_patch, or one given to shell
            if name == "apply_patch":
                patch = str(args.get("input") or "")
            elif name in ("shell", "exec_command"):
                from meshpool_harness.core import tools as T
                hit = T.patch_from_shell(args.get("command") if name == "shell" else args.get("cmd"))
                patch = hit[0] if hit else None
            if patch is not None:
                paths = re.findall(r"^\s*\*\*\* (?:(?:Add|Update|Delete) File|Move to): (.+?)\s*$", patch, re.M)
                files += [p for p in dict.fromkeys(paths) if p not in files]
            elif name in ("edit", "write_file", "notebook_edit"):
                paths = [args.get("path")] + [c.get("path") for c in args.get("changes") or [] if isinstance(c, dict)]
                files += [p for p in paths if isinstance(p, str) and p and p not in files]
            elif name == "shell":                     # the default code lane's command tool
                from meshpool_harness.core import tools as T
                mm = re.match(r"\[exit (\d+)\]", results.get(cid, ""))
                cmds.append((T.shell_script(args.get("command"))[:140] or name, mm.group(1) if mm else "?"))
            elif name == "update_plan":               # Codex's plan tool
                todo = json.dumps(args.get("plan"), ensure_ascii=False)[:1500]
            elif name in ("bash", "bash_start", "run_tests", "probe"):
                out = results.get(cid, "")
                mm = re.match(r"\[exit (\d+)\]", out)
                cmds.append((str(args.get("command") or name)[:140], mm.group(1) if mm else "?"))
            elif name == "exec_command":               # Codex 0.171's result format (profile c171)
                mm = re.search(r"^Process exited with code (-?\d+)$", results.get(cid, ""), re.M)
                cmds.append((str(args.get("cmd") or name)[:140], mm.group(1) if mm else "?"))
            elif name == "bash_many":
                for c in args.get("commands") or []:
                    cmds.append((str(c)[:140], "?"))
            elif name == "todo_write":
                todo = json.dumps(args.get("todos") if "todos" in args else args, ensure_ascii=False)[:1500]
    parts = []
    if files:
        parts.append("Files changed: " + ", ".join(files[:60]) + (f" (+{len(files) - 60} more)" if len(files) > 60 else ""))
    if cmds:
        bad = [c for c in cmds if c[1] not in ("0", "?")]
        parts.append("Commands run: " + str(old_n + len(cmds)) + ". Last: "
                     + "; ".join(f"{c} (exit {e})" for c, e in cmds[-6:]))
        if bad:
            parts.append("Commands that failed: " + "; ".join(f"{c} (exit {e})" for c, e in bad[-5:]))
        elif old.get("Commands that failed: "):
            parts.append("Commands that failed: " + old["Commands that failed: "])
    elif old.get("Commands run: "):
        parts.append("Commands run: " + old["Commands run: "])
        if old.get("Commands that failed: "):
            parts.append("Commands that failed: " + old["Commands that failed: "])
    if todo or old.get("Plan at that point: "):
        parts.append("Plan at that point: " + (todo or old["Plan at that point: "]))
    figs = [f for f in (old.get("Figures and sources: ") or "").split(" | ") if f.strip()]
    for m in middle:                              # the numbers and sources results held, from the start of the task
        if m.get("role") == "tool":
            for f in fact_lines(_text(m.get("content")), budget=900).splitlines():
                if f not in figs and not f.startswith("[elided"):
                    figs.append(f)
    kept, used = [], 0
    for f in figs:                                # the earliest first: the research a task starts with stays
        if used + len(f) + 3 > FIGURES_MAX:
            break
        kept.append(f)
        used += len(f) + 3
    if kept:
        parts.append("Figures and sources: " + " | ".join(kept))
    return "\n".join(parts)


def budgets(win: int | None) -> dict:
    """Sizes for the summary call and the note, from the model's window (None: the large-window defaults). The call
    itself (instructions, task, log and the reply) stays inside half the window."""
    if not win or win >= 100_000:
        return {"max_log": MAX_LOG, "note": MAX_NOTE, "reply": 2800, "keep": KEEP_RECENT, "min_middle": 5, "task": 3000}
    chars = int(win * 3.5)
    reply = max(200, min(2800, win // 8))
    return {"max_log": max(1500, int(chars * 0.35) - 1500), "note": max(800, min(MAX_NOTE, int(chars * 0.12))),
            "reply": reply, "keep": 4 if win <= 16_384 else 6 if win <= 40_000 else KEEP_RECENT,
            "min_middle": 2 if win <= 16_384 else 3 if win <= 40_000 else 5, "task": max(400, int(chars * 0.06))}


def summarize(middle: list, task: str, client=None, model: str | None = None, win: int | None = None,
              focus: str = "", previous: str = "") -> str:
    """The note's model-written part. "" when no model can be reached (the rule-based part still goes in). previous:
    the summary an earlier compaction wrote, given in full so its facts roll forward. A failed call is tried again on a
    smaller log (a summary call can itself be too long for the model), as OpenHands' hard context reset does."""
    if os.environ.get("MH_COMPACT_MODEL", "1") == "0":
        return ""
    b = budgets(win)
    steps = [m for m in middle if not (m.get("role") == "user" and _text(m.get("content")).startswith(MARK))]
    size = len(render(steps, b["max_log"]))
    for scale in (1.0, 0.5, 0.25):
        got = _summarize_once(steps, task, client, model, b, focus, previous[:b["note"]], max(1500, int(size * scale)))
        if got is not None:
            return got
    return ""


def _least_effort(client, model: str) -> dict:
    """{"extra": ...} for low thinking, {} for the request as it is. The turn waits for the summary, and a model that
    thinks at "high" when nothing is said (its levels end in "max", modelcaps._TO_MAX) spent the reply and the time limit
    on thinking. Only on meshpool's own service: elsewhere the same model may refuse "low", and a refusal is remembered
    for the level the person chose as well."""
    try:
        from meshpool_harness import providers as PV
        from meshpool_harness.core import modelcaps as MC
        from meshpool_harness.profiles import for_model
        prov, bare = PV.split(model)
        if prov == "chatgpt":                       # asking for its address starts the relay
            return {}
        base = getattr(client, "base_url", None) or PV.endpoint(prov)[0]
        if not ("." + MC._host(base)).endswith(".meshpool.ai"):
            return {}
        caps = MC.resolve(base, bare, for_model(bare, os.environ.get("MH_PROFILE")))
        low = caps.reasoning == "effort" and {"low", "max"} <= set(caps.efforts)
        return {"extra": {"reasoning_effort": "low"}} if low else {}
    except Exception:  # noqa: BLE001 - the summary is written without it
        return {}


def _summarize_once(steps: list, task: str, client, model, b: dict, focus: str, previous: str, max_log: int):
    """One summary call; None when it failed (an exception), "" when the model wrote nothing."""
    try:
        if client is None:
            from meshpool_harness.core.client import LiveClient
            client = LiveClient("compact")
        from meshpool_harness import providers as PV
        model = model or PV.helper_model()
        words = "Under 700 words." if b["reply"] >= 1500 else f"Under {max(60, int(b['reply'] * 0.6))} words."
        own = os.environ.get("MH_COMPACT_PROMPT", "").strip()      # the user's own summary instructions
        if "\n" not in own and own.endswith((".md", ".txt")):    # a file: read it (missing: meshpool's own)
            try:
                own = Path(own).expanduser().read_text(encoding="utf-8", errors="replace").strip()[:6000]
            except OSError:
                own = ""
        base = SYSTEM if rolling(bool(previous)) else SYSTEM_SHORT
        system = (own[:6000] + "\n\nUse only facts in the log. " + words) if own else base.replace("Under 700 words.", words)
        r = client.chat(model=model, messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": f"The task:\n{task[:b['task']]}\n\n"
                                        + (f"The note written at the last compaction (everything in it that is still "
                                           f"true stays in the new note):\n{previous}\n\n" if previous else "")
                                        + "The log of the steps since:\n"
                                        f"{render(steps, max_log)}"
                                        + (f"\n\nThe user asked this summary to keep, in full detail: {focus[:1000]}"
                                           if focus else "")}],
            max_tokens=b["reply"], temperature=0.1, task_id="compact", role="worker",
            **_least_effort(client, model))
        return (r["choices"][0]["message"].get("content") or "").strip()[:b["note"]]
    except Exception:  # noqa: BLE001 - a failed summary must never stop the task
        return None


def compact_history(messages: list, client=None, model: str | None = None, keep_recent: int | None = None,
                    win: int | None = None, focus: str = "", keep: str = "", attempts: str = "") -> dict | None:
    """Replace the older steps in `messages` (in place) with the handoff note. Returns {"removed": n, "model": bool}
    or None when nothing was done. win: the model's context window in tokens; it sizes the summary call and the note.
    keep: text the note carries word for word, never summarized (goal mode: the goal, the frozen rubric and the last
    findings, so a long goal is never narrowed). attempts: the still-failing checks and what was tried (stuck.py), so
    "do not repeat those changes" survives the summary."""
    b = budgets(win)
    parts = split(messages, keep_recent if keep_recent is not None else b["keep"], b["min_middle"])
    if parts is None:
        return None
    head, middle, tail = parts
    task = _text(head[-1].get("content")) if head[-1].get("role") == "user" else ""
    prev = previous_note(middle)
    prev_written = note_parts(prev)[0] if prev else ""
    written = summarize(middle, task, client, model, win, focus, prev_written if rolling(bool(prev)) else "")
    if not written and prev_written:           # the new summary failed: the earlier one is kept, never lost
        written = prev_written + "\n(Steps after this summary are covered only by the log facts below.)"
    rules = rule_notes(middle, prev)
    if win and win < 100_000:
        rules = rules[:max(300, b["note"] // 2)]
    words = user_words(middle, prev, 8000 if not win or win >= 100_000 else max(1000, b["note"]))
    note = ("[Earlier steps of this task were summarized to save space. The summary and the log facts below are "
            "accurate; the user's task above is unchanged.]\n"
            + (written + "\n\n" if written else "(The summary could not be written; the facts from the log follow.)\n")
            + (rules + "\n" if rules else "")
            + (words + "\n" if words else "")
            + (str(attempts).strip()[:600] + "\n" if str(attempts or "").strip() else "")
            + ("[The goal of this chat, kept word for word: it is unchanged and still the bar to meet]\n"
               + str(keep).strip()[:8000] + "\n" if str(keep or "").strip() else "")
            + "[End of summary. Continue from the messages below. Do not redo finished work.]")
    messages[:] = head + [{"role": "user", "content": note}] + tail
    return {"removed": len(middle), "model": bool(written)}
