"""Recover tool calls that a model wrote as text in `content` (local / OpenAI-compatible servers, DeepSeek DSML, and
Claude-style `<invoke name="..."><parameter name="...">` XML).

`recover(msg, tool_names)` turns them into `msg["tool_calls"]` only when every call names a tool offered in this
request; prose around tagged calls stays as content. Never raises."""
from __future__ import annotations

import ast
import itertools
import json
import re
import uuid

from . import callfix

_counter = itertools.count(1)
_THINK = re.compile(r"<think>.*?(?:</think>|\Z)", re.S | re.I)
_TC_BLOCK = re.compile(r"<tool_call>(.*?)(?:</tool_call>|\Z)", re.S | re.I)
_FUNC_BLOCK = re.compile(r"<function=([^>\s]+)\s*>(.*?)(?:</function>|\Z)", re.S | re.I)
_PARAM = re.compile(r"<parameter=([^>\s]+)\s*>(.*?)(?:</parameter>|(?=<parameter=)|\Z)", re.S | re.I)
# DeepSeek DSML (V4: <｜DSML｜tool_calls>; V4.1: <｜DSML｜ calls>, a space before the tag name; an ASCII "|" variant
# also occurs on the wire). Gateways sometimes return it as plain content instead of structured tool_calls.
_D = r"<\s*[｜|]\s*DSML\s*[｜|]\s*"
_DE = r"<\s*/\s*[｜|]\s*DSML\s*[｜|]\s*"
_DSML_WRAP = re.compile(_D + r"(?:tool_)?calls\s*>(.*?)(?:" + _DE + r"(?:tool_)?calls\s*>|\Z)", re.S)
_DSML_INVOKE = re.compile(_D + r'invoke\s+name\s*=\s*"([^"]+)"\s*>(.*?)(?:' + _DE + r"invoke\s*>|(?=" + _D + r"invoke\b)|\Z)",
                          re.S)
_DSML_PARAM = re.compile(_D + r'parameter\s+name\s*=\s*"([^"]+)"(?:\s+string\s*=\s*"(true|false)")?\s*>(.*?)(?:'
                         + _DE + r"parameter\s*>|(?=" + _D + r"parameter\b)|(?=" + _DE + r"invoke)|\Z)", re.S)
_DSML_ANY = re.compile(r"[｜|]\s*DSML\s*[｜|]")
_EOS = re.compile(r"<[｜|]end▁of▁sentence[｜|]>")
# Claude-style calls written as text: <invoke name="x"><parameter name="k">v</parameter></invoke>, bare or inside a
# <function_calls> or <tool_calls> wrapper, with an optional "prefix:" on each tag name.
_XN = r"(?:[A-Za-z_][\w.-]*:)?"
_XML_WRAP = re.compile(r"<\s*" + _XN + r"(function_calls|tool_calls)\s*>(.*?)(?:<\s*/\s*" + _XN + r"\1\s*>|\Z)",
                       re.S | re.I)
_XML_WRAP_END = re.compile(r"<\s*/\s*" + _XN + r"(?:function_calls|tool_calls)\s*>", re.I)
_XML_INVOKE = re.compile(r"<\s*" + _XN + r"invoke\s+name\s*=\s*[\"']([^\"']+)[\"']\s*>(.*?)(?:<\s*/\s*" + _XN
                         + r"invoke\s*>|(?=<\s*" + _XN + r"invoke\b)|(?=<\s*/\s*" + _XN
                         + r"(?:function_calls|tool_calls)\s*>)|\Z)", re.S | re.I)
_XML_PARAM = re.compile(r"<\s*" + _XN + r"parameter\s+name\s*=\s*[\"']([^\"']+)[\"']\s*>(.*?)(?:<\s*/\s*" + _XN
                        + r"parameter\s*>|(?=<\s*" + _XN + r"parameter\b)|(?=<\s*/\s*" + _XN + r"invoke)|\Z)",
                        re.S | re.I)
_XML_PARAM_END = re.compile(r"<\s*/\s*" + _XN + r"parameter\s*>\s*\Z", re.I)
_NAME_KEYS = ("name", "tool", "tool_name", "function")
_ARG_KEYS = ("arguments", "parameters", "args", "input")


def _mask_think(text: str) -> str:
    """Same length as text, with <think> blocks blanked out, so offsets found in it map back to the original."""
    return _THINK.sub(lambda m: " " * len(m.group(0)), text)


def _decode_at(text: str, i: int):
    """(value, end) of the JSON value starting at text[i], or None."""
    try:
        return json.JSONDecoder(strict=False).raw_decode(text, i)    # a raw newline inside a string is still the call
    except ValueError:
        try:
            return callfix.read(text, i)                             # {'name': 'x'}, a comment, a bare key
        except ValueError:
            return None


def _as_args(v):
    if v is None:
        return {}
    if isinstance(v, str):
        if not v.strip():
            return {}
        return callfix.arguments(v)
    return v if isinstance(v, dict) else None


def _call_from_obj(o, names, need_args: bool = False):
    """Normalize one JSON object to (name, args dict) or None; None also when the name is not offered, and with
    need_args when it has no arguments key (a JSON object with a "name" is not a call by itself)."""
    if not isinstance(o, dict):
        return None
    if o.get("type") == "function" and isinstance(o.get("function"), dict):
        o = o["function"]
    name = None
    for k in _NAME_KEYS:
        v = o.get(k)
        if isinstance(v, dict) and k == "function":      # {"function": {"name":..,"arguments":..}}
            o = v
            name = v.get("name")
            break
        if isinstance(v, str):
            name = v
            break
    if not isinstance(name, str) or name not in names:
        return None
    args = {}
    for k in _ARG_KEYS:
        if k in o:
            args = _as_args(o[k])
            break
    else:
        if need_args:
            return None
    if args is None:
        return None
    return name, args


def _calls_from_value(v, names, need_args: bool = False):
    """List of (name, args) for a JSON value that is a call, a list of calls or {"tool_calls": [...]}; None if any
    element is not an acceptable call."""
    if isinstance(v, dict) and isinstance(v.get("tool_calls"), list):
        v = v["tool_calls"]
    items = v if isinstance(v, list) else [v]
    if not items:
        return None
    out = []
    for it in items:
        c = _call_from_obj(it, names, need_args)
        if c is None:
            return None
        out.append(c)
    return out


def _make(calls, names):
    out = []
    for name, args in calls:
        name = names.real(name)
        out.append({"id": f"call_txt_{next(_counter)}_{uuid.uuid4().hex[:6]}", "type": "function",
                    "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}})
    return out


def _param_value(raw: str):
    s = raw.strip()
    try:
        return json.loads(s)
    except ValueError:
        return s


def _function_block(name, body, names):
    """(name, args) for the body of `<function=name>…</function>`: a JSON object, or <parameter=k>v</parameter>."""
    if name not in names:
        return None
    b = body.strip()
    if not b:
        return name, {}
    if b.startswith("{"):
        d = _decode_at(b, 0)
        if d and isinstance(d[0], dict) and not b[d[1]:].strip():
            return name, d[0]
        return None
    params = _PARAM.findall(b)
    if params and not _PARAM.sub("", b).strip():
        return name, {k: _param_value(v) for k, v in params}
    return None


def _dsml_invokes(body: str, names):
    """[(name, args)] for the DSML invoke blocks in body, or None when one names an unknown tool or nothing parses.
    string="true" (the default) keeps a value verbatim; string="false" is JSON (raw text when it does not parse)."""
    out = []
    for m in _DSML_INVOKE.finditer(body):
        name = m.group(1).strip().split("::")[-1]          # V4.1 namespaces: "search::lookup" -> "lookup"
        if name not in names:
            return None
        args = {}
        for k, is_str, v in _DSML_PARAM.findall(m.group(2)):
            if is_str == "false":
                try:
                    args[k] = json.loads(v.strip())
                except ValueError:
                    args[k] = v
            else:
                args[k] = v[1:] if v.startswith("\n") else v   # the value starts right after ">" by the spec
        out.append((name, args))
    return out or None


def _xml_invokes(body: str, names):
    """[(name, args)] for the XML invoke blocks in body, or None when one names a tool not offered or nothing parses.
    A value that is JSON (a number, list, object) is decoded; any other value is kept as written, less the newline
    right after the opening tag and right before the closing one."""
    out = []
    for m in _XML_INVOKE.finditer(body):
        name = m.group(1).strip()
        if name not in names:
            return None
        inner = m.group(2)
        params = _XML_PARAM.findall(inner)
        if params and m.end() == len(body) == m.end(2) and not _XML_PARAM_END.search(inner):
            return None                                   # the text stops inside a value: half a command is not run
        if _XML_PARAM.sub("", inner).strip():             # loose text inside the invoke: not a call
            return None
        args = {}
        for k, v in params:
            try:
                args[k] = json.loads(v.strip())
            except ValueError:
                v = v[1:] if v.startswith("\n") else v
                args[k] = v[:-1] if v.endswith("\n") else v
        out.append((name, args))
    return out or None


def _tagged_blocks(text: str, names):
    """Find calls in formats a-d. Returns (calls, spans) or None if nothing found / an unknown name appears."""
    masked = _mask_think(text)
    calls, spans = [], []
    # DeepSeek DSML: a <｜DSML｜tool_calls> (or "｜DSML｜ calls") wrapper around invoke blocks, or bare invoke blocks
    if _DSML_ANY.search(masked):
        wraps = list(_DSML_WRAP.finditer(masked))
        for m in wraps:
            got = _dsml_invokes(text[m.start(1):m.end(1)], names)
            if not got:
                return None
            calls += got
            spans.append((m.start(), m.end()))
        if not wraps:
            inv = list(_DSML_INVOKE.finditer(masked))
            got = _dsml_invokes(text[inv[0].start():inv[-1].end()], names) if inv else None
            if not got:
                return None
            calls += got
            spans.append((inv[0].start(), inv[-1].end()))
        for m in _EOS.finditer(masked):
            spans.append((m.start(), m.end()))
        return calls, spans
    # Claude-style XML: <function_calls> / <tool_calls> wrappers around invoke blocks, or bare invoke blocks
    if _XML_INVOKE.search(masked):
        found = []
        for m in _XML_WRAP.finditer(masked):
            got = _xml_invokes(text[m.start(2):m.end(2)], names)
            if not got:
                return None
            found.append((m.start(), m.end(), got))
        for m in _XML_INVOKE.finditer(masked):
            if any(a <= m.start() < b for a, b, _ in found):
                continue
            got = _xml_invokes(text[m.start():m.end()], names)
            if not got:
                return None
            found.append((m.start(), m.end(), got))
        found.sort(key=lambda x: x[0])
        return [c for _, _, got in found for c in got], [(a, b) for a, b, _ in found]
    # <tool_call> ... </tool_call>, whose body is JSON or a <function=...> block
    for m in _TC_BLOCK.finditer(masked):
        body = text[m.start(1):m.end(1)].strip()
        got = None
        if body.startswith("<function="):
            fm = _FUNC_BLOCK.fullmatch(body) or _FUNC_BLOCK.match(body)
            if fm:
                c = _function_block(fm.group(1), fm.group(2), names)
                got = [c] if c else None
        else:
            if body.startswith("{") or body.startswith("["):
                d = _decode_at(body, 0)
                if d and not body[d[1]:].strip():
                    got = _calls_from_value(d[0], names)
        if not got:
            return None
        calls += got
        spans.append((m.start(), m.end()))
    # bare <function=X>…</function> outside any <tool_call>
    for m in _FUNC_BLOCK.finditer(masked):
        if any(a <= m.start() < b for a, b in spans):
            continue
        closed = text[m.start():m.end()].lower().endswith("</function>")
        c = _function_block(m.group(1), text[m.start(2):m.end(2)], names) if (closed or m.group(2).strip()) else None
        if not c:
            return None
        calls.append(c)
        spans.append((m.start(), m.end()))
    # <|python_tag|>{...}; {...}
    for m in re.finditer(r"<\|python_tag\|>", masked):
        if any(a <= m.start() < b for a, b in spans):
            continue
        i, end, found = m.end(), m.end(), []
        while True:
            while i < len(text) and text[i] in " \t\r\n;":
                i += 1
            if i >= len(text) or text[i] != "{":
                break
            d = _decode_at(text, i)
            if not d:
                return None
            c = _call_from_obj(d[0], names)
            if c is None:
                return None
            found.append(c)
            i = end = d[1]
        if not found:
            return None
        calls += found
        spans.append((m.start(), end))
    # [TOOL_CALLS][...]  or  [TOOL_CALLS]name[ARGS]{...}
    for m in re.finditer(r"\[TOOL_CALLS\]", masked):
        if any(a <= m.start() < b for a, b in spans):
            continue
        i = m.end()
        while i < len(text) and text[i] in " \t\r\n":
            i += 1
        am = re.compile(r"([A-Za-z0-9_.\-]+)\s*\[ARGS\]\s*").match(text, i)
        if am:
            d = _decode_at(text, am.end())
            if not d or not isinstance(d[0], dict) or am.group(1) not in names:
                return None
            calls.append((am.group(1), d[0]))
            spans.append((m.start(), d[1]))
            continue
        if i < len(text) and text[i] in "[{":
            d = _decode_at(text, i)
            got = _calls_from_value(d[0], names) if d else None
            if not got:
                return None
            calls += got
            spans.append((m.start(), d[1]))
            continue
        return None
    if not calls:
        return None
    return calls, spans


def _whole_json(text: str, names, need_args: bool = False):
    s = text.strip()
    fm = re.fullmatch(r"```[A-Za-z]*\s*\n?(.*?)\n?\s*```", s, re.S)
    if fm:
        s = fm.group(1).strip()
    if not s or s[0] not in "[{":
        return None
    try:
        v = json.loads(s, strict=False)
    except ValueError:
        d = _decode_at(s, 0) if len(s) < 200_000 else None
        if not d or s[d[1]:].strip():
            return None
        v = d[0]
    return _calls_from_value(v, names, need_args)


_LONE_TAG = re.compile(r"(?:\A|\n)[ \t]*</?[A-Za-z_][\w:.-]*/?>[ \t]*\Z")


_JSON_START = re.compile(r"(?:\A|\n)[ \t]*(?:```[A-Za-z]*[ \t]*\n[ \t]*)?(?=[\[{])")
_WS_END = re.compile(r"\s*\Z")
# What a JSON object or array starts with: "{" then a key or "}", "[" then a value or "]". A line "{ thinking" or
# "[link](url)" is not tried at all.
_JSON_HEAD = re.compile(r"\{\s*[\"}]|\[\s*[\[{\"\]\d\-tfn]")
# Values that do not read, tried before giving up: each failed read costs time in proportion to its offset (the error
# counts the lines before it), so 2 MB of '{"a' lines would be quadratic.
_FAILED_TRIES = 64


def _trailing_json(text: str, names, need_args: bool = False):
    """(calls, prose) when the text ends with a JSON call after some words ("I'll commit only those files." then
    {"tool_calls": [{"name": "exec_command", "arguments": {...}}]}): the words stay as narration, the call runs. The
    object must name an offered tool and end the text (a closing code fence may follow). Persona run, Omar 0.0.19: the
    reply was the raw call, and no commit was made.

    Linear in the text: a value that reads but ends before the text does is skipped whole, and so is a broken one up
    to where it breaks (2 MB of JSON lines took 5 s when every line was read to the end of the text)."""
    t = text.rstrip()
    fm = re.search(r"\n?```\s*\Z", t)
    if fm:
        t = t[:fm.start()].rstrip()
    end, skip, failed = len(t), 0, 0
    dec = json.JSONDecoder(strict=False)
    for m in _JSON_START.finditer(t):
        i = m.end()
        if i < skip or not _JSON_HEAD.match(t, i):     # inside a value already read, or not a JSON start
            continue
        try:
            v, e = dec.raw_decode(t, i)
        except ValueError as err:
            failed += 1
            if failed > _FAILED_TRIES:
                return None
            pos = getattr(err, "pos", None)
            if isinstance(pos, int) and pos < end:      # a broken value: what starts inside it ends by the break
                skip = pos
            continue                                    # cut off at the end: a value nested in it may end the text
        except RecursionError:
            return None
        if e < end and not _WS_END.match(t, e):
            skip = e
            continue
        got = _calls_from_value(v, names, need_args)
        if got:
            prose = t[:m.start()].rstrip()
            prose = _LONE_TAG.sub("", prose).rstrip()         # a stray tag the model put before the call
            return got, prose
    return None


# ---------- calls written the way people write them -------------------------------------------------------------------
_ACTION = re.compile(r"(?:\A|\n)[ \t]*\**Action:?\**:?[ \t]*`?([\w.:/-]+)`?[ \t]*\n+[ \t]*\**Action[ _]Input:?\**:?[ \t]*", re.I)
_TAG_LINE = re.compile(r"(?:\A|\n)[ \t]*<([A-Za-z_][\w.-]*)>")
_TAG_OPEN = re.compile(r"\s*<([A-Za-z_][\w.-]*)>")
_THOUGHT = re.compile(r"(?im)^\s*\**Thought:?\**:?[^\n]*\n?")
_FENCED = re.compile(r"(?:\A|\n)[ \t]*```([\w-]*)[ \t]*\n(.*?)\n[ \t]*```", re.S)
_PY_CALL = re.compile(r"(?:\A|\n)[ \t]*([A-Za-z_][\w.]*)\(")


def _tag_call(text: str, named):
    """(the start, the end, the tool, its arguments) of `<tool><arg>x</arg></tool>` in the text, or None. It reads forward
    only, and only from a tag that is a tool's name: one pattern for all of it tried every way to cut an HTML page into
    tags, and a page of 23 paragraphs held up the whole app for 14 s (INTENT review)."""
    is_tool, tries = {}, 0
    for m in _TAG_LINE.finditer(text):
        tool = m.group(1)
        if tool not in is_tool:
            is_tool[tool] = len(is_tool) < 2000 and named(tool)
        if not is_tool[tool]:
            continue
        tries += 1
        if tries > _FAILED_TRIES:
            return None
        args, pos, end = {}, m.end(), f"</{tool}>"
        while (a := _TAG_OPEN.match(text, pos)):
            close = f"</{a.group(1)}>"
            stop = text.find(close, a.end())
            if stop < 0:
                break
            v = text[a.end():stop]
            args[a.group(1)] = v.strip("\n") if "\n" in v else v
            pos = stop + len(close)
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if args and text.startswith(end, pos):
            return m.start(), pos + len(end), tool, args
    return None


def _plain_call(text: str, names):
    """(calls, the words before it, the words after it) for one call written as `<tool><arg>x</arg></tool>`, "Action: tool" with "Action
    Input: {...}", `tool(arg="x")`, or a JSON call with a few words after it; None when the reply holds none. Only the
    names of offered tools count. A call with words around it can as well be an example or a quotation: that is for `meant`
    to say (recover)."""
    def named(n):                                     # a tag or a function "shell" is not a call of exec_command
        return any(callfix._key(n) == callfix._key(x) for x in names.names)
    m = _ACTION.search(text)
    if m and m.group(1) in names:
        rest = text[m.end():]
        rest = re.split(r"\n[ \t]*\**Observation:", rest)[0]
        d = _decode_at(rest, 0) if rest[:1] == "{" else None
        args, after = (d[0], rest[d[1]:]) if d and isinstance(d[0], dict) else (None, "")
        if args is None and rest[:1] != "{":          # a plain value: one line, or a code block of its own. More lines can be
            v = re.match(r"```\w*\n(.*?)\n?```|`?([^\n`]+)`?[ \t]*(?=\n|\Z)", rest, re.S)       # words about it: they would run too
            if v and (v.group(1) or v.group(2) or "").strip():
                args, after = {"input": (v.group(1) or v.group(2)).strip()}, rest[v.end():]
        if args is not None:
            return [(m.group(1), args)], _THOUGHT.sub("", text[:m.start()]).strip(), after.strip().strip("`").strip()
    tag = _tag_call(text, named)
    if tag:
        return [(tag[2], tag[3])], text[:tag[0]].strip(), text[tag[1]:].strip()
    for m in _FENCED.finditer(text):
        body = m.group(2).strip()
        if body[:1] == "{":
            d = _decode_at(body, 0)
            c = _call_from_obj(d[0], names, need_args=True) if d and not body[d[1]:].strip() else None
            if c and named(c[0]):
                return [c], text[:m.start()].strip(), text[m.end():].strip()
    bare = _FENCED.sub(lambda f: "\n" + f.group(2) if f.group(1) in ("", "python", "py", "tool_code") else "", text)
    tries = 0
    for m in _PY_CALL.finditer(bare):
        if not named(m.group(1)) or len(bare) > 200_000:
            continue
        tries += 1
        if tries > _FAILED_TRIES:                     # each try reads the rest of the text
            break
        try:
            node = ast.parse(bare[m.start():].strip(), mode="eval").body
        except (SyntaxError, ValueError, MemoryError, RecursionError):
            continue
        if not isinstance(node, ast.Call) or len(node.args) + len(node.keywords) == 0 or len(node.args) > 1:
            continue
        try:
            args = {k.arg or "": ast.literal_eval(k.value) for k in node.keywords}
            if node.args:
                args["input"] = ast.literal_eval(node.args[0])
        except (ValueError, SyntaxError):
            continue
        if "" not in args:
            return [(m.group(1), args)], bare[:m.start()].strip(), ""
    return None


_RUN_FENCE = re.compile(r"```(?:bash|sh|shell|zsh|console)[ \t]*\n(.*?)\n?[ \t]*```\s*\Z", re.S | re.I)


def command_at_end(text: str) -> tuple:
    """(the words before it, the command) of a reply that ends with its only code block, a shell command; ("", "")
    otherwise. Whether it was meant to run is for the caller to say: it can as well be the answer."""
    t = str(text or "")
    m = _RUN_FENCE.search(t) if t.count("```") == 2 else None
    if not m:
        return "", ""
    cmd = re.sub(r"(?m)^\$ ", "", m.group(1)).strip()
    return t[:m.start()].strip(), cmd


def recover(msg: dict, tool_names, meant=None) -> bool:
    """Convert tool calls written as text in msg["content"] into msg["tool_calls"]. True when it did.

    `meant(words before, words after, calls, form)` says whether the reply makes the call or only shows it (an example, a
    page that is quoted): what is shown must never run (INTENT review: "The page shows this block: ..." ran an rm). It
    is asked for every form but a model's own call markup outside a code block; without it, `tool(x)`, <tool><x> and a
    call followed by words are calls only when they are the whole reply."""
    try:
        if not isinstance(msg, dict) or msg.get("tool_calls"):
            return False
        content = msg.get("content")
        if not isinstance(content, str) or not content.strip():
            return False
        names = callfix.Names(tool_names)
        if not names:
            return False
        masked = _mask_think(content)
        tagged = None
        if re.search(r"<tool_call>|<function=|<\|python_tag\|>|\[TOOL_CALLS\]", masked, re.I) or _DSML_ANY.search(masked) \
                or _XML_INVOKE.search(masked):
            tagged = _tagged_blocks(content, names)
        if tagged:
            calls, spans = tagged
            spans.sort()
            a, b = spans[0][0], spans[-1][1]
            if meant and content[:a].count("```") % 2 and not meant(re.sub(r"```\w*\s*\Z", "", content[:a]).strip(),
                                                                   content[b:].strip().lstrip("`").strip(), calls, "tag"):
                return False
            rest, pos = [], 0
            for a, b in spans:
                rest.append(content[pos:a])
                pos = max(pos, b)
            rest.append(content[pos:])
            prose = "".join(rest).strip()
        else:
            body = masked if "<think>" in content.lower() and masked.strip() else content
            calls = _whole_json(body, names)
            prose, after, form = "", "", "whole"
            if not calls:
                tj = _trailing_json(body, names)
                if tj:
                    (calls, prose), form = tj, "end"
                else:
                    tj = _plain_call(body, names)
                    if not tj:
                        return False
                    (calls, prose, after), form = tj, "plain" if tj[1] or tj[2] else "whole"
            if not (meant(prose, after, calls, form) if meant else form != "plain"):
                return False                          # the words after a call that did not run yet are a guess: dropped
        msg["tool_calls"] = _make(calls, names)
        msg["content"] = prose or None
        return True
    except Exception:
        return False


def _strip_json_call(text: str) -> str:
    """The text without a JSON tool call that ends it or is all of it (any tool name: the tools are off here, so
    nothing may run). Words before it stay. Only a call's shape counts (a name and its arguments), and JSON in a code
    fence is left alone: it is an example the user asked for, not a call."""
    any_name = _AnyNames()
    t = text.rstrip()
    if not t or "tool_calls" not in t and '"arguments"' not in t and '"parameters"' not in t:
        return text
    if "```" in t:
        return text
    got = _whole_json(t, any_name, need_args=True)
    if got:
        return ""
    tj = _trailing_json(t, any_name, need_args=True)
    return tj[1] if tj else text


class _AnyNames:
    """A set that contains every name."""
    def __contains__(self, x):
        return isinstance(x, str) and bool(x)


def strip_markup(text: str) -> str:
    """Text with tool call markup removed: DeepSeek DSML calls and end-of-sentence tokens, and Claude-style
    `<invoke name=...>` calls with their <function_calls> / <tool_calls> wrappers. For a reply whose calls cannot run
    (tools are off for the final answer), so the user never sees raw call markup."""
    try:
        if not isinstance(text, str):
            return text
        dsml, xml = bool(_DSML_ANY.search(text)), bool(_XML_INVOKE.search(text))
        if not dsml and not xml:
            return _strip_json_call(text)
        out = text
        if dsml:
            out = _DSML_WRAP.sub("", out)
            out = _DSML_INVOKE.sub("", out)
            out = re.sub(_DE + r"(?:tool_)?calls\s*>", "", out)
            out = _EOS.sub("", out)
        if xml:
            out = _XML_WRAP.sub("", out)
            out = _XML_INVOKE.sub("", out)
            out = _XML_WRAP_END.sub("", out)
        return out.strip()
    except Exception:  # noqa: BLE001
        return text


# A stray tool-markup tag left in a reply: <invoke_placeholder> </invoke_placeholder> (Maya, round 3: three times in
# one reply, kept in the transcript), <function_calls>, <parameter name="x">, <tool_call>, DSML tags. Outside code.
_STRAY_TAG = re.compile(r"<\s*/?\s*(?:[｜|]\s*DSML\s*[｜|]\s*)?" + _XN + r"(?:invoke(?:_placeholder)?|function_calls|"
                        r"function_results|tool_calls?|tool_use|tool_results?|parameter|antml_[a-z_]+)\b[^<>]{0,200}?/?>",
                        re.I)
_FENCE = re.compile(r"(```.*?(?:```|\Z)|`[^`\n]*`)", re.S)


def display_safe(text: str) -> str:
    """A reply as the user sees it and the transcript keeps it: call markup the model wrote as text (strip_markup),
    then any tag-shaped tool markup left over, removed. Code blocks and inline code are left as written. Never
    raises."""
    try:
        if not isinstance(text, str) or "<" not in text:
            return text
        out = strip_markup(text) if (_DSML_ANY.search(text) or _XML_INVOKE.search(text)) else text
        parts = _FENCE.split(out)
        parts = [p if i % 2 else _STRAY_TAG.sub("", p) for i, p in enumerate(parts)]
        clean = "".join(parts)
        if clean == text:
            return text
        clean = re.sub(r"[ \t]+\n", "\n", clean)
        return re.sub(r"\n{3,}", "\n\n", clean).strip()
    except Exception:  # noqa: BLE001
        return text


# ---------- a final answer that is not an answer ----------------------------------------------------------------------
_CMD_LINE = re.compile(r"^\s*(?:\$\s+)?(?:sudo\s+)?(?:mkdir|cd|cat|ls|cp|mv|rm|echo|printf|python3?|pip3?|node|npm|npx|"
                       r"soffice|libreoffice|bash|sh|zsh|sed|awk|grep|rg|find|head|tail|curl|wget|git|chmod|touch|"
                       r"apply_patch|open|xdg-open|uv|pytest|tar|unzip|zip)\b[^\n]*$")
_SHELLISH = re.compile(r"&&|\|\||2>&1|>\s*/dev/null|\$\(|<<\s*'?EOF|;\s*(?:cat|echo|ls|python3?)\b")
_PATH_LINE = re.compile(r"^\s*(?:file://)?(?:/[\w.@~+-]+){2,}/?\s*$|^\s*[A-Za-z]:\\[^\s]*\s*$")
_BARE = re.compile(r"^\s*[-+]?[\d.,]+\s*$|^\s*\[[^\]]*\]\([^)]*\)\s*$|^\s*\S+\.(?:csv|xlsx|docx|pptx|pdf|txt|json)\s*$")
_PROSE = re.compile(r"[A-Za-z][a-z']+(?:\s+[A-Za-z][\w'’,-]*){4,}")


def malformed_reply(text: str) -> bool:
    """True when a final reply is not an answer in words: a raw shell command, tool markup or JSON, or mostly machine
    paths and bare values (Priya, round 3: Codex ended on "mkdir -p /tmp/... && soffice --headless --convert-to csv
    ... rooms-summary.xlsx >/dev/null 2>&1; cat", a stray link, a machine path and "30000"). A reply with real
    sentences is never malformed, even with a command quoted in it."""
    t = str(text or "").strip()
    if not t:
        return False
    if _XML_INVOKE.search(t) or _DSML_ANY.search(t) or _TC_BLOCK.search(t) or _STRAY_TAG.search(t) and not \
            _STRAY_TAG.sub("", t).strip():
        return True
    if t[:1] in "{[":
        try:
            json.loads(t)
            return True
        except ValueError:
            pass
    body = re.sub(r"```[\w-]*\n?|```", "", t)
    lines = [x for x in body.splitlines() if x.strip()]
    machine = [x for x in lines if _CMD_LINE.match(x) or _SHELLISH.search(x) or _PATH_LINE.match(x) or _BARE.match(x)]
    outside = [x for x in re.sub(r"```.*?(?:```|\Z)", "\n", t, flags=re.S).splitlines()
               if len(re.findall(r"[^\W\d_]{2,}", x)) >= 2 and not _CMD_LINE.match(x) and not _SHELLISH.search(x)]
    if "```" in t and outside:                 # "This lists the files:" over a code block shows a command; it is an answer
        return False
    words = [x for x in lines if x not in machine and _PROSE.search(re.sub(r"`[^`]*`|\S*/\S*", " ", x))]
    strong = [x for x in machine if _CMD_LINE.match(x) or _SHELLISH.search(x) or _PATH_LINE.match(x)]   # "49995" alone can be an answer
    return bool(strong) and len(machine) * 2 >= len(lines) and not words


MALFORMED_NUDGE = "[meshpool] Your last message was a command, not an answer. Answer the user in plain words."
