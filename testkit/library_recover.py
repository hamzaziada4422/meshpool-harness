"""Recover the slide library's rejected files (labels.sqlite table "unused": per-slide files cut out of full decks by an
outside tool, rejected because "the slides in them lost their links to their layout, pictures and charts").

Step 1, no files needed: classify every unused row with SQL. A per-slide file whose full source deck (the
"01-...-template-<deck>.potx" row in "sources") is already ingested is a duplicate of slides the library has:
"redundant". A row that is not a slide file is "not_a_slide". The rest are "broken": only their original deck can
give them back.

Step 2, when the files are at hand (--files DIR): mend each broken file in code (kb_ingest.mend_slides points a slide
that lost its layout link at the package's first layout; pictures and charts that lost their parts stay out and the
item is "partial") and run the normal ingest into a recovery library outside the built-in one
($MESHPOOL_HOME/library-recovery/ by default). An item is kept only if it passes the checks every ingested item
passes: it opens, has no picture, and has at least one text slot.

    cd app && python ../testkit/library_recover.py [--db LABELS.sqlite] [--files DIR] [--out DIR] [--json OUT]
            [--write-status]

--write-status adds the column unused.status to --db and fills it (run at integration on the library's own
labels.sqlite; the built-in library is otherwise never changed). Prints a table: redundant, recovered, partial,
broken, not a slide.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
DB = APP / "engines" / "forge" / "data" / "slide-library" / "library" / "labels.sqlite"


def deck_key(name: str) -> str:
    """The deck a per-slide or template file comes from, without its "01-...-template-" or "02-...-slide-" prefix,
    its slide number and its extension."""
    n = re.sub(r"^\d+-[a-z]+-(?:template|slide)-", "", name, flags=re.I)
    n = re.sub(r"\.(?:pptx|potx|json)$", "", n, flags=re.I)
    n = re.sub(r"-\d+$", "", n)                                        # "-7": the slide's number
    n = re.sub(r"-s(?:l(?:i(?:d(?:e\d*)?)?)?)?$", "", n, flags=re.I)   # "-slide01", or "-sl" cut short
    return re.sub(r"-\d+$", "", n)


def classify(db: Path) -> list[dict]:
    """[{sha, name, deck, status, template, ingested}] for every unused row."""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        ing = collections.Counter(r[0] for r in con.execute("SELECT source_file FROM ingested"))
        templates = {}
        for (name,) in con.execute("SELECT name FROM sources WHERE kind = 'template'"):
            templates[deck_key(name)] = (name, ing.get(name, 0))
        rows = con.execute("SELECT sha, name FROM unused ORDER BY name").fetchall()
    finally:
        con.close()
    out = []
    for sha, name in rows:
        key = deck_key(name)
        if not name.lower().endswith((".pptx", ".potx")):
            out.append({"sha": sha, "name": name, "deck": key, "status": "not_a_slide", "template": None,
                        "ingested": 0})
            continue
        hit = templates.get(key)
        if hit is None:                                    # a name cut short: the template whose key starts with it
            cand = [v for k, v in templates.items() if k.startswith(key)]
            hit = max(cand, key=lambda v: v[1]) if cand else None
        status = "redundant" if hit and hit[1] else "broken"
        out.append({"sha": sha, "name": name, "deck": key, "status": status,
                    "template": hit[0] if hit else None, "ingested": hit[1] if hit else 0})
    return out


def recover(files_dir: Path, rows: list[dict], out: Path) -> dict:
    """Mend and ingest the broken files found in files_dir into a library at out. Updates rows in place."""
    os.environ["MESHPOOL_KB"] = str(out)
    from engines.forge import kb, kb_ingest
    if not (out / "library" / "components.db").is_file():
        kb.create(out)
    by_name = {r["name"]: r for r in rows if r["status"] == "broken"}
    stats = {"found": 0, "recovered": 0, "partial": 0, "still_broken": 0}
    for name, r in by_name.items():
        f = files_dir / name
        if not f.is_file():
            continue
        stats["found"] += 1
        fixed = kb_ingest.repair_package(f.read_bytes())
        mended, partial = kb_ingest.mend_slides(fixed)
        if kb_ingest.broken(mended):
            r["status"] = "broken"
            stats["still_broken"] += 1
            continue
        res = kb_ingest.ingest_files([f], thumbs=False, with_components=False, grp="recovered")
        kept = 0
        for iid in res.get("new_ids") or []:
            if _passes(kb, iid):
                kept += 1
            else:
                _drop(out, iid)
        if kept:
            r["status"] = "partial" if partial else "recovered"
            stats["partial" if partial else "recovered"] += 1
        else:
            stats["still_broken"] += 1
    return stats


def _passes(kb, iid: str) -> bool:
    """The checks every ingested item passes: it opens, holds no picture and has at least one text slot."""
    from engines.forge import library_pick as LP
    st = LP.structure(iid)
    return bool(st) and not st.get("pictures") and bool(st.get("slots"))


def _drop(out: Path, iid: str) -> None:
    con = sqlite3.connect(out / "library" / "labels.sqlite")
    try:
        row = con.execute("SELECT file FROM ingested WHERE id = ?", (iid,)).fetchone()
        con.execute("DELETE FROM ingested WHERE id = ?", (iid,))
        con.execute("DELETE FROM scores WHERE id = ?", (iid,))
        con.commit()
    finally:
        con.close()
    if row and (out / row[0]).is_file():
        (out / row[0]).unlink()


def write_status(db: Path, rows: list[dict]) -> None:
    con = sqlite3.connect(db)
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(unused)")}
        if "status" not in cols:
            con.execute("ALTER TABLE unused ADD COLUMN status TEXT")
        con.executemany("UPDATE unused SET status = ? WHERE sha = ?", [(r["status"], r["sha"]) for r in rows])
        con.commit()
    finally:
        con.close()


def table(rows: list[dict]) -> str:
    c = collections.Counter(r["status"] for r in rows)
    lines = ["| Status | Files |", "|---|---|"]
    for k in ("redundant", "recovered", "partial", "broken", "not_a_slide"):
        lines.append(f"| {k.replace('_', ' ')} | {c.get(k, 0)} |")
    lines.append(f"| total | {len(rows)} |")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--files")
    ap.add_argument("--out")
    ap.add_argument("--json")
    ap.add_argument("--write-status", action="store_true")
    a = ap.parse_args(argv)
    rows = classify(Path(a.db))
    stats = {}
    if a.files:
        home = Path(os.environ.get("MESHPOOL_HOME") or Path.home() / ".meshpool")
        out = Path(a.out) if a.out else home / "library-recovery"
        stats = recover(Path(a.files), rows, out)
    if a.write_status:
        write_status(Path(a.db), rows)
    broken_decks = collections.Counter(r["deck"] for r in rows if r["status"] == "broken")
    if a.json:
        Path(a.json).write_text(json.dumps({"rows": rows, "stats": stats, "broken_decks": broken_decks}, indent=1))
    print(table(rows))
    if stats:
        print(stats)
    if broken_decks:
        print(f"\n{len(broken_decks)} decks need their original file:")
        for k, v in broken_decks.most_common():
            print(f"  {k}: {v} slides")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
