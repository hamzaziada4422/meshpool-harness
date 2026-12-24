"""The picture a message asked for, whatever the model does with make_image (docs/plan/swarm/bar.md, section 1).

  receive(agent, g, msg)   a call with a wrong tool name, wrong or missing arguments, or written as text is made a right
                           one. A model that was told once that no picture was made and still says that it is there has
                           the call made for it, from the user's own words, when they are plain enough to pay for.
  gate(agent, g, final)    the reply that ends the turn: sent back once when no picture (or too few) was made. After
                           that the person gets one true sentence with the next step, in the language they write in.

What the message wants and what a reply says is read in agent/picture_ask.py. Both are small hooks in agent/core.py. The sentences are the interface's own (ui/strings, pic.*)."""
from __future__ import annotations

import ast
import difflib
import functools
import json
import re
from pathlib import Path

from meshpool_harness.agent import make_image as MI
from meshpool_harness.agent import picture_ask as PA
from meshpool_harness.agent import picture_forms as PF
from meshpool_harness.agent.picture_ask import asked, number  # noqa: F401 - asked: read here by make_image and the tests

_AR = re.compile(r"[\u0621-\u064a]")


def own(agent) -> str:
    """The user's own words of this message, without the notes about attachments."""
    said = str((getattr(agent, "_user_said", None) or [""])[-1] or "").split("\u200b")[0]
    return re.sub(r"\[The user (?:attached|sent)[^\]]*\]", " ", said).strip()


def steered(agent) -> bool:
    """The user added something while this message was worked on: its own count is no longer the whole ask."""
    for m in reversed(getattr(agent, "messages", None) or []):
        if m.get("role") == "user" and isinstance(m.get("content"), str) and not m["content"].startswith("[meshpool]"):
            return m["content"].startswith("[Added by the user")
    return False


# ------------------------------------------------------------------------------------------------ a call put right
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
_NOTHING = ("", "null", "none", "undefined", "n/a", "nil")


def _text(v) -> str:
    if isinstance(v, dict):
        v = list(v.values())
    if isinstance(v, (list, tuple)):
        return ", ".join(x for x in map(_text, v) if x)
    if v is None or isinstance(v, bool):
        return ""
    s = str(v).strip()
    return "" if s.lower() in _NOTHING else s


def tidy_args(agent, raw) -> dict:
    """make_image's arguments as the tool takes them, from what a model sent: other or misspelled names, a number in
    words, null, a list. What the tool does not take is left out, but for a style, which goes in the prompt."""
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
    for key, v in sorted(raw.items(), key=lambda kv: kv[0] not in _KEYS):       # the right name wins over another one
        k = re.sub(r"[\s-]+", "_", re.sub(r"(?<=[a-z])(?=[A-Z])", "_", str(key))).lower()
        if k in ("style", "mood", "colors", "colours") and _text(v):
            raw_style = _text(v)
            out["_style"] = f"{out['_style']}, {raw_style}" if out.get("_style") else raw_style
            continue
        if k == "path":                                    # the picture to change, or where to save the new one
            k = "image" if _text(v) and (Path(agent.ws.root) / _text(v)).is_file() else "name"
        want = _KEY_OF.get(k) or next((_KEY_OF[c] for c in difflib.get_close_matches(k, _KEY_OF, 1, 0.8)), None)
        if not want or out.get(want):
            continue
        if want == "n":
            n = number(v)
            if n:
                out["n"] = max(n, 1)
        elif want == "background":
            s = "transparent" if v is True else _text(v)
            s = {"true": "transparent", "yes": "transparent", "false": "", "no": ""}.get(s.lower(), s)
            if s:
                out["background"] = s
        elif want == "size":
            s = f"{v[0]}x{v[1]}" if isinstance(v, (list, tuple)) and len(v) == 2 else \
                f"{v.get('width')}x{v.get('height')}" if isinstance(v, dict) else _text(v)
            if s:
                out["size"] = f"{s}x{s}" if s.isdigit() else s
        elif want == "image":
            s = _text(v[0] if isinstance(v, (list, tuple)) and v else v)
            if s:
                out["image"] = s
        elif want == "name":
            s = _text(v)
            if s:
                out["name"] = Path(s.replace("\\", "/")).name
        elif _text(v):
            out["prompt"] = _text(v)
    if "size" not in out and raw.get("width") and raw.get("height"):
        out["size"] = f"{raw['width']}x{raw['height']}"
    if not out.get("prompt"):
        words = own(agent)                                 # the user's own words say what the picture shows
        if len(words) <= 1500 and (MI.asks(words) or out.get("image") and words):
            out["prompt"] = words
    style = out.pop("_style", "")
    if style and out.get("prompt") and style.lower() not in out["prompt"].lower():
        out["prompt"] += f". Style: {style}"
    return out


def _written(text: str) -> tuple[str, dict, str] | None:
    """(the words before it, the arguments, the tool's name) of a call written as text at the end of a reply: make_image(prompt="a fox")."""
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


def _meant(agent, g: dict, c: dict, name: str) -> bool:
    """A call written as text is one the model meant to make, not an example in an answer about code. Other names than
    the tool's own are only taken when the user asked for a picture."""
    want = _want(agent, g, c)
    return want["sure"] or want["kind"] == "new" and not PA._HOLD.search(own(agent)) or name == MI.NAME and (bool(want["kind"]) or not PA._HOLD.search(own(agent)))


def _put(msg: dict, args: dict, words: str = "") -> bool:
    import uuid
    msg["content"] = words
    msg["tool_calls"] = [{"id": "call_pic_" + uuid.uuid4().hex[:8], "type": "function",
                          "function": {"name": MI.NAME, "arguments": json.dumps(args, ensure_ascii=False)}}]
    return True


def drop_text(agent, calls: list, words: str) -> None:
    """The reply that became a call goes from the page: it was a call in words, or said that a picture is there."""
    if not words.strip() and any(str(c.get("id")).startswith("call_pic_") for c in calls):
        agent.emit({"type": "review_round", "malformed": True})


def receive(agent, g: dict, msg: dict) -> bool:
    """The model's message as it came in. True when its text became a call: what was streamed of it is dropped."""
    try:
        return _receive(agent, g, msg)
    except Exception as e:  # noqa: BLE001 - the message is then taken as it is
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "agent.picture_turn.receive")
        return False


def _receive(agent, g: dict, msg: dict) -> bool:
    finish = getattr(agent, "_finish", None)
    names = agent._tool_names()
    if MI.NAME not in names or msg.get("refusal") or finish in ("content_filter", "refusal"):
        return False
    calls = msg.get("tool_calls") or []
    for c in calls:
        f = c.get("function") if isinstance(c, dict) else None
        name = str((f or {}).get("name") or "")
        if name != MI.NAME and (name in names or not _NAMES.fullmatch(name)
                                or getattr(agent, "mcp", None) and agent.mcp.has(name)):
            continue
        raw = f.get("arguments")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw or "{}", strict=False)
            except ValueError:
                from meshpool_harness.core import wire
                raw = wire.repair_arguments(raw)
                if raw is None:                            # cut off: the user's own words, when they are a plain ask
                    raw = {}
                    if finish == "length" or not tidy_args(agent, raw).get("prompt"):
                        continue
        f["name"], f["arguments"] = MI.NAME, json.dumps(tidy_args(agent, raw), ensure_ascii=False)
    if calls:
        return False
    text = str(msg.get("content") or "")
    got = _written(text) if finish != "length" else None
    c = MI._count(agent)
    if got and _meant(agent, g, c, got[2]):
        return _put(msg, tidy_args(agent, got[1]), got[0])
    due = _due(agent, g, c, text) if (c.get("nudged") or not text.strip()) and not c.get("made_for_it") else ""
    args = _own_call(agent, g, c, due, text)
    if args:                                               # told once, or no words at all: the app makes the call
        c["made_for_it"] = True
        return _put(msg, args)
    if not text.strip() and c["made"]:
        msg["content"] = _shown(agent, c)
    return False


# ------------------------------------------------------------------------------------------------ is it done
_PICTURE_LIKE = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".pdf", ".html", ".pptx", ".docx")


def _attached(agent) -> list[str]:
    """The pictures that came with this message."""
    said = str((getattr(agent, "_user_said", None) or [""])[-1] or "")
    att = [p for p in re.findall(r"saved at: (.+?)(?:\]|\. It(?:s| is)\b)", said) if PA._FILE.fullmatch(Path(p).name.replace(" ", "_"))]
    return list(dict.fromkeys(att))


def _made_before(agent, g: dict) -> list[Path]:
    """The pictures of the message right before this one. Thanks and praise are passed over, and so is a message that only asked for a change to them:
    "make it blue", which did nothing, and then "make it blue" again are about the same picture."""
    messages = getattr(agent, "messages", None) or []
    root, found = Path(agent.ws.root), []
    for m in reversed(messages[:g.get("msg0", len(messages))]):
        text = m.get("content") if isinstance(m.get("content"), str) else ""
        if m.get("role") == "tool":
            found = [root / n for n in re.findall(r"(?m)^Saved (.+?) \(\d+x\d+\)$", text)] + found
        elif m.get("role") == "user" and not text.startswith("[meshpool]"):
            if found:
                return [p for p in found if p.is_file()]
            words = re.sub(r"\[The user (?:attached|sent)[^\]]*\]", " ", text.split("\u200b")[0])
            if PA.intent(words, False, True)[0] != "change" and not PF.praise(words):
                return []
    return []


def _agreed_to(agent, g: dict) -> str:
    """The picture that a plain "yes" is about, when the message before it asked for one but not yet ("tell me the price
    first"): its words up to that. "" when there is none, or it was made."""
    messages = getattr(agent, "messages", None) or []
    for m in reversed(messages[:g.get("msg0", len(messages))]):
        text = m.get("content") if isinstance(m.get("content"), str) else ""
        if any((tc.get("function") or {}).get("name") == MI.NAME for tc in m.get("tool_calls") or []):
            return ""
        if m.get("role") == "user" and not text.startswith("[meshpool]"):
            words = PA.before_hold(text.split("\u200b")[0])
            return words if PA.intent(words, False) == ("new", True) else ""
    return ""


def _want(agent, g: dict, c: dict) -> dict:
    """What the user's words want of make_image: {"kind", "sure", "plain", "image"}. plain: the words can mean nothing else. sure: and
    it is clear which picture, so the app may pay for it. image: the one picture to change, "" when
    there is none or the words do not say which."""
    if "want" not in c:
        words = own(agent)
        named = [p for p in dict.fromkeys(PA._FILE.findall(words)) if (Path(agent.ws.root) / p).is_file()]
        now = _attached(agent) or named
        before = [] if now else _made_before(agent, g)
        kind, sure = PA.intent(words, bool(now), bool(before), getattr(agent, "profile", "") == "code")
        if not kind and PA.YES.fullmatch(words) and (earlier := _agreed_to(agent, g)):
            kind, sure, words = "new", getattr(agent, "profile", "") != "code", earlier
        meant = now or [str(p) for p in before]
        out = {"kind": kind, "sure": sure and len(words) <= 1500, "image": "", "prompt": words,
               "plain": sure or kind == "change" and PF.plain_change(words, bool(before))}
        if kind == "change":
            out["image"] = meant[0] if len(meant) == 1 else ""
            out["sure"] = out["sure"] and bool(out["image"])
        elif kind == "new" and now and PA.about_attached(words):         # "make a cartoon of this photo"
            out["image"] = now[0]
            out["sure"] = out["sure"] and len(now) == 1
        elif kind == "new" and before and PA._ANOTHER.fullmatch(words):  # "another one": of the last picture
            last = (getattr(agent, "_made_pictures", None) or {}).get(str(before[-1].resolve())) or {}
            out["prompt"] = last.get("prompt") or ""
            out["sure"] = out["sure"] and bool(out["prompt"]) and not last.get("from")
        c["want"] = out
    return c["want"]


def _says_so(agent, want: dict, final: str) -> bool:
    """The reply says that the picture is there. A message that plainly asks for one is taken at any claim; one that may have
    asked for something else ("make this shorter") only when the reply speaks of nothing but the picture."""
    if want["plain"]:
        return PA.says_there(final) and (want["sure"] or PA.only_claims(final) or bool(PA._PIC_DONE.search(final))) or PA.promises(final)     # or "I will now make it"
    words = own(agent)
    bare = bool(re.search(MI._NOUN, words, re.I) or MI._SUBJECT.search(words) or PA._AR_NOUN.search(words)) if want["kind"] == "new" else PA.about_it(words)
    return PA.says_picture(final, bare, words) or bare and PA.promises(final) and bool(re.search(rf"(?i)\b{PA._PIC_WORD}|صور[ةه]", final))


def _due(agent, g: dict, c: dict, final: str) -> str:
    """What this message still needs from make_image, when its last reply is `final`: "new", "rest", "change" or "".
    A reply that asks something first, or gives an answer and says of no picture that it is there, is left as it is."""
    from meshpool_harness.agent.core import READ_ONLY, _recent_files
    if agent.plan or getattr(agent, "mode", "") == "plan" or getattr(agent, "_is_grader", False) or getattr(agent, "_delegate_depth", 0) or c.get("no") or c.get("why") \
            or getattr(agent, "goal_active", False) or getattr(agent, "reports_to_agent", False) or not agent._turn_ask_is_own(g):
        return ""
    want = _want(agent, g, c)
    there = _says_so(agent, want, final)
    if PA.fails(final) or "```" in final or "<svg" in final or PA.waits(final):
        return ""
    if c["made"]:
        return "rest" if c["asked"] and c["made"] < min(c["asked"], MI.MOST) else ""
    there = there or not final.strip() and (want["sure"] or PA.about_it(own(agent)))
    if want["kind"] == "new" and there:      # drawn with code instead: an answer too
        return "" if _recent_files(agent.root, g.get("t0", 0), _PICTURE_LIKE) else "new"
    if want["kind"] == "change" and there and agent._turn_tools(g) <= set(READ_ONLY):
        return "change"
    return ""


def _own_call(agent, g: dict, c: dict, due: str, final: str) -> dict:
    """The call as the user's own words make it, or {}. It costs money, so only for words that plainly ask for it and a
    reply that says nothing else than that it is done, or is about to be (or says nothing). Never for the rest of several: the one that
    is there may hold them all, so only the model is asked."""
    want = _want(agent, g, c)
    if due not in ("new", "change") or not want["sure"] or final.strip() and not PA.promises(final) and not (PA.says_there(final) and PA.only_claims(final)):
        return {}
    if due == "new" and not c["asked"] and PF.some(want["prompt"]) and not PF.all_in_one(want["prompt"]):      # several, but how many files?
        return {}
    out = {"prompt": want["prompt"]}
    if want["image"]:
        out["image"] = want["image"]
    elif c["asked"]:
        out["n"] = min(c["asked"], MI.MOST)
    return out


_NUDGE = {
    "new": "[meshpool] The user asked for a picture and none was made in this turn. Call make_image now. If you cannot, say so "
           "plainly in one sentence. Do not say that a picture is there.",
    "change": "[meshpool] Nothing was changed in this turn. If the user asked for a change to a picture, call make_image now with its "
              "path in `image`. If they asked for something else, do that, or answer without saying that it is done.",
    "say": "[meshpool] No picture was made or changed in this turn, and your reply reads as if one was. Answer what the user asked, and do "
           "not say that a picture is there unless make_image made it.",
    "rest": "[meshpool] The user asked for {asked} pictures and {made} made. If the picture that is there already shows them all, "
            "say that it is one picture with all of them, and make no more. If not, call make_image now for the other {left}.",
    "why": "[meshpool] No picture was made: the make_image call failed (see its error above). Put the call right if you can, or "
           "tell the user plainly what went wrong. Do not say that a picture is there.",
    "count": "[meshpool] Your reply says there are {asked} pictures, and {made} made. If the user asked for more, call make_image now for "
             "the others. If not, say how many there are."}


def gate(agent, g: dict, final: str, tools_off: bool) -> tuple[str, str]:
    """("again", final) sends the reply back to the model; ("end", text) ends the turn on `text`; ("", final) is a reply
    that is right as it is."""
    try:
        return _gate(agent, g, final, tools_off)
    except Exception as e:  # noqa: BLE001 - a check never breaks a turn
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "agent.picture_turn.gate")
        return "", final


def _gate(agent, g: dict, final: str, tools_off: bool) -> tuple[str, str]:
    from meshpool_harness.agent.core import _recent_files
    c = MI._count(agent)
    offered = MI.NAME in agent._tool_names()
    together = PF.all_in_one(" ".join([*(p[0] for p in c["prompts"]), final]))       # "a sheet of 10 stickers": one picture is all of them
    if not together and (c["asked"] or 1) > 1 and not PA.said_count(final) and not re.search(rf"(?i)\b{PF.MANY}", final):
        together = any(PF.holds_them(p[0]) for p in c["prompts"]) or PF.named_whole(own(agent), final)
    if together and c["made"] and (c["asked"] or 1) > 1:
        c.update(asked=None, several=True)
    if PA.waits(final) and not c["made"] and not c.get("why") and _want(agent, g, c)["kind"] and not agent._turn_tools(g):
        return "end", final                                # a question to the person ends the turn, also with "I'll draw it once I know"
    due = _due(agent, g, c, final) if offered else ""
    wrong = bool(c.get("why")) and not c["made"] and PA.says_there(final)
    if (due or wrong) and not c.get("nudged") and not tools_off and not getattr(agent, "_pace_wrapped", False):
        c["nudged"] = True
        left = (c["asked"] or 0) - c["made"]
        how = "say" if due == "new" and not _want(agent, g, c)["sure"] else due or "why"      # "tell me the price first": not told to make it
        agent.messages.append({"role": "user", "content": _NUDGE[how].format(
            asked=c["asked"], made=f"{c['made']} {'is' if c['made'] == 1 else 'are'}", left=left)})
        if len(final.strip()) <= 280:                      # it says what is not true: not kept as a draft either
            agent.emit({"type": "review_round", "malformed": True})
        return "again", final
    if c["made"]:
        n = None if together else PA.said_count(final)
        if n and n > c["made"] and c["asked"] is None and not tools_off:   # "Here are all three", and there is one
            if not c.get("nudged") and not c.get("no") and not getattr(agent, "_pace_wrapped", False):
                c["nudged"] = True
                agent.messages.append({"role": "user", "content": _NUDGE["count"].format(
                    asked=n, made=f"{c['made']} {'was' if c['made'] == 1 else 'were'}")})
                if len(final.strip()) <= 280:
                    agent.emit({"type": "review_round", "malformed": True})
                return "again", final
            return _end(agent, final, say(agent, "pic.part", numn=c["made"], numm=n))
        if PA.waits(final):
            return "", final
        short = bool(c["asked"]) and c["made"] < c["asked"] and not PA.fails(final) and not re.search(rf"\b{c['made']}\b", final)
        from meshpool_harness.agent.core import _announces_action
        if short:
            one = re.match(r"(?i)\W*(?:here(?:['’]s| is)|this is|هذه|هذا)\b", final) and not PA.said_count(final)      # "Here is the comic." is true
            if one and PA.number(final) == c["asked"]:     # "Here is the fox from three sides."
                return "", final
            return _end(agent, final, say(agent, "pic.part", numn=c["made"], numm=c["asked"]), keep=bool(one))
        if c.get("no") and c["made"] == 1 and re.search(r"(?i)\b(?:here|these|there) are\b|\bboth\b", final):      # no to the others
            return _end(agent, final, _shown(agent, c))
        if n and n != c["made"] or _announces_action(final) or PA.promises(final):      # "I will now make it", when it is there
            return _end(agent, final, _shown(agent, c))
        return "", final
    if not offered and agent._net_off() and _want(agent, g, c)["kind"] == "new" and _says_so(agent, _want(agent, g, c), final) and \
            not _recent_files(agent.root, g.get("t0", 0), _PICTURE_LIKE):
        return _end(agent, final, say(agent, "pic.no_internet"))
    if c.get("no") and PA.says_there(final):
        return _end(agent, final, say(agent, "pic.no_agreed"))
    if wrong:
        key, kw = c["why"]
        return _end(agent, final, say(agent, key, **kw))
    if due:
        return _end(agent, final, say(agent, "pic.no_change" if due == "change" else "pic.none"), keep=not PA.says_there(final) or not PA.only_claims(final))
    return "", final


def _end(agent, final: str, sentence: str, keep: bool = False) -> tuple[str, str]:
    """The true sentence in place of a short wrong reply, or after a long one, which has more in it than the picture (keep: a reply that says nothing wrong)."""
    if not final.strip() or len(final.strip()) <= 280 and not keep:
        agent.emit({"type": "review_round", "malformed": True})          # the page takes the wrong reply away
        text = shown = sentence
    else:
        text, shown = final.rstrip() + "\n\n" + sentence, sentence
    if agent.messages and agent.messages[-1].get("role") == "assistant":
        agent.messages[-1]["content"] = text
    agent.emit({"type": "assistant", "text": shown, "streamed": False, "has_tools": False})
    return "end", text


# ------------------------------------------------------------------------------------------------ the words
@functools.lru_cache(2)
def _strings(lang: str) -> dict:
    return json.loads((Path(__file__).resolve().parents[1] / "ui" / "strings" / f"{lang}.json").read_text(encoding="utf-8"))


def say(agent, key: str, **kw) -> str:
    """A sentence for the person, in Arabic when they write in it."""
    ar = bool(_AR.search(own(agent)))
    text = _strings("ar" if ar else "en")[key]
    for k, v in kw.items():                                # a file name keeps its own order inside Arabic
        text = text.replace("{" + k + "}", f"\u2066{v}\u2069" if ar and k == "name" else str(v))
    return text


def _shown(agent, c: dict) -> str:
    return say(agent, "pic.here") if c["made"] == 1 else say(agent, "pic.here_n", numn=c["made"])
