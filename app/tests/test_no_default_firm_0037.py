"""0.0.37: a deck never carries a firm the user did not name. A sell-side deck on Edita came out with CI Capital's logo
and "December 2026 | CI Capital" on its cover: the agent had written "with the CI Capital logo" into the make_deck
request from its memory of earlier test chats (and from the deck guide's own example), and no message of the chat named
any firm. The engine now keeps a client logo only when the user's own words (or Settings > Company) name the company."""
from engines.forge import chrome as CH
from engines.forge import units as UN


def test_agent_firm_not_in_user_words_is_dropped():
    UN.set_user_words("based on this can you make a sell side ppt presentation about edita as mckinsey style slides")
    try:
        look = CH.chrome_look("Sell-side initiation on Edita, 15 slides, with the CI Capital logo on the cover.")
        assert "client" not in look
    finally:
        UN.set_user_words("")


def test_firm_the_user_named_is_kept():
    UN.set_user_words("Make a 6-slide deck introducing Acme Partners with the Acme Partners logo on the title slide")
    try:
        look = CH.chrome_look("A 6-slide introduction deck, with the Acme Partners logo on the cover.")
        assert look.get("client") == "Acme Partners"
    finally:
        UN.set_user_words("")


def test_acronym_and_distinct_word_count_as_named():
    assert CH.user_named("Commercial International Bank", "put the CIB logo on it")
    assert CH.user_named("Edita Food Industries", "a deck on edita with their logo")
    assert not CH.user_named("CI Capital", "make a DCF for edita")


def test_no_user_words_means_the_request_is_the_users_own():
    UN.set_user_words("")
    assert CH.chrome_look("Deck with the Acme Partners logo on the cover").get("client") == "Acme Partners"


def test_deck_guide_names_no_real_firm():
    from meshpool_harness import dcf_agent
    import inspect
    src = inspect.getsource(dcf_agent)
    assert "CI Capital" not in src
    assert "never take one from memory" in src
