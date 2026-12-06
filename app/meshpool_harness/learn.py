"""The learning loop, for every harness: after each turn, Meshpool notices what the user taught it about how they
want work done ("never put a label over the title", "default to Segoe UI", "be concise") and keeps it in their
memory, so every agent and every engine follows it from the next turn on, in this chat and in new ones.

The idea follows Hermes Agent's loop (memory, a user model, nudges after a turn), done once at Meshpool's turn
runner (ui/agent_api.go) so Meshpool Code, Meshpool Work, Pi, Hermes and outside agents all learn the same way:

- after_turn(): a cheap gate (does the message state a standing preference or correct the work?), then one small
  model call that writes 0-3 lasting preferences as short lines; lines already in memory are skipped. Runs in the
  background after the reply, never blocks or fails a turn, and is off when the user turns memory off.
- pending(): what was learned since the chat last heard it, added to the chat's next message (an agent mid-chat
  follows a new preference at once, not only in new chats).
- preferences(): the user's standing preferences for an engine's own writer prompt (the deck engine reads them).
"""
from __future__ import annotations

import json
import os
import re
import threading

from meshpool_harness import assistant as A


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


# Only words that make a rule for later ("always", "from now on", "I prefer"), not the wishes of one request ("don't make it
# too formal", "make sure it has a date"): a plain email request must not end with "Noted for next time".
GATE = re.compile(r"(?i)\b(never|always|from now on|going forward|in future|by default|default to|hard no|"
                  r"i (?:prefer|always|never|hate|dislike)|stop (?:using|doing|putting|adding|writing|making)|"
                  r"i told you|i (?:already )?said|i asked you|"
                  # "I don't want any gray text ever" (release report, Nov 2026: "ever" is not "never")
                  r"(?:don'?t|do not|no|not)\b[^.!?\n]{0,60}\bever)\b")
SYSTEM = """You keep a user's standing preferences. Read the user's message (and the reply it answers, for context).
List only LASTING preferences about how this user wants work done that a future chat should follow: style, format,
tone, defaults, things to always or never do. Not tasks, not facts about this one piece of work, not the content of
a document, nothing about the system. Each is one short sentence about the user, starting with "Prefers", "Wants",
"Never wants" or "Always wants", under 25 words. At most 3; none is common. Return ONLY JSON {"preferences": [...]}"""
MAX_PENDING = 6
_LOCK = threading.Lock()
_PENDING: dict[str, list[str]] = {}
LAST_IDS: dict[str, list[str]] = {}          # fact ids of the last "Noted for next time", for its Undo


def _on() -> bool:
    return os.environ.get("MH_LEARN", "1") != "0" and A.settings()["memory_on"]


def worth_a_look(text: str) -> bool:
    """A message that states a standing preference or corrects the work (cheap, no model call)."""
    t = (text or "").split("​")[0]
    return 12 <= len(t) <= 6000 and bool(GATE.search(t))


def _key(line: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", line.lower()) if len(w) > 2} - {
        "prefers", "wants", "never", "always", "the", "and", "for", "with", "that", "this", "user"}


def _known(line: str, lines: list[str]) -> bool:
    k = _key(line)
    return any(len(k & _key(x)) >= 0.7 * max(1, min(len(k), len(_key(x)))) for x in lines if _key(x))


def extract(text: str, reply: str, client, model: str) -> list[str]:
    """0-3 lasting preferences in the user's message (never raises)."""
    try:
        r = client.chat(model=model, messages=[
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"USER MESSAGE:\n{text[:6000]}\n\nTHE REPLY IT ANSWERS (context only):\n"
                                        f"{(reply or '')[:2000]}"}],
            max_tokens=400, temperature=0.1, task_id="learn", role="worker",
            extra={"response_format": {"type": "json_object"}})
        txt = r["choices"][0]["message"].get("content") or ""
        got = json.loads(txt[txt.find("{"): txt.rfind("}") + 1]).get("preferences") or []
    except Exception:  # noqa: BLE001 - learning is best effort
        return []
    return [re.sub(r"\s+", " ", str(x)).strip() for x in got if isinstance(x, str) and 8 <= len(x.strip()) <= 240][:3]


def after_turn(chat_id: str, text: str, reply: str = "", client=None, model: str | None = None) -> list[str]:
    """Learn from one turn: the preferences saved to memory (and queued for the chat's next message)."""
    if not _on() or not worth_a_look(text):
        return []
    if client is None:
        from meshpool_harness.core.client import LiveClient
        client = LiveClient("learn")
    model = model or os.environ.get("MH_MODEL_FAST") or os.environ.get("MH_MODEL") or "deepseek-v4.1-flash"
    from meshpool_harness import memstore as MS
    have = [x for x in A.memory().splitlines() if x.strip()]
    added, ids = [], []
    for p in extract(text, reply, client, model):
        if _known(p, have + added):
            continue
        try:                                                 # learned: active at once, with the chat as its source
            f, made = MS.add(p, kind="learned", source={"type": "correction", "chat_id": chat_id,
                                                        "quote": text.split("\u200b")[0][:200]}, by="meshpool")
            if made:
                added.append(p)
                ids.append(f["id"])
        except ValueError:                                   # a task or anything memory refuses is not kept
            continue
    if added:
        with _LOCK:
            _PENDING[chat_id] = (_load(chat_id) + added)[-MAX_PENDING:]
            LAST_IDS[chat_id] = ids
            _persist(chat_id)
    return added


def after_turn_async(chat_id: str, text: str, reply: str = "", on_learned=None) -> threading.Thread:
    def run():
        got = after_turn(chat_id, text, reply)
        if got and on_learned:
            try:
                on_learned(got)
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "learn.after_turn_async.run")
    th = threading.Thread(target=run, daemon=True, name="meshpool-learn")
    th.start()
    return th


def _meta():
    from meshpool_harness.ui import agent_api as AG
    return AG


def _load(chat_id: str) -> list[str]:
    """What this chat has not heard yet: in memory, else from the chat's own meta (kept across a restart, M19-04)."""
    if chat_id not in _PENDING:
        try:
            got = _meta().read_meta(chat_id).get("learn_pending") or []
        except Exception:  # noqa: BLE001
            got = []
        _PENDING[chat_id] = [x for x in got if isinstance(x, str)]
    return list(_PENDING[chat_id])


def _persist(chat_id: str) -> None:
    try:
        _meta().write_meta(chat_id, learn_pending=list(_PENDING.get(chat_id, [])))
    except Exception as _e:  # noqa: BLE001 - a chat with no folder (tests, deleted) keeps it in memory only
        swallowed(_e, "learn._persist")


def _still_wanted(lines: list[str]) -> list[str]:
    """Only preferences that are still in memory: one the user deleted or archived is not injected (M19-02)."""
    live = {A._norm_fact(x) for x in A.memory().splitlines() if x.strip()}
    return [x for x in lines if A._norm_fact(x) in live]


def peek(chat_id: str) -> list[str]:
    """The preferences to tell this chat on its next message, without using them up (commit() does that once the turn
    really starts). Empty when memory is off, and anything the user removed from memory is dropped (M19-02)."""
    with _LOCK:
        got = _load(chat_id)
        if not got:
            return []
        if not A.settings()["memory_on"]:
            _PENDING[chat_id] = []
            _persist(chat_id)
            return []
        keep = _still_wanted(got)
        if keep != got:
            _PENDING[chat_id] = keep
            _persist(chat_id)
        return keep


def commit(chat_id: str, lines: list[str]) -> None:
    """These preferences were sent with a turn that started: do not send them again."""
    with _LOCK:
        left = [x for x in _load(chat_id) if x not in lines]
        _PENDING[chat_id] = left
        _persist(chat_id)


def note(lines: list[str]) -> str:
    return "Standing preferences the user just taught you (saved to memory; follow them from now on):\n" + \
        "\n".join(f"- {x}" for x in lines)


def pending(chat_id: str) -> str:
    """Preferences learned since this chat last heard them, as a note for its next message ("" when none). Uses
    them up; the app uses peek() and commit() so a turn that never starts keeps them."""
    lines = peek(chat_id)
    if not lines:
        return ""
    commit(chat_id, lines)
    return note(lines)


def preferences() -> str:
    """The user's standing preferences from memory, for an engine's writer prompt ("" when off or none)."""
    if os.environ.get("MH_LEARN", "1") == "0":
        return ""
    try:
        if not A.settings()["memory_on"]:
            return ""
        lines = [x.strip().lstrip("-• ").strip() for x in A.memory().splitlines() if x.strip()]
    except Exception:  # noqa: BLE001
        return ""
    prefs = [x for x in lines if re.match(r"(?i)(prefers|wants|never wants|always wants|likes|dislikes)\b", x)]
    if not prefs:
        return ""
    return "The user's standing preferences (learned from their feedback; they override the defaults above):\n" + \
        "\n".join(f"- {x}" for x in prefs[-30:])
