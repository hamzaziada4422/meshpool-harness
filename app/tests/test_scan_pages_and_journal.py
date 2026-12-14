"""Two bugs found on an M4 Mac in Dec 2026 (0.0.31 had both):

- pdfpages used pypdfium2 5's names (get_bounds, get_px_size). The Mac app bundles pypdfium2 4.30.1, where they are
  get_pos and get_size; the AttributeError was swallowed and every scanned PDF page was taken for a blank page, so a
  scanned annual report built nothing ("no statement years were read").
- Checkpoint.clear() stopped at the first folder in the journal; on macOS that folder came before steps.jsonl, so a new
  request in the same job folder was answered from the previous request's work."""
from pathlib import Path

from meshpool_harness import checkpoint as CP
from meshpool_harness import pdfium_lock as PL
from meshpool_harness import pdfpages as PP

FIX = Path(__file__).resolve().parents[2] / "testkit" / "ocr" / "fixtures" / "report_en.pdf"


def test_a_scanned_pdf_is_read_as_scans_not_blank_pages():
    infos = PP.classify(FIX, None)
    assert infos and all(i.kind == "scan" for i in infos), [(i.index, i.kind) for i in infos]


class _V4:
    def get_pos(self):
        return (1.0, 2.0, 3.0, 4.0)

    def get_size(self):
        return (300, 200)


class _V5:
    def get_bounds(self):
        return (5.0, 6.0, 7.0, 8.0)

    def get_px_size(self):
        return (900, 800)


def test_page_object_helpers_work_on_pypdfium2_4_and_5():
    assert PL.obj_bounds(_V4()) == (1.0, 2.0, 3.0, 4.0) and PL.image_px(_V4()) == (300, 200)
    assert PL.obj_bounds(_V5()) == (5.0, 6.0, 7.0, 8.0) and PL.image_px(_V5()) == (900, 800)


def test_another_request_clears_the_whole_journal_folders_included(tmp_path):
    cp = CP.Checkpoint(tmp_path, read=True, fp="request-one")
    cp.put("spec:1", {"built": True})
    (cp.dir / "aaa-kept-copies").mkdir()                       # sorts before steps.jsonl, as on macOS
    (cp.dir / "aaa-kept-copies" / "book.xlsx").write_bytes(b"x")
    assert CP.Checkpoint(tmp_path, read=True).steps()
    other = CP.Checkpoint(tmp_path, read=True, fp="request-two")
    assert not other.steps() and not (cp.dir / "aaa-kept-copies").exists()
