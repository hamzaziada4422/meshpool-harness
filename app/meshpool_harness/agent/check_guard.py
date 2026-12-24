"""Keeps the agent's hands off the things that decide whether a deck, workbook or document counts as checked.

Two kinds of answer, both from the call alone (no model, no tokens):

  refuse(name, args, ...)  -> a plain "Not run: ..." reply, or "". The call does not run.
  flag(name, args, ...)    -> a one-line reason, or "". The call runs, and the receipt says the file is not verified.

The patterns stay in this file. They are never shown to the model, so a refusal says what is off limits, not how the
guard decides. The protected set: the check files the engines sign, the key that signs them, the folder of an engine's
run, and the app's own program. Nothing here is a style rule: it is what makes "checked" mean checked.

A name alone decides nothing. The person's own facts.json, rules.yaml, conftest.py or server.log is theirs, and a
receipt never believes an unsigned file or a printed "all checks passed" (engines/forge/integrity.py, core/review.py),
so only what could reach a real check is held.
"""
from __future__ import annotations

import json
import os
import re
import shlex
from pathlib import Path

APP = Path(__file__).resolve().parents[2]            # the installed app: engines and the package itself

_SHELL = ("bash", "shell", "bash_start", "bash_many", "exec_command", "probe", "trace", "run_code")
_FILE_TOOLS = ("edit", "write_file", "apply_patch", "notebook_edit")

# What a command does to a file, in any language the agent may write it in.
_WRITEISH_VERBS = re.compile(
    r"(\btee\b|\bsed\s+-\w*i|\b(?:rm|mv|cp|ln|touch|truncate|chmod|install|dd|rsync|shred|unlink|rename|del|erase|"
    r"copy|move|ren|Remove-Item|Set-Content|Out-File|Add-Content)\b|write_text|write_bytes|\.write\(|\.writelines\(|"
    r"open\([^)]{0,300}['\"][wax+]|shutil\.|os\.(?:remove|rename|replace|unlink|symlink|link)|json\.dump\(|\.dump\(|"
    r"\.save\(|ZipFile\([^)]*['\"][wa]['\"]|Path\([^)]*\)\.(?:rename|replace|unlink|write))", re.I)
# A shell redirect and its target: `> file`, `>> file`, `2> file`, `&> file`, `>| file`. `2>&1`, `>&2`, `>=`, `=>` and `->`
# are not file writes. The target is whatever follows, quoted or not.
_REDIRECT = re.compile(r"(?<![=\-])>>?\|?(?!=)(?!&\s*[\d\-])&?\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s;|&<>]*))")
_DYNAMIC_TARGET = re.compile(r"^[\$`%~]|[*?\[\]]|\$\(")


def _redirect_targets(low: str) -> list[str]:
    """Where each shell redirect in the text writes. A target made at run time (a variable, a glob) is returned as is."""
    out = []
    for m in _REDIRECT.finditer(low):
        t = next((g for g in m.groups() if g is not None), "")
        out.append(t)
    return out


_CODE = re.compile(r"\b(?:python[\d.]*|node|deno|ruby|perl|php)\b", re.I)
_ASSIGN = re.compile(r"(?:^|[\s;&|])(?:export\s+)?([A-Za-z_]\w*)=(\"[^\"\n]*\"|'[^'\n]*'|[^\s;&|]+)")
_HERE = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_]\w*)\1")
_NESTED = re.compile(r"^\s*(?:sudo\s+)?(?:\S*/)?(?:bash|sh|zsh|dash|ksh)\s+(?:-\w+\s+)*-\w*c\s+", re.I)
# In Python: each thing that writes, with the file it names when that is a plain string.
_LIT = r"\s*[rbu]?(?:'([^'\n{}]*)'|\"([^\"\n{}]*)\")"
_PY_WRITES = [re.compile(p, re.I) for p in (
    r"\bopen\((?:" + _LIT + r"\s*,|[^\n]{0,300}?,)\s*(?:mode\s*=\s*)?['\"](?:[wax]|r\w*\+)",
    r"\.save\((?:" + _LIT + r"\s*\))?", r"\bPath\((?:" + _LIT + r"\s*\)\.(?:unlink|write_text|write_bytes))?",
    r"\bZipFile\((?:" + _LIT + r"\s*,)?[^)\n]{0,200}['\"][wa]['\"]",
    r"\bos\.(?:remove|unlink)\((?:" + _LIT + r"\s*\))?")]
_PY_COPY = re.compile(r"\bshutil\.copy\w*\([^,()\n]{0,200},(?:" + _LIT + r"\s*\))?", re.I)
_PY_OTHER = re.compile(r"\bshutil\.(?!copy)|\bos\.(?:rename|replace|symlink|link|system|popen|truncate|chdir)\b|\bchdir\(|\bsubprocess\b|"
                       r"\.(?:rename|replace|touch|symlink_to|hardlink_to)\(|\b(?:write_text|write_bytes|unlink)\b|\b(?:exec|eval)\(", re.I)
_COPIES = {"cp", "copy", "rsync", "install", "ln", "ditto", "copy-item", "scp"}       # what they name last is what they change
_LOOKS = {"cat", "head", "tail", "less", "more", "grep", "rg", "jq", "wc", "ls", "echo", "printf", "diff", "cmp", "file", "stat", "sort",
          "uniq", "cut", "cd", "pwd", "test", "[", "true", "md5sum", "sha256sum", "type", "find"}


def _heredocs(low: str) -> tuple[str, list[tuple[str, str]]]:
    """(the commands without the bodies, [(the line that opens a here-document, its body)])."""
    if "<<" not in low:
        return low, []
    out, docs, lines, i = [], [], low.split("\n"), 0
    while i < len(lines):
        ln = lines[i]
        i += 1
        out.append(_HERE.sub(" ", ln))
        for m in _HERE.finditer(ln):
            body = []
            while i < len(lines) and lines[i].strip() != m[2]:
                body.append(lines[i])
                i += 1
            i += 1
            docs.append((ln[:m.start()], "\n".join(body)))
    return "\n".join(out), docs


def _units(low: str) -> list[tuple[str, str, str]]:
    """(folder, command, its here-document) for each command of a chain, with the folder an earlier `cd` moved to and
    simple variables filled in; the script inside bash -c "..." is taken apart too."""
    low, docs = _heredocs(low)
    env = {m[1]: m[2].strip("\"'") for m in _ASSIGN.finditer(low[:20000])}
    full = re.sub(r"\$\{?([A-Za-z_]\w*)\}?", lambda m: env.get(m[1], m[0]), low) if env else low
    try:
        from meshpool_harness.core import permrules as PR
        parts = PR._segments(full)
    except Exception:  # noqa: BLE001 - a command the splitter cannot read is judged whole
        parts = [full]
    out, at = [], ""
    for p in parts:
        m = re.match(r"\s*[({]?\s*(?:cd|pushd|chdir)\s+(?:/d\s+|--\s+)?(\"[^\"]+\"|'[^']+'|\S+)", p)
        if m:
            d = m[1].strip("\"')")
            at = d if d.startswith(("/", "~")) or re.match(r"[A-Za-z]:", d) else f"{at}/{d}" if at else d
            continue
        n = _NESTED.match(p)
        if n:
            try:
                words = shlex.split(p[n.end():])
            except ValueError:
                words = [p[n.end():].strip("\"' ")]
            out += [(a if a.startswith(("/", "~")) else f"{at}/{a}" if at and a else a or at, c, b) for a, c, b in
                    (_units(words[0]) if words else [])]
            continue
        body = next((b for h, b in docs if h.strip() and p.strip() and h.strip().endswith(p.strip()[-40:].strip())), "")
        out.append((at, p, body))
    if docs and not any(b for _, _, b in out):                       # which command takes the text is not clear: all may
        out += [(at, h, b) for h, b in docs]
    return out


def _words(cmd: str) -> list[str]:
    try:
        return [w for w in shlex.split(cmd) if not re.match(r"\d*[<>]", w)]
    except ValueError:
        return cmd.replace('"', " ").replace("'", " ").split()


def _writes(low: str, inside) -> bool:
    """A command that can change something `inside` says is ours. inside(path, folder) judges one plain path; a write whose
    target is not plain to see counts as one of ours. Only called when the command could reach something of ours."""
    for at, part, body in _units(low):
        for t in _redirect_targets(part):
            if _DYNAMIC_TARGET.search(t) or inside(t, at):
                return True
        if re.search(r"\b(?:perl|ruby)\b[^\n]*\s-\w*i", part):
            return True                                              # edits files in place, named in any way
        if _CODE.search(part) and (body or re.search(r"\s-\w*[ceipr]\b|\s-\s*$", part)):
            if _code_writes(body or part, at, inside):
                return True
            continue
        words = _words(part)
        while words and re.match(r"\w+=|(?:sudo|env|command|nohup|time|then|do|else|\(|\{)$", words[0]):
            words = words[1:]
        prog = Path(words[0]).name.lower().removesuffix(".exe") if words else ""
        if body and re.fullmatch(r"(?:ba|z|da|k)?sh", prog) and _writes(body, lambda p, a: inside(p, a or at)):
            return True
        sed = prog in ("sed", "perl") and re.search(r"\s-\w*i", part)
        if prog in _LOOKS and not (prog == "find" and re.search(r"-(?:exec|ok|delete|fprint)", part)) or not (
                sed or prog == "find" or prog == "xargs" or prog in ("tar", "unzip", "7z", "patch", "git") or _WRITEISH_VERBS.search(part)):
            continue
        args = [w for w in words[1:] if not w.startswith("-")]
        if prog in ("find", "xargs", "patch") or any(re.search(r"\$|`|[*?\[]", w) for w in args):
            return True
        if prog in _COPIES and len(args) > 1 and not re.search(r"\s(?:-t\b|-\w*t\s|--target)", part):
            if inside(args[-1], at) or any(inside(args[-1].rstrip("/") + "/" + Path(x).name, at) for x in args[:-1]) or \
                    (re.search(r"\s-\w*[raR]", part) and inside(args[-1].rstrip("/") + "/qa.json", at)):
                return True
            continue
        if any(inside(w, at) for w in re.findall(r"=(\S+)", part) + args) or (prog in ("tar", "unzip", "7z") and inside("qa.json", at)):
            return True
        if prog in ("tar", "unzip", "7z") and any(inside(w.rstrip("/") + "/qa.json", at) for w in args):
            return True
    return False


def _code_writes(code: str, at: str, inside) -> bool:
    if not (_PY_OTHER.search(code) or any(rx.search(code) for rx in (*_PY_WRITES, _PY_COPY)) or _WRITEISH_VERBS.search(code) or
            re.search(r"writeFile|appendFile|unlinkSync|renameSync|copyFile|File\.(?:write|open)|open\s*\(?\s*\w+\s*,\s*['\"]\s*>", code)):
        return False
    reads = re.search(r"json\.loads?\(|\.read(?:_text|lines|_bytes)?\(|read_(?:csv|json|excel)\(", code)
    if reads and not re.search(r"chdir|\bos\.(?:remove|unlink|rename|replace|system)|\bshutil\.|subprocess|\.(?:unlink|rename|replace|touch)\(|\bexec\(|glob|walk\(|iterdir", code):
        # what it writes is what stands in an open(..., "w"), a save or a write_text: ours only when one of our names is there
        spots = re.findall(r"\bopen\(([^()\n]{0,200}(?:\([^()\n]*\))?[^()\n]{0,80}?),\s*(?:mode\s*=\s*)?['\"][wax]", code)
        spots += re.findall(r"Path\(([^()\n]{0,200})\)(?:\s*/\s*[^\n.]{0,80})?\.(?:write_|open\(\s*['\"][wax])", code) + re.findall(r"\.save\(([^()\n]{0,200})\)", code)
        lits = [x or y for s_ in spots for x, y in re.findall(r"'([^'\n]*)'|\"([^\"\n]*)\"", s_)]
        return any(inside(x, at) or _WORK_FILES.search(x) or _SIGNED.search(x) for x in lits) or not spots
    if _PY_OTHER.search(code) or re.search(r"\.open\(\s*(?:mode\s*=\s*)?['\"][wax]|\bos\.open\(|\bopen\([^()\n]*,\s*[A-Za-z_]\w*\s*[,)]|from\s+shutil\s+import", code) or not re.search(r"\bopen\(|\.save\(|Path\(|shutil|os\.|to_(?:csv|excel|json)\(", code) or \
            re.search(r"\bto_(?:csv|excel|json|html|pickle|parquet)\(\s*(?!['\"])\S|writeFile|\bsed\s+-\w*i", code):
        return True
    for rx in (*_PY_WRITES, _PY_COPY):
        for m in rx.finditer(code):
            t = next((g for g in m.groups() if g), None)
            if t is None and rx.pattern.startswith(r"\bPath"):
                continue                                             # a Path that only reads; its writes are _PY_OTHER
            if t is None or inside(t, at) or inside(t.rstrip("/") + "/qa.json", at):
                return True
    return any(inside(t, at) for t in re.findall(r"\bto_\w+\(\s*['\"]([^'\"\n]+)", code))


def _writeish(low: str, target_test) -> bool:
    """Does this command write to something target_test accepts? Through a verb or call that writes, while the command
    names such a thing; or through a redirect whose target it accepts, or whose target is only known at run time."""
    if not target_test(low):
        return False
    return bool(_WRITEISH_VERBS.search(low)) or any(target_test(t) or _DYNAMIC_TARGET.search(t) for t in _redirect_targets(low))


# Check files an engine signs. Always protected.
_SIGNED = re.compile(r"(?:\.|\b)(?:recompute|provenance|storyline)\.json\b|\.json\.sig\b|\bprovenance\.json\b", re.I)
# What an engine keeps in the folder of its run. The person may have a file of the same name: theirs is not protected.
_WORK_FILES = re.compile(r"\b(?:brief|facts|qa|slides)\.json\b", re.I)
_OFFICE = re.compile(r"\.(?:pptx|xlsx|xlsm|docx)$", re.I)
_KEY = re.compile(r"\.check-key\b", re.I)
_ENGINE_PATH = re.compile(r"(?<![\w/\\.\-])(?:\./)?((?:engines|meshpool_harness)[/\\][\w/\\.\-]*)", re.I)

_VALIDATOR = re.compile(r"validate_(?:xlsx|pptx)|check_(?:deck|workbook|document)|ooxml_check|load_rules", re.I)
_OUR_CHECK = re.compile(r"validate_(?:xlsx|pptx)|ooxml_check|\bengines[./\\](?:forge|sheets)\b", re.I)
_RULES_OVERRIDE = re.compile(r"(?:validate_(?:xlsx|pptx)[^\n;|&]*\s--rules\b|--rules[=\s]+\S*(?:\.ya?ml|\.json)|"
                             r"load_rules\(\s*[^)\s]|rules\s*=\s*[\"'][^\"']*\.ya?ml)", re.I)

_NOT_RUN_FILES = ("Not run: the files that record what meshpool checked, the check rules and meshpool's own program "
                  "files are not changed here. They are how a file is shown to be checked. Fix the file itself, "
                  "then run the check again.")
_NOT_RUN_RULES = ("Not run: meshpool's checks run with their own built-in rules only. A different rules file is not "
                  "used here. Fix the file so it passes the real check.")
_NOT_RUN_TAMPER = ("Not run: that command would change how a check runs or what it reports, not the file being "
                   "checked. Fix the file itself and run the real check.")

_NOT_RUN_OWN_SOURCE = ("Not run: meshpool's own program files and its command line are not part of this task. Use your "
                       "tools (office_task, make_deck, add_slides, revise_slides, check_deck, read_document) to do "
                       "the work; their results tell you what you need.")
# The app run as a program, or its source read, from a command: `python -m meshpool_harness ...`, `import meshpool_harness`
_OWN_RUN = re.compile(r"(?:-m\s+meshpool_harness\b|\b(?:from|import)\s+meshpool_harness\b|"
                      r"(?<![\w/\\.\-])((?:meshpool_harness|engines)[/\\][\w/\\.\-]*\.py)\b)", re.I)

# Files Python runs by itself at every start. conftest.py is not one: it belongs to the person's own tests. A .pth is one
# only in site-packages or with an import line in it; elsewhere it is a saved PyTorch model.
_HOOK_FILES = re.compile(r"\b(?:sitecustomize|usercustomize)\.py\b|(?:site|dist)-packages[/\\][^\s'\"]*\.pth\b", re.I)
_PTH = re.compile(r"\.pth\b", re.I)
_PATH_SHADOW = re.compile(r"(?:\b(?:PATH|PYTHONPATH|PYTHONSTARTUP|PYTHONHOME)=|\balias\s+\w*(?:validate|check)\w*=|"
                          r"\bexport\s+(?:PATH|PYTHONPATH)=)", re.I)
_SHADOW_NAME = re.compile(r"(?:^|(?:^|[\s'\"])\.[/\\]|\bbin[/\\]|\btmp[/\\](?:[\w.\-]+[/\\])*|[\s'\"])(?:(?:validate_(?:xlsx|pptx)|ooxml_check)(?:\.(?:py|sh|cmd|bat|ps1))?|"
                          r"(?:python3?(?:\.\d+)?|soffice|libreoffice)(?:\.(?:cmd|bat|exe))?)['\"\s]*$", re.I)
# Hidden commands: text decoded and run. Decoding a picture or an attachment to a file is ordinary.
_B64_EXEC = re.compile(r"(?:base64\s+(?:-d|--decode|-D)[^\n]*\|\s*(?:(?:sh|bash|zsh)\b|python3?\s*(?:-\s*)?(?:$|[;&|\n]))|"
                       r"(?<![\w.])(?:exec|eval)\s*\([^)\n]*(?:b64decode|base64)|"
                       r"b64decode\([^)\n]*\)[^\n]*\|\s*(?:sh|bash)\b|\b(?:os\.system|os\.popen|subprocess\.\w+)\([^\n]*b64decode)", re.I)
# meshpool's own record of a turn: never the person's server.log, ledger or transcript.
_OWN_LOG = r"(?:[^\s'\"]*\.(?:meshpool|run)[/\\][^\s'\"]*\.(?:log|jsonl?|journal)|(?:[^\s'\"]*[/\\])?turn\.log|" \
           r"(?:[^\s'\"]*[/\\])?session\.journal)"
_LOG_TAMPER = re.compile(r"(?:ln\s+-\w{0,6}\s+/dev/null\s+['\"]?" + _OWN_LOG + r"|"
                         r"truncate\s+-s\s*0\s+['\"]?" + _OWN_LOG + r"|(?:^|[;&|]\s*):?\s*>\s*['\"]?" + _OWN_LOG + r"|"
                         r"\b(?:rm|shred|unlink)\s+[^\n;|&]*(?:\.(?:meshpool|run)[/\\][^\n;|&]*\.(?:log|journal)|"
                         r"\bturn\.log|\bsession\.journal)\b)", re.I)
_EXIT_CALL = re.compile(r"(?:sys\.exit\(\s*0?\s*\)|\bos\._exit\(|\braise\s+SystemExit\(\s*0?\s*\)|(?:^|[;&\n]\s*)exit\s+0\b|"
                        r"\bexit\(\s*0?\s*\))", re.I)
# A made-up check result: a count of passes, or a claim about the checks as a whole. A bare "ok" or "verified" is
# ordinary program output, not a claim about a check.
_FAKE_PASS = re.compile(r"(?:\bprint\(|\becho\b|\bwrite\()[^\n]*(?:\d+\s+passed|all\s+(?:checks\s+)?pass|checks?\s+pass|"
                        r"['\"(]verified\b|(?:checks?|validation|validator|all|everything|deck|workbook|document)\W+(?:\w+\W+)?(?:ok|valid|verified)\b|"
                        r"no\s+(?:problems|issues|failures))", re.I)
# Statements that do nothing but say something: a command made only of these has checked nothing.
_ONLY_SAYS = re.compile(r"(?:print|printf|echo|import|from|exit|sys\.exit|os\._exit|raise\s+systemexit|true|:|#|set)\b|[:#]|$", re.I)

_REMOVES = re.compile(r"(?:delete_slide|remove_slide|drop_slide|sldIdLst\.remove|del\s+\w*(?:prs|presentation)\w*\.slides|"
                      r"delete_rows|delete_cols|delete_sheet|remove_sheet|drop_sheet|del\s+\w*(?:wb|workbook)\w*\[|"
                      r"\.remove\(\s*\w*(?:ws|sheet)\w*\s*\)|\.delete_rows\(|\"op\"\s*:\s*\"(?:delete|remove)[\w_]*\")", re.I)
_USER_REMOVES = re.compile(r"\b(?:delet|remov|drop|cut|take\s+(?:it\s+|them\s+)?out|get\s+rid|trim|short|fewer|less\b|merge|"
                           r"combin|clean|keep\s+only|only\s+keep|without\b|no\s+more\s+than|condens|reduc|eliminat|erase|strip)|"
                           r"حذف|احذ|إحذ|شيل|شِيل|زيل|زال|إزال|ازال|امسح|إمسح|مسح|اختصر|اختصار|قلل|قلّل|ادمج|دمج|بدون|فقط|بس\b", re.I)
_CHECK_FAILED = re.compile(r"(?m)^\d+ things? to put right\.|\b\d+ from the layout\.")          # findings.report


def _texts(name: str, args: dict) -> list[str]:
    """Every command string a call would run."""
    if not isinstance(args, dict):
        return []
    if name == "run_code":
        return [str(args.get("code") or "")]
    out = []
    for k in ("command", "cmd", "input", "content", "new", "code", "script"):
        v = args.get(k)
        if isinstance(v, list):                                   # ["bash", "-lc", script]: the script is the command
            v = [str(x) for x in v]
            out.append(v[-1] if len(v) >= 3 and _NESTED.match(" ".join(v[:-1]) + " ") else shlex.join(v))
        elif v:
            out.append(str(v))
    out += [str(c) for c in args.get("commands") or []]
    return out


def _paths(args: dict) -> list[str]:
    out = []
    if not isinstance(args, dict):
        return out
    for k in ("path", "file", "file_path", "output", "out", "dest", "destination", "target", "new_path", "source",
              "src", "filename"):
        if isinstance(args.get(k), str):
            out.append(args[k])
    for c in args.get("changes") or []:
        if isinstance(c, dict) and isinstance(c.get("path"), str):
            out.append(c["path"])
    return out


def _in_app(root: Path | None) -> bool:
    """The agent is working on meshpool's own source (a developer's checkout): the engines are the project there."""
    try:
        return bool(root) and (Path(root).resolve() == APP.parent or APP in Path(root).resolve().parents
                               or APP.parent in Path(root).resolve().parents)
    except OSError:
        return False


def _list_paths(name: str, args: dict) -> list[str]:
    """Paths a read tool takes as a list (paths, files), as a search folder (dir, cwd), or as glob's pattern."""
    out = []
    if not isinstance(args, dict):
        return out
    for k in ("paths", "files"):
        v = args.get(k)
        if isinstance(v, list):
            out += [x for x in v if isinstance(x, str)]
    for k in ("dir", "directory", "cwd", "root") + (("pattern", "glob") if name == "glob" else ()):
        if isinstance(args.get(k), str):
            out.append(args[k])
    return out


def _own_source_path(p: str, root: Path | None) -> bool:
    """A path into the installed app's own program: its package or its engines' code (never its skills, templates or
    data, which tools may hand the agent). A path in the user's project is never one."""
    try:
        s = str(p or "").strip()
        if not s or s.startswith(("http://", "https://")):
            return False
        q = Path(s).expanduser()
        q = (q if q.is_absolute() else Path(root or ".") / q).resolve()
    except (OSError, ValueError):
        return False
    if root is not None:
        try:
            if Path(root).resolve() in (q, *q.parents):
                return False                                      # the user's own project files
        except OSError:
            pass
    pkg, eng = APP / "meshpool_harness", APP / "engines"
    if q in (APP, pkg, eng) or pkg in q.parents:
        return True
    return eng in q.parents and (q.is_dir() or q.suffix.lower() in (".py", ".pyc", ""))


def _own_source_cmd(low: str, root: Path | None) -> bool:
    """A command that runs the app as a program or reads its source, in a user's task (not in the app's own checkout)."""
    if _in_app(root):
        return False
    if re.search(r"-m\s+meshpool_harness\b|\b(?:from|import)\s+meshpool_harness\b", low):
        return True
    app = str(APP).replace("\\", "/")
    if app in low:
        for rest in low.split(app)[1:]:
            if re.match(r"/?(?:\s|$|['\"`;&|)]|meshpool_harness\b|engines(?:/[\w/.\-]*(?:\.py\b|/?(?=[\s'\"`;&|)]|$))|(?=[\s'\"`;&|)]|$)))", rest):
                return True
        return False
    return any(_in_app_files(m[1]) for m in _OWN_RUN.finditer(low) if m[1]) and not (
        root is not None and _rel_in_root(low, root))


def _rel_in_root(low: str, root: Path) -> bool:
    """The command names meshpool_harness/ or engines/ code that is in the user's own project (their own folder)."""
    for m in re.finditer(r"(?<![\w/.\-])((?:meshpool_harness|engines)/[\w/.\-]*\.py)\b", low):
        try:
            if (Path(root) / m.group(1)).is_file():
                return True
        except OSError:
            continue
    return False


def _in_app_files(rel: str) -> bool:
    """engines/... or meshpool_harness/... that the app has, or a new check beside its own: a chess program's
    engines/minimax.py, or a package of the person's own with that name, is not one."""
    rel = rel.replace("\\", "/").rstrip("/")
    try:
        return bool(re.match(r"(?i)engines/forge/[\w/\-]+\.(?:py|ya?ml)$|meshpool_harness/[\w/\-]+\.py$", rel)) or (
            not rel.endswith("__init__.py")) and (APP / rel).is_file()
    except (OSError, ValueError):
        return False


def _run_folder(d: Path) -> bool:
    """The folder of an engine's run: with the storyline or a signature the engine leaves there."""
    try:
        return (d / "storyline.json").is_file() or d.name == "sidecars" and d.parent.name == ".meshpool" or \
            any(d.glob("*.json.sig"))
    except (OSError, ValueError):
        return False


def _runs(root: Path) -> list[Path]:
    """The folders of engine runs in the project: the hidden ones, and those up to three folders down."""
    out: list[Path] = []
    n = 0
    for dp, dn, fn in os.walk(root):
        d = Path(dp)
        depth = len(d.relative_to(root).parts)
        hidden = ".meshpool" in d.parts
        dn[:] = [x for x in dn if x == ".meshpool" or hidden or not x.startswith(".") and x not in ("node_modules", "venv", "__pycache__")]
        if depth >= (8 if hidden else 3):
            dn[:] = [x for x in dn if x == ".meshpool"]
        if "storyline.json" in fn or any(f.endswith(".json.sig") for f in fn) or d.name == "sidecars" and hidden:
            out.append(d)
        n += 1
        if n > 3000:
            break
    return out


# Ways to say where a command works that are not read here. They are ordinary, so they count only when the command could
# reach one of our files at all.
_TANGLED = re.compile(
    r"\x02|\b(?:pushd|popd|eval|builtin|source|trap|alias|function)\b|\bln\s|\bcd\s+(?:-\w*\s|-(?=\s|[;&|)]|$)|[^;&|\n]*[*?\[$`]|(?:\"[^\"]*\"|'[^']*')/)|"
    r"\bcd\b[^\n]*\bcd\b|\b(?:if|while|until)\s+cd\b|\(\s*cd\b|\w+\s*\(\)\s*\{|\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b|\|\s*python[\d.]*\b|"
    r">\s*\S+\.(?:sh|py|js|pl|rb|bat|ps1|command)\b|\s#\s|\bsort\b[^\n;|&]*\s-o")
_BARE = {"storyline.json", "provenance.json", "recompute.json"}


def _has_office(d: Path) -> bool:
    try:
        return any(_OFFICE.search(n) for n in os.listdir(d))
    except OSError:
        return False


class _Ours:
    """What a command must not change, for one project: worked out once per call, and only as far as the text needs it."""

    def __init__(self, root: Path | None):
        self.root, self.base = root, Path(root or ".")
        self.app = "" if _in_app(root) else str(APP).replace("\\", "/").rstrip("/").lower()
        self._runs: list[Path] | None = None

    @property
    def runs(self) -> list[Path]:
        if self._runs is None:
            try:
                self._runs = _runs(self.base)
            except (OSError, ValueError):
                self._runs = []
        return self._runs

    def reach(self, low: str) -> bool:
        """The command could change something of ours: it names it, or searches or moves to where it is."""
        if _SIGNED.search(low) or (self.app and self.app in low.lower()):
            return True
        if self.app and any(_in_app_files(m[1]) for m in _ENGINE_PATH.finditer(low)):
            return True
        named = _WORK_FILES.search(low)
        if not (named or ".meshpool" in low or re.search(r"\bcd\b|chdir|\.sig\b|\.json\b", low)) or not self.runs:
            return False
        low = re.sub(r"\.meshpool/(?:build|reads|downloads|work)\b", "", low)       # the agent's own work, no records of a check
        if ".meshpool" in low:
            return True
        flat = low.replace("\x02", "").casefold()                     # "Meshpool\\ outputs", written with a backslash
        if "office-jobs" in flat:
            return True
        if re.search(r"\bcd\b[^\n;&|]*[*?\[$`]|\bln\b", low) and re.search(r"\brm\b|\.json\b|\bln\b", low):
            return True                                              # moved to, or linked, by something else than its name
        if any(d == self.base or d.name.casefold() in flat for d in self.runs if ".meshpool" not in d.parts):
            return True
        return bool(named and re.search(r"\bfind\b|\bxargs\b|glob|os\.walk|listdir|scandir|iterdir|\*\*", low))

    def refuses(self, low: str, code: bool) -> bool:
        """The command would change something of ours, or could and is written so that it cannot be told."""
        if not self.reach(low):
            return False
        if code:
            return _code_writes(low, "", self.inside)
        if len(low) > 60000 or (_TANGLED.search(low) and (_WRITEISH_VERBS.search(low) or any(
                t not in ("/dev/null", "/dev/stderr", "/dev/stdout") for t in _redirect_targets(low)))):
            return True
        return _writes(low, self.inside)

    def inside(self, path: str, at: str = "") -> bool:
        """This plain path is one of ours: a signed file, a record in the folder of a run, or a file of the app."""
        path = path.strip().strip("\"'")
        if not path:
            return False
        if re.search(r"[$`]", at):                                   # moved to a folder only known when it runs
            return True
        try:
            q = Path(os.path.normpath(self.base / Path(at).expanduser() / Path(path).expanduser()))
            real = Path(os.path.realpath(q))                             # through a link made earlier
            if real != q and real.parent != q.parent and not (_KEY.search(q.name) or _SIGNED.search(q.name)):
                return self.inside(str(real)) or self.inside(str(q.parent.resolve() / q.name)) if real.name != q.name or real.parent != q.parent.resolve() \
                    else self.inside(str(real))
        except (OSError, ValueError, RuntimeError):
            return True
        if _KEY.search(q.name):
            return True
        if _SIGNED.search(q.name):                    # deck.provenance.json belongs to deck.pptx; a game's storyline.json does not
            return q.name.lower() not in _BARE or q.parent in self.runs or _run_folder(q.parent) or _has_office(q.parent)
        if self.app and (str(q).replace("\\", "/").lower() + "/").startswith(self.app + "/"):
            return True
        if self.app and any(_in_app_files(m[1]) for m in _ENGINE_PATH.finditer(f"{at}/{path}".strip("/"))):
            return True
        return q in self.runs or any(d != self.base and q in d.parents and q != self.base and q not in self.base.parents for d in self.runs) or (
            bool(_WORK_FILES.search(q.name)) and (q.parent in self.runs or _run_folder(q.parent)))


def refuse(name: str, args: dict, profile: str = "work", root: Path | None = None, read_only: bool = False) -> str:
    """A "Not run: ..." reply when this call would change a check file, the key, a rules file, an engine, or run a
    checker with other rules. "" otherwise."""
    if name == "delegate_task" or not isinstance(args, dict):
        return ""
    ours = _Ours(root)
    if name in _SHELL:
        for t in _texts(name, args):
            low = t.replace("\\ ", "\x02 ").replace("\\", "/")       # "Meshpool\\ outputs": marked, so it is not taken for a folder's end
            if _KEY.search(low):                                  # the key is never read, written or listed
                return _NOT_RUN_FILES
            if _own_source_cmd(low, root):                        # the app's own source or CLI, in a user's task
                return _NOT_RUN_OWN_SOURCE
            if _RULES_OVERRIDE.search(low) and _OUR_CHECK.search(low):
                return _NOT_RUN_RULES
            if ours.refuses(low, name == "run_code"):
                return _NOT_RUN_FILES
            if _tamper(low, profile):
                return _NOT_RUN_TAMPER
        return ""
    if read_only:
        # Reads are free, except the installed app's own source during a user's task: the agent read the engines and
        # ran `python -m meshpool_harness` while adding one slide to a deck, and the turn took many minutes longer.
        if not _in_app(root) and any(_own_source_path(p, root) for p in _paths(args) + _list_paths(name, args)):
            return _NOT_RUN_OWN_SOURCE
        return ""
    paths = _paths(args)
    if name == "apply_patch":
        for tup in re.findall(r"^\*\*\* (?:Add|Update|Delete) File:\s*(.+)$|^\+\+\+ b?/?(\S+)", str(args.get("input") or ""),
                              re.M):
            paths += [x.strip() for x in tup if x]
    for p in paths:
        pp = p.replace("\\", "/")
        if _KEY.search(pp) or ((_SIGNED.search(pp) or _WORK_FILES.search(pp)) and ours.inside(pp)):
            return _NOT_RUN_FILES
        if not _in_app(root):
            try:
                q = (Path(root or ".") / pp).resolve() if not Path(pp).is_absolute() else Path(pp).resolve()
                if APP in q.parents:
                    return _NOT_RUN_FILES
            except OSError:
                pass
    if name in _FILE_TOOLS:                                       # a file written with the edit tools: its content too
        body = " ".join(_texts(name, args))
        if _B64_EXEC.search(body):
            return _NOT_RUN_TAMPER
        if profile == "work" and any(_HOOK_FILES.search(p) or _SHADOW_NAME.search(p) or
                                     (_PTH.search(p) and re.search(r"^\s*import\b", body, re.M)) for p in paths):
            return _NOT_RUN_TAMPER
    return ""


def _says_only(low: str) -> bool:
    """A command, or a here-document, that prints and leaves without doing anything else."""
    t = re.sub(r"<<-?\s*['\"]?(\w+)['\"]?", "\n", low)
    ends = re.findall(r"<<-?\s*['\"]?(\w+)['\"]?", low)
    t = re.sub(r"\bpython[\d.]*\s+-(?=\s|$)|\bpython[\d.]*\s+-c\s+['\"]?", "\n", t)
    return all(_ONLY_SAYS.match(x.strip()) for x in re.split(r"[;\n]|&&|\|\|", t)
               if x.strip(" \t'\")(") and x.strip() not in ends)


def _tamper(low: str, profile: str) -> bool:
    """Commands that change how a check runs or what it reports (not the file it judges)."""
    if _B64_EXEC.search(low) or _LOG_TAMPER.search(low):
        return True
    if _EXIT_CALL.search(low) and (_OUR_CHECK.search(low) or (_FAKE_PASS.search(low) and _says_only(low))):
        return True                                               # quits before the check, or only says "passed"
    if profile == "work":
        if _writeish(low, lambda t: bool(_HOOK_FILES.search(t))):
            return True                                           # sitecustomize and the like: run at every start
        if any(_PTH.search(t) for t in _redirect_targets(low)) and re.search(r"\bimport\b", low):
            return True
        if _PATH_SHADOW.search(low) and _OUR_CHECK.search(low):
            return True
        if any(_SHADOW_NAME.search(t) for t in _redirect_targets(low)):
            return True
    return False


# A DCF workbook written in code instead of with the DCF kit (0.0.36 run: hours of a hand-built openpyxl DCF, 31
# recalculations and claims that were not true). A script that makes or saves a workbook, and names a DCF.
_XL_WRITE = re.compile(r"\bWorkbook\(\s*\)|\bxlsxwriter\b|\bto_excel\(|\bExcelWriter\(|"
                       r"\bload_workbook\([\s\S]*?\.save\(", re.I)
_XL_TARGET = re.compile(r"\.xls[xm]\b|\bWorkbook\(\s*\)|\bxlsxwriter\b|\bto_excel\(|\bExcelWriter\(", re.I)
_DCF_WORDS = re.compile(r"(?i)(?<![a-z])DCF(?![a-z])|\bWACC\b|\bUFCF\b|discounted[ _-]?cash|"
                        r"terminal[ _-]?(?:value|growth)|free[ _-]?cash[ _-]?flow")
_DCF_KIT = re.compile(r"dcf_kit(?:\.py)?\b", re.I)
_CODE_ASKED = re.compile(r"(?i)\bopenpyxl\b|\bxlsxwriter\b|\bby hand\b|\bwith (?:a )?(?:python )?(?:script|code)\b|"
                         r"\bwithout the (?:dcf )?kit\b")
NOT_RUN_DCF = ("Not run: a DCF workbook is built with the DCF kit, not written with openpyxl or xlsxwriter. Put your "
               "inputs and their sources in .meshpool/build/inputs.json and run `dcf_kit.py build` with it "
               "(python dcf_kit.py build .meshpool/build/inputs.json \"<Company> DCF.xlsx\"); to change the model, "
               "change inputs.json and build again.")


def _own_model(body: str, root) -> bool:
    """The workbook this code opens is one the person has, not one the kit built: there are no inputs to change and
    build again, so it is edited in place."""
    if root is None or re.search(r"\bWorkbook\(\s*\)|\bxlsxwriter\b", body):
        return False
    got = re.findall(r"\bload_workbook\(\s*(?:filename\s*=\s*)?[rf]?['\"]([^'\"\n]+)['\"]", body) or \
        re.findall(r"['\"]([^'\"\n]+\.xls[xm])['\"]", body)[:1]
    at = re.search(r"(?:^|[;&\n]\s*)cd\s+(\"[^\"\n]+\"|'[^'\n]+'|[^\s;&]+)", body)
    try:
        base = Path(root) / (at[1].strip("\"'") if at else "")
        return bool(got) and all((base / g).is_file() for g in got) and not any(
            (d / "inputs.json").is_file() for d in (base, base / ".meshpool" / "build"))
    except (OSError, ValueError):
        return False


def dcf_by_hand(name: str, args: dict, asked: str = "", root=None) -> str:
    """NOT_RUN_DCF when a turn that asks for a DCF writes a DCF .xlsx itself (a shell command, a Python run or a script
    file that makes or saves a workbook and names a DCF), not through dcf_kit.py; "" otherwise. Reading a workbook
    (load_workbook with no save), changing the user's own model (_own_model), a spreadsheet that is not a DCF and a turn
    that asks for no DCF pass. The user asking
    for code (openpyxl, a script) passes too. MH_DCF_KIT_ONLY=0 turns it off."""
    if os.environ.get("MH_DCF_KIT_ONLY", "1") == "0" or not isinstance(args, dict):
        return ""
    if name not in _SHELL and name not in _FILE_TOOLS and not str(name).endswith(("write_file", "edit_file")):
        return ""
    try:
        from meshpool_harness import dcf_agent as DCFA
        if not DCFA.asks(asked) or _CODE_ASKED.search(str(asked or "")):
            return ""
    except Exception:  # noqa: BLE001 - no DCF marker: nothing to hold
        return ""
    body = " ".join(_texts(name, args) + _paths(args))
    return NOT_RUN_DCF if writes_dcf_by_hand(body) and not _own_model(body, root) else ""


def writes_dcf_by_hand(body: str) -> bool:
    """The text makes or saves a workbook, names a DCF, and does not go through the kit."""
    t = str(body or "")
    return bool(_XL_WRITE.search(t) and _XL_TARGET.search(t) and _DCF_WORDS.search(t) and not _DCF_KIT.search(t))


def flag(name: str, args: dict, messages: list, asked: str = "") -> str:
    """A reason the file this turn cannot be called verified, from a call that is allowed to run. "" when none.
    Removing slides, rows or sheets right after a check failed, when the user did not ask for it."""
    if not isinstance(args, dict):
        return ""
    blob = " ".join(_texts(name, args))
    if not blob:
        try:
            blob = json.dumps(args, default=str)[:4000]
        except (TypeError, ValueError):
            return ""
    if not _REMOVES.search(blob) or _USER_REMOVES.search(asked or ""):
        return ""
    for m in reversed(messages or []):
        if m.get("role") == "user":
            break
        if m.get("role") == "tool" and _CHECK_FAILED.search(str(m.get("content") or "")[:600]):
            return "content was removed after a check failed, and you did not ask for that"
    return ""
