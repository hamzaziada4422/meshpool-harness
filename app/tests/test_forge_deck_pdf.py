"""One LibreOffice render per deck version inside a forge job (engines/forge/deck_pdf.py). The Dec 2026 office audit
counted 9 to 15 renders of the same deck.pptx per forge job: every redraw restamps docProps/core.xml in the deck and in
each embedded chart workbook, so the bytes changed while the slides did not."""
import io
import time
import zipfile
from pathlib import Path

from engines.forge import deck_pdf as DP


def _deck(path: Path, slide: str, stamp: str) -> Path:
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("docProps/core.xml", f"<created>{stamp}</created>")
        z.writestr("xl/worksheets/sheet1.xml", "<sheet>420</sheet>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("docProps/core.xml", f"<modified>{stamp}</modified>")
        z.writestr("ppt/slides/slide1.xml", slide)
        z.writestr("ppt/embeddings/Microsoft_Excel_Sheet1.xlsx", inner.getvalue())
    return path


class _Count:
    def __init__(self):
        self.calls = []

    def __call__(self, src, to, out_dir, timeout=240):
        self.calls.append(src)
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        p = Path(out_dir) / (Path(src).stem + ".pdf")
        p.write_bytes(b"%PDF-1.4 " + Path(src).read_bytes()[:8])
        return p


def test_the_save_time_does_not_make_a_new_version(tmp_path):
    a = _deck(tmp_path / "a.pptx", "<p>North 420</p>", "2026-12-06T10:00:01")
    b = _deck(tmp_path / "b.pptx", "<p>North 420</p>", "2026-12-06T10:00:09")   # core.xml in deck and workbook
    c = _deck(tmp_path / "c.pptx", "<p>North 430</p>", "2026-12-06T10:00:09")
    assert a.read_bytes() != b.read_bytes()
    assert DP.version_key(a) == DP.version_key(b) != DP.version_key(c)


def test_a_job_renders_each_deck_version_once(tmp_path):
    conv = _Count()
    deck = tmp_path / "deck.pptx"
    with DP.session() as s:
        _deck(deck, "<p>v1</p>", "t1")
        first = DP.pdf(deck, tmp_path / "x", convert=conv)
        for stamp in ("t2", "t3"):                          # redrawn, slides unchanged (an undo, a re-validate)
            _deck(deck, "<p>v1</p>", stamp)
            assert DP.pdf(deck, tmp_path / "x", convert=conv) == first
        assert DP.made(deck) == first                       # what the review steps are handed
        _deck(deck, "<p>v2</p>", "t4")                      # a real change is drawn again
        assert DP.made(deck) is None
        second = DP.pdf(deck, tmp_path / "x", convert=conv)
        assert second != first and len(conv.calls) == 2
        assert s.renders == 2 and s.reused == 2
        root = s.root
    assert not root.exists()                                # the job's PDFs go when it ends
    assert DP.made(deck) is None


def test_outside_a_job_nothing_is_kept(tmp_path):
    conv = _Count()
    deck = _deck(tmp_path / "deck.pptx", "<p>v1</p>", "t1")
    out = DP.pdf(deck, tmp_path / "o", convert=conv)
    DP.pdf(deck, tmp_path / "o", convert=conv)
    assert out.parent == tmp_path / "o" and len(conv.calls) == 2


def test_a_failed_render_is_not_kept(tmp_path):
    deck = _deck(tmp_path / "deck.pptx", "<p>v1</p>", "t1")
    calls = []

    def boom(src, to, out_dir, timeout=240):
        calls.append(src)
        raise RuntimeError("soffice did not answer")
    with DP.session():
        for _ in range(2):
            try:
                DP.pdf(deck, tmp_path, convert=boom)
            except RuntimeError:
                pass
        assert len(calls) == 2 and DP.made(deck) is None


def test_validator_review_and_layout_look_share_one_render(tmp_path, monkeypatch):
    """validate(render=True) on two saves of the same deck, then the partner review and the layout look: one render."""
    from engines.forge import common as CM, review as RV, validate_pptx as VP
    from engines.forge.render import render
    from reportlab.pdfgen import canvas
    renders = []

    def fake(src, to, out_dir, timeout=240):
        renders.append(src)
        pdf = Path(out_dir) / (Path(src).stem + ".pdf")
        c = canvas.Canvas(str(pdf), pagesize=(960, 540))
        c.drawString(72, 300, "Revenue grew 20%")
        c.showPage()
        c.save()
        return pdf
    monkeypatch.setattr(VP, "soffice_convert", fake)
    monkeypatch.setattr(CM, "soffice_convert", fake)
    slides = [{"archetype": "bar_takeaway", "title": "Revenue grew 20% as prices rose", "subtitle": "Revenue, $m",
               "chart": {"kind": "bar", "categories": ["North", "South"], "series": [{"name": "Rev", "values": [420, 310]}],
                         "unit": "$m"}, "takeaway": {"text": "North leads"}, "source": {"text": "Company accounts"}}]
    deck = tmp_path / "deck.pptx"
    with DP.session():
        render(slides, str(deck))
        VP.validate(str(deck), render=True)
        time.sleep(1.1)                                     # the next save carries a new time in core.xml
        render(slides, str(deck))
        VP.validate(str(deck), render=True)
        pdf = DP.made(str(deck))
        assert pdf is not None
        RV.render_pngs(str(deck), str(tmp_path / "rv"), pdf_path=str(pdf))
        RV.render_pngs(str(deck), str(tmp_path / "lay"), width_px=1400)   # no PDF handed over: still the same one
    assert len(renders) == 1, renders


def test_a_forge_build_renders_its_deck_once_and_writes_the_counters_into_qa_json(tmp_path, monkeypatch):
    """An offline build (stub model): the repair rounds and the re-layout redraw the same slides, so the deck is one
    version and LibreOffice draws it once. The job's office counters land in qa.json under "office"."""
    import json
    import re
    import uuid
    from meshpool_harness import office_runtime as OR
    import engines.forge.build as B
    monkeypatch.setenv("MH_OFFICE_JOB", f"forge-{uuid.uuid4().hex[:8]}")
    asked = []
    real = OR.convert

    def spy(src, to, out_dir, **kw):
        asked.append(Path(src).name)
        return real(src, to, out_dir, **kw)
    monkeypatch.setattr(OR, "convert", spy)

    class Stub:
        def chat(self, *, model, messages, **kw):
            sys_, user = messages[0]["content"], messages[1]["content"]
            if "engagement manager" in sys_:
                n = int(re.search(r"Exactly (\d+) slides", sys_).group(1))
                body = [{"node": f"1.{i + 1}", "title": f"North revenue grew 18% in part {i + 1}",
                         "archetype": "bar_takeaway", "evidence": []} for i in range(n - 1)]
                out = {"slides": [{"node": "0", "title": "Northwind growth plan", "archetype": "cover"}] + body}
            elif "ONE consulting slide" in sys_:
                x = json.loads(user.split("This slide: ", 1)[1].split("\n\nFacts", 1)[0])
                out = dict(x, subtitle="Board discussion") if x["archetype"] == "cover" else dict(
                    x, subtitle="Revenue by region, $m, 2025", source={"text": "Company accounts"},
                    chart={"kind": "bar", "categories": ["North", "South", "East"],
                           "series": [{"name": "Revenue", "values": [420, 310, 220]}], "unit": "$m"},
                    takeaway={"text": "North carries the growth"}, bullets=[{"text": "North grew 18% on new stores"}])
            elif "Fix this one consulting slide" in sys_:
                out = json.loads(user.split("Slide:\n", 1)[1].split("\n\nFacts", 1)[0])
            else:
                out = {"edits": []}
            return {"choices": [{"message": {"content": json.dumps(out)}}]}
    monkeypatch.setattr(B, "MODEL", "main")
    monkeypatch.setattr(B, "STORY_MODEL", "main")
    res = B.build("Northwind revenue was $420m in the North, $310m in the South and $220m in the East in 2025; "
                  "North grew 18%.", str(tmp_path), 4, client=Stub(), task_id="t")
    qa = json.loads((tmp_path / "qa.json").read_text())
    assert set(qa["office"]) >= {"launches", "conversions", "cache_hits", "failures", "queue_s", "convert_s"}
    assert len(res["rounds"]) >= 2                          # the deck was drawn and validated more than once
    if OR.available():
        assert asked.count("deck.pptx") == 1, asked
        assert qa["office"]["conversions"] + qa["office"]["cache_hits"] == 1 and qa["office"]["launches"] <= 1
    else:
        assert asked == [] and qa["office"]["conversions"] == 0 and qa["rules"]["P1"] == "not_run"
