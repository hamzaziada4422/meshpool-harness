"""The second reading of finance models (app/engines/sheets/read_model.py) without a paid model: prompts out, answers in.

    python testkit/second_reading.py prompts FOLDER OUT        one prompt for each workbook in FOLDER: OUT/01.txt, 02.txt ... Which is which stands
                                                               beside OUT, in OUT.files.json: whoever answers gets OUT alone
    python testkit/second_reading.py proof OUT [ANSWERS]       takes ANSWERS/01.txt ... (else OUT/01.answer.txt ...), says what each reader found, what remains after the
                                                               proof, and every objection that was dropped, with the reason
    python testkit/second_reading.py practice FOLDER           the practice models of practice_readings.py; what is planted: FOLDER.key.json

With --own the second step of the brief, measured by itself: the reader gets the inputs and the names of the headline figures alone, works them out
its own way in small formulas, code calculates those, and a gap of more than 1% is told. It is not in the app: it costs more, and nothing has shown
yet that it finds what the first reading does not.
No model is called here. An answer somebody writes by hand shows that the pipe works, not how good the reading is."""
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "testkit")]


def big_model():
    """A group plan of about 2,600 formulas: ten different divisions, ten years each, and the group."""
    from finance_models import across, book
    cols = "CDEFGHIJKL"
    years = ["Thousand euros", "Unit", *[str(2026 + k) for k in range(10)]]
    trades = ["Bakery", "Dairy", "Freight", "Clinics", "Hotels", "Energy", "Paper", "Retail", "Software", "Housing"]
    words = ["Revenue from contracts", "Revenue from services", "Raw materials and energy", "Staff costs including social charges", "Rent and other premises costs", "Marketing",
             "Head office charge", "Depreciation of plant and equipment", "Interest on the division's loan", "Income tax", "Capital expenditure", "Trade receivables", "Inventories", "Trade payables"]
    sheets, group = {}, []
    for d, trade in enumerate(trades):
        rows = [years]
        for k, w in enumerate(words):
            f = f"={{p}}{k + 2}*(1+Assumptions!$C${2 + (k + d) % 9})" if (k + d) % 3 or not k else f"={{c}}{k + 1}*Assumptions!$C${2 + (k * 2 + d) % 9}+{{p}}{k + 2}*Assumptions!$C${2 + d % 9}"
            rows.append(across(w, f, cols, ["k EUR"], 900 + 37 * k + 11 * d if k else 5000 + 100 * d))
        for k in range(12):
            a, b = 2 + (k + d) % 14, 2 + (k * 3 + d + 5) % 14
            rows.append(across(f"Subtotal {k + 1} of the plan", f"={{c}}{a}-{{c}}{b}" if k % 2 else f"=SUM({{c}}{min(a, b)}:{{c}}{max(a, b)})/{{c}}{2 + k % 5}", cols, ["k EUR"]))
        sheets[trade] = rows
        group.append(across(f"{trade}, result", f"={trade}!{{c}}{16 + d}", cols, ["k EUR"]))
    group.append(across("Group result", "=SUM({c}2:{c}11)", cols, ["k EUR"]))
    group.append(("Average group result", "k EUR", "=AVERAGE(C12:L12)"))
    return book(Assumptions=[("Assumption", "Unit", "Value", "Source"), *[(f"Yearly change {k + 1}", "%", 0.01 + k / 200, "Plan of the division, board paper of May") for k in range(9)]], **sheets, Group=[years, *group])


# ---------------------------------------------------------------- the brief's version: the headline figures worked out a second time
OWN = """You work out the headline figures of a finance model your own way. You get its inputs and what the person wants to know, not its formulas.
A line reads: C9:G9: Rent ($000) = 2027: 1,200, 2031: 1,420 (source or note). The cells hold typed figures, one for each period or case; the first and the last are shown, and you may read all of them.
For each headline figure say what it is by definition, then work it out from the input cells in small steps, as Excel formulas on an empty sheet called Own. Take the conventions that the notes of the model name; where nothing is said, take the usual one and name it.
Answer with JSON alone:
{"steps": {"A1": "=Inputs!B3*Inputs!B4", "A2": "=A1*(1+Inputs!B5)", ...}, "figures": [{"cell": "Results!B2", "step": "A7", "is": the definition and the convention you took, at most 20 words}]}
A step reads input cells and other steps only. Use Excel's own functions (NPV, IRR, SUMPRODUCT) where they fit."""
GAP = 0.01


def own_page(m) -> str:
    """The inputs, the notes and what is asked: no formula, and no figure that a formula works out."""
    b, out = m.b, []
    for sh in b.sheets:
        lines, columns = [], next((x for x in m._sheet(sh, 0) if x.startswith("Columns: ")), "")
        for r, cells in sorted(b.by_sheet[sh].items()):
            xs = [x for _, x in sorted(cells.items()) if x.r == r]
            typed, notes = [x for x in xs if x.typed], [x.v for x in xs[1:] if isinstance(x.v, str) and x.f is None]
            if typed:
                lines.append(m._typed(typed, 0, "").replace(" (no formula reads it)", ""))
            elif notes and any(x.f for x in xs):
                lines.append(f"{m._name(next(x for x in xs if x.f), 60)}, worked out in the model: {'; '.join(notes)}")
            elif len(xs) == 1 and isinstance(xs[0].v, str):
                lines.append(xs[0].v)
        if lines:
            out += ["", f"## {sh}", *([columns] if columns else []), *lines]
    ends = [q.cells[-1] for q in m.headlines][:12]
    return "\n".join(["The headline figures to work out:", *(f"- {x.where}: {m._name(x, 80)}" + (f" ({h})" if (h := m._head(x)) else "") for x in ends), *out])


def own_gaps(path, m, answer: str):
    """[(cell, name, the model's figure, the other one, what the reader took)] further apart than GAP; None when the answer can't be used."""
    from tempfile import TemporaryDirectory

    from engines.sheets import graph as G
    from engines.sheets import qa
    from openpyxl import load_workbook
    try:
        got = json.loads(answer[answer.index("{"):answer.rindex("}") + 1])
        steps, figures = dict(got["steps"]), list(got["figures"])
    except (ValueError, KeyError, TypeError):
        return None
    wb = load_workbook(str(path))
    for x in m.b.formulas:                                 # an own way reads no formula of the model
        wb[x.sheet].cell(x.r, x.c).value = None
    ws = wb.create_sheet("Own")
    for at, f in steps.items():
        ws[at] = f
    with TemporaryDirectory() as d:
        wb.save(p := Path(d) / "own.xlsx")
        vals, _ = qa.values_or_why(str(p))
        if vals is None:
            return None
        own, out = vals["Own"], []
        for f in figures:
            sh, _, at = str(f.get("cell")).replace("$", "").rpartition("!")
            try:
                n = G.ref(at, "")
                x, z = m.b.cells[sh.strip("'"), n[2], n[3]], own[str(f.get("step"))].value
            except (ValueError, KeyError, IndexError):
                continue
            if isinstance(z, (int, float)) and x.num and abs(z - x.v) > GAP * max(abs(x.v), 1e-9):
                out.append((x.where, m._name(x, 80), x.v, z, str(f.get("is") or "")))
    return out


# ---------------------------------------------------------------- the commands
def _models(folder: Path):
    from engines.sheets import read_model as R
    for p in sorted(folder.glob("*.xls[xm]"), key=lambda p: hashlib.sha1(p.read_bytes()).hexdigest()):          # an order that says nothing
        yield p, R.Model(p)


def _price() -> dict:
    """USD per million tokens, in and out, of each model of the "read" role on meshpool's own rate card."""
    prices = json.loads((ROOT / "app/defaults/prices.json").read_text())["hosts"]["llm.meshpool.ai"]
    roles = json.loads((ROOT / "app/defaults/roles.json").read_text())
    names = [n for n in str(roles).replace("'", " ").replace(",", " ").split() if n in prices]
    return {n: (prices[n]["in"], prices[n]["out"]) for n in dict.fromkeys(names)}


def _cost(a: int, z: int) -> str:
    return ", ".join(f"{n} ${(a * i + z * o) / 1e6:.4f}" for n, (i, o) in _price().items())


def prompts(folder: Path, out: Path, own: bool) -> None:
    from engines.sheets import read_model as R
    out.mkdir(parents=True, exist_ok=True)
    files, sizes, no = {}, [], []
    for p, m in _models(folder):
        if not m.wants():
            no.append(p.name + (f" ({m.why})" if m.why else ""))
            continue
        n = f"{len(files) + 1:02d}"
        text = OWN + "\n\n" + own_page(m) if own else R.SYSTEM + "\n\n" + R.question(m)
        (out / f"{n}.txt").write_text(text, encoding="utf-8")
        files[n] = str(p.resolve())
        sizes.append(R.tokens(text))
    Path(f"{out}.files.json").write_text(json.dumps(files, indent=1, ensure_ascii=False))
    print(f"{len(files)} prompts in {out}, {sum(sizes) // max(1, len(sizes))} tokens on average, {max(sizes, default=0)} at most")
    if no:
        print(f"{len(no)} not read, too small or no result to read (the app leaves them out too):", ", ".join(no))


def proof(out: Path, answers: Path | None, own: bool) -> dict:
    from engines.sheets import read_model as R
    files, result, spent, count = json.loads(Path(f"{out}.files.json").read_text()), {}, [], Counter()
    for n, file in files.items():
        a = answers / f"{n}.txt" if answers else out / f"{n}.answer.txt"
        if not a.is_file():
            print(f"{n} {Path(file).name}: no answer")
            continue
        said, m = a.read_text(encoding="utf-8"), R.Model(file)
        spent.append((R.tokens((out / f"{n}.txt").read_text(encoding="utf-8")), R.tokens(said)))
        if own:
            gaps = own_gaps(file, m, said)
            result[Path(file).name] = gaps
            print(f"{n} {Path(file).name}: " + ("no usable answer" if gaps is None else f"{len(gaps)} further apart than {GAP:.0%}"))
            for where, name, a_, z, took in gaps or []:
                print(f"   {where} {name}: {R._figure(a_)} in the model, {R._figure(z)} worked out apart ({took})")
            continue
        got = R.answer(said)
        found = None if got is None else R.prove(m, got)
        if found is None:
            result[Path(file).name] = None
            count["answers that could not be read"] += 1
            print(f"{n} {Path(file).name}: no usable answer")
            continue
        held, asked = [f for f in found if f["proved"]], [f for f in found if not f["proved"]]
        cut = m.said - len(found) - len(m.dropped)
        count.update({"said by the readers": m.said, "hold, with both values": len(held), "asked without figures": len(asked), "past the most that is asked": cut})
        count.update(f"dropped: {why}" for _, why in m.dropped)
        result[Path(file).name] = {"said": got, "found": found, "dropped": [{**p, "why": why} for p, why in m.dropped], "cut": cut}
        print(f"{n} {Path(file).name}: {m.said} said, {len(held)} hold, {len(asked)} asked without figures, {len(m.dropped)} dropped")
        for f in found:
            print("   HOLDS  " if f["proved"] else "   ASKED  ", f["message"])
        for p, why in m.dropped:
            print(f"   DROPPED {p.get('cell')} {p.get('formula')} -> {p.get('right')}: {why}. The reader: {p.get('wrong')}")
    Path(f"{out}.result.json").write_text(json.dumps(result, indent=1, ensure_ascii=False))
    if count:
        print("\nIn all: " + "; ".join(f"{k}: {v}" for k, v in count.items() if v))
    if spent:
        a, z = (sum(x[k] for x in spent) // len(spent) for k in (0, 1))
        print(f"\n{len(spent)} answers. For one model: {a} tokens in, {z} out (thinking not counted): {_cost(a, z)}. All of it: {out}.result.json")
    return result


def practice(folder: Path) -> None:
    from practice_readings import FAULTS, RIGHT, built
    folder.mkdir(parents=True, exist_ok=True)
    key = {}
    for name, (model, cells, *at) in {**FAULTS, **RIGHT}.items():
        file = hashlib.sha1(name.encode()).hexdigest()[:6] + ".xlsx"
        built(model, cells).save(folder / file)
        key[file] = {"planted": name, "model": model, "cell": at[0] if at else ""}
    Path(f"{folder}.key.json").write_text(json.dumps(key, indent=1, ensure_ascii=False))
    print(f"{len(FAULTS)} models with a fault and {len(RIGHT)} good ones in {folder}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--own"]
    own = "--own" in sys.argv
    match args:
        case ["prompts", folder, out]:
            prompts(Path(folder), Path(out), own)
        case ["proof", out, *rest] if len(rest) < 2:
            proof(Path(out), Path(rest[0]) if rest else None, own)
        case ["practice", folder]:
            practice(Path(folder))
        case _:
            sys.exit(__doc__)
