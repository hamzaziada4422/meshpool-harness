"""Personal data on the chat's own requests. What the person typed, the files the agent read and the results of its tools
go out with a numbered placeholder ("[email-1]") in place of each email address and social security number
(core/private_words.py). The reply comes back with the real values in their place, so the answer reads normally and a file or
command the model writes holds the real value, never the placeholder. MH_SCRUB_PERSONAL=2 leaves out addresses, 0 turns it off.
The chat's own history always holds the real values.
Not here: chats on the Responses interface and the summary of a long chat. core/wire.SimpleLedger writes "[email]", "[phone]",
"[SSN]", "[card]" and "~" there, for good, as it always did."""
from __future__ import annotations

import json

from meshpool_harness.core import private_words as PW

# Said on every request while this is on, not only once something was hidden: a line that comes and goes would change the
# start of the conversation, and the provider would read all of it again at full price.
NOTE = ("Personal details may appear as placeholders such as [email-1] or [ssn-2]. Each one stands for one real value. "
        "Write it exactly as it is, brackets included, wherever the real value belongs, also in files and commands: the real "
        "value is put back on this computer. It may hold spaces, so in a command put it in quotes. Do not explain the placeholders or ask for the values behind them.")


def words(agent):
    """The chat's own list of placeholders, or None while the setting is off."""
    level = PW.level()
    if not level:
        return None
    have = agent.__dict__.get("_private_words")
    if have is None or have[0] != level:
        have = agent.__dict__["_private_words"] = (level, PW.PrivateWords(level))
    return have[1]


def _with_note(messages: list) -> list:
    """messages with NOTE at the end of the first system message; the caller's messages stay as they are."""
    first = messages[0] if messages else None
    if isinstance(first, dict) and first.get("role") == "user":        # a model without system messages has them here (compat._strict)
        c, head = first.get("content"), "[System instructions]\n"
        if isinstance(c, str) and c.startswith(head):
            return [{**first, "content": head + NOTE + "\n\n" + c[len(head):]}, *messages[1:]]
        if isinstance(c, list) and c and isinstance(c[0], dict) and str(c[0].get("text") or "").startswith(head):
            return [{**first, "content": [{**c[0], "text": head + NOTE + "\n\n" + c[0]["text"][len(head):]}, *c[1:]]}, *messages[1:]]
    for i, m in enumerate(messages):
        if not isinstance(m, dict) or m.get("role") != "system":
            continue
        c = m.get("content")
        if isinstance(c, str):
            new = c + "\n\n" + NOTE
        elif isinstance(c, list) and c and isinstance(c[-1], dict) and isinstance(c[-1].get("text"), str):
            new = [*c[:-1], {**c[-1], "text": c[-1]["text"] + "\n\n" + NOTE}]
        else:
            continue
        return [*messages[:i], {**m, "content": new}, *messages[i + 1:]]
    return messages


class Request:
    """One request and its reply. With the setting off every method hands back what it was given."""

    def __init__(self, agent):
        self.words = words(agent)
        self._open: list = []                            # the streams that may still hold back part of a placeholder

    def body(self, body: dict) -> dict:
        """A copy of body to send; body itself keeps the real values."""
        if self.words is None or not isinstance(body, dict) or not isinstance(body.get("messages"), list):
            return body
        return {**body, "messages": _with_note(self.words.hide_messages(body["messages"]))}

    def live(self, fn):
        """fn, given the streamed text with the real values in it."""
        if self.words is None or fn is None:
            return fn
        s = PW.Stream(self.words)
        self._open.append((s, fn))

        def feed(t):
            fn(s.feed(t) if isinstance(t, str) else t)   # "" too: fn also notices Stop
        return feed

    def end(self, resp=None) -> None:
        """The stream is over: what was held back is said, but not the piece of a placeholder where resp was cut off."""
        cut = any(_cut_off(ch) for ch in (resp or {}).get("choices") or [])
        for s, fn in self._open:
            rest = s.end()
            if rest and not (cut and PW.PIECE.fullmatch(rest)):
                fn(rest)
        self._open = []

    def reply(self, resp):
        """The reply with the real values in its text, reasoning, refusal and tool calls."""
        if self.words is None or not isinstance(resp, dict):
            return resp
        for ch in resp.get("choices") or []:
            m = ch.get("message") if isinstance(ch, dict) else None
            if not isinstance(m, dict):
                continue
            c = m.get("content")
            if isinstance(c, str):                       # cut off inside a placeholder: the next request writes it whole
                c = _without_piece(c) if _cut_off(ch) else c
                m["content"] = self.words.show(c)
                if "\\u" in c:                           # a tool call written in it may spell a placeholder: read_calls
                    self.words.said = (m["content"], c)
            elif isinstance(c, list):
                m["content"] = [{**p, "text": self.words.show(p["text"])}
                                if isinstance(p, dict) and isinstance(p.get("text"), str) else p for p in c]
            if isinstance(m.get("reasoning_content"), str):
                m["reasoning_content"] = self.words.show(m["reasoning_content"])
            if isinstance(m.get("refusal"), str):        # why it declined: read by the person, and kept in the chat
                m["refusal"] = self.words.show(m["refusal"])
            for call in m.get("tool_calls") or []:
                fn = call.get("function") if isinstance(call, dict) else None
                if isinstance(fn, dict) and fn.get("arguments"):
                    # arguments that are no whole JSON were cut off, whatever the service calls it
                    fn["arguments"] = self.words.show_arguments(_trim_cut_mark(fn["arguments"]))
        return resp


def read_calls(agent, msg: dict, read) -> dict:
    """read(msg), which finds the tool calls a reply wrote as text. It reads what the model wrote, and the real values are
    put into the calls it found: in JSON "\\u005bemail-1\\u005d" is "[email-1]" only once the call is read. Never into
    the text with the values in it already: there "[email-1]" may be the person's own word."""
    w = words(agent)
    shown_text, said = (w.said if w is not None else None) or (None, None)
    if said is None or msg.get("tool_calls") or msg.get("content") != shown_text:
        return read(msg)
    got = read({**msg, "content": said})
    if not got.get("tool_calls"):
        return msg
    return {**got, "content": w.show(got.get("content")), "tool_calls": [
        {**c, "function": {**c["function"], "arguments": w.show_arguments(c["function"]["arguments"])}} for c in got["tool_calls"]]}


def shown(agent, text: str) -> str:
    """text with the real values in it: what a service said about a request may quote a placeholder."""
    w = words(agent)
    return text if w is None else w.show(text)


def _cut_off(choice) -> bool:
    return isinstance(choice, dict) and choice.get("finish_reason") == "length"


def _without_piece(text: str) -> str:
    """text without an unfinished placeholder at its very end."""
    return PW.PIECE.sub("", text)


def _trim_cut_mark(args):
    """The same for the cut-off arguments of a tool call; complete JSON stays as it is."""
    if not isinstance(args, str) or "[" not in args:
        return args
    try:
        json.loads(args)
    except ValueError:
        return _without_piece(args)
    return args


def shown_calls(agent, live: dict) -> dict:
    """The tool calls a stopped reply had begun, with the real values: what is kept of them becomes a file."""
    w = words(agent)
    if w is None:
        return live
    out = {}
    for i, c in dict(live or {}).items():
        if not isinstance(c, dict):
            out[i] = c
            continue
        fn = c.get("function") or {}
        args = _trim_cut_mark(fn.get("arguments") or "")
        out[i] = {**c, "function": {**fn, "arguments": w.show_arguments(args)}}
    return out
