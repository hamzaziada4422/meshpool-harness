"""Stop now, in the page of the real app: a step inside the app waits for a drive that does not answer. Nothing is offered in the
first seconds; after 10 s a line in the chat says that the step takes a while and offers it, and the chat is ready soon
after the press. In English and in Arabic."""
from __future__ import annotations

import json
import time

import pytest
from openpyxl import Workbook

from f1_support import App, new_page, shot, sync_api
from test_arabic_main_path_0052 import _left, _port
from test_stop_now import UI
from test_ws09_turns import wait_for

# in the app itself, a drive that hangs: a step that names report.pdf comes back when the file "answers" exists
HANGS = """import os, time
try:
    from meshpool_harness.core import tools as T
except ImportError:
    T = None                      # a program the chat runs, not the app
def slow(real):
    def step(self, command=None, *a, **k):
        while "report.pdf" in str(command or k) and not os.path.exists(os.path.join(str(self.root), "answers")):
            time.sleep(0.1)
        return real(self, command, *a, **k)
    return step
for n in ("shell", "bash", "exec_command", "read_file") if T else ():
    setattr(T.Workspace, n, slow(getattr(T.Workspace, n)))
"""
HARD = '#waitNote [data-hard="1"]'


@pytest.fixture(scope="module", params=["en", "ar"])
def running(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("stop")
    (tmp / "first").mkdir()
    (tmp / "first" / "sitecustomize.py").write_text(HANGS)
    app = App(tmp, _port(), _port(), extra_env={"MH_TEST_UI_LANG": request.param, "MH_AGENT_PERMISSIONS": "skip"},
              pythonpath_first=tmp / "first")
    proj = tmp / ("مجلد العمل" if request.param == "ar" else "work folder")          # a space, and Arabic letters
    proj.mkdir()
    (proj / "report.pdf").write_bytes(b"%PDF-1.4 /Type /Page ")
    app.api("/api/projects", {"action": "add", "path": str(proj)})
    yield app, proj, request.param
    app.stop()


def test_a_step_that_never_answers_is_ended_from_the_chat(running):
    app, proj, lang = running
    said = json.loads((UI / "strings" / f"{lang}.json").read_text(encoding="utf-8"))
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1440, 900)
        asked = []
        pg.on("request", lambda r: asked.append(r.post_data_json) if r.url.endswith("/stop") else None)
        pg.evaluate("d => { $('#onb') && ($('#onb').hidden = true); S.draft.project = d; }", str(proj))
        pg.fill("#input", "read the pdf")
        pg.click("#sendBtn")
        pg.wait_for_function("() => S.cur && S.cur.view", timeout=30000)
        chat = "/api/agent/" + pg.evaluate("() => S.cur.id")
        wait_for(lambda: [e for e in app.api(chat + "?since=0")["events"] if e["type"] == "tool_start"], 50, "the step")
        assert pg.evaluate("() => S.cur.view.state") == "working"
        pg.evaluate("() => { stopNow(); }")
        t0 = time.time()
        pg.wait_for_function("said => document.querySelector('#working .wt')?.textContent === said", arg=said["stop.stopping"], timeout=1500)
        assert said["composer.esc_stops"] not in pg.inner_text("#app"), "Esc stops, and it was pressed already"
        pg.wait_for_timeout(6000)
        assert pg.inner_text("#working .wt") == said["stop.stopping"]
        assert not pg.query_selector(HARD), "offered at once"
        assert pg.evaluate("() => S.cur.view.state") == "working"
        pg.wait_for_selector(HARD, timeout=12000)
        assert 8.5 < time.time() - t0 < 16
        assert pg.inner_text("#waitNote .wn") == said["stop.slow"] and pg.inner_text(HARD) == said["stop.now"]
        shot(pg, f"stop-now-{lang}-1-offer")
        pg.click(HARD)
        t0 = time.time()
        pg.wait_for_function("() => S.cur.view.state === 'idle'", timeout=8000)
        assert time.time() - t0 < 6 and asked == [{}, {"now": True}]
        pg.wait_for_function("() => !document.querySelector('#waitNote')", timeout=5000)
        shot(pg, f"stop-now-{lang}-2-ready")
        (proj / "answers").write_text("")                        # the drive is back, in the middle of the next message
        pg.fill("#input", "markdown demo")
        pg.click("#sendBtn")
        pg.wait_for_function("() => S.cur.view.state === 'idle' && document.querySelector('#col table')", timeout=40000)
        # what a stopped build has to show
        pg.evaluate("""() => { applyEv({type: 'stopped_part', job: 'j1', n: 7, of: 12, what: 'Pitch.pptx'});
            applyEv({type: 'stopped_part', job: 'j2', what: 'Plan.xlsx'});
            applyEv({type: 'stopped_part', unchanged: 'plan 2027.pptx'}); }""")
        pg.wait_for_timeout(500)
        notes = pg.evaluate("() => $$('#col .note').filter(n => n.offsetParent).slice(-3).map(n => n.textContent.trim())")
        assert "7" in notes[0] and "12" in notes[0] and said["stop.keep"] in notes[0] and said["stop.keep"] in notes[1]
        assert "plan 2027.pptx" in notes[2] and said["stop.keep"] not in notes[2]
        if lang == "ar":
            assert not _left([n.replace("Plan.xlsx", "").replace("plan 2027.pptx", "") for n in notes]), notes
        pg.evaluate("() => { const c = document.querySelector('#conv'); if (c) c.scrollTop = c.scrollHeight; }")
        shot(pg, f"stop-now-{lang}-3-draft")
        pg.click('[data-keep="j1"]')
        pg.wait_for_function("() => !document.querySelector('[data-keep=\"j1\"]').disabled", timeout=5000)
        assert asked[-1] == {"keep": "j1"}                       # refused here: this chat has no such build
        shot(pg, f"stop-now-{lang}-4-refused")
        pg.evaluate("() => { applyEv({type: 'stopped_part', job: 'j1', kept: true}); }")
        assert pg.evaluate("() => $$('[data-keep]').map(x => x.hidden)") == [True, False]
        # kept: the line says where it is now, with the file as a card, and says the same when the chat is drawn again
        name = "Plan (draft).xlsx"
        Workbook().save(proj / name)
        for again in (False, True):
            if again:
                pg.evaluate("() => applyEv({type: 'stopped_part', job: 'j3', what: 'Plan.xlsx'})")
            pg.evaluate("([j, n]) => { applyEv({type: 'stopped_part', job: j, kept: true, files: [{path: n, name: n}]}); }", ["j3" if again else "j2", name])
            lines = [x.replace("\u2066", "").replace("\u2069", "") for x in pg.evaluate("() => $$('#col .note').filter(n => n.offsetParent).map(n => n.textContent.trim())")]
            assert lines.count(said["stop.kept"].replace("{name}", name)) == 1 + again, lines
        assert pg.evaluate("() => $$('[data-keep]').filter(x => x.offsetParent).length") == 0
        assert pg.locator(f'#col .pvcards .pvcard[data-pv="{name}"]').count() == 2      # one for each of the two
        assert not pg.errors
        b.close()
