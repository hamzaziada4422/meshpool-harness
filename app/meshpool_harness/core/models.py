"""Which model does which job on this endpoint. Four jobs: plan, write, calculate, read (defaults/roles.json, or roles.json
in the data folder). A job without a model of its own is done by the model the person picked.

- A company's allowed list always wins: no function here returns a model it forbids.
- A model of a role is used only when the endpoint lists it for this account. Naming one it does not deploy was a billed 404
  on every single-deployment endpoint, and a reasoning model refused the `temperature` each review sent (S-03: 70 of 130 calls
  for one deck). A list the endpoint does not give means: only the model the person picked.
- The maker's own checks along the way (clear lines, figures against the table, the look at a drawn page) are the maker's:
  reviewer_models(). The one reading of the finished files is done by a model that did not make them: second_reader(), "" when
  there is none, and then nobody may say that a second reader was there.

Callers pass what the user chose (a rules entry, a `model` argument); the configured main model comes last; models the endpoint
is remembered to lack (core/modelcaps.py learn_missing, learned from a 404) are dropped, and for image reviews so are models
remembered as text-only. An empty list means "skip the review and say so": nothing is called."""
from __future__ import annotations

import os
import re


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


from meshpool_harness.providers import DEFAULT_MODEL  # noqa: E402  (named once, in providers.py)
# Request fields a 400 may name; anything else in an error text is not ours to drop.
PARAMS = ("temperature", "top_p", "presence_penalty", "frequency_penalty", "seed", "stop", "logprobs", "top_logprobs",
          "parallel_tool_calls", "response_format", "reasoning_effort", "max_tokens", "stream_options",
          "prompt_cache_key", "user", "tool_choice")


def configured_model() -> str:
    from meshpool_harness import config as C
    from meshpool_harness import policy as POL
    return POL.enforce_model((C.read().get("MH_MODEL") or os.environ.get("MH_MODEL") or DEFAULT_MODEL).strip(),
                             substitute=True)


def _base() -> str:
    from meshpool_harness import providers as PV
    return PV.key_base()


ROLES = ("plan", "write", "calculate", "read")


def _role_lists(raw: bytes):
    import json
    try:
        d = json.loads(raw.decode("utf-8"))
        return {r: [m.strip() for m in d[r] if isinstance(m, str) and m.strip()] for r in ROLES if isinstance(d.get(r), list)}
    except (ValueError, AttributeError):
        return None


def _named(role: str) -> list[str]:
    """The models roles.json names for this job, in order: the data folder's list, else the shipped one."""
    from meshpool_harness import config as C
    from meshpool_harness import fsio
    for p in (C.home() / "roles.json", C.APP / "defaults" / "roles.json"):
        got = fsio.parse_cached(p, _role_lists, "model-roles")
        if got is not None and role in got:
            return got[role]
    return []


def _usable(models, account: bool = True) -> list[str]:
    """Those of `models` that may be called: allowed by the company, not turned down by the endpoint before, and (account)
    listed for this account. Nothing is asked of the endpoint for an empty list."""
    from meshpool_harness import policy as POL
    from meshpool_harness import providers as PV
    from meshpool_harness.core import context as CTX
    from meshpool_harness.core import modelcaps as MC
    base, has, out = _base(), None, []
    for m in models:
        m = m.strip() if isinstance(m, str) else ""
        if not m or m in out or not POL.model_allowed(m) or MC.is_missing(base, m):
            continue
        if account:
            has = CTX.account_models(base, PV.key()) if has is None else has
            if m not in has:
                continue
        out.append(m)
    return out


def role_model(role: str, main: str = "") -> str:
    """The model for one job: the role's own, else `main` (the model the chat runs on), else the configured one."""
    return next(iter([*_usable(_named(role)), *_usable([main], account=False)]), "") or configured_model()


def smallest_model(chat: str = "") -> str:
    """For a small job nobody waits for: the model the person named for those (MH_MODEL_FAST), else the cheapest with a known price among the
    chat's own, those of roles.json and those of the company's list. chat: the model the chat runs on; on a sign-in it stays that one."""
    from meshpool_harness import policy as POL
    from meshpool_harness.core import usage as U
    own = chat or configured_model()
    if fast := next(iter(_usable([os.environ.get("MH_MODEL_FAST")], account=False)), ""):
        return fast
    base = _base()

    def price(m: str) -> float | None:
        p = U.price_for(m, base)
        return None if p["in"] is None or p["out"] is None else p["in"] + p["out"]
    if kept_here(own) or (most := price(own)) is None:
        return own
    others = _usable([*(m for r in ROLES for m in _named(r)), *(POL.get("allowed_models") or [])])
    return min([own, *(m for m in others if (p := price(m)) is not None and p < most)], key=price)


def _same(a: str, b: str) -> bool:
    """One model, whichever way in: "chatgpt:x", "key:x" and "vendor/x" are all x."""
    from meshpool_harness import providers as PV
    bare = lambda m: PV.split(m)[1].rsplit("/", 1)[-1].lower()
    return bare(a) == bare(b)


def kept_here(writer: str = "", service: str | None = None, *chats) -> str:
    """Why the files of a chat may not go to another model of the key endpoint, in the person's words; "" when they may. They go only
    to a service the chat uses itself. writer: the chat's model. service: the address an outside agent's calls go to
    (providers.price_base), "" for an account of its own. chats: the chat's ids; an incognito one shares nothing."""
    from meshpool_harness import memstore as MS
    from meshpool_harness import providers as PV
    if any(MS.incognito_chat(str(c)) for c in chats if c):
        return "this chat is incognito"
    if service is None and not writer:
        return "meshpool does not know which service this chat uses"
    if service if service is not None else PV.split(writer)[0] == "key":
        return ""
    return "this chat runs on a sign-in of its own, and its files go to no other service"


def second_reader(writer: str = "") -> str:
    """The model that reads finished work: none of those that made it (the chat's own, and the one behind the engines). The
    role's own first, then another model of the company's list. "" when the account or that list leaves only a maker."""
    from meshpool_harness import policy as POL
    if kept_here(writer or configured_model()):
        return ""
    makers = {writer or configured_model(), role_model("write", writer), role_model("calculate", writer)}
    return next((m for m in _usable([*_named("read"), *(POL.get("allowed_models") or [])])
                 if not any(_same(m, w) for w in makers)), "")


def reads_again(writer: str = "") -> tuple[str, bool]:
    """(the model of the second reading, is it the one that wrote). Another model when there is one; else the same one in a call of its own, which
    sees the finished files and nothing of the work on them. ("", False) when the files may go nowhere."""
    from meshpool_harness import providers as PV
    if kept_here(writer or configured_model()):
        return "", False
    if other := second_reader(writer):
        return other, False
    own = next(iter(_usable([PV.split(m)[1] for m in (writer, configured_model()) if m], account=False)), "")
    return own, bool(own)


def _chain(explicit, role: str, skip) -> list[str]:
    own = _usable(_named(role))
    base = _base()
    return [m for m in _usable([*explicit, *own, configured_model()], account=False) if not skip(base, m)]


def reviewer_models(*explicit, role: str = "write") -> list[str]:
    """Who checks work while it is being made, in order: the explicit models, those of the maker's role, the configured one."""
    return _chain(explicit, role, lambda b, m: False)


def vision_reviewer_models(*explicit, role: str = "write") -> list[str]:
    """As reviewer_models, minus models remembered as unable to read images."""
    from meshpool_harness.core import modelcaps as MC
    return _chain(explicit, role, MC.no_vision)


def unsupported_param(msg: str, body_keys) -> str | None:
    """The request field a 400 says the model does not take, only when it is one this request sent. Structured
    errors ("param"/"code") first, then the wording the agent already knows (agent/core.py _refused_field)."""
    keys = set(body_keys or ())
    m = msg or ""
    cands = []
    j = re.search(r"""["']param["']\s*:\s*["'](\w+)["']""", m)
    if j and re.search(r"unsupported_(?:parameter|value)|not supported|unsupported", m, re.I):
        cands.append(j.group(1))
    try:
        from meshpool_harness.agent.core import _refused_field
        cands.append(_refused_field(m))
    except Exception as _e:  # noqa: BLE001 - agent module unavailable: use the patterns below only
        swallowed(_e, "core.models.unsupported_param")
    for f in PARAMS:
        if re.search(r"(?:unsupported (?:parameter|value)|not support\w*|unknown parameter)[^.\n]{0,80}\W" + f + r"\W|"
                     r"\W" + f + r"\W[^.\n]{0,60}(?:is |are )?(?:not supported|unsupported|does not support)", m, re.I):
            cands.append(f)
    for c in cands:
        if c in PARAMS and c in keys:
            return c
    return None
