"""Personal data on the chat's own requests. What the person typed, the files the agent read and the results of its tools
go out with a numbered placeholder ("[email-1]") in place of each email address and social security number, and where these
were always taken out also in place of each phone number, card number and home folder (core/private_words.py). The reply comes back with the real values in their place, so the answer reads
normally and a file or command the model writes holds the real value, never the placeholder. MH_SCRUB_PERSONAL=2 leaves
out addresses, phone numbers and folders, 0 turns it off. The chat's own history always holds the real values."""
from __future__ import annotations

import json

from meshpool_harness.core import private_words as PW

# Said on every request while this is on, not only once something was hidden: a line that comes and goes would change the
# start of the conversation, and the provider would read all of it again at full price.
NOTE = ("Personal details may appear as placeholders such as [email-1] or [phone-2]. Each one stands for one real value. "
        "Write it exactly as it is, brackets included, wherever the real value belongs, also in files and commands: the real "
        "value is put back on this computer. It may hold spaces, so in a command put it in quotes. [home-1] at the start of a path is a folder on this computer. Do not explain the placeholders or ask for the values behind them.")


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

    def __init__(self, agent, numbers: bool = False):
        """numbers: also phone numbers, card numbers and home folders. For a request that goes through SimpleLedger
        (core/wire.py), which takes them out itself where hidden_already() was not said."""
        self.words = words(agent)
        self.numbers = numbers
        self._open: list = []                            # the streams that may still hold back part of a placeholder

    def body(self, body: dict) -> dict:
        """A copy of body to send; body itself keeps the real values."""
        if self.words is None or not isinstance(body, dict) or not isinstance(body.get("messages"), list):
            return body
        return {**body, "messages": _with_note(self.words.hide_messages(body["messages"], self.numbers))}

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
            if rest and not (cut and PW._PARTIAL.fullmatch(rest)):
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
                m["content"] = _text(self.words, _without_piece(c) if _cut_off(ch) else c)
            elif isinstance(c, list):
                m["content"] = [{**p, "text": _text(self.words, p["text"])}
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


def shown(agent, text: str) -> str:
    """text with the real values in it: what a service said about a request may quote a placeholder."""
    w = words(agent)
    return text if w is None else w.show(text)


def hidden_already(ledger):
    """ledger, told that what it gets holds placeholders: a second look would take what the first one left for a number."""
    if ledger is not None:
        ledger.hidden = True
    return ledger


class Helper:
    """A model client for a side call whose answer goes into the chat, such as the summary of its older part: it uses the
    chat's own placeholders. Without them the summary said "[email]", and the address was gone from the chat for good."""

    def __init__(self, agent, phase: str):
        from meshpool_harness.core.client import LiveClient
        self._agent, self._client = agent, LiveClient(phase)
        if (w := words(agent)) is not None:
            hidden_already(getattr(self._client, "ledger", None))
            self._client.hide = lambda t: w.hide(w.show(t))

    def chat(self, *, messages, **kw):
        r = Request(self._agent, numbers=True)
        return r.reply(self._client.chat(messages=r.body({"messages": messages})["messages"], **kw))


def _cut_off(choice) -> bool:
    return isinstance(choice, dict) and choice.get("finish_reason") == "length"


def _text(w, text: str) -> str:
    """text with the real values. A tool call may be written in it as JSON, where the backslashes of a folder are doubled."""
    if "{" not in text or "[home-" not in text.lower():
        return w.show(text)
    out, at, read = [], 0, json.JSONDecoder()
    while (i := text.find("{", at)) >= 0:
        try:
            end = read.raw_decode(text, i)[1]
        except (ValueError, RecursionError):
            end = i + 1
        out += [w.show(text[at:i]), w.show_arguments(text[i:end]) if end > i + 1 else "{"]
        at = end
    return "".join(out) + w.show(text[at:])


def _without_piece(text: str) -> str:
    """text without an unfinished placeholder at its very end; a lone "[" stays."""
    i = text.rfind("[", max(0, len(text) - PW._LONGEST))
    return text[:i] if i >= 0 and len(text) - i > 1 and PW._PARTIAL.fullmatch(text[i:]) else text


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
