"""The job on the screen in Arabic (parked since 0.0.54, drawn by the tests only): counted words in their own forms, rows from the right."""
from __future__ import annotations

import re

import pytest

from tests.job_record import file, write_job
from tests.ui_rig import rig_fixture

sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("job_arabic", {"MH_TEST_UI_LANG": "ar"})
plain = lambda t: re.sub(r"[\u200e\u200f\u2066-\u2069]", "", t)      # noqa: E731


def test_file_cards(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        cid = rig.say(pg, rig.tools([rig.sh("printf 'x' > memo.docx; printf 'x' > slide.pptx; printf 'x' > model.xlsx")]))
        write_job(rig.mh, cid, files=[file("f1", "document", "Credit memo", limit=2, path="memo.docx", state="made", length=5),
                                      file("f2", "deck", "Slide", limit=1, path="slide.pptx", state="made", length=1),
                                      file("f3", "workbook", "Model", path="model.xlsx", state="made", length=4)])
        pg.evaluate("() => poll(S.cur)")
        pg.wait_for_selector(".jobover")
        got = [plain(t) for t in pg.locator(".pvcards .pvcm").all_inner_texts()]
        assert "5 صفحات، أكثر من الحد بـ 3" in got[0] and "شريحة واحدة، والحد 1" in got[1] and "4 أوراق" in got[2], got
        assert pg.evaluate("() => document.documentElement.dir") == "rtl" and pg.errors == []
