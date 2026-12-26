"""Self-learning from whole turns, for every harness: the part of Hermes Agent's learning loop that learn.py did not have.

learn.py reacts to a message that states a standing preference. Hermes (agent/background_review.py) also looks back at
what the agent *did*: once in a chat, after a turn that was long or after a few turns, a background reviewer reads the conversation and
decides whether to (a) save a lasting fact about the user or their environment and (b) create or fix a *skill*, the
procedure for a class of task written the way this user wants it. Hermes runs it as a forked agent with a tool
whitelist; Meshpool runs it as one small helper-model call that returns JSON, and applies it with the same guards:

- grounded only: a fact or rule must come from something the user said or a tool result, never a guess about the user;
- class-level skills only (no dates, ticket numbers or one-off task names), one rule once, a pitfall is a rule plus why;
- never saves environment failures ("command not found"), negative claims about tools, or unresolved dead ends;
- only skills the loop itself wrote (``learned: true`` in the front matter) are ever edited; a user's own skill is left
  alone and the suggestion is shown instead; a risky body (skills.risks) or a bad front matter is refused;
- every change is logged (skills/.learned.jsonl, with the text before) so it can be undone, and shown in the chat;
- the curator (Hermes Agent's agent/curator.py, its deterministic part): a learned skill nobody has used for
  ARCHIVE_AFTER_DAYS is moved to skills/.archive, never deleted, and comes back with undo; when MAX_LEARNED_SKILLS are
  kept, the one used longest ago is archived to make room, so learning never stops at the limit.

Runs in the background after the reply, never blocks or fails a turn, and is off with MH_SELF_LEARN=0 or memory off.
Other engines call review() directly with their own digest (engines/review/memory uses the same stores).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time

from meshpool_harness import assistant as A


def swallowed(exc, where):
    try:
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:
        return
    _note(exc, where)


MIN_TOOL_CALLS = 6          # a turn this busy is reviewed whatever was said (Hermes: skill nudge after N tool iterations)
EVERY_N_TURNS = 8           # and so is a chat that has come to N turns (Hermes: memory nudge interval)
MAX_LEARNED_SKILLS = 30
MAX_BODY = 6000
MAX_FACTS = 3
MAX_SKILL_ACTIONS = 2

ARCHIVE_AFTER_DAYS = 30     # Hermes: archive_after_days (its curator's default)
CURATE_EVERY_S = 86400.0    # the inactivity check runs at most once a day

_LOCK = threading.Lock()
_STATE: dict[str, dict] = {}


# 0 turns off the review of whole turns that saves facts and skills (MH_SELF_LEARN); memory off also stops it
def _on() -> bool:
    return os.environ.get("MH_SELF_LEARN", "1") != "0" and os.environ.get("MH_LEARN", "1") != "0" \
        and A.settings()["memory_on"]


# ---------- when to look -------------------------------------------------------------------------------------------
def _tool_calls(messages: list) -> int:
    """Tool calls made in the last turn (messages after the last user message)."""
    n = 0
    for m in reversed(messages or []):
        if not isinstance(m, dict):
            continue
        if m.get("role") == "user" and not _is_tool_result(m):
            break
        n += len(m.get("tool_calls") or [])
        c = m.get("content")
        if isinstance(c, list):
            n += sum(1 for x in c if isinstance(x, dict) and x.get("type") == "tool_use")
    return n


def _is_tool_result(m: dict) -> bool:
    c = m.get("content")
    return isinstance(c, list) and any(isinstance(x, dict) and x.get("type") == "tool_result" for x in c)


def should_review(chat_id: str, messages: list, user_text: str = "") -> bool:
    """Cheap gate, no model call: a standing-preference message, a busy turn, or the EVERY_N_TURNS-th turn, and then never again in this
    chat (its meta.json keeps that): nobody asked for this call."""
    from meshpool_harness import learn as L
    from meshpool_harness.ui import agent_api as AG
    with _LOCK:
        st = _STATE.setdefault(chat_id, {"turns": 0, "done": bool(AG.read_meta(chat_id).get("looked_back"))})
        st["turns"] += 1
        if st["done"] or not (L.worth_a_look(user_text) or _tool_calls(messages) >= MIN_TOOL_CALLS or st["turns"] >= EVERY_N_TURNS):
            return False
        st["done"] = True
        AG.write_meta(chat_id, looked_back=True)
        return True


# ---------- what the reviewer reads --------------------------------------------------------------------------------
def _text(m: dict) -> str:
    c = m.get("content")
    if isinstance(c, list):
        c = " ".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
    return c.strip() if isinstance(c, str) else ""


def digest(messages: list, max_chars: int = 9000) -> str:
    """The conversation as short lines the reviewer can quote: user words in full, replies and tool calls clipped."""
    out: list[str] = []
    for m in messages or []:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        if role == "user" and not _is_tool_result(m):
            t = _text(m).split("​")[0]
            if t:
                out.append("USER: " + t[:1500])
        elif role == "assistant":
            t = _text(m)
            if t:
                out.append("ASSISTANT: " + t[:500])
            for tc in m.get("tool_calls") or []:
                fn = (tc.get("function") or {}) if isinstance(tc, dict) else {}
                out.append(f"  tool: {fn.get('name', '?')}({str(fn.get('arguments', ''))[:120]})")
        elif role == "tool":
            t = _text(m)
            if re.search(r"(?i)error|failed|not found|traceback", t[:300]):
                out.append("  tool result (problem): " + t[:200])
    text = "\n".join(out)
    return text if len(text) <= max_chars else "...\n" + text[-max_chars:]


# ---------- the reviewer -------------------------------------------------------------------------------------------
SYSTEM = """You review one conversation between a user and an AI agent, to improve the agent for next time.
Return ONLY JSON: {"facts": [...], "skills": [...]}, or {"facts": [], "skills": []} when nothing is worth keeping.

FACTS (at most 3): lasting facts about the user or their work set-up that a future chat should know. Each is
{"text": one short sentence under 25 words, "store": "user" | "environment"}. "user" = who they are and how they want
work done (persona, style, standing likes and dislikes). "environment" = conventions, paths, tool quirks of THEIR set-up.
One fact goes to one store. Save only what is GROUNDED in a USER line or a tool result you can point to. Never guess
traits, skill level, mood or role from topic or tone, and never turn a one-off request into a standing preference unless
the user marked it general ("always", "from now on", "I hate X", "stop doing Y").

SKILLS (at most 2): a skill is the procedure for a CLASS of task, to THIS user's specification: steps in order, the
tools and commands that work, the user's preferences for how the result looks, and pitfalls that cost time. Each is
{"action": "create" | "update", "name": class-level kebab-case name, "description": one line saying when to use it,
"body": the full instructions in markdown, "why": one line}.
- Create or update only when one of these happened: the user corrected style, format, tone or workflow; a non-trivial
  technique or workaround emerged that worked; a skill that was in play was wrong or missing a step.
- Prefer "update" of an existing learned skill (given below) over a new one. An update body replaces the old body whole,
  so keep what was right. Fix a wrong sentence in place; do not append "UPDATE: actually...".
- A pitfall is a general rule plus one clause of why, imperative. No dates, ticket or PR numbers, quoted user text, or
  story of what happened. The same lesson twice is one rule. Do not repeat what the app already teaches.
- The name must fit the class of work ("build-dcf-workbook", "write-client-emails"), never today's task or an error.
- Do NOT save: how meshpool's own tools are called (it knows), environment failures (missing program, unconfigured key), claims that a tool or feature "does not work",
  errors that resolved on retry, one-off task narratives, or attempts that never found a working method.
When in doubt, save nothing: a wrong fact or rule misleads every later chat."""

# How meshpool's own tools want to be called is nothing about the user: a committee deck ended with "Noted for next time:
# The meshpool shell tool requires arguments as JSON with command as an array" (0.0.52)
_OWN_WORKINGS = re.compile(r"(?i)\bmeshpool(?:'s)?\b.{0,60}\b(?:tool|argument|parameter|command|json|call|engine|api)s?\b|"
                           r"\b(?:make_deck|make_workbook|make_document|office_job\w*|ask_user|write_file|tool calls?|"
                           r"(?:shell|bash) tool)\b")

_BAD_NAME = re.compile(r"(\d{4}|\bpr\b|\bissue\b|\bfix\b|\bdebug\b|\btoday\b|\btmp\b|\btest\b|error|bug)", re.I)


def _learned_skills() -> list[dict]:
    from meshpool_harness import skills as SK
    out = []
    for s in SK.load_all():
        try:
            raw = open(s["path"], encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        meta, body = SK.parse(raw)
        if str(meta.get("learned", "")).lower() == "true":
            out.append({"id": s["id"], "description": s["description"], "body": body.strip(), "raw": raw})
    return out


def _ledger() -> "os.PathLike":
    from meshpool_harness import skills as SK
    return SK.folder() / ".learned.jsonl"


def _log(row: dict) -> None:
    try:
        p = _ledger()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.time(), **row}, ensure_ascii=False) + "\n")
    except OSError as e:
        swallowed(e, "skill_learn._log")


def _ask(digest_text: str, client, model: str, known: list[dict], hint: str = "") -> dict:
    parts = ["CONVERSATION:\n" + digest_text]
    if known:
        parts.append("LEARNED SKILLS ALREADY SAVED (update one of these instead of creating a near copy):\n" + "\n".join(
            f"- {k['id']}: {k['description']}" for k in known[:MAX_LEARNED_SKILLS]))
        parts.append("THEIR BODIES (for an update, return the whole new body):\n" + "\n\n".join(
            f"## {k['id']}\n{k['body'][:1800]}" for k in known[:6]))
    if hint:
        parts.append(hint)
    try:
        r = client.chat(model=model, messages=[{"role": "system", "content": SYSTEM},
                                               {"role": "user", "content": "\n\n".join(parts)}],
                        max_tokens=2500, temperature=0.1, task_id="self_learn", role="worker",
                        extra={"response_format": {"type": "json_object"}})
        txt = r["choices"][0]["message"].get("content") or ""
        d = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
        return d if isinstance(d, dict) else {}
    except Exception as e:  # noqa: BLE001 - learning is best effort
        swallowed(e, "skill_learn._ask")
        return {}


# ---------- applying what it said ----------------------------------------------------------------------------------
def _apply_fact(f: dict, chat_id: str, user_words: str) -> str | None:
    from meshpool_harness import learn as L
    from meshpool_harness import memstore as MS
    text = re.sub(r"\s+", " ", str(f.get("text", ""))).strip()
    if not 8 <= len(text) <= 240 or _OWN_WORKINGS.search(text):
        return None
    have = [x for x in A.memory().splitlines() if x.strip()]
    if L._known(text, have):
        return None
    try:
        row, made = MS.add(text, kind="learned", source={"type": "review", "chat_id": chat_id,
                                                         "quote": user_words[:200], "store": f.get("store", "user")},
                           by="meshpool")
    except ValueError:
        return None
    return text if made else None


def _apply_skill(s: dict, chat_id: str) -> str | None:
    from meshpool_harness import skills as SK
    action = str(s.get("action", "")).lower()
    name = str(s.get("name", "")).strip()
    desc = re.sub(r"\s+", " ", str(s.get("description", ""))).strip()
    body = str(s.get("body", "")).strip()
    if action not in ("create", "update") or not name or not desc or len(body) < 40 or len(body) > MAX_BODY:
        return None
    sid = SK.slug(name)
    if _BAD_NAME.search(sid.replace("-", " ")) or "meshpool" in sid or sid.startswith("skill-") or len(sid) < 4:
        return None
    ok, _ = SK.front_ok(SK.front_matter(name=sid, description=desc))
    if not ok:
        return None
    learned = {k["id"]: k for k in _learned_skills()}
    existing = SK.get(sid)
    if existing and sid not in learned:
        return None                                         # the user's own skill: never edited by the loop
    if action == "create" and existing:
        action = "update"
    if action == "update" and not existing:
        action = "create"
    if action == "create" and len(learned) >= MAX_LEARNED_SKILLS:
        seen = _last_active()
        idle = sorted(learned, key=lambda k: seen.get(k, 0.0))
        if not idle or not archive(idle[0], "room for a new skill"):
            return None
    text = SK.front_matter(name=sid, description=desc, learned="true") + f"\n{body}\n"
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as td:               # a body that reads risky (curl | sh, secrets) is refused
        p = Path(td) / "SKILL.md"
        p.write_text(text, encoding="utf-8")
        if SK.risks(p):
            return None
    before = learned[sid]["raw"] if sid in learned else None
    if before is not None and SK.parse(before)[1].strip() == body:
        return None
    if action == "create":
        SK.create(sid, desc, body)
        SK.update(sid, text)                                # front matter with learned: true
    else:
        SK.update(sid, text)
    _log({"action": action, "skill": sid, "chat": chat_id, "why": str(s.get("why", ""))[:200], "before": before})
    return f"{'Learned a skill' if action == 'create' else 'Improved a skill'}: {sid}"


def review(chat_id: str, messages: list, client=None, model: str | None = None, hint: str = "") -> list[str]:
    """Review a turn's conversation; save facts and skills. Returns short lines for the chat ("Learned a skill: x").
    Never raises."""
    try:
        if not _on():
            return []
        curate()
        dg = digest(messages)
        if "USER:" not in dg:
            return []
        if client is None:
            from meshpool_harness.core.client import LiveClient
            client = LiveClient("self_learn")
        from meshpool_harness import providers as PV
        from meshpool_harness.core.models import smallest_model
        model = model or smallest_model(PV.helper_model(chat_id))
        out = _ask(dg, client, model, _learned_skills(), hint)
        user_words = next((l[6:] for l in dg.splitlines() if l.startswith("USER: ")), "")
        lines: list[str] = []
        facts = [f for f in (out.get("facts") or []) if isinstance(f, dict)][:MAX_FACTS]
        saved = [t for t in (_apply_fact(f, chat_id, user_words) for f in facts) if t]
        if saved:
            lines.append("Noted for next time: " + "; ".join(saved))
        for s in [x for x in (out.get("skills") or []) if isinstance(x, dict)][:MAX_SKILL_ACTIONS]:
            got = _apply_skill(s, chat_id)
            if got:
                lines.append(got)
        return lines
    except Exception as e:  # noqa: BLE001
        swallowed(e, "skill_learn.review")
        return []


def review_async(chat_id: str, messages: list, user_text: str = "", on_learned=None) -> threading.Thread | None:
    """After the reply has ended: when the gate says so, review in the background. None when nothing was started."""
    if not _on() or not should_review(chat_id, messages, user_text):
        return None
    snap = list(messages or [])

    def run():
        got = review(chat_id, snap)
        if got and on_learned:
            try:
                on_learned(got)
            except Exception as e:  # noqa: BLE001
                swallowed(e, "skill_learn.review_async.run")
    th = threading.Thread(target=run, daemon=True, name="meshpool-self-learn")
    th.start()
    return th


# ---------- the curator: learned skills nobody uses are archived -----------------------------------------------------
def _archive_dir():
    from meshpool_harness import skills as SK
    return SK.folder() / ".archive"


def _last_active(only: str | None = None) -> dict:
    """{skill id: the last time it was used, or written or changed by the loop}."""
    from meshpool_harness import skills as SK
    out: dict[str, float] = {}
    for r in learned_log(2000):
        if r.get("skill") and r.get("action") in ("create", "update", "undo") and (only is None or r["skill"] == only):
            out[r["skill"]] = max(out.get(r["skill"], 0.0), float(r.get("at") or 0))
    for sid, u in SK.usage().items():
        if isinstance(u, dict) and (only is None or sid == only):
            out[sid] = max(out.get(sid, 0.0), float(u.get("at") or 0))
    return out


def archive(sid: str, why: str) -> bool:
    """Move a learned skill to skills/.archive/<id>-<time> (undo brings it back). Never a user's own skill."""
    import shutil
    from meshpool_harness import skills as SK
    if sid not in {k["id"] for k in _learned_skills()}:
        return False
    src = SK.folder() / SK.slug(sid)
    name = f"{src.name}-{int(time.time())}"
    try:
        _archive_dir().mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(_archive_dir() / name))
    except OSError as e:
        swallowed(e, "skill_learn.archive")
        return False
    _log({"action": "archive", "skill": sid, "why": why[:200], "archived": name, "before": None})
    return True


def restore(sid: str, name: str = "") -> None:
    """Bring an archived learned skill back (the newest archive of it when name is not given)."""
    import shutil
    from meshpool_harness import skills as SK
    arch = _archive_dir()
    cands = sorted((d for d in arch.iterdir() if d.is_dir() and (d.name == name or (not name and d.name.rsplit("-", 1)[0]
                                                                                    == SK.slug(sid))))
                   if arch.is_dir() else [], key=lambda d: d.name)
    if not cands:
        raise ValueError("That skill is no longer in the archive.")
    dst = SK.folder() / SK.slug(sid)
    if dst.exists():
        raise ValueError(f"A skill named {SK.slug(sid)} exists again; rename it first.")
    shutil.move(str(cands[-1]), str(dst))


def curate(now: float | None = None) -> list[str]:
    """Archive every learned skill unused for ARCHIVE_AFTER_DAYS (MH_SKILL_ARCHIVE_DAYS; 0 turns this off). Runs at
    most once every CURATE_EVERY_S. Returns the ids archived. Never raises."""
    try:
        days = float(os.environ.get("MH_SKILL_ARCHIVE_DAYS", ARCHIVE_AFTER_DAYS))   # learned skill unused: archived
    except ValueError:
        days = float(ARCHIVE_AFTER_DAYS)
    if days <= 0:
        return []
    now = time.time() if now is None else now
    try:
        from meshpool_harness import skills as SK
        mark = SK.folder() / ".curated"
        try:
            if now - mark.stat().st_mtime < CURATE_EVERY_S:
                return []
        except OSError:
            pass
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.touch()
        os.utime(mark, (now, now))
        seen = _last_active()
        gone = []
        for k in _learned_skills():
            last = seen.get(k["id"], 0.0)
            if last and now - last > days * 86400 and archive(k["id"], f"not used for {int(days)} days"):
                gone.append(k["id"])
        return gone
    except Exception as e:  # noqa: BLE001
        swallowed(e, "skill_learn.curate")
        return []


# ---------- undo ---------------------------------------------------------------------------------------------------
def learned_log(n: int = 50) -> list[dict]:
    try:
        rows = [json.loads(l) for l in open(_ledger(), encoding="utf-8") if l.strip()]
    except (OSError, ValueError):
        return []
    return rows[-n:]


def undo(sid: str) -> str:
    """Take back the loop's last change to a skill: restore the text before it, or remove a skill it created."""
    from meshpool_harness import skills as SK
    rows = [r for r in learned_log(500) if r.get("skill") == sid]
    if not rows or rows[-1].get("action") not in ("create", "update", "archive"):
        raise ValueError("The loop made no change to that skill, or it was already undone.")
    last = rows[-1]
    if last.get("action") == "archive":
        restore(sid, last.get("archived", ""))
        _log({"action": "undo", "skill": sid, "before": None})
        return "restored"
    if last.get("before"):
        SK.update(sid, last["before"])
        _log({"action": "undo", "skill": sid, "before": None})
        return "restored"
    SK.remove(sid)
    _log({"action": "undo", "skill": sid, "before": None})
    return "removed"


def learned_view() -> dict:
    """For the Memory page's Learned tab: the skills the loop wrote (with what it last changed and why) and its log."""
    log = learned_log(200)
    last: dict[str, dict] = {}
    for r in log:
        if r.get("skill"):
            last[r["skill"]] = r
    skills = []
    for k in _learned_skills():
        r = last.get(k["id"], {})
        skills.append({"id": k["id"], "description": k["description"], "preview": k["body"][:600],
                       "at": r.get("at"), "why": r.get("why", ""), "can_undo": r.get("action") in ("create", "update")})
    archived = [{"id": r["skill"], "at": r.get("at"), "why": r.get("why", ""), "can_undo": True}
                for sid, r in last.items() if r.get("action") == "archive"]
    skills.sort(key=lambda x: -(x["at"] or 0))
    return {"skills": skills, "archived": archived, "on": _on(),
            "log": [{"at": r.get("at"), "action": r.get("action"), "skill": r.get("skill"), "why": r.get("why", "")}
                    for r in reversed(log)][:50]}
