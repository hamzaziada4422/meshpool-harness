"""Local table reading: boxes into rows and columns (no OCR needed), and one real page when the OCR parts are installed."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import numnorm as N, ocr, ocrtable as OT  # noqa: E402

FIX = Path(__file__).resolve().parents[2] / "testkit" / "ocr" / "fixtures"


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _item(t, x0, y0, x1=None, h=20, conf=0.95):
    return OT.Item(t, conf, box(x0, y0, x1 or x0 + 8 * len(t), y0 + h))


def test_boxes_become_rows_and_columns_left_to_right():
    its = [_item("2024", 400, 10), _item("2023", 560, 10),
           _item("Revenue", 20, 50), _item("1,284,560", 380, 50), _item("1,176,230", 540, 50),
           _item("Cost of sales", 20, 90), _item("(742,310)", 390, 91), _item("(695,880)", 550, 90)]
    d = OT.table(its)
    assert d["columns"] == ["2024", "2023"]
    assert d["rows"][0] == {"label": "Revenue", "values": ["1,284,560", "1,176,230"]}
    assert d["rows"][1]["values"] == ["(742,310)", "(695,880)"]


def test_right_to_left_pages_put_the_nearest_column_first_and_keep_label_order():
    its = [_item("٢٠٢٤", 560, 10), _item("٢٠٢٣", 400, 10),
           _item("الإيرادات", 700, 50), _item("1,284,560", 540, 50), _item("1,176,230", 380, 50)]
    d = OT.table(its)
    assert d["columns"] == ["2024", "2023"]
    assert d["rows"][0]["label"] == "الإيرادات"
    assert d["rows"][0]["values"] == ["1,284,560", "1,176,230"]


def test_a_blank_cell_stays_blank_and_eastern_digits_are_left_to_the_model():
    its = [_item("2024", 400, 10), _item("2023", 560, 10),
           _item("Goodwill", 20, 50), _item("98,500", 400, 50),
           _item("Other", 20, 90), _item("٢١٦٥٨٠٥", 400, 90), _item("12,000", 560, 90)]
    d = OT.table(its)
    assert d["rows"][0]["values"] == ["98,500", None]
    assert d["rows"][1]["values"] == [None, "12,000"]


def test_overlapping_boxes_keep_the_better_reading():
    a = [_item("1,284,560", 100, 10, conf=0.60)]
    b = [_item("1,284,580", 100, 10, conf=0.90)]
    assert OT._merge(a, b)[0].text == "1,284,580"
    c = [_item("Revenue", 100, 10, conf=0.99)]
    d = [_item("1,284,580", 100, 10, conf=0.50)]
    assert OT._merge(c, d)[0].text == "1,284,580"          # a box that holds a number is taken from the reader that saw digits


def test_the_arabic_model_file_is_checked_before_it_is_used(tmp_path, monkeypatch):
    f = tmp_path / "arabic_PP-OCRv5_rec_mobile.onnx"
    f.write_bytes(b"not the model")
    assert not ocr._verified(f, "arabic")
    assert ocr._verified(f, "cyrillic")


@pytest.mark.skipif(not ocr.available(), reason="local OCR is not installed")
def test_a_real_page_is_read_into_the_right_numbers():
    from PIL import Image
    import numpy as np
    truth = json.loads((FIX / "truth.json").read_text(encoding="utf-8"))["fixtures"]["en_pl.jpg"]["rows"]
    d = OT.read(np.asarray(Image.open(FIX / "en_pl.jpg").convert("RGB")))
    got = {tuple(N.parse(v).value if v and N.parse(v) else None for v in r["values"]) for r in d["rows"]}
    assert all(tuple(t["values"]) in got for t in truth)


def test_the_build_pins_the_same_arabic_model_the_app_checks():
    import importlib.util
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("mp_bt_ocr", root / "packaging" / "bundled_tools.py")
    bt = importlib.util.module_from_spec(spec)
    sys.modules["mp_bt_ocr"] = bt
    spec.loader.exec_module(bt)
    assert bt.OCR_MODELS["arabic_PP-OCRv5_rec_mobile.onnx"][0] == ocr.MODEL_SHA256["arabic"]
    build = (root / "packaging" / "build_all.py").read_text(encoding="utf-8")
    mac = build[build.index("def mac_app"):build.index("def git_linux")] if "def mac_app" in build else ""
    assert "ocr_models(" not in mac                          # the Mac apps carry no OCR (macOS 11 floor)
