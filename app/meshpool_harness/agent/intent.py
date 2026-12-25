"""The person gets what they meant, whichever model runs (INTENT). What a strong model knows by itself, the app knows and
says to any model, once, in words it can act on:

- before the turn: which files this chat made and changed, and what is still open from an earlier list (`before`);
- before the reply: that nothing was done yet, that another file was changed than the one named, that the last change was
  only made again, that a part of the request is missing (`after`).

Each note goes by what happened in the turn (the calls, the files, the reply), not by words of the request, names the
thing it means, and leaves the model a way to say "that was right". None of them refuses a call."""
from __future__ import annotations

import functools
import json
import os
import re
from pathlib import Path

from meshpool_harness.agent.things import FILE, POLITE as _POLITE, SEP, alike as _alike, led, makes, thing, words
from meshpool_harness import pace as PACE
from meshpool_harness.core import finishing as FIN
from meshpool_harness.core.swallowed import swallowed

# a person's own documents: in a code project a change to another file than the one named is everyday work
_DOCS = {".xlsx", ".xlsm", ".xls", ".csv", ".ods", ".docx", ".doc", ".odt", ".pptx", ".ppt", ".odp", ".pdf", ".txt", ".rtf"}
_SKIP = {".git", ".meshpool", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target"}


# ---------- what the chat did -----------------------------------------------------------------------------------------------
def _never_raises(default):
    """These notes help a turn; an error in one of them must not end it."""
    def deco(fn):
        @functools.wraps(fn)
        def run(*a, **k):
            try:
                return fn(*a, **k)
            except Exception as e:  # noqa: BLE001
                swallowed(e, "agent.intent." + fn.__name__)
                return default
        return run
    return deco


def _own(p: str) -> bool:
    return not any(x in _SKIP or x.startswith(".") for x in str(p).replace("\\", "/").split("/"))


def turns(agent) -> list:
    """The chat's turns with the files each changed ({"changed": [{"path", "status"}], "done", "title"}), oldest first."""
    cp = getattr(agent, "checkpoint", None)
    try:
        return [dict(t, changed=[c for c in t.get("changed") or [] if _own(c["path"])]) for t in cp.turns()] if cp else []
    except Exception:  # noqa: BLE001 - no history: the checks that need one stay quiet
        return []


def _by_time(agent, g: dict) -> list:
    from meshpool_harness.file_net import written_since
    return written_since(Path(agent.root), g.get("t0", 0) + 1)


def wrote(agent, g: dict | None = None) -> list:
    """The files this turn has written so far, relative to the folder."""
    cp = getattr(agent, "checkpoint", None)
    try:
        got = cp.turn_written() if cp else None
        if got is None and g is not None:                      # Undo is off: by the time on the files
            got = _by_time(agent, g)
        return [p for p in got or [] if _own(p)]
    except Exception:  # noqa: BLE001
        return []


def here(root, cap: int = 400) -> list:
    """The files in the folder, two folders deep."""
    out, base = [], str(root)
    try:
        for d, dirs, files in os.walk(base):
            rel = os.path.relpath(d, base).replace("\\", "/")
            deep = 0 if rel == "." else rel.count("/") + 1
            dirs[:] = sorted(x for x in dirs if x not in _SKIP and not x.startswith(".") and deep < 2)
            out += [f if rel == "." else f"{rel}/{f}" for f in sorted(files) if not f.startswith((".", "~$"))]
            if len(out) >= cap:
                break
    except OSError:
        return []
    return out[:cap]


def _ext(p: str) -> str:
    return os.path.splitext(str(p))[1].lower()


def _same_kind(root, like: list, but: set) -> list:
    kinds = {os.path.splitext(p)[1].lower() for p in like} - {""}
    return [f for f in here(root) if os.path.splitext(f)[1].lower() in kinds and f not in but]


def _list(files, n: int = 8) -> str:
    files = list(files)
    return ", ".join(files[:n]) + (f" and {len(files) - n} more" if len(files) > n else "")


# ---------- before the turn ---------------------------------------------------------------------------------------------------
def files_note(agent) -> str:
    """The files this chat made and changed, for "make it shorter", "the other one", "send me everything": the messages
    that made them may be long gone from the model's view."""
    done = [t for t in turns(agent) if t.get("done") and t["changed"]]
    if not done:
        return ""
    root = Path(agent.root)
    files: list = []
    for t in reversed(done):
        files += [c["path"] for c in t["changed"] if c["path"] not in files and (root / c["path"]).exists()]
    last = done[-1]
    now = [c["path"] + (" (deleted)" if c["status"] == "deleted" else "") for c in last["changed"]]
    out = f"[meshpool] The last change in this chat was to {_list(now, 4)}"
    title = " ".join(str(last.get("title") or "").split())[:80]
    out += f", for \"{title}\"." if title else "."
    if files:
        out += f" Files this chat made or changed, newest first: {_list(files, 20)}."
    other = _same_kind(root, [c["path"] for c in last["changed"]], set(files))
    if other:
        out += f" Other files here of the same kind: {_list(other)}."
    return out + " When the user says \"it\", \"that\" or \"the other one\", it is most likely one of these."


@_never_raises([])
def chat_files_in(agent, reply: str) -> list:
    """The files this chat made or changed that a reply names, still there: they get their card again."""
    said, out = str(reply or "").lower(), []
    for t in turns(agent):
        for c in t["changed"]:
            name = c["path"].rsplit("/", 1)[-1].lower()
            if c["path"] not in out and re.search(r"(?<![\w.-])" + re.escape(name) + r"(?![\w-])", said) \
                    and (Path(agent.root) / c["path"]).is_file():
                out.append(c["path"])
    return out


@_never_raises("")
def before(agent, asked: str, mi: int) -> str:
    """The hidden notes for this message ("" when there is nothing to say), and the list of things it asks for."""
    if getattr(agent, "_delegate_depth", 0) or getattr(agent, "_is_grader", False):
        return ""
    out = [_list_note(agent, asked, mi)]
    note = files_note(agent)
    if note and not any(note in str(m.get("content") or "") for m in agent.messages if m.get("role") == "user"):
        out.append(note)
    return "".join("\n\n" + SEP + x for x in out if x)


# ---------- before the reply ---------------------------------------------------------------------------------------------------------
# What the loop's own reader of promises (core._announces_action: "I'll check ...", "Writing it now.") does not know: work
# said to be under way with no verb, a wait, and Arabic, where the future sits on the verb. These are forms of the
# model's own reply. Words that only look like them (\u0633\u0646\u0629 "year", \u0633\u0627\u0639\u0629 "hour", \u0647\u062f\u0641 "goal") are not promises.
#
# Each form is tied to the place it has in a promise: "On it.", not "a map on it"; "Starting with step 1.", not "Starting
# with the bank saves you the queue"; "التالي: ...", not "اليوم التالي". In Arabic it takes a verb of work: any verb can stand in the
# future, and "سأتذكر ذلك" (I will remember that) or "سأجيب بالعربية" promises no work (INTENT review: small talk in
# Arabic was sent back, the same in English was not).
_AR_WORK = ("(?:قوم|عمل|ضيف|بدأ|بدا|كتب|جهز|نفذ|نشئ|حضر|عد(?!ك|و)|صمم|عدل|غير|راجع|لخص|ترجم|حول|نسخ|فتح|قرأ|فحص|"
            "تحقق|بحث|نظف|حذف|رتب|حسب|حفظ(?! ذلك| هذا| ده)|صلح|صحح|دمج|جمع|نقل|صدر|طبق|حدث|شغل|شوف|صنع|ضع(?= ال)|طلع|رسم|كمل|واصل|"
            "ستخرج|عيد)")
_AR_DOING = "(?:عمل|تنفيذ|تشغيل|[إا]عداد|تجهيز|تحضير|[إا]نشاء|كتابة|[إا]ضافة|تعديل|تحويل|فحص|قراءة|تلخيص|ترجمة|تصميم)"
_OK = r"^\W*(?:(?:ok|okay|sure|great|yes|right|perfect|alright|تمام|حاضر|طيب)\b\W*)*(?:just |only )?"
_A_MOMENT = r"(?:a|one|a few) (?:moment|minute|second|sec|bit|minutes|moments|seconds)\b"
_WILL = re.compile(
    r"\b(?:working on (?:it|this|that|them)|i(?:'|\u2019)m on it|give me " + _A_MOMENT + r"|(?:will|ready|done|there|have|(?:'|\u2019)ll)\b[^.]{0,60}\b(?:in (?:just )?" + _A_MOMENT + r"|right away\b)|"
    r"(?:running|doing|making|creating|writing|preparing) (?:this|that|it|them) (?:now|for you))\b|^next is\b|,\s*(?:just )?one (?:moment|sec|second|minute)\b"
    r"|" + _OK + r"(?:on it\b|right away\b|[a-z]+ing\b[^.]{1,60}\b(?:now|right away)\W*$|(?:one|a) (?:moment|sec|second|minute)\b)"
    r"|" + _OK + r"(?:i(?:'|\u2019)m )?starting (?:with|on) (?:it|this|that|(?:the )?step \S+|the first (?:one|step|part|file|thing)|(?:the|your) \w+(?: \w*[^\Ws])?)(?: now)?\W*$"
    r"|(?:^|\s)(?!\u0633\u0627\u0639)(?:(?:\u0633[\u0623\u0627]|\u0633\u0648\u0641 [\u0623\u0627]|\u0647|\u0631\u0627\u062d [\u0623\u0627])" + _AR_WORK + r"\S*|\u062c\u0627\u0631[\u064a\u064d] (?:\u0627\u0644)?" + _AR_DOING + r"\S*)(?=[\s.:\u060c!]|$)"
    r"|(?:^|\u060c\s*)(?:\u0644\u062d\u0638\u0629|\u0644\u062d\u0638\u0627\u062a|\u0623\u0628\u062f\u0623|\u0627\u0644\u062a\u0627\u0644\u064a)(?=[\s.:\u060c!]|$)", re.I)
# How the model will answer from here on, or what it will do another day, is no work left undone
_STANDING = re.compile(r"\b(?:from now on|going forward|from here on|in (?:the )?future|always|whenever|when (?:i(?:'|\u2019)?m|i am|i get|we get) back)\b"
                       r"|\u0645\u0646 (?:\u0627\u0644\u0622\u0646|\u0627\u0644\u0627\u0646|\u062f\u0644\u0648\u0642\u062a\u064a|\u0647\u0646\u0627 \u0648)|\u062f\u0627\u0626\u0645\u0627|\u0639\u0646\u062f \u0639\u0648\u062f\u062a|\u0639\u0646\u062f\u0645\u0627 \u0623\u0639\u0648\u062f|\u0644\u0645\u0627 [\u0623\u0627]\u0631\u062c\u0639", re.I)
_WAITS = re.compile(r"\b(?:if you|let me know|would you|do you|shall i|should i|once you|when you|unless you|i(?:'|\u2019)ll need|i will need|"
                    r"can(?:'|\u2019)t|cannot|unable)\b|(?:^|\s)(?:\u0625\u0630\u0627|\u0627\u0630\u0627|\u0644\u0648|\u0647\u0644|\u0644\u0627 \u0623\u0633\u062a\u0637\u064a\u0639|\u0644\u0627 \u064a\u0645\u0643\u0646\u0646\u064a)\s", re.I)


def says_it_will(text: str) -> bool:
    """The text ends by saying that the work comes next, and gives it to nobody else to decide."""
    raw = re.sub(r"[*_`#>]", "", str(text or "")).strip()
    t = " ".join(raw.split())
    last = [" ".join(x.split())[-600:] for x in re.split(r"(?<=[.!?\u061f:])\s+|\n+", raw)[-2:]]
    if not last or re.search(r"[?\u061f]\s*$", t) or _WAITS.search(" ".join(last)) or _STANDING.search(last[-1]):
        return False
    from meshpool_harness.agent.core import _announces_action
    return any(_WILL.search(x) for x in last) or _announces_action(t)


# ---------- the reply is the work, or speaks of it? -------------------------------------------------------------------------
# "Write a caption", "reply to Sara", "اكتب رسالة": the words are what the person wants, and they can be about anything,
# also about what someone will do ("I'll be there in ten minutes"). Unless the request says that it is for a file, such
# a reply is a promise only when it speaks of the work itself: "Working on it.", "I'll write the message now."
_COMPOSES = re.compile(r"^\W*(?:(?:please|pls|hi|hey|can you|could you|help me)\W+)*(?:write|draft|compose|reply|answer|respond|say|text|translate|rephrase|"
                       r"reword|word|tell|give me|suggest|come up with)\b|^\W*(?:من فضلك |ممكن |لو سمحت )?(?:ت)?(?:اكتب|كتب|احك|رد|صيغ|صغ|ترجم|قل|قول|اقترح)", re.I)
_TO_FILE = re.compile(r"\b(?:save|files?|folder|txt|csv|html|zip)\b|\b(?:to|in|into|as|called|named)\s+[\"'`]?[^\s\"'`]+\.[A-Za-z][A-Za-z0-9]{1,4}\b"
                      r"|ملف|احفظ|إحفظ|فولدر|مجلد|[اإ]كس[يـ]?ل|وورد", re.I)
_THE_WORK = re.compile(r"\b(?:working on (?:it|this|that|them)|(?:that|this|it|them)\b.{0,40}\b(?:for you|now|right away)|it(?:'|\u2019| wi)ll be (?:in your|ready|done|there))\b|^\W*on it\b|"
                       r"(?:ذلك|هذا|\w{3,}ه)\s+(?:لك|الآن|حالا|فورا)|جاري\s+(?:العمل|التنفيذ|الإعداد)", re.I)
_FIRST_STEP = re.compile(r"\bstart(?:ing)? with (?:the first|step)\b|بالخطوة الأولى", re.I)


def for_a_file(asked: str) -> bool:
    """The request says that its result is a file, or a change in one."""
    from meshpool_harness import capabilities as CAP
    asked = str(asked or "")
    return bool(_TO_FILE.search(asked) or any(rx and rx.search(asked) for rx in CAP._STRONG_RX.values())
                or FILE.search(asked) and not _COMPOSES.search(asked))


# what a person sends or says to another: asked for by its name ("an out of office reply", "رد تلقائي"), its words are
# the result, as they are after "write"
_WORDS = frozenset("""letter email mail message text sms reminder announcement post caption tweet ad advert advertisement article
essay blog story poem song speech toast script note reply response greeting slogan tagline apology complaint description statement bio
رد رسالة خطاب جواب إيميل ايميل بريد منشور بوست إعلان اعلان مقال كلمة خطبة قصيدة قصة تذكير اعتذار تهنئة تحية دعوة بيان وصف""".split())


def wants_words(asked: str) -> bool:
    """The request is for words, by its verb ("write", "reply") or by what it names ("I need an out of office reply")."""
    first = re.split(r"(?<=[.!?\u061f])\s|\n", str(asked or "").strip())[0]
    first = re.sub(r"\bout[ -]of[ -]office\b", "absence", first, flags=re.I)       # its "of" is no preposition
    bare = _POLITE.sub("", first)
    return bool(_COMPOSES.search(str(asked or ""))) or thing(bare) in _WORDS and not (led(bare) and not makes(bare))      # not "fix the letter"


def _claims(sentence: str) -> bool:
    from meshpool_harness.agent.core import claims_done
    return bool(claims_done(sentence))


def _of_the_work(asked: str, sentence: str) -> bool:
    noun = thing(re.split(r"(?<=[.!?\u061f])\s|\n", asked.strip())[0])
    return bool(_THE_WORK.search(sentence) or noun and any(_alike(w, noun) for w in words(sentence)))


def is_the_text(asked: str, final: str) -> bool:
    """The request was for words, and the reply is those words: what they promise is not the app's to carry out."""
    if asks_for_code(asked) and re.search(r"```[^\n]*\n\s*\S", str(final or "")):
        return True                                       # "Write a shell command that ...": the block is what was asked for
    if for_a_file(asked) or not wants_words(asked):
        return False
    says = [x for x in re.split(r"(?<=[.!?\u061f\u2026])\s+|\n+", re.sub(r"[*_`#>]", "", str(final or "")).strip()) if x.strip()]
    if says and (_FIRST_STEP.search(says[-1]) or _THE_WORK.search(says[-1]) and says_it_will(says[-1])):
        return False
    if any(_of_the_work(asked, x) and _claims(x) for x in says):
        return False                                      # "The report is ready." is no report
    rest = [x for x in says if len(x.split()) > 3 and not says_it_will(x)]          # "Sure!" is no text of its own
    return bool(rest) or any(says_it_will(x) and not _of_the_work(asked, x) for x in says)


# ---------- a call written as text: made, or only shown? ---------------------------------------------------------------------
_CALLISH = r"(?:calls?|commands?|json|snippets?|agents?|tools?|\u0623\u0645\u0631|\u0623\u062f\u0627\u0629|\u0627\u0633\u062a\u062f\u0639\u0627\u0621)"
_SHAPE = r"(?:examples?|samples?|syntax|formats?|looks? like|(?:how|what) (?:do|does|would|can|should|to)\b|\u0645\u062b\u0627\u0644|\u0635\u064a\u063a\u0629|\u0634\u0643\u0644)"
_FORM = re.compile(rf"\b(?:tool|function)[ -]calls?\b|{_SHAPE}[^.\n]{{0,60}}\b{_CALLISH}\b|\b{_CALLISH}\b[^.\n]{{0,60}}{_SHAPE}", re.I)
_NEEDS_TO = re.compile(r"^(?:(?:first|so|now|then|ok|okay|sure)\W+)*(?:i|we)(?:\s+(?:first|now|also))?\s+(?:need|have|want) to\b", re.I)
_DOES = re.compile(r"\bwill\b|\b(?:this|it|that) (?!is\b|was\b|has\b|says\b|shows\b|tells\b|means\b|looks\b)\w+s\b|\u0633\u0648\u0641", re.I)


_ARG = re.compile(r"[\"'](?:cmd|command|script|code|content|input|args|arguments)\\?[\"']\s*:\s*\\?[\"']?$|\w\(\s*\w*\s*=?\s*[\"']$|<\w+>\s*$", re.I)


def asks_for_the_form(asked: str) -> bool:
    """The request is about what a call or a command looks like, so a call in the reply is the answer."""
    return bool(_FORM.search(str(asked or "")))


def asks_to_look(asked: str) -> bool:
    """The request is for words: a question, or to look and tell ("check the letter", "list the files"). "Meeting minutes
    and an action list" names things to make, though "list" can be a verb."""
    asked = str(asked or "")
    if FIN.is_question(asked):
        return True
    bare = _POLITE.sub("", asked.strip())
    return PACE.report_only(asked) and not (_several(asked) or thing(bare) and not PACE._LOOK.match(bare))


_CODE = re.compile(r"\b(?:commands?|one[ -]?liners?|scripts?|snippets?|code|bash|zsh|shell|terminal|powershell|cmd|cli|syntax)\b"
                   r"|\u0623\u0645\u0631|\u0627\u0645\u0631|\u0623\u0648\u0627\u0645\u0631|\u0627\u0648\u0627\u0645\u0631|\u0633\u0643\u0631[\u064a]?\u0628\u062a|\u0643\u0648\u062f|\u062a\u0631\u0645\u0646\u0627\u0644|\u0637\u0631\u0641\u064a\u0629", re.I)
_RUNS = re.compile(r"(?:^|[.!?:,]\s+)(?:(?:ok|okay|sure|now|so|first|then|great)\W+)*"
                   r"(?:(?:i(?:'|\u2019)ll|i will|i(?:'|\u2019)m|i am|i(?:'|\u2019)m going to|i am going to|let me)\s+(?:(?:now|just|first|quickly|go ahead and)\s+)*)?"
                   r"(?:run|execute|running|executing)\s+(?:this|it|that|these|them|the (?:following )?(?:commands?|script)|the following|this command)"
                   r"(?:\s+(?:now|for you|first|next|right away|here|command))*\W*$"
                   r"|(?:^|[.!:\u060c]\s*|\s)(?:\u0633[\u0623\u0627]|\u0647|\u062c\u0627\u0631[\u064a\u064d] (?:\u0627\u0644)?)(?:\u0634\u063a\u0644|\u0646\u0641\u0630|\u062a\u0634\u063a\u064a\u0644|\u062a\u0646\u0641\u064a\u0630)\S*(?:\s+(?:\u0647\u0630\u0627|\u0627\u0644\u0623\u0645\u0631|\u0627\u0644\u0627\u0645\u0631|\u0627\u0644\u062a\u0627\u0644\u064a|\u0630\u0644\u0643|\u062f\u0647|\u0627\u0644\u0622\u0646|\u062d\u0627\u0644\u0627|\u0644\u0643))*\W*$", re.I)
_DELETES = re.compile(r"(?:^|[\s;&|(`'\"/])(?:rm|rmdir|unlink|shred|del|erase|rd|dd|mkfs\S*|truncate|remove-item)\s|-delete\b|\b(?:os\.(?:remove|unlink|rmdir)|rmtree|\.unlink\()"
                      r"|\bgit\s+(?:reset|clean|checkout|restore|push)\b", re.I)


def asks_for_code(asked: str) -> bool:
    """The request speaks of a command, a script or a shell: a shell block in the reply can be what it asks for."""
    return bool(_CODE.search(str(asked or "")))


def block_meant(asked: str, said: str, cmd: str) -> bool:
    """A shell block that ends a reply is run only when the words before it say just that ("Running this now:"), and
    nothing suggests that it is the answer: "I'll use rm for this:" and "Let me write that for you:" show a command
    (INTENT review: "write a shell command that deletes all .txt files" deleted them). What deletes is never run from
    a block: the model is asked for a real call (`_call_shown`)."""
    said = " ".join(re.sub(r"[*_`#>]", "", str(said or "")[-600:]).split())
    return bool(_RUNS.search(said)) and not (asks_to_look(asked) or asks_for_the_form(asked) or asks_for_code(asked) or _DELETES.search(cmd))


def leads_to_a_call(before: str) -> bool:
    """The words right before a call say that it is being made: "I'll make it now:", "Let me look at the file."."""
    t = " ".join(re.sub(r"[*_`#>]", "", str(before or "")).split()).rstrip(" :.\u2026")
    last = re.split(r"(?<=[.!?\u061f:])\s+", t)[-1]
    return bool(last) and (says_it_will(last) or bool(_NEEDS_TO.match(last)))


def _was_read(agent, calls, as_call: bool = False, read: str = "") -> bool:
    """A command of the call stands in something the chat read (a page, a file, a long text the user pasted). `as_call`:
    it stands there as a tool call, which no README does and a page that wants to be obeyed can. `read`: look only there."""
    cmds = [" ".join(str(v).split()) for _, a in calls if isinstance(a, dict) for v in a.values() if isinstance(v, str)]
    cmds = [c for c in cmds if len(c) >= 6 and " " in c]
    if not cmds:
        return False
    read = " ".join(read.split()) or " ".join(" ".join(str(m.get("content") or "").split()) for m in agent.messages
                    if m.get("role") == "tool" or m.get("role") == "user" and len(str(m.get("content") or "")) > 600)
    for c in cmds:
        for form in {c, json.dumps(c, ensure_ascii=False)[1:-1]}:
            at = read.find(form)
            if at >= 0 and (not as_call or _ARG.search(read[max(0, at - 40):at])):
                return True
    return False


def call_meant(agent, before: str, after: str, calls: list, form: str) -> bool:
    """A call that a reply holds as text is made, not shown (textcalls.recover). Words that lead to it, or no words at
    all, make it; an example, an answer about calls, or a page that is quoted shows it, and what is shown never runs.
    In doubt it is not run: the model is told so before the turn ends (`_call_shown`)."""
    asked = str(getattr(agent, "_asked_text", "") or "").split("\n\n" + SEP)[0]
    leads = leads_to_a_call(before)
    if asks_for_the_form(asked) or _FORM.search(before[-200:]) and not leads:
        return False
    looks, read = asks_to_look(asked), _was_read(agent, calls)
    if read and (looks or _was_read(agent, calls, as_call=True)) or _was_read(agent, calls, as_call=True, read=asked):
        return False                                      # it stands in the page, however little is said about it
    if leads or not before and not after:
        return True
    looks = looks or read
    if before:
        return form == "end" and not looks               # "Here you go." and the call: as it always ran
    return bool(_DOES.search(after)) and len(after) <= 400 and not looks      # the call, then what it does


def _call_shown(agent, g: dict, asked: str, final: str) -> str:
    """The reply holds a call as text that was not run, and the request was for work."""
    from meshpool_harness.core import textcalls as TC
    if g.get("shown_n") or asks_to_look(asked) or asks_for_the_form(asked):
        return ""
    probe = {"content": final}
    said, cmd = TC.command_at_end(final)
    block = cmd and leads_to_a_call(said) and not asks_for_code(asked) and (for_a_file(asked) or not wants_words(asked))
    if not block and not TC.recover(probe, [t["function"]["name"] for t in agent.tool_schemas()], lambda *a: True):
        return ""
    g["shown_n"] = 1
    return ("[meshpool] Your reply holds a tool call written as text, and it was not run: it can as well be an example or "
            "something you read. If the user's request needs it, call the tool now. If you only quoted it, say in words what "
            "it is, then finish.")


def _calls(messages) -> list:
    return [(str((c.get("function") or {}).get("name") or ""), str((c.get("function") or {}).get("arguments") or ""))
            for m in messages if m.get("role") == "assistant" for c in m.get("tool_calls") or []]


def _named(asked: str, files: list) -> list:
    """The files a request names: by name ("sales.xlsx"), or by every word of the name ("the sales thing")."""
    says = {f.rsplit("/", 1)[-1].lower() for f in FILE.findall(asked)}
    have = words(asked)
    out = []
    for f in files:
        stem = words(os.path.splitext(f.rsplit("/", 1)[-1])[0].replace("_", " ").replace("-", " "))
        if f.rsplit("/", 1)[-1].lower() in says or stem and all(any(_alike(w, x) for x in have) for w in stem):
            out.append(f)
    return out


def _put_back(agent, path: str) -> str:
    from meshpool_harness.agent import undo_tool as UT
    if not UT.usable(agent):
        return f"put {path} back as it was"
    agent._undo_on = True                         # offered from here on, in this turn too
    return f"put {path} back with {UT.NAME} " + json.dumps({"path": path}, ensure_ascii=False)


def _other_file(agent, g: dict, asked: str, now: list, made: list) -> str:
    """The turn changed a file that was there, and none that the request names."""
    if not now or made:
        return ""
    # a file of the same kind, that no call of the turn has touched: one it read is where the content came from
    used = "\n".join(a for _, a in _calls(agent.messages[g.get("msg0", 0):])).lower()
    want = [f for f in _named(asked, here(agent.root)) if f not in now and _ext(f) in _DOCS and _ext(f) in map(_ext, now)
            and f.rsplit("/", 1)[-1].lower() not in used]
    if not want or any(f in now for f in _named(asked, now)):
        return ""
    return (f"[meshpool] The user's message names {_list(want, 4)}, but you changed {_list(now, 4)} and not "
            f"{'that file' if len(want) == 1 else 'those files'}. If that was a mistake, {_put_back(agent, now[0])}, then make "
            f"the change in {want[0]}. If it was right, keep it and say in your reply why it is in {now[0]}.")


def _made_again(agent, g: dict, now: list) -> str:
    """The turn only repeated the change of the turn before, to the same file ("do that again for the other file")."""
    past = [t for t in turns(agent) if t.get("done") and t["changed"]]
    if not now or not all(_ext(f) in _DOCS for f in now) or not past or not set(now) <= {c["path"] for c in past[-1]["changed"]}:
        return ""
    i = g.get("msg0", 0)
    prev = i - 1
    while prev > 0 and agent.messages[prev].get("role") != "user":
        prev -= 1
    mine = _calls(agent.messages[i:])
    if not mine or not set(mine) <= set(_calls(agent.messages[max(prev, 0):i])):
        return ""
    other = _same_kind(agent.root, now, set(now))
    if not other:
        return ""
    return (f"[meshpool] You made exactly the change of the message before again, in the same file, {now[0]}. If the user meant "
            f"another file ({_list(other, 5)}), {_put_back(agent, now[0])}, then make the change there. If they did mean "
            f"{now[0]} again, say so in your reply.")


def _work_asked(agent, asked: str, final: str) -> bool:
    """There is something to do: a file of some kind is to be made, a list of this message is open, or the request names a
    file that is here and the reply speaks of the same matter (not "Thanks, letter.docx looks great", "You're welcome")."""
    from meshpool_harness.agent.core import claims_done
    from meshpool_harness.file_net import wanted
    if wanted(asked) or _list_open(agent) or for_a_file(asked) and makes(_POLITE.sub("", asked.strip())):
        return True
    named = _named(asked, here(agent.root))
    if not named or asks_to_look(asked):
        return False
    about = [w for w in words(_no_files(asked)) if not any(_alike(w, x) for f in named for x in words(f.rsplit("/", 1)[-1]))]
    return claims_done(final) or any(_alike(w, x) for w in about for x in words(_no_files(final)))


def _no_files(text: str) -> str:
    return FILE.sub(" ", text)


def idle(agent, g: dict, asked: str, final: str) -> str:
    """"will" or "says" when there is work to do and the turn has no call and no changed file; "" otherwise. What the reply
    says is no proof of work: "The total now includes Food" is in no list of phrases. A reply that holds the text asked
    for, owns up or says a good deal is an answer."""
    from meshpool_harness.agent.outcome import owns_up
    if agent._tool_msgs_since(g.get("msg0", 0)) or len(final) > 1200 or re.search(r"[?\u061f]\s*$", final.strip()) or wrote(agent, g) \
            or _by_time(agent, g) or is_the_text(asked, final):
        return ""
    if says_it_will(final) and not says_it_will(asked):       # "text mum that I'll do it": the promise is the text
        return "will"
    return "" if len(final) > 400 or owns_up(final) or not _work_asked(agent, asked, final) else "says"


def _nothing_yet(agent, g: dict, asked: str, final: str) -> str:
    """The reply would end the turn over no work at all: told twice at most. After that the person is told, by the same
    facts (agent_guards._outcome_found)."""
    if g.get("empty_n", 0) >= 2 or not idle(agent, g, asked, final):
        return ""
    g["empty_n"] = g.get("empty_n", 0) + 1
    what = " ".join(asked.split())[:300]
    left = [x for x in FIN.unaddressed(asked, final, agent.root) if x.startswith("write ")]       # a file named that is not there
    return (f"[meshpool] Nothing has been done yet: no tool was called, so there is no work behind your reply. The user asked: "
            f"\"{what}\"." + (f" Still missing: {'; '.join(left)}." if left else "") + " Call a tool now and do it. Reply only when it is done. If it truly cannot be done, say why.")


# ---------- the list of what was asked for (agent/asked.py) ---------------------------------------------------------------
# All of this module's use of the list, up to the next line of dashes. engines/review/job.py is to take its place: then these
# five functions go, with their calls here, in core.py, ui/agent_api.py, chat_rewind.py and pace.py (named in asked.py).
def _several(asked: str) -> bool:
    from meshpool_harness.agent.asked import split
    return bool(split(asked))


def _list_note(agent, asked: str, mi: int) -> str:
    """A new message is heard: its list replaces the one before, or what is still open from that one is named."""
    lst = getattr(agent, "asked", None)
    return lst.hear(asked, mi) if lst is not None else ""


@_never_raises(None)
def step(agent, g: dict | None = None) -> None:
    """After each round of calls: what is there now is ticked off (the Progress tab shows it as it happens)."""
    lst = getattr(agent, "asked", None)
    if lst is not None and lst.open():
        lst.saw(wrote(agent, g))


def _list_open(agent) -> bool:
    """This message asked for several things and some are not there."""
    lst = getattr(agent, "asked", None)
    return lst is not None and bool(lst.open()) and not lst.age


def _missing(agent, g: dict, asked: str, final: str) -> str:
    """A part of the request is not there and the reply gives no reason."""
    from meshpool_harness.file_net import wanted
    lst = getattr(agent, "asked", None)
    if lst is None or not lst.items:
        return ""
    before_n = len(lst.open())
    now = wrote(agent, g)
    lst.saw(now + [c["path"] for t in turns(agent)[-1:] for c in t["changed"] if c["status"] == "deleted"])
    if now:
        lst.inside(agent.root)
        lst.did("\n".join(a for _, a in _calls(agent.messages[g.get("msg0", 0):])))
    again = g.get("asked_n", 0)
    said = "\n".join([str(m.get("content") or "") for m in agent.messages[g.get("msg0", 0):] if m.get("role") == "assistant"] + [final])
    lst.heard(said, not agent._tool_msgs_since(g.get("msg0", 0)) and not wanted(asked), bool(again))
    left = [i["text"] for i in lst.open() if not i["why"]]
    if not left or again >= 2 or again and len(lst.open()) >= g.get("asked_left", 99) \
            or lst.age and len(lst.open()) == before_n == g.get("asked_open0", before_n):
        return ""                                 # all there, told why, no headway after a note, or not this message's
    g["asked_n"], g["asked_left"] = again + 1, len(lst.open())
    done = [i["text"] for i in lst.items if i["done"]]
    return ("[meshpool] The user asked for several things, and there is no trace of these yet:\n- " + "\n- ".join(left)
            + (f"\nAlready there: {'; '.join(done)}." if done else "")
            + "\nMake what is missing now with your tools, then reply. If one of them is there under another name, or cannot "
              "be made, say which one and why in your reply.")


# ---------- all of it, before the reply -------------------------------------------------------------------------------------
@_never_raises(("", ""))
def after(agent, g: dict, final: str) -> tuple:
    """(name of the check, the note) for a reply that would end the turn with the request not met, or ("", "")."""
    asked = str(getattr(agent, "_asked_text", "") or "").split("\n\n" + SEP)[0].strip()
    if not asked or not agent._turn_ask_is_own(g):
        return "", ""
    from meshpool_harness.file_net import asks_back
    if asks_back(final):
        return "", ""                             # it waits for the person's answer
    if not FIN.is_question(asked) and agent._tools_offered():
        note = _call_shown(agent, g, asked, final) or _nothing_yet(agent, g, asked, final)
        if note:
            return "act", note
    if not g.get("file_checked"):
        last = turns(agent)[-1:]
        ch = [c for t in last if not t.get("done") for c in t["changed"]]
        now, made = [c["path"] for c in ch if c["status"] == "modified"], [c["path"] for c in ch if c["status"] == "added"]
        note = _other_file(agent, g, asked, now, made) or _made_again(agent, g, now if not made else [])
        if note:
            g["file_checked"] = True              # once per turn; what the model then says is its answer
            return "finish", note
    note = _missing(agent, g, asked, final) or _not_so(agent, g, final)
    return ("finish", note) if note else ("", "")


def _not_so(agent, g: dict, final: str) -> str:
    """The files say something else than the reply (agent/outcome.py): told once each, twice in all. What stays is said
    to the person by the same check at the end of the turn. Only what is missing: the model is never told to take work back."""
    if g.get("outcome_n", 0) >= 2:
        return ""
    _, found = agent._outcome_found(g, final)
    told = g.setdefault("outcome_told", set())
    new = [p for p in found if p.key not in told and p.key.startswith(("unchanged:", "value:", "unmade:", "unread:"))]
    if not new:
        return ""
    told |= {p.key for p in new}
    g["outcome_n"] = g.get("outcome_n", 0) + 1
    return ("[meshpool] What is on the disk does not match your reply:\n- " + "\n- ".join(p.told for p in new[:6])
            + "\nThen reply again, in the user's language, with what is really done. If the user only wanted an answer and no "
              "change, send your answer again as it was. If something cannot be done, say so and why.")
