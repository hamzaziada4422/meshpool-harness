"""A file card is a file. A baseline user got a card "nothing to store in <her workbook>.xlsx" twice, and a click said the
file was deleted: the page read the sentence of a tool ("Saved: nothing to store in X.xlsx") as the path of a file."""
import json
import re
import sys
from pathlib import Path

import openpyxl
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from meshpool_harness.agent import office_mcp_server as O  # noqa: E402
from meshpool_harness.core import deliver as DL  # noqa: E402
from meshpool_harness.ui import workbench as W  # noqa: E402
from test_wf_ui018 import _fake_chat, app, page  # noqa: E402,F401  (the real app and a browser page)

NAMES = ["مطابقة صندوق الواحة مارس.xlsx", "Cash book Alder Quay March.xlsx", "Balance (edited).xlsx", "ميزان (نسخة 2).xlsx"]
OLD = ("Saved: nothing to store in {} (its formulas already carry their values, or it is open in another app).",
       "Saved: stored 3 computed value(s) in {} (its formulas and styles are unchanged).")


def _book(at: Path):
    wb = openpyxl.Workbook()
    wb.active["A1"], wb.active["A2"], wb.active["A3"] = 4, 5, "=A1+A2"
    wb.save(at)


def _said(output: str, root: Path) -> list:
    evs = [{"type": "tool_end", "ok": True, "name": "recalc_and_read", "output": output}]
    return DL.paths_in_events(evs, root) + W.gone_files(evs, root) + [o["path"] for o in W.outputs_from(evs, [], root)]


@pytest.mark.parametrize("name", NAMES)
def test_what_recalculating_says_is_never_a_file(tmp_path, monkeypatch, name):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(O, "_recalculated", lambda p, tmp: (p, ""))          # LibreOffice's part is not what is tried here
    _book(tmp_path / name)
    from meshpool_harness import xl_cut
    for n in (0, 3):
        monkeypatch.setattr(xl_cut, "bring_up", lambda p, made, wb, n=n: (n, []))
        text, failed = O.recalc_and_read(name, save=True)
        assert not failed and name in text.splitlines()[-1], text
        assert not re.search(r"\bSaved\b", text), text
        assert [p for p in _said(text, tmp_path) if p != name] == [], text


@pytest.mark.parametrize("name", NAMES)
def test_a_converted_file_with_brackets_is_a_result(tmp_path, name):
    """Which file a conversion made is read from what the turn added, not from the sentence."""
    from meshpool_harness.agent import claims as CL
    pdf = tmp_path / (Path(name).stem + ".pdf")
    _book(tmp_path / name)
    pdf.write_bytes(b"%PDF")

    class Checkpoint:
        root = str(tmp_path)

        def turns(self):
            return [{"done": False, "changed": [{"path": pdf.name, "status": "added"}]}]

    class Agent:
        root, checkpoint = str(tmp_path), Checkpoint()
    a = Agent()
    call = {"function": {"name": "convert_document", "arguments": json.dumps({"path": name, "to": "pdf"})}}
    CL.note_result(a, call, f"Saved: {tmp_path / 'not there.pdf'}")
    assert not getattr(a, "_result_files", None)
    CL.note_result(a, call, f"Saved: {pdf}")
    assert a._result_files == {str(pdf.resolve())}


def test_the_page_draws_cards_for_files_only(page):
    """A chat of an older version holds the old sentences: opened again it has a card for the workbook and no other."""
    for k, name in enumerate(NAMES):
        _fake_chat(page, f"t-said-{k}", view={"workdir": page.app["work"]})
        evs = [{"type": "user", "text": "Check it", "i": 0},
               *({"type": "tool_end", "id": f"c{j}", "name": "recalc_and_read", "ok": True, "output": s.format(name), "i": 1 + j}
                 for j, s in enumerate(OLD)),
               {"type": "assistant", "text": "It ties.", "i": 3},
               {"type": "files", "files": [{"path": name, "name": name, "size": 5000, "inside": True, "new": True}], "i": 4},
               {"type": "turn_end", "i": 5}]
        got = page.evaluate("""evs => { for (const e of evs) { S.cur.log.push(e); applyEv(e); }
            return {cards: [...document.querySelectorAll('#col .pvcard .pvcm b')].map(b => b.title || b.textContent),
                    paths: S.cur.tpaths, outs: outputFiles().map(o => o.path)}; }""", evs)
        assert got["paths"] == [name] and got["outs"] == [name] and len(got["cards"]) == 1, got


def test_a_file_that_a_later_reply_deleted_or_renamed_is_not_listed(page):
    """The "files" event of the reply that made it stays in the chat; the newest thing that happened to the file counts."""
    def step(*rows):
        return {"changed": [{"path": p, "status": s} for p, s in rows]}
    made = [("Old.xlsx", "added"), ("Draft.docx", "added"), ("Back.xlsx", "added")]
    turns = [step(*made), step(("Old.xlsx", "deleted"), ("Draft.docx", "deleted"), ("Final.docx", "added"), ("Back.xlsx", "deleted")),
             step(("Back.xlsx", "added"))]
    _fake_chat(page, "t-later", view={"workdir": page.app["work"], "turns": [dict(t, n=n) for n, t in enumerate(turns, 1)]})
    got = page.evaluate("""names => { S.cur.log.push({type: "files", files: names.map(n => ({path: n, name: n, inside: true, new: true}))});
        return outputFiles().map(o => o.path).sort(); }""", [p for p, _ in made])
    assert got == ["Back.xlsx", "Final.docx"], got
