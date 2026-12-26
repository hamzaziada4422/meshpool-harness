"""A reader for tests that knows the right figure and says where it stands. The app asks a second model whether the figures of a reply are the ones
the files have (engines/review/claims.py); here that model is a script, and everything else is the app's own: the facts it is given, the proof
behind its objection, the note to the agent and the line for the person. It objects as a careful reader does: the sentence, the wrong figure, and
the cell, the sum or the words of the file that have the right one."""
import json
import re
import shutil
import tempfile
from pathlib import Path

from engines.review import claims as C, together as T
from engines.sheets import said as S, units as U


def _digits(t) -> str:
    return re.sub(r"\D", "", U.western(str(t)))


def _days(t: str) -> set:
    return {d for x in U.dates(t) if (d := C._date(x[3]))}


def objections(job, reply: str, figure: str, right: str) -> list[dict]:
    """What a reader may answer, the plainest first. right: the figure, or the words of the file it stands in."""
    g, d = C.given(job), _digits(figure)
    quote = next((x for x in reply.splitlines() if figure in x or d and d in _digits(x)), reply)
    if figure not in quote:                                # "9 November 2026" for "9 Nov"
        like = [m for m in S.mentions(quote) if _digits(m.text) == d]
        figure = like[0].text.strip() if like else figure
    p = {"kind": "claim", "file": C.REPLY, "quote": quote, "figure": figure, "right": right}
    want, day = next(iter(S.mentions(right)), None), next(iter(_days(right)), None)
    plain = T._plain(right)
    out = [dict(p, against=line, against_file=name) for name, text in g.texts for line in text.splitlines()
           if line.strip() and (plain in T._plain(line) or T._plain(line) in plain and len(line) > 12 or day and day in _days(line))]
    if U.dates(right):                                     # the end of a term: the lines with a date the sentence names
        out += [dict(p, against=line, against_file=name) for name, text in g.texts for line in text.splitlines() if _days(reply) & _days(line)]
    for t in g.tables:
        rows = sorted({r for r, _ in t.cells})
        for (r, c), v in t.cells.items():
            number = isinstance(v, (int, float)) and not isinstance(v, bool)
            if number and want and abs(v - want.value) < 1e-6 or not number and day and (str(v)[:10] == day.isoformat() or day in _days(str(v))) or not number and T._plain(v) == plain:
                out.append(dict(p, at=f"{t.id}!{C._cell(r, c)}"))
        for c in sorted({c for _, c in t.cells}):
            has = [r for r in rows if isinstance(t.cells.get((r, c)), (int, float))]
            named = [r for r in has if any(isinstance(v, str) and len(v) > 2 and v in quote for (y, _), v in t.cells.items() if y == r)]
            if has:
                out += [dict(p, calc=f"{f}({t.id}!{C._cell(has[0], c)}:{C._cell(has[-1] - z, c)})") for f in ("SUM", "AVERAGE", "COUNT") for z in (0, 1) if has[-1] - z >= has[0]]
                out += [dict(p, calc=f"{t.id}!{C._cell(r, c)}/SUM({t.id}!{C._cell(has[0], c)}:{C._cell(has[-1], c)})") for r in named]
                out += [dict(p, calc=f"({t.id}!{C._cell(b, c)}-{t.id}!{C._cell(a, c)})/{t.id}!{C._cell(a, c)}") for a, b in zip(has, has[1:])]
            if len(named) > 1:
                out.append(dict(p, calc=" + ".join(f"{t.id}!{C._cell(r, c)}" for r in named)))
    return [*out, dict(p, at="nowhere")]


def objection(job, reply: str, figure: str, right: str) -> dict:
    """The first one that code can prove and that names the right figure; else the first it asks about; else the first."""
    asked, all_ = None, objections(job, reply, figure, right)
    want = {_digits(m.text) for m in S.mentions(right)} | {_digits(m.text) for m in S.mentions(U.western(right))}
    for need in (True, False):
        for p in all_:
            got = C.holds(p, job)
            if got and not isinstance(got, C.Ask) and (not need or any(_digits(m.text) in want for m in S.mentions(got.split(figure)[0] + " " + got.split(figure)[-1]))):
                return p
            asked = asked or (p if got else None)
    return asked or all_[0]


def named(root, files, ask: str, reply: str, figure: str, right: str) -> str:
    """What the reading tells of this figure of the reply, with these files in the chat and no others: the sentence of the proof, or ""."""
    with tempfile.TemporaryDirectory() as d:
        for n in files:
            shutil.copy2(Path(root) / n, Path(d) / n)
        job = T.Job([], ask + " " + " ".join(files), Path(d), None, reply, "en")
        part = C.for_reader(job)
        got = C.holds(objection(job, reply, figure, right), job) if part else ""
        return got if isinstance(got, str) else ""


def slip(draft: str, fixed: str) -> tuple[str, str]:
    """(the wrong figure, the right one) of a draft and its correction: the first figure or date that only one of them has."""
    a, b = ([(m.start, m.text.strip()) for m in S.mentions(t)] + [(x[0], t[x[0]:x[1]]) for x in U.dates(t)] for t in (draft, fixed))
    new, old = sorted(x for x in a if x[1] not in [y[1] for y in b]), sorted(x for x in b if x[1] not in [y[1] for y in a])
    if new and old:
        return new[0][1], old[0][1]
    x, y = draft.split(), fixed.split()                    # a unit: "18 kg" for "18 tonnes", "per year" for "per month"
    n = next((i for i, (v, w) in enumerate(zip(x, y)) if v != w), 0)
    return tuple(" ".join(t[max(0, n - 1):n + 1]).strip(".,") for t in (x, y))


class Reader:
    """The second model of a turn: it objects to figure in every reply that still has it, and finds no fault in any other."""

    def __init__(self, monkeypatch, figure: str, right: str):
        from engines.sheets import scanned as SN
        from meshpool_harness.core import models as MD
        self.figure, self.right, self.calls, self.job = figure, right, [], None
        for k, v in (("MH_OFFICE_FINISH_GATE", "1"), ("MH_OFFICE_GATE_RENDER", "0"), ("MH_LOOK_REVIEWER", "1")):
            monkeypatch.setenv(k, v)
        monkeypatch.delenv("MH_NO_INTERNET", raising=False)
        monkeypatch.setattr(SN, "_review_client", lambda: self)
        monkeypatch.setattr(MD, "second_reader", lambda writer="": "a-second-model")
        monkeypatch.setattr(MD, "kept_here", lambda *a, **k: "")
        real = C.for_reader

        def seen(job):
            self.job = job
            return real(job)
        monkeypatch.setattr(C, "for_reader", seen)

    def chat(self, *, model, messages, **kw):
        self.calls.append(messages[-1]["content"])
        reply = self.job.reply or ""
        found = [objection(self.job, reply, self.figure, self.right)] if self.figure and self.figure in reply else []
        return {"choices": [{"message": {"content": json.dumps({"problems": found}, ensure_ascii=False)}}]}
