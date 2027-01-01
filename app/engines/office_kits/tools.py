"""Agent tools for the office kits (deck and excel), in the same shape as engines/forge/tools.py TOOLS.

Each tool is a thin wrapper: it runs one kit program in a subprocess with a timeout and returns (text, failed), the
text being what the model can act on. Rules every wrapper keeps:

* The user's file is never changed. Read-only tools run on a copy in a temporary folder (recalc.py rewrites the file
  it is given); tools that make a file write a new one next to the input (or at `output`), never over the input and never
  over a file that is there (_out_path).
* LibreOffice is the one the harness bundles (kitenv.find_soffice, then the usual places); SOFFICE is set for the
  child process.
* A missing Python package or LibreOffice comes back as one plain sentence, not a traceback.
"""
from __future__ import annotations

import hashlib
import json
import re
import os
import shutil
import subprocess
import threading
import time
import sys
import tempfile
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

HERE = Path(__file__).resolve().parent
DECK = HERE / "deck"
EXCEL = HERE / "excel"
DECKKIT = DECK / "tools" / "deckkit.py"
MAKE_HOUSE = DECK / "tools" / "make_house.py"
STRUCTURE = DECK / "tools" / "structure.py"
PPTX_VALIDATE = DECK / "third_party" / "pptx" / "scripts" / "office" / "validate.py"
MODELMAP = EXCEL / "tools" / "modelmap.py"
MODELAUDIT = EXCEL / "tools" / "modelaudit.py"
HOUSE_TEMPLATE = DECK / "house" / "house_neutral.pptx"
HOUSE_LIBRARY = DECK / "house" / "library"                   # a folder holding library/components.db
FORGE_LIBRARY = HERE.parent / "forge" / "data" / "slide-library"     # forge's own library, searched in place, never copied

TIMEOUT = 300
MAX_TEXT = 12000

# arguments that name files: the caller (the office MCP server) resolves and fences them like any other path
PATH_KEYS = ("path", "template", "other", "style", "spec", "inputs", "component", "logo", "output", "baseline", "kb", "source")


def _launcher() -> str:
    """meshpool's own `soffice` (config.office_launcher_dir, run by soffice_cli.py), or "" outside the app, when SOFFICE
    names a program already, or when meshpool has no LibreOffice of its own for the launcher to run."""
    if os.environ.get("SOFFICE"):
        return ""
    try:
        from meshpool_harness import config, office_runtime
        if not office_runtime.find_soffice():
            return ""
        d = config.office_launcher_dir()
    except Exception:  # noqa: BLE001 - not inside the app: the kit finds a LibreOffice itself
        return ""
    p = Path(d) / ("soffice.cmd" if os.name == "nt" else "soffice") if d else None
    return str(p) if p and p.is_file() else ""


def _soffice_env() -> dict:
    """The kit script's environment. Its Python keeps the app's settings (it imports meshpool_harness), but every
    LibreOffice it starts goes through meshpool's own `soffice` (soffice_cli.py), like the agents' shells: the clean
    environment (no PYTHONHOME/PYTHONPATH from the Mac launcher), the shared LibreOffice for plain conversions, the
    quarantine check, crash retry and timeouts. Before, the kits ran LibreOffice's program directly with this process's
    environment, one fresh LibreOffice per call (a Dock icon each time on a Mac), outside all of that."""
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    launcher = _launcher()
    if launcher:
        env["SOFFICE"] = launcher
        env["PATH"] = str(Path(launcher).parent) + os.pathsep + env.get("PATH", "")
        return env
    try:
        sys.path.insert(0, str(DECK / "tools"))
        import kitenv
        soffice = kitenv.find_soffice()
        if soffice:
            env["SOFFICE"] = soffice
            # appended: LibreOffice's program folder holds its own python, which must not shadow the kit's
            env["PATH"] = env.get("PATH", "") + os.pathsep + str(Path(soffice).parent)
    except Exception as e:  # noqa: BLE001
        env["MH_KIT_NOTE"] = f"LibreOffice lookup failed: {e}"       # the child reports a missing LibreOffice itself
    finally:
        if str(DECK / "tools") in sys.path:
            sys.path.remove(str(DECK / "tools"))
    return env


_TRANSIENT = ("usable profile", "could not be started", "Resource temporarily", "Text file busy", "BrokenPipe",
              "Connection reset", "No such file or directory: '/tmp/", "soffice")


def _run(script: Path, args: list, timeout: int = TIMEOUT, cwd: str | None = None) -> tuple[str, int]:
    """Run a kit script; one retry when the failure looks like the machine (a LibreOffice profile that would not start,
    a busy file) and not the input. A timeout is never retried: the same call would time out again."""
    text, rc = _run_once(script, args, timeout, cwd)
    if rc not in (0, 124, 130) and any(m in text for m in _TRANSIENT):
        time.sleep(1.5)
        text2, rc2 = _run_once(script, args, timeout, cwd)
        if rc2 == 0:
            return text2, rc2
        text = text + f"\n(retried once; same failure)"
    return text, rc


STOPPED = "Stopped, as the user asked. Nothing was saved."


def _run_once(script: Path, args: list, timeout: int = TIMEOUT, cwd: str | None = None) -> tuple[str, int]:
    from meshpool_harness import proctree
    from meshpool_harness.agent.mcp_stdio import stop_check
    cmd, stopped, end = [sys.executable, "-u", str(script), *[str(a) for a in args]], stop_check(), time.monotonic() + timeout
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=_soffice_env(), cwd=cwd)
    try:
        while True:
            try:
                stdout, stderr = p.communicate(timeout=0.3)
                break
            except subprocess.TimeoutExpired:
                if stopped():
                    return STOPPED, 130
                if time.monotonic() > end:
                    return f"{script.name} did not finish in {timeout} s. Try a smaller scope (fewer slides or sheets).", 124
    finally:
        if p.poll() is None:                       # with the LibreOffice it started
            proctree.kill_tree(p)
    out = (stdout or "") + (("\n" + stderr.strip()) if stderr and stderr.strip() else "")
    out = out.strip()
    if "Traceback (most recent call last)" in out:             # a kit crashed on its input: one sentence, not a stack trace
        last = [ln for ln in out.splitlines() if ln.strip()][-1].strip()
        out = f"{script.name} could not process this input: {last}"
        if p.returncode == 0:
            return out, 1
    if len(out) > MAX_TEXT:
        out = out[:MAX_TEXT] + f"\n... ({len(out) - MAX_TEXT} more characters cut)"
    return out or "(no output)", p.returncode


def _exists(*paths: str | None) -> str | None:
    for p in paths:
        if p and not Path(p).is_file():
            return f"{p} is not a file."
    return None


def _out_path(src: str, output: str | None, suffix: str, ext: str = "") -> str:
    """Where a made file goes: `output`, else next to the source as <stem>_<suffix>.<ext>. Never the source, and never a file that is there: only what
    was made for the same ask under the name given goes into its file again (the rule of _dest in agent/office_mcp_server.py). ext: the ending it
    has to have."""
    s = Path(src)
    o = _named(src, output, suffix, ext)
    if o.resolve() == s.resolve():
        raise ValueError(f"{o.name} is the input file; pass a different name in `output`. The original is never changed.")
    o.parent.mkdir(parents=True, exist_ok=True)
    return str(_free(o, bool(output), s))


_PUT = threading.Lock()


def _put(made, name) -> str:
    """The finished file under the name that name() finds free, looked for and taken in one go: two calls at the same moment get two files."""
    with _PUT:
        out = name()
        shutil.copyfile(made, out)
    return out


def _named(src: str, output: str | None, suffix: str, ext: str = "") -> Path:
    """The name asked for, or the kit's own, with the ending it has to have."""
    s = Path(src)
    o = Path(output) if output else s.with_name(f"{s.stem}_{suffix}{ext or s.suffix}")
    return o.with_suffix(ext) if ext and o.suffix.lower() != ext.lower() else o


_UNNAMED: dict = {}      # (chat, the turn's ask, source, default path) -> the path it got: a file made under a kit's own default name


def _free(o: Path, named: bool, src: Path) -> Path:
    """This path, or "name (2).ext" beside it when a file stands there that this ask did not make. What the same ask made from the same source
    without a name goes into its file again: five what-ifs leave one copy."""
    from meshpool_harness.agent import office_mcp_server as S
    deck = o.suffix.lower() == ".pptx"
    if o.parent.parts[-2:] == (".meshpool", "kits") or ".meshpool-update" in o.name:       # the app's own working files are written anew
        return o
    ask = str(getattr(S._CALL, "asked", None) or "").strip()
    key = None if named or deck or not ask else (S._scope(), ask, str(src.resolve()), str(o.resolve()))
    if key in _UNNAMED and S._mine_this_ask(_UNNAMED[key]):
        return _UNNAMED[key]
    if o.exists() and not ((named or deck) and S._mine_this_ask(o) or deck and S._chat_made(o)):
        free = S._free(o)
        if deck and named:                                                     # the caller takes the name it gave for a deck of this chat, to be changed in place
            raise ValueError(f"{o.name} is there already and is not replaced. Call again with `output` {free.name}.")
        o = free
    if ask:
        S._WROTE.setdefault((S._scope(), ask), set()).add(str(o.resolve()))
    if key:
        _UNNAMED[key] = o
        while len(_UNNAMED) > 200:
            _UNNAMED.pop(next(iter(_UNNAMED)))
    return o


def _cases_made() -> Path:
    """The list of the workbooks excel_cases wrote for this chat, kept beside its other work, so that a restarted server knows them too."""
    from meshpool_harness.agent import office_jobs as OJ, office_mcp_server as S
    return OJ.scratch_root(S._scope()) / "cases-made.json"


def _digest(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _again(path: str, wanted: Path) -> str | None:
    """The workbook that excel_cases wrote for this chat from the same source under the same name, when nobody has changed it since: a new run takes
    its place. A copy under a second name was once moved over the model by the next step, which took the first name for the new file."""
    from meshpool_harness import fsio as FS
    try:
        at, source, digest = FS.read_json(_cases_made(), {}).get(str(wanted.resolve())) or ("", "", "")
        return at if at and source == str(Path(path).resolve()) and Path(at).is_file() and _digest(at) == digest else None
    except (OSError, ValueError, AttributeError, FS.CorruptFile):
        return None


def _keep_made(path: str, wanted: Path, out: str) -> None:
    from meshpool_harness import fsio as FS
    try:
        _cases_made().parent.mkdir(parents=True, exist_ok=True)
        FS.update_json(_cases_made(), lambda had: dict([*((k, v) for k, v in had.items() if k != str(wanted.resolve())), (str(wanted.resolve()), [str(Path(out).resolve()), str(Path(path).resolve()), _digest(out)])][-200:]), {})
    except (OSError, ValueError, FS.CorruptFile) as e:                         # the next run takes a free name then
        swallowed(e, "kits.cases_made")


def _stays(out: str) -> str:
    """Says that the name asked for was taken."""
    o = Path(out)
    m = re.fullmatch(r"(.+) \(\d+\)", o.stem)
    there = m and o.with_name(m[1] + o.suffix)
    return f"\n{there.name} was there already and stays as it is: the new file is {o.name}." if there and there.exists() else ""


class _Copy:
    """A scratch copy of files, so a program that rewrites its input (LibreOffice recalculation) cannot touch the
    user's."""

    def __init__(self, *files: str | None):
        self.dir = tempfile.mkdtemp(prefix="kit.")
        self.files = []
        for f in files:
            if f:
                d = Path(self.dir) / Path(f).name
                n = 1
                while d.exists():
                    d = Path(self.dir) / f"{n}_{Path(f).name}"
                    n += 1
                shutil.copy2(f, d)
                self.files.append(str(d))
            else:
                self.files.append(None)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        shutil.rmtree(self.dir, ignore_errors=True)


def _result(text: str, rc: int, ok_codes=(0,)) -> tuple[str, bool]:
    return text, rc not in ok_codes


# ---------------------------------------------------------------- deck

def deck_profile(path: str, output: str | None = None) -> tuple[str, bool]:
    if (e := _exists(path)):
        return e, True
    try:
        out = _out_path(path, output, "profile", "" if output else ".json")
    except ValueError as e:
        return str(e), True
    text, rc = _run(DECKKIT, ["profile", path, "-o", out])
    if rc == 0:
        text += (f"\nProfile written to {out}{_stays(out)}\nNext: this is a supplied template, so the procedure is deck-template-fill. "
                 "Call office_find with 'fill the attached client template' and follow what it returns (it lists the "
                 "steps and the checks that must pass). Fill the template's own slides; do not build a new deck.")
    return _result(text, rc)


def deck_idmap(path: str, slide: int, output: str | None = None) -> tuple[str, bool]:
    if (e := _exists(path)):
        return e, True
    try:
        out = _out_path(path, output, f"s{slide}_ids", "" if output else ".png")
    except ValueError as e:
        return str(e), True
    text, rc = _run(DECKKIT, ["idmap", path, "--slide", slide, "-o", out], timeout=180)
    return _result(f"{text}\nShape-id picture written to {out}{_stays(out)}" if rc == 0 else text, rc)


SPEC_HELP = ('{"slides": [{"slide": 2, "text": {"<shape id>": "new text"}, "table": {"<id>": [["a","b"]]}, '
             '"chart": {"<id>": {"categories": [...], "series": {"name": [...]}}}, "delete": [<shape id>]}]}. '
             "Shape ids come from deck_profile or deck_idmap.")


_SLIDE = {"type": "object", "properties": {"slide": {"type": "integer"}, "delete": {"type": "array"},
                                           **{k: {"type": "object"} for k in ("text", "table", "chart", "image")}}}


def normalize_spec(spec):
    """Accept the shapes a model writes for a fill spec: a list of slides, "index" for "slide", and "shapes":
    [{"id": 5, "text": "..."}] for "text": {"5": "..."}."""
    from meshpool_harness.core.toolargs import fit_value
    slides = spec if isinstance(spec, list) else spec.get("slides", [])
    out = []
    for sl in fit_value(slides, {"type": "array", "items": {"type": "object"}}, "slides"):
        sl = dict(sl)
        if "slide" not in sl:
            sl["slide"] = sl.pop("index", sl.pop("number", sl.pop("n", 1)))
        if isinstance(sl.get("text"), list):                    # "text": [{"id": 5, "text": "..."}]
            sl["shapes"] = list(sl.pop("text")) + list(sl.get("shapes") or [])
        shapes = sl.pop("shapes", None)
        if isinstance(shapes, list):
            text = dict(fit_value(sl.get("text") or {}, {"type": "object"}, "text"))
            for sh in shapes:
                if isinstance(sh, dict) and "id" in sh and "text" in sh:
                    text[str(sh["id"])] = sh["text"]
            sl["text"] = text
        out.append(fit_value(sl, _SLIDE, "slide entry"))
    return {"slides": out}


def _safe_type(sh):
    try:
        return sh.shape_type
    except NotImplementedError:
        return None


def _shape_ids(shapes):
    for sh in shapes:
        yield sh.shape_id
        if getattr(sh, "shapes", None) is not None and _safe_type(sh) == 6:      # a group
            yield from _shape_ids(sh.shapes)


def _drop_unknown_ids(deck: str, spec_file: str) -> str:
    """A spec entry for a shape id that is not on its slide would fail the whole fill. Fill what is valid, remove the
    rest from the spec and say which ids were skipped and which ids the slide has, so the caller can fix and rerun."""
    try:
        from pptx import Presentation
        spec = json.loads(Path(spec_file).read_text(encoding="utf8"))
        prs = Presentation(deck)
        skipped = []
        for sl in spec.get("slides", []):
            n = int(sl.get("slide", 0))
            if not 1 <= n <= len(prs.slides):
                skipped.append(f"slide {n} (the deck has {len(prs.slides)})")
                sl.clear()
                continue
            have = set(_shape_ids(prs.slides[n - 1].shapes))
            for key in ("text", "table", "chart", "image"):
                d = sl.get(key)
                if isinstance(d, dict):
                    for sid in [k for k in d if str(k).isdigit() and int(k) not in have]:
                        skipped.append(f"slide {n} shape {sid}")
                        del d[sid]
            if isinstance(sl.get("delete"), list):
                sl["delete"] = [x for x in sl["delete"] if x in have]
            if skipped and any(f"slide {n} " in x for x in skipped):
                sl["_valid_ids"] = sorted(have)
        spec["slides"] = [sl for sl in spec.get("slides", []) if sl]
        msg = ""
        if skipped:
            ids = {sl["slide"]: sl.pop("_valid_ids") for sl in spec["slides"] if "_valid_ids" in sl}
            msg = ("NOT FILLED, the shape id is not on that slide: " + "; ".join(skipped) + ". Ids that exist: "
                   + "; ".join(f"slide {k}: {v}" for k, v in ids.items()) + ". Fix those entries and run deck_fill again.")
        Path(spec_file).write_text(json.dumps(spec), encoding="utf8")
        return msg
    except Exception:  # noqa: BLE001 - the check is a help; the fill itself reports real problems
        return ""


def deck_fill(path: str, spec: str, output: str | None = None) -> tuple[str, bool]:
    """Fill shapes by id from a JSON spec into a copy of `path` (the template or the structure deck)."""
    inline = spec.lstrip().startswith(("{", "["))
    if (e := _exists(path)):
        return e, True
    if not inline and not Path(spec).is_file():
        return f"{spec} is not a file. `spec` is a JSON file or the JSON itself: " + SPEC_HELP, True
    try:
        out = _out_path(path, output, "filled")
    except ValueError as e:
        return str(e), True
    with _Copy() as scratch:
        sp = spec
        if spec.lstrip().startswith(("{", "[")):          # the spec given inline: write it where the kit can read it
            try:
                given = json.loads(spec)
            except (ValueError, RecursionError) as e:
                return f"`spec` is not valid JSON: {e}", True
            try:
                sp = str(Path(scratch.dir, "spec.json"))
                Path(sp).write_text(json.dumps(normalize_spec(given)), encoding="utf8")
            except ValueError as e:                       # a part of it has the wrong shape: said by its name
                return f"`spec`: {e}. The shape is: {SPEC_HELP}", True
        dropped = _drop_unknown_ids(path, sp)
        text, rc = _run(DECKKIT, ["fill", path, sp, "-o", out])
        if rc == 0 and dropped:
            text += "\n" + dropped
    if rc != 0 and "KeyError" in text:
        text += "\n" + SPEC_HELP
    return _result(f"{text}\nFilled deck written to {out}{_stays(out)}" if rc == 0 else text, rc)


def deck_structure(path: str, order: str, output: str | None = None) -> tuple[str, bool]:
    """Keep, reorder and repeat slides: `order` lists source slide numbers ("1,2,5,5,11"; a number twice is duplicated,
    unlisted slides are dropped). Makes a new file; profile it and copy it as the baseline before filling."""
    if (e := _exists(path)):
        return e, True
    try:
        out = _out_path(path, output, "structured")
    except ValueError as e:
        return str(e), True
    t, rc = _run(STRUCTURE, [path, "--order", order, "-o", out])
    if rc == 0:
        t += (f"\n\nShapes to fill, by slide (id: kind, size in inches, current text). No picture is needed to fill "
              f"them; use deck_idmap only for a slide whose layout is unclear:\n{_outline(out)}"
              "\nNext: copy it as the unfilled baseline, then deck_fill with a spec by shape id.")
    return _result(t, rc)


def _outline(deck: str, per_slide: int = 14) -> str:
    """The fillable shapes of every slide as text, so the caller need not render a picture of each slide."""
    try:
        from pptx import Presentation
        from pptx.util import Emu
        lines = []
        for i, sl in enumerate(Presentation(deck).slides, 1):
            lines.append(f"slide {i}:")
            n = 0
            for sh in sl.shapes:
                if n >= per_slide:
                    lines.append("  ...")
                    break
                kind = ("table" if getattr(sh, "has_table", False) and sh.has_table else
                        "chart" if getattr(sh, "has_chart", False) and sh.has_chart else
                        "text" if sh.has_text_frame and sh.text_frame.text.strip() else None)
                if not kind:
                    continue
                txt = sh.text_frame.text.strip().replace("\n", " / ")[:60] if kind == "text" else ""
                w, h = (Emu(sh.width or 0).inches, Emu(sh.height or 0).inches)
                lines.append(f"  {sh.shape_id}: {kind} {w:.1f}x{h:.1f}" + (f"  '{txt}'" if txt else ""))
                n += 1
        return "\n".join(lines)
    except Exception as e:  # noqa: BLE001
        return f"(outline not available: {e})"


def deck_check(path: str, template: str | None = None, baseline: str | None = None,
               slides: str | None = None, requested: str | None = None) -> tuple[str, bool]:
    """Every check on a filled deck. The kit's: fit (against `baseline`, the unfilled structure deck), leftover sample
    text and unchanged theme, masters and layouts (against `template`), overlaps, numbers, the OOXML validator. The
    harness's, on top (the stricter rule wins): check_deck (validate_pptx, render_qa, ooxml_check) and deck_gates
    (template cover and closing, rendered text overlap, contrast, empty boxes, figures in no fact, slide count against
    `requested`, e.g. "6-8 slides"). Fails when any check reports a problem."""
    if (e := _exists(path, template, baseline)):
        return e, True
    base = baseline or template
    sl = ["--slides", slides] if slides else []
    parts, bad = [], False

    def add(name, args, ok=lambda t, rc: rc == 0):
        nonlocal bad
        text, rc = _run(DECKKIT, args)
        good = ok(text, rc)
        bad = bad or not good
        parts.append(f"== {name}: {'ok' if good else 'PROBLEMS'}\n{text}")

    add("fitcheck", ["fitcheck", path, *sl, *(["--baseline", base] if base else [])])
    if template:
        add("leftovers", ["leftovers", template, path])
        add("integrity", ["integrity", template, path])
    add("overlaps", ["overlaps", path, *sl, *(["--baseline", base] if base else [])])
    add("numbers", ["numbers", path])
    text, rc = _run(PPTX_VALIDATE, [path, *(["--original", template] if template else [])])
    good = rc == 0 and "PASSED" in text
    bad = bad or not good
    parts.append(f"== validate: {'ok' if good else 'PROBLEMS'}\n{text}")
    try:                                                      # the harness's own gates, in the app and in a checkout
        if str(HERE.parent.parent) not in sys.path:
            sys.path.insert(0, str(HERE.parent.parent))
        from engines.forge import deck_gates
        g = deck_gates.report(Path(path), template=Path(template) if template else None, requested=requested)
        gbad = not g.endswith("no findings")
        bad = bad or gbad
        parts.append(f"== deck gates: {'PROBLEMS' if gbad else 'ok'}\n{g}")
        from engines.forge.tools import check_deck
        t, f = check_deck(path)
        bad = bad or bool(f)
        parts.append(f"== harness check_deck: {'PROBLEMS' if f else 'ok'}\n{t}")
    except Exception as e:  # noqa: BLE001
        parts.append(f"== harness gates: not run ({type(e).__name__}: {e})")
    body = "\n\n".join(parts)
    if bad:
        body = ("deck_check ran and found problems (the tool worked; this is the report). Put them right in the "
                "deck, run deck_fill or the edit again on the same file, then deck_check once more; at most twice.\n\n" + body)
    return body, False                  # a report, not a failed call (Hermes pauses a server after three failed calls)


def deck_search(text: str = "", category: str | None = None, scope: str | None = None,
                limit: int = 8, kb: str | None = None) -> tuple[str, bool]:
    """Search the house slide library and, when it ships, forge's library (house pieces rank first), plus any extra
    library folder `kb` holding library/components.db."""
    args = ["search", "--limit", limit]
    for lib in (HOUSE_LIBRARY, FORGE_LIBRARY, Path(kb) if kb else None):
        if lib and (lib / "library" / "components.db").is_file():
            args += ["--kb", str(lib)]
    if text:
        args += ["--text", text]
    if category:
        args += ["--category", category]
    if scope:
        args += ["--scope", scope]
    t, rc = _run(DECKKIT, args)
    if rc == 0 and not t.strip("() \n").replace("no output", ""):
        return ("No library piece matched. The library is searched by category, not by words: call again with "
                "category (chart, table, process, timeline, kpi, matrix, ...) and scope (full_slide or shape), "
                "and leave `text` empty."), False
    if rc == 0:
        t += ("\nTo use a piece: deck_place with component = its file path from this list. Do not open or render the "
              "library files themselves; they are meshpool's own files.")
    return _result(t, rc)


def deck_place(path: str, component: str, slide: int, x: float, y: float, w: float, h: float,
               output: str | None = None, center: bool = False) -> tuple[str, bool]:
    if (e := _exists(path, component)):
        return e, True
    try:
        out = _out_path(path, output, "placed")
    except ValueError as e:
        return str(e), True
    args = ["place", path, component, "--slide", slide, "--x", x, "--y", y, "--w", w, "--h", h, "-o", out]
    if center:
        args.append("--center")
    t, rc = _run(DECKKIT, args)
    return _result(f"{t}\nDeck with the piece placed written to {out}{_stays(out)}" if rc == 0 else t, rc)


def house_template(slides: str, output: str, rehue: str | None = None, logo: str | None = None,
                   logo_part: str | None = None, palette: str | None = None,
                   source: str | None = None) -> tuple[str, bool]:
    """Path B: a clean house template from the bundled neutral one (or `source`): keep the slides in `slides`
    (e.g. "1,4,7"), rebrand to the colour `rehue` (hex) and swap in `logo`. Run deck_profile on the result."""
    src = source or str(HOUSE_TEMPLATE)
    if (e := _exists(src, logo)):
        return e, True
    try:
        output = _out_path(src, output, "house")
    except ValueError as e:
        return str(e), True
    args = [src, "--slides", slides, "-o", output, "--prune-layouts"]
    if rehue:
        args += ["--rehue", rehue.lstrip("#")]
    if palette:
        args += ["--palette", palette]
    if logo:
        args += ["--logo", logo]
        if logo_part:
            args += ["--logo-part", logo_part]
    t, rc = _run(MAKE_HOUSE, args)
    return _result(f"{t}\nHouse template written to {output}" if rc == 0 else t, rc)


# ---------------------------------------------------------------- excel

def excel_map(path: str) -> tuple[str, bool]:
    if (e := _exists(path)):
        return e, True
    with _Copy(path) as c:
        t, rc = _run(MODELMAP, ["map", c.files[0]])
    return _result(t, rc)


def excel_trace(path: str, cell: str, down: bool = False, depth: int | None = None) -> tuple[str, bool]:
    """How a cell is built, down to the typed inputs (engines.sheets.trace); `depth` stops it earlier."""
    if (e := _exists(path)):
        return e, True
    with _Copy(path) as c:
        t, rc = _run(MODELMAP, ["trace", c.files[0], cell, *(["--depth", depth] if depth else []), *(["--down"] if down else [])])
    return _result(t, rc)


def excel_whatif(path: str, sets: list, watch: str | None = None, output: str | None = None) -> tuple[str, bool]:
    """Change inputs ("Inputs!C8=0.12") in a copy, recalculate, report what moved. What the copy could not keep is said, and the file itself is
    never touched."""
    if (e := _exists(path)):
        return e, True
    if not sets:
        return "Give at least one input change in `sets`, e.g. [\"Inputs!C8=0.12\"].", True
    try:
        out = _out_path(path, output, "whatif", Path(path).suffix)       # a workbook with macros under another ending doesn't open in Excel
    except ValueError as e:
        return str(e), True
    args = ["whatif", path, "-o", out]
    for s in sets:
        args += ["--set", s]
    if watch:
        args += ["--watch", watch]
    t, rc = _run(MODELMAP, args)
    if rc == 0:
        t += f"\nChanged copy written to {out}{_stays(out)}" + _lost(path, out)
    return _result(t, rc)


def excel_cases(path: str, cases: list, result: str | None = None, output: str | None = None, limit: float = 0) -> tuple[str, bool]:
    """A copy with the sheet Cases: the result in a low and a high case with reasons, what it depends on most, and what each input has to be for the
    result to reach `limit` (engines.sheets.cases)."""
    if (e := _exists(path)):
        return e, True
    try:
        wanted = _named(path, output, "cases", Path(path).suffix)
        name = lambda: _again(path, wanted) or _out_path(path, output, "cases", Path(path).suffix)  # noqa: E731
        name()                                                          # a name that can't be is said at once
    except ValueError as e:
        return str(e), True
    from meshpool_harness.agent.mcp_stdio import stop_check
    with _Copy(path) as c:
        made = str(Path(c.dir) / f"made{Path(path).suffix}")
        t, rc = _run(MODELMAP, ["cases", c.files[0], "--cases", json.dumps(cases, ensure_ascii=False), "--limit", limit or 0, *(["--result", result] if result else []), "-o", made])
        if rc == 0:
            said = _recalc(made)
            if stop_check()():
                return STOPPED, True
            out = _put(made, name)
            _keep_made(path, wanted, out)
            t += f"\nWritten to {out}. {Path(path).name} itself was not changed.{_stays(out)}" + ("" if not said.startswith("recalc failed") else f" The copy holds no figures until Excel opens it: {said}")
            t += _lost(path, out)
    return _result(t, rc)


def _lost(path: str, copy: str) -> str:
    """What stands in the file and no longer in the copy. A what-if that only changes a value keeps every part."""
    from meshpool_harness.agent.office_mcp_server import _xlsx_lost_parts
    kept = _xlsx_lost_parts(Path(copy))
    lost = [x for x in _xlsx_lost_parts(Path(path)) if x not in kept]
    return (f"\nThe copy has lost its {', '.join(lost)}, which can't be kept here. Your own file still has them and was not touched: "
            "make the change there by hand if you want to keep it.") if lost else ""


HOW_TO_FILL = ('To fill it, call excel_template again with values, {"Plan!C4": 1250, "Plan!C5": "=1200*12"}, and with sources, {"Plan!C4": "file, page, the words"}, for each figure that was read '
               "somewhere.\n\n")


def excel_template(path: str, values: dict | None = None, sources: dict | None = None, output: str | None = None) -> tuple[str, bool]:
    """The cells of a person's own template that wait for a figure, or, with `values`, a copy with them filled in and nothing else touched
    (engines.sheets.fill_in)."""
    from engines.sheets import fill_in as F
    if (e := _exists(path)):
        return e, True
    try:
        if not values:
            got = F.read(path)
            t = (HOW_TO_FILL if got["fill"] else "") + F.as_text(got)
            return t if len(t) <= MAX_TEXT else f"{t[:MAX_TEXT]}\n... ({len(t) - MAX_TEXT} more characters cut)", False
        with _Copy() as c:                                               # it gets its name when it is known that something was placed
            made = Path(c.dir) / f"{Path(output or path).stem}{ {'.xltx': '.xlsx', '.xltm': '.xlsm'}.get(Path(path).suffix.lower(), Path(path).suffix)}"
            got = F.write(path, values, str(made), sources=sources)
            if not got["placed"]:
                return "No value found its cell, so nothing was saved.\n" + F.told(got).partition("\n")[2], True
            out = _put(made, lambda: _out_path(path, output, "filled", made.suffix))
    except ValueError as e:
        return str(e), True
    return f"Saved: {out}{_stays(out)}\n{F.told(got)}", False


def excel_diff(path: str, other: str, values: bool = True) -> tuple[str, bool]:
    if (e := _exists(path, other)):
        return e, True
    with _Copy(path, other) as c:
        t, rc = _run(MODELMAP, ["diff", c.files[0], c.files[1], *(["--values"] if values else [])])
    return _result(t, rc)


def excel_style(path: str, output: str | None = None) -> tuple[str, bool]:
    if (e := _exists(path)):
        return e, True
    try:
        out = _out_path(path, output, "style", "" if output else ".json")
    except ValueError as e:
        return str(e), True
    t, rc = _run(MODELMAP, ["style", path, "-o", out])
    return _result(f"{t}\nStyle written to {out}{_stays(out)}" if rc == 0 else t, rc)


def excel_restyle(path: str, style: str, output: str | None = None) -> tuple[str, bool]:
    if (e := _exists(path, style)):
        return e, True
    try:
        out = _out_path(path, output, "restyled")
    except ValueError as e:
        return str(e), True
    t, rc = _run(MODELMAP, ["restyle", path, "--style", style, "-o", out])
    return _result(f"{t}\nRestyled copy written to {out}.{_stays(out)} Run excel_audit with the style's colours next."
                   if rc == 0 else t, rc)


def _keep_for_the_end(path: str, got: dict) -> None:
    """What the audit found goes into the turn's record, so that a finding the reply leaves out is told under it (office_finish.audited)."""
    from meshpool_harness import checks as CK
    keep = ("rule", "message", "where", "said", "should", "why", "kind", "level", "fix", "effect", "effect_why", "weight", "amount")
    found = [{k: f[k] for k in keep if k in f} for f in got["findings"] if f.get("where") and "said" in f and "message" in f][:60]
    CK.fact("audited", True, json.dumps({"path": str(Path(path).resolve()), "findings": found}, ensure_ascii=False, default=str))


def excel_audit(path: str, style: str | None = None, strict: bool = True) -> tuple[str, bool]:
    """The app's one audit (engines/sheets/audit.py): the findings of the check at the end of a turn, the largest effect first, each with its repair;
    then what is asked, what was checked and what was not, and last how the file looks. With `style` (from excel_style) the looks are measured by
    the company's own input and link colours. Findings are the audit's answer, not a failed call: a tool that errors three times in a row is paused
    for a minute by Hermes (0.0.36 stress: a budget lost two minutes to colour findings). Only a file that could not be read is an error."""
    if (e := _exists(path, style)):
        return e, True
    colors = {}
    if style:
        try:
            st = json.loads(Path(style).read_text())
            for key in ("input_color", "link_color"):
                v = st.get(key) or (st.get("colors") or {}).get(key)
                if isinstance(v, str) and v:
                    colors[key] = v.lstrip("#")[-6:]
        except (OSError, ValueError, AttributeError) as e:
            return f"Cannot read the style file: {e}", True
    from engines.forge.tools import rounds_note
    from engines.sheets import audit
    with _Copy(path) as c:
        try:
            got = audit.report(c.files[0], **colors)
            text = audit.words(got)
            _keep_for_the_end(path, got)
        except Exception as e:  # noqa: BLE001 - one sentence, never a stack trace
            swallowed(e, "office_kits.excel_audit")
            return f"The audit of {Path(path).name} stopped with an error of its own ({type(e).__name__}), so nothing was checked.", True
    return (text + rounds_note(path, "excel_audit") if got["opened"] else text), not got["opened"]       # 0.0.36 DCF run: again and again on one workbook


def _recalc(path: str) -> str:
    """Recalculate in place with the kit's recalc.py: it writes only the values LibreOffice computed into the
    workbook, so the dropdowns, conditional formats and styles the kit built stay as built (engines.sheets.qa.recalc
    re-saves the whole file through LibreOffice). The LibreOffice is the harness's bundled one (see _soffice_env)."""
    t, rc = _run(EXCEL / "third_party" / "xlsx" / "recalc.py", [path, 120], cwd=str(EXCEL / "third_party" / "xlsx"))
    return t if rc == 0 else f"recalc failed: {t}"


S = {"type": "string"}
I = {"type": "integer"}
N = {"type": "number"}
B = {"type": "boolean"}
TOOLS = {
    "deck_profile": (deck_profile, "Profile a .pptx template or structure deck: every slide's shapes with ids, boxes, font sizes and text capacity, in "
                                   "a JSON file.",
                     {"path": S, "output": S}, ["path"]),
    "deck_idmap": (deck_idmap, "A PNG of one slide with every text, chart and table box labelled by shape id.",
                   {"path": S, "slide": I, "output": S}, ["path", "slide"]),
    "deck_structure": (deck_structure, "Keep, reorder and repeat the slides of a deck or template before filling. `order`: source slide numbers, "
                                       "1,2,5,5,11 (repeat to duplicate, leave out to drop). Makes a new file.", {"path": S, "order": S, "output": S}, ["path", "order"]),
    "deck_fill": (deck_fill, "Write text, tables and chart data into shapes of a template deck by shape id, from a JSON spec; makes a new file. In the "
                             "app, a deck this chat made (with make_deck or this tool) is updated in place, unless `output` names another file.",
                  {"path": S, "spec": S, "output": S}, ["path", "spec"]),
    "deck_check": (deck_check, "Check a filled deck: text fit, sample text left over, theme/masters/layouts unchanged, overlaps, numbers, OOXML "
                               "validity. `template`: the file it was filled from; `baseline`: the unfilled structure deck (default: the template).",
                   {"path": S, "template": S, "baseline": S, "slides": S, "requested": S}, ["path"]),
    "deck_search": (deck_search, "Search the library of consulting slide parts by text, category (chart, hierarchy_org, kpi_metrics, pyramid_funnel...)"
                                 " and scope (full_slide, partial_slide, shape).",
                    {"text": S, "category": S, "scope": S, "limit": I, "kb": S}, []),
    "deck_place": (deck_place, "Place a library component (.pptx) in a box on a slide (inches); makes a new file.", {"path": S, "component": S, "slide": I, "x": N, "y": N, "w": N, "h": N,
                                 "output": S, "center": B}, ["path", "component", "slide", "x", "y", "w", "h"]),
    "house_template": (house_template, "No template supplied: make one from the bundled neutral template, keeping its `slides` (1,4,7), recoloured to "
                                       "`rehue` (hex), with `logo`.",
                       {"slides": S, "output": S, "rehue": S, "logo": S, "logo_part": S, "palette": S, "source": S},
                       ["slides", "output"]),
    "excel_map": (excel_map, "Understand a workbook before changing or checking it: what it is, where the answer is, the inputs ranked by how far a "
                             "tenth more moves it, problems, outputs, switches, sheets and the flows between them.", {"path": S}, ["path"]),
    "excel_trace": (excel_trace, "Trace a cell to the typed inputs it is built from (with `down`: to what it feeds): label, period, value and formula "
                                 "at each step, and what could not be followed.",
                    {"path": S, "cell": S, "down": B, "depth": I}, ["path", "cell"]),
    "excel_whatif": (excel_whatif, "Change inputs (Inputs!B3=8%, Inputs!B4=2026-07-01) in a copy, recalculate, and report the main results before and "
                                   "after, new errors, checks that now fail. `watch` names cells to follow.", {"path": S, "sets": {"type": "array", "items": S}, "watch": S,
                                                     "output": S}, ["path", "sets"]),
    "excel_cases": (excel_cases, "A result in a low and a high case, what moves it most, and what each input must be for it to reach `limit`, on a "
                                 "sheet of a copy. `cases`: [{input: \"Inputs!B2\", low: 9, high: 12, reason}].",
                    {"path": S, "cases": {"type": "array", "items": {"type": "object"}}, "result": S, "limit": N, "output": S}, ["path", "cases"]),
    "excel_template": (excel_template, "Fill the user's own template and change nothing else. Without `values` it lists the cells to fill; with {\"Plan!C4\": 1250} it saves a filled copy.",
                       {"path": S, "values": {"type": "object"}, "sources": {"type": "object"}, "output": S}, ["path"]),
    "excel_diff": (excel_diff, "What changed between two versions of a workbook: formulas, also those typed over or cleared, inputs, names, results "
                               "that moved. After an inserted row every row below it is listed too.", {"path": S, "other": S, "values": B}, ["path", "other"]),
    "excel_style": (excel_style, "Read a company workbook's look (fonts, header and input colours, number formats) "
                    "into a style JSON.", {"path": S, "output": S}, ["path"]),
    "excel_restyle": (excel_restyle, "Apply a style JSON to a model by cell role without touching formulas or values; "
                      "makes a copy.", {"path": S, "style": S, "output": S}, ["path", "style"]),
    "excel_audit": (excel_audit, "What is wrong with a workbook: slips in the logic, error values, circles, balances and checks, the largest effect "
                                 "first, each with its cell, effect and repair; then questions, what was checked and what was not. Looks come last and "
                                 "are nothing to repair. `style`: judge looks by a company's colours.",
                    {"path": S, "style": S, "strict": B}, ["path"]),
}

from engines.office_kits.route import office_find  # noqa: E402  (route reads TOOLS lazily)

TOOLS["office_find"] = (office_find, "Start here for deck and workbook work: describe the task in a few words and get the tools in order, the skill, "
                                     "the checks that must pass and the mistakes to avoid.", {"query": S, "limit": I}, ["query"])
