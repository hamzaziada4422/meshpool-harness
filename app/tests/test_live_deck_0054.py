"""What the first deck made with the live model on 25 December 2026 still had wrong, on another table: circles that rate the user's rows
against no column, "signed leases" where the file says agreed, a landlord's date taken for an opening, and two slides lost of six."""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engines.forge import build as B  # noqa: E402
from engines.forge import truth as T  # noqa: E402
from engines.forge import workings as W  # noqa: E402
from meshpool_harness.core import client as C  # noqa: E402
from test_truth_0054 import ASK, DEPOTS, SRC, facts  # noqa: E402


def grid(criteria, rows, **more):
    return [{"archetype": "cover", "title": "Depots"},
            {"archetype": "grid", "title": "Next wave | DP-03 and DP-04 are in talks", "parts": [
                {"type": "harvey", "heading": "Candidates scored on what decides the order", "subtitle": "Score 0-4 per criterion", "criteria": criteria,
                 "rows": [{"label": a, "scores": s} for a, s in rows], **more}]}]


def part(slides):
    return slides[1]["parts"][0]


# ---- circles against the table
def test_circles_that_differ_where_the_table_is_the_same_become_the_table():
    s = grid(["Vans", "Rent per sqm (lower is better)", "Status"], [("Corwen", [3, 3, 4]), ("Datchet", [4, 4, 2]), ("Garth", [1, 1, 0])])       # both are "In talks"
    got = T.gate(s, SRC)
    p = part(s)
    assert p["type"] == "table" and p["columns"][1:] == ["Vans", "Rent EUR per sqm", "Status"], p
    assert p["rows"] == [["Corwen", "250", "80", "In talks"], ["Datchet", "400", "60", "In talks"], ["Garth", "120", "150", "On hold"]]
    assert "scored" not in p["heading"] and "subtitle" not in p and "criteria" not in p
    assert any("Status" in e["issue"] for e in got["edits"])


@pytest.mark.parametrize("criteria, rows", [
    (["Vans", "Rent per sqm"], [("Corwen", [4, 3]), ("Datchet", [2, 4])]),                      # 250 vans above 400
    (["Vans", "Rent per sqm"], [("Corwen", [3, 4]), ("Datchet", [4, 2])]),                      # the dearer one rated better
    (["Vans", "Local support"], [("Corwen", [3, 2]), ("Datchet", [4, 4])]),                     # nobody gave a figure for support
    (["Local support", "Ease of access"], [("Corwen", [3, 2]), ("Datchet", [4, 4])]),
])
def test_circles_nothing_bears_out_become_the_table(criteria, rows):
    s = grid(criteria, rows)
    T.gate(s, SRC)
    p = part(s)
    assert p["type"] == "table" and len(p["columns"]) >= 3 and "support" not in json.dumps(p).lower() and "access" not in json.dumps(p).lower(), p
    assert p["rows"][0][0] == "Corwen" and all(len(r) == len(p["columns"]) for r in p["rows"])


@pytest.mark.parametrize("criteria, rows", [
    (["Vans", "Rent per sqm (lower is better)", "Status"], [("Corwen", [3, 3, 4]), ("Datchet", [4, 4, 4]), ("Garth", [1, 1, 0])]),
    (["Speed", "Cost"], [("Build", [2, 4]), ("Buy", [4, 1])]),                                  # no rows of the table: the user's own options
])
def test_circles_the_table_bears_out_or_does_not_know_stay(criteria, rows):
    s = grid(criteria, rows)
    before = copy.deepcopy(s)
    T.gate(s, SRC)
    assert part(s) == part(before)


@pytest.mark.parametrize("top, bottom, kept", [(["Datchet"], ["Garth"], True), (["Garth"], ["Datchet"], False)])
def test_a_matrix_puts_the_rows_where_the_table_does(top, bottom, kept):
    """Four boxes: top left, top right, bottom left, bottom right; up is more vans, right is a higher rent."""
    s = grid([], [])
    s[1]["parts"] = [{"type": "matrix2x2", "heading": "Where each stands", "x_axis": "Rent per sqm", "y_axis": "Vans",
                      "quadrants": [{"title": "Go", "items": top}, {"title": "Ask"}, {"title": "Wait"}, {"title": "Stop", "items": bottom}]}]
    T.gate(s, SRC)
    p = part(s)
    assert (p["type"] == "matrix2x2") is kept, p
    if not kept:
        assert p["type"] == "table" and ["Garth", "120", "150"] in [[r[0], *sorted(r[1:3], key=float)] for r in p["rows"]], p


# ---- agreed is not signed
def said(text, src=SRC, proved=None):
    src = copy.copy(src)
    src.proved = proved or {}
    s = [{"archetype": "cover", "title": "x"}, {"archetype": "grid", "title": "Two leases are agreed", "parts": [{"type": "text", "heading": "What the table shows", "bullets": [text, "Two leases are agreed"]}],
                                                "notes": text + ". Two leases are agreed."}]
    T.gate(s, src)
    return s[1]["parts"][0]["bullets"][0], s[1]["notes"]


@pytest.mark.parametrize("text, new", [
    ("Approving the first wave turns signed leases into openings", "Approving the first wave turns agreed leases into openings"),
    ("Both leases are signed", "Both leases are agreed"), ("Two **signed leases** are ready", "Two **agreed leases** are ready")])
def test_a_lease_the_file_calls_agreed_is_not_called_signed(text, new):
    for proved in ({}, {(2, text): W.Verdict("true"), (2, text + "."): W.Verdict("true")}):         # even where the working calls it true
        line, notes = said(text, proved=proved)
        assert line == new and "signed" not in notes, (line, notes)


@pytest.mark.parametrize("text", ["Check lorry access before the lease is signed", "Two leases are agreed and not yet signed"])
def test_a_signature_still_to_come_stays(text):
    assert said(text)[0] == text


def test_a_lease_the_file_calls_signed_stays_so():
    src = T.sources(facts([{"id": "F90", "text": "The lease for Marlow is signed since May"}]), DEPOTS, ASK)
    assert said("The signed leases come first", src)[0] == "The signed leases come first"


# ---- a date of the files' own words
def test_a_landlords_date_is_not_taken_for_the_opening():
    note = "Marlow: the landlord will wait until 31 January."
    src = T.sources(facts([{"id": "F90", "text": note}]), DEPOTS + "\n" + note, ASK)
    for text in ("Confirm with the Marlow landlord the wait to 31 January", "The Marlow landlord waits until 31 January"):
        assert not T.line_problem(text, src), T.line_problem(text, src)
    assert T.line_problem("Marlow opens on 31 January 2028", src)


# ---- two readings that do not agree on what nobody said
def reader(answers):
    """Each reading of one line in turn: "" is true (its test holds), words are what nobody gave."""
    left = list(answers)

    def ask(system, user):
        o = left.pop(0) if left else ""
        ids = [x.split(":")[0] for x in user.partition("LINES\n")[2].splitlines()]
        return json.dumps({"lines": [{"id": i, "n": {}, "tests": ["len(T1) == 7"], "outside": o} for i in ids]})
    ask.left = left
    return ask


@pytest.mark.parametrize("answers, says", [(["binding"], "true"), (["", ""], "true"), (["binding", "", "binding"], "false"), (["binding", "", ""], "true"), (["binding", "binding"], "false")])
def test_a_third_reading_settles_what_nobody_said(answers, says):
    if answers == ["binding"]:
        answers = ["binding", "", ""]
    got = W.read([("2.1", "The date is binding for all of them")], SRC.tables, "", reader(answers))
    assert got["2.1"].says == says


# ---- an answer cut at the limit whose end begins the slide again
CUT = '{"governing_thought": "Open two", "slides": [{"node": "0", "title": "Open two depots first"}, {"node": "1.1", "title": "Marlow leads on score", "dashes": ["90 points", "300 va'


@pytest.mark.parametrize("rest", [
    '{"node": "1.1", "title": "Marlow leads on score", "dashes": ["90 points", "300 vans"]}, {"node": "2.1", "title": "Ashby follows"}]}',
    '{"node":"1.1","title":"Marlow leads on score","dashes":["90 points","300 vans"]},{"node":"2.1","title":"Ashby follows"}]}',
    'ns"]}, {"node": "2.1", "title": "Ashby follows"}]}',
    '```json\n{"node": "1.1", "title": "Marlow leads on score", "dashes": ["90 points", "300 vans"]}, {"node": "2.1", "title": "Ashby follows"}]}\n```'])
def test_a_reply_that_begins_its_last_item_again_is_joined_there(rest):
    got = C._joined([CUT], {"choices": [{"message": {"content": CUT}}]}, {"choices": [{"message": {"content": rest}, "finish_reason": "stop"}]})
    text = got["choices"][0]["message"]["content"]
    assert [s["title"] for s in json.loads(text)["slides"]] == ["Open two depots first", "Marlow leads on score", "Ashby follows"], text


def test_words_are_joined_as_they_come():
    got = C._joined(["The rent rose. The rent"], {}, {"choices": [{"message": {"content": "The rent rose again."}}]})
    assert got["choices"][0]["message"]["content"] == "The rent rose. The rentThe rent rose again."


# ---- a plan that lost slides on the way is asked for again
def slides_of(n):
    return [{"node": str(k), "title": f"Depot {k} opens in its own year", "archetype": "bar_takeaway", "evidence": [f"F{k}"]} for k in range(1, n + 1)]


def test_a_broken_plan_short_of_the_count_is_asked_for_again_with_more_room():
    broken = '{"governing_thought": "g", "slides": [' + json.dumps(slides_of(2))[1:-1] + ', {"node": "3", "title": "Lost'
    asked = []

    def call(how, budget):
        asked.append((how, budget))
        return broken if len(asked) == 1 else json.dumps({"governing_thought": "g", "slides": slides_of(6)})
    got = B.whole_plan(lambda how, budget: B.read_json(call(how, budget)), [("full", 8000), ("full", 16000), ("short", 6000)], 6)
    assert len(got["slides"]) == 6 and [b for _, b in asked] == [8000, 16000]


def test_a_whole_plan_or_the_best_of_the_broken_ones_is_kept():
    asked = []

    def whole(how, budget):
        asked.append(budget)
        return B.read_json(json.dumps({"slides": slides_of(4)}))
    assert len(B.whole_plan(whole, [("full", 8000), ("full", 16000)], 6)["slides"]) == 4 and asked == [8000]       # whole: the revision grows it

    def broken(how, budget):
        n = 3 if budget == 8000 else 2
        return B.read_json('{"slides": [' + json.dumps(slides_of(n))[1:-1] + ', {"title": "x')
    assert len(B.whole_plan(broken, [("full", 8000), ("full", 16000)], 6)["slides"]) == 3


@pytest.mark.parametrize("line,wrong", [
    ("Al Qirawan has the lowest rent in North Riyadh", False),
    ("Al Qirawan has the lowest rent in the north", False),
    ("Al Malqa has the lowest rent in North Riyadh", True),
    ("Al Malqa has the lowest rent in the north", True),
    ("Al Qirawan has the lowest rent of all sites", True),
    ("Al Rimal has the largest catchment and its rent is below that of the north sites", False),
    ("Al Malqa has the largest rent", True),
])
def test_the_lowest_of_an_area_is_looked_for_in_that_area(line, wrong):
    """Two true lines of the first live deck went because the lowest rent of the north was compared with the whole table."""
    rows = [("Al Narjis", "North Riyadh", 1850, 1150, 14200), ("Al Qirawan", "North Riyadh", 610, 980, 8900), ("Al Malqa", "North Riyadh", 640, 1420, 10400),
            ("Al Rimal", "East Riyadh", 1780, 870, 15300), ("Qurtubah", "East Riyadh", 590, 1100, 11600), ("Al Sahafah", "North Riyadh", 595, 1460, 8700),
            ("Al Shifa", "South Riyadh", 600, 650, 12600), ("Al Aziziyah", "South Riyadh", 580, 690, 13900)]
    facts = [{"id": f"F{i}", "text": f"District: {a}; Area: {b}; Square metres: {c}; Rent SAR per sqm: {d}; Homes within 1.5 km: {e}"} for i, (a, b, c, d, e) in enumerate(rows, 1)]
    src = T.sources(facts, "", "")
    if not src.tables:
        pytest.fail("the table was not read")
    assert bool(T.line_problem(line, src)) is wrong, T.line_problem(line, src)
