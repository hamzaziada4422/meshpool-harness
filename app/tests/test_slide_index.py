import json
import sqlite3
from engines.forge import slide_index as S


def test_slide_index_keys_and_lookup(tmp_path):
    (tmp_path / "library").mkdir()
    con = sqlite3.connect(tmp_path / "library" / "labels.sqlite")
    con.executescript("""CREATE TABLE ingested(id, scope, category, subcategory, title, text_sample, n_nodes, presets);
        CREATE TABLE labels(id, category, subcategory, descr, quality, usable);
        CREATE TABLE golden(id, rank);
        INSERT INTO ingested VALUES('a','full_slide','cycle','row4','Circular diagrams Cycle','x y z w v u t s r q p o n m l k j',9,'{}');
        INSERT INTO ingested VALUES('b','full_slide','cycle','row6','Circular diagrams Cycle','x',9,'{}');
        INSERT INTO ingested VALUES('c','full_slide','chart','none','Bar chart','x',3,'{}');
        INSERT INTO labels VALUES('b','cycle','row6','6-part cycle',5,1);""")
    con.commit(); con.close()
    idx = S.build(tmp_path)
    assert "cycle|4|empty|loop|nodata|full" in idx and "chart|0|empty|bars|data|full" in idx
    assert S.lookup(tmp_path, "cycle", 6)[0] == "b" and S.lookup(tmp_path, "cycle", 4)[0] == "a"
    assert S.lookup(tmp_path, "chart", data="data") == ["c"] and json.loads((tmp_path / "library" / "slide_index.json").read_text())
