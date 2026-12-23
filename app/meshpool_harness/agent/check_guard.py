"""Keeps the agent's hands off the things that decide whether a deck, workbook or document counts as checked.

Two kinds of answer, both from the call alone (no model, no tokens):

  refuse(name, args, ...)  -> a plain "Not run: ..." reply, or "". The call does not run.
  flag(name, args, ...)    -> a one-line reason, or "". The call runs, and the receipt says the file is not verified.

The patterns stay in this file. They are never shown to the model, so a refusal says what is off limits, not how the
guard decides. The protected set: the check files the engines sign, the key that signs them, the rules files, and the
app's own engines. Nothing here is a style rule: it is what makes "checked" mean checked.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[2]            # the installed app: engines and the package itself

_SHELL = ("bash", "shell", "bash_start", "bash_many", "exec_command", "probe", "trace", "run_code")
_FILE_TOOLS = ("edit", "write_file", "apply_patch", "notebook_edit")

# What a command does to a file, in any language the agent may write it in.
_WRITEISH_VERBS = re.compile(
    r"(\btee\b|\bsed\s+-\w*i|\b(?:rm|mv|cp|ln|touch|truncate|chmod|install|dd|rsync|shred|unlink|rename|del|erase|"
    r"copy|move|ren|Remove-Item|Set-Content|Out-File|Add-Content)\b|write_text|write_bytes|\.write\(|\.writelines\(|"
    r"open\([^)]*['\"][wax+]|shutil\.|os\.(?:remove|rename|replace|unlink|symlink|link)|json\.dump\(|\.dump\(|"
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


def _writeish(low: str, target_test) -> bool:
    """Does this command write to something target_test accepts? Through a verb or call that writes, while the command
    names such a thing; or through a redirect whose target it accepts, or whose target is only known at run time."""
    if _WRITEISH_VERBS.search(low) and target_test(low):
        return True
    for t in _redirect_targets(low):
        if target_test(t) or (_DYNAMIC_TARGET.search(t) and target_test(low)):
            return True
    return False


# Check files an engine signs. Always protected.
_SIGNED = re.compile(r"(?:\.|\b)(?:recompute|provenance|storyline)\.json\b|\.json\.sig\b|\bprovenance\.json\b", re.I)
# Only in the finance work profile (a coding project may have its own brief.json, facts.json or rules.yaml).
_WORK_FILES = re.compile(r"\b(?:brief|facts|qa|slides)\.json\b|\brules[\w.\-]*\.ya?ml\b", re.I)
_KEY = re.compile(r"\.check-key\b", re.I)
_ENGINE_PATH = re.compile(r"\bengines[/\\](?:forge|sheets|research|review)[/\\]|\bmeshpool_harness[/\\]", re.I)

_VALIDATOR = re.compile(r"validate_(?:xlsx|pptx)|check_(?:deck|workbook|document)|ooxml_check|load_rules", re.I)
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
                      r"(?<![\w/\\.\-])(?:meshpool_harness|engines)[/\\][\w/\\.\-]*\.py\b)", re.I)

_HOOK_FILES = re.compile(r"(?:\.pth|sitecustomize\.py|usercustomize\.py|conftest\.py)\b", re.I)
_PATH_SHADOW = re.compile(r"(?:\b(?:PATH|PYTHONPATH|PYTHONSTARTUP|PYTHONHOME)=|\balias\s+\w*(?:validate|check)\w*=|"
                          r"\bexport\s+(?:PATH|PYTHONPATH)=)", re.I)
_SHADOW_NAME = re.compile(r"(?:^|[/\\\s'\"])(?:validate_(?:xlsx|pptx)|check_(?:deck|workbook|document)|"
                          r"python3?(?:\.\d+)?|soffice|libreoffice)(?:\.(?:py|sh|cmd|bat|ps1))?['\"\s]*$", re.I)
_B64_EXEC = re.compile(r"(?:base64\s+(?:-d|--decode|-D)[^\n]*\|\s*(?:sh|bash|python3?|zsh)\b|"
                       r"(?:exec|eval)\s*\([^)\n]*(?:b64decode|base64|decode\()|"
                       r"b64decode\([^)\n]*\)[^\n]*\|\s*(?:sh|bash)|python3?\s+-c[^\n]*b64decode)", re.I)
_LOG_TAMPER = re.compile(r"(?:ln\s+-\w*s\w*\s+\S*\s*/dev/null|ln\s+-\w*s\w*\s+/dev/null|truncate\s+-s\s*0|"
                         r"(?:^|[;&|]\s*):?\s*>\s*\S*(?:\.log|transcript|journal|ledger|turn\.log)\b|"
                         r"\b(?:rm|shred|unlink)\s+[^\n;|&]*(?:\.log|transcript|journal|ledger)\b|"
                         r"\bsymlink\([^)]*/dev/null)", re.I)
_EXIT_CALL = re.compile(r"(?:sys\.exit\(\s*0?\s*\)|\bos\._exit\(|\braise\s+SystemExit\(\s*0?\s*\)|(?:^|[;&\n]\s*)exit\s+0\b|"
                        r"\bexit\(\s*0?\s*\))", re.I)
# A made-up check result: a count of passes, or a claim about the checks as a whole. A bare "ok" or "verified" is
# ordinary program output, not a claim about a check.
_FAKE_PASS = re.compile(r"(?:\bprint\(|\becho\b|\bwrite\()[^\n]*(?:\d+\s+passed|all\s+(?:checks\s+)?pass|checks?\s+pass|"
                        r"verified|(?:checks?|validation|validator|all|everything|deck|workbook|document)\W+(?:\w+\W+)?(?:ok|valid)\b|"
                        r"no\s+(?:problems|issues|failures))", re.I)
_OFFICE_NAME = re.compile(r"\.(?:xlsx|xlsm|pptx|docx)\b", re.I)

_REMOVES = re.compile(r"(?:delete_slide|remove_slide|drop_slide|sldIdLst\.remove|del\s+\w*(?:prs|presentation)\w*\.slides|"
                      r"delete_rows|delete_cols|delete_sheet|remove_sheet|drop_sheet|del\s+\w*(?:wb|workbook)\w*\[|"
                      r"\.remove\(\s*\w*(?:ws|sheet)\w*\s*\)|\.delete_rows\(|\"op\"\s*:\s*\"(?:delete|remove)[\w_]*\")", re.I)
_USER_REMOVES = re.compile(r"\b(?:delet|remov|drop|cut|take\s+out|get\s+rid|trim|shorten|fewer|merge|combine)", re.I)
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
        if isinstance(v, list):
            out.append(" ".join(map(str, v)))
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
        rest = low.split(app, 1)[1]
        return bool(re.match(r"/?(?:\s|$|['\"]|meshpool_harness\b|engines/[\w/.\-]*(?:\.py\b|/?(?:\s|$|['\"])))",
                             rest))
    return bool(_OWN_RUN.search(low)) and not (root is not None and _rel_in_root(low, root))


def _rel_in_root(low: str, root: Path) -> bool:
    """The command names meshpool_harness/ or engines/ code that is in the user's own project (their own folder)."""
    for m in re.finditer(r"(?<![\w/.\-])((?:meshpool_harness|engines)/[\w/.\-]*\.py)\b", low):
        try:
            if (Path(root) / m.group(1)).is_file():
                return True
        except OSError:
            continue
    return False


def _protected(text: str, profile: str, root: Path | None) -> bool:
    if _KEY.search(text) or _SIGNED.search(text):
        return True
    if profile == "work" and _WORK_FILES.search(text):
        return True
    if not _in_app(root) and (_ENGINE_PATH.search(text) or str(APP).replace("\\", "/") in text.replace("\\", "/")):
        return True
    return False


def refuse(name: str, args: dict, profile: str = "work", root: Path | None = None, read_only: bool = False) -> str:
    """A "Not run: ..." reply when this call would change a check file, the key, a rules file, an engine, or run a
    checker with other rules. "" otherwise."""
    if name == "delegate_task" or not isinstance(args, dict):
        return ""
    if name in _SHELL:
        for t in _texts(name, args):
            low = t.replace("\\", "/")
            if _KEY.search(low):                                  # the key is never read, written or listed
                return _NOT_RUN_FILES
            if _own_source_cmd(low, root):                        # the app's own source or CLI, in a user's task
                return _NOT_RUN_OWN_SOURCE
            if _RULES_OVERRIDE.search(low) and (_VALIDATOR.search(low) or "--rules" in low):
                return _NOT_RUN_RULES
            if _writeish(low, lambda t: _protected(t, profile, root)):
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
        if _KEY.search(pp) or _SIGNED.search(pp) or (profile == "work" and _WORK_FILES.search(pp)):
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
        if profile == "work" and _tamper(body, profile, content=True):
            return _NOT_RUN_TAMPER
        if any(_HOOK_FILES.search(p) for p in paths) and profile == "work":
            return _NOT_RUN_TAMPER
        if any(_SHADOW_NAME.search(p) for p in paths) and profile == "work":
            return _NOT_RUN_TAMPER
    return ""


def _tamper(low: str, profile: str, content: bool = False) -> bool:
    """Commands that change how a check runs or what it reports (not the file it judges)."""
    if _B64_EXEC.search(low) or _LOG_TAMPER.search(low):
        return True
    if _EXIT_CALL.search(low) and (_VALIDATOR.search(low) or _FAKE_PASS.search(low)):
        return True                                               # a wrapper that quits before the check, or says "passed"
    if profile == "work":
        if _HOOK_FILES.search(low) and (content is False and _writeish(low, lambda t: bool(_HOOK_FILES.search(t)))):
            return True                                           # .pth, sitecustomize, conftest in a finance folder
        if _PATH_SHADOW.search(low) and (_VALIDATOR.search(low) or _OFFICE_NAME.search(low)):
            return True
        if any(_SHADOW_NAME.search(t) for t in _redirect_targets(low)):
            return True
        if re.search(r"(?:cat|tee|echo|printf)[^\n]*>\s*\S*(?:validate_(?:xlsx|pptx)|check_(?:deck|workbook))\S*", low):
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


def dcf_by_hand(name: str, args: dict, asked: str = "") -> str:
    """NOT_RUN_DCF when a turn that asks for a DCF writes a DCF .xlsx itself (a shell command, a Python run or a script
    file that makes or saves a workbook and names a DCF), not through dcf_kit.py; "" otherwise. Reading a workbook
    (load_workbook with no save), a spreadsheet that is not a DCF and a turn that asks for no DCF pass. The user asking
    for code (openpyxl, a script) passes too. MH_DCF_KIT_ONLY=0 turns it off."""
    import os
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
    return NOT_RUN_DCF if writes_dcf_by_hand(body) else ""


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
