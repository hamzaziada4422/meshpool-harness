"""One trace bundle per chat: what went in, what ran, what came out, so a bad result can be followed back to its cause.

Every chat run appends to <session folder>/trace.jsonl, one JSON object per line:

    run      the user's text and attachments (name, size, sha256), the model, the app version, the settings that were set
    llm      each model call: ok, finish reason (length = cut off), tokens, seconds, the error text if it failed
    bad_args a tool call whose arguments were not a JSON object: the raw text as the model sent it (first 2 KB), its
             length, cut or invalid and why, and the reply's finish reason; the call itself ran with a replacement
    tool     each tool call: name, arguments, result (first part, with the sha256 of the whole), ok, seconds, and for a
             failure the traceback frames (incidents.trace) so the file and line are on record
    verdict  a check or review tool's answer (check_deck, check_workbook, check_document, review_*)
    files    at the end of the run: every file the run left in the folder, with its sha256 and size

Personal data is scrubbed on the way in: keys and tokens (redact.py), e-mail addresses, home-folder paths. Nothing is
sent anywhere. bundle() zips the trace, the saved chat, the incidents of the same minutes and a manifest with the hash
of each part: the "Report this run" button hands that zip to the person to attach to a report.
MH_RUN_TRACE=0 turns the trace off.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import zipfile
from pathlib import Path

NAME = "trace.jsonl"
_LOCK = threading.Lock()
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_HOME = re.compile(r"(/Users/|/home/|C:\\Users\\)[^/\\\s\"']+")
_SKIP = {".git", "node_modules", "__pycache__", ".venv", ".meshpool"}
_VERDICT = re.compile(r"^(check_|review_)")
CAP_TEXT = 4000
CAP_FILES = 400


def on() -> bool:
    return os.environ.get("MH_RUN_TRACE", "1") != "0"


def scrub(text) -> str:
    """text with keys, e-mail addresses and the user name in home-folder paths hidden."""
    from meshpool_harness.redact import redact
    s = redact(str(text if text is not None else ""))
    s = _EMAIL.sub("[email]", s)
    return _HOME.sub(lambda m: m.group(1) + "[user]", s)


def sha256(path, limit: int = 200 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            n = 0
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
                n += len(chunk)
                if n > limit:
                    return ""
    except OSError:
        return ""
    return h.hexdigest()


def _clip(text) -> dict:
    s = str(text if text is not None else "")
    return {"text": scrub(s[:CAP_TEXT]), "sha256": hashlib.sha256(s.encode("utf-8", "replace")).hexdigest(),
            "chars": len(s)}


def _write(agent, row: dict) -> None:
    if not on() or not getattr(agent, "persist", True):
        return
    try:
        d = Path(agent.dir)
        d.mkdir(parents=True, exist_ok=True)
        row = {"t": round(time.time(), 3), **row}
        with _LOCK, open(d / NAME, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, default=str, ensure_ascii=False) + "\n")
    except Exception as e:  # noqa: BLE001 - a trace that cannot be written never breaks the run
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e)


def run_start(agent, text, images=None, files=None) -> None:
    """The input of this turn. files: paths the user attached."""
    from meshpool_harness import __version__
    att = []
    for p in files or []:
        pp = Path(str(p))
        att.append({"name": scrub(pp.name), "bytes": pp.stat().st_size if pp.is_file() else 0, "sha256": sha256(pp)})
    for im in images or []:
        att.append({"name": scrub((im or {}).get("name", "image")), "bytes": len(str((im or {}).get("data", ""))),
                    "sha256": hashlib.sha256(str((im or {}).get("data", "")).encode()).hexdigest()})
    try:
        model = agent.current_model()
    except Exception:  # noqa: BLE001 - the model name is context, not worth failing the run
        model = ""
    agent._trace_t0 = time.time()
    _write(agent, {"ev": "run", "input": _clip(text), "attachments": att, "model": model, "version": __version__,
                   "mode": getattr(agent, "mode", ""),
                   "settings": sorted(k for k in os.environ if k.startswith("MH_") and not re.search(r"KEY|TOKEN|SECRET", k))})


def llm(agent, ok: bool, started: float, reply=None, error: str = "") -> None:
    ch = ((reply or {}).get("choices") or [{}])[0] if isinstance(reply, dict) else {}
    _write(agent, {"ev": "llm", "ok": ok, "finish": ch.get("finish_reason"), "usage": (reply or {}).get("usage") if
                   isinstance(reply, dict) else None, "s": round(time.time() - started, 2), "error": scrub(error)[:600]})


BAD_ARGS_CAP = 2048


def bad_args(agent, name: str, raw, kind: str, why: str, finish=None) -> None:
    """The arguments of a call the loop could not read, as the model sent them, so the cause (a cut-off reply, a raw
    newline, two calls run together) can be seen after the run."""
    s = str(raw if raw is not None else "")
    _write(agent, {"ev": "bad_args", "name": name, "raw": scrub(s[:BAD_ARGS_CAP]), "chars": len(s),
                   "sha256": hashlib.sha256(s.encode("utf-8", "replace")).hexdigest(), "kind": kind,
                   "why": scrub(str(why or ""))[:400], "finish": finish})


def tool(agent, name: str, args, out, started: float, exc: BaseException | None = None) -> None:
    out_s = str(out if out is not None else "")
    failed = exc is not None or out_s.startswith("ERROR") or out_s.startswith("Not made") or out_s.startswith("[meshpool] Not run")
    row = {"ev": "tool", "name": name, "args": _clip(json.dumps(args, default=str, ensure_ascii=False)),
           "result": _clip(out_s), "ok": not failed, "s": round(time.time() - started, 2)}
    if exc is not None:
        from meshpool_harness import incidents
        row["trace"] = incidents.trace(exc)
        row["error"] = scrub(f"{type(exc).__name__}: {exc}")[:600]
    _write(agent, row)
    if _VERDICT.match((name or "").rsplit("__", 1)[-1]):
        _write(agent, {"ev": "verdict", "tool": name, "ok": not failed, "text": scrub(out_s[:1200])})


def run_end(agent, reply="") -> None:
    """Every file the turn left in the folder, with its hash."""
    t0 = getattr(agent, "_trace_t0", 0) or 0
    found = []
    try:
        for dp, dns, fns in os.walk(agent.root):
            dns[:] = [d for d in dns if d not in _SKIP]
            for fn in fns:
                p = Path(dp) / fn
                try:
                    st = p.stat()
                except OSError:
                    continue
                if st.st_mtime >= t0:
                    found.append({"path": scrub(str(p.relative_to(agent.root))), "bytes": st.st_size, "sha256": sha256(p)})
                if len(found) >= CAP_FILES:
                    break
    except Exception as e:  # noqa: BLE001
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e)
    _write(agent, {"ev": "files", "files": found, "reply": _clip(reply)})


def rows(session_dir) -> list[dict]:
    p = Path(session_dir) / NAME
    if not p.exists():
        return []
    out = []
    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


def bundle(session_dir, dest) -> str:
    """Zip the trace, the saved chat, the incidents of the same period and a manifest; scrubbed. Returns dest."""
    sd, dest = Path(session_dir), Path(dest)
    parts: dict[str, str] = {}
    tr = rows(sd)
    parts[NAME] = "\n".join(json.dumps(r, ensure_ascii=False) for r in tr)
    sj = sd / "session.json"
    if sj.exists():
        parts["session.json"] = scrub(sj.read_text(encoding="utf-8", errors="replace"))
    t0, t1 = (tr[0]["t"], tr[-1]["t"] + 5) if tr else (0, 0)
    inc = []
    try:
        from meshpool_harness import incidents
        import calendar
        for r in incidents.read(days=14):
            try:
                at = calendar.timegm(time.strptime(str(r.get("ts")), "%Y-%m-%dT%H:%M:%SZ"))
            except ValueError:
                continue
            if t0 - 5 <= at <= t1:
                inc.append(json.dumps(r, default=str, ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e)
    parts["incidents.jsonl"] = scrub("\n".join(inc))
    from meshpool_harness import __version__
    manifest = {"session": sd.name, "version": __version__, "made": time.strftime("%Y-%m-%d %H:%M:%S"),
                "parts": {k: hashlib.sha256(v.encode("utf-8", "replace")).hexdigest() for k, v in parts.items()},
                "steps": {"llm": sum(r.get("ev") == "llm" for r in tr), "tool": sum(r.get("ev") == "tool" for r in tr),
                          "failed_tools": sum(r.get("ev") == "tool" and not r.get("ok") for r in tr)}}
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2))
        for k, v in parts.items():
            z.writestr(k, v)
    return str(dest)
