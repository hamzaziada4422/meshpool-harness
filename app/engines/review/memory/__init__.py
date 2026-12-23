"""The reviewers' standing memory: a masterclass the senior partner and the MD wrote from every review they gave
(masterclass_<kind>.md, kind = "slides" or "excel"), plus the lessons learned since.

Lessons are learned continuously (Hamza, Dec 2026: "comments from the user or from the MD should be committed to
something that makes it self-improve"):
- learn(): after each review, the MD's and partner's recurring complaints become general lessons;
- learn_from_comment(): a user's comment on a deck ("the headlines contradict each other", "too much text") does too.
Each lesson is saved in the user's memory (meshpool_harness.memstore, scope "harness:decks" or "harness:workbooks"):
it shows on the Memory page under "How you like work", where it can be edited, archived or deleted like any fact,
and it is deduplicated on the way in. A firm shares lessons by pointing MH_LESSONS_DIR at a shared folder: lessons
are then also written to, and read from, lessons_<kind>.md there. Every writer prompt and every review reads them.
MH_MEMORY=0 (or MH_DECK_LESSONS=0, or memory turned off in the app) turns lessons off.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAX_LESSONS = 60


SCOPES = {"slides": "harness:decks", "excel": "harness:workbooks", "analyst": "harness:analyst", "docs": "harness:documents"}


def _lessons_path(kind: str) -> Path:
    """Lessons are user data: they live under the Meshpool home (or the firm's shared MH_LESSONS_DIR), never inside
    the (possibly read-only or signed) installed package."""
    if os.environ.get("MH_LESSONS_DIR"):
        return Path(os.environ["MH_LESSONS_DIR"]).expanduser() / f"lessons_{kind}.md"
    from meshpool_harness.config import home
    return home() / "memory" / f"lessons_{kind}.md"


def _on() -> bool:
    return os.environ.get("MH_MEMORY", "1") != "0" and os.environ.get("MH_DECK_LESSONS", "1") != "0"


def _store_on() -> bool:
    """The user's memory is on in the app (Memory page switch, MH_LEARN)."""
    if os.environ.get("MH_LEARN", "1") == "0":
        return False
    try:
        from meshpool_harness import assistant as A
        return bool(A.settings()["memory_on"])
    except Exception:  # noqa: BLE001 - no app settings (engine run on its own): the files only
        return False


def _words(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", str(t).lower())}


def _dup(a: str, others: list[str], at: float = 0.75) -> bool:
    """Near-duplicate: three quarters of the words shared (the same rule said twice in different words)."""
    wa = _words(a)
    for b in others:
        wb = _words(b)
        if wa and wb and len(wa & wb) / min(len(wa), len(wb)) >= at:
            return True
    return False


def stored(kind: str) -> list[str]:
    """The active lessons in the user's memory for this kind (the Memory page's rows, as edited there)."""
    if not _on() or not _store_on():
        return []
    try:
        from meshpool_harness import memstore as MS
        return [f["text"] for f in MS.facts(status="active", scope=SCOPES.get(kind, "harness:decks"))]
    except Exception:  # noqa: BLE001
        return []


def record(kind: str, lessons: list[str], source: str) -> list[str]:
    """Save lessons, skipping any already known in other words. Returns what was added. Never raises."""
    if not _on():
        return []
    known = stored(kind) + [x[2:] for x in _file_lessons(kind)]
    added = []
    for x in lessons:
        x = re.sub(r"\s+", " ", str(x)).strip().lstrip("-• ").strip()
        if len(x) < 12 or _dup(x, known + added):
            continue
        added.append(x)
    if not added:
        return []
    if _store_on():
        try:
            from meshpool_harness import memstore as MS
            for x in added:
                try:
                    MS.add(x[:390], kind="learned", category="preferences", scope=SCOPES.get(kind, "harness:decks"),
                           source={"text": source}, by="meshpool")
                except ValueError:
                    continue                          # memory refuses it (too long, looks like a task): file only
        except Exception:  # noqa: BLE001, S110 - memory is best effort
            pass
    if os.environ.get("MH_LESSONS_DIR") or not _store_on():
        _write_file(kind, added)
    return added


def _file_lessons(kind: str) -> list[str]:
    try:
        p = _lessons_path(kind)
        return [x for x in p.read_text(encoding="utf-8").splitlines() if x.startswith("- ")] if p.exists() else []
    except Exception:  # noqa: BLE001
        return []


def _write_file(kind: str, added: list[str]) -> None:
    try:
        path = _lessons_path(kind)
        path.parent.mkdir(parents=True, exist_ok=True)
        old = path.read_text(encoding="utf-8").splitlines() if path.exists() else \
            [f"# Lessons added after later reviews ({kind})", ""]
        body = [x for x in old[2:] if x.startswith("- ")] + [f"- {x} ({_dt.date.today().isoformat()})" for x in added]
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        tmp.write_text("\n".join(old[:2] + body[-MAX_LESSONS:]) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001, S110 - memory is best effort and never raises
        pass


def lessons_block(kind: str) -> str:
    """The lessons learned so far (memory and the shared file), for a reviewer's brief ("" when none or off)."""
    if not _on():
        return ""
    got = stored(kind) + [re.sub(r"\s*\(\d{4}-\d\d-\d\d\)$", "", x[2:]) for x in _file_lessons(kind)]
    got = list(dict.fromkeys(got))[-MAX_LESSONS:]
    return "\n".join(f"- {x}" for x in got)


def load(kind: str) -> str:
    """The masterclass and the lessons learned since, as one block for a writer prompt ("" when off or missing)."""
    if not _on():
        return ""
    try:
        user = _lessons_path(kind)
    except Exception:  # noqa: BLE001 - no resolvable home: the shipped files only
        user = HERE / f"lessons_{kind}.md"
    files = (HERE / f"masterclass_{kind}.md", HERE / f"lessons_{kind}.md", user)
    parts = [p.read_text(encoding="utf-8").strip() for p in dict.fromkeys(files) if p.exists()]
    mem = stored(kind)
    if mem:                                            # what the user's memory holds, as they edited it
        parts.append("# Lessons learned from your reviews and comments\n" + "\n".join(f"- {x}" for x in mem))
    if not parts:
        return ""
    return ("MASTERCLASS from the senior partner and the MD who will review this work. Follow it; it is how they "
            "grade:\n\n" + "\n\n".join(parts))


def learned(kind: str) -> str:
    """Only what this user's own comments and reviews taught, without the shipped masterclass: for a deck that is not about
    business."""
    got = lessons_block(kind)
    return "# Lessons learned from your reviews and comments\n" + got if got else ""


LEARN = """You keep the review team's masterclass up to date. Below are the masterclass and lessons so far, then the
partner's and MD's notes on the latest piece of work. List the lessons in these notes that the masterclass does NOT
already cover and that would apply to other briefs: at most 5, each one line, a concrete rule with a short
"wrong -> right" example, no company names or figures (write $XB, X%). Return ONLY JSON {"lessons": ["...", ...]}
([] when everything is covered)."""


def learn(kind: str, reviews: list[dict], client, model: str, task_id: str = "memory") -> list[str]:
    """Commit the new, general lessons from one review to lessons_<kind>.md. Never raises; returns what was added."""
    if not _on() or client is None or not model:
        return []
    notes = []
    for r in reviews or []:
        if r.get("status") not in (None, "ok"):
            continue
        notes += [f"[{r.get('persona')} {i.get('severity')}] {i.get('issue')} FIX: {i.get('fix', '')}"[:300]
                  for i in r.get("issues") or [] if i.get("severity") in ("blocking", "major")]
        notes += [f"[{r.get('persona')} TO 8] {t}"[:260] for t in r.get("to_8") or []]
    if not notes:
        return []
    try:
        r = client.chat(model=model, messages=[{"role": "system", "content": LEARN},
                                               {"role": "user", "content": load(kind)[:30000] + "\n\nNEW NOTES:\n"
                                                + "\n".join(notes[:60])}],
                        max_tokens=4000, temperature=0.1, task_id=task_id, role="worker",
                        extra={"response_format": {"type": "json_object"}})
        txt = r["choices"][0]["message"].get("content") or ""
        new = [str(x).strip() for x in json.loads(txt[txt.find("{"): txt.rfind("}") + 1]).get("lessons") or []
               if str(x).strip()][:5]
    except Exception:  # noqa: BLE001 - memory is best effort
        return []
    if not new:
        return []
    return record(kind, new, f"MD and partner review, {_dt.date.today().isoformat()}")


LEARN_USER = """You keep a review team's house rules for decks. Below are the rules so far, then a user's comment on a
deck they were given. If the comment states something that should hold for EVERY future deck (how titles, numbers,
sources, charts, layout, tone or structure should be), write it as a general rule: one line, concrete, with a short
"wrong -> right" example, no company names or figures (write $XB, X%). A request about this one deck only ("add a
slide on Brazil", "change the date") is not a rule. At most 3. Return ONLY JSON {"lessons": ["...", ...]} ([] when
the comment holds no general rule or the rules already cover it)."""


def learn_from_comment(kind: str, comment: str, client, model: str, deck: str = "",
                       task_id: str = "memory-user") -> list[str]:
    """A user's comment on a deck or workbook, turned into general lessons and saved. Never raises."""
    if not _on() or client is None or not model or len(str(comment or "").strip()) < 12:
        return []
    try:
        r = client.chat(model=model, messages=[{"role": "system", "content": LEARN_USER},
                                               {"role": "user", "content": load(kind)[-20000:] + "\n\nUSER COMMENT:\n"
                                                + str(comment)[:3000]}],
                        max_tokens=800, temperature=0.1, task_id=task_id, role="worker",
                        extra={"response_format": {"type": "json_object"}})
        txt = r["choices"][0]["message"].get("content") or ""
        new = [str(x).strip() for x in json.loads(txt[txt.find("{"): txt.rfind("}") + 1]).get("lessons") or []
               if str(x).strip()][:3]
    except Exception:  # noqa: BLE001 - memory is best effort
        return []
    where = f" on {Path(deck).name}" if deck else ""
    return record(kind, new, f"Your comment{where}, {_dt.date.today().isoformat()}")
