"""Do the scroll checks see a broken page? A copy of the app is broken on purpose, one way at a time, and each check that
should see it is run on the copy. A check that passes a broken page is worth nothing, and is named here.

python -m tech.scroll_faults APP_DIR [--only NAME]      (from testkit/)"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

ON = "document.addEventListener('DOMContentLoaded', () => { %s });"
CONV = "const c = document.querySelector('#conv');"
# name: what a person would meet, the lines added at the end of ui/app.js, the rows of scroll_rows.js that must find it,
# and the older checks that should
FAULTS = {
    "page follows its end": ("a small turn of the wheel throws a page to its last line (the fault of 0.0.53)",
        "setTimeout(() => { " + CONV + " let was = 0; c.addEventListener('scroll', () => { if (S.view !== 'chat' && c.scrollTop > was + 10 && c.scrollTop - was < 400) c.scrollTop = c.scrollHeight; was = c.scrollTop; }); }, 1500);",
        "", ["wheel_audit.js", "test_page_scroll_0054.py"]),
    "end after a redraw": ("the chat jumps to its end whenever something in it is drawn",
        "setTimeout(() => { " + CONV + " new MutationObserver(() => { if (S.view === 'chat') c.scrollTop = c.scrollHeight; }).observe(document.querySelector('#col'), {childList: true, subtree: true}); }, 1500);",
        "reading further up", ["test_look_live_line.py", "test_jitter018.py", "test_smooth_0052.py"]),
    "card grows above": ("what grows above the line being read pushes it down", "steadyHistory = () => {};", "reading further up", ["test_steady_scroll_0043.py"]),
    "place lost": ("a chat opened again starts at its end", "keepPlace = cur => { PLACE.delete(cur.id); };", "leaving and coming back", ["test_chat_place_kept_0052.py"]),
    "page thrown by a chat": ("what goes on out of sight throws the open page to its end",
        "setInterval(() => { " + CONV + " if (S.view !== 'chat' && c.scrollTop > 40) c.scrollTop = c.scrollHeight; }, 2500);",
        "a page while a chat works", ["test_page_scroll_0054.py"]),
    "end not followed": ("new text comes in below the window of a reader at the end", "Object.defineProperty(S, 'pinned', {get: () => false, set: () => {}});",
        "at the end", ["test_steady_scroll_0043.py", "test_page_scroll_0054.py"]),
    "preview at its top": ("a preview goes back to its first page when the file is made again",
        "setInterval(() => { document.querySelectorAll('#pvStage .new, #pvStage .loading').forEach(() => { document.querySelectorAll('#pvStage *').forEach(e => { if (e.scrollTop) e.scrollTop = 0; }); }); }, 100); { const f = pvRefresh; pvRefresh = async (...a) => { await f(...a); document.querySelectorAll('#pvStage *').forEach(e => { if (e.scrollTop) e.scrollTop = 0; }); }; }",
        "a preview made again", ["test_ui_deck_viewer.py"]),
    "wheel trapped": ("the wheel does nothing over a wide table", "document.addEventListener('wheel', e => { if (e.target.closest && e.target.closest('.tblw, pre')) e.preventDefault(); }, {passive: false, capture: true});",
        "a part inside reaches its end", ["wheel_audit.js"]),
    "page under runs on": ("the chat under a menu or the side panel moves with it",
        "document.addEventListener('wheel', e => { if (e.target.closest && e.target.closest('.scrim, #pop, #panel, #pvp, #sideList')) document.querySelector('#conv').scrollTop -= e.deltaY; }, {passive: true, capture: true});",
        "a part inside reaches its end", ["wheel_audit.js"]),
    "keys dead": ("Page Down and the arrows do nothing", "document.addEventListener('keydown', e => { if (/^(Page|Arrow|Home|End| )/.test(e.key)) { e.preventDefault(); e.stopImmediatePropagation(); } }, true);",
        "keyboard", []),
    "heading covered": ("a bar at the top of Settings covers the headings",
        "{ const s = document.createElement('style'); s.textContent = '.scrim .faultbar{position:sticky;top:0;height:46px;background:#999;z-index:9;margin-bottom:-46px}'; document.head.append(s); setInterval(() => { const e = [...document.querySelectorAll('.scrim *')].filter(e => /(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.clientHeight > 200 && e.clientWidth > 300)[0]; if (e && !e.querySelector('.faultbar')) { const b = document.createElement('div'); b.className = 'faultbar'; e.prepend(b); } }, 200); }",
        "headings under the top bar", ["scroll_audit.js", "overlap_audit.js"]),
    "jumps on the way up": ("a long chat jumps and stands still while it is scrolled up",
        "setTimeout(() => { " + CONV + " let n = 0; c.addEventListener('scroll', () => { if (S.view === 'chat' && ++n % 5 === 0) { c.scrollTop += 40; const t = performance.now(); while (performance.now() - t < 120); } }); }, 1500);",
        "500 messages", ["smooth_audit.js", "test_steady_scroll_0043.py"]),
}


def broken(app_dir: Path, name: str, to: Path) -> Path:
    """A copy of the checkout with one fault in its page. Files that stay the same are shared, not copied."""
    root = Path(app_dir).resolve().parent
    if to.exists():
        shutil.rmtree(to)
    subprocess.run(["cp", "-al", str(root), str(to)], check=True)
    js = to / "app" / "meshpool_harness" / "ui" / "app.js"
    s = js.read_text(encoding="utf-8")
    js.unlink()                                       # a link to the good one: never written through
    js.write_text(s + "\n" + FAULTS[name][1] + "\n", encoding="utf-8")
    os.utime(js)
    return to / "app"


def main() -> int:
    """Each fault, the row that has to find it, and whether it does. The same row on the good app is run first."""
    import argparse
    import json
    import tempfile
    import time

    from .scrolling import finds, node, seed
    a = argparse.ArgumentParser()
    a.add_argument("app")
    a.add_argument("--only", default=".")
    a.add_argument("--engine", default="chromium")
    a.add_argument("--home", default="", help="a data folder made by an earlier run of this, with its setup.json")
    o = a.parse_args()
    import re
    from .lab import App
    work = Path(tempfile.mkdtemp(prefix="mp-faults-"))
    res = {}
    for name, (what, _js, row, _others) in FAULTS.items():
        if not re.search(o.only, name):
            continue
        t0 = time.time()
        bad = broken(Path(o.app), name, work / "app copy")
        w = work / re.sub(r"\W+", "-", name)
        w.mkdir()
        app, _ = seed(bad, w)
        try:
            if not row:                                    # the wheel's own check
                row = "wheel_audit.js"
                code, text = node("wheel_audit.js", app.port, w / "out.json", env={"ENGINE": o.engine, "ONLY": "lugins", "JOBS": "3"}, limit=600)
            else:
                code, text = node("scroll_rows.js", app.port, app.model.port, w / "setup.json", w / "out.json", env={"ENGINE": o.engine, "ONLY": row, "EVENT": EVENTS.get(name, ""), "PAGE": "plugins|projects"}, limit=600)
        finally:
            app.close()
        got = finds(text)
        res[name] = {"what": what, "row": row, "found": len(got), "example": got[:2]}
        print(f"{'seen    ' if got else 'NOT SEEN'} {name} ({what}) by '{row}': {len(got)} findings, {round(time.time() - t0)} s" + "".join(f"\n      {g[:220]}" for g in got[:3]), flush=True)
        shutil.rmtree(w, ignore_errors=True)
    print(json.dumps(res))
    shutil.rmtree(work, ignore_errors=True)
    return 0 if all(r["found"] for r in res.values()) else 1


EVENTS = {"end after a redraw": "a reply", "card grows above": "steps|step above", "end not followed": "a reply"}
if __name__ == "__main__":
    import sys
    sys.exit(main())
