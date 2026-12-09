#!/usr/bin/env python3
"""Build library/components.db for an exemplar library folder, in the slide engine's schema.

usage: build_exemplar_index.py LIBRARY_DIR [TIER]
LIBRARY_DIR holds index/*.jsonl, slides/, components/ and thumbs/ as written by the slide engine's
extract_source.py and thumb_batch.py. Items get TIER (default 'exemplar'; the house template library
uses 'house'). deckkit search ranks house first, then exemplar, then the slide engine's tiers.
"""
import glob, json, os, sqlite3, sys

root = sys.argv[1]
TIER = sys.argv[2] if len(sys.argv) > 2 else "exemplar"
os.makedirs(os.path.join(root, "library"), exist_ok=True)
dbp = os.path.join(root, "library", "components.db")
if os.path.exists(dbp):
    os.remove(dbp)
db = sqlite3.connect(dbp)
db.executescript("""
CREATE TABLE items(id TEXT PRIMARY KEY, grp TEXT, counted INT, scope TEXT, category TEXT, subcategory TEXT, source TEXT,
  source_file TEXT, slide_no INT, title TEXT, text_sample TEXT, n_nodes INT, presets TEXT, colors TEXT, fonts TEXT,
  w_in REAL, h_in REAL, area_pct REAL, slide_w INT, slide_h INT, hash TEXT, file TEXT, thumb TEXT, bytes INT, tier TEXT);
CREATE INDEX i_cat ON items(category, scope);
CREATE VIRTUAL TABLE items_fts USING fts5(id UNINDEXED, title, text_sample, category, subcategory);
""")
n = with_thumb = 0
for f in sorted(glob.glob(os.path.join(root, "index", "*.jsonl"))):
    for line in open(f):
        r = json.loads(line)
        bb = r.get("bbox_in") or [0, 0, r["slide_w"] / 914400, r["slide_h"] / 914400]
        thumb = f"thumbs/{r['id']}.webp"
        has = os.path.exists(os.path.join(root, thumb))
        with_thumb += has
        path = os.path.join(root, r["file"])
        db.execute("INSERT OR REPLACE INTO items VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            r["id"], TIER, 0, r["scope"], r["category"], r.get("subcategory", ""), r["source"], r["source_file"],
            r["slide_no"], r.get("title", ""), r.get("text_sample", ""), r.get("n_nodes", 0), json.dumps(r.get("presets", {})),
            json.dumps(r.get("colors", [])), json.dumps(r.get("fonts", [])), bb[2], bb[3], r.get("area_pct", 100.0),
            r["slide_w"], r["slide_h"], r.get("hash", ""), r["file"], thumb if has else None,
            os.path.getsize(path) if os.path.exists(path) else 0, TIER))
        db.execute("INSERT INTO items_fts VALUES(?,?,?,?,?)", (r["id"], r.get("title", ""), r.get("text_sample", ""), r["category"], r.get("subcategory", "")))
        n += 1
db.commit()
print(f"indexed {n} items ({with_thumb} with thumbnails) into {dbp}")
for row in db.execute("SELECT scope, COUNT(*) FROM items GROUP BY 1"):
    print("  ", row)
