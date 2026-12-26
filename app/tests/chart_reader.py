"""The decks whose words and charts were read by somebody (test_chart_reader.py): the same words go through the code of the app here, and
the answers that were given, recorded in chart_reader_answers.json, through the code that decides which objections stand."""
import copy
import json
from pathlib import Path

import chart_quote_cases as Q
import checker_cases as K
from engines.forge import integrity
from engines.forge.render import render
from engines.forge.validate_pptx import know, load_rules, validate

RIGHT = ["bar_library", "trend_farm", "arg_bus", "arg_blood", "grid_shop", "bar_tram", "trend_gifts", "bridge_energy", "bridge_staff", "bridge_clinic"]
SETS = {"reviewed": Q.REVIEWED, "unseen": Q.UNSEEN, "fresh": Q.FRESH, "second": Q.SECOND}
# two pages called right that are not, found when they were read: they count neither as right nor as wrong
UNFIT = {
    "right/trend_farm": "Milk per cow \"rose for the fourth year\", and the chart and its fact start in 2022: they show three rises",
    "reviewed/0/ok/2": "\"supports the same conclusion\" is right beside its chart, but the deck it was put in for this test states no conclusion",
}
ASKED = "Make a short deck from the attached figures: one chart to a page, with what each one shows beside it."


def _words(x, key="") -> list[str]:
    if isinstance(x, dict):
        return [t for k, v in x.items() if k not in ("prov", "archetype", "kind", "id", "node") for t in _words(v, k)]
    return [t for v in x for t in _words(v, key)] if isinstance(x, (list, tuple)) else [f"{key} {x}" if isinstance(x, (int, float)) else str(x)]


def pages() -> dict:
    """{name: (the slide, its line that is right or wrong, is it right, the lines of the files about it)}."""
    out = {f"right/{k}": (s, s["title"], True, ["; ".join(_words(s))]) for k, s in zip(RIGHT, K.slides(*RIGHT))}
    out |= {f"misquote/{i}": (s, s["title"], False, [f["text"]]) for i, (s, f) in enumerate(zip(K.misquoting(), K.misquote_facts()))}
    for name, cases in SETS.items():
        for i, (c, ok, no, *more) in enumerate(cases):
            chart = "; ".join(f"{se['name']} {k}: {v} {c['unit']}" for se in c["series"] for k, v in zip(c["categories"], se["values"]))
            files = [chart, *more[0]] if more else ["; ".join([chart, *ok])]
            for right, lines in ((True, ok), (False, no)):
                for j, said in enumerate(lines):
                    chart = copy.deepcopy(c)
                    about = chart.pop("measure")
                    out[f"{name}/{i}/{'ok' if right else 'no'}/{j}"] = (
                        {"archetype": "bar_takeaway" if c["kind"] == "bar" else "column_trend", "title": about.split(",")[0].split("،")[0], "subtitle": about, "chart": chart,
                         "bullets": [{"text": said}], "source": {"text": "Own records"}}, said, right, files)
    return out


def _cites(x, ids):
    for k, v in list(x.items() if isinstance(x, dict) else enumerate(x)):
        if k == "prov" or k == "title_prov":
            x[k] = ids
        elif isinstance(v, (dict, list)):
            _cites(v, ids)
    if isinstance(x, dict) and ("text" in x or "values" in x):
        x["prov"] = ids


def draw(names, folder: Path):
    """One deck of these pages, with the facts of its run beside it as the slides engine leaves them. -> (path, its facts, provenance)."""
    every, slides, facts = pages(), [], []
    for i, name in enumerate(names, 1):
        s = copy.deepcopy(every[name][0])
        ids = [f"F{i}", *(f"F{i}0{k}" for k in range(1, len(every[name][3])))]
        _cites(s, ids)
        slides.append(dict(s, id=f"s{i}", node=f"n{i}"))
        facts += [{"id": k, "text": t} for k, t in zip(ids, every[name][3])]
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "deck.pptx"
    r = render(slides, str(out), carry=False, density="balanced")
    assert not r.get("errors"), (names, r["errors"])
    folder.joinpath("deck.facts.json").write_text(json.dumps(facts, ensure_ascii=False))
    integrity.seal(out)
    return out, facts, json.loads(Path(r["provenance"]).read_text())


def by_code(path, facts, prov) -> set[int]:
    res = validate(str(path), know(load_rules(), facts), provenance=prov, render=False, density="balanced")
    return {f["slide"] for f in res["failures"] if f["check"] == "text_chart_mismatch"}


ANSWERS = Path(__file__).with_name("chart_reader_answers.json")
_seen: dict = {}


def judged(only=None) -> dict:
    """{page: who stops it, "code" or "reader", "" when nobody does}, for the decks that hold one of these pages (all of them): the page
    check on the drawn deck, then the recorded answer to it, proved on the file by the code of the app."""
    import tempfile

    from engines.review import together
    for i, d in enumerate(json.loads(ANSWERS.read_text())["decks"]):
        if i in _seen or only and not set(d["pages"]) & set(only):
            continue
        with tempfile.TemporaryDirectory() as t:
            path, facts, prov = draw(d["pages"], Path(t))
            code = by_code(path, facts, prov)
            found = together.read(lambda _system, _user, said=d["answer"]: said, [path], ASKED)
            assert found is not None, d["pages"]
            told = {f["where"] for fs in found.values() for f in fs}
        _seen[i] = {p: "code" if n in code else "reader" if f"slide {n}" in told else "" for n, p in enumerate(d["pages"], 1)}
    return {p: by for got in _seen.values() for p, by in got.items() if not only or p in only}
