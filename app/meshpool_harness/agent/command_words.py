"""The parts of a sentence about a command that a person has to be able to trust: which files it names (whole names, with
their spaces), whether a script only reads, where a file goes when it leaves the folder, and what is sent to a website.
agent/core.py puts them together into the questions of the approval cards and the lines of the step rows. When a script
cannot be read for certain, the answer here is "not known", never the milder reading."""
from __future__ import annotations

import os
import re
import shlex
from pathlib import Path

from meshpool_harness.core import permrules as PR

_EXT = r"(?:pdf|docx?|xlsx?|xlsm|csv|tsv|pptx?|txt|md|json|png|jpe?g|html?|py|ipynb|zip)"
_BARE = re.compile(r"[\w.~-]+(?:\(\d+\))?\." + _EXT + r"\b(?!\s*\()", re.I)     # a file name in plain, unquoted text (not R's read.csv(...))
_WHOLE = re.compile(r"[^\n\r\t\"'`<>|*?;{}\[\]$=\\/]+\." + _EXT, re.I)        # a whole file name, spaces and all
_QUOTED = re.compile(r"(?P<q>['\"])(?P<s>(?:(?!(?P=q))[^\n\\]|\\.)*)(?P=q)")
_URL = re.compile(r"\b(?:https?|ftp|wss?|file)://[^\s'\"<>)]*", re.I)
_ENV = re.compile(r"[A-Za-z_]\w*\+?=")


def base(p: str) -> str:
    return re.split(r"[\\/]", str(p or "").rstrip("\\/"))[-1]


def _uniq(xs) -> list:
    return list(dict.fromkeys(x for x in xs if x))


def _split(text: str) -> list | None:
    """The words and separators of a command as the shell reads them, or None when its quotes do not close."""
    try:
        lex = shlex.shlex(PR.keep_backslashes(str(text or "")), posix=True, punctuation_chars=";&|<>()\n")
        lex.whitespace, lex.whitespace_split, lex.commenters = " \t\r", True, ""
        return list(lex)
    except ValueError:
        return None


def _in_word(w: str) -> list:
    """The file names in one word of a command: the whole word (after an option's = or curl's @), else the code or text
    inside it."""
    if _URL.match(w):
        return []
    for tail in (w, w.split("=", 1)[1] if "=" in w else "", w.rsplit("@", 1)[1] if "@" in w else ""):
        tail = tail.lstrip("@<")
        if tail and _WHOLE.fullmatch(base(tail)) and "\n" not in tail and not re.search(r"['\"`$;=(]", tail[:-len(base(tail))]):
            return [base(tail)]
    return script_names(w)


def script_names(text: str) -> list:
    """File names in a program: each quoted name in full ('notes from Sam.txt'), then names in plain text. A quoted
    sentence that only mentions a file gives none: half of its name would be a wrong one."""
    t = _URL.sub(" ", str(text or ""))
    found = []

    def quoted(m):
        s = m.group("s")
        if _WHOLE.fullmatch(base(s)):
            found.append((m.start(), base(s)))
        elif not re.search(r"\s", s):
            found.extend((m.start() + x.start(), x.group(0)) for x in _BARE.finditer(s))
        return " " * len(m.group(0))
    rest = _QUOTED.sub(quoted, t)
    found += [(m.start(), m.group(0)) for m in _BARE.finditer(rest)]
    return _uniq(n for _, n in sorted(found, key=lambda x: x[0]))


def file_names(text: str) -> list:
    """The file names (no folders) in a command, in order: quotes and "\\ " are read as the shell reads them."""
    toks = _split(text)
    if toks is None:                              # a quote that never closes
        return script_names(text)
    return _uniq(n for w in toks if not set(w) <= set(";&|<>()\n") for n in _in_word(w))


_LEAD = re.compile(
    r"^(?:Use the office tool [^.:]+? on |Make a (?:PDF of |new (?:PowerPoint deck|spreadsheet|Word document|data analysis|"
    r"office file)(?:, | from )|(?:PDF|Word document|PowerPoint deck)(?:, | ))|Build a spreadsheet |Convert a file |Convert |"
    r"Add slides to |Fill in |Combine decks into |Analyse (?:data )?|Fix .+? in |(?:Change|Shorten) (?:section [\d.]+ of |"
    r"[“\"].*?[”\"] of )?|Shorten |Check |Read |Open |View |Work on )")


def title_names(title: str) -> list:
    """The file names in a plain sentence of ours ("Convert Q3 board review.pptx to PDF"), where nothing is quoted: what
    stands between the opening words and the ending, or between two names of a list."""
    out, at, t = [], 0, str(title or "").strip()
    for m in re.finditer(r"\." + _EXT + r"\b", t, re.I):
        part = t[at:m.end()]
        part = _LEAD.sub("", part) if not at else re.sub(r"^\s*(?:, | and | from |,)\s*", "", part)
        at = m.end()
        if not _WHOLE.fullmatch(base(part)) or re.search(r"[:“”]", part):
            part = (_BARE.findall(part) or [""])[-1]
        out.append(base(part).strip())
    return _uniq(out)


def listed(names: list, n: int = 3) -> str:
    """"a.csv, b.csv, c.csv and more": a name left out is always said."""
    return ", ".join(names[:n]) + (" and more" if len(names) > n else "")


_GONE = re.compile(r"\b(?:os\s*\.\s*(?:remove|unlink|rmdir)|shutil\s*\.\s*rmtree|(?:fs\s*\.\s*)?(?:unlinkSync|rmSync)|file\.remove)\s*\(")
_PATH_GONE = re.compile(r"\bPath\(\s*[rRbBuU]{0,2}(?P<q>['\"])(?P<s>[^'\"\n]+)(?P=q)\s*\)\s*\.\s*(?:unlink|rmdir)\s*\(")


_PS_VALUE = re.compile(r"-(?:ea|erroraction|filter|include|exclude|stream|credential)$", re.I)      # Remove-Item options with a value


def deleted(steps: list) -> str:
    """What the deleting steps of a command delete, by name: "notes from Sam.txt, a.csv and more"; "" when no file can be
    named. A folder, a pattern or a computed name beside the named ones is said as "and more"."""
    names, more = [], False
    for step in steps:
        w = PR.words_of(step) or []
        while w and (_ENV.match(w[0]) or w[0] in ("do", "then", "else", "(", "{")):
            w = w[1:]
        progs = [PR._prog_name(x.lstrip("({")).lower() for x in w]
        if progs and progs[0] in PR.RUN_NEXT:                # sudo rm x, find ... | xargs rm
            n = next((i for i, p in enumerate(progs) if p in PR.DELETE_PROGS), 0)
            w, progs = w[n:], progs[n:]
        if progs and progs[0] in PR.DELETE_PROGS:
            skip = False
            for a in (x for y in w[1:] for x in (y.split(",") if progs[0] in ("remove-item", "ri") else [y])):
                if skip or a.startswith("-") or re.fullmatch(r"[\d&]?>.*|\|\||/[a-zA-Z]", a):
                    skip = bool(_PS_VALUE.match(a) or re.fullmatch(r"[\d&]?>+", a)) and not skip      # rm a.csv > log.txt
                    continue
                if _WHOLE.fullmatch(base(a)) and "$" not in a:
                    names.append(base(a))
                else:
                    more = more or bool(a.strip())
            continue
        calls = [_args(step, m.end()) for m in _GONE.finditer(step)]
        if calls or _PATH_GONE.search(step):
            for a in calls:
                m = re.fullmatch(r"\s*[rRbBuU]{0,2}(['\"])(.+?)\1\s*(?:,.*)?", a, re.S)
                if m and _WHOLE.fullmatch(base(m.group(2))):
                    names.append(base(m.group(2)))
                else:
                    more = True
            names += [base(m.group("s")) for m in _PATH_GONE.finditer(step)]
            continue
        names += file_names(step)
    names = _uniq(names)
    return listed(names) + (" and more" if more and 0 < len(names) <= 3 else "") if names else ""


# ---------- the steps of a command ------------------------------------------------------------------------------------
_LEADING = re.compile(r"^(?:(?:do|then|else|elif|if|while|until|time)(?=\s|$)|!(?=\s)|[({])\s*")
_NO_STEP = re.compile(r"^(?:for|case|select|done|fi|esac|break|continue|cd|export|set|echo|true|false|:|mkdir|sleep|\[|\[\[|test|read|"
                      r"shift|local|exit|wait)(?=[\s;)<>]|$)|^[)}\s;]*$|^[A-Za-z_]\w*=\S*$")


def steps_of(script: str) -> list:
    """The commands of a script that do something: split where the shell splits, without the words that only build a loop
    or a choice (for, do, done, if, then, fi, case ...) and without cd, echo, mkdir and settings."""
    out = []
    for x in PR._segments(str(script or "")):
        was = None
        while was != x:
            was, x = x, re.sub(r"^case\s.*?\sin(?:\s+|$)", "", _LEADING.sub("", x, count=1).strip(), flags=re.S)
            x = re.sub(r"^[^\s()'\"]+\)\s+", "", x)      # a case pattern: "*.csv) rm x"
            if x.endswith(")") and x.count(")") > x.count("("):
                x = x[:-1].rstrip()                      # "(make && ls)" is two steps
        if x and (not _NO_STEP.match(x) or re.match(r"echo\b", x) and PR.writes(x)):
            out.append(x)
    return out


def program(step: str) -> str:
    """The program one step runs, without a folder; settings in front of it (A=1 make) are passed over."""
    for w in str(step or "").split():
        if not _ENV.match(w):
            w = w.lstrip("({").strip("'\"")
            return PR._prog_name(w.rstrip("/\\")) or w
    return ""


# ---------- does a script write? --------------------------------------------------------------------------------------
_LIT = r"(?:[rRbBuU]{0,2})(?P<q>['\"])(?P<s>(?:(?!(?P=q))[^\n\\]|\\.)+)(?P=q)"
_OPEN = re.compile(r"\b(?:(?:io|codecs|gzip|bz2|lzma|zipfile|tarfile)\s*\.\s*)?(?:open|ZipFile)\s*\(")
_MODE = re.compile(r"\bmode\s*=\s*['\"](?P<a>[\w+:|]*)['\"]|^\s*['\"](?P<b>[rwaxbtU+:|\w]*)['\"]")
# calls that save to the file they are given; "arg" is which argument holds it
_SAVES = re.compile(r"(?:\.|\b)(?:save|savefig|to_csv|to_excel|to_json|to_html|to_markdown|to_parquet|to_pickle|to_xml|to_feather|"
                    r"write_csv|write_excel|write_html|write_image|write_parquet|savetxt|savez|savez_compressed|imwrite|imsave|output|"
                    r"ExcelWriter|xlsxwriter\.Workbook|SimpleDocTemplate|Canvas|PdfPages|"
                    r"write\.csv|writeFileSync|writeFile|appendFileSync|appendFile|createWriteStream|ggsave)\s*\(")
_PATH_WRITE = re.compile(r"(?:\bPath\(\s*" + _LIT + r"\s*\)|\b(?P<v>[A-Za-z_]\w*))\s*\.\s*(?:write_text|write_bytes|touch|"
                         r"open\(\s*(?:mode\s*=\s*)?['\"]\w*[wax+])")
_COPIES = re.compile(r"\bshutil\s*\.\s*(?:copy|copy2|copyfile|move)\s*\(|\bos\s*\.\s*(?:rename|replace)\s*\(")
# signs of writing or running something that name no file this can read
_OTHER = re.compile(
    r"\bsubprocess\b|\bfrom\s+(?:shutil|os)\s+import\b|\bchild_process\b|\bexec\w*\s*\(|\beval\s*\(|\b__import__\b|\brunpy\b"
    r"|\bos\s*\.\s*(?:system|popen|exec\w*|spawn\w*|open|truncate|symlink|link|chmod|chown|startfile|makedirs|mkdir|remove|unlink|"
    r"rmdir|removedirs|rename|renames|replace)\b|\bshutil\b(?!\s*\.\s*which)|\bimportlib\b|\bsqlite3\b|\b(?:pyautogui|win32com)\b"
    r"|\.\s*(?:unlink|rmdir|mkdir|symlink_to|hardlink_to|write|writelines|writestr|write_\w+|touch|to_sql|to_hdf|to_file|tofile|"
    r"extractall|SaveAs|SaveCopyAs)\s*\(|(?<!str)\.\s*extract\s*\(|\.\s*rename\s*\(\s*(?!(?:columns|index|mapper|axis|inplace)\b|\{)"
    r"|\bjoblib\s*\.\s*dump\b|\bFileHandler\s*\(|\bfilename\s*=|\bfs\s*\.\s*(?!readFile|existsSync|statSync|readdir)\w+\s*\("
    r"|(?<!Image)(?<!fitz)(?<!pdfplumber)(?<!io)(?<!codecs)(?<!gzip)(?<!bz2)(?<!lzma)(?<!tarfile)\.\s*open\s*\(\s*(?:mode\s*=\s*)?[A-Za-z_]")
_ANY_WRITE = re.compile(r"\b(?:write|save|append|sink|unlink|remove|rename|delete|system|spawn|exec|copy|move|mkdir|touch|dump|"
                        r"File\.(?:write|open|new)|file)\w*(?:[.]\w+)?\s*(?:\(|<-)", re.I)
# R: a plot or a table that goes to a file, output sent to one, and calls by a name that is worked out
_R_WRITE = re.compile(r"\b(?:pdf|png|jpeg|tiff|bmp|svg|cairo_pdf|fwrite|write\w*|save\w*|sink|dput|do\.call|match\.fun|get|mget|source|unz|gzfile|bzfile|xzfile|url|"
                      r"download\.file|file\.\w+|dir\.create|Sys\.\w+|system2?|shell)\b(?:\.\w+)?|\bfile\s*=|\.Internal|\.Primitive")
_R_READ = re.compile(r"\b(?:read[\w.]*|fread|scan|readLines|readRDS|load|file\.(?:exists|info|size|path)|Sys\.(?:time|Date|getenv))\s*\([^()\n]*\)?")
_STDOUT = re.compile(r"\b(?:sys\.)?std(?:out|err)(?:\.buffer)?\s*\.\s*(?:write|writelines)\s*\(|\bprocess\.stdout\.write\s*\(")


def _args(code: str, at: int) -> str:
    """The text between the bracket that closes just before `at` and its partner."""
    depth, q, i = 1, "", at
    while i < len(code) and depth:
        ch = code[i]
        if q:
            if ch == "\\":
                i += 1
            elif ch == q:
                q = ""
        elif ch in "'\"":
            q = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        i += 1
    return code[at:i - 1] if not depth else code[at:]


def _commas(args: str) -> list:
    out, depth, q, cur, esc = [], 0, "", "", False
    for ch in args:
        if q:
            cur += ch
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == q:
                q = ""
            continue
        if ch in "'\"":
            q = ch
        depth += (ch in "([{") - (ch in ")]}")
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return out + [cur] if cur.strip() else out


# Perl and Ruby call without brackets (unlink "a.csv"), so the words alone count, wherever they stand; what only reads is named
_PERL_RUBY = re.compile(
    r"`|\b(?:qx|system|exec|spawn|fork|popen\w*|eval|send|require|load|open|sysopen|syswrite|write\w*|print\s+\{|unlink|rename|rmdir|mkdir\w*|truncate|"
    r"link|symlink|chmod|chown|utime|copy|move|rm\w*|cp|mv|touch|remove\w*|delete_if_exists|save\w*|dump|inplace_mode)\b|%x\W|\bdo\s+['\"]"
    r"|\b(?:FileUtils|Pathname|IO|Dir)\b|\bFile\s*(?:\.|::)\s*(?!(?:read|readlines|foreach|exists?\?|size|basename|extname|dirname|join)\b)\w+"
    r"|\bCSV\s*\.\s*(?!(?:read|foreach|table|parse)\b)\w+|\buse\s+(?!strict\b|warnings\b|utf8\b|List::|POSIX\b|feature\b)\w+|\$\^I|/\w*e\w*\s*(?:;|$)")
# JavaScript: only these parts of Node and these packages are known
_JS_KNOWN = frozenset("fs fs/promises path util url readline assert events stream buffer string_decoder perf_hooks querystring zlib crypto os lodash "
                      "moment dayjs date-fns papaparse csv-parse csv-parse/sync xlsx exceljs mathjs d3 simple-statistics iconv-lite".split())
_JS_WRITERS = r"(?:writeFile|appendFile|copyFile|write|append|unlink|rename|truncate|symlink|link|chmod|chown|mkdir|mkdtemp|rmdir|rm|cp|open|utimes)(?:Sync)?|createWriteStream"


def _js_hides(code: str) -> bool:
    """A JavaScript program uses a part of Node or a package that is not known to only read, or a writing call under
    another name ({writeFileSync: w} = require("fs"))."""
    bare = _QUOTED.sub("''", code)
    if re.search(r"\bprocess\s*\.\s*(?:binding|dlopen|mainModule|kill)|\bnew\s+Function\b|\bFunction\s*\(|\bimport\s*\(|\bglobalThis\b|\bDeno\b|\bBun\b"
                 r"|\beval\b|\b(?:fs|fsp)\s*\[|\brequire\s*\([^()]*\)\s*\[|\]\s*\(|\{\s*\[[^\]]*\]\s*:", bare):
        return True
    used = re.findall(r"\brequire\b(\s*\(\s*['\"][^'\"]+['\"]\s*\))?", code) + re.findall(r"\bfrom\s*(['\"][^'\"]+['\"])|\bimport\s*(?=['\"])(['\"][^'\"]+['\"])", code)
    for m in used:
        name = re.sub(r"^[\s('\"]+|[\s)'\"]+$", "", "".join(m)).removeprefix("node:")
        if name not in _JS_KNOWN:
            return True
    for names in re.findall(r"\{([^{}()]*)\}\s*=\s*require\s*\(\s*['\"](?:node:)?fs|\bimport\s*\{([^{}]*)\}\s*from\s*['\"](?:node:)?fs", code):
        if any(re.search(r":|\bas\b", x) and re.match(_JS_WRITERS, x.strip()) for n in names for x in n.split(",")):
            return True
    return bool(re.search(r"\.\s*(?:writeFile|appendFile|copyFile|\w+Sync|createWriteStream)\b(?!\s*\()|"
                          r"(?<!\w)(?:rm|cp|unlink|link|symlink|truncate|chmod|chown|utimes|rename|mkdtemp)(?:Sync)?\s*\(", bare))


def written_files(code: str, lang: str = "Python") -> tuple:
    """(does it write?, [the paths it writes]) for the text of a program. The list is None when a sign of writing names no
    path that can be read here: a computed name, a command it runs, a library that saves on its own. Python is read from
    its syntax (agent/script_words.py), the other languages from the words in them."""
    if lang in ("", "Python"):
        from meshpool_harness.agent import script_words as SW
        got = SW.python_writes(code)
        if got is not None:
            return got[0], got[1]
    elif lang in ("Perl", "Ruby"):
        return (True, None) if _PERL_RUBY.search(re.sub(r"(?m)^\s*#.*$", "", str(code or ""))) else (False, [])
    c = _STDOUT.sub(" (", re.sub(r"(?m)^\s*(?:#|//).*$", "", str(code or "")))
    known: dict = {}
    for m in re.finditer(r"(?m)(?:^|[;\s])(?:const\s+|let\s+|var\s+)?([A-Za-z_]\w*)\s*=\s*(?:(?:pathlib\.)?Path\(\s*)?" + _LIT +
                         r"\s*\)?\s*(?=$|[;#\n])", c):
        known[m.group(1)] = None if m.group(1) in known and known[m.group(1)] != m.group("s") else m.group("s")
    for k in known:                                    # set again some other way: its value is not known
        if len(re.findall(r"(?<![\w.])" + k + r"\s*(?:[-+*/%|&]|//)?=(?!=)|\bfor\s+[^:\n]*\b" + k + r"\b[^:\n]*\bin\b|\bas\s+" + k + r"\b", c)) > \
                len(re.findall(r"(?<![\w.])" + k + r"\s*=\s*(?:(?:pathlib\.)?Path\(\s*)?[rRbBuU]{0,2}['\"]", c)):
            known[k] = None
    for m in re.finditer(r"\bExcelWriter\(\s*" + _LIT + r"[^()\n]*\)\s+as\s+([A-Za-z_]\w*)", c):
        known[m.group(3)] = m.group("s")               # with pd.ExcelWriter("Sales report.xlsx") as w: df.to_excel(w)

    def path_of(arg: str):
        a = arg.strip()
        m = re.fullmatch(r"(?:[a-z_]+\s*=\s*)?(?:(?:pathlib\.)?Path\(\s*)?" + _LIT + r"\s*\)?", a)
        if m:
            return m.group("s")
        m = re.fullmatch(r"(?:[a-z_]+\s*=\s*)?(?:str\(\s*)?([A-Za-z_]\w*)\s*\)?", a)
        return known.get(m.group(1)) if m else None
    paths, sure, left = [], True, c

    def add(p):
        nonlocal sure
        if p and not re.search(r"[*?{}]", p):
            paths.append(p)
        else:
            sure = False
    opened = False
    for m in _OPEN.finditer(c):
        if c[:m.start()].rstrip().endswith("."):
            continue                                   # Path(x).open("w") below; Image.open(x) reads
        args = _commas(_args(c, m.end()))
        rest = ",".join(args[1:])
        mode = _MODE.search(rest)
        if mode is None and args[1:] and not re.match(r"\s*\w+\s*=", args[1]):
            opened, sure = True, False                 # open(x, how): the mode is worked out
            continue
        if mode is not None and re.search(r"[wax+]", mode.group("a") or mode.group("b") or ""):
            opened = True
            add(path_of(args[0]) if args else None)
    for m in _SAVES.finditer(c):
        args = _commas(_args(c, m.end()))
        if re.search(r"to_(?:csv|json|html|markdown|xml)\s*\($", m.group(0)) and (not args or re.match(r"\s*(?!path)\w+\s*=", args[0])):
            continue                                   # df.to_csv() with no file gives the text back
        opened = True
        i = 1 if re.search(r"write\.csv\s*\($", m.group(0)) and len(args) > 1 else 0
        p = path_of(args[i]) if args else None
        add(p if p and re.search(r"\.\w{1,6}$", p) else None)
    for m in _PATH_WRITE.finditer(c):
        opened = True
        add(m.group("s") or known.get(m.group("v")))
    for m in _COPIES.finditer(c):
        args = _commas(_args(c, m.end()))
        p = path_of(args[1]) if len(args) > 1 else None
        opened = True
        add(p if p and re.search(r"\.\w{1,6}$", p) else None)
        if re.search(r"move|rename|replace", m.group(0)):
            sure = False                               # it takes a file away too: more than its name says
    left = _COPIES.sub(" ", _SAVES.sub(" ", _PATH_WRITE.sub(" ", c)))
    left = re.sub(r"(?m)(?:^|(?<=;))\s*import\s+(?![^\n;]*subprocess)[^\n;]*", " ", left)      # what is imported is judged where it is used
    if opened and paths:                               # f.write(...) into a file that was named above
        left = re.sub(r"\.\s*(?:write|writelines|writestr)\s*\(", " (", left)
        left = re.sub(r"\bos\s*\.\s*(?:makedirs|mkdir)\s*\(|\.\s*mkdir\s*\(", " (", left)
    bare = _QUOTED.sub("''", left)
    if re.search(r"(?<![\w.])open\b(?!\s*[(=])|\b(?:__builtins__|builtins)\b|(?<![\w.])(?:getattr|globals|vars|compile)\s*\(", bare):
        opened, sure = True, False                     # open by another name: what it does with it is not followed
    if lang == "JavaScript" and _js_hides(c) or lang == "R" and _R_WRITE.search(_R_READ.sub(" ", left)):
        opened, sure = True, False
    if _OTHER.search(left) or (lang not in ("", "Python") and _ANY_WRITE.search(left)):
        opened, sure = True, False
    return opened, (_uniq(paths) if sure else None)


_RUNS_CODE = re.compile(r"^(?:python[\d.]*|node|Rscript|R|ruby|perl)$")
_LANG_FILE = re.compile(r"\.(?:py|js|mjs|cjs|R|rb|pl)$", re.I)


def runs_program(step: str) -> bool:
    return bool(_RUNS_CODE.match(program(step)))


_LANG = {"python": "Python", "node": "JavaScript", "Rscript": "R", "R": "R", "ruby": "Ruby", "perl": "Perl"}
_QUIET_MODULE = re.compile(r"-?(?:strict|warnings|utf8|open|feature|List::Util|POSIX|Data::Dumper|Text::CSV(?:_XS)?|csv|json|date|set|time)\b", re.I)


def _perl_ruby(prog: str, rest: list) -> tuple:
    """(program text or None, the other words, does it write over the files it is given?, does it load something unknown?) for
    the options of a perl or ruby call: in -pi -e '...' a.csv the i writes the result back into a.csv."""
    code, words, over, more, i = [], [], False, False, 0
    while i < len(rest):
        a = rest[i]
        if a == "--" or not a.startswith("-") or a == "-":
            words += rest[i + 1 if a == "--" else i:]
            break
        j = 1
        while j < len(a):
            ch, tail = a[j], a[j + 1:]
            if ch == "e" or ch == "E" and prog == "perl":
                i += 0 if tail else 1
                code.append(tail or (rest[i] if i < len(rest) else ""))
                break
            if ch == "i":                                  # what follows it is the ending of a safety copy
                over = True
                break
            if ch in "Mm" and prog == "perl" or ch in "rIC" and prog == "ruby" or ch == "I":
                i += 0 if tail else 1
                more = more or ch in "IC" or not _QUIET_MODULE.match(tail or (rest[i] if i < len(rest) else ""))
                break
            if ch in "FCDxVdKW" or a.startswith("--"):
                break
            j += 1
        i += 1
    return "\n".join(code) if code else None, words, over, more


def _scripts(command: str, root) -> tuple:
    """([(language, program text)], [paths it writes that the command itself tells], folder it runs in, all of it seen?, the
    names it writes over in place) for a command that runs a program: `-c` code, a heredoc, or the script file when it is there. Not seen: a module (python -m
    x), a file that is not there, and any other step that does more than read."""
    from meshpool_harness.core import tools as T
    codes, wrote, seen, cwd, bodies, made, over = [], [], True, str(root or ""), [], {}, set()
    s, flat, at = str(command or ""), "", 0
    for m in re.finditer(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n", s):
        if m.start() < at:
            continue
        end = re.search(r"^[ \t]*" + re.escape(m.group(2)) + r"[ \t]*$", s[m.end():], re.M)
        flat += s[at:m.start()] + f" @@body{len(bodies)}@@ " + m.group(3) + "\n"
        bodies.append(s[m.end():m.end() + end.start()] if end else s[m.end():])
        at = m.end() + end.end() if end else len(s)
    flat += s[at:]
    for seg in PR._segments(flat):
        toks = _split(_LEADING.sub("", seg))
        if toks is None:
            return codes, wrote, cwd, False, over
        w, i = [], 0
        while i < len(toks):                           # redirections out of the way, their files kept
            t = toks[i]
            if t in (">", ">>", ">|", "&>", "&>>", ">&", "<") and i + 1 < len(toks):
                if t != "<" and not re.fullmatch(r"/dev/(?:null|stdout|stderr)|\d", toks[i + 1]):
                    wrote.append(os.path.join(cwd, os.path.expanduser(toks[i + 1])))
                if w and re.fullmatch(r"[012]", w[-1]):
                    w.pop()
                i += 2
                continue
            w.append(t)
            i += 1
        while w and _ENV.match(w[0]):
            w = w[1:]
        body = next((bodies[int(x[6:-2])] for x in w if re.fullmatch(r"@@body\d+@@", x)), None)
        w = [x for x in w if not re.fullmatch(r"@@body\d+@@", x)]
        if not w or _NO_STEP.match(shlex.join(w)):
            if len(w) == 2 and w[0] == "cd":
                cwd = os.path.join(cwd, os.path.expanduser(w[1]))
            continue
        if not _RUNS_CODE.match(PR._prog_name(w[0])):
            if body is not None and w[0] in ("cat", "tee"):
                files = wrote[-1:] if w[0] == "cat" else [os.path.join(cwd, x) for x in w[1:] if not x.startswith("-")]
                wrote += files if w[0] == "tee" else []
                made.update({os.path.normpath(f): body for f in files})
            elif not T.read_only(shlex.join(w)):
                seen = False
            continue
        rest, prog = w[1:], PR._prog_name(w[0])
        lang = _LANG.get(prog, "Python")
        if prog in ("perl", "ruby"):
            text, rest, in_place, more = _perl_ruby(prog, rest)
            seen = seen and not more
            files = rest if text is not None else rest[1:]
            if in_place:
                over.update(base(f) for f in files)
                seen = seen and bool(files) and not any(re.search(r"[*?\[{$`]", f) for f in files)
                wrote += [os.path.join(cwd, os.path.expanduser(f)) for f in files]
            if text is not None:
                codes.append((lang, text))
                continue
        code = next((k for k, a in enumerate(rest) if a in ("-c", "-e", "--eval") or prog == "node" and a in ("-p", "-pe", "--print")
                     or re.fullmatch(r"-[A-Za-z]*c", a)), None)
        pos = [a for a in rest if not a.startswith("-")]
        if "-m" in rest[:code]:
            seen = False
        elif code is not None and code + 1 < len(rest):
            codes.append((lang, rest[code + 1]))
            seen = seen and not any(a in ("-r", "--require", "--import") for a in rest[:code])
        elif pos and _LANG_FILE.search(pos[0]):
            f = os.path.normpath(os.path.join(cwd, pos[0]))
            try:
                text = made.get(f) or (Path(f).read_text(encoding="utf-8", errors="replace")
                                       if root and os.path.isfile(f) and os.path.getsize(f) < 400_000 else "")
            except (OSError, ValueError):
                text = ""
            codes.append((lang, text))
            seen = seen and bool(text)
        elif body is not None:
            codes.append((lang, body))
        elif not any(a in ("--version", "-V") for a in rest):
            seen = False
    return codes, wrote, cwd, seen, over


CAN_CHANGE = "Run a step that can change files in this folder"
CAN_NET = "Run a step that can use the internet and change files in this folder"
CAN_OUTSIDE = "Run a step that can use files outside this folder"


def _reaches_out(code: str, root) -> bool:
    """The program names the home folder, or a path outside the folder that is not a temporary or a system one."""
    if PR._HOME_REF.search(code):
        return True
    for m in _QUOTED.finditer(code):
        p = m.group("s")
        if re.match(r"~[/\\]|/(?:home|Users|root|mnt|media|Volumes)/|[A-Za-z]:\\", p) or re.match(r"\.\.(?:[/\\]|$)", p):
            if "\n" not in p and not PR._inside(p, root):
                return True
    return False


def script_line(command: str, lang: str, root=None, before: bool = True) -> tuple:
    """(what, words, the program text) for a command that runs a program, for its question: ("reads", "a.csv") when
    nothing in it writes, with the files it names; ("writes", "Change budget.csv") when every file it writes is known,
    where one that is not there yet is made; ("unclear", "") when it cannot be told; ("reaches", the sentence) when the
    script goes online or into the person's other folders. `before`: the step has not run yet, so what is there now tells
    a changed file from a new one; otherwise, and without a folder, the word is "Save"."""
    codes, paths, cwd, seen, over = _scripts(PR.unwrap(command), root)
    text = "\n".join(c for _, c in codes)
    from meshpool_harness.agent import script_words as SW
    if PR.NETWORK.search(text) or any((SW.python_writes(c) or (0, 0, False))[2] for k, c in codes if k == "Python"):
        return "reaches", CAN_NET, text
    if root and _reaches_out(text, root):
        return "reaches", CAN_OUTSIDE, text
    if not codes or not seen:
        return "unclear", "", text
    for lang, code in codes:
        if any(os.path.isfile(os.path.join(cwd, m.group(1).replace(".", "/") + ".py")) or os.path.isdir(os.path.join(cwd, m.group(1).split(".")[0]))
               for m in re.finditer(r"(?m)^\s*(?:import|from)\s+([A-Za-z_][\w.]*)", code)):
            return "unclear", "", text                 # it runs the folder's own code too
        w, p = written_files(code, lang)
        if w and p is None:
            return "unclear", "", text
        paths += [os.path.join(cwd, os.path.expanduser(x)) for x in p or []]
    if not paths:
        return "reads", listed(_uniq([n for _, c in codes for n in script_names(c)] or
                                     [n for n in file_names(command) if not _LANG_FILE.search(n)])), text
    names = _uniq(base(p) for p in paths)
    if root and any(not PR._inside(p, root) and not any(PR._within(Path(os.path.realpath(p)), t, strict=True) for t in PR._temp_roots())
           for p in paths):
        return "writes", f"Change {listed(names)}, outside the project folder", text
    if set(names) <= over:
        return "writes", "Change " + listed(names), text
    if not root or not before:
        return "writes", "Save " + listed(names), text
    there = _uniq(base(p) for p in paths if os.path.exists(p))
    new = [n for n in names if n not in there]
    if there and new:
        return "writes", f"Change {listed(there)} and make {listed(new)}", text
    return "writes", f"Change {listed(there)}" if there else f"Make {listed(new)}", text


# ---------- sending a file ----------------------------------------------------------------------------------------------
_FAR = re.compile(r"^[\w.-]+@[\w.-]+:(?!\\)|^[\w.-]{2,}:(?!\\)|^(?:rsync|scp|ssh)://", re.I)      # another computer, not C:\\
SENDERS = ("curl", "wget", "scp", "rsync")
_CURL_VALUE = set("AbcCdDeEFhHKmoPQrtTuUwxXyYz")          # curl's short options that take a value
_CURL_SENDS = {"F": "form", "T": "file", "d": "data", "--form": "form", "--upload-file": "file", "--data": "data",
               "--data-binary": "data", "--data-ascii": "data", "--data-urlencode": "named", "--json": "data",
               "--post-file": "file", "--body-file": "file"}


# long options of curl and wget that take the next word: it is no file and no address the command goes to
_LONG_VALUE = frozenset("--" + x for x in
    "header user-agent user proxy proxy-user referer cookie cookie-jar output output-dir request max-time connect-timeout retry retry-delay "
    "retry-max-time limit-rate cacert capath cert cert-type key key-type pass ciphers resolve connect-to interface range write-out config "
    "form-string data-raw max-redirs max-filesize noproxy preproxy socks5 socks5-hostname socks4 unix-socket netrc-file quote ftp-port "
    "local-port oauth2-bearer aws-sigv4 trace trace-ascii stderr dump-header time-cond speed-limit speed-time tls-max doh-url variable "
    "output-document output-file directory-prefix post-data body-data method password http-user http-password load-cookies save-cookies "
    "ca-certificate certificate private-key tries timeout wait base input-file".split())
_SCP_VALUE = set("cDFiJloPSX")
_RSYNC_VALUE = set("efBMT@")
_RSYNC_LONG = frozenset("--" + x for x in
    "rsh exclude include exclude-from include-from files-from filter rsync-path block-size max-size min-size timeout contimeout port "
    "password-file log-file log-file-format out-format bwlimit partial-dir temp-dir compare-dest copy-dest link-dest backup-dir suffix "
    "chmod chown usermap groupmap compress-level compress-choice checksum-choice skip-compress modify-window remote-option address "
    "sockopts info debug iconv max-delete stop-after stop-at early-input write-batch read-batch protocol".split())


def _to_copy(words: list, short: set, long: frozenset) -> tuple:
    """(what an scp or rsync call copies and where to, [(option, value)]): the value of an option (the SSH key after -i,
    the port after -P, the command after -e) is no file that is sent."""
    pos, opts, i, plain = [], [], 0, False
    while i < len(words):
        a = words[i]
        if plain or not a.startswith("-") or a == "-":
            pos.append(a)
        elif a == "--":
            plain = True
        elif a.startswith("--"):
            k, eq, v = a.partition("=")
            if not eq and k in long:
                i += 1
                v = words[i] if i < len(words) else ""
            opts.append((k, v))
        else:
            for j, ch in enumerate(a[1:], 1):
                if ch in short:
                    v = a[j + 1:]
                    if not v:
                        i += 1
                        v = words[i] if i < len(words) else ""
                    opts.append((ch, v))
                    break
                opts.append((ch, ""))
        i += 1
    return pos, opts


def _starts_more(opts: list) -> bool:
    """scp or rsync is told to start a program other than ssh, or to take the files away afterwards."""
    for k, v in opts:
        if k in ("e", "--rsh", "S") and v and PR._prog_name(v.split()[0]) != "ssh" or re.search(r"(?:Proxy|Local)Command", v, re.I) \
                or k == "--remove-source-files":
            return True
    return False


def _options(words: list, value: set) -> list:
    """(option, value) for each option of a curl-like call; option "" for a plain word."""
    out, i = [], 0
    while i < len(words):
        a = words[i]
        if a.startswith("--"):
            k, eq, v = a.partition("=")
            if not eq and (k in _CURL_SENDS or k in _LONG_VALUE or k == "--url") and i + 1 < len(words):
                i += 1
                v = words[i]
            out.append((k, v))
        elif a.startswith("-") and len(a) > 1:
            for j, ch in enumerate(a[1:], 1):
                if ch in value:
                    v = a[j + 1:]
                    if not v and i + 1 < len(words):
                        i += 1
                        v = words[i]
                    out.append((ch, v))
                    break
        else:
            out.append(("", a))
        i += 1
    return out


def _host(w: str) -> str:
    m = re.match(r"(?:[a-z][\w+.-]*://)?(?:[^@/\s]*@)?([\w.-]+)", w, re.I)
    return m.group(1) if m else ""


def _shown(path: str, root) -> str:
    """A file's name; with where it is when that is not the chat's folder (an SSH key is not "a file here")."""
    p = os.path.expanduser(re.sub(r"^\$\{?HOME\}?(?=/)", "~", path))
    out = p.startswith("/") or ".." in re.split(r"[/\\]", p) or bool(re.match(r"[A-Za-z]:[\\/]|\\\\", p))
    if out and root:
        out = not PR._inside(p, root)
    if not out:
        return base(path)
    home = os.path.expanduser("~")
    return "~" + p[len(home):] if p.startswith(home + "/") else p


def send_title(script: str, root=None) -> str:
    """"Send budget_notes.txt to collect.example.net" for a command that uploads: curl -F, -T, -d @file, wget --post-file,
    scp and rsync to another computer; with "and run other steps" when the sending step itself does more than send. ""
    when nothing in it sends a file."""
    names, hosts, earlier, more = [], [], [], False
    for seg in PR._segments(str(script or "")):
        w = PR.words_of(seg)
        if w is None:
            continue
        while w and (_ENV.match(w[0]) or w[0] in ("do", "then", "else", "time", "sudo", "(", "{")):
            w = w[1:]
        if not w:
            continue
        prog = PR._prog_name(w[0]).lstrip("(")
        if prog in ("curl", "wget"):
            opts, sent = _options(w[1:], _CURL_VALUE if prog == "curl" else set()), []
            for k, v in opts:
                how = _CURL_SENDS.get(k)
                f = ""
                if how == "file":
                    f = v
                elif how == "form":
                    m = re.match(r"[^=]*=[@<](.+)", v, re.S)
                    f = m.group(1).split(";")[0].strip("\"") if m else ""
                elif how:
                    m = re.match(r"@(.+)" if how == "data" else r"[\w-]*@(.+)", v, re.S)
                    f = m.group(1) if m else ""
                    if not f and re.search(r"\$\(|`", v):
                        sent += file_names(re.sub(r"[`$()]", " ", v)) or ["files"]
                if f == "-":
                    sent += earlier or ["files"]              # what the step before it printed
                elif f:
                    sent += [_shown(x, root) for x in f.split(",") if x]
            if sent:
                names += sent
                far = [v for k, v in opts if (not k or k == "--url") and _host(v)]
                far.sort(key=lambda v: (not _URL.match(v), bool(_WHOLE.fullmatch(v)), "." not in v))
                hosts += [_host(v) for v in ([v for v in far if _URL.match(v)] or far[:1])]      # it goes to each address
        elif prog in ("scp", "rsync"):
            pos, opts = _to_copy(w[1:], *((_SCP_VALUE, frozenset()) if prog == "scp" else (_RSYNC_VALUE, _RSYNC_LONG)))
            if len(pos) > 1 and _FAR.match(pos[-1]):
                more = more or _starts_more(opts)
                near = [a for a in pos[:-1] if not _FAR.match(a)]
                if near:
                    names += [_shown(a, root) if re.search(r"\w", a) else "files" for a in near]
                    hosts.append(_host(re.sub(r":(?!//).*$", "", pos[-1])))
        earlier = file_names(seg)
    if not names:
        return ""
    return f"Send {listed(_uniq(names))} to {listed(_uniq(hosts), 2) or 'a website'}" + (" and run other steps" if more else "")


# ---------- leaving the folder ------------------------------------------------------------------------------------------
_PLACES = {"desktop": "your Desktop", "documents": "your Documents", "downloads": "your Downloads"}


def _place(dest: str, root) -> str:
    """Where a path outside the folder is: "your Desktop", "a temporary folder", "~/Archive", "" when not known."""
    home, p = os.path.realpath(os.path.expanduser("~")), os.path.normpath(dest)
    if "\0" in p:                                        # no folder known: only a name such as ../Desktop tells
        return _PLACES.get(base(p).lower(), "")
    in_home = p == home or p.startswith(home + os.sep)
    if not in_home and any(PR._within(Path(p), t, strict=False) for t in PR._temp_roots()):
        return "a temporary folder"
    if not in_home:
        return p
    rel = p[len(home):].strip("/\\")
    return _PLACES.get(rel.lower(), "~/" + rel.replace("\\", "/")) if rel else "your home folder"


def outside(dest: str, root) -> str:
    """" outside this folder, on your Desktop" for a file written to `dest`; "" in the folder, in a temporary folder or
    when it cannot be told."""
    d = re.sub(r"^\$\{?HOME\}?(?=/|$)", "~", str(dest or "").strip("'\""))
    if not root or not d or "$" in d:
        return ""
    r = os.path.realpath(str(root))
    p = os.path.realpath(os.path.join(r, os.path.expanduser(d)))
    if p == r or p.startswith(r + os.sep) or p.startswith("/dev/"):
        return ""
    place = _place(os.path.dirname(p), root)
    if place == "a temporary folder":
        return ""
    return " outside this folder" + (f", {'on' if place == 'your Desktop' else 'in'} {place}" if place else "")


def leave_title(script: str, root=None) -> str:
    """"Move notes.txt out of this folder" or "Save a copy of a.txt outside this folder, on your Desktop" for a command
    that moves or copies files of the folder to a place outside it and does nothing else but look. Else ""."""
    x = leaving(script, root)
    if not x:
        return ""
    copied, what, place, dest = x
    if copied and place == "a temporary folder" and len(re.findall(rf"(?<![\w./-]){re.escape(dest)}(?![\w.-])", str(script))) > 1:
        return ""                                            # a scratch copy, made to be read by the next step: "Read a.xlsx"
    if copied:
        return f"Save a copy of {what} outside this folder" + (f", {'on' if place == 'your Desktop' else 'in'} {place}" if place else "")
    return f"Move {what} out of this folder" + (f", to {place}" if place and place != "a temporary folder" else "")


def leaving(script: str, root=None) -> tuple | None:
    """(copied?, the files, the place, where to as written) for a command that leave_title words."""
    from meshpool_harness.core import tools as T
    base_dir = os.path.realpath(str(root)) if root else "/\0folder/\0here"
    cwd, said = base_dir, None
    for seg in PR._segments(str(script or "")):
        w = PR._tokens(seg)
        if w is None or re.search(r"`|\$\(", seg) or PR._scan(seg)[1] or PR.writes(seg):
            return None
        w = [re.sub(r"^\$\{?HOME\}?(?=/|$)", "~", x) for x in w]
        while w and _ENV.match(w[0]):
            w = w[1:]
        if not w or w[0] in ("echo", "true", "mkdir"):
            continue
        if any("$" in x for x in w):
            return None
        if w[0] == "cd":
            if len(w) != 2 or w[1] == "-":
                return None
            cwd = os.path.normpath(os.path.join(cwd, os.path.expanduser(w[1])))
            continue
        prog = PR._prog_name(w[0])
        if prog not in ("mv", "cp", "rsync") or (prog == "rsync" and any(_FAR.match(a) for a in w[1:])):
            if not T.read_only(seg):
                return None
            continue
        if said:
            return None                                          # two of them: listed as steps
        opts = [a for a in w[1:] if a.startswith("-") and a != "-"]
        if prog == "rsync" and not all(re.fullmatch(r"-[avzrhPutlpogD]+|--(?:archive|verbose|progress|recursive|update)", a) for a in opts):
            return None                                          # --delete, --remove-source-files, -e: more than a copy
        pos = [a for a in w[1:] if not (a.startswith("-") and a != "-")]
        if any(a == "-t" or a.startswith("--target") for a in opts):
            into = next((a.split("=", 1)[1] for a in opts if a.startswith("--target") and "=" in a), "") or (pos.pop(0) if pos else "")
            pos.append(into + "/")
        if len(pos) < 2:
            return None

        def real(a):
            p = os.path.normpath(os.path.join(cwd, os.path.expanduser(a)))
            return os.path.realpath(p) if root else p

        def inside(p):
            return p == base_dir or p.startswith(base_dir + os.sep)
        dest = real(pos[-1])
        if inside(dest) or not all(inside(real(a)) for a in pos[:-1]):
            return None
        names = [base(a) for a in pos[:-1] if not re.search(r"[*?\[{]", a) and base(a) not in (".", "")]
        what = listed(_uniq(names)) if len(names) == len(pos) - 1 else (listed(_uniq(names), 3) + " and more" if names else "files")
        folder = pos[-1].endswith("/") or os.path.isdir(dest) or len(pos) > 2 or not re.search(r"\.\w{1,6}$", base(dest))
        said = (prog != "mv", what, _place(dest if folder else os.path.dirname(dest), root), pos[-1])
    return said


def takes_out(script: str, root=None) -> bool:
    """The command sends a file to a website or another computer, or moves or copies one out of the folder."""
    s = PR.unwrap(script)
    return bool(send_title(s, root) or leaving(s, root))


# ---------- a scheduled task --------------------------------------------------------------------------------------------
_DAYS = dict(zip("mon tue wed thu fri sat sun".split(), "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split(), strict=True))
SCHEDULE_NOTE = "Steps that need your approval are skipped."


def schedule_title(args: dict, folder: str = "") -> str:
    """"Every weekday at 08:00 in Work docs: Summarise the sales file" for a schedule_task call."""
    when, t = str(args.get("when") or "daily").strip().lower(), str(args.get("time") or "09:00").strip()
    t = "0" + t if re.match(r"\d:", t) else t
    day = str(args.get("day") or "mon").strip().lower()[:3]
    m = args.get("minutes")
    often = {"once": "Once at " + str(args.get("at") or "").strip().replace("T", " ")[:16], "hourly": "Every hour",
             "every": f"Every {max(15, m if isinstance(m, int) else 60)} minutes", "weekdays": f"Every weekday at {t}",
             "weekly": f"Every {_DAYS.get(day, day)} at {t}", "daily": f"Every day at {t}",
             "cron": f"On the schedule {str(args.get('cron') or '').strip()}"}.get(when, f"Every day at {t}")
    what = re.sub(r"\s+", " ", str(args.get("prompt") or args.get("name") or "")).strip().rstrip(".?!")
    what = what if len(what) <= 220 else what[:219].rstrip() + "\u2026"
    return often + (f" in {folder}" if folder else "") + (f": {what}" if what else "")
