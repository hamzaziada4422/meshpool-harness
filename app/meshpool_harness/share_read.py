"""What a chat says, read from its record for a file that goes to someone else (share_html.py, share_docx.py).

read(chat) -> {title, rtl, parts, not_inside}; parts in the order of the chat:
  {"kind": "q", "blocks": [...], "files": [names]}   {"kind": "steps", "steps": [words]}   {"kind": "a", "blocks": [...]}
The blocks are those of share_md.py, with three changes: a picture is ("img", {"data", "ext"}, words) when it is inside
the file, a link has only an address that others can open, and every text went through Cleaner.text.

What never goes in: folders of this computer, keys and passwords, hidden notes, status lines, thoughts, checks, errors,
the name of the model, an answer that was taken back."""
from __future__ import annotations

import base64
import io
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import unquote

from meshpool_harness import share_md as MD
from meshpool_harness.redact import _BEARER, _PATTERNS, _URL_PASS, HIDDEN

_ATT = re.compile(r"\n*Attached files \((in [^)\n]*)\): ([^\n]*)")
_GOES_ON = {"Continue working toward the goal.", "Continue where you left off."}      # sent by the app, not a question
_GOAL = re.compile(r"\n*^\W*GOAL:\s*(?:DONE|CONTINUE|READY|NEEDS YOU|BLOCKED)\b.*$", re.I | re.M)
_ARABIC = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")
_LATIN = re.compile("[A-Za-z\u00c0-\u024f\u0370-\u052f]")
PICTURES = {"png", "jpg", "jpeg", "gif", "webp", "bmp", "svg"}
PICTURE_MAX = 40_000_000
MADE_SHOWN = 6                      # pictures a turn made that the answer does not name: shown under it, up to this many


class Nothing(ValueError):
    """There is nothing to export; the message is for the person."""


def is_rtl(text: str, base: bool = False) -> bool:
    """Is this text read from the right? A text with no letters goes the way of the document."""
    ar, la = len(_ARABIC.findall(text)), len(_LATIN.findall(text))
    return base if not ar and not la else ar * 3 >= la if base else ar > la


# ---------------------------------------------------------------------------------------------- what is taken out
_NAME = (r"[A-Za-z0-9_.-]*(?:api[ _-]?key|access[ _-]?key|secret|token|passw(?:or)?d|passphrase|pwd|private[ _-]?key|auth[ _-]?key)s?"
         r"(?:_[A-Za-z0-9_]+|\d+)?")
_ASSIGN = re.compile(r"(?i)(?<![A-Za-z0-9_.-])(" + _NAME + r")([\"'`*_]{0,3}\s*(=|:)\s*[\"'`*]{0,3})(?!(?:bearer|token|basic)\b)([^\s\"'`*,;|<>()]{6,})(.?)")
_NOT_A_SECRET = re.compile(r"[$%{\[]|your|xxx|\.\.\.|\u2026|[A-Za-z_][\w.]*[(\[]", re.I)      # $TOKEN, YOUR_KEY, a placeholder, a call in code
_SEG = r"[^\s/\\:*?\"'<>|`()\[\],;\u060c\u061b]+"
_WINSEG = _SEG + r"(?: " + _SEG + r"){0,4}"
_NIXSEG = _SEG + r"(?: (?=[A-Z0-9(&-])" + _SEG + r"){0,4}"
_USER = {"home", "users"}
_START = (r"(?:file:/{2,3}(?:localhost/)?(?=[/A-Za-z])/?(?:[A-Za-z]:/)?"
          r"|(?<![\w.:/\\~%-])(?:/(?:private/)?(?:home|Users|root|tmp|var/folders|var/tmp|mnt|media|Volumes)(?![\w.-])"
          r"|~(?=[/\\]\w))"
          r"|(?<![A-Za-z0-9])(?:[A-Z]:[\\/](?![\\/]?\s)|[a-z]:[\\/](?=[Uu]sers[\\/])))")
_PATH = re.compile(_START + r"(?:[/\\]*" + _WINSEG + r"(?=\\)|[/\\]*" + _NIXSEG + r"(?=/))*(?:[/\\]*" + _SEG + r")?[/\\]*")
_UNC = re.compile(r"\\\\[\w.-]+(?:\\" + _WINSEG + r")*\\(" + _SEG + r"\.\w{1,5})\b")


class Cleaner:
    """Takes out of a text what belongs to this computer and not to the reader."""

    def __init__(self, roots=()):
        self.roots = []
        for r in [*roots, _home(), _env("MESHPOOL_HOME"), tempfile.gettempdir()]:
            for x in {str(r or ""), _real(r)}:
                if len(x) > 4 and x not in self.roots:
                    self.roots += [x, x.replace("\\", "/")] if "\\" in x else [x]
        self.roots.sort(key=len, reverse=True)
        self.root_rx = re.compile("(?<![\\w.:/\\\\-])(?:" + "|".join(map(re.escape, self.roots)) + r")(?![\w.-])" if self.roots else r"(?!)")
        self.homes = {_home(), _real(_home())}
        self.keys = sorted(_own_keys(), key=len, reverse=True)

    def secrets(self, text: str) -> str:
        """Keys and passwords, before the text is read as Markdown: "password: **hunter22**" is one thing."""
        for k in self.keys:
            text = text.replace(k, HIDDEN)
        for rx in _PATTERNS:
            text = rx.sub(HIDDEN, text)
        text = _URL_PASS.sub(r"\1" + HIDDEN + r"\3", _BEARER.sub(r"\1" + HIDDEN, text))
        return _ASSIGN.sub(self._value, text)

    @staticmethod
    def _value(m) -> str:
        value, after = m.group(4), m.group(5)
        if value == HIDDEN or _NOT_A_SECRET.match(value) or after == "(" or value.lower().startswith(m.group(1).lower()):
            return m.group(0)
        if value.isdigit() and len(value) < 9 and "pass" not in m.group(1).lower() and "pwd" not in m.group(1).lower():
            return m.group(0)                                   # max_tokens = 128000
        if value.rstrip(".").isalpha() and m.group(3) == ":" and after == " ":
            return m.group(0)                                   # "Token: something that ...": a sentence, not a value
        end = value[len(value.rstrip(".")):]
        return m.group(1) + m.group(2) + HIDDEN + end + after

    def text(self, s: str) -> str:
        """The folders of this computer: only the name at the end of a path stays."""
        if "/" not in s and "\\" not in s:
            return s
        s = self.root_rx.sub(lambda m: "~" if m.group(0) in self.homes else "/tmp/" + re.split(r"[\\/]", m.group(0).rstrip("\\/"))[-1], s)
        s = _UNC.sub(lambda m: m.group(1), s)
        return _PATH.sub(_last, s)


def _last(m) -> str:
    """The end of a path. A home folder is "~": its last name is the person's."""
    p = re.sub(r"^file:/*(?:localhost/)?", "/", m.group(0))
    end = "/" if len(p) > 1 and p[-1] in "/\\" else ""
    xs = [x for x in re.split(r"[\\/]+", re.sub(r"^/?[A-Za-z]:", "", p)) if x]
    if xs and xs[0].lower() == "private":
        xs = xs[1:]
    if xs and xs[0].lower() == "mnt" and len(xs) > 2 and len(xs[1]) == 1:       # /mnt/c/Users/...
        xs = xs[2:]
    if not xs:
        return m.group(0)
    if xs[0].lower() in _USER and len(xs) <= 2 or xs == ["root"]:
        return "~" + end
    if xs[0] == "~" and len(xs) == 1 or len(xs) == 1 and xs[0] in ("tmp", "mnt", "media", "Volumes"):
        return m.group(0)
    return xs[-1] + end


def _env(k: str) -> str:
    return os.environ.get(k, "")


def _home() -> str:
    try:
        return str(Path.home())
    except (RuntimeError, OSError):
        return ""


def _real(p) -> str:
    try:
        return str(Path(p).resolve()) if p else ""
    except (OSError, ValueError, RuntimeError):
        return ""


def _own_keys() -> set:
    """The keys this app is set up with, as they are."""
    from meshpool_harness import config as C
    try:
        vals = dict(C.read())
    except Exception:  # noqa: BLE001 - a settings file that cannot be read holds no key that could be shown
        vals = {}
    rows = [*vals.items(), *os.environ.items()]
    return {str(v) for k, v in rows if re.search(r"(?:KEY|TOKEN|SECRET|PASSWORD)$", str(k), re.I) and len(str(v)) >= 8
            and not re.search(r"[\s/\\]", str(v))}


# ---------------------------------------------------------------------------------------------- the record
def record(chat: str) -> dict | None:
    """{events, title, workdir} of a chat, open or not; None when there is none. A chat is not started for it."""
    from meshpool_harness.ui import agent_api as A
    if not isinstance(chat, str) or not re.fullmatch(r"[\w-]+", chat) or chat in A.DELETED:
        return None
    meta = A.read_meta(chat)
    s = A.LIVE.get(chat)
    if s is not None:
        with s.lock:
            evs = [dict(e, i=i) for i, e in enumerate(s.events)]
        root = str(getattr(s, "workdir", "") or "")
    else:
        if meta.get("deleted") or not (A.SESSIONS / chat).is_dir():
            return None
        saved = A._saved(chat) or {}
        evs = (A._transcript(chat) or {}).get("events") or A.events_from_messages(A.saved_messages(chat))
        evs = [dict(e, i=i) for i, e in enumerate(evs)]
        root = str(saved.get("workdir") or "")
    title = str(meta.get("title") or "").strip()
    if not title:
        first = next((str(e.get("text") or "") for e in evs if e.get("type") == "user" and not e.get("steer")), "")
        title = A.nice_title(first) if first else ""
    return {"events": evs, "title": title, "workdir": root}


def _said(text) -> str:
    """An answer without the lines that are for the app (the page's stripGoal and hideCtx)."""
    from meshpool_harness import assistant as AS
    return _GOAL.sub("", AS.strip_notes(AS.strip_hidden(str(text or ""))).replace("\u200b", "")).strip("\n").rstrip()


def _asked(text) -> tuple[str, list]:
    """(what the person typed, the files they attached)"""
    from meshpool_harness import assistant as AS
    from meshpool_harness import chat_titles as CT
    t = AS.strip_hidden(str(text or "")).replace("\u200b", "")
    files = [f.strip() for m in _ATT.finditer(t) for f in m.group(2).split(", ") if f.strip()]
    return CT.panel_ask(_ATT.sub("", t))[1].strip(), files


def _turns(evs: list) -> list:
    """The chat as it stands now: [{"i": number of the question, "items": [["q"|"a"|"step", ...]], "files", "made"}]"""
    turns, cur = [], None
    names: dict = {}

    def answers(final=True):
        return [x for x in cur["items"] if x[0] == "a" and x[1] and (not final or not x[2].get("has_tools"))]
    for e in evs:
        t = e.get("type")
        if t == "user" and not (cur and str(e.get("text") or "").strip() in _GOES_ON):
            if e.get("steer") and cur:
                text, files = _asked(e.get("text"))
            else:
                text, files = _asked(e.get("text"))
                cur = {"i": e.get("i"), "items": [], "files": [], "made": [], "back": [], "glue": False}
                turns.append(cur)
            cur["files"] += files + [str(x) for x in e.get("images") or [] if isinstance(x, str)]
            cur["items"].append(["q", text, {"files": files}])
            continue
        if cur is None:
            if t != "assistant":
                continue
            cur = {"i": None, "items": [], "files": [], "made": [], "back": [], "glue": False}
            turns.append(cur)
        if t == "assistant" and not e.get("look"):
            text, last = _said(e.get("text")), (answers() or [None])[-1]
            if not text:
                continue
            if e.get("append") and last:                         # a line that belongs to the answer above it
                last[1] = last[1].rstrip() + "\n\n" + text
                cur["back"] = [x for x in cur["back"] if x is not last]
            elif cur["glue"] and last:                           # the answer was cut and goes on
                last[1] = last[1] + (" " if last[1][-1:].isalpha() and text[:1].isalpha() and last[1].count("```") % 2 == 0 else "") + text
            else:
                if not e.get("has_tools"):
                    for x in cur["back"]:                        # the new answer is here: the one taken back goes
                        x[1] = ""
                    cur["back"] = []
                cur["items"].append(["a", text, e])
            cur["glue"] = False
        elif t in ("reply_superseded", "review_round"):
            last = (answers() or [None])[-1]
            if last and e.get("kind") != "more":
                if e.get("malformed"):
                    last[1] = ""
                else:
                    cur["back"].append(last)
        elif t == "reply_continues":
            cur["glue"] = True
        elif t == "reply_trim":
            if last := (answers() or [None])[-1]:
                last[1] = _said(e.get("text"))
        elif t == "tool_start":
            step = ["step", e, {}]
            names[str(e.get("id"))] = step
            cur["items"].append(step)
        elif t == "tool_end":
            if step := names.get(str(e.get("id"))):
                step[2] = e
        elif t == "question_done" and e.get("text") and e.get("source") != "stopped":
            cur["items"].append(["step", {"said": str(e["text"])}, {}])
        elif t == "files":
            cur["made"] += [f for f in e.get("files") or [] if isinstance(f, dict) and f.get("new", True) and f.get("name")]
    return turns


_SHOWS = {"web_search": "Searched the web", "web_research": "Researched", "fetch_url": "Read a page", "web_fetch": "Read a page",
          "read_file": "Read", "read": "Read", "write_file": "Wrote", "write": "Wrote", "edit": "Edited", "grep": "Searched for",
          "glob": "Listed", "use_skill": "Used a skill", "todo_write": "Updated the plan", "delegate_task": "Handed off a part",
          "run_subtasks": "Handed off parts"}


def _step(e: dict, end: dict, root) -> str:
    """A step in plain words: what the chat's step list says, never a command or its output."""
    if e.get("said"):
        return " ".join(e["said"].split())
    name = str(e.get("name") or "")
    try:
        from meshpool_harness.agent.core import plain_step
        p = e.get("plain") or plain_step(name, e.get("summary") or "", bool(e.get("mcp")), root)
    except Exception:  # noqa: BLE001 - a title is a help, never a reason to fail
        p = None
    ok = end.get("ok", True)
    short = name.split("__", 2)[-1] if name.startswith("mcp__") else name
    if short in _SHOWS:                                          # these say what they were about: words, an address, a file
        s = " ".join(str(e.get("summary") or "").split("\n")[0].split())
        s = "" if s[:1] in "{[" else s[:160]
        out = _SHOWS[short] + (f": {s}" if s and short not in ("todo_write", "use_skill") else "")
    elif isinstance(p, dict) and p.get("done"):
        out = str(p["done"] if ok else p.get("base") or p["done"])
    else:
        out = "Used a tool"
    return out + ("" if ok else " (not run)" if end.get("denied") else " (did not work)")


# ---------------------------------------------------------------------------------------------- the document
def read(chat: str, reply=None, steps: bool = False) -> dict | None:
    """The chat, or the answer to the question with event number `reply`, ready to be written. None: no such chat."""
    rec = record(chat)
    if rec is None:
        return None
    turns = _turns(rec["events"])
    if reply is not None:
        turns = [t for t in turns if t["i"] == reply and isinstance(reply, int) and not isinstance(reply, bool)]
        if not turns:
            raise Nothing("That reply is no longer in this chat. Open the chat again and choose the reply once more.")
    if not any(x[0] == "a" and x[1] for t in turns for x in t["items"]):
        raise Nothing("There is nothing to export yet: this chat has no answer." if reply is None else
                      "There is nothing to export here: this message has no answer.")
    clean, pics = Cleaner([rec["workdir"]]), _Pictures(rec["workdir"])
    say = lambda s: clean.text(clean.secrets(MD.plain(s)))       # noqa: E731
    parts, prose = [], []
    for t in turns:
        run: list = []
        for kind, x, more in t["items"]:
            if kind == "step":
                run.append(say(_step(x, more, rec["workdir"])))
                continue
            if not x and not more.get("files"):
                continue
            if kind == "q" and reply is not None:
                continue
            if steps and run:
                parts.append({"kind": "steps", "steps": list(dict.fromkeys(run))})
            run = []
            bl = (MD.typed if kind == "q" else MD.blocks)(clean.secrets(x))
            bl = _walk(bl, clean, pics)
            prose.append(MD.words(bl))
            files = [_name(f) for f in more.get("files") or []] if kind == "q" else []
            if parts and parts[-1]["kind"] == kind:              # said in two goes: one question, one answer
                parts[-1]["blocks"] += bl
                parts[-1].setdefault("files", []).extend(files)
            else:
                parts.append({"kind": kind, "blocks": bl, "files": files})
        if steps and run:
            parts.append({"kind": "steps", "steps": list(dict.fromkeys(run))})
        last = next((p for p in reversed(parts) if p["kind"] == "a"), None)
        new = [f for f in t["made"] if _ext(f["name"]) in PICTURES - {"svg"} and not pics.has(f.get("abs") or f.get("path"))]
        if last and 0 < len(new) <= MADE_SHOWN:                  # the chat shows them as cards under the answer
            for f in new:
                if got := pics.get(str(f.get("abs") or f.get("path"))):
                    last["blocks"].append({"t": "p", "in": [("img", got, say(Path(f["name"]).stem))]})
    out, seen = [], set()
    for t in turns:
        for f in [*t["files"], *[str(m.get("abs") or m.get("path")) for m in t["made"]]]:
            key = pics.path(f) or f
            if pics.has(f) or key in seen or _name(f) in out:
                continue
            seen.add(key)
            out.append(_name(f))
    title = " ".join(say(rec["title"]).split())
    return {"title": title, "rtl": is_rtl(" ".join(prose)), "parts": parts, "not_inside": out, "one": reply is not None}


def _name(f: str) -> str:
    return MD.plain(re.split(r"[\\/]", str(f).rstrip("\\/"))[-1]) or "file"


def _ext(name: str) -> str:
    return str(name).rsplit(".", 1)[-1].lower() if "." in str(name) else ""


def web_address(u: str) -> str:
    """The address when it is one that others can open, else ""."""
    u = str(u or "").strip()
    if re.match(r"(?i)https?://[^\s/?#]", u) or re.match(r"(?i)mailto:[^\s@]+@[^\s@]+$", u):
        return re.sub(r"[\s\"<>\\^`{|}]", lambda m: "%%%02X" % ord(m.group(0)), u)
    return ""


def _walk(bl: list, clean: Cleaner, pics) -> list:
    """The blocks with every text cleaned, pictures as their bytes, and links that lead somewhere for the reader."""
    text = clean.text

    def ins(xs):
        out = []
        for x in xs:
            k = x[0]
            if k in ("text", "code"):
                out.append((k, text(x[1])))
            elif k == "math":
                out.append(("math", x[1], x[2]) if text(x[1]) == x[1] else ("code", text(x[1])))
            elif k == "img":
                words = text(x[2]).strip()
                if got := pics.get(x[1]):
                    out.append(("img", got, words))
                elif to := web_address(x[1]):                     # not fetched, now or when the file is opened
                    out.append(("a", to, [("text", words or to)]))
                else:
                    out.append(("text", words or _name(x[1].split("?")[0])))
            elif k == "a":
                inner, to = ins(x[2]), web_address(x[1])
                if to:
                    out.append(("a", to, inner or [("text", x[1])]))
                    continue
                out += inner
                name = _name(unquote(x[1]).split("?")[0].split("#")[0])
                if inner and re.search(r"\.\w{1,5}$", name) and not re.match(r"(?i)(?!file:|[a-z]:)[a-z][\w+.-]*:", x[1]) \
                        and name not in MD.words(inner):
                    out.append(("text", f" ({text(name)})"))      # "here" said which file only by its address
            elif k == "br":
                out.append(x)
            else:
                out.append((k, ins(x[1])))
        return out

    def one(b):
        t = b["t"]
        if t in ("h", "p"):
            return dict(b, **{"in": ins(b["in"])})
        if t == "quote":
            return dict(b, blocks=[one(x) for x in b["blocks"]])
        if t == "list":
            return dict(b, items=[dict(it, blocks=[one(x) for x in it["blocks"]]) for it in b["items"]])
        if t == "table":
            return dict(b, head=[ins(c) for c in b["head"]], rows=[[ins(c) for c in r] for r in b["rows"]])
        if t == "code":
            return dict(b, text=text(b["text"]))
        if t in ("math", "diagram"):                            # with something taken out, the drawing would still show it
            src = b["tex" if t == "math" else "src"]
            return b if text(src) == src else {"t": "code", "lang": "", "text": text(src)}
        return b
    return [one(b) for b in bl]


# ---------------------------------------------------------------------------------------------- pictures
class _Pictures:
    """The pictures of the chat's own folder, read once each. Nothing outside it, nothing hidden, nothing from the web."""

    def __init__(self, root: str):
        try:
            self.root = Path(root).resolve() if root else None
        except (OSError, RuntimeError):
            self.root = None
        self.seen: dict = {}

    def path(self, src) -> Path | None:
        s = re.sub(r"(?i)^file://(?:localhost)?(?=/)", "", str(src or "").strip())
        if not self.root or not s or "\0" in s or re.match(r"(?i)[a-z][a-z0-9+.-]+:", s):
            return None
        s = re.sub(r"^/(?=[A-Za-z]:[\\/])", "", s)
        for x in dict.fromkeys((s, unquote(s), re.split(r"[?#]", unquote(s))[0])):
            try:
                p = (self.root / (x if os.sep == "\\" else x.replace("\\", "/"))).resolve()
                if self.root in p.parents and p.is_file() and not any(q.startswith(".") for q in p.relative_to(self.root).parts):
                    return p
            except (OSError, ValueError, RuntimeError):
                continue
        return None

    def has(self, src) -> bool:
        return bool(self.seen.get(self.path(src)))

    def get(self, src) -> dict | None:
        if m := re.match(r"data:image/(?:png|jpe?g|gif|webp);base64,([A-Za-z0-9+/=\s]+)$", str(src or "")):
            try:
                return picture(base64.b64decode(m.group(1)))
            except ValueError:
                return None
        p = self.path(src)
        if p is None or _ext(p.name) not in PICTURES:
            return None
        if p not in self.seen:
            try:
                self.seen[p] = picture(p.read_bytes(), _ext(p.name)) if p.stat().st_size <= PICTURE_MAX else None
            except OSError:
                self.seen[p] = None
        return self.seen[p]


def picture(raw: bytes, ext: str = "") -> dict | None:
    """{"data", "ext": "png"|"jpeg"|"gif", "w", "h"}: a picture every program shows, without what a camera wrote into it
    (the place, the owner). None when it is not a picture."""
    if ext == "svg":
        return svg_picture(raw)
    try:
        from PIL import Image, ImageOps
        im = Image.open(io.BytesIO(raw))
        kind = (im.format or "").lower()
        if im.width * im.height > 120_000_000 or not im.width:
            return None
        im.load()
        if kind == "gif" and getattr(im, "is_animated", False):
            return {"data": raw, "ext": "gif", "w": im.width, "h": im.height}
        extra = im.getexif() or set(im.info) - {"dpi", "gamma", "transparency", "interlace", "srgb", "jfif", "jfif_version", "jfif_unit",
                                                 "jfif_density", "progressive", "progression", "aspect", "background", "version", "duration"}
        if kind in ("png", "jpeg") and not extra and max(im.size) <= 2400:
            return {"data": raw, "ext": kind, "w": im.width, "h": im.height}
        im = ImageOps.exif_transpose(im)
        im.thumbnail((2400, 2400))
        photo = kind == "jpeg" and im.mode in ("RGB", "L")
        out, im = io.BytesIO(), im if photo or im.mode in ("RGB", "RGBA", "L") else im.convert("RGBA")
        im.info = {}
        im.save(out, "JPEG" if photo else "PNG", **({"quality": 90} if photo else {}))
        return {"data": out.getvalue(), "ext": "jpeg" if photo else "png", "w": im.width, "h": im.height}
    except Exception:  # noqa: BLE001 - a damaged picture: its words stand in its place
        return None


def svg_picture(raw) -> dict | None:
    """A drawing as a PNG. It was cleaned first, so it names no other file and no address."""
    from meshpool_harness.share_svg import clean_svg
    svg = clean_svg(raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw)
    if not svg:
        return None
    try:
        import cairosvg
        return picture(cairosvg.svg2png(bytestring=svg.encode("utf-8"), scale=2, unsafe=False))
    except Exception:  # noqa: BLE001 - no drawing library here, or a drawing it does not know
        return None


# a phone number in Arabic text: its groups stand from left to right (a browser and Word turn them round)
PHONE = re.compile(r"(?<![\w+])(?:\+|00)\d[\d ().-]{6,}\d(?!\w)")
