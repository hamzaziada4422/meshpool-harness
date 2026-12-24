"""What a model answered, read once into the shape its caller asked for (0.0.52).

A model asked for JSON returns most of it right: one value is a number where an object belongs, a list is null, the
object stands inside prose or a list, the reply is empty or has no message at all. Each reader met those by itself, and
the first one that did not expect it ended the build. Here a reply is read once: `text_of` takes its text, `object_in`
its JSON object, `shaped` puts each field in the shape its caller declares. A value that has its shape is never changed,
and one that cannot be read as its shape is left out, which every reader takes as "not given".

A shape is TEXT, LINE (text that goes into a cell), NUM (a number, or text its reader takes one from), REAL (a number
only), FLAG or ANY, a list of one shape ([TEXT]), an object of named shapes ({"name": TEXT}; names
not listed keep their value), a mapping of any names to one shape ({"*": NUM}), or a function of the value."""
from __future__ import annotations

import json
import math
import re

TEXT, LINE, NUM, REAL, FLAG, ANY = "text", "line", "num", "real", "flag", "any"
_WORDS = ("text", "value", "name", "title", "label", "question", "id")
# Characters no file format takes: XML (Word, Excel, PowerPoint) refuses them, UTF-8 has no bytes for half a surrogate.
_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")
_CLEAN = re.compile(r"\s*[$€£]?\s*(-?(?:\d[\d,]*)(?:\.\d+)?|-?\.\d+)\s*(%|x|m|mm|mn|million|years?|yrs?)?\s*", re.I)
_LARGEST = 1e18                 # no figure of a model is larger; an infinity or 1e300 turns every formula into an error


def plain(s: str) -> str:
    """Text without the characters a file cannot hold. Two halves of one character, sent apart, are joined first."""
    if not _BAD.search(s):
        return s
    return _BAD.sub("", s.encode("utf-16", "surrogatepass").decode("utf-16", "ignore"))


_HALF = re.compile("[\ud800-\udfff]")


def whole(v):
    """A value whose text holds no half of a character: a lone one cannot be written to a file or sent to a model.
    Nothing else changes, and a value without one is returned as it is."""
    if isinstance(v, str):
        if not _HALF.search(v):
            return v
        return v.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    if isinstance(v, dict):
        return {whole(k): whole(e) for k, e in v.items()}
    if isinstance(v, list):
        return [whole(e) for e in v]
    return v


def clean_text(v):
    """A tool's argument without the characters no file can hold (plain), in its lists and objects too."""
    if isinstance(v, str):
        return plain(v)
    if isinstance(v, dict):
        return {clean_text(k): clean_text(e) for k, e in v.items()}
    if isinstance(v, list):
        return [clean_text(e) for e in v]
    return v


def turn_of(r) -> tuple[dict, dict]:
    """(message, usage) of a chat reply in the shape the agent loop reads: content is text, tool_calls a list of
    objects, usage numbers. A reply with no message is an empty one, which the loop answers by asking again. A part
    that has its shape is not changed."""
    m, u = message_of(r), r.get("usage") if isinstance(r, dict) else None
    m = dict(m)
    if m.get("content") is not None:
        m["content"] = whole(content_text(m["content"]))
    if not isinstance(m.get("reasoning_content"), (str, type(None))):
        m["reasoning_content"] = content_text(m["reasoning_content"])
    calls = m.get("tool_calls")
    if isinstance(calls, str):
        try:
            calls = json.loads(calls)
        except (ValueError, RecursionError):
            calls = None
    if isinstance(calls, dict):
        calls = [calls]
    if calls is not None or "tool_calls" in m:
        m["tool_calls"] = [c for c in calls if isinstance(c, dict)] if isinstance(calls, list) else None
    u = dict(u) if isinstance(u, dict) else {}
    for k in ("prompt_tokens", "completion_tokens", "prompt_cache_hit_tokens"):
        if k in u:
            u[k] = _tokens(u[k])
    d = u.get("prompt_tokens_details")
    if d is not None:
        u["prompt_tokens_details"] = dict(d, cached_tokens=_tokens(d.get("cached_tokens"))) if isinstance(d, dict) else {}
    return m, u


def _tokens(v) -> int:
    try:
        return max(0, int(v or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def message_of(r) -> dict:
    """The message of a chat reply; {} when the reply has none."""
    ch = r.get("choices") if isinstance(r, dict) else None
    first = ch[0] if isinstance(ch, list) and ch else None
    m = first.get("message") if isinstance(first, dict) else None
    return m if isinstance(m, dict) else {}


def content_text(c) -> str:
    """A message's content as text: some servers send a list of parts."""
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "".join(p if isinstance(p, str) else p["text"] for p in c
                       if isinstance(p, str) or isinstance(p, dict) and isinstance(p.get("text"), str))
    return ""


def text_of(r) -> str:
    return content_text(message_of(r).get("content"))


def object_in(txt) -> dict | None:
    """The JSON object in a reply's text, or None: read as it is, then with the slips models make put right, then the
    first whole object among other words."""
    from .wire import repair_arguments
    if not isinstance(txt, str) or "{" not in txt:
        return None
    cut = txt[txt.find("{"): txt.rfind("}") + 1]
    for read in (json.loads, repair_arguments, _first_object, _double_encoded):
        try:
            got = read(txt if read is _double_encoded else cut)
        except (ValueError, RecursionError, MemoryError):
            continue
        if isinstance(got, dict):
            return got
    return None


def _first_object(cut: str):
    dec, at = json.JSONDecoder(strict=False), cut.find("{")
    for _ in range(20):
        if at < 0:
            return None
        try:
            got = dec.raw_decode(cut, at)[0]
            if got:
                return got
        except ValueError:
            pass
        at = cut.find("{", at + 1)
        if at > 0 and cut[:at].rstrip()[-1:] in (":", ",", "["):     # inside an object that is not whole: not the answer
            return None
    return None


def _double_encoded(txt: str):
    got = json.loads(txt.strip())
    return json.loads(got) if isinstance(got, str) else None


def read(r, shape) -> dict | None:
    """The object of a chat reply in `shape`, or None when it has none."""
    got = object_in(text_of(r))
    return None if got is None else shaped(got, shape) or {}


def shaped(v, shape=ANY):
    """v in `shape`, or None when it cannot be read as that."""
    if callable(shape):
        return shape(v)
    if isinstance(shape, dict):
        return _object(v, shape)
    if isinstance(shape, list):
        return _list(v, shape[0])
    if shape == ANY:
        return _any(v)
    if shape in (TEXT, LINE):
        t = words(v)
        # a line goes into a cell: "=" in front would make it a formula, and one Excel cannot read damages the file
        return t if t is None or shape == TEXT or not t.lstrip().startswith("=") else t.lstrip("= \t\n")
    if shape == FLAG:
        return v if isinstance(v, bool) else {"true": True, "yes": True, "false": False, "no": False}.get(
            v.strip().lower()) if isinstance(v, str) else None
    n = _number(v)
    return n if shape == NUM or not isinstance(n, str) else real(n)


def real(s: str) -> float | None:
    """Text that is one number and at most its unit ("7%", "10 years", "$12.5m") as that number; None for any other."""
    m = _CLEAN.fullmatch(s.strip())
    if not m:
        return None
    n = float(m.group(1).replace(",", ""))
    return n / 100 if m.group(2) == "%" else n


def year(n: float | None, default: int) -> int:
    """A calendar year a model gave, or the default when it is none ("27", 0, 20270)."""
    return int(n) if n is not None and 1900 <= n <= 2200 else default


def item(*texts, **shapes):
    """The shape of an object a model often writes as its bare value: "Autodesk" for {"name": "Autodesk"}. The first
    name given takes the bare value."""
    first = texts[0] if texts else next(iter(shapes))
    want = dict({t: TEXT for t in texts}, **shapes)

    def read_item(v):
        if isinstance(v, list) and any(isinstance(e, dict) for e in v):
            v = next(e for e in v if isinstance(e, dict))
        if isinstance(v, dict):
            return _object(v, want)
        got = shaped(v, want[first])
        return None if got is None else {first: got}
    return read_item


def _any(v):
    if isinstance(v, str):
        return plain(v)
    if isinstance(v, dict):
        return {plain(str(k)): _any(e) for k, e in v.items()}
    if isinstance(v, list):
        return [_any(e) for e in v]
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, int) and not isinstance(v, bool) and abs(v) > 1e300:     # longer than any float: no reader can use it
        return None
    return v


def words(v) -> str | None:
    """A value as text; None when it says nothing."""
    if isinstance(v, str):
        return plain(v)
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return str(v) if abs(v) < _LARGEST else None
    if isinstance(v, dict):
        return next((w for k in _WORDS if (w := words(v.get(k)))), None)
    if isinstance(v, list):
        return ", ".join(w for e in v if (w := words(e))) or None
    return None


def _number(v):
    """A number, or text its reader takes a number from ("12%", "$4.2bn"); one inside a list or an object is taken out."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return v if abs(v) < _LARGEST else None         # false for NaN too
    if isinstance(v, str):
        return plain(v) if len(v) <= 200 and not re.search(r"\d{19}", v.replace(",", "")) else None
    if isinstance(v, list):
        return _number(v[0]) if len(v) == 1 else None
    return _number(v.get("value")) if isinstance(v, dict) else None


def _object(v, shape: dict):
    if isinstance(v, list):
        v = next((e for e in v if isinstance(e, dict)), None)
    if not isinstance(v, dict):
        return None
    every, out = shape.get("*"), {}
    for k, e in v.items():
        k = plain(str(k))
        s = shape.get(k, every)
        got = _any(e) if s is None else shaped(e, s)
        if got is not None or e is None:
            out[k] = got
    return out


def _list(v, shape):
    if v is None or isinstance(v, bool) or v == "" or v == {}:
        return None
    if isinstance(v, dict):                                # one item, or items under their names
        v = list(v.values()) if all(isinstance(e, (dict, list)) for e in v.values()) else [v]
    if not isinstance(v, list):
        v = [v]
    return [got for e in v if (got := shaped(e, shape)) is not None]


def ask(client, shape, budgets=(4000, 8000), **kw) -> dict:
    """The object a model answers with, in `shape`: asked once, and once more with a larger budget when the reply had
    no whole object (cut off, empty, only words) or the call failed. Raises RuntimeError with the last reason."""
    last = ""
    for n in budgets:
        try:
            got = read(client.chat(max_tokens=n, **kw), shape)
            if got is not None:
                return got
            last = "no complete JSON in the reply"
        except Exception as e:  # noqa: BLE001 - asked again; the last reason is raised below
            last = f"{type(e).__name__}: {e}"
    raise RuntimeError(last)


def ask_figures(client, shape, names, optional=(), number=None, budgets=(4000, 8000), messages=(), **kw) -> dict:
    """ask() for an object with {"inputs": {name: {"value": number}}}. When a name is missing or its value is no number,
    the model is asked once more for the whole answer with those names said, and only they are taken from it: one bad
    value must not cost the workbook. What is still missing is the caller's to report."""
    got = ask(client, shape, budgets, messages=list(messages), **kw)

    def lacking(d):
        have = d.get("inputs") or {}
        return [n for n in names if n not in optional and number((have.get(n) or {}).get("value")) is None]
    gone = lacking(got)
    if gone:
        say = ("Your answer had no usable number for: " + ", ".join(gone) + ". Return the whole JSON again with a number "
               "as the \"value\" of each input.")
        try:
            more = ask(client, shape, budgets[-1:], messages=[*messages, {"role": "user", "content": say}], **kw)
        except RuntimeError:
            return got
        have, new = dict(got.get("inputs") or {}), more.get("inputs") or {}
        have.update({n: new[n] for n in gone if new.get(n)})
        got["inputs"] = have
    return got
