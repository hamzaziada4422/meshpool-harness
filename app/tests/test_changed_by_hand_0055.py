"""The person changes a figure in the workbook by hand, and the next answer still gives the one from before: the model did not open the file again. They
had to find it themselves. What a workbook says now is read from the file as it is now, and code holds the answer to it (engines/review/byhand.py)."""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import openpyxl  # noqa: E402

from engines.review import byhand as H  # noqa: E402
from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness.checkpoints import Checkpoints  # noqa: E402

MONTHS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin"]


def _form(path, bought=46464, note="Fin avril : -16 680 €.", top=0):
    """The bank's form: purchases typed, balances worked out, the comment as text. meshpool wrote it."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Trésorerie"
    for _ in range(top):
        ws.append(["Menuiserie Orval"])
    n = top
    rows = [["Poste", *MONTHS], ["Encaissements", 60000, 52000, 41000, 36936, 84108, 91844], ["Achats fournisseurs", 39238, 70909, 50005, bought, 46500, 37800],
            ["Solde de fin de mois"] + [f"={c}{n + 2}-{c}{n + 3}" + (f"+{p}{n + 4}" if p else "") for p, c in zip(["", *"BCDEF"], "BCDEFG")], [note]]
    for r in rows:
        ws.append(r)
    wb.save(path)
    return path


@pytest.fixture
def chat(tmp_path):
    """A chat in which meshpool filled in the form and a second workbook; edit() is the person's hand, gate(reply) the end of a later turn."""
    root, session = tmp_path / "Documents", tmp_path / "session"
    root.mkdir()
    cp = Checkpoints(str(root), session / "checkpoints", mode="scan")
    cp.begin_turn("fill it in", 0)
    _form(root / "Prévisionnel.xlsx"), _form(root / "Détail.xlsx")
    cp.end_turn()

    def gate(replies, mode=None, ask="Pourquoi la TVA est-elle si élevée en mai ?"):
        cp.begin_turn(ask, 2)
        g, notes = OF.Gate(root, time.time() + 60, session_dir=session, request=ask, words=ask), []
        for r in replies:
            notes.append(g.step(r))
        cp.end_turn()
        return g, notes
    chat.root, chat.cp = root, cp
    gate.root = root
    return gate


STALE = "Oui : fin mai le compte est à 20 928 €. Le mois tendu est avril (-16 680 €), pas mai."
NOW = "Le mois tendu est avril (-16 716 €), pas mai."


def _balances(path):
    from engines.review import claims as C
    from meshpool_harness.agent import sources as SRC
    t = C._gather(SRC.Sources([(path.name, "", path)], True)).tables[0]
    return [round(t.cells[4, c]) for c in range(2, 8)]


def test_the_figures_of_this_test_are_those_of_the_story(chat):
    assert _balances(chat.root / "Prévisionnel.xlsx") == [20762, 1853, -7152, -16680, 20928, 74972]
    assert _balances(_form(chat.root / "Prévisionnel.xlsx", 46500))[3:] == [-16716, 20892, 74936]


def test_an_answer_from_before_the_persons_change_goes_back_once_and_is_then_told(chat):
    """The old value still stands in the comment of the form and in the second workbook: that makes it no better."""
    _form(chat.root / "Prévisionnel.xlsx", 46500)
    g, notes = chat([STALE, NOW])
    assert "Prévisionnel.xlsx, Trésorerie, E4 (Solde de fin de mois, Avril) now says -16,716, not -16 680 €, since your change." in notes[0]
    assert "F4 (Solde de fin de mois, Mai) now says 20,892, not 20 928 €" in notes[0] and notes[1] == "" and not g.answer_line and not g.beside


def test_what_the_agent_leaves_is_told_with_both_values(chat):
    _form(chat.root / "Prévisionnel.xlsx", 46500)
    g, notes = chat([STALE, STALE])
    line = g.answer_line + " ".join(g.beside)
    assert notes[1] == "" and "now says -16,716, not -16 680 €, since your change." in line


@pytest.mark.parametrize("reply", [
    NOW, "Vous avez arrondi les achats d'avril de 46 464 € à 46 500 €. Fin avril : -16 716 € au lieu de -16 680 €.",      # both values: it speaks of the change
    "| | Avril |\n|---|---|\n| Dans le commentaire | -16 680 € |\n| Dans le tableau | -16 716 € |", "La TVA de mai est de 15 656 €, soit 20 %.", "Vous avez arrondi de 46 464 € à 46 500 € ; remettez « 46 » mille si vous voulez.", "Réponse le 16/11/2026."])
def test_a_right_answer_after_a_change_goes_out(chat, reply):
    _form(chat.root / "Prévisionnel.xlsx", 46500)
    g, notes = chat([reply])
    assert notes == [""] and not g.answer_line and not g.beside


def test_nothing_is_said_when_the_person_changed_no_value(chat):
    assert chat([STALE])[1] == [""]                                         # not touched at all
    _form(chat.root / "Prévisionnel.xlsx", note="Un autre commentaire")
    assert chat([STALE])[1] == [""]                                         # only words
    _form(chat.root / "Prévisionnel.xlsx", top=1)
    assert chat([STALE])[1] == [""]                                         # a row put in above: every cell moved, no value changed


def test_the_change_taken_back_is_no_change(chat):
    _form(chat.root / "Prévisionnel.xlsx", 46500)
    chat([NOW])
    _form(chat.root / "Prévisionnel.xlsx")
    assert chat([STALE])[1] == [""]


@pytest.mark.parametrize("was, now, reply, told", [
    ([["Region", "Q1", "Q2"], ["North", 1250, 1400]], [["Region", "Q1", "Q2"], ["North", 1250, 1450]], "North made 1,400 in Q2.", "C2 (North, Q2) now says 1,450, not 1,400"),
    ([["Region", "Q1", "Q2"], ["North", 1250, 1400], ["South", 9, 1400]], [["Region", "Q1", "Q2"], ["North", 1250, 1450], ["South", 9, 1400]], "One region made 1,400.", ""),
    ([["Item", "Count"], ["Vans", 3]], [["Item", "Count"], ["Vans", 4]], "The review takes 3 months.", ""),
    ([["Item", "Count"], ["Vans", 3]], [["Item", "Count"], ["Vans", 4]], "Count of vans: 3.", "B2 (Vans, Count) now says 4, not 3"),
    ([["Loan", "Rate"], ["Senior", "8%"]], [["Loan", "Rate"], ["Senior", "8.5%"]], "نسبة القرض 8%، والقرض Senior بنسبة Rate.", "")])
def test_only_the_changed_cell_itself_counts(tmp_path, was, now, reply, told):
    def book(rows, name):
        wb = openpyxl.Workbook()
        for r in rows:
            wb.active.append(r)
        wb.save(tmp_path / name)
        return tmp_path / name
    old, p = book(was, "old.xlsx").read_bytes(), book(now, "Book.xlsx")
    got = [x["told"] for x in H.outdated(reply, H.versions({p: [(old, None)]}))]
    assert (len(got) == 1 and told in got[0]) if told else got == [], got
