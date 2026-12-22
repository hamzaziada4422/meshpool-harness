"""0.0.52, from the hands-on test: a call that got no answer is not "unpriced", and file cards keep their order."""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

from test_ws09_ui import app, page  # noqa: F401 - app and page are fixtures

CARDS = """() => {
  S.cur = {id: 'x', turn: 1, view: {id: 'x', workdir: '/w', turns: []}, log: []}; S.view = 'chat';
  const files = ['chart.png', 'notes.csv', 'b.docx', 'a.xlsx'];
  const draw = () => {
    const w = document.createElement('div'), foot = document.createElement('div');
    foot.className = 'turnfoot'; w.append(foot); $('#col').append(w); pvTurnCards(S.cur, foot, 1);
    return files.map(f => [w.textContent.indexOf(f), f]).filter(x => x[0] >= 0).sort((a, z) => a[0] - z[0]).map(x => x[1]);
  };
  S.cur.tpaths = files; const live = draw();
  S.cur.tpaths = []; S.cur.view.turns = [{n: 1, changed: [...files].reverse().map(p => ({path: p, status: 'added'}))}];
  return [live, draw()];
}"""


def test_file_cards_keep_their_order_after_a_reload(page):  # noqa: F811
    live, again = page.evaluate(CARDS)
    assert live == again and len(live) >= 3 and live[0] == "a.xlsx", (live, again)


def test_a_call_that_got_no_answer_is_not_an_unpriced_call(monkeypatch):
    from meshpool_harness.hrouter import outcomes as OUT
    rows = []
    monkeypatch.setattr(OUT, "_append", rows.append)
    u = {"in": 100, "out": 10, "calls": 4, "cost": 0.03, "unpriced_calls": 3, "failed_calls": 3}
    s = SimpleNamespace(agent=SimpleNamespace(usage=u, model="m"), id="c", events=[], harness={"id": "meshpool-work"},
                        t_turn=time.time())
    OUT.log_turn(s, None, {})
    assert rows[0]["unpriced_calls"] == 0 and rows[0]["cost_usd"] == 0.03, rows


def test_a_turn_counts_its_calls_without_an_answer():
    from meshpool_harness.agent import core
    recs = [{"cost": None, "failed": True}, {"cost": None}, {"cost": 0.1}]
    a = SimpleNamespace(_absorb_lock=threading.Lock(), usage={}, emit=lambda e: None, _task=SimpleNamespace(poll=lambda: recs))
    cls = next(c for c in vars(core).values() if isinstance(c, type) and "_absorb_usage" in vars(c))
    cls._absorb_usage(a, {})
    assert (a.usage["unpriced_calls"], a.usage["failed_calls"]) == (2, 1), a.usage
