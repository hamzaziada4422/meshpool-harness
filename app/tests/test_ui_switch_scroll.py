"""Gate 13, leaving a chat at once: a chat that was opened, or that works on, asks for its own end up to two frames later. By then a page or
another chat can be in the same box, and it must not be moved. Left after 0, 1, 2 and 5 frames, in Chromium and in the engine of the Mac app."""
from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest

from tests.ui_rig import REPO, rig_fixture

sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("switch_scroll")
FRAMES = [0, 1, 2, 5]
# In the page: open chat a, leave it after n frames, and follow where the other page or chat stands, after each paint.
SWITCH = """async ({a, b, to, n, ms}) => {
  const c = document.querySelector('#conv'), frame = () => new Promise(f => requestAnimationFrame(f)), painted = () => new Promise(f => requestAnimationFrame(() => setTimeout(f, 0)));
  const wait = ms => new Promise(f => setTimeout(f, ms)), shown = async id => { while (!(S.view === 'chat' && S.cur && S.cur.id === id && !S.cur.stage)) await frame(); };
  if (!document.querySelector('#tallpage')) { const s = document.createElement('style'); s.id = 'tallpage'; s.textContent = 'body.tallpage #col::after{content:"";display:block;height:3000px}'; document.head.append(s); }
  closeSettings(); document.body.classList.remove('tallpage');
  const up = by => { c.dispatchEvent(new WheelEvent('wheel', {deltaY: -by, bubbles: true})); c.scrollTop -= by; };
  const line = () => { const top = c.getBoundingClientRect().top; const e = [...document.querySelectorAll('#col p, #col li, #col pre, #col .msg-user')].find(e => { const r = e.getBoundingClientRect(); return r.height && r.top >= top; }); return e ? [e.textContent.trim().slice(0, 60), e.getBoundingClientRect().top] : ['', 0]; };
  let want = null;
  if (to === 'chat') { openThread(b); await shown(b); await wait(700); c.scrollTop = c.scrollHeight; await wait(200); up(500); await wait(1200); want = [c.scrollTop, ...line()]; }
  openThread(a); await shown(a);
  for (let i = 0; i < n; i++) await frame();
  if (to === 'settings') openSettings('permissions'); else if (to === 'chat') { openThread(b); await shown(b); } else { goPage(to); document.body.classList.add('tallpage'); }
  const box = () => to === 'settings' ? [...document.querySelectorAll('.modal, .modal *')].find(e => /auto|scroll/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 60) : c;
  if (to !== 'chat') { await frame(); if (!box()) await wait(600); for (let i = 0; i < 150 && box() && box().scrollHeight - box().clientHeight < 200; i++) await wait(20); if (box()) box().scrollTop = 200; want = [box() ? box().scrollTop : -1]; }
  const at = [], t0 = performance.now();
  while (performance.now() - t0 < ms) { await painted(); const l = to === 'chat' ? line() : null; at.push(l ? [Math.round(c.scrollTop), l[0], Math.round(l[1])] : [box() ? Math.round(box().scrollTop) : -1]); }
  for (const t = performance.now(); S.settling && performance.now() - t < 8000;) await frame();             // a busy computer paints late
  const off = r => to === 'chat' ? (r[1] === want[1] ? Math.abs(r[2] - want[2]) : 9999) : Math.abs(r[0] - want[0]);
  return {to, n, want, moved: Math.max(...at.map(off)), end: at[at.length - 1], first: at.findIndex(r => off(r) > 1), view: S.view, settling: !!S.settling, settle: document.querySelector('#col').classList.contains('settle')}; }"""
FIND = """async ({a, b, words}) => {
  const c = document.querySelector('#conv'), wait = ms => new Promise(f => setTimeout(f, ms));
  openThread(a); while (S.cur.stage) await wait(20); await wait(500); findInChat(words); const there = c.scrollTop;
  c.dispatchEvent(new WheelEvent('wheel', {deltaY: 60, bubbles: true})); c.scrollTop += 60; const own = c.scrollTop - there; await wait(700); const person = c.scrollTop - there - own;
  findInChat(words); openThread(b); while (S.cur.stage) await wait(20); await wait(60); const was = c.scrollTop; await wait(700);
  return {own, person, other: c.scrollTop - was}; }"""
NODE = """const {launch} = require(process.argv[1]); (async () => { const {base, jobs} = JSON.parse(require('fs').readFileSync(0, 'utf8')); const b = await launch(); try {
  const pg = await (await b.newContext({viewport: {width: 1200, height: 560}})).newPage(), errors = []; pg.on('pageerror', e => errors.push(e.message));
  await pg.addInitScript(() => { try { localStorage.setItem('mp_onbDone', '1'); localStorage.setItem('mp_permsAsked', '1'); } catch (e) {} });
  await pg.goto(base + '/'); await pg.waitForFunction('() => typeof S === "object" && S.booted && S.threads', undefined, {timeout: 60000});
  const out = []; for (const [fn, arg] of jobs) out.push(await pg.evaluate(fn, arg)); console.log(JSON.stringify({out, errors})); } finally { await b.close(); } })().catch(e => { console.error(e); process.exit(1); });"""


def _webkit(rig, jobs):
    r = subprocess.run(["node", "-e", NODE, str(REPO / "testkit" / "webkit_gtk.js")], input=json.dumps({"base": rig.base, "jobs": jobs}), capture_output=True, text=True, timeout=300, env=dict(os.environ))
    assert r.returncode == 0, r.stderr[-1500:]
    got = json.loads(r.stdout.strip().splitlines()[-1])
    assert got["errors"] == []
    return got["out"]


@pytest.fixture(scope="module", params=["chromium", "webkit"])
def play(request, rig):
    """run([(function, argument), ...]) in a window of that engine."""
    if request.param == "webkit" and not (shutil.which("WebKitWebDriver") and shutil.which("node")):
        pytest.skip("WebKitGTK's driver is not on this computer")
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1200, 560)
        if not hasattr(rig, "pair"):
            rig.pair = []
            for name in ("Kiln", "Harbour"):
                rig.new(pg)
                for i in range(4):
                    rig.say(pg, f"show python code {name} {i}")
                rig.pair.append(pg.evaluate("() => S.cur.id"))
        rig.pg = pg

        def run(jobs):
            if request.param == "webkit":
                return _webkit(rig, jobs)
            out = [pg.evaluate(*j) for j in jobs]
            assert pg.errors == []
            return out
        yield run


def _jobs(rig, to, ms=900):
    a, b = rig.pair
    return [(SWITCH, dict(a=a, b=b, to=to, n=n, ms=ms)) for n in FRAMES]


@pytest.mark.parametrize("to", ["plugins", "artifacts", "settings", "chat"])
def test_what_is_opened_right_after_a_chat_stays_where_it_is(rig, play, to):
    got = play(_jobs(rig, to))
    assert [g["moved"] <= 1 and not g["settling"] and not g["settle"] and g["want"][0] >= 100 for g in got] == [True] * 4, got


@pytest.mark.parametrize("to", ["plugins", "chat"])
def test_a_reply_that_runs_behind_moves_nothing(rig, play, to):
    a = rig.pair[0]
    rig.pg.evaluate("async id => { openThread(id); while (S.cur.stage) await new Promise(f => setTimeout(f, 20)); }", a)
    rig.pg.wait_for_timeout(300)
    rig.send(rig.pg, rig.tools([rig.sh("sleep 2; echo a"), rig.sh("sleep 100")], "Do this behind."))
    rig.pg.wait_for_selector("#working")
    try:
        got = play(_jobs(rig, to, 2500))
        state = rig.pg.evaluate("async id => (await api(`/api/agent/${id}?since=999999`)).state", a)
    finally:
        rig.pg.evaluate("async id => { openThread(id); await stopNow(); }", a)
        rig.pg.wait_for_function("() => S.cur.view && S.cur.view.state === 'idle'")
    assert state == "working"
    assert [g["moved"] <= 1 and not g["settling"] for g in got] == [True] * 4, got


def test_the_jump_to_a_found_word_is_made_for_its_chat_and_only_until_the_person_moves(rig, play):
    a, b = rig.pair
    got = play([(FIND, dict(a=a, b=b, words="Kiln 1"))])[0]
    assert got["own"] >= 50 and abs(got["person"]) <= 1 and abs(got["other"]) <= 1, got


def test_a_page_moved_by_a_chat_that_is_gone_is_seen(rig, play):
    """The fault put in on purpose: the end is asked for two frames later, whoever is on the screen."""
    bad = SWITCH.replace("const at = [],", "const late = () => S.settling ? setTimeout(late, 50) : (c.scrollTop = to === 'chat' ? 0 : c.scrollHeight); setTimeout(late, 200); const at = [],")
    assert bad != SWITCH
    a, b = rig.pair
    got = play([(bad, dict(a=a, b=b, to=to, n=1, ms=2500)) for to in ("plugins", "chat")])
    assert all(g["moved"] > 100 for g in got), got
