"""A check-in, not a cap: a small change to a file, and after ten minutes no file has changed.

A cell in a workbook took 2 hours 44 minutes, and the chat showed steps going by. Now the chat says once what was tried and
what is in the way, and offers: keep going, give me what you have, stop. The work goes on while the card stands, and nothing
here ends anything because of the clock.

One Watch per turn. Agent._stall_watch, the thread every turn has, calls look() on it; what it says comes from the steps the
turn has shown (seen) and from the folder, never from a model. Whether a message is a small change is the app's own reading
(capabilities.edits, toolset). In doubt there is no card.

The same card, whatever the job: one file has been saved thirty times (saved). That is a form filled in row by row, or one
slide that never gets better; no count can tell which, and the person can."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

AFTER_S = 600              # awake seconds of work without a changed file before the chat says so
AGAIN_S = 1200             # and after "Keep going", before it says so once more
ANSWER_S = 120             # "Give me what you have": how long the model has for its one answer
GAP_S = 20                 # more than this between two looks is a computer that slept
DISK_S = 10                # and the folder, for one look at it
SEARCH_S = 3600            # new searches of the web put the card off for so long at most
SAVES = 30                 # saves of one file before the chat says so; after "Keep going" twice as many more
SLOW_S = 60                # a step, or an answer of the model, that takes longer than this is what is in the way
PICTURES = (".png", ".jpg", ".jpeg", ".svg", ".html")
FILES = (".xlsx", ".xlsm", ".xls", ".docx", ".doc", ".pptx", ".ppt", ".pdf", ".csv", ".odt", ".ods", ".odp")
_SHELL = {"bash", "bash_many", "bash_start", "shell", "exec_command", "write_stdin", "run_code", "terminal"}
_EDITS = {"edit", "write_file", "apply_patch", "notebook_edit", "multi_edit"}
_LOOKS = {"read_file", "grep", "glob", "read_document", "view_output", "list_files", "recalc_and_read", "check_workbook",
          "check_deck", "check_document", "bash_output"}
_WEB = {"web_search", "web_research", "web_fetch", "fetch_url"}
# "Don't change plan.xlsx, just tell me what B4 is": what comes after a no is not asked for
_NOT = re.compile(r"(?:\b(?:don['\u2019]?t|do not|never|without|ne)\b|(?<!\w)(?:لا|دون|بدون|بلا|عدم)(?!\w))[^,.;:!?\n،؛]*", re.I)
# The size of a job stands in its words. Hours of honest work also begin with "update budget.xlsx" ...
_LARGE = re.compile(
    r"\b(?:every|each|entire|whole|throughout|all|research|investigate|look up|find out|reconcil\w+|consolidat\w+|scenarios?|actuals|"
    r"benchmark\w*|comps|peers?|comparisons?|competit(?:ors?|ive)|(?:three|3|financial) statements|ledgers?|go through|what(?:['\u2019]s| is) wrong|"
    r"so (?:that )?(?:it|they|the [^\n.;]{1,40}?) (?:balances?|ties?|adds? up|reconciles?)|duplicates|from scratch|rebuild|overhaul|restructure|lbo|dcf|three[- ]statement|full model|"
    r"(?:from|on|in) the (?:web|internet)|online|(?:latest|current|today's|live) (?:\w+ )?(?:prices?|rates?|numbers|figures|data)|"
    r"tou(?:t|te|s|tes)|chaque|recherche\w*|entier\w*|alle[nrs]?|jede[nrs]?|gesamte\w*|recherchier\w*|tod[oa]s|cada)\b|"
    r"\b(?:match|check|compare)\b.{1,40}\b(?:to|with|against)\b|"
    r"\b(?:from|with|using|out of) (?:(?:the|my|our|your|these|those|attached) )?(?:(?!in |on |of )\w+ ){0,2}"
    r"(?:statements|invoices|pdfs|reports|filings|receipts|contracts|files|documents|sources|surveys|emails)\b|"
    r"\b(?!(?:19|20)\d\d\b)(?:\d{2,}|[5-9]|six|seven|eight|nine|ten|twelve|fifteen|twenty|thirty|forty|fifty|dozens?(?: of)?|hundreds?(?: of)?|"
    r"several|many|multiple)\s+(?:[^\W\d]+\s+){0,2}"
    r"(?:files|pdfs|reports|statements|invoices|contracts|filings|sheets|tabs|slides|pages|companies|countries|customers|suppliers|products|"
    r"formulas|sources|peers|names|years|fichiers|feuilles|soci[ée]t[ée]s|pays|seiten|folien|firmen)\b|"
    r"(?<!\w)[وفبل]?(?:كل|كافه|جميع|كامل|ابحث|البحث|طابق|مطابقه|قارن|سيناريوهات|من الصفر|(?:ال)?ويب|(?:ال)?انترنت)(?!\w)|"
    r"\d{2,} (?:ملفا?|شريحه|شركه|فاتوره|كشفا?|صفحه|ورقه|دوله|تقريرا?)", re.I)
# ... and these are large unless one place is named: "translate report.docx", "translate slide 4"
_BROAD = re.compile(r"\b(?:translate|proofread|reformat|restyle|rebrand|redo|rewrite|clean ?up|tidy|review|roll|update .{0,40}\bwith\b|fill in|"
                    r"tradu\w+|übersetz\w*)\b|(?<!\w)(?:ترجم\w*|نسق|راجع|رتب)(?!\w)", re.I)
_CELL = r"(?<![\w.])(?!(?:q[1-4]|h[12]|fy\d+)\b)\$?[a-z]{1,3}\$?\d{1,7}(?![\w.]*\w)"
_PLACES = {
    "sheet": re.compile(_CELL + r"|\b(?:cells?|rows?|columns?|formulas?|totals?|sheet|tab|cellules?|lignes?|colonnes?|zellen?|spalten?|zeilen?|celdas?|filas?)\b|"
                        r"(?<!\w)(?:ال)?(?:خليه|خلايا|صف|عمود|ورقه|معادله|مجموع)(?!\w)", re.I),
    "deck": re.compile(r"\b(?:slides?|bullets?|chart|speaker notes?|diapos?(?:itives?)?|folien?|diapositivas?)\b|(?<!\w)(?:ال)?(?:شريحه|شرائح)(?!\w)", re.I),
    "document": re.compile(r"\b(?:paragraphs?|clauses?|sections?|footers?|footnotes?|page|paragraphe|absatz|párrafo)\b|(?<!\w)(?:ال)?(?:فقره|بند|قسم|صفحه)(?!\w)", re.I),
    "": re.compile(r"\b(?:titles?|headings?|headers?|typos?|words?|logo|fonts?|dates?|names?|lines?|titres?|en-t[êe]tes?|titel|überschrift|t[ií]tulo)\b|"
                   r"(?<!\w)(?:ال)?(?:عنوان|شعار|خط|تاريخ|كلمه)(?!\w)", re.I)}
_KIND = {"sheet": (".xlsx", ".xlsm", ".xls", ".csv", ".ods"), "deck": (".pptx", ".ppt", ".odp"), "document": (".docx", ".doc", ".odt")}
# "make the header blue", "make B5 130 too": not "make a deck", which is a new file
_LOOK = (r"(?:\d[\d.,%]*|bold|italic|underlined|wider|narrower|taller|larger|bigger|smaller|shorter|longer|darker|lighter|simpler|clearer|"
         r"red|blue|green|black|white|gr[ea]y|yellow|orange|purple|navy|cent(?:er|re)d|(?:left|right)[- ]aligned)")
_MAKE_IT = re.compile(r"\b(?:make|turn|set|put)\b (?!me\b|us\b|an?\b|one\b|another\b|some\b|new\b|\d)[^\n.;]{1,80}?(?<![\w.])" + _LOOK + r"(?![\w.]*\w)|"
                      r"\b(?:turn|set|change)\b [^\n;]{1,80}?\b(?:title|heading|header|name|label|text)\b[^\n;]{0,20}?\b(?:in)?to\b|"
                      r"\bshould (?:be|say|read)\b", re.I)
_NEW_FILE = re.compile(r"\b(?:make|create|build|write|draft|prepare|produce|generate|design|need|want|put together)\s+(?:me\s+|us\s+)?(?:an?|new|another|\d+)\s+"
                       r"(?:[\w-]+\s+){0,4}?(?:deck|presentation|report|memo|document|workbook|spreadsheet|model|pdf|letter|pitch|slides)\b", re.I)
_ONE_MORE = re.compile(r"\b(?:one more|another|an? (?:extra|additional|new)|one|an?)\s+(?:slide|row|column|tab|line|paragraph|bullet)\b.{0,60}?\b(?:in|to|for|into)\b", re.I)
_CALLED = {"sheet": r"\b(?:workbook|spreadsheet|excel|model)\b", "deck": r"\b(?:deck|presentation|powerpoint)\b", "document": r"\b(?:memo|report|document|letter|word)\b"}
_AGAIN = re.compile(r"\b(?:undo|revert|put (?:it|that) back|change|fix|edit|make (?:it|them|that)|move|delete|remove|add|replace|rename|shorten|swap)\b", re.I)
# a request put as a question: "Peux-tu changer ...?", "هل يمكنك تغيير ...؟"
_POLITE = re.compile(r"\b(?:(?:tu )?(?:peux|pourrais)(?:[- ]tu)?|(?:vous )?(?:pouvez|pourriez)(?:[- ]vous)?|kannst du|k[öo]nnte(?:st du|n sie)|k[öo]nnen sie|"
                     r"puedes|podr[ií]as?|pode(?:ria)?)\b|(?<!\w)(?:هل )?(?:يمكنك|بامكانك|بوسعك|تستطيع|تقدر|بتقدر|ممكن|فيك)(?: ان)?(?!\w)", re.I)
_AR_CHANGE = re.compile(r"(?<!\w)(?:ال)?(?:تغيير|تغير|تعديل|تعدل|تصحيح|تصحح|تصلح|حذف|تحذف|اضافه|تضيف|تحديث|تحدث|استبدال|تستبدل|تبدل|نقل|تنقل|تكبير|تصغير|تجعل)(?!\w)")
_ANY_FILE = re.compile(r"[\w)-]\.(?!(?:xlsx?|xlsm|docx?|pptx?|csv|od[tsp]|pdf)\b)[a-z][a-z0-9]{0,5}\b(?!\w)", re.I)
_BACK = re.compile(r"\b(?:put|set|change|bring|turn)\b[^\n.;]{1,60}?\bback\b|\b(?:restore|revert|undo)\b", re.I)
_VALUE = re.compile(r"(?<!\w)(?:to|by|at|à|de|auf|um|a|الي)\s+[-+$€£]?(?!(?:19|20)\d\d(?![\d.,]))\d", re.I)        # "to 12.4", not "to 2026"
_QUOTED = re.compile(r"(?<!\w)(?:'[^'\n]{1,160}'|\"[^\"\n]{1,160}\"|[\u2018\u201c\u00ab][^\n\u2019\u201d\u00bb]{1,160}[\u2019\u201d\u00bb])(?!\w)")
NOTE = ("[meshpool] The user looked at how far this is and asked for what there is now. Tools are off. Answer once, in the language "
        "of the user's request, in a few plain sentences: what was found out, what was tried, what stood in the way, and what the "
        "user can do next. {files} Promise no more work.")


def _words(key: str, **kw) -> str:
    from meshpool_harness.ui.carry_on import _words as words
    return words("checkin." + key, **kw)


# ---- whose turn it is ------------------------------------------------------------------------------------------------------
def names(text: str) -> list[str]:
    """The office files a message names or brings, each once, by name."""
    from meshpool_harness import capabilities as CAP
    from meshpool_harness.office_intent import _FILE as ONE
    said = str(text or "").split(CAP.SEP)[0]
    return list(dict.fromkeys(m.group(0).strip(" .()-") for m in ONE.finditer(said) if m.group(0).lower().endswith(FILES)))


def _bare(text: str) -> str:
    """The person's words in plain letters, without what comes after a no, quoted text and the names of files."""
    from meshpool_harness.agent import toolset as TS
    from meshpool_harness.office_intent import _FILE as ONE
    return TS._plain(ONE.sub(" ", _QUOTED.sub(" ", _NOT.sub(" ", TS._said(text)))))


def large(text: str) -> bool:
    """Its words name many sources, all of something, research, or a whole file to go through."""
    t = _bare(text)
    return bool(_LARGE.search(t) or _BROAD.search(t) and not any(rx.search(t) for rx in _PLACES.values()))


def small_change(text: str, have=()) -> str:
    """How sure the app is that a message asks for a small change to an office file that is there: "yes", "maybe" (it
    names the file and asks for no other work, in a language whose verbs the app doesn't know: a step that tries to
    change the file settles it), or "". `have`: the files this chat has, the last one first, for a message that names
    none ("Now make B5 130 too")."""
    from meshpool_harness import capabilities as CAP
    from meshpool_harness import office_intent as OI
    from meshpool_harness import pace as PACE
    from meshpool_harness.agent import critic as CR
    from meshpool_harness.agent import toolset as TS
    full = str(text or "").split(CAP.SEP)[0]
    own = TS._said(full)
    if not own or len(own) > 400 or own.count("\n") > 4 or len(names(full)) > 2 or large(full):
        return ""                                        # a long brief (pace.classify's measure), many files, a large job
    t = _bare(full)
    if not CAP._FILE.search(full):
        name = the_file(full, have)
        if not name or not (any(rx.search(t) for rx in _PLACES.values()) or _AGAIN.search(t)):
            return ""
        sure = small_change(f"{own.rstrip(' .!')} ({name})")
        return sure if any(rx.search(t) for kind, rx in _PLACES.items() if kind) else sure and "maybe"      # "make it shorter"
    if _MAKE_IT.search(t) and not _NEW_FILE.search(t) and not OI.code_first(own):
        return "yes"
    if _ONE_MORE.search(t) and not re.search(r"\bfrom\b", t):
        return "yes" if CAP.edits(full) else "maybe"
    if _POLITE.search(t):                                # "?" at its end is good manners: what it asks for decides
        if _AR_CHANGE.search(t):
            return "yes"
        if not CAP.needs(full) and not PACE.report_only(own) and not re.search("[\u0600-\u06ff]", t):
            return "maybe"
    if CAP.needs(full) or OI.code_first(own) or TS.question(own) or PACE.report_only(own):
        return ""
    if CAP.edits(full):                                  # "Update budget.xlsx" and "Summarise the update in plan.xlsx" may be anything
        said = _QUOTED.search(own) or _VALUE.search(t) or _BACK.search(t) or any(rx.search(t) for rx in _PLACES.values())
        return "yes" if said and CR.asks_for_change(_NOT.sub(" ", own)) else "maybe"
    t = TS._plain(_NOT.sub(" ", own))
    asks = [m for m in TS._AR_EDIT.finditer(t) if not re.fullmatch(r"[وف]?غير", m.group(0)) or "\u064a\u0651" in own
            or not t[:m.start()].strip()]                # without its mark this word is also "not" and "other"
    if TS._AR_MAKE.search(t):
        return ""
    if asks or not re.search(r"[\u0600-\u06ff]", t) and TS._acts(t) == (False, True):       # "chnage B4" too
        return "yes"
    jobs = TS.kinds(full)
    return "maybe" if jobs and all(j.endswith(" edit") for j in jobs) and not own.rstrip().endswith(("?", "؟")) else ""


_ONE_NEW = re.compile(
    r"\b(?:make|create|build|write|draft|prepare|produce|generate|design|draw|plot|give|need|want|put together|do|turn .{1,60}? into)\s+(?:me\s+|us\s+)?"
    r"(?:(?:an?|one|1|single|just one)\s+)+(?:(?!to |in |on |with )[\w-]+\s+){0,3}?(?:slide|chart|graph|page|one[- ]pager|table|diagram|plot)\b(?!\s+deck)|"
    r"\b(?:one|single|1)[- ]page(?:r)?\b|"
    r"\b(?:fais|faites|cr[ée]e[rz]?|pr[ée]pare[rz]?|mach|macht?en|erstellen?|erstell)(?:[- ](?:moi|nous|mir|uns))?\s+(?:une?|eine?n?)\s+(?:seule?\s+|einzige?\s+)?"
    r"(?:diapo(?:sitive)?|graphique|tableau|page|folie|diagramm|grafik|tabelle|seite)\b|"
    r"(?<!\w)(?:اعمل|سو|سوي|انشئ|جهز|صمم|اكتب|حضر|ارسم|اريد|ابي|بدي)\s+(?:لي\s+|لنا\s+)?(?:شريحه|رسم|رسما|مخطط|مخططا|جدول|جدولا|صفحه)(?!\w)", re.I)


def small_new(text: str) -> bool:
    """One slide, chart, page or table asked for as a new file: as small a job as a change to one."""
    from meshpool_harness import capabilities as CAP
    from meshpool_harness.agent import toolset as TS
    own = TS._said(str(text or "").split(CAP.SEP)[0])
    return bool(own and len(own) <= 400 and own.count("\n") <= 4 and len(names(text)) <= 2 and not large(text) and not _ANY_FILE.search(own)
                and not re.search(r"\b(?:web|landing|home|html|website|app)\b", own, re.I) and _ONE_NEW.search(_bare(text)))


def the_file(text: str, have) -> str:
    """The file of this chat that a message without a name is about: the last one of the kind whose parts it names."""
    from meshpool_harness.agent import toolset as TS
    if _ANY_FILE.search(TS._said(text)):
        return ""                                        # "Change the title in index.html"
    t = _bare(text)
    want = [ends for kind, ends in _KIND.items() if _PLACES[kind].search(t) or re.search(_CALLED[kind], t)]
    return next((n for n in have if not want or n.lower().endswith(want[0])), "")


def files_of(agent) -> list[str]:
    """The office files the chat has talked about, the last one first."""
    out = []
    for m in reversed([m for m in list(agent.messages) if m.get("role") in ("user", "assistant")][-80:]):
        said = m.get("content")
        if isinstance(said, list):
            said = " ".join(str(x.get("text") or "") for x in said if isinstance(x, dict))
        if not str(said or "").startswith("[meshpool]"):
            out += [n for n in reversed(names(str(said or "")[:20000])) if n not in out and not n.lower().endswith(".pdf")]
    return out


def _nobody_or_other_work(agent) -> bool:
    """A goal, a sub-agent, a review, plan mode, or a run with nobody there: no check-in."""
    return bool(getattr(agent, "goal_active", False) or getattr(agent, "_delegate_depth", 0) or getattr(agent, "reports_to_agent", False)
                or getattr(agent, "_is_grader", False) or agent.plan or getattr(agent, "headless", False)
                or os.environ.get("MESHPOOL_HEADLESS") == "1" or not (agent._watched() or getattr(agent, "ask", None)))


def _builds(agent) -> bool:
    """A deck or workbook build of this chat runs: that takes the time it takes, and has its own line."""
    from meshpool_harness.agent import office_jobs as OJ
    if any(j.get("scope") == agent.id and not j["event"].is_set() for j in list(OJ.JOBS.values()) if j.get("event")):
        return True
    return bool(OJ.unfinished(agent.id))


# ---- the folder ------------------------------------------------------------------------------------------------------------
def _within(fn, hung=None):
    """What fn finds in the folder, or `hung` when its drive does not answer: a look never holds up the thread that says so."""
    got = []

    def run():
        try:
            got.append(fn())
        except Exception as e:  # noqa: BLE001 - nothing found
            swallowed(e, "agent.check_in._within")
            got.append(None)
    t = threading.Thread(target=run, daemon=True, name="check-in-folder")
    t.start()
    t.join(DISK_S)
    return got[0] if got else hung


def _walk(root, cap: int = 20000):
    """(path, name) of the files under root, without hidden and vendored folders."""
    from meshpool_harness.agent.core import _WALK_SKIP
    seen = 0
    for d, dirs, files in os.walk(str(root)):
        dirs[:] = [x for x in dirs if not x.startswith(".") and (x not in _WALK_SKIP or "outputs" in x)]
        for f in files:
            seen += 1
            yield os.path.join(d, f), f
        if seen >= cap:
            return


def _is_file_of_theirs(name: str) -> bool:
    return name.lower().endswith(FILES) and not name.startswith(("~$", ".~", "."))


def _files(root, also=(), more=()) -> dict[str, tuple[int, int]]:
    """{path: (size, when it was written)} of the office files, PDFs and tables in the folder, and of those at the paths in `also`."""
    out = {}
    for p in [*[x for x, n in _walk(root) if _is_file_of_theirs(n) or more and n.lower().endswith(more)], *map(str, also)]:
        try:
            st = os.stat(p)
            out[p] = (st.st_size, st.st_mtime_ns)
        except OSError:
            continue
    return out


def changed(root, since: float, also=(), were: dict | None = None, more=()) -> list[str]:
    """The files written since then in the folder, or at the paths in `also`; with `were` (_files() at the start) also one
    that is another now under an old date: last week's version put back with cp -p."""
    old = set(were.values()) if were is not None else ()
    return [p for p, st in _files(root, also, more).items() if st[1] >= since * 1e9
            or were is not None and (were[p] != st if p in were else st not in old)]        # (a file with a new name is no change)


def _same_bytes(a, b) -> bool:
    try:
        return os.path.getsize(a) == os.path.getsize(b) and hashlib.sha256(Path(a).read_bytes()).digest() == hashlib.sha256(Path(b).read_bytes()).digest()
    except OSError:
        return False


# a path outside the folder in a command: /Users/me/Desktop/plan.xlsx, ~/Desktop/plan.xlsx, C:\\Users\\me\\plan.xlsx
_OUTSIDE = re.compile(r"(?<![\w./\\])((?:~|\$HOME|\$\{HOME\}|[A-Za-z]:)?[\\/][^\n\"'<>|;&*?]{0,300}?\.(?:xlsx|xlsm|xls|docx?|pptx?|pdf|csv|od[tsp]))(?!\w)", re.I)


def _place_of_theirs(p: str) -> bool:
    """A place where a person keeps files, not one for scratch work."""
    parts = Path(p).parts
    if {"Desktop", "Documents", "Downloads"} & set(parts):
        return True
    scratch = [tempfile.gettempdir(), "/tmp", "/private/tmp", "/var/tmp", "/dev"]
    return not any(x.startswith(".") for x in parts) and not any(p.startswith(x.rstrip("/\\") + os.sep) for x in scratch)


def _only_in_the_cloud(p: Path) -> bool:
    """The name is there and the bytes are not: OneDrive's and iCloud's stand-ins."""
    try:
        st = os.stat(p)
        return bool(getattr(st, "st_file_attributes", 0) & 0x441000 or getattr(st, "st_flags", 0) & 0x40000000)
    except OSError:                                      # (offline, recall on open, recall on read; Mac: dataless)
        return p.with_name(f".{p.name}.icloud").exists()


# ---- one turn --------------------------------------------------------------------------------------------------------------
_VERSION = re.compile(r"(?:[\s_.-]*(?:\(\d+\)|\b(?:v|ver|version|rev|draft|try|take|final|new|copy|نسخة|مسودة)[\s_.-]*\d*|(?<=[\s_-])v\d+))+$", re.I)


class Watch:
    def __init__(self, agent):
        self.agent, self.lock = agent, threading.RLock()
        self.t0 = self.last = time.time()
        self.total, self.next = 0.0, None                # awake seconds worked; when the card is due (None: AFTER_S)
        self.sure = None                                 # small_change() of this turn's request
        self.new = False                                 # it asks for one new slide, chart, page or table
        self.count: dict[str, int] = {}                  # how often each file was saved, "Q3 v2.pptx" and "Q3 v3.pptx" as one
        self.saves = SAVES                               # when the person is told
        self.searched: dict[str, float] = {}             # the searches and pages of the web, each when first
        self.were: dict | None = None                    # the files as they were when it began (_remember)
        self.about = ""                                  # the file that a message without a name means
        self.read: dict[str, float] = {}                 # the files its steps have opened, by name, and when first
        self.wrote: list[str] = []                       # files outside the folder that its commands name
        self.steps: list[list] = []                      # [kind, it worked, when it began, call id]
        self.ask, self.down, self.off = "", False, False
        self.open = ""                                   # the card that waits for a choice
        self.cards = 0
        self.have = self.gen = 0                         # "Give me what you have": when, and the Stop it made
        self.answered = self.gave_up = self.over = False
        self.leave = None                                # what Stop now does, from the chat (answer)

    # -- what the turn shows
    def seen(self, ev: dict) -> None:
        try:
            self._seen(ev)
        except Exception as e:  # noqa: BLE001 - a check-in never stops a turn
            swallowed(e, "agent.check_in.seen")

    def _seen(self, ev: dict) -> None:
        t = ev.get("type")
        if t == "tool_start":
            self.steps.append([self._kind(ev), None, time.time(), ev.get("id")])
            said = str(ev.get("summary") or "")[:20000]
            self._names(said, self.steps[-1][0])
            if self.steps[-1][0] == "web":
                self.searched.setdefault(" ".join(said.casefold().split()), time.time())
        elif t == "tool_end":
            for s in reversed(self.steps):
                if s[3] == ev.get("id") and s[1] is None:
                    s[1] = bool(ev.get("ok"))
                    break
        elif t == "status" and "down" in ev:
            self.down = bool(ev["down"])                 # the service is out: that has its own line, with Retry now
        elif t == "user" and ev.get("steer"):
            from meshpool_harness import capabilities as CAP
            more = str(ev.get("text") or "")
            self.off = self.off or bool(CAP.needs(more)) or large(more)      # "make it a new deck instead", "and all 30 others"

    def _names(self, said: str, kind: str) -> None:
        """The files a step names: one more of the person's that it opens, and those a command may write outside the folder."""
        if kind != "change":
            for n in names(said):
                self.read.setdefault(n.lower(), time.time())
        for p in _OUTSIDE.findall(said):
            p = os.path.expanduser(re.sub(r"^\$\{?HOME\}?", "~", p.replace("\\ ", " ")))
            if p not in self.wrote and len(self.wrote) < 40 and _place_of_theirs(p):
                self.wrote.append(p)

    def _kind(self, ev: dict) -> str:
        from meshpool_harness.agent import core as c
        name, said = str(ev.get("name") or "").rsplit("__", 1)[-1], str(ev.get("summary") or "")
        if name in _EDITS or name in c.OFFICE_WRITERS or name in _SHELL and self.agent._SAVES.search(said):
            return "change"
        if name in _SHELL:
            return "look" if name.startswith("bash") and c.T.read_only(said) else "run"
        return "look" if name in _LOOKS else "web" if name in _WEB else "other"

    def begin(self, wait: float = 0) -> None:
        """Reads the request, and for a small change notes the files as they are before the first step."""
        try:
            self.ask = str(getattr(self.agent, "_asked_text", "") or "")
            self.sure = small_change(self.ask)
            if not self.sure and not names(self.ask):    # "Now make B5 130 too"
                have = files_of(self.agent)
                self.sure = small_change(self.ask, have)
                self.about = the_file(self.ask, have) if self.sure else ""
            if not self.sure and small_new(self.ask):
                self.sure, self.new = "yes", True
            if self.sure:
                self._remember(wait)
        except Exception as e:  # noqa: BLE001 - a check-in never stops a turn
            swallowed(e, "agent.check_in.begin")
            self.sure = self.sure or ""

    # -- the thread every turn has
    def look(self) -> None:
        now = time.time()
        dt, self.last = min(max(0.0, now - self.last), GAP_S), now
        a = self.agent
        if self.have:
            return self._no_answer(now)
        if self.over or self.off or self.sure == "":
            return
        if self.sure is None:
            self.begin(1)
            if not self.sure:
                return
        due = AFTER_S if self.next is None else self.next
        if self.open:
            return
        if (getattr(a, "_awaiting_user", False) or getattr(a, "_question", None) or getattr(a, "_rate_at", None) or self.down
                or a._stop or _nobody_or_other_work(a) or _builds(a)):
            return                                       # that time is not work without a result
        self.total += dt
        if self.total < due or self.cards and self.next is None:
            return
        if self.sure == "maybe" and not any(s[0] == "change" for s in self.steps):
            return
        if now - self._opened() < AFTER_S / 2:           # it still reads files that it had not opened before
            return
        if self.total < SEARCH_S and now - max(self.searched.values(), default=0.0) < AFTER_S / 2:
            return                                       # column F filled in from the web, one company after another
        if _within(lambda: self._done(changed(a.root, self.t0, [*self._paths(), *self.wrote], self.were, PICTURES if self.new else ()))):
            self.off = True
            return
        self._say()

    def _opened(self) -> float:
        """When it last opened one more of the person's files, other than the one to change; 0.0: never."""
        mine = {n.lower() for n in names(self.ask) or [self.about]}
        theirs = {os.path.basename(p).lower() for p in self.were or ()}
        return max((t for n, t in self.read.items() if n not in mine and any(x == n or x.endswith(" " + n) for x in theirs)), default=0.0)

    def _remember(self, wait: float) -> None:
        """The files as they are now, looked at beside the work: a slow drive holds up nothing."""
        def run():
            try:
                self.were = _files(self.agent.root, self._paths())
            except Exception as e:  # noqa: BLE001 - their dates still tell
                swallowed(e, "agent.check_in._remember")
        t = threading.Thread(target=run, daemon=True, name="check-in-files")
        t.start()
        t.join(wait)

    def _done(self, got: list[str]) -> list[str]:
        """Those of the changed files that can be the change: the file that was named, or another of its kind that is not
        just a copy of it. A preview as a PDF or a backup beside it is not."""
        name, at = self._target()
        if at is None or not got or self.new:
            return got
        ends = next((e for e in _KIND.values() if at.suffix.lower() in e), ())
        if not ends:
            return got
        also = tuple(f".{x}" for x in ("pdf", "csv", "docx", "pptx", "xlsx") if re.search(rf"\b{x}s?\b", re.sub(r"[\w)]\.\w+", " ", self.ask), re.I))
        mine = {n.lower() for n in names(self.ask)}      # with two names either may be the one to change
        return [p for p in got if Path(p) == at or os.path.basename(p).lower() in mine or p.lower().endswith((*ends, *also)) and not _same_bytes(p, at)]

    def saved(self, name: str) -> None:
        """A step saved this Office file. After many saves of one file the person is told, and decides: the model is not, and
        nothing is switched off."""
        try:
            stem, dot, end = name.rpartition(".")
            one = (_VERSION.sub("", stem) or stem).casefold() + dot + end.lower()
            n = self.count[one] = self.count.get(one, 0) + 1
            a = self.agent
            if n < self.saves or self.open or self.over or self.have or a._stop:
                return
            self.saves = n + 2 * SAVES
            if _nobody_or_other_work(a):                 # nobody can press anything: it stands in the record of the run
                a.emit({"type": "status", "text": _words("head_saves", n=n, name=name)})
            else:
                self._say(name, n)
        except Exception as e:  # noqa: BLE001 - a check-in never stops a turn
            swallowed(e, "agent.check_in.saved")

    def _say(self, name: str = "", saves: int = 0) -> None:
        a = self.agent
        ev = {"type": "checkin", "id": "ci-" + uuid.uuid4().hex[:8], "mins": max(1, round(self.total / 60)), "tried": self.tried(),
              "blocked": "" if saves else self.blocked()}
        if saves:
            ev["saves"] = saves
        name = name or self._name()
        if name:
            ev["file"] = name                            # what was looked at: the card says no more than that
        with self.lock:
            if self.over or a._stop:
                return
            self.open = ev["id"]
            if not saves:
                self.next = None
                self.cards += 1
        quiet = getattr(a, "_last_ev_at", 0)
        a.emit(ev)
        a._last_ev_at = quiet                            # nothing moved: the stall line keeps its own count

    # -- what was tried, and what is in the way
    def tried(self) -> list[str]:
        out = []
        for kind in ("change", "run", "look", "web", "other"):
            mine = [s for s in self.steps if s[0] == kind]
            bad = sum(s[1] is False for s in mine)
            if mine:
                out.append(_words(f"tried_{kind}", n=len(mine)) + (_words("tried_failed", n=bad) if bad else ""))
        return out[:3] or [_words("tried_none")]

    def _paths(self) -> list[Path]:
        """The files the request names by a path outside the folder."""
        got = re.findall(r"((?:~|[A-Za-z]:)?[\\/][^\n\"'«»]*?\.(?:xlsx?|xlsm|docx?|pptx?))(?!\w)", self.ask, re.I)
        return [Path(os.path.expanduser(x)) for x in got]

    def _target(self) -> tuple[str, Path | None]:
        """(the name of the file to change, where it is or None)."""
        want = names(self.ask) or [self.about] * bool(self.about)
        for p in self._paths():
            if p.exists() or p.with_name(f".{p.name}.icloud").exists():
                return p.name, p
        low = {w.lower(): w for w in want}
        for p, n in _walk(self.agent.root):
            real = n[1:-7] if n.startswith(".") and n.endswith(".icloud") else n
            hit = next((w for w in low if real.lower() == w or real.lower().endswith(" " + w) and real.lower() in self.ask.lower()), "")
            if hit:
                return real, Path(p).with_name(real)
        return (want[-1] if want else ""), None

    def _name(self) -> str:
        """The file the change is for, by name; "" when the request names two."""
        if len(names(self.ask)) > 1 or self.new:         # (the file it names is what the new one is made from)
            return ""
        got = _within(self._target)
        return got[0] if got else (names(self.ask) or [self.about])[0]

    def _in_the_file(self) -> str:
        """The sentence about the file itself, "" when nothing is wrong with it."""
        from meshpool_harness.core import permrules as PR
        name, at = self._target()
        if self.new:
            return ""
        shown = f"\u2068{name}\u2069" if re.search(r"[\u0600-\u06ff]", _words("stop")) else name
        if at is not None:
            if _only_in_the_cloud(at):
                return _words("in_cloud", name=shown)
            if PR.office_lock(at):
                return _words("open", name=shown)
            if at.exists() and not os.access(at, os.W_OK):
                return _words("locked", name=shown)
        elif name and "Attached files (" not in self.ask:
            return _words("not_found", name=shown)
        return ""

    def blocked(self) -> str:
        a, now = self.agent, time.time()
        said = _within(self._in_the_file, _words("no_drive"))
        if said:
            return said
        run = [s for s in self.steps if s[1] is None]
        if run and now - run[0][2] >= SLOW_S:
            return _words("slow_step", n=round((now - run[0][2]) / 60) or 1)
        asked = getattr(a, "model_req_at", None)
        quiet = now - max(asked or now, getattr(a, "_model_prog", 0) or 0)
        if not run and quiet >= SLOW_S:
            return _words("model_quiet", n=round(quiet / 60) or 1)
        ended = [s[1] for s in self.steps if s[1] is not None]
        bad = next((i for i, ok in enumerate(reversed(ended)) if ok), len(ended))
        if bad >= 2:
            return _words("failing", n=bad)
        if self.new:
            return _words("not_made")
        name = self._name()
        shown = f"\u2068{name}\u2069" if re.search(r"[\u0600-\u06ff]", _words("stop")) else name
        return _words("not_tried" if not any(s[0] == "change" for s in self.steps) else "not_in_file" if name else "not_saved", name=shown)

    # -- the choice
    def choose(self, card: str, choice: str) -> None:
        """The person's answer. "stop" only closes the card: the chat stops the turn itself."""
        if choice not in ("keep", "have", "stop"):
            raise ValueError(_words("which"))
        with self.lock:
            if self.over or not card or card != self.open:
                raise ValueError(_words("over"))
            self.open = ""
            if choice == "keep" and self.cards:
                self.next = self.total + AGAIN_S
            self.agent.emit({"type": "checkin_done", "id": card, "choice": choice})
            if choice == "have":
                self.gen, self.have = getattr(self.agent, "_gen", 0) + 1, time.time()
                self.agent.stop()                        # the step it is in; the turn itself goes on to its one answer

    def _no_answer(self, now: float) -> None:
        a = self.agent
        if self.over or self.answered or now - self.have < ANSWER_S:
            return
        if not self.gave_up:
            self.gave_up = a._stop = True                # the model is not waited for any more: last_answer says so
        elif now - self.have >= ANSWER_S + 5:            # the step itself does not end
            self.answered = True
            a.emit({"type": "assistant", "text": self.no_words(), "streamed": False, "has_tools": False})
            if self.leave:                               # the chat goes on without the turn (ui/stop_now.py)
                self.leave()

    def close(self) -> None:
        """The turn is over."""
        with self.lock:
            card, self.open, self.over = self.open, "", True
            if self.have and not self.answered and getattr(self.agent, "_gen", 0) == self.gen:
                self.agent._stop = False                 # it ended by itself just then: nothing was stopped
        if card:
            self.agent.emit({"type": "checkin_done", "id": card, "choice": ""})

    # -- "Give me what you have"
    def asked(self) -> bool:
        """The person asked for what there is, and this turn has not answered them yet."""
        return bool(self.have and not self.answered)

    def last_answer(self, turn: dict, n0: int) -> str | None:
        """The turn's one answer with tools off, or meshpool's own words when none comes. None: the person pressed Stop."""
        from meshpool_harness.agent import leave as LV
        from meshpool_harness.agent.core import Interrupted
        from meshpool_harness.core import textcalls as TC
        a = self.agent
        LV.end_all(a, self.t0, secs=2.0)                 # nothing it left running changes a file after this answer
        with self.lock:
            a._stop = False
            if a._gen != self.gen:
                a._stop = True
                return None
        sp, a._partial_text = a.__dict__.pop("_stream_parts", None), ""
        a.__dict__.pop("_stream_calls", None)
        cut = "".join(sp[1]).rstrip() if sp and sp[0] == n0 else ""
        if cut.strip():                                  # an answer it was writing stays, and the last one comes after it
            a.messages.append({"role": "assistant", "content": cut})
            a.emit({"type": "assistant", "text": cut, "streamed": True, "has_tools": False, "partial": True})
        files = self._changed()
        a.messages.append({"role": "user", "content": NOTE.format(files=(
            "These files were changed: " + ", ".join(files) + "." if files else "No file was changed: say so."))})
        text, streamed = "", False
        try:
            if not self.gave_up:
                a._no_tools = True
                msg, streamed = a._chat(turn)
                text = TC.strip_markup(str(msg.get("content") or "")).strip()
        except (Interrupted, KeyboardInterrupt):
            if a._gen != self.gen:
                return None
            streamed = False
        except Exception as e:  # noqa: BLE001 - whatever the model does, the person gets an answer
            swallowed(e, "agent.check_in.last_answer")
            streamed = False
        finally:
            a._no_tools = False
        self.answered = True
        if a._gen == self.gen:
            a._stop = False
        if not text:
            text, streamed = self.no_words(), False
        a._partial_text = ""
        a.messages.append({"role": "assistant", "content": text})
        a.emit({"type": "assistant", "text": text, "streamed": streamed, "has_tools": False})
        self._offer()
        return text

    def _changed(self) -> list[str]:
        got = _within(lambda: changed(self.agent.root, self.t0, [*self._paths(), *self.wrote], self.were))
        return list(dict.fromkeys(os.path.basename(p) for p in got or ()))

    def no_words(self) -> str:
        """The answer when the model gives none, in the person's language."""
        files = self._changed()
        ar = re.search(r"[\u0600-\u06ff]", self.ask)
        if ar:
            return (f"انتهى العمل دون رد أخير من النموذج. ملفات تغيرت: {'، '.join(files)}. افتحها وراجعها قبل استخدامها." if files else
                    "انتهى العمل دون رد أخير من النموذج، ولم يتغير أي ملف. أرسل الطلب مرة أخرى، أو اختر نموذجا آخر.")
        return (f"The work has ended without a last answer from the model. Files that changed: {', '.join(files)}. Open them and "
                "check them before you use them." if files else
                "The work has ended without a last answer from the model, and no file was changed. Send the request again, or pick "
                "another model.")

    def _offer(self) -> None:
        """A sound copy with the change in it that the work had not put in the folder yet: said, and offered as a draft."""
        try:
            p = _within(self._copy)
            if p is None:
                return
            jid = "copy-" + uuid.uuid4().hex[:8]
            to = Path(self.agent.dir) / "unfinished" / jid
            to.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, to / p.name)
            self.agent.emit({"type": "stopped_part", "job": jid, "what": p.name, "copy": True})
        except Exception as e:  # noqa: BLE001 - no offer
            swallowed(e, "agent.check_in._offer")

    def _copy(self) -> Path | None:
        from meshpool_harness.core import deliver as DL
        name, at = self._target()
        own = self.agent.ws.__dict__.get("_scratch_dir")
        if not own or at is None or not at.is_file() or self._done(changed(self.agent.root, self.t0, [*self._paths(), *self.wrote], self.were)):
            return None
        was = hashlib.sha256(at.read_bytes()).digest()
        got = [Path(p) for p in changed(own, self.t0) if p.lower().endswith(at.suffix.lower())]
        got = [p for p in got if DL.check_file(p)["ok"] and hashlib.sha256(p.read_bytes()).digest() != was]
        same = [p for p in got if p.name.lower() == name.lower()]
        return max(same or got, key=lambda p: p.stat().st_mtime) if same or len(got) == 1 else None


class _None:
    """No turn has begun."""
    open, have = "", 0

    def seen(self, ev):
        pass

    def saved(self, name):
        pass

    def asked(self):
        return False

    def choose(self, card, choice):
        raise ValueError(_words("over"))


NONE = _None()


def answer(session, card: str, choice: str) -> None:
    """What the person pressed on the card (Session's lock is not held)."""
    from meshpool_harness.ui import stop_now as SN
    w = getattr(session.agent, "check_in", NONE)
    were = SN.builds(session) if choice == "have" else []
    if w is not NONE:
        w.leave = lambda: session.stop(now=True)
    w.choose(card, choice)
    if choice == "stop":
        session.stop()
    elif choice == "have":
        for p in list(session.pendings.values()):        # a question it asks about a step that is over
            p["ev"].set()
        SN.offer(session, were)


def keep(session, jid: str) -> list[dict]:
    """The offered copy goes into the person's folder, next to their file. Returns its file rows; [] when it is gone."""
    from meshpool_harness.core import deliver as DL
    if not re.fullmatch(r"copy-[0-9a-f]{8}", jid):
        return []
    at = Path(session.agent.dir) / "unfinished" / jid
    src = next((p for p in at.glob("*") if p.is_file()), None) if at.is_dir() else None
    if src is None:
        return []
    root, n = Path(session.workdir), 1
    while (to := root / f"{src.stem} (draft{'' if n == 1 else f' {n}'}){src.suffix}").exists():
        n += 1
    shutil.copyfile(src, to)
    good, _ = DL.verified([str(to)], session.workdir)
    if good:
        shutil.rmtree(at, ignore_errors=True)            # kept once
    else:
        to.unlink(missing_ok=True)
    return good
