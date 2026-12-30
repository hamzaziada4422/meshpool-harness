"""What a model on an endpoint can do, in one place, so no optimisation asks "is this GPT or DeepSeek?".

    caps = resolve(base, model)         # a ModelCaps, cached per (endpoint, model)
    caps.reasoning, caps.efforts        # "none" | "effort" | "always", and the effort values it accepts
    caps.cache                          # "auto" (prefix caching by the server) | "explicit" (cache_control) | "none"
    caps.cache_hints                    # may prompt_cache_key / user be sent?
    caps.wire                           # "chat" | "responses" | "messages"
    caps.window, caps.max_output, caps.parallel_tools, caps.reliability
    caps.usage_cached / usage_reasoning # does the reply report cached / reasoning tokens (learned from replies)

Order of precedence for every field: the user's override (MH_CAPS json, MH_REASONING_EFFORT, MH_WIRE, a profile's
"caps" mapping) > what the endpoint's replies taught (learn_*) > the endpoint's kind (host) > the name-pattern table
(app/defaults/model_hints.json, or <data folder>/model_hints.json) > conservative defaults: chat completions, no
reasoning parameter, no cache fields, parallel calls on. An unknown model therefore sends nothing a strict server could
refuse; a field the server refuses with a 400 is dropped and remembered here (learn_refused, persisted per endpoint; the
agent's `_REFUSED` is a view of that same record)."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from hashlib import sha256
from urllib.parse import urlparse


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


_LOCK = threading.Lock()
_CACHE: dict[tuple, "ModelCaps"] = {}
_LEARNED: dict[tuple, dict] = {}            # (host or address, model) -> fields learned from replies
_PERSIST = ("refused", "no_tools", "strict_roles", "tool_id_style", "schema_subset", "max_tokens_param", "first_byte_s",
            "step_effort_refused",
            "window", "max_output", "max_output_at", "reply_room", "reasoning", "thinks_long", "keep_reasoning")      # usage_cached / usage_reasoning change every reply: memory only
_DISK = {"path": None, "mtime": None}       # what was last read from model_caps_learned.json (None path: not loaded)


@dataclass
class ModelCaps:
    wire: str = "chat"
    reasoning: str = "none"
    efforts: tuple = ()
    cache: str = "none"
    min_prefix: int = 1024
    cache_hints: bool = False
    window: int = 128_000
    max_output: int = 8192
    parallel_tools: bool = True
    reliability: str = "medium"
    usage_cached: bool = False
    usage_reasoning: bool = False
    keep_reasoning: bool | str = False               # send reasoning_content back inside a tool-call turn (Kimi thinking); "all": in every later request (DeepSeek)
    refused: tuple = ()               # body fields this endpoint+model refused (dropped from every request)
    step_effort_refused: bool = False  # the level chosen for routine steps was refused
    no_tools: bool = False            # cannot take tools: tool use goes through a text protocol
    strict_roles: bool = False        # needs strictly alternating roles / one leading system message
    tool_id_style: str = ""           # "alnum9": tool call ids must be 9 letters/digits
    schema_subset: bool = False       # accepts only a simple subset of JSON schema in tools
    max_tokens_param: str = ""        # "max_completion_tokens" when max_tokens is refused
    first_byte_s: float = 0.0         # slowest observed time to the first reply byte (local servers load models)
    thinks_long: bool = False         # once spent a whole reply limit thinking: later calls get room for it (output_room)
    max_output_at: float = 0.0        # when the endpoint named max_output: after a day it is asked for more again
    reply_room: tuple = ()            # (tokens, when, True: replies end there | False: one went past it), see reply_room()
    late_system: bool = False         # takes a system message mid-conversation (OpenAI): meshpool's notes go as one
    source: dict = field(default_factory=dict)       # field -> where it came from (for docs and debugging)

    def effort(self, lane: str = "task", override: str = "") -> str:
        """The reasoning_effort to send, "" when this model takes none. Quick chat answers get the lowest, other work
        the middle one: the provider default (often high) is what makes reasoning models slow and costly."""
        if self.reasoning != "effort" or not self.efforts:
            return ""
        want = (override or os.environ.get("MH_REASONING_EFFORT", "")).strip().lower()
        if want in ("off", "none", "default"):
            return ""
        if want in self.efforts and "max" not in self.efforts:
            return want
        if want in _TO_MAX and "max" in self.efforts:
            return _TO_MAX[want]
        if os.environ.get("MH_AUTO_EFFORT", "0") != "1":
            return ""                  # MH_AUTO_EFFORT=1: pick low/medium by lane (unmeasured, so off by default)
        if lane == "chat":
            return "low" if "low" in self.efforts else self.efforts[0]
        return "medium" if "medium" in self.efforts else self.efforts[len(self.efforts) // 2]


# A model whose levels end in "max" and that thinks at "high" when nothing is said (DeepSeek): the person's Low, Medium
# and High are its three levels, so that High is more than the default.
_TO_MAX = {"minimal": "low", "low": "low", "medium": "high", "high": "max", "xhigh": "max", "max": "max"}


class StepEffort(str):
    """An automatic level, sent as a string and identified separately when refused."""


def least_effort(model: str, base: str | None = None, *, profile: dict | None = None, automatic: bool = False) -> str:
    """Low effort where the meshpool service defaults to high and the model also takes max."""
    from meshpool_harness import providers as PV
    prov, bare = PV.split(model)
    if prov == "chatgpt":                         # asking for its address starts the relay
        return ""
    base = PV.key_base() if base is None else base
    if not ("." + _host(base)).endswith(".meshpool.ai"):
        return ""
    if profile is None:
        from meshpool_harness.profiles import for_model
        profile = for_model(bare, os.environ.get("MH_PROFILE"))
    caps = resolve(base, bare, profile)
    if automatic and (caps.step_effort_refused or "reasoning_effort" in refused(base, bare)):
        return ""
    return "low" if caps.reasoning == "effort" and {"low", "max"} <= set(caps.efforts) else ""


def drop_step_effort(body: dict, error: str, base: str, model: str) -> bool:
    """Drop an automatic level from a request that was refused as invalid; remembered when the answer names the level."""
    if isinstance(body.get("reasoning_effort"), StepEffort) and re.match(r"(?:meshpool )?HTTP 4(?:00|22)\b", error):
        if re.search(r"effort|reasoning|\blow\b", error, re.I):
            learn(base, model, step_effort_refused=True)
        body.pop("reasoning_effort")
        return True
    return False


_WRITES = {"write_file": "wrote ", "edit_file": "edited ", "edit": "edited ", "apply_patch": "Success. Updated the following files:"}
_STEP_TOOLS = {*_WRITES, "bash", "bash_start", "bash_output", "exec_command", "write_stdin"}
_INCOMPLETE = re.compile(r"^\[bg\d+ exited with code -?[1-9]\d*\]|^bg\d+: exited -?[1-9]\d*  |"
                         r"\[timed out after \d+s\]|\[exit -[1-9]\d*\]|\bchars (?:truncated|cut|elided)\b|"
                         r"more results truncated|the line above repeated|\[cut from|\[elided at compaction\]|\[image attached\]", re.M)


def _large_write(name: str, arguments, text: str) -> bool:
    if not text.startswith(_WRITES[name]):
        return False
    try:
        a = json.loads(arguments) if isinstance(arguments, str) else arguments
        if name == "write_file":
            return isinstance(a["content"], str) and len(a["content"]) >= 2000
        if name == "apply_patch":
            return sum(len(line) - 1 for line in a["input"].splitlines() if line.startswith("+")) >= 2000
        return sum(len(edit.get("new") or "") for change in [a, *(a.get("changes") or [])]
                   for edit in change.get("edits") or [change]) >= 2000
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


def step_effort(messages, little: str) -> str:
    """Use little effort after a large write and short, successful tool results."""
    if not little or not messages or not isinstance(messages[-1], dict) or messages[-1].get("role") != "tool":
        return ""
    from meshpool_harness.agent.core import Agent
    from meshpool_harness.core import tools
    results = {}
    for m in reversed(messages):
        role = m.get("role") if isinstance(m, dict) else None
        if role == "tool":
            text = m.get("content")
            if (not isinstance(text, str) or len(text) > 2000 or _INCOMPLETE.search(text) or Agent._FAILED.search(text)
                    or Agent._tool_error(text) or text.lstrip().startswith((*Agent._REFUSED, "Not run:", "The user denied"))):
                return ""
            cid = m.get("tool_call_id")
            if not isinstance(cid, str) or not cid or cid in results:
                return ""
            results[cid] = text
            continue
        calls = m.get("tool_calls") if role == "assistant" else None
        if not isinstance(calls, list) or not calls or len(calls) != len(results):
            return ""
        last_write = None
        for c in calls:
            cid = c.get("id") if isinstance(c, dict) else None
            if not isinstance(cid, str) or not isinstance(f := c.get("function"), dict):
                return ""
            name, text = f.get("name"), results.pop(cid, None)
            if text is None or not isinstance(name, str) or name not in _STEP_TOOLS or (name == "bash" and not text.startswith("[exit 0]")):
                return ""
            if name in ("exec_command", "write_stdin") and tools.exec_exit_code(text) != 0 and tools.exec_session_id(text) is None:
                return ""
            if name in _WRITES:
                last_write = (name, f.get("arguments"), text)
        if last_write:
            return little if _large_write(*last_write) else ""
    return ""


def _hint_rows(raw: bytes):
    try:
        d = json.loads(raw.decode("utf-8"))
        return [m for m in d.get("models", []) if isinstance(m, dict) and m.get("match")]
    except (ValueError, AttributeError):
        return None


def _hints() -> list[dict]:
    """The name-pattern table. resolve() skips its own cache once a reply taught something about the model (nearly
    always), so this ran on every model request: the parse is kept while the file is unchanged."""
    from meshpool_harness import config as C
    from meshpool_harness import fsio
    for p in (C.home() / "model_hints.json", C.APP / "defaults" / "model_hints.json"):
        rows = fsio.parse_cached(p, _hint_rows, "model-hints")
        if rows is not None:
            return rows
    return []


def hint_max_output(model: str) -> int | None:
    """The model's own output limit from the name-pattern table (the first matching row that has one, as resolve reads
    it), or None when the table does not say."""
    bare = _bare(str(model or "")).lower()
    for row in _hints():
        try:
            if row.get("max_output") and re.search(row["match"], bare):
                return int(row["max_output"])
        except (re.error, TypeError, ValueError):
            continue
    return None


def _name_rows(raw: bytes):
    try:
        d = json.loads(raw.decode("utf-8"))
        n = d.get("names")
        return {str(k).lower(): str(v) for k, v in n.items() if isinstance(v, str) and v.strip()} if isinstance(n, dict) else {}
    except (ValueError, AttributeError):
        return None


def display_name(model: str) -> str:
    """The name a person reads for a model id ("meshpool-fast" -> "meshpool fast", "gpt-6.1-terra" -> "GPT 6.1
    Terra"), from model_hints.json "names" (the data folder's copy first); "" when the table has none."""
    from meshpool_harness import config as C
    from meshpool_harness import fsio
    bare = _bare(model or "").strip()
    keys = [bare.lower(), bare.rsplit("/", 1)[-1].lower()]
    for p in (C.home() / "model_hints.json", C.APP / "defaults" / "model_hints.json"):
        names = fsio.parse_cached(p, _name_rows, "model-names")
        for k in keys:
            if names and k in names:
                return names[k]
    return ""


# Who makes a model, from its id, for the plain "where your messages go" line in Settings. First match wins. Only the
# maker's name is stated: nothing here says where it is hosted or what it keeps.
_MAKERS = (
    (re.compile(r"^meshpool[-_ ]"), "meshpool chooses the model"),
    (re.compile(r"^deepseek"), "DeepSeek"),
    (re.compile(r"^claude"), "Anthropic"),
    (re.compile(r"^(?:gpt|chatgpt)(?:[-_.\d]|$)|^o[134](?:[-_.\d]|$)"), "OpenAI"),
    (re.compile(r"^(?:kimi|moonshot)"), "Moonshot AI"),
    (re.compile(r"^(?:glm|chatglm)"), "Zhipu AI"),
    (re.compile(r"^grok"), "xAI"),
    (re.compile(r"^gemini"), "Google"),
    (re.compile(r"^qwen"), "Alibaba"),
    (re.compile(r"^llama"), "Meta"),
    (re.compile(r"^(?:mistral|mixtral|codestral)"), "Mistral AI"),
)


def maker(model: str) -> str:
    """The company that makes a model ("deepseek-v4.1-flash" -> "DeepSeek"), "meshpool chooses the model" for
    meshpool's own fast, balanced and max choices, and "" for a model this table does not know."""
    bare = _bare(model or "").strip().lower().rsplit("/", 1)[-1]
    for rx, who in _MAKERS:
        if rx.search(bare):
            return who
    return ""


def maker_line(model: str, shown: str = "") -> str:
    """"Your model: DeepSeek V4.1 Flash, made by DeepSeek". meshpool's own choices say "meshpool chooses the model";
    a model the table does not know gets its name only."""
    name = shown or display_name(model) or _bare(model or "").rsplit("/", 1)[-1]
    who = maker(model)
    if not name:
        return ""
    if not who:
        return f"Your model: {name}"
    if who == "meshpool chooses the model":
        return f"Your model: {name}. meshpool chooses the model."
    return f"Your model: {name}, made by {who}"


def _host(base: str) -> str:
    try:
        return (urlparse(base or "").hostname or "").lower()
    except ValueError:
        return ""


def _hostkey(base: str) -> str:
    """The key learned facts are stored under: host and port, so two servers on one machine do not share them."""
    try:
        u = urlparse(base or "")
        h = (u.hostname or "").lower()
        return f"{h}:{u.port}" if h and u.port else h
    except ValueError:
        return ""


def _local(base: str) -> bool:
    from meshpool_harness.core import context as CX
    return CX._is_local(base or "")


def is_local(base: str) -> bool:
    return _local(base)


def _bare(model: str) -> str:
    m = model or ""
    return m.split(":", 1)[-1] if m.startswith(("chatgpt:", "meshpool:")) else m


def _learned_path():
    """The learned-facts file, or None when persistence is off (MH_CAPS_LEARNED=off)."""
    raw = os.environ.get("MH_CAPS_LEARNED", "").strip()
    if raw.lower() == "off":
        return None
    if raw:
        return raw
    from meshpool_harness import config as C
    return str(C.home() / "model_caps_learned.json")


def _stamp(path):
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


def _merge(cur: dict, new: dict) -> None:
    for k, v in new.items():
        if k == "refused":
            cur[k] = tuple(sorted(set(cur.get(k) or ()) | set(v or ())))
        else:
            cur[k] = v


def _ensure_loaded() -> None:
    """Read the persisted facts into _LEARNED (once, and again when the file changed). Never raises."""
    try:
        path = _learned_path()
        if path is None:
            return
        stamp = _stamp(path)
        if _DISK["path"] == path and _DISK["mtime"] == stamp:
            return
        from meshpool_harness import fsio
        try:
            data = fsio.read_json(path, default={})
        except fsio.CorruptFile:
            fsio.quarantine(path)
            data = {}
        changed = False
        with _LOCK:
            for host, models in (data.items() if isinstance(data, dict) else ()):
                for model, fields in (models.items() if isinstance(models, dict) else ()):
                    if not isinstance(fields, dict):
                        continue
                    ok = {k: (tuple(v) if k == "refused" and isinstance(v, list) else v)
                          for k, v in fields.items() if k in _PERSIST}
                    cur = _LEARNED.setdefault((host, model), {})
                    before = dict(cur)
                    _merge(cur, ok)
                    changed = changed or cur != before
            _DISK["path"], _DISK["mtime"] = path, stamp
            if changed:
                _CACHE.clear()
    except Exception as _e:  # noqa: BLE001 - a damaged or unreadable file never stops a request
        swallowed(_e, "core.modelcaps._ensure_loaded")


def _persist(host: str, bare: str, delta: dict) -> None:
    try:
        path = _learned_path()
        if path is None or not delta:
            return
        from meshpool_harness import fsio

        def fn(cur):
            cur = cur if isinstance(cur, dict) else {}
            slot = cur.setdefault(host, {}).setdefault(bare, {})
            old = tuple(slot.get("refused") or ())
            _merge(slot, delta)
            if "refused" in slot:
                slot["refused"] = sorted(set(old) | set(slot["refused"]))
            return cur
        try:
            fsio.update_json(path, fn, default={})
        except fsio.CorruptFile:
            fsio.quarantine(path)
            fsio.update_json(path, fn, default={})
        _DISK["path"], _DISK["mtime"] = path, _stamp(path)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "core.modelcaps._persist")


THINK_ROOM = 24000                   # reply tokens for the thinking of a model that thinks at length, beside its answer


def output_room(base: str, model: str, max_tokens: int) -> int:
    """The reply limit to send. A model known to think before it answers (its hints), or seen to spend a whole limit
    thinking (learned, kept on disk), gets THINK_ROOM on top of the caller's limit (seen on slides: 9,000 to 22,000): only what it writes is billed, while a limit that ends inside the thinking is a
    whole call paid and waited for with nothing in it. A limit under 100 is a probe and stays as it is."""
    if not 100 <= max_tokens < 24000:
        return max_tokens
    _ensure_loaded()
    with _LOCK:
        long_ = (_LEARNED.get((_hostkey(base), _bare(str(model)))) or {}).get("thinks_long")
    long_ = long_ or "max" in resolve(base, model).efforts
    return min(32000, max(max_tokens * 3, max_tokens + THINK_ROOM)) if long_ else max_tokens


# How much one reply can really hold. An endpoint may take a request for 64,000 tokens and stop at 16,384 all the same,
# with or without saying so. The request goes on asking for the model's own limit, so a limit that is raised is there for
# the first reply that needs it; what the replies show is remembered per endpoint and model, and told to the model
# (agent/room.py), so that it writes a long file in parts from the first try.
ROOM_TTL_S = 24 * 3600.0             # a limit seen or named longer ago than this is not counted on any more


def _fresh(at) -> bool:
    return isinstance(at, (int, float)) and at > 0 and time.time() - at < ROOM_TTL_S


def _gateway_room(base: str, model: str) -> int:
    """What meshpool's own gateway gives a reply until its replies show more: meshpool_output_cap in the profile."""
    h = _host(base)
    if h != "meshpool.ai" and not h.endswith(".meshpool.ai"):
        return 0
    from meshpool_harness import profiles as PF
    for prof in (PF.for_model(_bare(str(model))), PF.load_all().get("default") or {}):
        cap = (prof.get("limits") or {}).get("meshpool_output_cap")
        if cap:
            return int(cap)
    return 0


def reply_room(base: str, model: str) -> int:
    """The tokens one reply of this model holds on this endpoint, thinking included, where that is known to be less than
    what is asked for; 0 when no such limit is known."""
    _ensure_loaded()
    with _LOCK:
        d = dict(_LEARNED.get((_hostkey(base), _bare(str(model)))) or {})
    start, seen = _gateway_room(base, model), d.get("reply_room") or ()
    room = start
    if len(seen) == 3 and seen[0]:
        n, at, ends = int(seen[0]), seen[1], bool(seen[2])
        if ends:
            room = n if _fresh(at) else max(start, n) if start else 0
        else:
            room = 0 if n > start else start          # a reply went past the old limit: it is not there any more
    named = int(d.get("max_output") or 0) if _fresh(d.get("max_output_at")) else 0
    return min(x for x in (room, named) if x) if room or named else 0


def _reply_size(usage: dict) -> int:
    try:
        return int((usage or {}).get("completion_tokens") or (usage or {}).get("output_tokens") or 0)
    except (TypeError, ValueError, AttributeError):
        return 0


def at_limit(used: int, room: int) -> bool:
    """Whether a reply of `used` tokens stopped where the room ends, or at a round number no model picks by itself."""
    return used >= 1000 and (bool(room) and abs(used - room) <= 32 or used >= 4096 and used % 1024 == 0)


def reply_end(base: str, model: str, asked: int, resp: dict):
    """The finish reason of a reply, "length" when it was cut and does not say so, and what its size shows about the
    endpoint's limit remembered (reply_room). A cut is silent when a tool call stops in the middle of its arguments, or
    a text stops exactly where the room ends."""
    from meshpool_harness.core.wire import arguments_problem
    ch = ((resp or {}).get("choices") or [{}])[0] or {}
    m, finish, usage = ch.get("message") or {}, ch.get("finish_reason"), (resp or {}).get("usage") or {}
    used, room, asked = _reply_size(usage), reply_room(base, model), int(asked or 0)
    args = [str((c.get("function") or {}).get("arguments") or "") for c in m.get("tool_calls") or [] if isinstance(c, dict)]
    said = len(str(m.get("content") or "")) + len(str(m.get("reasoning_content") or "")) + sum(map(len, args))
    long_ = used >= 4096 or at_limit(used, room) or not used and said > 12000
    if finish != "length":
        if any(arguments_problem(a)[0] == "cut" for a in args):
            finish = "length" if long_ else finish       # a short one is a slip of the model: it sends the call again
        elif args and args[-1].strip() in ("", "{}") and at_limit(used, room):
            finish = "length"                            # stopped before the call had its first argument
        elif not args and at_limit(used, room) and (finish is None or finish == "stop" and room and abs(used - room) <= 32):
            finish = "length"
    size = used or (said // 4 if finish == "length" and not room else 0)          # no usage given: about four letters a token
    try:
        n_in = int(usage.get("prompt_tokens") or 0)
    except (TypeError, ValueError):
        n_in = 0
    if finish == "length" and size >= 1000 and size < asked * 0.95 and (not n_in or n_in + size < resolve(base, model).window * 0.97):
        with _LOCK:
            old = (_LEARNED.get((_hostkey(base), _bare(str(model)))) or {}).get("reply_room") or ()
        if len(old) != 3 or abs(old[0] - size) > 32 or not old[2] or time.time() - old[1] > 3600:
            learn(base, model, reply_room=(size, round(time.time()), True))
    elif room and size > room + 32:
        learn(base, model, reply_room=(size, round(time.time()), False))
    elif finish == "length" and asked and size >= asked * 0.95:
        with _LOCK:                                      # cut at the limit the endpoint named: after an hour ask for more
            d = _LEARNED.get((_hostkey(base), _bare(str(model)))) or {}
            old_at = d.get("max_output_at") if d.get("max_output") == asked else None
        if old_at and time.time() - old_at > 3600:
            learn(base, model, max_output=asked, max_output_at=0)
    return finish


def first_byte_timeout(base: str, model: str, default: float) -> float:
    """Seconds to wait for the first reply byte: a local server may be loading the model (MH_LOCAL_FIRST_BYTE_S, 900),
    and a model seen to be slow gets three times its slowest first byte. At most an hour."""
    t = float(default)
    if _local(base):
        try:
            t = max(t, float(os.environ.get("MH_LOCAL_FIRST_BYTE_S") or 900))
        except ValueError:
            t = max(t, 900.0)
    _ensure_loaded()
    with _LOCK:
        fb = float((_LEARNED.get((_hostkey(base), _bare(model))) or {}).get("first_byte_s") or 0)
    if fb:
        t = max(t, 3 * fb)
    return min(t, 3600.0)


def probe_timeout(base: str, default: float) -> float:
    """Seconds for a health or model probe: a local server may be busy loading a model (MH_LOCAL_PROBE_S, 120)."""
    if not _local(base):
        return float(default)
    try:
        return max(float(default), float(os.environ.get("MH_LOCAL_PROBE_S") or 120))
    except ValueError:
        return max(float(default), 120.0)


def observe_first_byte(base: str, model: str, seconds: float) -> None:
    """Remember a slow first byte (over 5 s), decaying the old value so one bad call does not stick for good."""
    if not seconds or seconds <= 5:
        return
    _ensure_loaded()
    with _LOCK:
        prev = float((_LEARNED.get((_hostkey(base), _bare(model))) or {}).get("first_byte_s") or 0)
    new = round(max(prev * 0.8, float(seconds)), 1)
    if prev and abs(new - prev) < 0.1 * prev:
        return
    learn(base, model, first_byte_s=new)


def resolve(base: str, model: str, profile: dict | None = None) -> ModelCaps:
    bare = _bare(str(model))
    _ensure_loaded()
    address = sha256((base or "").rstrip("/").encode("utf-8", "surrogatepass")).hexdigest()
    key = (_hostkey(base), bare, json.dumps((profile or {}).get("caps") or {}, sort_keys=True), os.environ.get("MH_CAPS", ""),
           os.environ.get("MH_WIRE", ""), address)
    with _LOCK:
        hit = _CACHE.get(key)
        learned = dict(_LEARNED.get((key[0], bare), {}))
        learned.update(_LEARNED.get((address, bare), {}))
    if hit is not None and not learned:
        return hit
    c, src = ModelCaps(), {}

    def put(field_: str, value, where: str):
        setattr(c, field_, value)
        src[field_] = where

    # 1. conservative defaults (above), then the name-pattern table
    for row in _hints():
        if re.search(row["match"], bare.lower()):
            for f in ("reasoning", "efforts", "parallel_tools", "reliability", "max_output", "keep_reasoning", "late_system"):
                if f in row and f not in src:       # each field from its first row: a row that only says "takes pictures"
                    put(f, tuple(row[f]) if f == "efforts" else row[f], "name")     # must not hide the rest
    # 2. the kind of endpoint
    h = _host(base)
    if h.endswith("anthropic.com"):
        put("wire", "messages", "host")
        put("cache", "explicit", "host")
    elif h.endswith(("openai.com", "openai.azure.com", "azure.com", "meshpool.ai", "deepseek.com")):
        put("cache", "auto", "host")
        put("cache_hints", h.endswith(("openai.com", "azure.com", "meshpool.ai", "deepseek.com")), "host")
    elif _local(base):
        put("cache", "none", "host")                 # Ollama, LM Studio, llama.cpp: no server-side prompt cache
        put("reliability", "low", "host")
    if c.late_system and (h.endswith("anthropic.com") or _local(base)):
        put("late_system", False, "host")           # the Messages API and local chat templates want one leading system
    # a reasoning parameter is only sent to endpoints that define it (a local server may not)
    if c.reasoning == "effort" and _local(base):
        put("reasoning", "none", "host")
    # 3. what replies taught
    if "max_output" in learned and not _fresh(learned.get("max_output_at")):
        learned.pop("max_output")                # a limit named long ago may have been raised: ask for more, and be told
    for f, v in learned.items():
        put(f, v, "learned")
    if "window" not in learned:                  # a window the replies taught beats the context module's guess
        try:
            from meshpool_harness.core import context as CX
            put("window", CX.window(model, base, "", probe_endpoint=False), "context")
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "core.modelcaps.resolve")
    # 4. the user: a profile's "caps" mapping, MH_CAPS (json), then the dedicated variables
    over = dict((profile or {}).get("caps") or {})
    try:
        over.update(json.loads(os.environ.get("MH_CAPS", "") or "{}"))
    except ValueError:
        pass
    if os.environ.get("MH_WIRE") in ("chat", "responses", "messages"):
        over["wire"] = os.environ["MH_WIRE"]
    for f, v in over.items():
        if hasattr(c, f) and f != "source":
            put(f, tuple(v) if f == "efforts" else v, "user")
    c.source = src
    with _LOCK:
        _CACHE[key] = c
    return c


def learn(base: str, model: str, **fields) -> None:
    """Remember what a reply showed (usage_cached, usage_reasoning, reasoning "none" after a refused parameter, a refused
    field, no_tools ...). "refused" is merged, not replaced. Persisted per endpoint+model (see _PERSIST)."""
    _ensure_loaded()
    address = (base or "").rstrip("/").encode("utf-8", "surrogatepass")
    host, bare = (sha256(address).hexdigest() if fields.keys() == {"step_effort_refused"} else _hostkey(base)), _bare(model)
    if "max_output" in fields:
        fields = {"max_output_at": round(time.time()), **fields}
    with _LOCK:
        d = _LEARNED.setdefault((host, bare), {})
        delta = {}
        for k, v in fields.items():
            nv = tuple(sorted(set(d.get(k) or ()) | set(v or ()))) if k == "refused" else v
            if d.get(k) != nv:
                d[k] = nv
                if k in _PERSIST:
                    delta[k] = nv
        if delta or any(k not in _PERSIST for k in fields):
            _CACHE.clear()
    if delta:
        _persist(host, bare, delta)


def observe_usage(base: str, model: str, usage: dict) -> None:
    """Note whether a reply reports cached and reasoning tokens, so budgets know which numbers to trust."""
    u = usage or {}
    cached = bool((u.get("prompt_tokens_details") or {}).get("cached_tokens") is not None or "prompt_cache_hit_tokens" in u
                  or "cache_read_input_tokens" in u)
    reasoning = bool((u.get("completion_tokens_details") or {}).get("reasoning_tokens") is not None
                     or (u.get("output_tokens_details") or {}).get("reasoning_tokens") is not None)
    learn(base, model, usage_cached=cached, usage_reasoning=reasoning)


# What an endpoint refused for a model, kept on disk so engine subprocesses and later runs know it too: "this model is not
# deployed here" (a 404), "this parameter is not supported" (a 400) and "this model cannot read images". A fixed list of
# reviewer models and a retry with the same parameters used to cost one billed failed call per request (S-03).
_MEM_TTL_S = 24 * 3600.0                     # a model deployed (or a setting changed) later is tried again after a day
_MEM: dict = {"path": None, "mtime": None, "data": {}}
_FALLBACK: dict = {}                         # marks that could not be written to disk


def _ttl() -> float:
    try:
        return float(os.environ.get("MH_MODEL_MEMORY_TTL_S", "") or _MEM_TTL_S)
    except ValueError:
        return _MEM_TTL_S


def _mem_path():
    from meshpool_harness import config as C            # the data folder (MESHPOOL_HOME, else the install's own)
    return C.home() / "cache" / "endpoint_models.json"


def endpoint_key(base: str, model: str) -> tuple[str, str]:
    """(endpoint, bare model id): a provider-prefixed model id ("chatgpt:...") is its provider's endpoint, any other
    model lives on the key endpoint (host and port, so two local servers stay apart)."""
    from meshpool_harness import providers as PV
    prov, bare = PV.split(model)
    if prov != "key":
        return prov, bare
    try:
        net = urlparse(base or PV.key_base()).netloc.lower()
    except ValueError:
        net = ""
    return net or "key", bare


def _mem_read() -> dict:
    """The memory file, re-read when another process changed it (a mark made by an engine subprocess shows within
    seconds). A damaged or unreadable file counts as empty; it is overwritten by the next mark."""
    try:
        p = _mem_path()
        mt = p.stat().st_mtime_ns if p.exists() else None
    except (OSError, RuntimeError):                       # no data folder can be named (no home): memory only
        return _MEM["data"] if _MEM["path"] else {}
    if _MEM["path"] == str(p) and _MEM["mtime"] == mt:
        return _MEM["data"]
    data: dict = {}
    if mt is not None:
        try:
            from meshpool_harness import fsio
            d = fsio.read_json(p, default={})
            data = d if isinstance(d, dict) else {}
        except Exception:  # noqa: BLE001 - CorruptFile or unreadable
            data = {}
    _MEM.update(path=str(p), mtime=mt, data=data)
    return data


def _mem_mark(base: str, model: str, kind: str, param: str = "") -> None:
    """Record one fact (kind: "missing" | "no_vision" | "refused" with a param) with the time. Never raises."""
    import time
    ep, bare = endpoint_key(base, model)
    now = time.time()

    def put(cur):
        cur = cur if isinstance(cur, dict) else {}
        row = cur.setdefault(ep, {}).setdefault(bare, {})
        if kind == "refused":
            row.setdefault("refused", {})[param] = now
        else:
            row[kind] = now
        for e in list(cur):                             # drop expired rows so the file stays small
            for m in list(cur[e]):
                r = cur[e][m]
                r2 = {k: v for k, v in r.items() if k != "refused" and now - v < _ttl()}
                ref = {k: v for k, v in (r.get("refused") or {}).items() if now - v < _ttl()}
                if ref:
                    r2["refused"] = ref
                if r2:
                    cur[e][m] = r2
                else:
                    del cur[e][m]
            if not cur[e]:
                del cur[e]
        return cur
    try:
        from meshpool_harness import fsio
        try:
            data = fsio.update_json(_mem_path(), put, default={})
        except fsio.CorruptFile:                        # damaged: start over (the facts are cheap to learn again)
            data = put({})
            fsio.atomic_write_json(_mem_path(), data)
        _MEM.update(path=str(_mem_path()), mtime=_mem_path().stat().st_mtime_ns, data=data)
    except Exception:  # noqa: BLE001 - a read-only home must not break a model call
        put(_FALLBACK)                                  # this process still remembers it


def _mem_get(base: str, model: str, kind: str, param: str = "") -> bool:
    import time
    ep, bare = endpoint_key(base, model)
    for src in (_mem_read(), _FALLBACK):
        row = (src.get(ep) or {}).get(bare) or {}
        ts = (row.get("refused") or {}).get(param) if kind == "refused" else row.get(kind)
        if isinstance(ts, (int, float)) and time.time() - ts < _ttl():
            return True
    return False


def learn_missing(base: str, model: str) -> None:
    """The endpoint answered that this model is not deployed (404 DeploymentNotFound, "model does not exist")."""
    _mem_mark(base, model, "missing")


def is_missing(base: str, model: str) -> bool:
    return _mem_get(base, model, "missing")


def learn_refused(base: str, model: str, param: str) -> None:
    """The endpoint refused this request field for this model (400 "Unsupported parameter: 'temperature'")."""
    _mem_mark(base, model, "refused", param)


def refused(base: str, model: str) -> set:
    import time
    ep, bare = endpoint_key(base, model)
    out = set()
    for src in (_mem_read(), _FALLBACK):
        row = ((src.get(ep) or {}).get(bare) or {}).get("refused") or {}
        out |= {k for k, ts in row.items() if isinstance(ts, (int, float)) and time.time() - ts < _ttl()}
    return out


def clear_refused() -> None:
    """Forget every refused-field mark (memory and file). For tests and "reset what Meshpool learned"."""
    for src in (_mem_read(), _FALLBACK):
        for ep in src.values():
            for row in ep.values():
                row.pop("refused", None)
    try:
        from meshpool_harness import fsio
        p = _mem_path()
        if p.exists():
            data = _mem_read()
            fsio.atomic_write_json(p, data)
            _MEM.update(mtime=p.stat().st_mtime_ns)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "core.modelcaps.clear_refused")


class RefusedView:
    """The agent's `_REFUSED` ({model: {fields}}), backed by learn_refused/refused so there is one record: the same
    mapping calls the agent always made (get, setdefault(...).add, [], in, clear), on the key endpoint."""

    @staticmethod
    def _base() -> str:
        try:
            from meshpool_harness import providers as PV
            return PV.key_base()
        except Exception:  # noqa: BLE001
            return ""

    def get(self, model, default=()):
        got = refused(self._base(), str(model))
        return got if got else default

    def __getitem__(self, model):
        got = refused(self._base(), str(model))
        if not got:
            raise KeyError(model)
        return got

    def __contains__(self, model) -> bool:
        return bool(refused(self._base(), str(model)))

    def setdefault(self, model, default=None):
        view, m = self, str(model)

        class _Marks(set):
            def add(self, f):
                learn_refused(view._base(), m, f)
                super().add(f)
        return _Marks(refused(self._base(), m))

    def __setitem__(self, model, fields) -> None:
        for f in fields:
            learn_refused(self._base(), str(model), f)

    def clear(self) -> None:
        clear_refused()


def learn_no_vision(base: str, model: str) -> None:
    _mem_mark(base, model, "no_vision")


def no_vision(base: str, model: str) -> bool:
    return _mem_get(base, model, "no_vision")


def vision_ok(base: str, model: str) -> bool:
    """Whether this model may be sent pictures: not one that refused them earlier, and not a family the hints table
    marks "vision": false. A model the table does not mention is tried (a refusal is remembered by no_vision)."""
    if no_vision(base, model):
        return False
    bare = _bare(model or "")
    for row in _hints():
        if "vision" in row and re.search(row["match"], bare, re.I):
            return bool(row["vision"])
    return True


def reset() -> None:
    with _LOCK:
        _CACHE.clear()
        _LEARNED.clear()
        _DISK["path"] = _DISK["mtime"] = None
    _MEM.update(path=None, mtime=None, data={})
    _FALLBACK.clear()
