"""The search test (G12): put the made-up chats and files of set.yaml in a data folder and score the app's own search on
the 50 searches. No model and no network.

  cd app && python ../testkit/search_bench/search_set.py            a table per kind and language, and every miss
  cd app && python ../testkit/search_bench/search_set.py --json     the same as JSON

A search counts as FOUND when a right answer is among the first TOP items of its own group in the search window (the
window shows chats, files and projects in groups), and as SHOWN when that item also carries the passage that answers it
(`snippet`). The tests use the same functions: app/tests/test_search_by_meaning.py.

What a result must look like: any item of /api/hub/search whose id is the chat's id, or whose title is the file's name,
with the passage in `snippet`. How the search works inside, and which group a file is in, is not fixed here.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOP = 3
PROJECT = "Nile Homes"


def load() -> dict:
    import yaml
    return yaml.safe_load((HERE / "set.yaml").read_text(encoding="utf-8"))


def plain(t: str) -> str:
    """For comparing a passage only: no vowel marks, one form of alef, plain digits, lowercase, single spaces."""
    t = unicodedata.normalize("NFKD", str(t or ""))
    t = "".join(c for c in t if not unicodedata.combining(c)).replace("ـ", "")
    t = "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() else c for c in t)
    return re.sub(r"\s+", " ", re.sub("[أإآٱ]", "ا", t)).lower().strip()


# ---------- the files --------------------------------------------------------------------------------------------------
def make_file(p: Path, text: list) -> None:
    ext = p.suffix.lower()
    if ext == ".docx":
        import docx
        d = docx.Document()
        for t in text:
            d.add_paragraph(t)
        d.save(str(p))
    elif ext == ".xlsx":
        import openpyxl
        wb = openpyxl.Workbook()
        for r in text:
            wb.active.append(r)
        wb.save(str(p))
    elif ext == ".pptx":
        import pptx
        pr = pptx.Presentation()
        for t in text:
            pr.slides.add_slide(pr.slide_layouts[5]).shapes.title.text = t
        pr.save(str(p))
    elif ext == ".pdf":
        from reportlab.pdfgen import canvas
        c = canvas.Canvas(str(p))
        for i, t in enumerate(text):
            c.drawString(72, 760 - 24 * i, t)
        c.save()
    elif ext == ".csv":
        import csv
        with open(p, "w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows(text)
    elif ext == ".html":
        p.write_text("<!doctype html><title>Page</title><h1>" + text[0] + "</h1>"
                     + "".join(f"<p>{t}</p>" for t in text[1:]), encoding="utf-8")
    else:
        p.write_text("\n\n".join(text) + "\n", encoding="utf-8")


def seed(sessions: Path, work: Path, data: dict | None = None, now: float | None = None) -> dict:
    """Write the chats under `sessions`, their files under `work` and the project through project_store (which uses
    MESHPOOL_HOME), and give each chat its one-line summary, as the app does for idle chats (by rule here, no model).
    Every chat is a day older than the one before it."""
    from meshpool_harness import project_store as PS
    from meshpool_harness import summaries as SU
    data, now = data or load(), now or time.time()
    made: dict[str, list] = {}
    for f in data["files"]:
        if f.get("chat"):
            made.setdefault(f["chat"], []).append(f)
    for n, c in enumerate(data["chats"]):
        wd = work / c["id"]
        wd.mkdir(parents=True)
        msgs = [{"role": "assistant" if i % 2 else "user", "content": t} for i, t in enumerate(c["turns"])]
        calls = []
        for f in made.get(c["id"], []):
            make_file(wd / f["name"], f["text"])
            calls.append({"id": "w-" + f["id"], "type": "function",
                          "function": {"name": "write_file", "arguments": json.dumps({"path": f["name"]}, ensure_ascii=False)}})
        if calls:
            msgs[1:1] = [{"role": "assistant", "content": "", "tool_calls": calls}] \
                + [{"role": "tool", "tool_call_id": k["id"], "content": "Saved"} for k in calls]
        d = sessions / c["id"]
        d.mkdir(parents=True)
        (d / "session.json").write_text(json.dumps(
            {"id": c["id"], "title": c["title"], "workdir": str(wd), "updated": now - 86400 * (n + 1), "kind": "cowork",
             "harness": "meshpool-work", "model": "m", "messages": msgs}, ensure_ascii=False), encoding="utf-8")
        (d / "meta.json").write_text(json.dumps({"kind": "cowork", "title": c["title"]}, ensure_ascii=False), encoding="utf-8")
    pid = PS.create(PROJECT, "Flats by the river")["id"]
    with tempfile.TemporaryDirectory() as td:
        for f in data["files"]:
            if f.get("project"):
                p = Path(td) / f["name"]
                make_file(p, f["text"])
                PS.knowledge_add(pid, f["name"], p.read_bytes())
    for c in data["chats"]:
        SU.summarise_chat(c["id"])
    return data


# ---------- the score --------------------------------------------------------------------------------------------------
def names(data: dict) -> dict:
    """What an item of the result is called -> the id used in set.yaml."""
    return {c["id"]: c["id"] for c in data["chats"]} | {f["name"]: f["id"] for f in data["files"]}


def answers(res: dict, data: dict) -> list[dict]:
    """The chats and files in a search result: {id, rank in its group (from 1), snippet}."""
    known, out = names(data), []
    for g in res.get("groups") or []:
        for i, it in enumerate(g["items"], 1):
            k = known.get(it.get("id")) or known.get(it.get("title"))
            if k:
                out.append({"id": k, "rank": i, "snippet": it.get("snippet") or ""})
    return out


def score_one(s: dict, res: dict, data: dict) -> dict:
    got = answers(res, data)
    hit = min((a for a in got if a["id"] in s["want"]), key=lambda a: a["rank"], default=None)
    found = bool(hit and hit["rank"] <= TOP)
    shown = found and any(plain(p) in plain(hit["snippet"]) for p in s["passage"])
    return s | {"found": found, "shown": shown, "rank": hit["rank"] if hit else 0, "results": len(got),
                "snippet": hit["snippet"] if hit else ""}


def score(search, data: dict) -> list[dict]:
    return [score_one(s, search(s["q"]), data) for s in data["searches"]]


def table(rows: list[dict]) -> str:
    out = [f"{'':22}{'searches':>9}{'found':>7}{'shown':>7}"]

    def line(name, rs):
        if rs:
            out.append(f"{name:22}{len(rs):>9}{sum(r['found'] for r in rs):>7}{sum(r['shown'] for r in rs):>7}")
    line("all", rows)
    for k, vals in (("lang", ("en", "ar")), ("kind", ("word", "form", "meaning", "across")), ("split", ("tune", "held"))):
        for v in vals:
            line(f"{k} {v}", [r for r in rows if r[k] == v])
    line("answer in a chat", [r for r in rows if r["want"][0][:2] not in ("x-", "k-")])
    line("answer in a file", [r for r in rows if r["want"][0][:2] in ("x-", "k-")])
    return "\n".join(out)


def main() -> int:
    import os
    sys.path.insert(0, str(HERE.parents[1] / "app"))
    with tempfile.TemporaryDirectory(prefix="mp-search-bench-") as td:
        os.environ["MESHPOOL_HOME"] = str(Path(td) / "home")
        os.environ["MH_LEARN"] = "0"
        from meshpool_harness import config as C
        from meshpool_harness.ui import agent_api as A
        from meshpool_harness.ui import hub
        C.ensure_home()
        A.SESSIONS = Path(td) / "sessions"
        data = seed(A.SESSIONS, Path(td) / "work")
        hub.search("warm")
        took, rows = [], []
        for s in data["searches"]:
            t0 = time.perf_counter()
            res = hub.search(s["q"])
            took.append(time.perf_counter() - t0)
            rows.append(score_one(s, res, data))
        fresh = [score_one(s, hub.search(s["q"]), data) for s in data.get("fresh", [])]
        nothing = {q: [a["id"] for a in answers(hub.search(q), data)] for q in data["nothing"]}
        if "--json" in sys.argv:
            print(json.dumps({"rows": rows, "nothing": nothing}, ensure_ascii=False, indent=1))
            return 0
        print(table(rows))
        print(f"\n30 fresh searches (see set.yaml): {sum(r['found'] for r in fresh)} found, {sum(r['shown'] for r in fresh)} shown")
        print(f"\nslowest search {max(took) * 1000:.0f} ms, middle {sorted(took)[len(took) // 2] * 1000:.0f} ms")
        print("searches with no answer that returned something:", {q: v for q, v in nothing.items() if v} or "none")
        print("\nmissed (or found without the passage):")
        for r in rows:
            if not r["shown"]:
                print(f"  {r['lang']} {r['kind']:8}{r['split']:5} {r['q']}  -> wants {r['want'][0]}"
                      + (f", rank {r['rank']}, shows {r['snippet'][:70]!r}" if r["rank"] else f" ({r['results']} other results)"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
