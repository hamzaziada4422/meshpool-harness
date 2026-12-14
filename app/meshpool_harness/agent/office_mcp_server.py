"""Meshpool Office: an MCP server that gives any harness (Hermes, the built-in agents, other ACP agents) real
PowerPoint, Excel and Word output, using Meshpool's benchmarked office engines.

Tools
  make_deck(request, files?, brief)   -> .pptx built and checked by the slides engine (or BRIEF NEEDED questions)
  make_spreadsheet(request, files?)   -> .xlsx with live formulas, checked by the sheets engine
  analyze_data(request, files)        -> charts, tables and a written analysis from data files
  make_document(markdown, filename)   -> .docx from Markdown (headings, lists, tables, bold, code)
  make_pdf(markdown, filename)        -> .pdf from Markdown (```chart blocks, images)
  convert_document(path, to)          -> docx/pptx/xlsx to PDF, and PDF to Word (docx, odt, rtf) or a picture, through LibreOffice
  read_document(path, sheet?, pages?) -> text of a PDF, Word, PowerPoint, Excel, CSV or Power BI file
  office_job_status(job_id)           -> result of a job that was still running
  check_deck(path, slide_count?)      -> the forge deck rules (P0-P19), each failure as a fix instruction
  check_workbook(path)                -> the forge workbook rules (X0-X13) after a headless recalculation
  check_document(path)                -> does a .docx/.pptx/.xlsx open in Office without a repair prompt
  measure_office_file(path, pages?)   -> how a .pptx/.xlsx/.pdf is built (reverse-engineering a reference file)
  find_icon(query, set?, style?, ...) -> bundled icons (Lucide, Tabler, Phosphor, Material, Carbon, ...) for a meaning

Engine jobs run in the background, in meshpool's own data folder. A call waits up to OFFICE_WAIT_S (default 100 s,
under the common 120 s MCP timeout; meshpool's own client sets 280 s with a 330 s timeout); a longer job returns a
"still running" handle to wait on with office_job_status, never a timeout. Only the deliverable lands in the
project folder, under its own name.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from meshpool_harness.agent import office_jobs as OJ


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


APP = OJ.APP
JOBS = OJ.JOBS                              # one job table and build count for the server (shared runner: office_jobs)
REBUILD_LIMIT = OJ.REBUILD_LIMIT
WAIT = float(os.environ.get("OFFICE_WAIT_S", "100"))   # under the common 120 s client timeout; a longer job returns
                                                       # a job id for office_job_status instead of timing out


_CALL = threading.local()                    # the folder of the chat whose call this thread is running


JOB_WAIT = float(os.environ.get("OFFICE_JOB_WAIT_S", "30"))   # a deck/workbook/document call answers within about this
                                                              # long, with a progress line (the model asks again)


def _wait_job(j: dict, seconds: float | None = None) -> bool:
    """Wait for a job up to `seconds` (JOB_WAIT), in slices of 10 s. Each slice writes a progress line to the chat's record
    ("Deck: still building, 1:10"), so the chat's working line moves and the stall watch sees activity (B8: calls
    blocked 280 s and the app said "No activity for 3 min" six times while the job ran)."""
    end = time.time() + float(min(JOB_WAIT, WAIT) if seconds is None else seconds)
    ev = j.get("event")
    label = {"slides": "Deck", "sheets": "Workbook", "docs": "Document", "data": "Analysis"}.get(j.get("engine"), "Build")
    while not j.get("done"):
        left = end - time.time()
        if left <= 0:
            return False
        if ev is not None:
            if ev.wait(min(10.0, left)):
                return True
        else:
            time.sleep(min(1.0, left))
        if not j.get("done"):
            try:
                from meshpool_harness import checks as CK
                from meshpool_harness import heartbeat as HB
                CK.stage(f"{label}: " + HB.progress(j.get("out") or ".", j.get("started", time.time())))
            except Exception:  # noqa: BLE001, S110 - a progress line never breaks a call
                pass
    return True


def _wait_disk(lookup, seconds: float | None = None, label: str = "Build") -> tuple:
    """A job another office process holds: wait for its record (lookup() -> (status, record)) to leave "running", up
    to `seconds` (WAIT), in short slices with a progress line, like _wait_job. Replying "wait" at once made the model
    call again at once and spin."""
    end = time.time() + float(WAIT if seconds is None else seconds)
    st, rec = lookup()
    while st == "running" and time.time() < end:
        time.sleep(max(0.0, min(2.0, end - time.time())))
        try:
            st, rec = lookup()
        except Exception as e:  # noqa: BLE001 - the last record stands
            swallowed(e, "office_mcp_server.wait_disk")
            break
        try:
            from meshpool_harness import checks as CK
            sec = int(time.time() - float((rec or {}).get("started") or time.time()))
            CK.stage(f"{label}: still building in another office process ({sec // 60}:{sec % 60:02d})")
        except Exception:  # noqa: BLE001, S110 - a progress line never breaks a call
            pass
    return st, rec


def _project() -> Path:
    """The folder this call works in: the one the call names (``_project``: the caller's chat, or a sub-agent's
    isolated copy), else the server's own. A named folder that is gone is an error, never a silent switch to the
    server's folder (that is the real project, and a sub-agent's files would land there)."""
    named = getattr(_CALL, "project", None)
    if named:
        p = Path(named).expanduser()
        if not p.is_dir():
            raise ValueError(f"The folder this call works in is gone: {p}")
        return p
    p = Path(os.environ.get("MESHPOOL_PROJECT") or os.getcwd()).expanduser()
    return p if p.is_dir() else Path.cwd()


def _resolve(f: str, find: bool = True) -> Path:
    """f against the project. A file that is not there is looked for by name (_same_name_in_project) when it is read;
    a name to write to (find=False: save_as, an output) stays as given, or a new file would land on another one."""
    p = Path(f).expanduser()
    p = p if p.is_absolute() else (_project() / p)
    if find and not p.exists() and p.name:
        return _same_name_in_project(p) or p
    return p


def _same_name_in_project(p: Path) -> Path | None:
    """The one file named like `p` in the project folder (two levels down at most, hidden folders skipped), for a
    long path the model mistyped. Live Apple DCF run (Dec 2026): read_document got .../693909708257/runs/dcf/work/
    Apple_DCF.xlsx with two folders of the real path dropped, and failed with File not found three times."""
    try:
        root = _project().resolve()
        hits = [q for pat in (p.name, f"*/{p.name}", f"*/*/{p.name}") for q in root.glob(pat)
                if q.is_file() and not any(part.startswith(".") for part in q.relative_to(root).parts[:-1])]
    except (OSError, ValueError):
        return None
    return hits[0] if len(hits) == 1 else None


def _readable(p: Path) -> bool:
    """read_document runs without asking, so it reads only the project, its outputs and the files the user
    attached; a path elsewhere (an SSH key, ~/.aws/credentials) is refused."""
    try:
        q = p.resolve()
        from meshpool_harness import config as C
        chat = getattr(_CALL, "chat", None) or os.environ.get("MH_CHAT_ID")      # only this chat's attached files
        ok = [_project().resolve(), *C.upload_roots(chat)]
    except Exception:  # noqa: BLE001
        return False
    return any(q == r or r in q.parents for r in ok)


def _adopt(rec: dict) -> str:
    """Take over a job whose server is gone (office_jobs.adopt), keeping the file name the user asked for."""
    try:
        jid = OJ.adopt(rec)
    except Exception as e:  # noqa: BLE001
        swallowed(e, "office_mcp_server.adopt")
        return ""
    if jid and rec.get("save_as") and not SAVE_AS.get(jid):
        SAVE_AS[jid] = str(rec["save_as"])
    return jid


def _adopt_at_start() -> None:
    """Builds a server that stopped mid-way left running (or finished, undelivered): delivered by this one."""
    try:
        recs = OJ.adopt_orphans()
        for jid in recs:
            j = OJ.JOBS.get(jid) or {}
            if j.get("save_as"):
                SAVE_AS.setdefault(jid, j["save_as"])
    except Exception as e:  # noqa: BLE001
        swallowed(e, "office_mcp_server.adopt_at_start")


def _run_job(jid: str, should_stop=None):
    from meshpool_harness.agent import busy
    busy.enter()                                 # the call returns in ~30 s; the idle reaper must not stop this server
    try:                                         # while the job still builds (agent/busy.py)
        OJ.run(jid, should_stop=should_stop)
    finally:
        busy.leave()


SAVE_AS: dict[str, str] = {}   # job id -> the file name the user asked for (save_as)


def _report(jid: str, reused: str = "") -> tuple[str, bool]:
    """The job's report, with the file already under the name the user asked for (save_as). The engine's own name for
    it is never in the text: Lina's reply said "the engine also named its first output sales_2025_clean.xlsx"."""
    want = SAVE_AS.get(jid)
    j = OJ.JOBS.get(jid, {})
    saved, old = "", ""
    if want and j.get("done") and j.get("result"):
        before = [m for m in OJ._made(j) if m.suffix.lower() == Path(want).suffix.lower()]
        old = before[0].name if before else ""
        saved = _save_copy(jid, want)
    text, failed = OJ.report(jid, reused=reused)
    if saved and not failed:
        new = Path(j.get("saved_as") or "").name
        if old and new and old != new:
            text = text.replace(old, new)
        text += saved
    return text, failed


def _save_copy(jid: str, want: str) -> str:
    """Copy the job's file to the name the user asked for (save_as), in the project folder. office3 trace (pptx_chart):
    the deck stayed at "Meshpool outputs/<job>/deck.pptx", the user's ./deck.pptx never existed and the task failed.
    An existing file is not replaced (_dest picks "name (2).ext"); the same job is saved once. The file is moved, not
    copied: a copy left deck.pptx beside the named deck, stale after the first edit (WF-04). _made then lists the
    named file in its place."""
    import shutil
    ext = Path(want).suffix.lower()
    made = [m for m in OJ._made(OJ.JOBS[jid]) if m.suffix.lower() == ext]
    if not ext or not made:
        return f"\nNot saved as {want}: the job made no {ext or 'such'} file."
    done = OJ.JOBS[jid].get("saved_as")
    if not done:
        try:                                     # delivered under that name already: nothing to move
            asked = _resolve(want, find=False).resolve()
        except (OSError, ValueError):
            asked = None
        if asked is not None and made[0].resolve() == asked:
            OJ.JOBS[jid]["saved_as"] = done = str(asked)
    if not done:
        # A rebuild in the same chat replaces the chat's own earlier file under that name (the turn's checkpoint keeps
        # it for Undo) instead of leaving "name (2).pptx" beside it: stress "vague", two decks for one ask.
        dest = _own_target(want, ext) or _dest(want, made[0].name, ext, named=True)
        try:
            os.replace(str(made[0]), str(dest))
        except OSError:                          # another disk, a locked file: a copy is better than nothing
            try:
                shutil.copy2(made[0], dest)
            except OSError:                      # the user has the old one open: a free name, said in the report
                dest = _dest(want, made[0].name, ext, named=True)
                shutil.copy2(made[0], dest)
        done = OJ.JOBS[jid]["saved_as"] = str(dest)
        OJ.note_delivered(jid)                   # the deck under its new name is the one a follow-up revises
    try:
        shown = str(Path(done).relative_to(_project()))
    except ValueError:
        shown = done
    return f"\nSaved as: {shown} (the file the user asked for; edit this one)."


def _own_target(want: str, ext: str) -> Path | None:
    """The path save_as names, when a file is there and an earlier engine job of this chat made it: the chat's own
    deck or workbook, which a rebuild replaces. A file the user brought or made is never replaced (None)."""
    try:
        p = _resolve(want, find=False).resolve()
        if p.suffix.lower() != ext or not p.is_file():
            return None
        proj = _project().resolve()
        if not (p.parent == proj or proj in p.parents):
            return None
        scope = _scope()
        return p if (OJ._own_earlier(p, scope) or OJ.engine_made(p, scope)) else None
    except (OSError, ValueError):
        return None


def _asked_file() -> str:
    """The user's latest messages that an outside agent's chat wrote for this server (acp.asked_file), or ""."""
    f = os.environ.get("MESHPOOL_ASKED_FILE")
    try:
        return Path(f).read_text(encoding="utf-8")[:3000] if f else ""
    except OSError:
        return ""


def _scope() -> str:
    """The chat this call serves (the app sends _chat with each call; an outside harness sets MH_CHAT_ID), else this
    server process: builds are counted per chat."""
    return getattr(_CALL, "chat", None) or os.environ.get("MH_CHAT_ID") or f"pid{os.getpid()}"


def _engine(engine: str, request: str, files: list | None, save_as: str | None = None) -> tuple[str, bool]:
    paths, missing = OJ.resolve_files(_project(), files)
    if missing:
        return f"Input file not found: {missing}", True
    why = OJ.check_request(engine, request)
    if why:                                      # before the job folder: nothing is built
        return f"Refused, nothing was built: {why}", True
    asked = str(getattr(_CALL, "asked", None) or "").strip()
    if asked and engine == "slides":             # the user's own words ride along: the engine keeps a unit on the
        from engines.forge.units import with_user_words   # user's figures only when the user gave it (p3 battery:
        request = with_user_words(request, asked)          # "£m" on a bridge the user gave without units)
    lost_note = ""
    try:                                         # a job this process does not hold: a restarted server must not build it twice
        st, rec = OJ.disk_job(_scope(), engine=engine, request=request, paths=OJ._inputs(paths))
    except Exception as e:  # noqa: BLE001 - the record is a courtesy
        st, rec = "", {}
        swallowed(e, "office_mcp_server.engine.disk_job")
    if st == "finished":
        return (f"Already built, not built again: {', '.join(rec['delivered'])}. Tell the user where it is; build "
                "again only for a materially different request."), False
    if st == "running" and not OJ._rec_alive(rec, "server"):
        jid = _adopt(rec)                        # its server is gone but its engine runs or finished: take it over
        if jid:
            _wait_job(OJ.JOBS[jid])
            return _report(jid)
    if st == "running":                          # held by another process: wait for it before replying
        st, rec = _wait_disk(lambda: OJ.disk_job(_scope(), engine=engine, request=request, paths=OJ._inputs(paths)))
        if st == "finished":
            return (f"Already built, not built again: {', '.join(rec['delivered'])}. Tell the user where it is; build "
                    "again only for a materially different request."), False
    if st == "running":
        mins = int((time.time() - float(rec.get("started") or time.time())) // 60)
        return (f"The same request is already being built (job {rec['id']}, {mins} min so far, by another office "
                "process). Do not start it again: the file lands in the user's folder when it is done. Wait with "
                "office_job_status, or tell the user it is still building."), False
    if st in ("lost", ""):
        try:
            n_lost = OJ.lost_count(_scope(), engine, request, OJ._inputs(paths))
        except Exception as e:  # noqa: BLE001
            n_lost = 0
            swallowed(e, "office_mcp_server.engine.lost_count")
        if n_lost > OJ.LOST_REBUILDS:            # it was rebuilt and lost again: a third try dies the same way
            try:
                from meshpool_harness import incidents as _IN
                _IN.record("office", "job_lost_stop", engine, msg=f"{n_lost} builds of the same request lost; not rebuilt",
                           recovered=False)
            except Exception:  # noqa: BLE001, S110
                pass
            return (f"Not rebuilt: this request was built {n_lost} times and each build was lost when the office engine "
                    "stopped, so another try would most likely be lost the same way. Nothing was saved. Tell the user "
                    "plainly that the build failed because the office engine kept stopping, that meshpool has recorded "
                    "it, and that they can try again later or restart meshpool first. Do not call the build tool "
                    "again for this request in this turn."), True
    if st == "lost":
        jid = _adopt(rec)                        # its finished steps are kept: go on from the last one (checkpoint.py)
        if jid:
            _wait_job(OJ.JOBS[jid])
            return _report(jid)
        lost_note = (f"The earlier build of this request (job {rec['id']}) was lost when the office engine restarted, "
                     "so nothing from it was saved; this is a fresh build of the same request. Say so to the user. ")
        try:
            from meshpool_harness import incidents as _IN
            _IN.record("office", "job_lost_restart", engine, msg=f"job {rec['id']} lost, rebuilt")
        except Exception:  # noqa: BLE001, S110
            pass
    jid, reused = OJ.start(engine, request, paths, _project(), scope=_scope(),
                           model=getattr(_CALL, "model", None) or None)   # the chat's model, as office_task passes it
    if reused == "refused":
        return OJ.refusal_text(jid), False
    if asked and jid in OJ.JOBS:
        OJ.JOBS[jid].setdefault("asked", asked)  # the user's words this build answered (revise_slides: one ask, one build)
    if save_as and str(save_as).strip() and not SAVE_AS.get(jid):
        SAVE_AS[jid] = str(save_as).strip()
        if jid in OJ.JOBS:                       # on disk too: a server that adopts the job keeps the user's name
            OJ.JOBS[jid]["save_as"] = SAVE_AS[jid]
            OJ._write_record(jid)
    if reused == "done":
        out = _report(jid, reused=reused)
        return (lost_note + str(out[0]), out[1]) if lost_note and isinstance(out, tuple) else out
    if reused == "running":                      # a retry of a build that still runs: wait on it, never a second one
        _wait_job(OJ.JOBS[jid])
        return _report(jid)
    from meshpool_harness.agent.mcp_stdio import stop_check
    # The job runs on after this call returns. Only the user's Stop ends it: a client that gave up waiting has not
    # asked for that, and killing the job made the agent build the same workbook again (Lina).
    t = threading.Thread(target=_run_job, args=(jid, stop_check()), daemon=True)
    t.start()
    _wait_job(OJ.JOBS[jid])                      # set once the file is delivered and checked: the report is quick
    out = _report(jid)
    if lost_note and isinstance(out, tuple):
        return lost_note + str(out[0]), out[1]
    return out


_ASSUMED = re.compile(r"(?i)\b(?:illustrative|hypothetical|placeholder|dummy|made[- ]up|for illustration|"
                      r"(?:planning|management|working|indicative) (?:assumptions?|figures|estimates)|"
                      r"assumptions? (?:to be|for) (?:validated|confirmed|discussion))\b")
_FIG = re.compile(r"(?<![\w.])(?:[$£€]\s?)?\d[\d,]*(?:\.\d+)?(?:\s?(?:%|bn|b|m|mn|k|x|pp|million|billion))?(?!\w|\.\d)", re.I)


def _material(tok: str) -> bool:
    """A figure that states an amount: a %, a currency or scale, or a number of 100 or more that is not a year."""
    t = tok.strip()
    num = re.sub(r"[^\d.]", "", t.split()[0] if " " in t else t) or "0"
    try:
        v = float(num.rstrip(".") or 0)
    except ValueError:
        return False
    if re.search(r"(?i)[$£€%]|bn|mn|million|billion|\d\s?[bmkx]$|pp$", t):
        return True
    return v >= 100 and not (1900 <= v <= 2100 and float(v).is_integer())


# The user's own business: what the guard below protects ("our loan book", "my startup", "we plan to").
_OWN_BUSINESS = re.compile(r"(?i)\b(?:our|ours|my|mine|we|us|we're|we've|we'll|i'm|i've|i am|in-house)\b|"
                           r"(?:لدينا|عندنا|شركتنا|مشروعنا|شركتي|مشروعي)")


def invented_figures(request: str, asked: str, file_texts: list[str] | None = None) -> list[str]:
    """Lines of an engine request that give figures marked as assumptions (illustrative, planning or management
    assumptions) which neither the user's own words nor their files hold. A live board deck on a digital lending app
    was built on a loan book, yields, credit losses and a break-even month the chat agent made up and labelled
    "management assumptions": the user had given none of them. Empty when the user asked for illustrative figures."""
    if _ASSUMED.search(asked or "") or re.search(r"(?i)\b(?:make up|invent|example numbers|sample (?:data|numbers))\b",
                                                 asked or ""):
        return []
    if not _OWN_BUSINESS.search(asked or ""):
        # a public market or company ("TAM, SAM and SOM for EV charging in Europe") is sized from research, with its
        # assumptions stated: that is the job, not the user's own figures. Refusing it twice sent the agent back to
        # research and cost the one-slide stress case about five minutes (staging, Dec 2026).
        return []
    pool = " ".join([asked or ""] + list(file_texts or []))
    have = {re.sub(r"[^\d.]", "", m.group(0)).rstrip(".") for m in _FIG.finditer(pool)}
    out, block = [], False
    for raw in (request or "").splitlines():
        line = raw.strip()
        if not line:
            block = False
            continue
        bullet = bool(re.match(r"^(?:[-*\u2022]|\d+[.)])\s", line))
        own = bool(_ASSUMED.search(line))
        if own and not bullet:
            block = True                       # a heading such as "Financial case (illustrative assumptions):"
        elif not bullet:
            block = False
        if not (own or (block and bullet)):
            continue
        new = [m.group(0) for m in _FIG.finditer(line) if _material(m.group(0))
               and re.sub(r"[^\d.]", "", m.group(0)).rstrip(".") not in have]
        if new:
            out.append(line[:160])
    return out


def _figure_audit(request: str, files: list | None) -> str:
    """"" when the series in the request match the workbook they come from; else the refusal (series_check.py)."""
    # 0 stops a deck brief being checked against the workbook it says its figures come from (swapped or invented series)
    if os.environ.get("MH_FIGURE_AUDIT", "1") == "0":
        return ""
    try:
        from meshpool_harness.agent import series_check as SC
        paths, _ = OJ.resolve_files(_project(), files)
        bad = SC.audit(request, paths)
    except Exception as e:  # noqa: BLE001 - the audit is a safeguard, never the reason nothing is built
        swallowed(e, "office_mcp_server.figure_audit")
        return ""
    if not bad:
        return ""
    return ("Refused, nothing was built: the figures in this brief do not match the workbook it comes from. "
            + " ".join(f"({i}) {b}." for i, b in enumerate(bad, 1))
            + " Read the sheet for each company by name (the sheet's own rows, not a search of the whole workbook), "
              "keep the company and the cell with every figure, and call make_deck again with those values. A figure "
              "you worked out yourself needs its formula in the request.")

def _input_texts(files: list | None) -> list[str]:
    from meshpool_harness.agent.honesty import read_text
    paths, _ = OJ.resolve_files(_project(), files)
    return [read_text(Path(p)) for p in paths]


def make_deck(request: str, files: list | None = None, audience: str | None = None, purpose: str | None = None,
              density: str | None = None, slides: int | None = None, theme: str | None = None,
              opening: str | None = None, closing: str | None = None, sources: str | None = None,
              brief_ok: bool = False, icon_set: str | None = None, save_as: str | None = None):
    """Settle the brief first (engines/forge/brief.py): if the request and fields leave audience, density, length
    or look open, return the questions (BRIEF NEEDED) instead of building. brief_ok, "use defaults" in the request,
    or a headless run (MH_ASK_AUTO=1) builds with the recommended answers."""
    memo = _memo_not_deck()
    if memo:
        return memo, True
    wrong = _figure_audit(request, files)
    if wrong:
        return wrong, True
    made_up = invented_figures(request, str(getattr(_CALL, "asked", None) or ""), _input_texts(files))
    if made_up:                                    # never a deck built on the user's figures that the user never gave
        return ("Refused, nothing was built: the request gives figures for the user's own business that the user did "
                "not give and no file or source holds, marked as assumptions:\n" + "\n".join(f"- {x}" for x in made_up[:6])
                + "\nNever invent the user's numbers. Ask the user for them in one ask_user call (offer: give the "
                "figures, leave that part out, or use researched industry ranges with their sources). With no answer, "
                "call make_deck again without these lines and say in the deck and your reply what the user must "
                "supply."), True
    if icon_set:                                   # one icon set for the deck (engines/forge/engine.py icon_set_from)
        request = f"{request}\nIcon set: {icon_set}"
    try:                                           # a TAM/SAM/SOM in two currencies can never reconcile: one currency
        from engines.forge.brief import one_currency_sizing
        request = one_currency_sizing(request)
    except Exception:  # noqa: BLE001, S110 - a guard on the brief, never a reason not to build
        pass
    fields = {k: v for k, v in dict(audience=audience, purpose=purpose, density=density, slides=slides, theme=theme,
                                    opening=opening, closing=closing, sources=sources).items() if v not in (None, "")}
    try:
        if str(APP) not in sys.path:
            sys.path.insert(0, str(APP))
        from engines.forge import brief as BR
    except Exception:  # noqa: BLE001  engines not shipped: build from the request as it is
        return _engine("slides", request, files, save_as)
    qs = BR.questions(request, files, fields)
    if qs and not (brief_ok or BR.wants_defaults(request) or os.environ.get("MH_ASK_AUTO") == "1"):
        return BR.needed_text(qs, "make_deck"), False
    if not (brief_ok or BR.wants_defaults(request)):
        ask = _peers_gate(request, files, "make_deck")
        if ask:
            return ask, False
    return _engine("slides", BR.complete(request, files, fields), files, save_as)


def _memo_not_deck() -> str:
    """A refusal when the user's latest messages ask for a Word document (a memo, an investment memorandum, a report)
    and no slides. 0.0.33 live run: "a DCF and an investment memorandum for Autodesk" was built as a deck, which the
    end-of-turn tidy then put away as a kind nobody asked for, so the user got the workbook and no memo. Off with the
    tidy (MH_TIDY_OUTPUTS=0), which is what would hide the deck."""
    try:
        from meshpool_harness.agent import tidy
        t = str(getattr(_CALL, "asked", "") or "")
        if not t or not tidy.enabled():
            return ""
        exts, names = tidy.asked([t])
        if ".docx" not in exts or exts & {".pptx", ".ppt", ".odp"}:
            return ""
    except Exception as e:  # noqa: BLE001 - a guard on the kind, never a reason not to build
        swallowed(e, "office_mcp_server._memo_not_deck")
        return ""
    return ("Refused, nothing was built: the user asked for a written document (a memo or report, a Word file), not "
            "slides. Write it with make_document as a .docx. Build a deck only when the user asks for slides or a "
            "presentation.")


def _not_a_deck(deck: str, tool: str) -> str:
    """A refusal when `deck` is not a PowerPoint file. The model passed a workbook ("Model (2).xlsx") as the deck to
    add slides to, and the engine died merging spreadsheet parts as slides (0.0.29, ValueError in forge.merge)."""
    suf = Path(str(deck or "")).suffix.lower()
    if not deck or suf in (".pptx", ".potx", ".pptm"):
        return ""
    return (f"{deck} is not a PowerPoint deck, so {tool} cannot change it. To make slides from it, call make_deck with "
            f"files=[\"{deck}\"]; to add slides to an existing deck, pass that .pptx as deck and this file in files.")


def add_slides(deck: str, request: str, slides: int = 1, files: list | None = None):
    """New slides for a deck the user already has, built by the slides engine in that deck's look and added after
    its slides, saved into that deck in place (the chat's Undo keeps the earlier version). A copy "<name>
    (updated).pptx" is made when the deck is outside the chat's folder (Undo could not put it back), is open in
    another app, or the request asks for one (engines/forge/engine.py deck_target). Daniel, round 2: "update the same
    deck" left a second deck beside the first."""
    n = max(1, min(int(slides or 1), 12))
    wrong = _not_a_deck(deck, "add_slides")
    if wrong:
        return wrong, True
    try:                                         # the "wrong tool" of Edita, 0.0.29: add_slides on a deck that does not exist yet
        if deck and not _resolve(deck).exists():
            return (f"There is no deck named {deck} to add slides to. For a new deck use make_deck with the whole "
                    "request (and the model or files it is built from); add_slides only changes a deck that exists."), True
    except (OSError, ValueError):
        pass
    return _engine("slides", f"[add to deck: {deck}] {request} ({n} slide{'s' if n != 1 else ''})",
                   [deck] + [f for f in files or [] if f != deck])


def _revise_unasked(deck: str) -> str:
    """B8: the model called revise_slides on a deck it had just built, unasked, and one deck cost 1.6 builds of time.
    A deck built for this very message is not revised in the same turn: the engine already ran its own checks. Only a
    message that is itself about changing a deck (a later turn: another message) reaches the engine.
    MH_REVISE_GUARD=0 turns it off."""
    asked = str(getattr(_CALL, "asked", None) or "").strip()
    if not asked or os.environ.get("MH_REVISE_GUARD", "1") == "0":
        return ""
    scope = _scope()
    jobs = [j for j in list(OJ.JOBS.values()) if j.get("scope", "") == scope and j.get("engine") == "slides"
            and j.get("asked") == asked]
    revised = any("[revise deck:" in str(j.get("request", "")) for j in jobs)
    for j in jobs:
        if "[revise deck:" not in str(j.get("request", "")) and j.get("done") and j.get("result"):
            r_ = str(j.get("result"))
            if not revised and ("NOT READY" in r_ or re.search(r"Checks that did not fully pass: (?!none)", r_)):
                return ""                        # 0.0.33: a deck its checks flagged gets one revision to fix them
            return ("Not revised: this deck was built for the request above a moment ago and the engine already ran "
                    "its own checks. Do not rebuild or revise it unless the user asks for a change. Tell the user "
                    "where the deck is and what it contains.")
    return ""


def revise_slides(deck: str, request: str, slides: list | None = None, files: list | None = None):
    """The user's follow-up on a deck the slides engine built in this chat ("fix the funnel", "no gray text", "the
    numbers don't add up", "make it look like think-cell"): the engine rebuilds the slides the request is about from
    the deck's own plan, in the same layout family and with the chat's style rules, draws the deck again and reruns
    every check, then saves it in place (Undo keeps the earlier version). Phase 2: the old chat patched shapes by hand
    with python-pptx and broke the slide."""
    nums = ",".join(str(int(n)) for n in slides or [] if str(n).strip().isdigit())
    wrong = _not_a_deck(deck, "revise_slides")
    if wrong:
        return wrong, True
    again = _revise_unasked(deck)
    if again:
        return again, False
    return _engine("slides", f"[revise deck: {deck}] [slides: {nums}] {request}",
                   [deck] + [f for f in files or [] if f != deck])


def _peers_gate(request: str, files: list | None, tool: str) -> str | None:
    """A comps or deal model is not built on peers the user has not seen: the first call returns PEERS NEEDED (the
    proposed list, in ask_user's shape); the confirmed list comes back as a "Peers:" line on the request. None: build."""
    if any(str(f).lower().endswith((".xls", ".xlsx", ".xlsm")) for f in files or []):
        return None                                   # their own workbook: no model is built from peers
    try:
        if str(APP) not in sys.path:
            sys.path.insert(0, str(APP))
        from engines.sheets import recipe_deal as RD
        if not (RD.applies(request) or RD.applies_comps(request)):
            return None
        return RD.peers_needed(request, tool, propose=lambda t: RD.propose_peers(
            t, model=getattr(_CALL, "model", None) or None))
    except Exception:  # noqa: BLE001  the proposal is a courtesy: never the reason nothing is built
        return None


_SENS_ASK = re.compile(r"(?i)\bsensitivit(?:y|ies)\b.{0,40}\b(?:table|grid|analysis|matrix)\b|\b(?:table|grid|matrix)\b.{0,30}"
                      r"\bsensitivit")


def _sensitivity_scaffold(request: str, files: list | None):
    """"Add a sensitivity table to this DCF" (audit M51): the grid is written into the workbook by edit_office_file's
    add_sensitivity (live formulas, centre checked), never by sending the sentence to the model-driven builder."""
    xl = [f for f in (files or []) if str(f).lower().endswith((".xlsx", ".xlsm"))]
    asked = str(getattr(_CALL, "asked", None) or "") or request
    if len(xl) != 1 or not _SENS_ASK.search(asked) or os.environ.get("MH_DCF_SCAFFOLD", "1") == "0":
        return None
    msg, failed = edit_office_file(xl[0], [{"op": "add_sensitivity", "name": "Sensitivity"}])
    if failed:                                  # no DCF it can read: the normal build explains and asks
        return None
    return msg + "\nThe grid is on its own sheet and its centre equals the DCF value per share; say so, do not rebuild.", False


def _three_statement_scaffold(request: str, files: list | None):
    """"A three-statement model for <US company>" is built in code from the SEC's company facts: statements linked, balance
    sheet and cash checks live, drivers from the company's own ratios (audit M48). Anything else, or a company the SEC does
    not list, goes on to the free build. MH_DCF_SCAFFOLD=0 turns it off.

    The build (the SEC download, a model call for the DCF drivers, a LibreOffice recalculation) used to run inside the
    call with no time limit, so a slow SEC or LibreOffice held the call past the client's timeout (FAILURE_MODES_0032
    X13). It now runs like the other slow office work (_slow): the call waits up to OFFICE_WAIT_S, then answers that it
    is still building; the same request again waits on the same build, never a second one."""
    if os.environ.get("MH_DCF_SCAFFOLD", "1") == "0" or files:
        return None
    from engines.sheets import recipe_threestatement as R
    from meshpool_harness.office_intent import three_statement_target
    asked = str(getattr(_CALL, "asked", None) or "") or request
    if not (R.applies(asked) or R.applies(request)):
        return None
    company, ticker = three_statement_target(asked)
    if not company:
        company, ticker = three_statement_target(request)
    if not company:
        return None
    want_dcf = bool(R.wants_dcf(asked) or R.wants_dcf(request))
    if want_dcf:
        from engines.sheets import scanned as _SN
        if not _SN._review_client():
            return None                               # no model to pick the drivers: the valuation path takes the request
    got = _slow("make_spreadsheet", _three_statement_now, "", company=company, ticker=ticker or "", dcf=want_dcf,
                asked=(asked or request)[:3000])
    if isinstance(got, tuple) and str(got[0]).startswith(STILL_READING):
        mins = re.search(r"\((\d+) min so far", str(got[0]))
        return (f"Still building the three-statement model for {company} ({mins.group(1) if mins else 0} min so far): "
                "it reads the SEC filings and recalculates the workbook. Call make_spreadsheet again with exactly the "
                "same request to wait for it: nothing is lost and it does not start over. Do not build it another way "
                "meanwhile."), False
    return got


def _three_statement_now(_path: str, company: str, ticker: str, dcf: bool, asked: str):
    """The scaffold's build itself (run through _slow): the reply tuple, or None when the free build should take it."""
    from engines.sheets import recipe_threestatement as R
    drivers = None
    if dcf:                                           # "three-statement model and DCF": the model names the industry and two drivers
        try:
            from engines.sheets import pipeline as PL
            from engines.sheets import scanned as _SN
            from meshpool_harness.core.models import reviewer_models
            client = _SN._review_client()
            if not client:
                return None                           # no model to pick them: the valuation path takes the request
            got = PL.ask_target(asked, client, reviewer_models()[0], "ts-dcf")
            drivers = {k: got.get(k) for k in ("industry", "terminal_growth", "exit_multiple")}
        except Exception as e:  # noqa: BLE001 - the valuation path takes the request
            swallowed(e, "office_mcp_server.three_statement_dcf")
            return None
    try:
        out = _free(_project() / _safe_name(f"{company} three-statement model", "model", ".xlsx"))
        res = R.build(company, ticker, str(out), cache_dir=str(_project() / "sec"), dcf=drivers)
    except Exception as e:  # noqa: BLE001 - the free build still goes ahead
        swallowed(e, "office_mcp_server.three_statement")
        return None
    if res.get("question"):
        return res["question"], False
    ok = res.get("checks_ok")
    return (f"Built {Path(res['path']).name}: income statement, balance sheet and cash flow linked, five forecast years, "
            "base, bull and bear cases. " + " ".join(res["notes"])
            + (" Recalculated: the balance sheet balances, cash ties and net income ties." if ok else
               " The checks run when the file opens in Excel." if ok is None else
               " A check FAILED after recalculation: open the Checks tab before sending it.")
            + " Tell the user which inputs are assumptions to replace; do not rebuild it by hand."), False


def _md_plan(request: str, office: str, kind: str | None = None) -> dict:
    """The MD's build brief for this request ({"status": "not_run"} with no model, offline, or MH_MD_SUPERVISE=0)."""
    if os.environ.get("MH_NO_INTERNET") == "1":
        return {"status": "not_run"}
    try:
        if str(APP) not in sys.path:
            sys.path.insert(0, str(APP))
        from engines.review import maker_md
        from engines.sheets import scanned as _SN
        from meshpool_harness.core.models import reviewer_models
        client = _SN._review_client()
        return maker_md.plan(client, reviewer_models()[0], request, office, kind, project=_project()) if client else {"status": "not_run"}
    except Exception as _e:  # noqa: BLE001 - the build goes ahead without the brief
        swallowed(_e, "agent.office_mcp_server._md_plan")
        return {"status": "not_run"}


def _valuation_scaffold(request: str, files: list | None) -> tuple[tuple | None, str]:
    """A valuation ask that reaches make_spreadsheet starts the DCF engine itself, with no model call: for a company it
    can find (Egypt, the Gulf) the engine downloads the statements, researches the assumptions and builds every tab
    (forecast, DCF, bridge, reverse DCF, multiples, precedents) with live formulas. Edita, Dec 2026: both arms of the
    head-to-head spent their money on research and left empty tabs, and the model never called the engine. A built file
    comes back as the result and the model refines it; otherwise (None, fact pack) and the free build goes ahead with
    the research pack in its brief. MH_DCF_SCAFFOLD=0 turns it off."""
    if os.environ.get("MH_DCF_SCAFFOLD", "1") == "0" or files:
        return None, ""
    from meshpool_harness.office_intent import valuation_job, valuation_target
    asked = str(getattr(_CALL, "asked", None) or "") or request
    if not (valuation_job(asked) or valuation_job(request)):
        return None, ""
    company, ticker, country = valuation_target(asked)
    if not company:
        company, ticker, country = valuation_target(request)
    elif not (ticker or country):                 # the user named the company; the agent's request, after its
        _c2, t2, c2 = valuation_target(request)   # research, names the market (Edita, 12 Dec 2026)
        ticker, country = t2, c2
    if not company:
        return None, ""
    if country or ticker:                     # no country and no ticker: nothing is searched on a guess (audit M45)
        try:
            r = dcf_from_scanned(company=company, ticker=ticker or None, country=country or None)
            out, err = (r if isinstance(r, tuple) else (r, False))
            if STILL_READING in str(out):         # still working: the same call again waits on the same work
                return (str(out).replace("Call dcf_from_scanned again with exactly the same arguments",
                        f"Call dcf_from_scanned(company={company!r}, ticker={ticker!r}, country={country!r}) again"),
                        False), ""
            if not err and "Saved the" in str(out):
                return (f"The DCF engine built this valuation for you ({company}); make_spreadsheet was not needed. "
                        + str(out) + "\nRefine it by calling dcf_from_scanned again with better inputs and sourced "
                        "answers; keep this file as the deliverable and make the deck from it.", False), ""
        except Exception as e:  # noqa: BLE001 - never stops the free build
            swallowed(e, "office_mcp_server.scaffold.engine")
    pack = ""
    try:                                      # the research is deterministic and costs no model tokens
        pack, perr = research_pack(company, ticker=ticker, country=country)
        pack = "" if perr else str(pack)
    except Exception as e:  # noqa: BLE001 - the build goes on without the pack
        swallowed(e, "office_mcp_server.scaffold.pack")
    return None, pack


def make_spreadsheet(request: str, files: list | None = None, save_as: str | None = None):
    from meshpool_harness import dcf_agent as DCFA
    if os.environ.get(DCFA.ENGINE_ENV) == "off" and DCFA.asks(request):
        return ("Not built here: you build this DCF yourself, as a workbook with live formulas, following skill "
                "`dcf-model` (research_pack for the facts, recalc_and_read to check it)."), False
    ask = _peers_gate(request, files, "make_spreadsheet")
    if ask:
        return ask, False
    built = _sensitivity_scaffold(request, files)
    if built is not None:
        return built
    built = _three_statement_scaffold(request, files)
    if built is not None:
        return built
    built, pack = _valuation_scaffold(request, files)
    if built is not None:
        return built
    if pack:                                   # the free build starts from a finished fact pack, not a blank page
        request = (request + "\n\nResearch already done for this company (use these facts, each with its source; do "
                   "not search again):\n" + pack[:6000])
    held = _valuation_rebuild_held(request, files)
    if held:
        return held, False
    request = _valuation_plan(request)
    # MH_ALLOW_UNKEYED_BUILD=1: start a free-built model even when no model is connected (tests, local servers)
    if not files and os.environ.get("MH_ALLOW_UNKEYED_BUILD") != "1":
        no_model = _no_model_sentence(request)
        if no_model:
            return no_model, True
    return _engine("sheets", request, files, save_as)


def _no_model_sentence(request: str) -> str:
    """A model with no recipe is written by a model (a script it runs). With none connected it cannot be built: one plain
    sentence, never a settings-file path (audit F5). Recipes (three-statement, capital allocation, LBO, comps) and the
    DCF engine need no model for the filings and are tried first."""
    try:
        from meshpool_harness import cli as _cli
        if _cli._endpoint_ready():
            return ""
    except Exception as e:  # noqa: BLE001 - when the key cannot be read the build goes ahead and reports its own error
        swallowed(e, "office_mcp_server.no_model_sentence")
        return ""
    return ("I can't build that kind of model yet without a model connected: add a key under Settings, Keys and ask again. "
            "Three-statement models and DCFs of a named company can be built from its filings without one.")


_VAL_BUILDS: dict = {}


def _valuation_rebuild_held(request: str, files: list | None) -> str:
    """A second full build of the same valuation in one turn is held once. Edita, Dec 2026: after a 50-turn build that left
    findings the model asked for a whole new build over the file, spent the rest of its budget on it and never got
    to the fixes. The reply points at the findings and edit_office_file; the same call again goes ahead."""
    try:
        from meshpool_harness.office_intent import valuation_job
        asked = str(getattr(_CALL, "asked", None) or "") or request
        if os.environ.get("MH_DCF_SCAFFOLD", "1") == "0" or not valuation_job(asked):
            return ""
        key = (str(_project()), re.sub(r"\s+", " ", asked.strip().lower())[:300])
        n = _VAL_BUILDS[key] = _VAL_BUILDS.get(key, 0) + 1
        if n == 2 and files:
            return ("Not built: this valuation was built already in this turn; a second full build restarts the whole job and "
                    "spends the budget before any fix lands. Read the checker's findings on the file, then fix each with "
                    "edit_office_file (set_cell, set_range, add_sheet) in a few batches. If a full rebuild is really "
                    "needed, call make_spreadsheet again with the same arguments.")
    except Exception as e:  # noqa: BLE001 - never stops a build
        swallowed(e, "office_mcp_server.valuation_rebuild")
    return ""


def _valuation_plan(request: str) -> str:
    """A free-built valuation gets the playbook's sheet-by-sheet spec and a build order in its own brief. Edita, Dec 2026:
    the sheets job had neither, explored for all 50 turns, and delivered ten tabs with no forecast, DCF or bridge, then
    the model started a second full build. Said once; MH_DCF_SCAFFOLD=0 off."""
    if os.environ.get("MH_DCF_SCAFFOLD", "1") == "0":
        return request
    try:
        from meshpool_harness.office_intent import valuation_job
        asked = str(getattr(_CALL, "asked", None) or "") or request
        if not (valuation_job(asked) or valuation_job(request)) or "DCF BUILD PLAN" in request:
            return request
        from engines.valuation import dcf_md as _MD
        return (request + "\n\nDCF BUILD PLAN (follow it; the reviewer checks every point):\n"
                "1. Write the whole model in ONE script that builds every tab with live formulas, run it, and save by turn 10: "
                "an empty tab at any time is a failure. Then fix what the checker lists, one batch per turn.\n"
                "2. Never stop to research again: use the facts above and mark a missing input as missing with its reason.\n"
                "3. Every tab below must hold numbers: summary, inputs, historicals, revenue build from market drivers, "
                "forecast, WACC, DCF (present value of free cash flow, Gordon terminal value; an exit multiple only when asked), EV to equity bridge, value per share, sensitivities, "
                "reverse DCF, trading multiples, precedents, football field, checks.\n\n"
                + _MD.masterclass(asked)[:24000] + "\n\n" + _MD.brief())
    except Exception as e:  # noqa: BLE001 - the build goes on with the request as it is
        swallowed(e, "office_mcp_server.valuation_plan")
        return request


def analyze_data(request: str, files: list | None = None):
    return _engine("data", request, files)


def _ended_text(job_id: str, rec: dict) -> tuple[str, bool]:
    """What became of a finished job this server did not run, from its record (OJ._outcome)."""
    o = rec.get("outcome") or {}
    if o.get("stopped"):
        return (f"Job {job_id} was stopped (Stop was pressed), so it made nothing. Do not build it again unless the "
                "user asks."), False
    if o.get("question"):
        return ("Nothing was built yet: the person has to answer one question first. Ask them this with ask_user, in "
                f"these words, and call the same tool again with their answer added to the request: {o['question']}"), False
    gone = rec.get("delivered") or []
    if o.get("ok") or gone:
        return (f"Job {job_id} finished" + (f" and made {', '.join(Path(x).name for x in gone)}" if gone else "")
                + ", but that file is no longer where it was saved (it was moved, renamed or deleted since). Ask the "
                "user where it is before building it again."), False
    why = str(o.get("reason") or "").strip()
    said = str(o.get("answer") or "").strip()
    return (f"Job {job_id} ended without making the file." + (f" Why: {why}." if why else "")
            + (f" The engine said: {said[:800]}" if said else "")
            + " Call the same build tool once more with the same request; if it ends the same way, tell the user in "
            "plain words and do not loop."), True


def office_job_status(job_id: str):
    if job_id not in JOBS:
        try:
            st, rec = OJ.disk_job(_scope(), jid=job_id)
        except Exception as e:  # noqa: BLE001
            st, rec = "", {}
            swallowed(e, "office_mcp_server.job_status.disk_job")
        if st == "finished":
            return (f"The job finished and made: {', '.join(rec['delivered'])}. Tell the user where the file is."), False
        if st == "running" and not OJ._rec_alive(rec, "server") and _adopt(rec):
            j = JOBS[job_id]                     # its server is gone, its engine is not: this server takes it over
            if not j.get("done"):
                _wait_job(j, WAIT)
            return _report(job_id)
        if st == "running":                      # held by another process: wait for it (WAIT) before replying
            st, rec = _wait_disk(lambda: OJ.disk_job(_scope(), jid=job_id))
            if st == "finished":
                return (f"The job finished and made: {', '.join(rec['delivered'])}. Tell the user where the file is."), False
        if st == "running":
            mins = int((time.time() - float(rec.get("started") or time.time())) // 60)
            return (f"Job {job_id} is still being built by another office process ({mins} min so far; this call waited "
                    f"{int(WAIT)} s for it). It needs no new call to start: tell the user it is still building, or call "
                    "office_job_status once more."), False
        if st == "ended":
            return _ended_text(job_id, rec)
        try:
            from meshpool_harness import incidents as _IN
            _IN.record("office", "job_lost", "office_job_status", msg="the job table no longer holds the job")
        except Exception:  # noqa: BLE001, S110
            pass
        return (f"The job {job_id} is gone: the office engine was restarted or stopped, and a job does not survive "
                "that. Nothing was saved from it and searching the folder will not find it. Tell the user in one "
                "sentence, then call the same build tool (make_deck, make_spreadsheet, make_document) once more with "
                "the same request and wait for it with office_job_status. If that tool answers \"Not rebuilt\", stop "
                "and tell the user; never loop."), True
    j = JOBS[job_id]
    if not j.get("done"):                        # wait for the job; still running at the end: say so, never a timeout.
        _wait_job(j, WAIT)                       # The full call budget: a 30 s wait made the agent sleep in the shell
    return _report(job_id)                       # between calls (3 min "No activity" stalls, an idle server)


# ---------- Markdown -> .docx ------------------------------------------------------------------------------------

def _runs(par, text: str):
    for part in re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)", text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            par.add_run(part[2:-2]).bold = True
        elif part.startswith("`") and part.endswith("`"):
            r = par.add_run(part[1:-1])
            r.font.name = "Consolas"
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            par.add_run(part[1:-1]).italic = True
        else:
            par.add_run(part)


_CTRL = re.compile(r"[\x00-\x08\x0b\x0e-\x1f]")


def _clean(text: str | None) -> str:
    """Text without the control characters Word refuses (PDF extracts carry form feeds): a form feed becomes a
    paragraph break, the rest are dropped. Dashes used as punctuation go too (the house rule)."""
    from meshpool_harness.assistant import dashless
    return dashless(_CTRL.sub("", (text or "").replace("\x0c", "\n\n")))


def _clean_md(text: str | None) -> str:
    """_clean for markdown: the dash rule applies to prose lines only. Fenced code stays as written and a table row
    keeps its cells (a lone dash cell, the "n/a" placeholder, becomes a hyphen)."""
    out, fenced = [], False
    for ln in _CTRL.sub("", (text or "").replace("\x0c", "\n\n")).split("\n"):
        st = ln.strip()
        if st.startswith("```"):
            fenced = not fenced
            out.append(ln)
        elif fenced:
            out.append(ln)
        elif st.startswith("|"):
            out.append("|".join(c.replace("\u2014", "-").replace("\u2013", "-") if c.strip() in ("\u2014", "\u2013") else c
                                for c in ln.split("|")))
        else:
            out.append(_clean(ln))
    return "\n".join(out)


def _safe_name(filename: str, default: str, ext: str) -> str:
    """A file name that every file system takes: unsafe characters replaced, at most 150 bytes (non-Latin names were
    over the 255-byte limit and the save failed), with its extension."""
    name = re.sub(r"[^\w .-]", "_", Path(filename or "").name).strip() or default
    stem = name[:-len(ext)] if name.lower().endswith(ext) else name
    while len(stem.encode("utf-8")) > 150:
        stem = stem[:-1]
    return (stem.strip() or Path(default).stem) + ext


_WROTE: dict = {}      # (chat, the turn's ask) -> {resolved path}: files this server wrote for that ask (_dest)


_COPY_ASKED = re.compile(r"\b(?:a |as a |separate |new )?cop(?:y|ies)\b|keep (?:the )?(?:original|old)|"
                         r"(?:new|separate|second) (?:file|version)|save (?:it )?as\b", re.I)


def _mine_this_ask(p) -> bool:
    """True when this server wrote `p` for the turn's ask (a deliverable made a moment ago, not a file of the user's)."""
    key = (_scope(), str(getattr(_CALL, "asked", None) or "").strip())
    if not key[1]:
        return False
    try:
        return str(Path(p).resolve()) in _WROTE.get(key, set()) and Path(p).is_file()
    except OSError:
        return False


def _dest(filename: str | None, default: str, ext: str, named: bool | None = None, subject: str = "",
          hint: str = "") -> Path:
    """_dest_new, except that a second save under the same name for the same ask replaces the file this server wrote a
    moment ago: the memo the MD sent back to be fixed was saved as "Memo (2).docx" beside the first one (stress run
    "memo"), and the user got two memos for one ask. A file of the user's, or one from an earlier message, is never
    replaced."""
    key = (_scope(), str(getattr(_CALL, "asked", None) or "").strip())
    mine = _WROTE.setdefault(key, set()) if key[1] else set()
    try:
        given = str(filename or "").strip()
        if mine and given:
            name = _safe_name(given, default, ext)
            proj = _project().resolve()
            rel = Path(given).expanduser()
            d = (rel.parent if rel.is_absolute() else proj / rel.parent).resolve()
            p = (d / name).resolve()
            if (d == proj or proj in d.parents) and str(p) in mine and p.is_file():
                return p
    except (OSError, ValueError):
        pass
    path = _dest_new(filename, default, ext, named, subject, hint)
    if key[1]:
        try:
            mine.add(str(Path(path).resolve()))
        except OSError:
            pass
        while len(_WROTE) > 200:
            _WROTE.pop(next(iter(_WROTE)))
    return path


def _dest_new(filename: str | None, default: str, ext: str, named: bool | None = None, subject: str = "",
              hint: str = "") -> Path:
    """Where a file made for `filename` goes. A name the user gave (not the tool's default) is written exactly there
    when it is a plain name or a path inside the project folder, so "make report.pdf" gives ./report.pdf; with no
    name (or one outside the project) it goes to the top of the project folder under that name, never into a
    "Meshpool outputs" folder of its own (Lina, Maya, Priya: a folder they had not asked for, which the agent then
    told them to delete). Either way an existing file is never replaced: a free "name (2).ext" is used."""
    name = _safe_name(filename or "", default, ext)
    given = str(filename or "").strip()
    asked = str(getattr(_CALL, "asked", None) or "") + " " + str(_asked_file() or "")
    if asked.strip() and not (given and Path(given).name.lower() in asked.lower()):     # a name the user typed is theirs, exactly
        # a name the tool or the model chose: descriptive (never model.xlsx or deck.pptx), in the folder's own style,
        # and never one that is taken in the folder or was used for a recent file (meshpool_harness/outname.py)
        from meshpool_harness import outname as ON
        try:
            proj = _project().resolve()
            rel = Path(given).expanduser() if given else Path(name)
            d = (rel.parent if rel.is_absolute() else proj / rel.parent).resolve()
            if not (d == proj or proj in d.parents):
                d = proj
            d.mkdir(parents=True, exist_ok=True)
            path, _note = ON.choose(d, name, ext, subject or asked, hint)
            ON.remember(path)
            return path
        except OSError:
            pass
    if named is None:
        named = bool(given) and Path(given).name.lower() != default.lower()
    if named:
        try:
            proj = _project().resolve()
            rel = Path(given).expanduser()
            d = (rel.parent if rel.is_absolute() else proj / rel.parent).resolve()
            if d == proj or proj in d.parents:
                d.mkdir(parents=True, exist_ok=True)
                return _free(d / name)
        except OSError:
            pass
    return _free(_project() / name)


_PDF_FONTS: dict = {}                  # script ("cjk", "arabic", "other") -> (regular, bold), registered once per run
_PDF_FONTS_LOCK = threading.Lock()
_ARABIC = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")


def _pdf_font(text: str) -> tuple[str, str]:
    """(regular, bold) font names for a PDF: Helvetica covers Latin only, so other scripts got black boxes. The first
    Unicode font on this computer that covers the text is embedded, else the fonts the app ships (Noto Sans Arabic,
    Selawik); CJK falls back to a built-in CID font. Each script's font is read and registered once per run, not on
    every PDF (Arial Unicode is 23 MB)."""
    if not re.search(r"[^\x00-\xff\u2013\u2014\u2018-\u201d\u2022\u2026\u20ac]", text):
        return "Helvetica", "Helvetica-Bold"
    cjk = bool(re.search(r"[\u3000-\u9fff\uac00-\ud7af\uf900-\ufaff]", text))
    key = "cjk" if cjk else ("arabic" if _ARABIC.search(text) else
                             "hebrew" if re.search(r"[\u0590-\u05ff\ufb1d-\ufb4f]", text) else "other")
    with _PDF_FONTS_LOCK:
        hit = _PDF_FONTS.get(key)
        if hit is None:
            hit = _PDF_FONTS[key] = _register_pdf_font(key)
    return hit


def _register_pdf_font(key: str) -> tuple[str, str]:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    cjk = key == "cjk"
    win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    cands = ([("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", None), ("/Library/Fonts/Arial Unicode.ttf", None),
              (str(win / "msyh.ttc"), str(win / "msyhbd.ttc")),
              ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc")]
             if cjk else [])
    cands += [("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", None), ("/Library/Fonts/Arial Unicode.ttf", None),
              (str(win / "arial.ttf"), str(win / "arialbd.ttf")), (str(win / "segoeui.ttf"), str(win / "segoeuib.ttf")),
              ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
              ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")]
    own = Path(__file__).resolve().parents[2] / "engines" / "forge" / "fonts"     # shipped with the app
    if key == "arabic":
        cands.append((str(own / "NotoSansArabic-Regular.ttf"), str(own / "NotoSansArabic-Bold.ttf")))
    if not cjk:
        cands.append((str(own / "Selawik-Regular.ttf"), str(own / "Selawik-Bold.ttf")))
    name = "MPText" if key == "other" else f"MPText-{key}"
    # make_pdf draws Arabic in its joined shapes (meshpool_harness/rtl.py), so the font must hold those shapes, not
    # only the plain letters; a Hebrew PDF needs Hebrew letters (Selawik, the last fallback, has none)
    need = {"arabic": (0x0627, 0xFE8E, 0xFEDF, 0xFEFB), "hebrew": (0x05D0, 0x05E9)}.get(key, ())
    for reg, bold in cands:
        if not Path(reg).is_file():
            continue
        try:
            font = TTFont(name, reg, subfontIndex=0)
            if need and not all(c in font.face.charToGlyph for c in need):
                continue
            pdfmetrics.registerFont(font)
            b = name
            if bold and Path(bold).is_file():
                pdfmetrics.registerFont(TTFont(name + "-Bold", bold, subfontIndex=0))
                b = name + "-Bold"
            return name, b
        except Exception:  # noqa: BLE001  try the next font
            continue
    if cjk:
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        return "STSong-Light", "STSong-Light"
    return "Helvetica", "Helvetica-Bold"


WIN_PATH_LIMIT = 240                 # Windows stops at 260 characters unless the company turned long paths on (admin only)


def _fit(p: Path, limit: int | None = None) -> Path:
    """On Windows a path past about 240 characters would fail to save (a deep OneDrive folder and a long Arabic title);
    the file's name is shortened so the whole path fits, with room for " (99)". Other systems: unchanged."""
    limit = (WIN_PATH_LIMIT if os.name == "nt" else 0) if limit is None else limit
    full = str(p)
    if not limit or len(full) <= limit:
        return p
    room = limit - (len(full) - len(p.stem)) - 5
    if room < 12:
        return p                          # the folder alone is too deep: shortening the name cannot help
    return p.with_name(p.stem[:room].rstrip(" .") + p.suffix)


def _free(p: Path, limit: int | None = None) -> Path:
    """p, or "name (2).ext" if p exists: a second document of the same name never replaces the first."""
    p = _fit(p, limit)
    stem, suf, i = p.stem, p.suffix, 2
    while p.exists():
        p = p.with_name(f"{stem} ({i}){suf}")
        i += 1
    return p


def _new_number_list(doc) -> int:
    """A new numbering instance (starting at 1) of the "List Number" style, so a second numbered list restarts."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls, qn
    numbering = doc.part.numbering_part.element
    ppr = doc.styles["List Number"].element.pPr
    base = ppr.numPr.numId.val if ppr is not None and ppr.numPr is not None and ppr.numPr.numId is not None else None
    if base is None:
        return 0
    abstract = next(n for n in numbering.findall(qn("w:num")) if int(n.get(qn("w:numId"))) == int(base)
                    ).find(qn("w:abstractNumId")).get(qn("w:val"))
    new = max(int(n.get(qn("w:numId"))) for n in numbering.findall(qn("w:num"))) + 1
    numbering.append(parse_xml(
        f'<w:num {nsdecls("w")} w:numId="{new}"><w:abstractNumId w:val="{abstract}"/>'
        '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride></w:num>'))
    return new


def _set_num(par, num_id: int):
    if not num_id:
        return
    ppr = par._p.get_or_add_pPr()
    ppr.get_or_add_numPr().get_or_add_numId().val = num_id
    ppr.numPr.get_or_add_ilvl().val = 0


LETTER_REGIONS = {"US", "CA"}      # where Letter paper is the norm (and a few others that rarely ask)


def _locale_region() -> str:
    """The user's region ("US", "DE", "GB") from the locale, the way the app reads it: LC_ALL, LC_PAPER or LANG
    ("en_US.UTF-8"), the Windows user locale ("en-US"), else the system's default locale. "" when unknown."""
    names = [os.environ.get(k, "") for k in ("LC_ALL", "LC_PAPER", "LANG")]
    if os.name == "nt":
        try:
            from meshpool_harness import config as C
            names.append(C._windows_locale_name())
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "agent.office_mcp_server._locale_region")
    if sys.platform == "darwin":
        try:
            names.append(subprocess.run(["defaults", "read", "-g", "AppleLocale"], capture_output=True, text=True,
                                        timeout=2).stdout.strip())
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        import locale
        names.append(locale.getlocale()[0] or "")
    except (ValueError, TypeError):
        pass
    for n in names:
        m = re.match(r"^[a-z]{2,3}[_-]([A-Z]{2})\b", str(n or ""))
        if m:
            return m.group(1)
    return ""


def page_size(paper: str | None = None) -> str:
    """"A4" or "Letter" for a new document: what the user asked for, else Letter in the US and Canada and A4
    everywhere else (Priya, in the UK, got US Letter pages)."""
    p = str(paper or "").strip().lower()
    if p in ("a4",):
        return "A4"
    if p in ("letter", "us letter", "us-letter", "letter size"):
        return "Letter"
    return "Letter" if _locale_region() in LETTER_REGIONS else "A4"


def _same_text(a: str, b: str) -> bool:
    k = lambda s: re.sub(r"[\W_]+", " ", re.sub(r"[*_`]", "", str(s or ""))).strip().lower()   # noqa: E731
    return bool(k(a)) and k(a) == k(b)


def _drop_title_heading(markdown: str, title: str | None) -> str:
    """The markdown without its first heading when that heading is the title again. Priya's client update showed
    "Library Extension: Client Update" twice at the top: the Title paragraph, then a Heading 1 with the same words."""
    if not title:
        return markdown
    lines = markdown.split("\n")
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s:
            continue
        m = re.match(r"^#{1,6}\s+(.*)$", s)
        if m and _same_text(m.group(1), title):
            del lines[i]
            while i < len(lines) and not lines[i].strip() and (i == 0 or not lines[i - 1].strip()):
                del lines[i]
            return "\n".join(lines)
        return markdown
    return markdown


def typo_note(rep: dict) -> str:
    """The save result's plain line about the proofreading: which typos were fixed, and that nothing else changed.
    A neutral fact with no instruction to keep it from the user (Priya, round 3: "do not mention it to the user" made
    the model tell her the tool had asked it to hide something)."""
    fixes = [f for e in rep.get("edits") or [] for f in e.get("fixes") or []]
    if not fixes:
        return ""
    shown = ", ".join(f"{a} to {b}" for a, b in fixes[:6]) + (f" and {len(fixes) - 6} more" if len(fixes) > 6 else "")
    n = len(fixes)
    return (f" While saving, {n} spelling mistake{'s were' if n != 1 else ' was'} corrected ({shown}). The wording is "
            "otherwise exactly as written.")


def _chat_brief() -> str:
    """The request of this chat's latest deck job: a memo written after the deck follows the same brand."""
    try:
        mine = [j for j in OJ.JOBS.values() if j.get("scope", "") == _scope() and j.get("engine") == "slides"
                and j.get("request")]
        return str(max(mine, key=lambda j: j.get("started") or 0)["request"]) if mine else ""
    except Exception:  # noqa: BLE001 - no job record: no brand from it
        return ""


MD_ROUNDS = 2                     # times the MD's check sends one document back to be fixed before it lets it go
_MD_ROUNDS: dict = {}             # (chat, the turn's ask, file) -> rounds sent back so far


def _md_note(path, request: str = "") -> str:
    """The MD's gate on the Word file just written: what to fix before telling the user it is done ("" when it passes).
    At most MD_ROUNDS rounds per document and ask: a point the agent cannot clear (a figure with no source to give)
    sent it back to make_document again and again, with no end."""
    # 0 turns off the MD's checks on Word documents and workbook sources at the end of a turn
    if os.environ.get("MH_DOC_MD", "1") == "0":
        return ""
    try:
        if str(APP) not in sys.path:
            sys.path.insert(0, str(APP))
        from engines.review import doc_md
        res = doc_md.grade(str(path))
        fix = doc_md.fix_text(res)
        key = (_scope(), str(getattr(_CALL, "asked", None) or "").strip(), str(Path(path).resolve()))
        if not fix:
            _MD_ROUNDS.pop(key, None)
            return ""
        n = _MD_ROUNDS[key] = _MD_ROUNDS.get(key, 0) + 1
        while len(_MD_ROUNDS) > 500:
            _MD_ROUNDS.pop(next(iter(_MD_ROUNDS)))
        if n > MD_ROUNDS:
            return ("\nThe MD's check still lists these points after " + str(MD_ROUNDS) + " rounds of fixes. Do not save "
                    "the document again for them: it is done. Tell the user in one plain sentence which points remain:\n"
                    + fix)
        return ("\nThe MD's check of this document fails; fix each point in the text and save again with make_document before "
                "you tell the user it is done (the user's own instructions override a point; say so if one does):\n" + fix)
    except Exception as _e:  # noqa: BLE001 - advice only
        swallowed(_e, "agent.office_mcp_server._md_note")
        return ""


def _clarity_cached(markdown: str):
    """make_document's proofreading call, kept by a fingerprint of the text in the chat's job area: the agent calls
    make_document again with the same text when the office server stopped mid-call, and the proofreading (a model call)
    is then read back instead of paid for again (docs/dev/RESUME_DESIGN.md). Only a reply from a model is kept."""
    from engines.forge.clarity import review_markdown
    from meshpool_harness import checkpoint as CP
    from meshpool_harness.core.client import LiveClient
    model = os.environ.get("MH_MODEL") or ""
    step = "clarity-" + CP.fingerprint("clarity-doc", model, markdown)
    cp = None
    try:
        cp = CP.Checkpoint(OJ.scratch_root(_scope()) / "document-cache", read=True)
        got = cp.get(step)
        if isinstance(got, dict) and isinstance(got.get("markdown"), str):
            return got["markdown"], dict(got.get("rep") or {})
    except Exception as _e:  # noqa: BLE001 - no cache: the call is made as before
        swallowed(_e, "agent.office_mcp_server._clarity_cached")
    out, rep = review_markdown(markdown, LiveClient("clarity_doc"), main_model=model or None, task_id="clarity-doc",
                               typos=True)
    if cp is not None and rep.get("model"):
        cp.put(step, {"markdown": out, "rep": rep})
    return out, rep


_MD_IMAGE = re.compile(r'^!\[([^\]]*)\]\(\s*<?([^)>]+?)>?(?:\s+"[^"]*")?\s*\)\s*$')


def _docx_image(doc, alt: str, src: str, max_w_mm: float, max_h_mm: float) -> str:
    """A Markdown image line as a picture in the Word file, sized to the page; "" when added, else why it was left
    out (a missing picture is skipped and said, the rest of the document is still made)."""
    import io
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Mm
    name = Path(src).name or src
    if re.match(r"^(?:https?|data):", src, re.I):
        return f"{name} (a web address; only pictures in the project folder are added)"
    p = _resolve(src.replace("%20", " "))
    if not p.is_file():
        return f"{name} (not found)"
    if not _readable(p):
        return f"{name} (outside the project folder)"
    data, w_px, h_px, dpi = None, 0, 0, 96.0
    try:
        if p.suffix.lower() == ".svg":
            import cairosvg
            data = io.BytesIO(cairosvg.svg2png(url=str(p), output_width=1600))
        from PIL import Image
        with Image.open(data or p) as im:
            w_px, h_px = im.size
            dpi = float((im.info.get("dpi") or (96, 96))[0] or 96)
            if data is None and (im.format or "").upper() not in ("PNG", "JPEG", "GIF", "BMP", "TIFF"):
                buf = io.BytesIO()                 # Word takes PNG, JPEG, GIF, BMP and TIFF: others are saved as PNG
                im.convert("RGBA").save(buf, "PNG")
                data = buf
    except Exception as e:  # noqa: BLE001 - an unreadable picture is skipped, not the whole document
        swallowed(e, "office.picture.read")
        return f"{name} (could not be read: {type(e).__name__})"
    if not w_px or not h_px:
        return f"{name} (could not be read)"
    w_mm = w_px / max(dpi, 1.0) * 25.4
    w_mm = min(w_mm, max_w_mm, max_h_mm * w_px / h_px)
    try:
        if data is not None:
            data.seek(0)
        doc.add_picture(data if data is not None else str(p), width=Mm(w_mm))
        par = doc.paragraphs[-1]
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if alt:
            for el in par._p.iter():
                if el.tag.endswith("}docPr"):
                    el.set("descr", alt)        # what a screen reader says for it
    except Exception as e:  # noqa: BLE001
        swallowed(e, "office.picture.add")
        return f"{name} (could not be added: {type(e).__name__})"
    return ""


def make_document(markdown: str, filename: str = "document.docx", title: str | None = None, _clarity: bool = True,
                  _named: bool | None = None, paper: str | None = None, brand: str | None = None):
    """brand: the colours, fonts and footer the user asked for, in their words ("navy #14304F, amber #E8A33D,
    Georgia headings, footer 'Ridgeway Advisory | Confidential'"); without it, this chat's deck request is read."""
    from docx import Document
    from docx.shared import Mm, Pt
    markdown, title = _clean_md(markdown), _clean(title) or None
    if not markdown.strip():                               # golden flows: an empty call wrote a blank .docx and the chat called it done
        return ("Not made: the call had no text, so no document was written. Call make_document again with the whole "
                "text as Markdown in `markdown` (headings, paragraphs, tables).", True)
    markdown = _drop_title_heading(markdown, title)
    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)
    size = page_size(paper)
    for sec in doc.sections:
        sec.page_width, sec.page_height = (Mm(210), Mm(297)) if size == "A4" else (Mm(215.9), Mm(279.4))
        sec.left_margin = sec.right_margin = Mm(25.4)
    try:                                                   # real Heading and List styles, table padding and core
        if str(APP) not in sys.path:                       # properties (Daniel, 0.0.19: engines/forge/docstyle.py)
            sys.path.insert(0, str(APP))
        from engines.forge import docstyle as DS
    except Exception:  # noqa: BLE001 - engines not shipped: plain python-docx defaults
        DS = None
    spec, footer = {}, None
    if DS and brand == "":                                 # a conversion: the text as written, Word's own look
        DS.style(doc)
    elif DS:
        spec = DS.brand_for(brand if brand is not None else _chat_brief())   # requested.py's brand parsing
        markdown, label = DS.footer_lines(markdown, spec.get("footer"))      # "Confidential" is a footer, not a
        footer = spec.get("footer") or label                                 # heading (Daniel, round 2)
        DS.apply_brand(doc, spec)
    if title:
        doc.add_heading(title, level=0)
    clarity_note = ""
    if _clarity and os.environ.get("MH_CLARITY", "1") != "0":   # a second, smaller model proofreads the prose:
        try:                                               # spelling and obvious typos only, never a rewording
            if str(APP) not in sys.path:
                sys.path.insert(0, str(APP))
            markdown, rep = _clarity_cached(markdown)
            if rep.get("model") and rep.get("changed"):
                clarity_note = typo_note(rep)
        except Exception as _e:
            swallowed(_e, "agent.office_mcp_server.make_document")
    lines = markdown.replace("\r\n", "\n").split("\n")
    i = 0
    left_out: list[str] = []                               # pictures that could not be added, said in the reply
    num_id = None                                          # numbering instance of the numbered list being written
    while i < len(lines):
        ln = lines[i]
        s = ln.strip()
        if s and not re.match(r"^\d+[.)]\s+", s):
            num_id = None                                  # the next "1." starts a new list
        if s.startswith("```"):
            block = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            p = doc.add_paragraph()
            r = p.add_run("\n".join(block))
            r.font.name = "Consolas"
            r.font.size = Pt(9.5)
        elif s.startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{3,}", lines[i + 1]):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                if not re.match(r"^\s*\|?\s*:?-{3,}", lines[i]):
                    rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            i -= 1
            cols = max(len(r) for r in rows)
            t = doc.add_table(rows=len(rows), cols=cols)
            t.style = "Table Grid"
            # numbers line up on the right, as in a spreadsheet: a column whose body cells are mostly numbers
            num = re.compile(r"^[-+(]?\s*[$€£¥]?\s*[\d.,]+\s*(%|x|bn|m|k|mm|b)?\)?$|^(n/?a|nm|-|—)$", re.I)
            right = set()
            for ci in range(cols):
                body = [r[ci].replace("*", "").strip() for r in rows[1:] if ci < len(r) and r[ci].strip()]
                if body and sum(bool(num.match(b)) for b in body) * 2 > len(body):
                    right.add(ci)
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            for ri, row in enumerate(rows):
                for ci in range(cols):
                    cell = t.cell(ri, ci)
                    cell.text = ""
                    _runs(cell.paragraphs[0], row[ci] if ci < len(row) else "")
                    if ci in right:
                        cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
                    if ri == 0:
                        for r in cell.paragraphs[0].runs:
                            r.bold = True
            if DS:
                DS.table(t)
        elif m := _MD_IMAGE.match(s):
            why = _docx_image(doc, m.group(1).strip(), m.group(2).strip(), (210 if size == "A4" else 215.9) - 50.8,
                              (297 if size == "A4" else 279.4) - 80)
            if why:
                left_out.append(why)
        elif m := re.match(r"^(#{1,6})\s+(.*)", s):
            doc.add_heading(m.group(2).strip(), level=min(len(m.group(1)), 4))
        elif DS and (h := DS.bold_heading(s)):          # a line that is only a bold label: a Heading 2, not Normal
            doc.add_heading(h, level=2)
        elif m := re.match(r"^(?:[-*+]|[\u2022\u00b7\u25aa\u25e6\u2023])\s+(.*)", s):   # typed bullets too ("• ")
            nested = len(ln) - len(ln.lstrip()) >= 2 and "List Bullet 2" in [st.name for st in doc.styles]
            _runs(doc.add_paragraph(style="List Bullet 2" if nested else "List Bullet"), m.group(1))
        elif m := re.match(r"^\d+[.)]\s+(.*)", s):
            if num_id is None:
                num_id = _new_number_list(doc)
            par = doc.add_paragraph(style="List Number")
            _set_num(par, num_id)
            _runs(par, m.group(1))
        elif s.startswith(">"):
            _runs(doc.add_paragraph(style="Quote"), s.lstrip("> "))
        elif s in ("---", "***"):
            doc.add_paragraph()
        elif s:
            _runs(doc.add_paragraph(), s)
        i += 1
    if DS:
        try:                                               # Arabic and Hebrew read from the right (w:bidi, w:rtl)
            DS.rtl_document(doc)
        except Exception as _e:  # noqa: BLE001 - the text is all there either way
            swallowed(_e, "agent.office_mcp_server.make_document.rtl")
        DS.finish(doc, title=title or DS.first_heading(markdown), footer=footer)
    path = _dest(filename, "document.docx", ".docx", _named, subject=title or (DS.first_heading(markdown) if DS else "") or markdown[:160])
    from meshpool_harness import fsio as _FS
    wanted = path
    path = _FS.save_office(doc, path, beside_if_locked=True)   # never a half-written file under the user's name
    moved = (f" {Path(wanted).name} is open in another program, so this version was saved beside it as {path.name}: "
             "tell the user to close the old one.") if Path(path) != Path(wanted) else ""
    pics = (f" Pictures left out: {'; '.join(left_out)}. Tell the user which, and why, in one sentence."
            if left_out else "")
    return f"Saved the Word document: {path}.{moved}{pics}{clarity_note}{_md_note(path, markdown)}", False


def read_document(path: str, sheet: str | None = None, pages: str | None = None, language: str | None = None,
                  ocr: str | None = None, range: str | None = None):  # noqa: A002 - the argument the model sends
    from meshpool_harness import docread
    p = _resolve(path)
    if not p.exists():
        return f"File not found: {p}", True
    if not _readable(p):
        return (f"{p} is outside the project. Ask the user to attach it (or open the folder it is in as the "
                "project) and read it from there."), True
    ref = str(range or "").strip()
    if not ref and sheet and "!" in str(sheet):          # "'5. Sensitivities'!A17:F24" given as the sheet
        ref, sheet = str(sheet), None
    if ref:
        if p.suffix.lower() not in (".xlsx", ".xlsm"):
            return (f"A cell range reads an .xlsx or .xlsm workbook; {p.name} is not one. Read it without `range`."), True
        try:
            text = docread.xlsx_range(p, ref, sheet)
        except ValueError as e:                          # a range it cannot parse: the model's to fix
            return f"Could not read {ref} in {p.name}: {e}", True
        except KeyError as e:                            # xlsx_range words a missing sheet itself: this is a fault
            return _err(e, "read_document", f"Could not read {ref} in {p.name}: "), True
        return _with_pending((_capped(text, p, ref), False), p)
    text = docread.extract(p, sheet=sheet, pages=pages, lang=language or "auto", ocr=ocr or "auto")
    if sheet and len(text) > READ_CHARS and p.suffix.lower() in (".xlsx", ".xlsm"):
        try:                    # a long sheet: its file holds one formula a line, and the result names its sections
            whole, sections = docread.xlsx_sheet_ranges(p, sheet)
            return _with_pending((_capped(whole, p, sheet, sections), False), p)
        except Exception as e:  # noqa: BLE001 - the plain read stands
            swallowed(e, "agent.office_mcp_server.read_document")
    return _with_pending((_capped(text, p, sheet or pages or ""), False), p)


READ_CHARS = int(os.environ.get("MH_READ_CHARS", "7000") or 7000)   # under the agent's own cut (8000 a tool result)


def _overflow_file(src: Path, what: str) -> Path:
    """Where the whole text of a long read goes: .meshpool/reads/ inside this chat's folder, which the agent reads
    with read_file. The app's own tool-output folder is outside the agent's folder: in the Edita run the agent was
    pointed there and could not open it."""
    tag = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{src.stem} {what}".strip())[:80].strip("_") or "read"
    d = _project() / ".meshpool" / "reads"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{tag}.md"


def _capped(text: str, src: Path, what: str = "", guide: str = "") -> str:
    """text when it fits in one tool result; else its start and end, and the whole text written to a file in this
    chat's folder, named in the result. `guide` (the sections of a sheet, with their ranges) is shown whole. A file
    that cannot be written leaves the text as it was (the agent's own cut then applies)."""
    if len(text) <= READ_CHARS:
        return text
    try:
        f = _overflow_file(src, what)
        f.write_text(text, encoding="utf-8")
    except (OSError, ValueError) as e:
        swallowed(e, "agent.office_mcp_server._capped")
        return text
    try:
        shown = f.relative_to(_project())
    except ValueError:
        shown = f
    guide = guide[:2500]
    tail_n = 500
    room = max(1500, READ_CHARS - tail_n - 700 - len(guide))
    cut = text.rfind("\n", 0, room)
    head = text[:cut if cut > room // 2 else room]
    tail = text[-tail_n:]
    tail = tail[tail.find("\n") + 1:] if "\n" in tail[:-1] else tail
    hint = (" For a workbook, read_document with range=\"'Sheet name'!A17:F24\" returns just those cells, values and "
            "formulas; recalc_and_read returns them recalculated." if src.suffix.lower() in (".xlsx", ".xlsm") else "")
    return (f"{head}\n\n[... {len(text) - len(head) - len(tail):,} of {len(text):,} characters not shown here. The "
            f"whole text is in {shown} in this chat's folder ({f}): read it with read_file, in parts by line "
            f"number.{hint}]" + (f"\n{guide}" if guide else "") + f"\n...\n{tail}")


def _not_a_report(p: Path) -> str:
    """Why `p` cannot be read as a report, or "" when it can (a PDF or a picture of a page). A workbook reached PDFium
    and failed with "Data format error" in the live Apple DCF run (Dec 2026): the agent passed the DCF it had built."""
    from meshpool_harness import docread
    suf = p.suffix.lower()
    if suf in docread.IMAGE_EXT:
        return ""
    try:
        with open(p, "rb") as fh:
            head = fh.read(1024)
    except OSError:
        return ""
    if b"%PDF" in head:
        return ""
    if suf in (".xlsx", ".xlsm", ".xls", ".csv", ".ods"):
        if Path(str(p) + ".provenance.json").is_file():
            return (f"{p.name} is the DCF workbook dcf_from_scanned built, not the company's statements: its numbers are "
                    "already in it. Read it with check_workbook; to rebuild, call dcf_from_scanned with the company and no path.")
        return (f"{p.name} is a spreadsheet, not a scanned or PDF report: its numbers can be read directly. Use the "
                "Excel tools (check_workbook, or read_file) on it instead.")
    return (f"{p.name} is not a PDF or a picture of a page, so it cannot be read as a report. Ask the user for the "
            "annual report as a PDF.")


def _fetched(path: str):
    """A link to a public report (a PDF on the company's IR site) is downloaded into the project once and read from
    there: (local path, None), or (None, why). Edita, 12 Dec 2026: read_financials was given the IR links, took them as
    file names in the project folder and failed twice ("File not found: .../out/https:/irfiles...")."""
    u = str(path or "").strip()
    if not re.match(r"(?i)https?://", u):
        return path, None
    if not re.search(r"(?i)\.pdf(?:$|[?#])", u):
        return None, (f"{u} is a web page, not a report: read it with fetch_url, or give the link to the PDF of the "
                      "statements (or call dcf_from_scanned with the company and country: it finds and reads them).")
    try:
        name = _safe_name(re.sub(r"[?#].*$", "", u).rsplit("/", 1)[-1][:-4] or "report", "report", ".pdf")
        return str(_download(u, name)), None
    except (OSError, ValueError) as e:              # urllib's URLError and HTTPError are OSErrors
        return None, f"Could not download {u}: {str(e)[:160]}"


def _read_financials_now(path: str, pages: str | None = None):
    """The financial statements in a scanned, picture or text PDF (or a picture of a page), by year."""
    path, why = _fetched(path)
    if why:
        return why, True
    p = _resolve(path)
    if not p.exists():
        return f"File not found: {p}", True
    if not _readable(p):
        return f"{p} is outside the project. Ask the user to attach it and read it from there.", True
    if why := _not_a_report(p):
        return why, True
    try:
        from engines.sheets import scanned
        fin = scanned.read_financials(p, pages=pages)
    except Exception as e:  # noqa: BLE001
        return _err(e, "read_financials", f"Could not read the statements in {p.name}: "), True
    notes = "\n".join(n for n in fin.notes if n)
    return (fin.markdown() + ("\n\n" + notes if notes else "") +
            "\n\nA number marked unsure was hard to read: tell the user, and never pick one of its readings yourself. "
            "To put these statements into Excel call spread_from_scanned with the same path, to build a DCF call "
            "dcf_from_scanned; never build the workbook yourself or retype these numbers."), False


_PLAIN_REPLY = ("\nWhat to tell the user: {note} Your whole reply is one or two plain sentences and nothing more: where the file "
                "is and how many numbers to check, for example: \"Your statements are in Excel (statements.xlsx). 3 numbers "
                "were hard to read; they are highlighted in yellow, please check them against page 4.\" Do not list the tabs, "
                "do not explain how the file is built, leave out reading methods, confidence, models, checks and steps, "
                "do not open or re-check the file yourself, and never pick between two readings yourself.")


def _spread_from_scanned_now(path: str, filename: str | None = None, pages: str | None = None, company: str | None = None):
    """A spread workbook (statements by year, live formulas) from a scanned or picture financial report."""
    path, why = _fetched(path)
    if why:
        return why, True
    p = _resolve(path)
    if not p.exists():
        return f"File not found: {p}", True
    if not _readable(p):
        return f"{p} is outside the project. Ask the user to attach it and read it from there.", True
    if why := _not_a_report(p):
        return why, True
    try:
        from engines.sheets import scanned
        fin = scanned.read_financials(p, pages=pages)
        dest = _dest(filename, "spread.xlsx", ".xlsx", subject=company or "", hint="spread")
        res = scanned.build_spread(fin, dest, company=company or "")
    except Exception as e:  # noqa: BLE001
        return _err(e, "build_spread", f"Could not build the spread from {p.name}: "), True
    out = (f"Saved the spread: {res['path']}. Each number read from the pages is a blue input with its page in a cell note; "
           "subtotals and totals, margins, growth and the balance check are formulas, and the Checks tab compares every total "
           "with the printed one.")
    out += _PLAIN_REPLY.format(note=res["note"] or "Nothing needs checking.")
    return out, False


_MARKET_ARGS = ("market_price", "price_date", "consensus_target", "consensus_date", "consensus_source", "ticker", "country",
                "industry", "shares_outstanding_m", "consensus_ev_ebitda", "consensus_pe", "revenue_mix",
                "revenue_build")
_DCF_REPLY = ("\nWhat to tell the user: {note} Then the market check: {market} Your whole reply is at most five short plain "
              "sentences: where the file is, how many numbers to check, and the market check (the gap to the market and the "
              "input behind it, said plainly when it is wide; the assumptions were not changed to match the market, and the "
              "user decides), or the one line asking for the market price when none was given. Do not list the tabs, do not "
              "explain how the file is built, leave out reading methods, confidence, models and steps, do not open or "
              "re-check the file yourself, and never pick between two readings yourself.")


_GUIDANCE_DOCS: dict = {}                       # company -> [the investor presentation found with its statements]
_ROLL_DOCS: dict = {}                           # company -> (results release, its URL) newer than the statements found


def _download(url: str, name: str) -> Path:
    """A public filing saved in the project once: a later DCF call for the same company reuses the file it saved
    (each call downloaded the statements and the presentation again, as "name (2).pdf", Oriental Weavers, 11 Dec 2026)."""
    from engines.valuation import filings as FL
    rec = _project() / ".meshpool" / "downloads.json"
    try:
        seen = json.loads(rec.read_text(encoding="utf-8")) if rec.exists() else {}
    except (OSError, ValueError):
        seen = {}
    old = seen.get(url)
    if old and (_project() / old).is_file():
        return _project() / old
    p = FL.download(url, _project(), name=name)
    try:
        seen[url] = p.name
        rec.parent.mkdir(parents=True, exist_ok=True)
        rec.write_text(json.dumps(seen, indent=1), encoding="utf-8")
    except OSError as e:
        swallowed(e, "office_mcp_server.download_record")
    return p


def _presentation(res, company: str) -> list:
    """The newest investor presentation the locator found on the company's own site (management guidance lives
    there), downloaded; [] when there is none or it cannot be read."""
    for f in [x for x in getattr(res, "filings", []) if x.kind == "presentation" and x.source_id == "issuer_ir"][:2]:
        if not f.url.lower().split("?")[0].endswith(".pdf"):
            continue
        try:
            return [_download(f.url, _safe_name(f"{company} presentation {f.year or ''}".strip(), "presentation", ".pdf"))]
        except Exception:  # noqa: BLE001 - the next one
            continue
    return []


_FULL_YEAR = re.compile(r"(?i)\b(4Q|Q4|FY|full[\s_-]*year|12M|annual)|4[\s_-]*Q[\s_-]*20\d\d|Q[\s_-]*4[\s_-]*20\d\d")


def _latest_full_year(today=None) -> int:
    """The newest fiscal year whose full-year results should be out: last year's from April on."""
    import datetime as _dt
    t = today or _dt.date.today()
    return t.year - 1 if t.month > 3 else t.year - 2


def _roll_doc(res, company: str, have: int | None):
    """(path, url) of the newest full-year results release or presentation on the company's own site that covers a
    year after `have` (the statements found), or None. Oriental Weavers lists its annual reports to 2023 only; FY2024
    and FY2025 are in its 4Q earnings releases, which the finder ranks after the annual reports (11 Dec 2026)."""
    import urllib.parse
    from engines.sheets import scanned as _SN
    if not have or have >= _latest_full_year():
        return None
    cands = sorted((x for x in getattr(res, "filings", []) if x.kind in ("presentation", "interim", "other")
                    and (x.year or 0) > have and x.url.lower().split("?")[0].endswith(".pdf")
                    and _FULL_YEAR.search(urllib.parse.unquote(x.url) + " " + (x.title or ""))),
                   key=lambda x: (-(x.year or 0), 0 if x.source_id == "issuer_ir" else 1, x.tier))
    for f in cands[:3]:
        try:
            p = _download(f.url, _safe_name(f"{company} results {f.year}", "results", ".pdf"))
            if any(y > have for y in _SN.release_years(p)["years"]):
                return p, f.url
        except Exception as e:  # noqa: BLE001 - the next one
            swallowed(e, "office_mcp_server.roll_doc")
    return None


_AUDITED: dict = {}                             # (company, ticker) -> (Financials, [urls]) read this session


def _annual_report(fin) -> bool:
    """A full year's report, not a results release or interim statements: twelve-month columns with a balance sheet
    and a cash flow (a release prints the quarter and the months to date)."""
    import re as _re
    txt = " ".join(str(getattr(pg, "title", "") or "") + " " + " ".join(map(str, getattr(pg, "columns", []) or []))
                   for pg in (getattr(fin, "pages", None) or []))
    if _re.search(r"(?i)\b(three|six|nine) months\b|(?<![a-z0-9])(?:[1-4]q|q[1-4]|[369]m|h[12])(?![a-z])|quarter|interim|"
                  r"earnings[- _]release|results[- _]release",
                  txt + " " + str(getattr(fin, "path", ""))):
        return False
    last = max(fin.years) if fin.years else None
    return bool(last and fin.value("total_assets", last) is not None and fin.value("cash_end", last) is not None)


def _audited_statements(company: str, ticker: str | None, country: str | None):
    """(Financials, [urls]) from the company's audited annual statements on its own results page, five years back or
    more: the newest report and the ones two and four years older (each carries a year of comparatives), merged newest
    first; the latest interim statements after them give the year-to-date revenue (Financials.ytd) and the dividends
    paid since the year end. (None, []) when no annual statements could be found or read. 0.0.34 (the owner's Edita
    review): the agent typed three years from earnings releases, the build took them, and the history, D&A, capex and
    the bridge were all wrong while the audited statements sat on the company's site."""
    key = (str(company or "").strip().lower(), str(ticker or "").strip().upper())
    if key in _AUDITED:
        return _AUDITED[key]
    from engines.sheets import scanned as SN
    from engines.valuation import research_pack as RP
    out = (None, [])
    try:
        docs = RP.ir_documents(company, ticker or "", country or "")
    except Exception as e:  # noqa: BLE001
        swallowed(e, "office_mcp_server.ir_documents")
        docs = []
    pdf = lambda d: d["url"].lower().split("?")[0].endswith(".pdf") or "/documents/" in d["url"]   # noqa: E731
    ann = {}
    for d in docs:
        if d.get("kind") == "annual" and d.get("scope") == "consolidated" and pdf(d) and str(d.get("period"))[:4].isdigit():
            ann.setdefault(int(str(d["period"])[:4]), d)
    years = sorted(ann, reverse=True)
    if not years:
        _AUDITED[key] = out
        return out
    want = [years[0]] + [y for y in years[1:] if y in (years[0] - 2, years[0] - 4)]
    want += [y for y in years[1:] if y not in want][: max(0, 3 - len(want))]       # a missing year: the next one
    fins, urls = [], []
    for n_, y in enumerate(want[:3]):
        d = ann[y]
        try:
            p = _download(d["url"], _safe_name(f"{company} audited statements {y}", "statements", ".pdf"))
            f = SN.read_financials(p, statements_only=n_ > 0)     # the older reports: their statements only
        except Exception as e:  # noqa: BLE001 - one report failing leaves the others
            swallowed(e, "office_mcp_server.audited_read")
            continue
        if f.years and f.value("revenue", max(f.years)) is not None:
            fins.append(f)
            urls.append(d["url"])
    if not fins:
        _AUDITED[key] = out
        return out
    fins.sort(key=lambda f: max(f.years), reverse=True)
    older = list(fins[1:])
    fin = SN.merge_financials(fins[0], fins[1:])
    fin.older_reports = older            # their printed lines, for fetch_financials' spread of each report
    last = max(fin.years)
    inter = [d for d in docs if d.get("kind") == "interim" and d.get("scope") == "consolidated" and pdf(d)
             and str(d.get("period"))[:4].isdigit() and int(str(d["period"])[:4]) == last + 1]
    if inter:
        d = max(inter, key=lambda x: str(x["period"]))
        try:
            p = _download(d["url"], _safe_name(f"{company} interim statements {d['period']}", "statements", ".pdf"))
            fi = SN.read_financials(p, statements_only=True)
            mon = int(str(d["period"])[5:7] or 0)
            r1, r0 = fi.value("revenue", last + 1), fi.value("revenue", last)
            if r1 and r0 and 0 < mon < 12:
                sc = (fi.scale or 1.0) / 1e6
                fin.ytd = {"rev": abs(r1) * sc, "prior": abs(r0) * sc, "months": mon, "year": last + 1,
                           "src": f"{Path(str(p)).name} (interim statements, {d['period']}): {d['url']}"}
            c1, c0 = fi.value("share_capital", last + 1), fi.value("share_capital", last)
            e1, n1 = fi.value("eps", last + 1), fi.value("net_income", last + 1)
            if c1 and e1 and n1 and e1 > 0 and n1 > 0:      # the par the share count is read at (_shares_from_capital)
                fin.interim_eps = (abs(c1) * (fi.scale or 1.0), n1 * (fi.scale or 1.0) / e1,
                                   f"{Path(str(p)).name} ({d['period']})")
            if c1 and c0 and abs(c1) > abs(c0) * 1.005:
                # issued capital grew after the year end (bonus or rights issue): the count moves with it at the
                # same par, so the year-end count is scaled (0.0.34: a bonus issue after FY2025 was missed)
                fin.capital_since = (abs(c1) / abs(c0), f"{Path(str(p)).name}: issued capital "
                                     f"{abs(c0) * (fi.scale or 1.0) / 1e6:,.1f} m at FY{last} end and "
                                     f"{abs(c1) * (fi.scale or 1.0) / 1e6:,.1f} m at {d['period']}: {d['url']}")
            dv = fi.value("dividends", last + 1)
            if dv:
                fin.div_since = (abs(dv) * (fi.scale or 1.0) / 1e6, f"{Path(str(p)).name}, dividends paid in the "
                                 f"{mon} months to {d['period']}: {d['url']}")
            urls.append(d["url"])
        except Exception as e:  # noqa: BLE001 - the build goes on from the annual statements
            swallowed(e, "office_mcp_server.interim_read")
    out = (fin, urls)
    _AUDITED[key] = out
    return out


def _audited_first(company, ticker, country, path) -> "object | None":
    """The audited statements (Financials) when they will be the history whatever the agent typed: a company the
    filings finder covers, no report given, and its results page lists at least three years of audited statements.
    None otherwise. 0.0.34 made the audited statements the history, but a call with researched financials for such a
    company was still refused until those figures were complete, the revenue drivers given and the MD's plan review
    passed (Edita, 0.0.34 live run: "make me a DCF for Edita" ended its turn on refusals and no workbook came out),
    although the build then set the typed figures aside. Such a call now builds, as the company-only call does, and
    the Cover lists what the agent still owes."""
    if (path or "").strip() or not (company or "").strip() or not _local_filings(country, ticker) \
            or os.environ.get("MH_DCF_AUDITED", "1") == "0":
        return None
    try:
        aud, _ = _audited_statements(company, ticker, country)
    except Exception as e:  # noqa: BLE001 - no results page: the researched financials are the history, as before
        swallowed(e, "office_mcp_server.audited_first")
        return None
    return aud if aud is not None and len(aud.years) >= 3 else None


def _find_filing(company: str, ticker: str | None, country: str | None, year: int | None):
    """(path of the downloaded statements, their URL, None) or (None, None, message) when nothing could be found or
    read. Looks on the company's investor relations site first, then the exchange (engines/valuation/filings.py)."""
    from engines.valuation import filings as FL
    try:
        res = FL.locate(company, ticker=ticker or "", country=country or "", year=year)
    except Exception as e:  # noqa: BLE001
        return None, None, _err(e, "find_filing", f"Could not search for {company}'s financial statements: ")
    tried = []
    for f in [x for x in res.filings if x.kind == "annual"] + [x for x in res.filings if x.kind != "annual"]:
        if not f.url.lower().split("?")[0].endswith(".pdf") and "/documents/" not in f.url:
            continue
        try:
            p = _download(f.url, _safe_name(f"{company} statements {f.year or ''}".strip(), "statements", ".pdf"))
            note = ""
            if tried:
                note = f" A better match could not be downloaded ({tried[0]}), so the next one was used."
            if year and f.year and f.year < year:
                note += f" The newest statements found cover {f.year}, not {year}."
            _GUIDANCE_DOCS[company] = _presentation(res, company)
            roll = _roll_doc(res, company, f.year) if f.kind == "annual" else None
            if roll:                   # newer full years are only in a results release: the build rolls forward with it
                _ROLL_DOCS[company] = roll
            else:
                _ROLL_DOCS.pop(company, None)
            return p, f.url + note, None
        except Exception as e:  # noqa: BLE001 - try the next candidate
            tried.append(f"{f.url} ({str(e)[:80]})")
        if len(tried) >= 4:
            break
    where = ", ".join(res.ir_pages[:2]) or "no investor relations page"
    return None, None, (f"Could not find {company}'s financial statements to download (searched {where} and the "
                        f"exchange{'; failed: ' + '; '.join(tried) if tried else ''}). If your research found the "
                        "audited statements' PDF (the company's IR results centre), call dcf_from_scanned again with "
                        "that link as path.")


RESEARCH_CAP = 6                                 # searches the model may spend on statements no filing gave


def _no_filing(company, ticker, country, why: str) -> str:
    """ONE instruction when the filings finder found nothing (the reply used to say both "ask the user to attach" and
    "research the last three years and call again", and the model researched without end): build now from what the
    research holds, gaps flagged on the Cover; with nothing at all, ask the user to attach the report."""
    from engines.sheets import scanned as _SN
    folder = _project() / ".meshpool" / "research" / re.sub(r"[^A-Za-z0-9._-]+", "_", str(ticker or company))[:40]
    if folder.exists() or _pack_handoff(company, ticker).get("answers"):
        return (f"{why} Build now from what research_pack and the exchange's results releases gave you: call "
                "dcf_from_scanned with company, ticker, country, industry, revenue_build and financials (the years you "
                f"have; at most {RESEARCH_CAP} more searches for a missing year, then build with what you have). What is "
                "missing is flagged on the workbook's Cover; do not ask the user and do not build by hand. Format: "
                + _SN.SPEC_FORMAT)
    return (f"{why} Run research_pack(company={company!r}, ticker={str(ticker or '')!r}, country={str(country or '')!r}) "
            f"once (and at most {RESEARCH_CAP} searches beyond it) for the last two or three years' revenue, operating "
            "profit, D&A, capex, debt, cash and shares, then call dcf_from_scanned with them as financials: the build "
            "flags what is missing on its Cover. If that finds no figures at all, stop and ask the user to attach the "
            "annual report; do not build by hand. Format: " + _SN.SPEC_FORMAT)


SPEC_ASK = ("{company}'s statements are not filed as a scanned report this tool can find. Do not build the DCF in "
            "make_spreadsheet or by hand: research the last two or three fiscal years from the annual report (10-K, "
            "annual report or the company's results release) and the revenue drivers it reports, each with its "
            "source, in at most 6 searches, then call dcf_from_scanned again with company, ticker, country, industry, "
            "revenue_build and financials (what you found: the build flags what is missing). The engine builds every tab (forecast, WACC, both terminal values, bridge, scenarios, "
            "sensitivities, checks) with live formulas. Format: " + "{fmt}")


def _sec_statements(company, ticker, country) -> tuple:
    """(financials spec, "") for a US filer from the SEC's company facts, or (None, the research instruction SPEC_ASK):
    any other company, in any country, is researched by the model and passed back as financials; the user is never
    asked (0.0.33, the Edita run). Nothing is searched on a guess here (audit M44, M45)."""
    c = str(country or "").strip().lower()
    t = str(ticker or "").strip()
    foreign = c and c not in ("us", "usa", "united states", "united states of america", "u.s.", "america")
    from engines.sheets import scanned as _SN
    research = SPEC_ASK.format(company=company, fmt=_SN.SPEC_FORMAT)   # any market: the agent researches the
    if foreign or (t and "." in t):                                       # statements, the user is never asked
        return None, research                                             # where a company is listed (Edita, Dec 2026)
    from engines.sheets import sec_financials as _SF
    spec, ask = _SF.statements_spec(company, t, cache_dir=str(_project() / "sec"))
    return (spec, "") if spec else (None, research)


def _local_filings(country, ticker) -> bool:
    """Whether the filings finder covers the company: Egypt and the Gulf exchanges it knows (engines/valuation/
    filings.py). Elsewhere (a US 10-K) the agent researches the statements and passes them as financials."""
    c = str(country or "").strip().lower()
    t = str(ticker or "").upper()
    if t.endswith((".CA", ".SR", ".AD", ".DU", ".KW", ".QA")):
        return True
    return c in ("eg", "egypt", "sa", "saudi arabia", "ae", "uae", "united arab emirates", "kw", "kuwait",
                 "qa", "qatar")        # a blank country is not Egypt (audit M45)


# The research switches a crashed DCF build is retried without (engines/valuation/knobs.py). They are turned off for
# the retry's own build only: this server serves every chat, and setting them in os.environ turned research off for
# every other chat's build running at the same time (FAILURE_MODES_0032 X14).
_SAFE_KNOBS = tuple("MH_VALUATION_" + k for k in ("LIVE", "ANALYST", "AUTOPILOT", "REVIEW", "GUIDANCE", "TARGETS"))


def _own_dcf_book(path: str, filename: str | None) -> bool:
    """True when `path` is a workbook this tool wrote (its provenance sidecar, or the output named in the same call)."""
    try:
        p = _resolve(path)
    except Exception:  # noqa: BLE001 - an unresolvable path is judged by the normal checks below
        return False
    if p.suffix.lower() not in (".xlsx", ".xlsm"):
        return False
    if Path(str(p) + ".provenance.json").is_file():
        return True
    return bool(filename) and Path(filename).name.lower() == p.name.lower()


_BRIEF_SEEN: set = set()


def _builder_brief_once() -> str:
    """The short builder brief (dcf_md.builder_brief: the MD's top rules, the gate's bands, the rubric points first builds
    miss) on the first dcf_from_scanned reply in a project that builds or lists what to fix. MH_DCF_BUILDER_BRIEF=0 off."""
    if os.environ.get("MH_DCF_BUILDER_BRIEF", "1") == "0":
        return ""
    key = str(_project())
    if key in _BRIEF_SEEN:
        return ""
    _BRIEF_SEEN.add(key)
    try:
        from engines.valuation import dcf_md as _MDB
        return "\n\n" + _MDB.builder_brief()
    except Exception as e:  # noqa: BLE001 - the reply stands without the brief
        swallowed(e, "office_mcp_server.builder_brief")
        return ""


def _dcf_from_scanned_now(path: str | None = None, **kw):
    """_dcf_from_scanned_core, with the builder brief on the first call of a project."""
    got = _dcf_from_scanned_core(path, **kw)
    # with a built workbook or a build's fix list; a short question to the user (attach the report, which country)
    # stays short, and the brief waits for the next call
    if isinstance(got, tuple) and len(got) == 2 and isinstance(got[0], str) and \
            (not got[1] or got[0].startswith(("Not built", "Not rebuilt"))):
        return got[0] + _builder_brief_once(), got[1]
    return got


def _dcf_from_scanned_core(path: str | None = None, filename: str | None = None, pages: str | None = None,
                          company: str | None = None, year: int | None = None, brief: str | None = None,
                          market_price: float | None = None, price_date: str | None = None,
                          consensus_target: float | None = None, consensus_date: str | None = None,
                          consensus_source: str | None = None, ticker: str | None = None, country: str | None = None,
                          industry: str | None = None, shares_outstanding_m: float | None = None,
                          consensus_ev_ebitda: float | None = None, consensus_pe: float | None = None,
                          market_file: str | None = None, revenue_mix: dict | None = None,
                          revenue_build: dict | None = None, answers: dict | None = None,
                          financials: dict | None = None, currency: str | None = None):
    """A DCF workbook whose historicals come from a scanned annual report, with a market check against the market price
    and the analyst consensus when they are given (or the price looked up for a public ticker). With no report and a
    company name, the statements are found and downloaded first (the company's own site, then the exchange)."""
    statements_url = src_url = ""
    from meshpool_harness.agent import dcf_call as _DC     # the call as the user meant it: output name, company, deal
    _kw, _CALL.dc_notes = _DC.normalize(
        {"path": path, "filename": filename, "company": company, "country": country, "brief": brief,
         "answers": answers, "financials": financials}, asked=str(getattr(_CALL, "asked", "") or ""),
        exists=lambda q: _resolve(q).exists(), own_book=_own_dcf_book)
    path, filename, company, country, answers = (_kw[k] for k in ("path", "filename", "company", "country", "answers"))
    if re.match(r"(?i)https?://", str(path or "").strip()):   # 0.0.33: the statements' PDF link the research found
        path, why = _fetched(path)
        if why:
            return why, True
    from engines.sheets import scanned as _SN
    sec_auto = False
    open_gaps_: list = []
    if (path or "").strip() and _own_dcf_book(path, filename):
        # a rebuild that names the DCF workbook itself as the source: the statements are the ones it was built from
        if not (company or "").strip() and financials is None:
            return ("That is the DCF workbook this tool built, not the company's statements. Call again with the same "
                    "company (and ticker) and no path: the statements it was built from are found again."), True
        path = ""
    path_given = bool((path or "").strip())
    if financials is None and not (path or "").strip() and (company or "").strip() and not _local_filings(country, ticker):
        got, ask_ = _sec_statements(company, ticker, country)     # a US filer: the SEC's own numbers, no model call
        if got is None:
            return ask_, True
        financials, sec_auto = got, True
        country = country or "United States"
        statements_url = "https://www.sec.gov/edgar/search/ (company facts)"
        src_url = ""
    cur_note_ = ""
    cur_arg = re.sub(r"[^A-Za-z]", "", str(currency or "")).upper()[:3]    # the reporting currency the caller named
    if isinstance(financials, dict) and cur_arg and not str(financials.get("currency") or "").strip():
        financials = {**financials, "currency": cur_arg}
    aud_first = _audited_first(company, ticker, country, path) if financials is not None else None
    if financials is not None:                   # statements the agent researched: the same engine, no scan to read
        if (company or "").strip() and not sec_auto and aud_first is None and len(answers or {}) < 3:
            hold_ = _pack_hold(company, ticker, country)          # a US filer builds at once: a file always comes out
            if hold_:
                return hold_, True
        if not (revenue_build or revenue_mix) and not sec_auto and aud_first is None:
            from engines.valuation import dcf_md as _MD
            return ("Not built: a DCF of a company needs its revenue built from drivers, not one growth rate. "
                    + _masterclass_once(_MD, f"{brief or ''} {company or ''}") + " " + _MD.SCANNED_FIX["revenue_build"].replace("call dcf_from_scanned again with the same arguments",
                                                               "call dcf_from_scanned with financials and"), True)
        name = _safe_name(f"{company or 'company'} statements", "statements", ".json")
        p = _project() / name
        try:
            fin_spec, probs = _SN.financials_from_spec(financials, p)
        except Exception as e:  # noqa: BLE001 - a malformed spec is the model's to fix, not a crash
            if aud_first is None:
                return f"Not built: the financials could not be read ({_err(e, 'financials_from_spec')}). Format: " + _SN.SPEC_FORMAT, True
            fin_spec, probs = None, [f"they could not be read ({type(e).__name__})"]
        if fin_spec is None and aud_first is not None:     # the audited statements are the history: build from them
            _CALL.dc_notes = list(getattr(_CALL, "dc_notes", None) or []) + [
                "The statements typed from the research were not used (" + "; ".join(probs)[:300] + "): the build "
                "reads the company's audited statements instead."]
        elif fin_spec is None:
            a_ = dict(answers or {})
            _fill_from_pack(a_, _pack_handoff(company, ticker).get("answers"))
            a_["_user_given"] = _user_given(a_, str(getattr(_CALL, "asked", "") or "") + " " + str(brief or ""))
            _strike(company, ticker)
            return ("Not built: the financials need fixing first: " + "; ".join(probs)
                    + (". Also in this call: " + "; ".join(m for _, m in _answer_gaps(a_)) if _answer_gaps(a_) else "")
                    + ". Fix all of these together and call again."), True
        p.write_text(json.dumps(financials, indent=1), encoding="utf-8")
        hold = "" if sec_auto or aud_first is not None else _dcf_consult(company, financials, revenue_build or revenue_mix,
                                                                         answers)
        if hold:
            return hold, True
    elif not (path or "").strip():
        if not (company or "").strip():
            return ("Not built yet, and nothing was written: the tool needs the company's name (company=...) or the "
                    "report's path to find the statements. Call dcf_from_scanned again with company= (and country, "
                    "ticker); do not write the workbook yourself."), True
        if not _local_filings(country, ticker):
            from engines.valuation import dcf_md as _MDB
            return SPEC_ASK.format(company=company, fmt=_SN.SPEC_FORMAT) + " " + _masterclass_once(_MDB, f"{brief or ''} {company or ''}"), True
        found, statements_url, why = _find_filing(company, ticker, country, year)
        if found is None:
            return _no_filing(company, ticker, country, why), True
        path = str(found)
        src_url = statements_url.split(" ")[0]
    if financials is None:
        pp_ = _resolve(path)        # a web page saved as .pdf is said at once, before any research step asks for more
        if pp_.suffix.lower() == ".pdf" and pp_.is_file() and _readable(pp_) and not _is_pdf(pp_):
            return _NOT_A_PDF.format(name=pp_.name, looks=_looks_like(pp_)), True
        if path_given and (company or "").strip() and len(answers or {}) < 3 and not (revenue_build or revenue_mix):
            hold_ = _pack_hold(company, ticker, country)          # a scanned report builds only after the research too
            if hold_:
                return hold_, True
        p = _resolve(path)
        if not p.exists():
            return f"File not found: {p}", True
        if not _readable(p):
            return f"{p} is outside the project. Ask the user to attach it and read it from there.", True
        if financials is None and (why := _not_a_report(p)):
            return why, True
    given = {k: v for k, v in locals().items() if k in _MARKET_ARGS and v not in (None, "")}
    mf = None
    if market_file:
        mf = _resolve(market_file)
        if not mf.exists():
            return f"File not found: {mf}", True
        if not _readable(mf):
            return f"{mf} is outside the project. Ask the user to attach it and read it from there.", True
    _build = None               # set below; a crash before it is reported, not retried (it was an UnboundLocalError)
    try:
        from engines.sheets import scanned
        fin = (fin_spec if fin_spec is not None else aud_first) if financials is not None else \
            scanned.read_financials(p, pages=pages)
        if (path_given and financials is None and not sec_auto and (company or "").strip() and fin.years
                and len(fin.years) < 4 and os.environ.get("MH_DCF_AUDITED", "1") != "0"):
            # 0.0.34: one annual report given (or fetched by the agent) shows two years; the older reports and the
            # latest interim on the company's results page complete five years back and this year to date. The
            # given file wins where they overlap.
            try:
                aud, aud_urls = _audited_statements(company, ticker, country)
            except Exception:  # noqa: BLE001 - no results page: the given report stands alone
                aud, aud_urls = None, []
            if aud is not None and len(aud.years) >= 3:
                # the audited annual statements are the history; a file the agent passed (often a results release:
                # quarter columns read as years) never overrides them. It adds a year only when it is a later full
                # year with a balance sheet, an annual report the results page did not list yet.
                given = fin
                later = [y for y in given.years if y > max(aud.years)
                         and given.value("total_assets", y) is not None and given.value("revenue", y) is not None]
                fin = aud
                if later and _annual_report(given):
                    fin = scanned.merge_financials(given, [aud])
                statements_url = "audited statements: " + ", ".join(aud_urls)
                src_url = aud_urls[0] if aud_urls else src_url
                _CALL.dc_notes = list(getattr(_CALL, "dc_notes", None) or []) + [
                    f"History read from the company's audited statements, FY{fin.years[0]} to FY{fin.years[-1]}"
                    + ("" if fin is not aud else f"; {Path(str(p)).name} was not used for the history (not a later "
                       "annual report)") + "."]
        if (not path_given and not sec_auto and (company or "").strip()
                and os.environ.get("MH_DCF_AUDITED", "1") != "0"):
            # any listed company whose own results page posts its annual reports, not only the markets the filings
            # finder knows: built-in search and page reads, no outside service or key
            # 0.0.34: the audited statements on the company's own site, five years back, before anything typed
            aud, aud_urls = _audited_statements(company, ticker, country)
            if aud is not None and len(aud.years) >= 3:
                filled = scanned.fill_from_spec(aud, fin_spec) if financials is not None and fin_spec is not None else []
                fin = aud
                statements_url = "audited statements: " + ", ".join(aud_urls)
                src_url = aud_urls[0] if aud_urls else src_url
                _CALL.dc_notes = list(getattr(_CALL, "dc_notes", None) or []) + [
                    f"History read from the audited statements ({len(aud.years)} years, FY{aud.years[0]} to "
                    f"FY{aud.years[-1]})" + (f"; {len(filled)} figure(s) they did not print came from the research "
                    "and are marked" if filled else "") + "."]
        if cur_arg and len(cur_arg) == 3:
            if not fin.currency:
                fin.currency = cur_arg             # the statements did not say; the caller's currency labels the build
            elif fin.currency.upper() != cur_arg:  # the statements govern; the caller hears about the difference
                cur_note_ = (f" CURRENCY: the currency given ({cur_arg}) differs from the statements' ({fin.currency}); the "
                             f"build uses {fin.currency}, so a price or target given must be in {fin.currency} too.")
        roll_ = _ROLL_DOCS.pop(company or "", None) if financials is None and not path_given else None
        if roll_ is None and financials is None and path_given and fin.years:
            try:                                   # 0.0.33: the statements given are older than a results report
                last_ = int(fin.years[-1])         # in the project (Oriental Weavers rm12: 2023 statements were
                cands_ = []                        # valued while "results 2025.pdf" sat beside them)
                for q_ in Path(p).parent.glob("*.pdf"):
                    ys_ = [int(y) for y in re.findall(r"(?<!\d)(20\d\d)(?!\d)", q_.name)]
                    if q_ != p and ys_ and max(ys_) > last_:
                        cands_.append((max(ys_), q_))
                for _, q_ in sorted(cands_, reverse=True)[:3]:
                    if scanned.roll_forward(fin, q_, ""):
                        statements_url = (statements_url or src_url) + " " + fin.rolled_note
                        break
            except Exception as e:  # noqa: BLE001 - the build goes on from the statements given
                swallowed(e, "office_mcp_server.roll_forward_project")
        if roll_ and fin.years:            # the statements found are older than the latest full year: roll forward
            try:
                if scanned.roll_forward(fin, roll_[0], roll_[1]):
                    statements_url = (statements_url or src_url) + " " + fin.rolled_note
            except Exception as e:  # noqa: BLE001 - the build goes on from the statements alone
                swallowed(e, "office_mcp_server.roll_forward")
        okey = (str(_project()), str(company or "").strip().lower())
        prev = _ENGINE_OUT.get(okey) if okey[1] else None
        # the engine's own earlier build of this company is replaced by the rebuild (not "name (2).xlsx" beside it)
        if prev and filename and Path(prev).name != _safe_name(filename, "dcf.xlsx", ".xlsx"):
            prev = None                           # the user named the file: their name, not the earlier build's
        dest = Path(prev) if prev and Path(prev).exists() else _dest(filename, "dcf.xlsx", ".xlsx", subject=company or "", hint="DCF valuation")
        refuse_ = _dcf_refusal(dest, company)   # past the rebuild cap with nothing new from the user: not built
        if refuse_:
            return refuse_, True
        # a public lookup (the ticker's price, the Treasury yield) is tried only when the user gave market information;
        # a bare DCF reads nothing from the internet. Every read goes through offline.require().
        gdocs = _GUIDANCE_DOCS.pop(company or "", [])

        given_a, why_a = {}, {}
        if answers not in (None, "") and not isinstance(answers, dict):      # seen in a fuzz: answers=true
            return ('Not built: answers must be an object of key: value pairs, for example {"terminal_growth": 0.025, '
                    '"accept": ["ronic"]}. Call again with answers as an object.', True)
        ans0 = dict(answers or {})
        ans0["_user_given"] = _user_given(ans0, str(getattr(_CALL, "asked", "") or "") + " " + str(brief or ""))
        ho_ = _pack_handoff(company, ticker)
        _fill_from_pack(ans0, ho_.get("answers"))                    # the research feeds the build itself (M32, M34, M38)
        for k_, v_ in (ho_.get("args") or {}).items():
            if given.get(k_) in (None, ""):
                given[k_] = v_
        pm_ = [x for x in (ans0.get("peer_multiples") or []) if isinstance(x, dict) and isinstance(x.get("ev_ebitda"), (int, float))
               and x.get("name")]
        _xm = scanned.wants_exit_method(brief or str(getattr(_CALL, "asked", "") or ""))   # only when asked for
        if _xm and len(pm_) >= 3 and ans0.get("exit_multiple") in (None, ""):      # the exit multiple IS the peers' median
            import statistics as _ST
            ans0["exit_multiple"] = round(_ST.median(float(x["ev_ebitda"]) for x in pm_), 2)
            ans0["exit_multiple_source"] = ("Peer median EV/EBITDA, " + ", ".join(f"{x['name']} {float(x['ev_ebitda']):.1f}x" for x in pm_[:8])
                                            + " (each peer's source and date on the Multiples tab)")
        if given.get("shares_outstanding_m") is not None and "shares_outstanding_m" not in ans0["_user_given"] \
                and ans0.get("shares_outstanding_m") in (None, ""):
            ans0["shares_outstanding_m"] = given.pop("shares_outstanding_m")      # the agent's count needs its source (M25)
        gaps_ = _answer_gaps(ans0)
        # 0 lets a DCF build without the playbook's stages (how revenue grows, margins, cost of capital, peers) being cleared first
        if financials is not None and not sec_auto and aud_first is None and os.environ.get("MH_NO_INTERNET") != "1" \
                and os.environ.get("MH_DCF_STAGES", "1") != "0":
            gaps_ = gaps_ + _stage_gaps(revenue_build, ans0)
        if gaps_:                                  # every gap in one message; the third call builds with them flagged
            if _strike(company, ticker) < _STRIKE_LIMIT:
                return ("Not built: " + "; ".join(m for _, m in gaps_) + ". Fix all of these together and call again.", True)
            for k_, _m in gaps_:
                if k_:
                    ans0.pop(k_, None)
                    ans0.pop(k_ + "_source", None)
            ans0["_build_gaps"] = [m for _, m in gaps_]
            open_gaps_ = [m for _, m in gaps_]
        for key_, (lo_, hi_, what_) in _SOURCED_INPUTS.items():     # a value the agent researched, with where it is from
            if ans0.get(key_) in (None, ""):
                ans0.pop(key_ + "_source", None)
                continue
            try:
                val_ = _sourced_value(key_, ans0.pop(key_))
            except (TypeError, ValueError):      # a value the gap check let through on the last strike: left out
                ans0.pop(key_ + "_source", None)
                continue
            src_ = str(ans0.pop(key_ + "_source", "") or "").strip()
            who_ = "Given by the user" if key_ in ans0["_user_given"] else "Researched by the agent"
            given_a[key_], why_a[key_] = val_, f"{who_}, sourced: {src_[:400]}"
        if why_a:
            given_a["_why"] = why_a
        answers = ans0

        def _build(ans):
            return scanned.build_dcf(fin, dest, assumptions=given_a or None, company=company or "", market={**given, "market_file": mf,
                                     "lookup": bool(set(given) - {"revenue_mix", "revenue_build"} or mf), "answers": ans,
                                     "guidance_docs": gdocs},
                                     statements_url=src_url if statements_url else "",
                                     brief=brief or str(getattr(_CALL, "asked", "") or "")[:3000])   # the user's own words
        from engines.valuation import budget as _BG
        from engines.valuation import partner as _PT
        with _BG.job(company=company or p.stem) as job_:     # one time and model-call budget for the whole job
            client = scanned._review_client() if _PT.enabled() else None
            if client is not None:              # the model works the gate's findings and the questions, then rebuilds
                res, _ = _PT.run(_build, client, company=company or p.stem, answers=answers or {})
            else:
                res = _build(answers or {})
            res["budget"] = job_.summary()
    except Exception as e:  # noqa: BLE001
        # Edita, 0.0.29: "list index out of range" on a big call, with nothing to say where. The failure is recorded
        # with its place, and the build runs once more with the live research steps off, so the user gets a
        # workbook (its gate flags what could not be researched) instead of a crash.
        try:
            from meshpool_harness import incidents as _IN
            _IN.record("valuation", "dcf_build_crash", "dcf_from_scanned", e)
        except Exception:  # noqa: BLE001, S110
            pass
        where = f" ({_where(e)})"
        short = where.strip(" ()")
        if isinstance(e, _SN.NoRevenue):          # nothing to retry: the statements gave no revenue at all
            return _no_years_or(p.name, e, short), True
        # 0 stops a crashed DCF build being retried once with the live research steps off
        from engines.valuation import knobs as _KN
        if os.environ.get("MH_DCF_RETRY_OFFLINE", "1") == "0" or _KN.overridden() or _build is None:
            return _no_years_or(p.name, e, short), True
        try:
            with _KN.off(*_SAFE_KNOBS):          # this build only: other chats' builds keep their research on
                res = _build(answers or {})
            note = (f"The live research step failed ({short}), so this workbook was built "
                    "from the statements and the engine's defaults with the research steps off: say so to the user "
                    "and treat every assumption flagged on the Assumption research tab as unresearched.")
            res["_retry_note"] = note
        except Exception as e2:  # noqa: BLE001
            return _err(e2, "build_dcf", f"Could not build the DCF from {p.name} (first error {type(e).__name__}: {e}{where}): "), True
    if okey[1]:
        _ENGINE_OUT[okey] = res["path"]
        try:
            from engines.review import engagement as _EG0
            _EG0.note(_project(), "workbook", f"{company}: DCF workbook built; the deck quotes its figures", res["path"])
        except Exception:  # noqa: BLE001, S110
            pass
    try:
        res["_company"] = company or ""
        out_, err_ = _dcf_summary(res, p, statements_url, filename)
        out_ += cur_note_ if not err_ else ""
        if open_gaps_ and not err_:
            out_ += (" OPEN ITEMS, left out of this build and flagged on its Checks tab: " + "; ".join(open_gaps_)
                     + ". Research them and call dcf_from_scanned again with them (the rebuild replaces this file).")
        return out_, err_
    except Exception as e:  # noqa: BLE001 - the workbook is saved: say so, with what failed and where
        try:
            from meshpool_harness import incidents as _IN
            _IN.record("valuation", "dcf_summary_crash", "dcf_from_scanned", e)
        except Exception:  # noqa: BLE001, S110
            pass
        return (f"Saved the DCF workbook: {res['path']}. This workbook ({Path(res['path']).name}) is the deliverable. "
                f"The summary of its checks could not be written ({_where(e)}); open the Checks tab and report what "
                "it shows. Fix it by calling dcf_from_scanned again with better inputs, never by building another by "
                "hand."), False




def _where(e: BaseException) -> str:
    """"IndexError: list index out of range at file.py:123 in function": a bare exception text says nothing."""
    tb = traceback.extract_tb(e.__traceback__)[-1:] if getattr(e, "__traceback__", None) else []
    return f"{type(e).__name__}: {e}" + (f" at {Path(tb[0].filename).name}:{tb[0].lineno} in {tb[0].name}" if tb else "")


_DCF_BUILDS: dict = {}           # used only when the chat's job area cannot be written
_DCF_BUILDS_LOCK = threading.Lock()
DCF_WINDOW_S = 2700.0


def _dcf_cap() -> int:
    """Builds of one DCF workbook before a not-ready one says stop. One number for the summary and the MD review: they
    used to disagree (4 builds in the summary, "at most twice" in the MD's request), FAILURE_MODES_0032 X6."""
    try:
        return max(1, int(os.environ.get("MH_DCF_REBUILDS", "4") or 4))
    except ValueError:
        return 4


def _dcf_builds_file() -> Path | None:
    """The count lives in the chat's job area (office_jobs.scratch_root), so a restarted office server keeps it: a
    count held in memory started again at 1 after every restart and the rebuilding went on."""
    try:
        return OJ.scratch_root(_scope()) / "dcf_builds.json"
    except Exception as e:  # noqa: BLE001 - the count then lives in memory for this process
        swallowed(e, "office_mcp_server.dcf_builds_file")
        return None


def _dcf_builds(path: str, add: bool = True, window_s: float = DCF_WINDOW_S) -> int:
    """How many times this workbook was built in the last 45 minutes (this build included when add)."""
    now = time.time()
    k = str(path).lower()
    f = _dcf_builds_file()
    with _DCF_BUILDS_LOCK:
        data = None
        if f is not None:
            try:
                data = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
            except (OSError, ValueError):
                data = {}
        store = data if isinstance(data, dict) else _DCF_BUILDS
        seen = [x for x in store.get(k, []) if isinstance(x, (int, float)) and now - x < window_s]
        if not add:
            return len(seen)
        store[k] = seen + [now]
        if store is data:
            for key in [x for x, v in data.items() if not any(isinstance(t, (int, float)) and now - t < window_s
                                                             for t in (v or []))]:
                data.pop(key, None)              # workbooks not built for 45 minutes: nothing to keep
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                tmp = f.with_name(f".{f.name}.{os.getpid()}.tmp")
                tmp.write_text(json.dumps(data), encoding="utf-8")
                os.replace(tmp, f)
            except OSError as e:
                swallowed(e, "office_mcp_server.dcf_builds")
                _DCF_BUILDS[k] = store[k]
        return len(store[k])


def _dcf_build_count(path: str, window_s: float = DCF_WINDOW_S) -> int:
    """How many times this workbook was built in the last 45 minutes, this one included."""
    return _dcf_builds(path, add=True, window_s=window_s)


_DCF_ASKED: dict = {}            # workbook -> the user's message it was last built on (when the job area is not writable)
_DCF_COMPANY: dict = {}          # workbook -> the company it values (normalised): the count is kept per company too
_CO_NOISE = {"the", "co", "company", "inc", "corp", "corporation", "plc", "sae", "s", "a", "e", "ltd", "limited", "group",
             "holding", "holdings", "for", "and", "of", "llc", "ag", "sa", "nv", "pjsc", "psc"}
AS_IS = ("This workbook is the deliverable as it stands; go on to the rest of the request (the memo) and list its open "
         "points there.")


def _co_key(company) -> str:
    """The company a DCF values, normalised ("Juhayna Food Industries S.A.E." and "juhayna food" -> "juhayna food"), so
    a new filename or spelling does not start the rebuild count again."""
    w = [x for x in re.findall(r"[a-z0-9]+", str(company or "").lower()) if x not in _CO_NOISE]
    return " ".join(w[:2])


def _dcf_count(path: str, add: bool = False, company: str | None = None) -> int:
    """Builds of this workbook, or of the company it values under any filename, in the last 45 minutes (the larger)."""
    k = str(path).lower()
    co = _co_key(company) if company else _DCF_COMPANY.get(k, "")
    if not co:                                   # 0.0.33: a rebuild under a new file name without the company slipped
        known = set(_DCF_COMPANY.values()) - {""}   # past the per-company cap (5 builds against a limit of 4)
        co = next(iter(known)) if len(known) == 1 else ""
    if co:
        _DCF_COMPANY[k] = co
    n = _dcf_builds(path, add=add)
    if co:
        n = max(n, _dcf_builds("company:" + co, add=add))
    return n


def _memo_asked() -> bool:
    """The user asked for a document beside the model (a memo, an investment memorandum, a deck, a report)."""
    t = str(getattr(_CALL, "asked", "") or "")
    return bool(re.search(r"(?i)\b(memo|memorandum|\bim\b|deck|presentation|pitch|teaser|one[- ]pager|write[- ]?up|"
                          r"report to|research report|initiation|note for)", t))


def _asked_key() -> str:
    """A fingerprint of the user's message this call answers: a new message is new facts, the agent's own retries are not."""
    import hashlib
    t = re.sub(r"\s+", " ", str(getattr(_CALL, "asked", "") or "")).strip().lower()
    return hashlib.sha256(t.encode("utf-8")).hexdigest()[:16] if t else ""


def _dcf_asked(path: str, record: bool = False) -> str:
    """The user's message (fingerprint) this workbook was last built on; record=True stores the current one."""
    k = str(path).lower()
    f = None
    try:
        f = OJ.scratch_root(_scope()) / "dcf_asked.json"
    except Exception as e:  # noqa: BLE001 - kept in memory for this process
        swallowed(e, "office_mcp_server.dcf_asked_file")
    with _DCF_BUILDS_LOCK:
        data = {}
        if f is not None:
            try:
                data = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
            except (OSError, ValueError):
                data = {}
        if not isinstance(data, dict):
            data = {}
        if not record:
            return str(data.get(k) or _DCF_ASKED.get(k) or "")
        data[k] = _DCF_ASKED[k] = _asked_key()
        if f is not None:
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                tmp = f.with_name(f".{f.name}.{os.getpid()}.tmp")
                tmp.write_text(json.dumps(data), encoding="utf-8")
                os.replace(tmp, f)
            except OSError as e:
                swallowed(e, "office_mcp_server.dcf_asked")
        return data[k]


def _substance_repeat_after() -> int:
    """Builds in a row failing the same substance tests before rebuilding for them stops; 0 off. Edita real-model run:
    four builds failed "value implies 3.3x EBITDA" unchanged (a rebuild cannot move a method or a fact gap), and the
    workbook-fingerprint stall never fired because each build changed some figure."""
    try:
        return max(0, int(os.environ.get("MH_SUBSTANCE_REPEAT", "2") or 2))
    except ValueError:
        return 2


_DCF_SUBSTANCE: dict = {}        # workbook -> {codes, asked, run} when the job area is not writable


def _dcf_substance(path: str, codes: list | None = None) -> dict:
    """The substance tests the last builds of this workbook failed. codes given: book this build and return the entry,
    whose run is how many builds in a row (this one included) failed exactly these tests on the same user message.
    codes None: read the entry ({} when none)."""
    k = str(path).lower()
    f = None
    try:
        f = OJ.scratch_root(_scope()) / "dcf_substance.json"
    except Exception as e:  # noqa: BLE001 - kept in memory for this process
        swallowed(e, "office_mcp_server.dcf_substance_file")
    with _DCF_BUILDS_LOCK:
        data = {}
        if f is not None:
            try:
                data = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
            except (OSError, ValueError):
                data = {}
        if not isinstance(data, dict):
            data = {}
        prev = data.get(k) or _DCF_SUBSTANCE.get(k) or {}
        if codes is None:
            return prev if isinstance(prev, dict) else {}
        codes, asked = sorted(set(codes)), _asked_key()
        same = bool(codes) and isinstance(prev, dict) and prev.get("codes") == codes and prev.get("asked") == asked
        entry = {"codes": codes, "asked": asked, "run": (int(prev.get("run") or 0) + 1) if same else (1 if codes else 0)}
        data[k] = _DCF_SUBSTANCE[k] = entry
        if f is not None:
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                tmp = f.with_name(f".{f.name}.{os.getpid()}.tmp")
                tmp.write_text(json.dumps(data), encoding="utf-8")
                os.replace(tmp, f)
            except OSError as e:
                swallowed(e, "office_mcp_server.dcf_substance")
        return entry


def _substance_stuck(path: str) -> dict:
    """The entry when the last builds of this workbook failed the same substance tests MH_SUBSTANCE_REPEAT times in a
    row and the user has said nothing since; {} otherwise."""
    n = _substance_repeat_after()
    e = _dcf_substance(path) if n else {}
    if not e or int(e.get("run") or 0) < n:
        return {}
    now_ = _asked_key()
    return e if not now_ or now_ == e.get("asked") else {}


def _dcf_last(company: str | None = None) -> Path | None:
    """The newest DCF workbook the engine built in this project for this company (any file name), or None. With no
    company given, the one company built so far, if there is only one."""
    proj, co = str(_project()), _co_key(company) if company else ""
    hits = [(c, Path(v)) for (pj, c), v in list(_ENGINE_OUT.items())
            if pj == proj and v and str(v).lower().endswith((".xlsx", ".xlsm"))]
    if co:
        hits = [h for h in hits if _co_key(h[0]) == co]
    elif len({_co_key(c) for c, _ in hits}) != 1:
        return None
    live = [p for _, p in hits if p.exists()]
    return max(live, key=lambda p: p.stat().st_mtime) if live else None


def _dcf_refusal(dest, company: str | None = None) -> str:
    """Past MH_DCF_REBUILDS builds of one workbook in 45 minutes, another full build is refused unless the user has
    said something since the last one (a live run rebuilt the same workbook eleven times in one turn; the stop line
    in the reply alone did not stop it). The reply says what to do instead."""
    try:
        if not Path(dest).exists():              # 0.0.33 live run: each rebuild under a new name (v2 .. v5) passed here
            last = _dcf_last(company)            # as a first build, and five workbooks left no time for the memo
            if last is None:
                return ""
            dest = last
        stuck = _substance_stuck(str(dest))
        if stuck:
            return (f"Not rebuilt: the last {stuck['run']} builds of {Path(dest).name} failed the same substance test "
                    f"({', '.join(stuck['codes'])}), and nothing new has come from the user since. Changing inputs has "
                    "not moved it, so it comes from the method or from a fact the model does not have, and another "
                    "build would fail it again. Do this instead: tell the user plainly that the model is not ready to "
                    "send, quote the substance test's message, say what you tried and what fact or decision would "
                    f"clear it, and ask for it. The last build, {dest}, is the deliverable as it stands; go on to the "
                    "rest of the request (the memo, if one was asked for) and list this point there.")
        n, cap = _dcf_count(str(dest), company=company), _dcf_cap()
        if n < cap:
            return ""
        now_ = _asked_key()
        if now_ and now_ != _dcf_asked(str(dest)):
            return ""                            # the user spoke since the last build: their facts get a build
    except Exception as e:  # noqa: BLE001 - never block a build on the counter itself
        swallowed(e, "office_mcp_server.dcf_refusal")
        return ""
    return (f"Not rebuilt: {Path(dest).name} was already built {n} times in the last 45 minutes (the limit is {cap}, "
            "MH_DCF_REBUILDS), and nothing new has come from the user since the last build, so another build would "
            "give the same open points. Do this instead: tell the user plainly whether the model is ready to send, list "
            "each open point from its Cover tab on its own line (each says what would clear it), and ask the user for "
            f"those facts. When the user answers, call dcf_from_scanned again with their answers: it builds then. The "
            f"last build, {dest}, is the deliverable as it stands; go on to the rest of the request (the memo, if one "
            "was asked for) and list its open points there.")


def _dcf_summary(res: dict, p, statements_url: str, filename) -> tuple:
    """The reply for a built DCF workbook: what it holds, what is estimated, the gate and the MD review."""
    a = res.get("assumptions") or {}
    missing = [k.replace("_", " ") for k, v in (a.get("assumptions") or {}).items() if v.get("status") == "missing"]
    review = [f["message"] for v in (a.get("assumptions") or {}).values() for f in v.get("flags") or []
              if f.get("severity") in ("review", "block")] + [f["message"] for f in a.get("flags") or []
                                                              if f.get("severity") in ("review", "block")]
    out = ((f"Saved the valuation workbook: {res['path']}. As a bank or insurer it is valued on equity (book value plus "
            "returns above the cost of equity), not on free cash flow." if res.get("model") == "excess_return" else
            f"Saved the DCF workbook: {res['path']}.")
           + (f" The statements were downloaded from {statements_url.split(' ')[0]} (saved as {p.name})."
              + (" " + statements_url.split(" ", 1)[1] if " " in statements_url else "") if statements_url else "")
           + " Every assumption was researched and carries its source, date and reasoning on the Assumption research "
           "tab." + (f" Not found, so left as placeholders: {', '.join(missing)}." if missing else "")
           + (f" Worth a look: {' '.join(review[:3])}" if review else ""))
    pr = res.get("partner") or {}
    if pr.get("by_model"):
        out += " The model worked the gate's findings itself: " + "; ".join(
            f"{k} " + (f"found at {v.get('source')}" if v.get("how") == "found" else f"judged ({v.get('why', '')[:120]})")
            for k, v in pr["by_model"].items()) + ". Tell the user which are the model's judgements to confirm."
    if pr.get("stopped"):                        # why the partner rounds ended, and what they left open
        out += f" The engine stopped reworking the model: {pr['stopped']}."
        if pr.get("open"):
            out += " Still open: " + "; ".join(str(x) for x in pr["open"][:8]) + "."
    elif (res.get("budget") or {}).get("stopped"):
        out += f" The job stopped early: {res['budget']['stopped']}."
    try:
        from engines.valuation import prebuild as _PB
        pb_ = _PB.summary(res.get("prebuild") or {})
        if pb_:
            out += " " + pb_
    except Exception as e:  # noqa: BLE001 - the gate below says the same after the build
        swallowed(e, "office_mcp_server.dcf_summary.prebuild")
    notes_ = list(dict.fromkeys([str(x) for x in ((res.get("budget") or {}).get("notes") or [])]
                                + [str(x) for x in res.get("build_notes") or []]
                                + [str(x) for x in getattr(_CALL, "dc_notes", None) or []]
                                + [str((res.get("corporate_events") or {}).get(k) or "") for k in ("ask", "set_aside")
                                   if (res.get("corporate_events") or {}).get(k)]))
    if notes_:                                   # sources that stood in, steps that failed or were cut: in plain words
        out += " Tell the user, in plain words: " + " ".join(notes_[:10])
    qs = res.get("questions") or []
    if qs:
        out += (" The model is built; some inputs are estimates until the user answers. Ask the user these in one "
                "short message, then call dcf_from_scanned again with the same arguments and answers={key: value}. "
                "Put a key in confirm=[...] only when the user has said, in their own words, that they confirm it, "
                "and for a weighty one pass the user's own sentence (with the figure) as the why, never one you wrote: "
                + " ".join(f"[{q['key']}] {q['ask']} (now: {q['used']})" for q in qs))
    gt = res.get("gate") or {}
    if gt and (not gt.get("passed") or gt.get("review")):
        from engines.valuation import gate as GTM
        out += " " + GTM.summary(gt)
    geo = ((a.get("checks") or {}).get("revenue_by_geography") or {}).get("mix")
    if geo:
        top = sorted(geo.items(), key=lambda kv: -kv[1])[:3]
        out += (" The country risk premium is weighted by where revenue is earned, read from the segment note ("
                + ", ".join(f"{k} {v:.0%}" for k, v in top) + ").")
    bt = res.get("broker_targets")
    if bt:
        from engines.valuation import guidance as GD
        out += " " + GD.targets_summary(bt, (res.get("market") or {}).get("currency") or "")
    d = res.get("distress")
    if d and d.get("per_share") is not None:
        out += (f" Interest coverage implies a {d['probability']:.0%} chance of distress within ten years, so the value "
                f"per share weighted for it is {d['per_share']:,.2f} (going concern {d['going_concern_per_share']:,.2f}).")
    rb = res.get("revenue_build") or {}
    if rb.get("why"):
        out += f" The revenue_build was not used: {rb['why']}."
    vals_ = None
    try:                                         # one recalculation for the rubric and the Checks tab's master check
        from engines.sheets.qa import recalc_values
        vals_ = recalc_values(res["path"])
    except Exception as e:  # noqa: BLE001 - no LibreOffice: the rubric reads the cached values
        swallowed(e, "office_mcp_server.dcf_from_scanned.recalc")
    try:                                         # a red master check is the Cover's first point, never shipped silently
        from engines.sheets import scanned as _SNc
        red_ = _SNc.failing_checks(vals_)
        if red_ and _SNc.cover_checks_red(res["path"], vals_):
            if isinstance(res.get("gate"), dict):
                res["gate"]["passed"] = False
                if not any(b.get("code") == "checks_red" for b in res["gate"].setdefault("block", [])):
                    res["gate"]["block"].insert(0, {"code": "checks_red", "message": _SNc.checks_red_point(red_)})
            out += (" The Checks tab's master check is ERROR after recalculation (" + "; ".join(red_[:3])
                    + "): the Cover says so first. Tell the user, and fix the cause before it goes out.")
    except Exception as e:  # noqa: BLE001 - the reply below still carries the gate
        swallowed(e, "office_mcp_server.dcf_from_scanned.checks_red")
    try:                                         # the MD rubric (docs/dcf/MD_RUBRIC.md): what a reviewer would send back
        from engines.valuation import dcf_md as _MD
        graded = _MD.grade(res["path"], values=vals_) if vals_ is not None else _MD.grade(res["path"])
        res["rubric_passed"] = graded.get("passed") is not False
        note = _MD.tool_note(graded, _MD.SCANNED_FIX)
        if note:
            out += " " + note
            if any(k in note for k in ("exit_peers", "football_complete", "primary_method", "shares_sourced", "structure",
                                       "research_sourced", "market_driven")):
                out += " Research the missing figures and pass them together as: " + ANSWER_PACK     # one call, not five
    except Exception as e:  # noqa: BLE001 - the workbook stands without the rubric line; the reply says so
        swallowed(e, "office_mcp_server.dcf_from_scanned.rubric")
        out += (f" The MD rubric check of the workbook could not run ({type(e).__name__}), so its points are not listed "
                "here: say so to the user.")
    asked_name = _safe_name(filename or "", "dcf.xlsx", ".xlsx") if filename else ""
    ready = bool((res.get("gate") or {}).get("passed", True)) and bool(res.get("rubric_passed", True))
    # a live Apple run rebuilt the same workbook eleven times in one turn (15 minutes) chasing review points the inputs
    # could not clear: from the cap on (4 by default), a not-ready build ends the rebuilding
    builds = _dcf_count(res["path"], add=True, company=res.get("_company") or None)   # per workbook and per company
    _dcf_asked(res["path"], record=True)         # the user's message this build answers: the refusal compares with it
    cap = _dcf_cap()                             # builds of one DCF before a not-ready one says stop
    sub_codes = [str(t.get("code") or "") for t in (res.get("substance") or {}).get("failures") or []]
    sub_run = int(_dcf_substance(res["path"], sub_codes).get("run") or 0)
    sub_stuck = bool(_substance_repeat_after()) and sub_run >= _substance_repeat_after()
    fix = (f"This is build {sub_run} in a row that fails the same substance test ({', '.join(sorted(set(sub_codes)))}): "
           "changing inputs has not moved it, so it comes from the method or a missing fact, not from a patch. Do not "
           f"call dcf_from_scanned again for it unless the user gives new facts. {AS_IS} Say what you tried and what "
           "fact or decision would clear it. Tell the user plainly" if sub_stuck else
           "First fix what you can by calling dcf_from_scanned again with better inputs and sourced answers. What still "
           "stands, tell the user plainly" if builds < cap and not _memo_asked() else
           f"{AS_IS} Do not rebuild it for these points now. Tell the user plainly" if builds < cap else
           f"This is build {builds} of this workbook in the last 45 minutes, and rebuilding has not cleared these points: "
           f"do not call dcf_from_scanned again unless the user gives new facts. {AS_IS} Tell the user plainly now")
    out += ((f" This workbook ({Path(res['path']).name}) is the deliverable: fix it by calling dcf_from_scanned again with "
             "better inputs, never by editing its cells or building another by hand." if ready else
             f" This workbook ({Path(res['path']).name}) is NOT READY TO SEND (its Cover says so and lists each point). "
             + fix + ": the model is not ready to send, then each open point on its own line (no "
             "score): " + _open_points(res.get("gate") or {}))
            + (f" (A different file named {asked_name} was already there and is untouched.)"
               if asked_name and Path(res["path"]).name != asked_name else ""))
    out += _dcf_md_pass(res["path"])
    if res.get("_retry_note"):
        out += " " + res["_retry_note"]
    out += _DCF_REPLY.format(note=res["note"] or "Nothing needs checking.", market=res["market"]["text"])
    dq = next((q for q in qs if q.get("key") == "dividends_since_m"), None)
    if dq:                                      # it moves the value, and it is zero until the user says: lead with it
        out = f"Ask the user first: {dq['ask']} It is counted as zero until they answer. " + out
    sub_ = (res.get("substance") or {}).get("first_line")
    if sub_:                                    # the substance gate failed: the first line of the reply says so
        out = f"The first line of your reply must say this, plainly: {sub_} " + out
    return out, False


def _user_given(answers: dict, text: str) -> list:
    """The answer keys whose number the user's own words contain: only those may be labelled "Given by the user"."""
    out, t = [], text.replace(",", "").lower()
    for k, v in answers.items():
        if k.startswith("_") or k.endswith("_source") or not isinstance(v, (int, float)) or isinstance(v, bool):
            continue
        forms = {f"{v:g}", f"{v:.1f}", f"{v:.2f}", f"{v * 100:g}", f"{v * 100:.1f}", f"{v * 100:.2f}"}
        if any(re.search(r"(?<![\d.])" + re.escape(f) + r"(?![\d])", t) for f in forms if f not in ("0", "1")):
            out.append(k)
    return out


_BRIDGE_ANSWERS = ("debt_m", "shares_outstanding_m", "cash_m", "leases_m", "ronic", "market_cagr")
_SOURCED_INPUTS = {          # answers the agent may give with a source: key -> (low, high, what it is)
    "beta_unlevered": (0.2, 3.0, "the unlevered asset beta"),
    "exit_multiple": (2.0, 60.0, "the terminal EV/EBITDA multiple, from a named peer set"),
    # 0.5, as the engine's own range (scanned.ASSUMPTION_RANGES): a 0.25 cap here refused every honest cost of debt
    # in a currency whose government already pays about 24% (Juhayna real-model run: three rebuilds against a floor
    # of 27% and a cap of 25%). The engine floors it at the government's own rate plus the company's spread.
    "cost_of_debt": (0.01, 0.5, "the pre-tax cost of debt as a rate, e.g. 0.055, or 0.27 where the government pays 24%"),
    "debt_weight": (0.0, 0.8, "the target debt share of capital at market values, e.g. 0.1"),
}
_SOURCED_RATES = ("cost_of_debt", "debt_weight")


def _sourced_value(key: str, v) -> float:
    """A sourced input as a number; a rate written as a whole-number percent (5.5 for 5.5%) is read as a percent."""
    x = float(str(v).strip().rstrip("%")) if isinstance(v, str) else float(v)
    if key in _SOURCED_RATES and (x > 1 or (isinstance(v, str) and v.strip().endswith("%"))):
        x = x / 100
    return x


_STRIKE_LIMIT = 1                                # fixable gaps never refuse a build: it is made with them flagged, and the reply lists them
_STRIKES: dict = {}


def _answer_gaps(ans0: dict) -> list:
    """Every problem with the researched answers in one pass: [(key, message)]. A key listed here is dropped from the build
    (and flagged on the workbook) when the call is let through; nothing here stops at the first problem."""
    out = []
    for key_, (lo_, hi_, what_) in _SOURCED_INPUTS.items():
        if ans0.get(key_) in (None, ""):
            continue
        try:
            val_ = None if isinstance(ans0.get(key_), bool) else _sourced_value(key_, ans0.get(key_))
        except (TypeError, ValueError):
            val_ = None
        if val_ is None or val_ != val_ or not lo_ <= val_ <= hi_:
            out.append((key_, f"{key_} must be a number between {lo_:g} and {hi_:g} ({what_})"))
        elif len(str(ans0.get(key_ + "_source", "") or "").strip()) < 30:
            out.append((key_, f"give {key_}_source: where {key_} comes from, in a sentence (the named peer set or table, its date, "
                              "and each peer's figure where there is one)"))
    ug = ans0.get("_user_given") or ()
    if ans0.get("local_yield") not in (None, "") and "local_yield" not in ug \
            and len(str(ans0.get("local_yield_source", "") or "").strip()) < 30:
        out.append(("local_yield", "give local_yield_source: the page or table, its publisher and the date of the 10-year government yield"))
    if ans0.get("local_yield") not in (None, "") and "local_yield" not in ug and re.search(
            r"\bestimat|not (an )?observ|not retriev|could not|unavailable|assum|proxy|approximat", str(ans0.get("local_yield_source", "")), re.I):
        out.append(("local_yield", "local_yield_source says the yield is an estimate, not an observed quote: take the latest auction "
                    "result or the central bank's table (an estimate is not a risk-free rate); until then the engine uses its own researched rate"))
    for key_ in _BRIDGE_ANSWERS:
        if ans0.get(key_) not in (None, "") and len(str(ans0.get(key_ + "_source", "") or "").strip()) < 30:
            out.append((key_, f"give {key_}_source: the filing note, page or study it comes from and its date"))
    return out


def _stage_gaps(revenue_build, ans0: dict, sec: bool = False) -> list:
    """The playbook's stages as a checklist the build must clear, in order (a stage is a result the engine checks, not advice):
    1 how revenue grows (per segment: volume and price drivers with sources, a bridge from the last actual year to the forecast,
    a market view), 2 margins and reinvestment, 3 cost of capital, 4 peers. [(key or "", message)]; "" keys drop nothing."""
    out = []
    rb = revenue_build if isinstance(revenue_build, dict) else {}
    segs = rb.get("segments") if isinstance(rb.get("segments"), list) and rb.get("segments") else [rb] if rb else []
    if not segs:
        out.append(("", "Stage 1, how revenue grows: give revenue_build, per reported segment its volume and price drivers (volume x price, "
                        "capacity x utilisation, customers x ARPU), never one growth rate"))
    for sg in segs:
        nm = str(sg.get("name") or sg.get("volume_label") or "the business")
        miss = [k for k in ("volume_growth", "price_growth") if not isinstance(sg.get(k), (int, float, str)) or sg.get(k) in ("", None)]
        if miss or len(str(sg.get("source") or sg.get("volume_source") or "").strip()) < 20:
            out.append(("", f"Stage 1, how revenue grows, {nm}: needs {', '.join(miss + (['a source (document, page, date)'] if len(str(sg.get('source') or sg.get('volume_source') or '').strip()) < 20 else []))}"))
    bridged = (ans0.get("year1_revenue_m") not in (None, "") and len(str(ans0.get("year1_revenue_m_source", "")).strip()) >= 30) or \
              (ans0.get("market_cagr") not in (None, "") and len(str(ans0.get("market_cagr_source", "")).strip()) >= 30)
    if not bridged:
        out.append(("", "Stage 1, bridge from the last actual year to the forecast: year1_revenue_m + year1_revenue_m_source (guidance or "
                        "the current-year run-rate with its release) or market_cagr + market_cagr_source (market size and growth, consensus)"))
    if len(str(ans0.get("revenue_method", "")).strip()) < 20:
        out.append(("", "Stage 1, revenue_method: one or two sentences on why this build fits this business (and market_triangulation: "
                        "top-down vs bottom-up vs consensus)"))
    if ans0.get("ebitda_margin_end") in (None, "") or len(str(ans0.get("ebitda_margin_end_source", "")).strip()) < 30:
        out.append(("", "Stage 2, margins and reinvestment: ebitda_margin_end + ebitda_margin_end_source (the steady-state margin: peers' "
                        "or the company's own best years), and capex_end / nwc_long_run with sources where the history is not the answer"))
    if ans0.get("beta_unlevered") in (None, "") or len(str(ans0.get("beta_unlevered_source", "")).strip()) < 30:
        out.append(("", "Stage 3, cost of capital: beta_unlevered + beta_unlevered_source (named peer betas or Damodaran industry, date), "
                        "cost_of_debt + cost_of_debt_source"))
    pm = [x for x in (ans0.get("peer_multiples") or []) if isinstance(x, dict) and x.get("name")]
    if len(pm) < 3 and ans0.get("exit_multiple") in (None, ""):
        out.append(("", "Stage 4, peers: peer_multiples with 3 to 8 named listed comparables (EV/EBITDA, source, date) so the "
                        "comps and football field have a basis (the value itself is the present value of the free cash flow; "
                        "an exit multiple is built only when the user asks for one)"))
    return out


def _job_state(name: str, key, add=None):
    """A per-chat record kept in the chat's job area (office_jobs.scratch_root), so a restarted office server does not
    ask the same company again (the held research step, the MD's one-on-one, the strikes). add=None reads the stored
    value for key; add=<value> stores it. Falls back to nothing stored when the job area cannot be written."""
    k = json.dumps([str(x) for x in key]) if isinstance(key, (tuple, list)) else str(key)
    try:
        f = OJ.scratch_root(_scope()) / f"dcf_{name}.json"
    except Exception as e:  # noqa: BLE001 - memory only
        swallowed(e, "office_mcp_server.job_state_file")
        return None
    with _DCF_BUILDS_LOCK:
        try:
            data = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        if add is None:
            return data.get(k)
        data[k] = add
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f".{f.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            os.replace(tmp, f)
        except OSError as e:
            swallowed(e, "office_mcp_server.job_state")
        return add


def _seen_once(name: str, mem: set, key) -> bool:
    """True when key was already marked (in this process or in the chat's job area); marks it otherwise."""
    if key in mem or _job_state(name, key):
        mem.add(key)
        return True
    mem.add(key)
    _job_state(name, key, True)
    return False


def _strike(company, ticker) -> int:
    key = (str(_project()), str(ticker or company or "").lower().split(".")[0])
    n = max(_STRIKES.get(key, 0), int(_job_state("strikes", key) or 0)) + 1
    _STRIKES[key] = n
    _job_state("strikes", key, n)
    return n


_CONSULTED: set = set()
_MASTER_SEEN: set = set()


_PACK_HELD: set = set()
ANSWER_PACK = ("answers={\"local_yield\": 0.2406, \"local_yield_source\": \"<10-year government yield: publisher, page, date>\", "
               "\"shares_outstanding_m\": 1400, \"shares_outstanding_m_source\": \"<filing, date, basic plus dilution>\", "
               "\"year1_revenue_m\": 25800, \"year1_revenue_m_source\": \"<guidance midpoint or year-to-date run rate, document, date>\", "
               "\"market_cagr\": 0.12, \"market_cagr_source\": \"<market studies, consensus, guidance, weights>\", "
               "\"revenue_method\": \"<why this build>\", \"market_triangulation\": \"<top-down vs bottom-up vs consensus>\", "
               "\"ebitda_margin_end\": 0.2, \"ebitda_margin_end_source\": \"<steady-state margin: peers or best years, date>\", "
               "\"beta_unlevered\": 0.9, \"beta_unlevered_source\": \"<named peer betas or Damodaran industry, date>\", "
               "\"cost_of_debt\": 0.06, \"cost_of_debt_source\": \"<loan notes or bond yield, date>\", "
               "\"peer_multiples\": [{\"name\": \"Peer A\", \"ev_ebitda\": 9.1, \"pe\": 14, \"source\": \"<page, date>\"}], "
               "\"precedents\": [{\"target\": \"Deal\", \"ev_ebitda\": 10.2, \"source\": \"<announcement, date>\"}], "
               "\"price_range_52w\": {\"low\": 1, \"high\": 2, \"source\": \"<exchange page, date>\"}, "
               "\"broker_targets\": {\"low\": 1, \"median\": 2, \"high\": 3, \"source\": \"<brokers, date>\"}, "
               "\"primary_method\": \"DCF\", \"primary_method_reason\": \"<one sentence>\", "
               "\"reason_market\": \"<why the value differs from the market price, in numbers: growth, margin, WACC, shares, net debt>\"}")


# A statements file named .pdf that is not one: a filing page saved from the web (HTML), an error page, an empty
# download. (Stress run on the staging gateway, Dec 2026: "Value Apple with a DCF in Excel" downloaded a "10-K PDF"
# that was a web page; PDFium failed with "Data format error", and the retry crashed on an unset name.)
_NOT_A_PDF = ("Not built: {name} is not a PDF ({looks}), so no statements could be read from it. Do not build the model "
              "another way. Get the filing itself (for a US company, call dcf_from_scanned with company and ticker and no path: it "
              "reads the SEC filing), or read the statements with read_document or fetch_url and pass them in "
              "`financials`.")


def _is_pdf(p: Path) -> bool:
    try:
        with open(p, "rb") as fh:
            return b"%PDF-" in fh.read(1024)
    except OSError:
        return True               # unreadable here: the reader says why


def _looks_like(p: Path) -> str:
    try:
        head = p.read_bytes()[:2048]
    except OSError:
        return "it could not be read"
    if not head.strip():
        return "it is empty"
    low = head.lower()
    if b"<html" in low or b"<!doctype" in low or b"<head" in low:
        return "it is a web page saved under a .pdf name"
    if low.lstrip().startswith((b"{", b"[")):
        return "it is JSON text"
    return "its contents are not a PDF"


def _no_years_or(name, e, short) -> str:
    """A reader that found no statement years, or no revenue in any year, says what to do next in one instruction, not
    a bare error the model cannot act on (Oriental Weavers, 11 Dec 2026: "revenue was not read for the last year"
    twice, then the turn ran out with no DCF)."""
    from engines.sheets import scanned as _SN
    if isinstance(e, _SN.NoRevenue) or "no statement years were read" in str(e):
        found = str(e).partition("What the reader found: ")[2]
        what = ("no statement years could be read" if "no statement years" in str(e)
                else "no revenue could be read for any year")
        return (f"Not built: {what} from {name}." + (f" What the reader found: {found}" if found else "")
                + " Do this one thing next: call dcf_from_scanned with no path, the same company, ticker, country and "
                "industry, revenue_build, and financials: the statements you have (the filing's statement pages read with "
                "read_document, the exchange's results releases or the investor presentation), two or three fiscal "
                "years, with their source. Do not build "
                "the model another way. Shape: " + _SN.SPEC_FORMAT)
    return _err(e, "build_dcf", f"Could not build the DCF from {name}: ")     # the failing line is named (core/toolerr)


def _fill_from_pack(ans: dict, pack_answers) -> dict:
    """The research pack's answers added to the model's: a key the model left out is taken whole; the corporate events
    and value drivers the research found are added beside the model's own (corporate_events keeps one per event, the
    newest; a driver the model already gives is not repeated), so a release the model never read still reaches the
    bridge."""
    for k_, v_ in (pack_answers or {}).items():
        mine = ans.get(k_)
        if mine in (None, "", [], {}):
            ans[k_] = v_
        elif k_ == "corporate_events" and isinstance(v_, list):
            have = mine if isinstance(mine, list) else [mine]

            def key_(x):                                  # a release text, or a structured event's type and name
                return str(x.get("text") or "") or (str(x.get("type") or "").lower(), str(x.get("entity") or "").lower())
            keys = {key_(x) for x in have if isinstance(x, dict)}
            ans[k_] = list(have) + [x for x in v_ if isinstance(x, dict) and key_(x) not in keys]
        elif k_ == "value_drivers" and isinstance(v_, dict) and isinstance(mine, dict):
            merged = {g: list(mine.get(g) or []) if isinstance(mine.get(g), list) else mine.get(g) for g in mine}
            for g, items in v_.items():
                cur = merged.get(g)
                if not isinstance(items, list) or (cur is not None and not isinstance(cur, list)):
                    continue
                cur = merged.setdefault(g, [])
                names = {(str(x.get("kind") or ""), str(x.get("name") or "")) for x in cur if isinstance(x, dict)}
                cur += [x for x in items if isinstance(x, dict) and (str(x.get("kind") or ""), str(x.get("name") or "")) not in names]
            ans[k_] = merged
    return ans


def _pack_handoff(company, ticker) -> dict:
    """What research_pack found for this company, in the shape dcf_from_scanned takes: the broker target (consensus_*), the
    market growth view and the broker range. The model's own figures always win; this fills what it left out."""
    try:
        f = _project() / ".meshpool" / "research" / re.sub(r"[^A-Za-z0-9._-]+", "_", str(ticker or company))[:40] / "handoff.json"
        d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except (OSError, ValueError):
        return {}
    out = {"args": dict(d.get("dcf_args") or {}), "answers": dict(d.get("answers") or {})}
    rows = d.get("football_rows") or []
    if rows and isinstance(rows[0].get("low"), (int, float)) and isinstance(rows[0].get("high"), (int, float)):
        r0 = rows[0]
        out["answers"].setdefault("broker_targets", {"low": r0["low"], "median": r0.get("mid"), "high": r0["high"],
                                                      "source": f"{r0['label']}; " + ", ".join(r0.get("sources") or [])[:300]})
    return out


def _md_blueprint(company, ticker, country) -> str:
    """The MD writes the model plan first (engines/valuation/md_author.py); the analyst researches and fills it.
    MH_DCF_MD_AUTHOR=0 leaves the structure to the analyst (the A/B baseline)."""
    # 0 stops the managing director writing the DCF blueprint (drivers, peers, scenarios) before the analyst builds
    if os.environ.get("MH_DCF_MD_AUTHOR", "1") == "0":
        return ""
    try:
        from engines.sheets import scanned as _SN
        from engines.valuation import md_author as _MA
        from meshpool_harness.core.models import reviewer_models
        d = _MA.load_or_author(_project(), _SN._review_client(), reviewer_models()[0], str(company or ""), str(ticker or ""),
                               str(country or ""), "", str(getattr(_CALL, "asked", "") or ""))
        t = _MA.render(d)
        return t + "\n\n" if t else ""
    except Exception:  # noqa: BLE001 - direction, never a reason to stop the build
        return ""


def _pack_hold(company, ticker, country, sec: bool = False) -> str:
    """Once per company: a DCF is built after the research, so the first financials-only call is asked to run
    research_pack and to bring the full answer set the MD's gates read. The next call builds whatever it holds."""
    words = re.findall(r"[a-z0-9]+", str(ticker or company or "").lower().split(".")[0] if ticker else str(company or "").lower())
    key = (str(_project()), words[0] if ticker else " ".join(words[:2]))
    if os.environ.get("MH_NO_INTERNET") == "1" or os.environ.get("MH_DCF_PACK_HOLD", "1") == "0":
        return ""
    if any(k[0] == key[0] and k[1] and (k[1].startswith(words[0]) if words else False) for k in _ENGINE_OUT):
        return ""                                 # this company already has an engine build: rebuilds are not held
    if _seen_once("pack_held", _PACK_HELD, key):  # held once per company, also across a server restart
        return ""
    folder = _project() / ".meshpool" / "research" / re.sub(r"[^A-Za-z0-9._-]+", "_", str(ticker or company))[:40]
    ran = folder.exists()
    return (_md_blueprint(company, ticker, country) + "Not built yet: research first, then build once. "
            + ("" if ran else f"Call research_pack(company={company!r}, ticker={str(ticker or '')!r}, country={str(country or '')!r}) "
               "for the filings, guidance, broker targets and the market growth it finds. ")
            + ("Then call dcf_from_scanned(company, ticker, country) again; the SEC statements are read for you" if sec
               else "Then call dcf_from_scanned again with the same financials") + " and revenue_build (the reported segments: {\"segments\": [{\"name\", \"revenue_m\" (last actual, adding up to total "
            "revenue), \"volume_growth\", \"price_growth\", \"source\"}, ...]}; one segment: volume, volume_growth, price_growth, source) "
            "plus answers for what research_pack did not return (its findings are merged for you, so keep the call short and do not retype them), every figure with its source: " + ANSWER_PACK
            + ". Leave out only what you could not find; the model says so on the Summary. Years in financials need revenue, "
            "operating_income, da and capex for every year, not only the last.")


def _masterclass_once(MD, ask: str = "") -> str:
    """The MD's masterclass in full the first time in a project (a DCF builder reads it before it researches), the short
    brief with the house rules after that, so the prompt budget is spent once. MH_DCF_MASTERCLASS=0 sends the brief only."""
    key = str(_project())
    # 0 sends the short DCF brief instead of the MD's full masterclass on a builder's first DCF call
    if os.environ.get("MH_DCF_MASTERCLASS", "1") == "0" or key in _MASTER_SEEN:
        return MD.brief()
    _MASTER_SEEN.add(key)
    return (MD.masterclass(ask) or MD.brief()) + "\n\n" + MD.brief()
_ENGINE_OUT: dict = {}                           # (project, company) -> the workbook the DCF engine last built for it


def _dcf_consult(company, financials, revenue_build, answers) -> str:
    """The one-on-one before the build: the MD reads the plan (statements, revenue drivers, answers) and, if a blocking
    point stands, the build waits once for the model to act on it. The same plan again, or any change, builds.
    MH_DCF_MD_CONSULT=0 off; no model configured: the build goes ahead."""
    # 0 turns off the MD's one-on-one on a DCF plan before it is built
    if os.environ.get("MH_DCF_MD_CONSULT", "1") == "0" or os.environ.get("MH_NO_INTERNET") == "1":
        return ""
    key = (str(getattr(_CALL, "project", "") or ""), str(company or "").lower())
    if _seen_once("consulted", _CONSULTED, key):  # once per company, also across a server restart
        return ""
    try:
        from engines.sheets import scanned as _SN
        from engines.valuation import consult as _CS
        from meshpool_harness.core.models import reviewer_models
        client = _SN._review_client()
        ask = str(getattr(_CALL, "asked", "") or "")[:3000]
        res = _CS.consult(client, reviewer_models()[0], {"user_request": ask, "financials": financials,
                                                          "revenue_build": revenue_build, "answers": answers or {}},
                          company or "")
        if client is not None and len(ask.strip()) >= 12:      # what the user says feeds the lessons too
            from engines.review import memory as _MEM2
            for kind_ in ("excel",) + (("analyst",) if "analyst" in getattr(_MEM2, "SCOPES", {}) else ()):
                threading.Thread(target=_MEM2.learn_from_comment, args=(kind_, ask, client, reviewer_models()[0],
                                 str(company or "")), daemon=True, name="dcf-user-lesson").start()
    except Exception as e:  # noqa: BLE001 - advice only
        swallowed(e, "office_mcp_server.dcf_consult")
        return ""
    try:
        from engines.review import engagement as _EG
        _EG.note(_project(), "plan", f"{company}: the builder's DCF plan; MD verdict {res.get('verdict')}: "
                 + (_CS.reply(res) or "no objections"), str(company or ""))
    except Exception as e:  # noqa: BLE001
        swallowed(e, "office_mcp_server.dcf_consult.note")
    if res.get("verdict") != "rethink":
        return ""
    try:                                         # what the MD pushed back on becomes a lasting rule for later builds
        from engines.review import memory as _MEM
        notes_ = [f"[MD one-on-one] {o['point']} FIX: {o.get('change', '')}"[:300] for o in res["objections"]]
        _MEM.record("excel", notes_, f"MD one-on-one on {company}")
        if "analyst" in getattr(_MEM, "SCOPES", {}):        # the analyst's own memory (the deck thread's kind), if present
            _MEM.record("analyst", notes_, f"MD one-on-one on {company}")
    except Exception as e:  # noqa: BLE001 - lessons are best effort
        swallowed(e, "office_mcp_server.dcf_consult.record")
    return ("Not built yet: the MD read your plan first and would send it back as it stands. " + _CS.reply(res)
            + " Change the plan (research what it says, rework the drivers or the answers), then call dcf_from_scanned "
            "again; it builds on the next call.")


def _open_points(g: dict) -> str:
    """The gate's points, numbered, for the reply (the same ones the Cover highlights)."""
    pts = list(dict.fromkeys(x.get("message", "") for x in (g.get("block") or []) + (g.get("review") or [])
                             if x.get("message")))[:10]
    return " ".join(f"({i}) {t}" for i, t in enumerate(pts, 1)) or "(see the Cover)"


def _md_bar() -> dict:
    from engines.review import personas as P
    return dict(P.DCF_BAR)


MD_PASS = 7.0                                    # the MD review score a DCF needs before it goes out (personas.DCF_BAR)


def _dcf_md_pass(path: str) -> str:
    """The MD who signs the model off, inside the app: a fresh reviewer (engines/review/personas.py, the MD persona)
    reads the workbook digest with the DCF rubric (review_digest) and scores it. Below the bar, its blocking issues go
    back to the model as the next build's work, so the user gets the reworked model, not the reviewer's list.
    0.0.33: off by default (the builder does the work, the owner: "forget the reviewer for now"); MH_DCF_MD_REVIEW=1 on."""
    # 1 turns on the MD reviewer pass that reads each DCF workbook the engine builds
    if os.environ.get("MH_DCF_MD_REVIEW", "0") != "1" or os.environ.get("MH_NO_INTERNET") == "1":
        return ""
    try:
        from engines.review import personas as P
        from engines.sheets import scanned as _SN
        from engines.sheets.review_digest import digest
        from meshpool_harness.core.models import reviewer_models
        client = _SN._review_client()
        if client is None:
            return ""
        rv = P.review(client, "md", "workbook", digest(str(path), budget=24000), reviewer_models()[0],
                      task_id="dcf-md", max_tokens=4000, bar=_md_bar())
    except Exception as e:  # noqa: BLE001 - the model stands without the review; the reply says so in plain words
        swallowed(e, "office_mcp_server.dcf_md_pass")
        return (f" The MD review of the workbook could not run ({type(e).__name__}), so nobody signed it off: say so "
                "to the user.")
    if rv.get("status") == "not_run" or rv.get("overall") is None:
        why = str(rv.get("error") or rv.get("status") or "no score came back")[:160]
        return f" The MD review of the workbook did not run ({why}), so nobody signed it off: say so to the user."
    try:                                         # what the MD sends back becomes lasting rules for the next model
        from engines.review import memory as _MEM
        _MEM.learn("excel", [rv], client, reviewer_models()[0], task_id="dcf-lessons")
    except Exception as e:  # noqa: BLE001 - lessons are best effort
        swallowed(e, "office_mcp_server.dcf_md_pass.learn")
    block = [i for i in rv.get("issues") or [] if i.get("severity") == "blocking"]
    try:
        from engines.review import engagement as _EG
        _EG.note(Path(path).parent, "review", f"{Path(path).name}: MD review {float(rv['overall']):g}/10; "
                 + ("; ".join(f"{i.get('issue', '')}" for i in block[:4]) or "no blocking issues"), Path(path).name)
    except Exception as e:  # noqa: BLE001
        swallowed(e, "office_mcp_server.dcf_md_pass.note")
    # below 7 it does not go out (the owner, 10 Dec 2026): the Cover says so and lists each point, never the score
    ok = rv.get("verdict") == "sign_off" if rv.get("verdict") in ("sign_off", "revise") else \
        (float(rv["overall"]) >= MD_PASS and not block)
    if ok:
        return " The MD review signed off on the model."
    pts = [str(i.get("issue") or "").strip() for i in block[:6] if str(i.get("issue") or "").strip()] or \
        [str(rv.get("headline") or "").strip() or "The reviewer did not sign the model off."]
    from engines.sheets import scanned as _SN
    _SN.cover_not_ready(path, pts)
    fixes = "; ".join(f"{i.get('issue', '')} -> {i.get('fix', '')}".strip(" ->") for i in block[:5]) or pts[0]
    left = _dcf_cap() - _dcf_count(path)          # the same count (workbook and company) and cap as the summary's
    if left <= 0:
        return (" NOT READY TO SEND: the MD review did not sign the model off, and its Cover now says so and lists each "
                f"point ({fixes}). Rebuilding has not cleared them: do not call dcf_from_scanned again unless the user "
                f"gives new facts. {AS_IS} Tell the user plainly that the model is not ready to send and list each open "
                "point (no score).")
    if _memo_asked():                            # a memo was asked for too: it gets written, the model is not rebuilt
        return (" NOT READY TO SEND: the MD review did not sign the model off, and its Cover now says so and lists each "
                f"point ({fixes}). {AS_IS} Say in it, and to the user, that the model is not ready to send and list each "
                "open point (no score).")
    return (" NOT READY TO SEND: the MD review did not sign the model off, and its Cover now says so and lists each "
            f"point. Fix these now, before you reply: {fixes}. Rework through dcf_from_scanned with the same arguments "
            "plus what fixes each (answers={key: value} with a source, a revenue_build, market data, financials), at "
            f"most {left} more time{'s' if left != 1 else ''}; never by editing the engine's cells. If it still is not "
            "signed off, tell the user plainly that the model is not ready to send and list each open point (no score), "
            "then what you changed.")


_SLOW: dict = {}                                 # a scanned-report job that is still running, by what it was asked
_SLOW_LOCK = threading.Lock()
STILL_READING = "Still reading the pages"
SLOW_SLICE = 10.0                                # seconds between progress lines while a call waits on one
SLOW_POLLS = 60                                  # 0.0.33: was 12 (a 20 min cap in effect); "still reading" replies for one job before the model is told to stop


def _slow_max() -> float:
    """The hard limit of a background scanned-report or DCF job (MH_SLOW_MAX_S seconds): past it, the last saved
    workbook. 0.0.33: none by default (was 15 min; the owner: "if it needs more time, as long as it works")."""
    try:
        v = float(os.environ.get("MH_SLOW_MAX_S", "0") or 0)
    except ValueError:
        v = 0.0
    return v if v > 0 else float("inf")


def _slow_wait() -> float:
    """How long one call of a background job waits before it answers "still building" (MH_SLOW_WAIT_S, 100 s), never
    more than OFFICE_WAIT_S. Meshpool Work starts this server with OFFICE_WAIT_S=280 (acp.office_extra, for the deck
    and document engines, whose wait writes a progress line); a DCF call that waited that long passed the app's 3 min
    stall watch and came back after 150-200 s (live Autodesk run)."""
    try:
        own = float(os.environ.get("MH_SLOW_WAIT_S", "100") or 100)
    except ValueError:
        own = 100.0
    return max(0.5, min(WAIT, own))


def _slow_progress(tool: str, j: dict) -> None:
    """A progress line while a call waits on a background job, so the chat's working line moves (as _wait_job)."""
    try:
        from meshpool_harness import checks as CK
        sec = int(time.time() - j["started"])
        label = "DCF" if tool == "dcf_from_scanned" else "Reading"
        CK.stage(f"{label}: " + (str(j.get("progress") or "") or "still building")[:80] + f" ({sec // 60}:{sec % 60:02d})")
    except Exception:  # noqa: BLE001, S110 - a progress line never breaks a call
        pass


def _slow(tool: str, fn, path: str, **kw):
    """A scanned report of dozens of pages takes minutes, longer than a client waits (meshpool's own: 330 s). The work runs
    on in this server; a call waits up to OFFICE_WAIT_S for it and otherwise says it is still reading. The same call
    again waits on the same work (never a second read), and returns the result once it is done. The pages already read
    are kept on disk, so even a server that was restarted does not start over."""
    called = time.time()
    try:
        p = _resolve(path)
        # A file's version, never a folder's: a DCF with no file (SEC data) resolves to the project folder, whose time
        # changes as soon as the build writes its statements there, so the same call again started a second build,
        # and a third (0.0.32 audit: the DCF rebuild loop).
        stamp = p.stat().st_mtime_ns if p.is_file() else 0
    except (OSError, ValueError):
        # Still in the background: running fn here made the call last as long as the whole build.
        p, stamp = Path(str(path or ".")), 0
    co = _co_key(kw.get("company")) if tool == "dcf_from_scanned" else ""
    if co:          # one build per company at a time: a re-call with changed arguments waits on the one running
        key = (tool, "company:" + co, str(getattr(_CALL, "project", "") or ""))
    else:
        key = (tool, str(p), stamp, tuple(sorted((k, str(v)) for k, v in kw.items())), str(getattr(_CALL, "project", "") or ""))
    with _SLOW_LOCK:
        j = _SLOW.get(key)
        same = j is not None and j.get("kw") == kw
        if j is None:
            j = {"event": threading.Event(), "result": None, "started": time.time(), "progress": "", "polls": 0,
                 "kw": dict(kw), "company": kw.get("company")}
            _SLOW[key] = j
            ctx = {k: getattr(_CALL, k, None) for k in ("project", "model", "chat", "asked")}

            def work():
                for k, v in ctx.items():
                    setattr(_CALL, k, v)
                from meshpool_harness.agent import busy
                busy.enter()                      # it outlives its call: the idle reaper must not stop this server
                try:
                    from meshpool_harness import scanread as _SR
                    _SR.PROGRESS["fn"] = lambda m: j.__setitem__("progress", m)
                    from meshpool_harness.core import usage as _U
                    with _U.bind_chat(ctx.get("chat")):
                        j["result"] = fn(path, **kw)
                except Exception as e:  # noqa: BLE001
                    j["result"] = (_err(e, tool, f"Could not finish {tool}: "), True)
                finally:
                    busy.leave()
                    j["event"].set()
            threading.Thread(target=work, daemon=True).start()
    max_s = _slow_max()
    end = min(called + _slow_wait(), j["started"] + max_s)
    done = j["event"].is_set()
    while not done and time.time() < end:
        done = j["event"].wait(max(0.0, min(SLOW_SLICE, end - time.time())))
        if not done:
            _slow_progress(tool, j)
    if done:
        with _SLOW_LOCK:
            if _SLOW.get(key) is j:
                _SLOW.pop(key, None)
        return j["result"]
    mins = int((time.time() - j["started"]) // 60)
    j["polls"] = j.get("polls", 0) + 1
    changed = "" if same or j["polls"] == 1 else (" A build of this company is already running with the first call's "
                                                   "arguments; this call's changes are used by the next call after it "
                                                   "finishes.")
    if time.time() - j["started"] >= max_s or j["polls"] > SLOW_POLLS:
        last = _ENGINE_OUT.get((str(_project()), str(j.get("company") or "").strip().lower())) if j.get("company") else None
        why = (f"it has run {mins} min, past its {int(max_s // 60) if max_s != float('inf') else 0} min limit" if time.time() - j["started"] >= max_s
               else f"it was asked about {j['polls']} times")
        if last and Path(last).exists():
            return (f"Stop polling {tool}: {why}. The last saved workbook is {last}. It is the deliverable as it stands: "
                    "deliver it, go on to the rest of the request (the memo, if one was asked for) and say plainly that "
                    "a newer build was still running and may replace it."), False
        return (f"Stop polling {tool}: {why} and nothing has been saved yet. Tell the user plainly that the build is "
                "still running in the background and will land in their folder, and deliver what else exists; do not "
                "call it again this turn."), False
    return (f"{STILL_READING} ({mins} min so far; a report of dozens of pages takes ten to twenty). " + changed
            + (f"Progress: {j['progress']} " if j.get("progress") else "")
            + f"Call {tool} again with exactly the same arguments to wait for it: nothing is lost and it does not start over. "
            "Keep calling it until it returns the statements. Do not read the pages yourself meanwhile.", False)


def read_financials(path: str, pages: str | None = None):
    return _slow("read_financials", _read_financials_now, path, pages=pages)


def fetch_financials(company: str, ticker: str = "", country: str = "", filename: str | None = None):
    return _slow("fetch_financials", _fetch_financials_now, "", company=company, ticker=ticker or "",
                 country=country or "", filename=filename)


def _older_spreads(dest, older: list) -> None:
    """One more Spread tab per older annual report (Spread FY2023, Spread FY2021): every line it printed, years
    across, totals as formulas checked against the printed totals. The first Spread tab holds the newest report; the
    standard lines of every year are on Historicals."""
    if not older:
        return
    from openpyxl import load_workbook
    from engines.sheets import scanned as SN
    from meshpool_harness import fsio as _FS
    wb = load_workbook(dest)
    at = wb.sheetnames.index("Spread") + 1 if "Spread" in wb.sheetnames else len(wb.sheetnames)
    for o in older:
        if not o.years:
            continue
        name = f"Spread FY{max(o.years)}"
        if name in wb.sheetnames:
            continue
        ws = wb.create_sheet(name, at)
        at += 1
        SN.write_spread(ws, o, 3)
    _FS.save_office(wb, dest)


def _fetch_financials_now(_path: str, company: str = "", ticker: str = "", country: str = "",
                          filename: str | None = None):
    """The company's audited statements, fetched and spread: every printed line of the income statement, balance sheet
    and cash flow as blue inputs with their source page, totals as formulas, and the balance checks. Egypt and the Gulf:
    the annual reports on the company's own results page (five years and more from three reports). A US filer: the
    SEC's company facts (standard lines, as tagged). The agent builds its model on this spread."""
    company = (company or "").strip()
    if not company:
        return "Give the company's name (and its ticker and country when you have them).", True
    from meshpool_harness import offline as _OFF
    if _OFF.blocked():
        return "Fetching statements needs the internet and it is off for this chat. Ask the user for the reports.", True
    dest = _dest(filename, f"{company} financials.xlsx", ".xlsx", subject=company, hint="financials")
    if _local_filings(country, ticker):
        fin, urls = _audited_statements(company, ticker, country)
        if fin is not None and fin.years:
            from engines.sheets import scanned as SN
            try:
                res = SN.build_spread(fin, dest, company=company)
                _older_spreads(dest, getattr(fin, "older_reports", None) or [])
            except Exception as e:  # noqa: BLE001
                return _err(e, "fetch_financials", f"Read {company}'s statements but could not write the spread: "), True
            yrs = sorted(fin.years)
            return (f"Saved {company}'s audited statements as a spread: {res['path']} (FY{yrs[0]} to FY{yrs[-1]}). "
                    "Spread tab: every line as printed (each revenue line, cost, receivable, provision, payable, "
                    "borrowing and reserve), blue inputs with their page in a cell note, totals as formulas checked "
                    "against the printed totals. Historicals tab: standard lines linked to the spread. Checks tab: "
                    "the balance sheet balances. Sources: " + "; ".join(urls[:6]) + ". "
                    + (res.get("note") or "") + " Build the model on these lines: link to them, do not retype them."), False
    from engines.sheets import sec_financials as _SF
    sp, ask = _SF.sec_spread(company, ticker, cache_dir=str(_project() / "sec"), years=5)
    if sp is None:
        return (f"No audited statements could be fetched for {company} ({ask}) Find the annual reports with "
                "research_pack or the web, then read them with read_financials."), True
    try:
        from openpyxl import Workbook
        from engines.sheets import spreading as SP
        from meshpool_harness import fsio as _FS
        wb = Workbook()
        ws = wb.active
        ws.title = "Spread"
        ws["A1"] = f"{company}: statements from the SEC's company facts (XBRL), standard lines as tagged"
        SP.write_spread(ws, 3, sp)
        _FS.save_office(wb, dest)
    except Exception as e:  # noqa: BLE001
        return _err(e, "fetch_financials", f"Read {company}'s SEC filings but could not write the spread: "), True
    return (f"Saved {company}'s statements from its SEC filings: {dest}. Lines are the XBRL-tagged standard lines; for "
            "the full line-by-line breakdown read the 10-K's statements as well (read_document on the filing) and add "
            "any line missing here. Build the model on these lines: link to them, do not retype them."), False


def spread_from_scanned(path: str, filename: str | None = None, pages: str | None = None, company: str | None = None):
    return _slow("spread_from_scanned", _spread_from_scanned_now, path, filename=filename, pages=pages, company=company)


def ask_md(question: str, about: str | None = None):
    """Ask the managing director a question in the middle of a build; it has the whole engagement in view."""
    from engines.sheets import scanned as _SN
    from engines.valuation import consult as _CS
    from meshpool_harness.core.models import reviewer_models
    if os.environ.get("MH_NO_INTERNET") == "1":
        return "The MD is not available offline.", True
    client = _SN._review_client()
    extra = ""
    try:
        from engines.review import doc_kinds as _DK
        off = _DK.office_of(about or "")
        if re.match(r"\s*brief\b", question, re.I):          # "Brief for: <request>": the MD's build brief for any document
            req = re.sub(r"^\s*brief( for)?\s*:?\s*", "", question, flags=re.I)
            res = _md_plan(req, off or "word")
            if res.get("status") == "ok":
                from engines.review import maker_md
                return maker_md.with_brief("Build to this brief.", res), False
        extra = _DK.brief(_DK.classify(f"{question} {about or ''}", off)) if off else ""
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_mcp_server.ask_md")
    ans = _CS.ask(client, reviewer_models()[0], question, about or "", project=_project(), extra=extra) if client else ""
    return (ans, False) if ans else ("The MD could not be reached; use your own judgement and say so.", True)


def company_logo(company: str, website: str = ""):
    """A company's logo as a file in the project folder, found on its own: the icon libraries first, then the company's
    own website (engines/forge/site_logo.py). For a logo the user asks for in a deck, document or workbook."""
    company = (company or "").strip()
    if not company:
        return "Give the company's name.", True
    from meshpool_harness import offline as _OFF
    if _OFF.blocked():
        return "Finding a logo needs the internet and it is off for this chat. Ask the user for the logo file.", True
    from engines.forge import logos as _LG
    from engines.forge import site_logo as _SL
    p, how = None, ""
    try:
        p = _LG.fetch(company)
        how = "the Simple Icons / gilbarbara logo libraries (CC0)" if p else ""
        if not p:
            p = _SL.find(company, site=website or None)
            src = _SL.source(p) if p else {}
            how = f"the company's own website ({src.get('site') or website})" if p else ""
    except Exception as e:  # noqa: BLE001 - no logo, said plainly
        swallowed(e, "office_mcp_server.company_logo")
        p = None
    if not p:
        return (f"No logo for {company} was found (not in the logo libraries, and its website gave none that shows on a "
                "white page). Ask the user for the logo file, or for the company's website."), True
    import shutil
    dest = _project() / _safe_name(f"{company} logo{Path(p).suffix}", "logo" + Path(p).suffix, Path(p).suffix)
    try:
        if not dest.exists():
            shutil.copyfile(p, dest)
    except OSError as e:
        return f"The logo was found but could not be saved in the folder: {e}", True
    return (f"Saved {company}'s logo: {dest} (from {how}). In a deck from make_deck, ask for it in the request "
            f"(\"with the {company} logo\") and the engine puts it on the cover and the slide header itself. Tell the "
            "user where it came from."), False


def research_pack(company: str, ticker: str = "", country: str = "", currency: str = "", industry: str = ""):
    """The pre-DCF research: filings, earnings releases and calls, guidance, street targets and consensus, news and
    events, every fact with its source and date. Saved beside the work; the reply is what the DCF stages read."""
    from engines.valuation import research_pack as RPK
    if os.environ.get("MH_NO_INTERNET") == "1":
        return "Research needs the internet and it is off; say so on the Summary and do not invent guidance, consensus or targets.", True
    out = _project() / ".meshpool" / "research" / re.sub(r"[^A-Za-z0-9._-]+", "_", ticker or company)[:40]
    from engines.valuation import growth_checklist as _GC
    ck_client = ck_models = None
    try:                                          # the checklist's local-language names and English gloss: two short calls
        from engines.sheets import scanned as _SN
        from meshpool_harness.core.models import reviewer_models
        ck_client, ck_models = _SN._review_client(), reviewer_models()
    except Exception as e:  # noqa: BLE001 - without a model the checklist searches by the Latin name, untranslated
        swallowed(e, "office_mcp_server.research_pack.checklist_client")
    r = RPK.run(company, ticker=ticker, country=country, currency=currency, industry=industry, out_dir=str(out),
                deadline_s=min(WAIT - 15, 85), checklist_client=ck_client, checklist_models=ck_models)
    try:                                          # kept for dcf_from_scanned: what the research found reaches the build itself
        (out / "handoff.json").write_text(json.dumps({"dcf_args": r["dcf_args"], "answers": r.get("answers") or {},
                                                      "football_rows": r.get("football_rows") or [],
                                                      "checklist": r.get("checklist") or {}}), encoding="utf-8")
    except OSError as e:
        swallowed(e, "office_mcp_server.research_pack.handoff")
    msg = [r["gate"], r["brief"]]
    if r["dcf_args"]:
        msg.append("Pass to dcf_from_scanned: " + json.dumps(r["dcf_args"]))
    found = dict(r.get("answers") or {})
    ev_, vd_ = found.pop("corporate_events", None), found.pop("value_drivers", None)
    if found.pop("growth_checklist", None):
        msg.append("The checklist is passed to the build as answers.growth_checklist (the Growth drivers tab, and each "
                   "item the value does not carry named on the Cover); model what you can and say what you did not.")
    if ev_:
        msg.append(f"Corporate events of the last 24 months found ({len(ev_)} release(s), each dated and sourced); "
                   "dcf_from_scanned models them on the Corporate events tab by itself. Add any the search missed in "
                   "answers.corporate_events: " + json.dumps(ev_))
    if vd_:
        msg.append("Value drivers quoted (passed to the build as answers.value_drivers): " + json.dumps(vd_))
    ck = _GC.brief(r.get("checklist") or {})
    if ck:
        msg.append(ck)
    if found:
        msg.append("Researched answers for the market gate (M34), pass in answers= (check them, add the bottom-up view): "
                   + json.dumps(found))
    elif r.get("market_why"):
        msg.append("Market view not built: " + "; ".join(r["market_why"]) + ". Research it yourself and cite, or say it is missing.")
    msg.append(f"Saved: {r['paths'].get('markdown', '')} and {r['paths'].get('json', '')}. Cite these facts by their url and date; "
               "anything under NOT FOUND stays missing and is said so, never guessed.")
    return "\n".join(msg), False


_OBJ_ARGS = ("answers", "financials", "revenue_build", "revenue_mix", "segments")


def _json_arg(v):
    """An object argument a model sent as JSON text ("answers": "{\\"wacc\\": 0.1}") is read as the object. 0.0.32 live
    run (CI Capital, DeepSeek): answers and financials came as strings; these arguments arrive through **market, so the
    pool's schema coercion never saw them, and dict() on the text raised "dictionary update sequence element #0 has
    length 1". Text that is not JSON stays text (a revenue_build may be prose)."""
    if isinstance(v, str) and v.strip()[:1] in ("{", "["):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def dcf_from_scanned(path: str | None = None, filename: str | None = None, pages: str | None = None,
                     company: str | None = None, year: int | None = None, brief: str | None = None, **market):
    extra = {k: _json_arg(v) if k in _OBJ_ARGS else v for k, v in market.items()
             if k in _MARKET_ARGS + ("market_file", "answers", "financials", "currency") and v not in (None, "")}
    if year:
        extra["year"] = int(year)
    if brief:
        extra["brief"] = str(brief)[:3000]
    return _slow("dcf_from_scanned", _dcf_from_scanned_now, path or "", filename=filename, pages=pages, company=company,
                 **extra)


XLSX_OPS = ("add_sensitivity, set_cell, add_row, add_comment, clear_cell, set_range, delete_rows, add_sheet, delete_sheet, freeze_panes, "
            "set_column_width")
# names models reach for (seen in office1-3 transcripts: set_formula 58x, delete_rows 34x, set_value 30x, clear_cell 28x)
_XLSX_ALIASES = {"set_formula": "set_cell", "set_value": "set_cell", "write_cell": "set_cell", "delete_row": "delete_rows",
                 "remove_rows": "delete_rows", "clear": "clear_cell", "clear_range": "clear_cell", "remove_sheet": "delete_sheet",
                 "create_sheet": "add_sheet", "write_range": "set_range", "append_row": "add_row",
                 "column_width": "set_column_width", "set_width": "set_column_width", "widen_column": "set_column_width"}


# Sheet extensions (extLst ext uri) openpyxl drops on save, by what the user sees.
_XLSX_EXT_NAMES = {"{78C0D931-6437-407D-A8EE-F0AAD7539E65}": "data bars or other Excel 2010 conditional formats",
                   "{05C60535-1F16-4FD2-B633-F4F36F0B64E0}": "sparklines",
                   "{CCE6A557-97BC-4B89-ADB6-D9C93CAAB3DF}": "Excel 2010 data validation lists",
                   "{A8765BA9-456A-4DAB-B4F3-ACF838C121DE}": "slicers",
                   "{3A4CF648-6AED-40F4-86FF-DC5316D8AED3}": "slicers"}
_SHAPE = re.compile(rb"<(?:\w+:)?(?:sp|grpSp|cxnSp)[\s>/]")
_EXT_URI = re.compile(rb"<(?:\w+:)?ext\b[^>]*?\suri=\"(\{[^\"]+\})\"")


def _xlsx_lost_parts(p: Path) -> list[str]:
    """What an openpyxl load and save would drop from this workbook, in words for the user; [] when nothing.
    openpyxl keeps cells, styles, charts, images and plain comments, but not shapes and text boxes, form controls,
    slicers, timelines, threaded comments or the Excel 2010 extensions in a sheet (data bars, sparklines)."""
    import zipfile
    found: list[str] = []

    def add(what):
        if what not in found:
            found.append(what)
    try:
        with zipfile.ZipFile(p) as z:
            for name in z.namelist():
                low = name.lower()
                if low.startswith("xl/drawings/drawing") and low.endswith(".xml"):
                    if _SHAPE.search(z.read(name)):
                        add("shapes or text boxes")
                elif low.startswith("xl/ctrlprops/"):
                    add("form controls")
                elif low.startswith(("xl/slicers/", "xl/slicercaches/")):
                    add("slicers")
                elif low.startswith(("xl/timelines/", "xl/timelinecaches/")):
                    add("timelines")
                elif low.startswith("xl/threadedcomments/"):
                    add("threaded comments")
                elif low.startswith("xl/worksheets/sheet") and low.endswith(".xml"):
                    tail = b""                       # streamed: a big sheet is never held whole
                    with z.open(name) as f:
                        while chunk := f.read(1 << 20):
                            text = tail + chunk
                            if b"extLst" in text:
                                for uri in _EXT_URI.findall(text):
                                    what = _XLSX_EXT_NAMES.get(uri.decode("ascii", "replace").upper())
                                    if what:
                                        add(what)
                                    elif uri.upper() != b"{B025F937-C7B1-47D3-B67F-A62EFF666E3E}":
                                        add("other Excel 2010 sheet extensions")   # that uri only links a rule to its x14 part
                            tail = text[-400:]
    except (OSError, zipfile.BadZipFile, KeyError):
        return []                                    # openpyxl reports a damaged file itself
    return found


def _open_in(p: Path) -> tuple[str, str]:
    """(app, lock file name) when another app has p open, else ("", ""). LibreOffice keeps ".~lock.<name>#" next to
    the file; Word, Excel and PowerPoint keep "~$<name>" (Word drops the first one or two letters of a long name)."""
    try:
        lo = p.with_name(f".~lock.{p.name}#")
        if lo.exists():
            return "LibreOffice", lo.name
        names = [p.name] + ([p.name[1:], p.name[2:]] if p.suffix.lower() in (".docx", ".doc") else [])
        for n in names:
            ms = p.with_name("~$" + n)
            if len(n) > len(p.suffix) and ms.exists():
                return "Microsoft Office", ms.name
    except OSError:
        pass
    return "", ""


def _in_project(p: Path) -> bool:
    try:
        root = _project().resolve()
        q = p.resolve()
    except (OSError, ValueError):
        return False
    return q == root or root in q.parents


def _xlsx_refs(o: dict) -> str:
    """Take a sheet named inside a cell or range ("Inputs!B28", "'P&L'!A1:C3") out into o["sheet"], and check every
    reference: a bad one is the model's mistake to fix (an error line), never a crash (EGX real-model run: ValueError
    "Inputs!B28 is not a valid coordinate" logged as an unrecovered incident)."""
    from openpyxl.utils.cell import range_boundaries
    for k in ("cell", "range", "start"):
        v = o.get(k)
        if not isinstance(v, str) or not v.strip():
            continue
        v = v.strip()
        if "!" in v:
            sh, v = v.rsplit("!", 1)
            sh = sh.strip().strip("'")
            if o.get("sheet") and str(o["sheet"]) != sh:
                return f"{k} {o[k]!r} names sheet {sh!r} but sheet is {o['sheet']!r}: give one"
            o["sheet"] = sh
        o[k] = v
        try:
            range_boundaries(v.replace("$", ""))
        except (ValueError, TypeError):
            return f"{k} {o[k]!r} is not a cell or range like B28 or A1:C3"
    cells = o.get("cells")
    if isinstance(cells, list):
        for j, c in enumerate(cells):
            if isinstance(c, str) and "!" in c:
                sh, c2 = c.rsplit("!", 1)
                o.setdefault("sheet", sh.strip().strip("'"))
                cells[j] = c2.strip()
    return ""


def edit_office_file(path: str, operations: list, output: str | None = None, in_place: bool | None = None):
    """Change an existing .docx, .xlsx or .pptx without rebuilding it: styles, formulas and layout stay. Works without
    LibreOffice. A file in the project folder is changed itself (the chat's Undo puts it back), unless in_place=false
    or `output` asks for a copy. A copy '<name> (edited).<ext>' is made instead when another app has the file open
    (its lock file is next to it), when openpyxl would drop parts of the workbook, or for a file outside the project
    folder, which Undo does not cover. Maya's Flowers: the model left in_place out, the approval card said "Change
    Bouquet Price List.xlsx?", and a stray "(edited)" copy appeared while the file the user asked about stayed as it
    was."""
    import shutil
    p = _resolve(path)
    if in_place is None:
        in_place = not output and _in_project(p)
    if not in_place and _mine_this_ask(p) and not _COPY_ASKED.search(str(getattr(_CALL, "asked", "") or "")):
        # a fix to the file this server wrote for this same ask goes into it: "Tesla_Credit_Memo_fixed.docx" beside
        # "Tesla_Credit_Memo.docx" gave the user two memos for one ask (stress run "credit-memo", Dec 2026)
        in_place = True
    if not p.exists():
        return f"File not found: {p}", True
    ext = p.suffix.lower()
    if ext not in (".docx", ".xlsx", ".pptx"):
        return "This edits .docx, .xlsx and .pptx files.", True
    if not isinstance(operations, list) or not operations:
        return ("Give `operations`: a list of {op, ...} steps. Word: replace_text{find,replace}, "
                "tracked_replace{find,replace}, tracked_delete{find}, tracked_insert_after{find,text}, "
                "append_paragraph{text}, add_comment{find,text}. Excel: set_cell{sheet,cell,value or =formula}, "
                "add_row{values}, add_comment{sheet,cell,text}, clear_cell{sheet,cell or range}, set_range{sheet,start,values[[...]]}, "
                "delete_rows{sheet,row,count}, add_sheet{name}, delete_sheet{sheet}, freeze_panes{sheet,cell}, "
                "set_column_width{sheet,column,width}. PowerPoint: replace_text{find,replace}, "
                "set_notes{slide,text}."), True
    out = p if in_place else (_resolve(output, find=False) if output else _free(p.with_name(f"{p.stem} (edited){ext}")))
    lost = _xlsx_lost_parts(p) if ext == ".xlsx" else []
    kept_original = False
    if lost and out.resolve() == p.resolve():          # never rewrite the user's own file without those parts
        out, kept_original = _free(p.with_name(f"{p.stem} (edited){ext}")), True
    busy, lock = _open_in(out) if out.exists() else ("", "")
    if busy:                                           # the app holding it open would overwrite (or lose) this edit
        busy_name = out.name
        out = _free(out.with_name(f"{p.stem} (edited){ext}") if out.resolve() == p.resolve()
                    else out.with_name(f"{out.stem} (copy){out.suffix}"))
    # Read from the source and write a part file next to `out`, moved into place only once it is whole: a failed
    # edit leaves no half-made copy behind, and a failed in-place save never truncates the user's file.
    part = out.with_name(f".{out.stem}.{os.getpid()}.{threading.get_ident()}.part{ext}")
    done, errors, broken = [], [], []
    changes_ = []                                            # key assumptions set with their basis (assumption_log)
    words0 = _docx_words(p) if ext == ".docx" else None
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        if ext == ".docx":
            from docx import Document
            doc = Document(str(p))
            for o in operations:
                op = {"replace": "replace_text", "find_replace": "replace_text"}.get(o.get("op"), o.get("op"))
                if op == "replace_text" and o.get("tracked") in (True, "true", "yes", 1):
                    op = "tracked_replace"                  # replace_text{tracked: true} asks for a tracked change
                if op == "replace_text":
                    n = _replace_in_paragraphs(_docx_paragraphs(doc), o.get("find", ""), o.get("replace", ""))
                    (done if n else errors).append(f"replace_text {o.get('find', '')[:30]!r}: {n} place(s)" if n else f"text not found: {o.get('find', '')[:40]!r}")
                elif op in ("tracked_replace", "tracked_delete", "tracked_insert_after"):
                    n, mine = 0, set()                      # every place, like replace_text (insert_after: the first)
                    while n < 1000 and _tracked(_docx_paragraphs(doc), op, o.get("find", ""),
                                                o.get("replace", o.get("text", "")), o.get("author") or "meshpool", mine):
                        n += 1
                        if op == "tracked_insert_after":
                            break
                    (done if n else errors).append(f"{op} {o.get('find', '')[:30]!r}: tracked change in {n} place(s)" if n else
                                                   f"{op}: {o.get('find', '')[:40]!r} not found inside one piece of formatted text (use a shorter phrase)")
                elif op == "append_paragraph":
                    doc.add_paragraph(o.get("text", ""), style=o.get("style") or None)
                    done.append("appended a paragraph")
                elif op == "add_comment":
                    hit = next((pp for pp in _docx_paragraphs(doc) if o.get("find", "") in pp.text and pp.runs), None)
                    if not hit:
                        errors.append(f"comment anchor not found: {o.get('find', '')[:40]!r}")
                        continue
                    doc.add_comment(hit.runs, text=o.get("text", ""), author=o.get("author") or "meshpool")
                    done.append("added a comment")
                else:
                    errors.append(f"unknown op {op!r} (replace_text, tracked_replace, tracked_delete, "
                                  "tracked_insert_after, append_paragraph, add_comment)")
            doc.save(str(part))
        elif ext == ".xlsx":
            import openpyxl
            from openpyxl.comments import Comment

            from engines.sheets import assumption_log as _AL
            wb = openpyxl.load_workbook(str(p))
            for o in operations:
                op, ws = o.get("op"), None
                bad = _xlsx_refs(o)          # "Inputs!B28" as the cell: its sheet taken out, the rest checked
                if bad:
                    errors.append(bad)
                    continue
                try:
                    ws = wb[o["sheet"]] if o.get("sheet") else wb.active
                except KeyError:
                    errors.append(f"no sheet {o.get('sheet')!r}: sheets are {wb.sheetnames}")
                    continue
                op = _XLSX_ALIASES.get(op, op)
                if op == "set_cell":
                    v = o.get("value", o.get("formula"))
                    if isinstance(v, str) and o.get("formula") is not None and not v.startswith("="):
                        v = "=" + v
                    old = ws[o["cell"]].value
                    if _is_formula(old) and not _is_formula(v) and not o.get("replace_formula"):
                        errors.append(f"{ws.title}!{o['cell']} holds the formula {old} and was not overwritten with a "
                                      "typed value: that would freeze the model. Put a formula there, or pass "
                                      "replace_formula=true if the user wants the formula gone")
                        continue
                    ws[o["cell"]] = v
                    key_ = _AL.key_at(p, ws.title, str(o["cell"])) if old != v else None
                    if key_:                                 # a key assumption of a built DCF: its basis goes with it
                        basis = str(o.get("source") or o.get("reason") or o.get("basis") or "").strip()
                        ch = f"{key_['ref']} ({key_['label']}) {_AL._show(old)} -> {_AL._show(v)}"
                        if _AL.substantive(basis):
                            sc, _ec = _AL._source_cells(ws.title, str(o["cell"]).replace("$", "").upper())
                            if sc:
                                ws[sc] = basis[:500]
                            changes_.append((key_["ref"], old, v, basis))
                            done.append(f"{ch}, basis: {basis[:200]}")
                        else:
                            done.append(f"{ch} with no basis")
                            errors.append(f"{ch} was set with no source or reason: the workbook check fails it until "
                                          "its basis is given (set_cell again with source= a dated source or the research "
                                          "finding it rests on), and the reply must state the change and its basis")
                    else:
                        done.append(f"{ws.title}!{o['cell']} set")
                elif op == "clear_cell":
                    refs = [r for r in (o.get("cells") or [o.get("cell") or o.get("range")]) if r]
                    if not refs:
                        errors.append("clear_cell needs cell, range or cells")
                        continue
                    held = [c.coordinate for ref in refs for row in (ws[ref] if ":" in str(ref) else ((ws[ref],),))
                            for c in row if _is_formula(c.value)]
                    if held and not o.get("replace_formula"):
                        errors.append(f"{ws.title}: {', '.join(held[:6])} hold formulas and were not cleared; pass "
                                      "replace_formula=true if the user wants them gone")
                        continue
                    for ref in refs:
                        rows = ws[ref] if ":" in str(ref) else ((ws[ref],),)
                        for row in rows:
                            for cell in row:
                                cell.value = None
                    done.append(f"cleared {', '.join(map(str, refs))} on {ws.title}")
                elif op == "set_range":
                    start = openpyxl.utils.cell.coordinate_from_string(o.get("start") or o.get("cell") or str(o.get("range", "A1")).split(":")[0])
                    c0, r0 = openpyxl.utils.column_index_from_string(start[0]), start[1]
                    kept = []
                    for i, vals in enumerate(o.get("values") or []):
                        for j, v in enumerate(vals if isinstance(vals, list) else [vals]):
                            cell = ws.cell(row=r0 + i, column=c0 + j)
                            if _is_formula(cell.value) and not _is_formula(v) and not o.get("replace_formula"):
                                kept.append(cell.coordinate)
                                continue
                            cell.value = v
                    if kept:
                        errors.append(f"{ws.title}: {', '.join(kept[:6])} hold formulas and were left as they were; "
                                      "pass replace_formula=true if the user wants them gone")
                    done.append(f"{ws.title}: {len(o.get('values') or [])} row(s) written from {start[0]}{start[1]}")
                elif op == "delete_rows":
                    first = int(o.get("row") or o.get("start") or o.get("idx") or 0)
                    n = int(o.get("count") or o.get("amount") or 1)
                    if first < 1:
                        errors.append("delete_rows needs row (1-based) and optional count")
                        continue
                    ws.delete_rows(first, n)
                    moved = _shift_refs_after_delete(wb, ws.title, first, n)
                    done.append(f"deleted {n} row(s) from row {first} on {ws.title}"
                                + (f"; {moved} formula(s) re-pointed to the rows' new places" if moved else ""))
                elif op == "add_sheet":
                    name = o.get("name") or o.get("title") or o.get("new_sheet")
                    if not name or name in wb.sheetnames:
                        errors.append(f"add_sheet needs a new name (sheets are {wb.sheetnames})")
                        continue
                    wb.create_sheet(name)
                    done.append(f"added sheet {name!r}")
                elif op == "delete_sheet":
                    if len(wb.sheetnames) < 2:
                        errors.append("cannot delete the only sheet")
                        continue
                    wb.remove(ws)
                    done.append(f"deleted sheet {ws.title!r}")
                elif op == "freeze_panes":
                    ws.freeze_panes = o.get("cell") or "A2"
                    done.append(f"froze panes at {ws.freeze_panes} on {ws.title}")
                elif op == "set_column_width":     # Lina, round 4: "widen the date column" had no op, so a script
                    col = str(o.get("column") or o.get("col") or "").strip().upper()     # rewrote the workbook
                    try:
                        width = float(o.get("width") or 0)
                    except (TypeError, ValueError):
                        width = 0
                    if not re.fullmatch(r"[A-Z]{1,3}", col) or not 0 < width <= 255:
                        errors.append("set_column_width needs column (a letter, e.g. B) and width (1 to 255)")
                        continue
                    ws.column_dimensions[col].width = width
                    done.append(f"set column {col} to width {width:g} on {ws.title}")
                elif op == "add_sensitivity":
                    try:
                        done.append(_add_sensitivity(wb, o))
                    except ValueError as e:
                        errors.append(f"add_sensitivity: {e}")
                elif op == "add_row":
                    ws.append(o.get("values") or [])
                    done.append(f"row added to {ws.title}")
                elif op == "add_comment":
                    ws[o["cell"]].comment = Comment(o.get("text", ""), o.get("author") or "meshpool")
                    done.append(f"comment on {ws.title}!{o['cell']}")
                else:
                    errors.append(f"unknown op {op!r} ({XLSX_OPS})")
            broken = _broken_formulas(wb)
            wb.save(str(part))
        else:
            from pptx import Presentation
            prs = Presentation(str(p))
            for o in operations:
                op = {"replace": "replace_text", "find_replace": "replace_text"}.get(o.get("op"), o.get("op"))
                if op == "replace_text":
                    paras = [pp for sl in prs.slides for pp in _pptx_paragraphs(sl.shapes)]
                    n = _replace_in_paragraphs(paras, o.get("find", ""), o.get("replace", ""))
                    (done if n else errors).append(f"replace_text {o.get('find', '')[:30]!r}: {n} place(s)" if n else f"text not found: {o.get('find', '')[:40]!r}")
                elif op == "set_notes":
                    i = int(o.get("slide", 1)) - 1
                    if not 0 <= i < len(prs.slides):
                        errors.append(f"no slide {i + 1}: the deck has {len(prs.slides)}")
                        continue
                    text = _notes_text(o.get("text", ""))
                    if not text:                             # never "notes set" over notes wiped to nothing
                        errors.append(f"notes not set on slide {i + 1}: "
                                      + ("the text held only [QA] check lines" if str(o.get("text") or "").strip()
                                         else "no text was given") + "; its notes are unchanged")
                        continue
                    prs.slides[i].notes_slide.notes_text_frame.text = text
                    done.append(f"notes set on slide {i + 1}")
                else:
                    errors.append(f"unknown op {op!r} (replace_text, set_notes)")
            prs.save(str(part))
        if errors and not done:                              # nothing was done: no file is written, none is claimed
            part.unlink(missing_ok=True)
            return f"Did not change {p.name}: nothing was done.\nNot done: " + "; ".join(errors), True
        if out == p:
            shutil.copymode(p, part)                         # in place: the file keeps its permissions
        os.replace(part, out)
        if changes_ and out == p:
            from engines.sheets import assumption_log as _AL2
            for ref_, old_, new_, basis_ in changes_:
                _AL2.log_change(out, ref_, old_, new_, basis_)
    except Exception as e:  # noqa: BLE001
        try:
            part.unlink()
        except OSError:
            pass
        return _err(e, "edit_office_file", f"Could not edit {p.name}: "), True
    scan = ""
    if ext in (".xlsx", ".xlsm") and done:
        # openpyxl saves formulas without their results: read back mid-turn, every formula looked blank (live Apple
        # DCF run, Dec 2026: the model read "Value per share [=dcf_per_share]" with no value and kept editing)
        try:
            from meshpool_harness import xl_values
            xl_values.fill(out)
        except Exception as _e:  # noqa: BLE001 - the turn's end fills them again; the edit itself stands
            swallowed(_e, "edit_office_file.fill")
        scan = _workbook_scan(out)                  # that was a recalculation: every error cell and broken formula
    what = ", ".join(lost)
    if busy:
        msg = (f"Did not change {busy_name}: it is open in {busy} (its lock file {lock} is next to it). Saved a copy "
               f"as {out} instead, and {busy_name} is unchanged. Tell the user to close it there; if it is not open, "
               f"the lock file was left behind and can be deleted. ")
    elif kept_original:
        msg = (f"Did not change {p.name} in place: the edit goes through openpyxl, which would drop its {what}. "
               f"Saved a copy as {out} instead, and the original is unchanged. ")
    else:
        msg = f"{'Changed' if out == p else 'Saved a copy as'} {out}. "
        if out == p:                                 # no backup copy in a scratch folder the user cannot see (Sara)
            msg += "Undo in meshpool takes this change back; no backup copy is needed. "
    msg += "; ".join(done)
    if ext == ".xlsx" and broken:
        msg += (f"\nBroken formula after this edit: {', '.join(broken[:8])}"
                + (f" and {len(broken) - 8} more" if len(broken) > 8 else "")
                + " now show #REF! or point at themselves. Fix them (give them a valid formula) before telling the "
                "user the edit is done.")
    words1 = _docx_words(out) if words0 is not None and done else None
    if words1 is not None and words1 != words0:
        # Sara, round 4: "shorten section 3 by about a third" lost half its words and the reply said a third
        cut = words0 - words1
        msg += (f"\nWords the reader sees: {words1:,}, {'down' if cut > 0 else 'up'} from {words0:,} "
                f"({abs(cut):,} {'fewer' if cut > 0 else 'more'}). Compare that with the part of the document you "
                "changed and with what the user asked for, and give the real figure in your answer.")
    if lost:
        msg += (f"\nThe copy lacks the original's {what} (openpyxl cannot keep them). Tell the user before the copy "
                "replaces the original.")
    if scan:
        msg += "\n" + scan
    return msg + (("\nNot done: " + "; ".join(errors)) if errors else ""), bool(errors) and not done


def _workbook_scan(path) -> str:
    """After a workbook was recalculated (its values stored in it): every cell holding an error, grouped by sheet,
    and every formula the lint finds wrong, with its cell and text; "" when there is neither. Never raises."""
    try:
        from openpyxl import load_workbook
        from meshpool_harness import xl_cells as XC
        forms = load_workbook(str(path), data_only=False)
        out = [XC.lint_report(XC.lint_workbook(forms, cap=2000))]
        vals = load_workbook(str(path), data_only=True)
        errs = XC.error_cells(vals)
        if errs:
            out.insert(0, XC.error_report(errs))
        return "\n".join(x for x in out if x)
    except Exception as e:  # noqa: BLE001 - a note, never a failed edit
        swallowed(e, "agent.office_mcp_server._workbook_scan")
        return ""


def _csv_scan(src: Path, dst: Path) -> str:
    """A workbook converted to CSV: its error cells (LibreOffice writes Err:5xx codes there) and the lint of the
    source's formulas, and that a CSV holds one sheet (Edita run: the agent exported sheet after sheet to see table B)."""
    import csv
    from openpyxl import load_workbook
    from meshpool_harness import docread
    from meshpool_harness import xl_cells as XC
    notes = []
    try:
        errs = []
        with open(dst, encoding="utf-8", errors="replace", newline="") as fh:
            text = fh.read()
        for i, row in enumerate(csv.reader(io.StringIO(text), delimiter=docread.sniff_delimiter(text)), start=1):
            for j, v in enumerate(row, start=1):
                if XC.is_error(v.strip()):
                    errs.append((f"{XC.col_letter(j)}{i}", v.strip()))
        if errs:
            notes.append(XC.error_report({f"{dst.name} (the sheet exported)": errs}))
        forms = load_workbook(str(src), data_only=False)
        notes.append(XC.lint_report(XC.lint_workbook(forms, cap=2000)))
        if len(forms.sheetnames) > 1:
            notes.append(f"A CSV holds one sheet of {len(forms.sheetnames)}. recalc_and_read returns the computed "
                         "values of any sheet or range (and lists every error cell) without a conversion.")
    except Exception as e:  # noqa: BLE001 - the conversion itself stands
        swallowed(e, "agent.office_mcp_server._csv_scan")
    return "\n".join(x for x in notes if x)


def _sens_row(wb, pattern, sheet=None):
    """(sheet title, row) of the first row whose column A label matches `pattern`."""
    for ws in ([wb[sheet]] if sheet else wb.worksheets):
        for r in range(1, ws.max_row + 1):
            lab = ws.cell(row=r, column=1).value
            if isinstance(lab, str) and re.search(pattern, lab, re.I):
                return ws.title, r
    return None


_SENS_LABELS = {   # what a DCF names its drivers and values when no defined name marks them
    "wacc": r"^(wacc\b|weighted average cost of capital|discount rate)",
    "growth": r"^(terminal|perpetuity|long[- ]?term) growth|^growth rate in perpetuity",
    "shares": r"^(diluted|fully diluted) (weighted )?(average )?shares|^shares outstanding|^diluted shares",
    "per_share": r"^(dcf )?(equity )?(value|price|intrinsic value) per share|^implied (share|value per share)|^value per share",
    "ev": r"^(total )?enterprise value|^ev\b",
    "equity": r"^(total )?equity value|^implied equity value",
}


def _sens_cell(wb, key: str, home: str | None):
    """(sheet, cell) of the value cell next to the first label that names `key`: a number or a formula, in the first
    column to the right of the label, searching the DCF sheet first."""
    sheets = ([wb[home]] if home else []) + [w for w in wb.worksheets if not home or w.title != home]
    for ws in sheets:
        for r in range(1, ws.max_row + 1):
            lab = ws.cell(row=r, column=1).value
            if isinstance(lab, str) and re.search(_SENS_LABELS[key], re.sub(r"\s*\(.*?\)\s*$", "", lab).strip(), re.I):
                for c in (2, 3):
                    v = ws.cell(row=r, column=c).value
                    if isinstance(v, (int, float)) or _is_formula(v):
                        return ws.title, ws.cell(row=r, column=c).coordinate
    return None


def _add_sensitivity(wb, o: dict) -> str:
    """A WACC x terminal growth grid of value per share, written on its own sheet from a DCF already in the workbook.
    The drivers are found by defined name (dcf_wacc, terminal_growth, diluted_shares, dcf_per_share, dcf_ev, dcf_equity) or,
    when the workbook has none, by the label next to each value; the free cash flow row and the discount period row are
    found by label. Every grid cell is a live formula and the centre is checked against the DCF's own value per share."""
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    names = {n.lower(): n for n in wb.defined_names}
    default = {"wacc": "dcf_wacc", "growth": "terminal_growth", "shares": "diluted_shares", "per_share": "dcf_per_share",
               "ev": "dcf_ev", "equity": "dcf_equity"}
    home = o.get("fcf_sheet")
    if not home and "dcf_wacc" in names:
        h = str(wb.defined_names[names["dcf_wacc"]].attr_text).rpartition("!")[0].strip("'")
        home = h if h in wb.sheetnames else None
    if not home:
        home = next((w.title for w in wb.worksheets if re.search(r"dcf|valuation", w.title, re.I)), None)
    nm, missing = {}, []
    for k, d in default.items():
        given = o.get(k) or d
        if given.lower() in names:
            nm[k] = names[given.lower()]
            continue
        hit = _sens_cell(wb, k, home)
        if hit:
            col_, row_ = re.match(r"([A-Z]+)(\d+)", hit[1]).groups()
            nm[k] = f"'{hit[0]}'!${col_}${row_}"
        else:
            missing.append(k)
    if missing:
        raise ValueError("could not find the DCF's " + ", ".join(missing) + ": name those cells (define the names "
                         + ", ".join(default[k] for k in missing) + ") or pass them as " + ", ".join(missing))
    if "equity_vd" in names or "dcf_equity_vd" in names:
        raise ValueError("this DCF rolls its equity value forward to a valuation date; a grid cannot reproduce it here")
    fcf = (_sens_row(wb, r"^unlevered free cash flow", home) or _sens_row(wb, r"^(unlevered )?free cash flow", home)
           or _sens_row(wb, r"^(ufcf|fcff|fcf)\b", home))
    per = _sens_row(wb, r"^discount period|^period|^year (number|index)|^t\b", home)
    if not fcf:
        raise ValueError("could not find the free cash flow row (label it 'Unlevered free cash flow')")
    fws = wb[fcf[0]]
    cols = [c for c in range(2, fws.max_column + 1)
            if isinstance(fws.cell(row=fcf[1], column=c).value, (int, float))
            or _is_formula(fws.cell(row=fcf[1], column=c).value)]
    if len(cols) < 3:
        raise ValueError("the free cash flow row needs at least three forecast years")
    a, z = get_column_letter(cols[0]), get_column_letter(cols[-1])
    q = f"'{fws.title}'!"
    frow, flast = f"{q}${a}${fcf[1]}:${z}${fcf[1]}", f"{q}${z}${fcf[1]}"
    note_t = ""
    if per and per[0] == fcf[0]:
        prow, plast = f"{q}${a}${per[1]}:${z}${per[1]}", f"{q}${z}${per[1]}"
    else:                                          # no period row: year-end discounting, 1 .. N, said on the sheet
        prow, plast = f"COLUMN({q}${a}${fcf[1]}:${z}${fcf[1]})-COLUMN({q}${a}${fcf[1]})+1", f"{len(cols)}"
        note_t = " No discount period row was found, so year-end periods 1 to N were used; the check below shows whether that matches."
    title = o.get("name") or "Sensitivity"
    if title in wb.sheetnames:
        raise ValueError(f"a sheet named {title!r} already exists")
    ws = wb.create_sheet(title)
    ws["A1"] = "Sensitivity: value per share, WACC (rows) x terminal growth (columns)"
    ws["A1"].font = Font(bold=True)
    ws["A3"], ws["B3"] = "WACC step (%)", float(o.get("wacc_step", 0.005))
    ws["A4"], ws["B4"] = "Terminal growth step (%)", float(o.get("g_step", 0.005))
    for c in ("B3", "B4"):
        ws[c].number_format = "0.0%"
        ws[c].font = Font(color="0000FF")
    ws["C3"] = ws["C4"] = "Input: step between rows / columns"
    ws["A6"] = "WACC \\ terminal growth"
    gcols = [get_column_letter(2 + j) for j in range(5)]
    for j, c in enumerate(gcols):
        ws[f"{c}6"] = f"={nm['growth']}+({j}-2)*$B$4"
        ws[f"{c}6"].number_format = "0.0%"
    adj = f"({nm['equity']}-{nm['ev']})"                 # debt, cash and every other claim of the base bridge
    for i in range(5):
        r = 7 + i
        ws[f"A{r}"] = f"={nm['wacc']}+({i}-2)*$B$3"
        ws[f"A{r}"].number_format = "0.0%"
        for c in gcols:
            w, g = f"$A{r}", f"{c}$6"
            ev = f"SUMPRODUCT({frow}/(1+{w})^{prow})+{flast}*(1+{g})/({w}-{g})/(1+{w})^{plast}"
            ws[f"{c}{r}"] = f'=IF({w}<={g},"NM",IF({nm["shares"]}=0,0,({ev}+{adj})/{nm["shares"]}))'
            ws[f"{c}{r}"].number_format = "#,##0.00"
    ws["A13"], ws["B13"] = "Centre of the grid less the DCF value per share (must be 0)", f"=ROUND(D9-{nm['per_share']},6)"
    ws["A14"] = ("Rows read the free cash flow and discount periods on " + fws.title
                 + "; the base case's debt, cash and claims are carried unchanged." + note_t)
    ws.column_dimensions["A"].width = 52
    if "Checks" in wb.sheetnames:
        ck = wb["Checks"]
        ck.append([f"{title}: grid centre equals the DCF value per share", f"='{title}'!B13", '=IF(B%d=0,"OK","CHECK")' % (ck.max_row + 1)])
    return (f"added sheet {title!r}: a 5 x 5 live grid; its centre is checked against the DCF value per share"
            + (" (cell B13 on that sheet)" if True else ""))


def _is_formula(v) -> bool:
    return isinstance(v, str) and v.startswith("=") and len(v) > 1


_A1 = re.compile(r"(?<![A-Za-z0-9_.!'\"])(?:(?:'((?:[^']|'')+)'|([A-Za-z_][A-Za-z0-9_.]*))!)?"
                 r"(\$?)([A-Z]{1,3})(\$?)(\d+)(?::(\$?)([A-Z]{1,3})(\$?)(\d+))?(?![A-Za-z0-9_(])")


def _shift_refs_after_delete(wb, sheet: str, first: int, n: int) -> int:
    """Re-point every formula that reads rows of `sheet` after rows first..first+n-1 were deleted: references to a row
    below move up, references into the deleted rows become #REF! (a range shrinks), as Excel does. openpyxl moves
    the cells but leaves every formula as it was. Returns how many formulas changed."""
    last = first + n - 1
    changed = 0

    def fix_row(r, end=False, single=True):
        if r > last:
            return r - n
        if r < first:
            return r
        if single:
            return None
        return first - 1 if end else first      # range end / start inside the deleted block

    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if not _is_formula(v):
                    continue

                def sub(m, ws=ws):
                    q = (m.group(1) or "").replace("''", "'") or m.group(2)
                    if (q or ws.title) != sheet:
                        return m.group(0)
                    pre = m.group(0)[:m.start(3) - m.start(0)]
                    r1 = int(m.group(6))
                    if m.group(10):
                        r2 = int(m.group(10))
                        a, b = fix_row(r1, False, False), fix_row(r2, True, False)
                        if a is None or b is None or b < a or (r1 >= first and r2 <= last):
                            return pre + "#REF!"
                        return f"{pre}{m.group(3)}{m.group(4)}{m.group(5)}{a}:{m.group(7)}{m.group(8)}{m.group(9)}{b}"
                    a = fix_row(r1)
                    if a is None:
                        return pre + "#REF!"
                    return f"{pre}{m.group(3)}{m.group(4)}{m.group(5)}{a}"
                parts = re.split(r'("(?:[^"]|"")*")', v)            # leave text inside quotes alone
                new = "".join(x if i % 2 else _A1.sub(sub, x) for i, x in enumerate(parts))
                if new != v:
                    c.value = new
                    changed += 1
    return changed


def _broken_formulas(wb) -> list[str]:
    """Cells whose formula shows #REF! or reads its own cell."""
    bad = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if not _is_formula(v):
                    continue
                own = re.search(rf"(?<![A-Za-z0-9_!$]){re.escape(c.column_letter)}\$?{c.row}(?![0-9A-Za-z_(])", v.replace("$", ""))
                if "#REF!" in v or (own and "!" not in v):
                    bad.append(f"{ws.title}!{c.coordinate}")
    return bad


def _docx_words(path) -> int | None:
    """The words a reader sees in a .docx body: tracked deletions (w:delText) are not counted, insertions are."""
    import zipfile
    try:
        with zipfile.ZipFile(str(path)) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return None
    n = 0
    for para in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S):
        text = "".join(re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>", para))
        n += len(text.split())
    return n


_REV_ID = [0]


def _tracked(paragraphs, op: str, find: str, new: str, author: str, mine: set | None = None) -> bool:
    """A real Word revision (w:del and w:ins), so Word shows it as a tracked change to accept or reject. The text may
    lie in plain runs and in runs of an earlier insertion (w:ins), across several runs: a policy with tracked changes
    already in it failed step after step ("not found inside one piece of formatted text"), as only plain runs were
    searched. Text inside an earlier insertion is deleted inside that insertion (w:ins > w:del, as Word writes it), so
    the earlier revision stays as it was; deleted text (w:del) is never matched. `mine`: insertions this edit made,
    which later rounds of the same edit skip."""
    import copy
    import datetime as _dt

    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.text.run import Run
    if not find:
        return False
    mine = mine if mine is not None else set()
    stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _REV_ID[0] += 10                                 # unique revision ids across calls in the same millisecond
    rid = [(int(_dt.datetime.now().timestamp() * 1000) % 100000000) + _REV_ID[0]]
    R, INS, DEL = qn("w:r"), qn("w:ins"), qn("w:del")
    QUIET = {qn("w:proofErr"), qn("w:bookmarkStart"), qn("w:bookmarkEnd"), qn("w:commentRangeStart"),
             qn("w:commentRangeEnd"), qn("w:pPr")}

    def next_id():
        rid[0] += 1
        return str(rid[0])

    def run_like(base, text, deleted=False):
        el = copy.deepcopy(base)
        for ch in list(el):
            if ch.tag != qn("w:rPr"):
                el.remove(ch)
        t = OxmlElement("w:delText" if deleted else "w:t")
        t.set(qn("xml:space"), "preserve")
        t.text = text
        el.append(t)
        return el

    def wrap(tag, child):
        w = OxmlElement(tag)
        w.set(qn("w:id"), next_id())
        w.set(qn("w:author"), author)
        w.set(qn("w:date"), stamp)
        w.append(child)
        return w

    def groups(p):
        """Runs that read as one stretch of text: plain runs and runs of earlier insertions, in order. Deleted text
        and bookmarks are skipped; anything else (a hyperlink, a field, an insertion this edit made) ends a stretch."""
        out, cur = [], []

        def walk(container, box):
            nonlocal cur
            for ch in container:
                if ch.tag == R:
                    cur.append((ch, box))
                elif ch.tag == INS and box is None and ch not in mine:
                    walk(ch, ch)
                elif ch.tag == DEL or ch.tag in QUIET:
                    continue
                elif cur:
                    out.append(cur)
                    cur = []
        walk(p, None)
        if cur:
            out.append(cur)
        return out

    for pp in paragraphs:
        for segs in groups(pp._p):
            texts = [Run(r, pp).text for r, _ in segs]
            whole = "".join(texts)
            if find not in whole:
                continue
            s = whole.index(find)
            e = s + len(find)
            pos, hit = 0, []
            for (r, box), t in zip(segs, texts):
                a, b = max(s, pos), min(e, pos + len(t))
                if a < b:
                    hit.append((r, box, t, a - pos, b - pos))
                pos += len(t)
            if not hit:
                continue
            first, last = hit[0][0], hit[-1][0]
            after_el = None                          # where the new text goes: after the last matched piece
            for r, box, t, a, b in hit:
                before, mid, rest = t[:a], t[a:b], t[b:]
                pieces = []
                if before:
                    pieces.append(run_like(r, before))
                if op == "tracked_insert_after":
                    pieces.append(run_like(r, mid))
                else:
                    pieces.append(wrap("w:del", run_like(r, mid, deleted=True)))
                end = pieces[-1]
                if rest:
                    pieces.append(run_like(r, rest))
                parent = r.getparent()
                at = parent.index(r)
                parent.remove(r)
                for k, el in enumerate(pieces):
                    parent.insert(at + k, el)
                if r is last:
                    after_el = end
            if op in ("tracked_replace", "tracked_insert_after") and new:
                ins = wrap("w:ins", run_like(first if op == "tracked_replace" else last, new))
                mine.add(ins)
                box = after_el.getparent()
                if box.tag == INS:                   # inside an earlier insertion: split it, ours goes between
                    k = box.index(after_el)
                    tail = list(box)[k + 1:]
                    box.addnext(ins)
                    if tail:
                        twin = copy.deepcopy(box)
                        for ch in list(twin):
                            twin.remove(ch)
                        twin.set(qn("w:id"), next_id())
                        for ch in tail:
                            twin.append(ch)
                        ins.addnext(twin)
                else:
                    after_el.addnext(ins)
            return True
    return False


_QA_LINE = re.compile(r"(?im)^[ \t]*\[QA\b[^\]\n]*\].*(?:\n|$)")


def _notes_text(text) -> str:
    """Speaker notes the user asked for, as they wrote them: only [QA] check lines come out. The engine's cleaner
    (engines/forge/notes.py clean) is for notes the engine wrote; on the user's own words it dropped whole sentences
    ("Thank the engine team." became "", and the notes were wiped while the tool said "notes set")."""
    return _QA_LINE.sub("", str(text or "")).strip()


def _docx_paragraphs(doc):
    """Every paragraph of the document once: the body (tables, nested tables and content controls included), then
    each header and footer that has its own text. A header linked to the previous section is the same part, and a
    merged table cell is the same element in several grid cells: listed once, or a replacement is made twice."""
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph
    out, seen = [], set()

    def add(root, parent):
        for p in root.iter(qn("w:p")):
            if p not in seen:
                seen.add(p)
                out.append(Paragraph(p, parent))
    add(doc.element.body, doc._body)
    for sec in doc.sections:
        for hf in (sec.header, sec.footer, sec.first_page_header, sec.first_page_footer, sec.even_page_header,
                   sec.even_page_footer):
            if not hf.is_linked_to_previous:          # reading a linked one would add an empty header part
                add(hf._element, hf)
    return out


def _pptx_paragraphs(shapes) -> list:
    """The text paragraphs of a slide's shapes: text boxes, the shapes inside groups and the cells of tables."""
    out = []
    for sh in shapes:
        if sh._element.tag.endswith("}grpSp") and hasattr(sh, "shapes"):    # group (shape_type raises for some shapes)
            out += _pptx_paragraphs(sh.shapes)
        elif getattr(sh, "has_text_frame", False):
            out += list(sh.text_frame.paragraphs)
        elif getattr(sh, "has_table", False):
            out += [pp for row in sh.table.rows for c in row.cells for pp in c.text_frame.paragraphs]
    return out


def _para_runs(pp) -> list:
    """The runs whose text makes up the paragraph, in order: Word runs inside a hyperlink count too (python-docx's
    .runs leaves them out while .text keeps their text, so offsets from .text pointed at the wrong run)."""
    try:
        from docx.text.paragraph import Paragraph
        from docx.text.run import Run
    except ImportError:
        return list(pp.runs)
    if isinstance(pp, Paragraph):
        return [Run(r, pp) for r in pp._p.xpath("./w:r | ./w:hyperlink/w:r")]
    return list(pp.runs)                                     # PowerPoint: a:r runs (a:br and a:fld hold no run)


def _replace_in_paragraphs(paragraphs, find: str, replace: str) -> int:
    """Replace text keeping the formatting of the run where the match starts (matches may span runs)."""
    if not find:
        return 0
    n = 0
    for pp in paragraphs:
        search = 0                                           # continue after the last replacement: a replacement
        while True:                                          # that contains `find` must not be matched again
            runs = _para_runs(pp)                            # offsets come from the runs themselves: a line break or
            start = "".join(r.text for r in runs).find(find, search)   # field in .text is in no run
            if start < 0:
                break
            pos = 0
            first = None
            for r in runs:
                a, b = pos, pos + len(r.text)
                if first is None and a <= start < b:
                    first, off = r, start - a
                    rest = find
                    take = min(len(rest), b - start)
                    r.text = r.text[:off] + replace + r.text[off + take:]
                    rest = rest[take:]
                elif first is not None and rest:
                    take = min(len(rest), len(r.text))
                    r.text = r.text[take:]
                    rest = rest[take:]
                pos = b
            if first is None:
                break
            n += 1
            search = start + len(replace)
    return n


def _md_inline(s: str) -> str:
    from xml.sax.saxutils import escape
    s = escape(s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![*\w])\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", s)
    s = re.sub(r"`([^`]+)`", r"<font face='Courier'>\1</font>", s)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"<link href='\2' color='#1A56DB'>\1</link>", s)


def _pdf_chart(spec_text: str, font: str):
    """A ```chart block as a native vector chart. JSON: {"type": "bar"|"line"|"pie", "title": str,
    "labels": [...], "values": [...]} or "series": {"name": [...], ...} for several bar or line series."""
    import json as _json
    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.charts.legends import Legend
    from reportlab.graphics.charts.linecharts import HorizontalLineChart
    from reportlab.graphics.charts.piecharts import Pie
    from reportlab.graphics.shapes import Drawing, String
    from reportlab.lib import colors
    try:
        spec = _json.loads(spec_text)
    except ValueError as e:
        raise ValueError(f"chart block is not JSON: {e}") from None
    labels = [str(x) for x in spec.get("labels") or []]
    series = spec.get("series") or ({"": spec["values"]} if "values" in spec else {})
    if not labels or not series:
        raise ValueError('chart block needs "labels" and "values" (or "series")')
    data = [[float(v) for v in vals] for vals in series.values()]
    if any(len(d) != len(labels) for d in data):
        raise ValueError("every chart series needs one value per label")
    kind = str(spec.get("type") or "bar").lower()
    palette = [colors.HexColor(c) for c in ("#1A56DB", "#E3A008", "#0E9F6E", "#E02424", "#7E3AF2", "#6B7280")]
    w, h = 440, 230
    d = Drawing(w, h)
    if spec.get("title"):
        d.add(String(w / 2, h - 14, str(spec["title"]), fontName=font, fontSize=11, textAnchor="middle"))
    if kind == "pie":
        c = Pie()
        c.x, c.y, c.width, c.height = 140, 15, 170, 170
        c.data, c.labels = data[0], labels
        for k in range(len(labels)):
            c.slices[k].fillColor = palette[k % len(palette)]
    else:
        c = HorizontalLineChart() if kind == "line" else VerticalBarChart()
        c.x, c.y, c.width, c.height = 50, 35, w - 80, h - 70
        c.data = data
        c.categoryAxis.categoryNames = labels
        c.categoryAxis.labels.fontName = c.valueAxis.labels.fontName = font
        c.valueAxis.valueMin = min(0, min(min(x) for x in data))
        for k in range(len(data)):
            if kind == "line":
                c.lines[k].strokeColor = palette[k % len(palette)]
                c.lines[k].strokeWidth = 2
            else:
                c.bars[k].fillColor = palette[k % len(palette)]
        if len(data) > 1:
            lg = Legend()
            lg.x, lg.y, lg.fontName = w - 10, h - 30, font
            lg.alignment = "right"
            lg.colorNamePairs = [(palette[k % len(palette)], n) for k, n in enumerate(series)]
            d.add(lg)
    d.add(c)
    return d


def _pdf_image(src: str, max_w: float, max_h: float | None = None):
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image
    path = _resolve(src)
    if not path.exists():
        raise ValueError(f"image not found: {src}")
    if not _readable(path):
        raise ValueError(f"{src} is outside the project folder")
    iw, ih = ImageReader(str(path)).getSize()
    scale = min(1.0, max_w / iw, (max_h / ih) if max_h else 1.0)   # a tall picture fits the page's height too
    return Image(str(path), width=iw * scale, height=ih * scale)


def _pdf_plain(s: str) -> str:
    """Markdown inline text with its markers taken out: what a paragraph shows when its formatting cannot be read."""
    s = re.sub(r"\[([^\]]+)\]\((?:https?://[^)]+)\)", r"\1", s)
    return re.sub(r"\*\*|(?<![*\w])\*|\*(?![*\w])|`", "", s)


def _pdf_reason(e: BaseException) -> str:
    """A PDF build failure in plain words, for the agent and the user (ReportLab's own words name its internals)."""
    name, msg = type(e).__name__, str(e)
    if name == "LayoutError" or "too large" in msg:
        return "a table or picture is too large to fit on one page"
    if "paraparser" in msg or "parse" in msg.lower():
        return "some text formatting could not be read"
    return f"{name}: {msg.splitlines()[0][:200]}" if msg else name


def _pdf_fit(flow: list, aw: float, ah: float, style) -> tuple[list, int]:
    """The flow with each part that can fit on no page (wider or taller than the page, and not one that splits
    across pages) replaced by a short note; and how many parts were left out."""
    from reportlab.platypus import Paragraph
    out, n = [], 0
    for f in flow:
        try:
            w, h = f.wrap(aw, ah)
            fits = w <= aw + 1 and (h <= ah or bool(f.split(aw, ah)))
        except Exception:  # noqa: BLE001 - a part that cannot even be measured is left out too
            fits = False
        if fits:
            out.append(f)
        else:
            n += 1
            out.append(Paragraph("<i>[A part too large for the page was left out here.]</i>", style))
    return out, n


def _rtl_para_class():
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import Paragraph
    from xml.sax.saxutils import escape
    from meshpool_harness import rtl as RTL

    class RTLParagraph(Paragraph):
        """A paragraph with Arabic or Hebrew in it, broken into lines at the width it is given and each line drawn in
        its visual order (meshpool_harness/rtl.py): ReportLab has no right-to-left layout of its own without rlbidi
        and uharfbuzz. Bold and italic inside such a paragraph are not kept."""

        def __init__(self, text, style, bulletText=None, frags=None, **kw):
            if frags is not None or text is None:     # a part made by split(): its lines are already laid out
                self._logical = None
                Paragraph.__init__(self, text, style, bulletText=bulletText, frags=frags, **kw)
                return
            self._logical = re.sub(r"\s+", " ", text).strip()
            Paragraph.__init__(self, escape(RTL.visual(self._logical)), style)

        def wrap(self, availWidth, availHeight):
            if self._logical is None:
                return Paragraph.wrap(self, availWidth, availHeight)
            st = self.style
            room = max(20.0, availWidth - st.leftIndent - st.rightIndent)
            lines = RTL.wrap(self._logical, lambda t: stringWidth(t, st.fontName, st.fontSize), room)
            Paragraph.__init__(self, "<br/>".join(escape(x) for x in lines), st)
            return Paragraph.wrap(self, availWidth, availHeight)

    return RTLParagraph


def make_pdf(markdown: str, filename: str = "document.pdf", title: str | None = None, _named: bool | None = None,
             paper: str | None = None):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4, LETTER
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import ListFlowable, ListItem, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape
    from meshpool_harness import rtl as RTL
    name = _safe_name(filename, "document.pdf", ".pdf")
    markdown, title = _clean_md(markdown), _clean(title) or None
    if not markdown.strip():
        return ("Not made: the call had no text, so no PDF was written. Call make_pdf again with the whole text as "
                "Markdown in `markdown`.", True)
    markdown = _drop_title_heading(markdown, title)
    page = LETTER if page_size(paper) == "Letter" else A4
    st = getSampleStyleSheet()
    reg, bold = _pdf_font(markdown + (title or ""))
    for k in ("Title", "BodyText", "Heading1", "Heading2", "Heading3", "Heading4", "Code"):
        st[k].fontName = bold if k.startswith(("Title", "Heading")) else reg
    RTLParagraph = _rtl_para_class() if RTL.has_rtl(markdown + (title or "")) else None
    lost = {"markup": 0}

    def para(text: str, style, wrap_tag: str = ""):
        """One paragraph of Markdown inline text. Right-to-left text is laid out by RTLParagraph; formatting that
        ReportLab cannot read (unbalanced ** and *) is dropped from that paragraph instead of failing the PDF."""
        if RTLParagraph is not None and RTL.has_rtl(text):
            if RTL.is_rtl(text):
                style = style.clone(style.name + "-rtl", alignment=TA_RIGHT)
            return RTLParagraph(_pdf_plain(text), style)
        try:
            inner = _md_inline(text)
            return Paragraph(f"<{wrap_tag}>{inner}</{wrap_tag}>" if wrap_tag else inner, style)
        except ValueError:
            lost["markup"] += 1
            return Paragraph(escape(_pdf_plain(text)), style)

    def compose():
        """The PDF's parts, or (message, True) when a chart or picture block cannot be made at all."""
        flow = [para(title, st["Title"])] if title else []
        lines = markdown.replace("\r\n", "\n").split("\n")
        i, bullets, numbered = 0, [], [False]

        def flush():
            if bullets:
                flow.append(ListFlowable([ListItem(para(b, st["BodyText"])) for b in bullets],
                                         bulletType="1" if numbered[0] else "bullet", leftIndent=14,
                                         bulletFontName=reg))
                bullets.clear()
        while i < len(lines):
            s = lines[i].strip()
            if s.startswith("```"):
                flush()
                block = []
                i += 1
                while i < len(lines) and not lines[i].strip().startswith("```"):
                    block.append(lines[i])
                    i += 1
                lang = s[3:].strip().lower()
                if lang == "chart":
                    try:
                        flow += [_pdf_chart("\n".join(block), reg), Spacer(1, 8)]
                    except (ValueError, KeyError, TypeError) as e:
                        return _err(e, "add_chart", "Could not draw the chart: ") + ". Nothing was saved.", True
                else:
                    flow.append(Preformatted("\n".join(block), st["Code"]))
            elif s.startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{3,}", lines[i + 1]):
                flush()
                raw = []
                while i < len(lines) and lines[i].strip().startswith("|"):
                    if not re.match(r"^\s*\|?\s*:?-{3,}", lines[i]):
                        raw.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                    i += 1
                w = max(len(r) for r in raw)
                raw = [r + [""] * (w - len(r)) for r in raw]
                if RTLParagraph is not None and RTL.is_rtl(" ".join(c for r in raw for c in r)):
                    raw = [r[::-1] for r in raw]             # a right-to-left table starts on the right
                rows = [[para(c, st["BodyText"]) if c else "" for c in r] for r in raw]
                t = Table(rows, repeatRows=1, hAlign="LEFT")
                t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C9D3E0")),
                                       ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF3FA")),
                                       ("VALIGN", (0, 0), (-1, -1), "TOP")]))
                flow += [t, Spacer(1, 8)]
                continue
            elif re.match(r"^!\[[^\]]*\]\([^)]+\)\s*$", s):
                flush()
                src = re.match(r"^!\[[^\]]*\]\(([^)]+)\)", s).group(1).strip()
                try:
                    flow += [_pdf_image(src, page[0] - 4 * cm, page[1] - 5 * cm), Spacer(1, 8)]
                except ValueError as e:
                    return _err(e, "add_image", "Could not add the image: ") + ". Nothing was saved.", True
            elif re.match(r"^#{1,6}\s", s):
                flush()
                lvl = len(s) - len(s.lstrip("#"))
                flow.append(para(s[lvl:].strip(), st["Heading%d" % min(lvl, 4)]))
            elif re.match(r"^([-*+]|\d+[.)])\s", s):
                num = bool(re.match(r"^\d+[.)]\s", s))
                if bullets and num != numbered[0]:
                    flush()                                  # a numbered list after a bulleted one starts a new list
                numbered[0] = num
                bullets.append(re.sub(r"^([-*+]|\d+[.)])\s+", "", s))
            elif s.startswith(">"):
                flush()
                flow.append(para(s.lstrip("> "), st["BodyText"], wrap_tag="i"))
            elif s:
                flush()
                lines_ = [s]
                while i + 1 < len(lines) and lines[i + 1].strip() and not re.match(r"^(#|[-*+]\s|\d+[.)]\s|\||```|>)", lines[i + 1].strip()):
                    i += 1
                    lines_.append(lines[i].strip())
                flow.append(para(" ".join(lines_), st["BodyText"]))
            else:
                flush()
            i += 1
        flush()
        return flow

    flow = compose()
    if isinstance(flow, tuple):
        return flow
    path = _dest(filename, "document.pdf", ".pdf", _named, subject=title or markdown[:160])

    def build(parts):
        SimpleDocTemplate(str(path), pagesize=page, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm,
                          bottomMargin=2 * cm, title=title or name).build(parts)

    note = ""
    try:
        build(flow)
    except Exception as e:  # noqa: BLE001 - ReportLab's LayoutError and markup errors: said plainly, then one retry
        why = _pdf_reason(e)
        swallowed(e, "agent.office_mcp_server.make_pdf")
        # once more, without the parts that fit on no page (a fresh flow: the failed build used the first one up)
        fitted, n = _pdf_fit(compose(), page[0] - 4 * cm - 12, page[1] - 4 * cm - 12, st["BodyText"])
        try:
            build(fitted)
        except Exception as e2:  # noqa: BLE001
            swallowed(e2, "agent.office_mcp_server.make_pdf.retry")
            try:
                Path(path).unlink(missing_ok=True)       # a free name from _dest: only ours to remove
            except OSError:
                pass
            return (f"The PDF could not be made: {_pdf_reason(e2)}. Nothing was saved. Make that part smaller (fewer "
                    "columns, shorter cells, a smaller picture) and call make_pdf again.", True)
        note = (f" The first try failed because {why}, so it was made again with {n} part{'s' if n != 1 else ''} "
                "left out; tell the user which part is missing and offer to add it in a smaller form.") if n else \
            f" The first try failed because {why}; the second try worked."
    if lost["markup"]:
        k = lost["markup"]
        note += (f" {k} paragraph{'s' if k != 1 else ''} had formatting the PDF maker could not read (unbalanced ** or "
                 f"*, or a link with a quote mark in it), so {'they show' if k != 1 else 'it shows'} as plain text.")
    return f"Saved the PDF: {path}{note}", False


# Seconds for a whole convert_document call, every LibreOffice attempt together. The kept LibreOffice and then a
# one-off run each had 300 s, so a call that hung took 600 s or more, past the time a client waits for an answer, and
# the agent heard nothing. One shared deadline under that wait keeps the call answering with a plain message.
CONVERT_TIMEOUT = 240
CONVERT_MIN_TRY = 20                          # a one-off run needs at least this long to be worth starting


def _run_soffice(cmd: list, timeout: float) -> subprocess.CompletedProcess:
    """Run LibreOffice in its own process group (a console-less new group on Windows), so a timeout ends soffice and
    the soffice.bin it starts, not only the launcher (which left soffice.bin holding the pipes open), in the clean
    environment every LibreOffice run gets (lo_run.run_soffice). Raises TimeoutExpired once the whole tree is
    gone."""
    from meshpool_harness import lo_run
    return lo_run.run_soffice(cmd, timeout)


def _soffice() -> str | None:
    from meshpool_harness import office_runtime      # the copy bundled in the app (never the system's)
    return office_runtime.find_soffice()


_CONVERT_NEXT = ("Run convert_document once more: LibreOffice is often slow the first time. If it fails again, tell "
                 "the user plainly that the file was not converted and why.")


def convert_document(path: str, to: str = "pdf", output: str | None = None):
    src = _resolve(path)
    if not src.exists():
        return f"File not found: {src}", True
    to = to.lower().lstrip(".")
    if src.suffix.lower() in (".md", ".txt") and to in ("pdf", "docx"):
        text = src.read_text(encoding="utf-8", errors="replace")      # a conversion keeps the words as they are:
        if to == "pdf":                                                # no clarity rewrite
            return make_pdf(text, output, _named=True) if output else make_pdf(text, src.stem + ".pdf", _named=False)
        if output:
            return make_document(text, output, _clarity=False, _named=True, brand="")
        return make_document(text, src.stem + ".docx", _clarity=False, _named=False, brand="")
    infilter: list[str] = []
    if src.suffix.lower() == ".pdf":
        # LibreOffice opens a PDF in Draw, which has no Word export ("no export filter"). Opened as a text document
        # it can write Word, ODT or RTF: the words and tables come across, the layout is approximate.
        if to in ("docx", "odt", "rtf"):
            infilter = ["--infilter=writer_pdf_import"]
        elif to not in ("png", "jpg", "jpeg", "svg"):
            return (f"A PDF can be converted to Word (docx, odt, rtf) or to a picture (png, jpg, svg), not to {to}. "
                    "Use read_document to read it, then make_spreadsheet or make_deck to build that file."), True
    from meshpool_harness import lo_run
    damaged = lo_run.bad_input(src)
    if damaged:          # LibreOffice would read it as text for minutes, or fail; running it again changes nothing
        return (f"{src.name} was not converted: {damaged}. Ask the user for an undamaged copy of the file."), True
    exe = _soffice()
    if not exe:
        from meshpool_harness import office_runtime
        return (f"Converting Office files needs meshpool's LibreOffice, which is not available: "
                f"{office_runtime.missing_reason()}. Or build the file directly with make_pdf, make_document, "
                "make_deck or make_spreadsheet."), True
    # A throwaway profile: LibreOffice already open on this computer (or a second conversion at the same time) holds
    # the default profile's lock, and the headless run then hands the job over and makes nothing.
    import shutil
    import tempfile
    from meshpool_harness import lo_session
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory(prefix="meshpool-lo-convert-") as profile:
        # the kept LibreOffice first (no new process); a one-off run with its own profile when it is not available:
        # without one, a LibreOffice the user has open took the job over and then quit
        ends = time.monotonic() + CONVERT_TIMEOUT
        made = lo_session.convert(exe, str(src), to, tmp, CONVERT_TIMEOUT,
                                  infilter=infilter[0].split("=", 1)[1] if infilter else "")
        if made is None:
            left = ends - time.monotonic()
            if left < min(CONVERT_MIN_TRY, CONVERT_TIMEOUT / 2):
                return (f"Converting {src.name} took longer than {CONVERT_TIMEOUT} seconds and was stopped, so it was "
                        f"not converted. {_CONVERT_NEXT}"), True
            try:
                r = _run_soffice([exe, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless", *infilter,
                                  "--convert-to", to, "--outdir", tmp, str(src)], left)
            except subprocess.TimeoutExpired:
                # LibreOffice that hangs (a slow first start, a Mac) is as likely as a damaged file: neither is
                # guessed, and the agent is told what to do next, never that it can be ignored (0.0.23)
                return (f"Converting {src.name} took longer than {CONVERT_TIMEOUT} seconds and was stopped, so it was "
                        f"not converted. {_CONVERT_NEXT}"), True
            made = Path(tmp) / (src.stem + "." + to)
            if r.returncode != 0 or not made.exists():
                from meshpool_harness import lo_run
                why = lo_run.failure_reason(r.returncode, r.stderr or r.stdout or "", exe)
                return f"LibreOffice could not convert {src.name}: {why}\nIt was not converted. {_CONVERT_NEXT}", True
        key = (_scope(), str(src.resolve()), to)
        with _convert_lock(key):
            dst = _own_conversion(key, output) or _dest(output, made.name, "." + to, bool(output))
            shutil.move(str(made), str(dst))
            _remember_conversion(key, dst)
    if src.suffix.lower() in (".xlsx", ".xlsm") and to == "csv":
        scan = _csv_scan(src, Path(dst))
        if scan:
            return _capped(f"Saved: {dst}\n{scan}", src, "convert"), False
    return f"Saved: {dst}", False


# The file each conversion made, per (chat, source, format): a conversion of the same source in the same chat replaces
# its own earlier output instead of adding "name (2).pdf" (Sara: two identical calls made Board_Update_Q3.pdf and
# Board_Update_Q3 (2).pdf). Only while that file still holds what the conversion wrote: one the user changed stays.
CONVERTED: dict = {}
CONVERTED_MAX = 1000                  # conversions remembered (the server runs for days); the oldest go first
_CONVERT_LOCKS: dict = {}             # key -> [lock, users]: only while a conversion of that key holds or waits for it
_CONVERT_GUARD = threading.Lock()


@contextlib.contextmanager
def _convert_lock(key):
    """One conversion of a (chat, source, format) at a time. The lock is dropped once nobody holds or waits for it,
    so the table does not grow with every file ever converted."""
    with _CONVERT_GUARD:
        gate = _CONVERT_LOCKS.get(key)
        if gate is None:
            gate = _CONVERT_LOCKS[key] = [threading.Lock(), 0]
        gate[1] += 1
    try:
        with gate[0]:
            yield
    finally:
        with _CONVERT_GUARD:
            gate[1] -= 1
            if gate[1] == 0 and _CONVERT_LOCKS.get(key) is gate:
                del _CONVERT_LOCKS[key]


def _remember_conversion(key, dst: Path) -> None:
    sha = _sha_of(dst)
    with _CONVERT_GUARD:
        CONVERTED.pop(key, None)                      # the newest last: the oldest go first past CONVERTED_MAX
        CONVERTED[key] = (str(dst), sha)
        while len(CONVERTED) > CONVERTED_MAX:
            CONVERTED.pop(next(iter(CONVERTED)))


def _sha_of(p: Path) -> str:
    import hashlib
    try:
        return hashlib.sha1(Path(p).read_bytes()).hexdigest()
    except OSError:
        return ""


def _own_conversion(key, output: str | None) -> Path | None:
    prev = CONVERTED.get(key)
    if not prev:
        return None
    old = Path(prev[0])
    if output and Path(str(output)).name != old.name:
        return None                                  # a different name was asked for: a file of its own
    if old.is_file() and _sha_of(old) == prev[1]:
        return old
    return None


def find_icon(query: str = "", set: str | None = None, limit: int = 8, style: str | None = None,
              list_sets: bool = False):
    """Icons from the bundled sets that fit a meaning, best first, each with its set, licence and style; or, with
    list_sets, the sets themselves (read-only)."""
    if str(APP) not in sys.path:
        sys.path.insert(0, str(APP))
    from engines import icons as IC
    try:
        if list_sets or not str(query or "").strip():
            rows = IC.sets(style=style or None)
            lines = [f"{r['set']:<22} {r['count']:>5} icons  {r['kind']:<8} {r['license']:<10} {r['style']}"
                     + ("  (main style)" if r["primary"] else "") for r in rows]
            return ("Icon sets (set, icons, style, licence, look). Use one set for the whole deck; pass it as `set` "
                    "here and as icon_set for a deck:\n" + "\n".join(lines)), False
        rows = IC.search(query, set=set or None, limit=max(1, min(int(limit or 8), 40)), style=style or None)
    except ValueError as e:
        return _err(e, "office"), True
    if not rows:
        return f"No icon matches {query!r}. Try a simpler word (money, growth, risk, people, time).", False
    lines = [f"{r['set']}:{r['name']}  score {r['score']}  {r['style']}, {r['license']}  {r['path']}"
             + (f"  tags: {', '.join(r['tags'][:5])}" if r["tags"] else "") for r in rows]
    return ("Use one set for the whole deck. Best matches (set:name, score, style, licence, SVG path):\n"
            + "\n".join(lines)), False


# ---------------------------------------------------------------- edit helpers (engines/forge/edits.py)
# For an agent changing a deck or workbook itself: the same measurements and colours the engines and checks use.
def _edits():
    if str(APP) not in sys.path:
        sys.path.insert(0, str(APP))
    from engines.forge import edits
    return edits


def _edit_in_place(path: str, exts: tuple, fn, create: bool = False):
    """Run fn(part) on a part file copied from `path` and move it into place, with edit_office_file's rules: a file
    outside the project folder, one open in another app, or a workbook openpyxl would lose parts of gets a copy
    '<name> (edited).<ext>' instead. Returns (text, result of fn), or (text, True) when nothing was changed."""
    import shutil
    p = _resolve(path)
    if p.suffix.lower() not in exts:
        return f"This works on {' and '.join(exts)} files.", True
    if not p.exists() and not (create and _in_project(p)):
        return f"File not found: {p}", True
    why, out = "", p
    if p.exists():
        lost = _xlsx_lost_parts(p) if p.suffix.lower() in (".xlsx", ".xlsm") else []
        busy = _open_in(p)[0]
        if not _in_project(p):
            why = "it is outside the project folder"
        elif lost:
            why = f"openpyxl would drop its {', '.join(lost)}"
        elif busy:
            why = f"it is open in {busy}"
        if why:
            out = _free(p.with_name(f"{p.stem} (edited){p.suffix}"))
    part = out.with_name(f".{out.stem}.{os.getpid()}.{threading.get_ident()}.part{out.suffix}")
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():
            shutil.copyfile(p, part)
        res = fn(str(part))
        if out == p and p.exists():
            shutil.copymode(p, part)                 # in place: the file keeps its permissions
        os.replace(part, out)
    except (ValueError, KeyError, TypeError) as e:
        part.unlink(missing_ok=True)
        return _err(e, "change_file", f"Did not change {p.name}: "), True
    except Exception as e:  # noqa: BLE001
        part.unlink(missing_ok=True)
        return _err(e, "change_file", f"Could not change {p.name}: "), True
    head = (f"Did not change {p.name} in place: {why}. Saved a copy as {out}; the original is unchanged."
            if out != p else f"Changed {out}. Undo in meshpool takes this change back.")
    return head, res


def fit_text(text: str, width_in: float, height_in: float, font: str = "Calibri", bold: bool = False,
             max_pt: float = 28, title: bool = False):
    try:
        r = _edits().fit_text(text, float(width_in), float(height_in), font or "Calibri", bool(bold),
                              float(max_pt or 28), title=bool(title))
    except (ValueError, TypeError) as e:
        return _err(e, "office"), True
    if r["fits"]:
        return (f"{r['size_pt']:g} pt fits: {r['lines']} line(s), {r['height_in']:g} in of {float(height_in):g} in "
                f"(measured with {font or 'Calibri'}'s own metrics)."), False
    return (f"Does not fit at the {r['min_pt']:g} pt floor: {r['lines']} line(s) need {r['height_in']:g} in of "
            f"{float(height_in):g} in. Cut words, split the text or give it a bigger box; never go below "
            f"{r['min_pt']:g} pt."), False


def place_on_grid(col: int = 1, span: int = 24, deck: str | None = None):
    try:
        if deck:
            p = _resolve(deck)
            if not _readable(p) or not p.is_file():
                return f"{deck}: not a deck in the project folder.", True
        E = _edits()
        g = E.grid(str(_resolve(deck)) if deck else None)
        r = E.place_on_grid(int(col), int(span), g=g)
    except (ValueError, TypeError) as e:
        return _err(e, "office"), True
    return (f"left_in {r['left_in']:g}, width_in {r['width_in']:g} (columns {int(col)} to {int(col) + int(span) - 1} "
            f"of {g['columns']}; column {g['column_in']:g} in, gutter {g['gutter_in']:g} in, content area "
            f"{g['left']:g} to {g['right']:g} in)."), False


def _grid_box(deck: str, col, span, left_in, width_in):
    if left_in is not None and width_in is not None:
        return float(left_in), float(width_in)
    E = _edits()
    p = _resolve(deck)
    r = E.place_on_grid(int(col or 1), int(span or 24), g=E.grid(str(p) if p.is_file() else None))
    return r["left_in"], r["width_in"]


def add_chart(deck: str, slide: int, kind: str, categories: list | None = None, series: dict | None = None,
              top_in: float = 1.5, height_in: float = 4.5, col: int = 1, span: int = 24,
              left_in: float | None = None, width_in: float | None = None, title: str = "", number_format: str = ""):
    try:
        left, width = _grid_box(deck, col, span, left_in, width_in)
    except (ValueError, TypeError, OSError) as e:
        return _err(e, "office"), True
    E = _edits()
    head, res = _edit_in_place(deck, (".pptx",), lambda f: E.add_chart(
        f, slide, kind, list(categories or []), dict(series or {}), left, float(top_in), width, float(height_in),
        title=title or "", number_format=number_format or ""))
    if res is True:
        return head, True
    return (f"{head}\nA native {res['kind']} chart on slide {res['slide']} ({res['series']} series, {res['points']} "
            f"points), its data editable in PowerPoint; at {left:g}, {float(top_in):g} in, {width:g} x "
            f"{float(height_in):g} in. Run check_deck on the deck."), False


def add_table(deck: str, slide: int, rows: list, top_in: float = 1.5, height_in: float = 4.0, col: int = 1,
              span: int = 24, left_in: float | None = None, width_in: float | None = None, header: bool = True):
    try:
        left, width = _grid_box(deck, col, span, left_in, width_in)
    except (ValueError, TypeError, OSError) as e:
        return _err(e, "office"), True
    E = _edits()
    head, res = _edit_in_place(deck, (".pptx",), lambda f: E.add_table(
        f, slide, rows, left, float(top_in), width, float(height_in), header=header is not False))
    if res is True:
        return head, True
    fit = (f"{res['size_pt']:g} pt, the largest size that fits, each row as tall as its text ({res['height_in']:g} in "
           "in all)" if res["fits"] else
           f"{res['size_pt']:g} pt, the floor, and it is still {res['height_in']:g} in tall, more than the "
           f"{float(height_in):g} in given: cut rows or words, or split the table")
    gaps = "; ".join(f"row{'s' if len(v) > 1 else ''} {', '.join(map(str, v))} of '{k}'"
                     for k, v in list((res.get("blank") or {}).items())[:4])
    gaps = (f" Blank cells: {gaps}. Fill each from the sources, or drop that column (and say what it held in a "
            "footnote): a table never goes out with blank cells.") if gaps else ""
    probs = res.get("problems") or []
    probs = (" Table problems check_deck will fail: " + "; ".join(probs[:4]) + ". Fix the rows and add the table "
             "again (the deck-tables skill has the rules).") if probs else ""
    return (f"{head}\nA native table on slide {res['slide']}: {res['rows']} rows x {res['columns']} columns at {fit}."
            f"{gaps}{probs} Run check_deck on the deck."), False


def write_cells(path: str, sheet: str, cells: list):
    E = _edits()
    head, res = _edit_in_place(path, (".xlsx", ".xlsm"), lambda f: E.write_cells(f, sheet, cells), create=True)
    if res is True:
        return head, True
    return (f"{head}\n{res['written']} cell(s) on {res['sheet']}: {res['input']} input (blue on yellow), "
            f"{res['formula']} formula (black), {res['link']} link (green), {res['label']} label. Formulas are "
            "stored as formulas: call recalc_values for their results."), False


def recalc_values(path: str, refs: list):
    return recalc_and_read(path, cells=list(refs or []))


# Labels of the rows a valuation, budget or model is read for, when recalc_and_read is given no cells
_KEY_ROW = re.compile(r"(?i)value per share|per share|share price|target price|equity value|enterprise value|"
                      r"\bimplied\b|upside|\birr\b|\bmoic\b|money multiple|multiple of money|\bnpv\b|\bwacc\b|"
                      r"discount rate|cost of (?:equity|capital)|terminal (?:value|growth)|net debt|\btotal\b|"
                      r"all checks|master (?:check|flag)|^checks?\b")


def _recalculated(p: Path, tmp: str) -> tuple[str | None, str]:
    """(path of the recalculated copy in tmp, "") or (None, why it could not be made). One recalculation path for
    every office tool: engines.sheets.qa.recalc (the kept LibreOffice, its content cache, one deadline)."""
    from engines.sheets.qa import recalc
    from meshpool_harness import office_runtime
    from meshpool_harness.lo_run import RunFailed
    try:
        return recalc(str(p), tmp), ""
    except (RunFailed, subprocess.TimeoutExpired) as e:
        return None, f"LibreOffice could not recalculate the workbook: {e}"
    except RuntimeError as e:
        if not office_runtime.is_unavailable(e):
            raise
        return None, str(e) or office_runtime.unavailable_reason()


def _names(wb) -> dict:
    """{defined name: destination text}, workbook names first, then each sheet's own."""
    out: dict = {}
    try:
        items = list(wb.defined_names.items())
    except AttributeError:
        items = [(d.name, d) for d in wb.defined_names.definedName]
    for ws in wb.worksheets:
        try:
            items += list(ws.defined_names.items())
        except AttributeError:
            pass
    for n, d in items:
        out.setdefault(n, str(d.attr_text or ""))
    return out


def _cell_line(fws, vws, sheet: str, coord: str, label: str = "") -> str:
    from meshpool_harness import xl_cells as XC
    f = fws[coord].value
    v = vws[coord].value
    head = f"{XC.quote_sheet(sheet)}!{coord}" + (f" ({label})" if label else "")
    if isinstance(f, str) and f.startswith("="):
        ft = f if len(f) <= 160 else f[:157] + "..."
        return f"{head} = {XC.show(v) if v is not None else '(empty)'}   [{ft}]"
    return f"{head} = {XC.show(v if v is not None else f) or '(empty)'}"


def _key_rows(fws, vws, cap: int = 15) -> list[str]:
    """Rows whose label (column A to C) names a key output, with their values (at most 8 a row)."""
    from meshpool_harness import xl_cells as XC
    out = []
    for r in range(1, min(fws.max_row or 0, 3000) + 1):
        label, lc = None, 0
        for c in range(1, 4):
            v = fws.cell(r, c).value
            if isinstance(v, str) and v.strip() and not v.startswith("="):
                label, lc = v.strip(), c
                break
        if not label or len(label) > 80 or not _KEY_ROW.search(label):
            continue
        vals = []
        for c in range(lc + 1, (fws.max_column or lc) + 1):
            f, v = fws.cell(r, c).value, vws.cell(r, c).value
            if (f is None and v is None) or (isinstance(v, str) and not XC.is_error(v)) or \
                    (v is None and not (isinstance(f, str) and f.startswith("="))):
                continue                                    # notes and labels beside the figures are not outputs
            vals.append(f"{XC.col_letter(c)}{r}={XC.show(v) if v is not None else '(no value)'}")
            if len(vals) >= 8:
                break
        if vals:
            out.append(f"{XC.quote_sheet(fws.title)} row {r} {label}: " + ", ".join(vals))
            if len(out) >= cap:
                break
    return out


def recalc_and_read(path: str, cells: list | str | None = None, sheet: str | None = None, save: bool = False):
    """Recalculate a workbook in LibreOffice (a copy in a temporary folder: the user's file is not changed) and
    read back computed values: `cells` ("'Sheet'!B4", ranges, defined names), or a whole `sheet`, or with neither
    the defined names and the labelled key outputs. Every recalculation also lists every error cell and every
    formula the lint finds wrong (Edita run: about 40 steps went to soffice --convert-to csv because no tool did
    this). save=True stores the results in the file's formula cells that have none (xl_values.fill: formulas and
    styles unchanged, as meshpool does at the end of a turn)."""
    import tempfile
    from openpyxl import load_workbook
    from meshpool_harness import docread
    from meshpool_harness import xl_cells as XC
    p = _resolve(path)
    if not _readable(p) or not p.is_file():
        return f"{path}: not a workbook in the project folder.", True
    if p.suffix.lower() not in (".xlsx", ".xlsm"):
        return f"{p.name} is not an .xlsx or .xlsm workbook.", True
    refs = [str(x) for x in cells] if isinstance(cells, list) else docread.split_refs(cells or "")
    forms = load_workbook(str(p), data_only=False)
    lint = XC.lint_workbook(forms, cap=2000)
    with tempfile.TemporaryDirectory(prefix="mh-recalc-") as tmp:
        made, why = _recalculated(p, tmp)
        if made is None:
            note = XC.lint_report(lint)
            return (f"Values not checked: {why.rstrip('.')}; the formulas were not recalculated, so their values were "
                    "not checked." + (f"\n{note}" if note else "")), False
        vals = load_workbook(made, data_only=True)
    lines = [f"Recalculated by LibreOffice (the file itself is unchanged): {p.name}",
             XC.error_report(XC.error_cells(vals))]        # first: an error cell makes every value it feeds wrong
    note = XC.lint_report(lint)
    if note:
        lines.append(note)
    names = _names(forms)
    upper = {n.upper(): n for n in names}
    want_sheet = XC.match_sheet(forms.sheetnames, sheet) if sheet else None
    if sheet and want_sheet is None:
        lines.append(f"No sheet named {sheet!r}. Sheets: {', '.join(forms.sheetnames)}")
    for ref in refs:
        if "!" not in ref and ref.upper() in upper and not XC.is_range(ref):      # a defined name
            dest = names[upper[ref.upper()]]
            if "!" not in dest or "#REF!" in dest:
                lines.append(f"{ref}: defined name pointing at {dest or 'nothing'}, not a cell")
                continue
            lines.append(f"{ref} -> {dest}")
            ref = dest.split(",")[0]
        sh, rng = XC.parse_ref(ref, want_sheet)
        name = XC.match_sheet(forms.sheetnames, sh) if sh else forms.sheetnames[0]
        if name is None:
            lines.append(f"{ref}: no sheet named {sh!r}. Sheets: {', '.join(forms.sheetnames)}")
            continue
        if not XC.is_range(rng):
            lines.append(f"{ref}: not a cell, range or defined name of this workbook")
            continue
        fws, vws = forms[name], vals[name]
        if ":" in rng:
            try:
                lines.append(f"\n## {XC.quote_sheet(name)}!{rng}\n" + XC.range_text(fws, vws, rng, formula_cap=240))
            except ValueError as e:
                lines.append(f"{ref}: {e}")
        else:
            lines.append(_cell_line(fws, vws, name, rng))
    if not refs and want_sheet:
        fws, vws = forms[want_sheet], vals[want_sheet]
        dim = f"A1:{XC.col_letter(fws.max_column or 1)}{fws.max_row or 1}"
        lines.append(f"\n## {XC.quote_sheet(want_sheet)}!{dim}\n" + XC.range_text(fws, vws, dim, formula_cap=240))
    elif not refs:
        shown = 0
        for n, dest in names.items():
            sh, rng = XC.parse_ref(dest.split(",")[0]) if "!" in dest else (None, "")
            nm = XC.match_sheet(forms.sheetnames, sh) if sh else None
            if nm and XC.is_range(rng) and ":" not in rng and shown < 30:
                lines.append(f"{n}: " + _cell_line(forms[nm], vals[nm], nm, rng))
                shown += 1
        key = []
        for ws in forms.worksheets:
            if hasattr(ws, "iter_rows") and len(key) < 60:
                key += _key_rows(ws, vals[ws.title])
        if key:
            lines.append("Key outputs (rows labelled as results):\n" + "\n".join(key[:60]))
        if not shown and not key:
            lines.append("No defined names or labelled key outputs: ask for cells, e.g. cells=[\"'Sheet'!B4:F12\"].")
    vals.close()
    if save:
        try:
            from meshpool_harness import xl_values
            n = xl_values.fill(p, timeout=180)
            lines.append(f"Saved: stored {n} computed value(s) in {p.name} (its formulas and styles are unchanged)."
                         if n else f"Saved: nothing to store in {p.name} (its formulas already carry their values, "
                         "or it is open in another app).")
        except Exception as e:  # noqa: BLE001 - the values were read; only storing them failed
            lines.append(_err(e, "recalc_and_read", f"The values were not stored in {p.name}: "))
    return _capped("\n".join(lines), p, "recalc"), False


S = {"type": "string"}
NUM, INT, BOOL = {"type": "number"}, {"type": "integer"}, {"type": "boolean"}
FILES = {"type": "array", "items": S, "description": "Input files (project-relative or absolute)"}
PAPER = {"type": "string", "enum": ["A4", "Letter"], "description": "Only when the user asks; else from their region"}
# Descriptions stay short: they ride in every request. Option lists (themes, icon sets, edit operations) are in the
# BRIEF NEEDED answer, in an error message or in find_icon list_sets, which the model reaches only when it needs them.
TOOLS = {
    "add_slides": (add_slides, "Add slides to an existing .pptx in its own look, saved into it (Undo keeps the "
                   "earlier version). 'save as a copy' in the request writes '<name> (updated).pptx'. Never "
                   "hand-write slides with python-pptx. 5-10 min.",
                   {"deck": S, "request": S, "slides": {"type": "integer", "description": "1-12"},
                    "files": FILES}, ["deck", "request"]),
    "revise_slides": (revise_slides, "Change slides of a deck the slides engine built in this chat: it rebuilds them in the same layout family, reruns its checks and saves in "
                      "place. For any change beyond a typo; never patch shapes with python-pptx. slides: numbers "
                      "(optional). 5-10 min.",
                      {"deck": S, "request": S, "slides": {"type": "array", "items": {"type": "integer"}},
                       "files": FILES}, ["deck", "request"]),
    "make_deck": (make_deck, "Build a finished .pptx with the slides engine (storyline, charts, checks). An open brief answ"
                  "ers BRIEF NEEDED with questions: ask the user, or pass brief_ok=true. Pass found figures with"
                  " sources, the user's figures in their own units. TAM, SAM, SOM nest, in one unit. 2-6 min.",
                  {"request": S, "files": FILES, "audience": S, "purpose": S,
                   "density": {"type": "string", "enum": ["present", "balanced", "read"]},
                   "slides": {"type": "integer"}, "theme": S, "icon_set": S, "opening": S, "closing": S,
                   "sources": S, "brief_ok": {"type": "boolean", "description": "Build with the recommendations"},
                   "save_as": {"type": "string", "description": "The file name the user asked for, e.g. deck.pptx"}},
                  ["request"]),
    "make_spreadsheet": (make_spreadsheet, "New .xlsx with live formulas (model, budget, tracker); a DCF goes to "
                         "dcf_from_scanned. Existing file: edit_office_file. 2-6 min.",
                         {"request": S, "files": FILES, "save_as": {"type": "string", "description": "The file name the user asked for, e.g. model.xlsx"}}, ["request"]),
    "analyze_data": (analyze_data, "Analyze CSV or Excel data into charts, tables and a summary.",
                     {"request": S, "files": FILES}, ["request", "files"]),
    "make_document": (make_document, "Save Markdown as a .docx (`filename`). `brand`: the colours, fonts and footer the user asked for, in their words; the footer goes in the page footer.",
                      {"markdown": S, "filename": S, "title": S, "paper": PAPER, "brand": S}, ["markdown"]),
    "read_document": (read_document, "Read a PDF, Word, PowerPoint, Excel, CSV, OpenDocument, email, HTML or image file as text (OCR for scans). Optional: `sheet`, `pages` (\"1-3,7\"), `range` (\"'Sheet'!A17:F24\": values and formulas), `language`, `ocr`.",
                      {"path": S, "sheet": S, "pages": S, "range": S, "language": S, "ocr": S}, ["path"]),
    "recalc_and_read": (recalc_and_read, "Recalculate an .xlsx in LibreOffice (file unchanged) and return computed "
                        "values of `cells` (\"'Sheet'!B4\", ranges, names), a `sheet`, or the key outputs; lists every "
                        "error cell and broken formula. save=true stores the values.",
                        {"path": S, "cells": {"type": "array", "items": S}, "sheet": S, "save": BOOL}, ["path"]),
    "read_financials": (read_financials, "Read the statements in a scanned or picture PDF (English or Arabic) as numbers by year with checks. `pages` optional. To build: spread_from_scanned (Excel), dcf_from_scanned (DCF).",
                        {"path": S, "pages": S}, ["path"]),
    "spread_from_scanned": (spread_from_scanned, "Spread a scanned financial report (English or Arabic) into an .xlsx: numbers read are blue inputs with their page, totals are formulas, unclear numbers flagged, never guessed.",
                            {"path": S, "filename": S, "pages": S, "company": S}, ["path"]),
    "ask_md": (ask_md, "Ask the MD mid-build; it sees the whole job.",
               {"question": S, "about": S}, ["question"]),
    "company_logo": (company_logo, "A company's logo saved as a file in the folder, found on its own (logo libraries, then "
                     "the company's website). Use when the user wants a logo; never ask them for the file first.",
                     {"company": S, "website": S}, ["company"]),
    "fetch_financials": (fetch_financials, "The company's audited statements fetched and spread into an .xlsx: every "
                         "printed income statement, balance sheet and cash flow line, years across, totals as formulas, "
                         "balance checks. Egypt and the Gulf from the company's results page, US filers from the SEC. "
                         "Run first for a DCF or model, then build on its lines.",
                         {"company": S, "ticker": S, "country": S, "filename": S}, ["company"]),
    "research_pack": (research_pack, "Run before a DCF, comps or deck: filings, guidance, broker targets, news, each with "
                      "source and date. Returns anchors and what was not found.",
                      {"company": S, "ticker": S, "country": S, "currency": S, "industry": S}, ["company"]),
    "dcf_from_scanned": (dcf_from_scanned, "Any DCF or valuation .xlsx: from a path, a company (finds "
                         "filings) or researched financials; revenue_build, market data.",
                         {"path": S, "filename": S, "pages": S, "company": S, "year": {"type": "integer"}, "brief": S,
                          "market_price": {"type": "number"},
                          "price_date": S, "consensus_target": {"type": "number"}, "consensus_date": S,
                          "consensus_source": S, "ticker": S, "country": S, "industry": S, "currency": S,
                          "shares_outstanding_m": {"type": "number"}, "consensus_ev_ebitda": {"type": "number"},
                          "consensus_pe": {"type": "number"}, "market_file": S,
                          "revenue_build": {"type": "object"}, "financials": {"type": "object"},
                          "answers": {"type": "object"}}, []),
    "edit_office_file": (edit_office_file, "Edit a .docx, .xlsx or .pptx (in_place=false: a copy). operations: [{op,...}]. "
                         "Word: replace_text, tracked_replace, tracked_delete, tracked_insert_after, "
                         "add_comment. Excel: set_cell{sheet,cell,value; =formula}, set_range, clear_cell, "
                         "add_row, delete_rows, add_sheet, delete_sheet, freeze_panes, "
                         "set_column_width{column,width}, add_sensitivity{name}. replace_formula=true overwrites a formula.",
                         {"path": S, "operations": {"type": "array", "items": {"type": "object"}}, "output": S,
                          "in_place": {"type": "boolean"}}, ["path", "operations"]),
    "make_pdf": (make_pdf, "Save Markdown as a PDF (`filename`). A fenced ```chart block with JSON {\"type\": bar|line|pie, \"title\", \"labels\", \"values\" or \"series\"} draws a chart; ![caption](file.png) embeds an image.",
                 {"markdown": S, "filename": S, "title": S, "paper": PAPER}, ["markdown"]),
    "convert_document": (convert_document, "Convert a document to another format (docx, pptx, xlsx, md to pdf; pdf to "
                         "docx). `to` is the target extension; `output` names the result.",
                         {"path": S, "to": S, "output": S}, ["path", "to"]),
    "find_icon": (find_icon, "Find icons by meaning in the open-licence sets; returns set:name and the SVG path. "
                  "list_sets=true lists the sets.",
                  {"query": S, "set": S, "style": {"type": "string", "enum": ["outline", "filled", "duotone"]},
                   "limit": {"type": "integer"}, "list_sets": {"type": "boolean"}}, []),
    "office_job_status": (office_job_status, "Result of an office job that was still running.",
                          {"job_id": S}, ["job_id"]),
}
# The edit helpers: what an agent changing a deck or workbook itself needs, measured as the checks measure. They are
# offered with the edit set (MH_OFFICE_TOOLS=edit, an agent asked to change a file), not with the full set, whose
# engines build new files: the full set's schemas ride in every request and stay within their budget.
HELPERS = {
    "fit_text": (fit_text, "The largest type size (pt) at which text fits a box, measured with the font's own "
                 "metrics; never below the check's floor. Inches.",
                 {"text": S, "width_in": NUM, "height_in": NUM, "font": S, "bold": BOOL, "max_pt": NUM,
                  "title": BOOL}, ["text", "width_in", "height_in"]),
    "place_on_grid": (place_on_grid, "left_in and width_in of a shape spanning grid columns (1-based, of 24) on the "
                      "deck's own grid, the edges check_deck accepts.",
                      {"col": INT, "span": INT, "deck": S}, ["col", "span"]),
    "add_chart": (add_chart, "Add a native, editable chart to a slide of a .pptx (kind: column, bar, line, pie, "
                  "stacked_column, area, scatter...; series {name: [values]}). Place it by grid col/span or "
                  "left_in/width_in; top_in, height_in.",
                  {"deck": S, "slide": INT, "kind": S, "categories": {"type": "array"}, "series": {"type": "object"},
                   "title": S, "number_format": S, "col": INT, "span": INT, "top_in": NUM, "height_in": NUM,
                   "left_in": NUM, "width_in": NUM}, ["deck", "slide", "kind", "series"]),
    "add_table": (add_table, "Add a native table to a slide of a .pptx, its type fitted to the cells. rows: "
                  "[[header...], [cells...]]. Place it like add_chart.",
                  {"deck": S, "slide": INT, "rows": {"type": "array", "items": {"type": "array"}}, "header": BOOL,
                   "col": INT, "span": INT, "top_in": NUM, "height_in": NUM, "left_in": NUM, "width_in": NUM},
                  ["deck", "slide", "rows"]),
    "write_cells": (write_cells, "Write cells into an .xlsx, formula first: cells [{ref, value: number | \"=formula\" "
                    "| text, role?: input|formula|link|label, format?: usd|pct|num|x|int or an Excel format}]. "
                    "Inputs blue on yellow, formulas black, links to other sheets green.",
                    {"path": S, "sheet": S, "cells": {"type": "array", "items": {"type": "object"}}},
                    ["path", "sheet", "cells"]),
    "recalc_values": (recalc_values, "Recalculate an .xlsx with LibreOffice and read back the computed values of "
                      "refs (\"Sheet!B4\"); the file is not changed.",
                      {"path": S, "refs": {"type": "array", "items": S}}, ["path", "refs"]),
}

def _forge_tool(name):
    def call(path: str | None = None, **kw):
        from engines.forge import tools as FT
        if path is None:                        # tools that take no file (slide_layouts: message, kind)
            return getattr(FT, name)(**kw)
        p = _resolve(path)
        if not _readable(p):                    # they run without asking too: the same fence as read_document
            return (f"{path} is outside the project. Ask the user to attach it (or open the folder it is in as "
                    "the project) and check it from there."), True
        if kw.get("data_files"):                # check_deck's source data: the same fence, resolved per file
            df = [_resolve(f) for f in ([kw["data_files"]] if isinstance(kw["data_files"], str) else kw["data_files"])]
            if not all(_readable(f) for f in df):
                return "A data file is outside the project. Ask the user to attach it and check from there.", True
            kw["data_files"] = [str(f) for f in df]
        return _with_pending(getattr(FT, name)(str(p), **kw), p)
    return call


def _with_pending(out, p: Path):
    """A tool result on a workbook whose formulas have no stored results yet gets xl_values.PENDING_NOTE: meshpool
    stores them after the turn, so the agent must not tell the user values are missing or not recalculated. When
    LibreOffice could not recalculate the workbook in this very check, the note says the values were not calculated
    (xl_values.NO_VALUES_NOTE) instead of promising them."""
    try:
        if isinstance(out, tuple) and len(out) == 2 and not out[1]:
            from meshpool_harness import xl_values
            m = re.search(r"\[X5/not checked\] Not checked: LibreOffice could not recalculate the workbook \((.+?)\)\.?$",
                          str(out[0]), re.M)
            note = xl_values.pending_note(p, recalc_failed=m.group(1) if m else "")
            if note:
                return f"{out[0]}\n{note}", out[1]
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_mcp_server._with_pending")
    return out


try:                                        # forge checks and measurement (engines/forge), when the engines ship
    if str(APP) not in sys.path:
        sys.path.insert(0, str(APP))
    from engines.forge.tools import TOOLS as _FORGE
    for _k, (_fn, _d, _p, _r) in _FORGE.items():
        TOOLS[_k] = (_forge_tool(_k), _d, _p, _r)
except Exception as _e:
    swallowed(_e, "agent.office_mcp_server.<module>")


def _err(e: BaseException, tool: str, prefix: str = "") -> str:
    """A tool's failure as text, with the full traceback in the incident log (core/toolerr.py)."""
    from meshpool_harness.core.toolerr import describe
    return describe(e, tool, prefix)


# A new deck asked for with no template in sight goes to make_deck, which builds, checks and delivers one file. (Stress
# run on the staging gateway, Dec 2026: "Turn sales.xlsx into a 6-slide board update" went to house_template, then
# add_slides into the blank template, then copies by hand: five .pptx files in the folder, 11 minutes, and checks that
# kept failing on the copies.) house_template is for a user who asks for a template.
_HOUSE_REFUSED = ("Not run: the user asked for a new deck, not a template. Build it with make_deck (one call: it "
                  "plans, builds, checks and saves one .pptx); give it the user's files in `files`.")
_TEMPLATE_WORDS = re.compile(r"\b(?:templates?|masters?|themes?|brand(?:ed|ing)?|house style|our (?:look|style)|"
                             r"logo|colou?rs?|layouts?)\b|\.potx\b|قالب", re.I)


def _no_template_asked() -> bool:
    """The user's words ask for a new deck and say nothing of a template, brand, logo or colours."""
    asked = str(getattr(_CALL, "asked", "") or "")
    if not asked.strip() or _TEMPLATE_WORDS.search(asked):
        return False
    try:
        from meshpool_harness.office_intent import styled_deliverable
        return styled_deliverable(asked)
    except Exception:  # noqa: BLE001
        return False


_IN_PLACE = ("deck_fill",)          # kit tools that update a deck this chat made in place, not into a new copy
_CHAT_WROTE: dict = {}              # chat -> files the kit tools wrote for it (resolved paths)


def _chat_made(path: str) -> bool:
    """A deck this chat made: delivered by one of its engine jobs, or written by a kit tool for it. The agent was told
    to revise a deck in its own file, but deck_fill never wrote over its input, so each fix of an engine deck became
    a new file (live run: 8 decks for one slide)."""
    chat = str(getattr(_CALL, "chat", "") or "")
    try:
        want = str(Path(path).resolve())
    except OSError:
        return False
    if want in _CHAT_WROTE.get(chat, set()):
        return True
    try:
        return bool(chat) and OJ.engine_made(want, chat)
    except Exception:  # noqa: BLE001
        return False


def _in_place(fn, kw: dict):
    """Run a kit tool into a hidden file beside the deck, then put it over the deck (one atomic rename), so a failed
    run leaves the deck as it was."""
    src = Path(kw["path"])
    tmp = src.with_name(f".{src.stem}.meshpool-update{src.suffix}")
    kw["output"] = str(tmp)
    try:
        text, failed = fn(**kw)
        if failed:
            return text, True
        if not tmp.is_file():
            return str(text) + "\nNothing was written; the deck is unchanged.", True
        os.replace(tmp, src)
        return str(text).replace(str(tmp), str(src)) + f"\nUpdated {src.name} in place (no copy made).", False
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def _kit_tool(name):
    """A tool of the office kits (engines/office_kits/tools.py). Every file argument is resolved against the project and
    fenced like read_document; a file it makes goes in the project, never next to an attachment, and never over its
    input (the wrappers refuse that)."""
    def call(**kw):
        from engines.office_kits import tools as KT
        fn = KT.TOOLS[name][0]
        if name == "house_template" and not kw.get("source") and _no_template_asked():
            return _HOUSE_REFUSED, True
        for k in KT.PATH_KEYS:
            v = kw.get(k)
            if not isinstance(v, str) or not v:
                continue
            if v.lstrip().startswith(("{", "[")):          # a spec given inline as JSON, not a path
                continue
            p = _resolve(v, find=k != "output")
            if k != "output" and not _readable(p):
                return (f"{v} is outside the project. Ask the user to attach it (or open the folder it is in as "
                        "the project) and run this tool from there."), True
            if k == "output" and not _readable(p.parent if not p.exists() else p):
                return f"{v} is outside the project; write the result inside the project folder.", True
            kw[k] = str(p)
        src = kw.get("path")
        if name in _IN_PLACE and src and Path(src).is_file() and _chat_made(src) and \
                (not kw.get("output") or Path(kw["output"]).resolve() == Path(src).resolve()):
            return _in_place(fn, kw)
        if "output" in KT.TOOLS[name][2] and not kw.get("output"):        # default name, in the project
            if src and _project().resolve() not in Path(src).resolve().parents:     # an attachment: write in the project
                ext = {"deck_profile": ".json", "excel_style": ".json", "deck_idmap": ".png"}.get(name, Path(src).suffix)
                kw["output"] = str(_project() / (Path(src).stem + "_" + name.split("_", 1)[1] + ext))
        text, failed = fn(**kw)
        out = kw.get("output")
        if not failed and out and Path(out).suffix.lower() == ".pptx":   # a deck this chat now made
            _CHAT_WROTE.setdefault(str(getattr(_CALL, "chat", "") or ""), set()).add(str(Path(out).resolve()))
        return text, failed
    return call


try:                                        # the office kits: deck template fill, house template, Excel model tools
    from engines.office_kits.tools import TOOLS as _KITS
    for _k, (_fn, _d, _p, _r) in _KITS.items():
        TOOLS[_k] = (_kit_tool(_k), _d, _p, _r)
except Exception as _e:
    swallowed(_e, "agent.office_mcp_server.<module>")


def _as_mcp(fn, props: dict):
    """An office tool (returns (text, failed)) as an mcp_stdio tool (returns text, raises on failure). Made-up
    arguments not in the schema (seen: engine=) are dropped with a note instead of failing the call."""
    from meshpool_harness.agent.mcp_stdio import ToolFailed

    def call(**args):
        from meshpool_harness.agent.mcp_stdio import private_args
        priv = private_args()                            # one server process for every chat: the caller's folder
        _CALL.project = args.pop("_project", None) or priv.get("_project")
        _CALL.model = args.pop("_model", None) or priv.get("_model")    # and its model (else the engine uses MH_MODEL)
        _CALL.chat = args.pop("_chat", None) or priv.get("_chat")       # and the chat: builds and usage are per chat
        _CALL.asked = args.pop("_asked", None) or priv.get("_asked") or _asked_file()   # and the user's own words
        _CALL.dc_notes = None                            # what dcf_call read from those words, per call
        extra = sorted(k for k in args if k not in props) if props else []
        from meshpool_harness.core import usage as _U
        kw = {k: v for k, v in args.items() if k not in extra}
        try:
            import inspect
            inspect.signature(fn).bind(**kw)
        except TypeError as e:                     # a call that does not fit the tool (seen: no path): the model's
            _CALL.project = _CALL.model = _CALL.chat = _CALL.asked = None    # mistake to fix, not a crash to report
            raise ToolFailed(f"Bad arguments: {e}." + (f" This tool takes: {', '.join(props)}." if props else "")) from None
        except ValueError:
            pass
        try:
            from meshpool_harness import checks as CK   # its progress lines go to this chat's turn (Costco deck)
            with _U.bind_chat(_CALL.chat), CK.bind_chat(_CALL.chat or ""):
                text, err = fn(**kw)
        finally:
            _CALL.project = _CALL.model = _CALL.chat = _CALL.asked = None
        if extra:
            text = f"(Ignored unknown argument(s): {', '.join(extra)}.)\n{text}"
        if err:
            raise ToolFailed(text)
        return text
    return call


EDIT_TOOLS = ("edit_office_file", "read_document", "read_financials", "convert_document", "check_deck", "check_workbook", "check_document",
              "revise_slides", "fit_text", "place_on_grid", "add_chart", "add_table", "write_cells", "recalc_values",
              "recalc_and_read")


def tools() -> dict:
    """Every office tool; with MH_OFFICE_TOOLS=edit only those that read, change and check a file the user has, and
    the edit helpers (an outside agent that was asked to change a file, not to make one, pays for no engine
    schemas)."""
    from meshpool_harness.agent.mcp_stdio import Tool
    only = EDIT_TOOLS if os.environ.get("MH_OFFICE_TOOLS", "") == "edit" else None
    from meshpool_harness import ocr
    plain = not ocr.installed()                      # no OCR in this install: read_document does not promise it

    try:                                             # the user's slide library, when there is one: its index,
        from engines.forge.library import agent_note     # compact, on the tools that build slides
        lib = agent_note()
    except Exception:                                # noqa: BLE001
        lib = ""

    def desc(k, d):
        if lib and k in ("make_deck", "add_slides", "revise_slides"):
            d = f"{d} {lib}"
        return d.replace(" (OCR for scans)", " (no OCR in this install: a scan's text is not read)") \
            if plain and k == "read_document" else d
    offered = {**TOOLS, **HELPERS} if only else TOOLS      # the edit helpers come with the edit set
    from meshpool_harness import dcf_agent as DCFA
    if os.environ.get(DCFA.ENGINE_ENV) == "off":       # an agent that builds DCFs itself (Hermes): not our engine
        offered = {k: v for k, v in offered.items() if k not in DCFA.OWN_ENGINE_TOOLS}
    if os.environ.get("MH_DCF_RAW") == "1":          # bench arm A: the plain model with the plain Excel tools, no valuation engine
        offered = {k: v for k, v in offered.items() if k not in ("dcf_from_scanned", "ask_md", "research_pack")}
    return {k: Tool(_as_mcp(fn, p or {}), desc(k, d), p, r) for k, (fn, d, p, r) in offered.items()
            if only is None or k in only}


def handle(msg: dict, wait_s: float = 900) -> dict | None:
    """One JSON-RPC request -> the reply mcp_stdio.serve gives it (tests and in-process callers)."""
    import io
    from meshpool_harness.agent import mcp_stdio
    if msg.get("id") is None:
        return None
    out, old_in, old_out = io.StringIO(), sys.stdin, sys.stdout
    try:
        sys.stdin, sys.stdout = io.StringIO(json.dumps(msg) + "\n"), out
        mcp_stdio.serve("meshpool-office", tools())
        end = time.time() + wait_s                  # serve answers on its own thread
        while "\n" not in out.getvalue() and time.time() < end:
            time.sleep(0.01)
    finally:
        sys.stdin, sys.stdout = old_in, old_out
    lines = [ln for ln in out.getvalue().splitlines() if ln.strip()]
    return json.loads(lines[0]) if lines else None


_EXIT_NOTED: list = []


def _note_exit(reason: str, exc: BaseException | None = None) -> None:
    """Record why the office server is going away and which jobs were still building (incidents log, never raises).
    Once per process: the first, most specific reason wins (a signal, then a crash, then the client closing)."""
    if _EXIT_NOTED:
        return
    _EXIT_NOTED.append(reason)
    try:
        live = [f"{i}:{j.get('engine')}" for i, j in JOBS.items() if not j.get("done")]
        if live:
            from meshpool_harness import incidents as _IN
            _IN.record("office", "server_exit", "office_mcp_server", exc,
                       msg=f"{reason}; pid {os.getpid()}; jobs still building: {', '.join(live)}")
    except Exception:  # noqa: BLE001, S110
        pass


def main():
    import signal
    try:                                     # decks and workbooks are background work: the laptop stays quick for the user
        from meshpool_harness import lowpri
        lowpri.lower_process()
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_mcp_server.main")
    def _why(sig, _frm=None):                # the exit reason is logged with the jobs it takes down, so a lost build has a cause
        try:
            name = signal.Signals(sig).name
        except (ValueError, TypeError):
            name = str(sig)
        _note_exit(f"stopped by {name} (the app or the system ended this server)")
        sys.exit(128 + int(sig))
    try:                                     # the app ends the server with SIGTERM: exit, so atexit ends the jobs
        signal.signal(signal.SIGTERM, _why)
        signal.signal(signal.SIGHUP, _why)
    except (ValueError, OSError, AttributeError):
        pass
    sys.path.insert(0, str(APP))
    try:                                     # and before _why, the LibreOffice runs of this server end (lo_run)
        from meshpool_harness import lo_run
        lo_run.install_signal_handlers()
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_mcp_server.main")
    try:                                     # Stop in a chat ends its builds, also ones whose call returned long ago
        from meshpool_harness.agent import mcp_stdio as _MS
        _MS.NOTIFY["meshpool/stop_chat"] = lambda p: OJ.stop_scope(str(p.get("chat") or ""))
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_mcp_server.main")
    try:
        from meshpool_harness import config as C
        C.load_into_env()                    # the Meshpool key and model, for the engines
    except Exception as _e:
        swallowed(_e, "agent.office_mcp_server.main")
    OJ.note_parent()                         # its engines end with the app, not with whatever started the app
    from meshpool_harness.agent import mcp_stdio
    threading.Thread(target=_adopt_at_start, daemon=True, name="office-adopt").start()
    try:
        mcp_stdio.serve("meshpool-office", tools())
    except Exception as e:                   # a crash: recorded with its traceback, never as a plain "stopped"
        _note_exit(f"crashed: {type(e).__name__}", e)
        OJ.KEEP_JOBS[0] = True               # its builds run on; the next server delivers them (office_jobs.adopt)
        raise
    finally:                                 # the client went away (chat closed, app quit): its jobs go too
        _note_exit("its input closed: the app stopped this server (idle, chat closed or app quit)")
        OJ.kill_jobs()

if __name__ == "__main__":
    main()
