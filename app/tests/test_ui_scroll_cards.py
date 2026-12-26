"""Gate 13 for what this run put on the screen: the page moves when the person moves it, by as much, and at no other time; only a reader at the end follows.
The cards of a job, a figure's card, "what changed" and the side panel are changed by the app while somebody reads: the line being read stays."""
from __future__ import annotations

import signal

import pytest

from tests.job_record import decision, figure, file, write_book, write_job
from tests.ui_rig import IDLE, rig_fixture

sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("scroll_cards")
FILES = [file("f1", "document", "Credit memo", limit=2), file("f2", "deck", "Slide", limit=1), file("f3", "workbook", "Model")]
FILL = """n => { const d = document.createElement('div'); d.className = 'msg-ai fill'; d.innerHTML = Array.from({length: n}, (_, i) => `<p id="ln${i}">Line ${i} of an answer that is long enough to read.</p>`).join('');
  const at = document.querySelector('#col > .jobat') || [...document.querySelectorAll('#col > .msg-user')].pop(); at.after(d); }"""
TOP = "s => { const r = document.querySelector(s).getBoundingClientRect(); return r.height ? r.top : null; }"
CONV = "() => document.querySelector('#conv').scrollTop"


def _work(rig, pg, seconds=25):
    rig.new(pg)
    cid = rig.send(pg, rig.tools([rig.sh(f"sleep {seconds}")], "Memo, slide and model."))
    pg.wait_for_selector("#working")
    write_job(rig.mh, cid, files=FILES, decisions=[decision("d1", "Lend the $40m?")])
    try:
        pg.wait_for_selector(".sheet")
    except Exception as e:
        raise AssertionError(pg.evaluate("() => { const at = document.querySelector('.jobat'); return JSON.stringify([S.pinned, S.cur.ready, S.cur.view?.state, S.cur.view?.job, S.cur.jobTurn, S.cur.turn, at?._until - Date.now(), at?.outerHTML, document.querySelector('#col').innerText.slice(0, 400)]); }")) from e
    pg.evaluate(FILL, 60)
    pg.wait_for_timeout(300)
    return cid


def _wheel(pg, by):
    """One turn of the wheel, and what the chat moved by once it is at rest."""
    was = pg.evaluate(CONV)
    pg.mouse.wheel(0, by)
    pg.evaluate("""was => new Promise(done => { const e = document.querySelector('#conv'), t0 = performance.now(); let last = -1, same = 0;
      const tick = () => { same = e.scrollTop === last ? same + 1 : 0; last = e.scrollTop; same > 8 && (last !== was || performance.now() - t0 > 1500) ? done() : requestAnimationFrame(tick); }; tick(); })""", was)
    return pg.evaluate(CONV) - was


def _read(pg, by):
    """The person turns the wheel: from the start of the turn, as far as asked."""
    b = pg.locator("#conv").bounding_box()
    pg.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    _wheel(pg, -100000)
    if by:
        assert _wheel(pg, by) == by


def _line(pg) -> str:
    return pg.evaluate("""() => { const c = document.querySelector('#conv').getBoundingClientRect();
      return '#' + [...document.querySelectorAll('.fill p')].find(p => p.getBoundingClientRect().top > c.top + c.height * .55).id; }""")


def _still(pg, line, was, ms):
    """The line, frame by frame, for that long: how far it was from its place at most."""
    return pg.evaluate("""([s, was, ms]) => new Promise(done => { const e = document.querySelector(s), t0 = performance.now(); let far = 0;
      const tick = () => { far = Math.max(far, Math.abs(e.getBoundingClientRect().top - was)); performance.now() - t0 < ms ? requestAnimationFrame(tick) : done(far); }; tick(); })""", [line, was, ms])


@pytest.mark.parametrize("by", [0, 120, 900])
def test_the_line_being_read_stays_while_the_job_card_changes(rig, by):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1280, 700)
        cid = _work(rig, pg)
        _read(pg, by)
        line = _line(pg)
        was = pg.evaluate(TOP, line)
        pg.evaluate("() => { const at = document.querySelector('.jobat'); if (at) at._until = Date.now() - 1; }")      # it was there long enough: it may fold
        far = _still(pg, line, was, 2500)
        write_job(rig.mh, cid, files=[{**FILES[0], "state": "making"}, FILES[1], {**FILES[2], "state": "made", "length": 4}], decisions=[decision("d1", "Lend?"), decision("d2", "On what terms?")])
        far = max(far, _still(pg, line, was, 4000))
        pg.evaluate("() => stopNow()")
        far = max(far, _still(pg, line, was, 5000))
        assert far <= 1, f"{line} moved {far:.0f} px"
        assert pg.errors == []


def test_a_reader_at_the_end_keeps_the_newest_line(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1280, 700)
        _work(rig, pg, 12)
        gap = "() => { const c = document.querySelector('#conv'); return c.scrollHeight - c.scrollTop - c.clientHeight; }"
        pg.evaluate("() => { scrollConv(S.cur, true); document.querySelector('.jobat')._until = Date.now() - 1; }")
        pg.wait_for_selector("#jobNow", state="attached")
        pg.wait_for_timeout(500)
        assert pg.evaluate(gap) < 2
        pg.wait_for_function(IDLE, timeout=60000)
        pg.wait_for_timeout(2500)
        assert pg.evaluate(gap) < 2 and pg.locator("#jobNow").count() == 0


def test_a_chat_in_the_background_does_not_move_the_page_that_is_open(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1000, 420)
        rig.new(pg)
        rig.say(pg, "Say hello")
        pg.evaluate("() => { S.pinned = true; goPage('plugins'); }")
        pg.wait_for_function("() => S.view !== 'chat'")
        pg.wait_for_timeout(500)
        pg.evaluate("() => { const e = document.createElement('div'); e.innerHTML = '<p style=\"height:40px;margin:0\">x</p>'.repeat(60); document.querySelector('#col').append(e); document.querySelector('#conv').scrollTop = 100; }")
        pg.wait_for_timeout(100)
        pg.evaluate("() => { S.pinned = true; scrollConv(S.cur); }")
        assert pg.evaluate(CONV) == 100
        pg.evaluate("() => scrollConv(S.cur, true)")
        assert pg.evaluate(CONV) == 100


def test_the_side_panel_drawn_again_never_throws_the_reader_back(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1360, 500)
        rig.new(pg)
        rig.say(pg, rig.tools([rig.sh("for i in $(seq 40); do printf x > file$i.txt; done")]))
        pg.evaluate("() => togglePanel('outputs', true)")
        pg.wait_for_function("() => { const b = document.querySelector('#pbody'); return b.scrollHeight > b.clientHeight + 300; }")
        b = pg.locator("#pbody").bounding_box()
        pg.mouse.move(b["x"] + 100, b["y"] + 150)
        pg.mouse.wheel(0, 120)
        pg.wait_for_timeout(400)
        at = "() => document.querySelector('#pbody').scrollTop"
        assert pg.evaluate(at) == 120
        # drawn again under a reader who does nothing: not one frame at another place
        far = pg.evaluate("""() => new Promise(done => { const b = document.querySelector('#pbody'), t0 = performance.now(); let far = 0; panelFresh();
          const tick = () => { far = Math.max(far, Math.abs(b.scrollTop - 120)); performance.now() - t0 < 1200 ? requestAnimationFrame(tick) : done(far); }; tick(); })""")
        assert far == 0
        # and under one who goes on reading
        pg.evaluate("() => panelFresh()")
        pg.wait_for_timeout(170)
        pg.mouse.wheel(0, 100)
        pg.wait_for_timeout(900)
        assert pg.evaluate(at) == 220 and pg.errors == []


@pytest.mark.parametrize("tab", ["session", "files", "diff"])
def test_a_tab_that_loads_its_list_again_shows_the_same_line(rig, tab):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1360, 420)
        d = rig.folder("Lines " + tab)
        for i in range(60):
            (d / f"note{i:02}.txt").write_text("x")
        pg.evaluate("async f => { await post('/api/projects', {action: 'add', path: f}); const v = await post('/api/agent', {workdir: f, kind: 'code', task: 'lines'}); await loadThreads(); openThread(v.id); }", str(d))
        pg.wait_for_function("() => S.cur?.view && !S.cur.stage")
        rig.say(pg, rig.tools([rig.sh("for i in $(seq 60); do echo line $i; done > new.txt")]))
        pg.evaluate("t => togglePanel(t, true)", tab)
        part = """() => [...document.querySelectorAll('#pbody, #pbody *')].filter(e => /auto|scroll/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 130).pop()"""
        pg.wait_for_function(part)
        pg.wait_for_timeout(500)
        b = pg.evaluate(f"() => {{ const r = ({part})().getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }}")
        pg.mouse.move(*b)
        pg.mouse.wheel(0, 120)
        at = f"() => ({part})()?.scrollTop"
        pg.wait_for_function(f"() => ({part})().scrollTop === 120")
        pg.evaluate("() => panelFresh()")
        pg.wait_for_timeout(1800)
        assert pg.evaluate(at) == 120
        pg.evaluate("() => panelFresh()")
        pg.wait_for_timeout(1800)
        pg.mouse.wheel(0, 40)
        pg.wait_for_timeout(900)
        assert pg.evaluate(at) == 160 and pg.errors == []


def test_a_page_that_is_made_again_beside_the_chat_stays_on_its_line(rig):
    """Page 2 of a file is read half way down, a step writes the file anew: the same page, the same line, in every frame."""
    from reportlab.pdfgen.canvas import Canvas
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1360, 480)
        d = rig.folder("Again")
        for name, word in (("note.pdf", "first"), ("new.bin", "second")):
            c = Canvas(str(d / name), pagesize=(600, 800))
            for n in range(3):
                for i in range(40):
                    c.drawString(60, 740 - i * 17, f"Page {n + 1}, line {i}, {word} time.")
                c.showPage()
            c.save()
        rig.new(pg, d)
        rig.say(pg, rig.tools([rig.sh("echo ready")]))
        pg.evaluate("() => { openPreview(curRoot(), 'note.pdf'); }")
        pg.wait_for_function("() => document.querySelector('.pv-pg')?.naturalWidth > 0")
        pg.click("#pvNext")
        pg.wait_for_function("() => !document.querySelector('.pv-pg').classList.contains('loading')")
        b = pg.locator(".pv-pagewrap").bounding_box()
        pg.mouse.move(b["x"] + b["width"] / 2, b["y"] + 100)
        pg.mouse.wheel(0, 150)
        pg.wait_for_function("() => document.querySelector('.pv-pagewrap').scrollTop === 150")
        pg.evaluate("""() => { window._at = []; window._src = document.querySelector('.pv-pg').src; const go = () => { const w = document.querySelector('.pv-pagewrap'); _at.push(w ? w.scrollTop : -1); window._go = requestAnimationFrame(go); }; go(); }""")
        rig.say(pg, rig.tools([rig.sh("cp new.bin note.pdf")]))
        pg.wait_for_function("() => { const i = document.querySelector('.pv-pg'); return i && i.src !== window._src && i.complete && i.naturalWidth > 0 && !i.classList.contains('loading'); }")
        pg.wait_for_timeout(600)
        assert pg.evaluate("() => [...new Set(_at)]") == [150]
        assert pg.inner_text("#pvCount") == "2 / 3" and pg.errors == []


def test_a_long_answer_that_ends_leaves_the_line_being_read(rig):
    """Read further up while a plain answer is being written: at its end the line "Writing the answer" went from above the reader, and the text
    jumped up 33 px. No job, no card."""
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1440, 400)
        rig.new(pg)
        rig.say(pg, "show python code")
        n = pg.locator(".turnfoot").count()
        rig.send(pg, "markdown demo")
        pg.wait_for_function("() => document.querySelector('#working') && S.cur.live && document.querySelector('#conv').getBoundingClientRect().top - document.querySelector('#working').getBoundingClientRect().bottom > 100", timeout=60000)
        rig.mock.send_signal(signal.SIGSTOP)              # half the answer is there, and no more comes until the reader is where they read
        try:
            b = pg.locator("#conv").bounding_box()
            pg.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
            pg.wait_for_function("""() => { const c = document.querySelector('#conv'), k = c.scrollTop + ',' + c.scrollHeight, w = window._rest; if (!w || w.k !== k) { window._rest = {k, t: performance.now()}; return false; }
              return !S.cur.q.length && !S.cur.liveDirty && performance.now() - w.t > 400; }""")      # the last line has opened: until then the end goes on by a few px
            top = pg.evaluate(CONV)
            pg.mouse.wheel(0, -80)
            pg.wait_for_function("t => !S.pinned && Math.abs(document.querySelector('#conv').scrollTop - t + 80) < 2", arg=top)
            got = pg.evaluate("""n => { const c = document.querySelector('#conv'), box = c.getBoundingClientRect(), above = document.querySelector('#working').getBoundingClientRect().bottom < box.top;
              let e = null; for (let y = box.top + 60; y < box.bottom && !e; y += 5) e = document.elementFromPoint(box.left + box.width / 2, y)?.closest('#col p, #col li, #col td, #col pre, #col h2, #col h3');
              const was = e.getBoundingClientRect().top; let far = 0, end = 0;
              window._end = new Promise(done => { const go = () => { far = Math.max(far, Math.abs(e.getBoundingClientRect().top - was)); if (!end && document.querySelectorAll('.turnfoot').length > n && !document.querySelector('#working')) end = performance.now();
                end && performance.now() - end > 2500 ? done({far, there: e.isConnected}) : requestAnimationFrame(go); }; go(); });
              return {above, live: !!S.cur.live}; }""", n)
        finally:
            rig.mock.send_signal(signal.SIGCONT)
        assert got == {"above": True, "live": True}
        got = pg.evaluate("() => window._end")
        assert got["there"] and got["far"] <= 1 and pg.errors == [], got


# look() is called in the painting step of each frame, after the page has put its scroll right (a new observer is told last): what a person sees. A look
# taken after the painting can fall between a change and the next painting, and then finds a place that was never on the screen.
PAINTED = """() => { window.painted = (look, ms, done) => { const t0 = performance.now(), pr = document.createElement('div'); pr.style.cssText = 'position:fixed;left:-9px;top:0;width:1px;height:1px'; document.body.append(pr);
  const f = () => { const ro = new ResizeObserver(() => { ro.disconnect(); look(); }); ro.observe(pr); if (!ms || performance.now() - t0 < ms) requestAnimationFrame(f); else requestAnimationFrame(() => { pr.remove(); done(); }); }; requestAnimationFrame(f); }; }"""
DOWN = """() => { window._down = []; let was = new Map(); const c = document.querySelector('#conv');
  const go = () => { const b = c.getBoundingClientRect(), now = new Map(); for (const e of document.querySelectorAll('#col .ln')) { const y = e.getBoundingClientRect().top; if (y > b.top && y < b.bottom) now.set(e, y); }
    for (const [e, y] of now) if (was.has(e) && y > was.get(e) + 1) { _down.push(Math.round(y - was.get(e))); break; } was = now; };
  painted(go); }"""
LINES = """n => { S.pinned = true; const d = document.createElement('div'); d.innerHTML = Array.from({length: n}, (_, i) => `<p class="ln" style="height:24px;margin:0">Line ${i}</p>`).join(''); document.querySelector('#col').append(d); }"""


@pytest.mark.parametrize("up", [0, 40])
def test_what_goes_at_the_end_of_a_chat_never_pulls_the_text_down(rig, up):
    """A card under the last line goes, during a turn or after it. A finance planner saw the text fall by 374 and by 143 px after the end of a turn, and
    a click meant for "Open in Excel" landed on thumbs down: the room was held for two seconds and then let go under the pointer."""
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1280, 700)
        rig.new(pg)
        rig.say(pg, "Say hello")
        pg.evaluate(LINES, 60)
        pg.evaluate("() => { const d = document.createElement('div'); d.id = 'goes'; d.style.height = '143px'; d.textContent = 'A card'; document.querySelector('#col').append(d); }")
        pg.wait_for_timeout(700)
        if up:
            b = pg.locator("#conv").bounding_box()
            pg.mouse.move(b["x"] + b["width"] / 2, b["y"] + 200)
            pg.mouse.wheel(0, -up)
            pg.wait_for_function("() => !S.pinned")
            pg.wait_for_timeout(300)
        pg.evaluate(PAINTED)
        pg.evaluate(DOWN)
        pg.evaluate("() => document.querySelector('#goes').remove()")
        pg.wait_for_timeout(3000)
        assert pg.evaluate("() => _down") == []
        # what comes next fills the room, and nothing moves for it
        top = pg.evaluate(CONV)
        pg.evaluate("() => { const d = document.createElement('div'); d.style.height = '60px'; document.querySelector('#col').append(d); }")
        pg.wait_for_timeout(300)
        assert pg.evaluate(CONV) == top and pg.evaluate("() => _down") == []
        # and a reader who goes up leaves it behind: nothing empty is under the last line when they come back
        b = pg.locator("#conv").bounding_box()
        pg.mouse.move(b["x"] + b["width"] / 2, b["y"] + 200)
        pg.mouse.wheel(0, -300)
        pg.wait_for_function("t => document.querySelector('#conv').scrollTop === t - 300", arg=top)
        pg.wait_for_timeout(200)
        assert pg.evaluate("() => document.querySelector('#col').style.minHeight") == "" and pg.errors == []


def test_a_picture_that_arrives_late_leaves_the_line_under_it(rig):
    """The picture of a reply came 2.5 s after the text, above the line that was being read in the same reply: 509 px down."""
    from PIL import Image
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1280, 700)
        d = rig.folder("Picture")
        Image.new("RGB", (900, 700), (40, 90, 140)).save(d / "late.png")
        rig.new(pg, d)
        rig.say(pg, "Say hello")
        held = []
        pg.route("**/raw?**late.png**", lambda r: held.append(r))
        pg.evaluate("""() => { const el = document.createElement('div'); el.className = 'msg-ai'; document.querySelector('#col').append(el); S.pinned = false;
          mdRender(el, 'Before.\\n\\n![Rents](late.png)\\n\\n' + Array.from({length: 40}, (_, i) => `Line ${i} after the picture.`).join('\\n\\n')); el.querySelector('img').scrollIntoView(); }""")
        b = pg.locator("#conv").bounding_box()
        pg.mouse.move(b["x"] + b["width"] / 2, b["y"] + 200)
        pg.mouse.wheel(0, 60)
        pg.wait_for_timeout(500)
        look = "() => [...document.querySelectorAll('#col .msg-ai:last-child p')].find(p => p.textContent.startsWith('Line 6 ')).getBoundingClientRect().top"
        was = pg.evaluate(look)
        assert held
        held[0].continue_()
        pg.wait_for_function("() => document.querySelector('#col img.mdimg').offsetHeight > 300")
        pg.wait_for_timeout(300)
        assert abs(pg.evaluate(look) - was) <= 1 and pg.errors == []


@pytest.mark.parametrize("card", [277, 400])                          # a permission question, and one that asks more
@pytest.mark.parametrize("later", [0, 200])
def test_the_working_line_that_comes_back_leaves_the_text_under_it(rig, later, card):
    """After an answered permission question the working line came back above the reply, while the room of the card was still there: 33 px down."""
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1280, 700)
        rig.new(pg)
        rig.say(pg, "Say hello")
        pg.evaluate("() => { workTick = () => {}; }")                 # the line comes and goes when this test says so
        pg.evaluate(LINES, 60)
        pg.evaluate(PAINTED)
        pg.evaluate("""card => { const c = document.querySelector('#col'), u = document.createElement('div'); u.className = 'msg-user'; u.innerHTML = '<div class="b">Go on</div>'; c.append(u);
          c.insertAdjacentHTML('beforeend', '<p class="ln" style="height:24px;margin:0">The reply so far</p><div id="goes"></div>'); document.querySelector('#goes').style.height = card + 'px'; }""", card)
        pg.wait_for_timeout(500)
        got = pg.evaluate("""later => new Promise(done => { const e = [...document.querySelectorAll('.ln')].pop(), at = [];
          at.push(e.getBoundingClientRect().top); setTimeout(() => { document.querySelector('#goes').remove(); if (later) setTimeout(() => setWorking('Thinking', 3), later); else setWorking('Thinking', 3); }, 100);
          setTimeout(() => setWorking(null), 700);
          painted(() => at.push(e.getBoundingClientRect().top), 1200, () => done({down: Math.max(...at) - at[0], up: at[0] - Math.min(...at), wk: !!document.querySelector('#working'), looks: at.length})); })""", later)
        assert not got["wk"] and got["looks"] > 5 and got["down"] <= 1 and got["up"] <= 1 and pg.errors == [], got


def test_a_short_reply_in_the_room_of_a_card_leaves_the_line_under_it(rig):
    """After a question the reply opened its box downwards, into the room the card had left, and the cost line under it went down 8 px in three steps."""
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1280, 700)
        rig.new(pg)
        rig.say(pg, "Say hello")
        pg.evaluate(LINES, 60)
        pg.evaluate(PAINTED)
        pg.evaluate("() => { const d = document.createElement('div'); d.id = 'goes'; d.style.height = '280px'; document.querySelector('#col').append(d); }")
        pg.wait_for_timeout(500)
        got = pg.evaluate("""() => new Promise(done => { document.querySelector('#goes').remove(); const at = [];
          setTimeout(() => { S.cur.q.push({type: 'user', text: 'Which months?', i: 90}, {type: 'text_delta', text: 'All twelve months, then.'}); drainQ(S.cur, true); }, 100);
          setTimeout(() => { S.cur.q.push({type: 'assistant', text: 'All twelve months, then.', i: 91}, {type: 'turn_end', turn: {}, i: 92}); drainQ(S.cur, true); window._foot = [...document.querySelectorAll('.turnfoot')].pop(); }, 130);
          painted(() => { if (window._foot) at.push(Math.round(window._foot.getBoundingClientRect().top)); }, 1500, () => done(at)); })""")
        assert len(got) > 5 and max(got) - got[0] <= 1 and pg.errors == [], got


@pytest.mark.parametrize("cards_first", [False, True])
def test_a_deck_with_a_result_card_has_no_second_card(rig, cards_first):
    """A chat opened again drew the deck's file card too and took it away a moment later: 143 px, two seconds after the chat was there."""
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1280, 700)
        rig.new(pg)
        rig.say(pg, "Say hello")
        got = pg.evaluate("""first => { const cur = S.cur, foot = [...document.querySelectorAll('.turnfoot')].pop(); cur.ready = false; cur.tpaths = ['Report.pptx', 'Report.xlsx']; foot._ct = cur.turn;
          const card = () => pvTurnCards(cur, foot, 0), deck = () => deckResult010({type: 'deck_preview', deck: 'Report.pptx', path: '/w/Report.pptx', rel: 'Report.pptx', slides: 1, images: [], checks: 'ok', failed: 0, details: []});
          if (first) { card(); document.querySelector('.pvcards').after(...document.querySelectorAll('.after010')); deck(); } else { deck(); card(); }
          return [...document.querySelectorAll('.pvcards .pvcard')].map(b => b.dataset.pv); }""", cards_first)
        assert got == ["Report.xlsx"] and pg.errors == []


def test_a_deck_that_opens_beside_the_chat_leaves_a_reader_at_the_end_there(rig):
    """The card of a finished deck is added and the deck opens on the right in the same step. The reader at the end was taken for somebody reading
    further up, because the new card stood under them: 374 px up, and "Jump to latest" over the reply."""
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1536, 864)
        rig.new(pg)
        rig.say(pg, "Say hello")
        pg.evaluate("() => togglePanel('progress', true)")
        pg.evaluate(LINES, 60)
        pg.wait_for_timeout(900)
        got = pg.evaluate("""() => new Promise(done => { const c = document.querySelector('#conv'), t0 = performance.now(); let up = 0, last = c.scrollTop;
          const d = document.createElement('div'); d.style.height = '240px'; document.querySelector('#col').append(d); openPreview(curRoot(), 'deck.pptx', true);
          const go = () => { up = Math.max(up, last - c.scrollTop); last = c.scrollTop; performance.now() - t0 < 1800 ? requestAnimationFrame(go) : done({up, gap: c.scrollHeight - c.scrollTop - c.clientHeight, pinned: S.pinned}); }; go(); })""")
        assert got["up"] <= 1 and got["gap"] < 8 and got["pinned"], got


def test_the_end_of_a_turn_goes_one_way_for_a_reader_who_follows(rig):
    """The checks of a workbook come in after the end of the turn. They opened a group of steps of their own, which their one line then emptied:
    the chat went up 37 px and back down, at the end of every turn that made a file."""
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1360, 860)
        d = rig.folder("Follow")
        rig.new(pg, d)
        for i in range(3):
            rig.say(pg, f"show python code {i}")
        back = []
        for i in range(2):
            pg.evaluate("n => { if (n) { $('#input').value = n; sendNow(); } }", rig.tools([rig.sh(f"python3 -c \"from openpyxl import Workbook as W; w=W(); w.active['A1']={i}; w.save('made{i}.xlsx')\"; sleep 1")]))
            pg.wait_for_selector("#working")
            pg.wait_for_timeout(400)
            pg.evaluate("""() => { window._r = []; const el = [...document.querySelectorAll('#col .msg-user')].pop(); let last = el.getBoundingClientRect().top;
              const go = () => { const y = el.getBoundingClientRect().top; if (y > last + 1) _r.push([Math.round(y - last), [...document.querySelector('#col').children].slice(-4).map(n => n.id || n.className)]); last = y; window._go = requestAnimationFrame(go); }; go(); }""")
            pg.wait_for_function("n => document.querySelectorAll('.pvcards').length > n", arg=i)
            pg.wait_for_function("() => S.cur.view.state === 'idle'")
            pg.wait_for_function("n => document.querySelectorAll('.after010 .chkline').length > n", arg=i)
            pg.wait_for_timeout(1500)
            assert pg.locator("#working").count() == 0 and pg.evaluate("() => S.pinned")
            back += pg.evaluate("() => { cancelAnimationFrame(window._go); return _r; }")
        assert back == [] and pg.errors == []


def _figures(rig, pg):
    rig.new(pg)
    cid = rig.say(pg, "markdown demo")
    n = pg.locator(".turnfoot").count()
    rig.send(pg, rig.tools([rig.sh("sleep 3")], "What if the revenue is higher?"))
    pg.wait_for_selector("#working")
    pg.wait_for_timeout(600)
    moved = [{"id": f"Sales!B{i}", "name": f"Figure {i}", "case": "Base", "old": "1.0", "new": "2.0", "files": ["Memo.docx"]} for i in range(4, 12)]
    write_book(rig.mh, cid, figures=[figure("Sales!B4", "Revenue", 4.2, "$M", format="0.0")], change={"inputs": [{"id": "Sales!B4", "name": "Revenue", "old": "$4.0M", "new": "$4.2M"}], "moved": moved, "words": []})
    pg.wait_for_function("n => document.querySelectorAll('.turnfoot').length > n", arg=n, timeout=60000)
    pg.wait_for_function(IDLE)
    pg.wait_for_selector(".wasnow")
    pg.wait_for_selector(".msg-ai .fg-n")


def test_the_wheel_goes_through_what_changed_and_closes_a_figure_card(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1000, 520)
        _figures(rig, pg)
        pg.evaluate("() => { S.pinned = false; document.querySelector('.wasnow').scrollIntoView({block: 'center'}); }")
        pg.wait_for_timeout(400)
        b = pg.locator(".wasnow").bounding_box()
        pg.mouse.move(b["x"] + b["width"] / 2, b["y"] + 60)
        for by in (-60, -40, 30):
            assert _wheel(pg, by) == by
        pg.evaluate("() => { S.pinned = false; document.querySelector('.msg-ai .fg-n').scrollIntoView({block: 'center'}); }")
        pg.wait_for_timeout(400)
        pg.click(".msg-ai .fg-n >> nth=0")
        d = pg.locator(".fg-pop").bounding_box()
        was = pg.evaluate(CONV)
        pg.mouse.move(d["x"] + 40, d["y"] + 40)                               # over the card: the page under it stays
        pg.mouse.wheel(0, 200)
        pg.wait_for_timeout(300)
        assert pg.evaluate(CONV) == was and pg.locator(".fg-pop").count() == 1
        by = -30 if was > 30 else 30
        pg.mouse.move(d["x"] - 60 if d["x"] > 400 else d["x"] + d["width"] + 40, d["y"] + 40)      # beside it: the page moves, the card goes with its figure
        assert _wheel(pg, by) == by and abs(pg.locator(".fg-pop").bounding_box()["y"] - (d["y"] - by)) <= 1
        pg.mouse.wheel(0, 5000 if by > 0 else -5000)                          # and closes when the figure is out of sight, here behind the reply's end
        pg.wait_for_timeout(300)
        gone = pg.evaluate("() => { const b = document.querySelector('.msg-ai .fg-n').getBoundingClientRect(), c = document.querySelector('#conv').getBoundingClientRect(); return b.bottom < c.top || b.top > c.bottom; }")
        assert pg.locator(".fg-pop").count() == (0 if gone else 1) and pg.errors == []


def test_back_from_the_cell_to_the_same_line(rig):
    from pathlib import Path

    from openpyxl import Workbook
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1360, 600)
        _figures(rig, pg)
        w = Workbook()
        w.active.title = "Sales"
        w.active["B4"] = 4.2
        w.save(Path(pg.evaluate("() => curRoot()")) / "Model.xlsx")
        pg.mouse.move(700, 300)
        pg.mouse.wheel(0, -100000)
        pg.wait_for_timeout(200)
        pg.mouse.wheel(0, 70)
        pg.wait_for_timeout(300)
        line = ".msg-ai .fg-n"
        was = pg.evaluate(TOP, line)
        pg.click(line)
        pg.click(".fg-pop button >> nth=0")
        pg.wait_for_selector(".pv-sheet td.pv-at")
        pg.wait_for_timeout(1000)
        pg.evaluate("() => closePreview()")
        pg.wait_for_timeout(1200)
        assert abs(pg.evaluate(TOP, line) - was) <= 1 and pg.errors == []


def test_the_account_card_of_the_usage_page_pushes_nothing(rig):
    """Settings, Usage: the card with the credit came when meshpool.ai had answered, above what somebody was reading, and pushed it down 186 px.
    Its place is there from the start, and what it needs beyond that goes up, out of the view, for a reader further down."""
    day = {"day": "2026-12-22", "in": 5000, "out": 900, "calls": 4, "cost": 0.2, "unpriced_calls": 0}
    days = [dict(day, day=f"2026-12-{d}") for d in range(22, 15, -1)]
    said = {"key": {"available": True, "spent": 3.5, "budget": 20.0}, "days": days, "billing_url": "https://example.com"}
    look = """at => new Promise(done => { const e = document.querySelector('#mbody'); e.scrollTop = at; const top = e.scrollTop,
      line = [...e.querySelectorAll('h3, .pnote')].find(x => x.getBoundingClientRect().top > e.getBoundingClientRect().top + 60 && x.previousElementSibling && !x.closest('.card')), was = line.getBoundingClientRect().top;
      let far = 0; const t = performance.now(), go = () => { far = Math.max(far, Math.abs(line.getBoundingClientRect().top - was));
        performance.now() - t > 2600 ? done({top, far: Math.round(far), there: line.isConnected, card: !!document.querySelector('#spDays')}) : requestAnimationFrame(go); }; go(); })"""
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 1000, 460)
        rig.new(pg)
        pg.route("**/api/spend", lambda r: (pg.wait_for_timeout(1500), r.fulfill(json=said)))
        for at in (120, 0):                                # further down; then at the top, on a computer that has seen the card once
            pg.evaluate("() => { openSettings('usage'); }")
            pg.wait_for_selector("#mbody h3:has-text('By model')")
            assert not pg.query_selector("#spDays")
            got = pg.evaluate(look, at)
            assert got["there"] and got["card"] and got["far"] <= 1, got
            assert got["top"] == at, got
            pg.evaluate("() => closeSettings()")
        assert pg.errors == []
