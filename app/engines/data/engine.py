"""meshpool-data: quantitative and qualitative analysis with number tracing and verbatim-quote checks."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from meshpool_harness.core.client import LiveClient  # noqa: E402
from meshpool_harness.core.loop import Caps, run  # noqa: E402
from meshpool_harness.core.tools import Workspace  # noqa: E402
from engines.data.checks import check_quotes, trace_numbers, without_quotes  # noqa: E402
from engines import max_turns as _cap  # noqa: E402

SYSTEM = """You are a rigorous analyst. Every claim you make is backed by code you ran or text you can quote.

Quantitative work:
1. Load each data file in a Python script and print: shape, columns with dtypes, null counts, and 3 sample rows.
2. Parse dates/units explicitly. Print row counts before and after every filter, merge, and dedupe.
3. Compute every number you will report in code and PRINT it with a clear label. Save charts as PNG files.
4. In your answer, only use numbers that appear in your printed output (rounding is fine).

Qualitative work (interviews, survey text, documents):
1. Build or apply a codebook (theme -> definition). Tag excerpts with their source file and a short id.
2. Count themes in code and print the counts.
3. Quote only verbatim text copied from the sources, in double quotes, with the source id.
4. Code by judgment, not keyword search: read every transcript in full (read_file), and for each participant
   sentence decide which codebook themes it matches by meaning (paraphrases count; one sentence can match several
   themes). Write the evidence table (file, sentence, theme) to evidence.csv, then compute every count from that
   table in code.

Finish: a concise answer (lead with the conclusion, then 3-6 supporting findings with numbers), list output files
(charts, tables) in artifacts, and cite the analysis command(s) as evidence. Your answer is checked automatically:
numbers not found in your printed output and quotes not found in the sources are rejected.

Writing (checked automatically, answers above grade 9 are rejected): write for a busy reader at an 8th-9th grade
reading level. Lead with the answer. Short sentences (under 20 words), common words, active voice, one idea per
sentence, concrete numbers instead of adjectives. No jargon or filler ("leverage", "holistic", "robust",
"furthermore", "in order to"). Say exactly what happened, how much, and what to do next."""


LEAN = """

Cost rules (output tokens cost 200x more than re-read input, so write less):
- Write ONE compact analysis script (analysis.py). No comments, no docstrings, no defensive boilerplate.
- To change it, use edit on the specific lines; never rewrite the whole script.
- Print only the values you need, each on one labelled line. Do not print whole dataframes.
- Issue independent reads/commands together in one turn.
- Final answer: the conclusion and the key numbers only, in a few short sentences."""


# the line a chart script starts with for labels in other scripts; the app folder is named because the packaged app's
# shell does not put it on the script's path
FONT_SETUP = f"import sys; sys.path.insert(0, r\"{ROOT}\"); from engines.data.chartfont import setup; setup()"


def make_check(sources: dict[str, str]):
    def finish_check(answer, artifacts, ws):
        log = ws.all_output()
        problems = trace_numbers(answer, log)
        problems += check_quotes(answer, sources) if sources else []
        from meshpool_harness.core.readability import check as plain
        problems += plain(without_quotes(answer))      # a participant's own words are quoted as said, not rewritten
        from engines.data.chartfont import missing_glyphs
        for cmd in missing_glyphs(log)[:3]:            # the chart is checked too: labels drawn as empty boxes
            problems.append({"check": "chart_font", "detail": f"`{cmd[:80]}` drew chart labels as empty boxes (the "
                             f"font has no such characters). Put `{FONT_SETUP}` before plotting and run it again"})
        if problems:
            return ("ENGINE CHECK: answer rejected.\n" + "\n".join(f"- {p['check']}: {p['detail']}" for p in problems[:12])
                    + "\nPrint these values from code (or remove them), and only quote text that exists verbatim.")
        return None
    return finish_check


def _sources(workdir: str, files: list[str] | None) -> dict[str, str]:
    """The quote sources, kept as the `sources` step of the job's checkpoint (meshpool_harness/checkpoint.py): an
    engine the computer stopped and resumed does not read and OCR every input again."""
    from engines.data.sources import load_sources
    from meshpool_harness import checkpoint as CP
    have = []
    for f in files or []:
        try:
            st = os.stat(f)
            have.append((os.path.abspath(f), st.st_size, st.st_mtime_ns))
        except OSError:
            continue
    fp = CP.fingerprint("sources", have)
    cp = CP.Checkpoint(workdir)
    got = cp.get("sources")
    if isinstance(got, dict) and got.get("fp") == fp and isinstance(got.get("sources"), dict):
        return got["sources"]
    sources = load_sources(files)
    cp.put("sources", {"fp": fp, "sources": sources})
    return sources


def _data_needs_fallback(files: list[str] | None) -> bool:
    """A data file's first part has labels in a script the default chart font lacks (a CSV of Chinese regions)."""
    from engines.data.chartfont import needs_fallback
    from meshpool_harness.docread import decode_text
    for f in files or []:
        if Path(f).suffix.lower() not in (".csv", ".tsv", ".txt", ".json"):
            continue
        try:
            with open(f, "rb") as fh:
                if needs_fallback(decode_text(fh.read(65536), cut=True)):
                    return True
        except OSError:
            continue
    return False


_PY_CMD = re.compile(r"(^|&&|\|\||;|\|)(\s*)(?:python3?(?:\.exe)?|py(?:\.exe)?(?:\s+-3(?:\.\d+)?)?)(?=\s)")


def own_python(command: str, windows: bool | None = None) -> str:
    """A command that starts `python` (python3, py) on Windows, run with the Python meshpool runs on, which has
    pandas and matplotlib. The name on Windows' PATH is often another Python (the Microsoft Store stub, LibreOffice's
    own, an old install) without them, and the analysis failed with "No module named pandas". The Mac and Linux apps
    already put their own python3 first on the shell's PATH (config.python_shim_dir), so only Windows needs this."""
    if not (os.name == "nt" if windows is None else windows):
        return command
    exe = sys.executable
    if not exe or not os.path.isfile(exe):
        return command
    if Path(exe).name.lower() == "pythonw.exe" and Path(exe).with_name("python.exe").is_file():
        exe = str(Path(exe).with_name("python.exe"))      # pythonw writes no output for the model to read
    from meshpool_harness.config import find_bash
    if not find_bash():                                   # PowerShell runs it: the call operator and a quoted path
        return _PY_CMD.sub(lambda m: f"{m.group(1)}{m.group(2)}& '{exe}'", command)
    exe = exe.replace("\\", "/")                         # Git Bash reads C:/... paths
    import shlex
    return _PY_CMD.sub(lambda m: f"{m.group(1)}{m.group(2)}{shlex.quote(exe)}", command)


class DataWorkspace(Workspace):
    """The analysis workspace: scripts the model runs with `python` run on meshpool's own Python (own_python)."""

    def _run(self, command, *a, **kw):
        return super()._run(own_python(command) if isinstance(command, str) else command, *a, **kw)


def solve(task: str, *, workdir: str, task_id: str, files: list[str] | None = None, max_turns: int = 30,
          model: str | None = None, client=None, phase: str = "phase_2_build") -> dict:
    from meshpool_harness.providers import configured_model
    model = configured_model(model)
    ws = DataWorkspace(workdir, os.path.join(workdir, ".run"))
    sources = _sources(workdir, files)
    client = client or LiveClient(phase)
    ctx = {"task_id": task_id, "model": model, "profile": "deepseek", "role": "worker"}
    system = SYSTEM + (LEAN if os.environ.get("MH_DATA_VARIANT", "v2") == "v2" else "")
    from engines.data.chartfont import needs_fallback
    if needs_fallback(task) or any(needs_fallback(t[:200_000]) for t in sources.values()) or _data_needs_fallback(files):
        task += ("\n\nSome labels here are in Chinese, Japanese or Korean: start each chart script with "
                 f"`{FONT_SETUP}` so they are not drawn as empty boxes.")
    r = run(task, client=client, model=model, profile=None, ws=ws, ctx=ctx, system_text=system,
            caps=Caps(max_turns=_cap(max_turns)), temperature=0.0, finish_check=make_check(sources))
    return {"ok": r.ok, "answer": r.answer, "artifacts": r.artifacts, "evidence": r.evidence, "turns": r.turns,
            "reason": r.reason, "usage": r.usage}
