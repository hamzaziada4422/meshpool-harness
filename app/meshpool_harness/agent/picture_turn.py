"""The picture a message asked for, whatever the model does with make_image (docs/plan/swarm/bar.md, section 1).

  asked(text)              how many pictures the message plainly asks for; None when it does not say.
  receive(agent, g, msg)   a call with a wrong tool name, wrong or missing arguments, or written as text is made a right
                           one. A model that was told once that no picture was made and still made none has the call
                           made for it, from the user's own words.
  gate(agent, g, final)    the reply that ends the turn: sent back once when no picture (or too few) was made. After
                           that the person gets one true sentence with the next step, in the language they write in.

Both are small hooks in agent/core.py. The sentences are the interface's own (ui/strings, pic.*)."""
from __future__ import annotations

import ast
import difflib
import functools
import json
import re
from pathlib import Path

from meshpool_harness.agent import make_image as MI

_AR = re.compile(r"[\u0621-\u064a]")
_FILE = re.compile(r"(?i)[^\s\"'`(),:;]+\.(?:png|jpe?g|webp|gif|heic|bmp|tiff?)\b")


def own(agent) -> str:
    """The user's own words of this message, without the notes about attachments."""
    said = str((getattr(agent, "_user_said", None) or [""])[-1] or "").split("\u200b")[0]
    return re.sub(r"\[The user (?:attached|sent)[^\]]*\]", " ", said).strip()


# ------------------------------------------------------------------------------------------------ how many
_NUMBERS = {w: i for i, ws in enumerate(
    (("one", "واحدة", "واحد"), ("two", "اثنين", "اثنتين"), ("three", "ثلاث", "ثلاثة"), ("four", "أربع", "اربع", "أربعة", "اربعة"),
     ("five", "خمس", "خمسة"), ("six", "ست", "ستة"), ("seven", "سبع", "سبعة"), ("eight", "ثمان", "ثماني", "ثمانية"),
     ("nine", "تسع", "تسعة"), ("ten", "عشر", "عشرة"), ("eleven",), ("twelve",)), 1) for w in ws}
_NUM = r"(?P<n>\d{1,4}|" + "|".join(sorted(_NUMBERS, key=len, reverse=True)) + ")"
_THINGS = (r"(?:pictures?|images?|photos?|photographs?|illustrations?|drawings?|paintings?|logos?|icons?|stickers?|posters?|"
           r"avatars?|mascots?|wallpapers?|portraits?|cartoons?|sketch(?:es)?|banners?|pics?)\b")
_KINDS = r"(?:versions?|variations?|variants?|options?|alternatives?|takes)\b"
_HOW_MANY = re.compile(rf"(?i)(?<![\w.]){_NUM}\s+(?:[a-z'-]+,?\s+){{0,4}}?(?:{_KINDS}|{_THINGS})"
                       rf"|(?<!\w){_NUM.replace('?P<n>', '?P<ar>')}\s+(?:صور[ةه]?|نسخ[ةه]?|شعار(?:ات|ا|ًا)?|رسومات|رسوم|رسمة|ملصق(?:ات|ا|ًا)?|أيقون(?:ات|ة))(?!\w)"
                       r"|(?P<two>(?:صورتين|صورتان|نسختين|نسختان|شعارين|رسمتين|ملصقين)(?!\w)|\b(?:a couple of|both) )")
# More than one, or no telling: then nothing is held back.
_SEVERAL = re.compile(
    rf"(?i)\b(?:versions|variations|variants|options|alternatives|several|few|some|multiple|many|different|each|every|both|"
    r"all|series|set|collection|pair|couple|pack|batch|also|then|pictures|images|photos|photographs|illustrations|drawings|"
    r"paintings|logos|icons|stickers|posters|avatars|mascots|wallpapers|portraits|cartoons|sketches|banners|pics)\b"
    r"|(?:^|\s)و?(?:صور|نسخ|عدة|بعض|كل|مختلفة|شعارات|رسومات|ملصقات|أيقونات|مجموعة|ثم|أيضا|أيضًا)(?=\s|$)|\sوصور"
    rf"|\band (?:an?|another|the) (?:[a-z'-]+ ){{0,3}}?(?:{_THINGS}|{_KINDS})")


def number(v) -> int | None:
    """3, "3", "three", "3 versions", "ثلاث" as a number."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v)
    m = re.search(r"\d+", str(v))
    return int(m.group()) if m else next((_NUMBERS[w] for w in re.findall(r"\w+", str(v).lower()) if w in _NUMBERS), None)


def asked(text: str) -> int | None:
    """How many pictures the message asks for: a number it gives, 1 for one plain ask, None when it is not clear."""
    text = str(text or "")[:2000]
    if MI._AGAIN.match(text.strip()):                      # Try again: what follows is only the description
        return 1
    many = [m for m in _HOW_MANY.finditer(text)]
    if len(many) > 1:
        return None
    if many:
        # "a picture of three paintings" is one picture
        if re.search(rf"(?i)\b(?:an?|another)\s+(?:[a-z'-]+\s+){{0,3}}?{_THINGS}\s+(?:of|with|showing)\b", text[:many[0].start()]):
            return 1
        m = many[0]
        return 2 if m["two"] else max(number(m["n"] or m["ar"]) or 1, 1)
    if not MI.asks(text) or _SEVERAL.search(text) or re.search(rf"(?i)(?<!\w){_NUM}(?!\w)", text):    # a number not understood
        return None
    return 1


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


def _written(text: str) -> tuple[str, dict] | None:
    """(the words before it, the arguments) of a call written as text at the end of a reply: make_image(prompt="a fox")."""
    s = str(text or "").strip()
    m = re.search(rf"(?is)(?:^|\n)[ \t]*(?:```\w*\s*\n?|`)?(?:print\()?({_NAME})\s*\((.*)\)\s*;?\s*`{{0,3}}\s*$", s)
    if not m:
        return None
    before, inner = s[:m.start()].strip(), m.group(2).strip()
    try:
        got = json.loads(inner, strict=False) if inner else {}
        return before, got if isinstance(got, dict) else {"prompt": got}
    except ValueError:
        pass
    try:
        node = ast.parse(f"f({inner})", mode="eval").body
        args = {k.arg: ast.literal_eval(k.value) for k in node.keywords if k.arg}
        if node.args:
            first = ast.literal_eval(node.args[0])
            args = {**first, **args} if isinstance(first, dict) else {"prompt": first, **args}
        return before, args
    except (ValueError, SyntaxError, AttributeError, TypeError, MemoryError, RecursionError):
        return None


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
    if got:
        return _put(msg, tidy_args(agent, got[1]), got[0])
    c = MI._count(agent)
    due = _due(agent, g, c, text) if (c.get("nudged") or not text.strip()) and not c.get("made_for_it") else ""
    args = _own_call(agent, c, due)
    if args:                                               # told once, or no words at all: the app makes the call
        c["made_for_it"] = True
        return _put(msg, args)
    if not text.strip() and c["made"]:
        msg["content"] = _shown(agent, c)
    return False


# ------------------------------------------------------------------------------------------------ is it done
_CLAIMS = re.compile(r"(?i)\bhere(?:'s|’s| is| are| you go| you are| it is| they are)\b|\bas (?:you )?(?:asked|requested)\b|\b(?:done|finished|enjoy)\b|\b(?:changed|turned|drew|drawn|painted|edited|"
                     r"designed|recolou?red)\b|تفضل|إليك|اليك|هذه|هاهي|ها هي|(?:^|\s)(?:تم|لقد|أنشأت|انشأت|رسمت|صممت|عدلت|عدّلت|غيرت|غيّرت|"
                     r"جاهزة|جاهز)(?=[\s.!،]|$)")
_FAILED = re.compile(r"(?i)\b(?:sorry|won['’]t|can['’]t|couldn['’]t|not able|(?:was|were|is|are|has|have|did|do|does) not|(?:was|were|did|do|does)n['’]t|"
                     r"no picture|no image|declined|nothing was)\b|لا (?:أستطيع|استطيع|يمكن|أقدر|توجد|يوجد)|لم |تعذر|تعذّر|فشل|للأسف|عذر|آسف|غير متاح")
_HAS_AR_NOUN = re.compile(r"صور[ةه]|شعار|لوجو|لوغو|ملصق|بوستر|أيقون|ايقون")
_PICTURE_LIKE = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".pdf", ".html", ".pptx", ".docx")


def _claims(final: str) -> bool:
    from meshpool_harness.agent.core import claims_done
    return not _fails(final) and (claims_done(final) or bool(_CLAIMS.search(final)))


def _fails(final: str) -> bool:
    from meshpool_harness.agent.core import _SAYS_FAILED
    return bool(_FAILED.search(final) or _SAYS_FAILED.search(final))


def _to_change(agent, words: str) -> str:
    """The one picture this message is about: attached to it, or a file of the folder it names. "" for none or several."""
    said = str((getattr(agent, "_user_said", None) or [""])[-1] or "")
    att = [p for p in re.findall(r"saved at: (.+?)(?:\]|\. It(?:s| is)\b)", said) if _FILE.fullmatch(Path(p).name.replace(" ", "_"))]
    named = [p for p in _FILE.findall(words) if (Path(agent.ws.root) / p).is_file()]
    found = list(dict.fromkeys(att or named))
    return found[0] if len(found) == 1 else ""


def _for_sure(agent, words: str) -> bool:
    """The message asks for a picture and for nothing that is only called drawing ("draw me up a contract")."""
    return MI.asks(words, code=getattr(agent, "profile", "") == "code") and \
        bool(re.search(MI._NOUN, words, re.I) or MI._SUBJECT.search(words) or _HAS_AR_NOUN.search(words))


def _due(agent, g: dict, c: dict, final: str) -> str:
    """What this message still needs from make_image, when its last reply is `final`: "new", "rest", "change" or ""."""
    from meshpool_harness.agent.core import READ_ONLY, _recent_files
    if agent.plan or getattr(agent, "_is_grader", False) or getattr(agent, "_delegate_depth", 0) or c.get("no") or c.get("why") \
            or getattr(agent, "goal_active", False) or getattr(agent, "reports_to_agent", False) or not agent._turn_ask_is_own(g):
        return ""
    if _fails(final) or "```" in final or "<svg" in final or \
            final.rstrip(" *_)\"'\n").endswith(("?", "؟")) and not _claims(final):
        return ""
    if c["made"]:
        return "rest" if c["asked"] and c["made"] < min(c["asked"], MI.MOST) else ""
    words = own(agent)
    if _for_sure(agent, words) and (len(final) <= 600 or _claims(final)):    # drawn with code instead: an answer too
        return "" if _recent_files(agent.root, g.get("t0", 0), _PICTURE_LIKE) else "new"
    if getattr(agent, "profile", "") != "code" and not words.endswith(("?", "؟")) and _claims(final) and _to_change(agent, words) \
            and agent._turn_tools(g) <= set(READ_ONLY):
        return "change"
    return ""


def _own_call(agent, c: dict, due: str) -> dict:
    """The call as the user's own words make it, or {}."""
    words = own(agent)
    if due == "rest":                                      # more of the same; which others were meant is not guessed
        return {**c["last"], "n": min(c["asked"], MI.MOST) - c["made"]} if len(c["prompts"]) == 1 else {}
    if not due or len(words) > 1500:
        return {}
    out = {"prompt": words}
    if due == "change":
        out["image"] = _to_change(agent, words)
    elif c["asked"]:
        out["n"] = min(c["asked"], MI.MOST)
    return out


_NUDGE = {
    "new": "[meshpool] The user asked for a picture and none was made in this turn. Call make_image now. If you cannot, say so "
           "plainly in one sentence. Do not say that a picture is there.",
    "change": "[meshpool] No picture was changed in this turn. If the user asked for a change to the picture, call make_image now "
              "with its path in `image`. If not, answer them without saying that you changed anything.",
    "rest": "[meshpool] The user asked for {asked} pictures and {made} made. Call make_image now for the other {left}.",
    "why": "[meshpool] No picture was made: the make_image call failed (see its error above). Put the call right if you can, or "
           "tell the user plainly what went wrong. Do not say that a picture is there."}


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
    due = _due(agent, g, c, final) if offered else ""
    wrong = bool(c.get("why")) and not c["made"] and _claims(final)
    if (due or wrong) and not c.get("nudged") and not tools_off and not getattr(agent, "_pace_wrapped", False):
        c["nudged"] = True
        left = (c["asked"] or 0) - c["made"]
        agent.messages.append({"role": "user", "content": _NUDGE[due or "why"].format(
            asked=c["asked"], made=f"{c['made']} {'is' if c['made'] == 1 else 'are'}", left=left)})
        if len(final.strip()) <= 280:                      # it says what is not true: not kept as a draft either
            agent.emit({"type": "review_round", "malformed": True})
        return "again", final
    if c["made"]:
        n = _said_count(final)
        short = bool(c["asked"]) and c["made"] < c["asked"] and not _fails(final) and not re.search(rf"\b{c['made']}\b", final)
        from meshpool_harness.agent.core import _announces_action
        if short:
            return _end(agent, final, say(agent, "pic.part", numn=c["made"], numm=c["asked"]))
        if n and n != c["made"] or _announces_action(final):      # "I will now make it", when it is there
            return _end(agent, final, _shown(agent, c))
        return "", final
    if not offered and agent._net_off() and _for_sure(agent, own(agent)) and _claims(final) and \
            not _recent_files(agent.root, g.get("t0", 0), _PICTURE_LIKE):
        return _end(agent, final, say(agent, "pic.no_internet"))
    if c.get("no") and _claims(final):
        return _end(agent, final, say(agent, "pic.no_agreed"))
    if wrong:
        key, kw = c["why"]
        return _end(agent, final, say(agent, key, **kw))
    if due and (c.get("nudged") or _claims(final)):
        return _end(agent, final, say(agent, "pic.no_change" if due == "change" else "pic.none"))
    return "", final


def _said_count(final: str) -> int | None:
    """How many pictures the reply says there are, when it is more than one."""
    if re.search(r"(?i)\b(?:in all|total|altogether|so far|earlier)\b", final):
        return None
    m = _HOW_MANY.search(final)
    n = 2 if m and m["two"] else number(m["n"] or m["ar"]) if m else None
    return n if n and n > 1 else None


def _end(agent, final: str, sentence: str) -> tuple[str, str]:
    """The true sentence in place of a short wrong reply, or after a long one, which has more in it than the picture."""
    if len(final.strip()) <= 280:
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
