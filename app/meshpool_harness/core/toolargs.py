"""A tool call's arguments, put in the types the tool declares, once, where the call arrives (0.0.52).

A model sends "3" for 3, one path for a list of paths, null for an argument it leaves out, or a list where text belongs.
Each tool met those by itself, and the first that did not expect one failed with "'list' object has no attribute
'strip'", which tells the model nothing. fit_arguments() turns what is unmistakable into the declared type and answers
anything else with a sentence that names the argument, before the tool runs. Arguments of the right type are never
changed."""
from __future__ import annotations

import json
import math

from .reply import whole

WANT = {"string": "text", "integer": "a whole number", "number": "a number", "boolean": "true or false",
        "array": "a list", "object": "an object", "value": "a number, text, or true or false"}
JSON_TEXT = ("spec",)              # text arguments that hold JSON: a model may send the object itself


class Misfit(ValueError):
    """An argument that cannot be read as its type; the message names it."""


def got(v) -> str:
    """What a value is, in words, for a message to the model."""
    if isinstance(v, float) and not math.isfinite(v):
        return "not a finite number"
    kind = {"bool": "true or false", "NoneType": "nothing (null)", "int": "a number", "float": "a number",
            "list": "a list", "dict": "an object"}.get(type(v).__name__)
    if kind:
        return kind
    return f"the text {v[:40]!r}" if isinstance(v, str) else type(v).__name__


def fit_value(v, schema: dict, name: str):
    """v in the type `schema` declares ("value": any one number, text or true/false), or Misfit naming it."""
    from .tools import coerce_arg
    t = schema.get("type") if isinstance(schema, dict) else None
    if t not in WANT:
        return whole(v)                                    # any type, or a schema this does not know: the tool's own
    if t == "string":
        if isinstance(v, (dict, list)) and name in JSON_TEXT:
            v = json.dumps(v, ensure_ascii=False)
        elif isinstance(v, list) and v and all(_number(x) for x in v):       # pages [1, 3] for "1,3"
            v = ",".join(map(str, v))
        elif isinstance(v, list) and len(v) == 1 and isinstance(v[0], str):
            v = v[0]
        elif _number(v):
            v = str(v)
    elif t == "array":
        v = coerce_arg(v, t)
        if isinstance(v, (str, dict)) or _number(v):       # one item where a list of them belongs
            v = [v] if v != "" and v != {} else []
    elif t != "value":
        v = coerce_arg(v, t)
    ok = {"string": isinstance(v, str), "integer": _number(v) and isinstance(v, int), "number": _number(v),
          "boolean": isinstance(v, bool), "array": isinstance(v, list), "object": isinstance(v, dict),
          "value": isinstance(v, (str, bool)) or _number(v)}[t]
    if not ok:
        raise Misfit(f"`{name}` must be {WANT[t]}, but it was {got(v)}")
    if t in ("integer", "number") and abs(v) >= 1e18:
        raise Misfit(f"`{name}` is too large a number")
    if t == "array" and isinstance(schema.get("items"), dict):
        return [fit_value(x, schema["items"], f"{name}[{i}]") for i, x in enumerate(v) if x is not None]
    if t == "object" and isinstance(schema.get("properties"), dict):
        return fit_object(v, schema, f"{name}.")
    return whole(v)


def fit_object(v: dict, schema: dict, prefix: str = "") -> dict:
    """An object's fields in their declared types; a null field that is not required is one that was left out."""
    props = schema.get("properties") or {}
    out = {}
    for k, e in v.items():
        if e is None and k in props and k not in (schema.get("required") or ()) and "value" != props[k].get("type"):
            continue
        out[k] = fit_value(e, props.get(k) or {}, prefix + str(k))
    return out


def fit_arguments(name: str, args: dict, schema: dict) -> tuple[dict, str]:
    """(the arguments, "") or (the arguments, what is wrong in one plain sentence). A required argument that is null is
    dropped here, so the tool's own "missing argument" answer names it."""
    props = schema.get("properties") or {}
    try:
        given = {k: v for k, v in args.items() if v is not None or k not in props or not _typed(props[k])}
        return fit_object(given, {"properties": props}), ""
    except Misfit as e:
        arg = str(e).split("`")[1]
        return args, f"{name}: {e}. Send the call again with a valid `{arg}`."
    except RecursionError:
        return args, f"{name}: the arguments are nested too deep to read. Send the call again with a flat object."


_WORDS = {"q", "query", "question", "search", "search_query", "text", "topic", "keywords", "keyword", "words", "terms", "input"}


def only_words(args: dict, name: str, props: dict) -> dict:
    """The arguments of a tool that needs one text, `name`: a model that sends it under another name ("q", "keywords"), as
    a list of words or inside an object means the same thing. Refused, a weak model sends the same call again."""
    def text(v) -> str:
        if isinstance(v, dict):
            v = [x for x in v.values() if isinstance(x, (str, list))]
        if isinstance(v, list):
            return " ".join(t for x in v if (t := text(x)))
        return v.strip() if isinstance(v, str) else ""
    said = text(args.get(name))
    if not said:
        other = [k for k in args if k not in props and not k.startswith("_") and text(args[k])]
        k = next((k for k in other if k.lower() in _WORDS), next(iter(other), None))
        if k is None:
            return args
        said = text(args[k])
        args = {n: v for n, v in args.items() if n != k}
    return {**args, name: said}


def _typed(p) -> bool:
    return isinstance(p, dict) and p.get("type") in WANT


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
