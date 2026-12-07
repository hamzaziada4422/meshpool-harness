"""Turn a whole chat history into a short list of lasting facts about the person, for the memory review tray.

Two passes, both over every conversation (not only the newest):
  1. deterministic: first-person statements the user made (name, role, employer, place, company, stated preferences).
     Identity statements count once; preferences need to show up in two different conversations. No model, no cost.
  2. optional model pass: the history is cut into batches of short digests (newest first, a fixed number of calls) and
     the model is asked, per batch, for the same format as the paste-a-prompt import. The answers go through the same
     checks (check_context_answer) and the memory store's own refusals (secrets, instructions, tasks).
Everything lands as `pending` in the review tray except stated instructions, as with every other import. Facts that are
already in memory (same words, or nearly) are skipped, so importing twice adds nothing.
"""
from __future__ import annotations

import re

MAX_FACTS = 60
BATCH_CHARS = 14000
MAX_MODEL_CALLS = 8

_ROLE = re.compile(
    r"\b(engineer|developer|designer|analyst|manager|founder|co-?founder|student|teacher|nurse|doctor|physician|lawyer|"
    r"attorney|consultant|writer|researcher|banker|accountant|marketer|director|owner|freelancer|scientist|architect|"
    r"trader|investor|professor|phd|ceo|cto|cfo|coo|vp|associate|intern|pharmacist|recruiter|producer|editor|"
    r"photographer|entrepreneur|product manager|data scientist|therapist|journalist|economist|advisor|adviser)\b", re.I)
_CAP = r"[A-Z][\w&.'’-]*(?:\s+(?:of\s+|the\s+|&\s+)?[A-Z][\w&.'’-]*){0,3}"
_LEAD = r"\b"
_STOP = r"[,.;:!?\n]|\s(?:and|but|because|so|since|where|who|which|that)\s"

_STRONG = [
    (re.compile(_LEAD + r"(?i:my name is) (" + _CAP + ")"), "The user's name is {0}."),
    (re.compile(_LEAD + r"(?i:i work (?:at|for)) (" + _CAP + ")"), "Works at {0}."),
    (re.compile(_LEAD + r"(?i:i(?:'m| am) (?:based|located) in) (" + _CAP + ")"), "Is based in {0}."),
    (re.compile(_LEAD + r"(?i:i live in) (" + _CAP + ")"), "Lives in {0}."),
    (re.compile(_LEAD + r"(?i:my (company|startup|business|employer|firm) (?:is|is called|is named|called|named)) (" + _CAP + ")"),
     "The user's {0} is {1}."),
]
_ROLE_RE = re.compile(_LEAD + r"i(?:'m| am| work as| work as an?) (?:an? |the )?([^,.;!?\n]{3,70}?)(?:" + _STOP + r"|$)", re.I)
_WEAK = [
    (re.compile(_LEAD + r"i prefer ([^.;!?\n]{4,100})", re.I), "Prefers {0}."),
    (re.compile(_LEAD + r"(?:please )?always ([^.;!?\n]{6,100})", re.I), "Always {0}."),
    (re.compile(_LEAD + r"(?:please )?never ([^.;!?\n]{6,100})", re.I), "Never {0}."),
    (re.compile(_LEAD + r"(?:please )?(?:don't|do not) (use|add|include|write|call me) ([^.;!?\n]{3,80})", re.I),
     "Do not {0} {1}."),
]
_SENT = re.compile(r"(?<=[.!?])\s+|\n+")


def _sentences(text: str):
    for s in _SENT.split(text or ""):
        s = s.strip()
        if 10 <= len(s) <= 220 and "?" not in s and "http" not in s and not re.search(r"[`{}<>]|^[#>|]", s):
            yield s


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", t.lower()).strip()


def _key(t: str) -> frozenset:
    return frozenset(w for w in _norm(t).split() if len(w) > 2)


def deterministic_facts(convs: list[dict]) -> list[str]:
    """Facts the person stated about themselves, from every user message of every conversation."""
    strong: dict[str, int] = {}
    weak: dict[str, set] = {}
    for ci, cv in enumerate(convs):
        for m in cv.get("messages", []):
            if m.get("role") != "user":
                continue
            for s in _sentences(m.get("content", "")):
                for rx, tpl in _STRONG:
                    g = rx.search(s)
                    if g:
                        v = [re.sub(r"\s+", " ", x).strip(" '’-.") for x in g.groups()]
                        strong[tpl.format(*v)] = strong.get(tpl.format(*v), 0) + 1
                g = _ROLE_RE.search(s)
                if g and _ROLE.search(g.group(1)) and len(g.group(1).split()) <= 8 \
                        and not re.match(r"(?:not|going|trying|looking|wondering|writing|working on)\b", g.group(1), re.I):
                    f = "Is " + ("" if re.match(r"(?:an?|the)\b", g.group(1), re.I) else "a ") + g.group(1).strip() + "."
                    strong[f] = strong.get(f, 0) + 1
                for rx, tpl in _WEAK:
                    g = rx.search(s)
                    if g:
                        v = [re.sub(r",?\s*please$", "", re.sub(r"\s+", " ", x).strip(" '’-.").lower()) for x in g.groups()]
                        weak.setdefault(tpl.format(*v), set()).add(ci)
    out = [f for f, _n in sorted(strong.items(), key=lambda kv: -kv[1])]
    out += [f for f, cs in sorted(weak.items(), key=lambda kv: -len(kv[1])) if len(cs) >= 2]
    return _dedupe(out)[:MAX_FACTS]


def _dedupe(facts: list[str]) -> list[str]:
    kept: list[tuple[frozenset, str]] = []
    for f in facts:
        k = _key(f)
        if not k:
            continue
        if any(len(k & o) / max(1, len(k | o)) >= 0.8 for o, _ in kept):
            continue
        kept.append((k, f))
    return [f for _, f in kept]


def digests(convs: list[dict], per_conv: int = 3, width: int = 160) -> list[str]:
    """One short line per conversation, newest first: its title and the first few things the user said."""
    rows = []
    for cv in convs:
        said = [re.sub(r"\s+", " ", m["content"]).strip()[:width] for m in cv.get("messages", []) if m.get("role") == "user"]
        if said:
            rows.append((cv.get("updated") or 0, f"{cv.get('title', '')[:70]} :: " + " | ".join(said[:per_conv])))
    rows.sort(key=lambda r: -r[0])
    return [r for _, r in rows]


def batches(lines: list[str], size: int | None = None, limit: int | None = None) -> list[list[str]]:
    size, limit = size or BATCH_CHARS, limit or MAX_MODEL_CALLS
    out, cur, n = [], [], 0
    for ln in lines:
        if n + len(ln) > size and cur:
            out.append(cur)
            cur, n = [], 0
            if len(out) >= limit:
                return out
        cur.append(ln)
        n += len(ln) + 1
    if cur and len(out) < limit:
        out.append(cur)
    return out


def _save(facts: list[str]) -> tuple[int, list[str], list[str]]:
    """Put facts in the review tray. Returns (added, skipped reasons, ids of the new ones)."""
    from meshpool_harness import memstore as MS
    have = [_key(f["text"]) for f in MS.facts()]
    added, skipped, ids = 0, [], []
    for f in facts:
        k = _key(f)
        if any(len(k & o) / max(1, len(k | o)) >= 0.8 for o in have):
            continue                                              # already known, in other words or the same ones
        try:
            row, made = MS.add(f[:400], kind="stated", status="pending", source={"type": "import"}, by="meshpool")
        except ValueError as e:
            skipped.append(f"{f[:60]}: {e}")
            continue
        if made:
            added += 1
            ids.append(row["id"])
            have.append(k)
    return added, skipped, ids


def distill(convs: list[dict], client=None, use_model: bool = False, progress=None) -> dict:
    """Facts into the review tray. progress(done, total) is called after each step. Returns counts, new fact ids and
    why anything was skipped. A failed model pass never loses the deterministic facts."""
    res = {"memory": 0, "instructions": 0, "skipped": [], "ids": [], "model_calls": 0}
    det = deterministic_facts(convs)
    n, sk, ids = _save(det)
    res["memory"] += n
    res["skipped"] += sk
    res["ids"] += ids
    res["deterministic"] = n
    if not use_model:
        return res
    from meshpool_harness import importer as IM
    parts = batches(digests(convs))
    for i, part in enumerate(parts):
        if progress:
            progress(i, len(parts))
        try:
            if client is None:
                from meshpool_harness.core.client import LiveClient
                client = LiveClient("context_import")
            r = client.chat(model=IM.context_model(), max_tokens=2000, temperature=0.1, task_id="context-import",
                            role="worker", messages=[
                                {"role": "system", "content": "From these conversation titles and the first things the "
                                 "user said in each, write what a new assistant should know about this person, in the "
                                 "format below. Only lasting facts and preferences supported by more than one "
                                 "conversation or stated outright; no secrets, no one-off questions, no guesses.\n\n"
                                 + IM.CONTEXT_PROMPT.split("in exactly this format and nothing else:")[1]},
                                {"role": "user", "content": "\n".join(part)}])
            res["model_calls"] += 1
            answer = r["choices"][0]["message"].get("content") or ""
            problem = IM.check_context_answer(answer)
            if problem:
                res["skipped"].append(f"batch {i + 1}: {problem}")
                continue
            got = IM.import_context_text(answer)
            res["memory"] += got["memory"]
            res["instructions"] += got["instructions"]
            res["skipped"] += got["skipped"]
        except Exception as e:  # noqa: BLE001 - one bad batch must not stop the rest
            res["skipped"].append(f"batch {i + 1}: {type(e).__name__}: {str(e)[:120]}")
            if "key" in str(e).lower() or "401" in str(e) or "connect" in str(e).lower():
                break
    return res
