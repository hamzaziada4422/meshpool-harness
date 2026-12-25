"""What a tool call means, however a model wrote it (INTENT): the tool under another spelling, the arguments as almost
JSON, under other names or inside a wrapper. Weak, small and badly served models make these slips all day; a call with
one plain meaning runs, and only a call that could mean two things goes back to the model.

A backslash that escapes nothing ("C:\\Users", "\\alpha", "\\d+") says that the writer did not escape: when the same text
also has \\n, \\t and the like, "\\new" is a folder as well as a line break, so that call goes back (`slashes`).

Nothing here decides whether a call may run: the names and arguments are put right first, then every permission, guard
and schema check sees the call that will really run. Text that stops part-way is never completed after a reply that hit
its output limit (`finished` says that it ended by itself)."""
from __future__ import annotations

import ast
import json
import re

WHOLE = ("stop", "tool_calls", "function_call", "tool_use", "end_turn")      # finish reasons of a reply that ended by itself


# ---------- almost JSON -----------------------------------------------------------------------------------------------
_WORDS = {"true": True, "false": False, "null": None, "none": None, "undefined": None}
_WS = re.compile(r"(?:\s+|//[^\n]*|#[^\n]*|/\*.*?\*/)*", re.S)
_KEY = re.compile(r"[A-Za-z_$][\w$-]*")
_NUM = re.compile(r"[-+]?(?:\d[\d_]*\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_ESC = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "0": "\0"}
_SLASH = re.compile(r"\\(u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.)", re.S)


def slashes(text: str) -> tuple:
    """(escapes nothing, unsure) of the backslashes in almost-JSON. Unsure: some escape nothing, so the writer did not
    escape, and others would turn into a line break, a tab or another sign. C:\\Users\\new\\table is a path, not three lines (INTENT review:
    write_file wrote it with a line break and a tab in it, and said that it was done)."""
    seen = [m.group(1) for m in _SLASH.finditer(text)]
    python = re.match(r"\s*[\[{]\s*'", text) is not None                # Python's own spelling has \x41 and \0
    signs = [e for e in seen if e in "\\bfnrt0" or e[1:]]                 # \u0041 and \x41 have more than one letter
    odd = [e for e in seen if e not in "\"'`/\n\\bfnrt" and not (e[0] == "u" and e[1:]) and not (python and e in signs)]
    return bool(odd), bool(odd and signs)


class _Loose:
    """A reader for JSON as people and models write it: 'single' or `back` quotes, bare keys, comments, a comma before
    a closer, True/None. `close`: closing brackets missing at the very end are added (never the end of a string)."""

    def __init__(self, text: str, close: bool = False):
        self.s, self.close = text, close

    def ws(self, i):
        return _WS.match(self.s, i).end()

    def fail(self, i):
        raise ValueError(f"not readable at char {i}")

    def value(self, i, depth=0):
        i = self.ws(i)
        if i >= len(self.s) or depth > 60:
            self.fail(i)
        ch = self.s[i]
        if ch in "{[":
            return self.group(i, depth)
        if ch in "\"'`":
            return self.text(i)
        m = _NUM.match(self.s, i)
        if m:
            t = m.group().replace("_", "")
            return (float(t) if re.search(r"[.eE]", t) else int(t)), m.end()
        m = _KEY.match(self.s, i)
        if m and m.group().lower() in _WORDS:
            return _WORDS[m.group().lower()], m.end()
        self.fail(i)

    def text(self, i):
        q, out = self.s[i], []
        i += 1
        while i < len(self.s):
            ch = self.s[i]
            if ch == q:
                return "".join(out), i + 1
            if ch == "\\" and i + 1 < len(self.s):
                e = self.s[i + 1]
                m = re.compile(r"u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2})").match(self.s, i + 1)
                if m:
                    out.append(chr(int(m.group(1) or m.group(2), 16)))
                    i = m.end()
                    continue
                out.append(_ESC.get(e, "" if e == "\n" else e if e in "\"'`\\/" else "\\" + e))
                i += 2
                continue
            out.append(ch)
            i += 1
        self.fail(i)

    def group(self, i, depth):
        obj = self.s[i] == "{"
        out, end = ({} if obj else []), "}" if obj else "]"
        i, need = i + 1, False                    # need: a comma came, or nothing yet, so a value may follow
        while True:
            i = self.ws(i)
            if i >= len(self.s):
                if self.close and out and not need:
                    return out, i
                self.fail(i)
            if self.s[i] == end:
                return out, i + 1
            if out and not need:
                self.fail(i)
            if obj:
                if self.s[i] in "\"'`":
                    k, i = self.text(i)
                else:
                    m = _KEY.match(self.s, i)
                    if not m:
                        self.fail(i)
                    k, i = m.group(), m.end()
                i = self.ws(i)
                if self.s[i:i + 1] not in (":", "="):
                    self.fail(i)
                out[k], i = self.value(i + 1, depth + 1)
            else:
                v, i = self.value(i, depth + 1)
                out.append(v)
            i = self.ws(i)
            need = self.s[i:i + 1] == ","
            i += need


def read(text: str, i: int = 0, close: bool = False):
    """(value, end) of the almost-JSON value that starts at text[i]; ValueError when it has no one reading."""
    r = _Loose(text, close)
    try:
        v, end = r.value(i)
    except (RecursionError, OverflowError) as e:
        raise ValueError(str(e)) from None
    if slashes(text[i:end])[1]:
        raise ValueError("the backslashes have two readings")
    return v, end


def _read_all(text: str, close: bool = False):
    v, end = read(text, 0, close)
    if text[_WS.match(text, end).end():].strip():
        raise ValueError("more text after the value")
    return v


# ---------- arguments -------------------------------------------------------------------------------------------------
_IN = ("arguments", "parameters", "args", "params", "input", "kwargs")          # where a wrapper holds the arguments
_WRAP = {"name", "tool", "tool_name", "function", "type", "id", *_IN}
_SAME = tuple(map(frozenset, (
    ("cmd", "command", "commands", "script", "shellcommand", "bashcommand", "commandline", "code"),
    ("path", "file", "filename", "filepath", "targetfile", "absolutepath", "documentpath"),
    ("content", "contents", "text", "body", "filetext", "filecontent"),
    ("query", "q", "search", "searchquery", "question", "keywords"),
    ("url", "link", "uri", "href", "website"),
    ("workdir", "cwd", "dir", "directory", "workingdirectory", "workingdir"),
    ("oldstring", "oldstr", "oldtext", "old", "find"),
    ("newstring", "newstr", "newtext", "new", "replace", "replacement"))))
# words about the call, not part of it: a tool that has no place for them loses nothing without them
_ASIDE = frozenset(("description", "explanation", "reason", "reasoning", "thought", "thoughts", "justification",
                    "comment", "purpose", "note"))
_ASIDE_RUN = frozenset(("timeout", "timeouts", "timeoutms", "timeoutseconds", "timeoutsec", "isbackground",
                        "runinbackground", "background"))


def _key(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _named(k: str, free: list) -> str:
    """The one argument in `free` that `k` is another name for, or ""."""
    n = _key(k)
    hit = [p for p in free if _key(p) == n]
    if not hit:
        grp = next((g for g in _SAME if n in g), ())
        hit = [p for p in free if _key(p) in grp]
    return hit[0] if len(hit) == 1 else ""


def _fits(v, p: dict) -> bool:
    t = p.get("type") if isinstance(p, dict) else None
    return {"string": isinstance(v, str), "array": isinstance(v, (list, str)), "object": isinstance(v, dict),
            "boolean": isinstance(v, bool), "integer": isinstance(v, (int, float)), "number": isinstance(v, (int, float)),
            }.get(t, False)


def _unwrap(args: dict, props: dict) -> dict:
    """The arguments inside a wrapper: {"arguments": {...}}, {"name": tool, "parameters": {...}}, "input": "{...}"."""
    for _ in range(3):
        k = next((k for k in _IN if k in args and (props.get(k) or {}).get("type") != "object"), None)
        inner = args.get(k)
        if isinstance(inner, str) and inner.lstrip()[:1] == "{" and k not in props:
            try:
                inner = _read_all(inner)
            except ValueError:
                return args
        if not isinstance(inner, dict) or not set(args) <= _WRAP:
            return args
        args = inner
    return args


def fit(args: dict, schema: dict) -> dict:
    """The arguments under the names the tool declares. An argument that could be two of them, or that would be lost,
    stays as it was, so the tool's own check names it."""
    props = (schema or {}).get("properties")
    if not isinstance(props, dict) or not props or not isinstance(args, dict):
        return args
    if all(k in props for k in args) and all(k in args for k in schema.get("required") or ()):
        return args
    args = _unwrap(args, props)
    out = {k: v for k, v in args.items() if k in props}
    left = []
    for k in args:
        if k in props:
            continue
        p = _named(k, [q for q in props if q not in out])
        if p:
            out[p] = args[k]
        else:
            left.append(k)
    runs = any(_key(p) in _SAME[0] for p in props)
    aside = [k for k in left if _key(k) in _ASIDE or runs and _key(k) in _ASIDE_RUN or args[k] is None]
    rest = [k for k in left if k not in aside]
    gone = [q for q in schema.get("required") or () if q not in out]
    if len(gone) == 1 and len(rest) == 1 and _fits(args[rest[0]], props[gone[0]]) \
            and not (rest[0] in _IN and re.match(r"\s*\{\s*[\"'\\]", str(args[rest[0]]))):       # a wrapper that did not read
        out[gone[0]] = args[rest.pop()]                       # one thing given, one thing missing: it is that one
    for k in rest + ([] if schema.get("additionalProperties") is False else aside):
        out[k] = args[k]
    return out


def arguments(raw, schema: dict | None = None, finished: bool = False) -> dict | None:
    """The object that tool-call arguments mean, or None when they have no one reading. `finished`: the reply ended by
    itself, so closing brackets left out at the end are the model's slip, not a cut."""
    from .wire import repair_arguments
    if raw is None or isinstance(raw, dict):
        return raw or {}
    text = str(raw)
    got = None
    for _ in range(3):
        try:
            got = json.loads(text, strict=False)
        except ValueError:
            got = repair_arguments(text)
            if got is None:
                got = _almost(text, finished)
        if isinstance(got, str) and got.lstrip()[:1] in "{[":         # JSON written as a JSON string
            text = got
            continue
        break
    if isinstance(got, list) and len(got) == 1 and isinstance(got[0], dict):
        got = got[0]
    if isinstance(got, dict):
        return got
    one = _only_text(schema)                                     # bare text for a tool that takes one text
    said = got if isinstance(got, str) else text if got is None else None
    if finished and one and said and said.strip() and said.lstrip()[:1] not in "{[" and said.strip().lower() not in _WORDS:
        return {one: said}
    return None


def _almost(text: str, finished: bool):
    t = text.strip()
    m = re.match(r"```[\w-]*\s*\n?(.*?)\n?```\s*\Z", t, re.S)
    t = m.group(1).strip() if m else t
    odd, unsure = slashes(t)
    if t[:1] not in "{[" or unsure:
        return None
    try:
        v = None if odd else ast.literal_eval(t)                 # Python's own spelling, its escapes included
        if isinstance(v, (dict, list)):
            return v
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        pass
    try:
        return _read_all(t, close=finished)
    except ValueError:
        return None


def _only_text(schema) -> str:
    """The tool's one required argument when it is a text (or a command line), else ""."""
    need = (schema or {}).get("required") or []
    props = (schema or {}).get("properties") or {}
    if len(need) != 1:
        return ""
    t = (props.get(need[0]) or {}).get("type")
    return need[0] if t == "string" or t == "array" and _key(need[0]) in _SAME[0] else ""


# ---------- the tool's name -------------------------------------------------------------------------------------------
COMMAND_TOOLS = ("exec_command", "bash", "shell")                  # the tool that runs a command line, whichever is offered
_RUNS = {"bash", "sh", "zsh", "shell", "terminal", "console", "command", "commands", "cmd", "exec", "execute"}
_RUNS_TOO = _RUNS | {"run", "line", "tool", "local", "system", "in", "the", "script", "code"}
_SPACE = re.compile(r"^(?:functions?|tools?|default_api|api|recipient_name)\s*[.:/]\s*", re.I)


def _parts(name: str) -> list:
    return [w for w in re.split(r"[^a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()) if w]


def _short(name: str) -> str:
    return re.split(r"__|[.:/]", name)[-1]


def name_of(name, names) -> str:
    """The offered tool that `name` spells another way (functions.X, CamelCase, dashes, an office tool without its
    server, bash for the tool that runs commands), or "" when none or more than one is meant."""
    names = list(names)
    if name in names:
        return name
    n = _SPACE.sub("", str(name or "").strip().strip("`\"' ")).split("(")[0].strip()
    if not n:
        return ""
    for by in ((lambda x: _key(x)), None, (lambda x: _key(_short(x)))):
        if by is None:                              # before the short names: a connected server's own run_command is
            w = set(_parts(n))                      # another computer
            if w & _RUNS and w <= _RUNS_TOO:
                return next((t for t in COMMAND_TOOLS if t in names), "")
            continue
        hit = [x for x in names if by(x) == by(n)]
        if len(hit) == 1:
            return hit[0]
    return ""


class Names:
    """The offered names, and every other spelling of them (textcalls.recover asks `name in names`)."""

    def __init__(self, names):
        self.names = set(names or ())

    def __contains__(self, name):
        return isinstance(name, str) and (name in self.names or bool(name_of(name, self.names)))

    def __bool__(self):
        return bool(self.names)

    def real(self, name):
        return name_of(name, self.names) or name


# ---------- a call ----------------------------------------------------------------------------------------------------
def params_of(schemas) -> dict:
    """{tool name: its parameters} of a request's tool list."""
    out = {}
    for t in schemas or ():
        f = t.get("function") if isinstance(t, dict) else None
        if isinstance(f, dict) and f.get("name"):
            out[f["name"]] = f.get("parameters") if isinstance(f.get("parameters"), dict) else {}
    return out


def understand(name, raw, tools: dict, finished: bool = True) -> tuple:
    """(name, arguments as JSON text) of the call that is meant. Whatever has no one reading comes back as it was."""
    real = name_of(name, tools) or name
    schema = tools.get(real)
    if schema is None:
        return name, raw
    args = arguments(raw, schema, finished)
    if args is None:
        return real, raw
    new = fit(args, schema)
    if new is args and isinstance(raw, str):
        try:
            if json.loads(raw) == args:
                return real, raw                                 # nothing to put right: byte for byte what was sent
        except ValueError:
            pass
    return real, json.dumps(new, ensure_ascii=False)


def signature(name: str, schema: dict) -> str:
    """`exec_command {"cmd": "..."}`: the tool with the arguments it needs, ready to copy."""
    props = (schema or {}).get("properties") or {}
    need = (schema or {}).get("required") or []
    show = {"string": '"..."', "array": '["..."]', "object": "{...}", "integer": "1", "number": "1", "boolean": "true"}
    if name == "shell":                              # takes the command line as plain text too, which is easier to get right
        show["array"] = '"..."'
    return name + " {" + ", ".join(f'"{k}": ' + show.get((props.get(k) or {}).get("type"), '"..."') for k in need) + "}"


def unknown_tool(name: str, tools: dict) -> str:
    """The answer to a tool that does not exist: what there is, each with the arguments it needs, so the next call can
    be copied from it."""
    run = next((t for t in COMMAND_TOOLS if t in tools), "")
    out = f"unknown tool '{name}', so nothing ran. Available: " + ", ".join(signature(n, s) for n, s in tools.items()) + "."
    if run:
        out += f" Anything without a tool of its own, such as making or changing a file, is done with {run}."
    return out + " Call one of these now."
