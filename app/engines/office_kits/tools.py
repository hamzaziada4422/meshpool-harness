"""Agent tools for the office kits (deck and excel), in the same shape as engines/forge/tools.py TOOLS.

Each tool is a thin wrapper: it runs one kit program in a subprocess with a timeout and returns (text, failed), the
text being what the model can act on. Rules every wrapper keeps:

* The user's file is never changed. Read-only tools run on a copy in a temporary folder (recalc.py rewrites the file
  it is given); tools that make a file write a new one next to the input (or at `output`) and refuse to overwrite
  the input.
* LibreOffice is the one the harness bundles (kitenv.find_soffice, then the usual places); SOFFICE is set for the
  child process.
* A missing Python package or LibreOffice comes back as one plain sentence, not a traceback.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DECK = HERE / "deck"
EXCEL = HERE / "excel"
DECKKIT = DECK / "tools" / "deckkit.py"
MAKE_HOUSE = DECK / "tools" / "make_house.py"
STRUCTURE = DECK / "tools" / "structure.py"
PPTX_VALIDATE = DECK / "third_party" / "pptx" / "scripts" / "office" / "validate.py"
MODELMAP = EXCEL / "tools" / "modelmap.py"
MODELAUDIT = EXCEL / "tools" / "modelaudit.py"
MODELKIT = EXCEL / "tools" / "modelkit.py"
VERIFY = EXCEL / "tools" / "verify.py"
HOUSE_TEMPLATE = DECK / "house" / "house_neutral.pptx"
HOUSE_LIBRARY = DECK / "house" / "library"                   # a folder holding library/components.db
FORGE_LIBRARY = HERE.parent / "forge" / "data" / "slide-library"     # forge's own library, searched in place, never copied

TIMEOUT = 300
MAX_TEXT = 12000

# arguments that name files: the caller (the office MCP server) resolves and fences them like any other path
PATH_KEYS = ("path", "template", "other", "style", "spec", "inputs", "component", "logo", "output", "baseline", "kb", "source", "facts")


def _soffice_env() -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        sys.path.insert(0, str(DECK / "tools"))
        import kitenv
        soffice = kitenv.find_soffice()
        if soffice:
            env["SOFFICE"] = soffice
            env["PATH"] = env.get("PATH", "") + os.pathsep + str(Path(soffice).parent)      # after the caller's PATH: its python wins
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
    if rc not in (0, 124) and any(m in text for m in _TRANSIENT):
        time.sleep(1.5)
        text2, rc2 = _run_once(script, args, timeout, cwd)
        if rc2 == 0:
            return text2, rc2
        text = text + f"\n(retried once; same failure)"
    return text, rc


def _run_once(script: Path, args: list, timeout: int = TIMEOUT, cwd: str | None = None) -> tuple[str, int]:
    cmd = [sys.executable, "-u", str(script), *[str(a) for a in args]]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=_soffice_env(), cwd=cwd)
    except subprocess.TimeoutExpired:
        return f"{script.name} did not finish in {timeout} s. Try a smaller scope (fewer slides or sheets).", 124
    out = (p.stdout or "") + (("\n" + p.stderr.strip()) if p.stderr and p.stderr.strip() else "")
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


def _ensure_parent(path: str) -> str:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return path


def _out_path(src: str, output: str | None, suffix: str) -> str:
    """Where a made file goes: `output`, else next to the source as <stem>_<suffix>.<ext>. Never the source."""
    s = Path(src)
    o = Path(output) if output else s.with_name(f"{s.stem}_{suffix}{s.suffix}")
    if o.resolve() == s.resolve():
        raise ValueError(f"{o.name} is the input file; pass a different `output` name. The original is never changed.")
    o.parent.mkdir(parents=True, exist_ok=True)
    return str(o)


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
    out = _ensure_parent(output or str(Path(path).with_name(Path(path).stem + "_profile.json")))
    text, rc = _run(DECKKIT, ["profile", path, "-o", out])
    if rc == 0:
        text += (f"\nProfile written to {out}\nNext: this is a supplied template, so the procedure is deck-template-fill. "
                 "Call office_find with 'fill the attached client template' and follow what it returns (it lists the "
                 "steps and the checks that must pass). Fill the template's own slides; do not build a new deck.")
    return _result(text, rc)


def deck_idmap(path: str, slide: int, output: str | None = None) -> tuple[str, bool]:
    if (e := _exists(path)):
        return e, True
    out = _ensure_parent(output or str(Path(path).with_name(f"{Path(path).stem}_s{slide}_ids.png")))
    text, rc = _run(DECKKIT, ["idmap", path, "--slide", slide, "-o", out], timeout=180)
    if rc == 0:
        text += (f"\nShape-id picture written to {out}. The same information as text (id: kind, size in inches, "
                 f"current text), so you do not need to open the picture:\n{_outline(path, per_slide=40, only=int(slide))}\n"
                 "Open the picture at most once, and only if you can view images; opening it again returns the same picture.")
    return _result(text, rc)


SPEC_HELP = ('{"slides": [{"slide": 2, "text": {"<shape id>": "new text"}, "table": {"<id>": [["a","b"]]}, '
             '"chart": {"<id>": {"categories": [...], "series": {"name": [...]}}}, "delete": [<shape id>]}]}. '
             "Shape ids come from deck_profile or deck_idmap.")


def normalize_spec(spec):
    """Accept the shapes a model writes for a fill spec: a list of slides, "index" for "slide", and "shapes":
    [{"id": 5, "text": "..."}] for "text": {"5": "..."}."""
    slides = spec if isinstance(spec, list) else spec.get("slides", [])
    out = []
    for sl in slides:
        sl = dict(sl)
        if "slide" not in sl:
            sl["slide"] = sl.pop("index", sl.pop("number", sl.pop("n", 1)))
        if isinstance(sl.get("text"), list):                    # "text": [{"id": 5, "text": "..."}]
            sl["shapes"] = list(sl.pop("text")) + list(sl.get("shapes") or [])
        shapes = sl.pop("shapes", None)
        if isinstance(shapes, list):
            text = dict(sl.get("text") or {})
            for sh in shapes:
                if isinstance(sh, dict) and "id" in sh and "text" in sh:
                    text[str(sh["id"])] = sh["text"]
            sl["text"] = text
        out.append(sl)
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
                sp = str(Path(scratch.dir, "spec.json"))
                Path(sp).write_text(json.dumps(normalize_spec(json.loads(spec))), encoding="utf8")
            except ValueError as e:
                return f"`spec` is not valid JSON: {e}", True
        dropped = _drop_unknown_ids(path, sp)
        text, rc = _run(DECKKIT, ["fill", path, sp, "-o", out])
        if rc == 0 and dropped:
            text += "\n" + dropped
    if rc != 0 and "KeyError" in text:
        text += "\n" + SPEC_HELP
    return _result(f"{text}\nFilled deck written to {out}" if rc == 0 else text, rc)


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


def _outline(deck: str, per_slide: int = 14, only: int | None = None) -> str:
    """The fillable shapes of every slide as text, so the caller need not render a picture of each slide."""
    try:
        from pptx import Presentation
        from pptx.util import Emu
        lines = []
        for i, sl in enumerate(Presentation(deck).slides, 1):
            if only and i != only:
                continue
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
        body = ("deck_check ran and found problems (the tool worked; this is the report). Fix the /content ones in the "
                "deck, run deck_fill or the edit again on the same file, then deck_check once more; at most twice.\n\n" + body)
    return body, bad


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
    return _result(f"{t}\nDeck with the piece placed written to {out}" if rc == 0 else t, rc)


def house_template(slides: str, output: str, rehue: str | None = None, logo: str | None = None,
                   logo_part: str | None = None, palette: str | None = None,
                   source: str | None = None) -> tuple[str, bool]:
    """Path B: a clean house template from the bundled neutral one (or `source`): keep the slides in `slides`
    (e.g. "1,4,7"), rebrand to the colour `rehue` (hex) and swap in `logo`. Run deck_profile on the result."""
    src = source or str(HOUSE_TEMPLATE)
    if (e := _exists(src, logo)):
        return e, True
    if Path(output).resolve() == Path(src).resolve():
        return "`output` is the source template; pass a different name.", True
    Path(output).parent.mkdir(parents=True, exist_ok=True)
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


def excel_trace(path: str, cell: str, down: bool = False, depth: int = 4) -> tuple[str, bool]:
    if (e := _exists(path)):
        return e, True
    with _Copy(path) as c:
        t, rc = _run(MODELMAP, ["trace", c.files[0], cell, "--depth", depth, *(["--down"] if down else [])])
    return _result(t, rc)


def excel_whatif(path: str, sets: list, watch: str | None = None, output: str | None = None) -> tuple[str, bool]:
    """Change inputs ("Inputs!C8=0.12") in a copy, recalculate both, report what moved."""
    if (e := _exists(path)):
        return e, True
    if not sets:
        return "Give at least one input change in `sets`, e.g. [\"Inputs!C8=0.12\"].", True
    try:
        out = _out_path(path, output, "whatif")
    except ValueError as e:
        return str(e), True
    args = ["whatif", path, "-o", out]
    for s in sets:
        args += ["--set", s]
    if watch:
        args += ["--watch", watch]
    t, rc = _run(MODELMAP, args)
    return _result(f"{t}\nChanged copy written to {out}" if rc == 0 else t, rc)


def excel_diff(path: str, other: str, values: bool = True) -> tuple[str, bool]:
    if (e := _exists(path, other)):
        return e, True
    with _Copy(path, other) as c:
        t, rc = _run(MODELMAP, ["diff", c.files[0], c.files[1], *(["--values"] if values else [])])
    return _result(t, rc)


def excel_style(path: str, output: str | None = None) -> tuple[str, bool]:
    if (e := _exists(path)):
        return e, True
    out = output or str(Path(path).with_name(Path(path).stem + "_style.json"))
    t, rc = _run(MODELMAP, ["style", path, "-o", out])
    return _result(f"{t}\nStyle written to {out}" if rc == 0 else t, rc)


def excel_restyle(path: str, style: str, output: str | None = None) -> tuple[str, bool]:
    if (e := _exists(path, style)):
        return e, True
    try:
        out = _out_path(path, output, "restyled")
    except ValueError as e:
        return str(e), True
    t, rc = _run(MODELMAP, ["restyle", path, "--style", style, "-o", out])
    return _result(f"{t}\nRestyled copy written to {out}. Run excel_audit with the style's colours next."
                   if rc == 0 else t, rc)


def excel_audit(path: str, style: str | None = None, strict: bool = True) -> tuple[str, bool]:
    """The kit's audit after a recalculation. With `style` (from excel_style) it checks the company's own input and
    link colours instead of blue and green. Fails when a problem is found."""
    if (e := _exists(path, style)):
        return e, True
    args = []
    if style:
        try:
            st = json.loads(Path(style).read_text())
            for key, flag in (("input_color", "--input-color"), ("link_color", "--link-color")):
                v = st.get(key) or (st.get("colors") or {}).get(key)
                if isinstance(v, str) and v:
                    args += [flag, v.lstrip("#")[-6:]]
        except (OSError, ValueError) as e:
            return f"Cannot read the style file: {e}", True
    if strict:
        args.append("--strict")
    with _Copy(path) as c:
        errs = _formula_errors(c.files[0])
        t, rc = _run(MODELAUDIT, [c.files[0], *args])
    if errs:
        return errs + "\n\n" + t, True
    return _result(t, rc)


def _formula_errors(xlsx: str) -> str:
    """Recalculate a scratch copy and name every error cell. A workbook with #NAME?, #REF! or #VALUE! is not deliverable;
    the usual cause of #NAME? is a defined name the formulas use that the workbook does not define (listed)."""
    try:
        out = _recalc(xlsx)
        i = out.find("{")
        info = json.loads(out[i:out.rfind("}") + 1]) if i >= 0 else {}
    except Exception:  # noqa: BLE001
        return ""
    summ = info.get("error_summary") or {}
    if not summ:
        return ""
    lines = [f"FORMULA ERRORS after recalculation: {info.get('total_errors', 0)}. The workbook is NOT deliverable until this is 0."]
    for kind, d in summ.items():
        lines.append(f"  {kind} x{d.get('count')}: " + ", ".join(d.get("locations", [])[:6]))
    if "#NAME?" in summ:
        try:
            import re

            import openpyxl
            wb = openpyxl.load_workbook(xlsx)
            have = {k.lower() for k in wb.defined_names.keys()}
            used = set()
            for ws in wb:
                for row in ws.iter_rows():
                    for c in row:
                        if isinstance(c.value, str) and c.value.startswith("="):
                            used |= set(re.findall(r"(?<![A-Za-z0-9_!$'.])([A-Za-z_][A-Za-z0-9_]{3,})(?![A-Za-z0-9_(!'])", re.sub(r'"[^"]*"', "", c.value)))
            missing = sorted(u for u in used if u.lower() not in have and not re.fullmatch(r"[A-Za-z]{1,3}\d+", u))
            if missing:
                lines.append("  Names used in formulas but not defined in the workbook: " + ", ".join(missing[:25])
                             + ". Define them (Assumptions cells) or point the formulas at the cells.")
        except Exception as e:  # noqa: BLE001
            lines.append(f"  (could not list the undefined names: {e})")
    return "\n".join(lines)


def excel_build(kind: str, inputs: str, output: str) -> tuple[str, bool]:
    """Build a DCF or LBO workbook from an inputs JSON, recalculate it and audit it."""
    if kind not in ("dcf", "lbo"):
        return "`kind` is dcf or lbo.", True
    if (e := _exists(inputs)):
        return e, True
    if not output.lower().endswith(".xlsx"):
        return "`output` must end in .xlsx.", True
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    t, rc = _run(MODELKIT, [kind, inputs, "-o", output])
    if rc != 0:
        return t, True
    r = _recalc(output)
    a, arc = _run(MODELAUDIT, [output, "--strict"])
    return f"{t}\n{r}\n== audit\n{a}", arc != 0


def _recalc(path: str) -> str:
    """Recalculate in place with the kit's recalc.py: it writes only the values LibreOffice computed into the
    workbook, so the dropdowns, conditional formats and styles the kit built stay as built (engines.sheets.qa.recalc
    re-saves the whole file through LibreOffice). The LibreOffice is the harness's bundled one (see _soffice_env)."""
    t, rc = _run(EXCEL / "third_party" / "xlsx" / "recalc.py", [path, 120], cwd=str(EXCEL / "third_party" / "xlsx"))
    return t if rc == 0 else f"recalc failed: {t}"


def excel_verify(kind: str, inputs: str, path: str) -> tuple[str, bool]:
    """Check a built DCF or LBO workbook against the kit's independent Python calculation."""
    if kind not in ("dcf", "lbo"):
        return "`kind` is dcf or lbo.", True
    if (e := _exists(inputs, path)):
        return e, True
    with _Copy(path) as c:
        t, rc = _run(VERIFY, [kind, inputs, c.files[0]])
    return _result(t, rc)


def deck_build(template: str, output: str, source: str | None = None, notes: str = "", request: str = "",
               slides: str = "6-8") -> tuple[str, bool]:
    from engines.office_kits import pipeline
    return pipeline.deck_build(template, output, source=source, notes=notes, request=request, slides=slides)


def dcf_build(company: str, output: str, facts: str | None = None, notes: str = "") -> tuple[str, bool]:
    from engines.office_kits import pipeline
    return pipeline.dcf_build(company, output, facts=facts, notes=notes)


S = {"type": "string"}
I = {"type": "integer"}
N = {"type": "number"}
B = {"type": "boolean"}
TOOLS = {
    "deck_build": (deck_build, "A deck from a supplied .pptx template and your content, in small checked steps: picks the "
                   "template slides, fills each slide's boxes within their real size, checks, repairs. Use it first when a "
                   "template and a source (docx, pdf, xlsx, md or notes) are given; it replaces the manual loop.",
                   {"template": S, "output": S, "source": S, "notes": S, "request": S, "slides": S}, ["template", "output"]),
    "dcf_build": (dcf_build, "A DCF workbook from researched facts (a research_pack.md or notes), in small checked steps: "
                  "writes the inputs, builds with live formulas and base/bull/bear, recalculates, verifies and audits. Use it "
                  "for any new DCF; fails loudly if a check does not pass.",
                  {"company": S, "output": S, "facts": S, "notes": S}, ["company", "output"]),
    "deck_profile": (deck_profile, "Profile a .pptx template or structure deck: every slide's shapes with ids, boxes, "
                     "font sizes and text capacity, written to a JSON next to it.",
                     {"path": S, "output": S}, ["path"]),
    "deck_idmap": (deck_idmap, "Render one slide with every text, chart and table box labelled by shape id (a PNG).",
                   {"path": S, "slide": I, "output": S}, ["path", "slide"]),
    "deck_structure": (deck_structure, "Keep, reorder and repeat the slides of a deck or template before filling: `order` is "
                       "source slide numbers (\"1,2,5,5,11\"; a number twice is duplicated, unlisted slides are dropped). "
                       "Makes a new file.", {"path": S, "order": S, "output": S}, ["path", "order"]),
    "deck_fill": (deck_fill, "Write text, tables and chart data into existing shapes of a template deck by shape id, "
                  "from a JSON spec; makes a new file and never changes the original.",
                  {"path": S, "spec": S, "output": S}, ["path", "spec"]),
    "deck_check": (deck_check, "Every kit check on a filled deck: text fit, sample text left over, theme/masters/layouts "
                   "unchanged, overlaps, numbers, OOXML validity. `template` is the file it was filled from; "
                   "`baseline` the unfilled structure deck (defaults to the template).",
                   {"path": S, "template": S, "baseline": S, "slides": S, "requested": S}, ["path"]),
    "deck_search": (deck_search, "Search the house slide library (297 consulting slide parts) by text, category "
                    "(chart, hierarchy_org, kpi_metrics, pyramid_funnel...) and scope (full_slide, partial_slide, shape).",
                    {"text": S, "category": S, "scope": S, "limit": I, "kb": S}, []),
    "deck_place": (deck_place, "Place a library component (.pptx) into a box on a slide of a deck (inches); makes a "
                   "new file.", {"path": S, "component": S, "slide": I, "x": N, "y": N, "w": N, "h": N,
                                 "output": S, "center": B}, ["path", "component", "slide", "x", "y", "w", "h"]),
    "house_template": (house_template, "No template supplied: build a clean house template from the bundled neutral one, "
                       "keeping the slides in `slides` (\"1,4,7\"), recolouring to `rehue` (hex) and swapping in `logo`.",
                       {"slides": S, "output": S, "rehue": S, "logo": S, "logo_part": S, "palette": S, "source": S},
                       ["slides", "output"]),
    "excel_map": (excel_map, "Understand any workbook before changing it: sheets, inputs, calculations, outputs, flows "
                  "between sheets, scenario switches, colours, circular references, errors.", {"path": S}, ["path"]),
    "excel_trace": (excel_trace, "Trace a cell to what it is built from (or, with down, what it feeds).",
                    {"path": S, "cell": S, "down": B, "depth": I}, ["path", "cell"]),
    "excel_whatif": (excel_whatif, "Change inputs (\"Inputs!C8=0.12\") in a copy, recalculate, and report every output "
                     "that moved and by how much.", {"path": S, "sets": {"type": "array", "items": S}, "watch": S,
                                                     "output": S}, ["path", "sets"]),
    "excel_diff": (excel_diff, "What changed between two versions of a workbook: formulas, hardcoded-over formulas, "
                   "inputs, and outputs that moved.", {"path": S, "other": S, "values": B}, ["path", "other"]),
    "excel_style": (excel_style, "Read a company workbook's look (fonts, header and input colours, number formats) "
                    "into a style JSON.", {"path": S, "output": S}, ["path"]),
    "excel_restyle": (excel_restyle, "Apply a style JSON to a model by cell role without touching formulas or values; "
                      "makes a copy.", {"path": S, "style": S, "output": S}, ["path", "style"]),
    "excel_audit": (excel_audit, "Audit a model after recalculation: errors, broken rows, hardcodes, colours, formats, "
                    "links, volatile and unsupported functions, checks flag. Pass `style` to audit in a company's colours.",
                    {"path": S, "style": S, "strict": B}, ["path"]),
    "excel_build": (excel_build, "Build a formula-driven DCF or LBO workbook from an inputs JSON, recalculate and audit it.",
                    {"kind": S, "inputs": S, "output": S}, ["kind", "inputs", "output"]),
    "excel_verify": (excel_verify, "Check a built DCF or LBO workbook against the kit's independent Python calculation.",
                     {"kind": S, "inputs": S, "path": S}, ["kind", "inputs", "path"]),
}

from engines.office_kits.route import office_find  # noqa: E402  (route reads TOOLS lazily)

TOOLS["office_find"] = (office_find, "Start here for deck and workbook work: describe the task in a few words and get the route "
                        "(tools in order), the skill to follow, the checks that must pass and the mistakes to avoid. A lookup "
                        "table over the recipes, the skills and the tools.", {"query": S, "limit": I}, ["query"])
