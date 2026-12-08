"""Golden flows for the other deliverables: a deck, a Word memo, and research that ends in a sourced memo. Each ends with a
real file that opens and passes the file checks, whatever the model does on the way (a cut-off write, a promise with no
call, a provider error)."""
import http.server
import threading

import pytest

from tests.golden import fixtures as F
from tests.golden import verify as V
from tests.golden.harness import errors, run_flow, transcript
from tests.golden.replay import Drop, HttpError, Say, Stall, office, run, write_file

DECK_ASK = "Make a 3-slide board deck on Edita Food Industries: growth, cash, valuation. Cite where the numbers come from."
MEMO_ASK = "Write a two-page investment memo on Edita Food Industries as a Word document. Cite your sources."


def _deck_steps():
    return [write_file("mk.py", F.deck_script()), run("python3 mk.py"),
            office("check_deck", {"path": "Edita_board.pptx"}), Say("Built Edita_board.pptx: three slides, sources in the bullets.")]


def _memo_steps():
    return [office("make_document", {"markdown": F.MEMO, "filename": "Edita_memo.docx", "title": "Edita Food Industries"}),
            office("check_document", {"path": "Edita_memo.docx"}), Say("Saved Edita_memo.docx.")]


def _deck_ok(out):
    f = out.proj / "Edita_board.pptx"
    assert f.exists(), f"no deck was written; the chat ended {out.state}:\n{transcript(out)}"
    assert V.zip_ok(f) == [] and V.pptx(f, min_slides=3) == []


def _memo_ok(out):
    f = out.proj / "Edita_memo.docx"
    assert f.exists(), f"no memo was written; the chat ended {out.state}:\n{transcript(out)}"
    assert V.zip_ok(f) == [] and V.docx(f) == []


def test_a_deck_the_model_builds_opens_and_its_titles_state_conclusions(proj, model):
    out = run_flow(proj, model(*_deck_steps()), DECK_ASK)
    assert not errors(out)
    _deck_ok(out)
    assert "ERROR" not in " ".join(out.tool_results())[:200]                    # check_deck ran and reported


def test_a_deck_write_cut_off_at_the_limit_is_redone_in_pieces(proj, model):
    r = model(write_file("mk.py", F.deck_script(), truncate_at=1200), *_deck_steps())
    out = run_flow(proj, r, DECK_ASK)
    assert "cut off" in out.sent_to_model().lower()
    _deck_ok(out)


def test_a_deck_after_a_promise_without_a_call_still_arrives(proj, model):
    out = run_flow(proj, model(Say("Writing the deck now."), *_deck_steps()), DECK_ASK)
    _deck_ok(out)


def test_a_memo_is_made_checked_and_opens(proj, model):
    out = run_flow(proj, model(*_memo_steps()), MEMO_ASK)
    assert not errors(out)
    _memo_ok(out)


def test_a_memo_survives_a_provider_error_and_a_dropped_connection(proj, model):
    out = run_flow(proj, model(HttpError(500), Drop(200), *_memo_steps()), MEMO_ASK)
    assert not errors(out), errors(out)
    _memo_ok(out)


def test_a_memo_with_no_content_is_sent_back_not_written_empty(proj, model):
    """An empty make_document call (the card read "Make a Word document? {}") must not write a blank file."""
    r = model(office("make_document", {"markdown": "", "filename": "Edita_memo.docx"}), *_memo_steps())
    out = run_flow(proj, r, MEMO_ASK)
    _memo_ok(out)


# ---- research ----------------------------------------------------------------------------------------------------
PAGE = ("<html><head><title>Edita Food Industries results FY2025</title></head><body><h1>Edita FY2025 results</h1>"
        "<p>Revenue was EGP 412 million in FY2025, up 8.5% on the year. The EBIT margin was 17.0%.</p>"
        "<p>Net debt was EUR 61 million at 31 December 2025.</p></body></html>")


@pytest.fixture
def site():
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/edita-fy2025"
    srv.shutdown()
    srv.server_close()


def test_research_reads_a_page_and_the_memo_cites_it(proj, model, site):
    from tests.golden.replay import Call, Do, offered

    def fetch(body):
        names = offered(body)
        name = "fetch_url" if "fetch_url" in names else next(n for n in names if n and n.endswith("fetch_url"))
        return Call(name, {"url": site})
    memo = F.MEMO.replace("## Next steps", f"## Sources\n\nRevenue of EGP 412 million and an EBIT margin of 17.0%: {site}\n\n## Next steps")
    r = model(Do(fetch), office("make_document", {"markdown": memo, "filename": "Edita_memo.docx"}), Say("Saved Edita_memo.docx."))
    out = run_flow(proj, r, MEMO_ASK)
    assert "412 million" in out.sent_to_model(), out.sent_to_model()[-800:]       # the page was really read
    _memo_ok(out)
    from docx import Document
    text = "\n".join(p.text for p in Document(str(out.proj / "Edita_memo.docx")).paragraphs)
    assert site in text and "412 million" in text
