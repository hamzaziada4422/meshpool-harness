"""meshpool doctor: finds problems in the files that set meshpool up, the ones that otherwise fail quietly. The settings
file, hooks, saved rules, MCP server lists, skills, sub-agents, commands and instruction files, for the user and for
a project. Then the computer itself, one line each: LibreOffice, reading scanned pages, disk space, the model service and
web search (machine()). It changes nothing, shows no key and makes no paid call.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from meshpool_harness import config as C
from meshpool_harness.core.swallowed import swallowed

ALL_S = 14.0              # what is not back by then gets its line without an answer
PROGRAM_S = 12.0          # LibreOffice, and the reader of scans, each on one small file
SERVICE_S = 8.0           # the model service
DATA_NEED = 1e9           # free bytes on the disk with chats, settings and work in progress
FOLDER_NEED = 100e6       # and on the disk of the folder that is looked at


def _p(level: str, file, problem: str) -> dict:
    return {"level": level, "file": str(file), "problem": problem}


def _json(f: Path, out: list) -> object:
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except OSError as e:
        out.append(_p("error", f, f"cannot be read: {e}"))
    except ValueError as e:
        out.append(_p("error", f, f"is not valid JSON: {e}"))
    return None


def _settings(out: list):
    f = C.config_path()
    if not f.is_file():
        return
    try:
        # read the way config.read reads it: a Notepad byte-order mark or a UTF-16 file is a valid settings file
        lines = C.decode_settings(f.read_bytes())[0].replace("﻿", "").splitlines()
    except OSError as e:
        out.append(_p("error", f, f"cannot be read: {e}"))
        return
    known = {k for k, *_ in C.FIELDS}
    for i, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        k, sep, _ = s.partition("=")
        k = k.strip()
        if not sep or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k):
            out.append(_p("error", f, f"line {i} is not KEY=VALUE, so it is ignored"))
        elif len(k) > 15 and re.search(r"\d", k) and re.search(r"[a-z]", k) and k not in known:   # a key on a line of its own
            out.append(_p("error", f, f"line {i} looks like a key without its name. Write MESHPOOL_API_KEY= in front of it"))
        elif not k.startswith(("MH_", "MESHPOOL_")) and k not in known:
            out.append(_p("warning", f, f"line {i}: {k} is not a meshpool setting (they start with MH_ or MESHPOOL_)"))


def _hooks(f: Path, out: list):
    from meshpool_harness.agent import extras as EX
    d = _json(f, out)
    if d is None:
        return
    if not isinstance(d, dict):
        return out.append(_p("error", f, "must be a JSON object of event names"))
    for ev, hs in d.items():
        if ev not in EX.EVENTS:
            out.append(_p("warning", f, f"{ev} is not a hook event, so its hooks never run. Events: "
                                        + ", ".join(EX.EVENTS)))
            continue
        if not isinstance(hs, list):
            out.append(_p("error", f, f"{ev} must be a list of hooks"))
            continue
        for i, h in enumerate(hs, 1):
            where = f"{ev} hook {i}"
            if not isinstance(h, dict) or not isinstance(h.get("command"), str) or not h["command"].strip():
                out.append(_p("error", f, f"{where} has no command, so it never runs"))
                continue
            if h.get("args") is not None and not isinstance(h["args"], list):
                out.append(_p("error", f, f"{where}: args must be a list, so this hook never runs"))
            if h.get("timeout") is not None and not isinstance(h["timeout"], (int, float)):
                out.append(_p("error", f, f"{where}: timeout must be a number of seconds"))
            if h.get("matcher") is not None and not isinstance(h["matcher"], str):
                out.append(_p("error", f, f"{where}: matcher must be text"))
            if h.get("shell") and str(h["shell"]).lower() not in ("bash", "powershell", "sh"):
                out.append(_p("warning", f, f"{where}: shell is bash or powershell"))


def _rules(f: Path, out: list):
    d = _json(f, out)
    if d is None:
        return
    if not isinstance(d, dict):
        return out.append(_p("error", f, "must be a JSON object with allow, deny and ask lists"))
    projects = d.get("projects")
    if projects is not None and not isinstance(projects, dict):
        out.append(_p("error", f, "projects must be an object of folder to rules, so it is ignored"))
        projects = None
    layers = [("", d)] + [(f"projects[{k}].", v) for k, v in (projects or {}).items() if isinstance(v, dict)]
    for pre, layer in layers:
        for k in ("allow", "deny", "ask"):
            v = layer.get(k)
            if v is None:
                continue
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                out.append(_p("error", f, f"{pre}{k} must be a list of rules (text)"))
                continue
            for r in v:
                if r.startswith("bash:") and not r[5:].strip():
                    out.append(_p("warning", f, f"{pre}{k}: {r!r} has no command pattern"))
    for k in d:
        if k not in ("allow", "deny", "ask", "projects", "defaultMode", "additionalDirectories"):
            out.append(_p("warning", f, f"{k} is not read by meshpool (it reads allow, deny, ask and projects)"))


def _mcp(f: Path, out: list):
    d = _json(f, out)
    if d is None:
        return
    if not isinstance(d, dict):
        return out.append(_p("error", f, "must be a JSON object with mcpServers"))
    servers = d.get("mcpServers", d.get("servers"))
    if servers is None:
        return out.append(_p("warning", f, "has no mcpServers, so it adds no servers"))
    if not isinstance(servers, dict):
        return out.append(_p("error", f, "mcpServers must be an object of server name to settings"))
    for name, spec in servers.items():
        if not isinstance(spec, dict):
            out.append(_p("error", f, f"server {name}: its settings must be an object"))
        elif not (spec.get("command") or spec.get("url")):
            out.append(_p("error", f, f"server {name} needs a command or a url"))
        elif spec.get("args") is not None and not isinstance(spec["args"], list):
            out.append(_p("error", f, f"server {name}: args must be a list"))


def _skills(out: list):
    from meshpool_harness import skills as SK
    base = SK.folder()
    if not base.is_dir():
        return
    names: dict[str, Path] = {}
    for d in sorted(base.iterdir()):
        if not d.is_dir() or d.name.startswith(".") or SK.junk_name(d.name):
            continue
        f = d / "SKILL.md"
        if not f.is_file():
            out.append(_p("warning", d, "has no SKILL.md, so it is not a skill"))
            continue
        try:
            text = SK.clean(f.read_text(encoding="utf-8", errors="replace"))
        except OSError as e:
            out.append(_p("error", f, f"cannot be read: {e}"))
            continue
        if not text.startswith("---") or text.find("\n---", 3) < 0:
            out.append(_p("error", f, "has no front matter (--- name and description ---)"))
            continue
        shipped = (C.APP / "defaults" / "skills" / d.name).is_dir()   # a copy of meshpool's own: it loads fine here
        try:
            import yaml
            if not shipped:
                yaml.safe_load(text[3:text.find("\n---", 3)])
        except ImportError:
            pass
        except Exception as e:  # noqa: BLE001
            out.append(_p("warning", f, f"front matter is not valid YAML ({str(e).splitlines()[0]}); "
                                        "only simple key: value lines are read"))
        meta, body = SK.parse(text)
        if not str(meta.get("description") or "").strip():
            out.append(_p("error", f, "has no description, so the agent cannot tell when to use it"))
        elif len(str(meta["description"])) > 1024:
            out.append(_p("warning", f, "description is longer than 1024 characters"))
        if not body.strip():
            out.append(_p("error", f, "has no instructions after the front matter"))
        for r in SK.risks(d)[:5]:
            out.append(_p("warning", d, f"looks risky, check it: {r}"))
        key = SK.slug(str(meta.get("name") or d.name))
        if key in names:
            out.append(_p("warning", f, f"has the same name as {names[key]}; only one of them is used"))
        names[key] = f


def _agents(root, out: list):
    from meshpool_harness import skills as SK
    from meshpool_harness.agent import subagents as SA
    for d in SA.folders(root):
        if not d.is_dir():
            continue
        for f in sorted(x for x in d.glob("*.md") if not SK.junk_name(x.name)):   # not macOS ._x files
            try:
                meta, body = SK.parse(f.read_text(encoding="utf-8", errors="replace"))
            except OSError as e:
                out.append(_p("error", f, f"cannot be read: {e}"))
                continue
            if not body.strip():
                out.append(_p("error", f, "has no instructions, so this sub-agent is skipped"))
            if not str(meta.get("description") or "").strip():
                out.append(_p("warning", f, "has no description, so the agent cannot tell when to use it"))


def _instructions(root, out: list):
    from meshpool_harness.agent import extras as EX
    for _, f in EX.instruction_files(Path(root)):
        try:
            n = len(f.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if n > EX.MAX_FILE:
            out.append(_p("warning", f, f"is {n} characters; only the first {EX.MAX_FILE} are used"))


def check(root=".") -> list[dict]:
    """[{"level": "error" | "warning" | "info", "file", "problem"}]"""
    from meshpool_harness import trust as TR
    from meshpool_harness.agent import mcp as M
    root = Path(root).expanduser().resolve()
    out: list = []
    _settings(out)
    home = C.home()
    if (home / "hooks.json").is_file():
        _hooks(home / "hooks.json", out)
    if (home / "permissions.json").is_file():
        _rules(home / "permissions.json", out)
    if M.config_file().is_file():
        _mcp(M.config_file(), out)
    _skills(out)
    proj = [root / ".meshpool" / "hooks.json", root / ".meshpool" / "permissions.json"] + \
        [root / x for x in M.PROJECT_FILES]
    for f in proj:
        if not f.is_file():
            continue
        if f.name == "hooks.json":
            _hooks(f, out)
        elif f.name == "permissions.json":
            _rules(f, out)
        else:
            _mcp(f, out)
    if any(f.is_file() for f in proj) and not TR.is_trusted(root):
        out.append(_p("info", root, "this folder has its own hooks, rules or MCP servers, which stay off until you "
                                    "trust it (meshpool trust)"))
    _agents(root, out)
    _instructions(root, out)
    return out


def _no_model_ready() -> bool:
    """True when no provider can answer yet (no key and no sign-in): the same test `meshpool check` calls "nothing yet"."""
    try:
        from meshpool_harness import providers as PV
        return not any(PV.ready(p) for p in PV.PROVIDERS)
    except Exception:
        return False


# ---- the computer itself ---------------------------------------------------------------------------------------------
# Each check gives (level, one sentence): "ok", "info" (it can't be known now, or is so by design) or "warning" with what to do.

def _reinstall(otherwise: str) -> str:
    from meshpool_harness import office_runtime as OR
    return "Reinstall meshpool." if OR.is_packaged() else otherwise


def _office() -> tuple[str, str]:
    """LibreOffice makes a PDF of one line of text, in a profile of its own. Not lo_run.run_soffice: that waits minutes for
    a place, starts twice and writes a failure in the incident log."""
    from meshpool_harness import lo_run
    from meshpool_harness import office_runtime as OR
    exe = OR.find_soffice()
    if not exe:
        if OR.is_packaged():
            return "warning", "LibreOffice is missing from this install, so Office files can't be checked. Reinstall meshpool."
        own = " (the one you installed yourself is not used)" if OR.unavailable_reason() != "LibreOffice is not installed" else ""
        from meshpool_harness.updater import REPO
        return "info", (f"LibreOffice does not come with this terminal version{own}, so decks are not looked at and Excel "
                        f"formulas are not recalculated. To have it, install the meshpool app: github.com/{REPO}/releases")
    if why := lo_run.blocked_reason(exe):
        return "warning", why
    if lo_run.disk_short():
        return "warning", "LibreOffice was not tested, because the disk is nearly full. It does not start then."
    place = lo_run.take_slot()
    if place is None:
        return "info", ("LibreOffice was not tested, because it is at work on another file." if lo_run.has_room() else
                        "LibreOffice was not tested, because the computer is short of memory. Close a few programs and run "
                        "this again.")
    with place, tempfile.TemporaryDirectory(prefix="meshpool-doctor-", ignore_cleanup_errors=True) as d:
        src = Path(d) / "one line.txt"
        src.write_text("meshpool", encoding="utf-8")
        cmd, own = lo_run.harden([exe, "--convert-to", "pdf", "--outdir", d, str(src)])
        try:
            r = lo_run.watched_run(cmd, PROGRAM_S, capture_output=True, text=True, errors="replace",
                                   env=lo_run.soffice_env())
        except subprocess.TimeoutExpired:
            return "warning", OFFICE_SLOW
        except OSError as e:
            swallowed(e, "doctor._office")
            return "warning", "LibreOffice did not start. " + _reinstall("Install it again, then run this again.")
        finally:
            if own:
                shutil.rmtree(own, ignore_errors=True)
        made = src.with_suffix(".pdf")
        if made.is_file() and made.stat().st_size:
            return "ok", "LibreOffice starts and answers."
        why = " ".join(lo_run.failure_reason(r.returncode, r.stderr or r.stdout, exe).split())
        return "warning", f"LibreOffice does not work: {why}. " + _reinstall("Install it again, then run this again.")


OFFICE_SLOW = (f"LibreOffice did not answer in {PROGRAM_S:.0f} seconds. The first start after an install and a busy computer can "
               "take longer: wait a minute and run this again. If it says the same, reinstall meshpool.")

# In a Python of its own: it can be ended on time, and a part that crashes takes only itself along. It reads a small picture
# of a word and a year, the way a scanned page is read, and says "read", "read, no Arabic" or "wrong".
_READ_ONE = """
from PIL import Image, ImageDraw, ImageFont
from meshpool_harness import ocr
pic = Image.new("RGB", (460, 100), "white")
ImageDraw.Draw(pic).text((30, 20), "Total 2026", font=ImageFont.load_default(48), fill="black")
arabic = ocr.models_dir() / "arabic_PP-OCRv5_rec_mobile.onnx"
print("wrong" if "2026" not in ocr.read_image(pic, "en")["text"] else
      "read" if arabic.is_file() and ocr._verified(arabic, "arabic") else "read, no Arabic")
"""


def _scans() -> tuple[str, str]:
    from meshpool_harness import ocr
    from meshpool_harness import office_runtime as OR
    if not ocr.installed():
        if OR.is_packaged() and sys.platform != "darwin":
            return "warning", "The part that reads scanned pages is missing from this install. Reinstall meshpool."
        return "info", ("Scanned pages are not read on this computer itself, so your model reads them. The Windows and Linux "
                        "apps can.")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(dict.fromkeys([str(C.APP), *(p for p in sys.path if p)])),
           "PYTHONIOENCODING": "utf-8"}
    try:
        r = subprocess.run([sys.executable, "-c", _READ_ONE], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=env, timeout=PROGRAM_S, stdin=subprocess.DEVNULL, creationflags=0x08000000 if os.name == "nt" else 0)
    except subprocess.TimeoutExpired:
        return "info", SCANS_SLOW
    said = (r.stdout.strip().splitlines() or [""])[-1]
    if said == "read":
        return "ok", "Scanned pages can be read on this computer."
    if said == "read, no Arabic":
        return ("warning" if OR.is_packaged() else "info"), ("Scanned pages can be read on this computer, but not Arabic ones: "
                                                             "that part is missing. " + _reinstall("The app has it."))
    return "warning", "Scanned pages can't be read: the part that reads them does not work. " + _reinstall("The app has one that does.")


SCANS_SLOW = (f"Reading scanned pages could not be tested in {PROGRAM_S:.0f} seconds. The computer may be busy: run this again "
              "in a minute.")


def _size(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"


def _disk(root) -> tuple[str, str]:
    from meshpool_harness import lo_run
    free, seen, short = None, set(), []
    for place, what, need in ((C.home(), "meshpool's data", DATA_NEED),
                              (Path(tempfile.gettempdir()), "temporary files", lo_run.DISK_NEED_MB * 1e6),
                              (Path(root), "this folder", FOLDER_NEED)):
        while not place.exists() and place.parent != place:
            place = place.parent
        try:
            disk, use = place.stat().st_dev, shutil.disk_usage(str(place))
        except OSError as e:
            swallowed(e, "doctor._disk")
            continue
        if disk in seen or not use.total or (what == "this folder" and not os.access(place, os.W_OK)):
            continue                            # a read-only disk is always "full"; some network ones give no size at all
        seen.add(disk)
        free = use.free if free is None else free
        if use.free < need:
            short.append((use.free, what))
    if short:
        n, what = min(short)
        return "warning", (f"The disk is nearly full: {_size(n)} free where {what} {'is' if what == 'this folder' else 'are'}. "
                           "Free up some space, or files and chats can't be saved.")
    return ("info", "Free disk space could not be read.") if free is None else ("ok", f"Disk space is fine: {_size(free)} free.")


def _service() -> str:
    from meshpool_harness import providers as PV
    if PV.default_provider() == "chatgpt":
        return "ChatGPT"
    return f"The model service ({PV.host(PV.key_base()) or 'no address'})"


def _connection() -> tuple[str, str]:
    """The model service, asked for its list of models: the one question that is free everywhere. Where there is no such list
    (Azure, Perplexity) and before there is a key, only whether it answers."""
    from meshpool_harness import provider_setup as PS
    from meshpool_harness import providers as PV
    from meshpool_harness.core import endpoint as EP
    who = _service()
    if who == "ChatGPT":
        from meshpool_harness.core import chatgpt as CG
        if not (st := CG.signin_state())["ok"]:
            return "warning", CG.NOT_SIGNED_MSG if st["reason"] == "not signed in" else st["reason"]
        status, _, err = PS._get(CG.base_url() + "/models", {}, SERVICE_S)
        return _unreachable(who, err, CG.base_url(), False) if err else (
            _own_trouble(who, status) if status >= 500 else ("ok", "ChatGPT answers, and you are signed in."))
    base, key, _ = PV.endpoint_pair()
    kind, local = PV.key_kind(), PV.keyless_ok(base)
    if bad := PV.key_problem(key):
        return "warning", bad
    lists, headers = EP.caps(kind)["lists"], {}
    if key and lists:                           # the same headers a chat sends
        headers = {k: v for k, v in EP.auth_headers("anthropic" if PV.key_wire() == "anthropic" else kind, key).items()
                   if k != "Content-Type"}
        headers = {**EP.extra_headers(), **PV.custom_auth(headers, base, key)}
    status, data, err = PS._get(EP.with_query(base + "/models"), headers, SERVICE_S)
    if err:
        return _unreachable(who, err, base, local)
    if status >= 500:
        return _own_trouble(who, status)
    if status == 407 or 300 <= status < 400 or (status == 200 and data is None):
        return "warning", (f"Something else answered in place of the model service ({PV.host(base)}). A hotel, café or office "
                           "network may want you to sign in: open any web page, do that, then run this again. On another network, "
                           "check the address in Settings.")
    if not key and not local:
        return ("ok", f"{who} answers.") if _no_model_ready() else (
            "warning", f"{who} answers, but no key is saved for it. Run meshpool setup.")
    if status in (401, 403) and not key:
        return "warning", f"{who} asks for a key ({status}), and none is saved. Run meshpool setup."
    if status in (401, 403) and lists:
        if var := PV._shell_key_var(key):
            fix = f"The key comes from {var} in your shell, which is used before the one in Settings: correct it or remove it there."
        else:
            fix = ("Run meshpool login to sign in again" if PV.host(base).endswith("meshpool.ai") else
                   "Run meshpool setup to enter it again") + ", or change it in Settings."
        return "warning", (f"{who} did not accept your key ({status}). {fix}" if status == 401 else
                           f"{who} refused access with your key ({status}). {fix}")
    if status == 402:
        return "warning", f"{who} says there is no credit left. Add credit, then go on."
    if status == 200 and PS._items(data) is not None:
        return "ok", f"{who} answers with its list of models. " + ("A key is saved." if key else "It needs no key.")
    return "ok" if not lists or status == 429 else "info", (
        f"{who} answers, but is taking no more requests for a moment (429)." if status == 429 else
        f"{who} answers. It gives no list of models, so the key was not tested." + ("" if not lists else
        " If chats fail, check the address in Settings."))


def _own_trouble(who: str, status: int) -> tuple[str, str]:
    return "warning", f"{who} answers, but has a problem on its side ({status}). Try again in a few minutes."


def _unreachable(who: str, err: str, base: str, local: bool) -> tuple[str, str]:
    from meshpool_harness import provider_setup as PS
    if local:
        return "warning", f"{who} does not answer. Start that program on its computer, then run this again."
    if err == "timeout":
        return "warning", f"{who} did not answer in {SERVICE_S:.0f} seconds. Check your internet connection, then run this again."
    if err == "refused":
        return "warning", f"{who} could not be reached. Check your internet connection, then run this again."
    return "warning", f"{who} could not be reached safely. {PS._net_error(err, base)}"


def _search() -> tuple[str, str]:
    from meshpool_harness import offline, web, web_store
    if offline.global_off():
        return "info", "Web search is off, because the internet is switched off in Settings."
    rows = web_store.resting() if web_store._path().is_file() else []       # looking would make the file
    if not rows:
        return "ok", "No search engine is resting."
    names = list(dict.fromkeys(r["name"] for r in rows))
    back = web.soonest_free()
    if back > time.time():
        return "warning", web.rest_line({"names": names, "until": back})
    who = ", ".join(names) if len(names) < 5 else f"{', '.join(names[:3])} and {len(names) - 3} more"
    return "ok", f"Some search engines rest for now: {who}. A search asks the others until then."


def machine(root=".") -> list[tuple[str, str]]:
    """[(level, sentence)] for the computer itself, all looked at at the same time and over in ALL_S seconds."""
    parts = (("LibreOffice", _office, ("warning", OFFICE_SLOW)),
             ("Reading scanned pages", _scans, ("info", SCANS_SLOW)),
             ("Disk space", lambda: _disk(root), ("warning", "The disk did not answer. If it is a network or USB disk, "
                                                             "connect it again.")),
             ("The model service", _connection, None),
             ("Web search", _search, ("info", "Web search could not be looked at. Run this again in a minute.")))
    got: dict = {}

    def look(name, check):
        try:
            got[name] = check()
        except Exception as e:  # noqa: BLE001 - one check that fails takes no other along
            swallowed(e, "doctor.machine")
            got[name] = "info", f"{name} could not be checked ({type(e).__name__})."
    end = time.monotonic() + ALL_S
    going = [threading.Thread(target=look, args=(name, check), daemon=True) for name, check, _ in parts]
    for t in going:
        t.start()
    for t in going:
        t.join(max(0.0, end - time.monotonic()))
    return [got.get(name) or late or _unreachable(_service(), "timeout", "", False) for name, _, late in parts]


def _without_keys(text: str) -> str:
    from meshpool_harness.core import endpoint as EP
    from meshpool_harness import providers as PV
    for k in {PV.key(), PV._file("MESHPOOL_API_KEY"), PV._shell("MESHPOOL_API_KEY")}:
        text = EP.redact_key(text, k)
    return C.redact_key_shapes(text)


def report(root=".") -> tuple[str, int]:
    """(text, exit code): 1 when any error was found in the settings files. What machine() finds never changes the code."""
    rows = check(root)
    here = machine(root)
    nokey = _no_model_ready()
    lines = ["warning: No API key yet. Run meshpool setup."] if nokey and rows else []
    if not rows:
        lines = ["No API key yet. Run meshpool setup.",
                 "Nothing else is wrong in meshpool's settings, hooks, rules, MCP servers, skills or sub-agents."] if nokey else [
                 "No problems found in meshpool's settings, hooks, rules, MCP servers, skills or sub-agents."]
    for lvl in ("error", "warning", "info"):
        for r in (x for x in rows if x["level"] == lvl):
            lines.append(f"{lvl}: {r['file']}: {r['problem']}")
    lines += [f"{lvl}: {say}" for lvl, say in here]
    n = sum(1 for r in rows if r["level"] == "error")
    if rows:
        warned = [r["level"] for r in rows] + [lvl for lvl, _ in here]
        lines.append(f"{n} error{'s' if n != 1 else ''}, {warned.count('warning') + (1 if nokey else 0)} warning(s).")
    return "\n".join(_without_keys(x) for x in lines), 1 if n else 0
