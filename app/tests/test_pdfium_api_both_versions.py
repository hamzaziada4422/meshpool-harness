"""The Mac builds pin pypdfium2 4.30.1 (packaging/mac/constraints.txt: 5.x needs macOS 12); Linux, Windows and CI get 5.x.
Page objects' 5.x methods do not exist on 4.30.1, and the callers swallow the AttributeError: in 0.0.31 every scanned
PDF page on a Mac was taken for a blank page. CI runs 5.x, so it never sees that. Call them through
meshpool_harness.pdfium_lock.obj_bounds / image_px, which work on both."""
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
FIVE_ONLY = re.compile(r"\.(get_bounds|get_px_size)\(")


def test_no_code_calls_a_pypdfium2_5_only_method_directly():
    bad = []
    for p in APP.rglob("*.py"):
        if "tests" in p.parts or p.name == "pdfium_lock.py" or "third_party" in p.parts:
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if FIVE_ONLY.search(line) and not line.lstrip().startswith("#"):
                bad.append(f"{p.relative_to(APP)}:{n}: {line.strip()}")
    assert not bad, "use pdfium_lock.obj_bounds / image_px (works on pypdfium2 4.30.1, the Mac build):\n" + "\n".join(bad)


def test_the_mac_pin_is_still_4():
    pin = (APP.parent / "packaging" / "mac" / "constraints.txt").read_text()
    assert re.search(r"(?m)^pypdfium2==4\.", pin), "the Mac pin moved: recheck pdfium_lock's 4.x fallbacks"
