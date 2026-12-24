"""A make_image call as a weak model sends it, made one the tool takes: another tool name (generate_image), misspelled or
wrongly typed arguments, a call written as text. Nothing is added that the model did not ask for: with no call there is none.

receive(agent, msg) is a small hook in agent/core.py, on each message of the model as it comes in."""
from __future__ import annotations

import ast
import difflib
import json
import re
import uuid
from pathlib import Path

from meshpool_harness.agent import make_image as MI
from meshpool_harness.agent import picture_rule as PR

_NAME = (r"(?:functions?[.:/])?(?:(?:generate|create|make|draw|edit|gen|new)_?(?:an?_|new_)?(?:image|picture|photo|"
         r"illustration|img|logo)s?|(?:image|picture|img|photo)_?(?:gen|generate|generation|generator|create|edit|make)|"
         r"text_?(?:to|2)_?image|dall-?_?e(?:[-_]?\d)?)(?:_tool)?")
_NAMES = re.compile(_NAME, re.I)
_KEYS = {"prompt": ("prompt", "description", "desc", "text", "subject", "query", "caption", "image_prompt", "instruction",
                    "instructions", "content", "image_description", "idea"),
         "image": ("image", "image_path", "input_image", "source", "source_image", "reference", "reference_image", "img", "photo",
                   "picture", "file", "image_file", "images", "input_path", "original", "image_url"),
         "n": ("n", "count", "num", "number", "num_images", "number_of_images", "versions", "variations", "quantity", "num_pictures",
               "amount", "image_count"),
         "size": ("size", "aspect_ratio", "aspect", "ratio", "dimensions", "resolution", "shape", "orientation", "format"),
         "background": ("background", "bg", "transparent", "transparency", "transparent_background"),
         "name": ("name", "filename", "file_name", "title", "output", "output_path", "save_as", "output_file", "destination")}
_KEY_OF = {k: want for want, ks in _KEYS.items() for k in ks}
_NUMBERS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}


def _count(v) -> int:
    """The `n` of a call: 3, 3.0, "3", "three", "3 versions"; 1 when it is none of these."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return max(int(v), 1)
    m = re.search(r"-?\d+", str(v))
    return max(int(m.group()), 1) if m else next((_NUMBERS[w] for w in re.findall(r"\w+", str(v).lower()) if w in _NUMBERS), 1)


def _text(v) -> str:
    if isinstance(v, dict):
        v = list(v.values())
    if isinstance(v, (list, tuple)):
        return ", ".join(x for x in map(_text, v) if x)
    if v is None or isinstance(v, bool):
        return ""
    s = str(v).strip()
    return "" if s.lower() in ("", "null", "none", "undefined", "n/a", "nil") else s


def _code(agent) -> bool:
    return getattr(agent, "profile", "") == "code"


def tidy_args(agent, raw) -> dict:
    """make_image's arguments as the tool takes them. What it does not take is left out, but for a style, which goes in
    the prompt."""
    raw = raw if isinstance(raw, dict) else {"prompt": raw} if isinstance(raw, str) else {}
    for k in ("arguments", "parameters", "args", "input", "params"):     # the arguments inside the arguments
        inner = raw.get(k)
        if isinstance(inner, dict) and len(raw) <= 2:
            raw = inner
            break
        if isinstance(inner, str) and inner.strip() and len(raw) == 1:
            raw = {"prompt": inner}
            break
    out: dict = {}
    style = []
    for key, v in sorted(raw.items(), key=lambda kv: kv[0] not in _KEYS):       # the right name wins over another one
        k = re.sub(r"[\s-]+", "_", re.sub(r"(?<=[a-z])(?=[A-Z])", "_", str(key))).lower()
        if k in ("style", "mood", "colors", "colours"):
            style += [_text(v)] if _text(v) else []
            continue
        if k == "path":                                    # the picture to change, or where to save the new one
            k = "image" if _text(v) and (Path(agent.ws.root) / _text(v)).is_file() else "name"
        want = _KEY_OF.get(k) or next((_KEY_OF[c] for c in difflib.get_close_matches(k, _KEY_OF, 1, 0.8)), None)
        if not want or out.get(want):
            continue
        s = _text(v)
        if want == "n":
            s = _count(v) if v is not None else ""
        elif want == "background":
            s = "transparent" if v is True else {"true": "transparent", "yes": "transparent", "false": "", "no": ""}.get(s.lower(), s)
        elif want == "size":
            s = f"{v[0]}x{v[1]}" if isinstance(v, (list, tuple)) and len(v) == 2 else \
                f"{v.get('width')}x{v.get('height')}" if isinstance(v, dict) else f"{s}x{s}" if s.isdigit() else s
        elif want == "image":
            s = _text(v[0] if isinstance(v, (list, tuple)) and v else v)
        elif want == "name":
            s = Path(s.replace("\\", "/")).name
        if s:
            out[want] = s
    if "size" not in out and raw.get("width") and raw.get("height"):
        out["size"] = f"{raw['width']}x{raw['height']}"
    if not out.get("prompt"):                              # a call with no prompt: the person's own words say what it shows
        words = PR.own(agent)
        if len(words) <= 1500 and (MI.asks(words, _code(agent)) or out.get("image") and words):
            out["prompt"] = words
    for s in style:
        if out.get("prompt") and s.lower() not in out["prompt"].lower():
            out["prompt"] += f". Style: {s}"
    return out


def _written(text: str) -> tuple[str, dict, str] | None:
    """(the words before it, the arguments, the tool's name) of a call at the end of a reply: make_image(prompt="a fox")."""
    s = str(text or "").strip()
    m = re.search(rf"(?is)(?:^|\n)[ \t]*(?:```\w*\s*\n?|`)?(?:print\()?({_NAME})\s*\((.*)\)\s*;?\s*`{{0,3}}\s*$", s)
    if not m:
        return None
    before, inner = s[:m.start()].strip(), m.group(2).strip()
    try:
        got = json.loads(inner, strict=False) if inner else {}
        return before, got if isinstance(got, dict) else {"prompt": got}, m.group(1)
    except ValueError:
        pass
    try:
        node = ast.parse(f"f({inner})", mode="eval").body
        args = {k.arg: ast.literal_eval(k.value) for k in node.keywords if k.arg}
        if node.args:
            first = ast.literal_eval(node.args[0])
            args = {**first, **args} if isinstance(first, dict) else {"prompt": first, **args}
        return before, args, m.group(1)
    except (ValueError, SyntaxError, AttributeError, TypeError, MemoryError, RecursionError):
        return None


def _meant(agent, name: str) -> bool:
    """A call written as text is one the model meant to make, not an example in an answer about code: the message asks for a
    picture, or the tool's own name is used in a chat that has one to change."""
    return MI.asks(PR.own(agent), _code(agent)) or name == MI.NAME and not _code(agent) and \
        bool(MI._attached(agent) or MI.in_chat(agent.messages)) and MI.NAME not in PR.own(agent)


def receive(agent, msg: dict) -> bool:
    """The model's message as it came in. True when its text became a call: what was streamed of it is dropped."""
    try:
        return _receive(agent, msg)
    except Exception as e:  # noqa: BLE001 - the message is then taken as it is
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "agent.picture_call.receive")
        return False


def _receive(agent, msg: dict) -> bool:
    finish, names, c = getattr(agent, "_finish", None), agent._tool_names(), MI._count(agent)
    calls = msg.get("tool_calls") or []
    if any(isinstance(x, dict) and (x.get("function") or {}).get("name") == MI.NAME for x in calls):
        c["called"] = True                                 # also when it is not offered now: the call fails and is said
    if MI.NAME not in names or msg.get("refusal") or finish in ("content_filter", "refusal"):
        return False
    for call in calls:
        f = call.get("function") if isinstance(call, dict) else None
        name = str((f or {}).get("name") or "")
        if name != MI.NAME and (name in names or not _NAMES.fullmatch(name)
                                or getattr(agent, "mcp", None) and agent.mcp.has(name)):
            continue
        c["called"] = True
        raw = f.get("arguments")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw or "{}", strict=False)
            except ValueError:
                from meshpool_harness.core import wire
                raw = wire.repair_arguments(raw)
                if raw is None:                            # past repair: the person's own words, when they are an ask
                    raw = {}
                    if finish == "length" or not tidy_args(agent, raw).get("prompt"):
                        continue
        f["name"], f["arguments"] = MI.NAME, json.dumps(tidy_args(agent, raw), ensure_ascii=False)
    got = _written(str(msg.get("content") or "")) if not calls and finish != "length" else None
    if not got or not _meant(agent, got[2]):
        return False
    c["called"] = True
    msg["content"] = got[0]
    msg["tool_calls"] = [{"id": "call_pic_" + uuid.uuid4().hex[:8], "type": "function",
                          "function": {"name": MI.NAME, "arguments": json.dumps(tidy_args(agent, got[1]), ensure_ascii=False)}}]
    return True
