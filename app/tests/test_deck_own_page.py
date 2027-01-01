"""Reader remarks when the page and the advice disagree."""
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import Deck  # noqa: E402


def _remarks(deck):
    return [(n, w) for n, w in deck._reader_advice() if "change the advice" in w]


@pytest.mark.parametrize("part, claim", [
    ("text", "Only GBP 27 fits under the 30-hour cap."),
    ("title", "Across all 5,300 members, only GBP 27 fits open court time"),
])
@pytest.mark.parametrize("advised", ["GBP 16", "GBP 27"])
def test_only_one_price_fits(part, claim, advised):
    d = Deck()
    d.options(advised, "GBP 27" if advised == "GBP 16" else "GBP 16")
    p = d.page(claim if part == "title" else "Time available")
    if part == "text":
        p.text(p.body, claim)
    remarks = _remarks(d)
    if advised == "GBP 27":
        assert remarks == []
    else:
        assert len(remarks) == 1
        n, said = remarks[0]
        assert n == p.n and "GBP 27" in said and "GBP 16" in said
        assert "same page" in said and "why the advice stands" in said


@pytest.mark.parametrize("part", ["bullets", "callout", "numbers", "steps", "timeline"])
def test_the_words_of_each_part_are_read(part):
    d = Deck()
    d.options("Buy", "Lease")
    p = d.page("The cap")
    claim = "Lease alone works."
    arg = ("8", claim) if part in ("numbers", "steps", "timeline") else claim
    getattr(p, part)(p.body, arg)
    assert [n for n, _ in _remarks(d)] == [p.n]


@pytest.mark.parametrize("claim", [
    "Only Lease passes the check.",
    "Lease is the only one that holds under load.",
    "Lease is the only option that stays within the limit.",
    "Lease is the only price that keeps to the cap.",
    "Lease alone meets the rule.",
    "Only Lease is within the budget.",
    "Only Lease is possible.",
    "Only Lease is allowed.",
    "Only Lease is affordable.",
])
def test_present_exclusive_claims_are_remarked(claim):
    d = Deck()
    d.options("Buy", "Lease")
    p = d.page(claim)
    assert [n for n, _ in _remarks(d)] == [p.n]


@pytest.mark.parametrize("options, claim", [
    (("Price GBP 16", "Price GBP 27"), "Only GBP 27 fits."),
    (("Price GBP 16", "Price GBP 27"), "Only **£27** fits."),
    (("Buy now", "Lease long term"), "Lease long alone works."),
    (("Lease early", "Lease late"), "Only Lease late works."),
    (("Lease", "Lease long term"), "Only Lease long term works."),
    (("Plan Amber", "Plan Ochre long term", "Plan Ochre short term"), "Only Plan Ochre long works."),
])
def test_whole_names_amounts_and_unique_leading_words(options, claim):
    d = Deck()
    d.options(*options)
    p = d.page("The cap")
    p.text(p.body, claim)
    (n, said), = _remarks(d)
    assert n == p.n and all(name in said for name in options[:2])


@pytest.mark.parametrize("claim", [
    "Only Lease and Buy fit.",
    "Only Lease or Buy works.",
    "Only Lease fits?",
    "Is it true that only Lease fits?",
    "Not only Lease fits.",
    "Lease is not the only one that fits.",
    "Only Lease fits no rooms.",
    "Only Lease fitted last year.",
    "Last year, only Lease fit.",
    "Only Lease fit in March.",
    "If only Lease fits, review the cap.",
    "Only Lease fits if the cap changes.",
    "Only Lease fits, provided the cap changes.",
    "The claim that only Lease fits is false.",
    "Only Lease fits into the slot, or so we thought.",
    "Only Leasehold fits.",
    "Only Lease-purchase fits.",
])
def test_ambiguous_or_out_of_scope_claims_stay_silent(claim):
    d = Deck()
    d.options("Buy", "Lease")
    d.page(claim)
    assert _remarks(d) == []


@pytest.mark.parametrize("claim, reason", [
    ("Only GBP 27 fits in March.", "But GBP 16 works over the year."),
    ("Only GBP 27 fits Bay Seven.", "GBP 16 still works for the whole site."),
    ("Only GBP 27 fits in March.", "Yet GBP 16 works over the year."),
    ("In March, only GBP 27 fits.", "Yet GBP 16 works over the year."),
    ("Only GBP 27 fits in March.", "We advise £16 because April balances March."),
    ("Across all 5,300 members, only GBP 27 fits in March.", "We advise £16 because April balances March."),
    ("Only GBP 27 fits in March.", "We can use GBP 16 although March is tight."),
    ("Only GBP 27 fits in March.", "Even so, GBP 16 works over the year."),
])
def test_a_part_has_an_explanation_on_the_same_page(claim, reason):
    d = Deck()
    d.options("GBP 16", "GBP 27")
    p = d.page("Time available")
    p.text(p.body, f"{claim} {reason}")
    assert _remarks(d) == []


def test_an_explanation_on_another_page_does_not_settle_the_claim():
    d = Deck()
    d.options("GBP 16", "GBP 27")
    p = d.page("Only GBP 27 fits in March.")
    q = d.page("The rest of the year")
    q.text(q.body, "But GBP 16 works over the year.")
    assert [n for n, _ in _remarks(d)] == [p.n]


@pytest.mark.parametrize("claim", [
    "Only GBP 27 fits.",
    "Only GBP 27 fits under the 30-hour cap.",
    "Across all 5,300 members, only GBP 27 fits open court time.",
])
def test_repeating_the_advice_does_not_settle_an_unqualified_claim(claim):
    d = Deck()
    d.options("GBP 16", "GBP 27")
    p = d.page(claim)
    p.text(p.body, "But GBP 16 is still our choice.")
    assert [n for n, _ in _remarks(d)] == [p.n]


@pytest.mark.parametrize("options, claim", [
    (("GBP 16", "GBP 27"), "Only GBP 270 fits."),
    (("GBP 16", "GBP 27"), "Only GBP 27.5 fits."),
    (("GBP 16", "Price GBP 27"), "Only EUR 27 fits."),
    (("GBP 16",), "Only GBP 27 fits."),
    ((), "Only GBP 27 fits."),
    (("方案甲", "方案乙"), "Only 方案乙 fits."),
    (("方案甲", "Lease"), "Only Lease fits."),
    (("Buy", "Lease early", "Lease late"), "Only Lease fits."),
    (("Bay one", "Bay two"), "Only Bay fits."),
    (("Draft GBP 27", "Final GBP 27"), "Only £27 fits."),
    (("GBP 16", "Price GBP 27-35"), "Only GBP 27 fits."),
    (("GBP 16", "Price GBP 27–35"), "Only GBP 27 fits."),
    (("", "Lease"), "Only Lease fits."),
    (("Buy", "Lease"), "Only the ** ** fits."),
])
def test_unclear_option_names_stay_silent(options, claim):
    d = Deck()
    d.options(*options)
    d.page(claim)
    assert _remarks(d) == []


@pytest.mark.parametrize("where", ["cover", "hidden"])
def test_the_cover_and_hidden_pages_stay_silent(where):
    d = Deck()
    d.options("Buy", "Lease")
    if where == "cover":
        d.cover("Only Lease fits.")
    else:
        d.page("Only Lease fits.").slide._element.set("show", "0")
    d.page("Both options were considered")
    assert _remarks(d) == []


def test_the_first_page_is_remarked_when_saved(tmp_path, capsys):
    d = Deck()
    options = ("GBP 16", "GBP 27")
    d.options(*options)
    p = d.page("Only GBP 27 fits in March", source="Court schedule, March")
    p.compare(p.body, options, [("Open courts in March", "0", "3")])
    q = d.page("Only GBP 27 works", source="Court schedule, April")
    q.compare(q.body, options, [("Open courts in April", "0", "4")])
    path = tmp_path / "choices.pptx"
    faults = d.save(path)
    said = capsys.readouterr().out
    assert path.is_file() and faults == []
    assert [n for n, _ in _remarks(d)] == [p.n]
    assert said.count("change the advice") == 1 and "What a reader will notice" in said
