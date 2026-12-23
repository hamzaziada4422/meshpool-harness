"""make_image: a picture made, or an existing one changed, in a chat (G1).

The chat asks for it ("draw me a fox", "make the sky purple" with a picture attached); the account's own image model
makes it through the OpenAI-compatible /images/generations and /images/edits; the pictures are saved in the chat's
folder and shown in the reply with Download, Edit and Try again (ui/preview.js reads `image` on the files event).

  wanted(text)            does this message ask for a picture? The tool joins the chat's tools from then on.
  prepare(agent, args)    everything that can be wrong, found before any question and before anything is sent.
  agree(agent, job)       more than FREE pictures for one message: the price first, as a card.
  run(agent, job)         the calls, the files, the cost in the usage ledger, and what the model is told.
  mark(files, agent)      the turn's files that are made pictures, with what Try again asks for.

The deck engine has its own image client (engines/forge/design.py): it draws one 16:9 page picture and crops to it.
Prices are the ones it uses (engines/forge/assets/pictures.py)."""
from __future__ import annotations

import base64
import difflib
import io
import json
import re
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from meshpool_harness.core import tools as T
from meshpool_harness.core.tools import ToolError

NAME = "make_image"
FREE = 4                     # pictures one message may make before the price is asked about
MOST = 50                    # in one call; an image API takes at most PER_CALL at once
PER_CALL = 10
MAX_BYTES = 20 * 1024 * 1024
TIMEOUT_S = 300
SIZES = ("1024x1024", "1536x1024", "1024x1536")
NO_MODEL = ("This account has no image model, so no picture was made. Tell the user that in one sentence, and that a key "
            "or plan with an image model can be added in Settings. Do not draw it another way unless they ask.")

SCHEMA = T._fn(
    NAME, "Make a picture (photo, illustration, logo, icon, sticker, poster art), or change an existing one, with the "
          "account's image model. Use it whenever the user asks for a picture or for a change to one. Give `image` to "
          "change a picture they attached or one in the folder (also one you made): a new file is saved and the "
          "original is kept. For several versions of one idea use `n`, not several calls. The user sees the result in "
          "the chat. Not for charts or diagrams of data (draw those with code).",
    {"prompt": {"type": "string", "description": "What the picture shows, in full: subject, style, colours, any exact "
                                                 "words in it. For a change: what to change and what stays the same"},
     "image": {"type": "string", "description": "Optional: path or name of the picture to change"},
     "n": {"type": "integer", "description": "Optional: how many versions (default 1)"},
     "size": {"type": "string", "description": "Optional: 1024x1024 (square), 1536x1024 (wide) or 1024x1536 (tall)"},
     "background": {"type": "string", "description": "Optional: transparent, for a clear background"},
     "name": {"type": "string", "description": "Optional: a short file name, without the ending"}}, ["prompt"])


# ------------------------------------------------------------------------------------------------ is it asked for
_WORDS = ("picture pictures image images photo photos photograph illustration illustrations drawing drawings logo logos "
          "sticker stickers poster posters painting paintings sketch portrait cartoon artwork wallpaper avatar mascot "
          "banner thumbnail watercolor watercolour caricature clipart selfie infographic").split()
_ASK = re.compile(
    r"(?i)\b(?:" + "|".join(_WORDS) + r"|pics?|imgs?|icons?|emoji|memes?|flyers?|clip art|colou?ring page|book cover|"
    r"album cover|draw|paint|illustrate|png|jpe?g|webp|heic|"
    # the same ask in the other languages people write in here
    r"dessin\w*|dibuj\w*|imagen|imágen\w*|logotipo|bild(?:er)?|zeichn\w*|desenh\w*|imagem|immagin\w*|disegn\w*|resim|çiz)\b"
    r"|صور[ةهت]?|رسم|رسوم|شعار|لوج?و|لوغو|أيقون|ايقون|ملصق|بوستر|بوسطر|لوحة|كاريكاتير|خلفية")


def wanted(text: str) -> bool:
    """The message asks for a picture or is about one. Wide on purpose: a tool offered in vain costs a few tokens, one
    that is missing makes the agent say it cannot draw. A misspelled word counts ("ilustration", "pciture")."""
    text = str(text or "")[:4000]
    if _ASK.search(text):
        return True
    return any(difflib.get_close_matches(w, _WORDS, 1, 0.84) for w in set(re.findall(r"[a-z]{6,14}", text.lower())))


_MAKE = re.compile(
    r"(?i)\b(?:draw|paint|illustrate|sketch)\b.{0,12}\b(?:me|us|an?|the|my)\b"
    r"|\b(?:make|create|generate|design|draw|need|want|give|do)\b[^.?!\n]{0,40}\b(?:picture|image|photo|illustration|drawing|"
    r"painting|logo|icon|sticker|poster|avatar|mascot|wallpaper|artwork)s?\b(?=\s*(?:$|[.,!?]|of\b|for (?:my|our|a|the)\b|with\b|"
    r"showing\b|that\b|in\b))|ارسم|(?:صمم|اعمل|أنشئ|انشئ|ولد|ولّد|سو[ِي]?)[^.؟!\n]{0,20}(?:صور|شعار|لوجو|ملصق|بوستر|رسم)")


def asks(text: str) -> bool:
    """The message plainly asks for a picture to be made: a chat Auto gave to an outside agent, which has no image tool,
    comes to meshpool's own (ui/agent_api.py _office_to_own)."""
    return bool(_MAKE.search(str(text or "")[:4000]))


def in_chat(messages) -> bool:
    """A picture was already made in this chat ("now at night" after a restart is still about it)."""
    return any((c.get("function") or {}).get("name") == NAME for m in messages or [] if isinstance(m, dict)
               for c in m.get("tool_calls") or [] if isinstance(c, dict))


# ------------------------------------------------------------------------------------------------ the image model
_IMAGE_MODEL = re.compile(
    r"(?i)gpt-image|dall-?e|imagen|flux|stable-?diffusion|sdxl|\bsd-?3|seedream|recraft|ideogram|hidream|kandinsky|"
    r"playground-v|midjourney|nano-?banana|grok-imagine|(?:^|[-_/.])image(?:$|[-_/.:\d])")
_NOT_MAKER = re.compile(r"(?i)embed|vision|video|moderation|upscal|caption|classif|segment|to-text|(?:^|[-_/])ocr")
_EDIT_ONLY = re.compile(r"(?i)[-_/.](?:edit|kontext|inpaint|redux|fill)")
_BEST = ("gpt-image-2", "gpt-image-1.5", "gpt-image-1", "gpt-image-1-mini")


def _bare(model: str) -> str:
    return str(model).rsplit("/", 1)[-1]


def models(ids: list[str], edit: bool = False) -> list[str]:
    """The account's image models, best first. `ids`: what it lists; with no list, the ones meshpool knows are tried."""
    from engines.forge.assets import pictures as P
    named = list(P.settings()["models"])                  # the one chosen in the settings first
    if not ids:
        return named[:2]
    have = [i for i in ids if _IMAGE_MODEL.search(i) and not _NOT_MAKER.search(i)
            and (edit or not _EDIT_ONLY.search(i)) and not (edit and "dall-e-3" in i.lower())]
    order = [*named, *_BEST]

    def rank(i: str) -> tuple:
        b = _bare(i).lower()
        return (0 if edit and _EDIT_ONLY.search(i) else 1, next((k for k, n in enumerate(order) if b == n.lower()), 99))
    return sorted(have, key=rank)[:4]


def price_of(model: str) -> float:
    from engines.forge.assets import pictures as P
    return P.price_of(_bare(model))


# ------------------------------------------------------------------------------------------------ before it runs
def _size(v) -> str:
    """The size to ask for: as given, or a word for a shape, or "" (the image model's own choice)."""
    s = str(v or "").strip().lower().replace("×", "x").replace(" ", "")
    if re.fullmatch(r"\d{2,4}x\d{2,4}", s):
        return s
    m = re.fullmatch(r"(\d{1,2}):(\d{1,2})", s)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return SIZES[0] if a == b else SIZES[1] if a > b else SIZES[2]
    return next((z for w, z in (("square", SIZES[0]), ("land", SIZES[1]), ("wide", SIZES[1]), ("horiz", SIZES[1]),
                                ("port", SIZES[2]), ("tall", SIZES[2]), ("vert", SIZES[2])) if w in s), "")


def _nearest(size: str) -> str:
    w, h = map(int, size.split("x"))
    return min(SIZES, key=lambda z: abs(int(z.split("x")[0]) / int(z.split("x")[1]) - w / max(h, 1)))


def _source(agent, name: str) -> dict:
    """The picture to change: {"name", "data", "mime"}. Only one from the chat's folder, a folder the user added, or the
    files they attached; anything else would be sent to the image service because a page or a file said to."""
    from meshpool_harness import attach_notes as AN
    from meshpool_harness import config as C
    raw = str(name).strip().strip("\"'`")
    raw = T.expand_path(T.fix_win_path(re.sub(r"^file://(?:localhost)?(?=/)", "", raw)))
    base = Path(raw.replace("\\", "/")).name
    ws = agent.ws
    own = [Path(ws.root), *map(Path, getattr(ws, "extra_roots", []) or [])]
    kept = [Path(p) for p in C.upload_roots(agent.id)]
    tries = [Path(raw)] if Path(raw).is_absolute() else [r / raw for r in own + kept]
    if not Path(raw).is_absolute():
        tries += [r / base for r in kept + own]
    found = next((p for p in tries if p.is_file()), None)
    if found is None and base:                             # "Logo.PNG" for logo.png: the same file, said another way
        found = next((p for r in kept + own if r.is_dir() for p in r.iterdir()
                      if p.name.lower() == base.lower() and p.is_file()), None)
    if found is None:
        raise ToolError(f"The picture {base or raw} was not found in this chat's folder or its attachments. Ask the "
                        "user to attach it, or give its exact name.")
    real = found.resolve()
    inside = any(real == r or r in real.parents for r in (x.resolve() for x in own + kept))
    if not inside and not getattr(ws, "anywhere", False):  # Bypass permissions: no folder limit
        raise ToolError(f"{base} is not in this chat's folder or its attachments, so it was not sent. Ask the user to "
                        "attach it to a message.")
    data = real.read_bytes()
    kind = _kind(data)
    if kind not in ("png", "jpeg", "webp") or len(data) > MAX_BYTES:
        data = _smaller(AN.as_png(data) or b"")
        kind = _kind(data)
    if not data:
        raise ToolError(f"{base} is not a picture that can be opened, so it was not sent.")
    return {"name": found.name, "data": data, "mime": "image/" + kind}


def _kind(data: bytes) -> str:
    """png, jpeg, webp, gif or another picture format; "" for a file that is not a picture."""
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)) as im:
            return str(im.format or "").lower()
    except Exception:  # noqa: BLE001 - not a picture
        return ""


def _smaller(png: bytes) -> bytes:
    from PIL import Image
    if len(png) <= MAX_BYTES:                              # b"" too: not a picture
        return png
    with Image.open(io.BytesIO(png)) as im:
        im.thumbnail((3000, 3000))
        out = io.BytesIO()
        im.save(out, "PNG")
        return out.getvalue()


def prepare(agent, args: dict) -> dict:
    """The job, or a ToolError in plain words. Nothing is sent and nothing is asked here."""
    from meshpool_harness import transcribe as TR
    prompt = str(args.get("prompt") or "").strip()
    if not prompt:
        raise ToolError("make_image needs a prompt: what the picture shows.")
    src = _source(agent, args["image"]) if str(args.get("image") or "").strip() else None
    base, key = TR._endpoint()
    if not base:
        raise ToolError(NO_MODEL)
    found = models(agent._wait(TR.endpoint_models, base, key), edit=bool(src)) or \
        models(agent._wait(TR.endpoint_models, base, key, True), edit=bool(src))      # a new key or plan since the last look
    if not found:
        raise ToolError(NO_MODEL)
    bg = str(args.get("background") or "").strip().lower()
    return {"prompt": prompt[:30000], "src": src, "models": found, "base": base.rstrip("/"), "key": key,
            "n": max(1, min(int(args.get("n") or 1), MOST)), "size": _size(args.get("size")),
            "background": "transparent" if re.search(r"transp|clear|none|alpha", bg) else "",
            "name": str(args.get("name") or "")}


# ------------------------------------------------------------------------------------------------ the price
def _count(agent) -> dict:
    """The pictures of this message so far: {"made", "agreed"}; starts again with each message."""
    c = agent.__dict__.setdefault("_pictures", {})
    if c.get("turn") != getattr(agent, "_turn_no", 0):
        c.clear()
        c.update(turn=getattr(agent, "_turn_no", 0), made=0, agreed=FREE)
    return c


def _coming(agent, call_id: str, n: int) -> int:
    """This call's pictures and those of the make_image calls after it in the same step: one question for them all."""
    calls = next((m.get("tool_calls") for m in reversed(getattr(agent, "messages", None) or [])
                  if m.get("role") == "assistant"), None) or []
    at = next((i for i, c in enumerate(calls) if call_id and c.get("id") == call_id), None)
    if at is None:
        return n
    for c in calls[at + 1:]:
        f = c.get("function") or {}
        if f.get("name") == NAME:
            try:
                n += max(1, min(int((json.loads(f.get("arguments") or "{}") or {}).get("n") or 1), MOST))
            except (ValueError, TypeError, AttributeError):
                n += 1
    return n


def agree(agent, job: dict, call_id: str = "") -> tuple[bool, str]:
    """(go on, the user's note). Up to FREE pictures for one message are simply made. Beyond that the count and the price
    are shown first; where nothing asks (Skip and Bypass permissions) they are said in the chat as the work starts."""
    from meshpool_harness import config as C
    from meshpool_harness.agent.core import _sandbox_auto_on
    from meshpool_harness.core import permrules as PR
    c = _count(agent)
    n = _coming(agent, call_id, job["n"])
    each = price_of(job["models"][0])
    over = c["made"] + n > c["agreed"]
    skip = agent.mode in C.SKIP_MODES
    every = agent.mode == "ask" and not _sandbox_auto_on()       # Settings: ask before every command and change
    if not over and not (every and not skip):
        return True, ""
    what, cost = f"{n} pictures" if n > 1 else "a picture", f"${n * each:.2f}"
    if skip:
        agent.emit({"type": "status", "text": f"Making {what} for about {cost}."})
        c["agreed"] = max(c["agreed"], c["made"] + n)
        return True, ""
    if not agent.approve:
        return False, (f"Nobody is here to agree to the price of {what} (about {cost}). Up to {FREE} for one message "
                       "need no answer.")
    lines = [f"Each picture costs about ${each:.2f}."]
    if c["made"]:
        lines.append(f"{c['made']} already made for this message.")
    decision, note = PR.approve_with_scope(agent.approve, "mcp", f"Make {what} for about {cost}?",
                                           "\n".join(lines) + "\n\nDetails:\n" + job["prompt"][:3000], "once")
    if decision not in ("yes", "always", "save"):
        return False, note or ""
    c["agreed"] = max(c["agreed"], c["made"] + n)
    return True, note or ""


# ------------------------------------------------------------------------------------------------ the calls
def _form(fields: dict, src: dict) -> tuple[bytes, str]:
    mark = uuid.uuid4().hex
    out = [f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    ext = src["mime"].split("/")[1].replace("jpeg", "jpg")
    out += [f'--{mark}\r\nContent-Disposition: form-data; name="image"; filename="picture.{ext}"\r\n'
            f"Content-Type: {src['mime']}\r\n\r\n".encode(), src["data"], f"\r\n--{mark}--\r\n".encode()]
    return b"".join(out), f"multipart/form-data; boundary={mark}"


def _send(job: dict, fields: dict, source: str) -> tuple[int, dict, list[bytes]]:
    """One image call: (status, answer, pictures). What it cost goes in the ledger here, so a call that finishes after
    Stop is counted too. A spending limit it would pass stops the turn, as for any model call."""
    from meshpool_harness import transcribe as TR
    from meshpool_harness.core import endpoint as EP
    from meshpool_harness.core import usage
    model, each = fields["model"], price_of(fields["model"])
    if job["src"]:
        body, ctype = _form(fields, job["src"])
    else:
        body, ctype = json.dumps(fields).encode(), "application/json"
    url = EP.with_query(f"{job['base']}/images/{'edits' if job['src'] else 'generations'}")
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={**TR._headers(job["base"], job["key"]), "Content-Type": ctype})
    with usage.reserve(model, base=job["base"], usd=each * int(fields["n"])):
        try:
            with EP.urlopen(req, timeout=TIMEOUT_S) as r:
                st, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            st, raw = e.code, e.read()
        except Exception as e:  # noqa: BLE001 - no answer: said in plain words by the caller
            usage.record_failed(model, base=job["base"], source=source, why=type(e).__name__)
            return 0, {"error": {"message": f"{type(e).__name__}: {e}"[:300]}}, []
        try:
            d = json.loads(raw.decode("utf-8", "replace"))
            d = d if isinstance(d, dict) else {}
        except ValueError:
            d = {}
        pics = _pictures(d) if st == 200 else []
        if st == 200:
            cost = each * max(len(pics), 1)
            usage.record(model, d.get("usage") if isinstance(d.get("usage"), dict) else None, base=job["base"],
                         source=source, request_chars=len(job["prompt"]),
                         extra={"cost": cost, "budget_cost": cost, "price_src": "picture", "pictures": len(pics)})
    return st, d, pics


def _pictures(d: dict) -> list[bytes]:
    out = []
    for row in d.get("data") or []:
        if not isinstance(row, dict):
            continue
        b = row.get("b64_json") or row.get("url") or ""
        try:
            if str(b).startswith("http"):
                from engines.forge.design import _get_bytes
                data = _get_bytes(b, 120) or b""
            else:
                data = base64.b64decode(str(b).split(",", 1)[-1])
        except ValueError:
            data = b""
        if data and _kind(data):
            out.append(data)
    return out


_NO_SUCH = re.compile(r"(?i)model_not_|(?:invalid|unknown|unsupported|no such) model|model\b.{0,90}(?:does not exist|"
                      r"not (?:exist|found|available|enabled|supported|allowed)|no access)|not have access to (?:the )?model")


def _message(d: dict) -> str:
    e = d.get("error")
    m = e.get("message") if isinstance(e, dict) else e or d.get("message") or d.get("detail")
    return " ".join(str(m or "").split())


def _missing(st: int, d: dict) -> bool:
    """The account cannot use this image model (or the service makes no pictures at all)."""
    code = str((d.get("error") or {}).get("code") or "") if isinstance(d.get("error"), dict) else ""
    return st in (404, 405) or st in (400, 403) and bool(_NO_SUCH.search(f"{code} {_message(d)}"))


def _why(st: int, d: dict, base: str) -> str:
    """One plain sentence for a call that failed: no codes, no JSON."""
    from urllib.parse import urlparse

    from meshpool_harness.core import errtext as ET
    said, host = _message(d), urlparse(base).hostname or ""
    low = (said + " " + json.dumps(d.get("error") or "")).lower()
    if re.search(r"safety|moderation|content.?policy|content filter", low):
        return ("The image service did not make this picture: its safety rules do not allow this request. Tell the "
                "user, and offer a version that leaves out what was refused.")
    if st == 402 or re.search(r"insufficient_quota|out of credit|budget.{0,20}exceed|billing", low):
        return ET.out_of_credit(host).replace(", then press Try again", ", then ask again")
    if st == 429:
        return "The image service is busy or this account's limit for pictures was reached. Try again in a minute."
    if st == 401:
        return ET.key_rejected(host)
    if st == 0:
        return "The image service did not answer. Check the internet connection and try again."
    if st == 200:
        return "The image service answered without a picture. Try again."
    if st == 413:
        return "The picture is too large for the image service. Make it smaller and try again."
    if 400 <= st < 500 and said and not re.search(r"[{}<>]|https?:", said):
        return "The image service did not accept this request. It said: " + said[:240]
    return "The image service had a problem, so this did not work. Try again in a minute."


def _batch(agent, job: dict, left: int) -> tuple[list[bytes], str]:
    """One successful call's pictures, or ([], the plain reason). What a model does not take (a size, several at once, a
    clear background) is asked for the way it does, and the next of the account's image models is tried when one cannot."""
    job.setdefault("per", PER_CALL)
    why, clear = NO_MODEL, False
    while job["models"]:
        model = job["models"][0]
        f = {"model": model, "prompt": job["prompt"], "n": min(left, job["per"])}
        if job["size"]:
            f["size"] = job["size"]
        if job["background"]:
            f["background"] = job["background"]
        st, d, pics = agent._wait(_send, job, f, agent._src())
        if pics:
            return pics, ""
        said = _message(d).lower()
        if _missing(st, d):
            if job["src"] and "gpt-image" not in model.lower() and not _NO_SUCH.search(said):
                why = "The image model on this account can make new pictures, but it cannot change an existing one."
        elif st == 400 and job["background"] and re.search(r"background|transparen", said):
            clear = True
        elif st == 400 and job["size"] and re.search(r"\bsize|dimension|resolution|aspect", said):
            near = _nearest(job["size"])
            job["size"] = near if near != job["size"] else ""
            continue
        elif st == 400 and f["n"] > 1 and re.search(r"\bn\b|number of images|one image|n=1", said):
            job["per"] = 1
            continue
        else:
            return [], _why(st, d, job["base"])
        job["models"] = job["models"][1:]
    return [], ("The image model on this account cannot make a clear background, so nothing was made. Ask the user if a "
                "plain white one will do." if clear else why)


# ------------------------------------------------------------------------------------------------ the files
_LEAD = re.compile(r"(?i)^(?:please\s+)?(?:(?:make|create|draw|generate|design|paint)\s+)?(?:me\s+)?(?:(?:an?|the)\s+)?"
                   r"(?:(?:\w+\s+)?(?:picture|image|photo|illustration|drawing)\s+of\s+)?(?:(?:an?|the)\s+)?"
                   r"(?:(?:ارسم|[أا]نشئ|صمم|اعمل)\s+)?(?:لي\s+)?(?:(?:\d+\s+)?صور[ةه]?\s+)?")


def _stem(job: dict) -> str:
    """A name a person recognises: the one asked for, the changed picture's own, else the first words of the prompt."""
    s = re.sub(r"\.(?:png|jpe?g|webp|gif)$", "", job["name"], flags=re.I)
    if not s and job["src"]:
        s = re.sub(r"(?: edited| معدلة)?(?: \d+)?$", "", Path(job["src"]["name"]).stem)
        s += " معدلة" if re.search(r"[\u0600-\u06ff]", s) else " edited"
    if not s:
        s = _LEAD.sub("", re.split(r"[\n.;:,]", job["prompt"], maxsplit=1)[0]) or job["prompt"]
    s = " ".join(re.sub(r"[^\w\s-]", " ", s).split())
    s = s[:48].rsplit(" ", 1)[0] if len(s) > 48 and " " in s[:48] else s[:48]
    return "picture" if not s.strip("-_ ") or T.reserved_name(s) else s


def _save(root: Path, stem: str, data: bytes) -> Path:
    ext = {"jpeg": "jpg", "webp": "webp", "gif": "gif"}.get(_kind(data), "png")
    for i in range(1, 10000):
        p = root / (f"{stem}.{ext}" if i == 1 else f"{stem} {i}.{ext}")
        try:
            with p.open("xb") as f:                         # never over a file that is there
                f.write(data)
            return p
        except FileExistsError:
            continue
    raise ToolError("The picture could not be saved in this folder.")


def run(agent, job: dict) -> str:
    """Make the pictures and say what was saved. Those made before a failure are kept and said."""
    from PIL import Image
    c, root = _count(agent), Path(agent.ws.root)
    made, why, stem = [], "", _stem(job)
    ask = {"prompt": job["prompt"], **{k: job[k] for k in ("size", "background") if job[k]},
           **({"from": job["src"]["name"]} if job["src"] else {})}
    t_end = time.time() + 3 * TIMEOUT_S
    while len(made) < job["n"] and not why:
        if job["n"] > 1:
            agent._status(f"Making picture {len(made) + 1} of {job['n']}")
        pics, why = _batch(agent, job, job["n"] - len(made))
        for data in pics[:job["n"] - len(made)]:
            try:
                p = _save(root, stem, data)
            except OSError as e:
                raise ToolError(f"The picture could not be saved in this folder: {e.strerror or 'it did not work'}.")
            made.append((p, data))
            c["made"] += 1
            agent.__dict__.setdefault("_made_pictures", {})[str(p.resolve())] = ask
        if not why and time.time() > t_end:
            why = "The image service is very slow now, so the rest were left out. Try again later."
    if not made:
        raise ToolError(why)
    lines, filled = [], False
    for p, data in made:
        with Image.open(io.BytesIO(data)) as im:
            lines.append(f"Saved {p.name} ({im.width}x{im.height})")
            filled |= bool(job["background"]) and im.convert("RGBA").getextrema()[3][0] == 255
    if filled:
        lines.append("The image model did not give a clear background. Tell the user so.")
    if len(made) < job["n"]:
        lines.append(f"Only {len(made)} of {job['n']} were made. {why}")
    lines.append("The user already sees every picture in the chat, with Download, Edit and Try again under it. Answer in "
                 "one short sentence; do not show, link or describe the pictures again.")
    return "\n".join(lines)


def mark(files: list, agent) -> None:
    """Rows of the turn's "files" event that are pictures made here get "image": what Try again asks for."""
    made = getattr(agent, "_made_pictures", None) or {}
    for f in files if made else []:
        ask = made.get(str(f.get("abs") or ""))
        if ask:
            f["image"] = ask
