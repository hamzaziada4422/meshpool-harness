"""Every message the app itself puts into a turn, through one door.

note() is that door. The caller says what kind of message it is, and the kind decides what becomes of it:

  BLOCKED    a permission, a safety stop, or a call that was not run. The model gets it at once.
  CARRY_ON   a reply that was cut off or empty, a lost connection, work that was announced and did not start.
             The model gets it at once.
  FAULT      something code has proved: from the files, from the turn's own calls, from an exit code. It names the
             file, the place and what is there. The faults of a finished turn go back together, once (Faults below).
  OPINION    style, tone, "looks like", "may be", anything a list of words guessed. Never sent to the model, never
             shown to the person: it stands in the turn's log only.
  FACT       what a tool's own result leaves out and the model cannot see: there is a next page, a file was saved.

Nothing else decides whether a message goes. A new message needs a kind, and "it is probably wrong" is OPINION."""
from __future__ import annotations

BLOCKED, CARRY_ON, FAULT, OPINION, FACT = "blocked", "carry on", "fault", "opinion", "fact"
KINDS = (BLOCKED, CARRY_ON, FAULT, OPINION, FACT)
TAG = "[meshpool] "


def bare(text) -> str:
    """The words of a message without the tag in front."""
    t = str(text or "").lstrip("\u200b\n ")
    return t[len(TAG):] if t.startswith(TAG) else t


def note(agent, kind: str, name: str, text) -> str:
    """The message as the model gets it, or "" for an opinion. Every one is written to the turn's log with its kind."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind of message: {kind}")
    said = bare(text)
    if not said:
        return ""
    log = getattr(agent, "_trace_note", None)
    if log is not None:
        log("app_note", f"{kind} | {name} | {' '.join(said.split())[:400]}")
    return "" if kind == OPINION else TAG + said


def send(agent, kind: str, name: str, text) -> bool:
    """A message of its own, after what stands in the talk now. False when nothing was sent."""
    said = note(agent, kind, name, text)
    if said:
        agent.messages.append({"role": "user", "content": said})
    return bool(said)


def under(agent, kind: str, name: str, text) -> str:
    """The same words at the end of a tool's result: on a line of their own, or ""."""
    said = note(agent, kind, name, text)
    return "\n" + said if said else ""
