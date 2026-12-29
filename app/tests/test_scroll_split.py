"""The failing test's steps. split: the receipt is drawn in one frame and the end of the turn 150 ms later, as when the server's two events come in two parcels.
before: where the last question stands as the test reads it, in an animation frame. painted: where it stands once that frame is on the screen."""
import json
import sys

import pytest
from tests.ui_rig import rig_fixture
sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("scroll_split")
SPLIT = """() => { const was = drainQ; window._cut = 0; window.drainQ = (cur, all) => { const i = cur.q.findIndex(e => (e.ev || e).type === 'receipt');
  if (i < 0 || i === cur.q.length - 1 && !window._always) { if (i >= 0) _cut += 1000; return was(cur, all); }
  const rest = cur.q.splice(i + 1); _cut++; was(cur, true); setTimeout(() => { cur.q.unshift(...rest); wakeFrame(); }, 150); }; }"""
REC = """() => { window._r = []; window._p = []; const col = document.querySelector('#col'), el = [...col.querySelectorAll('.msg-user')].pop(); let last = el.getBoundingClientRect().top, lastP = last, was = null;
  const snap = () => ({min: col.style.minHeight, h: col.offsetHeight, k: [...col.children].slice([...col.children].indexOf(el)).map(n => (n.id || n.className) + ':' + Math.round(n.getBoundingClientRect().height))});
  const ch = new MessageChannel(); ch.port1.onmessage = () => { const y = el.getBoundingClientRect().top; if (y > lastP + 1) _p.push(Math.round(y - lastP)); lastP = y; };
  const go = () => { const y = el.getBoundingClientRect().top, now = snap(); if (y > last + 1) _r.push({down: Math.round(y - last), was, now}); last = y; was = now; ch.port2.postMessage(0); window._go = requestAnimationFrame(go); }; go(); }"""
@pytest.mark.parametrize("split", [False, True])
def test_diag(rig, split):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1360, 860); pg.set_default_timeout(60000)
        d = rig.folder(f"Follow{split}"); rig.new(pg, d)
        for i in range(3): rig.say(pg, f"show python code {i}")
        if split: pg.evaluate(SPLIT)
        for i in range(4):
            pg.evaluate("n => { $('#input').value = n; sendNow(); }", rig.tools([rig.sh(f"python3 -c \"from openpyxl import Workbook as W; w=W(); w.active['A1']={i}; w.save('made{i}.xlsx')\"; sleep 1")]))
            pg.wait_for_selector("#working"); pg.wait_for_timeout(400); pg.evaluate(REC)
            pg.wait_for_function("n => document.querySelectorAll('.pvcards').length > n", arg=i)
            pg.wait_for_function("() => S.cur.view.state === 'idle'")
            pg.wait_for_function("n => document.querySelectorAll('.after010 .chkline').length > n", arg=i)
            pg.wait_for_timeout(1500)
            r = pg.evaluate("() => { cancelAnimationFrame(window._go); return {before: _r, painted: _p, cut: window._cut}; }")
            print("SPLIT split" if split else "SPLIT plain", i, json.dumps(r), file=sys.stderr, flush=True)
