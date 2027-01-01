"""Engine-signed check inputs.

The deck and workbook checkers read small files that sit next to the user's file (provenance, brief, recompute,
storyline). An agent that can write those files can make a check pass. So the engines sign what they write: an HMAC
over the file's bytes, the deliverable's name and the deliverable's sha256, with a key kept in the app's own data
folder (never in a workspace, never in the repo, never printed). A checker treats a file that is unsigned, edited,
or signed for a different version of the deliverable as missing. Missing is never a pass.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import time
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

SIDECAR_DIR = (".meshpool", "sidecars")   # a deliverable's signed sidecars, kept beside it but out of the user's sight
JOB_FILES = ("brief", "provenance", "recompute", "storyline", "facts", "qa", "slides")
KEY_NAME = ".check-key"                    # also named in agent/core.py (_check_file) so the agent cannot touch it


def _data_dir() -> Path:
    try:
        from meshpool_harness import config as C
        return Path(C.home())
    except Exception:  # noqa: BLE001 - the engines also run on their own
        return Path(os.environ.get("MESHPOOL_HOME") or Path.home() / ".local" / "share" / "meshpool")


_MIN_KEY = 32


def _read_key(p: Path) -> bytes:
    try:
        k = p.read_bytes()
    except OSError:
        return b""
    return k if len(k) >= _MIN_KEY else b""


def _key() -> bytes:
    """The signing key. A key file that is missing, empty or cut short (a crash, a full disk) is replaced: a short key
    is a key anyone can guess, so it is never used."""
    p = _data_dir() / KEY_NAME
    k = _read_key(p)
    if k:
        return k
    k = secrets.token_bytes(_MIN_KEY)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(k)
        return k
    except FileExistsError:
        pass
    except OSError:
        return k                           # cannot persist: signatures then only hold within this process
    for _ in range(5):                     # another process may be writing it right now: give it a moment
        time.sleep(0.02)
        other = _read_key(p)
        if other:
            return other
    try:                                   # still short: replace it in one step, so nobody reads a half-written file
        tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(k)
        os.replace(tmp, p)
    except OSError:
        pass
    return _read_key(p) or k


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _mac(sidecar: Path, deliverable: Path) -> str:
    msg = b"\0".join([b"meshpool-check-v1", deliverable.name.encode(), _sha(deliverable).encode(),
                      sidecar.name.encode(), sidecar.read_bytes()])
    return hmac.new(_key(), msg, hashlib.sha256).hexdigest()


def _own_mac(sidecar: Path) -> str:
    return hmac.new(_key(), b"\0".join([b"meshpool-own-v1", sidecar.name.encode(), sidecar.read_bytes()]), hashlib.sha256).hexdigest()


def as_written(sidecar: str | Path) -> bool:
    """False only when an engine signed this file and it was changed since. Unlike trusted() it says nothing about the
    deck, which a person may edit. A file with no signature of its own (an older run, a build that was cut off) is believed."""
    s = Path(sidecar)
    try:
        own = json.loads(_sig_path(s).read_text()).get("own")
        return not own or hmac.compare_digest(str(own), _own_mac(s))
    except (OSError, ValueError, AttributeError):
        return s.is_file()


def _sig_path(sidecar: Path) -> Path:
    return sidecar.with_name(sidecar.name + ".sig")


def sign(sidecar: str | Path, deliverable: str | Path) -> bool:
    """Sign one sidecar for one deliverable (several deliverables may share a job folder's sidecar)."""
    s, d = Path(sidecar), Path(deliverable)
    try:
        if not s.is_file() or not d.is_file():
            return False
        sp = _sig_path(s)
        try:
            macs = json.loads(sp.read_text()).get("macs", {})
        except (OSError, ValueError, AttributeError):
            macs = {}
        macs[d.name] = _mac(s, d)
        sp.write_text(json.dumps({"v": 1, "macs": macs, "own": _own_mac(s)}))
        return True
    except OSError:
        return False


def trusted(sidecar: str | Path, deliverable: str | Path) -> bool:
    """True only for a sidecar an engine signed for this exact deliverable."""
    s, d = Path(sidecar), Path(deliverable)
    try:
        got = json.loads(_sig_path(s).read_text()).get("macs", {}).get(d.name)
        return bool(got) and hmac.compare_digest(str(got), _mac(s, d))
    except (OSError, ValueError, AttributeError):
        return False


def sidecar_path(deliverable: str | Path, name: str) -> Path | None:
    """The file a checker reads for `name`: <stem>.<name>.json, else a job folder's plain name."""
    p = Path(deliverable)
    q = p.with_name(f"{p.stem}.{name}.json")
    if q.exists():
        return q
    hidden = p.parent.joinpath(*SIDECAR_DIR, q.name)         # put out of the user's sight by the chat's tidy step
    if hidden.exists():
        return hidden
    if (p.parent / "storyline.json").exists() and (p.parent / f"{name}.json").exists():
        return p.parent / f"{name}.json"
    return None


def load_signed(arg: str | None, deliverable: str | Path):
    """A check file named on a checker's command line: its content when an engine signed it for this deliverable,
    else None (the rule then reports not run). The command line cannot make a check input trusted."""
    if not arg:
        return None
    p = Path(arg)
    if not trusted(p, deliverable):
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


CUSTOM_RULES_NOTE = ("Custom rules were used, so this is not meshpool's own check and the file is not verified by it.")


def seal(deliverable: str | Path) -> int:
    """Sign every check file that sits next to a deliverable the engine just finished. Returns how many."""
    p = Path(deliverable)
    n = 0
    for name in JOB_FILES:
        s = sidecar_path(p, name)
        if s is not None and sign(s, p):
            n += 1
    return n


def sealing(fn):
    """Wrap an engine's solve(): the files it produced get their check files signed once it is done."""
    import functools

    @functools.wraps(fn)
    def run(*a, **kw):
        res = fn(*a, **kw)
        try:
            for f in (res or {}).get("artifacts") or []:
                if str(f).lower().endswith((".pptx", ".xlsx", ".xlsm", ".docx")):
                    seal(f)
                    here = Path(kw.get("workdir") or Path(f).parent)
                    if here.resolve() != Path(f).resolve().parent:      # a revision is saved over the person's deck: its plan stays here
                        for name in JOB_FILES:
                            sign(here / f"{name}.json", f)
        except Exception as e:  # noqa: BLE001 - signing never changes an engine's result
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "forge.integrity.seal")
        return res
    return run


def _problems(fails: list, limit: int = 12) -> list[str]:
    """Each failure in plain words with its slide, the way the model is told to fix it."""
    from .findings import plain
    out = []
    for f in fails[:limit]:
        msg = plain(str(f.get("message", "")), str(f.get("rule") or "")).strip()[:240]
        where = f"Slide {f['slide']}: " if f.get("slide") and not msg.lower().startswith("slide") else ""
        out.append(where + msg)
    return out


def _dcf_fails(path) -> list:
    """The DCF MD rubric's failed blocking items, as gate failures, for a workbook that carries a DCF
    (docs/dcf/MD_RUBRIC.md). A workbook with no DCF, or a grader that cannot run, adds nothing."""
    try:
        from engines.valuation import dcf_md
        if not dcf_md.is_dcf(str(path)):
            return []
        g = dcf_md.grade(str(path))
    except Exception as e:  # noqa: BLE001 - the rubric never stops the gate
        swallowed(e, "engines.forge.integrity.dcf_fails")
        return []
    return [{"rule": f"dcf:{it['key']}", "status": "fail", "severity": "error", "fix_scope": "content",
             "message": f"{it['key']}: {it['detail']}" + (f" ({it['where']})" if it.get("where") else "")}
            for it in g.get("items", []) if it["status"] == "fail" and it.get("severity") == "blocking"]


def _record_gone(deck: Path) -> bool:
    """An engine built this deck and its record of the figures (provenance) is not there, or is not the one that was
    signed for it. A deck nobody signed anything for has no record to miss."""
    s = sidecar_path(deck, "provenance")
    if s is not None:
        return not trusted(s, deck) and not as_written(s)
    for d in (deck.parent, deck.parent.joinpath(*SIDECAR_DIR)):
        for sig in d.glob("*.json.sig") if d.is_dir() else []:
            try:
                if sig.name.startswith((deck.stem + ".", *JOB_FILES)) and deck.name in json.loads(sig.read_text()).get("macs", {}):
                    return True
            except (OSError, ValueError, AttributeError):
                continue
    return False


def final_gate(path: str | Path, jobs: str | Path | None = None, sent=()) -> dict:
    """The harness's own check of a finished file: built-in rules only, on a copy in a private folder, with only the
    check files an engine signed (copied beside it under the same names, so the signatures still hold). Returns
    {"file", "status": "pass" | "fail" | "not_run", "why"}. It never reads a rules override, a command line or
    anything the agent printed. sent: the files the person sent; what stands the same way in the one it follows is theirs."""
    import shutil
    import tempfile
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in (".pptx", ".xlsx", ".xlsm", ".docx"):
        return {"file": p.name, "status": "not_run", "why": "this kind of file has no check"}
    from meshpool_harness.docread import ole_kind
    if ole_kind(p) == "encrypted":
        return {"file": p.name, "status": "not_run", "why": "it has a password, so it could not be checked"}
    with tempfile.TemporaryDirectory(prefix="mh-gate-") as td:
        d = Path(td) / p.name
        shutil.copy2(p, d)
        for name in ("brief", "provenance", "recompute", "storyline"):
            s = sidecar_path(p, name)
            if s is None:
                continue
            if not s.name.startswith(p.stem + ".") and (p.parent / "storyline.json").is_file():   # a job folder
                shutil.copy2(p.parent / "storyline.json", d.with_name("storyline.json"))
            for src in (s, _sig_path(s)):
                if src.is_file():
                    shutil.copy2(src, d.with_name(src.name))
        from . import tools
        from .own_layout import leave_out, not_engine_made
        if ext == ".docx":
            from .ooxml_check import check
            r = check(str(d))
            if r["ok"]:
                return {"file": p.name, "status": "pass", "why": ""}
            return {"file": p.name, "status": "fail",
                    "why": f"{len(r['problems'])} problem(s) that could stop it opening cleanly",
                    "problems": [tools._problem_words(x)[:200] for x in r["problems"][:12]]}
        if ext == ".pptx":
            from .validate_pptx import validate
            res = validate(str(d), tools.rules_for(p, jobs), brief=tools._sidecar(d, "brief"), provenance=tools._sidecar(d, "provenance"),
                           storyline=tools._sidecar(d, "storyline"), render=False, any_maker=not_engine_made(d, jobs))
            leave_out(p, res, sent, lambda q: validate(q, render=False))
        else:
            from .validate_xlsx import validate
            res = validate(str(d), recompute=tools._sidecar(d, "recompute"))
            leave_out(p, res, sent, validate)
    fails = [f for f in res.get("failures", []) if f.get("status") == "fail" and f.get("severity") == "error"
             and f.get("fix_scope", "content") == "content"]
    from meshpool_harness.office_finish import proved       # what is an opinion is told to nobody
    if ext != ".pptx":
        from .validate_xlsx import ranked
        fails = ranked(fails + _dcf_fails(p))         # the copy is gone; the grader only reads
    untraced = any(f.get("rule") == "P13" for f in fails)
    fails = [f for f in fails if untraced or proved(f)]
    if fails:
        try:                                     # figures nothing traces: "Not finished", not a list of rule names
            from .trace import not_finished, read_report
            nf = not_finished(read_report(p))
            if nf and untraced:
                return {"file": p.name, "status": "fail", "why": nf, "not_finished": True,
                        "problems": _problems(fails)}
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "engines.forge.integrity.final_gate")
        fails = [f for f in fails if proved(f)]
        if not fails:
            return {"file": p.name, "status": "pass", "why": ""}
        first = str(fails[0].get("message", "")).replace(f" ({fails[0]['rule']})", "")   # the receipt shows it: no codes,
        first = re.split(r"\. (?=[A-Z])", first)[0]          # and not what to do about it, which is written for the model
        return {"file": p.name, "status": "fail",
                "why": f"{len(fails)} problem{'s' if len(fails) != 1 else ''}: {first[:160]}",
                "problems": _problems(fails)}
    if ext == ".pptx" and _record_gone(p):
        return {"file": p.name, "status": "not_run", "why": "the record of where its figures come from is missing or was changed"}
    unchecked = [f for f in res.get("failures", []) if f.get("status") == "not_run" and f.get("unchecked")]
    if unchecked:
        return {"file": p.name, "status": "not_run", "why": str(unchecked[0].get("message", ""))[:160]}
    return {"file": p.name, "status": "pass", "why": ""}
