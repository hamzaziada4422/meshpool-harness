"""A forked chat shows what the first one showed: the files of each reply with their downloads, and a message added during
a reply in the user's own words. It was rebuilt from the model's messages alone, which know of neither."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_bundle_chat import _chat, _zip, down, save  # noqa: E402,F401
from test_download_all_0054 import DECK, _add_while_it_works, _close, base  # noqa: E402,F401
from test_ws09_turns import A  # noqa: E402,F401

LIST = {"list.csv": "a,b", "list.md": "- a"}


def _two(A, **kw):  # noqa: F811
    """Two replies with files. The stand-in agent keeps no messages: they are what a real one would hold."""
    s = _chat(A, [("make a deck and a memo", DECK, "Done."), ("now a list", LIST, "Listed.")], **kw)
    s.agent.messages[1:] = [{"role": r, "content": t} for r, t in (("user", "make a deck and a memo"), ("assistant", "Done."), ("user", "now a list"), ("assistant", "Listed."))]
    for mi, e in zip((1, 3), (e for e in s.events if e["type"] == "user")):
        e["mi"] = mi
    return s


def _at(s, text):
    return next(i for i, e in enumerate(s.events) if e["type"] == "user" and e["text"].strip() == text)


@pytest.mark.parametrize("closed", [False, True])
@pytest.mark.parametrize("ask, want", [("make a deck and a memo", [DECK]), ("now a list", [DECK, LIST])])
def test_every_reply_of_a_fork_gives_its_files(A, save, closed, ask, want):  # noqa: F811
    s = _two(A)
    new = A.get(s.fork(_at(s, ask)))
    if closed:
        _close(A, new)
        new = A.get(new.id)
    said = [e for e in new.view(0)["events"] if e["type"] == "files"]
    assert len(said) == len(want)
    for e, files in zip(said, want):
        st, r = save(chat=new.id, at=e["i"], t=e["t"])
        assert st == 200 and _zip(r["path"]) == files, r
    st, r = save(chat=new.id)
    assert st == 200 and _zip(r["path"]) == {k: v for f in want for k, v in f.items()}


def test_a_fork_has_nothing_to_undo_from_the_first_chat(A):  # noqa: F811
    s = _two(A)
    new = A.get(s.fork(_at(s, "now a list")))
    assert all(not t.get("n") for e in new.events if e["type"] == "checkpoint" for t in e["turns"]), "a number of the first chat's undo record"
    assert not any(e["type"] == "task_receipt" or e.get("wid") for e in new.events)
    with pytest.raises(ValueError):
        new.revert(1)
    assert (Path(s.workdir) / "list.csv").is_file()


def test_a_message_added_during_a_reply_keeps_the_user_s_words(A):  # noqa: F811
    s = _chat(A, [("make a deck and a memo", DECK, "Done.")])
    _add_while_it_works(s, "and a one page summary", {"summary.md": "short"})
    s.agent.messages[1:] = [{"role": "user", "content": "make a deck and a memo"}, {"role": "assistant", "content": "Done."},
                            {"role": "user", "content": "[Added by the user while you were working] and a one page summary"}, {"role": "assistant", "content": "Added."}]
    new = A.get(s.fork(_at(s, "make a deck and a memo")))
    assert [e["text"].strip() for e in new.events if e["type"] == "user"] == ["make a deck and a memo", "and a one page summary"]
    assert [m["content"] for m in new.agent.messages[1:]] == [m["content"] for m in s.agent.messages[1:]]


def test_a_fork_of_an_open_code_chat_stays_the_same_kind_of_chat(A):  # noqa: F811
    from meshpool_harness.hrouter.route import Route  # noqa: F401
    from meshpool_harness import hrouter as HRR
    s = _two(A)
    A.write_meta(s.id, code_mode=True)
    s.agent.set_route(HRR.route("fix the tests of this repo", kind="code", workdir=s.workdir), "fix the tests of this repo")
    new = A.get(s.fork(_at(s, "now a list")))
    assert A.read_meta(new.id).get("code_mode") is True
    assert new.agent.route is not None and new.agent.route.to_dict() == s.agent.route.to_dict()
    assert {t["function"]["name"] for t in new.agent._tools()} == {t["function"]["name"] for t in s.agent._tools()} if hasattr(s.agent, "_tools") else True


def test_a_reply_that_is_still_being_written_is_not_forked(A):  # noqa: F811
    s = _two(A)
    s.state = "working"
    try:
        with pytest.raises(ValueError, match="Wait for the reply"):
            s.fork(_at(s, "now a list"))
        assert s.fork(_at(s, "make a deck and a memo"))
    finally:
        s.state = "idle"


def test_the_page_of_a_fork_offers_the_same_downloads(A, base, down):  # noqa: F811
    from playwright.sync_api import sync_playwright
    from test_wf_ui018 import _launch
    s = _two(A)
    new = s.fork(_at(s, "now a list"))
    with sync_playwright() as pw:
        br = _launch(pw)
        try:
            pg = br.new_page()
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(f"{base}/#/c/{new}")
            pg.locator("#input").wait_for()
            pg.evaluate("id => openThread(id)", new)
            pg.locator("#col [data-dlall]").nth(1).wait_for()
            assert pg.locator("#col [data-diff]").count() == 0, "a list of changes this chat has no record of"
            for n, want in enumerate((DECK, LIST)):
                pg.locator("#col [data-dlall]").nth(n).click()
                pg.locator("#toasts :text('Saved')").first.wait_for()
                files = sorted(down.glob("*.zip"), key=lambda p: p.stat().st_mtime_ns)
                assert len(files) == n + 1 and _zip(files[-1]) == want
                pg.evaluate("document.querySelectorAll('#toasts .toast').forEach(t => t.remove())")
            assert not errors
        finally:
            br.close()
